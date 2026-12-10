"""Shared acoustic measurement pieces for Stage 3.1 T7 (research only).

One time base: every timestamp is ``time.perf_counter()`` in this process.
The microphone capture is mapped to that base by a least-squares line fitted
through the PortAudio callback timestamps (sample index -> perf_counter), so
cross-device clock skew is handled per run instead of assumed away.

Detection algorithm (fixed before the measurement runs, see
STAGE3_1_T7_MEASUREMENT_REPORT.md):
  1. band-pass both signals to 300..3500 Hz,
  2. take the 10 ms moving-average envelope of the absolute signal,
  3. normalized cross-correlation of the envelopes,
  4. peak >= 0.80 and peak lag inside the run's plausible window -> detected.
T7 is the capture time of the first sample of the matched template. It is
never derived from T6, and a failed detection is recorded as failed.
"""

from __future__ import annotations

import threading
import time

import numpy as np

SR = 48_000
BLOCK = 480
BAND_LO, BAND_HI = 300.0, 3500.0
ENV_WIN_MS = 25.0
THRESHOLD = 0.80


# --------------------------------------------------------------------- capture
class MicCapture:
    """Continuous input stream that records samples + callback timestamps."""

    def __init__(self, device: int, sr: int = SR, block: int = BLOCK):
        self.device, self.sr, self.block = device, sr, block
        self.blocks: list[np.ndarray] = []
        self.stamps: list[tuple[int, float]] = []  # (frame index of block start, ts)
        self.frames = 0
        self._lock = threading.Lock()
        self._stream = None
        self.error = ""

    def _callback(self, indata, frames, time_info, status):  # noqa: ARG002
        with self._lock:
            self.stamps.append((self.frames, time.perf_counter()))
            self.frames += frames
            self.blocks.append(indata[:, 0].copy())

    def start(self):
        import sounddevice as sd
        self._stream = sd.InputStream(device=self.device, channels=1,
                                      samplerate=self.sr, blocksize=self.block,
                                      dtype="float32", callback=self._callback)
        self._stream.start()
        self.latency_in = float(self._stream.latency or 0.0)
        return self

    def stop(self):
        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            except Exception as exc:  # noqa: BLE001
                self.error = f"{type(exc).__name__}: {exc}"
            self._stream = None

    def reset(self):
        with self._lock:
            self.blocks.clear()
            self.stamps.clear()
            self.frames = 0

    def snapshot(self) -> tuple[np.ndarray, list[tuple[int, float]]]:
        with self._lock:
            data = (np.concatenate(self.blocks).astype(np.float32)
                    if self.blocks else np.zeros(0, np.float32))
            return data, list(self.stamps)


def fit_clock(stamps: list[tuple[int, float]]) -> dict:
    """Least-squares sample-index -> perf_counter mapping for one capture."""
    if len(stamps) < 3:
        return {"ok": False, "reason": "not enough callbacks"}
    idx = np.array([s[0] for s in stamps], np.float64)
    ts = np.array([s[1] for s in stamps], np.float64)
    a, b = np.polyfit(idx, ts, 1)
    pred = a * idx + b
    resid = ts - pred
    return {
        "ok": True,
        "s_per_sample": float(a),
        "t0": float(b),
        "sr_fit": float(1.0 / a),
        "drift_ppm": float((1.0 / a - SR) / SR * 1e6),
        "resid_ms_p95": float(np.percentile(np.abs(resid), 95) * 1000),
        "resid_ms_max": float(np.abs(resid).max() * 1000),
        "n_callbacks": int(len(stamps)),
    }


# ------------------------------------------------------------------ detection
def bandpass(x: np.ndarray, sr: int = SR) -> np.ndarray:
    x = np.asarray(x, np.float64).reshape(-1)
    if x.size == 0:
        return x.astype(np.float32)
    X = np.fft.rfft(x)
    f = np.fft.rfftfreq(x.size, 1.0 / sr)
    X[(f < BAND_LO) | (f > BAND_HI)] = 0
    return np.fft.irfft(X, x.size).astype(np.float32)


def envelope(x: np.ndarray, sr: int = SR, win_ms: float = ENV_WIN_MS) -> np.ndarray:
    w = max(1, int(sr * win_ms / 1000.0))
    e = np.abs(np.asarray(x, np.float64))
    return np.convolve(e, np.ones(w) / w, mode="same")


