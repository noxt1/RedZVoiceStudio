"""Stage 6.1 P0-2: the GUI component update must hit the INSTALLED registry.

Before the fix the GUI ran the integrator with a fresh
``%TEMP%\\auraloom-component-*`` root, so the success it displayed never
reached ``%LOCALAPPDATA%\\Auraloom\\components`` - and the engine's
``stream_component_loader`` (which reads that path) never saw the update.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = os.path.join(ROOT, "app")
QTAPP = os.path.join(APP, "qtapp")
TOOLS = os.path.join(ROOT, "tools")
for path in (APP, QTAPP, TOOLS):
    if path not in sys.path:
        sys.path.insert(0, path)

FAKE_OK = r'''
import json, os, sys
root = sys.argv[sys.argv.index("--component-root") + 1]
os.makedirs(root, exist_ok=True)
with open(os.path.join(root, "component_registry.json"), "w",
          encoding="utf-8") as fh:
    json.dump({"schema_version": 1, "components": {"engine.streaming": {
        "component_id": "engine.streaming", "version": "1.0.0",
        "state": "ACTIVE", "last_update": 1797000000}}}, fh)
print(json.dumps({"component_id": "engine.streaming", "mode": "update",
                  "candidate_version": "1.0.0",
                  "before": {"version": None},
                  "after": {"version": "1.0.0", "state": "ACTIVE"},
                  "result": {"ok": True, "status": "ACTIVE",
                             "transaction": {"stages": []}}}))
'''

FAKE_LIES = r'''
import json
print(json.dumps({"component_id": "engine.streaming", "mode": "update",
                  "candidate_version": "1.0.0", "before": {"version": None},
                  "after": {"version": "1.0.0", "state": "ACTIVE"},
                  "result": {"ok": True, "status": "ACTIVE",
                             "transaction": {"stages": []}}}))
'''


class ComponentRegistryTarget(unittest.TestCase):
    def setUp(self):
        try:
            import app_state
        except Exception as exc:  # noqa: BLE001
            self.skipTest(f"нет PySide6: {exc}")
        self.tmp = tempfile.TemporaryDirectory()
        self._old = {k: os.environ.get(k) for k in ("LOCALAPPDATA", "APPDATA")}
        os.environ["LOCALAPPDATA"] = self.tmp.name
        os.environ["APPDATA"] = self.tmp.name
        os.environ["AURALOOM_SKIP_SETUP"] = "1"
        self.state = app_state.AppState()
        self.addCleanup(self.state.shutdown)

    def tearDown(self):
        for key, value in self._old.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        os.environ.pop("AURALOOM_SKIP_SETUP", None)
        self.tmp.cleanup()

    def _run_fake(self, source: str) -> None:
        script = os.path.join(self.tmp.name, "fake_integration.py")
        with open(script, "w", encoding="utf-8") as fh:
            fh.write(source)
        with mock.patch("studio_paths.engine_python",
                        return_value=sys.executable), \
                mock.patch("studio_paths.tool_path",
                           return_value=script):
            self.state.updateStreamingEngineComponent()
            deadline = time.time() + 60
            while time.time() < deadline and self.state.componentRunning:
                time.sleep(0.05)

    def test_component_root_is_the_canonical_one(self):
        import component_contracts
        self.assertEqual(self.state._component_root(),
                         component_contracts.default_component_root())
        self.assertTrue(self.state._component_root().startswith(
            self.tmp.name))

    def test_success_is_persisted_in_the_installed_registry(self):
        self._run_fake(FAKE_OK)
        path = os.path.join(self.tmp.name, "Auraloom", "components",
                            "component_registry.json")
        self.assertTrue(os.path.isfile(path), "реестр обновлён не в постоянном месте")
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        rec = data["components"]["engine.streaming"]
        self.assertEqual(rec["version"], "1.0.0")
        self.assertEqual(rec["state"], "ACTIVE")
        self.assertIn("Успешно", self.state.componentStatus)
        # GUI показывает факт из реестра, а не только ответ процесса
        self.assertIn("1.0.0", self.state.componentSummary)

    def test_success_is_not_shown_when_registry_did_not_change(self):
        self._run_fake(FAKE_LIES)
        self.assertIn("Не подтверждено", self.state.componentStatus)
        self.assertNotIn("Успешно", self.state.componentStatus)


if __name__ == "__main__":
    unittest.main()
