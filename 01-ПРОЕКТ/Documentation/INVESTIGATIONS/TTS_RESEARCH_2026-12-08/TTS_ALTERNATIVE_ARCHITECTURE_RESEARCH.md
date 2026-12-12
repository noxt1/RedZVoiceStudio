# TTS_ALTERNATIVE_ARCHITECTURE_RESEARCH

Technical audit of alternative TTS architectures for Auraloom: Zonos3-Mini,
CosyVoice 3, Qwen3-TTS and Chatterbox Multilingual.

- Date: **2026-12-08**
- Repository: `C:\Users\cyril\Downloads\123\redz_mx_soundboard`
- Branch: **`perf/latency-diagnosis-2026-12-07`** — verified with
  `git status --short --branch` and `git log`; HEAD **`8e63854`**
  (`docs(audit): measure TTS strategies for first-chunk latency ...`).
  The working tree contains only untracked audit directories/files; nothing in
  it was touched by this task.
- Mode: **READ-ONLY**. No downloads, no production changes, no push/merge.
  This report is the only file written, and it is written outside the repo.
- Hardware context: RTX 5080 16 GB shared with a running game, 31 GB RAM,
  16 cores (the machine of `LATENCY_DIAGNOSIS_RC513_2026-12-07.md` §2).
  The fresh benchmark below ran with Wallpaper Engine only (~2.1 GB VRAM,
  30–40 % GPU), so its absolute numbers are optimistic for the owner's
  in-game scenario.

## 0. TL;DR

| Model | Streaming as installed in Auraloom | Streaming in upstream official runtime | Core structural fact |
|---|---|---|---|
| **Zonos3-Mini** | **S2 + S3**: clauses generated whole, each clause sliced into 0.5 s pieces | **S2 strong**: stateful prefix codec decode (chunks 1,2,4,8,15 frames) in the official `zonos3` server stack | AR frame LM; HF port decodes the take whole |
| **CosyVoice 3** | **S1**: true token-by-token audio-out, and true text-in bi-streaming when text is a generator | **S1** (same code: `inference_bistream`) | AR speech-token LM + streaming flow/HiFT caches |
| **Qwen3-TTS** | **S3**: full WAV generated, then Auraloom slices it into 0.5 s pieces | Architecture-level streaming claimed; `qwen-tts` package is batch-only; community forks exist (unverified) | AR talker + code predictor; decode after full generation |
| **Chatterbox Multilingual** | **NS**: one full waveform, no chunking | Official package has no streaming API; third-party forks implement `generate_stream` (unverified) | AR T3 + flow-matching S3Gen + HiFT |

**Best low-latency candidate today:** Zonos3-Mini. It is the only candidate
with measured RTF < 1 and the lowest measured first-audio time (1.2–1.8 s on a
near-free GPU; 3.0–3.4 s under the game after the RC5.13 optimizations).

**Best architectural candidate for sub-second first audio:** Zonos3-Mini again,
but only if the official runtime's prefix streaming is ported/paired with the
HF checkpoint; alternatively CosyVoice 3, the only model that already streams
text-in and audio-out in the shipped source. Neither has a measured sub-500 ms
full path on this machine.

## 1. Evidence standard and streaming taxonomy

Every streaming claim below was checked in source code that exists on this
machine (installed package, checked-out upstream repo, or HF snapshot), not in
marketing text. Upstream documentation is used only where the installed code
does not contain the feature, and is then marked as upstream.

Legend:

- **[S]** verified in source code (`path:line` given).
- **[M]** measured locally; the report/JSON is cited, not re-run.
- **[D]** upstream primary documentation (README/docs, URL given).
- **[U]** unverified: estimate, community claim or marketing number.

Streaming classification (strict):

- **S1** = true incremental generation while text arrives (text-in and
  audio-out).
- **S2** = generation of several audio fragments (audio-out incremental from
  fully-known text, or clause-by-clause generation).
- **S3** = splitting an already fully generated WAV. **Never called
  streaming.**
- **NS** = no streaming at all.

## 2. Where the latency budget stands

From `LATENCY_DIAGNOSIS_RC513_2026-12-07.md` §12 and §1 (all [M]):

| Path segment | Floor on this machine |
|---|---:|
| ASR (faster-whisper large-v3-turbo, 3–4 s speech, int8) | ~150 ms |
| MT (opus-mt-ru-es, CPU fp16→fp32/CUDA) | ~100–200 ms |
| IPC + GUI poll + bridge + device | ~50–60 ms |
| **Subtotal before TTS** | **~300–410 ms** |
| **Remaining TTS budget for a 500 ms full path** | **~90–200 ms** |

