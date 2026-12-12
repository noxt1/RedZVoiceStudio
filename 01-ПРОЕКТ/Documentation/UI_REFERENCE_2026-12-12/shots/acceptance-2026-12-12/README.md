# UI acceptance evidence - 2026-12-12

Offscreen frames from the dev tree after `f8a64e0` (no build). The owner's visual
acceptance is not replaced by these images.

## Before / after - seven tabs (1600x900, Full motion)

- **Before:** `../liquid-glass/scale-100/1600x900_full_<tab>.png` (rendered at `f8a64e0`).
- **After:** `after_1600x900_full_<tab>.png` (this folder, post contrast/readability fixes).
- **Side by side:** `compare_<tab>.png` - left half before, right half after.
- `<tab>` = home, live, voices, models, settings, history, phrases.

The after set differs by the readability tokens (`textMuted`, `textFaint`) and the
Model Store line (11 px, `textMuted`). Layout was not changed.

## Recording - main animation scenarios

`recording/` contains a frame series per scenario (real screen video was not
produced: no live GUI capture tool exists without a build):

| Scenario | Files | What it shows |
|---|---|---|
| Section transition | `nav_transition_strip.png`, `nav_transition.gif` | page slide + fade home -> settings |
| Slider gesture | `slider_drag_strip.png`, `slider_drag.gif` | hover, press, drag, release |
| Motion modes | `motion_modes_strip.png`, `motion_modes.gif` | Full -> Reduced -> Off, background stops |

Strips are every frame in one row; GIFs are the same frames at 120 ms.

## Machine-verifiable results

See `01-ПРОЕКТ/Documentation/TEST_RESULTS.md` §13 and
`OPEN_ISSUES.md` (UI-P2-01…17). Limits: offscreen only, no GPU display, no audio
hardware, no human eyes; motion *feel* and 200 % layout quality stay human-verifiable.
