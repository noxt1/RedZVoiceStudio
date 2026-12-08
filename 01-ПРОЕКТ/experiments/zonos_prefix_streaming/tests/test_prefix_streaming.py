"""Unit tests for the prefix-streaming prototype assembly (research only).

Run with the engine python:
  python -m unittest experiments.zonos_prefix_streaming.tests.test_prefix_streaming -v
(from 01-ПРОЕКТ; or run this file directly).

The 13 required checks are listed in REQUIRED_CHECKS. GPU/audio-dependent
checks are marked and skipped when the hardware is not there - never faked.
"""

from __future__ import annotations

import gc
import os
import sys
import types
import unittest
import weakref

import numpy as np
import torch

HERE = os.path.dirname(os.path.abspath(__file__))
EXP = os.path.dirname(HERE)
sys.path.insert(0, EXP)

from hf_prefix import PrefixStreamSession, experiment_enabled  # noqa: E402

REQUIRED_CHECKS = [
    "fragment_order", "no_duplication", "no_sample_loss", "last_fragment",
    "empty_fragment", "decoder_error", "playback_consumer_error",
    "interruption", "completion", "no_resource_leak", "timestamps_preserved",
    "experimental_mode_off", "no_production_impact",
]


class FakeConfig:
    lm = {"n_codebooks": 3, "audio_pad_id": 99, "eoa_id": 98, "max_seqlen": 1000}
    codec = {"hop": 10}
    generation = {}


class FakeModel:
    config = FakeConfig()


class FakeDecoder:
    def __init__(self, value=0.25):
        self.emitted = 0
        self.value = value
        self.closed = False
        self.produced = 0

    def step(self, buffer, complete, eos=None):
        new = int(complete) - self.emitted
        if new <= 0:
            return np.zeros(0, np.float32)
        self.emitted = int(complete)
        pcm = np.full(new * 10, self.value, np.float32)
        self.produced += len(pcm)
        return pcm

    def finish(self, buffer, target):
        pcm = self.step(buffer, target)
        self.emitted = -1
        if not pcm.size:
            pcm = np.full(1, self.value, np.float32)
            self.produced += len(pcm)
        return pcm

    def close(self):
        self.closed = True


def rows_fixture(n=16, eos_at=12):
    """Delayed rows [n_codebooks] with an EOA at frame ``eos_at``."""
    for k in range(n):
        row = [10 + k % 5] * 3
        if k == eos_at:
            row[0] = 98  # EOA
        yield row, (None if k < eos_at else eos_at), (k == n - 1)


def make_session(decoder=None, rows=None):
    dec = decoder or FakeDecoder()
    session = PrefixStreamSession(
        FakeModel(), cond=types.SimpleNamespace(rows=torch.zeros(0, 4, dtype=torch.int32)),
        twin=None, sampling=object(), seed=0, max_new_frames=64,
        prefill_rows=torch.zeros(0, 4, dtype=torch.int32),
        decoder_factory=lambda: dec)
    return session, dec, list(rows if rows is not None else rows_fixture())


class AssemblyTests(unittest.TestCase):
    def drive(self, session, rows):
        return list(session.run(rows_iter=iter(rows)))

    def test_fragment_order(self):
        session, dec, rows = make_session()
        out = self.drive(session, rows)
        meta_rows = [m["row"] for _, m in out]
        self.assertEqual(meta_rows, sorted(meta_rows))
        self.assertGreater(len(out), 1)

    def test_no_duplication(self):
        session, dec, rows = make_session()
        out = self.drive(session, rows)
        pcm = np.concatenate([p for p, _ in out])
        frames = np.frombuffer(pcm.tobytes(), dtype=np.float32)
        self.assertTrue(np.all(frames == dec.value))

    def test_no_sample_loss(self):
        session, dec, rows = make_session()
        out = self.drive(session, rows)
        total = sum(len(p) for p, _ in out)
        self.assertEqual(total, dec.produced)  # every decoded sample reached the consumer once
        self.assertEqual(session.fragments, len(out))

    def test_last_fragment(self):
        session, dec, rows = make_session()
        out = self.drive(session, rows)
        self.assertTrue(out[-1][1]["finished"])
        self.assertTrue(session.finished)

    def test_empty_fragment(self):
        class Drowsy(FakeDecoder):
            def step(self, buffer, complete, eos=None):
                if getattr(self, "calls", 0) % 2 == 0:
                    self.calls = getattr(self, "calls", 0) + 1
                    return np.zeros(0, np.float32)
                self.calls = getattr(self, "calls", 0) + 1
                return super().step(buffer, complete, eos)

        session, dec, rows = make_session(decoder=Drowsy())
        out = list(session.run(rows_iter=iter(rows)))
        self.assertTrue(all(len(p) > 0 for p, _ in out))

    def test_decoder_error(self):
        class Broken(FakeDecoder):
            def step(self, buffer, complete, eos=None):
                raise RuntimeError("decode failed")

        session, dec, rows = make_session(decoder=Broken())
        with self.assertRaises(RuntimeError):
            list(session.run(rows_iter=iter(rows)))

    def test_interruption(self):
        session, dec, rows = make_session()
        gen = session.run(rows_iter=iter(rows))
        next(gen)
        gen.close()  # GeneratorExit inside the session
        self.assertFalse(session.finished)
        session.close()
        self.assertTrue(dec.closed)

    def test_completion(self):
        session, dec, rows = make_session()
        list(session.run(rows_iter=iter(rows)))
        self.assertTrue(session.finished)

    def test_no_resource_leak(self):
        session, dec, rows = make_session()
        ref = weakref.ref(dec)
        list(session.run(rows_iter=iter(rows)))
        session.close()
        del dec
        gc.collect()
        self.assertIsNone(ref())

    def test_timestamps_preserved(self):
        session, dec, rows = make_session()
        list(session.run(rows_iter=iter(rows)))
        times = session.fragment_times
        self.assertGreaterEqual(len(times), 1)
        for t in times:
            self.assertLessEqual(t["t_row"], t["t_pcm"])
        for a, b in zip(times, times[1:]):
            self.assertLessEqual(a["t_pcm"], b["t_pcm"])


