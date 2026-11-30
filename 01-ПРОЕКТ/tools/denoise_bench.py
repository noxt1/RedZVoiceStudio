"""Экспериментальный стенд шумоподавления (RC3, исследование).

ВАЖНО: это не часть рабочего аудиотракта. Скрипт запускается вручную на
записях владельца и печатает замеры. По умолчанию доступен только bypass;
RNNoise и DeepFilterNet подключаются, если установлены их Python-пакеты
(`rnnoise` / `pydf`), иначе честно сообщается, что движок недоступен.

Пример:
    python tools/denoise_bench.py --in recordings/ --out bench_out
    python tools/denoise_bench.py --in a.wav --engines bypass,rnnoise
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import wave


def _read_wav(path: str) -> tuple[list[float], int]:
    with wave.open(path, "rb") as fh:
        if fh.getsampwidth() != 2:
            raise RuntimeError("нужен 16-битный PCM WAV")
        rate = fh.getframerate()
        raw = fh.readframes(fh.getnframes())
    samples = [int.from_bytes(raw[i:i + 2], "little", signed=True) / 32768.0
               for i in range(0, len(raw), 2)]
    return samples, rate


def _write_wav(path: str, samples: list[float], rate: int) -> None:
    with wave.open(path, "wb") as fh:
        fh.setnchannels(1)
        fh.setsampwidth(2)
        fh.setframerate(rate)
        fh.writeframes(b"".join(
            int(max(-1.0, min(1.0, s)) * 32767).to_bytes(2, "little",
                                                         signed=True)
            for s in samples))


def _resample(samples: list[float], src: int, dst: int) -> list[float]:
    if src == dst or not samples:
        return samples
    n = int(round(len(samples) * dst / src))
    out = []
    for i in range(n):
        pos = i * (len(samples) - 1) / max(1, n - 1)
        left = int(pos)
        right = min(left + 1, len(samples) - 1)
        frac = pos - left
        out.append(samples[left] * (1 - frac) + samples[right] * frac)
    return out


class Bypass:
    name = "bypass"
    frame = 0
    latency_ms = 0.0

    def process(self, samples: list[float], rate: int) -> list[float]:
        return list(samples)


class RNNoise:
    name = "rnnoise"
    frame = 480            # 10 мс при 48 кГц
    latency_ms = 10.0

    def __init__(self) -> None:
        import rnnoise  # noqa: F401  (пакет ставится отдельно)
        self._lib = rnnoise.RNNoise()

    def process(self, samples: list[float], rate: int) -> list[float]:
        import rnnoise
        data = _resample(samples, rate, 48000)
        pcm = b"".join(
            int(max(-1.0, min(1.0, s)) * 32767).to_bytes(2, "little",
                                                         signed=True)
            for s in data)
        out = self._lib.process_frame(pcm)
        res = [int.from_bytes(out[i:i + 2], "little", signed=True) / 32768.0
               for i in range(0, len(out), 2)]
        _ = rnnoise
        return _resample(res, 48000, rate)


class DeepFilterNet:
    name = "deepfilternet"
    frame = 480
    latency_ms = 40.0

    def __init__(self) -> None:
        from df.enhance import init_df  # type: ignore
        self._model, self._state, self._sr, _ = init_df()

    def process(self, samples: list[float], rate: int) -> list[float]:
        import numpy as np
        from df.enhance import enhance  # type: ignore
        audio = np.asarray(_resample(samples, rate, 48000), dtype=np.float32)
        out = enhance(self._model, self._state, audio)
        return _resample([float(x) for x in out], 48000, rate)


ENGINES = {"bypass": Bypass, "rnnoise": RNNoise,
           "deepfilternet": DeepFilterNet}


def snr_db(clean: list[float], noise: list[float]) -> float:
    """Грубая оценка SNR по разнице сигналов."""
    if not clean or len(clean) != len(noise):
        return 0.0
    sig = sum(x * x for x in clean) / len(clean)
    err = sum((a - b) ** 2 for a, b in zip(clean, noise)) / len(noise)
    if err <= 1e-12:
        return 99.0
    import math
    return round(10.0 * math.log10(max(sig, 1e-12) / err), 2)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--in", dest="src", required=True,
                    help="WAV-файл или папка с WAV")
    ap.add_argument("--out", dest="dst", default="denoise_bench_out")
    ap.add_argument("--engines", default="bypass")
    args = ap.parse_args(argv)

    files: list[str] = []
    if os.path.isdir(args.src):
        files = sorted(os.path.join(args.src, f)
                       for f in os.listdir(args.src)
                       if f.lower().endswith(".wav"))
    else:
        files = [args.src]
    if not files:
        print("нет WAV-файлов")
        return 2

    os.makedirs(args.dst, exist_ok=True)
    report = []
    for name in [e.strip() for e in args.engines.split(",") if e.strip()]:
        cls = ENGINES.get(name)
        if cls is None:
            print(f"неизвестный движок: {name}")
            continue
        try:
            engine = cls()
        except Exception as exc:  # noqa: BLE001
            print(f"[{name}] недоступен: {type(exc).__name__}: {exc}")
            report.append({"engine": name, "status": "UNAVAILABLE",
                           "error": f"{type(exc).__name__}: {exc}"})
            continue
        for path in files:
            samples, rate = _read_wav(path)
            t0 = time.perf_counter()
            out = engine.process(samples, rate)
            elapsed = time.perf_counter() - t0
            secs = len(samples) / float(rate or 1)
            out_path = os.path.join(
                args.dst, f"{os.path.splitext(os.path.basename(path))[0]}"
                          f"__{name}.wav")
            _write_wav(out_path, out, rate)
            row = {
                "engine": name, "file": os.path.basename(path),
                "status": "OK", "seconds": round(secs, 2),
                "wall_ms": round(elapsed * 1000, 1),
                "rtf": round(elapsed / max(secs, 1e-6), 3),
                "added_latency_ms": getattr(engine, "latency_ms", 0.0),
                "diff_db": snr_db(out, samples),
                "out": out_path,
            }
            print(json.dumps(row, ensure_ascii=False))
            report.append(row)
    with open(os.path.join(args.dst, "report.json"), "w",
              encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=2)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
