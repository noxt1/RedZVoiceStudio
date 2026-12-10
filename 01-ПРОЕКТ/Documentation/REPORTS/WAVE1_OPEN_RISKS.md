# WAVE1_OPEN_RISKS

Open-risk registry after Wave 1. Each entry separates **fact** from
**assumption**, gives the risk, the evidence, the owner, the dependency, the
test that would settle it, the decision taken here and the status.

| Field | Value |
|---|---|
| Document | `REPORTS/WAVE1_OPEN_RISKS.md` |
| Review branch | `review/wave1-architecture-consolidation-2026-12-10` |
| Base | `8de9f63` |
| Companion | `WAVE1_ARCHITECTURE_CONSOLIDATION.md`, `WAVE1_OWNERSHIP_MATRIX.md`, `WAVE1_TEST_COVERAGE_MATRIX.md` |

Status vocabulary: `OPEN` (unresolved), `MONITORING` (known, mitigated,
watched), `DEFERRED` (needs owner/hardware), `CLOSED-BY-EVIDENCE` (only with a
run).

> **ID note.** The IDs below are the ones assigned to this review. They
> collide in meaning with other registries: `R-03` matches
> `AGENT_PARALLEL_WORK_PLAN.md` §11 (the `0xC0000005` crash); `R-04`..`R-08`
> there mean different things (XTTS rights, clean-room independence, VRAM,
> second control plane, incomparable benchmarks), and `PROJECT_STATUS.md`
> uses `R-04`/`R-05`/`R-06` for the already-fixed monitor lock order,
> fallback publication and queue bounding. When citing a risk, cite this
> document plus the ID.

---

## R-03 - Windows `0xC0000005` access violation in the full test suite

| Field | Content |
|---|---|
| **Fact** | Full-suite runs intermittently die with exit code `-1073741819` (`0xC0000005`), no Python traceback and no summary line. Reproduced in this session **2/2 runs on the unmodified base `8de9f63`** in the review worktree. Earlier records: 2 of 3 runs crashed on `6ed3ec0` (TEST_RESULTS A12), 2/2 on B's branch (B report), 1/2 on D's branch (D report). One recorded clean run: 1186 OK / 1 skip on the base lineage; D's second run completed 1275 tests with 2 environment failures. |
| **Assumption** | It is a pre-existing, environmental/native crash, not caused by Wave 1 code. |
| **Risk** | Any "full suite green" claim is unreliable; a regression could hide behind a crash; CI may be red intermittently. |
| **Evidence** | Reproduces on base with no Wave 1 code present; the prefix prototype does not cause it (C X-05, refuted); no crash dump or stack captured; exit code only. |
| **Owner** | Coordinator (separate investigation task) |
| **Dependency** | Windows + Python 3.14 + native extensions (torch/PortAudio/Qt paths); not a Wave 1 module. |
| **Needed test** | Dedicated investigation ticket: run with `-v` to identify the last test before the crash, enable `faulthandler`, capture a Windows Error Reporting dump, bisect by test module, compare Python 3.12 engine interpreter vs 3.14 GUI suite. Never mark PASS by retry. |
| **Decision** | **DEFER to a separate investigation.** Recorded here; no long hardware investigation was run in this review. |
| **Status** | `DEFERRED` - never PASS, never hidden by retries. |

---

## U-06 - Does a conditioning artifact survive a backend reload?

| Field | Content |
|---|---|
| **Fact** | Unknown. B's contract default: the cache invalidates on unload/model switch and recomputes on miss ("recompute is always correct", contracts O-03). A lists it as an open question (Q-03). |
| **Assumption** | Invalidation on unload is safe; the backend keeps no internal conditioning field across a reload that the cache does not know about. |
| **Risk** | If artifacts (or backend-internal fields) survive while the cache thinks they do not, a stale voice could be served; if they do not, we pay recompute cost on every switch. |
| **Evidence** | No run. Product today has only `_reference_sig` + backend fields; no cache, no artifact. |
| **Owner** | A (probe) + B (cache policy) |
| **Dependency** | `I-07.conditioning_lifecycle`, M-03 cache implementation. |
| **Needed test** | Per backend: prepare artifact -> unload -> reload -> attempt reuse; compare output and validity flags; measure recompute cost. L1/L3. |
| **Decision** | Keep the conservative default `PER_REQUEST` / invalidate on unload. Do not advertise `SURVIVES_RELOAD` until measured. |
| **Status** | `OPEN` |

