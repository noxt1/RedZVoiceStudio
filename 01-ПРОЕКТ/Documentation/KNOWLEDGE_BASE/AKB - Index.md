---
tags:
  - auraloom
  - kb/index
status: imported
imported: 2026-12-12
---

# Auraloom Knowledge Base - Index

Navigation layer of the Auraloom knowledge base. The vault is the repository's own `01-ПРОЕКТ/Documentation/` folder (Obsidian, OpenCode and Git read the same physical Markdown files - there is no second copy). Canonical documents win over these summaries.

## Source authority (project rule)

1. **Code, tests, Git** - canonical.
2. `01-РџР РћР•РљРў/Documentation/` - canonical documentation, checked against code.
3. `B:\Auraloom-*` research stores - **provisional knowledge**, never project state.
4. **Obsidian** - mirror for quick access; verify against Git HEAD before acting.

## Snapshot

- Repository: `C:\Users\cyril\Downloads\123\Auraloom` (`noxt1/RedZVoiceStudio`).
- Facts read on 2026-12-12 from the integration line; the working branch is `integration/ui-final-2026-12-12` (HEAD `65ca8f6` at import time, pre-release tag `prerel-stage6.1-2e292a8`).
- Documentation: 185 Markdown files (3.11 MB) under `01-РџР РћР•РљРў/Documentation/`.
- Existing vault space: 6 notes, last updated 2026-12-05 (see [[OBSIDIAN_MIGRATION_PLAN]]).

## Sections

| # | Note | What it holds |
|---|---|---|
| 1 | [[AKB - Project Overview]] | What Auraloom is, who it is for, headline status |
| 2 | [[AKB - Architecture]] | Two-process design, layers, IPC, implementation matrix |
| 3 | [[AKB - Decisions]] | Decision journal D-01...D-38, owner and legal decisions |
| 4 | [[AKB - Roadmap]] | Stages 0-7, the single strategic plan |
| 5 | [[AKB - Research]] | Research registry and B: research stores |
| 6 | [[AKB - Streaming Engine]] | `auraloom_stream` contracts, prototype, real models, memory |
| 7 | [[AKB - TTS]] | TTS backends, Zonos/CosyVoice/XTTS research, listening gates |
| 8 | [[AKB - ASR]] | faster-whisper usage, ASR memory attribution, model state |
| 9 | [[AKB - MT]] | opus-mt, CPU fp16 decision, MT latency |
| 10 | [[AKB - Performance]] | Latency chain, soak numbers, confidence labels |
| 11 | [[AKB - Testing]] | Test registry, plans, waves, release gates |
| 12 | [[AKB - Operations]] | Builds, storage retention, installers, diagnostics |
| 13 | [[AKB - Releases]] | CHANGELOG, RC lineage, delivered kits |
| 14 | [[AKB - Known Issues]] | Legal/technical blockers and open owner decisions |
| 15 | [[AKB - Historical Notes]] | Archive, superseded numbers, old audit trails |

## Reading rules

- Numbers carry a confidence label: `MEASURED`, `DERIVED`, `ESTIMATED`, `NOT VERIFIED`, `NOT REPRODUCED`, `OWNER-OBSERVED`. Keep the label when quoting.
- A document date is not a status: `PROJECT_STATUS.md` and `ROADMAP.md` are current state and plan; old audits are historical evidence.
- `B:` material is preliminary. If it disagrees with the repo, the repo wins.
- Old numbers are not overwritten without evidence; contradictions are recorded in `TEST_RESULTS.md`, `DECISIONS.md` and `CHANGELOG.md`.

## Naming

All notes use the `AKB - ` prefix so their filenames do not collide with existing vault notes (`ARCHITECTURE.md`, `CURRENT_STATE.md`, `DECISIONS.md`, `00_INDEX.md` already exist in HermesVault).
