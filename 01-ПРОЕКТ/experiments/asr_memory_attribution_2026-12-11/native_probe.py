"""Native memory probe for the ASR memory-attribution run (2026-12-11).

Watches another process (the engine process running the ASR-only workload)
from the outside and records what the Python heap tracker cannot see:

* Private Bytes / Working Set / Pagefile usage from psapi
  (``GetProcessMemoryInfo``), every second;
* the committed virtual address space via ``VirtualQueryEx``: private,
  image and mapped totals, reserved total, every committed region >= 8 MB
  with its size, protection, type and allocation base;
* for every region >= 8 MB: page residency and the ``Locked`` bit via
  ``QueryWorkingSetEx`` - this distinguishes pinned host memory
  (``cudaHostAlloc`` / ``VirtualLock``) from ordinary workspace;
* appear/disappear events of regions >= 8 MB (native allocation / free
  stream at VirtualAlloc granularity);
* the process heaps via the Toolhelp heap-list / heap-entry APIs
  (block count, committed bytes, largest blocks) - distinguishes an
  ordinary malloc block from a standalone VirtualAlloc;
* per-process VRAM from ``nvidia-smi`` (the probe itself never
  initialises CUDA).

No elevation is required. ETW (WPR heap / VirtualAllocation profiles)
would need administrator rights; the probe records that limitation in
its log instead of pretending to have stack data.

Usage:
    python native_probe.py --pid 1234 --out-dir B:\\... --seconds 3300
"""

from __future__ import annotations

import argparse
import ctypes
import ctypes.wintypes as wt
import json
import os
import subprocess
import time
from datetime import datetime, timezone

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
psapi = ctypes.WinDLL("psapi", use_last_error=True)
tdh = None

SIZE_T = ctypes.c_size_t
ULONG_PTR = ctypes.c_size_t
DWORD = wt.DWORD
WORD = wt.WORD
BOOL = wt.BOOL
HANDLE = wt.HANDLE
LPVOID = wt.LPVOID


class PROCESS_MEMORY_COUNTERS_EX(ctypes.Structure):
    _fields_ = [
        ("cb", DWORD),
        ("PageFaultCount", DWORD),
        ("PeakWorkingSetSize", SIZE_T),
        ("WorkingSetSize", SIZE_T),
        ("QuotaPeakPagedPoolUsage", SIZE_T),
        ("QuotaPagedPoolUsage", SIZE_T),
        ("QuotaPeakNonPagedPoolUsage", SIZE_T),
        ("QuotaNonPagedPoolUsage", SIZE_T),
        ("PagefileUsage", SIZE_T),
        ("PeakPagefileUsage", SIZE_T),
        ("PrivateUsage", SIZE_T),
    ]


class MEMORY_BASIC_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("BaseAddress", LPVOID),
        ("AllocationBase", LPVOID),
        ("AllocationProtect", DWORD),
        ("PartitionId", WORD),
        ("RegionSize", SIZE_T),
        ("State", DWORD),
        ("Protect", DWORD),
        ("Type", DWORD),
    ]


class PSAPI_WORKING_SET_EX_BLOCK(ctypes.Structure):
    # ULONG_PTR bitfield; read via raw flags.  Bit 22 is Locked on x64
    # (winnt.h: Valid:1 ShareCount:3 Win32Protection:11 Shared:1 Node:6
    #  Locked:1 LargePage:1 ...).  We also keep the raw value so the
    # interpretation can be re-checked from the CSV.
    _fields_ = [("Flags", ULONG_PTR)]


class PSAPI_WORKING_SET_EX_INFORMATION(ctypes.Structure):
    _fields_ = [("VirtualAddress", LPVOID),
                ("VirtualAttributes", PSAPI_WORKING_SET_EX_BLOCK)]


class HEAPLIST32(ctypes.Structure):
    _fields_ = [("dwSize", SIZE_T), ("th32ProcessID", DWORD),
                ("th32HeapID", ULONG_PTR), ("dwFlags", DWORD)]


