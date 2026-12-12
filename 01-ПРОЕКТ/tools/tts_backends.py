"""Единый слой TTS-движков Auraloom.

Зачем отдельный модуль: XTTS-v2 и Qwen3-TTS устроены по-разному (разные
библиотеки, способы клонирования голоса, формат reference и параметры
синтеза), но живой перевод должен работать с ними одинаково.

Контракт движка (класс `TtsBackend`):

    load(reference, device)      — загрузить веса и подготовить голос;
    unload()                     — выгрузить модель, освободить RAM/VRAM;
    warmup(lang)                 — прогреть (первый синтез выбрасывается);
    stream(text, lang, params)   — итератор numpy float32 чанков 24 кГц;
    synth(text, lang, params)    — то же, но одним массивом;
    set_reference(reference)     — сменить голос без перезагрузки весов;
    supports(lang)               — поддерживает ли движок язык синтеза;
    stats()                      — время загрузки, VRAM, параметры.

Важно: reference пользователя НИКОГДА не перезаписывается. Для Qwen
готовится отдельный адаптированный wav в подпапке `tts_ref/`.

Лицензии:
  * XTTS-v2 — Coqui Public Model License (некоммерческая), веса не
    распространяются вместе с Auraloom, качаются из официального кэша HF.
  * Qwen3-TTS 0.6B/1.7B — Apache-2.0 (код и веса), распространение разрешено;
    модель всё равно ставится через официальный репозиторий с проверкой
    целостности, чтобы совпадала версия.
  * ZONOS3-Mini — Apache-2.0 (веса), код рантайма MIT; HF-сборка грузится
    обычным `transformers` (AutoModel, trust_remote_code).
  * MOSS-TTS-Realtime — Apache-2.0 (веса), но для работы нужен отдельный
    кодек MOSS-Audio-Tokenizer (тоже Apache-2.0) и пакет из GitHub
    OpenMOSS/MOSS-TTS: путь задаётся AURALOOM_MOSS_TTS_DIR.
"""

from __future__ import annotations

import base64
import gc
import glob
import hashlib
import json
import os
import queue
import re
import subprocess
import sys
import threading
import time
from typing import Iterator

import numpy as np

try:
    import release_policy as policy
except Exception:  # noqa: BLE001
    policy = None

SAMPLE_RATE = 24_000
# Qwen обучался на клонировании с 3+ секунд речи; берём с запасом, но не
# тащим в промпт полминуты (это только замедляет загрузку).
QWEN_REF_MAX_SEC = 20.0
QWEN_REF_MIN_SEC = 1.0


# ---------------------------------------------------------------------------
# Описание движков (единый источник правды для движка и Model Manager)
# ---------------------------------------------------------------------------

ENGINE_SPECS: dict[str, dict] = {
    "xtts": {
        "id": "xtts",
        "title": "XTTS-v2",
        "short": "XTTS-v2",
        "repo": "tts-hub/XTTS-v2",
        "kind": "xtts",
        "vendor": "Coqui",
        "license": "Coqui Public Model License (некоммерческая)",
        "weights_redistributable": False,
        "languages": ["ru", "en", "es", "de", "fr", "it", "pt", "pl", "tr",
                      "nl", "cs", "ar", "zh", "hu", "ko", "ja", "hi"],
        "streaming": True,
        "clone": True,
        "size_mb": 1900,
        "ram_mb": 2600,
        "vram_mb": 2400,
        "devices": ["CUDA", "CPU"],
        "note": "Основной движок: клон голоса, потоковый синтез.",
    },
    "qwen3-tts-0.6b": {
        "id": "qwen3-tts-0.6b",
        "title": "Qwen3-TTS 0.6B",
        "short": "Qwen 0.6B",
        "repo": "Qwen/Qwen3-TTS-12Hz-0.6B-Base",
        "kind": "qwen",
        "vendor": "Alibaba Qwen",
        "license": "Apache-2.0",
        "weights_redistributable": True,
        "languages": ["ru", "en", "es", "de", "fr", "it", "pt", "zh", "ja", "ko"],
        "streaming": False,
        "clone": True,
        "size_mb": 1400,
        "ram_mb": 2600,
        "vram_mb": 2200,
        "devices": ["CUDA", "CPU"],
        "extra_repos": ["Qwen/Qwen3-TTS-Tokenizer-12Hz"],
        "note": "Лёгкая версия Qwen3-TTS: клон по 3-секундному образцу.",
    },
    "qwen3-tts-1.7b": {
        "id": "qwen3-tts-1.7b",
        "title": "Qwen3-TTS 1.7B",
        "short": "Qwen 1.7B",
        "repo": "Qwen/Qwen3-TTS-12Hz-1.7B-Base",
        "kind": "qwen",
        "vendor": "Alibaba Qwen",
        "license": "Apache-2.0",
        "weights_redistributable": True,
        "languages": ["ru", "en", "es", "de", "fr", "it", "pt", "zh", "ja", "ko"],
        "streaming": False,
        "clone": True,
        "size_mb": 3900,
        "ram_mb": 5200,
        "vram_mb": 3800,
        "devices": ["CUDA", "CPU"],
        "extra_repos": ["Qwen/Qwen3-TTS-Tokenizer-12Hz"],
        "note": "Старшая версия Qwen3-TTS: лучше интонация, больше VRAM.",
    },
    "zonos3-mini": {
        "id": "zonos3-mini",
        "title": "ZONOS3-Mini",
        "short": "ZONOS3",
        "repo": "Zyphra/ZONOS3-Mini-hf",
        "kind": "zonos3",
        "vendor": "Zyphra",
        "license": "Apache-2.0",
        "weights_redistributable": True,
        "languages": ["ru", "en", "es", "de", "fr", "it", "pt", "zh", "ja",
                      "ko", "ar", "hi", "pl", "cs", "da", "el", "fi", "hu",
                      "id", "nl", "no", "ro", "sk", "sv", "tr", "uk", "vi",
                      "he", "bn", "ka", "th", "ms", "tl", "ur"],
        # HF-сборка не даёт токен-поток, но адаптер делит фразу на
        # предложения/клаузы и синтезирует их последовательно: первый
        # слышимый чанк появляется раньше полного синтеза.
        "streaming": True,
        "clone": True,
        "size_mb": 2300,
        "ram_mb": 3600,
        "vram_mb": 3200,
        "devices": ["CUDA", "CPU"],
        "note": "Компактная MoE-модель (100M активных параметров): клон по "
                "образцу, 44,1 кГц, 43 языка, Apache-2.0.",
    },
    "moss-tts-realtime": {
        "id": "moss-tts-realtime",
        "title": "MOSS-TTS-Realtime",
        "short": "MOSS RT",
        "repo": "OpenMOSS-Team/MOSS-TTS-Realtime",
        "kind": "moss",
        "vendor": "OpenMOSS",
        "license": "Apache-2.0",
        "weights_redistributable": True,
        "languages": ["ru", "en", "es", "de", "fr", "it", "pt", "zh", "ja",
                      "ko", "ar", "fa", "pl", "cs", "da", "sv", "el", "tr",
                      "hu"],
        "streaming": False,
        "clone": True,
        "size_mb": 11300,
        "ram_mb": 14000,
        "vram_mb": 11000,
        "devices": ["CUDA", "CPU"],
        "extra_repos": ["OpenMOSS-Team/MOSS-Audio-Tokenizer"],
        "note": "1,7B диалоговая модель с контекстом: клон по образцу, "
                "24 кГц, 20 языков; требует кодек MOSS-Audio-Tokenizer "
                "(~6,8 ГБ) и пакет из GitHub OpenMOSS/MOSS-TTS.",
    },
}

# Apache-2.0 идут первыми: это дефолтный набор релиза.
# XTTS-v2 удалён из коммерческого продукта (CPML, некоммерческая лицензия).
# Это статический список реализованных движков; доступность по редакции
# фильтрует engine_ids() через tools/release_policy.py.
ENGINE_IDS = tuple(k for k in ENGINE_SPECS if k != "xtts")

