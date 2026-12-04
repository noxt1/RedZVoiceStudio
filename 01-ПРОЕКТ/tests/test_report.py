"""Единый отчёт RC5.3: старый путь `reports.collect` тоже безопасен."""

import os
import sys
import tempfile
import unittest
import zipfile
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for path in (os.path.join(ROOT, "app"), os.path.join(ROOT, "tools")):
    if path not in sys.path:
        sys.path.insert(0, path)

import branding  # noqa: E402
import diagnostics as app_diag  # noqa: E402
import reports  # noqa: E402


class TestReport(unittest.TestCase):
    def _workspace(self, tmp: str) -> str:
        logs = os.path.join(tmp, "logs")
        os.makedirs(logs, exist_ok=True)
        with open(os.path.join(logs, "live_engine.log"), "w",
                  encoding="utf-8") as fh:
            fh.write("ru='СЕКРЕТНАЯ ФРАЗА' es='FRASE SECRETA'\n")
        with open(os.path.join(logs, "diagnostics.log"), "w",
                  encoding="utf-8") as fh:
            fh.write("СЕКРЕТНАЯ ФРАЗА token sk-test1234567890abcdef\n")
        with open(os.path.join(tmp, "ui_settings.json"), "w",
                  encoding="utf-8") as fh:
            fh.write('{"name": "СЕКРЕТНЫЙ ПОЛЬЗОВАТЕЛЬ", "mode": "balanced"}')
        with open(os.path.join(tmp, "history.jsonl"), "w",
                  encoding="utf-8") as fh:
            fh.write('{"es": "secreto"}\n')
        profiles = os.path.join(tmp, "voice_profiles")
        os.makedirs(profiles, exist_ok=True)
        with open(os.path.join(profiles, "me.wav"), "wb") as fh:
            fh.write(b"RIFF0000")
        return tmp

    def test_report_has_no_raw_logs_or_settings(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = self._workspace(tmp)
            diag = app_diag.Diagnostics()
            diag.record({"op_id": "o", "stage": "ASR", "status": "SUCCESS",
                         "device": "Realtek Mic"})
            with mock.patch.object(app_diag, "get", lambda: diag), \
                    mock.patch.object(app_diag.sp, "workspace",
                                      lambda: ws):
                path = reports.collect("снимок диагностики",
                                       workspace_dir=ws)
            self.assertTrue(os.path.exists(path))
            with zipfile.ZipFile(path) as zf:
                names = zf.namelist()
                blob = b"".join(zf.read(n) for n in names)
            text = blob.decode("utf-8", errors="replace")
            self.assertNotIn("settings.json", names)
            self.assertNotIn("logs/live_engine.log", names)
            self.assertFalse(any("history" in n for n in names))
            self.assertFalse(any("voice_profiles" in n for n in names))
            for marker in ("СЕКРЕТНАЯ ФРАЗА", "FRASE SECRETA",
                           "СЕКРЕТНЫЙ ПОЛЬЗОВАТЕЛЬ", "sk-test1234567890",
                           "Realtek"):
                self.assertNotIn(marker, text)
            self.assertIn(branding.APP_VERSION, text)

    def test_report_is_a_valid_zip(self):
        with tempfile.TemporaryDirectory() as tmp:
            diag = app_diag.Diagnostics()
            with mock.patch.object(app_diag, "get", lambda: diag), \
                    mock.patch.object(app_diag.sp, "workspace",
                                      lambda: tmp):
                path = reports.collect("", workspace_dir=tmp)
            self.assertTrue(zipfile.is_zipfile(path))
            with zipfile.ZipFile(path) as zf:
                self.assertIn("report.json", zf.namelist())


if __name__ == "__main__":
    unittest.main(verbosity=2)
