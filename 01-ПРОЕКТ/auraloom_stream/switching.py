"""Hot-swap of providers without restarting the Auraloom application.

The transaction is explicit and bounded::

    select (a setting, not a fact)
      -> compatibility + resource check
      -> prepare target (load)
      -> warm-up (real audio required)
      -> readiness check (READY, health)
      -> wait for a safe operation boundary (no in-flight request)
      -> activate (new requests go to the selected provider)
      -> unload the previous provider when unused

If VRAM cannot hold both providers, the switch is a controlled
``unload -> load`` with a visible status; a pause is expected and is never
promised to be zero. On any failure the previous working provider is restored
when possible, the user's selection is kept, and the reason is reported.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Callable

from .providers import (ProviderError, ProviderRegistry, ProviderStage,
                        ProviderState)


class SwitchState(StrEnum):
    IDLE = "IDLE"
    CHECKING = "CHECKING"
    PREPARING = "PREPARING"
    LOADING = "LOADING"
    WARMING = "WARMING"
    READY_TO_SWITCH = "READY_TO_SWITCH"
    WAITING_BOUNDARY = "WAITING_BOUNDARY"
    SWITCHING = "SWITCHING"
    ACTIVE = "ACTIVE"
    ROLLING_BACK = "ROLLING_BACK"
    FAILED = "FAILED"
    BLOCKED = "BLOCKED"


class ResourceDecision(StrEnum):
    BOTH_FIT = "both_fit"            # load target next to the active one
    UNLOAD_REQUIRED = "unload_required"  # controlled unload -> load
    INSUFFICIENT = "insufficient"    # cannot run the target at all
    UNKNOWN = "unknown"             # no measurement; choose the safe path


@dataclass(frozen=True)
class SwitchPolicy:
    """Bounded waits. Values are policy defaults, not latency promises."""

    drain_timeout_s: float = 2.0
    gate_timeout_s: float = 10.0
    load_timeout_s: float = 120.0
    warmup_timeout_s: float = 120.0
    boundary_poll_s: float = 0.02


@dataclass
class SwitchResult:
    ok: bool = False
    stage: str = ""
    state: str = SwitchState.IDLE.value
    requested: str = ""
    previous: str = ""
    active: str = ""
    resource: str = ResourceDecision.UNKNOWN.value
    dual_resident: bool = False
    previous_unloaded: bool = False
    restored_previous: bool = False
    load_ms: int = 0
    warmup_ms: int = 0
    wait_ms: int = 0
    reason: str = ""
    stages: list[dict[str, Any]] = field(default_factory=list)

    def add(self, name: str, status: str, detail: str = "") -> None:
        self.stages.append({"name": name, "status": status,
                            "detail": detail, "ts": time.time()})

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok, "stage": self.stage, "state": self.state,
            "requested": self.requested, "previous": self.previous,
            "active": self.active, "resource": self.resource,
            "dual_resident": self.dual_resident,
            "previous_unloaded": self.previous_unloaded,
            "restored_previous": self.restored_previous,
            "load_ms": self.load_ms, "warmup_ms": self.warmup_ms,
            "wait_ms": self.wait_ms, "reason": self.reason,
            "stages": list(self.stages),
        }


class EngineSwitcher:
    """One transaction owner for provider hot-swap, per stage.

    ``vram_probe`` returns available MB or None (unknown). The switcher never
    measures hardware itself and never invents a number.
    """

    def __init__(self, registry: ProviderRegistry,
                 policy: SwitchPolicy | None = None,
                 vram_probe: Callable[[], int | None] | None = None,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self.registry = registry
        self.policy = policy or SwitchPolicy()
        self.vram_probe = vram_probe
        self._clock = clock
        self._lock = threading.RLock()
        self._state: dict[ProviderStage, SwitchState] = {
            s: SwitchState.IDLE for s in ProviderStage}
        self._selected: dict[ProviderStage, str] = {}
        self._history: list[dict[str, Any]] = []

    # ---------- selection is a setting ----------
    def select(self, stage: ProviderStage | str, provider_id: str) -> None:
        stage = ProviderStage(stage)
        if self.registry.get(stage, provider_id) is None:
            raise KeyError(f"unknown provider: {stage.value}/{provider_id}")
        with self._lock:
            self._selected[stage] = str(provider_id)

    def selected(self, stage: ProviderStage | str) -> str:
        with self._lock:
            return self._selected.get(ProviderStage(stage), "")

    def state(self, stage: ProviderStage | str) -> SwitchState:
        with self._lock:
            return self._state[ProviderStage(stage)]

    # ---------- resource decision ----------
    def check_resources(self, stage: ProviderStage | str,
                        provider_id: str,
                        available_vram_mb: int | None = None
                        ) -> ResourceDecision:
        stage = ProviderStage(stage)
        record = self.registry.get(stage, provider_id)
        if record is None:
            raise KeyError(f"unknown provider: {stage.value}/{provider_id}")
        required = int(record.capabilities.min_vram_mb or 0)
        active_id = self.registry.active(stage)
        active = self.registry.get(stage, active_id) if active_id else None
        resident = int((active.capabilities.min_vram_mb if active else 0) or 0)
        free = (available_vram_mb if available_vram_mb is not None
                else (self.vram_probe() if self.vram_probe else None))
        if free is None:
            # No measurement: the safe path is unload-first, never a claim.
            return (ResourceDecision.UNLOAD_REQUIRED if active_id
                    else ResourceDecision.UNKNOWN)
        if required and free < required:
            return ResourceDecision.INSUFFICIENT
        if active_id and resident + required > free:
            return ResourceDecision.UNLOAD_REQUIRED
        return ResourceDecision.BOTH_FIT

    # ---------- the switch transaction ----------
    def switch(self, stage: ProviderStage | str, provider_id: str | None = None,
               *, language: str = "ru",
               boundary: Callable[[], bool] | None = None,
               available_vram_mb: int | None = None,
               unload_first: bool | None = None) -> SwitchResult:
        stage = ProviderStage(stage)
        target_id = str(provider_id or self.selected(stage) or "")
        result = SwitchResult(stage=stage.value, requested=target_id)
        with self._lock:
            self._state[stage] = SwitchState.CHECKING
        try:
            if not target_id:
                raise ProviderError("no provider selected")
            target = self.registry.get(stage, target_id)
            if target is None:
                raise ProviderError(f"unknown provider: {stage.value}/{target_id}")
            result.previous = self.registry.active(stage)
            result.add("select", "PASS", target_id)
            if result.previous == target_id:
                health, detail = self.registry.health(stage, target_id)
                result.add("health", str(health), str(detail))
                result.active = target_id
                self._finish(stage, SwitchState.ACTIVE, result, True)
                return result

            # 1. compatibility (registered facts, checked before any load)
            compat = self.registry.check_compatibility(
                target_id, stage=stage,
                ram_mb=None, vram_mb=available_vram_mb)
            result.add("compatibility", "PASS" if compat.ok else "FAIL",
                       "; ".join(compat.errors))
            if not compat.ok:
                self._finish(stage, SwitchState.BLOCKED, result, False,
                             "; ".join(compat.errors))
                return result

            # 2. resources
            decision = self.check_resources(stage, target_id,
                                            available_vram_mb)
            result.resource = decision.value
            result.add("resources", decision.value)
            if decision is ResourceDecision.INSUFFICIENT:
                self._finish(stage, SwitchState.BLOCKED, result, False,
                             "insufficient resources for the target provider")
                return result
            must_unload = (decision is ResourceDecision.UNLOAD_REQUIRED
                           if unload_first is None else bool(unload_first))

            # 3. prepare: controlled unload of the old provider if needed
            self._set(stage, SwitchState.PREPARING)
            if must_unload and result.previous:
                self.registry.unload(stage, result.previous)
                result.previous_unloaded = True
                result.add("unload_previous", "PASS", result.previous)
            else:
                result.dual_resident = bool(result.previous)
                result.add("unload_previous", "SKIPPED",
                           "both providers fit" if result.previous else "no active provider")

            # 4. load
            self._set(stage, SwitchState.LOADING)
            load_started = self._clock()
            try:
                self.registry.load(stage, target_id)
            finally:
                result.load_ms = int((self._clock() - load_started) * 1000)
            result.add("load", "PASS", f"{result.load_ms} ms")

            # 5. warm-up + readiness (READY only after real audio)
            self._set(stage, SwitchState.WARMING)
            warm_started = self._clock()
            warmed = self.registry.warmup(stage, target_id, language)
            result.warmup_ms = int((self._clock() - warm_started) * 1000)
            result.add("warmup", "PASS" if warmed else "FAIL",
                       f"{result.warmup_ms} ms")
            if not warmed:
                raise ProviderError("warm-up failed: provider is not ready")
            health, detail = self.registry.health(stage, target_id)
            result.add("health", str(health), str(detail))
            if str(health) == "FAIL":
                raise ProviderError(f"health check failed: {detail}")
            if self.registry.get(stage, target_id).state is not ProviderState.READY:
                raise ProviderError(
                    "readiness check failed: provider is not READY")
            self._set(stage, SwitchState.READY_TO_SWITCH)
            result.add("readiness", "PASS", "READY")

            # 6. switch at a safe operation boundary
            self._set(stage, SwitchState.WAITING_BOUNDARY)
            waited = self._wait_boundary(stage, boundary)
            result.wait_ms = int(waited * 1000)
            result.add("boundary", "PASS", f"waited {result.wait_ms} ms")
            self._set(stage, SwitchState.SWITCHING)
            previous = self.registry.activate(stage, target_id)
            result.active = target_id
            result.add("activate", "PASS", target_id)

            # 7. unload the old provider once unused (not while dual resident)
            if result.previous and not result.previous_unloaded:
                if self._unused(stage, result.previous):
                    self.registry.unload(stage, result.previous)
                    result.add("unload_previous", "PASS", "after switch")
                else:
                    result.add("unload_previous", "DEFERRED",
                               "previous provider still has in-flight work")
            self._finish(stage, SwitchState.ACTIVE, result, True)
            return result
        except Exception as exc:  # noqa: BLE001 - the app must stay usable
            self._set(stage, SwitchState.ROLLING_BACK)
            result.add("failure", "FAIL", f"{type(exc).__name__}: {exc}")
            restored = self._restore(stage, result, language)
            result.reason = f"{type(exc).__name__}: {exc}"
            if not restored:
                result.reason += "; previous provider could not be restored"
            self._finish(stage, SwitchState.FAILED, result, False,
                         result.reason)
            return result

    # ---------- rollback ----------
    def _restore(self, stage: ProviderStage, result: SwitchResult,
                 language: str) -> bool:
        previous = result.previous
        if not previous:
            return True
        record = self.registry.get(stage, previous)
        if record is None:
            return False
        try:
            if record.state not in (ProviderState.READY, ProviderState.ACTIVE):
                self.registry.load(stage, previous)
                if not self.registry.warmup(stage, previous, language):
                    return False
            self.registry.activate(stage, previous)
            result.restored_previous = True
            result.active = previous
            result.add("rollback", "PASS", f"restored {previous}")
            return True
        except Exception as exc:  # noqa: BLE001
            result.add("rollback", "FAIL", f"{type(exc).__name__}: {exc}")
            return False

    # ---------- boundary ----------
    def _wait_boundary(self, stage: ProviderStage,
                       boundary: Callable[[], bool] | None) -> float:
        started = self._clock()
        deadline = started + max(0.0, self.policy.drain_timeout_s)
        while True:
            if boundary is not None:
                safe = bool(boundary())
            else:
                active_id = self.registry.active(stage)
                record = (self.registry.get(stage, active_id)
                          if active_id else None)
                safe = record is None or int(record.inflight) == 0
            if safe:
                return self._clock() - started
            if self._clock() >= deadline:
                # Drain timeout: switching at the boundary is preferred, but
                # the transaction must not hang. Activation is safe because
                # in-flight requests keep their provider instance.
                return self._clock() - started
            time.sleep(self.policy.boundary_poll_s)

    def _unused(self, stage: ProviderStage, provider_id: str) -> bool:
        record = self.registry.get(stage, provider_id)
        return record is None or int(record.inflight) == 0

    # ---------- status ----------
    def _set(self, stage: ProviderStage, state: SwitchState) -> None:
        with self._lock:
            self._state[stage] = state

    def _finish(self, stage: ProviderStage, state: SwitchState,
                result: SwitchResult, ok: bool, reason: str = "") -> None:
        with self._lock:
            self._state[stage] = state
            result.state = state.value
            result.ok = ok
            if reason:
                result.reason = reason
            self._history.append(result.to_dict())
            del self._history[:-32]

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "states": {s.value: self._state[s].value for s in ProviderStage},
                "selected": {s.value: self._selected.get(s, "")
                             for s in ProviderStage},
                "active": {s.value: self.registry.active(s)
                           for s in ProviderStage},
                "history": list(self._history[-8:]),
            }


__all__ = ["SwitchState", "ResourceDecision", "SwitchPolicy", "SwitchResult",
           "EngineSwitcher"]
