"""Каталог моделей и языковых пакетов Auraloom.

Единый источник правды для движка (tools/live_translate.py) и интерфейса:
что за модели существуют, какие языки они покрывают, какие направления
перевода реально есть и из каких моделей состоит языковой пакет.

Важно: здесь НЕТ фиктивных вариантов. В `PAIRS` попадают только пары,
которые реально опубликованы в Helsinki-NLP (проверено запросами к
huggingface.co/api/models, 2026-11-16). Если пары нет напрямую, маршрут
строится через английский как язык-посредник — и это видно в описании.

Хранилище моделей — существующий кэш HuggingFace (`HF_HUB_CACHE`).
Отдельной системы хранения нет.

Разделяем три характеристики (их нельзя смешивать):
  1. языки распознавания (ASR);
  2. направления перевода (Translation);
  3. языки синтеза (TTS).
"""

from __future__ import annotations

import json
import os

try:
    import tts_backends
except Exception:  # noqa: BLE001
    tts_backends = None

try:
    import release_policy as policy
except Exception:  # noqa: BLE001
    policy = None

try:
    import model_paths
except Exception:  # noqa: BLE001
    model_paths = None

# ---------------------------------------------------------------------------
# Языки
# ---------------------------------------------------------------------------

# Языки, для которых строятся языковые пакеты (язык пользователя — ru).
LANG_TITLES: dict[str, str] = {
    "ru": "Русский",
    "en": "Английский",
    "es": "Испанский",
    "de": "Немецкий",
    "fr": "Французский",
    "it": "Итальянский",
    "pt": "Португальский",
    "zh": "Китайский",
    "ja": "Японский",
    "hi": "Хинди",
    "ar": "Арабский",
}

# Языки, которые понимает Whisper large-v3-turbo (общая мультиязычная ASR).
WHISPER_LANGS: set[str] = {
    "ru", "en", "es", "de", "fr", "it", "pt", "zh", "ja", "hi", "ar",
    "uk", "pl", "cs", "sk", "bg", "sr", "hr", "sl", "mk", "bs", "ro", "hu",
    "tr", "el", "nl", "da", "sv", "no", "fi", "et", "lv", "lt", "he", "fa",
    "bn", "ur", "ta", "th", "vi", "id", "ms", "tl", "ko", "ca", "gl",
}

# Языки XTTS-v2 (клонирование голоса). Китайский — только путунхуа (zh-cn),
# арабский — литературный; диалекты модель не различает.
XTTS_LANGS: set[str] = {
    "ru", "en", "es", "de", "fr", "it", "pt", "pl", "tr", "nl", "cs",
    "ar", "zh", "hu", "ko", "ja", "hi",
}

XTTS_LANG_CODES: dict[str, str] = {"zh": "zh-cn"}

# ---------------------------------------------------------------------------
# Направления перевода Helsinki-NLP/opus-mt (проверено на HF)
# ---------------------------------------------------------------------------

PAIRS: set[tuple[str, str]] = {
    ("en", "de"), ("en", "fr"), ("en", "it"), ("en", "zh"), ("en", "hi"),
    ("en", "ar"), ("en", "es"), ("en", "ru"),
    ("de", "en"), ("de", "fr"), ("de", "it"), ("de", "zh"), ("de", "ar"),
    ("de", "es"),
    ("fr", "en"), ("fr", "de"), ("fr", "ar"), ("fr", "es"), ("fr", "ru"),
    ("it", "en"), ("it", "de"), ("it", "fr"), ("it", "ar"), ("it", "es"),
    ("zh", "en"), ("zh", "de"), ("zh", "it"),
    ("ja", "en"), ("ja", "de"), ("ja", "fr"), ("ja", "it"), ("ja", "pt"),
    ("ja", "ar"), ("ja", "es"), ("ja", "ru"),
    ("hi", "en"),
    ("ar", "en"), ("ar", "de"), ("ar", "fr"), ("ar", "it"), ("ar", "es"),
    ("ar", "ru"),
    ("es", "en"), ("es", "de"), ("es", "fr"), ("es", "it"), ("es", "ar"),
    ("es", "ru"),
    ("ru", "en"), ("ru", "fr"), ("ru", "ar"), ("ru", "es"),
}

