# UI reference implementation guide

How to implement the 2026-12 reference look in the existing PySide6/QML design
system. This guide is documentation only: no QML page or component was edited in
this stream. The QML Engineer implements it later on top of
`ui/design-system-2026-12-12`.

- Repository: `RedZVoiceStudio` worktree `B:\Auraloom-Wave-UI\design`
- Branch: `ui/design-system-2026-12-12`, base `2e292a8`
- Date: 2026-12-12
- Token file: [`ui_design_tokens.json`](ui_design_tokens.json)
- Screen mapping: [`UI_REFERENCE_MAPPING.md`](UI_REFERENCE_MAPPING.md)

## 1. Reference sources

These three PNGs are the owner-approved, mandatory visual references:

1. `C:\Users\cyril\Downloads\a_sleek_dark_modern_ui_mockup_of_the_auraloom_de.png`
   (1536x1024, SHA-256 `350456491ca9143736e4e1793832fa4d151e5657ee316ad9ea473c6eddad8dc3`)
2. `C:\Users\cyril\Downloads\a_dark_glossy_modern_app_ui_mockup_collage_for.png`
   (1536x1024, SHA-256 `9cde53029fe1a2e9eecc8077e59c0eaf1063aa11cb711ea8d18c28d254e79368`)
3. `C:\Users\cyril\Downloads\a_sleek_dark_futuristic_desktop_app_ui_montage_for.png`
   (1536x1024, SHA-256 `1ba38b42fbf9b682f99f2c04e3939e544bffe8cc88c61352ca2e71af8482eb5e`)

The originals are not moved or deleted. The exact paths and hashes are also in
the token file metadata.

The owner's current Auraloom screenshots were found in:

- `B:\Auraloom-Preview-UI-2026-12-12\shots\1600x960\` and `1366x768\`
- `B:\Auraloom-UI-Motion\01-ПРОЕКТ\shots\ui-motion\`
- `01-ПРОЕКТ\shots\ui-motion\` and `01-ПРОЕКТ\shots\rc3\` in the main tree

Caveat: the seven main 1600x960 page shots measured an identical palette and
edge density, which is consistent with a startup/setup overlay being captured
instead of each page. They were therefore not used as per-page visual evidence.

## 2. Verified environment

- Python 3.14.7, PySide6 **6.12.0**, Qt **6.12** (matches
  `01-ПРОЕКТ/requirements-app.txt`).
- QML modules present in the installed PySide6: `QtQuick` (incl. `Window`,
  `Shapes`), `QtQuick.Controls` with Basic/Fusion/FluentWinUI3/Material/
  Universal/Imagine/Native/Windows styles, `QtQuick.Effects`,
  `QtQuick.Layouts`, `QtQuick.Dialogs`, `QtQuick.Particles`, `QtMultimedia`,
  `Qt5Compat.GraphicalEffects`, `QtCharts`.
- The design system already uses `QtQuick.Effects` (`Glow.qml` → `MultiEffect`),
  so no new module dependency is required for the reference look.

## 3. Authority and file ownership

`Auraloom/Theme.qml` stays the single source of truth for colour, type,
spacing, radii and timings. `Auraloom/Motion.qml` stays the single source of
truth for motion. Rules:

1. Add the new tokens to `Theme.qml` / `Motion.qml`; do not create per-page
   palettes or a second theme singleton.
2. Pages and components read tokens; they never hardcode hex values.
3. Keep the existing public token names (`Theme.bg`, `Theme.accent`,
   `Theme.surface0`…) so current pages keep working while they are migrated.
4. One coherent set: the same accent, surface ladder and text ladder on all
   seven tabs.

Suggested additive shape (illustrative, **not applied**):

```qml
// Auraloom/Theme.qml - additions only
readonly property color accentBlue:   "#4F6BF0"   // primary
readonly property color accentMint:   "#28C67C"   // audio / success
readonly property color accentCyan:   "#52DAFE"   // audio in
readonly property color textFaint:    "#4A5472"
readonly property color borderGlass:  "#24FFFFFF" // 14% white top edge

