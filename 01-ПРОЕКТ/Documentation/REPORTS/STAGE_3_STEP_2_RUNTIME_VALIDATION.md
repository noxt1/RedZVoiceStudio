# STAGE_3_STEP_2_RUNTIME_VALIDATION

Runtime validation of the Stage 3, step 1 playback instrumentation on the real
machine (WASAPI devices, VB-CABLE, headphones). **Diagnostics only**: no
production audio-path behaviour was changed by this work.

| Field | Value |
|---|---|
| Document | `REPORTS/STAGE_3_STEP_2_RUNTIME_VALIDATION.md` |
| Version | 1.0 |
| Date | 2026-12-09 |
| Repository | `C:\Users\cyril\Downloads\123\redz_mx_soundboard` |
| Branch | `feat/stage3-runtime-validation` (created from `feat/stage3-audio-instrumentation`, `22983cd`) |
| Base | `22983cd` (docs) / `2922efa` (code and tests of step 1) |
| ROADMAP stage | Stage 3, step 2 — underrun and played offsets on the real device |
| Status | Runtime measured on this machine; **Stage 3 is not complete**; Stage 1 stays `IN PROGRESS`, Stage 2 stays `REVIEW` |
| Raw results | `B:\Auraloom-Stage3-Runtime-2026-12-09\raw\` (outside the repository) |
| Harness | `01-ПРОЕКТ/tests/runtime/stage3_runtime.py` |

Status vocabulary: **PASS / FAIL / PARTIAL / UNVERIFIED / NOT APPLICABLE**.
A status is never raised to PASS from unit tests alone.

---

## 1. Environment

| Item | Value |
|---|---|
| OS | Windows 11 Pro, `10.0.26300` (AMD64) |
| CPU | AMD Ryzen 7 7800X3D, 8 cores / 16 logical |
| RAM | 31.3 GB |
| GPU | NVIDIA GeForce RTX 5080, 16303 MiB (2160 MiB used at capture) |
| Python used for tests | 3.14.7, `C:\Python314\python.exe` |
| Engine Python | 3.12.9, `%LOCALAPPDATA%\Auraloom\engine\Scripts\python.exe` (torch 2.11.0+cu128, CUDA available — used only to generate GPU load) |
| sounddevice / PortAudio | 0.5.6 / PortAudio V19.7.0-devel |
| WASAPI mode | shared (sounddevice default; exclusive never requested for the product path, no device settings changed) |
| Host APIs | MME, DirectSound, WASAPI, WDM-KS |
| Default devices | input 1 (MME), output 5 (MME) — not modified |
| VB-CABLE | present: `CABLE Input` out=27, `CABLE Output` in=34 (WASAPI, 48 kHz) |
| Headphones | `Razer Nari Ultimate - Game` out=28 (WASAPI, 48 kHz) |
| Microphone | `fifine Microphone` in=36 (WASAPI, 48 kHz) |
| Other apps running | Chrome, Happ, Razer, TeraBox, NVIDIA Overlay, Argus, OpenCode |
| CPU/GPU load at capture | CPU 10 %, GPU 34 % |
| TEMP/TMP | `B:\Auraloom-Stage3-Runtime-2026-12-09\tmp` |

**Status: PASS** (environment recorded; `B:\...\raw\env.json`).

User configuration read (read-only, never written): `ui_settings.json` has
`bridge_on=true`, `cable_mic=true`, `outgoing_on=true`, `incoming_on=false`,
`monitor_device=-1`; `last_mic.json` = device 36. The harness did not modify
these files or any Windows audio setting.

## 2. Code SHA and scope

| Item | Value |
|---|---|
| Initial SHA | `22983cd22386e913510e1057937b28b2f1318383` |
| Code under test | `2922efa` (`app/playback_metrics.py`, `app/mic_bridge.py`, `app/qtapp/live_engine.py`, 33 unit tests) |
| Code/tests commit of this work | `4bd9322` (runtime harness only) |
| Docs commit | branch tip of `feat/stage3-runtime-validation` |

Scope rules were enforced: only a diagnostic harness (`tests/runtime/`),
diagnostic assertions and documentation were added. No production buffer size,
PCM order, resampling, callback, scheduler, adaptive buffer, playback owner,
IPC, TTS/ASR/MT, prefix decoder or cancellation manager was changed.

**Status: PASS** (diff of `01-ПРОЕКТ/app` against `22983cd` is empty; checked
before the docs commit).

## 3. Devices and routes

| Sink | Device used | Host API | Rate | Block |
|---|---|---|---|---|
| `cable_out` | CABLE Input (27) | WASAPI (shared) | 48000 | 1024 frames (21.33 ms) |
| `monitor_out` | Razer Nari Ultimate - Game (28) | WASAPI (shared) | 48000 | 1024 frames (21.33 ms) |
| `playback_out` | CABLE Input (27) | WASAPI (shared) | 48000 (24 kHz rejected, fell through `PLAYBACK_RATES`) | 2400 frames (50 ms) |
| `incoming_out` | Razer Nari Ultimate - Game (28) | WASAPI (shared) | production opens 24000 only → **rejected by device** | 1200 frames requested |
| Loopback capture | CABLE Output (34) | WASAPI (shared) | 48000 | 256 frames |
| Headphone loopback | Nari Game `[Loopback]` (pyaudiowpatch) | WASAPI loopback | 48000 | 256 frames |

Real supported rates were probed, not assumed: the Nari endpoint accepts
48000 and rejects 24000/44100 in shared mode (PortAudio `-9997 Invalid sample
rate`); VB-CABLE WASAPI is 48 kHz.

**Status: PASS** (inventory); `incoming_out` production route is
**NOT APPLICABLE** on this hardware (see D-RT-1).

## 4. Protocol

All timestamps use `time.monotonic()`. Thresholds were fixed **before** the
runs and copied into every JSON file:

| Parameter | Value (fixed before runs) |
|---|---|
| Late callback | interval > 1.5 × expected block |
| Missed callback | interval > 2.5 × expected block |
| T7 correlation threshold | normalized cross-correlation ≥ **0.80** |
| T7 first fragment | first **50 ms** of the source signal |
| T6/T7 source | 0.25 s linear chirp 400→2000 Hz (+17 Hz per run), amplitude 0.06, 5 ms fades |
| Soak | 30 minutes |

Definitions used for T0/T5/T6/T7 (no TTS in this loop, so T0 is the harness run
start, not "text received"):

- **T0** — immediately before `push_pcm`.
- **T5** — `push_pcm` returned (fragment in the sink queue).
- **T6** — first device callback that actually took samples
  (`playback_started_ts` of the request in the sink ledger).
- **T7** — first loopback sample whose whole-signal normalized correlation
  with the source is ≥ 0.80. The capture sample clock is end-anchored to the
  capture callback timestamp (last sample of a block = callback time); T7−T6
  therefore includes device/output and capture buffering.

Correlation is computed with an FFT-based sliding normalized cross-correlation
(`sliding_normcorr`). A run with correlation below threshold is recorded as
`NOT MEASURED`, never retried with a lower threshold.

Statuses: deterministic criteria (idle underruns = 0, capture match,
balance) get PASS/FAIL; stress/load observations are `MEASURED` with their
numbers; anything not executed is `UNVERIFIED` or `NOT APPLICABLE`.

## 5. Run counts

| Scenario | Runs / duration |
|---|---|
| `cadence` | 6 s per sink, 4 production sinks + 1 diagnostic alternative |
| `offsets` | 8 controlled scenarios, 11 request records, 139 callbacks |
| `underrun` | 10 scenarios × 2 sinks (cable, monitor) + 5 scenarios for `playback_out` |
| `t67` | 10 runs cable mode + 10 runs monitor mode |
| `lifecycle` | 9 scenarios |
| `reopen` | 4 scenarios, 8 recorded events |
| `overhead` | 4 rounds × 4 s (2 collection-on, 2 collection-off) |
| `soak` | 30 minutes continuous, both directions, cable + monitor |
| Full unit suite | 1006 tests (1 skip) |
| `compileall app tools tests` | exit 0 |

## 6. Cadence tables

WASAPI shared-mode callbacks, production callbacks wrapped by a timing tap
(production stream parameters unchanged). Intervals between callback entry
times, in ms.

| Sink | Callbacks | Expected | P50 | P90 | P95 | P99 | Min | Max | Exec P50 | Exec P99 | Exec max | Late | Missed |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `cable_out` | 284 | 21.333 | 20.787 | 30.412 | 31.344 | 32.484 | 0.161 | 33.346 | 0.031 | 0.103 | 0.160 | 4 | 0 |
| `monitor_out` | 283 | 21.333 | 20.807 | 30.321 | 31.321 | 32.530 | 0.033 | 41.590 | 0.018 | 0.094 | 0.097 | 8 | 0 |
| `playback_out` | 122 | 50.000 | 50.654 | 51.165 | 51.576 | 51.985 | 0.211 | 75.674 | 0.016 | 0.025 | 0.187 | 1 | 0 |
| `incoming_out` | 0 | 50.000 | — | — | — | — | — | — | — | — | — | — | — |
| `incoming_out_diagnostic_48k` | 122 | 50.000 | 50.516 | 51.257 | 51.503 | 51.697 | 0.095 | 51.830 | 0.016 | 0.024 | 0.028 | 0 | 0 |

- Actual callback size equals the requested block in every callback
  (1024 frames for the bridge, 2400 frames for the 50 ms LiveEngine stream):
  no hidden resizing.
- No PortAudio status flags were raised in any sink (`{}`).
- `cable_out`/`monitor_out` interval distribution is bimodal: most callbacks
  are ~20.8 ms, a minority ~30–33 ms (consistent with one 10 ms WASAPI engine
  period late), balanced by near-zero intervals that occur back-to-back (min
  0.16 ms; typically priming at stream start). No missed callbacks.
- Underrun counter delta 0 on all sinks; insufficient callbacks are counted as
  `idle_callbacks` when no request is active (correct idle semantics).
- `incoming_out`: the production stream cannot open on this endpoint because
  `_ensure_incoming_playback` opens only at `lc.SR_TTS` = 24000 Hz and the Nari
  rejects it. The diagnostic 48 kHz row runs the same callback on a real stream
  and is **not** a production route.

**Status: PASS** for `cable_out`, `monitor_out`, `playback_out`;
**NOT APPLICABLE** for `incoming_out` (production open path cannot run on this
device; evidence D-RT-1).

## 7. Offset tables

Controlled PCM pushed through the real `MicBridge` into `cable_out`, captured
from `CABLE Output` and compared sample-by-sample with what the ledger says was
consumed. Each request had a unique amplitude band so segments are
distinguishable. Tolerance 1e-4, correlation > 0.999, length delta ≤ 1.

| Scenario | Status | Captured / expected | Correlation | Max abs error | Extra |
|---|---|---|---|---|---|
| `enqueue_does_not_play` | PASS | 800 / 800 | 0.999989 | 3.8e-06 | stream paused: played 0 ms, consumed 0, buffered 800 after push |
| `single_push_complete` | PASS | 4800 / 4800 | 0.9999997 | 3.7e-06 | consumed monotonic; balance OK; played 100.0 ms at 48 kHz |
| `multiple_requests_one_callback` | PASS | 1200 / 1200 | 0.9999999999 | 3.7e-06 | 3 requests first taken in callback #40; 300/500/400 exact |
| `sequential_requests` | PASS | 3500 / 3500 | 0.9999999998 | 3.7e-06 | distinct playback start times |
| `cancel_after_partial` | PASS | 1024 / 1024 | 0.999993 | 3.7e-06 | consumed 1024, discarded 8576, balance OK |
| `cancel_before_partial` | PASS | 0 / 0 | n/a | n/a | consumed 0, discarded 4000, played 0 |
| `legacy_unattributed` | PASS | 1200 / 1200 | 0.999995 | 3.7e-06 | only new id is `unattributed`, no random ids |
| `full_queue_consumption` | PASS | 2400 / 2400 | 0.999999 | 3.7e-06 | buffered 0, completed |

Invariants over all 11 records: `pushed = consumed + buffered + dropped +
discarded` for every record; `last_played_offset == consumed`; consumed
monotonic; `unattributed_samples = 0`; `metadata_mismatches = 0`; pending 0 at
end.

**Status: PASS.**

## 8. Underrun per sink

Real streams: `cable_out` + `monitor_out` (MicBridge) and `playback_out`
(LiveEngine fallback). Load was generated and measured: CPU 84–99 % (12 spin
processes), GPU 98–99 % (torch matmul on the RTX 5080). "Idle" counts callbacks
without an active request; only callbacks with an active request and
insufficient data count as underruns.

| Scenario | Sink | Underruns | Starved ms | Series | Max series | Idle | Status |
|---|---|---|---|---|---|---|---|
| idle | cable | 0 | 0 | 0 | 0 | 145 | PASS |
| idle | monitor | 0 | 0 | 0 | 0 | 146 | PASS |
| normal_one | cable | 0 | 0 | 0 | 0 | 20 | PASS |
| normal_one | monitor | 0 | 0 | 0 | 0 | 20 | PASS |
| normal_several | cable | 0 | 0 | 0 | 0 | 14 | PASS |
| normal_several | monitor | 0 | 0 | 0 | 0 | 14 | PASS |
| normal_long (5 s, 2× feed) | cable | 0 | 0 | 0 | 0 | 0 | PASS |
| normal_long | monitor | 0 | 0 | 0 | 0 | 0 | PASS |
| streaming_small_uneven | cable | 154 | 1591.4 | 41 | 12 | 0 | MEASURED |
| streaming_small_uneven | monitor | 155 | 1570.1 | 29 | 18 | 1 | MEASURED |
| streaming_stop_resume | cable | 20 | 412.0 | 6 | 8 | 0 | MEASURED |
| streaming_stop_resume | monitor | 19 | 390.7 | 1 | 19 | 0 | MEASURED |
| load_cpu (84–91 %) | cable | 0 | 0 | 0 | 0 | 0 | MEASURED |
| load_cpu | monitor | 0 | 0 | 0 | 0 | 0 | MEASURED |
| load_gpu (99 %) | cable | 0 | 0 | 0 | 0 | 0 | MEASURED |
| load_gpu | monitor | 0 | 0 | 0 | 0 | 0 | MEASURED |
| load_cpu_gpu_both_outputs (90 % / 98 %) | cable | 0 | 0 | 0 | 0 | 0 | MEASURED |
| load_cpu_gpu_both_outputs | monitor | 0 | 0 | 0 | 0 | 0 | MEASURED |
| recovery | cable | 0 | 0 | 0 | 0 | 0 | PASS |
| recovery | monitor | 0 | 0 | 0 | 0 | 0 | PASS |
| p_idle | playback | 0 | 0 | 0 | 0 | 39 | PASS |
| p_normal_one | playback | 0 | 0 | 0 | 0 | 9 | PASS |
| p_streaming_small_uneven | playback | 40 | 528.1 | 18 | 5 | 0 | MEASURED |
| p_load_cpu (85 %) | playback | 0 | 0 | 0 | 0 | 0 | MEASURED |
| p_recovery | playback | 0 | 0 | 0 | 0 | 0 | PASS |

- Idle is not a false underrun: starved callbacks in idle are counted as
  `idle_callbacks` (145–146 / 39), underruns stay 0.
- Positive control: a deliberate ~400 ms pause after 100 ms of audio produced
  19–20 underruns in one series up to 19 callbacks (≈ 390–412 ms starved),
  matching the pause. The counter does detect real starvation.
- Small uneven chunks (5–15 ms with 0–25 ms gaps) starve frequently
  (max series 12–19 ≈ 256–405 ms) even without external load: the queue is
  shorter than one 21.3 ms block. This is the expected "TTS jitter" failure
  mode, not a false positive.
- Under measured CPU (84–99 %) and GPU (98–99 %) load with a continuous 2×
  feed, no sink underran. Recovery after load: 0 underruns.
- `incoming_out` production sink could not be exercised (D-RT-1).

**Status: PASS** (idle/no-false-underrun, positive control, load, recovery).
Run-to-run counts for the jitter scenarios vary (scheduling); values above are
from the final run `B:\...\raw\underrun.json`.

## 9. T6/T7 (loopback-confirmed)

Fixed correlation threshold 0.80, decided before the runs. Two modes, 10 runs
each. T7 is loopback-confirmed, **not** heard.

| Mode | Route | Runs | Measured | T7−T6 P50 | P90 | Min–max | Std | Missing samples | Underruns |
|---|---|---|---|---|---|---|---|---|---|
| cable | MicBridge → VB-CABLE Input → CABLE Output → sounddevice capture | 10 | 10 | **96.2 ms** | 105.9 ms | 83.5–114.0 ms | 8.5 ms | 0 | 10 |
| monitor | MicBridge incoming → headphones → endpoint loopback | 10 | 10 | **28.1 ms** | 34.8 ms | 18.1–36.2 ms | 6.8 ms | 0 | 10 |

- Cable correlations: whole signal **1.000000** in all 10 runs (first-fragment
  1.0 too). Monitor correlations: whole 0.942–0.951, first fragment
  0.986–0.993 (endpoint loopback does a format/resample step).
- T5−T0 ≈ 0.03–0.07 ms (push itself); T6−T5 in cable mode 5–21 ms (first
  callback that took samples).
- T7−T6 is route latency: VB-CABLE plus WASAPI output and capture buffering in
  cable mode; the headphone endpoint loopback is shorter. Route instability
  across runs: std 8.5 ms (cable) / 6.8 ms (monitor).
- First fragment vs whole signal: both above threshold in every measured run;
  the report keeps the whole-signal value as T7 and the fragment value as a
  cross-check.
- Not comparable to the Stage 1 G16 numbers (different route/measurement and
  that T7 was marked PARTIAL).

**Status: PASS** for T6/T7 measurement (20/20 runs measured).
**Audible start through headphones remains UNVERIFIED** — no independent
acoustic measurement was made, and T7 must not be reported as "the user heard
it".

## 10. Lifecycle and device reopen/recovery

Real streams, real devices. `MEASURED` = observed behaviour recorded; where a
documented limitation appears it is named, not hidden.

| Scenario | Result | Status |
|---|---|---|
| seq reuse after completion | `terminal_state` stays `completed` from the first lifecycle while pushed 2000→3000 and consumed 2000→3000; balance OK | MEASURED (documented limitation) |
| seq reuse after cancel | terminal `cancelled` (`clear_stream`); discarded 1976 at cancel; re-push 1000 more consumed; balance OK; discarded never becomes played | MEASURED |
| simultaneous opposite directions | `out-sim` only on cable; `in-sim` only on monitor; monitor sees both; 2000/1500 consumed exactly | PASS |
| re-push after cancel before first push | record created as cancelled, then played 21.3 ms (1024 samples); balance OK | MEASURED |
| late chunk after terminal state | terminal stays `completed`; pushed 1000→1500, consumed 1500; balance OK | MEASURED |
| monitor device change (28 → 29) | queued request cancelled, discarded 2604, queue pending 0, new stream 48 kHz, no monitor error | MEASURED |
| monitor close/reopen | closed, reopened at 48 kHz | PASS |
| monitor at another real rate (MME 44.1 kHz) | 4052 samples consumed at 44100 → played_ms 91.882 vs expected 91.882 | PASS |
| legacy monitor call without request_id | only new id `unattributed`, no random ids | PASS |

Device reopen/recovery:

| Scenario | Result | Status |
|---|---|---|
| stop → close → reopen → play | request lost at stop stays lost (`cancelled`, consumed 1024 + discarded 976 = pushed 2000); new request fully played | PASS |
| temporary unavailability | exclusive WASAPI lock acquired; `MicBridge.start()` failed with `PortAudioError -9996 Invalid device`; after release it reopened and played 1500 samples | PASS |
| `ensure_alive()` on dead output | stream reopened, 1500 samples played | PASS |
| `ensure_alive()` on dead monitor | monitor reopened, 1024 samples consumed | PASS |

Events, unavailable interval (0.518 s), queue leftovers (0) and metrics
before/after are in `B:\...\raw\reopen.json`.

**Status: PASS** (behaviour is as documented; stale `terminal_state` on seq
reuse is a known limitation of step 1, not a new defect).

## 11. Soak (30 minutes)

Continuous synthetic soak: short (0.1–0.4 s) and long (2–5 s) requests,
alternating outgoing (`push_pcm` → cable + monitor) and incoming
(`push_incoming_pcm` → monitor), pauses, per-minute snapshots, RSS. Only
synthetic low-volume tones (amplitude 0.02) were used; no user speech or stored
translation content.

| Property | Result |
|---|---|
| Duration | 1801.2 s (30 min), 29 per-minute snapshots |
| Callbacks | 84 424 per sink |
| Frames needed / filled | 86 450 176 / 86 222 656 (cable), 86 309 981 (monitor) |
| **Underruns / starved frames / max consecutive** | **0 / 0 / 0 on both sinks** |
| Insufficient callbacks | 224 cable, 138 monitor — all idle (no active request) |
| Queue depth | bounded 0.93–1.39 M samples per sink (20–29 s at 48 kHz); the 30 s cap was reached, so drops occurred and were accounted |
| Balance per request | all records: pushed = consumed + buffered + dropped + discarded |
| `played_ms` vs consumed × 1000 / rate | consistent for all records |
| Duplicate request ids within a sink | 0 |
| Incoming requests on cable | 0 |
| Unattributed during run / metadata mismatches | 0 / 0 |
| Unattributed at teardown (`stop()` race) | 5120 samples (D-RT-2) |
| Callback exec P99 | 0.13–0.14 ms cable, 0.11–0.13 ms monitor — stable over 30 min |
| RSS | 62.4 MB → 133.6 MB; the product record table grew to 1505 records (D-RT-3), the rest is the harness's own per-callback lists |

No underrun occurred in 30 minutes on either sink. The queue stayed at its cap
because the synthetic feeder intentionally ran slightly faster than real time;
this exercised the drop path, and the per-request balance held. The one real
issue observed is record accumulation after drops (D-RT-3), which is a
metrics-memory matter, not audio.

**Status: PASS** for underrun/accounting/attribution stability; record growth
documented as D-RT-3 (not fixed).

## 12. Instrumentation impact

Same production `MicBridge._out_callback`, same real WASAPI stream and the same
fed PCM; only the metrics object was switched between the real `PlaybackMetrics`
and a no-op control (diagnostic control only — production always collects).
Callback execution time in ms:

| Collection | P50 | P90 | P95 | P99 | Max |
|---|---|---|---|---|---|
| on | 0.0363 | 0.0535 | 0.0730 | 0.1261 | 0.3069 |
| off | 0.0336 | 0.0490 | 0.0653 | 0.1221 | 0.2327 |
| delta | **+0.0027** | +0.0045 | +0.0077 | +0.0040 | +0.0742 |

The on/off difference is ≈ 3 µs at P50 and ≈ 4 µs at P99 against a 21.3 ms
block (≈ 0.02 % of the block). PortAudio scheduling noise dominates. No
optimization was attempted here.

**Status: PASS** (overhead below measurement noise; limit: this isolates the
callback cost, not end-to-end CPU of diagnostics emission from the GUI thread).

## 13. Defects

Production defects found are documented, **not fixed** (no approval was given):

- **D-RT-1 (pre-existing, production):** `LiveEngine._ensure_incoming_playback`
  opens the incoming fallback output at `lc.SR_TTS` = 24000 Hz only. The Razer
  Nari WASAPI endpoint rejects 24000 (and 44100) and accepts only 48000, so the
  fallback `incoming_out` stream never opens on this hardware and incoming
  fallback playback is silent. Incoming audio through `MicBridge` monitor works.
  Evidence: `incoming_out` has 0 callbacks; direct open test fails with
  `-9997 Invalid sample rate`; the same callback measured 122 callbacks on a
  real 48 kHz diagnostic stream. Not caused by the Stage 3 instrumentation.
- **D-RT-2 (edge, instrumentation):** `MicBridge.stop()` cancels request
  metadata before stopping the stream. An in-flight callback can consume PCM
  after the metadata is gone, counted as `unattributed` (1024 samples in the
  1-minute smoke, 5120 in the 30-minute soak) with `played_ms` not incremented.
  It is a teardown accounting edge, not a played-offset error during playback.
- **D-RT-3 (instrumentation, metrics memory):** a finished request whose tail
  is dropped (`note_drop`) never becomes terminal, because completion is only
  evaluated in `note_take`. Such records stay `active` and are never pruned
  (`_prune` removes only terminal records), so the record table grows without
  bound when the queue overflows for a long time. Evidence: direct check
  (push 100 → finish → drop 100 gives terminal `active`, buffered 0) and the
  30-minute soak (records 84 → 1505 at ≈ 50/min; the prune cap is 256 terminal
  records per sink). No audio effect; metrics memory only.
- Known limitations (documented in step 1, reproduced here, not defects):
  `terminal_state` from the first lifecycle persists on seq reuse; `played_ms`
  for samples queued before a monitor rate change uses the new rate.

No defect in the played-offset, attribution, balance or underrun accounting was
found during playback.

**Status: FAIL-0 for the instrumentation during playback; three documented
issues above (one pre-existing production, two instrumentation edges).**

## 14. Limits

- T7 is loopback-detected, not audible. No independent acoustic measurement;
  "the user heard it through headphones" is **UNVERIFIED**.
- T7−T6 depends on capture buffering and the endpoint; it is a route-latency
  estimate, not a model or TTS latency.
- Monitor-mode correlation is ~0.95 because the WASAPI endpoint loopback does a
  format conversion; cable-mode correlation is 1.0.
- One machine, one audio stack, WASAPI shared mode. Exclusive mode, other
  devices/drivers and USB re-plugging were not covered.
- Load was generated locally (CPU spin + torch matmul); it is not a game.
- Soak ran 30 minutes, not 60.
- `incoming_out` production sink could not be exercised on this device
  (D-RT-1).
- Only the harness and docs are committed; raw JSON stays on B:.

## 15. Verdict

| Item | Status |
|---|---|
| Environment recorded | PASS |
| WASAPI cadence (cable/monitor/playback) | PASS |
| WASAPI cadence (`incoming_out`) | NOT APPLICABLE (D-RT-1) |
| Played samples/offsets and invariants | PASS |
| Underrun idle/normal/load/recovery (cable, monitor, playback) | PASS |
| T6/T7 (cable and monitor loopback) | PASS (measurement); audible start UNVERIFIED |
| Lifecycle (seq reuse, cancel, re-push, legacy) | PASS with documented limitations |
| Device reopen/recovery | PASS |
| 30-minute soak | PASS (0 underruns; D-RT-3 record growth documented) |
| Instrumentation overhead | PASS (≈ 3–8 µs, below noise) |
| Production playback behaviour unchanged | PASS (no `app/` change in this branch) |

Stage 3 is **not complete**: step 2 validated the step-1 instrumentation on this
machine, but the scheduler, adaptive buffer and single playback owner are still
not implemented. Stage 1 stays `IN PROGRESS`, Stage 2 stays `REVIEW`.

Next step: run the same harness on a device that supports 24 kHz to close
`incoming_out`, measure `playback_out` under load, and decide (owner) whether
D-RT-1 is fixed in the fallback open path before starting the scheduler work.
