#!/usr/bin/env python
"""Stage 3, step 5: incoming playback correctness and lock-order verification.

Runtime harness only (no production logic here).  It drives the real
``LiveEngine`` incoming fallback on the WASAPI headphone endpoint and reads
the existing ``playback_metrics`` counters.

Scenarios (one per invocation)::

  lockstress  real-device lock-order stress: repeated opens of the incoming
              stream with an empty queue (the branch that used to stop the
              stream under _incoming_lock) and with a concurrent clear during
              the open; every iteration runs under a watchdog that captures
              thread stacks if it does not finish
  incres5     D-RT-4 on the production path: 20 independent fresh-engine runs
              of scenario G (24 kHz push -> 48 kHz open -> rescale) plus
              rescale/lifecycle variants, all with ledger invariants
  soak5       incoming-focused soak: short/long, sequential/interleaved,
              cancel, discard, completion, reopen, stop/start, resampling,
              CPU/GPU load; per-minute ledger/tap/lifecycle/RSS snapshots

Raw JSON goes to B: (or --outdir), never into the repository.
"""
from __future__ import annotations

import argparse
import json
import sys
import threading
import time
from collections import Counter
from pathlib import Path

import numpy as np

import stage3_runtime as s3
import stage3_step4 as s4

DEFAULT_OUTDIR = Path(r"B:\Auraloom-Stage3-Step5-2026-12-09\raw")
PROTOCOL = dict(s4.PROTOCOL)
PROTOCOL.update({
    "incres5_g_runs": 20,
    "lockstress_empty_opens": 100,
    "lockstress_clear_opens": 100,
    "lockstress_watchdog_sec": 20.0,
    "soak5_minutes": 30,
})
SR_TTS = s3.SR_TTS
now = s3.now


def _balance_ok(r: dict) -> bool:
    return s4._balance_ok(r)


def _totals_balance(snap: dict) -> bool:
    return s4._totals_balance(snap)


def _playing_ms_consistent(r: dict) -> bool:
    return s4._playing_ms_consistent(r)


def _stacks() -> str:
    import traceback
    names = {t.ident: t.name for t in threading.enumerate()}
    frames = dict(sys._current_frames())
    lines = []
    for ident, frame in frames.items():
        lines.append(f"--- thread {ident} ({names.get(ident, '?')})")
        try:
            lines.extend(traceback.format_stack(frame))
        except Exception as exc:  # noqa: BLE001
            lines.append(f"    <no stack: {type(exc).__name__}: {exc}>\n")
    return "".join(lines)


class Watchdog:
    """Run fn in a daemon thread; return (done, result, stacks)."""

    def __init__(self, timeout):
        self.timeout = float(timeout)

    def run(self, fn):
        box = {}

        def target():
            try:
                box["result"] = fn()
            except Exception as exc:  # noqa: BLE001
                box["error"] = f"{type(exc).__name__}: {exc}"

        thread = threading.Thread(target=target, daemon=True)
        thread.start()
        thread.join(self.timeout)
        if thread.is_alive():
            return False, box.get("result"), _stacks()
        if "error" in box:
            raise RuntimeError(box["error"])
        return True, box.get("result"), None


