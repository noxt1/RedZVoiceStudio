"""Первый запуск на чистом профиле (spec 006).

Что проверяется:

* приложение запускается с пустым `LOCALAPPDATA` (никаких файлов, созданных
  предыдущими запусками), из пути с пробелами и кириллицей;
* процесс живёт всё окно наблюдения и не падает с трейсбеком;
* создаётся `workspace` и в логах нет `Traceback`/`ModuleNotFoundError`;
* повторный запуск с тем же профилем тоже проходит.

Запуск (из корня `01-ПРОЕКТ`):

    python tools/first_run_smoke.py
    python tools/first_run_smoke.py --exe ../03-ТЕСТОВЫЙ-EXE/Auraloom/Auraloom.exe
    python tools/first_run_smoke.py --seconds 40 --keep

Окно создаётся в offscreen-режиме: проверка не мешает работе за компьютером.
Модели не скачиваются — проверяется именно старт без ручных файлов; состояние
«модели готовы» на чистом профиле требует загрузки и здесь не проверяется.
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import time

APP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO = os.path.dirname(APP)
DEFAULT_EXE = os.path.join(REPO, "03-ТЕСТОВЫЙ-EXE", "Auraloom", "Auraloom.exe")


def log(message: str) -> None:
    print(f"[first-run] {message}", flush=True)


def run_once(exe: str, local_app_data: str, workspace: str,
             seconds: int) -> tuple[bool, str]:
    env = dict(os.environ)
    env["LOCALAPPDATA"] = local_app_data
    env["QT_QPA_PLATFORM"] = "offscreen"
    env.pop("AURALOOM_WORKSPACE", None)
    out_path = os.path.join(local_app_data, "run_out.txt")
    os.makedirs(local_app_data, exist_ok=True)
    with open(out_path, "wb") as out:
        proc = subprocess.Popen([exe], cwd=os.path.dirname(exe), env=env,
                                stdout=out, stderr=subprocess.STDOUT)
        time.sleep(seconds)
        alive = proc.poll() is None
        code = proc.poll()
        if alive:
            # Auraloom.exe запускает дочерний Auraloom.exe (отвязка от
            # консоли). terminate() убивает только родителя и оставляет
            # сироту, поэтому снимаем всё дерево по PID, пока родитель жив.
            subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                           stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=30)
            try:
                proc.wait(timeout=20)
            except subprocess.TimeoutExpired:
                proc.kill()
                try:
                    proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    pass
    with open(out_path, "rb") as fh:
        text = fh.read().decode("utf-8", "replace")
    problems = []
    if not alive:
        problems.append(f"процесс завершился сам, код {code}")
    for marker in ("Traceback (most recent call last)",
                   "ModuleNotFoundError", "ImportError: DLL load failed"):
        if marker in text:
            problems.append(f"в выводе есть «{marker}»")
    if not os.path.isdir(workspace):
        problems.append(f"не создан workspace: {workspace}")
    return (not problems), "; ".join(problems) or "ok"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Первый запуск на чистом профиле")
    parser.add_argument("--exe", default=DEFAULT_EXE)
    parser.add_argument("--seconds", type=int, default=25)
    parser.add_argument("--keep", action="store_true",
                        help="не удалять временный профиль и папку запуска")
    args = parser.parse_args(argv)

    exe = os.path.abspath(args.exe)
    if not os.path.exists(exe):
        log(f"FAIL: нет {exe}")
        return 1

    root = tempfile.mkdtemp(prefix="auraloom_clean_")
    # Пробелы и кириллица в пути — часть проверки.
    run_dir = os.path.join(root, "Проверка Auraloom")
    profile = os.path.join(root, "LocalAppData")
    os.makedirs(run_dir, exist_ok=True)
    local_exe = os.path.join(run_dir, "Auraloom.exe")
    shutil.copy2(exe, local_exe)
    log(f"путь запуска: {run_dir}")
    log(f"чистый LOCALAPPDATA: {profile}")

    workspace = os.path.join(profile, "Auraloom", "workspace")
    ok1, why1 = run_once(local_exe, profile, workspace, args.seconds)
    log(f"первый запуск: {'PASS' if ok1 else 'FAIL'} — {why1}")

    ok2, why2 = run_once(local_exe, profile, workspace, max(10, args.seconds // 2))
    log(f"повторный запуск: {'PASS' if ok2 else 'FAIL'} — {why2}")

    if args.keep:
        log(f"профиль оставлен: {root}")
    else:
        shutil.rmtree(root, ignore_errors=True)

    if ok1 and ok2:
        log("PASS: чистый профиль, путь с пробелами и кириллицей")
        return 0
    log("FAIL")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
