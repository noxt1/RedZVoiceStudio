"""Настройки декодирования перевода по направлению.

Замер (build/quality_sweep.py, 12 реальных фраз): обратный перевод выигрывает
от beam=4 (chrF 36,9 против 30,7), прямому greedy точнее (41,6 против 37,8)
и втрое быстрее. Тесты фиксируют это разделение.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import live_translate as lt  # noqa: E402


class MtBeamPolicy(unittest.TestCase):
    def _engine(self):
        eng = object.__new__(lt.Engine)
        # translate_text_to ходит через _mt_between (src -> dst),
        # _mt_reverse остался только обёрткой совместимости.
        eng._mt_between = lambda src, dst="ru": [("tok", "model")]
        eng._mt_cache = {}
        eng.lang = "es"
        # глоссарий не читаем с диска: он прячет термины до нарезки,
        # а фейковая цепочка должна видеть обычный текст
        eng.glossary = False
        self.calls = []

        def run_chain(text, chain, beam=1, dst="", use_glossary=True):
            self.calls.append((beam, use_glossary, text))
            if isinstance(text, list):
                return [f"<{t}>" for t in text]
            return f"<{text}>"

        eng._run_chain = run_chain
        return eng

    def test_reverse_uses_beam_search(self):
        eng = self._engine()
        eng.translate_to_ru("Hola amigo", "es")
        self.assertEqual([c[0] for c in self.calls], [lt.MT_BEAMS_REVERSE])
        # Глоссарий в обратную сторону не применяется: он вставлял русский
        # термин без падежа («с осёл», «увидел Артур Морган»).
        self.assertFalse(self.calls[0][1])
        self.assertGreaterEqual(lt.MT_BEAMS_REVERSE, 2)

    def test_forward_stays_greedy(self):
        eng = self._engine()
        eng._mt_for = lambda code: [("tok", "model")]
        eng.translate_text("Привет, друг")
        self.assertEqual([c[0] for c in self.calls], [1])
        # Глоссарий прячет термины до нарезки, в цепочку идёт список
        # фрагментов без меток: restore делается после склейки.
        self.assertFalse(self.calls[0][1])
        self.assertIsInstance(self.calls[0][2], list)
        self.assertLess(lt.MT_BEAMS_FORWARD, 2)

    def test_empty_and_same_language_untouched(self):
        eng = self._engine()
        self.assertEqual(eng.translate_to_ru("", "es"), "")
        self.assertEqual(eng.translate_to_ru("Привет", "ru"), "Привет")
        self.assertEqual(self.calls, [])


if __name__ == "__main__":
    unittest.main()
