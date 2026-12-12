# Motion specification - Auraloom

Implementation: `01-ПРОЕКТ/app/qtapp/qml/Auraloom/Motion.qml` (singleton),
`MotionReveal.qml`, and `Theme.motion*` tokens. All UI motion goes through
`Motion.dur()`, `Motion.ambient()` or `Motion.reveal()`; a hardcoded duration
is a bug.

## 1. Modes and settings

| Mode | Factor | Background effects | Glow |
|---|---|---|---|
| `full` | 1.0 | on if `background_effects` is on | on |
| `balanced` | 1.0 | off | on |
| `reduced` | 0.55 | off | off |
| animations disabled | 0 (duration) | off | off |

Speed 50-200 % multiplies every duration (100 = normal). "Auto" is resolved by
`recommend_motion_mode` in `app_state.py` from CPU cores and RAM - the QML never
guesses.

Rules:

- `Motion.enabled == false` means no transition at all: elements are simply
  in their final state. Never leave an element invisible because a reveal
  animation has zero duration - use `Motion.reveal()` semantics (minimum 1 ms
  when enabled, instant final state when not).
- Reduced Motion is not "slightly less". It removes background loops and glow
  entirely, shortens transitions, and keeps every function reachable.
- Respect the user's setting; do not override it from a page.

## 2. Duration scale

| Token | Base | Use |
|---|---|---|
| `motionFast` | 110 ms | hover, press, colour changes, toggles |
| `motionBase` | 180 ms | page fade, standard state changes |
| `motionSlow` | 280 ms | page slide, larger movements |
| `motionReveal` | 420 ms | entrance of a card/section |

`Motion.dur(180)` at speed 150 in Reduced = `180 * 0.55 * 1.5 ≈ 149 ms`.

Easing:

- `OutCubic` - entrances, movement, page transitions, nav indicator.
- `InOutCubic` - looping ambient motion.
- `OutBack` - only small "pop" feedback (badge, checkmark); never full pages.

## 3. Foreground motion

Foreground animation communicates a real event. Triggers must be user input or
an engine signal:

| Element | Trigger | Motion |
|---|---|---|
| Page switch | `window.section` change | fade 0→1 + 16 px slide in nav direction (`enterPage()`), `motionBase`/`motionSlow` |
| Nav indicator | active index change | `Behavior on y`, `motionBase`, `OutCubic` |
| Hover | `MouseArea` entered | colour, `motionFast` |
| Press | mouse/keys | small scale or `pressBoost` decay (620 ms), `OutCubic` |
| Reveal | page/component shown | `MotionReveal`: opacity + 10 px shift + 0.995 scale |
| Status change | `appState.engineState` / `liveEngine.ttsState` | colour/opacity transition, `motionFast` |
| Model pipeline | real download events | staged progress, no fake interpolation |
| Orb / wave | `levelChanged`, `peerLevel` | amplitude from the real level only |

Do not animate a value that is not measured. Do not add an infinite foreground
animation; foreground motion ends.

## 4. Background motion

Background effects live behind content and are pure decoration:

- Ambient orb: slow vertical drift (-300 → -270 px over 9 s, `InOutSine`),
  `running: Motion.backgroundOn`.
- `NeonWave` in the sidebar and behind the page: `animated:
  Motion.backgroundOn`.
- Any looping decorative timer must be stopped (`running: false`) in Reduced,
  when animations are off, and when the window is not visible if practical.

Background motion never changes opacity/colour in response to data, never sits
in front of content, and never runs at full rate when nothing can be seen.

## 5. Choreography

- Page enter: fade and slide start together; content settles first, background
  does not re-animate on every navigation.
- Stagger only within one group (e.g. list cards) and only with small delays
  sourced from a constant - not per item timers.
- One primary movement per interaction. A button that scales, glows, slides and
  changes colour at once is noise.
- Exit animations are shorter than entrances; prefer immediate replacement for
  pages (the loader is synchronous).

## 6. Performance rules

- No `NumberAnimation` on a property that forces layout of a large subtree
  each frame; animate `opacity`, `x/y` transform, `scale`, `color`.
- `Behavior` on a property that also changes from a binding can create a
  binding loop - test it.
- `Glow` visible only when `Motion.glowOn` and only on the active element.
- Do not restart an animation from `onValueChanged` of the same property it
  animates.
- After motion changes, run the offscreen render in all modes:
  `python tests/qml_motion_shots.py`.

## 7. Acceptance

- Full, Reduced and animations-off render all seven sections without errors.
- Every animation still has a visible final state with animations off.
- Background elements are absent (not merely transparent) in Reduced.
- `qmllint` clean; no new Qt warnings about binding loops in the run log.
- Screenshots at 1280×840 and 1600×960 in the report.
