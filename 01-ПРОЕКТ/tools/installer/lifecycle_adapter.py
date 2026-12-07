"""Мост между GUI-установщиком и ядром Component Lifecycle.

Адаптер не дублирует политику ядра. Он:

* переводит стадии оркестратора в существующий контракт установщика
  ``progress(percent: int, stage: str)`` (монотонно, без ложных 100%);
* превращает неуспех транзакции в ``InstallError`` — тот же путь, что
  использует GUI (сигнал ``failed`` → ``Wizard.fail``);
* хранит семантику отмены: до ACTIVATE достаточно отбросить staging,
  после ACTIVATE нужен контролируемый откат и проверка результата;
* возвращает ключи, которые читает ``FinishPage``: ``version``, ``exe``,
  ``action``, ``shortcuts`` (плюс ``status``, ``health``, ``rollback``,
  ``verified``).

Lifecycle-модули лежат в ``tools/``, а установщик — в ``tools/installer``,
поэтому каталог ``tools/`` добавляется в ``sys.path``. В собранном Setup этот
каталог должен попадать в поставку через ``packaging_rules.APP_TOOL_FILES``.
"""

from __future__ import annotations

import inspect
import json
import os
import shutil
import sys
import threading

_INSTALLER_DIR = os.path.dirname(os.path.abspath(__file__))
_TOOLS_DIR = os.path.dirname(_INSTALLER_DIR)
if _TOOLS_DIR not in sys.path:
    sys.path.insert(0, _TOOLS_DIR)

import detection  # noqa: E402
from install import InstallError  # noqa: E402

COMPONENT_ID = "platform.application"

# Модули, без которых адаптер (и MT.Marian-путь) не работает. Список
# сверяется с packaging_rules.APP_TOOL_FILES в тестах.
# component_runtime.py нужен для обновления Engine Runtime через
# оркестратор; packaging_rules.py он импортирует для набора файлов движка
# (ENGINE_REQUIRED/iter_engine_files), поэтому оба обязаны ехать в Setup.
REQUIRED_LIFECYCLE_MODULES = (
    "component_compatibility.py",
    "component_contracts.py",
    "component_health.py",
    "component_manager.py",
    "component_orchestrator.py",
    "component_rollback.py",
    "component_runtime.py",
    "packaging_rules.py",
    "update_journal.py",
)

# Карта стадий ядра в проценты установщика. Значения подобраны по реальному
# порядку оркестратора: совместимость → staging/backup → целостность →
# health → активация → интеграция → контроль → commit.
STAGE_PERCENT = {
    "plan": 3,
    "compatibility": 5,
    "staging": 10,
    "integrity": 58,
    "health": 60,
    "process_restart": 82,
    "activation": 85,
    "integration": 90,
    "control_operation": 95,
    "commit": 100,
}

STAGE_LABELS = {
    "plan": "план обновления",
    "compatibility": "проверка совместимости",
    "staging": "подготовка обновления",
    "integrity": "проверка целостности",
    "process_restart": "подготовка перезапуска",
    "activation": "активация",
    "integration": "интеграционная проверка",
    "control_operation": "контрольная операция",
    "commit": "фиксация",
}

_HEALTH_MIN = 60
_HEALTH_MAX = 80
_PERCENT_CAP = 99  # 100% выдаёт только adapter после подтверждённого COMMIT


def stage_percent(name: str) -> int | None:
    """Процент для стадии ядра или ``None`` для неизвестной стадии."""
    name = str(name or "")
    if name in STAGE_PERCENT:
        return STAGE_PERCENT[name]
    if name.startswith("health"):
        return _HEALTH_MIN
    # Стадии Engine Runtime (component_runtime.RuntimeUpdater).
    if name in ("discover", "identify_current"):
        return STAGE_PERCENT["plan"]
    if name == "verify_manifest":
        return STAGE_PERCENT["integrity"]
    if name.startswith("prepare"):
        return STAGE_PERCENT["process_restart"]
    if name.startswith("activate"):
        return STAGE_PERCENT["activation"]
    return None


