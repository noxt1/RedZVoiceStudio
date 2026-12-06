"""Единая диагностика Auraloom: события, буфер, снимок и ZIP-отчёт.

Модуль общий для GUI и движка (`tools/`), поэтому не импортирует ни Qt, ни
torch на уровне модуля: тяжёлые сведения об окружении собираются только по
запросу и в try/except.

Правила:
  * события хранятся в памяти кольцевым буфером, файловый ввод-вывод в
    аудиотракт не добавляется;
  * тексты фраз, аудио, токены и пути пользователя в отчёт не попадают —
    только длины, статусы и очищенные сообщения;
  * ошибка самой диагностики никогда не поднимается в вызывающий код.
"""

from __future__ import annotations

import json
import os
import platform
import re
import threading
import time
import traceback
import uuid
import zipfile

SCHEMA_VERSION = 2
REPORT_SCHEMA_VERSION = 2
WINDOW_SECONDS = 300.0
MAX_EVENTS = 4000
MAX_EVENT_BYTES = 8 * 1024 * 1024
MAX_FIELD_CHARS = 600
MAX_LOG_BYTES = 2 * 1024 * 1024

STAGES = (
    "AUDIO_CAPTURE", "ASR", "MT_LOAD", "MT_VALIDATION", "MT_INFERENCE",
    "TTS_LOAD", "TTS_WARMUP", "TTS_SYNTHESIS", "AUDIO_OUTPUT", "IPC",
)
STATUSES = ("RUNNING", "SUCCESS", "FAILED", "SKIPPED", "NOT_REACHED",
            "UNKNOWN")

# Поля, содержимое которых в отчёт не попадает никогда: только длина.
TEXT_FIELDS = ("text", "ru", "es", "src", "transcript", "translation",
               "phrase_text", "message_text", "error", "traceback")

# Строгий allow-list: в отчёт попадают только эти ключи события и только
# с проверенным типом. Всё остальное отбрасывается целиком — включая
# вложенные словари и списки, через которые можно протащить текст.
_NUMERIC_FIELDS = {
    "attempt", "bytes", "chars", "audio_chars", "out_chars",
    "duration_ms", "load_ms", "warmup_ms", "silent_ms", "total_ms",
    "frames", "sr", "rms", "peak", "speech_s", "segments",
    "failed_segments", "cache_keys", "path_len", "exit_code",
    "protocol", "schema", "seq", "queue", "dropped", "size",
    "errno", "pid", "chain_length", "element_index",
}
_BOOL_FIELDS = {"busy", "continuous", "ducked", "hold", "hold_tail",
                "bridge_pending", "playback", "partial",
                "tokenizer_is_bool", "model_is_bool"}
_ID_FIELDS = {"op_id", "run_id", "engine_run_id", "chain_key", "id"}
_ENUM_FIELDS = {
    "stage": STAGES,
    "last_stage": STAGES,
    "status": STATUSES,
    "dir": ("incoming", "outgoing"),
    "route": ("bridge", "playback", "monitor"),
    "gate": ("open", "closed"),
    "mode": ("fast", "balanced", "quality", "manual"),
    "state": ("RUNNING", "LOADING", "READY", "STOPPED", "EXITED",
              "CRASHED", "UNKNOWN"),
}
_TOKEN_FIELDS = {"reason_code", "error_class", "engine", "event",
                 "chain_problem", "lang_from", "lang_to",
                 # типы объектов цепочки MT и служебные коды загрузки:
                 # только имена классов и короткие коды, без данных.
                 "tokenizer_type", "model_type", "chain_reason",
                 "load_op", "cache_entry"}
_TOKEN_RE = re.compile(r"^[A-Za-z0-9_.:\-]{1,80}$")
_LANG_RE = re.compile(r"^[a-z]{2,8}$")
_SECRET_PATTERNS = (
    re.compile(r"\bsk-[A-Za-z0-9_\-]{16,}"),
    re.compile(r"\bhf_[A-Za-z0-9]{16,}"),
    re.compile(r"\bghp_[A-Za-z0-9]{20,}"),
    re.compile(r"(?i)\b(bearer|token|api[_\-]?key|secret|password)\b"
               r"\s*[=:]\s*\S+"),
)
_WIN_HOME = re.compile(r"(?i)\b[A-Z]:[\\/]+Users[\\/]+[^\s\"']+")
_WIN_PATH = re.compile(r"(?i)\b[A-Z]:[\\/](?:[^\\\s\"']+[\\/])*[^\\\s\"']*")
_POSIX_HOME = re.compile(r"/(?:home|Users)/[^/\s\"']+")
_EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.]+\b")


