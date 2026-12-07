"""RollbackManager: резервная копия активного компонента и откат.

Проверяется, что backup_active сохраняет манифест и точный набор файлов
артефакта, а restore возвращает версию/build/путь/checksum/состояние из
резервной копии, повторяем и не затрагивает другие компоненты.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLS = os.path.join(ROOT, "tools")
if TOOLS not in sys.path:
    sys.path.insert(0, TOOLS)

from component_contracts import ComponentManifest, ComponentStatus  # noqa: E402
from component_manager import ComponentManager  # noqa: E402
from component_rollback import RollbackManager  # noqa: E402


class RollbackManagerTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = os.path.join(self._tmp.name, "components")
        self.manager = ComponentManager(self.root)
        self.rollback = RollbackManager(self.manager)

    def tearDown(self):
        self._tmp.cleanup()

    def _write(self, root, rel, payload):
        path = os.path.join(root, rel.replace("/", os.sep))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as fh:
            fh.write(payload)
        return path

    def _tree(self, root):
        out = {}
        for base, _dirs, files in os.walk(root):
            for name in files:
                full = os.path.join(base, name)
                rel = os.path.relpath(full, root).replace(os.sep, "/")
                with open(full, "rb") as fh:
                    out[rel] = fh.read()
        return out

    def _register(self, component_id, version, artifact_path, checksum,
                  state=ComponentStatus.ACTIVE.value):
        manifest = ComponentManifest(
            component_id=component_id,
            version=version,
            build_id="build-" + version,
            api_contract=1,
            artifact_sha256=checksum,
        )
        return self.manager.register(manifest, artifact_path=artifact_path,
                                     state=state)

    def _artifact(self, name, files):
        root = os.path.join(self._tmp.name, "artifacts", name)
        for rel, payload in files.items():
            self._write(root, rel, payload)
        return root

    # --------------------------------------------------------------- backup
    def test_backup_active_captures_manifest_and_exact_files(self):
        artifact = self._artifact("v1", {
            "plugin.py": b"print('v1')\n",
            "data/weights.bin": b"\x00\x01\x02",
        })
        self._register("comp.a", "1.0.0", artifact, "sha-v1")
        backup_dir = os.path.join(self._tmp.name, "backup-a")
        backup = self.rollback.backup_active("comp.a", backup_dir)
        self.assertEqual(backup["component_id"], "comp.a")
        self.assertEqual(backup["version"], "1.0.0")
        self.assertEqual(backup["build_id"], "build-1.0.0")
        self.assertEqual(backup["artifact_path"], artifact)
        self.assertEqual(backup["checksum"], "sha-v1")
        self.assertEqual(backup["state"], ComponentStatus.ACTIVE.value)
        self.assertIn("backed_up_at", backup)
        with open(os.path.join(backup_dir, "active_backup.json"),
                  encoding="utf-8") as fh:
            self.assertEqual(json.load(fh), backup)
        self.assertEqual(self._tree(backup["backup_artifact_path"]),
                         self._tree(artifact))

    def test_backup_active_file_artifact(self):
        artifact = self._write(self._tmp.name, "weights.bin", b"weights")
        self._register("comp.file", "1.0.0", artifact, "sha")
        backup_dir = os.path.join(self._tmp.name, "backup-file")
        backup = self.rollback.backup_active("comp.file", backup_dir)
        with open(backup["backup_artifact_path"], "rb") as fh:
            self.assertEqual(fh.read(), b"weights")

    def test_backup_active_unknown_component_raises(self):
        with self.assertRaises(KeyError):
            self.rollback.backup_active(
                "absent", os.path.join(self._tmp.name, "backup"))

    def test_backup_without_existing_artifact_still_writes_manifest(self):
        self._register("comp.missing", "1.0.0",
                       os.path.join(self._tmp.name, "missing-dir"), "sha")
        backup_dir = os.path.join(self._tmp.name, "backup-missing")
        backup = self.rollback.backup_active("comp.missing", backup_dir)
        self.assertNotIn("backup_artifact_path", backup)
        self.assertTrue(os.path.isfile(
            os.path.join(backup_dir, "active_backup.json")))

    def test_backup_overwrite_removes_stale_files(self):
        artifact = self._artifact("v1", {"a.txt": b"one", "stale.txt": b"old"})
        self._register("comp.a", "1.0.0", artifact, "sha")
        backup_dir = os.path.join(self._tmp.name, "backup")
        self.rollback.backup_active("comp.a", backup_dir)
        os.remove(os.path.join(artifact, "stale.txt"))
        self._write(artifact, "a.txt", b"two")
        backup = self.rollback.backup_active("comp.a", backup_dir)
        tree = self._tree(backup["backup_artifact_path"])
        self.assertEqual(tree, self._tree(artifact))
        self.assertNotIn("stale.txt", tree)

    # -------------------------------------------------------------- restore
    def test_restore_previous_version_after_activation(self):
        artifact1 = self._artifact("v1", {"plugin.py": b"v1"})
        self._register("comp.a", "1.0.0", artifact1, "sha-v1")
        backup = self.rollback.backup_active(
            "comp.a", os.path.join(self._tmp.name, "backup-a"))
        artifact2 = self._artifact("v2", {"plugin.py": b"v2"})
        self.manager.activate("comp.a", "2.0.0", "build-2.0.0", artifact2,
                              "sha-v2")
        self.assertEqual(self.manager.get("comp.a").version, "2.0.0")
        restored = self.rollback.restore("comp.a", backup=backup)
        self.assertEqual(restored.component_id, "comp.a")
        self.assertEqual(restored.version, "1.0.0")
        self.assertEqual(restored.build_id, "build-1.0.0")
        self.assertEqual(restored.artifact_path, artifact1)
        self.assertEqual(restored.checksum, "sha-v1")
        self.assertEqual(restored.state, ComponentStatus.RESTORED.value)
        reloaded = ComponentManager(self.manager.root).get("comp.a")
        self.assertEqual(
            (reloaded.version, reloaded.artifact_path, reloaded.checksum,
             reloaded.state),
            ("1.0.0", artifact1, "sha-v1", ComponentStatus.RESTORED.value))
        self.assertEqual(self._tree(artifact1), {"plugin.py": b"v1"})

    def test_restore_from_backup_dir_and_repeated_rollback(self):
        artifact = self._artifact("v1", {"a.txt": b"v1"})
        self._register("comp.a", "1.0.0", artifact, "sha-v1")
        backup_dir = os.path.join(self._tmp.name, "backup-a")
        self.rollback.backup_active("comp.a", backup_dir)
        self.manager.activate("comp.a", "2.0.0", "build-2", artifact, "sha-v2")
        first = self.rollback.restore("comp.a", backup_dir=backup_dir)
        second = self.rollback.restore("comp.a", backup_dir=backup_dir)
        third = self.rollback.restore("comp.a", backup_dir=backup_dir)
        for record in (first, second, third):
            self.assertEqual(record.version, "1.0.0")
            self.assertEqual(record.artifact_path, artifact)
            self.assertEqual(record.checksum, "sha-v1")
            self.assertEqual(record.state, ComponentStatus.RESTORED.value)

    def test_rollback_one_component_leaves_others_untouched(self):
        artifact_a = self._artifact("a", {"a.txt": b"a1"})
        artifact_b = self._artifact("b", {"b.txt": b"b1"})
        self._register("comp.a", "1.0.0", artifact_a, "sha-a1")
        self._register("comp.b", "1.0.0", artifact_b, "sha-b1")
        backup_a = self.rollback.backup_active(
            "comp.a", os.path.join(self._tmp.name, "backup-a"))
        self.manager.activate("comp.a", "2.0.0", "build-2", artifact_a, "sha-a2")
        self.rollback.restore("comp.a", backup=backup_a)
        expected_b = ("1.0.0", artifact_b, "sha-b1",
                      ComponentStatus.ACTIVE.value)
        for manager in (self.manager, ComponentManager(self.manager.root)):
            record_b = manager.get("comp.b")
            self.assertEqual(
                (record_b.version, record_b.artifact_path, record_b.checksum,
                 record_b.state), expected_b)
            self.assertEqual(manager.get("comp.a").version, "1.0.0")

    def test_restore_copies_backup_tree_over_modified_artifact(self):
        artifact = self._artifact("v1", {
            "plugin.py": b"v1",
            "data/weights.bin": b"\x00\x01\x02",
        })
        self._register("comp.a", "1.0.0", artifact, "sha-v1")
        backup = self.rollback.backup_active(
            "comp.a", os.path.join(self._tmp.name, "backup-a"))
        # Неудачное обновление уже перезаписало активный артефакт.
        self._write(artifact, "plugin.py", b"v2-broken")
        os.remove(os.path.join(artifact, "data", "weights.bin"))
        self._write(artifact, "extra.txt", b"leftover")
        restored = self.rollback.restore("comp.a", backup=backup)
        self.assertEqual(self._tree(artifact), {
            "plugin.py": b"v1",
            "data/weights.bin": b"\x00\x01\x02",
        })
        verification = restored.metadata.get("restore_verification", {})
        self.assertTrue(verification.get("ok"), verification)
        self.assertEqual(verification.get("method"), "tree")

    def test_restore_verifies_sha256_of_file_artifact(self):
        payload = b"v1-bytes"
        artifact = self._write(self._tmp.name, "artifact/live.py", payload)
        digest = hashlib.sha256(payload).hexdigest()
        self._register("comp.file", "1.0.0", artifact, digest)
        backup = self.rollback.backup_active(
            "comp.file", os.path.join(self._tmp.name, "backup-file"))
        with open(artifact, "wb") as fh:
            fh.write(b"broken")
        restored = self.rollback.restore("comp.file", backup=backup)
        with open(artifact, "rb") as fh:
            self.assertEqual(fh.read(), payload)
        verification = restored.metadata["restore_verification"]
        self.assertEqual(verification["method"], "sha256")
        self.assertEqual(verification["sha256"], digest)

    def test_restore_fails_when_backup_artifact_is_gone(self):
        artifact = self._artifact("v1", {"a.txt": b"v1"})
        self._register("comp.a", "1.0.0", artifact, "sha-v1")
        backup = self.rollback.backup_active(
            "comp.a", os.path.join(self._tmp.name, "backup-a"))
        shutil.rmtree(backup["backup_artifact_path"])
        with self.assertRaises(RuntimeError) as ctx:
            self.rollback.restore("comp.a", backup=backup)
        self.assertIn("backup", str(ctx.exception))
        self.assertNotEqual(self.manager.get("comp.a").state,
                            ComponentStatus.RESTORED.value)

    def test_restore_requires_backup_source(self):
        self._register("comp.a", "1.0.0", "", "sha")
        with self.assertRaises(ValueError):
            self.rollback.restore("comp.a")

    def test_restore_unknown_component_raises(self):
        with self.assertRaises(KeyError):
            self.rollback.restore("absent", backup={"version": "1.0.0"})


if __name__ == "__main__":
    unittest.main()
