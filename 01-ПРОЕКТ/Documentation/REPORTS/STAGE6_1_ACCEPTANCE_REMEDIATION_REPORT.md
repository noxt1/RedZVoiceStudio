# STAGE 6.1 - ONEDIR Acceptance Remediation

| Field | Value |
|---|---|
| Date | 2026-12-12 |
| Branch | `fix/stage6-1-onedir-remediation-2026-12-12` (from the verified acceptance HEAD `4a15734`; no merge, no push) |
| Base | `4a15734` (`verify/stage6-onedir-acceptance-2026-12-12`; includes Stage 6 integration `e1e1741`) |
| Commits | `f39b393` P0-1, `fd43cad` P0-2, `b29c3ce` P1-3, `32786c1` models UI |
| `main` | untouched (`9fc19e4`) |
| Parallel workstream | UI-Motion worktree `B:\Auraloom-UI-Motion` (`ui/liquid-glass-motion-2026-12-12`, HEAD `e1e1741`, all uncommitted) - **not read into, not edited**; its files were only listed |
| ONEDIR | **`B:\Auraloom-Stage6.1-ONEDIR-Remediation-2026-12-12\package\Auraloom`** (interim: functional branch only, UI-Motion not integrated) |
| ONEDIR SHA-256 | **`5bd23064f55c936d5a3ff5d7de196a79e609a612f4eb5823229d83fe67d30ea0`** (24,898 files; method below) |
| Previous ONEDIR | `B:\Auraloom-Stage6-ONEDIR-Acceptance-2026-12-12\package\Auraloom` - **kept, untouched** |
| Verdict | **READY WITH CONDITIONS** (§12) |

This report covers the remediation of the defects left open by
`STAGE6_ONEDIR_ACCEPTANCE_REPORT.md` (D-2, D-3, D-4, D-5, D-6, D-9) and the
P1-3 model-management gaps. It does not replace the Stage 6 report.

---

## 1. Method

- Facts come from real runs, logs and hashes. Anything not executed is
  `UNVERIFIED`, never assumed.
- The failing GUI scenario was first **reproduced** with the acceptance
  driver against the installed ONEDIR resources, then fixed, then re-run.
- Engine-level switching was driven over real IPC v3 with the packaged
  engine runtime (Python 3.12.9, torch 2.11.0+cu128, RTX 5080) and real model
  weights. The GUI matrix was driven through the shipped QML with QTest.
- No user data was modified: all GUI runs used an isolated copy of the
  acceptance user-data area on B:. The live `%LOCALAPPDATA%\Auraloom` was
  only read.

## 2. P0-1 - Qwen -> Zonos switch failure

### 2.1 What the previous acceptance saw

`Zonos -> Qwen` PASS; `Qwen -> Zonos` FAILED twice: TTS stuck `SELECTED`,
engine `ERROR` "движок остановился", no recovery (D-5).

### 2.2 Evidence

- `verify/gui/matrix3.json`: after Qwen became `READY`, the restore click left
  `selected=zonos3-mini, active=qwen3-tts-0.6b, state=SELECTED, engine=ERROR`.
- The engine process was **alive** the whole time: it kept sending
  `heartbeat` events for pid 29548 in `voice_profiles/*/logs/live_engine.log`
  during the entire 120 s restore timeout.
- The GUI log recorded `process_exited` seconds after `TTS_LOAD qwen RUNNING`
  and while the engine still answered.
- Root cause chain, proven by reproduction:
  1. The Qwen backend prints a **blank line** to stdout while loading
     (`flash-attn` warning banner with empty lines around it).
  2. `LiveTranslator._read_loop` queued each line with `line.rstrip()`, so a
     blank line became `""` - the **same value used as the EOF sentinel**.
  3. `poll()` treated `""` as end-of-stream: it set `proc = None`,
     `ready = False`, and emitted `process_exit` + `state error`.
  4. The GUI went `ERROR`, and every later `send()` was impossible because
     `proc` was `None`; `setTtsEngine` saw `ready == False` and only set
     `SELECTED` without sending anything. The engine was left orphaned and
     kept heartbeating.
  5. Secondary defects: no retry when `selected == target` but
     `active != target` (D-4); a TTS error was escalated to the global engine
     state; `ttsStatusText` reported the selected engine as ready (D-3);
     overlapping switches were not serialized and a failed target left no
     provider at all.

This is also the explanation for D-6 ("hard engine exit during Qwen load"):
the engine did not exit - the GUI detached from it.

### 2.3 Changes

