"""Полнота перевода: нарезка, батчи, глоссарий, partial и кэш (spec 002).

Причина исходной потери: вся реплика уходила в модель одной строкой, и
после первой точки seq2seq выдаёт EOS. Первое лечение (spec 001) резало
реплику, но склеивало хвост после шести предложений — для длинной реплики
баг возвращался. Здесь проверяется контракт: одно предложение — одна
строка батча, батчей может быть сколько угодно, порядок и число сегментов
сохраняются, а частичный перевод честно помечается.

Модель не нужна: фейковый backend возвращает уникальную метку на каждый
входной индекс, поэтому потеря, перестановка и дублирование видны без
настоящей модели и без сети.
"""
from __future__ import annotations

import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import glossary  # noqa: E402
import live_translate as lt  # noqa: E402


# --------------------------------------------------------------------------
# Фейковый backend: метка на каждый вход, журнал размеров батчей
# --------------------------------------------------------------------------
class _Batch(dict):
    def to(self, _device):
        return self


class _FakeTok:
    """Токенизатор-заглушка: хранит строки как есть."""

    def __init__(self, tag: str = "T"):
        self.tag = tag

    def __call__(self, texts, return_tensors=None, padding=None):
        return _Batch(texts=list(texts))

    def batch_decode(self, out, skip_special_tokens=True):
        return [f"{self.tag}<{t}>" for t in out["texts"]]

    def convert_tokens_to_ids(self, _token):
        return None


class _FakeModel:
    """Модель-заглушка: возвращает вход, умеет падать и укорачивать ответ."""

    device = "cpu"

    def __init__(self, fail_at: int | None = None,
                 short_at: int | None = None) -> None:
        self.calls: list[list[str]] = []
        self.fail_at = fail_at
        self.short_at = short_at

    def generate(self, texts=None, max_new_tokens=0, num_beams=1, **kw):
        self.calls.append(list(texts or []))
        index = len(self.calls) - 1
        if self.fail_at == index:
            raise RuntimeError("инференс упал")
        if self.short_at == index:
            return {"texts": list(texts)[:-1]}
        return {"texts": list(texts)}


def fake_chain(tag: str = "T", **model_kw):
    tok = _FakeTok(tag)
    model = _FakeModel(**model_kw)
    return [(tok, model)], model


def make_engine(chain, lang: str = "es", gloss=None):
    eng = object.__new__(lt.Engine)
    eng._ensure_state()
    eng.lang = lang
    eng.glossary = gloss if gloss is not None else False
    eng._mt_for = lambda code: chain
    return eng


def sentences(n: int) -> str:
    return " ".join(f"Фраза номер {i} здесь." for i in range(1, n + 1))


