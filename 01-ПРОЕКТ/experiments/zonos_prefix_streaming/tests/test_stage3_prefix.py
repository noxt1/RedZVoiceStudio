"""Unit tests for the Stage 3 prefix-streaming research assembly.

Research only. Run with the engine python from the experiment directory:
  python -m unittest tests.test_stage3_prefix -v
The GPU/audio-dependent checks are skipped when the hardware is not there -
never faked.
"""

from __future__ import annotations

import os
import sys
import threading
import time
import unittest

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
EXP = os.path.dirname(HERE)
sys.path.insert(0, EXP)
sys.path.insert(0, os.path.join(EXP, "stage3"))

import stage3_common as S3  # noqa: E402
from stream_consumer import (BufferOverflow, CancelToken, Cancelled,  # noqa: E402
                             StreamingConsumer)


class TimelineTests(unittest.TestCase):
    def test_metric_contract(self):
        tl = S3.Timeline("rid", "prefix", "p1", 1)
        tl.t0, tl.t1, tl.t2 = 1.0, 1.1, 1.2
        tl.t3, tl.t4, tl.t5 = 1.5, 1.7, 1.8
        tl.t5b, tl.t6 = 1.95, 2.05
        tl.t8, tl.t9 = 4.0, 5.0
        m = tl.metrics()
        self.assertEqual(m["ttfa_ms"], 300.0)            # T3-T2
        self.assertEqual(m["first_pcm_ready_ms"], 500.0)  # T4-T2
        self.assertEqual(m["queue_delivery_ms"], 100.0)   # T5-T4
        self.assertEqual(m["preroll_ms"], 150.0)          # T5b-T5
        self.assertEqual(m["device_delay_ms"], 100.0)     # T6-T5b
        self.assertEqual(m["generation_ms"], 2800.0)      # T8-T2
        self.assertEqual(m["playback_complete_ms"], 4000.0)  # T9-T0
        self.assertIsNone(m["acoustic_start_ms"])          # T7 not measured
        self.assertIn("t7", m["missing"])

    def test_t6_is_not_t7(self):
        tl = S3.Timeline("rid", "prefix")
        tl.t0 = 0.0
        tl.t5b, tl.t6 = 1.0, 1.1
        m = tl.metrics()
        self.assertEqual(m["device_delay_ms"], 100.0)
        self.assertIsNone(m["acoustic_start_ms"],
                          "T6 must never be reported as an audible start")

    def test_summary_percentiles_and_missing(self):
        st = S3.summarize([1, 2, 3, 4, 5, None])
        self.assertEqual(st["runs"], 5)
        self.assertEqual(st["missing"], 1)
        self.assertEqual(st["p50"], 3.0)
        self.assertEqual(st["p95"], 4.8)
        self.assertEqual(st["min"], 1.0)
        self.assertEqual(st["max"], 5.0)

    def test_run_ids_unique(self):
        ids = {S3.new_run_id("t") for _ in range(2000)}
        self.assertEqual(len(ids), 2000)


class CorpusTests(unittest.TestCase):
    def test_corpus_integrity(self):
        ids = [p["id"] for p in S3.CORPUS]
        self.assertEqual(len(ids), len(set(ids)), "stable unique sample ids")
        self.assertEqual({p["bucket"] for p in S3.CORPUS}, set(S3.BUCKETS))
        cats = {p["category"] for p in S3.CORPUS}
        for required in ("colloquial", "question", "emotional", "numbers_dates",
                         "names", "hard_spanish", "punctuation_pauses",
                         "noisy_disfluent", "mixed_language", "long"):
            self.assertIn(required, cats)
        for p in S3.CORPUS:
            self.assertIn(p["lang"], ("ru", "es"))
            self.assertTrue(p["text"].strip())
            self.assertNotIn("@", p["text"])

    def test_scenarios_documented(self):
        for name in ("interruption", "mid_sentence_cancel", "slow_consumer",
                     "backpressure", "stream_end", "trailing_silence"):
            self.assertIn(name, S3.SCENARIOS)


class CancelTokenTests(unittest.TestCase):
    def test_token(self):
        tok = CancelToken()
        tok.check()  # not cancelled: no raise
        self.assertTrue(tok.cancel("because"))
        self.assertFalse(tok.cancel("again"), "cancel is idempotent")
        self.assertTrue(tok.is_set())
        self.assertEqual(tok.reason, "because")
        self.assertIsNotNone(tok.ts)
        with self.assertRaises(Cancelled):
            tok.check()


