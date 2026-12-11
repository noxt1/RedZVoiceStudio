# STAGE5_2_PACKAGED_VERIFICATION - R-03 timer fix and TTS memory in a real ONEDIR build

## 1. Identity

| Field | Value |
|---|---|
| Base commit | `38eb5d922002823ab8ea97f081dcb759a7ea1af6` (branch `fix/stage5-2-r03-memory-2026-12-11`, verified `git rev-parse`) |
| Branch | `verify/stage5-2-packaged-2026-12-11` (created from `38eb5d9`; this report is committed on it) |
| `main` | `9fc19e4` - untouched, no push, no merge |
| App version | `2026.12.10-rc5.13` (`app/branding.py`) |
| OS / GPU | Windows 11 x64, RTX 5080 16 GB |
| GUI interpreter | `C:\Python314\python.exe` 3.14.7, PySide6 6.12.0 |
| Packager | PyInstaller 6.22.3 |
| Engine used | `02-АРХИВ\Auraloom-previous\engine` (the engine the current test bundle ships) via a junction next to the EXE; Python 3.12.9, torch 2.11.0+cu128 |

`GPT_HANDOFF.md` does not exist in this repository; `Documentation/AI_HANDOFF.md`
is the handoff document and was read instead. `Documentation/README.md`,
`AGENTS.md`, `ROADMAP.md` and `REPORTS/STAGE5_2_R03_MEMORY_REPORT.md` were read
first.

## 2. What was built

