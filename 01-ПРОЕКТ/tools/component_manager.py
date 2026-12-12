"""Auraloom Component Manager.

Хранит фактическое состояние компонентов, их версии, артефакты и
предыдущие рабочие версии. Состояние записывается в JSON и может быть
прочитано установщиком, движком и UI без запуска тяжёлых моделей.
"""

from __future__ import annotations

import json
import os
import threading
import time
from typing import Any, Iterable

from component_contracts import (
    ComponentRecord,
    ComponentStatus,
    COMPONENT_STATUS_VALUES,
    default_component_root,
    safe_component_id,
)


class ComponentManager:
    """Реестр компонентов с атомарной записью состояния."""

    def __init__(self, root: str | None = None) -> None:
        self.root = root or default_component_root()
        os.makedirs(self.root, exist_ok=True)
        self.registry_path = os.path.join(self.root, "component_registry.json")
        self._lock = threading.RLock()
        self._records: dict[str, ComponentRecord] = {}
        self.load_error = ""
        self._load()

    # ------------------------------------------------------------------ IO
    def _note_load_error(self, message: str) -> None:
        self.load_error = (f"{self.load_error}; {message}"
                           if self.load_error else message)

    def _quarantine_registry(self) -> str | None:
        """Не удаляет повреждённый реестр, а откладывает его для диагностики."""
        if not os.path.exists(self.registry_path):
            return None
        stamp = int(time.time())
        target = f"{self.registry_path}.corrupt-{stamp}"
        index = 1
        while os.path.exists(target):
            target = f"{self.registry_path}.corrupt-{stamp}-{index}"
            index += 1
        try:
            os.replace(self.registry_path, target)
        except OSError as exc:
            self._note_load_error(f"cannot quarantine corrupt registry: {exc}")
            return None
        return target

    def _load(self) -> None:
        data: Any = {}
        if os.path.isfile(self.registry_path):
            try:
                with open(self.registry_path, "r", encoding="utf-8") as fh:
                    data = json.load(fh)
            except (OSError, ValueError, TypeError) as exc:
                self._note_load_error(f"registry unreadable: {exc}")
                data = None
        if not isinstance(data, dict):
            target = self._quarantine_registry()
            if target:
                self._note_load_error(f"corrupt registry moved to {target}")
            records: Any = {}
        else:
            records = data.get("components", {})
            if not isinstance(records, dict):
                target = self._quarantine_registry()
                self._note_load_error("registry 'components' is not an object")
                if target:
                    self._note_load_error(f"corrupt registry moved to {target}")
                records = {}
        self._records = {}
        for cid, payload in records.items():
            if not isinstance(payload, dict):
                self._note_load_error(
                    f"skipped non-object registry entry: {cid!r}")
                continue
            component_id = payload.get("component_id")
            if not isinstance(component_id, str) or not component_id:
                self._note_load_error(
                    f"skipped registry entry without component_id: {cid!r}")
                continue
            self._records[component_id] = ComponentRecord.from_dict(payload)

    def _save(self) -> None:
        payload = {
            "schema_version": 1,
            "updated_at": time.time(),
            "components": {cid: rec.to_dict() for cid, rec in self._records.items()},
        }
        tmp = self.registry_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=2)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, self.registry_path)

    # ------------------------------------------------------------------ API
    def list_components(self) -> list[ComponentRecord]:
        with self._lock:
            return [ComponentRecord.from_dict(r.to_dict()) for r in self._records.values()]

    def get(self, component_id: str) -> ComponentRecord | None:
        with self._lock:
            rec = self._records.get(component_id)
            return ComponentRecord.from_dict(rec.to_dict()) if rec else None

    def register(self, manifest_or_record: Any, state: str | None = None,
                artifact_path: str | None = None) -> ComponentRecord:
        from component_contracts import ComponentManifest

        with self._lock:
            if isinstance(manifest_or_record, ComponentManifest):
                manifest = manifest_or_record
                existing = self._records.get(manifest.component_id)
                record = existing or ComponentRecord(
                    component_id=manifest.component_id,
                    name=manifest.name or manifest.component_id,
                )
                record.name = manifest.name or record.name
                record.version = manifest.version
                record.build_id = manifest.build_id
                record.api_contract = manifest.api_contract
                record.dependencies = dict(manifest.dependencies)
                record.required_components = dict(manifest.required_components)
                record.health_profile = manifest.health_profile
                record.host_range = manifest.compatible_host
                record.engine_range = manifest.compatible_engine
                record.python_range = manifest.python_requires
                record.model_compat = list(manifest.model_compat)
                record.related_components = list(manifest.related_components)
                record.platform = str(manifest.platform or "any")
                record.arch = str(manifest.arch or "any")
                record.update_channel = str(manifest.update_channel or "stable")
                record.resources = dict(manifest.resources or {})
                record.checksum = manifest.artifact_sha256
                if artifact_path is not None:
                    record.artifact_path = artifact_path
                if state is not None:
                    self._set_state(record, state)
                elif not record.state or record.state == ComponentStatus.AVAILABLE.value:
                    record.state = ComponentStatus.AVAILABLE.value
            elif isinstance(manifest_or_record, ComponentRecord):
                record = manifest_or_record
                if state is not None:
                    self._set_state(record, state)
                if artifact_path is not None:
                    record.artifact_path = artifact_path
            elif isinstance(manifest_or_record, dict):
                record = ComponentRecord.from_dict(manifest_or_record)
                if state is not None:
                    self._set_state(record, state)
                if artifact_path is not None:
                    record.artifact_path = artifact_path
            else:
                raise TypeError("Unsupported component registration payload")

            if record.component_id not in self._records:
                # Новая запись: сохраняем текущую активную версию как previous,
                # если запись уже существовала в памяти.
                pass
            self._records[record.component_id] = record
            self._save()
            return ComponentRecord.from_dict(record.to_dict())

    def set_state(self, component_id: str, state: str, detail: str = "") -> ComponentRecord:
        if state not in COMPONENT_STATUS_VALUES:
            raise ValueError(f"Unknown component state: {state}")
        with self._lock:
            record = self._require(component_id)
            self._set_state(record, state)
            if detail:
                record.metadata["last_state_detail"] = detail
            record.last_update = time.time()
            self._save()
            return ComponentRecord.from_dict(record.to_dict())

    def update_check(self, component_id: str, result: dict[str, Any]) -> ComponentRecord:
        with self._lock:
            record = self._require(component_id)
            record.last_check = dict(result or {})
            record.last_update = time.time()
            self._save()
            return ComponentRecord.from_dict(record.to_dict())

    def activate(self, component_id: str, version: str, build_id: str,
                artifact_path: str, checksum: str,
                previous: dict[str, Any] | None = None) -> ComponentRecord:
        """Записывает активную версию в реестр.

        Метод не копирует и не перемещает файлы: ``artifact_path`` должен
        уже существовать. За файловую часть активации отвечает вызывающий
        код (в оркестраторе — ``activation_actuator``).
        """
        with self._lock:
            record = self._require(component_id)
            if previous is None:
                previous = {
                    "version": record.version,
                    "artifact_path": record.artifact_path,
                    "checksum": record.checksum,
                }
            record.previous_version = str(previous.get("version") or record.version)
            record.previous_artifact_path = str(previous.get("artifact_path") or record.artifact_path)
            record.previous_checksum = str(previous.get("checksum") or record.checksum)
            record.version = version
            record.build_id = build_id
            record.artifact_path = artifact_path
            record.checksum = checksum
            self._set_state(record, ComponentStatus.ACTIVE.value)
            record.last_update = time.time()
            self._save()
            return ComponentRecord.from_dict(record.to_dict())

    def mark_failed(self, component_id: str, failure: dict[str, Any]) -> ComponentRecord:
        with self._lock:
            record = self._require(component_id)
            record.failure = dict(failure or {})
            self._set_state(record, ComponentStatus.FAILED.value)
            record.last_update = time.time()
            self._save()
            return ComponentRecord.from_dict(record.to_dict())

    def restore_previous(self, component_id: str) -> ComponentRecord:
        with self._lock:
            record = self._require(component_id)
            if not record.previous_version:
                raise RuntimeError(f"No previous version for {component_id}")
            record.version = record.previous_version
            record.artifact_path = record.previous_artifact_path
            record.checksum = record.previous_checksum
            self._set_state(record, ComponentStatus.RESTORED.value)
            record.last_update = time.time()
            self._save()
            return ComponentRecord.from_dict(record.to_dict())

    def component_dir(self, component_id: str, version: str = "") -> str:
        base = os.path.join(self.root, safe_component_id(component_id))
        if version:
            return os.path.join(base, safe_component_id(version))
        return base

    def ensure_component_dir(self, component_id: str, version: str = "") -> str:
        path = self.component_dir(component_id, version)
        os.makedirs(path, exist_ok=True)
        return path

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "updated_at": time.time(),
                "components": {cid: rec.to_dict() for cid, rec in self._records.items()},
            }

    def _require(self, component_id: str) -> ComponentRecord:
        record = self._records.get(component_id)
        if record is None:
            raise KeyError(f"Unknown component: {component_id}")
        return record

    @staticmethod
    def _set_state(record: ComponentRecord, state: str) -> None:
        if state not in COMPONENT_STATUS_VALUES:
            raise ValueError(f"Unknown component state: {state}")
        record.state = state
        if state == ComponentStatus.ACTIVE.value:
            record.failure = {}
        if state == ComponentStatus.RESTORED.value:
            record.failure = {}
