"""Component runtime: full-manifest identification and transactional Engine update.

Covered here (small fake trees, no real 5 GB engine):

* identification uses the packaging_rules engine file set and every file's
  size/SHA-256 -- a missing package ``__init__.py`` is detected even while
  ``python.exe`` and ``torch/version.py`` still exist;
* missing / changed / extra files, allowed exceptions, manifest round-trip;
* a complete staged update cycle with rename-based activation and cleanup;
* wrong SHA, missing file and extra file abort before activation;
* an activation failure and a health failure both roll back and the old tree
  is verified byte-for-byte on disk;
* a simulated crash between the renames and COMMIT is recovered idempotently;
* a committed transaction is not touched by a second recovery run;
* user data (workspace/profile/HF cache) is never part of the runtime.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from dataclasses import replace

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLS = os.path.join(ROOT, "tools")
if TOOLS not in sys.path:
    sys.path.insert(0, TOOLS)

import packaging_rules  # noqa: E402
import model_paths  # noqa: E402

from component_runtime import (  # noqa: E402
    COMPONENT_ID,
    RuntimeComponentAdapter,
    RuntimeManifest,
    RuntimeUpdater,
    RuntimeUserDataError,
    assert_runtime_root_separate,
    build_manifest,
    default_user_data_roots,
    health_check_imports,
    health_check_ipc,
    normalize_relpath,
    same_volume,
    verify_manifest,
)

REQUIRED = (
    "python/python.exe",
    "Lib/site-packages/numpy/__init__.py",
)

BASE_FILES = {
    "python/python.exe": b"fake-python-exe",
    "python/python312.dll": b"fake-python-dll",
    "Lib/site-packages/torch/__init__.py": b"# torch",
    "Lib/site-packages/torch/version.py": b"__version__ = '0.0.0'",
    "Lib/site-packages/numpy/__init__.py": b"# numpy",
    "Lib/site-packages/faster_whisper/assets/silero_vad_v6.onnx": b"onnx",
    "Lib/site-packages/transformers/__init__.py": b"# transformers",
}


def write_tree(root, files):
    for rel, payload in files.items():
        path = os.path.join(root, rel.replace("/", os.sep))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as fh:
            fh.write(payload)


def read_tree(root):
    out = {}
    for base, _dirs, names in os.walk(root):
        for name in names:
            full = os.path.join(base, name)
            rel = os.path.relpath(full, root).replace(os.sep, "/")
            with open(full, "rb") as fh:
                out[rel] = fh.read()
    return out


class SimulatedCrash(BaseException):
    """BaseException so the transaction does not roll back: a real crash."""


class ComponentRuntimeTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.base = self._tmp.name
        self.runtime = os.path.join(self.base, "install", "engine")
        self.control = os.path.join(self.base, "install", ".auraloom-runtime-tx")
        self.user_data = os.path.join(self.base, "userdata")
        os.makedirs(self.user_data, exist_ok=True)
        write_tree(self.runtime, BASE_FILES)
        self.old_manifest = build_manifest(
            self.runtime, revision="1.0.0", critical_paths=REQUIRED)

    def tearDown(self):
        self._tmp.cleanup()

    # ------------------------------------------------------------ helpers
    def _candidate(self, changes=None, removals=(), name="candidate",
                   files=None):
        content = dict(BASE_FILES if files is None else files)
        content.update(changes or {})
        for rel in removals:
            content.pop(rel, None)
        root = os.path.join(self.base, name)
        write_tree(root, content)
        manifest = build_manifest(root, revision="2.0.0",
                                  critical_paths=REQUIRED)
        return root, manifest, content

    def _updater(self, **kwargs):
        kwargs.setdefault("current_manifest", self.old_manifest)
        kwargs.setdefault("user_data_roots", [self.user_data])
        kwargs.setdefault("rename_delay", 0.01)
        return RuntimeUpdater(self.runtime, self.control, **kwargs)

    def _marker(self, updater, transaction_id):
        path = os.path.join(updater.transactions_dir, transaction_id,
                            "marker.json")
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)

    # ------------------------------------------------------- identification
    def test_manifest_identifies_every_shipped_file_with_metadata(self):
        write_tree(self.runtime, {
            "__pycache__/junk.pyc": b"junk",
            "tests/test_engine.py": b"# test data",
        })
        manifest = build_manifest(self.runtime, revision="1.0.0",
                                  critical_paths=REQUIRED)
        self.assertEqual(set(manifest.files), set(BASE_FILES))
        self.assertNotIn("__pycache__/junk.pyc", manifest.files)
        self.assertNotIn("tests/test_engine.py", manifest.files)
        entry = manifest.files["Lib/site-packages/torch/__init__.py"]
        self.assertEqual(entry.component_id, COMPONENT_ID)
        self.assertEqual(entry.revision, "1.0.0")
        self.assertEqual(entry.criticality, "normal")
        self.assertEqual(entry.size, len(b"# torch"))
        self.assertEqual(len(entry.sha256), 64)
        self.assertEqual(
            manifest.files["python/python.exe"].criticality, "required")
        self.assertEqual(manifest.required_paths, sorted(REQUIRED))

    def test_missing_file_is_detected_even_if_python_and_torch_version_exist(self):
        manifest = build_manifest(self.runtime, critical_paths=REQUIRED)
        victim = "Lib/site-packages/numpy/__init__.py"
        os.remove(os.path.join(self.runtime, victim.replace("/", os.sep)))
        self.assertTrue(os.path.isfile(
            os.path.join(self.runtime, "python", "python.exe")))
        self.assertTrue(os.path.isfile(
            os.path.join(self.runtime, "Lib", "site-packages", "torch",
                         "version.py")))
        verification = verify_manifest(self.runtime, manifest)
        self.assertFalse(verification.ok)
        self.assertIn(victim, verification.missing)

    def test_changed_and_extra_files_are_detected(self):
        manifest = build_manifest(self.runtime, critical_paths=REQUIRED)
        changed = "Lib/site-packages/torch/version.py"
        with open(os.path.join(self.runtime, changed.replace("/", os.sep)),
                  "wb") as fh:
            fh.write(b"__version__ = '9.9.9'")
        write_tree(self.runtime, {"Lib/site-packages/rogue/__init__.py": b"x"})
        verification = verify_manifest(self.runtime, manifest)
        self.assertFalse(verification.ok)
        self.assertIn(changed, verification.changed)
        self.assertIn("Lib/site-packages/rogue/__init__.py",
                      verification.extra)
        allowed = verify_manifest(self.runtime, manifest, allow_extra=True)
        self.assertFalse(allowed.ok)  # changed file still fails
        self.assertIn(changed, allowed.changed)

    def test_allowed_exceptions_cover_missing_and_changed_files(self):
        rel = "Lib/site-packages/numpy/__init__.py"
        root, manifest, _content = self._candidate(
            name="optional", files={k: v for k, v in BASE_FILES.items()},
            changes={rel: b"# numpy optional build"})
        os.remove(os.path.join(root, rel.replace("/", os.sep)))
        verification = verify_manifest(root, manifest)
        self.assertFalse(verification.ok)
        self.assertIn(rel, verification.missing)

        manifest.allowed_exceptions = {rel: "optional platform build"}
        manifest.files[rel] = replace(manifest.files[rel],
                                     exception="optional platform build")
        verification = verify_manifest(root, manifest)
        self.assertTrue(verification.ok, verification.to_dict())
        self.assertIn(rel, verification.excepted_missing)

        write_tree(root, {rel: b"different content"})
        verification = verify_manifest(root, manifest)
        self.assertTrue(verification.ok)
        self.assertIn(rel, verification.excepted_changed)

    def test_manifest_roundtrip_keeps_digest(self):
        manifest = build_manifest(self.runtime, revision="1.0.0",
                                  critical_paths=REQUIRED)
        path = os.path.join(self.base, "manifest.json")
        manifest.save(path)
        loaded = RuntimeManifest.load(path)
        self.assertEqual(loaded.digest(), manifest.digest())
        self.assertEqual(loaded.files, manifest.files)
        self.assertEqual(loaded.total_size, manifest.total_size)

    def test_manifest_rejects_escaping_paths(self):
        with self.assertRaises(ValueError):
            normalize_relpath("../workspace/settings.json")
        with self.assertRaises(ValueError):
            normalize_relpath("C:/Users/x/model.bin")
        with self.assertRaises(ValueError):
            normalize_relpath("/absolute/path")
        with self.assertRaises(ValueError):
            RuntimeManifest.from_dict({
                "component_id": COMPONENT_ID,
                "files": [{"relpath": "../workspace/x", "size": 1,
                           "sha256": "0" * 64}],
            })

    # ---------------------------------------------------------- user data
    def test_user_data_roots_are_default_locations(self):
        app_data = os.path.join(self.base, "appdata")
        roots = default_user_data_roots(app_data)
        self.assertIn(os.path.join(app_data, "workspace"), roots)
        # Кэш моделей теперь один и резолвится model_paths (AURALOOM_MODEL_HOME
        # или стандартные HF-переменные), а не обязательно ~/.cache/huggingface.
        hub = os.path.normcase(os.path.abspath(model_paths.hf_hub_dir()))
        self.assertTrue(any(os.path.normcase(os.path.abspath(root)) == hub
                            for root in roots),
                        f"HF-кэш {hub} должен входить в user-data roots")
        assert_runtime_root_separate(self.runtime, [self.user_data])
        with self.assertRaises(RuntimeUserDataError):
            assert_runtime_root_separate(
                os.path.join(self.user_data, "engine"), [self.user_data])

    def test_runtime_with_link_into_user_data_is_rejected(self):
        link = os.path.join(self.runtime, "workspace_link")
        try:
            if os.name == "nt":
                subprocess.run(
                    ["cmd", "/c", "mklink", "/J", link, self.user_data],
                    check=True, capture_output=True)
            else:
                os.symlink(self.user_data, link)
        except (OSError, subprocess.CalledProcessError):
            self.skipTest("cannot create a link in this environment")
        try:
            with self.assertRaises(RuntimeUserDataError):
                build_manifest(self.runtime, critical_paths=REQUIRED)
        finally:
            if os.path.isdir(link) and not os.path.islink(link):
                os.rmdir(link)
            elif os.path.islink(link):
                os.unlink(link)

    # ------------------------------------------------------------- health
    def test_import_health_passes_without_writing_bytecode(self):
        root = os.path.join(self.base, "fake_runtime")
        site = os.path.join(root, "Lib", "site-packages")
        os.makedirs(site)
        with open(os.path.join(site, "runtime_fake_ok.py"), "w",
                  encoding="utf-8") as fh:
            fh.write("VALUE = 1\n")
        health = health_check_imports(root, modules=["runtime_fake_ok"],
                                      timeout_s=30)
        self.assertEqual(health.status, "PASS", health.detail)
        self.assertFalse(os.path.exists(os.path.join(site, "__pycache__")))

    def test_import_health_fails_for_missing_module(self):
        root = os.path.join(self.base, "fake_runtime")
        os.makedirs(os.path.join(root, "Lib", "site-packages"))
        health = health_check_imports(root, modules=["runtime_missing_xyz"],
                                      timeout_s=30)
        self.assertEqual(health.status, "FAIL")
        self.assertIn("runtime_missing_xyz", health.detail)

    def test_import_health_times_out(self):
        root = os.path.join(self.base, "fake_runtime")
        site = os.path.join(root, "Lib", "site-packages")
        os.makedirs(site)
        with open(os.path.join(site, "runtime_slow.py"), "w",
                  encoding="utf-8") as fh:
            fh.write("import time\ntime.sleep(10)\n")
        health = health_check_imports(root, modules=["runtime_slow"],
                                      timeout_s=1)
        self.assertEqual(health.status, "FAIL")
        self.assertIn("timed out", health.detail)

    def test_import_health_is_inconclusive_without_python_and_site_packages(self):
        empty = os.path.join(self.base, "empty_runtime")
        os.makedirs(empty)
        health = health_check_imports(empty, modules=["json"])
        self.assertEqual(health.status, "INCONCLUSIVE")

    def test_ipc_health_interface(self):
        self.assertEqual(health_check_ipc(lambda ctx: {"pong": True}).status,
                         "PASS")
        self.assertEqual(health_check_ipc(lambda ctx: None).status, "FAIL")
        self.assertEqual(health_check_ipc(lambda ctx: {"pong": False}).status,
                         "FAIL")

        def boom(_ctx):
            raise RuntimeError("transport closed")

        self.assertEqual(health_check_ipc(boom).status, "FAIL")
        started = time.time()
        result = health_check_ipc(lambda ctx: time.sleep(10), timeout_s=0.2)
        self.assertEqual(result.status, "FAIL")
        self.assertIn("timed out", result.detail)
        self.assertLess(time.time() - started, 5)

    def _passing_health(self):
        return [lambda ctx: ("PASS", "fake runtime health", {})]

    # -------------------------------------------------------- full cycle
    def test_full_update_cycle_commits_and_cleans_previous(self):
        changes = {"Lib/site-packages/torch/extra.py": b"new module",
                   "Lib/site-packages/torch/version.py": b"__version__='2.0'"}
        candidate, manifest, expected = self._candidate(changes=changes)
        updater = self._updater()
        result = updater.apply(candidate, manifest,
                               health_checks=self._passing_health())
        self.assertTrue(result.ok, result.error)
        self.assertEqual(result.status, "COMMITTED")
        self.assertEqual(read_tree(self.runtime), expected)
        self.assertFalse(os.path.exists(self.runtime + ".previous"))
        self.assertFalse(os.path.exists(candidate))  # moved, not copied
        marker = self._marker(updater, result.transaction_id)
        self.assertEqual(marker["state"], "CLEANED")
        stage_names = [stage["name"] for stage in result.stages]
        self.assertIn("verify_manifest", stage_names)
        self.assertIn("commit", stage_names)

    def test_wrong_sha_aborts_before_activation(self):
        candidate, manifest, _ = self._candidate()
        victim = os.path.join(candidate, "Lib", "site-packages", "torch",
                              "__init__.py")
        with open(victim, "wb") as fh:
            fh.write(b"tampered after manifest")
        updater = self._updater()
        result = updater.apply(candidate, manifest)
        self.assertFalse(result.ok)
        self.assertEqual(result.status, "ABORTED")
        self.assertEqual(read_tree(self.runtime), BASE_FILES)
        self.assertFalse(os.path.exists(self.runtime + ".previous"))
        self.assertEqual(self._marker(updater, result.transaction_id)["state"],
                         "ABORTED")

    def test_missing_file_aborts_before_activation(self):
        candidate, manifest, _ = self._candidate()
        os.remove(os.path.join(candidate, "Lib", "site-packages", "numpy",
                               "__init__.py"))
        result = self._updater().apply(candidate, manifest)
        self.assertFalse(result.ok)
        self.assertEqual(result.status, "ABORTED")
        self.assertEqual(read_tree(self.runtime), BASE_FILES)

    def test_extra_file_aborts_before_activation(self):
        candidate, manifest, _ = self._candidate()
        write_tree(candidate, {"Lib/site-packages/rogue/__init__.py": b"x"})
        result = self._updater().apply(candidate, manifest)
        self.assertFalse(result.ok)
        self.assertEqual(result.status, "ABORTED")
        self.assertEqual(read_tree(self.runtime), BASE_FILES)

    def test_activation_failure_rolls_back_verified_on_disk(self):
        candidate, manifest, _ = self._candidate()
        calls = []

        def fault(point):
            calls.append(point)
            if point == "after_old_moved":
                raise OSError("injected rename failure")

        updater = self._updater(fault_hook=fault)
        result = updater.apply(candidate, manifest)
        self.assertFalse(result.ok)
        self.assertEqual(result.status, "ROLLED_BACK", result.error)
        self.assertTrue(result.rollback_ok, result.rollback_detail)
        self.assertIn("after_old_moved", calls)
        self.assertEqual(read_tree(self.runtime), BASE_FILES)
        self.assertFalse(os.path.exists(self.runtime + ".previous"))
        self.assertEqual(
            [name for name in os.listdir(os.path.dirname(self.runtime))
             if ".failed-" in name], [])
        self.assertEqual(self._marker(updater, result.transaction_id)["state"],
                         "ROLLED_BACK")

    def test_health_failure_rolls_back_verified_on_disk(self):
        candidate, manifest, _ = self._candidate()
        updater = self._updater()
        result = updater.apply(
            candidate, manifest,
            health_checks=[lambda ctx: ("FAIL", "simulated health failure", {})])
        self.assertFalse(result.ok)
        self.assertEqual(result.status, "ROLLED_BACK")
        self.assertTrue(result.rollback_ok, result.rollback_detail)
        self.assertEqual(read_tree(self.runtime), BASE_FILES)
        self.assertFalse(os.path.exists(self.runtime + ".previous"))
        self.assertEqual(self._marker(updater, result.transaction_id)["state"],
                         "ROLLED_BACK")

    def test_first_install_health_failure_removes_new_tree(self):
        shutil_runtime = self.runtime
        # Use a separate empty runtime root: this is a first install.
        first = os.path.join(self.base, "first-install", "engine")
        candidate, manifest, _ = self._candidate()
        updater = RuntimeUpdater(first, os.path.join(self.base, "first-install",
                                                    ".tx"),
                                 user_data_roots=[self.user_data],
                                 rename_delay=0.01)
        result = updater.apply(
            candidate, manifest,
            health_checks=[lambda ctx: ("FAIL", "first install health", {})])
        self.assertFalse(result.ok)
        self.assertEqual(result.status, "ROLLED_BACK")
        self.assertTrue(result.rollback_ok)
        self.assertFalse(os.path.exists(first))
        self.assertTrue(os.path.isdir(shutil_runtime))  # untouched other root

    # ------------------------------------------------------------ recovery
    def test_crash_between_renames_is_recovered_idempotently(self):
        candidate, manifest, _ = self._candidate()

        def fault(point):
            if point == "after_old_moved":
                raise SimulatedCrash(point)

        updater = self._updater(fault_hook=fault)
        with self.assertRaises(SimulatedCrash):
            updater.apply(candidate, manifest)
        # Crash window: old tree is at .previous, new tree still staged.
        self.assertFalse(os.path.isdir(self.runtime))
        self.assertTrue(os.path.isdir(self.runtime + ".previous"))
        first = updater.recover()
        self.assertEqual(len(first.actions), 1, first.to_dict())
        self.assertTrue(first.actions[0]["ok"], first.actions[0])
        self.assertEqual(read_tree(self.runtime), BASE_FILES)
        self.assertFalse(os.path.exists(self.runtime + ".previous"))
        second = updater.recover()
        self.assertEqual(second.actions, [])

    def test_crash_after_activation_before_commit_is_recovered(self):
        candidate, manifest, _ = self._candidate(
            changes={"Lib/site-packages/torch/version.py": b"v2"})

        def fault(point):
            if point == "after_activate":
                raise SimulatedCrash(point)

        updater = self._updater(fault_hook=fault)
        with self.assertRaises(SimulatedCrash):
            updater.apply(candidate, manifest)
        marker = self._marker(updater, self._only_tx(updater))
        self.assertEqual(marker["state"], "ACTIVATED")
        self.assertTrue(os.path.isdir(self.runtime + ".previous"))
        first = updater.recover()
        self.assertEqual(len(first.actions), 1, first.to_dict())
        self.assertTrue(first.actions[0]["ok"], first.actions[0])
        self.assertEqual(read_tree(self.runtime), BASE_FILES)
        self.assertFalse(os.path.exists(self.runtime + ".previous"))
        second = updater.recover()
        self.assertEqual(second.actions, [])
        self.assertEqual(read_tree(self.runtime), BASE_FILES)

    def test_second_run_of_committed_transaction_does_nothing(self):
        candidate, manifest, expected = self._candidate()
        updater = self._updater()
        result = updater.apply(candidate, manifest,
                               health_checks=self._passing_health())
        self.assertTrue(result.ok, result.error)
        marker_before = self._marker(updater, result.transaction_id)
        tree_before = read_tree(self.runtime)
        for _ in range(2):
            recovery = updater.recover()
            self.assertEqual(recovery.actions, [])
        self.assertEqual(read_tree(self.runtime), tree_before)
        self.assertEqual(self._marker(updater, result.transaction_id),
                         marker_before)

    def test_user_data_is_untouched_by_the_update(self):
        profile = os.path.join(self.user_data, "workspace", "voice_profiles",
                               "me", "reference.wav")
        os.makedirs(os.path.dirname(profile), exist_ok=True)
        with open(profile, "wb") as fh:
            fh.write(b"user voice")
        candidate, manifest, _ = self._candidate()
        result = self._updater().apply(candidate, manifest,
                                       health_checks=self._passing_health())
        self.assertTrue(result.ok, result.error)
        with open(profile, "rb") as fh:
            self.assertEqual(fh.read(), b"user voice")
        for rel in read_tree(self.runtime):
            self.assertNotIn("..", rel.split("/"))

    # ------------------------------------------------------------- adapter
    def test_component_adapter_exposes_orchestrator_api(self):
        updater = self._updater()
        adapter = RuntimeComponentAdapter(updater)
        self.assertEqual(adapter.component_id, COMPONENT_ID)
        identified = adapter.identify(revision="1.0.0")
        self.assertEqual(set(identified.files), set(self.old_manifest.files))
        self.assertTrue(adapter.verify(self.old_manifest).ok)
        candidate, manifest, expected = self._candidate()
        payload = adapter.apply(candidate, manifest,
                                health_checks=self._passing_health())
        self.assertTrue(payload["ok"], payload.get("error"))
        self.assertEqual(payload["status"], "COMMITTED")
        self.assertEqual(read_tree(self.runtime), expected)

    # ------------------------------------------------------------- utility
    def test_same_volume_for_runtime_and_candidate(self):
        candidate, _manifest, _ = self._candidate()
        self.assertTrue(same_volume(self.runtime, candidate))

    def _only_tx(self, updater):
        names = [name for name in os.listdir(updater.transactions_dir)
                 if os.path.isdir(os.path.join(updater.transactions_dir, name))]
        self.assertEqual(len(names), 1)
        return names[0]


if __name__ == "__main__":
    unittest.main()
