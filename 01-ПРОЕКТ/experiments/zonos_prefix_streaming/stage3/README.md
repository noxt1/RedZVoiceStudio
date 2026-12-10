# Stage 3 - isolated Zonos prefix-streaming research loop

Research only: nothing in this package is imported by the product. It builds on
the Stage 1 experiment (same experiment directory, same HF port of ZONOS3-Mini)
and adds the Stage 3 measurement loop, the paired A/B benchmark, real
cancellation scenarios, the quality pack and the soak.

Control point: `REPORTS/STAGE_1_ZONOS_PREFIX_STREAMING.md` numbers are
HISTORICAL and are re-measured here, never assumed.

## Environment

- model `Zyphra/ZONOS3-Mini-hf` revision `e39d30df560125d9c434acd5cb0e83e4c2d64e0d`
  (already installed; no downloads, no weights in the repo)
- reference `B:\Auraloom-TTS-Research-2026-12-08\audio\ref\ref10.wav`
- engine Python `%LOCALAPPDATA%\Auraloom\engine\Scripts\python.exe`
- temporary/results root `B:\Auraloom-BuildWork\tmp\stage3-zonos-prefix`
  (override with `AURALOOM_STAGE3_TMP`)

## Modules

| File | Purpose |
|---|---|
| `stage3_common.py` | run ids, T0..T9 + T5b timeline, percentiles, corpus, resource helpers |
| `stream_consumer.py` | cancellation token and the experimental playback consumer (adaptive pre-roll, bounded buffer, independent telemetry, persistent mode) |
| `streaming_loop.py` | the research loop: LM rows -> prefix decoder -> PCM -> consumer; baseline whole synthesis |
| `ab_benchmark.py` | paired A/B benchmark (30 runs per bucket per mode, cold starts, background-load subset) |
| `cancel_scenarios.py` | 8 real cancellation scenarios with four separate verdicts |
| `quality_pack.py` | SNR/seams/duration + ASR round-trip + anonymized blind WAV pack |
| `soak_stage3.py` | 30-min soak with cancels, fault phases, decoder re-init, error injection |
| `acoustic_check.py` | T7 acoustic probe (chirp + phrase) through physical output and microphone |

## Commands (engine python, from the experiment directory)

```bat
set TEMP=B:\Auraloom-BuildWork\tmp
set TMP=B:\Auraloom-BuildWork\tmp
python stage3\ab_benchmark.py --runs 30 --cold 5 --bg-runs 5
python stage3\cancel_scenarios.py
python stage3\quality_pack.py
python stage3\soak_stage3.py --minutes 30
python stage3\acoustic_check.py
python -m unittest tests.test_stage3_prefix -v
```

Disable switch: `AURALOOM_ZONOS_PREFIX_EXPERIMENT=0` (nothing runs).

## Outputs

- whole runs / WAVs / raw CSVs: `B:\Auraloom-BuildWork\tmp\stage3-zonos-prefix`
- committed summaries: `stage3/results/*.json`, `*.csv`, listening protocol
