"""Stage 6 manifest extension: platform/arch/channel/resources.

The Component Lifecycle already owns manifests and compatibility; these
tests prove the extended identity fields round-trip through the existing
registry and are validated by the existing CompatibilityValidator.
"""

from __future__ import annotations

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLS = os.path.join(ROOT, "tools")
if TOOLS not in sys.path:
    sys.path.insert(0, TOOLS)

from component_compatibility import CompatibilityValidator  # noqa: E402
from component_contracts import ComponentManifest  # noqa: E402


def _manifest(**kwargs) -> ComponentManifest:
    base = dict(
        component_id="engine.streaming", version="1.0.0",
        build_id="test", api_contract=1, artifact_sha256="a" * 64,
        metadata={"api_contract_version": "1.0.0"})
    base.update(kwargs)
    return ComponentManifest(**base)


class ExtendedManifestTest(unittest.TestCase):
    def test_defaults_are_backwards_compatible(self):
        manifest = _manifest()
        self.assertEqual(manifest.platform, "any")
        self.assertEqual(manifest.arch, "any")
        self.assertEqual(manifest.update_channel, "stable")
        self.assertEqual(manifest.resources, {})

    def test_roundtrip_keeps_extended_fields(self):
        manifest = _manifest(platform="win32", arch="x64",
                             update_channel="experimental",
                             resources={"ram_mb": 64})
        again = ComponentManifest.from_dict(manifest.to_dict())
        self.assertEqual(again.platform, "win32")
        self.assertEqual(again.arch, "x64")
        self.assertEqual(again.update_channel, "experimental")
        self.assertEqual(again.resources, {"ram_mb": 64})

    def test_platform_mismatch_is_reported(self):
        manifest = _manifest(platform="plan9")
        report = CompatibilityValidator().validate(manifest)
        self.assertFalse(report.ok)
        self.assertFalse(report.platform_ok)
        self.assertTrue(any("platform" in error for error in report.errors))

    def test_current_platform_passes(self):
        current = "win32" if sys.platform.startswith("win") else sys.platform
        manifest = _manifest(platform=current)
        report = CompatibilityValidator().validate(manifest)
        self.assertTrue(report.platform_ok, report.errors)


if __name__ == "__main__":
    unittest.main()