Best measured TTS first-audible time is **1 219 ms** (Zonos, free-ish GPU,
short Russian) and **2 963–3 371 ms** (Zonos, under the game, after RC5.13).
Therefore, with any of the four engines as installed, a 500 ms full path is
**not reachable**; the TTS alone would have to get an order of magnitude
faster. This matches the RC5.13 conclusion.

## 3. Model-by-model audit

### 3.1 Zonos3-Mini

What runs locally:

- HF port `Zyphra/ZONOS3-Mini-hf` @ `e39d30df...`, loaded by
  `01-ПРОЕКТ/tools/tts_backends.py` `Zonos3Backend` with
  `trust_remote_code=True` [S].
- Remote code `modeling_zonos3.py` in the HF snapshot; upstream official
  runtime is `github.com/Zyphra/ZONOS3-Mini` [D].

Streaming classification:

- **As installed: S2 + S3.** `Zonos3Backend.stream()` calls
  `self.model.generate(chunk_text, ...)` per clause and only then resamples
  and yields 0.5 s slices (`tts_backends.py:1144-1174`). The class docstring
  states it itself: «Потокового декода в ней нет, поэтому фраза
  синтезируется целиком … и отдаётся кусками по 0,5 с»
  (`tts_backends.py:1053-1059`). The intra-clause 0.5 s pieces are **S3**.
- **Upstream: S2 strong (audio-out incremental, not text-incremental).**
  `generate_rows()` is the AR loop and returns all rows when finished
  (`modeling_zonos3.py:1308-1366` in the HF port). `decode_codes()` decodes
  all frames in one codec call (`:1367`), and `generate()` is documented as
  «Synthesize text (one take, decoded whole)» (`:1423`), ending in
  `decode_codes(take)` (`:1564-1567`).
  The official runtime instead has a stateful `PrefixDecoder` over
  `ISTFTStream`, decoding chunks of 1, 2, 4, 8, 15 frames as frames are
  generated, with CUDA graphs and early partial-frame decode
  (`docs/tts_architecture.md`, fetched 2026-12-08) [D]. Text is still fully
  tokenized before generation, so it is **not S1**.

Ten-aspect table:

| Aspect | Finding | Evidence |
|---|---|---|
| Streaming synthesis support | Installed: no frame-level streaming. Upstream: yes, prefix decode | [S] `tts_backends.py:1053-1059,1144-1174`; [D] Zonos `docs/tts_architecture.md` |
| Incremental text-to-audio | No. Text is normalized/tokenized into a full prompt before the LM starts | [D] upstream request lifecycle; [S] HF `generate()` takes a full string |
| Autoregressive generation | Yes: frame-by-frame over 10 delayed codebooks | [S] `modeling_zonos3.py:1308-1366` |
| Chunked generation | Installed: only text clauses. Upstream: 1/2/4/8/15-frame audio chunks | [S] `_split_tts_chunks` (`tts_backends.py:362`); [D] upstream docs |
| Speaker embedding cache | Yes: Auraloom computes `self._emb` once at load and reuses it per clause; upstream has speaker cache and saved embeddings | [S] `tts_backends.py:1094-1105`; [D] upstream `/v2/speakers` |
| Decoder/vocoder optimization | Installed: whole-take decode only. Upstream: stateful iSTFT stream, overlap-add, FIR mixer/resampler state, CUDA graphs, primed stream, early partial-frame decode (TTFA ~52.5 ms at k=10 → ~24.4 ms at k=1 on H100, decode-side) | [S] `:1564-1567`; [D] upstream docs |
| PyTorch/CUDA acceleration | bf16 weights, chunked gated-delta prefill, grouped MoE; Auraloom adds a vectorized MoE patch (`AURALOOM_ZONOS_MOE_FAST`), bit-exact in the measured layer (max_abs_diff 0) | [S] `modeling_zonos3.py`; [M] `LATENCY_DIAGNOSIS §7.1` |
| Parallel processing | Installed: sequential clauses. Upstream: separate frontend/tokenizer/scheduler/detokenizer processes, tensor parallelism | [D] upstream docs; [S] Auraloom adapter loop |
| First-audio-part optimization | Lead-silence trim (already in Auraloom); short first clause does **not** help on the HF port (2 words still 3 278 ms under game); upstream silence prefill + primed stream + early decode | [M] `LATENCY_DIAGNOSIS §7.2, §16.3`; [D] upstream docs |
| Ways to cut time to first playback | (1) Port/use the upstream prefix decoder against the HF codec; (2) keep lead-silence trim; (3) overlap MT with TTS; (4) MT on CUDA; (5) avoid sharing GPU with the game; (6) do **not** rely on shorter clauses | [M] RC5.13; [D] upstream |