# Промежуточный язык для пар, у которых нет прямой модели.
PIVOT = "en"

# Снапшот opus-mt содержит и pytorch_model.bin, и tf_model.h5 (~295 МБ
# каждый). Это реальный объём загрузки, поэтому и показываем его.
MT_REPO_SIZE_MB = 600

# Лицензия — свойство КОНКРЕТНОЙ модели, а не семейства opus-mt.
# Раньше здесь стояло одно значение «CC-BY-4.0» на все пары; проверка карточек
# на Hugging Face (2026-12-01) показала, что это неверно: CC-BY-4.0 только у
# opus-mt-en-de, opus-mt-ru-en и opus-mt-zh-en, остальные 49 пар — Apache-2.0.
# Фактические лицензии лежат в `tools/mt_licenses.json` вместе с commit SHA,
# чтобы каждую можно было перепроверить, не заходя в код.
MT_LICENSE_FILE = "mt_licenses.json"
MT_LICENSE_UNKNOWN = "UNVERIFIED"


def _load_mt_licenses() -> dict[str, dict]:
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        MT_LICENSE_FILE)
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        models = data.get("models")
        return models if isinstance(models, dict) else {}
    except (OSError, ValueError):
        return {}


_MT_LICENSES = _load_mt_licenses()


def mt_license(repo: str) -> str:
    """Лицензия весов конкретной модели перевода.

    Возвращает «Apache-2.0» / «CC-BY-4.0» для проверенных репозиториев и
    `MT_LICENSE_UNKNOWN` для всех остальных: неизвестное не выдаём за
    разрешённое и не наследуем лицензию соседней модели.
    """
    info = _MT_LICENSES.get(repo) or {}
    value = str(info.get("license") or "").strip()
    if not value or value.lower() in ("other", "unknown"):
        return MT_LICENSE_UNKNOWN
    if value.lower() == "apache-2.0":
        return "Apache-2.0"
    if value.lower() == "cc-by-4.0":
        return "CC-BY-4.0"
    return value
ASR_SIZES_MB = {
    "mobiuslabsgmbh/faster-whisper-large-v3-turbo": 390,
    "Systran/faster-whisper-small": 480,
}
TTS_SIZE_MB = 1900
# Реальные объёмы скачивания (включая отдельный токенизатор Qwen).
TTS_REPO_SIZE_MB = {
    "tts-hub/XTTS-v2": TTS_SIZE_MB,
    "Qwen/Qwen3-TTS-12Hz-0.6B-Base": 1200,
    "Qwen/Qwen3-TTS-12Hz-1.7B-Base": 3400,
    "Qwen/Qwen3-TTS-Tokenizer-12Hz": 650,
    # Один safetensors: LM + кодек + спикер-энкодер (проверено по HF API).
    "Zyphra/ZONOS3-Mini-hf": 2300,
    "OpenMOSS-Team/MOSS-TTS-Realtime": 4500,
    "OpenMOSS-Team/MOSS-Audio-Tokenizer": 6800,
}


def repo_name(src: str, dst: str) -> str:
    return f"Helsinki-NLP/opus-mt-{src}-{dst}"


def route(src: str, dst: str) -> list[str] | None:
    """Модели перевода src -> dst (прямая пара или через английский).

    None — перевести нечем: такой пары нет и обходного пути тоже.
    Пустой список — перевод не нужен (языки совпадают).
    """
    src = (src or "").lower().strip()
    dst = (dst or "").lower().strip()
    if not src or not dst:
        return None
    if src == dst:
        return []
    if (src, dst) in PAIRS:
        return [repo_name(src, dst)]
    if src != PIVOT and dst != PIVOT and (src, PIVOT) in PAIRS \
            and (PIVOT, dst) in PAIRS:
        return [repo_name(src, PIVOT), repo_name(PIVOT, dst)]
    return None


