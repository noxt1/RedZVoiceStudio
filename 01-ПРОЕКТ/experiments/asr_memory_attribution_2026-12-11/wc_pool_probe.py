"""Post-run differential probe: where does the 32 MB write-combined pool
come from?  (2026-12-11, ASR memory attribution)

Runs AFTER the long ASR-only run, one mode at a time, each in a fresh
process, and counts the process's own write-combined private regions
(size, protect, type) plus Private Bytes.  The modes separate:

    context   - CUDA context only (cudaFree(0) through cudart)
    torch     - torch CUDA context (what the harness itself initialises)
    ct2_load  - faster-whisper WhisperModel load, no inference
    ct2_infer - load + N transcriptions (the real ASR path)
    cpu_infer - same transcriptions with device="cpu" (control: no CUDA)

Usage:
    python wc_pool_probe.py --mode ct2_infer --count 30
"""

from __future__ import annotations

import argparse
import collections
import ctypes
import ctypes.wintypes as wt
import json
import threading
import time


class MBI(ctypes.Structure):
    _fields_ = [("BaseAddress", wt.LPVOID), ("AllocationBase", wt.LPVOID),
                ("AllocationProtect", wt.DWORD), ("PartitionId", wt.WORD),
                ("RegionSize", ctypes.c_size_t), ("State", wt.DWORD),
                ("Protect", wt.DWORD), ("Type", wt.DWORD)]


class PMC(ctypes.Structure):
    _fields_ = [("cb", wt.DWORD), ("PageFaultCount", wt.DWORD),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
                ("PrivateUsage", ctypes.c_size_t)]


kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
psapi = ctypes.WinDLL("psapi", use_last_error=True)
kernel32.GetCurrentProcess.restype = wt.HANDLE
kernel32.VirtualQueryEx.argtypes = [wt.HANDLE, wt.LPVOID,
                                   ctypes.POINTER(MBI), ctypes.c_size_t]
kernel32.VirtualQueryEx.restype = ctypes.c_size_t
psapi.GetProcessMemoryInfo.argtypes = [wt.HANDLE, ctypes.POINTER(PMC),
                                      wt.DWORD]
psapi.GetProcessMemoryInfo.restype = wt.BOOL


def snapshot() -> dict:
    handle = kernel32.GetCurrentProcess()
    counters = PMC()
    counters.cb = ctypes.sizeof(counters)
    psapi.GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb)
    address = 0
    failures = 0
    wc = collections.Counter()
    wc_mb = 0.0
    private_mb = 0.0
    while address < 0x7FFFFFFFFFFF:
        info = MBI()
        if not kernel32.VirtualQueryEx(
                handle, wt.LPVOID(address), ctypes.byref(info),
                ctypes.sizeof(info)):
            failures += 1
            if failures > 64:
                break
            address += 0x10000
            continue
        size = int(info.RegionSize)
        if size <= 0:
            break
        if info.State == 0x1000:
            if info.Type == 0x20000:
                private_mb += size / 2 ** 20
            if int(info.Protect) & 0x400:
                wc[(round(size / 2 ** 20), int(info.Protect),
                    int(info.Type))] += 1
                wc_mb += size / 2 ** 20
        address = int(info.BaseAddress or 0) + size
    return {"t": round(time.monotonic(), 1),
            "private_mb": round(counters.PrivateUsage / 2 ** 20, 1),
            "ws_mb": round(counters.WorkingSetSize / 2 ** 20, 1),
            "region_private_mb": round(private_mb, 1),
            "wc_mb": round(wc_mb, 1),
            "wc32_count": wc.get((32, 1028, 131072), 0),
            "wc_sizes": {f"{k[0]}MB/p{k[1]}/t{k[2]}": v
                         for k, v in sorted(wc.items())}}


class Sampler:
    def __init__(self, every: float = 0.5) -> None:
        self.every = every
        self.rows: list[dict] = []
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def _run(self) -> None:
        while not self._stop.is_set():
            self.rows.append(snapshot())
            self._stop.wait(self.every)

    def __enter__(self):
        self._thread.start()
        return self

    def __exit__(self, *exc):
        self._stop.set()
        self._thread.join(timeout=5)

    def summary(self) -> dict:
        if not self.rows:
            return {}
        return {"samples": len(self.rows),
                "wc32_min": min(r["wc32_count"] for r in self.rows),
                "wc32_max": max(r["wc32_count"] for r in self.rows),
                "wc_mb_min": min(r["wc_mb"] for r in self.rows),
                "wc_mb_max": max(r["wc_mb"] for r in self.rows),
                "private_mb_min": min(r["private_mb"] for r in self.rows),
                "private_mb_max": max(r["private_mb"] for r in self.rows)}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", required=True,
                        choices=("context", "torch", "ct2_load",
                                 "ct2_infer", "cpu_infer"))
    parser.add_argument("--count", type=int, default=30)
    parser.add_argument("--tag", default="wc")
    args = parser.parse_args()

    import numpy as np

    result: dict = {"mode": args.mode, "before": snapshot()}
    if args.mode == "context":
        cudart = ctypes.WinDLL("cudart64_12")
        cudart.cudaFree(None)
        time.sleep(1)
        result["after"] = snapshot()
    elif args.mode == "torch":
        import torch
        torch.cuda.init()
        torch.cuda.synchronize()
        time.sleep(1)
        result["after"] = snapshot()
    else:
        from faster_whisper import WhisperModel
        device = "cpu" if args.mode == "cpu_infer" else "cuda"
        compute = "int8" if device == "cpu" else "int8_float16"
        model = WhisperModel("mobiuslabsgmbh/faster-whisper-large-v3-turbo",
                             device=device, compute_type=compute)
        result["after_load"] = snapshot()
        if args.mode in ("ct2_infer", "cpu_infer"):
            rng = np.random.default_rng(7)
            audio = (0.1 * rng.standard_normal(16000 * 5)).astype(np.float32)
            with Sampler() as sampler:
                for _ in range(args.count):
                    segments, info = model.transcribe(
                        audio, language="ru", beam_size=1,
                        vad_filter=False,
                        condition_on_previous_text=False,
                        temperature=0.0)
                    list(segments)
            result["infer"] = sampler.summary()
            result["infer_rows"] = sampler.rows[:20]
        del model
    result["end"] = snapshot()
    print(json.dumps(result, ensure_ascii=False, indent=1)[:6000])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
