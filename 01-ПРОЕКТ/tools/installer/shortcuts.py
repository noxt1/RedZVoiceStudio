"""Ярлыки Windows: рабочий стол и меню «Пуск».

Используется WScript.Shell через PowerShell (без сторонних пакетов).
Каталоги берутся из User Shell Folders, а не из `~/Desktop`: папка может
быть перенаправлена в OneDrive, и тогда ярлык создавался (или удалялся)
не там, где его видит пользователь.
"""

from __future__ import annotations

import os
import subprocess

_CREATE = r"""
$ws = New-Object -ComObject WScript.Shell
$s = $ws.CreateShortcut('{lnk}')
$s.TargetPath = '{target}'
$s.WorkingDirectory = '{workdir}'
$s.IconLocation = '{icon}'
$s.Description = 'Auraloom'
$s.Save()
"""


def _ps(script: str) -> bool:
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        done = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
            capture_output=True, text=True, timeout=60,
            creationflags=flags)
        return done.returncode == 0
    except Exception:  # noqa: BLE001
        return False


_READ = r"""
$ws = New-Object -ComObject WScript.Shell
$s = $ws.CreateShortcut('{lnk}')
Write-Output ("TARGET=" + $s.TargetPath)
Write-Output ("WORKDIR=" + $s.WorkingDirectory)
Write-Output ("ICON=" + $s.IconLocation)
"""


def _shell_folder(name: str, fallback: str) -> str:
    """Системная папка из User Shell Folders (с перенаправлением)."""
    try:
        import winreg
        key = winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Explorer"
            r"\User Shell Folders")
        try:
            value = str(winreg.QueryValueEx(key, name)[0])
        finally:
            key.Close()
        path = os.path.expandvars(value)
        if os.path.isdir(path):
            return path
    except Exception:  # noqa: BLE001
        pass
    return fallback


def _desktop_dir() -> str:
    """Рабочий стол пользователя, даже если папка перенесена (OneDrive)."""
    return _shell_folder(
        "Desktop", os.path.join(os.path.expanduser("~"), "Desktop"))


def _start_menu_dir() -> str:
    """Меню «Пуск» → Programs, с учётом перенаправления папки."""
    appdata = os.environ.get("APPDATA", "")
    fallback = os.path.join(appdata, "Microsoft", "Windows", "Start Menu",
                            "Programs") if appdata else ""
    return _shell_folder("Programs", fallback)


def _notify_shell() -> None:
    """Сбросить кэш иконок Explorer: ярлык сразу получает свою иконку."""
    try:
        import ctypes
        # SHCNE_ASSOCCHANGED, SHCNF_IDLIST
        ctypes.windll.shell32.SHChangeNotify(0x08000000, 0x0000, None, None)
    except Exception:  # noqa: BLE001
        pass


def _read_back(lnk: str) -> dict:
    """Прочитать ярлык обратно: что Windows реально сохранила."""
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    script = _READ.format(lnk=lnk.replace("'", "''"))
    try:
        done = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
            capture_output=True, text=True, timeout=60, creationflags=flags)
    except Exception:  # noqa: BLE001
        return {}
    info = {}
    for line in (done.stdout or "").splitlines():
        if "=" in line:
            key, _, value = line.partition("=")
            info[key.strip()] = value.strip()
    return info


def verify(lnk: str, target_exe: str) -> bool:
    """Ярлык ведёт ровно на установленный EXE (а не на старый путь)."""
    if not os.path.isfile(lnk) or not os.path.isfile(target_exe):
        return False
    info = _read_back(lnk)
    target = info.get("TARGET", "")
    if not target:
        return False
    return (os.path.normcase(os.path.abspath(target))
            == os.path.normcase(os.path.abspath(target_exe)))


def create(target_exe: str, desktop: bool = True,
           start_menu: bool = True) -> list[str]:
    """Создать ярлыки и проверить их чтением обратно.

    Возвращает только подтверждённые ярлыки: появление файла ещё не
    значит, что он запускает установленную версию. Галочки Desktop и
    «Пуск» независимы: раньше при любой из них создавались оба.
    """
    made = []
    if not os.path.isfile(target_exe):
        return made
    workdir = os.path.dirname(target_exe)
    icon = f"{target_exe},0"
    places = []
    if desktop:
        places.append(_desktop_dir())
    if start_menu:
        menu = _start_menu_dir()
        if menu:
            places.append(menu)
    for folder in places:
        try:
            os.makedirs(folder, exist_ok=True)
        except Exception:  # noqa: BLE001
            continue
        lnk = os.path.join(folder, "Auraloom.lnk")
        script = _CREATE.format(lnk=lnk.replace("'", "''"),
                                target=target_exe.replace("'", "''"),
                                workdir=workdir.replace("'", "''"),
                                icon=icon.replace("'", "''"))
        if _ps(script) and verify(lnk, target_exe):
            made.append(lnk)
    if made:
        _notify_shell()
    return made


def _shortcut_paths() -> list[str]:
    """Все ярлыки, которые мог создать Auraloom (включая старый комплект)."""
    desk = os.path.join(_desktop_dir(), "Auraloom.lnk")
    menu = _start_menu_dir()
    paths = [desk]
    if menu:
        paths.extend([
            os.path.join(menu, "Auraloom.lnk"),
            os.path.join(menu, "Auraloom", "Auraloom.lnk"),
            os.path.join(menu, "Auraloom", "Удалить Auraloom.lnk"),
        ])
    return paths


def remove() -> list[str]:
    """Удалить ярлыки приложения во всех известных местах.

    Возвращает фактически удалённые файлы. Использует те же каталоги, что
    и создание: `~/Desktop` неверен при перенаправлении папки.
    """
    removed = []
    folders = set()
    menu = _start_menu_dir()
    for path in _shortcut_paths():
        try:
            if os.path.isfile(path):
                os.remove(path)
                removed.append(path)
                folders.add(os.path.dirname(path))
        except OSError:
            pass
    # Пустой подкаталог «Auraloom» в «Пуск» (формат старого установщика).
    if menu:
        sub = os.path.join(menu, "Auraloom")
        try:
            if os.path.isdir(sub) and not os.listdir(sub):
                os.rmdir(sub)
        except OSError:
            pass
    if removed:
        _notify_shell()
    return removed
