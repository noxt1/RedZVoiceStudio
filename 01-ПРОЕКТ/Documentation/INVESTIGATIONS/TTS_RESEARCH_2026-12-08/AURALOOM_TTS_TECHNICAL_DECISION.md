# Auraloom TTS Technical Decision

- Date: 2026-12-08
- Repository: `C:\Users\cyril\Downloads\123\redz_mx_soundboard`, branch `perf/latency-diagnosis-2026-12-07`, HEAD `8e63854f3bb6680e7de18c170a5de032fdb9eb90` (verified).
- Inputs: the measurements in this directory (`TTS_COMPARATIVE_BENCHMARK.md`, `ZONOS_UPSTREAM_BENCHMARK_RESULTS.md`, `COSYVOICE3_BENCHMARK_RESULTS.md`, `COSYVOICE3_LANGUAGE_SMOKE_TEST.md`, `TTS_RU_ES_QUALITY_COMPARISON.md`, `TTS_REAL_PLAYBACK_MEASUREMENTS.md`, `TTS_END_TO_END_LATENCY.md`, `TTS_FINAL_LICENSE_MATRIX.md`, `AURALOOM_STREAMING_ENGINE_INTEGRATION_REVIEW.md`).
- No production code was changed; this is a recommendation, not an implementation.

## 1. Decision in one paragraph

**Keep ZONOS3-Mini as Auraloom's TTS engine, and put the engineering effort into closing the streaming gap between the installed HF port and the upstream implementation** (upstream warm TTFA 219-587 ms vs the installed port's ~1.5 s first-audible in the previous round; upstream is a genuine prefix stream with 33 ms first chunk). **Do not replace the live path with CosyVoice 3**: its measured TTFA is 2.1-6.0 s, its RTF straddles 1.0, its first chunk is 1.6-5.8 s of audio, and - decisive for Auraloom's RU→ES live path - Spanish output with a Russian reference voice was heavily accented and often not recognised as Spanish. CosyVoice remains a reasonable experimental/offline option because of its low memory footprint and good Russian intelligibility.

## 2. Why (evidence)

| Criterion | Zonos upstream | CosyVoice 3 | Weight |
|---|---|---|---|
| Live TTFA (short, P50) | 219-251 ms | 2 134-3 448 ms | decisive - the product is a live translator |
| Live TTFA (long, P50) | 447-587 ms | 3 880-6 038 ms | decisive |
| First chunk size | 33 ms | 1.6-5.8 s | decisive for perceived responsiveness |
| RTF P50 | 0.52-0.77 | 0.81-1.99 | Zonos can sustain playback, CosyVoice often cannot on short text |
| VRAM / RAM | 4.2 GB / 9.2 GB | 3.5 GB / 4.5 GB | CosyVoice better, but the product already runs Zonos in 16 GB |
| RU intelligibility (ASR CER median / mean) | 0.000 / 0.062 | 0.000 / 0.066 | - |
| ES quality from a RU reference (ASR CER median, language mismatches) | 0.000, 1/10 | 0.873, 9/10 | decisive for RU→ES |
| Licence | MIT code, Apache-2.0 weights | Apache-2.0 code and declared weights | both usable with open questions |
| Already integrated in Auraloom | yes (`zonos3-mini` default) | no | switching costs integration + legal review |

## 3. What to do next (ordered)

1. **Port the upstream prefix decoder** (`zonos3.tts.stream.PrefixDecoder` + a stateful iSTFT head from the MIT upstream repo at `77a3baf`) onto the installed HF port, behind the existing `Zonos3Backend.stream`, keeping the current clause splitter as a fallback. Acceptance: first chunk <= 200 ms of audio and TTFA < 1 s warm on the RTX 5080, measured with the same harness in this directory.
2. **Remove the per-clause restart**: condition once per phrase, reuse the codec state across clauses; measure the seam SNR.
3. **Integrate through the single-owner streaming engine** (`AURALOOM_STREAMING_ENGINE_ARCHITECTURE.md`) in the order recommended by the integration review - instrument first, then move synthesis off the IPC loop.
4. **Re-run the RU/ES quality comparison** with Zonos upstream vs the HF port before/after the decoder port; keep the blind listening pack.
5. **Re-test CosyVoice ES with a Spanish reference voice** before any further ES claim; only then decide whether it has any role.

## 4. What would change the decision

- If the prefix-decoder port proves infeasible on the HF port (UNVERIFIED today), the fallback is to keep the current port and reduce the clause length, accepting ~1.5 s TTFA.
- If a future CosyVoice checkpoint fixes ES and reaches sub-second TTFA, the comparison must be repeated - at that point the memory advantage becomes relevant.
- Legal review could change the licence ranking, but both candidates are Apache-2.0 on the weights; no measured or legal fact in this pass favours CosyVoice.

## 5. NOT MEASURED / UNVERIFIED

- The ported decoder does not exist yet; its TTFA target is a projection, not a measurement.
- Quality of Zonos for RU/ES is measured only by ASR round-trip, not by listeners; no MOS is claimed for either engine.
- The 30-minute load results are reported in the execution log; long-run stability beyond that is not measured.
- All numbers are for one GPU (RTX 5080 16 GB), one reference voice pair, fp32, Windows.
