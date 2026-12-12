"""Auraloom Component Compatibility Validator.

Контракт совместимости API (v1)
=============================

Модуль — чистый валидатор: он читает манифест кандидата и установленные
записи и возвращает ``CompatibilityReport``, ничего не изменяя. Отрицательный
отчёт — сигнал оркестратору отклонить кандидата ДО staging и активации
(``component_orchestrator.py``, шаг "1. Совместимость").

Элементы контракта
------------------
- **component_id**: ``manifest.component_id``; зависимость ищется в
  ``installed`` по точному id.
- **component version**: ``manifest.version`` / ``record.version``;
  сравнивается ``component_contracts.version_in_range`` с диапазоном из
  ``required_components[dep_id]``.
- **api_contract version (semver)**: версия интерфейса, который компонент
  предоставляет. Каноническое поле — ``metadata["api_contract_version"]``,
  числовой semver ``MAJOR.MINOR.PATCH`` (prerelease/build суффиксы не
  поддерживаются и отклоняются). Легаси-поле ``api_contract: int`` — это
  ЯВНОЕ правило миграции ``MAJOR.0.0``; если заданы оба поля, MAJOR обязан
  совпадать, иначе результат несовместим.
- **compatible version ranges**: ``compatible_host`` / ``compatible_engine``
  / ``python_requires`` проверяются как раньше.
- **required dependencies**: ``required_components[dep_id]`` — диапазон
  версий установленного компонента.
- **provided interfaces**: версия API-контракта компонента (см. выше).
- **required interfaces**: ``metadata["required_api_contracts"][dep_id]`` —
  диапазон версий контракта, который кандидат требует от зависимости. Поле
  обязательно для КАЖДОГО ``dep_id`` из ``required_components``; запись для
  компонента вне ``required_components`` — ошибка контракта.
- **compatibility conditions**: (1) зависимость установлена; (2) её версия
  попадает в ``required_components``; (3) её contract version известна и
  валидна; (4) она попадает в ``required_api_contracts``.
- **unknown contract version**: fail closed. Отсутствующая/None/0/нечисловая
  ``api_contract``, невалидный semver или невалидный диапазон дают
  ``report.ok=False`` с явной ошибкой. Версия по умолчанию не подставляется.

Старые манифесты без ``metadata["required_api_contracts"]`` контролируемо
несовместимы (ошибка с требованием миграции), а не «совместимы по умолчанию».
"""

from __future__ import annotations

import re
import sys
from typing import Any

from component_contracts import (
    ComponentManifest,
    CompatibilityReport,
    ComponentRecord,
    version_in_range,
)

_API_CONTRACT_VERSION_KEY = "api_contract_version"
_REQUIRED_API_CONTRACTS_KEY = "required_api_contracts"

_SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+$")
_RANGE_CLAUSE_RE = re.compile(r"^(==|!=|>=|<=|>|<)?\d+(?:\.\d+){0,3}$")


def _parse_semver(value: Any, source: str) -> tuple[str | None, str | None]:
    if value is None or str(value).strip() == "":
        return None, f"{source}: API contract version is missing (fail closed)"
    text = str(value).strip()
    if not _SEMVER_RE.match(text):
        return None, (
            f"{source}: invalid API contract version {value!r} "
            "(expected MAJOR.MINOR.PATCH without prerelease)")
    return text, None


def _legacy_contract(major: Any, source: str) -> tuple[str | None, str | None]:
    if isinstance(major, bool) or not isinstance(major, int) or major < 1:
        return None, f"{source}: unknown API contract version {major!r} (fail closed)"
    return f"{major}.0.0", None


def _provided_contract(payload: Any, source: str) -> tuple[str | None, str | None]:
    """Contract version, которую компонент предоставляет (semver)."""
    metadata = getattr(payload, "metadata", None) or {}
    explicit = metadata.get(_API_CONTRACT_VERSION_KEY) if isinstance(metadata, dict) else None
    if explicit is None:
        return _legacy_contract(getattr(payload, "api_contract", None), source)
    version, error = _parse_semver(explicit, source)
    if error:
        return None, error
    legacy, legacy_error = _legacy_contract(
        getattr(payload, "api_contract", None), source)
    if legacy_error:
        return None, legacy_error
    if version.split(".", 1)[0] != legacy.split(".", 1)[0]:
        return None, (
            f"{source}: metadata.{_API_CONTRACT_VERSION_KEY}={version} contradicts "
            f"api_contract={getattr(payload, 'api_contract')!r} (legacy major {legacy})")
    return version, None


def _installed_contract(record: ComponentRecord,
                        dep_id: str) -> tuple[str | None, str | None]:
    """Contract version установленной зависимости: compatibility -> legacy int."""
    source = f"required component {dep_id}"
    compatibility = record.compatibility or {}
    explicit = (compatibility.get(_API_CONTRACT_VERSION_KEY)
                if isinstance(compatibility, dict) else None)
    if explicit is not None:
        return _parse_semver(explicit, source)
    return _legacy_contract(record.api_contract, source)


