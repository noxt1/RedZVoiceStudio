# UI OWNER FEEDBACK - 2026-12-12

The owner reviewed the UI Final build (`65ca8f6` line) and reported the following. It is project
state, not an opinion of an agent: preserve it, do not rewrite it. The next UI stage starts only
after consolidation and only on the owner's word.

## Positives (owner-observed)

| # | Feedback |
|---|---|
| P1 | Visually better than before. |
| P2 | Animations are nicer than before. |
| P3 | The interactive highlight is liked. |
| P4 | The app launches. |
| P5 | The model works. |
| P6 | Translation is fast. |
| P7 | Owner rates the translation quality positively. |

P4-P7 are owner observations (`OWNER-OBSERVED`), not repeated measurements. The machine-level
evidence is in `REPORTS/` and `PROJECT_STATE.md`.

## Open problems (owner-observed)

| # | Problem | State |
|---|---|---|
| O1 | The interface is not yet the full Liquid Glass concept. | OPEN |
| O2 | Panels are not transparent/layered enough. | OPEN |
| O3 | Competing light rays appear above the readiness status. | OPEN |
| O4 | Sliders react to mouse move without a press. | OPEN - suspected input-handling bug |
| O5 | Repeated clicks on sections/profile give inconsistent results. | OPEN |
| O6 | Model Manager check is unfinished. | OPEN |
| O7 | The full audio route is not accepted. | NOT ACCEPTED |
| O8 | T7 (Zonos human listening gate) is `UNVERIFIED`. | UNVERIFIED |
| O9 | Independent re-review of the fixed P1 and P2 analysis is pending. | PENDING |

O1-O5 are UI work for the next stage; O6-O9 need checks or owner acceptance, not a redesign.
"Better than before" does not close O1/O2: the owner wants the full concept, not an improvement.

## Rules

- Do not start the next UI stage before the consolidation is closed.
- Fix O4/O5 as defects first (behaviour), then continue the visual concept O1/O2/O3.
- Every claim of a fix needs a run or a test - screenshots alone are not acceptance.
