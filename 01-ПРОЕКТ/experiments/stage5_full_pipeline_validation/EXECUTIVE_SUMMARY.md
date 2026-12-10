# EXECUTIVE_SUMMARY - Stage 5

Branch `integration/stage5-full-pipeline-validation-2026-12-11` from the
verified Stage 4 base `01a6a3f`. Full detail: `READINESS_DECISION.md`,
`TEST_RESULTS.md`, `R03_ROOT_CAUSE.md`.

## Verdict

**READY WITH CONDITIONS** - the research results are real and reproducible,
but T7 is unverified, R-03 is open and no latency target is met. Never
production-ready from Stage 5 alone.

## The five directions

- **A - real ASR/MT (PASS).** The cache was not empty: the C: user cache is
  symlinked to a shared blob store and is complete today. faster-whisper
  large-v3-turbo (CUDA fp16) and opus-mt-ru-es ran 11 stimuli x 3 repeats with
  **WER/CER 0** on short, medium, long, paused and 10 dB-noise Russian.
  **ASR+MT P50 360.7 ms** (P90 673). No download, no copy, no fallback model.
- **B - physical T7 (UNVERIFIED).** The measurement works (digital positive
  control 1.0) and one speaker route is repeatably heard at ~0.4, but nothing
  reaches the unchanged 0.8 threshold. T7 has no value; T6 is not substituted.
- **C - VAD and budget (MEASURED, TARGETS NOT MET).** The product VAD endpoint
  is **670 ms P50** after speech (`SILENCE_END=0.6 s` + 50 ms blocks), which
  alone exceeds 500 ms. End-of-speech -> T6 is **1.2 s (short) to 1.6 s (long)
  P50**, derived from measured stages in separate interpreters.
- **D - pre-roll (PASS for measurement).** Without pre-roll 65 underruns in 3
  requests; 100/150 ms reduce to 5/9; **250 ms: 0**; 500 ms: 0 but +258 ms
  wasted. Zero chunk loss/duplication in all configurations. Cost of 250 ms:
  request -> first device take 249 -> 761 ms.
- **E - R-03 (BLOCKED).** Two real thread-lifecycle leaks were found and fixed
  (`auraloom-segment`, `auraloom-incoming-drain`, weakref + join, regression
  tests 3/3). The remaining crash is a native `0xC0000005` **in Qt6Core.dll
  6.12**, always in `test_peer_incoming_qt._feed`, reproducible on a 53-module
  slice but not yet root-caused (no C-level debugger on the machine).

## Tests

Full suite 5 attempts: 2 OK (1 412 tests, 1 skip), 3 crashes (same known
R-03). Targeted modules 24 + 3 + 57 OK. No test was disabled and no assertion
weakened.

## Memory

5 ZONOS load/unload cycles: cold load P50 1 137 ms, threads stable 56-60,
peak ~6.3 GB VRAM. After unload VRAM grew +288 MB and RSS +574 MB (RSS
plateaus after cycle 1) - residual, recorded as a condition, not hidden.
