"""ComponentManager: реестр компонентов, состояния и атомарная запись.

Проверяется реальное поведение реестра: регистрация манифеста/записи/словаря,
повторная регистрация, set_state/update_check/activate/restore_previous,
снимок, переживание повреждённого JSON и атомарность сохранения (сбой записи
не должен портить уже лежащий на диске реестр).
"""

from __future__ import annotations

import glob
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLS = os.path.join(ROOT, "tools")
if TOOLS not in sys.path:
    sys.path.insert(0, TOOLS)

from component_contracts import (  # noqa: E402
    ComponentManifest,
    ComponentRecord,
    ComponentStatus,
)
from component_manager import ComponentManager  # noqa: E402


class ComponentManagerTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = os.path.join(self._tmp.name, "components")
        self.manager = ComponentManager(self.root)
        self.registry = os.path.join(self.root, "component_registry.json")

    def tearDown(self):
        self._tmp.cleanup()

    def _manifest(self, component_id="mt.marian", version="1.0.0", **overrides):
        data = dict(
            component_id=component_id,
            name="Marian MT",
            version=version,
            build_id="build-" + version,
            api_contract=1,
            artifact_sha256="sha-" + version,
        )
        data.update(overrides)
        return ComponentManifest(**data)

    def _registry_json(self):
        with open(self.registry, encoding="utf-8") as fh:
            return json.load(fh)

    # ---------------------------------------------------------- registration
    def test_register_from_manifest_maps_fields_and_persists(self):
        manifest = self._manifest(
            version="1.2.0", build_id="b1", api_contract=3,
            dependencies={"dep": ">=1"}, required_components={"core": "any"},
            compatible_host=">=1.0", compatible_engine="<9",
            python_requires=">=3.10", model_compat=["m1"],
            related_components=["r"], health_profile="mt")
        record = self.manager.register(manifest, artifact_path="C:/artifact")
        self.assertEqual(record.component_id, "mt.marian")
        self.assertEqual(record.version, "1.2.0")
        self.assertEqual(record.build_id, "b1")
        self.assertEqual(record.api_contract, 3)
        self.assertEqual(record.checksum, manifest.artifact_sha256)
        self.assertEqual(record.artifact_path, "C:/artifact")
        self.assertEqual(record.state, ComponentStatus.AVAILABLE.value)
        self.assertEqual(record.dependencies, {"dep": ">=1"})
        self.assertEqual(record.required_components, {"core": "any"})
        self.assertEqual(record.host_range, ">=1.0")
        self.assertEqual(record.engine_range, "<9")
        self.assertEqual(record.python_range, ">=3.10")
        self.assertEqual(record.model_compat, ["m1"])
        self.assertEqual(record.related_components, ["r"])
        self.assertEqual(record.health_profile, "mt")
        self.assertTrue(os.path.isfile(self.registry))

    def test_register_accepts_record_and_dict_payloads(self):
        record = ComponentRecord(component_id="rec.comp", version="2.0.0")
        got = self.manager.register(
            record, state=ComponentStatus.READY.value, artifact_path="C:/r")
        self.assertEqual(
            (got.component_id, got.version, got.state, got.artifact_path),
            ("rec.comp", "2.0.0", ComponentStatus.READY.value, "C:/r"))
        from_dict = self.manager.register(
            {"component_id": "dict.comp", "version": "3.0.0"},
            state=ComponentStatus.ACTIVE.value)
        self.assertEqual(from_dict.component_id, "dict.comp")
        self.assertEqual(from_dict.state, ComponentStatus.ACTIVE.value)
        with self.assertRaises(TypeError):
            self.manager.register(42)

    def test_register_rejects_unknown_state(self):
        payloads = [self._manifest(), ComponentRecord(component_id="rec.comp"),
                    {"component_id": "dict.comp"}]
        for payload in payloads:
            with self.subTest(payload=type(payload).__name__):
                with self.assertRaises(ValueError):
                    self.manager.register(payload, state="NOT_A_STATE")
        self.assertEqual(self.manager.list_components(), [])
        self.assertFalse(os.path.exists(self.registry))

    def test_re_register_updates_manifest_but_keeps_active_state(self):
        self.manager.register(self._manifest(version="1.0.0"))
        self.manager.set_state("mt.marian", ComponentStatus.ACTIVE.value)
        updated = self.manager.register(
            self._manifest(version="1.1.0", build_id="b2"))
        self.assertEqual(updated.version, "1.1.0")
        self.assertEqual(updated.build_id, "b2")
        self.assertEqual(updated.state, ComponentStatus.ACTIVE.value)
        self.manager.register(ComponentRecord(component_id="mt.marian",
                                              version="9.9.9"))
        self.assertEqual(len(self.manager.list_components()), 1)
        self.assertEqual(self.manager.get("mt.marian").version, "9.9.9")

    def test_get_and_list_return_detached_copies(self):
        self.manager.register(self._manifest())
        got = self.manager.get("mt.marian")
        got.version = "mutated"
        self.assertEqual(self.manager.get("mt.marian").version, "1.0.0")
        listed = self.manager.list_components()
        self.assertEqual(len(listed), 1)
        listed[0].version = "mutated"
        self.assertEqual(self.manager.get("mt.marian").version, "1.0.0")
        self.assertIsNone(self.manager.get("absent"))

    # -------------------------------------------------------------- states
    def test_set_state_validates_and_persists_detail(self):
        self.manager.register(self._manifest())
        with self.assertRaises(ValueError):
            self.manager.set_state("mt.marian", "NOT_A_STATE")
        self.assertEqual(self.manager.get("mt.marian").state,
                         ComponentStatus.AVAILABLE.value)
        record = self.manager.set_state("mt.marian", ComponentStatus.FAILED.value,
                                        detail="boom")
        self.assertEqual(record.state, ComponentStatus.FAILED.value)
        self.assertEqual(record.metadata["last_state_detail"], "boom")
        self.assertGreater(record.last_update, 0)
        reloaded = ComponentManager(self.root).get("mt.marian")
        self.assertEqual(reloaded.state, ComponentStatus.FAILED.value)
        self.assertEqual(reloaded.metadata["last_state_detail"], "boom")
        with self.assertRaises(KeyError):
            self.manager.set_state("absent", ComponentStatus.READY.value)

    def test_update_check_stores_result(self):
        self.manager.register(self._manifest())
        result = {"update_available": True, "remote": "2.0.0"}
        record = self.manager.update_check("mt.marian", result)
        self.assertEqual(record.last_check, result)
        self.assertGreater(record.last_update, 0)
        self.assertEqual(ComponentManager(self.root).get("mt.marian").last_check,
                         result)
        self.assertEqual(self.manager.update_check("mt.marian", None).last_check, {})
        with self.assertRaises(KeyError):
            self.manager.update_check("absent", {})

    def test_activate_records_previous_and_restore_previous_returns_to_it(self):
        self.manager.register(self._manifest(version="1.0.0"),
                              artifact_path="C:/v1")
        active = self.manager.activate(
            "mt.marian", version="2.0.0", build_id="b2",
            artifact_path="C:/v2", checksum="c2")
        self.assertEqual(active.state, ComponentStatus.ACTIVE.value)
        self.assertEqual(active.previous_version, "1.0.0")
        self.assertEqual(active.previous_artifact_path, "C:/v1")
        self.assertEqual(active.previous_checksum, "sha-1.0.0")
        self.assertEqual(
            (active.version, active.build_id, active.artifact_path, active.checksum),
            ("2.0.0", "b2", "C:/v2", "c2"))
        restored = self.manager.restore_previous("mt.marian")
        self.assertEqual(
            (restored.version, restored.artifact_path, restored.checksum,
             restored.state),
            ("1.0.0", "C:/v1", "sha-1.0.0", ComponentStatus.RESTORED.value))
        self.assertEqual(ComponentManager(self.root).get("mt.marian").version,
                         "1.0.0")

    def test_activate_with_explicit_previous(self):
        self.manager.register(self._manifest())
        record = self.manager.activate(
            "mt.marian", "2.0.0", "b2", "C:/v2", "c2",
            previous={"version": "0.9.0", "artifact_path": "C:/v09",
                      "checksum": "c09"})
        self.assertEqual(
            (record.previous_version, record.previous_artifact_path,
             record.previous_checksum),
            ("0.9.0", "C:/v09", "c09"))

    def test_activate_only_updates_registry_metadata(self):
        source = os.path.join(self._tmp.name, "v1", "plugin.py")
        os.makedirs(os.path.dirname(source))
        with open(source, "wb") as fh:
            fh.write(b"v1")
        self.manager.register(self._manifest(), artifact_path=source)
        target = os.path.join(self._tmp.name, "v2", "plugin.py")
        os.makedirs(os.path.dirname(target))
        with open(target, "wb") as fh:
            fh.write(b"v2")
        record = self.manager.activate("mt.marian", "2.0.0", "b2", target, "c2")
        self.assertEqual(record.artifact_path, target)
        for path, payload in ((source, b"v1"), (target, b"v2")):
            with open(path, "rb") as fh:
                self.assertEqual(fh.read(), payload)

    def test_activate_and_restore_previous_edge_cases(self):
        self.manager.register(self._manifest(component_id="fresh.comp"))
        with self.assertRaises(RuntimeError):
            self.manager.restore_previous("fresh.comp")
        with self.assertRaises(KeyError):
            self.manager.activate("absent", "1.0.0", "b", "p", "s")

    def test_mark_failed_sets_failure_and_activation_clears_it(self):
        self.manager.register(self._manifest())
        failed = self.manager.mark_failed(
            "mt.marian", {"stage": "health", "message": "x"})
        self.assertEqual(failed.state, ComponentStatus.FAILED.value)
        self.assertEqual(failed.failure["stage"], "health")
        active = self.manager.activate("mt.marian", "1.1.0", "b", "p", "sum")
        self.assertEqual(active.failure, {})
        self.assertEqual(active.state, ComponentStatus.ACTIVE.value)

    def test_snapshot_is_independent_and_complete(self):
        self.manager.register(self._manifest())
        snapshot = self.manager.snapshot()
        self.assertIn("updated_at", snapshot)
        self.assertIn("mt.marian", snapshot["components"])
        snapshot["components"]["mt.marian"]["version"] = "mutated"
        self.assertEqual(self.manager.get("mt.marian").version, "1.0.0")

    # --------------------------------------------------------- persistence
    def test_registry_json_shape_and_atomic_save(self):
        self.manager.register(self._manifest())
        data = self._registry_json()
        self.assertEqual(data["schema_version"], 1)
        self.assertIn("updated_at", data)
        self.assertIn("mt.marian", data["components"])
        self.assertFalse(os.path.exists(self.registry + ".tmp"))
        with mock.patch("component_manager.json.dump",
                        side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                self.manager.register(self._manifest(version="2.0.0"))
        self.assertEqual(
            self._registry_json()["components"]["mt.marian"]["version"], "1.0.0")
        self.assertEqual(ComponentManager(self.root).get("mt.marian").version,
                         "1.0.0")
        with mock.patch("component_manager.os.replace",
                        side_effect=OSError("replace failed")):
            with self.assertRaises(OSError):
                self.manager.register(self._manifest(version="3.0.0"))
        self.assertEqual(
            self._registry_json()["components"]["mt.marian"]["version"], "1.0.0")

    def test_corrupt_registry_json_is_treated_as_empty_and_recovers(self):
        for payload in ("{not json", "[]", '"text"', "null", "123"):
            with self.subTest(payload=payload):
                with open(self.registry, "w", encoding="utf-8") as fh:
                    fh.write(payload)
                self.assertEqual(ComponentManager(self.root).list_components(), [])
        with open(self.registry, "w", encoding="utf-8") as fh:
            fh.write("{not json")
        manager = ComponentManager(self.root)
        manager.register(self._manifest())
        self.assertIn("mt.marian", self._registry_json()["components"])

    def test_non_dict_registry_entries_are_skipped(self):
        payload = {"components": {
            "good": {"component_id": "good", "version": "1.0.0"},
            "bad-string": "nope",
            "bad-list": [1, 2],
            "bad-null": None,
        }}
        with open(self.registry, "w", encoding="utf-8") as fh:
            json.dump(payload, fh)
        manager = ComponentManager(self.root)
        self.assertEqual([r.component_id for r in manager.list_components()],
                         ["good"])

    def test_malformed_registry_shapes_are_quarantined_and_recovered(self):
        for payload in ({"components": []}, {"components": "nope"},
                        {"components": 42}):
            with self.subTest(payload=payload):
                if os.path.exists(self.registry):
                    os.remove(self.registry)
                for stale in glob.glob(self.registry + ".corrupt-*"):
                    os.remove(stale)
                with open(self.registry, "w", encoding="utf-8") as fh:
                    json.dump(payload, fh)
                manager = ComponentManager(self.root)
                self.assertEqual(manager.list_components(), [])
                self.assertTrue(manager.load_error)
                quarantined = glob.glob(self.registry + ".corrupt-*")
                self.assertEqual(len(quarantined), 1)
                manager.register(self._manifest())
                self.assertIn("mt.marian", self._registry_json()["components"])

    def test_registry_entry_without_component_id_is_skipped(self):
        payload = {"components": {
            "good": {"component_id": "good", "version": "1.0.0"},
            "no-id": {"version": "1.0.0"},
            "bad-id": {"component_id": "", "version": "1.0.0"},
            "null": None,
        }}
        with open(self.registry, "w", encoding="utf-8") as fh:
            json.dump(payload, fh)
        manager = ComponentManager(self.root)
        self.assertEqual([r.component_id for r in manager.list_components()],
                         ["good"])
        self.assertIn("no-id", manager.load_error)

    def test_component_dir_uses_sanitized_ids(self):
        self.assertEqual(self.manager.component_dir("mt.marian", "1.0.0"),
                         os.path.join(self.root, "mt.marian", "1.0.0"))
        ensured = self.manager.ensure_component_dir("mt marian/x", "2.0")
        self.assertTrue(os.path.isdir(ensured))
        self.assertEqual(ensured, os.path.join(self.root, "mt_marian_x", "2.0"))


if __name__ == "__main__":
    unittest.main()
