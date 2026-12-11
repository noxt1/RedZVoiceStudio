"""Stage 5.2 memory diagnosis for the Zonos load/unload soak.

Unlike the Stage 5 harness this records, per phase:
  * torch allocated / reserved / peak (the caching allocator),
  * device free/total via torch.cuda.mem_get_info(),
  * per-process dedicated VRAM via the Windows "GPU Process Memory" counters,
  * RSS / private bytes / threads,
  * a census of live torch tensors after final cleanup (what is still held),
  * referrer types for the largest residual tensors.

Each cycle is appended as one JSON line so a long soak survives a crash.
Usage (zonos-venv Python, from ``01-ПРОЕКТ``)::

    python experiments/stage5_2_r03_memory/stage5_2_memory.py --cycles 20
"""

from __future__ import annotations

import argparse
import gc
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.abspath(os.path.join(HERE, "..", ".."))
for _path in (os.path.join(PROJECT, "experiments"), os.path.join(PROJECT, "tools")):
    if _path not in sys.path:
        sys.path.insert(0, _path)

from stage4_runtime_validation import stage4_common as S4  # noqa: E402

OUT_ROOT = os.environ.get("AURALOOM_STAGE5_OUT",
                         r"B:\Auraloom-Stage5.2-2026-12-11")
RAW_DIR = os.path.join(OUT_ROOT, "memory_soak")


def _gpu_process_mb() -> float | None:
    """Dedicated GPU memory of this process from Windows PDH counters."""
    try:
        out = subprocess.run(
            ["powershell", "-NoProfile", "-Command",
             f"(Get-Counter '\\GPU Process Memory(*)\\Dedicated Usage' "
             f"-ErrorAction SilentlyContinue).CounterSamples | "
             f"Where-Object {{ $_.InstanceName -like 'pid_{os.getpid()}_*' }} | "
             f"Measure-Object -Property CookedValue -Sum | "
             f"Select-Object -ExpandProperty Sum"],
            capture_output=True, text=True, timeout=20).stdout.strip()
        return round(float(out) / 2**20, 1) if out else None
    except Exception:  # noqa: BLE001
        return None


def _ram_mb() -> dict:
    try:
        import psutil
        p = psutil.Process()
        info = p.memory_info()
        full = p.memory_full_info()
        return {"rss_mb": round(info.rss / 2**20, 1),
                "private_mb": round(getattr(full, "private", info.vms) / 2**20, 1),
                "threads": p.num_threads()}
    except Exception:  # noqa: BLE001
        return {}


def snapshot(proc: bool = True) -> dict:
    import torch
    snap = {}
    if torch.cuda.is_available():
        free, total = torch.cuda.mem_get_info()
        snap.update({
            "torch_allocated_mb": round(torch.cuda.memory_allocated() / 2**20, 1),
            "torch_reserved_mb": round(torch.cuda.memory_reserved() / 2**20, 1),
            "torch_peak_allocated_mb": round(torch.cuda.max_memory_allocated() / 2**20, 1),
            "torch_peak_reserved_mb": round(torch.cuda.max_memory_reserved() / 2**20, 1),
            "device_free_mb": round(free / 2**20, 1),
            "device_total_mb": round(total / 2**20, 1),
        })
        if proc:
            snap["proc_vram_mb"] = _gpu_process_mb()
    snap.update(_ram_mb())
    snap["gc_objects"] = len(gc.get_objects())
    snap["gc_garbage"] = len(gc.garbage)
    return snap


