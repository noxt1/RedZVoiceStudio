# STAGE4_READINESS_DECISION

## Verdict

**READY WITH CONDITIONS** - the Wave 2 contracts are integrated with the real
ZONOS3-Mini backend and validated where this stand allows; the real-path E2E
(T0->T7), physical T7 and the human listening gate remain unproven and block
any production claim.

Never "PRODUCTION READY": the corresponding checks (full E2E, T7, human
quality) are not done. Even a "production candidate" would not be a commercial
release permission (licences, voice rights and Stage 7 gates are separate).

## What was proven here

1. A real `TTSBackend` (I-01) implementation over real ZONOS3-Mini weights,
   with real `AudioChunk`s emitted before phrase end (prefix TTFA P50 285 ms
   vs 2 448 ms whole-clause; 540 warm runs, 0 errors).
2. Conditioning is text-independent (identical 192-d embedding for different
   phrases), single-flight works, release-once works, no half entry on error.
3. GPU release is real (driver 6 205 -> 3 077 MB after unload; 5 stable reload
   cycles; no uncontrolled growth).
4. Device-level T6 measured (P50 255,6 ms from request start on CABLE).
5. Soak: no latency growth, no task growth, no lease leak, recovery works.
6. Cancellation at every operable point except process shutdown.

## Conditions (blocking)

| ID | Condition | Blocks |
|---|---|---|
| C1 | Restore ASR and MT weights locally and measure endpoint->T6/T7 (Mode A and Mode B, with VAD endpoint delay counted) | any E2E latency claim, any 500 ms assessment |
| C2 | Prove an acoustic route and measure physical T7, or have the owner accept T6 as a ceiling explicitly | T0->T7, endpoint->T7 |
| C3 | Run the blind listening pack (36 clips) with the owner's scores | human quality gate (currently OPEN, not PASS or FAIL) |
| C4 | Integrate adaptive pre-roll / M-05 buffer before device playback is used in production | underrun-free playback (165 underruns measured without pre-roll) |
| C5 | Coordinator decision on the conditioning key split (voice key without text) | cache correctness/space |
| C6 | Separate R-03 investigation (`0xC0000005`) | full-suite green claim |
| C7 | A second listener set / criterion scores for Prefix | production inclusion of Prefix (human gate `INCONCLUSIVE`) |

## What is not claimed

- No T7, no endpoint->T7, no full E2E, no VAD delay.
- No quality superiority of Prefix; no production status for Prefix.
- No production-ready CUDA cache; no approved 512 MB budget.
- No full-suite PASS (R-03).
- No ASR/MT/INTONATION metrics that were not run.

## Next step

C1: on a machine with the ASR/MT weights, run `stage4_e2e.py` in Mode A with
prepared recordings and Mode B with the microphone, counting the VAD endpoint,
then repeat the T6/T7 protocol with a proven route. In parallel the coordinator
can decide C5 (cache key split) and start the separate R-03 investigation.
