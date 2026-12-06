# Аудит цепочки перевода RC5.7 (2026-12-06)

Маршрут: `Microphone → Capture → VAD/Segmentation → ASR → MT → TTS →
Audio Output`. Проверено кодом и автотестами; реальные микрофон,
VB-CABLE и аудиовыход **не проверялись** (это делает владелец).

## Направления

- RU→ES: `Helsinki-NLP/opus-mt-ru-es` (прямая пара, `model_registry.PAIRS`).
- ES→RU: `Helsinki-NLP/opus-mt-es-ru` (прямая пара).
- Обе модели резолвятся через `refs/main` и только полный снапшот
  (`config.json` + непустые веса). Регрессионные тесты:
  `tests/test_model_snapshot_selection.py` (7 тестов).

## Режимы

- **PTT**: `op_id` создаётся на нажатии, захват открывается до первого кадра,
  отчёт содержит `audio_input_open_failed`, `audio_capture_no_data`,
  `mic_not_selected`.
- **Continuous**: конец фразы по тишине `SILENCE_END = 0.75 с`
  (`app/qtapp/live_engine.py`, блок 0.05 с). **Расхождение с ТЗ:** в задании
  указано «около 0,55 с»; в коде 0.75 с. Код не менялся — это наблюдение для
  ручной проверки фактической паузы.
- Несколько последовательных операций: ошибка фразы даёт
  `operation_error`, а не `error`; IPC-цикл и движок остаются живыми,
  повторный PTT работает без перезапуска.

## Входящий перевод

- `incoming_on` хранится в `LiveEngine` и передаётся в `incoming_speak`;
  при `false` озвучка входящего не запускается (`live_engine.py` ~2668).
- Ошибка входящей фразы не останавливает общий движок.

## История и повтор

- `workspace\history.jsonl`, модель `HistoryModel`; экспорт/повторное
  воспроизведение не входят в аудиотракт.

## Ресурсы и повторная инициализация

- Тяжёлые модели кэшируются (`_mt_cache`, TTS backend); повторная загрузка
  на каждую фразу не выполняется.
- `ChainAlignmentError` обрабатывается перезагрузкой цепочки с
  `cache_reset`, а не падением движка.
- Ошибка ASR/MT/TTS помечает только свой этап `FAILED`, последующие —
  `NOT_REACHED`.

## Что подтверждено автоматически

`tests/test_live_path.py`, `test_realtime_pipeline.py`,
`test_latency_and_stop.py`, `test_lang_chain.py`, `test_mt_chain_integrity.py`,
`test_translation_completeness.py`, `test_incoming_capture.py`,
`test_incoming_flag_rc3.py`, `test_diagnostics.py` (сценарии отказов ASR,
MT_LOAD, MT_VALIDATION, TTS, AUDIO_OUTPUT) — входят в общий прогон
`748+ OK, 1 skip`.

## Ранее полученное подтверждение (не повторялось в этом прогоне)

06.12 на установленной RC5.7 с реальным `workspace\tools` проверялась
загрузка: ASR `faster-whisper-large-v3-turbo` (int8_float16), MT RU→ES 1.5 с,
ES→RU 1.35 с, TTS ZONOS3-Mini `READY` (load 16.3 с, warmup 7.7 с, VRAM
3246 МБ), переводы корректные. Это подтверждает загрузку моделей, но **не**
микрофон, кабель и слышимость в игре.

## Ограничения

- Реальный аудиотракт, PTT Alt+CapsLock, continuous с живой речью,
  VB-CABLE и наушники — UNVERIFIED.
- Задержка «конец фразы → звук» на живом железе не измерялась.
