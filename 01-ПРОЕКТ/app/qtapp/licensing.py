"""Мост между Qt-приложением и tools/release_policy.py."""

from __future__ import annotations

import os
import sys

import studio_paths as sp

_TOOLS = os.path.join(sp.resource_dir(), "tools")
if _TOOLS not in sys.path:
    sys.path.insert(0, _TOOLS)

import release_policy as policy  # noqa: E402

DEFAULT_ENGINE = policy.DEFAULT_ENGINE
CPML_ENGINE = policy.CPML_ENGINE
ALL_ENGINES = policy.ALL_ENGINES
CPML_LICENSE = policy.CPML_LICENSE
CPML_URL = policy.CPML_URL
COMMERCIAL = policy.COMMERCIAL
RESEARCH = policy.RESEARCH

STEAM_RELEASE = policy.is_steam_release()


def _workspace() -> str:
    return sp.workspace()


def cpml_accepted() -> bool:
    return policy.cpml_accepted(_workspace())


def accept_cpml() -> dict:
    return policy.accept_cpml(_workspace())


def revoke_cpml() -> None:
    policy.revoke_cpml(_workspace())


def engine_allowed(engine_id: str) -> bool:
    return policy.engine_allowed(engine_id, _workspace())


def current_edition() -> str:
    return policy.current_edition()


def is_commercial_edition() -> bool:
    return policy.is_commercial_edition()


def edition_engines() -> tuple[str, ...]:
    """Allowlist движков редакции из единого источника release_policy."""
    return policy.edition_engines()


def export_edition_env(env: dict | None = None) -> dict:
    """Передать редакцию дочернему процессу движка.

    Маркер сборки (``steam_release.flag``/``commercial_release.flag``)
    видит только frozen EXE GUI. ``engine/python.exe`` запускается не
    frozen и без этой переменной определил бы редакцию как ``research``.
    В research ничего не пишем: это значение по умолчанию.
    """
    env = os.environ if env is None else env
    if policy.is_commercial_edition():
        env[policy.EDITION_ENV] = policy.COMMERCIAL
    return env


def blocked_reason(engine_id: str) -> str:
    return policy.blocked_reason(engine_id, _workspace())


def sanitize_engine(engine_id: str) -> str:
    return policy.sanitize_engine(engine_id, _workspace())