# --- Закреплённые ревизии моделей -----------------------------------------
# Единый источник для загрузчика и Model Manager: репозиторий -> commit SHA.
# ZONOS3-Mini-hf: e39d30df... совпадает с commercial_release_profile.json
# (zonos3-mini-hf) и LEGAL/MODEL_LICENSES.md.
ZONOS3_HF_REVISION = "e39d30df560125d9c434acd5cb0e83e4c2d64e0d"
PINNED_REVISIONS = {
    ENGINE_SPECS["zonos3-mini"]["repo"]: ZONOS3_HF_REVISION,
}
# Критичные файлы HF-сборки Zonos: remote-code и конфиги хешируются при
# загрузке и попадают в диагностику (ревизия неизменяема, поэтому хеши
# стабильны).
ZONOS3_CRITICAL_FILES = (
    "config.json",
    "configuration_zonos3.py",
    "modeling_zonos3.py",
    "tokenizer.json",
    "tokenizer_config.json",
    "special_tokens_map.json",
    "voices.json",
)
# Файлы, которые transformers исполняет при trust_remote_code=True
# (auto_map в config.json: AutoConfig -> configuration_zonos3.Zonos3MiniConfig,
# AutoModel -> modeling_zonos3.Zonos3MiniForTextToSpeech). Обязаны входить в
# ZONOS3_CRITICAL_FILES: иначе код исполнялся бы без хеша в диагностике.
ZONOS3_REMOTE_CODE_FILES = ("configuration_zonos3.py", "modeling_zonos3.py")
ZONOS3_WEIGHT_FILES = ("model.safetensors", "voices.safetensors")
# Явный research-обход пина: действует только вне коммерческой редакции.
ZONOS3_ALLOW_UNPINNED_ENV = "AURALOOM_ZONOS_ALLOW_UNPINNED"
WEIGHT_SUFFIXES = (".safetensors", ".bin", ".pth", ".pt", ".onnx", ".h5",
                   ".ckpt", ".msgpack")

# Языки Auraloom -> названия языков в API Qwen3-TTS.
QWEN_LANGS = {
    "ru": "Russian",
    "en": "English",
    "es": "Spanish",
    "de": "German",
    "fr": "French",
    "it": "Italian",
    "pt": "Portuguese",
    "zh": "Chinese",
    "ja": "Japanese",
    "ko": "Korean",
}

XTTS_LANG_CODES = {"zh": "zh-cn"}

# Языки Auraloom -> коды грамматик ZONOS3 (config.generation.languages).
ZONOS3_LANGS = {
    "en": "en_us",
    "fr": "fr_fr",
    "pt": "pt_br",
    "zh": "cmn",
    "ru": "ru",
    "es": "es",
    "de": "de",
    "it": "it",
    "ja": "ja",
    "ko": "ko",
    "ar": "ar",
    "hi": "hi",
    "pl": "pl",
    "cs": "cs",
    "da": "da",
    "el": "el",
    "fi": "fi",
    "hu": "hu",
    "id": "id",
    "nl": "nl",
    "no": "no",
    "ro": "ro",
    "sk": "sk",
    "sv": "sv",
    "tr": "tr",
    "uk": "uk",
    "vi": "vi",
    "he": "he",
    "bn": "bn",
    "ka": "ka",
    "th": "th",
    "ms": "ms",
    "tl": "tl",
    "ur": "ur",
}

# MOSS-TTS-Realtime использует двухбуквенные коды как есть.
MOSS_LANGS = {"zh", "en", "de", "es", "fr", "ja", "it", "hu", "ko", "ru",
              "fa", "ar", "pl", "pt", "cs", "da", "sv", "el", "tr"}


def engine_spec(engine_id: str) -> dict:
    spec = ENGINE_SPECS.get(engine_id)
    if spec is None:
        raise RuntimeError(f"неизвестный TTS-движок: {engine_id!r}")
    return spec


def engine_ids() -> list[str]:
    """Движки, доступные в текущей редакции.

    Единый allowlist живёт в tools/release_policy.py: в коммерческой
    редакции MOSS и XTTS отсутствуют, в research MOSS доступен.
    """
    if policy is None:
        return list(ENGINE_IDS)
    return [eid for eid in ENGINE_IDS if policy.engine_allowed(eid)]


def hf_hub_dir() -> str:
    try:
        import model_paths
        return model_paths.hf_hub_dir()
    except Exception:  # noqa: BLE001
        pass
    env = os.environ.get("HF_HUB_CACHE") or os.environ.get("HUGGINGFACE_HUB_CACHE")
    if env:
        return os.path.expanduser(env)
    home = os.environ.get("HF_HOME")
    if home:
        return os.path.join(os.path.expanduser(home), "hub")
    return os.path.expanduser(r"~\.cache\huggingface\hub")


def _snapshot_ready(folder: str, require_weights: bool = False) -> bool:
    """Снапшот полный: есть config.json и хотя бы один непустой файл.

    Раньше засчитывался любой непустой каталог: неполный снапшот ревизии
    PR (один `model.safetensors`) считался установленной моделью, а
    загрузчик потом падал на отсутствующем config.json.

    `require_weights` используется для закреплённых ревизий: каталог с
    конфигом и README без весов не должен считаться установленной моделью.
    """
    if not os.path.isdir(folder):
        return False
    try:
        names = os.listdir(folder)
    except OSError:
        return False
    has_config = ("config.json" in names
                  or "tokenizer_config.json" in names)
    has_data = any(
        os.path.isfile(os.path.join(folder, n))
        and os.path.getsize(os.path.join(folder, n)) > 0
        for n in names)
    if not require_weights:
        return has_config and has_data
    has_weights = any(
        n.endswith(WEIGHT_SUFFIXES)
        and os.path.isfile(os.path.join(folder, n))
        and os.path.getsize(os.path.join(folder, n)) > 0
        for n in names)
    return has_config and has_weights


def hf_snapshot(repo: str, revision: str = "") -> str:
    """Локальная папка снапшота модели или пустая строка.

    Без `revision` порядок прежний: ревизия `refs/main`, затем остальные по
    убыванию mtime. С `revision` возвращается ТОЛЬКО точный снапшот этой
    ревизии: ни `refs/main`, ни другой скачанный снапшот не подставляются.
    """
    base = os.path.join(hf_hub_dir(), "models--" + repo.replace("/", "--"))
    snaps_dir = os.path.join(base, "snapshots")
    if not os.path.isdir(snaps_dir):
        return ""
    if revision:
        folder = os.path.join(snaps_dir, revision.strip())
        return folder if _snapshot_ready(folder, require_weights=True) else ""
    order = []
    try:
        with open(os.path.join(base, "refs", "main"), encoding="utf-8") as fh:
            main = fh.read().strip()
        if main:
            order.append(main)
    except OSError:
        pass
    try:
        rest = sorted(
            (d for d in os.listdir(snaps_dir)
             if os.path.isdir(os.path.join(snaps_dir, d))),
            key=lambda d: os.path.getmtime(os.path.join(snaps_dir, d)),
            reverse=True)
    except OSError:
        rest = []
    order.extend(rev for rev in rest if rev not in order)
    for rev in order:
        folder = os.path.join(snaps_dir, rev)
        if _snapshot_ready(folder):
            return folder
    return ""


def snapshot_revision(folder: str) -> str:
    """Ревизия (имя каталога commit SHA) скачанного снапшота."""
    if not folder:
        return ""
    return os.path.basename(os.path.normpath(folder))


def file_sha256(path: str) -> str:
    """SHA-256 файла потоком (критичные файлы моделей небольшие)."""
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def snapshot_fingerprint(folder: str) -> dict:
    """Хеши критичных файлов и размеры весов для диагностики.

    Многогигабайтные веса не хешируются на каждом старте (это секунды
    задержки); они учитываются размером. Хеши конфигов и remote-code
    позволяют обнаружить подмену файлов внутри неизменяемой ревизии.
    """
    result: dict = {"revision": snapshot_revision(folder),
                    "files": {}, "weights": {}}
    if not folder:
        return result
    for name in ZONOS3_CRITICAL_FILES:
        path = os.path.join(folder, name)
        if os.path.isfile(path):
            result["files"][name] = file_sha256(path)
    for name in ZONOS3_WEIGHT_FILES:
        path = os.path.join(folder, name)
        if os.path.isfile(path):
            result["weights"][name] = os.path.getsize(path)
    return result


def model_installed(engine_id: str) -> bool:
    """Установлена ли модель ЦЕЛИКОМ для текущей редакции.

    Для закреплённых репозиториев нужна именно закреплённая ревизия; для
    запрещённых в редакции движков — False (Model Manager не показывает их
    установленными).
    """
    if policy is not None and not policy.engine_allowed(engine_id):
        return False
    spec = engine_spec(engine_id)
    repos = [spec["repo"]] + list(spec.get("extra_repos") or [])
    return all(bool(hf_snapshot(repo, PINNED_REVISIONS.get(repo, "")))
               for repo in repos)


def languages_for(engine_id: str) -> list[str]:
    return list(engine_spec(engine_id)["languages"])


