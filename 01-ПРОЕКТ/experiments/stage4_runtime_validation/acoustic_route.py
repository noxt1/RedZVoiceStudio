"""Acoustic route validation for T7 (no model needed).

Positive control: CABLE Input -> CABLE Output loopback must correlate ~1.0,
proving the measurement itself. Then a chirp on each candidate physical output
is captured by the fifine microphone; a route is accepted only at >= 0.8
waveform correlation (the Stage 3.1 threshold). Below that, T7 is UNVERIFIED.
"""
from __future__ import annotations

import json
import os
import sys
import time

import numpy as np

from stage4_runtime_validation import stage4_common as S

OUT_ROOT = S.OUT_ROOT


def norm_xcorr(rec: np.ndarray, ref: np.ndarray) -> tuple[float, int]:
    rec = rec.astype(np.float64)
    ref = ref.astype(np.float64)
    rec -= rec.mean()
    ref -= ref.mean()
    corr = np.correlate(rec, ref, mode="valid")
    energy = np.sqrt(np.convolve(rec ** 2, np.ones(ref.size), mode="valid"))
    norm = corr / np.maximum(energy * (np.linalg.norm(ref) or 1e-9), 1e-9)
    best = int(np.argmax(np.abs(norm)))
    return float(norm[best]), best


def chirp(sr: int, dur: float = 0.8) -> np.ndarray:
    t = np.arange(int(dur * sr)) / sr
    f0, f1 = 300.0, 2500.0
    sig = np.sin(2 * np.pi * (f0 * t + (f1 - f0) * t * t / (2 * dur)))
    return (sig * np.hanning(sig.size) * 0.5).astype(np.float32)


def test_route(sd, out_idx: int, in_idx: int, sr: int = 48000) -> dict:
    dur = 0.8
    sig = chirp(sr, dur)
    rec = sd.rec(int((dur + 0.8) * sr), samplerate=sr, channels=1,
                 dtype="float32", device=in_idx)
    time.sleep(0.05)
    with sd.OutputStream(device=out_idx, channels=1, samplerate=sr,
                         dtype="float32") as stream:
        stream.write(sig.reshape(-1, 1))
    sd.wait()
    rec = rec[:, 0]
    corr, lag = norm_xcorr(rec, sig)
    return {"out": out_idx, "in": in_idx, "sr": sr,
            "corr": round(corr, 4), "lag_ms": round(lag / sr * 1000, 1),
            "accepted": bool(corr >= 0.8)}


def main() -> int:
    import sounddevice as sd
    devs = sd.query_devices()
    out_names = {i: d["name"] for i, d in enumerate(devs) if d["max_output_channels"] > 0}
    in_names = {i: d["name"] for i, d in enumerate(devs) if d["max_input_channels"] > 0}
    mic = next(i for i in in_names if "fifine" in in_names[i].lower())
    cable_in = next(i for i in out_names if "CABLE Input" in out_names[i])
    cable_out = next(i for i in in_names if "CABLE Output" in in_names[i])
    results = {"positive_control": test_route(sd, cable_in, cable_out),
               "mic_device": mic, "routes": []}
    candidates = [i for i, name in out_names.items()
                  if any(k in name.lower() for k in
                         ("ultragear", "realtek usb audio", "razer nari"))
                  and devs[i]["max_output_channels"] > 0]
    for idx in sorted(set(candidates)):
        try:
            results["routes"].append(test_route(sd, idx, mic))
        except Exception as exc:  # noqa: BLE001
            results["routes"].append({"out": idx, "error": f"{type(exc).__name__}: {exc}"})
    os.makedirs(OUT_ROOT, exist_ok=True)
    S.write_json(os.path.join(OUT_ROOT, "acoustic_route.json"), results)
    print(json.dumps(results, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
