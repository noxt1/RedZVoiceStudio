---
tags:
  - auraloom
  - kb/asr
status: imported
imported: 2026-12-12
---

# Auraloom - ASR

## Role in the product

faster-whisper is the speech recognizer of the live path: outgoing user speech and partial incoming speech (`IMPLEMENTED` in the architecture matrix). In the real-model Streaming Engine validation it ran as faster-whisper large-v3-turbo `int8_float16` on CUDA (engine venv Python 3.12.9, torch 2.11.0+cu128).

## Model state (2026-12-11 audit)

- Production cache: `C:\Users\cyril\.cache\huggingface\hub` (default via `model_registry.hf_hub_dir()`).
- ASR snapshot `mobiuslabsgmbh/faster-whisper-large-v3-turbo` @ `refs/main 0a363e91...` is **complete**: `model.bin` 1,617,884,929 bytes (symlink chain to a shared blob), config 2,263, tokenizer 2,710,337, vocabulary 1,068,114.
- The Stage 4 finding "ASR/MT weights are 0-byte placeholders" is a **false positive** for the product runtime: (a) Windows displays symlinks as length 0 and (b) Hugging Face `.no_exist` sentinel files were counted as missing weights by a naive walk. The Stage 5 harness actually loaded ASR on CUDA on 2026-12-11 (load 1474.7 ms) and ran 11 phrases with WER/CER 0.0. No re-download is needed; complete backups exist on B:.

## Memory attribution (2026-12-11)

The repeated ~130 MB host-memory sawtooth belongs to the ASR stage, not to the Streaming Engine:

- Stage isolation over 5-minute loads: ASR-only 18 drops of exactly 129.7 MB; ASR+MT 8 drops (median 129.9 MB); Zonos-only 0; MT-only 0.
- 50-minute ASR-only run with a native external probe: the block is 4 x 32 MB write-combined host staging regions allocated by the CUDA runtime beneath CTranslate2 (`cudart` is statically linked into `ctranslate2.dll`; CT2 source has no `cudaHostAlloc` call). It is standalone `VirtualAlloc` memory - not heap, not the CT2 compute workspace, not the CT2 device caching allocator, not torch.
- The pool retains ~1.3-1.45 GB; in ASR-only it grew only ~20 MB over 40 min, plateaued, then fell ~218 MB when load stopped.
- Pinning is **not supported** by residency evidence, but the exact cudart call site is `UNVERIFIED` - ETW needs elevation (`wpr` returns Access denied 0x80070005 for a non-admin session).
- Verdict recorded: **allocator retention, not a confirmed leak.**

## Limits

- WER 0.0 was measured on synthetic/short corpora (11 phrases; 8+8 utterances in streaming validation) - not on real human microphone speech.
- Human listening, hardware and T7 remain `UNVERIFIED`.

## Related notes

[[AKB - MT]] | [[AKB - Performance]] | [[AKB - Streaming Engine]] | [[AKB - Testing]]

## Primary sources

- `01-РџР РћР•РљРў/Documentation/ARCHITECTURE.md`
- `01-РџР РћР•РљРў/Documentation/REPORTS/ASR_MEMORY_ATTRIBUTION_2026-12-11.md`
- `01-РџР РћР•РљРў/Documentation/REPORTS/STREAMING_MEMORY_ATTRIBUTION_2026-12-11.md`
- `01-РџР РћР•РљРў/Documentation/REPORTS/STREAMING_ENGINE_REAL_MODELS_2026-12-11.md`
- `B:\Auraloom-Stage5-NightShift-2026-12-11\NIGHT_ASR_MT_AUDIT.md`
- Raw data: `B:\Auraloom-ASR-Memory-Attribution-2026-12-11\`
