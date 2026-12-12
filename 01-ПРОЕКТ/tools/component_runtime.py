"""Engine Runtime as a first-class Auraloom Component Lifecycle component.

The Engine Runtime is the portable Python + site-packages tree that lives at
``engine/`` next to the application (see ``app/studio_paths.py``).  This module
owns three things the generic Component Lifecycle pieces do not:

1. **Full-manifest identification** (:func:`build_manifest`,
   :func:`verify_manifest`).  Every shipped file is identified by relative
   path, size, SHA-256, logical component id, revision, criticality and an
   optional allowed exception.  The file set is produced by
   ``tools/packaging_rules.iter_engine_files`` -- exactly the set that goes
   into ``engine.zip`` -- so a manifest can never silently degrade to
   "python.exe exists and torch/version.py imports".

2. **Staged transactional update on one volume**
   (:class:`RuntimeUpdater`).  The new tree is staged next to the active tree,
   verified against its manifest, compatibility-checked, then activated with
   two directory renames::

       engine            -> engine.previous      (rename 1)
       engine.staged-<id> -> engine              (rename 2)

   The old tree stays as ``engine.previous`` until COMMIT, then it is deleted.
   A failure after rename 1 restores the old tree by renaming it back.  A
   durable marker (``marker.json``) is written *before* rename 1, so a crash in
   the window between the renames and COMMIT is recoverable by
   :meth:`RuntimeUpdater.recover`, which is idempotent.

3. **Health and integration hooks**.  :func:`health_check_imports` starts the
   runtime Python (or falls back to the host Python with the runtime
   site-packages on ``PYTHONPATH``) in a subprocess with a timeout and imports
   the key libraries.  :func:`health_check_ipc` enforces a timeout around a
   caller-provided ping/pong callback -- this module never starts the real
   engine process or speaks the real IPC itself.

User data (models, Hugging Face cache, workspace, profiles, settings) never
lives inside the runtime root.  :func:`default_user_data_roots` enumerates the
known locations and :func:`assert_runtime_root_separate` rejects an overlapping
runtime root or a manifest entry whose real path escapes into user data.

Windows rename semantics (why the design looks like this):

* ``os.rename`` of a directory is atomic on NTFS only within one volume; across
  volumes it fails (``WinError 17``).  :func:`same_volume` is checked before a
  transaction starts.
* ``os.rename`` fails if the destination exists -- hence ``.previous`` must be
  absent before activation and leftover trees must be recovered first.
* A directory cannot be renamed while a process holds an open handle inside it
  (a running ``python.exe``/loaded DLL).  The caller must stop the engine; a
  retry loop only absorbs short-lived antivirus/indexer handles.
* Renaming a junction/symlink moves the link, not the target.  The runtime root
  and the candidate tree must be real directories (checked).
* Read-only files block deletion, not the directory rename; cleanup clears the
  read-only attribute.
* Paths beyond ``MAX_PATH`` need Windows long-path support; this module relies
  on the same paths the installer already uses and does not add ``\\\\?\\``
  prefixes (documented limitation).

Adapter API for ``UpdateOrchestrator`` (see :class:`RuntimeComponentAdapter`):
``identify``, ``verify``, ``apply`` and ``recover``.  The orchestrator change
needed to call it is deliberately not made in this module's commit -- only a
component-routed branch is required (see the sprint report/handoff).
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import stat
import subprocess
import sys
import threading
import time
import uuid
from dataclasses import asdict, dataclass, field
from typing import Any, Callable, Iterable, Mapping

try:  # The manifest file set must be identical to engine.zip.
    import packaging_rules
except Exception:  # pragma: no cover - only when tools/ is not on sys.path
    packaging_rules = None


COMPONENT_ID = "engine.runtime"
MANIFEST_SCHEMA = 1
MARKER_SCHEMA = 1

#: Libraries checked by default by :func:`health_check_imports`.  They are the
#: heavy runtime imports named by ``packaging_rules.ENGINE_REQUIRED``.
KEY_IMPORT_MODULES = (
    "numpy",
    "scipy",
    "torch",
    "transformers",
    "faster_whisper",
    "onnxruntime",
    "sentencepiece",
)

_TERMINAL_STATES = frozenset({"CLEANED", "ROLLED_BACK", "ABORTED"})
_CRASH_STATES = frozenset({"PREPARED", "ACTIVATED", "COMMITTING", "ROLLING_BACK"})
_PRE_ACTIVATION_STATES = frozenset({"STAGING", "STAGED"})
_MARKER_NAME = "marker.json"


class RuntimeUpdateError(RuntimeError):
    """A runtime transaction failed in a way the caller must see."""


class RuntimeUserDataError(RuntimeUpdateError):
    """The runtime root or a manifest entry overlaps user data."""


# ---------------------------------------------------------------------------
# Small durable filesystem helpers
# ---------------------------------------------------------------------------
def sha256_file(path: str, chunk_size: int = 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(chunk_size), b""):
            digest.update(block)
    return digest.hexdigest()


def _sha256_json(payload: Any) -> str:
    text = json.dumps(payload, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _write_json_atomic(path: str, payload: Any) -> None:
    directory = os.path.dirname(os.path.abspath(path))
    os.makedirs(directory, exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, sort_keys=True, indent=1)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)


def _read_json(path: str) -> Any:
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def _is_link(path: str) -> bool:
    if os.path.islink(path):
        return True
    isjunction = getattr(os.path, "isjunction", None)
    return bool(isjunction and isjunction(path))


def _is_real_dir(path: str) -> bool:
    return os.path.isdir(path) and not _is_link(path)


def _inside(child: str, parent: str) -> bool:
    """True when *child* is *parent* or lies below it (case-aware on Windows)."""
    try:
        child_real = os.path.normcase(os.path.realpath(os.path.abspath(child)))
        parent_real = os.path.normcase(os.path.realpath(os.path.abspath(parent)))
        return os.path.commonpath([child_real, parent_real]) == parent_real
    except ValueError:  # different drives
        return False


def _device_id(path: str) -> int | None:
    probe = os.path.abspath(path)
    while probe and not os.path.exists(probe):
        parent = os.path.dirname(probe)
        if parent == probe:
            break
        probe = parent
    try:
        return os.stat(probe).st_dev
    except OSError:
        return None


def same_volume(left: str, right: str) -> bool:
    """Whether two paths live on one volume (rename can be atomic)."""
    if os.name == "nt":
        left_drive = os.path.splitdrive(os.path.abspath(left))[0].lower()
        right_drive = os.path.splitdrive(os.path.abspath(right))[0].lower()
        if left_drive and right_drive:
            return left_drive == right_drive
    left_dev, right_dev = _device_id(left), _device_id(right)
    if left_dev is None or right_dev is None:
        return False
    return left_dev == right_dev


def _rename(src: str, dst: str, retries: int = 10, delay: float = 0.2) -> None:
    """``os.rename`` with a short retry loop for Windows file locks.

    ``os.rename`` (not ``os.replace``) is intentional: the destination must not
    exist, and that invariant is part of the transaction protocol.
    """
    last: OSError | None = None
    for attempt in range(max(1, retries)):
        try:
            os.rename(src, dst)
            return
        except OSError as exc:
            last = exc
            if attempt + 1 >= retries:
                break
            time.sleep(delay * (attempt + 1))
    raise RuntimeUpdateError(f"cannot rename {src} -> {dst}: {last}") from last


def _rmtree(path: str, retries: int = 5) -> None:
    """Remove a tree, clearing read-only attributes; retries Windows locks."""
    if not os.path.exists(path):
        return

    def _onexc(func, failed_path, exc):
        try:
            os.chmod(failed_path, stat.S_IWRITE)
            func(failed_path)
        except OSError:
            pass

    last: OSError | None = None
    for attempt in range(max(1, retries)):
        try:
            shutil.rmtree(path, onexc=_onexc)
            return
        except TypeError:  # Python < 3.12
            shutil.rmtree(path, onerror=lambda f, p, e: _onexc(f, p, e[1]))
            return
        except OSError as exc:
            last = exc
            if attempt + 1 < retries:
                time.sleep(0.2 * (attempt + 1))
    raise RuntimeUpdateError(f"cannot remove {path}: {last}") from last


def _assert_no_links(root: str) -> None:
    """Reject symlinks/junctions anywhere in a candidate tree.

    A junction to the HF cache would otherwise be copied (or worse, followed)
    into the runtime.  Runtime trees are plain directories by contract.
    """
    for base, dirs, files in os.walk(root):
        for name in list(dirs):
            full = os.path.join(base, name)
            if _is_link(full):
                raise RuntimeUserDataError(
                    f"runtime candidate contains a link: {full}")
        for name in files:
            full = os.path.join(base, name)
            if _is_link(full):
                raise RuntimeUserDataError(
                    f"runtime candidate contains a link: {full}")


def normalize_relpath(rel: str) -> str:
    """Normalize a manifest path and reject anything that can escape a root."""
    text = str(rel or "").replace("\\", "/").strip()
    while text.startswith("./"):
        text = text[2:]
    if not text:
        raise ValueError("empty relative path")
    if "\x00" in text:
        raise ValueError(f"path contains NUL: {rel!r}")
    if text.startswith("/") or (len(text) > 1 and text[1] == ":"):
        raise ValueError(f"absolute path is not allowed in a manifest: {rel!r}")
    parts = text.split("/")
    if any(part in ("", ".", "..") for part in parts):
        raise ValueError(f"non-canonical path is not allowed: {rel!r}")
    return "/".join(parts)


# ---------------------------------------------------------------------------
# User data separation
# ---------------------------------------------------------------------------
def _hf_cache_dir() -> str:
    try:
        import model_paths
        return model_paths.hf_hub_dir()
    except Exception:  # noqa: BLE001
        pass
    for key in ("HF_HUB_CACHE", "HUGGINGFACE_HUB_CACHE"):
        value = os.environ.get(key)
        if value:
            return os.path.abspath(os.path.expanduser(value))
    home = os.environ.get("HF_HOME")
    if home:
        return os.path.abspath(os.path.expanduser(os.path.join(home, "hub")))
    return os.path.expanduser(os.path.join("~", ".cache", "huggingface", "hub"))


def default_user_data_roots(app_data_dir: str | None = None) -> list[str]:
    """Known user-data locations that must stay outside the runtime root.

    ``app_data_dir`` defaults to ``%LOCALAPPDATA%\\Auraloom``.  The engine
    itself (``...\\Auraloom\\engine``) is *not* user data, but everything here
    is: workspace (profiles, settings, samples, history), the component
    registry/journal, the component store and the Hugging Face cache.
    """
    base = app_data_dir or os.path.join(
        os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "Auraloom")
    return [
        os.path.join(base, "workspace"),
        os.path.join(base, "components"),
        os.path.join(base, "component_registry.json"),
        os.path.join(base, "component_journal.jsonl"),
        _hf_cache_dir(),
    ]


def assert_runtime_root_separate(runtime_root: str,
                                 user_data_roots: Iterable[str] | None = None) -> None:
    """Raise :class:`RuntimeUserDataError` if the runtime root overlaps user data."""
    roots = list(user_data_roots) if user_data_roots is not None else \
        default_user_data_roots()
    runtime = os.path.abspath(runtime_root)
    for root in roots:
        root = os.path.abspath(root)
        if _inside(runtime, root) or _inside(root, runtime):
            raise RuntimeUserDataError(
                f"runtime root {runtime} overlaps user data {root}")


def assert_manifest_inside_root(manifest: "RuntimeManifest", runtime_root: str,
                                user_data_roots: Iterable[str] | None = None) -> None:
    """Every manifest entry must resolve inside the runtime root and outside user data."""
    roots = list(user_data_roots) if user_data_roots is not None else \
        default_user_data_roots()
    root = os.path.abspath(runtime_root)
    for rel in manifest.files:
        rel = normalize_relpath(rel)
        resolved = os.path.realpath(os.path.join(root, rel.replace("/", os.sep)))
        if not _inside(resolved, root):
            raise RuntimeUserDataError(
                f"manifest entry {rel} resolves outside runtime root: {resolved}")
        for user_root in roots:
            if _inside(resolved, user_root):
                raise RuntimeUserDataError(
                    f"manifest entry {rel} resolves into user data {user_root}")


# ---------------------------------------------------------------------------
# Manifest
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class RuntimeFile:
    """One shipped file of the runtime."""

    relpath: str
    size: int
    sha256: str
    component_id: str = COMPONENT_ID
    revision: str = ""
    criticality: str = "normal"      # "required" | "normal"
    exception: str = ""              # non-empty = may be missing/changed

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "RuntimeFile":
        payload = dict(data or {})
        return cls(
            relpath=normalize_relpath(str(payload.get("relpath") or "")),
            size=int(payload.get("size") or 0),
            sha256=str(payload.get("sha256") or "").lower(),
            component_id=str(payload.get("component_id") or COMPONENT_ID),
            revision=str(payload.get("revision") or ""),
            criticality=str(payload.get("criticality") or "normal"),
            exception=str(payload.get("exception") or ""),
        )


@dataclass
class RuntimeManifest:
    """Complete identification of one runtime tree."""

    component_id: str = COMPONENT_ID
    revision: str = ""
    files: dict[str, RuntimeFile] = field(default_factory=dict)
    required_paths: list[str] = field(default_factory=list)
    allowed_exceptions: dict[str, str] = field(default_factory=dict)
    root_label: str = "engine"
    created_at: float = field(default_factory=time.time)
    schema: int = MANIFEST_SCHEMA

    def __post_init__(self) -> None:
        cleaned: dict[str, RuntimeFile] = {}
        for rel, entry in self.files.items():
            canonical = normalize_relpath(rel)
            if canonical != rel:
                raise ValueError(f"manifest key is not canonical: {rel!r}")
            if len(entry.sha256) != 64 or any(
                    ch not in "0123456789abcdef" for ch in entry.sha256.lower()):
                raise ValueError(f"invalid sha256 for {rel}")
            cleaned[rel] = entry
        self.files = cleaned
        self.required_paths = sorted(set(self.required_paths))
        self.allowed_exceptions = {
            normalize_relpath(k): str(v)
            for k, v in (self.allowed_exceptions or {}).items()
        }

    @property
    def total_size(self) -> int:
        return sum(entry.size for entry in self.files.values())

    def digest(self) -> str:
        payload = {
            "schema": self.schema,
            "component_id": self.component_id,
            "revision": self.revision,
            "root_label": self.root_label,
            "required_paths": sorted(self.required_paths),
            "files": [self.files[key].to_dict() for key in sorted(self.files)],
        }
        return _sha256_json(payload)

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema": self.schema,
            "component_id": self.component_id,
            "revision": self.revision,
            "root_label": self.root_label,
            "created_at": self.created_at,
            "required_paths": sorted(self.required_paths),
            "allowed_exceptions": dict(self.allowed_exceptions),
            "files": [self.files[key].to_dict() for key in sorted(self.files)],
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "RuntimeManifest":
        payload = dict(data or {})
        files = {}
        for item in payload.get("files") or []:
            entry = RuntimeFile.from_dict(item)
            files[entry.relpath] = entry
        return cls(
            component_id=str(payload.get("component_id") or COMPONENT_ID),
            revision=str(payload.get("revision") or ""),
            files=files,
            required_paths=[str(p) for p in payload.get("required_paths") or []],
            allowed_exceptions=dict(payload.get("allowed_exceptions") or {}),
            root_label=str(payload.get("root_label") or "engine"),
            created_at=float(payload.get("created_at") or 0.0),
            schema=int(payload.get("schema") or MANIFEST_SCHEMA),
        )

    def save(self, path: str) -> None:
        _write_json_atomic(path, self.to_dict())

    @classmethod
    def load(cls, path: str) -> "RuntimeManifest":
        return cls.from_dict(_read_json(path))


def _require_packaging_rules():
    if packaging_rules is None:
        raise RuntimeUpdateError(
            "packaging_rules is not importable; add tools/ to sys.path")
    return packaging_rules


def _normalize_exceptions(value: Any) -> dict[str, str]:
    if value is None:
        return {}
    if isinstance(value, Mapping):
        items = value.items()
    else:
        items = ((rel, "allowed") for rel in value)
    return {normalize_relpath(rel): str(reason or "allowed")
            for rel, reason in items}


def build_manifest(runtime_root: str, revision: str = "",
                   component_id: str = COMPONENT_ID,
                   allowed_exceptions: Any = None,
                   critical_paths: Iterable[str] | None = None,
                   component_classifier: Callable[[str], str] | None = None,
                   ) -> RuntimeManifest:
    """Identify every shipped file of a runtime tree.

    The file set comes from :func:`packaging_rules.iter_engine_files` -- the
    same walker that feeds ``engine.zip``.  Each entry records size, SHA-256,
    logical component id, revision, criticality and an allowed exception.

    ``critical_paths`` defaults to ``packaging_rules.ENGINE_REQUIRED`` (the
    files without which the engine does not work).  Files that resolve outside
    ``runtime_root`` (junction/symlink escape) raise :class:`RuntimeUserDataError`.
    """
    rules = _require_packaging_rules()
    root = os.path.abspath(runtime_root)
    if not _is_real_dir(root):
        raise RuntimeUpdateError(f"runtime root is not a real directory: {root}")
    # A manifest must describe a plain tree: a junction inside it could point
    # at user data (or change the file set between identification and update).
    _assert_no_links(root)
    exceptions = _normalize_exceptions(allowed_exceptions)
    required = set(rules.ENGINE_REQUIRED if critical_paths is None
                   else (normalize_relpath(p) for p in critical_paths))
    files: dict[str, RuntimeFile] = {}
    for full, rel in rules.iter_engine_files(root):
        rel = normalize_relpath(rel)
        resolved = os.path.realpath(full)
        if not _inside(resolved, root):
            raise RuntimeUserDataError(
                f"runtime file {rel} resolves outside {root}: {resolved}")
        criticality = "required" if rel in required else "normal"
        exception = exceptions.get(rel, "")
        if criticality == "required" and exception:
            raise ValueError(
                f"required file cannot be an allowed exception: {rel}")
        files[rel] = RuntimeFile(
            relpath=rel,
            size=os.path.getsize(full),
            sha256=sha256_file(full),
            component_id=(component_classifier(rel) if component_classifier
                          else component_id),
            revision=revision,
            criticality=criticality,
            exception=exception,
        )
    return RuntimeManifest(
        component_id=component_id,
        revision=revision,
        files=files,
        required_paths=sorted(required),
        allowed_exceptions=exceptions,
    )


@dataclass
class ManifestVerification:
    """Result of comparing a runtime tree with its manifest."""

    ok: bool = False
    missing: list[str] = field(default_factory=list)
    changed: list[str] = field(default_factory=list)
    extra: list[str] = field(default_factory=list)
    excepted_missing: list[str] = field(default_factory=list)
    excepted_changed: list[str] = field(default_factory=list)
    details: dict[str, str] = field(default_factory=dict)
    file_count: int = 0
    checked_bytes: int = 0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def summary(self) -> str:
        return (f"ok={self.ok} files={self.file_count} "
                f"missing={len(self.missing)} changed={len(self.changed)} "
                f"extra={len(self.extra)}")


def verify_manifest(runtime_root: str, manifest: RuntimeManifest,
                    allow_extra: bool = False,
                    hash_files: bool = True) -> ManifestVerification:
    """Verify a tree against a full manifest: missing, changed and extra files.

    A file marked with an allowed exception is reported separately and does not
    fail verification.  Required files (``manifest.required_paths``) fail even
    if they are absent from the manifest itself.  Extra files always fail unless
    ``allow_extra`` is set.
    """
    rules = _require_packaging_rules()
    result = ManifestVerification()
    root = os.path.abspath(runtime_root)
    exceptions = dict(manifest.allowed_exceptions)
    if not os.path.isdir(root):
        result.missing = sorted(manifest.files)
        result.details["<root>"] = f"runtime root is missing: {root}"
        return result
    present = {normalize_relpath(rel): full
               for full, rel in rules.iter_engine_files(root)}
    result.file_count = len(present)
    for rel, entry in manifest.files.items():
        full = present.get(rel)
        if full is None:
            if entry.exception or rel in exceptions:
                result.excepted_missing.append(rel)
            else:
                result.missing.append(rel)
            continue
        size = os.path.getsize(full)
        result.checked_bytes += size
        if size != entry.size:
            reason = f"size {size} != {entry.size}"
            if entry.exception or rel in exceptions:
                result.excepted_changed.append(rel)
            else:
                result.changed.append(rel)
            result.details[rel] = reason
            continue
        if hash_files:
            actual = sha256_file(full)
            if actual.lower() != entry.sha256.lower():
                reason = f"sha256 {actual} != {entry.sha256}"
                if entry.exception or rel in exceptions:
                    result.excepted_changed.append(rel)
                else:
                    result.changed.append(rel)
                result.details[rel] = reason
    known = set(manifest.files)
    result.extra = sorted(rel for rel in present if rel not in known)
    required_missing = [rel for rel in manifest.required_paths
                        if rel not in present and rel not in exceptions]
    result.missing = sorted(set(result.missing) | set(required_missing))
    result.missing.sort()
    result.changed.sort()
    result.excepted_missing.sort()
    result.excepted_changed.sort()
    result.ok = not result.missing and not result.changed and \
        (allow_extra or not result.extra)
    return result


# ---------------------------------------------------------------------------
# Health checks
# ---------------------------------------------------------------------------
@dataclass
class RuntimeHealth:
    """Structured health result (never a bare exit code)."""

    status: str = "INCONCLUSIVE"     # PASS | WARN | NOT_APPLICABLE | INCONCLUSIVE | FAIL
    detail: str = ""
    metrics: dict[str, Any] = field(default_factory=dict)
    elapsed_s: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def find_runtime_python(runtime_root: str) -> str | None:
    """Locate the runtime interpreter in portable and venv layouts."""
    candidates = (
        "python/python.exe",
        "python.exe",
        "Scripts/python.exe",
        "bin/python",
        "bin/python3",
    )
    for rel in candidates:
        path = os.path.join(runtime_root, rel.replace("/", os.sep))
        if os.path.isfile(path):
            return path
    return None


def _runtime_site_packages(runtime_root: str) -> list[str]:
    candidates = (
        "Lib/site-packages",
        "python/Lib/site-packages",
        "lib/site-packages",
        "lib/python3.12/site-packages",
        "lib/python3.13/site-packages",
        "lib/python3.14/site-packages",
    )
    return [os.path.join(runtime_root, rel.replace("/", os.sep))
            for rel in candidates
            if os.path.isdir(os.path.join(runtime_root, rel.replace("/", os.sep)))]


def _runtime_env(runtime_root: str,
                 extra: Mapping[str, str] | None = None) -> dict[str, str]:
    env = {key: value for key, value in os.environ.items()
           if key.upper() not in ("PYTHONHOME", "PYTHONSTARTUP")}
    env["PYTHONDONTWRITEBYTECODE"] = "1"  # never mutate the runtime by importing
    env["PYTHONIOENCODING"] = "utf-8"
    sites = _runtime_site_packages(runtime_root)
    if sites:
        old = env.get("PYTHONPATH", "")
        env["PYTHONPATH"] = os.pathsep.join(sites + ([old] if old else []))
    if extra:
        env.update({str(k): str(v) for k, v in extra.items()})
    return env


def health_check_imports(runtime_root: str,
                         modules: Iterable[str] | None = None,
                         timeout_s: float = 60.0,
                         python_executable: str | None = None,
                         extra_env: Mapping[str, str] | None = None,
                         ) -> RuntimeHealth:
    """Import key libraries in a subprocess with a hard timeout.

    The runtime interpreter is preferred; if the tree has none (e.g. a fake
    runtime in tests) the host interpreter is used with the runtime
    ``site-packages`` on ``PYTHONPATH``.  Bytecode writing is disabled so a
    health check can never invalidate the manifest it just verified.  A
    timeout, a non-zero exit without parseable output, or any failed import is
    ``FAIL``.
    """
    started = time.time()
    module_list = list(modules or KEY_IMPORT_MODULES)
    python = python_executable or find_runtime_python(runtime_root)
    origin = "runtime"
    if not python:
        python, origin = sys.executable, "host"
    if not python or not os.path.isfile(python):
        return RuntimeHealth("INCONCLUSIVE", "no python interpreter available",
                             {"runtime_root": runtime_root},
                             time.time() - started)
    sites = _runtime_site_packages(runtime_root)
    if origin == "host" and not sites:
        return RuntimeHealth(
            "INCONCLUSIVE",
            "runtime has no python and no site-packages; cannot verify imports",
            {"runtime_root": runtime_root}, time.time() - started)
    code = (
        "import json\n"
        f"mods = {module_list!r}\n"
        "out = {}\n"
        "for name in mods:\n"
        "    try:\n"
        "        __import__(name)\n"
        "        out[name] = 'ok'\n"
        "    except BaseException as exc:\n"
        "        out[name] = type(exc).__name__ + ': ' + str(exc)\n"
        "print(json.dumps(out))\n"
    )
    env = _runtime_env(runtime_root, extra_env)
    scratch = os.environ.get("TEMP") or os.environ.get("TMP") or ""
    try:
        proc = subprocess.run(
            [python, "-B", "-c", code],
            capture_output=True, text=True, timeout=timeout_s,
            env=env, cwd=scratch if scratch and os.path.isdir(scratch) else None,
        )
    except subprocess.TimeoutExpired:
        return RuntimeHealth(
            "FAIL", f"import check timed out after {timeout_s}s",
            {"timeout_s": timeout_s, "python": python, "origin": origin,
             "modules": module_list}, time.time() - started)
    except OSError as exc:
        return RuntimeHealth("FAIL", f"cannot start {python}: {exc}",
                             {"python": python, "origin": origin},
                             time.time() - started)
    payload: dict[str, str] = {}
    lines = [line for line in (proc.stdout or "").strip().splitlines() if line]
    if lines:
        try:
            parsed = json.loads(lines[-1])
            if isinstance(parsed, dict):
                payload = {str(k): str(v) for k, v in parsed.items()}
        except ValueError:
            payload = {}
    if not payload:
        detail = (proc.stderr or proc.stdout or "").strip()[-400:]
        return RuntimeHealth(
            "FAIL", f"import check produced no result (exit {proc.returncode}): "
                    f"{detail}",
            {"python": python, "origin": origin, "returncode": proc.returncode},
            time.time() - started)
    failures = {name: value for name, value in payload.items() if value != "ok"}
    missing = [name for name in module_list if name not in payload]
    metrics = {"python": python, "origin": origin,
               "modules": module_list, "results": payload}
    if failures or missing:
        parts = [f"{name}: {value}" for name, value in sorted(failures.items())]
        parts += [f"{name}: no result" for name in missing]
        return RuntimeHealth("FAIL", "; ".join(parts), metrics,
                             time.time() - started)
    return RuntimeHealth("PASS", f"imported {len(module_list)} modules",
                         metrics, time.time() - started)


def health_check_ipc(ping: Callable[[dict[str, Any]], Any],
                     timeout_s: float = 10.0,
                     context: Mapping[str, Any] | None = None) -> RuntimeHealth:
    """Ping/pong hook with a timeout.

    ``ping`` is provided by the caller (the engine IPC transport): it receives
    a context dict, sends a ping and returns the pong payload.  This module
    never starts or speaks to the real engine.  ``None``, ``{"pong": False}``,
    an exception or a timeout is ``FAIL``.
    """
    started = time.time()
    box: dict[str, Any] = {}
    ctx = dict(context or {})

    def _run() -> None:
        try:
            box["result"] = ping(ctx)
        except BaseException as exc:  # noqa: BLE001 - reported, never raised
            box["error"] = exc

    thread = threading.Thread(target=_run, name="runtime-ipc-ping", daemon=True)
    thread.start()
    thread.join(timeout_s)
    elapsed = time.time() - started
    if thread.is_alive():
        return RuntimeHealth("FAIL", f"IPC ping timed out after {timeout_s}s",
                             {"timeout_s": timeout_s}, elapsed)
    if "error" in box:
        exc = box["error"]
        return RuntimeHealth("FAIL", f"{type(exc).__name__}: {exc}",
                             {"exception": type(exc).__name__}, elapsed)
    result = box.get("result")
    if result is None:
        return RuntimeHealth("FAIL", "IPC ping returned no pong",
                             {}, elapsed)
    if isinstance(result, Mapping) and result.get("pong") is False:
        return RuntimeHealth("FAIL", "IPC pong reported failure",
                             {"pong": dict(result)}, elapsed)
    return RuntimeHealth("PASS", "IPC pong received",
                         {"pong": result if isinstance(result, (str, int, float, bool))
                          else "received"}, elapsed)


# ---------------------------------------------------------------------------
# Transaction results
# ---------------------------------------------------------------------------
@dataclass
class RuntimeUpdateResult:
    ok: bool = False
    status: str = "FAILED"           # COMMITTED | ROLLED_BACK | ABORTED | INCOMPATIBLE | FAILED
    transaction_id: str = ""
    runtime_root: str = ""
    stages: list[dict[str, Any]] = field(default_factory=list)
    error: str = ""
    rollback_ok: bool | None = None
    rollback_detail: str = ""
    cleanup_deferred: str = ""
    manifest_digest: str = ""

    def add_stage(self, name: str, status: str, detail: str = "",
                  elapsed_s: float = 0.0, **extra: Any) -> None:
        stage = {"name": name, "status": status, "detail": detail,
                 "elapsed_s": round(float(elapsed_s), 3)}
        stage.update(extra)
        self.stages.append(stage)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class RuntimeRecoveryResult:
    checked: int = 0
    actions: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


# ---------------------------------------------------------------------------
# Runtime updater
# ---------------------------------------------------------------------------
class RuntimeUpdater:
    """Staged, rename-based, recoverable update of one runtime tree."""

    def __init__(self, runtime_root: str, control_root: str | None = None, *,
                 current_manifest: RuntimeManifest | Mapping[str, Any] | None = None,
                 user_data_roots: Iterable[str] | None = None,
                 journal: Any = None,
                 python_timeout_s: float = 60.0,
                 import_modules: Iterable[str] | None = None,
                 ipc_ping: Callable[[dict[str, Any]], Any] | None = None,
                 health_fail_on: Iterable[str] = ("FAIL",),
                 fault_hook: Callable[[str], None] | None = None,
                 rename_retries: int = 10,
                 rename_delay: float = 0.2,
                 keep_failed: bool = False) -> None:
        self.runtime_root = os.path.abspath(runtime_root)
        self.control_root = os.path.abspath(control_root or os.path.join(
            os.path.dirname(self.runtime_root), ".auraloom-runtime-tx"))
        self.transactions_dir = os.path.join(self.control_root, "transactions")
        self.previous_root = self.runtime_root + ".previous"
        if isinstance(current_manifest, Mapping):
            current_manifest = RuntimeManifest.from_dict(dict(current_manifest))
        self.current_manifest: RuntimeManifest | None = current_manifest
        self.user_data_roots = (list(user_data_roots)
                                if user_data_roots is not None else None)
        self.journal = journal
        self.python_timeout_s = float(python_timeout_s)
        self.import_modules = tuple(import_modules or KEY_IMPORT_MODULES)
        self.ipc_ping = ipc_ping
        self.health_fail_on = frozenset(
            str(status).upper() for status in health_fail_on)
        self.fault_hook = fault_hook
        self.rename_retries = int(rename_retries)
        self.rename_delay = float(rename_delay)
        self.keep_failed = bool(keep_failed)

    # -- public API --------------------------------------------------------
    def identify(self, revision: str = "", allowed_exceptions: Any = None,
                 ) -> RuntimeManifest:
        """Build the full manifest of the active runtime tree."""
        return build_manifest(self.runtime_root, revision=revision,
                              component_id=COMPONENT_ID,
                              allowed_exceptions=allowed_exceptions)

    def verify(self, manifest: RuntimeManifest | None = None,
               allow_extra: bool = False) -> ManifestVerification:
        """Verify the active tree against a manifest (default: remembered one)."""
        manifest = manifest or self.current_manifest
        if manifest is None:
            raise RuntimeUpdateError("no manifest to verify against")
        return verify_manifest(self.runtime_root, manifest,
                               allow_extra=allow_extra)

    def apply(self, candidate_root: str,
              candidate_manifest: RuntimeManifest | Mapping[str, Any], *,
              compatibility_hook: Callable[[dict[str, Any]], Any] | None = None,
              prepare_hook: Callable[[dict[str, Any]], Any] | None = None,
              health_checks: Iterable[Callable[[dict[str, Any]], Any]] | None = None,
              integration_hook: Callable[[dict[str, Any]], Any] | None = None,
              stop_process_hook: Callable[[dict[str, Any]], Any] | None = None,
              start_process_hook: Callable[[dict[str, Any]], Any] | None = None,
              transaction_id: str | None = None,
              stage_action: str = "auto") -> RuntimeUpdateResult:
        """Run one engine-runtime transaction.

        Protocol: preflight -> stage -> verify staged manifest -> compatibility
        -> prepare (marker) -> stop process -> rename old to ``.previous`` ->
        rename stage into place -> start process -> health -> integration ->
        COMMIT (delete ``.previous``) or ROLLBACK (rename back and verify the
        old manifest).

        Exceptions are turned into a result.  ``BaseException`` (process kill,
        ``KeyboardInterrupt``, simulated crash) is *not* caught: the marker is
        left behind for :meth:`recover`.
        """
        txid = transaction_id or uuid.uuid4().hex
        if not txid or any(ch not in "abcdefghijklmnopqrstuvwxyz"
                                  "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._-"
                           for ch in txid):
            raise ValueError(f"unsafe transaction id: {txid!r}")
        result = RuntimeUpdateResult(transaction_id=txid,
                                     runtime_root=self.runtime_root)
        started = time.time()
        tx_dir = os.path.join(self.transactions_dir, txid)
        stage_root = self.runtime_root + ".staged-" + txid
        marker: dict[str, Any] = {}
        try:
            if isinstance(candidate_manifest, Mapping):
                candidate_manifest = RuntimeManifest.from_dict(
                    dict(candidate_manifest))
            if not isinstance(candidate_manifest, RuntimeManifest):
                raise TypeError("candidate_manifest must be RuntimeManifest or dict")
            self._preflight(candidate_root, candidate_manifest)
            if os.path.exists(tx_dir) or os.path.exists(stage_root):
                raise RuntimeUpdateError(
                    f"transaction path already exists: {tx_dir} / {stage_root}")
            os.makedirs(tx_dir, exist_ok=True)

            old_manifest = self.current_manifest
            if old_manifest is None and os.path.isdir(self.runtime_root):
                # Snapshot the active tree; without a prior manifest only
                # required-file presence can be judged, which is honest.
                old_manifest = self.identify()
            old_verification = None
            if old_manifest is not None and os.path.isdir(self.runtime_root):
                old_verification = verify_manifest(self.runtime_root, old_manifest)
                result.add_stage(
                    "identify_current", "PASS" if old_verification.ok else "FAIL",
                    old_verification.summary(), time.time() - started,
                    digest=old_manifest.digest())
                if not old_verification.ok:
                    raise RuntimeUpdateError(
                        "active runtime does not match the current manifest: "
                        + old_verification.summary())
            elif os.path.isdir(self.runtime_root):
                result.add_stage("identify_current", "INCONCLUSIVE",
                                 "no prior manifest; only required files checked")

            marker = {
                "schema": MARKER_SCHEMA,
                "transaction_id": txid,
                "component_id": COMPONENT_ID,
                "state": "STAGING",
                "runtime_root": self.runtime_root,
                "previous_root": self.previous_root,
                "stage_root": stage_root,
                "candidate_source": os.path.abspath(candidate_root),
                "stage_action": "",
                "had_runtime_before": os.path.isdir(self.runtime_root),
                "activated": False,
                "old_revision": old_manifest.revision if old_manifest else "",
                "new_revision": candidate_manifest.revision,
                "old_manifest_digest": old_manifest.digest() if old_manifest else "",
                "new_manifest_digest": candidate_manifest.digest(),
                "old_file_count": len(old_manifest.files) if old_manifest else 0,
                "new_file_count": len(candidate_manifest.files),
                "created_at": time.time(),
                "updated_at": time.time(),
                "history": [{"state": "STAGING", "at": time.time()}],
            }
            self._save_marker(tx_dir, marker)
            if old_manifest is not None:
                old_manifest.save(os.path.join(tx_dir, "manifest_before.json"))
            candidate_manifest.save(os.path.join(tx_dir, "manifest_after.json"))

            # 1. Stage (same volume as the runtime root).
            action = self._resolve_stage_action(candidate_root, stage_root,
                                                stage_action)
            self._check_free_space(candidate_manifest, action)
            stage_started = time.time()
            self._stage_tree(candidate_root, stage_root, action)
            self._set_state(tx_dir, marker, "STAGED", stage_action=action)
            result.add_stage("staging", "PASS",
                             f"{action}: {candidate_root} -> {stage_root}",
                             time.time() - stage_started, action=action)

            # 2. Verify the staged tree against the candidate manifest.
            verification = verify_manifest(stage_root, candidate_manifest)
            result.add_stage(
                "verify_manifest", "PASS" if verification.ok else "FAIL",
                verification.summary(), time.time() - stage_started,
                digest=candidate_manifest.digest())
            if not verification.ok:
                raise RuntimeUpdateError(
                    "staged runtime does not match its manifest: "
                    + verification.summary())
            assert_manifest_inside_root(candidate_manifest, stage_root,
                                        self.user_data_roots)

            # 3. Compatibility hook (caller-owned policy).
            context = self._context(marker, candidate_manifest, old_manifest)
            if compatibility_hook is not None:
                compat_started = time.time()
                compat = compatibility_hook(context)
                ok = _hook_ok(compat)
                result.add_stage("compatibility", "PASS" if ok else "FAIL",
                                 _hook_detail(compat), time.time() - compat_started)
                if not ok:
                    self._abort(tx_dir, marker, stage_root,
                                result, status="INCOMPATIBLE",
                                error="compatibility hook rejected the candidate")
                    return result
            else:
                result.add_stage("compatibility", "NOT_APPLICABLE")

            # 4. Prepare: durable marker before the first rename.
            if prepare_hook is not None:
                prepare_started = time.time()
                prepared = prepare_hook(context)
                ok = _hook_ok(prepared)
                result.add_stage("prepare:hook", "PASS" if ok else "FAIL",
                                 _hook_detail(prepared),
                                 time.time() - prepare_started)
                if not ok:
                    self._abort(tx_dir, marker, stage_root,
                                result, status="ABORTED",
                                error="prepare hook failed")
                    return result
            self._set_state(tx_dir, marker, "PREPARED")
            result.add_stage("prepare:marker", "PASS",
                             "marker PREPARED is durable")

            if stop_process_hook is not None:
                stopped = stop_process_hook(context)
                if not _hook_ok(stopped):
                    self._abort(tx_dir, marker, stage_root,
                                result, status="ABORTED",
                                error="stop_process hook failed")
                    return result

            # 5. Activate by two same-volume renames.
            if os.path.exists(self.previous_root):
                raise RuntimeUpdateError(
                    f"leftover previous tree exists: {self.previous_root}; "
                    "run recover() first")
            self._fault("before_activation")
            if marker["had_runtime_before"]:
                rename_started = time.time()
                _rename(self.runtime_root, self.previous_root,
                        self.rename_retries, self.rename_delay)
                result.add_stage("activate:old_moved", "PASS",
                                 f"{self.runtime_root} -> {self.previous_root}",
                                 time.time() - rename_started)
            self._fault("after_old_moved")
            try:
                _rename(stage_root, self.runtime_root,
                        self.rename_retries, self.rename_delay)
            except BaseException:
                # Best effort immediate restore; recovery handles a crash.
                try:
                    if (marker["had_runtime_before"]
                            and not os.path.isdir(self.runtime_root)
                            and os.path.isdir(self.previous_root)):
                        _rename(self.previous_root, self.runtime_root,
                                self.rename_retries, self.rename_delay)
                except Exception:  # noqa: BLE001 - original error wins
                    pass
                raise
            self._set_state(tx_dir, marker, "ACTIVATED", activated=True)
            result.add_stage("activate:new_tree", "PASS",
                             f"{stage_root} -> {self.runtime_root}")
            self._fault("after_activate")

            if start_process_hook is not None:
                started_proc = start_process_hook(context)
                if not _hook_ok(started_proc):
                    raise RuntimeUpdateError("start_process hook failed")

            # 6. Health checks.
            checks = list(health_checks) if health_checks is not None else \
                self._default_health_checks()
            for index, check in enumerate(checks):
                check_started = time.time()
                health = _normalize_health(check(self._context(
                    marker, candidate_manifest, old_manifest)))
                name = f"health:{index}"
                result.add_stage(name, health.status, health.detail,
                                 health.elapsed_s or time.time() - check_started,
                                 metrics=health.metrics)
                if health.status in self.health_fail_on:
                    raise RuntimeUpdateError(
                        f"health check failed ({name}): {health.detail}")

            # 7. Integration hook.
            if integration_hook is not None:
                integration_started = time.time()
                integrated = integration_hook(self._context(
                    marker, candidate_manifest, old_manifest))
                ok = _hook_ok(integrated)
                result.add_stage("integration", "PASS" if ok else "FAIL",
                                 _hook_detail(integrated),
                                 time.time() - integration_started)
                if not ok:
                    raise RuntimeUpdateError("integration hook failed")
            else:
                result.add_stage("integration", "NOT_APPLICABLE")

            self._fault("before_commit")

            # 8. Commit.
            self._set_state(tx_dir, marker, "COMMITTING")
            self._set_state(tx_dir, marker, "COMMITTED")
            result.ok = True
            result.status = "COMMITTED"
            result.manifest_digest = candidate_manifest.digest()
            result.add_stage("commit", "PASS", "new runtime committed",
                             time.time() - started)
            cleanup_error = self._cleanup_previous()
            if cleanup_error:
                result.cleanup_deferred = cleanup_error
                result.add_stage("cleanup", "WARN", cleanup_error)
            else:
                self._set_state(tx_dir, marker, "CLEANED")
                result.add_stage("cleanup", "PASS", "previous tree removed")
            self.current_manifest = candidate_manifest
            return result
        except Exception as exc:  # noqa: BLE001 - converted to a result
            result.error = f"{type(exc).__name__}: {exc}"
            if not marker:
                result.status = "ABORTED"
                return result
            if marker.get("state") in _CRASH_STATES or os.path.isdir(
                    self.previous_root):
                rollback = self._rollback_after_failure(tx_dir, marker,
                                                       stage_root)
                result.rollback_ok = rollback.get("ok")
                result.rollback_detail = rollback.get("detail", "")
                result.status = "ROLLED_BACK" if rollback.get("ok") else "FAILED"
                result.add_stage("rollback",
                                 "PASS" if rollback.get("ok") else "FAIL",
                                 result.rollback_detail)
            else:
                if marker:
                    self._abort(tx_dir, marker, stage_root,
                                result, status="ABORTED", error=result.error)
                else:
                    result.status = "ABORTED"
            return result


    # -- hooks -------------------------------------------------------------
    def _default_health_checks(self) -> list[Callable[[dict[str, Any]], Any]]:
        checks: list[Callable[[dict[str, Any]], Any]] = [
            lambda ctx: health_check_imports(
                ctx["runtime_root"], modules=self.import_modules,
                timeout_s=self.python_timeout_s),
        ]
        if self.ipc_ping is not None:
            ping = self.ipc_ping
            checks.append(lambda ctx: health_check_ipc(
                ping, timeout_s=min(30.0, self.python_timeout_s), context=ctx))
        return checks

    def _context(self, marker: Mapping[str, Any],
                 candidate: RuntimeManifest,
                 current: RuntimeManifest | None) -> dict[str, Any]:
        return {
            "transaction_id": marker.get("transaction_id", ""),
            "component_id": COMPONENT_ID,
            "runtime_root": self.runtime_root,
            "previous_root": self.previous_root,
            "stage_root": marker.get("stage_root", ""),
            "candidate_manifest": candidate.to_dict(),
            "candidate_manifest_digest": candidate.digest(),
            "current_manifest": current.to_dict() if current else None,
            "current_manifest_digest": current.digest() if current else "",
        }

    def _fault(self, point: str) -> None:
        if self.fault_hook is not None:
            self.fault_hook(point)

    # -- preflight ---------------------------------------------------------
    def _preflight(self, candidate_root: str,
                   candidate_manifest: RuntimeManifest) -> None:
        if not candidate_manifest.files:
            raise RuntimeUpdateError("candidate manifest has no files")
        if candidate_manifest.component_id != COMPONENT_ID:
            raise RuntimeUpdateError(
                f"candidate component {candidate_manifest.component_id!r} "
                f"is not {COMPONENT_ID!r}")
        candidate = os.path.abspath(candidate_root)
        if not _is_real_dir(candidate):
            raise RuntimeUpdateError(
                f"candidate root is not a real directory: {candidate}")
        if os.path.isdir(self.runtime_root) and not _is_real_dir(self.runtime_root):
            raise RuntimeUpdateError(
                "runtime root is a link/junction; refusing to update through it: "
                + self.runtime_root)
        os.makedirs(os.path.dirname(self.runtime_root), exist_ok=True)
        if not same_volume(candidate, self.runtime_root):
            raise RuntimeUpdateError(
                "candidate and runtime root are on different volumes; "
                "rename-based update requires one volume")
        if not same_volume(self.control_root, self.runtime_root):
            raise RuntimeUpdateError(
                "control root and runtime root are on different volumes")
        assert_runtime_root_separate(self.runtime_root, self.user_data_roots)
        _assert_no_links(candidate)

    def _resolve_stage_action(self, candidate_root: str, stage_root: str,
                              stage_action: str) -> str:
        action = (stage_action or "auto").lower()
        if action == "auto":
            return "move" if same_volume(candidate_root, stage_root) else "copy"
        if action not in ("move", "copy"):
            raise ValueError(f"unknown stage action: {stage_action!r}")
        if action == "move" and not same_volume(candidate_root, stage_root):
            raise RuntimeUpdateError("stage_action=move requires the same volume")
        return action

    def _check_free_space(self, candidate_manifest: RuntimeManifest,
                          action: str) -> None:
        free = shutil.disk_usage(os.path.dirname(self.runtime_root)).free
        needed = 64 * 1024 * 1024  # marker/manifests margin
        if action == "copy":
            needed += candidate_manifest.total_size
        if free < needed:
            raise RuntimeUpdateError(
                f"not enough free space for {action}: need {needed} B, "
                f"have {free} B")

    def _stage_tree(self, candidate_root: str, stage_root: str,
                    action: str) -> None:
        if os.path.exists(stage_root):
            raise RuntimeUpdateError(f"staging path already exists: {stage_root}")
        if action == "move":
            _rename(candidate_root, stage_root,
                    self.rename_retries, self.rename_delay)
        else:
            shutil.copytree(candidate_root, stage_root)

    # -- marker/journal ----------------------------------------------------
    @staticmethod
    def _marker_path(tx_dir: str) -> str:
        return os.path.join(tx_dir, _MARKER_NAME)

    def _save_marker(self, tx_dir: str, marker: dict[str, Any]) -> None:
        marker["updated_at"] = time.time()
        _write_json_atomic(self._marker_path(tx_dir), marker)
        self._journal(str(marker.get("state") or ""), marker)

    def _set_state(self, tx_dir: str, marker: dict[str, Any], state: str,
                   **fields: Any) -> None:
        marker.update(fields)
        if marker.get("state") != state:
            marker["state"] = state
            marker.setdefault("history", []).append(
                {"state": state, "at": time.time()})
        self._save_marker(tx_dir, marker)

    def _journal(self, event: str, payload: Mapping[str, Any]) -> None:
        if self.journal is None:
            return
        record = getattr(self.journal, "record", None)
        if record is None:
            return
        try:
            record(event, dict(payload))
        except Exception:  # noqa: BLE001 - journal must not break an update
            pass

    # -- abort / rollback --------------------------------------------------
    def _abort(self, tx_dir: str, marker: dict[str, Any], stage_root: str,
               result: RuntimeUpdateResult,
               status: str, error: str) -> None:
        result.status = status
        result.error = error
        try:
            self._dispose_stage(stage_root, marker)
        except Exception as exc:  # noqa: BLE001
            result.stages.append({"name": "cleanup", "status": "WARN",
                                  "detail": str(exc), "elapsed_s": 0.0})
        try:
            self._set_state(tx_dir, marker, "ABORTED", error=error)
        except Exception as exc:  # noqa: BLE001 - result already has the error
            result.stages.append({"name": "marker", "status": "WARN",
                                  "detail": str(exc), "elapsed_s": 0.0})

    def _rollback_after_failure(self, tx_dir: str, marker: dict[str, Any],
                                stage_root: str) -> dict[str, Any]:
        detail: dict[str, Any] = {"ok": False, "detail": ""}
        try:
            self._set_state(tx_dir, marker, "ROLLING_BACK")
            runtime_exists = os.path.isdir(self.runtime_root)
            previous_exists = os.path.isdir(self.previous_root)
            failed_roots: list[str] = []
            if previous_exists:
                if runtime_exists:
                    failed = self._unique_path(
                        self.runtime_root + ".failed-" +
                        str(marker["transaction_id"]))
                    _rename(self.runtime_root, failed,
                            self.rename_retries, self.rename_delay)
                    failed_roots.append(failed)
                _rename(self.previous_root, self.runtime_root,
                        self.rename_retries, self.rename_delay)
                ok = self._verify_restored(tx_dir, marker, detail)
                self._dispose_stage(stage_root, marker)
            elif marker.get("activated") and runtime_exists:
                if marker.get("had_runtime_before"):
                    detail["detail"] = (
                        "previous runtime tree is gone; cannot roll back")
                    self._set_state(tx_dir, marker, "FAILED",
                                    error=detail["detail"])
                    return detail
                failed = self._unique_path(
                    self.runtime_root + ".failed-" +
                    str(marker["transaction_id"]))
                _rename(self.runtime_root, failed,
                        self.rename_retries, self.rename_delay)
                failed_roots.append(failed)
                ok = self._verify_restored(tx_dir, marker, detail)
            else:
                self._dispose_stage(stage_root, marker)
                ok = True
                detail["detail"] = "no activation happened; staged tree removed"
            for failed in failed_roots:
                if self.keep_failed:
                    detail.setdefault("kept", []).append(failed)
                else:
                    _rmtree(failed)
            detail["ok"] = bool(ok)
            self._set_state(tx_dir, marker,
                            "ROLLED_BACK" if ok else "FAILED",
                            error="" if ok else detail.get("detail", ""))
        except Exception as exc:  # noqa: BLE001
            detail["ok"] = False
            detail["detail"] = f"rollback failed: {type(exc).__name__}: {exc}"
        return detail

    def _verify_restored(self, tx_dir: str, marker: Mapping[str, Any],
                         detail: dict[str, Any]) -> bool:
        before_path = os.path.join(tx_dir, "manifest_before.json")
        if not marker.get("had_runtime_before"):
            exists = os.path.exists(self.runtime_root)
            detail["detail"] = ("no previous runtime existed; active tree "
                                + ("still present" if exists else "removed"))
            return not exists
        if not os.path.isfile(before_path):
            detail["detail"] = "previous manifest is missing; cannot verify restore"
            return False
        manifest = RuntimeManifest.load(before_path)
        verification = verify_manifest(self.runtime_root, manifest)
        detail["verification"] = verification.to_dict()
        detail["detail"] = ("previous runtime restored and verified"
                            if verification.ok else
                            "previous runtime restore failed verification: "
                            + verification.summary())
        return verification.ok

    def _cleanup_previous(self) -> str:
        if not os.path.isdir(self.previous_root):
            return ""
        try:
            _rmtree(self.previous_root)
        except Exception as exc:  # noqa: BLE001
            return f"previous tree kept for recovery: {exc}"
        return ""

    @staticmethod
    def _unique_path(base: str) -> str:
        if not os.path.exists(base):
            return base
        index = 1
        while os.path.exists(f"{base}-{index}"):
            index += 1
        return f"{base}-{index}"

    def _dispose_stage(self, stage_root: str,
                       marker: Mapping[str, Any]) -> None:
        """Discard a staged tree after a failed transaction.

        If the original candidate path is now missing, the staged tree is
        renamed back instead of deleted -- this also covers a crash between
        the staging rename and the marker update.
        """
        if not os.path.isdir(stage_root):
            return
        candidate = str(marker.get("candidate_source") or "")
        if candidate and not os.path.exists(candidate):
            _rename(stage_root, candidate,
                    self.rename_retries, self.rename_delay)
        else:
            _rmtree(stage_root)

    # -- recovery ----------------------------------------------------------
    def recover(self) -> RuntimeRecoveryResult:
        """Finish or roll back interrupted transactions.  Idempotent."""
        result = RuntimeRecoveryResult()
        if not os.path.isdir(self.transactions_dir):
            return result
        for name in sorted(os.listdir(self.transactions_dir)):
            tx_dir = os.path.join(self.transactions_dir, name)
            if not os.path.isdir(tx_dir):
                continue
            marker_path = self._marker_path(tx_dir)
            if not os.path.isfile(marker_path):
                result.warnings.append(
                    f"transaction directory without marker: {tx_dir}")
                continue
            try:
                marker = _read_json(marker_path)
            except (OSError, ValueError) as exc:
                result.warnings.append(
                    f"unreadable marker {marker_path}: {exc}")
                continue
            result.checked += 1
            state = str(marker.get("state") or "")
            if state in _TERMINAL_STATES:
                continue
            if state == "FAILED":
                result.warnings.append(
                    f"transaction {name} is FAILED and needs manual attention")
                continue
            try:
                self._validate_marker_paths(marker)
            except RuntimeUpdateError as exc:
                result.warnings.append(f"transaction {name}: {exc}")
                continue
            action = {"transaction_id": name, "state_before": state,
                      "action": "", "state_after": "", "ok": False,
                      "detail": ""}
            try:
                if state == "COMMITTED":
                    self._recover_committed(tx_dir, marker, action)
                elif state in _PRE_ACTIVATION_STATES:
                    self._recover_aborted(tx_dir, marker, action)
                else:  # PREPARED / ACTIVATED / COMMITTING / ROLLING_BACK
                    self._recover_rollback(tx_dir, marker, action)
            except Exception as exc:  # noqa: BLE001
                action["ok"] = False
                action["detail"] = f"{type(exc).__name__}: {exc}"
                try:
                    self._set_state(tx_dir, marker, "FAILED",
                                    error=action["detail"])
                except Exception:  # noqa: BLE001
                    pass
            result.actions.append(action)
        return result

    def _validate_marker_paths(self, marker: Mapping[str, Any]) -> None:
        def _norm(value: Any) -> str:
            return os.path.normcase(os.path.abspath(str(value or "")))

        if _norm(marker.get("runtime_root")) != _norm(self.runtime_root):
            raise RuntimeUpdateError("marker runtime_root does not match")
        if _norm(marker.get("previous_root")) != _norm(self.previous_root):
            raise RuntimeUpdateError("marker previous_root does not match")
        stage = _norm(marker.get("stage_root"))
        expected = _norm(self.runtime_root + ".staged-")
        if stage and not stage.startswith(expected):
            raise RuntimeUpdateError("marker stage_root is outside the runtime")

    def _recover_aborted(self, tx_dir: str, marker: dict[str, Any],
                         action: dict[str, Any]) -> None:
        stage = str(marker.get("stage_root") or "")
        self._dispose_stage(stage, marker)
        self._set_state(tx_dir, marker, "ABORTED",
                        error="recovered: transaction never activated")
        action.update(action="removed staged tree", state_after="ABORTED",
                      ok=True, detail="runtime root untouched")

    def _failed_dirs(self, txid: str) -> list[str]:
        parent = os.path.dirname(self.runtime_root)
        prefix = os.path.basename(self.runtime_root) + ".failed-" + txid
        try:
            names = os.listdir(parent)
        except OSError:
            return []
        return sorted(os.path.join(parent, name) for name in names
                      if name == prefix or name.startswith(prefix + "-"))

    def _recover_committed(self, tx_dir: str, marker: dict[str, Any],
                           action: dict[str, Any]) -> None:
        if not os.path.isdir(self.runtime_root):
            if os.path.isdir(self.previous_root):
                _rename(self.previous_root, self.runtime_root,
                        self.rename_retries, self.rename_delay)
                self._set_state(tx_dir, marker, "ROLLED_BACK",
                                error="recovered: committed marker but active "
                                      "tree was missing; previous restored")
                action.update(action="restored previous tree",
                              state_after="ROLLED_BACK", ok=True,
                              detail="active tree was missing")
                return
            self._set_state(tx_dir, marker, "FAILED",
                            error="recovered: no active and no previous tree")
            action.update(action="none", state_after="FAILED", ok=False,
                          detail="no active and no previous tree")
            return
        after_path = os.path.join(tx_dir, "manifest_after.json")
        if os.path.isfile(after_path):
            verification = verify_manifest(self.runtime_root,
                                           RuntimeManifest.load(after_path))
            if not verification.ok:
                self._set_state(
                    tx_dir, marker, "FAILED",
                    error="recovered: committed tree does not verify: "
                          + verification.summary())
                action.update(action="none", state_after="FAILED", ok=False,
                              detail=verification.summary())
                return
        cleanup_error = self._cleanup_previous()
        if cleanup_error:
            action.update(action="commit verified; cleanup deferred",
                          state_after="COMMITTED", ok=True,
                          detail=cleanup_error)
            return
        self._set_state(tx_dir, marker, "CLEANED")
        action.update(action="finalized committed transaction",
                      state_after="CLEANED", ok=True,
                      detail="previous tree removed")

    def _recover_rollback(self, tx_dir: str, marker: dict[str, Any],
                          action: dict[str, Any]) -> None:
        self._set_state(tx_dir, marker, "ROLLING_BACK")
        runtime_exists = os.path.isdir(self.runtime_root)
        previous_exists = os.path.isdir(self.previous_root)
        txid = str(marker.get("transaction_id") or "recover")
        failed_roots: list[str] = []
        # Crash after the old tree was renamed back but before the marker was
        # updated: the restore already happened, only the marker is stale.
        if (not previous_exists and runtime_exists
                and marker.get("activated")
                and marker.get("had_runtime_before")):
            detail: dict[str, Any] = {}
            if self._verify_restored(tx_dir, marker, detail):
                for failed in self._failed_dirs(txid):
                    _rmtree(failed)
                self._set_state(tx_dir, marker, "ROLLED_BACK")
                action.update(action="finalized completed rollback",
                              state_after="ROLLED_BACK", ok=True,
                              detail=str(detail.get("detail") or ""))
                return
        if previous_exists:
            if runtime_exists:
                failed = self._unique_path(
                    self.runtime_root + ".failed-" + txid)
                _rename(self.runtime_root, failed,
                        self.rename_retries, self.rename_delay)
                failed_roots.append(failed)
            _rename(self.previous_root, self.runtime_root,
                    self.rename_retries, self.rename_delay)
            detail = {}
            ok = self._verify_restored(tx_dir, marker, detail)
        elif marker.get("activated") and runtime_exists:
            if marker.get("had_runtime_before"):
                self._set_state(tx_dir, marker, "FAILED",
                                error="recovered: previous tree is gone")
                action.update(action="none", state_after="FAILED", ok=False,
                              detail="previous runtime tree is gone")
                return
            failed = self._unique_path(
                self.runtime_root + ".failed-" + txid)
            _rename(self.runtime_root, failed,
                    self.rename_retries, self.rename_delay)
            failed_roots.append(failed)
            detail = {}
            ok = self._verify_restored(tx_dir, marker, detail)
        else:
            stage = str(marker.get("stage_root") or "")
            self._dispose_stage(stage, marker)
            ok, detail = True, {"detail": "nothing was activated"}
        for failed in failed_roots:
            try:
                _rmtree(failed)
            except Exception as exc:  # noqa: BLE001
                detail.setdefault("cleanup", str(exc))
        self._set_state(tx_dir, marker,
                        "ROLLED_BACK" if ok else "FAILED",
                        error="" if ok else detail.get("detail", ""))
        action.update(action="rolled back interrupted transaction",
                      state_after="ROLLED_BACK" if ok else "FAILED",
                      ok=bool(ok), detail=str(detail.get("detail") or ""))


# ---------------------------------------------------------------------------
# Orchestrator-facing adapter
# ---------------------------------------------------------------------------
class RuntimeComponentAdapter:
    """Thin adapter exposing Engine Runtime to ``UpdateOrchestrator``.

    Current orchestrator wiring (not changed in this commit)::

        adapter = RuntimeComponentAdapter(RuntimeUpdater(engine_root))
        adapter.recover()                      # at application start
        adapter.identify(revision="engine-...")
        adapter.verify(manifest)               # before update
        result = adapter.apply(candidate_root, candidate_manifest,
                               compatibility_hook=...,
                               health_checks=...,
                               integration_hook=...)

    ``apply`` returns :class:`RuntimeUpdateResult` as a dict, so it can be
    embedded into an ``UpdateTransaction``.  ``health_checks`` is a list of
    callables receiving a context dict; the built-in default runs
    :func:`health_check_imports` (and :func:`health_check_ipc` when an IPC ping
    is configured at construction).  ``compatibility_hook`` and
    ``integration_hook`` are the same hook shapes the orchestrator already
    understands (``bool``/``dict``/``tuple``/``str``).
    """

    component_id = COMPONENT_ID

    def __init__(self, updater: RuntimeUpdater) -> None:
        self.updater = updater

    def identify(self, revision: str = "", allowed_exceptions: Any = None,
                 ) -> RuntimeManifest:
        return self.updater.identify(revision=revision,
                                     allowed_exceptions=allowed_exceptions)

    def verify(self, manifest: RuntimeManifest | None = None,
               allow_extra: bool = False) -> ManifestVerification:
        return self.updater.verify(manifest, allow_extra=allow_extra)

    def apply(self, candidate_root: str,
              candidate_manifest: RuntimeManifest | Mapping[str, Any],
              **kwargs: Any) -> dict[str, Any]:
        return self.updater.apply(candidate_root, candidate_manifest,
                                  **kwargs).to_dict()

    def recover(self) -> dict[str, Any]:
        return self.updater.recover().to_dict()


# ---------------------------------------------------------------------------
# Hook normalization
# ---------------------------------------------------------------------------
def _hook_ok(value: Any) -> bool:
    if isinstance(value, RuntimeHealth):
        return value.status in ("PASS", "WARN", "NOT_APPLICABLE")
    if isinstance(value, ManifestVerification):
        return value.ok
    if isinstance(value, tuple):
        value = value[0] if value else False
    if isinstance(value, Mapping):
        if "ok" in value:
            return bool(value["ok"])
        if "status" in value:
            return str(value["status"]).upper() in (
                "PASS", "OK", "SUCCESS", "TRUE")
        return False
    if isinstance(value, str):
        return value.upper() in ("PASS", "OK", "SUCCESS", "TRUE")
    return bool(value)


def _hook_detail(value: Any) -> str:
    if isinstance(value, RuntimeHealth):
        return value.detail
    if isinstance(value, tuple) and len(value) > 1:
        return str(value[1])
    if isinstance(value, Mapping):
        return str(value.get("detail") or value.get("error") or "")
    if isinstance(value, str):
        return value
    return ""


def _normalize_health(value: Any) -> RuntimeHealth:
    if isinstance(value, RuntimeHealth):
        return value
    if isinstance(value, Mapping):
        return RuntimeHealth(
            status=str(value.get("status") or "INCONCLUSIVE").upper(),
            detail=str(value.get("detail") or ""),
            metrics=dict(value.get("metrics") or {}),
            elapsed_s=float(value.get("elapsed_s") or 0.0),
        )
    if isinstance(value, tuple):
        status = str(value[0]).upper() if value else "INCONCLUSIVE"
        detail = str(value[1]) if len(value) > 1 else ""
        metrics = dict(value[2]) if len(value) > 2 and isinstance(
            value[2], Mapping) else {}
        return RuntimeHealth(status=status, detail=detail, metrics=metrics)
    if isinstance(value, bool):
        return RuntimeHealth("PASS" if value else "FAIL")
    if isinstance(value, str):
        return RuntimeHealth(value.upper())
    return RuntimeHealth("INCONCLUSIVE",
                         f"unsupported health result: {type(value).__name__}")
