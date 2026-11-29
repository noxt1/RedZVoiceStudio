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

---

## ЭТАП 1 — ЦЕЛОСТНОСТЬ ИСХОДЯЩЕГО ПЕРЕВОДА

**Статус: PASS** (автоматические проверки и модельные прогоны);

**Базовый commit:** `ce9d2c2` (этап 0)
**Новый commit(ы):** функциональный commit этапа 1 и отдельный docs/spec
commit — см. `git log work/auraloom-reliability-2026-11-29`.

### Что было неисправно (по коду, не по старому отчёту)

1. `split_sentences` склеивал хвост после `_SPLIT_MAX_PARTS = 6`: 11 предложений
   давали 6 строк, последняя содержала шесть предложений — исходный дефект
   возвращался.
2. `join_translations` безусловно выбрасывал соседние одинаковые переводы.
3. `partial` вычислялся только по числу непустых строк, без индексов и причины;
   `_last_partial` не сбрасывался на пустом входе и ошибке.
4. Перевод и пометка хранились в двух LRU (`_text_cache`, `_partial_cache`) и
   рассинхронизировались при вытеснении.
5. `len(batch_decode(...))` не проверялся: `zip()` молча обрезал результат.
6. Model-backed тест не запускался ни в одном окружении: transformers 4.57 +
   torch 2.11 без accelerate оставляли веса на meta-устройстве
   («Cannot copy out of meta tensor»).

### Что изменено

| Файл | Изменение |
|---|---|
| `tools/live_translate.py` | нарезка без склейки; латинские сокращения, инициалы, парные кавычки; `MAX_BATCH_SIZE = 6`; `_generate_batch` с проверкой длины; батчи в `_run_chain`; сбой батча — пустые сегменты с индексами; `partial` с `translated/total/failed_indices/reason`; единый кэш `(text, meta)`; третья попытка загрузки модели без `low_cpu_mem_usage` |
| `tests/test_translation_completeness.py` | 41 тест на фейковом backend (метка на индекс, журнал батчей, управляемые сбой и короткий ответ) |
| `tools/fixtures/mt_cases.json` | фактическая сумма 28, сверяется кодом |
| `app/live_client.py`, `app/qtapp/live_engine.py`, `app/qtapp/qml/pages/LivePage.qml` | `translated`/`total` в событии, свойствах и строке «переведено N из M» |
| `app/live_tab.py`, `tools/bench_outgoing.py`, `tools/soak_live.py` | сигнатуры колбэков под новые аргументы |

### Тесты

| Набор | Результат |
|---|---|
| `tests.test_translation_completeness` | 41 тест, OK, 1 skip (model-backed в системном Python без torch) |
| Фича + `test_mt_quality` + `test_mt_cache_glossary` | 56 тестов, OK (1 skip) |
| Полный набор, системный Python | **304 теста**, 4 FAIL + 1 ERROR + 1 skip — те же, что на baseline, новых нет |
| Model-backed, Python движка | **OK**, 10/10 записей ≥ 90 %, тест больше не пропускается |
| `compileall app tools tests` | exit 0 |
| `app/qtapp/test_launch.py` (offscreen) | «окно создано и показано, QML OK» |
| `pyside6-qmllint` | недоступен в этом окружении (нет консольного скрипта) — QML проверен загрузкой |

### Замеры (прогретая модель, кэш переведён перед каждым прогоном, 10 прогонов)

| Направление | Реплика | Медиана | p95 | min | max |
|---|---|---|---|---|---|
| RU→ES | 3 фразы | 87,4 мс | 89,1 мс | 85,0 | 89,1 |
| RU→EN | 3 фразы | 94,4 мс | 97,4 мс | 92,8 | 97,4 |
| RU→ES | 11 фраз | 348,8 мс | 353,6 мс | 341,4 | 353,6 |
| RU→EN | 11 фраз | 344,8 мс | 351,9 мс | 339,7 | 351,9 |

Бюджет SC-003 — 238 мс — соблюдён для обычной реплики; 11 предложений стоят
дороже осознанно (размен на отсутствие потери хвоста).

Базовый аудиофайл `tools/fixtures/outgoing_ru.wav` (3,71 с), Python движка:
`ASR 661 мс → «Как круто! Все отлично! У меня тут все хорошо!»`, `MT 125 мс
→ «¡Qué bien! ¡Está bien! ¡Estoy bien aquí!»`, сегментов 3 из 3,
`partial=False`.

### Что не проверено

