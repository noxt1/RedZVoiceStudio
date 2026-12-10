"""Exception taxonomy of the streaming path (M-01/M-08, contract).

Every exception carries ``reason_code`` (stable, short, loggable) and never
carries text, audio or embeddings - diagnostics are privacy-bounded
(CR-09 in AURALOOM_VOICE_ENGINE_TECHNICAL_SPEC.md §7).

Rules encoded by the Auraloom engine today and preserved here:

* A phrase error never kills the engine: ``operation_error`` is reported and
  the process/models stay alive (``app/live_client.py::poll``,
  ``Documentation/ARCHITECTURE.md`` §140-147).
* Cancellation is not an error: it is an outcome ``CANCELLED`` and the UI
  receives ``done(cancelled=True)`` instead of ``tts_error``.
* ``MODEL_MISSING`` is not ``ERROR``: ASR/MT keep working (D-31/D-24).
"""

from __future__ import annotations

from typing import Any


class StreamError(Exception):
    """Base class of every streaming error."""

    reason_code = "stream_error"

    def __init__(self, message: str = "", *, reason_code: str = "",
                 details: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        if reason_code:
            self.reason_code = str(reason_code)
        # Only numbers, short ids and enums belong here - never text/audio.
        self.details: dict[str, Any] = dict(details or {})

    def as_record(self) -> dict[str, Any]:
        return {"error": type(self).__name__,
                "reason_code": self.reason_code,
                "message": str(self)[:300],
                **self.details}


class BackendNotReady(StreamError):
    """The backend has no loaded model / conditioning yet."""

    reason_code = "backend_not_ready"


class UnsupportedLanguage(StreamError):
    """The backend does not declare the requested language."""

    reason_code = "unsupported_language"


class BackendOOM(StreamError):
    """Out of memory during load or synthesis."""

    reason_code = "backend_oom"


class InvalidAudio(StreamError):
    """PCM violates the chunk contract (dtype/shape/rate)."""

    reason_code = "invalid_audio"


class RequestCancelled(StreamError):
    """Cooperative cancellation; an outcome, not a failure."""

    reason_code = "cancelled"

    def __init__(self, reason: Any = "", message: str = "") -> None:
        reason_code = getattr(reason, "value", None) or str(reason or "")
        super().__init__(message or f"request cancelled ({reason_code})",
                         reason_code=reason_code or "cancelled")


class PlaybackDeviceError(StreamError):
    """The output device could not be opened or was lost."""

    reason_code = "playback_device_error"


class StreamTimeout(StreamError):
    """A bounded wait (gate, ACK credit, drain) expired."""

    reason_code = "stream_timeout"


class BufferOverflow(StreamError):
    """The buffer refused or dropped audio under an explicit policy."""

    reason_code = "buffer_overflow"


class StaleChunk(StreamError):
    """A chunk arrived after its request/epoch was cancelled or sealed."""

    reason_code = "stale_chunk"


class PlaybackOwnerConflict(StreamError):
    """A second playback owner tried to claim one sink."""

    reason_code = "playback_owner_conflict"


class LifecycleError(StreamError):
    """Invalid lifecycle transition or a failed switch attempt."""

    reason_code = "lifecycle_error"


class CapabilityVersionError(StreamError):
    """The declared capability schema major is not understood.

    Raised only in strict mode; the lifecycle's default is the safe view,
    because an unknown capability version must never kill the engine.
    """

    reason_code = "capability_version"
