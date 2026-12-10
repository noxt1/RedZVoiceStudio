"""M3: IPC отвечает во время длинного синтеза (бывший дефект D-30).

История: этот файл доказывал блокировку (M1). После M3 он доказывает
обратное: синтез исполняется постоянным рабочим потоком, а IPC-цикл
продолжает читать stdin и отвечать на ping/status/cancel/stop/ACK.

Порог приёмки: >= 100 управляющих запросов за один 5-секундный синтез,
ping/status P95 <= 100 мс, P99 <= 250 мс, cancel-receipt P95 <= 100 мс,
отсутствие параллельного доступа к Engine.
"""

from __future__ import annotations

import contextlib
import io
import os
import queue
import sys
import threading
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _path in (ROOT, os.path.join(ROOT, "tools"), os.path.join(ROOT, "app")):
    if _path not in sys.path:
        sys.path.insert(0, _path)

import live_translate  # noqa: E402


def percentile(values: list[float], fraction: float) -> float:
    ordered = sorted(values)
    if not ordered:
        return 0.0
    index = min(len(ordered) - 1,
                max(0, int(round(fraction * len(ordered))) - 1))
    return ordered[index]


class Feeder:
    """sys.stdin, который блокируется как труба: строки приходят во времени."""

    def __init__(self) -> None:
        self._q: "queue.Queue[str | None]" = queue.Queue()

    def feed(self, line: str) -> None:
        self._q.put(line)

    def close(self) -> None:
        self._q.put(None)

    def __iter__(self):
        while True:
            line = self._q.get()
            if line is None:
                return
            yield line


class FakeEngine:
    """Engine-заглушка: синтез уважает токен отмены и считает параллелизм."""

    def __init__(self, synth_sec: float = 5.0) -> None:
        self.engine_lock = threading.RLock()
        self._cancel_local = threading.local()
        self.reference = ""
        self.synth_sec = float(synth_sec)
        self.entered = threading.Event()
        self.finished = threading.Event()
        self._guard = threading.Lock()
        self.concurrent = 0
        self.max_concurrent = 0
        self.calls: list[str] = []

    def _enter(self, name: str) -> None:
        with self._guard:
            self.concurrent += 1
            self.max_concurrent = max(self.max_concurrent, self.concurrent)
            self.calls.append(name)

    def _exit(self) -> None:
        with self._guard:
            self.concurrent -= 1

    def _synth(self) -> None:
        self._enter("synth")
        try:
            self.entered.set()
            token = getattr(self._cancel_local, "token", None)
            deadline = time.monotonic() + self.synth_sec
            while time.monotonic() < deadline:
                if token is not None and token.is_set():
                    break
                time.sleep(0.005)
        finally:
            self.finished.set()
            self._exit()

    def process_outgoing(self, *args, **kwargs) -> None:
        self._synth()

    def speak(self, *args, **kwargs) -> None:
        self._synth()

    def unload_models(self) -> None:
        self._enter("unload")
        self._exit()

    def stats(self) -> dict:
        self._enter("stats")
        self._exit()
        return {}

    def set_lang(self, code: str) -> str:
        self._enter("lang")
        self._exit()
        return code

    def push_peer_pcm(self, *args, **kwargs) -> None:
        # Транспорт собеседника защищён своими очередями и TTS не трогает.
        self.calls.append("peer")


