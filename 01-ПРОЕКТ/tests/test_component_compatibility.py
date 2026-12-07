"""CompatibilityValidator: версии host/engine/python, required components и
контракт API-совместимости.

Контракт описан в docstring component_compatibility.py: provided interface —
``api_contract`` (легаси int = MAJOR.0.0) или ``metadata.api_contract_version``
(semver), required interface — ``metadata.required_api_contracts[dep_id]``.
Неизвестная версия контракта и отсутствие required-поля дают отказ (fail
closed), а не «совместимо по умолчанию».
"""

from __future__ import annotations

import os
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLS = os.path.join(ROOT, "tools")
if TOOLS not in sys.path:
    sys.path.insert(0, TOOLS)

from component_compatibility import CompatibilityValidator  # noqa: E402
from component_contracts import ComponentManifest, ComponentRecord  # noqa: E402


def _manifest(**overrides):
    data = dict(
        component_id="candidate",
        version="1.0.0",
        build_id="build-1",
        api_contract=1,
        artifact_sha256="a" * 64,
    )
    data.update(overrides)
    return ComponentManifest(**data)


def _record(**overrides):
    data = dict(component_id="core", version="1.0.0", api_contract=1)
    data.update(overrides)
    return ComponentRecord(**data)


class CompatibilityTests(unittest.TestCase):
    def setUp(self):
        self.validator = CompatibilityValidator()

    def test_compatible_manifest_passes_all_checks(self):
        report = self.validator.validate(
            _manifest(), host_version="1.0.0", engine_version="1.0.0",
            python_version="3.11.0")
        self.assertTrue(report.ok)
        self.assertEqual(report.component_id, "candidate")
        for flag in ("host_ok", "engine_ok", "python_ok", "dependencies_ok",
                     "required_components_ok", "api_contract_ok"):
            self.assertTrue(getattr(report, flag), flag)
        self.assertEqual(report.errors, [])
        self.assertIn("compatibility checks passed", report.details)

    def test_host_engine_and_python_mismatches_are_reported(self):
        manifest = _manifest(
            compatible_host=">=2.0",
            compatible_engine="<1.0",
            python_requires=">=3.12",
        )
        report = self.validator.validate(
            manifest, host_version="1.0.0", engine_version="1.0.0",
            python_version="3.11.0")
        self.assertFalse(report.ok)
        self.assertFalse(report.host_ok)
        self.assertFalse(report.engine_ok)
        self.assertFalse(report.python_ok)
        self.assertEqual(len(report.errors), 3)
        joined = " ".join(report.errors)
        self.assertIn("host version 1.0.0 is outside >=2.0", joined)
        self.assertIn("engine version 1.0.0 is outside <1.0", joined)
        self.assertIn("python version 3.11.0 is outside >=3.12", joined)
        self.assertNotIn("compatibility checks passed", report.details)

    def test_python_version_defaults_to_interpreter(self):
        manifest = _manifest(python_requires=">=3.0")
        with mock.patch.object(sys, "version_info", (3, 11, 4)):
            self.assertTrue(self.validator.validate(manifest).python_ok)
        with mock.patch.object(sys, "version_info", (2, 7, 18)):
            self.assertFalse(self.validator.validate(manifest).python_ok)

    def test_missing_required_component_fails(self):
        report = self.validator.validate(
            _manifest(required_components={"core": ">=1.0"},
                      metadata={"required_api_contracts": {"core": ">=1.0"}}),
            installed={})
        self.assertFalse(report.ok)
        self.assertFalse(report.required_components_ok)
        self.assertIn("required component core is not installed",
                      report.errors)

    def test_required_component_version_out_of_range_fails(self):
        installed = {"core": _record(version="0.9.0")}
        report = self.validator.validate(
            _manifest(required_components={"core": ">=1.0"},
                      metadata={"required_api_contracts": {"core": ">=1.0"}}),
            installed=installed)
        self.assertFalse(report.ok)
        self.assertFalse(report.required_components_ok)
        self.assertTrue(any("core 0.9.0 is outside >=1.0" in error
                            for error in report.errors))

    def test_satisfied_required_component_passes(self):
        installed = {"core": _record(version="1.2.0", api_contract=1)}
        report = self.validator.validate(
            _manifest(required_components={"core": ">=1.0"},
                      metadata={"required_api_contracts": {"core": ">=1.0"}}),
            installed=installed)
        self.assertTrue(report.ok)
        self.assertTrue(report.required_components_ok)

    def test_api_contract_mismatch_is_reported(self):
        installed = {"core": _record(version="1.0.0", api_contract=1)}
        report = self.validator.validate(
            _manifest(required_components={"core": ">=1.0"},
                      metadata={"required_api_contracts": {"core": ">=2.0"}}),
            installed=installed)
        self.assertFalse(report.ok)
        self.assertFalse(report.api_contract_ok)
        self.assertTrue(any("API contract mismatch" in error
                            for error in report.errors))

    def test_dependencies_are_reported_as_details_only(self):
        report = self.validator.validate(
            _manifest(dependencies={"numpy": ">=1.0", "torch": "any"}))
        self.assertTrue(report.ok)
        self.assertIn("dependency numpy: >=1.0", report.details)
        self.assertIn("dependency torch: any", report.details)
        self.assertTrue(report.dependencies_ok)

    def test_common_dependency_groups(self):
        manifests = [
            _manifest(component_id="a", dependencies={"shared": "1",
                                                      "only-a": "1"}),
            _manifest(component_id="b", dependencies={"shared": "2"}),
            _manifest(component_id="c", dependencies={"only-c": "1"}),
        ]
        self.assertEqual(self.validator.common_dependency_groups(manifests),
                         {"shared": ["a", "b"]})
        self.assertEqual(self.validator.common_dependency_groups([]), {})

    def test_report_serializes(self):
        payload = self.validator.validate(_manifest()).to_dict()
        self.assertEqual(payload["component_id"], "candidate")
        self.assertTrue(payload["ok"])
        self.assertIsInstance(payload["details"], list)