readonly property color surfaceGlass: "#101830"   // level 3
readonly property real glassOpacity:   0.85
```

Then `qmldir` needs no change because `Theme` is already a singleton.

## 4. Colour system

Measured palette (see token file for provenance):

| Role | Token | Hex | Notes |
|---|---|---|---|
| Canvas | `surface.canvas` | `#060A18` | dark 40% median was `#080D20`; slightly deepened |
| Ambient glow | `surface.canvasGlow` | `#0B1230` | blue ambient in the mockups |
| Sidebar/status | `surface.sidebar` | `#080D1F` | |
| Panel | `surface0` | `#0B1126` | luminance ~17 |
| Glass card | `surface1` | `#101830` | luminance ~24 |
| Raised | `surface2` | `#16203E` | |
| Active | `surface3` | `#1D2A4E` | |
| Hover/pressed | `surfaceHover` / `surfaceActive` | `#24345C` / `#2C3F6E` | |
| Border | `border` | `#1E2A4A` | |
| Border strong | `borderStrong` | `#2C3D63` | |
| Text primary | `textPrimary` | `#E8ECFA` | measured band 232-256 |
| Text secondary | `textSecondary` | `#AAB2D0` | measured band 176-208 |
| Text muted | `textMuted` | `#737D9C` | measured bands 112-176 |
| Text faint | `textFaint` | `#4A5472` | measured band 80-112 |
| Accent blue | `accentBlue` | `#4F6BF0` | 90 %+ of all chromatic pixels |
| Accent purple | `accentPurple` | `#8B54EF` | ~1-2 % |
| Accent cyan | `accentCyan` | `#52DAFE` | audio-in, ~0.6-2 % |
| Accent mint | `accentMint` | `#28C67C` | audio-out/green, ~1-3 % |
| Success | `success` | `#2AC45A` | measured green |
| Warning | `warning` | `#F09628` | measured amber |
| Danger | `danger` | `#E06B5A` | derived from the red family; low confidence |

Hue-family share of chromatic pixels (all three references): blue ≈ 98 % of
"coloured" pixels, green ≈ 2-3 %, purple ≈ 1-2 %, cyan/turquoise ≈ 1-2 %,
amber < 1 %. The design is therefore **blue-dominant**, not violet-dominant:
keep purple for secondary emphasis and cyan/mint for audio only.

Contrast checks (WCAG, computed): primary text 16.7:1 on canvas and 15.9:1 on
`surface0`; secondary 8.9:1; muted 4.58:1 on `surface0` (4.3:1 on `surface1` -
use muted only for non-essential metadata there); `accentBright` 6.65:1;
cyan 12.0:1; mint 8.9:1. `accent` is 4.41:1 - fine for large text and UI
strokes, use `accentBright` for small accent text.

### Surface rules

- Window/background: level 0 with the `appBackground` gradient.
- Sidebar and status bar: level 1, no shadow, 1 px right/top border.
- Static panels: level 2, 1 px `border`.
- Glass cards: level 3 gradient (`card`) with 1 px border and a 14 % white
  top highlight.
- Raised/hover/pressed: levels 4-7; never more than one level jump on hover.

## 5. Glass recipe

Reuse `Card.qml`: vertical gradient `#101830 → #0B1126`, `radius 16`, 1 px
`#1E2A4A`, plus the existing 1 px top highlight gradient
(`transparent → #24FFFFFF → transparent`). This reproduces the reference
"glossy dark glass" without a real backdrop blur.

If a blurred panel is needed, use `Glow.qml`'s `MultiEffect` pattern and gate it
on `Motion.glowOn`. Never create one `MultiEffect` per list delegate - the
current code already documents this GPU cost in `main.qml` and `Glow.qml`.

## 6. Typography

Keep the existing 7-step scale (Segoe UI Variable Display/Text, Cascadia Mono).
It maps cleanly onto the measured OCR line heights at 1536x1024:

- p50 11 px → `tiny` (11 logical / 14.7 px)
- p90 14 px → `body` (14 / 18.8 px)
- p99 22 px → `title` (24 / 32.2 px)
- max 38 px → `display` (34 / 45.6 px)

Rules: headings use `fontFamilyBrand` + semibold; body uses `fontFamilyText`;
numbers, hashes, versions and stage notes use `fontFamilyMono`. Section labels
stay uppercase with 1.4 px letter spacing. Never set `pixelSize` to a literal.

## 7. Layout

Measured relative anchors (1536x1024 references):