def run_id() -> str:
    """Идентификатор запуска процесса (без имени пользователя и хоста)."""
    return uuid.uuid4().hex[:12]


def new_op_id(direction: str) -> str:
    direction = "in" if direction == "incoming" else "out"
    return f"{direction}-{int(time.time() * 1000) % 100000000:08d}-" \
           f"{uuid.uuid4().hex[:4]}"


def _strip_secrets(text: str) -> str:
    for pattern in _SECRET_PATTERNS:
        text = pattern.sub("<секрет удалён>", text)
    return text


def redact_text(value, workspace: str = "", limit: int = MAX_FIELD_CHARS):
    """Очистить строку от путей пользователя, секретов и почты."""
    try:
        text = str(value)
    except Exception:
        return "<нечитаемо>"
    text = _strip_secrets(text)
    text = _WIN_HOME.sub("<путь пользователя>", text)
    if workspace:
        for variant in {workspace, workspace.replace("\\", "/")}:
            if variant:
                text = text.replace(variant, "<workspace>")
    text = _WIN_PATH.sub("<путь>", text)
    text = _POSIX_HOME.sub("<путь пользователя>", text)
    text = _EMAIL.sub("<почта>", text)
    if len(text) > limit:
        text = text[:limit] + f"… (+{len(text) - limit} символов)"
    return text


_TB_FRAME = re.compile(
    r'File "([^"]+)", line (\d+)(?:, in (\S+))?')
_TB_MAX_FRAMES = 12


def _tb_frames(value) -> list:
    """Кадры traceback как структура: файл, строка, функция.

    Текст исключения в диагностику не попадает: в нём бывает речь и пути
    пользователя (это закреплено тестом test_privacy_allowlist). Но место
    в коде нужно — без него от отказа остаётся только длина. Поэтому
    каталоги выбрасываются, а имя файла, номер строки и функция остаются.
    """
    try:
        text = str(value)
    except Exception:
        return []
    frames = []
    for name, line, func in _TB_FRAME.findall(text)[-_TB_MAX_FRAMES:]:
        base = name.replace(chr(92), "/").split("/")[-1]
        try:
            number = int(line)
        except Exception:
            continue
        frames.append({"file": base, "line": number,
                      "func": (func or "")[:60]})
    return frames


def _chars(value) -> dict:
    try:
        return {"chars": len(str(value))}
    except Exception:
        return {"chars": 0}


def _safe_value(key: str, value, workspace: str,
                include_device_names: bool = False):
    """Значение только для известного ключа; иначе — None (поле выкинут).

    Никакой рекурсии по произвольным словарям/спискам: вложенная строка
    не должна попасть в отчёт обходным путём.
    """
    if key == "ts":
        try:
            return round(float(value), 3)
        except Exception:
            return None
    if key == "traceback":
        # Текст traceback не сохраняем (в нём бывают речь и пути), но
        # сохраняем кадры: файл, строка, функция — по ним видно место.
        return {"chars": len(str(value)), "frames": _tb_frames(value)}
    if key == "traceback_frames":
        # Кадры из СЫРОГО traceback: redact_text заменил бы путь целиком и
        # имя файла потерялось бы. Оставляем только basename, строку и
        # функцию — ни каталогов, ни текста исключения.
        if not isinstance(value, (list, tuple)):
            return None
        frames = []
        for item in list(value)[-_TB_MAX_FRAMES:]:
            if not isinstance(item, dict):
                continue
            name = str(item.get("file") or "").replace("\\", "/")
            base = name.split("/")[-1][:80]
            try:
                line = int(item.get("line"))
            except Exception:
                continue
            func = str(item.get("func") or "")[:60]
            if not base or line < 0:
                continue
            frames.append({"file": base, "line": line, "func": func})
        return frames or None
    if key in TEXT_FIELDS or key.endswith("_text"):
        # Тексты фраз и переводов — только длина, никогда содержимое.
        return _chars(value)
    if key in _NUMERIC_FIELDS:
        if isinstance(value, bool) or value is None:
            return None
        if isinstance(value, (int, float)):
            try:
                return (round(float(value), 3)
                        if isinstance(value, float) else int(value))
            except Exception:
                return None
        return None
    if key in _BOOL_FIELDS:
        return bool(value) if isinstance(value, (bool, int)) else None
    if key in _ID_FIELDS:
        text = str(value) if isinstance(value, (str, int)) else ""
        return text if _TOKEN_RE.match(text) else None
    if key in _ENUM_FIELDS:
        text = str(value)
        return text if text in _ENUM_FIELDS[key] else None
    if key in _TOKEN_FIELDS:
        text = str(value) if isinstance(value, (str, int)) else ""
        if key in ("lang_from", "lang_to"):
            return text if _LANG_RE.match(text) else None
        return text if _TOKEN_RE.match(text) else None
    if key in ("device", "device_name", "input_device", "output_device"):
        if not include_device_names:
            return None
        text = str(value) if isinstance(value, str) else ""
        return redact_text(text, workspace) if text else None
    return None


