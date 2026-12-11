# PHYSICAL_T7_RESULTS - Stage 5.1, Direction D

Status: **BLOCKED** (no validated physical route exists in this environment).
T7 is **not measured**. T6 is **not** substituted.

- Date: 2026-12-11
- Branch: `fix/stage5-1-runtime-stabilization-2026-12-11`
- Base: `58b81936b7b923891015b1657578f863d42cb01f`
- Protocol: NPA-1 exists only as a **proposed methodology** in
  `B:\Auraloom-Stage5-NightShift-2026-12-11\NIGHT_PHYSICAL_AUDIO_AUDIT.md` §6.
  It is not an approved standard; nothing below claims it is.

## 1. Definitions (kept separate)

| Term | Meaning | Source |
|---|---|---|
| T5 | first PCM chunk pushed into the playback queue | Stage 4/5 reports |
| T5b | pre-roll threshold reached / playback allowed | Stage 4/5 reports |
| T6 | first frames actually taken by the device callback (host buffer) | Stage 4/5 reports |
| T7 | first **audible** sound at the physical output, measured independently by a microphone/coupler | Stage 1 §C, Stage 4, Stage 5 |

T6 is a digital acceptance event. It can never be evidence for T7.

## 2. What was measured before (evidence, not repeated here)

Stage 5 (`PHYSICAL_T7_VALIDATION.md`, raw
`B:\Auraloom-Stage5-Runtime-2026-12-11\raw\physical_t7_route.json`):

| Route | Correlation | Verdict |
|---|---|---|
| Positive control CABLE Input -> CABLE Output (digital) | 1.0000 | measurement chain works |
| Realtek USB speakers (MME) -> fifine mic | 0.391-0.409 (5 runs, lag 607-634 ms) | heard weakly, below 0.8 |
| Razer Nari Chat (DirectSound) -> fifine | 0.0106 | not heard |
| 26 other physical outputs -> fifine | <= 0.0071 | not heard |
| 8 endpoints (exclusive/WDM-KS) | could not be opened | not measured |

28 physical endpoints probed, **0 accepted**. Stage 3.1 had the only confirmed
acoustic T7 on this machine (Station Max -> fifine: P50 **1448.64 ms**,
P90 1607.19, P95 1625.96, 28 runs, 2 missed detections; the 500 ms target was
NOT MET), and R-07 records that the Nari headset is acoustically silent to
every microphone.

## 3. Why it cannot be measured in this environment

1. **No accepted physical route.** The only audible speaker route (Realtek USB)
   reaches 0.39-0.41 correlation, below the fixed 0.8 acceptance threshold, so
   the detector cannot be called calibrated on it.
2. **The product monitor device (Razer Nari) is acoustically silent** to the
   available microphones (R-07, Stage 3.1). A headset measurement needs a
   coupler/artificial ear, which is not present.
3. **The game path cannot be exercised**: CABLE -> RedM -> headset -> room ->
   mic requires the game running.
4. **Station Max**, the only output ever audible to the fifine, was excluded by
   the Stage 5 harness device filter and is not confirmed connected.
5. No endpoint volume/mute state was changed, and no owner-authorized physical
   run happened in this session.

## 4. Measurement parameters (recorded for the future run)

Device inventory and wiring from Stage 5: fifine microphone (measurement
input), Razer Nari Ultimate (product monitor output), VB-Audio CABLE
Input/Output (digital control), Realtek USB Audio, NVIDIA HDMI. Measurement
streams: float32 mono, 48 kHz WASAPI where available (MME fallback recorded per
route). Chirp: 0.5 s Hanning 300 -> 3000 Hz full scale, 0.8 s capture window.
Threshold: 0.8 normalised waveform correlation, never tuned to pass.

## 5. Statistics

P50/P90/P95, misses and false detections for T7: **not applicable - no T7
sample exists**. Stage 4's T6 P50 255.61 ms on CABLE is a digital figure and is
not reported here as T7. Measurement error for T7: not estimated (no data).

## 6. Reproducible instruction for the device owner (NPA-1)

Follow `NIGHT_PHYSICAL_AUDIO_AUDIT.md` §6 exactly; the short form:

1. **Phase A** - enumerate endpoints, read volume/mute (read-only), record
   which endpoint Auraloom uses for monitor and cable.
2. **Phase B (must pass first)** - digital control with 0/250/500 ms inserted
   delays (+/-15 ms, peak >= 0.90); microphone-side positive control from an
   audible wired speaker (peak >= 0.8, consistent lag) or a spoken/clapped
   stimulus; null distribution (5 s silence, n >= 10, reversed template);
   clock fit (residual p95 <= 5 ms); level sweep.
3. **Phase C** - per physical endpoint, 3 repeated chirps, WASAPI capture,
   band-pass 300-3500 Hz + 25 ms envelope detector, GCC-PHAT delay
   corroboration, save WAV + JSON (device, host API, rate, `stream.latency`,
   volume, RMS, peak, clipping).
4. **Phase D** - only after a route passes: run the real Auraloom incoming (or
   outgoing) path, log T0/T5/T5b/T6, capture the mic continuously, detect the
   audible onset, map capture time to `perf_counter`, T7 = onset - T0; >= 10
   runs, same seed pairs; negative control with TTS muted.
5. **Phase E** - route PROVEN only if B1-B4 pass; T7 MEASURED only with
   >= 8/10 detections and a clean negative control; otherwise UNVERIFIED with
   the exact blocking reason. The headset needs a coupler or an explicit
   owner decision to accept T6 as a ceiling.

Existing harness to start from: `experiments/stage5_full_pipeline_validation/stage5_t7_route.py`
(and the Stage 3.1 detector `experiments/zonos_prefix_streaming/stage3/stage3_1_acoustic.py`).

## 7. Verdict

| Criterion | Status |
|---|---|
| Physical T7 measured | **BLOCKED** |
| T7 method documented | PASS (NPA-1 referenced as proposal, parameters recorded) |
| T6 kept separate / not substituted | PASS |
| Owner decision on T6 ceiling | **NOT TAKEN** - belongs to the owner |
