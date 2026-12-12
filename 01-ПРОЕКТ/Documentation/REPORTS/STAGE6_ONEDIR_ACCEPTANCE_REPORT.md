# STAGE 6 - ONEDIR Acceptance (full build + installed GUI)

| Field | Value |
|---|---|
| Date | 2026-12-12 |
| Branch | `verify/stage6-onedir-acceptance-2026-12-12` (created from the verified HEAD; no merge, no push) |
| Commit | **`e1e1741179dbcd4d897a53d372046419a1df9453`** (`e1e1741`, verified as the real HEAD before work; nothing committed after it) |
| `main` | untouched (`9fc19e4`) |
| App version | **`2026.12.10-rc5.13`** (`01-ПРОЕКТ/app/branding.py`) |
| ONEDIR | `B:\Auraloom-Stage6-ONEDIR-Acceptance-2026-12-12\package\Auraloom` |
| Delivery archive | `B:\Auraloom-Stage6-ONEDIR-Acceptance-2026-12-12\delivery\` (see §3) |
| SHA-256 (archive) | `12187f439b09dd981a8d6cd9effb807b2c07f6d376ccb5491b825c804bedd46f` |
| Verdict | **READY WITH CONDITIONS** (see §12) |

This is the first **full ONEDIR** acceptance of the Stage 6 integration. The Stage 6
report (`STAGE6_ENGINE_INTEGRATION_2026-12-12.md` §8.6) explicitly left the ONEDIR
build `UNVERIFIED`; it is covered here.

---

## 1. Method and honesty rules

- Facts come from builds, runs and hashes; anything not executed is marked
  `UNVERIFIED` instead of being assumed.
- The physical microphone / VB-CABLE / game route was **not** tested: it is a
  separate user acceptance test and is not replaced by any automated result.
- The real installed GUI was started (`Auraloom.exe`), and the switching matrix
  was driven through the shipped QML UI with real mouse events (`QTest`) using
  the matching source controllers (the frozen exe keeps them in its PYZ). Where
  the physical click was not delivered by the window system, the report says so
  and the QML signal was invoked instead.
- No model weights and no user data were copied into the package; the live
  installation was only read.

## 2. ONEDIR composition (Part A)

Reproducible build (scripts and logs stay on B:):

1. `pyinstaller --clean --noconfirm --distpath <pkg> --workpath <work> app/auraloom_steam.spec`
   (PyInstaller 6.22.3, Python 3.14.7, ONEDIR; `--onefile` is forbidden: LGPLv3 Qt).
2. Engine runtime copied from the verified archive engine
   (`02-АРХИВ/Auraloom-previous/engine`) through
   `tools/packaging_rules.iter_engine_files` (same set as the installer payload):
   portable Python 3.12.9 + site-packages, 21,696 files / 4.84 GiB.
3. Streaming Engine seed artifact: `components/seed/engine.streaming/`
   (`auraloom_stream-1.0.0.zip` + component manifest; no weights).
4. Manifests: `manifests/BUILD_MANIFEST.json` (every file and size),
   `engine-pip-freeze.txt`, `app-requirements.txt`, `README-ONEDIR.md`.

Final package: **24,890 files, 5.12 GiB**, plus the delivery archive. (An
intermediate manifest listed 28,450 files because the engine writes
`__pycache__` into the install tree while running; those 3,560 runtime files
were removed before delivery - see D-7. The delivered archive matches the
cleaned package file-for-file.)

### Composition fixes required by this acceptance

The Stage 6 runtime was **not shipped** by the ONEDIR spec at `e1e1741`:

| Defect | Fix in this branch |
|---|---|
| `tools/streaming_host.py`, `stream_component_loader.py`, `streaming_engine_integration.py`, `streaming_engine_smoke.py` missing from `APP_TOOL_FILES` | added |
| `tools/zonos_prefix/` (Prefix Streaming) not packaged | `APP_TOOL_PACKAGES` mechanism |
| bundled `auraloom_stream` not in the bundle | included under `stream_pkg/` |
| `_internal` on the engine `sys.path` made the 3.12 engine import the app's 3.14 `_socket.pyd` -> `Module use of python314.dll conflicts` (engine died on `load`) | `stream_pkg/` layout + loader preference; integration tool resolves the same root |

Regression tests added: `tests/streaming/test_stream_component_loader.py`,
`tests/test_packaging_rules.py::test_3b...`.

## 3. Build integrity

| Check | Result |
|---|---|
| Mandatory files (exe, `_internal` tools, `auraloom_stream`, `zonos_prefix`, QML, LICENSES, `engine/python/python.exe`, torch, faster-whisper, TTS) | **PASS** (all present) |
| PyInstaller hidden-import / DLL warnings in the final log | none |
| Engine imports (`torch 2.11.0+cu128`, `cuda True`, faster-whisper 1.2.1, numpy) | **PASS** |
| `tools/ci_release_gate.py --bundle` | **PASS (5/5)** |
| `tools/check_distribution.py --dist` | **PASS** |
| Model weights in the package | none (only runtime assets: Silero VAD ONNX, librosa msgpack, sentencepiece models) |
| User data in the package | none |
| Full test suite (`unittest discover -s tests`) | **1,582 OK, 1 skip** |

Delivery archive (single stored ZIP64, `MANIFEST.json` + `SHA256SUMS.txt`):
`B:\Auraloom-Stage6-ONEDIR-Acceptance-2026-12-12\delivery\Auraloom-2026.12.10-rc5.13-stage6-onedir-e1e1741-20261212-124451\Auraloom-2026.12.10-rc5.13-stage6-onedir-e1e1741-20261212-124451.zip`
(5,507,391,034 bytes; 24,890 files)
- SHA-256: **`12187f439b09dd981a8d6cd9effb807b2c07f6d376ccb5491b825c804bedd46f`**

## 4. Launch results

| Check | Result |
|---|---|
| `Auraloom.exe` launches from the ONEDIR (isolated user data) | **PASS** - window opens, Qt UI loads |
| All 7 pages open by real clicks (Главная/Перевод/Голос/Модели/Настройки/История/Фразы) | **PASS** (`section` changes recorded) |
| Engine Host starts from the GUI button (`Запустить движок`) | **PASS** - `STOPPED -> LOADING -> READY` in 13-28 s |
| IPC v3 boot / ping / status | **PASS** (`protocol: 3`) |
| Streaming host enabled in the engine (`AURALOOM_STREAMING_ENGINE=1`) | **PASS** (`enabled=True`, no error) |
| Installed models load (ASR, MT, Zonos) | **PASS** (`ready load_ms≈10 300`, TTS READY) |
| Clean exit | **PASS** (WM_CLOSE -> process exits; engine `shutdown_receipt`, exit 0) |

## 5. GUI results (Part B, isolated user-data area)

Isolated area: `B:\...\userdata\Local\Auraloom` (a copy of the live workspace was
used as test data; the live installation was never modified).

| Item | Result |
|---|---|
| Selected vs Active vs Ready | shown separately (`ttsEngine`, `ttsActiveEngine`, `ttsReadyEngine`) - **PASS** structurally, see D-3 |
| Zonos Full -> Qwen 0.6B | **PASS** (LOADING -> WARMING -> READY, `modes=['full']`) |
| Qwen -> back to Zonos | **FAILED in two sessions**: TTS stuck `SELECTED`, engine `ERROR`, `движок остановился`, no automatic recovery |
| Full <-> Prefix on Zonos | **PASS** (`mode=prefix` READY, then `mode=full` READY, same active engine, no restart) |
| TTS provider list | 4 providers listed (Qwen 0.6B/1.7B, Zonos, MOSS) |
| Unavailable model | **NOT REACHED** - all listed TTS models report installed; the failed engine state blocked the MOSS attempt |
| ASR selection | one ASR model installed and active; the card offers only "Проверить" - actual ASR switch **UNVERIFIED** |
| MT selection | no MT provider switch in the GUI (only the MT.Marian component card); MT directions are shown - all installed except `it->ru` |
| Hardware profiles Auto/Light/Balanced/Quality/Custom | present in `auraloom_stream.profiles`; **not exposed in the GUI**. Resolved on this machine: all five available, Auto -> Balanced (prefix), Balanced -> prefix, Quality/Light -> full |
| Component card (Settings) | update runs after the fix below: compatibility/integrity/health/integration/control PASS, `1.0.0 ACTIVE` - but in a **temp registry** (D-2) |

## 6. Model switching summary

- TTS switch to a different provider: **PASS** (Qwen 0.6B, real GUI, no restart).
- Return to the previous provider: **FAILED** in two sessions (engine error state).
- TTS mode Full/Prefix: **PASS**.
- ASR/MT switching: **UNVERIFIED / not exposed** (see above).
- One hard engine-process exit during a Qwen load was seen once (`stderr` empty);
  it did not reproduce in three later attempts.

## 7. Component Lifecycle on the installed app (real, not the GUI temp root)

Run with the **packaged** tool and the **packaged** engine python against
`B:\...\userdata\lifecycle-final`:

| Mode | Result |
|---|---|
| Update 0.9.0 -> 1.0.0 | **COMMITTED**, all stages PASS (compatibility, integrity, SHA-256, health:artifact_integrity, health:import_contract_session, process_restart, activation, integration, control_operation) |
| Manual restore of the previous version | **PASS** - 1.0.0 committed, then `RollbackManager.restore` -> 0.9.0 RESTORED, rollback smoke OK |
| Broken candidate (1.0.1-bad) | health FAIL -> transaction FAILED -> **automatic rollback PASS** -> previous 1.0.0 RESTORED |

"Does not reinstall the whole application": during a component update the application
file set is unchanged (see §8) - only the component registry/artifact changes.

## 8. Data preservation (independent control data, not the UI message)

Hashes of the filesystem before/after one component update, with no other app activity:

| Area | Before -> After |
|---|---|
| User workspace (settings, profiles, phrases, audio config; 678 files) | **identical** (0 added, 0 removed, 0 changed) |
| Application source files in `_internal\tools` (33 `.py`) | **identical** |
| Model cache (HF hub, 493 entries incl. timestamps) | **identical** |

The GUI-driven changes observed earlier (e.g. `ui_settings.json` when a TTS is selected)
are normal user-data evolution from using the app, not component-update effects.

## 9. Engine operation on real models (packaged engine, IPC v3)

`experiments/stage5_2_packaged_verification/verify_engine_ipc.py` run against the
ONEDIR engine and `_internal/tools/live_translate.py`:

| Check | Result |
|---|---|
| boot IPC v3, ping, M3 scheduler | PASS |
| model load / unload / reload | PASS (10.3 s, 5.3 s) |
| TTS status | PASS (zonos3-mini READY) |
| outgoing (ASR->MT->TTS) | PASS |
| incoming (text -> TTS) | PASS |
| both simultaneously | PASS |
| stop + restart | PASS |
| clean exit | PASS (exit 0) |

Stage 6 streaming checks (`set_tts` full/prefix, both directions, cancel, telemetry):
**14 PASS, 1 UNVERIFIED** - routing counters were not exposed in the status snapshot
shape used; the per-request metrics do prove routing: outgoing sink `cable_out`,
incoming sink `monitor_out`, 0 privacy violations, cancel reason `TtsCancelled`.
Full synthesis and Prefix streaming both completed end-to-end.

An input-specific finding: `ru_l1_out.wav` gives empty ASR while `prompt_01/02.wav`
transcribe fine - bad input, not a package defect.

## 10. Defects found

| ID | Severity | Defect | Status |
|---|---|---|---|
| D-1 | high | Stage 6 runtime missing from ONEDIR (modules, `zonos_prefix`, `auraloom_stream`) | **fixed** |
| D-1b | high | `_internal` on engine `sys.path` -> `python314.dll conflicts`, engine died on load | **fixed** |
| D-1c | medium | GUI component card parsed multi-line JSON as JSON-lines (`'str' object has no attribute 'get'`) | **fixed** |
| D-2 | medium | GUI component card updates a **temp registry** (`%TEMP%\auraloom-component-*`), not `%LOCALAPPDATA%\Auraloom\components`; the installed component is not changed | open (product decision) |
| D-3 | medium | `ttsStatusText` reports the **selected** engine as ready while another is active ("Qwen3-TTS 0.6B готов" with active Zonos) | open |
| D-4 | medium | after selected != active with state READY, `setTtsEngine(selected)` is a no-op (early return) - the user cannot retry that selection | open |
| D-5 | high | after switching Qwen -> Zonos the engine state became ERROR and TTS stayed SELECTED; no automatic recovery or restart | open |
| D-6 | high | one hard engine exit during Qwen load (no traceback, empty stderr) | open, not reproduced |
| D-7 | low | engine writes `__pycache__` into the install tree (`_internal\tools`) | open |
| D-8 | low | Settings component button sits under the bottom bar; a physical click is not delivered | open (signal invoked) |
| D-9 | low | hardware profiles are not exposed in the GUI | open |

## 11. Remaining UNVERIFIED

1. Physical microphone / VB-CABLE / game route, PTT, real audio devices (separate user acceptance test).
2. T7 latency on the integrated path and on the owner's headset; no 500 ms claim.
3. Human listening of this build; the Human Listening Gate stays `INCONCLUSIVE`.
4. ASR switching with a second installed ASR model; MT provider switching in the GUI (not exposed).
5. MOSS unavailable-model behaviour in a live UI session (blocked by D-5).
6. Automatic recovery after the D-5 engine error state.
7. Mid-clause cancellation of a running Zonos generation (cooperative only).
8. Host-memory floor creep attributed to the ASR native allocator (no 60-min plateau proof).
9. Routing counters in the streaming status snapshot (metric sinks verified instead).
10. Cross-version update of the app installer itself.

## 12. Readiness for user testing

What works on the installed ONEDIR: engine host and IPC v3, real ASR/MT/TTS models,
outgoing/incoming/both, Full and Prefix TTS modes, cancellation and telemetry,
Component Lifecycle update/rollback/failure with proven data preservation, GUI
navigation and engine start, and a working Qwen switch.

What must not be promised: switching back to Zonos after Qwen in a live session
(D-5), automatic recovery after an engine error, and the GUI component card
actually updating the installed component (D-2).

**Verdict: READY WITH CONDITIONS** - suitable for owner testing of the main flows,
but D-5 (TTS return switch / no recovery) and D-2 (GUI component target) should be
fixed before calling the installed GUI acceptance complete.
