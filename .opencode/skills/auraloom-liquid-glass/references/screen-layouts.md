# Screen layouts - the seven tabs

Shell: `main.qml`

```
Window 1600x960 (min 1120x720)
├─ background gradient (Theme.gradAppBg)
├─ sidebar (200-236 px)
│   ├─ brand block: LogoMark + Auraloom + tagline
│   ├─ navigation: 7 items, moving neon indicator, keyboard support
│   ├─ ambient glow / NeonWave (background motion only)
│   └─ EngineBadge (engine state, GPU, VRAM)
├─ content area (Loader → current page)
│   └─ ambient orb + NeonWave behind the page
├─ status bar (38 px): state, ASR · MT · TTS, version
├─ Toast (above status bar)
└─ overlays: SetupWizard (first run), StartupVeil, DiscordHelpWindow
```

Navigation order is defined once in `window.navItems`: `home`, `live`,
`voices`, `models`, `settings`, `history`, `phrases`. The Loader maps each key
to `pages/<Name>Page.qml`. The page transition is a directional fade + 16 px
slide; the active nav indicator moves vertically.

Page conventions:

- Root is an `Item` that fills the loader area.
- Header first (title + subtitle via `PageHeader`/`PageTitle`), then content.
- Long pages use `Flickable`/`ScrollView` inside the page, never a fixed height
  that clips at 1280×840.
- Cards use the shared `Card`/`Panel`; sections use `SectionTitle`.
- Controls are the shared `Auraloom/*` components (`AppButton`, `AppField`,
  `AppCombo`, `AppSwitch`, `AppSlider`, `AppTabs`, …) - a page-local control
  that duplicates one of these is a defect.
- A page may emit `navigate(key)` to move to another tab; it never changes
  `window.section` from a child directly.

## 1. Home - `pages/HomePage.qml`

Purpose: the at-a-glance cockpit. Composition (from the reference screens):

- `HeroBanner` (brand, tagline, waves, engine status).
- Live translation card: mode, mic orb, wave bars, start/stop, settings entry.
- Translation direction panel (source ↔ target languages, swap).
- Quality mode segment (Fast / Balanced / Quality / Manual).
- Models status (ASR · MT · TTS) with manage action.
- Recent activity / history preview.
- Quick actions (models, languages, settings, diagnostics) via
  `page.navigate(key)`.

Real data: `appState.mode`, `liveEngine` level/state, `historyModel`.

## 2. Live - `pages/LivePage.qml`

Purpose: the live translation console. Contains the push-to-talk / continuous
capture control, the mic and incoming levels, incoming/outgoing language
selection, the TTS mode pill (Full/Prefix) from the actual engine mode, and the
last metrics. Waveform and orb amplitudes come only from `levelChanged` /
`peerLevel`; no decorative floor level.

## 3. Voices - `pages/VoicesPage.qml`

Purpose: Voice Studio. Recording controls and takes, voice profiles
(create/select), reference sample handling, two orbs (microphone and translated
voice) with real levels, play/stop, quality checks and statistics
(`lastMetrics`). User voice data is sensitive: never log, copy or commit it.

## 4. Models - `pages/ModelsPage.qml`

Purpose: Models & Languages.

- Tabs: ASR / MT / TTS / language packs.
- Per-model card: name, status, size, languages, licence, actions
  (select / verify / delete), Selected vs Active lines.
- Install pipeline card (`ModelPipelineCard`): 10 stages driven by real engine
  download events, percentage/speed/ETA only when provided, pause/resume/
  cancel/retry, no-data state.
- Right column: model status and quick actions.

## 5. Settings - `pages/SettingsPage.qml`

Purpose: everything configurable. Sections include general, translation and
models, controls/hotkeys, devices (mic / output / monitor), cable and engine,
diagnostics (real CPU/RAM/VRAM/latency graphs from `systemStats` and engine
metrics), motion & sound (motion enabled, mode, speed, background effects, UI
sounds), hardware profile and component lifecycle. Left column scrolls; right
column holds devices/engine cards.

## 6. History - `pages/HistoryPage.qml`

Purpose: past phrases in both directions with time, actions (copy, replay,
export) and a summary. Data comes from `historyModel`; the list is virtualised
for large histories.

## 7. Phrases - `pages/PhrasesPage.qml`

Purpose: phrase bank. Cards with selection, speak and copy; add form
(Spanish/Russian text); the list is backed by the Python phrase storage
(`refreshPhrases`), not a QML-local copy.

## Overlays

- `SetupWizard.qml` - first-run setup; covers everything until
  `setup_done`. It must never be restyled into something that can be skipped
  accidentally.
- `DiscordHelpWindow.qml` - help window opened from Home.
- `StartupVeil.qml` - start veil showing real subsystem states; it waits for
  nothing heavy and fades on click.

## Responsive rules

- 1120×720 minimum: sidebar stays usable, pages scroll, no text overlaps.
- 1280×840: the acceptance reference.
- 1600×960: the design target.
- Scale factors 1.25/1.5/2.0 are tested offscreen; layouts use anchors and
  implicit sizes, not absolute pixel positions.

## Screenshot acceptance

For each of the seven sections, capture at 1280×840 and 1600×960 in Full and
Reduced modes via `python tests/qml_motion_shots.py`; store under
`01-ПРОЕКТ/shots/ui-motion/` and name the files in the report. A screenshot is
evidence of layout, not of aesthetics; human judgement stays `UNVERIFIED`
until the owner reviews it.
