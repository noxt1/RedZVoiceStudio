# WORK LOG

Append-only journal of finished and unfinished work cycles. One entry per task.
Format: ID, date, goal, changes, files, verified, not verified, commit SHA,
published to GitHub, decisions added, next actions. Owner statements are kept as
the owner said them; agent interpretations are marked as such.

---

## WL-2026-12-12-01 - KB/GitHub integration and final publication

- **Date:** 2026-12-12
- **Goal:** verify the consolidated repository, publish the single working branch
  and the rollback tag to GitHub, make Obsidian mandatory in the cycle, verify
  the filesystem MCP round trip and the knowledge base content.
- **Changes:**
  - GitHub publication of `integration/ui-final-2026-12-12` (HEAD `41c56e3` at
    the start of the task) and of tag `prerel-stage6.1-2e292a8` (`2e292a8`).
  - Root `README.md` rewritten for Auraloom (current architecture, local app +
    separate Engine, documentation entry point); old app info marked historical.
  - `AGENTS.md` START/CLOSE extended: Obsidian search, local-vs-remote branch
    check, Work Log, push of the confirmed commit to the working branch.
  - Governance plugin: owner-approved push (`AURALOOM_PUSH_APPROVED=1`, working
    branch/rollback tag only), `/project-start` and `/project-close` commands,
    `tools/governance/project_cycle.py`.
- **Files:** `README.md`, `AGENTS.md`, `.opencode/plugins/auraloom-governance.ts`,
  `.opencode/scripts/governance_rules.ts`, `.opencode/scripts/test_governance.mjs`,
  `.opencode/commands/project-start.md`, `.opencode/commands/project-close.md`,
  `01-ПРОЕКТ/tools/governance/project_cycle.py`,
  `01-ПРОЕКТ/Documentation/{WORK_LOG,DECISION_LOG,PROJECT_STATE,ROADMAP,OPEN_ISSUES,README}.md`.
- **Verified:** branch and tag pushed (`git ls-remote`), `main` unchanged at
  `9fc19e4`; governance rule tests 8/8; policy check PASS; MCP read/write round
  trip; Obsidian GUI status recorded below.
- **Not verified:** Obsidian GUI opening of the vault (see OPEN_ISSUES I6); full
  audio route on hardware; T7 human listening.
- **Commit SHA:** _filled by the closing documentation commit_.
- **Published to GitHub:** yes - branch `integration/ui-final-2026-12-12`, tag
  `prerel-stage6.1-2e292a8`.
- **Decisions added:** AD-13, AD-14 (see `DECISION_LOG.md`).
- **Next actions:** owner review of open issues; next UI stage only on the
  owner's word; Obsidian vault confirmation.

## Entries for earlier work

Earlier work is recorded in `CHANGELOG.md`, `DECISIONS.md` (D-01...D-38),
`DECISION_LOG.md` (AD-01...), `REPORTS/`, `AUDIT/` and `PROJECT_STATE.md`. This
journal starts with the 2026-12-12 publication cycle; it does not rewrite history.

## WL-2026-12-12-02 - UI remediation: O4/O5 defects, Liquid Glass material, O3 composition, O6 checklist

- **Date:** 2026-12-12
- **Goal:** fix the owner-reported interactive defects first, then complete the
  Liquid Glass material and the animation composition, then finish the Model
  Manager check - without builds, model downloads, new worktrees or pushes.
- **Changes:**
  - O4 `AppSlider`: value changes only on a left-button press, continues while
    held (implicit grab, clamped outside), ends on release/cancel; keyboard
    (arrows/Page/Home/End) and focus added; the component never overwrites its
    own `value` binding (controlled component).
  - O5 `AppCombo`/`LangCombo`/`AppTabs` no longer assign their own
    `currentIndex`/`currentText` on click (that destroyed consumer bindings);
    profile selection is idempotent and shows an honest index; `AppState`
    setters skip UI notifications for unchanged values; active-section
    re-clicks are explicit no-ops.
  - O1/O2: glass material ladder in `Theme`, shared `GlassEdge`, one
    `GlassBackdrop` blur pass per page, refracted ambient background fields,
    material hierarchy on cards/panels/fields/combos/segments.
  - O3: parallel rays near the readiness pill removed (one `AmbientLight`,
    one slow animation, gated by motion mode); duplicate background wave
    removed from the content area.
  - O6: download action buttons bound to the real state via a qualified id;
    Model Store path + revision shown per installed model.
  - Test hygiene: render matrix can write to a temp directory and rejects
    blank frames; QML tests skip instead of crashing when a non-GUI
    `QCoreApplication` owns the process.
