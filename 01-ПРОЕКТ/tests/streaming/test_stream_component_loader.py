"""ONEDIR regression: the bundled Streaming Engine must not expose the
application root on sys.path.

The app ONEDIR root holds Python extension modules built for the *app*
interpreter (python314). The engine runs another interpreter (3.12); if the
loader inserts the bundle root, `import _socket` resolves to the app's pyd and
the engine dies with "Module use of python314.dll conflicts".
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest

TESTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJECT = os.path.dirname(TESTS)
for _path in (PROJECT, os.path.join(PROJECT, "tools")):
    if _path not in sys.path:
        sys.path.insert(0, _path)

import stream_component_loader  # noqa: E402


class BundledFallbackTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = self._tmp.name
        self.saved_path = list(sys.path)
        self.saved_file = stream_component_loader.__file__
        # A bundle root that also contains a foreign-version extension.
        self.tools = os.path.join(self.root, "tools")
        os.makedirs(self.tools)
        open(os.path.join(self.root, "_socket.pyd"), "wb").close()
        stream_component_loader.__file__ = os.path.join(
            self.tools, "stream_component_loader.py")

    def tearDown(self) -> None:
        stream_component_loader.__file__ = self.saved_file
        sys.path[:] = self.saved_path
        self._tmp.cleanup()

    def _package(self, *parts: str) -> None:
        path = os.path.join(self.root, *parts, "auraloom_stream")
        os.makedirs(path)
        with open(os.path.join(path, "__init__.py"), "w",
                  encoding="utf-8") as fh:
            fh.write("__version__ = 'test'\n")

    def _components(self) -> str:
        return os.path.join(self.root, "components")

    def test_stream_pkg_is_preferred_over_bundle_root(self):
        self._package("stream_pkg")
        result = stream_component_loader.activate_stream_component(
            self._components())
        self.assertTrue(result["activated"])
        self.assertEqual(result["source"], "bundled")
        self.assertEqual(sys.path[0], os.path.join(self.root, "stream_pkg"))
        self.assertNotIn(self.root, sys.path)

    def test_dev_layout_root_still_works(self):
        self._package()
        result = stream_component_loader.activate_stream_component(
            self._components())
        self.assertTrue(result["activated"])
        self.assertEqual(result["source"], "bundled")
        self.assertEqual(sys.path[0], self.root)

    def test_active_component_has_priority(self):
        self._package("stream_pkg")
        artifact = os.path.join(self.root, "candidates",
                                "auraloom_stream-9.9.9.zip")
        os.makedirs(os.path.dirname(artifact))
        import zipfile
        with zipfile.ZipFile(artifact, "w") as zf:
            zf.writestr("auraloom_stream/__init__.py", "")
        components = self._components()
        os.makedirs(components)
        with open(os.path.join(components, "component_registry.json"), "w",
                  encoding="utf-8") as fh:
            json.dump({"components": {"engine.streaming": {
                "state": "ACTIVE", "artifact_path": artifact}}}, fh)
        result = stream_component_loader.activate_stream_component(components)
        self.assertEqual(result["source"], "component")
        self.assertEqual(sys.path[0], artifact)

    def test_missing_package_activates_nothing(self):
        result = stream_component_loader.activate_stream_component(
            self._components())
        self.assertFalse(result["activated"])
        self.assertEqual(result["source"], "")


if __name__ == "__main__":
    unittest.main()
