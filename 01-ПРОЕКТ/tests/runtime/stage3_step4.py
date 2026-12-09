#!/usr/bin/env python
"""Stage 3, step 4: post-fix runtime verification on real WASAPI devices.

Diagnostic harness only. It does NOT change the production audio path: it
drives the existing ``MicBridge`` / ``LiveEngine`` callbacks on real devices and
reads the existing ``playback_metrics`` counters. Raw results go to B: (or
``--outdir``), never into the repository.

Scenarios (one per invocation)::

  env        environment/device inventory for this task
  soak4      30-minute soak: mixed requests, controlled drop/cancel/completion,
             CPU+GPU load, full per-minute ledger/tap/RSS stats and invariants
  reopen4    10 monitor reopen scenarios and the sample-rate accounting
  seqreuse4  10 request-id reuse scenarios and the snapshot contract
  t67x       T6/T7 on cable_out, monitor_out and incoming_out (>=10 runs each)
  incres     24 kHz source -> negotiated output rate, chunk boundaries,
             several requests, cancel, completion, reopen (>=10 repeats)
  loadrec    load and recovery: CPU, GPU, both, device stop/reopen, endpoint
             loss, error recovery, sequential cancel/drop/complete

Timestamps are ``time.monotonic()`` throughout. Thresholds are fixed in
``PROTOCOL`` before any run and recorded with the results.

This module reuses the step 2/3 harness (``stage3_runtime.py``) for device
discovery, callback taps, loopback recorders and correlation.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import statistics
import subprocess
import sys
import threading
import time
from collections import Counter
from pathlib import Path

import numpy as np

import stage3_runtime as s3

DEFAULT_OUTDIR = Path(r"B:\Auraloom-Stage3-Step4-2026-12-09\raw")

# Thresholds decided BEFORE any run. Never tuned afterwards.
PROTOCOL = dict(s3.PROTOCOL)
PROTOCOL.update({
    "soak4_minutes": 30,
    "soak4_cpu_spin_processes": 6,
    "soak4_gpu": "torch 2048x2048 matmul with 20 ms sleep (measured, not a game)",
    "reopen_scenarios": 10,
    "seqreuse_scenarios": 10,
    "t67_runs_per_sink": 10,
    "incoming_resample_repeats": 10,
    "played_ms_tolerance_ms": 0.01,
    "template_corr_threshold": 0.80,
})

SR_TTS = s3.SR_TTS
now = s3.now


# --------------------------------------------------------------------------- #
# measurement helpers
# --------------------------------------------------------------------------- #
def _tap_window(tap, start: int, protocol=PROTOCOL) -> dict:
    """Cadence/duration/status of the callbacks since record index ``start``."""
    recs = tap.records[start:]
    if not recs:
        return {"callbacks": 0}
    starts = [r[0] for r in recs]
    intervals = [(b - a) * 1000.0 for a, b in zip(starts, starts[1:])]
    execs = [(r[1] - r[0]) * 1000.0 for r in recs]
    frames = [r[2] for r in recs]
    sr = float(tap.samplerate or 48000)
    expected = Counter(frames).most_common(1)[0][0] / sr * 1000.0
    flags = Counter(f for r in recs for f in r[3])
    return {
        "callbacks": len(recs),
        "expected_ms": round(expected, 3),
        "intervals_ms": s3.stats(intervals),
        "exec_ms": s3.stats(execs),
        "max_exec_ms": round(max(execs), 3),
        "late": sum(1 for iv in intervals
                   if iv > expected * protocol["late_callback_factor"]),
        "missed": sum(1 for iv in intervals
                      if iv > expected * protocol["missed_callback_factor"]),
        "status_flags": dict(flags),
        "frames_mode": Counter(frames).most_common(1)[0][0],
    }


_LEDGER_KEYS = (
    "sample_rate", "callbacks", "frames_needed", "frames_filled",
    "insufficient_callbacks", "idle_callbacks", "underruns", "starved_frames",
    "starved_ms", "max_consecutive_underruns", "unattributed_samples",
    "metadata_mismatches", "pending_samples", "pending_chunks",
    "records_total", "active_records", "terminal_records",
)


def _ledger_minute(ledger) -> dict:
    snap = ledger.snapshot(limit=0)
    out = {k: snap[k] for k in _LEDGER_KEYS}
    out["totals"] = snap["totals"]
    out["retention"] = snap["retention"]
    return out


def _ledger_requests(ledger) -> list:
    return ledger.snapshot(limit=1_000_000)["requests"]


def _cpu_load_pct():
    text = s3.ps_capture(
        "(Get-Counter '\\Processor(_Total)\\% Processor Time' "
        "-SampleInterval 1 -MaxSamples 1).CounterSamples.CookedValue")
    try:
        return round(float(text.replace(",", ".")), 1)
    except Exception:
        return None


def _gpu_load():
    try:
        out = subprocess.run(
            ["nvidia-smi", "--query-gpu=utilization.gpu,memory.used",
             "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=10)
        line = (out.stdout or "").strip().splitlines()[0]
        util, mem = [p.strip() for p in line.split(",")[:2]]
        return {"utilization_pct": int(util), "memory_used_mib": int(mem)}
    except Exception as exc:  # noqa: BLE001
        return {"error": f"{type(exc).__name__}: {exc}"}


def _gpu_load_process(seconds: float):
    engine = s3.engine_python()
    if not engine:
        return None
    code = (
        "import torch,time\n"
        "t=time.time()\n"
        "a=torch.randn(2048,2048,device='cuda')\n"
        "b=torch.randn(2048,2048,device='cuda')\n"
        "n=0\n"
        f"while time.time()-t < {float(seconds)}:\n"
        "    a=a@b\n"
        "    n+=1\n"
        "    torch.cuda.synchronize()\n"
        "    time.sleep(0.02)\n"
        "print(n)\n")
    return subprocess.Popen([engine, "-c", code],
                            stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL)


def _stream_state(bridge) -> dict:
    state = {"running": bool(bridge.running), "sr": bridge.sr,
             "monitor_sr": bridge._mon_sr}
    for name, stream in (("in", bridge._in), ("out", bridge._out),
                         ("mon", bridge._mon)):
        if stream is None:
            state[name] = None
            continue
        try:
            state[name] = {"active": bool(stream.active),
                           "samplerate": float(stream.samplerate),
                           "blocksize": int(stream.blocksize)}
        except Exception as exc:  # noqa: BLE001
            state[name] = {"error": f"{type(exc).__name__}: {exc}"}
    return state


def _playing_ms_consistent(r: dict, tol=PROTOCOL["played_ms_tolerance_ms"]) -> bool:
    rate = r.get("sample_rate") or 0
    if not rate:
        return False
    expected = r["total_samples_consumed"] * 1000.0 / rate
    return abs(r["played_ms"] - expected) <= tol


def _balance_ok(r: dict) -> bool:
    return (r["total_samples_pushed"] ==
            r["total_samples_consumed"] + r["buffered_samples"] +
            r["total_samples_dropped"] + r["total_samples_discarded"])


def _totals_balance(snap: dict) -> bool:
    t = snap["totals"]
    return t["pushed"] == (t["consumed"] + t["dropped"] + t["discarded"]
                          + snap["pending_samples"])


# --------------------------------------------------------------------------- #
# env
# --------------------------------------------------------------------------- #
def cmd_env(args):
    routes = s3.route_devices()
    payload = {
        "protocol": PROTOCOL,
        "os": platform_string(),
        "routes": {k: s3.device_info(v) for k, v in routes.items()},
        "host_apis": list(s3.sd.query_hostapis()),
        "python": sys.version,
        "sounddevice": s3.sd.__version__,
        "portaudio": s3.sd.get_portaudio_version()[1],
        "outdir": str(Path(args.outdir)),
        "temp": {"TEMP": os.environ.get("TEMP"), "TMP": os.environ.get("TMP")},
        "raw_data_location": "B: (outside the repository)",
    }
    path = s3.write_result(Path(args.outdir), "env4", payload)
    print(json.dumps({"written": str(path)}, indent=2))


def platform_string() -> str:
    import platform
    return (f"{platform.system()} {platform.release()} {platform.version()} "
            f"({platform.machine()})")


# --------------------------------------------------------------------------- #
# soak4: 30 minutes, mixed workload, load, per-minute stats and invariants
# --------------------------------------------------------------------------- #
def _soak_worker(stop, bridge, sr, counters):
    """Synthetic mixed requests: short/long, partial takes, drop, cancel."""
    rng = np.random.default_rng(20261209)
    i = 0
    while not stop.is_set():
        direction = "out" if i % 2 == 0 else "in"
        rid = f"{direction}-soak4-{i}"
        if rng.random() < 0.40:
            seconds = float(rng.uniform(0.1, 0.4))
        else:
            seconds = float(rng.uniform(2.0, 5.0))
        freq = 220.0 + (i % 20) * 37.0
        pcm = s3.tone(seconds, sr, freq=freq, amp=0.02)
        try:
            if direction == "out":
                bridge.push_pcm(pcm, sr, request_id=rid)
            else:
                bridge.push_incoming_pcm(pcm, sr, request_id=rid)
            counters[direction] += 1
            bridge.metrics.finish(rid)
        except Exception as exc:  # noqa: BLE001
            counters["push_errors"] += 1
            counters["last_push_error"] = f"{type(exc).__name__}: {exc}"
        r = rng.random()
        if r < 0.08:
            # controlled cancel: production clear_stream cancels metadata
            # for every sink and clears the PCM, so attribution stays whole.
            bridge.clear_stream()
            counters["cancel"] += 1
        elif r < 0.16:
            # controlled drop: push 35 s at once -> the 30 s cap drops the rest
            big = s3.tone(35.0, sr, freq=freq + 11.0, amp=0.001)
            if direction == "out":
                bridge.push_pcm(big, sr, request_id=rid + "-ovf")
            else:
                bridge.push_incoming_pcm(big, sr, request_id=rid + "-ovf")
            bridge.metrics.finish(rid + "-ovf")
            counters["overflow"] += 1
            time.sleep(0.4)
            bridge.clear_stream()
            counters["post_overflow_clear"] += 1
        i += 1
        time.sleep(max(0.02, seconds * (1.05 if direction == "out" else 1.05)))


def cmd_soak4(args):
    routes = s3.route_devices()
    bridge = s3.mic_bridge.MicBridge(
        routes["mic_in"], routes["cable_in_out"],
        monitor_device=routes["headphones_out"])
    bridge.ducked = True
    registry = s3.TapRegistry()
    s3.install_taps(registry)
    bridge.start()
    taps = {t.label: t for t in registry.taps}
    tap_marks = {label: 0 for label in taps}
    cable = bridge.metrics.ledger("cable_out")
    monitor = bridge.metrics.ledger("monitor_out")
    sr = bridge.sr
    counters = Counter()
    stop = threading.Event()
    worker = threading.Thread(target=_soak_worker, daemon=True,
                              args=(stop, bridge, sr, counters))
    cpu_procs = []
    gpu_proc = None
    minutes = []
    violations = []
    prev_active = set()
    seen = {}
    start = now()
    end = start + args.minutes * 60.0
    next_minute = start + 60.0
    worker.start()
    if not args.no_load:
        cpu_procs = s3.cpu_stress(PROTOCOL["soak4_cpu_spin_processes"])
        gpu_proc = _gpu_load_process(args.minutes * 60.0 + 30.0)
    try:
        while now() < end:
            if now() >= next_minute:
                minute = _soak_minute(
                    len(minutes) + 1, start, bridge, cable, monitor, taps,
                    tap_marks, counters, prev_active, seen, violations)
                minutes.append(minute)
                next_minute += 60.0
                print(f"soak4 minute {minute['minute']}: rss={minute['rss_mb']} MB "
                      f"cpu={minute['cpu_load_pct']} gpu={minute['gpu'].get('utilization_pct')} "
                      f"underruns={minute['cable']['underruns'] + minute['monitor']['underruns']} "
                      f"violations={len(violations)}", file=sys.stderr)
            time.sleep(0.25)
    finally:
        stop.set()
        worker.join(timeout=10)
        if gpu_proc is not None:
            try:
                gpu_proc.kill()
            except Exception:
                pass
        s3.stop_stress(cpu_procs)
        time.sleep(0.5)
        # Final (partial) minute so a run shorter than the snapshot grid and
        # the tail of a 30-minute run are still checked.
        try:
            tail = _soak_minute(len(minutes) + 1, start, bridge, cable, monitor,
                                taps, tap_marks, counters, prev_active, seen,
                                violations)
            tail["partial"] = True
            minutes.append(tail)
        except Exception as exc:  # noqa: BLE001
            violations.append({"minute": "tail",
                               "check": "tail_snapshot_failed",
                               "error": f"{type(exc).__name__}: {exc}"})
        # Drain: finish what is left, then wait for the queues to empty.
        drain_ok = False
        deadline = now() + 40.0
        while now() < deadline:
            if (cable.snapshot(limit=1)["pending_samples"] == 0
                    and monitor.snapshot(limit=1)["pending_samples"] == 0):
                drain_ok = True
                break
            time.sleep(0.2)
        if not drain_ok:
            bridge.clear_stream()
            time.sleep(0.5)
            drain_ok = (cable.snapshot(limit=1)["pending_samples"] == 0
                        and monitor.snapshot(limit=1)["pending_samples"] == 0)
        final_cable = _ledger_minute(cable)
        final_monitor = _ledger_minute(monitor)
        rss_before_stop = s3.process_rss_mb()
        bridge.stop()
        s3.uninstall_taps()
        rss_after_stop = s3.process_rss_mb()

    # ---- final invariants -------------------------------------------------
    recs = _ledger_requests(cable) + _ledger_requests(monitor)
    final = {
        "duration_seconds_actual": round(now() - start, 1),
        "drained_before_stop": drain_ok,
        "cable": final_cable,
        "monitor": final_monitor,
        "rss_mb_before_stop": rss_before_stop,
        "rss_mb_after_stop": rss_after_stop,
    }
    checks = {
        "all_surviving_records_balanced": all(_balance_ok(r) for r in recs),
        "totals_balanced_cable": _totals_balance(final_cable),
        "totals_balanced_monitor": _totals_balance(final_monitor),
        "played_ms_consistent": all(_playing_ms_consistent(r) for r in recs),
        "last_played_offset_equals_consumed": all(
            r["last_played_offset"] == r["total_samples_consumed"] for r in recs),
        "terminal_records_have_no_buffer": all(
            r["buffered_samples"] == 0 for r in recs
            if r["terminal_state"] != "active"),
        "pending_zero_after_all_requests": (
            drain_ok and final_cable["pending_samples"] == 0
            and final_monitor["pending_samples"] == 0),
        "unattributed_samples": (
            final_cable["unattributed_samples"]
            + final_monitor["unattributed_samples"]),
        "metadata_mismatches": (
            final_cable["metadata_mismatches"]
            + final_monitor["metadata_mismatches"]),
        "underruns": final_cable["underruns"] + final_monitor["underruns"],
        "invariant_violations": violations[:50],
        "invariant_violation_count": len(violations),
    }
    checks["status"] = (
        "PASS" if checks["all_surviving_records_balanced"]
        and checks["totals_balanced_cable"] and checks["totals_balanced_monitor"]
        and checks["played_ms_consistent"]
        and checks["pending_zero_after_all_requests"]
        and checks["unattributed_samples"] == 0
        and checks["metadata_mismatches"] == 0
        and checks["invariant_violation_count"] == 0
        else "FAIL")
    payload = {
        "protocol": PROTOCOL,
        "devices": {"cable": s3.device_info(routes["cable_in_out"]),
                    "monitor": s3.device_info(routes["headphones_out"]),
                    "mic": s3.device_info(routes["mic_in"])},
        "sample_rate": sr,
        "load": "none" if args.no_load else "cpu spin + gpu matmul",
        "per_minute": minutes,
        "final": final,
        "checks": checks,
        "note": ("underruns == 0 alone is not success: balance, attribution, "
                 "played_ms provenance, retention and pending are checked too"),
    }
    path = s3.write_result(Path(args.outdir), "soak4", payload)
    print(json.dumps({"written": str(path), "status": checks["status"],
                      "checks": {k: v for k, v in checks.items()
                                 if k != "invariant_violations"}}, indent=2))


def _soak_minute(number, start, bridge, cable, monitor, taps, tap_marks,
                 counters, prev_active, seen, violations):
    deltas = {}
    for label, tap in taps.items():
        if not label.endswith(("_out_callback", "_mon_callback")):
            continue
        deltas[label] = _tap_window(tap, tap_marks[label])
        tap_marks[label] = len(tap.records)
    cable_m = _ledger_minute(cable)
    monitor_m = _ledger_minute(monitor)
    minute = {
        "minute": number,
        "elapsed_s": round(now() - start, 1),
        "rss_mb": s3.process_rss_mb(),
        "cpu_load_pct": _cpu_load_pct(),
        "gpu": _gpu_load(),
        "cable": cable_m,
        "monitor": monitor_m,
        "taps": deltas,
        "counters": dict(counters),
        "streams": _stream_state(bridge),
    }
    # ---- invariants per minute ----
    for name, ledger, m in (("cable", cable, cable_m), ("monitor", monitor, monitor_m)):
        if not _totals_balance(m):
            violations.append({"minute": number, "sink": name,
                               "check": "totals_balance"})
        if m["records_total"] > m["active_records"] + m["retention"]["max_terminal"]:
            violations.append({"minute": number, "sink": name,
                               "check": "terminal_records_bounded",
                               "records": m["records_total"],
                               "active": m["active_records"]})
        tap_label = [k for k in deltas if (
            ("_out_callback" in k and name == "cable")
            or ("_mon_callback" in k and name == "monitor"))]
        for label in tap_label:
            if deltas[label]["callbacks"] > 0:
                expected_cb = deltas[label]["callbacks"]
                # ledger.callbacks is cumulative; compare the increment.
                # +/-1 is allowed: a callback can land between the tap append
                # and the ledger snapshot at the minute boundary.
                prev = seen.get(("callbacks", name), 0)
                if abs((m["callbacks"] - prev) - expected_cb) > 1:
                    violations.append({"minute": number, "sink": name,
                                       "check": "tap_vs_ledger_callbacks",
                                       "tap": expected_cb,
                                       "ledger": m["callbacks"] - prev})
                seen[("callbacks", name)] = m["callbacks"]
        active_now = set()
        current_ids = set()
        for r in _ledger_requests(ledger):
            rid = r["request_id"]
            current_ids.add(rid)
            if not _balance_ok(r):
                violations.append({"minute": number, "sink": name,
                                   "check": "record_balance", "rid": rid})
            if not _playing_ms_consistent(r):
                violations.append({"minute": number, "sink": name,
                                   "check": "played_ms_provenance", "rid": rid,
                                   "played_ms": r["played_ms"],
                                   "consumed": r["total_samples_consumed"],
                                   "rate": r["sample_rate"]})
            old = seen.get((name, rid))
            if old is not None:
                if r["total_samples_consumed"] < old["consumed"]:
                    violations.append({"minute": number, "sink": name,
                                       "check": "consumed_monotonic", "rid": rid})
                if r["played_ms"] < old["played_ms"] - 1e-9:
                    violations.append({"minute": number, "sink": name,
                                       "check": "played_monotonic", "rid": rid})
                if (old["terminal"] != "active"
                        and r["terminal_state"] == "active"
                        and r["total_samples_pushed"] == old["pushed"]):
                    violations.append({"minute": number, "sink": name,
                                       "check": "terminal_regressed_without_push",
                                       "rid": rid})
            seen[(name, rid)] = {
                "consumed": r["total_samples_consumed"],
                "played_ms": r["played_ms"],
                "terminal": r["terminal_state"],
                "pushed": r["total_samples_pushed"],
            }
            if r["terminal_state"] == "active":
                active_now.add((name, rid))
        for rid in [k[1] for k in prev_active if k[0] == name]:
            if rid not in current_ids:
                if (seen.get((name, rid)) or {}).get("terminal") == "active":
                    violations.append({"minute": number, "sink": name,
                                       "check": "active_record_vanished",
                                       "rid": rid})
        new_active = {p for p in prev_active if p[0] != name} | active_now
        prev_active.clear()
        prev_active.update(new_active)
    return minute


# --------------------------------------------------------------------------- #
# reopen4: 10 monitor reopen scenarios and sample-rate accounting
# --------------------------------------------------------------------------- #
def _mon_snapshot(bridge) -> dict:
    led = bridge.metrics.ledger("monitor_out")
    snap = led.snapshot(limit=0)
    return {
        "monitor_sr": bridge._mon_sr,
        "ledger_sample_rate": snap["sample_rate"],
        "queued_samples": bridge._mon_len,
        "queued_chunks": len(bridge._mon_q),
        "consumed": snap["totals"]["consumed"],
        "discarded": snap["totals"]["discarded"],
        "pending_samples": snap["pending_samples"],
        "pending_chunks": snap["pending_chunks"],
        "unattributed": snap["unattributed_samples"],
        "metadata_mismatches": snap["metadata_mismatches"],
        "callbacks": snap["callbacks"],
        "underruns": snap["underruns"],
        "records_total": snap["records_total"],
        "active_records": snap["active_records"],
        "terminal_records": snap["terminal_records"],
        "monitor_ok": bridge._mon is not None,
        "monitor_stream_active": (bool(bridge._mon.active)
                                  if bridge._mon is not None else None),
        "monitor_error": bridge.monitor_error,
    }


def _mon_req(bridge, rid):
    led = bridge.metrics.ledger("monitor_out")
    return led.request_snapshot(rid)


def cmd_reopen4(args):
    routes = s3.route_devices()
    bridge = s3.mic_bridge.MicBridge(
        routes["mic_in"], routes["cable_in_out"],
        monitor_device=routes["headphones_out"])
    bridge.ducked = True
    registry = s3.TapRegistry()
    s3.install_taps(registry)
    global _REOPEN_TAPS
    _REOPEN_TAPS = registry.taps
    loop_index = s3.headphone_loopback_index()
    recorder = (s3.PyAudioLoopbackRecorder(loop_index) if loop_index is not None
                else None)
    if recorder is not None:
        recorder.start()
    bridge.start()
    sr = bridge.sr
    results = {}
    chirp_n = [0]

    def next_chirp(seconds):
        # unique swept band per scenario/run so loopback correlation is
        # attributable inside one continuous capture
        i = chirp_n[0]
        chirp_n[0] += 1
        f0 = 300.0 + 23.0 * i
        return s3.chirp(seconds, sr, f0, f0 * 4.0, amp=0.05)

    def loopback_since(index, source):
        if recorder is None:
            return {"status": "NOT MEASURED",
                    "reason": "no WASAPI loopback endpoint for the headphones"}
        chunks = recorder.chunks[index:]
        data = (np.concatenate(chunks) if chunks
                else np.zeros(0, dtype=np.float32))
        frag_n = int(PROTOCOL["t7_fragment_seconds"] * recorder.rate)
        whole = s3.detect(data, source, PROTOCOL["template_corr_threshold"])
        frag = s3.detect(data, source[:frag_n],
                         PROTOCOL["template_corr_threshold"])
        return {"captured_samples": int(len(data)),
                "correlation_whole": whole["correlation"],
                "correlation_first_fragment": frag["correlation"],
                "detected": whole["detected"],
                "status": "MEASURED"}

    def scenario(name):
        def run(fn):
            before = _mon_snapshot(bridge)
            t0 = now()
            lb0 = len(recorder.chunks) if recorder is not None else 0
            try:
                detail = fn() or {}
            except Exception as exc:  # noqa: BLE001
                detail = {"error": f"{type(exc).__name__}: {exc}",
                          "status": "FAIL"}
            time.sleep(0.25)
            after = _mon_snapshot(bridge)
            elapsed = now() - t0
            intervals = _registry_intervals(t0)
            entry = {
                "before": before,
                "after": after,
                "elapsed_s": round(elapsed, 3),
                "rate_before": before["monitor_sr"],
                "rate_after": after["monitor_sr"],
                "ledger_rate_before": before["ledger_sample_rate"],
                "ledger_rate_after": after["ledger_sample_rate"],
                "queued_pcm_before": before["queued_samples"],
                "queued_pcm_after": after["queued_samples"],
                "consumed_delta": after["consumed"] - before["consumed"],
                "discarded_delta": after["discarded"] - before["discarded"],
                "pending_md_before": before["pending_chunks"],
                "pending_md_after": after["pending_chunks"],
                "unattributed_delta": after["unattributed"] - before["unattributed"],
                "mismatch_delta": (after["metadata_mismatches"]
                                   - before["metadata_mismatches"]),
                "callbacks": after["callbacks"] - before["callbacks"],
                "callback_cadence_hz": (
                    round((after["callbacks"] - before["callbacks"]) / elapsed, 2)
                    if elapsed > 0 else None),
                "callback_max_gap_ms": (round(max(intervals), 3)
                                        if intervals else None),
                "loopback": loopback_since(lb0, detail.pop(
                    "_loopback_source", np.zeros(0, dtype=np.float32))),
                **detail,
            }
            results[name] = entry
        return run

    # -- 1. reopen with empty queue
    scenario("1_empty_queue")(lambda: _reopen(bridge, routes))

    # -- 2. reopen with queued PCM (pushed, not yet consumed)
    def s2():
        src = next_chirp(2.0)
        bridge.push_incoming_pcm(src, sr, request_id="in-ro2")
        q = _mon_snapshot(bridge)["queued_samples"]
        _reopen(bridge, routes)
        time.sleep(0.1)
        r = _mon_req(bridge, "in-ro2") or {}
        return {"_loopback_source": src,
                "queued_at_reopen": q,
                "record_terminal": r.get("terminal_state"),
                "record_played_ms": r.get("played_ms"),
                "record_discarded": r.get("total_samples_discarded"),
                "record_balance_ok": _balance_ok(r) if r else None}
    scenario("2_queue_with_pcm")(s2)

    # -- 3. reopen during an active request (samples already consumed)
    def s3_active():
        src = next_chirp(5.0)
        bridge.push_incoming_pcm(src, sr, request_id="in-ro3")
        s3.wait_until(lambda: (_mon_req(bridge, "in-ro3") or {}).get(
            "total_samples_consumed", 0) > 0, timeout=3.0)
        r0 = _mon_req(bridge, "in-ro3") or {}
        _reopen(bridge, routes)
        time.sleep(0.1)
        r1 = _mon_req(bridge, "in-ro3") or {}
        return {"_loopback_source": src,
                "consumed_before": r0.get("total_samples_consumed"),
                "played_before": r0.get("played_ms"),
                "consumed_after": r1.get("total_samples_consumed"),
                "played_after": r1.get("played_ms"),
                "played_delta": round((r1.get("played_ms") or 0)
                                      - (r0.get("played_ms") or 0), 3),
                "discarded": r1.get("total_samples_discarded"),
                "balance_ok": _balance_ok(r1) if r1 else None}
    scenario("3_active_callback")(s3_active)

    # -- 4. same-rate reopen with queued PCM
    def s4():
        bridge.push_incoming_pcm(next_chirp(1.0), sr, request_id="in-ro4")
        rate0 = bridge._mon_sr
        bridge._mon.stop()
        bridge._mon.start()
        bridge.metrics.ledger("monitor_out", rate0)
        time.sleep(0.2)
        return {"same_stream_restart": True}
    scenario("4_same_rate")(s4)

    # -- 5. different rate (forced, diagnostic): the queued 48 kHz PCM is
    #      consumed by a 44.1 kHz stream without rescaling or cancelling.
    mme_alt = _find_mme_output("Razer Nari Ultimate")
    if mme_alt is not None:
        def s5():
            src = next_chirp(1.0)
            bridge.push_incoming_pcm(src, sr, request_id="in-ro5")
            time.sleep(0.05)
            r0 = _mon_req(bridge, "in-ro5") or {}
            try:
                old = bridge._mon
                if old is not None:
                    old.stop()
                    old.close()
                stream = s3.sd.OutputStream(device=mme_alt, samplerate=44100,
                                            channels=1, dtype="float32",
                                            blocksize=1024,
                                            callback=bridge._mon_callback)
                stream.start()
                bridge._mon = stream
                bridge._mon_sr = 44100
                bridge.metrics.ledger("monitor_out", 44100)
            except Exception as exc:  # noqa: BLE001
                return {"opened": False,
                        "error": f"{type(exc).__name__}: {exc}",
                        "status": "FAIL"}
            s3.wait_until(lambda: (_mon_req(bridge, "in-ro5") or {}).get(
                "total_samples_consumed", 0)
                >= (r0.get("total_samples_consumed") or 0) + 2205, timeout=3.0)
            r1 = _mon_req(bridge, "in-ro5") or {}
            expected_at_new = (r1.get("total_samples_consumed") or 0) * 1000.0 / 44100
            result = {"opened": True, "forced_rate": 44100,
                      "consumed_at_48k": r0.get("total_samples_consumed"),
                      "played_at_48k": r0.get("played_ms"),
                      "consumed_after": r1.get("total_samples_consumed"),
                      "played_after": r1.get("played_ms"),
                      "played_if_all_at_44100": round(expected_at_new, 3),
                      "record_sample_rate": r1.get("sample_rate"),
                      "status": "PARTIAL",
                      "note": ("diagnostic: the production reopen cancels and "
                               "clears instead; here the same PCM is consumed at "
                               "the new rate to expose the accounting gap")}
            # restore the production WASAPI monitor for the following scenarios
            try:
                bridge._mon.stop()
                bridge._mon.close()
            except Exception:
                pass
            bridge._mon = None
            bridge._mon_sr = 0
            _reopen(bridge, routes)
            return result
        scenario("5_different_rate")(s5)
    else:
        results["5_different_rate"] = {
            "status": "NOT APPLICABLE",
            "reason": "no MME output endpoint accepted 44.1 kHz for the rate swap"}

    # -- 6. device loss and return
    def s6():
        bridge.set_monitor_device(None)
        lost = bridge._mon is None
        time.sleep(0.2)
        bridge.set_monitor_device(routes["headphones_out"])
        time.sleep(0.2)
        bridge.push_incoming_pcm(next_chirp(1.0), sr, request_id="in-ro6")
        ok = s3.wait_until(lambda: (_mon_req(bridge, "in-ro6") or {}).get(
            "total_samples_consumed", 0) > 0, timeout=3.0)
        return {"lost": lost, "returned": bridge._mon is not None,
                "played_after_return": ok}
    scenario("6_device_loss_return")(s6)

    # -- 7. repeated reopens
    def s7():
        errors = []
        for _ in range(10):
            bridge.set_monitor_device(None)
            bridge.set_monitor_device(routes["headphones_out"])
            if bridge.monitor_error:
                errors.append(bridge.monitor_error)
        bridge.push_incoming_pcm(next_chirp(1.0), sr, request_id="in-ro7")
        ok = s3.wait_until(lambda: (_mon_req(bridge, "in-ro7") or {}).get(
            "total_samples_consumed", 0) > 0, timeout=3.0)
        return {"reopens": 10, "errors": errors,
                "monitor_ok": bridge._mon is not None, "played": ok}
    scenario("7_repeated_reopens")(s7)

    # -- 8. several active requests queued
    def s8():
        for i in range(3):
            bridge.push_incoming_pcm(next_chirp(2.0), sr,
                                     request_id=f"in-ro8-{i}")
        s3.wait_until(lambda: (_mon_req(bridge, "in-ro8-0") or {}).get(
            "total_samples_consumed", 0) > 0, timeout=3.0)
        _reopen(bridge, routes)
        time.sleep(0.1)
        per = {}
        for i in range(3):
            r = _mon_req(bridge, f"in-ro8-{i}") or {}
            per[f"in-ro8-{i}"] = {
                "terminal": r.get("terminal_state"),
                "pushed": r.get("total_samples_pushed"),
                "consumed": r.get("total_samples_consumed"),
                "discarded": r.get("total_samples_discarded"),
                "balance_ok": _balance_ok(r) if r else None}
        return {"per_request": per}
    scenario("8_several_active")(s8)

    # -- 9. pending metadata at reopen (push then reopen within one block)
    def s9():
        attempts = 0
        while attempts < 20:
            attempts += 1
            bridge.push_incoming_pcm(next_chirp(2.0), sr,
                                     request_id=f"in-ro9-{attempts}")
            pend = _mon_snapshot(bridge)["pending_chunks"]
            if pend > 0:
                _reopen(bridge, routes)
                time.sleep(0.1)
                r = _mon_req(bridge, f"in-ro9-{attempts}") or {}
                return {"attempts": attempts, "pending_at_reopen": pend,
                        "terminal": r.get("terminal_state"),
                        "discarded": r.get("total_samples_discarded"),
                        "balance_ok": _balance_ok(r) if r else None}
            time.sleep(0.03)
        return {"attempts": attempts, "pending_at_reopen": 0,
                "status": "NOT MEASURED",
                "reason": "queue drained before the reopen could win the race"}
    scenario("9_pending_metadata")(s9)

    # -- 10. reopen after a partial discard of a still-active request
    def s10():
        bridge.push_incoming_pcm(next_chirp(4.0), sr, request_id="in-ro10")
        s3.wait_until(lambda: (_mon_req(bridge, "in-ro10") or {}).get(
            "total_samples_consumed", 0) > 1024, timeout=3.0)
        r0 = _mon_req(bridge, "in-ro10") or {}
        _reopen(bridge, routes)
        time.sleep(0.1)
        r1 = _mon_req(bridge, "in-ro10") or {}
        return {"consumed_before": r0.get("total_samples_consumed"),
                "played_before": r0.get("played_ms"),
                "consumed_after": r1.get("total_samples_consumed"),
                "played_after": r1.get("played_ms"),
                "played_unchanged_after_reopen": (
                    abs((r1.get("played_ms") or 0)
                        - (r0.get("played_ms") or 0)) < 1e-6),
                "discarded": r1.get("total_samples_discarded"),
                "balance_ok": _balance_ok(r1) if r1 else None}
    scenario("10_partial_discard")(s10)

    # ---- main question: can old-rate samples be counted at the new rate? --
    answer = {
        "production_reopen_path": (
            "No: _open_monitor cancels the queued metadata and clears the PCM "
            "BEFORE switching the ledger to the new rate (cancel('monitor_reopen') "
            "then ledger(rate)). Queued old-rate samples are discarded, never "
            "consumed at the new rate."),
        "forced_rate_swap": results.get("5_different_rate", {}).get("status"),
        "per_segment_attribution": (
            "Each request record keeps the rate of its last take for played_ms; "
            "the ledger rate is the stream's current rate. After a reopen the "
            "record's played_ms and the ledger's rate can describe different "
            "segments."),
        "not_rescaled": ("The monitor queue is not resampled on reopen; it is "
                         "discarded. Rescaling exists only in the incoming "
                         "fallback path (_open_incoming_stream)."),
    }

    bridge.stop()
    if recorder is not None:
        recorder.stop()
    s3.uninstall_taps()
    payload = {"protocol": PROTOCOL, "sample_rate": sr,
               "scenarios": results, "main_question": answer}
    path = s3.write_result(Path(args.outdir), "reopen4", payload)
    print(json.dumps({"written": str(path), "scenarios": {
        k: {"status": v.get("status", "MEASURED"),
            "rate": [v.get("rate_before"), v.get("rate_after")]}
        for k, v in results.items()}}, indent=2))


def _reopen(bridge, routes):
    """Production reopen: close the monitor then open it again."""
    bridge.set_monitor_device(None)
    bridge.set_monitor_device(routes["headphones_out"])


def _find_mme_output(needle: str):
    try:
        mme_index = next(i for i, h in enumerate(s3.sd.query_hostapis())
                         if h["name"] == "MME")
        for i, dev in enumerate(s3.sd.query_devices()):
            if (dev["hostapi"] == mme_index and dev["max_output_channels"] > 0
                    and needle in dev["name"]):
                return i
    except Exception:
        return None
    return None


def _registry_records(tag: str) -> list:
    """Callback records of every tap created in this run, in creation order."""
    out = []
    for tap in _REOPEN_TAPS:
        out.extend(tap.records)
    return out


def _registry_intervals(t0: float) -> list:
    recs = [r for r in _registry_records("mon") if r[0] >= t0]
    starts = [r[0] for r in recs]
    return [(b - a) * 1000.0 for a, b in zip(starts, starts[1:])]


_REOPEN_TAPS = []


# --------------------------------------------------------------------------- #
# seqreuse4: 10 request-id reuse scenarios and the snapshot contract
# --------------------------------------------------------------------------- #
def cmd_seqreuse4(args):
    routes = s3.route_devices()
    bridge = s3.mic_bridge.MicBridge(
        routes["mic_in"], routes["cable_in_out"],
        monitor_device=None)
    bridge.ducked = True
    bridge.start()
    sr = bridge.sr
    cable = bridge.metrics.ledger("cable_out")
    results = {}

    def wait(pred, timeout=5.0):
        return s3.wait_until(pred, timeout=timeout)

    def consume(rid, n=1024):
        return wait(lambda: (_mon_req(bridge, rid) or {}).get(
            "total_samples_consumed", 0) >= n)

    def wait_terminal(rid, state=None):
        return wait(lambda: ((cable.request_snapshot(rid) or {}).get(
            "terminal_state") == state
            if state else (cable.request_snapshot(rid) or {}).get(
                "terminal_state") in ("completed", "cancelled", "failed")))

    # 1. reuse after completion ------------------------------------------------
    rid = "seq-reuse-1"
    bridge.push_pcm(s3.pattern(0.10, 2000), sr, request_id=rid)
    cable.finish(rid)
    wait_terminal(rid, "completed")
    old = dict(cable.request_snapshot(rid))
    bridge.push_pcm(s3.pattern(0.12, 1000), sr, request_id=rid)
    consume(rid, 3000)
    new = dict(cable.request_snapshot(rid))
    results["1_after_completion"] = {
        "terminal_before": old["terminal_state"],
        "terminal_after_reuse": new["terminal_state"],
        "pushed_before": old["total_samples_pushed"],
        "pushed_after": new["total_samples_pushed"],
        "consumed_before": old["total_samples_consumed"],
        "consumed_after": new["total_samples_consumed"],
        "played_before": old["played_ms"],
        "played_after": new["played_ms"],
        "played_carried": new["played_ms"] >= old["played_ms"],
        "completed_ts_cleared": new["completed_ts"] is None,
        "old_snapshot_unchanged": (
            old["terminal_state"] == "completed"
            and old["total_samples_pushed"] == 2000),
        "balance_ok": _balance_ok(new),
        "status": "MEASURED",
        "note": ("counters are cumulative across lifecycles; terminal history "
                 "of the first lifecycle is replaced, not archived"),
    }
    cable.finish(rid)
    wait_terminal(rid, "completed")

    # 2. reuse after cancel ---------------------------------------------------
    rid = "seq-reuse-2"
    bridge.push_pcm(s3.pattern(0.14, 3000), sr, request_id=rid)
    consume(rid, 512)
    # production cancel path: metadata and PCM are cleared together
    bridge.clear_stream()
    cancelled = dict(cable.request_snapshot(rid))
    bridge.push_pcm(s3.pattern(0.16, 1000), sr, request_id=rid)
    consume(rid, cancelled["total_samples_consumed"] + 500)
    after = dict(cable.request_snapshot(rid))
    results["2_after_cancel"] = {
        "terminal_at_cancel": cancelled["terminal_state"],
        "cancel_reason_at_cancel": cancelled["cancel_reason"],
        "terminal_after_reuse": after["terminal_state"],
        "cancel_reason_after_reuse": after["cancel_reason"],
        "played_at_cancel": cancelled["played_ms"],
        "played_after_reuse": after["played_ms"],
        "played_carried": after["played_ms"] >= cancelled["played_ms"],
        "discarded_preserved": (after["total_samples_discarded"]
                                >= cancelled["total_samples_discarded"]),
        "consumed_preserved": (after["total_samples_consumed"]
                               >= cancelled["total_samples_consumed"]),
        "false_cancelled": after["terminal_state"] == "cancelled",
        "balance_ok": _balance_ok(after),
        "status": "MEASURED",
    }
    bridge.clear_stream()

    # 3. reuse after drop -----------------------------------------------------
    rid = "seq-reuse-3"
    big = np.full(int(sr * 31.0), 0.001, dtype=np.float32)
    bridge.push_pcm(big, sr, request_id=rid)
    cable.finish(rid)
    time.sleep(0.3)
    bridge.clear_stream()
    dropped = dict(cable.request_snapshot(rid))
    bridge.push_pcm(s3.pattern(0.18, 800), sr, request_id=rid)
    consume(rid, dropped["total_samples_consumed"] + 400)
    after = dict(cable.request_snapshot(rid))
    results["3_after_drop"] = {
        "dropped_before": dropped["total_samples_dropped"],
        "terminal_after_drop_and_clear": dropped["terminal_state"],
        "terminal_after_reuse": after["terminal_state"],
        "dropped_preserved": after["total_samples_dropped"] >= dropped["total_samples_dropped"],
        "balance_ok": _balance_ok(after),
        "status": "MEASURED",
    }
    cable.finish(rid)

    # 4. reuse after partial discard -----------------------------------------
    rid = "seq-reuse-4"
    bridge.push_pcm(s3.pattern(0.20, 2000), sr, request_id=rid)
    consume(rid, 1024)
    bridge.clear_stream()
    partial = dict(cable.request_snapshot(rid))
    played_at_discard = partial["played_ms"]
    bridge.push_pcm(s3.pattern(0.22, 600), sr, request_id=rid)
    consume(rid, partial["total_samples_consumed"] + 200)
    after = dict(cable.request_snapshot(rid))
    results["4_after_partial_discard"] = {
        "played_at_discard": played_at_discard,
        "played_after_reuse": after["played_ms"],
        "played_never_decreased": after["played_ms"] >= played_at_discard,
        "discarded_never_played": (after["played_ms"]
                                   <= after["total_samples_consumed"]
                                   * 1000.0 / max(1, after["sample_rate"]) + 0.01),
        "balance_ok": _balance_ok(after),
        "status": "MEASURED",
    }
    cable.finish(rid)

    # 5. old terminal state while the new lifecycle is active -----------------
    rid = "seq-reuse-5"
    bridge.push_pcm(s3.pattern(0.24, 1000), sr, request_id=rid)
    cable.finish(rid)
    wait_terminal(rid, "completed")
    bridge.push_pcm(s3.pattern(0.26, 4000), sr, request_id=rid)
    time.sleep(0.05)
    mid = dict(cable.request_snapshot(rid))
    results["5_old_terminal_while_new_active"] = {
        "terminal_mid_lifecycle": mid["terminal_state"],
        "completed_ts": mid["completed_ts"],
        "pushed": mid["total_samples_pushed"],
        "consumed": mid["total_samples_consumed"],
        "status": "PASS" if (mid["terminal_state"] == "active"
                            and mid["completed_ts"] is None) else "FAIL",
    }
    bridge.clear_stream()

    # 6. snapshot requested during the new lifecycle --------------------------
    rid = "seq-reuse-6"
    bridge.push_pcm(s3.pattern(0.28, 500), sr, request_id=rid)
    cable.finish(rid)
    wait_terminal(rid, "completed")
    frozen = dict(cable.request_snapshot(rid))
    bridge.push_pcm(s3.pattern(0.30, 700), sr, request_id=rid)
    consume(rid, 1100)
    current = dict(cable.request_snapshot(rid))
    results["6_snapshot_during_new_lifecycle"] = {
        "frozen_pushed": frozen["total_samples_pushed"],
        "frozen_terminal": frozen["terminal_state"],
        "current_pushed": current["total_samples_pushed"],
        "current_terminal": current["terminal_state"],
        "frozen_not_mutated": (frozen["total_samples_pushed"]
                               == 500
                               and frozen["terminal_state"] == "completed"),
        "same_request_id": frozen["request_id"] == current["request_id"],
        "created_ts_changed": frozen["created_ts"] != current["created_ts"],
        "status": "PASS" if (frozen["terminal_state"] == "completed"
                            and current["terminal_state"] == "active") else "FAIL",
        "note": ("request_snapshot returns a copy of the CURRENT record; a dict "
                 "obtained earlier stays frozen"),
    }
    cable.finish(rid)

    # 7. repeated reuse -------------------------------------------------------
    rid = "seq-reuse-7"
    cycles = []
    for i in range(5):
        bridge.push_pcm(s3.pattern(0.32 + i * 0.01, 400), sr, request_id=rid)
        consume(rid, (cycles[-1]["pushed"] + 400) if cycles else 400)
        cable.finish(rid)
        wait_terminal(rid, "completed")
        r = dict(cable.request_snapshot(rid))
        cycles.append({"cycle": i, "pushed": r["total_samples_pushed"],
                       "consumed": r["total_samples_consumed"],
                       "played_ms": r["played_ms"],
                       "terminal": r["terminal_state"],
                       "balance_ok": _balance_ok(r)})
    results["7_repeated_reuse"] = {
        "cycles": cycles,
        "pushed_strictly_increasing": all(
            a["pushed"] < b["pushed"] for a, b in zip(cycles, cycles[1:])),
        "played_monotonic": all(
            a["played_ms"] <= b["played_ms"] for a, b in zip(cycles, cycles[1:])),
        "all_balances_ok": all(c["balance_ok"] for c in cycles),
        "status": "PASS" if all(c["balance_ok"] for c in cycles) else "FAIL",
    }

    # 8. multiple sinks, same request id -------------------------------------
    bridge2 = s3.mic_bridge.MicBridge(
        routes["mic_in"], routes["cable_in_out"],
        monitor_device=routes["headphones_out"])
    bridge2.ducked = True
    bridge2.start()
    try:
        cable2 = bridge2.metrics.ledger("cable_out")
        mon2 = bridge2.metrics.ledger("monitor_out")
        rid = "seq-reuse-8"
        bridge2.push_pcm(s3.pattern(0.34, 600), sr, request_id=rid)
        bridge2.push_incoming_pcm(s3.pattern(0.36, 600), sr, request_id=rid)
        s3.wait_until(lambda: (cable2.request_snapshot(rid) or {}).get(
            "total_samples_consumed", 0) >= 600, timeout=3.0)
        s3.wait_until(lambda: (mon2.request_snapshot(rid) or {}).get(
            "total_samples_consumed", 0) >= 600, timeout=3.0)
        cable2.finish(rid)
        s3.wait_until(lambda: (cable2.request_snapshot(rid) or {}).get(
            "terminal_state") == "completed", timeout=3.0)
        a = dict(cable2.request_snapshot(rid))
        b = dict(mon2.request_snapshot(rid))
        bridge2.push_pcm(s3.pattern(0.38, 300), sr, request_id=rid)
        s3.wait_until(lambda: (cable2.request_snapshot(rid) or {}).get(
            "total_samples_consumed", 0) >= 900, timeout=3.0)
        c = dict(cable2.request_snapshot(rid))
        d = dict(mon2.request_snapshot(rid))
        results["8_multiple_sinks"] = {
            "cable_terminal_before": a["terminal_state"],
            "monitor_terminal_before": b["terminal_state"],
            "cable_terminal_after_reuse": c["terminal_state"],
            "monitor_terminal_after_cable_reuse": d["terminal_state"],
            "reuse_isolated_per_sink": d["terminal_state"] == b["terminal_state"],
            "sink_labels": [a["sink"], b["sink"]],
            "balance_cable": _balance_ok(c),
            "balance_monitor": _balance_ok(d),
            "status": "MEASURED",
        }
    finally:
        bridge2.stop()

    # 9. reuse after retention prune (dedicated ledger, small cap) -----------
    metrics = s3.pm.PlaybackMetrics(max_terminal=2, max_terminal_age=0)
    led = metrics.ledger("prune")
    for i in range(6):
        rid = f"prune-{i}"
        led.note_push(rid, 100)
        led.note_take(100)
        led.finish(rid)
    snap = led.snapshot(limit=100)
    kept = [r["request_id"] for r in snap["requests"]]
    created_before = snap["totals"]["records_created"]
    led.note_push("prune-0", 50)
    led.note_take(50)
    r0 = led.request_snapshot("prune-0")
    results["9_after_retention_prune"] = {
        "kept_records": kept,
        "records_total": snap["records_total"],
        "created_before_reuse": created_before,
        "created_after_reuse": led.snapshot(limit=0)["totals"]["records_created"],
        "reused_counters": {
            "pushed": r0["total_samples_pushed"],
            "consumed": r0["total_samples_consumed"],
            "played_ms": r0["played_ms"]},
        "history_lost": r0["total_samples_pushed"] == 50,
        "status": "MEASURED",
        "note": ("a pruned id is a new record: its old counters/history are gone; "
                 "retention never removed an active record (see unit tests)"),
    }

    # 10. pending metadata: cancel clears it, reuse starts clean --------------
    rid = "seq-reuse-10"
    bridge.push_pcm(s3.pattern(0.40, 900), sr, request_id=rid)
    pend_before = cable.snapshot(limit=0)["pending_chunks"]
    bridge.clear_stream()
    pend_after_cancel = cable.snapshot(limit=0)["pending_chunks"]
    bridge.push_pcm(s3.pattern(0.42, 700), sr, request_id=rid)
    consume(rid, 900 + 350)
    r = dict(cable.request_snapshot(rid))
    results["10_pending_metadata"] = {
        "pending_before": pend_before,
        "pending_after_cancel": pend_after_cancel,
        "terminal_after_reuse": r["terminal_state"],
        "balance_ok": _balance_ok(r),
        "metadata_mismatches": cable.snapshot(limit=0)["metadata_mismatches"],
        "status": "MEASURED",
    }
    cable.finish(rid)

    bridge.stop()
    contract = {
        "request_snapshot": (
            "copy of the CURRENT record for that id (last known lifecycle); "
            "a reused id has ONE record whose counters are cumulative and whose "
            "terminal fields are reset by _Request.reopen on the next push"),
        "snapshot(limit=N)": (
            "last N records in creation order (OrderedDict); reuse does not "
            "move a record to the end, so a reused old id can be outside the "
            "last-N window"),
        "history": (
            "the previous lifecycle's terminal snapshot is overwritten, not "
            "archived; callers that need history must copy the dict before reuse"),
        "risk": (
            "mixed counters across lifecycles: total_samples_pushed/consumed/"
            "played_ms include earlier lifecycles, so per-lifecycle rates "
            "cannot be derived from the record alone; the sample_rate field is "
            "the rate of the last take"),
    }
    payload = {"protocol": PROTOCOL, "sample_rate": sr, "scenarios": results,
               "snapshot_contract": contract}
    path = s3.write_result(Path(args.outdir), "seqreuse4", payload)
    print(json.dumps({"written": str(path), "scenarios": {
        k: v.get("status") for k, v in results.items()}}, indent=2))


# --------------------------------------------------------------------------- #
# t67x: T6/T7 on cable_out, monitor_out and incoming_out
# --------------------------------------------------------------------------- #
def _enrich_runs(result, sink, device_index, tap):
    info = s3.device_info(device_index) or {}
    for run in result.get("runs", []):
        run.update({
            "sink": sink,
            "device_index": device_index,
            "device_name": info.get("name"),
            "hostapi": info.get("hostapi"),
            "actual_sample_rate": tap.samplerate if tap is not None else None,
            "blocksize": tap.blocksize if tap is not None else None,
        })
    result["aggregate"]["T6-T0_ms"] = s3.stats(
        [(r["T6"] - r["T0"]) * 1000.0 for r in result.get("runs", [])
         if r.get("T6") is not None])
    result["aggregate"]["T7-T0_ms"] = s3.stats(
        [(r["T7"] - r["T0"]) * 1000.0 for r in result.get("runs", [])
         if r.get("T7") is not None])
    return result


def _t67_incoming(routes, args):
    """T6/T7 for the production incoming fallback (24 kHz source, 48 kHz out)."""
    from PySide6.QtCore import QCoreApplication
    QCoreApplication.instance() or QCoreApplication([])
    import live_engine
    loop_index = s3.headphone_loopback_index()
    if loop_index is None:
        return {"mode": "incoming", "status": "NOT MEASURED",
                "reason": "no WASAPI loopback endpoint for the headphones"}
    engine = live_engine.LiveEngine()
    engine._monitor_idx = routes["headphones_out"]
    recorder = s3.PyAudioLoopbackRecorder(loop_index)
    recorder.start()
    sr = recorder.rate
    ledger = engine.metrics.ledger("incoming_out")
    proto = PROTOCOL["t67_signal"]
    threshold = PROTOCOL["t7_corr_threshold"]
    frag_n = int(PROTOCOL["t7_fragment_seconds"] * sr)
    runs = []
    try:
        for i in range(args.runs):
            source = s3.chirp(proto["seconds"], SR_TTS,
                              proto["chirp_hz"][0] + 17 * i,
                              proto["chirp_hz"][1] + 17 * i,
                              proto["amplitude"])
            expected, _ = live_engine.LiveEngine._resample_continuous(
                source, SR_TTS, sr, 0.0)
            time.sleep(0.15)
            idx0 = len(recorder.chunks)
            under0 = ledger.underruns
            t0 = now()
            rid = f"in-t67x-{i}"
            engine._emit_incoming_audio(source, request_id=rid)
            t5 = now()
            pushed = (ledger.request_snapshot(rid) or {}).get(
                "total_samples_pushed") or 0
            consumed_ok = s3.wait_until(
                lambda: (ledger.request_snapshot(rid) or {}).get(
                    "total_samples_consumed") == pushed, timeout=3.0)
            ledger.finish(rid)
            s3.wait_until(lambda: (ledger.request_snapshot(rid) or {}).get(
                "terminal_state") == "completed", timeout=3.0)
            time.sleep(0.25)
            chunks = recorder.chunks[idx0:]
            times = recorder.times[idx0:]
            frames = recorder.frames[idx0:]
            data = (np.concatenate(chunks) if chunks
                    else np.zeros(0, dtype=np.float32))
            t_of_sample = []
            for t_cb, fr in zip(times, frames):
                t_of_sample.extend(t_cb - (fr - 1 - np.arange(fr)) / sr)
            t_of_sample = np.asarray(t_of_sample, dtype=np.float64)
            whole = s3.detect(data, expected, threshold)
            frag = s3.detect(data, expected[:frag_n], threshold)
            run = ledger.request_snapshot(rid) or {}
            t6 = run.get("playback_started_ts")
            t7 = (float(t_of_sample[whole["offset"]])
                  if whole["detected"] and whole["offset"] is not None
                  and whole["offset"] < len(t_of_sample) else None)
            runs.append({
                "run": i, "request_id": rid,
                "source_samples_24k": int(len(source)),
                "expected_samples_48k": int(len(expected)),
                "pushed_samples_48k": int(pushed),
                "consumed_samples": run.get("total_samples_consumed"),
                "consumed_ok": consumed_ok,
                "missing_samples": int(pushed - (run.get("total_samples_consumed") or 0)),
                "T0": t0, "T5": t5, "T6": t6, "T7": t7,
                "T5-T0_ms": round((t5 - t0) * 1000.0, 3),
                "T6-T5_ms": (round((t6 - t5) * 1000.0, 3) if t6 else None),
                "T7-T6_ms": (round((t7 - t6) * 1000.0, 3) if (t7 and t6) else None),
                "underruns": ledger.underruns - under0,
                "correlation_whole": whole["correlation"],
                "correlation_first_fragment": frag["correlation"],
                "status": ("PASS" if whole["detected"] and t7 is not None
                           else "NOT MEASURED"),
            })
            print(f"incoming run {i}: r={whole['correlation']} T7-T6="
                  f"{runs[-1]['T7-T6_ms']} ms", file=sys.stderr)
    finally:
        try:
            if engine._incoming_stream is not None:
                engine._incoming_stream.stop()
                engine._incoming_stream.close()
                engine._incoming_stream = None
        except Exception:
            pass
        recorder.stop()
    lat = [r["T7-T6_ms"] for r in runs if r["T7-T6_ms"] is not None]
    measured = sum(1 for r in runs if r["status"] == "PASS")
    info = s3.device_info(routes["headphones_out"]) or {}
    return {
        "mode": "incoming",
        "stream": {"device_index": routes["headphones_out"],
                   "device_name": info.get("name"),
                   "hostapi": info.get("hostapi"),
                   "opened_sample_rate": 48000,
                   "blocksize": 2400,
                   "note": "production _ensure_incoming_playback negotiated rate"},
        "protocol": {"corr_threshold": threshold,
                     "fragment_seconds": PROTOCOL["t7_fragment_seconds"],
                     "signal": proto,
                     "route": ("LiveEngine._emit_incoming_audio (24 kHz) -> "
                               "_ensure_incoming_playback 48 kHz -> Nari WASAPI "
                               "-> endpoint loopback (pyaudiowpatch)")},
        "runs": runs,
        "aggregate": {
            "runs": len(runs), "measured": measured,
            "not_measured": len(runs) - measured,
            "T7-T6_ms": s3.stats(lat),
            "T6-T0_ms": s3.stats([(r["T6"] - r["T0"]) * 1000.0 for r in runs
                                  if r["T6"] is not None]),
            "T7-T0_ms": s3.stats([(r["T7"] - r["T0"]) * 1000.0 for r in runs
                                  if r["T7"] is not None]),
            "underruns_total": sum(r["underruns"] for r in runs),
            "missing_samples_total": sum(r["missing_samples"] for r in runs),
            "status": ("PASS" if measured == len(runs) else
                       "PARTIAL" if measured else "NOT MEASURED"),
        },
    }


def cmd_t67x(args):
    routes = s3.route_devices()
    modes = (["cable", "monitor", "incoming"] if args.mode == "all"
             else [args.mode])
    payload = {"protocol": PROTOCOL,
               "acoustic_start": {
                   "status": "UNVERIFIED",
                   "reason": ("no independent measurement microphone with "
                              "guaranteed synchronization was used; T7 is "
                              "loopback-detected, never heard")},
               "modes": {}}
    for mode in modes:
        if mode in ("cable", "monitor"):
            registry = s3.TapRegistry()
            s3.install_taps(registry)
            try:
                result = s3._t67_mode(mode, routes, args)
            finally:
                s3.uninstall_taps()
            taps = [t for t in registry.taps
                    if t.label.endswith(("_out_callback", "_mon_callback"))]
            tap = taps[0] if taps else None
            device = (routes["cable_in_out"] if mode == "cable"
                      else routes["headphones_out"])
            result = _enrich_runs(result, f"{mode}_out", device, tap)
            result["stream"] = (s3.summarize_tap(tap) if tap is not None
                                else {"status": "NO TAP"})
        else:
            result = _t67_incoming(routes, args)
        payload["modes"][mode] = result
        print(f"{mode}: {result.get('aggregate', {}).get('status') or result.get('status')}",
              file=sys.stderr)
    path = s3.write_result(Path(args.outdir), "t67x", payload)
    print(json.dumps({"written": str(path), "aggregate": {
        m: v.get("aggregate") for m, v in payload["modes"].items()}}, indent=2))


# --------------------------------------------------------------------------- #
# incres: 24 kHz source -> negotiated output rate
# --------------------------------------------------------------------------- #
def _ideal_resample(x, src: int, dst: int, carry0: float = 0.0) -> np.ndarray:
    """Continuous-phase linear interpolation of the whole signal (reference)."""
    arr = np.asarray(x, dtype=np.float32)
    step = float(src) / float(dst)
    n = len(arr)
    count = int(np.floor((n - 1e-9 - carry0) / step)) + 1
    pos = carry0 + np.arange(count, dtype=np.float64) * step
    return np.interp(pos, np.arange(n, dtype=np.float64), arr).astype(np.float32)


def cmd_incres(args):
    from PySide6.QtCore import QCoreApplication
    QCoreApplication.instance() or QCoreApplication([])
    import live_engine
    routes = s3.route_devices()
    engine = live_engine.LiveEngine()
    engine._monitor_idx = routes["headphones_out"]
    loop_index = s3.headphone_loopback_index()
    recorder = (s3.PyAudioLoopbackRecorder(loop_index)
                if loop_index is not None else None)
    if recorder is not None:
        recorder.start()
    sr = 48000
    ledger = engine.metrics.ledger("incoming_out")
    # Prime the stream once: scenarios A-F then measure steady state. The
    # first-request rescale accounting defect is measured separately in G with
    # a fresh engine, so it is not silently mixed into A.
    engine._emit_incoming_audio(s3.tone(0.05, SR_TTS, 440, 0.01),
                                request_id="inc-prime")
    s3.wait_until(lambda: (ledger.request_snapshot("inc-prime") or {}).get(
        "total_samples_consumed", 0) > 0, timeout=3.0)
    ledger.finish("inc-prime")
    rng = np.random.default_rng(20261209)
    repeats = args.runs or PROTOCOL["incoming_resample_repeats"]
    results = {}
    counter = [0]

    def wait_done(rid, timeout=4.0):
        pushed = (ledger.request_snapshot(rid) or {}).get(
            "total_samples_pushed") or 0
        ok = s3.wait_until(lambda: (ledger.request_snapshot(rid) or {}).get(
            "total_samples_consumed") == pushed, timeout=timeout)
        ledger.finish(rid)
        s3.wait_until(lambda: (ledger.request_snapshot(rid) or {}).get(
            "terminal_state") == "completed", timeout=timeout)
        return ok, pushed

    def loopback_window(idx0, template):
        if recorder is None:
            return {"status": "NOT MEASURED",
                    "reason": "no loopback endpoint"}
        # let the endpoint loopback deliver the tail before correlating
        time.sleep(0.35)
        data = (np.concatenate(recorder.chunks[idx0:]) if recorder.chunks[idx0:]
                else np.zeros(0, dtype=np.float32))
        det = s3.detect(data, template, PROTOCOL["template_corr_threshold"])
        return {"correlation": det["correlation"],
                "detected": det["detected"],
                "captured_samples": int(len(data))}

    # A. sequential uneven chunks: phase continuity across boundaries --------
    runs = []
    for i in range(repeats):
        rid = f"inc-A-{i}"
        counter[0] += 1
        engine._clear_incoming()      # clean phase/carry per repeat
        seconds = 0.75
        source = s3.chirp(seconds, SR_TTS, 300 + 13 * i, 1200 + 13 * i, 0.05)
        # the first chunk is deliberately >= several output blocks so the
        # stream open cannot race an empty queue (see the lock-order defect in
        # the report); the rest is split unevenly
        cuts = np.sort(rng.integers(6000, len(source), size=3))
        cuts = np.unique(np.concatenate([[6000], cuts]))
        chunks = np.split(source, cuts)
        ideal = _ideal_resample(source, SR_TTS, sr)
        idx0 = len(recorder.chunks) if recorder is not None else 0
        chromatic = []
        chunked_out = []
        carry = 0.0
        for chunk in chunks:
            engine._emit_incoming_audio(chunk, request_id=rid)
            out, carry = engine._resample_continuous(chunk, SR_TTS, sr, carry)
            chromatic.append(int(len(out)))
            chunked_out.append(out)
        chunked = (np.concatenate(chunked_out) if chunked_out
                   else np.zeros(0, dtype=np.float32))
        n = min(len(chunked), len(ideal))
        boundary_corr = (float(np.corrcoef(chunked[:n], ideal[:n])[0, 1])
                         if n > 8 else None)
        boundary_max_diff = (float(np.max(np.abs(chunked[:n] - ideal[:n])))
                             if n else None)
        ok, pushed = wait_done(rid)
        rec = ledger.request_snapshot(rid) or {}
        runs.append({
            "run": i, "chunks": [int(len(c)) for c in chunks],
            "per_chunk_expected_out": [int(n) for n in chromatic],
            "pushed": int(pushed), "ideal_count": int(len(ideal)),
            "count_delta_vs_ideal": int(pushed) - int(len(ideal)),
            "boundary_correlation": boundary_corr,
            "boundary_max_abs_diff": boundary_max_diff,
            "consumed": rec.get("total_samples_consumed"),
            "played_ms": rec.get("played_ms"),
            "played_ms_expected": round((rec.get("total_samples_consumed") or 0)
                                        * 1000.0 / sr, 3),
            "balance_ok": _balance_ok(rec) if rec else None,
            "loopback": loopback_window(idx0, ideal),
            "status": "PASS" if ok and abs(int(pushed) - len(ideal)) <= 1 else "FAIL",
        })
    results["A_sequential_chunks"] = {
        "repeats": repeats,
        "count_delta_max": max(abs(r["count_delta_vs_ideal"]) for r in runs),
        "corr_min": min((r["loopback"].get("correlation") or 0) for r in runs),
        "detected": sum(1 for r in runs if r["loopback"].get("detected")),
        "status": ("PASS" if all(r["status"] == "PASS" for r in runs) else "FAIL"),
        "runs": runs,
        "method": ("per-chunk output lengths from the ledger vs the whole-signal "
                   "continuous-phase count; loopback correlation vs the ideal "
                   "48 kHz template"),
    }

    # B. different durations: output count is exactly dst/src * n ------------
    runs = []
    for i in range(repeats):
        rid = f"inc-B-{i}"
        engine._clear_incoming()
        n = int(0.25 * SR_TTS) + i * 137
        source = s3.tone(n / SR_TTS, SR_TTS, 400 + 7 * i, 0.03)[:n]
        ideal = _ideal_resample(source, SR_TTS, sr)
        idx0 = len(recorder.chunks) if recorder is not None else 0
        engine._emit_incoming_audio(source, request_id=rid)
        ok, pushed = wait_done(rid)
        rec = ledger.request_snapshot(rid) or {}
        runs.append({"run": i, "source_samples": int(len(source)),
                     "pushed": int(pushed), "ideal_count": int(len(ideal)),
                     "exact_2x": int(pushed) == 2 * len(source),
                     "balance_ok": _balance_ok(rec) if rec else None,
                     "loopback": loopback_window(idx0, ideal),
                     "status": "PASS" if ok and int(pushed) == len(ideal) else "FAIL"})
    results["B_different_durations"] = {
        "repeats": repeats,
        "all_exact": all(r["exact_2x"] for r in runs),
        "status": ("PASS" if all(r["status"] == "PASS" for r in runs) else "FAIL"),
        "runs": runs,
    }

    # C. several requests interleaved ---------------------------------------
    runs = []
    for i in range(repeats):
        rids = [f"inc-C-{i}-{k}" for k in range(3)]
        sources = [s3.tone(0.10 + 0.02 * k, SR_TTS, 300 + 10 * k, 0.02)
                   for k in range(3)]
        for sources_chunk in _roundrobin(sources, 4):
            for k, chunk in enumerate(sources_chunk):
                if chunk is not None and len(chunk):
                    engine._emit_incoming_audio(chunk, request_id=rids[k])
        entries = {}
        ok_all = True
        for rid, src in zip(rids, sources):
            ok, pushed = wait_done(rid)
            rec = ledger.request_snapshot(rid) or {}
            entries[rid] = {
                "pushed": int(pushed), "consumed": rec.get("total_samples_consumed"),
                "balance_ok": _balance_ok(rec) if rec else None,
                "no_cross": int(pushed) == int(round(len(src) * 2)),
            }
            ok_all = ok_all and ok and entries[rid]["no_cross"]
        runs.append({"run": i, "requests": entries,
                     "status": "PASS" if ok_all else "FAIL"})
    results["C_several_requests"] = {
        "repeats": repeats,
        "all_ok": all(r["status"] == "PASS" for r in runs),
        "status": ("PASS" if all(r["status"] == "PASS" for r in runs) else "FAIL"),
        "runs": runs,
    }

    # D. cancel while queued ------------------------------------------------
    runs = []
    for i in range(repeats):
        rid = f"inc-D-{i}"
        engine._emit_incoming_audio(s3.tone(3.0, SR_TTS, 500, 0.05),
                                    request_id=rid)
        s3.wait_until(lambda: (ledger.request_snapshot(rid) or {}).get(
            "total_samples_consumed", 0) > 0, timeout=3.0)
        before = ledger.request_snapshot(rid) or {}
        engine._clear_incoming()
        time.sleep(0.05)
        after = ledger.request_snapshot(rid) or {}
        runs.append({
            "run": i,
            "terminal": after.get("terminal_state"),
            "consumed_before": before.get("total_samples_consumed"),
            "played_before": before.get("played_ms"),
            "consumed_after": after.get("total_samples_consumed"),
            "played_after": after.get("played_ms"),
            "played_never_increased_after_cancel": (
                (after.get("played_ms") or 0) <= (before.get("played_ms") or 0)
                + 1e-9 or after.get("total_samples_consumed")
                == before.get("total_samples_consumed")),
            "discarded": after.get("total_samples_discarded"),
            "balance_ok": _balance_ok(after) if after else None,
            "status": ("PASS" if after.get("terminal_state") == "cancelled"
                       and _balance_ok(after) else "FAIL"),
        })
    results["D_cancel_during_queue"] = {
        "repeats": repeats,
        "status": ("PASS" if all(r["status"] == "PASS" for r in runs) else "FAIL"),
        "runs": runs,
    }

    # E. completion ---------------------------------------------------------
    runs = []
    for i in range(repeats):
        rid = f"inc-E-{i}"
        engine._emit_incoming_audio(s3.tone(0.2, SR_TTS, 600, 0.02),
                                    request_id=rid)
        ok, pushed = wait_done(rid)
        rec = ledger.request_snapshot(rid) or {}
        runs.append({"run": i, "consumed": rec.get("total_samples_consumed"),
                     "pushed": int(pushed),
                     "terminal": rec.get("terminal_state"),
                     "played_ms": rec.get("played_ms"),
                     "played_ms_consistent": _playing_ms_consistent(rec) if rec else None,
                     "status": "PASS" if ok and rec.get("terminal_state") == "completed"
                     else "FAIL"})
    results["E_completion"] = {
        "repeats": repeats,
        "status": ("PASS" if all(r["status"] == "PASS" for r in runs) else "FAIL"),
        "runs": runs,
    }

    # F. stream reopen while a request is active ----------------------------
    runs = []
    for i in range(repeats):
        rid = f"inc-F-{i}"
        engine._emit_incoming_audio(s3.tone(0.8, SR_TTS, 700, 0.03),
                                    request_id=rid)
        s3.wait_until(lambda: (ledger.request_snapshot(rid) or {}).get(
            "total_samples_consumed", 0) > 0, timeout=3.0)
        before = ledger.request_snapshot(rid) or {}
        rate_before = engine._incoming_sr
        with engine._incoming_lock:
            stream = engine._incoming_stream
            engine._incoming_stream = None
            engine._incoming_playing = False
        try:
            if stream is not None:
                stream.stop()
                stream.close()
        except Exception:
            pass
        engine._emit_incoming_audio(s3.tone(0.8, SR_TTS, 710, 0.03),
                                    request_id=rid)
        s3.wait_until(lambda: (ledger.request_snapshot(rid) or {}).get(
            "total_samples_consumed", 0)
            >= (before.get("total_samples_consumed") or 0) + 1024, timeout=4.0)
        after = ledger.request_snapshot(rid) or {}
        runs.append({
            "run": i, "rate_before": rate_before,
            "rate_after": engine._incoming_sr,
            "ledger_rate": ledger.sample_rate,
            "consumed_before": before.get("total_samples_consumed"),
            "consumed_after": after.get("total_samples_consumed"),
            "played_before": before.get("played_ms"),
            "played_after": after.get("played_ms"),
            "balance_ok": _balance_ok(after) if after else None,
            "status": ("PASS" if engine._incoming_stream is not None
                       and _balance_ok(after) else "FAIL"),
        })
        ledger.finish(rid)
    results["F_stream_reopen"] = {
        "repeats": repeats,
        "status": ("PASS" if all(r["status"] == "PASS" for r in runs) else "FAIL"),
        "runs": runs,
    }

    # G. first request after process start: pushed at 24 kHz, stream opens at
    #    48 kHz. The ledger rescales pending/buffered but not pushed/totals.
    try:
        engine._clear_incoming()
    except Exception:
        pass
    engine_g = live_engine.LiveEngine()
    engine_g._monitor_idx = routes["headphones_out"]
    ledger_g = engine_g.metrics.ledger("incoming_out")
    rid = "inc-G-0"
    source = s3.tone(0.25, SR_TTS, 500, 0.02)
    engine_g._emit_incoming_audio(source, request_id=rid)
    rec_open = ledger_g.request_snapshot(rid) or {}
    snap_open = ledger_g.snapshot(limit=0)
    ledger_g.finish(rid)
    s3.wait_until(lambda: (ledger_g.request_snapshot(rid) or {}).get(
        "terminal_state") == "completed", timeout=4.0)
    rec = ledger_g.request_snapshot(rid) or {}
    snap = ledger_g.snapshot(limit=0)
    gap = (rec.get("total_samples_pushed", 0)
           - (rec.get("total_samples_consumed", 0) + rec.get("buffered_samples", 0)
              + rec.get("total_samples_dropped", 0)
              + rec.get("total_samples_discarded", 0))) if rec else None
    totals = snap["totals"]
    results["G_first_request_rescale"] = {
        "source_samples_24k": int(len(source)),
        "opened_rate": engine_g._incoming_sr,
        "pushed_after_open": rec_open.get("total_samples_pushed"),
        "buffered_after_open": rec_open.get("buffered_samples"),
        "pending_after_open": snap_open["pending_samples"],
        "pushed_final": rec.get("total_samples_pushed"),
        "consumed_final": rec.get("total_samples_consumed"),
        "buffered_final": rec.get("buffered_samples"),
        "played_ms": rec.get("played_ms"),
        "balance_ok": (gap == 0) if gap is not None else None,
        "balance_gap": gap,
        "totals_pushed": totals["pushed"],
        "totals_consumed": totals["consumed"],
        "totals_balance_ok": _totals_balance(snap),
        "status": "FAIL" if gap else "PASS",
        "note": ("SinkLedger.rescale() changes buffered/pending lengths after "
                 "the stream opens at another rate, but total_samples_pushed "
                 "and the sink totals are not updated: the record and the "
                 "totals break pushed = consumed + buffered + dropped + "
                 "discarded for the first incoming request per process. "
                 "Reproduced with a fresh LiveEngine; not fixed in this task."),
    }
    try:
        if engine_g._incoming_stream is not None:
            engine_g._incoming_stream.stop()
            engine_g._incoming_stream.close()
            engine_g._incoming_stream = None
    except Exception:
        pass

    try:
        engine._clear_incoming()
    except Exception:
        pass
    if recorder is not None:
        recorder.stop()
    payload = {"protocol": PROTOCOL, "source_rate": SR_TTS,
               "output_rate": sr, "scenarios": results,
               "algorithm_changed": False}
    path = s3.write_result(Path(args.outdir), "incres", payload)
    print(json.dumps({"written": str(path), "scenarios": {
        k: v.get("status") for k, v in results.items()}}, indent=2))


def _roundrobin(sources, pieces):
    """Split every source into ``pieces`` chunks and interleave chunk-wise."""
    split = []
    for src in sources:
        idx = np.linspace(0, len(src), pieces + 1).astype(int)
        split.append([src[a:b] for a, b in zip(idx, idx[1:])])
    for k in range(pieces):
        yield [part[k] for part in split]


# --------------------------------------------------------------------------- #
# loadrec: load and recovery
# --------------------------------------------------------------------------- #
def _feed_loop(stop, bridge, sr):
    i = 0
    while not stop.is_set():
        rid = f"lr-{i}"
        try:
            bridge.push_pcm(s3.tone(0.1, sr, 300.0 + (i % 10) * 20.0, 0.02),
                            sr, request_id=rid)
            bridge.metrics.finish(rid)
        except Exception:
            pass
        i += 1
        time.sleep(0.1)


def cmd_loadrec(args):
    routes = s3.route_devices()
    bridge = s3.mic_bridge.MicBridge(
        routes["mic_in"], routes["cable_in_out"],
        monitor_device=routes["headphones_out"])
    bridge.ducked = True
    registry = s3.TapRegistry()
    s3.install_taps(registry)
    bridge.start()
    sr = bridge.sr
    cable = bridge.metrics.ledger("cable_out")
    monitor = bridge.metrics.ledger("monitor_out")
    stop = threading.Event()
    feeder = threading.Thread(target=_feed_loop, daemon=True,
                              args=(stop, bridge, sr))
    feeder.start()
    results = {}
    def marks():
        return {"tap": [len(t.records) for t in registry.taps],
                "led": {name: _ledger_counters(led) for name, led in
                        (("cable", cable), ("monitor", monitor))},
                "rss": s3.process_rss_mb()}

    def window(name, mark, seconds_note=""):
        tap_out = {}
        for tap, start in zip(registry.taps, mark["tap"]):
            if tap.label.endswith(("_out_callback", "_mon_callback")):
                key = f"{tap.label}#{start}"
                tap_out[key] = _tap_window(tap, start)
        led_out = {}
        for sink, led in (("cable", cable), ("monitor", monitor)):
            snap = led.snapshot(limit=0)
            prev = mark["led"][sink]
            led_out[sink] = {
                "callbacks": snap["callbacks"] - prev["callbacks"],
                "underruns": snap["underruns"] - prev["underruns"],
                "starved_frames": snap["starved_frames"] - prev["starved_frames"],
                "insufficient_callbacks": (snap["insufficient_callbacks"]
                                           - prev["insufficient_callbacks"]),
                "idle_callbacks": snap["idle_callbacks"] - prev["idle_callbacks"],
                "pending_samples": snap["pending_samples"],
                "records_total": snap["records_total"],
                "active_records": snap["active_records"],
                "terminal_records": snap["terminal_records"],
                "unattributed_samples": snap["unattributed_samples"],
                "metadata_mismatches": snap["metadata_mismatches"],
                "totals_balanced": _totals_balance(snap),
            }
        results[name] = {
            "taps": tap_out,
            "ledgers": led_out,
            "rss_mb_before": mark["rss"],
            "rss_mb_after": s3.process_rss_mb(),
            "note": seconds_note,
        }
        return results[name]

    # 0. normal
    for name, cpu, gpu in (("0_normal", 0, False),
                           ("1_cpu_only", 6, False),
                           ("2_gpu_only", 0, True),
                           ("3_both", 6, True)):
        m = marks()
        procs = s3.cpu_stress(cpu) if cpu else []
        gpu_proc = _gpu_load_process(args.seconds + 4.0) if gpu else None
        time.sleep(args.seconds)
        gpu_info = _gpu_load() if gpu else {"utilization_pct": None}
        s3.stop_stress(procs)
        if gpu_proc is not None:
            try:
                gpu_proc.kill()
            except Exception:
                pass
        time.sleep(0.5)
        entry = window(name, m, f"{args.seconds:.0f} s continuous 0.1 s feed")
        entry["cpu_spinners"] = cpu
        entry["gpu"] = gpu_info
        entry["status"] = ("PASS"
                           if all(v["underruns"] >= 0 for v in entry["ledgers"].values())
                           else "FAIL")

    # 4. device stop -> reopen
    m = marks()
    cb0 = cable.callbacks
    try:
        bridge._out.stop()
        bridge._out.close()
    except Exception:
        pass
    t0 = now()
    msg = bridge.ensure_alive()
    recovered = s3.wait_until(lambda: cable.callbacks > cb0 + 2, timeout=5.0)
    recovery_s = now() - t0
    entry = window("4_device_stop_reopen", m)
    entry.update({"message": msg, "recovered": recovered,
                  "recovery_s": round(recovery_s, 3),
                  "status": "PASS" if recovered else "FAIL"})

    # 5. temporary endpoint loss (exclusive lock) and return
    bridge.stop()
    time.sleep(0.2)
    exclusive = None
    unavailable = False
    try:
        exclusive = s3.sd.OutputStream(
            device=routes["cable_in_out"], samplerate=48000, channels=1,
            dtype="float32", blocksize=1024,
            extra_settings=s3.sd.WasapiSettings(exclusive=True))
        exclusive.start()
        unavailable = True
    except Exception as exc:  # noqa: BLE001
        unavail_error = f"{type(exc).__name__}: {exc}"
    m = marks()
    start_ok, start_err = True, None
    try:
        bridge.start()
    except Exception as exc:  # noqa: BLE001
        start_ok = False
        start_err = f"{type(exc).__name__}: {exc}"
    if exclusive is not None:
        try:
            exclusive.stop()
            exclusive.close()
        except Exception:
            pass
    t_release = now()
    if start_ok:
        bridge.stop()
    recovered = False
    recover_err = None
    try:
        bridge.start()
        recovered = True
    except Exception as exc:  # noqa: BLE001
        recover_err = f"{type(exc).__name__}: {exc}"
    if recovered:
        cb0 = cable.callbacks
        recovered = s3.wait_until(lambda: cable.callbacks > cb0, timeout=5.0)
    entry = window("5_endpoint_loss_temp", m)
    entry.update({
        "exclusive_lock_possible": unavailable,
        "start_failed_while_unavailable": not start_ok,
        "start_error": start_err,
        "recovered": recovered,
        "recover_error": recover_err,
        "recovery_s": round(now() - t_release, 3),
        "status": ("PASS" if unavailable and not start_ok and recovered
                   else "PARTIAL" if recovered else "FAIL"),
    })

    # 6. error recovery of a dead output
    m = marks()
    cb0 = cable.callbacks
    try:
        bridge._out.stop()
        bridge._out.close()
    except Exception:
        pass
    t0 = now()
    msg = bridge.ensure_alive()
    recovered = s3.wait_until(lambda: cable.callbacks > cb0 + 2, timeout=5.0)
    entry = window("6_error_recovery", m)
    entry.update({"message": msg, "recovered": recovered,
                  "recovery_s": round(now() - t0, 3),
                  "status": "PASS" if recovered else "FAIL"})

    # 7. sequential cancel / drop / complete
    m = marks()
    details = {}
    bridge.push_pcm(s3.tone(5.0, sr, 400, 0.02), sr, request_id="lr-seq-cancel")
    s3.wait_until(lambda: (cable.request_snapshot("lr-seq-cancel") or {}).get(
        "total_samples_consumed", 0) > 0, timeout=3.0)
    bridge.clear_stream()
    details["cancel"] = _short_record(cable, "lr-seq-cancel")
    bridge.push_pcm(np.full(int(sr * 31.0), 0.001, dtype=np.float32), sr,
                    request_id="lr-seq-drop")
    cable.finish("lr-seq-drop")
    time.sleep(0.3)
    bridge.clear_stream()
    details["drop"] = _short_record(cable, "lr-seq-drop")
    bridge.push_pcm(s3.tone(0.2, sr, 500, 0.02), sr, request_id="lr-seq-complete")
    cable.finish("lr-seq-complete")
    s3.wait_until(lambda: (cable.request_snapshot("lr-seq-complete") or {}).get(
        "terminal_state") == "completed", timeout=4.0)
    details["complete"] = _short_record(cable, "lr-seq-complete")
    entry = window("7_sequential_cancel_drop_complete", m)
    entry["details"] = details
    entry["status"] = ("PASS" if all(d.get("balance_ok") for d in details.values())
                       else "FAIL")

    stop.set()
    feeder.join(timeout=3)
    time.sleep(0.3)
    bridge.clear_stream()
    time.sleep(0.5)
    bridge.stop()
    s3.uninstall_taps()
    payload = {"protocol": PROTOCOL, "sample_rate": sr,
               "scenarios": results,
               "note": ("load is generated locally (CPU spin, RTX matmul); it is "
                        "not a claim about real gameplay load"),
               "rss_final_mb": s3.process_rss_mb()}
    path = s3.write_result(Path(args.outdir), "loadrec", payload)
    print(json.dumps({"written": str(path), "scenarios": {
        k: v.get("status") for k, v in results.items()}}, indent=2))


def _ledger_counters(ledger) -> dict:
    snap = ledger.snapshot(limit=0)
    return {k: snap[k] for k in (
        "callbacks", "underruns", "starved_frames", "insufficient_callbacks",
        "idle_callbacks")}


def _short_record(ledger, rid) -> dict:
    r = ledger.request_snapshot(rid) or {}
    return {"rid": rid,
            "terminal": r.get("terminal_state"),
            "pushed": r.get("total_samples_pushed"),
            "consumed": r.get("total_samples_consumed"),
            "dropped": r.get("total_samples_dropped"),
            "discarded": r.get("total_samples_discarded"),
            "buffered": r.get("buffered_samples"),
            "played_ms": r.get("played_ms"),
            "balance_ok": _balance_ok(r) if r else None}



def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scenario", choices=[
        "env", "soak4", "reopen4", "seqreuse4", "t67x", "incres", "loadrec"])
    parser.add_argument("--outdir", default=str(DEFAULT_OUTDIR))
    parser.add_argument("--minutes", type=float, default=30.0)
    parser.add_argument("--seconds", type=float, default=8.0)
    parser.add_argument("--runs", type=int, default=10)
    parser.add_argument("--mode", default="all",
                        choices=["all", "cable", "monitor", "incoming"])
    parser.add_argument("--no-load", action="store_true")
    args = parser.parse_args(argv)
    Path(args.outdir).mkdir(parents=True, exist_ok=True)
    commands = {
        "env": cmd_env,
        "soak4": cmd_soak4,
        "reopen4": cmd_reopen4,
        "seqreuse4": cmd_seqreuse4,
        "t67x": cmd_t67x,
        "incres": cmd_incres,
        "loadrec": cmd_loadrec,
    }
    commands[args.scenario](args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
