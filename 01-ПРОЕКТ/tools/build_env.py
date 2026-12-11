"""Дисковая политика и журнал сборок Auraloom.

B: — диск сборок (temp-данные PyInstaller, staging, поставки); C: хранит
только исходники. ``AURALOOM_BUILD_DIR`` переопределяет корень (CI, тесты).
"""
from __future__ import annotations

import atexit
import os
import sys
import time

APP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BUILD_DISK = "B:\\"

_log_handle = None


def build_root(*parts: str) -> str:
    """Корень рабочих данных сборки: env → B: → локальный build/."""
    env = os.environ.get("AURALOOM_BUILD_DIR")
    if env:
        base = os.path.abspath(env)
    elif os.path.isdir(BUILD_DISK):
        base = os.path.join(BUILD_DISK, "Auraloom-BuildWork")
    else:  # pragma: no cover - машина без B:
        base = os.path.join(APP, "build")
    return os.path.join(base, *parts)


class Tee:
    """Поток, который пишет и в консоль, и в файл журнала."""

    def __init__(self, *streams):
        self.streams = streams

    def write(self, data):
        for stream in self.streams:
            stream.write(data)

    def flush(self):
        for stream in self.streams:
            stream.flush()

    def __getattr__(self, name):
        return getattr(object.__getattribute__(self, "streams")[0], name)


def _finish_log() -> None:
    """Вернуть настоящие потоки и только потом закрыть журнал."""
    global _log_handle
    handle, _log_handle = _log_handle, None
    if handle is None:
        return
    for name in ("stdout", "stderr"):
        stream = getattr(sys, name)
        if isinstance(stream, Tee):
            setattr(sys, name, stream.streams[0])
    handle.close()


def start_log(directory: str, prefix: str) -> str:
    """Дублировать stdout/stderr в ``<directory>/<prefix>-<дата>.log``."""
    global _log_handle
    os.makedirs(directory, exist_ok=True)
    path = os.path.join(
        directory, f"{prefix}-{time.strftime('%Y%m%d-%H%M%S')}.log")
    _log_handle = open(path, "w", encoding="utf-8", buffering=1)
    atexit.register(_finish_log)
    sys.stdout = Tee(sys.stdout, _log_handle)
    sys.stderr = Tee(sys.stderr, _log_handle)
    print(f"[build] журнал: {path}", flush=True)
    return path