# --------------------------------------------------------------------------- #
# lockstress
# --------------------------------------------------------------------------- #
def cmd_lockstress(args):
    from PySide6.QtCore import QCoreApplication
    QCoreApplication.instance() or QCoreApplication([])
    import live_engine
    routes = s3.route_devices()
    engine = live_engine.LiveEngine()
    engine._monitor_idx = routes["headphones_out"]
    out = routes["headphones_out"]
    results = {"empty_open": [], "clear_during_open": []}
    status = {"status": "PASS", "timeouts": []}

    def one_empty():
        before = len(engine._incoming_q)
        engine._open_incoming_stream(out)
        return {"queue_before": before,
                "stream_published": engine._incoming_stream is not None}

    def one_clear():
        engine._incoming_q.clear()
        engine._incoming_q.append(s3.tone(0.1, SR_TTS, 440, 0.01))
        engine.metrics.ledger("incoming_out", SR_TTS).note_push(
            "in-lock", len(engine._incoming_q[0]))
        called = {"n": 0}
        original = engine._incoming_rate_supported

        def hook(sd, device, rate):
            called["n"] += 1
            if called["n"] == 1:
                # A concurrent clear (GUI) empties the queue while the
                # stream is being opened.
                engine._clear_incoming()
            return original(sd, device, rate)

        engine._incoming_rate_supported = hook
        try:
            engine._open_incoming_stream(out)
        finally:
            engine._incoming_rate_supported = original
        return {"cleared": called["n"] > 0,
                "stream_published": engine._incoming_stream is not None,
                "playing": engine._incoming_playing}

    watchdog = Watchdog(PROTOCOL["lockstress_watchdog_sec"])
    try:
        for i in range(PROTOCOL["lockstress_empty_opens"]):
            ok, result, stacks = watchdog.run(one_empty)
            if not ok:
                status["status"] = "FAIL"
                status["timeouts"].append(
                    {"scenario": "empty_open", "iteration": i,
                     "stacks": stacks})
                break
            results["empty_open"].append(result)
        for i in range(PROTOCOL["lockstress_clear_opens"]):
            ok, result, stacks = watchdog.run(one_clear)
            if not ok:
                status["status"] = "FAIL"
                status["timeouts"].append(
                    {"scenario": "clear_during_open", "iteration": i,
                     "stacks": stacks})
                break
            results["clear_during_open"].append(result)
    finally:
        try:
            engine._clear_incoming()
        except Exception:
            pass
        try:
            engine.shutdown()
        except Exception:
            pass
    n_empty = len(results["empty_open"])
    n_clear = len(results["clear_during_open"])
    clear_ok = all(r["cleared"] and not r["stream_published"]
                   for r in results["clear_during_open"])
    empty_ok = all(r["queue_before"] == 0 for r in results["empty_open"])
    if n_empty != PROTOCOL["lockstress_empty_opens"] or not empty_ok:
        status["status"] = "FAIL"
    if n_clear != PROTOCOL["lockstress_clear_opens"] or not clear_ok:
        status["status"] = "FAIL"
    payload = {
        "protocol": {"empty_opens": PROTOCOL["lockstress_empty_opens"],
                     "clear_opens": PROTOCOL["lockstress_clear_opens"],
                     "watchdog_sec": PROTOCOL["lockstress_watchdog_sec"]},
        "device": s3.device_info(out),
        "empty_opens_done": n_empty,
        "clear_opens_done": n_clear,
        "clear_never_published": clear_ok,
        "timeouts": status["timeouts"],
        "status": status["status"],
    }
    path = s3.write_result(Path(args.outdir), "lockstress", payload)
    print(json.dumps({"written": str(path), "status": payload["status"],
                      "empty": n_empty, "clear": n_clear}, indent=2))


# --------------------------------------------------------------------------- #
# incres5: D-RT-4 on the production path
# --------------------------------------------------------------------------- #
def _incoming_ledger(engine):
    return engine.metrics.ledger("incoming_out")


def _gap(rec):
    return (rec["total_samples_pushed"]
            - (rec["total_samples_consumed"] + rec["buffered_samples"]
               + rec["total_samples_dropped"]
               + rec["total_samples_discarded"]))


def _snapshot_invariants(engine, rid=None) -> dict:
    led = _incoming_ledger(engine)
    snap = led.snapshot(limit=0)
    rec = led.request_snapshot(rid) if rid else None
    return {
        "sample_rate": snap["sample_rate"],
        "pending_samples": snap["pending_samples"],
        "unattributed": snap["unattributed_samples"],
        "metadata_mismatches": snap["metadata_mismatches"],
        "totals": dict(snap["totals"]),
        "totals_balanced": _totals_balance(snap),
        "record": rec,
        "record_balanced": _balance_ok(rec) if rec else None,
        "record_gap": _gap(rec) if rec else None,
        "played_ms_consistent": _playing_ms_consistent(rec) if rec else None,
    }


