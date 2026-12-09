# STAGE_3_STEP_3_PLAYBACK_DEFECT_REMEDIATION

Remediation of the three playback defects that Stage 3, step 2 found on real
hardware (D-RT-1, D-RT-2, D-RT-3). Only the minimal production changes needed
for those defects were made; the scheduler, adaptive buffer, single playback
owner and PCM scheduling were not implemented.

| Field | Value |
|---|---|
| Document | `REPORTS/STAGE_3_STEP_3_PLAYBACK_DEFECT_REMEDIATION.md` |
| Version | 1.0 |
| Date | 2026-12-09 |
| Repository | `C:\Users\cyril\Downloads\123\redz_mx_soundboard` |
| Base branch | `feat/stage3-runtime-validation` |
| Base SHA | `f5268324851357c8c9fa118ebc6ab9e59cc19c9a` (verified with `git ls-remote origin feat/stage3-runtime-validation` before branching) |
| Work branch | `fix/stage3-playback-defects` |
| Code/test commits | `5fb66b4` (D-RT-1), `908f5ea` (D-RT-2), `9ffdac2` (D-RT-3) |
| Docs commit | tip of `fix/stage3-playback-defects` (this document) |
| Base `main` | `9fc19e4` — not touched, no merge |
| ROADMAP stage | Stage 3, step 3 (defect remediation after the step 2 runtime validation); Stage 3 remains `IN PROGRESS` |
| Status | D-RT-1 **FIXED**, D-RT-2 **FIXED**, D-RT-3 **FIXED**; audible start/T7 and a repeated 30-minute soak remain outside this work |
| Raw runtime data | `B:\Auraloom-Stage3-Step3-2026-12-09\raw\` (outside the repository) |

Status vocabulary: **PASS / FAIL / PARTIAL / UNVERIFIED / NOT APPLICABLE**. A
mock test alone never raises a hardware claim to PASS.

---

## 1. Initial state

- The repository was on `feat/stage3-runtime-validation`, clean except for
  untracked audit documents that belong to the user (not touched).
- `git ls-remote origin feat/stage3-runtime-validation` returned
  `f5268324851357c8c9fa118ebc6ab9e59cc19c9a`, equal to the local HEAD: the base
  had not moved, so no re-inspection of a moved base was needed.
- The new branch `fix/stage3-playback-defects` was created from that exact SHA.
- Baseline before any change: `python -m unittest discover -s tests -q` →
  **1006 tests OK, 1 skip**; `compileall` exit 0.

## 2. D-RT references

| Defect | Source of the finding | Status in step 2 | Status now |
|---|---|---|---|
| D-RT-1 | `REPORTS/STAGE_3_STEP_2_RUNTIME_VALIDATION.md` §3, §6, §13; `PROJECT_STATUS.md` | documented, not fixed (pre-existing production) | **FIXED** |
| D-RT-2 | same report §11, §13; soak teardown | documented, not fixed (instrumentation edge) | **FIXED** |
| D-RT-3 | same report §11, §13; direct check and 30-minute soak | documented, not fixed (metrics memory) | **FIXED** |

The step 2 report is not rewritten; this document adds the remediation and the
step 2 conclusions stay as historical evidence.

## 3. Root cause confirmed by code and tests

**D-RT-1.** `LiveEngine._ensure_incoming_playback` called
`sd.OutputStream(..., samplerate=lc.SR_TTS, blocksize=int(lc.SR_TTS * 0.05))`
and nothing else: one hardcoded rate (24 kHz), no format validation, no
candidate loop, no rescale of the queued PCM, and `except Exception: return`
after setting `_incoming_playing = False`. On the Razer Nari endpoint WASAPI
shared rejects 24 kHz (`-9997 Invalid sample rate`), so the fallback output was
silently never opened. `_incoming_callback` also attributed the ledger at
24 kHz regardless of the real stream rate.

**D-RT-2.** `MicBridge.stop()` called `self.metrics.cancel("bridge_stop")`
*before* `stream.stop()/close()`. PortAudio keeps an in-flight callback alive
during `stop()`, and the callback consumes PCM under `MicBridge._lock`; the
pending metadata had already been removed by `cancel`, so `note_take` found no
record and counted the samples in `unattributed_samples` (5120 in the soak).
The same teardown family had two smaller leaks: `_open_monitor()` cleared
`_mon_q` without cancelling its ledger entries, and the fallback playback trim
in `LiveEngine._ensure_playback` popped PCM without `note_drop`.

**D-RT-3.** `note_drop` reduced `buffered` but never evaluated completion, and
`_maybe_complete` was only called from `note_take`. A finished request whose
tail was dropped therefore stayed `active` forever; `_prune` removes only
terminal records, so the table grew without bound (1505 records after the
soak). `_prune` also counted all records instead of terminal ones and could run
inside the cancel loop and delete a record that had not been cancelled yet.

**Discrepancy recorded.** `PROJECT_STATUS.md` at the base said the branch was
`feat/stage3-audio-instrumentation` at `2922efa`, while the actual checkout and
remote were `feat/stage3-runtime-validation` at `f526832`. The code and the
step 2 report agree with the actual checkout; the status header was stale and
is corrected in the docs commit.

## 4. Changed files and reasons

| File | Reason |
|---|---|
| `app/qtapp/live_engine.py` | D-RT-1: rate candidate negotiation (`query_devices` default rate, source 24 kHz, common rates), `check_output_settings` validation, real open attempt, phase-carrying resample, actual-rate ledger, idle grace, device/liveness reopen, diagnosable failure that keeps the queue. D-RT-2: ledger `note_drop` for the fallback playback trim. |
| `app/mic_bridge.py` | D-RT-2: `_closing` lifecycle flag; `stop()` now blocks producers, stops/closes streams, then classifies the remainder as discarded and clears queues; monitor reopen cancels its stale queue before clearing; `ensure_alive` cannot install a stream after stop. |
| `app/playback_metrics.py` | D-RT-3: completion on drop, bounded retention by count and age, pending/active protection in pruning, aggregate totals that survive compaction, snapshot counts, `limit=0` statistics, lifecycle reopen on seq reuse. D-RT-2 support: no pruning inside the cancel loop. |
| `tests/test_incoming_playback_rates.py` | 10 fake-backend tests for D-RT-1. |
| `tests/test_playback_teardown.py` | 11 deterministic concurrency/teardown tests for D-RT-2. |
| `tests/test_playback_retention.py` | 15 retention/terminal/seq-reuse tests for D-RT-3. |

No other production file changed. IPC, QML, settings, TTS/ASR/MT, segmentation,
model files and user data were not touched.

## 5. Architecture decisions

1. **Incoming fallback output negotiates its rate.** The source PCM contract
   stays `lc.SR_TTS` (24 kHz). The stream is opened at the first rate that the
   audio stack actually accepts; queued PCM is resampled to that rate with a
   fractional-position carry so chunk boundaries do not restart the phase. The
   ledger's sample rate is the actual output rate. There is no "always 48 kHz"
   rule: 48 kHz is only one candidate.
2. **Teardown ordering is a contract.** For a callback sink: forbid new
   pushes → stop/close streams (the backend waits for the active callback) →
   cancel/drain remaining metadata → clear PCM → mark the lifecycle closed.
   No lock is held while stopping a stream, and no callback is waited for from
   inside a callback.
3. **Terminal retention is bounded and observable.** Terminal records are kept
   by count (`MAX_TERMINAL_RECORDS = 256`) and age
   (`MAX_TERMINAL_AGE_SEC = 300`), configured in one place. Active records,
   records with buffered samples and records referenced by pending metadata are
   never removed. Aggregate counters live on the ledger, so pruning does not
   lose the totals.

These decisions are recorded in `DECISIONS.md` (D-17, D-18).

## 6. Tests before and after

- Baseline at `f526832`: **1006 OK, 1 skip**.
- The 36 new tests were also run against a detached worktree of `f526832`
  (with only the new test files copied in): **Ran 36 tests, FAILED
  (failures=11, errors=19)** — 6 passed, the rest fail/error exactly because
  the defects or the new APIs are missing. Output:
  `B:\...\raw\new_tests_on_base.txt`.
- After the three fixes: **1042 OK, 1 skip** (1006 + 36).

Per file after the fixes: `test_incoming_playback_rates` 10 OK,
`test_playback_teardown` 11 OK, `test_playback_retention` 15 OK. Existing tests
were not weakened or removed.

## 7. Exact commands and results

| Command | Result |
|---|---|
| `git ls-remote origin feat/stage3-runtime-validation` | `f5268324851357c8c9fa118ebc6ab9e59cc19c9a` |
| `python -m compileall -q app tools tests` | exit 0 |
| `python -m unittest discover -s tests -q` | **Ran 1042 tests, OK (skipped=1)** |
| `python tests\runtime\stage3_runtime.py cadence --seconds 3` | `cable_out` 143, `monitor_out` 142, `playback_out` 62, `incoming_out` **61** callbacks; 0 underruns; 0 missed callbacks; no PortAudio status flags |
| `python tests\runtime\stage3_runtime.py offsets` | 8/8 scenarios PASS |
| `python tests\runtime\stage3_runtime.py t67 --mode monitor --runs 5` | 5/5 measured, PASS |
| Incoming loopback script (3 chirp runs) | 3/3 detected |
| D-RT-2 stop-race script (5 cycles) | all invariants OK |
| D-RT-3 ledger measurement (20 000 requests, bounded/unbounded) | bounded |

Raw JSON: `B:\Auraloom-Stage3-Step3-2026-12-09\raw\` (`cadence.json`,
`offsets.json`, `t67_monitor.json`, `incoming_loopback.json`, `stop_race.json`,
`ledger_growth_bounded.json`, `ledger_growth_unbounded.json`).

## 8. Runtime devices, modes and rates

| Sink | Device | Host API / mode | Rate | Block |
|---|---|---|---|---|
| `cable_out` | CABLE Input, index 27 | WASAPI shared | 48000 | 1024 |
| `monitor_out` | Razer Nari Ultimate - Game, index 28 | WASAPI shared | 48000 | 1024 |
| `playback_out` | CABLE Input, index 27 | WASAPI shared | 48000 | 2400 |
| `incoming_out` | Razer Nari Ultimate - Game, index 28 | WASAPI shared | **48000 negotiated from 24000 source** | 2400 |
| Loopback capture | Nari Game endpoint loopback, index 39 | WASAPI loopback (pyaudiowpatch) | 48000 | 256 |

The Nari endpoint accepts 48000 in shared mode and rejects 24000/44100
(`-9997 Invalid sample rate`); VB-CABLE WASAPI is 48 kHz. No Windows device
setting was changed.

## 9. Loopback evidence for incoming playback

The production `LiveEngine` incoming fallback was opened on device 28 with no
monitor bridge. A 0.5 s 400→2000 Hz chirp was pushed as 24 kHz PCM in 0.1 s
chunks, and the same endpoint was captured by WASAPI loopback. The correlation
threshold (0.80) was fixed before the runs.

| Run | Opened rate | Expected samples | Correlation (whole) | Correlation (first 50 ms) | Detected | played_ms | Underruns |
|---|---|---|---|---|---|---|---|
| 0 | 48000 | 24000 | **0.950956** | 0.993244 | yes | 500.0 | 0 |
| 1 | 48000 | 24000 | **0.949973** | 0.994275 | yes | 500.0 | 0 |
| 2 | 48000 | 24000 | **0.949312** | 0.995454 | yes | 500.0 | 0 |

All three runs completed with `terminal_state = completed`. The endpoint
loopback applies a format conversion, so the whole-signal correlation is
~0.95 (the cable loopback in step 2 was 1.0); the fragment correlation is
~0.99. This is loopback evidence that the incoming fallback now produces the
expected signal at the right rate and duration, not a mock-only claim. It is
not an acoustic/audible measurement.

Cadence on the same production path: 61 callbacks, requested block 2400,
P50 50.48 ms, P99 51.35 ms, 0 missed, 0 underruns, no status flags.

## 10. Concurrency and stop lifecycle results

Unit level (11 tests): stop with empty and non-empty queues, stop concurrent
with push, stop during an active callback (the fake backend waits for the
callback exactly like PortAudio), several sinks, repeated stop, start-stop-start,
30 cycles, close exception, cancel concurrent with stop, and the playback-trim
ledger accounting. Every test asserts
`pushed = consumed + buffered + dropped + discarded`, `unattributed_samples == 0`,
`metadata_mismatches == 0`, monotonic consumed offsets and
`played_ms = consumed × 1000 / rate`.

Real device, 5 cycles with two producer threads and 4 CPU-spinner threads,
`stop()` called while the producers were still pushing:

| Cycle | stop, ms | cable consumed | cable discarded | cable unattributed | monitor consumed | monitor discarded | monitor unattributed |
|---|---|---|---|---|---|---|---|
| 0 | 565.0 | 18432 | 58368 | 0 | 39936 | 104064 | 0 |
| 1 | 562.7 | 22528 | 49472 | 0 | 44032 | 95168 | 0 |
| 2 | 448.2 | 20480 | 41920 | 0 | 46080 | 88320 | 0 |
| 3 | 469.0 | 21504 | 50496 | 0 | 40960 | 117440 | 0 |
| 4 | 537.0 | 21504 | 50496 | 0 | 46080 | 93120 | 0 |

All cycles: balance OK, pending 0, metadata mismatches 0, `unattributed_samples
= 0` on both sinks, streams closed. No deadlock: `stop()` returned in
448–565 ms while PortAudio drained the active callbacks. Forced-close reopen:
`ensure_alive()` returned "выход переоткрыт после сбоя", callbacks 4 → 18.

## 11. Ledger and RSS dynamics: production vs harness

20 000 mixed requests (completed, fully dropped, partial drop, cancel) plus one
long active request; a harness list kept a snapshot per request, as a
diagnostics consumer would.

| Property | Bounded (this fix) | Unbounded (retention disabled) |
|---|---|---|
| Records after workload | **257** (1 active + 256 terminal) | **20001** (1 active + 20000 terminal) |
| Removed/compacted | 19744 | 0 |
| Ledger Python heap after harness deletion | **0.14 MB** | **9.657 MB** |
| Harness snapshot heap (separate) | 21.851 MB | 18.849 MB |
| Process RSS before | 29.8 MB | 28.6 MB |
| RSS after workload (harness alive) | 81.5 MB | 93.5 MB |
| RSS after harness deletion | **32.8 MB** | **78.6 MB** |

Aggregate totals survive compaction in both modes: pushed 8 300 000 =
consumed 3 900 000 + dropped 3 000 000 + discarded 400 000 + buffered 1 000 000.

The unbounded run **proves the ledger holds objects** (20001 records, 9.66 MB
live after the harness list is gone). The bounded run keeps only 257 records.
RSS is process-wide and allocator-dependent, so it is not used alone to claim a
leak: in the bounded run the harness snapshot list is the large transient
(21.9 MB) and RSS falls back near the baseline; in the unbounded run the ledger
itself retains ~9.7 MB and RSS stays ~50 MB above baseline. This splits the
step 2 observation (1505 records, 62.4→133.6 MB) into production ledger versus
harness memory; the 30-minute soak itself was not repeated here.

## 12. Remaining limits

- No repeated 30-minute soak; retention is proven by 20 000-request measurement
  and 20 soak cycles in unit tests, not by another 30-minute run.
- T7/audible start is still not measured; the loopback is not an acoustic
  measurement and no human listening was done.
- One machine, one WASAPI shared-mode stack. Exclusive mode, other drivers and
  USB re-plugging were not covered.
- The workload is synthetic (chirps and low tones); no live TTS/game session.
- RSS is noisy; only the ledger heap and record counts are deterministic.
- Seq reuse now reopens the lifecycle, but the previous terminal snapshot for
  the same request id is overwritten rather than kept as separate history.
- The monitor queue is still cancelled when the monitor reopens at a new rate;
  it is now accounted as discarded instead of silently cleared.
- The incoming PCM queue has no length cap (unchanged from before; not one of
  the three defects).

## 13. Per-defect status

| Defect | Status | Evidence |
|---|---|---|
| D-RT-1 | **FIXED** | 10 fake-backend tests; production stream opened at 48 kHz on the Nari endpoint; 3/3 loopback runs detected (whole 0.949–0.951, fragment 0.993–0.995); 61 callbacks, 0 underruns |
| D-RT-2 | **FIXED** | 11 deterministic tests; 5 real-device stop cycles under load with `unattributed_samples = 0`, balance OK, pending 0, reopen verified |
| D-RT-3 | **FIXED** | 15 tests; 20 000-request measurement: 257 vs 20001 records, 0.14 vs 9.66 MB ledger heap, totals preserved |

Not claimed: a full 30-minute soak rerun, audible confirmation, or a game session.

## 14. Deliberately not fixed

Not implemented or changed: Streaming Scheduler, adaptive buffer, single
playback owner, PCM scheduling/segmentation, TTS/ASR/MT algorithms, Zonos prefix
streaming integration, IPC protocol, QML/GUI, settings, model or voice assets.
No mass refactor was done and `request_id` was not redesigned.

Known limitations left as separate items: stale terminal history is replaced on
seq reuse rather than archived; `played_ms` for samples queued before a monitor
rate change still uses the new rate (step 1 limitation); monitor reopen discards
queued audio instead of rescaling it; T7/audible start remains `UNVERIFIED`.
