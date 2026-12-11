# STAGE5_2_R03_MEMORY_REPORT - R-03 root cause and TTS memory growth

## 1. Identity

| Field | Value |
|---|---|
| Base commit | `c4432331ad36977d3fd042e02ffb8ff7e117fcc0` (Stage 5.1 tip, verified `git rev-parse`) |
| Branch | `fix/stage5-2-r03-memory-2026-12-11` (created from the verified tip) |
| `main` | `9fc19e4` - not touched, no push, no merge |
| App version | `2026.12.10-rc5.13` |
| OS / GPU | Windows 11 x64, RTX 5080 16 GB, driver via CUDA 12.8 |
| GUI interpreter | `C:\Python314\python.exe` 3.14.7, PySide6 6.12.0 |
| Engine/soak interpreter | `B:\Auraloom-TTS-Research-2026-12-08\env\zonos-venv` - Python 3.12.14, torch 2.9.1+cu128 (actual; Stage 5.1 reported 2.11.0) |
| Debugger | cdb 10.0.29661.1004 from the installed WinDbg package; Microsoft symbol server; no Qt 6.12 PDB available |

`GPT_HANDOFF.md` does not exist in this repository; `Documentation/AI_HANDOFF.md`
is the handoff document and was read instead. `Documentation/README.md`,
`AGENTS.md`, `ROADMAP.md` and
`experiments/stage5_1_runtime_stabilization/STAGE5_1_FINAL_REPORT.md` were read
first.

## 2. Direction A - R-03 native crash (Qt6Core)

**Status: PASS** (root cause of the reproduced crash established and fixed;
regression test added; 5/5 plain full-suite runs pass).

### 2.1 What was proven

Ten WER minidumps from the Stage 5.1 runs already existed. All ten have the
same signature: `QEventDispatcherWin32::processEvents` ->
`QEventDispatcherWin32Private::sendTimerEvent` -> `QCoreApplication::notifyInternal2`
(one dump additionally inside `sendThroughObjectEventFilters`). cdb resolved
the fault to a read of an invalid pointer while a `QTimerEvent` was being
delivered.

A full-memory minidump with the faulting `CONTEXT` was captured by running the
crashing 54-module slice in-process with an unhandled-exception filter and a
helper process that writes the dump (`MiniDumpWithFullMemory`); artifacts:
`B:\Auraloom-Stage5.2-2026-12-11\dumps\r03_full_slice53_10.dmp` (+
`.exception`, `.memory`). The dump shows:

- the receiver of the `QTimerEvent` was `0x212bfcd2c10`; its `QObjectData`
  (`d_ptr`) was `0`, i.e. the QObject no longer existed;
- `notifyInternal2+0x25` is `mov rbx,[rax+58h]` with `rax = receiver->d_ptr`
  (`threadData` at `QObjectPrivate+0x58`), faulting on address `0x58`;
- the `WinTimerInfo` had `interval = 30 ms`, `timerId = 0x2400000e`,
  `inTimerEvent = true` and `obj` pointing at the freed receiver.

A GC audit in the same runner logged every cyclic collection on a non-main
thread (artifact `r03_full_slice53_12.dmp.gc`). On the audio "emitter" thread a
generation-1 collection reclaimed 7217 objects, including an `AppState` and
its child QTimers:

```
OFFMAIN gc gen=1 collected=7217 thread=28164 (Thread-344 (emitter))
dead_qt=[('AppState', "name=''"),
         ('QTimer', "timerId=-1 active=False interval=120"),
         ('QTimer', "timerId=-1 active=False interval=50"),
         ('QTimer', "timerId=603979790 active=True interval=30"),
         ('QTimer', "timerId=-1 active=False interval=2000"),
         ('QTimer', "timerId=-1 active=False interval=4000"),
         ('LiveEngine', "name=''"), ...]
```

