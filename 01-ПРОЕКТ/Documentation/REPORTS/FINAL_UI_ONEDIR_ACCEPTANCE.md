# Final UI ONEDIR acceptance

- Date: 2026-12-12
- Branch: `integration/ui-final-2026-12-12`
- Base: `integration/stage6-1-ui-motion-final-2026-12-12` @ `2e292a8`
- Build commit (branch tip when the ONEDIR was built): `218993f`
- `main` @ `9fc19e4` - untouched, no push, no merge to main
- Repo: `C:\Users\cyril\Downloads\123\redz_mx_soundboard`

## 1. Merged commits

Created from `2e292a8`, then local `--no-ff` merges (verified SHAs):

| Stream | Branch | SHA | Merge commit |
|---|---|---|---|
| UI | `ui/liquid-glass-implementation-2026-12-12` | `ab544f8` (tokens `b3d8a7a`) | `23e1c63` |
| Tooling | `chore/opencode-skills-hooks-2026-12-12` | `c2b6936` | `f17984d` |
| Compliance | `docs/commercial-compliance-2026-12-12` | `9d84c20` | `9a3e988` |

Follow-up on the integration branch: `218993f` - UI quality gate matcher fix (see §3).

### Conflict resolutions

- `01-ПРОЕКТ/Documentation/CHANGELOG.md` - conflicted twice (tooling merge and
  compliance merge), same append-only region. Resolution: kept **both** sides in
  each case (UI entry, then tooling entry, then compliance entry), conflict
  markers removed, no entry dropped or rewritten. Verified: 0 markers,
  all three entries present.
- `01-ПРОЕКТ/Documentation/LEGAL/THIRD_PARTY_NOTICES.md` - auto-merged. Both
  intents verified present: UI assets licence records (compliance stream) and
  the Qt AI Skills / auraloom-liquid-glass section (tooling stream).

No file was owned by a single stream in conflict; no side was discarded.

## 2. Full regression

Commands, from `01-ПРОЕКТ`:

```
python -m compileall -q app tools tests        -> exit 0
python -m unittest discover -s tests -q        -> Ran 1617 tests in 90.309s
                                                 OK (skipped=1), exit 0
```

Non-failing note: `ResourceWarning: gc: 90 uncollectable objects at shutdown`.

## 3. qmllint and UI quality gate

- `qmllint` (pyside6-qmllint 6.12.0, `-I app/qtapp/qml`, all QML files):
  **51 files, 0 errors, 824 warnings, exit 0**.
- Gate before the fix: FAIL with "2 error(s)" - false positives: the matcher
  counted source-excerpt lines containing `Error:` (the `engineError` property)
  printed under qmllint *warnings*. Fixed in `218993f` by matching the
  diagnostic header format only (`^Warning|Error: file:line:col:`); the gate
  was not lowered - real errors are still counted.
- `python .opencode/scripts/ui_quality_gate.py` -> **PASS**
  (qmllint PASS; qt_qml_lint WARN 553 findings; qml-load PASS; motion render SKIP).
- `python .opencode/scripts/ui_quality_gate.py --full` -> **PASS**, exit 0
  (qmllint PASS; qt_qml_lint WARN 553; qml-load PASS; qml-motion-render PASS).
- Skills: `opencode debug skill` -> **8 repo skills discovered**:
  `qt-qml`, `qt-qml-docs`, `qt-qml-profiler`, `qt-qml-review`, `qt-qml-test`,
  `qt-qml-test-run`, `qt-ui-design`, `auraloom-liquid-glass`
  (97 skills total loaded in the session).
- Plugin present: `.opencode/plugins/auraloom-ui-guard.ts` (28,192 bytes).

## 4. Offscreen render matrix

7 tabs x 3 sizes (1366x768, 1600x900, 1920x1080) x 4 scales (100/125/150/200 %)
x 3 motion modes (Full/Reduced/Off) = **252 frames per run**.

| Run | Result | Location |
|---|---|---|
| Source QML (integration branch) | **252/252 PASS** (63 per scale) | `B:\Auraloom-UI-Final-ONEDIR-2026-12-12\verify\matrix-source\scale-<n>\` |
| Final ONEDIR QML payload | **252/252 PASS** (63 per scale) | `B:\Auraloom-UI-Final-ONEDIR-2026-12-12\verify\matrix-onedir\scale-<n>\` |

The ONEDIR run loads QML from the packaged payload
(`package\Auraloom\_internal\qtapp\qml`), with Python backing objects from the
same-commit source tree and an isolated `LOCALAPPDATA`.
Requested captures (1366x768 and 1920x1080, Full and Reduced Motion, all seven
tabs - 28 files) are in `verify\matrix-onedir\scale-100\` as
`<W>x<H>_<full|reduced>_<tab>.png`.
Video: **NOT PRODUCED** (optional, not recorded).

## 5. Final ONEDIR and launch

- Path: `B:\Auraloom-UI-Final-ONEDIR-2026-12-12\package\Auraloom`
  (previous builds kept; `Auraloom.exe` 88,947,580 bytes).
- Contents: 24,902 files, 5,502,640,320 bytes (5.12 GiB); engine runtime
  21,696 files / 4.84 GiB; streaming seed artifact SHA-256
  `9f787db819ce14366aef9e02e1cc009f6fa5a1213d6064304c117e6a2448d97f`.
- SHA-256 (documented method, `scripts/onedir_sha256.py`: sha256 over sorted
  `relpath<TAB>size<TAB>file-sha256` lines):
  **`81835211fdbc9db9b6a682e5d8806d53e5bfdd5d28fbeeb3a6cb05772475ce02`**
  - manifest: `manifests\ONEDIR_SHA256.txt`
  - after launch: `manifests\ONEDIR_SHA256_after_launch.txt` - **identical**
    (same aggregate and all 24,902 entries), the launch changed nothing.
- Real launch (`scripts\launch_check.py`, isolated `LOCALAPPDATA`):
  window `Auraloom` after **6.1 s**, `responsive=PASS`, navigation SKIPPED
  (window not foreground - no keys sent), **exit_code=0**.
  Screenshot: `verify\launch-01-home.png`.

## 6. Remaining UNVERIFIED

- **Human visual/aesthetic review** of the seven tabs (no human looked at the
  final build; only offscreen captures exist).
- **P2 list**: the independent review
  (`review/liquid-glass-2026-12-12` @ `b801067`, not merged) reported
  0 P0, 2 P1, 21 P2 against `d294dea`. The P1 contrast items Q-01/Q-02 are
  addressed by `ab544f8` per its commit message, but there was **no
  independent re-review**; the 21 P2 items (Q-03..Q-21) remain open.
- **Physical audio route** (real devices, VB-CABLE, mic/speaker switching).
- **T7** acoustic measurement / human listening.

## 7. Readiness statement

**READY WITH CONDITIONS.** The final ONEDIR builds, starts, is responsive and
exits cleanly; the full regression, qmllint, the UI gate and the 252-frame
matrix pass on the merged integration branch and on the packaged QML. Owner
acceptance still requires the human visual review, a decision on the P2 list
(and a re-review of the P1 contrast fix), and the physical audio / T7 checks.
