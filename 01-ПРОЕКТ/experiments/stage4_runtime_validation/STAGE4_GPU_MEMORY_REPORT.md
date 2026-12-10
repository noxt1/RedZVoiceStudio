# STAGE4_GPU_MEMORY_REPORT

GPU memory of the real ZONOS3-Mini path per phase, in three separate domains:
torch **allocated**, torch **reserved** and **driver used** (nvidia-smi). A
decrease in allocated memory is never presented as a full driver return.

- Branch: `integration/stage4-runtime-validation-2026-12-10`, base `bf4ac2f`
- Command: `python experiments/stage4_runtime_validation/stage4_gpu_memory.py`
- Raw: `B:\Auraloom-Stage4-Runtime-2026-12-10\raw\gpu_memory.json`,
  `B:\Auraloom-Stage4-Runtime-2026-12-10\raw\soak.json` (5 reload cycles)
- GPU: RTX 5080 16 GB, WDDM. The driver number includes the CUDA context of
  this process and other desktop apps (2 257 MB used before this process).

## 1. Per phase

| Phase | driver used MB | torch allocated MB | torch reserved MB |
|---|---|---|---|
| before load | 2 257 | 0,0 | 0,0 |
| after model load | 6 083 | 1 690,3 | 3 538,0 |
| after conditioning | 6 151 | 1 744,2 | 3 580,0 |
| after warmup | 6 173 | 2 308,7 | 3 592,0 |
| during generation (max) | **6 205** | **2 348,5** | **3 616,0** |
| after completion | 6 205 | 2 308,7 | 3 616,0 |
| after cancel | 6 205 | 2 308,7 | 3 616,0 |
| after adapter unload (model still referenced by the bench holder) | 5 019 | 2 308,7 | 2 430,0 |
| after unload + model dropped + `empty_cache` | **3 077** | **63,1** | **488,0** |
| after reload | 6 160 | 1 753,4 | 3 572,0 |

## 2. What the numbers mean

- Model load costs ~3,8 GB of driver memory (6 083 - 2 257). The torch
  allocated figure (1,69 GB) is smaller than the driver delta because the CUDA
  context, allocator segments and non-torch buffers also count. Neither number
  alone is "the model size".
- Conditioning adds ~68 MB driver (+53,9 MB torch allocated): that is the
  lazily loaded MECT speaker encoder, not the cached artifact (768 B).
- Warmup adds ~0,56 GB allocated (codec stream / capture buffers).
- Generation peaks at 6 205 MB driver and 2 348,5 MB allocated - no growth
  after completion or cancel (same numbers).
- `unload()` + dropping the model returns the driver from 6 205 to
  **3 077 MB**: 3 128 MB returned, ~820 MB above the pre-load baseline remains
  as CUDA context/fragmentation. This is a real return, not a complete one, and
  it is stated as such.
- Reserved memory is a torch pool: it can stay large while allocated is low
  (2 430 MB reserved vs 2 308,7 MB allocated after the adapter-only unload).
  Only `empty_cache()` after dropping references moved it to 488 MB.

## 3. Reload cycles (soak, 5 cycles)

| Cycle | allocated before | allocated after unload | allocated after reload | reserved after reload |
|---|---|---|---|---|
| 0 | 1 753,7 | 63,4 | 2 308,7 | 3 602 |
| 1 | 2 308,7 | 63,4 | 2 308,7 | 3 606 |
| 2 | 2 308,7 | 63,4 | 2 309,4 | 3 606 |
| 3 | 2 309,4 | 63,4 | 2 308,9 | 3 612 |
| 4 | 2 308,9 | 63,4 | 2 308,7 | 3 612 |

No uncontrolled growth: reserved rises 40 MB over five reloads (allocator
fragmentation), allocated is flat. Each unload returns to ~63 MB allocated /
488 MB reserved.

## 4. Conditioning cache budget

The 512 MB budget is **NOT approved**. Measured artifact: 768 B host (192
float32). The CUDA domain delta of a prepare was +0,0 MB allocated / +246 MB
reserved (the reserved pool is kept by torch). A budget must be set from a
per-backend measurement in a declared `MemoryDomain`, not from the historical
number.

## 5. Verdict on CUDA release

Release works (3,1 GB returned across five cycles, stable reload), with a
~0,8 GB residual context cost. It is **not** a "full driver return" claim and
not a production-ready CUDA cache: the allocator keeps reserved segments until
`empty_cache`, and the residual is expected on WDDM with other apps on the GPU.