class IpcSynthesisTests(unittest.TestCase):
    def _start(self, engine: FakeEngine):
        """Запустить РЕАЛЬНЫЙ main() с fake Engine и трубой-фидером."""
        feeder = Feeder()
        events: list[tuple[float, dict]] = []

        def capture(event):
            events.append((time.monotonic(), dict(event)))

        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(
            mock.patch.object(live_translate, "Engine", return_value=engine))
        stack.enter_context(mock.patch.object(live_translate, "emit", capture))
        stack.enter_context(
            mock.patch.object(live_translate, "cleanup_stale_download_temps"))
        stack.enter_context(mock.patch.object(sys, "stdin", feeder))
        thread = threading.Thread(target=live_translate.main, daemon=True)
        thread.start()
        return feeder, events, thread

    def test_100_control_requests_during_5s_synthesis(self):
        engine = FakeEngine(synth_sec=5.0)
        feeder, events, thread = self._start(engine)
        sent: dict[str, float] = {}
        feeder.feed('{"cmd":"translate","pcm":"","sr":16000,"seq":1}')
        self.assertTrue(engine.entered.wait(5.0), "синтез не начался")
        for i in range(100):
            pid = f"p{i}"
            sent[pid] = time.monotonic()
            feeder.feed(f'{{"cmd":"ping","id":"{pid}"}}')
            if i % 2 == 0:
                sid = f"s{i}"
                sent[sid] = time.monotonic()
                feeder.feed(f'{{"cmd":"status","id":"{sid}"}}')
            time.sleep(0.004)
        self.assertTrue(engine.finished.wait(10.0), "синтез не завершился")
        time.sleep(0.2)
        feeder.feed('{"cmd":"quit"}')
        thread.join(10.0)
        self.assertFalse(thread.is_alive())
        pong_ts = {e["id"]: ts for ts, e in events
                   if e.get("event") == "pong"}
        status_ts = {e["id"]: ts for ts, e in events
                     if e.get("event") == "status"}
        self.assertEqual(len(pong_ts), 100)
        self.assertEqual(len(status_ts), 50)
        latencies = [pong_ts[k] - sent[k] for k in pong_ts]
        status_lat = [status_ts[k] - sent[k] for k in status_ts]
        p95 = percentile(latencies, 0.95) * 1000.0
        p99 = percentile(latencies, 0.99) * 1000.0
        self.assertLessEqual(p95, 100.0, f"ping P95 {p95:.1f} мс")
        self.assertLessEqual(p99, 250.0, f"ping P99 {p99:.1f} мс")
        self.assertLessEqual(percentile(status_lat, 0.95) * 1000.0, 100.0)
        # Все ответы пришли, пока синтез ещё шёл.
        done_ts = [ts for ts, e in events
                   if e.get("event") == "cmd_done"
                   and e.get("command") == "translate"]
        self.assertTrue(done_ts)
        self.assertLess(max(pong_ts.values()), done_ts[0])
        self.assertEqual(engine.max_concurrent, 1,
                         "параллельный доступ к Engine недопустим")

    def test_cancel_receipt_fast_and_engine_reusable(self):
        engine = FakeEngine(synth_sec=30.0)
        feeder, events, thread = self._start(engine)
        feeder.feed('{"cmd":"translate","pcm":"","sr":16000,"seq":7}')
        self.assertTrue(engine.entered.wait(5.0))
        engine.finished.clear()
        t_cancel = time.monotonic()
        feeder.feed('{"cmd":"cancel","all":true}')
        deadline = time.monotonic() + 5.0
        receipt = None
        while time.monotonic() < deadline:
            receipt = next((ts for ts, e in list(events)
                            if e.get("event") == "cancel_receipt"), None)
            if receipt is not None:
                break
            time.sleep(0.005)
        self.assertIsNotNone(receipt, "нет cancel_receipt")
        self.assertLessEqual((receipt - t_cancel) * 1000.0, 100.0,
                             "cancel-receipt P95-порог нарушен")
        self.assertTrue(engine.finished.wait(5.0),
                        "отмена не освободила синтез")
        # Движок переиспользуем: следующая операция выполняется.
        engine.synth_sec = 0.0
        feeder.feed('{"cmd":"speak","text":"hola","seq":8}')
        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline:
            if any(e.get("event") == "cmd_done"
                   and e.get("command") == "speak" for _, e in events):
                break
            time.sleep(0.01)
        feeder.feed('{"cmd":"quit"}')
        thread.join(10.0)
        self.assertFalse(thread.is_alive())
        done = [e for _, e in events if e.get("event") == "cmd_done"]
        self.assertTrue(any(e.get("outcome", "").startswith("cancelled")
                            for e in done), f"нет cancelled outcome: {done}")
        self.assertTrue(any(e.get("command") == "speak" for e in done))

    def test_engine_access_serialized_not_parallel(self):
        engine = FakeEngine(synth_sec=0.5)
        feeder, events, thread = self._start(engine)
        feeder.feed('{"cmd":"translate","pcm":"","sr":16000,"seq":1}')
        self.assertTrue(engine.entered.wait(5.0))
        feeder.feed('{"cmd":"unload"}')
        feeder.feed('{"cmd":"stats"}')
        feeder.feed('{"cmd":"lang","code":"en"}')
        feeder.feed('{"cmd":"speak","text":"hola","seq":2}')
        time.sleep(0.2)
        feeder.feed('{"cmd":"quit"}')
        thread.join(10.0)
        self.assertEqual(engine.max_concurrent, 1,
                         f"одновременный доступ: {engine.calls}")
        busy = [e for _, e in events if e.get("event") == "busy"]
        self.assertTrue(busy, "перегрузка не отражена явным busy")

    def test_queue_full_is_explicit_busy(self):
        engine = FakeEngine(synth_sec=30.0)
        feeder, events, thread = self._start(engine)
        feeder.feed('{"cmd":"translate","pcm":"","sr":16000,"seq":1}')
        self.assertTrue(engine.entered.wait(5.0))
        for i in range(12):
            feeder.feed(f'{{"cmd":"speak","text":"hola","seq":{i + 2}}}')
        time.sleep(0.2)
        feeder.feed('{"cmd":"quit"}')
        thread.join(10.0)
        busy = [e for _, e in events if e.get("event") == "busy"]
        self.assertTrue(busy, "переполнение очереди не отклонено явно")

    def test_shutdown_with_full_queue(self):
        engine = FakeEngine(synth_sec=30.0)
        feeder, events, thread = self._start(engine)
        feeder.feed('{"cmd":"translate","pcm":"","sr":16000,"seq":1}')
        self.assertTrue(engine.entered.wait(5.0))
        for i in range(5):
            feeder.feed(f'{{"cmd":"speak","text":"hola","seq":{i + 2}}}')
        t0 = time.monotonic()
        feeder.feed('{"cmd":"shutdown"}')
        thread.join(10.0)
        self.assertFalse(thread.is_alive(), "shutdown завис")
        self.assertLess(time.monotonic() - t0, 5.0)
        self.assertTrue(any(e.get("event") == "shutdown_receipt"
                            for _, e in events))

    def test_ack_is_cheap_and_silent_when_reached(self):
        events: list[dict] = []
        stdin = io.StringIO(
            '{"cmd":"ack","request_id":"out-1","epoch":1,'
            '"sink_id":"cable_out","seq":1,"kind":"registered",'
            '"frames":0,"sample_rate":48000,"timestamp":1.0}\n'
            '{"cmd":"ping","id":7}\n')
        with mock.patch.object(live_translate, "Engine",
                               return_value=mock.MagicMock()), \
                mock.patch.object(live_translate, "emit", events.append), \
                mock.patch.object(live_translate,
                                  "cleanup_stale_download_temps"), \
                mock.patch.object(sys, "stdin", stdin):
            live_translate.main()
        self.assertTrue(any(e.get("event") == "pong" for e in events))
        # ack не порождает ни cmd_start/cmd_done, ни ответа, ни ошибки.
        self.assertEqual([e for e in events if e.get("cmd") == "ack"], [])
        self.assertEqual([e for e in events if e.get("event") == "error"], [])


if __name__ == "__main__":
    unittest.main()