class PlaybackConsumerTests(unittest.TestCase):
    def test_playback_consumer_error(self):
        import stage1_common as S

        class FailingStream:
            def write(self, data):
                raise IOError("device lost")

            def stop(self):
                pass

            def close(self):
                pass

        consumer = S.TestPlaybackConsumer(24000, realtime=True)
        consumer._stream = FailingStream()
        consumer.start()
        consumer.push(np.zeros(100, np.float32))
        consumer.finish(timeout=2)
        self.assertIn("device lost", consumer.error)


class ModeTests(unittest.TestCase):
    def test_experimental_mode_off(self):
        old = os.environ.get("AURALOOM_ZONOS_PREFIX_EXPERIMENT")
        try:
            os.environ["AURALOOM_ZONOS_PREFIX_EXPERIMENT"] = "0"
            self.assertFalse(experiment_enabled())
            os.environ["AURALOOM_ZONOS_PREFIX_EXPERIMENT"] = "1"
            self.assertTrue(experiment_enabled())
        finally:
            if old is None:
                os.environ.pop("AURALOOM_ZONOS_PREFIX_EXPERIMENT", None)
            else:
                os.environ["AURALOOM_ZONOS_PREFIX_EXPERIMENT"] = old

    def test_no_production_impact(self):
        """Nothing outside experiments/ references the experiment, and the
        experiment imports no production pipeline module."""
        root = os.path.abspath(os.path.join(EXP, "..", ".."))
        src_roots = [root] + [os.path.join(root, d) for d in ("app", "tools", "tests", "player")]
        offenders = []
        for base in src_roots:
            if not os.path.isdir(base):
                continue
            for dirpath, dirnames, filenames in os.walk(base):
                rel = os.path.relpath(dirpath, root)
                if rel.startswith("experiments") or ".git" in rel or "__pycache__" in rel:
                    continue
                if rel.startswith("dist") or rel.startswith("build"):
                    continue
                for name in filenames:
                    if not name.endswith(".py"):
                        continue
                    path = os.path.join(dirpath, name)
                    try:
                        with open(path, encoding="utf-8", errors="ignore") as fh:
                            text = fh.read()
                    except OSError:
                        continue
                    if "zonos_prefix_streaming" in text or "prefix_streaming" in text:
                        offenders.append(os.path.join(rel, name))
        self.assertEqual(offenders, [])
        # Importing the experiment in a fresh process must not pull in the
        # production pipeline (checked in a subprocess: test order is not
        # evidence).
        import subprocess
        code = ("import sys; sys.path.insert(0, r'%s'); import hf_prefix; "
                "assert 'tts_backends' not in sys.modules; "
                "assert 'live_translate' not in sys.modules" % EXP)
        res = subprocess.run([sys.executable, "-c", code], capture_output=True,
                             text=True, timeout=180)
        self.assertEqual(res.returncode, 0, res.stderr[-2000:])


@unittest.skipUnless(torch.cuda.is_available(), "GPU-dependent check")
class GpuStreamingTests(unittest.TestCase):
    """Real prefix decode on the pinned snapshot (needs CUDA + the HF cache)."""

    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(EXP)), "tools"))
        from tts_backends import Zonos3Backend
        cls.backend = Zonos3Backend()
        try:
            cls.backend.load(r"B:\Auraloom-TTS-Research-2026-12-08\audio\ref\ref10.wav")
        except Exception as exc:  # noqa: BLE001
            raise unittest.SkipTest(f"model unavailable: {exc}")
        cls.backend.warmup("ru")

    def test_real_prefix_decode(self):
        import stage1_common as S
        from proto_prefix import build_prompt, run_proto, stream_settings
        ph = S.phrase("ru_s1")
        r = run_proto(self.backend, ph, 1234, settings=stream_settings())
        m = r["metrics"]
        self.assertGreater(m["n_fragments"], 0)
        self.assertIsNotNone(m["ttfa_ms"])
        self.assertLess(m["ttfa_ms"], m["generation_ms"])
        self.assertGreater(m["audio_s"], 0.5)


if __name__ == "__main__":
    unittest.main(verbosity=2)
