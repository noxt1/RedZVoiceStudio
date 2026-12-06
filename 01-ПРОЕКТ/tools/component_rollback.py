"""Auraloom Component Rollback Manager."""

from __future__ import annotations

import json
import os
import shutil
import time
from typing import Any

from component_contracts import ComponentRecord, ComponentStatus
from component_manager import ComponentManager


class RollbackManager:
    def __init__(self, manager: ComponentManager) -> None:
        self.manager = manager

    def backup_active(self, component_id: str, backup_dir: str) -> dict[str, Any]:
        record = self.manager.get(component_id)
        if record is None:
            raise KeyError(component_id)
        os.makedirs(backup_dir, exist_ok=True)
        backup = {
            "component_id": component_id,
            "version": record.version,
            "build_id": record.build_id,
            "artifact_path": record.artifact_path,
            "checksum": record.checksum,
            "state": record.state,
            "backed_up_at": time.time(),
        }
        # Копируем артефакт, если он файл/каталог.
        if record.artifact_path and os.path.exists(record.artifact_path):
            target = os.path.join(backup_dir, "artifact")
            if os.path.isdir(record.artifact_path):
                if os.path.exists(target):
                    shutil.rmtree(target, ignore_errors=True)
                shutil.copytree(record.artifact_path, target)
            else:
                os.makedirs(os.path.dirname(target), exist_ok=True)
                shutil.copy2(record.artifact_path, target)
            backup["backup_artifact_path"] = target
        path = os.path.join(backup_dir, "active_backup.json")
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(backup, fh, ensure_ascii=False, indent=2)
        return backup

    def restore(self, component_id: str, backup: dict[str, Any] | None = None,
               backup_dir: str | None = None) -> ComponentRecord:
        if backup is None:
            if not backup_dir:
                raise ValueError("backup or backup_dir is required")
            with open(os.path.join(backup_dir, "active_backup.json"), "r", encoding="utf-8") as fh:
                backup = json.load(fh)
        self.manager.set_state(component_id, ComponentStatus.ROLLING_BACK.value)
        record = self.manager.get(component_id)
        # Если предыдущая версия уже известна реестру, восстанавливаем её;
        # иначе сразу используем данные из backup (например, первая установка).
        if record is not None and getattr(record, "previous_version", ""):
            record = self.manager.restore_previous(component_id)
        # Если в backup есть более точные данные, используем их.
        if backup.get("version"):
            record = self.manager.activate(
                component_id,
                version=str(backup.get("version")),
                build_id=str(backup.get("build_id") or record.build_id),
                artifact_path=str(backup.get("artifact_path") or record.artifact_path),
                checksum=str(backup.get("checksum") or record.checksum),
                previous={
                    "version": record.previous_version,
                    "artifact_path": record.previous_artifact_path,
                    "checksum": record.previous_checksum,
                },
            )
        self.manager.set_state(component_id, ComponentStatus.RESTORED.value)
        return self.manager.get(component_id) or record
