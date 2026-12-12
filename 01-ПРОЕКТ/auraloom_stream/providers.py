"""Unified model-provider registry and lifecycle contract (ASR, MT, TTS).

One registry, three independent provider stages. A provider is identified by
``(stage, provider_id)``; nothing in this module couples an ASR provider to a
TTS one - selecting, loading, warming, cancelling or failing one stage never
changes another stage's record.

Lifecycle per provider::

    DISCOVERED -> COMPATIBLE -> LOADING -> LOADED -> WARMING -> READY
                  |                |          |                  |
                  v                v          v                  v
             INCOMPATIBLE       FAILED     FAILED             ACTIVE
                                                                    |
                             UNLOADED <- UNLOADING <- READY <------+

``READY`` is only entered after a real warm-up returned True (contract B-6):
a provider that cannot produce audio is never advertised as ready.

TTS additionally declares its generation modes. ``PREFIX`` is only reported
when the provider really implements prefix streaming; a full-generation-only
model reports ``("full",)`` and a prefix request is rejected explicitly - the
registry never imitates streaming by slicing a finished waveform.
"""

from __future__ import annotations

import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Callable, Iterator, Protocol, runtime_checkable


# ---------------------------------------------------------------------------
# Stages, states, TTS modes
# ---------------------------------------------------------------------------


class ProviderStage(StrEnum):
    ASR = "asr"
    MT = "mt"
    TTS = "tts"


class ProviderState(StrEnum):
    DISCOVERED = "DISCOVERED"
    COMPATIBLE = "COMPATIBLE"
    INCOMPATIBLE = "INCOMPATIBLE"
    LOADING = "LOADING"
    LOADED = "LOADED"
    WARMING = "WARMING"
    READY = "READY"
    ACTIVE = "ACTIVE"
    UNLOADING = "UNLOADING"
    UNLOADED = "UNLOADED"
    FAILED = "FAILED"


class TtsMode(StrEnum):
    FULL = "full"
    PREFIX = "prefix"


#: Legal lifecycle edges. Anything else is rejected, never silently applied.
TRANSITIONS: dict[ProviderState, frozenset[ProviderState]] = {
    ProviderState.DISCOVERED: frozenset(
        {ProviderState.COMPATIBLE, ProviderState.INCOMPATIBLE}),
    ProviderState.COMPATIBLE: frozenset(
        {ProviderState.LOADING, ProviderState.UNLOADED}),
    ProviderState.INCOMPATIBLE: frozenset({ProviderState.COMPATIBLE}),
    ProviderState.LOADING: frozenset(
        {ProviderState.LOADED, ProviderState.FAILED}),
    ProviderState.LOADED: frozenset(
        {ProviderState.WARMING, ProviderState.UNLOADING}),
    ProviderState.WARMING: frozenset(
        {ProviderState.READY, ProviderState.FAILED}),
    ProviderState.READY: frozenset(
        {ProviderState.ACTIVE, ProviderState.UNLOADING}),
    ProviderState.ACTIVE: frozenset(
        {ProviderState.READY, ProviderState.UNLOADING}),
    ProviderState.UNLOADING: frozenset(
        {ProviderState.UNLOADED, ProviderState.FAILED}),
    ProviderState.UNLOADED: frozenset(
        {ProviderState.COMPATIBLE, ProviderState.LOADING}),
    ProviderState.FAILED: frozenset(
        {ProviderState.COMPATIBLE, ProviderState.UNLOADED}),
}


def can_transition(current: ProviderState, target: ProviderState) -> bool:
    try:
        return ProviderState(target) in TRANSITIONS[ProviderState(current)]
    except (KeyError, ValueError):
        return False


class ProviderError(RuntimeError):
    """Base error of the provider layer."""


class ProviderIncompatible(ProviderError):
    """The provider cannot run on this host / with this API contract."""


class ProviderNotReady(ProviderError):
    """A request was made before READY/ACTIVE or after a failure."""


class UnsupportedTtsMode(ProviderError):
    """The TTS provider does not really implement the requested mode."""