def route_kind(src: str, dst: str) -> str:
    """'direct' | 'pivot' | 'none' — как строится маршрут."""
    chain = route(src, dst)
    if chain is None:
        return "none"
    if not chain:
        return "same"
    return "direct" if len(chain) == 1 else "pivot"


# ---------------------------------------------------------------------------
# Каталог моделей
# ---------------------------------------------------------------------------

ASR_MODELS: list[dict] = [
    {
        "id": "mobiuslabsgmbh/faster-whisper-large-v3-turbo",
        "type": "asr",
        "name": "Whisper large-v3-turbo",
        "repo": "mobiuslabsgmbh/faster-whisper-large-v3-turbo",
        "developer": "OpenAI Whisper / Mobius Labs (CT2)",
        "source": "huggingface.co",
        "description": "Мультиязычное распознавание со знаками препинания; "
                       "одна модель на все поддерживаемые языки.",
        "languages": sorted(WHISPER_LANGS),
        "license": "MIT",
        "size_mb": ASR_SIZES_MB["mobiuslabsgmbh/faster-whisper-large-v3-turbo"],
        "ram_mb": 1400,
        "vram_mb": 1020,
        "devices": ["CUDA", "CPU"],
    },
    {
        "id": "Systran/faster-whisper-small",
        "type": "asr",
        "name": "Whisper small (CT2)",
        "repo": "Systran/faster-whisper-small",
        "developer": "OpenAI Whisper / Systran (CT2)",
        "source": "huggingface.co",
        "description": "Лёгкая модель распознавания: быстрее и меньше VRAM, "
                       "но хуже пунктуация и полнота фраз.",
        "languages": sorted(WHISPER_LANGS),
        "license": "MIT",
        "size_mb": ASR_SIZES_MB["Systran/faster-whisper-small"],
        "ram_mb": 700,
        "vram_mb": 500,
        "devices": ["CUDA", "CPU"],
    },
]

def _tts_models() -> list[dict]:
    """Каталог TTS-движков: единый слой tools/tts_backends.py.

    Piper в каталоге нет: он удалён из продукта (см. CHANGELOG).
    """
    if tts_backends is not None:
        out: list[dict] = []
        for engine_id in tts_backends.engine_ids():
            spec = tts_backends.engine_spec(engine_id)
            out.append({
                "id": engine_id,
                "type": "tts",
                "name": spec["title"],
                "repo": spec["repo"],
                "extra_repos": list(spec.get("extra_repos") or []),
                "developer": spec.get("vendor") or spec["kind"],
                "source": "huggingface.co",
                "description": spec.get("note", ""),
                "languages": sorted(spec["languages"]),
                "license": spec["license"],
                "weights_redistributable": spec["weights_redistributable"],
                "streaming": spec["streaming"],
                "clone": spec["clone"],
                "size_mb": spec["size_mb"],
                "ram_mb": spec["ram_mb"],
                "vram_mb": spec["vram_mb"],
                "devices": list(spec["devices"]),
            })
        return out
    return [{
        "id": "xtts",
        "type": "tts",
        "name": "XTTS-v2",
        "repo": "tts-hub/XTTS-v2",
        "developer": "Coqui",
        "source": "huggingface.co",
        "description": "Клон голоса (резервное описание).",
        "languages": sorted(XTTS_LANGS),
        "license": "Coqui Public Model License (некоммерческая)",
        "size_mb": TTS_SIZE_MB,
        "ram_mb": 2600,
        "vram_mb": 2400,
        "devices": ["CUDA", "CPU"],
    }]


TTS_MODELS: list[dict] = _tts_models()


