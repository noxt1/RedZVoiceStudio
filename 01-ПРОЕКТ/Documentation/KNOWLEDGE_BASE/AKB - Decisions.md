---
tags:
  - auraloom
  - kb/decisions
status: imported
imported: 2026-12-12
---

# Auraloom - Decisions

`01-РџР РћР•РљРў/Documentation/DECISIONS.md` is an **append-only decision journal** (D-01...D-38 as of 2026-12-12). It is not the legal decision log: licence decisions stay in `LEGAL/LICENSE_DECISIONS.md` and are linked from here.

## Journal rules

- Old entries are not rewritten; a newer decision marks the old one `SUPERSEDED`.
- A decision is not execution. Statuses: `DECIDED`, `ENFORCED`, `NOT ENFORCED`, `PARTIAL`, `OPEN`, `SUPERSEDED`.
- No decision is closed without evidence (code, test, document or measurement).
- `B:` material is preliminary; the repository is canonical.

## Decision index (titles verbatim from the journal)

| ID | Decision |
|---|---|
| D-01 | XTTS-v2 excluded from the commercial delivery - `DECIDED`, execution `NOT ENFORCED` |
| D-02 | Voice resources will be replaced - `DECIDED`, execution `OPEN` |
| D-03 | MOSS-TTS-Realtime excluded from the commercial composition |
| D-04 | Silero VAD accepted as MIT (ONNX weights) - documentation `PARTIAL` |
| D-05 | Zonos3-Mini is an interim base, not the final goal |
| D-06 | Strategic goal: own Streaming Engine and own voice model |
| D-07 | Prefer upstream Zonos prefix streaming over the current HF port |
| D-08 | MT stays on CPU fp16 (paired measurement beats RC513's CUDA recommendation) |
| D-09 | Qt: PySide6 6.12 under LGPLv3, ONEDIR build |
| D-10 | Build retention policy: CURRENT + PREVIOUS + STAGING |
| D-11 | Silero VAD: one MIT/APPROVED status with residual paperwork |
| D-12 | XTTS-v2: unconditional ban in the commercial edition (executes D-01) |
| D-13 | Offline: the main voice path is local, the product is not fully offline |
| D-14 | Latency: the owner's RC5.13 observation is kept separate from measurements |
| D-15 | Single source of truth for licences, policy and plan |
| D-16 | `played_ms` counts only samples actually taken by the device |
| D-17 | Incoming fallback output negotiates its rate with the device |
| D-18 | Teardown order and bounded retention of terminal records |
| D-19 | `rescale()` recomputes `pushed` and aggregates in the current rate domain |
| D-20 | Incoming stream ownership: publish under lock, start after it, stop outside the lock |
| D-21 | Underrun classification: a request tail is not starvation |
| D-22 | Absorption contract: Stage 3 absorbs existing mechanisms |
| D-23 | `played_ms`/`buffered_ms` in ACK: consumer facts only |
| D-24 | Cancel-before-switch and a cancellable gate acquisition |
| D-25 | Early partial decode is off by default until a quality gate and listening |
| D-26 | Playback ACK contract frozen: three events, schema, epoch/seq scope |
| D-27 | ACK delivery: coalescing in the GUI thread, written only when the engine is idle |
| D-28 | R-04: `_open_monitor` lock order - deadlock proved and fixed |
| D-29 | R-05: publish fallback playback before starting the thread |
| D-30 | IPC: inline synthesis blocks commands - measured, fix in M3 |
| D-31 | M3: synthesis on a persistent worker thread, IPC control plane independent |
| D-32 | R-06: PCM queues bounded by duration/elements/age with different policies |
| D-33 | F-2: ACK cursor registry consistent with SinkLedger, no re-registration |
| D-34 | F-1: `event_ts` / `ack_emit_ts` / `ack_receive_ts` separated |
| D-35 | MicBridge: explicit lifecycle and full rollback of a failed `start()` |
| D-36 | Stage 3.1 Human Listening Gate: `INCONCLUSIVE` - Prefix declared neither better nor worse |
| D-37 | Parallel work: four streams, one interface coordinator |
| D-38 | Wave 2: contract alignment (one I-01, fake per B, cache, cancellation) |

Statuses change over time - always read the entry itself in `DECISIONS.md` for the current status and evidence.

## Owner decision queue

- `AUDIT/COMMERCIAL_BLOCKERS_RESOLUTION_2026-12-05/OWNER_DECISIONS.md` and `AUDIT/PROJECT_TRUTH_AND_READINESS_2026-12-05/OWNER_DECISIONS.md` are **two different files** (different SHA-256 and size: 15,817 vs 16,534 bytes). They are related but not duplicates.
- The existing vault digest `DECISIONS/OWNER_DECISIONS.md` (2026-12-05) summarises D1-D9: XTTS fate, voice resources, commercial scope, Silero VAD, Auraloom code licence, MOSS, hardware testing, Unicode NOTICE for SentencePiece, Joe & Kuo notice for scipy sobol.

## Related notes

[[AKB - Roadmap]] | [[AKB - Known Issues]] | [[AKB - Streaming Engine]] | [[AKB - Architecture]]

## Primary sources

- `01-РџР РћР•РљРў/Documentation/DECISIONS.md`
- `01-РџР РћР•РљРў/Documentation/REPORTS/WAVE1_INTERFACE_DECISIONS.md`
- `01-РџР РћР•РљРў/Documentation/LEGAL/LICENSE_DECISIONS.md`
- `01-РџР РћР•РљРў/Documentation/AUDIT/COMMERCIAL_BLOCKERS_RESOLUTION_2026-12-05/OWNER_DECISIONS.md`
- `01-РџР РћР•РљРў/Documentation/AUDIT/PROJECT_TRUTH_AND_READINESS_2026-12-05/OWNER_DECISIONS.md`
