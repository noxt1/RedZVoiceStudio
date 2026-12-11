"""Регрессии аудиотракта RC3 по диагностическому ZIP тестера.

Диагностика 2026-11-30 показала два дефекта, которые видно только в
логах реального запуска:

* входящий канал озвучивал РУССКИЙ текст (свою же речь, поймавшую
  loopback), потому что проверялся только код языка от ASR;
* PTT падал с PortAudioError -9997 на устройстве без 44,1 кГц.

Третья часть — локализация `TypeError: 'bool' object is not callable`:
цепочка перевода проверяется до вызова, а первый сбой пишет трассировку.
"""

from __future__ import annotations

import os
import sys
import types
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = os.path.join(ROOT, "app")
TOOLS = os.path.join(ROOT, "tools")
QTAPP = os.path.join(APP, "qtapp")
for path in (APP, TOOLS, QTAPP):
    if path not in sys.path:
        sys.path.insert(0, path)

import live_translate  # noqa: E402
import model_registry  # noqa: E402


class PeerEchoTests(unittest.TestCase):
    """Входящая речь не должна превращаться в русскую озвучку."""

    def setUp(self):
        self.engine = live_translate.Engine()
        self.engine.incoming_lang = "ru"
        self.engine._last_out_src = ("", 0.0)

    def reason(self, text, lang, target="ru"):
        return self.engine._peer_echo_reason(text, lang, target)

    def test_foreign_speech_is_translated(self):
        self.assertEqual(self.reason("Hola, como estas?", "es"), "")

    def test_same_language_is_skipped(self):
        self.assertEqual(self.reason("Привет", "ru"), "same_lang")

    def test_russian_text_mislabelled_as_spanish_is_skipped(self):
        # Реальный лог: ASR определил язык неверно, но текст — русский.
        self.assertEqual(
            self.reason("Светик, я тебя очень сильно люблю.", "es"),
            "own_russian")

    def test_own_recent_utterance_is_skipped(self):
        self.engine._last_out_src = ("Раз, два, три, четыре, пять",
                                     __import__("time").time())
        self.assertEqual(
            self.reason("Раз два три четыре пять", "es"), "own_speech")

    def test_old_own_utterance_is_not_used_forever(self):
        self.engine._last_out_src = ("Hola amigo", 0.0)
        self.assertEqual(self.reason("Hola amigo", "es"), "")

    def test_latin_text_is_not_mistaken_for_russian(self):
        self.assertEqual(live_translate._cyrillic_ratio("Hola amigo"), 0.0)
        self.assertGreater(
            live_translate._cyrillic_ratio("Привет, как дела?"), 0.9)


class ChainGuardTests(unittest.TestCase):
    """Битая цепочка не должна давать «'bool' object is not callable»."""

    def test_bool_instead_of_tokenizer_is_invalid(self):
        self.assertFalse(live_translate._chain_ok([(True, object())]))
        self.assertFalse(live_translate._chain_ok([(object(), True)]))
        self.assertFalse(live_translate._chain_ok(None))
        # Пустой маршрут — не битая цепочка, а отсутствие модели.
        self.assertTrue(live_translate._chain_ok([]))

    def test_real_shaped_chain_is_valid(self):
        tok = types.SimpleNamespace(batch_decode=lambda *a, **k: [])
        model = types.SimpleNamespace(generate=lambda *a, **k: None)
        self.assertTrue(live_translate._chain_ok([(tok, model)]))

    def test_checked_chain_reloads_damaged_cache(self):
        engine = live_translate.Engine()
        tok = types.SimpleNamespace(batch_decode=lambda *a, **k: [])
        model = types.SimpleNamespace(generate=lambda *a, **k: None)
        engine._mt_cache["chain:es"] = [(False, False)]
        calls = []

        def loader():
            calls.append(1)
            engine._mt_cache["chain:es"] = [(tok, model)]
            return engine._mt_cache["chain:es"]

        chain = engine._checked_chain("chain:es", loader)
        self.assertEqual(len(calls), 1)
        self.assertTrue(live_translate._chain_ok(chain))

    def test_translate_uses_checked_chain(self):
        engine = live_translate.Engine()
        engine.lang = "es"
        engine._expected_mb = lambda repo: 0.0
        engine._checked_chain = mock.Mock(
            side_effect=live_translate.ChainAlignmentError("цепочка битая"))
        with mock.patch.object(live_translate, "log"):
            out = engine.translate_text("Привет")
        self.assertEqual(out, "")
        self.assertTrue(engine._last_partial)
        self.assertIn("битая", engine._last_partial_detail["reason"])


class FakePortAudio(Exception):
    pass


class FakeStream:
    attempts: list[int] = []
    supported = {48000}

    def __init__(self, device=None, channels=1, samplerate=44100,
                 dtype="float32", blocksize=0, callback=None):
        FakeStream.attempts.append(int(samplerate))
        if int(samplerate) not in FakeStream.supported:
            raise FakePortAudio("Error opening InputStream: Invalid "
                                "sample rate [PaErrorCode -9997]")
        self.rate = samplerate

    def start(self):
        pass

    def stop(self):
        pass

    def close(self):
        pass


class PttRateTests(unittest.TestCase):
    """-9997 лечится подбором поддерживаемой частоты, без залипания PTT."""

    def setUp(self):
        try:
            import live_engine
        except Exception as exc:  # noqa: BLE001
            self.skipTest(f"нет PySide6: {exc}")
        self.module = live_engine
        self.live = live_engine.LiveEngine()
        self.addCleanup(self.live.shutdown)
        self.live._mic_idx = 3
        FakeStream.attempts = []
        FakeStream.supported = {48000}
        fake_sd = types.SimpleNamespace(
            InputStream=FakeStream,
            query_devices=lambda idx=None: {
                "name": "Микрофон (Razer Seiren Mini)",
                "default_samplerate": 44100.0,
                "max_input_channels": 1},
        )
        self._sd_patch = mock.patch.dict(sys.modules, {"sounddevice": fake_sd})
        self._sd_patch.start()
        self._rate_patch = mock.patch.object(
            self.module.audiodev, "best_rate", return_value=0)
        self._rate_patch.start()

    def tearDown(self):
        self._rate_patch.stop()
        self._sd_patch.stop()

    def test_unsupported_rate_falls_back_to_supported(self):
        errors = []
        self.live.errorMessage.connect(errors.append)
        ok = self.live._open_input(lambda *a: None)
        self.assertTrue(ok, errors)
        self.assertEqual(self.live._cap_sr, 48000)
        self.assertNotIn(44100, [r for r in FakeStream.attempts
                                  if r == self.live._cap_sr][:0])
        self.assertIn(44100, FakeStream.attempts)
        self.assertEqual(FakeStream.attempts[-1], 48000)
        self.live._close_input()

    def test_all_rates_failing_leaves_no_hung_state(self):
        FakeStream.supported = set()
        self.live._hold_on = True
        self.live._cont_on = True
        errors = []
        self.live.errorMessage.connect(errors.append)
        ok = self.live._open_input(lambda *a: None)
        self.assertFalse(ok)
        self.assertFalse(self.live._hold_on)
        self.assertFalse(self.live._cont_on)
        self.assertIsNone(self.live._stream)
        self.assertTrue(errors)
        self.assertIn("не открывается", errors[-1])
        self.assertIn("Invalid sample rate", errors[-1])


if __name__ == "__main__":
    unittest.main()
