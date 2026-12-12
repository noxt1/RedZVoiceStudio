# ZONOS3-Mini Upstream Streaming Benchmark Results

- Date: 2026-12-08
- Repository: `C:\Users\cyril\Downloads\123\redz_mx_soundboard`, branch `perf/latency-diagnosis-2026-12-07`, HEAD `8e63854f3bb6680e7de18c170a5de032fdb9eb90` (verified with `git rev-parse`).
- Mode: benchmark only. No Auraloom production code was modified; nothing was pushed or merged.
- Artifacts: `B:\Auraloom-TTS-Research-2026-12-08\results\zonos_upstream_{cold,warm}.csv`, `zonos_upstream_summary.json`, `raw_chunks\zonos_upstream\*.csv`, `audio\zonos_upstream\*.wav`.

## 1. Identity (re-verified, not substituted)

| Item | Value |
|---|---|
| Upstream repository | `Zyphra/ZONOS3-Mini`, default branch `main` |
| Commit | `77a3bafdeb2eb2b99d1c15d2bf3339b6062bfc74` (checked out and verified with `git rev-parse HEAD`) |
| Weights | HF `Zyphra/ZONOS3-Mini`, snapshot `2921b8821772b0bd10a04456863d21abf9d2f283` (downloaded 2026-12-08) |
| Weights licence | Apache-2.0 (HF card); code MIT (upstream `LICENSE`) |
| HF port `Zyphra/ZONOS3-Mini-hf` (`e39d30df...`) | **Not used to run this benchmark.** It exists in `B:\Auraloom-Backup-2026-12-06\04-models-hf` and was left untouched. The task requires the upstream implementation, not the port. |

## 2. Environment

| Item | Value |
|---|---|
| OS | Windows (win32) |
| GPU | NVIDIA GeForce RTX 5080, 16 303 MiB, driver 621.47 |
| Python | 3.12.14 (uv-managed, `B:\...\pythons`) |
| torch / torchaudio | 2.9.1+cu128 / 2.9.1+cu128 (CUDA 12.8, sm_120 GPU matmul verified) |
| transformers | 4.57.3 |
| Model package | `zonos3==0.1.0` editable from `src\ZONOS3-Mini\model` |
| Extra runtime deps | descript-audio-codec 1.0.0, zyphra-textnorm 0.3.2, soundfile, lmdb, fastapi, pydantic; `ffmpeg` 9.0.2 (imageio-ffmpeg binary) for reference-audio decoding |
| Precision | float32 (the reference CLI default; `--dtype bf16` is available but was not used for these numbers) |

Not installed: `kernels`, `fusealign-hub`, `pyicu-wheels` (not needed by the reference path); the Mini-SGLang CUDA server stack (`flashinfer`, `tilelang`) is Linux-only and was not attempted.

## 3. Measurement path

`zonos3.reference.synth.synthesize(lm, request, assets=..., on_audio=..., stream=StreamSettings())` - the upstream plain-PyTorch reference with the **real prefix-streaming decoder** (`StreamDecoder` + `PrefixDecoder` + `ISTFTStream`). The request used `stream: true`, `stream_decode: "prefix"`, `speaker_mode: "embedding"`, and the same `ref10.wav` as the CosyVoice benchmark (a second speaker, `asset/zero_shot_prompt.wav`, for the different-speaker condition).

Instrumentation: `StreamDecoder.push` is wrapped to record how many rows had been generated when each audio chunk was emitted; `on_audio` records every chunk's timestamp and size. Per-repeat chunk timelines are in `results\raw_chunks\zonos_upstream\`.

Definitions: **first chunk** = first `on_audio` callback after request start; **TTFA proxy** = time to the first non-empty decoded chunk (the reference emits audio continuously, no separate silence stage); **RTF** = total synthesis time / produced audio duration.

## 4. Early-audio and state-reuse evidence

| Claim | Evidence |
|---|---|
| Audio starts long before generation ends | `rows_at_first_audio = 1` in every run, while a run generates 31-44 rows: the first chunk is emitted after one row, ~2-3 % into generation. |
| First chunk size | 1 470 samples at 44.1 kHz (33 ms) in every run - the early partial-frame decode (`stream_codebooks=1`, scope `first`). |
| Chunk ramp | Source: `prefix_need()` returns 1, 2, 4, 8, 15, 15... frames (`model\src\zonos3\tts\stream.py:61-65`), `StreamSettings(chunk=15, first_chunk=1, hold_back=0)` (`:31-43`). |
| State / KV reuse | LM keeps its in-place cache (`Zonos3MiniCache`: KV for global layers, conv/GDN state for Gated DeltaNet). Codec: `PrefixDecoder` drives a stateful `ISTFTStream`; the module docstring and `_decode` state "nothing is decoded twice" (`stream.py:1-11, 166-181`). At EOS the same stream continues and is flushed (`:155-164`). |
| No re-decode of old audio | `PrefixDecoder.step` decodes only `[emitted, decodable)` and advances `self.emitted` (`stream.py:147-174`). |