Record:

| Field | Value |
|---|---|
| Russian support | Yes. HF card claims 43 languages incl. `ru` [M/D via `TTS_LICENSE_AUDIT §2`]; Auraloom catalog exposes 34 languages incl. ru (`TTS_ENGINES.md:35`). Discrepancy is catalog vs card, not a contradiction. |
| Spanish support | Yes (`es`) |
| Cloning quality | ECAPA cosine to reference 0.650 overall (ru 0.627, es 0.667); WER ru/es median 0.000 [M] `TTS_BENCHMARK_REPORT §4` |
| First-fragment speed | ru short **1 219 ms**, ru medium **1 771 ms**, ru long **1 651 ms**, es long **1 489 ms** [M] free-ish GPU. Under the game after RC5.13: first chunk **2 963 ms** (poll 10 ms) / **3 371 ms** (poll 100 ms) [M] `LATENCY_DIAGNOSIS §1` |
| Full generation speed | ru long 20 words **4 641 ms**, RTF **0.52–0.85** [M] |
| VRAM | **3 064 MB** reserved peak (probe 2 782 MB) [M] |
| RAM | **3 092 MB** process peak [M] |
| Integration complexity | **Low**: already the shipped default (`TTS_ENGINES.md`) |
| Commercial licence | Code **MIT** (Zyphra GitHub), weights **Apache-2.0** (HF card). Status **CONDITIONAL**: NOTICE incomplete, `trust_remote_code=True` [M] `TTS_LICENSE_AUDIT §2` |
| Local-only capability | Yes, fully local inference |
| Promise for Auraloom | Highest near-term value: only engine with RTF < 1 and the lowest measured TTFA. But the HF port has a structural floor (whole clause), so sub-second requires adopting/porting the upstream streaming runtime. |

### 3.2 CosyVoice 3

What runs locally:

- Official repo `B:\Auraloom-TTS-Research-2026-12-08\src\CosyVoice`
  @ `074ca6dc`, weights `Fun-CosyVoice3-0.5B` (0.5B-2512) under
  `B:\Auraloom-TTS-Research-2026-12-08\models\Fun-CosyVoice3-0.5B`,
  venv `env/cosyvoice` (Python 3.10, torch 2.7.0+cu128) [S].

Streaming classification:

- **S1.** `inference_bistream()` consumes a text `Generator` and yields speech
  tokens as text arrives (`cosyvoice/llm/llm.py:552-661`). The model's
  `tts()` starts an LLM worker thread and, with `stream=True`, runs a
  producer-consumer loop that vocodes 25-token hops (`token_hop_len = 25`,
  growing ×2 up to 100) with `finalize=False`, using flow and HiFT caches
  (`cosyvoice/cli/model.py:328-394, 410-413, 425-450`).
- True text-in bi-streaming is used only when a text generator is passed:
  `llm_job` chooses `inference_bistream` for `isinstance(text, Generator)`,
  otherwise `inference` (`model.py:101-129`). With a plain string the text is
  normalized and preprocessed fully first (`cosyvoice.py:91-103`), but audio
  still comes out incrementally. This is the only one of the four models that
  reaches **S1**.

Ten-aspect table:

| Aspect | Finding | Evidence |
|---|---|---|
| Streaming synthesis support | Yes, genuine audio-out streaming; text-in bi-streaming available | [S] `llm.py:552-661`, `model.py:343-374` |
| Incremental text-to-audio | Yes (`inference_bistream` with a text generator) | [S] `model.py:104-111` |
| Autoregressive generation | Yes: AR speech tokens from a Qwen2-based LM | [S] `llm.py:163-223, 552-661` |
| Chunked generation | Yes: 25-token hops, growing to 100; flow/HiFT state carried across hops | [S] `model.py:343-374, 410-413` |
| Speaker embedding cache | Yes by design: `zero_shot_spk_id` reuses `spk2info[...]` prompt tokens/embedding (`frontend.py:168-189`). The benchmark did **not** use it (reference WAV passed each call), so its TTFA includes prompt encoding | [S] `frontend.py:170-186`; [M] `scripts/bench_cosyvoice.py:81` |
| Decoder/vocoder optimization | Flow inference with streaming cache; HiFT `cache_source` + fade-in/out; optional TensorRT engine for the flow decoder (`flow.decoder.estimator.fp32.onnx` + `load_trt`) and vLLM for the LLM | [S] `model.py:292-326, 425-450`; `cosyvoice.py:216-224` |
| PyTorch/CUDA acceleration | PyTorch CUDA, optional fp16 autocast, TensorRT, vLLM, JIT | [S] `model.py:416, 432`; `cosyvoice.py:216-224` |
| Parallel processing | Yes: LLM runs in its own thread on a separate CUDA stream while flow/vocoder consume tokens in the main thread | [S] `model.py:339-342, 416, 346-363` |
| First-audio-part optimization | First chunk needs 25 + 3 (`pre_lookahead_len`) tokens after prefill of prompt + full text; `stream_scale_factor=2` grows later hops; levers are prompt cache, shorter prompt, TRT flow, vLLM LLM, and feeding MT text as a generator | [S] `model.py:349-360, 410-413`; `cosyvoice3.yaml:47,51`; [M] `TTS_BENCHMARK_REPORT §3.3` |
| Ways to cut time to first playback | (1) Cache the speaker prompt (`zero_shot_spk_id`); (2) shorter reference; (3) TensorRT flow decoder + vLLM LLM; (4) feed text as a generator from MT; (5) keep the streaming hop small; (6) warm up once (21 s measured) | [S] source; [M] benchmark |

