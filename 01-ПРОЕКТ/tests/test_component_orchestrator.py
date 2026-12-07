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
import types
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
from update_journal import UpdateJournal  # noqa: E402


class _Token:
    """Минимальный токен отмены: тот же контракт, что у installer."""

    def __init__(self):
        self.cancelled = False


class _RuntimeManifest:
    def __init__(self, revision, digest):
        self.revision = revision
        self.files = {"a": "b"}
        self._digest = digest

    def digest(self):
        return self._digest


class _RuntimeUpdater:
    def __init__(self, manifest):
        self.current_manifest = manifest
        self.runtime_root = ""


class _RuntimeAdapter:
    component_id = "engine.runtime"

    def __init__(self, manifest, disk_ok=True):
        self.updater = _RuntimeUpdater(manifest)
        self.disk_ok = disk_ok
        self.calls = []

    def verify(self, manifest):
        return types.SimpleNamespace(ok=self.disk_ok)

    def apply(self, *args, **kwargs):
        self.calls.append((args, kwargs))
        return {"ok": True, "status": "COMMITTED"}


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

    # -------------------------------------------------------- idempotent apply
    def _journaled_orchestrator(self):
        journal = UpdateJournal(os.path.join(self._tmp.name, "journal.jsonl"))
        return UpdateOrchestrator(manager=self.manager, journal=journal), journal

    def test_repeated_apply_of_the_same_candidate_is_already_applied_noop(self):
        self._register_base()
        candidate, manifest = self._candidate()
        orchestrator, journal = self._journaled_orchestrator()

        first = orchestrator.update_component("mt.marian", manifest, candidate)
        self.assertTrue(first["ok"], first.get("error"))
        record_before = self.manager.get("mt.marian").to_dict()
        tx_root = os.path.join(self.root, "transactions")
        transactions_before = sorted(os.listdir(tx_root))
        commits_before = [e for e in journal.read() if e["event"] == "committed"]
        self.assertEqual(len(commits_before), 1)

        second = orchestrator.update_component("mt.marian", manifest, candidate)

        self.assertTrue(second["ok"], second.get("error"))
        self.assertEqual(second["status"], "ALREADY_APPLIED")
        self.assertTrue(second["already_applied"])
        self.assertEqual(second["version"], "2.0.0")
        commits_after = [e for e in journal.read() if e["event"] == "committed"]
        self.assertEqual(len(commits_after), 1,
                         "a repeated apply must not create a second commit")
        self.assertEqual(self.manager.get("mt.marian").to_dict(), record_before)
        self.assertEqual(sorted(os.listdir(tx_root)), transactions_before)

    def test_same_version_with_different_artifact_is_not_already_applied(self):
        self._register_base()
        candidate, manifest = self._candidate()
        self.assertTrue(self.orchestrator.update_component(
            "mt.marian", manifest, candidate)["ok"])

        changed = self._write("candidates/v2-fixed/live.py", b"candidate-v2-fixed")
        changed_manifest = ComponentManifest(
            component_id="mt.marian",
            name="MT Marian",
            version="2.0.0",
            build_id="candidate-fixed",
            api_contract=1,
            artifact_sha256=sha256_file(changed),
        )
        result = self.orchestrator.update_component(
            "mt.marian", changed_manifest, changed)

        self.assertTrue(result["ok"], result.get("error"))
        self.assertNotEqual(result["status"], "ALREADY_APPLIED")
        record = self.manager.get("mt.marian")
        self.assertEqual(record.checksum, sha256_file(changed))
        self.assertEqual(sha256_file(record.artifact_path), sha256_file(changed))

    def test_different_version_is_not_blocked_after_an_apply(self):
        self._register_base()
        candidate, manifest = self._candidate()
        self.assertTrue(self.orchestrator.update_component(
            "mt.marian", manifest, candidate)["ok"])

        next_candidate = self._write("candidates/v3/live.py", b"candidate-v3")
        next_manifest = ComponentManifest(
            component_id="mt.marian",
            name="MT Marian",
            version="3.0.0",
            build_id="candidate-v3",
            api_contract=1,
            artifact_sha256=sha256_file(next_candidate),
        )
        result = self.orchestrator.update_component(
            "mt.marian", next_manifest, next_candidate)

        self.assertTrue(result["ok"], result.get("error"))
        self.assertNotEqual(result["status"], "ALREADY_APPLIED")
        self.assertEqual(self.manager.get("mt.marian").version, "3.0.0")

    def test_active_file_that_differs_from_registry_is_not_already_applied(self):
        self._register_base()
        candidate, manifest = self._candidate()
        self.assertTrue(self.orchestrator.update_component(
            "mt.marian", manifest, candidate)["ok"])
        active = self.manager.get("mt.marian").artifact_path
        with open(active, "wb") as fh:
            fh.write(b"tampered-after-commit")

        result = self.orchestrator.update_component("mt.marian", manifest, candidate)

        self.assertTrue(result["ok"], result.get("error"))
        self.assertNotEqual(result["status"], "ALREADY_APPLIED")
        record = self.manager.get("mt.marian")
        self.assertEqual(sha256_file(record.artifact_path),
                         sha256_file(candidate))

    def test_repeated_runtime_apply_does_not_call_the_updater_again(self):
        adapter = _RuntimeAdapter(_RuntimeManifest("engine-n1", "digest-1"))
        orchestrator = UpdateOrchestrator(
            manager=self.manager, runtime_adapter=adapter)

        result = orchestrator.update_component(
            "engine.runtime", _RuntimeManifest("engine-n1", "digest-1"),
            "candidate")

        self.assertTrue(result["ok"], result.get("error"))
        self.assertEqual(result["status"], "ALREADY_APPLIED")
        self.assertTrue(result["already_applied"])
        self.assertEqual(adapter.calls, [])

    def test_runtime_noop_requires_matching_version_and_disk_state(self):
        adapter = _RuntimeAdapter(_RuntimeManifest("engine-n1", "digest-1"))
        orchestrator = UpdateOrchestrator(
            manager=self.manager, runtime_adapter=adapter)

        other = orchestrator.update_component(
            "engine.runtime", _RuntimeManifest("engine-n2", "digest-2"),
            "candidate")
        self.assertNotEqual(other["status"], "ALREADY_APPLIED")
        self.assertEqual(len(adapter.calls), 1)

        adapter.disk_ok = False
        adapter.calls.clear()
        damaged = orchestrator.update_component(
            "engine.runtime", _RuntimeManifest("engine-n1", "digest-1"),
            "candidate")
        self.assertNotEqual(damaged["status"], "ALREADY_APPLIED")
        self.assertEqual(len(adapter.calls), 1)

    # ------------------------------------------------------ pre-activation refusal
    def _register_dependency(self):
        artifact = self._write("active/app.py", b"app-v1")
        self.manager.register(
            ComponentManifest(
                component_id="platform.application",
                name="Auraloom",
                version="1.0.0",
                build_id="base",
                api_contract=1,
                artifact_sha256=sha256_file(artifact),
            ),
            artifact_path=artifact,
            state=ComponentStatus.ACTIVE.value,
        )

    def test_incompatible_api_contract_is_a_clean_refusal(self):
        self._register_base()
        self._register_dependency()
        candidate = self._write("candidates/incompatible/live.py", b"incompatible")
        manifest = ComponentManifest(
            component_id="mt.marian",
            name="MT Marian",
            version="9.0.0",
            build_id="incompatible",
            api_contract=1,
            required_components={"platform.application": ">=1.0.0"},
            metadata={"required_api_contracts": {
                "platform.application": ">=2.0.0"}},
            artifact_sha256=sha256_file(candidate),
        )
        orchestrator, journal = self._journaled_orchestrator()

        result = orchestrator.update_component("mt.marian", manifest, candidate)

        self.assertFalse(result["ok"])
        self.assertEqual(result["status"], "REFUSED")
        self.assertTrue(result["refused"])
        stages = self._stages(result)
        self.assertEqual(stages["compatibility"]["status"], "FAIL")
        self.assertNotIn("rollback", stages)
        record = self.manager.get("mt.marian")
        self.assertEqual(record.state, ComponentStatus.ACTIVE.value)
        self.assertEqual(record.version, "1.0.0")
        self.assertEqual(record.failure, {})
        self.assertEqual(sha256_file(self.base_artifact), self.base_sha)
        entry = journal.read()[-1]
        self.assertEqual(entry["event"], "refused")
        self.assertNotIn("rollback", [s["name"] for s in
                                      entry["transaction"]["stages"]])

    def test_integrity_refusal_is_a_first_class_result(self):
        self._register_base()
        candidate, _manifest = self._candidate()
        manifest = ComponentManifest(
            component_id="mt.marian",
            name="MT Marian",
            version="2.0.0",
            build_id="corrupt",
            api_contract=1,
            artifact_sha256="0" * 64,
        )
        orchestrator, journal = self._journaled_orchestrator()

        result = orchestrator.update_component("mt.marian", manifest, candidate)

        self.assertFalse(result["ok"])
        self.assertEqual(result["status"], "REFUSED")
        self.assertTrue(result["refused"])
        stages = self._stages(result)
        self.assertEqual(stages["integrity"]["status"], "FAIL")
        self.assertIn("integrity failed", result["error"])
        self.assertTrue(result["rollback"]["ok"], result["rollback"])
        self.assertEqual(sha256_file(self.base_artifact), self.base_sha)
        events = [entry["event"] for entry in journal.read()]
        self.assertIn("refused", events)
        self.assertEqual(events[-1], "failed")


if __name__ == "__main__":
    unittest.main()
