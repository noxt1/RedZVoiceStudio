"""Полнота перевода фразы: нарезка реплики на предложения (spec 001).

Причина потери: вся реплика уходила в модель одной строкой, и после
первой точки она выдаёт EOS — «Как круто! Всё отлично! У меня тут всё
хорошо!» превращалось в «¡Estoy bien!». Нарезка — половина лечения;
второй половиной будет пакетный перевод в Engine._run_chain.
"""
from __future__ import annotations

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

    def test_short_declarative_glued(self) -> None:
        # «Да.» — не самостоятельная реплика: переводится вместе с соседом
        self.assertEqual(lt.split_sentences("Да. Мы идём в город."),
                         ["Да. Мы идём в город."])

    def test_short_exclamation_not_glued(self) -> None:
        # а восклицание терять нельзя — это законченная мысль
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


if __name__ == "__main__":
    unittest.main()