- **Files:** `app/qtapp/qml/Auraloom/{AppSlider,AppCombo,LangCombo,AppTabs,Card,Panel,AppCard,AppField,ModeSegment,HeroBanner,Theme,qmldir}.{qml,}`,
  `GlassEdge.qml`, `GlassBackdrop.qml`, `AmbientLight.qml`,
  `app/qtapp/qml/main.qml`, `app/qtapp/qml/pages/{HomePage,VoicesPage,ModelsPage}.qml`,
  `app/qtapp/app_state.py`, `tests/test_qml_interactions.py`,
  `tests/qml/AppComboProbe.qml`, `tests/qml_liquid_glass_shots.py`.
- **Verified:** QML interaction suite 24 OK (real QTest input); render matrix
  126/126 frames at 100/125/150/200 %, non-blank; qmllint 0 errors; compileall
  PASS; motion smoke PASS; model registry/resolver share one store and report a
  revision.
- **Not verified:** owner visual acceptance of O1-O3; independent review O9;
  real audio route O7; T7 O8; Model Manager owner check O6; full-suite result in
  the mixed environment is recorded in `TEST_RESULTS.md`.
- **Commit SHA:** `b092cc9` (O4/O5), `4b25851` (Liquid Glass/O3),
  `ce17769` (O6) + the closing documentation commit.
- **Published to GitHub:** no (no push in this task).
- **Decisions added:** AD-15, AD-16.
- **Next actions:** owner visual review; independent review; audio route; T7.

## WL-2026-12-12-03 - UI acceptance preparation after the independent review

- **Date:** 2026-12-12
- **Goal:** prepare the UI for the owner's acceptance after the independent review
  (`f8a64e0`): record O4/O5 evidence, move all 17 P2 remarks into `OPEN_ISSUES`,
  fix readability and slider-persistence defects, extend motion coverage, capture
  before/after frames and a frame-series recording, launch the real dev app, and
  keep every check honest.
- **Changes:**
  - O4/O5 recorded as `FIXED IN CODE / OWNER VERIFICATION PENDING` (independent
    probe 16/16 sliders, 0 nav/profile failures, author QML suite 24 OK).
  - All 17 P2 remarks of the review recorded as `UI-P2-01…17` with priority and
    closure criteria; none dropped or merged.
  - Contrast: `textMuted` #737D9C → #7E89AB, `textFaint` #4A5472 → #7781A1; the
    Model Store line is `textMuted` at 11 px instead of `textFaint` 9 px.
  - Slider settings writes are coalesced (350 ms debounce + flush on release and
    shutdown); no fsync per mouse step.
  - Motion coverage extended beyond Hero: all seven tabs × Full/Balanced/Reduced/Off,
    pixel-level ambient movement, live indicator; found and fixed the ambient drift
    not restarting after a Full→Balanced→Full round trip.
  - Render matrix script gained `--sizes` and `--all-modes`; a frame-series script
    `tests/qml_motion_frames.py` produces strip PNGs + GIFs.
- **Files:** `app/qtapp/qml/Auraloom/{Theme,AppSlider}.qml`,
  `app/qtapp/qml/pages/{ModelsPage,HomePage,LivePage,VoicesPage,SettingsPage}.qml`,
  `app/qtapp/qml/main.qml`, `app/qtapp/app_state.py`,
  `tests/{test_qml_interactions,test_ui_motion_settings,test_ui_settings_persistence,ui_contrast_audit,qml_liquid_glass_shots,qml_motion_frames}.py`,
  `Documentation/{OPEN_ISSUES,PROJECT_STATE,ROADMAP,TEST_RESULTS,DECISION_LOG,WORK_LOG}.md`,
  `Documentation/UI_REFERENCE_2026-12-12/shots/acceptance-2026-12-12/`.
- **Verified:** QML suite 30 OK; persistence 3 OK; contrast audit 37/37 PASS;
  matrix 168/168 frames at 1366x768/1920x1080 × 100/125/150/200 % × Full/Reduced/Off;
  qmllint 0 errors (819 pre-existing warnings); compileall PASS; full discover
  1624 OK / 7 skipped; real entry-point launch stayed alive 8 s with an empty log.
- **Not verified:** owner visual acceptance (O1-O3), owner check of O6, motion
  *feel*, real screen readability, 200 % layout quality, real audio route (O7),
  T7 human listening (O8). No real video recording - frame series only (no live
  GUI capture tool without a build).
- **Commit SHA:** this commit.
- **Published to GitHub:** no.
- **Decisions added:** AD-17, AD-18.
- **Next actions:** owner acceptance of O1-O5 and O6 check; remaining P2 backlog.

---

## WL-2026-12-13-01 - Liquid Glass Lab prototype