`603979790 == 0x2400000e` and `30 ms` are exactly the timer from the dump.
The other timers had already been stopped: this `AppState` had been shut
down, but `AppState.shutdown()` stopped only `_poll_timer`, `_status_timer`
and `_vram_timer` - the 30 ms `_ptt_timer` (started in `__init__`) kept
running. When the Python-owned `AppState` was cycle-collected on a non-Qt
thread, `~QObjectPrivate` could not unregister the timer from the main thread's
dispatcher, leaving a stale `WinTimerInfo`; the next `WM_TIMER` was delivered
to the freed QObject and crashed.

### 2.2 Fix

- `app/qtapp/app_state.py`: `shutdown()` stops `_ptt_timer` and `_mic_timer`
  (all Qt timers owned by `AppState`).
- `tests/test_tts_selection.py`, `tests/test_hotkeys_pref.py`,
  `tests/test_component_update_env.py`, `tests/test_ui_engine_policy.py`:
  every `AppState` created by a test is registered with
  `addCleanup(state.shutdown)`, so no test leaves a timer running.
- Regression tests:
  - `tests/test_stage5_2_r03_timers.py::test_shutdown_stops_every_child_timer`
    - fails without the fix with
    `QTimers still active after shutdown(): [(30, 2)]`;
  - `tests/test_stage5_2_memory.py::test_release_speaker_encoder_caches_clears_global_cache`
    - the ZONOS3 speaker-encoder cache is dropped on unload (Direction B).

No test was disabled, no assertion weakened.

### 2.3 Plain (unguarded) full-suite runs

