---
tags:
  - auraloom
  - kb/known-issues
status: imported
imported: 2026-12-12
---

# Auraloom - Known Issues

Taken from `PROJECT_STATUS.md` (2026-12-10), `AUDIT/COMMERCIAL_BLOCKERS_RESOLUTION_2026-12-05/BLOCKERS_STATUS.md` and `AUDIT/ENGINEERING_READINESS_2026-12/KNOWN_LIMITATIONS.md`.

## Legal blockers

| Issue | State |
|---|---|
| XTTS-v2 weights (CPML) | `BLOCKED` for commercial use; excluded by D-01/D-12 but `release_policy.py` still permits it after `cpml_acceptance.json` |
| Voice resources: 18 WAV prompts, 132 MP3, `tts_ref`, XTTS fixture | rights `UNVERIFIED` / `BLOCKED`; replacement decided (D-02), not done |
| Mandatory third-party notices | incomplete (SentencePiece Unicode, scipy sobol Joe & Kuo, others) |
| Auraloom's own code licence | not chosen (owner question Q-06) |
| Steam / commercial distribution | not agreed |
| Silero VAD weights | MIT accepted (D-04/D-11), matrix says `UNVERIFIED` - documents disagree |

## Technical blockers and limits

- Zonos streaming decoder is absent in the installed HF port; prefix work is prototype-only and not integrated.
- Playback start is `ESTIMATED` (buffer-ready + 267 ms route), not directly measured; T7 measured only on the acoustic route.
- Human listening: one owner session, 12 pairs, 1/120 scales -> `INCONCLUSIVE`; no proven quality advantage.
- Hardware E2E (mic, VB-CABLE, game, PTT), manual GUI Setup and cross-version update are `UNVERIFIED`.
- Commercial payload does not exist on disk; the Commercial Gate on the current test-ONEDIR is FAIL with 418 findings (expected for a non-commercial payload).
- Mid-clause TTS cancellation is not interruptible inside `model.generate()` - proposal only.
- Host-memory growth attributed to the ASR/CTranslate2 CUDA staging pool; plateau not reached within 60 min, pinned host `UNVERIFIED`.
- Intermittent Windows `0xC0000005` crash of the full suite (pre-existing, not fixed).

## Open owner decisions

1. Storage category D (delete or keep).
2. XTTS: permission, removal, or test-only.
3. Voice resources: replace or confirm rights.
4. Own code licence (Q-06).
5. Which of the four parallel work streams to start.

## Memory-system open items (from the vault, 2026-12-05)

- Obsidian Sync scope for `Projects/`: `UNVERIFIED`.
- Context recovery in a new chat: `NOT VERIFIED`.
- Project isolation test: `NOT VERIFIED`.

The existing vault `KNOWN_ISSUES/BLOCKERS.md` is a 2026-12-05 mirror and is stale relative to the repo - prefer this note and the repo documents.

## Related notes

[[AKB - Releases]] | [[AKB - Operations]] | [[AKB - Decisions]] | [[AKB - Roadmap]]

## Primary sources

- `01-РџР РћР•РљРў/Documentation/PROJECT_STATUS.md` - section "Active blockers"
- `01-РџР РћР•РљРў/Documentation/AUDIT/COMMERCIAL_BLOCKERS_RESOLUTION_2026-12-05/BLOCKERS_STATUS.md`
- `01-РџР РћР•РљРў/Documentation/AUDIT/ENGINEERING_READINESS_2026-12/KNOWN_LIMITATIONS.md`
- `01-РџР РћР•РљРў/Documentation/LEGAL/README.md`
- `C:\Users\cyril\Documents\Obsidian\HermesVault\HermesVault\Projects\Auraloom\KNOWN_ISSUES\BLOCKERS.md` (old mirror)
