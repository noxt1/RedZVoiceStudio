# OPEN ISSUES

- **Date:** 2026-12-12. State: `OPEN`, `UNVERIFIED`, `BLOCKED`, `PENDING OWNER`, `PENDING REVIEW`.
- Owner-reported UI items are numbered O1-O9 in `UI_OWNER_FEEDBACK_2026-12-12.md` and repeated here with the same ids.

## Technical / product

| ID | Issue | State | Evidence / next step |
|---|---|---|---|
| O1 | UI not yet the full Liquid Glass concept | PENDING OWNER | material implemented `4b25851` (layered glass, backdrop pass, material hierarchy); owner visual acceptance needed; tests cannot close it |
| O2 | Panels not transparent/layered enough | PENDING OWNER | `4b25851`: semi-transparent surface ladder + GlassEdge + inner reflection; 126-frame matrix PASS; owner decides |
| O3 | Competing light rays above readiness status | PENDING OWNER | `4b25851`: HeroBanner NeonWave removed, one AmbientLight, gated by Motion; MotionCompositionCase 4 OK |
| O4 | Sliders react to mouse move without press | **FIXED IN CODE / OWNER VERIFICATION PENDING** | fixed `b092cc9`; independent review O9 2026-12-12: **16/16 slider probes PASS** (hover/move without press, right button, press/drag/release, binding survives, disabled, keyboard, second slider), author QML suite **24 OK**; owner manual check pending |
| O5 | Repeated clicks on sections/profile inconsistent | **FIXED IN CODE / OWNER VERIFICATION PENDING** | fixed `b092cc9`; independent review O9 2026-12-12: nav/profile probe **0 failures** (12 rapid switches, active re-click, profile re-select, state preserved), author QML suite **24 OK**; owner manual check pending |
| O6 | Model Manager check unfinished | PENDING OWNER | `ce17769`: store/revision shown, action bindings fixed; checklist delivered; QML tests with injected catalog/stubbed commands OK; owner check needed |
| O7 | Full audio route not accepted | NOT ACCEPTED | owner; needs a real hardware run (mic, VB-CABLE, game, PTT) |
| O8 | T7 Zonos human listening gate | UNVERIFIED | research notes; owner listening required |
| O9 | Independent re-review of fixed P1/P2 | **DONE (report delivered) - OWNER MAY CLOSE** | `REPORTS/WAVE_UI_REMEDIATION_INDEPENDENT_REVIEW.md` (`f8a64e0`): PASS WITH CONDITIONS, no P0/P1, O4/O5 verified; 17 P2 remarks now recorded below as UI-P2-01…17 |
| I1 | Full unittest suite has no clean PASS in the engine venv | UNVERIFIED | 13 failures + 82 errors on 2026-12-12: missing PySide6 in the engine venv and pre-existing Windows process-barrier tests (same failure at tag `2e292a8`). Needs the full dev environment; targeted suites pass. |
| I2 | Commercial release blocked | BLOCKED | see `COMMERCIAL_COMPLIANCE.md` |
| I3 | Stage 5.2 crash dumps (VD-05, 3.01 GiB) | PENDING OWNER | evidence for the fixed R-03; kept until the owner accepts the report as sufficient |
| I4 | Stage 6/6.1 test `userdata` profiles (0.4 GiB each) | PENDING OWNER | may contain test audio; kept until the owner confirms they are disposable |
| I5 | Stage 5.1 `packaged_build` vs `packaged_build_final` | PENDING DECISION | not byte-identical (same file count, 2,667 bytes differ); both kept |
| I6 | Obsidian GUI opening of the Documentation vault | UNVERIFIED | Obsidian installed/running; automated open did not register the vault (needs one owner click) |
| I7 | Research HF central blobs (VD-03) | CLOSED (kept) | audit said unreferenced; chain-resolving check found real references - deleting would break research models. Kept. |
| I8 | `speechbrain` ECAPA snapshot is not a transformers layout | CLOSED (by design) | `hyperparams.yaml` + `.ckpt` weights; policy check accepts weights for non-transformers layouts |
| I9 | `dropbox-dash/faster-whisper` mirror revision shares the Whisper payload | CLOSED | removed as unused metadata-only mirror; the active ASR model was re-downloaded and verified afterwards |
| I10 | Qt Quick render loop in this desktop session produces no autonomous frames (D3D11): QML animations do not advance | **FIXED IN CODE** `6f51139` / OWNER VERIFICATION PENDING | `startup.log` 2026-12-13: `frameSwapped` = 0 for Auraloom and for a minimal QtQuick window; software backend 186 frames/3 s. Auraloom now force-finishes the veil and requests a repaint explicitly; the owner's interactive desktop is not checked from the agent session; 2026-12-13 (session 1, frozen EXE): D3D11/D3D12 0 frames, OpenGL white window, Vulkan/software OK, `QT_D3D_NO_VBLANK_THREAD=1` gives continuous D3D11 frames and the screen matches the window; r4 `CB0243EE...` presents the UI (frames 167..1239) |

## UI P2 backlog - independent QML review 2026-12-12