- Вид строки «переведено N из M» глазами — только offscreen-загрузка QML.
- ASR-дедупликация намеренно не реализована: во входящем канале нет
  проверяемых границ сегментов. Это не дефект, а осознанный отказ.
- `pyside6-qmllint` недоступен.

### Остаточные риски

- Батч из шести предложений может слегка ухудшить качество коротких фраз;
  контрольный набор этого не показывает (10/10), но выборка небольшая.
- 11-предложенческая реплика добавляет ~260 мс к MT.

### Следующий этап

Этап 2 — тестовая база: пять устаревших тестов, разделение групп по
зависимостям, CI.

---

## ЭТАП 2 — ТЕСТОВАЯ БАЗА

**Статус: PASS**

**Базовый commit:** `68afb26`
**Новый commit(ы):** один commit тестов/CI и документации — см. `git log`.

### Что было неисправно

Полный прогон на этапе 0: 278 тестов, 4 FAIL + 1 ERROR + 1 skip.
CI (`.github/workflows/release-gate.yml`) запускал только
`tests.test_tts_backends` и `tests.test_release_gate`, поэтому красный набор
не попадал в проверку вовсе.

Причины установлены по traceback и коду, а не по старому описанию:

| Тест | Фактическая причина |
|---|---|
| `test_protocol_report.test_pending_timing_matches_phrase` | `_take_phrase_timing` ищет запись по полю `translation` (так её пишет `_peer_loop`), тест клал `ru` → `{}` → `KeyError: 'asr_ms'` |
| `test_phrase_context.test_phrases_are_voiced_in_order` | `_incoming_worker` вызывает `_synthesize_incoming(text, seq, voice_profile, lang)`; заглушка принимала 3 аргумента → TypeError в потоке, вторая фраза не озвучивалась |
| `test_phrase_context.test_backlog_merges_instead_of_dropping` | та же причина + гонка: очередь читалась после `gate.set()`, когда воркер уже мог забрать элемент |
| `test_realtime_pipeline.test_same_phrase_translated_once` | поток зовёт `_translate_peer(...)`, тест мокал `_translate_peer_to_ru`; реальный метод шёл в модели |
| `test_realtime_pipeline.test_metrics_reported_with_phrase` | `route_available` проверялся по-настоящему, а тест мокал обёртку `reverse_available` → `peer_text` не эмитился |

Продуктовый код ради тестов не менялся.

### Что изменено

| Файл | Изменение |
|---|---|
| `tests/test_protocol_report.py` | запись тайминга с ключом `translation` |
| `tests/test_phrase_context.py` | заглушки с аргументом `lang`, 4-кортеж очереди, чтение очереди до `gate.set()` |
| `tests/test_realtime_pipeline.py` | `_translate_peer` и `route_available(src, dst)` вместо устаревших обёрток |
| `tools/run_tests.py` | группы `core`/`ui`/`models`/`all`, автовыбор `--python` и `PYTHONPATH` для движка |
| `.github/workflows/release-gate.yml` | CI ставит PySide6 и запускает `core` + `ui` целиком; пропуск model-backed виден в выводе |

### Результаты

| Команда | Результат |
|---|---|
| `python tools/run_tests.py core` | 204 теста, OK (1 skip — model-backed без torch) |
| `python tools/run_tests.py ui` | 100 тестов, OK |
| `python tools/run_tests.py models --python ../03-ТЕСТОВЫЙ-EXE/Auraloom/engine/python/python.exe` | 1 тест (10 записей фикстуры), OK, 10,2 с |
| `python -m unittest discover -s tests` | 304 теста, OK (skipped=1) |
| `python -m compileall app tools tests` | exit 0 |

Пропуск один и объяснён: в системном Python нет torch, поэтому model-backed
класс пропускается там и исполняется в Python движка. Никаких безусловных
`skip`, удалённых тестов или ослабленных утверждений нет.

### Что не проверено

- CI-прогон на GitHub не запускался: workflow изменён локально, YAML
  проверен парсером. Первый реальный прогон покажет установка PySide6/шаги.
- Model-backed прогон выполнен на этой машине с тёплым HF-кэшем.

### Следующий этап

Этап 3 — запись и сборка образца голоса (`specs/003-voice-sample-recording`).

---

## ЭТАП 3 — ЗАПИСЬ И СБОРКА ОБРАЗЦА ГОЛОСА

**Статус: PASS (автоматически), ручной микрофон — BLOCKED**

**Базовый commit:** `c6a36ac`

### Фактический путь записи (ревизия)