- **Date:** 2026-12-13
- **Goal:** one high-quality Liquid Glass material prototype for Auraloom
  (PySide6/QML) with real backdrop capture, interaction states, scaling,
  performance evidence and no change to the normal user screens.
- **Changes:** new GlassSurface + GlassBackdropSource in qml/Auraloom;
  new isolated qml/lab/LiquidGlassLab.qml; developer launcher
  pp/qtapp/glass_lab.py; precompiled shaders/liquidglass.frag.qsb;
  screenshot/evidence harness 	ests/qml_glass_lab_shots.py; report
  REPORTS/LIQUID_GLASS_LAB_2026-12-13.md.
- **Files:** pp/qtapp/qml/Auraloom/{GlassSurface,GlassBackdropSource}.qml,
  pp/qtapp/qml/Auraloom/shaders/liquidglass.frag(.qsb),
  pp/qtapp/qml/Auraloom/qmldir, pp/qtapp/qml/lab/LiquidGlassLab.qml,
  pp/qtapp/glass_lab.py, 	ests/qml_glass_lab_shots.py, docs.
- **Verified:** 	ests/qml_glass_lab_shots.py PASS at 100 % and 200 %
  (D3D11): moving content under stationary glass 4.20/3.88 mean abs diff
  inside vs 0.0 outside; blur detail 1.96 vs 35.84 sharp; controlled
  blurScale A/B 2.90 -> 1.96; sheen top > bottom; Balanced/Reduced/Off
  states. Frame cost 2.2 ms (100 %) / 4.3-4.8 ms (200 %). main.qml still
  loads and renders after the qmldir change.
- **Not verified:** owner visual acceptance; the Apple HIG page returned only
  its title (JS-rendered), so principles come from the owner's brief;
  interactive-desktop behaviour of the ShaderEffectSource limitation.
- **Commit SHA:** this commit.
- **Published to GitHub:** no.
- **Decisions added:** AD-19.
- **Next actions:** owner visual acceptance of the material; if accepted,
  decide whether to replace the Card/Panel glass on the real screens.

---

## WL-2026-12-13-02 - Liquid Glass optical refinement (sharp/frost split)

- **Date:** 2026-12-13
- **Goal:** raise transparency and optical expressiveness of the accepted
  material direction without losing its matte volume, light edges and shadows;
  adopt V2's separation of the sharp backdrop from the frosting source.
- **Changes:** one shared sharp capture (1.0) + shared frost branch from the
  same capture (MultiEffect, 0.5); new two-sampler shader with Snell bevel,
  dispersion and matte mix before the preserved tint/sheen/edge/rim/shadow
  composition; independent parameters; Clear/Regular/Frosted presets;
  diagnostic backdrop and refraction A/B; `backdropOrigin` 28 px bug fixed.
- **Files:** `app/qtapp/qml/Auraloom/{GlassSurface,GlassBackdropSource}.qml`,
  `.../shaders/liquidglass.frag(.qsb)`, `app/qtapp/qml/lab/LiquidGlassLab.qml`,
  `app/qtapp/qml/lab/DiagnosticBackdrop.qml`,
  `tests/{qml_glass_lab_shots,qml_glass_optics_shots,qml_glass_perf}.py`,
  `REPORTS/LIQUID_GLASS_OPTICS_2026-12-13.md`, docs.
- **Verified:** optics PASS (centre 0.0, edge 2.363, outside 0.0); presets
  29.92/26.23/21.16; modes keep tint/frost identical; standard shots PASS
  100/200; perf p50/p95 100/200; full suite 1623 OK, 7 skip; compileall exit 0.
- **Not verified:** exact edge shift in px, DPR-aware capture at 2.0, owner
  visual acceptance, interactive-desktop live-update behaviour, GPU profile.
- **Commit SHA:** this commit.
- **Published to GitHub:** no (task forbids push).
- **Decisions added:** AD-20.
- **Next actions:** owner visual acceptance; only then consider spreading the
  material to the real screens.

## WL-2026-12-13-03 - P0: frozen EXE startup (the veil never left the screen)

- **Date:** 2026-12-13
- **Goal:** find the concrete reason the same project shows the full UI from
  source but the frozen ONEDIR never showed the main interface, prove the init
  chain in the real frozen runtime and fix it in canonical code.
- **Root cause (measured):** the Qt Quick render loop produces no autonomous
  frames in this runtime (`frameSwapped` = 0; reproduced with a minimal QtQuick
  window). QML animations never advance, so the StartupVeil intro never
  finishes; the Python watchdog did run and set `done=true`/`visible=false`
  (proved in `startup.log`), but no frame was rendered after that, so the last
  presented frame - the veil - stayed on screen. `d2831a2` changed only the
  scene graph.
