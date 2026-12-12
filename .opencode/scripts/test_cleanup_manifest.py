#!/usr/bin/env python3
"""Harmless-sandbox tests for cleanup_manifest.py.

Run from the repository root:
    python .opencode/scripts/test_cleanup_manifest.py

Everything happens inside a temporary directory; no repository file is
touched. The last test proves that a protected path is refused even when the
manifest asks for it.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE / "cleanup_manifest.py"
WORKTREE = HERE.parent.parent


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    h.update(path.read_bytes())
    return h.hexdigest()


class CleanupManifestTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="auraloom-cleanup-test-")
        self.tmp = Path(self._tmp.name)
        self.sandbox = self.tmp / "sandbox"
        self.sandbox.mkdir()
        self.files = []
        for name, content in (("a.bin", b"aaa"), ("b.txt", b"bbbb")):
            p = self.sandbox / name
            p.write_bytes(content)
            self.files.append({"path": str(p), "kind": "file", "size": p.stat().st_size, "sha256": sha256(p)})
        self.manifest = self.tmp / "manifest.json"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def write_manifest(self, entries=None, roots=None) -> str:
        data = {
            "version": 1,
            "reason": "unit test sandbox",
            "allowed_roots": roots or [str(self.sandbox)],
            "entries": entries if entries is not None else self.files,
        }
        self.manifest.write_text(json.dumps(data), encoding="utf-8")
        return hashlib.sha256(self.manifest.read_bytes()).hexdigest()[:12]

    def run_script(self, *extra: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(SCRIPT), "--manifest", str(self.manifest), *extra],
            cwd=str(WORKTREE),
            capture_output=True,
            text=True,
            timeout=60,
        )

    def test_dry_run_deletes_nothing(self) -> None:
        self.write_manifest()
        res = self.run_script()
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertTrue(all(Path(f["path"]).exists() for f in self.files))

    def test_wrong_confirm_refused(self) -> None:
        self.write_manifest()
        res = self.run_script("--execute", "--confirm", "000000000000")
        self.assertEqual(res.returncode, 3)
        self.assertTrue(all(Path(f["path"]).exists() for f in self.files))

    def test_execute_with_token_deletes_exact_files(self) -> None:
        token = self.write_manifest()
        res = self.run_script("--execute", "--confirm", token)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertFalse(any(Path(f["path"]).exists() for f in self.files))

    def test_hash_mismatch_refused(self) -> None:
        bad = [dict(self.files[0], sha256="0" * 64)] + self.files[1:]
        self.write_manifest(entries=bad)
        res = self.run_script("--execute", "--confirm", "whatever")
        self.assertEqual(res.returncode, 3)
        self.assertIn("sha256 mismatch", res.stderr)
        self.assertTrue(all(Path(f["path"]).exists() for f in self.files))

    def test_outside_allowed_roots_refused(self) -> None:
        outside = self.tmp / "outside.bin"
        outside.write_bytes(b"x")
        entry = {"path": str(outside), "kind": "file", "size": 1, "sha256": sha256(outside)}
        self.write_manifest(entries=[entry])
        res = self.run_script()
        self.assertEqual(res.returncode, 3)
        self.assertIn("outside allowed_roots", res.stderr)

    def test_protected_path_refused(self) -> None:
        # A manifest that asks to delete a working-tree .env must be refused.
        env = WORKTREE / ".env"
        existed = env.exists()
        if not existed:
            env.write_text("FAKE=1", encoding="utf-8")
        try:
            entry = {"path": str(env), "kind": "file", "size": env.stat().st_size, "sha256": sha256(env)}
            self.write_manifest(entries=[entry], roots=[str(WORKTREE)])
            res = self.run_script()
            self.assertEqual(res.returncode, 3)
            self.assertIn("refused protected path", res.stderr)
        finally:
            if not existed and env.exists():
                env.unlink()


if __name__ == "__main__":
    unittest.main(verbosity=2)
