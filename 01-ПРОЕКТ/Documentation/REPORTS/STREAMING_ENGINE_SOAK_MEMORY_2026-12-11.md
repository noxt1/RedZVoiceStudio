# STREAMING ENGINE SOAK MEMORY ISOLATION - 2026-12-11

| Field | Value |
|---|---|
| Date | 2026-12-11 |
| Branch | `fix/streaming-soak-memory-2026-12-11` |
| Base | `test/streaming-engine-real-models-2026-12-11` @ `d50b88b` (verified HEAD) |
| `main` | `9fc19e4` - untouched, no push, no merge |
| Scope | Isolate the host-memory drift of the 30-minute real-model soak. No production code changed; new experiment only. |
| Artifacts | `B:\Auraloom-Soak-Memory-2026-12-11\` (`soak_new.json`, `soak_old.json`, `soak_fake.json`, logs) |
| Verdict | **No leak in the new Streaming Engine.** The host-memory growth is model-stack/allocator behaviour, present in the old engine too, fully reclaimable at working-set level, bounded Python state, decaying slope, no plateau measured within 30 min (UNVERIFIED beyond). VRAM and threads stable. |

## 1. Question

The 30-minute soak of the two-session Streaming Engine (`REPORTS/
STREAMING_ENGINE_REAL_MODELS_2026-12-11.md` §9) grew working set by ~85 MB
in a near-linear trend (warm span 122.9 MB, ~2.8 MB/min) while VRAM
(3244 -> 3248 MB) and threads (6 -> 6) were flat. The source was not
isolated. This cycle repeats the workload shorter with object-level
instrumentation and compares the old engine, the new engine and the
prototype alone.

## 2. Method

New experiment: `experiments/streaming_engine_soak_memory_2026-12-11/
soak_memory.py`. It reuses the real-model pieces of the previous experiment
(`real_models.py`, `corpus.py`) and the same workload loop, pump and drain
policy, then adds:

* **tracemalloc** (started after warm-up, 15 frames) with snapshots at warm
  start, middle and end and diff by line and by file. It sees Python
  allocations only - torch/numpy/CTranslate2 C++ mallocs are invisible to it.
* **gc census** by type (`gc.get_objects()`, after `gc.collect()`) with
  count/shallow-size deltas and a one-level referrer summary.
* **per-request state probes** of all four `MemoryPcmBuffer` instances
  (`_pushed/_played/_pending_rid/_floor/_ended/_cancelled/_live/_retired/
  _entries`), session queues, cancellation registry and metrics registry.
* working set, private committed bytes, CUDA allocated/reserved, threads
  every 5 s; a working-set trim (`SetProcessWorkingSetSize(-1)`) at the end.

Modes: `new` (in-process `StreamingEngineCore`, both sessions, real models),
`old` (the real `tools/live_translate.py` process over IPC, driven with the
same corpus; process memory sampled with psutil), `fake` (the same engine
with numpy-only fake ASR/MT/TTS - isolates the prototype from the model
stack).

Limitations: the corpus is synthetic/Piper speech, playback is the
buffer-level `pump()` (T6), and tracemalloc slows the TTS path (see §8).

## 3. Runs

| Run | Duration | Work | Working set | Private bytes | VRAM reserved | Threads |
|---|---|---|---|---|---|---|
| new engine, real models (instrumented) | 12 min | 347 accepted, 261 processed, 0 errors | 3415.6 -> 3451.5 MB; window medians 3430.0 / 3441.3 / 3447.9 (+11.3, +6.6 per 5 min) | window medians 9783.1 / 9796.2 / 9805.4 (+13.1, +9.2 per 5 min); floor 9608 -> 9630 -> 9646 | 3250 -> 3252 (flat) | 6 -> 6 |
| prior 30-min soak, same code (un-instrumented) | 30 min | 1276 accepted, 1116 processed, 160 discarded | warm span 122.9 MB, ~2.8 MB/min | medians 9824 -> 9924 (no plateau) | 3244 -> 3248 (flat) | 6 -> 6 |
| old engine process, real models | 10 min | 579 commands (193 each of translate/peer/incoming_speak) | RSS medians 3503 -> 3525 (+4.4 MB/min) | medians 9813 -> 9830 (+3.4 MB/min); floor 9662 -> 9738 | not sampled (subprocess) | 70 -> 86, stable at ~86 after 40 s |
| prototype only, fake adapters | 6 min | 2122 accepted, queues drained, 0 underruns | 42.2 -> 47.3 MB; second-half slope 0.16 MB/min | 513.3 -> 518.2 MB; second-half slope 0.1 MB/min | n/a | 4 -> 4 |

Reading: both real-model engines drift by the same order - the old engine,
at higher phrase throughput, drifts at least as fast per minute. The
prototype alone warms up by ~5 MB and flattens. That is the central
comparison: the drift follows the model stack, not the two-session engine.

## 4. Retained objects with evidence (new engine, 12 min)

tracemalloc, warm start -> end (all files):

| Site | Retained at end | At mid | What it is |
|---|---|---|---|
| `soundfile.py:1403` (`np.empty` in `sf.read`) | 6.5 MB, 46 arrays | 18.3 MB, 134 arrays | source utterance audio held by the **bounded** session queues (capacity 32 per session); it went **down** after drain, so it is queue backlog, not a leak |
| `real_models.py:390` (`np.concatenate` for `last_audio`) | 0.4 MB, 4 objects | 0.8 MB | last synthesized audio per language - bounded (2 languages) |
| `runtime.py:480` `RequestMetrics.begin` | 63 KB, 448 | 25 KB | request records, capped by `deque(maxlen=512)` |
| `metrics.py:111` mark dicts | 63 KB | 25 KB | part of the same capped records |
| `runtime.py:491` `_pushed[rid]` | 26 KB, 1106 | - | per-request table, LRU-bounded |
| `session.py:182` `stats.as_dict()` and `soak_memory.py:96-151` | ~0.4 MB | ~0.3 MB | **harness** samples and census, not the engine |

gc census (warm start -> end): tuples +22452 (1.6 MB), dicts +430 (0.2 MB),
`RequestMetrics` +224 (end 263 <= 512), `torch.Tensor` +24 (end 141),
Zonos per-generation objects (`_Sampling`, `Zonos3MiniCache`, `_Branch`)
+2 each (end 3 - does **not** scale with the 347 requests). In the fake run
the tuple growth saturated (13.5 k at 3 min, 14.4 k at 6 min), so it is not
per-request linear. No engine type grows past its cap.

Buffer state at end: `cable_out` `_pushed=130`, `_played=130`,
`_pending_rid=132`, `_ended=131`, `_cancelled=2`, `_live=0`,
`_retired=133`, `_entries=0`; `monitor_out` analogous. `_retired` stayed far
below the 512 LRU bound.

## 5. Bounds checked

| Container | Bound | Measured |
|---|---|---|
| `MemoryPcmBuffer` per-request tables | LRU 512 ids (`max_retired`) | 133 (real run), 587 (fake run) |
| `MetricsCollector._finished` | `deque(maxlen=512)` | 263 (real), 514 (fake) |
| `CancellationManager._requests` | 256, overflow counted | live <= 1 at sample instants |
| `StreamSession` queue | 32 per session | max 32, 0 after clean drain |
| MT context | 4 | 4 |
| `Calls` recorder | 2000 per key | not reached |
| `last_audio` | one array per language | 2 |

`_retired` exceeded 512 in the fake run (587) because `read()` retires ids
without pruning (the audio callback must stay cheap); the next producer
operation prunes it back to 512. It is still bounded by 512 + ids retired
since the last producer call (at most the queued chunks). Documented, not
"fixed" - adding work to the device callback for 5 KB would be the wrong
trade.

## 6. Leak or cache/allocator?

Evidence for **allocator/model-stack retention, not a live-object leak**:

1. Private bytes show a regular sawtooth: +~156 MB then -~156 MB, repeating
   every ~50-80 s in the new engine, and +~95 MB / -~95 MB every ~20-25 s in
   the old engine. Memory is repeatedly released - live leaked objects
   would not come back down.
2. The sawtooth's floor rises slowly (new: 9608 -> 9646 MB; old: 9662 ->
   9738 MB) - the allocator keeps a growing high-water mark.
3. The slope decays: window medians +13.1 then +9.2 MB per 5 min (new),
   versus +31, +21, +18, +14, +16 over the prior 30 min.
4. Every Python container with a cap is at or below it; tracemalloc shows
   no unbounded engine site.
5. The working set is entirely reclaimable: after `SetProcessWorkingSetSize
   (-1)`, working set fell from 3312.6 to 5.8 MB while private stayed at
   ~8.9 GB (8868.6 -> 8886.7 MB, within noise). Working-set growth is
   resident pages, not proof of retention.
6. The prototype alone (fake adapters, 2122 requests) plateaus at +5 MB.

## 7. Plateau

Not measured within 30 min: the prior 30-min run still rose +16 MB in its
last 5-min window, and this 12-min run decays but does not flatten. An
exponential fit on the 5-min medians gives a time constant of ~20 min and
saturation ~50-70 MB above the 30-min point (`ESTIMATED`, not measured).
The exact plateau time is **UNVERIFIED**; a 60-minute un-instrumented run
is the next measurement.

## 8. VRAM, underruns, errors

VRAM stayed flat in every real run (new: reserved 3250 -> 3252 MB,
allocated 2321.7 -> 2324.9 MB; prior 30-min: 3244 -> 3248 MB). Threads were
stable (new 6 -> 6; fake 4 -> 4; old ~86 after warm-up).

Errors: 0 in all runs. Underruns: 0 in the prior clean 30-min soak and 0 in
the fake run; the instrumented run counted cable 388 during the measured
phase and 124 more during drain (monitor 0). The same runtime at
`d50b88b` had 0 underruns un-instrumented, and tracemalloc runs the TTS
path much slower here (tts_ms_last ~6.7 s), so the underruns are an
**instrumentation cost**, not a product regression - not independently
proven, stated as an attribution. For the same reason the instrumented run's
drain timed out (queues 10/10 at stop, one stuck worker mid-clause); the
clean 30-min soak drained to 0/0 with no stuck threads.

## 9. What stays UNVERIFIED

- The plateau beyond 30 min (60-min run).
- Which C++ allocator retains the floor: CUDA pinned-host allocator,
  CTranslate2/torch CPU pools or Windows heap fragmentation. torch 2.11
  exposes `torch.cuda.host_memory_stats()`; it was added to the harness
  after the real runs, so the next real run will attribute it.
- Underruns under instrumentation versus un-instrumented, as a controlled
  A/B.

## 10. Reproduce

```bat
cd 01-ПРОЕКТ
set PYTHONIOENCODING=utf-8
"%LOCALAPPDATA%\Auraloom\engine\Scripts\python.exe" ^
    experiments\streaming_engine_soak_memory_2026-12-11\soak_memory.py ^
    --mode new --minutes 12 --warmup 60 --trim
"%LOCALAPPDATA%\Auraloom\engine\Scripts\python.exe" ^
    experiments\streaming_engine_soak_memory_2026-12-11\soak_memory.py ^
    --mode old --minutes 10
python experiments\streaming_engine_soak_memory_2026-12-11\soak_memory.py ^
    --mode fake --minutes 6 --warmup 15 --trim
```

Results: `B:\Auraloom-Soak-Memory-2026-12-11\soak_*.json`.
