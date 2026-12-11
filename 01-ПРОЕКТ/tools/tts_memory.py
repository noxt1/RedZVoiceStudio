"""Release process-global TTS caches that outlive a model unload.

Lifetime-only helpers: they never change synthesis. The ZONOS3 speaker
encoders cache one resampler per encoder instance in a module-level
``functools.cache`` (``_get_resampler``). The cache is keyed by ``self``, so
every load/unload cycle keeps the whole encoder and its CUDA weights alive.

Measured on 2026-12-11 (RTX 5080, ZONOS3-Mini, 20 cycles): torch allocated
grew +43.6 MB per cycle and 1255 CUDA tensors stayed alive after unload;
clearing ``MECTFbankSpeakerEmbedding._get_resampler`` dropped the residual to
1 tensor / 0 MB and made allocated, reserved and per-process VRAM flat.
"""

from __future__ import annotations

# (module, class, cached method) for every known per-instance cache that
# keeps a speaker encoder (and its CUDA weights) alive forever.
_SPEAKER_ENCODER_CACHES = (
    ("zonos3.models.mect_speaker", "MECTFbankSpeakerEmbedding", "_get_resampler"),
    ("zonos3.models.speaker_cloning", "Qwen3SpeakerEmbedding", "_get_resampler"),
    ("zonos3.models.speaker_cloning", "W2VBertSVSpeakerEmbedding", "_get_resampler"),
)


def release_speaker_encoder_caches() -> list[str]:
    """Clear known global speaker-encoder caches. Returns cleared names."""
    import importlib

    cleared: list[str] = []
    for module_name, class_name, attr in _SPEAKER_ENCODER_CACHES:
        try:
            module = importlib.import_module(module_name)
            method = getattr(getattr(module, class_name), attr, None)
            cache_clear = getattr(method, "cache_clear", None)
            if cache_clear is not None:
                cache_clear()
                cleared.append(f"{module_name.split('.')[-1]}."
                                f"{class_name}.{attr}")
        except Exception:  # noqa: BLE001 - optional model dependency
            continue
    return cleared
