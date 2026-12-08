"""Лицензионная политика релиза Auraloom.

Единый источник правды о том, какие TTS-движки можно предлагать, скачивать
и загружать в каждой редакции (edition):

* ``commercial`` (Steam/платная сборка) — только движки из
  ``COMMERCIAL_ENGINES``. XTTS-v2 запрещён безусловно: принятие CPML не
  снимает запрет. MOSS-TTS-Realtime исключён решением D-03.
* ``research`` (тестовая/исследовательская конфигурация) — все движки;
  XTTS-v2 дополнительно требует принятия CPML.

Редакция объявляется маркерами сборки: ``commercial_release.flag`` или
``steam_release.flag`` рядом с EXE/в ``_MEIPASS``, переменными
``AURALOOM_EDITION``/``AURALOOM_RELEASE``. Без маркеров (dev/test) действует
``research``: коммерческий режим всегда включается явно, а не по умолчанию.
"""

from __future__ import annotations

import json
import os
import sys
import time

# ZONOS3-Mini — Apache-2.0, 43 языка, обычный transformers. Это дефолт
# релиза; Qwen оставлен альтернативой, MOSS — только для research.
DEFAULT_ENGINE = "zonos3-mini"
CPML_ENGINE = "xtts"
MOSS_ENGINE = "moss-tts-realtime"

# --- Редакции и allowlist движков -----------------------------------------
COMMERCIAL = "commercial"
RESEARCH = "research"
EDITION_ENV = "AURALOOM_EDITION"
COMMERCIAL_MARKER = "commercial_release.flag"

# Единственный allowlist по редакциям. Всё остальное (каталог Model Manager,
# runtime loader, упаковка, CI-гейт) выводится из этих таблиц.
COMMERCIAL_ENGINES = (
    "qwen3-tts-0.6b",
    "qwen3-tts-1.7b",
    "zonos3-mini",
)
RESEARCH_ONLY_ENGINES = (MOSS_ENGINE, CPML_ENGINE)
EDITION_ENGINES = {
    COMMERCIAL: COMMERCIAL_ENGINES,
    RESEARCH: COMMERCIAL_ENGINES + RESEARCH_ONLY_ENGINES,
}

# Обратная совместимость с существующим кодом/тестами.
APACHE_ENGINES = tuple(e for e in EDITION_ENGINES[RESEARCH] if e != CPML_ENGINE)
ALL_ENGINES = EDITION_ENGINES[RESEARCH]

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


def _release_marker(name: str) -> bool:
    """Есть ли маркер рядом с EXE или в `_MEIPASS` (только в собранной сборке)."""
    if not getattr(sys, "frozen", False):
        return False
    bases = [getattr(sys, "_MEIPASS", ""), os.path.dirname(sys.executable)]
    return any(base and os.path.isfile(os.path.join(base, name))
               for base in bases)


def current_edition() -> str:
    """`commercial` или `research` для текущего процесса.

    Коммерческая редакция не отключается: Steam/коммерческий маркер или
    `AURALOOM_EDITION=commercial` сильнее любого research-окружения.
    """
    value = os.environ.get(EDITION_ENV, "").strip().lower()
    if value in ("commercial", "steam", "release", "production", "prod"):
        return COMMERCIAL
    if is_steam_release():
        return COMMERCIAL
    if _release_marker(COMMERCIAL_MARKER):
        return COMMERCIAL
    return RESEARCH


def is_commercial_edition() -> bool:
    return current_edition() == COMMERCIAL


def is_research_edition() -> bool:
    return not is_commercial_edition()


def edition_engines(edition: str | None = None) -> tuple[str, ...]:
    """Allowlist движков для редакции (по умолчанию текущей)."""
    return tuple(EDITION_ENGINES.get(edition or current_edition(), ()))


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


def engine_allowed(engine_id: str, workspace: str | None = None,
                   edition: str | None = None) -> bool:
    """Разрешён ли движок в редакции.

    Редакция проверяется ДО файла принятия CPML: в коммерческой редакции
    XTTS запрещён даже при наличии `cpml_acceptance.json`, а MOSS исключён
    решением D-03.
    """
    ed = edition or current_edition()
    if engine_id not in EDITION_ENGINES.get(ed, ()):
        return False
    if engine_id == CPML_ENGINE:
        return cpml_accepted(workspace)
    return True


def blocked_reason(engine_id: str, workspace: str | None = None,
                   edition: str | None = None) -> str:
    ed = edition or current_edition()
    if engine_id not in EDITION_ENGINES.get(ed, ()):
        if engine_id == CPML_ENGINE:
            return ("XTTS-v2 запрещён в коммерческой редакции: веса под "
                    "Coqui Public Model License не допускают коммерческое "
                    "использование, и принятие CPML не снимает запрет.")
        if engine_id == MOSS_ENGINE:
            return ("MOSS-TTS-Realtime исключён из коммерческой редакции "
                    "(решение D-03: экспериментальный, ~11 ГБ VRAM, "
                    "remote code).")
        return f"движок {engine_id!r} недоступен в редакции {ed!r}"
    if engine_id == CPML_ENGINE and not cpml_accepted(workspace):
        return ("XTTS-v2 распространяется по Coqui Public Model License "
                "(CPML). Примите лицензию, чтобы включить загрузку и синтез.")
    return ""


def available_engines(engine_ids, workspace: str | None = None,
                      edition: str | None = None) -> list[str]:
    return [eid for eid in engine_ids if engine_allowed(eid, workspace, edition)]


def sanitize_engine(engine_id: str, workspace: str | None = None,
                    edition: str | None = None) -> str:
    """Разрешённый id или Apache-дефолт. Никогда не возвращает запрещённый XTTS."""
    engine_id = (engine_id or "").strip()
    if engine_id in ALL_ENGINES and engine_allowed(engine_id, workspace, edition):
        return engine_id
    return DEFAULT_ENGINE


def release_label() -> str:
    if is_steam_release():
        return "steam"
    if is_commercial_edition():
        return "commercial"
    return "standard"
