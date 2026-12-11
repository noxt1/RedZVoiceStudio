# STREAMING ENGINE MEMORY ATTRIBUTION - 2026-12-11

| Field | Value |
|---|---|
| Date | 2026-12-11 |
| Branch | `fix/streaming-memory-attribution-2026-12-11` |
| Base | `fix/streaming-soak-memory-2026-12-11` @ `be76ef6` (verified) |
| `main` | `9fc19e4` - untouched, no push, no merge |
| Scope | 60-minute real-model attribution run of the new Streaming Engine, old-engine control, stage isolation, cancellation mid-Zonos-generation. No production code changed. |
| Raw data | `B:\Auraloom-Memory-Attribution-2026-12-11\` (`new_60min.csv/.json/_events.jsonl`, `old_12min.csv/.json`, `iso_tts.*`, `iso_asrmt.*`, logs) |
| Verdict | **No plateau during load within 60 min.** Private Bytes rise ~1.9 MB/min (linear, no decay) over a repeated +157/-157 MB sawtooth; the sawtooth is native host-allocator retention, not Python, and stage isolation puts it in the ASR stage (faster-whisper/CTranslate2). Python objects, CUDA device allocator, VRAM and threads are bounded/flat. Pinned-host memory is `UNVERIFIED` (host stats unavailable on this build). Release phase (idle) is flat. |

## 1. Question

The 30-minute soak (`REPORTS/STREAMING_ENGINE_REAL_MODELS_2026-12-11.md` §9)
grew the working set by ~85 MB in a near-linear trend, and the 12-minute
isolation (`REPORTS/STREAMING_ENGINE_SOAK_MEMORY_2026-12-11.md`) saw a
+156/-156 MB sawtooth with a rising floor but could not attribute it. This
cycle runs the same real-model workload for 60 minutes with separate
telemetry per source, plus an old-engine control and stage isolation.

## 2. Method

New experiment: `experiments/streaming_engine_memory_attribution_2026-12-11/
attribution.py` (analysis: `analyze_attribution.py`). Same real models and
corpus as the 2026-12-11 validation (Zonos `zonos3-mini` 24 kHz, whisper-large-v3-turbo
int8_float16 CUDA, opus-mt ru-es/es-ru CPU), same pump/drain policy, both
sessions fed alternately.

Separate sources sampled every 5 s into a raw CSV:

* **RSS and Private Bytes** - psapi `GetProcessMemoryInfo`: `WorkingSetSize`
  (RSS on Windows), `PrivateUsage` (committed), with peaks;
* **tracemalloc** - 15 frames, started at measurement start; snapshots and
  diffs by line and by file at phase edges;
* **gc census** by type - count, shallow size, numpy bytes, at the same points;
* **CUDA device allocator** - allocated / reserved / active / segments /
  retries / OOMs (`torch.cuda.memory_stats`);
* **pinned host allocator** - `torch.cuda.host_memory_stats()`;
* **VRAM** - `torch.cuda.mem_get_info()` (whole device) plus allocator reserved;
* **thread count** - Python threads and process threads;
* **queues, active requests, completed/cancelled/errors** per direction;
* **TTS/Zonos gauges** - `TTSProbe` wraps the adapter and `model.generate`,
  so a cancellation can be proven to land mid-generation.

Phases: 180 s warm-up (excluded), 40 min sustained load, queue drain
(900 s budget; drained at t=2641 s), idle release until t=3600 s. Six
cancellation probes alternate OUTGOING/INCOMING every 6 min during load.
Old-engine control: the real `tools/live_translate.py` process over IPC,
12 min, process memory via psutil plus the engine's own `stats` command.
Stage isolation (attribution only): real Zonos with stand-in ASR/MT, and real
ASR/MT with a stand-in TTS.

Limitations: tracemalloc slows the TTS path (cable underruns 676 in this run,
monitor 0) - an instrumentation cost, not shown to be a product regression;
the corpus is synthetic/Piper speech; playback is the buffer-level pump (T6);
`torch.cuda.host_memory_stats()` returns `{}` on this torch 2.11/cu128 Windows
build, so pinned host memory cannot be read directly.

## 3. Runs

| Run | Duration | Work | Private Bytes | RSS (working set) | CUDA reserved | Threads |
|---|---|---|---|---|---|---|
| new engine, real models, 60 min | 60 min measured (40 load / 4 drain / 16 release) | 980 accepted, 788 processed (394+394), 192 cancelled (96+96), 0 errors | 9630 -> 9854 at load end; 5-min medians 9791 -> 9853; trough 9624.5 -> 9690.1; drain to 9710; release 9710 -> 9716 | ~3430 -> 3470 during load, then Windows trimmed it to ~2340 / ~1714; release ~1590 -> 1554 | 3252 -> 3260 | 78-80 process / 6 Python, constant |
| old engine process, real models | 12 min | 729 commands (243 each translate/peer/incoming_speak) | medians 9821 -> 9845 -> 9857 (+3.6 MB/min) | medians 3505.6 -> 3526.7 -> 3539.1 (+3.3 MB/min) | 3248 (engine stats) | 85 after warm-up |
| new engine, stage isolation | see §10 | 146 / 839 / 1950 / 1448 accepted for Zonos / ASR+MT / ASR / MT | Zonos 7305 -> 7351; ASR+MT 4825 -> 4901; ASR 3462 -> 3472; MT 3140 -> 3142 | not analyzed per stage | Zonos 3248 -> 3254; others not visible via torch | 4-6 Python, constant |

## 4. Warm-up vs steady state

Warm-up is a different regime and must not be mixed with steady state:
after loading the models Private Bytes were **8441.6 MB**, and after the
180 s warm-up **9854.5 MB** (+1413 MB) while RSS went 2286 -> ~3430 MB.
That is the pipeline/allocator spin-up. The steady state (after warm-up)
oscillates between troughs ~9.63-9.69 GB and peaks ~9.90-9.95 GB.

## 5. Active load vs queue drain vs release

| Phase | t span | private first -> last | slope MB/min | notes |
|---|---|---|---|---|
| load | 0-2397 s | 9630.0 -> 9854.4 | +1.94 | trough fit +1.88 (first half identical), sawtooth period ~20 s |
| cancel probes | 361-2176 s | 9831.8 -> 9850.4 | in load | 6 probes, each discards 32 queued segments |
| drain | 2402-2650 s | 9859.6 -> 9710.1 | -7.6 | backlog processed, no new submits |
| release | 2656-3612 s | 9710.1 -> 9716.0 | +0.01 | idle, flat |

The load phase does **not** plateau: 5-min troughs rise monotonically
9624.5, 9633.9, 9641.0, 9645.6, 9656.2, 9675.3, 9677.5, 9690.1 MB. The
release phase is flat only because no work is running.

## 6. Per-source attribution

| Source | Evidence (start -> end) | Verdict |
|---|---|---|
| Python objects | traced 0.38 -> 5.58 MB over load; end-release by file: harness 3.69 MB, `real_models.py` 1.30 MB (`last_audio` + bounded `Calls`), `runtime.py` 0.58 MB, `metrics.py` 0.14 MB, Zonos module 0.02 MB. gc census: `RequestMetrics` at cap (513/512), engine types bounded, dominant growth is 77k tuples (5.4 MB). | **BOUNDED CACHE** - no unbounded engine container; growth dominated by harness/telemetry and capped caches |
| PyTorch device allocator (CUDA) | allocated 2299 -> 2325 MB, reserved 3252 -> 3260 MB, segments 107 -> 115, retries 0, OOMs 0; flat in release | **BOUNDED CACHE** (allocator retention, flat) |
| Pinned host memory | `torch.cuda.host_memory_stats()` returns `{}` on this build; no other public host-allocator probe | **UNVERIFIED** - tool unavailable, not absence of memory |
| Native runtime / host allocator | Private Bytes sawtooth +157/-157 MB, 120 rises / 121 drops, median drop 157.4 MB; residual after traced and host reservation is ~179 MB at load end; floor rises 1.88 MB/min; working-set trim takes RSS 1554 -> 4.1 MB with Private unchanged 9716 MB; after models close Private 9716 -> 8925 MB. Stage isolation (§10) puts the repeated block in the **ASR stage** (faster-whisper / CTranslate2): ASR only repeats exact -129.7 MB drops, Zonos only and MT only do not | **ALLOCATOR RETENTION** - native host allocator inside the ASR stack; the exact CTranslate2 buffer (pinned staging vs workspace vs CUDA host allocator) is not established |
| VRAM (device) | device used 5645-5767 MB (shared GPU, includes other processes); torch reserved flat | **BOUNDED CACHE** |
| Threads | 78-80 process threads, 6 Python threads, constant; Zonos generate started = finished = 889 | no leak |

No component is declared `LEAK`: no source shows unbounded growth of live
objects. The floor creep is real but allocator-shaped (repeated full
release, reclaimable working set, flat device allocator).

## 7. Plateau

**Not reached during load within 60 minutes.** Trough slope +1.88 MB/min
with no decay (first-half and overall fits agree); 5-min peak medians
9920.9 -> 9953.1 MB. The earlier 12-minute report's decaying-slope reading
is **not reproduced** by this longer run. The only flat stretch is the idle
release (0.012 MB/min), which does not prove a load plateau.

## 8. Cancellation (both directions, mid-Zonos-generation)

Six probes, alternating OUTGOING/INCOMING, all landed while
`zonos_generate_active = 1` (proven by the `model.generate` gauge):

| Direction | quiesce s | discarded queued | chunks after cancel | other direction processed |
|---|---|---|---|---|
| OUTGOING | 2.89 | 32 | 0 | 0 |
| INCOMING | 2.02 | 32 | 0 | 0 |
| OUTGOING | 1.27 | 32 | 0 | 0 |
| INCOMING | 0.50 | 32 | 0 | 0 |
| OUTGOING | 1.31 | 32 | 0 | 0 |
| INCOMING | 8.84 | 32 | 0 | 1 |

All six quiesced (active 0, queue 0). The current Zonos backend cannot
interrupt `model.generate`, so cancellation takes effect at the next
clause/chunk boundary: quiesce time is the remaining generation of the
current clause (median 1.67 s, worst 8.84 s). No chunk was yielded after
the cancel. The other session kept its own state (processed in the longest
probe); the shared TTS lock means it can be blocked while the cancelled
generation finishes - that is the serialized model stack, not shared state.

## 9. Old engine control

12 minutes, 729 commands, same corpus. RSS window medians 3505.6 -> 3526.7
-> 3539.1 MB (+3.3 MB/min), Private 9821.3 -> 9845.0 -> 9857.3 MB
(+3.6 MB/min; second-half slope 4.35 MB/min). The same sawtooth appears
(19 drops, median 64 MB, period ~35 s). The drift therefore exists in the
old engine too, at least as fast per minute - it follows the shared model
stack, not the two-session Streaming Engine.

## 10. Stage isolation

Same engine and harness, one real stage per run (the other stages replaced by
instant stand-ins), 45 s warm-up then 5 min load:

| Isolated stage | Accepted | Repeated drops (< -40 MB) | Median amplitude | Trough at 1 min -> 5 min | Load delta |
|---|---|---|---|---|---|
| Zonos (real TTS; ASR/MT stand-ins) | 146 | **0** | - | 7305 -> 7342 MB | +46 MB |
| ASR + MT | 839 | 8 | 129.9 MB | 4825 -> 4899 MB | +74 MB |
| ASR only | 1950 | **18** | **129.7 MB** | 3462 -> 3472 MB | +10 MB |
| MT only | 1448 | **0** | - | 3140 -> 3142 MB | +2 MB |

Reading: the repeated ~130 MB block is allocated and released by the **ASR
stage** (faster-whisper over CTranslate2). MT alone and Zonos alone do not
reproduce it; ASR alone reproduces it with an almost exact block size
(-129.7 MB, occasionally -96.2 or -224.5 = combinations). The Zonos-only run
rose +46 MB over 5 min without any release, but that window is not separated
from allocator warm-up (single 5-min run) - it is not called a leak.
These runs are 5 min each and are evidence for attribution only; the 60-min
run above is the primary measurement.

## 11. What stays UNVERIFIED

- Which CTranslate2/faster-whisper buffer is the ~130 MB block (pinned host
  staging, CUDA host allocator or an internal workspace) and why its floor
  creeps. `torch.cuda.host_memory_stats()` is empty on this build; an
  ETW/UMDH heap trace of the engine process or CTranslate2 allocator stats
  is needed.
- The plateau beyond 60 min of load (the floor still rose linearly).
- Underruns under instrumentation versus un-instrumented, as a controlled A/B.

## 12. Next steps

1. Trace the ASR-native sawtooth with a tool that sees native allocations:
   Windows heap tracing (UMDH/ETW) on the engine process, or CTranslate2
   allocator stats; decide whether the ~130 MB block is pinned staging or a
   workspace.
2. Repeat the ASR-only isolation for 30-60 min to see whether its trough
   keeps rising or plateaus, and test one candidate mitigation at a time
   (e.g. CTranslate2 compute type / workspace or a pinned-buffer reuse)
   without changing the production engine.
3. Do not claim a plateau: a 2-hour load run is needed to see whether the
   floor saturates.
4. Keep the Human Listening Gate separate: nothing here changes the product
   engine decision.

## 13. Reproduce

```bat
cd 01-ПРОЕКТ
set PYTHONIOENCODING=utf-8
"%LOCALAPPDATA%\Auraloom\engine\Scripts\python.exe" ^
    experiments\streaming_engine_memory_attribution_2026-12-11\attribution.py ^
    --mode new --minutes 60 --warmup 180 --load 40 --drain 900 --cancel-every 360 --tag new_60min
"%LOCALAPPDATA%\Auraloom\engine\Scripts\python.exe" ^
    experiments\streaming_engine_memory_attribution_2026-12-11\attribution.py ^
    --mode old --minutes 12 --tag old_12min
"%LOCALAPPDATA%\Auraloom\engine\Scripts\python.exe" ^
    experiments\streaming_engine_memory_attribution_2026-12-11\attribution.py ^
    --mode new --isolate tts --minutes 8 --warmup 45 --load 5 --drain 180 --tag iso_tts
"%LOCALAPPDATA%\Auraloom\engine\Scripts\python.exe" ^
    experiments\streaming_engine_memory_attribution_2026-12-11\attribution.py ^
    --mode new --isolate asr_mt --minutes 6 --warmup 45 --load 5 --drain 60 --tag iso_asrmt
```

Results: `B:\Auraloom-Memory-Attribution-2026-12-11\`.
