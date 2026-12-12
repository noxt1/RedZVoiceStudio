"""Живой перевод RU->ES: движок, который держит модели в памяти.

GUI (Auraloom.exe) не содержит torch — тяжёлые модели живут в движке
(%LOCALAPPDATA%\\Auraloom\\engine). Этот скрипт — серверная часть
живого перевода:

    -> stdin  : команды (JSON, построчно)
    <- stdout : JSON-ответы (построчно) + аудио-чанки в отдельном потоке

Протокол (одна строка JSON = одно сообщение):

  -> {"cmd": "load"}                     загрузить модели
  <- {"event": "ready", "asr_ms": ..., "tts_ms": ...}
  -> {"cmd": "speak", "text": "..."}      озвучить текст (испанский) твоим голосом
  <- {"event": "chunk", "seq": 0, "pcm": "<base64 int16 24kHz mono>"}
  <- {"event": "done", "seq": 0, "ms": 1234}
  -> {"cmd": "translate", "pcm": "<base64 int16 16kHz mono>"}
  <- {"event": "text", "ru": "...", "es": "..."}
  <- {"event": "chunk", ...} / {"event": "done", ...}
  -> {"cmd": "quit"}

Запуск:
    "<engine>\\Scripts\\python.exe" tools\\live_translate.py
"""

from __future__ import annotations

import base64
import json
import os
import re
from collections import OrderedDict, deque
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import time

import numpy as np

SR_ASR = 16000      # частота для Whisper
SR_TTS = 24000      # XTTS всегда выдаёт 24 кГц
MT_MODEL = "Helsinki-NLP/opus-mt-ru-es"

# Языки перевода (общий модуль с приложением): es, en, ow (олдвест), it.
# Для каждого — код языка XTTS и модель перевода ru -> язык.
try:
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import voice_lang
except Exception:  # noqa: BLE001
    voice_lang = None

try:
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import model_registry as mreg
except Exception:  # noqa: BLE001
    mreg = None

try:
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import tts_backends
except Exception:  # noqa: BLE001
    tts_backends = None

try:
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import release_policy as policy
except Exception:  # noqa: BLE001
    policy = None

try:
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import glossary as glos
except Exception:  # noqa: BLE001
    glos = None

try:
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import diagnostics_core as diag
except Exception:  # noqa: BLE001
    diag = None

try:
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import synth_scheduler
except ImportError as _sched_exc:  # NA-01: no silent inline fallback
    raise ImportError(
        "synth_scheduler.py обязателен: M3-планировщик синтеза не найден "
        "рядом с live_translate.py. Inline-синтез как fallback удалён "
        "(D-31); проверьте упаковочный allowlist APP_TOOL_FILES"
    ) from _sched_exc

# Stage 6: the Streaming Engine is a Component Lifecycle module. Resolve the
# artifact the Component Lifecycle activated before importing it; the old
# engine remains the fallback when the module or the flag is absent.
_STREAM_COMPONENT: dict = {}
streaming_host = None
try:
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import stream_component_loader
    _STREAM_COMPONENT = stream_component_loader.activate_stream_component()
except Exception as _stream_exc:  # noqa: BLE001
    _STREAM_COMPONENT = {"error": f"{type(_stream_exc).__name__}: {_stream_exc}"}
try:
    import streaming_host
except Exception as _stream_exc:  # noqa: BLE001
    streaming_host = None
    _STREAM_COMPONENT["error"] = f"{type(_stream_exc).__name__}: {_stream_exc}"


def _streaming_requested() -> bool:
    value = str(os.environ.get("AURALOOM_STREAMING_ENGINE", "")).strip().lower()
    return value in ("1", "true", "yes", "on")


def _diag_run_id() -> str:
    """Идентификатор запуска движка: общий для всех его событий."""
    if diag is None:
        return ""
    if not hasattr(_diag_run_id, "value"):
        _diag_run_id.value = diag.run_id()
    return _diag_run_id.value


_SENTENCE_END = re.compile(r"[.!?…]+[»”\"')\]]*(?=\s|$)")
# Строк модели за один вызов generate(). Это НЕ предел длины реплики:
# длинная реплика уходит несколькими батчами (11 предложений — 6+5).
MAX_BATCH_SIZE = 6
# Точки в сокращениях — не конец предложения. Держим их заменителем,
# чтобы нарезка не резала «т.е.» или «Mr. Smith» посередине.
_ABBREV = re.compile(
    r"\b(т\.е\.|т\.д\.|т\.п\.|т\.к\.|т\.н\.|т\.ч\.|др\.|г\.|ул\.|им\.|см\.|"
    r"Mr\.|Mrs\.|Ms\.|Dr\.|Prof\.|St\.|Jr\.|Sr\.|vs\.|etc\.|e\.g\.|i\.e\.)",
    re.IGNORECASE)
# Инициалы: «А. С. Пушкин» — точка после одиночной буквы не граница.
_INITIAL = re.compile(r"(?<![\wА-Яа-яЁё])([А-ЯЁA-Z])\.(?=\s*[А-ЯЁA-Z])")
_DOT_HOLD = "\u2024"
# Кавычки: внутри парной кавычки предложение не заканчивается.
_QUOTE_OPEN = "«„“"
_QUOTE_CLOSE = "»”"


def _quote_depth(text: str, depth: int) -> int:
    """Глубина парных кавычек после прочтения куска текста."""
    for ch in text:
        if ch in _QUOTE_CLOSE:
            depth = max(0, depth - 1)
        elif ch in _QUOTE_OPEN:
            depth += 1
    return depth


def split_sentences(text: str) -> list[str]:
    """Нарезать реплику на предложения для перевода по отдельности.

    Вся реплика одним `generate()` теряла хвост: seq2seq-модель после
    первой точки выдаёт EOS, и «Как круто! Всё отлично! У меня тут всё
    хорошо!» превращалось в одно предложение.

    Границы — `. ! ? …`; закрывающие кавычки и скобки остаются с
    предложением, точки в сокращениях («т.е.», «Mr.», «3.14») и после
    инициалов границей не считаются, внутри парных кавычек предложение
    не режется.

    Короткие предложения НЕ приклеиваются к соседям, хотя план это
    допускал: замер 28.11 показал, что склейка возвращает тот же баг.
    Одно предложение — одна строка батча. Число предложений в реплике
    не ограничивается: лимит касается только размера батча модели.
    """
    src = (text or "").strip()
    if not src:
        return []
    src = _ABBREV.sub(
        lambda m: m.group(0).replace(".", _DOT_HOLD), src)
    src = _INITIAL.sub(lambda m: m.group(1) + _DOT_HOLD, src)
    parts: list[str] = []
    start = 0
    cursor = 0
    depth = 0
    for m in _SENTENCE_END.finditer(src):
        depth = _quote_depth(src[cursor:m.start()], depth)
        cursor = m.start()
        if depth > 0:
            continue
        chunk = src[start:m.end()].strip()
        if chunk:
            parts.append(chunk)
        start = m.end()
    tail = src[start:].strip()
    if tail:
        parts.append(tail)
    return [part.replace(_DOT_HOLD, ".") for part in parts]


def join_translations(parts: list[str]) -> str:
    """Склеить переводы фрагментов в одну реплику.

    Соседние повторы НЕ удаляются: «Стой! Стой!» — это намеренный повтор
    пользователя, а не дефект. Удалять дубль можно только на уровне ASR,
    где у сегментов есть проверяемые границы; здесь таких данных нет.
    Пустые фрагменты (сбой перевода) пропускаются — их считает partial.
    """
    return " ".join(
        (part or "").strip() for part in parts if (part or "").strip())



class ModelsMissingError(RuntimeError):
    """Для запуска инференса не хватает обязательных моделей.

    Отдельный тип, а не общий RuntimeError: GUI должен показать, чего
    именно не хватает, и оставить процесс живым для Model Manager, а не
    сообщить «движок остановился».
    """

    def __init__(self, missing: list[str]) -> None:
        self.missing = list(missing)
        super().__init__("не хватает моделей: " + "; ".join(self.missing))


class ChainAlignmentError(RuntimeError):
    """Модель вернула не столько строк, сколько получила."""


def _lang_info(code: str) -> dict:
    """Параметры языка (если модуль недоступен — только испанский)."""
    if voice_lang is None:
        return {"title": "Испанский", "xtts": "es",
                "mt": ["Helsinki-NLP/opus-mt-ru-es"], "field": "es"}
    return voice_lang.info(code)


def _rss_mb() -> float:
    """Сколько RAM занято процессом (МБ) — для диагностики крашей."""
    try:
        import ctypes
        class _Counters(ctypes.Structure):
            _fields_ = [("cb", ctypes.c_uint32),
                        ("PageFaultCount", ctypes.c_uint32),
                        ("PeakWorkingSetSize", ctypes.c_size_t),
                        ("WorkingSetSize", ctypes.c_size_t),
                        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                        ("PagefileUsage", ctypes.c_size_t),
                        ("PeakPagefileUsage", ctypes.c_size_t)]
        counters = _Counters()
        counters.cb = ctypes.sizeof(_Counters)
        pid = ctypes.windll.kernel32.GetCurrentProcessId()
        h = ctypes.windll.kernel32.OpenProcess(0x400, False, pid)
        if not h:
            return 0.0
        try:
            ctypes.windll.psapi.GetProcessMemoryInfo(
                h, ctypes.byref(counters), counters.cb)
        finally:
            ctypes.windll.kernel32.CloseHandle(h)
        return counters.WorkingSetSize / (1024.0 * 1024.0)
    except Exception:
        return 0.0


def _mt_names(code: str) -> list[str]:
    """Список моделей перевода ru -> язык (одна или цепочка)."""
    if voice_lang is None:
        return ["Helsinki-NLP/opus-mt-ru-es"]
    return voice_lang.mt_model(code)


def _reverse_mt_names(src: str) -> list[str]:
    """Список моделей перевода язык -> русский."""
    if voice_lang is None:
        return []
    return voice_lang.reverse_mt(src)


def xtts_language(code: str) -> str:
    """Код языка для XTTS."""
    return _lang_info(code)["xtts"]


# Модель распознавания.
# Замер (research/bench_asr_models.py, образцы пользователя, RTX 5080):
#   Systran/faster-whisper-small        ~79 мс, БЕЗ знаков препинания,
#                                       теряет слова («не фигня, брат» ->
#                                       «не фигня обратно»)
#   large-v3-turbo                      ~108 мс, С ЗНАКАМИ ПРЕПИНАНИЯ и полными
#                                       фразами — текст заметно лучше
# Разница по скорости всего ~30 мс, а качество текста критично: от него
# зависит перевод. Поэтому по умолчанию — turbo.
ASR_MODEL = os.environ.get("AURALOOM_ASR_MODEL", "mobiuslabsgmbh/faster-whisper-large-v3-turbo")
ASR_FALLBACK = os.environ.get("AURALOOM_ASR_FALLBACK", "Systran/faster-whisper-small")

# Точность вычислений для распознавания:
#   float16      — VRAM 2241 МБ
#   int8_float16 — тот же текст на записях пользователя, VRAM 1019 МБ
#                  (минус ~1.2 ГБ — важно, когда параллельно игра)
# Замер: research/bench_optimization.py, research/bench_int8_quality.py
ASR_COMPUTE = os.environ.get("AURALOOM_ASR_COMPUTE", "int8_float16")

# Минимальная уверенность определения языка собеседника (режим auto).
# Ниже порога фраза не переводится: лучше пропустить, чем озвучить не то.
PEER_LANG_MIN_CONF = float(os.environ.get("AURALOOM_PEER_LANG_CONF", "0.60"))
# Сколько цепочек перевода держать в памяти: 2 — переключение языка
# мгновенное, но +~600 МБ RAM; 1 — экономно, с перезагрузкой модели.
MT_CACHE_CHAINS = max(1, int(os.environ.get("AURALOOM_MT_CACHE_CHAINS", "2")))
# Замер на 12 реальных фразах (build/quality_sweep): для обратного перевода
# (собеседник -> RU) beam=4 дал chrF 36,9 против 30,7 у greedy, ценой
# +150 мс — там это не критично. Для прямого (RU -> ES) greedy лучше
# (41,6 против 37,8), поэтому beam включается только для обратного.
MT_BEAMS_REVERSE = max(1, int(os.environ.get("AURALOOM_MT_BEAMS_REVERSE", "4")))
# Исходящий перевод: по замеру greedy точнее (chrF 41,6 против 37,8
# у beam=4) и втрое быстрее. Стабильность фразы обеспечивается кэшем и
# самим ASR; увеличение beam калечит качество — не трогаем.
MT_BEAMS_FORWARD = max(1, int(os.environ.get("AURALOOM_MT_BEAMS_FORWARD", "1")))

# Недосклеенные куски реплики собеседника не должны ждать последнюю часть
# вечно: если последний кусок потерялся (переполнение очереди, обрыв записи
# в stdin движка), остаток приклеивался к СЛЕДУЮЩЕЙ фразе, и две разные
# реплики уходили в распознавание как одна. Основной признак — номер фразы
# (GUI нумерует каждую отправленную реплику), таймаут и ограничение объёма —
# страховка для источника без номера.
PEER_PARTS_TTL = max(1.0, float(os.environ.get("AURALOOM_PEER_PARTS_TTL", "8")))
PEER_PARTS_MAX_BYTES = int(os.environ.get("AURALOOM_PEER_PARTS_MAX", "2000000"))
# Сколько секунд без единого события прогресса считаем оборванным соединением
# при загрузке модели (huggingface_hub сам ретраит короткие обрывы).
DOWNLOAD_STALL_SEC = float(os.environ.get("AURALOOM_DOWNLOAD_STALL", "600"))

# Версия протокола GUI <-> движок. Меняется при любом изменении полей
# команд/событий: GUI сравнивает её с boot-событием и предупреждает,
# если рядом работает движок от другой сборки (частый случай — старый
# процесс движка после обновления EXE: фиксы не доезжают, а ошибок нет).
# Писать ли распознанный/переведённый текст в лог строками [mt]. По
# умолчанию выключено (это содержимое разговора); включается на время
# разбора: set AURALOOM_LOG_MT_TEXT=1.
MT_LOG_TEXT = os.environ.get("AURALOOM_LOG_MT_TEXT", "") not in (
    "", "0", "false", "False")

PROTOCOL_VERSION = 3

# Почему фраза собеседника осталась без перевода (счётчики для отчёта).
SKIP_REASONS = {
    "empty": "распознавание пустое",
    "no_speech": "тишина/шум",
    "hallucination": "фильтр галлюцинаций",
    "lang": "язык не подтверждён",
    "no_mt": "нет модели перевода",
    "empty_ru": "перевод пустой",
    "own_voice": "свой голос (эхо в захвате)",
    "duplicate": "повтор уже переведённой фразы",
}


def _hf_hub_dir() -> str:
    """Каталог кэша HuggingFace (оттуда движок берёт модели).

    Резолвим тем же кодом, что реестр и загрузчик: иначе `HF_HOME`,
    `HUGGINGFACE_HUB_CACHE` и раскрытие `%USERPROFILE%` давали разные
    папки — модель скачана, а движок/каталог её не видят.
    """
    if mreg is not None:
        return mreg.hf_hub_dir()
    return os.environ.get("HF_HUB_CACHE") or os.path.expanduser(
        os.path.join("~", ".cache", "huggingface", "hub"))


def _ref_sig(path: str) -> tuple:
    """Подпись reference: путь + mtime + размер.

    Без mtime повторная сборка reference по тому же пути считалась
    «уже загруженной», и клонированный голос не менялся.
    """
    try:
        st = os.stat(path)
        return (os.path.normcase(os.path.abspath(path)),
                getattr(st, "st_mtime_ns", 0), st.st_size)
    except Exception:
        return ("", 0, 0)


def _model_installed(name) -> bool:
    """Есть ли модель уже на диске. Ничего не скачивает."""
    if not name:
        return False
    name = _chain_name(name)
    if os.path.isdir(name):          # локальная папка с моделью
        try:
            return bool(os.listdir(name))
        except Exception:
            return False
    if mreg is not None:
        # снапшот с одним config.json — это необорванная загрузка, а не
        # готовая модель
        return bool(mreg.installed(name))
    base = os.path.join(_hf_hub_dir(), "models--" + name.replace("/", "--"))
    try:
        snaps = os.path.join(base, "snapshots")
        if not os.path.isdir(snaps):
            return False
        for rev in os.listdir(snaps):
            folder = os.path.join(snaps, rev)
            try:
                files = []
                for root, _d, fs in os.walk(folder):
                    files.extend(fs)
            except OSError:
                continue
            if "config.json" in files and any(
                    f.endswith((".bin", ".safetensors", ".pth", ".onnx"))
                    for f in files):
                return True
        return False
    except Exception:
        return False


def _cyrillic_ratio(text: str) -> float:
    """Доля кириллицы среди букв (для защиты от русского TTS во входящем)."""
    letters = [ch for ch in (text or "") if ch.isalpha()]
    if not letters:
        return 0.0
    cyr = [ch for ch in letters if "\u0400" <= ch <= "\u04ff"]
    return len(cyr) / float(len(letters))


def _text_similarity(a: str, b: str) -> float:
    """Похожесть двух реплик без пунктуации и регистра."""
    import difflib
    import re

    def norm(t: str) -> str:
        return " ".join(re.sub(r"[^\w\s]", " ", (t or "").lower()).split())
    na, nb = norm(a), norm(b)
    if not na or not nb:
        return 0.0
    if na == nb:
        return 1.0
    return difflib.SequenceMatcher(None, na, nb).ratio()


def _chain_problem(chain) -> str:
    """Почему цепочка непригодна; пустая строка — всё в порядке.

    Возвращает человекочитаемую причину, а не просто False: без неё в
    логе оставалось «не загрузилась» и не было видно, что именно лежит
    в кэше (None, bool или вообще не пара).
    """
    if chain is None:
        return "объект цепочки отсутствует"
    for i, spec in enumerate(chain):
        if not isinstance(spec, (tuple, list)) or len(spec) < 2:
            return (f"элемент {i}: {type(spec).__name__}, "
                    "ожидалась пара (токенизатор, модель)")
        for name, obj in (("токенизатор", spec[0]), ("модель", spec[1])):
            if obj is None:
                return f"элемент {i}: {name} = None"
            if isinstance(obj, bool):
                return f"элемент {i}: {name} = bool({obj})"
    return ""


def _chain_ok(chain) -> bool:
    """Цепочка состоит из настоящих токенизатора и модели.

    Пустая цепочка — не повреждение, а отсутствие маршрута: её
    обрабатывает вызывающий код.
    """
    return not _chain_problem(chain)


def _chain_reason(chain) -> str:
    """Машинный код причины (для диагностики, без текста и путей).

    Человекочитаемый `_chain_problem()` остаётся в логе; в отчёт по
    allow-list попадает только этот код: `tokenizer_bool`, `model_none`,
    `not_pair`, `missing` или пустая строка.
    """
    if chain is None:
        return "missing"
    for spec in chain:
        if not isinstance(spec, (tuple, list)) or len(spec) < 2:
            return "not_pair"
        for name, obj in (("tokenizer", spec[0]), ("model", spec[1])):
            if obj is None:
                return f"{name}_none"
            if isinstance(obj, bool):
                return f"{name}_bool"
    return ""


def _object_kind(obj) -> str:
    """Тип элемента цепочки без repr и без содержимого объекта."""
    name = type(obj).__name__
    return name if len(name) <= 40 else "other"


def _chain_name(item) -> str:
    """Имя модели из элемента цепочки (строка или (имя, target-токен))."""
    return item[0] if isinstance(item, (list, tuple)) else item


def _asr_candidates() -> list[str]:
    """Установленные модели распознавания: env-имена + всё в кэше."""
    names = [ASR_MODEL, ASR_FALLBACK]
    try:
        for entry in os.listdir(_hf_hub_dir()):
            if entry.startswith("models--") and "faster-whisper" in entry:
                names.append(entry[len("models--"):].replace("--", "/"))
    except Exception:
        pass
    out: list[str] = []
    for name in names:
        if name and name not in out and _model_installed(name):
            out.append(name)
    return out

# Перевод на CPU: он занимает 0.6 ГБ VRAM и совсем немного GPU.
# Разница по скорости — 147 мс против 77 мс, зато видеопамять вся
# остаётся игре и XTTS.
MT_DEVICE = os.environ.get("AURALOOM_MT_DEVICE", "cpu")

# ---------------------------------------------------------------------------
# Режимы Fast / Balanced / Quality / Manual.
#
# Режим меняет ТОЛЬКО уже установленные модели и параметры декодирования:
# ничего не скачивается. Если вариант один, это видно в mode_info
# (asr_alternatives), а не заменяется выдуманной альтернативой.
# ---------------------------------------------------------------------------
MODES: dict[str, dict] = {
    "fast": {
        "title": "Fast",
        "compute": "int8_float16",
        "beam": 1,
        "stream_chunk": 20,
        "verify": 0,
        # короткие фразы тоже отдаём по мере синтеза (без проверки)
        "stream_short": True,
        "mt_device": "cpu",
    },
    "balanced": {
        "title": "Balanced",
        "compute": "int8_float16",
        "beam": 1,
        "stream_chunk": 30,
        "verify": 1,
        # Замер: стриминг короткой фразы — 481 мс до первого звука
        # вместо 1111 мс при полном синтезе с проверкой.
        "stream_short": True,
        "mt_device": "cpu",
    },
    "quality": {
        "title": "Quality",
        # Замер out/probe_vram_models.py (22.11): float16 занимает 2221 МБ
        # VRAM, int8_float16 — 1209 МБ при том же тексте на записях
        # пользователя (research/bench_int8_quality.py). Режим Quality
        # отличается beam/проверками, а не точностью ASR.
        "compute": "int8_float16",
        "beam": 3,
        "stream_chunk": 40,
        "verify": 2,
        "stream_short": False,
        "mt_device": "cpu",
    },
    "manual": {
        "title": "Manual",
        "compute": "int8_float16",
        "beam": 1,
        "stream_chunk": 30,
        "verify": 1,
        "stream_short": False,
        "mt_device": "cpu",
    },
}

# Размер чанка XTTS: чем меньше, тем раньше появляется первый звук.
# Важно, когда GPU занят игрой.
#
# Правка Этап C.7.2: было 10 — XTTS выдавал фразы «обрывками»: на стыке
# чанков пропадали слоги, слова не договаривались. 30 даёт связную речь
# с приемлемой задержкой (первый звук ~на 200 мс позже, чем при 10).
STREAM_CHUNK = int(os.environ.get("AURALOOM_STREAM_CHUNK", "30"))

# Сколько секунд синтеза слушать, прежде чем признать начало годным.
# Мусор на коротких фразах слышен сразу, поэтому ждать всю фразу не нужно
# (иначе первый звук задерживается на лишние ~1 с).
PREFIX_CHECK_SEC = 0.3


def _tone_params(text: str, ru: str = "", liveliness: int = 2) -> tuple[str, dict]:
    """Тон фразы -> параметры синтеза XTTS (злее/добрее).

    Тон определяется по РУССКОМУ тексту (что реально сказал игрок):
    перевод смягчает эмоцию («Вы ссаны ублюдки!» -> «¿Qué tal mi juego?»),
    и по испанскому её уже не поймать.

    liveliness — уровень от пользователя (0 — ровно, 3 — максимум): чем
    выше, тем свободнее сэмплирование и разнообразнее интонация.
    ВАЖНО: выше temperature=0.85 XTTS начинает «говорить кашей» —
    при 0.95 разборчивость падает до 12%. Поэтому потолок жёсткий.

    Модуль voice_tone лежит рядом (tools/). В EXE он тоже попадает в бандл.
    """
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import voice_tone
        tone = voice_tone.detect_tone_pair(ru, text) if ru else \
            voice_tone.detect_tone(text)
        params = dict(voice_tone.params_for_tone(tone))
        # Уровень живости сдвигает параметры, но не ломает потолок.
        # ВАЖНО: repetition_penalty НЕ понижаем — его снижение (до 3-5)
        # заставляет XTTS тараторить и зацикливаться. Держим 10 (дефолт).
        level = max(0, min(3, int(liveliness)))
        boost = (level - 2) * 0.03
        params["temperature"] = round(min(0.82,
                                         params.get("temperature", 0.79) + boost), 3)
        params["top_p"] = round(min(0.92,
                                    params.get("top_p", 0.88) + boost * 0.2), 3)
        params["top_k"] = max(1, min(80, int(params.get("top_k", 55)
                                          * (1 + boost))))
        # ТЕМП: держим 0.93-1.0. Выше 1.0 XTTS «тараторит» и глотает
        # согласные; ниже 0.92 — вяло и монотонно.
        params["speed"] = round(min(1.0, max(0.93,
                                            params.get("speed", 0.96) + boost * 0.15)), 3)
        # repetition_penalty держим высоким (дефолт XTTS = 10): ниже 8
        # модель начинает спешить и повторять слова.
        params["repetition_penalty"] = 10.0
        # top_k/top_p XTTS не принимает 0 — подстраховка
        params["top_k"] = max(1, int(params.get("top_k", 50)))
        params["top_p"] = min(0.99, max(0.01, float(params.get("top_p", 0.86))))
        return tone, params
    except Exception as exc:  # noqa: BLE001
        log(f"[engine] тон не определён ({type(exc).__name__}: {exc})")
        return "neutral", {"temperature": 0.75, "top_p": 0.86, "top_k": 50,
                           "speed": 1.02, "repetition_penalty": 5.0}


# Знаки, которые снимаем с краёв слова при сравнении повторов и имён.
_PUNCT = ".,!?;:¿¡…—–\"'()"


def _cyrillic_share(text: str) -> float:
    """Доля кириллицы среди букв (для проверки «это правда русский?»)."""
    letters = [ch for ch in text if ch.isalpha()]
    if not letters:
        return 0.0
    cyr = sum(1 for ch in letters if "\u0400" <= ch <= "\u04ff")
    return cyr / len(letters)


def _repeated_ngram(text: str, n_min: int = 3, n_max: int = 4,
                    limit: int = 3, min_words: int = 10) -> bool:
    """Есть ли в ДЛИННОМ тексте n-грамма, повторённая `limit` раз.

    На шуме/обрывках записи Whisper уходит в цикл и выдаёт одно и то же
    («...you're all the seasons and you're all the seasons and you're all
    the seasons»). Такой текст переводился дословно, и собеседник слышал
    бессмыслицу, поэтому его надо отбрасывать как галлюцинацию.

    Фразы из одного и того же повтора («Боже мой, Боже мой, Боже мой!»,
    «Vete a la mierda» три раза) — живая речь, а не цикл: у цикла повтор
    занимает только часть длинной фразы, поэтому требуем ещё и «хвост».
    """
    # Пунктуация не должна различать слова: «caballo?» и «caballo» —
    # один и тот же повтор, иначе цикл с разными знаками не ловится.
    words = [w.strip(_PUNCT) for w in text.split()]
    words = [w for w in words if w]
    if len(words) < max(min_words, limit * n_min):
        return False
    for n in range(n_min, n_max + 1):
        seen: dict = {}
        for i in range(len(words) - n + 1):
            gram = tuple(words[i:i + n])
            seen[gram] = seen.get(gram, 0) + 1
            if seen[gram] >= limit and seen[gram] * n <= 0.6 * len(words):
                return True
    return False


# Известные ослышки имён в распознанной речи. Правим ТЕКСТ, а не
# подсказку декодеру: замер (out/probe_hw_halluc.py) показал, что hotwords
# из глоссария на не-речи (белый шум, розовый шум, цифровая тишина) дают
# 3 из 3 «de Linde, Blackwater, Saint Denis, Valentine…» — ровно тот бред,
# который владелец слышал из фона. Без подсказки — 0 из 3. Замена ниже
# требует точного совпадения слов, поэтому имя в шуме выдумать не может.
_ASR_NAME_FIXES = (
    (("mars", "al"), "Marshall"),
    (("marsal",), "Marshall"),
)


def fix_asr_names(text: str) -> str:
    """Починить известные ослышки имён («Mars al» -> «Marshall»)."""
    if not text:
        return text
    tokens = text.split()
    out: list[str] = []
    i = 0
    while i < len(tokens):
        hit = False
        for keys, name in _ASR_NAME_FIXES:
            n = len(keys)
            if i + n > len(tokens):
                continue
            chunk = [t.strip(_PUNCT).lower() for t in tokens[i:i + n]]
            if chunk != list(keys):
                continue
            last = tokens[i + n - 1]
            tail = ""
            while last and last[-1] in _PUNCT:
                tail = last[-1] + tail
                last = last[:-1]
            out.append(name + tail)
            i += n
            hit = True
            break
        if not hit:
            out.append(tokens[i])
            i += 1
    return " ".join(out)


# Заготовки Whisper из обучающих субтитров: на шуме модель «прощается со
# зрителем» («We'll see you next time»). Проверяем только короткий текст,
# чтобы не выбросить живую фразу, где эти слова стоят рядом с другими.
_BOILERPLATE = (
    "see you next time", "see you in the next video",
    "thanks for watching", "thank you for watching",
    "like and subscribe", "subscribe to my channel",
)

# Мычание и вздохи: смысла в них нет, а в переводе из них получается «Угу»,
# которое уходит в озвучку.
_FILLERS = frozenset((
    "mm", "mmm", "mmmm", "mm-mm", "mm-hmm", "mmhmm", "mhm", "hm", "hmm",
    "uh", "uh-huh", "um", "erm",
))


def _is_filler(text: str) -> bool:
    """Текст — только мычание/вздохи («Mm-mm», «Hmm»)."""
    words = [w.strip(_PUNCT).lower() for w in text.split()]
    words = [w for w in words if w]
    return bool(words) and len(words) <= 3 and all(w in _FILLERS for w in words)


def _pure_repetition(text: str, max_words: int = 8,
                     min_reps: int = 4) -> bool:
    """Весь короткий текст — один и тот же повтор 4+ раза.

    Реальные галлюцинации из фона: «Look, look, look, look, look, look.»
    (в переводе «Смотри, смотри, смотри…»), «Apres, apres, apres…»,
    «Watch out, watch out, watch out, watch out.». Это цикл декодера, а не
    речь: живой человек повторяет фразу 2–3 раза, и рядом обычно есть
    другие слова («Vete a la mierda» x3, «Пошёл нахуй» x3), а тут весь
    сегмент — один и тот же повтор.
    """
    words = [w.strip(_PUNCT).lower() for w in text.split()]
    words = [w for w in words if w]
    if not words or len(words) > max_words:
        return False
    for n in (1, 2):
        if len(words) % n:
            continue
        if len(words) // n < min_reps:
            continue
        gram = words[:n]
        if all(words[i:i + n] == gram for i in range(0, len(words), n)):
            return True
    return False


