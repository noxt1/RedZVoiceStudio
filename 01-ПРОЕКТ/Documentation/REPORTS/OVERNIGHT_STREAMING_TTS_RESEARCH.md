# Overnight streaming TTS research

- **Date:** 2026-12-09
- **Branch at time of writing:** `research/zonos-prefix-streaming-stage1-2026-12-08`
  (read with `git branch --show-current`; not changed by this task)
- **Scope:** research and documentation only. No Auraloom source code changed, no
  runtime modules created, no models or weights downloaded, no dependencies
  installed, no GPU benchmarks run, no branch/commit/push/merge operations.
- **Only artifact produced by this task:** this file, uncommitted.
- **Repo-internal inputs:** `Documentation/README.md`, `Documentation/ROADMAP.md`,
  `Documentation/REPORTS/STAGE_1_ZONOS_PREFIX_STREAMING.md`,
  `Documentation/RESEARCH_INDEX.md`, `experiments/zonos_prefix_streaming/README.md`.
- **External sources:** listed in Appendix A; each substantial claim below carries
  its link.

**Кратко по-русски.** Лучшие открытые потоковые модели с поддержкой русского и
испанского теперь существуют с разрешительными лицензиями (Qwen3-TTS и MOSS-TTS,
Apache-2.0); самая сильная потоковая архитектура VoXtream3 имеет веса CC BY-NC 4.0,
то есть для коммерческого продукта не подходит без отдельной лицензии. Заявленные
97–180 мс относятся к первому пакету/первому чанку модели, а не к слышимому старту
воспроизведения: локально измеренный старт воспроизведения был 536–672 мс (T6) и
~1,56 с (T7). Цель 500 мс для слышимого старта не доказана. Прямого бенчмарка
RU↔ES потокового перевода нет: CoVoST 2 покрывает только X→en и en→X, MuST-C —
только английский источник. Самый большой лицензионный риск — слой весов
(некоммерческие веса), а не код.

---

## 0. TL;DR