1. **Real ONEDIR build** with the project's own spec, nothing in the repository:

   ```bat
   cd 01-ПРОЕКТ
   set AURALOOM_BUILD_DIR=B:\Auraloom-Packaged-Verify-2026-12-11\build
   set TEMP=TMP=B:\Auraloom-Packaged-Verify-2026-12-11\temp
   set PYINSTALLER_CONFIG_DIR=B:\Auraloom-Packaged-Verify-2026-12-11\pyi-cache
   C:\Python314\python.exe -m PyInstaller --noconfirm --clean ^
       --distpath B:\Auraloom-Packaged-Verify-2026-12-11\dist ^
       --workpath B:\Auraloom-Packaged-Verify-2026-12-11\work app\auraloom.spec
   ```

   Result: `B:\Auraloom-Packaged-Verify-2026-12-11\dist\Auraloom\Auraloom.exe`
   (88 751 004 B) + `_internal\` (ONEDIR, exit 0). `05-...`, CURRENT/PREVIOUS
   and `04-...` were not touched.

2. **Verification-only ONEDIR** (`dist-verify`) from a byte copy of
   `app/auraloom_qa.spec` on B: whose only change is
   `runtime_hooks=[<experiments/stage5_2_packaged_verification/verify_packaged_timers_hook.py>]`.
   It lets the frozen app run the AppState timer check in-process and exit.
   The repository spec is unchanged.

3. **Engine next to the EXE**: junction `dist\Auraloom\engine` ->
   `02-АРХИВ\Auraloom-previous\engine` (read-only; `PYTHONDONTWRITEBYTECODE=1`,
   `HF_HUB_OFFLINE=1`, `TRANSFORMERS_OFFLINE=1`; workspace redirected with
   `AURALOOM_WORKSPACE`/`LOCALAPPDATA` to B:). No user data, no model changes.

## 3. Per-item results

| # | Item | Status | Evidence |
|---|---|---|---|
| 1 | Real ONEDIR test build on B: | **PASS** | `dist\Auraloom\Auraloom.exe` + `_internal`, PyInstaller exit 0 |
| 2 | Required modules present in the built app | **PASS** | `_internal\tools\` has `tts_memory.py`, `synth_scheduler.py`, `tts_backends.py`, `live_translate.py`, `packaging_rules.py` and the `component_*` lifecycle modules; SHA-256 equal to source for the five checked files |
| 3 | Engine starts from the built app | **PASS** | `boot` event, pid 31136, from the built `_internal\tools\live_translate.py` with the engine beside the EXE |
| 4 | IPC v3 | **PASS** | `boot protocol=3`; `pong protocol=3` |
| 5 | M3 scheduler used | **PASS** | `status` -> scheduler `worker_alive=True`, `max_queue=8`; `translate` answered `cmd_accepted` with `job_id=synth-1` |
| 6 | Model load / unload / reload | **PASS** | `ready load_ms=10234`; `unloaded`; reload `ready load_ms=4854` |
| 7 | Outgoing (ASR -> MT -> TTS) | **PASS** | `translate` seq 200: accepted, `done ms=1782`, no error |
| 8 | Incoming | **PASS** | `incoming_speak` seq 101: `incoming_done ms=1214` |
| 9 | Simultaneous outgoing + incoming | **PASS** | out `done ms=1419`, in `incoming_done ms=1118`, process alive |
| 10 | Stop / restart | **PASS** | `stop_receipt`; next `speak` accepted and `done` |
| 11 | Clean exit | **PASS** | `shutdown_receipt`, engine exit code 0; verification-build process exit 0 |
| 12 | No active QTimers after `AppState.shutdown()` in the packaged process | **PASS** | frozen `Auraloom.exe`: 5 QTimers, active before `[(50), (30), (4000)]`, `active_after_shutdown=[]`, second `shutdown()` OK, process exit 0 |
| 13 | TTS load/unload memory, 20 cycles, packaged context | **PASS** (RSS note) | see §5 |
| 14 | Automated suite | **PASS** | `unittest discover`: 1434 tests, OK (skipped=1), 72.7 s, exit 0 |

Item 12 uses the same check as `tests/test_stage5_2_r03_timers.py`
(`findChildren(QTimer)` + `isActive()`), executed inside the frozen ONEDIR
process by the verification runtime hook; the result JSON records
`frozen: true` and `resource_dir` of the running bundle.

## 4. Engine run log

`B:\Auraloom-Packaged-Verify-2026-12-11\logs\engine_ipc_run.log` and
`engine_ipc_summary.json` / `engine_ipc_events.jsonl` (JSON-lines IPC trace).
All 11 engine items PASS, driver exit 0.

## 5. Memory check - 20 load/unload cycles (packaged engine + built app tools)

Raw: `B:\Auraloom-Packaged-Verify-2026-12-11\logs\tts_memory_20cycles.jsonl`,
stdout `tts_memory_run.log`. Values are after unload -> drop refs ->
`gc.collect()` -> `empty_cache()` -> `ipc_collect()` -> `gc.collect()`.

| Metric | First | Min | Max | Last | First -> last |
|---|---|---|---|---|---|
| torch allocated, MB | 9.1 | 9.1 | 9.1 | 9.1 | **0.0** |
| torch reserved, MB | 22.0 | 22.0 | 22.0 | 22.0 | **0.0** |
| per-process VRAM, MB | 335.5 | 335.5 | 335.5 | 335.5 | **0.0** |
| device free, MB | 14877 | 14877 | 14877 | 14877 | **0** |
| RSS, MB | 1578.5 | 1578.5 | 1590.2 | 1590.2 | +11.7 |
| live CUDA tensors | 0 | - | - | 0 | **0** |

Warm load 1219.8-1619.4 ms (median 1237.7), cold 6079.8 ms. Cycle 0 raises RSS
once (CUDA context/imports); cycles 1-19 add +4.8 MB total (~0.27 MB/cycle),
while every GPU metric is exactly flat. The GPU plateau is exact; RSS is
effectively flat, not mathematically zero.

`tts_memory.release_speaker_encoder_caches()` returned `[]` in this shipped
engine: the `zonos3` package is not installed there (the product loads Zonos
through HF remote code, which has no `functools.cache` on the speaker
encoder), so the guarded import finds nothing to clear. The packaged
`tts_memory.py` itself is correct: run from the same `_internal\tools` under
the zonos venv it cleared all three caches
(`mect_speaker.MECTFbankSpeakerEmbedding._get_resampler`,
`speaker_cloning.Qwen3SpeakerEmbedding._get_resampler`,
`speaker_cloning.W2VBertSVSpeakerEmbedding._get_resampler`).

## 6. Automated suite

```bat
cd 01-ПРОЕКТ
set QT_QPA_PLATFORM=offscreen
C:\Python314\python.exe -X faulthandler -m unittest discover -s tests -q
```

`Ran 1434 tests in 72.659s` - `OK (skipped=1)`, exit 0
(`B:\Auraloom-Packaged-Verify-2026-12-11\logs\suite_source_full.log`).
No test was disabled and no check was weakened.

## 7. Artifacts (all on B:)

- `B:\Auraloom-Packaged-Verify-2026-12-11\dist\Auraloom\` - stock ONEDIR build
- `B:\Auraloom-Packaged-Verify-2026-12-11\dist-verify\Auraloom\` - ONEDIR with the verification runtime hook
- `logs\`: `suite_source_full.log`, `pyinstaller_app.log`, `pyinstaller_verify_hook.log`, `pyinstaller_verify_hook_2.log`, `engine_ipc_run.log`, `engine_ipc_summary.json`, `engine_ipc_events.jsonl`, `tts_memory_run.log`, `tts_memory_20cycles.jsonl`, `packaged_timers.json`, `packaged_timers_2.json`

## 8. Limits / UNVERIFIED

- **Physical audio path** (microphone, PTT, game, VB-CABLE, headphone playback) is
  `UNVERIFIED`: outgoing used a 22.05 kHz Spanish prompt WAV resampled to 16 kHz
  as synthetic PCM, and incoming events were asserted, not listened to.
- **General GC-vs-QObject hazard** in the packaged GUI is `UNVERIFIED` - the same
  residual risk recorded in `STAGE5_2_R03_MEMORY_REPORT.md` §2.4. The specific
  `AppState` leak is fixed and proven packaged.
- **zonos3 cache-clear inside the shipped engine** is `UNVERIFIED` by
  construction (package absent); it is proven where `zonos3` is importable
  (source/venv, R-03 report) and the packaged module was checked to clear all
  three caches in that environment.
- GUI interaction was not exercised: the verification build exits after the
  in-process checks.

## 9. Verdict

**PASS** for the packaged claim: the R-03 timer fix holds in a real ONEDIR
build (5 timers, none active after `AppState.shutdown()`, clean exit) and the
20-cycle TTS load/unload check shows a flat allocated/reserved/process-VRAM
plateau with zero live CUDA tensors. Remaining items are the physical audio
path and the general GC hazard, both explicitly `UNVERIFIED`.
