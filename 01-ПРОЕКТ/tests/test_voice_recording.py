"""Запись образца голоса: длительность, формат, отказ и reference (spec 003).

Известный дефект: `reference.wav` 0.16 с и `take_01.wav` 0.09 с — движок
честно отказывается с таким образцом. Здесь проверяется фактический путь:
микрофон → буфер → WAV, проверки качества и сборка reference.

Микрофон не нужен: `sounddevice` подменяется детерминированным потоком,
который отдаёт ровно те блоки, что мы подаём.
"""
from __future__ import annotations

import os
import sys
import tempfile
import types
import unittest

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "app"), os.path.join(ROOT, "app", "qtapp")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import soundfile as sf  # noqa: E402

import studio_core as core  # noqa: E402


def tone(seconds: float, sr: int = 16000, freq: float = 180.0,
         amp: float = 0.3) -> np.ndarray:
    t = np.arange(int(seconds * sr), dtype=np.float32) / float(sr)
    return (amp * np.sin(2 * np.pi * freq * t)).astype(np.float32)


class _FakeStream:
    def __init__(self, **kwargs) -> None:
        self.kwargs = kwargs
        self.started = False
        self.stopped = False
        self.closed = False

    def start(self) -> None:
        self.started = True

    def stop(self) -> None:
        self.stopped = True

    def close(self) -> None:
        self.closed = True

    def feed(self, block: np.ndarray, status=None) -> None:
        self.kwargs["callback"](block, len(block), None, status)


class RecorderTest(unittest.TestCase):
    """Recorder действительно накапливает захваченные блоки."""

    def setUp(self) -> None:
        import audiodev

        self.streams: list[_FakeStream] = []
        outer = self

        class _SD(types.ModuleType):
            def InputStream(self, **kwargs):
                stream = _FakeStream(**kwargs)
                outer.streams.append(stream)
                return stream

        self._saved_sd = sys.modules.get("sounddevice")
        sys.modules["sounddevice"] = _SD("sounddevice")
        self._saved_best = audiodev.best_rate
        self._saved_safe = audiodev.safe_input
        audiodev.best_rate = lambda device, kind, default=44100: 16000
        audiodev.safe_input = lambda device: device
        self.rec = core.Recorder()

    def tearDown(self) -> None:
        import audiodev

        audiodev.best_rate = self._saved_best
        audiodev.safe_input = self._saved_safe
        if self._saved_sd is not None:
            sys.modules["sounddevice"] = self._saved_sd
        else:
            sys.modules.pop("sounddevice", None)

    def _feed(self, seconds: float, blocksize: int = 1024,
              amp: float = 0.3) -> None:
        stream = self.streams[-1]
        data = tone(seconds, 16000, amp=amp)
        for start in range(0, len(data), blocksize):
            block = data[start:start + blocksize]
            if block.size:
                stream.feed(block.reshape(-1, 1))

    def test_five_seconds_are_kept_in_full(self) -> None:
        self.rec.start()
        self.assertIs(self.streams[-1].started, True)
        self._feed(5.0)
        audio = self.rec.stop()
        self.assertEqual(len(audio), 5 * 16000)
        self.assertAlmostEqual(len(audio) / 16000, 5.0, places=3)
        self.assertEqual(audio.dtype, np.float32)
        self.assertGreater(float(np.abs(audio).max()), 0.25)
        self.assertIs(self.streams[-1].stopped, True)
        self.assertIs(self.streams[-1].closed, True)

    def test_empty_recording_is_empty_not_last_block(self) -> None:
        self.rec.start()
        audio = self.rec.stop()
        self.assertEqual(audio.size, 0)

    def test_stream_status_does_not_drop_audio(self) -> None:
        self.rec.start()
        stream = self.streams[-1]
        stream.feed(tone(0.5).reshape(-1, 1), status="input overflow")
        audio = self.rec.stop()
        self.assertEqual(len(audio), 8000)
        self.assertIn("overflow", self.rec.status_note)


