"""Buffering strategy comparison for the prefix stream (research only).

Deterministic simulation over *measured* fragment arrival timestamps and
fragment durations (from proto_prefix.py's per-fragment log):

  - minimal   start playback with the first fragment (no extra pre-roll)
  - moderate  wait until >= 200 ms of audio is buffered (or the stream ends)
  - adaptive  wait until the buffer covers 1.5x the P90 inter-fragment gap
              observed so far (min 100 ms, cap 1000 ms)

The playback device is modelled as a clock consuming samples at exactly the
stream's sample rate. An underrun is the time the device is starved while
more audio is still coming; the play head then resumes at the next arrival.
The simulation is honest about being a simulation: T6/T7 on a real device
are measured separately (bench_baseline --playback).
"""

from __future__ import annotations

import numpy as np

STRATEGIES = ("minimal", "moderate", "adaptive")


def _start_index(arrivals: list[float], durations: list[float], strategy: str) -> int:
    if not arrivals:
        return 0
    if strategy == "minimal":
        return 0
    buffered, gaps = 0.0, []
    for i, (a, d) in enumerate(zip(arrivals, durations)):
        buffered += d
        if i:
            gaps.append(a - arrivals[i - 1])
        if strategy == "moderate" and buffered >= 0.2:
            return i
        if strategy == "adaptive":
            p90 = float(np.percentile(gaps, 90)) if gaps else 0.0
            need = min(1.0, max(0.1, 1.5 * p90))
            if buffered >= need:
                return i
    return len(arrivals) - 1


def simulate(fragments: list[dict], strategy: str, sr: int) -> dict:
    """fragments: [{t_pcm_ms, samples}] in emission order."""
    if not fragments:
        return {"strategy": strategy, "fragments": 0}
    arrivals = [float(f["t_pcm_ms"]) / 1000.0 for f in fragments]
    durations = [float(f["samples"]) / float(sr) for f in fragments]
    k = _start_index(arrivals, durations, strategy)
    start = arrivals[k]
    prebuffer_s = sum(durations[:k + 1])
    cursor = start + prebuffer_s   # device play head
    underruns, underrun_s, max_pause = 0, 0.0, 0.0
    for i in range(k + 1, len(arrivals)):
        if arrivals[i] > cursor:
            gap = arrivals[i] - cursor
            underruns += 1
            underrun_s += gap
            max_pause = max(max_pause, gap)
            cursor = arrivals[i]
        cursor += durations[i]
    return {
        "strategy": strategy,
        "fragments": len(fragments),
        "prebuffer_s": round(prebuffer_s, 3),
        "playback_start_s": round(start, 3),
        "playback_start_ms_from_gen": round(start * 1000, 1),
        "underruns": underruns,
        "underrun_s": round(underrun_s, 3),
        "max_pause_s": round(max_pause, 3),
        "end_s": round(cursor, 3),
        "audio_s": round(sum(durations), 3),
        "stretch": round(cursor - start - sum(durations[k:]), 3),
    }


def compare(fragments: list[dict], sr: int) -> list[dict]:
    return [simulate(fragments, s, sr) for s in STRATEGIES]
