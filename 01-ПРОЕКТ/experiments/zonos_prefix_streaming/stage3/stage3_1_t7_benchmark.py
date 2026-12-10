"""Stage 3.1 T7 benchmark: real acoustic start for Prefix and Baseline.

Research only. Reuses the Stage 3 A/B machinery unchanged (same model, phrase,
seed, params, consumer, adaptive pre-roll) and adds an independent acoustic
measurement:
  - microphone capture (fifine) on the process perf_counter base,
  - played PCM is what the consumer actually rendered,
  - T7 = capture time of the first matched sample (envelope correlation),
  - a failed detection stays failed (never replaced by T6).

Playback device is the only acoustically audible speaker on this machine
(Station Max); the T7 numbers therefore carry that device's true latency.

Usage (engine python, from the experiment dir):
  python stage3/stage3_1_t7_benchmark.py --runs 30 --cold 5
  python stage3/stage3_1_t7_benchmark.py --cold-one --mode prefix ...
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
EXPERIMENT = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, HERE)
sys.path.insert(0, EXPERIMENT)

import numpy as np  # noqa: E402

import stage3_common as S3  # noqa: E402
import stage3_1_acoustic as A  # noqa: E402
import ab_benchmark as AB  # noqa: E402
import streaming_loop as L  # noqa: E402
from stream_consumer import StreamingConsumer  # noqa: E402

OUT_DEVICE = 12   # MME Station Max (audible)
IN_DEVICE = 36    # WASAPI fifine microphone
TPL_S = 4.5

FIELDS = ["run_id", "mode", "bucket", "phrase_id", "lang", "category", "seed",
          "cold", "t0", "t1", "t2", "t3", "t4", "t5", "t5b", "t6", "t7",
          "t7_latency_ms", "t7_minus_t5_ms", "t7_minus_t5b_ms", "t7_minus_t6_ms",
          "det_peak", "det_second_peak", "det_lag_s", "det_in_window", "det_detected", "det_failed",
          "clock_drift_ppm", "clock_resid_p95_ms", "capture_s",
          "consumer_underruns", "consumer_dropped", "consumer_max_q_ms",
          "audio_s", "error"]


def _delta(a, b):
    if a is None or b is None:
        return None
    return round((b - a) * 1000.0, 2)


def run_t7(backend, ph: dict, seed: int, mode: str, consumer: StreamingConsumer,
           cap: A.MicCapture) -> dict:
    consumer.reset()
    cap.reset()
    played = np.zeros(0, np.float32)
    err = ""
    try:
        if mode == "prefix":
            r = L.run_stream(backend, ph, seed, consumer=consumer, wait_playback=False)
        else:
            r = L.run_baseline(backend, ph, seed, consumer=consumer, wait_playback=False)
        row = r["row"]
        played = r["pcm"]
    except Exception as exc:  # noqa: BLE001
        import traceback
        traceback.print_exc()
        row = {"run_id": S3.new_run_id(mode), "mode": mode, "phrase_id": ph["id"],
               "seed": seed, "t0": None}
        err = f"{type(exc).__name__}: {exc}"
    row.update({"bucket": ph["bucket"], "category": ph["category"],
                "lang": ph["lang"], "cold": False})
    audio_s = float(row.get("audio_s") or 0.0)
    # wait for playback to start (T6) and for enough of it to be captured
    deadline = time.perf_counter() + 2.0
    while consumer.t6 is None and time.perf_counter() < deadline:
        time.sleep(0.02)
    t6 = consumer.t6
    if t6 is not None:
        span = min(6.5, max(1.0, audio_s + 0.5)) if audio_s else 2.0
        end = t6 + span
        while time.perf_counter() < end:
            if consumer.pending_samples == 0:
                break
            time.sleep(0.02)
    consumer.cancel()
    time.sleep(0.5)  # room reverb tail + one device block
    rec, stamps = cap.snapshot()
    clock = A.fit_clock(stamps)
    win = None
    if clock.get("ok") and consumer.t5b is not None and consumer.t6 is not None:
        win = (max(0.0, consumer.t5b - clock["t0"] - 0.20),
               max(0.1, consumer.t6 - clock["t0"] + 2.5))
    # template only covers audio that was actually taken by the device
    taken_s = consumer.taken_samples / float(consumer.sr)
    det = A.detect(rec, played, tpl_s=TPL_S, clock=clock, lag_window_s=win,
                   played_sr=consumer.sr, taken_s=taken_s)
    t7 = det.get("t7") if det.get("detected") else None
    row.update({
        "t5": row.get("t5"), "t5b": consumer.t5b, "t6": consumer.t6, "t7": t7,
        "t7_latency_ms": _delta(row.get("t0"), t7),
        "t7_minus_t5_ms": _delta(row.get("t5"), t7),
        "t7_minus_t5b_ms": _delta(consumer.t5b, t7),
        "t7_minus_t6_ms": _delta(consumer.t6, t7),
        "det_peak": det["peak"], "det_second_peak": det["second_peak"], "det_lag_s": det["lag_s"],
        "det_in_window": det["in_window"], "det_detected": det["detected"],
        "det_failed": not det["detected"],
        "clock_drift_ppm": round(clock.get("drift_ppm") or 0.0, 1),
        "clock_resid_p95_ms": clock.get("resid_ms_p95"),
        "capture_s": round(rec.size / A.SR, 3),
        "consumer_underruns": consumer.underruns,
        "consumer_dropped": consumer.dropped_samples,
        "consumer_max_q_ms": round(consumer.max_q_samples * 1000.0 /
                                   consumer.sr, 1),
        "audio_s": row.get("audio_s"),
        "error": err or row.get("error", ""),
    })
    if getattr(run_t7, "dump_dir", None):
        os.makedirs(run_t7.dump_dir, exist_ok=True)
        np.savez_compressed(
            os.path.join(run_t7.dump_dir, f"{row['run_id']}.npz"),
            rec=rec, played=played, sr_capture=A.SR, sr_played=consumer.sr,
            t0=row.get("t0") or 0.0, t5=row.get("t5") or 0.0,
            t5b=consumer.t5b or 0.0, t6=consumer.t6 or 0.0,
            clock_t0=clock.get("t0") or 0.0,
            clock_s=clock.get("s_per_sample") or 0.0,
            taken_samples=consumer.taken_samples)
    return row


def cold_one(args) -> int:
    backend, load_ms, warm = L.load_backend()
    ph = S3.phrase(args.phrase)
    cap = A.MicCapture(IN_DEVICE).start()
    consumer = StreamingConsumer(S3.ZONOS_NATIVE_SR, device=OUT_DEVICE, adaptive=True)
    consumer.start()
    try:
        row = run_t7(backend, ph, args.seed, args.mode, consumer, cap)
    finally:
        consumer.close()
        cap.stop()
    row.update({"cold": True, "load_ms": load_ms, "warmup": warm})
    S3.write_json(args.out, row)
    print("COLD", json.dumps({k: row.get(k) for k in
                              ("mode", "phrase_id", "t7_latency_ms",
                               "t7_minus_t6_ms", "det_peak", "load_ms")},
                             ensure_ascii=False), flush=True)
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=30)
    ap.add_argument("--cold", type=int, default=5)
    ap.add_argument("--modes", default="baseline,prefix")
    ap.add_argument("--buckets", default="short,medium,long")
    ap.add_argument("--cold-one", action="store_true")
    ap.add_argument("--mode", default="prefix")
    ap.add_argument("--phrase", default="s3_ru_m1")
    ap.add_argument("--seed", type=int, default=1234)
    ap.add_argument("--out", default=os.path.join(S3.TMP_ROOT, "t7_raw.csv"))
    ap.add_argument("--json-out", default=os.path.join(S3.TMP_ROOT, "t7_aggregate.json"))
    ap.add_argument("--dump-dir", default="")
    args = ap.parse_args()
    run_t7.dump_dir = args.dump_dir

    if args.cold_one:
        return cold_one(args)

    if not L.experiment_enabled():
        print("AURALOOM_ZONOS_PREFIX_EXPERIMENT=0: experiment disabled, nothing run")
        return 0

    S3.ensure_tmp()
    backend, load_ms, warm = L.load_backend()
    cap = A.MicCapture(IN_DEVICE).start()
    shared = StreamingConsumer(S3.ZONOS_NATIVE_SR, device=OUT_DEVICE,
                               adaptive=True, persistent=True)
    shared.start()
    print(f"loaded load_ms={load_ms} warmup={warm} out={AB.device_name(OUT_DEVICE)} "
          f"in={IN_DEVICE} mic_latency={cap.latency_in:.4f}s", flush=True)
    modes = [m for m in args.modes.split(",") if m]
    buckets = [b for b in args.buckets.split(",") if b]
    rows: list[dict] = []
    try:
        for bucket in buckets:
            pool = S3.bucket_phrases(bucket)
            for i in range(args.runs):
                ph = pool[i % len(pool)]
                seed = 1234 + i * 7919
                for mode in modes:  # paired: same phrase + seed
                    row = run_t7(backend, ph, seed, mode, shared, cap)
                    rows.append(row)
                    S3.append_csv(args.out, row, FIELDS)
                    print(f"{mode}/{bucket} {ph['id']} "
                          f"t7={row.get('t7_latency_ms')} "
                          f"t7-t6={row.get('t7_minus_t6_ms')} "
                          f"peak={row.get('det_peak')} "
                          f"det={row.get('det_detected')} "
                          f"ur={row.get('consumer_underruns')} "
                          f"{row.get('error') or ''}", flush=True)
    finally:
        shared.close()
        cap.stop()

    # cold starts: one fresh process each
    cold_rows = []
    for i in range(args.cold):
        for mode in modes:
            out = os.path.join(S3.ensure_tmp("cold"), f"t7_{mode}_{i}.json")
            cmd = [sys.executable, os.path.abspath(__file__), "--cold-one",
                   "--mode", mode, "--phrase", "s3_ru_m1",
                   "--seed", str(2000 + i * 31), "--out", out]
            print("COLD CMD", " ".join(cmd), flush=True)
            rc = os.system(" ".join(f'"{c}"' if " " in c else c for c in cmd))
            if rc == 0 and os.path.exists(out):
                cold_rows.append(S3.read_json(out))

    # ------------------------------------------------------------- aggregate
    def group(sel):
        return {
            "count": len(sel),
            "failed_detections": sum(1 for r in sel if r.get("det_failed")),
            "errors": sum(1 for r in sel if r.get("error")),
            "underruns": sum(int(r.get("consumer_underruns") or 0) for r in sel),
            "dropped": sum(int(r.get("consumer_dropped") or 0) for r in sel),
            "metrics": {f: S3.summarize([r.get(f) for r in sel]) for f in
                        ("t7_latency_ms", "t7_minus_t5_ms", "t7_minus_t5b_ms",
                         "t7_minus_t6_ms", "ttfa_ms", "first_pcm_ready_ms",
                         "preroll_ms", "device_delay_ms", "det_peak", "det_second_peak",
                         "clock_resid_p95_ms", "audio_s")},
        }

    agg = {"environment": S3.versions(),
           "route": {"out_device": AB.device_name(OUT_DEVICE),
                     "in_device": "fifine microphone (WASAPI)",
                     "capture_latency_s": cap.latency_in,
                     "detection": {"algorithm": "bandpass 300-3500 Hz -> 10 ms "
                                   "envelope -> normalized cross-correlation",
                                   "threshold": A.THRESHOLD, "template_s": TPL_S}},
           "load_ms": load_ms, "warmup": warm, "groups": {}}
    for mode in modes:
        for bucket in buckets:
            sel = [r for r in rows if r["mode"] == mode and r["bucket"] == bucket]
            agg["groups"][f"{mode}/{bucket}"] = group(sel)
    for mode in modes:
        sel = [r for r in cold_rows if r["mode"] == mode]
        if sel:
            agg["groups"][f"{mode}/cold"] = group(sel)
    S3.write_json(args.json_out, agg)
    for label in sorted(agg["groups"]):
        m = agg["groups"][label]["metrics"]["t7_latency_ms"]
        print(label, "T7", {k: m.get(k) for k in ("runs", "missing", "p50", "p90",
                                                  "p95", "min", "max")},
              "failed", agg["groups"][label]["failed_detections"], flush=True)
    print("AGG written", args.json_out, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())



