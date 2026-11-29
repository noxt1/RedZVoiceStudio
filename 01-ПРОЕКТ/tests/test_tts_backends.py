"""Единый TTS-слой: контракт, каталог, адаптер reference, отсутствие Piper."""

import os
import sys
import tempfile
import unittest

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import tts_backends as tb  # noqa: E402
import model_registry as mreg  # noqa: E402
import release_policy as policy  # noqa: E402


class EngineCatalogTests(unittest.TestCase):
    def test_engine_order_apache_first(self):
        ids = tb.engine_ids()
        self.assertEqual(ids[-1], "xtts")
        self.assertEqual(ids[:4], ["qwen3-tts-0.6b", "qwen3-tts-1.7b",
                                   "zonos3-mini", "moss-tts-realtime"])

    def test_registry_has_tts_without_piper(self):
        models = mreg.models_for_kind("tts")
        ids = {m["id"] for m in models}
        self.assertEqual(ids, {"xtts", "qwen3-tts-0.6b", "qwen3-tts-1.7b",
                               "zonos3-mini", "moss-tts-realtime"})
        for item in models:
            self.assertNotIn("piper", (item["name"] + item["repo"]).lower())
            self.assertTrue(item["license"])

    def test_qwen_licenses_are_apache(self):
        for engine_id in ("qwen3-tts-0.6b", "qwen3-tts-1.7b"):
            spec = tb.engine_spec(engine_id)
            self.assertEqual(spec["license"], "Apache-2.0")
            self.assertTrue(spec["weights_redistributable"])
            self.assertTrue(spec["repo"].startswith("Qwen/Qwen3-TTS-"))

    def test_xtts_weights_not_redistributable(self):
        self.assertFalse(tb.engine_spec("xtts")["weights_redistributable"])

    def test_unknown_engine_rejected(self):
        with self.assertRaises(RuntimeError):
            tb.create("piper")