Record:

| Field | Value |
|---|---|
| Russian support | Yes: 9 languages incl. Russian (`README.md:15`) |
| Spanish support | Yes: Spanish explicitly listed (`README.md:15`) |
| Cloning quality | **Best measured**: ECAPA 0.734 overall (ru 0.725, es 0.765); WER ru median 0.000, es median 0.000 but mean 0.072 (two errors: «El Farastar», «llama a mí») [M] |
| First-fragment speed | ru short **3 386 ms**, ru medium **4 302 ms**, ru long **6 205 ms**, es long **6 300 ms** [M] free-ish GPU. Under the game: **UNVERIFIED** (expected worse) |
| Full generation speed | ru long **7 331 ms**, es long 9 501 ms; RTF **1.00–1.73** [M] |
| VRAM | **4 066 MB** reserved peak (probe 3 792 MB) [M] |
| RAM | **7 171 MB** process peak [M] |
| Integration complexity | **High**: separate Python 3.10 venv, torch 2.7+cu128 needed for RTX 5080, Windows workarounds (pyworld, lightning, gdown, openai-whisper), missing text frontend `ttsfrd`, 8.4 GB weights, 8.5 s load and 21.1 s warmup measured [M] `TTS_BENCHMARK_REPORT §3.3, §8`; `TTS_RECOMMENDATION §2.8` |
| Commercial licence | Code **Apache-2.0** (`src/CosyVoice/LICENSE`), weights **Apache-2.0** (HF card). Status **CONDITIONAL**: README carries an «academic purposes only» disclaimer and the optional `ttsfrd` frontend has its own licence [M] `TTS_LICENSE_AUDIT §3` |
| Local-only capability | Yes, fully local (frontend optional) |
| Promise for Auraloom | The only architecture that already does true bi-streaming. Its measured TTFA is currently worse than Zonos (3.4–6.2 s vs 1.2–1.8 s), so its promise depends on optimization (cached prompt, TRT/vLLM, generator text) and on a measurable gate, not on adoption as-is. |

### 3.3 Qwen3-TTS

What runs locally:

- `qwen-tts 0.1.1` in the engine site-packages; weights
  `Qwen/Qwen3-TTS-12Hz-0.6B-Base`, `1.7B-Base` and `Qwen3-TTS-Tokenizer-12Hz`
  in the HF cache; Auraloom adapter `QwenBackend`
  (`tools/tts_backends.py:753+`) [S].

Streaming classification:

- **S3.** `generate_voice_clone()` calls `self.model.generate(...)`, which
  returns `talker_codes_list` only after the whole AR loop, then decodes all
  codes in one call (`qwen_tts/inference/qwen3_tts_model.py:603-620`). The
  talker is a normal HF `generate()` whose result is post-processed into a
  full code list (`modeling_qwen3_tts.py:2272-2292`). The only `stream`-named
  option is `non_streaming_mode`, whose own docstring says it «currently only
  simulates streaming text input … rather than enabling true streaming input
  or streaming generation» (`qwen3_tts_model.py:513-515`).
  Auraloom's adapter then slices the finished WAV into 0.5 s pieces
  (`tts_backends.py:914-930`) — that is **S3**, not streaming.
- Upstream: the project README markets streaming/97 ms, and GitHub issue #10
  (QwenLM/Qwen3-TTS) says streaming is supported at the architecture level
  while the `qwen-tts` package focuses on batch/demo use; community streaming
  implementations exist in forks. That is [D]/[U] and not what Auraloom has
  installed.