class QualityTest(unittest.TestCase):
    """Ровно те длительности, что были в дефектных файлах."""

    def test_short_takes_are_rejected(self) -> None:
        for seconds in (0.093, 0.157):
            with self.subTest(seconds=seconds):
                rep = core.quality_report(tone(seconds))
                self.assertFalse(rep["ok"])
                self.assertIn("коротко", rep["reason"])

    def test_five_seconds_of_speech_passes(self) -> None:
        rep = core.quality_report(tone(5.0), 16000)
        self.assertTrue(rep["ok"], rep)
        self.assertAlmostEqual(rep["dur"], 5.0, places=3)

    def test_silence_is_rejected(self) -> None:
        rep = core.quality_report(np.zeros(5 * 16000, dtype=np.float32))
        self.assertFalse(rep["ok"])
        self.assertIn("тихо", rep["reason"])


class BuildReferenceTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = self.tmp.name
        self.out = os.path.join(self.dir, "reference.wav")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _take(self, name: str, seconds: float, sr: int = 16000,
              amp: float = 0.3) -> str:
        path = os.path.join(self.dir, name)
        sf.write(path, tone(seconds, sr, amp=amp), sr)
        return path

    def test_duration_and_format(self) -> None:
        a = self._take("a.wav", 2.0)
        b = self._take("b.wav", 2.0, amp=0.35)
        res = core.build_reference([a, b], self.out)
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["count"], 2)
        self.assertAlmostEqual(res["duration"], 4.35, delta=0.15)
        info = sf.info(self.out)
        self.assertEqual(info.samplerate, core.SR)
        self.assertEqual(info.channels, 1)
        self.assertEqual(info.subtype, "PCM_16")
        self.assertAlmostEqual(info.frames / core.SR, res["duration"],
                               places=2)

    def test_short_take_does_not_pollute_reference(self) -> None:
        good = self._take("good.wav", 3.0)
        bad = self._take("bad.wav", 0.093)
        res = core.build_reference([good, bad], self.out)
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["rejected"], 1)
        self.assertAlmostEqual(res["duration"], 3.0, delta=0.15)

    def test_only_short_recordings_leave_old_reference_intact(self) -> None:
        sf.write(self.out, tone(4.0), 16000)
        with open(self.out, "rb") as fh:
            before = fh.read()
        bad = self._take("bad.wav", 0.093)
        res = core.build_reference([bad], self.out)
        self.assertFalse(res["ok"])
        self.assertIn("нет пригодных", res["reason"])
        with open(self.out, "rb") as fh:
            self.assertEqual(fh.read(), before)
        self.assertEqual([n for n in os.listdir(self.dir)
                          if n.startswith(".reference-")], [])

    def test_silent_take_is_rejected(self) -> None:
        good = self._take("good.wav", 2.0)
        silent = os.path.join(self.dir, "silent.wav")
        sf.write(silent, np.zeros(4 * 16000, dtype=np.float32), 16000)
        res = core.build_reference([good, silent], self.out)
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["rejected"], 1)
        self.assertAlmostEqual(res["duration"], 2.0, delta=0.15)

    def test_48k_take_is_resampled(self) -> None:
        path = self._take("take48.wav", 2.0, sr=48000)
        res = core.build_reference([path], self.out)
        self.assertTrue(res["ok"], res)
        info = sf.info(self.out)
        self.assertEqual(info.samplerate, core.SR)
        self.assertAlmostEqual(info.frames / core.SR, 2.0, delta=0.1)

    def test_no_recordings(self) -> None:
        res = core.build_reference([], self.out)
        self.assertFalse(res["ok"])
        self.assertIn("нет записей", res["reason"])


