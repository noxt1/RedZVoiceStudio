# Liquid Glass optical refinement (2026-12-13)

- Branch: `integration/ui-final-2026-12-12`, base/HEAD at start `b68c661`.
- Worktree: single canonical `C:\Users\cyril\Downloads\123\Auraloom`.
- Scope: material lab only (`GlassSurface`, `GlassBackdropSource`,
  `liquidglass.frag`, `LiquidGlassLab`). The seven user screens, audio path,
  ASR/MT/TTS are not changed; the material is not spread to other screens.
- Status: **READY FOR OWNER VISUAL ACCEPTANCE** (not accepted).

## 1. Baseline (b68c661), recorded before the change

| Surface | tint | refraction px | edge | specular | blur |
|---|---|---|---|---|---|
| nav | 0.36 | 4 | 0.75 | 0.60 | 13-tap, spread `mix(5,12,quality)` |
| panel | 0.33 | 3 | 0.65 | 0.55 | same |
| control | 0.30 | 2 | 0.55 | 0.45 | same |
| popover | 0.46 | 7 | 0.95 | 0.85 | same |

- One shared scene capture at **half logical resolution** (`textureScale 0.5`).
- Per-panel 13-tap blur in the fragment shader; the matte was the blur plus a
  luminance-aware tint (`tintAmt = tintStrength * mix(1.0, 0.55, smoothstep(...))`)
  and fixed saturation 1.05.
- Radial edge offset `nrm * refraction * exp(-inside/(radius*0.45))`, fixed
  chromatic fringe 0.45 at the rim.
- Motion modes: Full live capture, Balanced 20 Hz, Reduced static + quality
  0.35 + refraction 0.25x + no chromatic fringe, Off = fallback rectangle.
- Measured baseline today (same harness): 2.5 ms (100 %), 4.6 ms (200 %);
  historical evidence in `shots/liquid-glass-lab`: 2.5 / 6.5 ms.

## 2. V2 archive reviewed

`C:\Users\cyril\Downloads\auraloom_liquid_glass_competitor_v2.zip` (extracted
next to it). Read `GlassSurface.qml`, `Main.qml`, `shaders/liquid_glass_v2.frag`,
`THIRD_PARTY_NOTICES.md`, `README.md`.

Adopted: the **separation of the sharp and the frosted backdrop** - one shared
scene capture for refraction/detail/dispersion, a second pre-filtered branch
from the same capture for the matte, both sampled by every surface; and the
bounded SDF-bevel + Snell displacement. Not adopted: replacing the current
material (V2 has no Auraloom tint, light edge, dark rim, depth shadow or
material hierarchy), and its full-resolution capture without a DPR policy.
V2 is an independent prototype; its optical model is adapted from
`smirki/glasswork` (MIT). Attribution is kept in
`Documentation/LEGAL/THIRD_PARTY_NOTICES.md`.

## 3. Implementation

### GlassBackdropSource.qml

- `capture`: one shared sharp scene capture, `textureScale: 1.0`
  (was 0.5). `sourceRect` still allows a small area capture for the popover.
- `frostCapture`: a second `ShaderEffectSource` of a `MultiEffect` blur fed by
  the SAME `capture` (no second scene capture), at `frostScale: 0.5`.
  One shared blur pass for the whole UI instead of a blur kernel per panel.
- `captureTexture` / `frostTexture` are handed to every `GlassSurface`.
- Update policy unchanged: Full live while content moves, Balanced 20 Hz,
  Reduced/Off static; `scheduleUpdate` for both textures.

### liquidglass.frag

- Two samplers: `backdrop` (sharp) and `frostBackdrop` (matte).
- Sharp path: SDF bevel normal + bounded Snell displacement
  (`refract` with `1/refractiveIndex`, capped at `bevelWidth*1.2`);
  chromatic dispersion proportional to displacement, only when quality > 0.5.
- Matte: `scene = mix(sharp, frost, frostAmount)` before the existing colour
  composition. The frost branch never changes tint or alpha.
- Preserved composition order: tint (luminance-aware) -> saturation ->
  hover/press -> specular sheen -> pressed shade -> light edge -> dark rim ->
  focus ring -> depth shadow -> premultiplied alpha.
- New independent uniforms: `frostAmount`, `refractiveIndex`, `dispersion`,
  `rimWidth`, `keyLight`, `ambientLight`, `saturation`, `bevelWidth`
  (plus existing `tintStrength`, `refraction`, `edgeLight`, `specular`,
  `quality`, `blurScale`, `shadowStrength`).
