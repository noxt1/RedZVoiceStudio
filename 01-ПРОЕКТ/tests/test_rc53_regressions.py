"""RC5.3: захват PTT, состояние процесса и устойчивость экспорта.

Проверяются реальные production-пути: `LiveEngine._start_hold`, диагностика
захвата, `LiveTranslator.process_info` и атомарная запись отчёта. Тесты не
подменяют аудиокарту: неудачи моделируются на границе PortAudio.
"""

from __future__ import annotations

import os
import sys
import tempfile
import time
import unittest
import zipfile
from types import SimpleNamespace
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for path in (os.path.join(ROOT, "app"), os.path.join(ROOT, "app", "qtapp"),
             os.path.join(ROOT, "tools")):
    if path not in sys.path:
        sys.path.insert(0, path)

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


class CaptureDiagnosticsTests(unittest.TestCase):
    def setUp(self):
        try:
            import live_engine
            import live_client
            import diagnostics as app_diag
        except Exception as exc:  # noqa: BLE001
            self.skipTest(f"нет PySide6/audio: {exc}")
        self.le = live_engine
        self.lc = live_client
        self.app_diag = app_diag
        self._tmp = tempfile.TemporaryDirectory()
        self._old = os.environ.get("LOCALAPPDATA")
        os.environ["LOCALAPPDATA"] = self._tmp.name
        self.diag = app_diag.Diagnostics()
        self._patch = mock.patch.object(app_diag, "get", lambda: self.diag)
        self._patch.start()
        self.live = live_engine.LiveEngine()
        self.addCleanup(self.live.shutdown)
        self.live._outgoing_on = True
        self.live._mic_idx = 0
        self.live._translator = SimpleNamespace(
            ready=True, busy=False, translate_pcm=mock.Mock(return_value=True))

    def tearDown(self):
        self._patch.stop()
        if self._old is None:
            os.environ.pop("LOCALAPPDATA", None)
        else:
            os.environ["LOCALAPPDATA"] = self._old
        self._tmp.cleanup()

    def events(self, reason=None):
        items = self.diag.events.snapshot()
        return [e for e in items
                if e.get("stage") == "AUDIO_CAPTURE"
                and (reason is None or e.get("reason_code") == reason)]

    def test_ptt_press_creates_operation_before_input(self):
        self.live._begin_capture("ptt")
        op = self.live._capture_op
        self.assertTrue(op.startswith("out-"))
        press = self.events("ptt_press")
        self.assertTrue(press)
        self.assertEqual(press[-1]["op_id"], op)
        self.assertEqual(press[-1]["status"], "RUNNING")

    def test_input_open_failure_is_reported_with_reason(self):
        fake_sd = mock.MagicMock()
        fake_sd.InputStream.side_effect = RuntimeError("нет устройства")
        with mock.patch.dict(sys.modules, {"sounddevice": fake_sd}), \
                mock.patch.object(self.live, "_ensure_engine",
                                  lambda: True), \
                mock.patch.object(self.live, "_duck", lambda _on: None):
            self.live.pressToTalk()
        failed = self.events("audio_input_open_failed")
        self.assertTrue(failed, "отказ открытия микрофона не записан")
        self.assertEqual(failed[-1]["status"], "FAILED")
        self.assertIn("микрофон", failed[-1]["error"])
        self.assertFalse(self.live._hold_on)
        self.assertEqual(self.live._capture_op, "")

    def test_stream_without_frames_is_no_data_not_success(self):
        self.live._begin_capture("ptt")
        self.live._cap_opened = True
        self.live._cap_rate = 48000
        self.live._cap_frames = 0
        self.live._finish_capture("release")
        no_data = self.events("audio_capture_no_data")
        self.assertTrue(no_data)
        self.assertEqual(no_data[-1]["status"], "FAILED")
        self.assertFalse(any(e["status"] == "SUCCESS" for e in self.events()))

    def test_first_frame_and_capture_ok_share_one_operation(self):
        self.live._begin_capture("ptt")
        op = self.live._capture_op
        self.live._cap_opened = True
        self.live._cap_rate = 16000
        indata = mock.MagicMock()
        speech = self.le.np.zeros(16000, dtype="float32")
        speech[4000:] = 0.2
        indata.__getitem__.return_value.copy.return_value = speech
        self.live._hold_on = True
        self.live._cont_callback(indata, 16000, None, None)
        # Речь уже распознана VAD: проверяем именно фиксацию завершения.
        self.live._cont_has_speech = True
        self.live._strong_blocks = 2
        self.live._flush_segment()
        # Обработка сегмента идёт в воркере, а не в аудио-колбэке.
        self.live._seg_queue.join()
        ok = self.events("audio_capture_ok")
        self.assertTrue(ok, "успешный захват не отмечен")
        self.assertEqual(ok[-1]["op_id"], op)
        self.assertEqual(ok[-1]["status"], "SUCCESS")
        self.assertGreater(ok[-1]["frames"], 0)
        self.assertGreater(ok[-1]["rms"], 0)


