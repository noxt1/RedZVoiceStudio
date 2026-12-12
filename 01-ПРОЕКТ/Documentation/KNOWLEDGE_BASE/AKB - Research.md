---
tags:
  - auraloom
  - kb/research
status: imported
imported: 2026-12-12
---

# Auraloom - Research

`01-РџР РћР•РљРў/Documentation/RESEARCH_INDEX.md` (2026-12-10) is the registry of research already done: what was studied, where it lives and the one-line conclusion. Read it before repeating any study.

## Authority

- Repository documentation is canonical.
- `B:\Auraloom-*` stores are **preliminary research knowledge**. If a B: report disagrees with code or repo docs, code wins and the discrepancy is recorded in `TEST_RESULTS.md` / `CHANGELOG.md`.
- Raw data (`results/`, `audio/`, `models/`, `env/`, `logs/`) stays on B: and is **not** copied into the vault. Only Markdown summaries and indexes belong in Obsidian.

## Research stores (Markdown layer only)

| Store | Markdown worth indexing | Notes |
|---|---|---|
| `B:\Auraloom-TTS-Research-2026-12-08\` | ~28 top-level reports: `README`, `TTS_PREVIOUS_RESEARCH_AUDIT`, `TTS_PREVIOUS_RESEARCH_AUDIT_SUBQ`, `TTS_BENCHMARK_REPORT`, `TTS_COMPARATIVE_BENCHMARK`, `TTS_END_TO_END_LATENCY`, `TTS_REAL_PLAYBACK_MEASUREMENTS`, `TTS_RU_ES_QUALITY_COMPARISON`, `ZONOS_STREAMING_AUDIT`, `ZONOS_UPSTREAM_BENCHMARK_RESULTS`, `COSYVOICE3_*`, `XTTS_*`, `AURALOOM_STREAMING_ENGINE_ARCHITECTURE`, `AURALOOM_STREAMING_ENGINE_INTEGRATION_REVIEW`, `AURALOOM_TTS_TECHNICAL_DECISION`, `TTS_ALTERNATIVE_ARCHITECTURE_RESEARCH`, `TTS_RECOMMENDATION`, `TTS_LICENSE_AUDIT`, `TTS_FINAL_LICENSE_MATRIX`, `STORAGE_INVENTORY`, `STORAGE_CLEANUP_PLAN` | `env/`, `uv-cache/`, `models/`, `audio/` are binaries/venvs - excluded |
| `B:\Auraloom-Project-Audit-2026-12-08\` | `B_TESTS_AND_RESULTS`, `C_ARCHITECTURE_AND_STRATEGY`, `D_LEGAL_RECONCILIATION` | 107-line measurement registry; architecture strategy; legal reconciliation |
| `B:\Auraloom-Legal-Preflight-2026-12-07\` | `AURALOOM_LEGAL_AND_DISTRIBUTION_CONSOLIDATED_2026-12-07`, `01_ZONOS_QWEN_AUDIT`, `02_THIRD_PARTY_NOTICES_AUDIT`, `03_VOICE_ASSETS_REPLACEMENT_AUDIT`, `04_XTTS_MOSS_EXCLUSION_AUDIT` | Licence evidence, not legal advice |
| `B:\Auraloom-Stage5-NightShift-2026-12-11\` | `EXECUTIVE_SUMMARY`, `NIGHT_ARCHITECTURE_AUDIT`, `NIGHT_ASR_MT_AUDIT`, `NIGHT_PHYSICAL_AUDIO_AUDIT`, `NIGHT_R03_ROOT_CAUSE_RESEARCH`, `NIGHT_STREAMING_LATENCY_RESEARCH`, `STAGE6_HUMAN_LISTENING_PROTOCOL` | Night-shift read-only audits |
| `B:\Auraloom-Memory-Attribution-2026-12-11\` | `ARGUS_HISTORICAL_TELEMETRY.md` | Memory telemetry evidence |

Other B: folders (Stage 3-5 runtime, delivery, builds) contain reports inside packages and delivery docs; index them only after a per-folder review, and never copy their binaries.

## Research clusters in the repo

- Voice engine and streaming: `REPORTS/VOICE_ENGINE_*`, `REPORTS/STREAMING_ENGINE_*`, `REPORTS/WAVE1_*`, `REPORTS/WAVE2_*`.
- Zonos prefix and listening: `REPORTS/STAGE_1_ZONOS_PREFIX_STREAMING.md`, `REPORTS/STAGE_3_ZONOS_PREFIX_PROTOTYPE_RESEARCH.md`, `REPORTS/STAGE3_1_*`.
- Latency and MT: `AUDIT/LATENCY_DIAGNOSIS_RC513_2026-12-07.md`, `AUDIT/DEEP_AUDIT_LATENCY_MT_LICENSES_2026-12-08.md`.
- Audio quality: `INVESTIGATIONS/*` (TTS benchmark, outgoing baseline, noise suppression, microphone input).

## Duplicate caution

- `TTS_PREVIOUS_RESEARCH_AUDIT.md` and `TTS_PREVIOUS_RESEARCH_AUDIT_SUBQ.md` are **two independent audits**, not copies; SUBQ found documentation defects in earlier numbers.
- `RESEARCH_INDEX.md` repeats conclusions from the underlying reports by design. The underlying report is the evidence; the index is navigation.
- The vault's `Projects/Auraloom/RESEARCH/` folder is currently **empty**.

## Related notes

[[AKB - TTS]] | [[AKB - Streaming Engine]] | [[AKB - Performance]] | [[AKB - Historical Notes]]

## Primary sources

- `01-РџР РћР•РљРў/Documentation/RESEARCH_INDEX.md`
- `01-РџР РћР•РљРў/Documentation/TEST_RESULTS.md`
- B: stores listed above
