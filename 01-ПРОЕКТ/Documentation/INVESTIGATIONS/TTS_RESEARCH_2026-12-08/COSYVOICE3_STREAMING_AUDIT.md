# CosyVoice 3 - Source-Level Streaming, Language and License Audit

- Date: 2026-12-08
- Auditor: read-only research subagent
- Auraloom repo: `C:\Users\cyril\Downloads\123\redz_mx_soundboard`, branch `perf/latency-diagnosis-2026-12-07`, HEAD `8e63854f3bb6680e7de18c170a5de032fdb9eb90` (verified with `git rev-parse`). No Auraloom files were modified. Untracked audit directories in the worktree were left untouched.
- Upstream pin: `https://github.com/FunAudioLLM/CosyVoice` (redirects to `QwenAudio/CosyVoice`), commit `074ca6dc9e80a2f424f1f74b48bdd7d3fea531cc`, committer date 2026-05-25. No v3 git tag exists (tags: `v2.0`, `flow_cache`).
- Checkpoint pin: `FunAudioLLM/Fun-CosyVoice3-0.5B-2512`, Hugging Face repo revision `29e01c4e8d000f4bcd70751be16fa94bf3d85a18`, last modified 2026-02-03. Config `cosyvoice3.yaml` in the checkpoint is identical in the audited parameters to `examples/libritts/cosyvoice3/conf/cosyvoice3.yaml` in the repo.
- Method: every claim below was read from the pinned source files (raw.githubusercontent.com at the pinned SHA) or from text/metadata files of the checkpoint repo. No weights were downloaded and no model was run. "Documented" = a README/card/paper claim; "verified" = visible in source; "UNVERIFIED" = not testable without audio/hardware.

---

## 1. Verdict

**Streaming class: TRUE incremental streaming (S1), not post-hoc WAV chopping - with a caveat on compute.**

The LLM runs in a background thread and yields speech tokens one at a time (`cosyvoice/llm/llm.py:535-549`, `620-641`), while the consumer thread starts flow-matching + vocoder as soon as enough tokens exist (`cosyvoice/cli/model.py:343-363`). Audio fragments are emitted while the LLM is still generating; the final fragment is produced by the `finalize=True` path after the LLM ends (`model.py:364-374`).

The caveat: it is **streaming output, not streaming compute**. Every chunk re-runs the flow encoder and the 10-step Euler solver over the entire token prefix (`model.py:350` passes tokens from index 0), and the CosyVoice 3 vocoder re-processes the entire mel history on every chunk (`model.py:438-449`). Cost per chunk therefore grows with utterance length (O(n^2) work in total), even though already-emitted audio is sliced off (`model.py:436`, `448`).

At this commit there is **no `inference_stream` method** on the `CosyVoice`/`CosyVoice2`/`CosyVoice3` classes (`cosyvoice/cli/cosyvoice.py` is 239 lines, methods: `inference_sft`, `inference_zero_shot`, `inference_cross_lingual`, `inference_instruct`, `inference_vc`, `inference_instruct2`). Streaming is selected with the `stream=True` keyword. **`inference_bistream` exists only on the LM class** (`llm.py:551-661`) and is called from `model.py:106` when the text argument is a Python generator.

---

## 2. Real inference path (CosyVoice 3)

### 2.1 Entry point and model loading
- `CosyVoice3(CosyVoice2)` - `cosyvoice/cli/cosyvoice.py:189-225`.
  - Loads `cosyvoice3.yaml`, asserts model type (`:201`).
  - Frontend is built with `campplus.onnx` (speaker encoder) and `speech_tokenizer_v3.onnx` (speech tokenizer) plus `spk2info.pt` (`:202-207`).
  - Loads `llm.pt`, `flow.pt`, `hift.pt` (`:213-215`); optional vLLM (`:216-217`) and TensorRT estimator (`:218-224`).
- Public inference methods inherit from `CosyVoice` (`cosyvoice.py:80-136`) and take `stream=False` by default (`:91`, `:105`, `:177`).

