"""Product integration of the Zonos prefix decoder (Stage 6, experimental).

Two generation modes behind the existing ``TtsBackend`` contract:

* ``full`` - the verified fallback (whole clause through the HF port).
* ``prefix`` - the prefix decoder ported onto the installed HF port,
  preferred in the owner's experimental configuration. The owner reported no
  significant audible difference or degradation; that is not statistical
  proof of superiority (D-36 stays INCONCLUSIVE).

Provenance (kept with the code):
- ``hf_prefix.py``: row-driven loop mirrors ``Zonos3MiniForTextToSpeech.
  generate_rows`` of the installed HF port (Apache-2.0); ``HFISTFTStream`` is
  the HF-codec twin of the upstream MIT iSTFT stream (Zyphra/ZONOS3-Mini
  ``77a3baf``, Copyright (c) 2026 Zyphra, Inc.).
- ``stream_fallback.py``: MIT-licensed upstream fallbacks (same source).

Nothing here imitates streaming: ``available()`` is a real capability check
and ``stream()`` yields only fragments the prefix decoder actually produced.
"""

from __future__ import annotations

import numpy as np

from .hf_prefix import (HFISTFTStream, PrefixStreamSession,  # noqa: F401
                        generate_rows_iter, make_sampling, stream_settings)

#: Required attributes of the loaded HF port for the prefix path.
_REQUIRED = ("config", "lm", "codec", "build_prompt", "_condition_ids",
             "normalize_text", "_language")


def available(model) -> tuple[bool, str]:
    """Honest capability probe of a loaded model (never a flag guess)."""
    if model is None:
        return False, "model is not loaded"
    missing = [name for name in _REQUIRED if not hasattr(model, name)]
    if missing:
        return False, "model lacks: " + ", ".join(missing)
    try:
        import torch  # noqa: F401
        from torch.nn import functional  # noqa: F401
    except Exception as exc:  # noqa: BLE001
        return False, f"torch unavailable: {exc}"
    return True, ""


def stream(backend, text: str, lang: str, params: dict | None = None):
    """Yield prefix-decoded PCM fragments (float32, native codec rate)."""
    model = backend.model
    ok, why = available(model)
    if not ok:
        raise RuntimeError(f"prefix streaming unavailable: {why}")
    lang_code = model._language(lang)
    normalized = model.normalize_text(text, lang_code, True)
    generation = model.config.generation
    condition_ids = model._condition_ids(None, None)
    cond, twin, silence = model.build_prompt(
        normalized,
        speaker_embedding=backend._emb,
        condition_ids=condition_ids,
        silence_prefill_frames=int(generation["silence_prefill_frames"]),
        speaker_cfg=False,
    )
    seed = int((params or {}).get("seed") or 1234)
    # Bounded generation: without a cap a missed EOS runs until the model's
    # sequence limit (measured: 120 s of audio for one sentence). The bound
    # is generous for speech (~0.05 s of audio per row) and still finite.
    words = len(str(text).split())
    prompt_len = len(cond.rows) + (0 if twin is None else len(twin.rows))
    max_rows = min(int(model.config.lm["max_seqlen"]) - prompt_len - 8,
                   max(32, 8 + words * 8))
    session = PrefixStreamSession(
        model, cond, twin, sampling=make_sampling(model, params or {}),
        seed=seed, prefill_rows=silence, settings=stream_settings(),
        max_new_frames=max_rows)
    try:
        for pcm, _meta in session.run():
            yield np.asarray(pcm, dtype=np.float32).reshape(-1)
    finally:
        session.close()


__all__ = ["available", "stream", "PrefixStreamSession", "HFISTFTStream",
           "generate_rows_iter", "make_sampling", "stream_settings"]
