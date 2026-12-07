"""Crash recovery after a REAL external kill of a Component Lifecycle process.

Every test starts ``kill_harness_child.py`` as a separate process, waits for a
barrier file written at a real code point of a real transaction, terminates
the process externally (``Popen.kill`` -> ``TerminateProcess`` on Windows),
then starts NEW processes that run the real recovery path and verifies the
result on disk.

What is real in these tests:

* the child process is a different OS process and is killed from outside;
* markers, manifests, journal records, renames, registry entries, backups and
  recovery are produced by ``component_runtime`` (``RuntimeUpdater.apply`` /
  ``recover``), ``component_orchestrator`` and ``installer.lifecycle_adapter``;
* the barrier only pauses the child at a code point - it never writes
  transaction state and never fakes a stage.

What is faked: the runtime/application trees are small text files, not the
5 GB engine.  No network, no models, no real AppData.

After every kill the on-disk state is checked before recovery, then after
recovery: journal integrity, active directories, component versions, SHA-256
of every restored file, no partially activated component, idempotent second
recovery and a new update that runs afterwards.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
CHILD = os.path.join(HERE, "kill_harness_child.py")

BASE_FILES = {
    "python/python.exe": b"fake-python-exe",
    "python/python312.dll": b"fake-python-dll",
    "Lib/site-packages/torch/__init__.py": b"# torch",
    "Lib/site-packages/torch/version.py": b"__version__ = '1.0'",
    "Lib/site-packages/numpy/__init__.py": b"# numpy",
    "Lib/site-packages/transformers/__init__.py": b"# transformers",
}
V2_CHANGES = {
    "Lib/site-packages/torch/version.py": b"__version__ = '2.0'",
    "Lib/site-packages/torch/extra.py": b"new module",
}
APP_V1 = {"Auraloom.exe": b"exe-v1", "data/version.txt": b"1"}
APP_V2 = {"Auraloom.exe": b"exe-v2", "data/version.txt": b"2"}
APP_V3 = {"Auraloom.exe": b"exe-v3", "data/version.txt": b"3"}


def write_tree(root, files):
    for rel, payload in files.items():
        path = os.path.join(root, rel.replace("/", os.sep))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as fh:
            fh.write(payload)


def read_tree(root):
    out = {}
    if not os.path.isdir(root):
        return out
    for base, _dirs, names in os.walk(root):
        for name in names:
            full = os.path.join(base, name)
            rel = os.path.relpath(full, root).replace(os.sep, "/")
            with open(full, "rb") as fh:
                out[rel] = fh.read()
    return out


def sha_map(files):
    return {rel: hashlib.sha256(payload).hexdigest()
            for rel, payload in files.items()}


def work_parent():
    """B: for temporary data; system temp is only a fallback."""
    for candidate in (os.environ.get("AURALOOM_TEST_TEMP"),
                      os.path.join("B:" + os.sep, "Auraloom-BuildWork", "tmp")):
        if candidate and os.path.isdir(candidate):
            return candidate
    return None


class KillHarnessBase(unittest.TestCase):
    """Spawns the child, kills it at a barrier, runs recovery in new processes."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(
            prefix="auraloom-kill-", dir=work_parent())
        self.addCleanup(self._tmp.cleanup)
        self.base = self._tmp.name
        self.barrier_dir = os.path.join(self.base, "barrier")
        self.done = os.path.join(self.base, "done.json")

    # ------------------------------------------------------------ processes
    def _spawn(self, args, kill_at=""):
        env = os.environ.copy()
        env.update({
            "AURALOOM_KILL_AT": kill_at,
            "AURALOOM_BARRIER_DIR": self.barrier_dir,
            "AURALOOM_DONE_MARKER": self.done,
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTHONIOENCODING": "utf-8",
        })
        tmp = work_parent() or os.environ.get("TEMP") or os.environ.get("TMP")
        if tmp:
            env["TEMP"] = env["TMP"] = tmp
        if os.path.exists(self.done):
            os.remove(self.done)
        return subprocess.Popen(
            [sys.executable, "-B", CHILD, *args], env=env,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, encoding="utf-8", errors="replace")

    def _wait_barrier(self, proc, point, timeout=60.0):
        path = os.path.join(self.barrier_dir, "reached-%s.json" % point)
        deadline = time.time() + timeout
        while time.time() < deadline:
            if os.path.isfile(path):
                with open(path, encoding="utf-8") as fh:
                    payload = json.load(fh)
                self.assertEqual(payload["point"], point)
                self.assertEqual(payload["pid"], proc.pid)
                return payload
            if proc.poll() is not None:
                out, err = proc.communicate()
                self.fail("child exited %s before barrier %s\nstdout:\n%s\n"
                          "stderr:\n%s" % (proc.returncode, point, out, err))
            time.sleep(0.02)
        proc.kill()
        proc.wait()
        self.fail("barrier %s not reached within %ss" % (point, timeout))

    def _kill(self, proc, point):
        self._wait_barrier(proc, point)
        self.assertIsNone(proc.poll(), "child must still be alive at the barrier")
        self.assertNotEqual(proc.pid, os.getpid())
        proc.kill()  # TerminateProcess on Windows
        proc.communicate(timeout=60)
        if os.name == "nt":
            self.assertEqual(proc.returncode, 1,
                             "TerminateProcess must report a forced exit")
        else:
            self.assertLess(proc.returncode, 0, "child must die from a signal")
        self.assertFalse(os.path.exists(self.done),
                         "killed child must not have completed normally")

    def _run_child(self, args):
        proc = self._spawn(args)
        try:
            out, err = proc.communicate(timeout=180)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
            raise
        self.assertEqual(proc.returncode, 0,
                         "child failed\nstdout:\n%s\nstderr:\n%s" % (out, err))
        self.assertTrue(os.path.isfile(self.done),
                        "child wrote no completion marker")
        with open(self.done, encoding="utf-8") as fh:
            return json.load(fh)

    # ------------------------------------------------------------ on-disk
    def _assert_tree_sha(self, root, expected):
        """Every file under *root* is byte-identical (SHA-256) to *expected*."""
        self.assertTrue(os.path.isdir(root), "missing tree: %s" % root)
        self.assertEqual(sha_map(read_tree(root)), sha_map(expected))


