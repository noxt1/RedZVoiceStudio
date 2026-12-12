# OPEN ISSUES

- **Date:** 2026-12-12. State: `OPEN`, `UNVERIFIED`, `BLOCKED`, `PENDING OWNER`, `PENDING REVIEW`.
- Owner-reported UI items are numbered O1-O9 in `UI_OWNER_FEEDBACK_2026-12-12.md` and repeated here with the same ids.

## Technical / product

| ID | Issue | State | Evidence / next step |
|---|---|---|---|
| O1 | UI not yet the full Liquid Glass concept | PENDING OWNER | material implemented `4b25851` (layered glass, backdrop pass, material hierarchy); owner visual acceptance needed; tests cannot close it |
| O2 | Panels not transparent/layered enough | PENDING OWNER | `4b25851`: semi-transparent surface ladder + GlassEdge + inner reflection; 126-frame matrix PASS; owner decides |
| O3 | Competing light rays above readiness status | PENDING OWNER | `4b25851`: HeroBanner NeonWave removed, one AmbientLight, gated by Motion; MotionCompositionCase 4 OK |
| O4 | Sliders react to mouse move without press | PENDING OWNER | fixed `b092cc9`: value only on held left press, keyboard kept; 8 QML input tests OK; independent review O9 pending |
| O5 | Repeated clicks on sections/profile inconsistent | PENDING OWNER | fixed `b092cc9`: combos keep consumer bindings, profile selection idempotent, active nav click stable; QML tests OK; independent review O9 pending |
| O6 | Model Manager check unfinished | PENDING OWNER | `ce17769`: store/revision shown, action bindings fixed; checklist delivered; QML tests with injected catalog/stubbed commands OK; owner check needed |
| O7 | Full audio route not accepted | NOT ACCEPTED | owner; needs a real hardware run (mic, VB-CABLE, game, PTT) |
| O8 | T7 Zonos human listening gate | UNVERIFIED | research notes; owner listening required |
| O9 | Independent re-review of fixed P1/P2 | PENDING REVIEW | after the next UI stage |
| I1 | Full unittest suite has no clean PASS in the engine venv | UNVERIFIED | 13 failures + 82 errors on 2026-12-12: missing PySide6 in the engine venv and pre-existing Windows process-barrier tests (same failure at tag `2e292a8`). Needs the full dev environment; targeted suites pass. |
| I2 | Commercial release blocked | BLOCKED | see `COMMERCIAL_COMPLIANCE.md` |
| I3 | Stage 5.2 crash dumps (VD-05, 3.01 GiB) | PENDING OWNER | evidence for the fixed R-03; kept until the owner accepts the report as sufficient |
| I4 | Stage 6/6.1 test `userdata` profiles (0.4 GiB each) | PENDING OWNER | may contain test audio; kept until the owner confirms they are disposable |
| I5 | Stage 5.1 `packaged_build` vs `packaged_build_final` | PENDING DECISION | not byte-identical (same file count, 2,667 bytes differ); both kept |
| I6 | Obsidian GUI opening of the Documentation vault | UNVERIFIED | Obsidian installed/running; automated open did not register the vault (needs one owner click) |
| I7 | Research HF central blobs (VD-03) | CLOSED (kept) | audit said unreferenced; chain-resolving check found real references - deleting would break research models. Kept. |
| I8 | `speechbrain` ECAPA snapshot is not a transformers layout | CLOSED (by design) | `hyperparams.yaml` + `.ckpt` weights; policy check accepts weights for non-transformers layouts |
| I9 | `dropbox-dash/faster-whisper` mirror revision shares the Whisper payload | CLOSED | removed as unused metadata-only mirror; the active ASR model was re-downloaded and verified afterwards |

## Rules

- An issue is closed only with evidence (test, run, measurement, owner acceptance), never by saying it is fixed.
- Do not delete evidence or test user data to "close" I3/I4 - the owner decides.