Ten-aspect table:

| Aspect | Finding | Evidence |
|---|---|---|
| Streaming synthesis support | No in `qwen-tts 0.1.1`; full generation only | [S] `qwen3_tts_model.py:603-620` |
| Incremental text-to-audio | No | [S] same |
| Autoregressive generation | Yes: talker over codec tokens + code predictor/subtalker | [S] `modeling_qwen3_tts.py:2022, 2272-2292` |
| Chunked generation | No at the LM. The 12 Hz speech tokenizer has `chunked_decode(chunk_size=300, left_context=25)`, but it only runs after all codes exist | [S] `modeling_qwen3_tts_tokenizer_v2.py:886-894, 1015` |
| Speaker embedding cache | Yes: `create_voice_clone_prompt()` is computed once at load and reused (`self._prompt`) | [S] `tts_backends.py:817-838` |
| Decoder/vocoder optimization | Chunked vocoder decode only (memory/size, not TTFA); no CUDA graphs; flash-attn optional | [S] tokenizer v2:886-894 |
| PyTorch/CUDA acceleration | bf16, HF `generate`; flash-attn **not installed** in this engine, so the manual PyTorch path runs (log line in `TTS_BENCHMARK_REPORT §3.2`) | [S]/[M] |
| Parallel processing | No | [S] single generate call |
| First-audio-part optimization | None possible without changing upstream: first audio = full LM + full decode. Only total-cost reductions help | [S] code path |
| Ways to cut time to first playback | Install flash-attn (UNVERIFIED gain here), use fewer/shorter tokens, or adopt a streaming implementation (vLLM-Omni / community fork). Not achievable in 0.1.1 | [D] issue #10 [U] |

Record:

| Field | Value |
|---|---|
| Russian support | Yes (`russian: 2069` in `talker_config.codec_language_id`, local `config.json`) |
| Spanish support | Yes (`spanish: 2054`) |
| Cloning quality | ECAPA 0.620 overall (ru 0.645, es 0.613); WER 0.000 both languages [M] |
| First-fragment speed | Equals full synthesis: 0.6B ru short **4 851 ms**, medium **8 629 ms**, long **18 171 ms**; 1.7B ru short 6 009 ms, long 19 448 ms [M]. Under the game the earlier probe measured 25.7–30.6 s for a short phrase [M] `LATENCY_DIAGNOSIS §16.2` |
| Full generation speed | Same as above; RTF **2.52–2.69** (both sizes) [M] |
| VRAM | 0.6B **2 650 MB** (probe 2 294), 1.7B 4 426 MB [M] |
| RAM | 0.6B **2 594 MB**, 1.7B 4 527 MB [M] |
| Integration complexity | **Low as installed** (already in engine), **High for streaming** (needs upstream/vLLM-Omni or a fork) |
| Commercial licence | Code **Apache-2.0** (`qwen-tts` dist-info LICENSE), weights **Apache-2.0** (three HF cards). Status **PASS** with NOTICE [M] `TTS_LICENSE_AUDIT §1` |
| Local-only capability | Yes |
| Promise for Auraloom | Poor for live translation at RTF 2.6 without flash-attn and without a streaming API. Good for offline Voice Studio (clean licence, best licence profile, acceptable quality). |

### 3.4 Chatterbox Multilingual V3

What runs locally:

- `chatterbox-tts 0.1.7` in `env/chatterbox` (Python 3.12, torch 2.7.0+cu128);
  weights in `models/hf`; upstream retired (README, Aug 2026) [S]/[M].

Streaming classification:

- **NS** in the official package. `ChatterboxMultilingualTTS.generate()` runs
  the whole T3 AR loop (`t3.inference` returns all speech tokens,
  `models/t3/t3.py:227-412`), then the whole S3Gen flow + HiFT
  (`mtl_tts.py:293-317`), then watermarks one waveform.
- Low-level plumbing exists but has no driver: `S3Gen.forward(...,
  finalize=False)` trims the lookahead (`models/s3gen/flow.py:170-171`), and
  `S3Token2Wav.forward` says «used for sync synthesis only. Please use
  `S3GenStreamer` for streaming synthesis» (`s3gen.py:276-278`) — yet
  **`S3GenStreamer` is not present anywhere in chatterbox-tts 0.1.7**
  (grep of the installed package returns only that docstring line).
- Third-party forks (`ai-joe-git/chatterbox-streaming`,
  `davidbrowne17/chatterbox-streaming`) implement `generate_stream` by
  chunking T3 tokens and streaming S3Gen. Those are community code [U], not
  the official package; reports range from ~0.5 s first chunk on a 4090 to
  4.7 s on a 3090.

