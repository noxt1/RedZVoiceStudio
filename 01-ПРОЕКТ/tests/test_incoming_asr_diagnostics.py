"""Диагностика входящего ASR: уровень захваченного звука виден в логе.

Владелец жалуется на плохое распознавание испанской речи. До этого
изменения входящий канал не писал ни RMS, ни пика, ни шумового пола —
нельзя было отличить «тихо захватилось», «шум вместо речи» и «ASR
ошибся». Тесты проверяют, что метрика считается ДО нормализации, что
тишина/ровный шум отсекаются, а тихая речь всё равно доходит до ASR.
"""

from __future__ import annotations

import os
import sys
import unittest
from unittest import mock

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _path in (ROOT, os.path.join(ROOT, "tools"), os.path.join(ROOT, "app")):
    if _path not in sys.path:
        sys.path.insert(0, _path)

import live_translate  # noqa: E402


class _Segment:
    def __init__(self, text: str) -> None:
        self.text = text
        self.no_speech_prob = 0.1
        self.avg_logprob = -0.2
        self.compression_ratio = 1.1


class _Info:
    language = "es"
    language_probability = 0.9


class FakeAsr:
    """Минимальный ASR-двойник: запоминает вход, отдаёт заданный текст."""

    def __init__(self, text: str = "hola amigo") -> None:
        self.text = text
        self.calls: list[np.ndarray] = []

    def transcribe(self, audio, **kwargs):
        self.calls.append(np.asarray(audio, dtype=np.float32).copy())
        return iter([_Segment(self.text)]), _Info()


def _pcm(signal: np.ndarray) -> bytes:
    return (np.clip(signal, -1.0, 1.0) * 32767).astype(np.int16).tobytes()


class IncomingAsrLevelTests(unittest.TestCase):
    def setUp(self):
        self.lines: list[str] = []
        self._old_log = live_translate.log
        live_translate.log = self.lines.append
        self.engine = live_translate.Engine()
        self.engine.asr = FakeAsr()
        self.engine.peer_lang = "es"
        self.engine.peer_lang_confirmed = "es"
        self.sr = live_translate.SR_ASR

    def tearDown(self):
        live_translate.log = self._old_log

    def _speech(self, seconds: float = 1.2,
                amplitude: float = 0.05) -> np.ndarray:
        t = np.arange(int(self.sr * seconds)) / float(self.sr)
        # Речеподобная структура: чередование слогов и пауз. Ровный тон
        # структурный VAD справедливо считает шумом, поэтому огибающая
        # должна иметь выраженные тихие и громкие участки.
        syllable = (np.sin(2 * np.pi * 3.0 * t) > -0.25).astype(np.float64)
        envelope = 0.02 + 0.98 * syllable
        return (amplitude * envelope * np.sin(2 * np.pi * 180.0 * t)
                ).astype(np.float32)

    def test_level_is_logged_before_normalisation(self):
        text, lang = self.engine.transcribe_peer(
            _pcm(self._speech()), self.sr, partial=True)
        self.assertEqual((text, lang), ("hola amigo", "es"))
        marker = [line for line in self.lines if line.startswith("[asr:in]")]
        self.assertEqual(len(marker), 1, self.lines)
        line = marker[0]
        self.assertIn("rms=", line)
        self.assertIn("пик=", line)
        self.assertIn("шум=", line)
        self.assertIn("клип=", line)
        expected_rms = 20.0 * np.log10(
            max(float(np.sqrt(np.mean(self._speech().astype(np.float64) ** 2))),
                1e-9))
        actual = float(line.split("rms=")[1].split("дБ")[0])
        self.assertAlmostEqual(actual, expected_rms, delta=0.6)

    def test_asr_still_receives_peak_normalised_audio(self):
        self.engine.transcribe_peer(_pcm(self._speech()), self.sr,
                                    partial=True)
        received = self.engine.asr.calls[0]
        self.assertAlmostEqual(float(np.abs(received).max()), 0.7, places=2)

    def test_quiet_speech_is_not_dropped_by_the_level_gate(self):
        # Тихо, но структура «речь»: гейт уровня не должен выбрасывать.
        text, _lang = self.engine.transcribe_peer(
            _pcm(self._speech(amplitude=0.002)), self.sr, partial=True)
        self.assertEqual(text, "hola amigo")

    def test_constant_noise_is_skipped_as_no_speech(self):
        noise = (0.01 * np.random.default_rng(7).standard_normal(
            int(self.sr * 1.5))).astype(np.float32)
        text, _lang = self.engine.transcribe_peer(_pcm(noise), self.sr,
                                                 partial=True)
        self.assertEqual(text, "")
        self.assertEqual(self.engine._asr_skip, "no_speech")
        self.assertEqual(self.engine.asr.calls, [])

    def test_missing_script_error_keeps_original_cause_text(self):
        # Контракт ошибки: конкретный путь и подсказка, без подмены причины.
        engine = self.engine
        events: list[dict] = []
        old_emit = live_translate.emit
        live_translate.emit = events.append
        try:
            with mock.patch.object(live_translate, "_download_script",
                                   return_value=""):
                engine.verify_repo = lambda repo: {"id": repo, "ok": True,
                                                   "size_mb": 1.0,
                                                   "missing": []}
                ok = engine.download_repos(["fake/model"], "fake/model")
        finally:
            live_translate.emit = old_emit
        self.assertFalse(ok)
        errors = [e for e in events
                  if e.get("event") == "download" and e.get("state") == "ERROR"
                  and e.get("message")]
        self.assertTrue(errors)
        message = errors[-1]["message"]
        self.assertIn("download_model.py", message)


if __name__ == "__main__":
    unittest.main()