def mt_models() -> list[dict]:
    """Модели перевода, которые нужны для пользователя с языком ru.

    Показываем только те пары, что реально опубликованы (PAIRS), включая
    обратные направления: без них не переводится речь собеседника.
    """
    out: list[dict] = []
    seen: set[str] = set()
    pairs: list[tuple[str, str]] = []
    for code in LANG_TITLES:
        if code == "ru":
            continue
        if (code, "ru") in PAIRS:
            pairs.append((code, "ru"))
        if ("ru", code) in PAIRS:
            pairs.append(("ru", code))
    for src, dst in pairs:
        repo = repo_name(src, dst)
        if repo in seen:
            continue
        seen.add(repo)
        out.append({
            "id": repo,
            "type": "mt",
            "name": repo.split("/")[-1],
            "repo": repo,
            "developer": "Helsinki-NLP (Marian / OPUS)",
            "source": "huggingface.co",
            "description": f"Перевод {LANG_TITLES[src].lower()} → "
                           f"{LANG_TITLES[dst].lower()}.",
            "direction": f"{src}->{dst}",
            "languages": [src, dst],
            "license": mt_license(repo),
            "size_mb": MT_REPO_SIZE_MB,
            "ram_mb": 700,
            "vram_mb": 0,
            "devices": ["CPU", "CUDA"],
        })
    return out


def discovered() -> list[dict]:
    """Модели из обновляемого каталога HuggingFace (если он уже собран)."""
    try:
        import model_discovery
        return [m for m in model_discovery.load_models() if m.get("id")]
    except Exception:
        return []


def catalog() -> list[dict]:
    """Полный каталог: проверенные ASR + MT + TTS плюс найденные на HF.

    Проверенные записи идут первыми и не дублируются: у них точные
    требования, проверенные замером.
    """
    base = list(ASR_MODELS) + mt_models() + list(TTS_MODELS)
    seen = {m["id"] for m in base}
    extra = [m for m in discovered() if m.get("id") not in seen]
    return base + extra


def model_by_id(model_id: str) -> dict | None:
    """Найти модель по id каталога или по имени репозитория."""
    for item in catalog():
        if item["id"] == model_id or item.get("repo") == model_id:
            return item
    return None


def models_for_kind(kind: str) -> list[dict]:
    return [m for m in catalog() if m["type"] == kind]


# ---------------------------------------------------------------------------
# Языковые пакеты
# ---------------------------------------------------------------------------

def _unique(items):
    out = []
    for item in items:
        if item not in out:
            out.append(item)
    return out


def language_pack(code: str, user_lang: str = "ru") -> dict:
    """Что нужно, чтобы полноценно говорить с языком `code`.

    Пакет описывает зависимости, а не копии моделей: общая ASR-модель и
    язык-посредник en переиспользуются всеми пакетами.
    """
    code = (code or "").lower().strip()
    title = LANG_TITLES.get(code, code)
    to_user = route(code, user_lang) or []
    from_user = route(user_lang, code) or []
    repos = _unique(to_user + from_user)

    asr = ASR_MODELS[0]["repo"]
    # Пакет не должен тянуть XTTS: его веса требуют отдельного принятия
    # CPML. Для общего TTS берём Apache-дефолт релиза.
    default_id = getattr(policy, "DEFAULT_ENGINE", "zonos3-mini")
    tts_spec = tts_backends.engine_spec(default_id) if tts_backends else {}
    tts = tts_spec.get("repo", "Zyphra/ZONOS3-Mini-hf")
    tts_langs = set(tts_spec.get("languages") or XTTS_LANGS)
    tts_code = XTTS_LANG_CODES.get(code, code)

    return {
        "code": code,
        "title": title,
        "asr_supported": code in WHISPER_LANGS,
        "tts_supported": code in tts_langs,
        "tts_language": tts_code,
        "to_user": {"lang": user_lang, "models": to_user,
                    "kind": route_kind(code, user_lang)},
        "from_user": {"lang": code, "models": from_user,
                      "kind": route_kind(user_lang, code)},
        "models": repos,
        # общие модели (одна ASR и одна TTS на все пакеты)
        "shared_models": [asr, tts],
        "size_mb": sum(MT_REPO_SIZE_MB for _ in repos),
        "note": "" if route_kind(code, user_lang) != "none"
                else "нет прямого перевода на русский и через английский",
    }


def all_packs(user_lang: str = "ru") -> list[dict]:
    return [language_pack(code, user_lang)
            for code in LANG_TITLES if code != user_lang]


