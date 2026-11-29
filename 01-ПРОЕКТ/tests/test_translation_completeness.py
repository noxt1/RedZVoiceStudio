"""Полнота перевода фразы: нарезка реплики на предложения (spec 001).

Причина потери: вся реплика уходила в модель одной строкой, и после
первой точки она выдаёт EOS — «Как круто! Всё отлично! У меня тут всё
хорошо!» превращалось в «¡Estoy bien!». Нарезка — половина лечения;
второй половиной будет пакетный перевод в Engine._run_chain.
"""
from __future__ import annotations

import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import live_translate as lt  # noqa: E402


class SplitSentencesTest(unittest.TestCase):
    def test_three_exclamations(self) -> None:
        text = "Как круто! Всё отлично! У меня тут всё хорошо!"
        self.assertEqual(
            lt.split_sentences(text),
            ["Как круто!", "Всё отлично!", "У меня тут всё хорошо!"])

    def test_single_sentence_without_punctuation(self) -> None:
        self.assertEqual(lt.split_sentences("Просто фраза без точки"),
                         ["Просто фраза без точки"])

    def test_empty(self) -> None:
        self.assertEqual(lt.split_sentences(""), [])
        self.assertEqual(lt.split_sentences("   "), [])

    def test_question_and_ellipsis(self) -> None:
        self.assertEqual(
            lt.split_sentences("Куда идёшь? Подожди… Я с тобой."),
            ["Куда идёшь?", "Подожди…", "Я с тобой."])

    def test_short_sentences_stay_separate(self) -> None:
        # Склейка коротких фраз возвращает исходный баг: два предложения
        # в одной строке — и модель теряет второе.
        self.assertEqual(lt.split_sentences("Да. Мы идём в город."),
                         ["Да.", "Мы идём в город."])
        self.assertEqual(lt.split_sentences("Ну! Пошли уже."),
                         ["Ну!", "Пошли уже."])

    def test_abbreviation_does_not_split(self) -> None:
        self.assertEqual(
            lt.split_sentences("Он пришёл, т.е. почти пришёл."),
            ["Он пришёл, т.е. почти пришёл."])

    def test_at_most_six_parts(self) -> None:
        text = " ".join(f"Фраза номер {i} здесь." for i in range(1, 11))
        parts = lt.split_sentences(text)
        self.assertEqual(len(parts), lt._SPLIT_MAX_PARTS)
        # текст не теряется, только хвост склеен в последнюю часть
        self.assertEqual(" ".join(parts), text)

    def test_text_preserved_on_rejoin(self) -> None:
        text = "Как круто! Всё отлично! У меня тут всё хорошо!"
        self.assertEqual(" ".join(lt.split_sentences(text)), text)


class JoinTranslationsTest(unittest.TestCase):
    """Склейка переводов: без дублей и без потери (US2)."""

    def test_consecutive_duplicates_dropped(self) -> None:
        self.assertEqual(
            lt.join_translations(["¡Hola!", "¡Hola!", "Adiós."]),
            "¡Hola! Adiós.")

    def test_empty_parts_skipped(self) -> None:
        self.assertEqual(lt.join_translations(["A.", "", "   ", "B."]),
                         "A. B.")

    def test_duplicate_after_empty_still_dropped(self) -> None:
        self.assertEqual(lt.join_translations(["A.", "", "A."]), "A.")

    def test_pause_in_phrase_gives_one_sentence(self) -> None:
        # пауза в записи не добавляет в распознанный текст второго
        # предложения — дедуп не должен выбросить единственную фразу
        text = "Я иду домой."
        self.assertEqual(lt.split_sentences(text), [text])
        self.assertEqual(lt.join_translations(["Voy a casa."]), "Voy a casa.")


class PartialFlagTest(unittest.TestCase):
    """Признак частичного перевода (US3, FR-003)."""

    def _engine(self, translations: list[str]):
        eng = object.__new__(lt.Engine)
        eng._ensure_state()
        eng.lang = "es"
        eng.glossary = False
        eng._mt_for = lambda code: [("tok", "model")]

        def fake(parts, chain, beam=1, dst="", use_glossary=True):
            return list(translations)

        eng._run_chain = fake
        return eng

    def test_complete_is_not_partial(self) -> None:
        eng = self._engine(["Uno.", "Dos."])
        self.assertEqual(eng.translate_text("Раз. Два."), "Uno. Dos.")
        self.assertFalse(eng._last_partial)

    def test_truncated_is_partial(self) -> None:
        eng = self._engine(["Uno.", ""])
        eng.translate_text("Раз. Два.")
        self.assertTrue(eng._last_partial)

    def test_partial_flag_survives_cache(self) -> None:
        eng = self._engine(["Uno.", ""])
        eng.translate_text("Раз. Два.")
        eng.translate_text("Раз. Два.")   # из кэша
        self.assertTrue(eng._last_partial)
        self.assertEqual(eng.cache_hits, 1)


CASES = os.path.join(ROOT, "tools", "fixtures", "mt_cases.json")


def load_cases() -> list[dict]:
    with open(CASES, encoding="utf-8") as fh:
        return json.load(fh)["cases"]


class TranslationCompletenessTest(unittest.TestCase):
    """Контрольный набор: каждая запись отдельно (FR-001, SC-001).

    Прогон настоящего ансамбля моделей: без микрофона и без сети, но
    нужен torch и скачанные веса — иначе тест пропускается.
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
