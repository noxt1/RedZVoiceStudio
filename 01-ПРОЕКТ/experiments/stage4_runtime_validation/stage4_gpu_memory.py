"""Stage 4 GPU memory report: allocated vs reserved vs driver, per phase.

Phases: before load, after model load, after conditioning, during generation
(sampled), after completion, after cancel, after unload, after reload.
The driver number (nvidia-smi) is reported separately from torch's
allocated/reserved - a decrease in ``allocated`` is never presented as a full
driver return.
"""
from __future__ import annotations

import json
import os
import threading
import time

import numpy as np

from stage4_runtime_validation import stage4_common as S


def main() -> int:
    S.setup_env()
    from auraloom_stream.core.cancellation import CancelReason, CancelToken
    from auraloom_stream.core.types import SynthParams

    phases: dict = {}
    phases["before_load"] = S.memory_snapshot()
    shared = S.SharedModel().ensure()
    phases["after_model_load"] = S.memory_snapshot()
    backend = S.make_backend(shared, "prefix")
    artifact = backend.prepare_conditioning(S.reference_input())
    phases["after_conditioning"] = S.memory_snapshot()
    backend.load(artifact)
    backend.warmup("ru")
    phases["after_warmup"] = S.memory_snapshot()
    S.reset_peak()

    samples = []
    stop = threading.Event()

    def sampler() -> None:
        while not stop.is_set():
            samples.append({"t": time.perf_counter(), **S.torch_memory(),
                            **{k: v for k, v in S.nvidia_smi().items()
                               if k == "driver_used_mb"}})
            time.sleep(0.05)

    th = threading.Thread(target=sampler, daemon=True)
    th.start()
    token = CancelToken()
    chunks = 0
    for chunk in backend.stream("Вчера вечером мы долго шли по берегу реки.",
                                "ru", SynthParams.from_dict({"seed": 21}), token):
        chunks += 1
    stop.set()
    th.join(timeout=2)
    phases["after_completion"] = S.memory_snapshot()
    generation = {
        "driver_used_max_mb": max((s.get("driver_used_mb", 0) for s in samples), default=0),
        "allocated_max_mb": max((s.get("torch_allocated_mb", 0) for s in samples), default=0),
        "reserved_max_mb": max((s.get("torch_reserved_mb", 0) for s in samples), default=0),
        "samples": len(samples), "chunks": chunks,
    }

    # cancel mid-generation
    token = CancelToken()
    cancelled_error = ""
    try:
        for i, chunk in enumerate(backend.stream(
                "Старый рыбак рассказал нам, что в этой бухте всегда много рыбы.",
                "ru", SynthParams.from_dict({"seed": 22}), token)):
            if i == 0:
                token.cancel(CancelReason.STOPPED)
    except Exception as exc:  # noqa: BLE001
        cancelled_error = type(exc).__name__
    phases["after_cancel"] = S.memory_snapshot()

    backend.unload()
    phases["after_unload"] = S.memory_snapshot()
    shared.lm, shared.assets = None, None
    import gc
    import torch
    gc.collect()
    if torch.cuda.is_available():
        torch.cuda.empty_cache()
        torch.cuda.ipc_collect()
    torch.cuda.synchronize()
    phases["after_unload_full"] = S.memory_snapshot()

    shared.ensure()
    backend2 = S.make_backend(shared, "prefix")
    backend2.load(artifact)
    phases["after_reload"] = S.memory_snapshot()

    result = {"phases": phases, "generation": generation,
              "cancel_error": cancelled_error,
              "note": ("torch allocated/reserved and nvidia-smi used are different "
                       "domains; the driver number includes the CUDA context and "
                       "other processes")}
    path = os.path.join(S.RAW_DIR, "gpu_memory.json")
    S.write_json(path, result)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