class RingBuffer:
    """Потокобезопасный буфер последних событий с ограничением по памяти."""

    def __init__(self, window: float = WINDOW_SECONDS,
                 max_events: int = MAX_EVENTS,
                 max_bytes: int = MAX_EVENT_BYTES) -> None:
        self.window = float(window)
        self.max_events = int(max_events)
        self.max_bytes = int(max_bytes)
        self._events: list[dict] = []
        self._bytes = 0
        self._dropped = 0
        self._lock = threading.Lock()

    def add(self, event: dict) -> None:
        try:
            item = dict(event)
            item.setdefault("ts", time.time())
            raw = len(json.dumps(item, ensure_ascii=False, default=str))
            with self._lock:
                now = time.time()
                cutoff = now - self.window
                while self._events and (self._events[0].get("ts", now) < cutoff):
                    old = self._events.pop(0)
                    self._bytes -= old.get("_bytes", 0)
                item["_bytes"] = raw
                self._events.append(item)
                self._bytes += raw
                while self._events and (len(self._events) > self.max_events
                                        or self._bytes > self.max_bytes):
                    old = self._events.pop(0)
                    self._bytes -= old.get("_bytes", 0)
                    self._dropped += 1
        except Exception:
            return

    def snapshot(self) -> list[dict]:
        with self._lock:
            return [dict(e) for e in self._events]

    def dropped(self) -> int:
        with self._lock:
            return self._dropped

    def clear(self) -> None:
        with self._lock:
            self._events.clear()
            self._bytes = 0


def _event_bytes(event: dict) -> int:
    try:
        return len(json.dumps(event, ensure_ascii=False, default=str))
    except Exception:
        return 0


def sanitize_event(event: dict, workspace: str = "",
                   include_device_names: bool = False) -> dict:
    """Событие по allow-list: неизвестные поля отбрасываются."""
    out = {}
    if not isinstance(event, dict):
        return out
    for key, value in event.items():
        if not isinstance(key, str) or key == "_bytes":
            continue
        safe = _safe_value(key, value, workspace, include_device_names)
        if safe is not None:
            out[key] = safe
    return out


