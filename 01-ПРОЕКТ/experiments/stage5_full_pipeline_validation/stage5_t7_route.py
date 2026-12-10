"""Stage 5 Direction B: physical T7 route validation.

Protocol (unchanged 0.8 threshold, never tuned to pass):
1. Positive control: CABLE Input -> CABLE Output digital loopback.
2. For every physical output device, play a chirp train and record the
   measurement microphone; a route is accepted only if the best normalized
   waveform correlation is >= 0.8 on at least 4 of 5 repeats.
3. If a route is accepted, T7 is the delay from playback start to the first
   accepted chirp onset at the microphone; otherwise T7 stays UNVERIFIED.

Run with the engine interpreter (sounddevice), from ``01-ПРОЕКТ``::

    python experiments/stage5_full_pipeline_validation/stage5_t7_route.py
"""

from __future__ import annotations

import json
import os
import sys
import time

import numpy as np

PROJECT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
OUT_ROOT = os.environ.get("AURALOOM_STAGE5_OUT",
                          r"B:\Auraloom-Stage5-Runtime-2026-12-11")
RAW_DIR = os.path.join(OUT_ROOT, "raw")
THRESHOLD = 0.8
REPEATS = 5


def chirp(sr: int, dur: float = 0.5) -> np.ndarray:
    t = np.arange(int(dur * sr)) / sr
    f0, f1 = 300.0, 3000.0
    sig = np.sin(2 * np.pi * (f0 * t + (f1 - f0) * t * t / (2 * dur)))
    return (sig * np.hanning(sig.size)).astype(np.float32)


def norm_xcorr(rec: np.ndarray, ref: np.ndarray) -> tuple[float, int]:
    rec = rec.astype(np.float64)
    ref = ref.astype(np.float64)
    rec -= rec.mean()
    ref -= ref.mean()
    if np.linalg.norm(rec) < 1e-9 or np.linalg.norm(ref) < 1e-9:
        return 0.0, 0
    corr = np.correlate(rec, ref, mode="valid")
    energy = np.sqrt(np.convolve(rec ** 2, np.ones(ref.size), mode="valid"))
    norm = corr / np.maximum(energy * np.linalg.norm(ref), 1e-9)
    best = int(np.argmax(np.abs(norm)))
    return float(norm[best]), best


def try_route(sd, out_idx: int, in_idx: int, sr: int) -> dict:
    sig = chirp(sr)
    rec = sd.rec(int((sig.size / sr + 0.8) * sr), samplerate=sr, channels=1,
                 dtype="float32", device=in_idx)
    time.sleep(0.05)
    with sd.OutputStream(device=out_idx, channels=1, samplerate=sr,
                         dtype="float32") as stream:
        stream.write(sig.reshape(-1, 1))
    sd.wait()
    rec = rec[:, 0]
    corr, lag = norm_xcorr(rec, sig)
    return {"corr": round(corr, 4), "lag_ms": round(lag / sr * 1000, 1),
            "mic_rms": round(float(np.sqrt(np.mean(rec.astype(np.float64) ** 2))), 6),
            "accepted": bool(corr >= THRESHOLD)}


def main() -> int:
    import sounddevice as sd
    devs = sd.query_devices()
    hostapis = sd.query_hostapis()
    outs = {i: d["name"] for i, d in enumerate(devs) if d["max_output_channels"] > 0}
    ins = {i: d["name"] for i, d in enumerate(devs) if d["max_input_channels"] > 0}
    mic_candidates = [i for i, n in ins.items() if "fifine" in n.lower()]
    cable_in = [i for i, n in outs.items() if "CABLE Input" in n]
    cable_out = [i for i, n in ins.items() if "CABLE Output" in n]
    if not mic_candidates or not cable_in or not cable_out:
        raise SystemExit("required devices missing")
    mic = mic_candidates[0]
    sr = 48000

    result = {"threshold": THRESHOLD, "repeats": REPEATS,
              "mic_device": {"index": mic, "name": ins[mic]},
              "devices": [], "positive_control": None, "routes": []}

    def device_info(i):
        d = devs[i]
        return {"index": i, "name": d["name"],
                "hostapi": hostapis[d["hostapi"]]["name"],
                "max_out": d["max_output_channels"],
                "max_in": d["max_input_channels"],
                "default_samplerate": d["default_samplerate"]}

    # Positive control (digital, proves the measurement itself).
    pc = [try_route(sd, cable_in[0], cable_out[0], sr) for _ in range(2)]
    result["positive_control"] = {"device": device_info(cable_in[0]),
                                  "runs": pc,
                                  "accepted": all(r["accepted"] for r in pc)}

    # Every physical output that is not a virtual cable, one probe first;
    # only devices that hear anything get the full 5-repeat acceptance run.
    physical = [i for i, n in outs.items()
                if "CABLE" not in n and "VB-Audio" not in n]
    for idx in physical:
        info = device_info(idx)
        runs = []
        try:
            runs.append(try_route(sd, idx, mic, sr))
        except Exception as exc:  # noqa: BLE001 - device may refuse open
            runs.append({"error": f"{type(exc).__name__}: {exc}"})
        best = max((r.get("corr", 0.0) for r in runs), default=0.0)
        if best >= 0.3:
            try:
                for _ in range(REPEATS - 1):
                    runs.append(try_route(sd, idx, mic, sr))
            except Exception as exc:  # noqa: BLE001
                runs.append({"error": f"{type(exc).__name__}: {exc}"})
        ok = sum(1 for r in runs if r.get("accepted"))
        best = max((r.get("corr", 0.0) for r in runs), default=0.0)
        result["routes"].append({"device": info, "runs": runs,
                                 "accepted_runs": ok, "best_corr": best,
                                 "route_accepted": ok >= 4})
    os.makedirs(RAW_DIR, exist_ok=True)
    path = os.path.join(RAW_DIR, "physical_t7_route.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)
    print(json.dumps({"positive_control": result["positive_control"],
                      "routes": [{"device": r["device"]["name"],
                                  "hostapi": r["device"]["hostapi"],
                                  "best_corr": r["best_corr"],
                                  "accepted_runs": r["accepted_runs"],
                                  "accepted": r["route_accepted"]}
                                 for r in result["routes"]]},
                     ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
