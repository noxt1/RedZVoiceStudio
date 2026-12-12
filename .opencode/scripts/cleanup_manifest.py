#!/usr/bin/env python3
"""Allowlist-manifest executor for approved cleanup in the Auraloom worktree.

The UI guard plugin blocks destructive shell commands. When a cleanup is
actually approved, it is executed through this script only, from an explicit
manifest that lists every file with its SHA-256 and size.

Manifest (JSON):

    {
      "version": 1,
      "reason": "why this cleanup is approved",
      "allowed_roots": ["B:/Auraloom-Wave-UI/tooling/.cleanup-staging"],
      "entries": [
        {"path": ".../old-cache/a.bin", "kind": "file",
         "sha256": "64 hex chars", "size": 1234},
        {"path": ".../old-cache", "kind": "empty-dir"}
      ]
    }

Safety properties:
  * dry-run by default; --execute and --confirm <token> are both required;
    token = first 12 hex chars of the manifest file SHA-256;
  * every path must be inside one of the manifest's allowed_roots;
  * hard-coded protected paths (Auraloom user data, archives, test builds,
    working builds, .git, licences, secrets, voice samples) are always
    refused, even if a manifest asks for them;
  * only regular files with a matching SHA-256 and size and empty
    directories are accepted - no recursive delete, no wildcards, no
    symlinks/junctions/reparse points;
  * git-tracked files are refused (remove them through git);
  * the whole manifest is validated before the first deletion; a mismatch
    aborts everything (fail closed);
  * every action is logged to .opencode/logs/cleanup-<timestamp>.log.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import hashlib
import json
import os
import stat
import subprocess
import sys
from pathlib import Path

PROTECTED_SEGMENTS = {
    "02-архив",
    "03-тестовый-exe",
    "04-сборки-для-тестеров",
    "05-комплект-для-тестеров",
    ".git",
    "licenses",
    "voice_samples",
    ".ecapa",
    "secrets",
    ".credentials",
}
PROTECTED_EXT_ALWAYS = {".exe", ".msi", ".dmg", ".pkg", ".zip"}
PROTECTED_EXT_CONTEXT = {
    ".wav", ".gguf", ".safetensors", ".ckpt", ".pt", ".pth", ".onnx",
    ".sqlite", ".db", ".pem", ".key", ".crt", ".pfx",
}


def _segments(path: Path) -> list[str]:
    return [p.lower() for p in path.parts if p not in ("", os.sep)]


def _inside(child: Path, root: Path) -> bool:
    try:
        child.resolve(strict=False).relative_to(root.resolve(strict=False))
        return True
    except ValueError:
        return False


def _is_reparse(path: Path) -> bool:
    try:
        st = os.lstat(path)
    except OSError:
        return False
    attrs = getattr(st, "st_file_attributes", 0)
    return bool(attrs & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0))


def protected_reason(path: Path, worktree: Path) -> str | None:
    """Return why a path may never be deleted by a manifest, or None."""
    p = path.resolve(strict=False)
    local = Path(os.environ.get("LOCALAPPDATA", ""))
    appdata = Path(os.environ.get("APPDATA", ""))
    for user_root in (local / "Auraloom", appdata / "Auraloom"):
        if str(user_root) and _inside(p, user_root):
            return f"Auraloom user data ({user_root})"

    segs = _segments(p)
    for seg in PROTECTED_SEGMENTS:
        if seg in segs:
            return f'protected directory "{seg}"'

    lowered = str(p).lower()
    if "onedir" in lowered or "auraloom-staging" in lowered or "\\package\\auraloom" in lowered:
        return "working build / ONEDIR package"
    if _inside(p, worktree) and ("build" in segs or "dist" in segs):
        return "working build output"

    name = p.name.lower()
    if name == ".env" or name.startswith(".env.") or name.endswith(".secrets"):
        return "secret/environment file"
    if name in {"reference.wav", "reference_test.wav"}:
        return "voice reference sample"

    ext = p.suffix.lower()
    if ext in PROTECTED_EXT_ALWAYS:
        return f"binary/build artifact ({ext})"
    if ext in PROTECTED_EXT_CONTEXT and not _inside(p, worktree):
        return f"user/model data outside the worktree ({ext})"
    return None


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def is_git_tracked(path: Path) -> bool:
    try:
        res = subprocess.run(
            ["git", "ls-files", "--error-unmatch", "--", str(path)],
            cwd=str(path.parent if path.parent.exists() else path),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=15,
        )
        return res.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def find_worktree() -> Path:
    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / ".git").exists() or (parent / ".opencode").is_dir():
            return parent
    return Path.cwd()


class ManifestError(Exception):
    pass


def load_manifest(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise ManifestError(f"cannot read manifest: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise ManifestError(f"manifest is not valid JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise ManifestError("manifest must be a JSON object")
    if data.get("version") != 1:
        raise ManifestError("manifest.version must be 1")
    roots = data.get("allowed_roots")
    if not isinstance(roots, list) or not roots:
        raise ManifestError("allowed_roots must be a non-empty list")
    entries = data.get("entries")
    if not isinstance(entries, list) or not entries:
        raise ManifestError("entries must be a non-empty list")
    return data


def validate(data: dict, worktree: Path) -> tuple[list[dict], list[dict]]:
    """Validate everything. Returns (files, empty_dirs). Deletes nothing."""
    roots = [Path(r) for r in data["allowed_roots"]]
    for root in roots:
        if not root.is_absolute():
            raise ManifestError(f"allowed root is not absolute: {root}")

    files: list[dict] = []
    dirs: list[dict] = []
    seen: set[str] = set()

    for raw in data["entries"]:
        if not isinstance(raw, dict):
            raise ManifestError("entry must be an object")
        p = Path(str(raw.get("path", "")))
        kind = raw.get("kind")
        if not str(p) or kind not in ("file", "empty-dir"):
            raise ManifestError(f"bad entry: {raw!r}")
        if not p.is_absolute():
            raise ManifestError(f"entry path is not absolute: {p}")
        key = os.path.normcase(str(p.resolve(strict=False)))
        if key in seen:
            raise ManifestError(f"duplicate entry: {p}")
        seen.add(key)

        if not any(_inside(p, root) for root in roots):
            raise ManifestError(f"entry is outside allowed_roots: {p}")
        reason = protected_reason(p, worktree)
        if reason:
            raise ManifestError(f"refused protected path ({reason}): {p}")
        if not p.exists():
            raise ManifestError(f"does not exist: {p}")
        if _is_reparse(p):
            raise ManifestError(f"refusing symlink/junction/reparse point: {p}")

        if kind == "file":
            if not p.is_file():
                raise ManifestError(f"not a regular file: {p}")
            if is_git_tracked(p):
                raise ManifestError(f"git-tracked file (remove through git): {p}")
            expected_hash = str(raw.get("sha256", "")).lower()
            expected_size = raw.get("size")
            if len(expected_hash) != 64 or any(c not in "0123456789abcdef" for c in expected_hash):
                raise ManifestError(f"file entry needs a 64-hex sha256: {p}")
            if not isinstance(expected_size, int) or expected_size < 0:
                raise ManifestError(f"file entry needs an integer size: {p}")
            if p.stat().st_size != expected_size:
                raise ManifestError(f"size mismatch: {p}")
            actual = sha256_of(p)
            if actual != expected_hash:
                raise ManifestError(f"sha256 mismatch: {p}")
            files.append({"path": p, "size": expected_size, "sha256": actual})
        else:
            if not p.is_dir():
                raise ManifestError(f"not a directory: {p}")
            if any(p.iterdir()):
                raise ManifestError(f"directory is not empty (files must be listed first): {p}")
            dirs.append({"path": p})

    dirs.sort(key=lambda e: len(e["path"].parts), reverse=True)
    return files, dirs


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--manifest", required=True, help="path to the allowlist manifest JSON")
    parser.add_argument("--execute", action="store_true", help="actually delete (default: dry run)")
    parser.add_argument("--confirm", default="", help="manifest token: first 12 hex of its sha256")
    parser.add_argument("--json", action="store_true", help="machine-readable summary")
    args = parser.parse_args(argv)

    worktree = find_worktree()
    manifest_path = Path(args.manifest).resolve()
    try:
        data = load_manifest(manifest_path)
        files, dirs = validate(data, worktree)
    except ManifestError as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 3

    token = hashlib.sha256(manifest_path.read_bytes()).hexdigest()[:12]
    mode = "EXECUTE" if args.execute else "DRY-RUN"
    print(f"{mode}: {len(files)} file(s), {len(dirs)} empty dir(s); manifest token {token}")
    for entry in files:
        print(f"  file {entry['size']:>10} B  {entry['sha256'][:12]}  {entry['path']}")
    for entry in dirs:
        print(f"  dir  {entry['path']}")
    if not args.execute:
        print("Dry run only. Re-run with --execute --confirm", token, "to delete exactly these entries.")
        return 0
    if args.confirm != token:
        print(f"REFUSED: --confirm must be {token} (the manifest token).", file=sys.stderr)
        return 3

    log_dir = worktree / ".opencode" / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    stamp = _dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    log_path = log_dir / f"cleanup-{stamp}.log"
    deleted = 0
    with log_path.open("w", encoding="utf-8") as log:
        log.write(f"# cleanup {stamp} manifest={manifest_path} token={token} reason={data.get('reason', '')}\n")
        for entry in files:
            p: Path = entry["path"]
            # Re-check identity immediately before deleting (TOCTOU).
            if _is_reparse(p) or p.stat().st_size != entry["size"] or sha256_of(p) != entry["sha256"]:
                log.write(f"ABORT identity changed: {p}\n")
                print(f"ABORT: identity changed, nothing further deleted: {p}", file=sys.stderr)
                return 1
            try:
                os.remove(p)
                deleted += 1
                log.write(f"deleted file size={entry['size']} sha256={entry['sha256']} {p}\n")
            except OSError as exc:
                log.write(f"ERROR {p}: {exc}\n")
                print(f"ERROR deleting {p}: {exc}", file=sys.stderr)
                return 1
        for entry in dirs:
            p = entry["path"]
            try:
                if any(p.iterdir()):
                    log.write(f"SKIP non-empty dir {p}\n")
                    continue
                os.rmdir(p)
                log.write(f"removed empty dir {p}\n")
            except OSError as exc:
                log.write(f"ERROR dir {p}: {exc}\n")
                print(f"ERROR removing {p}: {exc}", file=sys.stderr)
                return 1
    summary = {"deleted_files": deleted, "removed_dirs": len(dirs), "log": str(log_path), "token": token}
    print(json.dumps(summary, ensure_ascii=False) if args.json else f"Deleted {deleted} file(s) and {len(dirs)} dir(s). Log: {log_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
