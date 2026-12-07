"""Настройки пишутся атомарно: сбой не оставляет пустой/битый файл.

Дефект: ui_settings.json перезаписывался на месте, и обрыв посреди записи
терял все настройки (загрузчик молча возвращал {}).
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for path in (os.path.join(ROOT, "app"), os.path.join(ROOT, "app", "qtapp")):
    if path not in sys.path:
        sys.path.insert(0, path)

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


class AtomicWriteCase(unittest.TestCase):
    def setUp(self):
        try:
            from app_state import AppState  # noqa: PLC0415
        except Exception as exc:  # noqa: BLE001
            self.skipTest(f"нет PySide6: {exc}")
        self.AppState = AppState
        self._tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self._tmp.name, "ui_settings.json")

    def tearDown(self):
        self._tmp.cleanup()

    def test_writes_valid_json(self):
        self.AppState._atomic_write_json(self.path, {"a": 1})
        with open(self.path, encoding="utf-8") as fh:
            self.assertEqual(json.load(fh), {"a": 1})

    def test_failed_write_keeps_previous_file(self):
        self.AppState._atomic_write_json(self.path, {"old": True})
        with mock.patch("json.dump", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                self.AppState._atomic_write_json(self.path, {"new": True})
        with open(self.path, encoding="utf-8") as fh:
            self.assertEqual(json.load(fh), {"old": True},
                             "старый файл настроек испорчен")


if __name__ == "__main__":
    unittest.main()