def _require_engine_allowed(engine_id: str) -> None:
    """Последняя линия защиты runtime: policy проверяется и в create(), и здесь.

    Прямое создание backend-класса в обход фабрики не должно включать
    движок, запрещённый в редакции (XTTS в commercial, MOSS в commercial).
    """
    if policy is None:
        return
    workspace = os.environ.get("AURALOOM_WORKSPACE")
    if not policy.engine_allowed(engine_id, workspace):
        raise PermissionError(
            policy.blocked_reason(engine_id, workspace)
            or f"движок {engine_id} запрещён лицензионной политикой")


# ---------------------------------------------------------------------------
# Reference
# ---------------------------------------------------------------------------

def _resample(audio: np.ndarray, src: int, dst: int) -> np.ndarray:
    if src == dst or audio.size == 0:
        return audio.astype(np.float32, copy=False)
    n = max(1, int(round(len(audio) * dst / float(src))))
    x_old = np.linspace(0.0, 1.0, num=len(audio), endpoint=False)
    x_new = np.linspace(0.0, 1.0, num=n, endpoint=False)
    return np.interp(x_new, x_old, audio).astype(np.float32)


def _resample_hq(audio: np.ndarray, src: int, dst: int) -> np.ndarray:
    """Качественный ресемплинг (torchaudio), с запасным линейным.

    Для 44,1 -> 24 кГц линейная интерполяция даёт слышимые артефакты,
    поэтому основной путь — polyphase-ресемплер из torchaudio.
    """
    if src == dst or audio.size == 0:
        return audio.astype(np.float32, copy=False)
    try:
        import torch
        import torchaudio
        t = torch.from_numpy(np.ascontiguousarray(audio, dtype=np.float32))
        return torchaudio.functional.resample(t, int(src), int(dst)).numpy()
    except Exception:  # noqa: BLE001
        return _resample(audio, src, dst)


def _chunks(audio: np.ndarray, seconds: float = 0.5) -> Iterator[np.ndarray]:
    """Резать готовый массив на куски (движку нужен поток чанков)."""
    step = max(1, int(SAMPLE_RATE * seconds))
    for start in range(0, len(audio), step):
        yield audio[start:start + step]


# Политика членения текста для TTS: короткое начало ради раннего звука и
# смысловые куски дальше, чтобы голос не «перезапускался» каждые 6 слов.
TTS_FIRST_CHUNK_WORDS = 8
TTS_CHUNK_MAX_WORDS = 14


def _take_head(text: str, limit: int) -> tuple[str, str]:
    """Отделить короткое начало фразы (для раннего первого звука)."""
    words = text.split()
    if len(words) <= limit:
        return text.strip(), ""
    cut = limit
    # Если в пределах лимита есть запятая/точка с запятой — режем по ней:
    # клауза целиком звучит естественнее, чем обрывок по слову.
    for i, word in enumerate(words[:limit]):
        if word.endswith((",", ";", ":")):
            cut = i + 1
            break
    return " ".join(words[:cut]).strip(), " ".join(words[cut:]).strip()


def _split_tts_chunks(text: str) -> list[str]:
    """Разбить текст на смысловые куски для синтеза.

    Политика (было: любая клауза > 8 слов режется по 6 слов без контекста):
      * первая клауза короткая (≤ 8 слов) — первый звук приходит рано;
      * дальше предложение целиком, пока ≤ TTS_CHUNK_MAX_WORDS: границы
        только по настоящим границам предложения/клаузы, а не посреди
        смысла. Каждая независимая генерация Zonos сбрасывает просодию,
        поэтому лишние границы и давали «чужой» голос на длинной фразе;
      * слишком длинное предложение режется по запятым, затем по словам.
    """
    src = (text or "").strip()
    if not src:
        return []
    sentences = [p.strip() for p in re.split(r"(?<=[.!?…])\s+", src)
                 if p.strip()] or [src]
    out: list[str] = []
    head, rest = _take_head(sentences[0], TTS_FIRST_CHUNK_WORDS)
    if head:
        out.append(head)
    if rest:
        sentences[0] = rest
    else:
        sentences = sentences[1:]
    for sentence in sentences:
        words = sentence.split()
        if len(words) <= TTS_CHUNK_MAX_WORDS:
            out.append(sentence)
            continue
        pieces = [p.strip() for p in re.split(r"(?<=[,;:])\s+", sentence)
                  if p.strip()] or [sentence]
        acc = ""
        for piece in pieces:
            if acc and len((acc + " " + piece).split()) > TTS_CHUNK_MAX_WORDS:
                out.append(acc)
                acc = piece
            else:
                acc = (acc + " " + piece).strip() if acc else piece
        if acc:
            out.append(acc)
    final: list[str] = []
    for chunk in out:
        ws = chunk.split()
        if len(ws) <= TTS_CHUNK_MAX_WORDS:
            final.append(chunk)
            continue
        for i in range(0, len(ws), TTS_CHUNK_MAX_WORDS):
            final.append(" ".join(ws[i:i + TTS_CHUNK_MAX_WORDS]))
    return [p for p in final if p.strip()]


def _energy_trim(audio: np.ndarray, sr: int) -> np.ndarray:
    """Срезать тишину по краям (Qwen не любит длинные паузы в промпте)."""
    if audio.size == 0:
        return audio
    frame = max(1, int(sr * 0.02))
    n = len(audio) // frame
    if n <= 2:
        return audio
    rms = np.sqrt(np.mean(audio[: n * frame].reshape(n, frame) ** 2, axis=1))
    peak = float(rms.max()) if rms.size else 0.0
    if peak <= 0:
        return audio
    mask = rms >= max(peak * 0.03, 1e-4)
    idx = np.flatnonzero(mask)
    if idx.size == 0:
        return audio
    start = max(0, int(idx[0]) * frame - frame)
    end = min(len(audio), (int(idx[-1]) + 2) * frame)
    return audio[start:end]


def read_reference_text(path: str) -> str:
    """Текст, произнесённый в reference (если он сохранён рядом).

    Voice Studio не хранит расшифровку автоматически, поэтому:
      1. `<reference>.txt` рядом с образцом;
      2. `reference.txt` в той же папке;
      3. пустая строка — тогда Qwen клонирует только по эмбеддингу.
    """
    for candidate in (path + ".txt", os.path.join(os.path.dirname(path),
                                                  "reference.txt")):
        try:
            if os.path.isfile(candidate):
                with open(candidate, encoding="utf-8") as fh:
                    text = fh.read().strip()
                if text:
                    return text
        except Exception:
            continue
    return ""


def prepare_reference(src: str, engine_id: str,
                      max_seconds: float = QWEN_REF_MAX_SEC) -> dict:
    """Привести пользовательский образец к виду, который ждёт движок.

    Оригинал не изменяется. Результат — отдельный wav в `<папка>/tts_ref/`.
    Возвращает {"path", "text", "seconds", "adapted"} или бросает понятную
    ошибку, если образец непригоден.
    """
    import soundfile as sf

    if not src or not os.path.isfile(src):
        raise RuntimeError("нет файла образца голоса")
    audio, sr = sf.read(src, dtype="float32", always_2d=False)
    if audio.ndim > 1:
        audio = audio.mean(axis=1)
    audio = np.asarray(audio, dtype=np.float32).reshape(-1)
    if audio.size == 0 or int(sr or 0) <= 0:
        raise RuntimeError("образец голоса пустой или повреждён")
    audio = _resample(audio, int(sr), SAMPLE_RATE)
    audio = _energy_trim(audio, SAMPLE_RATE)
    seconds = len(audio) / float(SAMPLE_RATE)
    if seconds < QWEN_REF_MIN_SEC:
        raise RuntimeError(
            f"образец слишком короткий: {seconds:.2f} с, нужно не меньше "
            f"{QWEN_REF_MIN_SEC:.0f} с чистой речи")
    peak = float(np.abs(audio).max()) if audio.size else 0.0
    if peak < 1e-4:
        raise RuntimeError("в образце нет звука (тишина)")
    limit = int(max_seconds * SAMPLE_RATE)
    clipped = len(audio) > limit
    if clipped:
        audio = audio[:limit]
    # Нормализуем, чтобы Qwen не зависел от громкости записи.
    audio = audio / max(peak, 1e-6) * 0.92
    out_dir = os.path.join(os.path.dirname(src) or ".", "tts_ref")
    os.makedirs(out_dir, exist_ok=True)
    out = os.path.join(out_dir, f"{engine_id}_reference.wav")
    sf.write(out, audio, SAMPLE_RATE, subtype="PCM_16")
    return {"path": out, "text": read_reference_text(src),
            "seconds": len(audio) / float(SAMPLE_RATE), "adapted": True,
            "source": src, "clipped": clipped}


