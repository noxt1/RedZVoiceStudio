# Independent review - UI remediation wave (O1-O6), 2026-12-12

- **Reviewer:** independent subagent (O9), not the author of the wave.
- **Repository:** `C:\Users\cyril\Downloads\123\Auraloom`
- **Branch:** `integration/ui-final-2026-12-12`
- **Range:** `41c56e3..e6e7013` - **HEAD verified** with `git rev-parse HEAD` = `e6e7013`.
- **Commits in range:** `b092cc9` (O4/O5), `4b25851` (Liquid Glass O1/O2, O3), `ce17769` (O6),
  `967158e` (test harness/review fixes), `994162c` (state docs), `e6e7013` (handoff).
- **Working tree:** dirty with owner/agent edits outside this range (`.opencode/*`, `AGENTS.md`,
  `README.md`, `AI_HANDOFF.md`, `AKB - Index.md`, vault decisions). They were **not touched** and
  are not part of this review.
- **Verdict:** **PASS WITH CONDITIONS** - no P0/P1; O4 and O5 are independently verified. Conditions:
  owner visual acceptance of O1-O3, owner check of O6, and the P2 items below recorded in
  `OPEN_ISSUES.md`.

This review does not trust the author's report. Every claim below is either read from the code at
`e6e7013`, produced by a test I ran myself, or marked `NOT VERIFIED`.

## 1. What I ran

