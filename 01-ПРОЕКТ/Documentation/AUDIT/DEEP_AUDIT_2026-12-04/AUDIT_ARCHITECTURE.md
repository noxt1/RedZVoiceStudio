# Auraloom Deep Audit — Architecture and Data Flow

## Фактическая архитектура

```
PySide6 + QML (app/qtapp)
  -> AppState / LiveEngine / VoiceController
  -> app/*.py (пути, аудио, хоткеи, кабель, диагностика)
  -> engine/python.exe tools/live_translate.py
     faster-whisper + OPUS-MT + tts_backends
```

Тяжёлый стек (torch, transformers, coqui-tts) не входит в GUI-бандл и живёт в `%LOCALAPPDATA%\Auraloom\engine`.

## Компоненты

| Компонент | Где | Ответственность | Основные точки отказа |
|---|---|---|---|
| GUI/QML | `app/qtapp`, `app/qtapp/qml` | отрисовка, ввод, навигация | QML-импорты, offscreen-тесты, отсутствие бизнес-логики |
| AppState | `app/qtapp/app_state.py` | настройки, устройства, фразы, VRAM, хоткеи | None-мосты, битый JSON |
| LiveEngine | `app/qtapp/live_engine.py` | PTT, непрерывный режим, уровень, состояние | рассинхрон статусов, старый процесс |
| LiveTranslator | `app/live_client.py` | subprocess + JSON-lines IPC | EOF, зависание, гонки поколений |
| Engine | `tools/live_translate.py` | ASR, MT, TTS, загрузка моделей | MT_LOAD, SentencePiece, VRAM |
| Model registry | `tools/model_registry.py` | installed/download, short path, staging | не-ASCII пути, частичный кэш |
| TTS layer | `tools/tts_backends.py` | единый контракт движков | переключение, unload, warmup |
| Audio | `app/mic_bridge.py`, `app/wasapi_loopback.py`, `app/incoming_tts.py`, `app/cable.py` | маршрутизация звука | устройства, cable, loopback |
| Diagnostics | `app/diagnostics.py`, `tools/diagnostics_core.py` | кольцевой буфер, ZIP, verdict | allow-list, очистка PII |
| Build | `app/auraloom_qa.spec`, `tools/*` | ONEDIR, установщик, retention | отсутствие файлов в бандле |

## Поток исходящего перевода

Микрофон -> VAD/сегментация -> ASR (Whisper) -> MT (OPUS-MT) -> TTS (ZONOS3/Qwen/MOSS) -> MicBridge -> Virtual Cable/мониторинг. Каждая фраза получает `op_id`; ошибка одной фразы не должна останавливать Engine.

## Поток входящего перевода

Системный звук -> WASAPI loopback -> ASR -> MT -> IncomingTTS -> наушники. Ограниченная очередь собеседника (8), вытеснение промежуточных срезов.

## Дублирование и связанность

- Legacy Tk (`app/ui`, `voice_studio.py`) сохранён как запасной интерфейс, но не основной.
- Несколько build/spec файлов и скриптов сборки увеличивают риск расхождения.
- Диагностика и build retention имеют много исторических отчётов; новые изменения нужно сверять с кодом, а не с документами.
- TTS-движки имеют разные лицензии и технические ограничения; единый контракт есть, но фактическая проверка на разном железе неполная.
