---
tags:
  - auraloom
  - kb/streaming
status: imported
imported: 2026-12-12
---

# Auraloom - Streaming Engine

Stage 3 of `ROADMAP.md`: a unified streaming owner for TTS/playback. The contract package is `auraloom_stream/` (numpy-only core). The product engine is **not** replaced: `AURALOOM_STREAMING_ENGINE` is off by default and the old engine stays the production default.

## What exists (2026-12-11/12)

| Layer | State |
|---|---|
| Contracts `auraloom_stream.core` | Frozen in Wave 1: `I-01` `TTSBackend` + capabilities, `I-02` `StreamRequest`/`AudioChunk`/`StreamMetrics`, `I-03` `ack`/`cancel`/`flush`; scheduler FSM, buffer classes, sink names, T0-T9 metrics, lifecycle FSM |
| Prototype `session.py`, `adapters.py`, `runtime.py` | Built and tested 2026-12-11: independent per-direction sessions (`out-1`, `in-1`), routing invariants, bounded PCM buffer, cancellation manager, telemetry |
| Integration into `tools/live_translate.py` / `app/qtapp` | **NOT DONE**; old engine remains fallback |
| Real-model validation | L3 PASS for both directions (quality, segments, routing); latency about equal to the old engine; soak **FAIL on working-set plateau** (VRAM flat) |
| Mid-TTS cancellation | Honoured only at the next clause/chunk boundary; inside `model.generate()` it is not interruptible - proposal only |
| Hardware/T7/human listening | `UNVERIFIED` |

## Architecture audit verdict (2026-12-11)

`auraloom_stream` is the correct contract base for Stage 3: it already absorbs the existing mechanisms by name. The audit found the contract package complete but the session layer and every concrete runtime component missing. The prototype adds exactly those without changing the contracts. A second parallel architecture is not allowed and was not created.

Component map highlights: Audio Capture Manager - existing `wasapi_loopback`/`mic_bridge`, no new contract; Independent Stream Sessions - prototype; VAD/segmentation - GAP; Streaming ASR/MT/TTS adapters - prototype protocols; Unified Scheduler with credit/ACK - GAP; PCM Buffer Manager - prototype; Playback Controller - prototype, real PortAudio callback not wired; Cancellation Manager - prototype; telemetry - prototype.

Hard routing invariants: incoming can never reach the CABLE sink; incoming activity never closes the mic gate; cancelling one direction does not touch the other.

## Memory work (2026-12-11)

| Run | Result |
|---|---|
| 30-min soak, real models | VRAM 3244->3248 MB flat; working set +85 MB almost linear -> **FAIL** on plateau criterion (64 MB threshold) |
| 12-min instrumented soak | No leak in the engine; bounded containers below limits (`_retired` 133 <= 512, metrics 263 <= 512, cancel <= 256, queues 32); private sawtooth +156/-156 MB repeated; working set fully evictable; old engine drifts at least as much |
| 60-min attribution | Private bytes 9630->9854 MB under load, +1.88 MB/min with no decay; plateau NOT reached; after drain flat in idle; stage isolation: only ASR reproduces the sawtooth (18 drops of 129.7 MB), Zonos-only and MT-only 0 |
| 50-min ASR-only native probe | The ~130 MB block is 4 x 32 MB write-combined host staging regions from the CUDA runtime under CTranslate2; standalone VirtualAlloc, not heap, not the CT2 workspace or device allocator, not torch. Pool retained ~1.3-1.45 GB, grew only ~20 MB over 40 min then plateaued and fell ~218 MB when load stopped. Exact cudart call site `UNVERIFIED` (ETW needs elevation) |

Conclusion recorded in the reports: allocator retention, not a confirmed leak; the host-memory growth belongs to the ASR model stack, not to the Streaming Engine. Pinned host memory is `UNVERIFIED` because `torch.cuda.host_memory_stats()` returns `{}` in this build.

## Cancellation bound

The installed Zonos HF port runs `model.generate()` for a whole clause and cannot be interrupted inside it. `TTS_CANCELLATION_ARCHITECTURE_PROPOSAL_2026-12-11.md` records the bound and analyses five option families (earlier clause boundaries, shorter clauses, per-LM-step token check, abandonable worker, accept the bound). Status: **PROPOSAL, DOCUMENTATION ONLY** - nothing implemented or enabled. No quality trade is proposed without a listening gate.

## Related notes

[[AKB - Architecture]] | [[AKB - TTS]] | [[AKB - ASR]] | [[AKB - Performance]] | [[AKB - Testing]]

## Primary sources

- `01-РџР РћР•РљРў/Documentation/REPORTS/STREAMING_ENGINE_CONTRACTS.md`
- `01-РџР РћР•РљРў/Documentation/REPORTS/STREAMING_ENGINE_ARCHITECTURE_AUDIT_2026-12-11.md`
- `01-РџР РћР•РљРў/Documentation/REPORTS/STREAMING_ENGINE_PROTOTYPE_2026-12-11.md`
- `01-РџР РћР•РљРў/Documentation/REPORTS/STREAMING_ENGINE_REAL_MODELS_2026-12-11.md`
- `01-РџР РћР•РљРў/Documentation/REPORTS/STREAMING_ENGINE_SOAK_MEMORY_2026-12-11.md`
- `01-РџР РћР•РљРў/Documentation/REPORTS/STREAMING_MEMORY_ATTRIBUTION_2026-12-11.md`
- `01-РџР РћР•РљРў/Documentation/REPORTS/ASR_MEMORY_ATTRIBUTION_2026-12-11.md`
- `01-РџР РћР•РљРў/Documentation/REPORTS/TTS_CANCELLATION_ARCHITECTURE_PROPOSAL_2026-12-11.md`
- `01-РџР РћР•РљРў/Documentation/REPORTS/WAVE1_*`, `WAVE2_*`
- `B:\Auraloom-TTS-Research-2026-12-08\AURALOOM_STREAMING_ENGINE_ARCHITECTURE.md`
- `B:\Auraloom-TTS-Research-2026-12-08\AURALOOM_STREAMING_ENGINE_INTEGRATION_REVIEW.md`
- `B:\Auraloom-Stage5-NightShift-2026-12-11\NIGHT_STREAMING_LATENCY_RESEARCH.md`
