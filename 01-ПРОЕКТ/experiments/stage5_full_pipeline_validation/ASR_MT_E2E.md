# ASR_MT_E2E - Direction A: real ASR and MT restored

Stage 5 of the Wave integration chain. Branch
`integration/stage5-full-pipeline-validation-2026-12-11`, base
`01a6a3f5b2cf40fe5e66d995c55eccf5dd2a3c6a`.

Harness: `stage5_asr_mt.py`, `stage5_models.py`. Raw (test text lives only
here): `B:\Auraloom-Stage5-Runtime-2026-12-11\raw\asr_mt_e2e.json`,
`model_inventory.json`.

## 1. What was blocking Stage 4

Stage 4 concluded "0-byte placeholders" in the local HF cache and marked
ASR/MT `BLOCKED`. Stage 5 re-inventoried every cache store today:

| Store | ASR | MT ru->es | MT es->ru |
|---|---|---|---|
| `C:\Users\cyril\.cache\huggingface\hub` (product default) | complete snapshot `0a363e9` | complete `f7fd0cd` + `6d7aef0` | complete `e49a0dc` + `8dd15f4` |
| `B:\Auraloom-Backup-2026-12-06\04-models-hf\hub` | same commit, identical bytes | same commits | same commits |
| `B:\Auraloom-TTS-Research-2026-12-08\models\hf\hub` | - | - | - |

The C: snapshots are symlinks into a shared blob store; a naive listing that
does not follow links shows length 0 (the Stage 4 reading). Following the links,
every required file is non-zero today. No model was downloaded and **no second
copy was created**: the runtime uses the existing user cache.

## 2. Provenance

| Model | Id | Snapshot | Key files (size, SHA-256) |
|---|---|---|---|
| ASR | `mobiuslabsgmbh/faster-whisper-large-v3-turbo` | commit `0a363e9161cbc7ed1431c9597a8ceaf0c4f78fcf` | `model.bin` 1 617 884 929 B, `e76620f83d5f5b69efd3d87e3dc180c1bd21df9fbebacfd4335e5e1efcc018da`; `config.json` 2 263 B, `b0253ea6...9b3a9b7e`; `tokenizer.json` 2 710 337 B, `297b1337...c1871fd`; `vocabulary.json` 1 068 114 B, `c69260f2...690c1` |
| MT ru->es | `Helsinki-NLP/opus-mt-ru-es` | `f7fd0cd65fab2ef22ff4e4e1a4237feddf0d067b` | `pytorch_model.bin` 308 863 317 B, `b2e65bafe629323d0b343a58999a804153fa08af3ceffe29aa223b99bf536f37`; `model.safetensors` 308 838 776 B, `183e6ff4...dfdeb`; `source.spm` 1 060 731 B, `581d0ce3...1c99c`; `target.spm` 829 382 B, `b309d8a5...fa636f`; `vocab.json` 2 619 455 B, `394d9f77...f95e8a674bcac` |

The same files in the C: user cache and the B: backup cache have **identical
SHA-256**. The ASR snapshot is the same commit the product expects
(`tools/live_translate.py: ASR_MODEL`); the MT snapshot is the product pair
(`Helsinki-NLP/opus-mt-ru-es`). No fallback model was substituted: the small /
medium whisper fallbacks were not loaded.

## 3. Load status (RTX 5080 16 GB)

| Item | Value |
|---|---|
| ASR device / compute | CUDA / float16 |
| ASR load | 1 475 ms (cold in-process) |
| Driver VRAM before / after ASR load | 2 252 / 4 495 MB (+2 243 MB, includes the CUDA context) |
| MT device | CPU float32 (the product's documented choice) |
| Process RSS before / after all models | 684 / 1 876 MB |
| Threads | 37 -> 50 |

No engine/model file was moved or modified; the runtime only pointed at the
existing cache (`HF_HUB_OFFLINE=1`).

## 4. Results (11 stimuli, 3 repeats each)

Stimuli are the Stage 4 RU speech renders of the frozen corpus (known text) -
short, medium, long - plus a pause variant (0.45 s inserted silence) and a
10 dB SNR noise variant.

| Metric | P50 | P90 | P95 | n |
|---|---|---|---|---|
| ASR | 216.1 ms | 303.3 | 325.8 | 11 |
| MT | 139.0 ms | 375.4 | 454.3 | 11 |
| ASR -> MT sequential | **360.7 ms** | 673.2 | 787.4 | 11 |
| WER | 0.000 | 0.000 | 0.000 | 11 |
| CER | 0.000 | 0.000 | 0.000 | 11 |

Per bucket (P50, ASR+MT): short 338.1 ms, medium 360.7 ms, long 673.2 ms.
Pauses: 360.7 ms, WER 0. Noise 10 dB: 334.6 ms, WER 0.

Every run used the real weights above; there was no placeholder and no hidden
backend switch (the loaded snapshot path and commit are recorded in the raw
JSON).

## 5. Limits and status

- The stimuli are TTS-rendered speech, not human recordings; WER 0 shows the
  chain works on clean Russian, it is not a field-accuracy claim.
- MT output quality is recorded per row in the B: artifact; the round-trip
  check is auxiliary. Human listening is Stage 6.
- One machine, one GPU shared with desktop apps.

**Status: PASS** for restoring and running the real ASR/MT (real weights in
every run, no placeholders, reproducible on the target PC, documented
latencies). The full single-process E2E with TTS remains composed across
interpreters - see `LATENCY_BUDGET.md`.
