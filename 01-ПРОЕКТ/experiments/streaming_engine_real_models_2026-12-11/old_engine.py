"""Driver for the real old engine process (JSON-lines IPC v3).

Starts ``tools/live_translate.py`` exactly as the GUI does - same interpreter
(engine venv), same reference, same commands - but with logs and derived TTS
reference files redirected to B:. The engine process is the old control plane:
one queue, one scheduler, one TTS gate. No emulation.

Commands used: ``load``, ``translate`` (RU->ES outgoing), ``peer`` (ES->RU ASR
+ MT incoming), ``incoming_speak`` (incoming TTS), ``cancel``, ``quit``.
"""

from __future__ import annotations

import base64
import json
import os
import queue
import subprocess
import threading
import time

from real_models import ENGINE_PYTHON, LIVE_TRANSLATE, PROJECT, WORK_DIR


class OldEngineProcess:
    def __init__(self, reference: str, log_dir: str,
                 tts_engine: str = "zonos3-mini", tag: str = "old") -> None:
        os.makedirs(log_dir, exist_ok=True)
        self.tag = tag
        self.log_path = os.path.join(log_dir, f"{tag}_engine_stderr.log")
        env = os.environ.copy()
        env["PYTHONIOENCODING"] = "utf-8"
        env["AURALOOM_LOG_DIR"] = log_dir
        env["AURALOOM_TTS_ENGINE"] = tts_engine
        # Policy lookups only; the sandbox keeps any write off user data.
        env["AURALOOM_WORKSPACE"] = os.path.join(OUT_SANDBOX, "workspace")
        env.setdefault("HF_HUB_OFFLINE", "1")
        self._stderr = open(self.log_path, "w", encoding="utf-8")
        self.proc = subprocess.Popen(
            [ENGINE_PYTHON, LIVE_TRANSLATE, f"--reference={reference}"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=self._stderr, cwd=PROJECT, env=env, text=True,
            encoding="utf-8", errors="replace", bufsize=1)
        self._lines: "queue.Queue[dict]" = queue.Queue()
        self._pending: list[dict] = []
        self._reader = threading.Thread(target=self._read_loop, daemon=True)
        self._reader.start()

    # ---------- plumbing ----------
    def _read_loop(self) -> None:
        for line in self.proc.stdout:
            line = line.strip()
            if not line:
                continue
            try:
                self._lines.put(json.loads(line))
            except Exception:  # noqa: BLE001
                continue
        self._lines.put({"event": "_eof"})

    def send(self, message: dict) -> None:
        if self.proc.poll() is not None:
            raise RuntimeError(f"old engine exited: {self.proc.returncode}")
        self.proc.stdin.write(json.dumps(message, ensure_ascii=False) + "\n")
        self.proc.stdin.flush()

    def _next(self, timeout: float) -> dict | None:
        try:
            event = self._lines.get(timeout=max(0.0, timeout))
        except queue.Empty:
            return None
        self._pending.append(event)
        return event

    def collect(self, predicate, timeout: float,
                label: str = "") -> list[dict]:
        """Collect events until ``predicate(event)`` is true (or timeout)."""
        collected: list[dict] = []
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            event = self._next(min(0.5, deadline - time.monotonic()))
            if event is None:
                continue
            collected.append(event)
            if event.get("event") == "_eof":
                raise RuntimeError(
                    f"old engine stdout EOF while waiting {label}")
            if predicate(event):
                return collected
        raise TimeoutError(f"old engine timeout waiting {label} "
                           f"({timeout:.0f}s)")

    def wait_event(self, name: str, timeout: float, **fields) -> dict:
        def match(event: dict) -> bool:
            if event.get("event") != name:
                return False
            return all(event.get(key) == value
                       for key, value in fields.items())

        events = self.collect(match, timeout, label=name)
        return events[-1]

    # ---------- product commands ----------
    def load(self, timeout: float = 900.0) -> dict:
        self.send({"cmd": "load"})
        return self.wait_event("ready", timeout)

    def translate(self, pcm: bytes, sr: int, seq: int,
                  timeout: float = 600.0) -> dict:
        self.send({"cmd": "translate", "seq": seq, "sr": sr,
                   "op_id": f"old-out-{seq}",
                   "pcm": base64.b64encode(pcm).decode("ascii")})
        events = self.collect(
            lambda e: e.get("event") == "done" and e.get("seq") == seq,
            timeout, label=f"translate done seq={seq}")
        return _summarize(events, seq)

    def peer(self, pcm: bytes, sr: int, seq: int,
             timeout: float = 600.0) -> dict:
        self.send({"cmd": "peer", "sr": sr, "last": True,
                   "pcm": base64.b64encode(pcm).decode("ascii")})
        events = self.collect(
            lambda e: e.get("event") == "peer_text",
            timeout, label=f"peer_text seq={seq}")
        peer = events[-1]
        return {"peer_text": peer, "events": _compact(events)}

    def incoming_speak(self, text: str, seq: int,
                       timeout: float = 600.0) -> dict:
        self.send({"cmd": "incoming_speak", "text": text, "seq": seq,
                   "lang": "ru"})
        events = self.collect(
            lambda e: e.get("event") == "incoming_done" and
            e.get("seq") == seq, timeout,
            label=f"incoming_done seq={seq}")
        pcm = b"".join(base64.b64decode(e["pcm"])
                       for e in events if e.get("event") == "incoming_chunk")
        return {"done": events[-1], "pcm_bytes": len(pcm), "pcm": pcm,
                "chunks": sum(1 for e in events
                              if e.get("event") == "incoming_chunk"),
                "events": _compact(events)}

    def cancel(self, seq: int, timeout: float = 60.0) -> dict:
        self.send({"cmd": "cancel", "seq": seq, "reason": "stopped"})
        event = self.wait_event("cancel_receipt", timeout)
        return event

    def close(self, timeout: float = 30.0) -> None:
        try:
            self.send({"cmd": "quit"})
        except Exception:  # noqa: BLE001
            pass
        try:
            self.proc.wait(timeout)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait(10)
        self._stderr.close()


def _compact(events: list[dict]) -> list[dict]:
    return [{k: v for k, v in event.items() if k != "pcm"}
            for event in events]


def _summarize(events: list[dict], seq: int) -> dict:
    text = next((e for e in events if e.get("event") == "text"), {})
    metrics = [e for e in events if e.get("event") == "metrics"]
    timing = [e for e in events if e.get("event") == "phrase_timing"]
    chunks = [e for e in events if e.get("event") == "chunk"]
    done = next((e for e in events if e.get("event") == "done"
                 and e.get("seq") == seq), {})
    pcm = b"".join(base64.b64decode(e["pcm"]) for e in chunks)
    out_tts = next((m for m in metrics if m.get("dir") == "out_tts"), {})
    return {
        "asr_text": text.get("ru", ""),
        "mt_text": text.get("es", ""),
        "asr_ms": text.get("asr_ms"),
        "mt_ms": text.get("tr_ms"),
        "tts_first_ms": out_tts.get("tts_first_ms"),
        "done_ms": done.get("ms"),
        "chunks": len(chunks),
        "audio_frames": len(pcm) // 2,
        "int16": pcm,
        "phrase_timing": timing[-1] if timing else {},
        "events": _compact(events),
    }


OUT_SANDBOX = os.path.join(WORK_DIR, "sandbox")

__all__ = ["OldEngineProcess", "OUT_SANDBOX"]
