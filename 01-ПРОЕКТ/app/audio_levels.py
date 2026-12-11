"""Уровни аудиосигнала: RMS, пик, клиппинг, шумовой пол, SNR.

Чистая математика на numpy без аудиоустройств и моделей. Нужна, чтобы
отличить «тихо записалось» от «плохо распозналось» и сравнить одну фразу
на разных уровнях усиления без изменения самого звука.
"""

from __future__ import annotations

import numpy as np

_EPS = 1e-12


def _dbfs(value: float) -> float:
    return 20.0 * float(np.log10(max(float(value), _EPS)))


def analyze_pcm(pcm, sample_rate: int, *,
                frame_ms: float = 20.0) -> dict:
    """Измерить уровень моно/стерео PCM в [-1, 1].

    Возвращает только числа:
      rms_dbfs, peak_dbfs, clipping_ratio (доля |x| >= 0,999),
      noise_floor_dbfs (20-й процентиль RMS кадров),
      speech_dbfs (90-й процентиль), snr_db (speech - noise),
      active_ratio (доля кадров громче шум+6 дБ), duration_s.
    """
    data = np.asarray(pcm)
    if data.ndim > 1:
        data = data.mean(axis=tuple(range(1, data.ndim)))
    data = data.reshape(-1).astype(np.float64)
    sr = max(1, int(sample_rate))
    result = {"rms_dbfs": -120.0, "peak_dbfs": -120.0,
              "clipping_ratio": 0.0, "noise_floor_dbfs": -120.0,
              "speech_dbfs": -120.0, "snr_db": 0.0, "active_ratio": 0.0,
              "duration_s": round(data.size / sr, 3)}
    if not data.size:
        return result
    rms = float(np.sqrt(np.mean(np.square(data))))
    peak = float(np.max(np.abs(data)))
    result["rms_dbfs"] = round(_dbfs(rms), 1)
    result["peak_dbfs"] = round(_dbfs(peak), 1)
    result["clipping_ratio"] = round(float(np.mean(np.abs(data) >= 0.999)), 5)
    win = max(1, int(sr * frame_ms / 1000.0))
    n = data.size // win
    if n >= 4:
        frames = data[: n * win].reshape(n, win)
        frame_rms = np.sqrt(np.mean(np.square(frames), axis=1))
        quiet = float(np.percentile(frame_rms, 20))
        loud = float(np.percentile(frame_rms, 90))
        result["noise_floor_dbfs"] = round(_dbfs(quiet), 1)
        result["speech_dbfs"] = round(_dbfs(loud), 1)
        result["snr_db"] = round(_dbfs(loud) - _dbfs(quiet), 1)
        threshold = quiet * 2.0 if quiet > 0 else 1e-6
        result["active_ratio"] = round(float(np.mean(frame_rms > threshold)), 3)
    return result


def compare_levels(a: dict, b: dict) -> dict:
    """Разница двух замеров: что дало изменение усиления.

    ``rms_delta_db`` и ``peak_delta_db`` должны примерно совпадать с
    изменением усиления; ``snr_delta_db`` > 0 означает, что речь стала
    разборчивее относительно шума, а не просто громче.
    """
    return {
        "rms_delta_db": round(b.get("rms_dbfs", 0.0)
                              - a.get("rms_dbfs", 0.0), 1),
        "peak_delta_db": round(b.get("peak_dbfs", 0.0)
                               - a.get("peak_dbfs", 0.0), 1),
        "snr_delta_db": round(b.get("snr_db", 0.0) - a.get("snr_db", 0.0), 1),
        "clipping_delta": round(b.get("clipping_ratio", 0.0)
                                - a.get("clipping_ratio", 0.0), 5),
    }


__all__ = ["analyze_pcm", "compare_levels"]