---

## U-07 - Can generation be paused mid-clause and resumed without losing state?

| Field | Content |
|---|---|
| **Fact** | Unproven. Default `suspend_resume: NONE` (A `I-07`, B O-02). Scheduler preemption is planned only at clause/chunk boundaries. |
| **Assumption** | A backend can only be preempted between chunks without regenerating. |
| **Risk** | If a scheduler preempts mid-clause and the backend cannot resume, the request either regenerates (wasted work) or stalls the higher-priority request; if it falsely resumes, frames are lost or duplicated. |
| **Evidence** | No suspend/resume probe exists; A's `INV-LAT-4` requires capability proof; C marks it unproven. |
| **Owner** | A (probe) + B (scheduler policy) |
| **Dependency** | `I-07.suspend_resume`, `C-LAT-01`. |
| **Needed test** | Suspend at a boundary and mid-clause; compare frames after resume with an uninterrupted run (exact/state-equality tolerance); then L2 scheduler test. |
| **Decision** | Preempt only at chunk boundaries; keep `NONE` default. |
| **Status** | `OPEN` |

---

## R-04 - Double producer ingress into the monitor sink

| Field | Content |
|---|---|
| **Fact** | `monitor_out` receives outgoing duplicate and incoming audio; B's buffer is MPSC at ingress (short lock), single-consumer at `read()`, entries carry per-request offsets. No test drives two producers concurrently today. |
| **Assumption** | A short-lock MPSC FIFO plus per-request offsets is sufficient; no ordering between producers is required. |
| **Risk** | Interleaved PCM from two requests could misattribute offsets or starve one producer; a lock held too long could block the callback. |
| **Evidence** | Contract text only; production `MicBridge._mon_q` already has two producers with `_mon_len`. |
| **Owner** | B |
| **Dependency** | M5 buffer implementation, `SinkLedger` attribution. |
| **Needed test** | Two producer threads push known PCM patterns with offsets; consumer reads; assert every span attributed, no loss, no duplication, bounded wait; then a device run. L1/L2 (+L4 later). |
| **Decision** | MPSC accepted with one owner; test required before M5 acceptance. |
| **Status** | `OPEN` |

---

## R-05 - `set_reference` does not cancel the old voice

| Field | Content |
|---|---|
| **Fact** | `set_reference` does not bump `Engine.gen` (B O-05, from the Stage 3 review P2). B proposal P-04: after new conditioning is ready, cancel/flush both sinks with `VOICE_CHANGED`. Not implemented. |
| **Assumption** | Old-voice chunks finishing playback during a reference change is tolerable today because the change is rare. |
| **Risk** | A phrase can mix two voices; a cancel during a model/voice operation can race with the switch; no deterministic test exists. |
| **Evidence** | Code fact; no repro. |
| **Owner** | B + coordinator |
| **Dependency** | M2 cancel-before-switch, conditioning invalidation. |
| **Needed test** | Start a stream, call `set_reference` mid-stream, assert old request cancelled (`VOICE_CHANGED`) with exactly one terminal, new stream uses the new artifact, played samples not rolled back. L1/L2. |
| **Decision** | ACCEPT P-04 for M2; not implemented in this wave. |
| **Status** | `OPEN` |

---

## R-06 - Gate fairness: LIVE_IN starvation under continuous LIVE_OUT

