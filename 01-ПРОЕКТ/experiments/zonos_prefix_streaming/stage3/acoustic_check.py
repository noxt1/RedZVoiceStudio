"""Acoustic T7 probe: can first audible sound be registered independently?

Research only. T7 is the first *audible* sound. It requires a real physical
route: playback on the physical output device -> air -> measurement
microphone -> capture. Ordinary digital loopback (VB-CABLE) is NOT acoustic
and is never accepted here.

Protocol (pre-declared before the run, saved in the result JSON):
  1. chirp probe: 0.5 s linear chirp 300->2500 Hz, amplitude 0.3, 5 ms fades,
     played on the physical output and captured by the measurement microphone;
     detection = normalized cross-correlation peak >= 0.80 against the exact
     played signal. If the chirp is not detected the route cannot support
     acoustic measurement and T7 stays UNVERIFIED for every run - it is never
     estimated.
  2. only if the chirp is detected: the prefix stream is played on the same
     physical output through the experimental consumer while the microphone
     records; T7 = first window whose correlation with the played PCM crosses
     the threshold, reported relative to the first PCM hand-off.

Usage (engine python):
  python stage3/acoustic_check.py --phrase s3_ru_s1
"""

from __future__ import annotations

import argparse
import os
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
EXPERIMENT = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, HERE)
sys.path.insert(0, EXPERIMENT)

import numpy as np  # noqa: E402

import stage3_common as S3  # noqa: E402

THRESHOLD = 0.80
OUT_NAME = "Razer Nari Ultimate - Game"
MIC_NAME = "fifine"


def _pick_output(substr: str):
    import sounddevice as sd
    devs = [d for d in sd.query_devices()
            if substr.lower() in d["name"].lower() and d["max_output_channels"] > 0]
    return (devs[0]["index"], devs[0]["name"]) if devs else (None, None)


def _pick_mic(substr: str):
    try:  # soundcard's WASAPI backend needs COM on the calling thread
        import comtypes
        comtypes.CoInitialize()
    except Exception:  # noqa: BLE001
        pass
    import soundcard as sc
    mics = [m for m in sc.all_microphones(include_loopback=False)
            if substr.lower() in m.name.lower()]
    return (mics[0].name, mics[0]) if mics else (None, None)


class Recorder:
    def __init__(self, mic_name: str, sr: int = 48_000, block: int = 512):
        self.mic_name, self.sr, self.block = mic_name, sr, block
        self.blocks: list[np.ndarray] = []
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self.t_start: float | None = None

    def _run(self):
        try:  # COM is apartment-bound: resolve and record in THIS thread
            import comtypes
            comtypes.CoInitialize()
            import soundcard as sc
            mic = sc.get_microphone(self.mic_name, include_loopback=False)
        except Exception:  # noqa: BLE001
            return
        with mic.recorder(samplerate=self.sr, channels=1, blocksize=self.block) as rec:
            self.t_start = time.perf_counter()
            while not self._stop.is_set():
                self.blocks.append(np.asarray(rec.record(numframes=self.block),
                                              dtype=np.float32).reshape(-1))

    def start(self):
        self._thread.start()
        end = time.perf_counter() + 3.0
        while self.t_start is None and time.perf_counter() < end:
            time.sleep(0.001)
        if self.t_start is None:
            raise TimeoutError("microphone capture did not start within 3 s")

    def stop(self) -> np.ndarray:
        self._stop.set()
        self._thread.join(timeout=2)
        return np.concatenate(self.blocks) if self.blocks else np.zeros(0, np.float32)


def _corr_peak(rec: np.ndarray, played: np.ndarray) -> tuple[float, int]:
    rec = np.asarray(rec, np.float64).reshape(-1)
    played = np.asarray(played, np.float64).reshape(-1)
    if rec.size < played.size or played.size == 0:
        return 0.0, 0
    n = rec.size + played.size - 1
    corr = np.fft.irfft(np.fft.rfft(rec, n) * np.conj(np.fft.rfft(played, n)), n)
    k = int(np.argmax(corr[:rec.size - played.size + 1]))
    energy = float(np.sqrt((played ** 2).sum() * (rec ** 2).sum()))
    return (float(corr[k]) / energy if energy else 0.0), k


def _chirp(sr: int = 48_000, seconds: float = 0.5) -> np.ndarray:
    t = np.arange(int(sr * seconds)) / sr
    f0, f1 = 300.0, 2500.0
    phase = 2 * np.pi * (f0 * t + (f1 - f0) * t ** 2 / (2 * seconds))
    x = 0.3 * np.sin(phase).astype(np.float32)
    fade = int(0.005 * sr)
    x[:fade] *= np.linspace(0, 1, fade)
    x[-fade:] *= np.linspace(1, 0, fade)
    return x


