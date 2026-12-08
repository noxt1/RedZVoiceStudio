"""Shared pieces for the Zonos prefix-streaming Stage 1 experiments.

Research-only code: nothing in this package is imported by the product.
All timestamps use ``time.perf_counter`` (monotonic). Text phrases are the
frozen benchmark set from the 2026-12-08 TTS research (no user speech).
"""

from __future__ import annotations

import json
import os
import statistics as st
import subprocess
import threading
import time
from dataclasses import dataclass, field
from typing import Iterable

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.abspath(os.path.join(HERE, "..", ".."))          # 01-ПРОЕКТ
REPO = os.path.abspath(os.path.join(PROJECT, ".."))
TOOLS = os.path.join(PROJECT, "tools")
OUT_DIR = os.path.join(HERE, "out")
ENGINE_PY = os.path.join(os.environ.get("LOCALAPPDATA", ""),
                        "Auraloom", "engine", "Scripts", "python.exe")
REF_WAV = r"B:\Auraloom-TTS-Research-2026-12-08\audio\ref\ref10.wav"
PHRASES_JSON = r"B:\Auraloom-TTS-Research-2026-12-08\scripts\phrases.json"

# Auraloom engine TTS format (tools/tts_backends.SAMPLE_RATE) and the
# Zonos codec's native output rate.
SAMPLE_RATE = 24_000
ZONOS_NATIVE_SR = 44_100

# The pinned HF snapshot this experiment was allowed to use (no downloads).
ZONOS3_HF_REVISION = "e39d30df560125d9c434acd5cb0e83e4c2d64e0d"

# Prepared benchmark phrases (frozen set, 2026-12-08). Kept inline so the
# experiment runs without the research drive; identical text to phrases.json.
PHRASES = [
    {"id": "ru_s1", "lang": "ru", "bucket": "short", "words": 4, "text": "Привет, как дела?"},
    {"id": "ru_s2", "lang": "ru", "bucket": "short", "words": 4, "text": "Я тебя не слышу."},
    {"id": "ru_s3", "lang": "ru", "bucket": "short", "words": 5, "text": "Подожди меня здесь."},
    {"id": "ru_m1", "lang": "ru", "bucket": "medium", "words": 9, "text": "Мы встретимся у старого моста через час."},
    {"id": "ru_m2", "lang": "ru", "bucket": "medium", "words": 8, "text": "Он сказал, что вернётся к вечеру."},
    {"id": "ru_m3", "lang": "ru", "bucket": "medium", "words": 10, "text": "Мне нужно купить хлеб и немного воды."},
    {"id": "ru_l1", "lang": "ru", "bucket": "long", "words": 20, "text": "Вчера вечером мы долго шли по берегу реки, пока не нашли маленький дом, где можно было переночевать."},
    {"id": "ru_l2", "lang": "ru", "bucket": "long", "words": 17, "text": "Если ты не успеешь к поезду, позвони мне, и я приеду за тобой на машине."},
    {"id": "ru_l3", "lang": "ru", "bucket": "long", "words": 23, "text": "Старый рыбак рассказал нам, что в этой бухте всегда много рыбы, но выходить в море после заката очень опасно из-за сильного ветра."},
    {"id": "es_s1", "lang": "es", "bucket": "short", "words": 3, "text": "Hola, ¿qué tal?"},
    {"id": "es_s2", "lang": "es", "bucket": "short", "words": 4, "text": "No te escucho bien."},
    {"id": "es_s3", "lang": "es", "bucket": "short", "words": 5, "text": "Espérame aquí un momento."},
    {"id": "es_m1", "lang": "es", "bucket": "medium", "words": 9, "text": "Nos vemos en el puente viejo dentro de una hora."},
    {"id": "es_m2", "lang": "es", "bucket": "medium", "words": 8, "text": "El forastero llegó al pueblo al amanecer."},
    {"id": "es_m3", "lang": "es", "bucket": "medium", "words": 10, "text": "Necesito comprar pan y un poco de agua."},
    {"id": "es_l1", "lang": "es", "bucket": "long", "words": 20, "text": "Ayer por la noche caminamos mucho por la orilla del río hasta encontrar una casa pequeña donde poder pasar la noche."},
    {"id": "es_l2", "lang": "es", "bucket": "long", "words": 17, "text": "Si no llegas a tiempo al tren, llámame y voy a buscarte con el coche."},
    {"id": "es_l3", "lang": "es", "bucket": "long", "words": 23, "text": "El viejo pescador nos contó que en esta bahía siempre hay muchos peces, pero salir al mar después del atardecer es muy peligroso por el viento fuerte."},
]


