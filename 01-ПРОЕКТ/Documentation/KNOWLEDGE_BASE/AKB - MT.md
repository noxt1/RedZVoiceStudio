---
tags:
  - auraloom
  - kb/mt
status: imported
imported: 2026-12-12
---

# Auraloom - MT

## Role in the product

Machine translation between Russian and Spanish uses opus-mt models (`opus-mt-ru-es`, `opus-mt-es-ru`) with chains, cache and glossary (`IMPLEMENTED`). The streaming prototype wraps it in a context-aware `MtAdapter` with a bounded per-session context window (RU source phrases for the outgoing session, ES source phrases for the incoming one).

## Model state (2026-12-11 audit)

- `opus-mt-ru-es` @ `f7fd0cd6...` and `opus-mt-es-ru` @ `e49a0dcd...` are complete in the production cache: `pytorch_model.bin` 308,863,317 bytes each (a symlink that `Get-Item` shows as 0, but `Get-FileHash` reads it fully; ru-es SHA-256 `b2e65baf...`).
- A flat verified copy of ru-es exists at `B:\Auraloom-Stage5-Runtime-2026-12-11\models\opus-mt-ru-es\pytorch_model.bin` with the same SHA-256 - a restore source without downloading.
- The "0-byte weights" finding is a false positive; no re-download needed.

## Performance decision

**D-08: MT stays on CPU fp16.** A paired measurement on identical weights showed CPU fp16 is exactly 2x faster than fp32 (62-282 ms vs 130-562 ms) and CUDA gives no gain when the game is running (67-276 ms). The older RC513 recommendation (`908/301/210 ms` toward fp32/CUDA) is considered refuted since 2026-12-08. Saving: no VRAM used by MT.

## Latency band

Historical ASR/MT/output band: 291-777 ms for the full non-TTS part. Night-shift re-aggregation: VAD endpoint 670 ms + ASR 216 ms + MT 139 ms before TTS starts (component numbers from existing artifacts, `DERIVED` for the sum).

## Memory

MT-only stage isolation produced **0** sawtooth drops in the 60-minute attribution - the host-memory sawtooth is ASR/CTranslate2, not MT (see [[AKB - ASR]]).

## Related notes

[[AKB - ASR]] | [[AKB - Performance]] | [[AKB - Decisions]] | [[AKB - Streaming Engine]]

## Primary sources

- `01-РџР РћР•РљРў/Documentation/DECISIONS.md` (D-08)
- `01-РџР РћР•РљРў/Documentation/AUDIT/DEEP_AUDIT_LATENCY_MT_LICENSES_2026-12-08.md` (untracked in the working tree)
- `01-РџР РћР•РљРў/Documentation/AUDIT/LATENCY_DIAGNOSIS_RC513_2026-12-07.md`
- `01-РџР РћР•РљРў/Documentation/REPORTS/STREAMING_ENGINE_ARCHITECTURE_AUDIT_2026-12-11.md`
- `B:\Auraloom-Stage5-NightShift-2026-12-11\NIGHT_ASR_MT_AUDIT.md`