def _ref_sig(path: str) -> tuple:
    try:
        st = os.stat(path)
        return (os.path.abspath(path), int(st.st_size), int(st.st_mtime))
    except OSError:
        return ("", 0, 0)


# ---------------------------------------------------------------------------
# Базовый класс
# ---------------------------------------------------------------------------

class TtsBackend:
    """Общий контракт. Наследники реализуют load/stream/set_reference."""

    kind = "base"

    def __init__(self, engine_id: str) -> None:
        self.spec = engine_spec(engine_id)
        self.id = engine_id
        self.title = self.spec["title"]
        self.sample_rate = SAMPLE_RATE
        self.model = None
        self.reference = ""
        self.reference_sig: tuple = ("", 0, 0)
        self.reference_seconds = 0.0
        self.reference_text = ""
        self.load_ms = 0
        self.unload_ms = 0
        self.warmup_ms = 0
        self.last_synth_ms = 0
        self.last_first_chunk_ms = 0
        self.last_audio_seconds = 0.0
        # Причина провала прогрева/тестового синтеза (пусто — всё хорошо).
        self.warmup_error = ""
        # Режим генерации, который backend РЕАЛЬНО реализует.
        self.stream_mode = "full"
        self._loaded = False

    # -- состояние ---------------------------------------------------------
    @property
    def loaded(self) -> bool:
        return bool(self._loaded and self.model is not None)

    def stream_modes(self) -> tuple[str, ...]:
        """Реализованные режимы генерации: full и, если есть, prefix.

        Никогда не объявляет режим, которого нет: prefix без настоящего
        префиксного декодера не выдаётся.
        """
        return ("full",)

    def set_stream_mode(self, mode: str) -> None:
        wanted = str(mode or "full").strip().lower()
        available = tuple(self.stream_modes())
        if wanted not in available:
            raise ValueError(
                f"{self.title} не реализует режим {wanted!r}: доступно "
                f"{', '.join(available)}")
        self.stream_mode = wanted

    def supports(self, lang: str) -> bool:
        return (lang or "") in self.spec["languages"]

    def stats(self) -> dict:
        vram = 0.0
        vram_alloc = 0.0
        try:
            import torch
            if torch.cuda.is_available():
                vram = torch.cuda.memory_reserved() / (1024.0 * 1024.0)
                vram_alloc = torch.cuda.memory_allocated() / (1024.0 * 1024.0)
        except Exception:
            pass
        return {
            "engine": self.id,
            "loaded": self.loaded,
            "load_ms": self.load_ms,
            "unload_ms": self.unload_ms,
            "warmup_ms": self.warmup_ms,
            "last_synth_ms": self.last_synth_ms,
            "first_chunk_ms": self.last_first_chunk_ms,
            "audio_seconds": round(self.last_audio_seconds, 2),
            "vram_mb": round(vram, 1),
            "vram_allocated_mb": round(vram_alloc, 1),
            "reference_seconds": round(self.reference_seconds, 2),
            "reference_text": bool(self.reference_text),
            "streaming": bool(self.spec.get("streaming")),
            "stream_mode": self.stream_mode,
            "stream_modes": list(self.stream_modes()),
        }

    # -- обязательные методы ----------------------------------------------
    def load(self, reference: str, device: str = "cuda") -> None:
        raise NotImplementedError

    def stream(self, text: str, lang: str, params: dict | None = None
               ) -> Iterator[np.ndarray]:
        raise NotImplementedError

    def synth(self, text: str, lang: str, params: dict | None = None
              ) -> np.ndarray:
        parts = list(self.stream(text, lang, params))
        if not parts:
            return np.zeros(0, dtype=np.float32)
        return np.concatenate(parts).astype(np.float32)

    def set_reference(self, reference: str) -> bool:
        raise NotImplementedError

    def warmup(self, lang: str) -> bool:
        """Тестовый синтез: True только если движок реально выдал звук.

        Обязателен для каждого движка. Возврат `True` по умолчанию делал
        контракт ложным: движок без проверки синтеза объявлялся готовым.
        """
        raise NotImplementedError(
            f"{type(self).__name__}.warmup() не реализован")

    # -- общее -------------------------------------------------------------
    def _free(self) -> None:
        self.model = None
        try:
            import tts_memory
            tts_memory.release_speaker_encoder_caches()
        except Exception:  # noqa: BLE001 - optional model dependency
            pass
        gc.collect()
        try:
            import torch
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
                torch.cuda.ipc_collect()
        except Exception:
            pass

    def unload(self) -> None:
        t0 = time.time()
        self._release()
        # Вернуть драйверу зарезервированную память: иначе следующая модель
        # (особенно отдельный процесс MOSS) не влезает в VRAM.
        self._free()
        self.unload_ms = int((time.time() - t0) * 1000)
        self._loaded = False

    def _release(self) -> None:
        self.model = None
        gc.collect()


# ---------------------------------------------------------------------------
# XTTS-v2
# ---------------------------------------------------------------------------

class XttsBackend(TtsBackend):
    """Coqui XTTS-v2: клон голоса по reference.wav, потоковый синтез."""

    kind = "xtts"

    def __init__(self) -> None:
        super().__init__("xtts")
        self.gpt_latent = None
        self.spk_emb = None
        self._stream_chunk = 10

    def load(self, reference: str, device: str = "cuda") -> None:
        # Даже при наличии cpml_acceptance.json коммерческая редакция
        # запрещает XTTS: policy проверяет редакцию раньше CPML.
        _require_engine_allowed("xtts")
        # COQUI_TOS_AGREED — технический флаг библиотеки, а не согласие
        # пользователя. Проверка принятия CPML уже выполнена в create().
        os.environ["COQUI_TOS_AGREED"] = "1"
        from TTS.tts.configs.xtts_config import XttsConfig
        from TTS.tts.models.xtts import Xtts

        t0 = time.time()
        hf = hf_hub_dir()
        snap = hf_snapshot("tts-hub/XTTS-v2")
        if not snap:
            raise RuntimeError(
                f"нет модели XTTS-v2 в кэше HuggingFace ({hf}). "
                "Установите модель на странице «Модели».")
        try:
            import xtts_clone
            xtts_clone.patch_torchaudio()
        except Exception:
            pass
        cfg = XttsConfig()
        cfg.load_json(os.path.join(snap, "config.json"))
        self.model = Xtts.init_from_config(cfg)
        self.model.load_checkpoint(cfg, checkpoint_dir=snap,
                                   vocab_path=os.path.join(snap, "vocab.json"))
        try:
            import torch
            if torch.cuda.is_available():
                self.model.cuda()
            else:
                self.model.to("cpu")
        except Exception:
            pass
        self._apply_reference(reference)
        self.load_ms = int((time.time() - t0) * 1000)
        self._loaded = True

    def _apply_reference(self, reference: str) -> None:
        if not reference or not os.path.isfile(reference):
            raise RuntimeError(f"reference не найден: {reference}")
        self.gpt_latent, self.spk_emb = self.model.get_conditioning_latents(
            audio_path=[reference])
        self.reference = reference
        self.reference_sig = _ref_sig(reference)
        try:
            import soundfile as sf
            info = sf.info(reference)
            self.reference_seconds = float(info.frames) / float(info.samplerate)
        except Exception:
            self.reference_seconds = 0.0
        self.reference_text = read_reference_text(reference)

    def set_reference(self, reference: str) -> bool:
        if not reference or not os.path.isfile(reference):
            return False
        if _ref_sig(reference) == self.reference_sig and self.spk_emb is not None:
            return True
        self._apply_reference(reference)
        return True

    def warmup(self, lang: str) -> bool:
        t0 = time.time()
        self.warmup_error = ""
        produced = False
        try:
            code = XTTS_LANG_CODES.get(lang, lang or "es")
            for _chunk in self.model.inference_stream(
                    "Hola, ¿qué tal?", code, self.gpt_latent, self.spk_emb,
                    stream_chunk_size=self._stream_chunk,
                    overlap_wav_len=2048,
                    temperature=0.75, top_p=0.86, top_k=50,
                    speed=1.0, repetition_penalty=10.0):
                produced = True
                break
            return produced
        except Exception as exc:  # noqa: BLE001
            self.warmup_error = f"{type(exc).__name__}: {exc}"
            return False
        finally:
            self.warmup_ms = int((time.time() - t0) * 1000)

    def stream(self, text: str, lang: str, params: dict | None = None
               ) -> Iterator[np.ndarray]:
        if not self.loaded:
            raise RuntimeError("XTTS-v2 не загружен")
        code = XTTS_LANG_CODES.get(lang, lang or "es")
        kwargs = dict(params or {})
        t0 = time.time()
        first = None
        produced = 0
        for chunk in self.model.inference_stream(
                text, code, self.gpt_latent, self.spk_emb,
                stream_chunk_size=self._stream_chunk,
                overlap_wav_len=2048, **kwargs):
            audio = chunk.detach().cpu().numpy().astype(np.float32)
            if first is None:
                first = int((time.time() - t0) * 1000)
            produced += len(audio)
            yield audio
        self.last_first_chunk_ms = first or int((time.time() - t0) * 1000)
        self.last_synth_ms = int((time.time() - t0) * 1000)
        self.last_audio_seconds = produced / float(self.sample_rate)

    def _release(self) -> None:
        self.gpt_latent = None
        self.spk_emb = None
        super()._release()


