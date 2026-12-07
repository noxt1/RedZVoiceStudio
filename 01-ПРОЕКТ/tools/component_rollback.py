"""Auraloom Component Rollback Manager."""

from __future__ import annotations

import json
import os
import re
import shutil
import time
from typing import Any

from component_contracts import ComponentRecord, ComponentStatus, sha256_file
from component_manager import ComponentManager

_SHA256_RE = re.compile(r"^[0-9a-fA-F]{64}$")


def is_sha256(value: str) -> bool:
    return bool(_SHA256_RE.match(str(value or "")))


def _tree_digest(root: str) -> dict[str, str]:
    """SHA-256 каждого файла дерева по относительному пути."""
    out: dict[str, str] = {}
    for base, dirs, files in os.walk(root):
        dirs.sort()
        for name in sorted(files):
            full = os.path.join(base, name)
            rel = os.path.relpath(full, root).replace(os.sep, "/")
            out[rel] = sha256_file(full)
    return out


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
        # Сначала возвращаем файлы на диск и проверяем их. Если это не
        # удалось, реестр не должен притворяться восстановленным.
        verification = self._restore_artifact(component_id, backup)
        if not verification.get("ok"):
            raise RuntimeError(
                "rollback restore failed: " + str(verification.get("reason")))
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
        restored = self.manager.get(component_id) or record
        restored.metadata["restore_verification"] = verification
        return restored

    def _restore_artifact(self, component_id: str,
                          backup: dict[str, Any]) -> dict[str, Any]:
        source = str(backup.get("backup_artifact_path") or "")
        expected = str(backup.get("checksum") or "")
        destination = str(backup.get("artifact_path") or "")
        if not destination:
            destination = os.path.join(
                self.manager.component_dir(
                    component_id, str(backup.get("version") or "")),
                "artifact")
        result: dict[str, Any] = {
            "artifact_path": destination,
            "expected_sha256": expected if is_sha256(expected) else "",
        }
        if not source:
            result.update(ok=False, reason="backup has no artifact to restore")
            return result
        if not os.path.exists(source):
            result.update(ok=False,
                          reason=f"backup artifact is missing: {source}")
            return result
        self._replace_path(source, destination)
        if os.path.isdir(destination):
            source_digest = _tree_digest(source)
            restored_digest = _tree_digest(destination)
            if source_digest != restored_digest:
                result.update(ok=False, method="tree",
                              reason="restored tree differs from backup")
                return result
            result.update(ok=True, method="tree",
                          file_count=len(restored_digest), sha256="")
            return result
        actual = sha256_file(destination)
        if actual != sha256_file(source):
            result.update(ok=False, method="sha256", sha256=actual,
                          reason="restored file differs from backup")
            return result
        if is_sha256(expected) and actual.lower() != expected.lower():
            result.update(ok=False, method="sha256", sha256=actual,
                          reason=f"sha256 mismatch: {actual} != {expected}")
            return result
        result.update(ok=True, method="sha256", sha256=actual)
        return result

    @staticmethod
    def _replace_path(source: str, destination: str) -> None:
        parent = os.path.dirname(os.path.abspath(destination))
        os.makedirs(parent, exist_ok=True)
        if os.path.isdir(source):
            if os.path.isdir(destination):
                shutil.rmtree(destination)
            elif os.path.exists(destination):
                os.remove(destination)
            shutil.copytree(source, destination)
        else:
            if os.path.isdir(destination):
                shutil.rmtree(destination)
            shutil.copy2(source, destination)