def summarize(events: list[dict]) -> dict:
    """Сводка по последней операции: этапы, отказ, восстановление."""
    ops: dict[str, list[dict]] = {}
    for event in events:
        op = str(event.get("op_id") or "")
        # События без op_id (например, загрузка модели при старте движка)
        # тоже должны учитываться как полноценные диагностические события,
        # иначе MT_LOAD FAILED превращается в «недостаточно данных».
        ops.setdefault(op, []).append(event)
    if not ops:
        return {"op_id": "", "direction": "", "stages": [],
                "incident": None, "status": "UNKNOWN"}
    failed = [(max(e.get("ts", 0) for e in items), op)
              for op, items in ops.items()
              if any(e.get("status") == "FAILED" for e in items)]
    op_id = (max(failed)[1] if failed
             else max((max(e.get("ts", 0) for e in items), op)
                      for op, items in ops.items())[1])
    items = sorted(ops[op_id], key=lambda e: e.get("ts", 0))
    by_stage = {}
    for event in items:
        stage = str(event.get("stage") or "")
        if not stage:
            continue
        prev = by_stage.get(stage)
        # Последнее событие этапа важнее раннего RUNNING, но FAILED не
        # затирается поздним повтором: отчёт должен помнить отказ.
        if prev is None or prev.get("status") != "FAILED":
            by_stage[stage] = event
    failure = next((e for e in reversed(items)
                    if e.get("status") == "FAILED"), None)
    failed_stage = str((failure or {}).get("stage") or "")
    last_success = ""
    stages = []
    for index, stage in enumerate(STAGES):
        event = by_stage.get(stage)
        if event is None:
            if failed_stage and index > STAGES.index(failed_stage):
                status = "NOT_REACHED"
            else:
                status = "UNKNOWN"
            duration = None
            reason = ""
        else:
            status = str(event.get("status") or "UNKNOWN")
            duration = event.get("duration_ms")
            reason = str(event.get("reason_code") or "")
            if status == "SUCCESS":
                last_success = stage
        stages.append({"stage": stage, "status": status,
                       "duration_ms": duration, "reason_code": reason,
                       "attempts": int((event or {}).get("attempt") or 0)})
    recovery = [e for e in items if e.get("status") == "RETRY"
                or e.get("reason_code") == "reload"]
    return {
        "op_id": op_id,
        "direction": str(items[0].get("dir") or ""),
        "stages": stages,
        "incident": ({
            "stage": failed_stage,
            "error_class": str(failure.get("error_class") or ""),
            "reason_code": str(failure.get("reason_code") or ""),
            "error_chars": int((failure.get("error") or {}).get("chars", 0)
                               if isinstance(failure.get("error"), dict)
                               else 0),
            "traceback_chars": int(
                (failure.get("traceback") or {}).get("chars", 0)
                if isinstance(failure.get("traceback"), dict) else 0),
            # Место отказа в коде: файл, строка, функция. Без текста
            # исключения — там бывают речь и пути пользователя.
            "traceback_frames": ((
                failure.get("traceback_frames")
                if isinstance(failure.get("traceback_frames"), list)
                else (failure.get("traceback") or {}).get("frames")
                if isinstance(failure.get("traceback"), dict) else [])
                or [])[-_TB_MAX_FRAMES:],
            "errno": failure.get("errno"),
        } if failure else None),
        "last_successful_stage": last_success,
        "recovery_attempts": len(recovery),
        "status": "FAILED" if failure else "SUCCESS",
    }


def _text_summary(events: list[dict]) -> dict:
    return {"events": len(events),
            "ops": len({e.get("op_id") for e in events if e.get("op_id")}),
            "failed_events": sum(1 for e in events
                                 if e.get("status") == "FAILED")}


def _dist(name: str) -> str:
    try:
        import importlib.metadata as md
        return md.version(name)
    except Exception:
        return ""


def _ram_gb() -> float:
    try:
        import ctypes

        class MemoryStatus(ctypes.Structure):
            _fields_ = [("length", ctypes.c_ulong),
                        ("memory_load", ctypes.c_ulong),
                        ("total", ctypes.c_ulonglong),
                        ("available", ctypes.c_ulonglong),
                        ("total_page_file", ctypes.c_ulonglong),
                        ("available_page_file", ctypes.c_ulonglong),
                        ("total_virtual", ctypes.c_ulonglong),
                        ("available_virtual", ctypes.c_ulonglong),
                        ("available_extended", ctypes.c_ulonglong)]

        status = MemoryStatus()
        status.length = ctypes.sizeof(MemoryStatus)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status))
        return round(status.total / (1024 ** 3), 2)
    except Exception:
        return 0.0