# ---------------------------------------------------------------------------
# Проверка установленности (общая с движком)
# ---------------------------------------------------------------------------

def hf_hub_dir() -> str:
    """Каталог кэша ровно так, как его понимает huggingface_hub.

    Раньше учитывался только `HF_HUB_CACHE`. Если пользователь (или
    другая программа) задал `HF_HOME` либо `HUGGINGFACE_HUB_CACHE`,
    huggingface_hub складывал модели туда, а реестр искал их в
    `~/.cache/huggingface/hub` и считал неустановленными.

    Теперь резолвер один на весь проект: `tools/model_paths.py` (в нём же
    `AURALOOM_MODEL_HOME` и канонический store `.local\\models`).
    """
    if model_paths is not None:
        return model_paths.hf_hub_dir()
    for key in ("HF_HUB_CACHE", "HUGGINGFACE_HUB_CACHE"):
        value = os.environ.get(key)
        if value and value.strip():
            return os.path.expanduser(os.path.expandvars(value.strip()))
    home = os.environ.get("HF_HOME")
    if home and home.strip():
        return os.path.join(os.path.expanduser(os.path.expandvars(
            home.strip())), "hub")
    return os.path.expanduser(os.path.join("~", ".cache", "huggingface",
                                           "hub"))


def cache_problem() -> str:
    """Почему в кэш нельзя писать (пустая строка — можно).

    Без этой проверки права/read-only диск давали в UI только хвост
    stderr загрузчика. Теперь причина называет путь и действие.
    """
    hub = hf_hub_dir()
    try:
        os.makedirs(hub, exist_ok=True)
    except OSError as exc:
        return (f"нет доступа к папке моделей {hub}: {exc.strerror or exc}. "
                "Выберите другую папку кэша (HF_HOME) или проверьте права")
    probe = os.path.join(hub, ".auraloom-write-test")
    try:
        with open(probe, "w", encoding="utf-8") as fh:
            fh.write("ok")
        os.remove(probe)
    except OSError as exc:
        return (f"папка моделей {hub} доступна только для чтения "
                f"({exc.strerror or exc}). Нужна запись без прав "
                "администратора: укажите другой HF_HOME")
    return ""


WEIGHT_SUFFIXES = (".bin", ".safetensors", ".pth", ".onnx", ".h5",
                   ".ckpt")


def _weights_ready(path: str) -> bool:
    """Файл весов реально скачан: не `.incomplete`, не пустой, не битая ссылка."""
    name = os.path.basename(path)
    if name.endswith(".incomplete") or not name.endswith(WEIGHT_SUFFIXES):
        return False
    try:
        return os.path.getsize(path) > 0
    except OSError:
        return False


def installed(name: str) -> bool:
    """Есть ли модель на диске целиком (ничего не скачивает).

    Недостаточно наличия каталога snapshot: отменённая или оборванная
    загрузка оставляет пустой/частичный снапшот, а недокачанный файл
    лежит в blobs как `*.incomplete`. Установленной считаем модель,
    у которой есть непустой файл весов вне `.incomplete`.
    """
    if not name:
        return False
    if os.path.isdir(name):
        try:
            return any(_weights_ready(os.path.join(root, f))
                       for root, _d, fs in os.walk(name) for f in fs)
        except Exception:
            return False
    base = os.path.join(hf_hub_dir(), "models--" + name.replace("/", "--"))
    snaps = os.path.join(base, "snapshots")
    if not os.path.isdir(snaps):
        return False
    for rev in os.listdir(snaps):
        if snapshot_complete(os.path.join(snaps, rev)):
            return True
    return False


def _real_size(path: str, seen: set) -> int:
    """Размер файла с разрешением симлинков и защитой от повторного учёта."""
    try:
        real = os.path.realpath(path)
        st = os.stat(real)  # следует по симлинку
    except OSError:
        return 0
    if not os.path.isfile(real):
        return 0
    key = (st.st_dev, st.st_ino) if getattr(st, "st_ino", 0) else real
    if key in seen:
        return 0
    seen.add(key)
    return int(st.st_size)


