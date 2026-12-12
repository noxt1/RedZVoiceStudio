# Performance budget - Auraloom UI

Target: a 60 fps window on integrated graphics, no hung UI, low idle GPU.
Numbers marked (measured) come from the Stage 6.1 integration report; the rest
are budgets to verify, not claims.

## 1. Frame budget

| Item | Budget |
|---|---|
| Frame time at 60 fps | 16.6 ms |
| QML binding/JS per frame | < 2 ms |
| Page switch perceived latency | < 200 ms |
| Offscreen full render (7 tabs × modes) | must finish, no hang |
| Idle in Reduced/off mode | no running timers for decoration |

## 2. Rendering rules

- One `MultiEffect` blur source per screen at most, small and static.
- `Glow` only on the active control; in Reduced/off it is not visible.
- Prefer gradient + border + opacity over blur.
- Avoid full-screen translucent overlays stacked over each other (overdraw).
- `clip: true` only where needed; it costs a stencil/scissor per item.
- `layer.enabled` only on the few items that need it (glow source), never on
  lists or pages.
- Images/icons: SVG at the display size, no huge PNGs scaled down.

## 3. Animation and timers

- Looping animations (`NumberAnimation on ...`, `Timer`) must have
  `running: Motion.backgroundOn` (background) or be stopped when
  `Motion.enabled` is false (foreground).
- No `Timer` with a 16 ms interval to drive logic; use property bindings or
  `Behavior`.
- No animation on a property that triggers layout of many children.
- A list delegate must not create a `Behavior`/`Timer`/`MultiEffect` per item.
- Do not recreate delegates on every data tick: use stable models and update
  properties.

## 4. Data and models

- Waveforms/sparklines keep at most 60 samples (see `SettingsPage` history
  arrays); drop the oldest, do not grow forever.
- History lists are virtualised (`ListView`), never a `Column` of thousands of
  delegates.
- Level updates are coalesced: a 30-60 Hz signal is enough; do not repaint on
  every audio callback.
- Engine catalog refreshes are event-driven, not polling loops.

## 5. Memory

- No QML object churn in bindings (creating objects/arrays inside a
  per-frame binding is forbidden).
- Pages load through the Loader; do not keep all seven pages plus diagnostics
  graphs alive when hidden if the Loader already destroys them.
- Large strings (logs, transcripts) are truncated in the UI, not held whole in
  a `Text` element.

## 6. Measurement

Run from `01-ПРОЕКТ`:

```bat
python app\qtapp\diag_qml.py
python tests\qml_motion_shots.py
python -m unittest discover -s tests -q
```

- `qmlprofiler` (Qt tool) may be used for a real hotspot trace; the
  `qt-qml-profiler` skill parses the `.qtd` trace.
- Offscreen render timing is a smoke signal, not a real GPU benchmark. Perceived
  smoothness on the owner's hardware stays `UNVERIFIED` until measured there.
- Report: resolution, scale factor, mode, what was measured and the result.
  Never write "PASS" for a run that did not happen.

## 7. Definition of a performance regression

A change regresses performance if it adds a per-frame binding, a per-delegate
effect, an always-running timer, or increases page-switch time visibly without
a measured justification. Profiling is a separate step after the feature is
accepted - not a substitute for the correctness tests.
