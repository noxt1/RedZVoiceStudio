"""Пилотная проверка Component Lifecycle на MT.Marian.

Запускается в изолированном каталоге компонентов и не меняет реальную
установку. Создаёт хорошую и заведомо неисправную тестовые версии
компонента, прогоняет обновление, rollback и повторную проверку.
"""

from __future__ import annotations

import importlib.util
import os
import py_compile
import shutil
import sys
import tempfile
from typing import Any

ROOT = os.path.dirname(os.path.abspath(__file__))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from component_contracts import ComponentManifest, ComponentStatus
from component_health import ComponentHealthMonitor
from component_manager import ComponentManager
from component_orchestrator import UpdateOrchestrator
from update_journal import UpdateJournal


COMPONENT_ID = "mt.marian"
BASE_VERSION = "1.0.0"
GOOD_VERSION = "1.1.0"
BAD_VERSION = "1.1.1-bad"


def _source_live_translate() -> str:
    return os.path.join(ROOT, "live_translate.py")


def _import_module(path: str, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError("cannot load module spec")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _health_checks(context: dict[str, Any]):
    artifact = context["artifact_path"]

    def artifact_integrity(ctx):
        from component_contracts import sha256_file
        return "PASS", "sha256 present", {"sha256": sha256_file(artifact)}

    def import_module(ctx):
        try:
            _import_module(artifact, "mt_marian_candidate")
            return "PASS", "module imported", {}
        except Exception as exc:  # noqa: BLE001
            return "FAIL", f"{type(exc).__name__}: {exc}", {"exception": type(exc).__name__}

    def compile_ok(ctx):
        try:
            py_compile.compile(artifact, doraise=True)
            return "PASS", "py_compile ok", {}
        except Exception as exc:  # noqa: BLE001
            return "FAIL", f"{type(exc).__name__}: {exc}", {}

    def smoke_inference(ctx):
        try:
            module = _import_module(artifact, "mt_marian_smoke")
            parts = module.split_sentences("Привет. Как дела?")
            if len(parts) < 2:
                return "FAIL", "split_sentences returned too few parts", {"parts": parts}
            return "PASS", "split_sentences smoke ok", {"parts": len(parts)}
        except Exception as exc:  # noqa: BLE001
            return "FAIL", f"{type(exc).__name__}: {exc}", {}

    return [
        (1, "artifact_integrity", artifact_integrity),
        (1, "import", import_module),
        (1, "compile", compile_ok),
        (2, "smoke_inference", smoke_inference),
    ]


def _make_candidate(root: str, version: str, broken: bool = False) -> str:
    src = _source_live_translate()
    dst_dir = os.path.join(root, "candidates", version)
    os.makedirs(dst_dir, exist_ok=True)
    dst = os.path.join(dst_dir, "live_translate.py")
    shutil.copy2(src, dst)
    if broken:
        with open(dst, "a", encoding="utf-8") as fh:
            fh.write("\nraise RuntimeError('controlled mt.marian failure')\n")
    return dst


def run_pilot(component_root: str | None = None) -> dict[str, Any]:
    root = component_root or tempfile.mkdtemp(prefix="auraloom-component-pilot-")
    os.makedirs(root, exist_ok=True)
    manager = ComponentManager(root=root)
    journal = UpdateJournal(path=os.path.join(root, "journal.jsonl"))
    health = ComponentHealthMonitor()
    orchestrator = UpdateOrchestrator(manager=manager, journal=journal, health=health)

    source = _source_live_translate()
    # Базовая активная версия.
    manager.register({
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
        "artifact_sha256": __import__("component_contracts").sha256_file(source),
        "artifact_path": source,
    }, state=ComponentStatus.ACTIVE.value)

    results: dict[str, Any] = {"root": root}

    # 1. Хорошее обновление.
    good_candidate = _make_candidate(root, GOOD_VERSION, broken=False)
    good_manifest = ComponentManifest(
        component_id=COMPONENT_ID,
        name="MT Marian",
        version=GOOD_VERSION,
        build_id="pilot-good",
        api_contract=1,
        compatible_host="any",
        compatible_engine="any",
        python_requires="any",
        dependencies={"transformers": "any", "sentencepiece": "any"},
        health_profile="mt-marian",
        artifact_sha256=__import__("component_contracts").sha256_file(good_candidate),
        artifact_path=good_candidate,
    )
    good_result = orchestrator.update_component(
        COMPONENT_ID, good_manifest, good_candidate,
        health_checks=_health_checks({"artifact_path": good_candidate}),
        control_operation=lambda ctx: True,
    )
    results["good_update"] = good_result

    # 2. Контролируемый отказ.
    bad_candidate = _make_candidate(root, BAD_VERSION, broken=True)
    bad_manifest = ComponentManifest(
        component_id=COMPONENT_ID,
        name="MT Marian",
        version=BAD_VERSION,
        build_id="pilot-bad",
        api_contract=1,
        compatible_host="any",
        compatible_engine="any",
        python_requires="any",
        dependencies={"transformers": "any", "sentencepiece": "any"},
        health_profile="mt-marian",
        artifact_sha256=__import__("component_contracts").sha256_file(bad_candidate),
        artifact_path=bad_candidate,
    )
    bad_result = orchestrator.update_component(
        COMPONENT_ID, bad_manifest, bad_candidate,
        health_checks=_health_checks({"artifact_path": bad_candidate}),
        control_operation=lambda ctx: True,
    )
    results["bad_update"] = bad_result

    final = manager.get(COMPONENT_ID)
    results["final_component"] = final.to_dict() if final else None
    results["journal_entries"] = len(journal.read())
    return results


if __name__ == "__main__":
    import json
    print(json.dumps(run_pilot(), ensure_ascii=False, indent=2))
