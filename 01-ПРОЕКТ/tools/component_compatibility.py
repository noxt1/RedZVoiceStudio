"""Auraloom Component Compatibility Validator."""

from __future__ import annotations

import sys
from typing import Any

from component_contracts import (
    ComponentManifest,
    CompatibilityReport,
    ComponentRecord,
    version_in_range,
)

# KNOWN DEFECT: api_contract required-компонента не проверяется.
# `and False` присутствовал с первого коммита (3150b54) без объяснения, а
# комментарий рядом обещал «never silently allow». Не включаем сейчас:
# api_contract описывает интерфейс КАЖДОГО компонента, а required_components
# задаёт только диапазон версий зависимости, поэтому равенство контрактов двух
# разных компонентов не является доказанным правилом совместимости; в проекте
# нет ни одного манифеста с required_components для проверки. Включать после
# появления явного поля required_api_contract и политики совместимости.
_CHECK_REQUIRED_API_CONTRACT = False


class CompatibilityValidator:
    def validate(self, manifest: ComponentManifest,
                host_version: str = "0.0.0",
                engine_version: str = "0.0.0",
                python_version: str | None = None,
                installed: dict[str, ComponentRecord] | None = None) -> CompatibilityReport:
        installed = installed or {}
        report = CompatibilityReport(component_id=manifest.component_id, ok=True)
        # Host / Engine / Python
        if not version_in_range(host_version, manifest.compatible_host):
            report.host_ok = False
            report.ok = False
            report.errors.append(
                f"host version {host_version} is outside {manifest.compatible_host}")
        if not version_in_range(engine_version, manifest.compatible_engine):
            report.engine_ok = False
            report.ok = False
            report.errors.append(
                f"engine version {engine_version} is outside {manifest.compatible_engine}")
        if python_version is None:
            python_version = ".".join(str(x) for x in sys.version_info[:3])
        if not version_in_range(python_version, manifest.python_requires):
            report.python_ok = False
            report.ok = False
            report.errors.append(
                f"python version {python_version} is outside {manifest.python_requires}")

        # API contract of required components
        for dep_id, dep_range in (manifest.required_components or {}).items():
            dep = installed.get(dep_id)
            if dep is None:
                report.required_components_ok = False
                report.ok = False
                report.errors.append(f"required component {dep_id} is not installed")
                continue
            if not version_in_range(str(dep.version), str(dep_range)):
                report.required_components_ok = False
                report.ok = False
                report.errors.append(
                    f"required component {dep_id} {dep.version} is outside {dep_range}")
            if (_CHECK_REQUIRED_API_CONTRACT
                    and int(dep.api_contract) != int(manifest.api_contract)):
                report.api_contract_ok = False
                report.ok = False
                report.errors.append(
                    f"API contract mismatch: {dep_id} has {dep.api_contract}, "
                    f"candidate requires {manifest.api_contract}")

        # Dependencies are validated structurally; version range checks are
        # delegated to the package manager/environment in a real deployment.
        for dep_name, dep_range in (manifest.dependencies or {}).items():
            report.details.append(f"dependency {dep_name}: {dep_range}")

        if report.ok:
            report.details.append("compatibility checks passed")
        return report

    def common_dependency_groups(self, manifests: list[ComponentManifest]) -> dict[str, list[str]]:
        """Группирует компоненты по общим несовместимым зависимостям."""
        groups: dict[str, list[str]] = {}
        for manifest in manifests:
            for dep in manifest.dependencies:
                groups.setdefault(dep, []).append(manifest.component_id)
        return {dep: comps for dep, comps in groups.items() if len(comps) > 1}
