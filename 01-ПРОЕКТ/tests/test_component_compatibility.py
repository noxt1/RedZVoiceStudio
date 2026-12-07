"""CompatibilityValidator: версии host/engine/python и required components.

Отдельно зафиксирован известный дефект: проверка api_contract
required-компонента отключена константой `_CHECK_REQUIRED_API_CONTRACT`
(решение и причина описаны в component_compatibility.py).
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
            _manifest(required_components={"core": ">=1.0"}), installed={})
        self.assertFalse(report.ok)
        self.assertFalse(report.required_components_ok)
        self.assertIn("required component core is not installed",
                      report.errors)

    def test_required_component_version_out_of_range_fails(self):
        installed = {"core": ComponentRecord(
            component_id="core", version="0.9.0", api_contract=1)}
        report = self.validator.validate(
            _manifest(required_components={"core": ">=1.0"}),
            installed=installed)
        self.assertFalse(report.ok)
        self.assertFalse(report.required_components_ok)
        self.assertTrue(any("core 0.9.0 is outside >=1.0" in error
                            for error in report.errors))

    def test_satisfied_required_component_passes(self):
        installed = {"core": ComponentRecord(
            component_id="core", version="1.2.0", api_contract=1)}
        report = self.validator.validate(
            _manifest(required_components={"core": ">=1.0"}),
            installed=installed)
        self.assertTrue(report.ok)
        self.assertTrue(report.required_components_ok)

    def test_api_contract_mismatch_is_currently_not_reported(self):
        """KNOWN DEFECT: `_CHECK_REQUIRED_API_CONTRACT = False`.

        Совместимость api_contract установленного required-компонента и
        кандидата не проверяется: равенство контрактов двух разных компонентов
        не является доказанным правилом, а required_components задаёт только
        диапазон версий. Когда появится required_api_contract и политика,
        проверку включат, и этот тест должен измениться: api_contract_ok
        станет False, а ok — False.
        """
        installed = {"core": ComponentRecord(
            component_id="core", version="1.0.0", api_contract=1)}
        report = self.validator.validate(
            _manifest(api_contract=2, required_components={"core": ">=1.0"}),
            installed=installed)
        self.assertTrue(report.ok,
                        "проверка api_contract отключена через `and False`")
        self.assertTrue(report.api_contract_ok)
        self.assertFalse(any("API contract mismatch" in error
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


if __name__ == "__main__":
    unittest.main()
