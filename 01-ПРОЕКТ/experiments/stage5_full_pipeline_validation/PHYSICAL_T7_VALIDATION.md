# PHYSICAL_T7_VALIDATION - Direction B

Harness: `stage5_t7_route.py`. Raw: `B:\...\raw\physical_t7_route.json`.
Threshold unchanged: **0.8** normalised waveform correlation (Stage 3.1/4),
never tuned to pass. T6 is never substituted for T7.

## 1. Device configuration checked

Enumerated through PortAudio (engine interpreter, 48 kHz WASAPI shared where
available): fifine microphone (measurement input, default input), Razer Nari
Ultimate headset (default output), VB-Audio CABLE Input/Output, Realtek USB
Audio, NVIDIA HDMI. The product path uses CABLE for outgoing delivery and the
headset for incoming monitoring. Sample format is float32 mono on the
measurement streams; the CABLE loopback runs at 48 kHz and the physical
outputs were opened at 48 kHz (or their native default when refused).

## 2. Protocol

1. Positive control: chirp on `CABLE Input` recorded from `CABLE Output`
   (digital loopback) - proves the measurement itself.
2. Each physical output: 0.5 s hanning chirp 300 -> 3000 Hz at full scale,
   recorded by the fifine microphone (0.8 s window). Normalised
   cross-correlation over all lags.
3. A device that shows any signal (>= 0.3) gets 5 repeats; a route is accepted
   only at >= 0.8 on >= 4/5.

## 3. Results

| Route | Correlation | Verdict |
|---|---|---|
| Positive control CABLE -> CABLE | **1.0000** (lag ~330 ms, x2) | measurement works |
| Realtek USB speakers (MME) -> fifine | **0.391-0.409** (5 runs, lag 607-634 ms) | heard weakly, **below 0.8** |
| Razer Nari Chat (DirectSound) -> fifine | 0.0106 | not heard |
| 26 other physical outputs -> fifine | <= 0.0071 | not heard |

28 physical output endpoints probed, **0 accepted**; 8 could not be opened at
all (exclusive/WDM-KS devices). The speakers route is consistently detected
(~0.4, stable across 5 runs) so the microphone and the measurement are not
blind - the acoustic coupling is simply too weak for an accepted route.

## 4. T7

**T7 = UNVERIFIED.** No physical route reaches the accepted threshold, so no
T0->T7 or endpoint->T7 number exists. What is recorded instead:

- digital signal before the device: CABLE route characteristic (lag ~330 ms);
- signal received by the capture device: <= 0.409 correlation;
- timestamps/delay/level: per run in the raw JSON (`lag_ms`, `mic_rms`);
- losses/underrun: see `AUDIO_PREROLL_UNDERRUN.md`.

The game path (CABLE -> RedM -> headset -> room -> mic) cannot be exercised
without the game running, and the headset is acoustically near-silent to this
microphone. Cause of the low correlation: acoustic coupling, not device
selection, resampling or channel errors - the digital control is perfect and
one physical route is weakly but repeatably heard.

## 5. What would settle it

A wired low-latency output with an audible speaker (or a loopback-capable
capture device with a proven acoustic path). Owner hardware decision R-07.
