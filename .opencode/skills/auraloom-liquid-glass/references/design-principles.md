# Design principles - Auraloom Liquid Glass

Source of truth: `01-ПРОЕКТ/app/qtapp/qml/Auraloom/Theme.qml`. Values below are
copied from it; if they disagree, the QML file wins and this document is
fixed.

## 1. One visual language

Auraloom is a dark, neon, glass UI: a deep blue-violet space with thin bright
edges and one brand gradient. Every screen must look like it belongs to the
same product as the sidebar and status bar.

Hierarchy, in order of visual weight:

1. Primary content (page title, hero control, main card).
2. Active state (nav indicator, focused control, live orb).
3. Supporting data (stats, badges, secondary cards).
4. Ambient decoration (background orb, waves) - always the quietest layer.

If a decorative element competes with content for attention, it is wrong.
Background effects are disabled in Reduced Motion and must never be the only
thing that tells the user something happened.

## 2. Tokens

### Surfaces

| Token | Value | Use |
|---|---|---|
| `bg` | `#050819` | window base |
| `bgGlow` | `#0B1030` | background gradient top |
| `sidebar` | `#070B22` | navigation rail |
| `surface0` | `#0B0F2A` | recessed panels |
| `surface1` | `#111739` | hover rows, inputs |
| `surface2` | `#161D48` | raised cards |
| `surface3` | `#1D2557` | highest surface |
| `surfaceHover` | `#242D66` | hover on raised |
| `surfaceActive` | `#2C3675` | pressed/selected |

### Borders and text

`border` `#252C55`, `borderStrong` `#333C6E`, `borderFocus` `#8B5CF6`.
`textPrimary` `#F2F5FF`, `textSecondary` `#AEB6DE`, `textMuted` `#7C86B4`,
`textOnAccent` `#06091C`.

### Semantic colours

`success` `#34D399`, `warning` `#FBBF24`, `danger` `#F87171`,
`incoming` `#38BDF8` (incoming translation), `outgoing` `#8B5CF6` (your voice).
Each has a `*Deep` companion for gradients and a `*Tile` companion for icon
tiles. Semantics are fixed: never use danger red for decoration or success
green for a neutral stat.

### Typography

- Families: `fontFamily` / `fontFamilyBrand` (Segoe UI Variable Display),
  `fontFamilyText` (Segoe UI Variable Text), `fontFamilyMono` (Cascadia Mono).
- Sizes (logical px): display 34, title 24, h1 19, h2 16, body 14, small 12,
  tiny 11. `*Px` variants multiply by 1.34 for QML `font.pixelSize`.
- Weights: 400 / 500 / 600 / 700.
- One page has one H1. Body text stays at 14; 11 is for badges and captions
  only. No text below `fontTiny`.

### Spacing and radii

Spacing scale: 4, 8, 12, 16, 24, 32, 48 (`spaceXXS` … `spaceXXL`).
Radii: window 20, card 16, inner 12, control 10, pill 999.

Rules: gaps between sibling blocks come from the scale; inner padding of a
card is 16-20; page margins are adaptive (`main.qml` uses
`clamp(12, width*0.012, 22)`). Do not invent 13, 18 or 26 px.

## 3. The glass recipe

A glass surface is a stack, from back to front:

1. Background: the window gradient is already behind everything. Do not paint
   an opaque rectangle behind a card.
2. Surface: vertical gradient `cardTop → cardBottom`, radius `radiusCard`.
3. Edge: 1 px `border`; a 1 px top highlight (white at 14 % alpha, fading to
   transparent at both ends) as in `Card.qml`.
4. Content: inside `padding`.
5. Glow (optional): `Glow {}` behind the element, only when `Motion.glowOn`.

Limits:

- At most two glass layers over the background (page card → inner panel).
- No live blur of moving content; `MultiEffect` blur is reserved for small
  static glow sources.
- Glass never reduces text contrast below readable: primary text on glass,
  secondary only for supporting labels.
- A glass card does not contain another full glass card of the same weight;
  use a flat `surface1` rectangle for inner sections.

## 4. Layout

- Window default 1600×960; minimum 1120×720. Design must work at 1280×840 too.
- Sidebar 200-236 px, status bar 38 px. Content is everything between.
- Pages scroll when needed (`Flickable`/`ScrollView`), they never clip
  controls at the minimum size.
- Align to the spacing scale, not to eyeballed offsets.
- Touch/mouse targets ≥ 32 px; primary actions ≥ 40 px tall.
- Empty states are designed, not blank: one line of explanation plus the action
  that fixes it.

## 5. Icons and imagery

- Icons are monochrome SVG from `qml/icons`, tinted with `Icon.color`; no
  emoji as UI icons.
- Logo art comes from `LogoMark.qml`; do not substitute random glyphs.
- Reference screenshots are never shipped or displayed in the product.

## 6. Do / do not

Do: reuse `Card`, `Panel`, `AppButton`, `PageHeader`, `SectionTitle`, `Glow`,
`MotionReveal`; bind to real state; test at both reference resolutions.

Do not: add a second accent colour; use pure black or pure white backgrounds;
animate everything just because it can; copy a reference pixel-for-pixel while
breaking the token system; introduce a component that duplicates an existing
one under a new name.
