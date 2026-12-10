"""Paired A/B benchmark: installed HF full synthesis (A) vs prefix streaming (B).

Research only. Same model/revision/reference/text/seed/params/hardware/
precision for both modes; the same experimental consumer (adaptive pre-roll)
measures T5b/T6 for both. T7 is never produced here (no acoustic measurement).

  A  baseline: ``model.generate`` whole take + whole decode
  B  prefix:   row-driven LM + incremental stateful decode + consumer

Per bucket (short/medium/long) and mode: >=30 warm runs, plus cold starts
(each in a fresh process) and a controlled-background-load subset.

Usage (engine python, from the experiment dir):
  python stage3/ab_benchmark.py --runs 30 --cold 5
  python stage3/ab_benchmark.py --quick
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
EXPERIMENT = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, HERE)
sys.path.insert(0, EXPERIMENT)

import stage3_common as S3  # noqa: E402
import streaming_loop as L  # noqa: E402
from stream_consumer import StreamingConsumer  # noqa: E402

METRIC_FIELDS = ("ttfa_ms", "first_pcm_ready_ms", "queue_delivery_ms", "preroll_ms",
                 "device_delay_ms", "acoustic_start_ms", "generation_ms",
                 "playback_complete_ms")


def pick_device(prefer: str = "CABLE Input") -> int | None:
    try:
        import sounddevice as sd
        devs = [d for d in sd.query_devices()
                if prefer.lower() in d["name"].lower() and d["max_output_channels"] > 0]
        return devs[0]["index"] if devs else None
    except Exception:  # noqa: BLE001
        return None


def device_name(index: int | None) -> str:
    if index is None:
        return "none (realtime clock simulation)"
    try:
        import sounddevice as sd
        return sd.query_devices(index)["name"]
    except Exception:  # noqa: BLE001
        return f"device {index}"


def run_one(backend, ph: dict, seed: int, mode: str, device: int | None,
            *, adaptive: bool = True, fixed_preroll_ms: float | None = None,
            wait_playback: bool = True, bg_load: bool = False,
            consumer: StreamingConsumer | None = None) -> dict:
    own = consumer is None
    if own:
        consumer = StreamingConsumer(S3.ZONOS_NATIVE_SR, device=device,
                                     adaptive=adaptive,
                                     fixed_preroll_ms=fixed_preroll_ms)
        consumer.start()
    else:
        consumer.reset()
    run_id = S3.new_run_id(mode)
    err = ""
    try:
        if mode == "prefix":
            r = L.run_stream(backend, ph, seed, consumer=consumer, run_id=run_id,
                             wait_playback=wait_playback)
        else:
            r = L.run_baseline(backend, ph, seed, consumer=consumer, run_id=run_id,
                               wait_playback=wait_playback)
        row = r["row"]
    except Exception as exc:  # noqa: BLE001
        import traceback
        traceback.print_exc()
        row = {"run_id": run_id, "mode": mode, "phrase_id": ph["id"], "seed": seed}
        err = f"{type(exc).__name__}: {exc}"
        try:
            consumer.finish(timeout=5)
        except Exception:  # noqa: BLE001
            pass
    if own:
        consumer.close()
    row.update({
        "bucket": ph["bucket"], "category": ph["category"], "lang": ph["lang"],
        "bg_load": bool(bg_load), "error": err,
        "consumer_device_measured": consumer.device_measured,
        "adaptive": adaptive, "fixed_preroll_ms": fixed_preroll_ms,
    })
    return row


class CpuLoad:
    """Controlled background CPU load from separate processes.

    Separate processes load the machine without competing for this process's
    GIL (an in-process thread version starved the playback clock - measured).
    """

    def __init__(self, procs: int = 8):
        self.procs = procs
        self._popen: list = []

    def start(self):
        import subprocess
        code = "x = 0.0\nwhile True:\n    x = (x + 1.0) % 1000.0\n"
        for _ in range(self.procs):
            self._popen.append(subprocess.Popen([sys.executable, "-c", code]))

    def stop(self):
        for p in self._popen:
            p.kill()
            p.wait(timeout=10)
        self._popen.clear()


def cold_one(args) -> int:
    """Fresh process: load + warmup + exactly one take, then exit."""
    backend, load_ms, warm = L.load_backend()
    ph = S3.phrase(args.phrase)
    device = None if args.no_device else pick_device()
    row = run_one(backend, ph, args.seed, args.mode, device,
                  adaptive=True, wait_playback=False)
    row.update({"cold": True, "load_ms": load_ms, "warmup": warm,
                "device_name": device_name(device)})
    S3.write_json(args.out, row)
    print("COLD", json.dumps({k: row.get(k) for k in
                              ("mode", "phrase_id", "ttfa_ms", "first_pcm_ready_ms",
                               "preroll_ms", "device_delay_ms", "generation_ms",
                               "load_ms")}, ensure_ascii=False), flush=True)
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=30, help="warm runs per bucket per mode")
    ap.add_argument("--cold", type=int, default=5, help="cold starts per mode")
    ap.add_argument("--bg-runs", type=int, default=5, help="runs per bucket per mode under CPU load")
    ap.add_argument("--modes", default="baseline,prefix")
    ap.add_argument("--buckets", default="short,medium,long")
    ap.add_argument("--no-device", action="store_true")
    ap.add_argument("--no-wait-playback", action="store_true")
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--cold-one", action="store_true")
    ap.add_argument("--mode", default="prefix")
    ap.add_argument("--phrase", default="s3_ru_m1")
    ap.add_argument("--seed", type=int, default=1234)
    ap.add_argument("--out", default=os.path.join(S3.RESULTS_DIR, "ab_raw.csv"))
    ap.add_argument("--summary", default=os.path.join(S3.RESULTS_DIR, "ab_summary.json"))
    args = ap.parse_args()

    if args.cold_one:
        return cold_one(args)

    if not L.experiment_enabled():
        print("AURALOOM_ZONOS_PREFIX_EXPERIMENT=0: experiment disabled, nothing run")
        return 0
    if args.quick:
        args.runs, args.cold, args.bg_runs = 2, 1, 1

    S3.ensure_tmp("runs")
    backend, load_ms, warm = L.load_backend()
    device = None if args.no_device else pick_device()
    # One persistent sink for the whole benchmark: the environment has a known
    # PortAudio open/close hazard, and per-run reset keeps telemetry independent.
    shared = StreamingConsumer(S3.ZONOS_NATIVE_SR, device=device,
                               adaptive=True, persistent=True)
    shared.start()
    print(f"loaded load_ms={load_ms} warmup={warm} device={device_name(device)}",
          flush=True)

    modes = [m for m in args.modes.split(",") if m]
    buckets = [b for b in args.buckets.split(",") if b]
    rows: list[dict] = []
    fields = ["run_id", "mode", "bucket", "phrase_id", "lang", "category", "seed",
              "bg_load", "cold", *METRIC_FIELDS, "text_prep_ms", "device_accept_ms",
              "audio_s", "fragments", "rtf", "consumer_device_measured",
              "consumer_underruns", "consumer_underrun_frames", "consumer_dropped",
              "consumer_max_q_ms", "consumer_start_threshold_ms", "adaptive",
              "fixed_preroll_ms", "vram_allocated_mb", "vram_reserved_mb",
              "vram_peak_reserved_mb", "error"]

    def flat(row: dict) -> dict:
        out = dict(row)
        cons = out.pop("consumer", {}) or {}
        out["consumer_device_measured"] = cons.get("device_measured")
        out["consumer_underruns"] = cons.get("underruns")
        out["consumer_underrun_frames"] = cons.get("underrun_frames")
        out["consumer_dropped"] = cons.get("dropped_samples")
        out["consumer_max_q_ms"] = cons.get("max_q_ms")
        out["consumer_start_threshold_ms"] = cons.get("start_threshold_ms")
        out.update(out.pop("vram", {}) or {})
        return out

    for bucket in buckets:
        pool = S3.bucket_phrases(bucket)
        for i in range(args.runs):
            ph = pool[i % len(pool)]
            seed = 1234 + i * 7919
            for mode in modes:  # paired: same phrase + seed in both modes
                row = flat(run_one(backend, ph, seed, mode, device,
                                   wait_playback=not args.no_wait_playback,
                                   consumer=shared))
                rows.append(row)
                S3.append_csv(args.out, row, fields)
                print(f"{mode}/{bucket} {ph['id']} ttfa={row.get('ttfa_ms')} "
                      f"first_pcm={row.get('first_pcm_ready_ms')} "
                      f"preroll={row.get('preroll_ms')} t6={row.get('device_delay_ms')} "
                      f"gen={row.get('generation_ms')} {row.get('error') or ''}",
                      flush=True)
    # controlled background load subset
    if args.bg_runs:
        load = CpuLoad(procs=8)
        load.start()
        try:
            for bucket in buckets:
                pool = S3.bucket_phrases(bucket)
                for i in range(args.bg_runs):
                    ph = pool[(i + 3) % len(pool)]
                    seed = 777 + i * 104729
                    for mode in modes:
                        row = flat(run_one(backend, ph, seed, mode, device,
                                           wait_playback=not args.no_wait_playback,
                                           bg_load=True, consumer=shared))
                        rows.append(row)
                        S3.append_csv(args.out, row, fields)
                        print(f"BG {mode}/{bucket} ttfa={row.get('ttfa_ms')} "
                              f"gen={row.get('generation_ms')}", flush=True)
        finally:
            load.stop()
    shared.close()

    # cold starts: one fresh process each, same phrase/seed pair per rep
    cold_rows = []
    for i in range(args.cold):
        for mode in modes:
            out = os.path.join(S3.ensure_tmp("cold"), f"{mode}_{i}.json")
            cmd = [sys.executable, os.path.abspath(__file__), "--cold-one",
                   "--mode", mode, "--phrase", "s3_ru_m1",
                   "--seed", str(2000 + i * 31), "--out", out]
            if args.no_device:
                cmd.append("--no-device")
            print("COLD CMD", " ".join(cmd), flush=True)
            rc = os.system(" ".join(f'"{c}"' if " " in c else c for c in cmd))
            if rc == 0 and os.path.exists(out):
                r = S3.read_json(out)
                r["bucket"] = "medium"
                r["category"] = "cold_start"
                cold_rows.append(r)
                S3.append_csv(args.out.replace(".csv", "_cold.csv"), r, fields)
    # ------------------------------------------------------------------ summary
    summary = {"environment": S3.versions(),
               "model": {"repo": S3.ZONOS3_HF_REPO, "revision": backend.revision,
                         "snapshot": os.path.basename(backend.snapshot or ""),
                         "reference_sig": backend.reference_sig,
                         "generation_config": dict(backend.model.config.generation)},
               "consumer": {"device": device_name(device),
                            "adaptive": True,
                            "sample_rate": S3.ZONOS_NATIVE_SR},
               "load_ms": load_ms, "warmup": warm,
               "runs": {}}
    groups = {}
    for row in rows:
        key = (row["mode"], row["bucket"], bool(row.get("bg_load")))
        groups.setdefault(key, []).append(row)
    for (mode, bucket, bg), sel in sorted(groups.items()):
        label = f"{mode}/{bucket}" + ("/bg-load" if bg else "")
        missing_reasons: dict[str, int] = {}
        for r in sel:
            for mark, reason in (r.get("missing") or {}).items():
                missing_reasons[f"{mark}: {reason}"] = missing_reasons.get(
                    f"{mark}: {reason}", 0) + 1
        summary["runs"][label] = {
            "count": len(sel),
            "errors": sum(1 for r in sel if r.get("error")),
            "metrics": {f: S3.summarize([r.get(f) for r in sel]) for f in METRIC_FIELDS},
            "missing_reasons": missing_reasons,
            "consumer_underruns": sum(int(r.get("consumer_underruns") or 0) for r in sel),
            "consumer_dropped": sum(int(r.get("consumer_dropped") or 0) for r in sel),
            "device_measured_runs": sum(1 for r in sel if r.get("consumer_device_measured")),
        }
    if cold_rows:
        for mode in modes:
            sel = [r for r in cold_rows if r["mode"] == mode]
            summary["runs"][f"{mode}/cold"] = {
                "count": len(sel),
                "errors": sum(1 for r in sel if r.get("error")),
                "metrics": {f: S3.summarize([r.get(f) for r in sel])
                            for f in METRIC_FIELDS + ("load_ms",)},
            }
    S3.write_json(args.summary, summary)
    compact = []
    for label, data in summary["runs"].items():
        for metric, st in data["metrics"].items():
            compact.append({"group": label, "metric": metric, **st})
    S3.write_csv(os.path.join(S3.RESULTS_DIR, "ab_summary.csv"), compact,
                 ["group", "metric", "runs", "missing", "p50", "p90", "p95",
                  "min", "max", "mean"])
    print("SUMMARY written to", args.summary, flush=True)
    for label in sorted(summary["runs"]):
        m = summary["runs"][label]["metrics"]
        print(label, {k: (m[k].get("p50"), m[k].get("p90")) for k in
                      ("ttfa_ms", "first_pcm_ready_ms", "device_delay_ms")},
              flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
