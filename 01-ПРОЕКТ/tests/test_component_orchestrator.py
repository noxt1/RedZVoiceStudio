"""UpdateOrchestrator: реальный откат и честный статус стадий.

Проверяется, что при провале обновления rollback действительно возвращает
файлы активного артефакта из резервной копии и что стадия rollback получает
PASS только после проверки восстановленного SHA-256. Если восстановить
нечего, откат обязан быть FAIL, а не «успешным» по одному реестру.
"""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLS = os.path.join(ROOT, "tools")
if TOOLS not in sys.path:
    sys.path.insert(0, TOOLS)

from component_contracts import (  # noqa: E402
    ComponentManifest,
    ComponentStatus,
    sha256_file,
)
from component_manager import ComponentManager  # noqa: E402
from component_orchestrator import UpdateOrchestrator  # noqa: E402


class _Token:
    """Минимальный токен отмены: тот же контракт, что у installer."""

    def __init__(self):
        self.cancelled = False


class UpdateOrchestratorTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = os.path.join(self._tmp.name, "components")
        self.manager = ComponentManager(self.root)
        self.orchestrator = UpdateOrchestrator(manager=self.manager)

    def tearDown(self):
        self._tmp.cleanup()

    def _write(self, rel, payload):
        path = os.path.join(self._tmp.name, rel.replace("/", os.sep))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as fh:
            fh.write(payload)
        return path

    def _register_base(self):
        self.base_artifact = self._write("active/live.py", b"base-v1")
        self.base_sha = sha256_file(self.base_artifact)
        self.manager.register(
            ComponentManifest(
                component_id="mt.marian",
                name="MT Marian",
                version="1.0.0",
                build_id="base",
                api_contract=1,
                artifact_sha256=self.base_sha,
            ),
            artifact_path=self.base_artifact,
            state=ComponentStatus.ACTIVE.value,
        )

    def _candidate(self):
        path = self._write("candidates/v2/live.py", b"candidate-v2")
        manifest = ComponentManifest(
            component_id="mt.marian",
            name="MT Marian",
            version="2.0.0",
            build_id="candidate",
            api_contract=1,
            artifact_sha256=sha256_file(path),
        )
        return path, manifest

    @staticmethod
    def _stages(result):
        return {stage["name"]: stage
                for stage in result["transaction"]["stages"]}

    def test_failed_health_restores_active_artifact_and_verified_rollback(self):
        self._register_base()
        candidate, manifest = self._candidate()

        def destructive_failing_check(context):
            # Провалившаяся проверка успела испортить активный артефакт.
            with open(self.base_artifact, "wb") as fh:
                fh.write(b"corrupted-by-failed-update")
            return "FAIL", "simulated failure after mutation", {}

        result = self.orchestrator.update_component(
            "mt.marian", manifest, candidate,
            health_checks=[(1, "destructive", destructive_failing_check)])

        self.assertFalse(result["ok"])
        self.assertTrue(result["rollback"]["ok"], result["rollback"])
        verification = result["rollback"]["verification"]
        self.assertEqual(verification["sha256"], self.base_sha)
        self.assertEqual(self._stages(result)["rollback"]["status"], "PASS")
        self.assertEqual(sha256_file(self.base_artifact), self.base_sha)
        record = self.manager.get("mt.marian")
        self.assertEqual(
            (record.version, record.checksum, record.state),
            ("1.0.0", self.base_sha, ComponentStatus.RESTORED.value))

    # ------------------------------------------------------------ activation
    def test_activation_without_actuator_is_reported_as_metadata_only(self):
        self._register_base()
        candidate, manifest = self._candidate()
        result = self.orchestrator.update_component(
            "mt.marian", manifest, candidate)
        self.assertTrue(result["ok"])
        activation = self._stages(result)["activation"]
        self.assertEqual(activation["status"], "METADATA_ONLY")
        self.assertIn("no files were swapped", activation["detail"])

    def test_activation_actuator_performs_file_swap(self):
        self._register_base()
        candidate, manifest = self._candidate()
        target = os.path.join(self._tmp.name, "installed", "live.py")
        calls = []

        def actuator(context):
            calls.append(context)
            os.makedirs(os.path.dirname(target), exist_ok=True)
            shutil.copy2(context["artifact_path"], target)
            return {"artifact_path": target}

        result = self.orchestrator.update_component(
            "mt.marian", manifest, candidate, activation_actuator=actuator)
        self.assertTrue(result["ok"], result.get("error"))
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0]["component_id"], "mt.marian")
        activation = self._stages(result)["activation"]
        self.assertEqual(activation["status"], "PASS")
        self.assertEqual(activation["artifact_path"], target)
        record = self.manager.get("mt.marian")
        self.assertEqual(record.artifact_path, target)
        self.assertEqual(record.checksum, sha256_file(target))
        self.assertEqual(sha256_file(target), sha256_file(candidate))

    def test_failing_activation_actuator_triggers_verified_rollback(self):
        self._register_base()
        candidate, manifest = self._candidate()

        result = self.orchestrator.update_component(
            "mt.marian", manifest, candidate,
            activation_actuator=lambda context: False)

        self.assertFalse(result["ok"])
        stages = self._stages(result)
        self.assertNotEqual(stages.get("activation", {}).get("status"), "PASS")
        self.assertTrue(result["rollback"]["ok"], result["rollback"])
        self.assertEqual(self.manager.get("mt.marian").version, "1.0.0")

    def test_actuator_returning_missing_path_is_not_reported_pass(self):
        self._register_base()
        candidate, manifest = self._candidate()
        missing = os.path.join(self._tmp.name, "not-there", "live.py")
        result = self.orchestrator.update_component(
            "mt.marian", manifest, candidate,
            activation_actuator=lambda context: missing)
        self.assertFalse(result["ok"])
        self.assertNotEqual(
            self._stages(result).get("activation", {}).get("status"), "PASS")
        self.assertTrue(result["rollback"]["ok"], result["rollback"])

    def test_progress_callback_receives_stages(self):
        self._register_base()
        candidate, manifest = self._candidate()
        seen = []
        result = self.orchestrator.update_component(
            "mt.marian", manifest, candidate,
            progress_cb=lambda name, status="": seen.append((name, status)))
        self.assertTrue(result["ok"], result.get("error"))
        names = [name for name, _status in seen]
        for needed in ("compatibility", "integrity", "process_restart",
                       "activation", "integration", "control_operation"):
            self.assertIn(needed, names)

    def test_cancel_before_start_changes_nothing(self):
        self._register_base()
        candidate, manifest = self._candidate()
        token = _Token()
        token.cancelled = True
        result = self.orchestrator.update_component(
            "mt.marian", manifest, candidate, cancel_token=token)
        self.assertFalse(result["ok"])
        self.assertEqual(result["status"], "CANCELLED")
        self.assertTrue(result["rollback"]["ok"])
        self.assertEqual(sha256_file(self.base_artifact), self.base_sha)
        self.assertEqual(self.manager.get("mt.marian").state,
                         ComponentStatus.ACTIVE.value)

    def test_cancel_before_activation_rolls_back_cleanly(self):
        self._register_base()
        candidate, manifest = self._candidate()
        token = _Token()

        def progress(name, status=""):
            if name == "process_restart":
                token.cancelled = True

        result = self.orchestrator.update_component(
            "mt.marian", manifest, candidate,
            progress_cb=progress, cancel_token=token)
        self.assertFalse(result["ok"])
        self.assertEqual(result["status"], "CANCELLED")
        self.assertTrue(result["rollback"]["ok"], result["rollback"])
        self.assertEqual(sha256_file(self.base_artifact), self.base_sha)
        self.assertNotEqual(
            self._stages(result).get("activation", {}).get("status"), "PASS")

    def test_rollback_is_not_reported_pass_when_nothing_can_be_restored(self):
        # Активного артефакта нет: backup не содержит файлов, восстановить
        # нечего, поэтому PASS был бы ложью.
        missing = os.path.join(self._tmp.name, "missing", "live.py")
        self.manager.register(
            ComponentManifest(
                component_id="mt.marian",
                version="1.0.0",
                build_id="base",
                api_contract=1,
                artifact_sha256="a" * 64,
            ),
            artifact_path=missing,
            state=ComponentStatus.ACTIVE.value,
        )
        candidate, manifest = self._candidate()
        result = self.orchestrator.update_component(
            "mt.marian", manifest, candidate,
            health_checks=[(1, "always_fail", lambda ctx: ("FAIL", "no", {}))])

        self.assertFalse(result["ok"])
        self.assertFalse(result["rollback"]["ok"], result["rollback"])
        self.assertEqual(self._stages(result)["rollback"]["status"], "FAIL")
        self.assertEqual(self.manager.get("mt.marian").state,
                         ComponentStatus.FAILED.value)


if __name__ == "__main__":
    unittest.main()