def _play(device: int, signal: np.ndarray, sr: int = 48_000):
    """Bounded blocking playback: a stuck device must not hang the probe."""
    import sounddevice as sd

    done = threading.Event()

    def worker():
        try:
            sd.play(signal, samplerate=sr, device=device, blocking=True)
        finally:
            done.set()

    threading.Thread(target=worker, daemon=True).start()
    if not done.wait(timeout=5.0):
        raise TimeoutError("playback did not finish within 5 s (device stuck)")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--phrase", default="s3_ru_s1")
    ap.add_argument("--threshold", type=float, default=THRESHOLD)
    ap.add_argument("--out", default=os.path.join(S3.RESULTS_DIR, "acoustic_check.json"))
    args = ap.parse_args()

    out_idx, out_name = _pick_output(OUT_NAME)
    mic_name, mic = _pick_mic(MIC_NAME)
    config = {
        "out_device_index": out_idx, "out_device_name": out_name,
        "mic_name": mic_name, "threshold": args.threshold,
        "probe": "0.5 s linear chirp 300->2500 Hz, amplitude 0.3, 5 ms fades",
        "capture_sr": 48_000, "play_sr": 48_000,
        "rule": "T7 is only registered when correlation >= threshold; otherwise UNVERIFIED",
        "digital_loopback_accepted": False,
        "route": "physical output -> air -> measurement microphone",
    }
    result = {"config": config, "chirp": {}, "phrase": {}, "t7": "UNVERIFIED"}
    if out_idx is None or mic is None:
        result["reason"] = "physical output or measurement microphone not available"
        S3.write_json(args.out, result)
        print("T7 UNVERIFIED:", result["reason"], flush=True)
        return 0

    # A physical device can block PortAudio indefinitely; the probe must always
    # end with an honest result instead of hanging the session.
    watchdog_state = {"done": False}

    def _watchdog(limit: float):
        time.sleep(limit)
        if watchdog_state["done"]:
            return
        S3.write_json(args.out, {"config": config, "t7": "UNVERIFIED",
                                 "reason": f"probe did not finish within {limit:.0f} s "
                                           "(device/route blocked)"})
        print("T7 UNVERIFIED: probe timeout (device/route blocked)", flush=True)
        os._exit(0)

    threading.Thread(target=_watchdog, args=(90.0,), daemon=True).start()

    chirp = _chirp()
    try:
        rec = Recorder(mic_name)
        rec.start()
        time.sleep(0.15)
        play_t0 = time.perf_counter()
        _play(out_idx, chirp)
        time.sleep(0.4)
        captured = rec.stop()
        peak, k = _corr_peak(captured, chirp)
    except Exception as exc:  # noqa: BLE001
        watchdog_state["done"] = True
        result["reason"] = f"acoustic probe failed: {type(exc).__name__}: {exc}"
        S3.write_json(args.out, result)
        print("T7:", result["t7"], result["reason"], flush=True)
        return 0
    result["chirp"] = {"peak": round(peak, 4),
                       "delay_ms": round(k * 1000.0 / 48_000, 1),
                       "t7_chirp_ms": round((rec.t_start + k / 48_000 - play_t0) * 1000, 1),
                       "detected": peak >= args.threshold,
                       "captured_samples": int(captured.size)}
    print("chirp correlation", round(peak, 4), "delay", k * 1000.0 / 48_000, flush=True)
    if peak < args.threshold:
        watchdog_state["done"] = True
        result["reason"] = ("the microphone did not capture the headphone signal; "
                            "acoustic start cannot be registered on this route")
        S3.write_json(args.out, result)
        print("T7:", result["t7"], result["reason"], flush=True)
        return 0

    # The route works: play the prefix stream on the physical output and
    # register the first audible window.
    from proto_prefix import load_backend
    from stream_consumer import StreamingConsumer
    from streaming_loop import run_stream
    backend, load_ms, warm = load_backend()
    consumer = StreamingConsumer(S3.ZONOS_NATIVE_SR, device=out_idx)
    consumer.start()
    rec2 = Recorder(mic_name)
    rec2.start()
    time.sleep(0.1)
    r = run_stream(backend, S3.phrase(args.phrase), 1234, consumer=consumer,
                   wait_playback=False)
    pcm = np.asarray(r["pcm"], np.float32)
    time.sleep(0.3)
    captured2 = rec2.stop()
    consumer.finish(timeout=10)
    peak2, k2 = _corr_peak(captured2, pcm[: 48_000 * 2])
    detected = peak2 >= args.threshold
    result["phrase"] = {
        "phrase_id": args.phrase, "peak": round(peak2, 4),
        "delay_ms": round(k2 * 1000.0 / 48_000, 1),
        "detected": detected, "load_ms": load_ms, "warmup": warm,
        "t7_from_first_pcm_ms": (round((rec2.t_start + k2 / 48_000
                                       - (r["timeline"].t5 or rec2.t_start)) * 1000, 1)
                                if detected else None),
    }
    if detected:
        result["t7"] = "MEASURED"
    else:
        result["reason"] = "phrase playback was not registered acoustically"
    watchdog_state["done"] = True
    S3.write_json(args.out, result)
    print("T7:", result["t7"], result.get("reason", ""), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