class RuntimeKillTests(KillHarnessBase):
    """External kill of a real RuntimeUpdater transaction, per kill point."""

    def setUp(self):
        super().setUp()
        self.install = os.path.join(self.base, "install")
        self.runtime = os.path.join(self.install, "engine")
        self.control = os.path.join(self.install, ".runtime-tx")
        self.user_data = os.path.join(self.base, "userdata")
        self.journal = os.path.join(self.base, "journal.jsonl")
        os.makedirs(self.user_data, exist_ok=True)
        write_tree(self.runtime, BASE_FILES)

    # -------------------------------------------------------------- helper
    def _runtime_args(self, mode, candidate=None, old="1.0.0", new="2.0.0"):
        args = ["--mode", mode, "--journal", self.journal,
                "--runtime-root", self.runtime,
                "--control-root", self.control,
                "--user-data", self.user_data]
        if candidate:
            args += ["--candidate", candidate,
                     "--old-revision", old, "--new-revision", new]
        return args

    def _candidate(self, name, base, changes):
        content = dict(base)
        content.update(changes)
        root = os.path.join(self.base, name)
        write_tree(root, content)
        return root, content

    def _tx_dirs(self):
        root = os.path.join(self.control, "transactions")
        return [os.path.join(root, name) for name in sorted(os.listdir(root))
                if os.path.isdir(os.path.join(root, name))]

    def _tx_dir(self):
        """The transaction under test (the newest one by marker created_at)."""
        dirs = self._tx_dirs()
        self.assertTrue(dirs)
        created = []
        for path in dirs:
            with open(os.path.join(path, "marker.json"),
                      encoding="utf-8") as fh:
                created.append((float(json.load(fh).get("created_at") or 0.0),
                                path))
        return max(created)[1]

    def _marker(self):
        with open(os.path.join(self._tx_dir(), "marker.json"),
                  encoding="utf-8") as fh:
            return json.load(fh)

    def _stage_root(self):
        return self.runtime + ".staged-" + os.path.basename(self._tx_dir())

    def _journal_entries(self):
        with open(self.journal, "rb") as fh:
            raw = fh.read()
        self.assertTrue(raw.endswith(b"\n"),
                        "journal tail must be a complete record")
        entries = [json.loads(line) for line in
                   raw.decode("utf-8").splitlines() if line.strip()]
        self.assertTrue(entries)
        stamps = [entry["recorded_at"] for entry in entries]
        self.assertEqual(stamps, sorted(stamps),
                         "journal timestamps must not go backwards")
        for entry in entries:
            self.assertIn("transaction_id", entry["transaction"])
        return entries

    def _tx_journal_entries(self):
        txid = os.path.basename(self._tx_dir())
        return [entry for entry in self._journal_entries()
                if entry["transaction"]["transaction_id"] == txid]

    def _kill_apply(self, point):
        candidate, content = self._candidate(
            "candidate-v2", BASE_FILES, V2_CHANGES)
        proc = self._spawn(self._runtime_args("runtime-apply", candidate),
                           kill_at=point)
        self._kill(proc, point)
        return content

    def _assert_recovered(self, expected_tree, expected_marker,
                          allowed_leftovers=()):
        marker = self._marker()
        self.assertEqual(marker["state"], expected_marker)
        self.assertEqual(marker.get("old_revision"), "1.0.0")
        self.assertEqual(marker.get("new_revision"), "2.0.0")
        entries = self._tx_journal_entries()
        self.assertTrue(entries)
        self.assertEqual(entries[-1]["event"], expected_marker)
        self.assertEqual(entries[-1]["transaction"]["state"], expected_marker)
        self._assert_tree_sha(self.runtime, expected_tree)
        self.assertFalse(os.path.exists(self.runtime + ".previous"))
        prefixes = ("engine.staged-", "engine.failed-")
        leftovers = sorted(name for name in os.listdir(self.install)
                           if name.startswith(prefixes))
        self.assertEqual(leftovers, sorted(allowed_leftovers))

    def _assert_recovery_is_idempotent(self, expected_tree):
        marker_before = self._marker()
        result = self._run_child(self._runtime_args("runtime-recover"))
        self.assertEqual(result["actions"], [], result)
        self.assertEqual(self._marker(), marker_before)
        self._assert_tree_sha(self.runtime, expected_tree)

    def _assert_new_update_runs(self, active_content):
        changes = {"Lib/site-packages/torch/version.py": b"__version__ = '3.0'",
                   "Lib/site-packages/torch/three.py": b"third update"}
        candidate, content = self._candidate(
            "candidate-v3", active_content, changes)
        result = self._run_child(self._runtime_args(
            "runtime-apply", candidate, old="2.0.1", new="3.0.0"))
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["status"], "COMMITTED")
        self._assert_tree_sha(self.runtime, content)
        self.assertEqual(self._marker()["state"], "CLEANED")
        self.assertFalse(os.path.exists(self.runtime + ".previous"))

    # --------------------------------------------------------------- tests
    def test_kill_during_stage(self):
        """Kill while the staged tree is being copied.

        PASS: marker is STAGING and the stage tree is genuinely partial; the
        active runtime is untouched.  Recovery removes the partial tree and
        journals ABORTED; a second recovery is a no-op; a new update commits.
        """
        self._kill_apply("STAGE")
        self.assertEqual(self._marker()["state"], "STAGING")
        stage = self._stage_root()
        self.assertTrue(os.path.isdir(stage))
        partial = read_tree(stage)
        self.assertGreaterEqual(len(partial), 1)
        self.assertLess(len(partial), len(BASE_FILES))
        self._assert_tree_sha(self.runtime, BASE_FILES)
        self.assertFalse(os.path.exists(self.runtime + ".previous"))
        recovery = self._run_child(self._runtime_args("runtime-recover"))
        self.assertEqual(len(recovery["actions"]), 1, recovery)
        self.assertTrue(recovery["actions"][0]["ok"], recovery["actions"][0])
        self._assert_recovered(BASE_FILES, "ABORTED")
        self._assert_recovery_is_idempotent(BASE_FILES)
        self._assert_new_update_runs(BASE_FILES)

    def test_kill_after_verify(self):
        """Kill right after the staged tree verified against the manifest.

        PASS: marker STAGED, the complete staged tree exists, active runtime
        untouched.  Recovery aborts, removes staging, journals ABORTED.
        """
        content = self._kill_apply("VERIFY")
        self.assertEqual(self._marker()["state"], "STAGED")
        self._assert_tree_sha(self._stage_root(), content)
        self._assert_tree_sha(self.runtime, BASE_FILES)
        recovery = self._run_child(self._runtime_args("runtime-recover"))
        self.assertEqual(len(recovery["actions"]), 1, recovery)
        self.assertTrue(recovery["actions"][0]["ok"], recovery["actions"][0])
        self._assert_recovered(BASE_FILES, "ABORTED")
        self._assert_recovery_is_idempotent(BASE_FILES)
        self._assert_new_update_runs(BASE_FILES)

    def test_kill_after_prepare(self):
        """Kill after the durable PREPARED marker, before activation.

        PASS: marker PREPARED, no ``.previous`` tree.  Recovery disposes the
        staged tree and journals ROLLED_BACK; active runtime untouched.
        """
        content = self._kill_apply("PREPARE")
        self.assertEqual(self._marker()["state"], "PREPARED")
        self._assert_tree_sha(self._stage_root(), content)
        self.assertFalse(os.path.exists(self.runtime + ".previous"))
        recovery = self._run_child(self._runtime_args("runtime-recover"))
        self.assertEqual(len(recovery["actions"]), 1, recovery)
        self.assertTrue(recovery["actions"][0]["ok"], recovery["actions"][0])
        self._assert_recovered(BASE_FILES, "ROLLED_BACK")
        self._assert_recovery_is_idempotent(BASE_FILES)
        self._assert_new_update_runs(BASE_FILES)

    def test_kill_during_activate(self):
        """Kill between the two activation renames (old moved out, new not in).

        PASS: active runtime is absent, ``.previous`` holds the old tree and
        the staged tree is intact.  Recovery renames the old tree back and
        verifies it against manifest_before.  Known gap: ``_recover_rollback``
        leaves the staged tree behind, so it is asserted, not hidden.
        """
        self._kill_apply("ACTIVATE")
        self.assertEqual(self._marker()["state"], "PREPARED")
        self.assertFalse(os.path.isdir(self.runtime))
        self._assert_tree_sha(self.runtime + ".previous", BASE_FILES)
        stage = self._stage_root()
        self.assertTrue(os.path.isdir(stage))
        recovery = self._run_child(self._runtime_args("runtime-recover"))
        self.assertEqual(len(recovery["actions"]), 1, recovery)
        self.assertTrue(recovery["actions"][0]["ok"], recovery["actions"][0])
        self._assert_recovered(BASE_FILES, "ROLLED_BACK",
                               allowed_leftovers=[os.path.basename(stage)])
        self._assert_recovery_is_idempotent(BASE_FILES)
        self._assert_new_update_runs(BASE_FILES)

    def test_kill_after_engine_runtime_switch(self):
        """Kill right after the new runtime tree was renamed into place.

        PASS: marker ACTIVATED, new tree active, old tree at ``.previous``.
        Recovery swaps the old tree back, verifies it and removes the new one.
        """
        content = self._kill_apply("ENGINE_SWITCH")
        self.assertEqual(self._marker()["state"], "ACTIVATED")
        self._assert_tree_sha(self.runtime, content)
        self._assert_tree_sha(self.runtime + ".previous", BASE_FILES)
        recovery = self._run_child(self._runtime_args("runtime-recover"))
        self.assertEqual(len(recovery["actions"]), 1, recovery)
        self.assertTrue(recovery["actions"][0]["ok"], recovery["actions"][0])
        self._assert_recovered(BASE_FILES, "ROLLED_BACK")
        self._assert_recovery_is_idempotent(BASE_FILES)
        self._assert_new_update_runs(BASE_FILES)

    def test_kill_during_health(self):
        """Kill inside the post-activation health check.

        PASS: same crash window as the runtime switch; recovery restores the
        old tree byte-for-byte and a new update commits afterwards.
        """
        content = self._kill_apply("HEALTH")
        self.assertEqual(self._marker()["state"], "ACTIVATED")
        self._assert_tree_sha(self.runtime, content)
        self._assert_tree_sha(self.runtime + ".previous", BASE_FILES)
        recovery = self._run_child(self._runtime_args("runtime-recover"))
        self.assertEqual(len(recovery["actions"]), 1, recovery)
        self.assertTrue(recovery["actions"][0]["ok"], recovery["actions"][0])
        self._assert_recovered(BASE_FILES, "ROLLED_BACK")
        self._assert_recovery_is_idempotent(BASE_FILES)
        self._assert_new_update_runs(BASE_FILES)

    def test_kill_before_commit(self):
        """Kill after health/integration passed, before COMMITTING was recorded.

        PASS: marker still ACTIVATED; recovery rolls back and verifies.
        """
        content = self._kill_apply("BEFORE_COMMIT")
        self.assertEqual(self._marker()["state"], "ACTIVATED")
        self._assert_tree_sha(self.runtime, content)
        self._assert_tree_sha(self.runtime + ".previous", BASE_FILES)
        recovery = self._run_child(self._runtime_args("runtime-recover"))
        self.assertEqual(len(recovery["actions"]), 1, recovery)
        self.assertTrue(recovery["actions"][0]["ok"], recovery["actions"][0])
        self._assert_recovered(BASE_FILES, "ROLLED_BACK")
        self._assert_recovery_is_idempotent(BASE_FILES)
        self._assert_new_update_runs(BASE_FILES)

    def test_kill_after_commit_before_cleanup(self):
        """Kill after the COMMITTED marker, before the previous tree cleanup.

        PASS: marker COMMITTED, new tree active, old tree still at
        ``.previous``.  Recovery verifies the active tree against
        manifest_after, removes the old tree and journals CLEANED; the new
        runtime stays active and a further update commits.
        """
        content = self._kill_apply("AFTER_COMMIT")
        self.assertEqual(self._marker()["state"], "COMMITTED")
        self._assert_tree_sha(self.runtime, content)
        self._assert_tree_sha(self.runtime + ".previous", BASE_FILES)
        recovery = self._run_child(self._runtime_args("runtime-recover"))
        self.assertEqual(len(recovery["actions"]), 1, recovery)
        self.assertTrue(recovery["actions"][0]["ok"], recovery["actions"][0])
        self._assert_recovered(content, "CLEANED")
        self._assert_recovery_is_idempotent(content)
        self._assert_new_update_runs(content)

    def test_kill_during_rollback(self):
        """Kill at the start of the rollback that follows a forced failure.

        PASS: marker ROLLING_BACK, new tree active, old tree at ``.previous``.
        Recovery completes the rollback, verifies the old tree and removes
        the failed new tree.
        """
        content = self._kill_apply("ROLLBACK")
        self.assertEqual(self._marker()["state"], "ROLLING_BACK")
        self._assert_tree_sha(self.runtime, content)
        self._assert_tree_sha(self.runtime + ".previous", BASE_FILES)
        recovery = self._run_child(self._runtime_args("runtime-recover"))
        self.assertEqual(len(recovery["actions"]), 1, recovery)
        self.assertTrue(recovery["actions"][0]["ok"], recovery["actions"][0])
        self._assert_recovered(BASE_FILES, "ROLLED_BACK")
        self._assert_recovery_is_idempotent(BASE_FILES)
        self._assert_new_update_runs(BASE_FILES)

    def test_kill_during_recovery(self):
        """Kill the RECOVERY process itself, then recover again.

        Seed: kill after the engine switch (ACTIVATED, new active, old at
        ``.previous``).  Then start ``recover()`` and kill it at ROLLING_BACK.
        PASS: a third process finishes the rollback, verifies the old tree and
        a second recovery is a no-op.
        """
        candidate, content = self._candidate(
            "candidate-v2", BASE_FILES, V2_CHANGES)
        proc = self._spawn(self._runtime_args("runtime-apply", candidate),
                           kill_at="ENGINE_SWITCH")
        self._kill(proc, "ENGINE_SWITCH")
        self.assertEqual(self._marker()["state"], "ACTIVATED")
        proc = self._spawn(self._runtime_args("runtime-recover"),
                           kill_at="RECOVERY")
        self._kill(proc, "RECOVERY")
        self.assertEqual(self._marker()["state"], "ROLLING_BACK")
        self._assert_tree_sha(self.runtime, content)
        self._assert_tree_sha(self.runtime + ".previous", BASE_FILES)
        result = self._run_child(self._runtime_args("runtime-recover"))
        self.assertEqual(len(result["actions"]), 1, result)
        self.assertTrue(result["actions"][0]["ok"], result["actions"][0])
        self._assert_recovered(BASE_FILES, "ROLLED_BACK")
        self._assert_recovery_is_idempotent(BASE_FILES)
        self._assert_new_update_runs(BASE_FILES)


