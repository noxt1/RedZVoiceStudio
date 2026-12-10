# Stage 4 runtime integration & real-path validation - harness

Integration of the agreed Wave 2 contracts with the real ZONOS3-Mini backend.
Research/integration code only - **nothing here is imported by the product**.

## Environment

- Repo: `C:\Users\cyril\Downloads\123\redz_mx_soundboard`
- Branch: `integration/stage4-runtime-validation-2026-12-10`, base `bf4ac2f`
- Zonos runtime: `B:\Auraloom-TTS-Research-2026-12-08\env\zonos-venv\Scripts\python.exe`
  (Python 3.12.14, torch 2.9.1+cu128, transformers 4.57.3, `zonos3` 0.1.0)
- GPU: RTX 5080 16 GB (WDDM, shared with other desktop apps)
- ffmpeg: `B:\Auraloom-TTS-Research-2026-12-08\tools\ffmpeg` (prepended to PATH by `stage4_common.setup_env`)
- HF cache: `B:\Auraloom-TTS-Research-2026-12-08\models\hf` (offline; no downloads)
- Artifacts: `B:\Auraloom-Stage4-Runtime-2026-12-10` (never in the repo)

## Code

| File | Purpose |
|---|---|
| `zonos3_stream_backend.py` | `TTSBackend` (I-01) adapter over upstream ZONOS3-Mini; three modes `prefix`/`streaming`/`baseline` |
| `stage4_common.py` | corpus, percentiles, GPU sampling, shared model, backend factory |
| `stage4_bench.py` | comparative latency benchmark (3 modes, alternating order, cold starts) |
| `stage4_conditioning.py` | conditioning-cache scenarios on the real backend |
| `stage4_gpu_memory.py` | VRAM per phase: allocated / reserved / driver |
| `stage4_playback.py` | real device playback, T6 ledger, cancel during playback |
| `acoustic_route.py` | T7 route validation: CABLE loopback positive control + speaker->mic chirps |
| `stage4_quality.py` | objective quality proxies + blind listening pack |
| `stage4_e2e.py` | Mode A/B status and the TTS->playback segment (ASR/MT blocked) |
| `stage4_soak.py` | 100 requests, 20 profile switches, 10+10 cancels, 5 unload/reload |
| `test_stage4_adapter.py` | L1/L2 adapter tests against stub model pieces (no GPU) |

## Run (from `01-ПРОЕКТ`)

```powershell
$py = "B:\Auraloom-TTS-Research-2026-12-08\env\zonos-venv\Scripts\python.exe"
$env:PYTHONPATH = "$PWD\experiments"
& $py experiments\stage4_runtime_validation\stage4_bench.py --runs 5 --cold 3
& $py experiments\stage4_runtime_validation\stage4_conditioning.py
& $py experiments\stage4_runtime_validation\stage4_gpu_memory.py
& $py experiments\stage4_runtime_validation\stage4_playback.py --trials 5 --skip-acoustic
& $py experiments\stage4_runtime_validation\acoustic_route.py
& $py experiments\stage4_runtime_validation\stage4_quality.py
& $py experiments\stage4_runtime_validation\stage4_e2e.py
& $py experiments\stage4_runtime_validation\stage4_soak.py
& $py -m unittest discover -s experiments\stage4_runtime_validation -p "test_*.py" -t . -v
```

No weight file is added to the repository; no HF cache is duplicated.
