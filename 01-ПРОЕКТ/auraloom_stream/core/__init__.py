"""Shared, numpy-only core contracts of the Auraloom Streaming Engine.

Modules (M-01..M-10 in AURALOOM_VOICE_ENGINE_TECHNICAL_SPEC.md §3.1):

    errors       - exception taxonomy of the streaming path
    types        - StreamRequest, AudioChunk, Sink, SynthParams, policy
    backend      - I-01 TTSBackend protocol + BackendCapabilities
    conditioning - VoiceConditioningCache, ConditioningArtifact
    cancellation - CancelToken, CancellationManager, CancelReason
    buffer       - AudioChunkBuffer contract, limits, read result
    playback     - AudioPlayback contract, sink ownership, rate plan
    scheduler    - StreamingScheduler contract, request FSM, credit
    metrics      - StreamMetrics, T0-T9, RequestMetrics, privacy lint
    lifecycle    - ModelLifecycle FSM, attempt generation, ModelGate
    transport    - I-03 ack/cancel/flush schemas and ordering rules
"""
