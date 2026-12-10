# STAGE_3_M1_1_STREAMING_READINESS

Stage 3, M1.1: streaming-readiness remediation of the M1 playback/ACK path before
any Zonos prefix-streaming prototype. Fixes R-06 (`_incoming_q` unbounded), M3
(IPC blocked by inline synthesis), F-2 (cursor registry versus `SinkLedger`),
F-1 (ACK timestamps), and the `MicBridge.start()` rollback defect.

| Field | Value |
|---|---|
| Document | `REPORTS/STAGE_3_M1_1_STREAMING_READINESS.md` |
| Version | 1.0 |
| Date | 2026-12-10 |
| Repository | `C:\Users\cyril\Downloads\123\redz_mx_soundboard` |
| Branch | `fix/stage3-m1-streaming-readiness-2026-12-10` (created from `715c92c`) |
| Base checkpoint | `715c92c` on `feat/stage3-m1-playback-ack-2026-12-09` (M1 implementation `44b472e`) |
| Initial SHA | `715c92c13f828cc5698cb00fb60a5a458fbad985` |
| Final SHA | final code SHA `b29b3f4`; documentation commit on top (branch HEAD at delivery, see `git log -1`) |
| `main` | `9fc19e4` - not touched; no push, no merge |
| Unit baseline | `python -m unittest discover -s tests -q` → **Ran 1135 tests - OK (skipped=1)** |
| Unit after | **Ran 1186 tests - OK (skipped=1)** |

Status vocabulary: **PASS / FAIL / PARTIAL / UNVERIFIED / NOT APPLICABLE**.
Evidence labels: `MEASURED`, `DERIVED`, `ESTIMATED`, `UNVERIFIED`.
A loopback detection is never called an audible start.

---

## 1. Base state and scope

Verified before any change (`git rev-parse`, `git status`):

- branch `feat/stage3-m1-playback-ack-2026-12-09`, HEAD `715c92c`;
- working tree clean except three untracked audit documents under
  `Documentation/AUDIT/` (user work, left untouched);
- `main` `9fc19e4` not checked out and not modified.

The task allowed: fixing the listed defects, touching related production files in
this feature branch, adding tests, changing internal IPC/queue architecture, and
updating internal docs/decisions. Explicitly out of scope and not done: `main`
changes, push/merge, Zonos integration, installer/user model/profile/settings
changes, user-data deletion or moving, storage cleanup, commercial licence
changes, XTTS work.

---

## 2. Method

1. Read the governing documents (`Documentation/README.md`, `AGENTS.md`,
   `REPORTS/STAGE_3_M1_HARDWARE_VALIDATION.md`,
   `REPORTS/STAGE_3_M1_PLAYBACK_ACK_RUNTIME_VERIFICATION.md`, D-26…D-30).
2. Map each defect in the code before changing it: producer, consumer, threads,
   locks, data domain.
3. Change the smallest architecture that removes the defect; keep the public
   JSONL protocol additive.
4. Add deterministic tests (fake devices/streams/engines), then stress and soak,
   then hardware regression.
5. Record limits and policies in DECISIONS (D-31…D-35) and update the canonical
   documents.

Test commands (from `01-ПРОЕКТ`):

```
python -m compileall -q app tools tests
python -m unittest discover -s tests -q
python tests/runtime/stage3_m11_stress.py ipc
python tests/runtime/stage3_m11_stress.py lifecycles --ops 1024
python tests/runtime/stage3_m11_stress.py cursor --ops 4096
python tests/runtime/stage3_m11_stress.py soak --minutes 30 --speed 500
python tests/runtime/stage3_m11_stress.py soak --minutes 30 --speed 1
```

---

## 3. R-06 - `_incoming_q`

### 3.1 Map before the fix

| Question | Answer (code, `715c92c`) |
|---|---|
| Data | **Synthesized TTS PCM** (incoming translation for headphones), float32 mono, already resampled to the stream rate `_incoming_sr` (source 24 kHz) |
| Producer | GUI thread: `_on_event("incoming_chunk")` → `_emit_incoming_audio` (`live_engine.py:2981`) |
| Consumer | PortAudio callback `_incoming_callback` (`live_engine.py:3211`) |
| Container | plain `list[np.ndarray]`; `append` under `_incoming_lock`, `pop(0)` in the callback (O(n)), `clear` on stop |
| Can the producer block? | **No** - it never waited; it only grew the list |
| Stop/cancel | `_clear_incoming` clears the list; `_incoming_floor` rejects stale seq |
| Speech segmentation | Not dependent on keeping everything: each chunk is whole audio; the stream can be cleared at any phrase boundary (`incoming_done` / floor). |