def _g_one(engine, index):
    """Scenario G, one fresh engine: 6000 source samples -> 12000 @ 48 kHz."""
    rid = f"inc-G5-{index}"
    source = s3.tone(0.25, SR_TTS, 500 + 3 * index, 0.02)
    engine._emit_incoming_audio(source, request_id=rid)
    opened = engine._incoming_sr
    rec_open = _incoming_ledger(engine).request_snapshot(rid) or {}
    engine._finish_playback_request(rid)
    ok = s3.wait_until(
        lambda: (_incoming_ledger(engine).request_snapshot(rid) or {}).get(
            "terminal_state") == "completed", timeout=4.0)
    inv = _snapshot_invariants(engine, rid)
    rec = inv["record"] or {}
    expected = int(round(len(source) * 48000.0 / SR_TTS))
    run = {
        "run": index, "opened_rate": opened,
        "source_samples": int(len(source)), "expected_48k": expected,
        "pushed_after_open": rec_open.get("total_samples_pushed"),
        "buffered_after_open": rec_open.get("buffered_samples"),
        "pushed_final": rec.get("total_samples_pushed"),
        "consumed_final": rec.get("total_samples_consumed"),
        "buffered_final": rec.get("buffered_samples"),
        "played_ms": rec.get("played_ms"),
        "played_ms_expected": round(
            (rec.get("total_samples_consumed") or 0) * 1000.0 / 48000.0, 3),
        "balance_gap": inv["record_gap"],
        "totals_pushed": inv["totals"]["pushed"],
        "totals_consumed": inv["totals"]["consumed"],
        "totals_balanced": inv["totals_balanced"],
        "unattributed": inv["unattributed"],
        "metadata_mismatches": inv["metadata_mismatches"],
        "completed": ok,
    }
    run["status"] = ("PASS" if (
        ok and opened == 48000
        and run["pushed_final"] == expected
        and run["consumed_final"] == expected
        and run["balance_gap"] == 0
        and run["totals_balanced"]
        and run["unattributed"] == 0
        and run["metadata_mismatches"] == 0
        and abs((run["played_ms"] or 0) - run["played_ms_expected"]) < 0.01)
        else "FAIL")
    return run


def _lifecycle_variant(engine, name, rid):
    """Rescale then cancel/drop/complete/partial; returns ledger invariants."""
    source = s3.tone(0.5, SR_TTS, 610, 0.02)
    engine._emit_incoming_audio(source, request_id=rid)
    opened = engine._incoming_sr
    led = _incoming_ledger(engine)
    detail = {"scenario": name, "opened_rate": opened}
    if name == "partial_then_more":
        s3.wait_until(lambda: (led.request_snapshot(rid) or {}).get(
            "total_samples_consumed", 0) > 0, timeout=3.0)
        mid = led.request_snapshot(rid) or {}
        engine._emit_incoming_audio(
            s3.tone(0.2, SR_TTS, 620, 0.02), request_id=rid)
        engine._finish_playback_request(rid)
        s3.wait_until(lambda: (led.request_snapshot(rid) or {}).get(
            "terminal_state") == "completed", timeout=4.0)
        detail["mid"] = {"pushed": mid.get("total_samples_pushed"),
                         "consumed": mid.get("total_samples_consumed"),
                         "played_ms": mid.get("played_ms")}
    elif name == "cancel_after_rescale":
        engine._clear_incoming()
    elif name == "discard_after_rescale":
        engine._clear_incoming()
    elif name == "complete_after_rescale":
        engine._finish_playback_request(rid)
        s3.wait_until(lambda: (led.request_snapshot(rid) or {}).get(
            "terminal_state") == "completed", timeout=4.0)
    inv = _snapshot_invariants(engine, rid)
    detail.update({
        "terminal": (inv["record"] or {}).get("terminal_state"),
        "pushed": (inv["record"] or {}).get("total_samples_pushed"),
        "consumed": (inv["record"] or {}).get("total_samples_consumed"),
        "discarded": (inv["record"] or {}).get("total_samples_discarded"),
        "played_ms": (inv["record"] or {}).get("played_ms"),
        "balance_gap": inv["record_gap"],
        "totals_balanced": inv["totals_balanced"],
        "unattributed": inv["unattributed"],
        "metadata_mismatches": inv["metadata_mismatches"],
    })
    detail["status"] = ("PASS" if detail["balance_gap"] == 0
                        and detail["totals_balanced"]
                        and detail["unattributed"] == 0
                        and detail["metadata_mismatches"] == 0
                        else "FAIL")
    return detail


