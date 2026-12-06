"""Интеграция Component Lifecycle System с реальным MT.Marian.

Модуль не является isolated sandbox-тестом: он использует фактический
`tools/live_translate.py` как артефакт компонента и выполняет реальный
перевод через `Engine` из этого же файла.

Запуск:
    python tools/mt_marian_integration.py
    python tools/mt_marian_integration.py --failure
    python tools/mt_marian_integration.py --component-root C:\\tmp\\auraloom-components

По умолчанию используется реальный каталог компонентов Auraloom
(`%LOCALAPPDATA%\\Auraloom\\components`). Режим `--failure` использует
временный артефакт с контролируемой ошибкой и не повреждает рабочий
компонент.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from typing import Any

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLS = os.path.join(ROOT, "tools")
if TOOLS not in sys.path:
    sys.path.insert(0, TOOLS)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from component_contracts import (
    ComponentManifest,
    ComponentStatus,
    sha256_file,
)
from component_manager import ComponentManager
from component_health import ComponentHealthMonitor
from component_orchestrator import UpdateOrchestrator
from update_journal import UpdateJournal

COMPONENT_ID = "mt.marian"
SOURCE_ARTIFACT = os.path.join(TOOLS, "live_translate.py")
BASE_VERSION = "1.0.0"
GOOD_VERSION = "1.1.0"
BAD_VERSION = "1.1.1-bad"


def _import_module(path: str, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load module spec: {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _engine_python() -> str | None:
    try:
        sys.path.insert(0, os.path.join(ROOT, "app"))
        import studio_paths as sp

        return sp.engine_python()
    except Exception:  # noqa: BLE001
        return None


def _run_engine_smoke(artifact: str, direction: str):
    python = _engine_python()
    if not python:
        return "FAIL", "engine python not found", {"python": None}
    t0 = time.perf_counter()
    cmd = [
        python,
        os.path.join(TOOLS, "mt_marian_smoke.py"),
        "--artifact",
        artifact,
        "--direction",
        direction,
    ]
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=300,
            check=False,
        )
    except Exception as exc:  # noqa: BLE001
        return "FAIL", f"{type(exc).__name__}: {exc}", {
            "elapsed_s": round(time.perf_counter() - t0, 3),
        }
    elapsed = time.perf_counter() - t0
    stdout = (proc.stdout or "").strip()
    # smoke-скрипт печатает JSON последней строкой.
    data = None
    for line in reversed(stdout.splitlines()):
        line = line.strip()
        if not line:
            continue
        try:
            data = json.loads(line)
            break
        except json.JSONDecodeError:
            continue
    if data is None:
        detail = (proc.stderr or stdout or "no JSON from engine smoke").strip()
        return "FAIL", detail[:500], {
            "elapsed_s": round(elapsed, 3),
            "returncode": proc.returncode,
            "stdout": stdout[-500:],
            "stderr": (proc.stderr or "")[-500:],
        }
    if not data.get("ok"):
        return "FAIL", f"{data.get('direction')}: пустой перевод", {
            "elapsed_s": round(elapsed, 3),
            "result": data.get("result", ""),
            "returncode": proc.returncode,
        }
    return "PASS", f"{data.get('direction')}: {data.get('result')!r}", {
        "elapsed_s": round(elapsed, 3),
        "result": data.get("result", ""),
        "input": data.get("input", ""),
        "returncode": proc.returncode,
    }


def _real_translation_ru_es(ctx: dict[str, Any]):
    return _run_engine_smoke(ctx["artifact_path"], "ru-es")


def _real_translation_es_ru(ctx: dict[str, Any]):
    return _run_engine_smoke(ctx["artifact_path"], "es-ru")


def _health_checks(artifact: str):
    def artifact_integrity(ctx):
        return "PASS", "sha256 present", {"sha256": sha256_file(artifact)}

    def import_module(ctx):
        try:
            _import_module(artifact, "mt_marian_import_check")
            return "PASS", "module imported", {}
        except Exception as exc:  # noqa: BLE001
            return "FAIL", f"{type(exc).__name__}: {exc}", {
                "exception": type(exc).__name__,
            }

    def compile_ok(ctx):
        import py_compile

        try:
            py_compile.compile(artifact, doraise=True)
            return "PASS", "py_compile ok", {}
        except Exception as exc:  # noqa: BLE001
            return "FAIL", f"{type(exc).__name__}: {exc}", {}

    def smoke_split_sentences(ctx):
        try:
            module = _import_module(artifact, "mt_marian_split_check")
            parts = module.split_sentences("Привет. Как дела?")
            if len(parts) < 2:
                return "FAIL", "split_sentences returned too few parts", {
                    "parts": parts,
                }
            return "PASS", "split_sentences smoke ok", {"parts": len(parts)}
        except Exception as exc:  # noqa: BLE001
            return "FAIL", f"{type(exc).__name__}: {exc}", {}

    return [
        (1, "artifact_integrity", artifact_integrity),
        (1, "import", import_module),
        (1, "compile", compile_ok),
        (2, "smoke_split_sentences", smoke_split_sentences),
        (3, "real_translation_ru_es", _real_translation_ru_es),
        (3, "real_translation_es_ru", _real_translation_es_ru),
    ]


def _make_candidate(root: str, version: str, broken: bool = False) -> str:
    dst_dir = os.path.join(root, "candidates", version)
    os.makedirs(dst_dir, exist_ok=True)
    dst = os.path.join(dst_dir, "live_translate.py")
    shutil.copy2(SOURCE_ARTIFACT, dst)
    if broken:
        with open(dst, "a", encoding="utf-8") as fh:
            fh.write("\nraise RuntimeError('controlled mt.marian failure')\n")
    return dst


def _base_manifest(version: str, build_id: str, artifact: str) -> ComponentManifest:
    return ComponentManifest(
        component_id=COMPONENT_ID,
        name="MT Marian",
        version=version,
        build_id=build_id,
        api_contract=1,
        compatible_host="any",
        compatible_engine="any",
        python_requires="any",
        dependencies={"transformers": "any", "sentencepiece": "any"},
        health_profile="mt-marian",
        artifact_sha256=sha256_file(artifact),
        artifact_path=artifact,
    )


def _register_base(manager: ComponentManager) -> None:
    if manager.get(COMPONENT_ID) is not None:
        return
    manager.register(
        {
            "component_id": COMPONENT_ID,
            "name": "MT Marian",
            "version": BASE_VERSION,
            "build_id": "base",
            "api_contract": 1,
            "compatible_host": "any",
            "compatible_engine": "any",
            "python_requires": "any",
            "dependencies": {"transformers": "any", "sentencepiece": "any"},
            "health_profile": "mt-marian",
            "artifact_sha256": sha256_file(SOURCE_ARTIFACT),
            "artifact_path": SOURCE_ARTIFACT,
        },
        state=ComponentStatus.ACTIVE.value,
    )


def run_integration(component_root: str | None = None,
                    failure: bool = False) -> dict[str, Any]:
    root = component_root or os.environ.get("AURALOOM_COMPONENT_ROOT")
    if not root:
        root = os.path.join(
            os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"),
            "Auraloom",
            "components",
        )
    os.makedirs(root, exist_ok=True)

    manager = ComponentManager(root=root)
    journal = UpdateJournal(path=os.path.join(root, "journal.jsonl"))
    health = ComponentHealthMonitor()
    orchestrator = UpdateOrchestrator(manager=manager, journal=journal, health=health)

    _register_base(manager)
    before = manager.get(COMPONENT_ID)

    if failure:
        candidate_version = BAD_VERSION
        candidate = _make_candidate(root, candidate_version, broken=True)
        manifest = _base_manifest(candidate_version, "integration-bad", candidate)
    else:
        candidate_version = GOOD_VERSION
        candidate = _make_candidate(root, candidate_version, broken=False)
        manifest = _base_manifest(candidate_version, "integration-good", candidate)

    result = orchestrator.update_component(
        COMPONENT_ID,
        manifest,
        candidate,
        health_checks=_health_checks(candidate),
        integration_check=lambda ctx: _real_translation_ru_es(ctx)[0] == "PASS",
        control_operation=lambda ctx: _real_translation_es_ru(ctx)[0] == "PASS",
    )

    after = manager.get(COMPONENT_ID)
    diagnostic_zip = None
    try:
        import platform

        sys.path.insert(0, os.path.join(ROOT, "tools"))
        import component_diagnostics as cd
        reports_dir = os.path.join(os.path.expanduser("~"), "Documents",
                                  "Auraloom-Reports")
        os.makedirs(reports_dir, exist_ok=True)
        zip_path = os.path.join(
            reports_dir,
            f"mt-marian-{'failure' if failure else 'success'}-"
            f"{int(time.time())}.zip")
        cd.build_component_report(
            zip_path,
            transaction=result.get("transaction", {}),
            environment={
                "app_version": "2026.12.10-rc5.13",
                "build_id": "24c4483",
                "os": {
                    "system": platform.system(),
                    "release": platform.release(),
                    "machine": platform.machine(),
                },
            },
        )
        diagnostic_zip = zip_path
    except Exception as exc:  # noqa: BLE001
        diagnostic_zip = f"ERROR: {type(exc).__name__}: {exc}"
    post_rollback_checks: dict[str, Any] = {}
    if failure and after is not None and after.artifact_path:
        post_rollback_checks["ru_es"] = _run_engine_smoke(
            after.artifact_path, "ru-es")
        post_rollback_checks["es_ru"] = _run_engine_smoke(
            after.artifact_path, "es-ru")
    return {
        "component_root": root,
        "component_id": COMPONENT_ID,
        "mode": "failure" if failure else "success",
        "before": before.to_dict() if before else None,
        "candidate_version": candidate_version,
        "candidate_artifact": candidate,
        "result": result,
        "after": after.to_dict() if after else None,
        "post_rollback_checks": post_rollback_checks,
        "diagnostic_zip": diagnostic_zip,
        "journal_entries": len(journal.read()),
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Интеграция Component Lifecycle с реальным MT.Marian")
    parser.add_argument("--failure", action="store_true",
                        help="запустить контролируемый отказ")
    parser.add_argument("--component-root", default=None,
                        help="каталог компонентов Auraloom")
    parser.add_argument("--json", action="store_true", help="вывести JSON")
    args = parser.parse_args()

    data = run_integration(
        component_root=args.component_root,
        failure=args.failure,
    )
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:  # noqa: BLE001
            pass
    if args.json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
    else:
        res = data["result"]
        print(f"component_root: {data['component_root']}")
        print(f"mode: {data['mode']}")
        print(f"candidate: {data['candidate_version']}")
        print(f"ok: {res.get('ok')}")
        print(f"status: {res.get('status')}")
        if res.get("error"):
            print(f"error: {res['error']}")
        if res.get("rollback"):
            print(f"rollback: {res['rollback']}")
        after = data.get("after") or {}
        print(f"active version after: {after.get('version')}")
        print(f"active state after: {after.get('state')}")
        print(f"active artifact: {after.get('artifact_path')}")
        print(f"journal entries: {data['journal_entries']}")
    return 0 if data["result"].get("ok", False) == (not args.failure) else 1


if __name__ == "__main__":
    raise SystemExit(main())
PY