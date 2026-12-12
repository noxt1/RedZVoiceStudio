# QML Quality Report — Liquid Glass design implementation

- Date: 2026-12-12
- Stream: QML Quality Engineer (independent review)
- Worktree: `B:\Auraloom-Wave-UI\qml-review`
- Branch: `review/liquid-glass-2026-12-12`
- Base / reviewed commit: `d294dea3dde9e07befe42d1ebbf21bd64078964b` (`feat(ui): liquid glass design system from 2026-12 reference`, base `b3d8a7a`)
- Scope: all 42 changed QML files, `Theme.qml`/`Motion.qml` token system, 7 tab pages, `tests/qml_liquid_glass_shots.py`
- Method: independent static review + own runs (qmllint, UI suite, offscreen render matrix, motion smoke, component smoke, memory/timing benchmark). The QML Engineer's report was not used as evidence.

## 1. Verdict

**FAIL** for acceptance as-is: **0 × P0, 2 × P1, 21 × P2**.

The implementation is structurally sound: every tab loads and renders in all 12 size × scale × motion combinations tested, the token system is coherent across all seven tabs, no leaks or binding loops were observed, and performance is bounded. Acceptance is blocked only by two contrast regressions (Q-01, Q-02). If the owner explicitly accepts those contrast deviations, the remaining findings are P2.

## 2. Findings

### P0 — blocking (0)

None.

### P1 — must fix before acceptance (2)

| # | Finding | Evidence |
|---|---|---|
| Q-01 | **Primary button label contrast fails WCAG AA and deviates from the token spec.** `AppButton` fills with `Theme.accent` `#4F6BF0` and labels with `Theme.textOnAccent` `#05081A` → **4.44:1** (AA normal text needs 4.5:1). The reference token set defines `color.accent.primaryFill` `#5E78FF` with a verified **5.31:1** on `onAccent`; that token is missing from `Theme.qml`. The implementation guide §9 explicitly requires the `accentFill` button. | `Auraloom/AppButton.qml:11-12`; `Auraloom/Theme.qml:44,83`; `Documentation/UI_REFERENCE_2026-12-12/ui_design_tokens.json:111,139` |
| Q-02 | **Active segment/chip labels fail AA on the accent gradient.** Labels switched from `#FFFFFF` to `Theme.textPrimary` `#E8ECFA` over `Theme.gradAccent` (`#4F6BF0`→`#8B54EF`→`#52DAFE`): contrast is **3.79:1** at the blue stop and **3.86:1** at the purple stop for 10–13 px text (previous white was 4.47:1). This is a regression introduced by the restyle. | `Auraloom/ModeSegment.qml:63-67,93,101`; `pages/ModelsPage.qml:331,348,358` |

### P2 — should fix (21)

#### Bindings / state mechanisms

