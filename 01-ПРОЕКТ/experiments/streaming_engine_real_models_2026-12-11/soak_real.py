"""Bounded real-model soak of the Streaming Engine prototype (30 min).

Both sessions run continuously with the real ASR, MT and Zonos TTS of this
machine, sharing the model locks like the product shares its GPU gate. A
real-time pump stands in for the device callback. Every 5 minutes the
incoming session is cancelled and reset to exercise cancellation accounting.

Sampled: working set / private bytes (Windows API), CUDA allocated/reserved,
thread count, queue depth, buffer pending. VRAM is read from torch, not
estimated.

PASS criteria are enforced: warm working-set span, warm VRAM span, thread
stability, exact accepted = processed + discarded accounting, no stuck
workers, no errors, drained queues.

Run (engine venv):
    set AURALOOM_REAL_SOAK_MINUTES=30
    "%LOCALAPPDATA%\\Auraloom\\engine\\Scripts\\python.exe" ^
        experiments\\streaming_engine_real_models_2026-12-11\\soak_real.py
"""

from __future__ import annotations

import json
import os
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import corpus  # noqa: E402
import real_models as rm  # noqa: E402


class Pump(threading.Thread):
    def __init__(self, engine, sample_rate: int, block: int = 1024) -> None:
        super().__init__(daemon=True, name="real-soak-pump")
        self.engine = engine
        self.block = block
        self.period = block / float(sample_rate)
        self.stop_event = threading.Event()

    def run(self) -> None:
        deadline = time.monotonic()
        while not self.stop_event.is_set():
            self.engine.pump(self.block)
            deadline += self.period
            delay = deadline - time.monotonic()
            if delay > 0:
                time.sleep(delay)
            else:
                deadline = time.monotonic()


def _slope(values: list[float]) -> float:
    n = len(values)
    if n < 2:
        return 0.0
    xs = list(range(n))
    mx, my = sum(xs) / n, sum(values) / n
    denom = sum((x - mx) ** 2 for x in xs)
    return sum((x - mx) * (y - my) for x, y in zip(xs, values)) / denom