| File | Change |
|---|---|
| `app/live_client.py` | EOF is a `None` sentinel, never a blank line. Read loops capture their own process; an old generation's EOF cannot overwrite the new one. If stdout closes while the process lives, it is terminated instead of being orphaned. |
| `app/qtapp/live_engine.py` | Retry allowed when the target is selected but not active; TTS errors go through `ttsError` (never global engine `ERROR`); command-scope engine errors are warnings, not a stopped engine; `ttsStatusText` never calls the selected engine ready; one bounded engine restart + TTS restore after an unexpected exit; TTS mode applies to the active provider. |
| `app/qtapp/app_state.py` | `syncTtsError` - show a TTS error without declaring the engine stopped. |
| `tools/live_translate.py` | `switch_tts` serialized by a dedicated lock; on target failure the previous working provider is reloaded and announced (`tts_switch_failed`); `models()` reports `tts_active`/`tts_selected` truthfully; `cmd_done` for `set_tts` is emitted by the worker with the real duration. |
| `tests/test_tts_switch_lifecycle.py`, `tests/test_cr5_regressions.py` | Blank line vs EOF, retry, restore on failure, error isolation, no false ready. |

### 2.4 Results (real GUI, built ONEDIR)

| Test | Result |
|---|---|
| Zonos -> Qwen -> Zonos (`qwen_direct`) | **PASS** (restore 2 s, engine stays `READY`) |
| Qwen -> Zonos -> Qwen, repeated after operations (`tts_matrix`, 6 switches) | **PASS** - every step `READY` with `selected == active` |
| Full -> Prefix -> Full on Zonos | **PASS** |
| Switch after the engine process was killed during a Qwen load | **PASS** - one automatic restart, engine `READY`, TTS `READY` |
| Selected/Active preserved | **PASS** (`ttsEngine` is never overwritten by runtime events) |
| Settings/sessions/audio routing preserved | Settings **PASS** (`ui_settings.json` tts_engine/profile kept); sessions and history untouched; audio devices config preserved - the **physical** route is `UNVERIFIED` |

Engine-level probe (real models over IPC): `Zonos->Qwen->Zonos->Qwen->Zonos`
all `READY`, `cmd_done` durations now real (7.5 s / 2.5 s / 5.9 s / 2.5 s
instead of 0-1 ms).

## 3. P0-2 - Component Lifecycle registry divergence

### 3.1 Root cause

`AppState._start_component_update` created a fresh
`%TEMP%\auraloom-component-*` directory and passed it as `--component-root`.
The update really happened - but in that temporary registry. The installed
registry (`%LOCALAPPDATA%\Auraloom\components\component_registry.json`) was
never touched, and the engine's `stream_component_loader` reads exactly that
installed path. So the GUI showed a true update result for a component the
application did not have.

### 3.2 Changes

- Canonical root from `tools/component_contracts.default_component_root()`
  (single source of truth, not duplicated).
- The GUI reads the registry back and shows success **only** if the persisted
  record is `ACTIVE` (or changed for a rollback); otherwise
  "Не подтверждено".
- `componentSummary` shows version, state, previous version and last update
  from the installed registry; a real rollback action was added.
- Tests: `tests/test_component_registry_gui.py` (canonical root, persisted
  success, no success when the registry did not change).

### 3.3 Results on the installed app

Isolated registry: `B:\Auraloom-Stage6.1-ONEDIR-Remediation-2026-12-12\userdata\Local\Auraloom\components`.

| Check | Result |
|---|---|
| GUI update `0.9.0 -> 1.0.0` | **COMMITTED**; all stages PASS; no `%TEMP%` registry created |
| Persisted record | `version 1.0.0`, `state ACTIVE`, `previous_version 0.9.0`, `last_update` set |
| After a full GUI restart | **PASS** - fresh process reads `engine.streaming: версия 1.0.0 · состояние ACTIVE · предыдущая 0.9.0 · обновлён 2026-12-12 14:08` |
| Manual rollback (real `RollbackManager` on the installed registry) | **PASS** - `1.0.0 -> 0.9.0` restored artifact, then `ACTIVE` |
| Update again after rollback (GUI) | **PASS** - `0.9.0 -> 1.0.0 ACTIVE` |
| Bad candidate `1.0.1-bad` | health FAIL -> transaction FAILED -> **automatic rollback PASS** -> `1.0.0 RESTORED` |
| Whole-app reinstall? | **No** - 3201 application files hashed before/after the failed update: 0 added, 0 removed, 0 changed |