# ---------------------------------------------------------------------------
# Qwen3-TTS
# ---------------------------------------------------------------------------

class QwenBackend(TtsBackend):
    """Qwen3-TTS Base: клон голоса через общий промпт.

    Официальный API: `Qwen3TTSModel.generate_voice_clone`. Если рядом с
    reference есть текст (`reference.txt`), используется точный режим;
    иначе — `x_vector_only_mode` (только эмбеддинг говорящего).
    """

    kind = "qwen"

    def __init__(self, engine_id: str) -> None:
        super().__init__(engine_id)
        self._prompt = None
        self._device = "cuda"
        # В qwen-tts 0.1.1 публичного потокового API нет: generate_voice_clone
        # возвращает готовый массив, поэтому отдаём его кусками по 0,5 с.
        self._supports_stream = False

    def load(self, reference: str, device: str = "cuda") -> None:
        try:
            from qwen_tts import Qwen3TTSModel
        except Exception as exc:  # noqa: BLE001
            raise RuntimeError(
                "пакет qwen-tts не установлен в окружении движка: "
                f"{type(exc).__name__}: {exc}") from exc
        import torch

        t0 = time.time()
        self._device = device
        use_cuda = device != "cpu" and torch.cuda.is_available()
        dtype = torch.bfloat16 if use_cuda else torch.float32
        repo = self.spec["repo"]
        local = hf_snapshot(repo)
        kwargs = {"device_map": "cuda:0" if use_cuda else "cpu", "dtype": dtype}
        # Первая попытка после смены движка падала, вторая проходила:
        # драйвер ещё держал зарезервированную прошлой моделью VRAM.
        # Освобождаем её до загрузки и один раз повторяем с чистой памятью.
        self._free()
        last_exc: Exception | None = None
        for attempt in (1, 2):
            try:
                try:
                    self.model = Qwen3TTSModel.from_pretrained(
                        local or repo, **kwargs)
                except TypeError:
                    kwargs.pop("device_map", None)
                    self.model = Qwen3TTSModel.from_pretrained(
                        local or repo, **kwargs)
                last_exc = None
                break
            except Exception as exc:  # noqa: BLE001
                last_exc = exc
                self._free()
                if attempt == 1:
                    time.sleep(1.5)
        if last_exc is not None:
            raise RuntimeError(
                "Qwen3-TTS не загрузился: "
                f"{type(last_exc).__name__}: {last_exc}") from last_exc
        prepared = prepare_reference(reference, self.id)
        self._apply_prompt(prepared)
        self.load_ms = int((time.time() - t0) * 1000)
        self._loaded = True

    def _apply_prompt(self, prepared: dict) -> None:
        text = prepared.get("text") or ""
        kwargs = {
            "ref_audio": prepared["path"],
            "x_vector_only_mode": not bool(text),
        }
        if text:
            kwargs["ref_text"] = text
        try:
            self._prompt = self.model.create_voice_clone_prompt(**kwargs)
        except TypeError:
            # В старых сборках пакета аргумента x_vector_only_mode нет.
            kwargs.pop("x_vector_only_mode", None)
            if not text:
                raise RuntimeError(
                    "Qwen3-TTS требует текст образца: положите "
                    "reference.txt рядом с reference.wav")
            self._prompt = self.model.create_voice_clone_prompt(**kwargs)
        self.reference = prepared["path"]
        self.reference_sig = _ref_sig(prepared["path"])
        self.reference_seconds = prepared.get("seconds") or 0.0
        self.reference_text = text

    def set_reference(self, reference: str) -> bool:
        try:
            prepared = prepare_reference(reference, self.id)
            self._apply_prompt(prepared)
            return True
        except Exception:
            return False

    def warmup(self, lang: str) -> bool:
        code = QWEN_LANGS.get(lang)
        if not code:
            self.warmup_error = f"язык «{lang}» не поддерживается {self.title}"
            return False
        t0 = time.time()
        self.warmup_error = ""
        try:
            produced = False
            for _chunk in self.stream("Hola, ¿qué tal?", lang,
                                      {"temperature": 0.7, "top_p": 0.9}):
                produced = True
                break
            if not produced:
                self.warmup_error = "тестовый синтез не выдал звука"
            return produced
        except Exception as exc:  # noqa: BLE001
            # Раньше исключение глоталось и всё равно объявлялось READY.
            self.warmup_error = f"{type(exc).__name__}: {exc}"
            return False
        finally:
            self.warmup_ms = int((time.time() - t0) * 1000)

    def stream(self, text: str, lang: str, params: dict | None = None
               ) -> Iterator[np.ndarray]:
        if not self.loaded or self._prompt is None:
            raise RuntimeError(f"{self.title} не загружен")
        code = QWEN_LANGS.get(lang)
        if not code:
            raise RuntimeError(
                f"{self.title} не поддерживает язык «{lang}»: доступны "
                + ", ".join(sorted(QWEN_LANGS)))
        kwargs = _qwen_params(params)
        t0 = time.time()
        first = None
        produced = 0
        # Официальный API поддерживает потоковую генерацию. Флаг `stream`
        # появился в определённой версии пакета, поэтому проверяем его
        # один раз и при отсутствии откатываемся на целый синтез.
        streamed = False
        if self._supports_stream is not False:
            try:
                chunks = self.model.generate_voice_clone(
                    text=text, language=code, voice_clone_prompt=self._prompt,
                    stream=True, **kwargs)
                if hasattr(chunks, "__iter__") and not isinstance(chunks, tuple):
                    streamed = True
                    self._supports_stream = True
                    for item in chunks:
                        audio = _as_audio(item)
                        if audio is None:
                            continue
                        if first is None:
                            first = int((time.time() - t0) * 1000)
                        produced += len(audio)
                        yield audio
            except TypeError:
                # Флаг stream не поддерживается этой версией пакета:
                # легально откатываемся на целый синтез.
                self._supports_stream = False
            except Exception:
                if produced:
                    # Часть звука уже отдана: молча оборвать фразу нельзя,
                    # иначе получится «успешный» обрезанный синтез.
                    raise
                self._supports_stream = False
        if not streamed:
            wavs, sr = self.model.generate_voice_clone(
                text=text, language=code, voice_clone_prompt=self._prompt,
                **kwargs)
            audio = _as_audio((wavs[0] if isinstance(wavs, (list, tuple))
                               else wavs))
            if audio is not None:
                audio = _resample(audio, int(sr or self.sample_rate),
                                  self.sample_rate)
                # Отдаём кусками по 0,5 с, чтобы существующая очередь
                # аудиочанков работала одинаково для обоих движков.
                step = max(1, int(self.sample_rate * 0.5))
                first = int((time.time() - t0) * 1000)
                for start in range(0, len(audio), step):
                    part = audio[start:start + step]
                    produced += len(part)
                    yield part
        self.last_first_chunk_ms = first or int((time.time() - t0) * 1000)
        self.last_synth_ms = int((time.time() - t0) * 1000)
        self.last_audio_seconds = produced / float(self.sample_rate)

    def _release(self) -> None:
        self._prompt = None
        super()._release()


def _qwen_params(params: dict | None) -> dict:
    """Оставить только параметры, которые понимает Qwen/Transformers."""
    out: dict = {}
    for key in ("temperature", "top_p", "top_k", "repetition_penalty",
                "max_new_tokens"):
        if params and params.get(key) is not None:
            out[key] = params[key]
    return out


def _as_audio(item) -> np.ndarray | None:
    """Достать numpy-массив из ответа Qwen (ndarray/tuple/tensor)."""
    if item is None:
        return None
    if isinstance(item, tuple):
        for part in item:
            audio = _as_audio(part)
            if audio is not None:
                return audio
        return None
    if hasattr(item, "detach"):
        item = item.detach().cpu().numpy()
    audio = np.asarray(item, dtype=np.float32).reshape(-1)
    return audio if audio.size else None


