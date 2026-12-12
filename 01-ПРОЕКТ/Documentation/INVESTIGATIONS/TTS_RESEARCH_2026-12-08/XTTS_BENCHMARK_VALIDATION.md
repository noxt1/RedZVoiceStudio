# XTTS Benchmark Validation — Auraloom historical numbers

- **Date:** 2026-12-08
- **Repository:** `C:\Users\cyril\Downloads\123\redz_mx_soundboard`
- **Git state verified:** branch `perf/latency-diagnosis-2026-12-07`, HEAD `8e63854f3bb6680e7de18c170a5de032fdb9eb90` (matches the state recorded in `XTTS_HISTORICAL_PERFORMANCE_AUDIT.md`).
- **Mode:** read-only. No downloads, no weights, no production changes. Only this report was written.
- **Sources read:** `AGENTS.md`; `XTTS_HISTORICAL_PERFORMANCE_AUDIT.md`; `01-ПРОЕКТ/Documentation/INVESTIGATIONS/TTS_BENCHMARK_2026-11-24.md`; `01-ПРОЕКТ/Documentation/AI_HANDOFF.md` §E/§G/§H; `01-ПРОЕКТ/Documentation/TTS_ENGINES.md` §6; `01-ПРОЕКТ/Documentation/PRODUCT_SPECIFICATION.md` §9; `02-АРХИВ/research/ОТЧЁТ-ЖИВОЙ-ПЕРЕВОД.md`; `01-ПРОЕКТ/tools/bench_swap_latency.py`; `01-ПРОЕКТ/tools/tts_backends.py` (XttsBackend).

## 1. Metric separation (important)

These are different things and must not be conflated:

- **Model TTFA** — synthesis start → first decoded audio chunk from `inference_stream`.
- **First-chunk-ready** — the chunk has crossed the engine IPC and is available to the client.
- **Playback-start** — the first sample is actually handed to / rendered by the audio device.
- **End-to-end** — from end of source speech (PTT release) through ASR, MT, TTS and IPC to first audio.
- **RTF** — full synthesis time ÷ produced audio duration.
- **Sustained speed** — whether generation stays ahead of playback over a whole phrase.

**180–190 ms is a model-side first-chunk figure. It is NOT Auraloom end-to-end latency.** Nothing in the repository measured audio-device or playback latency, so the 180–190 ms number covers only the first of the five stages above.

## 2. Required table

| Metric | Historical value | Methodology confirmed | Confidence |
|---|---|---|---|
| Model TTFA (XTTS direct backend, first decoded chunk) | 186 / 182 / 191 ms (8 / 26 / 67 words) | **Partial** — value is in the committed benchmark report; timer placement in the benchmark harness cannot be inspected (`out/tts_bench.py` was gitignored and is gone) | Medium |
| First chunk at IPC client | 153 ms | **Partial** — §7 documents a client-side event; measured IPC overhead 1–2 ms; raw log gone | Medium |
| Playback start (first audible sample) | **NOT MEASURED** | **No** — no audio-device timing exists anywhere in the repo | NOT CONFIRMED (never measured) |
| End-to-end from end of source speech (PTT, warm engine) | 349–425 ms | **Partial / disputed** — `AI_HANDOFF` §H cites `bench_swap_latency.py`, which measures PCM-in → ASR → MT → TTS → first IPC chunk. The 2026-11-11 report gives TTS alone 340–420 ms and 520–800 ms total with ASR. No raw log survives to reconcile them | Low |
| End-to-end incl. ASR (2026-11-11 build) | ~520–800 ms | **Partial** — archived research report, different build, raw logs gone | Low–Medium |
| RTF | 0.42 / 0.42 / 0.47 | **Partial** — synthesis median ÷ produced audio, warmed, 3 runs; same missing raw data | Medium |
| Sustained speed | RTF < 1; streaming RTF 0.40–0.55 in the 2026-11-11 report | **Partial** | Medium–Low |

## 3. Per-metric parameter record

### 3.1 Model TTFA 180–190 ms and RTF 0.42–0.47 (`TTS_BENCHMARK_2026-11-24` §4.1)

