# ZONOS streaming audit

- Date: 2026-12-08. Read-only research; no downloads, no weights/env changes, no benchmark run.
- Auraloom repo `C:\Users\cyril\Downloads\123\redz_mx_soundboard`, branch `perf/latency-diagnosis-2026-12-07`, HEAD `8e63854f3bb6680e7de18c170a5de032fdb9eb90` (verified).
- Installed port: HF remote code of `Zyphra/ZONOS3-Mini-hf`, snapshot `e39d30df560125d9c434acd5cb0e83e4c2d64e0d` (`modeling_zonos3.py`, 73 199 B; `configuration_zonos3.py`), driven by `01-ПРОЕКТ/tools/tts_backends.py:1144-1174`.

## 1. Fixed upstream identity

- Official repo: **`Zyphra/ZONOS3-Mini`**, default branch **`main`**, HEAD **`77a3bafdeb2eb2b99d1c15d2bf3339b6062bfc74`** (2026-12-07, verified via GitHub API).
- Note: `Zyphra/Zonos` is the older v0.1 project (a different model). Its open-source code does not implement streaming (issue #41, 2025-02-12: "I don't think the open source version of the code is written to support streaming though, so you'd have to implement it"). The installed ZONOS3-Mini is served by the newer `ZONOS3-Mini` repo, which does implement it.
- Streaming feature commits:
  - **`29558d87afe3e60b587f2f024fcd527055666703`** (2026-11-07) "Stateful prefix streaming everywhere: chunk ramp 1, 2, 4, 8, 15; hold-back 0; no re-decode".
  - **`48c934dda012dab14012df09b71f680cb1a7696f`** (2026-11-08) "TTFA: early partial-frame decode by default, codec CUDA graphs, primed silence stream, normalize-ahead".
- Key changed files at HEAD: `model/src/zonos3/tts/stream.py` (`StreamDecoder`, `StreamSettings`, `PrefixDecoder`), `model/src/zonos3/codec/istft_head_a_20261002/stream.py` (`ISTFTStream`), `servers/sgl/src/zonos3_sgl/tokenizer/vocoder.py` (`TTSVocoderManager`), `model/src/zonos3/reference/synth.py`, plus the MLX, ggml, web runtimes and `docs/tts_architecture.md`, `servers/api/openapi.yaml`.

## 2. Streaming mechanism (verified in source)

This is **true early audio**, not slicing a finished waveform.

- The LM (`generate_rows`) samples delayed rows frame by frame (`codebook j of frame f` rides `row f+j`), keeping an in-place LM cache (`Zonos3MiniCache`: KV for global-attention layers, conv and GDN recurrent state for Gated DeltaNet layers).
- `StreamDecoder.push(row, eos_frame, finished)` feeds each row into a per-request buffer. In **prefix** mode, `PrefixDecoder` drives a **stateful codec stream** (`ISTFTStream`: conv histories, per-layer KV caches, overlap-add iSTFT, FIR mixer, resampler state). Nothing is decoded twice; at EOS the same stream continues and is flushed.
- Chunk ramp `prefix_need = min(chunk, first_chunk + emitted - prefill)`: **1, 2, 4, 8, 15, 15...** frames (15 frames = 1 s), behind `hold_back` (default 0). Defaults: `chunk=15`, `first_chunk=1`, `hold_back=0`; overridable via `ZONOS3_PREFIX_STREAM_*_FRAMES`.
- First audio needs **9 (shear) + 1 generated frames** (~0.67 s of frames at 15 Hz, about 10 LM steps after prefill), decoded while generation continues. Upstream-measured on one H100: TTFA p50 **~52.5 ms at k=10**, **~24.4 ms at k=1** (early partial-frame decode); not measured locally.
- **Speaker conditioning** is unchanged: embedding row or raw reference prefix (up to 900 frames / 60 s), speaker-CFG twin, and `decode_context_frames` (default 30) of reference tail as left decoder context.
- **Caching**: LM KV/GDN cache; codec stream state; the silence-prefill stream is decoded once and forked per request (`ISTFTStream.fork`), so the first chunk is generated frames only.
- **Chunk handling / early decode**: a frame may be decoded once its first `stream_codebooks` codebooks arrived (default 1, scope `first`; missing residual codes reach the codec as -1). Whole mode instead decodes at EOS and re-decodes the last `overlap_frames` (default 4) rows.
- **GPU support**: yes, in every native runtime: CUDA/Mini-SGLang server (H100 tested), MLX (Apple), ggml C++ (CPU/CUDA/Metal/Vulkan), WebGPU browser. Codec CUDA graphs are captured per chunk shape.
- **Limits of the streaming mode**: context 32 768 positions and 10 min audio per generation; codec KV cache full at 150 frames; chunk-boundary changes move CUDA bf16 PCM by ~1e-3 RMS (fp32 CPU is exact); early partial-frame decode at k=1 gives 23.9 dB waveform SNR vs complete decode (scope `first`; 6.5 dB with `all`); `hold_back` trades latency for exactness; whole mode is not early.
- **API**: HTTP `POST /v2/generate` with `stream: true`, `stream_decode: prefix|whole`, `stream_codebooks`, `stream_codebooks_scope` (prefix is the server default for streaming responses). Offline: `TTSLLM.generate_stream(text, TTSSamplingParams, speaker_embedding=...)` in `zonos3_sgl.tts`; reference: `zonos3.reference.synth.synthesize(..., on_audio=...)`.

## 3. Installed port vs upstream

`tts_backends.py:1144-1174` (`Zonos3Backend.stream`) splits the text into clauses (`_split_tts_chunks`: sentences, then commas, then 6-word pieces) and calls `self.model.generate(...)` per clause. In the installed `modeling_zonos3.py`, `generate()` runs `generate_rows` to completion, `take_codes`, then `decode_codes(take)` in one codec call (`Zonos3MiniCodec.forward` decodes all frames), `output_stage`, and only then `_chunks(audio)` slices the finished waveform into 0.5 s pieces (with lead-silence trim).

Consequences: no sample is produced before the whole clause is generated and decoded; each clause restarts from scratch (no acoustic context shared across clauses); latency to first audio equals full first-clause synthesis. The HF model card states explicitly that streaming decode is **not included** ("the native runtimes serve them"). The port does expose `generate_rows`, a KV cache via `model(input_ids=rows, cache=cache)` and `decode_codes`, so the LM side is drivable; the missing piece is a stateful codec stream (the `_ISTFTHead` uses a whole-segment `torch.istft`, no state).

## 4. Licenses (primary sources)

- **Code (upstream repo)**: MIT. `LICENSE` at `77a3baf`: "MIT License, Copyright (c) 2026 Zyphra, Inc." README: "ZONOS3 is released under the MIT License."
- **Weights**: Apache-2.0. HF `Zyphra/ZONOS3-Mini` card: "Model weights are released under Apache 2.0"; HF repo metadata `License: apache-2.0`. Same for `ZONOS3-Mini-hf`.
- **Components (HF remote code)**: ported from the MIT repo, includes adapted AntSpeaker (Apache-2.0), HF Transformers Qwen3-Next (Apache-2.0), torchaudio (BSD-2-Clause); see `NOTICE` and `licenses/` (HF card).
- **Dependencies**: torch (BSD-3-Clause), transformers (Apache-2.0), numpy (BSD-3-Clause), safetensors (Apache-2.0), soundfile (BSD-3-Clause) - declared package licenses, not re-fetched in this pass. `zyphra-textnorm` (optional normalizer): **UNVERIFIED**. espeak-ng phonemization is GPL-3.0 and opt-in only (`--group phonemize`), not needed for TTS.
- The project docs' claim "Zonos code MIT / weights Apache-2.0" matches the primary sources for ZONOS3-Mini.

## 5. Verdict

- Working upstream prefix-streaming implementation: **yes** - real frame-level early audio with a stateful codec stream, shipped in the native CUDA/MLX/ggml/WebGPU runtimes and the offline API.
- Usable for sub-second first audio: **yes** in the upstream native runtimes (upstream-measured ~24-56 ms p50 TTFA on H100); **no** in the installed HF port as-is (whole-clause decode then 0.5 s slicing); **uncertain** for a port of the upstream prefix decoder on top of the installed HF remote code, because the HF codec has no stateful `ISTFTStream` and the work is non-trivial (the LM side is already exposed).

## 6. Next measurement plan (not run here)

1. Baseline the current Auraloom path on the target GPU: time from `stream()` entry to the first non-empty yield for one short clause and one long sentence, N=20, same voice/seed; record first-chunk ms, total ms, audio seconds.
2. Prototype a row-driven decode: call `generate_rows` manually, collect rows, and decode with a ported `ISTFTStream` (upstream MIT) or the upstream `zonos3` package; measure time to first chunk and compare concatenated streaming output against `decode_codes` whole (RMS/SNR).
3. Measure chunk-boundary artifacts (SNR per boundary), VRAM for the LM cache + codec stream + primed fork, and TTFA under bf16 on the actual GPU.
4. Only then decide whether to replace the clause-splitting heuristic in `Zonos3Backend.stream` or to shell out to a native ZONOS3 server.

## Sources

- GitHub API `Zyphra/ZONOS3-Mini` repo/commits; `LICENSE`, `README.md`, `docs/tts_architecture.md`, `docs/api.md`, `model/src/zonos3/tts/stream.py` at `77a3baf`.
- HF model cards `Zyphra/ZONOS3-Mini` and `Zyphra/ZONOS3-Mini-hf`.
- Installed snapshot `e39d30df...` (`modeling_zonos3.py`, `config.json`) and Auraloom `01-ПРОЕКТ/tools/tts_backends.py`.
