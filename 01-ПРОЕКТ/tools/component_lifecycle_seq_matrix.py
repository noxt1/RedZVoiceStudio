#!/usr/bin/env python3
"""Sequential Component Lifecycle update matrix N -> N+4 on an isolated install.

Manual acceptance tool, NOT part of CI: it needs the real ~5.4 GB Engine
Runtime, the real application payload and tens of GB of scratch space on B:.
It runs every update through the real ``UpdateOrchestrator`` wrapped by
``installer.lifecycle_adapter.LifecycleAdapter`` -- no mocks, no fake trees.

Isolation rules enforced by this tool:

* everything is written under ``--root`` and the root must be on B:;
* ``LOCALAPPDATA``/``APPDATA``/``USERPROFILE``/``TEMP``/HF caches are redirected
  into ``<root>/sandbox`` for this process and every child process, so the
  user's ``%LOCALAPPDATA%\\Auraloom`` and Hugging Face cache are never written;
* the Engine Runtime source on C: is only ever opened read-only; a full
  manifest digest before and after proves it;
* the registry is never written (``AURALOOM_REG_KEY`` points at a throw-away
  key and this tool does not call the registry writer).

Sequential matrix (``step --n``):

  N    baseline (no update): registry, engine manifest, IPC, app restart
  N+1  Application only          (platform.application 1.1.0)
  N+2  MT component              (mt.marian 1.2.0)
  N+3  Engine Runtime            (engine.runtime engine-n3, real RuntimeUpdater)
  N+4  grouped dependent comps   (platform.application 1.4.0 -> mt.marian 1.4.0)

Negative scenarios (``negative --case``): incompatible api_contract, corrupted
file, health failure (then a successful update after the rollback), integration
failure, repeat of an applied update, corrupted component journal and a
corrupted Engine Runtime marker (controlled refusal of ``recover``).

Usage (from 01-ПРОЕКТ)::

    python tools/component_lifecycle_seq_matrix.py setup
    python tools/component_lifecycle_seq_matrix.py step --n 0
    ... n 1 .. 4
    python tools/component_lifecycle_seq_matrix.py negative --case compat
    ... corrupt, health, after-rollback, integration, repeat, journal, runtime-marker
    python tools/component_lifecycle_seq_matrix.py summary

Exit code 0 means the command ran; the PASS/FAIL/UNVERIFIED verdict of each
scenario is in the evidence JSON and in ``SUMMARY.md``.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
import traceback
import uuid
from datetime import datetime, timezone

sys.dont_write_bytecode = True

PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLS_DIR = os.path.join(PROJECT_DIR, "tools")
INSTALLER_DIR = os.path.join(TOOLS_DIR, "installer")
for _path in (TOOLS_DIR, INSTALLER_DIR):
    if _path not in sys.path:
        sys.path.insert(0, _path)

import component_runtime as cr                      # noqa: E402
import component_runtime_real_check as real_check   # noqa: E402

REPO_ROOT = os.path.dirname(PROJECT_DIR)
DEFAULT_ROOT = r"B:\Auraloom-BuildWork\seq-install"
APP_ZIP = os.path.join(REPO_ROOT, "05-КОМПЛЕКТ-ДЛЯ-ТЕСТЕРОВ",
                      "Auraloom-Current", "payload", "app.zip")
ENGINE_SOURCE = os.path.join(REPO_ROOT, "02-АРХИВ",
                            "Auraloom-previous", "engine")
ENGINE_REUSE = r"B:\Auraloom-BuildWork\runtime-real-test\engine"
LIVE_TRANSLATE = os.path.join(TOOLS_DIR, "live_translate.py")

APP_ID = "platform.application"
MT_ID = "mt.marian"
ENGINE_ID = cr.COMPONENT_ID
ENGINE_PY = os.path.join("python", "python.exe")
SANDBOX_REG_KEY = r"Software\Auraloom\SeqMatrixIsolated"

APP_VERSIONS = {0: "1.0.0", 1: "1.1.0", 2: "1.1.0", 3: "1.1.0", 4: "1.4.0"}
MT_VERSIONS = {0: "1.0.0", 1: "1.0.0", 2: "1.2.0", 3: "1.2.0", 4: "1.4.0"}
ENGINE_REVISIONS = {0: "engine-n0", 1: "engine-n0", 2: "engine-n0",
                    3: "engine-n3", 4: "engine-n3"}
REAL_ENV_KEYS = ("LOCALAPPDATA", "APPDATA", "USERPROFILE", "HF_HOME",
                 "HF_HUB_CACHE", "HUGGINGFACE_HUB_CACHE", "TORCH_HOME",
                 "XDG_CACHE_HOME")

ROOT = DEFAULT_ROOT
INSTALL = WORK = MANIFESTS = EVIDENCE = SANDBOX = ""
STATE_PATH = ""
REAL_ENV_AT_START: dict = {}


# ---------------------------------------------------------------------------
# Paths / environment
# ---------------------------------------------------------------------------
def setup_paths(root: str) -> None:
    global ROOT, INSTALL, WORK, MANIFESTS, EVIDENCE, SANDBOX, STATE_PATH
    ROOT = os.path.abspath(root)
    if os.path.splitdrive(ROOT)[0].upper() != "B:":
        raise SystemExit(f"refusing to work outside B: (got {ROOT})")
    INSTALL = os.path.join(ROOT, "install")
    WORK = os.path.join(ROOT, "work")
    MANIFESTS = os.path.join(ROOT, "manifests")
    EVIDENCE = os.path.join(ROOT, "evidence")
    SANDBOX = os.path.join(ROOT, "sandbox")
    STATE_PATH = os.path.join(ROOT, "state.json")


def install_app() -> str:
    return os.path.join(INSTALL, "app")


def install_engine() -> str:
    return os.path.join(INSTALL, "engine")


def sandbox_localappdata() -> str:
    return os.path.join(SANDBOX, "localappdata")


def components_root() -> str:
    return os.path.join(sandbox_localappdata(), "Auraloom", "components")


def journal_path() -> str:
    return os.path.join(sandbox_localappdata(), "Auraloom",
                        "component_journal.jsonl")


def apply_environment() -> None:
    env = real_check.sandbox_env(ROOT)   # TEMP/TMP/HF/USERPROFILE/... on B:
    os.environ.update(env)
    os.environ["AURALOOM_REG_KEY"] = SANDBOX_REG_KEY
    os.environ["PYTHONDONTWRITEBYTECODE"] = "1"


def ensure_dirs() -> None:
    for path in (INSTALL, WORK, MANIFESTS, EVIDENCE, SANDBOX,
                 os.path.join(WORK, "restart")):
        os.makedirs(path, exist_ok=True)


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------
def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def read_json(path: str):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def write_json(path: str, payload) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=1, sort_keys=True,
                  default=str)
    os.replace(tmp, path)


def tree_digest(root: str) -> dict:
    out = {}
    for base, dirs, names in os.walk(root):
        dirs.sort()
        for name in sorted(names):
            full = os.path.join(base, name)
            rel = os.path.relpath(full, root).replace(os.sep, "/")
            out[rel] = cr.sha256_file(full)
    return out


def digest_overall(files: dict) -> str:
    payload = json.dumps(sorted(files.items()), ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def size_tree(root: str) -> dict:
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


def disk_free() -> int:
    return shutil.disk_usage(ROOT).free


def hardlink_tree(source: str, destination: str) -> dict:
    """Clone a tree with hard links (fallback: copy) to keep disk use flat."""
    if os.path.exists(destination):
        shutil.rmtree(destination)
    linked = copied = 0
    for base, dirs, names in os.walk(source):
        dirs.sort()
        rel = os.path.relpath(base, source)
        target = destination if rel == "." else os.path.join(destination, rel)
        os.makedirs(target, exist_ok=True)
        for name in sorted(names):
            src = os.path.join(base, name)
            dst = os.path.join(target, name)
            try:
                os.link(src, dst)
                linked += 1
            except OSError:
                shutil.copy2(src, dst)
                copied += 1
    return {"linked": linked, "copied": copied}


def robocopy(source: str, destination: str) -> int:
    os.makedirs(destination, exist_ok=True)
    proc = subprocess.run(
        ["robocopy", source, destination, "/E", "/COPY:DAT", "/DCOPY:DAT",
         "/R:2", "/W:2", "/NFL", "/NDL", "/NJH", "/NJS", "/NP", "/MT:8"],
        capture_output=True)
    if proc.returncode >= 8:
        raise RuntimeError(f"robocopy failed ({proc.returncode}): "
                           f"{source} -> {destination}")
    return proc.returncode


def progress_sink(sink: list):
    def callback(percent, stage):
        sink.append({"percent": int(percent), "stage": str(stage)})
    return callback


# ---------------------------------------------------------------------------
# State / evidence / ledger
# ---------------------------------------------------------------------------
def load_state() -> dict:
    state = read_json(STATE_PATH)
    if not state:
        raise SystemExit("not set up yet: run `setup` first")
    return state


def save_state(state: dict) -> None:
    state["updated_at"] = utc_now()
    write_json(STATE_PATH, state)


def record(label: str, kind: str, payload: dict) -> dict:
    checks = dict(payload.get("checks") or {})
    preserved = dict(payload.get("preserved") or {})
    restart = dict(payload.get("restart") or {})
    bad = [name for name, value in checks.items() if value is False]
    unknown = [name for name, value in checks.items() if value is None]
    if bad or (preserved and not all(preserved.values())):
        status = "FAIL"
    elif unknown or not checks:
        status = "UNVERIFIED"
    else:
        status = "PASS"
    entry = {
        "label": label,
        "kind": kind,
        "at": utc_now(),
        "status": payload.get("status_override") or status,
        "source": payload.get("source") or {},
        "target": payload.get("target") or {},
        "components": payload.get("components") or [],
        "manifests": payload.get("manifests") or {},
        "transactions": payload.get("transactions") or [],
        "journal_events": payload.get("journal_events") or [],
        "app_state": payload.get("app_state") or {},
        "engine_state": payload.get("engine_state") or {},
        "result": payload.get("result") or {},
        "preserved": preserved,
        "restart": restart,
        "checks": checks,
        "findings": payload.get("findings") or {},
        "extra": payload.get("extra") or {},
    }
    write_json(os.path.join(EVIDENCE, label + ".json"), entry)
    ledger = {"label": label, "at": entry["at"],
              "free_bytes_B": disk_free(),
              "root_bytes": size_tree(ROOT)["bytes"]}
    with open(os.path.join(EVIDENCE, "ledger.jsonl"), "a", encoding="utf-8") as fh:
        fh.write(json.dumps(ledger, ensure_ascii=False) + "\n")
    print(f"[{label}] {entry['status']}"
          + (f" restart={restart.get('status')}" if restart else ""))
    return entry


def evidence_rows() -> list:
    rows = []
    if not os.path.isdir(EVIDENCE):
        return rows
    for name in sorted(os.listdir(EVIDENCE)):
        if not name.endswith(".json"):
            continue
        payload = read_json(os.path.join(EVIDENCE, name))
        if isinstance(payload, dict) and payload.get("label"):
            rows.append(payload)
    return rows


def ledger_entries() -> list:
    path = os.path.join(EVIDENCE, "ledger.jsonl")
    out = []
    if os.path.isfile(path):
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if line:
                    try:
                        out.append(json.loads(line))
                    except json.JSONDecodeError:
                        pass
    return out


# ---------------------------------------------------------------------------
# User-data / source snapshots (read-only proofs)
# ---------------------------------------------------------------------------
def snapshot_user_roots() -> dict:
    snap = {}
    for root in cr.default_user_data_roots():
        entry = {"path": root, "exists": os.path.isdir(root)}
        if entry["exists"]:
            try:
                names = os.listdir(root)
                entry["entries"] = len(names)
                entry["max_mtime_ns"] = max(
                    (os.stat(os.path.join(root, n)).st_mtime_ns
                     for n in names), default=0)
            except OSError as exc:
                entry["error"] = str(exc)
        snap[root] = entry
    return snap


def snapshot_with_env(env: dict) -> dict:
    keys = set(REAL_ENV_KEYS) | set(env)
    saved = {key: os.environ.get(key) for key in keys}
    try:
        for key in keys:
            value = env.get(key)
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        return snapshot_user_roots()
    finally:
        for key, value in saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def preserved_markers() -> dict:
    return {
        "settings": os.path.join(sandbox_localappdata(), "Auraloom",
                                 "workspace", "seq-user-settings.json"),
        "profile": os.path.join(sandbox_localappdata(), "Auraloom",
                                "workspace", "profiles",
                                "seq-profile-marker.txt"),
        "hf_sentinel": os.path.join(SANDBOX, "hf", "seq-hf-sentinel.txt"),
    }


def preserved_state(state: dict) -> dict:
    out = {}
    expected = state.get("preserved") or {}
    for name, path in preserved_markers().items():
        exists = os.path.isfile(path)
        actual = cr.sha256_file(path) if exists else ""
        out[name] = bool(expected.get(name)) and actual == expected.get(name)
    return out


def create_preserved_markers() -> dict:
    payload = {
        "settings": json.dumps({"user": "seq-matrix", "voice": "kept",
                                "nonce": uuid.uuid4().hex},
                               ensure_ascii=False),
        "profile": "profile-marker: keep me across every update\n",
        "hf_sentinel": "huggingface cache sentinel: must never change\n",
    }
    result = {}
    for name, path in preserved_markers().items():
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(payload[name])
        result[name] = cr.sha256_file(path)
    return result


# ---------------------------------------------------------------------------
# Registry / journal inspection
# ---------------------------------------------------------------------------
def registry_record(component_id: str):
    from component_manager import ComponentManager
    record_ = ComponentManager().get(component_id)
    return record_.to_dict() if record_ is not None else None


def journal_all() -> list:
    entries = []
    if os.path.isfile(journal_path()):
        with open(journal_path(), encoding="utf-8", errors="replace") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    entries.append(json.loads(line))
                except json.JSONDecodeError:
                    entries.append({"corrupt_line": line[:120]})
    return entries


def journal_since(start: int) -> list:
    return journal_all()[start:]


def newest_tx_json():
    root = os.path.join(components_root(), "transactions")
    if not os.path.isdir(root):
        return None
    files = [os.path.join(root, name) for name in os.listdir(root)
             if name.endswith(".json")]
    if not files:
        return None
    newest = max(files, key=os.path.getmtime)
    return read_json(newest)


def tx_stage(tx: dict, prefix: str):
    for stage in (tx or {}).get("stages") or []:
        if str(stage.get("name") or "").startswith(prefix):
            return stage
    return None


def tx_summary(tx: dict) -> dict:
    tx = tx or {}
    return {
        "transaction_id": tx.get("transaction_id", ""),
        "status": tx.get("status", ""),
        "failure": tx.get("failure", {}),
        "rollback": tx.get("rollback", {}),
        "stages": [{"name": s.get("name"), "status": s.get("status")}
                   for s in tx.get("stages") or []],
    }


# ---------------------------------------------------------------------------
# Engine manifest helpers
# ---------------------------------------------------------------------------
def engine_manifest_path(revision: str) -> str:
    return os.path.join(MANIFESTS, revision + ".json")


def load_engine_manifest(state: dict) -> "cr.RuntimeManifest":
    return cr.RuntimeManifest.load(state["engine_manifest"])


def engine_python() -> str:
    return os.path.join(install_engine(), ENGINE_PY)


def engine_env() -> dict:
    return real_check.runtime_env(install_engine(), ROOT)


def engine_python_run(code: str, timeout: float = 300.0):
    python = engine_python()
    if not os.path.isfile(python):
        return None, "engine python is missing", ""
    env = engine_env()
    try:
        proc = subprocess.run([python, "-B", "-c", code],
                              capture_output=True, text=True,
                              timeout=timeout, env=env, cwd=env["TEMP"])
    except (subprocess.TimeoutExpired, OSError) as exc:
        return None, f"{type(exc).__name__}: {exc}", ""
    return proc.returncode, (proc.stdout or "").strip(), \
        (proc.stderr or "").strip()[-400:]


def engine_probe() -> dict:
    code = ("import sys, numpy, torch\n"
            "print(sys.version.split()[0], torch.__version__)")
    rc, out, err = engine_python_run(code)
    return {"status": "PASS" if rc == 0 else "FAIL",
            "returncode": rc, "stdout": out, "stderr": err}


def ipc_integration(ctx: dict) -> tuple:
    runtime_root = ctx.get("runtime_root") or install_engine()
    result = real_check.ipc_ping(ROOT, runtime_root, LIVE_TRANSLATE,
                                 timeout_s=240.0)
    return (result.get("status") or "UNVERIFIED",
            str(result.get("detail") or ""),
            {"pong": result.get("pong"),
             "elapsed_s": result.get("elapsed_s")})


def app_restart(label: str, timeout: float = 300.0) -> dict:
    exe = os.path.join(install_app(), "Auraloom.exe")
    if not os.path.isfile(exe):
        return {"status": "FAIL", "detail": f"app exe missing: {exe}"}
    report = os.path.join(WORK, "restart", f"{label}.zip")
    if os.path.exists(report):
        os.remove(report)
    env = os.environ.copy()
    env["QT_QPA_PLATFORM"] = "offscreen"
    started = time.time()
    try:
        proc = subprocess.run([exe, f"--selftest-report={report}"],
                              capture_output=True, text=True,
                              timeout=timeout, env=env,
                              cwd=os.path.dirname(report))
    except subprocess.TimeoutExpired:
        return {"status": "UNVERIFIED",
                "detail": f"headless selftest did not finish in {timeout}s "
                          "(no GUI marker); GUI restart not proven",
                "report": report}
    except OSError as exc:
        return {"status": "FAIL", "detail": f"cannot start exe: {exc}"}
    ok = (proc.returncode == 0 and os.path.isfile(report)
          and os.path.getsize(report) > 0)
    return {
        "status": "PASS" if ok else "FAIL",
        "detail": ("headless app selftest report built"
                   if ok else "headless selftest failed"),
        "returncode": proc.returncode,
        "stdout": (proc.stdout or "").strip()[-400:],
        "stderr": (proc.stderr or "").strip()[-400:],
        "report": report,
        "report_bytes": (os.path.getsize(report)
                         if os.path.isfile(report) else 0),
        "elapsed_s": round(time.time() - started, 1),
    }


# ---------------------------------------------------------------------------
# Candidate builders
# ---------------------------------------------------------------------------
def make_app_candidate(version: str, tag: str) -> dict:
    dst = os.path.join(WORK, f"app-{tag}-{version}")
    stats = hardlink_tree(install_app(), dst)
    vdir = os.path.join(dst, "_seq_matrix")
    os.makedirs(vdir, exist_ok=True)
    files = {
        "APP_VERSION.txt": f"platform.application {version}\n",
        "HISTORY.txt": f"{utc_now()} app {version} ({tag})\n",
    }
    for name, text in files.items():
        path = os.path.join(vdir, name)
        if os.path.exists(path):
            os.remove(path)          # break the hard link, never edit in place
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
    return {"root": dst, "clone": stats,
            "digest": tree_digest(dst)}


def make_mt_candidate(version: str, marker: str = "") -> dict:
    dst = os.path.join(WORK, f"mt-{version}-{marker or 'ok'}.py")
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    shutil.copy2(LIVE_TRANSLATE, dst)
    with open(dst, "a", encoding="utf-8") as fh:
        fh.write(f"\n# SEQ-MATRIX mt.marian {version} {marker}\n")
    return {"path": dst, "sha256": cr.sha256_file(dst),
            "bytes": os.path.getsize(dst)}


def make_engine_candidate(revision: str) -> dict:
    dst = os.path.join(WORK, f"engine-{revision}")
    clone = hardlink_tree(install_engine(), dst)
    marker = os.path.join(dst, "Lib", "site-packages",
                          "auraloom_seq_matrix.py")
    os.makedirs(os.path.dirname(marker), exist_ok=True)
    if os.path.exists(marker):
        os.remove(marker)
    with open(marker, "w", encoding="utf-8") as fh:
        fh.write(f"AURALOOM_SEQ_MATRIX = {revision!r}\n")
    manifest = cr.build_manifest(dst, revision=revision)
    manifest.save(engine_manifest_path(revision))
    return {"root": dst, "clone": clone, "manifest": manifest,
            "manifest_digest": manifest.digest(),
            "files": len(manifest.files),
            "bytes": manifest.total_size}


# ---------------------------------------------------------------------------
# Update runners (real orchestrator + real LifecycleAdapter)
# ---------------------------------------------------------------------------
def run_app_update(version: str, candidate_app: str, *,
                   manifest_sha: str = "",
                   health_checks=None,
                   integration_override=None) -> dict:
    from component_contracts import ComponentManifest
    from lifecycle_adapter import CancelToken, LifecycleAdapter
    from update_lock import UpdateLock

    state = load_state()
    stages: list = []
    adapter = LifecycleAdapter.for_installer(progress=progress_sink(stages),
                                             cancel=CancelToken(),
                                             action="update")
    exe = os.path.join(candidate_app, "Auraloom.exe")
    if not os.path.isfile(exe):
        raise RuntimeError(f"candidate app has no Auraloom.exe: {candidate_app}")
    exe_sha = manifest_sha or cr.sha256_file(exe)
    manifest = ComponentManifest(
        component_id=APP_ID, name="Auraloom", version=version,
        build_id=f"seq-{version}", api_contract=1,
        compatible_host="any", compatible_engine="any",
        python_requires="any", artifact_sha256=exe_sha,
        metadata={"api_contract_version": "1.0.0"})
    plan = adapter.plan({"version": version}, INSTALL, "update")
    adapter.ensure_base_component(INSTALL, state["app_version"])
    recovered = adapter.recover_interrupted(INSTALL)
    info_before = read_json(os.path.join(INSTALL, "install.json"))

    def activate(ctx):
        staged_exe = str(ctx.get("artifact_path") or "")
        if (not os.path.isfile(staged_exe)
                or cr.sha256_file(staged_exe) != exe_sha):
            raise RuntimeError(
                "staged Auraloom.exe does not match the candidate manifest")
        app_dst = install_app()
        if not os.path.isdir(candidate_app):
            raise RuntimeError(f"candidate app tree missing: {candidate_app}")
        if os.path.isdir(app_dst):
            shutil.rmtree(app_dst)
        os.replace(candidate_app, app_dst)
        info = dict(info_before or {})
        info.update({"version": version,
                     "exe": os.path.join(app_dst, "Auraloom.exe")})
        write_json(os.path.join(INSTALL, "install.json"), info)
        return {"artifact_path": app_dst, "checksum": exe_sha}

    def integration(ctx):
        if integration_override is not None:
            return integration_override(ctx)
        installed = os.path.join(install_app(), "Auraloom.exe")
        if not os.path.isfile(installed) or \
                cr.sha256_file(installed) != exe_sha:
            return ("FAIL", "installed Auraloom.exe does not match", {})
        return ipc_integration({"runtime_root": install_engine()})

    def control(ctx):
        return os.path.isfile(engine_python())

    def default_health(expected_sha):
        def check(ctx):
            path = str(ctx.get("artifact_path") or "")
            if not os.path.isfile(path):
                return ("FAIL", "staged artifact missing", {})
            actual = cr.sha256_file(path)
            return ("PASS" if actual == expected_sha else "FAIL",
                    f"staged sha256 {actual[:16]}", {"sha256": actual})
        return [(1, "staged_exe", check)]

    try:
        with UpdateLock():
            result = adapter.run(
                candidate_manifest=manifest,
                artifact_source=exe,
                activation=activate,
                integration_check=integration,
                control_operation=control,
                health_checks=(health_checks
                               if health_checks is not None
                               else default_health(exe_sha)),
                context={"target": INSTALL},
                result_meta={"version": version,
                             "exe": os.path.join(install_app(),
                                                 "Auraloom.exe")})
        return {"ok": True, "result": result, "stages": stages,
                "plan": plan, "recovered": recovered,
                "manifest_sha": exe_sha}
    except Exception as exc:  # noqa: BLE001 - the failure is the evidence
        if info_before is not None:
            write_json(os.path.join(INSTALL, "install.json"), info_before)
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}",
                "stages": stages, "plan": plan, "recovered": recovered,
                "manifest_sha": exe_sha}


def _mt_health(expected_sha: str, marker: str = "") -> list:
    def integrity(ctx):
        actual = cr.sha256_file(str(ctx.get("artifact_path") or ""))
        return ("PASS" if actual == expected_sha else "FAIL",
                f"artifact sha256 {actual[:16]}", {"sha256": actual})

    def compile_ok(ctx):
        path = str(ctx.get("artifact_path") or "")
        code = ("import sys\n"
                f"src = open({path!r}, encoding='utf-8').read()\n"
                "compile(src, 'live_translate.py', 'exec')\n"
                "print('compiled')\n")
        rc, out, err = engine_python_run(code, timeout=120)
        return ("PASS" if rc == 0 else "FAIL",
                (out or err or "compile failed")[:300], {"returncode": rc})

    def functional(ctx):
        path = str(ctx.get("artifact_path") or "")
        code = ("import importlib.util\n"
                f"spec = importlib.util.spec_from_file_location('seq_mt', {path!r})\n"
                "mod = importlib.util.module_from_spec(spec)\n"
                "spec.loader.exec_module(mod)\n"
                "parts = mod.split_sentences('Привет. Как дела?')\n"
                "assert len(parts) >= 2, parts\n"
                "print('split ok', len(parts))\n")
        rc, out, err = engine_python_run(code, timeout=180)
        return ("PASS" if rc == 0 else "FAIL",
                (out or err or "import failed")[:300], {"returncode": rc})

    checks = [(1, "artifact_integrity", integrity),
              (1, "compile", compile_ok),
              (2, "import_and_split", functional)]
    if marker == "FAIL_HEALTH":
        checks.append((3, "deliberate", lambda ctx: (
            "FAIL", "seq-matrix deliberate health failure", {})))
    return checks


def run_mt_update(version: str, candidate_file: str, *,
                  required_app: str = ">=1.0.0",
                  required_contract: str = ">=1.0.0",
                  marker: str = "") -> dict:
    from component_contracts import ComponentManifest
    from lifecycle_adapter import CancelToken, LifecycleAdapter
    from update_lock import UpdateLock

    stages: list = []
    adapter = LifecycleAdapter.for_installer(progress=progress_sink(stages),
                                             cancel=CancelToken(),
                                             component_id=MT_ID,
                                             action="update")
    sha = cr.sha256_file(candidate_file)
    manifest = ComponentManifest(
        component_id=MT_ID, name="MT Marian", version=version,
        build_id=f"seq-{version}", api_contract=1,
        required_components={APP_ID: required_app},
        metadata={"required_api_contracts": {APP_ID: required_contract}},
        artifact_sha256=sha)
    plan = adapter.plan({"version": version}, INSTALL, "update")
    try:
        with UpdateLock():
            result = adapter.run(
                candidate_manifest=manifest,
                artifact_source=candidate_file,
                integration_check=ipc_integration,
                control_operation=lambda ctx: os.path.isfile(engine_python()),
                health_checks=_mt_health(sha, marker=marker),
                context={"target": INSTALL},
                result_meta={"version": version})
        return {"ok": True, "result": result, "stages": stages,
                "plan": plan, "manifest_sha": sha}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}",
                "stages": stages, "plan": plan, "manifest_sha": sha}


def run_engine_update(revision: str, candidate_root: str,
                      candidate_manifest) -> dict:
    from component_manager import ComponentManager
    from component_orchestrator import UpdateOrchestrator
    from lifecycle_adapter import CancelToken, LifecycleAdapter
    from update_journal import UpdateJournal
    from update_lock import UpdateLock

    state = load_state()
    stages: list = []
    updater = cr.RuntimeUpdater(
        install_engine(),
        current_manifest=load_engine_manifest(state),
        python_timeout_s=300.0)
    manager = ComponentManager()
    journal = UpdateJournal()
    orchestrator = UpdateOrchestrator(
        manager=manager, journal=journal,
        runtime_adapter=cr.RuntimeComponentAdapter(updater))
    adapter = LifecycleAdapter(orchestrator=orchestrator, manager=manager,
                               journal=journal,
                               progress=progress_sink(stages),
                               cancel=CancelToken(),
                               component_id=ENGINE_ID, action="update")

    def health(ctx):
        return cr.health_check_imports(ctx["runtime_root"], timeout_s=300.0)

    def compatibility(ctx):
        return ("PASS", "seq-matrix: engine candidate accepted", {})

    try:
        with UpdateLock():
            result = adapter.run(
                candidate_manifest=candidate_manifest,
                artifact_source=candidate_root,
                health_checks=[(1, "imports", health)],
                integration_check=ipc_integration,
                context={"runtime_manifest": candidate_manifest,
                         "runtime_compatibility_hook": compatibility,
                         "target": INSTALL})
        return {"ok": True, "result": result, "stages": stages}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}",
                "stages": stages}


# ---------------------------------------------------------------------------
# Setup
# ---------------------------------------------------------------------------
def cmd_setup(args) -> dict:
    if os.path.isdir(INSTALL) and not args.force:
        raise SystemExit(f"already set up at {INSTALL}; pass --force to rebuild")
    if args.force and os.path.isdir(ROOT):
        raise SystemExit("--force refuses to delete an existing run; "
                         "remove the root yourself after inspecting it")
    ensure_dirs()
    checks: dict = {}

    real_env = dict(REAL_ENV_AT_START)
    real_before = snapshot_with_env(real_env)
    write_json(os.path.join(EVIDENCE, "real_user_before.json"),
               {"env": real_env, "roots": real_before})

    # 1. Application payload from the current kit (read-only source).
    if not os.path.isfile(APP_ZIP):
        raise SystemExit(f"app payload not found: {APP_ZIP}")
    import zipfile
    print(f"extracting {APP_ZIP} -> {INSTALL}")
    with zipfile.ZipFile(APP_ZIP) as archive:
        names = archive.namelist()
        for index, name in enumerate(names, 1):
            archive.extract(name, INSTALL)
            if index % 500 == 0 or index == len(names):
                print(f"  {index}/{len(names)}")
    exe = os.path.join(install_app(), "Auraloom.exe")
    checks["app_exe_present"] = os.path.isfile(exe)
    app_manifest = read_json(os.path.join(os.path.dirname(APP_ZIP),
                                         "manifest.json")) or {}
    expected_exe = str((app_manifest.get("app") or {}).get("exe_sha256") or "")
    actual_exe = cr.sha256_file(exe) if os.path.isfile(exe) else ""
    checks["app_exe_sha_matches_kit"] = bool(expected_exe) and \
        actual_exe == expected_exe

    # 2. Engine Runtime: reuse the verified B: copy when present, else copy
    #    the read-only source.  The source is never modified.
    source_manifest = cr.build_manifest(ENGINE_SOURCE, revision="")
    source_manifest.save(os.path.join(ROOT, "reference_source_manifest.json"))
    source_digest = source_manifest.digest()
    write_json(os.path.join(EVIDENCE, "engine_source_before.json"),
               {"source": ENGINE_SOURCE, "digest": source_digest,
                "files": len(source_manifest.files),
                "bytes": source_manifest.total_size, "at": utc_now()})
    engine_dst = install_engine()
    clone = {}
    if os.path.isdir(ENGINE_REUSE):
        print(f"cloning verified engine copy {ENGINE_REUSE}")
        clone = hardlink_tree(ENGINE_REUSE, engine_dst)
        stale = os.path.join(engine_dst, "Lib", "site-packages",
                             "auraloom_runtime_marker.py")
        if os.path.isfile(stale):
            os.remove(stale)     # break the hard link, never edit in place
    else:
        print(f"copying read-only engine source {ENGINE_SOURCE}")
        clone = {"robocopy": robocopy(ENGINE_SOURCE, engine_dst)}
    baseline = cr.build_manifest(engine_dst, revision="engine-n0")
    baseline.save(engine_manifest_path("engine-n0"))
    source_map = {rel: (f.size, f.sha256)
                  for rel, f in source_manifest.files.items()}
    baseline_map = {rel: (f.size, f.sha256)
                    for rel, f in baseline.files.items()}
    checks["engine_equals_source"] = source_map == baseline_map
    if not checks["engine_equals_source"] and "robocopy" not in clone:
        print("reused copy differs from source; recopying from source")
        if os.path.isdir(engine_dst):
            shutil.rmtree(engine_dst)
        clone = {"robocopy": robocopy(ENGINE_SOURCE, engine_dst)}
        baseline = cr.build_manifest(engine_dst, revision="engine-n0")
        baseline.save(engine_manifest_path("engine-n0"))
        baseline_map = {rel: (f.size, f.sha256)
                        for rel, f in baseline.files.items()}
        checks["engine_equals_source"] = source_map == baseline_map
    checks["engine_python_present"] = os.path.isfile(engine_python())

    # 3. install.json (no registry write).
    info = {"product": "Auraloom",
            "version": "1.0.0",
            "exe": exe,
            "exe_sha256": actual_exe,
            "engine_sig": "",
            "user_data": os.path.join(sandbox_localappdata(), "Auraloom",
                                      "workspace"),
            "uninstall": ""}
    write_json(os.path.join(INSTALL, "install.json"), info)

    # 4. User data markers + HF sentinel.
    preserved = create_preserved_markers()

    # 5. Base component registry (real ComponentManager).
    from component_contracts import ComponentManifest, ComponentStatus
    from component_manager import ComponentManager
    manager = ComponentManager()
    manager.register(
        ComponentManifest(component_id=APP_ID, name="Auraloom",
                          version="1.0.0", build_id="installed",
                          api_contract=1, artifact_sha256=actual_exe),
        artifact_path=install_app(), state=ComponentStatus.ACTIVE.value)
    mt_artifact = os.path.join(components_root(), MT_ID, "1.0.0",
                               "live_translate.py")
    os.makedirs(os.path.dirname(mt_artifact), exist_ok=True)
    shutil.copy2(LIVE_TRANSLATE, mt_artifact)
    manager.register(
        ComponentManifest(component_id=MT_ID, name="MT Marian",
                          version="1.0.0", build_id="installed",
                          api_contract=1,
                          artifact_sha256=cr.sha256_file(mt_artifact)),
        artifact_path=mt_artifact, state=ComponentStatus.ACTIVE.value)
    manager.register(
        ComponentManifest(component_id=ENGINE_ID, name="Engine Runtime",
                          version="engine-n0", build_id="installed",
                          api_contract=1,
                          artifact_sha256=baseline.digest()),
        artifact_path=install_engine(),
        state=ComponentStatus.ACTIVE.value)

    state = {
        "started_at": utc_now(),
        "app_version": "1.0.0",
        "app_tree_sha": digest_overall(tree_digest(install_app())),
        "app_exe_sha": actual_exe,
        "mt_version": "1.0.0",
        "mt_sha": cr.sha256_file(mt_artifact),
        "mt_artifact": mt_artifact,
        "engine_revision": "engine-n0",
        "engine_manifest": engine_manifest_path("engine-n0"),
        "engine_manifest_digest": baseline.digest(),
        "engine_source_digest": source_digest,
        "preserved": preserved,
        "step": 0,
        "neg_counter": 0,
        "engine_clone": clone,
    }
    save_state(state)
    record("setup", "setup", {
        "checks": checks,
        "components": [APP_ID, MT_ID, ENGINE_ID],
        "manifests": {"app_exe_sha256": actual_exe,
                      "engine_manifest_digest": baseline.digest(),
                      "engine_files": len(baseline.files),
                      "engine_bytes": baseline.total_size,
                      "engine_source_digest": source_digest},
        "app_state": {"registry": registry_record(APP_ID),
                      "tree_sha": state["app_tree_sha"]},
        "engine_state": {"python": engine_probe()},
        "result": {"engine_clone": clone},
    })
    return {"command": "setup", "status": "PASS" if all(checks.values())
            else "FAIL", "checks": checks}


# ---------------------------------------------------------------------------
# Steps N .. N+4
# ---------------------------------------------------------------------------
def cmd_step(args) -> dict:
    n = args.n
    state = load_state()
    if int(state.get("step", 0)) != n:
        raise SystemExit(f"expected step {state.get('step')} next, got --n {n}")
    journal_start = len(journal_all())
    app_before = digest_overall(tree_digest(install_app()))
    checks: dict = {}
    transactions: list = []
    restart: dict = {}
    extra: dict = {}
    target = {"app": state["app_version"], "mt": state["mt_version"],
              "engine": state["engine_revision"]}
    source = dict(target)

    if n == 0:
        # Baseline: no update, only proof that the install is coherent.
        restart = app_restart("step-N0")
        ipc = ipc_integration({"runtime_root": install_engine()})
        verification = cr.verify_manifest(install_engine(),
                                          load_engine_manifest(state))
        checks.update({
            "app_tree_matches_state":
                app_before == state["app_tree_sha"],
            "app_registry_active":
                (registry_record(APP_ID) or {}).get("state") == "ACTIVE",
            "mt_registry_active":
                (registry_record(MT_ID) or {}).get("state") == "ACTIVE",
            "engine_registry_active":
                (registry_record(ENGINE_ID) or {}).get("state") == "ACTIVE",
            "engine_manifest_verifies": verification.ok,
            "engine_ipc": ipc[0] == "PASS",
            "app_restart_headless": restart.get("status") == "PASS",
        })
        extra["ipc"] = {"status": ipc[0], "detail": ipc[1]}
    else:
        # ---- N+1 / N+4: Application ------------------------------------
        if n in (1, 4):
            version = APP_VERSIONS[n]
            candidate = make_app_candidate(version, f"step{n}")
            expected = candidate["digest"]
            result = run_app_update(version, candidate["root"])
            transactions.append({"component": APP_ID,
                                 "target": version,
                                 "ok": result["ok"],
                                 "manifest_sha": result["manifest_sha"],
                                 "stages": result["stages"],
                                 "error": result.get("error", ""),
                                 "recovered": result.get("recovered")})
            checks[f"app_{version}_committed"] = bool(result["ok"])
            after = tree_digest(install_app())
            checks[f"app_{version}_tree_on_disk"] = after == expected
            rec = registry_record(APP_ID) or {}
            checks[f"app_{version}_registry"] = (
                rec.get("version") == version and rec.get("state") == "ACTIVE")
            state["app_version"] = version
            state["app_tree_sha"] = digest_overall(after)
            state["app_exe_sha"] = cr.sha256_file(
                os.path.join(install_app(), "Auraloom.exe"))
            target["app"] = version
            restart = app_restart(f"step-N{n}")

        # ---- N+2 / N+4: MT component ----------------------------------
        if n in (2, 4):
            version = MT_VERSIONS[n]
            candidate = make_mt_candidate(version, f"step{n}")
            required_app = (">=1.4.0" if n == 4 else ">=1.0.0")
            result = run_mt_update(version, candidate["path"],
                                   required_app=required_app)
            transactions.append({"component": MT_ID, "target": version,
                                 "ok": result["ok"],
                                 "manifest_sha": result["manifest_sha"],
                                 "stages": result["stages"],
                                 "error": result.get("error", "")})
            checks[f"mt_{version}_committed"] = bool(result["ok"])
            rec = registry_record(MT_ID) or {}
            checks[f"mt_{version}_registry"] = (
                rec.get("version") == version and rec.get("state") == "ACTIVE")
            checks[f"mt_{version}_artifact_sha"] = (
                bool(rec.get("artifact_path"))
                and os.path.isfile(rec["artifact_path"])
                and cr.sha256_file(rec["artifact_path"]) == candidate["sha256"])
            state["mt_version"] = version
            state["mt_sha"] = candidate["sha256"]
            state["mt_artifact"] = rec.get("artifact_path", "")
            target["mt"] = version

        # ---- N+3: Engine Runtime --------------------------------------
        if n == 3:
            revision = ENGINE_REVISIONS[n]
            candidate = make_engine_candidate(revision)
            result = run_engine_update(revision, candidate["root"],
                                       candidate["manifest"])
            transactions.append({"component": ENGINE_ID,
                                 "target": revision,
                                 "ok": result["ok"],
                                 "stages": result["stages"],
                                 "error": result.get("error", "")})
            checks[f"engine_{revision}_committed"] = bool(result["ok"])
            verification = cr.verify_manifest(install_engine(),
                                              candidate["manifest"])
            checks[f"engine_{revision}_on_disk"] = verification.ok
            checks[f"engine_{revision}_no_previous"] = not os.path.isdir(
                install_engine() + ".previous")
            probe = engine_probe()
            checks[f"engine_{revision}_restart"] = probe["status"] == "PASS"
            extra["engine_probe"] = probe
            extra["engine_verify"] = verification.summary()
            if result["ok"]:
                state["engine_revision"] = revision
                state["engine_manifest"] = engine_manifest_path(revision)
                state["engine_manifest_digest"] = candidate["manifest_digest"]
            target["engine"] = revision

        save_state(state)

    preserved = preserved_state(state)
    entries = journal_since(journal_start)
    expected_events = [] if n == 0 else ["started", "committed"]
    for event in expected_events:
        checks[f"journal_{event}"] = any(
            e.get("event") == event for e in entries if isinstance(e, dict))
    checks["journal_no_failed"] = not any(
        e.get("event") in ("failed", "cancelled")
        for e in entries if isinstance(e, dict)) if n else True

    if all(t.get("ok") for t in transactions) and all(
            value for name, value in checks.items()
            if not name.startswith("app_restart")):
        state["step"] = n + 1
        save_state(state)

    record(f"step-N{n}", "step", {
        "source": source, "target": target,
        "components": sorted({t["component"] for t in transactions}),
        "manifests": {
            "app_exe_sha256": state.get("app_exe_sha"),
            "mt_sha256": state.get("mt_sha"),
            "engine_revision": state.get("engine_revision"),
            "engine_manifest_digest": state.get("engine_manifest_digest"),
        },
        "transactions": transactions,
        "journal_events": [e.get("event") for e in entries
                           if isinstance(e, dict)],
        "app_state": {"registry": registry_record(APP_ID),
                      "tree_sha": digest_overall(tree_digest(install_app()))},
        "engine_state": {"registry": registry_record(ENGINE_ID),
                         "revision": state.get("engine_revision")},
        "result": {"transactions_ok": all(t["ok"] for t in transactions),
                   **extra},
        "preserved": preserved,
        "restart": restart,
        "checks": checks,
    })
    return {"command": f"step {n}",
            "status": "PASS" if all(checks.values()) else "FAIL",
            "checks": checks}


# ---------------------------------------------------------------------------
# Negative scenarios
# ---------------------------------------------------------------------------
def _bump(state: dict, prefix: str) -> str:
    state["neg_counter"] = int(state.get("neg_counter", 0)) + 1
    save_state(state)
    return f"{prefix}{state['neg_counter']}.0"


def _base_negative(state: dict) -> dict:
    return {
        "journal_start": len(journal_all()),
        "app_before": digest_overall(tree_digest(install_app())),
        "app_record": registry_record(APP_ID),
        "mt_record": registry_record(MT_ID),
        "engine_record": registry_record(ENGINE_ID),
        "state": state,
    }


def _finish_negative(label: str, base: dict, payload: dict) -> dict:
    state = load_state()
    entries = journal_since(base["journal_start"])
    payload.setdefault("journal_events",
                       [e.get("event") for e in entries
                        if isinstance(e, dict)])
    payload.setdefault("preserved", preserved_state(state))
    payload.setdefault("restart", {})
    return record(label, "negative", payload)


def neg_compat(args) -> dict:
    state = load_state()
    base = _base_negative(state)
    version = _bump(state, "9.")
    candidate = make_mt_candidate(version, "incompatible")
    result = run_mt_update(version, candidate["path"],
                           required_app=">=1.0.0",
                           required_contract=">=9.0.0")
    tx = newest_tx_json() or {}
    entries = journal_since(base["journal_start"])
    last_tx = next((e.get("transaction") for e in reversed(entries)
                    if isinstance(e, dict) and e.get("event") == "failed"), {})
    last_tx = last_tx or tx
    compat = tx_stage(last_tx, "compatibility") or {}
    activation_reached = any(
        str(s.get("name") or "").startswith("activation")
        for s in last_tx.get("stages") or [])
    staged_dir = os.path.join(components_root(), MT_ID, version)
    checks = {
        "refused": not result["ok"],
        "compatibility_stage_failed": compat.get("status") == "FAIL",
        "no_activation": not activation_reached,
        "no_staged_candidate": not os.path.isdir(staged_dir),
        "app_tree_unchanged":
            digest_overall(tree_digest(install_app())) == base["app_before"],
        "app_registry_unchanged": registry_record(APP_ID) == base["app_record"],
    }
    findings = {
        "mt_registry_untouched": {
            "ok": registry_record(MT_ID) == base["mt_record"],
            "detail": ("mt.marian registry after a pre-activation refusal: "
                       f"{(registry_record(MT_ID) or {}).get('state')} "
                       "(rollback was attempted without a backup)"),
        },
    }
    return _finish_negative("neg-compat", base, {
        "source": {"mt": state["mt_version"]},
        "target": {"mt": version},
        "components": [MT_ID],
        "manifests": {"mt_candidate_sha": candidate["sha256"]},
        "transactions": [{"component": MT_ID, "target": version,
                          "ok": False, "error": result.get("error", ""),
                          "transaction": tx_summary(last_tx)}],
        "app_state": {"registry": registry_record(APP_ID)},
        "engine_state": {"registry": registry_record(ENGINE_ID)},
        "result": {"error": result.get("error", "")},
        "checks": checks,
        "findings": findings,
    })


def neg_corrupt(args) -> dict:
    state = load_state()
    base = _base_negative(state)
    version = _bump(state, "2.")
    candidate = make_app_candidate(version, "corrupt")
    exe = os.path.join(candidate["root"], "Auraloom.exe")
    good_sha = cr.sha256_file(exe)
    with open(exe, "rb") as fh:
        data = bytearray(fh.read())
    os.remove(exe)                       # break the hard link first
    data[len(data) // 2] ^= 0xFF
    with open(exe, "wb") as fh:
        fh.write(data)
    corrupt_sha = cr.sha256_file(exe)
    result = run_app_update(version, candidate["root"],
                            manifest_sha=good_sha)
    entries = journal_since(base["journal_start"])
    last_tx = next((e.get("transaction") for e in reversed(entries)
                    if isinstance(e, dict) and e.get("event") == "failed"), {})
    integrity = tx_stage(last_tx, "integrity") or {}
    failure_message = str((last_tx.get("failure") or {}).get("message") or "")
    activation_reached = any(
        str(s.get("name") or "").startswith("activation")
        for s in last_tx.get("stages") or [])
    rec = registry_record(APP_ID) or {}
    checks = {
        "refused": not result["ok"],
        "integrity_error_reported": "integrity failed" in failure_message,
        "sha_mismatch_reported": good_sha in failure_message,
        "no_activation": not activation_reached,
        "rollback_verified": bool((last_tx.get("rollback") or {}).get("ok")),
        "app_tree_unchanged":
            digest_overall(tree_digest(install_app())) == base["app_before"],
        "app_registry_restored":
            rec.get("version") == state["app_version"]
            and rec.get("state") in ("RESTORED", "ACTIVE"),
    }
    findings = {
        "integrity_stage_recorded": {
            "ok": integrity.get("status") == "FAIL",
            "detail": ("integrity refusal is only in transaction.failure; "
                       "no integrity stage with status FAIL is recorded"),
        },
    }
    return _finish_negative("neg-corrupt", base, {
        "source": {"app": state["app_version"]},
        "target": {"app": version},
        "components": [APP_ID],
        "manifests": {"expected_sha256": good_sha,
                      "corrupted_sha256": corrupt_sha},
        "transactions": [{"component": APP_ID, "target": version,
                          "ok": False, "error": result.get("error", ""),
                          "transaction": tx_summary(last_tx)}],
        "app_state": {"registry": registry_record(APP_ID)},
        "engine_state": {"registry": registry_record(ENGINE_ID)},
        "result": {"error": result.get("error", "")},
        "checks": checks,
        "findings": findings,
    })


def neg_health(args) -> dict:
    state = load_state()
    base = _base_negative(state)
    version = _bump(state, "3.")
    candidate = make_mt_candidate(version, "FAIL_HEALTH")
    result = run_mt_update(version, candidate["path"], marker="FAIL_HEALTH")
    entries = journal_since(base["journal_start"])
    last_tx = next((e.get("transaction") for e in reversed(entries)
                    if isinstance(e, dict) and e.get("event") == "failed"), {})
    health = tx_stage(last_tx, "health:deliberate") or {}
    rec = registry_record(MT_ID) or {}
    checks = {
        "refused": not result["ok"],
        "health_stage_failed": health.get("status") == "FAIL",
        "rollback_verified": bool((last_tx.get("rollback") or {}).get("ok")),
        "mt_registry_restored":
            rec.get("version") == state["mt_version"]
            and rec.get("state") in ("RESTORED", "ACTIVE"),
        "app_tree_unchanged":
            digest_overall(tree_digest(install_app())) == base["app_before"],
    }
    save_state({"last_rollback": {
        "label": "neg-health", "component": MT_ID,
        "failed_version": version,
        "restored_version": state["mt_version"]},
        **state})
    return _finish_negative("neg-health", base, {
        "source": {"mt": state["mt_version"]},
        "target": {"mt": version},
        "components": [MT_ID],
        "manifests": {"mt_candidate_sha": candidate["sha256"]},
        "transactions": [{"component": MT_ID, "target": version,
                          "ok": False, "error": result.get("error", ""),
                          "transaction": tx_summary(last_tx)}],
        "app_state": {"registry": registry_record(APP_ID)},
        "engine_state": {"registry": registry_record(ENGINE_ID)},
        "result": {"rollback": last_tx.get("rollback")},
        "checks": checks,
    })


def neg_after_rollback(args) -> dict:
    state = load_state()
    base = _base_negative(state)
    previous = state.get("last_rollback") or {}
    if not previous:
        raise SystemExit("run `negative --case health` first")
    version = _bump(state, "4.")
    candidate = make_mt_candidate(version, "after-rollback")
    result = run_mt_update(version, candidate["path"])
    rec = registry_record(MT_ID) or {}
    checks = {
        "committed": bool(result["ok"]),
        "registry_active": rec.get("version") == version
        and rec.get("state") == "ACTIVE",
        "artifact_sha": bool(rec.get("artifact_path"))
        and cr.sha256_file(rec["artifact_path"]) == candidate["sha256"],
        "app_tree_unchanged":
            digest_overall(tree_digest(install_app())) == base["app_before"],
    }
    if result["ok"]:
        state["mt_version"] = version
        state["mt_sha"] = candidate["sha256"]
        state["mt_artifact"] = rec.get("artifact_path", "")
        save_state(state)
    return _finish_negative("neg-after-rollback", base, {
        "source": {"mt": previous.get("restored_version", "")},
        "target": {"mt": version},
        "components": [MT_ID],
        "manifests": {"mt_candidate_sha": candidate["sha256"]},
        "transactions": [{"component": MT_ID, "target": version,
                          "ok": result["ok"],
                          "stages": result["stages"]}],
        "app_state": {"registry": registry_record(APP_ID)},
        "engine_state": {"registry": registry_record(ENGINE_ID)},
        "result": {"after_rollback_of": previous},
        "checks": checks,
    })


def neg_integration(args) -> dict:
    state = load_state()
    base = _base_negative(state)
    version = _bump(state, "5.")
    candidate = make_app_candidate(version, "integration")
    result = run_app_update(
        version, candidate["root"],
        integration_override=lambda ctx: (
            "FAIL", "seq-matrix deliberate integration failure", {}))
    entries = journal_since(base["journal_start"])
    last_tx = next((e.get("transaction") for e in reversed(entries)
                    if isinstance(e, dict) and e.get("event") == "failed"), {})
    integration = tx_stage(last_tx, "integration") or {}
    activation = tx_stage(last_tx, "activation") or {}
    rec = registry_record(APP_ID) or {}
    checks = {
        "refused": not result["ok"],
        "activation_was_reached": activation.get("status") in ("PASS",
                                                               "METADATA_ONLY"),
        "integration_stage_failed": integration.get("status") == "FAIL",
        "rollback_verified": bool((last_tx.get("rollback") or {}).get("ok")),
        "app_tree_restored":
            digest_overall(tree_digest(install_app())) == base["app_before"],
        "app_registry_restored":
            rec.get("version") == state["app_version"]
            and rec.get("state") in ("RESTORED", "ACTIVE"),
    }
    return _finish_negative("neg-integration", base, {
        "source": {"app": state["app_version"]},
        "target": {"app": version},
        "components": [APP_ID],
        "manifests": {"app_exe_sha256": result.get("manifest_sha")},
        "transactions": [{"component": APP_ID, "target": version,
                          "ok": False, "error": result.get("error", ""),
                          "transaction": tx_summary(last_tx)}],
        "app_state": {"registry": registry_record(APP_ID),
                      "tree_sha": digest_overall(tree_digest(install_app()))},
        "engine_state": {"registry": registry_record(ENGINE_ID)},
        "result": {"rollback": last_tx.get("rollback")},
        "checks": checks,
    })


def neg_repeat(args) -> dict:
    state = load_state()
    base = _base_negative(state)
    version = state["app_version"]
    candidate = make_app_candidate(version, "repeat")
    result = run_app_update(version, candidate["root"])
    entries = journal_since(base["journal_start"])
    committed = [e for e in entries if isinstance(e, dict)
                 and e.get("event") == "committed"]
    failed = [e for e in entries if isinstance(e, dict)
              and e.get("event") in ("failed", "cancelled")]
    rec = registry_record(APP_ID) or {}
    checks = {
        "run_completed": bool(result["ok"]),
        "no_failed_transaction": not failed,
        "single_registry_record": rec.get("version") == version
        and rec.get("state") == "ACTIVE",
        "app_tree_matches_version":
            digest_overall(tree_digest(install_app()))
            == digest_overall(candidate["digest"]),
        "no_duplicate_transaction": len(committed) == 0,
    }
    return _finish_negative("neg-repeat", base, {
        "source": {"app": version},
        "target": {"app": version},
        "components": [APP_ID],
        "manifests": {"app_exe_sha256": result.get("manifest_sha")},
        "transactions": [{"component": APP_ID, "target": version,
                          "ok": result["ok"],
                          "stages": result["stages"]}],
        "app_state": {"registry": registry_record(APP_ID)},
        "engine_state": {"registry": registry_record(ENGINE_ID)},
        "result": {"duplicate_committed_transactions": len(committed),
                   "note": ("a repeated apply created a second committed "
                            "transaction for the same version"
                            if committed else "repeat was refused/no-op")},
        "checks": checks,
    })


def neg_journal(args) -> dict:
    state = load_state()
    base = _base_negative(state)
    previous_mt = state["mt_version"]
    path = journal_path()
    before = journal_all()
    with open(path, "a", encoding="utf-8") as fh:
        fh.write('{"event": "corrupt", "transaction": {"transaction_id": ')
    version = _bump(state, "6.")
    candidate = make_mt_candidate(version, "journal")
    result = run_mt_update(version, candidate["path"])
    after = journal_all()
    corrupt = [e for e in after if isinstance(e, dict) and "corrupt_line" in e]
    new_valid = [e for e in after if isinstance(e, dict)
                 and "corrupt_line" not in e]
    with open(path, "rb") as fh:
        fh.seek(0, os.SEEK_END)
        if fh.tell():
            fh.seek(-1, os.SEEK_END)
            ends_newline = fh.read(1) == b"\n"
        else:
            ends_newline = False
    rec = registry_record(MT_ID) or {}
    checks = {
        "update_committed": bool(result["ok"]),
        "journal_readable": len(after) > 0,
        "old_entries_kept": all(entry in new_valid for entry in
                               [e for e in before if isinstance(e, dict)
                                and "corrupt_line" not in e]),
        "corrupt_line_isolated": len(corrupt) == 1,
        "journal_ends_with_newline": ends_newline,
        "registry_active": rec.get("version") == version
        and rec.get("state") == "ACTIVE",
        "app_tree_unchanged":
            digest_overall(tree_digest(install_app())) == base["app_before"],
    }
    if result["ok"]:
        state["mt_version"] = version
        state["mt_sha"] = candidate["sha256"]
        state["mt_artifact"] = rec.get("artifact_path", "")
        save_state(state)
    return _finish_negative("neg-journal", base, {
        "source": {"mt": previous_mt},
        "target": {"mt": version},
        "components": [MT_ID],
        "manifests": {"mt_candidate_sha": candidate["sha256"]},
        "transactions": [{"component": MT_ID, "target": version,
                          "ok": result["ok"],
                          "stages": result["stages"]}],
        "app_state": {"registry": registry_record(APP_ID)},
        "engine_state": {"registry": registry_record(ENGINE_ID)},
        "result": {"corrupt_lines": len(corrupt),
                   "valid_lines": len(new_valid)},
        "checks": checks,
    })


def neg_runtime_marker(args) -> dict:
    state = load_state()
    base = _base_negative(state)
    control = os.path.join(INSTALL, ".auraloom-runtime-tx", "transactions")
    tx_dirs = sorted(os.listdir(control)) if os.path.isdir(control) else []
    tx_dir = None
    for name in reversed(tx_dirs):
        marker = os.path.join(control, name, "marker.json")
        if os.path.isfile(marker):
            tx_dir = os.path.join(control, name)
            break
    if tx_dir is None:
        raise SystemExit("no engine transaction marker to corrupt")
    marker = os.path.join(tx_dir, "marker.json")
    original = open(marker, "rb").read()
    with open(marker, "wb") as fh:
        fh.write(b'{"schema": 1, "state": "ACTIVATED", corrupt')
    try:
        updater = cr.RuntimeUpdater(install_engine(),
                                    current_manifest=load_engine_manifest(state))
        recovery = updater.recover()
        engine_ok = updater.verify().ok
    finally:
        with open(marker, "wb") as fh:
            fh.write(original)
    checks = {
        "no_actions_taken": len(recovery.actions) == 0,
        "warned_unreadable_marker": any(
            "unreadable marker" in warning
            for warning in recovery.warnings),
        "engine_unchanged": engine_ok,
    }
    return _finish_negative("neg-runtime-marker", base, {
        "source": {"engine": state["engine_revision"]},
        "target": {"engine": state["engine_revision"]},
        "components": [ENGINE_ID],
        "manifests": {"engine_manifest_digest":
                      state["engine_manifest_digest"]},
        "transactions": [{"component": ENGINE_ID,
                          "corrupted_tx": os.path.basename(tx_dir),
                          "warnings": recovery.warnings,
                          "actions": recovery.actions}],
        "app_state": {"registry": registry_record(APP_ID)},
        "engine_state": {"registry": registry_record(ENGINE_ID),
                         "verify_ok": engine_ok},
        "result": {"recovery": recovery.to_dict()},
        "checks": checks,
    })


NEGATIVES = {
    "compat": neg_compat,
    "corrupt": neg_corrupt,
    "health": neg_health,
    "after-rollback": neg_after_rollback,
    "integration": neg_integration,
    "repeat": neg_repeat,
    "journal": neg_journal,
    "runtime-marker": neg_runtime_marker,
}


def cmd_negative(args) -> dict:
    entry = NEGATIVES[args.case](args)
    return {"command": f"negative {args.case}", "status": entry["status"]}


# ---------------------------------------------------------------------------
# Summary
# ---------------------------------------------------------------------------
def cmd_restart(args) -> dict:
    result = app_restart(args.label)
    return {"command": "restart", "result": result}


def cmd_summary(args) -> dict:
    state = load_state()
    rows = evidence_rows()

    # Engine source must still be byte-identical: rebuild the full manifest.
    source_now = cr.build_manifest(ENGINE_SOURCE, revision="")
    source_unchanged = source_now.digest() == state.get("engine_source_digest")
    write_json(os.path.join(EVIDENCE, "engine_source_after.json"),
               {"source": ENGINE_SOURCE, "digest": source_now.digest(),
                "unchanged": source_unchanged, "at": utc_now()})

    # The user's real Auraloom/HF roots must be untouched.
    before = read_json(os.path.join(EVIDENCE, "real_user_before.json")) or {}
    real_env = before.get("env") or {}
    real_after = snapshot_with_env(real_env)
    real_unchanged = real_after == (before.get("roots") or {})

    preserved = preserved_state(state)
    ledger = ledger_entries()
    peak = max((entry.get("root_bytes") or 0 for entry in ledger), default=0)
    min_free = min((entry.get("free_bytes_B") or 0 for entry in ledger),
                   default=0)

    lines = [
        "# Sequential update matrix N -> N+4 - isolated real install",
        "",
        f"- generated: {utc_now()}",
        f"- root: `{ROOT}` (all writes on B:)",
        f"- peak work-dir size on B:: **{peak / 1e9:.2f} GB**",
        f"- minimum B: free: {min_free / 1e9:.2f} GB",
        f"- engine source unchanged (full manifest digest): **{source_unchanged}**",
        f"- real user Auraloom/HF roots unchanged: **{real_unchanged}**",
        f"- preserved markers (settings/profile/HF sentinel): "
        f"{preserved}",
        "",
        "| # | Scenario | From -> To | Components | Result | Restart | Notes |",
        "|---|---|---|---|---|---|---|",
    ]
    for index, row in enumerate(rows, 1):
        source = row.get("source") or {}
        target = row.get("target") or {}
        from_to = " / ".join(
            f"{key} {source.get(key, '-')}->{target.get(key, '-')}"
            for key in ("app", "mt", "engine")
            if source.get(key) or target.get(key))
        restart = (row.get("restart") or {}).get("status") or "-"
        note = ""
        if row["status"] != "PASS":
            failed = [name for name, value in (row.get("checks") or {}).items()
                      if value is False]
            note = ("failed checks: " + ", ".join(failed[:4])) if failed else ""
        finding_names = [name for name, value
                         in (row.get("findings") or {}).items()
                         if not (value or {}).get("ok")]
        if finding_names:
            note = "FINDING: " + ", ".join(finding_names) + \
                ("; " + note if note else "")
        if (row.get("result") or {}).get("note"):
            note = str(row["result"]["note"])
        lines.append(
            f"| {index} | {row['label']} | {from_to or '-'} | "
            f"{', '.join(row.get('components') or []) or '-'} | "
            f"**{row['status']}** | {restart} | {note} |")
    lines += [
        "",
        "## Per-scenario evidence",
        "",
        "Each row is stored as JSON next to this file: versions, component "
        "manifests/SHA-256, transaction stages, journal events, app and "
        "engine state, preserved data and restart check.",
        "",
    ]
    write_json(os.path.join(EVIDENCE, "summary.json"), {
        "rows": len(rows), "peak_bytes": peak, "min_free_bytes": min_free,
        "source_unchanged": source_unchanged,
        "real_user_unchanged": real_unchanged,
        "preserved": preserved,
        "statuses": {row["label"]: row["status"] for row in rows},
    })
    with open(os.path.join(EVIDENCE, "SUMMARY.md"), "w",
              encoding="utf-8") as fh:
        fh.write("\n".join(lines))
    return {"command": "summary", "rows": len(rows),
            "statuses": {row["label"]: row["status"] for row in rows},
            "source_unchanged": source_unchanged,
            "real_user_unchanged": real_unchanged,
            "preserved": preserved,
            "peak_bytes": peak, "min_free_bytes": min_free}


def cmd_status(args) -> dict:
    state = load_state()
    return {"command": "status", "state": state,
            "disk_free_B": disk_free(),
            "evidence": len(evidence_rows())}


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
COMMANDS = {
    "setup": cmd_setup,
    "step": cmd_step,
    "negative": cmd_negative,
    "restart": cmd_restart,
    "summary": cmd_summary,
    "status": cmd_status,
}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Sequential Component Lifecycle update matrix on an "
                    "isolated real installation (never run in CI).")
    parser.add_argument("--root", default=DEFAULT_ROOT)
    sub = parser.add_subparsers(dest="command", required=True)
    setup = sub.add_parser("setup")
    setup.add_argument("--force", action="store_true")
    step = sub.add_parser("step")
    step.add_argument("--n", type=int, choices=range(5), required=True)
    negative = sub.add_parser("negative")
    negative.add_argument("--case", required=True, choices=sorted(NEGATIVES))
    restart = sub.add_parser("restart")
    restart.add_argument("--label", default="manual")
    sub.add_parser("summary")
    sub.add_parser("status")
    return parser


def main(argv=None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass
    args = build_parser().parse_args(argv)
    setup_paths(args.root)
    global REAL_ENV_AT_START
    REAL_ENV_AT_START = {key: os.environ[key] for key in REAL_ENV_KEYS
                        if os.environ.get(key)}
    apply_environment()
    try:
        result = COMMANDS[args.command](args)
    except SystemExit:
        raise
    except BaseException as exc:  # noqa: BLE001 - visible failure
        traceback.print_exc()
        print(json.dumps({"command": args.command,
                          "error": f"{type(exc).__name__}: {exc}"},
                         ensure_ascii=False))
        return 1
    print(json.dumps(result, ensure_ascii=False, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
