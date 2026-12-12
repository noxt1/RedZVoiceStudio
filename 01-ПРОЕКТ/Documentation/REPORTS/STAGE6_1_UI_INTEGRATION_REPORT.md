# STAGE 6.1 + UI-Motion - Final Integration Report

| Field | Value |
|---|---|
| Date | 2026-12-12 |
| Branch | `integration/stage6-1-ui-motion-final-2026-12-12` |
| Base | `3270e4f` (`fix/stage6-1-onedir-remediation-2026-12-12`, Stage 6.1) |
| Merged branch | `6d3e4f4` (`ui/liquid-glass-motion-2026-12-12`) |
| Merge base | `e1e1741` (Stage 6 engine integration) |
| Merge commit | **`e247d947d1c7d38f7a0d113cfec2c9e106a51171`** (`e247d94`) |
| `main` | untouched (`9fc19e4`); **no push**, no merge into `main` |
| ONEDIR | **`B:\Auraloom-Stage6.1-UI-Motion-Final-ONEDIR-2026-12-12\package\Auraloom`** |
| ONEDIR SHA-256 | **`0e668183ef70746f1995493a7481ca9bc78a29cf04161c82d3917dd3fbebf581`** (24,902 files; method in §6) |
| Previous ONEDIR builds | kept untouched (`B:\Auraloom-Stage6-ONEDIR-Acceptance-2026-12-12`, `B:\Auraloom-Stage6.1-ONEDIR-Remediation-2026-12-12`); storage cleanup **not started** |
| Verdict | **READY FOR OWNER ACCEPTANCE WITH CONDITIONS** (§8) |

---

## 1. Method

- Facts come from real diffs, runs, logs and hashes. Anything not executed is
  marked `UNVERIFIED` instead of being assumed.
- The local integration merge was explicitly requested by the owner. It is a
  purely local branch operation: no push, no merge into `main`.
- No user data, model weights, voice profiles or settings were deleted or
  changed. GUI checks used an isolated copy of a user-data area on B:.

## 2. Merge and conflict resolution

```
git checkout -b integration/stage6-1-ui-motion-final-2026-12-12 3270e4f
git merge --no-ff 6d3e4f4 -m "merge: integrate UI-Motion into Stage 6.1 remediation"
-> Merge made by the 'ort' strategy.   (merge commit e247d94)
```

**Textual conflicts: 0.** Four files changed on both sides were auto-merged;
each was then reviewed semantically:

| File | Stage 6.1 side | UI-Motion side | Result |
|---|---|---|---|
| `app/qtapp/app_state.py` | TTS error isolation (`syncTtsError`), Selected/Active, hardware profile, component registry root | Motion modes/speed/background effects, UI-sound settings + persistence | Both present; no duplicate definitions; both settings groups are loaded and saved |
| `app/qtapp/live_engine.py` | TTS switch retry, truthful active/ready state, TTS error signal, engine restart/restore | Model download pause/resume (`_paused`), `modelInstalled` signal | Both present; hunks are in disjoint regions (TTS vs downloads) |
| `qml/pages/ModelsPage.qml` | "Selected vs Active" ASR/MT/TTS lines | `ModelPipelineCard`, install pipeline | Both present |
| `qml/pages/SettingsPage.qml` | Hardware profile selector, Component Lifecycle card | Motion & sound card, diagnostics | Both present |

Proof that neither side was dropped:

- `git diff 3270e4f HEAD` (merged vs Stage 6.1) contains **only UI-Motion
  hunks**: download pause/resume + `modelInstalled` in `live_engine.py`, the
  motion/sound settings block in `app_state.py`, and UI-Motion QML additions.
  No Stage 6.1 line is removed or changed.
- `git diff 6d3e4f4 HEAD` (merged vs UI-Motion) contains **only Stage 6.1
  hunks**: the hardware-profile/component-lifecycle block and the
  Selected/Active lines; `main.qml` is identical to UI-Motion.
- The packaged `_internal/tools/live_translate.py` still contains the Stage 6.1
  serialized switch (`_tts_switch_lock`, `tts_switch_failed`,
  `_restore_tts_after_failure`).

No semantic conflict required combining two different behaviours in one
place; the overlap was at file level only.

## 3. Checklist

| # | Requirement | Result | Evidence |
|---|---|---|---|
| 1 | Stage 6.1 functional fixes preserved | **PASS** | §2 diff proof; Stage 6.1 regression tests pass in the full suite; `live_translate.py` in the package has the switch lock/restore |
| 2 | Liquid Glass applies to ALL existing tabs | **PASS (structural)** | Shared `Auraloom/Card.qml` (glass edge added by UI-Motion) is used by all 7 pages; all 7 sections render offscreen. Human visual judgement `UNVERIFIED` |
| 3 | Animations driven by real app states | **PASS (code/offscreen)** | Motion modes come from `appState` settings; StartupVeil shows live interface states; ModelPipelineCard is driven by real engine download events (CONNECTING→DOWNLOADING→ERROR→PAUSED→READY) in `tests/qml_motion_shots.py`; wave/orb levels use the real `levelChanged`/`peerLevel` signals |
| 4 | Model switching works | **PASS (inherited, code-level)** | TTS switching code is byte-identical to the Stage 6.1 branch verified on a real ONEDIR; regression tests pass. The live switching matrix was not re-run on this joint build (`UNVERIFIED` here) |
| 5 | Component Lifecycle shows the permanent registry | **PASS** | `app_state.py` uses `component_contracts.default_component_root()` (`%LOCALAPPDATA%\Auraloom\components`); Settings card shows summary/status/log; `tests/test_component_registry_gui.py` passes |
| 6 | UI sounds never route to VB-CABLE / game mic / translated stream | **PASS** | `ui_sound.pick_output_device` excludes virtual devices by name (`cable`, `vb-audio`, `voicemeeter`, `virtual`) and skips devices with no output channels; `tests/test_ui_sound.py` (18 tests with motion settings) |
| 7 | No UI micro-freezes | **PASS (smoke)** | Offscreen run: rapid navigation across 5 sections, 14-step scenario, long run, both motion modes and animations off - no hang; window answers window messages within 2 s. Perceived smoothness on real hardware `UNVERIFIED` |

