"""Stage 5 memory stability: at least 5 ZONOS3-Mini load/unload cycles.

Per cycle: VRAM/RAM before load, after load, peak during a short generation,
after unload, cold-load time, thread count. A hidden growth shows up as a
monotonic rise of the after-unload driver line or of the process RSS.

Usage (zonos-venv Python, from ``01-ПРОЕКТ``)::

    python experiments/stage5_full_pipeline_validation/stage5_memory.py --cycles 5
"""

from __future__ import annotations

import argparse
import gc
import os
import sys
import threading
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.abspath(os.path.join(HERE, "..", ".."))
if os.path.join(PROJECT, "experiments") not in sys.path:
    sys.path.insert(0, os.path.join(PROJECT, "experiments"))

from stage4_runtime_validation import stage4_common as S4   # noqa: E402

OUT_ROOT = os.environ.get("AURALOOM_STAGE5_OUT",
                          r"B:\Auraloom-Stage5-Runtime-2026-12-11")
RAW_DIR = os.path.join(OUT_ROOT, "raw")


def process_ram() -> dict:
    try:
        import psutil
        p = psutil.Process()
        return {"rss_mb": round(p.memory_info().rss / 2**20, 1),
                "threads": p.num_threads()}
    except Exception:  # noqa: BLE001
        return {}


def cleanup(shared) -> None:
    import torch
    shared.lm, shared.assets = None, None
    gc.collect()
    if torch.cuda.is_available():
        torch.cuda.empty_cache()
        torch.cuda.ipc_collect()
        torch.cuda.synchronize()
    gc.collect()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cycles", type=int, default=5)
    args = ap.parse_args()
    S4.setup_env()
    os.makedirs(RAW_DIR, exist_ok=True)
    from auraloom_stream.core.cancellation import CancelToken
    from auraloom_stream.core.types import SynthParams

    cycles = []
    for i in range(args.cycles):
        gc.collect()
        before = {**S4.memory_snapshot(), **process_ram()}
        shared = S4.SharedModel()
        t0 = time.perf_counter()
        shared.ensure()
        load_ms = round((time.perf_counter() - t0) * 1000, 1)
        after_load = {**S4.memory_snapshot(), **process_ram()}
        backend = S4.make_backend(shared, "prefix")
        artifact = backend.prepare_conditioning(S4.reference_input())
        backend.load(artifact)
        backend.warmup("ru")
        S4.reset_peak()
        chunks = 0
        for chunk in backend.stream("Мы встретимся у старого моста через час.",
                                    "ru", SynthParams.from_dict({"seed": 31 + i}),
                                    CancelToken()):
            chunks += 1
        peak = {**S4.torch_memory(), **S4.nvidia_smi()}
        backend.unload()
        cleanup(shared)
        after_unload = {**S4.memory_snapshot(), **process_ram()}
        cycles.append({"cycle": i, "cold_load_ms": load_ms, "chunks": chunks,
                       "before": before, "after_load": after_load,
                       "peak": peak, "after_unload": after_unload})
        print(f"cycle {i}: load {load_ms} ms, chunks {chunks}, "
              f"driver {before.get('driver_used_mb')} -> "
              f"{after_load.get('driver_used_mb')} -> "
              f"{after_unload.get('driver_used_mb')} MB, "
              f"rss {before.get('rss_mb')} -> {after_unload.get('rss_mb')} MB, "
              f"threads {after_unload.get('threads')}", flush=True)

    driver_after = [c["after_unload"].get("driver_used_mb") for c in cycles]
    rss_after = [c["after_unload"].get("rss_mb") for c in cycles]
    result = {
        "cycles": cycles,
        "summary": {
            "cycles": len(cycles),
            "cold_load_ms": S4.summary(c["cold_load_ms"] for c in cycles),
            "driver_after_unload_mb": driver_after,
            "driver_growth_mb": (driver_after[-1] - driver_after[0])
            if driver_after and None not in driver_after else None,
            "rss_after_unload_mb": rss_after,
            "rss_growth_mb": round(rss_after[-1] - rss_after[0], 1)
            if rss_after and None not in rss_after else None,
            "threads_after_unload": [c["after_unload"].get("threads") for c in cycles],
        },
    }
    S4.write_json(os.path.join(RAW_DIR, "memory_stability.json"), result)
    print("SUMMARY", result["summary"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
