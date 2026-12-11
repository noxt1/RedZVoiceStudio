"""Old Engine vs new Streaming Engine on identical real-model recordings.

Pipeline per item (both engines get the same source audio):

* RU->ES (outgoing): source WAV -> ASR(ru) -> MT(ru-es) -> Zonos TTS(es)
* ES->RU (incoming): source WAV -> ASR(es) -> MT(es-ru) -> Zonos TTS(ru)

Old side: the real ``tools/live_translate.py`` process over IPC v3
(``translate`` / ``peer`` + ``incoming_speak``). New side:
``StreamingEngineCore`` with real-model adapters, both sessions independent.

Measured: ASR WER/CER against the known source text, old-vs-new translation
text (exact + chrF), per-stage latency, lost/duplicated/reordered segments,
buffer-level playback stability, cancellation, routing invariants.

Run (engine venv, from 01-ПРОЕКТ):
    "%LOCALAPPDATA%\\Auraloom\\engine\\Scripts\\python.exe" ^
        experiments\\streaming_engine_real_models_2026-12-11\\run_validation.py
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import threading
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import corpus  # noqa: E402
import real_models as rm  # noqa: E402
from old_engine import OldEngineProcess  # noqa: E402


def _jsonable(value):
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    if isinstance(value, (np.floating, np.integer)):
        return value.item()
    return value


def _write(path: str, payload) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(_jsonable(payload), handle, ensure_ascii=False, indent=2)


def _save_int16(path: str, raw: bytes) -> str:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    rm.write_wav(path, rm.from_int16_bytes(raw), rm.SR_TTS)
    return path


def _save_audio(path: str, audio: np.ndarray, sr: int) -> str:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    rm.write_wav(path, audio, sr)
    return path


def ensure_reference() -> str:
    os.makedirs(rm.WORK_DIR, exist_ok=True)
    if not os.path.isfile(rm.REFERENCE):
        if not os.path.isfile(rm.USER_REFERENCE):
            raise SystemExit(f"reference not found: {rm.USER_REFERENCE}")
        import shutil

        shutil.copy2(rm.USER_REFERENCE, rm.REFERENCE)
    return rm.REFERENCE


def prepare_ru_audio(log) -> list[dict]:
    need = [item for item in corpus.RU_ITEMS if not os.path.isfile(os.path.join(
        rm.WORK_DIR, "ru_sources", f"{item['id']}.wav"))]
    if not need:
        return corpus.ru_items(None)
    models = rm.RealModels(asr=False, mt=False, tts=True, log=log)
    try:
        return corpus.ru_items(models)
    finally:
        models.close()


# ---------------------------------------------------------------------------
# Old engine
# ---------------------------------------------------------------------------


def run_old(ru_items, es_items, limit: int, log) -> dict:
    reference = ensure_reference()
    log_dir = os.path.join(rm.OUT_ROOT, "logs", "old")
    old = OldEngineProcess(reference, log_dir)
    result = {"engine": "old (tools/live_translate.py over IPC)",
              "ready": None, "outgoing": [], "incoming": []}
    try:
        ready = old.load()
        result["ready"] = ready
        log(f"[old] ready: {ready}")
        seq = 100
        for item in ru_items[:limit]:
            audio, sr = rm.read_wav(item["path"])
            seq += 1
            started = time.monotonic()
            run = old.translate(rm.to_int16_bytes(audio), sr, seq)
            run.update(id=item["id"], bucket=item["bucket"],
                       direction="ru-es", source_sr=sr,
                       wall_ms=int((time.monotonic() - started) * 1000),
                       ref_text=item["text"],
                       wer=rm.wer(item["text"], run["asr_text"]),
                       cer=rm.cer(item["text"], run["asr_text"]))
            raw = run.pop("int16", b"")
            if raw:
                run["audio_path"] = _save_int16(
                    os.path.join(rm.OUT_ROOT, "audio", "old",
                                 f"{item['id']}_out.wav"), raw)
            result["outgoing"].append(run)
            log(f"[old] out {item['id']}: WER {run['wer']:.3f} "
                f"asr {run['asr_ms']} mt {run['mt_ms']} "
                f"first {run['tts_first_ms']} done {run['done_ms']}")
        for item in es_items[:limit]:
            audio, sr = rm.read_wav(item["path"])
            seq += 1
            started = time.monotonic()
            peer = old.peer(rm.to_int16_bytes(audio), sr, seq)
            ru_text = peer["peer_text"].get("ru", "")
            tts = old.incoming_speak(ru_text, seq) if ru_text.strip() else {}
            asr_text = peer["peer_text"].get("src", "")
            raw_in = tts.pop("pcm", b"")
            audio_in = ""
            if raw_in:
                audio_in = _save_int16(
                    os.path.join(rm.OUT_ROOT, "audio", "old",
                                 f"{item['id']}_in.wav"), raw_in)
            result["incoming"].append({
                "id": item["id"], "bucket": item["bucket"],
                "direction": "es-ru", "source_sr": sr,
                "ref_text": item["text"], "asr_text": asr_text,
                "mt_text": ru_text,
                "wer": rm.wer(item["text"], asr_text),
                "cer": rm.cer(item["text"], asr_text),
                "tts": {k: tts.get(k) for k in ("chunks", "pcm_bytes")},
                "audio_path": audio_in,
                "done": tts.get("done"),
                "phrase_timing": next(
                    (e for e in tts.get("events", [])
                     if e.get("event") == "phrase_timing"), {}),
                "wall_ms": int((time.monotonic() - started) * 1000),
                "peer_events": peer["events"],
            })
            log(f"[old] in {item['id']}: WER "
                f"{result['incoming'][-1]['wer']:.3f} ru={ru_text!r}")
    finally:
        old.close()
    return result


# ---------------------------------------------------------------------------
# New engine
# ---------------------------------------------------------------------------


class PumpThread(threading.Thread):
    """Real-time stand-in for the device callback (T6, never T7)."""

    def __init__(self, engine, sample_rate: int, block: int = 1024) -> None:
        super().__init__(daemon=True, name="real-models-pump")
        self.engine = engine
        self.block = block
        self.period = block / float(sample_rate)
        self.stop_event = threading.Event()
        self.blocks = 0

    def run(self) -> None:
        deadline = time.monotonic()
        while not self.stop_event.is_set():
            self.engine.pump(self.block)
            self.blocks += 1
            deadline += self.period
            delay = deadline - time.monotonic()
            if delay > 0:
                time.sleep(delay)
            else:
                deadline = time.monotonic()


def _wait(predicate, timeout: float) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.02)
    return predicate()


def _record_marks(engine, request_id: str) -> dict:
    for record in engine.metrics.recent(seconds=3600):
        if record.request_id == request_id:
            marks = {int(k): round((v - record.ts(0)) * 1000.0, 1)
                     if record.ts(0) is not None else None
                     for k, v in record.marks.items()}
            return {"marks_ms_from_t0": marks,
                    "outcome": record.outcome,
                    "violations": record.violations,
                    "derived": record.derive()}
    return {}


def run_new(ru_items, es_items, limit: int, log,
            concurrent: bool = True) -> dict:
    from auraloom_stream.core.runtime import EngineConfig, StreamingEngineCore
    from auraloom_stream.core.session import Direction
    from auraloom_stream.core.types import Sink

    models = rm.RealModels(log=log)
    engine = StreamingEngineCore(
        rm.make_adapters(models),
        EngineConfig(sample_rate=rm.SR_TTS, queue_capacity=8))
    result = {"engine": "new (auraloom_stream StreamingEngineCore)",
              "concurrent": concurrent,
              "load_times": models.load_times,
              "pairs": [], "routing": {"violations": []},
              "buffers": {}, "stats": {}, "metrics": {}}
    engine.start()
    pump = PumpThread(engine, rm.SR_TTS)
    pump.start()
    violations = result["routing"]["violations"]

    def sample_routing(index: int) -> None:
        if (engine.sessions[Direction.OUTGOING].busy
                and engine.mic_to_cable_allowed()):
            violations.append({"at": "mic_gate_open_while_outgoing_busy",
                               "pair": index})
        cable = engine.cable_request_ids()
        monitor = engine.playback.buffer(Sink.MONITOR).request_ids()
        if any(not rid.startswith("out-") for rid in cable):
            violations.append({"at": "non_outgoing_id_in_cable",
                               "ids": list(cable)})
        if set(cable) & set(monitor):
            violations.append({"at": "direction_ids_mixed",
                               "ids": list(set(cable) & set(monitor))})
        if any(rid.startswith("in-") for rid in cable):
            violations.append({"at": "incoming_in_cable", "ids": list(cable)})

    try:
        for index in range(min(limit, len(ru_items), len(es_items))):
            ru_item, es_item = ru_items[index], es_items[index]
            ru_audio, ru_sr = rm.read_wav(ru_item["path"])
            es_audio, es_sr = rm.read_wav(es_item["path"])
            out_before = engine.sessions[Direction.OUTGOING].stats.processed
            in_before = engine.sessions[Direction.INCOMING].stats.processed
            tts_before = {lang: models.calls.count(f"tts:{lang}")
                          for lang in ("es", "ru")}
            started = time.monotonic()
            engine.submit(Direction.OUTGOING, ru_audio, ru_sr)
            if concurrent:
                engine.submit(Direction.INCOMING, es_audio, es_sr)
            while not (engine.sessions[Direction.OUTGOING].stats.processed
                       > out_before):
                sample_routing(index)
                if time.monotonic() - started > 600:
                    raise TimeoutError("new engine outgoing timeout")
                time.sleep(0.02)
            if not concurrent:
                engine.submit(Direction.INCOMING, es_audio, es_sr)
            while not (engine.sessions[Direction.INCOMING].stats.processed
                       > in_before):
                sample_routing(index)
                if time.monotonic() - started > 600:
                    raise TimeoutError("new engine incoming timeout")
                time.sleep(0.02)
            wall_ms = int((time.monotonic() - started) * 1000)
            out_stats = engine.sessions[Direction.OUTGOING].stats
            in_stats = engine.sessions[Direction.INCOMING].stats
            out_asr = models.calls.last("asr:ru")
            out_mt = models.calls.last("mt:ru-es")
            out_tts = models.calls.last("tts:es")
            in_asr = models.calls.last("asr:es")
            in_mt = models.calls.last("mt:es-ru")
            in_tts = models.calls.last("tts:ru")
            pair = {
                "index": index, "ru_id": ru_item["id"],
                "es_id": es_item["id"], "wall_ms": wall_ms,
                "outgoing": {
                    "ref_text": ru_item["text"],
                    "asr_text": out_asr.get("text", ""),
                    "mt_text": out_mt.get("text", ""),
                    "wer": rm.wer(ru_item["text"], out_asr.get("text", "")),
                    "cer": rm.cer(ru_item["text"], out_asr.get("text", "")),
                    "asr_ms": out_asr.get("ms"),
                    "mt_ms": out_mt.get("ms"),
                    "tts_first_ms": out_tts.get("first_ms"),
                    "tts_total_ms": out_tts.get("total_ms"),
                    "tts_chunks": out_tts.get("chunks"),
                    "session_latency_ms": out_stats.latency_ms_last,
                    "metrics": _record_marks(
                        engine, f"out-1-s{index + 1}"),
                },
                "incoming": {
                    "ref_text": es_item["text"],
                    "asr_text": in_asr.get("text", ""),
                    "mt_text": in_mt.get("text", ""),
                    "wer": rm.wer(es_item["text"], in_asr.get("text", "")),
                    "cer": rm.cer(es_item["text"], in_asr.get("text", "")),
                    "asr_ms": in_asr.get("ms"),
                    "mt_ms": in_mt.get("ms"),
                    "tts_first_ms": in_tts.get("first_ms"),
                    "tts_total_ms": in_tts.get("total_ms"),
                    "tts_chunks": in_tts.get("chunks"),
                    "session_latency_ms": in_stats.latency_ms_last,
                    "metrics": _record_marks(
                        engine, f"in-1-s{index + 1}"),
                },
            }
            for lang, key in (("es", "outgoing"), ("ru", "incoming")):
                if models.calls.count(f"tts:{lang}") > tts_before[lang]:
                    audio = models.last_audio.get(lang)
                    if audio is not None and audio.size:
                        name = (f"{ru_item['id']}_out.wav" if lang == "es"
                                else f"{es_item['id']}_in.wav")
                        pair[key]["audio_path"] = _save_audio(
                            os.path.join(rm.OUT_ROOT, "audio",
                                         "new" if concurrent
                                         else "new_serial", name),
                            audio, rm.SR_TTS)
            result["pairs"].append(pair)
            log(f"[new] {ru_item['id']}/{es_item['id']}: "
                f"out WER {pair['outgoing']['wer']:.3f} "
                f"in WER {pair['incoming']['wer']:.3f} wall {wall_ms} ms")
        # Drain: let every queued chunk play out through the pump.
        _wait(lambda: all(s.queue_depth == 0 and s.active_requests == 0
                          for s in engine.sessions.values()), 120)
        _wait(lambda: all(engine.playback.buffer(sink).pending_ms() <= 0
                          for sink in Sink), 120)
        result["buffers"] = {sink.value: engine.playback.buffer(
            sink).snapshot() for sink in Sink}
        result["stats"] = {d.value: engine.sessions[d].stats.as_dict()
                           for d in Direction}
        result["metrics"] = engine.metrics.snapshot()
        result["pump_blocks"] = pump.blocks
    finally:
        pump.stop_event.set()
        pump.join(2)
        stuck = engine.stop()
        result["stuck_threads"] = stuck
        models.close()
    return result


# ---------------------------------------------------------------------------
# Cancellation (new engine, real models)
# ---------------------------------------------------------------------------


def run_cancellation(ru_items, es_items, log) -> dict:
    from auraloom_stream.core.runtime import EngineConfig, StreamingEngineCore
    from auraloom_stream.core.session import Direction
    from auraloom_stream.core.types import Sink

    models = rm.RealModels(asr=True, mt=True, tts=True, log=log)
    engine = StreamingEngineCore(rm.make_adapters(models),
                                 EngineConfig(sample_rate=rm.SR_TTS))
    engine.start()
    pump = PumpThread(engine, rm.SR_TTS)
    pump.start()
    result = {"probes": {}}
    try:
        long_ru = max(ru_items, key=lambda item: item["duration_s"])
        ru_audio, ru_sr = rm.read_wav(long_ru["path"])
        es_audio, es_sr = rm.read_wav(es_items[0]["path"])
        out = engine.sessions[Direction.OUTGOING]
        inc = engine.sessions[Direction.INCOMING]

        # A: cancel while the segment is still queued (before the worker).
        in_before = inc.stats.processed
        engine.submit(Direction.OUTGOING, ru_audio, ru_sr)
        engine.submit(Direction.INCOMING, es_audio, es_sr)
        discarded = engine.cancel(Direction.OUTGOING)
        token_a = out.cancellation.session.is_set()
        incoming_a = _wait(lambda: inc.stats.processed > in_before, 300)
        result["probes"]["queued_cancel"] = {
            "discarded": discarded, "session_token_set": token_a,
            "incoming_completed": incoming_a,
            "outgoing_stats": out.stats.as_dict()}
        out.reset()

        # B: cancel after ASR finished, before synthesis.
        in_before = inc.stats.processed
        engine.submit(Direction.OUTGOING, ru_audio, ru_sr)
        engine.submit(Direction.INCOMING, es_audio, es_sr)
        asr_seen = _wait(lambda: out.stats.asr_ms_last > 0, 120)
        engine.cancel(Direction.OUTGOING)
        incoming_b = _wait(lambda: inc.stats.processed > in_before, 300)
        _wait(lambda: out.active_requests == 0, 180)
        result["probes"]["after_asr_cancel"] = {
            "asr_seen": asr_seen,
            "session_token_set": out.cancellation.session.is_set(),
            "cancelled": out.stats.cancelled,
            "incoming_completed": incoming_b,
            "outgoing_stats": out.stats.as_dict()}
        out.reset()

        # C: cancel after the first TTS chunk (observed, not a gate).
        engine.submit(Direction.OUTGOING, ru_audio, ru_sr)
        first_chunk = _wait(lambda: out.stats.tts_chunks >= 1, 240)
        engine.cancel(Direction.OUTGOING)
        _wait(lambda: out.active_requests == 0, 240)
        result["probes"]["mid_tts_cancel"] = {
            "first_chunk_seen": first_chunk,
            "session_token_set": out.cancellation.session.is_set(),
            "cancelled": out.stats.cancelled,
            "tts_chunks": out.stats.tts_chunks,
            "cable_pending_ms": round(engine.playback.buffer(
                Sink.CABLE).pending_ms(), 1),
            "outgoing_stats": out.stats.as_dict(),
            "note": "observed only: Zonos generates a whole clause before "
                    "yielding, so a cancel cannot interrupt the running "
                    "clause"}
        result["pass"] = bool(
            result["probes"]["queued_cancel"]["incoming_completed"]
            and result["probes"]["after_asr_cancel"]["cancelled"] >= 1
            and result["probes"]["after_asr_cancel"]["incoming_completed"])
        log(f"[new] cancel probes: "
            f"{json.dumps({k: {kk: vv for kk, vv in v.items()
                               if kk != 'outgoing_stats'}
                           for k, v in result['probes'].items()})}")
    finally:
        pump.stop_event.set()
        pump.join(2)
        engine.stop()
        models.close()
    return result


# ---------------------------------------------------------------------------
# Comparison
# ---------------------------------------------------------------------------


def _median(values):
    values = [v for v in values if isinstance(v, (int, float))]
    return round(statistics.median(values), 1) if values else None


def _old_tts_first(row: dict):
    """TTS-only first chunk of the old engine; its metrics timer starts at
    process_outgoing (ASR + MT included), phrase_timing.first_ms does not."""
    timing = row.get("phrase_timing") or {}
    if isinstance(timing.get("first_ms"), (int, float)):
        return timing["first_ms"]
    first = row.get("tts_first_ms")
    if not isinstance(first, (int, float)):
        return None
    return max(0, first - (row.get("asr_ms") or 0)
               - (row.get("mt_ms") or 0))


def compare(old: dict | None, new: dict | None) -> dict:
    if not old or not new:
        return {}
    comparison: dict = {}
    old_out = {row["id"]: row for row in old["outgoing"]}
    new_out = {pair["ru_id"]: pair["outgoing"] for pair in new["pairs"]}
    old_in = {row["id"]: row for row in old["incoming"]}
    new_in = {pair["es_id"]: pair["incoming"] for pair in new["pairs"]}
    for label, old_rows, new_rows in (
            ("outgoing", old_out, new_out), ("incoming", old_in, new_in)):
        common = sorted(set(old_rows) & set(new_rows))
        comparison[label] = {
            "items": len(common),
            "wer_old_median": _median([old_rows[i]["wer"] for i in common]),
            "wer_new_median": _median([new_rows[i]["wer"] for i in common]),
            "cer_old_median": _median([old_rows[i]["cer"] for i in common]),
            "cer_new_median": _median([new_rows[i]["cer"] for i in common]),
            "old_items_without_asr": sum(
                1 for i in common if not (old_rows[i]["asr_text"] or "").strip()),
            "new_items_without_asr": sum(
                1 for i in common if not (new_rows[i]["asr_text"] or "").strip()),
            "mt_exact_match": sum(
                1 for i in common
                if (old_rows[i]["mt_text"] or "").strip()
                == (new_rows[i]["mt_text"] or "").strip()),
            "mt_chrf_median": _median([
                rm.chrf(old_rows[i]["mt_text"], new_rows[i]["mt_text"])
                for i in common]),
            "asr_ms_old_median": _median(
                [old_rows[i].get("asr_ms") for i in common]),
            "asr_ms_new_median": _median(
                [new_rows[i].get("asr_ms") for i in common]),
            "mt_ms_old_median": _median(
                [old_rows[i].get("mt_ms") for i in common]),
            "mt_ms_new_median": _median(
                [new_rows[i].get("mt_ms") for i in common]),
            "tts_first_ms_old_median": _median(
                [_old_tts_first(old_rows[i]) for i in common]),
            "tts_first_ms_new_median": _median(
                [new_rows[i].get("tts_first_ms") for i in common]),
        }
    return comparison


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=8)
    parser.add_argument("--old-only", action="store_true")
    parser.add_argument("--new-only", action="store_true")
    parser.add_argument("--skip-cancel", action="store_true")
    parser.add_argument("--with-serial", action="store_true",
                        help="also run the new engine with the same "
                             "serialized order as the old engine")
    parser.add_argument("--out", default=os.path.join(
        rm.OUT_ROOT, "results", "validation.json"))
    args = parser.parse_args()

    def log(message: str) -> None:
        print(message, flush=True)

    os.makedirs(rm.WORK_DIR, exist_ok=True)
    ensure_reference()
    ru_items = prepare_ru_audio(log)
    es_items = corpus.es_items()
    log(f"[corpus] ru={len(ru_items)} es={len(es_items)}")

    results = {"date": "2026-12-11", "limit": args.limit,
               "corpus": {
                   "ru": [{k: v for k, v in item.items() if k != "path"}
                          for item in ru_items],
                   "es": [{k: v for k, v in item.items() if k != "path"}
                          for item in es_items]},
               "environment": {"python": sys.version.split()[0],
                               "asr": rm.ASR_MODEL, "mt": rm.MT_MODELS,
                               "tts": rm.TTS_ENGINE,
                               "reference": "owner workspace reference copy "
                                            "on B: (read only original)"}}
    old = None
    new = None
    if not args.new_only:
        log("[phase] old engine (real process, real models)")
        old = run_old(ru_items, es_items, args.limit, log)
        results["old"] = old
        _write(args.out, results)
    if not args.old_only:
        log("[phase] new engine (real models, two sessions)")
        new = run_new(ru_items, es_items, args.limit, log, concurrent=True)
        results["new"] = new
        _write(args.out, results)
        if args.with_serial:
            log("[phase] new engine, serialized like the old engine")
            results["new_serial"] = run_new(
                ru_items, es_items, args.limit, log, concurrent=False)
            _write(args.out, results)
    results["comparison"] = compare(old, new)
    results["comparison_serial"] = compare(
        old, results.get("new_serial"))
    _write(args.out, results)
    if not args.skip_cancel and not args.old_only:
        log("[phase] cancellation")
        try:
            results["cancellation"] = run_cancellation(
                ru_items, es_items, log)
        except Exception as exc:  # noqa: BLE001 - keep measured data
            results["cancellation"] = {
                "error": f"{type(exc).__name__}: {exc}", "pass": False}
        _write(args.out, results)

    print(f"saved: {args.out}")
    summary = {
        "old_out_wer": results.get("comparison", {}).get(
            "outgoing", {}).get("wer_old_median"),
        "new_out_wer": results.get("comparison", {}).get(
            "outgoing", {}).get("wer_new_median"),
        "old_in_wer": results.get("comparison", {}).get(
            "incoming", {}).get("wer_old_median"),
        "new_in_wer": results.get("comparison", {}).get(
            "incoming", {}).get("wer_new_median"),
        "routing_violations": len((new or {}).get("routing", {}).get(
            "violations", [])),
        "cancel_pass": (results.get("cancellation") or {}).get("pass"),
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
