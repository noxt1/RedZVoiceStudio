"""Zonos HF-ревизия: закреплённый SHA, отказ от чужой ревизии и от сети.

Загрузчик обязан брать ровно ревизию из commercial_release_profile.json
(`e39d30df...`), а не `refs/main` и не самый свежий снапшот. При несовпадении
— понятная ошибка; уже скачанные модели не удаляются, research-обход
разрешён только вне коммерческой редакции.
"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import release_policy as policy  # noqa: E402
import tts_backends as tb  # noqa: E402

REPO = tb.ENGINE_SPECS["zonos3-mini"]["repo"]
EXPECTED = tb.ZONOS3_HF_REVISION
OTHER = "f" * 40
_ENV_KEYS = ("HF_HUB_CACHE", "HUGGINGFACE_HUB_CACHE", "HF_HOME",
             "AURALOOM_EDITION", "AURALOOM_RELEASE", "AURALOOM_CHANNEL",
             "AURALOOM_STEAM", tb.ZONOS3_ALLOW_UNPINNED_ENV)


class SnapshotCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self._env = {key: os.environ.get(key) for key in _ENV_KEYS}
        for key in _ENV_KEYS:
            os.environ.pop(key, None)
        os.environ["HF_HUB_CACHE"] = os.path.join(self.tmp.name, "hub")
        self.addCleanup(self._restore)
        self.base = os.path.join(
            os.environ["HF_HUB_CACHE"], "models--" + REPO.replace("/", "--"))
        os.makedirs(os.path.join(self.base, "snapshots"))
        os.makedirs(os.path.join(self.base, "refs"))

    def _restore(self):
        for key, value in self._env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def _snapshot(self, rev, *, config=True, weights=True, text="x"):
        folder = os.path.join(self.base, "snapshots", rev)
        os.makedirs(folder, exist_ok=True)
        if config:
            with open(os.path.join(folder, "config.json"), "w",
                      encoding="utf-8") as fh:
                fh.write('{"model_type": "zonos3"}')
        if weights:
            with open(os.path.join(folder, "model.safetensors"), "wb") as fh:
                fh.write(b"w" * 32)
        with open(os.path.join(folder, "modeling_zonos3.py"), "w",
                  encoding="utf-8") as fh:
            fh.write(text)
        return folder

    def _main(self, rev):
        with open(os.path.join(self.base, "refs", "main"), "w",
                  encoding="utf-8") as fh:
            fh.write(rev + "\n")


class PinnedSnapshotTests(SnapshotCase):
    def test_expected_revision_accepted(self):
        folder = self._snapshot(EXPECTED)
        self.assertEqual(tb.hf_snapshot(REPO, EXPECTED), folder)
        self.assertEqual(tb.snapshot_revision(folder), EXPECTED)

    def test_other_revision_rejected(self):
        self._snapshot(OTHER)
        self._main(OTHER)
        self.assertEqual(tb.hf_snapshot(REPO, EXPECTED), "")
        # без пина старая логика по-прежнему видит этот снапшот
        self.assertNotEqual(tb.hf_snapshot(REPO), "")

    def test_refs_main_does_not_override_pin(self):
        expected = self._snapshot(EXPECTED)
        self._snapshot(OTHER)
        self._main(OTHER)
        self.assertEqual(tb.hf_snapshot(REPO, EXPECTED), expected)

    def test_incomplete_pinned_snapshot_rejected(self):
        self._snapshot(EXPECTED, weights=False)
        self.assertEqual(tb.hf_snapshot(REPO, EXPECTED), "")

    def test_missing_config_rejected(self):
        self._snapshot(EXPECTED, config=False)
        self.assertEqual(tb.hf_snapshot(REPO, EXPECTED), "")

    def test_no_network_fallback_on_mismatch(self):
        self._snapshot(OTHER)
        backend = tb.Zonos3Backend()
        with self.assertRaises(RuntimeError) as ctx:
            backend._resolve_snapshot()
        self.assertIn(EXPECTED, str(ctx.exception))
        self.assertIn("не подставляется", str(ctx.exception))
        self.assertEqual(backend.revision, "")


class FingerprintTests(SnapshotCase):
    def test_profile_pin_matches_loader_pin(self):
        import commercial_profile as cp
        profile = cp.load_profile(cp.PRODUCTION_PROFILE)
        comp = {c["id"]: c for c in profile["components"]}["zonos3-mini-hf"]
        self.assertEqual(comp["revision"], tb.ZONOS3_HF_REVISION)

    def test_critical_files_hashed_and_weights_sized(self):
        folder = self._snapshot(EXPECTED, text="remote code v1")
        fp = tb.snapshot_fingerprint(folder)
        self.assertEqual(fp["revision"], EXPECTED)
        self.assertIn("config.json", fp["files"])
        self.assertIn("modeling_zonos3.py", fp["files"])
        self.assertEqual(fp["weights"]["model.safetensors"], 32)
        again = tb.snapshot_fingerprint(folder)
        self.assertEqual(fp["files"], again["files"])
        with open(os.path.join(folder, "modeling_zonos3.py"), "w",
                  encoding="utf-8") as fh:
            fh.write("remote code v2")
        changed = tb.snapshot_fingerprint(folder)
        self.assertNotEqual(fp["files"]["modeling_zonos3.py"],
                            changed["files"]["modeling_zonos3.py"])


class BackendDiagnosticsTests(SnapshotCase):
    def test_revision_and_hashes_in_stats(self):
        self._snapshot(EXPECTED)
        backend = tb.Zonos3Backend()
        path = backend._resolve_snapshot()
        self.assertEqual(tb.snapshot_revision(path), EXPECTED)
        stats = backend.stats()
        self.assertEqual(stats["model_revision"], EXPECTED)
        self.assertEqual(stats["revision_policy"], "pinned")
        self.assertIn("config.json", stats["file_hashes"])

    def test_load_fails_before_imports_without_pinned_snapshot(self):
        backend = tb.Zonos3Backend()
        with self.assertRaises(RuntimeError):
            backend.load("reference.wav")

    def test_research_override_only_outside_commercial(self):
        self._snapshot(OTHER)
        self._main(OTHER)
        os.environ[tb.ZONOS3_ALLOW_UNPINNED_ENV] = "1"
        backend = tb.Zonos3Backend()
        path = backend._resolve_snapshot()
        self.assertEqual(tb.snapshot_revision(path), OTHER)
        self.assertEqual(backend.revision_policy, "unpinned-research")

        os.environ["AURALOOM_EDITION"] = policy.COMMERCIAL
        with self.assertRaises(RuntimeError):
            tb.Zonos3Backend()._resolve_snapshot()


if __name__ == "__main__":
    unittest.main()
