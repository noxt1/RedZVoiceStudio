"""Bounded TTS load/unload memory check in the packaged context.

Imports ``tts_backends`` from the *built* app's ``_internal/tools`` and
loads/unloads ZONOS3-Mini N times with the engine python that sits next to
``Auraloom.exe``. After every unload it drops references, collects, empties
the CUDA cache and records:

  * torch allocated / reserved (the caching allocator),
  * per-process dedicated VRAM (Windows GPU Process Memory counters),
  * device free memory, RSS / private bytes, live CUDA tensors,
  * which speaker-encoder caches ``tts_memory`` actually cleared.

The measurement helpers are the same ones used by
``experiments/stage5_2_r03_memory/stage5_2_memory.py`` (R-03 report).

Usage (engine python, AURALOOM_WORKSPACE set):

  python verify_tts_memory.py --tools-dir <build>\\_internal\\tools \\
      --reference <wav> --cycles 20 --out <jsonl>
"""

from __future__ import annotations

import argparse
import gc
import json
import os
import subprocess
import sys
import time


def gpu_process_mb() -> float | None:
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


def ram_mb() -> dict:
    try:
        import psutil
        p = psutil.Process()
        info = p.memory_info()
        return {"rss_mb": round(info.rss / 2**20, 1),
                "private_mb": round(info.vms / 2**20, 1),
                "threads": p.num_threads()}
    except Exception:  # noqa: BLE001
        return {}


def snapshot(proc: bool = True) -> dict:
    import torch
    snap: dict = {}
    if torch.cuda.is_available():
        free, total = torch.cuda.mem_get_info()
        snap.update({
            "torch_allocated_mb": round(torch.cuda.memory_allocated() / 2**20, 1),
            "torch_reserved_mb": round(torch.cuda.memory_reserved() / 2**20, 1),
            "torch_peak_reserved_mb": round(torch.cuda.max_memory_reserved() / 2**20, 1),
            "device_free_mb": round(free / 2**20, 1),
            "device_total_mb": round(total / 2**20, 1),
        })
        if proc:
            snap["proc_vram_mb"] = gpu_process_mb()
    snap.update(ram_mb())
    snap["gc_objects"] = len(gc.get_objects())
    return snap


def cuda_tensor_census() -> dict:
    import torch
    tensors = [o for o in gc.get_objects()
               if isinstance(o, torch.Tensor)]
    cuda = [t for t in tensors if getattr(t, "is_cuda", False)]
    total = 0
    for t in cuda:
        try:
            total += t.untyped_storage().nbytes()
        except Exception:  # noqa: BLE001
            total += t.element_size() * t.nelement()
    return {"tensor_count": len(tensors), "cuda_tensor_count": len(cuda),
            "cuda_tensor_bytes_mb": round(total / 2**20, 1)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tools-dir", required=True)
    ap.add_argument("--reference", required=True)
    ap.add_argument("--cycles", type=int, default=20)
    ap.add_argument("--engine-id", default="zonos3-mini")
    ap.add_argument("--out", required=True)
    ap.add_argument("--label", default="")
    args = ap.parse_args()

    sys.path.insert(0, os.path.abspath(args.tools_dir))
    import torch  # noqa: E402
    import tts_backends  # noqa: E402

    try:
        import tts_memory
        memory_import = "ok"
    except Exception as exc:  # noqa: BLE001
        tts_memory = None
        memory_import = f"{type(exc).__name__}: {exc}"

    records = []
    with open(args.out, "w", encoding="utf-8") as out:
        for i in range(args.cycles):
            gc.collect()
            rec = {"cycle": i, "label": args.label, "phases": {}}
            rec["phases"]["before"] = snapshot()
            t0 = time.perf_counter()
            backend = tts_backends.create(args.engine_id)
            backend.load(args.reference, device="cuda")
            rec["load_ms"] = round((time.perf_counter() - t0) * 1000, 1)
            rec["phases"]["after_load"] = snapshot(proc=False)
            backend.unload()
            del backend
            rec["phases"]["after_unload"] = snapshot(proc=False)
            if tts_memory is not None:
                rec["cleared_caches"] = tts_memory.release_speaker_encoder_caches()
            gc.collect()
            if torch.cuda.is_available():
                torch.cuda.synchronize()
                torch.cuda.empty_cache()
                torch.cuda.ipc_collect()
            gc.collect()
            rec["phases"]["after_final_gc"] = snapshot()
            rec["census"] = cuda_tensor_census()
            rec["tts_memory_import"] = memory_import
            records.append(rec)
            out.write(json.dumps(rec, ensure_ascii=False) + "\n")
            out.flush()
            p = rec["phases"]
            print(f"cycle {i}: load {rec['load_ms']} ms | "
                  f"alloc {p['after_load'].get('torch_allocated_mb')} -> "
                  f"{p['after_final_gc'].get('torch_allocated_mb')} MB | "
                  f"reserved {p['after_load'].get('torch_reserved_mb')} -> "
                  f"{p['after_final_gc'].get('torch_reserved_mb')} MB | "
                  f"proc_vram {p['before'].get('proc_vram_mb')} -> "
                  f"{p['after_final_gc'].get('proc_vram_mb')} MB | "
                  f"rss {p['before'].get('rss_mb')} -> "
                  f"{p['after_final_gc'].get('rss_mb')} MB | "
                  f"cuda tensors {rec['census']['cuda_tensor_count']} "
                  f"({rec['census']['cuda_tensor_bytes_mb']} MB) | "
                  f"cleared {rec.get('cleared_caches')}", flush=True)

    first = records[0]["phases"]["after_final_gc"]
    last = records[-1]["phases"]["after_final_gc"]
    deltas = {}
    for key in ("torch_allocated_mb", "torch_reserved_mb", "proc_vram_mb",
                "device_free_mb", "rss_mb", "private_mb"):
        a, b = first.get(key), last.get(key)
        deltas[key] = round(b - a, 1) if a is not None and b is not None else None
    print("DELTAS after_final_gc first->last:", json.dumps(deltas), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
