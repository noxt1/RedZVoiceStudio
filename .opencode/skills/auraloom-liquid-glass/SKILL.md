---
name: auraloom-liquid-glass
description: >-
  Auraloom visual system for the Qt Quick/QML interface: Liquid Glass surfaces,
  motion design, the seven tabs, design tokens from Theme.qml/Motion.qml,
  foreground versus background animation, real engine events, performance
  limits, licensing, and screenshot/acceptance requirements. Use when changing
  any QML page or component, when a screen must match the PNG references, when
  animations feel wrong, or before committing UI work.
metadata:
  project: Auraloom
  ui: PySide6 6.12 + Qt Quick
---

# Auraloom Liquid Glass

The Auraloom UI is a Qt Quick desktop app (PySide6 6.12, QML under
`01-ПРОЕКТ/app/qtapp/qml`). This skill is the project-specific contract on top
of the generic Qt skills. Generic QML correctness comes from `qt-qml` and
`qt-qml-review`; this skill decides what Auraloom looks like, moves like, and
what counts as done.

Read first, before touching UI files:

1. `AGENTS.md` (repository rules) and `01-ПРОЕКТ/Documentation/CONTRIBUTING_AI.md`.
2. `01-ПРОЕКТ/Documentation/UI_REDESIGN.md` (what each reference screen became).
3. `01-ПРОЕКТ/Documentation/REPORTS/STAGE6_1_UI_INTEGRATION_REPORT.md`
   (current acceptance state; the honest `UNVERIFIED` list).
4. `Auraloom/Theme.qml` and `Auraloom/Motion.qml` - the only sources of truth
   for colour, spacing, radii, typography and timing.

Check `git status` and `git branch --show-current` before editing. Someone
else's uncommitted work is never yours to clean, stash or commit.

## Non-negotiable rules

1. **One finished change per commit.** No "while I was here" cleanup, no
   refactoring mixed into a visual fix.
2. **UI-only work never changes the engine, IPC, ASR/MT/TTS or models.** The GUI
   process must not import `torch`. If a UI task seems to need an engine change,
   stop and report instead.
3. **Never hardcode design values** in a page: no literal colours, durations,
   radii or spacing that already exist as a token. Add a token first, then use
   it.
4. **Preserve existing behaviour and bindings.** Renaming an `appState` or
   `liveEngine` property to make QML prettier breaks the Python layer and the
   tests. The tests in `01-ПРОЕКТ/tests` are the contract for the Python side.
5. **Real data only.** A level, progress bar or status dot is bound to a real
   engine signal or it is not drawn. When data is missing, show that honestly.
6. **Reduced motion is a first-class mode**: the app must stay fully usable
   with animations off.

## Visual system

Deep blue-violet base, glass surfaces, one neon brand gradient.

| Role | Token | Value |
|---|---|---|
| App background | `Theme.bg` / `Theme.gradAppBg` | `#050819` / gradient `#0B1030 → #070B24 → #03050F` |
| Sidebar | `Theme.sidebar` | `#070B22` |
| Card surface | `Theme.cardTop` / `Theme.cardBottom` | `#111739` / `#0C1130` |
| Border | `Theme.border` / `Theme.borderStrong` | `#252C55` / `#333C6E` |
| Brand accent | `Theme.accent` | `#8B5CF6` |
| Accent bright | `Theme.accentBright` | `#B79CFF` |
| Cyan | `Theme.accentCyan` | `#22D3EE` |
| Primary text | `Theme.textPrimary` | `#F2F5FF` |
| Secondary text | `Theme.textSecondary` | `#AEB6DE` |
| Muted text | `Theme.textMuted` | `#7C86B4` |

The brand gradient is violet → blue → cyan (`Theme.gradAccent`,
`Theme.gradBrand`). Use it for the logo, active navigation, primary actions and
wave accents - not for large body areas.

Full token tables, hierarchy rules and the glass recipe:
`references/design-principles.md`.

## The seven tabs

`main.qml` owns the navigation; the order is fixed:

`home` (Главная) → `live` (Перевод) → `voices` (Голос) → `models` (Модели) →
`settings` (Настройки) → `history` (История) → `phrases` (Фразы)

Each tab is a page under `qml/pages/` loaded through `pageLoader`. Do not add,
remove, reorder or rename tabs without the owner's explicit request. A page is
an `Item` and may expose `signal navigate(string key)`; `main.qml` wires it to
`window.section`. Per-screen structure: `references/screen-layouts.md`.

## Working with references

The design references are PNG/WebP screens (brandboard + screens) supplied by
the owner; **there is no Figma design system** for this project. Rules:

- Treat the references as images, not as tokens. Measure colours, spacing and
  proportions from them, then map measured values onto existing tokens; only
  add a token when the reference genuinely needs a new value.
- Do not embed reference images into the build or copy them into `qml/`.
- State which reference file a change was based on. If references conflict,
  prefer the newest screen reference and say so.
- Do not "improve" a reference. If it looks inconsistent, record the conflict
  instead of silently inventing a design.
- A visual claim is only proven by a screenshot at a named resolution, not by
  reading code.

## Liquid Glass principles

Glass in Auraloom is built from layered gradients, borders and a top highlight
- not from a stack of live blur effects:

1. Background gradient layer (never pure black, never flat).
2. Surface gradient (`cardTop` → `cardBottom`) with `Theme.radiusCard`.
3. 1 px border (`Theme.border`) plus the thin top "glass edge" highlight
   (`Card.qml`).
4. Content with `padding` (20 by default).
5. Optional glow **behind** the element, only when `Motion.glowOn`.