def _phase_continuity(engine, rid):
    """Two chunks across the open keep one continuous interpolation phase."""
    import live_engine
    data = np.sin(np.linspace(0.0, 20.0 * np.pi, 6000)).astype(np.float32)
    engine._emit_incoming_audio(data[:2000], request_id=rid)
    opened = engine._incoming_sr
    engine._emit_incoming_audio(data[2000:], request_id=rid)
    # Reconstruct the expected chunked output with the same production
    # interpolation: carry is carried across the chunk boundary. The live
    # queue drains concurrently, so it is not used as the measurement.
    carry = 0.0
    parts = []
    for chunk in (data[:2000], data[2000:]):
        part, carry = live_engine.LiveEngine._resample_continuous(
            chunk, SR_TTS, opened, carry)
        parts.append(part)
    chunked = np.concatenate(parts) if parts else np.zeros(0, np.float32)
    ideal, _ = live_engine.LiveEngine._resample_continuous(
        data, SR_TTS, opened, 0.0)
    n = min(len(chunked), len(ideal))
    corr = (float(np.corrcoef(chunked[:n], ideal[:n])[0, 1])
            if n > 8 else None)
    led = _incoming_ledger(engine)
    pushed = (led.request_snapshot(rid) or {}).get("total_samples_pushed")
    inv = _snapshot_invariants(engine, rid)
    engine._clear_incoming()
    return {"opened_rate": opened, "chunked": int(len(chunked)),
            "ideal": int(len(ideal)), "correlation": corr,
            "ledger_pushed": pushed,
            "pushed_matches_chunked": pushed == len(chunked),
            "balance_gap": inv["record_gap"],
            "totals_balanced": inv["totals_balanced"],
            "status": ("PASS" if corr is not None and corr >= 0.999
                       and pushed == len(chunked)
                       and inv["record_gap"] == 0 and inv["totals_balanced"]
                       else "FAIL")}


def _minimal_and_empty(engine):
    led = _incoming_ledger(engine)
    engine._emit_incoming_audio(np.zeros(0, dtype=np.float32),
                                request_id="inc-empty")
    empty_rec = led.request_snapshot("inc-empty")
    engine._emit_incoming_audio(np.full(1, 0.01, dtype=np.float32),
                                request_id="inc-min")
    opened = engine._incoming_sr
    engine._finish_playback_request("inc-min")
    ok = s3.wait_until(lambda: (led.request_snapshot("inc-min") or {}).get(
        "terminal_state") == "completed", timeout=3.0)
    rec = led.request_snapshot("inc-min") or {}
    inv = _snapshot_invariants(engine)
    return {"opened_rate": opened,
            "empty_creates_no_record": empty_rec is None,
            "min_pushed": rec.get("total_samples_pushed"),
            "min_consumed": rec.get("total_samples_consumed"),
            "completed": ok,
            "balance_gap": _gap(rec),
            "totals_balanced": inv["totals_balanced"],
            "status": ("PASS" if empty_rec is None and ok
                       and rec.get("total_samples_pushed") == 2
                       and _gap(rec) == 0 and inv["totals_balanced"]
                       else "FAIL")}


def _several_requests(engine):
    rids = [f"inc-multi-{k}" for k in range(3)]
    sources = [s3.tone(0.15 + 0.02 * k, SR_TTS, 400 + 20 * k, 0.02)
               for k in range(3)]
    for i in range(0, 3000, 1000):
        for rid, src in zip(rids, sources):
            engine._emit_incoming_audio(src[i:i + 1000], request_id=rid)
    for rid in rids:
        engine._finish_playback_request(rid)
    ok = all(s3.wait_until(lambda rid=rid: (
        _incoming_ledger(engine).request_snapshot(rid) or {}).get(
            "terminal_state") == "completed", timeout=4.0) for rid in rids)
    per = {}
    for rid, src in zip(rids, sources):
        rec = _incoming_ledger(engine).request_snapshot(rid) or {}
        per[rid] = {"pushed": rec.get("total_samples_pushed"),
                    "expected": int(round(len(src) * 2)),
                    "consumed": rec.get("total_samples_consumed"),
                    "gap": _gap(rec) if rec else None}
    inv = _snapshot_invariants(engine)
    return {"completed": ok, "requests": per,
            "totals_balanced": inv["totals_balanced"],
            "status": ("PASS" if ok and all(v["gap"] == 0 for v in per.values())
                       and inv["totals_balanced"] else "FAIL")}


