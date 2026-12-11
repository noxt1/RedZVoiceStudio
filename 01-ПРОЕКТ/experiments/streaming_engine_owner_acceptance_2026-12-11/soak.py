"""Memory/thread soak of the Streaming Engine prototype (no GPU needed).

Runs both sessions through many segments with jittery fake adapters,
periodically pumping the playback buffers, cancelling one direction in
bursts, and sampling:

* process working set and private bytes (Windows ``GetProcessMemoryInfo``);
* live thread count;
* session queue depth, buffer pending frames, cancellation stats.

PASS criteria are enforced, not assumed: no upward RSS trend beyond the
configured tolerance, no queue growth, no unjoined worker threads, no
errors, and every submitted final segment accounted for.

VRAM is NOT measured here (the prototype uses no CUDA); the real TTS
memory soak is a separate Stage 5.2 artefact and stays UNVERIFIED for
this cycle's new code.

Run from 01-ПРОЕКТ:
    python experiments/streaming_engine_owner_acceptance_2026-12-11/soak.py
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import json
import os
import random
import sys
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(
    __file__))))
for _path in (ROOT, os.path.join(ROOT, "tools")):
    if _path not in sys.path:
        sys.path.insert(0, _path)

import numpy as np  # noqa: E402

from auraloom_stream.core.adapters import (  # noqa: E402
    AdapterSet, AsrResult)
from auraloom_stream.core.cancellation import CancelReason  # noqa: E402
from auraloom_stream.core.runtime import (  # noqa: E402
    EngineConfig, StreamingEngineCore)
from auraloom_stream.core.session import Direction  # noqa: E402
from auraloom_stream.core.types import AudioChunk  # noqa: E402

SR = 48000


# ---------------------------------------------------------------------------
# Process memory (Windows), no third-party dependency
# ---------------------------------------------------------------------------


class _ProcessMemoryCounters(ctypes.Structure):
    _fields_ = [
        ("cb", wt.DWORD),
        ("PageFaultCount", wt.DWORD),
        ("PeakWorkingSetSize", ctypes.c_size_t),
        ("WorkingSetSize", ctypes.c_size_t),
        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
        ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
        ("PagefileUsage", ctypes.c_size_t),
        ("PeakPagefileUsage", ctypes.c_size_t),
        ("PrivateUsage", ctypes.c_size_t),
    ]


def process_memory_mb() -> dict[str, float]:
    if os.name != "nt":
        return {"working_set_mb": 0.0, "private_mb": 0.0}
    counters = _ProcessMemoryCounters()
    counters.cb = ctypes.sizeof(counters)
    psapi = ctypes.WinDLL("psapi")
    kernel32 = ctypes.WinDLL("kernel32")
    kernel32.GetCurrentProcess.restype = wt.HANDLE
    psapi.GetProcessMemoryInfo.argtypes = [
        wt.HANDLE, ctypes.POINTER(_ProcessMemoryCounters), wt.DWORD]
    psapi.GetProcessMemoryInfo.restype = wt.BOOL
    ok = psapi.GetProcessMemoryInfo(kernel32.GetCurrentProcess(),
                                    ctypes.byref(counters),
                                    counters.cb)
    if not ok:
        raise ctypes.WinError()
    return {"working_set_mb": round(counters.WorkingSetSize / 2**20, 1),
            "private_mb": round(counters.PrivateUsage / 2**20, 1)}


# ---------------------------------------------------------------------------
# Fakes with deterministic jitter
# ---------------------------------------------------------------------------


class JitterAsr:
    def __init__(self, seed: int) -> None:
        self.rng = random.Random(seed)
        self.count = 0

    def transcribe(self, pcm, sample_rate, language, partial, token):
        self.count += 1
        time.sleep(self.rng.uniform(0.0, 0.0005))
        token.raise_if_cancelled()
        return AsrResult(text=f"frasis {self.count}", lang=language or "es")


class JitterMt:
    def __init__(self, seed: int) -> None:
        self.rng = random.Random(seed)
        self.count = 0

    def translate(self, text, src, dst, context, token):
        self.count += 1
        time.sleep(self.rng.uniform(0.0, 0.0005))
        token.raise_if_cancelled()
        return f"[{dst}] {text}"


class JitterTts:
    def __init__(self, seed: int) -> None:
        self.rng = random.Random(seed)

    def stream(self, text, lang, params, token):
        for index in range(2):
            if token.is_set():
                return
            time.sleep(self.rng.uniform(0.0, 0.0008))
            yield AudioChunk(pcm=np.zeros(1200, dtype=np.float32),
                             sample_rate=24000, seq=index, final=index == 1)


def _pcm() -> np.ndarray:
    return np.full(2400, 0.05, dtype=np.float32)


def _slope(values: list[float]) -> float:
    """Least-squares slope per sample (MB per sample)."""
    n = len(values)
    if n < 2:
        return 0.0
    xs = list(range(n))
    mx, my = sum(xs) / n, sum(values) / n
    denom = sum((x - mx) ** 2 for x in xs)
    return sum((x - mx) * (y - my) for x, y in zip(xs, values)) / denom


def main() -> int:
    per_direction = int(os.environ.get("AURALOOM_SOAK_SEGMENTS", "10000"))
    engine = StreamingEngineCore(
        AdapterSet(asr=JitterAsr(1), mt=JitterMt(2), tts=JitterTts(3)),
        EngineConfig(queue_capacity=64))
    engine.start()
    samples: list[dict] = []
    started = time.time()
    rejected = 0
    cancel_accounting: dict = {}
    discarded_total = 0
    try:
        for i in range(per_direction):
            for direction in Direction:
                segment = engine.submit(direction, _pcm(), SR)
                if segment is None:
                    # Bounded queue: an explicit rejection is the contract.
                    # Retry the same workload after the workers drain instead
                    # of silently losing it.
                    rejected += 1
                    deadline = time.time() + 5.0
                    while time.time() < deadline:
                        engine.pump(4800)
                        if engine.sessions[direction].queue_depth < 64:
                            break
                        time.sleep(0.001)
                    if engine.submit(direction, _pcm(), SR) is None:
                        raise RuntimeError("queue stayed full for 5 s")
            if i % 20 == 0:
                engine.pump(4800)
            if i and i % 1000 == 0:
                # Cancellation probe with exact accounting.
                session = engine.sessions[Direction.INCOMING]
                accepted = session.stats.accepted
                processed_before = session.stats.processed
                queued_before = session.queue_depth
                inflight_before = session.active_requests
                discarded = engine.cancel(Direction.INCOMING,
                                          reason=CancelReason.SUPERSEDED)
                discarded_total += discarded
                cancelled_before = session.stats.cancelled
                engine.pump(4800)
                deadline = time.time() + 5.0
                while time.time() < deadline:
                    session = engine.sessions[Direction.INCOMING]
                    if session.queue_depth == 0 and session.active_requests == 0:
                        break
                    engine.pump(4800)
                    time.sleep(0.002)
                processed = session.stats.processed
                cancel_accounting = {
                    "accepted": accepted, "discarded": discarded,
                    "processed": processed,
                    "cancelled": session.stats.cancelled - cancelled_before,
                    "processed_before": processed_before,
                    "queued_before": queued_before,
                    "inflight_before": inflight_before,
                    "discarded_total": discarded_total,
                    "ok": processed + discarded_total == accepted,
                }
                engine.sessions[Direction.INCOMING].reset()
            if i % 500 == 0:
                engine.pump(4800)
                mem = process_memory_mb()
                samples.append({
                    "i": i, **mem,
                    "threads": threading.active_count(),
                    "queue_out": engine.sessions[
                        Direction.OUTGOING].queue_depth,
                    "queue_in": engine.sessions[
                        Direction.INCOMING].queue_depth,
                    "cable_pending": engine.playback.buffer(
                        "cable_out").snapshot()["pending_frames"],
                    "monitor_pending": engine.playback.buffer(
                        "monitor_out").snapshot()["pending_frames"],
                })
        # Drain the queues.
        deadline = time.time() + 60
        while time.time() < deadline:
            busy = any(s.queue_depth or s.active_requests
                       for s in engine.sessions.values())
            if not busy:
                break
            engine.pump(4800)
            time.sleep(0.002)
    finally:
        stuck = engine.stop()

    working = [s["working_set_mb"] for s in samples]
    first, last = working[0], working[-1]
    slope_mb_per_sample = _slope(working)
    warm = working[len(working) // 4:]
    result = {
        "date": "2026-12-11",
        "per_direction_segments": per_direction,
        "wall_s": round(time.time() - started, 2),
        "samples": len(samples),
        "working_set_mb": {"first": first, "last": last,
                           "max": max(working),
                           "min": min(working),
                           "slope_per_sample": round(slope_mb_per_sample, 5),
                           "warm_span": round(max(warm) - min(warm), 1)},
        "private_mb": {"first": samples[0]["private_mb"],
                       "last": samples[-1]["private_mb"]},
        "threads": {"first": samples[0]["threads"],
                    "last": samples[-1]["threads"]},
        "stuck_threads": stuck,
        "rejected_retried": rejected,
        "cancel_accounting": cancel_accounting,
        "stats": {d.value: engine.sessions[d].stats.as_dict()
                  for d in Direction},
        "queues": {d.value: engine.sessions[d].queue_depth
                   for d in Direction},
        "buffers": {sink: engine.playback.buffer(sink).snapshot()
                    for sink in ("cable_out", "monitor_out",
                                 "playback_out", "incoming_out")},
    }
    # PASS criteria: plateau, bounded queues, clean shutdown, no errors,
    # exact cancel accounting and no silent segment loss.
    result["pass"] = bool(
        last - first <= 48.0
        and (max(warm) - min(warm)) <= 16.0
        and not stuck
        and result["threads"]["last"] <= result["threads"]["first"] + 1
        and all(v["pending_frames"] <= 30 * SR
                for v in result["buffers"].values())
        and all(v["errors"] == 0 for v in result["stats"].values())
        and bool(cancel_accounting.get("ok", False))
        and all(v == 0 for v in result["queues"].values())
    )
    out_dir = os.environ.get(
        "AURALOOM_STREAMING_OUT",
        r"B:\Auraloom-Streaming-Owner-Acceptance-2026-12-11")
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, "soak.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)
    summary = {k: result[k] for k in ("per_direction_segments", "wall_s",
                                     "working_set_mb", "threads",
                                     "stuck_threads", "pass")}
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print(f"saved: {path}")
    return 0 if result["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