def main() -> int:
    minutes = float(os.environ.get("AURALOOM_REAL_SOAK_MINUTES", "30"))
    out_path = os.path.join(rm.OUT_ROOT, "results", "soak_real.json")

    def log(message: str) -> None:
        print(message, flush=True)

    from auraloom_stream.core.runtime import EngineConfig, StreamingEngineCore
    from auraloom_stream.core.session import Direction

    models = rm.RealModels(log=log)
    engine = StreamingEngineCore(
        rm.make_adapters(models),
        EngineConfig(sample_rate=rm.SR_TTS, queue_capacity=32))
    ru_items = corpus.ru_items(models)
    es_items = corpus.es_items()
    engine.start()
    pump = Pump(engine, rm.SR_TTS)
    pump.start()

    samples: list[dict] = []
    accepted = 0
    discarded_total = 0
    rejected = 0
    last_probe = time.monotonic()
    started = time.monotonic()
    deadline = started + minutes * 60.0
    index = 0
    try:
        while time.monotonic() < deadline:
            direction = Direction.OUTGOING if index % 2 == 0 \
                else Direction.INCOMING
            pool = ru_items if direction is Direction.OUTGOING else es_items
            item = pool[index % len(pool)]
            audio, sr = rm.read_wav(item["path"])
            segment = engine.submit(direction, audio, sr)
            if segment is not None:
                accepted += 1
            else:
                rejected += 1
                time.sleep(0.05)
            index += 1
            now = time.monotonic()
            if now - last_probe >= 300:
                last_probe = now
                session = engine.sessions[Direction.INCOMING]
                before = session.stats.processed
                discarded = engine.cancel(Direction.INCOMING)
                discarded_total += discarded
                deadline_wait = time.monotonic() + 120
                while time.monotonic() < deadline_wait:
                    if (session.active_requests == 0
                            and session.queue_depth == 0):
                        break
                    time.sleep(0.05)
                log(f"[soak] cancel probe: discarded={discarded} "
                    f"processed {before}->{session.stats.processed}")
                session.reset()
            if index % 5 == 0:
                memory = rm.process_memory_mb()
                vram = rm.vram_mb()
                sample = {
                    "t_s": round(time.monotonic() - started, 1),
                    "segments": index, **memory, **vram,
                    "threads": threading.active_count(),
                    "queue_out": engine.sessions[
                        Direction.OUTGOING].queue_depth,
                    "queue_in": engine.sessions[
                        Direction.INCOMING].queue_depth,
                    "cable_pending_ms": round(engine.playback.buffer(
                        "cable_out").pending_ms(), 1),
                    "monitor_pending_ms": round(engine.playback.buffer(
                        "monitor_out").pending_ms(), 1),
                }
                samples.append(sample)
                if len(samples) % 12 == 0:
                    log(f"[soak] t={sample['t_s']}s seg={index} "
                        f"rss={sample['working_set_mb']}MB "
                        f"vram={sample.get('reserved_mb')}MB "
                        f"threads={sample['threads']}")
        # Drain everything queued before stopping.
        drain_deadline = time.monotonic() + 180
        while time.monotonic() < drain_deadline:
            if all(s.queue_depth == 0 and s.active_requests == 0
                   for s in engine.sessions.values()):
                break
            time.sleep(0.1)
        while any(engine.playback.buffer(sink).pending_ms() > 0
                  for sink in ("cable_out", "monitor_out",
                               "playback_out", "incoming_out")):
            if time.monotonic() > drain_deadline:
                break
            time.sleep(0.1)
    finally:
        pump.stop_event.set()
        pump.join(3)
        stuck = engine.stop()
        models.close()

    working = [s["working_set_mb"] for s in samples]
    vram = [s.get("reserved_mb", 0.0) for s in samples]
    warm_from = max(1, len(samples) // 4)
    warm_working = working[warm_from:]
    warm_vram = vram[warm_from:]
    stats = {d.value: engine.sessions[d].stats.as_dict() for d in Direction}
    processed = sum(v["processed"] for v in stats.values())
    result = {
        "date": "2026-12-11",
        "minutes": minutes,
        "wall_s": round(time.monotonic() - started, 1),
        "segments_submitted": index,
        "segments_accepted": accepted,
        "segments_rejected_retried": rejected,
        "discarded_total": discarded_total,
        "samples": len(samples),
        "working_set_mb": {
            "first": working[0] if working else None,
            "last": working[-1] if working else None,
            "max": max(working) if working else None,
            "warm_span": round(max(warm_working) - min(warm_working), 1)
            if warm_working else None,
            "slope_per_sample": round(_slope(working), 5) if working else None,
        },
        "vram_reserved_mb": {
            "first": vram[0] if vram else None,
            "last": vram[-1] if vram else None,
            "max": max(vram) if vram else None,
            "warm_span": round(max(warm_vram) - min(warm_vram), 1)
            if warm_vram else None,
        },
        "threads": {"first": samples[0]["threads"] if samples else None,
                    "last": samples[-1]["threads"] if samples else None},
        "stuck_threads": stuck,
        "stats": stats,
        "accounting": {"accepted": accepted, "processed": processed,
                       "discarded": discarded_total,
                       "ok": accepted == processed + discarded_total},
        "buffers": {sink: engine.playback.buffer(sink).snapshot()
                    for sink in ("cable_out", "monitor_out",
                                 "playback_out", "incoming_out")},
        "queues": {d.value: engine.sessions[d].queue_depth
                   for d in Direction},
        "samples_raw": samples,
    }
    result["pass"] = bool(
        working and vram
        and result["working_set_mb"]["warm_span"] is not None
        and result["working_set_mb"]["warm_span"] <= 64.0
        and result["vram_reserved_mb"]["warm_span"] is not None
        and result["vram_reserved_mb"]["warm_span"] <= 256.0
        and not stuck
        and result["threads"]["last"] <= result["threads"]["first"] + 2
        and result["accounting"]["ok"]
        and all(v["errors"] == 0 for v in stats.values())
        and all(v == 0 for v in result["queues"].values()))
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as handle:
        json.dump(result, handle, ensure_ascii=False, indent=2)
    summary = {key: result[key] for key in (
        "minutes", "wall_s", "segments_submitted", "segments_accepted",
        "discarded_total", "working_set_mb", "vram_reserved_mb", "threads",
        "stuck_threads", "accounting", "pass")}
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print(f"saved: {out_path}")
    return 0 if result["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
