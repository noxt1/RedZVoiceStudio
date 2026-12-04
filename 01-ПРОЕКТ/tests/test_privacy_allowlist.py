"""Строгий allow-list диагностического ZIP: проверяется готовый архив.

Маркеры размещаются во всех потенциально опасных местах (message, error,
traceback, вложенные объекты, списки, тексты фраз, окружение) и ищутся в
каждом файле ZIP, а не только в отдельных функциях санитизации.
"""

from __future__ import annotations

import json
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

import diagnostics as app_diag  # noqa: E402
import diagnostics_core as dc  # noqa: E402

MARKERS = (
    "PRIVACY_MARKER_MESSAGE_7f3a",
    "PRIVACY_MARKER_ERROR_7f3a",
    "PRIVACY_MARKER_TRACEBACK_7f3a",
    "PRIVACY_MARKER_NESTED_7f3a",
    "PRIVACY_MARKER_LIST_7f3a",
    "PRIVACY_MARKER_PHRASE_7f3a",
    "PRIVACY_MARKER_ENV_7f3a",
    "СЕКРЕТНАЯ_ФРАЗА_МАРКЕР",
)


def _dangerous_events() -> list[dict]:
    nested = {"deep": {"phrase": MARKERS[3], "list": [MARKERS[4]]}}
    return [
        {
            "schema": dc.SCHEMA_VERSION,
            "op_id": "out-00000001-abcd",
            "dir": "outgoing",
            "stage": "ASR",
            "status": "FAILED",
            "reason_code": "asr_error",
            "error_class": "RuntimeError",
            "errno": 5,
            "frames": 16000,
            "duration_ms": 12,
            "message": MARKERS[0],
            "error": MARKERS[1],
            "traceback": MARKERS[2],
            "text": MARKERS[5],
            "ru": MARKERS[7],
            "es": MARKERS[7],
            "meta": nested,
            "reasons": [MARKERS[4]],
            "device": "PRIVACY_MARKER_DEVICE_7f3a",
            "PRIVACY_KEY_7f3a": MARKERS[3],
        },
        {
            "op_id": "out-00000001-abcd",
            "dir": "outgoing",
            "stage": "MT_INFERENCE",
            "status": "FAILED",
            "reason_code": "inference_error",
            "error_class": "ValueError",
            "error": {"nested": MARKERS[3]},
            "traceback": [MARKERS[2]],
            "duration_ms": 40,
        },
        {
            "op_id": "out-00000001-abcd",
            "stage": "TTS_SYNTHESIS",
            "status": "FAILED",
            "reason_code": "synthesis_error",
            "message": {"text": MARKERS[0]},
        },
    ]