# --------------------------------------------------------------------------
class SplitSentencesTest(unittest.TestCase):
    def test_counts_have_no_ceiling(self) -> None:
        for n in (1, 3, 6, 7, 8, 10, 11, 20):
            with self.subTest(n=n):
                text = sentences(n)
                parts = lt.split_sentences(text)
                self.assertEqual(len(parts), n)
                self.assertEqual(" ".join(parts), text)

    def test_eleven_sentences_are_not_glued(self) -> None:
        # Старый лимит 6 склеивал хвост в одну строку и возвращал потерю.
        parts = lt.split_sentences(sentences(11))
        self.assertEqual(len(parts), 11)
        self.assertEqual(parts[-1], "Фраза номер 11 здесь.")

    def test_three_exclamations(self) -> None:
        self.assertEqual(
            lt.split_sentences("Как круто! Всё отлично! У меня тут всё хорошо!"),
            ["Как круто!", "Всё отлично!", "У меня тут всё хорошо!"])

    def test_single_and_empty(self) -> None:
        self.assertEqual(lt.split_sentences("Просто фраза без точки"),
                         ["Просто фраза без точки"])
        self.assertEqual(lt.split_sentences(""), [])
        self.assertEqual(lt.split_sentences("   "), [])

    def test_question_and_ellipsis(self) -> None:
        self.assertEqual(
            lt.split_sentences("Куда идёшь? Подожди… Я с тобой."),
            ["Куда идёшь?", "Подожди…", "Я с тобой."])

    def test_short_sentences_stay_separate(self) -> None:
        self.assertEqual(lt.split_sentences("Да. Мы идём в город."),
                         ["Да.", "Мы идём в город."])
        self.assertEqual(lt.split_sentences("Ну! Пошли уже."),
                         ["Ну!", "Пошли уже."])

    def test_russian_abbreviations(self) -> None:
        self.assertEqual(
            lt.split_sentences("Он пришёл, т.е. почти пришёл."),
            ["Он пришёл, т.е. почти пришёл."])
        self.assertEqual(lt.split_sentences("Это т.д. и т.п."),
                         ["Это т.д. и т.п."])

    def test_latin_abbreviations(self) -> None:
        self.assertEqual(lt.split_sentences("Mr. Smith ждёт Dr. Jones."),
                         ["Mr. Smith ждёт Dr. Jones."])

    def test_city_abbreviation_and_decimal(self) -> None:
        self.assertEqual(lt.split_sentences("Мы были в г. Valentine."),
                         ["Мы были в г. Valentine."])
        self.assertEqual(lt.split_sentences("Курс был 3.14 вчера."),
                         ["Курс был 3.14 вчера."])

    def test_initials(self) -> None:
        self.assertEqual(lt.split_sentences("А. С. Пушкин писал об этом."),
                         ["А. С. Пушкин писал об этом."])

    def test_nested_quotes(self) -> None:
        parts = lt.split_sentences("Он сказал: «Я приду. Завтра». Потом ушёл.")
        self.assertEqual(parts, ["Он сказал: «Я приду. Завтра».", "Потом ушёл."])

    def test_question_exclamation_pair(self) -> None:
        self.assertEqual(lt.split_sentences("Ты серьёзно?! Я не верю."),
                         ["Ты серьёзно?!", "Я не верю."])

    def test_dots_without_sentence_end(self) -> None:
        text = "Ну... ладно. Пойдём."
        parts = lt.split_sentences(text)
        self.assertEqual(" ".join(parts), text)

    def test_long_text_without_punctuation(self) -> None:
        text = " ".join(["слово"] * 200)
        self.assertEqual(lt.split_sentences(text), [text])

    def test_text_preserved_on_rejoin(self) -> None:
        text = "Как круто! Всё отлично! У меня тут всё хорошо!"
        self.assertEqual(" ".join(lt.split_sentences(text)), text)


class JoinTranslationsTest(unittest.TestCase):
    def test_intentional_repeats_are_kept(self) -> None:
        self.assertEqual(lt.join_translations(["¡Alto!", "¡Alto!"]),
                         "¡Alto! ¡Alto!")

    def test_empty_parts_skipped(self) -> None:
        self.assertEqual(lt.join_translations(["A.", "", "   ", "B."]),
                         "A. B.")

    def test_single_phrase(self) -> None:
        self.assertEqual(lt.join_translations(["Voy a casa."]), "Voy a casa.")


