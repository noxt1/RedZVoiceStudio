"""Prove the residual speaker-encoder tensors are held by functools.cache."""
from __future__ import annotations

import gc
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.abspath(os.path.join(HERE, "..", ".."))
if os.path.join(PROJECT, "experiments") not in sys.path:
    sys.path.insert(0, os.path.join(PROJECT, "experiments"))

from stage4_runtime_validation import stage4_common as S4  # noqa: E402


def census() -> tuple[int, float]:
    import torch

    tensors = [o for o in gc.get_objects() if isinstance(o, torch.Tensor)]
    total = 0
    for t in tensors:
        try:
            total += t.untyped_storage().nbytes()
        except Exception:  # noqa: BLE001
            total += t.element_size() * t.nelement()
    return len(tensors), round(total / 2**20, 1)


def main() -> int:
    S4.setup_env()
    import torch

    gc.collect()
    shared = S4.SharedModel().ensure()
    backend = S4.make_backend(shared, "prefix")
    artifact = backend.prepare_conditioning(S4.reference_input())
    backend.load(artifact)
    backend.unload()
    shared.lm, shared.assets = None, None
    del backend, artifact, shared
    gc.collect()
    torch.cuda.empty_cache()
    torch.cuda.ipc_collect()
    gc.collect()
    print("after unload:", census(), "allocated", torch.cuda.memory_allocated() / 2**20)

    from zonos3.models.mect_speaker import MECTFbankSpeakerEmbedding

    print("cache_info before:", MECTFbankSpeakerEmbedding._get_resampler.cache_info())
    MECTFbankSpeakerEmbedding._get_resampler.cache_clear()
    gc.collect()
    torch.cuda.empty_cache()
    gc.collect()
    print("after cache_clear:", census(),
          "allocated", torch.cuda.memory_allocated() / 2**20)
    print("cache_info after:", MECTFbankSpeakerEmbedding._get_resampler.cache_info())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