def is_hallucination(text: str) -> bool:
    """Похоже ли это на галлюцинацию Whisper (текст из тишины/шума)?

    Whisper на шуме и тишине выдаёт заготовки: «Субтитры сделал…»,
    «Продолжение следует…», «Спасибо за просмотр» и т.п., а на обрывках
    речи — зацикленные повторы. Их озвучивать нельзя.
    """
    if not text:
        return True
    low = text.lower().strip()
    if len(low) < 4:
        return True
    markers = (
        "субтитры", "продолжение следует", "спасибо за просмотр",
        "дimaторзок", "dimatorzok", "субтитры сделал", "www.", "http",
        "thanks for watching", "gracias por ver", "подписывайтесь",
        "лайк", "комментарий",
        "постарше", "мне нужно", "ты не знаешь", "я не знаю, что это",
        "пожалуйста, послушайте", "кхм",
    )
    if any(m in low for m in markers):
        return True
    if len(low.split()) <= 6 and any(b in low for b in _BOILERPLATE):
        return True
    if _is_filler(low) or _pure_repetition(low):
        return True
    return _repeated_ngram(low)


_emit_lock = threading.Lock()


def _download_script_candidates() -> list[str]:
    """Где искать `download_model.py`, в порядке приоритета.

    В собранной версии `live_translate.py` лежит внутри бандла
    (`_MEIPASS/tools`), но сам загрузчик мог не попасть в allowlist
    PyInstaller. Тогда путь рядом с `__file__` не существует, и раньше
    дочерний python падал с `can't open file ... download_model.py`.
    Поэтому проверяем несколько реальных раскладок, а не доверяем одной.
    """
    here = os.path.dirname(os.path.abspath(__file__))
    raw = [os.path.join(here, "download_model.py")]
    meipass = getattr(sys, "_MEIPASS", "")
    if meipass:
        raw.append(os.path.join(meipass, "tools", "download_model.py"))
    exe_dir = os.path.dirname(os.path.abspath(sys.executable or ""))
    raw.append(os.path.join(exe_dir, "tools", "download_model.py"))
    raw.append(os.path.join(os.getcwd(), "tools", "download_model.py"))
    candidates: list[str] = []
    for path in raw:
        norm = os.path.normcase(os.path.abspath(path))
        if all(os.path.normcase(os.path.abspath(p)) != norm
               for p in candidates):
            candidates.append(path)
    return candidates


def _download_script() -> str:
    """Путь к скрипту загрузчика; "" если он не найден ни в одной раскладке.

    Тесты подменяют путь через `AURALOOM_DOWNLOAD_SCRIPT`. Пустой результат
    обрабатывает `_download_one_locked`: пользователь получает конкретную
    ошибку со списком проверенных путей, а не хвост чужого traceback.
    """
    override = os.environ.get("AURALOOM_DOWNLOAD_SCRIPT", "")
    if override:
        return override
    for candidate in _download_script_candidates():
        if os.path.isfile(candidate):
            return candidate
    return ""


def _read_new_lines(path: str, offset: int):
    """Прочитать новые строки файла с позиции offset: (новая позиция, события)."""
    events = []
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            fh.seek(offset)
            for line in fh:
                if not line.endswith(chr(10)):
                    break            # недописанная строка — прочитаем позже
                parsed = _parse_download_line(line)
                if parsed:
                    events.append(parsed)
            offset = fh.tell()
    except OSError:
        pass
    return offset, events


def _tail_text(path: str, limit: int = 400) -> str:
    """Последняя непустая строка stderr загрузчика (для сообщения об ошибке)."""
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            lines = [line.strip() for line in fh if line.strip()]
    except OSError:
        return ""
    return lines[-1][:limit] if lines else ""


def _parse_download_line(line: str):
    """JSON-строка прогресса загрузчика; всё остальное — не наше."""
    text = (line or "").strip()
    if not text.startswith("{"):
        return None
    try:
        data = json.loads(text)
    except Exception:  # noqa: BLE001
        return None
    return data if isinstance(data, dict) and data.get("event") else None


def cleanup_stale_download_temps(max_age_seconds: float = 3600.0) -> int:
    """Удалить остатки auraloom_dl_* после аварийного завершения.

    Обычный путь очищает файлы в finally. После kill/crash они могут
    остаться; удаляем только старые файлы с известным префиксом в системном
    temp, чтобы не трогать чужие данные и активные загрузки.
    """
    removed = 0
    try:
        cutoff = time.time() - max_age_seconds
        for name in os.listdir(tempfile.gettempdir()):
            if not name.startswith("auraloom_dl_"):
                continue
            path = os.path.join(tempfile.gettempdir(), name)
            try:
                if not os.path.isfile(path):
                    continue
                if os.path.getmtime(path) > cutoff:
                    continue
                os.remove(path)
                removed += 1
            except OSError:
                continue
    except Exception:  # noqa: BLE001
        return removed
    return removed


def _terminate_proc(proc, timeout: float = 8.0) -> None:
    """Остановить дочерний процесс загрузки вместе с его детьми."""
    try:
        proc.terminate()
    except Exception:  # noqa: BLE001
        return
    try:
        proc.wait(timeout=timeout)
        return
    except Exception:  # noqa: BLE001
        pass
    try:
        proc.kill()
        proc.wait(timeout=5)
    except Exception:  # noqa: BLE001
        pass


# F-1: сравнивать метки времени РАЗНЫХ процессов можно только при общей базе
# часов. На Windows time.monotonic - это QPC, общий для всех процессов
# (проверено в M1: 0,097 мс расхождения). На других платформах базу не
# гарантируем - там производные задержки не считаются, хранятся только метки.
CROSS_PROCESS_CLOCKS_COMPARABLE = sys.platform == "win32"


class _AckInbox:
    """Приёмник ACK воспроизведения в движке (Stage 3, M1).

    Только учёт подтверждённых потребителем фактов: последняя эпоха, номер
    ACK, накопленные consumed-кадры и текущий buffered-gauge по паре
    (sink, request). Никаких решений о синтезе, очередей или блокировок:
    ``apply`` вызывается из главного IPC-цикла и стоит O(1).

    Контракт (заморожен в DECISIONS и отчёте M1):
      * ``seq`` монотонен на (отправитель, sink): дубликаты и переупорядоченные
        события отбрасываются;
      * ``epoch`` - эпоха выходного потока sink: событие старой эпохи не
        меняет состояние новой;
      * ``consumed.frames`` кумулятивны в пределах эпохи и не убывают;
      * ``buffered.frames`` - абсолютный gauge: получатель его присваивает и
        никогда не вычитает повторно;
      * ``registered`` - барьер нового жизненного цикла request_id: сбрасывает
        накопленный consumed к нулю;
      * после терминального состояния (``note_terminal``) допустим только
        финальный учёт consumed, состояние не «воскресает».
    """

    MAX_KEYS = 256

    def __init__(self) -> None:
        self._state: "OrderedDict[tuple, dict]" = OrderedDict()
        self._sink_epoch: dict[str, int] = {}
        self.accepted = 0
        self.rejected = 0
        self.duplicates = 0
        self.overflow = 0
        self.terminal_rejected = 0

    @staticmethod
    def _fields_ok(msg) -> bool:
        if not isinstance(msg, dict):
            return False
        if msg.get("cmd") not in (None, "ack"):
            return False
        if not isinstance(msg.get("request_id"), str) or not msg["request_id"]:
            return False
        if not isinstance(msg.get("sink_id"), str) or not msg["sink_id"]:
            return False
        if msg.get("kind") not in ("registered", "buffered", "consumed"):
            return False
        for name in ("epoch", "seq", "frames", "sample_rate"):
            value = msg.get(name)
            if not isinstance(value, int) or isinstance(value, bool) or value < 0:
                return False
        if msg["epoch"] < 1 or msg["seq"] < 1:
            return False
        if msg["kind"] == "consumed" and msg["frames"] <= 0:
            return False
        ts = msg.get("timestamp")
        if not (isinstance(ts, (int, float)) and not isinstance(ts, bool)
                and float(ts) >= 0.0):
            return False
        # F-1: новые метки необязательны (совместимость со старым GUI), но
        # если пришли - должны быть числами.
        for name in ("event_ts", "ack_emit_ts", "callback_ts", "last_take_ts"):
            value = msg.get(name)
            if value is None:
                continue
            if (not isinstance(value, (int, float))
                    or isinstance(value, bool) or float(value) < 0.0):
                return False
        return True

    def _evict(self) -> None:
        victim = None
        for key, st in self._state.items():
            if st["terminal"]:
                victim = key
                break
        if victim is None:
            victim = next(iter(self._state))
        self._state.pop(victim, None)
        self.overflow += 1

    def apply(self, msg) -> bool:
        """Учесть одно ACK-событие. Никогда не бросает исключение."""
        try:
            return self._apply(msg)
        except Exception:  # noqa: BLE001 - телеметрия не может ронять IPC
            self.rejected += 1
            return False

    def _apply(self, msg) -> bool:
        if not self._fields_ok(msg):
            self.rejected += 1
            return False
        sink = str(msg["sink_id"])
        request = str(msg["request_id"])
        kind = str(msg["kind"])
        epoch = int(msg["epoch"])
        seq = int(msg["seq"])
        frames = int(msg["frames"])
        key = (sink, request)

        watermark = self._sink_epoch.get(sink)
        if watermark is not None and epoch < watermark:
            self.rejected += 1
            return False
        if watermark is None or epoch > watermark:
            self._sink_epoch[sink] = epoch

        st = self._state.get(key)
        if st is None:
            if len(self._state) >= self.MAX_KEYS:
                self._evict()
            st = {"epoch": 0, "seq": 0, "consumed": 0, "buffered": 0,
                  "terminal": False, "ack_receive_ts": 0.0,
                  "emit_to_receive_ms": None, "event_to_receive_ms": None}
            self._state[key] = st
        elif st["terminal"]:
            if kind != "consumed" or frames < st["consumed"]:
                self.terminal_rejected += 1
                self.rejected += 1
                return False
            # Финальный учёт уже сыгранного разрешён, состояние остаётся
            # терминальным: поздний ACK не открывает запрос заново.
            st["consumed"] = frames
            st["seq"] = max(st["seq"], seq)
            self._stamp_receive(st, msg)
            self.accepted += 1
            return True

        if epoch < st["epoch"]:
            self.rejected += 1
            return False
        if epoch > st["epoch"]:
            st["epoch"] = epoch
            st["seq"] = 0
            st["consumed"] = 0
            st["buffered"] = 0
        if seq <= st["seq"]:
            self.duplicates += 1
            self.rejected += 1
            return False
        if kind == "registered":
            # Новый жизненный цикл под тем же request_id: старые offsets
            # больше не продолжаются.
            st["consumed"] = 0
            st["buffered"] = 0
        elif kind == "buffered":
            # Абсолютный gauge: присваивание, никакого вычитания.
            st["buffered"] = frames
        else:
            if frames < st["consumed"]:
                self.rejected += 1
                return False
            st["consumed"] = frames
        st["seq"] = seq
        self._stamp_receive(st, msg)
        self.accepted += 1
        return True

    def _stamp_receive(self, st: dict, msg) -> None:
        """F-1: сохранить ВРЕМЯ ПОЛУЧЕНИЯ отдельно от времени отправки.

        ``ack_receive_ts`` - всегда. Производные интервалы - только если базы
        часов процессов сравнимы (Windows QPC); иначе чужие часы не вычитаем.
        """
        receive = time.monotonic()
        st["ack_receive_ts"] = receive
        emit_ts = msg.get("ack_emit_ts", msg.get("timestamp"))
        if CROSS_PROCESS_CLOCKS_COMPARABLE and emit_ts is not None:
            st["emit_to_receive_ms"] = round(
                (receive - float(emit_ts)) * 1000.0, 3)
        else:
            st["emit_to_receive_ms"] = None
        event_ts = msg.get("event_ts")
        if CROSS_PROCESS_CLOCKS_COMPARABLE and event_ts is not None:
            st["event_to_receive_ms"] = round(
                (receive - float(event_ts)) * 1000.0, 3)
        else:
            st["event_to_receive_ms"] = None

    def note_terminal(self, sink_id: str, request_id: str) -> None:
        """Отметить терминальное состояние запроса (поток закрыт/отменён).

        Вызывается из главного цикла будущим обработчиком ``stream_end``;
        в M1 существует для контракта и тестов.
        """
        st = self._state.get((str(sink_id), str(request_id)))
        if st is not None:
            st["terminal"] = True

    def view(self, sink_id: str, request_id: str):
        st = self._state.get((str(sink_id), str(request_id)))
        return None if st is None else dict(st)


def emit(obj: dict) -> None:
    """Отправить JSON-строку в stdout (и сразу.flush — GUI ждёт построчно).

    Потокобезопасно: используется глобальная блокировка, чтобы чанки
    входящего TTS (из рабочего потока) не перемешивались с ответами
    из главного цикла IPC.
    """
    line = json.dumps(obj, ensure_ascii=False) + "\n"
    with _emit_lock:
        sys.stdout.write(line)
        sys.stdout.flush()


LOG_FILE = None


def log(msg: str) -> None:
    """Служебное сообщение: в stderr И в файл (в EXE консоли нет)."""
    try:
        print(msg, file=sys.stderr, flush=True)
    except Exception:
        pass
    if LOG_FILE:
        try:
            with open(LOG_FILE, "a", encoding="utf-8") as fh:
                fh.write(msg + "\n")
        except Exception:
            pass


class TtsCancelled(synth_scheduler.SynthesisCancelled):
    """Ожидание защёлки TTS прервано отменой.

    Наследует SynthesisCancelled планировщика, поэтому все существующие
    обработчики отмены (воркер M3, исходящий синтез) распознают её как
    отмену, а не как ошибку. Контракт: защёлка при этом НЕ захвачена,
    release() делать нельзя.
    """


class _TtsHold:
    """Захват защёлки XTTS на время блока (для `with`).

    Владение явное: `__exit__` отпускает защёлку только если её захватил
    именно этот hold. Иначе отмена в `acquire` приводила бы к release()
    чужого захвата (NA-04).
    """

    def __init__(self, gate: "_TtsGate", priority: int,
                 cancel=None) -> None:
        self._gate = gate
        self._priority = priority
        self._cancel = cancel
        self._owned = False

    def __enter__(self) -> "_TtsHold":
        # Контракт acquire: либо исключение (защёлка не захвачена), либо
        # владение. Опираться на возвращённое значение нельзя - обёртки
        # вокруг acquire могут его не пробросить.
        self._gate.acquire(self._priority, cancel=self._cancel)
        self._owned = True
        return self

    def __exit__(self, *exc) -> bool:
        if self._owned:
            self._owned = False
            self._gate.release()
        return False


class _SeqCancel:
    """Адаптер для _TtsGate: отмена входящей озвучки по seq."""

    def __init__(self, engine: "Engine", seq: int) -> None:
        self._engine = engine
        self._seq = int(seq)

    def is_set(self) -> bool:
        return self._engine._incoming_cancelled(self._seq)


class _TtsGate:
    """Защёлка XTTS с приоритетом: своя речь не ждёт очередь входящих фраз.

    XTTS — одна модель в памяти и не потокобезопасна, поэтому синтез всё
    равно идёт по одному. Но входящая (русская) озвучка обрабатывается
    очередью из нескольких фраз, и обычный `threading.Lock` не гарантирует
    порядок: после освобождения замка следующая входящая фраза могла
    проскочить раньше исходящего перевода, и своя речь ждала ещё несколько
    фраз.

    Здесь ожидающие делятся на два класса: PRIO_OUT — исходящий перевод
    (то, что сказал пользователь) и пересборка голоса; PRIO_IN — входящая
    озвучка в наушники. Входящая не захватывает замок, пока ждёт хоть один
    исходящий. Ждать приходится только остаток фразы, которая уже
    синтезируется, а не всю очередь.
    """

    PRIO_OUT = 0
    PRIO_IN = 1

    def __init__(self) -> None:
        self._cond = threading.Condition()
        self._busy = False
        # Поток-владелец защёлки: release() без владения запрещён (NA-04).
        self._owner: int | None = None
        self._waiting = [0, 0]
        # Сколько последний acquire ждал — по потоку, для строки таймингов.
        self._tls = threading.local()

    def acquire(self, priority: int = PRIO_OUT, cancel=None) -> bool:
        """Захватить защёлку. Возвращает True; при отмене бросает TtsCancelled.

        Контракт владения: успешный вызов всегда означает, что вызывающий
        поток владеет защёлкой и обязан вызвать release(). При отмене
        (``cancel`` уже выставлен) защёлка НЕ захватывается и release()
        делать нельзя.

        Таймаут ожидания нужен только для проверки отмены: notify_all
        будит немедленно, поэтому обычная задержка не растёт.
        """
        t0 = time.perf_counter()
        with self._cond:
            # Отмена ДО захвата: защёлка свободна, но брать её нельзя.
            if cancel is not None and cancel.is_set():
                raise TtsCancelled("tts_gate_wait")
            self._waiting[priority] += 1
            try:
                while self._busy or any(self._waiting[p]
                                        for p in range(priority)):
                    if cancel is not None and cancel.is_set():
                        raise TtsCancelled("tts_gate_wait")
                    self._cond.wait(0.05)
                self._busy = True
                self._owner = threading.get_ident()
            finally:
                self._waiting[priority] -= 1
        self._tls.wait_ms = int((time.perf_counter() - t0) * 1000)
        return True

    @property
    def wait_ms(self) -> int:
        """Сколько ТЕКУЩИЙ поток ждал замок при последнем захвате."""
        return int(getattr(self._tls, "wait_ms", 0))

    def release(self) -> None:
        """Отпустить защёлку. Только владелец; иначе RuntimeError."""
        me = threading.get_ident()
        with self._cond:
            if not self._busy or self._owner != me:
                raise RuntimeError("TtsGate.release без владения")
            self._owner = None
            self._busy = False
            self._cond.notify_all()

    def hold(self, priority: int = PRIO_IN, cancel=None) -> _TtsHold:
        """Захватить замок на время блока с указанным приоритетом."""
        return _TtsHold(self, priority, cancel)

    def __enter__(self) -> "_TtsGate":
        # Обычный `with self.lock` — это исходящий синтез/пересборка голоса.
        self.acquire(self.PRIO_OUT)
        return self

    def __exit__(self, *exc) -> bool:
        self.release()
        return False