class HEAPENTRY32(ctypes.Structure):
    _fields_ = [("dwSize", SIZE_T), ("hHandle", HANDLE),
                ("dwAddress", ULONG_PTR), ("dwBlockSize", SIZE_T),
                ("dwFlags", DWORD), ("dwLockCount", DWORD),
                ("dwReserved", DWORD), ("th32ProcessID", DWORD),
                ("th32HeapID", ULONG_PTR)]


kernel32.OpenProcess.restype = HANDLE
kernel32.OpenProcess.argtypes = [DWORD, BOOL, DWORD]
kernel32.VirtualQueryEx.restype = SIZE_T
kernel32.VirtualQueryEx.argtypes = [HANDLE, LPVOID,
                                   ctypes.POINTER(MEMORY_BASIC_INFORMATION),
                                   SIZE_T]
kernel32.CreateToolhelp32Snapshot.restype = HANDLE
kernel32.CreateToolhelp32Snapshot.argtypes = [DWORD, DWORD]
kernel32.Heap32ListFirst.restype = BOOL
kernel32.Heap32ListFirst.argtypes = [HANDLE, ctypes.POINTER(HEAPLIST32)]
kernel32.Heap32ListNext.restype = BOOL
kernel32.Heap32ListNext.argtypes = [HANDLE, ctypes.POINTER(HEAPLIST32)]
kernel32.Heap32First.restype = BOOL
kernel32.Heap32First.argtypes = [ctypes.POINTER(HEAPENTRY32), DWORD,
                                ULONG_PTR]
kernel32.Heap32Next.restype = BOOL
kernel32.Heap32Next.argtypes = [ctypes.POINTER(HEAPENTRY32)]
psapi.GetProcessMemoryInfo.restype = BOOL
psapi.GetProcessMemoryInfo.argtypes = [HANDLE,
                                      ctypes.POINTER(PROCESS_MEMORY_COUNTERS_EX),
                                      DWORD]
psapi.QueryWorkingSetEx.restype = BOOL
psapi.QueryWorkingSetEx.argtypes = [HANDLE, LPVOID, DWORD]

PROCESS_QUERY_INFORMATION = 0x0400
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
PROCESS_VM_READ = 0x0010
TH32CS_SNAPHEAPLIST = 0x00000001
TH32CS_SNAPMODULE = 0x00000008
TH32CS_SNAPMODULE32 = 0x00000010
MEM_COMMIT = 0x1000
MEM_RESERVE = 0x2000
MEM_FREE = 0x10000
MEM_PRIVATE = 0x20000
MEM_MAPPED = 0x40000
MEM_IMAGE = 0x1000000
PAGE_READWRITE = 0x04
PAGE_EXECUTE_READWRITE = 0x40
MB = 2 ** 20
MAX_USER_ADDRESS = 0x7FFFFFFFFFFF


