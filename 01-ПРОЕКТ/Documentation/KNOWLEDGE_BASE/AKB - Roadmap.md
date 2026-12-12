---
tags:
  - auraloom
  - kb/roadmap
status: imported
imported: 2026-12-12
---

# Auraloom - Roadmap

`01-РџР РћР•РљРў/Documentation/ROADMAP.md` is declared the **only strategic plan**. Any other document that describes a different work order is subordinate; contradictions are recorded in `ROADMAP.md` or `CHANGELOG.md`. Current state lives in `PROJECT_STATUS.md`.

## Strategic goal

Own commercially viable voice technology: own engine, streaming inference, own or licensed data, own weights, Russian and Spanish, voice cloning, fully offline operation, controlled RAM/VRAM. Zonos is an interim base; XTTS-v2 is a research object, not a deliverable; the Auraloom Streaming Engine is the own infrastructure.

## Status vocabulary

`DONE` (proved by code and a check) | `IN PROGRESS` | `REVIEW` | `BLOCKED` | `NOT STARTED`. Priorities P0-P3. "Code written" is not `DONE`; "plan written" is not `IN PROGRESS` in the implementation sense.

## Stage map (as of 2026-12-10)

| Stage | Name | Status | Priority |
|---|---|---|---|
| 0 | Stabilization and cleanup | `DONE` | finished |
| 1 | Zonos streaming decoder: integration check | `IN PROGRESS` (prototype only; human gate `INCONCLUSIVE`) | P0 |
| 2 | XTTS-v2 reverse engineering -> technical spec | `REVIEW` (spec and review, no implementation) | P1 |
| 3 | Own Auraloom Streaming Engine | `IN PROGRESS` (design/contracts/prototype) | P1 |
| 4 | Own voice model | `NOT STARTED` | P3 long-term |
| 5 | Quality and performance goals | `IN PROGRESS` (T7 measured, targets not met) | P0 |
| 6 | Integration into Auraloom | `IN PROGRESS` (live path exists, hardware unverified) | P0/P1 |
| 7 | Commercial readiness | `BLOCKED` | P0 |

## Stage 0 result (recorded)

HEAD `8b393fb`; working project 21.90 GiB (target 20-25 GiB); 18 category-C objects deleted, 51.42 GiB; research store kept with a SHA-256 manifest of 289,849 files and 0 read errors; 933 tests OK / 1 skip on 2026-12-08; no commits to `main`.

## Next task list (PROJECT_STATUS 2026-12-10)

1. Owner decides which of the four parallel streams to start; interfaces `I-01...I-06` frozen by a coordinator first.
2. Repeat the human listening gate with more listeners and per-criterion scores (currently 1 listener, 2 resolved pairs, 1/120 scales).
3. Stage 2: owner checks the spec and review; then a Stage 4 resource decision.
4. In parallel: run the Stage 6 manual checklist on the current build and decide storage category D.

## Related roadmap documents (subordinate, historical)

- `01-РџР РћР•РљРў/Documentation/AUDIT/COMMERCIAL_BLOCKERS_RESOLUTION_2026-12-05/EXECUTION_ROADMAP.md` (E1-E11, D1-D9, T1-T4, F1-F4)
- `01-РџР РћР•РљРў/Documentation/AUDIT/PROJECT_TRUTH_AND_READINESS_2026-12-05/FINAL_EXECUTION_ROADMAP.md`
- `01-РџР РћР•РљРў/Documentation/AUDIT/ENGINEERING_READINESS_2026-12/NEXT_SPRINT_PLAN.md`, `NEXT_STEPS.md`
- `01-РџР РћР•РљРў/Documentation/REPORTS/AGENT_PARALLEL_WORK_PLAN.md` (four streams; prepared, not started)

## Related notes

[[AKB - Project Overview]] | [[AKB - Decisions]] | [[AKB - Known Issues]] | [[AKB - Historical Notes]]

## Primary sources

- `01-РџР РћР•РљРў/Documentation/ROADMAP.md`
- `01-РџР РћР•РљРў/Documentation/PROJECT_STATUS.md`
- `01-РџР РћР•РљРў/Documentation/CHANGELOG.md`