class ControllerRecordingTest(unittest.TestCase):
    """Кнопка Start/Stop: запись сохраняется с фактической длительностью."""

    @classmethod
    def setUpClass(cls) -> None:
        from PySide6.QtCore import QCoreApplication
        cls.app = QCoreApplication.instance() or QCoreApplication([])

    def setUp(self) -> None:
        import voice_controller as vc

        self.vc_mod = vc
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = self.tmp.name
        self.saved_paths = vc.sp.output_paths
        self.saved_ref = vc.sp.active_reference
        self.saved_build = vc.core.build_reference
        vc.sp.output_paths = lambda: {"samples": self.dir,
                                      "reference": os.path.join(self.dir,
                                                                "reference.wav")}
        vc.sp.active_reference = lambda: os.path.join(self.dir, "reference.wav")
        self.ctrl = vc.VoiceController()
        self.ctrl._pick_mic = lambda: (None, "тестовый микрофон")
        self.fake = _FakeRecorder()
        self.ctrl.recorder = self.fake

    def tearDown(self) -> None:
        self.vc_mod.sp.output_paths = self.saved_paths
        self.vc_mod.sp.active_reference = self.saved_ref
        self.vc_mod.core.build_reference = self.saved_build
        self.tmp.cleanup()

    def _record(self, audio: np.ndarray) -> None:
        self.fake.audio = audio
        self.ctrl._start_recording()
        self.ctrl._stop_recording()

    def _takes(self) -> list[str]:
        """Все WAV в samples, включая новые сессии по датам."""
        out = []
        for root, _dirs, files in os.walk(self.dir):
            for name in files:
                if name.lower().endswith(".wav"):
                    out.append(os.path.join(root, name))
        return sorted(out)

    def test_recording_is_saved_with_real_duration(self) -> None:
        self._record(tone(5.0))
        takes = self._takes()
        self.assertEqual(len(takes), 1, self.ctrl._error)
        path = takes[0]
        # Новая раскладка: <дата>/session-<время>/prompt_01_take_01.wav
        self.assertIn(os.sep + "session-", path)
        self.assertTrue(path.endswith("prompt_01_take_01.wav"))
        info = sf.info(path)
        self.assertAlmostEqual(info.duration, 5.0, delta=0.01)
        self.assertEqual(info.samplerate, 16000)
        self.assertEqual(self.ctrl._records.get(0), path)

    def test_second_recording_does_not_overwrite_the_first(self) -> None:
        self._record(tone(5.0))
        self.ctrl.selectPrompt(0)
        self._record(tone(5.0))
        self.assertEqual(len(self._takes()), 2, self.ctrl._error)

    def test_short_recording_is_not_saved(self) -> None:
        self._record(tone(0.16))
        self.assertEqual(self._takes(), [])
        self.assertIn("коротко", self.ctrl._error)

    def test_silent_recording_is_not_saved(self) -> None:
        self._record(np.zeros(5 * 16000, dtype=np.float32))
        self.assertEqual(self._takes(), [])
        self.assertIn("переделай", self.ctrl._error)

    def test_failed_recording_keeps_previous_take(self) -> None:
        path = os.path.join(self.dir, "take_01.wav")
        sf.write(path, tone(4.0), 16000)
        with open(path, "rb") as fh:
            before = fh.read()
        self._record(tone(0.1))
        with open(path, "rb") as fh:
            self.assertEqual(fh.read(), before)

    def test_reference_note_reports_duration(self) -> None:
        notes: list[tuple[bool, str]] = []
        self.ctrl.referenceBuildFinished.connect(
            lambda ok, note: notes.append((ok, note)))
        self.vc_mod.core.build_reference = lambda samples, out: {
            "ok": True, "duration": 7.5, "count": 2}
        self.ctrl._build_reference_job(["a.wav", "b.wav"])
        self.assertTrue(notes)
        self.assertTrue(notes[0][0])
        self.assertIn("7.5", notes[0][1])


class _FakeRecorder:
    def __init__(self) -> None:
        self.sr = 16000
        self.level = 0.0
        self.status_note = ""
        self.audio = np.zeros(0, dtype=np.float32)
        self.started_with = None
        self.stopped = False

    def start(self, device=None) -> None:
        self.started_with = device

    def stop(self):
        self.stopped = True
        return self.audio


if __name__ == "__main__":
    unittest.main()