### 2.2 Text frontend
- `CosyVoiceFrontEnd` - `cosyvoice/cli/frontend.py:30-75`.
  - Text normalization: `text_normalize` (`:127-160`). Only two branches: Chinese (`contains_chinese`) or "everything else" treated as English. Optional `ttsfrd` (`:56-64`) or `wetext` (`:66-75`) normalizers; no Russian/Spanish normalizer exists.
  - Non-Chinese text: `spell_out_number` with the English `inflect` engine (`:156`; `cosyvoice/utils/frontend_utils.py:42-58`), then `split_paragraph(..., "en", token_max_n=80, token_min_n=60, merge_len=20)` (`:157-158`).
  - Text is tokenized with the Qwen BPE tokenizer (`:84`; `cosyvoice/tokenizer/tokenizer.py:274-327`). `CosyVoice3Tokenizer` adds `<|endofprompt|>`, breath/noise/laughter tags, pinyin and CMU phoneme tokens (`tokenizer.py:274-313`).
  - Generator input bypasses normalization and sentence splitting (`frontend.py:128-130`).

### 2.3 Speaker conditioning
- Prompt wav -> 16 kHz -> 80-bin Kaldi fbank -> `campplus.onnx` -> 192-d embedding (`frontend.py:108-118`).
- The same embedding feeds both LLM (`llm_embedding`) and flow (`flow_embedding`) (`frontend.py:179-184`).
- Prompt speech tokens come from `speech_tokenizer_v3.onnx` over 128-mel Whisper features; prompt audio is limited to <= 30 s (`frontend.py:95-106`).
- Prompt mel for the flow is extracted at 24 kHz and truncated so mel frames = 2 x speech tokens (`frontend.py:120-125`, `174-178`).

### 2.4 Speech tokenizer
- Prompt-side only at inference: wav -> speech tokens (`frontend.py:95-106`); output speech tokens are produced by the LLM, not the tokenizer. `speech_tokenizer_v3.batch.onnx` is referenced for training/online feature extraction (`llm.py:706`, `flow.py:318`).

### 2.5 LLM speech-token generation and KV cache
- `CosyVoice3LM` - `cosyvoice/llm/llm.py:664-706`: special ids `sos=6561`, `eos=6562`, `task=6563`, `fill=6564` (`:681-684`), output head `6561+200` (`:687`), stop ids `[6561..6760]` (`:703`).
- `Qwen2LM.inference` (`:458-502`): text = prompt_text + tts_text (`:474`); CosyVoice 3 asserts token `151646` (`<|endofprompt|>`) is present (`:479`); input layout `[sos, text, task_id, prompt_speech_tokens]` (`:494`); length bounds `min=2`, `max=20` speech tokens per text token (`:497-498`).
- `inference_wrapper` (`:504-549`): non-vLLM path loops with `forward_one_step`, passing `past_key_values=cache` (`:539-541`; cache implementation `Qwen2Encoder.forward_one_step`, `:242-254`), stops on stop ids (`:544`) and yields each token immediately (`:547`).
- `inference_bistream` (`:551-661`): text-in streaming; interleaves text and prompt speech tokens at `mix_ratio=[5,15]` (`:592-641`), inserts `fill_token` to request more text (`:626-637`), then decodes to EOS after the text ends (`:643-661`). `CosyVoice3LM` supports it; `CosyVoice3Model` calls it when text is a `Generator` (`model.py:104-111`).

