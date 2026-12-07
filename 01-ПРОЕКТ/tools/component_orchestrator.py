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


class UpdateCancelled(RuntimeError):
    """Операция отменена вызывающим кодом до необратимой стадии."""


class UpdateRefused(RuntimeError):
    """Кандидат отклонён до активации; установленный компонент не менялся.

    Это не сбой компонента: отказ до мутации не должен помечать запись
    FAILED или запускать откат. ``rollback_allowed`` отличает чистый отказ
    до любых изменений (backup ещё не создан) от отказа после staging, где
    активный артефакт нужно дополнительно проверить по backup.
    """

    def __init__(self, reason: str, *, stage: str,
                 rollback_allowed: bool = False) -> None:
        super().__init__(reason)
        self.stage = stage
        self.rollback_allowed = rollback_allowed


class UpdateOrchestrator:
    def __init__(self, manager: ComponentManager | None = None,
                 compatibility: CompatibilityValidator | None = None,
                 health: ComponentHealthMonitor | None = None,
                 rollback: RollbackManager | None = None,
                 journal: Any = None,
                 runtime_adapter: Any = None) -> None:
        self.manager = manager or ComponentManager()
        self.compatibility = compatibility or CompatibilityValidator()
        self.health = health or ComponentHealthMonitor()
        self.rollback = rollback or RollbackManager(self.manager)
        self.journal = journal
        # Engine Runtime владеет собственной rename-транзакцией на диске.
        # Адаптер (component_runtime.RuntimeComponentAdapter) вызывается
        # только когда component_id совпадает, поэтому generic-путь не меняется.
        self.runtime_adapter = runtime_adapter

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
        progress_cb: Callable[..., Any] | None = None,
        cancel_token: Any = None,
    ) -> dict[str, Any]:
        context = dict(context or {})
        context.setdefault("component_id", component_id)
        adapter = self.runtime_adapter
        if adapter is not None and component_id == getattr(
                adapter, "component_id", None):
            return self._update_runtime(
                component_id, candidate_manifest, artifact_source,
                context=context, health_checks=health_checks,
                integration_check=integration_check,
                control_operation=control_operation,
                progress_cb=progress_cb, cancel_token=cancel_token)
        if self._cancelled(cancel_token):
            return self._cancelled_result(component_id, progress_cb)
        if isinstance(candidate_manifest, dict):
            candidate_manifest = ComponentManifest.from_dict(candidate_manifest)
        applied = self._already_applied(component_id, candidate_manifest)
        if applied is not None:
            return self._already_applied_result(
                component_id, candidate_manifest, applied, progress_cb)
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
        staged_path = ""
        changed = False
        try:
            # 1. Совместимость
            installed = {r.component_id: r for r in self.manager.list_components()}
            compat = self.compatibility.validate(
                candidate_manifest, host_version, engine_version, python_version, installed)
            tx.add_stage("compatibility", "PASS" if compat.ok else "FAIL",
                         compat_ok=compat.ok, errors=compat.errors)
            self._emit(progress_cb, "compatibility",
                       "PASS" if compat.ok else "FAIL")
            if not compat.ok:
                raise UpdateRefused(
                    "compatibility failed: " + "; ".join(compat.errors),
                    stage="compatibility")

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
                detail = (f"integrity failed: {actual_sha} != "
                          f"{candidate_manifest.artifact_sha256}")
                tx.add_stage("integrity", "FAIL", detail=detail,
                             sha256=actual_sha,
                             expected=candidate_manifest.artifact_sha256)
                self._emit(progress_cb, "integrity", "FAIL")
                raise UpdateRefused(detail, stage="integrity",
                                    rollback_allowed=True)
            tx.add_stage("integrity", "PASS", sha256=actual_sha)
            self._emit(progress_cb, "integrity", "PASS")

            # 4. Health checks компонента
            context["artifact_path"] = staged_path
            context["manifest"] = candidate_manifest.to_dict()
            if health_checks:
                for level, stage, check in health_checks:
                    result = self.health.run_check(component_id, level, stage, check, context)
                    tx.add_stage(f"health:{stage}", result.status, detail=result.detail,
                                 elapsed_s=result.elapsed_s, level=level)
                    self._emit(progress_cb, f"health:{stage}", result.status)
                    if result.status == "FAIL":
                        raise RuntimeError(f"health check failed: {stage}: {result.detail}")
            elif health_profile:
                results = self.health.run_profile(component_id, health_profile, context)
                for result in results:
                    tx.add_stage(f"health:{result.stage}", result.status,
                                 detail=result.detail, elapsed_s=result.elapsed_s,
                                 level=result.level)
                    self._emit(progress_cb, f"health:{result.stage}", result.status)
                summary = self.health.summarize(results)
                if summary["failed"]:
                    raise RuntimeError("health profile failed: " + ", ".join(summary["failed_stages"]))

            # 5. Подготовка активации: component manager -> STAGED/VALIDATING
            self._check_cancel(cancel_token, "registry state change")
            self.manager.set_state(component_id, ComponentStatus.STAGED.value)
            changed = True
            self.manager.set_state(component_id, ComponentStatus.VALIDATING.value)

            # 6. Перезапуск процесса (в реальной системе здесь останавливается worker)
            tx.add_stage("process_restart", "PASS", detail="required process restart recorded")
            self._emit(progress_cb, "process_restart", "PASS")

            # 7. Активация. ComponentManager.activate меняет только реестр;
            # файлы на диск кладёт actuator, если он передан. Без actuator
            # стадия честно помечается METADATA_ONLY, а не PASS.
            activation_path = staged_path
            activation_checksum = actual_sha or candidate_manifest.artifact_sha256
            self._check_cancel(cancel_token, "activation")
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
                self._emit(progress_cb, "activation", "PASS")
            else:
                tx.add_stage("activation", "METADATA_ONLY",
                             detail="registry metadata only; no files were swapped")
                self._emit(progress_cb, "activation", "METADATA_ONLY")

            # 8. Integration health
            if integration_check is not None:
                ok = self._call_check(integration_check, context)
                tx.add_stage("integration", "PASS" if ok else "FAIL")
                self._emit(progress_cb, "integration", "PASS" if ok else "FAIL")
                if not ok:
                    raise RuntimeError("integration health check failed")
            else:
                tx.add_stage("integration", "NOT_APPLICABLE")
                self._emit(progress_cb, "integration", "NOT_APPLICABLE")

            # 9. Контрольная операция
            if control_operation is not None:
                ok = self._call_check(control_operation, context)
                tx.add_stage("control_operation", "PASS" if ok else "FAIL")
                self._emit(progress_cb, "control_operation",
                           "PASS" if ok else "FAIL")
                if not ok:
                    raise RuntimeError("control operation failed")
            else:
                tx.add_stage("control_operation", "NOT_APPLICABLE")
                self._emit(progress_cb, "control_operation", "NOT_APPLICABLE")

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
            cancelled = isinstance(exc, UpdateCancelled)
            refused = isinstance(exc, UpdateRefused) and not changed
            tx.status = ("CANCELLED" if cancelled
                         else "REFUSED" if refused else "FAILED")
            tx.finished_at = time.time()
            tx.failure = {
                "type": type(exc).__name__,
                "message": str(exc),
            }
            if refused:
                tx.add_stage("refusal", "REFUSED", detail=str(exc),
                             stage=exc.stage)
                self._emit_safe(progress_cb, "refusal", "REFUSED")
            else:
                tx.add_stage("failure", "FAIL", detail=str(exc))
                self._emit_safe(progress_cb, "failure", "FAIL")
            if cancelled and not changed:
                # Отмена до первой мутации реестра/файлов: откатывать нечего,
                # поэтому компонент не помечается FAILED.
                self._discard_staged(component_id, candidate_manifest.version)
                tx.add_stage("cancel", "CANCELLED",
                             detail="cancelled before any change")
                self._emit_safe(progress_cb, "cancel", "CANCELLED")
                self._journal("cancelled", tx)
                return {
                    "ok": False,
                    "transaction_id": transaction_id,
                    "component_id": component_id,
                    "status": tx.status,
                    "cancelled": True,
                    "error": str(exc),
                    "rollback": {"ok": True,
                                 "detail": "cancelled before any change"},
                    "transaction": tx.to_dict(),
                }
            if refused:
                self._discard_staged(component_id, candidate_manifest.version)
                self._journal("refused", tx)
                if not exc.rollback_allowed:
                    # Отказ до любых файловых/реестровых изменений: активный
                    # компонент не трогаем, откат не запускаем.
                    return {
                        "ok": False,
                        "transaction_id": transaction_id,
                        "component_id": component_id,
                        "status": tx.status,
                        "refused": True,
                        "error": str(exc),
                        "rollback": {
                            "ok": None,
                            "detail": "not attempted: refused before any change",
                        },
                        "transaction": tx.to_dict(),
                    }
                # Integrity refusal: backup уже создан, поэтому активный
                # артефакт проверяем/восстанавливаем, но статус остаётся
                # REFUSED, а не FAILED.
            # Rollback
            self.manager.set_state(component_id, ComponentStatus.ROLLING_BACK.value)
            tx.add_stage("rollback", "STARTED")
            self._emit_safe(progress_cb, "rollback", "STARTED")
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
                self._emit_safe(progress_cb, "rollback", "PASS")
            except Exception as rb_exc:  # noqa: BLE001
                self.manager.mark_failed(component_id, {
                    "stage": "rollback",
                    "type": type(rb_exc).__name__,
                    "message": str(rb_exc),
                })
                if tx.status == "REFUSED":
                    # Отказ перестал быть чистым: активный артефакт не удалось
                    # подтвердить/восстановить, поэтому итог — FAILED.
                    tx.status = "FAILED"
                    refused = False
                tx.rollback = {"ok": False, "type": type(rb_exc).__name__,
                              "message": str(rb_exc)}
                tx.add_stage("rollback", "FAIL", detail=str(rb_exc))
                self._emit_safe(progress_cb, "rollback", "FAIL")
            tx.after = self._after_state(component_id)
            self._journal("failed", tx)
            # Неисправная новая версия остаётся в transaction dir для диагностики.
            return {
                "ok": False,
                "transaction_id": transaction_id,
                "component_id": component_id,
                "status": tx.status,
                "cancelled": cancelled,
                "refused": refused,
                "error": str(exc),
                "rollback": tx.rollback,
                "transaction": tx.to_dict(),
            }

    # -- progress / cancellation ------------------------------------------
    @staticmethod
    def _emit(progress_cb: Callable[..., Any] | None, name: str,
              status: str = "") -> None:
        if progress_cb is not None:
            progress_cb(name, status)

    @staticmethod
    def _emit_safe(progress_cb: Callable[..., Any] | None, name: str,
                   status: str = "") -> None:
        # После мутации репорт не должен прерывать откат/фиксацию.
        try:
            UpdateOrchestrator._emit(progress_cb, name, status)
        except Exception:  # noqa: BLE001
            pass

    def _stage(self, tx: UpdateTransaction,
               progress_cb: Callable[..., Any] | None, name: str,
               status: str, detail: str = "", elapsed_s: float = 0.0,
               **extra: Any) -> None:
        tx.add_stage(name, status, detail, elapsed_s, **extra)
        self._emit(progress_cb, name, status)

    def _stage_safe(self, tx: UpdateTransaction,
                    progress_cb: Callable[..., Any] | None, name: str,
                    status: str, detail: str = "", elapsed_s: float = 0.0,
                    **extra: Any) -> None:
        tx.add_stage(name, status, detail, elapsed_s, **extra)
        self._emit_safe(progress_cb, name, status)

    @staticmethod
    def _cancelled(cancel_token: Any) -> bool:
        if cancel_token is None:
            return False
        value = getattr(cancel_token, "cancelled", None)
        if value is not None:
            return bool(value() if callable(value) else value)
        is_set = getattr(cancel_token, "is_set", None)
        if callable(is_set):
            return bool(is_set())
        return bool(cancel_token) if isinstance(cancel_token, bool) else False

    def _check_cancel(self, cancel_token: Any, stage: str) -> None:
        if self._cancelled(cancel_token):
            raise UpdateCancelled(f"cancelled before {stage}")

    def _cancelled_result(self, component_id: str,
                          progress_cb: Callable[..., Any] | None) -> dict[str, Any]:
        self._emit(progress_cb, "cancel", "CANCELLED")
        return {
            "ok": False,
            "component_id": component_id,
            "status": "CANCELLED",
            "cancelled": True,
            "error": "cancelled",
            "rollback": {"ok": True, "detail": "cancelled before any change"},
            "transaction": {
                "transaction_id": "",
                "component_id": component_id,
                "status": "CANCELLED",
                "stages": [{"name": "cancel", "status": "CANCELLED",
                            "detail": "cancelled before any change",
                            "elapsed_s": 0.0, "timestamp": time.time()}],
            },
        }

    # -- engine runtime delegation ---------------------------------------
    def _update_runtime(
        self,
        component_id: str,
        candidate_manifest: Any,
        candidate_root: str,
        *,
        context: dict[str, Any],
        health_checks: list[tuple[int, str, Callable[[dict[str, Any]], tuple[str, str, dict[str, Any]]]]] | None,
        integration_check: Callable[[dict[str, Any]], Any] | None,
        control_operation: Callable[[dict[str, Any]], Any] | None,
        progress_cb: Callable[..., Any] | None,
        cancel_token: Any,
    ) -> dict[str, Any]:
        """Один шаг Engine Runtime через RuntimeComponentAdapter.

        Манифест кандидата передаётся объектом ``RuntimeManifest`` или его
        ``to_dict()`` в ``candidate_manifest``/``context['runtime_manifest']``.
        Файловую транзакцию, marker и откат ведёт ``component_runtime``; здесь
        ведётся только журнал/реестр компонента и зеркалятся стадии.
        """
        adapter = self.runtime_adapter
        if self._cancelled(cancel_token):
            return self._cancelled_result(component_id, progress_cb)
        runtime_manifest = self._runtime_manifest(candidate_manifest, context)
        if runtime_manifest is None:
            raise ValueError(
                "runtime update requires a RuntimeManifest in candidate_manifest "
                "or context['runtime_manifest']")
        revision = self._runtime_revision(runtime_manifest)
        digest = self._runtime_digest(runtime_manifest)

        current = getattr(getattr(adapter, "updater", None),
                          "current_manifest", None)
        if self._runtime_already_active(adapter, current, revision, digest):
            return self._already_applied_runtime(
                component_id, revision, digest, progress_cb)

        transaction_id = str(uuid.uuid4())
        tx = UpdateTransaction(
            transaction_id=transaction_id,
            component_id=component_id,
            mode="component",
            before=self._before_state(component_id),
            candidate={"component_id": component_id, "revision": revision,
                       "manifest_digest": digest},
        )
        self._journal("started", tx)

        self._stage(
            tx, progress_cb, "discover",
            "PASS" if current is not None else "INCONCLUSIVE",
            detail=(f"active runtime revision {current.revision}" if current
                    else "no active runtime manifest recorded"))

        def prepare_hook(_ctx: dict[str, Any]) -> bool:
            # Последняя точка до marker PREPARED и двух rename-ов.
            return not self._cancelled(cancel_token)

        runtime_health = [check for _level, _stage, check
                          in (health_checks or [])]
        if control_operation is not None:
            def control_check(ctx: dict[str, Any]) -> tuple[str, str, dict[str, Any]]:
                ok = self._call_check(control_operation, ctx)
                return ("PASS" if ok else "FAIL", "control operation", {})
            runtime_health.append(control_check)
        health_argument = (runtime_health
                           if (health_checks is not None
                               or control_operation is not None) else None)
        compatibility_hook = context.get("runtime_compatibility_hook")
        if not callable(compatibility_hook):
            compatibility_hook = None

        try:
            runtime_result = adapter.apply(
                candidate_root, runtime_manifest,
                compatibility_hook=compatibility_hook,
                prepare_hook=prepare_hook,
                health_checks=health_argument,
                integration_hook=integration_check,
                transaction_id=transaction_id)
        except Exception as exc:  # noqa: BLE001 - BaseException must escape (crash)
            tx.status = "FAILED"
            tx.finished_at = time.time()
            tx.failure = {"type": type(exc).__name__, "message": str(exc)}
            self._stage_safe(tx, progress_cb, "failure", "FAIL", detail=str(exc))
            self._journal("failed", tx)
            return {
                "ok": False,
                "transaction_id": transaction_id,
                "component_id": component_id,
                "status": tx.status,
                "error": f"{type(exc).__name__}: {exc}",
                "rollback": {"ok": None, "detail": "runtime adapter raised"},
                "transaction": tx.to_dict(),
            }

        runtime_result = dict(runtime_result or {})
        for stage in runtime_result.get("stages") or []:
            self._stage_safe(
                tx, progress_cb, str(stage.get("name") or "runtime"),
                str(stage.get("status") or ""),
                detail=str(stage.get("detail") or ""),
                elapsed_s=float(stage.get("elapsed_s") or 0.0))

        status = str(runtime_result.get("status") or "")
        ok = bool(runtime_result.get("ok")) and status == "COMMITTED"
        rollback_ok = runtime_result.get("rollback_ok")
        if rollback_ok is None and status in ("ABORTED", "INCOMPATIBLE"):
            rollback_ok = True
        rollback = {
            "ok": rollback_ok,
            "detail": str(runtime_result.get("rollback_detail")
                          or ("no activation; staged tree removed"
                              if status in ("ABORTED", "INCOMPATIBLE") else "")),
            "status": status,
        }
        if ok:
            tx.status = "COMMITTED"
            tx.finished_at = time.time()
            registry_error = self._record_runtime_component(
                component_id, revision, digest)
            if registry_error:
                self._stage_safe(tx, progress_cb, "registry", "WARN",
                                 detail=registry_error)
            tx.after = self._after_state(component_id)
            self._journal("committed", tx)
            return {
                "ok": True,
                "transaction_id": transaction_id,
                "component_id": component_id,
                "version": revision,
                "status": tx.status,
                "runtime": runtime_result,
                "transaction": tx.to_dict(),
            }

        cancelled = (status == "ABORTED"
                     and self._cancelled(cancel_token))
        tx.status = "CANCELLED" if cancelled else "FAILED"
        tx.finished_at = time.time()
        tx.failure = {"type": "RuntimeUpdateError",
                      "message": str(runtime_result.get("error") or status)}
        tx.rollback = rollback
        self._journal("cancelled" if cancelled else "failed", tx)
        return {
            "ok": False,
            "transaction_id": transaction_id,
            "component_id": component_id,
            "status": tx.status,
            "cancelled": cancelled,
            "error": str(runtime_result.get("error")
                         or f"runtime update status {status or 'unknown'}"),
            "rollback": rollback,
            "runtime": runtime_result,
            "transaction": tx.to_dict(),
        }

    @staticmethod
    def _runtime_manifest(candidate_manifest: Any,
                          context: dict[str, Any]) -> Any:
        value = context.get("runtime_manifest")
        if value is None:
            value = candidate_manifest
        if isinstance(value, dict):
            return value if ("files" in value and "component_id" in value) else None
        if hasattr(value, "files") and hasattr(value, "digest"):
            return value
        return None

    @staticmethod
    def _runtime_revision(value: Any) -> str:
        if isinstance(value, dict):
            return str(value.get("revision") or "")
        return str(getattr(value, "revision", "") or "")

    @staticmethod
    def _runtime_digest(value: Any) -> str:
        if hasattr(value, "digest"):
            try:
                return str(value.digest())
            except Exception:  # noqa: BLE001
                return ""
        try:  # dict: восстановить manifest тем же модулем, что и записал его
            from component_runtime import RuntimeManifest
            return RuntimeManifest.from_dict(dict(value)).digest()
        except Exception:  # noqa: BLE001
            return ""

    def _runtime_already_active(self, adapter: Any, current: Any,
                                revision: str, digest: str) -> bool:
        """Кандидат уже активен: revision И digest, а по возможности и диск.

        Совпадения revision недостаточно; digest покрывает хеши файлов
        манифеста. Если адаптер умеет ``verify``, дополнительно проверяем,
        что дерево на диске всё ещё соответствует манифесту: повреждённые
        файлы не должны превращаться в no-op.
        """
        if (current is None or not digest
                or self._runtime_revision(current) != revision
                or self._runtime_digest(current) != digest):
            return False
        verify = getattr(adapter, "verify", None)
        if callable(verify):
            try:
                verification = verify(current)
            except Exception:  # noqa: BLE001 - недоверенное состояние -> update
                return False
            if hasattr(verification, "ok") and not verification.ok:
                return False
            if isinstance(verification, dict) and not verification.get("ok", True):
                return False
        return True

    def _already_applied_runtime(
        self, component_id: str, revision: str, digest: str,
        progress_cb: Callable[..., Any] | None,
    ) -> dict[str, Any]:
        """No-op, когда активный runtime manifest уже равен кандидату.

        Digest покрывает хеши всех файлов манифеста, поэтому совпали не
        только версии, но и содержимое.
        """
        tx = UpdateTransaction(
            transaction_id="",
            component_id=component_id,
            mode="component",
            before=self._before_state(component_id),
            candidate={"component_id": component_id, "revision": revision,
                       "manifest_digest": digest},
            after=self._after_state(component_id),
        )
        tx.status = "ALREADY_APPLIED"
        tx.finished_at = time.time()
        tx.add_stage("idempotency", "ALREADY_APPLIED",
                     detail=f"runtime revision {revision or digest} is already active")
        self._emit(progress_cb, "idempotency", "ALREADY_APPLIED")
        self._journal_only("already_applied", tx)
        transaction = tx.to_dict()
        transaction["status"] = "COMMITTED"
        return {
            "ok": True,
            "transaction_id": "",
            "component_id": component_id,
            "version": revision,
            "status": "ALREADY_APPLIED",
            "already_applied": True,
            "runtime": {"ok": True, "status": "ALREADY_APPLIED",
                        "manifest_digest": digest, "stages": []},
            "rollback": {"ok": None, "detail": "not attempted: nothing to apply"},
            "transaction": transaction,
        }

    def _record_runtime_component(self, component_id: str, revision: str,
                                  digest: str) -> str:
        """Best-effort запись Engine Runtime в реестр компонентов."""
        try:
            record = self.manager.get(component_id)
            manifest = ComponentManifest(
                component_id=component_id,
                name=(record.name if record is not None else "Engine Runtime"),
                version=(revision or (record.version if record is not None
                                     else "0.0.0")),
                build_id=(digest[:16] if digest else "runtime"),
                api_contract=(record.api_contract if record is not None else 1),
                artifact_sha256=digest,
            )
            self.manager.register(
                manifest, artifact_path=getattr(
                    getattr(self.runtime_adapter, "updater", None),
                    "runtime_root", ""),
                state=ComponentStatus.ACTIVE.value)
        except Exception as exc:  # noqa: BLE001 - runtime already committed
            return f"registry not updated: {type(exc).__name__}: {exc}"
        return ""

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

    # -- idempotent apply -------------------------------------------------
    def _already_applied(self, component_id: str,
                         candidate_manifest: ComponentManifest,
                         ) -> dict[str, Any] | None:
        """Уже применённое состояние кандидата или ``None``.

        Доверяем только ACTIVE-записи, у которой совпадают и версия, и
        контрольная сумма артефакта; одной строки версии недостаточно.
        Если активный артефакт — обычный файл, его хеш на диске обязан
        совпасть с кандидатом. Иначе это законное повторное обновление.
        """
        candidate_sha = str(candidate_manifest.artifact_sha256 or "").lower()
        if not candidate_sha or not candidate_manifest.version:
            return None
        record = self.manager.get(component_id)
        if record is None or record.state != ComponentStatus.ACTIVE.value:
            return None
        if record.version != candidate_manifest.version:
            return None
        active_sha = str(record.checksum or "").lower()
        if active_sha != candidate_sha:
            return None
        path = str(record.artifact_path or "")
        if not path or not os.path.exists(path):
            return None
        if os.path.isfile(path):
            try:
                if sha256_file(path).lower() != candidate_sha:
                    return None
            except OSError:
                return None
        elif not os.path.isdir(path):
            return None
        return {
            "source": "registry",
            "component_id": component_id,
            "version": record.version,
            "checksum": active_sha,
            "artifact_path": path,
            "build_id": record.build_id,
            "transaction_id": self._last_committed_transaction_id(
                component_id, record.version, active_sha),
        }

    def _last_committed_transaction_id(self, component_id: str, version: str,
                                       checksum: str) -> str:
        """Best-effort id последней committed-транзакции для этого состояния."""
        if self.journal is None or not hasattr(self.journal, "read"):
            return ""
        try:
            entries = self.journal.read(limit=200)
        except Exception:  # noqa: BLE001 - журнал не должен ломать обновление
            return ""
        for entry in reversed(entries):
            if not isinstance(entry, dict) or entry.get("event") != "committed":
                continue
            tx = entry.get("transaction") or {}
            if tx.get("component_id") != component_id:
                continue
            candidate = tx.get("candidate") or {}
            after = tx.get("after") or {}
            recorded_sha = str(candidate.get("artifact_sha256")
                               or after.get("checksum") or "").lower()
            if (str(candidate.get("version") or "") == version
                    and recorded_sha == checksum.lower()):
                return str(tx.get("transaction_id") or "")
        return ""

    def _already_applied_result(self, component_id: str,
                                candidate_manifest: ComponentManifest,
                                evidence: dict[str, Any],
                                progress_cb: Callable[..., Any] | None,
                                ) -> dict[str, Any]:
        tx = UpdateTransaction(
            transaction_id=str(evidence.get("transaction_id") or ""),
            component_id=component_id,
            mode="component",
            before=self._before_state(component_id),
            candidate=candidate_manifest.to_dict(),
            after=self._after_state(component_id),
        )
        tx.status = "ALREADY_APPLIED"
        tx.finished_at = time.time()
        tx.add_stage(
            "idempotency", "ALREADY_APPLIED",
            detail=(f"{component_id} {candidate_manifest.version} is already "
                    f"active with checksum {evidence.get('checksum')}"))
        self._emit(progress_cb, "idempotency", "ALREADY_APPLIED")
        self._journal_only("already_applied", tx)
        # LifecycleAdapter принимает только COMMITTED в transaction.status.
        # Уже применённое состояние и есть результат прошлого коммита,
        # поэтому transaction-представление честно говорит COMMITTED, а
        # результат вызова остаётся явным ALREADY_APPLIED no-op.
        transaction = tx.to_dict()
        transaction["status"] = "COMMITTED"
        return {
            "ok": True,
            "transaction_id": tx.transaction_id,
            "component_id": component_id,
            "version": candidate_manifest.version,
            "status": "ALREADY_APPLIED",
            "already_applied": True,
            "evidence": evidence,
            "rollback": {"ok": None, "detail": "not attempted: nothing to apply"},
            "transaction": transaction,
        }

    def _journal_only(self, event: str, transaction: Any) -> None:
        """Записать событие в журнал, не создавая transaction-файл."""
        if self.journal is not None and hasattr(self.journal, "record"):
            try:
                self.journal.record(event, transaction)
            except Exception:  # noqa: BLE001
                pass

    def _discard_staged(self, component_id: str, version: str) -> None:
        """Удалить каталог кандидата, не трогая активный артефакт."""
        if not version:
            return
        try:
            root = os.path.abspath(self.manager.root)
            target = os.path.abspath(
                self.manager.component_dir(component_id, version))
            if os.path.commonpath([target, root]) != root or target == root:
                return
            record = self.manager.get(component_id)
            active = (os.path.normcase(os.path.abspath(record.artifact_path))
                      if record is not None and record.artifact_path else "")
            if active and (os.path.normcase(target) == active
                           or active.startswith(os.path.normcase(target) + os.sep)):
                return
            if os.path.isdir(target):
                shutil.rmtree(target, ignore_errors=True)
        except (OSError, ValueError):
            pass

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