def _nvidia() -> dict:
    """Версия драйвера NVIDIA: отдельный процесс с коротким таймаутом."""
    import shutil
    import subprocess
    exe = shutil.which("nvidia-smi")
    if not exe:
        return {}
    try:
        out = subprocess.run(
            [exe, "--query-gpu=name,driver_version,memory.total",
             "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=5,
            encoding="utf-8", errors="replace")
        first = (out.stdout or "").strip().splitlines()[:1]
        if not first:
            return {}
        parts = [p.strip() for p in first[0].split(",")]
        return {"gpu": parts[0] if parts else "",
                "driver": parts[1] if len(parts) > 1 else "",
                "vram_mb": parts[2] if len(parts) > 2 else ""}
    except Exception:
        return {}


def collect_engine_env() -> dict:
    """Тяжёлый стек движка. Вызывается один раз при старте и по запросу."""
    info = {"python": platform.python_version()}
    for label, module in (("torch", "torch"),
                          ("transformers", "transformers"),
                          ("faster_whisper", "faster_whisper")):
        try:
            mod = __import__(module)
            info[label] = str(getattr(mod, "__version__", "")) or _dist(module)
        except Exception:
            info[label] = ""
    try:
        import torch
        info["cuda_available"] = bool(torch.cuda.is_available())
        if torch.cuda.is_available():
            info["cuda"] = str(torch.version.cuda or "")
            info["gpu"] = torch.cuda.get_device_name(0)
            props = torch.cuda.get_device_properties(0)
            info["vram_mb"] = int(props.total_memory / (1024 * 1024))
    except Exception:
        pass
    return info


def collect_environment(app_version: str = "", build_id: str = "",
                        config: dict | None = None,
                        engine_env: dict | None = None) -> dict:
    """Безопасный снимок окружения: без имени пользователя и его путей."""
    env = {
        "schema": SCHEMA_VERSION,
        "generated": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "app": {
            "version": app_version,
            "build_id": build_id,
            "python": platform.python_version(),
            "pyside6": _dist("PySide6"),
        },
        "engine": dict(engine_env or {}),
        "os": {
            "system": platform.system(),
            "release": platform.release(),
            "version": platform.version(),
            "build": platform.version().split(".")[-1]
            if platform.version() else "",
            "architecture": platform.machine(),
        },
        "hardware": {
            "cpu": platform.processor() or platform.machine(),
            "cpu_count": os.cpu_count() or 0,
            "ram_gb": _ram_gb(),
            "nvidia": _nvidia(),
        },
        "config": dict(config or {}),
    }
    return env


_CONFIG_BOOL = ("outgoing_enabled", "incoming_enabled", "bridge_running",
                "mt_loaded", "include_device_names")
_CONFIG_INT = ("sample_rate_capture", "sample_rate_tts")
_CONFIG_TOKEN = ("mode", "ptt_or_continuous", "audio_route", "selected_asr",
                 "selected_tts", "selected_mt_lang")


def _safe_config(config: dict, include_device_names: bool) -> dict:
    """Конфигурация отчёта: только известные ключи и безопасные типы."""
    out: dict = {}
    if not isinstance(config, dict):
        return out
    for key in _CONFIG_BOOL:
        if key in config:
            out[key] = bool(config.get(key))
    for key in _CONFIG_INT:
        value = config.get(key)
        if isinstance(value, int) and not isinstance(value, bool):
            out[key] = value
    for key in _CONFIG_TOKEN:
        value = config.get(key)
        if isinstance(value, str) and _TOKEN_RE.match(value):
            out[key] = value
    if isinstance(config.get("engine_state"), str):
        out["engine_state"] = _chars(config["engine_state"])
    if include_device_names:
        for key in ("input_device", "output_device"):
            value = config.get(key)
            if isinstance(value, str) and value:
                out[key] = redact_text(value)
    return out


_ENV_APP = ("version", "build_id", "python", "pyside6")
_ENV_ENGINE = ("python", "torch", "transformers", "faster_whisper",
               "cuda_available", "cuda", "gpu", "vram_mb")
_ENV_OS = ("system", "release", "version", "build", "architecture")
_ENV_HARDWARE = ("cpu", "cpu_count", "ram_gb")
_ENV_NVIDIA = ("gpu", "driver", "vram_mb")
_ENV_PROCESS = ("state", "exit_code", "last_heartbeat", "protocol",
                "engine_run_id", "loop_state", "last_pong", "active_cmd")


def _pick(source, allowed) -> dict:
    out = {}
    if not isinstance(source, dict):
        return out
    for key in allowed:
        value = source.get(key)
        if isinstance(value, (str, int, float, bool)) or value is None:
            out[key] = value
    return out


def _safe_environment(environment: dict,
                      include_device_names: bool = False) -> dict:
    """Окружение по allow-list: без произвольных вложенных словарей."""
    environment = environment if isinstance(environment, dict) else {}
    env = {
        "schema": SCHEMA_VERSION,
        "generated": str(environment.get("generated") or ""),
        "app": _pick(environment.get("app"), _ENV_APP),
        "engine": _pick(environment.get("engine"), _ENV_ENGINE),
        "os": _pick(environment.get("os"), _ENV_OS),
        "hardware": _pick(environment.get("hardware"), _ENV_HARDWARE),
        "config": _safe_config(environment.get("config") or {},
                               include_device_names),
        "process": _pick(environment.get("process"), _ENV_PROCESS),
    }
    nvidia = _pick((environment.get("hardware") or {}).get("nvidia")
                   if isinstance(environment.get("hardware"), dict) else {},
                   _ENV_NVIDIA)
    if nvidia:
        env["hardware"]["nvidia"] = nvidia
    if environment.get("_dropped") is not None:
        try:
            env["_dropped"] = int(environment.get("_dropped"))
        except Exception:
            pass
    return env


def read_log_tail(path: str, limit: int = MAX_LOG_BYTES,
                  workspace: str = "") -> str:
    try:
        if not path or not os.path.isfile(path):
            return ""
        size = os.path.getsize(path)
        with open(path, "rb") as fh:
            if size > limit:
                fh.seek(-limit, os.SEEK_END)
            data = fh.read()
        text = data.decode("utf-8", errors="replace")
        if size > limit:
            text = "... (лог обрезан, показан хвост) ...\n" + text
        return redact_text(text, workspace, limit=limit)
    except Exception:
        return ""


README_TEXT = """Auraloom — диагностический отчёт

Что внутри:
  report.json            вердикт, этапы, этап отказа, состояние процесса
  pipeline-events.jsonl  события последних 5 минут (без текстов фраз)
  environment.json       версии, ОС, оборудование, конфигурация
  diagnostics.log        те же события в читаемом виде (без сырых логов)
  redaction-summary.json что удалено и какие ограничения применены

Чего здесь нет: аудиозаписей, полных фраз и переводов, сырых логов,
settings.json, паролей и токенов, абсолютных путей пользователя, весов
моделей, истории и образцов голоса.

Отчёт создан локально. Он никуда не отправляется автоматически — передайте
его разработчику вместе с описанием проблемы.
"""

_REASONS = {
    "ENGINE_PROCESS_EXITED": "процесс движка завершился",
    "ENGINE_HUNG": "движок жив, но перестал отвечать",
    "IPC_LOOP_HUNG": "основной IPC-цикл не отвечает на ping",
    "OPERATION_STALLED": "операция не сообщает прогресс",
    "MODEL_LOAD_STALLED": "загрузка моделей не сообщает прогресс",
    "PIPELINE_OPERATION_FAILED": "операция перевода завершилась ошибкой",
    "AUDIO_INPUT_OPEN_FAILED": "входной аудиопоток не открылся",
    "AUDIO_CAPTURE_NO_DATA": "микрофон не прислал ни одного кадра",
    "AUDIO_CAPTURE_EMPTY": "фраза не дошла до ASR",
    "ASR_FAILED": "распознавание речи завершилось ошибкой",
    "MT_FAILED": "перевод завершился ошибкой",
    "TTS_FAILED": "синтез речи завершился ошибкой",
    "AUDIO_OUTPUT_FAILED": "аудиовывод завершился ошибкой",
    "DIAGNOSTIC_EXPORT_FAILED": "экспорт отчёта завершился ошибкой",
    "INSUFFICIENT_DIAGNOSTIC_DATA": "событий недостаточно для вывода",
}


def _verdict(safe_events: list[dict], summary: dict, environment: dict) -> dict:
    """Итог отчёта: PASS/FAIL/INCOMPLETE/INDETERMINATE + причина.

    Вердикт строится только по событиям, которые действительно есть.
    Отсутствие события не трактуется как успех.
    """
    process = environment.get("process") if isinstance(
        environment.get("process"), dict) else {}
    process_state = str(process.get("state") or "UNKNOWN")
    exit_code = process.get("exit_code")
    last_heartbeat = process.get("last_heartbeat")
    ops = [e for e in safe_events if e.get("op_id")]
    export_failed = next((e for e in reversed(safe_events)
                          if e.get("stage") == "IPC"
                          and e.get("reason_code") == "export_failed"), None)
    exited = next((e for e in reversed(safe_events)
                   if e.get("stage") == "IPC"
                   and e.get("reason_code") == "process_exited"), None)
    hung = next((e for e in reversed(safe_events)
                 if e.get("reason_code") in ("engine_hung", "ipc_loop_hung")),
                None)

    def result(verdict: str, reason: str, *, confidence: str = "high",
               failed_stage: str = "", evidence: str = "") -> dict:
        return {"verdict": verdict, "reason_code": reason,
                "reason": _REASONS.get(reason, reason),
                "confidence": confidence,
                "failed_stage": failed_stage,
                "process_state": process_state,
                "process_exit_code": exit_code,
                "last_heartbeat": last_heartbeat,
                "evidence": evidence}

    if exited or process_state in ("EXITED", "CRASHED"):
        return result("FAIL", "ENGINE_PROCESS_EXITED",
                      evidence="событие завершения процесса/exit code")
    if hung:
        return result("FAIL", "ENGINE_HUNG",
                      evidence="основной IPC-цикл не ответил на ping")
    if export_failed:
        return result("FAIL", "DIAGNOSTIC_EXPORT_FAILED",
                      failed_stage="IPC", evidence="ошибка сборки ZIP")
    incident = summary.get("incident") or {}
    if incident:
        stage = str(incident.get("stage") or "")
        reason = str(incident.get("reason_code") or "")
        mapping = {"ASR": "ASR_FAILED", "MT_LOAD": "MT_FAILED",
                   "MT_VALIDATION": "MT_FAILED", "MT_INFERENCE": "MT_FAILED",
                   "TTS_LOAD": "TTS_FAILED", "TTS_WARMUP": "TTS_FAILED",
                   "TTS_SYNTHESIS": "TTS_FAILED",
                   "AUDIO_OUTPUT": "AUDIO_OUTPUT_FAILED"}
        code = mapping.get(stage, "PIPELINE_OPERATION_FAILED")
        if reason in ("audio_input_open_failed", "AUDIO_INPUT_OPEN_FAILED"):
            code = "AUDIO_INPUT_OPEN_FAILED"
        elif reason in ("audio_capture_no_data", "AUDIO_CAPTURE_NO_DATA"):
            code = "AUDIO_CAPTURE_NO_DATA"
        elif reason in ("audio_capture_empty", "AUDIO_CAPTURE_EMPTY"):
            code = "AUDIO_CAPTURE_EMPTY"
        return result("FAIL", code, failed_stage=stage,
                      evidence=f"событие FAILED этапа {stage}")
    if not ops:
        return result("INDETERMINATE", "INSUFFICIENT_DIAGNOSTIC_DATA",
                      confidence="high",
                      evidence="в окне нет ни одной операции")
    latest = max(ops, key=lambda e: e.get("ts", 0))
    latest_id = latest.get("op_id")
    latest_events = [e for e in ops if e.get("op_id") == latest_id]
    statuses = {str(e.get("stage")): str(e.get("status"))
                for e in latest_events}
    if statuses.get("AUDIO_OUTPUT") == "SUCCESS":
        return result("PASS", "", evidence="последняя операция дошла до вывода")
    if any(s == "RUNNING" for s in statuses.values()):
        running = [k for k, s in statuses.items() if s == "RUNNING"]
        return result("INCOMPLETE", "PIPELINE_OPERATION_FAILED",
                      confidence="medium", failed_stage=running[-1],
                      evidence="операция не завершилась в окне отчёта")
    return result("INCOMPLETE", "INSUFFICIENT_DIAGNOSTIC_DATA",
                  confidence="medium",
                  evidence="операция есть, но нет события завершения")


def build_report(path: str, *, events: list[dict], environment: dict,
                 include_device_names: bool = False,
                 workspace: str = "", app_version: str = "") -> dict:
    """Собрать один ZIP по allow-list. Сырые логи в архив не попадают.

    `diagnostics.log` формируется из уже очищенных событий, а не из
    исходного журнала: в старых строках могли быть фразы и переводы.
    """
    safe_events = [sanitize_event(event, workspace, include_device_names)
                   for event in events]
    summary = summarize(safe_events)
    verdict = _verdict(safe_events, summary, environment)
    summary["summary"] = _text_summary(safe_events)
    report = {
        "schema": SCHEMA_VERSION,
        "report_schema_version": REPORT_SCHEMA_VERSION,
        "verdict": verdict["verdict"],
        "reason_code": verdict["reason_code"],
        "reason": verdict["reason"],
        "confidence": verdict["confidence"],
        "process_state": verdict["process_state"],
        "process_exit_code": verdict["process_exit_code"],
        "last_heartbeat": verdict["last_heartbeat"],
        "failed_stage": verdict["failed_stage"],
        "evidence": verdict["evidence"],
        "app_version": app_version,
        "generated": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "window_seconds": WINDOW_SECONDS,
        "buffer": {"events": len(safe_events),
                   "dropped": int(environment.get("_dropped") or 0)},
        **{k: v for k, v in summary.items() if k != "summary"},
        "not_reached": [s["stage"] for s in summary.get("stages", [])
                        if s.get("status") == "NOT_REACHED"],
        "counts": summary["summary"],
        "files": {
            "events": "pipeline-events.jsonl",
            "environment": "environment.json",
            "diagnostics_log": "diagnostics.log",
        },
    }
    clean_env = _safe_environment(environment, include_device_names)
    clean_env.pop("_dropped", None)
    redaction = {
        "schema": SCHEMA_VERSION,
        "removed": ["аудио", "полный текст фраз и переводов", "сырые логи",
                    "settings.json", "пароли и токены",
                    "переменные окружения", "абсолютные пути пользователя",
                    "имя пользователя и hostname", "веса и кэш моделей",
                    "история переводов", "образцы голоса"],
        "kept": ["длины текстов", "статусы и длительности этапов",
                 "версии ПО", "модели и идентификаторы", "коды причин отказа"],
        "device_names": ("включены пользователем" if include_device_names
                         else "обезличены"),
        "limits": {"buffer_seconds": WINDOW_SECONDS,
                   "max_events": MAX_EVENTS,
                   "max_log_bytes": MAX_LOG_BYTES,
                   "max_field_chars": MAX_FIELD_CHARS},
    }
    folder = os.path.dirname(os.path.abspath(path))
    os.makedirs(folder, exist_ok=True)
    tmp = path + ".part"
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("report.json", json.dumps(report, ensure_ascii=False,
                                              indent=2))
        lines = [json.dumps(event, ensure_ascii=False, default=str)
                 for event in safe_events]
        zf.writestr("pipeline-events.jsonl", "\n".join(lines) + "\n"
                    if lines else "")
        zf.writestr("environment.json", json.dumps(clean_env,
                                                   ensure_ascii=False,
                                                   indent=2))
        zf.writestr("redaction-summary.json", json.dumps(
            redaction, ensure_ascii=False, indent=2))
        zf.writestr("README.txt", README_TEXT)
        rendered = []
        for event in safe_events[-1500:]:
            ts = event.get("ts")
            try:
                stamp = time.strftime("%Y-%m-%d %H:%M:%S",
                                      time.localtime(float(ts)))
            except Exception:
                stamp = ""
            rendered.append(stamp + " " + json.dumps(
                event, ensure_ascii=False, default=str))
        zf.writestr("diagnostics.log", "\n".join(rendered))
    try:
        os.replace(tmp, path)
    except Exception:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise
    return report


def error_fields(exc: BaseException, workspace: str = "") -> dict:
    """Класс, очищенное сообщение и traceback для события FAILED."""
    try:
        tb = "".join(traceback.format_exception(
            type(exc), exc, exc.__traceback__))
    except Exception:
        tb = ""
    return {
        "error_class": type(exc).__name__,
        "errno": getattr(exc, "errno", None),
        "error": redact_text(exc, workspace),
        "traceback": redact_text(tb, workspace, limit=4000),
        # Кадры снимаются с исходного traceback: после redact_text путь
        # заменяется заглушкой и имя файла уже не восстановить. Наружу
        # идут только basename, номер строки и функция.
        "traceback_frames": _tb_frames(tb),
    }