The same pattern existed in the fallback playback queue `_play_queue`
(`live_engine.py:186`): TTS PCM, producer = GUI thread, consumer =
`_play_callback`.

### 3.2 Limits (documented, justified; D-32)

`app/audio_queue.py::BoundedPcmQueue`, used for `_incoming_q` and `_play_queue`:

| Limit | Value | Justification |
|---|---|---|
| Duration (primary) | **60 s** at the stream rate | `MAX_SEG` = 9–10 s; at most 3 incoming phrases in flight + 1 playing ≈ 40 s; 1.5× margin. 60 s is the maximum tolerable listening backlog. |
| Frames/samples | derived: 48 kHz → **2 880 000**, 24 kHz → **1 440 000** | duration × rate; recomputed on rate change |
| Bytes | derived, float32: 48 kHz → **11.52 MB**, 24 kHz → **5.76 MB** | 4 bytes/frame |
| Item count | **4096** | guards against a flood of tiny chunks |
| Max age | **120 s** | a chunk older than that can no longer be useful; dropped at take and counted |
| Watermarks | **high 75 % / low 50 %** | producer enters backpressure at high, wakes at low (hysteresis, no thrash) |

### 3.3 Overflow policies (D-32)

- **CAPTURED USER AUDIO** (`CAPTURED`): the audio callback never blocks. The
  oldest chunk is evicted, and the fact plus the number of frames is returned
  and recorded in the ledger (`note_drop`) and `overflow_events`. Loss is never
  silent. (Used for the capture-side queue policy; the mic ring buffers in
  `MicBridge` remain `maxlen`-bounded.)
- **SYNTHESIZED TTS AUDIO** (`TTS`, used by `_incoming_q` and `_play_queue`):
  ready chunks are **never silently dropped**. The producer waits for space
  (condition, outside the audio callback) with a 100 ms budget; cancellation
  releases the wait. On timeout the operation **fails explicitly**: the segment
  is failed in the ledger (`incoming_queue_overflow` / `playback_queue_overflow`),
  its remaining queued chunks are removed, the floor rejects the rest of that
  phrase, and the next phrase starts from a fresh `registered` barrier.
- **CONTROL IPC**: bounded and non-waiting; overload returns `busy`/rejected.

The audio callback only calls `take_into()`: no wait, no I/O, no heavy lock, no
allocation of audio beyond the requested copy.

### 3.4 Evidence

- `tests/test_audio_queue_bounds.py` (13): duration/frames/bytes, item cap,
  TTS backpressure and recovery, high/low watermark wake-up, cancel while
  waiting, max-age, per-request attribution, rate change, rescale, clear/drop,
  control `busy`, too-large explicit, limits.
- `tests/test_incoming_queue_bounds.py` (8): producer faster than consumer,
  overflow fails the segment and recovers at the next boundary, consumer
  pause/resume, cancel releases the waiting producer, stop with a full queue,
  callback never blocks, `_play_queue` bounded and explicit.
- Hardware-style check (`r06` scenario, 90 s of 24 kHz audio pushed while the
  output cannot open): queue stayed at exactly **60 s / 600 items / 5.76 MB**;
  **300 chunks explicitly rejected**, 300 failed ledger records, 300
  backpressure timeouts, RSS growth 3.2 MB (bounded); previously it grew
  linearly and without limit.

---

## 4. M3 - IPC responsive during long synthesis

### 4.1 Architecture (D-31)

`tools/synth_scheduler.py`:

- **One persistent worker thread** (`synthesis-worker`) - never one thread per
  request.
- Bounded job queue (8). `submit` returns `None` when full → the IPC loop emits
  an explicit `busy` event; it never blocks and memory never grows.
- `Engine.engine_lock` (RLock) serializes all Engine access: the synthesis
  worker holds it for the whole job, the incoming worker around
  `_synthesize_incoming`, and the IPC loop takes it with a 50 ms timeout and
  answers `busy` instead of waiting. No two threads call Engine concurrently.
