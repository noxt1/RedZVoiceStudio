---
tags:
  - auraloom
  - kb/tts
status: imported
imported: 2026-12-12
---

# Auraloom - TTS

## Backends in the product

One TTS backend is in memory at a time behind `_TtsGate` (`01-РџР РћР•РљРў/Documentation/ARCHITECTURE.md`):

| Backend id | Engine | Licence posture |
|---|---|---|
| `zonos3-mini` | ZONOS3-Mini-hf, pinned `e39d30df` | code MIT, weights Apache-2.0 - interim base (D-05) |
| `qwen3-tts-0.6b`, `qwen3-tts-1.7b` | Qwen3-TTS | Apache-2.0; RTF too high for live |
| `moss-tts-realtime` | MOSS-TTS-Realtime | experimental, ~11 GB VRAM; excluded from commercial (D-03) |
| `xtts` | XTTS-v2 | weights CPML, non-commercial; excluded (D-01/D-12), code still present |

Voice cloning from a reference and voice profiles are `IMPLEMENTED`, quality `PARTIAL`. CosyVoice 3 is `RESEARCH ONLY` - no product code.

## Streaming facts

- Installed HF port: `generate()` synthesizes a whole clause, then slices it into 0.5 s chunks; TTFA 1.2-1.8 s. It does not truly stream.
- Upstream `Zyphra/ZONOS3-Mini` @ `77a3baf` has real prefix streaming (chunk ramp 1-2-4-8-15, stateful codec, no re-decode): warm first chunk P50 219-587 ms (plain PyTorch reference, this machine).
- Stage 1 prototype on the HF port (`experiments/zonos_prefix_streaming`): prefix TTFA P50 ~300 ms, first fragment 66.7 ms, SNR against whole decode 40-54 dB, adaptive buffer 167 ms pre-roll, 0 underrun; T6 536-672 ms vs 1048-1157 ms baseline.
- Stage 3.1 acoustic T7 on the only audible route (Station Max -> fifine): Prefix P50 1448.6/1397.9/1479.2 ms vs baseline 2321.1/3032.7/4848.6 ms. Targets 500/700/~1000 ms not met; acoustic route ~1.0 s, pipeline ~0.42 s. T7 on the owner's headphones `UNVERIFIED`.
- Human Listening Gate (2026-12-10): 12 blind pairs, Prefix 2 / Baseline 0 / ties 10, two-sided p = 0.5, 1 of 120 scales filled, one listener, listening conditions not recorded -> **INCONCLUSIVE** (D-36). Not a proven loss, not a proven advantage. No production integration on this basis.

## TTS research (B: layer)

Top-level reports in `B:\Auraloom-TTS-Research-2026-12-08\`:
`TTS_PREVIOUS_RESEARCH_AUDIT[_SUBQ]`, `TTS_BENCHMARK_REPORT`, `TTS_COMPARATIVE_BENCHMARK`, `TTS_END_TO_END_LATENCY`, `TTS_REAL_PLAYBACK_MEASUREMENTS`, `TTS_RU_ES_QUALITY_COMPARISON`, `ZONOS_STREAMING_AUDIT`, `ZONOS_UPSTREAM_BENCHMARK_RESULTS`, `COSYVOICE3_STREAMING_AUDIT`, `COSYVOICE3_BENCHMARK_RESULTS`, `COSYVOICE3_LANGUAGE_SMOKE_TEST`, `XTTS_ARCHITECTURE_AND_REIMPLEMENTATION`, `XTTS_BENCHMARK_VALIDATION`, `XTTS_HISTORICAL_PERFORMANCE_AUDIT`, `XTTS_LICENSE_AND_RIGHTS_AUDIT`, `XTTS_RIGHTSHOLDER_CONTACT_DRAFT`, `TTS_ALTERNATIVE_ARCHITECTURE_RESEARCH`, `TTS_RECOMMENDATION`, `AURALOOM_TTS_TECHNICAL_DECISION`, `TTS_LICENSE_AUDIT`, `TTS_FINAL_LICENSE_MATRIX`.

Historical repo overview: `01-РџР РћР•РљРў/Documentation/TTS_ENGINES.md` (2026-11-24) - numbers are outdated; fresh numbers live in `TEST_RESULTS.md` and `RESEARCH_INDEX.md`.

## Licence caution

`TTS_FINAL_LICENSE_MATRIX` says Silero weights `UNVERIFIED`; the decision journal says MIT accepted with residual paperwork (D-04/D-11). CosyVoice checkpoint coverage is not proven. XTTS weights are CPML. These contradictions are recorded, not resolved by this audit.

## Related notes

[[AKB - Streaming Engine]] | [[AKB - Decisions]] | [[AKB - Research]] | [[AKB - Performance]]

## Primary sources

- `01-РџР РћР•РљРў/Documentation/TTS_ENGINES.md` (historical)
- `01-РџР РћР•РљРў/Documentation/REPORTS/STAGE_1_ZONOS_PREFIX_STREAMING.md`
- `01-РџР РћР•РљРў/Documentation/REPORTS/STAGE_3_ZONOS_PREFIX_PROTOTYPE_RESEARCH.md`
- `01-РџР РћР•РљРў/Documentation/REPORTS/STAGE3_1_FINAL_REPORT.md`, `STAGE3_1_T7_MEASUREMENT_REPORT.md`, `STAGE3_1_HUMAN_LISTENING_*`
- `01-РџР РћР•РљРў/Documentation/REPORTS/VOICE_ENGINE_*`
- `01-РџР РћР•РљРў/Documentation/DECISIONS.md` (D-01...D-07, D-12, D-25, D-36)
- `B:\Auraloom-TTS-Research-2026-12-08\` (Markdown only)