| # | Finding | Evidence |
|---|---|---|
| Q-03 | **`Card`'s new hover API is unreachable dead code.** `hoverActive` requires `interactive`, but none of the 37 `Card` instances in the app sets `interactive: true`, so the hover overlay, border highlight and 1.004 scale never activate. | `Auraloom/Card.qml:23,31,45,141` |
| Q-04 | `Card.expanded` only fades the content item to opacity 0; it does not collapse height, so a consumer expecting expand/collapse would leave a layout hole. `expanded`/`shown` are not used anywhere yet. | `Auraloom/Card.qml:28-29,180` |
| Q-05 | **Toast fade timing is inverted/fragile.** The `Behavior on opacity` chooses duration and easing from `root.opacity > 0.5` *while the animation starts*, so the fade-in evaluates the `toastOut` branch and the fade-out evaluates `toastIn`. Should use a dedicated `shown` flag. | `Toast.qml:67-73` |
| Q-06 | **Pulse animations can leave a property stuck at an intermediate opacity.** When `running` becomes false, `SequentialAnimation on opacity` stops at the current value (e.g. 0.25) and never resets to 1.0, so status dots can stay dim after loading ends. | `Auraloom/StatusPill.qml:79-84`; `Auraloom/StatusBar.qml:51-56`; `Auraloom/HeroBanner.qml:130-135`; `Auraloom/EngineBadge.qml:58-63`; `Auraloom/StartupVeil.qml:199-204`; `Auraloom/ModelPipelineCard.qml:365-370`; `Auraloom/Card.qml:65-70` |
| Q-07 | **Engine `ERROR` is not represented as an error in three status surfaces.** `HeroBanner.stateColor`, `StatusBar` dot and `EngineBadge` dot have only READY/LOADING/else branches → an engine error renders as muted grey with the text “Остановлен”. `LivePage`/`StatusPill` map it correctly to `error`/danger. | `Auraloom/HeroBanner.qml:15-17,98,127`; `Auraloom/StatusBar.qml:44-48`; `Auraloom/EngineBadge.qml:55-56,67-70` |
| Q-08 | **`AppButton` has three competing pressed mechanisms:** imperative `bg.scale` in `onPressed/onReleased`, a `State { when: bg.scale < 1.0; PropertyChanges { target: bg; scale: 0.97 } }`, and a `Behavior on scale`. On release the state exit can restore the value recorded at entry (0.97), leaving the button visually pressed. Pre-existing, but the restyle kept and now animates it. Also `clip: true` clips the button's own `Glow`. | `Auraloom/AppButton.qml:23,25-33,56-58,134-135,139-145` |
| Q-09 | `pageShift.x` is assigned imperatively in `enterPage()`, which breaks the declarative `x: 0` binding on the `Translate` once navigation happens. Pre-existing pattern, kept by the redesign. | `main.qml:291,374` |

#### Layout / anchors

| # | Finding | Evidence |
|---|---|---|
| Q-10 | Inner content `Item` sets `anchors.fill: parent` **and** explicit `width`/`height` (anchors win; the width/height lines are misleading dead bindings). Pre-existing. | `Auraloom/Panel.qml:73-77` |
| Q-11 | `container` uses `anchors.centerIn: parent` together with `anchors.topMargin`/`anchors.leftMargin`, which are ignored without the matching edge anchors. | `Auraloom/AppCard.qml:37-45` |
| Q-12 | **Hard-coded pixel soup remains** alongside the new tokens: e.g. magic height arithmetic `parent.height - (176 + wave.height)` and `sidebar.height - 182 - 372 - 18`, plus fixed page dimensions (232/268/296/300/336 px). Responsive behaviour works but is brittle to content changes. | `pages/HomePage.qml:239-244,615`; `main.qml:239-241` |

#### Token system / one source of truth

| # | Finding | Evidence |
|---|---|---|
| Q-13 | **Motion tokens are duplicated in two singletons.** `Theme.motionFast/Base/Slow/Reveal/Hover` and easing aliases duplicate `Motion.fast/base/slow/revealDuration/hover` (the documented single source of truth for motion). 8 QML sites still read the legacy aliases (wrapped in `Motion.dur(...)`, so behaviour is correct but the indirection is double). | `Auraloom/Theme.qml:218-230` vs `Auraloom/Motion.qml:27-57`; `Auraloom/StartupVeil.qml:206,226,246`; `Auraloom/ModelPipelineCard.qml:330`; `Auraloom/MicOrb.qml:68,71,74,169` |
| Q-14 | **`Motion.apply(state)` duplicates the six `Binding`s in `main.qml` and is never called** — two implementations of the motion-flag derivation. | `Auraloom/Motion.qml:60-69`; `main.qml:486-516` |
| Q-15 | **The 1 px glass top-highlight gradient is copy-pasted with literal whites** (`transparent → #24FFFFFF/#38FFFFFF → transparent`) in ~12 components instead of one shared component or token. Literal values bypass `Theme.borderGlass`. | `Auraloom/AppButton.qml:71`; `Auraloom/Card.qml:102-113`; `Auraloom/AppTabs.qml:55-59`; `Auraloom/AppTab.qml`; `Auraloom/ModeSegment.qml`; `Auraloom/HeroBanner.qml`; `Auraloom/StatusPill.qml`; `Auraloom/EngineBadge.qml`; `Auraloom/SideNavEntry.qml`; `Auraloom/StartupVeil.qml`; `Toast.qml`; `pages/HistoryPage.qml` |
| Q-16 | **Canvas paint code bypasses tokens with hex literals:** LogoMark 7 occurrences, MicOrb 5, StatSpark 2 (e.g. `#7A8DFF/#8B54EF/#52DAFE`, `#16203E/#0B1126`, `rgba(79,107,240,...)`). The guide says components never hardcode hex. | `Auraloom/LogoMark.qml:60-84`; `Auraloom/MicOrb.qml:205-224`; `Auraloom/StatSpark.qml:33-34,53-54` |
| Q-17 | **Typography token migration is incomplete:** dozens of literal `font.pixelSize` values remain (HomePage 31, ModelsPage 36, SettingsPage 65, PhrasesPage 10, HistoryPage 12…) although guide §6 says “Never set pixelSize to a literal”. No font-family literals remain (all use `Theme.fontFamily*`). | e.g. `pages/HomePage.qml:214,254,275`; `pages/ModelsPage.qml:360,363`; `pages/SettingsPage.qml` (65 occurrences) |
| Q-18 | Two token values from the JSON are absent from `Theme.qml` (`accent.primaryFill`, `accent.mintDeep`), while three retained tokens not in the JSON are kept (`accentTile`, `successTile`, `dangerTile`). The extra tokens are allowed by guide rule 3; the missing ones are the Q-01 defect. | `Auraloom/Theme.qml:54,73-74`; `ui_design_tokens.json:111,116` |

