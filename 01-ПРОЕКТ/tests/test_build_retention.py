"""Ротация сборок: успех, сбой проверки и восстановление после ошибки.

Политика проста: локально живут CURRENT, PREVIOUS и временный STAGING.
Тесты фиксируют главное свойство — неудачная сборка не трогает CURRENT и
PREVIOUS, а ошибка перемещения откатывает каталоги обратно.
"""

import hashlib
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from tools import build_retention as br  # noqa: E402
from tools import build_kit  # noqa: E402


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def make_kit(path: str, version: str, app: bytes = b"app", engine: bytes = b"engine") -> str:
    os.makedirs(os.path.join(path, "payload"), exist_ok=True)
    app_path = os.path.join(path, "payload", "app.zip")
    engine_path = os.path.join(path, "payload", "engine.zip")
    setup_path = os.path.join(path, "Auraloom-Setup.exe")
    with open(app_path, "wb") as fh:
        fh.write(app)
    with open(engine_path, "wb") as fh:
        fh.write(engine)
    with open(setup_path, "wb") as fh:
        fh.write(b"setup-" + version.encode())
    manifest = {
        "product": "Auraloom",
        "version": version,
        "built": "2026-12-03T00:00:00",
        "app": {"name": "app.zip", "sha256": sha(app)},
        "engine": {"name": "engine.zip", "sha256": sha(engine)},
    }
    with open(os.path.join(path, "payload", "manifest.json"), "w",
              encoding="utf-8") as fh:
        json.dump(manifest, fh)
    with open(os.path.join(path, "payload", "manifest.json"), "rb") as fh:
        manifest_sha = sha(fh.read())
    files = {
        "Auraloom-Setup.exe": sha(b"setup-" + version.encode()),
        "payload/app.zip": sha(app),
        "payload/engine.zip": sha(engine),
        "payload/manifest.json": manifest_sha,
    }
    with open(os.path.join(path, "SHA256SUMS.txt"), "w", encoding="utf-8") as fh:
        fh.write(f"# Auraloom {version}\n")
        for rel, digest in sorted(files.items()):
            fh.write(f"{digest}  {rel}\n")
    return path


def make_bundle(path: str, tag: str = "v1") -> str:
    os.makedirs(os.path.join(path, "engine", "python"), exist_ok=True)
    os.makedirs(os.path.join(path, "engine", "Lib", "site-packages", "torch"),
                exist_ok=True)
    with open(os.path.join(path, "Auraloom.exe"), "wb") as fh:
        fh.write(("exe-" + tag).encode())
    with open(os.path.join(path, "engine", "python", "python.exe"), "wb") as fh:
        fh.write(b"python")
    with open(os.path.join(path, "engine", "Lib", "site-packages", "torch",
                           "version.py"), "w", encoding="utf-8") as fh:
        fh.write("__version__ = '2.11.0'\n")
    return path


def read_exe(bundle: str) -> str:
    with open(os.path.join(bundle, "Auraloom.exe"), "rb") as fh:
        return fh.read().decode()


class KitRotationTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="retention_")
        self.root = os.path.join(self.tmp, "kits")
        os.makedirs(self.root)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_first_rotation_creates_current(self):
        staging = make_kit(os.path.join(self.root, ".Auraloom-staging"), "v1")
        br.rotate_kit(self.root, staging)
        self.assertTrue(os.path.isdir(os.path.join(self.root, "Auraloom-Current")))
        self.assertFalse(os.path.exists(staging))
        state = br.read_state(self.root)
        self.assertEqual(state["current"]["version"], "v1")
        self.assertIsNone(state["previous"])

    def test_successful_rotation_keeps_only_two_generations(self):
        cur = make_kit(os.path.join(self.root, "Auraloom-Current"), "v2")
        prev = make_kit(os.path.join(self.root, "Auraloom-Previous"), "v1")
        br.adopt(self.root, cur)
        # состояние указывает на текущий v2, предыдущего ещё нет
        staging = make_kit(os.path.join(self.root, ".Auraloom-staging"), "v3")
        br.rotate_kit(self.root, staging)

        self.assertEqual(br.read_state(self.root)["current"]["version"], "v3")
        stale = os.path.join(self.root, "Auraloom-Previous")
        self.assertTrue(os.path.isdir(stale))
        with open(os.path.join(stale, "payload", "manifest.json"),
                  encoding="utf-8") as fh:
            self.assertEqual(json.load(fh)["version"], "v2")
        # v1 удалён: третьего поколения нет, каталог PREVIOUS переиспользован
        with open(os.path.join(stale, "payload", "manifest.json"),
                  encoding="utf-8") as fh:
            self.assertNotEqual(json.load(fh)["version"], "v1")
        self.assertEqual(
            sorted(name for name in os.listdir(self.root)
                   if os.path.isdir(os.path.join(self.root, name))),
            ["Auraloom-Current", "Auraloom-Previous"],
        )

    def test_failed_verification_changes_nothing(self):
        cur = make_kit(os.path.join(self.root, "Auraloom-Current"), "v2")
        prev = make_kit(os.path.join(self.root, "Auraloom-Previous"), "v1")
        br.adopt(self.root, cur)
        staging = make_kit(os.path.join(self.root, ".Auraloom-staging"), "v3")
        # портим staging: SHA в списке больше не совпадает
        with open(os.path.join(staging, "payload", "app.zip"), "ab") as fh:
            fh.write(b"corrupt")

        with self.assertRaises(br.RetentionError):
            br.rotate_kit(self.root, staging)

        self.assertTrue(os.path.isdir(cur))
        self.assertTrue(os.path.isdir(prev))
        self.assertTrue(os.path.isdir(staging))
        with open(os.path.join(cur, "payload", "manifest.json"),
                  encoding="utf-8") as fh:
            self.assertEqual(json.load(fh)["version"], "v2")

    def test_failed_move_rolls_back(self):
        cur = make_kit(os.path.join(self.root, "Auraloom-Current"), "v2")
        prev = make_kit(os.path.join(self.root, "Auraloom-Previous"), "v1")
        br.adopt(self.root, cur)
        staging = make_kit(os.path.join(self.root, ".Auraloom-staging"), "v3")

        real_replace = os.replace
        calls = {"n": 0}

        def flaky(src, dst):
            calls["n"] += 1
            if calls["n"] == 3:  # staging -> CURRENT
                raise OSError("диск занят")
            return real_replace(src, dst)

        with mock.patch.object(br.os, "replace", side_effect=flaky):
            with self.assertRaises(br.RetentionError):
                br.rotate_kit(self.root, staging)

        # v2 снова CURRENT, v1 снова PREVIOUS, staging цел
        with open(os.path.join(cur, "payload", "manifest.json"),
                  encoding="utf-8") as fh:
            self.assertEqual(json.load(fh)["version"], "v2")
        with open(os.path.join(prev, "payload", "manifest.json"),
                  encoding="utf-8") as fh:
            self.assertEqual(json.load(fh)["version"], "v1")
        self.assertTrue(os.path.isdir(staging))
        self.assertFalse(os.path.exists(os.path.join(self.root, br.TRASH_NAME)))

    def test_frozen_current_refuses_rotation(self):
        cur = make_kit(os.path.join(self.root, "Auraloom-Test-2026.12.02"), "v2")
        br.adopt(self.root, cur, frozen="ждём отчёт тестера")
        staging = make_kit(os.path.join(self.root, ".Auraloom-staging"), "v3")

        with self.assertRaises(br.RetentionError):
            br.rotate_kit(self.root, staging)
        self.assertTrue(os.path.isdir(cur))
        self.assertFalse(os.path.exists(os.path.join(self.root, "Auraloom-Current")))

        br.unfreeze(self.root)
        br.rotate_kit(self.root, staging, force=True)
        self.assertEqual(br.read_state(self.root)["current"]["version"], "v3")
        self.assertTrue(os.path.isdir(os.path.join(self.root, "Auraloom-Previous")))

    def test_adopted_dated_current_is_normalized(self):
        dated = os.path.join(self.root, "Auraloom-Test-2026.12.02")
        make_kit(dated, "v2")
        br.adopt(self.root, dated)
        staging = make_kit(os.path.join(self.root, ".Auraloom-staging"), "v3")

        br.rotate_kit(self.root, staging, force=True)

        self.assertTrue(os.path.isdir(
            os.path.join(self.root, br.CURRENT_NAME)))
        self.assertFalse(os.path.exists(dated))
        with open(os.path.join(self.root, br.CURRENT_NAME, "payload",
                               "manifest.json"), encoding="utf-8") as fh:
            self.assertEqual(json.load(fh)["version"], "v3")
        state = br.read_state(self.root)
        expected = br._rel(os.path.join(self.root, br.CURRENT_NAME))
        self.assertEqual(state["current"]["path"], expected)

    def test_unaccounted_versions_are_reported(self):
        make_kit(os.path.join(self.root, "Auraloom-Old-Dated"), "v1")
        staging = make_kit(os.path.join(self.root, ".Auraloom-staging"), "v2")
        with self.assertRaises(br.RetentionError):
            br.rotate_kit(self.root, staging)
        self.assertTrue(os.path.isdir(os.path.join(self.root, "Auraloom-Old-Dated")))


class BundlePromotionTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="retention_bundle_")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_promotion_replaces_bundle_without_second_copy(self):
        current = make_bundle(os.path.join(self.tmp, "Auraloom"), "v2")
        staging = make_bundle(os.path.join(self.tmp, ".staging", "Auraloom"), "v3")

        br.promote_bundle(staging, current)

        self.assertEqual(read_exe(current), "exe-v3")
        self.assertFalse(os.path.exists(os.path.join(self.tmp, ".staging",
                                                     "Auraloom")))
        self.assertEqual(
            sorted(name for name in os.listdir(self.tmp)
                   if os.path.isdir(os.path.join(self.tmp, name))),
            ["Auraloom"],
        )

    def test_promotion_verification_failure_changes_nothing(self):
        current = make_bundle(os.path.join(self.tmp, "Auraloom"), "v2")
        staging = make_bundle(os.path.join(self.tmp, ".staging", "Auraloom"), "v3")
        os.remove(os.path.join(staging, "engine", "python", "python.exe"))

        with self.assertRaises(br.RetentionError):
            br.promote_bundle(staging, current)
        self.assertEqual(read_exe(current), "exe-v2")
        self.assertTrue(os.path.isdir(staging))


class KitPolicyEnforcementTest(unittest.TestCase):
    """build_kit.py не должен позволять обойти BUILD→STAGING→ROTATE."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="kit_policy_")
        self.root = os.path.join(self.tmp, "kits")
        os.makedirs(self.root)
        self.bundle = os.path.join(self.tmp, "bundle")
        os.makedirs(self.bundle)
        with open(os.path.join(self.bundle, "Auraloom.exe"), "wb") as fh:
            fh.write(b"exe")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_removed_flags_are_rejected(self):
        for argv in (["--out", os.path.join(self.tmp, "dated")],
                     ["--no-rotate"], ["--staging"],
                     ["--out", self.root, "--no-rotate"]):
            with self.subTest(argv=argv):
                with self.assertRaises(SystemExit) as ctx:
                    build_kit.main(["--bundle", self.bundle] + argv)
                self.assertEqual(ctx.exception.code, 2)

    def test_staging_path_is_fixed(self):
        self.assertEqual(
            os.path.abspath(build_kit.staging_dir()),
            os.path.abspath(os.path.join(br.KITS, br.STAGING_NAME)))
        self.assertEqual(br.STAGING_NAME, ".Auraloom-staging")

    def test_ephemeral_cannot_point_into_repository(self):
        with self.assertRaises(SystemExit):
            build_kit.validate_ephemeral(os.path.join(br.REPO, "build-tmp"))
        allowed = build_kit.validate_ephemeral(
            os.path.join(tempfile.gettempdir(), "auraloom-ephemeral-test"))
        self.assertTrue(os.path.isabs(allowed))

    def test_ephemeral_rejects_relative_path_into_repository(self):
        # Относительный путь нормализуется через realpath/abspath, поэтому
        # обход через `..` не должен обойти проверку.
        old_cwd = os.getcwd()
        try:
            os.chdir(os.path.join(br.REPO, "01-ПРОЕКТ"))
            with self.assertRaises(SystemExit):
                build_kit.validate_ephemeral(
                    os.path.join("..", "01-ПРОЕКТ", "build-tmp"))
        finally:
            os.chdir(old_cwd)

    def test_ephemeral_rejects_repo_root_itself(self):
        with self.assertRaises(SystemExit):
            build_kit.validate_ephemeral(br.REPO)

    def test_ephemeral_rejects_symlink_into_repository(self):
        link = os.path.join(tempfile.gettempdir(),
                            "auraloom-repo-link-test")
        try:
            if os.path.lexists(link):
                if os.path.isdir(link) and not os.path.islink(link):
                    shutil.rmtree(link)
                else:
                    os.remove(link)
            try:
                os.symlink(br.REPO, link, target_is_directory=True)
            except (OSError, NotImplementedError):
                self.skipTest("создание symlink недоступно в этом окружении")
            with self.assertRaises(SystemExit):
                build_kit.validate_ephemeral(
                    os.path.join(link, "build-tmp"))
        finally:
            if os.path.islink(link):
                os.remove(link)
            elif os.path.exists(link):
                shutil.rmtree(link, ignore_errors=True)

    def test_ephemeral_handles_cross_drive_paths(self):
        # На CI репозиторий и temp могут лежать на разных дисках. В этом
        # случае commonpath бросает ValueError; разрешённый внешний путь не
        # должен превращаться в ошибку, а запрещённый путь на другом диске
        # не должен считаться внутри репозитория.
        old_repo = build_kit.REPO
        try:
            build_kit.REPO = "D:/definitely-not-repo"
            allowed = build_kit.validate_ephemeral(
                os.path.join(tempfile.gettempdir(),
                             "auraloom-cross-drive-test"))
            self.assertTrue(os.path.isabs(allowed))
        finally:
            build_kit.REPO = old_repo

    def test_ephemeral_rejects_empty_and_non_temp_paths(self):
        for bad in ("", os.path.join("C:\\", "Windows"),
                    os.path.join(tempfile.gettempdir(), "..", "repo")):
            with self.subTest(path=bad):
                with self.assertRaises(SystemExit):
                    build_kit.validate_ephemeral(bad)
        # Путь, нормализующийся в temp, остаётся разрешённым.
        normalized = build_kit.validate_ephemeral(
            os.path.join(tempfile.gettempdir(), ".", "auraloom-normalized"))
        self.assertEqual(
            os.path.normcase(normalized),
            os.path.normcase(os.path.realpath(
                os.path.join(tempfile.gettempdir(), "auraloom-normalized"))))

    def test_reset_staging_replaces_previous_staging_only(self):
        staging = os.path.join(self.root, br.STAGING_NAME)
        os.makedirs(staging)
        with open(os.path.join(staging, "old.txt"), "w",
                  encoding="utf-8") as fh:
            fh.write("old")
        with mock.patch.object(br, "KITS", self.root):
            build_kit.reset_staging(staging)
        self.assertEqual(os.listdir(staging), [])

    def test_standard_build_uses_only_staging_and_rotates(self):
        calls = {}

        def fake_setup(out):
            calls["setup"] = out
            path = os.path.join(out, "Auraloom-Setup.exe")
            os.makedirs(out, exist_ok=True)
            with open(path, "wb") as fh:
                fh.write(b"setup")
            return path

        def fake_payload(bundle, out, version, reuse, edition="Test"):
            calls["payload"] = out
            return {"version": version, "required_space": 1,
                    "edition": edition}

        def fake_rotate(root, staging, force=False):
            calls["rotate"] = (root, staging)
            return {}

        with mock.patch.object(br, "KITS", self.root), \
                mock.patch.object(build_kit, "build_setup", fake_setup), \
                mock.patch.object(build_kit, "build_payload", fake_payload), \
                mock.patch.object(build_kit, "copy_tester_docs", lambda out: None), \
                mock.patch.object(build_kit, "write_kit_checksums",
                                  lambda out, manifest: None), \
                mock.patch.object(br, "rotate_kit", fake_rotate):
            rc = build_kit.main(["--bundle", self.bundle])

        self.assertEqual(rc, 0)
        staging = os.path.join(self.root, br.STAGING_NAME)
        self.assertEqual(calls["setup"], staging)
        self.assertEqual(calls["payload"], staging)
        self.assertEqual(calls["rotate"], (self.root, staging))
        # Никаких датированных каталогов в корне комплектов.
        self.assertEqual([n for n in os.listdir(self.root)
                          if os.path.isdir(os.path.join(self.root, n))],
                         [br.STAGING_NAME])


if __name__ == "__main__":
    unittest.main()