def mb(value: int | None) -> float | None:
    return None if value is None else round(value / MB, 2)


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def open_target(pid: int) -> int:
    handle = kernel32.OpenProcess(
        PROCESS_QUERY_INFORMATION | PROCESS_VM_READ
        | PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        raise OSError(ctypes.get_last_error(),
                      f"OpenProcess({pid}) failed")
    return handle


def counters(handle: int) -> dict:
    data = PROCESS_MEMORY_COUNTERS_EX()
    data.cb = ctypes.sizeof(data)
    if not psapi.GetProcessMemoryInfo(handle, ctypes.byref(data), data.cb):
        raise OSError(ctypes.get_last_error(), "GetProcessMemoryInfo failed")
    return {
        "private_mb": mb(data.PrivateUsage),
        "working_set_mb": mb(data.WorkingSetSize),
        "peak_working_set_mb": mb(data.PeakWorkingSetSize),
        "peak_private_mb": mb(data.PeakPagefileUsage),
        "pagefile_mb": mb(data.PagefileUsage),
        "page_faults": data.PageFaultCount,
        "paged_pool_mb": mb(data.QuotaPagedPoolUsage),
        "nonpaged_pool_mb": mb(data.QuotaNonPagedPoolUsage),
    }


def region_scan(handle: int) -> dict:
    """Walk the target address space.  Returns totals + committed regions."""
    address = 0
    totals = {"private_mb": 0, "image_mb": 0, "mapped_mb": 0,
              "reserved_mb": 0, "free_mb": 0}
    regions = []
    while address < MAX_USER_ADDRESS:
        info = MEMORY_BASIC_INFORMATION()
        got = kernel32.VirtualQueryEx(handle, LPVOID(address),
                                     ctypes.byref(info), ctypes.sizeof(info))
        if not got:
            break
        size = int(info.RegionSize)
        if size <= 0:
            break
        if info.State == MEM_COMMIT:
            if info.Type == MEM_PRIVATE:
                totals["private_mb"] += size
            elif info.Type == MEM_IMAGE:
                totals["image_mb"] += size
            else:
                totals["mapped_mb"] += size
            if size >= 8 * MB:
                regions.append({
                    "base": int(info.BaseAddress or 0),
                    "alloc_base": int(info.AllocationBase or 0),
                    "size": size,
                    "protect": int(info.Protect),
                    "alloc_protect": int(info.AllocationProtect),
                    "type": int(info.Type),
                })
        elif info.State == MEM_RESERVE:
            totals["reserved_mb"] += size
        else:
            totals["free_mb"] += size
        address = int(info.BaseAddress or 0) + size
    for key in totals:
        totals[key] = round(totals[key] / MB, 2)
    return {"totals": totals, "regions": regions}


def residency(handle: int, base: int, size: int) -> dict:
    """Resident and locked pages of one region via QueryWorkingSetEx."""
    pages = (size + 4095) // 4096
    if pages <= 0:
        return {"pages": 0, "resident": 0, "locked": 0, "shared": 0}
    array = (PSAPI_WORKING_SET_EX_INFORMATION * pages)()
    for index in range(pages):
        array[index].VirtualAddress = LPVOID(base + index * 4096)
    ok = psapi.QueryWorkingSetEx(
        handle, ctypes.byref(array), ctypes.sizeof(array))
    if not ok:
        return {"pages": pages, "resident": None, "locked": None,
                "shared": None, "error": ctypes.get_last_error()}
    resident = locked = shared = 0
    for index in range(pages):
        flags = int(array[index].VirtualAttributes.Flags)
        if flags & 1:
            resident += 1
        if (flags >> 22) & 1:
            locked += 1
        if (flags >> 15) & 1:
            shared += 1
    return {"pages": pages, "resident": resident, "locked": locked,
            "shared": shared}


def heap_scan(pid: int) -> dict:
    """Aggregate the target's heaps via Toolhelp32."""
    snapshot = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPHEAPLIST, pid)
    if not snapshot or int(snapshot) == -1:
        return {"error": ctypes.get_last_error()}
    try:
        total_blocks = 0
        committed = 0
        largest = []
        heaps = 0
        entry = HEAPLIST32()
        entry.dwSize = ctypes.sizeof(entry)
        ok = kernel32.Heap32ListFirst(snapshot, ctypes.byref(entry))
        while ok:
            heaps += 1
            block = HEAPENTRY32()
            block.dwSize = ctypes.sizeof(block)
            got = kernel32.Heap32First(ctypes.byref(block),
                                      entry.th32ProcessID,
                                      entry.th32HeapID)
            heap_blocks = 0
            while got:
                size = int(block.dwBlockSize)
                total_blocks += 1
                heap_blocks += 1
                if not (int(block.dwFlags) & 0x00000002):  # LF32_FREE
                    committed += size
                    largest.append((size, int(block.dwFlags),
                                    int(block.dwAddress)))
                got = kernel32.Heap32Next(ctypes.byref(block))
            ok = kernel32.Heap32ListNext(snapshot, ctypes.byref(entry))
        largest.sort(reverse=True)
        top = [{"size_mb": mb(size), "flags": flags, "address": hex(address)}
               for size, flags, address in largest[:5] if size > 0]
        return {"heaps": heaps, "blocks": total_blocks,
                "committed_mb": mb(committed), "top_blocks": top}
    finally:
        kernel32.CloseHandle(snapshot)


