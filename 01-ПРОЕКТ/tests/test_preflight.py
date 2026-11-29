"""Preflight (spec 007): только чтение состояния, без падений на оба раскладки.

Проверяются решения, а не окружение машины: итоговый статус, поиск Python в
переносимом движке и в venv, запись в workspace и поведение без движка.
"""
from __future__ import annotations

import importlib.util
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if os.path.join(ROOT, "app") not in sys.path:
    sys.path.insert(0, os.path.join(ROOT, "app"))


def _load_preflight():
    """`import preflight` в discovery может попасть на `tools/preflight.py`,
    поэтому грузим именно `app/preflight.py` под уникальным именем."""
    path = os.path.join(ROOT, "app", "preflight.py")
    spec = importlib.util.spec_from_file_location("auraloom_preflight_t", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


preflight = _load_preflight()


class WorstStatusTest(unittest.TestCase):
    def test_fail_dominates(self) -> None:
        self.assertEqual(preflight.worst(
            [{"status": "PASS"}, {"status": "WARN"}, {"status": "FAIL"}]),
            "FAIL")

    def test_warn_beats_pass(self) -> None:
        self.assertEqual(preflight.worst(
            [{"status": "PASS"}, {"status": "WARN"}]), "WARN")

    def test_all_pass(self) -> None:
        self.assertEqual(preflight.worst(
            [{"status": "PASS"}, {"status": "SKIP"}]), "PASS")


class EnginePythonTest(unittest.TestCase):
    def test_portable_layout(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            exe = os.path.join(tmp, "python", "python.exe")
            os.makedirs(os.path.dirname(exe))
            open(exe, "w").close()
            with patch.object(preflight.sp, "engine_dir", return_value=tmp):
                self.assertEqual(preflight.engine_python(), exe)

    def test_venv_layout(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            exe = os.path.join(tmp, "Scripts", "python.exe")
            os.makedirs(os.path.dirname(exe))
            open(exe, "w").close()
            with patch.object(preflight.sp, "engine_dir", return_value=tmp):
                self.assertEqual(preflight.engine_python(), exe)

    def test_missing_engine(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(preflight.sp, "engine_dir", return_value=tmp):
                self.assertEqual(preflight.engine_python(), "")


class WorkspaceTest(unittest.TestCase):
    def test_writable_workspace_is_pass(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(preflight.sp, "workspace", return_value=tmp):
                result = preflight._workspace()
            self.assertEqual(result["status"], "PASS")
            self.assertEqual(os.listdir(tmp), [])

    def test_unwritable_workspace_is_fail(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bad = os.path.join(tmp, "file")
            open(bad, "w").close()
            with patch.object(preflight.sp, "workspace",
                              return_value=os.path.join(bad, "ws")):
                self.assertEqual(preflight._workspace()["status"], "FAIL")


class RunChecksTest(unittest.TestCase):
    def test_no_engine_skips_torch(self) -> None:
        results = preflight.run_checks(with_engine=False)
        names = [r["check"] for r in results]
        self.assertNotIn("torch", names)
        self.assertIn("workspace", names)
        self.assertIn("disk", names)

    def test_every_result_has_state(self) -> None:
        for item in preflight.run_checks(with_engine=False):
            self.assertIn(item["status"], ("PASS", "WARN", "FAIL", "SKIP"))
            self.assertTrue(item["check"])
            self.assertTrue(item["detail"])


if __name__ == "__main__":
    unittest.main()
