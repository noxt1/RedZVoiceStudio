"""Offline analysis of an R-03 full dump + exception context + memory capture."""
from __future__ import annotations

import struct
import sys

DUMP = sys.argv[1]
PREFIX = sys.argv[2]  # path prefix without extension

with open(DUMP, "rb") as fh:
    data = fh.read()

sig, ver, nstreams, dir_rva = struct.unpack("<IIII", data[:16])
streams = {}
for i in range(nstreams):
    st, size, rva = struct.unpack("<III", data[dir_rva + 12 * i: dir_rva + 12 * i + 12])
    streams.setdefault(st, (size, rva))

# module list
mods = []
if 4 in streams:
    size, rva = streams[4]
    (count,) = struct.unpack("<I", data[rva:rva + 4])
    off = rva + 4
    for _ in range(count):
        base, imgsize = struct.unpack("<QI", data[off:off + 12])
        namerva = struct.unpack("<I", data[off + 20:off + 24])[0]
        slen = struct.unpack("<I", data[namerva:namerva + 4])[0]
        name = data[namerva + 4:namerva + 4 + slen].decode("utf-16-le", "replace")
        mods.append((base, imgsize, name))
        off += 108

# memory64 list (stream type 9)
ranges = []
if 9 in streams:
    size, rva = streams[9]
    (count,) = struct.unpack("<Q", data[rva:rva + 8])
    base_rva = struct.unpack("<Q", data[rva + 8:rva + 16])[0]
    off = rva + 16
    cur = base_rva
    for _ in range(count):
        va, sz = struct.unpack("<QQ", data[off:off + 16])
        ranges.append((va, sz, cur))
        cur += sz
        off += 16


def read_va(addr: int, size: int) -> bytes | None:
    for va, sz, frva in ranges:
        if va <= addr and addr + size <= va + sz:
            delta = addr - va
            return data[frva + delta: frva + delta + size]
    return None


def module_of(addr: int):
    for base, imgsize, name in mods:
        if base <= addr < base + imgsize:
            return name, addr - base
    return None


def describe(addr: int) -> str:
    m = module_of(addr)
    return f"{m[0]}+0x{m[1]:x}" if m else f"0x{addr:x}"


def rtti_name(vtable: int) -> str:
    raw = read_va(vtable - 8, 8)
    if not raw:
        return "?"
    col = struct.unpack("<Q", raw)[0]
    m = module_of(col)
    if not m:
        return "?"
    base = next(b for b, _s, n in mods if n == m[0])
    colrva = col - base
    raw = read_va(col, 0x18)
    if not raw:
        return "?"
    signature, offset, cd, ptd, pcd, pself = struct.unpack("<IIIIII", raw)
    if signature != 1:
        return f"?sig{signature}"
    raw = read_va(base + ptd + 0x10, 256)
    if not raw:
        return "?"
    return raw.split(b"\x00")[0].decode("ascii", "replace")


exc_raw = open(PREFIX + ".exception", "rb").read()
tid = struct.unpack("<I", exc_raw[:4])[0]
exc = exc_raw[4:4 + 152]
ctx = exc_raw[4 + 152:]
code, flags = struct.unpack("<II", exc[:8])
excrec, excaddr = struct.unpack("<QQ", exc[8:24])
nparams = struct.unpack("<I", exc[24:28])[0]
params = struct.unpack("<15Q", exc[32:152])
regnames = ("Rax", "Rcx", "Rdx", "Rbx", "Rsp", "Rbp", "Rsi", "Rdi", "R8",
            "R9", "R10", "R11", "R12", "R13", "R14", "R15", "Rip")
regs = dict(zip(regnames, struct.unpack("<17Q", ctx[0x78:0x78 + 17 * 8])))
print(f"thread {tid} code {code:#x} faultaddr {params[1]:#x} excaddr {excaddr:#x} "
      f"({describe(excaddr)})")
for name, val in regs.items():
    print(f"  {name:4s} {val:#018x} {describe(val) if val else ''}")
print("captured memory:")
for line in open(PREFIX + ".memory", "rb").read().splitlines():
    name, addr, blob = line.split(b" ")
    addr = int(addr, 16)
    raw = bytes.fromhex(blob.decode())
    print(f"--- {name} @ {addr:#x}")
    for i in range(0, min(len(raw), 0x40), 8):
        q = struct.unpack("<Q", raw[i:i + 8])[0]
        print(f"    +{i:02x} {q:#018x} {describe(q) if q > 0x10000 else ''}")
    vt = struct.unpack("<Q", raw[:8])[0]
    if vt > 0x10000:
        print(f"    vtable {describe(vt)} rtti {rtti_name(vt)}")