`VoicesPage.qml` (кнопка «Записать/Остановить», одиночное нажатие) →
`VoiceController.toggleRecording` → `_start_recording` →
`core.Recorder.start(device)` → `sounddevice.InputStream(blocksize=1024,
samplerate=best_rate(device))` → колбэк складывает каждый блок в `buffer`
(статус потока только запоминается) → `Recorder.stop()` закрывает поток и
конкатенирует буфер → `_stop_recording`: пусто → ошибка; `< 0.4 c` →
«слишком коротко»; `trim_by_energy`; `quality_report` (≥ 1 с, не тишина, без
клиппинга) → `soundfile.write(take_NN.wav)`. Reference: `buildReference` →
`core.build_reference` в потоке → `sp.active_reference()`.

Вывод: текущий код физически не может сохранить 0.09–0.16 с — проверки стоят
до записи файла. Исторические файлы датированы 11.11 и созданы более старой
сборкой; восстановить её код нельзя, поэтому причина подтверждена не словами,
а тестом на текущем пути.

### Найденные и исправленные дефекты

| Дефект | Исправление |
|---|---|
| `build_reference` включал непригодные записи «чтобы хоть что-то было» — в образец могли попасть обрывки | берутся только записи, прошедшие `quality_report`; `rejected` и причина в результате |
| Reference писался сразу поверх активного файла | `tempfile` рядом, проверка `sf.info` (кадры/частота/каналы), `os.replace` |
| Собранный образец мог быть короче 1 с | отказ до подмены рабочего reference |
| `_build_reference_job` читал `seconds` вместо `duration` | отчёт показывает фактическую длительность |

### Тесты (`tests/test_voice_recording.py`, 17)

- Recorder: 5 с блоками по 1024 → ровно 5 с кадров; пустая запись; статус
  потока не выбрасывает блок.
- Качество: 0.093 и 0.157 с отклоняются; 5 с тона проходит; тишина отклоняется.
- Reference: 4.35 с (±0.15) PCM_16 44.1 кГц моно; короткая запись не попадает;
  при негодных записях старый файл побайтово тот же, временных файлов нет;
  48 кГц пересчитывается.
- Контроллер: 5 с сохраняются как `take_01.wav`; 0.16 с и тишина — нет;
  неудачная запись не трогает предыдущий дубль; отчёт содержит «7.5».

Полный набор: 321 тест, `OK (skipped=1)`.

### Что не проверено

- Запись 5–10 с живой речи с микрофона и прослушивание — **BLOCKED**: нет
  говорящего у микрофона в этой сессии.
- Страница «Голоса» глазами — только offscreen-загрузка QML.

### Следующий этап

Этап 4 — аудиотракт и захват собеседника (`specs/004-audio-capture-reliability`).

---

## ЭТАП 4 — АУДИОТРАКТ И ЗАХВАТ

**Статус: PASS (автоматически), живой Discord/игра — BLOCKED**

**Базовый commit:** `09ea29f`

### Проверка заявленных рисков (по коду)

| Риск из ТЗ | Факт |
|---|---|
| `set_capture_device` без `_loopback_capture` | подтверждён: `AttributeError` |
| `_refresh_capture_devices` сбрасывает выбор | подтверждён: `current(0)` всегда |
| `get_capture_devices(mode)` меняет режим | подтверждён: `capture_mode.set(mode)` |
| `stop_capture` при снятом флаге | подтверждён: поток оставался жить |
| жёсткий клип в `_emit_chunk` | **не подтверждён**: метода нет, смесь идёт через `_soft_limit`; клип был из-за асимптоты 1.0 |
| UI использует legacy `_toggle_incoming` | подтверждено: новый UI не управляет захватом, это делает окно настроек/legacy; переписывать не стал |

### Что изменено

- `_capture_entries(mode)` — чистый список устройств; `get_capture_devices`
  больше не меняет режим, `_refresh_capture_devices` сохраняет выбор по имени
  и не подменяет пропавшее устройство.
- `workspace/last_capture.json` — режим и имя устройства; восстановление
  после перезапуска по имени (индекс мог измениться).
- `set_capture_device` → `(ok, message)`, без падения без захвата.
- `stop_capture` останавливает поток и при снятом флаге.
- `LIMIT_CEILING = 0.98` в `_soft_limit`.

### Замер лимитера (2 с, 48 кГц, `outgoing_ru.wav` нормирован)