Maximum two glass layers over a background. No `MultiEffect` blur per list
item - it is a GPU cost that scales with element count. Prefer opacity,
gradient and border to fake depth.

## Motion design

All timing goes through the `Motion` singleton:

- `Motion.dur(base)` - interactive transitions.
- `Motion.ambient(base)` - background animation (0 in Reduced or when
  background effects are off).
- `Motion.reveal(base)` - element entrance.
- Modes: `full`, `balanced`, `reduced`; speed 50-200 %; global off switch.
- Base durations: `Theme.motionFast` 110, `motionBase` 180, `motionSlow` 280,
  `motionReveal` 420 ms.
- Easing: `OutCubic` for entrances and movement, `InOutCubic` for loops,
  `OutBack` only for small playful pops.

Foreground versus background:

- **Foreground** = caused by the user or by a real state change: page slide +
  fade (`enterPage()`), nav indicator, hover, press, toggles, pipeline stages.
  It must be driven by an event, never by a timer pretending to be one.
- **Background** = ambient decoration: the drifting orb and `NeonWave`. It
  must be `running: Motion.backgroundOn`, carry no information, and disappear
  entirely in Reduced/off.

Full durations, choreography and reduced-motion rules:
`references/motion-specification.md`.

## Real engine events

Bind visuals to the objects `main.qml` already exposes:

- `appState`: `engineState`, `mode`, `bridgeOn`, `motionEnabled`,
  `effectiveMotionMode`, `motionSpeed`, `backgroundEffects`, device lists,
  hardware/profile state.
- `liveEngine`: `levelChanged`, `peerLevel`, `ttsState`, `modelsLoaded`,
  `catalog`, download/pipeline events, `modelInstalled`, `lastMetrics`.
- `voiceController`: `recordingChanged`, status messages.
- `systemStats`: real CPU/RAM/VRAM telemetry for the diagnostics graphs.

Never animate a fake microphone level, fake download percentage or fake engine
status. If a signal is absent, the control shows "no data" (or stays still)
rather than inventing motion. When adding a binding, check the property exists
in `01-ПРОЕКТ/app/qtapp/app_state.py` / `live_engine.py` first.

## Performance limits

The UI must stay smooth on integrated graphics and never burn GPU in menus:

- Timers and infinite animations run only when their effect is visible and
  enabled.
- `Glow`/`MultiEffect` only for the active element, never per delegate.
- No JavaScript per frame; no delegate recreation on every progress tick.
- History/spark arrays are capped (60 samples in `SettingsPage`).
- Page switches stay well under one frame budget of jank (< 200 ms perceived),
  and the app must not hang: the offscreen navigation smoke test is the proof.
- Always validate at 1280×840 and 1600×960, `QT_SCALE_FACTOR` 1.25/1.5/2.0.

Budgets and measurement commands: `references/performance-budget.md`.

## Licensing requirements

- Qt/PySide6 is LGPLv3 and the product ships ONEDIR so Qt DLLs stay
  replaceable. Never switch to `--onefile`, never add GPLv3-only Qt modules
  (`01-ПРОЕКТ/tools/qt_modules.py`).
- New fonts, icons, images, sounds, models or skills require a licence record
  before they enter the product (`Documentation/LEGAL/LICENSE_MATRIX.csv` via
  `tools/legal_report.py`; check with `tools/check_engine_licenses.py`).
- The vendor Qt agentic skills under `.opencode/skills/qt-*` are development
  tooling only (BSD-3-Clause option of `LicenseRef-Qt-Commercial OR
  BSD-3-Clause`) and must never enter the user ONEDIR build.
- Reference art is for comparison only; no copyrighted reference asset is
  shipped.
- Unknown licence = `UNVERIFIED` = does not ship.

Policy details: `references/commercial-license-policy.md` and
`01-ПРОЕКТ/Documentation/LEGAL/README.md`.

## Screenshot and acceptance requirements

A UI change is not done until:

1. `pyside6-qmllint -I app/qtapp/qml` reports 0 errors for the touched files
   (warnings are triaged, not ignored).
2. `python .opencode/skills/qt-qml-review/references/lint-scripts/qt_qml_lint.py`
   shows no new findings on the changed files.
3. `python app/qtapp/diag_qml.py` loads `main.qml` offscreen without errors.
4. `python tests/qml_motion_shots.py` renders all 7 sections in Full and
   Reduced (and animations-off), at 1280×840 and 1600×960; screenshots land in
   `01-ПРОЕКТ/shots/ui-motion/` and are named in the report.
5. `python -m unittest discover -s tests -q` stays green from `01-ПРОЕКТ`.
6. The report says exactly what was run, what passed, and what remains
   `UNVERIFIED` - human aesthetic judgement and real-hardware smoothness are
   always `UNVERIFIED` until the owner looks.

`ui_quality_gate` automates steps 1-5:
`python .opencode/scripts/ui_quality_gate.py` (add `--full` for the offscreen
render, `--files <qml...>` for a subset). Never claim PASS for a step that was
not run.

## Preserving existing functions

Before/after any UI edit:

- `git diff` must show only the intended QML (and, when unavoidable, the
  matching Python property) change.
- Existing controls keep their real handlers: a restyle must not drop
  `onClicked`, keyboard focus, `Keys` handlers or accessibility text.
- Setup wizard (`SetupWizard.qml`) and Discord help window
  (`DiscordHelpWindow.qml`) are part of the product too - restyling must not
  break their flows.
- If a binding must change, prove the Python side still exposes the old and new
  property (grep `app_state.py`, `live_engine.py`) and run the related tests.
- Never delete a page or component because it looks unused: search imports and
  the Loader mapping first.