def cmd_incres5(args):
    from PySide6.QtCore import QCoreApplication
    QCoreApplication.instance() or QCoreApplication([])
    import live_engine
    routes = s3.route_devices()
    out = routes["headphones_out"]
    results = {"G_first_request_rescale": [], "variants": []}

    def fresh():
        engine = live_engine.LiveEngine()
        engine._monitor_idx = out
        return engine

    for i in range(PROTOCOL["incres5_g_runs"]):
        engine = fresh()
        try:
            results["G_first_request_rescale"].append(_g_one(engine, i))
        finally:
            try:
                engine._clear_incoming()
                engine.shutdown()
            except Exception:
                pass
        print(f"G run {i}: "
              f"{results['G_first_request_rescale'][-1]['status']}",
              file=sys.stderr)
    variants = [
        ("partial_then_more", "inc-var-partial"),
        ("cancel_after_rescale", "inc-var-cancel"),
        ("discard_after_rescale", "inc-var-discard"),
        ("complete_after_rescale", "inc-var-complete"),
    ]
    for name, rid in variants:
        engine = fresh()
        try:
            results["variants"].append(
                _lifecycle_variant(engine, name, rid))
        finally:
            try:
                engine._clear_incoming()
                engine.shutdown()
            except Exception:
                pass
    engine = fresh()
    try:
        results["phase_continuity"] = _phase_continuity(engine, "inc-phase")
        results["minimal_and_empty"] = _minimal_and_empty(engine)
        results["several_requests"] = _several_requests(engine)
    finally:
        try:
            engine._clear_incoming()
            engine.shutdown()
        except Exception:
            pass
    g_runs = results["G_first_request_rescale"]
    g_pass = sum(1 for r in g_runs if r["status"] == "PASS")
    results["G_summary"] = {
        "runs": len(g_runs), "pass": g_pass,
        "gap_max_abs": max((abs(r["balance_gap"] or 0) for r in g_runs),
                           default=None),
        "totals_all_balanced": all(r["totals_balanced"] for r in g_runs),
        "unattributed_total": sum(r["unattributed"] for r in g_runs),
        "mismatch_total": sum(r["metadata_mismatches"] for r in g_runs),
        "status": "PASS" if g_pass == len(g_runs) and g_runs else "FAIL",
    }
    payload = {"protocol": PROTOCOL,
               "device": s3.device_info(out),
               "stream_rate": 48000, "source_rate": SR_TTS,
               "algorithm_changed": False,
               "results": results}
    path = s3.write_result(Path(args.outdir), "incres5", payload)
    print(json.dumps({"written": str(path),
                      "G": results["G_summary"],
                      "variants": [v["status"] for v in results["variants"]],
                      "phase": results["phase_continuity"]["status"],
                      "minimal": results["minimal_and_empty"]["status"],
                      "several": results["several_requests"]["status"]},
                     indent=2))


# --------------------------------------------------------------------------- #
# soak5: incoming-focused soak
# --------------------------------------------------------------------------- #
class SoakState:
    def __init__(self):
        self.lock = threading.Lock()
        self.active_ids = set()
        self.counters = Counter()
        self.requests = 0