| Сигнал | peak вход | peak выход | отсчётов ≥0.9999 | клип int16 |
|---|---|---|---|---|
| тон ×1 | 0.300 | 0.300 | 0 | 0 |
| тон ×4 | 1.200 | 0.980 | 0 | 0 |
| тон ×8 | 2.400 | 0.980 | 0 (было 61 680) | 0 (было 45 360) |
| речь ×4 | 1.445 | 0.980 | 0 (было 155) | 0 |
| `outgoing_ru.wav` ×4 | 3.800 | 0.980 | 0 (было 4 019) | 0 (было 1 584) |

Тихая часть ниже порога не меняется побитово — лимитер не нормализует всю
реплику по пику.

### Проверки

| Команда | Результат |
|---|---|
| `tests.test_incoming_capture` | 29 тестов, OK |
| `tests.test_audio_limiter` | 5 тестов, OK |
| `tools/live_path_check.py` | 5/5 PASS (потери, микрофон+перевод, duck, очистка, предел очереди 30 с) |
| Полный набор | 327 тестов, OK (skipped=1) |
| `compileall app tools tests` | exit 0 |
| `app/qtapp/test_launch.py` | QML OK |

### Что не проверено

- Живой Discord и игра со вторым участником — **BLOCKED**.
- Реальный Stereo Mix / CABLE Output в этой сессии не захватывался: проверены
  API и синтетический тракт, не физическое устройство.
- Поведение AGC Discord после смены потолка лимитера не прослушивалось.

### Следующий этап

Этап 5 — воспроизводимый установщик для тестеров
(`specs/005-reproducible-tester-installer`).

---

## ЭТАП 5 — ВОСПРОИЗВОДИМЫЙ УСТАНОВЩИК

**Статус: PASS (сборка, свежесть, установка/удаление), чистая Windows — BLOCKED**

**Базовый commit:** `7006312`

### Что было

Рецепт из шести ручных шагов; 28.11 шаг с пересборкой exe пропустили.
`--check` на старом артефакте это доказал:

```
в SFX устаревший exe: 7696c91b… != bb670a40…
SFX 6 065 953 059 Б, изменён 2026-11-24 13:46
```

### Что сделано

`tools/build_installer.py` — одна команда: PyInstaller ONEDIR →
`steam_package.py --verify` → `setup.exe`/`Uninstall.exe` → payload
(`app/` жёсткими ссылками, `engine/` переименованием) → `checksums.json` →
релизный гейт → SFX во временный файл → проверка свежести → установка в temp.

Прежний SFX подменяется только после проверки; ошибка на любом шаге оставляет
его нетронутым.

### Найден и исправлен дефект установщика

Первый же прогон `--install-test` упал на живом дефекте: `setup_beta.py`
печатал «→» и падал с `UnicodeEncodeError` на консоли cp1251 — **после**
копирования движка, код 1, без записи `install.json` и ярлыков. То есть у
тестировщика на русской Windows установка завершалась ошибкой. Стрелки
заменены на `->`, stdout/stderr переведены в `errors="replace"`; то же в
`uninstall.py`.

### Артефакт

| | |
|---|---|
| Файл | `04-СБОРКИ-ДЛЯ-ТЕСТЕРОВ/Auraloom-Setup-Beta.exe` |
| Размер | 6 561 453 712 Б (6,11 ГиБ) |
| SHA-256 | `3615fdf34f192a1bfa8bae609b740a5793e00208a610d8f92dd1175923b6ee97` |
| `app/Auraloom.exe` | 197 473 854 Б, SHA `bb670a40…` |

### Проверки (фактические)

| Проверка | Результат |
|---|---|
| `build_installer.py --install-test` | PASS, установка/удаление в temp |
| `--check` на старом SFX | FAIL: exe `7696c91b…` ≠ бандл `bb670a40…` (верно) |
| `--check` на новом SFX | PASS: exe внутри = `checksums.json` = собранный |
| `ci_release_gate.py --bundle payload/app` | PASS 4/4 (apache-default, xtts-gate, steam-marker, no-xtts-weights) |
| `steam_package.py --verify` | PASS (портативный Python, torch/CUDA) |
| Установка: SHA установленного exe | совпал с `checksums.json` |
| `Uninstall.exe --silent` | приложение и engine удалены, `workspace/profile.keep` сохранён |
| Раскладка payload | `engine/python/Lib/site-packages` пуст, пакеты только в `engine/Lib/site-packages` |

### Что не проверено

- Двойной щелчок по SFX и ярлыки на **чистой** Windows — BLOCKED, машины/VM
  нет.
