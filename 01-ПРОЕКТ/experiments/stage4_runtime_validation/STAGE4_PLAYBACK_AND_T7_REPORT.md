# STAGE4_PLAYBACK_AND_T7_REPORT

Real playback path: device callback accounting (T6), underrun behaviour,
cancel during playback, and the physical T7 question. T6 is never reported as
T7.

- Branch: `integration/stage4-runtime-validation-2026-12-10`, base `bf4ac2f`
- Playback harness: `experiments/stage4_runtime_validation/stage4_playback.py`
  (real PortAudio `OutputStream`, bounded PCM queue, callback-only accounting;
  it is a bench instrument, not a second production playback owner)
- Route validation: `experiments/stage4_runtime_validation/acoustic_route.py`
- Raw: `B:\Auraloom-Stage4-Runtime-2026-12-10\raw\playback.json`,
  `acoustic_route.json`

## 1. T6 on the real device

Device: `CABLE Input (VB-Audio Virtual Cable)` (WASAPI shared). T5 = first
chunk pushed into the bounded queue; T6 = first frames actually taken by the
PortAudio callback.

| Request | chunks | frames | T6 first take (ms after T5/T0) | consumed frames | underruns |
|---|---|---|---|---|---|
| out-0 | 5 | 85 260 | 189,93 | 85 260 | 31 |
| out-1 | 5 | 79 380 | 217,73 | 79 380 | 33 |
| out-2 | 6 | 114 660 | 255,61 | 114 660 | 31 |
| out-3 | 7 | 144 060 | 338,08 | 144 060 | 37 |
| out-4 | 7 | 152 880 | 295,84 | 152 880 | 33 |

- T0/T5 -> T6: **P50 255,61 ms, P90 321,18 ms** (n=5; min 189,93, max 338,08).
- Every pushed frame was consumed (no loss, no duplicates by construction of
  the single-consumer queue); dropped frames 0.
- **Underruns are real**: 165 over the five requests. The device clock
  consumes faster than the LM+codec produces during the first chunks (ramp
  1,2,4,8,15 frames). Without pre-roll the sink starves. This is exactly the
  case the Wave 2 `ChunkPolicy.start_threshold_ms` (150 ms default, 167 ms
  measured adaptive pre-roll in Stage 1) exists for; the fix belongs to the
  buffer phase (M-05), not to a rewrite of playback here.

## 2. Cancel during playback

- Cancel after the first chunk: the old request's stream raised
  `RequestCancelled`, the generation thread joined, and the next stream
  delivered its own chunks (3 seen) with its own `seq` starting at 0.
- The old request had already pushed 1 470 frames into the sink; those played
  out (played samples are never rolled back), the rest was never queued.
- No stale chunk of the cancelled request appeared in the new stream.

## 3. Physical T7 - UNVERIFIED

Measurement method: a 0.8 s chirp (300 -> 2500 Hz) is written to one output
stream while the fifine microphone records; the recorded signal is correlated
with the chirp over all lags.

| Route | Correlation | Threshold 0.8 | Verdict |
|---|---|---|---|
| Positive control: CABLE Input -> CABLE Output (digital loopback) | **1,0000** | pass | the measurement itself works |
| Razer Nari output -> fifine mic | 0,0054 | fail | not heard |
| LG ULTRAGEAR (HDMI) -> fifine mic | -0,0050 | fail | not heard |
| 13 other physical outputs -> fifine mic | ≤ 0,0055 | fail | not heard |

The fifine microphone hears none of the physical outputs above the noise
floor, while the same measurement recovers the digital loopback perfectly.
This matches the known acoustic limitation recorded in the project (R-07:
the headset is acoustically silent to every available microphone; the only
previously audible route was a Station Max speaker that is not connected
here). Therefore:

**T7 = UNVERIFIED on this stand.** T0->T7 and endpoint->T7 are NOT reported,
and T6 is never substituted for them. The measured CABLE route latency
(loopback lag ~330 ms at 48 kHz, WASAPI shared) is recorded only as a route
characteristic, not as T7.

## 4. Limits

- n=2 T6 trials in this run; more are in `STAGE4_LATENCY_BENCHMARK.md`.
- The underrun count is a property of "no pre-roll" and must be re-measured
  when M-05 adaptive buffering lands.
- The owner's Razer Nari cannot be validated with a microphone; T7 on it stays
  unverified until a wired low-latency output + proven acoustic route exists
  (owner hardware decision, R-07).