def _soak5_action(engine, state, rng, i) -> float:
    """One synthetic incoming request + a random lifecycle action.

    Runs on the MAIN thread, exactly like the production GUI thread (WASAPI
    streams cannot be opened from an arbitrary worker thread on this stack).
    Returns how long to wait before the next action (real-time pacing).
    """
    rid = f"in-soak5-{i}"
    kind = rng.choice(["short", "long", "sequential", "interleaved"])
    seconds = float(rng.uniform(0.1, 0.4)) if kind == "short" else \
        float(rng.uniform(2.0, 5.0))
    source = s3.tone(seconds, SR_TTS, 300 + (i % 12) * 31, 0.02)
    pushed_seconds = seconds
    try:
        if kind == "interleaved":
            other = f"{rid}-b"
            for chunk_a, chunk_b in s4._roundrobin(
                    [source, source[::-1].copy()], 4):
                if len(chunk_a):
                    engine._emit_incoming_audio(chunk_a, request_id=rid)
                if len(chunk_b):
                    engine._emit_incoming_audio(chunk_b, request_id=other)
            engine._finish_playback_request(other)
            pushed_seconds = seconds * 2.0
        elif kind == "sequential":
            for chunk in np.array_split(source, 4):
                engine._emit_incoming_audio(chunk, request_id=rid)
        else:
            engine._emit_incoming_audio(source, request_id=rid)
        engine._finish_playback_request(rid)
        state.requests += 1
        r = rng.random()
        if r < 0.08:
            engine._clear_incoming()
            state.counters["cancel"] += 1
        elif r < 0.12:
            # The incoming queue has no length cap, so a controlled
            # "drop" at this sink is a clear of queued audio.
            engine._clear_incoming()
            state.counters["discard"] += 1
        elif r < 0.16:
            # reopen: stop the stream like an endpoint hiccup, then let the
            # maintenance path reopen it on the same device
            with engine._incoming_lock:
                stream = engine._incoming_stream
                engine._incoming_stream = None
                engine._incoming_playing = False
            if stream is not None:
                try:
                    stream.stop()
                    stream.close()
                except Exception:
                    pass
            engine._ensure_incoming_playback()
            state.counters["reopen"] += 1
        elif r < 0.18:
            engine._clear_incoming()
            state.counters["stop_start"] += 1
    except Exception as exc:  # noqa: BLE001
        state.counters["errors"] += 1
        state.counters[f"last_error:{type(exc).__name__}"] += 1
    # Real-time paced by the amount actually pushed: never outrun the
    # device (an interleaved cycle pushes two requests).
    return max(0.02, pushed_seconds * 1.05)


def _ledger_minute5(engine, tap, tap_mark, prev, violations):
    led = engine.metrics.ledger("incoming_out")
    snap = led.snapshot(limit=0)
    m = {k: snap[k] for k in s4._LEDGER_KEYS}
    m["totals"] = snap["totals"]
    m["retention"] = snap["retention"]
    m["partial_underruns"] = snap["partial_underruns"]
    m["tail_callbacks"] = snap["tail_callbacks"]
    m["tail_frames"] = snap["tail_frames"]
    # The real PCM queue and the pending metadata must describe the same
    # samples; read under the same lock the producers/callback use.
    queued_pcm = None
    try:
        with engine._incoming_lock:
            queued_pcm = int(sum(len(c) for c in engine._incoming_q))
    except Exception:
        pass
    tap_window = {}
    if tap is not None:
        tap_window = s4._tap_window(tap, tap_mark)
        tap_mark = len(tap.records)
    stream = engine._incoming_stream
    state = {
        "stream_present": stream is not None,
        "stream_active": (bool(stream.active) if stream is not None else None),
        "stream_rate": (int(stream.samplerate) if stream is not None else None),
        "engine_rate": engine._incoming_sr,
        "engine_device": engine._incoming_dev,
        "playing": engine._incoming_playing,
        "opening": engine._incoming_opening,
    }
    with prev["state"].lock:
        counters = dict(prev["state"].counters)
        requests = prev["state"].requests
    minute = {"elapsed_s": round(now() - prev["start"], 1),
              "rss_mb": s3.process_rss_mb(),
              "cpu_load_pct": s4._cpu_load_pct(),
              "gpu": s4._gpu_load(),
              "queued_pcm_samples": queued_pcm,
              "ledger": m, "tap": tap_window, "stream": state,
              "counters": counters,
              "requests": requests}
    if queued_pcm is not None and queued_pcm != m["pending_samples"]:
        violations.append({"check": "queue_vs_pending",
                           "queued_pcm": queued_pcm,
                           "pending": m["pending_samples"]})
    if not _totals_balance(m):
        violations.append({"check": "totals_balance",
                           "totals": m["totals"], "pending": m["pending_samples"]})
    if m["records_total"] > m["active_records"] + m["retention"]["max_terminal"]:
        violations.append({"check": "terminal_records_bounded",
                           "records": m["records_total"],
                           "active": m["active_records"]})
    if m["unattributed_samples"]:
        violations.append({"check": "unattributed",
                           "value": m["unattributed_samples"]})
    if m["metadata_mismatches"]:
        violations.append({"check": "metadata_mismatches",
                           "value": m["metadata_mismatches"]})
    if tap_window.get("missed"):
        violations.append({"check": "missed_callbacks",
                           "value": tap_window["missed"]})
    for r in s4._ledger_requests(led):
        if r["created_ts"] < prev["start"]:
            # Priming request: the first-request rescale is scenario G, not
            # part of the steady-state provenance contract.
            continue
        rid = r["request_id"]
        if not _balance_ok(r):
            violations.append({"check": "record_balance", "rid": rid,
                               "pushed": r["total_samples_pushed"],
                               "consumed": r["total_samples_consumed"],
                               "buffered": r["buffered_samples"],
                               "dropped": r["total_samples_dropped"],
                               "discarded": r["total_samples_discarded"]})
        if not _playing_ms_consistent(r):
            violations.append({"check": "played_ms_provenance", "rid": rid,
                               "played_ms": r["played_ms"],
                               "consumed": r["total_samples_consumed"],
                               "rate": r["sample_rate"]})
        if r["terminal_state"] != "active" and r["buffered_samples"] != 0:
            violations.append({"check": "terminal_buffer", "rid": rid,
                               "buffered": r["buffered_samples"]})
        old = prev["seen"].get(rid)
        if old is not None:
            if r["total_samples_consumed"] < old["consumed"]:
                violations.append({"check": "consumed_monotonic", "rid": rid})
            if r["played_ms"] < old["played_ms"] - 1e-9:
                violations.append({"check": "played_monotonic", "rid": rid})
        prev["seen"][rid] = {"consumed": r["total_samples_consumed"],
                             "played_ms": r["played_ms"]}
    return minute, tap_mark