1. **Streaming multilingual TTS with RU and ES under permissive licences now
   exists.** Qwen3-TTS (Apache-2.0, 10 languages incl. RU/ES, streaming) and
   MOSS-TTS (Apache-2.0, 20 languages incl. RU/ES, realtime variant) are the
   strongest licence-compatible candidates
   ([Qwen3-TTS HF](https://huggingface.co/Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice),
   [MOSS-TTS HF](https://huggingface.co/OpenMOSS-Team/MOSS-TTS)).
2. **The best full-stream architecture is not commercially usable as shipped.**
   VoXtream3 speaks 80 languages incl. RU/ES, starts at the first word and runs at
   FPL 20 ms / RTF 0.091 on an RTX 3090, but its **weights are CC BY-NC 4.0**
   ([repo](https://github.com/herimor/voxtream)).
3. **Low-latency numbers are not comparable across metric definitions.** 97 ms
   (Qwen3-TTS), 150 ms (CosyVoice2), 180 ms (MOSS-TTS-Realtime), 102 ms
   (VoXtream paper) all describe model-side first packet/byte/token, on
   unspecified or research hardware. They are **not** playback start.
4. **Playback start is a different number.** Stage 1 measured T6 (device took
   samples) 536–672 ms for the prototype and T7 (audible) ~1.56 s; the playback
   route in that configuration was 0.8–1.6 s (`STAGE_1_ZONOS_PREFIX_STREAMING.md`
   §J). ~500 ms audible start is a target, not a proven fact.
5. **Vendor claims can be off by an order of magnitude locally.** The repo measured
   CosyVoice 3 TTFA 2.1–6.0 s on the RTX 5080 against a vendor claim "as low as
   150 ms" (`ROADMAP.md` §11; [CosyVoice2 HF](https://huggingface.co/FunAudioLLM/CosyVoice2-0.5B)).
6. **No standard direct RU↔ES streaming speech-translation benchmark exists.**
   CoVoST 2 is X→en and en→X ([arXiv 2007.10310](https://arxiv.org/abs/2007.10310));
   MuST-C is English-source. A RU↔ES system must be evaluated as a composed
   cascade or on a custom set.
7. **The Russian/English MT layer is licence-clean.** `opus-mt-ru-es` and
   `opus-mt-es-ru` are CC-BY-4.0 (commercial allowed with attribution), with a
   documented Apache-2.0/CC-BY-4.0 discrepancy in the upstream issue
   ([HF ru-es](https://huggingface.co/Helsinki-NLP/opus-mt-ru-es),
   [issue #117](https://github.com/Helsinki-NLP/Opus-MT/issues/117)).
8. **Biggest licence risk is the weights layer, not code.** VoXtream (CC BY-NC),
   SeamlessM4T v2 (CC BY-NC), Fish S1-mini (CC BY-NC-SA), IndexTTS-2 (bilibili
   terms), XTTS-v2 (CPML) are all non-commercial or restricted despite
   permissive/open code. In Auraloom the existing XTTS CPML exposure and the
   voice-reference rights remain the concrete blockers (`ROADMAP.md` Stage 7).

---

## 1. Evidence rules and metric definitions

A claim in this report is only `PASS`-like if it has a primary source. Labels used:

| Label | Meaning |
|---|---|
| **MEASURED (local)** | Measured in this repository, on this machine (Stage 1 report) |
| **MEASURED (external)** | Measured by the model authors, not by us (e.g. repo benchmark) |
| **CLAIMED** | Vendor/author statement; hardware or method may be unspecified |
| **DERIVED** | Computed from other numbers in this report |
| **ESTIMATED** | My estimate from parameter count/known facts, not measured |
| **UNVERIFIED** | Not checked in this session |

**Metric definitions (never interchangeable)** - follow the Stage 1 report §C:

| Metric | Definition | What it does NOT include |
|---|---|---|
| **TTFA** | Time from generation start to the first audio fragment/token available from the model | Decoding, queueing, device, route |
| **First Chunk** | Time to the first *decoded* audio fragment ready to push | Playback |
| **First Packet / First Byte / TTFT** | Provider-specific name for the first model output unit | Playback |
| **Playback Start** | Time from request to the first *audible* sample at the speaker | - |
| **T6** | Device callback actually took samples | Audibility (a buffer, not sound) |
| **T7** | Loopback-confirmed audible start | - |
| **E2E** | Full path: capture → ASR → MT → TTS → playback | - |

A T6 number is never reported as T7, and a vendor "first packet" number is never
reported as Playback Start. This is the main rule of the report.

Hardware baseline of this repo: Windows, RTX 5080 16 GB, ~32 GB RAM, GPU shared
with Wallpaper Engine (`STAGE_1_ZONOS_PREFIX_STREAMING.md` §A).

---

## 2. New streaming TTS methods and incremental decoding

### 2.1 Three families

| Family | What is streamed | Examples |
|---|---|---|
| **Full-stream** | Text in word-by-word, audio out frame-by-frame; monotonic alignment, limited lookahead | VoXtream ([2509.15969](https://arxiv.org/abs/2509.15969)), X2Streaming-TTS ([2608.18661](https://arxiv.org/abs/2608.18661)) |
| **Bi-streaming** | Text chunks in, audio chunks out, LLM + acoustic decoder with state | CosyVoice2 ([2412.10117](https://arxiv.org/abs/2412.10117)), Qwen3-TTS ([2601.15621](https://arxiv.org/abs/2601.15621)), MOSS-TTS-Realtime ([2603.18090](https://arxiv.org/abs/2603.18090)) |
| **Prefix decode (stateful codec)** | Full text known, but audio is emitted while the LM is still generating | Zonos prefix decoder (Stage 1 report §D), the upstream MIT design `77a3baf` |

The distinction matters: full-stream and bi-streaming also accept **partial
text**, which is what a live-translation pipeline produces. Prefix decode only
solves **partial audio** for a text clause that is already complete. Auraloom's
Stage 1 work is in the third family.

### 2.2 Selected methods

| Method | Primary source | Key mechanism | RU/ES |
|---|---|---|---|
| VoXtream / VoXtream3 | [arXiv 2509.15969](https://arxiv.org/abs/2509.15969), [repo](https://github.com/herimor/voxtream) | Phoneme→audio-token AR, monotonic alignment, limited lookahead; 80 ms Mimi frames; depth transformer | VoXtream3: yes (80 languages). VoXtream2.x: English only |
| X2Streaming-TTS | [arXiv 2608.18661](https://arxiv.org/abs/2608.18661) | Causal token-level TTS from async text; causal commitment + speech-state inheritance across segment boundaries | UNVERIFIED |
| CosyVoice 2 | [arXiv 2412.10117](https://arxiv.org/abs/2412.10117), [HF](https://huggingface.co/FunAudioLLM/CosyVoice2-0.5B) | LLM semantic tokens + chunk-aware flow matching + vocoder; bi-streaming with KV cache | 9 languages incl. RU/ES (CosyVoice3 card) |
| Qwen3-TTS | [HF card](https://huggingface.co/Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice), [arXiv 2601.15621](https://arxiv.org/abs/2601.15621) | Discrete multi-codebook LM + 12 Hz tokenizer; "Dual-Track hybrid streaming" | 10 languages incl. RU/ES |
| MOSS-TTS / Local / Realtime | [HF card](https://huggingface.co/OpenMOSS-Team/MOSS-TTS), [arXiv 2603.18090](https://arxiv.org/abs/2603.18090) | Delay-pattern multi-head RVQ (8B) or global-latent + local transformer (1.7B); realtime variant for voice agents | 20 languages incl. RU/ES |
| Zonos3-Mini prefix decode | [HF](https://huggingface.co/Zyphra/ZONOS3-Mini-hf), [Stage 1 report](REPORTS/STAGE_1_ZONOS_PREFIX_STREAMING.md) | Delayed codebook rows; stateful iSTFT head; chunk ramp 1-2-4-8-15 | RU/ES exercised in Stage 1 |
| S5-TTS | [arXiv 2606.21882](https://arxiv.org/abs/2606.21882) | Streaming T5 encoder-decoder with limited lookahead | UNVERIFIED |
| Prosodic boundary-aware streaming | [arXiv 2603.06444](https://arxiv.org/abs/2603.06444) | Post-training for early prosodic-boundary decisions with streaming text | UNVERIFIED |
| TontaubeV1 | [arXiv 2609.08703](https://arxiv.org/abs/2609.08703) | Hierarchical codec modelling with bounded context for streaming from one consumer GPU | UNVERIFIED |

### 2.3 What actually changed in 2025-2026

- The field moved from "sentence-level TTS + cut the WAV" (the Zonos HF port
  baseline) to **stateful, frame-level decoders** that decode each frame exactly
  once (Stage 1 §D.1: no re-decode, stateful codec, same sampler).
- **Alignment became monotonic and causal** in the streaming-first models
  (VoXtream, X2Streaming-TTS), removing the need to know the full clause.
- **Prosody under limited lookahead** is now an explicit research target
  ([2603.06444](https://arxiv.org/abs/2603.06444),
  [2609.08703](https://arxiv.org/abs/2609.08703)).
- **Speculative decoding** is being ported from LLMs to AR speech (see §3.3).

---

## 3. Prefix decoding, chunked generation, speculative decoding

### 3.1 Prefix decoding

- **Zonos chunk ramp (MEASURED, repo):** the decoder emits after
  `prefix_need(...)` frames behind `hold_back`; default ramp 1, 2, 4, 8, 15, 15…
  frames (15 frames = 1 s). First sound needs 9 shear rows + 1 generated frame
  (Stage 1 §D.1). This is why the first fragment is ~66.7 ms and TTFA ~300 ms.
- **wait-k (SiMT):** start translating after consuming *k* source words, then keep
  a fixed lag ([arXiv 2310.14853](https://arxiv.org/abs/2310.14853) describes the
  policy family). Simple, but quality/latency trade-off is fixed.
- **LocalAgreement-2:** emit the longest common prefix of two consecutive
  hypotheses; used by Whisper-Streaming/SimulStreaming
  ([arXiv 2307.14743](https://arxiv.org/abs/2307.14743)).
- **Speech-state inheritance:** carry decoder/codec state across segment
  boundaries so a stream stays continuous with bounded context
  ([X2Streaming-TTS, 2608.18661](https://arxiv.org/abs/2608.18661)).

The common idea: **commit only what is stable, keep the rest provisional, never
re-decode committed audio.**

### 3.2 Chunked generation

- CosyVoice 2 chunk-aware flow matching for streaming audio out
  ([2412.10117](https://arxiv.org/abs/2412.10117)).
- MOSS-TTS-Local's time-synchronous RVQ blocks are explicitly described as
  streaming-friendly ([MOSS-TTS HF](https://huggingface.co/OpenMOSS-Team/MOSS-TTS)).
- VoXtream's frame-by-frame full-stream generation (80 ms frames) with a
  monotonic alignment scheme ([2509.15969](https://arxiv.org/abs/2509.15969)).
- Auraloom already has the reference buffering analysis: adaptive pre-roll
  167 ms gave 0 underrun and Playback Start P50 385 ms in simulation (Stage 1 §F).

### 3.3 Speculative decoding for speech

| Paper | Idea | Relevance |
|---|---|---|
| [VADUSA, arXiv 2410.21951](https://arxiv.org/abs/2410.21951) | Draft-and-verify for AR TTS to cut decoding steps | Directly applicable to a prefix/AR decoder; keeps output distribution |
| [SSD, arXiv 2505.15380](https://arxiv.org/abs/2505.15380) | Speculative speech decoding for AR speech synthesis | Same |
| [Multi-token prediction + speculative decoding, arXiv 2410.13839](https://arxiv.org/abs/2410.13839) | Predict several codec tokens, verify | Fits multi-codebook codecs |
| [Principled coarse-grained acceptance, arXiv 2511.13732](https://arxiv.org/abs/2511.13732) | Correct acceptance rules for speech tokens | Quality-safety of the speed-up |

None of these change licenses; they are inference accelerations. For Auraloom the
natural use is accelerating the Zonos LM step (Stage 1 concluded the LM dominates
the first-chunk time) or a future own engine. Whether the acceptance rate is good
enough on a 100M-active MoE is **UNVERIFIED** - it needs a measurement, not an
assumption.

---

## 4. Architectures that start playback before the whole phrase is generated

| System | What starts early | Published figure | Correct label | Source |
|---|---|---|---|---|
| VoXtream3 | Audio frames from the first word | 20 ms first-packet, RTF 0.091 on RTX 3090 | **First Packet (FPL)** | [repo benchmark](https://github.com/herimor/voxtream) |
| VoXtream v1 paper | First audio packet on a "modern GPU" | 102 ms | **First Packet** | [2509.15969](https://arxiv.org/abs/2509.15969) |
| Qwen3-TTS | First audio packet after one character | 97 ms | **First Packet / TTFA claim** (hardware unspecified) | [HF card](https://huggingface.co/Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice) |
| CosyVoice 2 | Bi-streaming first packet | 150 ms | **First Packet claim** | [HF card](https://huggingface.co/FunAudioLLM/CosyVoice2-0.5B) |
| MOSS-TTS-Realtime | First byte for voice agents | 180 ms TTFB; LLM first sentence + TTFB = 377 ms | **TTFB claim** | [HF card](https://huggingface.co/OpenMOSS-Team/MOSS-TTS) |
| X2Streaming-TTS | First audio token | 15.8 ms median single request; 260.8 ms at 128 concurrent | **TTFT** | [2608.18661](https://arxiv.org/abs/2608.18661) |
| Zonos prefix prototype | Audio while LM still generating | TTFA ~300 ms; T6 536–672 ms; T7 ~1.56 s | **TTFA / T6 / T7 separately** | [Stage 1](REPORTS/STAGE_1_ZONOS_PREFIX_STREAMING.md) §E–J |
| SeamlessStreaming | Simultaneous speech translation while source speech continues | ~2 s | **E2E translation latency claim** (not TTS-only) | [2312.05187](https://arxiv.org/abs/2312.05187) |

Reading: every system that starts early is doing it by keeping **state** across
frames and committing to a **bounded lookahead**. The architectural choice is
where to put the lookahead: in the LM (`hold_back`, ramp), in the text chunker
(streaming text), or in the buffer in front of the device.

---

## 5. Candidate solutions

Legend for cards: **Code** = repository licence; **Weights** = model checkpoint
licence; **Commercial** = restrictions beyond attribution.

### 5.1 Qwen3-TTS (0.6B / 1.7B)

| Field | Value |
|---|---|
| **Name** | Qwen3-TTS (`Qwen3-TTS-12Hz-0.6B/1.7B-Base`, `-CustomVoice`, `-VoiceDesign`) |
| **Primary source** | [HF: Qwen3-TTS-12Hz-1.7B-CustomVoice](https://huggingface.co/Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice); [arXiv 2601.15621](https://arxiv.org/abs/2601.15621) |
| **Architecture** | Discrete multi-codebook LM with a 12 Hz speech tokenizer; "Dual-Track hybrid streaming" for both streaming and non-streaming generation |
| **RU/ES** | Yes - RU and ES are among the 10 languages listed |
| **Streaming** | Yes (model card marks Streaming ✅ for all released variants) |
| **Latency** | **CLAIMED** "first audio packet immediately after a single character ... end-to-end synthesis latency as low as 97 ms". This is a first-packet/TTFA claim, hardware not stated. No playback-start claim. UNVERIFIED locally |
| **GPU/memory** | 0.6B and 1.7B params; BF16 weights ~1.2/3.4 GB. Fits the 16 GB RTX 5080 (**ESTIMATED** from size; not run) |
| **Code licence** | Apache-2.0 per the HF card's model family; the GitHub repo `QwenLM/Qwen3-TTS` was not separately audited in this session |
| **Weights licence** | Apache-2.0 (HF card) |
| **Commercial restrictions** | None in the licence beyond Apache-2.0 obligations. Voice-cloning rights remain the deployer's responsibility |
| **Pros** | RU+ES, streaming, permissive weights, small models, 3 s rapid clone on the Base model, active ecosystem (vLLM-Omni support) |
| **Cons** | Very new (2026); RU/ES quality not independently measured; only offline vLLM support per card at the time of reading; streaming API semantics must be checked in code |
| **Suitability** | **High** - the best licence-compatible streaming multilingual candidate to benchmark next alongside Zonos. Decision belongs to the owner |

### 5.2 MOSS-TTS family

| Field | Value |
|---|---|
| **Name** | MOSS-TTS (8B Delay), MOSS-TTS-Local-Transformer (1.7B), MOSS-TTS-Realtime (1.7B), MOSS-TTSD, MOSS-VoiceGenerator |
| **Primary source** | [HF: OpenMOSS-Team/MOSS-TTS](https://huggingface.co/OpenMOSS-Team/MOSS-TTS); [arXiv 2603.18090](https://arxiv.org/abs/2603.18090); [GitHub](https://github.com/OpenMOSS/MOSS-TTS) |
| **Architecture** | `MossTTSDelay`: single Transformer, (n_vq+1) heads, delay scheduling. `MossTTSLocal`: global latent + local Transformer, time-synchronous RVQ blocks (streaming-friendly). `MossTTSRealtime`: hierarchical text-audio context for voice agents |
| **RU/ES** | Yes - RU and ES among 20 languages |
| **Streaming** | Realtime variant: incremental synthesis. Local: described as streaming-friendly. Delay: long-context production model |
| **Latency** | **CLAIMED** MOSS-TTS-Realtime TTFB 180 ms; LLM first sentence + TTFB 377 ms. TTFB = first byte, not playback start |
| **GPU/memory** | 8B ≈ 16 GB BF16 weights alone → does **not** fit 16 GB comfortably with activations (**ESTIMATED**); 1.7B ≈ 3.4 GB fits |
| **Code licence** | Apache-2.0 (project); GitHub repo not separately audited in this session |
| **Weights licence** | Apache-2.0 (HF card) |
| **Commercial restrictions** | None in the licence beyond Apache-2.0 |
| **Pros** | RU+ES, Apache-2.0, dedicated realtime 1.7B model, strong published Seed-TTS-eval numbers |
| **Cons** | 8B flagship is too large for the 5080; TTFB is a vendor claim; RU/ES quality unmeasured; "streaming-friendly" ≠ a streaming API on every variant |
| **Suitability** | **High for the 1.7B Local/Realtime variants** as an evaluation candidate; the 8B variant is out of local budget |

### 5.3 CosyVoice 2 / CosyVoice 3

| Field | Value |
|---|---|
| **Name** | CosyVoice2-0.5B, Fun-CosyVoice3-0.5B-2512 |
| **Primary source** | [arXiv 2412.10117](https://arxiv.org/abs/2412.10117); [HF CosyVoice2-0.5B](https://huggingface.co/FunAudioLLM/CosyVoice2-0.5B); [arXiv 2505.17589](https://arxiv.org/abs/2505.17589) |
| **Architecture** | LLM over supervised semantic tokens + chunk-aware flow-matching acoustic model + vocoder; bi-streaming with KV cache and SDPA |
| **RU/ES** | Yes - 9 languages incl. RU/ES (CosyVoice 3 card) |
| **Streaming** | Yes - text-in and audio-out streaming, dedicated `inference_*` generators |
| **Latency** | **CLAIMED** "latency as low as 150 ms" (first packet). **Local MEASURED**: CosyVoice 3 TTFA 2.1–6.0 s, RTF 0.81–1.99 on this RTX 5080 (`ROADMAP.md` §11) - a >10× gap vs the claim. This is the strongest warning against trusting vendor latency |
| **GPU/memory** | 0.5B ≈ 1 GB BF16; fits easily (**ESTIMATED**) |
| **Code licence** | Apache-2.0 |
| **Weights licence** | Apache-2.0 (HF card) |
| **Commercial restrictions** | None in the licence. The repo's own audit notes checkpoint coverage of dependencies must be proven (`RESEARCH_INDEX.md`) |
| **Pros** | Permissive, RU/ES listed, true bi-streaming design, small |
| **Cons** | Locally measured latency is far from the claim; RU/ES go through an English-centric frontend per the repo's audit; ES quality with a RU prompt was poor (`ROADMAP.md` §11) |
| **Suitability** | **Medium** - good licence and design reference; local latency must be re-measured before any recommendation |

### 5.4 Chatterbox Multilingual

| Field | Value |
|---|---|
| **Name** | Resemble AI Chatterbox (Multilingual) |
| **Primary source** | [HF: ResembleAI/chatterbox](https://huggingface.co/ResembleAI/chatterbox); [GitHub](https://github.com/resemble-ai/chatterbox) |
| **Architecture** | LLM-based zero-shot TTS with voice cloning and emotion control; multilingual model (23 languages) |
| **RU/ES** | Yes - Russian and Spanish are in the 23-language list |
| **Streaming** | **No documented streaming API** on the model card; the repo's TTS research also recorded no streaming. UNVERIFIED whether a chunked workaround exists |
| **Latency** | UNVERIFIED; no first-packet figure published |
| **GPU/memory** | 0.5B class (per model listing) ≈ 1 GB BF16; fits (**ESTIMATED**) |
| **Code licence** | MIT |
| **Weights licence** | MIT |
| **Commercial restrictions** | None in the licence. Built-in watermarking is a product consideration |
| **Pros** | Fully MIT, RU/ES, strong cloning quality reputation |
| **Cons** | Not a streaming architecture - it would need a prefix decoder of its own; latency unproven |
| **Suitability** | **Medium-low for live translation**, high for offline Voice Studio |

### 5.5 VoXtream 3

| Field | Value |
|---|---|
| **Name** | VoXtream3 (also VoXtream, 2, 2.1, 2.5) |
| **Primary source** | [GitHub herimor/voxtream](https://github.com/herimor/voxtream); [arXiv 2509.15969](https://arxiv.org/abs/2509.15969); [arXiv 2612.07804](https://arxiv.org/abs/2612.07804) |
| **Architecture** | Fully autoregressive phoneme→audio-token full-stream TTS; monotonic alignment with limited lookahead; depth transformer; Mimi codec (80 ms frames); llama.cpp/GGUF CPU path |
| **RU/ES** | Yes in VoXtream3 - 80 languages incl. Russian and Spanish, prompt voice in any language |
| **Streaming** | Yes - full streaming (text word-by-word, audio frame-by-frame) |
| **Latency** | **MEASURED (external)** FPL 20 ms, RTF 0.091 on RTX 3090 for VoXtream3; paper v1 **CLAIMED** 102 ms first-packet. These are first-packet numbers, not playback start |
| **GPU/memory** | 3 GB VRAM; prompt enhancement +2 GB (repo) - fits 16 GB easily |
| **Code licence** | MIT (Apache-2.0 for the CSM depth transformer in versions < 2.5) |
| **Weights licence** | **CC BY-NC 4.0** - non-commercial, "due to constraints from training data (e.g. Emilia)" |
| **Commercial restrictions** | **Yes: no commercial use of the weights.** A separate licence from the authors would be required |
| **Pros** | Technically the best-matched streaming design for live translation; RU/ES; tiny VRAM; CPU realtime; active project |
| **Cons** | Weights are non-commercial; RU/ES quality unmeasured independently; the NC restriction is exactly the kind that blocks shipping |
| **Suitability** | **Research/reference architecture only** for a commercial product; could be used to study streaming behaviour. Not shippable as-is |

### 5.6 Zonos3-Mini (incumbent interim base)

| Field | Value |
|---|---|
| **Name** | Zyphra ZONOS3-Mini / ZONOS3-Mini-hf |
| **Primary source** | [HF: Zyphra/ZONOS3-Mini-hf](https://huggingface.co/Zyphra/ZONOS3-Mini-hf); [GitHub Zyphra/ZONOS3-Mini](https://github.com/Zyphra/ZONOS3-Mini); [Stage 1 report](REPORTS/STAGE_1_ZONOS_PREFIX_STREAMING.md) |
| **Architecture** | AR multi-codebook LM (MoE, 100M active / ~800M total per Zyphra's description) + stateful neural codec with iSTFT head; delayed codebook rows; prefix decoder with ramp 1-2-4-8-15 |
| **RU/ES** | Yes - exercised in Stage 1 (RU short/medium/long, ES short/medium) |
| **Streaming** | Upstream yes; installed HF port only via the Stage 1 prototype |
| **Latency** | **MEASURED (local)**: baseline TTFA P50 1106/1520/1639 ms (RU S/M/L), ES 940/1631 ms; prefix prototype TTFA ~300 ms; first fragment 66.7 ms; early partial decode ~90 ms; T6 536–672 ms; T7 ~1.56 s (route 920 ms); adaptive buffer 167 ms pre-roll, 0 underrun |
| **GPU/memory** | ~5.4 GB VRAM measured in Stage 1 runs |
| **Code licence** | Upstream MIT; HF port Apache-2.0 |
| **Weights licence** | Apache-2.0 |
| **Commercial restrictions** | None in the licence. Voice-reference rights are separate |
| **Pros** | Proven locally, permissive, small, fast with prefix decode, already integrated |
| **Cons** | "Interim base", not a goal; quality average; no server streaming API; needs the Streaming Engine for production |
| **Suitability** | **Current basis** - continue Stage 1 integration; not the long-term target |

### 5.7 XTTS-v2

| Field | Value |
|---|---|
| **Name** | Coqui XTTS-v2 |
| **Primary source** | [HF: coqui/XTTS-v2](https://huggingface.co/coqui/XTTS-v2); [coqui-tts GitHub](https://github.com/idiap/coqui-ai-TTS) |
| **Architecture** | GPT-style AR at 21.53 Hz over discrete codes + HiFi-GAN vocoder; dual text/speaker conditioning |
| **RU/ES** | Yes - 17 languages incl. Russian and Spanish |
| **Streaming** | Streaming output exists (chunked), but it is not a full bi-streaming architecture |
| **Latency** | **UNVERIFIED/ESTIMATED**: historical local numbers 186–191 ms TTFA at medium confidence, no raw data (`RESEARCH_INDEX.md`, `XTTS_HISTORICAL_PERFORMANCE_AUDIT.md`) |
| **GPU/memory** | ~2 GB class; fits (**ESTIMATED**) |
| **Code licence** | MPL-2.0 (coqui-tts) |
| **Weights licence** | **CPML** - non-commercial |
| **Commercial restrictions** | **Yes.** No commercial use of the weights; distillation needs written permission; the rights holder is UNVERIFIED (`ROADMAP.md` Stage 2) |
| **Pros** | Good multilingual quality, mature integration, RU/ES |
| **Cons** | Weights non-commercial; owner excluded XTTS from commercial configs; rights holder unknown |
| **Suitability** | **Research only** for the commercial product |

### 5.8 VibeVoice (Microsoft)

| Field | Value |
|---|---|
| **Name** | VibeVoice / VibeVoice-Realtime-0.5B |
| **Primary source** | [GitHub microsoft/VibeVoice](https://github.com/microsoft/VibeVoice); [HF microsoft/VibeVoice-Realtime-0.5B](https://huggingface.co/microsoft/VibeVoice-Realtime-0.5B) |
| **Architecture** | LLM-based long-form conversational TTS; Realtime-0.5B supports streaming text input |
| **RU/ES** | **UNVERIFIED** - not advertised on the card |
| **Streaming** | Yes for Realtime-0.5B (streaming text input) |
| **Latency** | UNVERIFIED in this session |
| **GPU/memory** | 0.5B class ≈ 1 GB; fits (**ESTIMATED**) |
| **Code licence** | MIT |
| **Weights licence** | MIT |
| **Commercial restrictions** | None in the licence |
| **Pros** | MIT code and weights, streaming realtime variant, active project |
| **Cons** | RU/ES not documented; quality for Auraloom's languages unknown |
| **Suitability** | **Low until RU/ES is verified**; the licence is ideal |

### 5.9 SeamlessM4T v2 / SeamlessStreaming (translation research)

| Field | Value |
|---|---|
| **Name** | Meta SeamlessM4T v2 / SeamlessStreaming |
| **Primary source** | [HF: facebook/seamless-m4t-v2-large](https://huggingface.co/facebook/seamless-m4t-v2-large); [arXiv 2312.05187](https://arxiv.org/abs/2312.05187) |
| **Architecture** | Multilingual speech/text translation (UnitY2), EMMA monotonic attention for simultaneous input; streaming S2ST/S2TT |
| **RU/ES** | In the ~100-language family; RU and ES are expected to be covered, but the exact tag list was **not re-verified** in this session |
| **Streaming** | Yes - SeamlessStreaming |
| **Latency** | **CLAIMED** ~2 s simultaneous translation latency (paper/blog), not TTS playback start |
| **GPU/memory** | Large model; VRAM UNVERIFIED |
| **Code licence** | MIT for the Seamless Communication code (per project)
| **Weights licence** | **CC-BY-NC-4.0** for SeamlessM4T v2; the W2v-BERT 2.0 encoder is MIT (HF discussion) |
| **Commercial restrictions** | **Yes - non-commercial weights** |
| **Pros** | The only published massively multilingual simultaneous S2ST reference; RU/ES in scope; direct architecture evidence for streaming translation |
| **Cons** | Non-commercial; ~2 s latency; large; quality for RU↔ES not benchmarked |
| **Suitability** | **Research reference only**; useful to study EMMA-style policies, not to ship |

### 5.10 Brief: other models

| Model | Primary source | RU/ES | Code / weights | Commercial | Why not a top candidate |
|---|---|---|---|---|---|
| IndexTTS-2 (1.5B) | [HF IndexTeam/IndexTTS-2](https://huggingface.co/IndexTeam/IndexTTS-2) | UNVERIFIED | Apache/MIT code; **bilibili Model Use License** weights | Restricted; separate commercial authorization above a MAU threshold | Weights licence, no streaming proof |
| Fish Audio S1-mini (0.5B) | [HF fishaudio/s1-mini](https://huggingface.co/fishaudio/s1-mini) | UNVERIFIED | Code conditional; **weights CC-BY-NC-SA-4.0** | **Non-commercial** | Weights non-commercial |

---

## 6. Streaming RU→ES and ES→RU voice translation feasibility

### 6.1 Verdict

**Technically feasible as a cascade today; not proven at 500 ms, and not benchmarkable
on a standard direct RU↔ES test set.**

The product path is already ASR → MT → TTS (`Documentation/README.md`). For
streaming translation the three stages must each become incremental:

| Stage | Current Auraloom component | Streaming option | Evidence |
|---|---|---|---|
| ASR | faster-whisper | SimulStreaming (Whisper AlignAtt + LocalAgreement interface), Whisper-Streaming | [ufal/SimulStreaming](https://github.com/ufal/SimulStreaming), [arXiv 2307.14743](https://arxiv.org/abs/2307.14743) |
| MT RU↔ES | opus-mt | Partial-hypothesis MT with wait-k / LocalAgreement; or LLM with R/W policy | [opus-mt-ru-es](https://huggingface.co/Helsinki-NLP/opus-mt-ru-es), [opus-mt-es-ru](https://huggingface.co/Helsinki-NLP/opus-mt-es-ru), [arXiv 2310.14853](https://arxiv.org/abs/2310.14853) |
| TTS | Zonos (prefix) | Prefix/bistream (Zonos, Qwen3-TTS, CosyVoice2, MOSS) | §2–§5 |
| All-in-one | - | SeamlessStreaming (~2 s, NC weights) | [arXiv 2312.05187](https://arxiv.org/abs/2312.05187) |

### 6.2 What is proven

- `opus-mt-ru-es` and `opus-mt-es-ru` exist and are **CC-BY-4.0** (commercial use
  allowed with attribution). Note the documented discrepancy: HF metadata says
  CC-BY-4.0 while the Opus-MT repo has also been described as Apache-2.0
  ([issue #117](https://github.com/Helsinki-NLP/Opus-MT/issues/117)) - treat the
  precise terms as needing a legal pin.
- Streaming ASR and simultaneous MT are established research with open code
  (SimulStreaming, whisper_streaming, wait-k).
- Streaming TTS with RU/ES exists (§5).
- The MT licences in the current project were re-checked in 2026-12-08:
  "49 Apache-2.0, 3 CC-BY-4.0; attribution included" (`ROADMAP.md` Stage 7).

### 6.3 What is not proven

- **No standard direct RU↔ES speech-translation benchmark.** CoVoST 2 has RU and ES
  but only in the X→en and en→X directions
  ([arXiv 2007.10310](https://arxiv.org/abs/2007.10310)). MuST-C is English-source
  ([MuST-C paper](https://aclanthology.org/2019.iwslt-1.16/)). A RU↔ES evaluation
  therefore needs a composed cascade (ASR WER + MT BLEU/COMET + TTS) or a custom
  parallel set.
- **Streaming MT quality on partial RU/ES hypotheses** is unmeasured here.
- **ES↔RU TTS with cross-lingual voice cloning** was only checked by ASR
  round-trip; CosyVoice gave 9/10 unrecognised Spanish sentences with a Russian
  prompt (`ROADMAP.md` §11).

### 6.4 Latency budget (honest)

Using the repo's pre-measured ASR/MT/output range 291–777 ms (`Documentation/README.md`
via `TTS_END_TO_END_LATENCY.md`) and the Stage 1 TTS numbers:

| Path | Model TTFA | ASR+MT+output | Route/device | Playback start (approx.) | Label |
|---|---|---|---|---|---|
| Zonos baseline | 1106–1639 ms | 291–777 ms | 267 ms (old estimate) | ≳ 1.7–2.7 s | **DERIVED** |
| Zonos prefix | ~300 ms | 291–777 ms | 267 ms (old estimate) | ≳ 0.9–1.3 s | **DERIVED** |
| Zonos prefix | ~300 ms | 291–777 ms | 800–1600 ms (Stage 1 measured route) | ≳ 1.4–2.7 s | **DERIVED** |
| Vendor first-packet TTS | 97–180 ms | 291–777 ms | 267 ms | ≳ 0.7–1.2 s | **DERIVED**; model claims not local |

Conclusion: even a zero-decode-cost TTS would not give 500 ms playback start with
the current ASR/MT cost. The 500 ms target is only reachable if ASR/MT are cut to
~100–150 ms and the playback route is ~150–250 ms, or if the architecture changes
to something that overlaps these stages. That is an architecture decision for the
owner.

---

## 7. Preserving timbre, intonation and naturalness under streaming

### 7.1 Timbre (speaker identity)

- Timbre is preserved by **fixed conditioning**: speaker embedding or reference
  codes are computed once and reused for every chunk (XTTS dual conditioning,
  CosyVoice speaker embedding, Zonos speaker rows, Qwen3-TTS reference codes).
- Streaming does not inherently degrade timbre if conditioning is frozen; the
  risk is **conditioning drift** across chunks or re-encoding of the reference.
- Evidence: Stage 1 kept the same prompt for stream and whole decode; SNR 40–54 dB
  between them shows waveform continuity, but SNR is not a timbre metric
  (`STAGE_1_ZONOS_PREFIX_STREAMING.md` §E).
- Speaker-similarity metrics (SECS/SIM) are reported in model benchmarks, e.g.
  CosyVoice2 65.9 EN and MOSS 70.86 EN ([MOSS-TTS HF](https://huggingface.co/OpenMOSS-Team/MOSS-TTS) table).
  They are objective proxies, not listening.

### 7.2 Intonation and prosody

- Limited lookahead is the core trade-off: a streaming model decides stress and
  boundary before it sees the rest of the phrase. The 2026 work is explicitly
  about this: prosodic-boundary-aware post-training
  ([2603.06444](https://arxiv.org/abs/2603.06444)), bounded-context hierarchical
  codec modelling ([2609.08703](https://arxiv.org/abs/2609.08703)), and
  speech-state inheritance across segments
  ([2608.18661](https://arxiv.org/abs/2608.18661)).
- Chunk boundaries are a known source of local prosodic defects (misplaced
  stress, unnatural pauses, flattened intonation) that utterance-level metrics
  miss ([EMNLP 2026 paper](https://aclanthology.org/2026.emnlp-main.1229.pdf)).
- The Stage 1 adaptive buffer (167 ms pre-roll, 0 underrun) is a **playback**
  fix, not a prosody fix: it prevents starvation, not flat intonation.

### 7.3 Naturalness

- Objective proxies in use: WER/CER, speaker similarity, UTMOS
  (Seed-TTS-eval tables in the model cards), SNR/seam checks (Stage 1).
- Subjective: TTS Arena V2 blind pairwise votes
  ([HF Space](https://huggingface.co/spaces/TTS-AGI/TTS-Arena-V2), [HF blog](https://github.com/huggingface/blog/blob/main/arena-tts.md))
  and the Open TTS Leaderboard
  ([HF blog](https://huggingface.co/blog/open-tts-leaderboard)).
- **Auraloom has no human listening test yet** for the streamed output; the WAVs
  exist but were not listened to (`STAGE_1_ZONOS_PREFIX_STREAMING.md` §E, §N).
  This is the biggest quality gap, and it cannot be closed by more SNR numbers.

### 7.4 Practical implications

- Preserve timbre: cache speaker conditioning; never re-encode the prompt per chunk.
- Preserve prosody: choose the chunk policy by prosodic boundary, not by fixed
  milliseconds; keep the largest lookahead the latency budget allows; prefer
  models trained with streaming-aware prosody objectives.
- Preserve naturalness: verify with human listening on RU and ES, blind, using the
  project's own reference voices.

---

## 8. Is ~500 ms Playback Start feasible?

The honest answer: **TTFA ≤ 500 ms is proven locally; Playback Start ≤ 500 ms is
not.**

| Layer | Value | Label | Source |
|---|---|---|---|
| Model TTFA, Zonos baseline | 1106–1639 ms P50 | **MEASURED (local)** | Stage 1 §B |
| Model TTFA, Zonos prefix | ~300 ms P50 (early partial ~90 ms) | **MEASURED (local)** | Stage 1 §E |
| First chunk ready, prefix | ~320 ms P50 | **MEASURED (local)** | Stage 1 §E |
| T6 device accepted, prefix | 536–672 ms | **MEASURED (local)** | Stage 1 §J |
| T7 audible, prefix | ~1558 ms (route 920 ms) | **MEASURED (local, 1 run)** | Stage 1 §J |
| Route latency | 267 ms (old estimate) vs 800–1600 ms (Stage 1 config) | **ESTIMATED / MEASURED** | `TTS_REAL_PLAYBACK_MEASUREMENTS.md`; Stage 1 §J |
| Vendor first packet, Qwen3-TTS | 97 ms | **CLAIMED** | HF card |
| Vendor first packet, CosyVoice2 | 150 ms | **CLAIMED** | HF card |
| Vendor TTFB, MOSS-TTS-Realtime | 180 ms | **CLAIMED** | HF card |
| VoXtream3 FPL | 20 ms, RTX 3090 | **MEASURED (external)** | GitHub benchmark |
| X2Streaming-TTS TTFT | 15.8 ms (128 concurrent: 260.8 ms) | **MEASURED (external)** | arXiv 2608.18661 |

**What would have to be true for 500 ms audible start:**
1. TTS first chunk ≤ ~150–200 ms (plausible: prefix ~300 ms, vendor claims lower);
2. prebuffer ≤ ~100 ms with no underrun (Stage 1 needed 167 ms adaptive);
3. device + route ≤ ~150–200 ms (the 267 ms old estimate is already over; the
   Stage 1 route was 0.8–1.6 s);
4. ASR/MT near zero for the live-translation path (currently 291–777 ms) - or the
   pipeline overlaps them.

The repo's own Stage 1 conclusion is the same: TTFA and T6 can reach ~300/~550 ms,
but the audible start depends on the real route and "500 ms remains a goal, not a
fact" (`STAGE_1_ZONOS_PREFIX_STREAMING.md` §H, question 10).

No vendor publishes a **Playback Start** number for a Windows/VB-CABLE-like route.
Anyone quoting 97–180 ms as "playback start" is conflating first packet with
audible start.

---

## 9. Licences: code vs weights

### 9.1 Matrix

| Model | Code licence | Weights licence | Commercial use | Provenance notes |
|---|---|---|---|---|
| Zonos3-Mini | MIT upstream / Apache-2.0 HF port | Apache-2.0 | Yes | Zyphra; training-data provenance not itemised (UNVERIFIED) |
| Qwen3-TTS | Apache-2.0 (HF family; repo not re-audited) | Apache-2.0 | Yes | Qwen; data provenance UNVERIFIED |
| MOSS-TTS | Apache-2.0 (project) | Apache-2.0 | Yes | OpenMOSS; data provenance UNVERIFIED |
| CosyVoice2/3 | Apache-2.0 | Apache-2.0 | Yes | Data provenance UNVERIFIED; checkpoint coverage of dependencies to be proven (repo audit) |
| Chatterbox | MIT | MIT | Yes | Resemble AI |
| VibeVoice | MIT | MIT | Yes | Microsoft |
| VoXtream3 | MIT | **CC BY-NC 4.0** | **No** | Explicit: training data constraints (Emilia) |
| XTTS-v2 | MPL-2.0 | **CPML** | **No** | Rights holder UNVERIFIED (Coqui ceased) |
| SeamlessM4T v2 | MIT (Seamless repo) | **CC-BY-NC-4.0** | **No** | Encoder W2v-BERT 2.0 is MIT |
| Fish S1-mini | Conditional | **CC-BY-NC-SA-4.0** | **No** | Fish Audio |
| IndexTTS-2 | Apache/MIT | **bilibili Model Use License** | Restricted | Separate commercial authorization above a MAU threshold |
| opus-mt RU↔ES | Apache-2.0 (tooling) | **CC-BY-4.0** | Yes (attribution) | Helsinki-NLP; licence metadata discrepancy noted |

### 9.2 Reading the matrix

- **Permissive code is not permission.** Five of the most interesting streaming
  systems are non-commercial at the weights layer (VoXtream, XTTS, Seamless,
  Fish, IndexTTS).
- **Apache-2.0 is not a warranty of provenance.** Apache-2.0 grants copyright and
  patent licences from the licensor and disclaims warranties; it says nothing
  about whether the training data was lawful or whether the output is
  non-infringing. Weight provenance must be treated separately, as the repo's
  LEGAL dossier already does (`Documentation/LEGAL/README.md`).
- **Voice reference rights are a separate licence layer** from the model: the
  18 WAV prompts, user voice samples and cloned voices need consent/provenance
  regardless of the TTS licence (`ROADMAP.md` Stage 7).
- **Attribution obligations** follow CC-BY (opus-mt) and Apache-2.0 (NOTICE
  files), and the repo already records that notices are incomplete.

### 9.3 Biggest licence risk for Auraloom

**The weights layer - specifically non-commercial weights already in or near the
stack (XTTS CPML), plus the temptation of the strongest streaming model
(VoXtream3, CC BY-NC 4.0) - and, independently, the rights to the voice
reference material.** The code licences (MIT/Apache/MPL) are largely fine; the
checkpoint and voice layers are what block commercial release.

No legal advice is given here; the decision is the owner's and, where needed, a
lawyer's.

---

## 10. Active GitHub projects, papers and benchmarks

### 10.1 GitHub projects

| Project | Link | Why it matters |
|---|---|---|
| Zyphra/Zonos (+ ZONOS3-Mini) | https://github.com/Zyphra/Zonos | Incumbent; upstream prefix decoder (MIT) |
| Zyphra/ZONOS3-Mini | https://github.com/Zyphra/ZONOS3-Mini | Upstream streaming implementation `77a3baf` |
| QwenLM/Qwen3-TTS | https://github.com/QwenLM/Qwen3-TTS | Apache-2.0 RU/ES streaming candidate |
| OpenMOSS/MOSS-TTS | https://github.com/OpenMOSS/MOSS-TTS | Apache-2.0 RU/ES family |
| FunAudioLLM/CosyVoice | https://github.com/FunAudioLLM/CosyVoice | Bi-streaming reference |
| resemble-ai/chatterbox | https://github.com/resemble-ai/chatterbox | MIT RU/ES cloning |
| herimor/voxtream | https://github.com/herimor/voxtream | Full-stream reference; NC weights |
| microsoft/VibeVoice | https://github.com/microsoft/VibeVoice | MIT streaming realtime variant |
| X-Square-Robot/X2Streaming-TTS | https://github.com/X-Square-Robot/X2Streaming-TTS | Causal token-level streaming reference |
| ufal/SimulStreaming | https://github.com/ufal/SimulStreaming | Streaming ASR + translation for the cascade |
| ufal/whisper_streaming | https://github.com/ufal/whisper_streaming | LocalAgreement reference |
| meshoklv/ru-speech-bench | https://github.com/meshoklv/ru-speech-bench | 21 Russian speech engines with licence audit |

### 10.2 Papers

- Streaming TTS: [VoXtream 2509.15969](https://arxiv.org/abs/2509.15969),
  [X2Streaming-TTS 2608.18661](https://arxiv.org/abs/2608.18661),
  [CosyVoice2 2412.10117](https://arxiv.org/abs/2412.10117),
  [Qwen3-TTS 2601.15621](https://arxiv.org/abs/2601.15621),
  [MOSS-TTS 2603.18090](https://arxiv.org/abs/2603.18090),
  [S5-TTS 2606.21882](https://arxiv.org/abs/2606.21882),
  [prosodic-boundary streaming 2603.06444](https://arxiv.org/abs/2603.06444),
  [TontaubeV1 2609.08703](https://arxiv.org/abs/2609.08703).
- Speculative decoding: [VADUSA 2410.21951](https://arxiv.org/abs/2410.21951),
  [SSD 2505.15380](https://arxiv.org/abs/2505.15380),
  [multi-token prediction 2410.13839](https://arxiv.org/abs/2410.13839),
  [coarse-grained acceptance 2511.13732](https://arxiv.org/abs/2511.13732).
- Streaming translation: [Seamless 2312.05187](https://arxiv.org/abs/2312.05187),
  [Whisper-Streaming 2307.14743](https://arxiv.org/abs/2307.14743),
  [wait-k 2310.14853](https://arxiv.org/abs/2310.14853).
- Data: [CoVoST 2 2007.10310](https://arxiv.org/abs/2007.10310).

### 10.3 Benchmarks

| Benchmark | What it measures | Link | Caveat |
|---|---|---|---|
| Seed-TTS-eval | WER/CER + speaker similarity | Tables in [MOSS-TTS HF](https://huggingface.co/OpenMOSS-Team/MOSS-TTS) | English/Chinese-centric; not RU/ES |
| TTS Arena V2 | Human pairwise preference | https://huggingface.co/spaces/TTS-AGI/TTS-Arena-V2 | Crowd votes, not a controlled MOS |
| Open TTS Leaderboard | Multilingual objective evaluation | https://huggingface.co/blog/open-tts-leaderboard | Metric proxies |
| ru-speech-bench | 21 Russian speech engines | https://github.com/meshoklv/ru-speech-bench | Third-party benchmark; methodology must be read |
| Auraloom Stage 1 harness | TTFA/T6/T7/SNR/underrun | `experiments/zonos_prefix_streaming` | N is small (2–3 per phrase for the prototype) |

---

## 11. Grouping

### 11.1 Usable now (commercially, licence-clean)

| Item | Why |
|---|---|
| **Zonos3-Mini (Apache-2.0)** | Already installed; prefix streaming prototype proven locally |
| **Qwen3-TTS 0.6B/1.7B (Apache-2.0)** | RU/ES + streaming, small; needs local benchmark |
| **MOSS-TTS-Local/Realtime 1.7B (Apache-2.0)** | RU/ES + realtime; needs local benchmark |
| **CosyVoice2/3 (Apache-2.0)** | RU/ES + bi-streaming; local latency poor so far |
| **Chatterbox (MIT)** | RU/ES cloning for offline Voice Studio; no streaming |
| **VibeVoice (MIT)** | Streaming realtime variant; RU/ES unverified |
| **opus-mt RU↔ES (CC-BY-4.0)** | MT layer for the cascade |
| **Piper (MIT)** | CPU fallback; not a cloning-quality engine (repo `rhasspy/piper`) |

"Usable now" means the licence permits it - not that quality has been proven for Auraloom.

### 11.2 Suitable as a basis for Auraloom's own engine

| Item | Why |
|---|---|
| **Zonos prefix decoder** | MIT/Apache-2.0, already ported, stateful codec, ramp policy documented |
| **Auraloom Streaming Engine (design)** | Own scheduler/buffer/playback owner; Apache-safe surrounding components |
| **CosyVoice2 bi-streaming design** | A clean reference for text-in/audio-out chunking |
| **VoXtream full-stream design (ideas only)** | Monotonic alignment + limited lookahead is the right shape; its weights are NC |
| **X2Streaming-TTS mechanisms (ideas)** | Causal commitment + speech-state inheritance |
| **Speculative decoding (VADUSA/SSD)** | Inference acceleration, model-agnostic |

### 11.3 Research-only (not commercially usable)

| Item | Blocking licence |
|---|---|
| XTTS-v2 | CPML weights |
| VoXtream3 | CC BY-NC 4.0 weights |
| SeamlessM4T v2 / SeamlessStreaming | CC-BY-NC-4.0 weights |
| Fish S1-mini | CC-BY-NC-SA-4.0 weights |
| IndexTTS-2 | bilibili Model Use License |

### 11.4 Promising science

- Wait-k / LocalAgreement policies for streaming RU↔ES MT.
- Speculative decoding for multi-codebook AR speech.
- Prosody-aware streaming training and bounded-context hierarchical decoding.
- Speech-state inheritance across chunks.
- Prefix-decode chunk ramps and adaptive playback buffering.

---

## 12. Top 5 directions for Auraloom

These are **recommendations for the owner's decision**, not decisions.

### 12.1 Scoring criteria

| # | Criterion | Weight | What it measures |
|---|---|---|---|
| 1 | Commercial licence clarity (code **and** weights) | 25% | Can it ship? |
| 2 | RU + ES support (incl. cross-lingual cloning) | 20% | Product languages |
| 3 | Streaming / latency evidence | 20% | Measured, not claimed |
| 4 | RU/ES quality evidence (independent + listening) | 15% | Does it sound right? |
| 5 | Fit to RTX 5080 16 GB / ~32 GB RAM | 10% | Runs on the target machine |
| 6 | Integration cost and project activity | 10% | Time to value |

Scores are my judgement (**ESTIMATED**), not measurements.

### 12.2 Ranking

| Rank | Direction | Score | Why |
|---|---|---|---|
| 1 | **Benchmark Qwen3-TTS (0.6B/1.7B) streaming on the RU/ES Auraloom set** | 92/100 | Apache-2.0 code/weights, RU+ES, streaming, 3 GB class, active. Lowest licence risk with the best language fit. Must re-measure latency locally - vendor 97 ms is not local |
| 2 | **Finish Stage 1: Zonos prefix → Auraloom Streaming Engine (scheduler, buffer, single playback owner)** | 88/100 | Already MEASURED locally (TTFA ~300 ms), permissive, small. Turns a prototype into a product path; no new licence |
| 3 | **Cross-benchmark CosyVoice2/3 and MOSS-TTS 1.7B as alternates** | 84/100 | Both Apache-2.0 and RU/ES; gives an independent comparison before committing. CosyVoice's local latency is a warning, MOSS's TTFB is only a claim |
| 4 | **Measure the streaming RU↔ES cascade honestly (SimulStreaming-style ASR + opus-mt + TTS), with TTFA/First Chunk/Playback Start separated** | 78/100 | The only path to answering the 500 ms question for the real product; licences are clean; latency is the risk |
| 5 | **Long-term own voice model/data strategy (Stage 4) + clean-room engine spec (Stage 2)** | 70/100 | Strategic goal per ROADMAP; not a near-term deliverable; needs dataset rights and a resource calculation before any promise |

Deliberately **not** in the top 5 despite strong technology: VoXtream3 (weights
CC BY-NC), SeamlessStreaming (CC BY-NC), VibeVoice (RU/ES unverified) and
Chatterbox (no streaming). They stay in the research-reference group.

---

## 13. What was not verified / open questions

- No local run of Qwen3-TTS, MOSS-TTS, Chatterbox or VibeVoice: latency, VRAM and
  RU/ES quality are UNVERIFIED.
- No human listening test of any streamed output; SNR is not naturalness.
- The exact playback route latency is not reconciled (267 ms old estimate vs
  0.8–1.6 s in the Stage 1 configuration).
- `opus-mt-ru-es`/`es-ru` licence metadata has a documented discrepancy
  (CC-BY-4.0 vs Apache-2.0) that should be pinned legally.
- RU/ES MT quality on streaming partial hypotheses is unmeasured.
- No direct RU↔ES speech-translation benchmark exists; a composed evaluation is
  needed.
- GPU-memory figures for large models (MOSS 8B, Seamless) are ESTIMATED, not
  measured.

---

## Appendix A - Sources

Repo-internal:
- `Documentation/README.md`, `Documentation/ROADMAP.md`,
  `Documentation/RESEARCH_INDEX.md`,
  `Documentation/REPORTS/STAGE_1_ZONOS_PREFIX_STREAMING.md`,
  `experiments/zonos_prefix_streaming/README.md`.

External (all read 2026-12-09):
- VoXtream: https://arxiv.org/abs/2509.15969 · https://github.com/herimor/voxtream
  · https://arxiv.org/abs/2612.07804
- X2Streaming-TTS: https://arxiv.org/abs/2608.18661
- CosyVoice: https://arxiv.org/abs/2412.10117 · https://huggingface.co/FunAudioLLM/CosyVoice2-0.5B
  · https://arxiv.org/abs/2505.17589
- Qwen3-TTS: https://huggingface.co/Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice · https://arxiv.org/abs/2601.15621
- MOSS-TTS: https://huggingface.co/OpenMOSS-Team/MOSS-TTS · https://arxiv.org/abs/2603.18090
- Chatterbox: https://huggingface.co/ResembleAI/chatterbox
- VibeVoice: https://github.com/microsoft/VibeVoice · https://huggingface.co/microsoft/VibeVoice-Realtime-0.5B
- Zonos: https://huggingface.co/Zyphra/ZONOS3-Mini-hf · https://github.com/Zyphra/ZONOS3-Mini
- XTTS-v2: https://huggingface.co/coqui/XTTS-v2
- Seamless: https://huggingface.co/facebook/seamless-m4t-v2-large · https://arxiv.org/abs/2312.05187
- Fish S1-mini: https://huggingface.co/fishaudio/s1-mini
- IndexTTS-2: https://huggingface.co/IndexTeam/IndexTTS-2
- opus-mt: https://huggingface.co/Helsinki-NLP/opus-mt-ru-es · https://huggingface.co/Helsinki-NLP/opus-mt-es-ru
  · https://github.com/Helsinki-NLP/Opus-MT/issues/117
- Streaming ASR/MT: https://github.com/ufal/SimulStreaming · https://arxiv.org/abs/2307.14743
  · https://arxiv.org/abs/2310.14853
- Speculative decoding: https://arxiv.org/abs/2410.21951 · https://arxiv.org/abs/2505.15380
  · https://arxiv.org/abs/2410.13839 · https://arxiv.org/abs/2511.13732
- Prosody/quality: https://arxiv.org/abs/2603.06444 · https://arxiv.org/abs/2609.08703
  · https://aclanthology.org/2026.emnlp-main.1229.pdf
- Data/benchmarks: https://arxiv.org/abs/2007.10310 · https://github.com/meshoklv/ru-speech-bench
  · https://huggingface.co/spaces/TTS-AGI/TTS-Arena-V2 · https://huggingface.co/blog/open-tts-leaderboard