- `--verify` проверяет импорт torch на этой машине (RTX 5080); поведение без
  CUDA не проверялось.
- Установщик не подписан: SmartScreen будет предупреждать.

### Следующий этап

Этап 6 — чистый профиль и первый запуск (`specs/006-clean-profile`).

---

## ЭТАП 6 — ЧИСТЫЙ ПРОФИЛЬ И ПЕРВЫЙ ЗАПУСК

**Статус: PASS (первый запуск), модели на чистом профиле — вне проверки**

**Базовый commit:** `eae1904`

### Что сделано

`tools/first_run_smoke.py`: копирует exe в путь с пробелами и кириллицей
(`…\Проверка Auraloom\`), подставляет пустой `LOCALAPPDATA`, запускает в
offscreen, проверяет, что процесс жив, в выводе нет `Traceback` /
`ModuleNotFoundError` / `ImportError: DLL load failed`, и что `workspace`
создан. Затем повторяет запуск с тем же профилем.

### Результат

```
путь запуска: C:\...\auraloom_clean_...\Проверка Auraloom
чистый LOCALAPPDATA: C:\...\auraloom_clean_...\LocalAppData
первый запуск: PASS — ok
повторный запуск: PASS — ok
PASS: чистый профиль, путь с пробелами и кириллицей
```

`workspace/logs/tools_update.log`:

```
10:30:39 frozen=True … обновлено=119 удалено=0     (первый запуск)
10:31:10 frozen=True … обновлено=0 удалено=0       (повторный)
```

`startup.txt` фиксирует оба запуска. Профиль в `%TEMP%` после проверки удалён.

### Побочная находка

`Auraloom.exe` запускает дочерний `Auraloom.exe` (отвязка от консоли).
`Popen.terminate()` убивал только родителя, и проверка оставляла сироту —
исправлено: дерево снимается `taskkill /PID … /T /F`, пока родитель жив.
После исправления `Get-Process Auraloom` = 0.

### Что не проверено

- Загрузка моделей на чистом профиле — **UNVERIFIED**: это гигабайты и сеть.
- Чистая Windows/VM — **BLOCKED**.

### Следующий этап

Этап 7 — диагностика и preflight (`specs/007-preflight-diagnostics`).

---

## ЭТАП 7 — PREFLIGHT И ДИАГНОСТИКА

**Статус: PASS (CLI, отчёт, тесты)**

**Базовый commit:** `451c7a2`

### Что сделано

- `app/preflight.py`: проверки окружения без GUI и без изменений на диске.
- `tools/preflight.py`: CLI со статусами, `--json`, `--no-engine`; код 1 при
  `FAIL`.
- `app/reports.py`: в zip отчёта добавлен `preflight.json` (без импорта torch,
  чтобы сборка отчёта не ждала и не падала).

| Проверка | FAIL | WARN |
|---|---|---|
| движок / Python движка / site-packages | нет движка или он неполный | — |
| импорт torch | не импортируется | — |
| запись в workspace | нет прав | — |
| место на диске | <3 ГБ | 3–10 ГБ (мало для моделей) |
| виртуальный кабель | — | не установлен |
| устройства ввода | — | микрофона нет |
| другие экземпляры | — | приложение уже запущено |

### Фактический прогон

```
PASS engine     C:\Users\cyril\AppData\Local\Auraloom\engine\Scripts
WARN app        запущено не из бандла (исходники)
PASS torch      2.11.0+cu128 True
PASS workspace  запись разрешена: …\Auraloom\workspace
PASS disk       127.9 ГБ свободно
PASS cable      устройств кабеля: 2
PASS devices    устройств ввода: 18
PASS instance   других экземпляров нет
итог: WARN
```

Найдено по ходу: первая версия считала venv-раскладку движка «неполной»
(`engine/python/python.exe` есть только в бандле) — добавлено распознавание
`engine/Scripts/python.exe`.

### Проверки

| Команда | Результат |
|---|---|
| `tools/preflight.py --no-engine` | WARN, код 0 |
| `tools/preflight.py` | torch `2.11.0+cu128 True` |
| `tests/test_preflight.py` | 10 тестов, OK |
| отчёт `reports.collect()` | в zip есть `preflight.json` |
| полный набор | 342 теста, OK (skipped=1) |

### Что не проверено

- Ветка «кабель не установлен» — **UNVERIFIED**: здесь VB-Cable установлен.
- Проверка на машине без CUDA — **UNVERIFIED**.

### Следующий этап

Этап 8 — релизная готовность (`specs/008-release-readiness`).

---

## ЭТАП 8 — РЕЛИЗНАЯ ГОТОВНОСТЬ

**Статус: PASS (автоматическая часть), ручные сценарии — BLOCKED**

**Базовый commit:** `9513aca`

### Финальный артефакт

| | |
|---|---|
| Установщик | `04-СБОРКИ-ДЛЯ-ТЕСТЕРОВ/Auraloom-Setup-Beta.exe` |
| Размер | 6 561 455 596 Б (6,11 ГиБ) |
| SHA-256 | `55d5c4e248db8ad735f33db827c2749b3f3286993e852a98bb975bbb207a01b5` |
| Внутри | `app/Auraloom.exe` 197 473 501 Б, SHA `e7fb7d47538402b24c65b82780b58943889f24e6bd25c8e348efaf960f560dea`; движок с torch 2.11.0+cu128 |
| Инструкция | `README_BETA.txt` (preflight, отчёт с `preflight.json`) |

### Финальный прогон (всё на этом артефакте)

| Проверка | Результат |
|---|---|
| `build_installer.py --check` | PASS: exe внутри SFX = `checksums.json` = собранный |
| `build_installer.py --install-test` | PASS: установка в temp, SHA сошёлся, `workspace` сохранён при удалении |
| `unittest discover -s tests` | 342 теста, OK (skipped=1) |
| `compileall app tools tests beta_installer` | exit 0 |
| `tools/live_path_check.py` | 5/5 PASS |
| `tools/first_run_smoke.py` | PASS (два запуска, путь с кириллицей) |
| `tools/preflight.py --no-engine` | WARN — только «не из бандла» в исходниках |
| `tools/ci_release_gate.py --bundle` | PASS 4/4 (59 463 файла, весов XTTS нет) |
| `app/qtapp/test_launch.py` | QML OK |
| `Get-Process Auraloom` после проверок | 0 |

### Что остаётся человеку

| Сценарий | Статус | Почему |
|---|---|---|
| Перевод в живом Discord с собеседником | **BLOCKED** | нужен второй человек |
| Микрофон/Stereo Mix на реальном железе | **BLOCKED** | нет доступа к устройствам в сессии |
| Установка двойным щелчком на чистой Windows, ярлыки | **BLOCKED** | нет VM/второй машины |
| Загрузка моделей на чистом профиле | **UNVERIFIED** | сеть и гигабайты |
| Поведение AGC Discord после смены потолка лимитера | **UNVERIFIED** | нужно услышать |
| Установка без CUDA | **UNVERIFIED** | нет такой машины |

### Сводка по этапам

| Этап | Что | Коммит | Статус |
|---|---|---|---|
| 0 | baseline: тесты, окружение, артефакты | `ce9d2c2` | PASS (зафиксированы 4 FAIL + 1 ERROR) |
| 1 | целостность перевода: батчи, partial, кэш, UI-счётчик | `c0a997b`, `68afb26` | PASS |
| 2 | тесты: пять красных тестов, группы, CI | `c6a36ac` | PASS |
| 3 | образец голоса: только пригодные записи, атомарный файл, минимум 1 с | `09ea29f` | PASS (микрофон — BLOCKED) |
| 4 | аудиотракт: захват, устройства, stop, потолок лимитера 0.98 | `7006312` | PASS (живой Discord — BLOCKED) |
| 5 | установщик одной командой, доказанная свежесть, дефект cp1251 | `eae1904` | PASS (чистая Windows — BLOCKED) |
| 6 | чистый профиль, путь с кириллицей, повторный запуск | `451c7a2` | PASS (модели — UNVERIFIED) |
| 7 | preflight и `preflight.json` в отчёте | `9513aca` | PASS |
| 8 | финальные проверки, инструкция тестеру, сводка | этот коммит | PASS (ручное — BLOCKED) |

### Готовность

Продукт **готов к передаче тестеру** в объёме автоматических проверок:
установщик собран из текущего кода, его содержимое доказано SHA-256,
установка и удаление проверены, первый запуск на пустом профиле проходит,
preflight объясняет нехватку окружения, отчёт поддержки содержит результат
проверок.

Не готово и не может быть закрыто в этой сессии: живой перевод в Discord с
собеседником, реальный микрофон/кабель на другом железе, чистая Windows,
загрузка моделей на пустом профиле, установка без CUDA. Это отмечено как
`BLOCKED`/`UNVERIFIED`, а не как выполненное.