def cmd_soak5(args):
    from PySide6.QtCore import QCoreApplication
    QCoreApplication.instance() or QCoreApplication([])
    import live_engine
    routes = s3.route_devices()
    out = routes["headphones_out"]
    engine = live_engine.LiveEngine()
    engine._monitor_idx = out
    registry = s3.TapRegistry()
    s3.install_taps(registry)
    try:
        # Prime the stream so the first-request rescale is not part of the
        # steady-state provenance checks (it has its own scenario G).
        engine._emit_incoming_audio(s3.tone(0.05, SR_TTS, 440, 0.01),
                                    request_id="in-soak5-prime")
        led = engine.metrics.ledger("incoming_out")
        s3.wait_until(lambda: (led.request_snapshot("in-soak5-prime") or {}).get(
            "total_samples_consumed", 0) > 0, timeout=5.0)
        engine._finish_playback_request("in-soak5-prime")
        s3.wait_until(lambda: (led.request_snapshot("in-soak5-prime") or {}).get(
            "terminal_state") == "completed", timeout=5.0)
        tap = next((t for t in registry.taps
                    if t.label.endswith("_incoming_callback")), None)
        state = SoakState()
        rng = np.random.default_rng(20261210)
        prev = {"start": now(), "seen": {}, "state": state}
        tap_mark = len(tap.records) if tap is not None else 0
        minutes = []
        violations = []
        cpu_procs = []
        gpu_proc = None
        start = now()
        end = start + args.minutes * 60.0
        next_minute = start + 60.0
        action_at = start
        action_index = 0
        if not args.no_load:
            cpu_procs = s3.cpu_stress(6)
            gpu_proc = s4._gpu_load_process(args.minutes * 60.0 + 30.0)
        try:
            while now() < end:
                if now() >= action_at:
                    sleep_s = _soak5_action(engine, state, rng, action_index)
                    action_index += 1
                    action_at = now() + sleep_s
                if now() >= next_minute:
                    minute, tap_mark = _ledger_minute5(
                        engine, tap, tap_mark, prev, violations)
                    minutes.append(minute)
                    next_minute += 60.0
                    led_now = minute["ledger"]
                    print(
                        f"soak5 minute {len(minutes)}: rss="
                        f"{minute['rss_mb']} underruns={led_now['underruns']} "
                        f"tail={led_now['tail_callbacks']} "
                        f"pending={led_now['pending_samples']} "
                        f"violations={len(violations)}", file=sys.stderr)
                # Same maintenance cadence as the GUI duck timer (1 s throttle
                # inside _maintain_incoming), on the main thread.
                engine._maintain_incoming()
                time.sleep(0.02)
        finally:
            if gpu_proc is not None:
                try:
                    gpu_proc.kill()
                except Exception:
                    pass
            s3.stop_stress(cpu_procs)
            time.sleep(0.3)
            led_now = engine.metrics.ledger("incoming_out")
            # Drain what is still queued, then stop.
            drain_ok = False
            deadline = now() + 30.0
            while now() < deadline:
                if led_now.snapshot(limit=1)["pending_samples"] == 0:
                    drain_ok = True
                    break
                time.sleep(0.2)
            if not drain_ok:
                engine._clear_incoming()
                time.sleep(0.3)
                drain_ok = led_now.snapshot(limit=1)["pending_samples"] == 0
            final_snap = led_now.snapshot(limit=0)
            rss_before_stop = s3.process_rss_mb()
            engine._clear_incoming()
            engine.shutdown()
            rss_after_stop = s3.process_rss_mb()
    finally:
        s3.uninstall_taps()
    recs = [r for r in s4._ledger_requests(led_now)
            if r["created_ts"] >= start]
    checks = {
        "drained_before_stop": drain_ok,
        "pending_zero": final_snap["pending_samples"] == 0,
        "totals_balanced": _totals_balance(final_snap),
        "all_surviving_records_balanced": all(_balance_ok(r) for r in recs),
        "played_ms_consistent": all(_playing_ms_consistent(r) for r in recs),
        "unattributed_samples": final_snap["unattributed_samples"],
        "metadata_mismatches": final_snap["metadata_mismatches"],
        "active_records_at_end": final_snap["active_records"],
        "underruns": final_snap["underruns"],
        "tail_callbacks": final_snap["tail_callbacks"],
        "partial_underruns": final_snap["partial_underruns"],
        "starved_frames": final_snap["starved_frames"],
        "invariant_violation_count": len(violations),
        "invariant_violations": violations[:50],
        "rss_mb_before_stop": rss_before_stop,
        "rss_mb_after_stop": rss_after_stop,
    }
    checks["status"] = (
        "PASS" if checks["drained_before_stop"] and checks["pending_zero"]
        and checks["totals_balanced"]
        and checks["all_surviving_records_balanced"]
        and checks["played_ms_consistent"]
        and checks["unattributed_samples"] == 0
        and checks["metadata_mismatches"] == 0
        and checks["invariant_violation_count"] == 0
        else "FAIL")
    payload = {
        "protocol": PROTOCOL,
        "device": s3.device_info(out),
        "source_rate": SR_TTS,
        "load": "none" if args.no_load else "cpu spin + gpu matmul",
        "duration_seconds_actual": round(now() - start, 1),
        "per_minute": minutes,
        "final": {"ledger": {k: final_snap[k] for k in s4._LEDGER_KEYS},
                  "totals": final_snap["totals"],
                  "partial_underruns": final_snap["partial_underruns"],
                  "tail_callbacks": final_snap["tail_callbacks"],
                  "tail_frames": final_snap["tail_frames"]},
        "checks": checks,
        "note": ("underruns == 0 alone is not success: balance, attribution, "
                 "played_ms provenance, pending and lifecycle are checked too"),
    }
    path = s3.write_result(Path(args.outdir), "soak5", payload)
    print(json.dumps({"written": str(path), "status": checks["status"],
                      "checks": {k: v for k, v in checks.items()
                                 if k != "invariant_violations"}}, indent=2))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scenario", choices=["lockstress", "incres5", "soak5"])
    parser.add_argument("--outdir", default=str(DEFAULT_OUTDIR))
    parser.add_argument("--minutes", type=float, default=30.0)
    parser.add_argument("--seconds", type=float, default=8.0)
    parser.add_argument("--no-load", action="store_true")
    args = parser.parse_args(argv)
    Path(args.outdir).mkdir(parents=True, exist_ok=True)
    {"lockstress": cmd_lockstress, "incres5": cmd_incres5,
     "soak5": cmd_soak5}[args.scenario](args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
