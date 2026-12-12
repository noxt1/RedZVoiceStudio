"""Resolve the active ``engine.streaming`` component and put it on sys.path.

The Streaming Engine is delivered as a Component Lifecycle artifact (zip or
directory). This loader reads the *existing* component registry - it does not
create a second registry - and prepends the active artifact so the engine host
imports the version the Component Lifecycle activated. Without an active
artifact the bundled ``auraloom_stream`` is used.

Rollback needs nothing here: the registry's ``artifact_path`` points back to
the previous version and the next engine start resolves it.
"""

from __future__ import annotations

import json
import os
import sys

COMPONENT_ID = "engine.streaming"
ACTIVE_STATES = ("ACTIVE", "READY")


def component_root() -> str:
    explicit = os.environ.get("AURALOOM_COMPONENT_ROOT", "").strip()
    if explicit:
        return explicit
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    return os.path.join(base, "Auraloom", "components")


def registry_path(root: str | None = None) -> str:
    return os.path.join(root or component_root(),
                        "component_registry.json")


def active_stream_artifact(root: str | None = None) -> str:
    """Path of the active streaming artifact, or '' when none is active."""
    path = registry_path(root)
    if not os.path.isfile(path):
        return ""
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError, TypeError):
        return ""
    components = data.get("components") if isinstance(data, dict) else None
    if not isinstance(components, dict):
        return ""
    record = components.get(COMPONENT_ID)
    if not isinstance(record, dict):
        return ""
    if str(record.get("state") or "") not in ACTIVE_STATES:
        return ""
    artifact = str(record.get("artifact_path") or "")
    if not artifact or not os.path.exists(artifact):
        return ""
    return artifact


def activate_stream_component(root: str | None = None) -> dict:
    """Prepend the active artifact to sys.path; returns a privacy-safe view."""
    artifact = active_stream_artifact(root)
    import_root = ""
    if artifact:
        # A zip contains ``auraloom_stream/``; a directory artifact may be the
        # package itself, in which case its parent is the import root.
        if (os.path.isdir(artifact)
                and os.path.basename(os.path.normpath(artifact))
                == "auraloom_stream"):
            import_root = os.path.dirname(os.path.normpath(artifact))
        else:
            import_root = artifact
    source = "component" if import_root else ""
    if not import_root:
        # No active component: use the bundled package next to tools/.
        # In an ONEDIR the bundle root also holds the application's own
        # Python extension modules; putting it on sys.path would shadow the
        # engine interpreter's stdlib. `stream_pkg/` isolates the package.
        bundled = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        for candidate in (os.path.join(bundled, "stream_pkg"), bundled):
            if os.path.isfile(os.path.join(candidate, "auraloom_stream",
                                          "__init__.py")):
                import_root = candidate
                source = "bundled"
                break
    activated = False
    if import_root and import_root not in sys.path:
        sys.path.insert(0, import_root)
        activated = True
    elif import_root:
        activated = True
    return {"component_id": COMPONENT_ID,
            "artifact": os.path.basename(artifact) if artifact else "",
            "source": source,
            "activated": activated}


__all__ = ["COMPONENT_ID", "component_root", "registry_path",
           "active_stream_artifact", "activate_stream_component"]
