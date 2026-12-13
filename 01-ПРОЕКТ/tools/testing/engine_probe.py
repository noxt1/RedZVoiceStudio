"""Minimal Engine test with repository test data (no user recordings).

Starts the real Engine (``tools/live_translate.py``) through the real GUI
client (``app/live_client.LiveTranslator``) in an isolated workspace, asks for
the model report, sends a repository WAV fixture through the outgoing
ASR -> MT -> TTS path and records only technical evidence: event names,
stage statuses, durations, chunk counts and text *lengths*.  Recognised or
translated text is never written anywhere.

    python tools/testing/engine_probe.py --out <run dir> \
        --engine-python <engine python> --model-home <model store> \
        [--audio tools/fixtures/outgoing_ru.wav]

Test data: ``tools/fixtures/outgoing_ru.wav`` (speech fixture) and
``voices/prompts/prompt_01.wav`` (voice reference shipped with the app).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import wave

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))  # 01-ПРОЕКТ

SAFE_EVENT_KEYS = ("event", "stage", "status", "duration_ms", "asr_ms",
                  "mt_ms", "tts_ms", "total_ms", "first_ms", "seq",
                  "segments", "failed_segments", "partial", "translated",
                  "total", "queue", "dropped")
MODEL_KEYS = ("asr", "asr_current", "asr_selected", "mt", "tts",
              "tts_current", "tts_active", "tts_selected", "tts_state")


def load_wav(path: str):
    with wave.open(path, "rb") as fh:
        frames, rate, channels = fh.getnframes(), fh.getframerate(), fh.getnchannels()
        width = fh.getsampwidth()
        raw = fh.readframes(frames)
    if width != 2:
        raise SystemExit(f"fixture must be 16-bit PCM, got {width * 8}-bit")
    import array
    samples = array.array("h")
    samples.frombytes(raw)
    if channels > 1:
        samples = samples[::channels]
    peak = 32768.0
    pcm = [s / peak for s in samples]
    return pcm, rate


def safe_value(key, value):
    if key in SAFE_EVENT_KEYS:
        if isinstance(value, (int, float, bool)) or value is None:
            return value
        if isinstance(value, str):
            return value if len(value) <= 40 else value[:40] + "..."
    return None


def safe_event(msg: dict) -> dict:
    out = {key: safe_value(key, msg.get(key)) for key in SAFE_EVENT_KEYS
           if key in msg}
    if msg.get("event") == "text":
        # lengths only: the recognised speech never leaves the process
        out["ru_chars"] = len(str(msg.get("ru") or ""))
        out["es_chars"] = len(str(msg.get("es") or ""))
    if msg.get("event") == "chunk":
        out["pcm_bytes"] = len(str(msg.get("pcm") or ""))
    return out


def safe_models(msg: dict) -> dict:
    out = {}
    for key in MODEL_KEYS:
        if key not in msg:
            continue
        value = msg[key]
        if key == "asr":
            out[key] = [{"name": m.get("name"), "active": m.get("active")}
                        for m in value or []]
        elif key == "mt":
            out[key] = [{"pair": m.get("pair"),
                         "installed": m.get("installed")} for m in value or []]
        elif key == "tts":
            out[key] = [{"id": m.get("id"),
                         "installed": m.get("installed"),
                         "active": m.get("active"),
                         "license_blocked": m.get("license_blocked")}
                        for m in value or []]
        elif isinstance(value, (str, int, float, bool)):
            out[key] = value
    return out


class Recorder:
    def __init__(self) -> None:
        self.events: list[dict] = []
        self.models: dict = {}
        self.text_events = 0
        self.chunks = 0
        self.chunk_bytes = 0
        self.done = 0
        self.errors: list[str] = []
        self.stages: set[str] = set()

    def on_event(self, kind: str, data: dict) -> None:
        if kind == "models":
            self.models = safe_models(data)
            return
        if kind in ("operation_error", "error") or (
                kind == "state" and data.get("error")):
            self.errors.append(kind)
        if kind == "chunk":
            self.chunks += 1
            self.chunk_bytes += len(str(data.get("pcm") or ""))
        if kind == "done":
            self.done += 1
        if kind == "diag":
            stage = data.get("stage")
            if stage:
                self.stages.add(str(stage))
        self.events.append(safe_event(data) if "event" in data
                           else {"event": kind})

    def on_text(self, ru: str, es: str, tone: str = "", partial: bool = False,
                translated: int = 0, total: int = 0) -> None:
        self.text_events += 1
        self.events.append({"event": "text", "partial": bool(partial),
                            "translated": translated, "total": total,
                            "ru_chars": len(ru or ""), "es_chars": len(es or "")})


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", required=True)
    parser.add_argument("--profile-dir", default="")
    parser.add_argument("--engine-python", default="")
    parser.add_argument("--model-home", default="")
    parser.add_argument("--audio", default=os.path.join(
        ROOT, "tools", "fixtures", "outgoing_ru.wav"))
    parser.add_argument("--reference", default=os.path.join(
        ROOT, "voices", "prompts", "prompt_01.wav"))
    parser.add_argument("--script", default=os.path.join(
        ROOT, "tools", "live_translate.py"))
    parser.add_argument("--ready-timeout", type=float, default=300.0)
    parser.add_argument("--result-timeout", type=float, default=180.0)
    args = parser.parse_args(argv)

    out_dir = os.path.abspath(args.out)
    profile = os.path.abspath(args.profile_dir
                             or os.path.join(out_dir, "profile-engine"))
    workspace = os.path.join(profile, "Auraloom", "workspace")
    os.makedirs(workspace, exist_ok=True)
    if args.model_home:
        os.environ["AURALOOM_MODEL_HOME"] = os.path.abspath(args.model_home)
    os.environ["LOCALAPPDATA"] = profile
    os.environ.pop("AURALOOM_WORKSPACE", None)

    engine_python = args.engine_python or os.path.join(
        profile, "Auraloom", "engine", "Scripts", "python.exe")
    if not os.path.isfile(engine_python):
        print(f"[engine_probe] BLOCKED: engine python not found: {engine_python}")
        return 2

    app_dir = os.path.join(ROOT, "app")
    if app_dir not in sys.path:
        sys.path.insert(0, app_dir)
    from live_client import LiveTranslator  # noqa: E402

    reference = os.path.join(workspace, "reference.wav")
    if os.path.isfile(args.reference):
        with open(args.reference, "rb") as src, open(reference, "wb") as dst:
            dst.write(src.read())
    recorder = Recorder()
    translator = LiveTranslator(engine_python, args.script, reference,
                                on_event=recorder.on_event,
                                on_text=recorder.on_text)

    started = time.time()
    results = {"schema": 1, "tool": "tools/testing/engine_probe.py",
               "started": time.strftime("%Y-%m-%dT%H:%M:%S"),
               "engine_python": engine_python,
               "script": os.path.abspath(args.script),
               "audio_fixture": os.path.abspath(args.audio),
               "reference_asset": os.path.abspath(args.reference),
               "checks": {}}

    def check(cid, ok, detail, status=None):
        results["checks"][cid] = {
            "status": status or ("PASS" if ok else "FAIL"),
            "detail": detail}

    if not translator.start():
        check("engine.started", False, f"start failed: {translator.error}")
        _finish(out_dir, results, recorder)
        return 1
    check("engine.started", True, f"pid={translator.pid}")

    deadline = time.time() + args.ready_timeout
    while time.time() < deadline and not translator.ready:
        translator.poll()
        if translator.error:
            break
        time.sleep(0.05)
    check("engine.ready", translator.ready,
          f"ready={translator.ready} error={bool(translator.error)} "
          f"load_s={round(time.time() - started, 1)}")
    if not translator.ready:
        translator.stop()
        _finish(out_dir, results, recorder)
        return 1

    translator.send({"cmd": "models"})
    deadline = time.time() + 20
    while time.time() < deadline and not recorder.models:
        translator.poll()
        time.sleep(0.05)
    check("engine.models_reported", bool(recorder.models),
          f"asr={len(recorder.models.get('asr') or [])} "
          f"tts_state={recorder.models.get('tts_state')} "
          f"tts_active={recorder.models.get('tts_active')}")

    pcm, sr = load_wav(args.audio)
    translator.set_peer_lang("es")
    sent = translator.translate_pcm(pcm, sr)
    check("translate.sent", sent, f"samples={len(pcm)} sr={sr}")
    t0 = time.time()
    deadline = time.time() + args.result_timeout
    while time.time() < deadline and recorder.done == 0:
        translator.poll()
        if translator.error:
            break
        time.sleep(0.02)
    elapsed = round(time.time() - t0, 2)
    check("translate.done", recorder.done > 0,
          f"done={recorder.done} waited_s={elapsed}")
    check("pipeline.asr_ran", "ASR" in recorder.stages or recorder.text_events > 0,
          f"stages={sorted(recorder.stages)} text_events={recorder.text_events}")
    check("pipeline.mt_ran", "MT_INFERENCE" in recorder.stages,
          f"stages={sorted(recorder.stages)}")
    check("pipeline.tts_produced_audio", recorder.chunks > 0,
          f"chunks={recorder.chunks} pcm_bytes={recorder.chunk_bytes}")
    check("engine.no_error_events", not recorder.errors,
          f"errors={recorder.errors}")

    translator.stop()
    time.sleep(0.5)
    results["finished"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    results["duration_s"] = round(time.time() - started, 1)
    results["stages"] = sorted(recorder.stages)
    return _finish(out_dir, results, recorder)


def _finish(out_dir: str, results: dict, recorder: Recorder) -> int:
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "engine_events.jsonl"), "w",
              encoding="utf-8") as fh:
        for event in recorder.events:
            fh.write(json.dumps(event, ensure_ascii=False) + "\n")
    results["models"] = recorder.models
    results["counts"] = {"events": len(recorder.events),
                         "text_events": recorder.text_events,
                         "chunks": recorder.chunks,
                         "chunk_bytes": recorder.chunk_bytes,
                         "done": recorder.done,
                         "errors": recorder.errors}
    with open(os.path.join(out_dir, "engine_results.json"), "w",
              encoding="utf-8") as fh:
        json.dump(results, fh, ensure_ascii=False, indent=2)
    ok = all(c["status"] == "PASS" for c in results["checks"].values())
    print(f"[engine_probe] {'PASS' if ok else 'FAIL'}: "
          + ", ".join(f"{k}={v['status']}" for k, v in
                      results["checks"].items()))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