class ApiContractContractTests(unittest.TestCase):
    """Явный контракт required API: semver, диапазоны, fail closed."""

    def setUp(self):
        self.validator = CompatibilityValidator()

    def _validate(self, manifest, installed=None):
        return self.validator.validate(manifest, installed=installed or {})

    def test_required_contract_range_accepts_compatible_dependency(self):
        installed = {"core": _record(version="1.2.0", api_contract=2)}
        report = self._validate(
            _manifest(required_components={"core": ">=1.0"},
                      metadata={"required_api_contracts": {"core": ">=2.0,<3.0"}}),
            installed)
        self.assertTrue(report.ok)
        self.assertTrue(report.api_contract_ok)
        self.assertIn("candidate API contract: 1.0.0", report.details)

    def test_required_contract_range_rejects_incompatible_dependency(self):
        installed = {"core": _record(version="1.2.0", api_contract=1)}
        report = self._validate(
            _manifest(required_components={"core": ">=1.0"},
                      metadata={"required_api_contracts": {"core": ">=2.0"}}),
            installed)
        self.assertFalse(report.ok)
        self.assertFalse(report.api_contract_ok)
        self.assertIn(
            "API contract mismatch: core provides 1.0.0, candidate requires >=2.0",
            report.errors)

    def test_missing_required_api_contract_field_is_controlled_incompatibility(self):
        installed = {"core": _record()}
        report = self._validate(
            _manifest(required_components={"core": ">=1.0"}), installed)
        self.assertFalse(report.ok)
        self.assertFalse(report.api_contract_ok)
        self.assertTrue(any(
            "required_api_contracts[core] is required" in error
            for error in report.errors))

    def test_empty_required_api_contract_is_not_treated_as_any(self):
        installed = {"core": _record()}
        report = self._validate(
            _manifest(required_components={"core": ">=1.0"},
                      metadata={"required_api_contracts": {"core": ""}}),
            installed)
        self.assertFalse(report.ok)
        self.assertFalse(report.api_contract_ok)
        self.assertTrue(any("is not a valid version range" in error
                            for error in report.errors))

    def test_unknown_installed_contract_version_fails_closed(self):
        cases = [
            _record(api_contract=0),
            _record(api_contract=None),
            _record(api_contract=True),
            _record(compatibility={"api_contract_version": "not-semver"}),
            _record(compatibility={"api_contract_version": "1.0"}),
            _record(compatibility={"api_contract_version": ""}),
        ]
        for record in cases:
            with self.subTest(record=record):
                report = self._validate(
                    _manifest(required_components={"core": ">=1.0"},
                              metadata={"required_api_contracts": {"core": ">=1.0"}}),
                    {"core": record})
                self.assertFalse(report.ok)
                self.assertFalse(report.api_contract_ok)
                self.assertNotIn("compatibility checks passed", report.details)

    def test_invalid_contract_range_never_false_compatible(self):
        # "banana" version_in_range разбирает как 0.0.0 и он мог бы ложно
        # совпасть с контрактом 0.0.0; грамматика диапазона это отвергает.
        installed = {"core": _record(
            compatibility={"api_contract_version": "0.0.0"})}
        report = self._validate(
            _manifest(required_components={"core": ">=1.0"},
                      metadata={"required_api_contracts": {"core": "banana"}}),
            installed)
        self.assertFalse(report.ok)
        self.assertFalse(report.api_contract_ok)
        self.assertTrue(any("is not a valid version range" in error
                            for error in report.errors))

    def test_metadata_contract_version_must_match_legacy_major(self):
        report = self._validate(
            _manifest(api_contract=1,
                      metadata={"api_contract_version": "2.0.0"}))
        self.assertFalse(report.ok)
        self.assertFalse(report.api_contract_ok)
        self.assertTrue(any("contradicts" in error for error in report.errors))

    def test_explicit_semver_contract_is_used_from_record_compatibility(self):
        installed = {"core": _record(
            api_contract=1,
            compatibility={"api_contract_version": "1.4.2"})}
        report = self._validate(
            _manifest(required_components={"core": ">=1.0"},
                      metadata={"required_api_contracts": {"core": ">=1.4,<2.0"}}),
            installed)
        self.assertTrue(report.ok)

    def test_legacy_integer_contract_is_major_migration(self):
        installed = {"core": _record(api_contract=2)}
        compatible = self._validate(
            _manifest(required_components={"core": ">=1.0"},
                      metadata={"required_api_contracts": {"core": ">=2.0,<3.0"}}),
            installed)
        incompatible = self._validate(
            _manifest(required_components={"core": ">=1.0"},
                      metadata={"required_api_contracts": {"core": ">=1.0,<2.0"}}),
            installed)
        self.assertTrue(compatible.ok)
        self.assertFalse(incompatible.ok)
        self.assertFalse(incompatible.api_contract_ok)

    def test_contract_declared_for_non_required_component_is_rejected(self):
        report = self._validate(
            _manifest(metadata={"required_api_contracts": {"ghost": ">=1.0"}}))
        self.assertFalse(report.ok)
        self.assertFalse(report.api_contract_ok)
        self.assertTrue(any("ghost" in error for error in report.errors))

    def test_validator_is_pure_and_rejects_before_activation(self):
        manifest = _manifest(
            required_components={"core": ">=1.0"},
            metadata={"required_api_contracts": {"core": ">=2.0"}})
        installed = {"core": _record(state="ACTIVE")}
        manifest_before = manifest.to_dict()
        installed_before = {key: value.to_dict()
                            for key, value in installed.items()}
        report = self.validator.validate(manifest, installed=installed)
        self.assertFalse(report.ok)
        self.assertEqual(manifest.to_dict(), manifest_before)
        self.assertEqual({key: value.to_dict()
                          for key, value in installed.items()},
                         installed_before)
        self.assertEqual(installed["core"].state, "ACTIVE")


if __name__ == "__main__":
    unittest.main()
