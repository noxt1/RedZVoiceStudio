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

SCHEMA_VERSION = 1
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
               "phrase_text", "message_text")
_SECRET_PATTERNS = (
    re.compile(r"\bsk-[A-Za-z0-9_\-]{16,}"),
    re.compile(r"\bhf_[A-Za-z0-9]{16,}"),
    re.compile(r"\bghp_[A-Za-z0-9]{20,}"),
    re.compile(r"(?i)\b(bearer|token|api[_\-]?key|secret|password)\b"
               r"\s*[=:]\s*\S+"),
)
_WIN_HOME = re.compile(r"(?i)\b[A-Z]:\\Users\\[^\s\"']+")
_WIN_PATH = re.compile(r"(?i)\b[A-Z]:\\(?:[^\\\s\"']+\\)*[^\\\s\"']*")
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


def _safe_value(key: str, value, workspace: str):
    """Безопасное представление значения события."""
    if key in TEXT_FIELDS or key.endswith("_text"):
        try:
            return {"chars": len(str(value))}
        except Exception:
            return {"chars": 0}
    if isinstance(value, bool) or value is None:
        return value
    if isinstance(value, (int, float)):
        try:
            return round(float(value), 3) if isinstance(value, float) else value
        except Exception:
            return None
    if isinstance(value, str):
        return redact_text(value, workspace)
    if isinstance(value, (list, tuple)):
        return [_safe_value("", item, workspace) for item in list(value)[:20]]
    if isinstance(value, dict):
        return {str(k): _safe_value(str(k), v, workspace)
                for k, v in list(value.items())[:40]}
    return f"<{type(value).__name__}>"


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


def sanitize_event(event: dict, workspace: str = "") -> dict:
    out = {}
    for key, value in (event or {}).items():
        if key == "_bytes":
            continue
        if key == "traceback":
            out[key] = redact_text(value, workspace, limit=4000)
            continue
        out[key] = _safe_value(key, value, workspace)
    return out


def summarize(events: list[dict]) -> dict:
    """Сводка по последней операции: этапы, отказ, восстановление."""
    ops: dict[str, list[dict]] = {}
    for event in events:
        op = str(event.get("op_id") or "")
        if not op:
            continue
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
            "error": str(failure.get("error") or ""),
            "reason_code": str(failure.get("reason_code") or ""),
            "traceback": str(failure.get("traceback") or ""),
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
  report.json            сводка: этапы, этап отказа, последний успешный этап
  pipeline-events.jsonl  события последних 5 минут (без текстов фраз)
  environment.json       версии, ОС, оборудование, конфигурация
  diagnostics.log        хвост прежнего журнала (очищен, обрезан)
  redaction-summary.json что удалено и какие ограничения применены
  engine.log             хвост журнала движка, если он есть

Чего здесь нет: аудиозаписей, полных фраз и переводов, паролей и токенов,
абсолютных путей пользователя, весов моделей, истории и образцов голоса.

Отчёт создан локально. Он никуда не отправляется автоматически — передайте
его разработчику вместе с описанием проблемы.
"""


def build_report(path: str, *, events: list[dict], environment: dict,
                 diagnostics_log: str = "", engine_log: str = "",
                 include_device_names: bool = False,
                 workspace: str = "", app_version: str = "") -> dict:
    """Собрать один ZIP. Возвращает сводку (она же report.json)."""
    safe_events = [sanitize_event(event, workspace) for event in events]
    if not include_device_names:
        for event in safe_events:
            for key in ("device", "device_name", "input_device",
                        "output_device"):
                if event.get(key):
                    event[key] = "аудиоустройство"
    diagnostics_log = redact_text(diagnostics_log, workspace,
                                  limit=MAX_LOG_BYTES + 1000)
    engine_log = redact_text(engine_log, workspace,
                             limit=MAX_LOG_BYTES + 1000)
    summary = summarize(safe_events)
    summary["summary"] = _text_summary(safe_events)
    report = {
        "schema": SCHEMA_VERSION,
        "app_version": app_version,
        "generated": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "window_seconds": WINDOW_SECONDS,
        "buffer": {"events": len(safe_events),
                   "dropped": int(environment.get("_dropped") or 0)},
        **{k: v for k, v in summary.items() if k != "summary"},
        "counts": summary["summary"],
        "files": {
            "events": "pipeline-events.jsonl",
            "environment": "environment.json",
            "diagnostics_log": "diagnostics.log",
            "engine_log": "engine.log",
        },
    }
    clean_env = {k: v for k, v in environment.items() if k != "_dropped"}
    redaction = {
        "schema": SCHEMA_VERSION,
        "removed": ["аудио", "полный текст фраз и переводов", "пароли и токены",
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
        zf.writestr("diagnostics.log", diagnostics_log)
        if engine_log:
            zf.writestr("engine.log", engine_log)
    os.replace(tmp, path)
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
        "error": redact_text(exc, workspace),
        "traceback": redact_text(tb, workspace, limit=4000),
    }
