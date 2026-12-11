"""Scan a full dump for a 64-bit value and report virtual addresses of hits."""
from __future__ import annotations

import struct
import sys

DUMP, VALUE, WIDTH = sys.argv[1], int(sys.argv[2], 0), int(sys.argv[3], 0) if len(sys.argv) > 3 else 0x40
with open(DUMP, "rb") as fh:
    data = fh.read()
sig, ver, nstreams, dir_rva = struct.unpack("<IIII", data[:16])
streams = {}
for i in range(nstreams):
    st, size, rva = struct.unpack("<III", data[dir_rva + 12 * i: dir_rva + 12 * i + 12])
    streams.setdefault(st, (size, rva))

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

pat = struct.pack("<Q", VALUE)
idx = 0
hits = 0
while True:
    i = data.find(pat, idx)
    if i < 0:
        break
    va = None
    for rva_base, sz, frva in ranges:
        if frva <= i < frva + sz:
            va = rva_base + (i - frva)
            break
    if va is not None:
        hits += 1
        print(f"hit file+{i:#x} va={va:#x}")
        lo = max(0, i - WIDTH)
        hi = min(len(data), i + WIDTH)
        for j in range(lo, hi, 8):
            q = struct.unpack("<Q", data[j:j + 8])[0]
            mark = " <==" if j == i else ""
            print(f"   {va + (j - i):#x}: {q:#018x}{mark}")
    idx = i + 1
print("total", hits)