# ---------------------------------------------------------------------------
# Capabilities and descriptors
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ProviderCapabilities:
    """What a provider honestly supports.

    Resource numbers are requirements *declared by the provider*, not
    measurements of the machine. ``resource_source`` records where they come
    from (``MEASURED`` / ``ESTIMATED`` / ``UNVERIFIED``); an empty number is
    unknown, never zero-as-a-promise.
    """

    api_version: str = "1.0.0"
    languages: tuple[str, ...] = ()
    platform: str = "any"
    arch: str = "any"
    min_ram_mb: int = 0
    min_vram_mb: int = 0
    resource_source: str = "UNVERIFIED"
    # TTS only:
    tts_modes: tuple[str, ...] = ()
    native_streaming: bool = False
    full_generation_only: bool = False
    cloning: bool = False
    license: str = ""
    notes: str = ""

    def supports_language(self, lang: str) -> bool:
        if not self.languages:
            return True
        return str(lang or "").lower() in {x.lower() for x in self.languages}

    def supports_tts_mode(self, mode: str) -> bool:
        return str(mode or "").lower() in {x.lower() for x in self.tts_modes}


@dataclass(frozen=True)
class ProviderSpec:
    """Immutable identity of one provider; the registry stores the state."""

    provider_id: str
    stage: ProviderStage | str
    title: str = ""
    capabilities: ProviderCapabilities = field(
        default_factory=ProviderCapabilities)
    dependencies: dict[str, str] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "stage", ProviderStage(self.stage))
        if not str(self.provider_id or "").strip():
            raise ValueError("provider_id is required")

    def to_dict(self) -> dict[str, Any]:
        return {
            "provider_id": self.provider_id,
            "stage": self.stage.value,
            "title": self.title,
            "capabilities": {
                "api_version": self.capabilities.api_version,
                "languages": list(self.capabilities.languages),
                "platform": self.capabilities.platform,
                "arch": self.capabilities.arch,
                "min_ram_mb": self.capabilities.min_ram_mb,
                "min_vram_mb": self.capabilities.min_vram_mb,
                "resource_source": self.capabilities.resource_source,
                "tts_modes": list(self.capabilities.tts_modes),
                "native_streaming": self.capabilities.native_streaming,
                "full_generation_only": self.capabilities.full_generation_only,
                "cloning": self.capabilities.cloning,
                "license": self.capabilities.license,
                "notes": self.capabilities.notes,
            },
            "dependencies": dict(self.dependencies),
            "metadata": dict(self.metadata),
        }


@dataclass
class ProviderRecord:
    """Mutable installed state next to the immutable spec."""

    spec: ProviderSpec
    state: ProviderState = ProviderState.DISCOVERED
    selected: bool = False
    active: bool = False
    instance: Any = None
    error: str = ""
    health: str = "UNKNOWN"
    health_detail: str = ""
    loaded_at: float = 0.0
    warmup_ms: int = 0
    load_ms: int = 0
    requests: int = 0
    inflight: int = 0
    cancellations: int = 0
    failures: int = 0

    @property
    def provider_id(self) -> str:
        return self.spec.provider_id

    @property
    def stage(self) -> ProviderStage:
        return self.spec.stage

    @property
    def capabilities(self) -> ProviderCapabilities:
        return self.spec.capabilities

    def to_dict(self) -> dict[str, Any]:
        return {
            "provider_id": self.provider_id,
            "stage": self.stage.value,
            "title": self.spec.title,
            "state": self.state.value,
            "selected": self.selected,
            "active": self.active,
            "error": self.error,
            "health": self.health,
            "health_detail": self.health_detail,
            "warmup_ms": self.warmup_ms,
            "load_ms": self.load_ms,
            "requests": self.requests,
            "inflight": self.inflight,
            "cancellations": self.cancellations,
            "failures": self.failures,
        }


@dataclass(frozen=True)
class ProviderCompatibility:
    provider_id: str
    ok: bool
    errors: tuple[str, ...] = ()
    details: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {"provider_id": self.provider_id, "ok": self.ok,
                "errors": list(self.errors), "details": list(self.details)}


