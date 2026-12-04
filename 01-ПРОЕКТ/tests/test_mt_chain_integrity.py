"""Целостность цепочки перевода: что попадает в кэш и когда.

Причина, по которой перевод падал на тестовом ПК, не воспроизведена в
изоляции, поэтому здесь проверяются гарантии, которые обязаны держаться
независимо от неё:

* объект-заглушка (False/None/неполная пара) никогда не публикуется в кэш;
* MT_LOAD объявляет SUCCESS только для уже проверенной цепочки;
* неудачная загрузка не вытесняет рабочие модели;
* `self.mt_tok`/`self.mt` всегда указывают на реально закэшированную цепочку;
* язык фиксируется на всю операцию, а не читается повторно из self.lang.
"""

from __future__ import annotations

import os
import sys
import threading
import types
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for path in (os.path.join(ROOT, "app"), os.path.join(ROOT, "tools")):
    if path not in sys.path:
        sys.path.insert(0, path)

import live_translate as lt  # noqa: E402


def _pair(name: str = "p"):
    tok = types.SimpleNamespace(batch_decode=lambda *a, **k: [], name=name)
    model = types.SimpleNamespace(generate=lambda *a, **k: None, name=name)
    return tok, model


def _fake_stack(tokenizer=None, model=None):
    """Подменить torch/transformers: в тестах реальных весов нет."""
    torch = types.ModuleType("torch")
    torch.float16 = "float16"
    torch.float32 = "float32"
    torch.cuda = types.SimpleNamespace(is_available=lambda: False,
                                       empty_cache=lambda: None)
    transformers = types.ModuleType("transformers")
    transformers.AutoTokenizer = types.SimpleNamespace(
        from_pretrained=tokenizer or (lambda name, **kw: object()))
    transformers.AutoModelForSeq2SeqLM = types.SimpleNamespace(
        from_pretrained=model or (lambda name, **kw: object()))
    return mock.patch.dict(sys.modules, {"torch": torch,
                                         "transformers": transformers})


def _model_ok(**kwargs):
    """Загрузчик модели, у которого .to().eval() возвращает объект модели."""
    def _from_pretrained(name, **kw):
        holder = types.SimpleNamespace()
        holder.to = lambda *a, **k: holder
        holder.eval = lambda: holder
        return holder
    return _from_pretrained


class _EngineCase(unittest.TestCase):
    def setUp(self):
        self.events = []
        patches = [mock.patch.object(lt, "emit", self._collect),
                   mock.patch.object(lt, "log")]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        self.eng = lt.Engine()

    def _collect(self, event):
        self.events.append(event)

    def _load_failed(self, **kwargs):
        return [e for e in self.events
                if e.get("event") == "diag" and e.get("stage") == "MT_LOAD"
                and e.get("status") == "FAILED"]

    def _load_ok(self):
        return [e for e in self.events
                if e.get("event") == "diag" and e.get("stage") == "MT_LOAD"
                and e.get("status") == "SUCCESS"]


