"""Регрессия health:import обновления MT.Marian: нужен engine_env.

Диагностические ZIP от 2026-12-07 содержали `health:import: FAIL` с
`ModuleNotFoundError: No module named 'numpy'` (сообщение 73 символа).
Пакеты движка (numpy/torch) лежат в `engine/Lib/site-packages` и попадают
в `PYTHONPATH` только через `studio_paths.engine_env()`; AppState запускал
`mt_marian_integration.py` движковым Python без этого окружения, поэтому
импорт компонента падал ещё до проверки самого артефакта.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for path in (os.path.join(ROOT, "app"), os.path.join(ROOT, "app", "qtapp"),
             os.path.join(ROOT, "tools")):
    if path not in sys.path:
        sys.path.insert(0, path)


class _ImmediateThread:
    """Поток, который выполняется сразу: результат детерминирован."""

    def __init__(self, target=None, daemon=None, **kwargs):
        self._target = target

    def start(self):
        self._target()


class ComponentUpdateEnvTests(unittest.TestCase):
    def setUp(self):
        try:
            import app_state
        except Exception as exc:  # noqa: BLE001
            self.skipTest(f"нет PySide6: {exc}")
        self.app_state = app_state
        self._tmp = tempfile.TemporaryDirectory()
        self._old = {k: os.environ.get(k) for k in ("LOCALAPPDATA", "APPDATA")}
        os.environ["LOCALAPPDATA"] = self._tmp.name
        os.environ["APPDATA"] = self._tmp.name
        os.environ["AURALOOM_SKIP_SETUP"] = "1"

    def tearDown(self):
        for key, value in self._old.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        os.environ.pop("AURALOOM_SKIP_SETUP", None)
        self._tmp.cleanup()

    def test_integration_subprocess_receives_engine_env(self):
        engine_env = {
            "PYTHONPATH": os.path.join(self._tmp.name, "engine-site-packages"),
            "AURALOOM_TEST": "1",
        }
        payload = {
            "component_id": "mt.marian",
            "mode": "success",
            "before": {},
            "candidate_version": "1.1.0",
            "result": {
                "ok": True,
                "status": "COMMITTED",
                "transaction": {"stages": []},
                "rollback": {},
            },
            "after": {},
            "post_rollback_checks": {},
        }
        captured: dict = {}

        def fake_run(cmd, **kwargs):
            captured["cmd"] = cmd
            captured.update(kwargs)
            return SimpleNamespace(
                stdout=json.dumps(payload), stderr="", returncode=0)

        state = self.app_state.AppState()
        self.addCleanup(state.shutdown)
        with mock.patch.object(self.app_state.sp, "engine_python",
                               return_value=sys.executable), \
                mock.patch.object(self.app_state.sp, "tool_path",
                                  return_value=__file__), \
                mock.patch.object(self.app_state.sp, "engine_env",
                                  return_value=engine_env), \
                mock.patch.object(subprocess, "run", side_effect=fake_run), \
                mock.patch.object(self.app_state.threading, "Thread",
                                  _ImmediateThread), \
                mock.patch("tempfile.mkdtemp", return_value=self._tmp.name):
            state.updateMtMarianComponent()

        self.assertEqual(captured.get("env"), engine_env,
                         "mt_marian_integration запущен без engine_env(): "
                         "health:import не увидит пакеты движка")


if __name__ == "__main__":
    unittest.main()
