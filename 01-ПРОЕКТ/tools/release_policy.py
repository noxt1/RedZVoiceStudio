"""Лицензионная политика релиза Auraloom.

Единое место, где решается, какие TTS-движки можно предлагать и загружать.
Apache-2.0 движки доступны всегда. XTTS-v2 требует отдельного принятия
Coqui Public Model License (CPML); без него движок нельзя ни выбрать, ни
скачать, ни загрузить.

Steam-сборка определяется маркером `steam_release.flag` рядом с EXE/в
`_MEIPASS` или переменной `AURALOOM_RELEASE=steam`. В ней default-движок —
Apache-2.0, а XTTS остаётся только явной опцией после принятия CPML.
"""

from __future__ import annotations

import json
import os
import sys
import time

# ZONOS3-Mini — Apache-2.0, 43 языка, обычный transformers. Это дефолт
# релиза; Qwen оставлен альтернативой, MOSS — экспериментальной.
DEFAULT_ENGINE = "zonos3-mini"
APACHE_ENGINES = (
    "qwen3-tts-0.6b",
    "qwen3-tts-1.7b",
    "zonos3-mini",
    "moss-tts-realtime",
)
CPML_ENGINE = "xtts"
ALL_ENGINES = APACHE_ENGINES + (CPML_ENGINE,)

CPML_LICENSE = "Coqui Public Model License 1.0"
CPML_URL = "https://coqui.ai/cpml"
ACCEPTANCE_FILE = "cpml_acceptance.json"
ACCEPTANCE_VERSION = 1
STEAM_MARKER = "steam_release.flag"


def is_steam_release() -> bool:
    """Явный Steam-профиль: env или маркер, положенный сборкой."""
    value = (os.environ.get("AURALOOM_RELEASE", "")
             or os.environ.get("AURALOOM_CHANNEL", "")).strip().lower()
    if value in ("steam", "1", "true", "yes"):
        return True
    if os.environ.get("AURALOOM_STEAM", "").strip().lower() in (
            "1", "true", "yes"):
        return True
    if getattr(sys, "frozen", False):
        bases = [getattr(sys, "_MEIPASS", ""), os.path.dirname(sys.executable)]
        for base in bases:
            if base and os.path.isfile(os.path.join(base, STEAM_MARKER)):
                return True
    return False


def workspace_dir(explicit: str | None = None) -> str:
    """Рабочая папка приложения (для файла принятия CPML)."""
    if explicit:
        return os.path.abspath(explicit)
    env = os.environ.get("AURALOOM_WORKSPACE", "").strip()
    if env:
        return os.path.abspath(env)
    base = os.environ.get("LOCALAPPDATA") or os.path.join(
        os.path.expanduser("~"), ".local", "share")
    return os.path.join(base, "Auraloom", "workspace")


def acceptance_path(workspace: str | None = None) -> str:
    return os.path.join(workspace_dir(workspace), ACCEPTANCE_FILE)


def read_cpml_acceptance(workspace: str | None = None) -> dict | None:
    """Прочитать принятие CPML. Невалидный/старый файл не считается."""
    path = acceptance_path(workspace)
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError, TypeError):
        return None
    if not isinstance(data, dict):
        return None
    if data.get("accepted") is not True:
        return None
    if data.get("license") != CPML_LICENSE:
        return None
    try:
        if int(data.get("version", 0)) < ACCEPTANCE_VERSION:
            return None
    except (TypeError, ValueError):
        return None
    return data


def cpml_accepted(workspace: str | None = None) -> bool:
    return read_cpml_acceptance(workspace) is not None


def accept_cpml(workspace: str | None = None, method: str = "ui") -> dict:
    """Записать явное принятие CPML (вызывается только по действию пользователя)."""
    path = acceptance_path(workspace)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    data = {
        "accepted": True,
        "license": CPML_LICENSE,
        "version": ACCEPTANCE_VERSION,
        "url": CPML_URL,
        "accepted_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "method": method,
        "engine": CPML_ENGINE,
    }
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    os.replace(tmp, path)
    return data


def revoke_cpml(workspace: str | None = None) -> None:
    try:
        os.remove(acceptance_path(workspace))
    except FileNotFoundError:
        pass


def engine_allowed(engine_id: str, workspace: str | None = None) -> bool:
    if engine_id == CPML_ENGINE:
        return cpml_accepted(workspace)
    return engine_id in ALL_ENGINES


def blocked_reason(engine_id: str, workspace: str | None = None) -> str:
    if engine_id == CPML_ENGINE and not cpml_accepted(workspace):
        return ("XTTS-v2 распространяется по Coqui Public Model License "
                "(CPML). Примите лицензию, чтобы включить загрузку и синтез.")
    return ""


def available_engines(engine_ids, workspace: str | None = None) -> list[str]:
    return [eid for eid in engine_ids if engine_allowed(eid, workspace)]


def sanitize_engine(engine_id: str, workspace: str | None = None) -> str:
    """Разрешённый id или Apache-дефолт. Никогда не возвращает запрещённый XTTS."""
    engine_id = (engine_id or "").strip()
    if engine_id in ALL_ENGINES and engine_allowed(engine_id, workspace):
        return engine_id
    return DEFAULT_ENGINE


def release_label() -> str:
    return "steam" if is_steam_release() else "standard"
