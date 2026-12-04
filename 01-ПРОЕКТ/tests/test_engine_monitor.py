"""Мониторинг основного IPC-цикла, а не только heartbeat-потока.

Проверяются шесть состояний: процесс завершился; цикл не отвечает на ping;
операция зависла на этапе; операция сообщает прогресс; долгая загрузка
моделей; потеря записи в IPC. Процесс никогда не убивается диагностикой.
"""

from __future__ import annotations

import os
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for path in (os.path.join(ROOT, "app"), os.path.join(ROOT, "tools"),
             os.path.join(ROOT, "app", "qtapp")):
    if path not in sys.path:
        sys.path.insert(0, path)


class FakeDiag:
    def __init__(self):
        self.events = []

    def record_stage(self, stage, status, **fields):
        self.events.append((stage, status, fields))

    def reasons(self):
        return [e[2].get("reason_code") for e in self.events]


class FakeTranslator:
    def __init__(self):
        self.ready = True
        self.loading = False
        self.busy = False
        self.last_send_error = ""
        self.alive = True
        self.exit_code = None
        self.sent = []

    def process_info(self):
        return {"alive": self.alive, "state": "RUNNING" if self.alive
                else "EXITED", "exit_code": self.exit_code}

    def send(self, msg):
        self.sent.append(dict(msg))
        return True


class MonitorCase(unittest.TestCase):
    def setUp(self):
        try:
            import live_engine
        except Exception as exc:  # noqa: BLE001
            self.skipTest(f"нет PySide6: {exc}")
        self.mod = live_engine
        self.live = live_engine.LiveEngine()
        self.proc = FakeTranslator()
        self.diag = FakeDiag()
        self.live._translator = self.proc
        self.live._state = "READY"
        self.live._busy = False
        self.live._loading = False
        self.live._active_cmd = ""
        self.live._last_stage = ""
        self.live._last_progress_ts = 0.0
        self.live._ping_out_since = 0.0
        self.live._ping_sent_ts = 0.0
        self.live._loop_hung_reported = False
        self.live._stall_reported = ""
        self.live._send_error_seen = ""
        self.live._process_exit_reported = ""
        self._diag_patch = mock.patch.object(self.mod.app_diag, "get",
                                             lambda: self.diag)
        self._diag_patch.start()
        self.addCleanup(self._diag_patch.stop)

    def monitor(self, now: float):
        with mock.patch.object(self.mod.time, "time", return_value=now):
            self.live._monitor_engine()

    def test_idle_loop_that_does_not_answer_ping_is_hung(self):
        self.live._ping_out_since = 100.0
        self.monitor(100.0 + self.mod.PING_TIMEOUT + 1)
        self.assertIn("ipc_loop_hung", self.diag.reasons())
        self.assertTrue(self.live._loop_hung_reported)
        # Процесс не убит: только диагностическое событие.
        self.assertTrue(self.proc.alive)

    def test_pong_recovers_without_new_hung_event(self):
        self.live._ping_out_since = 100.0
        self.monitor(100.0 + self.mod.PING_TIMEOUT + 1)
        before = len(self.diag.events)
        with mock.patch.object(self.mod.time, "time", return_value=200.0):
            self.live._on_event("pong", {"id": "ping-1"})
        self.monitor(230.0)
        self.assertEqual(len(self.diag.events), before)
        self.assertFalse(self.live._loop_hung_reported)

    def test_long_model_load_is_not_a_hang(self):
        self.live._loading = True
        self.live._active_cmd = "load"
        self.live._cmd_started_ts = 100.0
        self.live._last_progress_ts = 100.0
        self.monitor(100.0 + self.mod.LOAD_STALL_SECONDS - 5)
        self.assertNotIn("ipc_loop_hung", self.diag.reasons())
        self.assertNotIn("model_load_stalled", self.diag.reasons())

    def test_model_load_that_really_stalls_is_reported(self):
        self.live._loading = True
        self.live._active_cmd = "load"
        self.live._cmd_started_ts = 100.0
        self.live._last_progress_ts = 100.0
        self.monitor(100.0 + self.mod.LOAD_STALL_SECONDS + 1)
        self.assertIn("model_load_stalled", self.diag.reasons())
        self.assertNotIn("ipc_loop_hung", self.diag.reasons())
        self.assertTrue(self.proc.alive)

    def test_operation_with_progress_is_not_stalled(self):
        self.live._busy = True
        self.live._active_cmd = "translate"
        self.live._cmd_started_ts = 100.0
        self.live._last_progress_ts = 250.0
        self.monitor(260.0)
        self.assertNotIn("operation_stalled", self.diag.reasons())

    def test_operation_without_progress_reports_stage(self):
        self.live._busy = True
        self.live._active_cmd = "translate"
        self.live._cmd_started_ts = 100.0
        self.live._last_progress_ts = 100.0
        self.live._last_stage = "MT_INFERENCE"
        self.monitor(100.0 + self.mod.OP_STALL_SECONDS + 1)
        self.assertIn("operation_stalled", self.diag.reasons())
        event = next(e for e in self.diag.events
                     if e[2].get("reason_code") == "operation_stalled")
        self.assertEqual(event[2]["last_stage"], "MT_INFERENCE")
        self.assertNotIn("ipc_loop_hung", self.diag.reasons())

    def test_cmd_done_clears_busy_command(self):
        self.live._active_cmd = "translate"
        self.live._busy = True
        self.live._on_event("cmd_done", {"cmd": "translate"})
        self.assertEqual(self.live._active_cmd, "")
        self.assertGreater(self.live._last_progress_ts, 0)

    def test_process_exit_is_still_detected(self):
        self.proc.alive = False
        self.proc.exit_code = 7
        self.live._state = "READY"
        self.monitor(300.0)
        self.assertIn("process_exited", self.diag.reasons())
        self.assertEqual(self.live._state, "ERROR")

    def test_send_failure_is_ipc_loss_not_hang(self):
        self.proc.last_send_error = "pipe is closed"
        self.monitor(300.0)
        self.assertIn("ipc_write_failed", self.diag.reasons())
        self.assertNotIn("ipc_loop_hung", self.diag.reasons())


if __name__ == "__main__":
    unittest.main(verbosity=2)