`python -X faulthandler -m unittest discover -s tests -q` with
`QT_QPA_PLATFORM=offscreen`, automatic GC fully enabled, no guarded runner.
Every run is saved separately under `B:\Auraloom-Stage5.2-2026-12-11\`.

First batch (after the timer fix, before the memory changes):

| Run | Result | Time |
|---|---|---|
| `r03_plain_run_post_fix_01..05` | OK (skipped=1), 1433 tests, 5/5 | 73.0/70.1/72.4/71.1/69.4 s |

Final batch (finished tree, five consecutive runs):

| Run | Result | Time | SHA-256 (first 16) |
|---|---|---|---|
| `r03_plain_final_01.log` | OK (skipped=1), 1434 tests | 87.4 s | `583EDE6D2EB52AD7` |
| `r03_plain_final_02.log` | OK (skipped=1), 1434 tests | 79.7 s | `44AA777776DA3145` |
| `r03_plain_final_03.log` | OK (skipped=1), 1434 tests | 78.8 s | `A754AC1E846FEDB3` |
| `r03_plain_final_04.log` | OK (skipped=1), 1434 tests | 79.1 s | `D8AA90AAE0FF4647` |
| `r03_plain_final_05.log` | OK (skipped=1), 1434 tests | 79.7 s | `3CEE50B883AE4FAE` |

Before the fix the plain suite crashed 2/2 (Stage 5.1) and once more in this
cycle (pre-fix reproduction, `r03_plain_run_pre_fix_01.log`, exit
`-1073741819`).

### 2.4 Residual risk (not hidden)

- The general hazard is not eliminated: a Python-owned QObject with a running
  timer can still be destroyed by a cyclic collection on a non-Qt thread.
  The observed crash's live timer was the `AppState` PTT timer, now stopped;
  `LiveEngine` timers were already stopped by Stage 5.1 teardown. The fix
  removes the only live timer observed in a worker-thread collection and
  makes every test-created `AppState` deterministically shut down.
- Whether the same class of crash can reach the packaged app is **UNVERIFIED**.
  The specific `AppState` crash is test-only: `main.py` keeps `AppState` and
  `LiveEngine` alive as locals for the whole event loop and destroys them on
  the main thread at exit. But Python GC can also run on PortAudio callback
  threads in the GUI process, so the general pattern is not structurally
  impossible there.
- The exact freed object identity is now established for the reproduced
  crashes; earlier dumps were consistent with it.
- The suite prints `gc: 77 uncollectable objects at shutdown` at process exit
  (ResourceWarning). It does not affect the exit code; not investigated here.

## 3. Direction B - memory growth over TTS load/unload

**Status: PASS** (the VRAM growth is a real leak, fixed; the remaining
reserved VRAM is a measured plateau).

### 3.1 Before (Stage 5.1 20-cycle raw data, same harness)

| Metric after unload (20 cycles) | First | Last | Growth |
|---|---|---|---|
| torch allocated | 63.1 MB | 891.6 MB | +828.5 MB (~43.6/cycle) |
| torch reserved | 488.0 MB | 1726.0 MB | +1238.0 MB |
| driver VRAM (whole GPU) | 3109 MB | 4333 MB | +1224 MB |
| RSS | 9224.8 MB | 9875.6 MB | +650.8 MB |

The allocated line grows linearly. The whole-GPU driver growth (+1224 MB)
tracks the reserved growth (+1238 MB); the per-process counter introduced in
this cycle independently measured +36 MB of process VRAM over two cycles
before the fix, so the growth belongs to the soak process, not to unrelated
applications.

### 3.2 Root cause: real leak, not allocator caching

A tensor census after unload + `gc.collect()` + `torch.cuda.empty_cache()` +
`ipc_collect()` found 1255 live CUDA tensors (43.1 MB) and the count increased
by exactly one model's worth per cycle (1257 -> 2511 after two cycles).
Walking `gc.get_referrers` from a residual tensor reached
`zonos3.models.mect_speaker.MECTFbankSpeakerEmbedding` -> `VPR` (the AntSpeaker
speaker encoder). The holder is the module-level `functools.cache` on
`MECTFbankSpeakerEmbedding._get_resampler`: the cache is keyed by `self`, so
every encoder instance - and its CUDA weights - stays alive forever. The same
`@cache` pattern exists on the two sibling speaker encoders in
`zonos3/models/speaker_cloning.py`; the fix clears all three.

Proof: `cache_info()` after unload was `currsize=1`; after
`cache_clear()` the residual census went from `(1255 tensors, 43.1 MB)` to
`(1 tensor, 0.0 MB)` and torch allocated from 53.9 MB to 9.1 MB.

### 3.3 Fix

- `tools/tts_memory.py`: `release_speaker_encoder_caches()` clears the known
  ZONOS3 speaker-encoder caches (`MECTFbankSpeakerEmbedding`,
  `Qwen3SpeakerEmbedding`, `W2VBertSVSpeakerEmbedding._get_resampler`; guarded
  import; no synthesis behaviour).
- `tools/tts_backends.py`: `TtsBackend._free()` (called from `unload()`)
  invokes it before `empty_cache()`.
- `tools/packaging_rules.py`: `tts_memory.py` added to `APP_TOOL_FILES` so the
  packaged engine ships it.

### 3.4 After (this harness, cache released every cycle, 100 cycles)

All values are `after_final_gc` (unload -> drop refs -> cache_clear ->
`gc.collect()` -> `empty_cache()` -> `ipc_collect()` -> `gc.collect()`).
Raw: `B:\Auraloom-Stage5.2-2026-12-11\memory_soak_100\memory_soak\memory_5_2_100cycles.jsonl`.

| Metric | First | Min | Max | Last | First -> last |
|---|---|---|---|---|---|
| torch allocated, MB | 18.2 | 18.2 | 18.2 | 18.2 | **0.0** |
| torch reserved, MB | 388.0 | 388.0 | 388.0 | 388.0 | **0.0** |
| per-process VRAM, MB | 719.5 | 719.5 | 721.5 | 721.5 | +2.0 |
| device free, MB | 14493 | 14491 | 14493 | 14491 | -2 |
| RSS, MB | 9234.4 | 8175.2 | 9864.5 | 8182.4 | **-1052.0** |
| private commit, MB | 13426.4 | 13426.4 | 13606.4 | 13538.9 | +112.5 (oscillating, last 10 cycles -66) |
| live CUDA tensors | 3 | 3 | 3 | 3 | **0** |

Cold load P50 1142.8 ms (max 2212.8), every cycle produced 7 chunks.
After the soak process exited, no Auraloom engine process remained; process
VRAM is reclaimed by the driver on process exit, so the plateau is not a
process-lifetime artefact.

### 3.5 Interpretation

- **The VRAM growth was a real leak, not the CUDA caching allocator.** The
  allocated-tensor line grew monotonically at ~43.6 MB per cycle before the
  fix, and the census proved each cycle's growth was one retained speaker
  encoder. After the fix, allocated stays at 18.2 MB for 100 cycles.
- **The remaining 388 MB reserved is allocator/driver overhead, not growth.**
  It survives `empty_cache()` but is constant over 100 cycles; per-process
  VRAM is 721.5 MB (CUDA context + reserved pool) with +2 MB variation.
- **RSS does not leak.** The first cycle raises RSS by ~560 MB (CUDA context,
  Python heap, mmap'd weights/page cache); over the next 99 cycles it is flat
  or lower (final 8182 MB, below cycle 0). Private commit oscillates within
  ~180 MB without a trend.
- **Plateau reached** within the first cycle; 100 cycles show no upward
  trend in any GPU or RAM metric. Nothing crashed and nothing was called
  acceptable just because it did not crash.
- **Not covered:** PCM queues, cancellation, concurrent ASR+MT+TTS, and the
  product engine process (this harness drives the streaming backend directly).


## 4. Reproducible commands

```bat
:: R-03, plain suite (no guard)
cd 01-ПРОЕКТ
set QT_QPA_PLATFORM=offscreen
python -X faulthandler -m unittest discover -s tests -q

