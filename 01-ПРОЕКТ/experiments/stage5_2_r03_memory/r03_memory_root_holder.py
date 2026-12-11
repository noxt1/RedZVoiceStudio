"""Find the root holder of the residual Zonos speaker-encoder tensors.

Loads/unloads once like r03_memory_refs.py, then walks upward from a VPR
module instance, printing a holder path instead of every referrer.
"""
from __future__ import annotations

import gc
import os
import sys
from collections import deque

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.abspath(os.path.join(HERE, "..", ".."))
if os.path.join(PROJECT, "experiments") not in sys.path:
    sys.path.insert(0, os.path.join(PROJECT, "experiments"))

from stage4_runtime_validation import stage4_common as S4  # noqa: E402


def _holders(obj):
    """(container, key) pairs that reference obj."""
    out = []
    for ref in gc.get_referrers(obj):
        if isinstance(ref, dict):
            for key, value in list(ref.items()):
                if value is obj:
                    out.append((ref, repr(key)))
        elif isinstance(ref, (list, tuple)):
            for i, value in enumerate(ref):
                if value is obj:
                    out.append((ref, f"[{i}]"))
        elif isinstance(ref, (set, frozenset)):
            out.append((ref, "set-member"))
        elif type(ref).__name__ == "frame":
            out.append((ref, f"frame:{ref.f_code.co_name}:{ref.f_lineno}"))
        else:
            try:
                d = object.__getattribute__(ref, "__dict__")
            except Exception:  # noqa: BLE001
                d = None
            if d is obj:
                out.append((ref, "__dict__"))
            elif isinstance(d, dict):
                for key, value in d.items():
                    if value is obj:
                        out.append((ref, f".{key}"))
    return out


def _describe(obj) -> str:
    if isinstance(obj, dict):
        keys = list(obj)[:8]
        return f"dict(keys={keys})"
    if isinstance(obj, (list, tuple)):
        head = repr(obj[:3])[:160]
        return f"{type(obj).__name__}(len={len(obj)}) {head}"
    if type(obj).__name__ == "frame":
        return f"frame {obj.f_code.co_filename}:{obj.f_lineno} ({obj.f_code.co_name})"
    return f"{type(obj).__module__}.{type(obj).__name__}"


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

    starts = [o for o in gc.get_objects() if type(o).__name__ == "VPR"]
    print(f"VPR instances alive: {len(starts)}")
    if not starts:
        return 0
    start = starts[0]
    seen = {id(start)}
    queue = deque([(start, _describe(start))])
    depth = {id(start): 0}
    while queue:
        obj, path = queue.popleft()
        d = depth[id(obj)]
        if d >= 8:
            continue
        for holder, key in _holders(obj):
            if id(holder) in seen:
                continue
            seen.add(id(holder))
            depth[id(holder)] = d + 1
            new_path = f"{path} <- {key} <- {_describe(holder)}"
            print(new_path)
            queue.append((holder, new_path))
            if d + 1 >= 8 or not _holders(holder):
                raw = gc.get_referrers(holder)
                kinds = sorted({type(r).__name__ for r in raw})
                print(f"    RAW referrers of {new_path[-120:]}: {kinds}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