class ReferenceTests(unittest.TestCase):
    def _write(self, path, seconds=4.0, sr=48000):
        import soundfile as sf
        t = np.arange(int(sr * seconds)) / float(sr)
        audio = (0.2 * np.sin(2 * np.pi * 220 * t)).astype(np.float32)
        sf.write(path, audio, sr, subtype="PCM_16")

    def test_reference_adapted_without_overwriting(self):
        import soundfile as sf
        with tempfile.TemporaryDirectory() as tmp:
            src = os.path.join(tmp, "reference.wav")
            self._write(src)
            before = os.path.getsize(src)
            out = tb.prepare_reference(src, "qwen3-tts-0.6b")
            self.assertTrue(os.path.isfile(out["path"]))
            self.assertNotEqual(os.path.abspath(out["path"]),
                                os.path.abspath(src))
            self.assertEqual(os.path.getsize(src), before)
            info = sf.info(out["path"])
            self.assertEqual(info.samplerate, tb.SAMPLE_RATE)
            self.assertEqual(info.channels, 1)
            self.assertGreaterEqual(out["seconds"], tb.QWEN_REF_MIN_SEC)

    def test_reference_text_loaded(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = os.path.join(tmp, "reference.wav")
            self._write(src)
            with open(src + ".txt", "w", encoding="utf-8") as fh:
                fh.write("Привет, это мой голос.")
            self.assertEqual(tb.read_reference_text(src),
                             "Привет, это мой голос.")

    def test_short_reference_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = os.path.join(tmp, "short.wav")
            self._write(src, seconds=0.2)
            with self.assertRaises(RuntimeError):
                tb.prepare_reference(src, "qwen3-tts-0.6b")

    def test_silent_reference_rejected(self):
        import soundfile as sf
        with tempfile.TemporaryDirectory() as tmp:
            src = os.path.join(tmp, "silent.wav")
            sf.write(src, np.zeros(48000, dtype=np.float32), 48000)
            with self.assertRaises(RuntimeError):
                tb.prepare_reference(src, "qwen3-tts-0.6b")


class ReleasePolicyTests(unittest.TestCase):
    def test_apache_default_blocks_xtts_without_acceptance(self):
        with tempfile.TemporaryDirectory() as tmp:
            old = os.environ.get("AURALOOM_WORKSPACE")
            os.environ["AURALOOM_WORKSPACE"] = tmp
            try:
                self.assertFalse(policy.cpml_accepted())
                self.assertEqual(policy.sanitize_engine("xtts"),
                                 "zonos3-mini")
                with self.assertRaises(PermissionError):
                    tb.create("xtts")
                policy.accept_cpml()
                self.assertTrue(policy.cpml_accepted())
                self.assertEqual(policy.sanitize_engine("xtts"), "xtts")
                self.assertEqual(type(tb.create("xtts")).__name__,
                                 "XttsBackend")
                policy.revoke_cpml()
                self.assertFalse(policy.cpml_accepted())
            finally:
                if old is None:
                    os.environ.pop("AURALOOM_WORKSPACE", None)
                else:
                    os.environ["AURALOOM_WORKSPACE"] = old


class MissingTtsModelTests(unittest.TestCase):
    """Движок обязан жить без установленной TTS-модели (ASR/MT отдельно)."""

    def _reference(self, tmp):
        import soundfile as sf
        path = os.path.join(tmp, "reference.wav")
        sr = 48000
        t = np.arange(sr) / float(sr)
        sf.write(path, (0.2 * np.sin(2 * np.pi * 220 * t)).astype(np.float32),
                 sr, subtype="PCM_16")
        return path

    def test_start_tts_reports_model_missing_without_raising(self):
        import live_translate as lt
        events = []
        old_emit, old_installed = lt.emit, tb.model_installed
        lt.emit = events.append
        tb.model_installed = lambda engine_id: False
        try:
            with tempfile.TemporaryDirectory() as tmp:
                ref = self._reference(tmp)
                engine = lt.Engine()
                engine.reference = ref
                engine._start_tts(ref)      # не должно бросить исключение
                self.assertEqual(engine.tts_state, "MODEL_MISSING")
                self.assertIsNone(engine.tts_backend)
                self.assertIsNone(engine.tts)
                state = [e for e in events
                         if e.get("event") == "tts_state"][-1]
                self.assertEqual(state["state"], "MODEL_MISSING")
                self.assertIn("не установлена", state["error"])
                # синтез без модели — понятная ошибка, а не краш
                engine.speak("hola", seq=7)
                errors = [e for e in events if e.get("event") == "tts_error"]
                self.assertTrue(errors)
                self.assertEqual(errors[-1]["engine"], engine.tts_engine)
                self.assertIn("не установлена", errors[-1]["message"])
        finally:
            lt.emit, tb.model_installed = old_emit, old_installed

    def test_failed_tts_load_does_not_kill_engine(self):
        import live_translate as lt
        events = []
        old_emit, old_installed = lt.emit, tb.model_installed
        lt.emit = events.append
        tb.model_installed = lambda engine_id: True
        try:
            with tempfile.TemporaryDirectory() as tmp:
                ref = self._reference(tmp)
                engine = lt.Engine()
                engine.reference = ref

                def boom(_reference):
                    raise RuntimeError("веса битые")

                engine._load_tts = boom
                engine._start_tts(ref)
                self.assertEqual(engine.tts_state, "ERROR")
                self.assertIn("веса битые", engine.tts_error)
                self.assertIsNone(engine.tts_backend)
        finally:
            lt.emit, tb.model_installed = old_emit, old_installed


class BackendBehaviourTests(unittest.TestCase):
    def test_xtts_supports_russian_after_cpml(self):
        with tempfile.TemporaryDirectory() as tmp:
            old = os.environ.get("AURALOOM_WORKSPACE")
            os.environ["AURALOOM_WORKSPACE"] = tmp
            try:
                policy.accept_cpml()
                backend = tb.create("xtts")
                self.assertTrue(backend.supports("ru"))
                self.assertTrue(backend.supports("es"))
                self.assertFalse(backend.loaded)
            finally:
                policy.revoke_cpml()
                if old is None:
                    os.environ.pop("AURALOOM_WORKSPACE", None)
                else:
                    os.environ["AURALOOM_WORKSPACE"] = old

    def test_qwen_language_limits(self):
        backend = tb.create("qwen3-tts-0.6b")
        for lang in ("ru", "en", "es", "it"):
            self.assertTrue(backend.supports(lang))
        # Qwen не заявляет польский/турецкий: ошибка должна быть явной
        self.assertFalse(backend.supports("pl"))
        self.assertFalse(backend.supports("tr"))

    def test_qwen_stream_rejects_unsupported_language(self):
        backend = tb.create("qwen3-tts-0.6b")
        with self.assertRaises(RuntimeError):
            next(iter(backend.stream("test", "pl", {})))

    def test_no_piper_in_actual_code(self):
        """Piper не должен встречаться в рабочем коде и спеках."""
        banned = ("from piper", "import piper", "PiperVoice",
                  "piper_phonemize", "PIPER_VOICES", "_uses_piper")
        checked = 0
        for folder in ("app", "tools"):
            base = os.path.join(ROOT, folder)
            for root, dirs, files in os.walk(base):
                dirs[:] = [d for d in dirs if d not in ("__pycache__",
                                                       "archive", "build")]
                for name in files:
                    if not name.endswith((".py", ".spec")):
                        continue
                    path = os.path.join(root, name)
                    if os.path.abspath(path) == os.path.abspath(__file__):
                        continue
                    with open(path, encoding="utf-8", errors="replace") as fh:
                        text = fh.read()
                    checked += 1
                    for needle in banned:
                        self.assertNotIn(needle, text,
                                         f"{needle} остался в {path}")
        self.assertGreater(checked, 30)


if __name__ == "__main__":
    unittest.main()
