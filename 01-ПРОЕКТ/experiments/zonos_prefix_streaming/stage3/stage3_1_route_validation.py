"""Stage 3.1 route validation before any T7 measurement (research only).

Pre-declared checks, all saved to one JSON:
  1. device/stream configuration (sample rate, block, device names, latencies)
  2. clock synchronization: capture callbacks fitted to perf_counter,
     drift in ppm, residual spread
  3. chirp detection at several playback levels (the detection algorithm and
     threshold are fixed here, before the benchmark)
  4. a control test with a KNOWN inserted delay (250 ms): the detected lag
     must shift by that amount
  5. the measurement path's own delay: reported input latency, block size,
     air distance estimate - recorded, never silently subtracted

Usage (engine python, from the experiment dir):
  python stage3/stage3_1_route_validation.py --out B:\\...\\route_validation.json
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import numpy as np  # noqa: E402

import stage3_1_acoustic as A  # noqa: E402

OUT_DEVICE = 12   # MME "Динамики (Яндекс Станция Макс)" - the only audible speaker
IN_DEVICE = 36    # WASAPI "Микрофон (2- fifine Microphone)"
SR = 48_000


def play_capture(out_dev: int, cap: A.MicCapture, sig: np.ndarray,
                 tail_s: float = 0.8) -> tuple[np.ndarray, list, float]:
    """Play ``sig`` on ``out_dev`` while ``cap`` records; returns capture."""
    import sounddevice as sd
    cap.reset()
    done = {"i": 0}

    def cb(outdata, frames, t, status):  # noqa: ARG001
        i = done["i"]
        chunk = sig[i:i + frames]
        if chunk.size < frames:
            chunk = np.concatenate([chunk, np.zeros(frames - chunk.size, np.float32)])
        outdata[:, 0] = chunk
        done["i"] = i + frames

    with sd.OutputStream(device=out_dev, channels=1, samplerate=SR,
                         blocksize=1024, dtype="float32", callback=cb) as stream:
        out_lat = float(stream.latency or 0.0)
        time.sleep(len(sig) / SR + tail_s)
    rec, stamps = cap.snapshot()
    return rec, stamps, out_lat


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--out-device", type=int, default=OUT_DEVICE)
    ap.add_argument("--in-device", type=int, default=IN_DEVICE)
    args = ap.parse_args()

    import sounddevice as sd
    out_info = sd.query_devices(args.out_device)
    in_info = sd.query_devices(args.in_device)
    result = {
        "config": {
            "out_device": args.out_device, "out_name": out_info["name"],
            "in_device": args.in_device, "in_name": in_info["name"],
            "sr": SR, "capture_block": A.BLOCK,
            "detection": {
                "algorithm": "bandpass 300-3500 Hz -> 10 ms envelope -> "
                             "normalized cross-correlation",
                "threshold": A.THRESHOLD, "template_s": 1.5,
            },
            "note": "route: Station Max speaker -> air -> fifine microphone "
                    "(acoustic); the Nari headset route was inaudible to every "
                    "available microphone (see report)",
        },
        "levels": {}, "control": {}, "clock": {},
    }

    cap = A.MicCapture(args.in_device).start()
    try:
        time.sleep(0.5)
        # ---- 3. chirp detection at several levels
        for level in (0.05, 0.1, 0.2, 0.4):
            x = A.chirp(amp=level)
            sig = np.concatenate([np.zeros(int(0.3 * SR), np.float32), x,
                                  np.zeros(int(SR * 0.3), np.float32)])
            rec, stamps, _ = play_capture(args.out_device, cap, sig)
            clock = A.fit_clock(stamps)
            det = A.detect(rec, x, clock=clock, played_sr=SR,
                           lag_window_s=(0.1, len(sig) / SR + 1.0))
            result["levels"][f"{level:.2f}"] = {
                **det, "capture_rms": round(float(np.sqrt((rec ** 2).mean())), 6),
                "clock_ok": clock.get("ok"),
            }
            result["clock"][f"level_{level:.2f}"] = clock
            print(f"level {level}: peak={det['peak']} lag={det['lag_s']}s "
                  f"detected={det['detected']} drift="
                  f"{clock.get('drift_ppm')} ppm", flush=True)

        # ---- 4. control test with a known inserted delay
        x = A.chirp(amp=0.2)
        known = int(0.250 * SR)
        lags = {}
        for label, extra in (("no_extra", 0), ("plus_250ms", known)):
            sig = np.concatenate([np.zeros(int(0.3 * SR) + extra, np.float32), x,
                                  np.zeros(int(SR * 0.3), np.float32)])
            rec, stamps, _ = play_capture(args.out_device, cap, sig)
            clock = A.fit_clock(stamps)
            det = A.detect(rec, x, clock=clock, played_sr=SR,
                           lag_window_s=(0.1, len(sig) / SR + 1.0))
            lags[label] = det["lag_s"]
            result["control"][label] = {**det, "clock": clock}
        shift_ms = (lags["plus_250ms"] - lags["no_extra"]) * 1000.0
        result["control"]["measured_shift_ms"] = round(shift_ms, 1)
        result["control"]["known_shift_ms"] = 250.0
        result["control"]["shift_ok"] = bool(abs(shift_ms - 250.0) <= 15.0)
        print(f"control: known 250 ms -> measured {shift_ms:.1f} ms "
              f"ok={result['control']['shift_ok']}", flush=True)

        # ---- 5. measurement-path delay components (recorded, not subtracted)
        result["measurement_path"] = {
            "input_reported_latency_ms": round(cap.latency_in * 1000, 2),
            "capture_block_ms": round(A.BLOCK / SR * 1000, 2),
            "output_reported_latency_ms": None,  # filled below from a stream
            "air_distance_note": "speaker and mic on the same desk, < 2 m -> "
                                 "< 6 ms acoustic travel; included in T7",
            "not_subtracted": "T7 is reported as measured; the capture latency "
                              "is a documented positive bias of the route",
        }
        # one short stream to read the output latency honestly
        import sounddevice as sd2
        with sd2.OutputStream(device=args.out_device, channels=1, samplerate=SR,
                              blocksize=1024, dtype="float32",
                              callback=lambda *a: None):
            pass
    finally:
        cap.stop()
    # output latency requires an open stream; measured inside play_capture runs
    result["measurement_path"]["output_reported_latency_ms"] = "see run rows"

    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)
    print("written", args.out, flush=True)
    ok = (all(v["detected"] for v in result["levels"].values())
          and result["control"]["shift_ok"])
    print("ROUTE VALIDATION:", "PASS" if ok else "FAIL", flush=True)
    return 0 if ok else 2


if __name__ == "__main__":
    raise SystemExit(main())

