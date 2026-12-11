"""Identify what keeps Zonos tensors alive after unload (Stage 5.2).

Loads the shared model once, unloads it, drops the harness references,
collects, then walks ``gc.get_referrers`` upward from a residual tensor and
prints the chain. No generation is run.

Usage (zonos-venv Python, from ``01-ПРОЕКТ``)::

    python experiments/stage5_2_r03_memory/r03_memory_refs.py
"""

from __future__ import annotations

import gc
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.abspath(os.path.join(HERE, "..", ".."))
if os.path.join(PROJECT, "experiments") not in sys.path:
    sys.path.insert(0, os.path.join(PROJECT, "experiments"))

from stage4_runtime_validation import stage4_common as S4  # noqa: E402


def _short(obj, limit: int = 140) -> str:
    try:
        text = repr(obj)
    except Exception:  # noqa: BLE001
        text = "<repr failed>"
    return f"{type(obj).__module__}.{type(obj).__name__}: {text[:limit]}"


def _walk(tensor, depth: int = 5, seen: set | None = None, indent: int = 0) -> None:
    if seen is None:
        seen = set()
    for ref in gc.get_referrers(tensor):
        if id(ref) in seen:
            continue
        seen.add(id(ref))
        print("  " * indent + "-> " + _short(ref))
        if indent < depth:
            _walk(ref, depth, seen, indent + 1)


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

    tensors = [o for o in gc.get_objects() if isinstance(o, torch.Tensor)]
    total = 0
    for t in tensors:
        try:
            total += t.untyped_storage().nbytes()
        except Exception:  # noqa: BLE001
            total += t.element_size() * t.nelement()
    print(f"residual tensors: {len(tensors)} ({total / 2**20:.1f} MB)")
    if not tensors:
        return 0
    biggest = max(tensors, key=lambda t: t.numel() * t.element_size())
    print(f"walking referrers of {tuple(biggest.shape)} {biggest.dtype}:")
    _walk(biggest)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
