# MEMORY_SOAK_RESULTS - Stage 5.1, Direction E

- Date: 2026-12-11
- Harness: `experiments/stage5_full_pipeline_validation/stage5_memory.py`
  (existing Stage 5 harness, not modified)
- Interpreter: `B:\Auraloom-TTS-Research-2026-12-08\env\zonos-venv`
  (torch 2.11.0+cu128, RTX 5080 16 GB)
- Model: ZONOS3-Mini from the existing Hugging Face cache (read-only)
- Command:

```
$env:AURALOOM_STAGE5_OUT="B:\Auraloom-Stage5.1-2026-12-11\memory_soak"
python experiments\stage5_full_pipeline_validation\stage5_memory.py --cycles 20
```

- Raw: `B:\Auraloom-Stage5.1-2026-12-11\memory_soak\raw\memory_stability.json`,
  log `...\memory_soak_20cycles.log` (exit 0, no errors)

## 1. Result (20 load/unload cycles, each with a short generation)

| Metric | Value |
|---|---|
| Cycles completed | **20/20** |
| Cold load, ms | P50 **1144.7**, P90 **1197.5**, min 1096.1, max 2677.7 |
| VRAM after unload, MB | 3109, 3143, 3199, 3259, 3393, 3431, 3567, 3803, 3831, 3924, 3986, 4024, 4074, 4107, 4143, 4183, 4223, 4257, 4293, **4333** |
| VRAM growth after unload | **+1224 MB** over 20 cycles (~61 MB/cycle, monotonic) |
| VRAM peak during generation | ~7.0-7.2 GB (load 1.1-1.2 s, 7 chunks per cycle) |
| RSS after unload, MB | 9224.8 -> 9875.6; **+650.8 MB** (first cycle +546.6, remaining 19 cycles ~+104) |
| Threads after unload | 59 -> 55 (no growth; no unclosed threads observed) |
| Errors / crashes | none; every cycle produced 7 chunks |

## 2. Interpretation

- **VRAM does not return to its baseline after unload.** The after-unload
  driver line rises monotonically for all 20 cycles. This is consistent with
  either a real leak or CUDA allocator fragmentation/caching; the harness
  cannot distinguish them (`torch.cuda.empty_cache()` and `ipc_collect()` are
  already called). The Stage 5 5-cycle run showed the same trend (+288 MB),
  so this is not new, but 20 cycles make it clearly monotonic.
- **RSS** jumps once on the first load and then grows slowly (~100 MB over 19
  cycles) - also not flat, but smaller in relative terms.
- Load time is stable, so the growth is not slowing the model down yet.
- **Not covered by this harness:** PCM queue accumulation, cancellation
  result, Engine state after each cycle, and leaks after a cancelled job.
  Those are UNVERIFIED here. A cancellation-aware soak remains to be written.

Verdict: **FAIL for "no gradual VRAM growth"** - growth is measured and
reproducible; whether it is a leak or fragmentation is not established.
Owner/engineering decision needed before calling memory stable.

## 3. Pre-roll 250 ms - separate evaluation, NOT adopted

Raw: `experiments/stage5_full_pipeline_validation/results/playback_preroll.json`
(Stage 5, real callback ledger on CABLE, 3 requests per setting).

| Pre-roll, ms | Underruns total | request -> first device take, P50 ms | T6/TTFA P50 ms |
|---|---|---|---|
| 0 | 65 | 248.5 | 210.0 |
| 100 | 5 | 611.1 | 206.4 |
| 150 | 9 | 610.4 | 211.7 |
| **250** | **0** | **760.7** | 212.4 |
| 500 | 0 | 1018.6 | 213.5 |

Trade-offs:

- 250 ms is the smallest tested pre-roll with **zero** underruns, but it adds
  ~512 ms to the first device take compared with no pre-roll (248.5 -> 760.7 ms
  P50). That competes directly with the <=500 ms latency goal, which is not
  achieved anyway.
- 100 ms removes 92% of underruns at ~+363 ms; the relation is not linear
  because the threshold gates when the stream is allowed to start.
- The harness feeds 44.1 kHz into a 48 kHz sink without resampling, so the
  underrun numbers are an upper-bound stress, not exactly the product path
  (NIGHT_PHYSICAL_AUDIO_AUDIT, Stage 5 limits).
- Pre-roll 250 ms stays a **measured option, not a product default**. The
  owner decides whether latency or underruns win (S5-C4 / R-07 context).
