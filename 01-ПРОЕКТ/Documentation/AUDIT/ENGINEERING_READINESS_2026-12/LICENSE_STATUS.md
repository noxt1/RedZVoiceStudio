# License Status — Auraloom

Дата: 2026-12-05.

## Матрица (по ROADMAP / LEGAL)

- 216 компонентов: 151 VERIFIED, 62 VERIFIED_WITH_OBLIGATIONS, 1 BLOCKED, 1 UNVERIFIED, 1 N/A (код Auraloom без выбранной лицензии).

## Блокеры коммерческого выпуска

1. **XTTS-v2** (`xtts-v2`) — BLOCKED (CPML, некоммерческая). Не входит в поставку; `release_policy.py` блокирует без `cpml_acceptance.json`. Решение: письменное разрешение Coqui или полное удаление движка из продукта.
2. **18 legacy WAV prompts** (`voice-prompts-legacy-18wav`) — UNVERIFIED. MODEL_CARD лицензирует только датасет; WAV побайтово входят в коммерческий `app.zip`. Решение: письменный запрос правообладателю или замена WAV.
3. **132 MP3 реплик** (`player-mp3-phrase-audio`) — UNVERIFIED.
4. **tts_ref reference WAV** (`zonos3-tts-ref-reference`) — UNVERIFIED (голос-источник не задокументирован).
5. **XTTS fixture** (`tools-fixture-outgoing-ru-wav`) — BLOCKED (CPML, выход XTTS-v2).

## Условно разрешённые (CONDITIONAL, доказательства не подтверждены)

- zonos3-mini, zonos3-mini-hf, moss-tts-realtime, moss-audio-tokenizer, silero-vad-v6.

## Удалённые/устранённые

- Piper (`piper_tts`, GPL-3.0) — удалён из продукта; может оставаться в пользовательской установленной копии движка (не в бандле).
- GPLv3-only модули Qt — исключены из сборки (`tools/qt_modules.py`).

## Позиция проекта (неизменна)

- XTTS CPML не включать в коммерческую поставку без подтверждённых прав.
- Piper не возвращать.
- UNVERIFIED не переводить в APPROVED без документального подтверждения.
- Не использовать неподтверждённые обещания о лицензии как основание для выпуска.

## check_engine_licenses на установленном движке

- 142 пакета, 7 с нестандартной лицензией (certifi, coqui_tts, lameenc, num2words, orjson, soxr, tqdm), 1 GPL: `piper_tts` 1.8.0. Это установленная пользовательская копия, не бандл; в бандле piper отсутствует.
