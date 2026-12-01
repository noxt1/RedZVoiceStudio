"""Ярлыки Windows: рабочий стол и меню «Пуск».

Используется WScript.Shell через PowerShell (без сторонних пакетов).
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


def create(target_exe: str, desktop: bool = True,
           start_menu: bool = True) -> list[str]:
    made = []
    if not os.path.isfile(target_exe):
        return made
    workdir = os.path.dirname(target_exe)
    icon = f"{target_exe},0"
    places = []
    if desktop:
        desk = os.path.join(os.path.expanduser("~"), "Desktop")
        places.append(desk)
    if start_menu:
        appdata = os.environ.get("APPDATA", "")
        if appdata:
            places.append(os.path.join(
                appdata, "Microsoft", "Windows", "Start Menu", "Programs"))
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
        if _ps(script) and os.path.exists(lnk):
            made.append(lnk)
    return made


def remove() -> None:
    paths = []
    desk = os.path.join(os.path.expanduser("~"), "Desktop", "Auraloom.lnk")
    paths.append(desk)
    appdata = os.environ.get("APPDATA", "")
    if appdata:
        paths.append(os.path.join(appdata, "Microsoft", "Windows",
                                  "Start Menu", "Programs", "Auraloom.lnk"))
    for path in paths:
        try:
            if os.path.isfile(path):
                os.remove(path)
        except Exception:  # noqa: BLE001
            pass
