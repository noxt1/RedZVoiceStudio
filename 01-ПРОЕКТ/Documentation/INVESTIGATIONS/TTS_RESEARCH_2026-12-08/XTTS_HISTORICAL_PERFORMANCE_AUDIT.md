# XTTS-v2 Historical Performance Audit — Auraloom / RedZ Voice Studio

- **Date of audit:** 2026-12-08
- **Scope:** read-only reconstruction of how XTTS-v2 was used in Auraloom, from git history, archived research, benchmarks, configs and documentation.
- **Repository:** `C:\Users\cyril\Downloads\123\redz_mx_soundboard`
- **Secondary source:** project memory in the Obsidian vault (`C:\Users\cyril\Documents\Obsidian\HermesVault\HermesVault\80-Память\10-Проекты\RedZ-Voice-Studio\`).
- **Constraints respected:** no downloads, no deletions, no production changes, no push/merge; repository untouched. Temporary working copy created only on `B:`.

## 0. Starting git state (recorded before any work)

| Item | Value |
|---|---|
| Branch | `perf/latency-diagnosis-2026-12-07` (verified) |
| HEAD | `8e63854f3bb6680e7de18c170a5de032fdb9eb90` |
| HEAD date | 2026-12-07 19:57:44 +0300 |
| HEAD subject | `docs(audit): measure TTS strategies for first-chunk latency (MOSS/Qwen/Zonos/overlap/MT CUDA)` |
| Tracked tree | clean |
| Untracked (pre-existing, not touched) | `01-ПРОЕКТ/Documentation/AUDIT/DEEP_AUDIT_2026-12-04/`, `01-ПРОЕКТ/Documentation/AUDIT/DEEP_AUDIT_LATENCY_MT_LICENSES_2026-12-08.md`, `01-ПРОЕКТ/Documentation/AUDIT/STORAGE_CLEANUP_2026-12-05/` |
| Stash | empty |

Evidence: `git status`, `git rev-parse HEAD`, `git log -1`, `git stash list` run on the repository at the start of the task.

---

## 1. Executive summary

1. **XTTS-v2 was the live-translation TTS from 2026-11-11 until the Apache-licensed Zonos3-Mini became `DEFAULT_ENGINE` (by 2026-12-02).** It was also the engine behind the voice bank and Voice Studio cloning. It was removed from the commercial payload in Sprint 25 (`5e09a76`, 2026-12-05) for CPML licensing reasons, but its backend code is still in the tree (`01-ПРОЕКТ/tools/tts_backends.py:630-746`) and `ENGINE_IDS` excludes it (`tts_backends.py:176-177`).
2. **XTTS was the only TTS in the project with a genuinely incremental streaming decoder.** `inference_stream` generates GPT frames step by step and decodes audio chunks through HiFiGAN with an overlap crossfade as frames become available. Measured time-to-first-audio was **~0.18–0.19 s** for 8-, 26- and 67-word texts alike (idle GPU, warmed model, 2026-11-24), and **153 ms to the first chunk at the IPC client**.
3. **Its real-time factor was 0.42–0.47** (faster than real time) for phrases of 3.2–24.8 s of audio; full synthesis of 24.84 s of audio took 11.59 s. This is why it could drive a live conversation: first chunk arrived before the phrase finished.
4. **The key integration wins were: real streaming, cached speaker conditioning, a discarded warm-up synthesis, small chunk size, and deferring quality verification to short phrases in Quality/Manual modes only.** Speaker latents cost ~1.37 s once, then ~0.03 s; warm-up removed a 5 s first-chunk penalty and a WER 0.86 → 0.14 quality cliff.
5. **Same-session comparison (2026-11-24) is unambiguous:** XTTS first sound 0.19 s vs Qwen3-TTS 0.6B 7.39 s and 1.7B 8.62 s (both non-streaming, RTF ≈ 2.2). XTTS was the only engine suitable for live use.
6. **Zonos3-Mini, the later default, is not frame-streaming:** first chunk 2.3–5.4 s under game load (median 4.855 s), RTF 0.75–1.7. The 2026-12-07 latency audit confirms the regression in first-chunk latency relative to the XTTS era.
7. **CosyVoice 3 and Chatterbox Multilingual have no measured data in the repo or vault** → `UNVERIFIED`.
8. **Raw benchmark artifacts are gone.** `out/bench_xtts.json`, `out/bench_*.log` and `out/qa_audio/*.wav` were gitignored and the whole `out/` tree is absent. The only saved XTTS-generated WAV in the repo is `01-ПРОЕКТ/tools/fixtures/outgoing_ru.wav` (3.71 s, 16 kHz, mono, PCM16). All numeric evidence below therefore comes from committed documents that summarised those raw runs.

---

## 2. Timeline (from git history)

| Date | Event | Commit |
|---|---|---|
| 2026-11-14 | Initial commit already contains XTTS (voice-bank cloning via `tools/xtts_clone.py`, `COQUI_TOS_AGREED=1`). | `d1042fc` |
| 2026-11-17 | XTTS warm-up after load, based on measurements; reverse MT beam=4. | `6878a6e` |
| 2026-11-17 | Fast/Balanced/Quality/Manual modes and real-time pipeline; `STREAM_CHUNK` default 30, mode chunks 20/30/40. | `8a36248` |
| 2026-11-20 | Short-phrase streaming: first sound 1111 → 477 ms. | `5ea6ae1` |
| 2026-11-24 | Unified `TtsBackend` layer (`XttsBackend`), Qwen3-TTS added; XTTS still the default live engine. | `18d20de` |
| 2026-11-24 | TTS benchmark: XTTS vs Qwen 0.6B/1.7B, first sound 0.19 s vs 4–9 s. | `a1625ad` (audit HEAD) |
| 2026-12-02 | Docs sync: Zonos3-Mini is `DEFAULT_ENGINE`; XTTS gated behind CPML. | `253854c` |
| 2026-12-05 | XTTS removed from the commercial product/profile. | `5e09a76` |

`git log --all --grep=xtts -i` returns 21 commits; the XTTS-relevant ones are the table above (the rest are licensing/gate commits).

---

## 3. Recovered technical configuration

### 3.1 Model and runtime

| Parameter | Value | Source |
|---|---|---|
| Model | XTTS-v2, HF repo `tts-hub/XTTS-v2` | `TTS_ENGINES.md` §2; `tts_backends.py:68-73` |
| Snapshot files | `config.json`, `vocab.json`, `hash.md5`, `model.pth` (~1.8 GB), `dvae.pth` (~360 MB), `mel_stats.pth`, `speakers_xtts.pth` | `01-ПРОЕКТ/tools/fetch_xtts.py` |
| Runtime package | Coqui `TTS` 0.28.0 (`coqui-tts`) | `TTS_BENCHMARK_2026-11-24.md` §2 |
| Python | 3.12.9 (engine venv) | same |
| PyTorch / CUDA | torch 2.11.0+cu128, CUDA 12.8, torchaudio 2.11.0+cu128 | same |
| Transformers | 4.57.3 | same |
| Device | CUDA (`model.cuda()`); CPU fallback `model.to("cpu")` in backend | `tts_backends.py:665-672` |
| Precision | Default fp32 on CUDA. No autocast/half/`torch.compile`/cudnn tuning was applied to XTTS. `bench_optimization.py` proposed an fp16 experiment; no result is recorded. | code search; `02-АРХИВ/research/bench_optimization.py` |
| Windows workaround | `torchaudio.load/save` monkey-patched to `soundfile` to avoid torchcodec → system FFmpeg dependency | `tools/xtts_clone.py:patch_torchaudio()`; `02-АРХИВ/research/bench_xtts_stream.py:38-46` |
| Output | 24 kHz mono float32; converted to int16 + base64 for IPC | `SR_TTS = 24000`; `_emit_chunk` |

### 3.2 Speaker conditioning / cloning

| Item | Value | Source |
|---|---|---|
| API | `model.get_conditioning_latents(audio_path=[reference])` → `gpt_cond_latent`, `speaker_embedding` | `tts_backends.py:_apply_reference` |
| Reference input | `workspace/reference.wav`, accepted as-is up to 45 s (assembled from 18 recorded prompts) | `TTS_ENGINES.md` §4; `PRODUCT_SPECIFICATION.md` §4.4 |
| First computation | **1.37 s** | `02-АРХИВ/research/ОТЧЁТ-ЖИВОЙ-ПЕРЕВОД.md` |
| Cached reuse | **0.03 s** per later phrase | same; vault `02-РЕШЕНИЯ.md` D10 |
| Cache invalidation | Reference signature (`_ref_sig` = path/size/mtime); `set_reference()` recomputes only when it changes | `tts_backends.py:677-698` |
| Shared across directions | Same latents used for outgoing ES and incoming RU (`language="ru"`), under one lock | `_synthesize_incoming`; `_TtsGate` |
| Reference text | Stored via `read_reference_text()` but not needed for XTTS cloning | `tts_backends.py` |

This caching was an explicit architecture decision: "Кэш голоса (`get_conditioning_latents`) один раз | 1.37 с в первый раз, 0.03 с дальше — иначе к каждой фразе +1.4 с" (vault `02-РЕШЕНИЯ.md` D10).

### 3.3 Streaming path

| Item | Value | Source |
|---|---|---|
| API | `model.inference_stream(text, lang, gpt_latent, spk_emb, stream_chunk_size=…, overlap_wav_len=2048, **params)` | `tts_backends.py:721-741` |
| Nature | True incremental decode: GPT frames generated token by token; every `stream_chunk_size` frames the accumulated latents are decoded by HiFiGAN and yielded with `handle_chunks()` overlap crossfade | `02-АРХИВ/Auraloom-previous/engine/Lib/site-packages/TTS/tts/models/xtts.py:540-622` |
| `stream_chunk_size` meaning | Number of GPT latent frames per decoded chunk (not seconds) | same |
| `overlap_wav_len` | 2048 samples of crossfade between decoded chunks (anti-seam) | same |
| Initial chunk size | 10 | `d1042fc:tools/live_translate.py` (`REDZ_STREAM_CHUNK=10`) |
| Mode chunk sizes | Fast 20, Balanced 30, Quality 40, Manual 30; env default `AURALOOM_STREAM_CHUNK=30` | `8a36248`; pre-removal `live_translate.py:497-549` |
| Effective chunk after backend layer | **10** — `XttsBackend._stream_chunk = 10` and the mode's `self.stream_chunk` is only passed in the legacy `self.tts` fallback path, never to the backend | `tts_backends.py:639,708,732`; pre-removal `live_translate.py:1456,4181-4184` |
| Chunk-size rationale | At 10 XTTS chopped syllables at chunk seams; 30 gave coherent speech, ~200 ms later first sound | pre-removal `live_translate.py:543-548` |
| First chunk audio | ~0.25 s of audio at chunk 10 | `TTS_BENCHMARK_2026-11-24.md` §4.4 |
| IPC overhead | **1 ms** (client vs backend), including base64 of PCM | `TTS_BENCHMARK` §7 |

**Important nuance:** the mode presets documented "TTS chunk 20/30/40" in the UI/log, but after the `TtsBackend` refactor (`18d20de`, 2026-11-24) the XTTS backend was hard-coded to chunk 10. The mode value continued to be logged and affected only the legacy fallback. This is a code-level fact from the pre-removal tree (`34a488a`, parent of `5e09a76`), not a documentation claim.

### 3.4 Sampling parameters and text preparation

| Stage | Value | Source |
|---|---|---|
| Warm-up synthesis | `temperature=0.75, top_p=0.86, top_k=50, speed=1.0, repetition_penalty=10.0`, chunk 10, overlap 2048 | `tts_backends.py:warmup` |
| Live tone parameters (final) | temperature cap **0.82**, top_p cap **0.92**, top_k cap **80**, speed clamped **0.93–1.0**, repetition_penalty fixed **10.0** | pre-removal `live_translate.py:557-602` |
| Earlier live tone parameters | temperature cap 0.85, top_p cap 0.94, top_k cap 90, speed 1.02, repetition_penalty 5.0 | `d1042fc:tools/live_translate.py` |
| Tone source | Tone detected from the **Russian** input text (`voice_tone.detect_tone_pair`), because translation flattens emotion | `live_translate.py` |
| Text prep | `voice_tone.apply_punctuation(text, tone)` → `voice_post.add_pauses(...)` (~220 ms pause between translated sentences) | `CHANGELOG` 2026-11-21 (5th report); `AUDIT_2026-11-19.md` |
| Sentence splitting | `enable_text_splitting` deliberately **off** in live use: it added melody but XTTS **paraphrased** text | vault `03-ПОДВОДНЫЕ-КАМНИ.md`; `04-МЕТРИКИ.md` |
| Seed | `torch.manual_seed(seed)` before each synthesis; seed = hash(text) + counter × 7919 (earlier fixed 1234) | pre-removal `_stream_speak` |
| Measured prosody effect | Punctuation by tone raised F0 range **151 → 275 Hz** with the same words | vault `04-МЕТРИКИ.md` |

### 3.5 Short vs long phrase handling

- **Threshold:** short = **≤ 6 words** (`short = len(text.split()) <= 6`).
- **Fast / Balanced** (`stream_short=True`): short phrases are also streamed, with **no** Whisper verification.
- **Quality / Manual** (`stream_short=False`): short phrases are synthesized **completely**, verified by the already-loaded Whisper (`Engine.verify`, character-similarity, threshold **0.55**), retried with a different seed up to `1 + verify_attempts` times (2 or 3 attempts), then emitted as ~0.5 s slices (`np.array_split(audio, len(audio)//12000)`).
- **Long phrases:** always streamed unverified.
- **Why:** XTTS is unreliable on short phrases (2/5 intelligible at any temperature) but reliable on long ones (2/2); verification only helped where the defect is audible.
- **Historical prefix check:** an earlier design verified only the first ~0.3 s (`PREFIX_CHECK_SEC = 0.3`). In the final code the constant is dead; verification applies to the full short phrase. The vault records the earlier reason: full verification pushed first sound from 349–425 ms to 609–4199 ms (average 1821 ms).

### 3.6 Mode presets (final)

| Mode | ASR compute | MT beam | Mode stream chunk | Verify attempts | Stream short | MT device |
|---|---|---|---|---|---|---|
| Fast | `int8_float16` | 1 | 20 | 0 | yes | CPU |
| Balanced | `int8_float16` | 1 | 30 | 1 | yes | CPU |
| Quality | `int8_float16` | 3 | 40 | 2 | no | CPU |
| Manual | `int8_float16` | 1 | 30 | 1 | no | CPU |

Source: pre-removal `live_translate.py:497-541`. MT always ran on CPU specifically to leave the whole GPU/VRAM to XTTS.

### 3.7 Concurrency, loading and shutdown

- One TTS engine loaded at a time; switching unloads the previous under the synthesis lock (`_TtsGate`).
- XTTS is **not thread-safe**; every synthesis call runs under a lock. A priority gate lets outgoing PTT speech pre-empt incoming Russian dubbing.
- Load states: `LOADING → WARMING → READY`, or `MODEL_MISSING` / `ERROR`. READY is only emitted after a successful warm-up synthesis.
- Unload measured at **80 ms** (`TTS_BENCHMARK` §4.1).
- Engine load (ASR + MT + XTTS) measured at **19–24.4 s**; XTTS alone **9.3 s** warm / **20.6 s** cold file cache; **8.5 s** in the earliest live report; **10.4 s** from `live_engine.log` in `TEST_PLAN`.

### 3.8 Voice bank / offline cloning (`tools/xtts_clone.py`)

- `TTS.api.TTS(model_name="tts_models/multilingual/multi-dataset/xtts_v2").to("cuda")`.
- `split_sentences=True` by default; 10 sampling profiles cycling temperature/top_p/top_k/speed/`split_sentences=False`/`repetition_penalty=8`.
- Each candidate re-transcribed by faster-whisper `small`; score = character similarity minus a duration penalty for rambling loops; different `torch.manual_seed(1234 + attempt*977)` per attempt.
- Chosen audio post-processed to target RMS **−18 dB**, exported at 24 kHz.
- Result: **31/31 phrases score 1.00, one 0.96**; full bank 8–15 min.
- ECAPA-TDNN voice similarity of the clone vs the user's raw recordings: **+0.401** ("recognisable"); vs a foreign voice −0.10…+0.01.

---

## 4. Measured performance (evidence tables)

### 4.1 Time to first audio (TTFA)

| Date / context | Measurement | Value | Source |
|---|---|---|---|
| 2026-11-11 live session (RTX 5080, warmed) | XTTS first sound | **340–420 ms** | `ОТЧЁТ-ЖИВОЙ-ПЕРЕВОД.md` |
| 2026-11-11 | End-to-end PTT, warm engine (ASR+MT+TTS) | **349–425 ms** | `AI_HANDOFF.md` §H (`bench_swap_latency.py`) |
| 2026-11-11 | End-to-end including ASR | **~520–800 ms** | same docs |
| 2026-11-17 runtime | First sound across modes | 451–1323 ms | `CHANGELOG` 2026-11-17 |
| 2026-11-20 | Short phrase, streamed vs full+verify | **477 ms** vs 1111 ms (median, −57 %) | `CHANGELOG` 2026-11-20 |
| 2026-11-20 | Long phrase first sound | 481 → 486 ms | same |
| 2026-11-24 benchmark, idle/warmed, direct backend | First chunk, 8 / 26 / 67 words | **186 / 182 / 191 ms** | `TTS_BENCHMARK` §4.1 |
| 2026-11-24 benchmark, IPC client | First chunk | **153 ms** | `TTS_BENCHMARK` §7 |
| 2026-11-24 single run, no separate warm-up, different punctuation | First sound | 1.15 s (reconciled in §11 of the same doc) | `TTS_ENGINES.md` §6 |
| XTTS era, under game GPU load | First sound | **~3.9 s** | `AI_HANDOFF.md` §H — attributed to XTTS-era measurements; exact run date not recorded (medium confidence) |
| XTTS era soak | p50 first sound | 835 ms incoming / 1120 ms outgoing | `AI_HANDOFF.md` §H (`tools/soak_live.py`) |

**Why the numbers differ (documented reconciliation):** the 1.15 s figure was a first synthesis after load without a separate warm-up, on a phrase with app-added punctuation/pauses; the 0.19 s figure was warmed. The 340–420 ms figure is from the earliest live build (chunk 10, different pipeline). The 3.9 s figure is under 100 % GPU load from the game.

### 4.2 Full-phrase generation time and RTF

Texts in Spanish, reference 20 s, `temperature=0.7, top_p=0.9`, warmed, 3 runs each (`TTS_BENCHMARK` §4.1):

| Text | Words | Synthesis median (min–max) | Audio produced | RTF |
|---|---|---|---|---|
| short | 8 | **1311 ms** (1308–1390) | 3.20 s | 0.42 |
| medium | 26 | **3301 ms** (3143–3805) | 7.94 s | 0.42 |
| long | 67 | **11 588 ms** (11 019–12 798) | 24.84 s | 0.47 |

Other full-phrase evidence:

- Earliest live report: streaming RTF **0.40–0.55**.
- Single IPC run (`TTS_ENGINES` §6): 2.45 s audio synthesized in 2.26 s (RTF 0.92 on that one short run), and after a switch a phrase completed in 0.69 s.
- Because RTF < 1, XTTS could synthesize faster than playback: it stayed ahead of the bridge even on long phrases.

### 4.3 Load, VRAM, RAM

| Metric | XTTS | Source |
|---|---|---|
| Load, cold process | 20.6 s | `TTS_BENCHMARK` §4.1 |
| Load, warm file cache | 9.3–9.9 s | same |
| Load in early build | 8.5 s | 2026-11-11 report |
| Warm-up synthesis | 0.2 s / 1.37 s (different runs) | `TTS_ENGINES`; `TTS_BENCHMARK` |
| Unload | 80 ms | `TTS_BENCHMARK` |
| VRAM after load (reserved / allocated) | **2246 / 1832 MB** | `TTS_BENCHMARK` §8 |
| Peak allocated | 2022 MB | same |
| RSS after load → unload | 1749 → 2185 MB | same |
| GPU utilisation during synthesis | 29.6 % avg / 91 % max | same |
| Earlier VRAM figures | ~1.8 GB; engine total ~4 GB VRAM + 4.7 GB RAM | vault `04-МЕТРИКИ.md`, `00-СОСТОЯНИЕ.md` |

### 4.4 Stability

| Evidence | Result | Source |
|---|---|---|
| 6-minute soak, 70 scenes | 0 engine errors, queue 0, dropped/cancelled 0, RSS 5.1–5.4 GB, VRAM ≈1.9 GB | `CHANGELOG` 2026-11-17; `AI_HANDOFF` |
| Model-switch cycles XTTS→Qwen 0.6B→1.7B→XTTS ×3 | 12/12 successful syntheses, no NaN/silence | `TTS_BENCHMARK` §9 |
| Memory after switches | VRAM reserved plateau 5094 MB, RSS 5.0–5.4 GB (allocator retention, not unbounded leak) | same |
| Voice-bank auto-repair | 31/31 intelligible (one 0.96) | vault `04-МЕТРИКИ.md` |
| Queue back-pressure | wait up to 2.3 s, total up to 6.3 s when phrases pile up behind XTTS | `CHANGELOG` 2026-11-21 |
| Thread safety | XTTS strictly under lock; priority gate for outgoing vs incoming | `CHANGELOG` 2026-11-20 |
| Known limitation | Engine IPC loop is single-threaded: TTS model load blocks all commands for 6–9 s | `TTS_BENCHMARK` §7, §10 |

---

## 5. Direct answers to the required questions

### 5.1 TTFA
**0.18–0.19 s** XTTS-only (warmed, idle GPU, 2026-11-24); **153 ms** to first chunk at the IPC client. In live conditions: **340–420 ms** (2026-11-11), **477 ms** short-phrase median after the streaming change, **~3.9 s** under game GPU load, soak p50 835/1120 ms. All sources and conditions in §4.1.

### 5.2 Full-phrase generation time
1.31 s for 3.2 s audio, 3.30 s for 7.94 s, 11.59 s for 24.84 s (RTF 0.42–0.47). Faster than real time in every measured case.

### 5.3 Real streaming vs chunking of finished audio
**XTTS = real streaming.** It decodes audio incrementally while the GPT generates frames (`inference_stream`, verified in the installed Coqui source). The first chunk arrives in ~0.19 s independent of text length, and the rest follows continuously. **Qwen3-TTS = chunking of a finished array** (no streaming API in `qwen-tts` 0.1.1; the app slices the result into 0.5 s pieces). **Zonos3-Mini = clause generated whole, then sliced into 0.5 s pieces.** **MOSS has a frame-level streaming API** but measured RTF 4.1–5.4 and first frame 3.3–3.4 s.

### 5.4 First playable fragment time
- First XTTS chunk carries ~0.25 s of audio at chunk 10.
- 153 ms to first chunk over IPC; 182–191 ms direct backend; plus 17–40 ms bridge/device in the full path.
- Therefore the first playable fragment was available well under 0.5 s after synthesis start in the XTTS era.

### 5.5 Settings affecting latency
`stream_chunk_size` (smaller = earlier first chunk; 10 caused seams, 30 chosen for coherence), `overlap_wav_len=2048`, warm-up (removes ~4 s first-chunk penalty), short-phrase verification (adds full synthesis + ASR; only Quality/Manual), mode preset, text length (affects total, not first chunk), temperature/speed (affect audio duration and intelligibility), GPU contention, MT device (CPU preserves VRAM but slower), and TTS gate/queue wait.

### 5.6 Speaker-embedding caching
Yes. `get_conditioning_latents` runs once per reference at load: **1.37 s first, 0.03 s cached**. Both `gpt_cond_latent` and `speaker_embedding` are reused for every phrase and both directions; recomputed only when the reference file signature changes. This avoided +1.4 s per phrase.

### 5.7 One-time load vs per-phrase stages
- **One-time:** HF snapshot validation, `Xtts.init_from_config` + `load_checkpoint`, `.cuda()`, speaker latents, warm-up synthesis. 9.3 s warm / 20.6 s cold; warm-up 0.2–1.37 s.
- **Per phrase:** tone/punctuation/pauses, sampling params, seed, `inference_stream`. No model reload, no conditioning recompute.
- Engine start including ASR and MT: 19–24.4 s. Voice-profile change recomputes conditioning only.

### 5.8 Short vs long phrase handling
See §3.5. Short (≤6 words): unstable in XTTS; streamed in Fast/Balanced, fully verified with retries in Quality/Manual. Long: always streamed, reliable (74/74 words reproduced at ~330 chars despite the 239-char warning).

### 5.9 Stability
See §4.4. 6-min soak 0 errors, 12/12 switches OK, auto-repair 31/31, bounded queues, strict locking. Residual risks: single-threaded engine, backlog wait, allocator retention, long-session drift (open risk, never measured).

### 5.10 Integration specifics that gave the advantage
1. **Native incremental streaming** (`inference_stream`) instead of post-hoc slicing.
2. **Cached speaker conditioning** shared by all phrases and both directions.
3. **Warm-up synthesis** discarded after load to avoid the 5 s / WER 0.86 first phrase.
4. **Chunk-size tuning** plus `overlap_wav_len=2048` crossfade.
5. **Quality checks only where they pay**: short phrases in Quality/Manual; long phrases never blocked.
6. **MT on CPU** to keep the whole GPU for XTTS.
7. **`torchaudio` → `soundfile` patch** so no system FFmpeg was needed on Windows.
8. **One XTTS instance for ES and RU** with a language-code switch.
9. **Tone-driven punctuation and pauses** (measured F0 range 151 → 275 Hz).
10. **Priority `_TtsGate`** so outgoing PTT speech is not stuck behind incoming dubbing.
11. 24 kHz mono output matches the bridge resampler (24 → 48 kHz).

---

## 6. Comparison with other TTS engines

Numbers are grouped by source session; **only the XTTS vs Qwen rows are same-session and directly comparable**.

| Engine | First audio | RTF | Streaming | VRAM | Source / conditions |
|---|---|---|---|---|---|
| **XTTS-v2** | **0.18–0.19 s** (direct); 153 ms (IPC) | **0.42–0.47** | **true incremental** | 1.83 GB alloc / 2.25 GB reserved | `TTS_BENCHMARK` 2026-11-24, RTX 5080, idle-ish, warmed |
| Qwen3-TTS 0.6B | 7.39 s (= end of synthesis) | 2.18–2.20 | no (0.5 s slices after generation) | 2.11 GB alloc / 2.51 GB reserved | same session → comparable |
| Qwen3-TTS 1.7B | 8.62 s (= end) | 2.20–2.22 | no | 4.05 GB alloc / 4.44 GB reserved | same session |
| **Zonos3-Mini** | **2.3–5.4 s** under game (median 4.855 s); 1–3 s idle estimate | 0.75–1.7 | no (whole clause, then 0.5 s slices) | ~2.59 GB | `LATENCY_DIAGNOSIS_RC513_2026-12-07.md` — GPU shared with RedM at 96 %; not comparable to XTTS numbers |
| MOSS-TTS-Realtime | first frame 3.395 / 3.313 s (warm) | 4.1–5.4 | frame-level API exists | ~11 GB full stack (`BLOCKED` on 16 GB with game) | same 2026-12-07 audit |
| **CosyVoice 3** | **UNVERIFIED** | UNVERIFIED | UNVERIFIED | UNVERIFIED | No measurement in repo or vault. Only a qualitative 2026-11-11 note: "CosyVoice3/F5-TTS require conda/Linux and retraining"; the same report lists a third-party claim of ~150 ms for CosyVoice3-0.5B, not measured here. |
| **Chatterbox Multilingual** | **UNVERIFIED** | UNVERIFIED | UNVERIFIED | UNVERIFIED | No mention or measurement anywhere in the repository or vault. |

Caveats:
- Zonos and MOSS were measured under heavy game load; XTTS/Qwen were measured in a dedicated session. The XTTS-under-load figure (~3.9 s) is the closest XTTS equivalent but lacks a recorded run date.
- Qwen under the 2026-12-07 game load measured 25.7 / 30.6 s first sound, consistent with its non-streaming nature.
- CosyVoice and Chatterbox cannot be ranked from project evidence.

---

## 7. Missing data / UNVERIFIED

| Item | Status | Why |
|---|---|---|
| Raw XTTS benchmark JSON (`out/bench_xtts.json`, `bench_switch.json`, `bench_ipc.json`, `bench_modes.json`, `bench_trunc.json`) | **MISSING** | `out/` was gitignored and is absent from the working tree |
| Benchmark WAVs (`out/qa_audio/{xtts,qwen3-tts-0.6b,qwen3-tts-1.7b}/*.wav`) | **MISSING** | same |
| Benchmark logs (`out/bench_*.log`) | **MISSING** | same |
| XTTS weights on this machine | **ABSENT** | HF cache no longer contains `models--tts-hub--XTTS-v2`; cannot re-measure without download (forbidden) |
| XTTS under game load, dated run | **UNVERIFIED** | only the ~3.9 s figure in `AI_HANDOFF` §H without a run record |
| XTTS vs Zonos same-session comparison | **NOT AVAILABLE** | different dates, different GPU-load conditions, XTTS weights gone |
| XTTS CPU path | **UNVERIFIED** | code supports `device="cpu"`; never measured |
| XTTS long-session voice drift | **UNVERIFIED** | flagged as an open risk in `HANDOFF_2026-11-18.md` §7.3; never measured |
| Auditory quality XTTS vs Qwen | **NOT RUN** | required a human; 36 WAVs were prepared but are gone |
| Full PTT path with a live microphone | **BLOCKED** | no live speaker in the sessions |
| CosyVoice 3 | **UNVERIFIED** | no data |
| Chatterbox Multilingual | **UNVERIFIED** | no data |
| fp16 XTTS experiment | **NOT RUN** | proposed in `bench_optimization.py`; no result recorded |

---

## 8. Evidence index

**Canonical documents**
- `01-ПРОЕКТ/Documentation/INVESTIGATIONS/TTS_BENCHMARK_2026-11-24.md` — the main XTTS/Qwen benchmark (sections 4.1, 4.4, 7, 8, 9, 11).
- `01-ПРОЕКТ/Documentation/TTS_ENGINES.md` §2, §4, §6, §10.
- `01-ПРОЕКТ/Documentation/AI_HANDOFF.md` §G, §H (performance table, hardware note "замеры сняты на XTTS-v2").
- `01-ПРОЕКТ/Documentation/PRODUCT_SPECIFICATION.md` §6, §9.
- `01-ПРОЕКТ/Documentation/TEST_PLAN.md` (XTTS load 10.4 s; IPC test 2.45 s audio / 2.26 s synth / first chunk 1.15 s).
- `01-ПРОЕКТ/Documentation/CHANGELOG.md` entries 2026-11-17, 2026-11-20 (short-phrase streaming), 2026-11-21, 2026-11-24 (TTS layer), 2026-12-07 (latency sprint).
- `01-ПРОЕКТ/Documentation/AUDIT/LATENCY_DIAGNOSIS_RC513_2026-12-07.md` (current Zonos/Qwen/MOSS comparisons).
- `01-ПРОЕКТ/Documentation/AUDIT_2026-11-19.md`.

**Archived research (in `02-АРХИВ/research/`)**
- `ОТЧЁТ-ЖИВОЙ-ПЕРЕВОД.md` — 2026-11-11 live latency report.
- `bench_xtts_stream.py` — streaming vs plain benchmark harness.
- `bench_chunk.py`, `bench_pipeline.py`, `bench_load.py`, `bench_optimization.py`, `bench_short_phrases.py`, `bench_liveliness.py`, `bench_vram_parts.py`, `bench_reference_short.py` — parameter sweeps.

**Code**
- `01-ПРОЕКТ/tools/tts_backends.py:630-746` (XttsBackend at HEAD).
- `01-ПРОЕКТ/tools/live_translate.py` at `34a488a` (pre-removal) — modes, `_tone_params`, `speak`, `_stream_speak`, `_warmup_tts`, `_load_tts_backend`.
- `01-ПРОЕКТ/tools/xtts_clone.py` (voice bank).
- `01-ПРОЕКТ/tools/quality_sweep.py` (XTTS parameter sweep: neutral 0.75/0.86/50/1.02/10.0 vs 0.85/0.92/70/0.99 vs 0.65/0.80/40/0.97 vs speed 1.06).
- `02-АРХИВ/Auraloom-previous/engine/Lib/site-packages/TTS/tts/models/xtts.py:540-622` (streaming implementation).

**Saved audio**
- `01-ПРОЕКТ/tools/fixtures/outgoing_ru.wav` — XTTS-generated Russian fixture: 118 828 bytes, 16 kHz, mono, PCM16, 3.71 s (verified by reading the RIFF header).

**Git commits**
- `d1042fc` initial XTTS integration
- `6878a6e` warm-up + measured parameter choices
- `8a36248` modes and real-time pipeline
- `5ea6ae1` short-phrase streaming
- `18d20de` unified TTS backend layer
- `253854c` Zonos default docs sync
- `5e09a76` XTTS removal from commercial product

**Project memory (vault)**
- `04-МЕТРИКИ.md`, `02-РЕШЕНИЯ.md` (D1, D5, D10), `03-ПОДВОДНЫЕ-КАМНИ.md`, `00-СОСТОЯНИЕ.md`.

---

## 9. Method and limitations

- Read-only: only `git show`, `git log`, `git diff`, file reads, and text searches were used on the repository. No checkout, reset, clean, stash or commit.
- History was searched across all refs (`git log --all`), including every branch listed by `git branch -a` (46 local + 27 remote refs at the time of audit).
- XTTS weights are no longer on the machine, so no number was re-measured; all figures are quoted from committed documents and clearly attributed.
- Where documents disagree (e.g., 1.15 s vs 0.19 s first sound), both are reported with their conditions rather than averaged.
- CosyVoice 3 and Chatterbox Multilingual were searched case-insensitively in the repository and vault; no measurements exist.
- The report file itself was written to `B:\Auraloom-TTS-Research-2026-12-08\`, outside the repository, per the task instructions.
