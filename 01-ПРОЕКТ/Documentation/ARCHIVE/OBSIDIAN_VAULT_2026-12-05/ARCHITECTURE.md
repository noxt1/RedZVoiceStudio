# Auraloom — Architecture

Primary source: 01-ПРОЕКТ/Documentation/ARCHITECTURE.md (in repo).
This note is a mirror for quick access.

## Summary
Auraloom is a Windows desktop app for real-time voice translation and soundboard.
Stack: Python (ASR/MT/TTS), Qt/QML (UI), VB-CABLE (audio routing), PyInstaller (packaging).

## Key Components
- Engine: live_translate.py (ASR Whisper, MT opus-mt, TTS ZONOS3/Qwen/XTTS)
- UI: Qt/QML (app/qtapp/)
- Audio: VB-CABLE, WASAPI loopback
- Packaging: ONEDIR (LGPLv3 Qt requires replaceable DLLs)

## TTS Engines
- ZONOS3-Mini (default, Apache-2.0 weights, MIT code)
- Qwen3-TTS (Apache-2.0)
- XTTS-v2 (CPML, blocked for commercial)

## Audio Pipeline
- Outgoing: mic → ASR → MT → TTS → VB-CABLE
- Incoming: system audio (loopback) → ASR → MT → TTS → speakers

See repo ARCHITECTURE.md and TTS_ENGINES.md for details.