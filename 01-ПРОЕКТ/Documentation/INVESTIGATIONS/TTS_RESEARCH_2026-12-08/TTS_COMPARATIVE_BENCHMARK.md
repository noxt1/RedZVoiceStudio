# TTS Comparative Benchmark

- Date: 2026-12-08
- Repository: `C:\Users\cyril\Downloads\123\redz_mx_soundboard`, branch `perf/latency-diagnosis-2026-12-07`, HEAD `8e63854f3bb6680e7de18c170a5de032fdb9eb90` (verified).
- Both engines were run on the same machine (RTX 5080 16 GB, Windows), with the same phrase set, the same primary reference (`audio\ref\ref10.wav`) and the same metric definitions. Raw CSVs: `results\zonos_upstream_{cold,warm}.csv`, `results\cosyvoice3_{cold,warm}.csv`; aggregates: `results\*_summary.json`.

## 1. What is compared

| | Zonos | CosyVoice |
|---|---|---|
| Implementation | upstream `Zyphra/ZONOS3-Mini` at `77a3baf`, plain-PyTorch reference with the real prefix-streaming decoder | official `CosyVoice` inference API at the audited pin, `inference_zero_shot(stream=True)` |
| Weights | `Zyphra/ZONOS3-Mini` snapshot `2921b882`, Apache-2.0 | `Fun-CosyVoice3-0.5B-2512` revision `29e01c4`, Apache-2.0 declared |
| Environment | `env\zonos-venv`: Python 3.12.14, torch 2.9.1+cu128 | `env\cosyvoice3-venv`: Python 3.10.22, torch 2.7.0+cu128 |
| Precision | fp32 (reference default) | fp32 (`fp16=False`) |
| Output rate | 44.1 kHz | 24 kHz |

Neither is a tuned production server: Zonos is the upstream reference (the fast server is Linux-only), CosyVoice is the official Python path. The comparison is fair in that both are the canonical open implementations, but absolute numbers would improve for both with engineering.

## 2. Headline table

| Metric | Zonos upstream (warm) | CosyVoice 3 (warm) |
|---|---|---|
| TTFA (first chunk) - short, P50 | **218.9-250.6 ms** | 2 134-3 448 ms |
| TTFA - short, P90 | 226.9-267.2 ms | 2 268-4 425 ms |
| TTFA - long, P50 | **446.8-587.1 ms** | 3 880-6 038 ms |
| TTFA - long, P90 | 475.6-646.6 ms | 3 914-6 426 ms |
| First chunk size | **1 470 samples = 33 ms** | 38 880-140 160 samples = 1.62-5.84 s |
| Chunk interval P50 | **250-450 ms** | 857-2 631 ms |
| Total - long phrase, P50 | **3 934-4 575 ms** | 5 444-8 661 ms |
| RTF P50 | **0.52-0.77** | 0.81-1.99 |
| RTF max (warm) | 0.91 | 2.90 |
| Cold first chunk | 19 436 ms (P50, n=3) | 16 884 ms (P50, n=3) |
| Cold model load | 1 618 ms (LM only; codec lazy) | 7 323-56 852 ms |
| VRAM allocated peak | 4 169 MB | **3 524 MB** |
| VRAM reserved peak | 4 384 MB | **3 772-3 978 MB** |
| Process RAM | 9 160 MB | **4 539 MB** |
| GPU utilisation mean | 52-58 % | 65-74 % |
| Errors | 0 / 80 warm, 0 / 3 cold | 0 / 80 warm, 0 / 3 cold |

## 3. Reading the table

- **Streaming granularity**: Zonos emits a 33 ms first chunk and continues with 1-2-4-8-15-frame chunks, so audio starts almost immediately and keeps up with playback (RTF < 1). CosyVoice emits 1.6-5.8 s in its first chunk, i.e. its "streaming" is coarse; for short phrases the first chunk is the whole phrase. This is the single largest difference between the two.
- **Throughput**: Zonos warm RTF 0.52-0.77 (ahead of real time). CosyVoice RTF straddles 1.0 (0.81-2.99): short phrases synthesize slower than real time in this configuration.
- **Cold start**: both are dominated by lazy first-call work (10-20 s first chunk). Zonos' reported load is the LM only; its codec loads at the first decode. CosyVoice's load varies with disk/network (the optional wetext fetch).
- **Memory**: CosyVoice is lighter on both VRAM and RAM. Zonos keeps a 8 GB fp32 codec on disk and ~4.2 GB on GPU plus ~9 GB RAM.
- **Quality is not in this table** - see `TTS_RU_ES_QUALITY_COMPARISON.md` and `COSYVOICE3_LANGUAGE_SMOKE_TEST.md`.

## 4. No artificial winner

There is no single winner:

- If the product needs **low first-audio latency and sustained streaming**, Zonos upstream is clearly ahead on this hardware.
- If the product needs **low memory** and can tolerate seconds of TTFA, CosyVoice is ahead.
- For **language quality**, the evidence is asymmetric: CosyVoice RU is intelligible (CER ~0), CosyVoice ES was heavily accented with the RU prompt; Zonos quality is reported separately.
- The **licence situation** is comparable (Apache-2.0 weights on both; MIT code for Zonos, Apache-2.0 code for CosyVoice), with different open questions (CosyVoice checkpoint card coverage vs Zonos bundled sub-weights).

## 5. NOT MEASURED / UNVERIFIED

- Real playback start for both engines: measured in `TTS_REAL_PLAYBACK_MEASUREMENTS.md` (CABLE test route), not here.
- End-to-end (ASR+MT) latency: `TTS_END_TO_END_LATENCY.md`.
- 30-minute load stability: **measured**. Zonos: 684 requests, 0 errors, TTFA P50 322 ms / P90 538 ms. CosyVoice: 342 requests, 0 errors, TTFA P50 4 401 ms / P90 6 012 ms. Summaries in `results\*_load_summary.csv`.
- bf16/fp16, multi-request concurrency, other GPUs, other reference voices - not measured.
- No MOS or human listening was performed.
