"""Stage 5 Direction D: pre-roll vs underrun on the real device path.

Reuses the Stage 4 DeviceSink ledger (T6 = callback consumed frames) and gates
the start of playback by a pre-roll of N ms, which is exactly what
``ChunkPolicy.start_threshold_ms`` does in the product. A/B: 0 / 100 / 150 /
250 ms. Counts underruns, dropped frames, pushed vs consumed frames (chunk
loss/duplication), pre-roll delay and completion.

Usage (zonos-venv Python, from ``01-ПРОЕКТ``)::

    python experiments/stage5_full_pipeline_validation/stage5_playback.py --trials 3
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.abspath(os.path.join(HERE, "..", ".."))
if os.path.join(PROJECT, "experiments") not in sys.path:
    sys.path.insert(0, os.path.join(PROJECT, "experiments"))

from stage4_runtime_validation import stage4_common as S4          # noqa: E402
from stage4_runtime_validation.stage4_playback import DeviceSink, find_device  # noqa: E402

OUT_ROOT = os.environ.get("AURALOOM_STAGE5_OUT",
                          r"B:\Auraloom-Stage5-Runtime-2026-12-11")
RAW_DIR = os.path.join(OUT_ROOT, "raw")
PREROLLS_MS = (0, 100, 150, 250, 500)


def run_request(backend, sink, phrase, rid, preroll_ms, seed):
    from auraloom_stream.core.cancellation import CancelToken
    from auraloom_stream.core.types import SynthParams
    token = CancelToken()
    params = SynthParams.from_dict({"seed": seed})
    pushed = 0
    chunks = 0
    first_push = None
    first_chunk_ms = None
    request_start = time.perf_counter()
    started = False
    staged = []
    staged_frames = 0
    preroll_frames = int(preroll_ms * 48)      # 48 frames per ms @ 48 kHz

    def activate() -> None:
        for pcm in staged:
            sink.push(rid, pcm)
        staged.clear()
        with sink._lock:                     # activate, keep the ledger
            sink._active = rid

    for chunk in backend.stream(phrase["text"], phrase["lang"], params, token):
        if first_push is None:
            first_push = time.perf_counter()
        if first_chunk_ms is None:
            first_chunk_ms = round((first_push - request_start) * 1000, 1)
        if not started:
            staged.append(chunk.pcm)
            staged_frames += int(chunk.frames)
            chunks += 1
            if staged_frames >= preroll_frames:
                pushed += staged_frames
                activate()
                started = True
        else:
            sink.push(rid, chunk.pcm)
            pushed += int(chunk.frames)
            chunks += 1
    if not started:
        pushed += staged_frames
        activate()
    sink.finish(rid)
    drained = sink.wait_drained(timeout=60.0)
    first_take = sink.first_take_ts.get(rid)
    return {
        "request_id": rid, "preroll_ms": preroll_ms, "chunks": chunks,
        "pushed_frames": pushed,
        "consumed_frames": sink.consumed_frames.get(rid, 0),
        "underruns": sink.underruns.get(rid, 0),
        "drained": drained,
        "complete": sink.consumed_frames.get(rid, 0) == pushed,
        "preroll_delay_ms": round((first_take - first_push) * 1000, 1)
        if first_take and first_push else None,
        "t6_first_take_ms": round((first_take - first_push) * 1000, 1)
        if first_take and first_push else None,
        "ttfa_ms": first_chunk_ms,
        "request_to_first_take_ms": round((first_take - request_start) * 1000, 1)
        if first_take else None,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--trials", type=int, default=3)
    ap.add_argument("--device", default="CABLE Input")
    args = ap.parse_args()
    S4.setup_env()
    os.makedirs(RAW_DIR, exist_ok=True)

    shared = S4.SharedModel()
    backend = S4.make_backend(shared, "prefix")
    artifact = backend.prepare_conditioning(S4.reference_input())
    backend.load(artifact)
    backend.warmup("ru")
    phrases = S4.corpus()[: args.trials]
    device = find_device(args.device, kind="output")

    rows = []
    for preroll in PREROLLS_MS:
        sink = DeviceSink(device)
        for i, phrase in enumerate(phrases):
            rid = f"pre{preroll}-{i}"
            rows.append(run_request(backend, sink, phrase, rid, preroll, 2000 + i))
        # cancel with buffered data: old request must not leak into the new one
        from auraloom_stream.core.cancellation import CancelReason, CancelToken
        from auraloom_stream.core.types import SynthParams
        old, new = f"pre{preroll}-cancel-old", f"pre{preroll}-cancel-new"
        sink.begin(old)
        token = CancelToken()
        pushed_old = 0
        try:
            for chunk in backend.stream(phrases[0]["text"], phrases[0]["lang"],
                                        SynthParams.from_dict({"seed": 5}), token):
                sink.push(old, chunk.pcm)
                pushed_old += int(chunk.frames)
                if pushed_old > 4800:
                    token.cancel(CancelReason.SUPERSEDED)
        except Exception as exc:  # noqa: BLE001 - expected cancel outcome
            cancel_outcome = type(exc).__name__
        else:
            cancel_outcome = "no-exception"
        sink.finish(old)
        new_frames = 0
        try:
            for chunk in backend.stream(phrases[1]["text"], phrases[1]["lang"],
                                        SynthParams.from_dict({"seed": 6}), CancelToken()):
                sink.push(new, chunk.pcm)
                new_frames += int(chunk.frames)
                if new_frames > 4800:
                    break
        except Exception as exc:  # noqa: BLE001
            cancel_outcome += f"; new:{type(exc).__name__}"
        sink.finish(new)
        sink.wait_drained(timeout=30)
        rows.append({"kind": "cancel", "preroll_ms": preroll,
                     "cancel_outcome": cancel_outcome,
                     "old_pushed": pushed_old,
                     "old_consumed": sink.consumed_frames.get(old, 0),
                     "old_underruns": sink.underruns.get(old, 0),
                     "new_consumed": sink.consumed_frames.get(new, 0),
                     "dropped_frames": sink.dropped_frames})
        sink.close()

    def agg(preroll):
        req = [r for r in rows if r.get("preroll_ms") == preroll and "kind" not in r]
        return {
            "requests": len(req),
            "underruns_total": sum(r["underruns"] for r in req),
            "underruns_per_request": [r["underruns"] for r in req],
            "incomplete_requests": sum(1 for r in req if not r["complete"]),
            "pushed_frames": sum(r["pushed_frames"] for r in req),
            "consumed_frames": sum(r["consumed_frames"] for r in req),
            "preroll_delay_ms": S4.summary(
                r["preroll_delay_ms"] for r in req if r["preroll_delay_ms"] is not None),
            "t6_first_take_ms": S4.summary(
                r["t6_first_take_ms"] for r in req if r["t6_first_take_ms"] is not None),
            "ttfa_ms": S4.summary(
                r["ttfa_ms"] for r in req if r["ttfa_ms"] is not None),
            "request_to_first_take_ms": S4.summary(
                r["request_to_first_take_ms"] for r in req
                if r["request_to_first_take_ms"] is not None),
        }

    result = {"harness": "stage5_playback.py", "device": device,
              "device_name": __import__("sounddevice").query_devices(device)["name"],
              "threshold_note": ("pre-roll gates the start of device playback; "
                                 "underruns counted by the real callback ledger"),
              "abr": {str(p): agg(p) for p in PREROLLS_MS},
              "rows": rows,
              "chunk_loss": {
                  str(p): agg(p)["pushed_frames"] - agg(p)["consumed_frames"]
                  for p in PREROLLS_MS}}
    S4.write_json(os.path.join(RAW_DIR, "playback_preroll.json"), result)
    print(json.dumps({k: result[k] for k in ("device_name", "abr", "chunk_loss")},
                     ensure_ascii=False, indent=2)[:5000])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
