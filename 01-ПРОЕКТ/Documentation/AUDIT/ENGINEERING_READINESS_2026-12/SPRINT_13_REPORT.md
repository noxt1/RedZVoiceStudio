# Sprint 13 — Runtime Inventory & Distribution Cleanup (Auraloom)

Дата: 2026-12-05. Ветка: `sprint-13-runtime-inventory-2026-12-05`. HEAD до коммита: `40857b6`.

## 1. Исходное состояние Git

- HEAD: `40857b61f2dee001081dfbd2faa91680cf9b27ec` (NEXT_SPRINT_PLAN).
- Ветка создана от HEAD: `sprint-13-runtime-inventory-2026-12-05`.
- `git status`: только неотслеживаемые `DEEP_AUDIT_2026-12-04/` и `STORAGE_CLEANUP_2026-12-05/`; коммит `40857b6` присутствует.
- `Auraloom-Current` не перезаписывался. Push/merge не выполнялись.

## 2. Инвентаризация MP3/WAV/tts_ref

См. `SPRINT_13_RUNTIME_INVENTORY.md`.

| Ресурс | Кол-во | Runtime-использование | Исключение из commercial | Лицензия |
|---|---:|---|---|---|
| `voices/prompts/prompt_*.wav` | 18 | Да, graceful fallback (None) | Да | UNVERIFIED |
| `voices/prompts/tts_ref/*.wav` | 1 | Seed-референс для TTS | Да | UNVERIFIED |
| `player/mp3/mx_*.mp3` | 132 | Выходная директория player | Да | UNVERIFIED |
| `voices/prompts/manifest.json` | 1 | Нужен для fallback-списка | Нет | — |

Приложение корректно работает без исключённых WAV/MP3: `prompt_library` возвращает None, player просто пуст.

## 3. Разбор 120 бинарных замечаний

Все 120 — тестовые/демо-данные в `engine/Lib/site-packages`:
- joblib test data (pkl, npy) — уже исключается `ENGINE_SKIP_PREFIXES` (`Lib/site-packages/joblib/test/`).
- gradio media_assets (audio samples) — добавлен префикс `Lib/site-packages/gradio/media_assets/`.
- TTS vocoder sample `pqmf_output.wav` — добавлен точечный префикс.
- Прочие test-данные — покрыты `ENGINE_SKIP_DIR_NAMES` (tests, test_data).

Текущий тестовый бандл `03-ТЕСТОВЫЙ-EXE/Auraloom` собран до Sprint 11 и содержит эти файлы; новые сборки через packaging_rules их не включат. Пересборка не выполнялась.

## 4. Изменения упаковки

- `tools/packaging_rules.py`:
  - Добавлены `APP_COMMERCIAL_EXCLUDE_PREFIXES` и функция `commercial_excluded(rel)` для голосовых ресурсов без подтверждённых прав.
  - Добавлены префиксы `Lib/site-packages/gradio/media_assets/` и `Lib/site-packages/TTS/vocoder/pqmf_output.wav` в `ENGINE_SKIP_PREFIXES`.
- `tools/build_installer.py`:
  - `materialize_app(dst, bundle, commercial=False)` — пропускает файлы, для которых `commercial_excluded` истинен, в коммерческом режиме.
  - Вызов обновлён: `materialize_app(app_dir, bundle, commercial=commercial)`.
- `app/auraloom_qa.spec`:
  - В walk по `voices/` и `player/` пропускаются файлы, для которых `packaging_rules.commercial_excluded` истинен, при `AURALOOM_EDITION=commercial`.
  - Добавлен `import packaging_rules`.

Piper и XTTS-v2 не возвращены. Архитектура голосового pipeline не изменена. Лицензионные статусы не изменены.

## 5. Результаты тестов

- `compileall -q app tools tests`: PASS.
- `unittest discover -s tests`: **732 OK, 1 skip** (23.6 с).
- `test_packaging_rules`: 16 OK.
- `test_commercial_profile` + `test_gate_adversarial`: 85 OK.
- py_compile `app/auraloom_qa.spec`: OK.

## 6. Сравнение Release Gate до/после

Изменения кода не влияют на уже существующий тестовый бандл (он собран до Sprint 11). Commercial Gate на `03-ТЕСТОВЫЙ-EXE/Auraloom` по-прежнему FAIL (745 замечаний) — ожидаемо, т.к. бандл не пересобирался. Новые сборки (`--edition commercial`) будут исключать UNVERIFIED голосовые ресурсы и тестовые данные engine, что устранит основную массу замечаний (529 player-mp3 + 73 voice-prompts + 120 unknown artifacts).

## 7. Что осталось BLOCKED/UNVERIFIED и почему

- XTTS-v2 (BLOCKED, CPML) — юридический блокер, требует разрешения Coqui или удаления.
- 18 legacy WAV prompts (UNVERIFIED) — исключены из commercial payload, но остаются в dev/test.
- 132 MP3 реплик (UNVERIFIED) — исключены из commercial payload.
- tts_ref (UNVERIFIED) — исключён из commercial payload.
- XTTS fixture (BLOCKED) — исключён packaging_rules (fixtures/).
- CONDITIONAL TTS-движки (zonos3-*, moss-*, silero-vad-v6) — требуют проверяемых доказательств (M-01).
- APPROVED TTS (qwen3-tts-*) — требуют проверяемых доказательств.

## 8. Что не удалось проверить

- Реальный импорт из распакованного engine — не выполнялся (нет распакованного engine).
- Полная сборка не выполнялась (запрещено перезаписывать Auraloom-Current).
- Аппаратное тестирование не выполнялось.
- Commercial Gate на новом артефакте не выполнялся (нет новой сборки).

## 9. SHA коммита и состояние Git

Коммит будет создан после этого отчёта. Push/merge не выполнялись.
