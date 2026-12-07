"""Component Lifecycle: сквозная интеграция оркестратора и Engine Runtime.

Один реальный файловый прогон на маленьких фейковых деревьях (настоящий
движок ~5 ГБ не участвует):

* DISCOVER → ... → COMMIT через ``UpdateOrchestrator(runtime_adapter=...)``;
* принудительный health-провал после активации → откат проверяется на диске;
* имитация краха между двумя rename-ами → ``recover()`` возвращает дерево,
  повторный вызов ничего не делает.

Файловые операции выполняют настоящие ``component_runtime``/``RuntimeUpdater``
и ``component_rollback``; mocks для файловых операций не используются.
"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLS = os.path.join(ROOT, "tools")
if TOOLS not in sys.path:
    sys.path.insert(0, TOOLS)

from component_contracts import ComponentManifest, ComponentStatus  # noqa: E402
from component_manager import ComponentManager  # noqa: E402
from component_orchestrator import UpdateOrchestrator  # noqa: E402
from component_runtime import (  # noqa: E402
    COMPONENT_ID,
    RuntimeComponentAdapter,
    RuntimeUpdater,
    build_manifest,
)
from update_journal import UpdateJournal  # noqa: E402

REQUIRED = (
    "python/python.exe",
    "Lib/site-packages/numpy/__init__.py",
)

BASE_FILES = {
    "python/python.exe": b"fake-python-exe",
    "python/python312.dll": b"fake-python-dll",
    "Lib/site-packages/torch/__init__.py": b"# torch",
    "Lib/site-packages/torch/version.py": b"__version__ = '1.0'",
    "Lib/site-packages/numpy/__init__.py": b"# numpy",
    "Lib/site-packages/transformers/__init__.py": b"# transformers",
}


def write_tree(root, files):
    for rel, payload in files.items():
        path = os.path.join(root, rel.replace("/", os.sep))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as fh:
            fh.write(payload)


def read_tree(root):
    out = {}
    for base, _dirs, names in os.walk(root):
        for name in names:
            full = os.path.join(base, name)
            rel = os.path.relpath(full, root).replace(os.sep, "/")
            with open(full, "rb") as fh:
                out[rel] = fh.read()
    return out


def work_parent():
    """B: для временных данных; на машине без B: остаётся системный temp."""
    for candidate in (os.environ.get("AURALOOM_TEST_TEMP"),
                      os.path.join("B:" + os.sep, "Auraloom-BuildWork", "tmp")):
        if candidate and os.path.isdir(candidate):
            return candidate
    return None


class SimulatedCrash(BaseException):
    """BaseException: транзакция не должна сама откатиться, это крах."""


class ComponentLifecycleIntegrationTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(
            prefix="auraloom-lifecycle-", dir=work_parent())
        self.addCleanup(self._tmp.cleanup)
        self.base = self._tmp.name
        self.runtime = os.path.join(self.base, "install", "engine")
        self.control = os.path.join(self.base, "install", ".runtime-tx")
        self.user_data = os.path.join(self.base, "userdata")
        self.components_root = os.path.join(self.base, "components")
        os.makedirs(self.user_data, exist_ok=True)
        write_tree(self.runtime, BASE_FILES)
        self.old_manifest = build_manifest(
            self.runtime, revision="1.0.0", critical_paths=REQUIRED)

        self.manager = ComponentManager(self.components_root)
        self.manager.register(
            ComponentManifest(
                component_id=COMPONENT_ID,
                name="Engine Runtime",
                version="1.0.0",
                build_id="base",
                api_contract=1,
                artifact_sha256=self.old_manifest.digest(),
            ),
            artifact_path=self.runtime,
            state=ComponentStatus.ACTIVE.value,
        )
        self.journal = UpdateJournal(os.path.join(self.base, "journal.jsonl"))
        self.faults = {"crash": False}

        def fault(point):
            if self.faults["crash"] and point == "after_old_moved":
                raise SimulatedCrash(point)

        self.updater = RuntimeUpdater(
            self.runtime, self.control,
            current_manifest=self.old_manifest,
            user_data_roots=[self.user_data],
            journal=self.journal,
            fault_hook=fault,
            rename_delay=0.01,
        )
        self.adapter = RuntimeComponentAdapter(self.updater)
        self.orchestrator = UpdateOrchestrator(
            manager=self.manager, journal=self.journal,
            runtime_adapter=self.adapter)

    # ------------------------------------------------------------ helpers
    def _candidate(self, name, changes=None, revision="2.0.0"):
        content = dict(BASE_FILES)
        content.update(changes or {})
        root = os.path.join(self.base, name)
        write_tree(root, content)
        manifest = build_manifest(
            root, revision=revision, critical_paths=REQUIRED)
        return root, manifest, content

    @staticmethod
    def _passing_health():
        return [(1, "fake", lambda ctx: ("PASS", "fake runtime health", {}))]

    def _update(self, candidate, manifest, **kwargs):
        stages = []
        kwargs.setdefault("health_checks", self._passing_health())
        result = self.orchestrator.update_component(
            COMPONENT_ID, manifest, candidate,
            progress_cb=lambda name, status="", **_: stages.append(
                (name, status)),
            **kwargs)
        return result, stages

    @staticmethod
    def _stage_names(result):
        return [stage["name"]
                for stage in result["transaction"].get("stages") or []]

    # --------------------------------------------------------------- test
    def test_full_cycle_then_failure_rollback_then_crash_recovery(self):
        # --- фаза 1: DISCOVER -> ... -> COMMIT ---------------------------
        candidate, manifest, expected = self._candidate(
            "candidate-v2",
            changes={"Lib/site-packages/torch/version.py": b"__version__ = '2.0'",
                     "Lib/site-packages/torch/extra.py": b"new module"})
        result, progress = self._update(candidate, manifest)
        self.assertTrue(result["ok"], result.get("error"))
        self.assertEqual(result["status"], "COMMITTED")
        self.assertEqual(result["runtime"]["status"], "COMMITTED")
        self.assertEqual(read_tree(self.runtime), expected)
        self.assertFalse(os.path.exists(self.runtime + ".previous"))
        names = self._stage_names(result)
        for needed in ("discover", "staging", "verify_manifest", "compatibility",
                       "prepare:marker", "activate:old_moved",
                       "activate:new_tree", "commit", "cleanup"):
            self.assertIn(needed, names, names)
        self.assertIn("discover", [name for name, _status in progress])
        record = self.manager.get(COMPONENT_ID)
        self.assertEqual((record.version, record.state),
                         ("2.0.0", ComponentStatus.ACTIVE.value))

        # --- фаза 2: принудительный провал -> откат на диске ------------
        committed = read_tree(self.runtime)
        candidate, manifest, _ = self._candidate(
            "candidate-v3",
            changes={"Lib/site-packages/torch/version.py": b"__version__ = '3.0'"},
            revision="3.0.0")
        result, _ = self._update(
            candidate, manifest,
            health_checks=[(1, "forced",
                            lambda ctx: ("FAIL", "forced failure", {}))])
        self.assertFalse(result["ok"])
        self.assertEqual(result["status"], "FAILED")
        self.assertTrue(result["rollback"]["ok"], result["rollback"])
        self.assertEqual(read_tree(self.runtime), committed)
        self.assertFalse(os.path.exists(self.runtime + ".previous"))
        self.assertEqual(self.manager.get(COMPONENT_ID).version, "2.0.0")

        # --- фаза 3: крах между rename-ами -> recover -------------------
        self.faults["crash"] = True
        candidate, manifest, _ = self._candidate(
            "candidate-v4",
            changes={"Lib/site-packages/torch/version.py": b"__version__ = '4.0'"},
            revision="4.0.0")
        with self.assertRaises(SimulatedCrash):
            self._update(candidate, manifest)
        self.assertFalse(os.path.isdir(self.runtime))
        self.assertTrue(os.path.isdir(self.runtime + ".previous"))
        first = self.adapter.recover()
        self.assertEqual(len(first["actions"]), 1, first)
        self.assertTrue(first["actions"][0]["ok"], first["actions"][0])
        self.assertEqual(read_tree(self.runtime), committed)
        self.assertFalse(os.path.exists(self.runtime + ".previous"))
        second = self.adapter.recover()
        self.assertEqual(second["actions"], [])
        self.assertEqual(read_tree(self.runtime), committed)


if __name__ == "__main__":
    unittest.main()
