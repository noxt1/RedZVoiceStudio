"""Stage 5.3: длинная речь не теряется и не режется посреди слова.

Причина жалобы владельца: при непрерывной речи сегменты резались строго по
MAX_SEG (9 с) в произвольном месте, а переполненная очередь исходящих фраз
выбрасывала самый старый сегмент. В итоге часть исходной речи не доходила ни
до ASR, ни до перевода. Здесь проверяется исправленное поведение:

* принудительная нарезка ищет тихое место в хвосте, остаток продолжает
  копиться (ничего не теряется и не начинается с середины слова);
* очередь не выбрасывает фразы, а склеивает соседние сегменты одной реплики;
* ожидающие фразы считаются «активным переводом» (микрофон не возвращается
  в кабель между сегментами);
* TTS режет текст по смысловым границам, а не каждые 6 слов.
"""
from __future__ import annotations

import os
import sys
import unittest

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (os.path.join(ROOT, "app"), os.path.join(ROOT, "app", "qtapp"),
           os.path.join(ROOT, "tools")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from live_engine import (  # noqa: E402
    BLOCK_SEC, MAX_MERGE_SEC, MAX_QUEUE, MAX_SEG_SEARCH, SR_REC, LiveEngine)
import tts_backends  # noqa: E402


def blocks(count: int, amp: float = 0.1) -> list:
    n = int(SR_REC * BLOCK_SEC)
    return [np.full(n, amp, dtype=np.float32) for _ in range(count)]


class _FakeTranslator:
    def __init__(self, busy: bool = True) -> None:
        self.ready = True
        self.busy = busy


class QuietSplitTests(unittest.TestCase):
    def setUp(self) -> None:
        self.eng = LiveEngine()
        self.addCleanup(self.eng.shutdown)

    def test_split_lands_on_the_quiet_block(self) -> None:
        buf = blocks(100, 0.2)
        buf[80] = np.zeros(int(SR_REC * BLOCK_SEC), dtype=np.float32)
        cut = LiveEngine._quiet_split_index(buf)
        self.assertEqual(cut, 80)

    def test_split_never_returns_the_whole_buffer(self) -> None:
        buf = blocks(100, 0.2)
        cut = LiveEngine._quiet_split_index(buf)
        self.assertGreater(cut, 0)
        self.assertLess(cut, len(buf))

    def test_short_buffer_is_not_split(self) -> None:
        self.assertEqual(LiveEngine._quiet_split_index(blocks(8)), 0)

    def test_forced_flush_keeps_the_tail(self) -> None:
        eng = self.eng
        eng._cont_on = True
        eng._cont_has_speech = True
        eng._strong_blocks = 5
        eng._capture_op = "op-test"
        eng._cap_sr = SR_REC
        eng._ensure_segment_worker = lambda: None  # type: ignore[method-assign]
        buf = blocks(40, 0.2)
        buf[35] = np.zeros(int(SR_REC * BLOCK_SEC), dtype=np.float32)
        eng._cont_buf = buf
        eng._flush_segment(forced=True)
        self.assertEqual(len(eng._cont_buf), 40 - 35)
        self.assertTrue(eng._cont_has_speech)
        item = eng._seg_queue.get_nowait()
        self.assertEqual(item[0], "mic")
        self.assertEqual(len(item[1]), 35)
        # Сегмент ещё не ушёл в перевод, но считается активным.
        self.assertEqual(eng._out_seg_pending, 1)

    def test_release_flush_resets_state(self) -> None:
        eng = self.eng
        eng._cont_has_speech = True
        eng._strong_blocks = 5
        eng._ensure_segment_worker = lambda: None  # type: ignore[method-assign]
        eng._cont_buf = blocks(10, 0.2)
        eng._flush_segment()
        self.assertEqual(eng._cont_buf, [])
        self.assertFalse(eng._cont_has_speech)


class OutgoingQueueTests(unittest.TestCase):
    def setUp(self) -> None:
        self.eng = LiveEngine()
        self.addCleanup(self.eng.shutdown)
        self.eng._translator = _FakeTranslator(busy=True)

    def _pcm(self, sec: float) -> np.ndarray:
        return np.zeros(int(SR_REC * sec), dtype=np.float32)

    def test_merge_keeps_order_and_audio(self) -> None:
        eng = self.eng
        eng._queue = [(self._pcm(1.0), SR_REC, "op1", {"frames": 1}),
                      (self._pcm(2.0), SR_REC, "op2", {"frames": 2})]
        self.assertTrue(eng._merge_oldest())
        self.assertEqual(len(eng._queue), 1)
        pcm, sr, op_id, capture = eng._queue[0]
        self.assertEqual(len(pcm), int(SR_REC * 3.0))
        self.assertEqual(sr, SR_REC)
        self.assertEqual(op_id, "op1")
        self.assertEqual(capture["merged_segments"], 2)

    def test_merge_refuses_huge_segments(self) -> None:
        eng = self.eng
        half = MAX_MERGE_SEC / 2.0 + 1.0
        eng._queue = [(self._pcm(half), SR_REC, "a", {}),
                      (self._pcm(half), SR_REC, "b", {})]
        self.assertFalse(eng._merge_oldest())
        self.assertEqual(len(eng._queue), 2)

    def test_overflow_merges_instead_of_dropping(self) -> None:
        eng = self.eng
        eng._queue = [(self._pcm(1.0), SR_REC, f"op{i}", {})
                      for i in range(MAX_QUEUE)]
        before = eng._dropped
        eng._queue_translate(self._pcm(1.0), SR_REC, op_id="new")
        self.assertEqual(eng._dropped, before)
        self.assertEqual(len(eng._queue), MAX_QUEUE)

    def test_pending_queue_is_active_translation(self) -> None:
        eng = self.eng
        eng._queue = [(self._pcm(1.0), SR_REC, "op", {})]
        reasons = eng._duck_reasons()
        self.assertIn("outgoing_queue", reasons)

    def test_queue_pending_false_when_empty(self) -> None:
        self.assertFalse(self.eng._queue_pending())

    def test_inflight_segment_is_active_translation(self) -> None:
        eng = self.eng
        eng._out_seg_pending = 1
        self.assertIn("segment_worker", eng._duck_reasons())
        eng._out_seg_pending = 0
        self.assertNotIn("segment_worker", eng._duck_reasons())


class SemanticTtsChunkTests(unittest.TestCase):
    def test_first_chunk_is_short_for_early_audio(self) -> None:
        text = ("Это очень длинное предложение, которое не должно уйти "
                "в синтез целиком, потому что первый звук нужен раньше.")
        chunks = tts_backends._split_tts_chunks(text)
        self.assertLessEqual(len(chunks[0].split()),
                             tts_backends.TTS_FIRST_CHUNK_WORDS)

    def test_short_sentence_stays_whole(self) -> None:
        text = "Мы встретились у старого моста."
        self.assertEqual(tts_backends._split_tts_chunks(text), [text])

    def test_no_chunk_exceeds_the_limit(self) -> None:
        text = " ".join(["слово"] * 80) + "."
        chunks = tts_backends._split_tts_chunks(text)
        self.assertTrue(chunks)
        self.assertLessEqual(max(len(c.split()) for c in chunks),
                             tts_backends.TTS_CHUNK_MAX_WORDS)

    def test_words_and_order_are_preserved(self) -> None:
        text = ("Мария спросила, где гостиница. Цена билета триста рублей. "
                "Мы подождали ещё десять минут и пошли к площади.")
        src = text.split()
        out = " ".join(tts_backends._split_tts_chunks(text)).split()
        self.assertEqual(src, out)

    def test_long_sentence_prefers_punctuation_boundaries(self) -> None:
        text = ("Первая часть предложения про поезд и вокзал, вторая часть "
                "про билеты и деньги, третья часть про проводника и вагон.")
        chunks = tts_backends._split_tts_chunks(text)
        for chunk in chunks[1:]:
            self.assertFalse(chunk[0].islower() and chunk.split()[0] == "и",
                             f"обрывок без начала: {chunk!r}")
        self.assertEqual(" ".join(text.split()),
                         " ".join(" ".join(chunks).split()))


if __name__ == "__main__":
    unittest.main()