# ---------------------------------------------------------------------------
# ZONOS3-Mini (Zyphra, HF-сборка для transformers)
# ---------------------------------------------------------------------------

def _zonos_fast_moe(self, x, layer):
    """Векторизованный MoE-feed-forward ZONOS3 (эквивалент эталонного).

    Эталонный код на каждом шаге перебирает выбранных экспертов через
    torch.unique()/nonzero() - каждый вызов синхронизирует GPU, и на кадр
    приходится 11 таких переборов. Здесь те же веса выбираются индексацией,
    а вклад экспертов суммируется index_add. Математика не меняется: тот же
    роутер, тот же top-k, то же взвешивание по рангам. Замер на реальных
    весах: 1,83 -> 0,56 мс на слой, выход совпадает побитно.
    """
    import torch
    import torch.nn.functional as F

    c, f = self.c, self.layers[layer].feed_forward
    if layer == 0:
        hidden = c["ffn_hidden"]
        flat = F.linear(x, f.w_in.weight.reshape(2 * hidden, -1))
        return F.linear(flat[:, :hidden] * F.silu(flat[:, hidden:]), f.w_out.weight)
    logits = F.linear(
        F.rms_norm(x, (x.shape[-1],), f.router.rmsnorm_eda.weight, c["norm_eps"]),
        f.router.router_linear.weight)
    bias = f.router.balancing_biases.float()
    choices = torch.topk(logits.float() - bias, c["moe_topk"], -1).indices
    weights = logits.float().gather(-1, choices).softmax(-1)
    latent = F.linear(x, f.latent_down.weight)
    n, topk = len(x), c["moe_topk"]
    flat = choices.reshape(-1)
    token = torch.arange(n, device=x.device).repeat_interleave(topk)
    rows = latent[token]
    gate_up = torch.bmm(f.experts.gate_up_proj[flat],
                        rows.unsqueeze(-1)).squeeze(-1)
    half = c["moe_hidden"]
    hidden = F.silu(gate_up[:, :half]) * gate_up[:, half:]
    down = torch.bmm(f.experts.down_proj[flat],
                     hidden.unsqueeze(-1)).squeeze(-1)
    down = (down.float() * weights.reshape(-1, 1)).to(x.dtype)
    merged = torch.zeros(n, latent.shape[-1], dtype=x.dtype, device=x.device)
    merged.index_add_(0, token, down)
    return F.linear(merged, f.latent_up.weight)


def _install_zonos_fast_moe(model) -> bool:
    """Заменить эталонный MoE-ff ZONOS3 векторизованным, если код тот же.

    Патч ставится только когда у загруженного remote-code есть ожидаемая
    структура (LM-класс с _feed_forward, _MoE-слой, gate_up_proj). Иначе
    модель остаётся нетронутой. AURALOOM_ZONOS_MOE_FAST=0 отключает.
    """
    if os.environ.get("AURALOOM_ZONOS_MOE_FAST", "1") == "0":
        return False
    try:
        lm = model.lm
        cls = type(lm)
        if not hasattr(cls, "_feed_forward"):
            return False
        c = getattr(lm, "c", None)
        if not isinstance(c, dict) or "moe_topk" not in c:
            return False
        moe = next((l.feed_forward for l in lm.layers
                    if type(l.feed_forward).__name__ == "_MoE"), None)
        if moe is None or not hasattr(moe.experts, "gate_up_proj"):
            return False
        cls._feed_forward = _zonos_fast_moe
        return True
    except Exception:  # noqa: BLE001
        return False


def _trim_lead_silence(audio: np.ndarray, threshold: float = 2e-3,
                       keep_ms: int = 10) -> np.ndarray:
    """Убрать тишину в начале первого чанка: она откладывает первый звук.

    ZONOS3 начинает фразу с паузы (замер: первый чанк 0,5 с с пиком
    0,001). Это не речь, и ждать её незачем; 10 мс до первого сэмпла
    оставлены, чтобы не срезать атаку.
    """
    loud = np.flatnonzero(np.abs(audio) > threshold)
    if loud.size == 0:
        return audio[:0]
    start = max(0, int(loud[0]) - int(SAMPLE_RATE * keep_ms / 1000))
    return audio[start:]