## 5. Warm results (10 repeats per condition, 0 errors in 80 runs)

| Condition | First chunk P50 / P90 (ms) | First chunk min-max | Total P50 (ms) | RTF P50 | Audio P50 (s) | Chunk interval P50 (ms) |
|---|---|---|---|---|---|---|
| short es, same speaker | 228.4 / 238.2 | 223.5-241.5 | 1 252.8 | 0.767 | 1.63 | 257.7 |
| short es, diff speaker | 218.9 / 226.9 | 209.8-227.2 | 1 296.3 | 0.739 | 1.73 | 278.1 |
| short ru, same speaker | 250.6 / 267.2 | 246.1-323.4 | 1 417.5 | 0.725 | 2.00 | 250.0 |
| short ru, diff speaker | 237.7 / 243.2 | 231.1-244.9 | 1 369.5 | 0.718 | 1.90 | 271.5 |
| long es, same speaker | 449.0 / 459.7 | 434.5-468.8 | 4 574.7 | 0.516 | 8.80 | 421.2 |
| long es, diff speaker | 446.8 / 475.6 | 423.8-477.8 | 4 124.2 | 0.538 | 7.63 | 426.7 |
| long ru, same speaker | 587.1 / 646.6 | 536.4-688.7 | 4 422.3 | 0.581 | 7.63 | 450.1 |
| long ru, diff speaker | 564.8 / 585.2 | 544.9-602.4 | 3 933.9 | 0.593 | 6.50 | 444.8 |

Warmup (first synthesis after load, discarded): first chunk 16.9-17.2 s, RTF ~12-13. This is the upstream-documented first-call priming of the codec stream and CUDA-graph capture; it is not steady-state latency.

30-minute sustained load (684 sequential requests): **0 errors**, TTFA P50 322 ms, P90 538 ms, min 222 ms, max 677 ms; RAM 9 228 MB; VRAM 4 170 MB allocated / 4 388 MB reserved; GPU utilisation mean 57 % (max 77 %). Source: `results\zonos_upstream_load_summary.csv`.

## 6. Cold results (3 fresh processes, load + one synthesis, no warmup)

| Metric | P50 | P90 | Min-Max | n |
|---|---|---|---|---|
| Load (LM only) | 1 618 ms | - | 1 545-1 723 | 3 |
| First chunk | 19 436 ms | 25 284 ms | 17 223-26 747 | 3 |
| Total | 20 797 ms | - | 18 417-29 842 | 3 |
| RTF | 9.87 | - | 9.45-14.44 | 3 |

Cold first-chunk is dominated by lazy loading of the codec decoder heads and the first CUDA work; the LM itself loads in ~1.6 s. Warm numbers are the ones that describe streaming behaviour.

## 7. Memory, utilisation

| Metric | Warm short | Warm long |
|---|---|---|
| VRAM allocated peak (torch) | 4 169 MB | 4 170 MB |
| VRAM reserved peak (torch) | 4 362 MB | 4 384 MB |
| GPU memory used (nvidia-smi, includes context) | ~6 851 MB | ~6 986 MB |
| Process RAM (RSS) | ~9 160 MB | ~9 214 MB |
| GPU utilisation mean | 52.4 % | 58.3 % |

## 8. Interpretation and limits

- The upstream reference **is genuinely streaming on Windows/CUDA**: first audio after one row, chunk ramp 1-2-4-8-15 frames, stateful codec, no re-decode.
- It is the **plain-PyTorch reference**, not the optimized Mini-SGLang server (Linux-only toolchain here). Absolute latencies are therefore much higher than the upstream H100 server figures (TTFA p50 ~24-56 ms reported upstream) and must not be compared to them. The LM prefill and the 8 GB fp32 codec dominate.
- Warm RTF is 0.52-0.77: faster than real time, so sustained streaming is feasible on this GPU.
- The first-call 17 s warmup is a real product problem for the reference path and is exactly what the server's primed/forked codec stream avoids.
- UNVERIFIED: bf16 numbers, concurrent requests, playback on the CABLE route (playback is measured separately in `TTS_REAL_PLAYBACK_MEASUREMENTS.md`).