class BatchingTest(unittest.TestCase):
    def test_every_sentence_gets_its_own_result(self) -> None:
        for n in (1, 3, 6, 7, 8, 10, 11, 20):
            with self.subTest(n=n):
                chain, model = fake_chain()
                eng = make_engine(chain)
                parts = lt.split_sentences(sentences(n))
                out = eng._run_chain(parts, chain)
                self.assertEqual(len(out), n)
                self.assertEqual(out, [f"T<{p}>" for p in parts])

    def test_eleven_sentences_are_batched_six_plus_five(self) -> None:
        chain, model = fake_chain()
        eng = make_engine(chain)
        parts = lt.split_sentences(sentences(11))
        out = eng.translate_text(sentences(11))
        self.assertEqual([len(c) for c in model.calls], [6, 5])
        self.assertEqual(out.count("T<"), 11)
        self.assertEqual(eng._last_partial_detail["translated"], 11)
        self.assertEqual(eng._last_partial_detail["total"], 11)
        self.assertFalse(eng._last_partial)

    def test_twenty_sentences_use_four_batches(self) -> None:
        chain, model = fake_chain()
        eng = make_engine(chain)
        eng.translate_text(sentences(20))
        self.assertEqual([len(c) for c in model.calls], [6, 6, 6, 2])

    def test_repeated_source_sentences_both_translated(self) -> None:
        chain, _ = fake_chain()
        eng = make_engine(chain)
        out = eng.translate_text("Стой! Стой!")
        self.assertEqual(out.count("T<Стой!>"), 2)
        self.assertEqual(eng._last_partial_detail["translated"], 2)

    def test_batch_failure_retries_rows_individually(self) -> None:
        # Падает второй батч из трёх: строки повторяются по одной и
        # восстанавливаются, соседи не сдвигаются.
        chain, model = fake_chain(fail_at=1)
        eng = make_engine(chain)
        parts = lt.split_sentences(sentences(20))
        out = eng._run_chain(parts, chain)
        self.assertEqual(len(out), 20)
        self.assertEqual(out, [f"T<{p}>" for p in parts])
        self.assertFalse(eng._last_chain_failures)
        self.assertEqual(eng._last_chain_retried, 6)

    def test_short_decode_is_explicit_not_silent_zip(self) -> None:
        chain, _ = fake_chain(short_at=0)
        eng = make_engine(chain)
        parts = lt.split_sentences(sentences(3))
        out = eng._run_chain(parts, chain)
        # Короткий ответ батча не «застёгивается» молча: строки
        # повторяются по одной и получают свой результат.
        self.assertEqual(out, [f"T<{p}>" for p in parts])
        self.assertEqual(eng._last_chain_retried, 3)

    def test_unrecovered_rows_stay_explicit(self) -> None:
        chain, _ = fake_chain()
        eng = make_engine(chain)

        def always_fail(tok, model, texts, beam, target=None):
            raise RuntimeError("нет связи")

        eng._generate_batch = always_fail
        parts = lt.split_sentences(sentences(3))
        out = eng._run_chain(parts, chain)
        self.assertEqual(out, ["", "", ""])
        self.assertEqual(len(eng._last_chain_failures), 3)
        self.assertEqual(eng._last_chain_retried, 0)

    def test_single_string_call_stays_string(self) -> None:
        chain, _ = fake_chain("R")
        eng = make_engine(chain)
        self.assertEqual(eng._run_chain("hola", chain), "R<hola>")

    def test_single_string_error_is_loud(self) -> None:
        chain, _ = fake_chain(fail_at=0)
        eng = make_engine(chain)
        with self.assertRaises(lt.ChainAlignmentError):
            eng._run_chain("hola", chain)

    def test_two_step_chain_preserves_order(self) -> None:
        tok1, model1 = _FakeTok("A"), _FakeModel()
        tok2, model2 = _FakeTok("B"), _FakeModel()
        chain = [(tok1, model1), (tok2, model2)]
        eng = make_engine(chain)
        parts = lt.split_sentences(sentences(9))
        out = eng._run_chain(parts, chain)
        self.assertEqual(out, [f"B<A<{p}>>" for p in parts])