class PublicationTests(_EngineCase):
    def test_bool_tokenizer_is_rejected_and_not_cached(self):
        stack = _fake_stack(tokenizer=lambda name, **kw: False,
                            model=_model_ok())
        with stack:
            with self.assertRaises(lt.ChainAlignmentError):
                self.eng._load_chain("chain:es", ["Helsinki-NLP/opus-mt-ru-es"])
        self.assertNotIn("chain:es", self.eng._mt_cache)
        self.assertIsNone(self.eng.mt)
        self.assertIsNone(self.eng.mt_tok)
        self.assertEqual(self._load_ok(), [], "SUCCESS при битой паре недопустим")
        failed = self._load_failed()
        self.assertTrue(failed, "отказ загрузки обязан попасть в диагностику")
        self.assertEqual(failed[-1]["reason_code"], "tokenizer_invalid")
        self.assertTrue(failed[-1]["tokenizer_is_bool"])
        self.assertEqual(failed[-1]["cache_entry"], "absent")

    def test_none_model_is_rejected_and_not_cached(self):
        holder = types.SimpleNamespace()
        holder.to = lambda *a, **k: holder
        holder.eval = lambda: None          # модель «потерялась» на .eval()

        stack = _fake_stack(
            tokenizer=lambda name, **kw: object(),
            model=lambda name, **kw: holder)
        with stack:
            with self.assertRaises(lt.ChainAlignmentError):
                self.eng._load_chain("chain:es", ["Helsinki-NLP/opus-mt-ru-es"])
        self.assertNotIn("chain:es", self.eng._mt_cache)
        failed = self._load_failed()
        self.assertEqual(failed[-1]["reason_code"], "model_invalid")
        self.assertEqual(failed[-1]["model_type"], "NoneType")

    def test_success_is_reported_only_for_a_valid_chain(self):
        stack = _fake_stack(tokenizer=lambda name, **kw: object(),
                            model=_model_ok())
        with stack:
            chain = self.eng._load_chain("chain:es",
                                         ["Helsinki-NLP/opus-mt-ru-es"])
        self.assertEqual(len(chain), 1)
        self.assertEqual(len(self._load_ok()), 1)
        self.assertEqual(self.eng._mt_cache["chain:es"], chain)
        self.assertIs(self.eng.mt, chain[0][1])

    def test_failed_load_does_not_evict_working_chain(self):
        good = _pair("keep")
        self.eng._mt_cache["chain:es"] = [good]
        self.eng._mt_cache["chain:it"] = [_pair("it")]
        self.eng._sync_mt_aliases()

        def boom(name, **kw):
            raise OSError("нет файла токенизатора")

        stack = _fake_stack(tokenizer=boom, model=_model_ok())
        with stack:
            with self.assertRaises(lt.ChainAlignmentError):
                self.eng._load_chain("chain:en", ["Helsinki-NLP/opus-mt-ru-en"])
        # Старые цепочки и ссылки остались нетронутыми.
        self.assertIn("chain:es", self.eng._mt_cache)
        self.assertIn("chain:it", self.eng._mt_cache)
        self.assertIsNotNone(self.eng.mt)
        self.assertNotIn("chain:en", self.eng._mt_cache)
        self.assertEqual(self._load_ok(), [])


class AliasTests(_EngineCase):
    def test_clear_keep_leaves_aliases_on_kept_chain(self):
        kept = _pair("en")
        self.eng._mt_cache["chain:es"] = [_pair("es")]
        self.eng._mt_cache["chain:en"] = [kept]
        self.eng.mt_tok, self.eng.mt = kept

        self.eng._clear_mt_cache(keep="en")

        self.assertIn("chain:en", self.eng._mt_cache)
        self.assertNotIn("chain:es", self.eng._mt_cache)
        self.assertIsNotNone(self.eng.mt, "ссылку на живую цепочку обнулять нельзя")
        self.assertIs(self.eng.mt, kept[1])
        self.assertIs(self.eng.mt_tok, kept[0])

    def test_clear_without_keep_clears_aliases(self):
        pair = _pair()
        self.eng._mt_cache["chain:es"] = [pair]
        self.eng.mt_tok, self.eng.mt = pair
        self.eng._clear_mt_cache()
        self.assertEqual(self.eng._mt_cache, {})
        self.assertIsNone(self.eng.mt)
        self.assertIsNone(self.eng.mt_tok)

    def test_drop_repoints_aliases_to_remaining_chain(self):
        es = _pair("es")
        rev = _pair("rev")
        self.eng._mt_cache["chain:es"] = [es]
        self.eng._mt_cache["rev:es:ru"] = [rev]
        self.eng.mt_tok, self.eng.mt = es

        self.eng._drop_chain("chain:es")

        self.assertNotIn("chain:es", self.eng._mt_cache)
        self.assertIn("rev:es:ru", self.eng._mt_cache)
        self.assertIs(self.eng.mt, rev[1])
        self.assertIs(self.eng.mt_tok, rev[0])

    def test_drop_of_unrelated_chain_keeps_aliases(self):
        es = _pair("es")
        self.eng._mt_cache["chain:es"] = [es]
        self.eng.mt_tok, self.eng.mt = es
        self.eng._mt_cache["rev:es:ru"] = [_pair("rev")]

        self.eng._drop_chain("rev:es:ru")

        self.assertIs(self.eng.mt, es[1])


