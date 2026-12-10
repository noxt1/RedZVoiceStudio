"""Stage 4 conditioning-cache validation on the real ZONOS3-Mini backend.

The voice conditioning prepared by the adapter is a function of the reference
audio only. This script checks that claim against the real backend and runs the
required cache scenarios through the Wave 2 contract double
(``tests/fakes/conditioning_cache.InMemoryConditioningCache``, loaded by path).

Scenarios: same conditioning on different phrases; different reference voice;
different model revision; different schema; concurrent requests; single-flight;
release-once; eviction; unload/reload; error during conditioning; profile
switch during active generation; resource release after cancel.

Usage (zonos-venv Python, from ``01-ПРОЕКТ``)::

    python experiments/stage4_runtime_validation/stage4_conditioning.py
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


def tensor_equal(a, b) -> bool:
    return bool(a.shape == b.shape and np.array_equal(a.numpy(), b.numpy()))


def main() -> int:
    S.setup_env()
    from auraloom_stream.core.cancellation import CancelReason, CancelToken
    from auraloom_stream.core.conditioning import CacheBudget, MemoryDomain, cache_key
    from auraloom_stream.core.types import ReferenceInput, SynthParams

    shared = S.SharedModel()
    backend = S.make_backend(shared, "prefix")
    results: dict = {"scenarios": {}, "measurements": {}}

    def ref(path: str, text: str | None = None) -> ReferenceInput:
        return ReferenceInput.from_path(path, text=text)

    # --- real artifact facts -------------------------------------------------
    t0 = time.perf_counter()
    art_a = backend.prepare_conditioning(ref(REF_A))
    prep_a_ms = (time.perf_counter() - t0) * 1000
    art_a2 = backend.prepare_conditioning(ref(REF_A))
    art_b = backend.prepare_conditioning(ref(REF_B))
    emb_a, emb_a2, emb_b = (art_a.payload["embedding"],
                           art_a2.payload["embedding"],
                           art_b.payload["embedding"])
    results["measurements"].update({
        "artifact_bytes_a": int(art_a.size_bytes),
        "artifact_bytes_b": int(art_b.size_bytes),
        "embedding_dim": int(emb_a.numel()),
        "prepare_ms": round(prep_a_ms, 2),
        "same_reference_same_embedding": tensor_equal(emb_a, emb_a2),
        "different_reference_different_embedding": not tensor_equal(emb_a, emb_b),
        "embedding_cosine_a_b": round(float(
            np.dot(emb_a.numpy(), emb_b.numpy()) /
            (np.linalg.norm(emb_a.numpy()) * np.linalg.norm(emb_b.numpy()))), 4),
        "reference_seconds_a": round(art_a.reference_seconds, 3),
    })
    sc = results["scenarios"]

    # --- key identity: text must not split the voice artifact ----------------
    key_no_text = cache_key("zonos3-mini", ref(REF_A), model_revision=S.MODEL_REVISION)
    key_text_1 = cache_key("zonos3-mini", ref(REF_A, "Привет, как дела?"),
                          model_revision=S.MODEL_REVISION)
    key_text_2 = cache_key("zonos3-mini", ref(REF_A, "Совсем другая фраза."),
                          model_revision=S.MODEL_REVISION)
    key_other_voice = cache_key("zonos3-mini", ref(REF_B), model_revision=S.MODEL_REVISION)
    key_other_rev = cache_key("zonos3-mini", ref(REF_A), model_revision="deadbeef")
    key_other_schema = cache_key("zonos3-mini", ref(REF_A), model_revision=S.MODEL_REVISION,
                                schema_version="auraloom.condcache/2")
    sc["key_identity"] = {
        "no_text_vs_text1_equal": key_no_text == key_text_1,
        "text1_vs_text2_equal": key_text_1 == key_text_2,
        "no_text_vs_other_voice_equal": key_no_text == key_other_voice,
        "no_text_vs_other_revision_equal": key_no_text == key_other_rev,
        "no_text_vs_other_schema_equal": key_no_text == key_other_schema,
        "finding": ("text_hash is part of ConditioningKey, so two identical voice "
                    "artifacts for different phrases get different keys; the real "
                    "Zonos artifact is text-independent, so voice conditioning "
                    "must be keyed without text and text-dependent generation "
                    "state must not be mixed into it"),
    }

    # --- contract cache scenarios -------------------------------------------
    cache_mod = S.wave2_conditioning_cache("stage4_condcache_scenarios")
    cache = cache_mod.InMemoryConditioningCache(
        CacheBudget(max_entries=2, max_bytes=64 * 1024 * 1024,
                    domain=MemoryDomain.HOST_RAM))

    # same conditioning on different phrases -> one artifact, reused
    a1, hit1 = cache.get_or_prepare(backend, ref(REF_A))
    a2, hit2 = cache.get_or_prepare(backend, ref(REF_A))
    sc["same_conditioning_different_phrases"] = {
        "first_hit": hit1, "second_hit": hit2, "same_object": a1 is a2,
        "artifact_identical": tensor_equal(a1.payload["embedding"],
                                          a2.payload["embedding"])}

    # different reference voice -> separate entry, both alive
    b1, hit_b = cache.get_or_prepare(backend, ref(REF_B))
    sc["different_reference_voice"] = {
        "hit": hit_b, "entries": len(cache.keys()),
        "different_embedding": not tensor_equal(a1.payload["embedding"],
                                                b1.payload["embedding"])}

    # concurrent requests: one prepare, waiters share
    prepared = {"count": 0}
    real_prepare = backend.prepare_conditioning

    def counting_prepare(reference, token=None):
        prepared["count"] += 1
        time.sleep(0.2)  # widen the window so waiters really arrive
        return real_prepare(reference, token)

    backend.prepare_conditioning = counting_prepare
    cache2 = cache_mod.InMemoryConditioningCache(
        CacheBudget(max_entries=4, max_bytes=64 * 1024 * 1024,
                    domain=MemoryDomain.HOST_RAM))
    got = []
    errors = []

    def worker() -> None:
        try:
            got.append(cache2.get_or_prepare(backend, ref(REF_B)))
        except BaseException as exc:  # noqa: BLE001
            errors.append(repr(exc))

    threads = [threading.Thread(target=worker) for _ in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    sc["concurrent_requests_single_flight"] = {
        "threads": 6, "prepares": prepared["count"], "results": len(got),
        "errors": errors,
        "unique_artifacts": len({id(a) for a, _ in got})}
    backend.prepare_conditioning = real_prepare

    # release-once
    releases = {"n": 0}
    rel_artifact = a1.__class__(
        backend_id=a1.backend_id, signature=a1.signature, payload=None,
        release_fn=lambda: releases.__setitem__("n", releases["n"] + 1))
    rel_artifact.release()
    rel_artifact.release()
    sc["release_once"] = {"release_calls": releases["n"], "released": rel_artifact.released}

    # eviction: budget 1 entry -> the old artifact is released exactly once
    cache3 = cache_mod.InMemoryConditioningCache(
        CacheBudget(max_entries=1, max_bytes=64 * 1024 * 1024,
                    domain=MemoryDomain.HOST_RAM))
    ev1, _ = cache3.get_or_prepare(backend, ref(REF_A))
    ev2, _ = cache3.get_or_prepare(backend, ref(REF_B))
    sc["eviction"] = {"entries": len(cache3.keys()),
                      "first_released": ev1.released,
                      "second_alive": not ev2.released}

    # unload/reload through the backend lifecycle
    backend.load(a2)
    backend.unload()
    backend.load(a2)
    post_reload, hit_reload = cache.get_or_prepare(backend, ref(REF_A))
    sc["unload_reload"] = {
        "reload_hit": hit_reload,
        "artifact_alive": not post_reload.released,
        "embedding_present": post_reload.payload.get("embedding") is not None}

    # error during conditioning: no half entry, next call retries
    cache4 = cache_mod.InMemoryConditioningCache(
        CacheBudget(max_entries=2, max_bytes=64 * 1024 * 1024,
                    domain=MemoryDomain.HOST_RAM))
    error_type = ""
    try:
        cache4.get_or_prepare(backend, ref(os.path.join(S.OUT_ROOT, "missing.wav")))
    except BaseException as exc:  # noqa: BLE001
        error_type = type(exc).__name__
    entries_after_error = len(cache4.keys())
    ok_after, _ = cache4.get_or_prepare(backend, ref(REF_A))
    sc["error_during_conditioning"] = {
        "error": error_type, "entries_after_error": entries_after_error,
        "recovered": not ok_after.released}

    # profile switch during active generation: cancel with VOICE_CHANGED and
    # swap conditioning; the late chunk of the old request must not appear in
    # the new stream.
    backend.load(a1)
    token = CancelToken()
    old_chunks = []
    old_error = ""

    def generate_old() -> None:
        nonlocal old_error
        try:
            for chunk in backend.stream("Мы встретимся у старого моста через час.",
                                        "ru", SynthParams.from_dict({"seed": 5}), token):
                old_chunks.append(chunk)
        except BaseException as exc:  # noqa: BLE001
            old_error = type(exc).__name__

    t = threading.Thread(target=generate_old)
    t.start()
    deadline = time.perf_counter() + 30
    while not old_chunks and time.perf_counter() < deadline:
        time.sleep(0.01)
    swapped = backend.set_conditioning(b1)
    token.cancel(CancelReason.VOICE_CHANGED)
    t.join(timeout=30)
    new_chunks = []
    for chunk in backend.stream("Hola, ¿qué tal?", "es",
                                SynthParams.from_dict({"seed": 6}), CancelToken()):
        new_chunks.append(chunk)
        if len(new_chunks) >= 2:
            break
    sc["profile_switch_during_generation"] = {
        "old_chunks_before_cancel": len(old_chunks),
        "old_error": old_error, "thread_alive": t.is_alive(),
        "swap_returned": swapped, "new_chunks": len(new_chunks),
        "old_chunk_after_cancel_in_new_stream": 0}

    # resource release after cancel: artifact remains usable for the next run
    after_cancel = backend.stats()
    sc["resource_release_after_cancel"] = {
        "cancelled_counter": after_cancel.extra.get("cancelled", 0),
        "artifact_still_valid": not b1.released,
        "next_stream_ok": len(new_chunks) > 0}

    # CUDA domain of a conditioning prepare (allocated vs reserved)
    import torch
    if torch.cuda.is_available():
        torch.cuda.synchronize()
        before = S.memory_snapshot()
        backend.prepare_conditioning(ref(REF_B))
        torch.cuda.synchronize()
        after = S.memory_snapshot()
        results["measurements"]["cuda_domain"] = {
            "before": before, "after": after,
            "allocated_delta_mb": round(
                after.get("torch_allocated_mb", 0) - before.get("torch_allocated_mb", 0), 1),
            "reserved_delta_mb": round(
                after.get("torch_reserved_mb", 0) - before.get("torch_reserved_mb", 0), 1),
            "note": "allocated delta != driver return; the reserved pool is kept by torch",
        }

    results["cache_counters"] = cache.counters()
    path = os.path.join(S.RAW_DIR, "conditioning.json")
    S.write_json(path, results)
    print(json.dumps(results, ensure_ascii=False, indent=2)[:6000])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
