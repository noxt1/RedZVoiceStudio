---
tags:
  - auraloom
  - kb/overview
status: imported
imported: 2026-12-12
---

# Auraloom - Project Overview

## What it is

Auraloom is a local Windows desktop application for a player on the RedZ RP server (RedM/FiveM). It solves three tasks (`01-РџР РћР•РљРў/Documentation/README.md`):

1. **Soundboard** - Spanish RedZ lines voiced with the user's voice, delivered into the game voice channel (server resource, VB-CABLE or local player).
2. **Live translation** - Russian speech in, the user's voice in Spanish out: faster-whisper (ASR) -> opus-mt (MT) -> one TTS backend.
3. **Voice Studio** - reference recording, voice profiles, cloning, quality checks, text dubbing.

## Stack

- GUI: PySide6 6.12 + QML (`app/qtapp/`).
- Engine: separate `engine/python.exe tools/live_translate.py` process over JSON-lines IPC; the GUI never imports `torch`.
- Audio: VB-CABLE, WASAPI loopback.
- Packaging: PyInstaller ONEDIR (LGPLv3 Qt requires replaceable DLLs).

## Repository

| Field | Value |
|---|---|
| Origin | `github.com/noxt1/RedZVoiceStudio` |
| Local path | `C:\Users\cyril\Downloads\123\Auraloom` (canonical working directory) |
| `main` | `9fc19e4` (2026-11-14); untouched by the consolidation |
| Working branch | `integration/ui-final-2026-12-12` @ `65ca8f6` at import time |
| Pre-release tag | `prerel-stage6.1-2e292a8` (rollback checkpoint, Git tag - not a folder) |
| Version (docs 2026-12-08) | `2026.12.10-rc5.13` |

## Where the project stands (2026-12-10 snapshot)

| Stage | Status |
|---|---|
| 0 Stabilization/cleanup | `DONE` |
| 1 Zonos streaming decoder | `IN PROGRESS` - prototype measured, not integrated; human gate `INCONCLUSIVE` |
| 2 XTTS-v2 reverse engineering -> spec | `REVIEW` - spec and review exist, no implementation |
| 3 Own Streaming Engine | `IN PROGRESS` - contracts and prototype, scheduler/owner gaps |
| 4 Own voice model | `NOT STARTED` |
| 5 Quality/performance goals | `IN PROGRESS` - T7 measured, targets not met |
| 6 Auraloom integration | `IN PROGRESS` - live path implemented, hardware unverified |
| 7 Commercial readiness | `BLOCKED` - licences, voice rights, XTTS policy |

Stage 6 integration is the work in progress on the audited branch (2026-12-12); this audit did not run or modify it.

## Related notes

[[AKB - Architecture]] | [[AKB - Roadmap]] | [[AKB - Known Issues]] | [[AKB - Releases]]

## Primary sources

- `01-РџР РћР•РљРў/Documentation/README.md` - entry point (2026-12-08)
- `01-РџР РћР•РљРў/Documentation/PROJECT_STATUS.md` - short current status (2026-12-10)
- `01-РџР РћР•РљРў/Documentation/PRODUCT_SPECIFICATION.md`
- `01-РџР РћР•РљРў/Documentation/ROADMAP.md`
- `AGENTS.md` - repository rules (root)