def vram(pid: int) -> dict:
    try:
        out = subprocess.run(
            ["nvidia-smi", "--query-gpu=memory.used,memory.total",
             "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=15)
        used, total = [int(x) for x in out.stdout.strip().splitlines()[0]
                       .split(",")]
        proc_out = subprocess.run(
            ["nvidia-smi", "--query-compute-apps=pid,used_memory",
             "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=15)
        proc_used = None
        for line in proc_out.stdout.strip().splitlines():
            parts = [p.strip() for p in line.split(",")]
            if parts and parts[0] == str(pid):
                proc_used = int(parts[1])
        return {"vram_device_used_mb": used,
                "vram_device_total_mb": total,
                "vram_process_used_mb": proc_used}
    except Exception as exc:  # noqa: BLE001
        return {"vram_error": str(exc)}


def modules(pid: int) -> list[dict]:
    snapshot = kernel32.CreateToolhelp32Snapshot(
        TH32CS_SNAPMODULE | TH32CS_SNAPMODULE32, pid)
    if not snapshot or int(snapshot) == -1:
        return []

    class MODULEENTRY32(ctypes.Structure):
        _fields_ = [("dwSize", DWORD), ("th32ModuleID", DWORD),
                    ("th32ProcessID", DWORD), ("GlblcntUsage", DWORD),
                    ("ProccntUsage", DWORD), ("modBaseAddr", LPVOID),
                    ("modBaseSize", DWORD), ("hModule", HANDLE),
                    ("szModule", ctypes.c_char * 256),
                    ("szExePath", ctypes.c_char * 260)]

    kernel32.Module32First.restype = BOOL
    kernel32.Module32First.argtypes = [HANDLE,
                                      ctypes.POINTER(MODULEENTRY32)]
    kernel32.Module32Next.restype = BOOL
    kernel32.Module32Next.argtypes = [HANDLE,
                                     ctypes.POINTER(MODULEENTRY32)]
    result = []
    try:
        entry = MODULEENTRY32()
        entry.dwSize = ctypes.sizeof(entry)
        ok = kernel32.Module32First(snapshot, ctypes.byref(entry))
        while ok:
            result.append({
                "name": entry.szModule.decode("mbcs", "replace"),
                "base": int(entry.modBaseAddr or 0),
                "size": int(entry.modBaseSize),
            })
            ok = kernel32.Module32Next(snapshot, ctypes.byref(entry))
    finally:
        kernel32.CloseHandle(snapshot)
    result.sort(key=lambda m: m["base"])
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--pid", type=int, required=True)
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--seconds", type=float, default=3300)
    parser.add_argument("--sample", type=float, default=1.0)
    parser.add_argument("--region-every", type=float, default=2.0)
    parser.add_argument("--heap-every", type=float, default=120.0)
    parser.add_argument("--vram-every", type=float, default=10.0)
    parser.add_argument("--tag", default="asr_native")
    args = parser.parse_args()

    os.makedirs(args.out_dir, exist_ok=True)
    csv_path = os.path.join(args.out_dir, f"{args.tag}.csv")
    events_path = os.path.join(args.out_dir, f"{args.tag}_region_events.jsonl")
    log_path = os.path.join(args.out_dir, f"{args.tag}_probe.log")

    def log(message: str) -> None:
        line = f"[{now_iso()}] {message}"
        print(line, flush=True)
        with open(log_path, "a", encoding="utf-8") as handle:
            handle.write(line + "\n")

    handle = open_target(args.pid)
    mods = modules(args.pid)
    with open(os.path.join(args.out_dir, f"{args.tag}_modules.json"), "w",
              encoding="utf-8") as mod_file:
        json.dump(mods, mod_file, indent=1)
    log(f"attached to pid={args.pid}; modules={len(mods)}; "
        f"etw=unavailable(not elevated)")

    fields = ["t_s", "wall", "private_mb", "working_set_mb",
              "peak_working_set_mb", "peak_private_mb", "pagefile_mb",
              "paged_pool_mb", "nonpaged_pool_mb",
              "region_private_mb", "region_image_mb", "region_mapped_mb",
              "region_reserved_mb", "region_count", "region_scan_ms",
              "big_region_count", "big_regions_mb",
              "big_resident_mb", "big_locked_mb",
              "heap_blocks", "heap_committed_mb", "heap_max_block_mb",
              "heap_scan_ms",
              "vram_device_used_mb", "vram_process_used_mb"]
    csv_file = open(csv_path, "w", encoding="utf-8", newline="")
    import csv as csv_mod
    writer = csv_mod.DictWriter(csv_file, fieldnames=fields,
                               extrasaction="ignore")
    writer.writeheader()

    events_file = open(events_path, "w", encoding="utf-8")
    previous_regions: dict[int, dict] = {}
    started = time.monotonic()
    last_region = 0.0
    last_heap = 0.0
    last_vram = 0.0
    heap_data: dict = {}
    vram_data: dict = {}
    region_data = {"totals": {}, "regions": []}

    while time.monotonic() - started < args.seconds:
        elapsed = round(time.monotonic() - started, 1)
        try:
            mem = counters(handle)
        except OSError as exc:
            log(f"process gone: {exc}")
            break
        row = {"t_s": elapsed, "wall": now_iso(), **mem}
        if elapsed - last_region >= args.region_every:
            last_region = elapsed
            region_t0 = time.monotonic()
            try:
                region_data = region_scan(handle)
            except OSError as exc:
                log(f"region scan failed: {exc}")
                region_data = {"totals": {}, "regions": []}
            current: dict[int, dict] = {}
            for region in region_data["regions"]:
                info = residency(handle, region["base"], region["size"])
                region.update({"resident_mb": mb((info.get("resident") or 0)
                                                 * 4096),
                               "locked_mb": mb((info.get("locked") or 0)
                                               * 4096),
                               "pages": info.get("pages")})
                current[region["base"]] = region
            for base in sorted(set(current) - set(previous_regions)):
                region = current[base]
                events_file.write(json.dumps({
                    "t_s": elapsed, "kind": "appear", **region}) + "\n")
            for base in sorted(set(previous_regions) - set(current)):
                region = previous_regions[base]
                events_file.write(json.dumps({
                    "t_s": elapsed, "kind": "disappear", **region}) + "\n")
            for base in sorted(set(current) & set(previous_regions)):
                old = previous_regions[base]["size"]
                new = current[base]["size"]
                if abs(new - old) >= 8 * MB:
                    events_file.write(json.dumps({
                        "t_s": elapsed, "kind": "resize",
                        "old_size_mb": mb(old), **current[base]}) + "\n")
            events_file.flush()
            previous_regions = current
            row.update({
                "region_scan_ms": round((time.monotonic() - region_t0) * 1000),
                "region_private_mb": region_data["totals"].get("private_mb"),
                "region_image_mb": region_data["totals"].get("image_mb"),
                "region_mapped_mb": region_data["totals"].get("mapped_mb"),
                "region_reserved_mb": region_data["totals"].get("reserved_mb"),
                "region_count": len(region_data["regions"]),
                "big_region_count": len(current),
                "big_regions_mb": round(
                    sum(r["size"] for r in current.values()) / MB, 2),
                "big_resident_mb": round(
                    sum((r["resident_mb"] or 0) for r in current.values()), 2),
                "big_locked_mb": round(
                    sum((r["locked_mb"] or 0) for r in current.values()), 2),
            })
        if elapsed - last_heap >= args.heap_every:
            last_heap = elapsed
            heap_t0 = time.monotonic()
            heap_data = heap_scan(args.pid)
            row["heap_scan_ms"] = round((time.monotonic() - heap_t0) * 1000)
            if heap_data.get("top_blocks"):
                row["heap_max_block_mb"] = heap_data["top_blocks"][0]["size_mb"]
            row["heap_blocks"] = heap_data.get("blocks")
            row["heap_committed_mb"] = heap_data.get("committed_mb")
        if elapsed - last_vram >= args.vram_every:
            last_vram = elapsed
            vram_data = vram(args.pid)
        row.update(vram_data)
        writer.writerow(row)
        csv_file.flush()
        time.sleep(args.sample)

    csv_file.close()
    events_file.close()
    log(f"probe finished after {round(time.monotonic() - started, 1)} s; "
        f"csv={csv_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