### 2.6 Flow matching / DiT
- Flow is `CausalMaskedDiffWithDiT` (`cosyvoice/flow/flow.py:284-414`): `token_mel_ratio=2`, `pre_lookahead_len=3` (`:292-294`), DiT estimator (`:297-301`).
- `inference` (`:369-414`): prompt speech tokens are prepended (`:386`); in non-final chunks the last 3 tokens are held back and passed as `context` to `PreLookaheadLayer` (`:391-394`; `cosyvoice/transformer/upsample_encoder.py:66-103`); features are upsampled x2 (`:395`); the CFM decoder runs 10 Euler steps (`:404-411`, `n_timesteps=10`).
- `CausalConditionalCFM` (`cosyvoice/flow/flow_matching.py:196-227`) uses a fixed, pre-generated noise tensor (`:200`, `:222`) so chunks are reproducible and consistent, and calls `solve_euler` (`:227`).
- `DiT` (`cosyvoice/flow/DiT/dit.py:104-166`) switches to chunked attention when `streaming=True` (`:163-166`) with `static_chunk_size=50` mel frames (`cosyvoice3.yaml:74`; `dit.py:119`). There is no KV cache across chunks - the whole prefix is re-encoded and re-solved each time.

### 2.7 Vocoder
- `CausalHiFTGenerator` (HiFTNet) - `cosyvoice/hifigan/generator.py:573-727`; upsample rates `[8,5,3]`, ISTFT `n_fft=16`, `hop_len=4`, 24 kHz (`cosyvoice3.yaml:8`, `81-89`).
- `inference(speech_feat, finalize)` (`:714-727`): causal F0 predictor, harmonic source, `decode` (`:673-712`). Non-final chunks trim the right look-ahead and the ISTFT tail (`:678-680`, `:709-710`).

### 2.8 Streaming output loop, buffering, finalization
- `CosyVoice3Model` - `cosyvoice/cli/model.py:397-450`: `token_hop_len=25` speech tokens, `token_max_hop_len=100`, `stream_scale_factor=2` (`:410-413`).
- `tts` (inherited from `CosyVoice2Model`, `:328-394`):
  1. Session dicts created under a lock; LLM thread started (`:335-342`).
  2. Loop polls every 0.1 s (`:347`).
  3. First chunk requires `25 + prompt_token_pad + pre_lookahead(3)` speech tokens (`:345-349`); then `token2wav(..., finalize=False)` (`:351-358`) and `yield` (`:361`).
  4. `token_offset` advances by the chunk size (`:359`); hop doubles 25 -> 50 -> 100 (`:360`).
  5. Exit when the LLM ended and fewer than `hop + pre_lookahead` tokens remain (`:362-363`); then join and emit the remaining tokens with `finalize=True` (`:364-374`).
- Chunk sizes in audio terms: first chunk ~25 tokens = 1.0 s (plus prompt padding and 3 look-ahead tokens), then 2 s, then 4 s chunks. This is a chunked-yield design, not a fixed small frame size.
- `CosyVoice3Model.token2wav` (`:425-450`): mel sliced by `token_offset * 2` (`:436`); the **full mel history is kept and re-fed to the vocoder** (`:438-443`); the vocoder output is sliced by a running `speech_offset` (`:447-449`).
- Inter-chunk delay = flow (10 DiT Euler steps over the prefix) + vocoder time for the prefix, plus up to 100 ms polling granularity. The LLM can run ahead in its thread; there is no bounded queue or back-pressure.
- Concurrent playback: the library yields tensors; the caller (Gradio `autoplay`/`streaming=True` in `webui.py:145`, or FastAPI `StreamingResponse` in `runtime/python/fastapi/server.py:40-50`) plays them while generation continues. Note: the FastAPI endpoints do **not** pass `stream=True`, so at this commit the HTTP server effectively returns one final chunk per sentence, despite the `StreamingResponse` wrapper (`server.py:49`, `57`, `65`, `73`, `81`). The Gradio UI does expose a stream toggle (`webui.py:34`, `99-115`).

---

## 3. Streaming verification summary