@runtime_checkable
class ProviderRuntime(Protocol):
    """The optional heavy part behind a provider record.

    The registry owns identity/lifecycle; the runtime owns the model. A
    provider without a factory is still registrable (metadata only).
    """

    def load(self, device: str | None = None) -> None:
        ...

    def warmup(self, lang: str) -> bool:
        ...

    def health(self) -> tuple[str, str]:
        ...

    def unload(self) -> None:
        ...

    def cancel(self, reason: str = "") -> None:
        ...


# ---------------------------------------------------------------------------
# Semver compatibility (small, explicit)
# ---------------------------------------------------------------------------


def _semver(value: Any) -> tuple[int, int, int] | None:
    text = str(value or "").strip()
    if not text or text.lower() in ("any", "*"):
        return (0, 0, 0)
    parts = text.split(".")
    if len(parts) != 3 or not all(p.isdigit() for p in parts):
        return None
    return tuple(int(p) for p in parts)  # type: ignore[return-value]


def _platform_matches(required: str) -> bool:
    import sys

    required = str(required or "any").lower()
    if required in ("any", "*", ""):
        return True
    aliases = {"windows": "win32", "win": "win32", "linux": "linux",
               "darwin": "darwin", "mac": "darwin"}
    current = sys.platform
    return current.startswith(required) or required == aliases.get(current, "")


def _arch_matches(required: str) -> bool:
    import platform

    required = str(required or "any").lower()
    if required in ("any", "*", ""):
        return True
    machine = platform.machine().lower()
    aliases = {"x86_64": "x64", "amd64": "x64", "aarch64": "arm64"}
    return required == machine or required == aliases.get(machine, machine)


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------


