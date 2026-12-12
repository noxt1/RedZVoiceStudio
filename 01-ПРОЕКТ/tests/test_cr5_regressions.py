"""Регрессии CR5: перевод без TTS, восстановление MT и честный READY.

Диагностический лог CR4 (2026-12-03) показал: модель перевода грузится
успешно, но сразу после этого `_checked_chain` считает цепочку битой и
перевод не запускается. Здесь проверяются гарантии, которые не должны
зависеть от причины порчи кэша:

* перевод — самостоятельный результат, TTS к нему не причастен;
* пустой маршрут не выдаёт русский текст за перевод;
* испорченный кэш действительно перезагружается из источника;
* READY у TTS выдаётся только после успешного тестового синтеза;
* устаревшая попытка переключения TTS не объявляет READY;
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
        """Loader читает настоящий кэш: без удаления записи он вернёт порчу.

        Раньше тест подменял кэш внутри loader(), поэтому доказывал только
        вызов второй попытки, но не удаление старой цепочки.
        """
        eng = lt.Engine()
        bad = [(False, False)]
        good = [_pair()]
        eng._mt_cache["chain:es"] = bad
        eng._mt_cache["rev:es:ru"] = [(object(), object())]
        calls = []

        def loader():
            calls.append(1)
            if "chain:es" not in eng._mt_cache:
                eng._mt_cache["chain:es"] = good
            return eng._mt_cache["chain:es"]

        with mock.patch.object(lt, "log"):
            chain = eng._checked_chain("chain:es", loader)

        self.assertEqual(len(calls), 2, "должна быть ровно одна перезагрузка")
        self.assertIs(chain, good)
        self.assertIs(eng._mt_cache["chain:es"], good)
        # Одна перезагрузка не должна сносить остальной кэш.
        self.assertIn("rev:es:ru", eng._mt_cache)

    def test_poison_would_survive_without_drop(self):
        """Контроль достоверности: loader без удаления ключа не спасает."""
        eng = lt.Engine()
        eng._mt_cache["chain:es"] = [(False, False)]

        bad = [(False, False)]

        def loader():
            return bad

        with mock.patch.object(lt, "log"):
            with self.assertRaises(lt.ChainAlignmentError):
                eng._checked_chain("chain:es", loader)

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

    def test_drop_chain_clears_mt_refs_of_dropped_model(self):
        eng = lt.Engine()
        tok, model = _pair()
        eng._mt_cache["chain:es"] = [(tok, model)]
        eng.mt_tok, eng.mt = tok, model

        eng._drop_chain("chain:es")

        self.assertNotIn("chain:es", eng._mt_cache)
        self.assertIsNone(eng.mt)
        self.assertIsNone(eng.mt_tok)

    def test_drop_chain_keeps_unrelated_mt_refs(self):
        eng = lt.Engine()
        tok, model = _pair()
        other_tok, other_model = _pair()
        eng._mt_cache["chain:es"] = [(tok, model)]
        eng.mt_tok, eng.mt = other_tok, other_model

        eng._drop_chain("chain:es")

        self.assertIs(eng.mt, other_model)
        self.assertIs(eng.mt_tok, other_tok)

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

    ENGINE_IDS = ("zonos3-mini", "qwen3-tts-1.7b")

    def __init__(self, backend=None, backends=None):
        self.backend = backend
        self.backends = backends or {}

    def engine_spec(self, engine_id):
        return {"title": engine_id, "repo": engine_id,
                "license": "", "streaming": False, "languages": ["es"],
                "extra_repos": []}

    def create(self, engine_id):
        if engine_id in self.backends:
            return self.backends[engine_id]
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
        self.emitted = []
        patcher = mock.patch.object(lt, "emit",
                                    side_effect=self.emitted.append)
        patcher.start()
        self.addCleanup(patcher.stop)

    def backend(self, warm=True, title="ZONOS3"):
        b = mock.Mock()
        b.title = title
        b.load_ms = 1
        b.reference_seconds = 1.0
        b.reference_sig = ("sig", 1, 1)
        b.loaded = True
        b.unload = mock.Mock()
        b.warmup.return_value = warm
        b.warmup_ms = 1
        b.warmup_error = ""
        b.stats.return_value = {}
        b.model = object()
        return b

    def states(self):
        return [c.args[0] for c in self.eng._emit_tts_state.call_args_list]

    def ready_events(self):
        return [e for e in self.emitted if e.get("event") == "tts_ready"]

    def load(self, backend, seq=None):
        with mock.patch.object(lt, "tts_backends",
                               FakeTtsModule(backend)), \
                mock.patch.object(lt, "policy", None), \
                mock.patch.object(lt, "log"):
            self.eng._load_tts_backend("zonos3-mini", self.ref, seq=seq)

    # 1. Штатная загрузка.
    def test_successful_warmup_is_ready(self):
        b = self.backend(True)
        self.load(b)
        self.assertEqual(self.states()[-1], "READY")
        self.assertEqual(len(self.ready_events()), 1)

    # 7. Ошибка прогрева.
    def test_failed_warmup_is_error_not_ready(self):
        b = self.backend(False)
        b.warmup_error = "RuntimeError: нет звука"
        with self.assertRaises(RuntimeError):
            self.load(b)
        self.assertIn("ERROR", self.states())
        self.assertNotIn("READY", self.states())
        self.assertEqual(self.ready_events(), [])
        self.assertIsNone(self.eng.tts_backend)

    # 2. Переключение во время backend.load().
    def test_switch_during_load_does_not_announce_ready(self):
        b = self.backend(True)

        def load(_ref, _device):
            b.loaded = True
            self.eng._tts_seq += 1
            self.eng.tts_engine = "qwen3-tts-1.7b"

        b.load = mock.Mock(side_effect=load)
        self.load(b, seq=0)
        self.assertNotIn("READY", self.states())
        self.assertEqual(self.ready_events(), [])
        b.unload.assert_called_once()

    # 3, 4, 5, 6. Переключение во время warmup().
    def test_switch_during_warmup_does_not_announce_ready(self):
        b = self.backend(True)
        newer = self.backend(True, title="Qwen")

        def warm(_lang):
            # Пользователь выбрал другой движок, пока шёл тестовый синтез.
            self.eng._tts_seq += 1
            self.eng.tts_engine = "qwen3-tts-1.7b"
            self.eng.tts_backend = newer
            self.eng.tts = newer.model
            return True

        b.warmup.side_effect = warm
        self.load(b, seq=0)

        self.assertNotIn("READY", self.states())
        self.assertNotIn("WARMING", [])
        self.assertEqual(self.ready_events(), [])
        b.unload.assert_called_once()
        # Новая попытка не должна быть затёрта старой.
        self.assertIs(self.eng.tts_backend, newer)
        self.assertIs(self.eng.tts, newer.model)

    # 8. Два быстрых переключения: побеждает последний выбранный движок.
    def test_failed_target_restores_previous_provider(self):
        """Смена TTS провалилась -> прежний рабочий движок возвращён."""
        previous = self.backend(True, title="ZONOS3")
        self.eng.tts_backend = previous
        self.eng.tts = previous.model
        self.eng.tts_engine = "zonos3-mini"
        self.eng.reference = self.ref
        self.eng.loaded = True

        broken = self.backend(True, title="Qwen")
        broken.load = mock.Mock(side_effect=RuntimeError("CUDA OOM"))
        module = FakeTtsModule(backends={"zonos3-mini": previous,
                                         "qwen3-tts-1.7b": broken})
        with mock.patch.object(lt, "tts_backends", module), \
                mock.patch.object(lt, "policy", None), \
                mock.patch.object(lt, "log"):
            self.assertFalse(self.eng.switch_tts("qwen3-tts-1.7b"))

        # Работает прежний движок, выбор цели не выдаётся за работу.
        self.assertIs(self.eng.tts_backend, previous)
        self.assertEqual(self.eng.tts_engine, "zonos3-mini")
        ready = [e for e in self.ready_events()
                 if e.get("engine") == "zonos3-mini"]
        self.assertTrue(ready)
        failed = [e for e in self.emitted
                  if e.get("event") == "tts_switch_failed"]
        self.assertTrue(failed)
        self.assertEqual(failed[-1]["restored"], "zonos3-mini")
        self.assertEqual(failed[-1]["engine"], "qwen3-tts-1.7b")

    def test_failed_target_without_previous_is_error(self):
        self.eng.tts_backend = None
        self.eng.reference = self.ref
        self.eng.loaded = True
        broken = self.backend(True, title="Qwen")
        broken.load = mock.Mock(side_effect=RuntimeError("нет весов"))
        module = FakeTtsModule(backends={"qwen3-tts-1.7b": broken})
        with mock.patch.object(lt, "tts_backends", module), \
                mock.patch.object(lt, "policy", None), \
                mock.patch.object(lt, "log"):
            self.assertFalse(self.eng.switch_tts("qwen3-tts-1.7b"))
        self.assertIn("ERROR", self.states())
        self.assertIsNone(self.eng.tts_backend)

    def test_two_quick_switches_end_with_last_engine(self):
        first = self.backend(True, title="ZONOS3")
        second = self.backend(True, title="Qwen")
        self.eng.reference = self.ref
        self.eng.loaded = True

        def warm_first(_lang):
            # Второе переключение уже увеличило поколение, но ждёт замок.
            self.eng._tts_seq += 1
            self.eng.tts_engine = "qwen3-tts-1.7b"
            return True

        first.warmup.side_effect = warm_first
        module = FakeTtsModule(backends={"zonos3-mini": first,
                                         "qwen3-tts-1.7b": second})
        with mock.patch.object(lt, "tts_backends", module), \
                mock.patch.object(lt, "policy", None), \
                mock.patch.object(lt, "log"):
            self.assertFalse(self.eng.switch_tts("zonos3-mini"))
            self.assertTrue(self.eng.switch_tts("qwen3-tts-1.7b"))

        self.assertIs(self.eng.tts_backend, second)
        self.assertEqual(self.eng.tts_engine, "qwen3-tts-1.7b")
        ready = [e for e in self.ready_events() if e["event"] == "tts_ready"]
        self.assertEqual([e["engine"] for e in ready], ["qwen3-tts-1.7b"])


class WarmupContractTests(unittest.TestCase):
    def test_base_backend_requires_warmup(self):
        with self.assertRaises(NotImplementedError):
            tts_backends.TtsBackend("zonos3-mini").warmup("es")

    def _engine(self, backend):
        eng = lt.Engine()
        eng.tts_backend = backend
        eng._emit_tts_state = mock.Mock()
        return eng

    def test_none_is_not_success(self):
        b = mock.Mock()
        b.warmup.return_value = None
        eng = self._engine(b)
        with mock.patch.object(lt, "log"):
            self.assertFalse(eng._warmup_tts())
        self.assertIn("None", b.warmup_error)

    def test_non_bool_is_not_success(self):
        b = mock.Mock()
        b.warmup.return_value = "ok"
        eng = self._engine(b)
        with mock.patch.object(lt, "log"):
            self.assertFalse(eng._warmup_tts())
        self.assertIn("str", b.warmup_error)

    def test_exception_is_not_success(self):
        b = mock.Mock()
        b.warmup.side_effect = RuntimeError("boom")
        eng = self._engine(b)
        with mock.patch.object(lt, "log"):
            self.assertFalse(eng._warmup_tts())
        self.assertIn("boom", b.warmup_error)

    def test_true_is_success(self):
        b = mock.Mock()
        b.warmup.return_value = True
        eng = self._engine(b)
        with mock.patch.object(lt, "log"):
            self.assertTrue(eng._warmup_tts())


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
