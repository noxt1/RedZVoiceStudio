# RELIABILITY_2026-11-29 — программа стабилизации Auraloom

Отчёт по ТЗ `TZ_Auraloom_Freebuff_Reliability_2026-11-29.md`. Один раздел на
этап, статусы по конституции проекта: `PASS`, `FAIL`, `UNVERIFIED`, `BLOCKED`,
`IN PROGRESS`, `NOT READY`. Каждый этап заканчивается отдельным коммитом в
ветке `work/auraloom-reliability-2026-11-29`; `main` не затрагивается.

---

## ЭТАП 0 — BASELINE И ПОДГОТОВКА РАБОЧЕЙ ВЕТКИ

**Статус: PASS**

**Базовый commit:** `685a5a94cd169faf055900d74946fc70649f9951`
(`docs(spec): record the 29.11 verification run of feature 001`), ветка
`docs/audit-2026-11-16`, `origin/docs/audit-2026-11-16` совпадает с локальным.

**Новый commit(ы):** см. `git log` ветки — коммит с этим отчётом.

**Изменённые файлы:** только документация baseline (этот файл,
`AI_HANDOFF.md` — устаревшее число тестов). Исходный код не менялся.

### Что проверено

Git:

| Проверка | Результат |
|---|---|
| `git status --branch` до начала | чисто, `up to date with 'origin/docs/audit-2026-11-16'` |
| Локальный HEAD | `685a5a9` — совпадает с проверенной точкой ТЗ |
| `origin/main` | `9fc19e4` — не тронут |
| Новая ветка | `work/auraloom-reliability-2026-11-29` от `685a5a9` |
| Пользовательские файлы | не затронуты: незакоммиченных изменений не было |

Окружение (проба `PySide6/torch/transformers/faster_whisper/numpy/soundfile`):

| Python | PySide6 | torch | transformers | faster_whisper |
|---|---|---|---|---|
| `C:\Python314\python.exe` 3.14.7 | 6.12.0 | **нет** | нет | 1.2.1 |
| `03-ТЕСТОВЫЙ-EXE/Auraloom/engine/python/python.exe` 3.12.9 | нет | 2.11.0+cu128, `cuda=True` | 4.57.3 | 1.2.1 |

- GPU: `NVIDIA GeForce RTX 5080`.
- Пакеты движка лежат в `03-ТЕСТОВЫЙ-EXE/Auraloom/engine/Lib/site-packages`,
  **не** в `engine/python/Lib`. Без `PYTHONPATH` движковый Python не видит ни
  torch, ни numpy — это ожидаемо и не является дефектом сборки: штатный запуск
  идёт через `engine/python/python.exe tools/live_translate.py`, где путь
  добавляется извне.
- HF-кэш: `%USERPROFILE%\.cache\huggingface\hub` — 17 репозиториев, включая
  `mobiuslabsgmbh/faster-whisper-large-v3-turbo`, `Helsinki-NLP/opus-mt-*`,
  `Zyphra/ZONOS3-Mini-hf`, Qwen3-TTS, XTTS-v2.
- Данные приложения: `%LOCALAPPDATA%\Auraloom\{engine,models,workspace}`.

### Baseline: тесты

Полный прогон, основной Python (`python -m unittest discover -s tests -v`):

```text
Ran 278 tests in 12.822s
FAILED (failures=4, errors=1, skipped=1)
```

Красные тесты и точные причины (не пересказ, а traceback):

| # | Тест | Тип | Причина |
|---|---|---|---|
| 1 | `test_protocol_report.EngineCounterTests.test_pending_timing_matches_phrase` | ERROR | `KeyError: 'asr_ms'` — `_take_phrase_timing("Привет")` больше не отдаёт ключ `asr_ms` |
| 2 | `test_phrase_context.IncomingQueueTests.test_backlog_merges_instead_of_dropping` | FAIL | `started.wait(2.0)` → `False`: фраза не доходит до озвучки |
| 3 | `test_phrase_context.IncomingQueueTests.test_phrases_are_voiced_in_order` | FAIL | `done.wait(2.0)` → `False` («вторая фраза не озвучена») |
| 4 | `test_realtime_pipeline.PeerLoopTests.test_metrics_reported_with_phrase` | FAIL | `assertIsNotNone(msg)` → `None` |
| 5 | `test_realtime_pipeline.PeerLoopTests.test_same_phrase_translated_once` | FAIL | `cap.wait("peer_text")` → `None` |