class ProgressReporter:
    """Монотонный прогресс: не откатывается и не врёт про 100%."""

    def __init__(self, callback=None) -> None:
        self._callback = callback or (lambda percent, stage: None)
        self._last = -1
        self._health_index = 0

    @property
    def last(self) -> int:
        return self._last

    def emit(self, percent, stage: str, *, final: bool = False) -> bool:
        try:
            percent = int(percent)
        except (TypeError, ValueError):
            return False
        percent = 100 if final else max(0, min(_PERCENT_CAP, percent))
        if percent <= self._last:
            return False
        self._last = percent
        self._callback(percent, str(stage))
        return True

    def stage(self, name: str, percent: int | None = None, *,
              final: bool = False) -> bool:
        name = str(name or "")
        if final:
            return self.emit(100, "завершение", final=True)
        if percent is None:
            if name.startswith("health:"):
                percent = min(_HEALTH_MAX,
                              _HEALTH_MIN + 4 * self._health_index)
                self._health_index += 1
            else:
                percent = stage_percent(name)
        if percent is None:
            return False
        label = STAGE_LABELS.get(name)
        if label is None:
            if name.startswith("health:"):
                label = "проверка " + name.split(":", 1)[1]
            else:
                label = name
        return self.emit(percent, label)


class CancelToken:
    """Кооперативная отмена с фазами.

    ``prepare`` → ``activated``: до активации отмена означает «отбросить
    staging»; после активации — «выполнить контролируемый откат».
    """

    PHASE_PREPARE = "prepare"
    PHASE_ACTIVATED = "activated"
    PHASE_RECOVERY = "recovery"
    PHASE_DONE = "done"

    def __init__(self) -> None:
        self._event = threading.Event()
        self.phase = self.PHASE_PREPARE

    def request(self) -> None:
        self._event.set()

    @property
    def cancelled(self) -> bool:
        return self._event.is_set()

    def mark_activated(self) -> None:
        if self.phase == self.PHASE_PREPARE:
            self.phase = self.PHASE_ACTIVATED

    def mark_recovering(self) -> None:
        if self.phase != self.PHASE_DONE:
            self.phase = self.PHASE_RECOVERY


class UpdateCancelled(InstallError):
    """Операция отменена пользователем; состояние согласовано."""


class _LifecycleModules:
    def __init__(self) -> None:
        from component_contracts import ComponentManifest, ComponentStatus, sha256_file
        from component_manager import ComponentManager
        from component_orchestrator import UpdateOrchestrator
        from update_journal import UpdateJournal

        self.ComponentManifest = ComponentManifest
        self.ComponentStatus = ComponentStatus
        self.sha256_file = sha256_file
        self.ComponentManager = ComponentManager
        self.UpdateOrchestrator = UpdateOrchestrator
        self.UpdateJournal = UpdateJournal


_LIFECYCLE: _LifecycleModules | None = None


def _lifecycle() -> _LifecycleModules:
    global _LIFECYCLE
    if _LIFECYCLE is None:
        try:
            _LIFECYCLE = _LifecycleModules()
        except ImportError as exc:
            raise InstallError(
                "Component Lifecycle недоступен в этой сборке установщика: "
                f"{exc}") from exc
    return _LIFECYCLE