def tensor_census(top: int = 8) -> dict:
    """Count live torch tensors and byte total, grouped by storage shape."""
    import torch
    tensors = [o for o in gc.get_objects() if isinstance(o, torch.Tensor)]
    groups: dict[str, dict] = {}
    total = 0
    for t in tensors:
        try:
            nbytes = t.untyped_storage().nbytes()
        except Exception:  # noqa: BLE001
            nbytes = t.element_size() * t.nelement()
        total += nbytes
        key = f"{t.device}/{t.dtype}/{tuple(t.shape)[:3]}"
        g = groups.setdefault(key, {"count": 0, "bytes": 0})
        g["count"] += 1
        g["bytes"] += nbytes
    ranked = sorted(groups.items(), key=lambda kv: kv[1]["bytes"], reverse=True)
    return {"tensor_count": len(tensors), "tensor_bytes_mb": round(total / 2**20, 1),
            "top": [{"key": k, **v} for k, v in ranked[:top]]}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cycles", type=int, default=5)
    ap.add_argument("--no-empty-cache", action="store_true")
    ap.add_argument("--no-generation", action="store_true")
    args = ap.parse_args()
    S4.setup_env()
    os.makedirs(RAW_DIR, exist_ok=True)
    jsonl = os.path.join(RAW_DIR, f"memory_5_2_{args.cycles}cycles.jsonl")
    open(jsonl, "w", encoding="utf-8").close()

    from auraloom_stream.core.cancellation import CancelToken
    from auraloom_stream.core.types import SynthParams
    import torch

    cycles = []
    for i in range(args.cycles):
        gc.collect()
        rec = {"cycle": i, "phases": {}}
        rec["phases"]["before"] = snapshot()
        shared = S4.SharedModel()
        t0 = time.perf_counter()
        shared.ensure()
        rec["cold_load_ms"] = round((time.perf_counter() - t0) * 1000, 1)
        rec["phases"]["after_load"] = snapshot()
        backend = S4.make_backend(shared, "prefix")
        artifact = backend.prepare_conditioning(S4.reference_input())
        backend.load(artifact)
        backend.warmup("ru")
        S4.reset_peak()
        chunks = 0
        if not args.no_generation:
            for _chunk in backend.stream(
                    "Мы встретимся у старого моста через час.", "ru",
                    SynthParams.from_dict({"seed": 31 + i}), CancelToken()):
                chunks += 1
        rec["chunks"] = chunks
        rec["phases"]["peak"] = snapshot()
        backend.unload()
        rec["phases"]["after_unload"] = snapshot(proc=False)
        shared.lm, shared.assets = None, None
        try:
            import tts_memory
            rec["cleared_caches"] = tts_memory.release_speaker_encoder_caches()
        except Exception:  # noqa: BLE001
            rec["cleared_caches"] = []
        gc.collect()
        rec["phases"]["after_drop_refs_gc"] = snapshot(proc=False)
        if not args.no_empty_cache and torch.cuda.is_available():
            torch.cuda.empty_cache()
            torch.cuda.ipc_collect()
            torch.cuda.synchronize()
        rec["phases"]["after_empty_cache"] = snapshot()
        gc.collect()
        rec["phases"]["after_final_gc"] = snapshot()
        rec["census"] = tensor_census()
        cycles.append(rec)
        with open(jsonl, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
        p = rec["phases"]
        print(f"cycle {i}: load {rec['cold_load_ms']} ms chunks {chunks} | "
              f"alloc {p['after_unload']['torch_allocated_mb']} -> "
              f"{p['after_final_gc']['torch_allocated_mb']} MB | "
              f"reserved {p['after_unload']['torch_reserved_mb']} -> "
              f"{p['after_final_gc']['torch_reserved_mb']} MB | "
              f"proc_vram {p['before'].get('proc_vram_mb')} -> "
              f"{p['after_final_gc'].get('proc_vram_mb')} MB | "
              f"device_free {p['before'].get('device_free_mb')} -> "
              f"{p['after_final_gc'].get('device_free_mb')} MB | "
              f"rss {p['before'].get('rss_mb')} -> "
              f"{p['after_final_gc'].get('rss_mb')} MB | "
              f"tensors {rec['census']['tensor_count']} "
              f"({rec['census']['tensor_bytes_mb']} MB)", flush=True)

    result = {"cycles": cycles}
    S4.write_json(os.path.join(RAW_DIR, f"memory_5_2_{args.cycles}cycles.json"),
                  result)
    first, last = cycles[0], cycles[-1]
    deltas = {}
    for key in ("torch_allocated_mb", "torch_reserved_mb", "proc_vram_mb",
                "device_free_mb", "rss_mb", "private_mb"):
        a = first["phases"]["after_final_gc"].get(key)
        b = last["phases"]["after_final_gc"].get(key)
        deltas[key] = round(b - a, 1) if a is not None and b is not None else None
    print("DELTAS after_final_gc first->last:", deltas)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