| Question | Answer | Evidence |
| --- | --- | --- |
| `inference_stream` exists at the pinned version? | **No.** Removed/renamed; streaming is the `stream=` kwarg. | `cli/cosyvoice.py` (whole file, 239 lines), `example.py:13-14` comment "change stream=True", `webui.py:99-115` |
| `inference_bistream` exists? | **Yes, on the LM class only** (`Qwen2LM`/`CosyVoice3LM`); not on the `CosyVoice3` facade. | `llm/llm.py:551-661`; caller `cli/model.py:104-111` |
| First fragment before the whole phrase? | **Yes** - yielded inside the loop while the LLM thread is still decoding; `llm_end_dict` only gates the exit/final chunk. | `model.py:343-363` |
| First chunk size | 25 speech tokens (1.0 s of audio) + prompt padding + 3 look-ahead tokens. | `model.py:345-350`, `410` |
| Subsequent chunk mechanism | Token buffer drained by `token_hop_len`, hop doubles to 100 tokens (4 s). | `model.py:359-360` |
| Prefix recomputation | **Yes**: full token prefix passed to flow each chunk; full mel history passed to vocoder each chunk. | `model.py:350`, `436`, `438-449`; `flow/flow.py:386-411` |
| Caching | LLM KV cache (Qwen2 `past_key_values`); deterministic flow noise; growing mel cache in the vocoder. No flow KV cache. | `llm/llm.py:242-254`, `537-549`; `flow_matching.py:200`, `222`; `model.py:438-443` |
| Concurrent playback while generating | Caller-side; LLM thread runs concurrently with flow/vocoder. | `model.py:188-191`, `338-342` |
| Finalization | Remaining tokens decoded with `finalize=True`; flow and vocoder switch to non-trimmed/uncached final paths. | `model.py:364-374`, `425-449`; `flow.py:391-394`; `generator.py:673-727` |
| "150 ms latency" (README/card) | **UNVERIFIED.** Time-to-first-audio requires the LLM to emit >= 28 tokens plus prompt prefill, then 10 DiT steps + vocoder. Hardware-dependent; the figure describes time-to-first-audio, not chunk duration. | README/card claim; code above |

Additional observation: `self.token_hop_len` is mutated on the shared model instance (`model.py:360`), not per session. With concurrent requests (FastAPI threadpool / multiple Gradio sessions) chunk sizing is a shared-state race; the per-session dictionaries are UUID-keyed but the hop length is not.

---

## 4. Languages

### Documented (claims, not trusted as verified)
- Checkpoint card metadata tags `zh, en, fr, es, ja, ko, it, ru, de` (`huggingface.co/FunAudioLLM/Fun-CosyVoice3-0.5B-2512/raw/main/README.md:3-12`).
- README and paper (arXiv 2505.17589v2, fetched 2026-12-08) claim 9 languages including Russian and Spanish, cross-lingual zero-shot cloning, and bi-streaming.

### Verified in source
- The text tokenizer is a multilingual Qwen BPE (`tokenizer/tokenizer.py:316-327`); Cyrillic and Latin scripts are tokenized by the Qwen vocabulary (a Russian/Spanish-specific check was not run).
- Only Chinese and English have normalization branches (`frontend.py:141-158`). Russian and Spanish fall into the English branch: `inflect.number_to_words` (English) is applied to any digit sequence (`frontend.py:156`; `frontend_utils.py:42-58`), and the splitter uses English punctuation (`frontend_utils.py:78-81`).
- Cross-lingual mode exists in code: `frontend_cross_lingual` deletes prompt text and LLM prompt speech tokens (`frontend.py:191-198`); the flow still receives prompt mel + speaker embedding, so the prompt voice/accent conditions the output.
- For CosyVoice 3, `<|endofprompt|>` must be present in the LLM text; in cross-lingual use the target text itself must carry the instruction prefix, e.g. `You are a helpful assistant.<|endofprompt|>...` (`llm.py:479`; `example.py:81-83`).
- Stability measures: repetition-aware sampling (`utils/common.py:138`) and suppression of runs of silent/breath tokens longer than 5 (`model.py:102`, `121-128`, `423`).