- `CancelToken` (thread-safe Event with reason and timestamp) is set by the IPC
  loop and checked between TTS chunks, while waiting for `_TtsGate` and while
  waiting for `engine_lock`. The engine is reusable after a cancel.
- One stdout serializer: the existing `emit()` under `_emit_lock`.

### 4.2 IPC response contract

| Command | Response | Waits for synthesis? |
|---|---|---|
| `ping` | `pong` (id, ts, echo_ts) | **No** |
| `ack` | none (O(1) inbox update) | **No** |
| `cancel` | `cancel_receipt` (targets, ts) immediately; token set | **No** |
| `stop` | `stop_receipt`; cancels all jobs | **No** |
| `shutdown` | `shutdown_receipt`; cancels all, then exits | **No** |
| `health` / `status` | worker/queue counters + ACK inbox counters | **No** (no Engine access) |
| `translate` / `speak` | `cmd_start` (arrival) → `cmd_accepted` (queued) → worker `cmd_done` (completion) | Only the worker |
| Engine-touching commands | executed, or explicit `busy` if synthesis holds Engine | Bounded by the 50 ms guard |

`cmd_done` for deferred synthesis is emitted by the worker with
`deferred:true` and separate `arrival_ts`, `accepted_ts`, `started_ts`,
`cancel_signal_ts`, `completed_ts`, `outcome`, and derived `queue_ms`, `run_ms`,
`cancel_to_complete_ms`. Old GUI clients ignore the additive fields/events.

### 4.3 Measured (fake Engine, 5 s synthesis; `stage3_m11_stress.py ipc`)

| Metric | Value | Threshold |
|---|---|---|
| Control requests during synthesis | **240** (120 ping + 120 status) | ≥ 100 |
| ping P50 / P95 / P99 / max | **0.257 / 0.316 / 0.401 / 0.457 ms** | P95 ≤ 100, P99 ≤ 250 |
| status P95 / P99 | **0.575 / 0.659 ms** | P95 ≤ 100 |
| cancel-receipt P95 | **1.58 ms** | ≤ 100 |
| Max concurrent Engine access | **1** | 1 (serialized) |

All control responses arrived before the synthesis `cmd_done`.

### 4.4 Evidence

`tests/test_ipc_synthesis_blocking.py` rewritten (6 tests): 100 pings + 50
status during a 5 s synthesis (thresholds above), cancel receipt and engine
reuse, no parallel Engine access with explicit `busy`, queue-full explicit
`busy`, shutdown with a full queue, and the unchanged cheap/silent ACK test.
The old test that asserted blocking is superseded: it documented D-30, which
this stage fixes.

---

## 5. F-2 - cursor registry versus `SinkLedger`

### 5.1 Lifecycle rules (D-33)

| Rule | Implementation |
|---|---|
| Limits aligned | `MAX_CURSORS = 256` = `SinkLedger.MAX_TERMINAL_RECORDS`; `MAX_SEEN = 1024` |
| Active cursor | **never evicted** |
| Completed/cancelled cursor | sealed; remains until flushed, then eligible for eviction |
| Eviction | only sealed **and** fully flushed, oldest first; remembered in `_seen` |
| Re-registration | forbidden while `_seen` holds the same `(request_id, created_ts)`; `registered` is exactly once per lifecycle |
| New lifecycle, same id | `created_ts` changed → new cursor with baseline = last observed total, `registered` barrier, counted `re_registered` |
| Stale cursor / id reuse | `created_ts` going backwards discards the stale memory and restarts from 0 |
| Registry full of active cursors | explicit `overflow` counter; the record is retried next poll, no memory growth, no churn |
| Deletion | sealed cursors are deleted from the registry after `_seen` capture |

### 5.2 Evidence

`tests/test_ack_cursor_registry.py` (10): limits aligned with the ledger;
no re-registration after eviction; active cursor never evicted; >256 terminal
records; **1024 register/finish/release operations**; finish and cancel seal;
reuse after release starts a new lifecycle; same id/created is idempotent;
`created_ts` backwards protection; concurrent active at limit and release.

100-cursor hardware run after the fix: `registered` **100** for 100
operations (M1: 16 723 registered for 1112 operations), emit-lag P50 **368 ms**
(max 1.46 s) versus M1 **467 ms** (max 9.58 s).

---

## 6. F-1 - ACK timestamps

