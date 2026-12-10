"""Deterministic fakes for the Auraloom streaming tests (Stream D).

The package contains no production code: fakes exist only so L1/L2 tests can
be deterministic, fast and independent of a GPU, a model or an audio device.
"""

from .fake_tts_backend import (  # noqa: F401
    CAPABILITIES,
    CLAUSE,
    INCREMENTAL,
    ONESHOT,
    EV_CANCEL,
    EV_CHUNK,
    EV_DONE,
    EV_ERROR,
    EV_FLUSH,
    EV_GAP,
    EV_RESTART,
    EV_START,
    TERMINAL_EVENTS,
    ChunkRow,
    DecodeError,
    FakeEvent,
    FakeScenario,
    FakeStream,
    FakeTTSBackend,
    GenerationError,
    ManualClock,
    RealClock,
    expected_pcm,
    pcm_for_range,
)
