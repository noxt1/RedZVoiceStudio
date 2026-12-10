# READINESS_DECISION - Stage 5

## Verdict

**READY WITH CONDITIONS** for the research/integration scope. Never
"production ready": T7 is unverified, R-03 is still open, and the latency
targets are not met. Stage 5 alone can never declare production readiness.

## Direction matrix

| Direction | Result | Status |
|---|---|---|
| A real ASR/MT restored | whisper-large-v3-turbo + opus-mt-ru-es from the existing cache, WER/CER 0, ASR+MT P50 361 ms | **PASS** |
| B physical T7 | positive control 1.0; 28 physical endpoints, 0 accepted (best 0.409) | **UNVERIFIED / BLOCKED (route)** |
| C VAD + latency budget | VAD endpoint P50 670 ms; end-of-speech -> T6 P50 1.2-1.6 s DERIVED; T7 none | **MEASURED, TARGETS NOT MET** |
| D pre-roll / underrun | 0 ms: 65 underruns; 250 ms: 0; 500 ms: 0 with +258 ms extra; 0 chunk loss | **PASS for measurement** |
| E R-03 | 2 thread leaks found and fixed; native Qt6Core crash still reproduces (~50% of full-suite runs) | **BLOCKED** |

## What was proven

1. Real ASR and MT weights exist locally and run end-to-end (ASR->MT), with
   provenance (identical SHA-256 across stores) and no second model copy.
2. The product VAD endpoint is quantifiably the dominant latency term.
3. Pre-roll 250 ms eliminates device underruns on this stand without chunk
   loss; the cost is +512 ms to first device take.
4. Two real thread-lifecycle leaks in `LiveEngine` are fixed with regression
   tests; crash dumps went from 100 threads to 2.

## Conditions (blocking a stronger claim)

| ID | Condition |
|---|---|
| S5-C1 | Physical T7: an audible wired output or loopback capture with a proven acoustic route (owner hardware decision R-07) |
| S5-C2 | R-03: minidump + WinDbg analysis of the Qt6Core crash (separate proposal in `R03_ROOT_CAUSE.md`) |
| S5-C3 | Decide VAD `SILENCE_END` (0.6 s) versus the 500 ms goal; today the endpoint alone exceeds it |
| S5-C4 | Decide 250 ms pre-roll versus latency (it removes underruns but costs ~0.5 s) |
| S5-C5 | Long memory soak: after-unload VRAM +288 MB and RSS +574 MB over 5 cycles need more cycles to separate fragmentation from a leak |
| S5-C6 | One interpreter with ASR+MT+ZONOS to get a true single-process E2E |
| S5-C7 | Stage 6 human listening for quality - not a Stage 5 claim |

## What is not claimed

- No T7, no endpoint->T7, no full-path 500 ms.
- No production readiness, no quality judgement.
- No full-suite PASS while R-03 reproduces.
- No claim that the 10 dB noise ASR result generalizes to field noise.
