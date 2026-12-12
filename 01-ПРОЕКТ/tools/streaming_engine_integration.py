"""Real Component Lifecycle integration of the Streaming Engine module.

Uses the *existing* lifecycle (ComponentManager, UpdateOrchestrator,
RollbackManager, health checks) - it does not add a second updater. The
candidate artifact is a real zip of ``auraloom_stream``; the active artifact
is what ``stream_component_loader`` puts on sys.path.

Modes:
  --mode update    install a new version and keep it active
  --mode rollback  install, then roll the previous version back
  --mode failure   install a broken candidate -> automatic rollback

Run:
  python tools/streaming_engine_integration.py --component-root <dir> --json
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
import zipfile
from typing import Any

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLS = os.path.join(ROOT, "tools")
if TOOLS not in sys.path:
    sys.path.insert(0, TOOLS)
# In an ONEDIR the bundled module lives in stream_pkg/ so that the bundle
# root never enters the engine interpreter's sys.path (foreign pyd files).
for _base in (ROOT, os.path.join(ROOT, "stream_pkg")):
    if _base not in sys.path:
        sys.path.insert(0, _base)

from auraloom_stream import manifest as stream_manifest  # noqa: E402
from component_contracts import (  # noqa: E402
    ComponentManifest,
    ComponentStatus,
    sha256_file,
)
from component_health import ComponentHealthMonitor  # noqa: E402
from component_manager import ComponentManager  # noqa: E402
from component_orchestrator import UpdateOrchestrator  # noqa: E402
from component_rollback import RollbackManager  # noqa: E402
from update_journal import UpdateJournal  # noqa: E402

COMPONENT_ID = "engine.streaming"
RUNTIME_COMPONENT_ID = "engine.runtime"


def _source_root() -> str:
    """Bundled module: repository root, or stream_pkg/ inside an ONEDIR."""
    for base in (os.path.join(ROOT, "auraloom_stream"),
                 os.path.join(ROOT, "stream_pkg", "auraloom_stream")):
        if os.path.isdir(base):
            return base
    return os.path.join(ROOT, "auraloom_stream")


SOURCE_ROOT = _source_root()
SMOKE = os.path.join(TOOLS, "streaming_engine_smoke.py")
BASE_VERSION = "0.9.0"
GOOD_VERSION = "1.0.0"
BAD_VERSION = "1.0.1-bad"
HOST_VERSION = "2026.12.10-rc5.13"


def _engine_python() -> str:
    try:
        sys.path.insert(0, os.path.join(ROOT, "app"))
        import studio_paths as sp

        found = sp.engine_python()
        if found:
            return found
    except Exception:  # noqa: BLE001 - CLI may run without the app tree
        pass
    return sys.executable


def _run_smoke(artifact: str) -> dict[str, Any]:
    python = _engine_python()
    cmd = [python, SMOKE, "--artifact", artifact, "--json"]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True,
                              encoding="utf-8", errors="replace",
                              timeout=180, check=False)
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
    data = None
    for line in reversed((proc.stdout or "").splitlines()):
        line = line.strip()
        if not line:
            continue
        try:
            data = json.loads(line)
            break
        except json.JSONDecodeError:
            continue
    if data is None:
        return {"ok": False,
                "error": (proc.stderr or proc.stdout or "no JSON")[-400:]}
    data["returncode"] = proc.returncode
    return data


def _make_candidate(root: str, version: str, broken: bool = False) -> str:
    target_dir = os.path.join(root, "candidates", version)
    os.makedirs(target_dir, exist_ok=True)
    target = os.path.join(target_dir, f"auraloom_stream-{version}.zip")
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        for base, dirs, files in os.walk(SOURCE_ROOT):
            dirs[:] = sorted(d for d in dirs if d != "__pycache__")
            for name in sorted(files):
                if not name.endswith(".py"):
                    continue
                full = os.path.join(base, name)
                rel = os.path.relpath(full, SOURCE_ROOT).replace(os.sep, "/")
                with open(full, "rb") as fh:
                    data = fh.read()
                if broken and rel == "core/runtime.py":
                    data += (b"\nraise RuntimeError("
                             b"'controlled streaming engine failure')\n")
                archive.writestr(f"auraloom_stream/{rel}", data)
        archive.writestr("auraloom_stream/_build_info.py",
                         f'BUILD = "{version}"\n')
    return target


def _manifest(version: str, artifact: str, build_id: str) -> ComponentManifest:
    return ComponentManifest(
        component_id=COMPONENT_ID,
        name=stream_manifest.COMPONENT_NAME,
        version=version,
        build_id=build_id,
        api_contract=1,
        compatible_host=">=2026.12.10",
        compatible_engine=">=1.0.0",
        python_requires=">=3.10",
        dependencies={"numpy": ">=1.26"},
        required_components={RUNTIME_COMPONENT_ID: ">=1.0.0"},
        health_profile="streaming-engine",
        artifact_sha256=sha256_file(artifact),
        artifact_path=artifact,
        platform="win32",
        arch="x64",
        update_channel="experimental",
        resources={"ram_mb": 64, "gpu_required": False},
        metadata={
            "api_contract_version": "1.0.0",
            "required_api_contracts": {RUNTIME_COMPONENT_ID: ">=1.0.0"},
            "update_channel": "experimental",
            "platform": "win32",
            "arch": "x64",
        },
    )


def _register_base(manager: ComponentManager) -> None:
    if manager.get(RUNTIME_COMPONENT_ID) is None:
        manager.register({
            "component_id": RUNTIME_COMPONENT_ID,
            "name": "Auraloom Engine Runtime",
            "version": "1.0.0",
            "build_id": "runtime-base",
            "api_contract": 1,
            "metadata": {"api_contract_version": "1.0.0"},
        }, artifact_path=ROOT, state=ComponentStatus.ACTIVE.value)
    if manager.get(COMPONENT_ID) is not None:
        return
    manager.register(
        ComponentManifest(
            component_id=COMPONENT_ID,
            name=stream_manifest.COMPONENT_NAME,
            version=BASE_VERSION,
            build_id="bundled",
            api_contract=1,
            compatible_host="any",
            compatible_engine="any",
            python_requires="any",
            artifact_sha256=stream_manifest.module_digest(),
            platform="win32",
            arch="x64",
            update_channel="experimental",
            metadata={"api_contract_version": "1.0.0"},
        ),
        artifact_path=SOURCE_ROOT,
        state=ComponentStatus.ACTIVE.value,
    )


def _health_checks(artifact: str):
    def integrity(ctx):
        actual = sha256_file(artifact)
        return "PASS", f"sha256 {actual[:16]}", {"sha256": actual}

    def import_and_contract(ctx):
        data = _run_smoke(artifact)
        ok = bool(data.get("ok"))
        return ("PASS" if ok else "FAIL",
                f"build={data.get('build') or 'base'} "
                f"chunks={(data.get('checks') or {}).get('chunks')}",
                {"smoke": {k: v for k, v in data.items() if k != "checks"},
                 "checks": data.get("checks") or {}})

    return [(1, "artifact_integrity", integrity),
            (2, "import_contract_session", import_and_contract)]


def run_integration(component_root: str | None = None,
                    mode: str = "update") -> dict[str, Any]:
    root = (component_root or os.environ.get("AURALOOM_COMPONENT_ROOT")
            or os.path.join(os.environ.get("LOCALAPPDATA")
                            or os.path.expanduser("~"),
                            "Auraloom", "components"))
    os.makedirs(root, exist_ok=True)
    manager = ComponentManager(root=root)
    journal = UpdateJournal(path=os.path.join(root, "journal.jsonl"))
    orchestrator = UpdateOrchestrator(manager=manager, journal=journal,
                                      health=ComponentHealthMonitor())
    rollback = RollbackManager(manager)
    _register_base(manager)
    before = manager.get(COMPONENT_ID)

    if mode == "failure":
        version = BAD_VERSION
        candidate = _make_candidate(root, version, broken=True)
    else:
        version = GOOD_VERSION
        candidate = _make_candidate(root, version, broken=False)
    manifest = _manifest(version, candidate, f"integration-{mode}")

    backup_dir = ""
    if mode == "rollback":
        backup_dir = os.path.join(root, "manual-backup",
                                  str(int(time.time())))
        rollback.backup_active(COMPONENT_ID, backup_dir)

    result = orchestrator.update_component(
        COMPONENT_ID, manifest, candidate,
        host_version=HOST_VERSION, engine_version="1.0.0",
        python_version=".".join(str(x) for x in sys.version_info[:3]),
        health_checks=_health_checks(candidate),
        integration_check=lambda ctx: bool(_run_smoke(candidate).get("ok")),
        control_operation=lambda ctx: bool(
            os.path.isdir(SOURCE_ROOT)
            and os.path.isfile(os.path.join(SOURCE_ROOT, "manifest.py"))),
    )
    after_update = manager.get(COMPONENT_ID)
    active_after_update = (after_update.artifact_path if after_update else "")
    update_smoke = _run_smoke(active_after_update) if active_after_update else {}

    rollback_result: dict[str, Any] = {}
    rollback_smoke: dict[str, Any] = {}
    if mode == "rollback" and result.get("ok"):
        try:
            record = rollback.restore(COMPONENT_ID, backup_dir=backup_dir)
            rollback_result = {"ok": True,
                               "version": record.version,
                               "artifact_path": record.artifact_path}
            rollback_smoke = _run_smoke(record.artifact_path)
        except Exception as exc:  # noqa: BLE001
            rollback_result = {"ok": False,
                               "error": f"{type(exc).__name__}: {exc}"}

    after = manager.get(COMPONENT_ID)
    return {
        "component_root": root,
        "component_id": COMPONENT_ID,
        "mode": mode,
        "before": before.to_dict() if before else None,
        "candidate_version": version,
        "candidate_artifact": candidate,
        "result": result,
        "active_after_update": active_after_update,
        "update_smoke": update_smoke,
        "rollback": rollback_result,
        "rollback_smoke": rollback_smoke,
        "after": after.to_dict() if after else None,
        "journal_entries": len(journal.read()),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--component-root", default=None)
    parser.add_argument("--mode", default="update",
                        choices=("update", "rollback", "failure"))
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    data = run_integration(args.component_root, args.mode)
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:  # noqa: BLE001
            pass
    if args.json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
    else:
        result = data["result"]
        print(f"mode: {data['mode']}")
        print(f"candidate: {data['candidate_version']}")
        print(f"ok: {result.get('ok')} status: {result.get('status')}")
        if result.get("error"):
            print(f"error: {result['error']}")
        if result.get("rollback"):
            print(f"rollback: {result['rollback']}")
        print(f"active after update: {data['active_after_update']}")
        print(f"update smoke: {data['update_smoke'].get('build')} "
              f"ok={data['update_smoke'].get('ok')}")
        if data["rollback"]:
            print(f"manual rollback: {data['rollback']}")
            print(f"rollback smoke: {data['rollback_smoke'].get('build')} "
                  f"ok={data['rollback_smoke'].get('ok')}")
        after = data.get("after") or {}
        print(f"final: {after.get('version')} {after.get('state')}")
    ok = bool(data["result"].get("ok"))
    if args.mode == "failure":
        rollback_ok = bool((data["result"].get("rollback") or {}).get("ok"))
        return 0 if (not ok and rollback_ok) else 1
    if args.mode == "rollback":
        return 0 if (ok and data["rollback"].get("ok")
                     and data["rollback_smoke"].get("ok")) else 1
    return 0 if (ok and data["update_smoke"].get("ok")) else 1


if __name__ == "__main__":
    raise SystemExit(main())
