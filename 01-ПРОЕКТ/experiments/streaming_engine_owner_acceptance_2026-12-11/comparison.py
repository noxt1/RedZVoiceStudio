"""Old-vs-new scheduling comparison on identical synthetic workloads.

This compares ARCHITECTURES, not model quality:

* ``LegacySerializedEngine`` reproduces the current engine's observed
  control plane: one worker, one shared request queue, one TTS at a time,
  one global generation counter. It is an emulation of the old behaviour,
  not the old code itself.
* ``StreamingEngineCore`` is the new two-session prototype.

Both run the same fake ASR/MT/TTS with the same deterministic delays. The
numbers show independence and blocking, never translation quality.

Run from 01-ПРОЕКТ:
    python experiments/streaming_engine_owner_acceptance_2026-12-11/comparison.py
"""

from __future__ import annotations

import json
import os
import statistics
import sys
import threading
import time
from collections import deque

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(
    __file__))))
for _path in (ROOT, os.path.join(ROOT, "tools")):
    if _path not in sys.path:
        sys.path.insert(0, _path)

import numpy as np  # noqa: E402

from auraloom_stream.core.adapters import AdapterSet, AsrResult  # noqa: E402
from auraloom_stream.core.runtime import (  # noqa: E402
    StreamingEngineCore)
from auraloom_stream.core.session import Direction  # noqa: E402
from auraloom_stream.core.types import AudioChunk  # noqa: E402

SR = 48000
ASR_MS = 20.0
MT_MS = 10.0
TTS_MS = 100.0


def _pcm() -> np.ndarray:
    return np.full(4800, 0.1, dtype=np.float32)


class SlowAsr:
    def transcribe(self, pcm, sample_rate, language, partial, token):
        time.sleep(ASR_MS / 1000.0)
        return AsrResult(text=f"src-{language}", lang=language or "es")


class SlowMt:
    def translate(self, text, src, dst, context, token):
        time.sleep(MT_MS / 1000.0)
        return f"{dest(src)} {text}"


def dest(src: str) -> str:
    return "es" if src == "ru" else "ru"


class SlowTts:
    def __init__(self) -> None:
        self.lock = threading.Lock()

    def stream(self, text, lang, params, token):
        # One TTS worker in both architectures; the lock makes that explicit.
        with self.lock:
            time.sleep(TTS_MS / 1000.0)
            yield AudioChunk(pcm=np.zeros(2400, dtype=np.float32),
                             sample_rate=24000, final=True)


class LegacySerializedEngine:
    """Emulation of the current control plane: one queue, one worker."""

    def __init__(self, adapters: AdapterSet) -> None:
        self.adapters = adapters
        self.queue = deque()
        self.lock = threading.Lock()
        self.done = threading.Condition(self.lock)
        self.finished = 0
        self.completed = {Direction.OUTGOING: [], Direction.INCOMING: []}
        self.gen = 0
        self._stop = False
        self._thread = threading.Thread(target=self._worker, daemon=True)

    def start(self) -> None:
        self._thread.start()

    def submit(self, direction: Direction, submitted_ts: float) -> None:
        with self.lock:
            self.queue.append((direction, submitted_ts))

    def _worker(self) -> None:
        while True:
            with self.lock:
                while not self.queue and not self._stop:
                    self.done.wait(0.05)
                if self._stop and not self.queue:
                    return
                direction, submitted_ts = self.queue.popleft()
            gen = self.gen
            self.adapters.asr.transcribe(_pcm(), SR, "ru" if direction is
                                         Direction.OUTGOING else "es",
                                         False, _Token())
            self.adapters.mt.translate("x", "ru" if direction is
                                       Direction.OUTGOING else "es",
                                       "es" if direction is
                                       Direction.OUTGOING else "ru", (), _Token())
            for _chunk in self.adapters.tts.stream("x", "es", None, _Token()):
                pass
            if gen != self.gen:
                continue
            with self.lock:
                self.finished += 1
                self.completed[direction].append(time.time() - submitted_ts)
                self.done.notify_all()

    def wait(self, total: int, timeout: float = 60.0) -> None:
        deadline = time.time() + timeout
        with self.lock:
            while self.finished < total and time.time() < deadline:
                self.done.wait(0.05)

    def stop(self) -> None:
        with self.lock:
            self._stop = True
            self.done.notify_all()
        self._thread.join(5.0)


class _Token:
    def is_set(self) -> bool:
        return False

    def raise_if_cancelled(self) -> None:
        pass

    def wait(self, timeout=None) -> bool:
        return False


def _run_legacy(per_direction: int) -> dict:
    engine = LegacySerializedEngine(AdapterSet(asr=SlowAsr(), mt=SlowMt(),
                                               tts=SlowTts()))
    engine.start()
    started = time.time()
    for i in range(per_direction):
        engine.submit(Direction.OUTGOING, time.time())
        engine.submit(Direction.INCOMING, time.time())
    engine.wait(2 * per_direction)
    wall = time.time() - started
    engine.stop()
    return {
        "wall_s": round(wall, 3),
        "incoming_p50_s": round(statistics.median(
            engine.completed[Direction.INCOMING]), 3),
        "incoming_max_s": round(max(engine.completed[Direction.INCOMING]), 3),
        "outgoing_p50_s": round(statistics.median(
            engine.completed[Direction.OUTGOING]), 3),
        "finished": engine.finished,
    }


def _run_new(per_direction: int) -> dict:
    engine = StreamingEngineCore(AdapterSet(asr=SlowAsr(), mt=SlowMt(),
                                            tts=SlowTts()))
    engine.start()
    started = time.time()
    for _i in range(per_direction):
        engine.submit(Direction.OUTGOING, _pcm(), SR)
        engine.submit(Direction.INCOMING, _pcm(), SR)
    deadline = time.time() + 60
    while time.time() < deadline:
        out = engine.sessions[Direction.OUTGOING].stats.completed
        inc = engine.sessions[Direction.INCOMING].stats.completed
        if out >= per_direction and inc >= per_direction:
            break
        engine.pump(4800)
        time.sleep(0.005)
    wall = time.time() - started
    out_stats = engine.sessions[Direction.OUTGOING].stats
    inc_stats = engine.sessions[Direction.INCOMING].stats
    engine.stop()
    return {
        "wall_s": round(wall, 3),
        "incoming_latency_max_s": round(inc_stats.latency_ms_max / 1000.0, 3),
        "outgoing_latency_max_s": round(out_stats.latency_ms_max / 1000.0, 3),
        "incoming_tts_ms_last": inc_stats.tts_ms_last,
        "outgoing_tts_ms_last": out_stats.tts_ms_last,
        "finished": out_stats.processed + inc_stats.processed,
        "errors": out_stats.errors + inc_stats.errors,
    }


def main() -> int:
    per_direction = 8
    legacy = _run_legacy(per_direction)
    new = _run_new(per_direction)
    result = {
        "date": "2026-12-11",
        "workload": {"per_direction": per_direction,
                     "asr_ms": ASR_MS, "mt_ms": MT_MS, "tts_ms": TTS_MS,
                     "note": "identical fake stages; architecture comparison "
                             "only, not translation quality"},
        "legacy_serialized_emulation": legacy,
        "streaming_engine_prototype": new,
    }
    out_dir = os.environ.get(
        "AURALOOM_STREAMING_OUT",
        r"B:\Auraloom-Streaming-Owner-Acceptance-2026-12-11")
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, "comparison.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    print(f"\nsaved: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
