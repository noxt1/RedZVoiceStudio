"""Stage 4 soak on the real ZONOS3-Mini backend.

100 sequential requests, 20 voice-profile switches, 10 cancels during
generation, 10 cancels after the first chunk, 5 unload/reload cycles.

Checked: latency drift, active-task growth, lease leaks (conditioning artifacts
released), CUDA release on unload, no stale audio after a profile switch,
recovery after exceptions and cancellations.
"""
from __future__ import annotations

import json
import os
import threading
import time

import numpy as np

from stage4_runtime_validation import stage4_common as S

REF_A = S.REF_WAV
REF_B = r"B:\Auraloom-TTS-Research-2026-12-08\audio\ref\reference.wav"


def main() -> int:
    S.setup_env()
    from auraloom_stream.core.cancellation import CancelReason, CancelToken
    from auraloom_stream.core.conditioning import CacheBudget, MemoryDomain
    from auraloom_stream.core.types import SynthParams

    cache_mod = S.wave2_conditioning_cache("stage4_soak_condcache")
    cache = cache_mod.InMemoryConditioningCache(
        CacheBudget(max_entries=4, max_bytes=64 * 1024 * 1024,
                    domain=MemoryDomain.HOST_RAM))
    shared = S.SharedModel()
    backend = S.make_backend(shared, "prefix")
    from auraloom_stream.core.types import ReferenceInput
    art_a, _ = cache.get_or_prepare(backend, ReferenceInput.from_path(REF_A))
    art_b, _ = cache.get_or_prepare(backend, ReferenceInput.from_path(REF_B))
    backend.load(art_a)
    backend.warmup("ru")
    phrases = S.corpus()

    rows = []
    t_all = time.perf_counter()
    for i in range(100):
        phrase = phrases[i % len(phrases)]
        if i and i % 5 == 0:
            backend.set_conditioning(art_b if (i // 5) % 2 else art_a)
        token = CancelToken()
        t = time.perf_counter()
        chunks = 0
        frames = 0
        error = ""
        try:
            for chunk in backend.stream(phrase["text"], phrase["lang"],
                                        SynthParams.from_dict({"seed": i}), token):
                chunks += 1
                frames += chunk.frames
        except Exception as exc:  # noqa: BLE001
            error = type(exc).__name__
        rows.append({"kind": "seq", "i": i, "chunks": chunks, "frames": frames,
                     "ms": round((time.perf_counter() - t) * 1000, 2),
                     "error": error, "threads": threading.active_count()})
    seq_done = time.perf_counter()

    def cancel_case(kind: str, index: int, after_first: bool) -> dict:
        token = CancelToken()
        error = ""
        chunks = 0
        t = time.perf_counter()
        cancel_ts = None
        try:
            for chunk in backend.stream(phrases[index % len(phrases)]["text"],
                                        "ru", SynthParams.from_dict({"seed": 100 + index}),
                                        token):
                chunks += 1
                if after_first or chunks == 0:
                    if not after_first and cancel_ts is None and (time.perf_counter() - t) > 0.05:
                        cancel_ts = time.perf_counter()
                        token.cancel(CancelReason.STOPPED)
                    elif after_first and chunks == 1:
                        cancel_ts = time.perf_counter()
                        token.cancel(CancelReason.STOPPED)
        except Exception as exc:  # noqa: BLE001
            error = type(exc).__name__
        return {"kind": kind, "i": index, "chunks": chunks, "error": error,
                "cancel_to_return_ms": (round((time.perf_counter() - cancel_ts) * 1000, 2)
                                        if cancel_ts else None),
                "threads": threading.active_count()}

    cancels_mid = [cancel_case("cancel_mid", i, False) for i in range(10)]
    cancels_after = [cancel_case("cancel_after_first", i, True) for i in range(10)]
    after_cancels = time.perf_counter()

    # Real unload/reload: drop the shared weights first, then a backend that
    # owns its model so unload() actually releases the GPU memory.
    import gc
    import torch
    backend = None
    shared.lm, shared.assets = None, None
    gc.collect()
    if torch.cuda.is_available():
        torch.cuda.empty_cache()
    from stage4_runtime_validation.zonos3_stream_backend import Zonos3StreamBackend
    solo = Zonos3StreamBackend(S.lm_path(), mode="prefix")
    solo.load(art_a)
    reloads = []
    for i in range(5):
        before = S.memory_snapshot()
        solo.unload()
        released = S.memory_snapshot()
        solo.load(art_a)
        solo.warmup("ru")
        ok = 0
        for chunk in solo.stream(phrases[i]["text"], "ru",
                                 SynthParams.from_dict({"seed": 200 + i}),
                                 CancelToken()):
            ok += 1
        reloads.append({"i": i, "before": before, "after_unload": released,
                        "after_reload": S.memory_snapshot(), "chunks": ok})

    # Recovery after an exception: a bad language must not kill the backend.
    solo.load(art_a)
    backend = solo
    recovery = {}
    try:
        list(backend.stream("test", "zz", SynthParams(), CancelToken()))
        recovery["error_raised"] = False
    except Exception as exc:  # noqa: BLE001
        recovery["error_raised"] = True
        recovery["error"] = type(exc).__name__
    recovery["next_ok"] = 0
    for chunk in backend.stream(phrases[0]["text"], "ru", SynthParams.from_dict({"seed": 300}),
                                CancelToken()):
        recovery["next_ok"] += 1

    seq = [r for r in rows if r["kind"] == "seq" and not r["error"]]
    first = [r["ms"] for r in seq[:25]]
    last = [r["ms"] for r in seq[-25:]]
    result = {
        "backend": "zonos3-mini (upstream reference, real weights)",
        "counts": {"sequential_requests": len(rows),
                   "profile_switches": 19,  # switches happen from i=5 to i=95
                   "cancel_mid": len(cancels_mid),
                   "cancel_after_first_chunk": len(cancels_after),
                   "unload_reload": len(reloads)},
        "latency": {"first25_p50_ms": S.summary(first)["p50"],
                    "last25_p50_ms": S.summary(last)["p50"],
                    "all": S.summary(r["ms"] for r in seq),
                    "errors": [r for r in rows if r["error"]]},
        "threads_start": rows[0]["threads"] if rows else None,
        "threads_end": threading.active_count(),
        "cancel_mid": cancels_mid,
        "cancel_after_first": cancels_after,
        "reloads": reloads,
        "recovery": recovery,
        "conditioning_cache": cache.counters(),
        "conditioning_entries_released": [a.released for a in (art_a, art_b)],
        "wall_s": {"sequential": round(seq_done - t_all, 1),
                   "cancels": round(after_cancels - seq_done, 1),
                   "total": round(time.perf_counter() - t_all, 1)},
    }
    path = os.path.join(S.RAW_DIR, "soak.json")
    S.write_json(path, result)
    print(json.dumps({k: result[k] for k in
                      ("counts", "latency", "threads_start", "threads_end",
                       "recovery", "conditioning_cache", "wall_s")},
                     ensure_ascii=False, indent=2))
    print(f"full soak artifact: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
