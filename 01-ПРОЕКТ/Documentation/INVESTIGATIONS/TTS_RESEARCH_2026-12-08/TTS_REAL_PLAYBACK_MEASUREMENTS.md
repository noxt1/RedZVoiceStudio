# TTS Real Playback Measurements

- Date: 2026-12-08
- Repository: `C:\Users\cyril\Downloads\123\redz_mx_soundboard`, branch `perf/latency-diagnosis-2026-12-07`, HEAD `8e63854f3bb6680e7de18c170a5de032fdb9eb90` (verified).
- Test route: the existing **VB-CABLE** devices on this machine (`CABLE Input` for render, its WASAPI loopback for capture). No system audio setting, default device or user configuration was changed: the benchmark opens its own private streams on those devices.
- Artifacts: `results\zonos_upstream_playback.csv`, `results\cosyvoice3_playback.csv`, `scripts\playback_probe.py`, `scripts\measure_route.py`.

## 1. Definitions (strict)

| Term | Meaning | How measured |
|---|---|---|
| buffer ready | the first TTS chunk was pushed into the output queue | timestamp around `Player.write()` |
| route latency | output + loopback capture delay of the CABLE route | cross-correlation of a loopback recording with the exact audio played |
| **playback start** | the first sample rendered by the device | direct per-run loopback correlation where reliable; otherwise **estimated** as buffer-ready + measured route latency, and labelled as an estimate |

Buffer-ready time is **never** called playback start in this document.

## 2. Route latency (the solid measurement)

`measure_route.py` plays a real 6.9 s CosyVoice take in one blocking write on `CABLE Input` and loopback-records it; no queue starvation is possible, and the played signal is known exactly.

| Trial | Estimated delay | Correlation peak |
|---|---|---|
| 1 | 256.0 ms | 0.726 |
| 2 | 267.1 ms | 0.731 |
| 3 | 277.6 ms | 0.731 |

**Route latency: 267 ms median (256-278 ms), consistent peaks ~0.73.** Uncertainty: ±(capture block 10.7 ms + capture buffering ~20-30 ms) ≈ ±40 ms.

## 3. Streaming playback per run

The same loopback method applied while the TTS stream is played chunk-by-chunk gave **inconsistent** estimates: correlation peaks 0.13-0.99 and delays 0.3-6.5 s across runs. Root cause (measured, not guessed): the output queue starved. `Player` counts frames the callback wanted but did not have:

| Engine | Queue starvation (`missing_frames`) | When |
|---|---|---|
| Zonos upstream | 0 in later runs; 27 072-45 504 frames (0.56-0.95 s) in the first runs | at stream start - the first chunk is only 33 ms, so the device starts before enough audio exists |
| CosyVoice 3 | 149 248-294 912 frames (3.1-6.1 s) in every run | throughout - synthesis (RTF ~1-2) is slower than playback |

When the played signal is not continuous, correlating it with the recording smears the delay; those per-run "playback start" values are therefore **rejected as unreliable**, not reported as facts. The PortAudio underflow status flag never fired, so the missing-frame counter is the only honest evidence.

## 4. Playback start (estimated from buffer-ready + the measured route)

`playback start ≈ buffer ready + 267 ms` (route median; ±40 ms). The buffer-ready values are the warm P50/P90 from the benchmark CSVs.

| Engine, condition (same speaker) | Buffer ready P50 | Playback start estimate P50 | Buffer ready P90 | Playback start estimate P90 |
|---|---|---|---|---|
| Zonos, short ES | 228.4 ms | **495 ms** | 238.2 ms | 505 ms |
| Zonos, short RU | 250.6 ms | **518 ms** | 267.2 ms | 534 ms |
| Zonos, long ES | 449.0 ms | **716 ms** | 459.7 ms | 727 ms |
| Zonos, long RU | 587.1 ms | **854 ms** | 646.6 ms | 914 ms |
| CosyVoice, short ES | 3 231.1 ms | **3 498 ms** | 3 496.9 ms | 3 764 ms |
| CosyVoice, short RU | 3 447.9 ms | **3 715 ms** | 4 424.8 ms | 4 692 ms |
| CosyVoice, long ES | 6 037.9 ms | **6 305 ms** | 6 426.2 ms | 6 693 ms |
| CosyVoice, long RU | 5 980.4 ms | **6 247 ms** | 6 064.4 ms | 6 331 ms |

## 5. Findings

1. The CABLE route adds ~267 ms on top of buffer-ready - substantial for a live translator, and it is the same order as the entire Zonos first-chunk time.
2. Without pre-roll, Zonos playback underruns at the start (first chunk 33 ms). A 150-300 ms pre-roll (the design's `start_threshold_ms`) would trade a little latency for no underrun.
3. CosyVoice starves throughout because it cannot synthesize faster than playback in this configuration; underruns are inherent there, not a routing artefact.
4. A direct per-run "playback start" could not be established reliably with this capture chain; a precise number needs WASAPI device timestamps (not exposed through PortAudio/soundcard here).

## 6. NOT MEASURED / UNVERIFIED

- Per-run playback start (only the route latency and the estimate above are supported).
- Underruns on the user's real playback devices (this is the CABLE test route only).
- The capture-side delay is included in the 267 ms, so the estimate overstates playback start by roughly the capture buffering (~20-30 ms).
