# XTTS-v2: architecture, latency and cloning sources, and reimplementation options

- Date: **2026-12-08**
- Repository: `C:\Users\cyril\Downloads\123\redz_mx_soundboard`, branch **`perf/latency-diagnosis-2026-12-07`**, HEAD **`8e63854f3bb6680e7de18c170a5de032fdb9eb90`**
- Working tree at the time of reading: three untracked documentation paths (DEEP_AUDIT_2026-12-04/, DEEP_AUDIT_LATENCY_MT_LICENSES_2026-12-08.md, STORAGE_CLEANUP_2026-12-05/). This task was **read-only**; none of them was modified.
- Question scope: XTTS-v2 architecture; which traits gave low latency; which gave cloning quality; what is reproducible on other architectures; what depends exclusively on XTTS weights; whether an equivalent generation interface can be built for other models; which compatible components are usable without carrying over protected code; what a clean-room implementation could gain.
- Modes: no downloads, no weight changes, no production changes, no push/merge.

## 0. Answers at a glance

| Question | Short answer | Section |
|---|---|---|
| Which architectural traits gave low latency? | One autoregressive stage over **21.53 Hz** audio tokens, GPT **latents fed directly to a non-autoregressive HiFi-GAN** (no VQ-VAE decode), KV cache + cached voice prefix, token-level streaming that captures hidden states during generation, chunked vocoding with crossfade, and precomputed speaker conditioning. | §3 |
| Which gave cloning quality? | Dual conditioning: **Perceiver prefix (32×1024)** on the GPT plus a **512-d H/ASP speaker embedding injected into every HiFi-GAN upsampling layer**; the GPT latent space (not VQ codes) as decoder input; multilingual training with SCL; chunked/multi-reference averaging. | §4 |
| What can be reproduced on other architectures? | The conditioning scheme, the latent→vocoder path, the streaming/chunking pattern with crossfade, reference preprocessing/caching, the language-tag tokenizer design and the backend interface. Auraloom already reproduces the interface for five engines. | §5, §7 |
| What depends exclusively on XTTS weights? | All learned mappings: GPT/perceiver/speaker-encoder/HiFi parameters, the 6,681-token BPE vocabulary, the filtered 1,024-code codebook, mel statistics, precomputed speakers, and the 27,281.6 h training. | §6 |
| Can an equivalent generation interface be built for other models? | Yes. Auraloom's `TtsBackend` contract already abstracts five engines; what differs is the model's streaming granularity, not the interface. | §7 |
| Compatible components without protected code? | HF transformers GPT-2 (Apache-2.0), HiFi-GAN (MIT), Perceiver (MIT), H/ASP speaker encoder (MIT), BPE via `tokenizers` (Apache-2.0), DVAE (MIT), streaming loop (MIT), SpeechBrain (Apache-2.0). | §8 |
| What could a clean-room implementation gain? | Legal clarity (no CPML), latency headroom (incremental vocoder, compile, batching), integration fit. It cannot gain XTTS quality without comparable weights/training. | §9 |
| Three notions | Code reuse is MPL-2.0 and *allowed* commercially; reimplementation is allowed; the **weights and model artifacts are CPML and non-commercial** — that is the actual blocker. | §10, §11 |

## 1. Evidence base and method

Local, primary:

1. **coqui-tts 0.28.0** installed in the archived engine at
   `02-АРХИВ/Auraloom-previous/engine/Lib/site-packages/` (the same version is installed in `%LOCALAPPDATA%\Auraloom\engine`). All file:line citations below use that tree.
2. Auraloom documents: `01-ПРОЕКТ/Documentation/TTS_ENGINES.md`, `INVESTIGATIONS/TTS_BENCHMARK_2026-11-24.md`, `AUDIT/LATENCY_DIAGNOSIS_RC513_2026-12-07.md`, `AUDIT/DEEP_AUDIT_LATENCY_MT_LICENSES_2026-12-08.md`, `LEGAL/MODEL_LICENSES.md`, `LEGAL/LICENSE_DECISIONS.md`, `LEGAL/SOFTWARE_DEPENDENCIES.md`, `LEGAL/THIRD_PARTY_NOTICES.md`, `CHANGELOG.md`, `ARCHIVE/`.
3. Auraloom code: `01-ПРОЕКТ/tools/tts_backends.py`, `live_translate.py`, `voice_tone.py`, `fetch_xtts.py`, `check_xtts.py`.
4. `02-АРХИВ/research/ОТЧЁТ-ЖИВОЙ-ПЕРЕВОД.md` (earlier latency research).

Public, documentation only (no weights downloaded):

- XTTS paper: <https://arxiv.org/abs/2406.04904> (HTML: <https://arxiv.org/html/2406.04904>)
- Coqui XTTS-v2 model card: <https://huggingface.co/coqui/XTTS-v2>
- XTTS-v2 `config.json`: <https://huggingface.co/coqui/XTTS-v2/blob/main/config.json>
- XTTS-v2 file listing: <https://huggingface.co/coqui/XTTS-v2/tree/main>
- CPML text: <https://huggingface.co/coqui/XTTS-v2/raw/main/LICENSE.txt> (also <https://coqui.ai/cpml>, which no longer resolves)
- Eren Gölge, "XTTSv2 notes": <https://erogol.substack.com/p/xttsv2-notes>

What is **not** verified in this task: runtime measurement of XTTS itself (no XTTS weights are installed on this machine — `01-ПРОЕКТ/Documentation/AUDIT/LATENCY_DIAGNOSIS_RC513_2026-12-07.md:15-16`), and exact state-dict contents of `model.pth`. Architecture statements come from code and public documentation, not from executing the model.