class StrictAllowListZipTest(unittest.TestCase):
    def _build(self, tmp: str, events: list[dict], config: dict | None = None,
               include_device_names: bool = False) -> str:
        env = dc.collect_environment(
            app_version="test",
            config=config or {},
            engine_env={"torch": "2.11", "gpu": "Test GPU"})
        env["process"] = {"state": "RUNNING", "exit_code": None,
                          "last_heartbeat": 1.0, "protocol": 4}
        path = os.path.join(tmp, "report.zip")
        dc.build_report(path, events=events, environment=env,
                        include_device_names=include_device_names,
                        workspace=tmp, app_version="test")
        return path

    def _assert_no_markers(self, path: str) -> str:
        blob = ""
        with zipfile.ZipFile(path) as zf:
            names = zf.namelist()
            self.assertTrue(names)
            for name in names:
                blob += zf.read(name).decode("utf-8", errors="replace")
        for marker in MARKERS + ("PRIVACY_MARKER_DEVICE_7f3a",
                                 "PRIVACY_KEY_7f3a"):
            self.assertNotIn(marker, blob, marker)
        return blob

    def test_real_zip_has_no_user_text_anywhere(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self._build(tmp, _dangerous_events())
            blob = self._assert_no_markers(path)
            # Полезная диагностика сохраняется: этап, код, класс, числа.
            self.assertIn("asr_error", blob)
            self.assertIn("RuntimeError", blob)
            self.assertIn("16000", blob)
            with zipfile.ZipFile(path) as zf:
                report = json.loads(zf.read("report.json").decode("utf-8"))
                # error/traceback — только длина, без содержимого.
                stage_asr = next(e for e in
                                 [json.loads(line) for line in
                                  zf.read("pipeline-events.jsonl").decode(
                                      "utf-8").splitlines()]
                                 if e.get("stage") == "ASR")
            self.assertEqual(stage_asr["error"]["chars"], len(MARKERS[1]))
            self.assertEqual(stage_asr["reason_code"], "asr_error")
            self.assertEqual(stage_asr["errno"], 5)
            self.assertNotIn("message", stage_asr)
            self.assertNotIn("meta", stage_asr)
            self.assertEqual(report["verdict"], "FAIL")

    def test_nested_dict_and_list_cannot_bypass(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self._build(tmp, [{
                "stage": "IPC", "status": "FAILED",
                "reason_code": "engine_error",
                "error": {"traceback": {"text": MARKERS[3]}},
                "traceback": [[[MARKERS[2]]]],
                "extra": {"message": MARKERS[0]},
            }])
            self._assert_no_markers(path)

    def test_environment_config_is_allow_listed(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self._build(
                tmp, [],
                config={"mode": "balanced",
                        "engine_state": MARKERS[6],
                        "unknown_setting": {"secret": MARKERS[3]},
                        "selected_asr": "faster-whisper-large-v3"})
            blob = self._assert_no_markers(path)
            self.assertIn("balanced", blob)
            self.assertIn("faster-whisper-large-v3", blob)

    def test_device_names_only_with_explicit_consent(self):
        events = [{"stage": "AUDIO_CAPTURE", "status": "SUCCESS",
                   "device": "PRIVACY_MARKER_DEVICE_7f3a"}]
        with tempfile.TemporaryDirectory() as tmp:
            path = self._build(tmp, events)
            self._assert_no_markers(path)
        with tempfile.TemporaryDirectory() as tmp:
            path = self._build(tmp, events, include_device_names=True)
            with zipfile.ZipFile(path) as zf:
                events_text = zf.read("pipeline-events.jsonl").decode("utf-8")
            # Явное согласие пользователя — имя разрешено.
            self.assertIn("PRIVACY_MARKER_DEVICE_7f3a", events_text)

    def test_production_diagnostics_build_path(self):
        """GUI-события и события движка проходят один и тот же allow-list."""
        with tempfile.TemporaryDirectory() as tmp:
            diag = app_diag.Diagnostics()
            diag.record_stage("IPC", "FAILED", reason_code="engine_error",
                              error=MARKERS[1], traceback=MARKERS[2],
                              message=MARKERS[0],
                              nested={"deep": MARKERS[3]})
            diag.record({"event": "diag", "stage": "ASR", "status": "SUCCESS",
                         "text": MARKERS[5], "ru": MARKERS[7],
                         "device": "PRIVACY_MARKER_DEVICE_7f3a"})
            diag.record({"event": "diag", "stage": "MT_INFERENCE",
                         "status": "FAILED", "reason_code": "inference_error",
                         "message": [MARKERS[4]]})
            with mock.patch.object(app_diag.sp, "workspace", lambda: tmp), \
                    mock.patch.object(app_diag.branding,
                                      "APP_VERSION", "test"):
                path = os.path.join(tmp, "prod.zip")
                diag.build(path)
            self._assert_no_markers(path)
            with zipfile.ZipFile(path) as zf:
                report = json.loads(zf.read("report.json").decode("utf-8"))
            self.assertEqual(report["report_schema_version"], 2)
            self.assertIn(report["verdict"], ("PASS", "FAIL", "INCOMPLETE",
                                              "INDETERMINATE"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