- `backdropOrigin` fixed: it was taken from the ShaderEffect (which extends
  28 px beyond the surface for the shadow) instead of the surface itself,
  so the backdrop was sampled 28 px off. Now `root.mapToItem(...)`. This is a
  correctness fix, not a look change.

### GlassSurface.qml

Material defaults (per material, before presets): tint 0.09-0.16,
frost 0.10-0.20, refract 1.0, IOR 1.5, dispersion 0.28, rimWidth 1.0,
key 1.0, ambient 0.35, saturation 1.08, bevel 10-18 px.
`tintStrength` was renamed `tintOpacity` and `refraction` `refractStrength`;
`blurScale` stays as the legacy matte multiplier (0 = sharp only).

## 4. Presets tested and justification

Lab values (`materialPreset`):

| Preset | frost | tint | refract | dispersion |
|---|---|---|---|---|
| Clear | 0.03 | 0.05 | 1.05 | 0.18 |
| Regular | 0.14 | 0.10 | 1.00 | 0.28 |
| Frosted | 0.32 | 0.14 | 0.95 | 0.22 |

Measured on the content-free probe (same frozen scene):
detail **29.92 / 26.23 / 21.16**, luma **54.5 / 54.3 / 54.1**, channel std
**44.2 / 41.0 / 36.9**.

- Increasing frost removes detail monotonically, while luminance stays flat
  (<= 0.4 change) and 83 % of the colour structure remains at Frosted: the
  matte branch does not become an opaque coloured rectangle.
- Clear keeps the largest amount of content; Regular is the default balance;
  Frosted is the maximum matte that still preserves background colour.
- Refraction stays near 1.0 in all three; dispersion drops at the extremes
  (Clear: keep the centre clean; Frosted: the matte hides the fringe).

## 5. Refraction diagnostic

`qml/lab/DiagnosticBackdrop.qml`: thin vertical/horizontal lines, diagonal
grid, contrast colour bars, small text, waveform and a non-periodic resolution
wedge under the probe. `refractionEnabled` gives the A/B frame.

Measured (frozen scene, same capture, 100 %, diagnostic on):

| Zone | Result |
|---|---|
| Centre (nav) | mean abs diff **0.0**, detail unchanged 29.74 -> 29.74 |
| Edge band (nav, 18 px) | mean abs diff **2.363** (visible optical change) |
| Outside glass A (1120,300) | **0.0** |
| Outside glass B (520,560) | **0.0** |

Screenshots: `01_diag_refraction_on.png` / `02_diag_refraction_off.png`.

The exact edge shift in px is **UNVERIFIED**: the frozen `ShaderEffectSource`
cannot be re-armed in this non-interactive session, so the non-periodic target
inside the capture could not be guaranteed current for a block-matching
number. The zone metrics above do not depend on that.

## 6. Content readability and material preservation

Same scene, window, scale and positions; baseline vs new (100 %,
`01_default_full.png`):

| Region | Baseline detail / luma | New detail / luma |
|---|---|---|
| nav | 7.51 / 83.3 | **11.71** (+56 %) / 89.8 |
| top bar | 13.40 / 68.5 | **19.79** (+48 %) / 70.0 |
| probe (empty glass) | 2.96 / 49.3 | **10.03** / 50.5 |
| popover | 6.73 / 58.3 | **10.50** (+56 %) / 70.9 |
| main card (no glass) | 8.57 / 28.6 | 8.56 / 28.6 |
| right cards (no glass) | 8.97 / 24.3 | 8.97 / 24.3 |

Non-glass regions are unchanged, so the difference is confined to the
material. Readability retention on the probe: scene detail 22.74 vs glass
detail 26.23 (ratio 1.15; the surface does not attenuate the content in that
area at Regular).

## 7. Reduced / Off

Exact mode behaviour (code + measured properties):

| Mode | Capture | quality | refraction | dispersion | edge/glow | tint/frost |
|---|---|---|---|---|---|---|
| Full | live while content moves | 1.0 | 1.0 | on | on | unchanged |
| Balanced | 20 Hz | 0.7 | 1.0 | on (q>0.5) | on | unchanged |
| Reduced | static frame | 0.35 | **0.25** | off | dimmed (`glowOn` false) | **unchanged** |
| Off | off | 0.0 | not drawn | - | fallback | fallback |

Measured `tintOpacity` = 0.10 and `frostAmount` = 0.14 in Full, Balanced and
Reduced (identical), `quality` 1.0/0.7/0.35, refraction uniform 1.0/1.0/0.25,
Off `shaderActive: false`. Reduced therefore reduces motion cost/intensity and
never increases tint, frost or opacity. The owner's screenshot with Reduced
selected is consistent with this: the material stays, only the optical motion
work is reduced.

