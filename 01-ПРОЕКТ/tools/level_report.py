"""Уровень микрофонных записей: RMS/пик/клиппинг/шум/SNR по WAV-файлам.

Ничего не усиливает и не очищает: только измеряет. Один и тот же текст,
записанный на двух уровнях усиления, сравнивается командой с двумя файлами.

    python tools/level_report.py normal.wav quiet.wav
    python tools/level_report.py --json normal.wav > normal.json

Записи делает владелец любым удобным приложением; файл не изменяется.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import wave

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = os.path.join(ROOT, "app")
if APP not in sys.path:
    sys.path.insert(0, APP)

from audio_levels import analyze_pcm, compare_levels  # noqa: E402


def read_wav(path: str) -> tuple[np.ndarray, int]:
    """Прочитать PCM WAV как моно float32 в [-1, 1]; файл только читается."""
    with wave.open(path, "rb") as wav:
        channels = wav.getnchannels()
        width = wav.getsampwidth()
        rate = wav.getframerate()
        raw = wav.readframes(wav.getnframes())
    if width == 2:
        data = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
    elif width == 4:
        data = np.frombuffer(raw, dtype="<i4").astype(np.float32) / 2 ** 31
    elif width == 1:
        data = (np.frombuffer(raw, dtype=np.uint8).astype(np.float32)
                - 128.0) / 128.0
    else:
        raise ValueError(f"{path}: неподдерживаемая ширина сэмпла {width}")
    if channels > 1:
        data = data.reshape(-1, channels).mean(axis=1)
    return data.astype(np.float32), int(rate)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wav", nargs="+", help="один или два WAV-файла")
    parser.add_argument("--json", action="store_true", help="JSON вместо таблицы")
    args = parser.parse_args(argv)
    if len(args.wav) > 2:
        parser.error("не больше двух файлов: второй сравнивается с первым")
    reports = []
    for path in args.wav:
        pcm, rate = read_wav(path)
        reports.append({"file": os.path.basename(path),
                        "sample_rate": rate,
                        **analyze_pcm(pcm, rate)})
    payload = {"recordings": reports}
    if len(reports) == 2:
        payload["comparison"] = compare_levels(reports[0], reports[1])
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0
    for report in reports:
        print(f"{report['file']}: {report['duration_s']} с @ "
              f"{report['sample_rate']} Гц | RMS {report['rms_dbfs']} dBFS | "
              f"пик {report['peak_dbfs']} dBFS | клип "
              f"{report['clipping_ratio']:.3f} | шум "
              f"{report['noise_floor_dbfs']} dBFS | речь "
              f"{report['speech_dbfs']} dBFS | SNR {report['snr_db']} дБ")
    if "comparison" in payload:
        cmp = payload["comparison"]
        print(f"разница: RMS {cmp['rms_delta_db']:+} дБ, пик "
              f"{cmp['peak_delta_db']:+} дБ, SNR {cmp['snr_delta_db']:+} дБ, "
              f"клип {cmp['clipping_delta']:+}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
