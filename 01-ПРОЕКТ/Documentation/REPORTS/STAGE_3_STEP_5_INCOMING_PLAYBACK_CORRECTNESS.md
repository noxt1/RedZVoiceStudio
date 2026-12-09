# STAGE_3_STEP_5_INCOMING_PLAYBACK_CORRECTNESS

Stage 3, step 5: incoming playback correctness and deadlock remediation after
the step 4 post-fix verification. Two defects were reproduced and fixed -
the lock-order inversion in `_open_incoming_stream` (P0-1) and D-RT-4 in
`SinkLedger.rescale` (P0-2) - plus the underrun taxonomy. Real hardware was
used for every runtime claim.

| Field | Value |
|---|---|
| Document | `REPORTS/STAGE_3_STEP_5_INCOMING_PLAYBACK_CORRECTNESS.md` |
| Version | 1.0 |
| Date | 2026-12-09 |
| Repository | `C:\Users\cyril\Downloads\123\redz_mx_soundboard` |
| Workspace | `01-ПРОЕКТ` |
| Base branch | `test/stage3-postfix-runtime-verification` |
| Base SHA | `909bf28cf9f884db3bf7f5b8cd5c24d873e4fba2` (local = `origin`, verified) |
| Step 3 code base | `5c118938770f8cdbc36e806ebe3117ff88f916da` |
| Work branch | `fix/stage3-incoming-playback-correctness` |
| Result SHA | code/harness `54724c0`; the documentation commit is the branch tip |
| Base `main` | `9fc19e4` - not touched, no merge, no PR |
| ROADMAP stage | Stage 3, step 5; Stage 3 remains `IN PROGRESS` |
| Raw runtime data | `B:\Auraloom-Stage3-Step5-2026-12-09\raw\` and `\logs\` (outside the repository) |
| Privacy | synthetic tones/chirps only; no speech, translation text, voice profiles or personal data |

Status vocabulary: **PASS / FAIL / PARTIAL / UNVERIFIED / NOT APPLICABLE**.
A unit test or a mock never raises a hardware claim to PASS.

---

## 1. Initial branch, base SHA and Git

| Item | Value |
|---|---|
| Given Step 4 branch/HEAD | `test/stage3-postfix-runtime-verification` / `909bf28` |
| Local HEAD on checkout | `909bf28` - equal to the given last known SHA |
| `git ls-remote origin` for that branch | `909bf28cf9f884db3bf7f5b8cd5c24d873e4fba2` - equal |
| Base moved? | **No** |
| New branch | `fix/stage3-incoming-playback-correctness`, created from `909bf28` |
| Working tree | clean except the user's untracked audit documents under `Documentation/AUDIT/` (not touched, not committed) |
| `main` / `origin/main` | `9fc19e4` - not modified, merged or pushed |

Foreign uncommitted changes: only the untracked audit documents that were
already in the workspace; they belong to the user and were left untouched.

**Status: PASS.**

## 2. Base comparison (Step 3 code base vs Step 4 HEAD)

`git diff 5c11893..909bf28` contains 6 files: `ARCHITECTURE.md`,
`CHANGELOG.md`, `PROJECT_STATUS.md`, `TEST_RESULTS.md`, the step 4 report and
`tests/runtime/stage3_step4.py`. The production diff
(`01-ПРОЕКТ/app`, `01-ПРОЕКТ/tools`) is **empty** (0 lines): Step 4 was
test/doc-only, so the defects analysed here are exactly the Step 3 code.

## 3. P0-1 - lock-order inversion in `_open_incoming_stream`

### 3.1 The factual lock graph (before the fix)

`_incoming_lock` (`threading.Lock`, `app/qtapp/live_engine.py:245`) protects
`_incoming_q`, `_incoming_stream`, `_incoming_playing`, `_incoming_sr`,
`_incoming_dev`, `_incoming_opening`, `_incoming_carry`, `_incoming_retry_at`.

| Holder | What it does under the lock | What it can wait for |
|---|---|---|
| PortAudio callback thread (`_incoming_callback`) | takes `_incoming_lock`, pops PCM, calls `ledger.note_take` (takes `SinkLedger._lock`) | `_incoming_lock`, then the ledger lock |
| GUI/worker thread in `_open_incoming_stream` (old code) | holds `_incoming_lock` and calls `stream.stop()` when the queue was cleared meanwhile | PortAudio `stop()` waits for the callback to return |
| GUI thread `_emit_incoming_audio` | takes `_incoming_lock`, resamples, appends, `note_push` (ledger lock) | `_incoming_lock` |
| GUI thread `_ensure_incoming_playback` | takes `_incoming_lock` for state, **stops the stale stream outside it** | - |
| GUI thread `_clear_incoming` | takes `_incoming_lock` for queue/cancel, stops the stream outside it (reference read was unsynchronized) | - |
| Drain thread `_drain_incoming` | takes `_incoming_lock` for the idle decision, stops the stream outside it | - |

Lock order used by every path except the old orphan branch:
`_incoming_lock -> PlaybackMetrics._lock -> SinkLedger._lock`. No path takes
`SinkLedger._lock` (or the metrics lock) and then waits for `_incoming_lock`,
so the only cycle was:

```
_open_incoming_stream: holds _incoming_lock -> stream.stop() -> waits for callback
_incoming_callback:    callback -> waits for _incoming_lock
```

### 3.2 Reproduction (old code, stacks captured)

New test `tests/test_incoming_stream_locking.py` with a fake PortAudio stream
whose `stop()` joins the callback thread (bounded join, so a broken build
fails instead of hanging the suite). On the unmodified code:

`B:\Auraloom-Stage3-Step5-2026-12-09\logs\locking_old_code.txt`

```
--- thread fake-callback-24000 (.../tests/test_incoming_stream_locking.py:76 _run)
    self.callback(out, self.frames, None, None)