#### Loader / ListView / performance

| # | Finding | Evidence |
|---|---|---|
| Q-19 | **Page `Loader` is synchronous** (`asynchronous: false`) and recreates the whole page on every tab switch (no `sourceComponent` cache). Measured switch cost on this machine: Live 38.5 ms, Voices 26.3 ms, Settings 22.2 ms, Models 20.6 ms, History 4.8 ms, Phrases 5.5 ms. Below a frame budget today, but it blocks the GUI thread. | `main.qml:351-374` |
| Q-20 | `tests/qml_liquid_glass_shots.py` **writes into the tracked Documentation directory**; an independent re-run modified 105 of 126 tracked PNGs (nondeterministic animation frames), dirtying the worktree. It only asserts `Loader` is non-null (not that frames are non-blank), covers Reduced/Off only at 100 % scale, and is not wired into `run_tests.py`. | `tests/qml_liquid_glass_shots.py:39-40,144,179` |
| Q-21 | **Canvas animation cost is not frame-budgeted:** each active `WaveBars`/`MicOrb` repaints the whole Canvas on every level change at ~30 fps (66 ms in Reduced); `NeonWave` repaints at 20 fps (two instances in Full). Acceptable at current instance counts but unmeasured on low-end hardware. | `Auraloom/WaveBars.qml:37-46`; `Auraloom/MicOrb.qml:44-49`; `Auraloom/NeonWave.qml:19-27` |

#### Minor component/signal issues

| # | Finding | Evidence |
|---|---|---|
| Q-22 | `MicOrb.signalAlive` reads raw `level` instead of `smoothLevel`, so the phase timer stops while the smoothed level is still decaying; `WaveBars` header comment still says the wave “breathes in silence” although the energy floor was removed and the timer stops in silence. | `Auraloom/MicOrb.qml:42-49`; `Auraloom/WaveBars.qml:8` vs `:30-46` |
| Q-23 | `StatusPill.implicitWidth` sums `dot.implicitWidth` (0 for a `Rectangle`) instead of `dot.width`; `ModeSegment` is coupled to the global `appState` both for its default `value` and for clicks instead of exposing a signal; `ModelsPage` has a redundant `active ? Theme.textPrimary : Theme.textPrimary` ternary. | `Auraloom/StatusPill.qml:29`; `Auraloom/ModeSegment.qml:11,114`; `pages/ModelsPage.qml:358` |

## 3. Verification runs (independent)

### 3.1 qmllint (project linter) — PASS

No separate QML linter exists in `tools/` or `.github/`; qmllint is the project linter.

