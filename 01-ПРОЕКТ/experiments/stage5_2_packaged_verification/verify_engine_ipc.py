"""Packaged-engine IPC verification for Stage 5.2 (R-03 / memory).

Drives the real engine process the way the packaged app does:
the engine python shipped next to Auraloom.exe runs the *built*
``_internal/tools/live_translate.py`` over JSON-lines IPC.

Checks (each gets PASS / FAIL / BLOCKED / UNVERIFIED in the summary):
  boot (IPC v3), ping, M3 scheduler, model load, TTS status,
  model unload + reload, outgoing translate, incoming speech,
  simultaneous outgoing+incoming, stop + restart, clean shutdown.

Run with the engine python (it needs numpy/soundfile):

  python verify_engine_ipc.py --engine-python <engine>\\python\\python.exe \\
      --script <build>\\_internal\\tools\\live_translate.py \\
      --reference <wav> --pcm-wav <wav> --workspace <dir> \\
      --out <summary.json> --event-log <events.jsonl>
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import subprocess
import sys
import threading
import time

SR_ASR = 16000


class Engine:
    def __init__(self, argv: list[str], env: dict, cwd: str):
        self.proc = subprocess.Popen(
            argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, text=True, encoding="utf-8",
            errors="replace", bufsize=1, env=env, cwd=cwd)
        self.events: list[dict] = []
        self.stderr: list[str] = []
        self._cv = threading.Condition()
        self._event_log = None
        threading.Thread(target=self._read_stdout, daemon=True).start()
        threading.Thread(target=self._read_stderr, daemon=True).start()

    def attach_log(self, path: str) -> None:
        self._event_log = open(path, "w", encoding="utf-8")

    def _read_stdout(self) -> None:
        for line in self.proc.stdout:
            line = line.strip()
            if not line:
                continue
            try:
                event = json.loads(line)
            except Exception:
                event = {"event": "non_json", "line": line}
            with self._cv:
                self.events.append(event)
                if self._event_log is not None:
                    self._event_log.write(json.dumps(event, ensure_ascii=False) + "\n")
                    self._event_log.flush()
                self._cv.notify_all()

    def _read_stderr(self) -> None:
        for line in self.proc.stderr:
            self.stderr.append(line.rstrip())
            if len(self.stderr) > 200:
                del self.stderr[:100]

    def send(self, payload: dict) -> None:
        self.proc.stdin.write(json.dumps(payload, ensure_ascii=False) + "\n")
        self.proc.stdin.flush()

    def mark(self) -> int:
        with self._cv:
            return len(self.events)

    def wait(self, pred, timeout: float, start: int = 0):
        deadline = time.monotonic() + timeout
        with self._cv:
            i = start
            while True:
                while i < len(self.events):
                    event = self.events[i]
                    i += 1
                    if pred(event):
                        return event
                left = deadline - time.monotonic()
                if left <= 0 or self.proc.poll() is not None and i >= len(self.events):
                    return None
                self._cv.wait(min(left, 1.0))

    def events_since(self, start: int) -> list[dict]:
        with self._cv:
            return list(self.events[start:])


def load_pcm(path: str) -> tuple[bytes, int]:
    import numpy as np
    import soundfile as sf

    data, sr = sf.read(path, dtype="float32", always_2d=True)
    mono = data.mean(axis=1)
    if sr != SR_ASR:
        n = int(round(len(mono) * SR_ASR / sr))
        mono = np.interp(np.linspace(0, len(mono) - 1, n),
                         np.arange(len(mono)), mono).astype(np.float32)
    pcm = (np.clip(mono, -1.0, 1.0) * 32767).astype("<i2").tobytes()
    return pcm, SR_ASR


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--engine-python", required=True)
    ap.add_argument("--script", required=True)
    ap.add_argument("--reference", required=True)
    ap.add_argument("--pcm-wav", required=True)
    ap.add_argument("--workspace", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--event-log", required=True)
    ap.add_argument("--load-timeout", type=float, default=1200)
    ap.add_argument("--step-timeout", type=float, default=300)
    args = ap.parse_args()

    os.makedirs(args.workspace, exist_ok=True)
    log_dir = os.path.join(args.workspace, "logs")
    os.makedirs(log_dir, exist_ok=True)

    env = os.environ.copy()
    env.update({
        "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1",
        "PYTHONUNBUFFERED": "1", "PYTHONDONTWRITEBYTECODE": "1",
        "AURALOOM_WORKSPACE": args.workspace,
        "AURALOOM_LOG_DIR": log_dir,
        # Never download: use the already-cached models only.
        "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1",
    })
    engine_root = os.path.dirname(os.path.dirname(os.path.abspath(args.engine_python)))
    site = os.path.join(engine_root, "Lib", "site-packages")
    old = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = site + (os.pathsep + old if old else "")

    results: dict[str, str] = {}
    notes: dict[str, str] = {}

    def set_result(item: str, status: str, note: str = "") -> None:
        results[item] = status
        if note:
            notes[item] = note
        print(f"[{status}] {item}: {note}", flush=True)

    eng = Engine([args.engine_python, args.script,
                  f"--reference={args.reference}"],
                 env, os.path.dirname(args.script))
    eng.attach_log(args.event_log)
    summary = {"engine_python": args.engine_python, "script": args.script,
               "reference": args.reference, "workspace": args.workspace}
    try:
        # 1. boot / IPC v3
        boot = eng.wait(lambda e: e.get("event") == "boot", 180)
        if boot and boot.get("protocol") == 3:
            set_result("engine_start_ipc_v3", "PASS",
                       f"boot protocol={boot.get('protocol')} pid={boot.get('pid')}")
        else:
            set_result("engine_start_ipc_v3", "FAIL",
                       f"boot={boot} stderr={eng.stderr[-5:]}")
            raise SystemExit(1)

        # 2. ping
        mark = eng.mark()
        eng.send({"cmd": "ping", "id": "v-ping", "ts": time.time()})
        pong = eng.wait(lambda e: e.get("event") == "pong", 60, mark)
        set_result("ping", "PASS" if pong and pong.get("protocol") == 3 else "FAIL",
                   f"pong protocol={pong.get('protocol') if pong else None}")

        # 3. M3 scheduler present in the IPC loop
        mark = eng.mark()
        eng.send({"cmd": "status", "id": "v-status"})
        st = eng.wait(lambda e: e.get("event") == "status", 60, mark)
        sched = (st or {}).get("scheduler")
        set_result("m3_scheduler", "PASS" if isinstance(sched, dict) else "FAIL",
                   f"scheduler={sched}")

        # 4. model load
        mark = eng.mark()
        eng.send({"cmd": "load", "id": "v-load"})
        ready = eng.wait(lambda e: e.get("event") in ("ready", "models_missing"),
                         args.load_timeout, mark)
        if ready and ready.get("event") == "ready":
            set_result("model_load", "PASS", f"ready load_ms={ready.get('load_ms')}")
        else:
            set_result("model_load", "BLOCKED" if ready else "FAIL",
                       f"event={ready} stderr={eng.stderr[-5:]}")
            raise SystemExit(1)

        # 5. TTS status
        mark = eng.mark()
        eng.send({"cmd": "tts_status", "id": "v-tts"})
        tts = eng.wait(lambda e: e.get("event") == "tts_state", 60, mark)
        set_result("tts_status", "PASS" if tts else "FAIL",
                   f"engine={tts.get('engine') if tts else None} "
                   f"state={tts.get('state') if tts else None}")

        # 6. model unload + reload
        mark = eng.mark()
        eng.send({"cmd": "unload", "id": "v-unload"})
        unloaded = eng.wait(lambda e: e.get("event") == "unloaded", args.step_timeout, mark)
        mark = eng.mark()
        eng.send({"cmd": "load", "id": "v-reload"})
        ready2 = eng.wait(lambda e: e.get("event") in ("ready", "models_missing"),
                          args.load_timeout, mark)
        ok = (unloaded is not None and ready2 is not None
              and ready2.get("event") == "ready")
        set_result("model_unload_reload", "PASS" if ok else "FAIL",
                   f"unloaded={unloaded is not None} reload={ready2}")

        # 7. outgoing translate (ASR -> MT -> TTS) through the M3 scheduler
        pcm, sr = load_pcm(args.pcm_wav)
        mark = eng.mark()
        eng.send({"cmd": "translate", "id": "v-out", "seq": 200,
                  "pcm": base64.b64encode(pcm).decode("ascii"), "sr": sr,
                  "floor": 0.0, "op_id": "verify-out"})
        accepted = eng.wait(lambda e: e.get("event") in ("cmd_accepted", "busy"),
                            60, mark)
        done = eng.wait(lambda e: (e.get("event") == "done" and e.get("seq") == 200)
                        or (e.get("event") == "operation_error" and e.get("seq") == 200),
                        args.step_timeout, mark)
        out_ok = (accepted is not None and accepted.get("event") == "cmd_accepted"
                  and done is not None and done.get("event") == "done"
                  and not done.get("failed"))
        set_result("outgoing", "PASS" if out_ok else "FAIL",
                   f"accepted={accepted} done={done}")
        outgoing_events = eng.events_since(mark)

        # 8. incoming speech (text -> TTS -> headphones)
        mark = eng.mark()
        eng.send({"cmd": "incoming_speak", "id": "v-in", "seq": 101,
                  "text": "Hola, amigo, \u00bfc\u00f3mo est\u00e1s?"})
        incoming = eng.wait(lambda e: (e.get("event") in
                                       ("incoming_done", "error", "operation_error")
                                       and e.get("seq") in (101, None)),
                            args.step_timeout, mark)
        set_result("incoming",
                   "PASS" if incoming and incoming.get("event") == "incoming_done"
                   else "FAIL", f"event={incoming}")

        # 9. simultaneous outgoing + incoming
        mark = eng.mark()
        eng.send({"cmd": "translate", "id": "v-sim-out", "seq": 300,
                  "pcm": base64.b64encode(pcm).decode("ascii"), "sr": sr,
                  "floor": 0.0, "op_id": "verify-sim"})
        eng.send({"cmd": "incoming_speak", "id": "v-sim-in", "seq": 301,
                  "text": "Un momento, por favor."})
        done_out = eng.wait(lambda e: (e.get("event") == "done" and e.get("seq") == 300)
                            or (e.get("event") == "operation_error" and e.get("seq") == 300),
                            args.step_timeout, mark)
        done_in = eng.wait(lambda e: (e.get("event") == "incoming_done"
                                      and e.get("seq") == 301),
                           args.step_timeout, mark)
        sim_ok = (done_out is not None and done_out.get("event") == "done"
                  and done_in is not None)
        set_result("simultaneous", "PASS" if sim_ok else "FAIL",
                   f"out={done_out} in={done_in}")

        # 10. stop while speaking, then restart
        mark = eng.mark()
        eng.send({"cmd": "speak", "id": "v-speak-1", "seq": 400,
                  "text": "Esta es una frase larga para detener la sintesis "
                          "en el medio del trabajo del motor."})
        acc = eng.wait(lambda e: e.get("event") == "cmd_accepted", 60, mark)
        eng.send({"cmd": "stop", "id": "v-stop"})
        receipt = eng.wait(lambda e: e.get("event") == "stop_receipt", 60, mark)
        mark = eng.mark()
        eng.send({"cmd": "speak", "id": "v-speak-2", "seq": 401,
                  "text": "Reinicio despues de detener."})
        acc2 = eng.wait(lambda e: e.get("event") == "cmd_accepted", 60, mark)
        done2 = eng.wait(lambda e: (e.get("event") == "done" and e.get("seq") == 401),
                         args.step_timeout, mark)
        restart_ok = (acc is not None and receipt is not None
                      and acc2 is not None and done2 is not None)
        set_result("stop_restart", "PASS" if restart_ok else "FAIL",
                   f"accepted={acc is not None} stop={receipt is not None} "
                   f"restart_accepted={acc2 is not None} restart_done={done2 is not None}")

        # 11. clean shutdown
        mark = eng.mark()
        eng.send({"cmd": "shutdown", "id": "v-shutdown"})
        sh = eng.wait(lambda e: e.get("event") == "shutdown_receipt", 60, mark)
        try:
            code = eng.proc.wait(timeout=120)
        except subprocess.TimeoutExpired:
            code = None
        set_result("clean_exit",
                   "PASS" if sh is not None and code == 0 else "FAIL",
                   f"shutdown_receipt={sh is not None} exit={code}")
        summary["outgoing_events"] = outgoing_events
    finally:
        if eng.proc.poll() is None:
            eng.proc.kill()
        summary["results"] = results
        summary["notes"] = notes
        summary["stderr_tail"] = eng.stderr[-40:]
        with open(args.out, "w", encoding="utf-8") as fh:
            json.dump(summary, fh, ensure_ascii=False, indent=2)
    return 0 if all(v == "PASS" for v in results.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