### Quality per scenario
| Scenario | Status |
| --- | --- |
| Russian | Documented support; **quality UNVERIFIED** (no local audio, no published ru metrics; README eval table is zh/en/test-hard only). |
| Spanish | Same: documented tag, **UNVERIFIED** quality. |
| Cross-lingual RU prompt -> ES text | Code path exists; **UNVERIFIED** for this pair (accent carryover from the prompt is expected by design). |
| Russian names / game terms | **UNVERIFIED**; no transliteration or stress handling; Cyrillic handled only by the generic BPE. Known concrete defect: numbers in Russian text are spoken as English words. |
| Intonation | Paper claims improvement; **UNVERIFIED** locally. |
| Voice stability | RAS + silent-token filter exist; **UNVERIFIED** perceptually. |
| Zero-shot cloning | Code path verified (prompt tokens + 192-d speaker embedding + prompt mel); perceptual quality **UNVERIFIED**. |
| Short phrases | `min_len = 2 x text tokens`; first chunk threshold (28+ tokens) may exceed a short phrase, so short input is effectively one chunk; a warning fires when text < 0.5 x prompt text (`cli/cosyvoice.py:94-95`). |
| Long phrases | Split at <= 80 text tokens per sentence (`frontend.py:151-158`); max 20 speech tokens per text token (`llm.py:498`); per-sentence prompt re-prefill; O(n^2) per-chunk compute within a sentence. |

---

## 5. Licenses per component

| Component | Version / commit | URL | License | Commercial use | Redistribution obligations | Open questions |
| --- | --- | --- | --- | --- | --- | --- |
| CosyVoice code | `074ca6dc9e80a2f424f1f74b48bdd7d3fea531cc` (2026-05-25) | github.com/FunAudioLLM/CosyVoice | **Apache-2.0** (repo `LICENSE`) | Yes | Keep `LICENSE`, copyright notices, state changes to modified files; no `NOTICE` file exists in the repo | README "academic purposes only" disclaimer is not a license term - legal review advised |
| CosyVoice 3 checkpoint (`llm.pt`, `flow.pt`, `hift.pt`, `llm.rl.pt`, `flow.decoder.estimator.fp32.onnx`, `campplus.onnx`, `speech_tokenizer_v3*.onnx`, `CosyVoice-BlankEN/`, tokenizer files) | HF revision `29e01c4e8d000f4bcd70751be16fa94bf3d85a18` (2026-02-03) | huggingface.co/FunAudioLLM/Fun-CosyVoice3-0.5B-2512 | **Apache-2.0** (card frontmatter only; no LICENSE file in the repo) | Yes | Same Apache-2.0 obligations | ModelScope mirror reports an empty license field (UNVERIFIED there); whether the card covers every bundled ONNX/PT file is an assumption |
| Speech tokenizer (v3 ONNX) | Bundled in checkpoint | as above | Covered by checkpoint card (Apache-2.0) | Yes | as above | No separate license/provenance document; acknowledgements credit FunASR/FunCodec |
| Speaker encoder (`campplus.onnx`) | Bundled in checkpoint | as above | Covered by checkpoint card | Yes | as above | Originates from CAM++/3D-Speaker lineage; upstream license not separately verified |
| Vocoder (`hift.pt`, CausalHiFTGenerator) | Bundled in checkpoint | as above | Covered by checkpoint card | Yes | as above | - |
| Text frontend | Qwen tokenizer files in checkpoint; `wetext` 0.0.4 pinned (`requirements.txt:41`), PyPI 0.2.1 declares `license_expression: Apache-2.0`; `ttsfrd` optional | pypi.org/project/wetext | wetext Apache-2.0 (0.2.1 metadata); ttsfrd repo metadata Apache-2.0 | Yes | Keep notices | wetext 0.0.4 license UNVERIFIED; `ttsfrd` wheel is a binary blob (Linux x86_64 only, cp38/cp310) with no separate license text - UNVERIFIED |
| `ttsfrd` resource | `FunAudioLLM/CosyVoice-ttsfrd` (revision `8c0f9244a4f7622bf8017cad347ed334f0b8f735`) | huggingface.co/FunAudioLLM/CosyVoice-ttsfrd | HF metadata: Apache-2.0 | Yes | Keep notices | Binary wheel licensing unclear; not usable on Windows |
| Matcha-TTS submodule (flow code imports) | `dd9105b34bf2be2230f4aa1e4769fb586a3c824e` | github.com/shivammehta25/Matcha-TTS | **MIT** (verified at that commit) | Yes | Include MIT copyright/permission notice | - |
| Qwen2 backbone (`CosyVoice-BlankEN`) | Config: `Qwen2ForCausalLM`, hidden 896, 24 layers, 14 heads, 2 KV heads, vocab 151936 | huggingface.co/FunAudioLLM/Fun-CosyVoice3-0.5B-2512 | Apache-2.0 via checkpoint card; upstream Qwen2 family is Apache-2.0 | Yes | as checkpoint | Exact base model/version not stated - UNVERIFIED |
| Runtime deps used by path | `openai-whisper` 20231117 pinned (`requirements.txt:25`); `inflect` 7.3.1 | pypi | whisper MIT (current metadata); inflect MIT (current metadata) | Yes | Keep notices | Pinned versions' metadata not individually checked |
| Training data | 1M hours, 9 languages (paper abstract) | not released | undisclosed | - | - | **UNVERIFIED** provenance; potential third-party data claims flow into the weights |