```
<PySide6>/qmllint.exe -I 01-Проект/app/qtapp/qml <51 .qml files>
exit 0, 0 errors, 825 warnings
```

| | current `d294dea` | baseline `b3d8a7a` |
|---|---|---|
| errors | 0 | 0 |
| unqualified | 820 | 838 |
| missing-property | 0 | 11 |
| id-shadows-member | 4 | 4 |
| block-scope-var-declaration | 1 | 1 |

No new warning category; 29 warnings fewer than the base, and the 11 `missing-property` warnings are gone.

### 3.2 UI test suite

`python tools/run_tests.py ui` → **517 tests, 515 OK, 2 FAIL** (15 s). Both failures are `tests/test_voice_navigation.py` (missing prompt audio reference files, `promptAudioAvailable` false) and are unrelated to QML.

### 3.3 Offscreen render matrix — PASS

- Committed evidence (`shots/liquid-glass`): 126 PNGs (scale 100: 3 sizes × 3 motion modes × 7 tabs = 63; scale 125/150/200: 21 each). All have the expected dimensions (logical size × QT_SCALE_FACTOR) and none is blank.
- Independent re-run of `python tests/qml_liquid_glass_shots.py --all-scales`: **PASS**, 63+21+21+21 frames.
- Independent **full** matrix (all 3 motion modes at all 4 scales, temp output, 252 frames): **252/252 PASS**, none blank, dimensions correct, 7 tabs × 3 sizes × 4 scales × 3 modes.
- Cross-scale layout consistency: after normalising to logical size, mean absolute difference vs scale 100 is 4.58 (125 %), 5.76 (150 %), 6.26 (200 %) on a 0–255 scale — antialiasing-level differences, no layout break.
- Evidence integrity: the committed scale-100 PNGs match my fresh renders with mean absolute difference **0.03/255** (max 0.11); scales 125/150/200 mean 0.05/0.14/0.15. The committed shots are current and reproducible.
- Token consistency across tabs: 98.7–99.6 % of all pixels are within RGB distance 28 of the documented token palette, and all seven tabs share the same dominant surface ladder (surface0/1, sidebar, statusBar, bgGlow). No page has an incompatible token set.

### 3.4 Motion / state smoke and component smoke

- `python tests/qml_motion_shots.py`: **PASS**. Startup veil finishes on its own; rapid navigation lands on the last section; model pipeline shows CONNECTING → DOWNLOADING → ERROR → PAUSED → READY from injected engine events; Full/Reduced/Off all render.
- Standalone instantiation of the 14 components that the running window never instantiates (AppCard, AppIconButton, AppTab, AppTabs, FlatBorder, LevelMeter, MotionReveal, PageHeader, Panel, SectionTitle, StepProgress, WaveformVisualizer, SideNav, SideNavEntry): **14/14 OK, 0 warnings**.

### 3.5 QML profiler

**NOT RUN.** `qmlprofiler` (and Qt Creator) is not installed in this environment, and enabling QML debugging (`QT_QML_DEBUG`) in the commercial ONEDIR build is forbidden. Instead, an offscreen benchmark harness (PySide6, isolated `LOCALAPPDATA`, same context objects as the shot test) measured:

| Scenario | Metric | Result |
|---|---|---|
| Startup (idle) | `main.qml` load | 89.5–90.5 ms |
| Idle | RSS after startup | 106.6–107.1 MB |
| Page transitions | synchronous tab switch | 4.8–38.5 ms (Live 38.5, Voices 26.3, Settings 22.2, Models 20.6, Phrases 5.5, History 4.8) |
| Page transitions | `grabWindow()` after switch | 1.5–5.3 ms first, 0.5–2.6 ms steady |
| Active model loading | pipeline states through `qml_motion_shots` | PASS, but no timing metric |
| Active audio stream | **NOT RUN** — no microphone/audio signal in the offscreen harness; timer gating verified statically (`WaveBars.qml:43-44`, `MicOrb.qml:47`) |
| Long GUI run | 350 tab switches | RSS 299.5 → 304.7 → 307.6 → 301.3 → 308.8 MB (plateau/noise, not linear growth); QQuickItem count constant **566**; final RSS after shutdown 255–257 MB |