## 4. Tests

Command: `cd 01-ПРОЕКТ; python -m compileall -q app tools tests; python -m unittest discover -s tests -q`

| Check | Result |
|---|---|
| `compileall` | **PASS** (no errors) |
| Full suite | **1617 tests, OK, 1 skip** (90.4 s), explicit exit code **0** |
| Motion/sound tests (`test_ui_motion_settings`, `test_ui_sound`) | **18 OK** |
| Offscreen QML motion render (`tests/qml_motion_shots.py`) | **PASS** - all 7 sections, Full/Reduced/animations-off, pipeline states, 1280x840 and 1600x960, rapid navigation, long run |
| Same render at `QT_SCALE_FACTOR` 1.25 / 1.5 / 2.0 | **PASS x3** |
| Offscreen QML RC3 render (`tests/qml_rc3_shots.py`) | **PASS** |

No test was weakened or skipped to make the merge pass.

## 5. Real GUI launch of the merged ONEDIR

`Auraloom.exe` from the final package, isolated `LOCALAPPDATA`, driven by
`B:\...\scripts\launch_check.py`:

| Check | Result |
|---|---|
| Main window appears | **PASS** - title `Auraloom` after 4.1 s |
| Window processes messages | **PASS** - WM_NULL answered within 2 s |
| Clean close | **PASS** - WM_CLOSE -> process exit code **0** |
| Screenshot | `B:\Auraloom-Stage6.1-UI-Motion-Final-ONEDIR-2026-12-12\verify\launch-01-home.png` |
| Keyboard navigation in the real window | **SKIPPED** - the window could not take the foreground in this session; no keys were sent to avoid affecting other windows. Navigation is covered by the offscreen render |

## 6. Final ONEDIR build and SHA-256

- Built from merge commit `e247d94` with PyInstaller 6.22.3 / Python 3.14.7
  (`app/auraloom_steam.spec`, ONEDIR), engine runtime from the verified
  Stage 6 engine set (`packaging_rules.iter_engine_files`, 21,696 files /
  4.84 GiB), streaming seed `components/seed/engine.streaming/`
  (artifact SHA-256 `c30a61c337b2cf777992590d77dafa48fb7d99b799c0c7eea79f65c87dcaa733`).
- Package: **24,902 files, 5,502,582,554 bytes (5.12 GiB)**.
  `BUILD_MANIFEST.json` matches the disk exactly: **0 missing, 0 extra**.
- **Aggregate SHA-256:
  `0e668183ef70746f1995493a7481ca9bc78a29cf04161c82d3917dd3fbebf581`**
  - Method: SHA-256 over the sorted lines `relpath<TAB>size<TAB>file-sha256`
    of every file (`scripts/onedir_sha256.py`; manifest
    `manifests/ONEDIR_SHA256.txt`).
  - Re-computed after the GUI launch (`ONEDIR_SHA256_after_launch.txt`):
    identical, so the launch did not change the package.
- Logs: `logs/pyinstaller.log`, `logs/assemble.log`, `logs/gui-launch.log`,
  `logs/unittest-final.log`. Scripts: `scripts/`.

## 7. Remaining UNVERIFIED

1. Live TTS switching matrix (Qwen <-> Zonos, Full/Prefix, recovery) on this
   joint ONEDIR in the real GUI - inherited verified code, not re-driven here.
2. Component update/rollback through the GUI on this joint build.
3. Physical microphone -> VB-CABLE -> game route, PTT, real audio devices.
4. UI-sound output on real hardware and human listening of the sounds.
5. Human aesthetic assessment of the Liquid Glass/Motion design.
6. Perceived UI smoothness (micro-freezes) on the owner's machine.
7. ASR switching with a second ASR model; MOSS failure path.
8. T7 latency on the integrated path; cross-version installer update; Setup wizard.

## 8. Verdict

**READY FOR OWNER ACCEPTANCE WITH CONDITIONS.** The integration branch
contains both intents - Stage 6.1 functional remediation and the UI-Motion
design system - with a full green test suite, passing offscreen QML renders
(all sections, motion modes, resolutions and 1.25/1.5/2.0 scales), and a real
launch of the final ONEDIR with a clean exit. The owner should accept the
build before any cleanup; conditions are the live switching/component matrix
and the physical audio route listed in §7.
