"""Versioned manifest of the Auraloom Streaming Engine module.

This is the identity the Component Lifecycle uses for independent update,
compatibility checking and rollback. It is *one* module manifest - it does not
create a second component system; the fields map onto
``component_contracts.ComponentManifest`` (see ``to_component_manifest``).

All values below are facts of this tree or explicitly UNVERIFIED:
- ``SUPPORTED_CORE`` is the Auraloom application version range this module was
  developed against; the host version is compared by the existing validator.
- resource numbers are measured values with their source, never invented.
"""

from __future__ import annotations

import hashlib
import os
from typing import Any


COMPONENT_ID = "engine.streaming"
COMPONENT_NAME = "Auraloom Streaming Engine"
COMPONENT_VERSION = "1.0.0"
COMPONENT_API_VERSION = "1.0.0"
SUPPORTED_CORE = ">=2026.12.10"
SUPPORTED_ENGINE = ">=1.0.0"
UPDATE_CHANNEL = "experimental"
PLATFORM = "win32"
ARCH = "x64"
HEALTH_PROFILE = "streaming-engine"

#: Runtime components this module needs. The engine runtime owns torch/CUDA;
#: the streaming module itself is numpy-only.
REQUIRED_RUNTIME = {"engine.runtime": ">=1.0.0"}

#: Python dependencies of the module (numpy only by design).
DEPENDENCIES = {"numpy": ">=1.26"}

#: Resource requirements with their evidence.
RESOURCES: dict[str, Any] = {
    "vram_mb": 0,
    "vram_source": "MEASURED: the module itself is numpy-only; real-model VRAM "
                   "belongs to the engine runtime (Zonos peak ~6.3 GB, Stage 5)",
    "ram_mb": 64,
    "ram_source": "ESTIMATED: prototype working set 32-39 MB + soak plateau "
                  "(STREAMING_ENGINE_PROTOTYPE_2026-12-11 §4)",
    "disk_mb": 2,
    "disk_source": "MEASURED: source tree size of auraloom_stream",
    "gpu_required": False,
}

#: Files that are part of the module identity (source only, no caches).
_EXCLUDED_DIRS = {"__pycache__", ".git", ".pytest_cache"}


def module_root() -> str:
    return os.path.dirname(os.path.abspath(__file__))


def module_files(root: str | None = None) -> list[str]:
    base = root or module_root()
    found: list[str] = []
    for current, dirs, files in os.walk(base):
        dirs[:] = sorted(d for d in dirs if d not in _EXCLUDED_DIRS)
        for name in sorted(files):
            if name.endswith((".pyc", ".pyo")):
                continue
            full = os.path.join(current, name)
            found.append(os.path.relpath(full, base).replace(os.sep, "/"))
    return found


def module_digest(root: str | None = None) -> str:
    """Deterministic SHA-256 of the module tree (path + content)."""
    base = root or module_root()
    digest = hashlib.sha256()
    for rel in module_files(base):
        digest.update(rel.encode("utf-8"))
        digest.update(b"\0")
        with open(os.path.join(base, rel), "rb") as fh:
            for block in iter(lambda: fh.read(1024 * 1024), b""):
                digest.update(block)
        digest.update(b"\0")
    return digest.hexdigest()


def to_component_manifest(*, artifact_sha256: str = "",
                          build_id: str = "",
                          version: str = COMPONENT_VERSION
                          ) -> dict[str, Any]:
    """Manifest in the existing ComponentManifest schema (no new system)."""
    return {
        "component_id": COMPONENT_ID,
        "name": COMPONENT_NAME,
        "version": version,
        "build_id": build_id or f"stream-{version}-{module_digest()[:12]}",
        "api_contract": 1,
        "compatible_host": SUPPORTED_CORE,
        "compatible_engine": SUPPORTED_ENGINE,
        "python_requires": ">=3.12",
        "dependencies": dict(DEPENDENCIES),
        "required_components": dict(REQUIRED_RUNTIME),
        "health_profile": HEALTH_PROFILE,
        "artifact_sha256": artifact_sha256,
        "artifact_path": "",
        "model_compat": [],
        "related_components": ["engine.runtime", "mt.marian"],
        "checks": ["import", "compile", "contract_smoke", "session_smoke"],
        "platform": PLATFORM,
        "arch": ARCH,
        "update_channel": UPDATE_CHANNEL,
        "resources": dict(RESOURCES),
        "metadata": {
            "api_contract_version": COMPONENT_API_VERSION,
            "required_api_contracts": {"engine.runtime": ">=1.0.0"},
            "update_channel": UPDATE_CHANNEL,
            "platform": PLATFORM,
            "arch": ARCH,
            "resources": dict(RESOURCES),
            "module_digest": module_digest(),
        },
    }


def manifest() -> dict[str, Any]:
    """The complete module manifest (addendum fields in one object)."""
    data = to_component_manifest()
    data.update({
        "component_version": COMPONENT_VERSION,
        "component_api_version": COMPONENT_API_VERSION,
        "supported_core": SUPPORTED_CORE,
        "supported_engine": SUPPORTED_ENGINE,
        "platform": PLATFORM,
        "arch": ARCH,
        "update_channel": UPDATE_CHANNEL,
        "required_runtime": dict(REQUIRED_RUNTIME),
        "checksum": module_digest(),
        "resources": dict(RESOURCES),
    })
    return data


__all__ = [
    "COMPONENT_ID", "COMPONENT_NAME", "COMPONENT_VERSION",
    "COMPONENT_API_VERSION", "SUPPORTED_CORE", "SUPPORTED_ENGINE",
    "UPDATE_CHANNEL", "PLATFORM", "ARCH", "HEALTH_PROFILE",
    "REQUIRED_RUNTIME", "DEPENDENCIES", "RESOURCES", "module_root",
    "module_files", "module_digest", "to_component_manifest", "manifest",
]