All 17 remarks of `REPORTS/WAVE_UI_REMEDIATION_INDEPENDENT_REVIEW.md` (O9-01…O9-17),
none dropped or merged. Priority is the reviewer's P2 (non-blocking polish).
`FIXED IN CODE` is not `CLOSED`: the owner or a reviewer must confirm.

| ID | Issue (source) | Priority | State | Closure criterion |
|---|---|---|---|---|
| UI-P2-01 | Slider press at the current value still emits `moved()` once → redundant engine command (O9-01) | P2 | OPEN | Press at the current position produces 0 redundant emits, or the consumer command is proven idempotent; probe shows it |
| UI-P2-02 | Settings written with fsync on every slider step, 1.13 ms/write, ~150 writes per 0→150 drag (O9-02) | P2 | **FIXED IN CODE** (`app_state._schedule_settings_save`, `AppSlider.committed`) | Measured: 151 writes for a full drag before, 0 during + 1 on release after (`tests/test_ui_settings_persistence.py`); owner confirms the drag feels the same and a crash loses at most 350 ms |
| UI-P2-03 | `AppSlider` has `Accessible.role` but no `Accessible.value` (O9-03, R-04) | P2 | OPEN | `Accessible.value` reflects the current value and a screen reader / accessibility inspector reads it |
| UI-P2-04 | Inverted range (`from > to`) breaks `stepSize()` and `nudge()` clamp (O9-04, R-03) | P2 | OPEN | A slider with `from > to` steps and clamps correctly; unit test covers it |
| UI-P2-05 | `textMuted` below AA on control/input fills: 4.29 / 4.32 (O9-05) | P2 | **FIXED IN CODE** (`textMuted #737D9C → #7E89AB`) | Re-measured with `tests/ui_contrast_audit.py`: min 5.05:1 (control), 5.10 (input), 5.29 (page glow); owner visual check that the palette still matches the design language |
| UI-P2-06 | `textFaint` 1.76-2.72 everywhere; Model Store line 9 px (O9-06) | P2 | **FIXED IN CODE** (`textFaint #7781A1`, store line `textMuted` at 11 px) | `textFaint` min 4.54:1 in the audit; store line legible in the 1600x900 Models frame; owner check |
| UI-P2-07 | Many material tokens declared but unused; hierarchy partly documentation (O9-07) | P2 | OPEN | Every glass token is either used or removed, and the "closer = denser" comment matches the actual opacities |
| UI-P2-08 | `AppTabs` has no consumer (O9-08) | P2 | OPEN | The component is used by a page or deleted; no dead QML component remains |
| UI-P2-09 | Motion test inspected only `HeroBanner` (O9-09) | P2 | **FIXED IN CODE** (`MotionCoverageCase`: 7 tabs × 4 modes, pixel movement, live indicator) | Extended test passes (`tests.test_qml_interactions.MotionCoverageCase`, 5 tests) and covers cards/panels/controls/live indicators; kept in the suite |
| UI-P2-10 | Tests retain one window + engine until exit; 90 uncollectable objects; module order-dependent (O9-10) | P2 | OPEN (documented) | Either a safe teardown exists on this Qt build, or the limitation is documented and the suite is order-independent |
| UI-P2-11 | Settings UI-language combo is fully controlled but has no owner binding / `onActivated` → click has no effect (O9-11) | P2 | OPEN | The combo is disabled or wired to a real language change, with a test |
| UI-P2-12 | `GlassEdge` lines are not clipped to small controls' rounded corners (O9-12) | P2 | OPEN | Edge is clipped/rounded (10 px controls, 16 px hero); 100 % and 200 % frames show no protruding corners |
| UI-P2-13 | `HeroBanner` writes `intensity` imperatively from a `SequentialAnimation`, breaking the declarative binding (O9-13) | P2 | OPEN | The breathing animation is declarative (or restores the binding), no imperative property write |
| UI-P2-14 | `qmllint` warning count differs between reports: 815 / 789 / 819 now (O9-14) | P2 | OPEN | One documented command and one authoritative count; the differences are explained |
| UI-P2-15 | `Loader` recreates pages on switch: page-local state (scroll/selection/popup) is lost; only `appState` state survives (O9-15) | P2 | OPEN (documented) | Either page-local state is preserved, or the docs scope "state preserved" to `appState` everywhere |
| UI-P2-16 | Re-selecting the active profile rewrites `active_profile.txt` before the idempotence check (O9-16) | P2 | OPEN | Selecting the active profile performs no file write (mtime unchanged), with a test |
| UI-P2-17 | Page background painted twice; `GlassBackdrop` draws over the original with `hideSource: false` (O9-17) | P2 | OPEN | Overdraw removed (or the capture cost documented and accepted); frame cost measured before/after |

## Rules

- An issue is closed only with evidence (test, run, measurement, owner acceptance), never by saying it is fixed.
- Do not delete evidence or test user data to "close" I3/I4 - the owner decides.

| UI-P2-18 | В неинтерактивной сессии Windows live-обновление ShaderEffectSource останавливается после любого изменения структуры сцены (воспроизведено и на обычном Rectangle, не только на стекле); переармирование - сменой режима движения. В интерактивной сессии не проверено | P2 | OPEN (documented) | Владелец проверяет на интерактивном рабочем столе; если подтверждается - пересмотр архитектуры захвата или фиксация как ограничения окружения |