class PartialFlagTest(unittest.TestCase):
    def test_complete_is_not_partial(self) -> None:
        chain, _ = fake_chain()
        eng = make_engine(chain)
        eng.translate_text("Раз. Два.")
        self.assertFalse(eng._last_partial)
        self.assertEqual(eng._last_partial_detail["translated"], 2)
        self.assertEqual(eng._last_partial_detail["total"], 2)
        self.assertEqual(eng._last_partial_detail["failed_indices"], [])

    def test_empty_segment_reports_index(self) -> None:
        chain, _ = fake_chain()
        eng = make_engine(chain)

        def drop_second(parts, chain, beam=1, dst="", use_glossary=True):
            return [parts[0], ""]

        eng._run_chain = drop_second
        eng.translate_text("Раз. Два.")
        self.assertTrue(eng._last_partial)
        self.assertEqual(eng._last_partial_detail["failed_indices"], [1])
        self.assertEqual(eng._last_partial_detail["translated"], 1)

    def test_missing_tail_reported(self) -> None:
        chain, _ = fake_chain()
        eng = make_engine(chain)
        eng._run_chain = (lambda parts, chain, beam=1, dst="",
                          use_glossary=True: [parts[0]])
        eng.translate_text("Раз. Два. Три.")
        self.assertTrue(eng._last_partial)
        self.assertEqual(eng._last_partial_detail["failed_indices"], [1, 2])

    def test_partial_flag_survives_cache(self) -> None:
        chain, _ = fake_chain()
        eng = make_engine(chain)
        eng._run_chain = (lambda parts, chain, beam=1, dst="",
                          use_glossary=True: [parts[0], ""])
        eng.translate_text("Раз. Два.")
        eng.translate_text("Раз. Два.")   # из кэша
        self.assertTrue(eng._last_partial)
        self.assertEqual(eng.cache_hits, 1)

    def test_full_cache_hit_clears_previous_partial(self) -> None:
        chain, _ = fake_chain()
        eng = make_engine(chain)
        eng._run_chain = (lambda parts, chain, beam=1, dst="",
                          use_glossary=True: [""])
        eng.translate_text("Раз.")
        self.assertTrue(eng._last_partial)

        def full(parts, chain, beam=1, dst="", use_glossary=True):
            return list(parts)

        eng._run_chain = full
        eng.translate_text("Два.")
        eng.translate_text("Два.")  # кэш
        self.assertFalse(eng._last_partial)
        self.assertEqual(eng._last_partial_detail["translated"], 1)

    def test_empty_input_clears_stale_flag(self) -> None:
        chain, _ = fake_chain()
        eng = make_engine(chain)
        eng._run_chain = (lambda parts, chain, beam=1, dst="",
                          use_glossary=True: [""])
        eng.translate_text("Раз.")
        self.assertTrue(eng._last_partial)
        self.assertEqual(eng.translate_text("   "), "")
        self.assertFalse(eng._last_partial)
        self.assertEqual(eng._last_partial_detail["failed_indices"], [])

    def test_error_clears_stale_flag_and_marks_failure(self) -> None:
        chain, _ = fake_chain()
        eng = make_engine(chain)

        def boom(parts, chain, beam=1, dst="", use_glossary=True):
            raise RuntimeError("модель упала")

        eng._run_chain = boom
        self.assertEqual(eng.translate_text("Раз. Два."), "")
        self.assertTrue(eng._last_partial)
        self.assertIn("модель упала", eng._last_partial_detail["reason"])

    def test_empty_translation_is_partial(self) -> None:
        chain, _ = fake_chain()
        eng = make_engine(chain)
        eng._run_chain = (lambda parts, chain, beam=1, dst="",
                          use_glossary=True: [""])
        eng.translate_text("Раз.")
        self.assertTrue(eng._last_partial)
        self.assertEqual(eng._last_partial_detail["reason"], "пустой перевод")


class CacheTest(unittest.TestCase):
    def test_partial_is_not_cached_as_full(self) -> None:
        chain, _ = fake_chain()
        eng = make_engine(chain)
        eng._run_chain = (lambda parts, chain, beam=1, dst="",
                          use_glossary=True: [parts[0], ""])
        eng.translate_text("Раз. Два.")
        text, meta = next(iter(eng._text_cache.values()))
        self.assertTrue(meta["partial"])
        self.assertEqual(meta["translated"], 1)

    def test_eviction_keeps_text_and_flag_together(self) -> None:
        chain, _ = fake_chain()
        eng = make_engine(chain)
        eng._text_cache_max = 1
        eng._run_chain = (lambda parts, chain, beam=1, dst="",
                          use_glossary=True: [""])
        eng.translate_text("Первый.")
        self.assertTrue(eng._last_partial)

        def full(parts, chain, beam=1, dst="", use_glossary=True):
            return list(parts)

        eng._run_chain = full
        eng.translate_text("Второй.")
        self.assertFalse(eng._last_partial)
        # «Первый» вытеснен целиком: пересчёт, а не чужой флаг из второго LRU
        eng._run_chain = (lambda parts, chain, beam=1, dst="",
                          use_glossary=True: [""])
        eng.translate_text("Первый.")
        self.assertEqual(eng.cache_misses, 3)
        self.assertTrue(eng._last_partial)

    def test_language_is_part_of_key(self) -> None:
        chain, _ = fake_chain()
        eng = make_engine(chain)
        eng.translate_text("one")
        eng.lang = "en"
        eng.translate_text("one")
        self.assertEqual(eng.cache_misses, 2)
        self.assertEqual(eng.cache_hits, 0)