:: R-03, full dump capture (crashes ~1 run in 2)
python experiments\stage5_2_r03_memory\r03_capture_dump.py --count 53 --out B:\Auraloom-Stage5.2-2026-12-11\dumps\r03.dmp

:: memory soak (zonos venv)
set AURALOOM_STAGE5_OUT=B:\Auraloom-Stage5.2-2026-12-11\memory_soak_100
B:\Auraloom-TTS-Research-2026-12-08\env\zonos-venv\Scripts\python.exe experiments\stage5_2_r03_memory\stage5_2_memory.py --cycles 100
```

## 5. Verification and limits

| Check | Result |
|---|---|
| Plain full suite, 5 consecutive runs, GC enabled, no guarded runner | **PASS** - 5/5, 1434 tests, 1 skip, exit 0 (`r03_plain_final_01..05.log`) |
| R-03 timer regression test without the fix | **FAIL** as required: `QTimers still active after shutdown(): [(30, 2)]` |
| Speaker-cache regression test | `PASS` (`tests/test_stage5_2_memory.py`) |
| `py_compile` of all changed modules | exit 0 |
| 100-cycle TTS soak | **PASS** - exit 0, allocated/reserved/VRAM flat, see 3.4 |
| `main` untouched | `main` still `9fc19e4`; no push, no merge |

Limits: one machine, one GPU, one Qt/PySide6 version (6.12.0) and one Python
(3.14.7). No packaged build was produced in this cycle, so the
`APP_TOOL_FILES` addition is covered by tests but not by a rebuilt kit. The
soak drives the streaming backend directly and does not cover PCM queues,
cancellation, concurrent ASR+MT+TTS, or the GUI process. Whether the general
GC-vs-QObject hazard can reach the packaged GUI process is `UNVERIFIED`.

Direction verdicts: **A R-03 PASS** (root cause fixed, regression test, 5/5
plain runs; general GC hazard residual), **B Memory PASS** (real leak fixed;
remaining reserved VRAM is a measured plateau).