| Field | Value | Status |
|---|---|---|
| Model / version | XTTS-v2, HF `tts-hub/XTTS-v2`; Coqui `TTS` 0.28.0; torch 2.11.0+cu128; transformers 4.57.3; Python 3.12.9 | Documented |
| Synthesis mode | `inference_stream`; `stream_chunk_size=10`, `overlap_wav_len=2048` (XttsBackend hard-codes 10); first chunk ≈ 0.25 s audio | Code-verified at HEAD; not stated in the benchmark doc |
| Input text / duration | Spanish; 8 / 26 / 67 words → 3.20 / 7.94 / 24.84 s audio; `temperature=0.7`, `top_p=0.9` | Documented |
| Voice cloning | ON — reference `workspace/reference.wav`, 44.1 kHz mono, 48.94 s in that session | Documented |
| Speaker conditioning precomputed | Yes — latents computed once at load and cached (1.37 s first, 0.03 s reuse). Warm-up 1.37 s preceded the 3 runs | Code-verified; benchmark doc does not explicitly state the cache was reused during runs |
| Warm-up | Yes, one discarded warm-up synthesis, then 3 runs per text | Documented |
| Hardware | RTX 5080 16 GB (16 303 MiB), driver 621.24, 31 GB RAM, Windows | Documented |
| Precision | fp32 (no autocast/half in the XTTS path) | Inferred from code; not stated in the benchmark |
| How first chunk was measured | Timer around the first yielded chunk after `chunk.detach().cpu().numpy()` in `XttsBackend.stream` at HEAD | Code-verified at HEAD; the actual harness is missing → exact instrumentation NOT CONFIRMED |
| Audio-device latency included | **No** | Confirmed by absence anywhere in the measurement path |
| Time from end of source speech included | **No** — synthesis-only, text input | Confirmed |

RTF is the median full synthesis time divided by the produced audio duration. Because RTF < 1, synthesis outran playback for all three texts; that is a throughput statement, not a latency statement.

### 3.2 Live path 349–425 ms (`AI_HANDOFF` §H)

| Field | Value | Status |
|---|---|---|
| Model / version | XTTS-v2 on the same RTX 5080 machine | Documented |
| Synthesis mode | `inference_stream` via the live engine | Documented |
| Input | Real recordings from `workspace/voice_samples` (first 4 WAVs in `bench_swap_latency.py`) | Code-verified |
| Voice cloning / conditioning | ON; cached after engine READY | Code-verified |
| Warm-up | Warm engine (models loaded and warmed) | Documented |
| Precision | fp32 | Inferred |
| Measurement | `t0` at `translate_pcm()` → first `chunk` event at IPC client: ASR + MT + TTS + IPC | Code-verified in `bench_swap_latency.py` |
| Audio-device latency included | **No** | Confirmed |
| Time from end of source speech included | **Yes** for a recorded utterance (audio submitted after speech); **No** for mic capture / VAD | Partially |

Conflict: the 2026-11-11 report lists XTTS first sound at 340–420 ms and ~520–800 ms total including ASR, while `AI_HANDOFF` attributes 349–425 ms to the PTT path. The numbers cannot be reconciled from surviving evidence; the 349–425 ms range may reflect a different run or a TTS-only figure relabelled as total. Treat it as **NOT CONFIRMED**.

## 4. What cannot be confirmed and why

1. **Timer instrumentation of the 180–190 ms figure.** The harness (`out/tts_bench.py`) and all `out/bench_*.json` / `*.log` artifacts were gitignored and are absent. Only the committed summary report remains.
2. **Whether the benchmark measured model-side or IPC-side first chunk.** The report does not say; the separate IPC test gives 153 ms, which suggests the 180–190 ms is model-side, but this is inference.
3. **Whether conditioning latents were cached during the benchmark runs.** The code caches them, but the benchmark document only mentions a 1.37 s warm-up.
4. **Precision.** fp32 is inferred from the absence of autocast/half in the XTTS code, not from a recorded run setting.
5. **The 349–425 ms provenance.** Contradicts the 340–420 ms TTS-only and 520–800 ms total figures in the 2026-11-11 report; the raw output is gone.
6. **Playback-start and true end-to-end latency.** Never measured: no audio-device timestamps, no loopback capture, no live microphone path.
7. **Any re-measurement.** XTTS-v2 weights are absent from this machine and `ENGINE_IDS` excludes `xtts` at HEAD (`tts_backends.py:177`), so `bench_swap_latency.py` can no longer load XTTS. Re-measuring would require a forbidden download.

## 5. What a clean re-measurement would require

- Same phrases (ES 8/26/67 words), same `reference.wav`, same XTTS-v2 snapshot and `coqui-tts` 0.28.0 / torch 2.11.0+cu128 environment; record reference duration and conditioning time.
- Explicit split: **cold process → model loaded → conditioning cached → after warm-up**, with ≥3 runs each, reporting median and min–max, fp32, chunk 10, overlap 2048.
- Boundary timestamps at every stage: first model chunk, first IPC chunk, bridge enqueue, device callback / first rendered sample.
- **Real playback timestamps** (WASAPI callback or equivalent) plus **loopback capture** at the virtual cable to detect the first audible sample.
- Separate arms: synthesis-only; PTT path from end of speech (ASR+MT included); full path from microphone with VAD.
- Idle GPU and game-load conditions reported separately.