Ten-aspect table:

| Aspect | Finding | Evidence |
|---|---|---|
| Streaming synthesis support | No in the official package; forks only | [S] `mtl_tts.py:249-317`; package grep |
| Incremental text-to-audio | No | [S] same |
| Autoregressive generation | Yes for T3 speech tokens; S3Gen is flow matching + HiFT (non-AR) | [S] `t3.py:227-412`; `s3gen.py:330-357` |
| Chunked generation | No high-level API. S3Gen's `finalize=False` path is streaming-ready plumbing without a streamer | [S] `flow.py:170-171`; `s3gen.py:276-298` |
| Speaker embedding cache | Yes: `prepare_conditionals()` caches `self.conds` (T3 speaker embedding + S3Gen ref dict). The benchmark passed `audio_prompt_path` on every call, so it re-prepared each time | [S] `mtl_tts.py:222-247, 269-272`; [M] `scripts/bench_chatterbox.py:64-66` |
| Decoder/vocoder optimization | HiFT has `cache_source`; S3Gen flow supports finalize chunks; MeanFlow distillation exists only in the English Turbo model (`S3Gen(meanflow=True)`), not in Multilingual V3 (`S3Gen()` default) | [S] `s3gen.py:241-242, 313`; `tts_turbo.py:165-166` |
| PyTorch/CUDA acceleration | PyTorch CUDA; T3 config bfloat16; no `torch.compile`, no flash-attn in package | [S] `models/t3/llama_configs.py:31`; package grep |
| Parallel processing | No | [S] sequential generate |
| First-audio-part optimization | Only reference-conditioning cache; no partial audio can leave before T3 finishes | [S] `mtl_tts.py:293-317` |
| Ways to cut time to first playback | (1) Cache conditionals; (2) implement T3 token streaming + S3Gen `finalize=False` + HiFT cache (Auraloom's own engineering); (3) use a third-party fork (unverified). Turbo/Nano are English-only and cannot replace the multilingual model | [S]/[U] |

Record:

| Field | Value |
|---|---|
| Russian support | Yes: 23 languages incl. `ru` in `SUPPORTED_LANGUAGES` (`mtl_tts.py`) |
| Spanish support | Yes: `es` |
| Cloning quality | ECAPA 0.643 overall; **best Russian timbre 0.770**, es 0.631; WER ru mean 0.037 (one error «как дело?»), es 0.000 [M] |
| First-fragment speed | Equals full synthesis: ru short **2 950 ms**, medium **3 531 ms**, long **7 058 ms**, es long 8 415 ms [M] |
| Full generation speed | Same; RTF **1.02–1.25** [M] |
| VRAM | **4 194 MB** reserved peak (probe 3 806) [M] |
| RAM | **5 174 MB** peak (5 260 probe) [M] |
| Integration complexity | **Medium** to install (pip package, MIT), **High** to stream (custom T3/S3Gen streaming; upstream retired) |
| Commercial licence | Code **MIT** (`chatterbox_tts` dist-info LICENSE), weights **MIT** (HF card). Status **CONDITIONAL/UNVERIFIED**: multilingual tokenizer files descend from Llama 3 and that licence chain is unresolved; PerTh watermark is embedded in every output [M] `TTS_LICENSE_AUDIT §4` |
| Local-only capability | Yes |
| Promise for Auraloom | Reserve candidate: best Russian timbre and permissive nominal licence, but no streaming, RTF ≥ 1, retired upstream, and a custom streaming implementation would be Auraloom's own unvalidated engineering. |

## 4. Master comparison of the ten aspects

| Aspect | Zonos3-Mini | CosyVoice 3 | Qwen3-TTS | Chatterbox Multilingual |
|---|---|---|---|---|
| Streaming synthesis | Installed **S2+S3**; upstream S2 strong | **S1** | **S3** | **NS** |
| Incremental text-to-audio | No | **Yes** (`inference_bistream`) | No | No |
| Autoregressive | Yes (frame LM) | Yes (speech tokens) | Yes (talker) | Yes (T3) |
| Chunked generation | Clauses installed; 1–15 frames upstream | **Yes** (25→100-token hops) | No LM; vocoder chunked decode only | Low-level S3Gen only |
| Speaker embedding cache | **Yes** (`_emb`) | Yes (`zero_shot_spk_id`; not used in bench) | **Yes** (`_prompt`) | Yes (`self.conds`; not used in bench) |
| Decoder/vocoder optimization | Whole decode installed; stateful stream + CUDA graphs upstream | **Streaming flow/HiFT caches; TRT/vLLM optional** | Chunked vocoder; no graphs | HiFT cache; finalize plumbing |
| PyTorch/CUDA acceleration | bf16, fused MoE, GDN; Auraloom MoE patch | fp16, TRT, vLLM, JIT | bf16, flash-attn absent | bf16 T3, no compile |
| Parallel processing | No installed; multi-process/TP upstream | **Yes** (LLM thread + CUDA stream) | No | No |
| First-audio-part optimization | Trim silence; upstream primed stream/early decode | Prompt cache, TRT, bistream text | None | Prompt cache only |
| Ways to cut time to first playback | Port prefix decode; overlap MT/TTS; CUDA MT | Cache prompt; TRT flow; vLLM; generator text | Upstream streaming or flash-attn | Custom T3/S3Gen streaming |

## 5. Latency record from local measurements

Conditions for the fresh benchmark (`TTS_BENCHMARK_REPORT §1`): RTX 5080
16 GB, Wallpaper Engine ~2.1 GB VRAM / 30–40 % GPU, game not running;
reference `ref10.wav` 10 s; 18 phrases (9 ru + 9 es); medians of 5 runs
(Qwen 1.7B: 2). TTFA = first chunk with amplitude ≥ 0.01.

| Model | TTFA ru short | TTFA ru medium | TTFA ru long | Full ru long | RTF | VRAM | RAM |
|---|---:|---:|---:|---:|---:|---:|---:|
| Zonos3-Mini | **1 219 ms** | **1 771 ms** | **1 651 ms** | **4 641 ms** | **0.52–0.85** | **3 064 MB** | **3 092 MB** |
| Qwen3-TTS 0.6B | 4 851 ms | 8 629 ms | 18 171 ms | 18 171 ms | 2.52–2.69 | 2 650 MB | 2 594 MB |
| Qwen3-TTS 1.7B | 6 009 ms | 8 596 ms | 19 448 ms | 19 448 ms | 2.48–2.59 | 4 426 MB | 4 527 MB |
| CosyVoice 3 | 3 386 ms | 4 302 ms | 6 205 ms | 7 331 ms | 1.00–1.73 | 4 066 MB | 7 171 MB |
| Chatterbox V3 | 2 950 ms | 3 531 ms | 7 058 ms | 7 058 ms | 1.02–1.25 | 4 194 MB | 5 174 MB |

Cross-checks and caveats:

- Under the game, Zonos after RC5.13 is 2 963–3 371 ms to first chunk, and the
  PTT→audible path is 3 160–3 548 ms [M] `LATENCY_DIAGNOSIS §1`. The game
  penalty observed in the earlier sprint was ×2.8–5.3, so the free-GPU
  numbers above must not be projected in-game.
- Qwen under the game was 25.7–30.6 s for a short phrase [M] §16.2.
- CosyVoice and Chatterbox numbers include per-call reference encoding
  because the benchmark passed the reference WAV each time; Zonos and Qwen
  reuse a cached reference. The size of this asymmetry is **UNVERIFIED**,
  but it is a few hundred ms at most, not the 2–3 s gap.
- Audio quality by listening is **UNVERIFIED** for all four; WER/CER and
  ECAPA only cover intelligibility and timbre similarity.

## 6. Licence matrix (code vs weights)

| Model | Code | Weights | Status | Primary evidence |
|---|---|---|---|---|
| Zonos3-Mini | MIT (Zyphra) | Apache-2.0 | CONDITIONAL | GitHub LICENSE; HF card `license: apache-2.0`; local NOTICE/licenses/ [M] |
| CosyVoice 3 | Apache-2.0 | Apache-2.0 | CONDITIONAL | `src/CosyVoice/LICENSE`; HF `Fun-CosyVoice3-0.5B-2512` card; README academic disclaimer |
| Qwen3-TTS | Apache-2.0 | Apache-2.0 | PASS (NOTICE) | `qwen-tts` dist-info LICENSE; three HF cards |
| Chatterbox V3 | MIT | MIT | CONDITIONAL/UNVERIFIED | `chatterbox_tts` dist-info LICENSE; HF `ResembleAI/chatterbox` card; Llama-3 tokenizer chain unresolved |

All four allow local inference; none requires a cloud service. Distribution
details are in `TTS_LICENSE_AUDIT.md` and are not legal advice.

## 7. What the evidence means for Auraloom

1. **No installed engine can meet the 500 ms full path.** The measured facts
   are 1.2 s best-case TTS and 3 s under the game, against a 90–200 ms TTS
   budget after ASR/MT/transport. The gap is structural, not a configuration
   detail.
2. **The most promising architectural change is Zonos prefix streaming.**
   The official runtime proves the checkpoint's causal codec can be decoded
   incrementally (1,2,4,8,15-frame chunks, stateful iSTFT). Auraloom currently
   uses the HF port, which discards that capability. Porting the prefix
   decoder (or adopting the official runtime) is the only path that keeps the
   current best model while changing the streaming class.
3. **CosyVoice 3 is the only shipped S1 implementation.** It is the right
   experiment if the goal is text-in/audio-out streaming from MT partials, but
   its current TTFA (3.4–6.2 s) is worse than Zonos and must be optimized
   (prompt cache, TensorRT flow, vLLM LLM) and gated before any integration.
4. **Qwen3-TTS is an offline tool, not a live engine** in this environment:
   RTF 2.6, no streaming API, flash-attn absent. Its licence profile is the
   best and it already works.
5. **Chatterbox is a reserve, not a solution.** It has the best Russian
   timbre, but no streaming, RTF ≥ 1, a retired upstream, and a custom
   streamer would be Auraloom's own unvalidated code.

## 8. Biggest uncertainties (ranked)

1. **Can any candidate actually reach sub-second first audio on this shared
   RTX 5080 in Russian?** Only indirect evidence exists: H100 decode-side
   numbers for Zonos upstream (~52 ms), a 150 ms CosyVoice README claim, and a
   97 ms Qwen marketing claim. The local plain-PyTorch measurements are
   1.2–6.2 s. This gap is the central unknown.
2. **How much does prompt caching recover for CosyVoice and Chatterbox?**
   The benchmark re-encoded the reference each call; the difference has not
   been isolated.
3. **Russian quality beyond WER.** No listening test exists for any model;
   WER 0 on 18 phrases does not prove naturalness or absence of metallic
   artifacts or seams.
4. **Zonos HF-port streaming feasibility.** Whether the upstream `PrefixDecoder`
   logic can be reproduced on the HF codec in Windows/PyTorch, and what
   first-audio it yields on the 5080, is unmeasured.
5. **Licence edge cases**: Chatterbox's Llama-3-derived tokenizer and
   CosyVoice's academic disclaimer both need a legal decision, not an
   engineering one.

## 9. What is NOT claimed

- That any of the four is "streaming" because a README says so.
- That Zonos' upstream H100 numbers transfer to this machine.
- That CosyVoice's 150 ms or Qwen's 97 ms are reproducible in plain PyTorch.
- That the measured TTFA values are in-game values (only Zonos has in-game
  measurements; the rest ran with Wallpaper Engine only).
- That WER/ECAPA replace listening.
- That any licence status here is legal advice.

## 10. Sources

Local primary evidence:

- `01-ПРОЕКТ/Documentation/AUDIT/LATENCY_DIAGNOSIS_RC513_2026-12-07.md`
- `B:\Auraloom-BuildWork\TTS_MODEL_SHORTLIST_2026-12-07.md`
- `B:\Auraloom-TTS-Research-2026-12-08\TTS_BENCHMARK_REPORT.md`,
  `TTS_LICENSE_AUDIT.md`, `TTS_PREVIOUS_RESEARCH_AUDIT.md`,
  `TTS_RECOMMENDATION.md`, `TTS_MODEL_COMPARISON.csv`,
  `results/*.json`
- `01-ПРОЕКТ/Documentation/TTS_ENGINES.md`
- `01-ПРОЕКТ/tools/tts_backends.py`
- Engine site-packages: `qwen_tts` (0.1.1), HF snapshot
  `Zyphra/ZONOS3-Mini-hf`
- `B:\Auraloom-TTS-Research-2026-12-08\src\CosyVoice` @ `074ca6dc`
  and `env/cosyvoice`
- `B:\Auraloom-TTS-Research-2026-12-08\env\chatterbox` (`chatterbox-tts
  0.1.7`)

Upstream primary documentation checked via web:

- Zonos3 official runtime and streaming decode:
  <https://github.com/Zyphra/ZONOS3-Mini> —
  `docs/tts_architecture.md` (streaming decode, prefix decoder, early
  partial-frame decode), fetched 2026-12-08.
- Qwen3-TTS streaming status:
  <https://github.com/QwenLM/Qwen3-TTS/issues/10> (architecture-level
  streaming; `qwen-tts` package is batch/demo; vLLM-Omni drives streaming)
  and <https://github.com/QwenLM/Qwen3-TTS>.
- Chatterbox official package and community streaming forks:
  <https://github.com/resemble-ai/chatterbox>,
  <https://github.com/ai-joe-git/chatterbox-streaming>,
  <https://github.com/davidbrowne17/chatterbox-streaming>.
