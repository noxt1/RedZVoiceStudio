"""Validate the working-set Locked bit against known pinned memory.

Allocates 64 MB of torch pinned memory (cudaHostAlloc, non write-combined)
and 32 MB of write-combined host memory through cudart, then reports the
region protection and the QueryWorkingSetEx resident/locked counts for
them.  This decides whether "locked = 0" on the observed 32 MB WC pool can
be read as "not pinned".

Run after the ASR run (it initialises CUDA):
    python pinned_validation.py
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import json
import time


class MBI(ctypes.Structure):
    _fields_ = [("BaseAddress", wt.LPVOID), ("AllocationBase", wt.LPVOID),
                ("AllocationProtect", wt.DWORD), ("PartitionId", wt.WORD),
                ("RegionSize", ctypes.c_size_t), ("State", wt.DWORD),
                ("Protect", wt.DWORD), ("Type", wt.DWORD)]


class WSX(ctypes.Structure):
    _fields_ = [("VirtualAddress", wt.LPVOID), ("Flags", ctypes.c_size_t)]


kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
psapi = ctypes.WinDLL("psapi", use_last_error=True)
kernel32.GetCurrentProcess.restype = wt.HANDLE
kernel32.VirtualQueryEx.argtypes = [wt.HANDLE, wt.LPVOID,
                                   ctypes.POINTER(MBI), ctypes.c_size_t]
kernel32.VirtualQueryEx.restype = ctypes.c_size_t
psapi.QueryWorkingSetEx.argtypes = [wt.HANDLE, ctypes.c_void_p, wt.DWORD]
psapi.QueryWorkingSetEx.restype = wt.BOOL


def residency(handle, base: int, size: int) -> dict:
    pages = (size + 4095) // 4096
    array = (WSX * pages)()
    for index in range(pages):
        array[index].VirtualAddress = wt.LPVOID(base + index * 4096)
    if not psapi.QueryWorkingSetEx(handle, ctypes.byref(array),
                                   ctypes.sizeof(array)):
        return {"error": ctypes.get_last_error()}
    resident = locked = 0
    for index in range(pages):
        flags = int(array[index].Flags)
        if flags & 1:
            resident += 1
        if (flags >> 22) & 1:
            locked += 1
    return {"pages": pages, "resident_mb": round(resident * 4096 / 2 ** 20, 2),
            "locked_mb": round(locked * 4096 / 2 ** 20, 2)}


def regions(min_size: int) -> list[dict]:
    handle = kernel32.GetCurrentProcess()
    address = 0
    found = []
    while address < 0x7FFFFFFFFFFF:
        info = MBI()
        if not kernel32.VirtualQueryEx(handle, wt.LPVOID(address),
                                       ctypes.byref(info),
                                       ctypes.sizeof(info)):
            address += 0x10000
            continue
        size = int(info.RegionSize)
        if info.State == 0x1000 and size >= min_size:
            entry = {"base": hex(int(info.BaseAddress or 0)),
                     "size_mb": round(size / 2 ** 20, 2),
                     "protect": hex(int(info.Protect)),
                     "type": hex(int(info.Type))}
            entry.update(residency(handle, int(info.BaseAddress or 0), size))
            found.append(entry)
        address = int(info.BaseAddress or 0) + size
    return found


def main() -> int:
    import torch

    torch.cuda.init()
    context = regions(16 * 2 ** 20)
    result: dict = {"after_context_wc_mb": round(
        sum(r["size_mb"] for r in context if r["protect"] == "0x404"), 1),
        "after_context_32mb_regions": sum(
            1 for r in context if r["size_mb"] == 32.0)}
    pinned = torch.empty(64 * 1024 * 1024, dtype=torch.uint8,
                         pin_memory=True)
    pinned.fill_(1)
    time.sleep(0.5)
    result["torch_pinned_64mb"] = [
        r for r in regions(16 * 2 ** 20) if r["size_mb"] == 64.0]

    cudart = ctypes.WinDLL("cudart64_12")
    cudart.cudaHostAlloc.argtypes = [ctypes.POINTER(ctypes.c_void_p),
                                    ctypes.c_size_t, ctypes.c_uint]
    cudart.cudaHostAlloc.restype = ctypes.c_int
    pointer = ctypes.c_void_p()
    error = cudart.cudaHostAlloc(ctypes.byref(pointer), 32 * 2 ** 20, 4)
    result["cudaHostAlloc_wc_error"] = error
    if not error:
        ctypes.memset(pointer, 1, 2 ** 20)
        time.sleep(0.5)
        result["cudaHostAlloc_wc_32mb"] = [
            r for r in regions(16 * 2 ** 20) if r["protect"] == "0x404"]
        cudart.cudaFreeHost(pointer)
    del pinned
    print(json.dumps(result, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
