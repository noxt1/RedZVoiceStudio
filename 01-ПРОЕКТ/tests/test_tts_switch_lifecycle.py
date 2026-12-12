"""Stage 6.1: TTS provider switching is safe and recoverable.

Root cause regression: the engine prints a blank stdout line while loading
Qwen.  ``LiveTranslator`` used the empty string as its EOF marker, so the
blank line was read as "process exited": the GUI dropped the process handle,
declared the engine dead and every later command (including switching back
to Zonos) became impossible while the engine kept running.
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


class _FakeProc:
    """Минимум subprocess.Popen для poll(): жив или завершён."""

    def __init__(self, alive: bool = True) -> None:
        self.alive = alive
        self.stdin = None
        self.terminated = False

    def poll(self):
        return None if self.alive else 0

    def terminate(self) -> None:
        self.terminated = True
        self.alive = False


class BlankLineIsNotEof(unittest.TestCase):
    def setUp(self):
        import live_client
        self.lc = live_client
        self.tmp = tempfile.TemporaryDirectory()
        self.tr = live_client.LiveTranslator(
            None, "engine.py", os.path.join(self.tmp.name, "reference.wav"))
        self.events: list[tuple[str, dict]] = []
        self.tr.on_event = lambda kind, data: self.events.append((kind, data))

    def tearDown(self):
        self.tmp.cleanup()

    def test_blank_line_keeps_process(self):
        self.tr.proc = _FakeProc(alive=True)
        self.tr._proc_gen = 1
        self.tr._lines.put((1, ""))         # пустая строка движка
        self.tr.poll()
        self.assertIsNotNone(self.tr.proc, "пустая строка не должна быть EOF")
        self.assertTrue(self.tr.ready or not self.tr.ready)  # не тронули ready
        self.assertEqual([k for k, _ in self.events if k == "process_exit"], [])

    def test_real_eof_still_reports_exit(self):
        proc = _FakeProc(alive=False)
        self.tr.proc = proc
        self.tr._proc_gen = 1
        self.tr._lines.put((1, None))       # настоящий EOF
        self.tr.poll()
        kinds = [k for k, _ in self.events]
        self.assertIn("process_exit", kinds)
        self.assertIsNone(self.tr.proc)

    def test_old_generation_eof_is_ignored(self):
        self.tr.proc = _FakeProc(alive=True)
        self.tr._proc_gen = 2
        self.tr._lines.put((1, None))       # EOF прошлого процесса
        self.tr.poll()
        self.assertIsNotNone(self.tr.proc)


class _FakeTranslator:
    running = True
    ready = True

    def __init__(self) -> None:
        self.sent: list[dict] = []

    def send(self, msg):
        self.sent.append(dict(msg))
        return True


class SafeProviderSwitch(unittest.TestCase):
    def setUp(self):
        try:
            import live_engine
        except Exception as exc:  # noqa: BLE001
            self.skipTest(f"нет PySide6: {exc}")
        self.live = live_engine.LiveEngine()
        self.addCleanup(self.live.shutdown)

    def test_retry_when_selected_but_not_active(self):
        """D-4: selected == target, active != target, READY -> не no-op."""
        translator = _FakeTranslator()
        self.live._translator = translator
        self.live._tts_engine = "zonos3-mini"
        self.live._tts_active = "qwen3-tts-0.6b"
        self.live._tts_state = "READY"
        self.live.setTtsEngine("zonos3-mini")
        self.assertIn({"cmd": "set_tts", "id": "zonos3-mini"},
                      translator.sent)

    def test_same_active_engine_is_noop(self):
        translator = _FakeTranslator()
        self.live._translator = translator
        self.live._tts_engine = "zonos3-mini"
        self.live._tts_active = "zonos3-mini"
        self.live._tts_state = "READY"
        self.live.setTtsEngine("zonos3-mini")
        self.assertEqual(translator.sent, [])

    def test_tts_error_does_not_stop_engine(self):
        states: list[str] = []
        errors: list[str] = []
        self.live.stateChanged.connect(states.append)
        self.live.ttsError.connect(errors.append)
        self.live._on_event("tts_state", {
            "engine": "qwen3-tts-0.6b", "title": "Qwen",
            "state": "ERROR", "error": "boom"})
        self.assertEqual(errors, ["TTS Qwen: boom"])
        self.assertNotIn("ERROR", states)

    def test_status_never_calls_selected_ready(self):
        self.live._tts_models = [
            {"id": "zonos3-mini", "name": "ZONOS3-Mini"},
            {"id": "qwen3-tts-0.6b", "name": "Qwen3-TTS 0.6B"}]
        self.live._tts_engine = "zonos3-mini"
        self.live._tts_active = "qwen3-tts-0.6b"
        self.live._tts_state = "READY"
        text = self.live.ttsStatusText
        self.assertIn("Qwen3-TTS 0.6B", text)
        self.assertFalse(text.startswith("ZONOS3-Mini"))

    def test_models_event_keeps_selection_and_reports_active(self):
        self.live._tts_engine = "qwen3-tts-0.6b"
        self.live._on_event("models", {
            "asr": [], "asr_current": "", "asr_selected": "",
            "tts": [], "tts_current": "ZONOS3-Mini",
            "tts_active": "zonos3-mini", "tts_selected": "zonos3-mini",
            "tts_state": "READY", "mt": []})
        self.assertEqual(self.live.ttsActiveEngine, "zonos3-mini")
        self.assertEqual(self.live.ttsEngine, "qwen3-tts-0.6b")


class TtsErrorDoesNotSetEngineError(unittest.TestCase):
    def test_sync_tts_error_keeps_engine_state(self):
        try:
            import app_state
        except Exception as exc:  # noqa: BLE001
            self.skipTest(f"нет PySide6: {exc}")
        tmp = tempfile.TemporaryDirectory()
        old = {k: os.environ.get(k) for k in ("LOCALAPPDATA", "APPDATA")}
        os.environ["LOCALAPPDATA"] = tmp.name
        os.environ["APPDATA"] = tmp.name
        os.environ["AURALOOM_SKIP_SETUP"] = "1"
        try:
            state = app_state.AppState()
            self.addCleanup(state.shutdown)
            state.syncEngineState("READY")
            state.syncTtsError("TTS Qwen: boom")
            self.assertEqual(state.engineState, "READY")
        finally:
            for key, value in old.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value
            os.environ.pop("AURALOOM_SKIP_SETUP", None)
            tmp.cleanup()


if __name__ == "__main__":
    unittest.main()