class ConsumerTests(unittest.TestCase):
    def test_preroll_and_t6(self):
        c = StreamingConsumer(1000, device=None, blocksize=100,
                              fixed_preroll_ms=20).start()
        try:
            c.push(np.zeros(50, np.float32))
            self.assertIsNotNone(c.t5b)
            time.sleep(0.25)
            self.assertIsNotNone(c.t6)
            c.push(np.ones(100, np.float32))
            c.finish(timeout=2)
            self.assertGreater(c.taken_samples, 0)
            self.assertFalse(c.device_measured)
        finally:
            c.finish(timeout=2)

    def test_adaptive_threshold(self):
        c = StreamingConsumer(1000, device=None, blocksize=100)
        try:
            self.assertEqual(round(c.start_threshold_s(), 3), 0.1)  # no gaps yet
            c._gaps.extend([0.2])
            self.assertEqual(round(c.start_threshold_s(), 3), 0.3)  # 1.5 x P90
            c._gaps.extend([2.0])
            self.assertEqual(round(c.start_threshold_s(), 3), 1.0)  # clamped
        finally:
            c.finish(timeout=1)

    def test_overflow_is_explicit(self):
        c = StreamingConsumer(1000, device=None, blocksize=10,
                              max_buffer_s=0.01, overflow_timeout_s=0.2,
                              clock_speed=0.0001, fixed_preroll_ms=0).start()
        try:
            c.push(np.zeros(50, np.float32))
            with self.assertRaises(BufferOverflow):
                for _ in range(5):
                    c.push(np.zeros(50, np.float32))
            self.assertGreaterEqual(c.overflow_events, 1)
        finally:
            c.cancel()
            c.finish(timeout=2)

    def test_cancel_releases_waiting_producer(self):
        c = StreamingConsumer(1000, device=None, blocksize=10,
                              max_buffer_s=0.01, overflow_timeout_s=5.0,
                              clock_speed=0.0001, fixed_preroll_ms=0).start()
        tok = CancelToken()
        err = []

        def producer():
            try:
                c.push(np.zeros(50, np.float32))
                time.sleep(0.02)
                for _ in range(10):
                    c.push(np.zeros(50, np.float32), cancel=tok)
            except Cancelled:
                err.append("cancelled")

        t = threading.Thread(target=producer)
        t.start()
        time.sleep(0.1)
        tok.cancel("stop")
        t.join(timeout=3)
        c.finish(timeout=2)
        self.assertEqual(err, ["cancelled"])

    def test_underrun_counted(self):
        # A device clock much faster than the producer must produce accounted
        # underruns, never a silent gap.
        c = StreamingConsumer(1000, device=None, blocksize=100,
                              clock_speed=50.0, fixed_preroll_ms=0).start()
        try:
            c.push(np.zeros(50, np.float32))
            time.sleep(0.2)
            self.assertGreater(c.underruns, 0)
            self.assertGreater(c.underrun_frames, 0)
        finally:
            c.cancel()
            c.finish(timeout=2)

    def test_cancel_clears_queue_and_stops_playback(self):
        c = StreamingConsumer(1000, device=None, blocksize=10,
                              clock_speed=0.1, fixed_preroll_ms=0).start()
        try:
            c.push(np.zeros(500, np.float32))
            time.sleep(0.05)
            info = c.cancel()
            self.assertGreater(info["residual_pcm_samples"], 0)
            self.assertTrue(info["playback_stopped"])
            self.assertEqual(c._q_samples, 0)
        finally:
            c.finish(timeout=2)


class IsolationTests(unittest.TestCase):
    def test_experiment_switch(self):
        old = os.environ.get("AURALOOM_ZONOS_PREFIX_EXPERIMENT")
        try:
            os.environ["AURALOOM_ZONOS_PREFIX_EXPERIMENT"] = "0"
            import hf_prefix
            self.assertFalse(hf_prefix.experiment_enabled())
        finally:
            if old is None:
                os.environ.pop("AURALOOM_ZONOS_PREFIX_EXPERIMENT", None)
            else:
                os.environ["AURALOOM_ZONOS_PREFIX_EXPERIMENT"] = old

    def test_no_production_reference(self):
        """The Stage 3 package is referenced only from experiments/."""
        root = os.path.abspath(os.path.join(EXP, ".."))   # 01-ПРОЕКТ
        offenders = []
        for sub in ("app", "tools", "tests"):
            base = os.path.join(root, sub)
            if not os.path.isdir(base):
                continue
            for dirpath, _dirs, files in os.walk(base):
                if "__pycache__" in dirpath:
                    continue
                for name in files:
                    if not name.endswith(".py"):
                        continue
                    path = os.path.join(dirpath, name)
                    with open(path, encoding="utf-8", errors="ignore") as fh:
                        text = fh.read()
                    if "zonos_prefix_streaming" in text or "stage3_common" in text:
                        offenders.append(os.path.relpath(path, root))
        self.assertEqual(offenders, [])


class QualityHelperTests(unittest.TestCase):
    def test_wer(self):
        from quality_pack import wer
        self.assertEqual(wer("hola que tal", "hola, ¿qué tal?"), 0.0)
        self.assertEqual(wer("uno dos tres", "uno dos"), 0.3333)
        self.assertEqual(wer("", ""), 0.0)

    def test_trailing_silence(self):
        from quality_pack import trailing_silence_s
        pcm = np.concatenate([np.ones(100, np.float32), np.zeros(400, np.float32)])
        self.assertEqual(trailing_silence_s(pcm, 1000), 0.4)


if __name__ == "__main__":
    unittest.main(verbosity=2)