class Engine:
    """Модели и логика перевода. Загружаются один раз и живут в памяти."""

    def __init__(self) -> None:
        self.asr = None
        # Имя загруженной модели распознавания (для выбора в интерфейсе).
        self.asr_model = ""
        # Выбранная пользователем ASR: может быть ещё не загружена.
        # Выбор — настройка, а не факт загрузки весов.
        self.asr_wanted = ""
        self.mt_tok = None
        self.mt = None
        # Единый слой TTS (tools/tts_backends.py): XTTS-v2, Qwen3-TTS,
        # ZONOS3-Mini или MOSS-TTS-Realtime; смена — switch_tts().
        # `self.tts` — совместимый алиас на загруженную модель.
        self.tts = None
        self.tts_backend = None
        requested_engine = os.environ.get(
            "AURALOOM_TTS_ENGINE",
            getattr(policy, "DEFAULT_ENGINE", "zonos3-mini"))
        if policy is not None:
            self.tts_engine = policy.sanitize_engine(
                requested_engine, os.environ.get("AURALOOM_WORKSPACE"))
        else:
            self.tts_engine = requested_engine
        if self.tts_engine not in tts_backends.ENGINE_IDS:
            self.tts_engine = getattr(policy, "DEFAULT_ENGINE", "zonos3-mini")
        self.tts_state = "STOPPED"
        self.tts_error = ""
        # Поколение попытки загрузки TTS: смена движка увеличивает его,
        # чтобы устаревшая загрузка не объявила себя готовой.
        self._tts_seq = 0
        # Один switch_tts за раз: два быстрых клика иначе грузили две модели
        # одновременно (CUDA OOM / перемешанное состояние).
        self._tts_switch_lock = threading.Lock()
        # Профиль производительности: выбор и фактически применённый.
        # Каталог/разрешение - auraloom_stream.profiles, не выдуманный список.
        self.hardware_profile = ""
        self.hardware_profile_active = ""
        self.gpt_latent = None
        self.spk_emb = None
        # Одна TTS-модель на оба направления; замок с приоритетом, чтобы
        # исходящий перевод не стоял за очередью входящих фраз.
        self.lock = _TtsGate()
        # M3: доступ к Engine сериализован между IPC-циклом, рабочим синтеза
        # и воркером входящей озвучки. RLock - потому что вложенные вызовы
        # (process_outgoing -> speak) идут из одного потока.
        self.engine_lock = threading.RLock()
        # Токен отмены ТЕКУЩЕГО задания в этом потоке (ставит планировщик).
        self._cancel_local = threading.local()
        # Отменённые seq входящей озвучки: сигнал из IPC-цикла.
        self._incoming_cancel: set[int] = set()
        self.load_ms = 0
        # Уровень живости (0 — ровно, 3 — максимум). Пользователь задаёт
        # ползунком; тон фразы сдвигает параметры поверх него.
        self.liveliness = 2
        # Язык перевода: es (по умолчанию), en, ow (олдвест), it, mg (мегрельский)
        self.lang = "es"
        # Язык входящего перевода (речь собеседника). НЕ связан с self.lang:
        # исходящий и входящий каналы могут переводить на разные языки.
        self.incoming_lang = "ru"
        # Язык, на котором говорит пользователь (источник исходящего перевода).
        # Сейчас надёжно поддержан только русский: MT-веса ru->X уже есть, а
        # X->ru требует отдельной модели (появится после установки пакета).
        self.src_lang = "ru"
        # Кэш моделей перевода: код -> (токенизатор, модель).
        # Держим не больше двух (текущий + испанский), чтобы не съедать RAM.
        self._mt_cache: dict[str, list] = {}
        # Замок кэша цепочек: загрузка (долгая), очистка и вытеснение идут
        # из разных потоков (исходящая фраза, входящая речь собеседника,
        # смена языка). Без него частично собранная или только что
        # вытесненная цепочка могла быть прочитана как готовая.
        self._mt_lock = threading.RLock()
        # Кэш готовых переводов (ROADMAP 4.5): повторная фраза не гоняет
        # модель заново. Ключ — (направление, язык, текст), значение — перевод.
        self._text_cache: "OrderedDict[tuple, str]" = OrderedDict()
        self._text_cache_max = 512
        self._text_cache_lock = threading.Lock()
        self.cache_hits = 0
        self.cache_misses = 0
        # Глоссарий терминов (ROADMAP 4.6–4.7); загружается лениво.
        self.glossary = None
        # ---------- перехват речи других игроков ----------
        self._peer_q: "queue.Queue" = queue.Queue(maxsize=8)
        self._peer_thread: threading.Thread | None = None
        # Куски одной длинной фразы собеседника (транспорт из GUI):
        # склеиваются обратно ДО распознавания, иначе каждые 5 с
        # переводились как отдельные реплики без контекста.
        self._peer_parts: list[bytes] = []
        self._peer_parts_id: int | None = None   # номер незаконченной фразы
        self._peer_parts_at = 0.0                # когда получен первый кусок
        # Очередь входящего синтеза: голос один (XTTS), поэтому фразы
        # озвучиваются строго по очереди, а не параллельными потоками.
        self._incoming_jobs: list[tuple] = []
        self._incoming_ops: dict[int, str] = {}
        self._incoming_cur_op = ""
        # seq фразы, которая СЕЙЧАС синтезируется (None между фразами).
        # Единственный корректный источник для stop-отмены: раньше код
        # обращался к несуществующему _incoming_seq (NA-03).
        self._incoming_active_seq: int | None = None
        self._incoming_jobs_lock = threading.Lock()
        self._incoming_worker_on = False
        # Язык чужой речи: "auto" (определяем сами) или es/en/it/ru
        self.peer_lang = "auto"
        # Автоскачивание недостающих пакетов перевода — ВЫКЛЮЧЕНО по умолчанию.
        # Включается только пользователем в настройках приложения.
        self.auto_download = False
        self._downloaded: set[str] = set()
        # Управление моделями (Model Manager).
        self.loaded = False
        self.reference = ""
        self._reference_sig: tuple = ("", 0, 0)
        self._cancel_requests: set[str] = set()
        # Отмена — это не ошибка: download_run должен получить CANCELLED,
        # иначе GUI показывает «ошибка загрузки» после штатной отмены.
        self._download_cancelled: set[str] = set()
        self._download_ids: set[str] = set()
        self._chain_repos: dict[str, list[str]] = {}
        # Подтверждённый язык собеседника (режим auto, фаза 4).
        self.peer_lang_confirmed = ""
        self._lang_hits: list[tuple[str, float]] = []
        self._peer_lang_prob = 0.0
        self._peer_lang_min_sec = float(
            os.environ.get("AURALOOM_PEER_LANG_MIN_SEC", "1.1"))
        self._peer_lang_min_words = int(
            os.environ.get("AURALOOM_PEER_LANG_MIN_WORDS", "2"))
        # ---------- режим работы и метрики ----------
        self.mode = "balanced"
        self.asr_compute = ASR_COMPUTE
        self.beam_size = 1
        self.stream_chunk = STREAM_CHUNK
        self.verify_attempts = 1
        # Стримить и короткие фразы (без полного синтеза и проверки).
        # Включается режимом Fast/Balanced: первый звук приходит раньше,
        # но проверка распознаванием для этих фраз не выполняется.
        self.stream_short = True
        self.mt_device = MT_DEVICE
        # Поколение результатов: растёт при любой смене настроек, старые
        # результаты после неё отбрасываются (generation guards).
        self.gen = 0
        self._last_translated = ""
        self._peer_seq = 0
        self.dropped = 0
        self.cancelled = 0
        # Фразы, которые были, но остались без перевода: причина -> счётчик.
        self.skipped: dict[str, int] = {key: 0 for key in SKIP_REASONS}
        # Причина последнего пустого результата transcribe_peer (для счётчиков).
        self._asr_skip = ""
        # Ожидают озвучки: тайминги ASR/MT для строки «фраза целиком».
        self._pending_timings: list[dict] = []
        self.diagnostics = None
        # Последнее, что мы САМИ сказали в игру — по нему отсекаем
        # собственный голос, попавший в перехват из наушников.
        self.last_spoken: list[str] = []
        # Последняя фраза, распознанная из МИКРОФОНА. Если она вернётся
        # в захвате (loopback), входящий канал её не переводит.
        self._last_out_src: tuple[str, float] = ("", 0.0)
        # Полная трассировка сбоя перевода пишется один раз за процесс:
        # без неё «'bool' object is not callable» нечем локализовать.
        self._chain_trace_logged = False
        # Диагностика: текущая операция в этом потоке (фраза), история
        # попыток загрузки цепочек и последний снимок окружения движка.
        self._diag_local = threading.local()
        self._diag_chain_attempts: dict[str, list[dict]] = {}
        self._diag_env: dict = {}
        # ---------- Stage 6: integrated Streaming Engine ----------
        # Opt-in. If it cannot start, `self.streaming` stays None and every
        # call site keeps the old engine (fallback is mandatory).
        self.tts_stream_mode = str(
            os.environ.get("AURALOOM_TTS_STREAM_MODE", "full")).strip().lower()
        self.streaming = None
        self._streaming_error = str(_STREAM_COMPONENT.get("error") or "")
        if _streaming_requested() and streaming_host is not None:
            try:
                host = streaming_host.StreamingHost(self, emit, log)
                if host.start():
                    self.streaming = host
                else:
                    self._streaming_error = host.error
            except Exception as exc:  # noqa: BLE001 - never break startup
                self._streaming_error = f"{type(exc).__name__}: {exc}"
                log(f"[stream] host init failed, old engine stays: "
                    f"{self._streaming_error}")

    # ---------- диагностика ----------
    def _diag_ensure(self) -> None:
        """Поля диагностики для объектов, созданных без __init__ (тесты)."""
        if not hasattr(self, "_diag_local"):
            self._diag_local = threading.local()
        if not hasattr(self, "_diag_chain_attempts"):
            self._diag_chain_attempts = {}

    def _diag_begin(self, direction: str = "outgoing",
                    op_id: str | None = None,
                    seq: int | None = None) -> str:
        """Начать операцию (фразу): у неё будет один op_id до конца.

        GUI создаёт op_id в момент нажатия PTT и передаёт его сюда, поэтому
        захват и открытие микрофона попадают в ту же операцию, что ASR/MT.
        seq (номер фразы в канале) сохраняется в контексте: каждое событие
        этапа несёт и его, чтобы отчёт связывал ASR/MT/TTS одной реплики.
        """
        self._diag_ensure()
        op = str(op_id or "") or (
            diag.new_op_id(direction) if diag is not None else "")
        ctx = {"op_id": op, "dir": direction}
        if seq is not None:
            ctx["seq"] = int(seq)
        self._diag_local.ctx = ctx
        return op

    def _diag_finish(self) -> None:
        self._diag_local.ctx = None

    def _diag(self, stage: str, status: str, **fields) -> None:
        """Событие этапа. Никогда не бросает и не блокирует тракт."""
        try:
            if diag is None or emit is None:
                return
            self._diag_ensure()
            ctx = getattr(self._diag_local, "ctx", None) or {}
            event = {
                "event": "diag",
                "schema": diag.SCHEMA_VERSION,
                "run_id": _diag_run_id(),
                "op_id": fields.pop("op_id", "") or ctx.get("op_id", ""),
                "dir": fields.pop("dir", "") or ctx.get("dir", ""),
                "stage": stage,
                "status": status,
                "attempt": int(fields.pop("attempt", 1) or 1),
            }
            seq = fields.pop("seq", None)
            if seq is None:
                seq = ctx.get("seq")
            if seq is not None:
                event["seq"] = seq
            event.update(fields)
            emit(event)
        except Exception:
            return

    def _diag_chain_snapshot(self, key: str) -> dict:
        """Безопасный снимок состояния цепочки в момент ошибки.

        Ни repr объектов, ни весов, ни словарей: только типы, наличие,
        размеры словарей и результат существующих проверок.
        """
        self._diag_ensure()
        info: dict = {"chain_key": key}
        try:
            entry = self._mt_cache.get(key)
            info["cached"] = key in self._mt_cache
            info["cache_keys"] = list(self._mt_cache)
            info["object_type"] = type(entry).__name__
            info["length"] = len(entry) if isinstance(
                entry, (list, tuple)) else None
            info["chain_ok"] = bool(_chain_ok(entry))
            info["problem"] = _chain_problem(entry)
            info["repos"] = list(
                getattr(self, "_chain_repos", {}).get(key, []))
            info["attempts"] = list(self._diag_chain_attempts.get(key, []))
            elements = []
            for index, spec in enumerate(entry or []):
                item: dict = {"index": index}
                try:
                    item["spec_type"] = type(spec).__name__
                    item["length"] = (len(spec)
                                      if hasattr(spec, "__len__") else None)
                    tok = spec[0] if item["length"] else None
                    model = spec[1] if (item["length"] or 0) > 1 else None
                    target = spec[2] if (item["length"] or 0) > 2 else None
                    item["tokenizer_type"] = type(tok).__name__
                    item["model_type"] = type(model).__name__
                    item["tokenizer_none"] = tok is None
                    item["model_none"] = model is None
                    vocab = getattr(tok, "vocab_size", None)
                    item["tokenizer_vocab_size"] = (int(vocab)
                                                    if isinstance(vocab, int)
                                                    else None)
                    cfg = getattr(model, "config", None)
                    mvocab = getattr(cfg, "vocab_size", None)
                    item["model_vocab_size"] = (int(mvocab)
                                               if isinstance(mvocab, int)
                                               else None)
                    dmodel = getattr(cfg, "d_model", None)
                    item["d_model"] = (int(dmodel)
                                       if isinstance(dmodel, int) else None)
                    if target:
                        item["target_token"] = str(target)
                except Exception as exc:  # noqa: BLE001
                    item["error"] = type(exc).__name__
                elements.append(item)
            info["elements"] = elements
        except Exception as exc:  # noqa: BLE001
            info["snapshot_error"] = type(exc).__name__
        return info

    # ---------- загрузка ----------
    def missing_for_load(self) -> list[str]:
        """Чего не хватает для запуска инференса (пусто — всё на диске)."""
        missing: list[str] = []
        if not _asr_candidates():
            missing.append("модель распознавания речи (Whisper)")
        chain = _mt_names(self.lang)
        if not chain or any(not _model_installed(_chain_name(i))
                            for i in chain):
            missing.append(f"модель перевода {self.src_lang}->{self.lang}")
        return missing

    def load(self, reference: str) -> None:
        # Проверяем ДО import torch: на пустом профиле незачем грузить
        # тяжёлый стек, а пользователю нужен конкретный список того, что
        # скачать. Раньше здесь был общий RuntimeError без деталей.
        missing = self.missing_for_load()
        if missing:
            raise ModelsMissingError(missing)
        import torch
        self.reference = reference or self.reference
        from faster_whisper import WhisperModel
        from transformers import AutoTokenizer, AutoModelForSeq2SeqLM

        t0 = time.time()
        # распознавание: пробуем лёгкую модель, при неудаче — тяжёлую
        # ASR_COMPUTE: float16 (качество) или int8_float16 (экономия VRAM).
        # Замер: int8_float16 даёт тот же текст, но VRAM 2241 -> 1019 МБ
        # и распознавание в ~2.4 раза быстрее.
        self.asr = None
        ordered = [self._pick_asr(self.mode)] + [ASR_MODEL, ASR_FALLBACK]
        for name in ordered:
            if not name or not _model_installed(name):
                continue
            try:
                self.asr = WhisperModel(name, device="cuda",
                                        compute_type=self.asr_compute)
                self.asr_model = name
                log(f"[engine] распознавание: {name} ({self.asr_compute})")
                break
            except Exception as exc:  # noqa: BLE001
                log(f"[engine] не удалось загрузить {name}: {exc}")
        if self.asr is None:
            raise RuntimeError("не удалось загрузить модель распознавания")
        # Прогрев ASR: первый реальный вызов transcribe() иначе тратит
        # 8-10 с на компиляцию CUDA-ядер. Прогреваем тишиной на src_lang.
        try:
            import numpy as np
            _segs, _info = self.asr.transcribe(
                np.zeros(SR_ASR, dtype=np.float32),
                language=self.src_lang, beam_size=1, vad_filter=False,
                temperature=0.0, compression_ratio_threshold=2.4,
                no_speech_threshold=0.6, log_prob_threshold=-1.0)
            # transcribe() возвращает ленивый генератор сегментов;
            # без list() он не выполняет работу и прогрев не происходит.
            list(_segs)
        except Exception as exc:  # noqa: BLE001
            log(f"[engine] прогрев ASR не удался: {exc}")

        # перевод: по умолчанию на CPU — освобождаем видеопамять для игры
        self._mt_for(self.lang)
        self.load_ms = int((time.time() - t0) * 1000)
        self.loaded = True
        log(f"[engine] ASR + перевод загружены за {self.load_ms} мс "
            f"(перевод на {MT_DEVICE})")

        # Поток перехвата чужой речи (стартует сразу, но звук приходит
        # только когда приложение его присылает).
        if self._peer_thread is None:
            self._peer_thread = threading.Thread(target=self._peer_loop,
                                                 daemon=True)
            self._peer_thread.start()

        # TTS — необязательная часть: без установленной модели движок
        # продолжает распознавать и переводить (ASR/MT), а озвучка ждёт
        # установки весов. Иначе отсутствие TTS-модели валило весь движок.
        self._start_tts(reference)

    # ---------- выбор моделей ----------
    def models_info(self) -> dict:
        """Что реально установлено на диске (без скачивания).

        Интерфейс показывает только это: один вариант — значит один, без
        фиктивных переключателей.
        """
        asr = [{"name": n, "active": n == self.asr_model}
               for n in _asr_candidates()]
        mt = []
        for code in ("es", "en", "ow", "it"):
            chain = _mt_names(code)
            mt.append({
                "pair": f"ru->{code}",
                "models": [_chain_name(i) for i in chain],
                "installed": bool(chain) and all(
                    _model_installed(_chain_name(i)) for i in chain),
            })
        for src in ("es", "en", "it"):
            chain = _reverse_mt_names(src)
            mt.append({
                "pair": f"{src}->ru",
                "models": [_chain_name(i) for i in chain],
                "installed": bool(chain) and all(
                    _model_installed(_chain_name(i)) for i in chain),
            })
        tts = []
        for engine_id in tts_backends.engine_ids():
            spec = tts_backends.engine_spec(engine_id)
            blocked = ""
            if policy is not None:
                blocked = policy.blocked_reason(
                    engine_id, os.environ.get("AURALOOM_WORKSPACE"))
            tts.append({
                "id": engine_id,
                "name": spec["title"],
                "installed": tts_backends.model_installed(engine_id),
                "active": engine_id == self.tts_engine,
                "license": spec["license"],
                "license_blocked": bool(blocked),
                "blocked_reason": blocked,
                "streaming": spec["streaming"],
            })
        return {
            "model_store": mreg.hf_hub_dir() if mreg else "",
            "asr": asr,
            "asr_current": self.asr_model,
            "asr_selected": self.asr_wanted or self.asr_model,
            "tts": tts,
            "tts_current": tts_backends.engine_spec(
                self.tts_engine)["title"],
            # Активный движок = реально загруженный, а не цель выбора:
            # после неудачной загрузки tts_engine уже цель, backend пуст.
            "tts_active": (self.tts_engine
                           if self.tts_backend is not None
                           and self.tts_backend.loaded else ""),
            "tts_selected": self.tts_engine,
            "tts_engine": (self.tts_engine
                           if self.tts_backend is not None
                           and self.tts_backend.loaded else ""),
            "tts_state": self.tts_state,
            "mt": mt,
            "auto_download": self.auto_download,
            "src_languages": self.src_languages(),
            "src_current": self.src_lang,
        }

    def src_languages(self) -> list[dict]:
        """Языки, с которых можно переводить на выбранный язык."""
        out = [{"code": "ru", "name": "Русский", "installed": True}]
        for code in ("es", "en", "it"):
            if self.reverse_available(code):
                info = _lang_info(code)
                out.append({"code": code, "name": info["title"],
                            "installed": True})
        return out

    def set_src_lang(self, code: str) -> str:
        """Язык пользователя (источник исходящего перевода)."""
        code = (code or "").lower().strip()
        allowed = {item["code"] for item in self.src_languages()}
        if code not in allowed:
            log(f"[engine] язык пользователя {code!r} не поддержан "
                f"(доступны: {sorted(allowed)})")
            return self.src_lang
        self.src_lang = code
        log(f"[engine] язык пользователя: {code}")
        return self.src_lang

    # ---------- режимы работы ----------
    def _pick_asr(self, mode: str) -> str:
        """Выбранная пользователем или самая быстрая/качественная модель."""
        avail = _asr_candidates()
        if not avail:
            return ""
        if self.asr_wanted and self.asr_wanted in avail:
            return self.asr_wanted
        if mode == "fast":
            return next((n for n in avail if "small" in n), avail[0])
        return next((n for n in avail
                     if "turbo" in n or "large" in n), avail[0])

    def stats(self) -> dict:
        """Диагностика: RAM/VRAM, очереди, счётчики отмен/потерь."""
        vram = 0.0
        try:
            import torch
            if torch.cuda.is_available():
                vram = torch.cuda.memory_reserved() / (1024.0 * 1024.0)
        except Exception:
            pass
        return {
            "rss_mb": round(_rss_mb(), 1),
            "vram_mb": round(vram, 1),
            "queues": {"peer": self._peer_q.qsize()},
            "dropped": self.dropped,
            "cancelled": self.cancelled,
            "skipped": dict(self.skipped),
            "protocol": PROTOCOL_VERSION,
            "gen": self.gen,
            "mode": self.mode,
            "loaded": self.loaded,
            "tts_engine": self.tts_engine,
            "tts_state": self.tts_state,
            "tts": (self.tts_backend.stats()
                    if self.tts_backend is not None else None),
        }

    def _peer_skip(self, reason: str, detail: str = "") -> None:
        """Учесть фразу, которая была, но осталась без перевода."""
        reason = reason if reason in SKIP_REASONS else "empty"
        self.skipped[reason] = self.skipped.get(reason, 0) + 1
        log(f"[engine] фраза без перевода: {SKIP_REASONS[reason]}"
            f" ({detail or '—'}; всего {self.skipped[reason]})")
        emit({"event": "peer_skip", "reason": reason,
              "label": SKIP_REASONS[reason], "detail": detail,
              "counts": dict(self.skipped)})

    def _bump_gen(self, reason: str) -> None:
        """Новое поколение результатов: старые уже не нужны."""
        self.gen += 1
        log(f"[engine] поколение {self.gen} ({reason})")

    def mode_info(self) -> dict:
        avail = _asr_candidates()
        return {
            "mode": self.mode,
            "title": MODES.get(self.mode, MODES["balanced"])["title"],
            "asr_model": self.asr_model,
            "asr_compute": self.asr_compute,
            "beam_size": self.beam_size,
            "stream_chunk": self.stream_chunk,
            "verify_attempts": self.verify_attempts,
            "stream_short": self.stream_short,
            "mt_device": self.mt_device,
            "asr_alternatives": len(avail),
            "tts_alternatives": 1,
            "mt_note": "направление задаётся языком, не режимом",
        }

    def set_mode(self, code: str) -> dict:
        """Применить режим Fast / Balanced / Quality / Manual.

        Меняет только установленные модели и параметры декодирования:
        ничего не скачивает. Manual — ручной выбор, режим ничего не
        переопределяет.
        """
        code = (code or "").strip().lower()
        if code not in MODES:
            code = "balanced"
        self.mode = code
        if code != "manual":
            conf = MODES[code]
            self.asr_compute = conf["compute"]
            self.beam_size = int(conf["beam"])
            self.stream_chunk = int(conf["stream_chunk"])
            self.verify_attempts = int(conf["verify"])
            self.stream_short = bool(conf.get("stream_short", False))
            if conf["mt_device"] != self.mt_device:
                self.mt_device = conf["mt_device"]
                self._clear_mt_cache()
            target = self._pick_asr(code)
            # до загрузки движка ASR не трогаем: параметры применятся
            # при старте, лишние секунды не тратятся
            active = self.asr is not None or self.loaded
            if active and target and (target != self.asr_model
                           or self.asr_compute != getattr(self, "_asr_loaded_with",
                                                          self.asr_compute)):
                try:
                    self._switch_asr(target, self.asr_compute)
                except Exception as exc:  # noqa: BLE001
                    log(f"[engine] режим {code}: ASR не переключена "
                        f"({type(exc).__name__}: {exc})")
        self._bump_gen(f"режим {code}")
        info = self.mode_info()
        log(f"[engine] режим: {info['title']} — ASR {info['asr_model']} "
            f"({info['asr_compute']}, beam {info['beam_size']}), "
            f"TTS chunk {info['stream_chunk']}, проверок {info['verify_attempts']}, "
            f"стриминг коротких: {'да' if info['stream_short'] else 'нет'}")
        emit({"event": "mode", **info})
        return info

    def _switch_asr(self, name: str, compute: str | None = None) -> str:
        """Загрузить другую установленную ASR-модель."""
        name = (name or "").strip()
        compute = compute or self.asr_compute
        if not name or not _model_installed(name):
            raise RuntimeError(f"модель не установлена: {name}")
        if name == self.asr_model and compute == getattr(
                self, "_asr_loaded_with", self.asr_compute):
            return self.asr_model
        from faster_whisper import WhisperModel
        log(f"[engine] смена ASR: {self.asr_model} -> {name} ({compute})")
        t0 = time.time()
        new = WhisperModel(name, device="cuda", compute_type=compute)
        old = self.asr
        self.asr = new
        self.asr_model = name
        self.asr_compute = compute
        self._asr_loaded_with = compute
        try:
            del old
            import gc
            gc.collect()
            import torch
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
        except Exception:
            pass
        log(f"[engine] ASR переключена на {name} за "
            f"{int((time.time() - t0) * 1000)} мс")
        return self.asr_model

    def set_asr(self, name: str) -> str:
        """Выбрать модель распознавания (ручной выбор, Manual).

        Пока инференс не запущен, выбор только сохраняется: грузить веса
        ради настройки не нужно. Активной модель станет после `load`.
        """
        name = (name or "").strip()
        if not name or not _model_installed(name):
            raise RuntimeError(f"модель не установлена: {name}")
        self.asr_wanted = name
        if not self.loaded or self.asr is None:
            log(f"[engine] выбранная ASR (ещё не загружена): {name}")
            return name
        return self._switch_asr(name, self.asr_compute)

    # ---------- каталог и управление моделями ----------
    REQUIRED_FILES = {
        "asr": ("model.bin", "config.json"),
        # У XTTS — model.pth, у Qwen3-TTS — model.safetensors: проверяем
        # config + любой файл весов ниже, а не конкретное имя.
        "tts": ("config.json",),
        "mt": ("config.json",),
    }
    WEIGHT_SUFFIXES = (".pth", ".safetensors", ".bin", ".onnx", ".ct2")

    def _type_of(self, repo: str) -> str:
        if mreg is None:
            return "mt"
        item = mreg.model_by_id(repo)
        return (item or {}).get("type", "mt")

    def _resolve_repo(self, ident: str) -> str:
        """id каталога (движка) -> имя репозитория HF."""
        if mreg is None or not ident:
            return ident
        item = mreg.model_by_id(ident)
        return item["repo"] if item and item.get("repo") else ident

    def verify_repo(self, repo: str) -> dict:
        """Проверить целостность установленной модели.

        HuggingFace при загрузке сам сверяет sha256 LFS-файлов; здесь
        дополнительно проверяем наличие обязательных файлов и размер
        относительно ожидаемого (защита от оборванной загрузки).
        """
        repo = self._resolve_repo(repo)
        kind = self._type_of(repo)
        size = mreg.disk_size_mb(repo) if mreg else 0.0
        result = {"id": repo, "ok": False, "missing": [], "size_mb": size}
        if not mreg:
            result["missing"] = ["нет каталога моделей"]
            return result
        base = os.path.join(mreg.hf_hub_dir(),
                            "models--" + repo.replace("/", "--"))
        # Смотрим только snapshots: в blobs лежат недокачанные
        # `*.incomplete`, и раньше `startswith("pytorch_model.bin")`
        # засчитывал их как готовый файл. Именно поэтому оборванная
        # загрузка OPUS-MT выглядела установленной.
        names: set[str] = set()
        snap_bytes = 0
        seen: set = set()
        snaps = os.path.join(base, "snapshots")
        for rev in (os.listdir(snaps) if os.path.isdir(snaps) else []):
            folder = os.path.join(snaps, rev)
            for root, _dirs, files in os.walk(folder):
                for name in files:
                    path = os.path.join(root, name)
                    if name.endswith(".incomplete"):
                        continue
                    try:
                        if os.path.getsize(path) <= 0:
                            continue
                    except OSError:
                        continue
                    names.add(name)
                    snap_bytes += mreg._real_size(path, seen) if mreg else 0
        snap_mb = snap_bytes / (1024.0 * 1024.0)
        missing = [f for f in self.REQUIRED_FILES.get(kind, ())
                   if f not in names]
        if kind in ("tts", "mt") and not any(
                n.endswith(self.WEIGHT_SUFFIXES) for n in names):
            missing.append("файл весов (.bin/.safetensors)")
        if not mreg.installed(repo):
            # Причина + конкретные недостающие файлы: иначе UI показывал
            # только «неполные файлы», без имён.
            result["missing"] = ["модель не установлена"] + missing
            return result
        if missing:
            result["missing"] = missing
            return result
        expected = self._expected_mb(repo)
        item = (mreg.model_by_id(repo) or {}) if mreg else {}
        # Для найденных на HF моделей size_mb — объём ВСЕГО репозитория
        # (все ревизии), а не скачанного снапшота: строгое сравнение по
        # нему ложно объявляло полную загрузку неполной. У проверенных
        # моделей ожидаемый размер известен точно и сравнение остаётся.
        if expected and not item.get("discovered") and snap_mb < expected * 0.85:
            result["missing"] = [f"файлы неполные: скачано {snap_mb:.0f} "
                                 f"из ~{expected} МБ"]
            return result
        result["snapshot_mb"] = round(snap_mb, 1)
        result["ok"] = True
        return result

    def _expected_mb(self, repo: str) -> float:
        if mreg is None:
            return 0.0
        if repo in mreg.ASR_SIZES_MB:
            return float(mreg.ASR_SIZES_MB[repo])
        if repo in getattr(mreg, "TTS_REPO_SIZE_MB", {}):
            return float(mreg.TTS_REPO_SIZE_MB[repo])
        item = mreg.model_by_id(repo)
        return float((item or {}).get("size_mb", 0) or 0)

    def _model_state(self, repo: str) -> str:
        if repo in getattr(self, "_download_ids", set()):
            return "DOWNLOADING"
        if not mreg or not mreg.installed(repo):
            return "NOT INSTALLED"
        kind = self._type_of(repo)
        if kind == "asr":
            return ("READY" if (self.loaded and repo == self.asr_model
                               and self.asr is not None)
                    else "STOPPED")
        if kind == "tts":
            # READY только у реально загруженного движка, а не у всех
            # TTS-строк сразу: иначе выбор и работа выглядели одинаково.
            loaded_id = ""
            if self.tts is not None and self.tts_backend is not None \
                    and getattr(self.tts_backend, "loaded", False):
                loaded_id = self.tts_engine
            item = mreg.model_by_id(repo) if mreg else None
            return "READY" if (loaded_id and (item or {}).get("id") == loaded_id) \
                else "STOPPED"
        # модель уже загружена в память, если она есть в любой цепочке
        for key in list(self._mt_cache):
            chain = self._mt_cache.get(key) or []
            if any(repo in getattr(self, "_chain_repos", {}).get(key, [])
                   for _ in chain):
                return "READY"
        return "STOPPED"

    def catalog(self) -> list[dict]:
        """Каталог моделей с фактическим состоянием установки."""
        if mreg is None:
            return []
        out = []
        for item in mreg.catalog():
            repo = item["repo"]
            row = {k: item[k] for k in
                   ("id", "type", "name", "repo", "developer", "source",
                    "description", "languages", "license", "size_mb",
                    "ram_mb", "vram_mb", "devices") if k in item}
            row["direction"] = item.get("direction", "")
            row["installed"] = bool(mreg.installed(repo))
            row["disk_mb"] = mreg.disk_size_mb(repo) if row["installed"] else 0
            row["state"] = self._model_state(repo)
            # Точный путь и ревизия: «установлено» без пути не позволяет
            # проверить, что модель лежит в едином store, а не в копии.
            row["store"] = mreg.hf_hub_dir()
            row["path"] = (mreg.snapshot_dir(repo) or os.path.join(
                mreg.hf_hub_dir(), "models--" + repo.replace("/", "--")))
            row["revision"] = mreg.local_revision(repo)
            reason = ""
            if policy is not None and item.get("type") == "tts":
                reason = policy.blocked_reason(
                    item["id"], os.environ.get("AURALOOM_WORKSPACE"))
            row["license_blocked"] = bool(reason)
            row["blocked_reason"] = reason
            out.append(row)
        return out

    def _active_downloads(self) -> set:
        return getattr(self, "_download_ids", set())

    def cancel_download(self, request: str) -> None:
        self._cancel_requests.add(request or "")
        log(f"[engine] отмена загрузки {request!r}")

    def remove_model(self, repo: str) -> dict:
        """Удалить модель из кэша (если она не используется сейчас)."""
        ident = repo
        repo = self._resolve_repo(repo)
        if repo == self.asr_model and self.asr is not None:
            raise RuntimeError("модель распознавания используется — сначала "
                               "переключите или остановите движок")
        tts_spec = tts_backends.engine_spec(self.tts_engine)
        active_repos = [tts_spec["repo"]] + list(
            tts_spec.get("extra_repos") or [])
        if (self.tts_backend is not None and self.tts_backend.loaded
                and repo in active_repos):
            raise RuntimeError("TTS-движок сейчас загружен — переключите его "
                               "или остановите модели")
        extra: list[str] = []
        if mreg is not None:
            item = mreg.model_by_id(ident)
            extra = list((item or {}).get("extra_repos") or [])
        if not mreg or not mreg.installed(repo):
            return {"id": repo, "ok": True, "size_mb": 0}
        size = mreg.disk_size_mb(repo)
        base = os.path.join(mreg.hf_hub_dir(),
                            "models--" + repo.replace("/", "--"))
        # если модель в памяти — выгружаем её из кэша цепочек
        for key in list(self._mt_cache):
            self._mt_cache.pop(key, None)
        self.mt = None
        self.mt_tok = None
        self._download_ids = getattr(self, "_download_ids", set())
        self._download_ids.discard(repo)
        targets = [base] + [
            os.path.join(mreg.hf_hub_dir(),
                         "models--" + r.replace("/", "--")) for r in extra]
        for target in targets:
            # ignore_errors скрывал отказ Windows удалить занятый файл:
            # после «Удалить» модель оставалась на диске, а UI считал её
            # удалённой только по нашему ответу.
            for root, dirs, files in os.walk(target):
                for name in files:
                    try:
                        os.chmod(os.path.join(root, name), 0o666)
                    except OSError:
                        pass
                for name in dirs:
                    try:
                        os.chmod(os.path.join(root, name), 0o777)
                    except OSError:
                        pass
            shutil.rmtree(target, ignore_errors=True)
        if mreg.installed(repo):
            message = (f"не удалось удалить {repo}: файлы заняты или нужны "
                       f"права на {base}. Закройте Auraloom/движок и повторите")
            log(f"[engine] {message}")
            return {"id": repo, "ok": False, "size_mb": size,
                    "error": message}
        log(f"[engine] модель удалена: {repo} ({size} МБ)")
        return {"id": repo, "ok": True, "size_mb": size}

    def _progress_hook_call(self, payload: dict) -> None:
        """Отдать событие загрузки внешнему наблюдателю (языковой пакет).

        Карточка пакета раньше не знала ничего между START и READY и
        показывала только «идёт загрузка»: 2,3 ГБ выглядели зависанием.
        """
        hook = getattr(self, "_progress_hook", None)
        if hook is None:
            return
        try:
            hook(payload)
        except Exception:  # noqa: BLE001 — прогресс не должен ломать загрузку
            pass

    def download_repos(self, repos: list[str], request: str,
                       label: str = "", reinstall: bool = False) -> bool:
        """Скачать несколько моделей с прогрессом и отменой.

        Одна модели может входить в несколько пакетов — если она уже на
        диске, повторно не качается (используем существующий кэш).
        """
        request = request or ",".join(repos)
        # XTTS-веса нельзя даже начинать качать без отдельного принятия CPML.
        xtts_repo = ""
        if tts_backends is not None:
            xtts_repo = tts_backends.engine_spec("xtts")["repo"]
        if xtts_repo in repos and policy is not None and not policy.cpml_accepted(
                os.environ.get("AURALOOM_WORKSPACE")):
            message = policy.blocked_reason(
                "xtts", os.environ.get("AURALOOM_WORKSPACE"))
            log(f"[engine] загрузка XTTS заблокирована: {message}")
            emit({"event": "download", "request": request, "id": xtts_repo,
                  "state": "ERROR", "percent": 0, "label": label,
                  "message": message})
            return False
        # Начало и конец загрузки отдельным событием: GUI иначе видит только
        # модели по одной и не знает ни общего числа, ни что всё закончилось
        # (между моделями прогресс падал в ноль, а кнопка «Повторить» висела).
        def _repo_ready(repo: str) -> bool:
            if not (mreg and mreg.installed(repo)):
                return False
            try:
                return bool(self.verify_repo(repo).get("ok"))
            except Exception:  # noqa: BLE001
                return False

        pending = [r for r in repos if not _repo_ready(r)]
        emit({"event": "download_run", "request": request,
              "state": "START", "total": len(pending)})
        outcome = "READY"
        try:
            for repo in repos:
                if _repo_ready(repo):
                    self._progress_hook_call(
                        {"event": "download", "request": request, "id": repo,
                         "state": "READY", "percent": 100, "label": label})
                    emit({"event": "download", "request": request, "id": repo,
                          "state": "READY", "percent": 100, "label": label})
                    continue
                if request in self._cancel_requests:
                    self._cancel_requests.discard(request)
                    outcome = "CANCELLED"
                    emit({"event": "download", "request": request, "id": repo,
                          "state": "CANCELLED", "percent": 0,
                          "label": label})
                    return False
                if not self._download_one(repo, request, label,
                                          force=bool(reinstall)):
                    outcome = ("CANCELLED"
                               if request in self._download_cancelled
                               else "ERROR")
                    self._download_cancelled.discard(request)
                    return False
            return True
        finally:
            emit({"event": "download_run", "request": request,
                  "state": outcome, "total": len(pending)})

    def _download_one(self, repo: str, request: str, label: str,
                      force: bool = False) -> bool:
        """Скачать одну модель. Состояние DOWNLOADING снимается всегда.

        Раньше add/discard были не парными: после Cancel или ошибки repo
        оставался в `_download_ids` навсегда, и каталог показывал
        «Загрузка» вместо «Не установлена».
        """
        self._download_ids = getattr(self, "_download_ids", set())
        self._download_ids.add(repo)
        try:
            return self._download_one_locked(repo, request, label, force=force)
        finally:
            self._download_ids.discard(repo)

    def _download_one_locked(self, repo: str, request: str,
                             label: str, force: bool = False) -> bool:
        def send(payload):
            emit(payload)
            self._progress_hook_call(payload)

        script = _download_script()
        if not script or not os.path.isfile(script):
            searched = ", ".join(_download_script_candidates())
            message = ("загрузчик моделей download_model.py не найден в "
                       f"установленной версии; проверены: {searched}. "
                       "Переустановите Auraloom (файл должен лежать в tools/ "
                       "рядом с live_translate.py) или задайте "
                       "AURALOOM_DOWNLOAD_SCRIPT.")
            log(f"[engine] {repo}: {message}")
            send({"event": "download", "request": request, "id": repo,
                  "state": "ERROR", "percent": 0, "label": label,
                  "message": message})
            return False
        expected = self._expected_mb(repo)
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            hub = mreg.hf_hub_dir() if mreg else ""
        except Exception:  # noqa: BLE001
            hub = ""
        # Права проверяем до запуска загрузчика: иначе UI получал хвост
        # stderr чужого процесса вместо причины и пути.
        problem = mreg.cache_problem() if mreg else ""
        if problem:
            log(f"[engine] {repo}: {problem}")
            send({"event": "download", "request": request, "id": repo,
                  "state": "ERROR", "percent": 0, "label": label,
                  "expected_mb": expected, "message": problem})
            return False
        # Место проверяем до запуска загрузчика: иначе пользователь получает
        # оборванную загрузку и «неизвестную ошибку» вместо причины.
        if expected:
            try:
                free = shutil.disk_usage(hub or tempfile.gettempdir()).free
            except OSError:
                free = 0
            need = int(float(expected) * 1.15 * 1024 * 1024) + 256 * 1024 * 1024
            if free and free < need:
                message = (f"недостаточно места для {repo}: нужно ~"
                           f"{need / 2**30:.2f} ГиБ, свободно "
                           f"{free / 2**30:.2f} ГиБ в {hub or tempfile.gettempdir()}")
                log(f"[engine] {message}")
                send({"event": "download", "request": request, "id": repo,
                      "state": "ERROR", "percent": 0, "label": label,
                      "expected_mb": expected, "message": message})
                return False
        send({"event": "download", "request": request, "id": repo,
              "state": "CONNECTING", "percent": 0, "label": label,
              "expected_mb": expected})
        log(f"[engine] загрузка {repo} (~{expected} МБ) в {hub}")
        env = os.environ.copy()
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUTF8"] = "1"
        env["HF_HUB_DISABLE_PROGRESS_BARS"] = "1"
        if hub:
            # Дочерний процесс обязан видеть тот же кэш, что и движок.
            env["HF_HUB_CACHE"] = hub
        argv = [sys.executable, script, "--repo", repo]
        if hub:
            argv += ["--cache-dir", hub]
        if force:
            argv += ["--force"]
        # Вывод загрузчика идёт в файлы, а не в pipe. Pipe-вариант дважды
        # подводил: незакрытый stderr блокировал ребёнка на 64 КБ полос
        # tqdm, а при запуске движка с pipe-овым stdin/stdout прогресс
        # вообще не доходил до родителя. Файл читается с текущей позиции,
        # поэтому ни GUI, ни IPC не блокируются.
        stamp = f"{os.getpid()}_{abs(hash((repo, request))) % 10 ** 8}"
        out_path = os.path.join(tempfile.gettempdir(),
                                f"auraloom_dl_{stamp}.jsonl")
        err_path = os.path.join(tempfile.gettempdir(),
                                f"auraloom_dl_{stamp}.err")
        out_pos = 0
        total_mb = float(expected or 0)
        last_emit = 0.0
        try:
            with open(out_path, "w", encoding="utf-8") as out_fh,                     open(err_path, "w", encoding="utf-8") as err_fh:
                proc = subprocess.Popen(argv, stdout=out_fh, stderr=err_fh,
                                        stdin=subprocess.DEVNULL,
                                        creationflags=flags, env=env)
                last_data = time.time()
                while proc.poll() is None:
                    if request in self._cancel_requests:
                        self._cancel_requests.discard(request)
                        self._download_cancelled.add(request)
                        _terminate_proc(proc)
                        log(f"[engine] загрузка {repo} отменена")
                        send({"event": "download", "request": request,
                              "id": repo, "state": "CANCELLED",
                              "percent": 0, "label": label})
                        return False
                    out_pos, events = _read_new_lines(out_path, out_pos)
                    if events:
                        # Данные идут: продлеваем окно ожидания. При
                        # оборванном соединении ребёнок может зависнуть
                        # без вывода — его нужно остановить, а не ждать вечно.
                        last_data = time.time()
                    elif time.time() - last_data > DOWNLOAD_STALL_SEC:
                        _terminate_proc(proc)
                        message = (f"нет данных загрузки {int(DOWNLOAD_STALL_SEC)} "
                                   f"с — соединение прервано; повторите, "
                                   f"скачанное продолжит скачиваться")
                        log(f"[engine] {repo}: {message}")
                        send({"event": "download", "request": request,
                              "id": repo, "state": "ERROR", "percent": 0,
                              "label": label, "message": message})
                        return False
                    for event in events:
                        kind = event.get("event")
                        if kind == "total":
                            total = float(event.get("total_bytes") or 0)
                            if total:
                                total_mb = round(total / (1024.0 * 1024.0), 1)
                        elif kind == "progress":
                            total_mb = float(event.get("total_mb")
                                             or total_mb or 0)
                            send({"event": "download", "request": request,
                                  "id": repo, "state": "DOWNLOADING",
                                  "percent": int(event.get("percent") or 0),
                                  "mb": float(event.get("mb") or 0),
                                  "expected_mb": total_mb, "label": label,
                                  "speed_mbps": float(event.get("speed_mbps") or 0),
                                  "eta_sec": int(event.get("eta_sec") or 0)})
                            last_emit = time.time()
                    if time.time() - last_emit >= 1.0:
                        cur = mreg.disk_size_mb(repo) if mreg else 0.0
                        pct = (int(min(99, cur * 100.0 / total_mb))
                               if total_mb else 0)
                        send({"event": "download", "request": request,
                              "id": repo, "state": "DOWNLOADING",
                              "percent": pct, "mb": round(cur, 1),
                              "expected_mb": total_mb, "label": label})
                        last_emit = time.time()
                    time.sleep(0.2)
            returncode = proc.returncode
            _out_pos, events = _read_new_lines(out_path, out_pos)
            # Последние строки могли появиться между опросом и выходом:
            # показываем финальный измеренный объём, прежде чем «установка».
            last = None
            for event in events:
                if event.get("event") == "progress":
                    total_mb = float(event.get("total_mb") or total_mb or 0)
                    last = event
            if last is not None:
                send({"event": "download", "request": request, "id": repo,
                      "state": "DOWNLOADING",
                      "percent": int(last.get("percent") or 0),
                      "mb": float(last.get("mb") or 0),
                      "expected_mb": total_mb, "label": label})
            if returncode != 0:
                msg = _tail_text(err_path) or "неизвестная ошибка"
                log(f"[engine] {repo} не скачалась: {msg}")
                send({"event": "download", "request": request, "id": repo,
                      "state": "ERROR", "percent": 0, "label": label,
                      "message": msg[:300]})
                return False
        except Exception as exc:  # noqa: BLE001
            send({"event": "download", "request": request, "id": repo,
                  "state": "ERROR", "label": label,
                  "message": f"{type(exc).__name__}: {exc}"})
            return False
        finally:
            for path in (out_path, err_path):
                try:
                    os.remove(path)
                except OSError:
                    pass
        send({"event": "download", "request": request, "id": repo,
              "state": "INSTALLING", "percent": 100,
              "expected_mb": total_mb, "label": label})
        send({"event": "download", "request": request, "id": repo,
              "state": "VERIFYING", "percent": 100,
              "expected_mb": total_mb, "label": label})
        check = self.verify_repo(repo)
        if check.get("ok"):
            send({"event": "download", "request": request, "id": repo,
                  "state": "REGISTERING", "percent": 100,
                  "expected_mb": total_mb, "label": label})
        if not check["ok"]:
            send({"event": "download", "request": request, "id": repo,
                  "state": "ERROR", "label": label,
                  "message": "; ".join(check["missing"])[:300]})
            return False
        log(f"[engine] {repo} установлена ({check['size_mb']} МБ)")
        send({"event": "download", "request": request, "id": repo,
              "state": "READY", "percent": 100, "label": label,
              "disk_mb": check["size_mb"]})
        return True

    def select_model(self, kind: str, model_id: str) -> dict:
        """Выбрать модель: asr / tts / mt (направление перевода)."""
        if kind == "asr":
            name = self.set_asr(model_id)
            self._bump_gen(f"выбор ASR {name}")
            return {"kind": "asr", "value": name}
        if kind == "tts":
            # Принимаем и id движка, и repo модели (страница «Модели»).
            engine_id = model_id
            if model_id and model_id not in tts_backends.ENGINE_IDS:
                for eid in tts_backends.engine_ids():
                    if tts_backends.engine_spec(eid)["repo"] == model_id:
                        engine_id = eid
                        break
            if engine_id not in tts_backends.ENGINE_IDS:
                raise RuntimeError(f"неизвестная модель синтеза: {model_id}")
            self.switch_tts(engine_id)
            return {"kind": "tts", "value": engine_id}
        if kind == "mt":
            if mreg is None:
                raise RuntimeError("нет каталога моделей")
            item = mreg.model_by_id(model_id)
            if not item or item["type"] != "mt":
                raise RuntimeError(f"неизвестная модель перевода: {model_id}")
            src, dst = item["direction"].split("->")
            if src != "ru":
                raise RuntimeError("выбор языка перевода — это ru->X; "
                                   f"{src}->{dst} используется для входящей речи")
            code = self.set_lang(dst)
            self._bump_gen(f"выбор направления {src}->{dst}")
            return {"kind": "mt", "value": item["id"], "lang": code}
        raise RuntimeError(f"неизвестный тип модели: {kind}")

    # ---------- языковые пакеты ----------
    def packs(self) -> list[dict]:
        """Языковые пакеты: что есть, чего не хватает, сколько качать."""
        if mreg is None:
            return []
        out = []
        for pack in mreg.all_packs(self.src_lang):
            models = []
            missing = []
            missing_mb = 0
            for repo in pack["models"]:
                inst = bool(mreg.installed(repo))
                models.append({"id": repo, "installed": inst,
                               "size_mb": mreg.MT_REPO_SIZE_MB})
                if not inst:
                    missing.append(repo)
                    missing_mb += mreg.MT_REPO_SIZE_MB
            asr_ok = bool(mreg.installed(mreg.ASR_MODELS[0]["repo"]))
            tts_ok = bool(mreg.installed(mreg.TTS_MODELS[0]["repo"]))
            ready = (not missing and asr_ok and tts_ok
                     and pack["asr_supported"] and pack["tts_supported"])
            no_route = (pack["to_user"]["kind"] == "none"
                        or pack["from_user"]["kind"] == "none")
            if not pack["asr_supported"] or not pack["tts_supported"] \
                    or no_route:
                status = "UNSUPPORTED"
            elif ready:
                status = "READY"
            elif missing:
                status = "PARTIAL" if (asr_ok and tts_ok) else "NOT INSTALLED"
            else:
                status = "PARTIAL"
            out.append({**pack, "models": models, "missing": missing,
                        "missing_mb": missing_mb, "asr_installed": asr_ok,
                        "tts_installed": tts_ok, "status": status})
        return out

    def pack_install(self, code: str, request: str = "") -> bool:
        pack = next((p for p in self.packs() if p["code"] == code), None)
        if pack is None:
            raise RuntimeError(f"нет языкового пакета: {code}")
        if not pack["asr_supported"] or not pack["tts_supported"]:
            raise RuntimeError(f"язык {code} не поддержан ASR/TTS")
        missing = [m["id"] for m in pack["models"] if not m["installed"]]
        if not missing:
            emit({"event": "pack", "code": code, "state": "READY",
                  "percent": 100})
            return True
        emit({"event": "pack", "code": code, "state": "DOWNLOADING",
              "percent": 0, "models": missing,
              "size_mb": pack["missing_mb"]})
        total_mb = float(pack["missing_mb"] or 0)
        done: dict[str, float] = {}
        cancelled = {"yes": False}

        def on_progress(ev: dict) -> None:
            """Свести прогресс отдельных моделей в один прогресс пакета."""
            if ev.get("state") == "CANCELLED":
                cancelled["yes"] = True
                return
            if ev.get("state") not in ("DOWNLOADING", "INSTALLING",
                                        "READY"):
                return
            rid = str(ev.get("id") or "")
            if not rid:
                return
            mb = float(ev.get("mb") or 0)
            if ev.get("state") == "READY":
                mb = max(mb, float(ev.get("disk_mb") or 0)
                         or float(ev.get("expected_mb") or 0))
            elif not mb:
                mb = float(ev.get("expected_mb") or 0)
            if mb:
                done[rid] = mb
            cur = sum(done.values())
            pct = int(min(99, cur * 100.0 / total_mb)) if total_mb else 0
            emit({"event": "pack", "code": code, "state": "DOWNLOADING",
                  "percent": pct, "mb": round(cur, 1),
                  "expected_mb": total_mb, "model": rid,
                  "model_name": rid.split("/")[-1]})

        self._progress_hook = on_progress
        try:
            ok = self.download_repos(missing, request or f"pack:{code}",
                                     label=f"пакет {code}")
        finally:
            self._progress_hook = None
        # Отмена — не ошибка: иначе карточка после «Отменить» показывала бы
        # «ошибка» и предлагала бы повтор вместо отменённого состояния.
        if ok:
            state = "READY"
        elif cancelled["yes"]:
            state = "CANCELLED"
        else:
            state = "ERROR"
        emit({"event": "pack", "code": code, "state": state,
              "percent": 100 if ok else 0})
        return ok

    def pack_remove(self, code: str) -> dict:
        pack = next((p for p in self.packs() if p["code"] == code), None)
        if pack is None:
            raise RuntimeError(f"нет языкового пакета: {code}")
        # общие модели других пакетов не трогаем
        others: set[str] = set()
        for other in self.packs():
            if other["code"] != code:
                others.update(m["id"] for m in other["models"])
        removed = []
        freed = 0.0
        for m in pack["models"]:
            if not m["installed"] or m["id"] in others:
                continue
            res = self.remove_model(m["id"])
            removed.append(m["id"])
            freed += float(res.get("size_mb", 0) or 0)
        emit({"event": "pack", "code": code, "state": "REMOVED",
              "percent": 0, "removed": removed, "freed_mb": round(freed, 1)})
        return {"removed": removed, "freed_mb": round(freed, 1)}

    def download_package(self, src: str, dst: str = "ru") -> bool:
        """Скачать всё, что нужно для перевода src->dst (автозагрузка)."""
        if mreg is None:
            return False
        repos = mreg.route(src, dst) or []
        if not repos:
            return False
        pair = f"{src}->{dst}"
        emit({"event": "package", "pair": pair, "state": "downloading",
              "models": repos})
        log(f"[engine] загрузка пакета {pair}: {repos}")
        ok = self.download_repos(repos, f"auto:{pair}", label=pair)
        self._downloaded.add(pair)
        emit({"event": "package", "pair": pair,
              "state": "installed" if ok else "error"})
        return ok

    def route_available(self, src: str, dst: str = "ru") -> bool:
        """Есть ли чем перевести чужую речь src -> dst (модели на диске)."""
        if src in ("", "auto") or src == dst:
            return True
        if mreg is None:
            if dst != "ru":
                return False
            chain = _reverse_mt_names(src)
            return bool(chain) and all(_model_installed(_chain_name(i))
                                       for i in chain)
        repos = mreg.route(src, dst)
        if not repos:
            return False
        return all(mreg.installed(r) for r in repos)

    def reverse_available(self, src: str) -> bool:
        """Совместимость: есть ли чем перевести чужую речь на русский."""
        return self.route_available(src, "ru")

    # ---------- языки ----------
    def set_lang(self, code: str) -> str:
        """Переключить язык перевода. Возвращает код (или прежний при сбое).

        Модель перевода для нового языка грузится при первом переключении
        (несколько секунд) — дальше она в кэше.
        """
        code = (code or "").lower().strip()
        if code == self.lang:
            return self.lang
        info = _lang_info(code)
        # Список допустимых языков — из voice_lang (es/en/ow/it/mg).
        # Раньше он был жёстко зашит из 4 языков, и мегрельский отбрасывался
        # молча: перевод шёл на ПРЕДЫДУЩИЙ язык.
        allowed = ("es", "en", "ow", "it")
        if voice_lang is not None:
            try:
                allowed = tuple(voice_lang.LANG_ORDER)
            except Exception:
                pass
        if code not in allowed:
            log(f"[engine] неизвестный язык: {code!r}")
            return self.lang
        # Освобождаем память ДО загрузки: мегрельская цепочка (opus-mt-en-mul
        # ~800 МБ) часто не влезает рядом с уже загруженной итальянской.
        # Без этого процесс падал по OOM без сообщения («тихий краш»).
        # Ключ кэша — 'chain:<язык>', а не просто код: раньше условие
        # сравнивало код с ключами и всегда было истинным, поэтому кэш
        # сбрасывался при каждом переключении (2-18 с к первой фразе).
        # Теперь чистим только когда модели реально не помещаются.
        chain_key = f"chain:{code}"
        loaded_chains = [k for k in self._mt_cache if k.startswith("chain:")]
        if chain_key not in self._mt_cache and len(loaded_chains) >= MT_CACHE_CHAINS:
            log(f"[engine] смена языка {self.lang} -> {code}: "
                f"освобождаю кэш MT (RSS={_rss_mb():.0f} МБ)")
            self._clear_mt_cache(keep=code)
            try:
                import gc
                gc.collect()
                import torch
                if torch.cuda.is_available():
                    torch.cuda.empty_cache()
            except Exception:
                pass
        try:
            self._mt_for(code)
        except Exception as exc:  # noqa: BLE001
            log(f"[engine] не удалось загрузить перевод для {code}: "
                f"{type(exc).__name__}: {exc}")
            return self.lang
        self.lang = code
        self._bump_gen(f"язык перевода {code}")
        log(f"[engine] язык перевода: {code} ({info['title']}), "
            f"XTTS: {info['xtts']}, RSS={_rss_mb():.0f} МБ")
        return self.lang

    def unload_models(self) -> None:
        """Выгрузить все модели из памяти, не завершая процесс.

        Нужно, чтобы после «Остановить модель» RAM реально освобождалась.
        Раньше процесс просто убивался, и Windows держала 5+ ГБ.
        """
        import gc
        log(f"[engine] выгрузка моделей (RSS={_rss_mb():.0f} МБ)")
        # Очереди — чтобы не держать ссылки на аудио
        try:
            self._clear_mt_cache()
        except Exception as exc:  # noqa: BLE001
            log(f"[engine] очистка MT: {exc}")
        try:
            if self.tts_backend is not None:
                self.tts_backend.unload()
        except Exception as exc:  # noqa: BLE001
            log(f"[engine] выгрузка TTS: {exc}")
        self.tts_backend = None
        if getattr(self, "tts_state", "") != "STOPPED":
            self._emit_tts_state("STOPPED")
        for name in ("asr", "tts", "mt", "mt_tok"):
            try:
                setattr(self, name, None)
            except Exception:
                pass
        for name in ("gpt_latent", "spk_emb"):
            try:
                setattr(self, name, None)
            except Exception:
                pass
        try:
            self._peer_q = queue.Queue(maxsize=8)
        except Exception:
            pass
        try:
            self.last_spoken.clear()
        except Exception:
            pass
        for _ in range(3):
            gc.collect()
        try:
            import torch
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
                torch.cuda.ipc_collect()
        except Exception:
            pass
        self.loaded = False
        self._chain_repos.clear()
        log(f"[engine] модели выгружены (RSS={_rss_mb():.0f} МБ)")

    def _clear_mt_cache(self, keep: str = "") -> None:
        """Освободить загруженные модели перевода (кроме ключей для `keep`).

        Ссылки `self.mt_tok`/`self.mt` всегда указывают на первую цепочку
        кэша: если она осталась под `keep`, обнулять их нельзя, иначе
        очистка оставляла устаревшие ссылки на выгруженную модель.
        """
        with self._mt_lock:
            for k in list(self._mt_cache):
                if keep and (k == f"chain:{keep}" or k == f"rev:{keep}"):
                    continue
                old = self._mt_cache.pop(k, None)
                self._chain_repos.pop(k, None)
                log(f"[engine] модель перевода {k} выгружена из памяти")
                del old
            self._sync_mt_aliases()

    def _sync_mt_aliases(self) -> None:
        """Согласовать `self.mt_tok`/`self.mt` с содержимым кэша.

        Вызывается только под `self._mt_lock`. Если кэш пуст, ссылки
        обнуляются; иначе указывают на первую оставшуюся цепочку — так
        они никогда не остаются от выгруженной модели.
        """
        for chain in self._mt_cache.values():
            if _chain_ok(chain):
                self.mt_tok, self.mt = chain[0][0], chain[0][1]
                return
        self.mt_tok = None
        self.mt = None

    def _queue_len(self) -> list:
        """Размер внутренних очередей (для метрик)."""
        return [self._peer_q.qsize()]

    def _mt_for(self, code: str) -> list[tuple]:
        """Модели перевода ru -> язык (грузятся при первом обращении).

        Возвращает список пар (токенизатор, модель) — это цепочка: для
        итальянского это ru->es->it (прямой модели ru->it не существует).
        """
        return self._load_chain(f"chain:{code}", _mt_names(code))

    def _mt_between(self, src: str, dst: str = "ru") -> list[tuple]:
        """Модели перевода src -> dst (для входящей речи).

        Маршрут берётся из реестра: прямая пара, а если её нет — через
        английский. dst — язык входящего перевода, не обязательно русский.
        """
        if mreg is None:
            names = _reverse_mt_names(src)
        else:
            names = mreg.route(src, dst) or []
        if not names:
            return []
        return self._load_chain(f"rev:{src}:{dst}", names)

    # Совместимость со старыми вызовами: раньше входящий всегда шёл на ru.
    def _mt_reverse(self, src: str, dst: str = "ru") -> list[tuple]:
        return self._mt_between(src, dst)

    def _checked_chain(self, key: str, loader) -> list[tuple]:
        """Цепочка перевода или одна повторная загрузка, если она битая.

        В RC3 перевод падал с «'bool' object is not callable» — такая
        ошибка возможна, только если в паре (токенизатор, модель) лежит
        не объект модели. Вместо молчаливого пустого ответа — явная
        причина в логе и перезагрузка из кэша.
        """
        self._diag_ensure()
        attempts = self._diag_chain_attempts.setdefault(key, [])

        def note(step: str, problem: str, status: str) -> None:
            attempts.append({"step": step, "problem": problem,
                             "status": status,
                             "ts": round(time.time(), 3)})
            del attempts[:-8]

        self._diag("MT_VALIDATION", "RUNNING")
        chain = loader()
        problem = _chain_problem(chain)
        if not problem:
            note("initial", "", "SUCCESS")
            self._diag("MT_VALIDATION", "SUCCESS", attempt=1,
                       chain=self._diag_chain_snapshot(key))
            return chain
        log(f"[engine] цепочка перевода {key} повреждена ({problem}) — "
            "перезагружаю")
        note("initial", problem, "FAILED")
        self._diag("MT_VALIDATION", "FAILED", attempt=1,
                   reason_code="chain_damaged", chain_problem=problem,
                   chain=self._diag_chain_snapshot(key))
        self._drop_chain(key)
        self._diag("MT_VALIDATION", "RUNNING", attempt=2,
                   reason_code="reload")
        chain = loader()
        problem = _chain_problem(chain)
        if not problem:
            note("reload", "", "SUCCESS")
            self._diag("MT_VALIDATION", "SUCCESS", attempt=2,
                       reason_code="reload",
                       chain=self._diag_chain_snapshot(key))
            return chain
        # Второй шанс: возможно, испорчен не только этот ключ, а весь
        # кэш MT (например, после неудачной смены языка или выгрузки).
        log(f"[engine] цепочка {key} после перезагрузки всё ещё непригодна "
            f"({problem}) — очищаю кэш MT и загружаю заново")
        note("reload", problem, "FAILED")
        self._diag("MT_VALIDATION", "FAILED", attempt=2,
                   reason_code="chain_damaged", chain_problem=problem,
                   chain=self._diag_chain_snapshot(key))
        self._clear_mt_cache()
        self._diag("MT_VALIDATION", "RUNNING", attempt=3,
                   reason_code="cache_reset")
        chain = loader()
        problem = _chain_problem(chain)
        if problem:
            note("cache_reset", problem, "FAILED")
            self._diag("MT_VALIDATION", "FAILED", attempt=3,
                       reason_code="chain_damaged", chain_problem=problem,
                       chain=self._diag_chain_snapshot(key))
            raise ChainAlignmentError(
                f"цепочка перевода {key} не загрузилась: {problem}")
        note("cache_reset", "", "SUCCESS")
        self._diag("MT_VALIDATION", "SUCCESS", attempt=3,
                   reason_code="cache_reset",
                   chain=self._diag_chain_snapshot(key))
        return chain

    def _drop_chain(self, key: str) -> None:
        """Убрать испорченную цепочку и ссылки на неё."""
        with self._mt_lock:
            old = self._mt_cache.pop(key, None)
            self._chain_repos.pop(key, None)
            dropped = [spec for spec in (old or [])
                       if isinstance(spec, (tuple, list)) and len(spec) > 1]
            if any(spec[0] is self.mt_tok or spec[1] is self.mt
                   for spec in dropped):
                self._sync_mt_aliases()
            del old, dropped

    def _load_chain(self, key: str, names: list) -> list[tuple]:
        """Загрузить (и закэшировать) цепочку моделей перевода.

        Элемент names — строка (имя модели) либо кортеж (имя, target-токен).
        Target-токен нужен для мультиязычных моделей (opus-mt-en-mul):
        >>kat<< = грузинский, >>spa<< = испанский и т.д.
        """
        with self._mt_lock:
            cached = self._mt_cache.get(key)
            if cached is not None:
                return cached
        import torch
        from transformers import AutoTokenizer, AutoModelForSeq2SeqLM

        t0 = time.time()
        chain: list[tuple] = []
        plain_names: list[str] = []
        for item in names:
            if isinstance(item, (list, tuple)):
                name = item[0]
                target = item[1] if len(item) > 1 else None
            else:
                name = item
                target = None
            plain_names.append(name)
            tok = None
            # Полный снапшот до обращения к transformers: неполный каталог
            # (только model.safetensors) даёт «Unrecognized model …» и
            # общее «токенизатор не загрузился». Используем именно полный
            # снапшот и для модели, и для токенизатора.
            model_source = name
            if mreg is not None and not os.path.isdir(name):
                sd = mreg.snapshot_dir(name)
                if sd is None:
                    problem = mreg.snapshot_problem(name)
                    self._diag("MT_LOAD", "FAILED",
                               reason_code="snapshot_incomplete",
                               load_op="model", cache_entry="absent",
                               error_class="ChainAlignmentError",
                               error=f"модель {name} не готова: {problem}")
                    raise ChainAlignmentError(
                        f"модель {name} не готова к загрузке: {problem}. "
                        "Перекачайте модель на странице «Модели»")
                model_source = sd
            # float16 и на CPU: вдвое меньше RAM (критично для цепочек
            # вроде ru->en->ka, где две модели ~600 МБ в float32).
            # Порядок попыток: fp16 с низкой памятью, fp32 с низкой
            # памятью, обычная загрузка. Третья нужна там, где
            # low_cpu_mem_usage оставляет веса на meta-устройстве
            # (transformers 4.57 + torch 2.11 без accelerate): тогда
            # .to() падает с «Cannot copy out of meta tensor».
            attempts = (
                dict(dtype=torch.float16, low_cpu_mem_usage=True),
                dict(dtype=torch.float32, low_cpu_mem_usage=True),
                dict(dtype=torch.float32),
            )
            last_exc: Exception | None = None
            for kwargs in attempts:
                try:
                    model = AutoModelForSeq2SeqLM.from_pretrained(
                        model_source, **kwargs).to(self.mt_device).eval()
                    break
                except Exception as exc:  # noqa: BLE001
                    last_exc = exc
            else:
                self._diag("MT_LOAD", "FAILED", reason_code="model_load",
                           load_op="model", cache_entry="absent",
                           error_class=(type(last_exc).__name__
                                        if last_exc else "RuntimeError"),
                           error=str(last_exc or ""))
                raise (last_exc if last_exc
                       else RuntimeError("модель не загружена"))
            if model is None or isinstance(model, bool):
                self._diag("MT_LOAD", "FAILED", reason_code="model_invalid",
                           load_op="model", cache_entry="absent",
                           model_type=_object_kind(model),
                           model_is_bool=isinstance(model, bool),
                           tokenizer_is_bool=False)
                raise ChainAlignmentError(
                    f"модель {name}: {_chain_reason([(tok, model)])}")
            # Снапшот уже проверен выше; повторная проверка не нужна.
            if False and mreg is not None and not os.path.isdir(name):
                if mreg.snapshot_dir(name) is None:
                    problem = mreg.snapshot_problem(name)
                    self._diag("MT_LOAD", "FAILED",
                               reason_code="snapshot_incomplete",
                               load_op="tokenizer", cache_entry="absent",
                               error_class="ChainAlignmentError",
                               error=f"модель {name} не готова: {problem}")
                    raise ChainAlignmentError(
                        f"модель {name} не готова к загрузке: {problem}. "
                        "Перекачайте модель на странице «Модели»")
            # SentencePiece не умеет открывать файлы по не-ASCII пути
            # (профиль Windows с кириллицей). Переводим путь в ASCII:
            # 8.3-имя, иначе безопасный staging-каталог.
            try:
                if mreg is not None:
                    src = mreg.snapshot_dir(name)
                    if src and not mreg.is_ascii_path(src):
                        sp = mreg.short_path(src)
                        if sp:
                            self._diag("MT_LOAD", "RUNNING",
                                       reason_code="spm_path_short_path_used",
                                       load_op="tokenizer",
                                       cache_entry="absent",
                                       source_path=src, resolved_path=sp)
                        else:
                            self._diag("MT_LOAD", "RUNNING",
                                       reason_code="spm_path_short_path_unavailable",
                                       load_op="tokenizer",
                                       cache_entry="absent",
                                       source_path=src)
                tok_path = (mreg.spm_loadable_path(name)
                            if mreg is not None else name)
            except Exception as exc:  # noqa: BLE001
                self._diag("MT_LOAD", "FAILED",
                           reason_code="spm_path_short_path_unavailable",
                           load_op="tokenizer", cache_entry="absent",
                           error_class=type(exc).__name__, error=str(exc))
                tok_path = name
            try:
                tok = AutoTokenizer.from_pretrained(tok_path)
            except Exception as exc:  # noqa: BLE001
                rc = "spm_load_failed"
                msg = str(exc)
                if "No such file" in msg or "not found" in msg.lower():
                    rc = "spm_file_not_found"
                self._diag("MT_LOAD", "FAILED", reason_code=rc,
                           load_op="tokenizer", cache_entry="absent",
                           error_class=type(exc).__name__, error=msg,
                           tokenizer_path=tok_path)
                raise ChainAlignmentError(
                    f"токенизатор {name} не загрузился: "
                    f"{type(exc).__name__}") from exc
            if tok is None or isinstance(tok, bool):
                self._diag("MT_LOAD", "FAILED", reason_code="tokenizer_invalid",
                           load_op="tokenizer", cache_entry="absent",
                           tokenizer_type=_object_kind(tok),
                           tokenizer_is_bool=isinstance(tok, bool),
                           model_is_bool=False)
                raise ChainAlignmentError(
                    f"токенизатор {name}: {_chain_reason([(tok, None)])}")
            if target:
                chain.append((tok, model, target))
            else:
                chain.append((tok, model))
        # Проверка ДО публикации: в кэш попадает только полностью собранная
        # и пригодная цепочка. Раньше сначала шла запись в кэш, потом
        # проверка — и MT_LOAD успевал объявить SUCCESS для цепочки, с
        # которой перевод упадёт навсегда.
        problem = _chain_problem(chain)
        if problem:
            self._diag("MT_LOAD", "FAILED", reason_code="chain_invalid",
                       load_op="chain", cache_entry="absent",
                       chain_reason=_chain_reason(chain),
                       chain_length=len(chain),
                       error_class="ChainAlignmentError")
            raise ChainAlignmentError(
                f"цепочка {key} не собрана: {problem}")
        self._publish_chain(key, chain, plain_names)
        load_ms = int((time.time() - t0) * 1000)
        log(f"[engine] модель перевода {' -> '.join(plain_names)} загружена за "
            f"{load_ms} мс, "
            f"RSS={_rss_mb():.0f} МБ, кэш={list(self._mt_cache)}")
        self._diag("MT_LOAD", "SUCCESS", duration_ms=load_ms,
                   models=list(plain_names),
                   cache_keys=list(self._mt_cache),
                   chain_length=len(chain),
                   cache_entry="present",
                   chain=self._diag_chain_snapshot(key))
        return chain

    def _publish_chain(self, key: str, chain: list[tuple],
                       plain_names: list[str]) -> None:
        """Атомарно положить готовую цепочку в кэш.

        Вытеснение старых цепочек идёт только вместе с публикацией новой:
        неудачная загрузка не выбрасывает из памяти рабочие модели, а
        читатель не видит полупустой кэш.
        """
        import gc
        with self._mt_lock:
            direct = [k for k in self._mt_cache if k.startswith("chain:")]
            if len(direct) >= MT_CACHE_CHAINS and key not in self._mt_cache:
                keep = {key}
                if "chain:es" in self._mt_cache and key != "chain:es":
                    keep.add("chain:es")
                for k in list(self._mt_cache):
                    if k not in keep:
                        old = self._mt_cache.pop(k, None)
                        self._chain_repos.pop(k, None)
                        log(f"[engine] модель перевода {k} выгружена из памяти")
                        del old
                gc.collect()
                try:
                    import torch
                    if torch.cuda.is_available():
                        torch.cuda.empty_cache()
                except Exception:
                    pass
            self._mt_cache[key] = chain
            self._chain_repos[key] = list(plain_names)
            self._sync_mt_aliases()


    def _start_tts(self, reference: str) -> None:
        """Поднять TTS, не роняя движок, если модели нет или она не встала.

        ASR и перевод к озвучке не привязаны: пользователь может работать
        без TTS (читать перевод), а модель доустановить позже. Поэтому
        отсутствие весов — это состояние MODEL_MISSING, а не исключение
        из `load()`.
        """
        if tts_backends is None:
            self._emit_tts_state("ERROR", "модуль tts_backends недоступен")
            return
        spec = tts_backends.engine_spec(self.tts_engine)
        if not (reference and os.path.isfile(reference)):
            message = "озвучка включится после записи голоса (вкладка «Голос»)"
            log(f"[engine] {message}")
            self._emit_tts_state("MODEL_MISSING", message)
            return
        if not tts_backends.model_installed(self.tts_engine):
            message = (f"модель {spec['title']} не установлена — "
                       "распознавание и перевод работают, озвучка выключена "
                       "до установки (страница «Модели»)")
            log(f"[engine] {message}")
            self._emit_tts_state("MODEL_MISSING", message)
            return
        try:
            self._load_tts(reference)
        except Exception as exc:  # noqa: BLE001
            message = f"{type(exc).__name__}: {exc}"
            log(f"[engine] TTS не загружен, движок работает без озвучки: "
                f"{message}")
            self.tts_backend = None
            self.tts = None
            self._emit_tts_state("ERROR", message)

    def _load_tts(self, reference: str) -> None:
        """Загрузить выбранный TTS-движок через общий слой."""
        self._load_tts_backend(self.tts_engine, reference)
        self._apply_tts_mode(self.tts_stream_mode)

    def _apply_tts_mode(self, mode: str | None) -> str:
        """Применить режим генерации, только если backend его реализует.

        Возвращает фактический режим. Неизвестный/неподдержанный режим не
        подменяется имитацией: остаётся прежний, причина пишется в tts_error.
        """
        if mode is None:
            return self.tts_stream_mode
        backend = self.tts_backend
        available = (tuple(backend.stream_modes())
                     if backend is not None
                     and hasattr(backend, "stream_modes") else ("full",))
        wanted = str(mode).strip().lower()
        if wanted not in available:
            message = (f"режим {wanted!r} не реализован для "
                       f"{self.tts_engine}: доступно {', '.join(available)}")
            log(f"[engine] {message}")
            self.tts_error = message
            return self.tts_stream_mode
        try:
            if backend is not None and hasattr(backend, "set_stream_mode"):
                backend.set_stream_mode(wanted)
        except Exception as exc:  # noqa: BLE001 - keep the working mode
            message = f"режим {wanted!r} не включён: {type(exc).__name__}: {exc}"
            log(f"[engine] {message}")
            self.tts_error = message
            return self.tts_stream_mode
        self.tts_stream_mode = wanted
        log(f"[engine] TTS режим: {wanted} (реализовано: {', '.join(available)})")
        return wanted

    def _emit_tts_state(self, state: str, error: str = "") -> None:
        self.tts_state = state
        self.tts_error = error
        spec = tts_backends.engine_spec(self.tts_engine) \
            if tts_backends is not None else {"title": self.tts_engine}
        backend = self.tts_backend
        modes = (list(backend.stream_modes())
                 if backend is not None and hasattr(backend, "stream_modes")
                 else ["full"])
        emit({"event": "tts_state", "engine": self.tts_engine,
              "title": spec["title"], "state": state, "error": error,
              "mode": getattr(self, "tts_stream_mode", "full"),
              "modes": modes})

    def _load_tts_backend(self, engine_id: str, reference: str,
                          seq: int | None = None) -> None:
        """Загрузить ровно один TTS-движок, выгрузив предыдущий.

        Модели никогда не живут в памяти одновременно: смена движка идёт
        под замком синтеза и после `unload` предыдущего.
        """
        if tts_backends is None:
            raise RuntimeError("модуль tts_backends недоступен")
        if policy is not None and not policy.engine_allowed(
                engine_id, os.environ.get("AURALOOM_WORKSPACE")):
            raise PermissionError(policy.blocked_reason(
                engine_id, os.environ.get("AURALOOM_WORKSPACE")))
        spec = tts_backends.engine_spec(engine_id)
        reference = (reference or self.reference or "").strip()
        if not reference or not os.path.isfile(reference):
            raise RuntimeError("нет образца голоса для TTS")
        if self.tts_backend is not None:
            try:
                self.tts_backend.unload()
            except Exception as exc:  # noqa: BLE001
                log(f"[engine] выгрузка TTS: {type(exc).__name__}: {exc}")
        self.tts_backend = None
        self.tts = None
        self.gpt_latent = None
        self.spk_emb = None
        self.tts_engine = engine_id
        self._emit_tts_state("LOADING")
        t0 = time.time()
        backend = tts_backends.create(engine_id)
        device = "cuda"
        try:
            import torch
            if not torch.cuda.is_available():
                device = "cpu"
        except Exception:
            device = "cpu"
        log(f"[engine] TTS: загружаю {spec['title']} ({spec['repo']}, {device})")
        self._diag("TTS_LOAD", "RUNNING", engine=engine_id,
                   device=device)
        load_t0 = time.time()
        try:
            backend.load(reference, device)
        except Exception as exc:  # noqa: BLE001
            fields = (diag.error_fields(exc) if diag is not None else {})
            fields.update(reason_code="tts_load_error", engine=engine_id,
                          duration_ms=int((time.time() - load_t0) * 1000))
            self._diag("TTS_LOAD", "FAILED", **fields)
            raise
        self._diag("TTS_LOAD", "SUCCESS", engine=engine_id,
                   duration_ms=int((time.time() - load_t0) * 1000),
                   load_ms=getattr(backend, "load_ms", 0))
        if self._tts_attempt_stale(engine_id, seq):
            self._diag("TTS_WARMUP", "SKIPPED", engine=engine_id,
                       reason_code="stale_attempt")
            # Пока грузились, пользователь выбрал другой движок: этот
            # результат устарел и не должен объявлять себя READY.
            log(f"[engine] TTS {spec['title']} загружен, но переключение "
                "уже сменилось — результат устарел")
            self._discard_tts_attempt(backend)
            return
        self.tts_backend = backend
        # Совместимость со старым кодом/тестами: модель и эмбеддинги.
        self.tts = backend.model
        self.gpt_latent = getattr(backend, "gpt_latent", None)
        self.spk_emb = getattr(backend, "spk_emb", None)
        self.reference = reference
        self._reference_sig = backend.reference_sig
        log(f"[engine] {spec['title']} загружен за {backend.load_ms} мс "
            f"(reference {backend.reference_seconds:.1f} с), "
            f"RSS={_rss_mb():.0f} МБ")
        self._emit_tts_state("WARMING")
        warmed = self._warmup_tts(backend)
        # Прогрев длится секунды, и всё это время пользователь может
        # выбрать другой движок. Проверять поколение только до прогрева
        # недостаточно: устаревший backend успевал объявить READY.
        if self._tts_attempt_stale(engine_id, seq, backend):
            log(f"[engine] TTS {spec['title']} прогрет, но переключение "
                "уже сменилось — READY не выдаётся")
            self._discard_tts_attempt(backend)
            return
        if not warmed:
            # READY без успешного тестового синтеза — ложь: пользователь
            # видел «готово», а первая фраза оставалась без звука.
            message = (getattr(backend, "warmup_error", "")
                       or "тестовый синтез не удался")
            log(f"[engine] TTS {spec['title']} не готов: {message}")
            self._discard_tts_attempt(backend)
            self._emit_tts_state("ERROR", message)
            raise RuntimeError(message)
        self._emit_tts_state("READY")
        emit({"event": "tts_ready", "engine": engine_id,
              "title": spec["title"], "load_ms": backend.load_ms,
              "warmup_ms": backend.warmup_ms,
              "reference_seconds": round(backend.reference_seconds, 2),
              "stats": backend.stats(), "total_ms": int((time.time() - t0) * 1000)})

    def _tts_attempt_stale(self, engine_id: str, seq: int | None,
                           backend=None) -> bool:
        """Устарела ли попытка загрузки TTS относительно текущего выбора.

        Проверяются три вещи: поколение переключения, выбранный движок и
        (если backend уже установлен) принадлежность ему. Одного `if` по
        `_tts_seq` мало: при старте движка (`_load_tts` без seq) и при
        гонке двух переключений выбор мог смениться без роста seq.
        """
        if engine_id != self.tts_engine:
            return True
        if seq is not None and seq != self._tts_seq:
            return True
        current = self.tts_backend
        return backend is not None and current is not None and current is not backend

    def _discard_tts_attempt(self, backend) -> None:
        """Выгрузить устаревший backend, не задев состояние новой попытки."""
        try:
            backend.unload()
        except Exception as exc:  # noqa: BLE001
            log(f"[engine] выгрузка устаревшего TTS: "
                f"{type(exc).__name__}: {exc}")
        if self.tts_backend is backend:
            self.tts_backend = None
            self.tts = None
            self.gpt_latent = None
            self.spk_emb = None

    def switch_tts(self, engine_id: str, mode: str | None = None) -> bool:
        """Переключить TTS в один шаг: проверить, выгрузить, загрузить.

        ``mode``: full | prefix. Prefix принимается только если backend
        действительно его реализует; иначе режим не подменяется имитацией.
        """
        engine_id = (engine_id or getattr(
            policy, "DEFAULT_ENGINE", "zonos3-mini")).strip()
        if tts_backends is None or engine_id not in tts_backends.ENGINE_IDS:
            self._emit_tts_state("ERROR", f"неизвестный TTS-движок: {engine_id}")
            return False
        if policy is not None and not policy.engine_allowed(
                engine_id, os.environ.get("AURALOOM_WORKSPACE")):
            message = policy.blocked_reason(
                engine_id, os.environ.get("AURALOOM_WORKSPACE"))
            self._emit_tts_state("ERROR", message)
            return False
        spec = tts_backends.engine_spec(engine_id)
        if not tts_backends.model_installed(engine_id):
            message = (f"модель {spec['title']} не установлена — установите её "
                       "на странице «Модели»")
            log(f"[engine] {message}")
            # Старый голос не должен оставаться в эфире под именем нового:
            # выбранный движок без весов = озвучка выключена (MODEL_MISSING).
            with self.lock:
                if self.tts_backend is not None:
                    try:
                        self.tts_backend.unload()
                    except Exception as exc:  # noqa: BLE001
                        log(f"[engine] выгрузка TTS: {type(exc).__name__}: {exc}")
                self.tts_backend = None
                self.tts = None
                self.gpt_latent = None
                self.spk_emb = None
            self._bump_gen(f"нет модели {spec['title']}")
            self.tts_engine = engine_id
            self._emit_tts_state("MODEL_MISSING", message)
            return False
        if (engine_id == self.tts_engine and self.tts_backend is not None
                and self.tts_backend.loaded):
            self._apply_tts_mode(mode)
            self._emit_tts_state("READY")
            return True
        if not self.loaded:
            # Управление моделями без инференса: выбор сохраняется, веса
            # загрузятся вместе с движком. Иначе «Выбрать» на странице
            # «Модели» требовало уже запущенного движка.
            self.tts_engine = engine_id
            self._emit_tts_state("STOPPED")
            log(f"[engine] выбранный TTS (ещё не загружен): {engine_id}")
            return True
        # Первый запуск: голос ещё не записан. Это не ошибка сборки —
        # озвучка просто ждёт reference, а ASR/MT уже работают.
        if not (self.reference and os.path.isfile(self.reference)):
            self._emit_tts_state(
                "MODEL_MISSING",
                "озвучка включится после записи голоса (вкладка «Голос»)")
            return False
        # Один переключатель за раз: два быстрых клика иначе грузили две
        # модели одновременно. Ждём завершения предыдущего, не плодим потоки.
        if not self._tts_switch_lock.acquire(timeout=180):
            self._emit_tts_state(
                "ERROR", "предыдущее переключение TTS не завершилось")
            return False
        try:
            # Пока ждали замок, другой поток мог уже загрузить цель.
            if (engine_id == self.tts_engine and self.tts_backend is not None
                    and self.tts_backend.loaded):
                self._apply_tts_mode(mode)
                self._emit_tts_state("READY")
                return True
            previous = (self.tts_engine
                        if self.tts_backend is not None
                        and self.tts_backend.loaded else "")
            # Старые чанки/очереди входящей озвучки относятся к прежнему голосу.
            self._bump_gen(f"смена TTS на {spec['title']}")
            # Метка попытки: два быстрых переключения не должны оставить
            # READY от той модели, которую уже сменили.
            self._tts_seq += 1
            seq = self._tts_seq
            try:
                with self.lock:
                    self._load_tts_backend(engine_id, self.reference, seq=seq)
                if seq == self._tts_seq:
                    self._apply_tts_mode(mode)
                return seq == self._tts_seq
            except Exception as exc:  # noqa: BLE001
                message = f"{type(exc).__name__}: {exc}"
                log(f"[engine] не удалось переключить TTS: {message}")
                restored = self._restore_tts_after_failure(previous)
                emit({"event": "tts_switch_failed", "engine": engine_id,
                      "restored": previous if restored else "",
                      "error": message})
                if not restored:
                    self.tts_backend = None
                    self.tts = None
                    self._emit_tts_state("ERROR", message)
                return False
        finally:
            self._tts_switch_lock.release()

    def _restore_tts_after_failure(self, previous: str) -> bool:
        """Вернуть предыдущий рабочий провайдер после неудачной смены.

        Выбор пользователя не перезаписывается: восстанавливается РАБОТАЮЩИЙ
        движок, а tts_engine остаётся целью выбора.
        """
        if not previous or tts_backends is None:
            return False
        if previous not in tts_backends.ENGINE_IDS:
            return False
        try:
            self._tts_seq += 1
            with self.lock:
                self._load_tts_backend(previous, self.reference)
            log(f"[engine] предыдущий TTS восстановлен: {previous}")
            return True
        except Exception as exc:  # noqa: BLE001
            log(f"[engine] не удалось восстановить {previous}: "
                f"{type(exc).__name__}: {exc}")
            return False

    # ---------- профили производительности ----------
    # Соответствие профиля режиму движка: Light экономит, Quality проверяет,
    # Custom = ручной выбор. Это реальные MODES движка, а не ярлыки.
    _PROFILE_MODE = {"light": "fast", "balanced": "balanced",
                     "quality": "quality", "custom": "manual"}

    def hardware_profiles(self) -> dict:
        """Каталог профилей, реальные характеристики машины и активный профиль."""
        selected = str(getattr(self, "hardware_profile", "") or "")
        active = str(getattr(self, "hardware_profile_active", "") or "")
        base = {"selected": selected, "active": active}
        try:
            from auraloom_stream.profiles import (HardwareProfileCatalog,
                                                  probe_machine)
            import torch
            machine = probe_machine(torch_module=torch)
            catalog = HardwareProfileCatalog()
            resolved = catalog.resolve(selected or "auto", machine)
            return {**base,
                    "profiles": catalog.snapshot(),
                    "machine": machine.to_dict(),
                    "available": catalog.available_on(machine),
                    "resolved": resolved.to_dict()}
        except Exception as exc:  # noqa: BLE001 - честно: профилей нет
            return {**base, "profiles": [], "machine": {}, "available": [],
                    "resolved": {},
                    "error": f"{type(exc).__name__}: {exc}"}

    def apply_hardware_profile(self, profile_id: str) -> dict:
        """Применить профиль к реальным настройкам и подтвердить фактом.

        Профиль не рисуется «активным» заранее: ASR, режим и TTS включаются
        по шагам, и только полный успех записывает его как применённый.
        """
        profile_id = (profile_id or "auto").strip().lower()
        self.hardware_profile = profile_id
        info = self.hardware_profiles()
        steps: list[dict] = []
        ok = not info.get("error")
        if info.get("error"):
            steps.append({"name": "catalog", "status": "FAIL",
                          "detail": info["error"]})
        resolved = info.get("resolved") or {}
        effective = str(resolved.get("profile_id") or profile_id)

        # 1. TTS: провайдер и режим (тяжёлая смена - под своим замком).
        tts_provider = str(resolved.get("tts_provider") or "")
        tts_mode = str(resolved.get("tts_mode") or "")
        if ok and tts_provider:
            engine_id = {"tts.zonos3-mini": "zonos3-mini"}.get(tts_provider, "")
            if not engine_id:
                ok = False
                steps.append({"name": "tts", "status": "FAIL",
                              "detail": f"неизвестный провайдер {tts_provider}"})
            else:
                try:
                    self.switch_tts(engine_id, tts_mode or None)
                    steps.append({"name": "tts", "status": "PASS",
                                  "detail": f"{engine_id} {tts_mode}".strip()})
                except Exception as exc:  # noqa: BLE001
                    ok = False
                    steps.append({"name": "tts", "status": "FAIL",
                                  "detail": f"{type(exc).__name__}: {exc}"})

        # 2. Режим движка (fast/balanced/quality/manual).
        mode_code = self._PROFILE_MODE.get(effective, "balanced")
        if ok:
            try:
                with self.engine_lock:
                    self.set_mode(mode_code)
                steps.append({"name": "mode", "status": "PASS",
                              "detail": mode_code})
            except Exception as exc:  # noqa: BLE001
                ok = False
                steps.append({"name": "mode", "status": "FAIL",
                              "detail": f"{type(exc).__name__}: {exc}"})

        # 3. ASR: только реально установленная модель, иначе шаг честно падает.
        asr_provider = str(resolved.get("asr_provider") or "")
        if ok and asr_provider:
            key = asr_provider.split(".")[-1]
            wanted = ("small" if "small" in key
                      else ("turbo" if "turbo" in key else "large"))
            target = next((name for name in _asr_candidates()
                           if wanted in name.lower()), "")
            if not target:
                ok = False
                steps.append({"name": "asr", "status": "FAIL",
                              "detail": f"модель для {asr_provider} не установлена "
                                        "(страница «Модели»)"})
            else:
                try:
                    with self.engine_lock:
                        self.set_asr(target)
                        self._bump_gen(f"профиль {profile_id}: ASR {target}")
                    steps.append({"name": "asr", "status": "PASS",
                                  "detail": target})
                except Exception as exc:  # noqa: BLE001
                    ok = False
                    steps.append({"name": "asr", "status": "FAIL",
                                  "detail": f"{type(exc).__name__}: {exc}"})

        if ok:
            self.hardware_profile_active = profile_id
            log(f"[engine] профиль производительности применён: {profile_id} "
                f"(-> {effective})")
        else:
            log(f"[engine] профиль {profile_id} не применён полностью: "
                + "; ".join(f"{s['name']}={s['status']}" for s in steps))
        result = self.hardware_profiles()
        result.update({"ok": ok, "steps": steps, "requested": profile_id})
        emit({"event": "hardware_profile", **result})
        return result

    def _warmup_tts(self, backend=None) -> bool:
        """Прогреть движок и вернуть, получился ли тестовый синтез.

        Замер (build/quality_sweep.py): первый синтез после загрузки
        выдавал неразборчивую фразу (WER 0.86), последующие — 0.14–0.2,
        и первый чанк ждал 5 с вместо ~1 с. Прогрев платит за это время
        на загрузке, а не в живом разговоре.

        False означает, что движок не синтезирует: READY в этом случае
        запрещён, иначе статус «готово» врёт.
        """
        backend = backend if backend is not None else self.tts_backend
        if backend is None:
            return False
        t0 = time.time()
        self._diag("TTS_WARMUP", "RUNNING",
                   engine=getattr(backend, "id", self.tts_engine))
        try:
            ok = backend.warmup(self.lang or "es")
            if not isinstance(ok, bool):
                # None/строка/что угодно ещё — не доказательство синтеза.
                raise TypeError(
                    f"warmup() вернул {type(ok).__name__}, ожидался bool")
        except Exception as exc:  # noqa: BLE001
            reason = f"{type(exc).__name__}: {exc}"
            backend.warmup_error = reason
            log(f"[engine] прогрев TTS не удался: {reason}")
            self._diag("TTS_WARMUP", "FAILED", reason_code="warmup_error",
                       error=reason,
                       duration_ms=int((time.time() - t0) * 1000))
            return False
        if not ok:
            reason = getattr(backend, "warmup_error", "") or (
                "движок не выдал ни одного фрагмента")
            log(f"[engine] прогрев TTS не удался: {reason}")
            backend.warmup_error = reason
            self._diag("TTS_WARMUP", "FAILED", reason_code="no_audio",
                       error=reason,
                       duration_ms=int((time.time() - t0) * 1000))
            return False
        self._diag("TTS_WARMUP", "SUCCESS",
                   duration_ms=int((time.time() - t0) * 1000),
                   warmup_ms=getattr(backend, "warmup_ms", 0))
        try:
            title = backend.title
        except Exception:  # noqa: BLE001
            title = self.tts_engine
        log(f"[engine] {title} прогрет за "
            f"{(time.time() - t0) * 1000:.0f} мс")
        return True

    def set_reference(self, reference: str) -> bool:
        """Сменить тембр голоса без перезагрузки ASR/MT/XTTS."""
        reference = (reference or "").strip()
        if not reference or not os.path.exists(reference):
            log(f"[engine] reference не найден: {reference}")
            return False
        if self.tts_backend is None:
            self.reference = reference
            self._reference_sig = _ref_sig(reference)
            return True
        sig = _ref_sig(reference)
        if sig == getattr(self, "_reference_sig", ("", 0, 0)) and sig[0]:
            self.reference = reference
            return True
        t0 = time.time()
        try:
            with self.lock:
                ok = self.tts_backend.set_reference(reference)
            if not ok:
                return False
            # Алиасы для старого кода и проверки синтеза.
            self.tts = self.tts_backend.model
            self.gpt_latent = getattr(self.tts_backend, "gpt_latent", None)
            self.spk_emb = getattr(self.tts_backend, "spk_emb", None)
            self.reference = reference
            self._reference_sig = self.tts_backend.reference_sig
            log(f"[engine] голос пересобран за {(time.time() - t0) * 1000:.0f} мс: "
                f"{reference}")
            return True
        except Exception as exc:  # noqa: BLE001
            log(f"[engine] не удалось переключить голос: "
                f"{type(exc).__name__}: {exc}")
            return False

    # ---------- перевод текста ----------
    def _ensure_state(self) -> None:
        """Доставить поля кэша/глоссария, если объект создан без __init__.

        Нужно тестам и любым внешним сборкам Engine.__new__(...).
        """
        if not hasattr(self, "_text_cache"):
            self._text_cache = OrderedDict()
        if not hasattr(self, "_text_cache_lock"):
            self._text_cache_lock = threading.Lock()
        if not hasattr(self, "_text_cache_max"):
            self._text_cache_max = 512
        if not hasattr(self, "_last_partial"):
            self._last_partial = False
        if not hasattr(self, "_last_partial_detail"):
            self._last_partial_detail = self._empty_partial_detail()
        if not hasattr(self, "_last_chain_failures"):
            self._last_chain_failures = []
        if not hasattr(self, "cache_hits"):
            self.cache_hits = 0
        if not hasattr(self, "cache_misses"):
            self.cache_misses = 0
        if not hasattr(self, "glossary"):
            self.glossary = None

    def _glossary(self):
        """Глоссарий: один раз читаем файл, дальше держим в памяти."""
        self._ensure_state()
        if self.glossary is None:
            if glos is None:
                self.glossary = False
            else:
                try:
                    glos.ensure_file()
                    self.glossary = glos.Glossary.load()
                    log(f"[engine] глоссарий: терминов {len(self.glossary.entries)}")
                except Exception as exc:  # noqa: BLE001
                    log(f"[engine] глоссарий не загружен: {exc}")
                    self.glossary = False
        return self.glossary or None

    @staticmethod
    def _empty_partial_detail() -> dict:
        return {"partial": False, "translated": 0, "total": 0,
                "failed_indices": [], "reason": ""}

    def _cache_get(self, key: tuple) -> tuple[str, dict] | None:
        """Запись кэша целиком: текст и его метаданные (partial и пр.).

        Раньше перевод и признак частичности жили в двух LRU, и при
        вытеснении они рассинхронизировались: текст оставался, а флаг
        терялся. Теперь это одна запись.
        """
        self._ensure_state()
        with self._text_cache_lock:
            entry = self._text_cache.get(key)
            if entry is None:
                self.cache_misses += 1
                return None
            self._text_cache.move_to_end(key)
            self.cache_hits += 1
            return entry

    def _cache_put(self, key: tuple, value: str,
                   meta: dict | None = None) -> None:
        if not value:
            return
        self._ensure_state()
        with self._text_cache_lock:
            self._text_cache[key] = (value, dict(meta or {}))
            self._text_cache.move_to_end(key)
            while len(self._text_cache) > self._text_cache_max:
                self._text_cache.popitem(last=False)

    def _generate_batch(self, tok, model, texts: list[str], beam: int,
                        target: str | None) -> list[str]:
        """Один вызов generate() для небольшого батча строк.

        Возвращает ровно столько строк, сколько получила; несходство —
        ChainAlignmentError, а не молчаливое обрезание через zip().
        """
        try:
            import torch
            infer = torch.inference_mode()
        except Exception:  # noqa: BLE001
            # Без torch живёт только тестовый фейковый backend; реальный
            # перевод без него невозможен и падает выше, при загрузке модели.
            import contextlib
            infer = contextlib.nullcontext()
        batch = tok(texts, return_tensors="pt", padding=True).to(
            getattr(model, "device", MT_DEVICE))
        gen_kwargs = {}
        if target:
            try:
                tid = tok.convert_tokens_to_ids(target)
                if tid is not None and tid != tok.unk_token_id:
                    gen_kwargs["forced_bos_token_id"] = tid
            except Exception:
                pass
        with infer:
            # Лимит длины — от самого длинного фрагмента батча: одно
            # значение на все строки, иначе хвост длинного режется.
            words = max((len(t.split()) for t in texts), default=1)
            max_tokens = max(128, min(512, 4 * words + 32))
            out = model.generate(**batch, max_new_tokens=max_tokens,
                                 num_beams=max(1, int(beam)),
                                 **gen_kwargs)
        decoded = [t.strip() for t in tok.batch_decode(
            out, skip_special_tokens=True)]
        if len(decoded) != len(texts):
            raise ChainAlignmentError(
                f"batch_decode вернул {len(decoded)} строк на "
                f"{len(texts)} входов")
        if target:
            # Мультиязычная модель оставляет префикс цели — убираем
            prefix = target.strip(">")
            cleaned = []
            for t in decoded:
                if t.startswith(prefix):
                    t = t.split(None, 1)[1] if " " in t else ""
                cleaned.append(t)
            decoded = cleaned
        return decoded

    def _run_chain(self, text: str | list[str], chain: list[tuple],
                   beam: int = 1, dst: str = "",
                   use_glossary: bool = True):
        """Прогнать текст по цепочке моделей перевода.

        Принимает одну реплику или список её фрагментов. Список режется
        на батчи по MAX_BATCH_SIZE, а не склеивается: длина реплики не
        ограничена, порядок и число сегментов сохраняются на каждом шаге.

        Сбой одного батча не сдвигает остальные: его строки помечаются
        пустыми, индексы и причина — в self._last_chain_failures. Для
        одиночной строки (обратный перевод) ошибка поднимается, как раньше.

        Элемент цепочки — пара (токенизатор, модель) либо
        (токенизатор, модель, target_токен). Target-токен нужен для
        мультиязычных моделей (opus-mt-en-mul): >>kat<< = грузинский.
        """
        single = isinstance(text, str)
        items = [text] if single else [str(t) for t in text]
        failures: list[tuple[int, str]] = []
        self._last_chain_failures = failures
        self._last_chain_retried = 0
        if not items:
            return "" if single else []
        # Имена и термины прячем за метками, чтобы модель их не переводила
        used: list[list[dict]] = []
        g = self._glossary() if use_glossary else None
        if g is not None:
            prepared = []
            for item in items:
                part, marks = g.protect(item)
                prepared.append(part)
                used.append(marks)
            items = prepared
        for step_i, spec in enumerate(chain):
            tok, model = spec[0], spec[1]
            target = spec[2] if len(spec) > 2 else None
            out_items = [""] * len(items)
            for start in range(0, len(items), MAX_BATCH_SIZE):
                window = items[start:start + MAX_BATCH_SIZE]
                live = [(start + off, t) for off, t in enumerate(window)
                        if t.strip()]
                if not live:
                    continue
                texts = [t for _, t in live]
                try:
                    decoded = self._generate_batch(tok, model, texts,
                                                   beam, target)
                except Exception as exc:  # noqa: BLE001
                    reason = f"{type(exc).__name__}: {exc}"
                    if single:
                        raise ChainAlignmentError(
                            f"перевод, шаг {step_i}: {reason}") from exc
                    log(f"[engine] перевод, шаг {step_i}, строки "
                        f"{live[0][0]}–{live[-1][0]}: {reason}")
                    if not getattr(self, "_chain_trace_logged", False):
                        # Один раз за процесс: точные кадры для отчёта
                        # тестера без разрастания лога.
                        self._chain_trace_logged = True
                        import traceback
                        log("[engine] трассировка сбоя перевода:\n"
                            + traceback.format_exc())
                    for idx, row_text in live:
                        # Батч упал целиком, но это не значит, что каждая
                        # строка не переводится: повторяем по одной, чтобы
                        # не терять смысловую часть длинной реплики.
                        try:
                            one = self._generate_batch(
                                tok, model, [row_text], beam, target)
                        except Exception:  # noqa: BLE001
                            failures.append((idx, reason))
                            continue
                        if one and str(one[0]).strip():
                            out_items[idx] = one[0]
                            self._last_chain_retried += 1
                        else:
                            failures.append((idx, reason))
                    continue
                for (idx, _), translated in zip(live, decoded):
                    out_items[idx] = translated
            items = out_items
        if used:
            if len(items) != len(used):
                raise ChainAlignmentError(
                    f"после цепочки {len(items)} строк на {len(used)} "
                    f"исходных")
            items = [g.restore(t, marks, dst)
                     for t, marks in zip(items, used)]
        return items[0] if single else items

    def _reset_partial(self, reason: str = "") -> None:
        """Забыть пометку прошлой реплики: она не относится к новой."""
        self._last_partial = bool(reason)
        self._last_partial_detail = {
            "partial": bool(reason), "translated": 0, "total": 0,
            "failed_indices": [], "reason": reason}

    def process_outgoing(self, pcm: bytes, sr: int, floor: float = 0.0,
                         seq: int = 0, op_id: str | None = None,
                         capture: dict | None = None) -> None:
        """Одна исходящая фраза целиком: аудио → ASR → MT → TTS.

        Все этапы пишутся в диагностику с одним op_id, чтобы в отчёте
        было видно, где именно фраза остановилась и почему. Ошибка фразы
        не роняет IPC-цикл и не объявляет весь движок неисправным.
        """
        self._diag_begin("outgoing", op_id, seq=seq)
        try:
            self._process_outgoing_inner(pcm, sr, floor, seq, capture)
        except Exception as exc:  # noqa: BLE001
            if (isinstance(exc, (TtsCancelled,
                                 synth_scheduler.SynthesisCancelled))):
                # Отмена - не ошибка движка: не шлём operation_error.
                log("[engine] исходящий синтез отменён")
                emit({"event": "done", "seq": seq, "cancelled": True})
                return
            fields = (diag.error_fields(exc) if diag is not None else {})
            log(f"[engine] операция не удалась: {type(exc).__name__}: {exc}")
            self._diag("IPC", "FAILED", reason_code="operation_failed",
                       **fields)
            emit({"event": "operation_error",
                  "op_id": self._diag_current_op(),
                  "message": str(fields.get("error") or exc),
                  "error_class": str(fields.get("error_class") or ""),
                  "traceback": str(fields.get("traceback") or ""),
                  "seq": seq})
            # Снять занятость и вернуть UI в рабочее состояние.
            emit({"event": "done", "seq": seq, "failed": True})
        finally:
            self._diag_finish()

    def _diag_current_op(self) -> str:
        try:
            return str((getattr(self._diag_local, "ctx", {}) or {}).get(
                "op_id") or "")
        except Exception:
            return ""

    # ---------- отмена синтеза (M3) ----------
    def _cancel_token(self):
        """Токен отмены текущего задания в этом потоке (ставит планировщик)."""
        local = getattr(self, "_cancel_local", None)
        return getattr(local, "token", None) if local is not None else None

    def _cancel_requested(self) -> bool:
        token = self._cancel_token()
        return token is not None and token.is_set()

    def note_incoming_cancel(self, seq: int) -> None:
        """Сигнал отмены входящей озвучки по seq (из IPC-цикла)."""
        seq = int(seq)
        with self._incoming_jobs_lock:
            self._incoming_cancel.add(seq)
            # Реестр отмен ограничен: старые seq уже не могут прийти.
            for old in [s for s in self._incoming_cancel if s < seq - 64]:
                self._incoming_cancel.discard(old)

    def cancel_incoming(self, seqs=None, all_pending: bool = False) -> list[int]:
        """Отменить входящую озвучку по точным seq (NA-03).

        Возвращает список реально отменённых seq. Отменяет текущую
        синтезируемую фразу (если её seq попал в запрос) и удаляет
        ожидающие фразы из `_incoming_jobs`, чтобы воркер не тратил на них
        время. Отмена адресуется ТОЛЬКО по seq: устаревший id не может
        задеть новое задание с другим seq.
        """
        targets = {int(s) for s in (seqs or ())}
        cancelled: list[int] = []
        with self._incoming_jobs_lock:
            if all_pending:
                targets.update(int(job[1]) for job in self._incoming_jobs)
                if self._incoming_active_seq is not None:
                    targets.add(int(self._incoming_active_seq))
            if not targets:
                return []
            self._incoming_cancel.update(targets)
            keep: list[tuple] = []
            for job in self._incoming_jobs:
                job_seq = int(job[1])
                if job_seq in targets:
                    cancelled.append(job_seq)
                    self._incoming_ops.pop(job_seq, None)
                else:
                    keep.append(job)
            self._incoming_jobs[:] = keep
        for job_seq in cancelled:
            emit({"event": "incoming_done", "seq": job_seq, "ms": 0,
                  "cancelled": True})
        return cancelled

    def _incoming_cancelled(self, seq: int) -> bool:
        with self._incoming_jobs_lock:
            return int(seq) in self._incoming_cancel

    def _process_outgoing_inner(self, pcm: bytes, sr: int, floor: float,
                                seq: int, capture: dict | None = None) -> None:
        sid = f"{int(time.time() * 1000) % 1000000:06d}"
        duration_ms = int(len(pcm) / 2.0 / max(1, sr) * 1000)
        extra = dict(capture or {})
        extra.pop("op_id", None)
        self._diag("AUDIO_CAPTURE", "SUCCESS", sr=sr, bytes=len(pcm),
                   duration_ms=duration_ms,
                   device=str(getattr(self, "in_device", "") or ""),
                   **extra)
        self._out_t0 = time.time()
        self._out_first_sent = False
        self._diag("ASR", "RUNNING")
        t0 = time.time()
        try:
            ru = self.transcribe(pcm, sr, floor)
        except Exception as exc:  # noqa: BLE001
            fields = (diag.error_fields(exc) if diag is not None else {})
            fields.update(reason_code="asr_error",
                          duration_ms=int((time.time() - t0) * 1000))
            self._diag("ASR", "FAILED", **fields)
            raise
        t_asr = int((time.time() - t0) * 1000)
        if not (ru or "").strip():
            self._diag("ASR", "FAILED", reason_code="empty_asr",
                       duration_ms=t_asr, chars=0)
            self._diag("MT_INFERENCE", "NOT_REACHED",
                       reason_code="empty_asr")
            self._diag("TTS_SYNTHESIS", "NOT_REACHED",
                       reason_code="empty_asr")
            log(f"[pipeline] #{sid} ASR пуст — перевод и TTS не запускаются")
            emit({"event": "text", "ru": "", "es": "", "tone": "neutral",
                  "partial": False, "translated": 0, "total": 0,
                  "asr_ms": t_asr, "tr_ms": 0, "session": sid,
                  "error": "ASR не распознал речь"})
            emit({"event": "done", "seq": seq, "ms": 0})
            return
        self._diag("ASR", "SUCCESS", duration_ms=t_asr, chars=len(ru))
        t0 = time.time()
        es = self.translate_text(ru)
        t_tr = int((time.time() - t0) * 1000)
        detail = getattr(self, "_last_partial_detail", {}) or {}
        tr_error = ""
        if not (es or "").strip():
            tr_error = str(detail.get("reason") or "пустой перевод")
        log(f"[pipeline] #{sid} device={getattr(self, 'in_device', '?')}"
            f" sr={sr} dur={len(pcm) / 2.0 / max(1, sr):.1f}s"
            f" asr_ms={t_asr} ru={ru!r} lang={self.src_lang}->"
            f"{self.lang} mt_ms={t_tr} es={es!r} route=outgoing"
            f" tts={self.tts_engine} error={tr_error!r}")
        try:
            sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
            import voice_tone
            tone = voice_tone.detect_tone_pair(ru, es)
        except Exception:
            tone = "neutral"
        emit({"event": "text", "ru": ru, "es": es, "tone": tone,
              "partial": bool(getattr(self, "_last_partial", False)),
              "translated": int(detail.get("translated", 0)),
              "total": int(detail.get("total", 0)),
              "asr_ms": t_asr, "tr_ms": t_tr, "session": sid,
              "error": tr_error})
        if not (es or "").strip():
            # Русский текст НИКОГДА не уходит в озвучку вместо перевода.
            self._diag("TTS_SYNTHESIS", "NOT_REACHED",
                       reason_code="no_translation")
            log(f"[pipeline] #{sid} озвучка пропущена: нет перевода")
            emit({"event": "done", "seq": seq, "ms": 0})
            return
        self.speak(es, seq, ru)

    def translate_text(self, ru: str) -> str:
        src = (ru or "").strip()
        if not src:
            # Пустой вход не должен показывать пометку предыдущей реплики.
            self._reset_partial()
            return ""
        # Язык фиксируется ОДИН раз на всю операцию: команда `lang` из GUI
        # может сменить self.lang посередине, и тогда ключ кэша, загрузчик
        # и фактический перевод расходились — проверялась цепочка одного
        # языка, а переводилось на другой.
        lang = self.lang
        key = ("out", lang, src)
        hit = self._cache_get(key)
        if hit is not None:
            text, meta = hit
            self._last_partial = bool(meta.get("partial", False))
            self._last_partial_detail = {
                "partial": self._last_partial,
                "translated": int(meta.get("translated", 0)),
                "total": int(meta.get("total", 0)),
                "failed_indices": list(meta.get("failed_indices", [])),
                "reason": str(meta.get("reason", "")),
            }
            return text
        try:
            chain = self._checked_chain(f"chain:{lang}",
                                        lambda: self._mt_for(lang))
        except Exception as exc:  # noqa: BLE001
            # Причина в лог и в пометку реплики; следующие сегменты
            # продолжают работать.
            reason = f"{type(exc).__name__}: {exc}"
            log(f"[engine] перевод не запущен: {reason}")
            fields = (diag.error_fields(exc) if diag is not None else {})
            fields.update(reason_code="chain_error", chain_key=
                          f"chain:{lang}",
                          chain=self._diag_chain_snapshot(f"chain:{lang}"))
            self._diag("MT_LOAD", "FAILED", **fields)
            self._diag("MT_VALIDATION", "FAILED", **fields)
            self._diag("MT_INFERENCE", "NOT_REACHED", **fields)
            self._reset_partial(reason)
            return ""
        if not chain:
            # Пустая цепочка — не «перевод без изменений»: маршрута нет.
            # Раньше исходный русский текст уходил дальше как перевод.
            reason = f"нет модели перевода ru->{lang}"
            log(f"[engine] перевод не запущен: {reason}")
            self._diag("MT_VALIDATION", "FAILED",
                       reason_code="no_route",
                       chain_key=f"chain:{lang}",
                       chain=self._diag_chain_snapshot(f"chain:{lang}"))
            self._diag("MT_INFERENCE", "NOT_REACHED",
                       reason_code="no_route")
            self._reset_partial(reason)
            return ""
        # Термины защищаем на всей реплике до нарезки: метки не должны
        # разъехаться по фрагментам.
        g = self._glossary()
        used: list[dict] = []
        protected = ru
        if g is not None:
            protected, used = g.protect(ru)
        parts = split_sentences(protected)
        if not parts:
            self._reset_partial()
            return ""
        mt_t0 = time.time()
        self._diag("MT_INFERENCE", "RUNNING", segments=len(parts),
                   lang_from=getattr(self, "src_lang", "ru"),
                   lang_to=lang)
        try:
            translated = self._run_chain(
                parts, chain, beam=MT_BEAMS_FORWARD,
                dst=lang, use_glossary=False)
        except Exception as exc:  # noqa: BLE001
            # Реплика не переведена: пустая пометка предыдущей реплики
            # не должна переехать на эту.
            reason = f"{type(exc).__name__}: {exc}"
            log(f"[engine] перевод не удался: {reason}")
            fields = (diag.error_fields(exc) if diag is not None else {})
            fields.update(reason_code="inference_error",
                          duration_ms=int((time.time() - mt_t0) * 1000))
            self._diag("MT_INFERENCE", "FAILED", **fields)
            self._reset_partial(reason)
            return ""
        failures = list(getattr(self, "_last_chain_failures", []) or [])
        if len(translated) < len(parts):
            failures.extend((i, "нет результата")
                            for i in range(len(translated), len(parts)))
        translated = list(translated)[:len(parts)]
        if len(translated) < len(parts):
            # Хвост, который цепочка не вернула: добиваем пустыми слотами,
            # чтобы индексы сбоев совпадали с parts.
            translated.extend([""] * (len(parts) - len(translated)))
        empty = [i for i, t in enumerate(translated)
                 if not (t or "").strip()]
        delivered = len(translated) - len(empty)
        text = join_translations(translated)
        if used:
            text = g.restore(text, used, lang)
        failed_indices = sorted({i for i, _ in failures} | set(empty))
        reasons = [r for _, r in failures]
        self._last_partial = bool(failed_indices) or delivered < len(parts)
        detail = {
            "partial": self._last_partial,
            "translated": delivered,
            "total": len(parts),
            "failed_indices": failed_indices,
            "retried": int(getattr(self, "_last_chain_retried", 0) or 0),
            "reason": "; ".join(dict.fromkeys(reasons)),
        }
        if not text.strip():
            # Пустой ответ — потеря при любом раскладе, даже если все
            # элементы формально вернулись пустыми строками.
            detail["partial"] = self._last_partial = True
            if not detail["reason"]:
                detail["reason"] = "пустой перевод"
            self._diag("MT_INFERENCE", "FAILED",
                       reason_code="empty_translation",
                       duration_ms=int((time.time() - mt_t0) * 1000),
                       segments=len(parts),
                       failed_segments=len(failed_indices))
        else:
            self._diag("MT_INFERENCE", "SUCCESS",
                       duration_ms=int((time.time() - mt_t0) * 1000),
                       segments=len(parts),
                       out_chars=len(text),
                       partial=bool(failed_indices))
        self._last_partial_detail = detail
        # Олдвест: это английский, переписанный словами ковбойской речи.
        # Лишней модели и задержки это не добавляет.
        if lang == "ow" and voice_lang is not None:
            text = voice_lang.to_oldwest(text)
        # Неполный ответ тоже кэшируется, но вместе с пометкой — как
        # частичный, а не как успешный полный перевод.
        self._cache_put(key, text, detail)
        if MT_LOG_TEXT:
            log(f"[mt] ru->{lang}: {ru.strip()!r} -> {text!r}")
        return text

    def translate_text_to(self, text: str, src: str, dst: str) -> str:
        """Перевести чужую речь src -> dst (входящий канал).

        dst задаётся настройкой incoming_lang, а не жёстким «ru».
        Маршрут — прямая пара или через английский из реестра моделей.
        """
        src = (src or "").strip().lower()
        dst = (dst or "ru").strip().lower()
        if not text.strip() or src in ("", "auto") or src == dst:
            return text
        key = ("rev", src, dst, text.strip())
        hit = self._cache_get(key)
        if hit is not None:
            return hit[0]
        try:
            chain = self._checked_chain(f"rev:{src}:{dst}",
                                        lambda: self._mt_between(src, dst))
        except Exception as exc:  # noqa: BLE001
            log(f"[engine] входящий перевод не запущен: "
                f"{type(exc).__name__}: {exc}")
            return ""
        if not chain:
            return ""
        try:
            # Глоссарий здесь НЕ применяется: для входящего перевода он
            # подставлял русские термины в немецкий/английский текст.
            out = self._run_chain(text, chain, beam=MT_BEAMS_REVERSE,
                                  dst=dst, use_glossary=False)
        except Exception as exc:  # noqa: BLE001
            log(f"[engine] перевод {src}->{dst} не удался: "
                f"{type(exc).__name__}: {exc}")
            return ""
        # Сохраняем вопросительную форму: opus-mt часто превращает
        # испанский вопрос в утверждение. Восстанавливаем «?» по исходнику,
        # но не добавляем его, если исходная реплика не вопрос.
        if "?" in text and not out.rstrip().endswith("?"):
            out = out.rstrip() + "?"
        self._cache_put(key, out, {"partial": False, "translated": 1,
                                   "total": 1, "failed_indices": [],
                                   "reason": ""})
        if MT_LOG_TEXT:
            log(f"[mt] {src}->{dst}: {text.strip()!r} -> {out!r}")
        return out

    def translate_to_ru(self, text: str, src: str) -> str:
        """Совместимость: входящий перевод на русский."""
        return self.translate_text_to(text, src, "ru")

    def _translate_peer(self, text: str, src: str, target: str,
                        pcm_bytes: bytes, sr: int) -> str:
        """Полный перевод чужой речи на target (с запасным путём).

        Возвращает перевод или исходный текст, если перевести не удалось.
        """
        target = (target or "ru").strip().lower()
        if not text.strip():
            return text
        if src == target:
            return text
        out = self.translate_text_to(text, src, target)
        if out:
            return out
        if mreg is not None and (mreg.route(src, target) or []):
            # маршрут есть, но модели не установлены — английским не подменяем
            return ""
        # Прямой модели нет — переводим аудио на английский через Whisper
        en = self._transcribe_as_english(pcm_bytes, sr)
        if not en:
            log(f"[engine] перевод {src}->{target}: нет модели и не удалось "
                f"перевести на английский")
            return text
        if target == "en":
            return en
        chain = self._mt_between("en", target) if mreg is not None else (
            self._load_chain("rev:en", _reverse_mt_names("en"))
            if target == "ru" else [])
        if not chain:
            # Нет MT-цепочки en->target: нельзя озвучивать английский
            # текст как результат входящего перевода — это приводит к
            # «переводу на английский» при отсутствии русской модели.
            log(f"[engine] {src}->{target}: нет цепочки en->{target}, "
                f"озвучивание отменено")
            return ""
        try:
            return self._run_chain(en, chain, beam=MT_BEAMS_REVERSE,
                                   dst=target, use_glossary=False)
        except Exception as exc:  # noqa: BLE001
            log(f"[engine] en->{target} не удался: {exc}")
            return ""

    def _translate_peer_to_ru(self, text: str, src: str,
                              pcm_bytes: bytes, sr: int) -> str:
        """Совместимость: полный перевод чужой речи на русский."""
        return self._translate_peer(text, src, "ru", pcm_bytes, sr)

    def _transcribe_as_english(self, pcm_bytes: bytes, sr: int) -> str:
        """Распознать речь с переводом на английский (Whisper task=translate)."""
        import numpy as np
        try:
            audio = np.frombuffer(pcm_bytes, dtype=np.int16).astype(
                np.float32) / 32768.0
            if sr != SR_ASR:
                from math import gcd
                from scipy.signal import resample_poly
                g = gcd(int(sr), SR_ASR)
                audio = resample_poly(
                    audio, SR_ASR // g, int(sr) // g).astype(np.float32)
            peak = float(np.abs(audio).max()) if audio.size else 0.0
            if peak > 1e-4:
                audio = audio / peak * 0.7
            segs, _ = self.asr.transcribe(
                audio, task="translate", beam_size=self.beam_size,
                vad_filter=False,
                condition_on_previous_text=False,
                temperature=0.0, compression_ratio_threshold=2.4,
                no_speech_threshold=0.6, log_prob_threshold=-1.0)
            items = list(segs)
            if not items:
                return ""
            speech = [s for s in items
                      if getattr(s, "no_speech_prob", 0.0) < 0.6
                      and getattr(s, "avg_logprob", -1.0) > -1.2]
            if not speech:
                return ""
            text = " ".join(s.text.strip() for s in speech).strip()
            if not text or is_hallucination(text):
                return ""
            return text
        except Exception as exc:  # noqa: BLE001
            log(f"[engine] перевод на английский не удался: "
                f"{type(exc).__name__}: {exc}")
            return ""

    # ---------- распознавание ----------
    def transcribe(self, pcm_bytes: bytes, sr: int = SR_ASR,
                   floor: float = 0.0) -> str:
        """Распознать русскую речь. На входе — int16 моно с частотой sr.

        floor — уровень шума комнаты (если передан): фрагмент тише этого
        уровня — это шум, а не речь. Без такой проверки Whisper на шуме
        выдаёт «Субтитры сделал DimaTorzok» — и это озвучивается.
        """
        import numpy as np
        audio = np.frombuffer(pcm_bytes, dtype=np.int16).astype(np.float32) / 32768.0
        if sr != SR_ASR:
            # scipy есть только в движке (в EXE исключён) — ресемплим здесь
            from math import gcd
            from scipy.signal import resample_poly
            g = gcd(int(sr), SR_ASR)
            audio = resample_poly(audio, SR_ASR // g, int(sr) // g).astype(np.float32)

        # Проверка уровня: решает СТРУКТУРА внутри фрагмента, а не абсолютный
        # floor. Раньше `seg_rms < floor*2.2` выбрасывал тихую речь целиком,
        # хотя пиковая нормализация ниже всё равно приводит её к одному
        # уровню с громкой. Шумовой пол — 20-й процентиль кадров, громкое —
        # 90-й: у шума они почти равны, у речи расходятся в 3…10 раз.
        if audio.size:
            win = int(SR_ASR * 0.02)
            n = audio.size // win
            if n >= 4:
                fr = audio[:n * win].reshape(n, win).astype(np.float64)
                fr = np.sqrt(np.mean(np.square(fr), axis=1))
                quiet = float(np.percentile(fr, 20))
                loud = float(np.percentile(fr, 90))
                if loud <= max(quiet * 2.0, 1e-7):
                    log(f"[engine] речи во фрагменте нет (тихо {quiet:.5f}, "
                        f"громко {loud:.5f}, floor {floor:.5f}) — пропускаю")
                    return ""

        # Микрофон тихий (RMS ~0.01), а Whisper ждёт нормальный уровень:
        # на тихом звуке он часто НИЧЕГО не узнаёт. Нормализуем.
        peak = float(np.abs(audio).max()) if audio.size else 0.0
        if peak > 1e-4:
            audio = audio / peak * 0.7

        # Что именно получил Whisper: строка в live_engine_stderr.log.
        # Без неё нельзя отличить «тихо записалось» от «тихо распозналось».
        rms = float(np.sqrt(np.mean(np.square(audio.astype(np.float64)))))
        log(f"[asr] {audio.size / SR_ASR:.2f}с rms={20.0 * np.log10(max(rms, 1e-9)):.1f}дБ "
            f"пик={20.0 * np.log10(max(peak, 1e-9)):.1f}дБ floor={floor:.5f}")

        # no_speech_threshold/log_prob_threshold — отсекаем пустые сегменты.
        # without_timestamps: метки времени нигде не используются, а их
        # декодирование стоит ~30 мс на фразу (замер: 184 -> 153 мс,
        # текст тот же).
        segs, _ = self.asr.transcribe(
            audio, language=self.src_lang, beam_size=self.beam_size,
            vad_filter=False,
            condition_on_previous_text=False,
            without_timestamps=True,
            temperature=0.0, compression_ratio_threshold=2.4,
            no_speech_threshold=0.6, log_prob_threshold=-1.0)
        # faster-whisper отдаёт генератор — собираем ОДИН раз
        items = list(segs)
        if not items:
            return ""
        # отсекаем сегменты, которые Whisper считает «не речью»
        speech = [s for s in items
                  if getattr(s, "no_speech_prob", 0.0) < 0.6
                  and getattr(s, "avg_logprob", -1.0) > -1.2
                  and getattr(s, "compression_ratio", 0.0) <= 2.4]
        if not speech:
            return ""
        text = " ".join(s.text.strip() for s in speech).strip()
        if is_hallucination(text):
            log(f"[engine] отброшено как галлюцинация: {text!r}")
            return ""
        # Запоминаем свою же фразу: если она вернётся в захвате (loopback
        # игры/микрофона), входящий перевод не должен её озвучивать.
        if text:
            self._last_out_src = (text, time.time())
        return text

    # ---------- перехват речи других игроков ----------
    def set_peer_lang(self, code: str) -> str:
        """Язык чужой речи: auto (определяем) или конкретный код."""
        code = (code or "auto").lower().strip()
        allowed = ("auto",)
        if voice_lang is not None:
            allowed = tuple(getattr(voice_lang, "PEER_LANG_CODES", allowed))
        if code not in allowed:
            code = "auto"
        self.peer_lang = code
        self._reset_peer_parts("смена языка собеседника")
        self._bump_gen(f"язык собеседника {code}")
        self._lang_hits.clear()
        if code != "auto":
            # ручной выбор сразу становится подтверждённым и не
            # перезаписывается автоматикой
            self.peer_lang_confirmed = code
        log(f"[engine] язык чужой речи: {self.peer_lang}")
        emit({"event": "peer_lang", "code": self.peer_lang,
              "auto": code == "auto", "prob": 0.0,
              "confirmed": self.peer_lang_confirmed})
        return self.peer_lang

    def set_incoming_lang(self, code: str) -> str:
        """Язык, на который переводится и озвучивается входящая речь."""
        code = (code or "ru").lower().strip() or "ru"
        allowed = set(mreg.LANG_TITLES) if mreg is not None else {
            "ru", "en", "es", "de", "fr", "it", "pt", "pl", "tr", "uk"}
        if code not in allowed:
            log(f"[engine] язык входящего перевода {code!r} не поддержан")
            return self.incoming_lang
        if code == self.incoming_lang:
            return self.incoming_lang
        self.incoming_lang = code
        self._last_translated = ""
        self._bump_gen(f"язык входящего перевода {code}")
        log(f"[engine] язык входящего перевода: {code}")
        return self.incoming_lang

    def push_peer_pcm(self, pcm_bytes: bytes, sr: int = SR_ASR,
                      partial: bool = False, last: bool = True,
                      phrase: int | None = None) -> bool:
        """Отдать фрагмент звука игры на разбор (что говорят игроки).

        partial=True — промежуточный срез ещё не законченной реплики:
        он только показывается в интерфейсе и НЕ переводится.
        last=False — кусок одной фразы: движок скопит куски и обработает
        фразу целиком (иначе длинная реплика рвётся на куски по 5 с).
        phrase — номер фразы: куски с другим номером не склеиваются с
        остатком предыдущей (если её последний кусок потерялся).
        """
        if not pcm_bytes:
            return False
        # Входящая операция начинается с первого куска речи собеседника,
        # а не после ASR: тогда в отчёте видно и захват, и распознавание.
        if not partial and not getattr(self, "_peer_parts", None):
            try:
                self._peer_op = (diag.new_op_id("incoming")
                                 if diag is not None else "")
                self._diag("AUDIO_CAPTURE", "SUCCESS", op_id=self._peer_op,
                           dir="incoming", sr=sr,
                           bytes=len(pcm_bytes),
                           duration_ms=int(len(pcm_bytes) / 2.0
                                           / max(1, sr) * 1000))
            except Exception:
                self._peer_op = ""
        item = (pcm_bytes, sr, bool(partial), bool(last),
                None if phrase is None else int(phrase), time.time())
        try:
            self._peer_q.put_nowait(item)
        except queue.Full:
            # Очередь ограничена: лучше потерять промежуточный срез, чем
            # копить задержку. Финальные фрагменты важнее — при перегрузке
            # отбрасываем самый старый промежуточный.
            if partial:
                self.dropped += 1
                return False
            try:
                old = self._peer_q.get_nowait()
                self.dropped += 1
                if not (len(old) > 2 and old[2]):
                    # выкинули финальный фрагмент — вернём его в очередь
                    self._peer_q.put_nowait(old)
                    self.dropped += 1
                    return False
                # выкинули промежуточный срез; недосклеенные куски фразы
                # после дырки не имеют смысла
                self._reset_peer_parts("потерян кусок в очереди")
                self._peer_q.put_nowait(item)
            except (queue.Empty, queue.Full):
                self.dropped += 1
                return False
        return True

    def _reset_peer_parts(self, reason: str = "") -> None:
        """Выбросить недосклеенный остаток фразы (не приклеивать к новой)."""
        if self._peer_parts:
            log(f"[engine] остаток реплики собеседника отброшен "
                f"({len(self._peer_parts)} куск., {reason})")
        self._peer_parts = []
        self._peer_parts_id = None
        self._peer_parts_at = 0.0

    def _peer_parts_stale(self, phrase: int | None, now: float) -> bool:
        """Остаток относится к другой/слишком старой фразе."""
        if not self._peer_parts:
            return False
        if phrase is not None and self._peer_parts_id is not None \
                and phrase != self._peer_parts_id:
            return True
        return (now - self._peer_parts_at) >= PEER_PARTS_TTL

    def _join_peer_parts(self, pcm: bytes, last: bool,
                         phrase: int | None = None) -> bytes | None:
        """Склеить куски одной фразы. None — фраза ещё не закончилась."""
        now = time.time()
        if self._peer_parts_stale(phrase, now):
            self._reset_peer_parts(
                f"фраза {phrase}, в буфере {self._peer_parts_id}, "
                f"возраст {now - self._peer_parts_at:.1f} с")
        if not last:
            if not self._peer_parts:
                self._peer_parts_at = now
            self._peer_parts.append(pcm)
            if phrase is not None:
                self._peer_parts_id = phrase
            if sum(len(p) for p in self._peer_parts) > PEER_PARTS_MAX_BYTES:
                self._reset_peer_parts("переполнение буфера кусков")
            return None
        if self._peer_parts:
            pcm = b"".join(self._peer_parts + [pcm])
        self._peer_parts = []
        self._peer_parts_id = None
        self._peer_parts_at = 0.0
        return pcm

    def _peer_loop(self) -> None:
        """Поток разбора чужой речи: звук -> текст -> перевод на русский."""
        while True:
            try:
                item = self._peer_q.get(timeout=0.5)
            except queue.Empty:
                continue
            pcm, sr = item[0], item[1]
            partial = bool(item[2]) if len(item) > 2 else False
            last = bool(item[3]) if len(item) > 3 else True
            phrase = item[4] if len(item) > 4 else None
            arrival = float(item[5]) if len(item) > 5 else time.time()
            if not partial:
                joined = self._join_peer_parts(pcm, last, phrase)
                if joined is None:
                    continue
                pcm = joined
            gen = self.gen
            t0 = time.time()
            try:
                text, lang = self.transcribe_peer(pcm, sr, partial=partial)
                asr_ms = int((time.time() - t0) * 1000)
                if gen != self.gen:
                    self.cancelled += 1
                    log("[engine] результат устарел (смена режима/языка/"
                        "модели) — отброшен")
                    continue
                if not text:
                    if not partial:
                        self._peer_skip(self._asr_skip or "empty",
                                        f"{len(pcm) / (2 * max(1, sr)):.1f} с")
                    continue
                # Входящая фраза получает op_id ещё на захвате loopback:
                # ASR/MT/TTS остаются в одной операции.
                incoming_op = (getattr(self, "_peer_op", "")
                               or (diag.new_op_id("incoming")
                                   if diag is not None else ""))
                self._diag("ASR", "SUCCESS", op_id=incoming_op,
                           dir="incoming", duration_ms=asr_ms,
                           chars=len(text))
                # Контекст операции для последующих MT_VALIDATION/MT_INFERENCE,
                # иначе они уходят без op_id/dir.
                self._diag_begin("incoming", incoming_op,
                                 seq=(phrase if phrase is not None
                                      else self._peer_seq))
                if partial:
                    # Промежуточный текст: только для показа, без перевода.
                    self._peer_seq += 1
                    emit({"event": "peer_partial", "text": text,
                          "lang": lang or self.peer_lang_confirmed,
                          "seq": self._peer_seq, "asr_ms": asr_ms})
                    continue
                if self._is_own_voice(text):
                    self._peer_skip("own_voice", text[:40])
                    log(f"[engine] перехват: это наш собственный голос, "
                        f"пропускаю ({text!r})")
                    continue
                key = " ".join(text.lower().split())
                if key and key == self._last_translated:
                    self.cancelled += 1
                    self._peer_skip("duplicate", key[:40])
                    log("[engine] та же фраза уже переведена — пропускаю")
                    continue
                self._last_translated = key
                target = self.incoming_lang or "ru"
                echo = self._peer_echo_reason(text, lang, target)
                if echo:
                    # Язык уже совпадает, фраза — своя русская речь или
                    # только что распознанный собственный текст: переводить
                    # и озвучивать нечего (это и была петля «русский в
                    # наушники»).
                    self._peer_skip(echo, f"{lang}->{target}")
                    log(f"[engine] перехват {lang}->{target}: {echo} — "
                        "перевод и озвучка не нужны")
                    continue
                if not self.route_available(lang, target):
                    # Если пользователь разрешил автоскачивание — скачиваем
                    # пакет и продолжаем с ЭТОЙ ЖЕ фразой (не теряем её).
                    if self.auto_download and self.download_package(lang, target):
                        log(f"[engine] пакет {lang}->{target} готов, продолжаю фразу")
                    else:
                        self._peer_skip("no_mt", f"{lang}->{target}")
                        # Не подменяем перевод английским текстом: лучше явно
                        # сказать, что для направления нет модели.
                        log(f"[engine] перехват {lang}->{target}: нет модели перевода")
                        self._diag("MT_VALIDATION", "FAILED",
                                   op_id=incoming_op, dir="incoming",
                                   reason_code="no_route",
                                   lang_from=lang, lang_to=target)
                        emit({"event": "peer_text", "src": text, "ru": "",
                              "lang": lang, "target": target,
                              "missing_mt": f"{lang}->{target}",
                              "can_download": not self.auto_download})
                        continue
                t_mt = time.time()
                ru = self._translate_peer(text, lang, target, pcm, sr)
                mt_ms = int((time.time() - t_mt) * 1000)
                if gen != self.gen:
                    self.cancelled += 1
                    log("[engine] перевод устарел — отброшен")
                    continue
                if not (ru or "").strip():
                    self._peer_skip("empty_ru", f"{lang}: {text[:40]}")
                    self._diag("MT_INFERENCE", "FAILED",
                               op_id=incoming_op, dir="incoming",
                               reason_code="empty_translation",
                               duration_ms=mt_ms, lang_from=lang,
                               lang_to=target)
                else:
                    self._diag("MT_INFERENCE", "SUCCESS",
                               op_id=incoming_op, dir="incoming",
                               duration_ms=mt_ms, out_chars=len(ru),
                               lang_from=lang, lang_to=target)
                # Озвучку закажет GUI; к этому моменту известны ASR/MT —
                # сохраняем их, чтобы строка «фраза целиком» содержала все этапы.
                self._pending_timings.append({
                    "translation": ru, "lang": lang, "target": target,
                    "arrival": arrival,
                    "wait_ms": max(0, int((t0 - arrival) * 1000)),
                    "asr_ms": asr_ms, "mt_ms": mt_ms,
                })
                if len(self._pending_timings) > 8:
                    self._pending_timings.pop(0)
                emit({"event": "peer_text", "src": text, "ru": ru,
                      "translation": ru, "target": target,
                      "lang": lang, "asr_ms": asr_ms, "mt_ms": mt_ms,
                      "total_ms": int((time.time() - t0) * 1000),
                      "op_id": incoming_op,
                      "queue": self._peer_q.qsize(),
                      "dropped": self.dropped,
                      "cancelled": self.cancelled})
                self._peer_op = ""
            except Exception as exc:  # noqa: BLE001
                log(f"[engine] перехват не удался: {type(exc).__name__}: {exc}")

    def _peer_echo_reason(self, text: str, lang: str,
                          target: str = "ru") -> str:
        """Почему входящую фразу нельзя переводить/озвучивать (пусто — можно).

        Порядок проверок закрывает три случая из реального лога RC3:
        язык совпал с языком вывода; в захват попала наша же русская речь
        (loopback микрофона/игры); это текст, который ASR только что выдал
        для исходящего канала.
        """
        lang = (lang or "").lower().strip()
        target = (target or "ru").lower().strip()
        if lang and lang == target:
            return "same_lang"
        prev = getattr(self, "_last_out_src", None)
        if prev:
            prev_text, prev_ts = prev
            if (time.time() - prev_ts <= 10.0
                    and _text_similarity(prev_text, text) >= 0.8):
                return "own_speech"
        if target == "ru" and _cyrillic_ratio(text) >= 0.6:
            return "own_russian"
        return ""

    def _is_own_voice(self, text: str) -> bool:
        """Похоже ли это на нашу собственную озвучку?

        Перевод идёт и в наушники, поэтому запись игры может поймать его.
        Отсекаем по совпадению текста.
        """
        import difflib
        import re

        def norm(t: str) -> str:
            t = re.sub(r"[¿?¡!.,;:]", " ", (t or "").lower())
            return " ".join(t.split())

        heard = norm(text)
        if not heard:
            return True
        now = time.time()
        for own in self.last_spoken:
            # Память об эхе короткая: своя озвучка возвращается через
            # наушники в игру за секунды. Без ограничения по времени
            # повтор собеседником той же фразы ошибочно считался своим
            # голосом и терялся.
            if isinstance(own, tuple):
                own_text, own_ts = own
            else:
                own_text, own_ts = own, now
            if now - own_ts > 8.0:
                continue
            if difflib.SequenceMatcher(None, norm(own_text),
                                       heard).ratio() >= 0.55:
                return True
        return False

    def transcribe_peer(self, pcm_bytes: bytes, sr: int = SR_ASR,
                        partial: bool = False) -> tuple[str, str]:
        """Распознать чужую речь. Возвращает (текст, язык).

        partial=True — промежуточное декодирование растущего фрагмента:
        быстрый beam=1, без определения языка и без порогов финализации.
        Это НЕ потоковое декодирование Whisper, а инкрементальные срезы:
        окончательный текст даёт финальный фрагмент после VAD-паузы.
        """
        import numpy as np
        audio = np.frombuffer(pcm_bytes, dtype=np.int16).astype(np.float32) / 32768.0
        if sr != SR_ASR:
            from math import gcd
            from scipy.signal import resample_poly
            g = gcd(int(sr), SR_ASR)
            audio = resample_poly(
                audio, SR_ASR // g, int(sr) // g).astype(np.float32)
        # Та же проверка, что и для своей речи: тишина/ровный шум — не речь.
        # Без неё пиковая нормализация ниже делает из шума «речь», и Whisper
        # на нём сочиняет целые фразы (в живом тесте так появился перевод
        # «Значит, я пойду к тебе…», которого никто не говорил).
        #
        # Заодно это единственная телеметрия ВХОДЯЩЕГО канала: раньше он не
        # логировал уровень вообще, и «плохо распознаёт» нельзя было отличить
        # от «тихо захватилось» или «шум вместо речи».
        win = int(SR_ASR * 0.02)
        n = audio.size // win
        quiet = loud = 0.0
        raw_rms = (float(np.sqrt(np.mean(np.square(audio.astype(np.float64)))))
                   if audio.size else 0.0)
        raw_peak = float(np.abs(audio).max()) if audio.size else 0.0
        clipped = (float(np.mean(np.abs(audio) >= 0.999))
                   if audio.size else 0.0)
        if n >= 4:
            fr = audio[:n * win].reshape(n, win).astype(np.float64)
            fr = np.sqrt(np.mean(np.square(fr), axis=1))
            quiet = float(np.percentile(fr, 20))
            loud = float(np.percentile(fr, 90))

        def _db(value: float) -> float:
            return 20.0 * float(np.log10(max(value, 1e-9)))

        log(f"[asr:in] {audio.size / SR_ASR:.2f}с rms={_db(raw_rms):.1f}дБ "
            f"пик={_db(raw_peak):.1f}дБ шум={_db(quiet):.1f}дБ "
            f"громко={_db(loud):.1f}дБ клип={clipped:.3f} "
            f"lang={self.peer_lang} partial={int(partial)}")
        if n >= 4 and loud <= max(quiet * 2.0, 1e-7):
            self._asr_skip = "no_speech"
            return "", self.peer_lang
        peak = float(np.abs(audio).max()) if audio.size else 0.0
        if peak > 1e-4:
            audio = audio / peak * 0.7
        self._asr_skip = ""
        lang = None if self.peer_lang == "auto" else self.peer_lang
        segs, info = self.asr.transcribe(
            audio, language=lang,
            beam_size=1 if partial else self.beam_size, vad_filter=False,
            condition_on_previous_text=False,
            temperature=0.0, compression_ratio_threshold=2.4,
            no_speech_threshold=0.6, log_prob_threshold=-1.0)
        items = list(segs)
        if not items:
            self._asr_skip = "no_speech"
            return "", self.peer_lang
        speech = [s for s in items
                  if getattr(s, "no_speech_prob", 0.0) < 0.6
                  and getattr(s, "avg_logprob", -1.0) > -1.2
                  and getattr(s, "compression_ratio", 0.0) <= 2.4]
        if not speech:
            self._asr_skip = "no_speech"
            return "", self.peer_lang
        text = " ".join(s.text.strip() for s in speech).strip()
        # Известные ослышки имён: «Mars al»/«Marsal» — это «Marshall».
        text = fix_asr_names(text)
        if not text:
            self._asr_skip = "empty"
            return "", self.peer_lang
        if is_hallucination(text):
            self._asr_skip = "hallucination"
            return "", self.peer_lang
        if partial:
            return text, self.peer_lang_confirmed or (
                "" if self.peer_lang == "auto" else self.peer_lang)
        dur = audio.size / float(SR_ASR)
        words = len(text.split())
        detected = (getattr(info, "language", None) or "").lower()
        prob = float(getattr(info, "language_probability", 0.0) or 0.0)
        if self.peer_lang != "auto":
            # Ручной выбор всегда приоритетнее автоматики.
            self.peer_lang_confirmed = self.peer_lang
            return text, self.peer_lang
        if detected == "ru" and _cyrillic_share(text) < 0.5:
            # «Русский» без единой кириллической буквы — это ошибка
            # определения: текст испанца уходил в озвучку без перевода.
            # До подтверждения языка дело не доводим, иначе «ru» залипает
            # в peer_lang_confirmed и ломает следующие фразы.
            alt = self._fallback_peer_lang("", text, allow_guess=True)
            if alt:
                log("[engine] распознано как ru, но текст без кириллицы — "
                    f"перевожу как {alt}")
                self._peer_lang_prob = prob
                return text, alt
        accepted, reason = self._detect_peer_lang(detected, prob, dur, words)
        if not accepted:
            # Раньше фраза выбрасывалась целиком. В живой сессии это стоило
            # 8 реплик из 12: определение языка колеблется на коротких и
            # шумных фразах, а собеседник слышал тишину. Теперь смена языка
            # по-прежнему требует подтверждения, но сама фраза переводится
            # уже подтверждённым языком — терять её хуже, чем перевести.
            fallback = self._fallback_peer_lang(detected, text)
            if fallback:
                log(f"[engine] язык не подтверждён ({reason}) — "
                    f"перевожу как {fallback}")
                self._peer_lang_prob = prob
                return text, fallback
            self._asr_skip = "lang"
            log(f"[engine] язык собеседника не подтверждён ({reason}) и "
                f"перевести нечем — фразу не перевожу")
            return "", self.peer_lang
        lang = self.peer_lang_confirmed or detected
        if lang == "ru" and _cyrillic_share(text) < 0.5:
            # Whisper иногда «узнаёт» русский в испанской речи. Раньше такой
            # текст уходил в озвучку без перевода (mt_ms=0) — отсюда «перевёл
            # совсем не туда». Для русского собеседника кириллица есть, и
            # этот путь не срабатывает.
            alt = self._fallback_peer_lang("", text, allow_guess=True)
            if alt:
                log("[engine] распознано как ru, но текст без кириллицы — "
                    f"перевожу как {alt}")
                self._peer_lang_prob = prob
                return text, alt
        self._peer_lang_prob = prob
        return text, lang

    def _detect_peer_lang(self, detected: str, prob: float, dur: float,
                          words: int) -> tuple[bool, str]:
        """Подтвердить язык собеседника (режим auto).

        Не переключаемся по одному короткому слову и по неуверенному
        определению: нужны фраза достаточной длины, уверенность не ниже
        PEER_LANG_MIN_CONF и (для смены языка) второе совпадение в течение
        2 минут. Последний подтверждённый язык сохраняется.
        """
        now = time.time()
        self._lang_hits = [(c, t) for (c, t) in self._lang_hits
                           if now - t < 120]
        payload = {"detected": detected, "prob": round(prob, 2),
                   "confirmed": self.peer_lang_confirmed,
                   "duration": round(dur, 2), "words": words}

        def reject(reason: str) -> tuple[bool, str]:
            log(f"[engine] язык: {detected} ({prob:.2f}, {dur:.2f}с, "
                f"{words} слов) — {reason}")
            emit({"event": "peer_lang_detected", **payload,
                  "accepted": False, "reason": reason})
            return False, reason

        if not detected or detected == "auto":
            return reject("язык не определён")
        # Язык уже подтверждён ранее — принимаем и короткую реплику.
        # Раньше пороги «длительность/слова» проверялись первыми, и после
        # одной удачной фразы следующие («Sí, claro», «Vale») отбрасывались
        # с «мало слов», и диалог обрывался.
        if self.peer_lang_confirmed and detected == self.peer_lang_confirmed:
            emit({"event": "peer_lang_detected", **payload,
                  "accepted": True, "reason": "язык уже подтверждён"})
            return True, "ok"
        if dur < self._peer_lang_min_sec:
            return reject(f"короткий фрагмент ({dur:.1f} < "
                          f"{self._peer_lang_min_sec:.1f} с)")
        if words < self._peer_lang_min_words:
            return reject("слишком мало слов для уверенного определения")
        if prob < PEER_LANG_MIN_CONF:
            return reject(f"низкая уверенность ({prob:.2f} < "
                          f"{PEER_LANG_MIN_CONF:.2f})")
        if detected == self.peer_lang_confirmed:
            emit({"event": "peer_lang_detected", **payload,
                  "accepted": True, "reason": "язык подтверждён"})
            return True, "ok"

        hits = [c for (c, _t) in self._lang_hits if c == detected]
        self._lang_hits.append((detected, now))
        switched = bool(self.peer_lang_confirmed)
        if switched and not hits:
            emit({"event": "peer_lang_detected", **payload, "accepted": False,
                  "reason": "смена языка не подтверждена (1 из 2)"})
            log(f"[engine] возможная смена языка на {detected}, ждём "
                f"подтверждения")
            return False, "смена языка не подтверждена"
        self.peer_lang_confirmed = detected
        self._peer_lang_prob = prob
        log(f"[engine] язык собеседника подтверждён: {detected} "
            f"({prob:.2f}), маршрут -> ru")
        emit({"event": "peer_lang", "code": detected, "auto": True,
              "prob": round(prob, 2), "switched": switched})
        emit({"event": "peer_lang_detected", **payload, "accepted": True,
              "reason": "язык подтверждён"})
        return True, "ok"

    def _fallback_peer_lang(self, detected: str, text: str,
                            allow_guess: bool = False) -> str:
        """Каким языком перевести фразу, если auto не подтвердил новый.

        Приоритет — уже подтверждённый язык собеседника: он не прыгает от
        одной короткой реплики. Если его нет — определённый, лишь бы для
        него была модель. «ru» здесь не годится: это язык пользователя, и
        переводить с него нечего.
        """
        for code in (self.peer_lang_confirmed, detected):
            if code and code not in ("auto", "ru") \
                    and self.reverse_available(code):
                return code
        if not allow_guess or _cyrillic_share(text) >= 0.5:
            return ""
        # Совсем нет зацепок, а текст явно не русский: берём недавно
        # определённый язык с моделью, иначе испанский (типовой собеседник).
        recent = [c for (c, _t) in reversed(self._lang_hits)
                  if c not in ("", "auto", "ru") and self.reverse_available(c)]
        if recent:
            return recent[0]
        if self.reverse_available("es"):
            return "es"
        return ""

    # ---------- проверка синтеза ----------
    def verify(self, audio: np.ndarray, expected: str) -> float:
        """Насколько сказанное соответствует ожидаемому (0..1).

        Whisper уже загружен для распознавания — используем его же, чтобы
        отбрасывать «мусорные» варианты синтеза (на коротких фразах XTTS
        иногда выдаёт мусор: «¿Qué tal mi juego?» -> «¡Titan Michuevo!»).

        Сравниваем ПОСИМВОЛЬНО, а не по словам: XTTS часто произносит
        верное, но Whisper записывает иначе («Oyen el ruso o no?» ->
        «Hoy en el Rusono») — это фонетически одно и то же, и отбрасывать
        такой вариант нельзя.
        """
        if self.asr is None or audio.size == 0 or not expected.strip():
            return 1.0
        try:
            segs, _ = self.asr.transcribe(
                audio.astype(np.float32), language=xtts_language(self.lang),
                beam_size=1, vad_filter=False, condition_on_previous_text=False)
            heard = " ".join(s.text.strip() for s in segs).strip()
        except Exception:
            return 1.0
        if not heard:
            return 0.0
        import difflib
        import re

        def norm(t: str) -> str:
            t = re.sub(r"[¿?¡!.,]", " ", t.lower())
            return " ".join(t.split())
        return difflib.SequenceMatcher(None, norm(expected),
                                       norm(heard)).ratio()

    # ---------- синтез потоком ----------
    def _emit_chunk(self, part: np.ndarray, seq: int) -> None:
        """Отдать кусок аудио в GUI (base64 int16)."""
        if self._cancel_requested():
            # После отмены ни один новый чанк не достигает воспроизведения.
            return
        t0 = getattr(self, "_out_t0", None)
        if t0 is not None and not getattr(self, "_out_first_sent", False):
            self._out_first_sent = True
            emit({"event": "metrics", "dir": "out_tts",
                  "tts_first_ms": int((time.time() - t0) * 1000),
                  "seq": seq, "queue": len(self._queue_len()),
                  "dropped": self.dropped, "cancelled": self.cancelled})
        pcm = (np.clip(part, -1.0, 1.0) * 32767).astype(np.int16)
        ctx = getattr(self._diag_local, "ctx", None) or {}
        emit({"event": "chunk", "seq": seq,
              "op_id": ctx.get("op_id", ""),
              "pcm": base64.b64encode(pcm.tobytes()).decode("ascii")})

    def _log_phrase(self, **fields) -> None:
        """Одна строка таймингов фразы — в лог и в отчёт.

        Поля: dir (in/out), seq, lang, wait_ms (очередь до ASR), asr_ms,
        mt_ms, gate_ms (ожидание замка XTTS), first_ms (первый чанк),
        tts_ms (синтез целиком), total_ms (от конца речи до последнего чанка).
        """
        parts = [f"{k}={v}" for k, v in fields.items() if v is not None]
        log("[phrase] " + " ".join(parts))
        emit({"event": "phrase_timing", **fields})

    def _take_phrase_timing(self, text: str) -> dict:
        """Тайминги ASR/MT именно этой фразы (сверху очереди ожидания)."""
        if not self._pending_timings:
            return {}
        info = self._pending_timings[0]
        if (info.get("translation") or "").strip() != (text or "").strip():
            return {}
        self._pending_timings.pop(0)
        return info

    def _emit_incoming_chunk(self, part: np.ndarray, seq: int) -> None:
        """Отдать кусок входящего аудио в GUI (base64 int16, 24 кГц).

        Идёт в отдельный event incoming_chunk, чтобы GUI мог разделить
        исходящий перевод (в кабель) и входящий (в наушники).
        """
        if self._incoming_cancelled(seq):
            return
        pcm = (np.clip(part, -1.0, 1.0) * 32767).astype(np.int16)
        emit({"event": "incoming_chunk", "seq": seq,
              "pcm": base64.b64encode(pcm.tobytes()).decode("ascii")})

    def _tts_stream(self, text: str, lang: str, params: dict):
        """Аудиочанки выбранного движка.

        Основной путь — `tts_backend` (единый слой). Ветка с `self.tts` —
        совместимость для тестовых заглушек и очень старых сборок.
        """
        if self.tts_backend is not None and self.tts_backend.loaded:
            yield from self.tts_backend.stream(text, lang, params or {})
            return
        if self.tts is None:
            raise RuntimeError("TTS не загружен")
        for chunk in self.tts.inference_stream(
                text, lang, self.gpt_latent, self.spk_emb,
                stream_chunk_size=self.stream_chunk,
                overlap_wav_len=2048, **(params or {})):
            yield chunk.detach().cpu().numpy()

    def _synth_full(self, spoken: str, params: dict, seed: int,
                    lang: str | None = None) -> np.ndarray:
        """Синтезировать фразу целиком (numpy float32)."""
        try:
            import torch
            torch.manual_seed(seed)
        except Exception:
            pass
        # XTTS — одна модель в памяти на оба направления. Без блокировки
        # входящая озвучка (свой поток) и исходящая лезли в неё
        # одновременно: часть фраз озвучивалась битым звуком или молча.
        # cancel: отменённое задание не ждёт защёлку вечно (M3).
        with self.lock.hold(_TtsGate.PRIO_OUT, cancel=self._cancel_token()):
            parts = list(self._tts_stream(
                spoken, lang or self.lang, params))
        if not parts:
            return np.zeros(0, dtype=np.float32)
        return np.concatenate(parts).astype(np.float32)

    def speak(self, text: str, seq: int = 0, ru: str = "",
              lang: str | None = None) -> None:
        """Синтезировать перевод своим голосом, отдавая чанки.

        Синтез идёт через выбранный TTS-движок (XTTS-v2 или Qwen3-TTS);
        пока движок в LOADING/WARMING, синтез не отправляется.

        Подача зависит от ТОНА фразы (тон определяется по РУССКОМУ тексту —
        перевод эмоцию смягчает): ругательство звучит злее и резче,
        приветствие — теплее (tools/voice_tone.py).

        Две особенности:
        * ПАУЗЫ — в переводе их нет, и XTTS читает длинную фразу одним
          потоком («монотонно»). Ставим запятые по смыслу.
        * КОРОТКИЕ фразы XTTS ломает (иногда «¿Qué tal mi juego?» ->
          «¡Titan Michuevo!»), поэтому их синтез проверяется тем же
          Whisper и при неудаче повторяется с другим seed. Длинные
          фразы не ломаются — их отдаём потоком, не теряя задержку.
        """
        if not text.strip():
            self._diag("TTS_SYNTHESIS", "SKIPPED", reason_code="empty_text")
            emit({"event": "done", "seq": seq, "ms": 0})
            return
        t0 = time.time()

        # Пока модель грузится/греется, синтез отправлять нельзя: иначе
        # фраза уйдёт в неготовый движок и потеряется.
        if self.tts_backend is not None:
            ready = self.tts_backend.loaded and self.tts_state == "READY"
        else:
            ready = self.tts is not None
        if not ready:
            message = ("движок синтеза не готов ("
                       + (self.tts_error or self.tts_state) + ")")
            log(f"[engine] {message}")
            self._diag("TTS_SYNTHESIS", "FAILED",
                       reason_code="tts_not_ready",
                       engine=self.tts_engine, error=message,
                       state=self.tts_state)
            emit({"event": "tts_error", "engine": self.tts_engine,
                  "message": message})
            emit({"event": "done", "seq": seq, "ms": 0})
            return

        # язык синтеза: по умолчанию язык перевода, но можно озвучить
        # текст и на другом языке выбранного движка
        tts_code = lang or self.lang
        if self.tts_backend is not None \
                and not self.tts_backend.supports(tts_code):
            message = (f"{self.tts_backend.title} не поддерживает язык "
                       f"«{tts_code}» — выберите XTTS-v2 или другой язык")
            log(f"[engine] {message}")
            emit({"event": "tts_error", "engine": self.tts_engine,
                  "message": message})
            emit({"event": "done", "seq": seq, "ms": 0})
            return
        tone, params = _tone_params(text, ru, self.liveliness)
        try:
            sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
            import voice_tone
            import voice_post
            spoken = voice_post.add_pauses(
                voice_tone.apply_punctuation(text, tone))
        except Exception:
            spoken = text
        if spoken != text:
            log(f"[engine] пунктуация/паузы: {text!r} -> {spoken!r}")
        log(f"[engine] тон: {tone}, живость: {self.liveliness} -> "
            f"temp={params['temperature']}, speed={params['speed']}")
        # Запоминаем, что сказали сами: по этому отсекаем собственный голос
        # в перехвате (перевод идёт и в наушники, и в запись игры).
        self.last_spoken.append((spoken, time.time()))
        del self.last_spoken[:-5]

        short = len(text.split()) <= 6

        # Длинные фразы всегда идут потоком. Короткие — тоже, если режим
        # это разрешает: полный синтез + проверка распознаванием задерживали
        # первый звук на ~0,6 с (замер: 1111 мс против 481 мс у длинных).
        if not short or self.stream_short:
            self._diag("TTS_SYNTHESIS", "RUNNING", engine=self.tts_engine,
                       mode="stream", chars=len(text))
            self._stream_speak(spoken, params, seq, tts_code)
            self._diag("TTS_SYNTHESIS", "SUCCESS", engine=self.tts_engine,
                       mode="stream",
                       duration_ms=int((time.time() - t0) * 1000))
            return

        # короткая фраза в Quality/Manual: целиком, с проверкой и обработкой
        audio = np.zeros(0, dtype=np.float32)
        for attempt in range(1 + self.verify_attempts):
            audio = self._synth_full(spoken, params, 1234 + attempt * 7919,
                                     lang=tts_code)
            if audio.size == 0:
                break
            score = self.verify(audio, text)
            log(f"[engine] попытка {attempt + 1}: совпадение {score:.0%}")
            if score >= 0.55:
                break
        if audio.size:
            try:
                import voice_post
                audio = voice_post.add_life(audio, SR_TTS, tone, spoken)
            except Exception:
                pass
            for part in np.array_split(audio, max(1, len(audio) // 12000)):
                self._emit_chunk(part, seq)
        total_ms = int((time.time() - t0) * 1000)
        self._diag("TTS_SYNTHESIS", "SUCCESS", engine=self.tts_engine,
                   mode="full", duration_ms=total_ms,
                   audio_chars=int(audio.size))
        self._log_phrase(dir="out", seq=seq, gate_ms=self.lock.wait_ms,
                         first_ms=total_ms, tts_ms=total_ms,
                         total_ms=total_ms)
        emit({"event": "done", "seq": seq, "ms": int((time.time() - t0) * 1000)})

    def _stream_speak(self, spoken: str, params: dict, seq: int,
                      tts_code: str) -> None:
        """Синтез потоком: отдали кусок — сразу в кабель.

        Без полного синтеза, проверки распознаванием и `add_life`: именно
        они держали первый звук до конца фразы. Проверка остаётся в
        Quality/Manual, где задержка не главное.
        """
        t0 = time.time()
        first_ms = None
        try:
            import torch
            import zlib
            # Вариативный seed: фиксированный 1234 давал монотонность.
            # crc32 вместо hash(): воспроизводимо между запусками.
            self._seed_counter = getattr(self, "_seed_counter", 0) + 1
            seed = (zlib.crc32(spoken.encode("utf-8")) % 100000) \
                + self._seed_counter * 7919
            torch.manual_seed(seed)
            # Один seed на всю реплику: все клаузы синтезируются с одним
            # профилем выборки, голос не «дрожит» от куска к куску.
            params = dict(params or {})
            params.setdefault("seed", seed)
            # Блокировка на всё время синтеза: XTTS не является
            # потокобезопасным, а входящая (русская) озвучка идёт своим
            # потоком. Без неё часть фраз оставалась без звука.
            # cancel: отмена прерывает и ожидание защёлки, и сам поток чанков.
            with self.lock.hold(_TtsGate.PRIO_OUT,
                                cancel=self._cancel_token()):
                for part in self._tts_stream(spoken, tts_code, params):
                    if self._cancel_requested():
                        self.cancelled += 1
                        log("[engine] синтез отменён - поток чанков оборван")
                        break
                    if first_ms is None:
                        first_ms = int((time.time() - t0) * 1000)
                    self._emit_chunk(part, seq)
        except Exception as exc:
            if isinstance(exc, (TtsCancelled,
                                synth_scheduler.SynthesisCancelled)):
                raise
            log(f"[engine] синтез не удался: {type(exc).__name__}: {exc}")
            fields = (diag.error_fields(exc) if diag is not None else {})
            fields.update(reason_code="synthesis_error",
                          engine=self.tts_engine)
            self._diag("TTS_SYNTHESIS", "FAILED", **fields)
        total_ms = int((time.time() - t0) * 1000)
        self._log_phrase(dir="out", seq=seq, gate_ms=self.lock.wait_ms,
                         first_ms=first_ms, tts_ms=total_ms,
                         total_ms=total_ms)
        emit({"event": "done", "seq": seq,
              "ms": int((time.time() - t0) * 1000)})

    def speak_incoming(self, text: str, seq: int = 0,
                       voice_profile: str | None = None,
                       lang: str | None = None,
                       op_id: str = "") -> bool:
        """Синтезировать входящий перевод на языке incoming_lang.

        Выдаёт чанки через incoming_chunk события — GUI направляет их
        в наушники (отдельный bus), а не в виртуальный микрофон.

        Запускается из главного цикла движка (не из _peer_loop), поэтому
        не блокирует обработку входящего аудио. Синтез выполняется в
        отдельном потоке, чтобы не задерживать другие команды IPC.
        """
        if not text.strip():
            emit({"event": "incoming_done", "seq": seq, "ms": 0})
            return True
        host = getattr(self, "streaming", None)
        if host is not None and host.submit_incoming(
                text, seq, voice_profile, lang, op_id):
            return True
        # Синтез в отдельном потоке (не блокирует IPC), но СТРОГО по
        # очереди: голос один. Раньше на каждую фразу стартовал свой
        # поток, фраза N+1 запускалась, пока N ещё звучала, и GUI
        # выбрасывал её оставшиеся чанки как «устаревшие» — в истории
        # текст есть, а озвучки нет.
        lang = (lang or self.incoming_lang or "ru").lower().strip()
        with self._incoming_jobs_lock:
            if len(self._incoming_jobs) >= 3:
                # Отстали больше чем на три фразы — склеиваем последние
                # две, но только если они на одном языке.
                prev_text, prev_seq, prev_prof, prev_lang = \
                    self._incoming_jobs.pop()
                if prev_lang == lang:
                    text = prev_text + " " + text.strip()
                    seq = prev_seq
                    voice_profile = prev_prof or voice_profile
                    # Склеенная фраза живёт под новым seq: запись старого
                    # не должна остаться навсегда.
                    self._incoming_ops.pop(int(prev_seq), None)
                else:
                    self._incoming_jobs.insert(0, (prev_text, prev_seq,
                                                   prev_prof, prev_lang))
            self._incoming_ops[int(seq)] = str(op_id or "")
            self._incoming_jobs.append((text, seq, voice_profile, lang))
            depth = len(self._incoming_jobs)
            start_worker = not self._incoming_worker_on
            if start_worker:
                self._incoming_worker_on = True
        # Правдивый ответ GUI: фраза ПРИНЯТА в очередь, а не потеряна.
        emit({"event": "incoming_queued", "seq": int(seq),
              "queue_depth": depth})
        if start_worker:
            threading.Thread(target=self._incoming_worker, daemon=True).start()
        return True

    def _incoming_worker(self) -> None:
        """Озвучивать входящие фразы по одной, в порядке поступления."""
        while True:
            with self._incoming_jobs_lock:
                if not self._incoming_jobs:
                    self._incoming_worker_on = False
                    return
                text, seq, voice_profile, lang = self._incoming_jobs.pop(0)
                seq = int(seq)
                # Единственный источник identity для stop-отмены (NA-03).
                self._incoming_active_seq = seq
                op_id = self._incoming_ops.pop(seq, "")
            try:
                self._incoming_cur_op = op_id
                if self._incoming_cancelled(seq):
                    log(f"[engine] входящая озвучка #{seq} отменена до старта")
                    emit({"event": "incoming_done", "seq": seq, "ms": 0,
                          "cancelled": True})
                    continue
                # Engine не потокобезопасен: ждём общий замок, но отмена
                # освобождает и это ожидание (M3).
                acquired = False
                while not acquired:
                    acquired = self.engine_lock.acquire(timeout=0.02)
                    if not acquired and self._incoming_cancelled(seq):
                        break
                if acquired:
                    try:
                        self._synthesize_incoming(text, seq, voice_profile,
                                                  lang)
                    finally:
                        self.engine_lock.release()
                else:
                    log(f"[engine] входящая озвучка #{seq} отменена до старта")
                    emit({"event": "incoming_done", "seq": seq, "ms": 0,
                          "cancelled": True})
            except Exception as exc:  # noqa: BLE001
                log(f"[engine] входящая озвучка: {type(exc).__name__}: {exc}")
                emit({"event": "incoming_done", "seq": seq, "ms": 0})
            finally:
                with self._incoming_jobs_lock:
                    if self._incoming_active_seq == seq:
                        self._incoming_active_seq = None
                    # Завершённый seq больше не отменяем: иначе набор рос бы
                    # и устаревший id мог задеть будущую фразу.
                    self._incoming_cancel.discard(seq)
                    if self._incoming_cur_op == op_id:
                        self._incoming_cur_op = ""

    def _synthesize_incoming(self, text: str, seq: int,
                             voice_profile: str | None = None,
                             lang: str = "ru") -> None:
        op_id = str(getattr(self, "_incoming_cur_op", "") or "")
        """Выполнить синтез текста входящего перевода на языке lang.

        Использует тот же экземпляр XTTS, что и исходящий перевод.
        Голосовой профиль пользователя (если задан)
        игнорируется на этом этапе — используется клонированный голос
        пользователя (self.spk_emb / self.gpt_latent).

        Текст добавляется в last_spoken, чтобы перехват речи игроков
        не захватил свой синтезированный перевод (защита от аудиопетель).
        """
        # Тон и живость — как у исходящей речи. Раньше входящий перевод
        # синтезировался с ЖЁСТКО ЗАДАННЫМИ параметрами (temp=0.78, speed=0.97)
        # и без пунктуации по тону: ползунок «живость» на него не влиял
        # вообще, а злая реплика читалась ровно, как нейтральная. Отсюда
        # жалоба «слышно, что синтез».
        tone, params = _tone_params(text, "", self.liveliness)
        try:
            sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
            import voice_post
            import voice_tone
            spoken = voice_post.add_pauses(
                voice_tone.apply_punctuation(text, tone))
        except Exception:
            spoken = text
        if spoken != text:
            log(f"[engine] входящая пунктуация: {text!r} -> {spoken!r}")
        log(f"[engine] входящий тон: {tone}, живость: {self.liveliness} -> "
            f"temp={params['temperature']}, speed={params['speed']}")
        # Запоминаем, что синтезируем — для защиты от аудиопетель
        self.last_spoken.append((spoken, time.time()))
        del self.last_spoken[:-5]
        t0 = time.time()
        gen = self.gen
        first_ms = None
        info = self._take_phrase_timing(text)
        self._diag("TTS_SYNTHESIS", "RUNNING", op_id=op_id,
                   dir="incoming", engine=self.tts_engine,
                   chars=len(text))
        cancelled = False
        try:
            import torch
            # ВАРИАТИВНЫЙ seed: с фиксированным 1234 каждая фраза звучала
            # одинаково монотонно («неживо»). Берём seed от хэша текста и
            # счётчика — одинаковые фразы не повторяются точь-в-точь.
            self._seed_counter = getattr(self, "_seed_counter", 0) + 1
            seed = (abs(hash(spoken)) % 100000) + self._seed_counter * 7919
            torch.manual_seed(seed)
            # Входящая озвучка — низкий приоритет: если пользователь начал
            # говорить, исходящий синтез пройдёт раньше следующей фразы.
            # cancel: отмена по seq прерывает и ожидание, и поток чанков.
            with self.lock.hold(_TtsGate.PRIO_IN,
                                cancel=_SeqCancel(self, seq)):
                for part in self._tts_stream(spoken, lang, params):
                    if self._incoming_cancelled(seq):
                        self.cancelled += 1
                        cancelled = True
                        log("[engine] входящий синтез отменён по запросу")
                        break
                    if gen != self.gen:
                        # язык/режим сменились — старый перевод не озвучиваем
                        self.cancelled += 1
                        cancelled = True
                        log("[engine] входящий синтез устарел — оборван")
                        break
                    if first_ms is None:
                        first_ms = int((time.time() - t0) * 1000)
                        emit({"event": "metrics", "dir": "in_tts",
                              "tts_first_ms": first_ms, "seq": seq,
                              "queue": self._peer_q.qsize(),
                              "dropped": self.dropped,
                              "cancelled": self.cancelled})
                    self._emit_incoming_chunk(part, seq)
        except TtsCancelled:
            # Отмена во время ожидания защёлки: защёлка НЕ захвачена,
            # release не делается (NA-04), это не ошибка синтеза.
            cancelled = True
            log("[engine] входящий синтез отменён в ожидании TTS")
            self._diag("TTS_SYNTHESIS", "SKIPPED", op_id=op_id,
                       dir="incoming", reason_code="cancelled")
        except Exception as exc:  # noqa: BLE001
            fields = (diag.error_fields(exc) if diag is not None else {})
            log(f"[engine] синтез входящего не удался: "
                f"{type(exc).__name__}: {exc}")
            self._diag("TTS_SYNTHESIS", "FAILED", op_id=op_id,
                       dir="incoming", reason_code="tts_error", **fields)
        else:
            self._diag("TTS_SYNTHESIS",
                       "SKIPPED" if cancelled else "SUCCESS", op_id=op_id,
                       dir="incoming",
                       reason_code="cancelled" if cancelled else "",
                       duration_ms=int((time.time() - t0) * 1000))
        tts_ms = int((time.time() - t0) * 1000)
        total_ms = tts_ms
        if info.get("arrival"):
            # «фраза целиком»: от получения последнего куска речи
            total_ms = int((time.time() - info["arrival"]) * 1000)
        self._log_phrase(dir="in", seq=seq, lang=info.get("lang"),
                         wait_ms=info.get("wait_ms"),
                         asr_ms=info.get("asr_ms"), mt_ms=info.get("mt_ms"),
                         gate_ms=self.lock.wait_ms, first_ms=first_ms,
                         tts_ms=tts_ms, total_ms=total_ms)
        done = {"event": "incoming_done", "seq": seq, "ms": tts_ms}
        if cancelled:
            done["cancelled"] = True
        emit(done)


def main() -> None:
    global LOG_FILE

    for _stream in (sys.stdin, sys.stdout, sys.stderr):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:  # noqa: BLE001
            pass

    cleanup_stale_download_temps()
    engine = Engine()
    # Fallback is mandatory: an Engine double or an older engine may not have
    # the integrated streaming host at all.
    streaming = getattr(engine, "streaming", None)
    reference = ""
    for arg in sys.argv[1:]:
        if arg.startswith("--reference="):
            reference = arg.split("=", 1)[1]
    engine.reference = reference

    # Свой лог: в EXE консоли нет, а stderr может не доехать
    try:
        # Приоритет: каталог от GUI (AURALOOM_LOG_DIR) → папка reference →
        # папка самого движка. Раньше при пустом reference оставался "" и
        # лог уезжал в cwd процесса (в сборке — рядом с tools/).
        log_dir = os.environ.get("AURALOOM_LOG_DIR", "").strip()
        if not log_dir:
            base = os.path.dirname(reference) if reference else ""
            if not base:
                base = os.path.dirname(os.path.abspath(__file__))
            log_dir = os.path.join(base, "logs")
        os.makedirs(log_dir, exist_ok=True)
        LOG_FILE = os.path.join(log_dir, "live_engine.log")
        with open(LOG_FILE, "w", encoding="utf-8") as fh:
            fh.write(f"=== запуск движка {time.strftime('%H:%M:%S')} ===\n")
            fh.write(f"reference={reference}\n")
    except Exception as exc:
        print(f"не удалось создать лог: {exc}", file=sys.stderr, flush=True)

    log(f"[engine] старт: reference={reference}, протокол {PROTOCOL_VERSION}")
    # protocol — чтобы GUI заметил движок от другой сборки и предупредил.
    # env — безопасный снимок тяжёлого стека: GUI не импортирует torch.
    boot_env = diag.collect_engine_env() if diag is not None else {}
    engine._diag_env = boot_env
    emit({"event": "boot", "protocol": PROTOCOL_VERSION,
          "pid": os.getpid(), "run_id": _diag_run_id(),
          "schema": getattr(diag, "SCHEMA_VERSION", 0),
          # Аддитивная возможность: старый GUI поле игнорирует, новый не
          # шлёт ack движку, который его не понимает.
          "ack": 1,
          "env": boot_env})

    # Heartbeat: если IPC-цикл занят долгим инференсом, GUI всё равно
    # знает, что процесс жив. Без него «долго» неотличимо от «завис».
    _heartbeat_stop = threading.Event()

    def _heartbeat_loop() -> None:
        while not _heartbeat_stop.wait(5.0):
            try:
                emit({"event": "heartbeat", "ts": time.time(),
                      "pid": os.getpid(), "run_id": _diag_run_id(),
                      "protocol": PROTOCOL_VERSION})
            except Exception:
                return

    threading.Thread(target=_heartbeat_loop, daemon=True).start()

    def refresh_catalog_job() -> None:
        """Обновить каталог HuggingFace в фоне (сеть, без блокировки IPC)."""
        try:
            import model_discovery
            res = model_discovery.refresh(user_lang=engine.src_lang or "ru")
        except Exception as exc:  # noqa: BLE001
            res = {"ok": False, "found": 0,
                   "error": f"{type(exc).__name__}: {exc}"}
        emit({"event": "catalog_refreshed", **res})
        try:
            emit({"event": "catalog", "models": engine.catalog(),
                  "loaded": engine.loaded})
        except Exception as exc:  # noqa: BLE001
            log(f"[engine] каталог после обновления не собран: {exc}")

    # Приёмник ACK воспроизведения (Stage 3, M1). Живёт в главном цикле:
    # событие обрабатывается O(1), без ответа и без cmd_start/cmd_done.
    ack_inbox = _AckInbox()

    # ---- M3: синтез в одном постоянном рабочем потоке ----------------
    # IPC-цикл остаётся только управлением: он читает stdin непрерывно,
    # пока рабочий синтезирует. Engine не потокобезопасен - весь доступ
    # сериализован engine_lock (тот же RLock держит и воркер входящей
    # озвучки). Один рабочий поток на процесс, не поток на запрос.
    engine_lock = engine.engine_lock
    ENGINE_GUARD_TIMEOUT = 0.05

    def _run_synthesis(job) -> None:
        payload = job.payload
        if job.command == "translate":
            pcm = base64.b64decode(payload.get("pcm", ""))
            seq = payload.get("seq", 0)
            op_id = str(payload.get("op_id") or "") or None
            if streaming is not None and streaming.submit_outgoing(
                    pcm, int(payload.get("sr", SR_ASR)), seq, op_id):
                return
            engine.process_outgoing(
                pcm, int(payload.get("sr", SR_ASR)),
                float(payload.get("floor", 0.0)), seq,
                op_id=op_id,
                capture=payload.get("capture") or {})
        elif job.command == "speak":
            text = payload.get("text", "")
            seq = payload.get("seq", 0)
            if streaming is not None and streaming.submit_speak(
                    text, seq, payload.get("lang")):
                return
            engine.speak(text, seq,
                         lang=payload.get("lang"))

    scheduler = None
    if synth_scheduler is not None:
        scheduler = synth_scheduler.SynthesisScheduler(
            engine, _run_synthesis, emit, log=log, max_queue=8,
            engine_lock=engine_lock)

    # Управляющие команды: не трогают Engine и никогда не ждут синтез.
    _CONTROL_CMDS = {"ping", "ack", "cancel", "stop", "shutdown", "health",
                     "status", "quit"}
    # Транспорт звука собеседника и постановка входящей озвучки в очередь:
    # состояние защищено своими очередями/замками, TTS-модель здесь не
    # трогается - не блокируем их за исходящим синтезом (NA-02).
    _NO_LOCK_CMDS = _CONTROL_CMDS | {"peer", "incoming_speak"}
    _ASYNC_CMDS = ({"translate", "speak"} if scheduler is not None else set())

    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except Exception as exc:
            emit({"event": "error", "message": f"плохой JSON: {exc}"})
            continue
        if not isinstance(msg, dict):
            # Валидный JSON, но не объект (null, [], 42): .get() уронил бы
            # весь IPC-цикл, и движок молча умер бы.
            emit({"event": "error",
                  "message": f"ожидался JSON-объект, пришло: {type(msg).__name__}"})
            continue

        cmd = msg.get("cmd")
        log(f"[engine] команда: {cmd}")
        # Ответ на ping отправляет ИМЕННО этот цикл, а не heartbeat-поток:
        # только так GUI отличает «процесс жив» от «главный цикл завис».
        # cmd_start/cmd_done показывают, какая команда занимает цикл.
        _cmd_t0 = time.time()
        _cmd_id = msg.get("id")
        # ack - частая телеметрия: не засоряем поток cmd_start/cmd_done.
        if cmd not in ("ping", "ack"):
            emit({"event": "cmd_start", "cmd": str(cmd or ""),
                  "id": _cmd_id, "ts": _cmd_t0,
                  "run_id": _diag_run_id()})
        deferred = False
        guarded = False
        try:
            if cmd in _ASYNC_CMDS:
                # Синтез - в рабочий поток. IPC отвечает ПРИЁМОМ сразу и не
                # ждёт завершения: cmd_done придёт от рабочего (фактическое
                # завершение), а не от цикла чтения.
                # arrival_ts - монотонные часы планировщика, не time.time():
                # иначе accepted_ms вычитал бы разные базы.
                job = scheduler.submit(str(cmd), msg, _cmd_id,
                                       arrival_ts=time.monotonic())
                if job is None:
                    busy = {"event": "busy", "cmd": str(cmd), "id": _cmd_id,
                            "reason": "synthesis_queue_full",
                            "ts": time.time()}
                    if msg.get("seq") is not None:
                        busy["seq"] = msg.get("seq")
                    emit(busy)
                else:
                    deferred = True
                    emit({"event": "cmd_accepted", "cmd": str(cmd),
                          "id": _cmd_id, "job_id": job.job_id,
                          "queue_depth": scheduler.status()["queue_depth"],
                          "ts": time.time()})
                continue
            if cmd == "cancel":
                if msg.get("incoming"):
                    # Только входящая озвучка: исходящие задания не трогаем.
                    ids = engine.cancel_incoming(all_pending=True)
                    if streaming is not None:
                        streaming.cancel_incoming(
                            all_pending=True, reason="stopped")
                else:
                    ids = scheduler.cancel(
                        job_id=msg.get("job_id"), seq=msg.get("seq"),
                        op_id=msg.get("op_id"), all_jobs=bool(msg.get("all")),
                        reason=str(msg.get("reason") or "cancel"))
                    if streaming is not None:
                        try:
                            streaming.cancel_outgoing(
                                seq=(None if msg.get("seq") is None
                                     else int(msg["seq"])),
                                op_id=msg.get("op_id"),
                                all_pending=bool(msg.get("all")),
                                reason=str(msg.get("reason") or "cancel"))
                        except Exception as exc:  # noqa: BLE001
                            log(f"[stream] cancel outgoing: {exc}")
                    try:
                        if msg.get("seq") is not None:
                            # Точная отмена по seq: только эта входящая фраза.
                            engine.cancel_incoming(seqs=[int(msg["seq"])])
                            if streaming is not None:
                                streaming.cancel_incoming(
                                    seq=int(msg["seq"]),
                                    reason=str(msg.get("reason") or "cancel"))
                        elif msg.get("all"):
                            engine.cancel_incoming(all_pending=True)
                            if streaming is not None:
                                streaming.cancel_incoming(
                                    all_pending=True,
                                    reason=str(msg.get("reason") or "cancel"))
                    except Exception as exc:  # noqa: BLE001
                        # Отмена исходящих уже выполнена; сбой отмены
                        # входящих не должен съедать cancel_receipt, но и
                        # молчать о нём нельзя.
                        log(f"[engine] отмена входящей: "
                            f"{type(exc).__name__}: {exc}")
                emit({"event": "cancel_receipt", "id": _cmd_id,
                      "targets": ids, "ts": time.time()})
                continue
            if cmd == "stop":
                ids = scheduler.stop_all("stop")
                if streaming is not None:
                    streaming.cancel_outgoing(all_pending=True,
                                                     reason="stopped")
                    streaming.cancel_incoming(all_pending=True,
                                                     reason="stopped")
                # Все ожидающие и текущая входящая фраза: реальный источник
                # identity - _incoming_jobs/_incoming_active_seq (NA-03).
                try:
                    engine.cancel_incoming(all_pending=True)
                except Exception as exc:  # noqa: BLE001
                    log(f"[engine] stop: отмена входящей: "
                        f"{type(exc).__name__}: {exc}")
                emit({"event": "stop_receipt", "id": _cmd_id,
                      "targets": ids, "ts": time.time()})
                continue
            if cmd == "shutdown":
                ids = scheduler.stop_all("shutdown")
                emit({"event": "shutdown_receipt", "id": _cmd_id,
                      "targets": ids, "ts": time.time()})
                break
            if cmd in ("health", "status"):
                streaming_state = (
                    streaming.snapshot() if streaming is not None
                    else {"enabled": False,
                          "error": getattr(engine, "_streaming_error", "")})
                emit({"event": str(cmd), "id": _cmd_id, "ts": time.time(),
                      "scheduler": (scheduler.status()
                                    if scheduler is not None else None),
                      "streaming": streaming_state,
                      "stream_component": dict(_STREAM_COMPONENT),
                      "ack": {"accepted": ack_inbox.accepted,
                              "rejected": ack_inbox.rejected,
                              "duplicates": ack_inbox.duplicates,
                              "overflow": ack_inbox.overflow}})
                continue
            if cmd not in _NO_LOCK_CMDS:
                # Всё, что трогает Engine, сериализовано с синтезом.
                guarded = engine_lock.acquire(timeout=ENGINE_GUARD_TIMEOUT)
                if not guarded:
                    # Перегрузка: явный busy, команда не выполняется молча.
                    busy = {"event": "busy", "cmd": str(cmd), "id": _cmd_id,
                            "reason": "engine_serialized",
                            "ts": time.time()}
                    if msg.get("seq") is not None:
                        busy["seq"] = msg.get("seq")
                    emit(busy)
                    continue
            if cmd == "ping":
                emit({"event": "pong", "id": _cmd_id, "ts": time.time(),
                      "echo_ts": msg.get("ts"), "run_id": _diag_run_id(),
                      "protocol": PROTOCOL_VERSION})
            elif cmd == "ack":
                # Обратная связь от playback owner (GUI): только факты
                # потребителя. Без ответа: телеметрия не управляет синтезом.
                ack_inbox.apply(msg)
            elif cmd == "load":
                t0 = time.time()
                try:
                    engine.load(reference)
                except ModelsMissingError as exc:
                    # Процесс остаётся живым: Model Manager должен работать
                    # и на пустом профиле, где качать только предстоит.
                    emit({"event": "models_missing",
                          "missing": exc.missing})
                    log(f"[engine] инференс не запущен: {exc}")
                    continue
                emit({"event": "ready", "load_ms": int((time.time() - t0) * 1000),
                      "asr_ms": engine.load_ms})
            elif cmd == "reference":
                ok = engine.set_reference(msg.get("path", ""))
                emit({"event": "reference", "ok": bool(ok),
                      "path": msg.get("path", "")})
            elif cmd == "speak":
                engine.speak(msg.get("text", ""), msg.get("seq", 0),
                             lang=msg.get("lang"))
            elif cmd == "lang":
                # язык перевода: es / en / ow (олдвест) / it
                code = engine.set_lang(msg.get("code", "es"))
                emit({"event": "lang", "code": code,
                      "title": _lang_info(code)["title"]})
            elif cmd == "peer_lang":
                # язык чужой речи: auto или конкретный
                code = engine.set_peer_lang(msg.get("code", "auto"))
                emit({"event": "peer_lang", "code": code})
            elif cmd == "incoming_lang":
                # язык, на который переводится и озвучивается входящая речь
                code = engine.set_incoming_lang(msg.get("code", "ru"))
                emit({"event": "incoming_lang", "code": code})
            elif cmd == "set_auto_download":
                # автоскачивание пакетов (по умолчанию выключено)
                engine.auto_download = bool(msg.get("on", False))
                log(f"[engine] автоскачивание пакетов: "
                    f"{'вкл' if engine.auto_download else 'выкл'}")
                emit({"event": "auto_download", "on": engine.auto_download})
            elif cmd == "src_lang":
                # язык пользователя (источник исходящего перевода)
                code = engine.set_src_lang(msg.get("code", "ru"))
                emit({"event": "src_lang", "code": code})
            elif cmd == "models":
                # что реально установлено (ASR/TTS/MT) — для интерфейса
                emit({"event": "models", **engine.models_info()})
            elif cmd == "catalog":
                # каталог моделей с состоянием установки/загрузки
                emit({"event": "catalog", "models": engine.catalog(),
                      "loaded": engine.loaded})
            elif cmd == "refresh_catalog":
                # обновляемый список с HuggingFace (размеры, железо)
                threading.Thread(target=refresh_catalog_job,
                                 daemon=True).start()
            elif cmd == "model_download":
                ids = [r for r in (msg.get("models")
                                   or [msg.get("id", "")]) if r]
                # В каталоге id — движок/запись, а скачивать нужно repo
                # (у Qwen ещё и отдельный токенизатор).
                repos: list[str] = []
                for ident in ids:
                    item = mreg.model_by_id(ident) if mreg else None
                    if item:
                        repos.append(item["repo"])
                        repos.extend(item.get("extra_repos") or [])
                    else:
                        repos.append(ident)
                repos = list(dict.fromkeys(repos))
                req = msg.get("request") or msg.get("id") or ",".join(repos)
                threading.Thread(
                    target=engine.download_repos,
                    args=(repos, req, msg.get("label", "")),
                    kwargs={"reinstall": bool(msg.get("reinstall", False))},
                    daemon=True).start()
            elif cmd == "model_cancel":
                engine.cancel_download(msg.get("request", ""))
            elif cmd == "model_remove":
                res = engine.remove_model(msg.get("id", ""))
                emit({"event": "model_removed", **res})
            elif cmd == "model_verify":
                res = engine.verify_repo(msg.get("id", ""))
                emit({"event": "verify", **res})
            elif cmd == "model_select":
                res = engine.select_model(msg.get("kind", ""),
                                          msg.get("id", ""))
                emit({"event": "model_selected", **res})
            elif cmd == "packs":
                emit({"event": "packs", "packs": engine.packs(),
                      "user_lang": engine.src_lang})
            elif cmd == "pack_install":
                threading.Thread(
                    target=engine.pack_install,
                    args=(msg.get("code", ""), msg.get("request", "")),
                    daemon=True).start()
            elif cmd == "pack_remove":
                engine.pack_remove(msg.get("code", ""))
            elif cmd == "pack_verify":
                code = msg.get("code", "")
                pack = next((p for p in engine.packs()
                             if p["code"] == code), None)
                bad = []
                for m in (pack or {}).get("models", []):
                    chk = engine.verify_repo(m["id"])
                    if not chk["ok"]:
                        bad.append({"id": m["id"], "missing": chk["missing"]})
                emit({"event": "pack_verify", "code": code,
                      "ok": not bad, "problems": bad})
            elif cmd == "models_load":
                try:
                    engine.load(engine.reference or reference)
                except ModelsMissingError as exc:
                    emit({"event": "models_missing",
                          "missing": exc.missing})
                    log(f"[engine] модели не загружены: {exc}")
                    continue
                emit({"event": "ready", "asr_ms": engine.load_ms})
            elif cmd == "models_unload":
                engine.unload_models()
                emit({"event": "unloaded", "rss_mb": round(_rss_mb(), 1)})
            elif cmd == "set_asr":
                # переключение модели распознавания (только установленной)
                name = engine.set_asr(msg.get("name", ""))
                engine._bump_gen(f"ручной выбор ASR {name}")
                emit({"event": "asr", "name": name})
            elif cmd == "set_tts":
                # Переключение TTS в один клик: тяжёлое — в отдельном
                # потоке, чтобы IPC не блокировался на 10–20 с.
                # mode: full | prefix (prefix only if the backend really has it).
                # cmd_done отправляет РАБОЧИЙ в конце: иначе GUI считал
                # команду завершённой сразу и мог решить, что цикл завис.
                _target = msg.get(
                    "id", getattr(policy, "DEFAULT_ENGINE", "zonos3-mini"))
                _mode = msg.get("mode")
                _cid = _cmd_id
                _t0 = _cmd_t0

                def _switch_worker(target=_target, mode=_mode, cid=_cid,
                                   t0=_t0):
                    try:
                        engine.switch_tts(target, mode)
                    finally:
                        emit({"event": "cmd_done", "cmd": "set_tts",
                              "id": cid, "ts": time.time(),
                              "duration_ms": int((time.time() - t0) * 1000),
                              "run_id": _diag_run_id()})

                threading.Thread(target=_switch_worker, daemon=True).start()
                deferred = True
            elif cmd == "tts_status":
                emit({"event": "tts_state", "engine": engine.tts_engine,
                      "title": tts_backends.engine_spec(
                          engine.tts_engine)["title"],
                      "state": engine.tts_state,
                      "mode": getattr(engine, "tts_stream_mode", "full"),
                      "modes": (list(engine.tts_backend.stream_modes())
                                if engine.tts_backend is not None
                                and hasattr(engine.tts_backend, "stream_modes")
                                else ["full"]),
                      "error": engine.tts_error})
            elif cmd == "profiles":
                # Read-only: каталог профилей, реальная машина, что активно.
                emit({"event": "hardware_profile",
                      **engine.hardware_profiles()})
            elif cmd == "set_profile":
                # Применение профиля может включать смену TTS (10-20 с):
                # в отдельном потоке, cmd_done - по факту завершения.
                _profile = str(msg.get("id") or "auto")
                _cid = _cmd_id
                _t0 = _cmd_t0

                def _profile_worker(profile=_profile, cid=_cid, t0=_t0):
                    try:
                        engine.apply_hardware_profile(profile)
                    finally:
                        emit({"event": "cmd_done", "cmd": "set_profile",
                              "id": cid, "ts": time.time(),
                              "duration_ms": int((time.time() - t0) * 1000),
                              "run_id": _diag_run_id()})

                threading.Thread(target=_profile_worker, daemon=True).start()
                deferred = True
            elif cmd == "mode":
                # режим Fast / Balanced / Quality / Manual
                engine.set_mode(msg.get("code", "balanced"))
            elif cmd == "stats":
                # диагностика: RAM/VRAM/очереди/счётчики
                emit({"event": "stats", **engine.stats()})
            elif cmd == "peer":
                # фрагмент звука игры -> разбор речи игроков
                pcm = base64.b64decode(msg.get("pcm", ""))
                phrase = msg.get("phrase")
                engine.push_peer_pcm(
                    pcm, int(msg.get("sr", SR_ASR)),
                    bool(msg.get("partial")), bool(msg.get("last", True)),
                    None if phrase is None else int(phrase))
            elif cmd == "liveliness":
                # уровень живости от пользователя (0 — ровно, 3 — максимум)
                engine.liveliness = max(0, min(3, int(msg.get("level", 2))))
                log(f"[engine] живость: {engine.liveliness}")
            elif cmd == "translate":
                # аудио -> ASR (RU) -> перевод (ES) -> TTS (ES);
                # вся фраза — одна диагностическая операция (op_id),
                # созданная в GUI при нажатии PTT.
                pcm = base64.b64decode(msg.get("pcm", ""))
                engine.process_outgoing(
                    pcm, int(msg.get("sr", SR_ASR)),
                    float(msg.get("floor", 0.0)), msg.get("seq", 0),
                    op_id=str(msg.get("op_id") or "") or None,
                    capture=msg.get("capture") or {})
            elif cmd == "incoming_speak":
                # Входящий перевод: синтез на выбранном языке в наушники.
                engine.speak_incoming(msg.get("text", ""), msg.get("seq", 0),
                                      msg.get("voice_profile"),
                                      msg.get("lang"),
                                      str(msg.get("op_id") or ""))
            elif cmd == "quit":
                # Отмена не должна ждать синтез: сигнал ставится сразу.
                if scheduler is not None:
                    scheduler.stop_all("quit")
                break
            elif cmd == "unload":
                # Явная выгрузка моделей БЕЗ завершения процесса.
                # Раньше при «Остановить модель» процесс просто убивался, и
                # Windows освобождала память с задержкой — 5+ ГБ оставались
                # занятыми. Теперь движок чистит ссылки и вызывает gc.
                engine.unload_models()
                emit({"event": "unloaded",
                      "rss_mb": round(_rss_mb(), 1)})
            else:
                emit({"event": "error", "scope": "command",
                      "message": f"неизвестная команда: {cmd}"})
        except Exception as exc:  # noqa: BLE001
            import traceback
            emit({"event": "error", "message": f"{type(exc).__name__}: {exc}",
                  "traceback": traceback.format_exc()})
            log(traceback.format_exc())
        finally:
            if guarded:
                engine_lock.release()
            # Для асинхронного синтеза cmd_done отправляет РАБОЧИЙ в момент
            # фактического завершения; цикл не должен опережать его.
            if cmd not in ("ping", "ack") and not deferred:
                emit({"event": "cmd_done", "cmd": str(cmd or ""),
                      "id": _cmd_id, "ts": time.time(),
                      "duration_ms": int((time.time() - _cmd_t0) * 1000),
                      "run_id": _diag_run_id()})
    if scheduler is not None:
        scheduler.shutdown(2.0)
    if getattr(engine, "streaming", None) is not None:
        try:
            streaming.stop()
        except Exception as exc:  # noqa: BLE001 - shutdown must complete
            log(f"[stream] stop failed: {type(exc).__name__}: {exc}")
    _heartbeat_stop.set()
    log("[engine] завершение")


if __name__ == "__main__":
    main()
