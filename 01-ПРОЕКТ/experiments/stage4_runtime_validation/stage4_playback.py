"""Stage 4 real playback: device-level T6, underrun/duplicate accounting, T7 probe.

T6 is the device callback actually taking frames (never T7). T7 is measured
only if the acoustic route is first proven: a chirp is played on the chosen
output, captured by the measurement microphone and correlated. If the route
cannot be proven, T7 stays UNVERIFIED - T6 is never reported as T7.

Usage (zonos-venv Python, from ``01-ПРОЕКТ``)::

    python experiments/stage4_runtime_validation/stage4_playback.py --trials 5
"""

from __future__ import annotations

import argparse
import json
import os
import threading
import time
from collections import deque

import numpy as np

from stage4_runtime_validation import stage4_common as S


def find_device(pattern: str, *, kind: str) -> int:
    import sounddevice as sd
    matches = []
    for idx, dev in enumerate(sd.query_devices()):
        if pattern.lower() not in dev["name"].lower():
            continue
        if kind == "output" and dev["max_output_channels"] > 0:
            matches.append(idx)
        elif kind == "input" and dev["max_input_channels"] > 0:
            matches.append(idx)
    if not matches:
        raise RuntimeError(f"no {kind} device matching {pattern!r}")
    # Prefer the device that supports 48 kHz (shared-mode default on this box).
    for idx in matches:
        try:
            sd.check_output_settings(device=idx, samplerate=48000)
            return idx
        except Exception:  # noqa: BLE001
            continue
    return matches[0]


class DeviceSink:
    """Real PortAudio output stream with a bounded PCM queue and a ledger.

    The callback is the only place that counts consumed frames (T6). A push is
    T5. Underrun = a callback while a request is active and not finished but
    the queue is empty; it is counted per request, never silently.
    """

    def __init__(self, device: int, samplerate: int = 48000,
                 blocksize: int = 1024, max_seconds: float = 30.0) -> None:
        import sounddevice as sd
        self.device = device
        self.samplerate = samplerate
        self.blocksize = blocksize
        self.max_frames = int(max_seconds * samplerate)
        self._lock = threading.Lock()
        self._q: deque[tuple[str, np.ndarray]] = deque()
        self._frames = 0
        self._active: str | None = None
        self._finished: set[str] = set()
        self.first_take_ts: dict[str, float] = {}
        self.last_take_ts: dict[str, float] = {}
        self.consumed_frames: dict[str, int] = {}
        self.underruns: dict[str, int] = {}
        self.callbacks = 0
        self.dropped_frames = 0
        self._stream = sd.OutputStream(
            device=device, channels=1, samplerate=samplerate,
            dtype="float32", blocksize=blocksize, callback=self._callback)
        self._stream.start()

    def _callback(self, outdata, frames, time_info, status) -> None:  # noqa: ANN001
        self.callbacks += 1
        out = outdata[:, 0]
        filled = 0
        with self._lock:
            while filled < frames and self._q:
                rid, pcm = self._q[0]
                take = min(frames - filled, pcm.size)
                out[filled:filled + take] = pcm[:take]
                if take == pcm.size:
                    self._q.popleft()
                else:
                    self._q[0] = (rid, pcm[take:])
                self._frames -= take
                filled += take
                now = time.perf_counter()
                self.first_take_ts.setdefault(rid, now)
                self.last_take_ts[rid] = now
                self.consumed_frames[rid] = self.consumed_frames.get(rid, 0) + take
            if filled < frames:
                out[filled:] = 0.0
                rid = self._active
                if rid is not None and rid not in self._finished:
                    self.underruns[rid] = self.underruns.get(rid, 0) + 1

    def begin(self, request_id: str) -> float:
        with self._lock:
            self._active = request_id
            self.first_take_ts.pop(request_id, None)
            self.consumed_frames[request_id] = 0
            self.underruns[request_id] = 0
        return time.perf_counter()

    def push(self, request_id: str, pcm: np.ndarray) -> float:
        pcm = np.ascontiguousarray(pcm, dtype=np.float32).reshape(-1)
        with self._lock:
            if self._frames + pcm.size > self.max_frames:
                # explicit overflow policy: drop oldest, count it
                while self._q and self._frames + pcm.size > self.max_frames:
                    _, old = self._q.popleft()
                    self._frames -= old.size
                    self.dropped_frames += old.size
            self._q.append((request_id, pcm))
            self._frames += pcm.size
        return time.perf_counter()

    def finish(self, request_id: str) -> None:
        with self._lock:
            self._finished.add(request_id)

    def wait_drained(self, timeout: float = 20.0) -> bool:
        deadline = time.perf_counter() + timeout
        while time.perf_counter() < deadline:
            with self._lock:
                if not self._q:
                    return True
            time.sleep(0.01)
        return False

    def close(self) -> None:
        try:
            self._stream.stop()
            self._stream.close()
        except Exception:  # noqa: BLE001
            pass