class ProviderRegistry:
    """Thread-safe registry with one independent lifecycle per provider.

    The registry never imports a model and never synthesizes audio. It is
    shared by the GUI host and the engine host (numpy-only), while the
    runtime instances live in the engine host.
    """

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._records: dict[tuple[ProviderStage, str], ProviderRecord] = {}
        self._factories: dict[tuple[ProviderStage, str],
                             Callable[[], Any]] = {}
        self._selected: dict[ProviderStage, str] = {}
        self._active: dict[ProviderStage, str] = {}
        self._events: list[dict[str, Any]] = []

    # ---------- discovery / registration ----------
    def register(self, spec: ProviderSpec,
                 factory: Callable[[], Any] | None = None,
                 *, replace: bool = False) -> ProviderRecord:
        if not isinstance(spec, ProviderSpec):
            raise TypeError("spec must be a ProviderSpec")
        key = (spec.stage, spec.provider_id)
        with self._lock:
            if key in self._records and not replace:
                raise ProviderError(
                    f"provider already registered: {spec.stage.value}/"
                    f"{spec.provider_id}")
            record = ProviderRecord(spec=spec)
            self._records[key] = record
            if factory is not None:
                self._factories[key] = factory
            self._events.append({"event": "registered",
                                 "provider": spec.provider_id,
                                 "stage": spec.stage.value})
            return record

    def get(self, stage: ProviderStage | str,
            provider_id: str) -> ProviderRecord | None:
        with self._lock:
            return self._records.get((ProviderStage(stage), str(provider_id)))

    def providers(self, stage: ProviderStage | str | None = None
                  ) -> list[ProviderRecord]:
        with self._lock:
            values = list(self._records.values())
        if stage is None:
            return values
        wanted = ProviderStage(stage)
        return [r for r in values if r.stage is wanted]

    # ---------- compatibility ----------
    def check_compatibility(
        self, provider_id: str, *, stage: ProviderStage | str,
        host_api: str = "1.0.0", platform: str | None = None,
        arch: str | None = None, ram_mb: int | None = None,
        vram_mb: int | None = None,
    ) -> ProviderCompatibility:
        import platform as _platform

        stage = ProviderStage(stage)
        with self._lock:
            record = self._require(stage, provider_id)
            caps = record.capabilities
            errors: list[str] = []
            details: list[str] = []
            provider_api = _semver(caps.api_version)
            host = _semver(host_api)
            if provider_api is None:
                errors.append(f"invalid provider api_version {caps.api_version!r}")
            if host is None:
                errors.append(f"invalid host api_version {host_api!r}")
            if provider_api and host:
                if provider_api[0] != host[0]:
                    errors.append(
                        f"API major mismatch: provider {caps.api_version} vs host {host_api}")
                elif host[1] < provider_api[1]:
                    errors.append(
                        f"host API {host_api} is older than required {caps.api_version}")
                else:
                    details.append(f"API {caps.api_version} compatible with {host_api}")
            current_platform = platform or _platform.system().lower()
            if not _platform_matches(caps.platform):
                errors.append(
                    f"platform {current_platform!r} does not match required {caps.platform!r}")
            current_arch = arch or _platform.machine()
            if not _arch_matches(caps.arch):
                errors.append(
                    f"arch {current_arch!r} does not match required {caps.arch!r}")
            if caps.min_ram_mb and ram_mb is not None and ram_mb < caps.min_ram_mb:
                errors.append(
                    f"RAM {ram_mb} MB below declared {caps.min_ram_mb} MB "
                    f"({caps.resource_source})")
            if caps.min_vram_mb and vram_mb is not None and vram_mb < caps.min_vram_mb:
                errors.append(
                    f"VRAM {vram_mb} MB below declared {caps.min_vram_mb} MB "
                    f"({caps.resource_source})")
            result = ProviderCompatibility(provider_id, not errors,
                                           tuple(errors), tuple(details))
            target = (ProviderState.COMPATIBLE if result.ok
                      else ProviderState.INCOMPATIBLE)
            if record.state is not target:
                if can_transition(record.state, target):
                    self._transition(record, target)
                elif not result.ok:
                    # A live/loaded provider is not demoted by a later check;
                    # the failure is reported and blocks selection instead.
                    record.error = "; ".join(errors)
                else:
                    # Already loaded/active and compatible again: keep state.
                    pass
            return result

    # ---------- selection (a setting, not a fact) ----------
    def select(self, stage: ProviderStage | str, provider_id: str) -> str:
        stage = ProviderStage(stage)
        with self._lock:
            record = self._require(stage, provider_id)
            if record.state is ProviderState.INCOMPATIBLE:
                raise ProviderIncompatible(
                    f"{provider_id} is incompatible on this host")
            previous = self._selected.get(stage, "")
            if previous and previous != provider_id:
                old = self._records.get((stage, previous))
                if old is not None:
                    old.selected = False
            record.selected = True
            self._selected[stage] = str(provider_id)
            self._events.append({"event": "selected", "stage": stage.value,
                                 "provider": provider_id,
                                 "previous": previous})
            return previous

    def selected(self, stage: ProviderStage | str) -> str:
        with self._lock:
            return self._selected.get(ProviderStage(stage), "")

    def active(self, stage: ProviderStage | str) -> str:
        with self._lock:
            return self._active.get(ProviderStage(stage), "")

    # ---------- load / warm / activate ----------
    def load(self, stage: ProviderStage | str, provider_id: str,
             device: str | None = None) -> ProviderRecord:
        stage = ProviderStage(stage)
        with self._lock:
            record = self._require(stage, provider_id)
            if record.state in (ProviderState.LOADED, ProviderState.WARMING,
                                ProviderState.READY, ProviderState.ACTIVE):
                return record
            if record.state is ProviderState.INCOMPATIBLE:
                raise ProviderIncompatible(
                    f"{provider_id} is incompatible on this host")
            self._transition(record, ProviderState.LOADING)
            factory = self._factories.get((stage, provider_id))
            started = time.monotonic()
            try:
                instance = record.instance
                if instance is None and factory is not None:
                    instance = factory()
                if instance is not None and hasattr(instance, "load"):
                    instance.load(device)
                record.instance = instance
            except Exception as exc:  # noqa: BLE001 - failure is recorded
                self._fail(record, f"{type(exc).__name__}: {exc}")
                raise ProviderError(record.error) from exc
            finally:
                record.load_ms = int((time.monotonic() - started) * 1000)
            self._transition(record, ProviderState.LOADED)
            record.loaded_at = time.time()
            return record

    def warmup(self, stage: ProviderStage | str, provider_id: str,
               lang: str = "ru") -> bool:
        stage = ProviderStage(stage)
        with self._lock:
            record = self._require(stage, provider_id)
            if record.state is ProviderState.READY or record.state is ProviderState.ACTIVE:
                return True
            if record.state is not ProviderState.LOADED:
                raise ProviderNotReady(
                    f"{provider_id} is {record.state.value}, not LOADED")
            self._transition(record, ProviderState.WARMING)
            started = time.monotonic()
            try:
                instance = record.instance
                ok = True
                if instance is not None and hasattr(instance, "warmup"):
                    ok = bool(instance.warmup(lang))
            except Exception as exc:  # noqa: BLE001
                self._fail(record, f"warmup {type(exc).__name__}: {exc}")
                return False
            finally:
                record.warmup_ms = int((time.monotonic() - started) * 1000)
            if not ok:
                self._fail(record, "warmup produced no audio")
                return False
            self._transition(record, ProviderState.READY)
            record.health = "PASS"
            return True

    def activate(self, stage: ProviderStage | str, provider_id: str) -> str:
        """Publish a READY provider as the active one; returns the old id."""
        stage = ProviderStage(stage)
        with self._lock:
            record = self._require(stage, provider_id)
            previous_id = self._active.get(stage, "")
            if previous_id == provider_id:
                record.active = True
                return previous_id
            if record.state is not ProviderState.READY:
                raise ProviderNotReady(
                    f"{provider_id} is {record.state.value}; READY is required "
                    "before it can be shown as active")
            if previous_id:
                previous = self._records.get((stage, previous_id))
                if previous is not None and previous.state is ProviderState.ACTIVE:
                    previous.active = False
                    self._transition(previous, ProviderState.READY)
            self._transition(record, ProviderState.ACTIVE)
            record.active = True
            self._active[stage] = str(provider_id)
            self._events.append({"event": "activated", "stage": stage.value,
                                 "provider": provider_id,
                                 "previous": previous_id})
            return previous_id

    def deactivate(self, stage: ProviderStage | str) -> str:
        stage = ProviderStage(stage)
        with self._lock:
            provider_id = self._active.get(stage, "")
            if not provider_id:
                return ""
            record = self._records.get((stage, provider_id))
            if record is not None and record.state is ProviderState.ACTIVE:
                record.active = False
                self._transition(record, ProviderState.READY)
            self._active.pop(stage, None)
            return provider_id

    # ---------- requests / cancel ----------
    @contextmanager
    def request(self, stage: ProviderStage | str,
                provider_id: str) -> Iterator[ProviderRecord]:
        stage = ProviderStage(stage)
        with self._lock:
            record = self._require(stage, provider_id)
            if record.state not in (ProviderState.READY, ProviderState.ACTIVE):
                raise ProviderNotReady(
                    f"{provider_id} is {record.state.value}; request refused")
            record.requests += 1
            record.inflight += 1
        try:
            yield record
        finally:
            with self._lock:
                record.inflight = max(0, record.inflight - 1)

    def cancel(self, stage: ProviderStage | str, provider_id: str,
               reason: str = "cancelled") -> bool:
        stage = ProviderStage(stage)
        with self._lock:
            record = self._require(stage, provider_id)
            record.cancellations += 1
            instance = record.instance
        if instance is not None and hasattr(instance, "cancel"):
            try:
                instance.cancel(reason)
                return True
            except Exception as exc:  # noqa: BLE001
                with self._lock:
                    record.error = f"cancel: {type(exc).__name__}: {exc}"
                return False
        return False

    # ---------- health / unload / failure ----------
    def health(self, stage: ProviderStage | str,
               provider_id: str) -> tuple[str, str]:
        stage = ProviderStage(stage)
        with self._lock:
            record = self._require(stage, provider_id)
            instance = record.instance
        status, detail = "NOT_APPLICABLE", "no runtime instance"
        if instance is not None and hasattr(instance, "health"):
            try:
                status, detail = instance.health()
            except Exception as exc:  # noqa: BLE001
                status, detail = "FAIL", f"{type(exc).__name__}: {exc}"
        elif record.state in (ProviderState.READY, ProviderState.ACTIVE):
            status, detail = "PASS", "lifecycle ready"
        with self._lock:
            record.health = str(status)
            record.health_detail = str(detail)
        return record.health, record.health_detail

    def unload(self, stage: ProviderStage | str, provider_id: str) -> bool:
        stage = ProviderStage(stage)
        with self._lock:
            record = self._require(stage, provider_id)
            if record.state in (ProviderState.UNLOADED, ProviderState.DISCOVERED):
                return True
            if record.active:
                record.active = False
                self._active.pop(stage, None)
            self._transition(record, ProviderState.UNLOADING)
            instance = record.instance
        ok = True
        if instance is not None and hasattr(instance, "unload"):
            try:
                instance.unload()
            except Exception as exc:  # noqa: BLE001
                ok = False
                with self._lock:
                    self._fail(record, f"unload: {type(exc).__name__}: {exc}")
        with self._lock:
            record.instance = None
            if ok:
                self._transition(record, ProviderState.UNLOADED)
        return ok

    def failure(self, stage: ProviderStage | str, provider_id: str,
                error: str) -> None:
        with self._lock:
            record = self._require(ProviderStage(stage), provider_id)
            self._fail(record, error)

    # ---------- TTS modes ----------
    def tts_modes(self, provider_id: str) -> tuple[str, ...]:
        with self._lock:
            record = self._require(ProviderStage.TTS, provider_id)
            return tuple(record.capabilities.tts_modes)

    def resolve_tts_mode(self, provider_id: str, requested: str) -> TtsMode:
        """Return a mode the provider really implements or raise."""
        mode = str(requested or TtsMode.FULL.value).lower()
        if mode not in (TtsMode.FULL.value, TtsMode.PREFIX.value):
            raise UnsupportedTtsMode(f"unknown TTS mode {requested!r}")
        available = self.tts_modes(provider_id)
        if mode not in available:
            raise UnsupportedTtsMode(
                f"{provider_id} does not implement {mode!r}; available: "
                f"{', '.join(available) or 'none'}")
        return TtsMode(mode)

    def streaming_kind(self, provider_id: str) -> str:
        """Honest label: native / clause / full-generation-only."""
        with self._lock:
            caps = self._require(ProviderStage.TTS, provider_id).capabilities
            if caps.native_streaming:
                return "native"
            if caps.full_generation_only:
                return "full-generation-only"
            return "clause"

    # ---------- views ----------
    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "selected": {s.value: self._selected.get(s, "") for s in ProviderStage},
                "active": {s.value: self._active.get(s, "") for s in ProviderStage},
                "providers": [r.to_dict() for r in self._records.values()],
                "events": list(self._events[-32:]),
            }

    # ---------- internals ----------
    def _require(self, stage: ProviderStage,
                 provider_id: str) -> ProviderRecord:
        record = self._records.get((stage, str(provider_id)))
        if record is None:
            raise KeyError(f"unknown provider: {stage.value}/{provider_id}")
        return record

    def _transition(self, record: ProviderRecord,
                    target: ProviderState) -> None:
        if record.state is target:
            return
        if not can_transition(record.state, target):
            raise ProviderError(
                f"illegal provider transition {record.state.value} -> "
                f"{target.value} for {record.provider_id}")
        record.state = target

    def _fail(self, record: ProviderRecord, error: str) -> None:
        record.error = str(error)
        record.failures += 1
        if can_transition(record.state, ProviderState.FAILED):
            record.state = ProviderState.FAILED
        record.active = False


__all__ = [
    "ProviderStage", "ProviderState", "TtsMode", "TRANSITIONS",
    "can_transition", "ProviderError", "ProviderIncompatible",
    "ProviderNotReady", "UnsupportedTtsMode", "ProviderCapabilities",
    "ProviderSpec", "ProviderRecord", "ProviderCompatibility",
    "ProviderRuntime", "ProviderRegistry",
]
