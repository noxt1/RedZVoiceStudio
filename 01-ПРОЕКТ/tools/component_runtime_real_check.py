#!/usr/bin/env python3
"""Manual, real-engine validation of component_runtime.RuntimeUpdater.

NOT part of CI and never auto-run: it needs a real Engine Runtime (~5.4 GB,
55k files), ~25 GB of scratch space on a second drive and tens of minutes.
It is a one-shot acceptance tool for the Engine Runtime component lifecycle
(see Documentation/AUDIT/COMPONENT_LIFECYCLE_GUI_INTEGRATION_REPORT_2026-12-07).

Every step records JSON evidence under ``<work>/evidence`` so the final report
can quote on-disk facts, not claims.  All writes stay under ``--work`` (which
must be on B:); the source engine is only ever opened read-only.

Steps (run in this order):

  facts    read-only snapshot of the source engine (file count/size, sampled
           SHA-256, python/torch/CUDA presence) and of the user-data roots
  copy     robocopy the engine to <work>/engine, then prove the copy faithful
           by comparing full-manifest digests of source and copy
  manifest build the full manifest via build_manifest() and re-verify every SHA
  update   harmless candidate -> RuntimeUpdater.apply -> COMMITTED; checks the
           old tree is kept until COMMIT, staging is cleaned, the committed
           tree verifies, and a live IPC ping (if it can be done safely)
  failure  candidate with a deliberately broken torch -> health FAIL -> real
           on-disk rollback; every SHA must equal the pre-update manifest
  crash    fault injection between activation and COMMIT, then recover() twice
           in brand-new processes (second one must be a no-op)
  facts --phase after
           re-snapshot source + user-data roots to prove nothing was modified
  summary  aggregate all evidence into SUMMARY.md

Usage:
  set PYTHONPATH=<repo>\\01-ПРОЕКТ\\tools
  python component_runtime_real_check.py --work B:\\Auraloom-BuildWork\\runtime-real-test facts --source "<engine>"
  python component_runtime_real_check.py --work B:\\Auraloom-BuildWork\\runtime-real-test copy
  ... manifest, update, failure, crash, facts --phase after, summary
  (--work goes before the subcommand; it defaults to the B: path above)

Exit code 0 means the step ran and its own checks passed; 1 means a check
failed; 2 means the step is UNVERIFIED (environment could not prove it).
"""

from __future__ import annotations

import argparse
import json
import os
import queue
import shutil
import subprocess
import sys
import threading
import time
import traceback
from datetime import datetime, timezone

try:
    import component_runtime as cr
except ImportError as exc:  # pragma: no cover - manual tool guard
    raise SystemExit(
        "component_runtime is not importable; put the repo 01-ПРОЕКТ/tools on "
        "PYTHONPATH (component_runtime.py and packaging_rules.py live there)") from exc

DEFAULT_WORK = r"B:\Auraloom-BuildWork\runtime-real-test"
DEFAULT_SOURCE = (r"C:\Users\cyril\Downloads\123\redz_mx_soundboard"
                  r"\03-ТЕСТОВЫЙ-EXE\Auraloom\engine")
LIVE_TRANSLATE = "live_translate.py"  # resolved from the repo tools dir


# ---------------------------------------------------------------------------
# Small filesystem / evidence helpers
# ---------------------------------------------------------------------------
def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def ensure_work(work: str) -> str:
    work = os.path.abspath(work)
    if os.path.splitdrive(work)[0].upper() != "B:":
        raise SystemExit(f"refusing to work outside B: (got {work})")
    os.makedirs(work, exist_ok=True)
    return work


def evidence_dir(work: str) -> str:
    path = os.path.join(work, "evidence")
    os.makedirs(path, exist_ok=True)
    return path


def write_json(work: str, name: str, payload) -> str:
    path = os.path.join(evidence_dir(work), name)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=1, sort_keys=True)
    os.replace(tmp, path)
    return path


def read_json(work: str, name: str):
    path = os.path.join(evidence_dir(work), name)
    if not os.path.isfile(path):
        return None
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def tree_stats(root: str) -> dict:
    files = 0
    total = 0
    for base, _dirs, names in os.walk(root):
        for name in names:
            try:
                total += os.path.getsize(os.path.join(base, name))
                files += 1
            except OSError:
                pass
    return {"files": files, "bytes": total}


