"""Product host that makes the Streaming Engine serve Auraloom's live path.

This is the integration layer, not a parallel architecture:

* the two directions are the existing ``StreamingEngineCore`` sessions;
* ASR/MT/TTS are the *existing* ``Engine`` methods, wrapped as adapters - no
  second model stack and no second runtime;
* chunks are handed back to the existing IPC emitters (``_emit_chunk`` /
  ``_emit_incoming_chunk``), so the GUI keeps owning playback and the IPC v3
  protocol is unchanged;
* cancellation maps onto the existing ``cancel``/``stop`` commands;
* if the host cannot start, ``live_translate`` keeps the old engine
  (fallback) and reports why.

Honesty rules: TTS modes come from the backend's real capabilities; a
full-generation-only model never pretends to stream, and T6 is never called
T7. Telemetry records contain ids, counters and durations only.
"""

from __future__ import annotations

import threading
import time
import zlib

import numpy as np

from auraloom_stream.core.adapters import AdapterSet, AsrResult
from auraloom_stream.core.cancellation import CancelReason
from auraloom_stream.core.errors import RequestCancelled
from auraloom_stream.core.runtime import EngineConfig, StreamingEngineCore
from auraloom_stream.core.session import Direction
from auraloom_stream.core.types import AudioChunk, Sink, SynthParams

HOST_VERSION = "1.0.0"


def _pcm16_to_float(pcm_bytes: bytes) -> np.ndarray:
    if not pcm_bytes:
        return np.zeros(0, dtype=np.float32)
    data = np.frombuffer(pcm_bytes, dtype=np.int16).astype(np.float32)
    return np.clip(data / 32768.0, -1.0, 1.0)


class _ThreadContext:
    """Per-worker-thread phrase context shared by the adapters."""

    def __init__(self) -> None:
        self._local = threading.local()

    def set(self, **values) -> None:
        for key, value in values.items():
            setattr(self._local, key, value)

    def get(self, key, default=None):
        return getattr(self._local, key, default)


class _EngineAsr:
    """ASR adapter over the existing Engine.transcribe."""

    def __init__(self, engine, context: _ThreadContext) -> None:
        self.engine = engine
        self.context = context

    def transcribe(self, pcm, sample_rate, language, partial, token):
        token.raise_if_cancelled()
        if pcm.size == 0:
            return AsrResult(reason="empty_audio")
        pcm16 = (np.clip(pcm, -1.0, 1.0) * 32767).astype(np.int16)
        lock = self.engine.engine_lock
        if not self._acquire(lock, token):
            return AsrResult(reason="cancelled")
        try:
            text = self.engine.transcribe(pcm16.tobytes(), int(sample_rate),
                                         0.0)
        finally:
            lock.release()
        token.raise_if_cancelled()
        return AsrResult(text=str(text or ""), lang=str(language or ""),
                         reason="" if str(text or "").strip() else "empty_asr")

    @staticmethod
    def _acquire(lock, token, timeout: float = 30.0) -> bool:
        deadline = time.monotonic() + timeout
        while not lock.acquire(timeout=0.05):
            if token.is_set():
                return False
            if time.monotonic() >= deadline:
                return False
        return True


class _EngineMt:
    """MT adapter over the existing Engine translation methods."""

    def __init__(self, engine, context: _ThreadContext, on_text=None) -> None:
        self.engine = engine
        self.context = context
        self.on_text = on_text

    def translate(self, text, src, dst, context, token):
        token.raise_if_cancelled()
        if not str(text or "").strip():
            return ""
        if str(src) == str(dst):
            return text
        lock = self.engine.engine_lock
        if not _EngineAsr._acquire(lock, token):
            raise RequestCancelled(CancelReason.STOPPED)
        try:
            if (str(src) == str(self.engine.src_lang)
                    and str(dst) == str(self.engine.lang)):
                translated = self.engine.translate_text(text)
            else:
                translated = self.engine.translate_text_to(text, src, dst)
        finally:
            lock.release()
        token.raise_if_cancelled()
        self.context.set(ru_source=str(text), mt_text=str(translated or ""))
        if self.on_text is not None:
            self.on_text(str(src), str(dst), str(text), str(translated or ""))
        return str(translated or "")


class _EngineTts:
    """TTS adapter over the existing Engine._tts_stream."""

    def __init__(self, engine, context: _ThreadContext) -> None:
        self.engine = engine
        self.context = context

    def stream(self, text, lang, params, token):
        token.raise_if_cancelled()
        backend = getattr(self.engine, "tts_backend", None)
        if backend is None and getattr(self.engine, "tts", None) is None:
            raise RuntimeError("TTS is not loaded")
        sample_rate = int(getattr(backend, "sample_rate", 24000) or 24000)
        values = dict(getattr(params, "values", ()) or ())
        try:
            import torch
            seed = (zlib.crc32(str(text).encode("utf-8")) % 100000
                    + int(time.time() * 1000) % 7919)
            torch.manual_seed(seed)
            values.setdefault("seed", seed)
        except Exception:  # noqa: BLE001 - optional torch
            pass
        priority = (type(self.engine.lock).PRIO_OUT
                    if str(lang) == str(self.engine.lang)
                    else type(self.engine.lock).PRIO_IN)
        seq = 0
        with self.engine.lock.hold(priority, cancel=token):
            for part in self.engine._tts_stream(text, lang, values):
                token.raise_if_cancelled()
                pcm = np.asarray(part, dtype=np.float32).reshape(-1)
                if pcm.size == 0:
                    continue
                yield AudioChunk(pcm=pcm, sample_rate=sample_rate, seq=seq,
                                 seam=seq == 0, final=False, synth_ms=0)
                seq += 1


