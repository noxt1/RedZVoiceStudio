# STAGE_3_M1_HARDWARE_VALIDATION

Stage 3, M1: hardware runtime validation of the playback ACK path on real WASAPI
devices (VB-CABLE digital route, physical headphone endpoint, microphone),
ACK semantics audit against the frozen contract (D-26/D-27), and re-check of
R-04 / R-05 / R-06 / M3 risks.

| Field | Value |
|---|---|
| Document | `REPORTS/STAGE_3_M1_HARDWARE_VALIDATION.md` |
| Version | 1.0 |
| Date | 2026-12-09 |
| Repository | `C:\Users\cyril\Downloads\123\redz_mx_soundboard` |
| Branch | `feat/stage3-m1-playback-ack-2026-12-09` |
| HEAD at start | `44b472e099d34606d22c64085b3ea8cbabb10498` (= task base, branch verified) |
| `main` | `9fc19e4` - not touched; no push/merge |
| Unit baseline (this session) | `python -m unittest discover -s tests -q` → **Ran 1135 tests - OK (skipped=1)**, 59.8 s |
| M1 tests (this session) | `test_playback_ack`, `test_monitor_lock_order`, `test_playback_publication`, `test_ipc_synthesis_blocking` → **57 tests OK** |
| Raw artifacts | `B:\Auraloom-TTS-Research-2026-12-08\stage3_m1_hw_2026-12-09\` (harness, raw JSON/CSV, loopback WAV, chart) - outside the repository |

Status vocabulary: **PASS / FAIL / PARTIAL / UNVERIFIED / NOT APPLICABLE**.
Evidence labels: `MEASURED`, `DERIVED`, `ESTIMATED`, `UNVERIFIED`.
A loopback detection is never called an audible start.

---

## 1. Environment and endpoints

`MEASURED` by `tests/runtime/stage3_runtime.py env` (raw: `raw/env.json`).

| Item | Value |
|---|---|
| OS | Windows 11 Pro `10.0.26300` |
| CPU / GPU / RAM | AMD Ryzen 7 7800X3D (8C/16T) / RTX 5080 16 GB / 31.3 GB |
| Python | 3.14.7 (harness), engine Python 3.12.9 |
| Audio stack | sounddevice 0.5.6, PortAudio V19.7.0-devel, WASAPI shared mode |
| VB-CABLE | present (VB-Audio Virtual Cable) |
| Render endpoint (outgoing) | `CABLE Input (VB-Audio Virtual Cable)` WASAPI **out=27**, 2 ch, 48 kHz default |
| Capture endpoint (loopback) | `CABLE Output (VB-Audio Virtual Cable)` WASAPI **in=34**, 2 ch, 48 kHz |
| Physical output | `Razer Nari Ultimate - Game` WASAPI **out=28**, 2 ch, 48 kHz |
| Microphone | `fifine Microphone` WASAPI **in=36**, 2 ch, 48 kHz |

Actual signal route used for the sync measurement:

```
MicBridge.push_pcm -> OutputStream WASAPI dev 27 -> VB-CABLE ->
CABLE Output dev 34 -> InputStream (256-frame blocks, 48 kHz)
```

The physical output (dev 28) is exercised by the documented T7 test in monitor
mode through its WASAPI endpoint loopback. No driver was installed or removed,
no default device was changed, no Windows or device setting was modified.

**Rate support on this machine (`MEASURED`, never forced):** `CABLE Input`
WASAPI supports 48 kHz but **not** 44.1 kHz (PortAudio `-9997`); a CABLE Input
endpoint reachable through MME does support both. The rate-change matrix therefore
uses a device that really opens at both rates (recorded in `raw/rates.json`).

---

## 2. ACK semantics audit

### 2.1 Where each stage happens (code, not documentation)

| Stage | Location |
|---|---|
| Playback operation created | `LiveEngine._emit_audio` (`app/qtapp/live_engine.py:2258`), incoming fallback `live_engine.py:3015`; bridge path `MicBridge.push_pcm` (`app/mic_bridge.py:530`) |
| Chunk queue formed | `_stream_q` (`mic_bridge.py:572`), `_mon_q` (`mic_bridge.py:630`), `_play_queue` (`live_engine.py:2306`), `_incoming_q` (`live_engine.py:3032`) |
| Enqueue recorded | `SinkLedger.note_push` → `_Request.enqueued_ts` (`app/playback_metrics.py:312-313`) |
| First really processed block | `SinkLedger.note_take` → `playback_started_ts` (`playback_metrics.py:340-343`), called only from the device callback after PCM is copied to `outdata` (`mic_bridge.py:217`, `mic_bridge.py:449`, `live_engine.py:2437`, `live_engine.py:3233`) |
| `played_ms` updated | `playback_metrics.py:348` (`rec.played_ms += _ms(use, rate)`), nowhere else |
| ACK created | `AckTracker._event` (`app/playback_ack.py:174-187`); source data `SinkLedger.ack_view` (`playback_metrics.py:663`) |
| ACK sent via IPC | `LiveEngine._drain_acks` (`live_engine.py:2221`) → `LiveTranslator.send_ack` (`app/live_client.py:439`) → `_send` (`live_client.py:251`) |
| ACK received | `_AckInbox.apply` (`tools/live_translate.py:935`), dispatched at `live_translate.py:4844-4847` in the main loop |

### 2.2 The four timestamps

| Timestamp | Field | Owner | This session's hardware value |
|---|---|---|---|
| `enqueue_ts` | `_Request.enqueued_ts` | SinkLedger (push) | `MEASURED` (`raw/sync.json` ops) |
| `callback_first_sample_ts` | `_Request.playback_started_ts` | SinkLedger (audio callback) | `MEASURED` |
| `ack_emit_ts` | ACK `timestamp` | AckTracker (GUI thread, `time.monotonic`) | `MEASURED` |
| `ack_receive_ts` | **not stored in production** | `_AckInbox` - validates `timestamp` but does not persist it | `MEASURED` only by the harness receiver |

They are four distinct values and are never substituted in the measurement:
`callback_first_sample_ts` comes from the callback; `ack_emit_ts` is created
later in the GUI thread; `ack_receive_ts` is when the engine-side reader consumed
the line. In the hardware sync run (`raw/sync.json`):
`enqueue → callback` P50 **14.7 ms**, `callback → ACK emit` P50 **79.9 ms**
(max 160.1), `ACK emit → engine receive` P50 **3.0 ms**.

### 2.3 Finding F-1 (contract limitation, not fixed)

The ACK payload carries `frames` (cumulative, callback-authoritative) and
`timestamp` = **emit** time. It does **not** carry `playback_started_ts` or
`last_consumed_ts`. A consumer that reads the ACK `timestamp` as the playback
event time is wrong by up to one poll interval plus any coalescing backlog
(P50 80 ms, max 160 ms in the single-request run; up to seconds with many
concurrent requests, §7.2). The contract is frozen (D-26) and states this
explicitly (`timestamp` - sender monotonic time), so this is recorded as a
limitation with an exact proposal, not patched:

> **Proposed definition:** if a scheduler needs playback-start time, add
> `callback_ts` (first `note_take` of the request, from `playback_started_ts`)
> and `last_take_ts` to the ACK payload, or consume them from the existing
> `playback_metrics` snapshot. Do **not** reinterpret `timestamp`.

### 2.4 Contract checks performed

| Check | Evidence | Result |
|---|---|---|
| No consumed ACK before the first processed block | all consumed events have `frames > 0` and `emit_ts >= playback_started_ts`: 15/15 sync and 10/10 cold (explicit check); warm content exact 100/100 | **PASS** |
| No repeated start ACK | `registered` exactly once per request lifecycle in sync/cold (`registered_counts [1]`); repeated under cursor eviction after the 64-cursor cap (F-2, §5.8) | **PASS** (with F-2 limit) |
| Correct completion / cancel | terminal `completed` after drain; 4 stop cases cancelled with `discarded` accounted | **PASS** |
| No double counting | final ACK `frames` == ledger `total_samples_consumed` for 100/100 warm, 15/15 sync, 10/10 cold; 30-min soak per-request ACK max never exceeded the ledger (65/66 exact in the control; one under-claim at the loop cutoff, never an over-claim) | **PASS** |
| `played_ms` from the actual rate | `played_ms` error 0.0 ms on 100/100 warm; 100.0 / 199.991 / 50.0 ms across a mid-flight 48k→44.1k→48k change | **PASS** |
| Correct after sample-rate change | epoch 1→2→3, no restatement of history, no old-rate accounting | **PASS** (limit: epoch-boundary attribution) |
| Monotonic clocks / base mapping | all timestamps `time.monotonic`; parent/child process clock base validated: child read **0.097 ms** after the parent event timestamp (Windows QPC is system-wide) | **PASS** |

`timestamp` is validated but not persisted by `_AckInbox` (F-1): `ack_receive_ts`
has no production storage today.

---

## 3. T7 definition

Documented in `tests/runtime/stage3_runtime.py` (PROTOCOL and the `t67`
scenario), `REPORTS/STAGE_3_STEP_4_POSTFIX_RUNTIME_VERIFICATION.md` §8 and
`REPORTS/STAGE_3_STEP_5_INCOMING_PLAYBACK_CORRECTNESS.md` §6.1:

- **T6** = first device callback that took samples (`playback_started_ts` in the ledger).
- **T7** = first loopback sample whose whole-signal normalized cross-correlation
  with the pushed chirp is ≥ **0.80** (threshold fixed in PROTOCOL), with the
  sample clock end-anchored to the capture callback timestamps.

T7 therefore verifies the **digital presence of the signal at the capture
endpoint** - it includes device and capture buffering. It is explicitly
"loopback-detected, never heard"; the audible start stays `UNVERIFIED` unless an
independent acoustic measurement exists. `experiments/zonos_prefix_streaming/stage1_common.py`
uses the looser name "T7 actual audible start (only when measured)"; the
operational definition above is the documented one and was used unchanged.

---

## 4. Method and pre-declared bounds

- **Signal (synthetic only, no user speech):** 0.25 s linear chirp 400→2000 Hz
  (+17 Hz per run), peak amplitude 0.05 = **-26.02 dBFS** (≤ -24 dBFS required),
  5 ms fades. Detectable by normalized cross-correlation.
- **Harness:** `B:\...\stage3_m1_hw_2026-12-09\harness\m1_hw_harness.py` drives
  the **production** `MicBridge`, `SinkLedger`, `AckTracker`, `AckHub` and the
  production ACK JSON line; it does not modify production code.
- **Numeric bounds written before the results:**
  - residual sync error of the ledger callback event vs the observed digital
    signal start: **±30 ms** around the calibrated constant route delay,
    derived from playback block 1024/48000 = 21.33 ms + capture block
    256/48000 = 5.33 ms + 3.3 ms margin;
  - ACK emit lag: **≤ 260 ms** = ACK_INTERVAL 200 ms + one playback block
    21.33 ms + 38.67 ms scheduling margin;
  - ACK content: exact integer equality with the ledger (0 tolerance).
- Capture path constant delay is calibrated on the first 5 runs and validated on
  the next 10.

---

## 5. Results

### 5.1 A - cold start (10 runs)

Each run is a fresh process: construct bridge, start stream, first playback,
ACK. Raw: `raw/cold.json`.

| Metric | Value |
|---|---|
| PASS | **10/10** (no hang, no false ACK before playback, 1 registered, consumed ACK after callback, `played_ms` exact) |
| Init (construct + start) | P50 **60.3 ms**, P90 62.6, max 63.4 |

### 5.2 B - warm (100 playbacks on VB-CABLE)

Raw: `raw/warm.json`.

| Metric | Value |
|---|---|
| Successful playbacks | **100/100** (`consumed == pushed`, balance OK) |
| ACK final frames == ledger consumed | **100/100** |
| `played_ms` error | 0.0 ms (P50/P90/max) |
| Underruns / dropped samples | **0 / 0** |
| `enqueue → callback` | P50 10.7 ms, P90 21.1, max 31.6 |
| ACK emit lag (100 concurrent cursors) | P50 **467.5 ms**, P90 3085.5, max 9579.2 |

The large emit lag is the coalescing backlog: one pending event per cursor,
`flush(4)` every 200 ms, with 100 concurrent requests. The receiver still gets
every final value (drained and verified). With realistic concurrency (one request,
§5.3) the lag is P50 80 / max 160 ms. This is a load characteristic of D-27, not
a correctness failure; it matters for a future scheduler (§12).

### 5.3 Sync - ACK timestamp chain and digital route (15 runs)

Raw: `raw/sync.json`, per-operation CSV `raw/sync_ops.csv`, loopback WAV
`loopback/sync_run0_loopback.wav` + source.

| Metric (ms) | count | P50 | P90 | max |
|---|---|---|---|---|
| enqueue → callback first sample | 15 | 14.7 | 25.0 | 26.6 |
| callback → loopback start (T7−T6) | 15 | **108.4** | 114.2 | 115.1 |
| enqueue → loopback start | 15 | 124.6 | 133.2 | 138.9 |
| ACK consumed emit lag | 15 | 79.9 | 146.4 | 160.1 |
| ACK IPC write → engine read | 15 | **3.0** | 3.2 | 3.2 |
| calibrated route delay | - | 107.7 | - | - |
| residual vs calibrated route (validation runs) | 10 | 2.5 | 5.8 | **7.0** |

- Residual bound ±30 ms: **all 10 validation runs within**, max 7.0 ms.
- ACK emit lag bound 260 ms: **all within**, max 160.1.
- Whole-signal correlation **1.000** on every run; 0 underruns; 0 missing samples;
  `seq` unique; 83 ACK lines received by the pipe receiver.
- `ACK event → loopback start` is **not** a sync error and is reported only to
  show it: P50 -29.1 ms, range -106.7…+53.1. The ACK timestamp is emit time,
  so this quantity mixes route delay and poll phase and must never be used as
  the playback start (F-1).

### 5.4 Documented T7 test

`python tests/runtime/stage3_runtime.py t67 --runs 10 --mode cable|monitor`
(raw: `raw/t7/t67_cable.json`, `raw/t7/t67_monitor.json`).

| Sink | Runs | Correlation | T7−T6 P50 / P90 (ms) | Missing samples | Status |
|---|---|---|---|---|---|
| cable_out (VB-CABLE) | 10/10 | 1.000000 | **118.31 / 125.74** | 0 | **PASS** |
| monitor_out (physical headphones, endpoint loopback) | 10/10 | 0.942–0.952 | **25.81 / 27.93** | 0 | **PASS** |

Both match the step 5 report within run variance (cable 111.9, monitor 27.8 ms).
The 10 underruns per mode are the documented measurement-order tail artifact of
that harness (finish after playback), not lost audio. **T7: PASS.** Audible
start remains `UNVERIFIED` (no acoustic measurement).

### 5.5 C - open→playback→stop→close→reopen cycles (R-04)

Raw: `raw/cycles.json`. 20 monitor-race cycles (monitor open racing `stop()`),
20 plain playback reopens; every cycle in its own process with a 30 s watchdog.

| Metric | Value |
|---|---|
| Monitor-race cycles PASS | **20/20**, 0 hang, 0 fail |
| Reopen after stop | 20/20 |
| Plain stream reopens | **20/20**, 0 hang |
| Cycle time | P50 95.4 ms, P90 106.8, max 107.2 |

**R-04 is not reproduced on hardware.** The hardened `_open_monitor` never
deadlocked across 20 races. (The same PortAudio/WASAPI quirk was hit while
building the harness - a stream opened from a worker thread after main-thread
init fails on this machine - so every cycle is isolated in its own process;
that is a harness constraint, not a product finding.)

### 5.6 D - sample-rate change (48 kHz ↔ 44.1 kHz)

Raw: `raw/rates.json`; device supports both rates (verified before use).

| Phase | Epoch | Processed | `played_ms` | Expected |
|---|---|---|---|---|
| 48 kHz | 1 | 4800 | **100.0** | 100.0 |
| mid-flight 48k→44.1k (2048 consumed at 48k, rest rescaled) | 2 | 8986 | **199.991** | 200.0 |
| back to 48 kHz | 3 | 2400 | **50.0** | 50.0 |

- `played_ms` is the sum of takes at each take's rate; history is never
  restated (50 ms phase 3, previous record unchanged).
- ACK: `registered` barrier and cumulative `consumed` per epoch; epoch increments
  on every rate change; old-epoch events are rejected by the receiver.
- **Limit (documented):** if a cursor is first observed *after* the epoch switch,
  its first consumed ACK can include frames consumed in the previous epoch
  (8986 includes 2048 @48k). The receiver resets on `registered`, so nothing is
  double counted, but the per-epoch split can be off by the unobserved tail.
  The ledger's `played_ms` remains exact.

### 5.7 E - stop semantics

Raw: `raw/stop.json`. Four cases: stop before the first chunk, after the first
chunk, mid-sequence, and during continuous transfer; then reopen and play a new
operation.

| Case | old state | old consumed after stop → final | discarded | new registered | new ACK consumed | Result |
|---|---|---|---|---|---|---|
| before first chunk | cancelled | 0 → 0 | 24000 | 1 | 4800 | **PASS** |
| after first chunk | cancelled | 1024 → 1024 | 22976 | 1 | 4800 | **PASS** |
| mid-sequence | cancelled | 2048 → 2048 | 26752 | 1 | 4800 | **PASS** |
| continuous transfer | cancelled | 48128 → 48128 | 143872 | 1 | 4800 | **PASS** |

Old queue never keeps playing and never creates consumed ACKs after stop; the
new operation starts from its own registered barrier; all ledgers balance.

### 5.8 F - 30-minute soak

Raw: `raw/soak.json` (30-min run, per-minute stats), `raw/soak_control.json`
(5-min control, ACK events not retained). Continuous mixed playback: cable
`push_pcm` + monitor `push_incoming_pcm`, ACK loop at the production cadence.

| Metric (30 min) | Value |
|---|---|
| Operations pushed | **1112** (556 cable + 556 monitor), 29 minute snapshots |
| Underruns (cable + monitor) | **0** |
| Unattributed samples / metadata mismatches | **0 / 0** |
| Backend errors | **none** |
| Stream/monitor drops | **0 / 0** |
| Max queue depth | cable **143 832** samples (3.0 s), monitor **143 832** (3.0 s) |
| Max ACK pending | **254** events |
| Ledger records | bounded, ~270-306 (records_after_stop 283) |
| Streams closed after stop | **yes** (`_in`/`_out`/`_mon` None, `running` False) |
| ACK events | 35 435 (`registered` 16 723, `consumed` 17 486, `buffered` 1 226) |
| RSS | 53.0 → 69.5 MB (**+16.5 MB**) |

- **No deadlock, no hang, no audio error in 30 minutes.** All ledgers balance.
- **RSS attribution:** a 5-min control run with ACK event retention disabled grew
  **+0.8 MB** (52.5 → 53.3). The 30-min growth is the harness retaining 35 435 ACK
  event dicts (~0.45 KB/event), not a production structure: ledger records,
  queues and callbacks stayed bounded. No unexplained queue/memory growth in
  production code.
- **ACK content under sustained load (5-min control):** per request, the maximum
  consumed ACK frames never exceeded the ledger consumed (no over-claim);
  65/66 retained requests matched exactly and the single mismatch was an
  under-claim at the ACK-loop cutoff (3072 vs 10467) because the backlog had not
  drained when the loop stopped. Warm (§5.2, with drain) is 100/100 exact.

**Finding F-2 (not fixed - needs a policy decision):** the `AckTracker` caps
cursors at **64** while `SinkLedger` retains up to **256** terminal records. Any
record evicted from the tracker but still present in the ledger is re-created on
the next poll and re-emits `registered` (a lifecycle barrier) followed by the
full cumulative `consumed` - forever, at 4 events per 200 ms. This is why
`registered` (16 723) far exceeds operations (1112) and why delivery lag grows
without bound. The receiver is idempotent so nothing is double counted, but a
future scheduler reading `consumed` could see it transiently reset by a
mid-lifecycle `registered`. Proposed fix (separate decision): do not re-register
a request that is already known (keep a bounded seen-set), or align the tracker
cursor cap with the ledger retention. It does not block this hardware validation.

### 5.9 R-06 - `_incoming_q` growth

Raw: `raw/r06.json`. Offscreen `LiveEngine` with a fake audio backend that cannot
open the incoming stream, 300 × 100 ms of synthetic 24 kHz audio pushed:

| Metric | Value |
|---|---|
| Chunks queued / seconds of audio | 300 / **30.0 s** |
| Queued bytes | **2 880 000** |
| RSS growth | **+3.5 MB** (51.6 → 55.1) |
| Cap in code | **none** (plain list) |

Growth is linear and unbounded while the stream cannot open (~5.76 MB per minute
of 24 kHz float32 audio; a 30-minute incoming stream would retain ~173 MB). This
is the documented R-06 open risk; adding a cap is a playback-queue policy change
and requires an architecture decision (M4). Not fixed in M1.

### 5.10 Acoustic / physical audible start

`headphones WASAPI → air → fifine mic WASAPI`, 0.4 s chirp at -26 dBFS:
correlation **0.014** - not detected. The microphone did not reliably capture the
headphone signal, so the acoustic start is **UNVERIFIED**. No listening test was
performed, and T7 is never presented as audible.

### 5.11 R-05 and M3

- **R-05 (fallback publication):** regression `tests/test_playback_publication.py`
  8/8 OK in this session; the real `_ensure_playback` path was exercised on
  hardware indirectly by the playback stream (48 kHz opened, `played_ms` exact).
  A forced fallback to a lower rate on a real device was **not** produced (no
  device here rejects 48 kHz on the target endpoint). Status: unit PASS,
  hardware fallback `UNVERIFIED`.
- **M3 (IPC concurrency):** `tests/test_ipc_synthesis_blocking.py` 2/2 OK. The
  deterministic measurement (M1 report §11) stands: while `process_outgoing`
  runs, `ping`, `ack` and the next command wait for the whole synthesis; after
  release, ping was served in 0.36/0.57 ms. Real-engine synthesis was not run in
  this unit (the Zonos model is not installed) → real cancellation latency
  remains `UNVERIFIED`. Not fixed in M1 (D-30).

---

## 6. Stream integrity

| Property | Evidence | Result |
|---|---|---|
| Chunk order / no lost samples | 100/100 warm and 15/15 sync: consumed == pushed; `unattributed == 0`; `metadata_mismatches == 0` | **PASS** |
| No duplicated samples | balance `pushed = consumed + buffered + dropped + discarded` on every record; ACK cumulative, duplicates rejected by `seq` | **PASS** |
| Timestamps | all `time.monotonic`, end-anchored capture clock, cross-process base validated | **PASS** |
| Underruns | 0 in sync/warm/cold/soak-smoke; documented tail artifact only in the `t67` harness | **PASS** |
| Continuity at stop/reopen | 4 stop cases: no post-stop consumption, new request clean | **PASS** |
| Sample-rate change | rate test above; no old-rate accounting | **PASS** (epoch-attribution limit) |

Typical success timeline (one sync operation, ms relative to push):

```
0.0    enqueue (note_push)                    enqueue_ts
14.7   callback takes first samples           callback_first_sample_ts
~108   signal detected at CABLE Output        loopback_first_sample_ts (T7)
~80    ACK consumed emitted (0-200 poll)      ack_emit_ts
~83    ACK line read by engine-side reader    ack_receive_ts
```

Failure timeline (stop during continuous transfer): chunks keep being pushed →
`stop()` closes streams → remaining pending chunks are `discarded` (143 872) →
no further `note_take` → no further consumed ACK for that request → reopen, new
`registered` barrier, new request counted from zero.

---

## 7. Defects and fixes

**No production defect was found in the M1 ACK path on hardware, so no code or
test was changed in this stage.** Findings that are not defects:

1. **F-1** - ACK `timestamp` is emit time; playback-event time is not in the ACK
   and `ack_receive_ts` is not stored (§2.3). Contract limitation; exact
   definition proposed above; changing it is a D-decision.
2. **Coalescing backlog** - ACK delivery lag grows with concurrent cursors
   (P50 467 ms / max 9.6 s at 100 concurrent; 80/160 ms at 1). D-27 behavior.
3. **F-2 - cursor-cap churn** - `AckTracker` (64 cursors) is smaller than
   `SinkLedger` retention (256 records): evicted-but-retained requests are
   re-registered every poll, so `registered` and delivery lag grow without
   bound under sustained load (§5.8). Receiver idempotent, no double count; a
   mid-lifecycle `registered` can transiently reset a consumer's `consumed`.
   Needs a policy decision before a scheduler consumes ACK.
4. **Epoch-boundary frame attribution** - documented limit of the cumulative
   model when a cursor is created after a rate change (§5.6).
5. **`MicBridge.start()` leaves streams open if `start()` raises** - observed
   while building the harness under device contention (`self._in` is assigned,
   then `start()` raises, no rollback; later starts then fail). Pre-existing,
   unrelated to ACK/M1, not fixed here (out of scope); worth a separate ticket.
6. **Tail underrun before `finish()`** - the documented measurement-order
   artifact (step 5 §5); production calls `finish()` after the last chunk, and
   the harness now matches that.

---

## 8. Limits / UNVERIFIED

1. **Physical acoustic start:** no reliable microphone measurement (corr 0.014);
   no human listening. T7 is digital loopback detection only. **UNVERIFIED.**
2. **Real TTS engine:** Zonos model not installed here; no real synthesis,
   therefore no real cancel-during-synthesis and no real speech→playback
   measurement. **UNVERIFIED.**
3. **R-05 forced fallback** on a real device that rejects 48 kHz: unit only.
4. **R-06** remains open (no cap) - measured growth, policy change deferred.
5. **M3** IPC blocking remains by decision (D-30).
6. **Incoming-out ACK on hardware** was not separately measured (sink generically
   covered by unit tests; the step 5 T7 covers the incoming audio path).

---

## 9. Acceptance

| Criterion | Result |
|---|---|
| ACK tied to real first-block processing, not enqueue | **PASS** - consumed frames only from `note_take`; `played_ms` exact |
| Timing matches observed digital output | **PASS** - residual max 7.0 ms within pre-declared ±30 ms |
| No false / duplicate ACK | **PASS** - 1 registered per lifecycle; `seq` unique; receiver rejects duplicates |
| No sample loss / double count | **PASS** - 100/100 + 15/15 + stop cases + soak |
| `played_ms` correct at all tested rates | **PASS** - 48k / 44.1k / mid-flight |
| R-04 / R-05 not reproduced | **R-04 PASS** (20/20 hardware races); R-05 unit PASS, hardware fallback UNVERIFIED |
| T7 passed | **PASS** - cable 10/10, monitor 10/10 |
| 30-min soak without deadlock / critical errors | **PASS** - 1112 ops, 0 underruns, 0 unattributed, 0 backend errors, streams closed (§5.8) |
| No unexplained queue / memory growth | **PASS** for production structures (bounded records/queues; RSS growth attributed to harness retention by a control run); R-06 incoming growth is explained and open; F-2 ACK churn documented |
| P50/P90 + raw data presented | **PASS** - this document + `B:\...` raw |

**Verdict: PASS WITH CONDITIONS.** Conditions:
- physical acoustic start `UNVERIFIED` (limit: no reliable mic measurement;
  impact: "audible" claims impossible; closure: calibrated acoustic rig or
  listening test);
- real TTS engine path (cancel during synthesis, speech→playback) `UNVERIFIED`
  (closure: run with the Zonos model installed);
- R-05 fallback on real hardware `UNVERIFIED` (closure: device that rejects 48 kHz);
- R-06 open and M3 IPC blocking are known, accepted M1 boundaries (closure in
  M3/M4 with architecture decisions, not in M1).

---

## 10. Readiness for Zonos Prefix Streaming

| Question | Answer | Evidence |
|---|---|---|
| Can M1 reliably record the first prefix-chunk playback start? | **Yes in the ledger** (`playback_started_ts`, 100/100 warm, 10/10 cold, 10/10 T7), **not in the ACK payload** (F-1) | §2, §5.1-5.4 |
| Can ACK measure `speech_end → playback_start`? | **Not with the current ACK alone** - no playback timestamp, emit lags 80-160 ms (single) and up to seconds (many cursors). The ledger can measure it. | §2.3, §5.2-5.3 |
| Can the engine accept sequential chunks without blocking the audio stream? | **Yes for the audio path** - ACK never enters the callback (D-27); pushes are short and queue-bound. Engine-side command handling still blocks during synthesis (D-30). | §5.11, M1 §7-8 |
| Is there queue-overflow risk? | **Low on the cable queue** (30 s cap, 0 drops here), **open on `_incoming_q`** (no cap, R-06), plus ACK coalescing backlog and cursor-cap churn (F-2) under high concurrency | §5.2, §5.8, §5.9 |
| Does generation cancel work? | **Playback cancel: yes** (4/4 stop cases). **Generation cancel: UNVERIFIED** - inline synthesis blocks the IPC loop (D-30). | §5.7, §5.11 |
| Is sample-rate switching safe? | **Yes for accounting** (`played_ms` exact, epoch isolation, no restatement); device must really support the rate; epoch-boundary attribution is approximate. | §5.6 |
| Which M1 defects must be closed before Zonos? | None at the ACK/playback level from this validation. Before prefix streaming: **M3** (commands out of the IPC loop, cancellable gate) and ideally **R-06** cap; if the scheduler needs playback-start time, extend the ACK (F-1 proposal). | §9-10 |
| Which risks can be controlled during a separate Zonos prototype? | ACK coalescing backlog, epoch attribution, `_incoming_q` cap, R-05 fallback on real devices, acoustic verification. | §7-8 |

**Readiness verdict: READY WITH CONDITIONS** - the M1 ACK/playback path is
hardware-validated on the digital route; Zonos prefix streaming still needs the
M3 synthesis/cancel work and an incoming-queue policy before integration.

---

## 11. Artifacts

All under `B:\Auraloom-TTS-Research-2026-12-08\stage3_m1_hw_2026-12-09\`:

| Path | Content |
|---|---|
| `harness/m1_hw_harness.py`, `harness/make_chart.py` | harness (outside the repository) |
| `raw/env.json` | environment and device inventory |
| `raw/sync.json`, `raw/sync_ops.csv` | per-operation four timestamps, residuals |
| `raw/cold.json`, `raw/warm.json`, `raw/cycles.json`, `raw/rates.json`, `raw/stop.json`, `raw/soak.json`, `raw/soak_control.json`, `raw/r06.json`, `raw/acoustic.json` | scenario results |
| `raw/t7/t67_cable.json`, `raw/t7/t67_monitor.json` | documented T7 test |
| `loopback/sync_run0_loopback.wav`, `loopback/sync_run0_source.wav` | small loopback evidence |
| `charts/latency.svg` | latency chart (P50/P90/max) |

---

## 12. Next step

Recommended: **M2/M3 groundwork** - move synthesis out of the IPC loop and add a
cancellable gate (D-30), then decide the `_incoming_q` cap policy (R-06) and
whether the ACK gains a playback-event timestamp (F-1). No Zonos porting or
integration was performed in this stage.
