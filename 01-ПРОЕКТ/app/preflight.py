"""Preflight: что сломано у тестировщика и что из этого фатально.

Модуль ничего не меняет на диске (кроме временного файла в workspace, который
сразу удаляется) и не требует GUI. Его вызывают CLI (`tools/preflight.py`) и
отчёт поддержки (`app/reports.py` включает результат в zip).

Состояния: PASS — работает; WARN — приложение запустится, но часть функций
недоступна; FAIL — приложение работать не сможет; SKIP — проверка не применима.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile

import studio_paths as sp


def engine_python() -> str:
    """Портативный Python (`engine/python`) или venv (`engine/Scripts`)."""
    engine = sp.engine_dir()
    for rel in (os.path.join("python", "python.exe"),
                os.path.join("Scripts", "python.exe")):
        path = os.path.join(engine, rel)
        if os.path.exists(path):
            return path
    return ""


def _bundle(exe: str | None) -> list[dict]:
    out = []
    engine = sp.engine_dir()
    py = engine_python()
    site = os.path.join(engine, "Lib", "site-packages")
    if os.path.isdir(engine) and py and os.path.isdir(site):
        out.append({"check": "engine", "status": "PASS",
                    "detail": os.path.dirname(py)})
    elif os.path.isdir(engine):
        out.append({"check": "engine", "status": "FAIL",
                    "detail": f"движок неполный: {engine}"})
    else:
        out.append({"check": "engine", "status": "FAIL",
                    "detail": f"движок не найден: {engine}"})
    if exe and os.path.exists(exe):
        out.append({"check": "app", "status": "PASS", "detail": exe})
    else:
        out.append({"check": "app", "status": "WARN",
                    "detail": "запущено не из бандла (исходники)"})
    return out


def _torch() -> dict:
    py = engine_python()
    if not py:
        return {"check": "torch", "status": "SKIP", "detail": "нет Python движка"}
    code = ("import torch,sys;"
            "print(torch.__version__, torch.cuda.is_available())")
    try:
        result = subprocess.run([py, "-s", "-c", code], capture_output=True,
                                text=True, timeout=180, env=sp.engine_env())
        lines = (result.stdout or "").strip().splitlines()
        if result.returncode == 0 and lines:
            return {"check": "torch", "status": "PASS", "detail": lines[-1]}
        tail = (result.stderr or "").strip().splitlines()
        return {"check": "torch", "status": "FAIL",
                "detail": tail[-1] if tail else f"код {result.returncode}"}
    except Exception as exc:                        # noqa: BLE001
        return {"check": "torch", "status": "FAIL",
                "detail": f"{type(exc).__name__}: {exc}"}


def _workspace() -> dict:
    ws = sp.workspace()
    try:
        os.makedirs(ws, exist_ok=True)
        fd, path = tempfile.mkstemp(prefix="preflight_", dir=ws)
        os.close(fd)
        os.remove(path)
    except Exception as exc:                        # noqa: BLE001
        return {"check": "workspace", "status": "FAIL",
                "detail": f"нет записи в {ws}: {exc}"}
    return {"check": "workspace", "status": "PASS",
            "detail": f"запись разрешена: {ws}"}


def _disk() -> dict:
    try:
        free = shutil.disk_usage(sp.workspace()).free / 1024 ** 3
    except Exception as exc:                        # noqa: BLE001
        return {"check": "disk", "status": "WARN", "detail": str(exc)}
    if free >= 10:
        return {"check": "disk", "status": "PASS",
                "detail": f"{free:.1f} ГБ свободно"}
    if free >= 3:
        return {"check": "disk", "status": "WARN",
                "detail": f"{free:.1f} ГБ (нужно ≥10 для моделей)"}
    return {"check": "disk", "status": "FAIL",
            "detail": f"{free:.1f} ГБ свободно"}


def _cable() -> dict:
    try:
        import cable
        devices = cable.cable_devices() or []
        if cable.is_installed():
            return {"check": "cable", "status": "PASS",
                    "detail": f"устройств кабеля: {len(devices)}"}
    except Exception as exc:                        # noqa: BLE001
        return {"check": "cable", "status": "WARN",
                "detail": f"не удалось проверить: {exc}"}
    return {"check": "cable", "status": "WARN",
            "detail": "виртуальный кабель не установлен "
                      "(vb-audio.com/Cable) — перевод в Discord/игру "
                      "работать не будет"}


def _devices() -> dict:
    try:
        import wasapi_loopback as wl
        inputs = wl.list_input_devices() or []
    except Exception as exc:                        # noqa: BLE001
        return {"check": "devices", "status": "WARN",
                "detail": f"перечисление не удалось: {exc}"}
    if inputs:
        return {"check": "devices", "status": "PASS",
                "detail": f"устройств ввода: {len(inputs)}"}
    return {"check": "devices", "status": "WARN",
            "detail": "нет устройств ввода (микрофон не найден)"}


def _instance() -> dict:
    try:
        result = subprocess.run(
            ["powershell", "-NoProfile", "-Command",
             "(Get-Process Auraloom -ErrorAction SilentlyContinue | "
             "Measure-Object).Count"],
            capture_output=True, text=True, timeout=30)
        count = int((result.stdout or "0").strip() or 0)
    except Exception as exc:                        # noqa: BLE001
        return {"check": "instance", "status": "WARN",
                "detail": f"не удалось проверить: {exc}"}
    if count:
        return {"check": "instance", "status": "WARN",
                "detail": f"запущенных Auraloom: {count} — установка поверх "
                          "может не удаться"}
    return {"check": "instance", "status": "PASS",
            "detail": "других экземпляров нет"}


def run_checks(with_engine: bool = True, exe: str | None = None) -> list[dict]:
    """Все проверки по порядку. `with_engine=False` — без импорта torch."""
    results: list[dict] = []
    results.extend(_bundle(exe))
    if with_engine:
        results.append(_torch())
    results.append(_workspace())
    results.append(_disk())
    results.append(_cable())
    results.append(_devices())
    results.append(_instance())
    return results


def worst(results: list[dict]) -> str:
    statuses = {r.get("status") for r in results}
    if "FAIL" in statuses:
        return "FAIL"
    if "WARN" in statuses:
        return "WARN"
    return "PASS"