Note: after an automatic rollback the registry state is `RESTORED` (the
contract's value), and `stream_component_loader` only accepts `ACTIVE`/`READY`
- so until the next update the engine uses the bundled module. This is the
pre-existing lifecycle contract, not introduced here; recorded as an
observation.

## 4. P1-3 - Model management in the GUI

| Gap | What was added | Result |
|---|---|---|
| Hardware profiles not exposed | Real `profiles`/`set_profile` IPC built on `auraloom_stream.profiles` + `probe_machine(torch)`. Settings combo shows Auto/Light/Balanced/Quality/Custom, the resolved profile and the measured GPU. A profile becomes **Active only** when its TTS, engine-mode and ASR steps all applied. Selection is persisted in `ui_settings.json`. | **PASS** - all five listed; Auto resolves to **Balanced** on the RTX 5080 (torch reports 15 GiB); Balanced, Quality and Auto each confirmed `active` by the engine |
| ASR Selected vs Active | `asrActiveModel` + engine `asr_current`/`asr_selected`; Models page shows "выбрано / активно". | **PASS (display)** |
| ASR switching | Only one ASR model exists in the HF cache on this machine; the UI shows the real single option and the Model Manager install path. | **UNVERIFIED** (no second ASR model available offline; nothing simulated) |
| MT selector | MT selection already exists (`model_select` -> target language); GUI now also shows the active MT direction and the installed/missing summary. | **PASS (direction/info)**; provider choice is one opus-mt chain by design |
| TTS Selected vs Active | Explicit `tts_active`/`tts_selected` from the engine; status never calls the selected engine ready. | **PASS** |

Changing the MT direction does not change ASR or TTS: the commands are
separate (`lang` vs `set_asr` vs `set_tts`), and the GUI keeps the three
records independent.

## 5. Tests

- Full suite on the fixed branch: **1596 OK, 1 skip** (87 s).
- New regression tests: blank line vs EOF, old-generation EOF, retry,
  provider restore, TTS error isolation, component registry target,
  hardware profile resolution and active-only-after-apply.

## 6. ONEDIR build

- Built with PyInstaller 6.22.3 / Python 3.14.7 from
  `app/auraloom_steam.spec` at commit `32786c1`, engine runtime from the
  verified engine set (21,696 files / 4.84 GiB), streaming seed artifact
  `0cacc6b331240bed299223a6a5f53a09a2ca351a835f43cf752907431f4fc20e`.
- 24,898 files, 5.12 GiB; `BUILD_MANIFEST.json` in
  `B:\Auraloom-Stage6.1-ONEDIR-Remediation-2026-12-12\manifests`.
- **SHA-256 (aggregate): `5bd23064f55c936d5a3ff5d7de196a79e609a612f4eb5823229d83fe67d30ea0`**
  - Method: SHA-256 over the sorted lines `relpath<TAB>size<TAB>file-sha256`
    of all 24,898 files (manifest:
    `manifests\ONEDIR_SHA256.txt`). Runtime `__pycache__` written by test runs
    was removed and the package then matched `BUILD_MANIFEST.json` exactly
    (0 missing, 0 extra).
- Real `Auraloom.exe` launch from this package: window opens, all 7 pages
  load, engine host starts, clean WM_CLOSE exit **code 0** (twice: before and
  after the cleanup).

## 7. Remaining UNVERIFIED

1. Physical microphone -> VB-CABLE -> game route, PTT, real audio devices.
2. T7 latency on the integrated path and on the owner's headset (no 500 ms
   claim; model generation time is not T7).
3. Human listening of this build (`INCONCLUSIVE`).
4. ASR switching with a second installed ASR model (none available offline).
5. MOSS live unavailable/failure path (MOSS installed; not exercised here).
6. Cross-version update of the application installer itself.
7. Manual first-run Setup wizard on real hardware.
8. User-data preservation: voice profiles verified identical (139 non-log
   files); the full workspace/HF-cache hash comparison is inherited from the
   Stage 6 acceptance, not re-measured in full here.
9. A delivery archive hash: only the ONEDIR aggregate hash is provided.

## 8. Verdict

**READY WITH CONDITIONS** - the two P0 defects are fixed and verified on the
real installed ONEDIR (provider switching in both directions, repeated
switches, modes, recovery; component update persisted in the installed
registry, restart, manual rollback, automatic rollback, no app reinstall).
Conditions: ASR switching needs a second ASR model; MOSS, the physical audio
route and T7 remain unverified; this ONEDIR is interim until UI-Motion is
integrated and a joint GUI regression passes.
