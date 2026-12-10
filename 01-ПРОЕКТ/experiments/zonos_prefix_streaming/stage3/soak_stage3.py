"""30-minute (configurable) soak and fault-injection run of the Stage 3 loop.

Research only. Continuous prefix-streaming synthesis + experimental playback on
the isolated loop, with periodic cancels, decoder re-initialisation, slow/fast
consumer phases, bounded-buffer backpressure and injected decode errors. Every
run gets a unique run_id; resources are sampled continuously; the raw CSV stays
on B:, the summary JSON goes to ``stage3/results``.

One soak is not a universal guarantee - it is one measured long run.

Usage (engine python):
  python stage3/soak_stage3.py --minutes 30
  python stage3/soak_stage3.py --minutes 1 --smoke
"""

from __future__ import annotations

import argparse
import gc
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
EXPERIMENT = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, HERE)
sys.path.insert(0, EXPERIMENT)

import numpy as np  # noqa: E402

import stage3_common as S3  # noqa: E402
import streaming_loop as L  # noqa: E402
from stream_consumer import BufferOverflow, CancelToken, StreamingConsumer  # noqa: E402


class BrokenDecoder:
    """Injected decode failure after ``fail_after`` calls (error-recovery test)."""
    def __init__(self, fail_after: int = 2):
        self.calls = 0
        self.fail_after = fail_after
        self.emitted = 0
        self.prefill = 0

    def step(self, buffer, complete, eos=None):
        self.calls += 1
        if self.calls >= self.fail_after:
            raise RuntimeError("injected decode failure")
        self.emitted = int(complete)
        return np.zeros(0, np.float32)

    def finish(self, buffer, target):
        raise RuntimeError("injected decode failure at finish")

    def close(self):
        pass


_PERF_ROWS_FIELDS = (
    "run_index", "run_id", "ts", "phrase_id", "bucket", "lang", "seed",
    "cancel_at", "fault", "injected_error", "clock_speed", "max_buffer_s", "error",    "cancelled", "cancel_ack_to_stop_ms", "cancel_residual_pcm_ms",
    "consumer_underruns", "consumer_underrun_frames", "consumer_dropped",
    "consumer_discarded_on_cancel", "consumer_overflow", "consumer_max_q_ms",
    "consumer_taken", "ram_mb", "vram_allocated_mb", "vram_reserved_mb",
    "vram_peak_allocated_mb", "vram_peak_reserved_mb", "wall_s", "gpu_util",
    "gpu_mem_used_mb", "cpu_pct", "recovery_ok",
)


