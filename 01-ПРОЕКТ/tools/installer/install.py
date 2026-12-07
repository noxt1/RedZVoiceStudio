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
import time
import zipfile

import detection
import payload as payload_mod
import shortcuts

INSTALL_INFO = "install.json"
UNINSTALLER = "Uninstall.exe"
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


def write_install_info(target: str, manifest: dict, exe_sha: str,
                       uninstaller: str = "") -> None:
    """Записать install.json и запись приложения в реестре.

    `UninstallString` указывает только на фактически установленный
    `Uninstall.exe`. Раньше путь писался всегда, хотя GUI-комплект
    деинсталлятора не ставил: в «Программах и компонентах» оставалась
    ссылка на несуществующий файл.
    """
    exe = os.path.join(target, "app", "Auraloom.exe")
    uninstall = uninstaller or os.path.join(target, UNINSTALLER)
    info = {
        "product": "Auraloom",
        "version": manifest["version"],
        "exe": exe,
        "exe_sha256": exe_sha,
        "engine_sig": manifest["engine"].get("sig", ""),
        "user_data": detection.user_data_dir(),
        "uninstall": uninstall if os.path.isfile(uninstall) else "",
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
        winreg.SetValueEx(key, "DisplayName", 0, winreg.REG_SZ,
                          f"Auraloom {manifest['version']}")
        winreg.SetValueEx(key, "DisplayVersion", 0, winreg.REG_SZ,
                          str(manifest["version"]))
        winreg.SetValueEx(key, "Publisher", 0, winreg.REG_SZ, "Auraloom")
        winreg.SetValueEx(key, "DisplayIcon", 0, winreg.REG_SZ, exe)
        winreg.SetValueEx(key, "InstallLocation", 0, winreg.REG_SZ, target)
        winreg.SetValueEx(key, "NoModify", 0, winreg.REG_DWORD, 1)
        winreg.SetValueEx(key, "NoRepair", 0, winreg.REG_DWORD, 1)
        if os.path.isfile(uninstall):
            winreg.SetValueEx(key, "UninstallString", 0, winreg.REG_SZ,
                              f'"{uninstall}"')
            winreg.SetValueEx(key, "QuietUninstallString", 0, winreg.REG_SZ,
                              f'"{uninstall}" --silent')
        else:
            for name in ("UninstallString", "QuietUninstallString"):
                try:
                    winreg.DeleteValue(key, name)
                except OSError:
                    pass
        key.Close()
    except Exception:  # noqa: BLE001
        pass


def _install_uninstaller(target: str, source: str) -> str:
    """Положить отдельный Uninstall.exe в установку (GUI и --silent).

    Проверяется SHA-256 копии: битый или недописанный файл не попадёт в
    реестр как «удалить Auraloom».
    """
    dest = os.path.join(target, UNINSTALLER)
    if not source or not os.path.isfile(source):
        return dest if os.path.isfile(dest) else ""
    try:
        shutil.copy2(source, dest)
        if payload_mod.sha256_file(dest) != payload_mod.sha256_file(source):
            _rm(dest)
            return ""
        return dest
    except OSError:
        return dest if os.path.isfile(dest) else ""


def _delete_self_later(path: str) -> None:
    """Удалить файл, даже если он запущен (деинсталлятор удаляет сам себя).

    Запущенный образ Windows не отдаёт, но разрешает переименовать в том же
    каталоге. Переименовываем сразу (в установке не остаётся `Uninstall.exe`),
    а `.old` удаляем после выхода процесса.
    """
    target = path
    try:
        if os.path.isfile(path):
            renamed = path + ".old"
            os.replace(path, renamed)
            target = renamed
    except OSError:
        target = path
    try:
        os.remove(target)
        return
    except OSError:
        pass
    try:
        flags = (getattr(subprocess, "CREATE_NO_WINDOW", 0)
                 | getattr(subprocess, "DETACHED_PROCESS", 0))
        subprocess.Popen(
            f'cmd /c ping -n 3 127.0.0.1 >nul & del /f /q "{target}"',
            creationflags=flags, close_fds=True)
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


_PS_CLOSE = r"""
$paths = @(%s)
$names = @('Auraloom', 'python')
function Stop-Targets {
    Get-Process -Name $names -ErrorAction SilentlyContinue | ForEach-Object {
        $proc = $_
        $path = $null
        try { $path = $proc.Path } catch { }
        if ($path -and ($paths -contains $path)) {
            try { $proc.CloseMainWindow() | Out-Null } catch { }
            Start-Sleep -Milliseconds 500
            if (-not $proc.HasExited) { try { $proc.Kill() } catch { } }
        }
    }
}
Stop-Targets
$deadline = (Get-Date).AddSeconds(15)
while ((Get-Date) -lt $deadline) {
    $alive = @(Get-Process -Name $names -ErrorAction SilentlyContinue |
        ForEach-Object {
            $path = $null
            try { $path = $_.Path } catch { }
            if ($path -and ($paths -contains $path)) { $path }
        })
    if ($alive.Count -eq 0) { break }
    Start-Sleep -Milliseconds 300
}
"""


def _ps_literal(value: str) -> str:
    return "'" + str(value).replace("'", "''") + "'"


def _close_running(target: str) -> None:
    """Закрыть окно приложения И его движок из этой установки.

    Раньше останавливался только Auraloom.exe. `engine/python/python.exe`
    переживал закрытие окна, держал файлы движка, и замена/удаление
    `engine/` тихо не выполнялись: установка «проходила», а старый движок
    оставался на диске. Скрипт сравнивает полные пути, поэтому чужие
    Auraloom/python не трогаются.
    """
    exe = os.path.join(target, "app", "Auraloom.exe")
    engine_python = os.path.join(target, "engine", "python", "python.exe")
    if not (os.path.isfile(exe) or os.path.isfile(engine_python)):
        return
    script = _PS_CLOSE % ", ".join(
        _ps_literal(p) for p in (exe, engine_python))
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        subprocess.run(["powershell", "-NoProfile", "-NonInteractive",
                        "-Command", script], capture_output=True,
                       timeout=45, creationflags=flags)
    except Exception:  # noqa: BLE001
        pass


def _apply_files(target: str, manifest: dict, staging: str, exe_sha: str,
                 report, *, shortcuts_enabled: bool = True,
                 shortcuts_desktop: bool | None = None,
                 shortcuts_menu: bool | None = None,
                 uninstaller_source: str = "") -> tuple[str, list]:
    """Переместить распакованные app/engine в установку и завершить учёт."""
    report(88, "применение файлов")
    app_dst = os.path.join(target, "app")
    _rm(app_dst)
    os.replace(os.path.join(staging, "app"), app_dst)
    if os.path.isdir(os.path.join(staging, "engine")):
        engine_dst = os.path.join(target, "engine")
        _rm(engine_dst)
        os.replace(os.path.join(staging, "engine"), engine_dst)
    sig = str(manifest["engine"].get("sig", ""))
    if sig:
        os.makedirs(os.path.join(target, "engine"), exist_ok=True)
        with open(os.path.join(target, "engine", ENGINE_SIG), "w",
                  encoding="utf-8") as fh:
            fh.write(sig)
    report(90, "деинсталлятор")
    installed_uninstaller = _install_uninstaller(target, uninstaller_source)
    report(93, "ярлыки")
    made_shortcuts = []
    if shortcuts_enabled:
        desktop = True if shortcuts_desktop is None else bool(
            shortcuts_desktop)
        menu = True if shortcuts_menu is None else bool(shortcuts_menu)
        if desktop or menu:
            made_shortcuts = shortcuts.create(
                os.path.join(app_dst, "Auraloom.exe"),
                desktop=desktop, start_menu=menu)
    write_install_info(target, manifest, exe_sha, installed_uninstaller)
    return installed_uninstaller, made_shortcuts


def _snapshot_install_info(target: str) -> bytes | None:
    try:
        with open(os.path.join(target, INSTALL_INFO), "rb") as fh:
            return fh.read()
    except OSError:
        return None


def _restore_install_info(target: str, data: bytes | None) -> None:
    path = os.path.join(target, INSTALL_INFO)
    try:
        if data is None:
            _rm(path)
        else:
            with open(path, "wb") as fh:
                fh.write(data)
    except OSError:
        pass


def _install_update(target: str, manifest: dict, staging: str,
                    exe_sha: str, report, *, update: bool,
                    action: str = "", wanted_sha: str = "",
                    shortcuts_enabled: bool = True,
                    shortcuts_desktop: bool | None = None,
                    shortcuts_menu: bool | None = None,
                    uninstaller_source: str = "",
                    cancel_token=None) -> dict:
    """Обновление через Component Lifecycle.

    Политика (backup, активация, health, rollback, commit) принадлежит ядру;
    ``install.py`` остаётся актуатором файлов: распаковка уже выполнена, а
    замена каталогов и учёт записи делаются в ``activate``.
    """
    from lifecycle_adapter import (CancelToken, LifecycleAdapter,
                                   UpdateCancelled)
    adapter = LifecycleAdapter.for_installer(
        progress=report, cancel=cancel_token or CancelToken(),
        action=action or ("update" if update else "install"))
    app_dst = os.path.join(target, "app")
    installed_exe = os.path.join(app_dst, "Auraloom.exe")
    info = detection.read_install(target)
    adapter.recover_interrupted(target)
    adapter.ensure_base_component(
        target, info.version if info is not None else "0.0.0")
    candidate = adapter.candidate_manifest(manifest, exe_sha)
    engine_previous = os.path.join(target, ".engine.previous")
    state: dict = {"shortcuts": [], "uninstaller": ""}

    def activate(_context):
        # SHA проверяется до замены файлов: при ошибке ядро откатит app/.
        staged_exe = os.path.join(staging, "app", "Auraloom.exe")
        staged_sha = (payload_mod.sha256_file(staged_exe)
                      if os.path.isfile(staged_exe) else "")
        if not staged_sha or staged_sha != exe_sha or \
                (wanted_sha and staged_sha != wanted_sha):
            raise InstallError(
                "Auraloom.exe в пакете не совпадает с манифестом")
        report(88, "применение файлов")
        _rm(app_dst)
        os.replace(os.path.join(staging, "app"), app_dst)
        if os.path.isdir(os.path.join(staging, "engine")):
            _rm(engine_previous)
            engine_dst = os.path.join(target, "engine")
            if os.path.isdir(engine_dst):
                os.replace(engine_dst, engine_previous)
            os.replace(os.path.join(staging, "engine"), engine_dst)
        sig = str(manifest["engine"].get("sig", ""))
        if sig:
            os.makedirs(os.path.join(target, "engine"), exist_ok=True)
            with open(os.path.join(target, "engine", ENGINE_SIG), "w",
                      encoding="utf-8") as fh:
                fh.write(sig)
        report(90, "деинсталлятор")
        state["uninstaller"] = _install_uninstaller(target,
                                                    uninstaller_source)
        report(93, "ярлыки")
        if shortcuts_enabled:
            desktop = True if shortcuts_desktop is None else bool(
                shortcuts_desktop)
            menu = True if shortcuts_menu is None else bool(shortcuts_menu)
            if desktop or menu:
                state["shortcuts"] = shortcuts.create(
                    os.path.join(app_dst, "Auraloom.exe"),
                    desktop=desktop, start_menu=menu)
        write_install_info(target, manifest, exe_sha,
                           state["uninstaller"])
        return {"artifact_path": app_dst, "checksum": exe_sha}

    def integration(_context):
        return (os.path.isfile(installed_exe)
                and payload_mod.sha256_file(installed_exe) == exe_sha)

    def control(_context):
        return os.path.isfile(os.path.join(target, "engine", "python",
                                           "python.exe"))

    meta = {
        "version": manifest["version"],
        "exe": installed_exe,
        "action": action or ("update" if update else "install"),
    }
    snapshot = _snapshot_install_info(target)
    succeeded = False
    try:
        result = adapter.run(
            candidate_manifest=candidate,
            artifact_source=os.path.join(staging, "app", "Auraloom.exe"),
            activation=activate,
            integration_check=integration,
            control_operation=control,
            context={"target": target},
            result_meta=meta)
        succeeded = True
    except UpdateCancelled:
        _restore_install_info(target, snapshot)
        raise
    except Exception:
        _restore_install_info(target, snapshot)
        raise
    finally:
        if not succeeded and os.path.isdir(engine_previous):
            # Откат ядра покрывает app/; движок возвращаем сами.
            _rm(os.path.join(target, "engine"))
            os.replace(engine_previous, os.path.join(target, "engine"))
    _rm(engine_previous)
    result["shortcuts"] = state["shortcuts"]
    result["uninstall"] = state["uninstaller"]
    return result


def install(package_dir: str, target: str, *, update: bool = False,
            update_engine: bool = True, progress=None,
            exe_sha_expected: str = "", shortcuts_enabled: bool = True,
            shortcuts_desktop: bool | None = None,
            shortcuts_menu: bool | None = None,
            uninstaller_source: str = "", cancel_token=None,
            action: str = "") -> dict:
    """Установить/обновить. Возвращает {'version', 'exe', 'action'}.

    `progress` вызывается только как `progress(percent: int, stage: str)`,
    без позиционных вариантов с одним аргументом.

    Обновление существующей установки идёт через Component Lifecycle
    (`lifecycle_adapter`): ядро владеет backup/rollback/commit, этот модуль
    распаковывает пакет и выполняет файловую активацию.
    """
    raw_report = progress or (lambda percent, stage: None)
    last_percent = [-1]

    def monotonic_report(percent, stage):
        # Общий прогресс установки монотонен: стадии Component Lifecycle
        # выполняются после распаковки и не должны откатывать шкалу назад.
        try:
            percent = int(percent)
        except (TypeError, ValueError):
            return
        if percent <= last_percent[0]:
            return
        last_percent[0] = percent
        raw_report(percent, stage)
    report = monotonic_report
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
    try:
        _rm(staging)
        os.makedirs(staging, exist_ok=True)

        if update:
            # Метка транзакции: сам backup делает ядро перед активацией.
            report(14, "резервная копия")

        app_zip = _find_payload_zip(package_dir, payload_mod.APP_ZIP)
        report(20, "распаковка приложения")
        _extract(app_zip, staging, "app", report, base=20, span=35,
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
            _extract(engine_zip, staging, "engine", report, base=55, span=30,
                     stage="распаковка движка")

        new_exe = os.path.join(staging, "app", "Auraloom.exe")
        if not os.path.isfile(new_exe):
            raise InstallError("в пакете нет app/Auraloom.exe")
        exe_sha = payload_mod.sha256_file(new_exe)
        wanted = exe_sha_expected or manifest["app"].get("exe_sha256", "")

        if update:
            return _install_update(
                target, manifest, staging, exe_sha, report, update=update,
                action=action, wanted_sha=wanted,
                shortcuts_enabled=shortcuts_enabled,
                shortcuts_desktop=shortcuts_desktop,
                shortcuts_menu=shortcuts_menu,
                uninstaller_source=uninstaller_source,
                cancel_token=cancel_token)

        if wanted and exe_sha != wanted:
            raise InstallError(
                "Auraloom.exe в пакете не совпадает с манифестом")

        installed_uninstaller, made_shortcuts = _apply_files(
            target, manifest, staging, exe_sha, report,
            shortcuts_enabled=shortcuts_enabled,
            shortcuts_desktop=shortcuts_desktop,
            shortcuts_menu=shortcuts_menu,
            uninstaller_source=uninstaller_source)

        installed_exe = os.path.join(target, "app", "Auraloom.exe")
        if not os.path.isfile(installed_exe) or \
                payload_mod.sha256_file(installed_exe) != exe_sha:
            raise InstallError("после установки EXE не совпадает")
        if not os.path.isfile(os.path.join(target, "engine", "python",
                                           "python.exe")):
            raise InstallError("после установки нет engine/python")
        report(100, "завершение")
        return {"version": manifest["version"], "exe": installed_exe,
                "action": action or ("update" if update else "install"),
                "uninstall": installed_uninstaller,
                "shortcuts": made_shortcuts}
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
    for attempt in range(3):
        for name in ("app", "engine", ".backup", ".staging",
                     ".engine.previous"):
            _rm(os.path.join(target, name))
        left = any(os.path.isdir(os.path.join(target, name))
                   for name in ("app", "engine"))
        if not left:
            break
        # Файлы заняты: движок мог пережить закрытие окна — добить по пути.
        _close_running(target)
        time.sleep(0.5)
    for name in (INSTALL_INFO, "README_BETA.txt", "checksums.json",
                 "write-test.tmp"):
        _rm(os.path.join(target, name))
    removed_shortcuts = shortcuts.remove()
    # Деинсталлятор — копия Setup.exe; запущенный файл Windows не отдаёт.
    _delete_self_later(os.path.join(target, UNINSTALLER))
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
            "user_data": data_dir, "action": "uninstall",
            "shortcuts_removed": removed_shortcuts}