def file_sample(root: str, count: int = 60, max_size: int = 8 * 1024 * 1024) -> dict:
    """Deterministic spread sample of small files (SHA-256), spans the tree."""
    paths = []
    for base, dirs, names in os.walk(root):
        dirs.sort()
        for name in sorted(names):
            full = os.path.join(base, name)
            try:
                if os.path.getsize(full) <= max_size:
                    paths.append(full)
            except OSError:
                pass
    step = max(1, len(paths) // max(1, count))
    return {os.path.relpath(p, root): cr.sha256_file(p)
            for p in paths[::step][:count]}


def user_roots_snapshot() -> dict:
    snap = {}
    for root in cr.default_user_data_roots():
        entry = {"path": root, "exists": os.path.isdir(root)}
        if entry["exists"]:
            names = os.listdir(root)
            entry["entries"] = len(names)
            entry["max_mtime_ns"] = max(
                (os.stat(os.path.join(root, n)).st_mtime_ns for n in names),
                default=0)
        snap[root] = entry
    return snap


def disk_free(path: str) -> int:
    return shutil.disk_usage(path).free


def record_ledger(work: str, op: str) -> None:
    line = {"op": op, "at": utc_now(), "free_bytes_B": disk_free(work),
            "work_bytes": tree_stats(work)["bytes"]}
    with open(os.path.join(evidence_dir(work), "ledger.jsonl"), "a",
              encoding="utf-8") as fh:
        fh.write(json.dumps(line, ensure_ascii=False) + "\n")


# ---------------------------------------------------------------------------
# Copying and sandboxed execution
# ---------------------------------------------------------------------------
def robocopy(src: str, dst: str) -> int:
    os.makedirs(dst, exist_ok=True)
    cmd = ["robocopy", src, dst, "/E", "/COPY:DAT", "/DCOPY:DAT",
           "/R:2", "/W:2", "/NFL", "/NDL", "/NJH", "/NJS", "/NP", "/MT:8"]
    proc = subprocess.run(cmd, capture_output=True)
    if proc.returncode >= 8:
        raise RuntimeError(f"robocopy failed ({proc.returncode}): {src} -> {dst}")
    return proc.returncode


def copy_tree(src: str, dst: str) -> int:
    """Fresh robocopy copy; an existing destination is removed first."""
    if os.path.exists(dst):
        shutil.rmtree(dst)
    return robocopy(src, dst)


def sandbox_env(work: str) -> dict:
    base = os.path.join(work, "sandbox")
    paths = {
        "TEMP": os.path.join(base, "temp"),
        "TMP": os.path.join(base, "temp"),
        "HF_HOME": os.path.join(base, "hf"),
        "HF_HUB_CACHE": os.path.join(base, "hf", "hub"),
        "HUGGINGFACE_HUB_CACHE": os.path.join(base, "hf", "hub"),
        "TORCH_HOME": os.path.join(base, "torch"),
        "XDG_CACHE_HOME": os.path.join(base, "xdg"),
        "USERPROFILE": os.path.join(base, "profile"),
        "LOCALAPPDATA": os.path.join(base, "localappdata"),
        "APPDATA": os.path.join(base, "appdata"),
    }
    for path in set(paths.values()):
        os.makedirs(path, exist_ok=True)
    env = dict(paths)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env


def runtime_env(runtime_root: str, work: str) -> dict:
    """Environment for the runtime interpreter: its site-packages, no host
    PYTHONPATH, and every cache/home redirected into the B: sandbox."""
    env = cr._runtime_env(runtime_root)  # same semantics as health_check_imports
    sites = cr._runtime_site_packages(runtime_root)
    if sites:
        env["PYTHONPATH"] = os.pathsep.join(sites)
    else:
        env.pop("PYTHONPATH", None)
    env.update(sandbox_env(work))
    return env


def health_check(work: str, timeout_s: float = 300.0):
    """The health check required by the task: import numpy and torch with the
    *runtime* interpreter and print the torch version, under a hard timeout."""

    def check(ctx):
        started = time.time()
        root = ctx["runtime_root"]
        python = cr.find_runtime_python(root)
        if not python:
            return cr.RuntimeHealth("FAIL", "runtime has no python interpreter")
        env = runtime_env(root, work)
        code = "import numpy, torch; print(torch.__version__)"
        try:
            proc = subprocess.run([python, "-B", "-c", code],
                                  capture_output=True, text=True,
                                  timeout=timeout_s, env=env,
                                  cwd=env["TEMP"])
        except subprocess.TimeoutExpired:
            return cr.RuntimeHealth(
                "FAIL", f"import check timed out after {timeout_s}s",
                {"python": python, "timeout_s": timeout_s},
                time.time() - started)
        except OSError as exc:
            return cr.RuntimeHealth("FAIL", f"cannot start {python}: {exc}",
                                    {"python": python}, time.time() - started)
        out = (proc.stdout or "").strip()
        err = (proc.stderr or "").strip()[-500:]
        ok = proc.returncode == 0
        detail = f"exit={proc.returncode}"
        if out:
            detail += f" torch={out.splitlines()[-1]}"
        if err:
            detail += f" stderr={err}"
        return cr.RuntimeHealth(
            "PASS" if ok else "FAIL", detail,
            {"python": python, "returncode": proc.returncode,
             "stdout": out[-300:], "stderr": err},
            time.time() - started)

    return check


def ipc_ping(work: str, runtime_root: str, script: str,
             timeout_s: float = 240.0) -> dict:
    """Start live_translate.py with the runtime python, send one ping, expect a
    pong, then quit.  Never loads a model; every cache is redirected."""
    started = time.time()
    python = cr.find_runtime_python(runtime_root)
    if not python or not os.path.isfile(python):
        return {"status": "UNVERIFIED", "detail": "runtime interpreter missing"}
    if not os.path.isfile(script):
        return {"status": "UNVERIFIED", "detail": f"script missing: {script}"}
    env = runtime_env(runtime_root, work)
    proc = subprocess.Popen(
        [python, "-B", script], stdin=subprocess.PIPE,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
        encoding="utf-8", errors="replace", env=env, cwd=env["TEMP"])
    lines: "queue.Queue" = queue.Queue()

    def _reader() -> None:
        for line in proc.stdout:
            lines.put(line)
        lines.put(None)

    threading.Thread(target=_reader, name="ipc-reader", daemon=True).start()
    pong = None
    tail = []
    try:
        proc.stdin.write(json.dumps({"cmd": "ping", "id": 1}) + "\n")
        proc.stdin.flush()
        while time.time() - started < timeout_s:
            try:
                line = lines.get(timeout=5.0)
            except queue.Empty:
                if proc.poll() is not None:
                    break
                continue
            if line is None:
                break
            tail = (tail + [line.rstrip()])[-12:]
            try:
                msg = json.loads(line)
            except ValueError:
                continue
            if isinstance(msg, dict) and msg.get("event") == "pong":
                pong = msg
                break
    except OSError:
        pass
    finally:
        try:
            proc.stdin.write(json.dumps({"cmd": "quit"}) + "\n")
            proc.stdin.flush()
        except OSError:
            pass
        try:
            proc.wait(timeout=20)
        except subprocess.TimeoutExpired:
            proc.kill()
            try:
                proc.wait(timeout=20)
            except subprocess.TimeoutExpired:
                pass
    elapsed = round(time.time() - started, 1)
    if pong is not None:
        return {"status": "PASS", "detail": "pong received",
                "pong": pong, "elapsed_s": elapsed}
    return {"status": "UNVERIFIED",
            "detail": (f"no pong within {timeout_s}s; last output: "
                       + " | ".join(tail[-4:])[-400:]),
            "returncode": proc.returncode, "elapsed_s": elapsed}


def tools_script(name: str) -> str:
    here = os.path.dirname(os.path.abspath(__file__))
    candidate = os.path.join(here, name)
    if os.path.isfile(candidate):
        return candidate
    for entry in os.environ.get("PYTHONPATH", "").split(os.pathsep):
        path = os.path.join(entry, name)
        if entry and os.path.isfile(path):
            return path
    return candidate


# ---------------------------------------------------------------------------
# Steps
# ---------------------------------------------------------------------------
def step_facts(args) -> dict:
    work = ensure_work(args.work)
    phase = args.phase
    source = os.path.abspath(args.source)
    if not os.path.isdir(source):
        raise SystemExit(f"source engine not found: {source}")
    stats = tree_stats(source)
    sample = file_sample(source)
    payload = {
        "phase": phase, "at": utc_now(), "source": source,
        "tree": stats, "sample": sample,
        "b_free_bytes": disk_free(work),
        "user_roots": user_roots_snapshot(),
    }
    if phase == "before":
        # read-only presence facts (no execution of the source interpreter)
        torch_version = ""
        cuda = ""
        version_py = os.path.join(source, "Lib", "site-packages", "torch",
                                 "version.py")
        if os.path.isfile(version_py):
            with open(version_py, "r", encoding="utf-8", errors="replace") as fh:
                for line in fh:
                    if line.startswith("__version__"):
                        torch_version = line.split("=", 1)[1].strip().strip("'\"")
                    elif line.startswith("cuda:"):
                        cuda = line.split("=", 1)[1].strip().strip("'\"")
        torch_lib = os.path.join(source, "Lib", "site-packages", "torch", "lib")
        cuda_dlls = []
        if os.path.isdir(torch_lib):
            cuda_dlls = sorted(n for n in os.listdir(torch_lib)
                               if "cuda" in n.lower() or "cudnn" in n.lower())
        package_info = {}
        info_path = os.path.join(source, "python", "package_info.json")
        if os.path.isfile(info_path):
            with open(info_path, "r", encoding="utf-8", errors="replace") as fh:
                try:
                    package_info = json.load(fh)
                except ValueError:
                    package_info = {}
        separate = None
        try:
            cr.assert_runtime_root_separate(os.path.join(work, "engine"))
            separate = True
        except cr.RuntimeUserDataError as exc:
            separate = f"overlap: {exc}"
        payload.update({
            "python_dll_312": os.path.isfile(
                os.path.join(source, "python", "python312.dll")),
            "package_info": package_info,
            "torch_version_file": torch_version,
            "torch_cuda": cuda,
            "torch_cuda_dlls": cuda_dlls[:10],
            "runtime_root_separate_from_user_data": separate,
        })
    else:
        before = read_json(work, "facts_before.json") or {}
        copy_ev = read_json(work, "copy.json") or {}
        b_sample, b_tree = before.get("sample") or {}, before.get("tree") or {}
        equal = sum(1 for key, value in sample.items()
                    if b_sample.get(key) == value)
        differs = sorted(key for key, value in sample.items()
                         if b_sample.get(key) != value)
        payload.update({
            "sample_total": len(sample), "sample_equal": equal,
            "sample_differs": differs,
            "tree_identical": stats == b_tree,
            "tree_before": b_tree, "tree_after": stats,
            "user_roots_identical": (user_roots_snapshot()
                                     == before.get("user_roots")),
            "manifest_digest_before": copy_ev.get("source_manifest_digest"),
            "manifest_digest_after": None,
            "manifest_digest_equal": None,
        })
        # Full re-identification of the shipped file set: strongest proof.
        # The shipped path is a junction; identify the resolved real tree.
        manifest = cr.build_manifest(os.path.realpath(source))
        payload["manifest_digest_after"] = manifest.digest()
        payload["manifest_digest_equal"] = (
            payload["manifest_digest_after"] == payload["manifest_digest_before"]
            if payload["manifest_digest_before"] else None)
    write_json(work, f"facts_{phase}.json", payload)
    return {key: payload[key] for key in (
        "phase", "source", "tree", "b_free_bytes") if key in payload}


def step_copy(args) -> dict:
    work = ensure_work(args.work)
    source = os.path.abspath(args.source)
    engine = os.path.join(work, "engine")
    manifest_dir = os.path.join(work, "manifests")
    os.makedirs(manifest_dir, exist_ok=True)
    rc = copy_tree(source, engine)
    # The shipped engine may be reached through a junction (it is: 03-... is a
    # junction to 02-АРХИВ\Auraloom-previous\engine).  build_manifest refuses a
    # link root on purpose, so identify the resolved real tree - read-only.
    source_real = os.path.realpath(source)
    source_manifest = cr.build_manifest(source_real)     # read-only on C:
    installed_manifest = cr.build_manifest(engine)
    source_manifest.save(os.path.join(manifest_dir, "source_manifest.json"))
    installed_manifest.save(os.path.join(manifest_dir, "installed_manifest.json"))
    python = cr.find_runtime_python(engine)
    version = ""
    if python:
        proc = subprocess.run([python, "--version"], capture_output=True,
                              text=True, timeout=60)
        version = (proc.stdout or proc.stderr or "").strip()
    payload = {
        "at": utc_now(), "source": source, "source_realpath": source_real,
        "engine": engine, "robocopy_exit": rc,
        "source_manifest_digest": source_manifest.digest(),
        "installed_manifest_digest": installed_manifest.digest(),
        "digests_equal": source_manifest.digest() == installed_manifest.digest(),
        "manifest_files": len(installed_manifest.files),
        "manifest_bytes": installed_manifest.total_size,
        "python_version": version,
        "required_paths": len(installed_manifest.required_paths),
    }
    write_json(work, "copy.json", payload)
    return payload


def step_manifest(args) -> dict:
    work = ensure_work(args.work)
    engine = os.path.join(work, "engine")
    manifest = cr.RuntimeManifest.load(
        os.path.join(work, "manifests", "installed_manifest.json"))
    started = time.time()
    verification = cr.verify_manifest(engine, manifest)
    payload = {
        "at": utc_now(), "ok": verification.ok,
        "files_in_manifest": len(manifest.files),
        "files_on_disk": verification.file_count,
        "checked_bytes": verification.checked_bytes,
        "missing": len(verification.missing),
        "changed": len(verification.changed),
        "extra": len(verification.extra),
        "details": dict(list(verification.details.items())[:20]),
        "elapsed_s": round(time.time() - started, 1),
        "manifest_digest": manifest.digest(),
    }
    write_json(work, "manifest_verify.json", payload)
    return payload


def _current_manifest(work: str) -> cr.RuntimeManifest:
    path = os.path.join(work, "manifests", "current_manifest.json")
    if os.path.isfile(path):
        return cr.RuntimeManifest.load(path)
    return cr.RuntimeManifest.load(
        os.path.join(work, "manifests", "installed_manifest.json"))


def _save_current(work: str, manifest: cr.RuntimeManifest) -> None:
    manifest.save(os.path.join(work, "manifests", "current_manifest.json"))


def _transaction_dirs(work: str) -> list:
    root = os.path.join(work, ".auraloom-runtime-tx", "transactions")
    if not os.path.isdir(root):
        return []
    return sorted(os.listdir(root))


def _dir_state(engine: str) -> dict:
    parent = os.path.dirname(engine)
    base = os.path.basename(engine)
    siblings = []
    if os.path.isdir(parent):
        siblings = sorted(n for n in os.listdir(parent)
                          if n.startswith(base + ".staged-")
                          or n.startswith(base + ".failed-")
                          or n == base + ".previous")
    return {"runtime": os.path.isdir(engine),
            "previous": os.path.isdir(engine + ".previous"),
            "siblings": siblings}


def step_update(args) -> dict:
    work = ensure_work(args.work)
    engine = os.path.join(work, "engine")
    current = _current_manifest(work)
    candidate = os.path.join(work, "candidate_ok")
    rc = copy_tree(engine, candidate)
    marker_rel = "Lib/site-packages/auraloom_runtime_marker.py"
    marker_path = os.path.join(candidate, marker_rel.replace("/", os.sep))
    os.makedirs(os.path.dirname(marker_path), exist_ok=True)
    with open(marker_path, "w", encoding="utf-8") as fh:
        fh.write("AURALOOM_RUNTIME_MARKER = 'real-engine-check-ok'\n")
    candidate_manifest = cr.build_manifest(candidate, revision="real-check-ok")
    candidate_manifest.save(os.path.join(work, "manifests",
                                         "candidate_ok_manifest.json"))
    observations = []

    def observe(point):
        state = _dir_state(engine)
        state["point"] = point
        observations.append(state)

    updater = cr.RuntimeUpdater(
        engine, current_manifest=current,
        python_timeout_s=args.health_timeout, fault_hook=observe)
    txid = "real-check-update-" + time.strftime("%Y%m%d-%H%M%S")
    started = time.time()
    result = updater.apply(
        candidate, candidate_manifest,
        compatibility_hook=lambda ctx: True,
        health_checks=[health_check(work, args.health_timeout)],
        stage_action="copy",
        transaction_id=txid)
    elapsed = round(time.time() - started, 1)
    marker_file = os.path.join(work, ".auraloom-runtime-tx", "transactions",
                               txid, "marker.json")
    marker_state = ""
    if os.path.isfile(marker_file):
        with open(marker_file, "r", encoding="utf-8") as fh:
            marker_state = str(json.load(fh).get("state") or "")
    by_point = {item["point"]: item for item in observations}
    post_verification = cr.verify_manifest(engine, candidate_manifest)
    ipc = ipc_ping(work, engine, tools_script(LIVE_TRANSLATE),
                   timeout_s=args.ipc_timeout)
    stage_names = [stage.get("name") for stage in result.stages]
    health_stage = next((stage for stage in result.stages
                         if stage.get("name") == "health:0"), {})
    checks = {
        "apply_committed": result.ok and result.status == "COMMITTED",
        "stage_activation_renames": (
            "activate:old_moved" in stage_names
            and "activate:new_tree" in stage_names),
        "old_missing_after_first_rename": (
            by_point.get("after_old_moved", {}).get("runtime") is False
            and by_point.get("after_old_moved", {}).get("previous") is True),
        "new_active_after_second_rename": (
            by_point.get("after_activate", {}).get("runtime") is True
            and by_point.get("after_activate", {}).get("previous") is True),
        "old_kept_until_commit": (
            by_point.get("before_commit", {}).get("previous") is True),
        "previous_removed_after_commit": not os.path.isdir(engine + ".previous"),
        "staging_cleaned": not any(name.startswith("engine.staged-")
                                   for name in _dir_state(engine)["siblings"]),
        "marker_cleaned": marker_state == "CLEANED",
        "health_passed": str(health_stage.get("status")) == "PASS",
        "post_commit_manifest_verifies": post_verification.ok,
    }
    payload = {
        "at": utc_now(), "elapsed_s": elapsed, "robocopy_exit": rc,
        "transaction_id": txid,
        "status": result.status, "ok": result.ok,
        "error": result.error, "rollback_ok": result.rollback_ok,
        "cleanup_deferred": result.cleanup_deferred,
        "stages": result.stages,
        "observations": observations,
        "marker_state": marker_state,
        "transaction_dirs": _transaction_dirs(work),
        "post_commit_verification": {
            "ok": post_verification.ok,
            "file_count": post_verification.file_count,
            "missing": len(post_verification.missing),
            "changed": len(post_verification.changed),
            "extra": len(post_verification.extra),
            "extra_sample": post_verification.extra[:10],
        },
        "health_stage": health_stage,
        "ipc": ipc,
        "checks": checks,
        "passed": all(checks.values()),
    }
    write_json(work, "update.json", payload)
    if result.ok:
        _save_current(work, candidate_manifest)
    return {key: payload[key] for key in (
        "status", "ok", "elapsed_s", "marker_state", "checks", "passed",
        "ipc")}


def step_failure(args) -> dict:
    work = ensure_work(args.work)
    engine = os.path.join(work, "engine")
    current = _current_manifest(work)
    candidate = os.path.join(work, "candidate_bad")
    rc = copy_tree(engine, candidate)
    broken_rel = "Lib/site-packages/torch/__init__.py"
    broken_path = os.path.join(candidate, broken_rel.replace("/", os.sep))
    original_sha = cr.sha256_file(broken_path)
    with open(broken_path, "w", encoding="utf-8") as fh:
        fh.write("raise ImportError('Auraloom real-check: deliberately broken "
                 "torch candidate')\n")
    broken_sha = cr.sha256_file(broken_path)
    candidate_manifest = cr.build_manifest(candidate, revision="real-check-bad")
    candidate_manifest.save(os.path.join(work, "manifests",
                                         "candidate_bad_manifest.json"))
    updater = cr.RuntimeUpdater(
        engine, current_manifest=current,
        python_timeout_s=args.health_timeout)
    txid = "real-check-failure-" + time.strftime("%Y%m%d-%H%M%S")
    started = time.time()
    result = updater.apply(
        candidate, candidate_manifest,
        compatibility_hook=lambda ctx: True,
        health_checks=[health_check(work, args.health_timeout)],
        stage_action="copy", transaction_id=txid)
    elapsed = round(time.time() - started, 1)
    marker_file = os.path.join(work, ".auraloom-runtime-tx", "transactions",
                               txid, "marker.json")
    marker_state = ""
    if os.path.isfile(marker_file):
        with open(marker_file, "r", encoding="utf-8") as fh:
            marker_state = str(json.load(fh).get("state") or "")
    verification = cr.verify_manifest(engine, current)
    restored_sha = ""
    restored_path = os.path.join(engine, broken_rel.replace("/", os.sep))
    if os.path.isfile(restored_path):
        restored_sha = cr.sha256_file(restored_path)
    state = _dir_state(engine)
    failed_dirs = [name for name in state["siblings"]
                   if name.startswith("engine.failed-")]
    checks = {
        "status_rolled_back": result.status == "ROLLED_BACK",
        "rollback_ok": result.rollback_ok is True,
        "runtime_restored_manifest_ok": verification.ok,
        "all_files_match": (
            verification.ok and not verification.missing
            and not verification.changed and not verification.extra),
        "file_count_matches": verification.file_count == len(current.files),
        "broken_file_restored": restored_sha == original_sha,
        "previous_gone": not state["previous"],
        "failed_trees_cleaned": not failed_dirs,
        "staging_cleaned": not any(n.startswith("engine.staged-")
                                   for n in state["siblings"]),
        "marker_rolled_back": marker_state == "ROLLED_BACK",
    }
    payload = {
        "at": utc_now(), "elapsed_s": elapsed, "robocopy_exit": rc,
        "transaction_id": txid,
        "status": result.status, "ok": result.ok, "error": result.error,
        "rollback_ok": result.rollback_ok,
        "rollback_detail": result.rollback_detail,
        "stages": result.stages,
        "marker_state": marker_state,
        "broken_file": {"relpath": broken_rel,
                        "original_sha256": original_sha,
                        "broken_sha256": broken_sha,
                        "restored_sha256": restored_sha},
        "restored_verification": {
            "ok": verification.ok,
            "file_count": verification.file_count,
            "checked_bytes": verification.checked_bytes,
            "missing": len(verification.missing),
            "changed": len(verification.changed),
            "extra": len(verification.extra),
        },
        "checks": checks, "passed": all(checks.values()),
    }
    write_json(work, "failure.json", payload)
    return {key: payload[key] for key in (
        "status", "rollback_ok", "marker_state", "checks", "passed")}


class SimulatedCrash(BaseException):
    """Process-death stand-in: not an Exception, so apply() must not catch it."""


def step_crash(args) -> dict:
    work = ensure_work(args.work)
    engine = os.path.join(work, "engine")
    current = _current_manifest(work)
    candidate = os.path.join(work, "candidate_crash")
    rc = copy_tree(engine, candidate)
    marker_rel = "Lib/site-packages/auraloom_runtime_marker_crash.py"
    marker_path = os.path.join(candidate, marker_rel.replace("/", os.sep))
    os.makedirs(os.path.dirname(marker_path), exist_ok=True)
    with open(marker_path, "w", encoding="utf-8") as fh:
        fh.write("AURALOOM_RUNTIME_MARKER = 'real-engine-check-crash'\n")
    candidate_manifest = cr.build_manifest(candidate, revision="real-check-crash")
    candidate_manifest.save(os.path.join(work, "manifests",
                                         "candidate_crash_manifest.json"))
    observations = []

    def crash_hook(point):
        state = _dir_state(engine)
        state["point"] = point
        observations.append(state)
        if point == "before_commit":
            raise SimulatedCrash(point)

    updater = cr.RuntimeUpdater(
        engine, current_manifest=current,
        python_timeout_s=args.health_timeout, fault_hook=crash_hook)
    txid = "real-check-crash-" + time.strftime("%Y%m%d-%H%M%S")
    crashed = False
    error = ""
    started = time.time()
    try:
        updater.apply(
            candidate, candidate_manifest,
            compatibility_hook=lambda ctx: True,
            health_checks=[health_check(work, args.health_timeout)],
            stage_action="copy",
            transaction_id=txid)
    except SimulatedCrash:
        crashed = True
    except BaseException as exc:  # noqa: BLE001 - recorded, not swallowed
        error = f"{type(exc).__name__}: {exc}"
    elapsed = round(time.time() - started, 1)
    marker_file = os.path.join(work, ".auraloom-runtime-tx", "transactions",
                               txid, "marker.json")
    marker_state_at_crash = ""
    if os.path.isfile(marker_file):
        with open(marker_file, "r", encoding="utf-8") as fh:
            marker_state_at_crash = str(json.load(fh).get("state") or "")
    state_at_crash = _dir_state(engine)

    # recover() in brand-new processes - the crash state must not rely on
    # anything still in memory.
    recoveries = []
    for attempt in (1, 2):
        proc = subprocess.run(
            [sys.executable, os.path.abspath(__file__), "--work", work,
             "recover"], capture_output=True, text=True, timeout=3600,
            env=os.environ.copy())
        payload = {}
        for line in reversed((proc.stdout or "").strip().splitlines()):
            try:
                payload = json.loads(line)
                break
            except ValueError:
                continue
        recoveries.append({"attempt": attempt,
                           "returncode": proc.returncode,
                           "result": payload,
                           "stderr_tail": (proc.stderr or "").strip()[-300:]})
    marker_state_after = ""
    if os.path.isfile(marker_file):
        with open(marker_file, "r", encoding="utf-8") as fh:
            marker_state_after = str(json.load(fh).get("state") or "")
    verification = cr.verify_manifest(engine, current)
    final_state = _dir_state(engine)
    failed_dirs = [n for n in final_state["siblings"]
                   if n.startswith("engine.failed-")]
    first_actions = len((recoveries[0]["result"] or {}).get("actions") or [])
    second_actions = len((recoveries[1]["result"] or {}).get("actions") or [])
    checks = {
        "crash_raised": crashed,
        "crash_inside_window": marker_state_at_crash == "ACTIVATED",
        "old_tree_present_at_crash": state_at_crash["previous"],
        "new_tree_active_at_crash": state_at_crash["runtime"],
        "recover1_did_work": first_actions == 1,
        "recover1_ok": bool(((recoveries[0]["result"] or {}).get("actions")
                             or [{}])[0].get("ok")),
        "recover2_noop": second_actions == 0,
        "runtime_restored_manifest_ok": verification.ok,
        "previous_gone": not final_state["previous"],
        "failed_trees_cleaned": not failed_dirs,
        "marker_rolled_back": marker_state_after == "ROLLED_BACK",
    }
    payload = {
        "at": utc_now(), "elapsed_s": elapsed, "robocopy_exit": rc,
        "transaction_id": txid,
        "error": error,
        "marker_state_at_crash": marker_state_at_crash,
        "state_at_crash": state_at_crash,
        "observations": observations,
        "recoveries": recoveries,
        "marker_state_after": marker_state_after,
        "final_verification": {
            "ok": verification.ok,
            "file_count": verification.file_count,
            "missing": len(verification.missing),
            "changed": len(verification.changed),
            "extra": len(verification.extra),
        },
        "checks": checks, "passed": all(checks.values()),
    }
    write_json(work, "crash.json", payload)
    return {key: payload[key] for key in (
        "marker_state_at_crash", "marker_state_after", "checks", "passed")}


def step_recover(args) -> int:
    work = ensure_work(args.work)
    engine = os.path.join(work, "engine")
    updater = cr.RuntimeUpdater(engine)
    result = updater.recover()
    print(json.dumps(result.to_dict(), ensure_ascii=False, sort_keys=True))
    return 0


def step_summary(args) -> dict:
    work = ensure_work(args.work)
    files = ["facts_before", "copy", "manifest_verify", "update", "failure",
             "crash", "facts_after"]
    evidence = {name: read_json(work, name + ".json") for name in files}
    ledger = []
    ledger_path = os.path.join(evidence_dir(work), "ledger.jsonl")
    if os.path.isfile(ledger_path):
        with open(ledger_path, "r", encoding="utf-8") as fh:
            ledger = [json.loads(line) for line in fh if line.strip()]
    peak_work = max((item["work_bytes"] for item in ledger), default=0)
    min_free = min((item["free_bytes_B"] for item in ledger), default=0)
    summary = {
        "at": utc_now(),
        "peak_work_bytes": peak_work,
        "min_free_bytes_B": min_free,
        "evidence_present": {name: value is not None
                             for name, value in evidence.items()},
        "update_passed": (evidence.get("update") or {}).get("passed"),
        "failure_passed": (evidence.get("failure") or {}).get("passed"),
        "crash_passed": (evidence.get("crash") or {}).get("passed"),
        "manifest_ok": (evidence.get("manifest_verify") or {}).get("ok"),
        "copy_digests_equal": (evidence.get("copy") or {}).get("digests_equal"),
        "source_unchanged": {
            key: (evidence.get("facts_after") or {}).get(key)
            for key in ("sample_equal", "sample_total", "tree_identical",
                        "manifest_digest_equal", "user_roots_identical")},
        "ipc_status": ((evidence.get("update") or {}).get("ipc") or {}).get("status"),
    }
    write_json(work, "summary.json", summary)
    lines = ["# Component Runtime real-engine check", "",
             f"- generated: {summary['at']}",
             f"- peak work-dir size: {peak_work / 1e9:.2f} GB",
             f"- minimum B: free: {min_free / 1e9:.2f} GB",
             f"- manifest verify: {summary['manifest_ok']}",
             f"- source/copy manifest digests equal: {summary['copy_digests_equal']}",
             f"- update: {summary['update_passed']}",
             f"- failure/rollback: {summary['failure_passed']}",
             f"- crash/recover: {summary['crash_passed']}",
             f"- IPC ping: {summary['ipc_status']}",
             f"- source unchanged: {summary['source_unchanged']}", ""]
    with open(os.path.join(evidence_dir(work), "SUMMARY.md"), "w",
              encoding="utf-8") as fh:
        fh.write("\n".join(lines))
    return summary


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Manual real-engine validation of RuntimeUpdater "
                    "(never run in CI).")
    parser.add_argument("--work", default=DEFAULT_WORK)
    sub = parser.add_subparsers(dest="command", required=True)
    facts = sub.add_parser("facts")
    facts.add_argument("--source", default=DEFAULT_SOURCE)
    facts.add_argument("--phase", choices=("before", "after"), default="before")
    copy = sub.add_parser("copy")
    copy.add_argument("--source", default=DEFAULT_SOURCE)
    sub.add_parser("manifest")
    for name in ("update", "failure", "crash"):
        step = sub.add_parser(name)
        step.add_argument("--health-timeout", type=float, default=300.0)
        step.add_argument("--ipc-timeout", type=float, default=240.0)
    sub.add_parser("recover")
    sub.add_parser("summary")
    return parser


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    started = time.time()
    try:
        if args.command == "facts":
            result = step_facts(args)
        elif args.command == "copy":
            result = step_copy(args)
        elif args.command == "manifest":
            result = step_manifest(args)
        elif args.command == "update":
            result = step_update(args)
        elif args.command == "failure":
            result = step_failure(args)
        elif args.command == "crash":
            result = step_crash(args)
        elif args.command == "recover":
            return step_recover(args)
        elif args.command == "summary":
            result = step_summary(args)
        else:  # pragma: no cover - argparse enforces the set
            raise SystemExit(f"unknown command {args.command}")
    except SystemExit:
        raise
    except BaseException as exc:  # noqa: BLE001 - visible failure
        traceback.print_exc()
        print(json.dumps({"command": args.command, "error":
                          f"{type(exc).__name__}: {exc}"}, ensure_ascii=False))
        record_ledger(args.work, args.command + ":failed")
        return 1
    record_ledger(args.work, args.command)
    result = dict(result or {})
    result.setdefault("passed", result.get("ok"))
    result["elapsed_s"] = result.get("elapsed_s", round(time.time() - started, 1))
    print(json.dumps(result, ensure_ascii=False, sort_keys=True, default=str))
    if result.get("passed") is False:
        return 1
    if result.get("status") == "UNVERIFIED":
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
