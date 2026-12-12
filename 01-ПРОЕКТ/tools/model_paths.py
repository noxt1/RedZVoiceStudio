"""Единый резолвер каталога моделей Auraloom.

Один физический кэш на всю установку. Порядок поиска (первый заданный
побеждает):

1. ``HF_HUB_CACHE``          — стандартная переменная huggingface_hub;
2. ``HUGGINGFACE_HUB_CACHE``  — старый псевдоним;
3. ``AURALOOM_MODEL_HOME``    — собственная переменная Auraloom;
4. ``HF_HOME``               — общий дом HF (кэш в ``<HF_HOME>/hub``);
5. значение по умолчанию: ``<проект>\\.local\\models\\hub`` из исходников,
   ``%LOCALAPPDATA%\\Auraloom\\models\\hub`` в собранном приложении.

``TRANSFORMERS_CACHE`` сознательно не учитывается: современные transformers
и huggingface_hub его больше не читают, а учитывать «мёртвую» переменную
значило бы показывать путь, по которому ничего не скачивается.

Модели и веса никогда не попадают в Git: ``.local/`` и весовые расширения
исключены в ``.gitignore``.
"""

from __future__ import annotations

import os
import sys

STORE_DIRNAME = ".local"
MODELS_DIRNAME = "models"
ENV_HOME = "AURALOOM_MODEL_HOME"


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def project_root() -> str:
    """Корень репозитория: tools/ -> 01-ПРОЕКТ/ -> корень."""
    return os.path.dirname(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))))


def _expand(value: str) -> str:
    return os.path.expanduser(os.path.expandvars(str(value).strip()))


def default_model_home() -> str:
    """Где store живёт, если ничего не задано."""
    if is_frozen():
        base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
        return os.path.join(base, "Auraloom", MODELS_DIRNAME)
    return os.path.join(project_root(), STORE_DIRNAME, MODELS_DIRNAME)


def model_home() -> str:
    """Канонический ``AURALOOM_MODEL_HOME`` (без побочных эффектов)."""
    value = os.environ.get(ENV_HOME)
    if value and value.strip():
        return _expand(value)
    return default_model_home()


def hf_hub_dir() -> str:
    """Каталог HF-кэша ровно так, как его увидит huggingface_hub."""
    for key in ("HF_HUB_CACHE", "HUGGINGFACE_HUB_CACHE"):
        value = os.environ.get(key)
        if value and value.strip():
            return _expand(value)
    home = os.environ.get(ENV_HOME)
    if home and home.strip():
        return os.path.join(_expand(home), "hub")
    hf_home = os.environ.get("HF_HOME")
    if hf_home and hf_home.strip():
        return os.path.join(_expand(hf_home), "hub")
    return os.path.join(default_model_home(), "hub")


def apply_env(env: dict | None = None) -> str:
    """Прописать store в окружение (не перетирая явные настройки).

    Возвращает итоговый hub-каталог. Вызывается на старте GUI и движка,
    чтобы все дочерние процессы (загрузчик, TTS-бэкенды, transformers)
    видели тот же кэш, что и Model Manager.
    """
    target = os.environ if env is None else env
    hub = hf_hub_dir()
    target.setdefault("HF_HUB_CACHE", hub)
    target.setdefault(ENV_HOME, model_home())
    return hub


def repo_dir(repo: str, hub: str = "") -> str:
    """Каталог репозитория модели в HF-кэше."""
    base = hub or hf_hub_dir()
    return os.path.join(base, "models--" + str(repo).replace("/", "--"))