### 6.1 Contract (D-34)

| Field | Meaning | Owner |
|---|---|---|
| `event_ts` | time of the **fact** in the ledger: consumed → `last_consumed_ts`; buffered → `last_update_ts`; registered → `created_ts` | SinkLedger (copied by AckTracker) |
| `callback_ts` | first device take of the request (`playback_started_ts`) | SinkLedger |
| `last_take_ts` | last device take (`last_consumed_ts`) | SinkLedger |
| `ack_emit_ts` | time the ACK event was created/sent | AckTracker |
| `timestamp` | legacy alias, **equal to `ack_emit_ts`** (never the event time) | AckTracker |
| `ack_receive_ts` | time the engine-side `_AckInbox` applied the line (not sent over the wire) | `_AckInbox` |

Clock bases: all `time.monotonic`. `event_ts`, `callback_ts`, `last_take_ts`
and `ack_emit_ts` come from the same process (GUI) and are directly
comparable. `ack_receive_ts` is in the engine process: subtracting it from a
GUI timestamp is allowed only when the clock base is shared - on Windows
`time.monotonic` is QPC, system-wide (M1 validated it at 0.097 ms), so
`CROSS_PROCESS_CLOCKS_COMPARABLE = True`; on other platforms derived values are
`None` and only raw timestamps are stored. `event → emit` and `emit → receive`
are kept separate; `event → receive` is reported only when comparable.

### 6.2 Backward compatibility

`ACK_FIELDS` is unchanged; the new fields are optional and validated only if
present (`validate_ack`, `_AckInbox._fields_ok`). Old readers keep using
`timestamp`; old senders keep working with the receiver.

### 6.3 Evidence

`tests/test_ack_timestamps.py` (6): emit is not event time (writer/IPC delay),
registered/buffered event times, validation of old and new shapes, inbox
receive timestamp stored separately, old ACK still accepted, incomparable
clocks never subtracted. Hardware sync: callback time, emit time and receive
time are three distinct values.

---

## 7. MicBridge lifecycle and start rollback

### 7.1 Contract (D-35)

States `NEW → STARTING → RUNNING → STOPPING → STOPPED`, failure →
`FAILED`. `running` bool kept for compatibility. `start()` is idempotent in
STARTING/RUNNING; on failure at **any** step everything created is stopped and
closed, references are nulled, the state is `FAILED` (never a false RUNNING),
the original exception is preserved (`start_error`) and re-raised, and cleanup
errors are recorded separately (`cleanup_errors`). `stop()` is idempotent and
never calls `stop()/close()` while holding `_lock` (R-04); state transitions
use a separate `_life_lock` that is never held during stream teardown.

### 7.2 Evidence

`tests/test_mic_bridge_lifecycle.py` (9): failure before backend, after input
stream, after input start, after output start, during monitor open, right after
start (monitor rolled back), first callback error contained, idempotent
start/stop, original exception versus cleanup errors. `test_bridge_start_failure`
(2) and `test_monitor_lock_order` (5, R-04) still pass. Hardware: 20 monitor
races and 20 reopens with 0 hangs (§10).

---

## 8. Cross-fix integration

| Scenario | Where | Result |
|---|---|---|
| Long synthesis + ping/status | `test_ipc_synthesis_blocking` | PASS - P95 0.32/0.57 ms |
| Synthesis then cancel while queue fills | `test_ipc_synthesis_blocking`, `test_incoming_queue_bounds` | PASS - cancel receipt 1.58 ms, token releases gate/engine waiters |
| Overflow then consumer recovery | `test_audio_queue_bounds`, `test_incoming_queue_bounds` | PASS - explicit failure, next boundary clean |
| Sample-rate change with active lifecycles | `test_incoming_playback_rates`, `test_audio_queue_bounds` | PASS - rescale keeps metadata, `played_ms` exact (hardware §10) |
| Stop during backpressure wait | `test_incoming_queue_bounds::test_cancel_releases_waiting_producer` | PASS |
| MicBridge restart after failed start | `test_mic_bridge_lifecycle` | PASS |
| 1024 sequential playback operations | `stage3_m11_stress.py lifecycles` | PASS - 0 mismatches, balance |
| Long run with repeated cursor create/release | `stage3_m11_stress.py cursor --ops 4096` | PASS - 256 cursors, ≤1024 seen |
| IPC shutdown during generation | `test_ipc_synthesis_blocking::test_shutdown_with_full_queue` | PASS |
| Concurrent ACK + queue control + IPC writer | `test_playback_ack`, `test_ipc_synthesis_blocking` | PASS |

