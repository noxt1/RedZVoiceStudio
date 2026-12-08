"""CI-гейт релизной схемы: проверки и их срабатывание на нарушениях."""

import os
import sys
import tempfile
import unittest
import io

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import ci_release_gate as gate  # noqa: E402
import release_policy as policy  # noqa: E402


class PolicyChecksTests(unittest.TestCase):
    def test_apache_default_passes(self):
        chk = gate.check_apache_default()
        self.assertTrue(chk.ok, chk.detail)
        self.assertIn(policy.DEFAULT_ENGINE, chk.detail)

    def test_xtts_blocked_without_acceptance(self):
        chk = gate.check_xtts_gate()
        self.assertTrue(chk.ok, chk.detail)
        # Гейт не должен оставить принятие в реальном workspace.
        self.assertFalse(policy.cpml_accepted())


class SteamMarkerTests(unittest.TestCase):
    def test_missing_marker_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            chk = gate.check_steam_marker(tmp)
            self.assertFalse(chk.ok)
            self.assertIn("не найден", chk.detail)

    def test_marker_in_internal_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, "_internal"))
            with open(os.path.join(tmp, "_internal", policy.STEAM_MARKER),
                      "w", encoding="utf-8") as fh:
                fh.write("steam\n")
            chk = gate.check_steam_marker(tmp)
            self.assertTrue(chk.ok, chk.detail)
            self.assertEqual(chk.detail, "_internal/steam_release.flag")

    def test_wrong_marker_content_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, policy.STEAM_MARKER),
                      "w", encoding="utf-8") as fh:
                fh.write("standard")
            chk = gate.check_steam_marker(tmp)
            self.assertFalse(chk.ok)
            self.assertIn("standard", chk.detail)


class XttsWeightsTests(unittest.TestCase):
    def _file(self, root, rel, payload=b"x" * 1024):
        path = os.path.join(root, rel.replace("/", os.sep))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as fh:
            fh.write(payload)

    def test_clean_bundle_passes_and_xtts_sources_allowed(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._file(tmp, "_internal/tools/check_xtts.py")
            self._file(tmp, "_internal/tools/fetch_xtts.py")
            chk = gate.check_no_xtts_weights(tmp)
            self.assertTrue(chk.ok, chk.detail)
            self.assertIn("проверено файлов: 2", chk.detail)

    def test_xtts_weight_file_detected(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._file(tmp, "_internal/xtts/model.pth")
            chk = gate.check_no_xtts_weights(tmp)
            self.assertFalse(chk.ok)
            self.assertIn("model.pth", chk.detail)

    def test_xtts_hf_cache_dir_detected(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._file(tmp, "models--tts-hub--XTTS-v2/snapshots/x/model.pth")
            self.assertFalse(gate.check_no_xtts_weights(tmp).ok)

    def test_looks_like_xtts_weights(self):
        self.assertTrue(gate.looks_like_xtts_weights("xtts/model.safetensors"))
        self.assertTrue(gate.looks_like_xtts_weights(
            "cache/models--tts-hub--XTTS-v2/config.json"))
        self.assertFalse(gate.looks_like_xtts_weights("tools/fetch_xtts.py"))
        self.assertFalse(gate.looks_like_xtts_weights(
            "_internal/PySide6/Qt6/bin/QtCore.dll"))
        # Демо пакета Coqui TTS — код, а не веса (ложное срабатывание ранее).
        self.assertFalse(gate.looks_like_xtts_weights(
            "engine/Lib/site-packages/TTS/demos/xtts_ft_demo/"
            "XTTS_finetune_colab.ipynb"))


class FullRunTests(unittest.TestCase):
    def test_policy_only_run_returns_checks(self):
        checks = gate.run("", policy_only=True)
        self.assertEqual([c.id for c in checks],
                         ["apache-default", "xtts-gate", "engine-editions"])
        self.assertTrue(all(c.ok for c in checks), [c.detail for c in checks])

    def test_full_run_fails_on_empty_bundle(self):
        with tempfile.TemporaryDirectory() as tmp:
            checks = gate.run(tmp, policy_only=False)
            failures = [c.id for c in checks if not c.ok]
            self.assertIn("steam-marker", failures)
            self.assertNotIn("apache-default", failures)
            self.assertNotIn("xtts-gate", failures)


class Utf8OutputTests(unittest.TestCase):
    """Гейт не падает на кириллице в cp1252-консоли GitHub Actions."""

    def test_cyrillic_on_cp1252_stream_does_not_raise(self):
        out_buf, err_buf = io.BytesIO(), io.BytesIO()
        out = io.TextIOWrapper(out_buf, encoding="cp1252")
        err = io.TextIOWrapper(err_buf, encoding="cp1252")
        old_out, old_err = sys.stdout, sys.stderr
        sys.stdout, sys.stderr = out, err
        try:
            gate._force_utf8_stdout()
            print("[PASS] xtts-gate: XTTS заблокирован без CPML — норма")
            out.flush()
        finally:
            sys.stdout, sys.stderr = old_out, old_err
        text = out_buf.getvalue().decode("utf-8")
        self.assertIn("XTTS заблокирован", text)


if __name__ == "__main__":
    unittest.main()
