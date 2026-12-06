"""Auraloom Component Diagnostic Collector.

Создаёт диагностический ZIP для обновления компонента. В архив попадают
только структурированные данные транзакции и безопасный снимок среды;
сырые логи с речью и путями пользователя не включаются.
"""

from __future__ import annotations

import json
import os
import zipfile
from typing import Any

try:
    import diagnostics_core as dc
except Exception:  # noqa: BLE001
    dc = None


ALLOWED_ENV_KEYS = {
    "app_version", "build_id", "os", "cpu", "gpu", "ram_mb", "python",
    "engine", "workspace_hash", "process",
}


def _safe_env(environment: dict[str, Any] | None) -> dict[str, Any]:
    environment = dict(environment or {})
    out: dict[str, Any] = {}
    for key, value in environment.items():
        if key in ALLOWED_ENV_KEYS:
            out[key] = value
    # Убираем пути пользователя из вложенных словарей.
    for key in ("os", "process", "engine"):
        if isinstance(out.get(key), dict):
            cleaned = {}
            for k, v in out[key].items():
                if isinstance(v, str) and ("\\" in v or "/" in v):
                    # Путь не diagnostic-safe.
                    if k.lower() not in ("system", "release", "machine", "state"):
                        continue
                cleaned[k] = v
            out[key] = cleaned
    return out


def _write_json(zf: zipfile.ZipFile, name: str, data: Any) -> None:
    zf.writestr(name, json.dumps(data, ensure_ascii=False, indent=2))


def _sanitize_transaction(tx: dict[str, Any]) -> dict[str, Any]:
    tx = dict(tx or {})
    before = tx.get("before") if isinstance(tx.get("before"), dict) else {}
    after = tx.get("after") if isinstance(tx.get("after"), dict) else {}
    candidate = tx.get("candidate") if isinstance(tx.get("candidate"), dict) else {}
    rollback = tx.get("rollback") if isinstance(tx.get("rollback"), dict) else {}
    failure = tx.get("failure") if isinstance(tx.get("failure"), dict) else {}
    stages = []
    for stage in (tx.get("stages") or []):
        if not isinstance(stage, dict):
            continue
        stages.append({
            "name": stage.get("name"),
            "status": stage.get("status"),
            "elapsed_s": stage.get("elapsed_s"),
            "level": stage.get("level"),
            "timestamp": stage.get("timestamp"),
        })
    sanitized_failure = {
        "type": failure.get("type"),
        "stage": failure.get("stage"),
        "reason_code": failure.get("reason_code"),
    }
    if "message" in failure:
        sanitized_failure["message_chars"] = len(str(failure.get("message") or ""))
    if "traceback" in failure or "detail" in failure:
        text = failure.get("traceback", failure.get("detail", ""))
        sanitized_failure["traceback_chars"] = len(str(text or ""))
    return {
        "transaction_id": tx.get("transaction_id"),
        "component_id": tx.get("component_id"),
        "mode": tx.get("mode"),
        "started_at": tx.get("started_at"),
        "finished_at": tx.get("finished_at"),
        "status": tx.get("status"),
        "before": {
            "version": before.get("version"),
            "state": before.get("state"),
            "api_contract": before.get("api_contract"),
        },
        "candidate": {
            "version": candidate.get("version"),
            "build_id": candidate.get("build_id"),
            "api_contract": candidate.get("api_contract"),
            "dependencies": candidate.get("dependencies"),
        },
        "after": {
            "version": after.get("version"),
            "state": after.get("state"),
            "api_contract": after.get("api_contract"),
        },
        "rollback": {
            "ok": rollback.get("ok"),
            "type": rollback.get("type"),
        },
        "stages": stages,
        "failure": sanitized_failure,
        "artifacts": [os.path.basename(str(p)) for p in (tx.get("artifacts") or [])],
    }


def _sanitize_health(items) -> list[dict[str, Any]]:
    out = []
    for item in (items or []):
        if hasattr(item, "to_dict"):
            item = item.to_dict()
        if not isinstance(item, dict):
            continue
        out.append({
            "component_id": item.get("component_id"),
            "level": item.get("level"),
            "stage": item.get("stage"),
            "status": item.get("status"),
            "elapsed_s": item.get("elapsed_s"),
            "metrics": item.get("metrics") if isinstance(item.get("metrics"), dict) else {},
        })
    return out


def build_component_report(
    path: str,
    transaction: dict[str, Any] | None = None,
    manifest: dict[str, Any] | None = None,
    health: list[dict[str, Any]] | list[Any] | None = None,
    compatibility: dict[str, Any] | None = None,
    dependency_report: dict[str, Any] | None = None,
    rollback: dict[str, Any] | None = None,
    integrity: dict[str, Any] | None = None,
    environment: dict[str, Any] | None = None,
    app_version: str = "unknown",
    extra_files: dict[str, str] | None = None,
) -> str:
    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    transaction = _sanitize_transaction(transaction or {})
    manifest = manifest or {}
    if isinstance(manifest, dict):
        manifest = {k: (os.path.basename(v) if k == "artifact_path" and isinstance(v, str) else v)
                    for k, v in manifest.items()}
    health = _sanitize_health(health)
    compatibility = compatibility or {}
    dependency_report = dependency_report or {}
    rollback = rollback or {}
    integrity = integrity or {}
    environment = _safe_env(environment)

    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        _write_json(zf, "transaction.json", transaction)
        _write_json(zf, "component_manifest.json", manifest)
        _write_json(zf, "component_update_report.json", {
            "transaction_id": transaction.get("transaction_id"),
            "component_id": transaction.get("component_id"),
            "status": transaction.get("status"),
            "started_at": transaction.get("started_at"),
            "finished_at": transaction.get("finished_at"),
            "failure": transaction.get("failure", {}),
            "stages": transaction.get("stages", []),
        })
        _write_json(zf, "health_check.json", health)
        _write_json(zf, "compatibility_report.json", compatibility)
        _write_json(zf, "dependency_report.json", dependency_report)
        _write_json(zf, "rollback.json", rollback)
        _write_json(zf, "integrity.json", integrity)
        _write_json(zf, "environment.json", environment)
        # Безопасные логи: только факт наличия, без содержимого.
        zf.writestr("installer.log", "installer log is not included in raw form\n")
        zf.writestr("engine.log", "engine log is not included in raw form\n")
        zf.writestr("failure_traceback.log", json.dumps(
            transaction.get("failure", {}), ensure_ascii=False))
        zf.writestr("README.txt", "Auraloom component diagnostic report\n")
        for name, content in (extra_files or {}).items():
            # Не позволяем записать произвольный путь.
            safe_name = os.path.basename(name)
            zf.writestr(safe_name, content)

    return path