class ReasonTests(unittest.TestCase):
    def test_machine_codes(self):
        self.assertEqual(lt._chain_reason([(False, object())]), "tokenizer_bool")
        self.assertEqual(lt._chain_reason([(object(), None)]), "model_none")
        self.assertEqual(lt._chain_reason(["модель"]), "not_pair")
        self.assertEqual(lt._chain_reason(None), "missing")
        self.assertEqual(lt._chain_reason([_pair()]), "")

    def test_codes_are_safe_for_the_allow_list(self):
        import diagnostics_core as dc
        for chain in ([(False, object())], [(object(), None)], ["модель"], None):
            code = lt._chain_reason(chain)
            safe = dc.sanitize_event({"stage": "MT_LOAD", "status": "FAILED",
                                      "reason_code": "chain_invalid",
                                      "chain_reason": code})
            self.assertEqual(safe.get("chain_reason"), code)


class LanguageCaptureTests(_EngineCase):
    def test_translation_uses_one_language_for_key_loader_and_output(self):
        self.eng.lang = "es"
        tok, model = _pair()
        self.eng._mt_cache["chain:es"] = [(tok, model)]
        seen = {}

        def fake_run(parts, chain, beam=1, dst="", use_glossary=True):
            seen["dst"] = dst
            # Команда `lang` приходит из другого потока посреди операции.
            self.eng.lang = "it"
            return ["hola"]

        with mock.patch.object(self.eng, "_run_chain", fake_run):
            text = self.eng.translate_text("Привет, друг")

        self.assertEqual(seen["dst"], "es")
        self.assertEqual(text, "hola")
        # Результат лёг в кэш испанского, а не итальянского.
        self.assertIsNotNone(self.eng._cache_get(("out", "es", "Привет, друг")))
        self.assertIsNone(self.eng._cache_get(("out", "it", "Привет, друг")))


class ConcurrencyTests(_EngineCase):
    def test_parallel_loads_publish_only_complete_chains(self):
        """Два потока грузят разные цепочки: битая не мешает живой.

        Раньше вытеснение и запись в кэш шли без замка, а неудачная
        загрузка могла выбросить из памяти уже работающую модель.
        """
        gate = threading.Event()

        def tokenizer(name, **kw):
            gate.wait(5)
            if "ru-es" in name:
                raise OSError("нет файла токенизатора")
            return types.SimpleNamespace(name=name)

        stack = _fake_stack(tokenizer=tokenizer, model=_model_ok())
        errors = []

        def load(key, name):
            try:
                self.eng._load_chain(key, [name])
            except Exception as exc:  # noqa: BLE001
                errors.append(exc)

        with stack:
            first = threading.Thread(target=load,
                                     args=("chain:es",
                                           "Helsinki-NLP/opus-mt-ru-es"))
            second = threading.Thread(target=load,
                                      args=("chain:it",
                                            "Helsinki-NLP/opus-mt-es-it"))
            first.start()
            second.start()
            gate.set()
            first.join(10)
            second.join(10)

        self.assertEqual(len(errors), 1)
        self.assertIsInstance(errors[0], lt.ChainAlignmentError)
        self.assertNotIn("chain:es", self.eng._mt_cache)
        self.assertTrue(lt._chain_ok(self.eng._mt_cache.get("chain:it")))
        self.assertIsNotNone(self.eng.mt)
        for chain in self.eng._mt_cache.values():
            self.assertTrue(lt._chain_ok(chain), "в кэше осталась битая цепочка")


if __name__ == "__main__":
    unittest.main()