class StreamingHost:
    """Owns the integrated streaming runtime inside the engine process."""

    def __init__(self, engine, emit, log) -> None:
        self.engine = engine
        self.emit = emit
        self.log = log
        self.enabled = False
        self.error = ""
        self.started_ts = 0.0
        self._context = _ThreadContext()
        self._lock = threading.RLock()
        self._seq: dict[str, int] = {}
        self._op: dict[str, str] = {}
        self._first_chunk: dict[str, int] = {}
        self._request_started: dict[str, float] = {}
        self._pending_incoming: list[tuple[int, str, str]] = []
        self._core: StreamingEngineCore | None = None

    # ---------- lifecycle ----------
    def start(self) -> bool:
        try:
            adapters = AdapterSet(
                asr=_EngineAsr(self.engine, self._context),
                mt=_EngineMt(self.engine, self._context, self._on_text),
                tts=_EngineTts(self.engine, self._context))
            config = EngineConfig(
                outgoing_langs=(self.engine.src_lang, self.engine.lang),
                incoming_langs=(getattr(self.engine, "peer_lang_src", "es"),
                                self.engine.incoming_lang),
                outgoing_sinks=(Sink.CABLE,),
                incoming_sinks=(Sink.MONITOR,),
                sample_rate=48000)
            self._core = StreamingEngineCore(
                adapters, config, chunk_consumer=self._consume,
                request_observer=self._observe)
            self._core.start()
            self.enabled = True
            self.started_ts = time.time()
            self.log(f"[stream] integrated engine started (host {HOST_VERSION})")
            return True
        except Exception as exc:  # noqa: BLE001 - fallback is mandatory
            self.error = f"{type(exc).__name__}: {exc}"
            self.enabled = False
            self.log(f"[stream] cannot start, old engine stays: {self.error}")
            return False

    def stop(self) -> list[str]:
        self.enabled = False
        if self._core is None:
            return []
        stuck = self._core.stop(timeout=5.0)
        self._core = None
        return stuck

    # ---------- submissions ----------
    def submit_outgoing(self, pcm_bytes: bytes, sample_rate: int, seq: int,
                        op_id: str | None = None) -> bool:
        if not self.enabled or self._core is None:
            return False
        request_id = str(op_id or f"out-{seq}")
        pcm = _pcm16_to_float(pcm_bytes)
        with self._lock:
            self._seq[request_id] = int(seq)
            self._op[request_id] = request_id
            self._request_started[request_id] = time.time()
        segment = self._core.submit(Direction.OUTGOING, pcm, sample_rate,
                                    op_id=request_id, phrase=int(seq))
        if segment is None:
            self.log(f"[stream] outgoing #{seq} rejected (queue full)")
            self.emit({"event": "busy", "cmd": "translate", "seq": seq,
                       "reason": "stream_queue_full", "ts": time.time()})
        return segment is not None

    def submit_speak(self, text: str, seq: int, lang: str | None = None,
                     op_id: str | None = None) -> bool:
        """Soundboard phrase: text-only outgoing TTS request."""
        if not self.enabled or self._core is None:
            return False
        request_id = str(op_id or f"rep-{seq}")
        with self._lock:
            self._seq[request_id] = int(seq)
            self._op[request_id] = request_id
            self._request_started[request_id] = time.time()
        segment = self._core.submit_text(Direction.OUTGOING, text,
                                        op_id=request_id, phrase=int(seq))
        return segment is not None

    def submit_incoming(self, text: str, seq: int,
                        voice_profile: str | None = None,
                        lang: str | None = None,
                        op_id: str = "") -> bool:
        if not self.enabled or self._core is None:
            return False
        request_id = str(op_id or f"in-{seq}")
        with self._lock:
            self._seq[request_id] = int(seq)
            self._op[request_id] = request_id
            self._request_started[request_id] = time.time()
            self._pending_incoming.append((int(seq), str(text), request_id))
        segment = self._core.submit_text(Direction.INCOMING, text,
                                        op_id=request_id, phrase=int(seq))
        if segment is not None:
            self.emit({"event": "incoming_queued", "seq": int(seq),
                       "queue_depth": len(self._pending_incoming)})
        return segment is not None

    # ---------- chunk routing / terminal events ----------
    def _on_text(self, src: str, dst: str, source: str,
                 translated: str) -> None:
        """Outgoing text event, same shape the GUI already consumes."""
        if src != str(self.engine.src_lang) or dst != str(self.engine.lang):
            return
        try:
            self.emit({"event": "text", "ru": source, "es": translated,
                       "tone": "neutral", "partial": False,
                       "translated": 1, "total": 1, "asr_ms": 0, "tr_ms": 0,
                       "session": "", "error": ""})
        except Exception as exc:  # noqa: BLE001 - telemetry never kills
            self.log(f"[stream] text event failed: {exc}")

    def _consume(self, direction, request_id, chunk, token) -> bool:
        seq = self._seq.get(str(request_id), 0)
        started = self._request_started.get(str(request_id))
        if started is not None and str(request_id) not in self._first_chunk:
            self._first_chunk[str(request_id)] = int(
                (time.time() - started) * 1000)
            self.emit({"event": "metrics",
                       "dir": ("out_tts" if direction is Direction.OUTGOING
                               else "in_tts"),
                       "tts_first_ms": self._first_chunk[str(request_id)],
                       "seq": seq,
                       "dropped": getattr(self.engine, "dropped", 0),
                       "cancelled": getattr(self.engine, "cancelled", 0)})
        data = np.asarray(chunk.pcm, dtype=np.float32)
        try:
            if direction is Direction.OUTGOING:
                self.engine._emit_chunk(data, seq)
            else:
                self.engine._emit_incoming_chunk(data, seq)
            return True
        except Exception as exc:  # noqa: BLE001 - one phrase never kills
            self.log(f"[stream] emit failed: {type(exc).__name__}: {exc}")
            return False

    def _observe(self, direction, request_id, outcome, reason) -> None:
        request_id = str(request_id)
        seq = self._seq.get(request_id, 0)
        elapsed = 0
        started = self._request_started.pop(request_id, None)
        if started is not None:
            elapsed = int((time.time() - started) * 1000)
        self._first_chunk.pop(request_id, None)
        if direction is Direction.OUTGOING:
            event = {"event": "done", "seq": seq, "ms": elapsed}
            if outcome == "cancelled":
                event["cancelled"] = True
            elif outcome == "failed":
                event["failed"] = True
        else:
            event = {"event": "incoming_done", "seq": seq, "ms": elapsed}
            if outcome == "cancelled":
                event["cancelled"] = True
            with self._lock:
                self._pending_incoming = [
                    item for item in self._pending_incoming
                    if item[2] != request_id]
        try:
            self.emit(event)
            if self._core is not None:
                snapshot = self._core.metrics.snapshot()
                record = next(
                    (r for r in reversed(snapshot.get("records") or [])
                     if r.get("request_id") == request_id), None)
                if record is not None:
                    self.emit({"event": "stream_metrics",
                               "record": record,
                               "outcome": outcome,
                               "reason": reason})
        except Exception as exc:  # noqa: BLE001 - telemetry never kills
            self.log(f"[stream] terminal event failed: {exc}")

    # ---------- cancellation ----------
    def cancel_outgoing(self, seq: int | None = None,
                        op_id: str | None = None,
                        all_pending: bool = False,
                        reason: str = "cancel") -> int:
        if not self.enabled or self._core is None:
            return 0
        targets: list[str] = []
        with self._lock:
            for request_id, request_seq in self._seq.items():
                if all_pending or (seq is not None and request_seq == seq) \
                        or (op_id and request_id == op_id):
                    targets.append(request_id)
        count = 0
        for request_id in targets:
            if self._core.cancel(Direction.OUTGOING, request_id,
                                 _reason(reason)):
                count += 1
        return count

    def cancel_incoming(self, seq: int | None = None,
                        all_pending: bool = False,
                        reason: str = "cancel") -> list[int]:
        if not self.enabled or self._core is None:
            return []
        cancelled: list[int] = []
        resubmit: list[tuple[int, str, str]] = []
        with self._lock:
            for item in self._pending_incoming:
                item_seq, text, request_id = item
                if all_pending or (seq is not None and item_seq == seq):
                    cancelled.append(item_seq)
                    self._core.cancel(Direction.INCOMING, request_id,
                                      _reason(reason))
                else:
                    resubmit.append(item)
            self._pending_incoming = resubmit
        # Queued text segments that never started have no token yet: rebuild
        # the queue without them so a cancel really removes them.
        if cancelled and not all_pending:
            session = self._core.sessions[Direction.INCOMING]
            session.drain()
            for item_seq, text, request_id in resubmit:
                self._core.submit_text(Direction.INCOMING, text,
                                       op_id=request_id, phrase=item_seq)
        return cancelled

    # ---------- views ----------
    def snapshot(self) -> dict:
        data = {"enabled": self.enabled, "host_version": HOST_VERSION,
                "error": self.error, "started_ts": self.started_ts,
                "selected_tts": getattr(self.engine, "tts_engine", ""),
                "active_tts": (getattr(self.engine, "tts_engine", "")
                               if getattr(self.engine, "tts_state", "")
                               in ("READY", "ACTIVE") else ""),
                "tts_mode": getattr(self.engine, "tts_stream_mode", "full")}
        if self._core is not None:
            data["core"] = self._core.snapshot()
        return data


def _reason(reason: str) -> CancelReason:
    try:
        return CancelReason(str(reason))
    except ValueError:
        return CancelReason.STOPPED


__all__ = ["HOST_VERSION", "StreamingHost"]
