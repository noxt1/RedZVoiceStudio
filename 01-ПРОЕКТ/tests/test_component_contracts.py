"""Контракты Component Lifecycle: манифест, запись, версии и SHA-256.

Тесты фиксируют поведение, на которое опираются manager, rollback и
compatibility: обязательные и необязательные поля манифеста, нормализацию
состояния, диапазоны версий, безопасные id и полный SHA-256 файла (а не
только первый блок).
"""

from __future__ import annotations

import hashlib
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
    COMPONENT_STATUS_VALUES,
    HEALTH_STATUSES,
    ComponentManifest,
    ComponentRecord,
    ComponentStatus,
    HealthStatus,
    UpdateTransaction,
    default_component_root,
    safe_component_id,
    sha256_file,
    version_in_range,
    version_tuple,
)


def _manifest(**overrides):
    data = dict(
        component_id="mt.marian",
        name="Marian MT",
        version="1.2.3",
        build_id="2026-12-07.1",
        api_contract=2,
        artifact_sha256="a" * 64,
    )
    data.update(overrides)
    return ComponentManifest(**data)


class ContractsTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self._tmp.cleanup()

    def _write(self, name, payload):
        path = os.path.join(self._tmp.name, name)
        with open(path, "wb") as fh:
            fh.write(payload)
        return path

    # ------------------------------------------------------------- manifest
    def test_valid_manifest_has_no_validation_errors(self):
        self.assertEqual(_manifest().validate(), [])

    def test_required_manifest_fields_are_reported(self):
        cases = [
            ({"component_id": ""}, "component_id is required"),
            ({"version": ""}, "version is required"),
            ({"build_id": ""}, "build_id is required"),
            ({"artifact_sha256": ""}, "artifact_sha256 is required"),
            ({"api_contract": 0}, "api_contract must be a positive integer"),
            ({"api_contract": "2"}, "api_contract must be a positive integer"),
        ]
        for overrides, expected in cases:
            with self.subTest(overrides=overrides):
                self.assertIn(expected, _manifest(**overrides).validate())

    def test_artifact_checksum_required_but_artifact_path_optional(self):
        self.assertEqual(_manifest(artifact_path="").validate(), [])
        self.assertIn("artifact_sha256 is required",
                      _manifest(artifact_sha256="").validate())

    def test_artifact_sha256_must_be_64_hex_characters(self):
        bad_values = ["sha-v1", "a" * 63, "a" * 65, "g" * 64, "a" * 63 + "!"]
        for value in bad_values:
            with self.subTest(value=value):
                self.assertIn(
                    "artifact_sha256 must be 64 hex characters",
                    _manifest(artifact_sha256=value).validate())
        self.assertEqual(_manifest(artifact_sha256="A" * 64).validate(), [])

    def test_optional_fields_have_defaults_and_defaults_still_fail_validation(self):
        manifest = ComponentManifest(component_id="only.id")
        self.assertEqual(manifest.version, "0.0.0")
        self.assertEqual(manifest.name, "")
        self.assertEqual(manifest.api_contract, 1)
        self.assertEqual(manifest.dependencies, {})
        self.assertEqual(manifest.required_components, {})
        self.assertEqual(manifest.metadata, {})
        errors = manifest.validate()
        self.assertIn("build_id is required", errors)
        self.assertIn("artifact_sha256 is required", errors)

    def test_manifest_roundtrip_and_unknown_fields(self):
        manifest = _manifest(
            dependencies={"numpy": ">=1.0"},
            required_components={"core": "any"},
            model_compat=["mt"],
            metadata={"nested": {"k": [1, 2]}},
        )
        self.assertEqual(ComponentManifest.from_dict(manifest.to_dict()), manifest)
        parsed = ComponentManifest.from_dict(
            {"component_id": "x", "unknown_field": 1, "api_contract": 3})
        self.assertEqual(parsed.component_id, "x")
        self.assertFalse(hasattr(parsed, "unknown_field"))

    def test_legacy_aliases_deps_and_requires(self):
        parsed = ComponentManifest.from_dict(
            {"component_id": "x", "deps": {"a": "1"}, "requires": {"b": "2"}})
        self.assertEqual(parsed.dependencies, {"a": "1"})
        self.assertEqual(parsed.required_components, {"b": "2"})
        canonical = ComponentManifest.from_dict(
            {"component_id": "x", "dependencies": {"a": "1"}, "deps": {"b": "2"}})
        self.assertEqual(canonical.dependencies, {"a": "1"})

    def test_incomplete_and_corrupted_manifest_inputs(self):
        with self.assertRaises(TypeError):
            ComponentManifest.from_dict(None)
        with self.assertRaises(TypeError):
            ComponentManifest.from_dict({})
        with self.assertRaises(ValueError):
            ComponentManifest.from_dict("not-a-mapping")
        corrupted = ComponentManifest.from_dict(
            {"component_id": None, "version": None,
             "dependencies": [], "required_components": "core"})
        errors = corrupted.validate()
        self.assertIn("component_id is required", errors)
        self.assertIn("version is required", errors)
        self.assertIn("dependencies must be an object", errors)
        self.assertIn("required_components must be an object", errors)

    # --------------------------------------------------------- ids/versions
    def test_component_ids_are_sanitized_without_path_separators(self):
        self.assertEqual(safe_component_id("mt.marian"), "mt.marian")
        self.assertEqual(safe_component_id("vendor/sub\\comp 1"), "vendor_sub_comp_1")
        self.assertEqual(safe_component_id("../../etc"), "etc")
        self.assertEqual(safe_component_id(""), "component")
        self.assertEqual(safe_component_id("..."), "component")
        for raw in ("a/b", "a\\b", "C:\\Windows\\system32"):
            sanitized = safe_component_id(raw)
            self.assertNotIn("/", sanitized)
            self.assertNotIn("\\", sanitized)

    def test_version_tuple(self):
        self.assertEqual(version_tuple("1.2.3"), (1, 2, 3))
        self.assertEqual(version_tuple("1.2"), (1, 2, 0))
        self.assertEqual(version_tuple("v1.2.3"), (1, 2, 3))
        self.assertEqual(version_tuple(""), (0, 0, 0))
        self.assertEqual(version_tuple("2.0.1-beta"), (2, 0, 1, 0))
        self.assertEqual(version_tuple("1.2.3.4.5"), (1, 2, 3, 4))

    def test_version_in_range(self):
        accepted = [
            ("1.5.0", "any"), ("1.5.0", "*"), ("1.5.0", ""),
            ("1.5.0", ">=1.0,<2.0"), ("1.5.0", "1.0.0..2.0.0"),
            ("1.2.3", "==1.2.3"), ("1.2.4", "!=1.2.3"),
            ("2.0.0", "2.0.0"), ("5.0.0", "1.0.0..*"),
        ]
        for version, spec in accepted:
            with self.subTest(version=version, spec=spec):
                self.assertTrue(version_in_range(version, spec))
        rejected = [
            ("2.0.0", ">=1.0,<2.0"), ("0.9.0", ">=1.0"),
            ("1.5.0", ">1.5.0"), ("1.5.0", "<=1.4.9"),
            ("1.2.3", "!=1.2.3"), ("3.0.0", "1.0.0..2.0.0"),
        ]
        for version, spec in rejected:
            with self.subTest(version=version, spec=spec):
                self.assertFalse(version_in_range(version, spec))

    # ------------------------------------------------- record/tx/enums
    def test_record_state_normalization_and_helpers(self):
        unknown = ComponentRecord.from_dict({"component_id": "c", "state": "BOGUS"})
        self.assertEqual(unknown.state, ComponentStatus.AVAILABLE.value)
        active = ComponentRecord.from_dict({"component_id": "c", "state": "ACTIVE"})
        self.assertTrue(active.is_active())
        self.assertFalse(active.is_failed())
        failed = ComponentRecord.from_dict(
            {"component_id": "c", "state": ComponentStatus.FAILED.value})
        self.assertTrue(failed.is_failed())

    def test_record_unknown_fields_dropped_and_component_id_required(self):
        record = ComponentRecord.from_dict({"component_id": "c", "nope": 1})
        self.assertFalse(hasattr(record, "nope"))
        with self.assertRaises(TypeError):
            ComponentRecord.from_dict({"version": "1.0.0"})

    def test_transaction_stages_are_recorded_in_order(self):
        tx = UpdateTransaction(transaction_id="t1", component_id="c1")
        tx.add_stage("integrity", "PASS", detail="sha ok", elapsed_s=0.123456,
                     sha256="abc")
        tx.add_stage("activation", "PASS")
        self.assertEqual([s["name"] for s in tx.stages], ["integrity", "activation"])
        stage = tx.stages[0]
        self.assertEqual(stage["status"], "PASS")
        self.assertEqual(stage["detail"], "sha ok")
        self.assertEqual(stage["elapsed_s"], 0.123)
        self.assertEqual(stage["sha256"], "abc")
        self.assertIsInstance(stage["timestamp"], float)
        payload = tx.to_dict()
        self.assertEqual(payload["transaction_id"], "t1")
        self.assertEqual(len(payload["stages"]), 2)

    def test_status_enums_match_value_tuples(self):
        self.assertEqual([s.value for s in ComponentStatus],
                         list(COMPONENT_STATUS_VALUES))
        self.assertEqual([s.value for s in HealthStatus], list(HEALTH_STATUSES))

    # ------------------------------------------------------------- sha256
    def test_sha256_is_full_digest_over_all_blocks(self):
        payload = b"A" * (1024 * 1024) + b"B" * 4096
        path = self._write("artifact.bin", payload)
        digest = sha256_file(path)
        self.assertEqual(digest, hashlib.sha256(payload).hexdigest())
        self.assertRegex(digest, r"^[0-9a-f]{64}$")
        first_block = hashlib.sha256(payload[:1024 * 1024]).hexdigest()
        self.assertNotEqual(digest, first_block,
                            "SHA-256 посчитан только по первому блоку")

    def test_sha256_detects_changed_content(self):
        path = self._write("artifact.bin", b"original")
        before = sha256_file(path)
        with open(path, "wb") as fh:
            fh.write(b"original!")
        self.assertNotEqual(before, sha256_file(path))

    def test_sha256_missing_file_raises(self):
        with self.assertRaises(FileNotFoundError):
            sha256_file(os.path.join(self._tmp.name, "missing.bin"))

    def test_sha256_ignores_extra_files_next_to_artifact(self):
        path = self._write("artifact.bin", b"artifact")
        digest = sha256_file(path)
        self._write("extra.bin", b"unrelated")
        self.assertEqual(sha256_file(path), digest)
        with self.assertRaises(OSError):
            sha256_file(self._tmp.name)

    def test_default_component_root_uses_localappdata(self):
        with mock.patch.dict(os.environ, {"LOCALAPPDATA": self._tmp.name}):
            root = default_component_root()
        self.assertEqual(root, os.path.join(self._tmp.name, "Auraloom", "components"))


if __name__ == "__main__":
    unittest.main()
