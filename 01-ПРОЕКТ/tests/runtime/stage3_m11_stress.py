"""Stage 3 M1.1 stress/soak harness: bounded queues, 1024 lifecycles, cursor churn.

Runs the PRODUCTION components (``app.audio_queue.BoundedPcmQueue``,
``app.playback_metrics.SinkLedger``, ``app.playback_ack.AckTracker``,
``tools.live_translate._AckInbox``) without Qt or real audio devices.

Usage (from 01-ПРОЕКТ):
    python tests/runtime/stage3_m11_stress.py soak --minutes 30 --speed 1
    python tests/runtime/stage3_m11_stress.py soak --minutes 30 --speed 100
    python tests/runtime/stage3_m11_stress.py lifecycles --ops 1024
    python tests/runtime/stage3_m11_stress.py cursor --ops 4096

``--speed`` > 1 ускоряет модельное время (каждый тик 100 мс аудио), не меняя
число обработанных тиков: это 30 минут АУДИО, а не 30 минут настенных часов.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import sys
import threading
import time

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
for _path in (ROOT, os.path.join(ROOT, "tools"), os.path.join(ROOT, "app")):
    if _path not in sys.path:
        sys.path.insert(0, _path)

import audio_queue  # noqa: E402
import playback_ack  # noqa: E402
import playback_metrics  # noqa: E402
import live_translate  # noqa: E402

SR = 48000
TICK_MS = 100
CHUNK = SR * TICK_MS // 1000


def _record(request_id, consumed, buffered, state, created, started=None,
            last_take=None):
    return {"request_id": request_id, "sample_rate": SR,
            "total_samples_consumed": int(consumed),
            "buffered_samples": int(buffered), "terminal_state": state,
            "created_ts": float(created),
            "playback_started_ts": started,
            "last_consumed_ts": last_take,
            "last_update_ts": last_take or created}


def soak(minutes: float, speed: float) -> dict:
    ticks = int(minutes * 60 * 1000 / TICK_MS)
    queue = audio_queue.BoundedPcmQueue(
        "incoming_out", 60000.0, SR, max_items=4096, max_age_sec=120.0)
    metrics = playback_metrics.PlaybackMetrics()
    ledger = metrics.ledger("incoming_out", SR)
    tracker = playback_ack.AckTracker("incoming_out", max_cursors=256,
                                     max_seen=1024)
    inbox = live_translate._AckInbox()
    rng = random.Random(1234)
    paused_until = 0
    request = 0
    seq = 0
    max_queue_frames = 0
    max_cursors = 0
    max_seen = 0
    max_inbox = 0
    pushes = 0
    takes = 0
    overflows = 0
    t0 = time.monotonic()
    for tick in range(ticks):
        # Продюсер: новая фраза каждые ~10 с модельного времени.
        if tick % 100 == 0:
            request += 1
            seq += 1
            rid = f"in-{request}"
            ledger.note_created(rid)
        rid = f"in-{request}"
        chunk = np.full(CHUNK, 0.01, dtype=np.float32)
        res = queue.push(chunk, rid, policy=audio_queue.TTS, wait_sec=0.0)
        if res.accepted:
            ledger.note_push(rid, CHUNK)
            pushes += 1
        else:
            # Явная ошибка повреждённого сегмента; следующая фраза - новый
            # request_id (registered-барьер), память не растёт.
            overflows += 1
            ledger.fail(rid, "soak_overflow")
            queue.drop_request(rid)
            request += 1
        # Потребитель: устройство периодически «зависает» на 2-5 с.
        if tick >= paused_until and rng.random() < 0.01:
            paused_until = tick + rng.randint(20, 50)
        if tick >= paused_until:
            out = np.zeros(CHUNK, dtype=np.float32)
            consumed, stale = queue.take_into(out)
            for _rid, frames in consumed:
                ledger.note_take(frames)
                takes += 1
            if stale:
                ledger.note_drop(stale)
            ledger.note_callback(CHUNK, sum(f for _r, f in consumed))
        # Телеметрия ACK: раз в секунду модельного времени.
        if tick % 10 == 0:
            snap = ledger.snapshot(limit=16)
            for rec in snap["requests"]:
                tracker.observe(rec)
            for event in tracker.flush(64):
                inbox.apply(event)
            max_cursors = max(max_cursors, len(tracker._cursors))
            max_seen = max(max_seen, len(tracker._seen))
            max_inbox = max(max_inbox, len(inbox._state))
        max_queue_frames = max(max_queue_frames, queue.frames)
        # speed=1 - реальные 30 минут; speed>1 - то же число тиков быстрее.
        time.sleep((TICK_MS / 1000.0) / max(0.001, speed))
    final = ledger.snapshot()
    totals = final["totals"]
    pending = final["pending_samples"]
    balance = (totals["pushed"] == totals["consumed"] + totals["dropped"]
               + totals["discarded"] + pending)
    result = {
        "scenario": "soak", "minutes": minutes, "speed": speed,
        "ticks": ticks, "wall_sec": round(time.monotonic() - t0, 2),
        "pushes": pushes, "takes": takes, "overflows": overflows,
        "max_queue_frames": max_queue_frames,
        "queue_capacity": queue.capacity_frames,
        "queue_bounded": max_queue_frames <= queue.capacity_frames,
        "max_cursors": max_cursors, "cursor_limit": playback_ack.MAX_CURSORS,
        "max_seen": max_seen, "seen_limit": playback_ack.MAX_SEEN,
        "max_inbox": max_inbox, "inbox_limit": live_translate._AckInbox.MAX_KEYS,
        "balance": balance, "totals": totals, "pending": pending,
        "ledger_records": ledger.snapshot()["records_total"],
        "tracker_overflow": tracker.overflow,
        "inbox_overflow": inbox.overflow,
    }
    ok = (result["queue_bounded"] and balance
          and max_cursors <= playback_ack.MAX_CURSORS
          and max_seen <= playback_ack.MAX_SEEN
          and max_inbox <= live_translate._AckInbox.MAX_KEYS)
    result["pass"] = bool(ok)
    return result


def lifecycles(ops: int) -> dict:
    """1024 последовательных операции playback: push -> take -> finish -> ACK."""
    metrics = playback_metrics.PlaybackMetrics()
    ledger = metrics.ledger("playback_out", SR)
    tracker = playback_ack.AckTracker("playback_out")
    inbox = live_translate._AckInbox()
    queue = audio_queue.BoundedPcmQueue("playback_out", 60000.0, SR)
    mismatches = 0
    events = 0
    for i in range(int(ops)):
        rid = f"op-{i}"
        frames = 4800
        queue.push(np.full(frames, 0.01, dtype=np.float32), rid,
                   policy=audio_queue.TTS)
        ledger.note_push(rid, frames)
        out = np.zeros(frames, dtype=np.float32)
        consumed, _stale = queue.take_into(out)
        for _r, taken in consumed:
            ledger.note_take(taken)
        ledger.finish(rid)
        rec = ledger.request_snapshot(rid)
        if rec["total_samples_consumed"] != frames:
            mismatches += 1
        tracker.observe(rec)
        for event in tracker.flush(64):
            inbox.apply(event)
            events += 1
    snap = ledger.snapshot()
    result = {
        "scenario": "lifecycles", "ops": int(ops),
        "mismatches": mismatches, "ack_events": events,
        "records": snap["records_total"],
        "cursors": len(tracker._cursors), "seen": len(tracker._seen),
        "inbox_keys": len(inbox._state),
        "totals": snap["totals"],
        "balance": (snap["totals"]["pushed"]
                    == snap["totals"]["consumed"]
                    + snap["totals"]["dropped"]
                    + snap["totals"]["discarded"]
                    + snap["pending_samples"]),
    }
    result["pass"] = bool(mismatches == 0 and result["balance"])
    return result


def cursor(ops: int) -> dict:
    """Долгий churn: register/finish/release с переиспользованием id."""
    tracker = playback_ack.AckTracker("s")
    registered = 0
    rng = random.Random(7)
    for i in range(int(ops)):
        rid = f"r{i % 300}"              # id переиспользуются
        created = float(i)              # каждый раз новый жизненный цикл
        state = "completed" if rng.random() < 0.7 else "active"
        tracker.observe(_record(rid, consumed=10 * (i + 1), buffered=0,
                                state=state, created=created,
                                started=created, last_take=created))
        registered += sum(1 for e in tracker.flush(64)
                          if e["kind"] == "registered")
    result = {
        "scenario": "cursor", "ops": int(ops), "registered": registered,
        "cursors": len(tracker._cursors), "seen": len(tracker._seen),
        "cursor_limit": playback_ack.MAX_CURSORS,
        "seen_limit": playback_ack.MAX_SEEN,
        "overflow": tracker.overflow, "re_registered": tracker.re_registered,
        "released": tracker.released,
    }
    result["pass"] = bool(result["cursors"] <= playback_ack.MAX_CURSORS
                          and result["seen"] <= playback_ack.MAX_SEEN)
    return result


def ipc(controls: int = 120, synth_sec: float = 5.0) -> dict:
    """IPC-отзывчивость при 5-секундном синтезе (реальный main(), fake Engine)."""
    import contextlib
    from unittest import mock
    sys.path.insert(0, os.path.join(ROOT, "tests"))
    from test_ipc_synthesis_blocking import FakeEngine, Feeder, percentile

    engine = FakeEngine(synth_sec=synth_sec)
    feeder = Feeder()
    events: list[tuple[float, dict]] = []

    def capture(event):
        events.append((time.monotonic(), dict(event)))

    with contextlib.ExitStack() as stack:
        stack.enter_context(
            mock.patch.object(live_translate, "Engine", return_value=engine))
        stack.enter_context(mock.patch.object(live_translate, "emit", capture))
        stack.enter_context(
            mock.patch.object(live_translate, "cleanup_stale_download_temps"))
        stack.enter_context(mock.patch.object(sys, "stdin", feeder))
        thread = threading.Thread(target=live_translate.main, daemon=True)
        thread.start()
        sent: dict[str, float] = {}
        feeder.feed('{"cmd":"translate","pcm":"","sr":16000,"seq":1}')
        engine.entered.wait(5.0)
        for i in range(controls):
            pid = f"p{i}"
            sent[pid] = time.monotonic()
            feeder.feed(f'{{"cmd":"ping","id":"{pid}"}}')
            sid = f"s{i}"
            sent[sid] = time.monotonic()
            feeder.feed(f'{{"cmd":"status","id":"{sid}"}}')
            time.sleep(0.002)
        engine.finished.wait(10.0)
        feeder.feed('{"cmd":"quit"}')
        thread.join(10.0)
    pong = {e["id"]: ts for ts, e in events if e.get("event") == "pong"}
    status = {e["id"]: ts for ts, e in events if e.get("event") == "status"}
    ping = sorted((pong[k] - sent[k]) * 1000 for k in pong)
    stat = sorted((status[k] - sent[k]) * 1000 for k in status)
    result = {
        "scenario": "ipc", "synth_sec": synth_sec,
        "ping_count": len(ping), "status_count": len(stat),
        "ping_p50_ms": round(percentile(ping, 0.5), 3),
        "ping_p95_ms": round(percentile(ping, 0.95), 3),
        "ping_p99_ms": round(percentile(ping, 0.99), 3),
        "ping_max_ms": round(max(ping), 3),
        "status_p95_ms": round(percentile(stat, 0.95), 3),
        "status_p99_ms": round(percentile(stat, 0.99), 3),
    }
    result["pass"] = bool(result["ping_p95_ms"] <= 100.0
                          and result["ping_p99_ms"] <= 250.0
                          and result["status_p95_ms"] <= 100.0)
    return result


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("scenario",
                        choices=("soak", "lifecycles", "cursor", "ipc"))
    parser.add_argument("--minutes", type=float, default=30.0)
    parser.add_argument("--speed", type=float, default=1.0)
    parser.add_argument("--ops", type=int, default=1024)
    args = parser.parse_args()
    if args.scenario == "soak":
        result = soak(args.minutes, args.speed)
    elif args.scenario == "lifecycles":
        result = lifecycles(args.ops)
    elif args.scenario == "ipc":
        result = ipc()
    else:
        result = cursor(args.ops)
    print(json.dumps(result, ensure_ascii=False))
    sys.exit(0 if result.get("pass") else 1)


if __name__ == "__main__":
    main()