- Sidebar edge candidate: **x ≈ 0.130** of window width (2 of 3 images);
  nav text column x ≈ 0.044-0.048.
- Current app sidebar: 0.1475 (236 px at 1600). Target token: **208 px**
  preferred, range 196-224.
- Nav starts at y ≈ 0.108 and ends at y ≈ 0.344; item pitch ≈ 0.038 of height
  (37-41 px at 1024). Use item height 36 + 4 spacing (≈ 0.042 at 960) as a
  practical compromise between the reference density and a 960-high window.
- Page title top ≈ 0.031 of height; hero heading cap height ≈ 0.025.
- Content left anchor ≈ 0.124; right column ≈ 0.445-0.479 in reference 1.
- Status bar ≈ bottom 3.75 % (36 px at 960).
- Collages split at 0.5 width; a 2-column page grid is the dominant composition.
- Content density: Canny edge fraction 0.056-0.115 per screen panel - dense but
  card-structured; avoid large empty regions.

Responsive rules already in the pages stay: `compact = width < 1180`,
`narrow = width < 980`, minimum window 1120x720.

## 8. Motion

Use `Motion.dur()`, `Motion.reveal()`, `Motion.ambient()` only. Reference
timings: fast 110, base 180, slow 280, reveal 420 ms; page fade 180 ms + 16 px
slide in 280 ms; nav indicator 180 ms; ambient drift 9000 ms; indeterminate
progress 1100 ms. Motion modes Full/Balanced/Reduced and 50-200 % speed are
already implemented - do not bypass them. Static references cannot prove
motion; these are retained from the existing system.

## 9. Component guidance

- `AppButton`: blue fill (`accentFill #5E78FF`) with dark ink (5.31:1); flat
  variant uses 1.2 px `borderStrong`; glow only when `Motion.glowOn`.
- `StatusPill`: keep dot + text; map states to success/warning/danger/cyan;
  pill height 26 (22 in dense rows).
- `AppTabs`: active tab `surface3` fill + `borderFocus` 1.5 px (already);
  align the tab height to 44.
- `SideNav` / `main.qml` sidebar: 208 px preferred; 36 px items; active pill
  keeps the blue gradient (`navActive`) and a 20 px icon.
- `HeroBanner`: height 96 (80 compact), display type, `accent` wave on the
  right, status pill right-aligned.
- `MicOrb` / `WaveBars`: cyan→mint `audio` gradient; level-driven only, no
  decorative floor (already a project rule).
- `ModelPipelineCard`: stage dots success/cyan/danger; progress bar uses the
  `accent` gradient; keep the honest "no data" state.
- `StartupVeil`: keep the centered logo + live status rows; background uses
  `appBackground`; halo opacity 0.14-0.35.
- `StatusBar`: 36 px, level-1 surface, 1 px top border, mono version left,
  centered state, right audio route.

## 10. Do / don't

Do:

- Reuse `Card`, `Panel`, `AppCard`, `Glow`, `MotionReveal` and the token names.
- Keep one accent ramp: blue primary, purple secondary, cyan/mint audio.
- Gate every blur/glow/animation on `Motion` and keep timers stopped in
  Reduced/off.
- Validate with `qmllint`, offscreen screenshots (`tests/qml_motion_shots.py`)
  and the 1366x768 / 1600x960 sizes.

Don't:

- Don't add a second theme singleton or per-page hex values.
- Don't introduce a violet-dominant palette: the references are blue-dominant.
- Don't use real backdrop blur for every card.
- Don't change the engine/IPC contracts or page logic while restyling.
- Don't claim visual fidelity without a human comparing screenshots to the
  references.

## 11. Validation and acceptance

1. `qmllint` on the QML tree: 0 errors.
2. Offscreen render at 1366x768 and 1600x960, all seven tabs, Full and Reduced
   motion; compare with the token palette (dominant hexes within a small
   tolerance).
3. Contrast checks from `color.contrast_verified` for the changed text pairs.
4. Human review of the screenshots against the three references - this is the
   only way to close visual fidelity, and it remains **UNVERIFIED** until the
   owner looks.

Known limitations: the references are 3:2 mockup boards (not full app
screenshots), some are AI-generated and may contain artefacts; exact radii,
motion and per-element geometry cannot be extracted from static images.
