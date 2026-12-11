# ASR MEMORY ATTRIBUTION - 2026-12-11

| Field | Value |
|---|---|
| Date | 2026-12-11 (run crossed midnight into 2026-12-12) |
| Branch | `asr-memory-attribution-2026-12-11` (new, from `89c5bbe`) |
| Base | `fix/streaming-memory-attribution-2026-12-11` @ `89c5bbe` (verified) |
| `main` | `9fc19e4` - untouched, no push, no merge |
| Scope | Isolated ASR-only 50-minute real-model run with native host-memory attribution; re-check of the previous 60-minute report's arithmetic. No production code, ASR settings, models or user data changed. |
| Raw data | `B:\Auraloom-ASR-Memory-Attribution-2026-12-11\` (CSV/JSON/event logs, probes, CT2 source copy) |
| Verdict | **Allocator retention, not a confirmed leak.** The repeated ~130 MB block is 4 x 32 MB write-combined host staging regions from the CUDA runtime beneath CTranslate2 (cudart is statically linked into `ctranslate2.dll`; CT2 source contains no `cudaHostAlloc` call). They are standalone `VirtualAlloc` memory, not heap, not a CT2 compute workspace, not the CT2 device caching allocator, not torch. The pool retains ~1.3-1.45 GB; in ASR-only it grew only ~20 MB over 40 min and plateaued, then fell by ~218 MB when the load stopped. Pinning is **not supported** by the residency evidence but the exact cudart call site is **UNVERIFIED** (ETW needs elevation). |

## 1. Question

The 2026-12-11 60-minute attribution report
(`REPORTS/STREAMING_MEMORY_ATTRIBUTION_2026-12-11.md`) found Private Bytes
rising ~1.88 MB/min with a repeated +157/-157 MB sawtooth and attributed the
sawtooth to the ASR stage (faster-whisper / CTranslate2) without identifying
the buffer. This run:

1. re-checks that report's arithmetic against its raw CSV;
2. runs an isolated ASR-only workload with the real models for 50 minutes
   (the only heavy job at the time) and measures the retention with native
   tooling;
3. attributes the ~130 MB block.

## 2. Method and tools

ETW (WPR `Heap` / `VirtualAllocation` / `HeapSnapshot` profiles, WPA
exporter) is installed but **cannot be started without elevation**:
`wpr -start VirtualAllocation -filemode` returns `Access is denied`
(0x80070005) for this non-admin session. No UMDH, VMMap, WinDbg or
procdump is installed. That limitation is recorded rather than worked
around.

The native attribution therefore uses a purpose-built external probe
(`experiments/asr_memory_attribution_2026-12-11/native_probe.py`) that
watches the engine process from outside and needs no elevation:

* `GetProcessMemoryInfo`: Private Bytes, Working Set, pagefile usage;
* `VirtualQueryEx`: committed private/image/mapped totals, reserved total,
  and every committed region >= 8 MB with size, protection, type and
  allocation base;
* `QueryWorkingSetEx`: page residency and the `Locked` bit for every
  region >= 8 MB - this separates persistently pinned host memory from
  lazily committed memory;
* appear / disappear / resize events for regions >= 8 MB (the native
  allocation-free stream);
* Toolhelp heap list/entries (block count, committed bytes, largest
  blocks) - the heap walk was later abandoned, see section 7.

Supporting probes in the same experiment folder:

| Script | Purpose |
|---|---|
| `analyze_asr_memory.py` | phase slopes, 5-min windows, trough fits, probe alignment; `--recheck` reproduces section 3 |
| `pool_timeline.py` | merges the two probe segments on the harness clock and tracks the live 32 MB pool |
| `wc_pool_probe.py` | differential: `context` / `torch` / `ct2_load` / `ct2_infer` / `cpu_infer` in fresh processes |
| `pinned_validation.py` | validates what `resident` / `locked` mean against known pinned allocations |

## 3. Arithmetic re-check of the previous report

Source: `B:\Auraloom-Memory-Attribution-2026-12-11\new_60min.csv` (716 rows,
3612 s), reproduced by
`analyze_asr_memory.py --recheck` ->
`B:\Auraloom-ASR-Memory-Attribution-2026-12-11\recheck_old_60min.json`.

The quoted **+1.88 MB/min** is `(9690.1 - 9624.5) MB / 35 min = 1.874`.
The two values are the **minimum of the 0-300 s window** (9624.5 MB at
t=25 s) and the **minimum of the 2100-2400 s window** (9690.1 MB): the
exact interval is **35 minutes between 5-minute window starts** (t=0 ->
2100 s), not the 39.95-minute load and not the 60-minute run. The total is
indeed **+65.6 MB**.

Other readings from the same CSV:

| Measure | Value | Interval |
|---|---|---|
| Least-squares slope, all load samples | **+1.937 MB/min** | 0-2397 s (39.95 min) |
| Trough fit (111 troughs after drops >= 40 MB) | **+2.21 MB/min** | 25-2397 s |
| Load endpoint delta | **+224.4 MB** (9630.0 -> 9854.4) = 5.62 MB/min | 0-2397 s - peak-influenced, not a floor |
| Drain | **-149.5 MB** (9859.6 -> 9710.1), LS **-7.6 MB/min** | 2402-2650 s (4.14 min) |
| Idle / release | **+5.9 MB** (9710.1 -> 9716.0), LS **+0.012 MB/min** | 2655-3612 s (15.95 min) |
| Last trough in the measurement | 9700.6 MB at t=2634 s = **+76.1 MB** over the first trough | ~44 min |

Reading: the +1.88 is arithmetically correct as a **trough-to-window-min
ratio over 35 min**, but it is a lower-envelope estimate: it must not be
multiplied by the load duration or the run duration to predict growth.
The active phase rises, the drain returns ~150 MB, and the idle phase is
flat. Active load and idle are separate regimes.

## 4. ASR-only baseline configuration

Nothing was changed for this run (recorded so a later mitigation can be
compared):

* engine `%LOCALAPPDATA%\Auraloom\engine`, Python 3.12.9;
* faster-whisper **1.2.1**, CTranslate2 **4.8.5**, torch 2.11.0+cu128,
  RTX 5080 (16 GB);
* ASR `mobiuslabsgmbh/faster-whisper-large-v3-turbo`, `device="cuda"`,
  `compute_type="int8_float16"`;
* `beam_size=1`, `vad_filter=False`, `condition_on_previous_text=False`,
  `temperature=0.0`, `compression_ratio_threshold=2.4`,
  `no_speech_threshold=0.6`, `log_prob_threshold=-1.0`;
* streaming harness: two sessions (outgoing/incoming) alternating the real
  RU/ES corpus, queue capacity 32, real ASR, stand-in MT and TTS;
* previous 60-minute report's run is the comparison baseline.

## 5. ASR-only 50-minute run

Command (B: for all output):

```bat
set AURALOOM_ATTR_OUT=B:\Auraloom-ASR-Memory-Attribution-2026-12-11
"%LOCALAPPDATA%\Auraloom\engine\Scripts\python.exe" ^
  experiments\streaming_engine_memory_attribution_2026-12-11\attribution.py ^
  --mode new --isolate asr --minutes 50 --warmup 180 --load 40 ^
  --drain 180 --sample 5 --cancel-every 100000 --tag asr_50min_2026-12-11