def norm_corr(rec: np.ndarray, tpl: np.ndarray) -> tuple[float, int]:
    """Normalized cross-correlation of two envelopes; returns (peak, lag)."""
    rec = np.asarray(rec, np.float64)
    tpl = np.asarray(tpl, np.float64)
    if rec.size < tpl.size or tpl.size == 0:
        return 0.0, 0
    n = rec.size + tpl.size - 1
    corr = np.fft.irfft(np.fft.rfft(rec, n) * np.conj(np.fft.rfft(tpl, n)), n)
    lim = rec.size - tpl.size + 1
    k = int(np.argmax(corr[:lim]))
    energy = float(np.sqrt((tpl ** 2).sum() * (rec ** 2).sum()))
    return (float(corr[k]) / energy if energy else 0.0), k


def first_audible(played: np.ndarray, sr: int, *, floor_frac: float = 0.10,
                  win_ms: float = 50.0, max_s: float = 5.0) -> int:
    """Index of the first sustained audible sample (50 ms RMS > 10 % of max)."""
    x = np.asarray(played, np.float64).reshape(-1)
    if x.size == 0:
        return 0
    w = max(1, int(sr * win_ms / 1000.0))
    e = np.sqrt(np.convolve(x ** 2, np.ones(w) / w, mode="same"))
    if e.max() <= 0:
        return 0
    above = e > floor_frac * e.max()
    lim = min(x.size, int(max_s * sr))
    # require the next half-window to stay above the floor (sustained)
    for i in range(lim):
        if above[i] and above[min(i + w, lim - 1)]:
            return i
    return 0


def detect(rec: np.ndarray, played: np.ndarray, *,
           tpl_s: float = 1.5, threshold: float = THRESHOLD,
           clock: dict | None = None,
           lag_window_s: tuple[float, float] | None = None,
           played_sr: int = 44_100, taken_s: float | None = None) -> dict:
    """Detect the played template inside the capture.

    ``played`` is at ``played_sr`` (the engine rate) and is resampled to the
    capture rate first - mismatched rates smear the template in time. The
    template starts at the first audible sample of the played stream, so the
    detected lag is T7 = arrival of the first audible sound (not of leading
    digital silence).
    ``lag_window_s`` constrains the allowed lag range in seconds relative to
    the capture start; a peak outside it is a failed detection, not a pass.
    """
    sr = SR
    played = np.asarray(played, np.float64).reshape(-1)
    if played_sr != sr and played.size:
        t = np.arange(played.size)
        played_rs = np.interp(np.linspace(0, played.size - 1,
                                         int(round(played.size * sr / played_sr))),
                              t, played)
    else:
        played_rs = played
    off = first_audible(played_rs, sr)
    end = off + int(tpl_s * sr)
    if taken_s is not None:  # never include audio that was not played
        end = min(end, int((taken_s - 0.1) * sr))
    tpl = played_rs[off: max(off + int(0.2 * sr), end)]
    rec_bp = bandpass(rec)
    tpl_bp = bandpass(tpl)
    e_rec = envelope(rec_bp)
    e_tpl = envelope(tpl_bp)
    peak, lag = norm_corr(e_rec, e_tpl)
    # discrimination: best correlation outside +/-100 ms of the main peak
    n = e_rec.size + e_tpl.size - 1
    corr = np.fft.irfft(np.fft.rfft(e_rec, n) * np.conj(np.fft.rfft(e_tpl, n)), n)
    energy = float(np.sqrt((e_tpl ** 2).sum() * (e_rec ** 2).sum()))
    lim = e_rec.size - e_tpl.size + 1
    corr = corr[:lim] / energy if energy else corr[:lim]
    guard = int(0.1 * sr)
    mask = np.ones(lim, bool)
    mask[max(0, lag - guard): lag + guard] = False
    second = float(corr[mask].max()) if mask.any() else 0.0
    lag_s = lag / sr
    in_window = True
    if lag_window_s is not None:
        in_window = lag_window_s[0] <= lag_s <= lag_window_s[1]
    out = {
        "peak": round(peak, 4),
        "second_peak": round(second, 4),
        "lag_s": round(lag_s, 4),
        "in_window": bool(in_window),
        "detected": bool(peak >= threshold and in_window),
        "threshold": threshold,
        "template_s": round(tpl.size / sr, 3),
        "template_offset_s": round(off / sr, 3),
    }
    if clock and clock.get("ok") and out["detected"]:
        out["t7"] = clock["t0"] + lag * clock["s_per_sample"]
    return out


def chirp(sr: int = SR, seconds: float = 0.5, amp: float = 0.3) -> np.ndarray:
    t = np.arange(int(sr * seconds)) / sr
    f0, f1 = 300.0, 2500.0
    phase = 2 * np.pi * (f0 * t + (f1 - f0) * t ** 2 / (2 * seconds))
    x = amp * np.sin(phase).astype(np.float32)
    fade = int(0.005 * sr)
    x[:fade] *= np.linspace(0, 1, fade)
    x[-fade:] *= np.linspace(1, 0, fade)
    return x