class LifecycleAdapter:
    """Тонкая обёртка над публичным API Component Lifecycle."""

    def __init__(self, orchestrator=None, *, manager=None, journal=None,
                 progress=None, cancel: CancelToken | None = None,
                 component_id: str = COMPONENT_ID,
                 action: str = "update") -> None:
        self._orchestrator = orchestrator
        self._manager = manager
        self._journal = journal
        self.progress = (progress if isinstance(progress, ProgressReporter)
                         else ProgressReporter(progress))
        self.cancel = cancel or CancelToken()
        self.component_id = component_id
        self.action = action

    # ------------------------------------------------------------ factory
    @classmethod
    def for_installer(cls, progress=None, cancel=None,
                      component_id: str = COMPONENT_ID,
                      action: str = "update") -> "LifecycleAdapter":
        lifecycle = _lifecycle()
        manager = lifecycle.ComponentManager()
        journal = lifecycle.UpdateJournal()
        orchestrator = lifecycle.UpdateOrchestrator(manager=manager,
                                                    journal=journal)
        return cls(orchestrator=orchestrator, manager=manager,
                   journal=journal, progress=progress, cancel=cancel,
                   component_id=component_id, action=action)

    # --------------------------------------------------------------- plan
    def plan(self, package_manifest: dict, target: str, action: str,
             installation=None) -> dict:
        """План операции: что установлено сейчас и что ставим."""
        target = os.path.abspath(target)
        if installation is None:
            installation = detection.detect(target)
        return {
            "component_id": self.component_id,
            "target": target,
            "action": action or "install",
            "from_version": str(getattr(installation, "version", "") or ""),
            "to_version": str((package_manifest or {}).get("version") or ""),
            "transactional": (action or "") in ("update", "reinstall"),
        }

    # ------------------------------------------------------------- manifest
    def ensure_base_component(self, target: str, version: str):
        """Зарегистрировать текущую установку как активный компонент."""
        lifecycle = _lifecycle()
        manager = self._require_manager()
        existing = manager.get(self.component_id)
        if existing is not None:
            return existing
        app_dir = os.path.join(target, "app")
        exe = os.path.join(app_dir, "Auraloom.exe")
        checksum = (lifecycle.sha256_file(exe)
                    if os.path.isfile(exe) else "")
        manifest = lifecycle.ComponentManifest(
            component_id=self.component_id,
            name="Auraloom",
            version=str(version or "0.0.0"),
            build_id="installed",
            api_contract=1,
            compatible_host="any",
            compatible_engine="any",
            python_requires="any",
            artifact_sha256=checksum,
        )
        return manager.register(
            manifest, artifact_path=app_dir,
            state=lifecycle.ComponentStatus.ACTIVE.value)

    def candidate_manifest(self, package_manifest: dict, exe_sha: str):
        lifecycle = _lifecycle()
        version = str((package_manifest or {}).get("version") or "0.0.0")
        return lifecycle.ComponentManifest(
            component_id=self.component_id,
            name="Auraloom",
            version=version,
            build_id=str((package_manifest or {}).get("build_id") or version),
            api_contract=1,
            compatible_host="any",
            compatible_engine="any",
            python_requires="any",
            artifact_sha256=str(exe_sha or ""),
        )

    # ----------------------------------------------------------- recovery
    def recover_interrupted(self, target: str) -> dict | None:
        """Восстановить ``app/`` из последней транзакции, если он пропал.

        Это не второй установщик: используется только backup, который уже
        создало ядро. Если восстанавливать нечего, возвращается ``None``.
        """
        app_dir = os.path.join(os.path.abspath(target), "app")
        if os.path.isdir(app_dir):
            return None
        manager = self._manager or getattr(
            self._orchestrator, "manager", None)
        rollback = getattr(self._orchestrator, "rollback", None)
        if manager is None or rollback is None:
            return None
        if manager.get(self.component_id) is None:
            return None
        tx_root = os.path.join(manager.root, "transactions")
        try:
            names = os.listdir(tx_root)
        except OSError:
            return None
        best = None
        for name in names:
            backup_dir = os.path.join(tx_root, name, "backup")
            meta_path = os.path.join(backup_dir, "active_backup.json")
            try:
                with open(meta_path, encoding="utf-8") as fh:
                    meta = json.load(fh)
            except (OSError, ValueError):
                continue
            if not isinstance(meta, dict):
                continue
            artifact = str(meta.get("backup_artifact_path") or "")
            destination = str(meta.get("artifact_path") or "")
            if not artifact or not os.path.exists(artifact):
                continue
            if (os.path.normcase(os.path.abspath(destination))
                    != os.path.normcase(app_dir)):
                continue
            stamp = float(meta.get("backed_up_at") or 0)
            if best is None or stamp > best[0]:
                best = (stamp, backup_dir)
        if best is None:
            return None
        record = rollback.restore(self.component_id, backup_dir=best[1])
        verification = (getattr(record, "metadata", {}) or {}).get(
            "restore_verification") or {}
        if not verification.get("ok"):
            raise InstallError(
                "Не удалось восстановить прерванную установку: "
                + str(verification.get("reason") or "restore not verified"))
        return verification

    # ---------------------------------------------------------------- run
    def run(self, *, candidate_manifest, artifact_source: str,
            activation=None, integration_check=None,
            control_operation=None, health_checks=None,
            health_profile=None, host_version: str = "0.0.0",
            engine_version: str = "0.0.0", python_version: str | None = None,
            context: dict | None = None,
            result_meta: dict | None = None) -> dict:
        """Выполнить транзакцию и вернуть результат для GUI."""
        orchestrator = self._orchestrator
        if orchestrator is None:
            raise InstallError("Component Lifecycle: оркестратор не задан")
        self.progress.stage("plan")
        if self.cancel.cancelled:
            self._discard_staging(
                getattr(candidate_manifest, "version", ""))
            raise UpdateCancelled(
                "Обновление отменено; staging удалён, предыдущая версия "
                "не изменена.")
        kwargs = {
            "host_version": host_version,
            "engine_version": engine_version,
            "python_version": python_version,
            "context": dict(context or {}),
            "health_checks": health_checks,
            "health_profile": health_profile,
            "integration_check": integration_check,
            "control_operation": control_operation,
            "activation_actuator": activation,
        }
        try:
            params = inspect.signature(
                orchestrator.update_component).parameters
        except (TypeError, ValueError):
            params = {}
        if "progress_cb" in params:
            kwargs["progress_cb"] = self._on_stage
        elif "progress" in params:
            # Совместимость со старым именем параметра.
            kwargs["progress"] = self._on_stage
        if "cancel_token" in params:
            kwargs["cancel_token"] = self.cancel
        try:
            result = orchestrator.update_component(
                self.component_id, candidate_manifest, artifact_source,
                **kwargs)
        except UpdateCancelled:
            self._discard_staging(
                getattr(candidate_manifest, "version", ""))
            self.cancel.phase = CancelToken.PHASE_DONE
            raise
        except Exception as exc:  # noqa: BLE001
            raise InstallError(
                f"Component Lifecycle: {type(exc).__name__}: {exc}"
            ) from exc
        return self._finish(result, candidate_manifest, result_meta)

    def _on_stage(self, name: str, status: str = "", **_extra) -> None:
        name = str(name or "")
        status = str(status or "").upper()
        if name == "activation" and status in ("PASS", "METADATA_ONLY"):
            self.cancel.mark_activated()
        if self.cancel.cancelled and name not in ("rollback", "failure"):
            raise UpdateCancelled(f"Отмена на стадии {name or 'unknown'}.")
        self.progress.stage(name)

    # ------------------------------------------------------------- finish
    def _finish(self, result: dict, candidate_manifest,
                result_meta: dict | None) -> dict:
        result = dict(result or {})
        transaction = result.get("transaction") or {}
        status = str(transaction.get("status") or result.get("status") or "")
        ok = bool(result.get("ok"))
        version = str(getattr(candidate_manifest, "version", "") or "")

        if self.cancel.cancelled:
            rollback = result.get("rollback") or {}
            self._discard_staging(version)
            if ok:
                # Движок не поддержал отмену внутри транзакции: она уже
                # зафиксирована, поэтому нужен контролируемый откат.
                self.cancel.mark_activated()
                self.cancel.mark_recovering()
                self._controlled_recovery(result)
                self.cancel.phase = CancelToken.PHASE_DONE
                raise UpdateCancelled(
                    "Обновление отменено после активации; предыдущая "
                    "версия восстановлена.")
            phase = self.cancel.phase
            self.cancel.phase = CancelToken.PHASE_DONE
            if rollback.get("ok"):
                if phase == CancelToken.PHASE_ACTIVATED:
                    raise UpdateCancelled(
                        "Обновление отменено после активации; предыдущая "
                        "версия восстановлена.")
                raise UpdateCancelled(
                    "Обновление отменено; staging удалён, предыдущая "
                    "версия не изменена.")
            raise InstallError(
                "Отмена после активации, но откат не подтверждён: "
                + str(rollback.get("message") or rollback.get("detail")
                      or "rollback failed"))

        if not ok:
            raise InstallError(
                "Обновление не выполнено: "
                + str(result.get("error") or "неизвестная ошибка"))
        if status != "COMMITTED":
            raise InstallError(
                "Транзакция не зафиксирована "
                f"(status={status or 'empty'}); успех не подтверждён.")
        # Копия кандидата в каталоге компонента больше не активна:
        # реестр указывает на установленный артефакт.
        self._discard_staging(version)
        self.progress.stage("commit", final=True)

        meta = dict(result_meta or {})
        return {
            "version": str(meta.get("version") or version),
            "exe": str(meta.get("exe") or ""),
            "action": str(meta.get("action") or self.action),
            "shortcuts": list(meta.get("shortcuts") or []),
            "status": status,
            "component_id": self.component_id,
            "transaction_id": str(
                result.get("transaction_id")
                or transaction.get("transaction_id") or ""),
            "health": self._health_summary(transaction),
            "rollback": result.get("rollback") or {},
            "verified": bool(meta.get("verified")
                             or self._integration_passed(transaction)),
        }

    def _controlled_recovery(self, result: dict) -> None:
        transaction = result.get("transaction") or {}
        tx_id = str(transaction.get("transaction_id")
                    or result.get("transaction_id") or "")
        manager = self._manager or getattr(
            self._orchestrator, "manager", None)
        rollback = getattr(self._orchestrator, "rollback", None)
        if not tx_id or manager is None or rollback is None:
            raise InstallError(
                "Отмена после активации: нет данных для контролируемого "
                "отката.")
        backup_dir = os.path.join(manager.root, "transactions", tx_id,
                                  "backup")
        try:
            record = rollback.restore(self.component_id,
                                      backup_dir=backup_dir)
        except Exception as exc:  # noqa: BLE001
            raise InstallError(
                "Отмена после активации: откат не удался: "
                f"{type(exc).__name__}: {exc}") from exc
        verification = (getattr(record, "metadata", {}) or {}).get(
            "restore_verification") or {}
        if not verification.get("ok"):
            raise InstallError(
                "Отмена после активации: откат не подтверждён: "
                + str(verification.get("reason") or "no verification"))

    # ------------------------------------------------------------ helpers
    def _require_manager(self):
        manager = self._manager or getattr(
            self._orchestrator, "manager", None)
        if manager is None:
            raise InstallError("Component Lifecycle: реестр недоступен")
        return manager

    def _discard_staging(self, version: str) -> bool:
        """Удалить staging кандидата, никогда не трогая активный артефакт."""
        manager = self._manager or getattr(
            self._orchestrator, "manager", None)
        if manager is None or not version:
            return False
        root = os.path.normcase(os.path.abspath(manager.root))
        staged = os.path.normcase(os.path.abspath(
            manager.component_dir(self.component_id, version)))
        if not (staged == root or staged.startswith(root + os.sep)):
            return False
        record = manager.get(self.component_id)
        active = (os.path.normcase(os.path.abspath(record.artifact_path))
                  if record is not None and record.artifact_path else "")
        if active and (active == staged
                       or active.startswith(staged + os.sep)):
            return False
        target = manager.component_dir(self.component_id, version)
        if os.path.isdir(target):
            shutil.rmtree(target, ignore_errors=True)
            return True
        return False

    @staticmethod
    def _health_summary(transaction: dict) -> list[dict]:
        out = []
        for stage in transaction.get("stages") or []:
            name = str(stage.get("name") or "")
            if name.startswith("health:"):
                out.append({"stage": name, "status": stage.get("status")})
        return out

    @staticmethod
    def _integration_passed(transaction: dict) -> bool:
        for stage in transaction.get("stages") or []:
            if (stage.get("name") == "integration"
                    and stage.get("status") == "PASS"):
                return True
        return False