def run_one(backend, ph, seed, device, *, cancel_at: str | None = None,
            clock_speed: float = 1.0, max_buffer_s: float = 30.0,
            inject_error: bool = False, stall_device: bool = False,
            consumer: StreamingConsumer | None = None) -> dict:
    run_id = S3.new_run_id("soak")
    token = CancelToken()
    own = consumer is None
    if own:
        consumer = StreamingConsumer(S3.ZONOS_NATIVE_SR, device=device,
                                     clock_speed=clock_speed,
                                     max_buffer_s=max_buffer_s,
                                     overflow_timeout_s=2.0)
        consumer.start()
    else:
        consumer.reset()
        consumer.clock_speed = clock_speed
        consumer.max_buffer_s = max_buffer_s
        consumer.overflow_timeout_s = 2.0
        consumer.stall(stall_device)
    state = {"rows": 0, "frags": 0, "cancel_ts": None}

    def on_event(name, data):
        if name == "row":
            state["rows"] = int(data["row"])
            if cancel_at == "row3" and state["rows"] >= 3 and not token.is_set():
                token.cancel("soak:row3")
                state["cancel_ts"] = time.perf_counter()
        elif name == "after_push":
            state["frags"] += 1
            if cancel_at == "first_fragment" and state["frags"] >= 2 and not token.is_set():
                token.cancel("soak:fragment")
                state["cancel_ts"] = time.perf_counter()

    err = ""
    cancel_info = {}
    try:
        if inject_error:
            L.run_stream(backend, ph, seed, consumer=consumer, run_id=run_id,
                         wait_playback=False,
                         decoder_factory=lambda: BrokenDecoder())
        else:
            r = L.run_stream(backend, ph, seed, consumer=consumer, cancel=token,
                             on_event=on_event, run_id=run_id,
                             wait_playback=(cancel_at is None))
            cancel_info = r.get("cancel") or {}
    except BufferOverflow as exc:
        err = f"BufferOverflow: {exc}"
    except Exception as exc:  # noqa: BLE001
        err = f"{type(exc).__name__}: {exc}"
    finally:
        if not own:
            consumer.stall(False)
        try:
            consumer.finish(timeout=10)
        except Exception:  # noqa: BLE001
            pass
        if err and consumer.pending_samples:
            consumer.cancel()   # explicit discard of the stalled run, accounted
        if own:
            consumer.close()
    res = {
        "run_id": run_id, "ts": time.time(), "phrase_id": ph["id"],
        "bucket": ph["bucket"], "lang": ph["lang"], "seed": seed,
        "cancel_at": cancel_at, "injected_error": inject_error,
        "clock_speed": clock_speed, "max_buffer_s": max_buffer_s,
        "error": err,
        "cancelled": bool(token.is_set()),
        "cancel_ack_to_stop_ms": cancel_info.get("ack_to_stop_ms"),
        "cancel_residual_pcm_ms": cancel_info.get("residual_pcm_ms"),
        "consumer_underruns": consumer.underruns,
        "consumer_underrun_frames": consumer.underrun_frames,
        "consumer_dropped": consumer.dropped_samples,
        "consumer_discarded_on_cancel": consumer.discarded_on_cancel,
        "consumer_overflow": consumer.overflow_events,
        "consumer_max_q_ms": round(consumer.max_q_samples * 1000.0 / consumer.sr, 1),
        "consumer_taken": consumer.taken_samples,
        "ram_mb": S3.ram_mb(),
        **S3.vram_stats(),
    }
    return res


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--minutes", type=float, default=30.0)
    ap.add_argument("--no-device", action="store_true")
    ap.add_argument("--cancel-every", type=int, default=8)
    ap.add_argument("--reinit-every", type=int, default=1,
                    help="decoder re-init every N runs (each run builds a fresh decoder)")
    ap.add_argument("--error-every", type=int, default=20)
    ap.add_argument("--slow-every", type=int, default=12)
    ap.add_argument("--fast-every", type=int, default=16)
    ap.add_argument("--pressure-every", type=int, default=24)
    ap.add_argument("--stall-every", type=int, default=32,
                    help="force an explicit bounded-buffer overflow (stalled sink)")
    ap.add_argument("--smoke", action="store_true")
    ap.add_argument("--out", default=os.path.join(S3.RESULTS_DIR, "soak_summary.json"))
    args = ap.parse_args()
    if not L.experiment_enabled():
        print("AURALOOM_ZONOS_PREFIX_EXPERIMENT=0: experiment disabled, nothing run")
        return 0
    if args.smoke:
        args.minutes = min(args.minutes, 2)

    S3.ensure_tmp("runs")
    raw_csv = os.path.join(S3.ensure_tmp("runs"), f"soak_{S3.utc_stamp()}.csv")
    backend, load_ms, warm = L.load_backend()
    print(f"loaded load_ms={load_ms} warmup={warm}", flush=True)

    import sounddevice as sd
    device = None
    if not args.no_device:
        try:
            devs = [d for d in sd.query_devices()
                    if "CABLE Input" in d["name"] and d["max_output_channels"] > 0]
            device = devs[0]["index"] if devs else None
        except Exception:  # noqa: BLE001
            device = None
    print(f"device={device}", flush=True)
    shared = StreamingConsumer(S3.ZONOS_NATIVE_SR, device=device,
                               persistent=True)
    shared.start()

    deadline = time.perf_counter() + args.minutes * 60.0
    rows, errors, n = [], 0, 0
    t_start = time.perf_counter()
    vram_first = S3.vram_stats()
    ram_first = S3.ram_mb()
    recovery_times = []
    while time.perf_counter() < deadline:
        ph = S3.CORPUS[n % len(S3.CORPUS)]
        seed = 9000 + n
        clock_speed = 1.0
        max_buffer_s = 30.0
        fault = ""
        stall_device = False
        # priority: stall > pressure > fast > slow (periods are multiples, so
        # the first matching phase must be the intended one)
        if args.stall_every and n % args.stall_every == args.stall_every - 1:
            max_buffer_s = 0.2
            stall_device = True
            fault = "stalled-sink"
        elif args.pressure_every and n % args.pressure_every == args.pressure_every - 1:
            max_buffer_s = 0.5
            clock_speed = 0.5
            fault = "buffer-pressure"
        elif args.fast_every and n % args.fast_every == args.fast_every - 1:
            clock_speed = 8.0
            fault = "fast-device"
        elif args.slow_every and n % args.slow_every == args.slow_every - 1:
            clock_speed = 0.4
            fault = "slow-sink"
        # A fault phase owns the run: a cancel would end it before the fault
        # can manifest (this collision made the first soak's faults vacuous).
        cancel_at = None
        if not fault and args.cancel_every:
            if n % args.cancel_every == args.cancel_every - 1:
                cancel_at = "row3"
            elif n % args.cancel_every == args.cancel_every - 2:
                cancel_at = "first_fragment"
        inject = bool(args.error_every and n % args.error_every == args.error_every - 1)
        t0 = time.perf_counter()
        row = run_one(backend, ph, seed, device, cancel_at=cancel_at,
                      clock_speed=clock_speed, max_buffer_s=max_buffer_s,
                      inject_error=inject, stall_device=stall_device,
                      consumer=shared)
        row["wall_s"] = round(time.perf_counter() - t0, 2)
        row["run_index"] = n
        row["fault"] = fault
        if n % 10 == 0:
            row.update(S3.gpu_sample())
            row["cpu_pct"] = S3.cpu_util_pct(0.05)
        if row["error"]:
            errors += 1
            # recovery: the next run must work
            rec = run_one(backend, S3.phrase("s3_ru_s1"), seed + 1, device,
                          consumer=shared)
            row["recovery_ok"] = not rec["error"]
            recovery_times.append(row["wall_s"])
        rows.append(row)
        S3.append_csv(raw_csv, row, _PERF_ROWS_FIELDS)
        n += 1
        if n % 20 == 0:
            print(f"run {n} elapsed={time.perf_counter() - t_start:.0f}s errors={errors} "
                  f"ram={S3.ram_mb()} vram={S3.vram_stats().get('vram_allocated_mb')}",
                  flush=True)

    vram_last = S3.vram_stats()
    ram_last = S3.ram_mb()
    shared.close()
    # CUDA release check at the end of the soak (experimental process only)
    release = {}
    try:
        import torch
        torch.cuda.synchronize()
        before = S3.vram_stats()
        backend.unload()
        gc.collect()
        torch.cuda.empty_cache()
        after = S3.vram_stats()
        release = {"vram_before_unload": before, "vram_after_release": after,
                   "freed_allocated_mb": round((before.get("vram_allocated_mb", 0)
                                                - after.get("vram_allocated_mb", 0)), 1)}
    except Exception as exc:  # noqa: BLE001
        release = {"error": f"{type(exc).__name__}: {exc}"}

    by_bucket = {}
    for row in rows:
        by_bucket.setdefault(row["bucket"], []).append(row)
    summary = {
        "run_id": S3.new_run_id("soak-summary"),
        "started_utc": S3.utc_stamp(),
        "minutes_requested": args.minutes,
        "wall_s": round(time.perf_counter() - t_start, 1),
        "environment": S3.versions(), "load_ms": load_ms, "warmup": warm,
        "model_revision": backend.revision,
        "device": device,
        "runs": n, "errors": errors,
        "cancels": sum(1 for r in rows if r.get("cancelled")),
        "injected_errors": sum(1 for r in rows if r.get("injected_error")),
        "recovery_runs": sum(1 for r in rows if "recovery_ok" in r),
        "recovery_ok": sum(1 for r in rows if r.get("recovery_ok")),
        "underruns_total": sum(int(r.get("consumer_underruns") or 0) for r in rows),
        "underrun_frames_total": sum(int(r.get("consumer_underrun_frames") or 0) for r in rows),
        "dropped_total": sum(int(r.get("consumer_dropped") or 0) for r in rows),
        "discarded_on_cancel_total": sum(int(r.get("consumer_discarded_on_cancel") or 0)
                                         for r in rows),
        "overflow_total": sum(int(r.get("consumer_overflow") or 0) for r in rows),
        "max_buffer_ms": max((r.get("consumer_max_q_ms") or 0) for r in rows) if rows else 0,
        "ram_first_mb": ram_first, "ram_last_mb": ram_last,
        "ram_drift_mb": round(ram_last - ram_first, 1),
        "vram_first": vram_first, "vram_last": vram_last,
        "vram_allocated_drift_mb": round((vram_last.get("vram_allocated_mb", 0)
                                         - vram_first.get("vram_allocated_mb", 0)), 1)
        if vram_first and vram_last else None,
        "cuda_release": release,
        "per_bucket_runs": {k: len(v) for k, v in by_bucket.items()},
        "max_wall_s": max((r["wall_s"] for r in rows), default=None),
        "raw_csv": raw_csv,
        "notes": ["One soak is not a universal guarantee.",
                  "Errors are explicit and followed by a recovery run.",
                  "Underruns in the fast-device phase are expected and counted, never hidden."],
    }
    S3.write_json(args.out, summary)
    print("SOAK SUMMARY", {k: summary[k] for k in
                           ("runs", "errors", "cancels", "underruns_total",
                            "dropped_total", "overflow_total", "ram_drift_mb",
                            "vram_allocated_drift_mb", "wall_s")}, flush=True)
    print("cuda release", release, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