Summary: the shipped stack (code + checkpoint) is declared Apache-2.0 and permits commercial use. MIT applies only to Matcha-TTS. The weak spots are the bundled ONNX/PT sub-weights without individual provenance documents, the binary `ttsfrd` wheel, and undisclosed training data.

---

## 6. Top risks

1. **Latency scaling / prefix recomputation.** Each chunk re-runs the flow encoder, 10 DiT Euler steps and the full-mel vocoder over the whole prefix (`model.py:350`, `436-449`); chunks grow from 1 s to 4 s. Long utterances get progressively more expensive, and `token_hop_len` is shared mutable state across concurrent requests (`model.py:360`). Time-to-first-audio also depends on >= 28 LLM tokens, so the 150 ms claim is unverified on any given machine.
2. **Russian/Spanish quality is unverified and the frontend is English-centric.** No RU/ES normalization; digits in Russian text are verbalized in English (`frontend.py:156`); no stress or transliteration for Russian names/game terms; published metrics exist only for Chinese/English. Cross-lingual RU->ES has a code path but no evidence of quality.
3. **Provenance/licensing gaps around the checkpoint.** Apache-2.0 is asserted only via the HF card frontmatter (no LICENSE file; ModelScope field empty) for a bundle that includes the speech tokenizer, speaker encoder and vocoder, and the 1M-hour training data is undisclosed. The README's "academic purposes only" disclaimer conflicts in spirit with the Apache-2.0 grant and should be reviewed before commercial use.

---

## 7. Evidence index (files read at the pin)

- `LICENSE`, `README.md`, `requirements.txt`, `example.py`, `webui.py`, `.gitmodules`
- `cosyvoice/cli/cosyvoice.py`, `cli/frontend.py`, `cli/model.py`
- `cosyvoice/llm/llm.py`
- `cosyvoice/flow/flow.py`, `flow/flow_matching.py`, `flow/decoder.py`, `flow/DiT/dit.py`
- `cosyvoice/hifigan/generator.py`
- `cosyvoice/tokenizer/tokenizer.py`, `cosyvoice/utils/frontend_utils.py`, `cosyvoice/utils/common.py`
- `cosyvoice/transformer/upsample_encoder.py`
- `runtime/python/fastapi/server.py`
- Checkpoint repo text/metadata: `README.md` (card), `cosyvoice3.yaml`, `CosyVoice-BlankEN/config.json`; HF API metadata for `Fun-CosyVoice3-0.5B-2512` and `CosyVoice-ttsfrd`
- Matcha-TTS `LICENSE` at the pinned submodule commit; PyPI metadata for `wetext`, `inflect`, `openai-whisper`
