# PACKAGED_BUILD_VALIDATION - Stage 5.1, Direction C

Real ONEDIR build from this branch (not the source tree). A file being present
in the archive is **not** accepted as proof that it is used at runtime.

- Date: 2026-12-11
- Branch: `fix/stage5-1-runtime-stabilization-2026-12-11`
- Build interpreter: `C:\Python314\python.exe` 3.14.7, PyInstaller 6.22.3
- Final build: `B:\Auraloom-Stage5.1-2026-12-11\packaged_build_final\dist\Auraloom\`
  (`Auraloom.exe` + `_internal\`), log `...\packaged_build_final\pyinstaller.log`
  (exit 0). An earlier build (`packaged_build\`) made before the last two
  engine edits is kept, not deleted.
- Engine interpreter: `C:\Users\cyril\AppData\Local\Auraloom\engine\Scripts\python.exe`
  (3.12.9, torch 2.11.0+cu128, CUDA 12.8, RTX 5080)

Command (existing build system, spec unmodified; `--distpath/--workpath`
point at B: because `AURALOOM_BUILD_DIR` is honoured only by `build_kit.py`,
not by the PyInstaller spec):

```
cd 01-ПРОЕКТ
python -m PyInstaller --clean --noconfirm ^
  --distpath B:\Auraloom-Stage5.1-2026-12-11\packaged_build_final\dist ^
  --workpath B:\Auraloom-Stage5.1-2026-12-11\packaged_build_final\build ^
  app\auraloom_qa.spec
```

## 1. Item-by-item evidence

| Item | Evidence | Status |
|---|---|---|
| `synth_scheduler.py` included | `_internal\tools\synth_scheduler.py` exists in the final build | PASS (presence) |
| Engine starts from the built app | `_internal\tools\live_translate.py` run with the engine interpreter: `boot`, protocol 3 | PASS |
| IPC v3 works | `ping` -> `pong` with `protocol: 3`; JSON-lines v3 | PASS |
| M3 scheduler really used | `health` reply: `"scheduler": {"worker_alive": true, "max_queue": 8, ...}`; real `speak` jobs produce `cmd_accepted` and `cmd_done` from the worker | PASS |
| No silent inline path | `_internal\tools` copied to temp with `synth_scheduler.py` deleted -> `ImportError: synth_scheduler.py обязателен ... Inline-синтез как fallback удалён (D-31)`, exit 1, no boot | PASS |
| Runtime uses the bundled tools | `app/studio_paths.py:tool_path()` searches `resource_dir()` = `sys._MEIPASS` = `...\Auraloom\_internal`; the engine above was launched from exactly that directory | PASS |
| GUI executable starts | `Auraloom.exe` with `QT_QPA_PLATFORM=offscreen`: alive after 20-25 s, then stopped by the operator | PASS (boot only) |
| Model load/unload | Scripted IPC: `load` -> `ready` in 19579 ms; `quit` unloads and exits | PASS |
| Outgoing translation | `speak "Hola, amigo."` seq 1 -> chunks + `done` (1116 ms) | PASS |
| Incoming speech | `incoming_speak "Привет, друг."` seq 2 -> `incoming_queued`, `incoming_chunk`s, `incoming_done` (993 ms) | PASS |
| Incoming + outgoing simultaneously | `speak` seq 3 then `incoming_speak` seq 4 immediately: both completed, **0 busy events** | PASS |
| Stop and restart | `stop` -> `stop_receipt`; new `speak` seq 5 -> `done` (1184 ms) | PASS |
| Engine exits without hung processes | `quit` -> process exit code 0 within the timeout | PASS |

Final runtime record:
`B:\Auraloom-Stage5.1-2026-12-11\packaged_runtime_final\packaged_runtime.json`
and `driver.log` (final) plus `packaged_runtime\` (pre-final build).

## 2. Limits

- The GUI check proves only that the frozen executable boots headless; it does
  not exercise audio devices, QML interaction or a real user flow.
- The engine runtime check drove the real IPC and the real TTS/ASR/MT stack on
  the GPU, but under the engine interpreter with the packaged `tools/` tree;
  it is not a full GUI-driven product session.
- No model weights or user caches were modified; the engine read the existing
  Hugging Face cache and a bundled reference WAV.
