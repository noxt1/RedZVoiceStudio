---
tags:
  - auraloom
  - kb/architecture
status: imported
imported: 2026-12-12
---

# Auraloom - Architecture

Only what has been confirmed by code or a run. The implementation matrix was added 2026-12-08 from audit C (`B:\Auraloom-Project-Audit-2026-12-08\C_ARCHITECTURE_AND_STRATEGY.md`).

## Two processes

```
PySide6 6.12 + QML (app/qtapp)
        |  JSON-lines over stdin/stdout (IPC v3)
        v
engine/python.exe tools/live_translate.py
  faster-whisper (ASR) + opus-mt (MT) + one TTS backend
  (Zonos3 / Qwen3 / MOSS / XTTS)
```

The heavy stack (`torch`, `TTS`, `transformers`) is excluded from the GUI PyInstaller build; it lives in `%LOCALAPPDATA%\Auraloom\engine`.

## Layers

| Layer | Modules | Responsibility |
|---|---|---|
| UI | `app/qtapp/qml/**` | rendering, input, navigation, toasts; no business logic |
| Presentation bridge | `app/qtapp/app_state.py`, `live_engine.py`, `voice_controller.py`, `models.py` | properties/slots/signals for QML, state, validation |
| Core | `studio_core.py`, `studio_paths.py`, `prompt_library.py`, `voice_prompts.py` | recording, reference, file layout, profiles, prompts |
| Audio | `mic_bridge.py`, `wasapi_loopback.py`, `incoming_tts.py`, `cable.py`, `audiodev.py`, `acoustic.py` | devices, routing, capture, cable install |
| Integrations | `live_client.py`, `translate.py`, `hotkeys.py` | engine IPC, text translation, global keys |
| TTS | `tools/tts_backends.py` | one backend contract, reference adapter, metrics |
| Legacy UI | `voice_studio.py`, `ui/**` | old Tk interface, kept |

## IPC (v3)

- GUI -> engine commands include: `load`, `lang`, `peer_lang`, `liveliness`, `translate`, `peer`, `incoming_speak`, `speak`, `unload`, `quit`, `set_tts`, `tts_status`, `mode`, `stats`, `catalog`, `packs`/`pack_install`/`pack_remove`/`pack_verify`.
- Engine -> GUI events include: `boot`, `ready`, `state`, `text`, `peer_text`, `lang`, `peer_lang`, `chunk`, `done`, `incoming_chunk`, `incoming_done`, `unloaded`, `error`, `mode`, `peer_partial`, `metrics`, `stats`, `catalog`, `download`, `packs`, `pack`, `tts_state`, `tts_ready`, `tts_error`.
- ACK delivery is additive: `registered` / `buffered` / `consumed`; only `consumed` may increase `played_ms` (D-26, D-27).
- Process generations: output from an old engine after restart is ignored (`_proc_gen`).

## Implementation status (2026-12-08 matrix, later stages noted)

| Element | Status |
|---|---|
| Two processes, JSON-lines IPC v3 | `IMPLEMENTED` |
| faster-whisper ASR (outgoing speech + incoming partial) | `IMPLEMENTED` |
| opus-mt MT (chains, cache, glossary) | `IMPLEMENTED` |
| Five TTS backends behind `TtsBackend` | `IMPLEMENTED` (four default ids; `xtts` behind policy gate) |
| One TTS in memory + `_TtsGate` | `IMPLEMENTED` |
| True streaming TTS in the default engine | `PARTIAL` - Zonos HF port synthesizes a whole clause and slices it |
| Unified streaming owner (scheduler, cancel, ACK, buffer) | `PLANNED` - contract + prototype in `auraloom_stream`, not integrated |
| Underrun accounting and playback pre-roll | `PARTIAL` - counters and played offsets done; adaptive pre-roll `PLANNED` |
| Voice conditioning cache | `PLANNED` |
| Zonos prefix decoder in Auraloom | `PLANNED` - upstream streams, installed HF port does not |
| CosyVoice 3 integration | `RESEARCH ONLY` |
| Own training/fine-tuning/weights | `NOT STARTED` |

`auraloom_stream` is the Stage 3 contract home: `auraloom_stream/core/{backend,types,transport,scheduler,buffer,playback,cancellation,metrics}.py`, with interfaces `I-01` (TTSBackend + capabilities), `I-02` (StreamRequest/AudioChunk/StreamMetrics), `I-03` (ack/cancel/flush) frozen in Wave 1.

## Related notes

[[AKB - Project Overview]] | [[AKB - Streaming Engine]] | [[AKB - TTS]] | [[AKB - Decisions]]

## Primary sources

- `01-РџР РћР•РљРў/Documentation/ARCHITECTURE.md`
- `01-РџР РћР•РљРў/Documentation/README.md`
- `01-РџР РћР•РљРў/Documentation/REPOSITORY_TREE.md`
- `01-РџР РћР•РљРў/Documentation/REPORTS/STREAMING_ENGINE_CONTRACTS.md`
- `01-РџР РћР•РљРў/Documentation/REPORTS/STREAMING_ENGINE_ARCHITECTURE_AUDIT_2026-12-11.md`
- `01-РџР РћР•РљРў/Documentation/REPORTS/VOICE_ENGINE_CONTRACTS.md`