- **Changes:** `startup_trace.py` (dedicated `startup.log`); `main.py` (startup
  events, frame counter, watchdog tick, explicit repaint after hiding,
  gated `FIRST_INTERACTIVE_STATE`, diagnostic flags); `StartupVeil.qml` /
  `main.qml` (trace hooks, `AURALOOM_DEBUG_NO_STARTUP_VEIL`).
- **Files:** `app/qtapp/{main.py,startup_trace.py}`, `app/qtapp/qml/main.qml`,
  `app/qtapp/qml/Auraloom/StartupVeil.qml`, docs.
- **Verified:** source run and rebuilt ONEDIR EXE both reach
  `FIRST_MAIN_CONTENT_FRAME frames=1` and `FIRST_INTERACTIVE_STATE`;
  PrintWindow screenshot of the EXE shows the full UI; mouse navigation changed
  all 7 sections; keyboard Tab/Down/Enter switches the section; the no-veil
  diagnostic run reaches the same events; `qmllint` exit 0; `test_launch.py`
  exit 0; `compileall` exit 0.
- **Not verified:** why the D3D11 swapchain stops presenting in this desktop
  session (environment); the owner's interactive desktop; animations in the
  stalled environment stay static.
- **Commit SHA:** this commit.
- **Published to GitHub:** no (task forbids push).
- **Decisions added:** AD-21.
- **Next actions:** owner retest of the new LivePreview ONEDIR.

## WL-2026-12-13-02 - P0 startup: the owner's r3 retest still showed the veil

- **Date:** 2026-12-13
- **Goal:** explain why the owner still saw the dark-blue startup veil on r3 and fix the actual cause.
- **Changes:** `app/qtapp/main.py`: on Windows `QT_D3D_NO_VBLANK_THREAD=1` via `setdefault` (`6f51139`); new r4 ONEDIR `B:\Auraloom-LivePreview-2026-12-13-r4`.
- **Files:** `01-ПРОЕКТ/app/qtapp/main.py`, Documentation, evidence `B:\Auraloom-R3-Proof-2026-12-13`, r4 build.
- **Verified:** in the owner's session 1 on the real frozen EXE: r3 got 0 frames for 12+ s while the Python timer ticked; `PrintWindow` content differed from the screen (19.0) and the screen switched to the main UI only after the forced frame; backend matrix D3D11/D3D12 0, OpenGL white, Vulkan/software OK; `QT_D3D_NO_VBLANK_THREAD=1` -> continuous frames, screen-vs-window diff 1.05; r4 EXE `CB0243EE...` -> frames 167..1239, veil done, marker `Auraloom R4 | 6f51139 | PID 26752`.
- **Not verified:** other GPUs/drivers; subjective animation smoothness; owner acceptance.
- **Commit SHA:** `6f51139` (docs commit follows).
- **Published to GitHub:** no.
- **Decisions added:** AD-22.
- **Next actions:** owner retest of r4.

## WL-2026-12-13-03 - Testing System 1.0 and real EXE validation

- **Date:** 2026-12-13
- **Goal:** one permanent Testing System (standard + skill + GUI Test Runner +
  Evidence Collector + R3 render-loop regression), applied to the real Auraloom
  EXE, with an honest audit of the existing suite.
- **Changes:** `Documentation/TESTING_STANDARD.md`;
  `.opencode/skills/auraloom-testing/SKILL.md`;
  `tools/testing/{__init__,win32_tools,render_loop,gui_runner,engine_probe,evidence}.py`;
  `tests/test_testing_system.py`, `tests/test_render_loop_regression.py`,
  `tests/fixtures/r3_signature/`; `REPORTS/TEST_SUITE_AUDIT_2026-12-13.md`,
  `REPORTS/TESTING_SYSTEM_2026-12-13.md`.
- **Files:** as above, plus CHANGELOG / PROJECT_STATE / TEST_RESULTS / README.
- **Verified:** full suite 1645 OK, 8 skipped, 84.7 s; `compileall` PASS;
  R4 EXE `CB0243EE...` (matches) - 41 PASS / 3 BLOCKED / 0 FAIL, render loop
  RENDERING on two launches, veil normal, 7/7 pages, Engine READY (load 11.2 s),
  ASR->MT->TTS on repository test data PASS (7 chunks); current test build
  `BFE721DC...` - 41 PASS / 3 BLOCKED / 0 FAIL with the same profile.
  Evidence ZIPs under `B:\Auraloom-Testing-2026-12-13\evidence\`.
- **Not verified:** visual acceptance (owner), other GPUs, installer profile
  (no installer/release change in this task), model report inside the GUI log.
- **Commit SHA:** this commit.
- **Published to GitHub:** no.
- **Decisions added:** AD-23.
- **Next actions:** owner visual acceptance; use the Skill for every change.
