# STAGE_3_STEP_4_POSTFIX_RUNTIME_VERIFICATION

Post-fix runtime verification after Stage 3, step 3 (D-RT-1/2/3 remediation):
a new 30-minute soak, monitor-reopen and request-id-reuse scenarios, T6/T7 on
real hardware for three sinks, incoming resampling, and load/recovery.
**Diagnostics only: no production code was changed in this task.**

| Field | Value |
|---|---|
| Document | `REPORTS/STAGE_3_STEP_4_POSTFIX_RUNTIME_VERIFICATION.md` |
| Version | 1.0 |
| Date | 2026-12-09 |
| Repository | `C:\Users\cyril\Downloads\123\redz_mx_soundboard` |
| Base branch | `fix/stage3-playback-defects` |
| Base SHA | `5c118938770f8cdbc36e806ebe3117ff88f916da` (verified against `origin` before branching) |
| Work branch | `test/stage3-postfix-runtime-verification` |
| Harness commit | `b7348d1` (`tests/runtime/stage3_step4.py`) |
| Docs commit | tip of `test/stage3-postfix-runtime-verification` (this document) |
| Base `main` | `9fc19e4` — not touched, no merge |
| ROADMAP stage | Stage 3, step 4 (post-fix runtime verification); Stage 3 remains `IN PROGRESS` |
| Raw runtime data | `B:\Auraloom-Stage3-Step4-2026-12-09\raw\` (30-min soak, reopen, seq reuse, T6/T7, incoming resampling, load/recovery), `raw-supplement\` (5-minute soak) and logs — outside the repository |
| Privacy | synthetic tones/chirps only; no speech, translation text, voice profiles or personal data |

Status vocabulary: **PASS / FAIL / PARTIAL / UNVERIFIED / NOT APPLICABLE**.
A mock or a single clean counter never raises a hardware claim to PASS.

---

## 1. Initial branch and base SHA

| Item | Value |
|---|---|
| Given base | `fix/stage3-playback-defects` @ `5c118938770f8cdbc36e806ebe3117ff88f916da` |
| Local HEAD on checkout | `5c11893` — equal |
| `git fetch origin fix/stage3-playback-defects` → `git rev-parse origin/...` | `5c118938770f8cdbc36e806ebe3117ff88f916da` — equal |
| Base moved? | **No**; no re-inspection of a moved base was needed |
| New branch | `test/stage3-postfix-runtime-verification`, created from that exact SHA |
| Working tree | clean except untracked audit documents that belong to the user (not touched, not committed) |

**Status: PASS.**

## 2. Actual Git

- Branch: `test/stage3-postfix-runtime-verification` (pushed to `origin`; no PR, no merge).
- Commits: `b7348d1` harness (`tests/runtime/stage3_step4.py`), then the docs
  commit with this report and the document updates.
- `main` (`9fc19e4`) was not modified, merged or pushed to.
- Production diff against the base SHA: **empty** (`git diff 5c11893 -- 01-ПРОЕКТ/app 01-ПРОЕКТ/tools` → no output; only `tests/runtime/stage3_step4.py` and documentation were added).

**Status: PASS.**

## 3. Hardware, OS and devices

| Item | Value |
|---|---|
| OS | Windows 11 Pro, `10.0.26300` (AMD64) |
| CPU | AMD Ryzen 7 7800X3D, 8 cores / 16 logical |
| RAM | 31.3 GB |
| GPU | NVIDIA GeForce RTX 5080, 16 GB |
| Python (tests) | 3.14.7 |
| sounddevice / PortAudio | 0.5.6 / PortAudio V19.7.0-devel |
| Engine Python (GPU load only) | 3.12.9, torch 2.11.0+cu128, CUDA available |
| Sinks | `CABLE Input` out=27, `Razer Nari Ultimate - Game` out=28 (Windows WASAPI, **shared mode**) |
| Sources | `CABLE Output` in=34, `Razer Nari Ultimate - Game` loopback (pyaudiowpatch), `fifine Microphone` in=36 |
| Stream parameters | cable/monitor: 48000 Hz, block 1024; playback/incoming fallback: 48000 Hz negotiated, block 2400 |
| Exclusive mode | Never requested for the product path; only briefly to simulate endpoint loss |
| Device/Windows settings | Not modified |

**Status: PASS** (environment recorded in `raw\env4.json`).

## 4. Test conditions

Thresholds were fixed before the runs and recorded with every JSON:
late callback > 1.5 × block, missed > 2.5 × block, T7 correlation ≥ **0.80**,
first fragment = 50 ms, T6/T7 signal = 0.25 s chirp 400→2000 Hz (+17 Hz per run,
amplitude 0.06), soak = 30 minutes.

- Soak workload (harness): 388 outgoing + 388 incoming synthetic requests,
  68 controlled cancels (`clear_stream`), 58 controlled overflows (a 35 s push
  against the 30 s queue cap) each followed by a clear, short (0.1–0.4 s) and
  long (2–5 s) requests, real-time paced; no user speech.
- Load during the soak: 6 CPU spinner processes and a torch 2048×2048 matmul
  loop (20 ms sleep) on the RTX 5080. Measured per minute: CPU **13.5–59.1 %**,
  GPU **36–50 %**. This is local synthetic load, not a game.
- GPU/CPU loads in the separate load/recovery run are reported with it.
- Raw data on `B:`, only harness code, tests and compact reports in Git.

**Status: PASS.**

## 5. 30-minute soak (new, post-fix)

30 per-minute snapshots, 1806.1 s. Both `MicBridge` sinks ran on real WASAPI
streams with per-minute tap statistics (callback count/interval/duration/status
flags), ledger counters, record counts, process RSS and stream state.

| Property | cable_out | monitor_out |
|---|---|---|
| Callbacks | 84 573 | 84 594 |
| Callbacks per minute (tap) | 2 809–3 028 | 2 810–3 030 |
| Interval P50 / P90 / P95 / P99 (median of the 30 minute values) | 20.72 / 30.43 / 31.34 / 32.33 ms | 20.72 / 30.35 / 31.26 / 32.22 ms |
| Interval P99 (worst minute) | 32.50 ms | 32.38 ms |
| Callback exec P50 / P99 / max | 0.040 / 0.146 / 0.297 ms | 0.028 / 0.126 / 0.244 ms |
| Late callbacks (> 1.5 × block) | 1 330 | 1 104 |
| **Missed callbacks (> 2.5 × block)** | **0** | **0** |
| PortAudio status flags | none | none |
| **Underruns / starved frames** | **0 / 0** | **0 / 0** |
| Insufficient callbacks = idle callbacks | 51 631 = 51 631 | 15 891 = 15 891 |
| Pushed samples | 85 229 854 | 178 742 557 |
| Consumed samples | 33 892 549 | 70 670 280 |
| Dropped samples | 2 852 597 | 6 176 881 |
| Discarded samples | 48 484 708 | 101 895 396 |
| Buffered / pending at end | 0 / 0 | 0 / 0 |
| Unattributed samples | **0** | **0** |
| Metadata mismatches | **0** | **0** |
| Completed / cancelled / failed requests | 346 / 69 / 0 | 705 / 129 / 0 |
| Records created / removed / kept | 415 / 347 / 68 | 834 / 699 / 135 |
| Records max (any minute) / active max / terminal max | 80 / 1 / 80 | 159 / 1 / 158 |
| Pending samples max | 1 678 976 | 1 678 976 |
| RSS | 54.2 MB → 106.6 MB (106.5 MB after stop) | same process |

The per-minute ledger check verified 30/30 minutes: `pushed = consumed +
buffered + dropped + discarded` per surviving record and in the sink totals,
`played_ms = consumed × 1000 / rate`, `last_played_offset = consumed`,
monotonic consumed/played, terminal records without buffered samples, bounded
terminal retention, and finally pending = 0 and 0 unattributed samples.
Zero underruns alone is not the success criterion: all of the above hold.

Notes, honestly stated:
- The bimodal interval distribution (most ~20.8 ms, a minority ~30–33 ms, some
  near-zero priming intervals) is the same WASAPI shared-mode pattern as
  step 2; no callback was missed.
- Pending reached 1 678 976 samples (35 s), above the 30 s cap: the cap is
  enforced when the *next* chunk arrives, so a single chunk can overshoot it.
  This is pre-existing behaviour, reproduced in `seqreuse4` scenario 3 too.
- The 30-minute run was made with the harness before one active-record
  retention check was fixed (a set rebinding bug made that one check
  ineffective). A 5-minute supplemental soak with the fixed check ran
  afterwards: **PASS, 0 violations** (`raw-supplement\soak4.json`). Retention
  of active records is also covered by the 15 retention unit tests.

**Status: PASS.**

## 6. Monitor reopen and sample-rate accounting

Ten scenarios on the real Nari WASAPI monitor (`raw\reopen4.json`). The
production reopen is `set_monitor_device(None)` → `set_monitor_device(Nari)`;
the endpoint supports only 48000 Hz in shared mode, so a natural different-rate
reopen is **NOT APPLICABLE** on this hardware (all output devices accept 48 kHz,
probed with `check_output_settings`).

| # | Scenario | Rate before→after (ledger) | Queued PCM before | Consumed Δ | Discarded Δ | Pending metadata | Unattr Δ | Mismatch Δ | played_ms before→after |
|---|---|---|---|---|---|---|---|---|---|
| 1 | empty queue | 48000→48000 | 0 | 0 | 0 | 0→0 | 0 | 0 | — |
| 2 | queue with PCM | 48000→48000 | 96 000 | 0 | 96 000 | 0→0 | 0 | 0 | 0 → 0 |
| 3 | active callback | 48000→48000 | 0 | 1 024 | 238 976 | 0→0 | 0 | 0 | 21.333 → 21.333 |
| 4 | same rate restart | 48000→48000 | 0 | 21 504 | 0 | 0→1 | 0 | 0 | — |
| 5 | different rate (forced 44.1 kHz, diagnostic) | 48000→44100 (ledger 44100) | 26 496 | 29 696 | 44 800 | 1→0 | 0 | 0 | 0 → 72.562 |
| 6 | device loss/return | 48000→48000 | 0 | 13 312 | 0 | 0→1 | 0 | 0 | — |
| 7 | 10 repeated reopens | 48000→48000 | 34 688 | 12 288 | 34 688 | 1→1 | 0 | 0 | — |
| 8 | several active requests | 48000→48000 | 35 712 | 35 840 | 287 872 | 1→0 | 0 | 0 | — |
| 9 | pending metadata | 48000→48000 | 0 | 0 | 96 000 | 1→0 | 0 | 0 | 0 → 0 |
| 10 | partial discard | 48000→48000 | 0 | 2 048 | 189 952 | 0→0 | 0 | 0 | 42.667 → 42.667 |

- Scenario 2: the 96 000 queued samples were **discarded**, the record ended
  `cancelled` with `played_ms = 0`, balance OK. The headphone loopback first
  fragment correlation was **0.068** (< 0.80): the queued audio was not heard.
- Scenario 8: three requests, all `cancelled`, discarded 95 872 / 96 000 /
  96 000, each balanced.
- Scenario 9 found pending metadata on the first attempt and cancelled it
  cleanly.
- No scenario increased `unattributed_samples` or `metadata_mismatches`.
- Callback cadence stayed ~20–32 ms blocks; the largest gap was 236 ms in the
  forced-rate swap (stream teardown/open), 32–34 ms otherwise.

**Main question: can samples pushed at the old rate be counted at the new rate
after a reopen?**
- **Production monitor path: no.** `_open_monitor` cancels the queued metadata
  and clears the PCM *before* switching the ledger to the new rate. Old-rate
  samples are discarded, never consumed at the new rate. The queue is **not**
  resampled.
- **Forced-rate diagnostic (scenario 5): yes, and it is wrong.** The same
  queued 48 kHz PCM was consumed by a 44.1 kHz stream: 3 200 samples recorded
  72.562 ms, while their real duration at 48 kHz is 66.667 ms (+5.895 ms,
  **+8.84 %**); the record's `sample_rate` became 44100. This is a harness
  manipulation (the production path cancels), so the scenario is **PARTIAL**,
  but it shows that if a rate switch ever happens without cancelling, played_ms
  is silently overstated and per-segment provenance is lost.
- The incoming fallback is the one place that *rescales* instead of discarding
  (see §10); its per-segment accounting is where D-RT-4 lives.

**Status: PASS for the production path; PARTIAL for the sample-rate
accounting overall (forced-rate gap).**

## 7. Request-id reuse and the snapshot contract

Ten scenarios on real sinks plus one dedicated ledger (`raw\seqreuse4.json`).

| # | Scenario | Result |
|---|---|---|
| 1 | completed → same id | terminal `completed` → `active`; pushed 2000→3000, consumed 2000→3000, played 41.667→62.5 (carried); `completed_ts` cleared; the earlier snapshot dict unchanged; balance OK |
| 2 | cancel → same id | at cancel `cancelled` (reason `clear_stream`, played 62.5); after reuse `active`, reason cleared, played 83.333, discarded/consumed preserved; no false `cancelled`; balance OK |
| 3 | drop → same id | after drop+clear `cancelled`; after reuse `active`; dropped preserved; balance OK |
| 4 | partial discard → same id | played never decreased; discarded never became played; balance OK |
| 5 | old terminal while new active | mid-lifecycle `active`, `completed_ts = None` despite the old `completed` — PASS |
| 6 | snapshot during new lifecycle | frozen copy kept 500 samples/`completed`; current 1200/`active`; `created_ts` changed — PASS |
| 7 | 5 repeated reuses | pushed strictly increasing, played monotonic, all balances OK — PASS |
| 8 | same id on cable and monitor | independent records per sink; reuse on cable did not reopen the monitor record; both balanced |
| 9 | reuse after retention prune | with `max_terminal=2`, `prune-4/5` kept; re-pushing `prune-0` created a **new** record (`records_created` 6→7) with counters from zero: the old history is gone |
| 10 | pending metadata | pending 1 → 0 after cancel; reuse `active`; mismatches 0; balance OK |

**Documented snapshot contract (measured, not changed):**
- `request_snapshot(id)` returns a **copy of the current record** (last known
  lifecycle). A reused id has **one** record: counters (`pushed`, `consumed`,
  `dropped`, `discarded`, `played_ms`) are **cumulative across lifecycles**;
  terminal fields are reset by `_Request.reopen` on the next push.
- `snapshot(limit=N)` returns the **last N records in creation order**; reuse
  does not move a record to the end, so a reused old id can fall outside the
  last-N window.
- There is **no history**: the previous lifecycle's terminal snapshot is
  overwritten. Callers that need history must copy the dict before reuse.
- **Risk:** mixed counters across lifecycles mean per-lifecycle rates cannot be
  derived from a record; `sample_rate` is the rate of the last take, so
  `played_ms != consumed × 1000 / sample_rate` if a request spans a rate
  change. Retention can also delete the only record of an old id.

**Status: PASS as the documented contract; the history-overwrite risk is
recorded, not fixed.**

## 8. T6/T7 on real hardware

10 runs per sink, same protocol as steps 2–3. Definitions: T6 = first device
callback that took samples (`playback_started_ts`), T7 = first loopback sample
whose whole-signal normalized correlation ≥ 0.80 (capture clock end-anchored).
T7 is **loopback-detected, never heard**.

| Sink | Device | Block | Runs measured | Correlation (whole) | T7−T6 P50 / P90 / P95 (ms) | T6−T0 P50 (ms) | T7−T0 P50 (ms) | Underruns | Missing samples |
|---|---|---|---|---|---|---|---|---|---|
| cable_out | CABLE Input 27 | 1024 | **10/10 PASS** | 1.000000 all | **108.00 / 116.27 / 119.44** (P99 121.98) | 8.28 | 114.22 | 10 | 0 |
| monitor_out | Nari Game 28 | 1024 | **10/10 PASS** | 0.94234–0.95202 | **24.08 / 30.91 / 35.07** (P99 38.40) | 18.92 | 45.10 | 10 | 0 |
| incoming_out | Nari Game 28 | 2400 | **9/10 PASS** | 0.942–0.952 (measured) | **55.67 / 64.11 / 65.15** (P99 65.98) | 34.38 | 86.00 | 41 | run 0: −3600 (D-RT-4) |

- First-fragment (50 ms) correlation: cable 1.0; monitor 0.986–0.994;
  incoming 0.988–0.994 (9 measured).
- The cable/monitor `underruns` are exactly one per run: the final partial
  callback of a request whose length is not a multiple of the 1024-frame block
  is counted as an underrun while the record is still active. It is a tail
  artifact of the counter semantics, not starvation.
- Incoming run 0 is NOT MEASURED (correlation 0.11) and exposed D-RT-4: the
  first request after process start is pushed at 24 kHz, then rescaled to
  48 kHz, but `total_samples_pushed` stayed 6000 while 12 000 were consumed.
- The raw `t67x.json` aggregate fields `T6-T0_ms`/`T7-T0_ms` were written in
  seconds by a display bug fixed after the run; the table converts them to ms.
  `T7−T6` is in ms in the raw file.

**Status: cable PASS, monitor PASS, incoming PARTIAL.**

## 9. Acoustic start

**UNVERIFIED.** No independent measurement microphone with guaranteed
synchronization was used. The T7 values above are endpoint-loopback detections,
which include device and capture buffering but not the acoustic path; the
fifine microphone exists, but a headphone-leak acoustic path with unknown
delay, room response and no volume/sync control cannot produce a trustworthy
T7. Per the rules, a T6 was never presented as T7, and T7 was never presented
as acoustic start.

## 10. Incoming resampling (24 kHz source → negotiated output)

`LiveEngine._emit_incoming_audio` (source 24 kHz) → `_ensure_incoming_playback`
on the Nari at 48 kHz; capture by endpoint loopback. Algorithm unchanged.

| Scenario | Repeats | Result |
|---|---|---|
| A. sequential uneven chunks (4 chunks per request) | 10 | **10/10 PASS**. Pushed count equals the ideal continuous-phase count in every run (Δ 0). Boundary correlation against the whole-signal ideal ≥ **0.999999**; max abs difference ≤ 0.0077 (linear interpolation vs chunked interpolation). Loopback detected 10/10, correlation **0.963–0.972**. All balanced; `played_ms = consumed/48000`. |
| B. different durations (0.25–0.31 s) | 10 | **10/10 PASS**. Pushed exactly 2 × source every run; loopback 0.992–0.996. |
| C. several requests interleaved | 10 × 3 requests | **10/10 PASS**. Each request got exactly its own 2 × source samples; no cross attribution; balanced. |
| D. cancel during queue | 10 | **10/10 PASS**. Terminal `cancelled`, balanced, played never increased after the cancel. |
| E. completion | 10 | **10/10 PASS**. `completed`, played_ms consistent with consumed. |
| F. stream reopen while active | 10 | **10/10 PASS**. Rate before/after and ledger rate all 48000; consumption continued; balanced. |
| G. first request after process start (fresh engine, 24 kHz push → 48 kHz open) | 1 | **FAIL (D-RT-4)**. `pushed_final = 6000`, `consumed_final = 12000`, `balance_gap = −6000`; sink totals unbalanced (`totals_pushed 6000` vs `totals_consumed 12000`). `SinkLedger.rescale()` updates buffered/pending lengths but not `total_samples_pushed` or the sink totals. |

**Status: A–F PASS, G FAIL.** D-RT-4 is reproduced, measured and documented;
it was not fixed (no production change in this task).

## 11. Load and recovery

Real `MicBridge` (cable + monitor), continuous 0.1 s feed, 8 s per scenario
(`raw\loadrec.json`).

| Scenario | Load | Underruns | Starved frames | Missed | Insufficient = idle | Balance | Result |
|---|---|---|---|---|---|---|---|
| normal | none | 0 / 0 | 0 | 0 | 10 / 6 | OK | PASS |
| CPU only | 6 spinners | 0 / 0 | 0 | 0 | 4 / 9 | OK | PASS |
| GPU only | torch matmul, 44 % util, 2570 MiB | 0 / 0 | 0 | 0 | 2 / 8 | OK | PASS |
| both | CPU + GPU (GPU 40 %) | 0 / 0 | 0 | 0 | 6 / 9 | OK | PASS |
| device stop → reopen | — | 0 / 0 | 0 | 0 | 0 / 0 | OK | PASS, recovery **0.04 s** |
| temporary endpoint loss | exclusive WASAPI lock | 0 / 0 | 0 | 0 | 2 / 1 | OK | PASS: lock acquired, `start()` failed `-9996 Invalid device`, recovery after release **0.042 s** |
| error recovery (`ensure_alive` on a dead stream) | — | 0 / 0 | 0 | 0 | 0 / 0 | OK | PASS, recovery **0.02 s** |
| sequential cancel/drop/complete | — | 0 / 0 | 0 | 0 | 0 / 0 | OK | PASS |

- Sequential details (cable): cancel → pushed 240 000, consumed 320,
  discarded 239 680; drop → pushed 1 488 000, consumed 2 048, dropped
  1 485 952, terminal `completed`; complete → 9 600 / 9 600 consumed.
- Late callbacks 16–21 in the load scenarios (WASAPI bimodal pattern), **0
  missed**. RSS 46.9 → 53.9 MB across the whole command; records bounded at
  256 terminal + active per sink.
- The RTX load is a synthetic matmul, **not** a claim about real gameplay load.

**Status: PASS.**

## 12. Ledger and RSS dynamics

| Measurement | Value |
|---|---|
| 30-min soak records created (both sinks) | 1 249 (415 cable + 834 monitor) |
| Records removed by bounded retention | 1 046 |
| Records kept at end | 203 (68 cable + 135 monitor), all terminal, 0 active |
| Max records in any minute | 80 cable / 159 monitor (cap: active + 256) |
| Ledger totals survive compaction | yes: cable 85 229 854 = 33 892 549 + 2 852 597 + 48 484 708; monitor 178 742 557 = 70 670 280 + 6 176 881 + 101 895 396 |
| Soak RSS | 54.2 → 106.6 MB (106.5 after stop) |
| Load/recovery RSS | 46.9 → 53.9 MB |
| Step 3 ledger comparison (historical) | bounded 257 records / 0.14 MB vs unbounded 20 001 / 9.66 MB |

RSS is process-wide. The ledger itself stayed bounded (≤ 256 terminal per
sink); the soak growth is dominated by the harness keeping all ~169 000
per-callback tuples for post-hoc percentiles (production does not). RSS alone
is therefore not used as a leak claim: the record counts and totals are the
deterministic evidence.

**Status: PASS** (bounded ledger); RSS attribution to the harness is
`DERIVED`, not individually measured.

## 13. Full regression

| Command | Result |
|---|---|
| `python -m compileall -q app tools tests` | exit 0 |
| `python -m unittest discover -s tests -q` | **Ran 1042 tests in 72.169 s — OK (skipped=1)** |

Same count as the Step 3 baseline (1042 OK, 1 skip). No test was removed or
weakened. No new unit tests were added: this task is runtime verification of
existing behaviour, and a committed test that fails on the current base would
break the suite, while tests that pass everywhere would not meet the
"meaningful" bar; the new harness is the test artifact.

**Status: PASS.**

## 14. Step 2 → Step 3 → Step 4

| Item | Step 2 (pre-fix) | Step 3 (fix) | Step 4 (this run) |
|---|---|---|---|
| 30-min soak | yes, 0 underruns, 84 424 callbacks/sink | **not rerun** | **yes**, under load and mixed workload: 0 underruns, 84 573 / 84 594 callbacks |
| Soak teardown | 5 120 unattributed (D-RT-2) | fix; 5 stop cycles 0 unattributed | **0 unattributed**, 0 mismatches, pending 0 |
| Soak records | 1 505 and growing (D-RT-3) | bounded 257 vs 20 001 measure | max 80 / 159 per minute, 203 kept at end |
| Soak RSS | 62.4 → 133.6 MB | not rerun | 54.2 → 106.6 MB (harness records dominate) |
| incoming_out | NOT APPLICABLE (D-RT-1) | 3/3 loopback, corr 0.949–0.951 | **T6/T7 measured 9/10**, corr 0.942–0.952, T7−T6 P50 55.67 ms |
| Monitor reopen | 2 scenarios | not rerun | **10 scenarios**; production path discards, never re-counts |
| Seq reuse | stale terminal documented | lifecycle reopen added | **10 scenarios**; contract documented |
| Incoming resampling | not covered | not covered | A–F PASS, **G FAIL (D-RT-4)** |
| Load/recovery | underrun scenarios | not rerun | **8/8 PASS**, recovery 0.02–0.042 s |
| Full suite | 1006 OK | 1042 OK | **1042 OK, 1 skip** |

## 15. Every status

| Item | Status |
|---|---|
| Environment recorded | PASS |
| Base SHA verified (not moved) | PASS |
| 30-minute soak under load | PASS |
| Soak invariants (balance, played provenance, pending, unattributed, mismatches, bounded retention) | PASS |
| Active-record retention (30-min run) | PARTIAL (check ineffective due to a harness bug); 5-min supplement PASS |
| Monitor reopen, production path | PASS |
| Sample-rate accounting across reopen | PARTIAL (production safe; forced 44.1 kHz overstates played_ms by 8.84 %) |
| Seq reuse / snapshot contract | PASS as documented contract (history-overwrite risk recorded) |
| T6/T7 cable_out | PASS |
| T6/T7 monitor_out | PASS |
| T6/T7 incoming_out | PARTIAL (9/10) |
| Acoustic start | UNVERIFIED |
| Incoming resampling A–F | PASS |
| Incoming resampling G (first request rescale) | FAIL (D-RT-4) |
| Load/recovery | PASS |
| Lock-order risk in `_open_incoming_stream` | UNVERIFIED mechanism (observed intermittent hangs; code path by inspection) |
| Full regression | PASS |
| Production diff empty | PASS |

## 16. Known limits and technical debt

- **D-RT-4 (new, production, metrics):** after `_open_incoming_stream` rescales
  the queue from the push rate to the stream rate, `SinkLedger.rescale()` does
  not update `total_samples_pushed` or the sink `totals`, so the first incoming
  request per process breaks `pushed = consumed + buffered + dropped +
  discarded` (measured gap −6000) and the sink totals. It also makes the
  T6/T7 incoming run 0 unmeasurable. Not fixed.
- **Lock-order risk (new, production, UNVERIFIED mechanism):**
  `_open_incoming_stream` holds `_incoming_lock` while calling
  `stream.stop()`, and `_incoming_callback` needs the same lock; PortAudio's
  `stop()` waits for the callback. Three of four long incres invocations hung
  with ~0 CPU before the harness was changed to keep the queue ≥ 2 blocks at
  open; no thread stack was captured, so the exact hang is not proven. Needs a
  deterministic repro and an owner decision.
- Underrun counter semantics: the final partial callback of an active request
  and the "played out but not yet finished" tail count as underruns (1/run on
  cable/monitor T6/T7, 41 in incoming). Not starvation.
- Monitor reopen **discards** queued PCM instead of rescaling it (documented in
  Step 3); a rate switch without cancel would misattribute played_ms.
- Queue cap is enforced on the next push: one chunk can overshoot 30 s
  (1 678 976 samples measured).
- Seq reuse overwrites history; retention can delete the last record of an id.
- T7 is loopback only; no audible/acoustic measurement.
- One machine, WASAPI shared mode, no exclusive-mode product path, no USB
  re-plug. The GPU load is a matmul, not a game.
- RSS is noisy and harness-influenced; only record counts and ledger totals
  are deterministic.
- The 30-minute soak's per-minute active-record check was ineffective (fixed
  afterwards); the 5-minute supplement covers it.

## 17. Final verdict

The Step 3 fixes hold on real hardware: a new 30-minute soak under CPU/GPU
load with mixed requests, controlled drops, cancels and completions finished
with **0 underruns, 0 unattributed samples, 0 metadata mismatches, pending 0,
balanced records and totals, and a bounded ledger**; monitor reopen never
re-counts old-rate samples in the production path; seq reuse behaves as the
documented "one cumulative record, history overwritten" contract; T6/T7 is
PASS on cable and monitor and PARTIAL on incoming (9/10); incoming resampling
A–F passes with exact counts and 0.963–0.996 loopback correlation; load and
recovery pass 8/8 with 0.02–0.042 s recovery; the full suite is 1042 OK,
1 skip; the production diff is empty.

Two real defects are documented, not fixed: **D-RT-4** (rescale does not update
pushed/totals on the first incoming request) and a **lock-order risk** in
`_open_incoming_stream` whose mechanism is UNVERIFIED. Acoustic start remains
UNVERIFIED. Stage 3 remains **IN PROGRESS** (scheduler, adaptive buffer and a
single playback owner are still not implemented).
