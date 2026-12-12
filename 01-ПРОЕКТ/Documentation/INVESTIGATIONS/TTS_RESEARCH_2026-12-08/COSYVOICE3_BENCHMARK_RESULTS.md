# CosyVoice 3 Benchmark Results

- Date: 2026-12-08
- Repository: `C:\Users\cyril\Downloads\123\redz_mx_soundboard`, branch `perf/latency-diagnosis-2026-12-07`, HEAD `8e63854f3bb6680e7de18c170a5de032fdb9eb90` (verified).
- Model: Fun-CosyVoice3-0.5B-2512, HF revision `29e01c4e8d000f4bcd70751be16fa94bf3d85a18`, local `models\Fun-CosyVoice3-0.5B`.
- Environment: `env\cosyvoice3-venv`, Python 3.10.22, torch 2.7.0+cu128, torchaudio 2.7.0+cu128, transformers 4.51.3, onnxruntime 1.18.0 (CPU provider), fp32 (`fp16=False`), RTX 5080.
- Path: official `AutoModel` + `inference_zero_shot(..., stream=True)` - the genuine streaming API, not post-hoc WAV slicing.
- Artifacts: `results\cosyvoice3_{cold,warm}.csv`, `results\cosyvoice3_summary.json`, `raw_chunks\cosyvoice3\*.csv`, `audio\cosyvoice3_bench\*.wav`.

## 1. Method

Same phrase set, reference (`audio\ref\ref10.wav`, 10 s) and metrics as the Zonos benchmark. Two references: the 10 s Russian `ref10.wav` ("same") and the 3.5 s `zero_shot_prompt.wav` from the CosyVoice repo ("diff", Chinese prompt text from ASR). **Caveat:** the two references differ in length as well as speaker, so the "diff" condition is not a pure speaker-swap - it also shortens the prompt prefill, which lowers latency by itself.

Cold = fresh process, model load, one synthesis, no warm-up. Warm = one discarded warm-up, then 10 repeats per condition (80 runs). Metrics per repeat: first chunk (time and samples), chunk interval, total, RTF, VRAM/RAM peak, GPU utilisation.

## 2. Cold start (3 fresh processes)

| Metric | Value |
|---|---|
| Model load | 7 323 / 47 884 / 56 852 ms (highly variable; the 47 s run also hit a ModelScope 403 while initialising the optional wetext frontend) |
| First chunk | 19 956 / 16 884 / 15 180 ms |
| Total | 20 890 / 17 987 / 16 064 ms |
| RTF | 12.15 / 10.46 / 9.34 |
| VRAM allocated / reserved | 3 503 / 3 774 MB |
| RAM | ~4 485 MB |

## 3. Warm results (10 repeats per condition, 0 errors in 80 runs)

| Condition | First chunk P50 / P90 (ms) | First chunk samples (P50) | Total P50 (ms) | RTF P50 | Chunk interval P50 (ms) |
|---|---|---|---|---|---|
| short es, same speaker | 3 231 / 3 497 | 38 880 (1.62 s) | 3 234 | 1.993 | 857 |
| short es, diff speaker | 2 171 / 2 268 | - | 2 173 | 1.246 | - |
| short ru, same speaker | 3 448 / 4 425 | - | 3 450 | 1.724 | - |
| short ru, diff speaker | 2 134 / 2 588 | - | 2 136 | 1.214 | - |
| long es, same speaker | 6 038 / 6 426 | - | 8 661 | 1.005 | - |
| long es, diff speaker | 3 903 / 4 022 | - | 7 629 | 0.812 | - |
| long ru, same speaker | 5 980 / 6 064 | 140 160 (5.84 s) | 7 746 | 1.016 | 1 741 |
| long ru, diff speaker | 3 880 / 3 914 | - | 5 444 | 0.819 | - |

Warm-up (first ever synthesis, discarded): 20.9 s first chunk, RTF 13.3.

## 4. Key observations

1. **The first chunk is large.** For short phrases it is the whole phrase (1.1-2.2 s of audio); for the long RU phrase the first chunk alone is 5.84 s of audio. The source-level design emits the first bucket after 25 speech tokens plus prompt padding (`model.py:345-350`), which is far coarser than Zonos' 33 ms first chunk. "First chunk" is therefore not "small audio quickly" here.
2. **Streaming helps full synthesis more than TTFA.** Total time is close to first-chunk time for short phrases; for long phrases the remaining chunks arrive while the first 5.8 s plays, so playback can be continuous even though TTFA is ~6 s.
3. **RTF straddles 1.0** (0.81-2.99). For short phrases synthesis is slower than real time at this configuration (P50 RTF ~1.7-2.0); for long phrases it is ~1.0. Under the Auraloom live use case this is the limiting factor, not chunking.
4. **Prompt length matters.** The 3.5 s "diff" prompt is consistently ~1.5-2.1 s faster to first chunk than the 10 s prompt.
5. **Memory is modest**: VRAM allocated 3 524-3 544 MB (reserved up to 3 978 MB), process RAM 4.5-4.6 GB, GPU utilisation 65-74 %.

## 5. Errors / stability

- 80/80 warm runs produced audio; no crash, no empty output.
- 30-minute sustained load (342 sequential requests): **0 errors**, TTFA P50 4 401 ms, P90 6 012 ms, min 2 728 ms, max 20 103 ms; RAM 4 770 MB; VRAM 3 548 MB allocated / 4 064 MB reserved; GPU utilisation mean 69.3 % (max 97 %). Source: `results\cosyvoice3_load_summary.csv`.
- Cold run 2 hit `modelscope - ERROR - Authentication token does not exist` while fetching the optional wetext normaliser; the code logs "no frontend is available" and continues. This is a pre-existing environment/network behaviour, not a model failure.
- The first benchmark attempt in `env\cosyvoice` earlier in the day showed the same wetext fallback.

## 6. Limitations

- fp32 only; `fp16` is a model option but was left at the default (`False`) to match the audited path.
- One reference pair, one seed per phrase; no variance study beyond the 10 repeats.
- onnxruntime runs on CPU in this venv; the ONNX speaker encoder and speech tokenizer are therefore part of the CPU-side cost.
- No listening test - quality is evaluated separately in `COSYVOICE3_LANGUAGE_SMOKE_TEST.md` and `TTS_RU_ES_QUALITY_COMPARISON.md`.
