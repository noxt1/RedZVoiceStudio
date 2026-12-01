"""RC3: `incoming_on` — настройка, движок и повторы из истории.

Симптом из диагностического ZIP: в `ui_settings.json` лежит
`incoming_on: false`, а в `live_engine.log` — команды `incoming_speak` с
русским текстом. Причина — повтор из истории (`liveEngine.replay`) шёл
мимо флага и через тот же канал, что входящий перевод.

Тесты проверяют поведение движка и AppState, а не наличие строки в коде.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = os.path.join(ROOT, "app")
QTAPP = os.path.join(APP, "qtapp")
for path in (APP, QTAPP):
    if path not in sys.path:
        sys.path.insert(0, path)


def _qt_app():
    from PySide6.QtCore import QCoreApplication

    return QCoreApplication.instance() or QCoreApplication([])


class _StateStub:
    """Минимальный AppState для движка: только входящий флаг."""

    def __init__(self, incoming: bool) -> None:
        self.incomingOn = bool(incoming)


class ReplayGateTests(unittest.TestCase):
    """Повтор из истории — тот же канал, значит тот же флаг."""

    def setUp(self):
        self.app = _qt_app()
        from live_engine import LiveEngine

        self.live = LiveEngine()
        self.live._translator = mock.Mock()
        self.live._translator.ready = True
        self.live._translator.incoming_speak = mock.Mock(return_value=True)
        self.live._watchdog.start = mock.Mock()
        self.live._suppress_capture = mock.Mock()
        self.errors: list[str] = []
        self.live.errorMessage.connect(self.errors.append)

    def test_replay_is_blocked_when_incoming_off(self):
        self.assertFalse(self.live.incomingOn)
        self.live.replay("Раз, два, три")
        self.live._translator.incoming_speak.assert_not_called()
        self.assertTrue(self.errors)
        self.assertIn("включи", self.errors[-1])
        self.assertFalse(self.live.incomingActive)

    def test_replay_works_when_incoming_on(self):
        self.live._incoming_on = True
        self.live.replay("  Раз, два, три  ")
        self.live._translator.incoming_speak.assert_called_once()
        args, kwargs = self.live._translator.incoming_speak.call_args
        self.assertEqual(args[0], "Раз, два, три")
        self.assertEqual(kwargs.get("lang"), "ru")
        self.assertEqual(args[1], 1)

    def test_replay_needs_ready_engine(self):
        self.live._incoming_on = True
        self.live._translator.ready = False
        self.live.replay("Привет")
        self.live._translator.incoming_speak.assert_not_called()
        self.assertTrue(self.errors)


class IncomingFlagSyncTests(unittest.TestCase):
    """Флаг берётся из настройки, а не из копии, снятой при attach()."""

    def setUp(self):
        self.app = _qt_app()
        from live_engine import LiveEngine

        self.live = LiveEngine()
        self.live._translator = mock.Mock()
        self.live._translator.ready = True
        self.live._translator.incoming_speak = mock.Mock(return_value=True)
        self.live._watchdog.start = mock.Mock()
        self.live._suppress_capture = mock.Mock()
        self.live._stop_capture = mock.Mock()
        self.live._clear_incoming = mock.Mock()
        self.errors: list[str] = []
        self.live.errorMessage.connect(self.errors.append)

    def test_peer_text_is_silent_when_incoming_off(self):
        self.live._on_event("peer_text", {"lang": "ru", "src": "Привет",
                                          "ru": "Привет"})
        self.live._translator.incoming_speak.assert_not_called()
        self.assertFalse(self.live.incomingActive)

    def test_stale_engine_flag_does_not_speak_after_state_off(self):
        # Движок думает, что входящий включён, но пользователь его выключил.
        self.live._incoming_on = True
        self.live._state_obj = _StateStub(False)
        self.live._on_event("peer_text", {"lang": "es", "src": "Hola",
                                          "ru": "Привет"})
        self.live._translator.incoming_speak.assert_not_called()
        self.assertFalse(self.live.incomingOn)

    def test_stale_engine_flag_speaks_after_state_on(self):
        self.live._state_obj = _StateStub(True)
        self.live._on_event("peer_text", {"lang": "es", "src": "Hola",
                                          "ru": "Привет"})
        self.live._translator.incoming_speak.assert_called_once()

    def test_replay_respects_state_flag(self):
        self.live._state_obj = _StateStub(False)
        self.live._incoming_on = True
        self.live.replay("Привет")
        self.live._translator.incoming_speak.assert_not_called()


class IncomingToggleTests(unittest.TestCase):
    """ON/OFF на лету: без висящих потоков и дублей захвата."""

    def setUp(self):
        self.app = _qt_app()
        from live_engine import LiveEngine

        self.live = LiveEngine()
        self.live._clear_incoming = mock.Mock()
        self.live._stop_capture = mock.Mock(
            side_effect=lambda: setattr(self.live, "_capture_on", False))
        self.live._capture_on = True

        def _start():
            self.live._capture_on = True
            return True

        self.live.startCapture = mock.Mock(side_effect=_start)

    def test_off_stops_capture_and_clears_incoming(self):
        self.live.setIncomingEnabled(False)
        self.live._stop_capture.assert_called_once()
        self.live._clear_incoming.assert_called_once()
        self.assertFalse(self.live.incomingOn)
        # исходящий канал не затронут: микрофон и PTT выключает только
        # пользователь, а не тумблер входящего
        self.assertTrue(self.live.outgoingOn)

    def test_on_starts_capture_once(self):
        self.live._capture_on = False
        self.live.setIncomingEnabled(True)
        self.live.setIncomingEnabled(True)
        self.live.setIncomingEnabled(True)
        self.assertEqual(self.live.startCapture.call_count, 1)
        self.assertTrue(self.live.incomingOn)

    def test_off_then_on_does_not_duplicate_streams(self):
        self.live._capture_on = False
        self.live.setIncomingEnabled(True)
        self.live.setIncomingEnabled(False)
        self.live.setIncomingEnabled(True)
        self.assertEqual(self.live.startCapture.call_count, 2)  # ровно по разу


class AttachAndSettingsTests(unittest.TestCase):
    """Загрузка/перезапуск: настройка переживает старт и не теряется."""

    def setUp(self):
        self.app = _qt_app()
        import app_state

        self.app_state = app_state
        self.tmp = tempfile.mkdtemp()
        self.patch = mock.patch.object(app_state.sp, "workspace",
                                       return_value=self.tmp)
        self.patch.start()

    def tearDown(self):
        self.patch.stop()

    def _settings(self) -> dict:
        path = os.path.join(self.tmp, "ui_settings.json")
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)

    def test_false_survives_restart_and_attach_stays_off(self):
        from live_engine import LiveEngine

        state = self.app_state.AppState()
        state.setIncoming(False)
        state.shutdown()

        # «перезапуск»: новые AppState и движок, как в main.py
        state2 = self.app_state.AppState()
        self.assertFalse(state2.incomingOn)
        live = LiveEngine()
        live.startCapture = mock.Mock(return_value=True)
        live.attach(state2)
        self.assertFalse(live.incomingOn)
        live.startCapture.assert_not_called()
        self.assertFalse(self._settings()["incoming_on"])
        state2.shutdown()

    def test_true_survives_restart(self):
        from live_engine import LiveEngine

        state = self.app_state.AppState()
        state.setIncoming(True)
        state.shutdown()

        state2 = self.app_state.AppState()
        self.assertTrue(state2.incomingOn)
        live = LiveEngine()
        live.attach(state2)
        self.assertTrue(live.incomingOn)
        state2.shutdown()

    def test_engine_refusal_does_not_desync_settings(self):
        state = self.app_state.AppState()
        state._live_engine = mock.Mock()
        state._live_engine.setIncomingEnabled = mock.Mock(
            side_effect=RuntimeError("движок занят"))
        state._save_settings()          # настройка уже лежит на диске
        state.setIncoming(True)
        self.assertFalse(state.incomingOn)
        self.assertFalse(self._settings()["incoming_on"])
        state.shutdown()


if __name__ == "__main__":
    unittest.main()
