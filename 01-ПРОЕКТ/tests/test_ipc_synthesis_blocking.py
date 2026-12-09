"""IPC: длинный синтез блокирует обработку следующих команд (замер).

Факт текущего кода: главный цикл движка обрабатывает ``translate`` inline
(``engine.process_outgoing``), поэтому пока идёт синтез, stdin не читается.
Тест доказывает это детерминированно на РЕАЛЬНОМ ``main()`` с fake Engine:
ping/ack/вторая команда, уже лежащие в stdin, обрабатываются только после
возврата из синтеза. Это существующий P0 ревью (M3 scheduler), не дефект M1:
ACK-путь M1 не пишет в stdin, пока движок занят, и телеметрия может ждать.
"""

from __future__ import annotations

import io
import os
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


class SlowEngine:
    """Fake Engine: translate блокируется, остальные команды - счётчики."""

    def __init__(self):
        self.entered = threading.Event()
        self.release = threading.Event()
        self.after = []

    def process_outgoing(self, *args, **kwargs):
        self.entered.set()
        self.release.wait(10.0)
        self.after.append("translate")

    def unload_models(self):
        self.after.append("unload")

    def switch_tts(self, engine_id):
        self.after.append("set_tts")


class SynthesisBlocksIpc(unittest.TestCase):
    def test_control_messages_wait_for_inline_synthesis(self):
        engine = SlowEngine()
        events: list[tuple[float, dict]] = []
        lines = "\n".join([
            '{"cmd":"translate","pcm":"","sr":16000,"seq":1}',
            '{"cmd":"ping","id":1}',
            '{"cmd":"ack","request_id":"out-1","epoch":1,'
            '"sink_id":"cable_out","seq":1,"kind":"registered",'
            '"frames":0,"sample_rate":48000,"timestamp":1.0}',
            '{"cmd":"ping","id":2}',
            '{"cmd":"set_tts","id":"x"}',
            '{"cmd":"unload"}',
            '{"cmd":"quit"}',
            "",
        ])
        with mock.patch.object(live_translate, "Engine", return_value=engine), \
                mock.patch.object(live_translate, "emit",
                                   lambda event: events.append(
                                       (time.monotonic(), event))), \
                mock.patch.object(live_translate,
                                  "cleanup_stale_download_temps"), \
                mock.patch.object(sys, "stdin", io.StringIO(lines)):
            thread = threading.Thread(target=live_translate.main,
                                      daemon=True)
            thread.start()
            self.assertTrue(engine.entered.wait(5.0),
                            "синтез не начался")
            time.sleep(0.2)
            pongs_before = [e for _, e in events
                            if e.get("event") == "pong"]
            self.assertEqual(pongs_before, [],
                             "IPC-цикл читал stdin во время синтеза")
            released_at = time.monotonic()
            engine.release.set()
            thread.join(10.0)
        self.assertFalse(thread.is_alive(), "IPC-цикл не завершился")
        pongs = [(ts, e) for ts, e in events if e.get("event") == "pong"]
        self.assertEqual([e["id"] for _, e in pongs], [1, 2])
        # Обе команды были в stdin до release: их обработка началась только
        # после возврата из синтеза.
        for ts, _ in pongs:
            self.assertGreaterEqual(ts, released_at - 0.05)
        self.assertEqual(engine.after, ["translate", "set_tts", "unload"])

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