class GlossaryIntegrationTest(unittest.TestCase):
    """Реальный Glossary вместе с нарезкой, батчем и склейкой (FR-007)."""

    def _engine(self) -> lt.Engine:
        g = glossary.Glossary([
            {"src": "Артур Морган", "ru": "Артур Морган", "es": "Arthur Morgan"},
            {"src": "шериф", "ru": "шериф", "es": "sheriff"},
        ])
        chain, _ = fake_chain()
        return make_engine(chain, gloss=g)

    def test_terms_restored_in_every_sentence(self) -> None:
        eng = self._engine()
        out = eng.translate_text(
            "Артур Морган приехал. Шериф ищет Артур Морган.")
        # Два фрагмента — два обращения к модели, термины восстановлены
        # в обоих, метки не протекли на выход.
        self.assertEqual(out.count("T<"), 2)
        self.assertEqual(out.count("Arthur Morgan"), 2)
        self.assertEqual(out.count("sheriff"), 1)
        self.assertNotIn("ZQX", out)
        self.assertFalse(eng._last_partial)

    def test_missing_term_mark_does_not_leak(self) -> None:
        eng = self._engine()
        out = eng.translate_text("Артур Морган и шериф.")
        self.assertNotIn("ZQX", out)
        self.assertIn("Arthur Morgan", out)
        self.assertIn("sheriff", out)


CASES = os.path.join(ROOT, "tools", "fixtures", "mt_cases.json")


def load_cases() -> list[dict]:
    with open(CASES, encoding="utf-8") as fh:
        return json.load(fh)["cases"]


class FixtureTest(unittest.TestCase):
    def test_expected_sentences_match_splitter(self) -> None:
        total = 0
        for case in load_cases():
            with self.subTest(case=case["id"]):
                parts = lt.split_sentences(case["src_ru"])
                self.assertEqual(len(parts), case["expected_sentences"],
                                 f"{case['id']}: {parts}")
                total += len(parts)
        self.assertEqual(total, 28)


class TranslationCompletenessTest(unittest.TestCase):
    """Контрольный набор на настоящих моделях (FR-001, SC-001).

    Без микрофона и без сети, но нужен torch и скачанные веса — иначе
    тест пропускается с причиной, а не притворяется пройденным.
    """

    engine = None

    @classmethod
    def setUpClass(cls) -> None:
        try:
            import torch  # noqa: F401
            import transformers  # noqa: F401
        except Exception as exc:  # noqa: BLE001
            raise unittest.SkipTest(f"нет torch/transformers: {exc}")
        cls.engine = lt.Engine()
        cls.engine.glossary = False
        try:
            cls.engine._mt_for("es")
        except Exception as exc:  # noqa: BLE001
            raise unittest.SkipTest(f"модель перевода недоступна: {exc}")

    def test_every_case_keeps_sentences(self) -> None:
        for case in load_cases():
            with self.subTest(case=case["id"]):
                eng = self.engine
                eng.lang = case["lang"]
                eng._text_cache.clear()
                out = eng.translate_text(case["src_ru"])
                delivered = len(lt.split_sentences(out))
                self.assertTrue(out.strip(), "пустой перевод")
                self.assertGreaterEqual(
                    delivered / case["expected_sentences"], 0.9,
                    f"{case['id']}: {delivered} из {case['expected_sentences']} — "
                    f"{out!r}")


if __name__ == "__main__":
    unittest.main()