## 2. Architecture

### 2.1 End-to-end data flow

```
text ──► VoiceBpeTokenizer (language-specific cleaners, "[lang]" tag, BPE)
          │
          ▼
   GPT (30×1024, 16 heads, GPT-2 decoder)
     prefix: 32 perceiver latents  ← reference mel → ConditioningEncoder → PerceiverResampler
     tokens: text BPE + generated audio codes (1,024-code codebook, 21.53 Hz)
          │  autoregressive sampling with KV cache
          ▼
   GPT hidden latents (1024-d, 21.53 Hz)
          │
          ▼
   HifiDecoder: linear interp ×4 → resample 22.05→24 kHz → HiFi-GAN (256× upsample)
     global condition: 512-d H/ASP speaker embedding, added at conv_pre and after every upsample
          ▼
   24 kHz waveform
```

Two distinct conditioning paths exist, one for the GPT and one for the vocoder (§2.4). The **DVAE is not in the inference path** (§2.5).

Key local entry points: `TTS/tts/models/xtts.py:394-511` (full inference), `:540-622` (streaming inference), `TTS/tts/layers/xtts/gpt.py:502-535` (GPT generation), `TTS/tts/layers/xtts/hifigan_decoder.py:95-108` (latent→waveform).

### 2.2 Text frontend and tokenization