def disk_size_mb(name: str) -> float:
    """Сколько занимает модель в кэше (МБ).

    Учитываем реальные файлы snapshot с разрешением симлинков. HuggingFace
    может хранить данные в `blobs` и ссылаться на них из `snapshots`; при
    копировании файлы лежат прямо в snapshot. Один и тот же физический blob
    не считается дважды.
    """
    if os.path.isdir(name):
        roots = [name]
    else:
        base = os.path.join(hf_hub_dir(), "models--" + name.replace("/", "--"))
        roots = [base]
    seen: set = set()
    total = 0
    for root in roots:
        if not os.path.isdir(root):
            continue
        for cur, _dirs, files in os.walk(root):
            for f in files:
                total += _real_size(os.path.join(cur, f), seen)
    return round(total / (1024.0 * 1024.0), 1)


def is_ascii_path(path: str) -> bool:
    try:
        str(path).encode("ascii")
        return True
    except UnicodeEncodeError:
        return False


def short_path(path: str) -> str | None:
    """Короткий 8.3-путь Windows (ASCII) для пути с не-ASCII символами.

    На некоторых системах (отключённые 8.3-имена, сетевые/зашифрованные
    тома) GetShortPathNameW возвращает исходный длинный путь или пустую
    строку. Такой результат бесполезен для SentencePiece и должен
    считаться отсутствующим, чтобы сработал staging-каталог.
    """
    if os.name != "nt" or not path:
        return None
    try:
        import ctypes
        buf = ctypes.create_unicode_buffer(32768)
        n = ctypes.windll.kernel32.GetShortPathNameW(str(path), buf, len(buf))
        if 0 < n < len(buf):
            short = buf.value
            if short and os.path.exists(short) and is_ascii_path(short):
                return short
    except Exception:  # noqa: BLE001
        pass
    return None


def spm_staging_root() -> str:
    """Безопасный ASCII-каталог для токенизаторов, доступный обычному пользователю."""
    base = os.environ.get("PUBLIC") or os.path.join(
        os.path.splitdrive(os.path.expanduser("~"))[0] or "C:", "Users", "Public")
    root = os.path.join(base, "Auraloom", "spm_cache")
    os.makedirs(root, exist_ok=True)
    probe = os.path.join(root, ".write_test")
    with open(probe, "w", encoding="ascii") as fh:
        fh.write("ok")
    os.remove(probe)
    return root


def _main_revision(base: str) -> str:
    """Ревизия из `refs/main` (пустая строка, если файла нет)."""
    try:
        with open(os.path.join(base, "refs", "main"), encoding="utf-8") as fh:
            return fh.read().strip()
    except OSError:
        return ""


def local_revision(name: str) -> str:
    """Ревизия рабочего снапшота (`refs/main`) или пустая строка.

    Model Manager показывает её рядом с путём: «установлено» без ревизии
    скрывало бы, что на диске лежит другой снапшот, чем main.
    """
    if not name:
        return ""
    base = os.path.join(hf_hub_dir(), "models--" + name.replace("/", "--"))
    return _main_revision(base)


def snapshot_complete(folder: str) -> bool:
    """Снапшот пригоден к загрузке: есть config.json и непустые веса.

    Неполный снапшот (например, только `model.safetensors` из загрузки
    ревизии PR) выглядит установленной моделью, но transformers на нём
    падает: «Unrecognized model … Should have a `model_type` key in its
    config.json». Поэтому полнота проверяется здесь, а не в загрузчике.
    """
    if not folder or not os.path.isdir(folder):
        return False
    try:
        files = []
        for root, _dirs, names in os.walk(folder):
            files.extend(os.path.join(root, n) for n in names)
    except OSError:
        return False
    has_config = any(os.path.basename(p) == "config.json" for p in files)
    has_weights = any(_weights_ready(p) for p in files)
    return has_config and has_weights


