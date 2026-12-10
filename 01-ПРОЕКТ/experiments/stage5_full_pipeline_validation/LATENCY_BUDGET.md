# LATENCY_BUDGET - Direction C (full budget)

Sources: `stage5_vad.py`, `stage5_asr_mt.py`, `stage5_playback.py`, composed by
`stage5_latency.py`. Raw: `B:\...\raw\latency_budget.json`, `vad_endpoint.json`,
`asr_mt_e2e.json`, `playback_preroll.json`.

Stage semantics (unchanged): T0 capture start, T1 speech detected, T2 VAD
endpoint, T3 ASR start, T4 ASR result, T5 MT result, T6 first ZONOS audio
fragment, T7 first confirmed physical output.

## Per bucket (P50 of each stage, ms)

| Stage | short | medium | long | Source |
|---|---|---|---|---|
| T0 -> T1 speech detected | 275 | 275 | 275 | VAD, product code (P50 over 12 runs) |
| T1 -> T2 endpoint (after speech end) | 770 | 650 | 690 | VAD, product code |
| T2 -> T3 ASR start | ~0 | ~0 | ~0 | engine dispatch, not separately instrumented |
| T3 -> T4 ASR | 199.8 | 216.1 | 303.3 | faster-whisper large-v3-turbo, CUDA fp16 |
| T4 -> T5 MT | 119.3 | 130.1 | 375.4 | opus-mt-ru-es, CPU |
| T5 -> T6 first ZONOS chunk | 212.4 | 212.4 | 212.4 | prefix TTFA, Stage 5 playback run (short phrases) |
| **end of speech -> T6 (DERIVED)** | **1 301.5** | **1 208.6** | **1 581.1** | sum of the measured stages |
| T6 -> device first take | 538.7 | 538.7 | 538.7 | at 250 ms pre-roll |
| T6 -> T7 | UNVERIFIED | UNVERIFIED | UNVERIFIED | no accepted acoustic route |

Distribution of the measured pieces: ASR P50/P90/P95 = 216/303/326 ms; MT =
139/375/454; ASR+MT sequential = 361/673/787; VAD endpoint = 670 (P90 ~750);
TTS prefix TTFA = 212/538 (Stage 4 per-bucket P50: short 193, medium 285,
long 524 ms - the Stage 5 run covers short phrases only).

## Targets

| Target | Result | Status |
|---|---|---|
| T0 -> T6 ~300 ms (research) | >= 1 200 ms DERIVED | **NOT MET** - VAD endpoint alone is 670 ms |
| full-path P90 <= 500 ms | cannot be reached with the current stages | **NOT MET**, and **cannot be declared without T7** |
| T7 real value | no accepted route | **UNVERIFIED** |

## Phrase length

ASR and MT grow with phrase length (ASR 200 -> 303 ms, MT 119 -> 375 ms P50
short -> long; TTFA 193 -> 524 ms per Stage 4). Total end-of-speech -> T6 grows
from ~1.2 s to ~1.6 s P50 before any playback delay.

## Cold vs warm

- ASR: first CUDA run after load 15.0 s (kernel capture), warm 180-350 ms.
- ZONOS: first request after reload 10.8-12.0 s, warm prefix TTFA 285 ms
  (Stage 4, rotated order).
- MT: weights load in seconds (CPU); per-request time above is warm.

## Why this is not a single-process E2E

This stand has no interpreter with ASR+MT+ZONOS together (engine venv has no
`zonos3`/Silero; zonos venv has no `faster_whisper`/`sentencepiece`). ASR/MT were
measured in the engine interpreter and TTS/playback in the zonos interpreter,
so the sum is **DERIVED from measured stages**, not one-process E2E. T7 is never
substituted by T6.
