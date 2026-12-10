# Stage 5 full pipeline & physical audio validation

Branch `integration/stage5-full-pipeline-validation-2026-12-11`, base
`01a6a3f5b2cf40fe5e66d995c55eccf5dd2a3c6a` (Stage 4, verified locally).
Research/validation package only - nothing here is imported by the product.
Stage 5 does not include subjective human listening (Stage 6).

## Harness

| File | Direction | Interpreter |
|---|---|---|
| `stage5_common.py` | shared paths, metrics, memory | any |
| `stage5_models.py` | A: cache inventory, completeness, SHA-256 | engine |
| `stage5_asr_mt.py` | A: real ASR -> MT E2E, WER/CER, latency | engine |
| `stage5_vad.py` | C: VAD endpoint on the real product callback | product (PySide6) |
| `stage5_latency.py` | C: compose the T0-T7 budget from artifacts | any |
| `stage5_playback.py` | D: pre-roll A/B, underrun, chunk loss, cancel | zonos |
| `stage5_t7_route.py` | B: acoustic route protocol for physical T7 | engine |
| `stage5_memory.py` | memory: 5 ZONOS load/unload cycles | zonos |
| `stage5_r03_stress.py` | E: thread-lifecycle stress | product |
| `stage5_suite_slice.py` | E: R-03 bisect slice | product |
| `stage5_publish.py` | sanitized results + SHA-256 manifest | any |

Raw artifacts (audio, logs, full JSON with test text):
`B:\Auraloom-Stage5-Runtime-2026-12-11\` - never committed. The repo holds
metrics-only summaries in `results/` (no recognized text) and
`results/ARTIFACTS_SHA256.json` for the B: files.

## Run (from `01-ПРОЕКТ`)

```powershell
# A - engine interpreter, existing HF cache, no download
$py = "$env:LOCALAPPDATA\Auraloom\engine\Scripts\python.exe"
$env:PYTHONPATH = "$PWD\experiments"
& $py experiments\stage5_full_pipeline_validation\stage5_models.py
& $py experiments\stage5_full_pipeline_validation\stage5_asr_mt.py --repeats 3

# B - physical route (audio devices, no model needed)
& $py experiments\stage5_full_pipeline_validation\stage5_t7_route.py

# C - VAD on the product callback
$env:QT_QPA_PLATFORM = "offscreen"
python experiments\stage5_full_pipeline_validation\stage5_vad.py
python experiments\stage5_full_pipeline_validation\stage5_latency.py

# D + memory - zonos interpreter
$z = "B:\Auraloom-TTS-Research-2026-12-08\env\zonos-venv\Scripts\python.exe"
& $z experiments\stage5_full_pipeline_validation\stage5_playback.py --trials 3
& $z experiments\stage5_full_pipeline_validation\stage5_memory.py --cycles 5

# E - R-03
python experiments\stage5_full_pipeline_validation\stage5_r03_stress.py --rounds 120
python experiments\stage5_full_pipeline_validation\stage5_suite_slice.py --count 53
```

## Results in one line

Real ASR+MT restored and measured (WER 0, P50 361 ms); VAD endpoint 670 ms;
pre-roll 250 ms removes the underruns at +512 ms; T7 still UNVERIFIED; R-03
still crashes in Qt6Core. See `READINESS_DECISION.md`.
