# STAGE4_ZONOS_BACKEND_ADAPTER

Real ZONOS3-Mini behind the frozen Wave 2 `TTSBackend` (`I-01`), and the
mapping from the real Zonos API to the Streaming Engine. No second backend
interface, no second cancellation mechanism, no second playback owner.

- Branch: `integration/stage4-runtime-validation-2026-12-10`
- Base: `bf4ac2f3f71b74b65bbf4bddab4538aacb20be55`
- Adapter: `experiments/stage4_runtime_validation/zonos3_stream_backend.py`
- Contract: `auraloom_stream/core/backend.py`, `types.py`, `conditioning.py`,
  `cancellation.py` (Wave 2)
- Real model: upstream `Zyphra/ZONOS3-Mini` @ `2921b8821772b0bd10a04456863d21abf9d2f283`
  (MIT code, Apache-2.0 weights), local HF snapshot
  `B:\Auraloom-TTS-Research-2026-12-08\models\hf\hub\models--Zyphra--ZONOS3-Mini`
- Runtime: Zonos research venv, Python 3.12.14, torch 2.9.1+cu128,
  transformers 4.57.3, `zonos3` 0.1.0 (editable from the upstream source tree)

## 1. Real ZONOS3-Mini API - what was actually verified

| Question | Verified fact | Evidence |
|---|---|---|
| Loading | `zonos3.reference.lm.Zonos3LM.load(path, device, dtype)` loads `params.json` + `model.pth` with mmap, meta-device construction, strict state dict. LM dir `lm/zonos3_mini` inside the snapshot. | run, `smoke_warm.json` |
| Inference API | `zonos3.reference.synth.synthesize(lm, request, assets=..., device=..., on_audio=..., stream=StreamSettings())` - the plain-PyTorch copy of the sgl server request path. Request is the v2 `GenerateRequest` dict. | source + run |
| Device / dtype | CUDA RTX 5080 16 GB; bf16. `f32` default of the reference, bf16 measured faster with the same API. | run |
| Speaker / reference conditioning | `speaker_mode="embedding"`: MECT 192-d embedding from a reference clip. `speaker_mode="reference"`: raw reference codes via dual codec - **imports `fcntl`, fails on Windows** in this upstream snapshot. | run + source |
| Partial generation | True prefix decode exists upstream: `zonos3.tts.stream.PrefixDecoder` on a stateful iSTFT codec stream; `on_audio` receives chunks while the LM is still generating. Chunk ramp 1,2,4,8,15 frames at 15 Hz. | source + measured chunk timeline |
| Stoppability | No cancel token in `generate_rows`/`synthesize`. The only in-flight hook exposed to a caller is the `on_audio` callback and the per-row prefix callback inside `synthesize`. The adapter cancels at chunk boundaries by raising from `on_audio` and by checking the token between yields; in-flight row/decode work completes first. Declared `cancel_granularity="chunk"`. | source + cancel runs |
| Internal buffers | Per-branch KV cache (`LMCache`), `PrefixDecoder` hold-back + stateful codec stream, prompt rows; no CUDA graphs in the reference path (JIT compile is paid once, ~33 s first request). | source + warmup measurement |
| Vocoder | Causal multi-resolution iSTFT head inside the codec (`zonos3.codec.istft_head_a_20261002`), owned by the backend - never by `auraloom_stream`. | source |
| CUDA state | After load: driver +3,8 GB; torch allocated 1,69 GB, reserved 3,54 GB. After warmup: allocated 2,30 GB, reserved 3,61 GB. | `smoke_warm.json`, `gpu_memory.json` |
| GPU release | `unload()` drops the LM/assets refs, `gc.collect()`, `empty_cache()`, `ipc_collect()`. Return to the driver is measured, not assumed. | `gpu_memory.json` |
| Upstream limits | `max_seqlen` frame budget, reference max seconds, `StreamSettings` validation (`chunk >= 1`, `first_chunk >= 1`, `hold_back >= 0`, `context >= chunk`), language registry. | source |

## 2. Mapping table

`real ZONOS API -> TTSBackend (I-01) -> Streaming Engine -> AudioChunk -> Playback`

