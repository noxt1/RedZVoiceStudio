"""Manifest identity: versioned module contract, no second component system."""

from __future__ import annotations

import os
import sys
import unittest

TESTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJECT = os.path.dirname(TESTS)
for _path in (PROJECT, os.path.join(PROJECT, "tools")):
    if _path not in sys.path:
        sys.path.insert(0, _path)

from auraloom_stream import manifest as stream_manifest  # noqa: E402
from component_contracts import ComponentManifest  # noqa: E402


class ManifestTest(unittest.TestCase):
    def test_manifest_has_the_required_identity_fields(self):
        data = stream_manifest.manifest()
        for key in ("component_id", "component_version",
                    "component_api_version", "supported_core", "dependencies",
                    "platform", "arch", "required_runtime", "checksum",
                    "update_channel", "resources"):
            self.assertIn(key, data, f"manifest is missing {key}")
        self.assertEqual(data["component_id"], "engine.streaming")
        self.assertEqual(data["platform"], "win32")
        self.assertEqual(data["arch"], "x64")
        self.assertEqual(data["checksum"], stream_manifest.module_digest())
        self.assertIn("vram_source", data["resources"])

    def test_digest_is_deterministic_and_content_addressed(self):
        first = stream_manifest.module_digest()
        second = stream_manifest.module_digest()
        self.assertEqual(first, second)
        self.assertEqual(len(first), 64)

    def test_component_manifest_roundtrip_uses_existing_schema(self):
        sha = "a" * 64
        payload = stream_manifest.to_component_manifest(
            artifact_sha256=sha, build_id="test-build")
        component = ComponentManifest.from_dict(payload)
        self.assertEqual(component.component_id, "engine.streaming")
        self.assertEqual(component.artifact_sha256, sha)
        self.assertEqual(component.metadata["api_contract_version"], "1.0.0")
        self.assertEqual(component.metadata["required_api_contracts"],
                         {"engine.runtime": ">=1.0.0"})
        self.assertEqual(component.validate(), [])
        # Round-trip keeps the extended identity fields.
        again = ComponentManifest.from_dict(component.to_dict())
        self.assertEqual(again.platform, "win32")
        self.assertEqual(again.arch, "x64")
        self.assertEqual(again.update_channel, "experimental")


if __name__ == "__main__":
    unittest.main()
