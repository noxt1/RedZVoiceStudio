# UI remediation handoff - 2026-12-12

- **Branch:** `integration/ui-final-2026-12-12` (base `41c56e3`); HEAD is
  `git log -1` at handoff.
- **Commits:** `b092cc9` (O4/O5), `4b25851` (Liquid Glass O1/O2 + O3),
  `ce17769` (O6), `967158e` (review fixes/test harness), `994162c` (docs),
  plus the commit of this report.
- **No build was produced.** No ONEDIR, installer or EXE; the owner has not
  asked for one in this task.

## Changed screens

All seven tabs inherit the shared glass components, so all were re-rendered:
Home (most visible: `HeroBanner` + status pill), Translation, Voice, Model
Manager, Settings, History, Phrases. Functional changes are visible on
Home/Voice (profile selector), Translation (language combos), Settings and
every page with a slider.

## Fixed defects

| # | Defect | Fix |
|---|---|---|
| O4 | Sliders changed value on hover | Value only on a held left press; drag continues with the implicit grab (clamped outside), ends on release/cancel; keyboard (arrows/Page/Home/End) and focus added; the component no longer overwrites its own `value` binding |
| O5 | Repeated clicks on sections/profile inconsistent | Combo/tab components no longer destroy consumer bindings by assigning their own `currentIndex`/`currentText`; profile re-selection is idempotent; active section re-click is a no-op; unchanged settings no longer re-emit signals |
| O6 | Model action buttons showed wrong actions; no store/revision | Qualified bindings to the real download state; Store path and revision displayed per installed model |
| O3 | Competing light rays behind "Готов к работе" | Single soft ambient light with one slow, motion-gated animation; duplicate background wave removed |
| - | QML tests could crash the process (0xC0000409/0xC0000005) | Tests share one window, keep Qt objects alive until exit (deletion crashes this build), and skip when a non-GUI application owns the process |

## Screenshots

- **Before:** `Documentation/UI_REFERENCE_2026-12-12/shots/liquid-glass/scale-100/1600x900_full_<tab>.png`
- **After:** `Documentation/UI_REFERENCE_2026-12-12/shots/remediation-2026-12-12/1600x900_full_<tab>.png`
- Both sets are 1600x900, Full motion, offscreen. `<tab>` = home, live, voices,
  models, settings, history, phrases.
- **Animation video: not produced** - capturing the real motion needs a live
  GUI/video tool, which this task did not build. The modes were verified
  structurally instead (only the Full mode keeps background animations running).

## Manual checklist for the owner

1. Home: the readiness pill is readable and nothing pulses behind it except the
   dot while the engine is really loading.
2. Every tab: card surfaces look layered, text stays readable, the hover
   highlight still works.
3. Sliders (Home, Translation, Voice, Settings): hover without pressing - the
   value must not move; press and drag - it follows; release outside - it stops.
4. Nav: click each item twice; switch away and back; click rapidly. The last
   clicked section must win and the page must stay usable.
5. Profile selector (Home, Voice): select a profile, re-select the same one,
   select another. No page jump or reset.
6. Settings -> motion: Full, Balanced, Reduced, Off. In the last three the
   background must stop.
7. Resize 1366x768 and 1920x1080; try 125/150/200 % Windows scaling.

## Verification summary

- QML interaction suite: **24 OK**, exit 0.
- Render matrix: **126/126** frames at 100/125/150/200 %, non-blank.
- `qmllint`: 0 errors, 815 warnings. `compileall`: PASS.
- Full `unittest discover` in the dev interpreter: **1620 OK, 6 skipped**,
  90.7 s (the QML interaction classes skip there when a non-GUI application
  already exists; they run separately).
- Numbers: `TEST_RESULTS.md` §12.

## Not verified

- **Owner visual acceptance** of O1-O3. Automated images and metrics do not
  replace the owner's eyes.
- **Independent review** (O9): the delivered review is a second pass by the
  author, not independent.
- **Full audio route** (O7) and **T7** human listening (O8) - untouched.
- A real network download/retry for O6 - no extra models were downloaded.
- Obsidian GUI confirmation of the vault (I6); the Markdown files were updated
  directly in the shared Documentation vault, and no vault MCP server was
  available in this session.
- Motion *feel* and real-hardware readability at 200 % scaling.
