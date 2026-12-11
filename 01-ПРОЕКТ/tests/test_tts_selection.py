"""TTS: выбор, работающий движок и сохранение — три разных состояния.

Дефект RC1: после выбора TTS сообщение обещало применение «при следующем
запуске», а индикатор «Выбрана» не менялся. Причина — `_tts_engine` в
LiveEngine был одновременно и выбором, и «что сейчас в памяти»: события
`catalog`/`models`/`tts_state` перезаписывали выбор фактическим движком,
а при незапущенном движке состояние оставалось LOADING.
"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = os.path.join(ROOT, "app")
QTAPP = os.path.join(APP, "qtapp")
TOOLS = os.path.join(ROOT, "tools")
for path in (APP, QTAPP, TOOLS):
    if path not in sys.path:
        sys.path.insert(0, path)


class FakeTranslator:
    running = True
    ready = True

    def __init__(self):
        self.sent: list[dict] = []

    def send(self, msg):
        self.sent.append(dict(msg))
        return True


class LiveEngineCase(unittest.TestCase):
    def setUp(self):
        try:
            import live_engine
        except Exception as exc:  # noqa: BLE001
            self.skipTest(f"нет PySide6: {exc}")
        self.module = live_engine
        self.live = live_engine.LiveEngine()
        self.addCleanup(self.live.shutdown)

    def test_selection_without_engine_updates_immediately(self):
        changed = []
        self.live.ttsChanged.connect(lambda: changed.append(self.live.ttsEngine))
        self.live.setTtsEngine("qwen3-tts-0.6b")
        self.assertEqual(self.live.ttsEngine, "qwen3-tts-0.6b")
        self.assertEqual(changed[-1], "qwen3-tts-0.6b")
        self.assertEqual(self.live.ttsState, "SELECTED")
        self.assertIn("выбрана", self.live.ttsStatusText)

    def test_selection_with_running_engine_sends_command(self):
        translator = FakeTranslator()
        self.live._translator = translator
        self.live.setTtsEngine("qwen3-tts-0.6b")
        self.assertIn({"cmd": "set_tts", "id": "qwen3-tts-0.6b"},
                      translator.sent)
        self.assertEqual(self.live.ttsState, "LOADING")

    def test_catalog_event_does_not_overwrite_selection(self):
        self.live.setTtsEngine("qwen3-tts-0.6b")
        self.live._on_event("tts_state", {"engine": "zonos3-mini",
                                          "state": "STOPPED"})
        self.assertEqual(self.live.ttsEngine, "qwen3-tts-0.6b")
        self.assertEqual(self.live.ttsActiveEngine, "zonos3-mini")
        # «Выбрана» и «Работает» — разные состояния.
        self.assertNotEqual(self.live.ttsState, "READY")

    def test_ready_marks_active_engine_only(self):
        self.live.setTtsEngine("qwen3-tts-0.6b")
        self.live._on_event("tts_ready", {"engine": "qwen3-tts-0.6b",
                                          "title": "Qwen", "stats": {}})
        self.assertEqual(self.live.ttsState, "READY")
        self.assertEqual(self.live.ttsActiveEngine, "qwen3-tts-0.6b")

    def test_load_error_is_not_ready(self):
        self.live.setTtsEngine("qwen3-tts-0.6b")
        self.live._on_event("tts_error", {"message": "веса не загрузились"})
        self.assertEqual(self.live.ttsState, "ERROR")
        self.assertNotEqual(self.live.ttsState, "READY")
        self.assertIn("веса не загрузились", self.live.ttsStatusText)

    def test_engine_state_keeps_choice_after_restart(self):
        # attach() восстанавливает сохранённый выбор, но не выдаёт его за
        # работающий движок.
        state = _DummyState(ttsEngine="qwen3-tts-0.6b")
        self.live.attach(state)
        self.assertEqual(self.live.ttsEngine, "qwen3-tts-0.6b")
        self.assertEqual(self.live.ttsActiveEngine, "")
        self.assertEqual(self.live.ttsState, "SELECTED")


class _Signal:
    def __init__(self):
        self._slots = []

    def connect(self, slot):
        self._slots.append(slot)

    def emit(self, *args):
        for slot in list(self._slots):
            slot(*args)


class _DummyState:
    """Минимум, который нужен attach(): свойства и сигналы AppState."""

    def __init__(self, **kwargs):
        self.voiceVolume = 100
        self.incomingVolume = 100
        self.incomingOn = False
        self.outgoingOn = True
        self.asrModel = ""
        self.liveliness = 1
        self.autoDownload = False
        self.mode = "balanced"
        self.srcLang = "ru"
        self.targetLang = "es"
        self.peerLang = "auto"
        self.incomingLang = "ru"
        self.ttsEngine = "zonos3-mini"
        self.devicesChanged = _Signal()
        self.stateChanged = _Signal()
        for key, value in kwargs.items():
            setattr(self, key, value)

    def syncEngineState(self, *args):
        pass

    def syncEngineError(self, *args):
        pass


class AppStatePersistence(unittest.TestCase):
    """Выбор сохраняется в ui_settings.json и читается после перезапуска."""

    def setUp(self):
        try:
            import app_state
        except Exception as exc:  # noqa: BLE001
            self.skipTest(f"нет PySide6: {exc}")
        self.module = app_state
        self._tmp = tempfile.TemporaryDirectory()
        self._old = {k: os.environ.get(k) for k in ("LOCALAPPDATA", "APPDATA")}
        os.environ["LOCALAPPDATA"] = self._tmp.name
        os.environ["APPDATA"] = self._tmp.name
        os.environ["AURALOOM_SKIP_SETUP"] = "1"

    def tearDown(self):
        for key, value in self._old.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        os.environ.pop("AURALOOM_SKIP_SETUP", None)
        self._tmp.cleanup()

    def test_choice_survives_restart(self):
        state = self.module.AppState()
        self.addCleanup(state.shutdown)
        state.setTtsEngine("qwen3-tts-0.6b")
        self.assertEqual(state.ttsEngine, "qwen3-tts-0.6b")
        again = self.module.AppState()
        self.addCleanup(again.shutdown)
        self.assertEqual(again.ttsEngine, "qwen3-tts-0.6b")

    def test_xtts_requires_cpml_even_for_selection(self):
        state = self.module.AppState()
        self.addCleanup(state.shutdown)
        state.setTtsEngine("xtts")
        # Без принятия CPML выбор не применяется и не сохраняется.
        self.assertNotEqual(state.ttsEngine, "xtts")


if __name__ == "__main__":
    unittest.main()