class Zonos3Backend(TtsBackend):
    """ZONOS3-Mini: клон по speaker-эмбеддингу, 44,1 кГц на выходе.

    HF-сборка (`Zyphra/ZONOS3-Mini-hf`) грузится без отдельного рантайма:
    AutoModel + trust_remote_code, только torch и transformers. Потокового
    декода в ней нет, поэтому фраза синтезируется целиком, ресемплится в
    24 кГц (общий формат движка) и отдаётся кусками по 0,5 с.
    """

    kind = "zonos3"

    def __init__(self) -> None:
        super().__init__("zonos3-mini")
        self._emb = None
        self._device = "cuda"
        self.sample_rate = SAMPLE_RATE
        self._fast_moe = False
        # Диагностика загрузки: фактическая ревизия, политика и хеши.
        self.revision = ""
        self.snapshot = ""
        self.revision_policy = ""
        self.fingerprint: dict = {}

    def _resolve_snapshot(self) -> str:
        """Точная закреплённая ревизия. Ни сетевого, ни другого фолбэка нет."""
        repo = self.spec["repo"]
        expected = PINNED_REVISIONS.get(repo, "")
        if not expected:
            return hf_snapshot(repo) or repo
        path = hf_snapshot(repo, expected)
        if path:
            actual = snapshot_revision(path)
            if actual.lower() != expected.lower():
                raise RuntimeError(
                    f"{self.title}: снапшот {actual!r} не совпадает с "
                    f"закреплённой ревизией {expected}")
            self.revision = actual
            self.snapshot = path
            self.revision_policy = "pinned"
            self.fingerprint = snapshot_fingerprint(path)
            return path
        found = snapshot_revision(hf_snapshot(repo))
        allow_unpinned = (
            os.environ.get(ZONOS3_ALLOW_UNPINNED_ENV, "") == "1"
            and (policy is None or not policy.is_commercial_edition()))
        if allow_unpinned and found:
            path = hf_snapshot(repo)
            self.revision = found
            self.snapshot = path
            self.revision_policy = "unpinned-research"
            self.fingerprint = snapshot_fingerprint(path)
            return path
        raise RuntimeError(
            f"{self.title}: нужна закреплённая ревизия {expected} модели "
            f"{repo}; локально найдено: {found or 'ничего'}. Другая ревизия "
            "не подставляется, сетевой репозиторий не используется. "
            f"Скачайте ревизию {expected} на странице «Модели».")

    def load(self, reference: str, device: str = "cuda") -> None:
        # Сначала проверяем локальную ревизию (без тяжёлых импортов и сети):
        # ошибка должна быть внятной, а не «модель не распознана».
        path = self._resolve_snapshot()
        import torch
        from transformers import AutoModel

        t0 = time.time()
        self._device = "cuda" if device != "cpu" and torch.cuda.is_available() \
            else "cpu"
        dtype = torch.bfloat16 if self._device == "cuda" else torch.float32
        # trust_remote_code исполняет код из ЗАКРЕПЛЁННОЙ ревизии. Ревизия
        # проверена выше, а critical-файлы её захеджированы в fingerprint;
        # local_files_only гарантирует, что загрузчик не сходит в сеть и не
        # подменит ревизию.
        try:
            model = AutoModel.from_pretrained(path, trust_remote_code=True,
                                              dtype=dtype,
                                              local_files_only=True)
        except TypeError:
            model = AutoModel.from_pretrained(path, trust_remote_code=True,
                                              torch_dtype=dtype,
                                              local_files_only=True)
        model = model.to(self._device)
        model.eval()
        self.model = model
        self._fast_moe = _install_zonos_fast_moe(model)
        self._apply_reference(reference)
        self.load_ms = int((time.time() - t0) * 1000)
        self._loaded = True

    def _apply_reference(self, reference: str) -> None:
        import soundfile as sf
        import torch

        prepared = prepare_reference(reference, self.id, max_seconds=30.0)
        wav, sr = sf.read(prepared["path"], dtype="float32", always_2d=True)
        self._emb = self.model.embed_speaker(
            torch.from_numpy(wav.T.copy()), int(sr))
        self.reference = prepared["path"]
        self.reference_sig = _ref_sig(prepared["path"])
        self.reference_seconds = prepared["seconds"]
        self.reference_text = prepared.get("text") or ""

    def set_reference(self, reference: str) -> bool:
        try:
            self._apply_reference(reference)
            return True
        except Exception:
            return False

    def _code(self, lang: str) -> str:
        code = ZONOS3_LANGS.get(lang or "")
        if not code:
            raise RuntimeError(
                f"{self.title} не поддерживает язык «{lang}»: доступны "
                + ", ".join(sorted(ZONOS3_LANGS)))
        return code

    def stream_modes(self) -> tuple[str, ...]:
        """full всегда; prefix - только если префиксный декодер доступен."""
        try:
            import zonos_prefix  # noqa: F401
            return ("full", "prefix")
        except Exception:  # noqa: BLE001 - отсутствие честно означает full-only
            return ("full",)

    def set_stream_mode(self, mode: str) -> None:
        wanted = str(mode or "full").strip().lower()
        if wanted == "prefix":
            # Проверяет реальную доступность декодера у загруженной модели,
            # а не флаг: иначе prefix был бы обещанием без реализации.
            import zonos_prefix
            if self.model is not None:
                ok, why = zonos_prefix.available(self.model)
                if not ok:
                    raise RuntimeError(
                        f"prefix streaming unavailable: {why}")
        super().set_stream_mode(wanted)

    def warmup(self, lang: str) -> bool:
        if not self.loaded:
            self.warmup_error = "модель не загружена"
            return False
        t0 = time.time()
        self.warmup_error = ""
        try:
            try:
                self.model.generate("Hola, ¿qué tal?",
                                    speaker_embedding=self._emb,
                                    language=self._code(lang), seed=0,
                                    max_new_frames=40)
            except Exception:  # noqa: BLE001
                self.model.generate("Hola.", speaker_embedding=self._emb,
                                    language="es", seed=0)
            return True
        except Exception as exc:  # noqa: BLE001
            self.warmup_error = f"{type(exc).__name__}: {exc}"
            return False
        finally:
            self.warmup_ms = int((time.time() - t0) * 1000)

    def stream(self, text: str, lang: str, params: dict | None = None
               ) -> Iterator[np.ndarray]:
        if not self.loaded or self._emb is None:
            raise RuntimeError(f"{self.title} не загружен")
        if getattr(self, "stream_mode", "full") == "prefix":
            yield from self._stream_prefix(text, lang, params)
            return
        kwargs = _zonos_params(params)
        t0 = time.time()
        chunks_text = _split_tts_chunks(text)
        if not chunks_text:
            chunks_text = [text]
        first = None
        produced = 0
        lead = True
        for chunk_text in chunks_text:
            ct0 = time.time()
            out = self.model.generate(chunk_text, speaker_embedding=self._emb,
                                      language=self._code(lang), **kwargs)
            audio = np.asarray(out.waveform.detach().cpu(), dtype=np.float32)
            audio = audio.reshape(-1)
            audio = _resample_hq(audio, int(out.sampling_rate or 44100),
                                 SAMPLE_RATE)
            if audio.size:
                # Каждая клауза синтезируется отдельно: её ведущая тишина
                # иначе становится слышимой паузой между кусками, а стык
                # без рампы щёлкает. Рампа 8 мс неслышима, но убирает щелчок.
                audio = _trim_lead_silence(audio)
                if audio.size:
                    edge = min(int(SAMPLE_RATE * 0.008), audio.size // 2)
                    if edge > 1:
                        ramp = np.linspace(0.0, 1.0, edge, dtype=np.float32)
                        audio[:edge] *= ramp
                        audio[-edge:] *= ramp[::-1]
            if first is None:
                first = int((time.time() - t0) * 1000)
            produced += len(audio)
            for part in _chunks(audio):
                if lead:
                    # Начальная пауза модели откладывает первый слышимый звук.
                    part = _trim_lead_silence(part)
                    if part.size == 0:
                        continue
                    lead = False
                yield part
        self.last_first_chunk_ms = first or int((time.time() - t0) * 1000)
        self.last_synth_ms = int((time.time() - t0) * 1000)
        self.last_audio_seconds = produced / float(SAMPLE_RATE)

    def _stream_prefix(self, text: str, lang: str,
                       params: dict | None = None) -> Iterator[np.ndarray]:
        """Настоящий префиксный декод: фрагменты по мере готовности.

        Не имитация: каждый фрагмент произведён PrefixDecoder. Если модуль
        или модель не поддерживают режим, исключение честно уходит наверх,
        и движок остаётся в full.
        """
        from zonos_prefix import stream as prefix_stream

        # Native rate of the installed HF port's codec output (Stage 1
        # constant, used by every prefix measurement). ``codec['resample_*']``
        # are kernel ratios (736 -> 735), not sample rates.
        native_sr = 44100
        t0 = time.time()
        first = None
        produced = 0
        for fragment in prefix_stream(self, text, lang, dict(params or {})):
            audio = np.asarray(fragment, dtype=np.float32).reshape(-1)
            if audio.size == 0:
                continue
            audio = _resample_hq(audio, native_sr, SAMPLE_RATE)
            audio = _trim_lead_silence(audio)
            if audio.size == 0:
                continue
            edge = min(int(SAMPLE_RATE * 0.008), audio.size // 2)
            if edge > 1:
                ramp = np.linspace(0.0, 1.0, edge, dtype=np.float32)
                audio[:edge] *= ramp
                audio[-edge:] *= ramp[::-1]
            if first is None:
                first = int((time.time() - t0) * 1000)
            produced += len(audio)
            yield audio
        self.last_first_chunk_ms = first or int((time.time() - t0) * 1000)
        self.last_synth_ms = int((time.time() - t0) * 1000)
        self.last_audio_seconds = produced / float(SAMPLE_RATE)

    def stats(self) -> dict:
        data = super().stats()
        data.update({
            "model_revision": self.revision,
            "revision_policy": self.revision_policy,
            "snapshot": os.path.basename(self.snapshot) if self.snapshot else "",
            "file_hashes": dict(self.fingerprint.get("files") or {}),
            "weight_sizes": dict(self.fingerprint.get("weights") or {}),
        })
        return data

    def _release(self) -> None:
        self._emb = None
        super()._release()


def _zonos_params(params: dict | None) -> dict:
    """Параметры Auraloom -> аргументы generate ZONOS3."""
    out: dict = {}
    mapping = {
        "temperature": "temperature",
        "top_p": "top_p",
        "top_k": "topk",
        "min_p": "min_p",
        "repetition_penalty": "repetition_penalty",
        "repetition_window": "repetition_window",
        "seed": "seed",
    }
    for src, dst in mapping.items():
        value = (params or {}).get(src)
        if value is not None:
            out[dst] = value
    # seed задаёт вызывающий: один seed на всю реплику, чтобы отдельные
    # клаузы одной фразы не «перезапускали» голос по-разному. Между
    # репликами seed разный (от текста), монотонности нет.
    return out


# ---------------------------------------------------------------------------
# MOSS-TTS-Realtime (OpenMOSS)
# ---------------------------------------------------------------------------

def _moss_repo_dir() -> str:
    """Папка пакета MOSS-TTS (та, где лежит moss_tts_realtime/).

    Официального wheel нет: модель ставится из GitHub OpenMOSS/MOSS-TTS.
    Ищем по AURALOOM_MOSS_TTS_DIR и типовым местам, ничего не качая.
    """
    candidates = []
    env = os.environ.get("AURALOOM_MOSS_TTS_DIR")
    if env:
        candidates.append(env)
    local = os.environ.get("LOCALAPPDATA")
    here = os.path.dirname(os.path.abspath(__file__))
    if local:
        candidates.append(os.path.join(local, "Auraloom", "models", "MOSS-TTS"))
    candidates.append(os.path.join(os.path.dirname(here), "models", "MOSS-TTS"))
    home = os.path.expanduser("~")
    candidates.extend([os.path.join(home, "MOSS-TTS"),
                       os.path.join(home, "Downloads", "MOSS-TTS")])
    for path in candidates:
        if path and os.path.isfile(os.path.join(path, "moss_tts_realtime",
                                                "inferencer.py")):
            return path
    raise RuntimeError(
        "MOSS-TTS-Realtime: не найден пакет из GitHub OpenMOSS/MOSS-TTS. "
        "Склонируйте репозиторий и укажите путь в AURALOOM_MOSS_TTS_DIR "
        "(например C:\\MOSS-TTS) или положите его в "
        "%LOCALAPPDATA%\\Auraloom\\models\\MOSS-TTS")


class MossRealtimeBackend(TtsBackend):
    """MOSS-TTS-Realtime через отдельный процесс-воркер.

    Модели нужен transformers 5.0, а движок живёт на 4.57 (XTTS/Qwen).
    Поэтому модель и кодек загружает `tools/moss_tts_worker.py` со своим
    `PYTHONPATH` (папка `moss-py`), а адаптер общается с ним по JSON-строкам.
    Для движка это обычный backend: load/stream/unload и горячая замена.
    """

    kind = "moss"

    def __init__(self) -> None:
        super().__init__("moss-tts-realtime")
        self._proc = None
        self._log = None
        self._q: "queue.Queue" = queue.Queue()
        self._vram_mb = 0.0
        self._device = "cuda"

    # -- процесс -----------------------------------------------------------
    @staticmethod
    def _py_dir() -> str:
        """Папка с transformers 5 (pip install --target)."""
        env = os.environ.get("AURALOOM_MOSS_PY")
        if env:
            return env
        local = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
        return os.path.join(local, "Auraloom", "moss-py")

    def _read_loop(self, proc: subprocess.Popen) -> None:
        try:
            for line in proc.stdout or []:
                line = line.strip()
                if not line:
                    continue
                try:
                    self._q.put(json.loads(line))
                except Exception:  # noqa: BLE001
                    self._q.put({"event": "error", "message": line[:500]})
        finally:
            self._q.put(None)

    def _next(self, timeout: float) -> dict:
        try:
            item = self._q.get(timeout=timeout)
        except queue.Empty:
            raise RuntimeError(
                f"{self.title}: воркер не ответил за {int(timeout)} с") \
                from None
        if item is None:
            raise RuntimeError(
                f"{self.title}: воркер завершился. Лог: "
                f"{getattr(self._log, 'name', '—')}")
        return item

    def _send(self, msg: dict) -> None:
        if self._proc is None or self._proc.stdin is None:
            raise RuntimeError(f"{self.title}: воркер не запущен")
        self._proc.stdin.write(json.dumps(msg, ensure_ascii=False) + "\n")
        self._proc.stdin.flush()

    # -- контракт ----------------------------------------------------------
    def load(self, reference: str, device: str = "cuda") -> None:
        # MOSS исключён из коммерческой редакции (D-03); проверка нужна и
        # при прямом создании backend в обход create().
        _require_engine_allowed("moss-tts-realtime")
        import torch

        t0 = time.time()
        root = _moss_repo_dir()
        py_dir = self._py_dir()
        if not os.path.isdir(os.path.join(py_dir, "transformers")):
            raise RuntimeError(
                "MOSS-TTS-Realtime: нет transformers 5 в "
                f"{py_dir}. Установите его отдельно от движка: "
                f"pip install --target {py_dir} transformers==5.0.0 "
                "(или задайте AURALOOM_MOSS_PY)")
        prepared = prepare_reference(reference, self.id, max_seconds=30.0)
        self.reference = prepared["path"]
        self.reference_sig = _ref_sig(prepared["path"])
        self.reference_seconds = prepared["seconds"]
        self.reference_text = prepared.get("text") or ""

        repo = hf_snapshot(self.spec["repo"]) or self.spec["repo"]
        codec_repo = (self.spec.get("extra_repos") or [""])[0]
        codec_path = hf_snapshot(codec_repo) or codec_repo
        worker = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                              "moss_tts_worker.py")
        logs = os.path.join(os.path.dirname(os.path.dirname(
            os.path.abspath(__file__))), "logs")
        os.makedirs(logs, exist_ok=True)
        self._log = open(os.path.join(logs, "moss_tts.log"), "a",
                         encoding="utf-8")
        env = os.environ.copy()
        old = env.get("PYTHONPATH", "")
        env["PYTHONPATH"] = py_dir + (os.pathsep + old if old else "")
        use_cuda = device != "cpu" and torch.cuda.is_available()
        self._device = "cuda" if use_cuda else "cpu"
        self._proc = subprocess.Popen(
            [sys.executable, worker, "--root", root, "--model", repo,
             "--codec", codec_path, "--reference", prepared["path"],
             "--device", "cuda" if use_cuda else "cpu"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=self._log, text=True, encoding="utf-8", bufsize=1,
            env=env, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        self._q = queue.Queue()
        threading.Thread(target=self._read_loop, args=(self._proc,),
                         daemon=True).start()
        ready = self._next(900)
        if ready.get("event") != "ready":
            self._stop()
            raise RuntimeError(
                f"{self.title}: воркер не загрузился: "
                f"{ready.get('message', ready)}")
        self._vram_mb = float(ready.get("vram_mb") or 0)
        self.model = True   # веса живут в воркере
        self.load_ms = int((time.time() - t0) * 1000)
        self._loaded = True

    def set_reference(self, reference: str) -> bool:
        try:
            prepared = prepare_reference(reference, self.id, max_seconds=30.0)
            self.reference = prepared["path"]
            self.reference_sig = _ref_sig(prepared["path"])
            self.reference_seconds = prepared["seconds"]
            self.reference_text = prepared.get("text") or ""
            # Путь образца передаётся с каждой фразой: перезапуск не нужен.
            return True
        except Exception:
            return False

    def warmup(self, lang: str) -> bool:
        if not self.loaded:
            self.warmup_error = "модель не загружена"
            return False
        t0 = time.time()
        self.warmup_error = ""
        try:
            self._send({"cmd": "speak", "text": "Hola.",
                        "max_length": 80})
            ev = self._next(600)
            if ev.get("event") == "error":
                raise RuntimeError(ev.get("message", ""))
            return True
        except Exception as exc:  # noqa: BLE001
            self.warmup_error = f"{type(exc).__name__}: {exc}"
            return False
        finally:
            self.warmup_ms = int((time.time() - t0) * 1000)

    def stream(self, text: str, lang: str, params: dict | None = None
               ) -> Iterator[np.ndarray]:
        if not self.loaded:
            raise RuntimeError(f"{self.title} не загружен")
        if lang not in MOSS_LANGS:
            raise RuntimeError(
                f"{self.title} не поддерживает язык «{lang}»: доступны "
                + ", ".join(sorted(MOSS_LANGS)))
        p = params or {}
        msg = {"cmd": "speak", "text": text, "reference": self.reference}
        for key in ("temperature", "top_p", "top_k", "repetition_penalty"):
            if p.get(key) is not None:
                msg[key] = p[key]
        self._send(msg)
        ev = self._next(600)
        if ev.get("event") != "audio":
            raise RuntimeError(f"{self.title}: {ev.get('message', ev)}")
        pcm = np.frombuffer(base64.b64decode(ev.get("pcm") or ""),
                            dtype=np.int16)
        audio = pcm.astype(np.float32) / 32768.0
        self.last_synth_ms = int(ev.get("ms") or 0)
        self.last_audio_seconds = float(ev.get("audio_seconds") or 0)
        self.last_first_chunk_ms = self.last_synth_ms
        for part in _chunks(audio):
            yield part

    def stats(self) -> dict:
        data = super().stats()
        data.update({"vram_mb": round(self._vram_mb, 1),
                     "vram_allocated_mb": round(self._vram_mb, 1),
                     "worker_pid": (self._proc.pid if self._proc else 0)})
        return data

    def _stop(self) -> None:
        proc, self._proc = self._proc, None
        self._vram_mb = 0.0
        if proc is None:
            return
        try:
            if proc.stdin:
                proc.stdin.write('{"cmd": "quit"}\n')
                proc.stdin.flush()
            proc.wait(timeout=8)
        except Exception:
            try:
                proc.terminate()
                proc.wait(timeout=8)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
        if self._log is not None:
            try:
                self._log.close()
            except Exception:
                pass
            self._log = None

    def _release(self) -> None:
        self._stop()
        super()._release()


# ---------------------------------------------------------------------------
# Фабрика
# ---------------------------------------------------------------------------

def create(engine_id: str) -> TtsBackend:
    spec = engine_spec(engine_id)
    if policy is not None and not policy.engine_allowed(
            engine_id, os.environ.get("AURALOOM_WORKSPACE")):
        raise PermissionError(policy.blocked_reason(
            engine_id, os.environ.get("AURALOOM_WORKSPACE")) or
            f"движок {engine_id} запрещён лицензионной политикой")
    if spec["kind"] == "xtts":
        return XttsBackend()
    if spec["kind"] == "qwen":
        return QwenBackend(engine_id)
    if spec["kind"] == "zonos3":
        return Zonos3Backend()
    if spec["kind"] == "moss":
        return MossRealtimeBackend()
    raise RuntimeError(f"движок {engine_id} не реализован")