def phrase(pid: str) -> dict:
    return next(p for p in PHRASES if p["id"] == pid)


def pctl(values: Iterable[float], q: float):
    values = sorted(float(v) for v in values)
    if not values:
        return None
    k = (len(values) - 1) * q / 100.0
    lo, hi = int(k), min(int(k) + 1, len(values) - 1)
    return round(values[lo] + (values[hi] - values[lo]) * (k - lo), 2)


def summary(values: Iterable[float]) -> dict:
    values = [float(v) for v in values]
    if not values:
        return {"n": 0}
    return {
        "n": len(values),
        "p50": pctl(values, 50),
        "p90": pctl(values, 90),
        "min": round(min(values), 2),
        "max": round(max(values), 2),
        "mean": round(st.mean(values), 2),
        "std": round(st.pstdev(values), 2) if len(values) > 1 else 0.0,
    }


def ensure_out(*parts: str) -> str:
    path = os.path.join(OUT_DIR, *parts)
    os.makedirs(os.path.dirname(path) if os.path.splitext(path)[1] else path,
                exist_ok=True)
    return path


def write_json(path: str, payload) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def read_json(path: str):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def append_csv(path: str, row: dict, fields: list[str]) -> None:
    import csv
    os.makedirs(os.path.dirname(path), exist_ok=True)
    exists = os.path.exists(path)
    with open(path, "a", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        if not exists:
            w.writeheader()
        w.writerow({k: row.get(k) for k in fields})
        fh.flush()


class GpuSampler(threading.Thread):
    """nvidia-smi utilization / used memory samples every ``period`` seconds."""

    def __init__(self, period: float = 0.25):
        super().__init__(daemon=True)
        self.period = period
        self.stop = threading.Event()
        self.samples: list[tuple[int, int]] = []

    def run(self):
        while not self.stop.is_set():
            try:
                out = subprocess.run(
                    ["nvidia-smi", "--query-gpu=utilization.gpu,memory.used",
                     "--format=csv,noheader,nounits"],
                    capture_output=True, text=True, timeout=5).stdout.strip().splitlines()[0]
                util, mem = [int(x) for x in out.split(",")]
                self.samples.append((util, mem))
            except Exception:  # noqa: BLE001
                pass
            self.stop.wait(self.period)

    def summary(self) -> dict:
        if not self.samples:
            return {}
        utils = [s[0] for s in self.samples]
        mems = [s[1] for s in self.samples]
        return {"gpu_util_mean": round(sum(utils) / len(utils), 1),
                "gpu_util_max": max(utils),
                "gpu_mem_used_max_mb": max(mems)}


def ram_mb() -> float:
    try:
        import psutil
        return round(psutil.Process().memory_info().rss / 2 ** 20, 1)
    except Exception:  # noqa: BLE001
        return 0.0


def vram_stats() -> dict:
    try:
        import torch
        if not torch.cuda.is_available():
            return {}
        return {"vram_allocated_mb": round(torch.cuda.memory_allocated() / 2 ** 20, 1),
                "vram_reserved_mb": round(torch.cuda.memory_reserved() / 2 ** 20, 1),
                "vram_peak_allocated_mb": round(torch.cuda.max_memory_allocated() / 2 ** 20, 1),
                "vram_peak_reserved_mb": round(torch.cuda.max_memory_reserved() / 2 ** 20, 1)}
    except Exception:  # noqa: BLE001
        return {}


@dataclass
class Timestamps:
    """Monotonic timeline of one synthesis request (all perf_counter seconds).

    T0 complete text for TTS, T1 text prep done, T2 generation start,
    T3 first audio fragment, T4 first fragment decoded/prepared,
    T5 placed in playback queue, T6 playback device accepted data,
    T7 actual audible start (only when measured), T8 generation complete,
    T9 playback complete.
    """
    t0: float = 0.0
    t1: float | None = None
    t2: float | None = None
    t3: float | None = None
    t4: float | None = None
    t5: float | None = None
    t6: float | None = None
    t7: float | None = None
    t8: float | None = None
    t9: float | None = None
    extra: dict = field(default_factory=dict)

    def ms(self, a: str, b: str):
        va, vb = getattr(self, a), getattr(self, b)
        if va is None or vb is None:
            return None
        return round((vb - va) * 1000.0, 2)

    def metrics(self) -> dict:
        return {
            "ttfa_ms": self.ms("t2", "t3"),
            "first_chunk_ready_ms": self.ms("t2", "t4"),
            "queue_delay_ms": self.ms("t4", "t5"),
            "playback_start_ms": self.ms("t0", "t7"),
            "generation_ms": self.ms("t2", "t8"),
            "e2e_playback_start_ms": self.ms("t0", "t7"),
            "text_prep_ms": self.ms("t0", "t1"),
            "device_accept_ms": self.ms("t5", "t6"),
            "playback_complete_ms": self.ms("t0", "t9"),
        }


class QueueSink:
    """Minimal playback-queue stand-in: records when a fragment is enqueued."""

    def __init__(self):
        self.pushes: list[tuple[float, int]] = []

    def push(self, pcm) -> float:
        ts = time.perf_counter()
        self.pushes.append((ts, len(pcm)))
        return ts

    def finish(self, timeout: float = 0.0) -> None:
        return

    last_play_ts = None


class TestPlaybackConsumer:
    """A separate playback consumer for the prototype.

    ``realtime=True``: consumes the queue at wall-clock speed of the audio
    itself (a device clock simulation; no sound card needed) and counts
    underruns when the queue is empty while more is expected.
    ``device``: open a real PortAudio OutputStream on that device index and
    write every chunk to it (``write`` returning marks T6).
    """

    def __init__(self, sample_rate: int, realtime: bool = True,
                 device=None, blocksize: int = 1024):
        self.sr = int(sample_rate)
        self.realtime = realtime
        self.device = device
        self.blocksize = blocksize
        self._q: list[np.ndarray] = []
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._stream = None
        self.accepted = 0          # samples accepted by the device/queue consumer
        self.underruns = 0
        self.error = ""
        self.first_accept_ts: float | None = None
        self.first_play_ts: float | None = None
        self.last_play_ts: float | None = None
        self.max_pause_s = 0.0
        self._thread = threading.Thread(target=self._run, daemon=True)

    def start(self):
        if self.device is not None:
            import sounddevice as sd
            self._stream = sd.OutputStream(device=self.device, channels=1,
                                          samplerate=self.sr, dtype="float32",
                                          blocksize=self.blocksize)
            self._stream.start()
        self._thread.start()

    def push(self, pcm: np.ndarray) -> float:
        """Enqueue a fragment; returns the monotonic timestamp of the push."""
        ts = time.perf_counter()
        with self._lock:
            self._q.append(np.asarray(pcm, dtype=np.float32))
        return ts

    def _run(self):
        while not self._stop.is_set():
            with self._lock:
                item = self._q.pop(0) if self._q else None
            if item is None:
                if self.realtime:
                    time.sleep(0.002)
                else:
                    time.sleep(0.001)
                continue
            now = time.perf_counter()
            if self.first_accept_ts is None:
                self.first_accept_ts = now
            if self.first_play_ts is None:
                self.first_play_ts = now
            elif self.last_play_ts is not None:
                self.max_pause_s = max(self.max_pause_s, now - self.last_play_ts)
            try:
                if self._stream is not None:
                    self._stream.write(item.reshape(-1, 1))
                elif self.realtime:
                    time.sleep(len(item) / float(self.sr))
            except Exception as exc:  # noqa: BLE001
                # A device failure must be visible, not a silently dead thread.
                self.error = f"{type(exc).__name__}: {exc}"
                self._stop.set()
                return
            self.accepted += len(item)
            self.last_play_ts = time.perf_counter()

    def finish(self, timeout: float = 30.0) -> None:
        deadline = time.perf_counter() + timeout
        while time.perf_counter() < deadline:
            with self._lock:
                if not self._q:
                    break
            time.sleep(0.01)
        time.sleep(0.05)
        self._stop.set()
        self._thread.join(timeout=2)
        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            except Exception:  # noqa: BLE001
                pass