--- thread .../app/qtapp/live_engine.py:3114 in _incoming_callback
    with self._incoming_lock:
--- MainThread .../tests/test_incoming_stream_locking.py:180 test_queue_cleared...
    self.engine._emit_incoming_audio(...)
--- live_engine.py:2947 _emit_incoming_audio -> self._ensure_incoming_playback()
--- live_engine.py:3093 _ensure_incoming_playback -> self._open_incoming_stream(out)
--- live_engine.py:3021 _open_incoming_stream -> stream.stop()
```

Three scenarios failed on the old code (empty queue at open, queue cleared
during open through the production path, stop concurrent with push/cancel);
all three show `stop_joined == False`, i.e. `stop()` waited for a callback
that needed the lock. This **proves the inversion**; it is not an assumption.
The 3-of-4 hangs observed in step 4 are the same race seen without stacks.

### 3.3 Fix (ownership and race analysis)

File `app/qtapp/live_engine.py`:

1. `_open_incoming_stream` no longer starts the stream before the state is
   consistent. The stream is **created, not started**; under `_incoming_lock`
   the queue is rescaled, `_incoming_sr`/`_incoming_dev`/`_incoming_stream`
   are published and the ledger is rescaled; only then is the stream started
   outside the lock. The callback therefore never runs on a source-rate queue,
   never reads a stale rate, and never races the rescale.
2. If the queue was cleared while opening, the stream is closed **without
   being started** - there is no stop(), so no callback wait under the lock at
   all. This branch owns the stream: it is local, never published.
3. If `start()` fails, the published reference is rolled back under the lock
   (only if it is still that stream) and the stream is closed outside the
   lock; `_incoming_sr` keeps the queue's domain so the next candidate
   rescales from it, never from the old rate.
4. `_clear_incoming` now takes the stream reference and clears
   `_incoming_stream`/`_incoming_playing` **under the lock**, then stops and
   closes outside it. A newly published stream can never be stopped through a
   stale reference.
5. `_incoming_callback` reads `_incoming_sr` and gets its ledger **under the
   lock**, so a callback can never account rescaled samples at the old rate
   (this race produced a double `played_ms` before).

No `stream.stop()` is called while `_incoming_lock` is held anywhere in the
incoming path (`_ensure_incoming_playback`, `_drain_incoming`,
`_clear_incoming`, `_open_incoming_stream`).

### 3.4 Regression tests (12 scenarios, repetitions)

`tests/test_incoming_stream_locking.py` (13 tests): empty-queue open ×100,
queue-cleared-during-open via the production path ×100, normal stop ×20,
reopen with full queue ×20, reopen while a callback holds the lock ×20,
repeated reopen ×100, stop concurrent with push/cancel (200 pushes, 100
clears), new-device open error ×20, endpoint-loss recovery ×20, restart after
error ×20, fast start-stop-reopen ×100, 6-thread contention (6 × 60 emits with
device toggles), and a callback waiting when stop is requested. Every scenario
asserts that `stop()` never waited for a callback: 0 hung threads, 0 unhandled
exceptions, 0 timeouts.

Real-device stress (`tests/runtime/stage3_step5.py lockstress`): **100 empty
queue opens + 100 opens with a concurrent clear during open on the Nari WASAPI
endpoint, watchdog 20 s per iteration: PASS, 0 timeouts**
(`raw\lockstress.json`).

**Status: PASS - inversion PROVEN on old code and FIXED.**

## 4. P0-2 - D-RT-4: `SinkLedger.rescale()`

### 4.1 Cause

The incoming fallback pushes PCM at the source rate (24 kHz) until the output
stream is open. When it opens at 48 kHz, `_open_incoming_stream` resamples the
queued chunks and calls `SinkLedger.rescale(new_lengths)`. `rescale` restated
`_pending` lengths and each record's `buffered`, but not
`total_samples_pushed` nor the sink `totals["pushed"]`. Consequence for the
first request of a process (`raw\incres.json` from step 4; re-verified here):

| Counter | Value |
|---|---|
| source samples / expected output | 6000 @ 24 kHz / 12000 @ 48 kHz |
| `total_samples_pushed` after open | **6000** (not restated) |
| `buffered_samples` | 12000 (restated) |
| `total_samples_consumed` at the end | 12000 |
| balance gap `pushed - consumed - buffered - dropped - discarded` | **-6000** |
| sink totals | pushed 6000 vs consumed 12000 |

### 4.2 Counter semantics (the contract now implemented and documented)

* `sample_rate` - rate of the sink's current output stream (or the last take
  for a record).
* `pushed` - samples accepted for the request, expressed in the sink's
  **current output-rate domain**. A rescale restates it by the same delta as
  the pending lengths, so it can also decrease on a downward rescale; it is
  not a monotonic source-domain count. Never double counted: each rescale
  computes the delta from the lengths currently in `_pending`.
* `consumed` - samples the device callback really took; **never restated**.
* `played_ms` - sum over takes of `take / rate_at_take`. Resampling preserves
  duration, so the played duration stays correct across a rescale
  (`x/24k + (2N-x)/48k = N/24k` for a 24->48 rescale).
* `buffered` - `pushed - consumed - dropped - discarded`; equals the pending
  metadata of the request.
* `dropped` - evicted by queue overflow; `discarded` - cancelled/failed or
  metadata that disappeared during a rescale.
* Invariants: per request `pushed = consumed + buffered + dropped + discarded`;
  per sink `totals.pushed = totals.consumed + dropped + discarded + pending`.

### 4.3 Fix (file `app/playback_metrics.py`)

`rescale` now, per request id, computes `delta = new_sum - old_sum` from the
current pending entries and applies it to `rec.pushed`, `rec.buffered` and
`totals["pushed"]` together. Repeated rescales are deltas on the current state,
so they never double count. If the length list no longer covers an entry, the
mismatch is counted in `metadata_mismatches` and those samples are recorded as
**discarded** instead of silently vanishing from the balance. A record with no
takes yet adopts the new ledger rate for `buffered_ms`.

### 4.4 Reproduction and verification on the real production path

Scenario G (`_emit_incoming_audio` -> `_ensure_incoming_playback` -> resample
-> PCM queue -> metadata queue -> `SinkLedger` -> real Nari WASAPI callback):

| Run | Base `909bf28` | After the fix |
|---|---|---|
| G fresh-engine runs | 1 run: pushed 6000, consumed 12000, gap -6000, totals unbalanced (`raw\incres.json`) | **20/20 PASS**, gap 0, totals balanced, 0 unattributed, 0 metadata mismatches, `played_ms` consistent (`raw\incres5.json`) |
| Step 4 incres A-G | A-F PASS, **G FAIL** | **A-G PASS** (10 repeats each, `raw\incres.json`) |
| Rescale variants (partial queue, cancel, discard, complete right after rescale) | not covered | 4/4 PASS |
| Phase continuity across the open | not covered | PASS (boundary correlation vs the ideal continuous signal) |
| Minimal / empty chunk | not covered | PASS (1 sample -> 2; empty creates no record) |
| Several requests before/after the open | not covered | PASS (each request exactly 2x its source, no cross attribution) |

During the first G run on hardware, 4/20 runs also exposed that the callback
could consume source-rate samples before the rescale was published (pushed
final 9600/7200 instead of 12000, `played_ms` 250 ms for 200 ms of real output).
That is the start-before-publish window fixed in section 3.3; after the fix
G is 20/20 with exact counts.

**Status: PASS.**

## 5. Underrun semantics

The ledger now separates, per sink and per request:

| Case | Meaning | Counter |
|---|---|---|
| real underrun (partial) | the callback took some samples but the queue/active request could not fill the block | `underruns` (+`partial_underruns`), `starved_frames` |
| real underrun (empty, active unfinished) | an active request ran dry before it was finished; kept as an underrun per the pinned Step 1 contract (`test_playback_metrics`) | `underruns`, `starved_frames` |
| idle callback | nothing active and nothing pending | `idle_callbacks` |
| terminal tail | the finished request's last samples were taken; the device then asks for more frames | `tail_callbacks`, `tail_frames` (not `underruns`, not `starved_frames`) |
| several requests in one callback | samples are attributed per range; an underrun goes to the queue head or, if drained, to the most recent active request only | per-request `underruns` |
| last callback after drain | a drained, not finished request is an underrun; after `finish()` the next callback is idle | - |

A real underrun is never hidden: the empty-queue-unfinished case still counts
as one. A normal tail is not called an underrun when the request is already
finished. Nine new tests in `tests/test_underrun_semantics.py` cover every row.
The step 4 T6/T7 tail artifact remains an underrun when `finish()` arrives
after playback (the harness measures it that way); it is a measurement-order
artifact, documented, not zeroed by changing playback.

**Status: PASS** (semantics extended, old contract preserved).

## 6. Real hardware results

Environment: Windows 11 `10.0.26300`, Ryzen 7 7800X3D, RTX 5080, 31.3 GB RAM,
Python 3.14.7, sounddevice 0.5.6 / PortAudio V19.7.0-devel, WASAPI shared mode.
Sinks: `CABLE Input` out=27, `Razer Nari Ultimate - Game` out=28; sources:
`CABLE Output` in=34, Nari loopback, `fifine Microphone` in=36. No Windows or
device setting was changed.

### 6.1 T6/T7 (10 runs per sink; T6 = first callback that took samples, T7 = loopback detection with whole-signal correlation >= 0.80)

| Sink | Runs | Correlation | T7-T6 P50 (ms) | Step 4 P50 (ms) | Underruns | Missing samples |
|---|---|---|---|---|---|---|
| cable_out | **10/10 PASS** | 1.000000 | **111.90** | 108.00 | 10 (tail artifact) | 0 |
| monitor_out | **10/10 PASS** | 0.942-0.952 | **27.77** | 24.08 | 10 (tail artifact) | 0 |
| incoming_out | **10/10 PASS** | 0.942-0.952 | **52.29** | 55.67 | **0** | **0** |

The differences are run-to-run variance of the loopback measurement (step 2
had cable 96.2 / monitor 28.1 ms for the same protocol); no significant
degradation. Incoming improved: 9/10 -> 10/10 and 41 -> 0 underruns because
D-RT-4 no longer makes the harness wait for a wrong pushed count.
Acoustic start: **UNVERIFIED** - T7 is loopback-detected, never heard; no
synchronized independent microphone was used.

### 6.2 Incoming resampling A-G on hardware

See 4.4. A-F unchanged PASS, G now PASS, plus the extra variants.

## 7. 30-minute incoming-focused soak

`tests/runtime/stage3_step5.py soak5`, one real `LiveEngine` incoming
fallback stream on the Nari WASAPI endpoint, workload driven from the main
thread like the production GUI, CPU/GPU load at the same time.

| Property | Value |
|---|---|
| Duration | 1801.1 s (29 per-minute snapshots + final tail) |
| Synthetic requests | 476 (short/long/sequential/interleaved; 24 kHz source), 33 controlled cancel, 20 controlled discard, 17 stream reopen, 7 stop/start |
| Device callbacks | 32 132 (48 kHz, block 2400); tap: **0 late, 0 missed, no status flags** |
| Frames needed / filled | 77 116 800 / 72 589 664 (the difference is idle/tail output and one underrun, not starvation of an active request) |
| Underruns / starved frames | **1 / 2400** (one empty callback while an unfinished request was active; never repeated) |
| Terminal tails | **413** (`tail_callbacks`, separated from underruns) |
| Partial underruns | 0 |
| Sink totals | pushed 81 525 066 = consumed 72 589 664 + dropped 0 + discarded 8 935 402 + pending 0 |
| Requests completed / cancelled / failed | 530 / 76 / 0 |
| Records created / removed / max | 606 / 503 / 113 (active max 2; cap 256 terminal) |
| Pending samples max / final | 340 656 (~7 s) / **0** |
| Unattributed / metadata mismatches | **0 / 0** |
| Stream present/active minutes | 27/29 (absent only inside deliberate reopen and stop/start windows; reopened each time) |
| Output rate | 48000 in every present minute |
| RSS | 66.6 -> 72.7 MB (65.9-74.9 across the run, no growth trend) |
| Load | CPU 42.1-54.8 %, GPU 36-41 % (spinners + RTX matmul; not a game) |
| Invariant violations | **0** (totals balance, record balance, played_ms provenance, monotonic consumed/played, terminal records without buffer, queue == pending metadata, bounded retention, unattributed, mismatches, missed callbacks) |

**Status: PASS.**

Two soak attempts were rejected before this one, honestly:
- an abort at minute 12 because interleaved requests pushed two sources but
  slept for one (harness backlog growth, not a production defect); its log is
  kept as `logs\soak5_aborted_harness_backlog.log`;
- a 30-minute run whose workload ran on a worker thread: after the first
  stream stop, WASAPI refused to start a new stream on that thread
  (`PortAudioError -9999`, `WdmSyncIoctl` host error) while the same open from
  the main thread works. The production GUI calls these paths from the main
  thread, so the accepted soak does the same. The rejected run's raw files
  were superseded by the accepted run and are not used as evidence.

## 8. Full regression

Baseline first, on the untouched Step 4 HEAD (`909bf28`), before any change:

| Command | Result |
|---|---|
| `python -m compileall -q app tools tests` | exit 0 |
| `python -m unittest discover -s tests -q` | **Ran 1042 tests - OK (skipped=1)**, 59.3 s |

After the fixes and the new tests:

| Command | Result |
|---|---|
| `python -m compileall -q app tools tests` | exit 0 |
| `python -m unittest discover -s tests -q` | **Ran 1078 tests - OK (skipped=1)**, 74.4 s (measured while the 30-minute soak was loading the machine) |

+36 tests: 13 `test_incoming_stream_locking`, 14
`test_incoming_ledger_rescale`, 9 `test_underrun_semantics`. No test was
removed or weakened: 1042 + 36 = 1078. No new flaky test was observed (the
locking suite passed 20/20 consecutive runs,
`logs\locking_repeat20.txt`).

## 9. Step 4 comparison

| Item | Step 4 (`909bf28`) | Step 5 |
|---|---|---|
| Lock-order risk | `UNVERIFIED` mechanism, observed hangs | **PROVEN and FIXED**; 0 timeouts in unit and real-device stress |
| D-RT-4 | FAIL, gap -6000 | **FIXED**; G 20/20, gap 0 |
| T6/T7 incoming | PARTIAL 9/10, 41 underruns | **PASS 10/10**, 0 underruns |
| T6/T7 cable/monitor | PASS / PASS | PASS / PASS |
| Incoming A-G | A-F PASS, G FAIL | **A-G PASS** |
| Underrun taxonomy | tail counted as underrun | tail separated, real underrun kept |
| Full suite | 1042 OK, 1 skip | see section 8 |
| Production diff vs base | empty | 2 files (deadlock, D-RT-4, underrun) |

## 10. Every status

| Item | Status |
|---|---|
| Base SHA verified (local = origin) | PASS |
| Foreign uncommitted changes | none (user's untracked audit docs left untouched) |
| Lock graph established from the real code | PASS |
| Lock inversion reproduced on old code (stacks) | **PROVEN** |
| Lock inversion fixed - unit (13 tests, up to 100 repeats) | PASS |
| Lock inversion fixed - real device (100 + 100 opens) | PASS |
| Locking suite repeated 20x | PASS (20/20) |
| D-RT-4 reproduced on base | **FAIL (gap -6000)** |
| D-RT-4 fixed - fresh-engine G on hardware | **PASS (20/20)** |
| D-RT-4 variants (partial/cancel/discard/complete after rescale) | PASS |
| Incoming resampling A-F (step 4 harness) | PASS (no regression) |
| Incoming resampling G | PASS (was FAIL) |
| Phase continuity across the open | PASS |
| Minimal / empty chunk | PASS |
| Several requests before/after the open | PASS |
| Underrun taxonomy | PASS (old contract preserved) |
| T6/T7 cable_out | PASS (10/10) |
| T6/T7 monitor_out | PASS (10/10) |
| T6/T7 incoming_out | **PASS (10/10)** |
| Acoustic start | UNVERIFIED |
| 30-minute incoming soak | PASS (0 violations, 1 real underrun, 413 tails, pending 0, RSS flat) |
| Full regression | PASS (1078 OK, 1 skip) |
| Privacy (synthetic only) | PASS |
| Step 4 raw t67x.json preserved | NO - overwritten by a rerun that used the step 4 default outdir; the committed step 4 report remains the reference |

## 11. Known limits and remaining UNVERIFIED

- Acoustic/audible start remains **UNVERIFIED** (no synchronized microphone).
- T7 is loopback-detected: device and capture buffering are included, the
  acoustic path is not.
- One machine, WASAPI shared mode; no USB re-plug, no exclusive-mode product
  path; the CPU/GPU load is synthetic (spinners + RTX matmul, not a game).
- `played_ms` for a request that spans a rate change is the true duration but
  cannot be derived from `consumed x 1000 / sample_rate` (mixed-rate history,
  same limitation as the step 4 monitor forced-rate scenario).
- Monitor reopen still discards queued PCM instead of rescaling (unchanged).
- The incoming PCM queue still has no length cap (unchanged).
- RSS is process-wide and noisy; record counts and ledger totals are the
  deterministic evidence.
- The step 4 raw `t67x.json` on B: was overwritten by a step 5 rerun that used
  the step 4 harness default outdir (then moved to the step 5 folder). The
  committed step 4 report remains the reference; step 5 always passes
  `--outdir`.

## 12. Privacy verification

Only synthetic tones and chirps were generated. No user speech, real
conversation, recognised or translated text, embeddings, voice profile or
personal audio was read or written. Diagnostics contain only ids, timestamps,
sample counts/rates, lifecycle states, callback metrics, lock events, thread
stacks on timeout, reason codes, device errors and aggregates. Raw logs are on
`B:`; Git only gets the harness, tests and compact reports.

## 13. Changed files

Production: `app/qtapp/live_engine.py`, `app/playback_metrics.py`.
Tests: `tests/test_incoming_stream_locking.py`,
`tests/test_incoming_ledger_rescale.py`, `tests/test_underrun_semantics.py`,
`tests/runtime/stage3_step5.py`.
Docs: this report, `PROJECT_STATUS.md`, `TEST_RESULTS.md`, `ARCHITECTURE.md`,
`DECISIONS.md`, `CHANGELOG.md`.

## 14. Final verdict

The two open defects of step 4 are resolved with evidence, not assumptions:
the lock-order inversion was **proven** with thread stacks on the old code
and is gone in unit stress, 20/20 repeated suite runs and 200 real-device
open cycles; D-RT-4 was reproduced (gap -6000) and fixed, with 20/20
fresh-engine hardware runs at gap 0 and the step 4 A-G set now fully PASS.
T6/T7 is PASS on all three sinks (incoming 10/10 with 0 underruns and 0
missing samples), the 30-minute incoming soak passed every invariant with a
bounded ledger and flat RSS, and the full suite is 1078 OK / 1 skip.
Acoustic start remains UNVERIFIED (loopback T7 only).
Stage 3 remains **IN PROGRESS** (scheduler, adaptive buffer and a single
playback owner are still not implemented).

| Field | Value |
|---|---|
| Result SHA | code/harness `54724c0`; the documentation commit is the branch tip |
| Branch | `fix/stage3-incoming-playback-correctness` |