Invariants checked: no unbounded memory; no silent chunk loss (every loss is a
counter or a failed ledger record); no duplicate lifecycle (`registered` once);
no stale ACK reuse (registered barrier + never-reused seq); no deadlock; no
audio-callback blocking; no unsafe parallel Engine access; cancel releases
waiters; a new playback lifecycle starts after stop.

---

## 9. Tests

### 9.1 Full suite

| Run | Result |
|---|---|
| Baseline `715c92c` (this session) | **1135 OK, 1 skip**, 68.4 s |
| After changes | **1186 OK, 1 skip**, 68.0 s |
| Repeated runs | 1185 OK; the base commit itself shows a pre-existing intermittent Windows access-violation crash (see §12) |

Counts: baseline 1135 → 1186 (+51 net). New: **53** tests in 6 files; two tests
of `test_ipc_synthesis_blocking.py` were replaced by six (net +4). No test was
deleted or weakened; the one rewritten assertion documented the defect that is
now fixed. New/changed files:

| File | Tests | Covers |
|---|---|---|
| `test_audio_queue_bounds.py` | 13 new | R-06 queue |
| `test_incoming_queue_bounds.py` | 8 new | R-06 integration |
| `test_ack_cursor_registry.py` | 10 new | F-2 |
| `test_ack_timestamps.py` | 6 new | F-1 |
| `test_mic_bridge_lifecycle.py` | 10 new | MicBridge rollback + R-04 in ensure_alive |
| `test_ipc_synthesis_blocking.py` | 6 (rewritten from 2) | M3 |
| `test_playback_ack.py` | 1 changed | D-27 → D-31 ACK deferral |
| `test_phrase_context.py` | 1 adapted | gate `acquire` gained `cancel` |
| `test_playback_metrics.py`, `test_playback_publication.py`, `test_playback_teardown.py`, `test_incoming_stream_locking.py` | adapted to the bounded queue API | no behaviour weakened |

New tests ran 5 consecutive times at 52/52 and 3 more at 53/53: OK each time
(no flaky).

### 9.2 Stress

| Scenario | Command | Result |
|---|---|---|
| IPC during 5 s synthesis | `stress.py ipc` | PASS - 240 controls, P95 0.32 ms, P99 0.40 ms, cancel 1.58 ms |
| 1024 playback lifecycles | `stress.py lifecycles --ops 1024` | PASS - mismatches 0, ACK events 2048, records 256, balance |
| Cursor churn 4096 | `stress.py cursor --ops 4096` | PASS - cursors 256, seen 44, overflow 0 |
| 30-min audio soak (accelerated) | `stress.py soak --minutes 30 --speed 500` | PASS - queue max 2 880 000 = cap, cursors 256, inbox 256, balance |
| 30-min wall-clock soak | `stress.py soak --minutes 30 --speed 1` | PASS - `wall_sec` 1806.97, identical counters to the accelerated run |

### 9.3 Soak summary (30 minutes of audio; wall-clock and accelerated agree)

`pushes 17 901, takes 13 659, overflows 99 (explicit), max_queue_frames
2 880 000 (= capacity), max_cursors 256, max_inbox 256, balance true,
tracker_overflow 0`. The queue reaches but never exceeds its limit; every
overflow is an explicit failed segment, not a silent drop. The wall-clock run
took 1806.97 s (30.1 min) and produced identical counters; the accelerated run
(`--speed 500`, 10.5 s) is the same simulation with only the sleep scaled.

---

## 10. Hardware regression (real Windows / VB-CABLE / Nari / fifine)

