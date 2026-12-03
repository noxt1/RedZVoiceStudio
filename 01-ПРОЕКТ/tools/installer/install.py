"""Установка, обновление, откат и удаление Auraloom.

Схема: проверка пакета → закрытие приложения → backup → распаковка в
staging → проверка → атомарная замена app/ (движок не переписывается,
если его подпись совпадает) → ярлыки → install.json/реестр → проверка.
Пользовательские данные (%LOCALAPPDATA%\\Auraloom\\workspace) не трогаются.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import zipfile

import detection
import payload as payload_mod
import shortcuts

INSTALL_INFO = "install.json"
ENGINE_SIG = ".auraloom-engine.sig"


class InstallError(RuntimeError):
    pass


def _rm(path: str) -> None:
    try:
        if os.path.isdir(path):
            shutil.rmtree(path)
        elif os.path.exists(path):
            os.remove(path)
    except Exception:  # noqa: BLE001
        pass


def _free_space(path: str) -> int:
    probe = path
    while probe and not os.path.isdir(probe):
        parent = os.path.dirname(probe)
        if parent == probe:
            break
        probe = parent
    try:
        return int(shutil.disk_usage(probe).free)
    except Exception:  # noqa: BLE001
        return 0


def check_space(target: str, required: int) -> None:
    free = _free_space(target)
    if required and free and free < required * 1.15:
        raise InstallError(
            f"недостаточно места: нужно {required / 1024 ** 3:.1f} ГБ, "
            f"свободно {free / 1024 ** 3:.1f} ГБ")


def write_install_info(target: str, manifest: dict, exe_sha: str) -> None:
    info = {
        "product": "Auraloom",
        "version": manifest["version"],
        "exe": os.path.join(target, "app", "Auraloom.exe"),
        "exe_sha256": exe_sha,
        "engine_sig": manifest["engine"].get("sig", ""),
        "user_data": detection.user_data_dir(),
        "uninstall": os.path.join(target, "Uninstall.exe"),
    }
    os.makedirs(target, exist_ok=True)
    with open(os.path.join(target, INSTALL_INFO), "w", encoding="utf-8") as fh:
        json.dump(info, fh, ensure_ascii=False, indent=2)
    try:
        import winreg
        key = winreg.CreateKey(winreg.HKEY_CURRENT_USER, detection.reg_key())
        winreg.SetValueEx(key, "InstallDir", 0, winreg.REG_SZ, target)
        winreg.SetValueEx(key, "Version", 0, winreg.REG_SZ,
                          str(manifest["version"]))
        winreg.SetValueEx(key, "UninstallString", 0, winreg.REG_SZ,
                          os.path.join(target, "Uninstall.exe"))
        key.Close()
    except Exception:  # noqa: BLE001
        pass


def _extract(zip_path: str, dest: str, prefix: str,
             progress=None, base: int = 0, span: int = 100,
             stage: str = "") -> None:
    """Распаковать часть архива, сообщая прогресс по контракту.

    Контракт един для всего установщика: `progress(percent: int, stage: str)`.
    Раньше здесь передавался только процент, и GUI-путь падал с
    `TypeError: ... missing 1 required positional argument: 'stage'`.
    """
    with zipfile.ZipFile(zip_path) as zf:
        members = [m for m in zf.infolist()
                   if m.filename.startswith(prefix.rstrip("/") + "/")]
        total = max(1, len(members))
        for i, member in enumerate(members, 1):
            zf.extract(member, dest)
            if progress and (i % 200 == 0 or i == total):
                progress(base + int(span * i / total), stage)


def _find_payload_zip(folder: str, name: str) -> str:
    return os.path.join(folder, name)


def _close_running(target: str) -> None:
    """Попросить закрыться только процессам из этой установки."""
    exe = os.path.join(target, "app", "Auraloom.exe")
    if not os.path.isfile(exe):
        return
    script = (
        "Get-Process Auraloom -ErrorAction SilentlyContinue | "
        f"Where-Object {{ $_.Path -eq '{exe}' }} | "
        "ForEach-Object { $_.CloseMainWindow() | Out-Null; "
        "Start-Sleep -Milliseconds 400; "
        "if (-not $_.HasExited) { $_.Kill() } }")
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        subprocess.run(["powershell", "-NoProfile", "-NonInteractive",
                        "-Command", script], capture_output=True,
                       timeout=30, creationflags=flags)
    except Exception:  # noqa: BLE001
        pass


def _backup(target: str, version: str) -> str:
    backup = os.path.join(target, ".backup")
    _rm(backup)
    os.makedirs(backup)
    app = os.path.join(target, "app")
    if os.path.isdir(app):
        shutil.copytree(app, os.path.join(backup, "app"))
    info = os.path.join(target, INSTALL_INFO)
    if os.path.isfile(info):
        shutil.copy2(info, os.path.join(backup, INSTALL_INFO))
    with open(os.path.join(backup, "version.txt"), "w", encoding="utf-8") as fh:
        fh.write(version or "")
    return backup


def _restore(target: str, backup: str) -> None:
    app = os.path.join(target, "app")
    saved = os.path.join(backup, "app")
    if os.path.isdir(saved):
        _rm(app)
        shutil.copytree(saved, app)
    info = os.path.join(backup, INSTALL_INFO)
    if os.path.isfile(info):
        shutil.copy2(info, os.path.join(target, INSTALL_INFO))


def install(package_dir: str, target: str, *, update: bool = False,
            update_engine: bool = True, progress=None,
            exe_sha_expected: str = "", shortcuts_enabled: bool = True) -> dict:
    """Установить/обновить. Возвращает {'version', 'exe', 'action'}.

    `progress` вызывается только как `progress(percent: int, stage: str)`,
    без позиционных вариантов с одним аргументом.
    """
    report = progress or (lambda percent, stage: None)
    target = os.path.abspath(target)
    report(2, "проверка пакета")
    manifest = payload_mod.load_manifest(package_dir)
    payload_mod.verify_payload(package_dir, manifest, check_engine=False)
    required = int(manifest.get("required_space") or 0)
    check_space(target, required)

    if os.path.exists(target):
        try:
            os.makedirs(target, exist_ok=True)
            with open(os.path.join(target, "write-test.tmp"), "w") as fh:
                fh.write("ok")
            os.remove(os.path.join(target, "write-test.tmp"))
        except OSError as exc:
            raise InstallError(f"нет прав на запись в {target}: {exc}") from exc
    else:
        try:
            os.makedirs(target, exist_ok=True)
        except OSError as exc:
            raise InstallError(f"не удалось создать {target}: {exc}") from exc

    report(8, "закрытие Auraloom")
    _close_running(target)

    staging = os.path.join(target, ".staging")
    backup = ""
    try:
        _rm(staging)
        os.makedirs(staging, exist_ok=True)

        report(14, "резервная копия")
        if update:
            backup = _backup(target, manifest["version"])

        app_zip = _find_payload_zip(package_dir, payload_mod.APP_ZIP)
        report(20, "распаковка приложения")
        _extract(app_zip, staging, "app", progress, base=20, span=35,
                 stage="распаковка приложения")

        engine_zip = _find_payload_zip(package_dir, payload_mod.ENGINE_ZIP)
        sig = str(manifest["engine"].get("sig", ""))
        engine_marker = os.path.join(target, "engine", ENGINE_SIG)
        have_engine = os.path.isfile(
            os.path.join(target, "engine", "python", "python.exe"))
        same_engine = False
        if have_engine and sig and os.path.isfile(engine_marker):
            try:
                with open(engine_marker, encoding="utf-8") as fh:
                    same_engine = fh.read().strip() == sig
            except Exception:  # noqa: BLE001
                same_engine = False
        if update_engine and not same_engine:
            payload_mod.verify_payload(package_dir, manifest, check_engine=True)
            report(55, "распаковка движка")
            _extract(engine_zip, staging, "engine", progress, base=55, span=30,
                     stage="распаковка движка")

        new_exe = os.path.join(staging, "app", "Auraloom.exe")
        if not os.path.isfile(new_exe):
            raise InstallError("в пакете нет app/Auraloom.exe")
        exe_sha = payload_mod.sha256_file(new_exe)
        wanted = exe_sha_expected or manifest["app"].get("exe_sha256", "")
        if wanted and exe_sha != wanted:
            raise InstallError(
                "Auraloom.exe в пакете не совпадает с манифестом")

        report(88, "применение файлов")
        app_dst = os.path.join(target, "app")
        _rm(app_dst)
        os.replace(os.path.join(staging, "app"), app_dst)
        if os.path.isdir(os.path.join(staging, "engine")):
            engine_dst = os.path.join(target, "engine")
            _rm(engine_dst)
            os.replace(os.path.join(staging, "engine"), engine_dst)
        if sig:
            with open(os.path.join(target, "engine", ENGINE_SIG), "w",
                      encoding="utf-8") as fh:
                fh.write(sig)

        report(93, "ярлыки")
        if shortcuts_enabled:
            shortcuts.create(os.path.join(app_dst, "Auraloom.exe"))
        write_install_info(target, manifest, exe_sha)

        installed_exe = os.path.join(app_dst, "Auraloom.exe")
        if not os.path.isfile(installed_exe) or \
                payload_mod.sha256_file(installed_exe) != exe_sha:
            raise InstallError("после установки EXE не совпадает")
        if not os.path.isfile(os.path.join(target, "engine", "python",
                                           "python.exe")):
            raise InstallError("после установки нет engine/python")
        report(100, "завершение")
        return {"version": manifest["version"], "exe": installed_exe,
                "action": "update" if update else "install"}
    except Exception:
        if backup:
            _restore(target, backup)
        raise
    finally:
        _rm(staging)


def uninstall(target: str, *, purge_user_data: bool = False,
              progress=None) -> dict:
    """Удалить приложение. Пользовательские данные — только по флагу."""
    report = progress or (lambda percent, stage: None)
    target = os.path.abspath(target)
    info = detection.read_install(target)
    report(10, "закрытие Auraloom")
    _close_running(target)
    report(30, "удаление файлов приложения")
    for name in ("app", "engine", ".backup", ".staging"):
        _rm(os.path.join(target, name))
    for name in (INSTALL_INFO, "Uninstall.exe"):
        _rm(os.path.join(target, name))
    shortcuts.remove()
    try:
        import winreg
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, detection.reg_key())
    except Exception:  # noqa: BLE001
        pass
    removed_data = False
    data_dir = detection.user_data_dir()
    if purge_user_data:
        # Защита: удаляем только ровно известный каталог данных.
        if os.path.isdir(data_dir) and \
                os.path.basename(data_dir) == "workspace" and \
                os.path.basename(os.path.dirname(data_dir)) == "Auraloom":
            shutil.rmtree(data_dir, ignore_errors=True)
            removed_data = True
    try:
        if os.path.isdir(target) and not os.listdir(target):
            os.rmdir(target)
    except Exception:  # noqa: BLE001
        pass
    report(100, "завершение")
    return {"version": info.version, "user_data_removed": removed_data,
            "user_data": data_dir, "action": "uninstall"}