Пропуск: `test_translation_completeness.TranslationCompletenessTest.setUpClass` —
`skipped "нет torch/transformers: No module named 'torch'"`. Для основного Python
это корректно: тест model-backed и должен идти в окружении движка.

Прогон в Python движка
(`PYTHONPATH=03-ТЕСТОВЫЙ-EXE/Auraloom/engine/Lib/site-packages`):

```text
Ran 257 tests in 18.008s
FAILED (failures=4, errors=40, skipped=1)
```

- 39 ERROR — `ModuleNotFoundError: No module named 'PySide6'` в UI-тестах
  (`live_engine`/`app_state`).
- 4 ImportError целиком выпавших модулей: `test_denoise`, `test_history_store`,
  `test_mic_level`, `test_segment_length` — следствие того же отсутствия PySide6
  (21 тест не собран, отсюда 257 вместо 278).
- Те же 4 FAIL из таблицы выше воспроизводятся и здесь.
- **Важно для этапа 2:** `TranslationCompletenessTest` в окружении с torch тоже
  пропущен, но по другой причине:
  `Cannot copy out of meta tensor; no data! Please use torch.nn.Module.to_empty()`
  (transformers 4.57.3 + torch 2.11, загрузка opus-mt). То есть model-backed
  проверка не выполняется ни в одном окружении — это реальный пробел, а не
  «нет модели».

### Baseline: остальные проверки

| Проверка | Команда | Результат |
|---|---|---|
| Компиляция | `python -m compileall -q app tools tests` | exit 0, вывода нет |
| QML-оболочка | `QT_QPA_PLATFORM=offscreen python app/qtapp/test_launch.py` | exit 0, «окно создано и показано, QML OK» |
| Релизный гейт | `python tools/ci_release_gate.py` | `GATE: PASS (4/4)`, 59 470 файлов, XTTS-весов нет |

### Артефакты сборки на момент baseline

| Артефакт | Размер | Дата |
|---|---|---|
| `03-ТЕСТОВЫЙ-EXE/Auraloom/Auraloom.exe` | 197 460 112 Б | 2026-11-28 09:45 |
| `04-СБОРКИ-ДЛЯ-ТЕСТЕРОВ/Auraloom-Setup-Beta.exe` | 6 065 953 059 Б | 2026-11-24 13:46 |

SFX содержит exe от 24.11 — известный блокер выдачи тестерам, закрывается на
этапе 5.

### Расхождения документации с фактом, найденные на baseline

1. `AI_HANDOFF.md` (таблица B) указывает «263 теста, 6 падений» — фактически
   278 тестов, 5 красных (4 FAIL + 1 ERROR), 1 skip. Исправлено в этом этапе.
2. `AI_HANDOFF.md` (K13) считает `test_mt_quality` красным — он проходит.
3. Документация нигде не фиксирует, что движковый Python требует
   `PYTHONPATH=engine/Lib/site-packages`; записано в этом отчёте.
4. Заявленная в `K13` причина красных тестов («фейки без `lang`, 3-кортеж вместо
   4, ключ `ru` вместо `translation`») не совпадает с фактическими traceback:
   там таймауты очереди, `KeyError 'asr_ms'` и пустые события. Причина будет
   установлена на этапе 2 по коду, а не по старому описанию.

### Что не проверялось на этом этапе

- Живой микрофон, VB-Cable, Discord, RedM — нет второго участника/игры.
- Запуск и установка SFX — не требуется на baseline.
- Пометка «перевод частичный» глазами — только offscreen-загрузка QML.

### Следующий этап

Этап 1 — целостность исходящего перевода, спецификация
`specs/002-translation-integrity`.