def _valid_range(value: Any) -> bool:
    """Грамматика диапазонов, которую понимает version_in_range."""
    if not isinstance(value, str):
        return False
    spec = value.strip()
    if not spec:
        return False
    if spec.lower() in ("any", "*", "all"):
        return True
    if ".." in spec:
        left, right = [part.strip() for part in spec.split("..", 1)]
        if not left and not right:
            return False
        return all(part in ("", "*") or _RANGE_CLAUSE_RE.match(part)
                   for part in (left, right))
    clauses = [part.strip() for part in spec.split(",")]
    return all(clause and _RANGE_CLAUSE_RE.match(clause) for clause in clauses)


class CompatibilityValidator:
    def validate(self, manifest: ComponentManifest,
                host_version: str = "0.0.0",
                engine_version: str = "0.0.0",
                python_version: str | None = None,
                installed: dict[str, ComponentRecord] | None = None) -> CompatibilityReport:
        installed = installed or {}
        report = CompatibilityReport(component_id=manifest.component_id, ok=True)

        # Contract version самого кандидата (provided interface).
        candidate_contract, candidate_error = _provided_contract(
            manifest, f"candidate {manifest.component_id}")
        if candidate_error:
            report.api_contract_ok = False
            report.ok = False
            report.errors.append(candidate_error)
        else:
            report.details.append(f"candidate API contract: {candidate_contract}")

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

        # Platform / architecture of the module (Stage 6 manifest extension).
        current_platform = sys.platform
        required_platform = str(getattr(manifest, "platform", "any") or "any").lower()
        if required_platform not in ("any", "*", ""):
            aliases = {"windows": "win32", "win": "win32", "linux": "linux",
                       "darwin": "darwin", "mac": "darwin"}
            if not (current_platform.startswith(required_platform)
                    or required_platform == aliases.get(current_platform, "")):
                report.platform_ok = False
                report.ok = False
                report.errors.append(
                    f"platform {current_platform!r} does not match required "
                    f"{manifest.platform!r}")
        import platform as _platform_module

        current_arch = _platform_module.machine().lower()
        required_arch = str(getattr(manifest, "arch", "any") or "any").lower()
        if required_arch not in ("any", "*", ""):
            aliases = {"x86_64": "x64", "amd64": "x64", "aarch64": "arm64"}
            if required_arch not in (current_arch,
                                     aliases.get(current_arch, current_arch)):
                report.platform_ok = False
                report.ok = False
                report.errors.append(
                    f"arch {current_arch!r} does not match required "
                    f"{manifest.arch!r}")

        # Required API contracts (required interfaces) объявляются явно.
        metadata = manifest.metadata if isinstance(manifest.metadata, dict) else {}
        if manifest.metadata and not isinstance(manifest.metadata, dict):
            report.api_contract_ok = False
            report.ok = False
            report.errors.append("metadata must be an object")
        if not isinstance(manifest.required_components, dict):
            report.required_components_ok = False
            report.ok = False
            report.errors.append("required_components must be an object")
            required_components: dict[str, Any] = {}
        else:
            required_components = dict(manifest.required_components)
        required_api = metadata.get(_REQUIRED_API_CONTRACTS_KEY)
        if required_api is not None and not isinstance(required_api, dict):
            report.api_contract_ok = False
            report.ok = False
            report.errors.append(
                f"metadata.{_REQUIRED_API_CONTRACTS_KEY} must be an object")
            required_api = {}
        required_api = required_api or {}
        for extra_id in sorted(set(required_api) - set(required_components)):
            report.api_contract_ok = False
            report.ok = False
            report.errors.append(
                f"metadata.{_REQUIRED_API_CONTRACTS_KEY}[{extra_id}]: "
                "component is not in required_components")

        # API contract of required components
        for dep_id, dep_range in required_components.items():
            required_range = required_api.get(dep_id)
            range_ok = True
            if required_range is None:
                report.api_contract_ok = False
                report.ok = False
                report.errors.append(
                    f"required component {dep_id}: "
                    f"metadata.{_REQUIRED_API_CONTRACTS_KEY}[{dep_id}] is required "
                    "(no implicit API contract; legacy manifest must migrate)")
                range_ok = False
            elif not _valid_range(required_range):
                report.api_contract_ok = False
                report.ok = False
                report.errors.append(
                    f"required component {dep_id}: "
                    f"metadata.{_REQUIRED_API_CONTRACTS_KEY}[{dep_id}]="
                    f"{required_range!r} is not a valid version range")
                range_ok = False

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
            if not range_ok:
                continue
            dep_contract, dep_error = _installed_contract(dep, dep_id)
            if dep_error:
                report.api_contract_ok = False
                report.ok = False
                report.errors.append(dep_error)
                continue
            if not version_in_range(dep_contract, str(required_range)):
                report.api_contract_ok = False
                report.ok = False
                report.errors.append(
                    f"API contract mismatch: {dep_id} provides {dep_contract}, "
                    f"candidate requires {required_range}")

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