```

Duration: 182.8 s warm-up (excluded), **50.0 min measured** = 40 min
sustained load + 46 s drain + 9.2 min idle release. Native probe attached
for the whole run (two segments, see section 7).

| Phase | Span | Private Bytes | Slope (LS) | Working Set |
|---|---|---|---|---|
| load | 0-2399 s | 3463.4 -> 3483.6 MB | **+0.297 MB/min** (trough fit +0.598) | 1036.8 -> 1043.6 |
| drain | 2404-2450 s | 3485.1 -> 3267.2 MB | **-365.9 MB/min** | 1044.0 -> 1051.4 |
| release | 2455-3008 s | 3267.2 -> 3270.4 MB | **+0.02 MB/min** | 1051.4 -> 1055.0 |

5-minute Private Bytes minima during load: 3463.1, 3467.4, 3469.9,
3469.9, 3481.6, **3483.6, 3483.6, 3483.5** MB - the floor rises for ~25
minutes and then **plateaus** for the last 15 minutes. The sawtooth
amplitude stays 128-130 MB; its peak moved only 3591.7 -> 3613.3 MB
(+21.6 MB, less than one 32 MB slot).

After the load stops, **218 MB is returned** within 46 s and idle is flat
(+3.2 MB over 9.2 min). Working set stays 1.0-1.06 GB. VRAM from the
harness (`torch.cuda.mem_get_info`, whole device): **2390.8 MB, flat**;
torch's own allocator reserved 0 MB because CTranslate2 uses CUDA directly.
Python objects (tracemalloc): 3.09 -> 11.45 MB over load, 6.13 MB at
release end - bounded.

This does **not** reproduce the previous full-pipeline +1.88 MB/min: the
ASR-only floor grows 6x less and visibly saturates. It is also not proof of
a fix - 40 minutes is one interval, and the full pipeline also runs Zonos
and MT.

## 6. Native attribution of the ~130 MB block

Source: `asr_native2.csv`, `asr_native2_region_events.jsonl` (plus the first
probe segment), summarised in `analysis_asr_50min.json` and
`pool_timeline.json`; differential runs in `wc_probe_*.json`; pinned
validation in `pinned_validation.json`.

### 6.1 What the repeated block is

* The Private Bytes sawtooth steps are multiples of 32 MB
  (-128 MB: 42 samples, +128: 41, -96: 31, +96: 16, +/-32: 39 in the first
  probe segment).
* 2532 region events are exactly **32 MB, protect 0x404
  (PAGE_READWRITE|PAGE_WRITECOMBINE), type MEM_PRIVATE**, over **46 distinct
  base addresses** - heavy recycling of a small set of slots.
* `alloc_base == base`: standalone `VirtualAlloc` regions, **not heap**
  blocks.
* Live slots: 41-45 during load (median 42-43), 34 after idle. That is
  **1.3-1.45 GB** of write-combined host commit, i.e. ~47% of the ASR
  process's Private Bytes at a peak scan (1635 MB of 3501 MB).
* The sawtooth is **4 x 32 MB = 128 MB** (plus ~2 MB of other WC regions).

### 6.2 Which layer creates it (differential, fresh processes)

| Mode | 32 MB WC slots | Total WC MB |
|---|---|---|
| `context` (CUDA context only) | 0 | 0 (cudart not loadable without torch) |
| `torch` (`torch.cuda.init`) | **0** | 279.4 |
| `ct2_load` (WhisperModel load, no torch) | **32** | **1302.0** |
| `ct2_infer` (load + 30 transcriptions) | 32 -> **45** | 1302 -> **1730** |
| `cpu_infer` (device="cpu" control) | **0** | 0 |

Model load alone creates the pool; inference grows it by up to 13 slots;
the CPU path creates none; torch creates none of the 32 MB regions. After
the model is deleted, 25 of 32 slots are released (7 remain, 502 MB).

### 6.3 Is it pinned staging?

`QueryWorkingSetEx` says the 32 MB WC regions are **not resident** (only 6
of 2532 events had any resident page; the `Locked` bit was always 0).

Validation against known allocations (`pinned_validation.json`):

| Known allocation | protect | resident | locked |
|---|---|---|---|
| torch pinned 64 MB (cudaHostAlloc) | 0x4 | **64.0 / 64** | **0.0** |
| cudaHostAllocWriteCombined 32 MB | 0x404 | **32.0 / 32** | **0.0** |
| observed 32 MB WC pool | 0x404 | **~0** | 0.0 |

So the `Locked` bit is useless on this build (0 even for genuine pinned
memory), while **residency** separates the cases: genuine pinned memory is
fully resident, the observed pool is not. The pool therefore does not
behave like a persistent pinned allocation. It is consistent with
write-combined DMA staging that is mapped/committed only around transfers.
The exact cudart internal call site remains **UNVERIFIED** without ETW
stacks.

## 7. Probe limitations and failures

* The cross-process heap walk hung on the ASR process (first probe segment
  stopped after 300 s). The heap question is moot for the block: the 32 MB
  WC regions are standalone `VirtualAlloc`, outside any heap, so heap
  entries could not have shown them. Heap-level attribution stays
  **UNVERIFIED** for everything else.
* The probe's `nvidia-smi` query failed inside the probe; VRAM is taken
  from the harness (`torch.cuda.mem_get_info`), not from the probe.
* The probe's region scan costs ~0.7-0.9 s per 2 s sample in the probe
  process (measured in `region_scan_ms`). This is an instrumentation cost
  and the workload is not a latency benchmark; no attribution claim rests
  on latency.
* `PAGE_READWRITE|PAGE_WRITECOMBINE` is `0x404`; there is no separate
  `PAGE_NOCACHE` (0x200) in these regions.
* Without elevation there are no stacks, so "CUDA runtime beneath CT2" is
  inferred from: created by `ct2_load`, not by torch or CPU; static cudart
  inside `ctranslate2.dll`; write-combined standalone allocations; not
  heap; CT2 4.8.5 source has no `cudaHostAlloc` call.

## 8. Per-source verdicts

| Source | Evidence | Verdict |
|---|---|---|
| **Confirmed memory leak** | No source shows unbounded growth of live objects. ASR-only Private Bytes +20.2 MB in 40 min, floor plateaued after 25 min, 218 MB returned on drain, idle flat. Python traced objects bounded (11.45 MB peak, 6.13 MB at release end). | **NONE confirmed** |
| **Allocator retention** | 32 MB WC host staging pool from the CUDA runtime under CT2: 41-46 live slots (1.3-1.45 GB), recycled over 46 base addresses, grows ~1-2 slots over 40 min, released on model delete/idle. | **YES - this is the ~130 MB block's source** |
| **Bounded cache** | Working set 1.0-1.06 GB; VRAM 2390.8 MB flat; torch device allocator unaffected (0 reserved); Python objects bounded. | **Bounded** |
| **Unverified** | Exact cudart allocation site (no ETW stacks); pin state of the pool; heap-level breakdown; plateau beyond 60-120 min; full-pipeline interaction. | **UNVERIFIED** |

The ~130 MB block is therefore attributed to **host transfer staging**
(write-combined 32 MB chunks in a CUDA-runtime pool), not to a CTranslate2
workspace and not to CTranslate2's caching device allocator. It is
allocator retention (a reusable pool), not a leak, and not demonstrated to
be pinned.

## 9. Next steps

1. Re-run the ETW `Heap` / `VirtualAllocation` capture from an elevated
   session and export stacks with `wpaexporter.exe` to name the cudart
   function that allocates the 32 MB WC regions.
2. Repeat ASR-only for 2 hours to test the plateau; keep the same baseline
   config.
3. One-variable probes only, with the baseline recorded:
   `CT2_CUDA_ALLOCATOR=cub_caching`, `CT2_CUDA_CACHING_ALLOCATOR_CONFIG`,
   `CUBLAS_WORKSPACE_CONFIG` - to see which changes the WC pool. Do not
   change production settings.
4. Check whether the 1.3 GB pool is returned when the WhisperModel is
   unloaded in the product engine (the experiment keeps it loaded).

## 10. Raw data and reproduce

Raw data: `B:\Auraloom-ASR-Memory-Attribution-2026-12-11\`

| File | Content |
|---|---|
| `asr_50min_2026-12-11.csv/.json/_events.jsonl` | 50-min ASR-only harness run |
| `asr_native__seg1.csv`, `asr_native_region_events__seg1.jsonl` | probe segment 1 (0-300 s of the run) |
| `asr_native2.csv`, `asr_native2_region_events.jsonl` | probe segment 2 (whole remainder) |
| `analysis_asr_50min.json`, `pool_timeline.json`, `recheck_old_60min.json` | derived analysis |
| `wc_probe_context/torch/ct2_load/ct2_infer/cpu_infer.json` | differential runs |
| `pinned_validation.json` | pinned-memory validation |
| `ct2_source/CTranslate2-4.8.5/` | CT2 source used for the static check |

Reproduce (engine venv, from `01-ПРОЕКТ`):

```bat
set AURALOOM_ATTR_OUT=B:\Auraloom-ASR-Memory-Attribution-2026-12-11
"%LOCALAPPDATA%\Auraloom\engine\Scripts\python.exe" experiments\asr_memory_attribution_2026-12-11\analyze_asr_memory.py --harness-csv B:\Auraloom-Memory-Attribution-2026-12-11\new_60min.csv --recheck
"%LOCALAPPDATA%\Auraloom\engine\Scripts\python.exe" experiments\asr_memory_attribution_2026-12-11\pool_timeline.py --out-dir B:\Auraloom-ASR-Memory-Attribution-2026-12-11
"%LOCALAPPDATA%\Auraloom\engine\Scripts\python.exe" experiments\asr_memory_attribution_2026-12-11\wc_pool_probe.py --mode ct2_infer --count 30
"%LOCALAPPDATA%\Auraloom\engine\Scripts\python.exe" experiments\asr_memory_attribution_2026-12-11\pinned_validation.py
```