- Tokenizer is a custom BPE (`VoiceBpeTokenizer`, `TTS/tts/layers/xtts/tokenizer.py:600-677`). The released XTTS-v2 has **6,681 text tokens** (`gpt_number_text_tokens: 6681` in the public `config.json`; the paper says "6681-token custom Byte-Pair Encoding (BPE) tokenizer", <https://arxiv.org/html/2406.04904>).
- Encoding pipeline (`tokenizer.py:642-662`): lowercase + multilingual cleaners (number expansion, abbreviations, symbols) → optional script transliteration (Chinese pinyin, Korean hangul romanization, Japanese Cutlet romaji) → prefix `"[<lang>]"` → spaces become `[SPACE]` → BPE. The language tag is a text prefix, not a separate language embedding.
- Per-language character limits are hard-coded (`tokenizer.py:605-623`): en 250, de 253, fr 273, es 239, it 213, pt 203, pl 224, zh 82, ar 166, cs 186, ru 182, nl 251, tr 226, ja 71, hu 224, ko 95, hi 150.
- Optional sentence splitting uses spaCy (`tokenizer.py:20-78`). In the product it is effectively always on, because splitting is the strongest prosody lever measured (`01-ПРОЕКТ/tools/voice_tone.py:71-73`).
- Special tokens `[START]`/`[STOP]` are mapped in the model (`TTS/tts/models/xtts.py:161-164`).

### 2.3 GPT component

- Backbone: HuggingFace `GPT2Model` with `gpt_layers=30`, `gpt_n_model_channels=1024`, `gpt_n_heads=16` (`TTS/tts/configs/xtts_config.py:64-69`; paper reports a **443M-parameter GPT-2 encoder**). The released v2 config has the same three values (public `config.json`).
- GPT-2's own word-position embedding is deleted and replaced by a null embedding; separate learned position embeddings are used for text and audio tokens (`TTS/tts/layers/tortoise/autoregressive.py:200-241`, called from `gpt.py:83-91`).
- Separate text and audio embeddings (`gpt.py:74-75`) and two heads (`text_head`, `mel_head`) over 1,026 audio tokens (`gpt.py:99-101`). Generation uses only the mel head (`gpt_inference.py:16`); the text head participates in the training loss (`gpt.py:469-471`).
- Input sequence layout is `[conditioning prefix][text tokens][audio tokens]` in one causal stream (`gpt.py:196-236`, `:480-500`).
- Generation is standard HF `GenerationMixin` (via `GPT2InferenceModel`, `TTS/tts/layers/xtts/gpt_inference.py:7-91`) with sampling (`top_k`, `top_p`, `temperature`, `repetition_penalty`, `length_penalty`; `TTS/tts/models/xtts.py:402-408`).

### 2.4 Speaker conditioning

There are **two independent speaker representations**, both computed from the reference audio once per voice:

1. **GPT prefix (semantic/prosodic conditioning).**
   - Reference audio at 22,050 Hz → 80-bin mel with `n_fft=2048`, `hop=256`, `win=1024`, `f_max=8000` (`TTS/tts/models/xtts.py:219-231`).
   - `ConditioningEncoder(80 → 1024)` = 6 attention blocks with 16 heads (`TTS/tts/layers/xtts/gpt.py:68`; block definition `TTS/tts/layers/tortoise/autoregressive.py:152-176`).
   - `PerceiverResampler` compresses it to **32 latents** of 1024-d: `depth=2`, `heads=8`, `dim_head=64`, `ff_mult=4` (`gpt.py:103-114`; implementation `TTS/tts/layers/xtts/perceiver_encoder.py:204-253`). The paper describes exactly this design and argues it clones better than a single embedding (<https://arxiv.org/html/2406.04904>).
   - Reference audio is processed in 6-second chunks and the latents averaged (`xtts.py:195-255`, called with `gpt_cond_len=6, gpt_cond_chunk_len=6` defaults at `:281-283` in the unified backend path).
2. **Vocoder speaker embedding (timbre conditioning).**
   - Reference audio resampled to 16 kHz → 64-bin mel → `ResNetSpeakerEncoder` = H/ASP ResNet with SE blocks and attentive-statistics pooling, 512-d L2-normalized output (`xtts.py:257-264`; `hifigan_decoder.py:69-75`; `TTS/encoder/models/resnet.py:59-122`, attention at `:107-113`).
   - The vector is injected as a global condition into the HiFi-GAN generator: once before upsampling and after **every** upsampling layer (`hifigan_decoder.py:26-27`, `:62-67`; `TTS/vocoder/models/hifigan_generator.py:246-250`, `:269-276`).

Multiple references are supported: speaker embeddings and GPT latents are averaged (`xtts.py:299-332`). A precomputed speaker file (`speakers_xtts.pth`) is optional (`xtts.py:713-718`). Both conditioning paths are language-agnostic, which is what enables cross-lingual cloning (also listed as a feature on the model card, <https://huggingface.co/coqui/XTTS-v2>).

### 2.5 Audio codec (DVAE) and decoding

- The codec is a discrete VAE (`DiscreteVAE`, `TTS/tts/layers/xtts/dvae.py:201-306`, credited to lucidrains' DALLE implementation at `:199-200`): 80-bin mel input, Conv1d encoder/decoder, 512-d codebook vectors, 8,192 codebook entries, trained at 22,050 Hz with hop 1024 (≈21.53 Hz). Training builds it with `num_tokens=gpt_num_audio_tokens-2`, `codebook_dim=512`, `hidden_dim=512`, 3 ResNet blocks, 2 layers (`TTS/tts/layers/xtts/trainer/gpt_trainer.py:174-186`).
- The paper states the codebook was filtered to the 1,024 most frequent codes after VQ-VAE training (<https://arxiv.org/html/2406.04904>). The v2 config agrees: `gpt_num_audio_tokens: 1026`, `gpt_start_audio_token: 1024`, `gpt_stop_audio_token: 1025` (public `config.json`).
- **At inference the DVAE is bypassed.** The loader explicitly deletes DVAE keys (`xtts.py:654-670`), and both inference paths feed GPT hidden latents straight to `hifigan_decoder` (`xtts.py:489-505`, `:611-617`). The paper explains why: direct VQ-code reconstruction causes pronunciation issues/artifacts, so the GPT-2 latent space is used instead.
- Consequence: the "codec" is a **training-time target generator** in XTTS-v2; the runtime audio path is GPT → HiFi-GAN.

### 2.6 Vocoder and output stage

- `HifiDecoder` (`hifigan_decoder.py:12-75`) wraps `HifiganGenerator` (adapted from jik876/hifi-gan, `TTS/vocoder/models/hifigan_generator.py:1`).
- Configuration: input 22,050 Hz, output 24,000 Hz, output hop 256, AR compression 1024, decoder input 1024, speaker vector 512, speaker conditioning in each upsampling layer (`xtts_config.py:80-86`; v2 config identical publicly).
- Upsampling `[8,8,2,2]` = 256×, kernels `[16,16,4,4]`, initial 512 channels, ResBlock1 with kernels `[3,7,11]` and dilations `[1,3,5]` (`hifigan_decoder.py:39-46`).
- Latent length conversion: GPT latents at 21.53 Hz are linearly interpolated by `1024/256 = 4` to the vocoder hop rate, then resampled 22,050→24,000 Hz, then upsampled 256× (`hifigan_decoder.py:95-107`).

### 2.7 Audio token generation

- One autoregressive step produces one audio code = 1,024 samples at 22.05 kHz ≈ **46.4 ms** of audio. The v2 config allows 605 generated tokens per segment (`gpt_max_audio_tokens`), ≈28 s.
- Sampling, not beam search, is the default (`num_beams=1`, `do_sample=True`; `xtts.py:407-408`), with a stop token ending generation (`gpt.py:509-518`).
- In **streaming** mode, the generation loop yields both the sampled token and the final-normalized hidden state of that step (`TTS/tts/layers/xtts/stream_generator.py:435-442`). Those hidden states are the vocoder latents, so no second forward pass is needed.
- In **non-streaming** mode, after generating codes the model runs a second GPT forward pass over the codes with `return_latent=True` to obtain the same latents (`xtts.py:484-497`).

### 2.8 Streaming and chunked generation

- `inference_stream` (`xtts.py:540-622`) builds the prefix + text embeddings once (`gpt.compute_embeddings`, `:577-580`), starts a token generator (`gpt.get_generator`, `:581-595`), accumulates tokens/latents, and every `stream_chunk_size` tokens vocodes the accumulated latents and yields a crossfaded chunk (`:603-622`).
- Overlap handling (`xtts.py:513-537`): the new waveform is trimmed by `overlap_len`, and the overlap region is linearly crossfaded (fade-out on the previous tail, fade-in on the new head). In the product `overlap_wav_len=2048` samples ≈ 85 ms at 24 kHz (`01-ПРОЕКТ/tools/tts_backends.py:708-709`, `:732-733`).
- Important implementation detail: each chunk re-runs the vocoder over **all accumulated latents**, not only the new ones (`xtts.py:611-617`). This optimizes first-chunk latency at the cost of quadratic vocoder work over a long sentence.
- The product's unified XTTS backend uses `stream_chunk_size=10` (`tts_backends.py:639`, `:708`, `:732`). The Fast/Balanced/Quality modes define 20/30/40 (`live_translate.py:497-541`) but those values only reach the legacy `self.tts` fallback (`live_translate.py:4244-4247`); passing `stream_chunk_size` through the backend's `params` would collide with the explicit keyword (`tts_backends.py:726-733`). The comment at `live_translate.py:543-549` records why 30 was preferred there: with 10 the speech broke at chunk seams ("слоги пропадали"), at the cost of ~200 ms later first sound.

### 2.9 Multilingual handling

- One shared GPT, shared codebook and shared vocoder for all languages; language is communicated only by the text tag `"[lang]"` plus language-specific text normalization (`tokenizer.py:642-662`).
- Supported languages: 17 in the v2 config (`xtts_config.py:155-175`; public `config.json`): en, es, fr, de, it, pt, pl, tr, ru, nl, cs, ar, zh-cn, hu, ko, ja, hi. The paper trained on 16 languages and 27,281.6 h, English-heavy (14,513.1 h English; e.g. Russian 147.1 h) (<https://arxiv.org/html/2406.04904>).
- Scripts outside Latin are romanized before BPE (Chinese pinyin, Korean hangul romanize, Japanese Cutlet) (`tokenizer.py:584-598`, `:642-653`).
- Because speaker conditioning is mel/waveform-based and language-independent, a reference in one language can drive synthesis in another (cross-lingual cloning).

### 2.10 Voice cloning

Zero-shot cloning, no fine-tuning: the model card advertises a ~6-second clip; the app accepts up to 45 s (`TTS_ENGINES.md:88`) and the backend's conditioning call uses up to 30 s for the speaker embedding and the first 6 s for the GPT latents (`xtts.py:281-283`, `:208-255`, `:310`). Latents are cached per reference and recomputed only when the reference changes (`tts_backends.py:677-698`); earlier research measured 1.37 s for the first computation and 0.03 s for reuse (`02-АРХИВ/research/ОТЧЁТ-ЖИВОЙ-ПЕРЕВОД.md:33-34`).

### 2.11 Inference acceleration features present in the code

| Mechanism | Evidence |
|---|---|
| KV cache during generation | `gpt.py:130-151`; `gpt_inference.py:40-63` |
| Prefix embedding stored once, not re-fed per token | `gpt_inference.py:19-20`, `:46-57` |
| Token-level streaming with hidden-state capture | `stream_generator.py:435-442`; `xtts.py:603-622` |
| Chunked vocoder + overlap crossfade | `xtts.py:513-537`, `:611-620` |
| Voice latents cached outside the loop | `tts_backends.py:677-698` |
| `torch.inference_mode` | `xtts.py:194`, `:257`, `:277`, `:394`, `:539` |
| Optional DeepSpeed kernel injection (not used by the backend) | `gpt.py:153-163`; `load_checkpoint` default `use_deepspeed=False` at `xtts.py:680` |
| Short conditioning prefix (32 latents) | `gpt.py:103-114` |
| Text splitting keeps each generation short | `tokenizer.py:46-78`; `voice_tone.py:71-73` |
| Warm-up synthesis to stabilize quality | `CHANGELOG.md:1832-1836` |

Not used: fp16/bf16 (the app loads fp32; `half()` exists only in the DeepSpeed branch, `gpt.py:157`), `torch.compile`, batching across phrases, or an incremental vocoder cache.

### 2.12 Model artifact inventory (all in the CPML weights repository)

| File | Size | Role |
|---|---|---|
| `model.pth` | 1.87 GB | GPT + perceiver + speaker encoder + HiFi-GAN parameters (plus config classes) |
| `dvae.pth` | 211 MB | DVAE codec weights (training target generator; ignored at inference) |
| `speakers_xtts.pth` | 7.75 MB | Precomputed speaker embeddings for built-in speakers |
| `vocab.json` | 361 kB | Trained BPE vocabulary (6,681 tokens) |
| `mel_stats.pth` | 1.07 kB | Mel normalization statistics |
| `config.json` | 4.37 kB | Architecture and inference configuration |

Sizes and presence from <https://huggingface.co/coqui/XTTS-v2/tree/main>; the same list is used by the product's fetch tool (`01-ПРОЕКТ/tools/fetch_xtts.py:18-26`) and check tool (`01-ПРОЕКТ/tools/check_xtts.py:43-44`). `load_checkpoint` reads `model.pth`, `vocab.json` and optionally `speakers_xtts.pth` (`xtts.py:706-718`); `mel_stats` is a registered buffer initialized to ones (`xtts.py:157`) and the separate `mel_stats.pth` is not explicitly loaded by this code path (whether `model.pth` carries the buffer is **UNVERIFIED** without the weights).

## 3. Which architectural traits gave low latency

Ordered by contribution, with evidence. Measured numbers are from this machine's docs and are hardware-dependent.

1. **One AR stage and no codec decode at inference.** The GPT hidden state goes directly into HiFi-GAN (`xtts.py:489-505`, `:611-617`; paper §2). Eren Gölge's notes state that switching to HiFi-GAN "considerably reduced the inference latency" compared to multi-stage models like VALL-E/SoundStorm (<https://erogol.substack.com/p/xttsv2-notes>).
2. **A low token rate.** 21.53 audio tokens/s means one AR step covers ~46 ms; a mel-frame AR model at 86 Hz would need 4× more steps for the same audio (paper: 21.53 Hz; DVAE hop 1024 at 22,050 Hz, `gpt_trainer.py:201-203`).
3. **KV cache + cached prefix.** Only the newest token is embedded per step; attention keys/values are reused (`gpt_inference.py:46-63`), and the voice/text prefix is computed once (`gpt.py:480-500`).
4. **Token-granular streaming that reuses the generation hidden state.** The stream loop yields the latent already computed for sampling (`stream_generator.py:442`), so streaming avoids the second GPT forward that the batch path performs (`xtts.py:489-497`).
5. **Chunked vocoding with crossfade.** Audio starts after `stream_chunk_size` tokens instead of after the sentence; overlap hides seams (`xtts.py:513-537`, `:611-620`). The trade-off is quadratic re-vocoding (§2.8) and seam artifacts at small chunks (`live_translate.py:543-549`).
6. **Compact model and short prefix.** 30 layers × 1024, 32 conditioning latents (`xtts_config.py:64-69`; `gpt.py:103-114`). XTTS-v1 used a prompt embedding with 216 learned positions (24×9, `gpt.py:116-118`); v2's 32 Perceiver latents make the prefill shorter and independent of reference length.
7. **Precomputed speaker conditioning.** Both paths run once per reference, not per phrase (`tts_backends.py:677-698`).
8. **Non-autoregressive HiFi-GAN.** 256× upsampling in one feed-forward pass, 26M parameters (paper; `hifigan_generator.py:252-288`).
9. **Text splitting and language-specific limits** keep per-segment sequences short (`tokenizer.py:46-78`, `:605-623`).
10. **Operational:** warm-up removes the pathological first synthesis (`CHANGELOG.md:1832-1836`); sampling with `num_beams=1` (`xtts.py:407-408`).

Measured on RTX 5080 16 GB (some runs shared the GPU with a game):

| Measurement | Value | Source |
|---|---|---|
| First sound, 8/26/67-word texts | **186 / 182 / 191 ms** | `TTS_BENCHMARK_2026-11-24.md:84-86` |
| RTF (same runs) | 0.42 / 0.42 / 0.47 | same |
| IPC client to first chunk | **153 ms** | `TTS_BENCHMARK_2026-11-24.md:222` |
| First sound after warm-up vs cold | 0.19 s vs 1.15 s | `TTS_BENCHMARK_2026-11-24.md:385-389` |
| Earlier research build | 340–420 ms first sound, RTF 0.40–0.55 | `02-АРХИВ/research/ОТЧЁТ-ЖИВОЙ-ПЕРЕВОД.md:27,35` |
| VRAM after load / peak | 2,246 / 1,832 MB reserved/allocated; 2,022 MB peak | `TTS_BENCHMARK_2026-11-24.md:257` |
| Paper-era claim | "<150 ms streaming latency ... consumer-grade GPU" | <https://erogol.substack.com/p/xttsv2-notes> (marketing claim, not independently verified here) |

The spread (153–420 ms) reflects chunk size, warm-up, GPU contention and build differences; the statement "XTTS is the fastest" for the engines compared in the repo docs (XTTS vs Qwen) is reproducible (`TTS_ENGINES.md:128-148`).

## 4. Which traits gave cloning quality

1. **Perceiver-based GPT conditioning (32 latents)** instead of a single speaker vector. The paper explicitly says a single embedding degraded cloning in massive multilingual training, and Eren's notes say the Perceiver captured speaker characteristics better and improved run-to-run consistency (<https://arxiv.org/html/2406.04904>; <https://erogol.substack.com/p/xttsv2-notes>; local `gpt.py:103-114`).
2. **A second, dedicated speaker embedding injected into the vocoder at every upsampling layer.** Global timbre is controlled where waveform is produced (`hifigan_decoder.py:26-27`, `:62-67`; `hifigan_generator.py:246-276`).
3. **A strong speaker encoder**: H/ASP ResNet with SE blocks and attentive statistics pooling, 512-d (`resnet.py:59-122`). The paper cites the H/ASP model as the source of the embedding.
4. **GPT latent space as decoder input instead of VQ codes**, preserving prosody and avoiding codec artifacts (paper §2; `xtts.py:489-505`).
5. **Speaker Consistency Loss (SCL) during training** (paper §2) — a training-time property that lives entirely in the weights.
6. **Massive multilingual training** (27,281.6 h, 16 languages) with cross-lingual references (paper §3.1; model card).
7. **Reference aggregation**: 6-second chunk averaging and multi-reference averaging stabilize the conditioning (`xtts.py:195-255`, `:299-332`).
8. **Tuned sampling parameters** for intelligibility/liveliness, measured in-product (`voice_tone.py:64-96`; `CHANGELOG.md:1837-1840`).

Of these, only (1), (2), (3), (4), (7) are architecture/inference properties. (5) and (6) are weight properties.

## 5. What can be reproduced on other architectures

| XTTS trait | Transferable? | How / caveat |
|---|---|---|
| Dual conditioning (GPT prefix latents + vocoder speaker vector) | **Yes** | Any token-LM TTS + vocoder can host it; the vocoder needs a conditioning input per layer. |
| GPT latent → vocoder (no codec decode) | **Yes** | Requires the vocoder to be trained on the LM's latent space (weights-specific). |
| Streaming token generation with latent capture | **Yes** | Generic HF `GenerationMixin` patch (`stream_generator.py:435-442`, MIT upstream). |
| Chunked vocoder + crossfade | **Yes** | Generic DSP; already a pattern the product uses for post-hoc engines. |
| Language-tag text prefix + per-language normalization + romanization | **Yes** | Frontend design; BPE vocabulary must be your own. |
| Reference preprocessing and latent caching | **Yes** | Generic. |
| Backend interface (`load/unload/warmup/stream/synth/set_reference/supports/stats`) | **Yes, already exists** | `TTS_ENGINES.md:61-73`; implemented for five engines in `tts_backends.py`. |
| Perceiver 32-latent compression | **Yes** | Standard module (MIT upstream). |
| Exact cloning quality / RTF at XTTS level | **No, not from architecture alone** | Depends on weights and training data (§6). |
| BPE vocabulary, codebook mapping, mel statistics | **No** | Learned artifacts under CPML (§6). |

## 6. What depends exclusively on XTTS weights

Everything that is learned rather than written:

1. **GPT parameters** (30 layers, attention/MLP, token embeddings, heads) — `model.pth`, 1.87 GB.
2. **Perceiver resampler parameters** that map reference mel → 32 latents.
3. **Speaker-encoder parameters** (H/ASP ResNet) and the **HiFi-GAN decoder parameters** (26M), including the per-layer conditioning projections.
4. **The BPE vocabulary** (`vocab.json`, 6,681 tokens) and its merge table.
5. **The filtered 1,024-code audio codebook** and the embedding matrices tied to it (paper; `config.json` 1026 tokens).
6. **Mel normalization statistics** (`mel_stats.pth` / buffer).
7. **Precomputed speaker embeddings** (`speakers_xtts.pth`).
8. **DVAE weights** (`dvae.pth`) for training/fine-tuning.
9. **The training itself**: 27,281.6 h, 16 languages, ~2.5M training steps (paper §3.1-3.2). This is the real barrier: architecture is public, the data and compute are not.

Architecture *facts* (layer counts, dimensions, hop sizes) are public and can be re-derived; the **trained parameters and the specific artifacts** are not reproducible without the original data/compute.

## 7. Can an equivalent generation interface be built for other models?

**Yes, and in Auraloom it already has been.** The `TtsBackend` contract (`TTS_ENGINES.md:61-73`) exposes `load`, `unload`, `warmup`, `stream`, `synth`, `set_reference`, `supports`, `stats`, independent of XTTS. Implementations exist for XTTS, Qwen3-TTS 0.6B/1.7B, ZONOS3-Mini and MOSS (`tts_backends.py`, engine table `TTS_ENGINES.md:30-36`).

Requirements for an equivalent interface:

1. A way to encode a reference into whatever conditioning the model needs (`set_reference`).
2. A generation call that yields audio incrementally **or** a documented fallback that chunks a finished array (`stream`).
3. Metadata for first-chunk latency, audio length, VRAM (`stats`).

What differs per model is the **streaming granularity**, not the interface:

- XTTS: token-level GPT stream + chunked vocoder (`xtts.py:540-622`).
- MOSS-TTS-Realtime: a session API with `prefill`/`step` (`LATENCY_DIAGNOSIS_RC513_2026-12-07.md:339-343` mentions `streaming_mossttsrealtime.py`), wrappable as a stream.
- Qwen3-TTS 0.1.1: no stream API; the backend returns post-hoc 0.5 s chunks (`TTS_ENGINES.md:196-197`; `tts_backends.py:767-769`).
- Zonos: generation is whole-clause; chunks are post-hoc (`LATENCY_DIAGNOSIS_RC513_2026-12-07.md:136-141`).

So the interface is fully reproducible; the **latency** of the interface is bounded by the model's own streaming granularity, not by the interface design.

## 8. Compatible components usable without carrying over protected code

All of these are permissively licensed and can be used directly, avoiding both MPL files and CPML artifacts:

| Component | Permissive source | License | Local presence |
|---|---|---|---|
| GPT-2 decoder | HuggingFace `transformers` (`GPT2Model`) | Apache-2.0 | transformers 4.57.3 in engine |
| BPE tokenizer library | HuggingFace `tokenizers` | Apache-2.0 (classifier) | tokenizers 0.22.2 |
| HiFi-GAN generator | jik876/hifi-gan (<https://github.com/jik876/hifi-gan>) | MIT | code in coqui package (MPL as distributed) |
| Perceiver Resampler | lucidrains perceiver/naturalspeech2 (local provenance note `perceiver_encoder.py:1`) | MIT | in coqui package |
| Speaker encoder H/ASP | clovaai/voxceleb_trainer (<https://github.com/clovaai/voxceleb_trainer>) | MIT | in coqui package |
| Speaker encoder alternative | SpeechBrain ECAPA | Apache-2.0 | speechbrain 1.1.2 |
| DVAE | lucidrains DALLE-pytorch (`dvae.py:199-200`) | MIT | in coqui package |
| Streaming generation loop | LowinLi/transformers-stream-generator (`stream_generator.py:1`) | MIT | in coqui package |
| Tortoise conditioning/GPT pieces | neonbjb/tortoise-tts | Apache-2.0 | in coqui package |
| Mel spectrogram | torchaudio | BSD-2-Clause | torchaudio 2.11 |
| Coqui TTS runtime itself | idiap/coqui-ai-TTS | MPL-2.0 | engine |

What you **cannot** take into a commercial product: XTTS-v2 weights, `vocab.json`, `config.json` as an artifact, `mel_stats.pth`, `speakers_xtts.pth`, `dvae.pth` (CPML, §11). You also cannot copy MPL files into non-MPL files and strip their license (MPL is file-level; keeping the package as a separate engine component is the pattern the product already uses).

## 9. What a clean-room implementation could gain

**Legal (largest gain).** Freedom from CPML: a commercial product could ship and use the stack without the non-commercial weights restriction (`MODEL_LICENSES.md:115-138`; `LICENSE_DECISIONS.md:66-75`). It also removes the open question of whether offering XTTS in a paid app is itself commercial use (`MODEL_LICENSES.md:129-134`).

**Latency (moderate, real).** The current XTTS path leaves headroom:
- incremental vocoder decoding instead of re-vocoding all latents per chunk (`xtts.py:611-617`);
- one decode per chunk with cached convolution state, or a fully frame-synchronous vocoder;
- fp16/bf16 (currently fp32; only the optional DeepSpeed path halves, `gpt.py:157`), `torch.compile`, CUDA graphs;
- batching across phrases and overlapping ASR/MT/TTS (the repo's own next steps: `LATENCY_DIAGNOSIS_RC513_2026-12-07.md:293-305`);
- native 24 kHz generation to avoid the 22.05→24 kHz resample (`hifigan_decoder.py:101-106`).

The measured XTTS first chunk (153–190 ms) is already close to the paper-era claim; the full-path bottleneck in the product is ASR+MT+queue+synthesis of non-streaming engines, not XTTS itself (`LATENCY_DIAGNOSIS_RC513_2026-12-07.md:266-277`).

**Quality (uncertain).** Only if trained on comparable data or built on a strong permissive pretrained model. Modern permissive engines already exist (Qwen3-TTS, ZONOS3, MOSS, and the 2026-12-08 research set: CosyVoice 3, Chatterbox). A clean-room reimplementation of XTTS's architecture with new weights would not automatically match XTTS; it would need the 27k-hour-scale training.

**Integration (certain).** Full control of the IPC contract, the `_TtsGate`, memory policy, language frontend and sample rate; no dependency on the abandoned Coqui codebase.

**Costs/risks.** Training is out of reach for this project; a code-only clean-room yields an interface, not a voice. The practical commercial path is a permissive existing engine plus the already-existing `TtsBackend` abstraction, not a from-scratch XTTS clone.

## 10. Three notions, strictly separated

| # | Notion | What is covered | License / status | Commercial use in Auraloom | Evidence |
|---|---|---|---|---|---|
| 1 | **Reuse of XTTS source code** | `TTS/` Python code: model, tokenizer algorithm, cleaners, streaming loop, trainer | **MPL-2.0** | **Allowed.** MPL is file-level copyleft: keep MPL on the files, provide their source, include notices. It does not relicense the larger app. | `coqui_tts-0.28.0.dist-info/licenses/LICENSE.txt:1`; `METADATA:12`; `SOFTWARE_DEPENDENCIES.md:66` |
| 2 | **Independent reimplementation of equivalent functionality** | New code implementing the same published architecture/ideas (GPT-2 AR + speaker conditioning + HiFi-GAN + streaming) | Own code; components under their own permissive licenses | **Allowed.** Copyright protects expression, not the idea of a GPT-2 TTS. Must not copy MPL files verbatim without keeping MPL, and must not use CPML artifacts. | §5, §8; upstream MIT/Apache licenses |
| 3 | **Use of trained parameters / architecture configs / artifacts** | `model.pth`, `dvae.pth`, `vocab.json`, `config.json`, `mel_stats.pth`, `speakers_xtts.pth`, fine-tunes; outputs | **CPML 1.0.0** (non-commercial) | **Blocked** without written permission from Coqui. The app's policy already gates it. | `MODEL_LICENSES.md:115-138`; `LICENSE_DECISIONS.md:66-75`; CPML text <https://huggingface.co/coqui/XTTS-v2/raw/main/LICENSE.txt> |

Why the distinction matters:

- Auraloom's **legal blocker is not the MPL code**. It is the CPML weights. Code reuse under MPL is already happening in the engine and is acceptable for a closed product with notices and source availability.
- **Reimplementation is legally the clean path**, but it only reproduces architecture, not quality. It is worth doing for the interface/streaming layer; it is not a shortcut to XTTS-level cloning.
- **Architecture config values** (30 layers, 1024 dim, 16 heads, hop 1024, 32 latents) are public facts, usable in an independent implementation. The **config file** and the **weights** are artifacts; a conservative reading treats `vocab.json` and `config.json` as covered by CPML because CPML defines "model" as including documentation/similar information (CPML definitions, <https://huggingface.co/coqui/XTTS-v2/raw/main/LICENSE.txt>).

## 11. License evidence and obligations

### 11.1 Code: MPL-2.0 (verified locally)

- `coqui_tts-0.28.0.dist-info/licenses/LICENSE.txt:1` = "Mozilla Public License Version 2.0".
- `coqui_tts-0.28.0.dist-info/METADATA:12` = `License: MPL-2.0`; `:17` = MPL 2.0 classifier.
- The Auraloom legal docs already record it: `SOFTWARE_DEPENDENCIES.md:66` ("coqui_tts 0.28.0 | MPL-2.0 | уведомление; исходники самого пакета (в т.ч. изменённых файлов) должны быть доступны"), `AURALOOM_FULL_AUDIT_HANDOFF_2026-12-01.md:140`.
- MPL obligations: keep the MPL text and notices; modified MPL files stay MPL and their source must be made available; the rest of the app can remain proprietary (MPL §3.3 "Larger Work").

### 11.2 Weights: CPML 1.0.0 (verified)

- Local record: `MODEL_LICENSES.md:115-138` (weights `tts-hub/XTTS-v2` sha `345b56f6fbe2`, license `other`/`coqui-public-model-license`, commercial use **forbidden**, redistribution forbidden, code MPL-2.0 separately).
- CPML text: "This license allows only non-commercial use of a machine learning model and its outputs." and "Use of the model to train other models for commercial use is not a non-commercial purpose." (<https://huggingface.co/coqui/XTTS-v2/raw/main/LICENSE.txt>).
- CPML covers outputs too, and defines "model" broadly (including documentation or similar information about the model).
- The weights repo contains `model.pth`, `dvae.pth`, `speakers_xtts.pth`, `vocab.json`, `mel_stats.pth`, `config.json` (<https://huggingface.co/coqui/XTTS-v2/tree/main>).

### 11.3 Product policy already in place

`AGENTS.md:84-85` forbids including XTTS-v2 in the commercial configuration without written Coqui permission. `release_policy.py` blocks selection/download/load without `cpml_acceptance.json` (`TTS_ENGINES.md:186-190`, `:211-225`), and no XTTS weights are bundled (`THIRD_PARTY_NOTICES.md:134-136`; `MODEL_LICENSES.md:19-22`).

## 12. Open questions

1. **CPML scope for a paid app when the user downloads the weights.** Is the paid application's orchestration/use "commercial use" even if weights are not distributed? The repo flags it as unresolved: `Q-01` in `LICENSE_DECISIONS.md:116`; discussion `MODEL_LICENSES.md:129-138`. Coqui the company has closed, so there may be no one to grant permission (public discussion: <https://github.com/coqui-ai/TTS/discussions/4304>).
2. **Do fine-tunes and derived artifacts inherit CPML?** Not explicitly resolved in the CPML text.
3. **Is `vocab.json`/`config.json` covered by CPML?** Conservative reading: yes (§10). No court decision exists.
4. **Technical:** can a clean interface plus permissive weights reach XTTS's first-chunk latency and cloning quality? Latency is plausible (XTTS's own 153–190 ms comes mostly from streaming + direct vocoder); cloning quality at the same level is **UNVERIFIED** and would require training or a stronger permissive model.
5. **Practical:** the DVAE is shipped but unused at inference; whether `mel_stats.pth` is actually consumed at runtime is **UNVERIFIED** (see §2.12).

## 13. Source index

Local (repository-relative):

- `AGENTS.md:84-85` (XTTS commercial policy)
- `01-ПРОЕКТ/Documentation/TTS_ENGINES.md:30-36` (engines), `:53-59` (code vs weights), `:61-73` (backend contract), `:88` (reference length), `:122-148` (measurements), `:186-225` (release policy/gate)
- `01-ПРОЕКТ/Documentation/INVESTIGATIONS/TTS_BENCHMARK_2026-11-24.md:80-89`, `:121-122`, `:220-228`, `:255-259`, `:372-394`
- `01-ПРОЕКТ/Documentation/AUDIT/LATENCY_DIAGNOSIS_RC513_2026-12-07.md:15-16`, `:31-36`, `:136-141`, `:266-277`, `:293-305`, `:339-343`
- `01-ПРОЕКТ/Documentation/LEGAL/MODEL_LICENSES.md:19-22`, `:115-138`
- `01-ПРОЕКТ/Documentation/LEGAL/LICENSE_DECISIONS.md:66-75`, `:116`
- `01-ПРОЕКТ/Documentation/LEGAL/SOFTWARE_DEPENDENCIES.md:66`
- `01-ПРОЕКТ/Documentation/LEGAL/THIRD_PARTY_NOTICES.md:134-136`
- `01-ПРОЕКТ/Documentation/CHANGELOG.md:1832-1840`
- `01-ПРОЕКТ/tools/tts_backends.py:630-746`
- `01-ПРОЕКТ/tools/live_translate.py:497-541`, `:543-549`, `:4233-4248`
- `01-ПРОЕКТ/tools/voice_tone.py:64-96`
- `01-ПРОЕКТ/tools/fetch_xtts.py:18-26`; `01-ПРОЕКТ/tools/check_xtts.py:43-44`
- `02-АРХИВ/research/ОТЧЁТ-ЖИВОЙ-ПЕРЕВОД.md:27`, `:33-35`
- `02-АРХИВ/Auraloom-previous/engine/Lib/site-packages/`: all `TTS/...` citations in §2

Public:

- XTTS paper: <https://arxiv.org/abs/2406.04904> / <https://arxiv.org/html/2406.04904>
- XTTS-v2 card: <https://huggingface.co/coqui/XTTS-v2>
- XTTS-v2 config: <https://huggingface.co/coqui/XTTS-v2/blob/main/config.json>
- XTTS-v2 files: <https://huggingface.co/coqui/XTTS-v2/tree/main>
- CPML: <https://huggingface.co/coqui/XTTS-v2/raw/main/LICENSE.txt>
- XTTSv2 notes: <https://erogol.substack.com/p/xttsv2-notes>
- HiFi-GAN: <https://github.com/jik876/hifi-gan>
- Tortoise: <https://github.com/neonbjb/tortoise-tts>
- VoxCeleb trainer: <https://github.com/clovaai/voxceleb_trainer>
- Stream generator: <https://github.com/LowinLi/transformers-stream-generator>
- coqui-tts fork: <https://github.com/idiap/coqui-ai-TTS>
- CPML commercial discussion: <https://github.com/coqui-ai/TTS/discussions/4304>

## Appendix A. UNVERIFIED items

- Exact contents of `model.pth` and whether it carries `mel_stats` (§2.12).
- Whether CPML covers `vocab.json`/`config.json` in court (§10, §12).
- Whether XTTS-v2 fine-tunes inherit CPML (§12).
- Whether a clean-room implementation can match XTTS cloning quality without equivalent training (§9, §12).
- Human listening quality of XTTS in the product (the repo's benchmark also marks listening as NOT RUN: `TTS_BENCHMARK_2026-11-24.md:64`).