class ApplicationSwitchKillTests(KillHarnessBase):
    """External kill of the installer application switch (real actuator path)."""

    def setUp(self):
        super().setUp()
        self.target = os.path.join(self.base, "target")
        self.app = os.path.join(self.target, "app")
        self.components = os.path.join(self.base, "components")
        self.journal = os.path.join(self.base, "journal.jsonl")
        write_tree(self.app, APP_V1)
        self.staged2 = os.path.join(self.base, "staging-v2")
        write_tree(os.path.join(self.staged2, "app"), APP_V2)
        self.staged3 = os.path.join(self.base, "staging-v3")
        write_tree(os.path.join(self.staged3, "app"), APP_V3)

    def _app_args(self, mode, staging=None, version="2.0.0"):
        args = ["--mode", mode, "--journal", self.journal,
                "--components-root", self.components,
                "--target", self.target]
        if staging:
            args += ["--staged-app", os.path.join(staging, "app"),
                     "--version", version]
        return args

    def _record(self):
        path = os.path.join(self.components, "component_registry.json")
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)["components"]["platform.application"]

    def _journal_events(self):
        with open(self.journal, "rb") as fh:
            raw = fh.read()
        self.assertTrue(raw.endswith(b"\n"))
        entries = [json.loads(line) for line in
                   raw.decode("utf-8").splitlines() if line.strip()]
        stamps = [entry["recorded_at"] for entry in entries]
        self.assertEqual(stamps, sorted(stamps))
        for entry in entries:
            self.assertIn("transaction_id", entry["transaction"])
        return [entry["event"] for entry in entries]

    def _transactions(self):
        root = os.path.join(self.components, "transactions")
        return [os.path.join(root, name) for name in sorted(os.listdir(root))
                if os.path.isdir(os.path.join(root, name))]

    def test_kill_after_application_switch(self):
        """Kill right after app/ was replaced, before the registry update.

        PASS: app/ is the complete new tree (SHA-256 per file), the registry
        still names v1, the transaction journal and backup are readable.  The
        real recovery path (``recover_interrupted``) correctly reports that
        nothing needs restoring because app/ exists - twice.  A new update
        then commits and repairs the registry to v3.
        """
        proc = self._spawn(self._app_args("app-apply", self.staged2),
                           kill_at="APP_SWITCH")
        self._kill(proc, "APP_SWITCH")
        self._assert_tree_sha(self.app, APP_V2)
        record = self._record()
        self.assertEqual((record["version"], record["state"]),
                         ("1.0.0", "VALIDATING"))
        self.assertEqual(self._journal_events(), ["started"])
        tx_dirs = self._transactions()
        self.assertEqual(len(tx_dirs), 1, tx_dirs)
        with open(os.path.join(tx_dirs[0], "backup", "active_backup.json"),
                  encoding="utf-8") as fh:
            backup = json.load(fh)
        self.assertEqual(os.path.normcase(backup["artifact_path"]),
                         os.path.normcase(self.app))
        self._assert_tree_sha(os.path.join(tx_dirs[0], "backup", "artifact"),
                              APP_V1)
        tx_json = os.path.join(self.components, "transactions",
                               os.path.basename(tx_dirs[0]) + ".json")
        with open(tx_json, encoding="utf-8") as fh:
            self.assertEqual(json.load(fh)["status"], "STARTED")
        self.assertIsNone(self._run_child(self._app_args("app-recover"))
                          ["recovered"])
        self.assertIsNone(self._run_child(self._app_args("app-recover"))
                          ["recovered"])
        result = self._run_child(self._app_args(
            "app-apply", self.staged3, version="3.0.0"))
        self.assertEqual(result["status"], "COMMITTED")
        self._assert_tree_sha(self.app, APP_V3)
        record = self._record()
        self.assertEqual((record["version"], record["state"]),
                         ("3.0.0", "ACTIVE"))
        self.assertEqual(record["checksum"],
                         hashlib.sha256(APP_V3["Auraloom.exe"]).hexdigest())
        self.assertIn("committed", self._journal_events())

    def test_kill_between_remove_and_replace(self):
        """Kill after app/ was removed and before the new tree was moved in.

        PASS: app/ is missing.  ``recover_interrupted`` restores it from the
        transaction backup and verifies the tree (SHA-256 per file); the
        registry is RESTORED at v1.  A second recovery is a no-op and a new
        update commits v3.
        """
        proc = self._spawn(self._app_args("app-apply", self.staged2),
                           kill_at="APP_SWITCH_GAP")
        self._kill(proc, "APP_SWITCH_GAP")
        self.assertFalse(os.path.exists(self.app))
        recovered = self._run_child(self._app_args("app-recover"))["recovered"]
        self.assertIsNotNone(recovered)
        self.assertTrue(recovered["ok"], recovered)
        self._assert_tree_sha(self.app, APP_V1)
        record = self._record()
        self.assertEqual((record["version"], record["state"]),
                         ("1.0.0", "RESTORED"))
        self.assertIsNone(self._run_child(self._app_args("app-recover"))
                          ["recovered"])
        result = self._run_child(self._app_args(
            "app-apply", self.staged3, version="3.0.0"))
        self.assertEqual(result["status"], "COMMITTED")
        self._assert_tree_sha(self.app, APP_V3)
        self.assertEqual(self._record()["version"], "3.0.0")


if __name__ == "__main__":
    unittest.main()