New artifact directory `B:\Auraloom-TTS-Research-2026-12-08\stage3_m11_hw_2026-12-10\`
(the M1 artifacts at `stage3_m1_hw_2026-12-09` were not overwritten).

| Scenario | M1 baseline | M1.1 | Verdict |
|---|---|---|---|
| Cold start | 10/10, init P50 60.3 ms | **10/10**, init P50 **60.99 ms** | PASS |
| Warm playbacks | 100/100, 0 underrun | **100/100**, ACK match 100/100, 0 underrun, 0 dropped, played_ms error 0.0 ms, enqueue→callback P50 11.17 ms | PASS |
| Open/callback/stop/close cycles | 20/20 monitor races, 20/20 reopens | **20/20 + 20/20**, 0 hang, cycle P50 96.0 ms | PASS |
| Sample-rate change | 100.0 / 199.991 / 50.0 ms | **100.0 / 199.991 / 50.0 ms**, epochs 1/2/3, no restatement | PASS |
| Stop semantics | 4/4 | **4/4** PASS, old ACK never credits the new op | PASS |
| R-06 growth | unbounded (30 s queued, cap none) | **bounded at 60 s / 5.76 MB**, 300 explicit rejections with failed records | PASS |
| 30-min hardware soak | 1112 ops, 0 underrun, 0 unattributed, 0 metadata mismatch, 0 backend errors | **1112 ops**, **0 underrun**, **0 unattributed**, **0 metadata mismatch**, **0 backend errors**, 0 stream/monitor drops, ACK content matches the ledger (128 requests checked, 0 mismatches), max pending 143 832 frames (3.0 s) per sink, ACK pending 6, RSS +2.6 MB, streams closed | **PASS** |

T7/loopback was not re-run in this stage (no PCM path change beyond queue bounds);
the M1 T7 result (cable 10/10, monitor 10/10) stands. Acoustic start remains
`UNVERIFIED` - no acoustic measurement was performed and no listening test claims
one.

---

## 11. Documentation and decisions

- New: this report.
- `DECISIONS.md`: **D-31** (M3 worker/control plane), **D-32** (R-06 limits and
  policies), **D-33** (F-2 cursor registry), **D-34** (F-1 timestamps),
  **D-35** (MicBridge lifecycle). D-27 is refined (ACK may be written during
  synthesis), D-30 is closed by D-31.
- `PROJECT_STATUS.md`, `ROADMAP.md`, `CHANGELOG.md` updated.
- `AI_HANDOFF.md` was not rewritten: its Stage 3 section is historical and this
  report plus PROJECT_STATUS is the current state.

---

## 12. Limits / UNVERIFIED

1. **Real Zonos engine synthesis** was not run (the model is not installed in
   this environment): cancel during real neural synthesis is `UNVERIFIED`;
   the contract is proven with a fake Engine that honours the token.
2. **Acoustic audible start**: `UNVERIFIED` (no acoustic measurement).
3. **R-05 forced fallback** on a device that rejects 48 kHz: unit only.
4. **Pre-existing suite flakiness**: at base `715c92c` (clean worktree) the
   suite intermittently terminates with Windows `0xC0000005` and occasionally
   shows `test_voice_navigation` failures. This is present without the M1.1
   changes and is not introduced by them; it is not fixed here.
5. Settings commands that need Engine during a long synthesis receive
   explicit `busy` until it finishes (documented overload policy, D-31).
6. Hardware soak: `registered` events are 1668 for 1112 operations (down
   from 16723, still above 1:1 from request-id reuse across the two sinks);
   ACK content matched the ledger on every checked request, so this is
   telemetry volume, not double counting. Real-engine cancel stays
   `UNVERIFIED` (no Zonos model installed here).

---

## 13. Acceptance

| Criterion | Result |
|---|---|
| Every data-affecting queue bounded (duration/size, not only items) | **PASS** - incoming/playback 60 s + 4096 items + 120 s age; bridge stream/monitor 30 s + 4096 items; phrase/job queues 3; ACK registries 256/1024 |
| Each queue's overflow policy documented | **PASS** - D-32 |
| TTS chunks never silently lost | **PASS** - TTS backpressure, explicit failure, ledger record; hardware R-06 300 explicit rejections |
| Backpressure never blocks the audio callback | **PASS** - `take_into` is non-blocking; tests measure the callback |
| IPC responsive during synthesis | **PASS** - P95 0.32 ms, P99 0.40 ms |
| Cancel accepted regardless of synthesis completion | **PASS** - receipt P95 1.58 ms |
| Engine never called unsafely in parallel | **PASS** - `engine_lock`; max concurrency 1 |
| Cursor registry and ledger agree | **PASS** - 256 = 256; no re-registration |
| F-1 fixed | **PASS** - event/emit/receive separated |
| MicBridge rolls back | **PASS** - 9 failure-injection tests |
| No R-04/R-05 regressions | **PASS** - `test_monitor_lock_order` 5/5, `test_playback_publication` 8/8 |
| Stress + soak passed | **PASS** - accelerated and wall-clock 30-min soaks both bounded and balanced |
| Results reported | **PASS** - this document |

No criterion of the FAIL list is met: no queue is unbounded in this path, no
silent TTS loss is possible, the callback cannot block, IPC does not wait for
synthesis, cancel releases waiters, there is no infinite cursor registration,
rollback leaks nothing, ACK/`played_ms` are correct, and the hardware playback
checks match the M1 baseline.

---

## 14. Can Auraloom safely host Zonos prefix streaming?

**READY FOR ZONOS PROTOTYPE** (with the limits below; only the separate,
isolated Zonos prefix-decoder prototype is permitted next).

Judged against the nine areas:

| Area | Status |
|---|---|
| Bounded queues | PASS - duration-based caps with explicit policies |
| Backpressure | PASS - producer waits outside the callback; explicit failure otherwise |
| Non-blocking callback | PASS |
| IPC independence | PASS - control plane answered during synthesis |
| Cancellation | PASS - token, receipts, waiters released, engine reusable |
| Cursor lifecycle | PASS - aligned with the ledger, no churn |
| ACK timestamps | PASS - event/emit/receive separated |
| MicBridge rollback | PASS |
| Long-run stability | PASS - 30-min audio soak (wall-clock and accelerated), 30-min hardware soak (1112 ops, 0 underrun) |

Conditions that do not threaten streaming: real-Zonos cancel and acoustic start
remain `UNVERIFIED` and must be measured with the real model; the pre-existing
suite flakiness is unrelated and should be ticketed separately.

---

## 15. Artifacts

| Path | Content |
|---|---|
| `B:\Auraloom-TTS-Research-2026-12-08\stage3_m11_hw_2026-12-10\raw\` | cold/warm/cycles/rates/stop/r06/soak JSON for this stage |
| `B:\Auraloom-TTS-Research-2026-12-08\stage3_m1_hw_2026-12-09\` | untouched M1 baseline artifacts |
| `tests/runtime/stage3_m11_stress.py` | reproducible stress/soak/IPC harness |

Changed files (final list in §16 after the final commit).

## 16. Commits

Local only; no push, no merge.

| SHA | Commit |
|---|---|
| `62e21ff` | fix(audio): bound incoming/playback PCM queues with explicit overflow policies (R-06) |
| `4392fa9` | fix(ack): align cursor registry with SinkLedger and separate ACK timestamps (F-2, F-1) |
| `d661473` | feat(engine): synthesis worker keeps IPC responsive and cancellable (M3) |
| `64ab4ad` | fix(bridge): explicit MicBridge lifecycle with full start() rollback |
| `8a94e82` | fix(ack): repair comment encoding after the F-2/F-1 edit (code unchanged) |
| `7621dbe` | fix(bridge): stop the fresh stream outside _lock in ensure_alive (R-04) |
| `e93728f` | fix(engine): pass monotonic arrival time to the synthesis scheduler |
| `b29b3f4` | test(runtime): adapt stage3_step5 harness to the bounded incoming queue |

Changed files: `app/audio_queue.py` (new), `app/mic_bridge.py`,
`app/playback_ack.py`, `app/playback_metrics.py`, `app/qtapp/live_engine.py`,
`tools/synth_scheduler.py` (new), `tools/live_translate.py`,
`tests/runtime/stage3_m11_stress.py` (new), `tests/runtime/stage3_step5.py`,
`tests/test_ack_cursor_registry.py` (new), `tests/test_ack_timestamps.py` (new),
`tests/test_audio_queue_bounds.py` (new), `tests/test_incoming_queue_bounds.py`
(new), `tests/test_incoming_stream_locking.py`,
`tests/test_ipc_synthesis_blocking.py` (rewritten), `tests/test_mic_bridge_lifecycle.py`
(new), `tests/test_phrase_context.py`, `tests/test_playback_ack.py`,
`tests/test_playback_metrics.py`, `tests/test_playback_publication.py`,
`tests/test_playback_teardown.py`, and the documentation files
(`DECISIONS.md`, `CHANGELOG.md`, `PROJECT_STATUS.md`, `ROADMAP.md`, this report).
