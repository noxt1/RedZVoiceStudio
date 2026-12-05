# Sprint 13 — Runtime Inventory (Auraloom)

Дата: 2026-12-05. Ветка: `sprint-13-runtime-inventory-2026-12-05`. HEAD: `40857b6`.

## 1. Исходное состояние Git

- HEAD: `40857b61f2dee001081dfbd2faa91680cf9b27ec` (NEXT_SPRINT_PLAN).
- Ветка создана от HEAD: `sprint-13-runtime-inventory-2026-12-05`.
- `git status`: только неотслеживаемые `DEEP_AUDIT_2026-12-04/` и `STORAGE_CLEANUP_2026-12-05/`; коммит `40857b6` присутствует.
- `Auraloom-Current` не перезаписывался.

## 2. Голосовые ресурсы

### 2.1. 18 legacy WAV prompts (`voices/prompts/prompt_*.wav`)

- Назначение: готовые эталоны интонации для подсказок записи голоса (voice_prompts.py → bundled_for).
- Ссылки: `app/prompt_library.py` (audio_path, manifest), `app/voice_prompts.py` (bundled_for), `app/qtapp/voice_controller.py`, `app/ui/voices.py`.
- Runtime: да, но gracefully деградирует — `prompt_dir()` возвращает None, `manifest()` падает в fallback (список без аудио), `audio_path()` возвращает None, подсказка просто не звучит.
- Тесты: нет прямых тестов на проигрывание WAV; `test_*` не зависят от наличия файлов.
- Исключение из commercial: **да** (UNVERIFIED).
- Лицензия: UNVERIFIED (голос `es_MX-claude-high`, MODEL_CARD называет Apache-2.0 только для датасета).

### 2.2. tts_ref (`voices/prompts/tts_ref/zonos3-mini_reference.wav`)

- Назначение: reference WAV для TTS-движка zonos3-mini.
- Ссылки: `tools/tts_backends.py` (генерация в подпапку tts_ref), `tools/moss_tts_worker.py` (--reference).
- Runtime: генерируется во время работы; shipped файл — seed-референс.
- Исключение из commercial: **да** (UNVERIFIED — голос-источник не задокументирован).
- Лицензия: UNVERIFIED.

### 2.3. 132 MP3 реплик (`player/mp3/mx_*.mp3`)

- Назначение: фразовая озвучка для автономного плеера (player).
- Ссылки: `app/studio_core.py` (раскладка ogg→sounds, mp3→player/mp3), `app/studio_paths.py` (player_mp3), `app/qtapp/app_state.py`, `app/voice_studio.py`.
- Runtime: player/mp3 — выходная директория (пользовательские данные), но 132 mp3 в репозитории — предсобранные фразы, shipped.
- Исключение из commercial: **да** (UNVERIFIED).
- Лицензия: UNVERIFIED.

### 2.4. manifest.json (`voices/prompts/manifest.json`)

- Назначение: манифест подсказок (index, ru, es, emotion, file, duration).
- Исключение: **нет** — нужен для fallback-списка; не является аудио.

## 3. Бинарные ресурсы Engine (120 замечаний)

Все 120 замечаний — артефакты в `engine/Lib/site-packages` (тестовые данные joblib, gradio audio, TTS vocoder samples). Категории:

| Категория | Примеры | Решение |
|---|---|---|
| Тестовые данные joblib | `joblib/test/data/*.pkl`, `*.npy` | Исключать (ENGINE_SKIP_PREFIXES уже содержит `Lib/site-packages/joblib/test/`) |
| Тестовые аудио gradio | `gradio/media_assets/audio/*.wav`, `gradio/test_data/*.mp3` | Исключать (каталог `tests` в ENGINE_SKIP_DIR_NAMES; но `media_assets` не тестовый каталог — нужен точечный префикс) |
| TTS vocoder sample | `TTS/vocoder/pqmf_output.wav` | Исключать точечно |
| Прочие test-данные в site-packages | `*.pth`, pickle | Уже покрыты ENGINE_SKIP_DIR_NAMES (tests) |

Примечание: текущий тестовый бандл `03-ТЕСТОВЫЙ-EXE/Auraloom` собран **до** Sprint 11 packaging_rules, поэтому содержит эти файлы. Новые сборки (через packaging_rules) их не включат. Правила уже корректны; пересборка не выполнялась (ограничение).

## 4. Итоговый состав (решения)

- `voices/prompts/prompt_*.wav` (18) — исключать из commercial, оставлять в dev/test.
- `voices/prompts/tts_ref/` — исключать из commercial.
- `player/mp3/` (132) — исключать из commercial.
- `voices/prompts/manifest.json` — оставлять.
- Engine test-data — уже исключается правилами Sprint 11; пересборка не выполнялась.
- Piper, XTTS-v2 — не возвращать (без изменений).

## 5. Что не удалось проверить

- Реальный импорт из распакованного engine не выполнялся (нет распакованного engine в доступном окружении; engine.zip не распаковывался).
- Полная сборка не выполнялась (запрещено перезаписывать Auraloom-Current).
- Аппаратное тестирование не выполнялось.