def snapshot_dir(repo: str) -> str | None:
    """Каталог снапшота модели, готового к загрузке (иначе None).

    Порядок выбора: сначала ревизия `refs/main` — это то, что скачано как
    main; затем остальные каталоги по убыванию mtime. Возвращается только
    ПОЛНЫЙ снапшот (`snapshot_complete`). Раньше брался просто самый
    свежий по mtime: у `opus-mt-ru-es` неполный снапшот ревизии PR был
    новее полного, и движок грузил токенизатор из каталога без config.json.
    """
    if not repo or os.path.isdir(repo):
        return repo if (repo and os.path.isdir(repo)) else None
    base = os.path.join(hf_hub_dir(), "models--" + repo.replace("/", "--"))
    snaps = os.path.join(base, "snapshots")
    if not os.path.isdir(snaps):
        return None
    order = []
    main = _main_revision(base)
    if main:
        order.append(main)
    try:
        rest = sorted(
            (d for d in os.listdir(snaps)
             if os.path.isdir(os.path.join(snaps, d))),
            key=lambda d: os.path.getmtime(os.path.join(snaps, d)),
            reverse=True)
    except OSError:
        rest = []
    order.extend(rev for rev in rest if rev not in order)
    for rev in order:
        folder = os.path.join(snaps, rev)
        if snapshot_complete(folder):
            return folder
    return None


def snapshot_problem(repo: str) -> str:
    """Почему снапшот не годится к загрузке (пустая строка — годится).

    Сообщение говорит, чего именно не хватает: «нет config.json» после
    оборванной загрузки — это другой совет пользователю, чем «нет весов».
    """
    base = os.path.join(hf_hub_dir(), "models--" + repo.replace("/", "--"))
    snaps = os.path.join(base, "snapshots")
    if not os.path.isdir(snaps):
        return "модель не скачана"
    try:
        revs = sorted(os.listdir(snaps))
    except OSError:
        return "каталог снапшотов недоступен"
    problems = []
    for rev in revs:
        folder = os.path.join(snaps, rev)
        if not os.path.isdir(folder):
            continue
        names = []
        for root, _dirs, files in os.walk(folder):
            names.extend(os.path.join(root, n) for n in files)
        has_config = any(os.path.basename(p) == "config.json" for p in names)
        has_weights = any(_weights_ready(p) for p in names)
        missing = []
        if not has_config:
            missing.append("config.json")
        if not has_weights:
            missing.append("файла весов")
        if missing:
            problems.append("снапшот %s: нет %s"
                            % (rev[:8], " и ".join(missing)))
    return "; ".join(problems) if problems else "снапшот не найден"


def _stage_tokenizer_files(src: str) -> str | None:
    """Скопировать только файлы токенизатора в ASCII-каталог."""
    if not src or not os.path.isdir(src):
        return None
    try:
        root = spm_staging_root()
    except OSError:
        return None
    import hashlib, shutil
    key = hashlib.sha256(os.path.realpath(src).encode("utf-8",
                                                     "surrogatepass")).hexdigest()[:20]
    dest = os.path.join(root, key)
    os.makedirs(dest, exist_ok=True)
    tokens = ("tokenizer", "spm", "spiece", "sentencepiece", "vocab",
              "config", "special_tokens", "merges")
    copied = 0
    for name in os.listdir(src):
        full = os.path.join(src, name)
        if not os.path.isfile(full):
            continue
        low = name.lower()
        if not any(t in low for t in tokens):
            continue
        target = os.path.join(dest, name)
        try:
            if not os.path.isfile(target) or os.path.getsize(target) != os.path.getsize(full):
                shutil.copy2(full, target)
            copied += 1
        except OSError:
            continue
    return dest if copied else None


def spm_loadable_path(path_or_repo: str) -> str:
    """Путь, который SentencePiece может открыть (ASCII/8.3/staging)."""
    src = path_or_repo
    if not os.path.isdir(src):
        sd = snapshot_dir(src)
        if sd:
            src = sd
    if not src or not os.path.isdir(src):
        return path_or_repo
    if is_ascii_path(src):
        return src
    sp = short_path(src)
    if sp and is_ascii_path(sp):
        return sp
    staged = _stage_tokenizer_files(src)
    if staged:
        return staged
    return src