class ProcessInfoTests(unittest.TestCase):
    def setUp(self):
        import live_client
        self.lc = live_client
        self.tr = live_client.LiveTranslator(None, "", "")

    def test_dead_process_reports_exit_code(self):
        proc = mock.Mock()
        proc.poll.return_value = 5
        self.tr.proc = proc
        self.tr.exit_code = 5
        info = self.tr.process_info()
        self.assertFalse(info["alive"])
        self.assertEqual(info["state"], "EXITED")
        self.assertEqual(info["exit_code"], 5)

    def test_alive_process_is_running(self):
        proc = mock.Mock()
        proc.poll.return_value = None
        self.tr.proc = proc
        info = self.tr.process_info()
        self.assertTrue(info["alive"])
        self.assertEqual(info["state"], "RUNNING")


class ExportFlowTests(unittest.TestCase):
    """Экспорт из AppState: поток, сигнал и живое приложение после ошибки."""

    def setUp(self):
        try:
            from PySide6.QtWidgets import QApplication
            from PySide6.QtTest import QTest
        except Exception as exc:  # noqa: BLE001
            self.skipTest(f"нет PySide6: {exc}")
        self.app = QApplication.instance() or QApplication([])
        self.QTest = QTest
        import app_state
        import diagnostics as app_diag
        self.app_state = app_state
        self._tmp = tempfile.TemporaryDirectory()
        self._p1 = mock.patch.object(app_state.sp, "workspace",
                                     return_value=self._tmp.name)
        self._p1.start()
        self.diag = app_diag.Diagnostics()
        self._p2 = mock.patch.object(app_diag, "get", lambda: self.diag)
        self._p2.start()
        self.state = app_state.AppState()

    def tearDown(self):
        try:
            self.state.shutdown()
        except Exception:
            pass
        self._p2.stop()
        self._p1.stop()
        self._tmp.cleanup()

    def wait_done(self):
        for _ in range(100):
            if self.state.reportStatus != "собираю…":
                return True
            self.QTest.qWait(50)
        return False

    def test_success_updates_status_and_creates_zip(self):
        path = os.path.join(self._tmp.name, "reports", "r.zip")
        self.state.collectReportTo(path)
        self.assertTrue(self.wait_done())
        self.assertTrue(self.state.reportStatus.startswith("готово"))
        self.assertTrue(zipfile.is_zipfile(path))
        self.assertEqual(self.state.reportPath, path)

    def test_failure_keeps_app_alive_and_allows_retry(self):
        bad = os.path.join(self._tmp.name, "reports")
        os.makedirs(bad)
        self.state.collectReportTo(bad)          # путь — каталог
        self.assertTrue(self.wait_done())
        self.assertTrue(self.state.reportStatus.startswith("не собрался"))
        # повторный экспорт после ошибки работает
        good = os.path.join(self._tmp.name, "reports", "again.zip")
        self.state.collectReportTo(good)
        self.assertTrue(self.wait_done())
        self.assertTrue(self.state.reportStatus.startswith("готово"))
        self.assertTrue(zipfile.is_zipfile(good))


class ExportRobustnessTests(unittest.TestCase):
    def test_failed_zip_leaves_no_part_file(self):
        import diagnostics_core as dc
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "blocked.zip")
            with mock.patch.object(dc.zipfile, "ZipFile",
                                   side_effect=OSError("диск недоступен")):
                with self.assertRaises(OSError):
                    dc.build_report(path, events=[],
                                    environment={"os": {}})
            self.assertFalse(os.path.exists(path + ".part"))

    def test_report_is_written_atomically_and_readable(self):
        import diagnostics_core as dc
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "sub", "r.zip")
            dc.build_report(path, events=[{"op_id": "o", "stage": "ASR",
                                           "status": "SUCCESS", "ts": time.time()}],
                            environment={"os": {}})
            self.assertTrue(zipfile.is_zipfile(path))
            with zipfile.ZipFile(path) as zf:
                self.assertIn("report.json", zf.namelist())


if __name__ == "__main__":
    unittest.main()
