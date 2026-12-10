# STAGE4_OPEN_RISKS

Open risks after the Stage 4 runtime integration. Each entry separates fact
from assumption and says what would settle it. Status vocabulary: `OPEN`,
`MONITORING`, `DEFERRED`, `BLOCKED`.

| ID | Fact | Risk | What would settle it | Status |
|---|---|---|---|---|
| S4-R01 | The fifine microphone hears none of the physical outputs (max correlation 0,0055 vs 0,8 threshold; digital loopback control 1,0). | Physical T7 cannot be measured; T0->T7 and endpoint->T7 stay unverified. T6 must never be substituted. | A wired low-latency output plus a proven acoustic route (owner hardware decision, project R-07). | `DEFERRED` |
| S4-R02 | faster-whisper and opus-mt weights are 0-byte placeholders in the local HF cache; downloads are not allowed in this task. | Full E2E (ASR, MT, VAD endpoint) is blocked; endpoint->T6/T7 and VAD delay cannot be measured. | Restore the model weights locally (owner) and rerun `stage4_e2e.py`. | `BLOCKED` |
| S4-R03 | `ConditioningKey` contains `text_hash`, but the Zonos voice artifact is text-independent (measured: identical embedding for different phrases). | Every phrase can create a duplicate cache entry; budget pressure and false misses. | Coordinator decision: split voice conditioning key (no text) from text-dependent generation state. Additive, no contract break. | `OPEN` |
| S4-R04 | Device playback without pre-roll starves: measured underruns in the initial playback trials while the prefix chunks ramp 1,2,4,8,15 frames. | Audible gaps on the real path. | M-05 adaptive buffer / pre-roll (`ChunkPolicy.start_threshold_ms`) integrated and re-measured. | `OPEN` |
| S4-R05 | Upstream `synthesize` exposes no cancel token; the adapter cancels at chunk boundaries only. | Cancel latency bounded by the in-flight row/decode, not instant. | Upstream row-level cancel hook or scheduler preemption at chunk boundaries (M-04). | `MONITORING` |
| S4-R06 | Cold start after a reload pays the JIT/capture cost; in the fixed-order benchmark the first mode measured bears it. | A naive cold comparison is order-biased. | `stage4_cold.py` rotates the order; report first-after-reload separately from warm-process. | `MONITORING` |
| S4-R07 | 512 MB conditioning budget is not approved; measured artifact is 768 B (host). CUDA domain delta was +246 MB reserved, 0 MB allocated. | Any budget number would be invented. | A per-backend measurement in a declared domain before setting a budget. | `OPEN` |
| S4-R08 | The reference-codes conditioning path of upstream imports `fcntl` and fails on Windows. | Only the embedding conditioning path is available here. | A Windows-compatible upstream port or Linux runtime for that path. | `DEFERRED` |
| S4-R09 | Full product suite intermittently crashes with `0xC0000005` (pre-existing, separate task). | A full-suite green claim is unreliable. | Separate investigation (WER dump, bisect). Stage 4 only records occurrences. | `DEFERRED` |
| S4-R10 | One machine, one GPU shared with desktop apps, one reference voice, synthetic benchmark corpus (9/18/9 per bucket after dedup). | Numbers are not guarantees; bucket counts are below the requested 10/10/10. | A second machine and a wider corpus decided by the owner. | `MONITORING` |
| S4-R11 | Prefix TTFA advantage is measured; human preference is `INCONCLUSIVE` (Stage 3.1, unchanged). | TTFA alone cannot justify production Prefix. | Human listening gate with more listeners and criterion scores. | `OPEN` |
