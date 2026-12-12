# TTS End-to-End Latency Model

- Date: 2026-12-08
- Repository: `C:\Users\cyril\Downloads\123\redz_mx_soundboard`, branch `perf/latency-diagnosis-2026-12-07`, HEAD `8e63854f3bb6680e7de18c170a5de032fdb9eb90` (verified).
- Rule: only measured values are used. The TTS stage is measured in this pass; ASR/MT/output stages are the repository's previously verified audit numbers (cited). **No ASR or MT model was run in this pass.** No value is invented.

## 1. Stage chain

```
speech_end
  -> asr_start        (segment trim/denoise + IPC to the engine)
  -> asr_complete     (Whisper ASR)
  -> mt_start         (translation model)
  -> mt_complete
  -> tts_start        (queue + TTS gate wait)
  -> tts_first_audio  (first decoded chunk - measured here)
  -> audio_output_start (first sample rendered by the device)
E2E = audio_output_start - speech_end
```

## 2. Per-stage values and provenance

| Stage | Value | Source | Status |
|---|---|---|---|
| speech_end -> asr_start: segment trim/denoise | 7-52 ms | `LATENCY_DIAGNOSIS_RC513_2026-12-07.md` §5 | PREVIOUSLY VERIFIED (repo audit) |
| IPC send (base64+JSON+stdin) | 3-6 ms | same | PREVIOUSLY VERIFIED |
| ASR | 150-478 ms (868 ms once in a live log) | same | PREVIOUSLY VERIFIED |
| MT | 114-201 ms | same | PREVIOUSLY VERIFIED |
| TTS first chunk | measured below | this pass | MEASURED |
| Chunk -> CABLE output | 17-40 ms warm; 124-153 ms first open | repo audit §5 | PREVIOUSLY VERIFIED |
| Real playback start on the CABLE test route | see `TTS_REAL_PLAYBACK_MEASUREMENTS.md` | this pass | MEASURED (route latency calibrated via loopback) |

Non-TTS band used below: 7+3+150+114+17 = **291 ms** (low) to 52+6+478+201+40 = **777 ms** (high). This is a band, not a P50: the audit documents ranges, not percentiles.

## 3. Measured TTS stage (from this pass, warm, same speaker)

| Engine | Condition | First chunk P50 | P90 |
|---|---|---|---|
| Zonos upstream | short | 250.6 ms (ru) / 228.4 ms (es) | 267.2 / 238.2 ms |
| Zonos upstream | long | 587.1 ms (ru) / 449.0 ms (es) | 646.6 / 459.7 ms |
| CosyVoice 3 | short | 3 447.9 ms (ru) / 3 231.1 ms (es) | 4 424.8 / 3 496.9 ms |
| CosyVoice 3 | long | 5 980.4 ms (ru) / 6 037.9 ms (es) | 6 064.4 / 6 426.2 ms |

## 4. E2E result

`E2E = TTS first chunk + [291 .. 777] ms` (ASR/MT/output band).

| Engine, condition | E2E at TTS P50 | E2E at TTS P90 |
|---|---|---|
| Zonos upstream, short RU | **542-1 028 ms** | 558-1 044 ms |
| Zonos upstream, short ES | 519-1 005 ms | 529-1 015 ms |
| Zonos upstream, long RU | **878-1 364 ms** | 938-1 424 ms |
| Zonos upstream, long ES | 740-1 226 ms | 751-1 237 ms |
| CosyVoice 3, short RU | 3 739-4 225 ms | 4 716-5 202 ms |
| CosyVoice 3, short ES | 3 522-4 008 ms | 3 788-4 274 ms |
| CosyVoice 3, long RU | **6 271-6 758 ms** | 6 356-6 842 ms |
| CosyVoice 3, long ES | 6 329-6 815 ms | 6 717-7 204 ms |

## 5. Per-stage contribution (share of E2E)

Using the high end of the non-TTS band and the TTS P50:

| Stage | Zonos short RU | Zonos long RU | CosyVoice short RU | CosyVoice long RU |
|---|---|---|---|---|
| segment + IPC | 58 ms (5.6 %) | 58 ms (4.3 %) | 58 ms (1.4 %) | 58 ms (0.9 %) |
| ASR | 478 ms (46.5 %) | 478 ms (35.1 %) | 478 ms (11.3 %) | 478 ms (7.1 %) |
| MT | 201 ms (19.6 %) | 201 ms (14.7 %) | 201 ms (4.8 %) | 201 ms (3.0 %) |
| TTS first chunk | 250.6 ms (24.4 %) | 587.1 ms (43.1 %) | 3 447.9 ms (81.6 %) | 5 980.4 ms (88.5 %) |
| chunk -> output | 40 ms (3.9 %) | 40 ms (2.9 %) | 40 ms (0.9 %) | 40 ms (0.6 %) |
| **E2E** | **1 028 ms** | **1 364 ms** | **4 225 ms** | **6 758 ms** |

Reading: for Zonos the ASR stage is the largest single contributor on short phrases and TTS on long ones; for CosyVoice the TTS stage dominates everything (82-89 %).

## 6. Caveats

- The ASR/MT numbers come from a different measurement session; they were not re-measured now.
- ASR (GPU) and TTS (GPU) contend in a real run; the TTS numbers above were measured on an otherwise idle GPU. Real E2E will be worse than the sum.
- The band uses min and max of documented ranges, not percentiles; E2E "P50" exists only for the TTS stage.
- Playback start is measured separately; the 17-40 ms output stage above is the repository's bridge figure and may differ from the real device path.
- Mic capture and VAD before `speech_end` are out of scope (E2E starts at end of speech).