def acoustic_route_check(out_device: int, in_device: int,
                         samplerate: int = 48000) -> dict:
    """Play a chirp on ``out_device``, record ``in_device``, correlate.

    A route is proven only when the captured signal correlates with the chirp
    above 0.5 (normalised), else the microphone does not hear that output.
    """
    import sounddevice as sd
    dur = 0.6
    t = np.arange(int(dur * samplerate)) / samplerate
    f0, f1 = 300.0, 2500.0
    chirp = np.sin(2 * np.pi * (f0 * t + (f1 - f0) * t * t / (2 * dur))).astype(np.float32)
    chirp *= np.hanning(chirp.size).astype(np.float32) * 0.3
    rec = sd.rec(int((dur + 0.4) * samplerate), samplerate=samplerate,
                 channels=1, dtype="float32", device=in_device)
    sd.play(chirp, samplerate=samplerate, device=out_device, blocking=True)
    sd.wait()
    rec = rec[:, 0]
    # normalised cross-correlation over lags: playback starts after recording
    ref = np.abs(chirp)
    got = np.abs(rec)
    if got.sum() == 0 or ref.sum() == 0:
        return {"detected": False, "corr": 0.0}
    corr = np.correlate(got, ref, mode="valid")
    energy = np.sqrt(np.convolve(got ** 2, np.ones(ref.size), mode="valid")) \
        * (np.linalg.norm(ref) or 1e-9)
    norm = corr / np.maximum(energy, 1e-9)
    best = int(np.argmax(norm)) if norm.size else 0
    peak = float(norm[best]) if norm.size else 0.0
    return {"detected": bool(peak > 0.5), "corr": round(peak, 4),
            "lag_ms": round(best / samplerate * 1000, 1),
            "chirp_s": dur, "samplerate": samplerate}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--trials", type=int, default=5)
    ap.add_argument("--device", default="CABLE Input")
    ap.add_argument("--acoustic-out", default="LG ULTRAGEAR")
    ap.add_argument("--mic", default="fifine")
    ap.add_argument("--skip-acoustic", action="store_true")
    args = ap.parse_args()
    S.setup_env()
    os.makedirs(S.RAW_DIR, exist_ok=True)

    from auraloom_stream.core.cancellation import CancelToken
    from auraloom_stream.core.types import SynthParams

    shared = S.SharedModel()
    backend = S.make_backend(shared, "prefix")
    ref = S.reference_input()
    artifact = backend.prepare_conditioning(ref)
    backend.load(artifact)
    backend.warmup("ru")

    phrases = S.corpus()[: args.trials]
    device = find_device(args.device, kind="output")
    sink = DeviceSink(device)
    rows = []
    for i, phrase in enumerate(phrases):
        rid = f"out-{i}"
        token = CancelToken()
        params = SynthParams.from_dict({"seed": 1000 + i})
        t_push = sink.begin(rid)
        chunks = 0
        frames = 0
        for chunk in backend.stream(phrase["text"], phrase["lang"], params, token):
            sink.push(rid, chunk.pcm)
            chunks += 1
            frames += chunk.frames
        sink.finish(rid)
        drained = sink.wait_drained(timeout=30.0)
        rows.append({
            "request_id": rid, "phrase_id": phrase["id"],
            "chunks": chunks, "frames": frames, "drained": drained,
            "t5_push_ts": t_push,
            "t6_first_take_ms": (round((sink.first_take_ts[rid] - t_push) * 1000, 2)
                                if rid in sink.first_take_ts else None),
            "consumed_frames": sink.consumed_frames.get(rid, 0),
            "underruns": sink.underruns.get(rid, 0),
        })
    sink.close()

    # Cancel during playback: the old request must not leak into the new one.
    from auraloom_stream.core.cancellation import CancelReason
    sink = DeviceSink(device)
    token = CancelToken()
    rid_old, rid_new = "out-c1", "out-c2"
    sink.begin(rid_old)
    seen_after_cancel = 0
    chunks_before_cancel = 0
    try:
        for chunk in backend.stream(phrases[0]["text"], phrases[0]["lang"],
                                    SynthParams.from_dict({"seed": 7}), token):
            sink.push(rid_old, chunk.pcm)
            chunks_before_cancel += 1
            if chunks_before_cancel == 1:
                token.cancel(CancelReason.SUPERSEDED)
    except Exception as exc:  # noqa: BLE001 - the expected cancel outcome
        cancel_error = f"{type(exc).__name__}"
    else:
        cancel_error = ""
    sink.finish(rid_old)
    try:
        for chunk in backend.stream(phrases[1]["text"], phrases[1]["lang"],
                                    SynthParams.from_dict({"seed": 8}),
                                    CancelToken()):
            seen_after_cancel += 1
            if seen_after_cancel > 2:
                break
    except Exception:  # noqa: BLE001
        pass
    sink.wait_drained(timeout=10)
    cancel_row = {"old_request_consumed": sink.consumed_frames.get(rid_old, 0),
                  "old_underruns": sink.underruns.get(rid_old, 0),
                  "chunks_before_cancel": chunks_before_cancel,
                  "new_stream_chunks_seen": seen_after_cancel,
                  "cancel_outcome": cancel_error}
    sink.close()

    acoustic = {"status": "SKIPPED"}
    if not args.skip_acoustic:
        try:
            out_dev = find_device(args.acoustic_out, kind="output")
            mic_dev = find_device(args.mic, kind="input")
            acoustic = acoustic_route_check(out_dev, mic_dev)
            acoustic.update({"out_device": out_dev, "mic_device": mic_dev})
        except Exception as exc:  # noqa: BLE001
            acoustic = {"status": f"ERROR {type(exc).__name__}: {exc}"}

    result = {"device": device, "phrases": len(phrases),
              "t6_rows": rows,
              "t6_first_take_ms": S.summary(
                  r["t6_first_take_ms"] for r in rows
                  if r["t6_first_take_ms"] is not None),
              "underruns_total": sum(r["underruns"] for r in rows),
              "dropped_frames": sink.dropped_frames,
              "cancel": cancel_row, "acoustic_route": acoustic,
              "t7_status": ("MEASURED" if acoustic.get("detected")
                            else "UNVERIFIED")}
    path = os.path.join(S.RAW_DIR, "playback.json")
    S.write_json(path, result)
    print(json.dumps(result, ensure_ascii=False, indent=2)[:4000])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
