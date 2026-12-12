---
tags:
  - auraloom
  - kb/testing
status: imported
imported: 2026-12-12
---

# Auraloom - Testing

## Registries and plans

- `01-РџР РћР•РљРў/Documentation/TEST_RESULTS.md` - the single registry of significant tests and benchmarks, each with source and confidence label. It does not replace primary reports and logs.
- `TEST_PLAN.md`, `MANUAL_TEST.md`, `MANUAL_RESULTS.md` - manual testing.
- `TESTING/` - external tester material: quick start, checklist, report template.
- `REPORTS/WAVE1_TEST_COVERAGE_MATRIX.md`, `REPORTS/WAVE2_TEST_RESULTS.md`, `REPORTS/WAVE2_INTEGRATION_READINESS.md` - wave coverage.
- `B:\Auraloom-Project-Audit-2026-12-08\B_TESTS_AND_RESULTS.md` - 107-line audit registry: 60 MEASURED, 12 DERIVED, 4 ESTIMATED, 29 NOT VERIFIED, 2 NOT REPRODUCED.

## Latest recorded suites

| Date | Tree | Result |
|---|---|---|
| 2026-12-11 | Streaming Engine prototype | **1513 OK, 1 skip** (73.4 s) + compileall exit 0 |
| 2026-12-11 | streaming suite only | 181 OK |
| 2026-12-10 | product suite on `6ed3ec0` | 1186 OK, 1 skip on run 2; runs 1 and 3 crashed with Windows `0xC0000005` - pre-existing intermittent base crash, not fixed |
| 2026-12-09 | Stage 3 steps 1-5 | 1006 -> 1042 -> 1078 OK, 1 skip |
| 2026-12-08 | docs baseline | 933 OK, 1 skip |

The count belongs to a commit: old counts (616 in `AI_HANDOFF`, 733 in an old README) are snapshots, not current state.

## Release gates

Recorded gate set: `apache-default`, `xtts-gate`, `commercial-profile`, `commercial-bundle`. The vault snapshot of 2026-12-05 records 3/4 PASS with commercial-bundle FAIL. `PROJECT_STATUS.md` (2026-12-10) records the full Commercial Gate on the current **test-ONEDIR** as FAIL (4/5, 418 findings: 348 voice resources, 70 binary artifacts) - because a test ONEDIR is not a commercial payload. Always re-run the gate; do not quote an old ratio as current.

## What is not verified

- Real hardware E2E: microphone, VB-CABLE, game, PTT.
- Manual GUI Setup and cross-version update.
- Human listening quality (one `INCONCLUSIVE` session).
- Real human speech WER.
- Cross-version updater through a kit.

## Related notes

[[AKB - Performance]] | [[AKB - Releases]] | [[AKB - Known Issues]] | [[AKB - Streaming Engine]]

## Primary sources

- `01-РџР РћР•РљРў/Documentation/TEST_RESULTS.md`, `TEST_PLAN.md`, `MANUAL_TEST.md`, `MANUAL_RESULTS.md`
- `01-РџР РћР•РљРў/Documentation/TESTING/`
- `01-РџР РћР•РљРў/Documentation/REPORTS/WAVE1_TEST_COVERAGE_MATRIX.md`, `WAVE2_TEST_RESULTS.md`
- `01-РџР РћР•РљРў/Documentation/AUDIT/ENGINEERING_READINESS_2026-12/`
- `B:\Auraloom-Project-Audit-2026-12-08\B_TESTS_AND_RESULTS.md`