Screenshots: `04_mode_full.png`, `04_mode_balanced.png`, `04_mode_reduced.png`,
`04_mode_off.png`.

## 8. Performance

Method (same as the baseline harness): synchronous window render via
`grabWindow`, 5 warmups + 30 samples, `QSG_RENDER_LOOP=basic`, D3D11,
1600x900 window; 200 % is clamped by the 2560x1440 screen to a 1282x720
logical window, as in the baseline evidence.

| Scale | Scenario | Full p50/p95 | Balanced p50/p95 |
|---|---|---|---|
| 100 % | none | 1.90 / 3.64 ms | 1.97 / 3.41 ms |
| 100 % | one | 1.93 / 3.53 ms | 2.70 / 3.40 ms |
| 100 % | all | 1.93 / 3.12 ms | 2.73 / 3.52 ms |
| 200 % | none | 5.96 / 6.76 ms | 6.15 / 7.32 ms |
| 200 % | one | 6.06 / 6.45 ms | 6.10 / 7.86 ms |
| 200 % | all | 5.97 / 6.88 ms | 5.91 / 6.55 ms |

- Baseline today: 2.5 ms (100 %) and 4.6 ms (200 %) in the standard shot run;
  historical evidence 2.5 / 6.5 ms. The new standard run gives 2.1 / 4.5 ms.
- The differences between none/one/all and Full/Balanced are within the noise
  of this grab-based method (e.g. 200 % `all_balanced` is lower than
  `none_balanced`). **No "no regression" claim**: the p50 ranges overlap the
  baseline and the single-run differences are not significant.
- Texture resolutions: 100 % sharp **1600x900**, frost 800x450, popover sharp
  442x570, popover frost 221x285. 200 % sharp **1282x720**, frost 641x360
  (explicit `textureSize` is in physical pixels and is not DPR-multiplied by
  Qt; the window is clamped). A DPR-aware higher capture is possible
  (`textureScale 2.0`) but not enabled - quality/price trade-off UNVERIFIED.
- Render targets: **4 persistent offscreen colour targets** (2 captures x
  sharp+frost) + transient MultiEffect blur targets (ESTIMATED 2) + the window
  backbuffer.
- GPU memory estimate (RGBA8, ESTIMATED): persistent 100 % ≈ 8.1 MiB
  (5.5 + 1.4 + 0.9 + 0.2); 200 % ≈ 5.6 MiB (3.5 + 0.9 + 0.9 + 0.2) because the
  clamped window is smaller; plus transient blur ~2.7 MiB and the window
  backbuffer 5.5 MiB (100 %) / 14.1 MiB (200 %). Total lab ≈ 14-19 MiB
  (100 %) / 20-27 MiB (200 %), ESTIMATED.

## 9. Licensing

The SDF bevel / bounded Snell / shared sharp+frost idea is adapted from the V2
prototype, whose optical model ports `smirki/glasswork` (MIT, Copyright (c) 2026
smirki). The MIT notice is kept in `Documentation/LEGAL/THIRD_PARTY_NOTICES.md`
and the shader header. This is a Qt/QSB community-style implementation, not
Apple's original implementation or proprietary shader.

## 10. Checks run

- `tests/qml_glass_lab_shots.py`: PASS at 100 % and 200 % (17 frames each).
- `tests/qml_glass_optics_shots.py`: PASS (refraction, presets, modes,
  readability).
- `tests/qml_glass_perf.py`: 100 % and 200 % recorded.
- `python -m unittest discover -s tests -q`: **1623 tests, OK, 7 skipped**.
- `python -m compileall -q app tools tests`: exit 0.
- `pyside6-qmllint` on the four changed/added QML files: 0 errors, warnings
  only (pre-existing unqualified-access category).

## 11. Remaining UNVERIFIED

- Owner visual acceptance (required; this report is not acceptance).
- Exact edge displacement in px (frozen-capture limitation above).
- DPR-aware capture at `textureScale 2.0` on 200 % screens (cost/quality).
- Interactive-desktop behaviour of the ShaderEffectSource live-update
  limitation: this session is non-interactive.
- Real-hardware GPU profiling (Nsight/RenderDoc) and true frame-time under
  vsync; the numbers here are synchronous grab timings.

## 12. Evidence paths

`Documentation/UI_REFERENCE_2026-12-12/shots/liquid-glass-optics-2026-12-13/`:
`baseline/` (b68c661 re-run, local), `after/` (same harness, new material),
`optics/` (presets, modes, refraction A/B, readability + JSON),
`perf/` (p50/p95 JSON/TXT).
