"""Фиксированный baseline исходящего пути: PCM -> ASR -> MT -> TTS.

Что измеряется на каждом прогоне:
  * `to_text`  — от отправки PCM до события `text` (ASR + перевод);
  * `to_chunk` — до первого аудиочанка перевода (включая синтез);
  * `to_done`  — до события `done` (полная фраза).

Микрофонный участок сюда не входит: запись проверяется отдельно
`tools/bench_live.py` (бюджет аудиоколбэка). Здесь фиксируется граница IPC
`translate_pcm` — именно она меняется при правках ASR/MT/TTS.

Запуск (движок должен быть установлен):
    python tools/bench_outgoing.py
    python tools/bench_outgoing.py --runs 5 --out out/outgoing.json

Фикстура `tools/fixtures/outgoing_ru.wav` синтезирована XTTS из
`voices/prompts/prompt_01.wav` (Apache-2.0/MIT), поэтому в репозитории нет
личных записей. Частота 16 кГц, моно, PCM16.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import statistics
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = os.path.join(ROOT, "app")
for p in (APP, os.path.join(ROOT, "tools")):
    if p not in sys.path:
        sys.path.insert(0, p)

import numpy as np  # noqa: E402

import live_client as lc  # noqa: E402
import studio_paths as sp  # noqa: E402


def _sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _settings() -> dict:
    path = os.path.join(sp.workspace(), "ui_settings.json")
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return {}


def _wait(pred, timeout: float, poll: float = 0.01) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if pred():
            return True
        time.sleep(poll)
    return pred()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--wav", default=os.path.join(
        ROOT, "tools", "fixtures", "outgoing_ru.wav"))
    ap.add_argument("--reference", default=os.path.join(
        ROOT, "voices", "prompts", "prompt_01.wav"))
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--tts", default="xtts",
                    help="TTS-движок baseline (по умолчанию xtts — "
                         "фиксированная конфигурация для сравнения)")
    ap.add_argument("--timeout", type=float, default=120.0)
    ap.add_argument("--out", default=os.path.join(
        ROOT, "Documentation", "INVESTIGATIONS", "OUTGOING_BASELINE.json"))
    args = ap.parse_args()

    import soundfile as sf

    audio, sr = sf.read(args.wav, dtype="float32", always_2d=False)
    if audio.ndim > 1:
        audio = audio.mean(axis=1)
    dur = len(audio) / float(sr)

    engine_python = sp.engine_python()
    if not engine_python:
        print("нет движка:", os.path.join(os.environ.get("LOCALAPPDATA", "%LOCALAPPDATA%"), "Auraloom", "engine"))
        return 2

    settings = _settings()
    marks: dict[str, float] = {}
    tts_info: dict[str, str] = {}

    def on_text(ru: str, es: str, tone: str = "",
                partial: bool = False, translated: int = 0,
                total: int = 0) -> None:
        if ru.strip():
            marks.setdefault("text", time.time())

    def on_event(kind: str, data) -> None:
        if kind == "chunk":
            marks.setdefault("chunk", time.time())
        elif kind == "done":
            marks.setdefault("done", time.time())
        elif kind == "tts_state":
            tts_info["state"] = data.get("state", "")
            tts_info["error"] = data.get("error", "")
        elif kind == "state" and data.get("error"):
            print(f"  [!] движок: {data['error']}")

    print("=== запуск движка ===")
    t0 = time.time()
    tr = lc.LiveTranslator(
        engine_python, os.path.join(ROOT, "tools", "live_translate.py"),
        args.reference, on_event=on_event, on_text=on_text)
    if not tr.start():
        print(f"движок не запустился: {tr.error}")
        return 2
    try:
        deadline = time.time() + 240
        while not tr.ready and time.time() < deadline:
            tr.poll()
            if tr.error:
                print(f"движок упал при загрузке: {tr.error}")
                return 2
            time.sleep(0.1)
        if not tr.ready:
            print(f"модели не загрузились за 240 с: {tr.error or 'таймаут'}")
            return 2
        # Явно фиксируем движок baseline: иначе замер зависит от последнего
        # выбора в ui_settings.json и несравним между прогонами.
        tr.send({"cmd": "set_tts", "id": args.tts})
        deadline = time.time() + 180
        while tts_info.get("state") != "READY" and time.time() < deadline:
            tr.poll()
            if tts_info.get("state") == "ERROR":
                print(f"TTS {args.tts} не загрузился: {tts_info.get('error')}")
                return 2
            time.sleep(0.1)
        if tts_info.get("state") != "READY":
            print(f"TTS {args.tts} не готов за 180 с")
            return 2
        print(f"  готов за {time.time() - t0:.1f} с; TTS={args.tts} "
              f"(в настройках {settings.get('tts_engine', '?')}), "
              f"src={settings.get('src_lang', '?')}, "
              f"target={settings.get('target_lang', '?')}")

        runs: list[dict] = []
        total = args.runs + 1  # первый прогон — прогрев, не входит в статистику
        for i in range(total):
            warm = i == 0
            marks.clear()
            while tr.busy:
                tr.poll()
                time.sleep(0.01)
            started = time.time()
            if not tr.translate_pcm(audio, sr, floor=0.0):
                print("  движок занят — прогон пропущен")
                continue
            def wait_mark(key: str, timeout: float) -> bool:
                deadline = time.time() + timeout
                while key not in marks and time.time() < deadline:
                    tr.poll()
                    time.sleep(0.01)
                return key in marks

            if not wait_mark("chunk", args.timeout):
                print(f"  прогон {i}: нет аудио за {args.timeout:.0f} с")
                continue
            wait_mark("done", 30.0)
            row = {
                "run": i,
                "warmup": warm,
                "to_text_ms": round((marks["text"] - started) * 1000, 1)
                if "text" in marks else None,
                "to_chunk_ms": round((marks["chunk"] - started) * 1000, 1),
                "to_done_ms": round((marks["done"] - started) * 1000, 1)
                if "done" in marks else None,
            }
            label = "прогрев" if warm else f"прогон {i}"
            print(f"  {label:<8} текст {row['to_text_ms']!s:>6} мс | "
                  f"первый звук {row['to_chunk_ms']:6.0f} мс | "
                  f"фраза {row['to_done_ms']!s:>6} мс")
            if not warm:
                runs.append(row)
            # дать движку завершить фразу и освободить очередь
            _wait(lambda: not tr.busy, 30.0)
            tr.poll()
            time.sleep(0.2)

        def stat(key: str) -> dict | None:
            vals = [r[key] for r in runs if r.get(key) is not None]
            if not vals:
                return None
            return {
                "median": round(statistics.median(vals), 1),
                "min": round(min(vals), 1),
                "max": round(max(vals), 1),
                "n": len(vals),
            }

        try:
            rev = subprocess.check_output(
                ["git", "-C", ROOT, "rev-parse", "--short", "HEAD"],
                text=True, stderr=subprocess.DEVNULL).strip()
        except Exception:
            rev = ""

        payload = {
            "schema": 1,
            "created_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "git_rev": rev,
            "engine_python": engine_python,
            "tts_engine": args.tts,
            "settings_tts_engine": settings.get("tts_engine", ""),
            "mode": settings.get("mode", ""),
            "src_lang": settings.get("src_lang", ""),
            "target_lang": settings.get("target_lang", ""),
            "fixture": {
                "path": os.path.relpath(args.wav, ROOT).replace("\\", "/"),
                "sha256": _sha256(args.wav),
                "sample_rate": sr,
                "seconds": round(dur, 3),
            },
            "runs": runs,
            "summary": {
                "to_text_ms": stat("to_text_ms"),
                "to_chunk_ms": stat("to_chunk_ms"),
                "to_done_ms": stat("to_done_ms"),
            },
            "note": "PCM подан на границе IPC; захват микрофона измеряется "
                    "отдельно tools/bench_live.py. Прогрев исключён.",
        }
        os.makedirs(os.path.dirname(args.out), exist_ok=True)
        with open(args.out, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
        print(f"\nbaseline: {os.path.relpath(args.out, ROOT)}")
        if payload["summary"]["to_chunk_ms"]:
            print("первый звук (медиана): "
                  f"{payload['summary']['to_chunk_ms']['median']:.0f} мс")
        return 0 if runs else 1
    finally:
        tr.stop()


if __name__ == "__main__":
    raise SystemExit(main())