| Check | Command | Result |
|---|---|---|
| HEAD | `git rev-parse HEAD` | `e6e7013` - matches the requested range end |
| QML interaction suite (author's) | `python -m unittest tests.test_qml_interactions -v` | **24 tests OK**, exit 0, 8.1 s (run twice) |
| Full unit suite | `python -m unittest discover -s tests -q` | **1620 tests, OK (skipped=6)**, 87.4 s |
| `qmllint` whole QML tree | `qmllint -I app/qtapp/qml` over 54 files | **0 errors**, 789 warnings (all `unqualified`) |
| Render matrix | `python tests/qml_liquid_glass_shots.py --all-scales --out <temp>` | **126/126 frames PASS** |
| Slider probe (mine) | `run_probe.py` in a temp dir | **16/16 checks** |
| Navigation/profile probe (mine) | `run_nav_probe.py` | **0 failures** |
| Motion-mode probe (mine) | `run_motion_probe.py` | **0 failures** |

My probes live in a temp directory outside the repository (`%TEMP%\opencode\o9-probe`); no product
file was changed by this review.

## 2. Findings by severity

### P0 - none

### P1 - none

No functional regression, binding break, crash, duplicate page or stuck state was found in the
changed code.

### P2 - minor / polish / documented (all non-blocking)

| ID | Area | Finding | Evidence |
|---|---|---|---|
| O9-01 | Slider | Pressing at the position that equals the current value still emits `moved()` once. The consumer then sends a redundant engine command (`setVolume`/`setMonitorGain`); the settings write is now suppressed by the new early return. My probe measured exactly 1 redundant emit. | `AppSlider.qml:156-161`, `app_state.py:1243-1266`, `1353-1375` |
| O9-02 | Performance | Each changed slider value during a drag does a full settings save: `_atomic_write_json` with `fsync` + `os.replace`, measured **1.13 ms/write** here, plus engine IPC per move. A full 0→150 drag can trigger ~150 writes on the UI thread. Consider coalescing/debouncing saves while `pressed`. (Not new in this wave, but the drag path is now the only write path and no debounce was added.) | `app_state.py:1243-1266`, `2334-2365`, `2303-2316` |
| O9-03 | Accessibility | `AppSlider` declares `Accessible.role: Slider` but never sets `Accessible.value`; a screen reader cannot read the value. R-04 from the author's review remains open. | `AppSlider.qml:30-33` |
| O9-04 | Slider | Inverted range (`from > to`) still breaks `stepSize()` and the `nudge()` clamp. No current slider is inverted. R-03 remains open. | `AppSlider.qml:53-62` |
| O9-05 | Contrast | `textMuted` falls below AA 4.5:1 on control/input fills (**4.29 / 4.32**) and is marginal on card top (4.51) and at the glass top edge (3.22). The material change itself slightly *improved* card contrast versus the base (4.39 → 4.51); the residual failure is a pre-existing token issue, not a regression of this wave. | `Theme.qml:80-85`, `107-108`; contrast table §5 |
| O9-06 | Contrast | `textFaint` is 1.76-2.72:1 everywhere (fails AA). The new Model Store line - the only place showing the store path and revision - uses it at **9 px**: barely legible. Suggest `textMuted` and ≥10 px. | `ModelsPage.qml:611-625` |
| O9-07 | Material API | Many new tokens are declared but unused (`glassMain`, `glassCard`, `glassNested`, `glassSegment`, `glassActive`, `glassIndicator`, `glassTop`, `glassBottom`, `glassActiveFill`, `glassCardOpacity`, `glassPanelOpacity`, `borderGlassTopOpacity`): grep finds them only in `Theme.qml`. The comment says "closer to the user = denser", while actual usage is the reverse (control 0.40 inside card 0.62). The hierarchy is partly documentation. | `Theme.qml:90-116` |
| O9-08 | Dead component | `AppTabs` has no consumer in the tree; its O5 change cannot be exercised by any UI test. | `AppTabs.qml:85-95` |
| O9-09 | Test coverage | The motion test inspects animations only inside `HeroBanner`; it does not prove that the main background (`main.qml`) stops. My independent probe does: Full = 1 running background animation and live backdrop; Balanced/Reduced/Off = 0 running, static backdrop; blur off only in Reduced/Off. | `test_qml_interactions.py:553-640`; `run_motion_probe.py` |
| O9-10 | Test hygiene | The QML tests deliberately retain one window + engine until process exit (`_RETAINED_QML`) and share one harness across classes; the full suite reports 90 uncollectable objects at shutdown. Documented and acceptable for a test process, but it makes the module order-dependent. | `test_qml_interactions.py:51-84`, `171-192` |
| O9-11 | UX consistency | `AppCombo` is now fully controlled. The Settings UI-language combo has neither an owning binding nor `onActivated`, so clicking an item now has no visible effect (before, it silently changed the display without changing the language). It should be disabled or wired. | `SettingsPage.qml:343` |
| O9-12 | Visual nit | `GlassEdge` draws straight 1 px lines that are not clipped to the rounded corners of small controls (`AppField`/`AppCombo` radius 10, hero radius 16); the corner ends can stick out. | `GlassEdge.qml:18-76` |
| O9-13 | Style | `HeroBanner`'s `SequentialAnimation` writes `intensity` imperatively, permanently breaking the declarative binding; `onStopped` restores 0.16 so there is no functional effect. | `HeroBanner.qml:43-58` |
| O9-14 | Docs | The handoff records 815 `qmllint` warnings; my run of 54 files gives 789. Both have 0 errors and only `unqualified` warnings - warning-count bookkeeping, not a code issue. | `REPORTS/UI_REMEDIATION_HANDOFF_2026-12-12.md:59` |
| O9-15 | State | The `Loader` recreates pages on each switch, so page-local state (scroll position, selection, open popup) is lost. `appState` state *is* preserved (verified: volume 77 survives home→settings→home). "State preserved" must be scoped to `appState`. Pre-existing design. | `main.qml:395-419` |
| O9-16 | Profile | Re-selecting the active profile still rewrites `active_profile.txt` via `sp.set_active_profile()` before the idempotence check (small, no fsync). | `app_state.py:1481-1487`, `studio_paths.py:463-469` |
| O9-17 | Overdraw | The page background gradient is painted twice (window background and `contentBackground`), and `GlassBackdrop` draws its captured copy over the original (`hideSource: false`). Minor GPU cost, needed for the capture. | `main.qml:50-53`, `327-330`, `GlassBackdrop.qml:22-34` |

## 3. O4 - slider input (verified)

**Claim:** value changes only on a held left press; hover/move without press does nothing; release
ends; disabled and keyboard work; the consumer binding is never overwritten.

**Code:** `AppSlider.qml` no longer assigns `value`. `onPressed` (156-161) requires `Qt.LeftButton`,
takes focus, stores `dragPos` and emits. `onPositionChanged` (164-169) returns unless
`sliderArea.pressed` and the left button is held - this is the actual O4 fix (the base version called
`update(mouseX)` from `onPositionChanged` unconditionally, and assigned `root.value`, breaking the
consumer binding; `git show 41c56e3:.../AppSlider.qml`). `onReleased`/`onCanceled` reset `dragPos`
(170-171). `shownPos` (42-44) shows the gesture position only while pressed, otherwise the external
value.

**Independent probe** (`run_probe.py`, real QTest events into a QQuickWindow, `value` bound to an
external property):

- hover and move without press: value unchanged, `moved` not emitted - pass;
- right button: no change - pass;
- press at 30 %: value 30 - pass; drag to 60 %: 60 - pass; release: gesture ends - pass;
- **binding survives press and release** (external 70 → slider 70; external 22 → slider 22) - pass;
- disabled slider ignores press/drag/release - pass;
- keyboard needs focus; Right/Left/Home/End work - pass;
- second slider without an `onMoved` handler keeps its binding after a press - pass.

**Result: O4 fix independently verified.** The author's 8 slider tests cover the same ground at app
level and also pass. One redundant emit remains (O9-01).

## 4. O5 - navigation and profile (verified)

**Code:** `AppCombo` (159-173), `AppTabs` (90-94) and `LangCombo` (141-149) no longer assign their
own `currentIndex`/`currentText`; they only emit. Nav clicks are guarded (`main.qml:223-235`) and
`AppState.setProfile` emits `profilesChanged` only on a real change while still re-applying the
voice to a restarted engine (`app_state.py:1477-1495`). `HomePage`/`VoicesPage` rebuild the profile
index from `appState` and guard against re-selecting the active profile
(`HomePage.qml:83-89`, `819-841`; `VoicesPage.qml:67-94`, `342-360`).

**Consumer audit:** all 22 `AppCombo` instances keep an owning `currentIndex`/`currentText` binding;
the only exception is the dead UI-language selector (O9-11). No consumer regression.

**Independent probe** (`run_nav_probe.py`, real nav clicks on `main.qml`):

- 12 rapid home/settings alternations: last click wins, exactly one page instance alive - pass;
- volume 77 set, home→settings→home: preserved - pass;
- five clicks on the active nav item: the same page object, not recreated - pass;
- page opacity settled, no stuck transition - pass;
- profile combo clicked for real: Beta selected → `activeProfile == Beta`, combo index/text follow;
  Beta re-selected → still one state, page alive; Alpha selected → back - pass;
- `setProfile(active)` emits no `profilesChanged` - pass.

**Result: O5 fix independently verified.** The author's nav/combo/profile tests also pass (24 OK).

## 5. O3 / motion composition and render matrix

**O3:** `HeroBanner` has exactly one `AmbientLight` and no `NeonWave`; the remaining `NeonWave`
(sidebar) is static (`animated` defaults to false, `NeonWave.qml:19-27`). The hero light's breathing
animation runs only in Full (`HeroBanner.qml:43-58`). No second animation mechanism: the only
`Motion.apply(appState)` is in `main.qml:529-538`, and every decorative animation I found is gated by
`Motion.*` (grep over all QML).

**Independent motion probe:** Full = 1 running background animation, backdrop live, blur on;
Balanced = 0 running, static backdrop, blur on (effects allowed, motion stopped);
Reduced = 0 running, static, blur off; Off = 0 running, static, blur off. This closes the gap that
the author's test only inspects the hero (O9-09).

**Render matrix:** 126/126 frames at 1366x768 / 1600x900 / 1920x1080, 100 % Full+Reduced+Off and
125/150/200 % Full, all seven tabs - PASS with the script's non-null/non-monochrome checks. I also
verified the PNG dimensions equal the logical size × scale factor (e.g. 1366x768 → 1708x960 at
125 %, 2732x1536 at 200 %) and that the seven tab frames differ from each other (>2 % of sampled
pixels), that Full and Off differ, and that every frame has ≥20 distinct sampled colours. Layout
*quality* at 200 % is still only human-verifiable.

## 6. Contrast after the material change

Computed with WCAG relative luminance, sRGB compositing of the glass layers over the page
background. 51 cases; the ones that matter:

| Text | Surface | Ratio | AA 4.5 |
|---|---|---|---|
| textPrimary | page / card / panel / pill / nav active / chip | 8.5-17.3 | PASS |
| textSecondary | page / card / panel / sidebar | 8.7-9.7 | PASS |
| textSecondary | nav active (top stop) | 4.76 | PASS |
| textMuted | page bg mid / deep, card, panel | 4.51-4.98 | PASS (marginal) |
| textMuted | page bg glow top | ~4.50 | **FAIL** (marginal) |
| textMuted | card top + edge highlight | 3.22 | **FAIL** |
| textMuted | combo/control fill, input fill | **4.29 / 4.32** | **FAIL** |
| textFaint | every surface (incl. sidebar) | **1.76-2.72** | **FAIL** |
| accentInk | chip gradient stops | 5.72-13.36 | PASS |
| accentInk | primary button #5E78FF | 5.31 | PASS |
| textPrimary | ready/loading/error pill | 10.97-12.96 | PASS |
| success / warning / danger | card top | 5.63-8.02 | PASS |

Comparison with the base: textMuted on a card was 4.39 before the material change and is 4.51 now -
the glass change did not regress contrast. The remaining failures are the token-level issues
O9-05/O9-06, plus the new 9 px `textFaint` store line.

## 7. Architecture

- **One animation system:** Motion singleton + QML animations; no parallel mechanism. Ambient drift,
  hero breathing and the live backdrop are all gated by `Motion.backgroundOn`; blur by `Motion.glowOn`.
- **No business logic added to QML:** the wave added UI guards (idempotent profile selection, honest
  index -1). The same idempotence also exists in Python (`setProfile`), so the guard is duplicated in
  two layers - acceptable defence in depth, but two sources of truth.
- **No fake telemetry:** the status pill shows real engine state; the Model Store line shows real
  `store`/`revision` from the catalog; loading pulses run only while a real load state is active.
- **Material hierarchy:** real, but only partly wired (O9-07).

## 8. Remaining issues for the owner (classification for OPEN_ISSUES)

Proposed rows - I did **not** edit `OPEN_ISSUES.md` because it already contains uncommitted owner
work and mixing my change into it would violate the repository rules.

| Proposed ID | Issue | Class | Owner action |
|---|---|---|---|
| O9 | Independent review of the fixed P1/P2 | **DONE (this report)** - O4/O5 verified, no P0/P1 | Close O9 after reading; keep O1-O3/O6 pending |
| O1/O2 | Liquid Glass concept and panel layering | PENDING OWNER | Visual acceptance; P2s O9-05/06/07/12 can be folded into the next UI pass |
| O3 | Competing rays above readiness | PENDING OWNER | Visual acceptance; motion modes independently verified |
| O4 | Sliders react without press | **VERIFIED FIXED** (author tests + independent probe) | Owner may close after a quick manual check |
| O5 | Repeated clicks on section/profile | **VERIFIED FIXED** (author tests + independent probe) | Owner may close after a quick manual check |
| O6 | Model Manager check | PENDING OWNER | Owner check; note the 9 px low-contrast store line (O9-06) |
| new | Slider drag writes settings with fsync per step; redundant emit; missing `Accessible.value`; inverted-range guard | P2 backlog | Add to `OPEN_ISSUES.md` (O9-01..04) |
| new | textMuted/textFaint below AA on some glass surfaces | P2 backlog | Decide whether to adjust the tokens (O9-05/06) |

## 9. Verdict

**PASS WITH CONDITIONS.**

- No P0, no P1: the wave fixes O4 and O5 without breaking consumer bindings, and the O3 composition
  and motion modes are structurally and behaviourally correct.
- Conditions before the wave is closed: owner visual acceptance of O1-O3, owner check of O6, and
  recording the P2 items above in `OPEN_ISSUES.md`.
- Limits of this review: offscreen rendering only (no real GPU display, no audio hardware, no human
  eyes); 200 % layout quality and motion *feel* remain human-verifiable; the author's performance
  numbers (U7/U8) were not independently reproduced - I only measured the per-write cost of O9-02.

## 10. Evidence locations

- Author's handoff: `REPORTS/UI_REMEDIATION_HANDOFF_2026-12-12.md`
- Author's second-pass review: `REPORTS/REVIEW_O4_O5_2026-12-12.md`
- Test registry: `TEST_RESULTS.md` §12
- My probe scripts and logs: `%TEMP%\opencode\o9-probe\` (outside the repository)
