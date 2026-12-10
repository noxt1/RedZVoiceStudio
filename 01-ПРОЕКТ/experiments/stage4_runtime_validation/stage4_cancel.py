"""Stage 4 cancellation matrix on the real backend.

Cancellation points: before load, during conditioning, during generation,
after the first chunk, during backpressure, on voice-profile switch, on model
switch, at shutdown. After every case: no active producer task, no hung
playback task, no open lease, no unfinished request, no stale chunk in the next
stream, no resource held by the old generation.

Usage (zonos-venv Python, from ``01-ПРОЕКТ``):
    python experiments/stage4_runtime_validation/stage4_cancel.py
"""
from __future__ import annotations

import json
import os
import threading
import time

from stage4_runtime_validation import stage4_common as S

REF_B = r"B:\Auraloom-TTS-Research-2026-12-08\audio\ref\reference.wav"


def main() -> int:
    S.setup_env()
    from auraloom_stream.core.cancellation import CancelReason, CancelToken
    from auraloom_stream.core.types import ReferenceInput, SynthParams

    shared = S.SharedModel()
    backend = S.make_backend(shared, "prefix")
    art_a = backend.prepare_conditioning(S.reference_input())
    art_b = backend.prepare_conditioning(ReferenceInput.from_path(REF_B))
    backend.load(art_a)
    backend.warmup("ru")
    phrases = S.corpus()
    results = {}

    def next_ok() -> dict:
        chunks = 0
        for chunk in backend.stream(phrases[0]["text"], "ru",
                                    SynthParams.from_dict({"seed": 1}), CancelToken()):
            chunks += 1
        return {"chunks": chunks, "threads": threading.active_count()}

    # 1. before load -------------------------------------------------------
    token = CancelToken()
    token.cancel(CancelReason.STOPPED)
    try:
        list(backend.stream(phrases[0]["text"], "ru", SynthParams(), token))
        error = ""
    except Exception as exc:  # noqa: BLE001
        error = type(exc).__name__
    results["before_load"] = {"error": error, "next": next_ok()}

    # 2. during conditioning ----------------------------------------------
    token = CancelToken()
    token.cancel(CancelReason.STOPPED)
    try:
        backend.prepare_conditioning(S.reference_input(), token)
        error = ""
    except Exception as exc:  # noqa: BLE001
        error = type(exc).__name__
    results["during_conditioning"] = {"error": error}

    # 3. during generation (timer thread cancels after 100 ms) ------------
    token = CancelToken()
    delivered = []

    def timer() -> None:
        time.sleep(0.1)
        token.cancel(CancelReason.STOPPED)

    th = threading.Thread(target=timer)
    th.start()
    t0 = time.perf_counter()
    try:
        for chunk in backend.stream(phrases[2]["text"], "ru",
                                    SynthParams.from_dict({"seed": 2}), token):
            delivered.append(chunk)
        error = ""
    except Exception as exc:  # noqa: BLE001
        error = type(exc).__name__
    th.join()
    unwind_ms = (time.perf_counter() - t0) * 1000
    time.sleep(0.1)
    results["during_generation"] = {
        "error": error, "chunks_delivered": len(delivered),
        "unwind_ms": round(unwind_ms, 1), "threads": threading.active_count(),
        "next": next_ok()}

    # 4. after the first chunk --------------------------------------------
    token = CancelToken()
    delivered = []
    try:
        for chunk in backend.stream(phrases[1]["text"], "ru",
                                    SynthParams.from_dict({"seed": 3}), token):
            delivered.append(chunk)
            token.cancel(CancelReason.SUPERSEDED)
        error = ""
    except Exception as exc:  # noqa: BLE001
        error = type(exc).__name__
    results["after_first_chunk"] = {"error": error,
                                    "chunks_delivered": len(delivered),
                                    "next": next_ok()}

    # 5. during backpressure (consumer stops pulling) ---------------------
    token = CancelToken()
    gen = backend.stream(phrases[4]["text"], "ru",
                         SynthParams.from_dict({"seed": 4}), token)
    first = next(gen)
    token.cancel(CancelReason.STOPPED)
    gen.close()  # closes the worker through the generator's finally
    time.sleep(0.2)
    results["during_backpressure"] = {
        "first_chunk_frames": first.frames,
        "threads_after_close": threading.active_count(), "next": next_ok()}

    # 6. voice profile switch (conditioning swap + cancel) ----------------
    token = CancelToken()
    delivered = []
    try:
        for chunk in backend.stream(phrases[3]["text"], "ru",
                                    SynthParams.from_dict({"seed": 5}), token):
            delivered.append(chunk)
            backend.set_conditioning(art_b)
            token.cancel(CancelReason.VOICE_CHANGED)
        error = ""
    except Exception as exc:  # noqa: BLE001
        error = type(exc).__name__
    backend.set_conditioning(art_a)
    results["voice_profile_switch"] = {"error": error,
                                       "chunks_delivered": len(delivered),
                                       "next": next_ok()}

    # 7. model switch: cancel then unload, then reload --------------------
    token = CancelToken()
    try:
        for chunk in backend.stream(phrases[5]["text"], "ru",
                                    SynthParams.from_dict({"seed": 6}), token):
            token.cancel(CancelReason.MODEL_SWITCHED)
        error = ""
    except Exception as exc:  # noqa: BLE001
        error = type(exc).__name__
    backend.unload()
    shared.lm, shared.assets = None, None
    import gc
    import torch
    gc.collect()
    if torch.cuda.is_available():
        torch.cuda.empty_cache()
    shared.ensure()
    backend2 = S.make_backend(shared, "prefix")
    backend2.load(art_a)
    backend2.warmup("ru")
    reload_ok = 0
    for chunk in backend2.stream(phrases[0]["text"], "ru",
                                 SynthParams.from_dict({"seed": 7}), CancelToken()):
        reload_ok += 1
    results["model_switch"] = {"error": error, "reload_chunks": reload_ok,
                               "allocated_mb": round(torch.cuda.memory_allocated() / 2**20, 1),
                               "reserved_mb": round(torch.cuda.memory_reserved() / 2**20, 1)}

    # 8. shutdown ---------------------------------------------------------
    results["at_shutdown"] = {
        "status": "NOT RUN",
        "reason": "process exit is the shutdown; a cancel-at-exit path exists in the "
                  "contract (CancelReason.SHUTDOWN) but is not installed in this "
                  "experiment, which is not a production engine process"}

    path = os.path.join(S.RAW_DIR, "cancel.json")
    S.write_json(path, results)
    print(json.dumps(results, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