| Real ZONOS API | I-01 `TTSBackend` | Streaming Engine owner | `AudioChunk` | Playback |
|---|---|---|---|---|
| `Zonos3LM.load` + `ReferenceAssets.load` | `load(cond, device)` | `ModelLifecycle` (M-09) owns the single instance | - | - |
| `assets.speaker_encoder(...)` on the reference clip | `prepare_conditioning(ref, token)` | `VoiceConditioningCache` (M-03) owns the artifact | - | - |
| Speaker embedding row | `set_conditioning(cond) -> bool` | M-03 / M-09 switch transaction | - | - |
| `synthesize(..., on_audio=...)` row loop + `PrefixDecoder` | `stream(text, lang, params, token)` | `StreamingScheduler` (M-04) pulls | `AudioChunk(pcm=f32 mono, sample_rate=44100, seq, seam=False, final=False)` | `AudioChunkBuffer` (M-05) -> `AudioPlayback` (M-06) -> `SinkLedger` (T6) |
| `StreamSettings(first_chunk, chunk, hold_back)` | `capabilities().chunk_ms_range`, `hold_back_ramp_ms` (0 today) | `ChunkPolicy` | chunk size/seq | pre-roll policy |
| EOS / `finished` from `generate_rows` | generator ends; `stream_end` | request terminal event | `final` marker (not used - the end is authoritative) | drain / flush |
| `torch.cuda.OutOfMemoryError`, plan `ValueError` | `BackendOOM` / `InvalidAudio` / `StreamError` | request terminal `FAILED` / `PARTIAL_FAILED` | discard unplayed | played samples kept |
| No upstream cancel token | `CancelToken` checked per chunk (`on_audio`) and between yields | `CancellationManager` (M-08) is the only mechanism | no chunk after cancel | buffer discards `offset >= played` |
| LACI, steering, accents, phonemes, edit, ASR worker, sgl HTTP server | not used by this adapter | - | - | - |

## 3. Contract methods

| Method | Implementation | Error handling |
|---|---|---|
| `backend_id` | `"zonos3-mini"` | - |
| `capabilities()` | prefix: INCREMENTAL, 44 100 Hz, `early_partial_decode=False`, `suspend_resume="none"`, `latent_handoff="pcm_only"`, `conditioning_lifecycle="cached"`, `thread_safe=False`; streaming: CLAUSE; baseline: ONESHOT | enum validation by the contract |
| `prepare_conditioning()` | reference WAV -> MECT embedding; text-free artifact | `InvalidAudio` for missing/empty reference; `RequestCancelled` if the token is set |
| `load()` | idempotent model load + conditioning apply | `TypeError` for a non-artifact |
| `set_conditioning()` | swaps the artifact; `False` before load | never mutates the artifact |
| `warmup()` | real short synthesis; `True` only if PCM was produced | exceptions -> `False` |
| `stream()` | worker thread -> bounded queue -> `AudioChunk`s | `BackendNotReady`, `UnsupportedLanguage`, `RequestCancelled`, forwarded decoder errors |
| `synth()` | concatenates `stream()` | same |
| `supports()` | ru/es/en/it/fr/de/pt/ja/ko/cmn/ar | declared languages only |
| `stats()` | `BackendStats` with real counters and torch memory | numbers only |
| `unload()` | drops refs, gc, empty_cache, ipc_collect | measured |

## 4. Modes (all through `stream()`)

| Mode | What it does | Declared streaming |
|---|---|---|
| `prefix` | row-driven prefix decode, `on_audio` while generating | INCREMENTAL |
| `streaming` | whole-clause decode, then 0.5 s slices (installed HF-port behaviour) | CLAUSE |
| `baseline` | whole-clause decode, one chunk | ONESHOT |

`early_partial_decode` stays OFF in every mode: the D-25 quality gate and the
human listening have not passed, so the Fake's output is not a reason to
enable it.

## 5. Not done / limits

- The adapter uses the upstream plain-PyTorch reference, not the sgl CUDA
  server (not installed here, Linux-only). Absolute numbers are this
  implementation's, not the server's.
- `speaker_mode="reference"` (raw reference codes) cannot run on Windows in
  this snapshot (`fcntl`).
- LACI / steering / accents are out of scope for Stage 4 integration.
