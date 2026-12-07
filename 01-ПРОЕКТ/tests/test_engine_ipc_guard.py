"""Главный IPC-цикл движка переживает валидный JSON, который не объект.

Дефект: `json.loads` был обёрнут в try, а `msg.get("cmd")` — нет. Строка
`null`, `[]` или `42` валидна как JSON, но роняла main() с AttributeError,
и движок молча умирал.
"""

from __future__ import annotations

import io
import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
sys.path.insert(0, os.path.join(ROOT, "app"))

import live_translate  # noqa: E402


class IpcGuardCase(unittest.TestCase):
    def test_non_object_json_does_not_kill_loop(self):
        events: list[dict] = []
        stdin = io.StringIO('null\n[]\n42\n{"cmd": "ping", "id": 7}\n')
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(live_translate, "Engine",
                                   return_value=mock.MagicMock()), \
                 mock.patch.object(live_translate, "emit", events.append), \
                 mock.patch.object(live_translate,
                                   "cleanup_stale_download_temps"), \
                 mock.patch.object(sys, "stdin", stdin), \
                 mock.patch.dict(os.environ, {"AURALOOM_LOG_DIR": tmp}):
                live_translate.main()
        self.assertTrue(any(e.get("event") == "pong" for e in events),
                        "цикл не дошёл до следующей команды")
        errors = [e for e in events if e.get("event") == "error"]
        self.assertEqual(len(errors), 3, errors)


if __name__ == "__main__":
    unittest.main()