| Field | Content |
|---|---|
| **Fact** | `_TtsGate` admits priority OUT before IN; B's contract notes the starvation risk (O-06) and proposes a scheduler aging policy instead of a second lock. |
| **Assumption** | Aging in the scheduler bounds an IN request's wait without breaking the OUT guarantee. |
| **Risk** | Incoming translation (peer speech) could wait indefinitely while the user keeps talking; or aging could let IN preempt an OUT request mid-clause. |
| **Evidence** | Design analysis only; no measurement of wait distribution. |
| **Owner** | B |
| **Dependency** | M3 scheduler. |
| **Needed test** | Simulated continuous OUT arrivals plus one IN request; assert bounded IN wait and OUT completion; assert no mid-clause preemption. L1/L2. |
| **Decision** | Aging policy in the scheduler, never a second lock. |
| **Status** | `OPEN` |

---

## R-07 - T7 ceiling on the owner's headset

| Field | Content |
|---|---|
| **Fact** | The only audible acoustic route is Station Max speaker -> fifine microphone (~1.0 s route); the owner's Razer Nari headset is acoustically silent to every available microphone (C S31-07b, refuted on this machine). Headset T7 is `UNVERIFIED`. T7 target P50 <= 500 / P90 <= 700 / ~1 s is not met on the speaker route (Prefix P50 1448.6/1397.9/1479.2 ms). |
| **Assumption** | T6 + verified loopback may serve as a ceiling only if the owner explicitly accepts it. |
| **Risk** | Stage 5 audible-start target cannot be proven on the actual headset; speaker-route numbers are not the owner's latency. |
| **Evidence** | `STAGE3_1_T7_MEASUREMENT_REPORT.md`, `PREFIX_PORTABILITY_MATRIX.md` S31-02..07b. |
| **Owner** | Owner + coordinator |
| **Dependency** | Wired low-latency output hardware; owner decision. |
| **Needed test** | T7 session on a wired low-latency output with route validation; failed detections kept. L4. |
| **Decision** | DEFER to the owner's hardware decision. |
| **Status** | `DEFERRED` |

---

## R-08 - Switch timeouts (`SwitchPolicy` defaults)

| Field | Content |
|---|---|
| **Fact** | B freezes drain 2 s, gate 10 s, load 120 s, warm-up 120 s (O-01). These are conservative design values, not measurements. `switch_tts` today can hold the gate 7-20 s during load. |
| **Assumption** | Conservative timeouts are safe until measured. |
| **Risk** | Drain too short cuts in-flight audio; gate timeout too long blocks PTT and cancel; load/warm-up timeouts too long hide a hung model. |
| **Evidence** | Stage 3 review measured the gate hold; no switch-latency measurement under load. |
| **Owner** | B |
| **Dependency** | M2 lifecycle implementation; real hardware. |
| **Needed test** | Measure switch under active synthesis and under load; verify cancel reaches the gate wait; verify a timed-out attempt cannot publish READY. L2 + hardware. |
| **Decision** | Keep defaults as policy parameters; tune only from measurement (P-02). |
| **Status** | `MONITORING` |

---

## Summary

| ID | Topic | Decision | Status |
|---|---|---|---|
| R-03 | `0xC0000005` full-suite crash | Separate investigation; never PASS | `DEFERRED` |
| U-06 | Conditioning across reload | Conservative default; measure before advertising survival | `OPEN` |
| U-07 | Pause mid-clause | Boundary-only preemption; `NONE` default | `OPEN` |
| R-04 | Double producer monitor ingress | MPSC accepted; concurrency test required | `OPEN` |
| R-05 | `set_reference` cancel | Accept P-04 in M2 | `OPEN` |
| R-06 | Gate aging | Scheduler aging, no second lock | `OPEN` |
| R-07 | T7 headset ceiling | Owner hardware decision | `DEFERRED` |
| R-08 | Switch timeouts | Keep defaults, tune by measurement | `MONITORING` |

None of these blocks consolidating the four branches: all are contract or
future-phase items, none requires a production change in this wave.
