"""Поставка Auraloom: уникальное имя, один архив, манифест, SHA и журнал."""

import hashlib
import json
import os
import sys
import tempfile
import unittest
import zipfile
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from tools import build_delivery, build_env  # noqa: E402


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(65536), b""):
            h.update(block)
    return h.hexdigest()


def make_onedir(root, exe=b"exe", internal=True, engine=True):
    bundle = os.path.join(root, "Auraloom")
    os.makedirs(bundle, exist_ok=True)
    with open(os.path.join(bundle, "Auraloom.exe"), "wb") as fh:
        fh.write(exe)
    if internal:
        os.makedirs(os.path.join(bundle, "_internal"), exist_ok=True)
        with open(os.path.join(bundle, "_internal", "app.py"), "w",
                  encoding="utf-8") as fh:
            fh.write("print('Auraloom')\n")
    if engine:
        py = os.path.join(bundle, "engine", "python")
        os.makedirs(py, exist_ok=True)
        with open(os.path.join(py, "python.exe"), "wb") as fh:
            fh.write(b"python")
    return bundle


class BuildRootTest(unittest.TestCase):
    def test_env_overrides_disk(self):
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.dict(os.environ, {"AURALOOM_BUILD_DIR": tmp}):
            self.assertEqual(build_env.build_root("deliveries"),
                             os.path.join(tmp, "deliveries"))

    def test_prefers_build_disk_when_present(self):
        env = {k: v for k, v in os.environ.items()
               if k != "AURALOOM_BUILD_DIR"}
        with mock.patch.dict(os.environ, env, clear=True), \
                mock.patch.object(build_env.os.path, "isdir",
                                  return_value=True):
            self.assertEqual(
                build_env.build_root("x"),
                os.path.join(build_env.BUILD_DISK, "Auraloom-BuildWork", "x"))

    def test_tee_writes_both_streams(self):
        class Sink:
            def __init__(self):
                self.data = ""

            def write(self, data):
                self.data += data

            def flush(self):
                pass

        first, second = Sink(), Sink()
        tee = build_env.Tee(first, second)
        tee.write("line")
        tee.flush()
        self.assertEqual((first.data, second.data), ("line", "line"))


class NamingTest(unittest.TestCase):
    def test_name_has_version_commit_and_stamp(self):
        name = build_delivery.delivery_name(
            "2026.12.10-rc5.13", "479c9446461d", "20261211-170000")
        self.assertEqual(name, "Auraloom-2026.12.10-rc5.13-479c944-20261211-170000")

    def test_name_sanitizes_version(self):
        name = build_delivery.delivery_name("1.0 beta/x", "abc", "T")
        self.assertNotIn(" ", name)
        self.assertNotIn("/", name)

    def test_unique_dir_never_overwrites(self):
        with tempfile.TemporaryDirectory() as tmp:
            first = build_delivery.unique_delivery_dir(tmp, "d")
            second = build_delivery.unique_delivery_dir(tmp, "d")
            self.assertNotEqual(first, second)
            self.assertTrue(os.path.isdir(first))
            self.assertTrue(os.path.isdir(second))


class OnedirCheckTest(unittest.TestCase):
    def test_complete_onedir_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            bundle = make_onedir(tmp)
            self.assertEqual(build_delivery.check_onedir(bundle),
                             os.path.join(bundle, "Auraloom.exe"))

    def test_missing_exe_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            bundle = make_onedir(tmp)
            os.remove(os.path.join(bundle, "Auraloom.exe"))
            with self.assertRaises(build_delivery.DeliveryError):
                build_delivery.check_onedir(bundle)

    def test_empty_internal_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            bundle = make_onedir(tmp)
            os.remove(os.path.join(bundle, "_internal", "app.py"))
            with self.assertRaises(build_delivery.DeliveryError):
                build_delivery.check_onedir(bundle)

    def test_engine_without_python_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            bundle = make_onedir(tmp)
            os.remove(os.path.join(bundle, "engine", "python",
                                   "python.exe"))
            with self.assertRaises(build_delivery.DeliveryError):
                build_delivery.check_onedir(bundle)


class BuildDeliveryTest(unittest.TestCase):
    def test_single_archive_with_manifest_and_sums(self):
        with tempfile.TemporaryDirectory() as tmp:
            bundle = make_onedir(tmp)
            result = build_delivery.build_delivery(
                bundle, root=os.path.join(tmp, "out"), version="1.2.3",
                commit="479c944", stamp="20261211-170000")
            delivery = result["delivery"]
            archives = [n for n in os.listdir(delivery)
                        if n.endswith(".zip")]
            self.assertEqual(len(archives), 1)
            self.assertFalse(any(n.endswith(".tmp")
                                 for n in os.listdir(delivery)))
            for name in ("MANIFEST.json", "SHA256SUMS.txt", "build.log"):
                self.assertTrue(os.path.isfile(os.path.join(delivery, name)))
            self.assertEqual(result["sha256"], sha256(result["archive"]))
            with zipfile.ZipFile(result["archive"]) as zf:
                self.assertIsNone(zf.testzip())
                self.assertIn("Auraloom.exe", zf.namelist())
            with open(result["manifest"], encoding="utf-8") as fh:
                manifest = json.load(fh)
            self.assertEqual(manifest["archive"]["sha256"], result["sha256"])
            self.assertEqual(manifest["files"], len(manifest["contents"]))
            with open(result["sums"], encoding="utf-8") as fh:
                lines = [line.strip() for line in fh if line.strip()]
            self.assertEqual(len(lines), 2)
            self.assertIn(result["sha256"], lines[0])

    def test_incomplete_onedir_creates_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            bundle = make_onedir(tmp)
            os.remove(os.path.join(bundle, "Auraloom.exe"))
            out = os.path.join(tmp, "out")
            with self.assertRaises(build_delivery.DeliveryError):
                build_delivery.build_delivery(bundle, root=out)
            self.assertFalse(os.path.isdir(out))

    def test_failed_rename_removes_tmp(self):
        with tempfile.TemporaryDirectory() as tmp:
            bundle = make_onedir(tmp)
            out = os.path.join(tmp, "out")
            with mock.patch("tools.build_delivery.os.replace",
                            side_effect=OSError("boom")):
                with self.assertRaises(OSError):
                    build_delivery.build_delivery(bundle, root=out)
            delivery = os.path.join(out, os.listdir(out)[0])
            self.assertEqual([n for n in os.listdir(delivery)
                              if n.endswith(".tmp")], [])

    def test_cleanup_removes_staging_only_after_success(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = os.path.join(tmp, "staging", "Auraloom")
            os.makedirs(os.path.dirname(source))
            make_onedir(os.path.dirname(source))
            result = build_delivery.build_delivery(
                source, root=tmp, cleanup=True)
            self.assertFalse(os.path.exists(source))
            self.assertTrue(os.path.isfile(result["archive"]))

    def test_cleanup_refuses_outside_root(self):
        with tempfile.TemporaryDirectory() as tmp, \
                tempfile.TemporaryDirectory() as other:
            bundle = make_onedir(other)
            with self.assertRaises(build_delivery.DeliveryError):
                build_delivery.build_delivery(
                    bundle, root=os.path.join(tmp, "out"), cleanup=True)


if __name__ == "__main__":
    unittest.main()