Pixmap-cache growth could not be read directly without the profiler; the flat item count and plateaued RSS are the indirect evidence. No `Binding loop`, anchor or “Unable to assign” warnings appeared in any of the runs.

## 4. Checklist results

| # | Area | Result |
|---|---|---|
| 1 | Bindings (loops, broken/missing, imperative overrides, re-evaluation) | P2: Q-05, Q-08, Q-09. No binding loops observed. |
| 2 | Anchors / layouts / responsiveness | P2: Q-10, Q-11, Q-12. No runtime anchor warnings; 252-frame matrix passes at 100–200 % scaling. |
| 3 | ListView / delegates | PASS. No delegate churn or leak: item count constant over 350 switches; delegates use `required property`. `cacheBuffer` unset (default) is acceptable for these short lists. |
| 4 | Loader | P2: Q-19 (synchronous, no cache). No retained hidden items: item count stays constant, SetupWizard loader unloads when inactive. |
| 5 | States / transitions (real state only) | P2: Q-06, Q-07. All infinite animations are gated by real state and `Motion.enabled`; no fake progress/waveform/level/telemetry remains (decorative level floors and the demo sparkline were removed; `StatSpark.values` is empty by default). |
| 6 | Events / signals (duplicates, leaks, timers) | PASS. No duplicate signal connections; all one-shot timers stop; the only repeating page timer (Settings diagnostics, 1 s) is page-scoped and destroyed with the page. |
| 7 | Performance / memory | P2: Q-19, Q-21. Profiler NOT RUN (reason above); substitute numbers in §3.5. |
| 8 | Architecture (logic in QML vs Python) | PASS for this change: no Python files changed; the QML additions are presentation state only (`Card.surfaceState`, `ModelPipelineCard.surfaceState`). Existing QML-heavy pages are pre-existing debt. |
| 9 | Token consistency / per-page token set | PASS with Q-01, Q-02, Q-13–Q-18. Pages contain **zero** hex literals; one palette singleton (`Theme`) + one motion singleton (`Motion`); pixel evidence above. |
| 10 | Required runs | PASS/see above: qmllint PASS, project linter PASS (same), render matrix PASS, profiler NOT RUN with reason. |

## 5. Architecture and token system notes

- Single theme: `Theme.qml` remains the only palette singleton; no second theme was added and no page defines its own palette. `Motion.qml` remains the only motion singleton, but `Theme.qml` still duplicates motion values (Q-13) and `Motion.apply()` duplicates `main.qml` bindings (Q-14).
- All 63 hex values from `ui_design_tokens.json` map into `Theme.qml` except `primaryFill` and `mintDeep` (Q-01/Q-18).
- All 29 referenced SVG icons exist; `qmldir` registers all 39 Auraloom components.
- No page contains a hard-coded hex colour; remaining literals are inside reusable components (Q-15, Q-16).

## 6. Not verified / limitations

- Human visual comparison against the three reference boards: **UNVERIFIED** (no owner review; this stream does not claim visual fidelity).
- Motion *feel*: not measurable offscreen; only the mode gating was verified.
- Active audio-stream performance: **NOT RUN** (no audio device/signal in the harness).
- Qt QML Profiler: **NOT RUN** (not installed; commercial ONEDIR must not enable QML debugging).
- Real-hardware readability at 200 % scaling: only rasterised layout consistency was measured.

## 7. Required before acceptance

1. **Q-01:** add `accent.primaryFill` (`#5E78FF`) to `Theme.qml` and use it for the primary `AppButton` fill (AA 5.31:1 with `onAccent`).
2. **Q-02:** raise active segment/chip label contrast to ≥ 4.5:1 (use `accentBright`/white on the gradient, or darken the gradient under small labels).
3. Then the P2 cleanup, in priority order: Q-05/Q-06 (animation state correctness), Q-07 (error colours), Q-03/Q-04 (dead Card API), Q-13/Q-14 (single motion source), Q-20 (test hygiene).
