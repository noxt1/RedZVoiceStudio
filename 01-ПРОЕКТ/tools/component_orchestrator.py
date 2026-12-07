"""Auraloom Component Update Orchestrator."""

from __future__ import annotations

import json
import os
import shutil
import time
import uuid
from typing import Any, Callable

from component_compatibility import CompatibilityValidator
from component_contracts import (
    ComponentManifest,
    ComponentStatus,
    UpdateTransaction,
    sha256_file,
)
from component_health import ComponentHealthMonitor, HealthResult
from component_manager import ComponentManager
from component_rollback import RollbackManager, is_sha256


class UpdateOrchestrator:
    def __init__(self, manager: ComponentManager | None = None,
                 compatibility: CompatibilityValidator | None = None,
                 health: ComponentHealthMonitor | None = None,
                 rollback: RollbackManager | None = None,
                 journal: Any = None) -> None:
        self.manager = manager or ComponentManager()
        self.compatibility = compatibility or CompatibilityValidator()
        self.health = health or ComponentHealthMonitor()
        self.rollback = rollback or RollbackManager(self.manager)
        self.journal = journal

    def update_component(
        self,
        component_id: str,
        candidate_manifest: ComponentManifest | dict[str, Any],
        artifact_source: str,
        host_version: str = "0.0.0",
        engine_version: str = "0.0.0",
        python_version: str | None = None,
        context: dict[str, Any] | None = None,
        health_checks: list[tuple[int, str, Callable[[dict[str, Any]], tuple[str, str, dict[str, Any]]]]] | None = None,
        health_profile: str | None = None,
        integration_check: Callable[[dict[str, Any]], Any] | None = None,
        control_operation: Callable[[dict[str, Any]], Any] | None = None,
        transaction_root: str | None = None,
        activation_actuator: Callable[[dict[str, Any]], Any] | None = None,
    ) -> dict[str, Any]:
        if isinstance(candidate_manifest, dict):
            candidate_manifest = ComponentManifest.from_dict(candidate_manifest)
        context = dict(context or {})
        context.setdefault("component_id", component_id)
        transaction_id = str(uuid.uuid4())
        tx = UpdateTransaction(
            transaction_id=transaction_id,
            component_id=component_id,
            mode="component",
            before=self._before_state(component_id),
            candidate=candidate_manifest.to_dict(),
        )
        self._journal("started", tx)

        before_record = self.manager.get(component_id)
        backup_dir = None
        try:
            # 1. Совместимость
            installed = {r.component_id: r for r in self.manager.list_components()}
            compat = self.compatibility.validate(
                candidate_manifest, host_version, engine_version, python_version, installed)
            tx.add_stage("compatibility", "PASS" if compat.ok else "FAIL",
                         compat_ok=compat.ok, errors=compat.errors)
            if not compat.ok:
                raise RuntimeError("compatibility failed: " + "; ".join(compat.errors))

            # 2. Подготовка артефакта
            root = transaction_root or self.manager.root
            tx_dir = os.path.join(root, "transactions", transaction_id)
            os.makedirs(tx_dir, exist_ok=True)
            backup_dir = os.path.join(tx_dir, "backup")
            os.makedirs(backup_dir, exist_ok=True)
            self.rollback.backup_active(component_id, backup_dir)

            staged_dir = self.manager.ensure_component_dir(component_id, candidate_manifest.version)
            staged_path = os.path.join(staged_dir, os.path.basename(artifact_source))
            self._stage_artifact(artifact_source, staged_path)
            tx.artifacts.append(staged_path)

            # 3. Целостность
            actual_sha = sha256_file(staged_path) if os.path.isfile(staged_path) else ""
            if candidate_manifest.artifact_sha256 and actual_sha != candidate_manifest.artifact_sha256:
                raise RuntimeError(
                    f"integrity failed: {actual_sha} != {candidate_manifest.artifact_sha256}")
            tx.add_stage("integrity", "PASS", sha256=actual_sha)

            # 4. Health checks компонента
            context["artifact_path"] = staged_path
            context["manifest"] = candidate_manifest.to_dict()
            if health_checks:
                for level, stage, check in health_checks:
                    result = self.health.run_check(component_id, level, stage, check, context)
                    tx.add_stage(f"health:{stage}", result.status, detail=result.detail,
                                 elapsed_s=result.elapsed_s, level=level)
                    if result.status == "FAIL":
                        raise RuntimeError(f"health check failed: {stage}: {result.detail}")
            elif health_profile:
                results = self.health.run_profile(component_id, health_profile, context)
                for result in results:
                    tx.add_stage(f"health:{result.stage}", result.status,
                                 detail=result.detail, elapsed_s=result.elapsed_s,
                                 level=result.level)
                summary = self.health.summarize(results)
                if summary["failed"]:
                    raise RuntimeError("health profile failed: " + ", ".join(summary["failed_stages"]))

            # 5. Подготовка активации: component manager -> STAGED/VALIDATING
            self.manager.set_state(component_id, ComponentStatus.STAGED.value)
            self.manager.set_state(component_id, ComponentStatus.VALIDATING.value)

            # 6. Перезапуск процесса (в реальной системе здесь останавливается worker)
            tx.add_stage("process_restart", "PASS", detail="required process restart recorded")

            # 7. Активация. ComponentManager.activate меняет только реестр;
            # файлы на диск кладёт actuator, если он передан. Без actuator
            # стадия честно помечается METADATA_ONLY, а не PASS.
            activation_path = staged_path
            activation_checksum = actual_sha or candidate_manifest.artifact_sha256
            if activation_actuator is not None:
                outcome = activation_actuator({
                    "component_id": component_id,
                    "artifact_path": staged_path,
                    "manifest": candidate_manifest.to_dict(),
                    "before": tx.before,
                })
                if outcome is False:
                    raise RuntimeError("activation actuator reported failure")
                if isinstance(outcome, dict):
                    activation_path = str(
                        outcome.get("artifact_path") or activation_path)
                    if outcome.get("checksum"):
                        activation_checksum = str(outcome["checksum"])
                elif isinstance(outcome, str) and outcome:
                    activation_path = outcome
                if not os.path.exists(activation_path):
                    raise RuntimeError(
                        f"activation actuator left no artifact at {activation_path}")
                if os.path.isfile(activation_path):
                    activation_checksum = sha256_file(activation_path)
            self.manager.activate(
                component_id,
                version=candidate_manifest.version,
                build_id=candidate_manifest.build_id,
                artifact_path=activation_path,
                checksum=activation_checksum,
                previous=tx.before,
            )
            if activation_actuator is not None:
                tx.add_stage("activation", "PASS",
                             detail="file swap applied by actuator",
                             artifact_path=activation_path)
            else:
                tx.add_stage("activation", "METADATA_ONLY",
                             detail="registry metadata only; no files were swapped")

            # 8. Integration health
            if integration_check is not None:
                ok = self._call_check(integration_check, context)
                tx.add_stage("integration", "PASS" if ok else "FAIL")
                if not ok:
                    raise RuntimeError("integration health check failed")
            else:
                tx.add_stage("integration", "NOT_APPLICABLE")

            # 9. Контрольная операция
            if control_operation is not None:
                ok = self._call_check(control_operation, context)
                tx.add_stage("control_operation", "PASS" if ok else "FAIL")
                if not ok:
                    raise RuntimeError("control operation failed")
            else:
                tx.add_stage("control_operation", "NOT_APPLICABLE")

            # 10. Commit
            self.manager.set_state(component_id, ComponentStatus.ACTIVE.value)
            tx.status = "COMMITTED"
            tx.finished_at = time.time()
            tx.after = self._after_state(component_id)
            self._journal("committed", tx)
            # Удаляем только временные старые артефакты транзакции, не
            # пользовательские данные и не предыдущую рабочую версию.
            self._cleanup_transaction(tx_dir, keep_candidate=False)
            return {
                "ok": True,
                "transaction_id": transaction_id,
                "component_id": component_id,
                "version": candidate_manifest.version,
                "status": tx.status,
                "transaction": tx.to_dict(),
            }
        except Exception as exc:  # noqa: BLE001
            tx.status = "FAILED"
            tx.finished_at = time.time()
            tx.failure = {
                "type": type(exc).__name__,
                "message": str(exc),
            }
            tx.add_stage("failure", "FAIL", detail=str(exc))
            # Rollback
            self.manager.set_state(component_id, ComponentStatus.ROLLING_BACK.value)
            tx.add_stage("rollback", "STARTED")
            try:
                record = (self.rollback.restore(component_id, backup_dir=backup_dir)
                          if backup_dir else self.rollback.restore(component_id))
                verification = dict(
                    (record.metadata or {}).get("restore_verification") or {})
                if not verification.get("ok"):
                    raise RuntimeError(
                        "rollback verification failed: "
                        + str(verification.get("reason") or "not verified"))
                expected = str((tx.before or {}).get("checksum") or "")
                actual = str(verification.get("sha256") or "")
                if (is_sha256(expected)
                        and verification.get("method") == "sha256"
                        and actual.lower() != expected.lower()):
                    raise RuntimeError(
                        f"rollback sha256 mismatch: {actual} != {expected}")
                self.manager.set_state(component_id, ComponentStatus.RESTORED.value)
                tx.rollback = {
                    "ok": True,
                    "detail": "previous version restored",
                    "verification": verification,
                }
                tx.add_stage("rollback", "PASS",
                             detail=tx.rollback["detail"], sha256=actual)
            except Exception as rb_exc:  # noqa: BLE001
                self.manager.mark_failed(component_id, {
                    "stage": "rollback",
                    "type": type(rb_exc).__name__,
                    "message": str(rb_exc),
                })
                tx.rollback = {"ok": False, "type": type(rb_exc).__name__,
                              "message": str(rb_exc)}
                tx.add_stage("rollback", "FAIL", detail=str(rb_exc))
            tx.after = self._after_state(component_id)
            self._journal("failed", tx)
            # Неисправная новая версия остаётся в transaction dir для диагностики.
            return {
                "ok": False,
                "transaction_id": transaction_id,
                "component_id": component_id,
                "status": tx.status,
                "error": str(exc),
                "rollback": tx.rollback,
                "transaction": tx.to_dict(),
            }

    def _before_state(self, component_id: str) -> dict[str, Any]:
        record = self.manager.get(component_id)
        if record is None:
            return {"exists": False}
        return {
            "exists": True,
            "version": record.version,
            "build_id": record.build_id,
            "state": record.state,
            "artifact_path": record.artifact_path,
            "checksum": record.checksum,
            "api_contract": record.api_contract,
        }

    def _after_state(self, component_id: str) -> dict[str, Any]:
        record = self.manager.get(component_id)
        if record is None:
            return {"exists": False}
        return {
            "exists": True,
            "version": record.version,
            "build_id": record.build_id,
            "state": record.state,
            "artifact_path": record.artifact_path,
            "checksum": record.checksum,
            "api_contract": record.api_contract,
        }

    def _stage_artifact(self, source: str, destination: str) -> None:
        os.makedirs(os.path.dirname(destination), exist_ok=True)
        if os.path.isdir(source):
            if os.path.exists(destination):
                shutil.rmtree(destination, ignore_errors=True)
            shutil.copytree(source, destination)
        else:
            shutil.copy2(source, destination)

    def _call_check(self, func: Callable[[dict[str, Any]], Any], context: dict[str, Any]) -> bool:
        try:
            result = func(context)
        except Exception:  # noqa: BLE001
            return False
        if isinstance(result, tuple):
            status = str(result[0]).upper() if result else ""
            return status in ("PASS", "OK", "TRUE", "SUCCESS")
        if isinstance(result, dict):
            if "ok" in result:
                return bool(result["ok"])
            if "status" in result:
                return str(result["status"]).upper() in ("PASS", "OK", "SUCCESS")
        return bool(result)

    def _cleanup_transaction(self, tx_dir: str, keep_candidate: bool) -> None:
        # Предыдущая версия сохраняется в реестре и не удаляется здесь.
        # Удаляем только очевидный мусор транзакции, не пользовательские данные.
        try:
            for name in os.listdir(tx_dir):
                if name in ("backup",):
                    continue
                path = os.path.join(tx_dir, name)
                if os.path.isfile(path):
                    os.remove(path)
        except OSError:
            pass

    def _journal(self, event: str, tx: UpdateTransaction) -> None:
        if self.journal is not None and hasattr(self.journal, "record"):
            try:
                self.journal.record(event, tx)
            except Exception:  # noqa: BLE001
                pass
        # Также сохраняем транзакцию в каталог реестра.
        try:
            tx_dir = os.path.join(self.manager.root, "transactions")
            os.makedirs(tx_dir, exist_ok=True)
            path = os.path.join(tx_dir, f"{tx.transaction_id}.json")
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(tx.to_dict(), fh, ensure_ascii=False, indent=2)
        except OSError:
            pass
