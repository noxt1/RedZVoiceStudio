"""Auraloom Component Lifecycle — общие контракты и структуры данных.

Модуль не зависит от Qt/torch и предназначен для использования как
установщиком, так и движком. Все пути и состояния описываются здесь,
чтобы разные части системы говорили на одном языке.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any, Iterable


COMPONENT_STATUS_VALUES = (
    "AVAILABLE",
    "DOWNLOADING",
    "STAGED",
    "VALIDATING",
    "READY",
    "ACTIVE",
    "FAILED",
    "ROLLING_BACK",
    "RESTORED",
    "DISABLED",
    "INCOMPATIBLE",
)


class ComponentStatus(str, Enum):
    AVAILABLE = "AVAILABLE"
    DOWNLOADING = "DOWNLOADING"
    STAGED = "STAGED"
    VALIDATING = "VALIDATING"
    READY = "READY"
    ACTIVE = "ACTIVE"
    FAILED = "FAILED"
    ROLLING_BACK = "ROLLING_BACK"
    RESTORED = "RESTORED"
    DISABLED = "DISABLED"
    INCOMPATIBLE = "INCOMPATIBLE"


HEALTH_STATUSES = ("PASS", "WARN", "NOT_APPLICABLE", "INCONCLUSIVE", "FAIL")


class HealthStatus(str, Enum):
    PASS = "PASS"
    WARN = "WARN"
    NOT_APPLICABLE = "NOT_APPLICABLE"
    INCONCLUSIVE = "INCONCLUSIVE"
    FAIL = "FAIL"


@dataclass
class ComponentManifest:
    """Версионируемое описание обновляемого компонента."""

    component_id: str
    name: str = ""
    version: str = "0.0.0"
    build_id: str = ""
    api_contract: int = 1
    compatible_host: str = "any"
    compatible_engine: str = "any"
    python_requires: str = "any"
    dependencies: dict[str, str] = field(default_factory=dict)
    required_components: dict[str, str] = field(default_factory=dict)
    health_profile: str = "default"
    artifact_sha256: str = ""
    artifact_path: str = ""
    model_compat: list[str] = field(default_factory=list)
    related_components: list[str] = field(default_factory=list)
    checks: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)
    # Extended identity (Stage 6): optional and backwards compatible.
    platform: str = "any"
    arch: str = "any"
    update_channel: str = "stable"
    resources: dict[str, Any] = field(default_factory=dict)

    def validate(self) -> list[str]:
        errors: list[str] = []
        if not self.component_id:
            errors.append("component_id is required")
        if not self.version:
            errors.append("version is required")
        if not self.build_id:
            errors.append("build_id is required")
        if not isinstance(self.api_contract, int) or self.api_contract < 1:
            errors.append("api_contract must be a positive integer")
        artifact_sha = str(self.artifact_sha256 or "")
        if not artifact_sha:
            errors.append("artifact_sha256 is required")
        elif (len(artifact_sha) != 64
              or any(ch not in "0123456789abcdefABCDEF" for ch in artifact_sha)):
            errors.append("artifact_sha256 must be 64 hex characters")
        if not isinstance(self.dependencies, dict):
            errors.append("dependencies must be an object")
        if not isinstance(self.required_components, dict):
            errors.append("required_components must be an object")
        return errors

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ComponentManifest":
        data = dict(data or {})
        known = {f.name for f in cls.__dataclass_fields__.values()}
        payload = {k: v for k, v in data.items() if k in known}
        # Совместимость со схемой из ТЗ: dependencies/required_components.
        if "dependencies" not in payload and "deps" in data:
            payload["dependencies"] = data["deps"]
        if "required_components" not in payload and "requires" in data:
            payload["required_components"] = data["requires"]
        return cls(**payload)

    def sha256_file(self, path: str) -> str:
        return sha256_file(path)


@dataclass
class ComponentRecord:
    """Фактическое состояние компонента в установленном приложении."""

    component_id: str
    name: str = ""
    version: str = "0.0.0"
    build_id: str = ""
    state: str = ComponentStatus.AVAILABLE.value
    artifact_path: str = ""
    api_contract: int = 1
    dependencies: dict[str, str] = field(default_factory=dict)
    compatibility: dict[str, Any] = field(default_factory=dict)
    checksum: str = ""
    previous_version: str = ""
    previous_artifact_path: str = ""
    previous_checksum: str = ""
    last_check: dict[str, Any] = field(default_factory=dict)
    last_update: float = 0.0
    required_components: dict[str, str] = field(default_factory=dict)
    health_profile: str = "default"
    host_range: str = "any"
    engine_range: str = "any"
    python_range: str = "any"
    model_compat: list[str] = field(default_factory=list)
    related_components: list[str] = field(default_factory=list)
    failure: dict[str, Any] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)
    platform: str = "any"
    arch: str = "any"
    update_channel: str = "stable"
    resources: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ComponentRecord":
        data = dict(data or {})
        known = {f.name for f in cls.__dataclass_fields__.values()}
        payload = {k: v for k, v in data.items() if k in known}
        # Нормализация состояния.
        state = str(payload.get("state") or ComponentStatus.AVAILABLE.value)
        if state not in COMPONENT_STATUS_VALUES:
            state = ComponentStatus.AVAILABLE.value
        payload["state"] = state
        return cls(**payload)

    def is_active(self) -> bool:
        return self.state == ComponentStatus.ACTIVE.value

    def is_failed(self) -> bool:
        return self.state == ComponentStatus.FAILED.value


@dataclass
class HealthResult:
    component_id: str
    level: int
    stage: str
    status: str
    detail: str = ""
    elapsed_s: float = 0.0
    metrics: dict[str, Any] = field(default_factory=dict)
    timestamp: float = field(default_factory=time.time)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class CompatibilityReport:
    component_id: str
    ok: bool
    host_ok: bool = True
    engine_ok: bool = True
    python_ok: bool = True
    dependencies_ok: bool = True
    required_components_ok: bool = True
    api_contract_ok: bool = True
    platform_ok: bool = True
    details: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class UpdateTransaction:
    transaction_id: str
    component_id: str
    mode: str = "component"  # component | platform
    started_at: float = field(default_factory=time.time)
    finished_at: float = 0.0
    status: str = "STARTED"
    before: dict[str, Any] = field(default_factory=dict)
    candidate: dict[str, Any] = field(default_factory=dict)
    after: dict[str, Any] = field(default_factory=dict)
    rollback: dict[str, Any] = field(default_factory=dict)
    stages: list[dict[str, Any]] = field(default_factory=list)
    failure: dict[str, Any] = field(default_factory=dict)
    artifacts: list[str] = field(default_factory=list)
    report_path: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def add_stage(self, name: str, status: str, detail: str = "",
                  elapsed_s: float = 0.0, **extra: Any) -> None:
        item = {
            "name": name,
            "status": status,
            "detail": detail,
            "elapsed_s": round(float(elapsed_s), 3),
            "timestamp": time.time(),
        }
        item.update(extra)
        self.stages.append(item)


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def safe_component_id(value: str) -> str:
    out = []
    for ch in str(value or ""):
        if ch.isalnum() or ch in "._-":
            out.append(ch)
        else:
            out.append("_")
    return "".join(out).strip("._") or "component"


def now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime())


def version_tuple(value: str) -> tuple[int, ...]:
    parts = []
    for chunk in str(value or "").replace("-", ".").split("."):
        digits = "".join(c for c in chunk if c.isdigit())
        parts.append(int(digits) if digits else 0)
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts[:4])


def version_in_range(version: str, range_spec: str) -> bool:
    """Простая проверка диапазона версий.

    Поддерживаются формы: ``any``, ``*``, ``1.2.3``, ``>=1.0.0``,
    ``<2.0.0``, ``1.0.0..2.0.0``, ``>=1.0,<2.0``.
    """
    spec = str(range_spec or "").strip()
    if not spec or spec.lower() in ("any", "*", "all"):
        return True
    v = version_tuple(version)
    # Диапазон через ..
    if ".." in spec:
        left, right = [x.strip() for x in spec.split("..", 1)]
        ok = True
        if left and left not in ("*",):
            ok = ok and _compare(v, left) >= 0
        if right and right not in ("*",):
            ok = ok and _compare(v, right) <= 0
        return ok
    # Список условий через запятую
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        if part.startswith(">="):
            if not _compare(v, part[2:]) >= 0:
                return False
        elif part.startswith("<="):
            if not _compare(v, part[2:]) <= 0:
                return False
        elif part.startswith(">"):
            if not _compare(v, part[1:]) > 0:
                return False
        elif part.startswith("<"):
            if not _compare(v, part[1:]) < 0:
                return False
        elif part.startswith("=="):
            if not _compare(v, part[2:]) == 0:
                return False
        elif part.startswith("!="):
            if _compare(v, part[2:]) == 0:
                return False
        else:
            if _compare(v, part) != 0:
                return False
    return True


def _compare(left: tuple[int, ...], right_spec: str) -> int:
    right = version_tuple(right_spec)
    if left < right:
        return -1
    if left > right:
        return 1
    return 0


def default_component_root() -> str:
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    return os.path.join(base, "Auraloom", "components")
