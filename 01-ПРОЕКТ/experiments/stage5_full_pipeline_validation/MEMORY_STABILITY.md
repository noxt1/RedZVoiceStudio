# MEMORY_STABILITY

Harness: `stage5_memory.py`, 5 ZONOS3-Mini load -> warmup -> generation ->
unload -> full cleanup cycles, RTX 5080 16 GB (WDDM, shared).
Raw: `B:\...\raw\memory_stability.json`.

## Per cycle

| Cycle | Cold load | VRAM driver before -> after load -> after unload | RSS after unload | Threads |
|---|---|---|---|---|
| 0 | 2 171 ms | 2 290 -> 6 121 -> 3 109 MB | 9 256.8 MB | 60 |
| 1 | 1 124 ms | 3 109 -> 6 193 -> 3 145 MB | 9 796.1 MB | 59 |
| 2 | 1 218 ms | 3 145 -> 6 236 -> 3 199 MB | 9 797.3 MB | 59 |
| 3 | 1 137 ms | 3 199 -> 6 285 -> 3 257 MB | 9 822.1 MB | 56 |
| 4 | 1 131 ms | 3 257 -> 6 329 -> 3 397 MB | 9 830.9 MB | 56 |

- Cold load P50 **1 137 ms** (first 2 171 ms), peak driver during work
  ~6.1-6.3 GB of 16 GB.
- Threads after unload: 56-60, no thread growth.
- **VRAM after unload grows monotonically: +288 MB over 5 cycles**
  (~72 MB/cycle). It is not "returned to baseline": the CUDA context plus
  allocator caching keeps growing slightly.
- RSS after unload: +574 MB over 5 cycles, but +35 MB after cycle 1 - a
  one-time allocator/import cost followed by a plateau.

## Reading

There is **no uncontrolled growth** in the sense of runaway or per-generation
leaks (RSS plateaus, threads stable), but the after-unload driver line is not
flat. Stage 4 saw a single 6 205 -> 3 077 MB release; repeated cycles expose
a slow residual. Whether +72 MB/cycle is CUDA allocator fragmentation or a
real leak needs more cycles and a per-phase `cudaMemoryInfo` diff - recorded
as a condition, not claimed fixed.

**Status: MEASURED, residual non-zero.** 5 cycles, no hidden runaway, but
after-unload VRAM is +288 MB and RSS +574 MB vs cycle 0.
