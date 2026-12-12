---
tags:
  - auraloom
  - kb/performance
status: imported
imported: 2026-12-12
---

# Auraloom - Performance

All numbers are from one machine (RTX 5080 16 GB, 16 cores, GPU shared with Wallpaper Engine/the game) and one reference voice unless stated otherwise. They are **not guarantees** and not percentiles of the full live path.

## Confidence labels (TEST_RESULTS.md)

`MEASURED` (a run or directly observed artifact) | `DERIVED` (computed from measured data or code + measurements) | `ESTIMATED` (arithmetic projection, not measured) | `NOT VERIFIED` | `NOT REPRODUCED` (a previous number failed to reproduce or the ranking changed) | `OWNER-OBSERVED` (owner's real-use observation, a signal not a percentile).

Static code checks never count as `MEASURED` for runtime behaviour.

## Latency chain

| Quantity | Value | Status |
|---|---|---|
| Prefix TTFA, Stage 4 real Zonos | 193 ms short / 285 ms medium / 524 ms long (N=45 each) | `MEASURED` |
| Prefix TTFA, Stage 1/3 small-N | ~300 ms flat | `MEASURED` but small-N; phrase length matters |
| First audible sound T7, acoustic route | 1448-1479 ms P50 | `MEASURED` (Stage 3.1, 166 detected runs) |
| VAD endpoint | 670 ms | Stage 5 artifact |
| ASR | 216 ms | Stage 5 artifact |
| MT | 139 ms | Stage 5 artifact |
| End of speech -> audible sound | ~2.4 s | `DERIVED` sum on the only audible route |
| Playback start | buffer-ready + 267 ms VB-CABLE route | `ESTIMATED`; T6 measured, T7 only on the acoustic route |

`TTFA` is not end-to-end latency; `T6` is not `T7`; `queued` is not `played` (contract rule).

## Memory

- 30-min real-model soak: VRAM 3244->3248 MB flat; working set +85 MB almost linear -> FAIL on plateau criterion.
- 60-min attribution: private 9630->9854 MB under load (+1.88 MB/min, no decay), flat in idle; sawtooth +157/-157 MB, ~20 s period.
- 50-min ASR-only: retained pool 1.3-1.45 GB, +20 MB over 40 min then plateau; attributed to CUDA runtime host staging under CTranslate2.
- Old engine drifts at least as much; no confirmed leak in the new engine. Pinned host `UNVERIFIED`.

## Test-count trajectory

524 -> 582 -> 597 -> 616 -> 629 -> 750 -> 772 -> 853 -> 913 -> 933 -> 960 -> 973 -> 1006 -> 1042 -> 1078 -> 1135 -> 1186 -> **1513 OK / 1 skip** (2026-12-11, Streaming Engine prototype). Counts belong to specific commits, not to HEAD.

## Related notes

[[AKB - Testing]] | [[AKB - TTS]] | [[AKB - ASR]] | [[AKB - MT]] | [[AKB - Streaming Engine]]

## Primary sources

- `01-РџР РћР•РљРў/Documentation/TEST_RESULTS.md`
- `B:\Auraloom-Stage5-NightShift-2026-12-11\NIGHT_STREAMING_LATENCY_RESEARCH.md`
- `01-РџР РћР•РљРў/Documentation/REPORTS/STAGE3_1_T7_MEASUREMENT_REPORT.md`
- `01-РџР РћР•РљРў/Documentation/REPORTS/OVERNIGHT_STREAMING_TTS_RESEARCH.md`
- `B:\Auraloom-TTS-Research-2026-12-08\TTS_END_TO_END_LATENCY.md`, `TTS_REAL_PLAYBACK_MEASUREMENTS.md`
