"""Регрессии CR5: перевод без TTS, восстановление MT и честный READY.

Диагностический лог CR4 (2026-12-03) показал: модель перевода грузится
успешно, но сразу после этого `_checked_chain` считает цепочку битой и
перевод не запускается. Здесь проверяются гарантии, которые не должны
зависеть от причины порчи кэша:

* перевод — самостоятельный результат, TTS к нему не причастен;
* пустой маршрут не выдаёт русский текст за перевод;
* испорченный кэш восстанавливается, а причина пишется в лог;
* READY у TTS выдаётся только после успешного тестового синтеза;
* установка старого формата (`%LOCALAPPDATA%\\Auraloom`) обнаруживается.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import types
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for path in (os.path.join(ROOT, "app"), os.path.join(ROOT, "tools"),
             os.path.join(ROOT, "tools", "installer"),
             os.path.join(ROOT, "app", "qtapp")):
    if path not in sys.path:
        sys.path.insert(0, path)

import live_translate as lt  # noqa: E402
import tts_backends  # noqa: E402


def _pair():
    tok = types.SimpleNamespace(batch_decode=lambda *a, **k: [])
    model = types.SimpleNamespace(generate=lambda *a, **k: None)
    return tok, model


class ChainProblemTests(unittest.TestCase):
    def test_problem_names_the_bad_element(self):
        self.assertIn("bool", lt._chain_problem([(False, object())]))
        self.assertIn("None", lt._chain_problem([(None, object())]))
        self.assertIn("элемент 0", lt._chain_problem(["модель"]))
        self.assertEqual(lt._chain_problem([_pair()]), "")

    def test_empty_route_is_not_damage(self):
        self.assertTrue(lt._chain_ok([]))


class ChainRecoveryTests(unittest.TestCase):
    def test_poisoned_cache_is_reloaded_once(self):
        eng = lt.Engine()
        eng._mt_cache["chain:es"] = [(False, False)]
        good = [_pair()]

        def loader():
            eng._mt_cache["chain:es"] = good
            return good

        with mock.patch.object(lt, "log"):
            chain = eng._checked_chain("chain:es", loader)
        self.assertIs(chain, good)

    def test_second_failure_clears_whole_cache_and_recovers(self):
        eng = lt.Engine()
        eng._mt_cache["chain:es"] = [(False, False)]
        eng._mt_cache["rev:es:ru"] = [(False, False)]
        good = [_pair()]
        calls = []

        def loader():
            calls.append(1)
            if len(calls) < 3:
                eng._mt_cache["chain:es"] = [(False, False)]
                return eng._mt_cache["chain:es"]
            eng._mt_cache["chain:es"] = good
            return good

        with mock.patch.object(lt, "log"):
            chain = eng._checked_chain("chain:es", loader)
        self.assertIs(chain, good)
        self.assertNotIn("rev:es:ru", eng._mt_cache)

    def test_unrecoverable_chain_reports_reason(self):
        eng = lt.Engine()

        def loader():
            return [(object(), None)]

        with mock.patch.object(lt, "log"):
            with self.assertRaises(lt.ChainAlignmentError) as cm:
                eng._checked_chain("chain:es", loader)
        self.assertIn("модель = None", str(cm.exception))


class TranslationIndependenceTests(unittest.TestCase):
    def test_missing_route_never_returns_source_text(self):
        eng = lt.Engine()
        eng.lang = "es"
        with mock.patch.object(eng, "_checked_chain", return_value=[]):
            with mock.patch.object(lt, "log"):
                out = eng.translate_text("Раз, два, три.")
        self.assertEqual(out, "")
        self.assertTrue(eng._last_partial)
        self.assertIn("нет модели перевода", eng._last_partial_detail["reason"])

    def test_translation_is_returned_without_tts(self):
        eng = lt.Engine()
        eng.lang = "es"
        eng.tts_backend = None
        eng.tts = None
        tok, model = _pair()

        def run_chain(parts, chain, **kw):
            return [f"ES<{p}>" for p in parts]

        with mock.patch.object(eng, "_checked_chain", return_value=[(tok, model)]):
            with mock.patch.object(eng, "_run_chain", side_effect=run_chain):
                out = eng.translate_text("Привет. Как дела?")
        self.assertEqual(out, "ES<Привет.> ES<Как дела?>")
        self.assertFalse(eng._last_partial)


class FakeTtsModule:
    """Минимальный tts_backends для проверки состояний без весов."""

    def __init__(self, backend):
        self.backend = backend

    def engine_spec(self, engine_id):
        return {"title": engine_id, "repo": engine_id,
                "license": "", "streaming": False, "languages": ["es"],
                "extra_repos": []}

    def create(self, engine_id):
        return self.backend

    def model_installed(self, engine_id):
        return True


class TtsReadyTests(unittest.TestCase):
    def setUp(self):
        self.eng = lt.Engine()
        self.eng.tts_engine = "zonos3-mini"
        self.ref = os.path.join(tempfile.gettempdir(), "cr5_ref.wav")
        open(self.ref, "wb").close()
        self.eng._emit_tts_state = mock.Mock()

    def backend(self, warm):
        b = mock.Mock()
        b.load_ms = 1
        b.reference_seconds = 1.0
        b.loaded = True
        b.unload = mock.Mock()
        b.warmup.return_value = warm
        b.warmup_error = "" if warm else "RuntimeError: нет звука"
        return b

    def test_failed_warmup_is_error_not_ready(self):
        b = self.backend(False)
        with mock.patch.object(lt, "tts_backends", FakeTtsModule(b)), \
                mock.patch.object(lt, "policy", None), \
                mock.patch.object(lt, "log"):
            with self.assertRaises(RuntimeError):
                self.eng._load_tts_backend("zonos3-mini", self.ref)
        states = [c.args[0] for c in self.eng._emit_tts_state.call_args_list]
        self.assertIn("ERROR", states)
        self.assertNotIn("READY", states)
        self.assertIsNone(self.eng.tts_backend)

    def test_successful_warmup_is_ready(self):
        b = self.backend(True)
        with mock.patch.object(lt, "tts_backends", FakeTtsModule(b)), \
                mock.patch.object(lt, "policy", None), \
                mock.patch.object(lt, "emit"), \
                mock.patch.object(lt, "log"):
            self.eng._load_tts_backend("zonos3-mini", self.ref)
        states = [c.args[0] for c in self.eng._emit_tts_state.call_args_list]
        self.assertEqual(states[-1], "READY")

    def test_stale_switch_does_not_announce_ready(self):
        b = self.backend(True)
        self.eng._tts_seq = 5
        with mock.patch.object(lt, "tts_backends", FakeTtsModule(b)), \
                mock.patch.object(lt, "policy", None), \
                mock.patch.object(lt, "log"):
            self.eng._load_tts_backend("zonos3-mini", self.ref, seq=4)
        states = [c.args[0] for c in self.eng._emit_tts_state.call_args_list]
        self.assertNotIn("READY", states)
        self.assertIsNone(self.eng.tts_backend)


class QwenWarmupTests(unittest.TestCase):
    def test_failed_synthesis_is_reported(self):
        b = tts_backends.QwenBackend("qwen3-tts-1.7b")
        with mock.patch.object(b, "stream", side_effect=RuntimeError("boom")):
            self.assertFalse(b.warmup("es"))
        self.assertIn("boom", b.warmup_error)

    def test_empty_stream_is_not_ready(self):
        b = tts_backends.QwenBackend("qwen3-tts-1.7b")
        with mock.patch.object(b, "stream", return_value=iter(())):
            self.assertFalse(b.warmup("es"))
        self.assertIn("не выдал", b.warmup_error)


class LegacyInstallDetectionTests(unittest.TestCase):
    def test_old_localappdata_install_is_found(self):
        import detection

        with tempfile.TemporaryDirectory() as tmp:
            legacy = os.path.join(tmp, "Auraloom")
            os.makedirs(os.path.join(legacy, "app"))
            exe = os.path.join(legacy, "app", "Auraloom.exe")
            open(exe, "wb").close()
            with open(os.path.join(legacy, "install.json"), "w",
                      encoding="utf-8") as fh:
                json.dump({"version": "2026.11.30-rc3",
                           "exe": exe}, fh)
            env = {"LOCALAPPDATA": tmp,
                   "AURALOOM_REG_KEY": "Software\\Auraloom-CR5-Tests"}
            with mock.patch.dict(os.environ, env, clear=False):
                found = detection.detect()
            self.assertIsNotNone(found)
            self.assertEqual(found.version, "2026.11.30-rc3")
            self.assertTrue(found.valid)


if __name__ == "__main__":
    unittest.main()
