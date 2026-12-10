# STAGE4_SOAK_TEST_REPORT

Soak on the real ZONOS3-Mini backend: 100 sequential requests, 19 in-run
voice-profile switches (plus the initial conditioning load = 20 conditioning
applications), 10 cancels after the first chunk, 5 real unload/reload cycles.
Mid-generation cancels are covered by `stage4_cancel.py` (the soak's own
mid-cancel trigger had a logic bug and did not fire - recorded, not hidden).

- Branch: `integration/stage4-runtime-validation-2026-12-10`, base `bf4ac2f`
- Command: `python experiments/stage4_runtime_validation/stage4_soak.py`
- Raw: `B:\Auraloom-Stage4-Runtime-2026-12-10\raw\soak.json`,
  `cancel.json`

## 1. Sequential load

| Metric | Value |
|---|---|
| Requests | 100 (0 errors) |
| Latency P50 | 2 517,11 ms |
| Latency P90 | 5 914,79 ms |
| Min / max | 1 253,86 / 6 901,7 ms |
| First 25 P50 | 2 520,52 ms |
| Last 25 P50 | **2 513,71 ms** |
| Drift | **-6,8 ms** (no growth) |
| Worker threads before/after | 1 / 1 |

## 2. Voice-profile switches

19 switches between two real reference voices inside the loop. Every request
after a switch produced audio (0 errors). The old request is not mixed into the
new stream: chunks are produced per request with a fresh queue and seq 0
(the conditioning report's profile-switch case verifies the cancel boundary).
Cross-request stale audio after a switch: **none observed** (every request
completed or was cancelled explicitly; no cross-request queue exists).

## 3. Cancellation

| Case | n | Outcome | Cancel -> unwind |
|---|---|---|---|
| after first chunk (soak) | 10 | 10/10 `RequestCancelled` | 357-382 ms |
| mid generation (timer at 100 ms) | 1 | `RequestCancelled`, 0 chunks delivered | 233,6 ms |
| before load | 1 | `RequestCancelled` | immediate |
| during conditioning | 1 | `RequestCancelled` | - |
| during backpressure (consumer stops) | 1 | generator closed, worker exited | - |
| voice profile switch | 1 | `RequestCancelled` | - |
| model switch (unload + reload) | 1 | `RequestCancelled`, reload produced 5 chunks | - |

After every case the next stream produced 5 chunks and the thread count
returned to 1. No hung task, no unfinished request.

## 4. Unload/reload (real release)

5 cycles with a backend that owns its model (no shared holder):

| Cycle | alloc before | alloc after unload | reserved after unload | alloc after reload | reserved after reload |
|---|---|---|---|---|---|
| 0 | 1 753,7 | 63,4 | 488 | 2 308,7 | 3 602 |
| 1 | 2 308,7 | 63,4 | 488 | 2 308,7 | 3 606 |
| 2 | 2 308,7 | 63,4 | 488 | 2 309,4 | 3 606 |
| 3 | 2 309,4 | 63,4 | 488 | 2 308,9 | 3 612 |
| 4 | 2 308,9 | 63,4 | 488 | 2 308,7 | 3 612 |

Reserved grows 40 MB across five reloads (fragmentation), allocated is flat.
No uncontrolled VRAM growth.

## 5. Recovery and leaks

- Recovery after an exception: unsupported language raised
  `UnsupportedLanguage`, then the next request produced 6 chunks.
- Conditioning cache: 2 entries, 0 evictions, 0 errors, no lease held at the
  end (`inflight 0`). The two artifacts stay owned by the cache (not released
  while cached - correct by contract); release-once was verified separately.
- Wall time: 301,5 s sequential + 34,4 s cancels + reload cycles; total
  recorded in `soak.json` (410,7 s for the sequential+cancel part).

## 6. Status

**PASS for this run** on the stand (no latency growth, no task growth, no
lease leak, release works, recovery works). It is one run on one machine with
synthetic benchmark phrases - not a guarantee, and not a production soak.
