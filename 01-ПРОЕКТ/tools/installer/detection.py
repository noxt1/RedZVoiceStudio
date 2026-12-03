"""Обнаружение установленного Auraloom.

Источники: HKCU\\Software\\Auraloom (InstallDir, Version), затем известные
пути. Установка считается валидной, если есть install.json и Auraloom.exe.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass

REG_KEY = r"Software\Auraloom"
INSTALL_INFO = "install.json"


def reg_key() -> str:
    """Ключ реестра; env-переопределение нужно для изолированных тестов.

    По умолчанию — `Software\\Auraloom`, то есть поведение обычной установки
    не меняется. Тесты обязаны задать свой ключ, чтобы не переписать
    установку владельца.
    """
    return os.environ.get("AURALOOM_REG_KEY") or REG_KEY


@dataclass
class Installation:
    path: str
    version: str = ""
    exe: str = ""
    valid: bool = False
    user_data: str = ""

    @property
    def exe_exists(self) -> bool:
        return bool(self.exe) and os.path.isfile(self.exe)


def _reg_read():
    try:
        import winreg
    except Exception:  # noqa: BLE001
        return None
    try:
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, reg_key())
    except OSError:
        return None
    values = {}
    try:
        for name in ("InstallDir", "Version", "UninstallString"):
            try:
                values[name] = str(winreg.QueryValueEx(key, name)[0])
            except OSError:
                pass
    finally:
        key.Close()
    return values


def _known_paths() -> list[str]:
    paths = []
    local = os.environ.get("LOCALAPPDATA", "")
    program_files = os.environ.get("ProgramFiles", r"C:\Program Files")
    if local:
        paths.append(os.path.join(local, "Programs", "Auraloom"))
        # Старый формат установки: %LOCALAPPDATA%\Auraloom\app\Auraloom.exe.
        # Без этого пути обновление считало систему чистой, ставилось
        # рядом, и пользователь удалял прежнюю версию вручную.
        paths.append(os.path.join(local, "Auraloom"))
    paths.append(os.path.join(program_files, "Auraloom"))
    return paths


def read_install(path: str) -> Installation:
    info_path = os.path.join(path, INSTALL_INFO)
    data = {}
    if os.path.isfile(info_path):
        try:
            with open(info_path, encoding="utf-8") as fh:
                data = json.load(fh)
        except Exception:  # noqa: BLE001
            data = {}
    exe = data.get("exe") or os.path.join(path, "app", "Auraloom.exe")
    if not os.path.isfile(exe):
        candidate = os.path.join(path, "Auraloom.exe")
        exe = candidate if os.path.isfile(candidate) else exe
    return Installation(
        path=path,
        version=str(data.get("version", "")),
        exe=exe,
        valid=os.path.isfile(exe),
        user_data=str(data.get("user_data", "")),
    )


def detect(preferred: str = "") -> Installation | None:
    seen = []
    if preferred:
        seen.append(preferred)
    reg = _reg_read() or {}
    if reg.get("InstallDir"):
        seen.append(reg["InstallDir"])
    seen.extend(_known_paths())
    for path in seen:
        if not path or not os.path.isdir(path):
            continue
        inst = read_install(path)
        if not inst.version and reg.get("InstallDir") == path:
            inst.version = reg.get("Version", "")
        if inst.version or inst.valid:
            return inst
    return None


def default_target() -> str:
    local = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    return os.path.join(local, "Programs", "Auraloom")


def user_data_dir() -> str:
    """Пользовательские данные: %LOCALAPPDATA%\\Auraloom\\workspace."""
    local = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    return os.path.join(local, "Auraloom", "workspace")


def version_tuple(value: str) -> tuple:
    parts = []
    for chunk in (value or "").replace("-", ".").split("."):
        if chunk.isdigit():
            parts.append(int(chunk))
        else:
            parts.append(chunk)
    return tuple(parts)


def compare_versions(a: str, b: str) -> int:
    """-1/0/1 без падения на суффиксах вроде rc3."""
    ta, tb = version_tuple(a), version_tuple(b)
    for x, y in zip(ta, tb):
        if x == y:
            continue
        if isinstance(x, int) and isinstance(y, int):
            return -1 if x < y else 1
        return -1 if str(x) < str(y) else 1
    return (len(ta) > len(tb)) - (len(ta) < len(tb))
