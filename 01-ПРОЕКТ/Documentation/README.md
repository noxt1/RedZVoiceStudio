# Auraloom — документация (точка входа)

Единая точка входа в документацию проекта **Auraloom** — локального
Windows-приложения для игрока RP-сервера RedZ (RedM/FiveM): звуковая панель,
живой перевод голоса и Voice Studio.

| Поле | Значение |
|---|---|
| Дата сверки | **2026-12-11** |
| Ветка этого документа | `docs/auraloom-gpt-handoff-2026-12-11` |
| База ветки | `integration/stage5-full-pipeline-validation-2026-12-11` @ **`58b81936b7b923891015b1657578f863d42cb01f`** (Stage 5) |
| `main` | **`9fc19e499c0b03758f12fd04cb092099884f1f98`** (2026-11-14) — не изменялся, не содержит материалов Stage 1–5 |
| Версия приложения в коде | **`2026.12.10-rc5.13`** (`01-ПРОЕКТ/app/branding.py`) |
| Полный тестовый набор | **BLOCKED** по R-03: 2 прогона OK (1 412 тестов, 1 skip), 3 падения `0xC0000005` из 5 попыток (`experiments/stage5_full_pipeline_validation/TEST_RESULTS.md`) |
| Продуктовая готовность | **не production-ready**: физический T7 не подтверждён, R-03 открыт, цели задержки не достигнуты, человеческий quality gate не пройден |

> **Смена нумерации.** «Stage 1–5» в этой документации — это интеграционная
> цепочка стримингового движка (Stage 1 prefix-прототип → Stage 5 полный
> конвейер). «Stage 0–7» в [ROADMAP.md](ROADMAP.md) — это продуктовые этапы
> Auraloom (от стабилизации до коммерческой готовности). Это **две разные
> нумерации**; совпадающие номера не означают одно и то же. Например, Stage 4
> цепочки (Zonos runtime integration) ≠ Stage 4 ROADMAP (собственная голосовая
> модель, `NOT STARTED`).

> **История.** Предыдущая версия этого README (сверка 2026-12-08, ветка
> `docs/project-audit-2026-12-08`, HEAD `f006de6`) сохранена в Git-истории
> (последний коммит, менявший файл, — `2c90e5c`) и не удаляется. Её числа
> (933 теста, HEAD `f006de6`) устарели относительно Stage 5 и не повторяются
> здесь как текущие.

---

## A. Назначение продукта

Auraloom — самостоятельный локальный голосовой переводчик для RedM/FiveM,
Discord и игр: переводит речь в реальном времени, сохраняя голос игрока
(корневой [README.md](../../README.md), [PRODUCT_SPECIFICATION.md](PRODUCT_SPECIFICATION.md)).

**Решаемые задачи** (Documentation README 2026-12-08, раздел «Назначение»; [FEATURE_PARITY.md](FEATURE_PARITY.md)):

1. **Звуковая панель** — готовые испанские реплики (RedZ), озвученные голосом
   пользователя, с доставкой в голосовой канал игры (серверный ресурс,
   VB-CABLE или локальный плеер).
2. **Живой перевод** — исходящая речь: «говоришь по-русски → собеседник
   слышит твой голос на испанском»: faster-whisper (ASR) → opus-mt (MT) →
   TTS-движок. Входящая речь: WASAPI loopback → ASR → MT на русский →
   озвучка в наушники, не мешая звуку игры.
3. **Voice Studio** — запись образца голоса, reference, профили, дубли,
   сравнение, озвучка произвольного текста.

**Сценарии**: RP-сервер RedM/FiveM, Discord, одиночные игры; PTT и
непрерывный режим; звуковая панель; входящий перевод (`ARCHITECTURE.md` §1,
`PRODUCT_SPECIFICATION.md`).

**Направления перевода**: основные пары в живом тракте — RU→ES (исходящая) и
ES→RU (входящая); установленные MT-пары подключаются по языку. Коды языков
интерфейса, встречающиеся в коде: `es`, `en`, `it`, `ow`
(`01-ПРОЕКТ/app/translate.py:70`, `01-ПРОЕКТ/app/qtapp/app_state.py:1090`);
язык собеседника: `auto`/`es`/`en`/`it`/`ru` (`ARCHITECTURE.md` §3). Точный
перечень установленных пар у каждого пользователя свой — это каталог моделей,
а не константа кода.

**Режимы**: Fast / Balanced / Quality / Manual (`ARCHITECTURE.md` §3.1:
разный ASR-вариант, compute type, beam и параметры чанков TTS). Режим никогда
не скачивает модели сам.

**Принцип «локально»**: основной голосовой тракт считается на машине
пользователя после установки моделей. Продукт **не полностью офлайн**:
модели скачиваются при первом запуске, каталог моделей обновляется с
Hugging Face, а перевод своей фразы в legacy-интерфейсе использует
неофициальный Google-endpoint (`01-ПРОЕКТ/app/translate.py:42-43`,
корневой README строки 7–12).

**Пользовательские данные** хранятся в `%LOCALAPPDATA%\Auraloom\`
(`workspace`, `engine`, `components`; `ARCHITECTURE.md` §7):
настройки, профили голоса, свои фразы, логи. Кэш моделей по умолчанию —
`C:\Users\<user>\.cache\huggingface\hub` (`tools/model_registry.py:417-434`).
Внешние тяжёлые артефакты и исследовательские данные живут на `B:`
(см. [REPOSITORY_TREE.md](REPOSITORY_TREE.md)).

---

## B. Архитектура

Полная карта: [ARCHITECTURE.md](ARCHITECTURE.md). Ниже — сводка с статусами
`IMPLEMENTED` / `PARTIAL` / `PLANNED` / `RESEARCH ONLY`.

### B.1 Компоненты и границы ответственности

```
GUI (Python 3.14): PySide6 6.12 + QML (app/qtapp)
  AppState, LiveEngine, VoiceController, models
      │  JSON-lines через stdin/stdout (IPC v3)
      ▼
engine (Python 3.12): tools/live_translate.py
  faster-whisper (ASR) → opus-mt (MT) → TTS backend
  + synth_scheduler.py (M3 worker), _TtsGate, engine_lock
```

| Слой | Модули | Ответственность | Доказательство |
|---|---|---|---|
| UI | `app/qtapp/qml/**` | отрисовка, ввод, навигация; без бизнес-логики | `ARCHITECTURE.md` §2 |
| Presentation-мост | `app/qtapp/app_state.py`, `live_engine.py`, `voice_controller.py`, `models.py` | свойства/слоты/сигналы QML, состояния, валидация | §2 |
| Ядро | `studio_core.py`, `studio_paths.py`, `prompt_library.py`, `voice_prompts.py` | запись, reference, раскладка, профили | §2 |
| Аудио | `mic_bridge.py`, `wasapi_loopback.py`, `incoming_tts.py`, `cable.py`, `audiodev.py`, `acoustic.py` | устройства, маршрутизация, захват | §2, §6 |
| Интеграции | `live_client.py`, `translate.py`, `hotkeys.py` | IPC, текстовый перевод, хоткеи | §2 |
| TTS | `tools/tts_backends.py` | единый контракт движков, reference-адаптер, метрики | §3.3 |
| Legacy UI | `voice_studio.py`, `ui/**` | старый Tk-интерфейс, сохранён | §2 |

Границы, которые нельзя нарушать: GUI **не импортирует torch**
(`auraloom.spec` excludes, `ARCHITECTURE.md` §1); ровно одна TTS-модель в
памяти (`_TtsGate`, §3.3); сборка остаётся ONEDIR из-за LGPLv3 Qt
([AGENTS.md](../../AGENTS.md) §4).

### B.2 Потоки данных

- **Исходящая речь**: микрофон → `LiveEngine` capture (`SR_REC = 44100`,
  `BLOCK_SEC = 0.05`, VAD `SILENCE_END = 0.6`; `01-ПРОЕКТ/app/qtapp/live_engine.py:37-39`)
  → IPC `translate` (`seq`, `sr`, `pcm`) → engine: ASR → MT → TTS →
  `chunk`-события → GUI `_play_queue` → устройство (CABLE или наушники).
- **Входящая речь**: WASAPI loopback (`app/wasapi_loopback.py`) → IPC `peer`
  → ASR/перевод → `peer_text`/`incoming_speak` → `incoming_chunk` →
  входящая очередь или монитор (`MicBridge.push_incoming_pcm`).
- **Звуковая панель**: `speak` → engine TTS → `chunk` → выход.
- **Voice Studio**: своя запись/reference → engine `set_tts`/`speak`.

### B.3 Жизненный цикл приложения и движка

```
STOPPED ──start──► LOADING ──ready──► READY ──stop──► STOPPING ──► STOPPED
                      │                 │
                      └──── error ──────┴──► ERROR ──start──► LOADING
```

(`ARCHITECTURE.md` §4). Источник истины — `LiveEngine._state`; в QML через
`AppState.syncEngineState`. Прогрев идёт внутри `LOADING` до `ready`.
`stop()` отправляет `unload` и `quit` до завершения процесса, затем
`terminate()` (8 с) / `kill()`. Смерть процесса движка — EOF в stdout →
`ERROR`, следующий `start()` поднимает заново. Поколение процесса
(`_proc_gen` в `LiveTranslator`) не даёт остаткам старого движка опрокинуть
новый (`ARCHITECTURE.md` §3).

### B.4 Взаимодействие ASR / MT / TTS / Audio Output

В движке ASR, MT и TTS идут последовательно в одном рабочем потоке
(`synth_scheduler.py`, `Engine.engine_lock`, D-31 в [DECISIONS.md](DECISIONS.md)).
Воспроизведение принадлежит GUI: `MicBridge` (исходящий звук + монитор) и
`LiveEngine` (`_play_queue`, `_incoming_q`) с ограниченными PCM-очередями и
`SinkLedger` ([ARCHITECTURE.md](ARCHITECTURE.md) §6, D-32). ACK-телеметрия
идёт обратно по IPC (`app/playback_ack.py`, `_AckInbox`), но **потребителя
решений у ACK пока нет** (NA-08).

### B.5 Управление моделями и кэшем

- `tools/model_registry.py`: `hf_hub_dir()`, `snapshot_complete()` (нужны
  `config.json` + ненулевые веса), `snapshot_dir()` предпочитает `refs/main`,
  `snapshot_problem()` объясняет пробелы (`model_registry.py:595-683`).
- `download_model.py`: загрузка из официальных HF-репозиториев с прогрессом;
  частичные загрузки возможны при отмене (NIGHT_ASR_MT_AUDIT §7).
- Переключение TTS: `set_tts` → выгрузка старого (`unload` → `gc` →
  `empty_cache`) → загрузка → прогрев → `tts_ready`; в `LOADING`/`WARMING`
  синтез не отправляется (`ARCHITECTURE.md` §3.3).
- Языковые пакеты: `packs` / `pack_install` / `pack_remove` / `pack_verify`.

### B.6 Обработка ошибок и восстановление

- `operation_error` отделён от `error`: ошибка одной фразы не роняет IPC и
  модели (`ARCHITECTURE.md` §3.4).
- Ошибки движка → `ERROR` + тост; повторный запуск разрешён (§10).
- Падения GUI пишутся в `workspace/logs/gui_crash.log`; битый JSON настроек
  не роняет приложение (§10).
- Установка/обновление компонентов: транзакции с backup и откатом;
  провал health check → rollback `RESTORED`
  (`Documentation/AUDIT/COMPONENT_LIFECYCLE_STABILIZATION_REPORT_2026-12-07.md`).
- Диагностика: ZIP с очищенными событиями и `report.json`
  (`report_schema_version = 2`) (`ARCHITECTURE.md` §3.4).

---

## C. Runtime-контракты

Источник канонических определений: [ARCHITECTURE.md](ARCHITECTURE.md) §3–§6,
[REPORTS/STAGE_1_ZONOS_PREFIX_STREAMING.md](REPORTS/STAGE_1_ZONOS_PREFIX_STREAMING.md) §C,
[REPORTS/STAGE_3_M1_1_STREAMING_READINESS.md](REPORTS/STAGE_3_M1_1_STREAMING_READINESS.md),
[REPORTS/WAVE2_CANCELLATION_SPEC.md](REPORTS/WAVE2_CANCELLATION_SPEC.md),
[DECISIONS.md](DECISIONS.md) D-26…D-38.

### C.1 IPC-контракт (JSON-lines, v3)

Команды GUI → движок: `load`, `lang`, `peer_lang`, `liveliness`, `translate`,
`peer`, `incoming_speak`, `speak`, `unload`, `quit`, `set_tts`, `tts_status`,
`mode`, `stats`, `catalog`, `packs`, `pack_install`, `pack_remove`,
`pack_verify`; план управления: `ping`, `ack`, `cancel`, `stop`, `shutdown`,
`health`, `status` (`ARCHITECTURE.md` §3; `01-ПРОЕКТ/tools/live_translate.py:4986`).

События движок → GUI: `boot`, `ready`, `state`, `text`, `peer_text`, `lang`,
`peer_lang`, `chunk`, `done`, `incoming_chunk`, `incoming_done`, `unloaded`,
`error`, `mode`, `peer_partial`, `metrics`, `stats`, `catalog`, `download`,
`packs`, `pack`, `tts_state`, `tts_ready`, `tts_error`; аддитивные Stage 3:
`cmd_accepted`, `cmd_done`, `busy`, `cancel_receipt`, `diag`, `ack`
(`ARCHITECTURE.md` §3; D-31, D-34).

Контракт аддитивный: старый GUI игнорирует новые события. `request_id`
уникален на операцию; ACK не отображается на новую операцию (registered
barrier, D-31/D-33).

### C.2 Последовательность обработки аудио

1. Захват: `SR_REC = 44100` (`live_engine.py:37`), блоки 50 мс
   (`BLOCK_SEC = 0.05`, `:38`).
2. VAD: речь считается начатой по блоку, где выставлен `_cont_has_speech`;
   endpoint — после `SILENCE_END = 0.6` с тишины (`:39`, `:1819`).
3. Сегмент уходит в IPC `translate`; ASR работает на 16 кГц
   (`SR_ASR`), TTS выдаёт 24 кГц (`SR_TTS`) (`ARCHITECTURE.md` §6).
4. MT — текст; TTS — чанки; чанки через `chunk`-события попадают в
   `_play_queue`/`_incoming_q`.
5. Playback: ресемплинг в частоту устройства (линейная интерполяция;
   на входящем пути с переносом фазы), callback копирует в `outdata`,
   `SinkLedger.note_take` считает `played_ms`.
6. Incoming: поток открывается на поддерживаемой устройством частоте,
   очередь ресемплится, `stop/close` никогда не вызывается под
   `_incoming_lock` (`ARCHITECTURE.md` §6.4).

### C.3 Состояния операций

- FSM движка: `STOPPED / LOADING / READY / STOPPING / ERROR` (§B.3).
- Для синтеза: команда принята (`cmd_accepted`) → старт рабочего
  (`started_ts`) → отмена при необходимости (`cancel_signal_ts`) →
  завершение (`cmd_done`); поля времени раздельные (D-31).
- TTS lifecycle: `LOADING`/`WARMING`/`READY` публикуются через
  `tts_state`/`tts_ready`/`tts_error`; попытки смены помечены поколением
  `_tts_seq` (старая загрузка не объявляет READY).

### C.4 Отмена

Слои отмены (факты из кода, NIGHT_ARCHITECTURE_AUDIT §3):
`Engine.gen` (`tools/live_translate.py:1336,1672`), набор `_incoming_cancel`
(`:1252,3458`), `_TtsGate` (`:1132`), `CancelToken` планировщика
(`tools/synth_scheduler.py:39`), GUI floor/cancel Event
(`app/qtapp/live_engine.py:296,321,3443`), контрактный (не подключённый)
`CancellationManager` (`auraloom_stream/core/cancellation.py:121`).

**Единого владельца отмены входящего TTS нет** (NIGHT_ARCHITECTURE_AUDIT §3):
stop-путь вызывает несуществующий `engine._incoming_seq`
(`live_translate.py:5056-5064`), `_incoming_jobs` не очищается (NA-03).

### C.5 Потоки и завершение процессов

GUI-потоки: main/Qt, `_read_loop`, `_read_err`, `auraloom-segment`,
`auraloom-incoming-drain`, PortAudio callbacks, таймеры (`_poll_timer`,
`_level_timer`, `_hold_timer`, `_duck_timer`, `_watchdog`;
`ARCHITECTURE.md` §5, NIGHT_R03 §3). Движок: main IPC-цикл + synth worker +
incoming worker. Завершение: `stop()` шлёт `unload`/`quit`, затем
`terminate()` 8 с / `kill()`; Stage 5 добавил join сегментного и drain-потока
(`58b8193`, `R03_ROOT_CAUSE.md` §2).

### C.6 Правила синхронизации

- `Engine.engine_lock` (RLock) сериализует доступ к движку; главный цикл
  берёт с таймаутом 50 мс и отвечает `busy`, а не ждёт (D-31).
- Playback: `_play_lock`, `_incoming_lock`; запрещено останавливать/закрывать
  поток под замком (Stage 3 шаг 5, `ARCHITECTURE.md` §6.4).
- Очереди ограничены по длительности/элементам/возрасту с явными политиками
  (CAPTURED drop-oldest, TTS backpressure, CONTROL reject; D-32). Монитор
  использует drop-oldest для тех же TTS-данных (NA-07).
- Аудио-callback не делает I/O, не берёт тяжёлых замков и не ждёт (D-32).

### C.7 Измеримые метки времени

Каноническая таблица Stage 1 (`STAGE_1_ZONOS_PREFIX_STREAMING.md` §C):
T0 полный текст получен, T1 текст подготовлен, T2 старт генерации,
T3 первый фрагмент доступен, T4 фрагмент декодирован, T5 в очереди
воспроизведения, T6 устройство приняло данные (первый callback, забравший
сэмплы), T7 фактический слышимый старт (**только физическое измерение**;
T6 никогда не выдаётся за T7), T8 генерация завершена, T9 воспроизведение
завершено. Stage 3 добавил T5b (порог pre-roll). ACK использует отдельные
`event_ts` / `ack_emit_ts` / `ack_receive_ts` (D-34).

**Осторожно:** Stage 5 переопределил T6 как «первый аудиофрагмент Zonos»
(`stage5_latency.py:3-6`; NA-09), хотя канон Stage 1 и ACK-контракт трактуют
T6 как принятие устройством. Сравнивать T6 между стадиями нельзя без
проверки определения.

---

## D. Модели

Лицензионные сведения: [LEGAL/README.md](LEGAL/README.md),
[LEGAL/MODEL_LICENSES.md](LEGAL/MODEL_LICENSES.md),
[LEGAL/LICENSE_DECISIONS.md](LEGAL/LICENSE_DECISIONS.md).

### D.1 Фактически используемые и проверенные модели

| Роль | Модель | Snapshot | Лицензия | Доказательство |
|---|---|---|---|---|
| ASR | `mobiuslabsgmbh/faster-whisper-large-v3-turbo` | `0a363e9161cbc7ed1431c9597a8ceaf0c4f78fcf` | MIT (Whisper CT2; LEGAL/README «Модели ASR») | `ASR_MT_E2E.md` §2, `model_inventory_summary.txt` |
| MT RU→ES | `Helsinki-NLP/opus-mt-ru-es` | `f7fd0cd65fab2ef22ff4e4e1a4237feddf0d067b` | Apache-2.0 (в группе 49 Apache; CC-BY только en-de/ru-en/zh-en, корневой README) | `ASR_MT_E2E.md` §2 |
| MT ES→RU | `Helsinki-NLP/opus-mt-es-ru` | `e49a0dcda47b…` | Apache-2.0 | NIGHT_ASR_MT_AUDIT §2 |
| TTS (продукт) | `Zyphra/ZONOS3-Mini-hf` | `e39d30df560125d9c434acd5cb0e83e4c2d64e0d` | Веса Apache-2.0; HF-код Apache-2.0 (upstream GitHub MIT) | `LEGAL/README.md`, `STAGE_1…` строка 19 |
| TTS (LM-исследование) | upstream Zonos revision | `2921b8821772b0bd10a04456863d21abf9d2f283` | Apache/MIT по слоям | `model_inventory_summary.txt`, STAGE6 protocol §4.4 |
| TTS альтернативы | Qwen3-TTS 0.6B/1.7B | — | Apache-2.0 | `LEGAL/README.md` |
| TTS альтернатива | MOSS-TTS-Realtime | — | Apache-2.0, но **исключён** решением D-03 | `LEGAL/README.md` |
| TTS опция | XTTS-v2 | — | **CPML, некоммерческая** — запрещён в commercial | `LEGAL/README.md`, `release_policy.py` |
| VAD | Silero VAD v6 ONNX (через faster-whisper 1.2.1) | — | MIT | `LEGAL/README.md` |

### D.2 Требования загрузки

- Engine venv: Python 3.12 (`%LOCALAPPDATA%\Auraloom\engine`), ставится
  `tools/setup_env.ps1`; версии зафиксированы в `requirements-engine.txt`
  (torch 2.11.0+cu128, transformers 4.57.3, faster-whisper 1.2.1,
  ctranslate2 4.8.5, sentencepiece 0.2.3, huggingface-hub 0.36.2;
  NIGHT_ASR_MT_AUDIT §5).
- В измерении Stage 5 ASR работал на CUDA fp16, MT — на CPU float32
  (`ASR_MT_E2E.md` §3). Режимы продукта используют разные compute type для ASR
  (`int8_float16` в Fast/Balanced, `float16` в Quality; `ARCHITECTURE.md` §3.1).
- Нужен локальный HF-кэш или скачивание при первом запуске; для офлайн-прогона
  `HF_HUB_OFFLINE=1` (`ASR_MT_E2E.md` §3).
- Reference-голос: WAV в профиле; для Qwen `tts_ref/<engine>_reference.wav`
  рядом с оригиналом (`ARCHITECTURE.md` §3.3).

### D.3 Правила кэширования

- Выбор snapshot: `refs/main` + полнота (`config.json` + ненулевой вес),
  `model_registry.py:595-683`.
- Симлинки HF-кэша и `.no_exist`-маркеры **не являются** отсутствующими
  весами: Stage 4 ошибочно прочитал их как «0-byte placeholders»
  (NIGHT_ASR_MT_AUDIT §3). Проверка размера должна следовать по ссылкам
  (`os.stat`/`realpath`).
- Conditioning-кэш: `ConditioningKey` содержит `text_hash`, хотя артефакт
  Zonos text-independent (Stage 4; S4-R03) — это дефект контракта, а не
  текущее поведение прода (реализация кэша не поставлена).
- Предложен guard `ModelIntegrityError` с per-file проверками
  (NIGHT_ASR_MT_AUDIT §8) — **не реализован**.

### D.4 Выбранная vs активная модель

- Каталог `ENGINE_IDS` содержит четыре id: `zonos3-mini`, `qwen3-tts-0.6b`,
  `qwen3-tts-1.7b`, `moss-tts-realtime`; `xtts` доступен только через
  `release_policy.py` после принятия CPML (`ARCHITECTURE.md` §3.3).
- Выбранная модель (`set_tts`) ≠ активная: активная публикуется движком
  (`tts_status`/`tts_ready`), ровно одна TTS-модель в памяти.

### D.5 Известные проблемы совместимости

- Ревизия Zonos: в профиле `e39d30df…` (hf) и `2921b882…` (LM); remote code
  через `trust_remote_code` требует ревью (LEGAL).
- `text_hash` в conditioning key (S4-R03).
- Upstream reference-codes conditioning импортирует `fcntl` и падает на
  Windows (S4-R08).
- ASR warmup-ошибки проглатываются (`live_translate.py:1509-1522`),
  `_model_installed` принимает любой непустой каталог (`:360-364`)
  (NIGHT_ASR_MT_AUDIT §7).
- 10.8–12 с первого инференса после (пере)загрузки модели — общий эффект всех
  режимов, не свойство prefix (`STAGE4_LATENCY_BENCHMARK.md` §3).
- Silero VAD: MIT по решению/preflight, но upstream-ревизия не закреплена
  (LEGAL/README).

---

## E. Производительность

Четыре категории **никогда не смешиваются**. Метки: `MEASURED` (измерено),
`DERIVED` (вычислено из измеренных стадий), `TARGET` (цель), `UNCONFIRMED`
(не проверено). T6 и T7 не смешиваются: T6 — устройство приняло данные,
T7 — слышимый старт.

### E.1 MEASURED

| Метрика | Значение | Условия | Источник |
|---|---|---|---|
| TTFA prefix (Stage 4) | **284,98 мс P50**, 538,60 P90 | 180 warm-прогонов, RTX 5080 | `STAGE4_LATENCY_BENCHMARK.md` §2 |
| TTFA baseline (Stage 4) | 2 447,93 мс P50 | те же фразы/seed | там же |
| TTFA prefix по бакетам | 193,20 / 284,98 / 524,05 мс | short/medium/long, N=45 | там же |
| TTFA prefix (Stage 3 A/B) | 307 /306 /316 мс P50 | Stage 3 корпус | `PROJECT_STATUS.md` |
| TTFA baseline (Stage 3 A/B) | 986 / 1744 / 3465 мс | там же | там же |
| Acoustic T7 prefix | **1448,6 / 1397,9 / 1479,2 мс P50** | Station Max → fifine, 166/180 детекций | `STAGE3_1_FINAL_REPORT.md` §2 |
| Acoustic T7 baseline | 2321,1 / 3032,7 / 4848,6 мс | там же | там же |
| T6−T5b (VB-CABLE) | 16,6–25,7 мс P50 (prefix 16,6–17,7) | реальное устройство, Stage 3.1 | `STAGE3_1_FINAL_REPORT.md` §3 |
| T6 first take (Stage 4) | 255,61 мс P50, 321,18 P90 | CABLE, n=5 | `STAGE4_PLAYBACK_AND_T7_REPORT.md` §1 |
| ASR | **216,1 мс P50 / 303,3 P90 / 325,8 P95** | large-v3-turbo CUDA fp16 | `ASR_MT_E2E.md` §4 |
| MT | **139,0 / 375,4 / 454,3 мс** | opus-mt-ru-es CPU | там же |
| ASR+MT последовательно | **360,7 / 673,2 / 787,4 мс** | 11 стимулов ×3 | там же |
| WER/CER | **0** | TTS-рендеры, не полевая речь | там же |
| VAD endpoint (T2) | **670 мс P50**, 600–770 | реальный callback продукта, 12 прогонов | `VAD_LATENCY_ANALYSIS.md` |
| Pre-roll A/B underruns | 0 мс: 65; 100: 5; 150: 9; **250: 0**; 500: 0 | 3 запроса на размер, CABLE | `AUDIO_PREROLL_UNDERRUN.md` |
| Request → first device take | 248,5 / 611,1 / 610,4 / **760,7** / 1018,6 мс | 0/100/150/250/500 мс pre-roll | там же |
| Потеря/дубли чанков | 0 во всех конфигурациях | pushed = consumed = 285 180 | `results/playback_preroll.json` |
| Память Zonos | cold load P50 1137 мс; пик VRAM ~6,3 ГБ; +288 МБ VRAM и +574 МБ RSS после 5 циклов | RTX 5080 16 ГБ | `MEMORY_STABILITY.md` |
| Полный тестовый набор | 1 412 тестов OK (1 skip) — 2 из 5 прогонов; 3 падения R-03 | Python 3.14.7 / PySide6 6.12 | `TEST_RESULTS.md` §1 |

### E.2 DERIVED

| Метрика | Значение | Как получено | Источник |
|---|---|---|---|
| Конец речи → T6, short/medium/long | **1 301,5 / 1 208,6 / 1 581,1 мс P50** | сумма измеренных стадий в разных интерпретаторах | `LATENCY_BUDGET.md` |
| Слышимый старт от конца речи | ~2,4 с (Station Max) / ~1,7 с (CABLE) | VAD+ASR+MT+TTS+pre-roll+route | NIGHT_STREAMING_LATENCY_RESEARCH §5 |
| Вклад маршрута T7−T6 | ~1,0 с | Stage 3.1 acoustic | `STAGE3_1_FINAL_REPORT.md` |

Это **не** single-process E2E: на стенде нет интерпретатора с ASR+MT+ZONOS
одновременно (`LATENCY_BUDGET.md` §«Why this is not a single-process E2E»).

### E.3 TARGET (цели, не результаты)

| Цель | Статус | Источник |
|---|---|---|
| P50 ≤ 500 мс, P90 ≤ 700 мс, ~1 с приемлемо | **NOT MET** | `ROADMAP.md` Stage 5; `LATENCY_BUDGET.md` |
| T0→T6 ~300 мс (исследовательская) | **NOT MET** — только VAD endpoint 670 мс | `LATENCY_BUDGET.md` |
| Physical T7 value | **UNVERIFIED** | `PHYSICAL_T7_VALIDATION.md` |

### E.4 UNCONFIRMED

- T7 на наушниках владельца и на реальном игровом маршруте (R-07).
- Одно-процессный E2E со всеми стадиями.
- Реальный underrun на продуктовом пути: Stage 4/5 harness подаёт 44,1 кГц PCM
  в 48 кГц sink без ресемплинга, счётчики приблизительные
  (NIGHT_STREAMING_LATENCY_RESEARCH §3.6).
- Любое утверждение «< 500 мс» **никогда не подтверждалось физическим
  измерением**; 500 мс — недостижимо при текущих стадиях, и тем более без T7.
- Качество (естественность, акцент, похожесть голоса) — Stage 6, не измерено.

### E.5 Противоречия и устаревшие числа (зафиксированы явно)

- **Старый Documentation README** (2026-12-08) указывал HEAD `f006de6`,
  933 теста и ветку `docs/project-audit-2026-12-08`. Факт на 2026-12-11:
  HEAD `58b8193`, 1 412 тестов (2/5 прогонов), ветка Stage 5. Старые числа
  историчны и не переписаны, а заменены этой точкой входа.
- **Корневой README** описывает тестовую сборку `2026.12.02-rc4`, а код
  `app/branding.py` — `2026.12.10-rc5.13`. Число сборки в корне устарело.
- **Ночной NIGHT_STREAMING_LATENCY_RESEARCH §3.6** приводит для Stage 5
  playback другие числа (85/38/26/17 underrun; chunk loss 4410/4410/22050;
  T6 476/449/573 мс), чем коммитнутый `results/playback_preroll.json`
  (65/5/9/0/0 underrun; chunk loss 0; request→take 248,5/611,1/610,4/760,7/1018,6 мс).
  Ночной отчёт читал активный прогон до публикации; причина расхождения не
  установлена (`UNVERIFIED`). Каноничен коммитнутый артефакт с
  SHA-256-манифестом; числа ночного отчёта = `UNVERIFIED`.
- **Тот же ночной отчёт** называет «product default start threshold 150 ms»,
  но в продукте pre-roll-гейта нет: 150 мс — дефолт контракта
  `auraloom_stream`, который не импортируется продакшеном (NA-05).
- **T7**: Stage 3.1 измерил маршрут Station Max → fifine (0,947–0,969), а Stage 5
  не принял ни один из 28 endpoint'ов (лучший 0,409). Был ли Station Max
  подключён в прогоне Stage 5, не зафиксировано — `UNVERIFIED`.


---

## F. Сборка и распространение

### F.1 Структура сборки

- PyInstaller **ONEDIR**: `app/auraloom_qa.spec`; `app/auraloom_steam.spec`
  добавляет маркер Steam-профиля. `--onefile` запрещён: LGPLv3 Qt требует
  заменяемых DLL ([AGENTS.md](../../AGENTS.md) §4).
- `tools/qt_modules.py` вырезает GPLv3-only модули Qt; `tools/check_engine_licenses.py`
  проверяет пакеты движка; `tools/check_distribution.py` проверяет фактический
  комплект (`LEGAL/README.md`).
- Engine ставится отдельно и рядом (`tools/setup_env.ps1`,
  `tools/steam_package.py`).

### F.2 Упаковка и состав

- `tools/build_kit.py` всегда собирает во временный `.Auraloom-staging`,
  проверяет и ротирует `CURRENT` + `PREVIOUS` (`BUILD_RETENTION.md`).
  `--out`, `--no-rotate`, `--staging` и датированные каталоги намеренно удалены
  ([AGENTS.md](../../AGENTS.md) §2.3).
- Комплект тестера: `Auraloom-Setup.exe` + `payload/` + README/чек-лист/форма
  (`05-КОМПЛЕКТ-ДЛЯ-ТЕСТЕРОВ`, см. [BETA_INSTALLER.md](BETA_INSTALLER.md)).
- Commercial payload исключает голосовые ресурсы и XTTS-fixture кодом
  (`packaging_rules.commercial_excluded`, `LEGAL/README.md`); в test-бандле
  они присутствуют.

### F.3 Обновление и откат

- Компонентный жизненный цикл: транзакции, backup текущей версии, health check
  после применения, откат при провале
  (`AUDIT/COMPONENT_LIFECYCLE_STABILIZATION_REPORT_2026-12-07.md`).
- Установщик делает backup прежней установки; прогресс идёт стадиями
  (`CHANGELOG.md` RC4.1: «проверка пакета», «закрытие Auraloom», «резервная
  копия», «распаковка приложения», «распаковка движка», «применение файлов»,
  «ярлыки», «завершение»).
- Известная проблема: backup транзакции ~300,7 МБ хранится постоянно, без
  retention-политики (NA-12).

### F.4 Сохранение пользовательских данных

- Пользовательские данные в `%LOCALAPPDATA%\Auraloom` не входят в бандл и не
  удаляются при обновлении/откате (AGENTS.md §2.3 запрещает их трогать).
- `workspace` сидится из ресурсов при старте (`ARCHITECTURE.md` §7).

### F.5 Диагностика

- Отчёт одним ZIP: сводка этапов, `diag`-события, окружение, очищенные хвосты
  логов; вердикт в `report.json` (`report_schema_version = 2`)
  (`ARCHITECTURE.md` §3.4).
- Сырые логи и настройки в архив не попадают.

### F.6 Health Check

- В движке есть IPC-команда `health` (`live_translate.py:4986,5070`).
- В установщике/компонентах: `tools/component_health.py` (импорт-проверки
  `health_check_imports`, `ComponentHealthMonitor`) вызывается оркестратором
  после применения компонента; провал → откат
  (`tools/component_orchestrator.py:19,70-86`;
  `AUDIT/COMPONENT_LIFECYCLE_STABILIZATION_REPORT_2026-12-07.md`).
- Полный ручной health-прогон на текущей сборке: `UNVERIFIED`.

---

## G. Известные проблемы

| ID | Проблема | Статус | Доказательства | Влияние | Следующий шаг |
|---|---|---|---|---|---|
| **R-03** | `0xC0000005` в полном наборе тестов, Qt6Core.dll 6.12 | **BLOCKED** (гипотеза сильная, корень не изолирован) | `R03_ROOT_CAUSE.md`; `NIGHT_R03_ROOT_CAUSE_RESEARCH.md`; dumps `%LOCALAPPDATA%\CrashDumps` | Нельзя заявить зелёный полный набор; скрытый регресс за крашем | minidump + WinDbg/cdb с Qt PDB; ленивые таймеры; test hygiene; см. Stage 5.1 |
| **NA-01** | `synth_scheduler.py` отсутствует в `APP_TOOL_FILES` — упакованная сборка теряет M3 | VERIFIED конфиг, LIKELY runtime (HIGH) | `tools/packaging_rules.py:51-75`, `app/auraloom_qa.spec:161-204`, `live_translate.py:86-89` | В упакованном продукте синтез снова inline; активирует NA-02/NA-04 | Добавить в allowlist; жёсткий fail при импорте; closure-тест |
| **NA-02** | `incoming_speak` получает `busy` во время исходящего синтеза; GUI игнорирует `busy` | VERIFIED путь, LIKELY impact (HIGH при M3) | `live_translate.py:4986-4990,5079-5087`, `synth_scheduler.py:262-293`, `app/qtapp/live_engine.py:3541-3986` | Входящая фраза теряется; capture подавлен до 30 с watchdog | Решить NA-01 и NA-02 одним гейтом |
| **NA-03** | Stop-отмена входящего TTS мертва: `engine._incoming_seq` не существует, `_incoming_jobs` не очищается | VERIFIED (MEDIUM-HIGH) | `live_translate.py:5056-5064,1208-1252,1294-1298` | После stop входящие фразы продолжают синтез, тратят gate и задерживают следующую | Передавать seq в stop/cancel; очищать очереди; не читать GUI-атрибуты |
| **NA-04** | `_TtsGate.acquire` может вернуться без gate при отмене, а `_TtsHold.__exit__` всегда release | VERIFIED код, триггер UNVERIFIED (MEDIUM, latent) | `live_translate.py:1103-1118,1159-1182,4832-4833` | Возможен параллельный доступ к не-thread-safe TTS; сегодня замаскирован | Всегда бросать `Cancelled`; `acquire() -> bool`; release только при захвате |
| **T7** | Нет подтверждённого физического T7 | **UNVERIFIED / BLOCKED (route)** | `PHYSICAL_T7_VALIDATION.md`; `NIGHT_PHYSICAL_AUDIO_AUDIT.md` | Нет T0→T7 / endpoint→T7; нельзя утверждать слышимую задержку | Владельцу: проводной выход/муфта; валидированный протокол NPA-1; R-07 |
| **E2E** | Нет одно-процессного E2E; VAD+ASR+MT+TTS+playback измерены раздельно | **PARTIAL** | `LATENCY_BUDGET.md`; `TEST_RESULTS.md` §5 | Бюджет DERIVED, не измерен; ошибки композиции не видны | Один интерпретатор с ASR+MT+ZONOS; S5-C6 |
| **Suite** | Нестабильность полного набора Stage 5 | = **R-03** | `TEST_RESULTS.md` §1: 2 OK / 3 crash из 5 | Нельзя отличить регресс от краша | Не ретраить до зелёного; отдельная ветка R-03 |

Дополнительные открытые риски: S4-R03 (conditioning key), S4-R04 (pre-roll),
S4-R08 (fcntl), R-05 (`set_reference` не отменяет), R-06 (fairness gate),
R-07 (T7 на наушниках), R-08 (switch timeouts), NA-07…NA-13
([REPORTS/WAVE1_OPEN_RISKS.md](REPORTS/WAVE1_OPEN_RISKS.md),
`NIGHT_ARCHITECTURE_AUDIT.md`). Коммерческие блокеры (лицензии голосов, XTTS,
notices, лицензия собственного кода) перечислены в [LEGAL/README.md](LEGAL/README.md).

---

## H. История этапов Stage 1–5

Цепочка интеграции стримингового движка. Все ветки создавались не от `main`;
`main` (`9fc19e4`) не изменялся ни на одном этапе (проверено в отчётах и
`git log`).

| Stage | Цель | Результат | Ключевые коммиты / ветка | Подтверждено | Осталось |
|---|---|---|---|---|---|
| **Stage 1** | Prefix streaming Zonos на установленном HF-порте, изолированный прототип | TTFA ~300 мс (полные кодбуки) и ~90 мс (early decode) против 1106–1639 мс baseline; SNR 40–54 дБ; 0 подозрительных стыков; T6 536–672 мс | ветка `research/zonos-prefix-streaming-stage1-2026-12-08` от `fix/compliance-policy-2026-12-08`; отчёт `STAGE_1_ZONOS_PREFIX_STREAMING.md` | MEASURED на этой машине | T7 только loopback-оценка; в прод не интегрировано |
| **Stage 2** | Архитектурная спека собственного voice engine и её ревью | Спека 28 модулей, 28 принципов, 22 неизвестных, LC-01…LC-10; ревью **APPROVE WITH CONDITIONS**, 3 P0 (absorption contract, `played_ms` provenance, cancel-before-switch) | `AURALOOM_VOICE_ENGINE_TECHNICAL_SPEC.md`, `STAGE_2_ARCHITECTURE_REVIEW.md`; коммиты `30b7111`, `6cf31a6` | Документальный дизайн | Реализации нет: Stage 2 = `REVIEW` |
| **Stage 3** | Интеграция стримингового движка в существующие пути (instrumentation → runtime → fixes → M1/M1.1) | Шаги 1–5: инструментация под-офсетов и underrun; реальное устройство; 3 дефекта (D-RT-1/2/3) исправлены; deadlock и D-RT-4 исправлены; ACK-контракт, bounded-очереди, M3 scheduler, MicBridge lifecycle | ветки `feat/stage3-audio-instrumentation` (`2922efa`), `feat/stage3-runtime-validation` (`4f76285`), `fix/stage3-playback-defects` (`5fb66b4`,`908f5ea`,`9ffdac2`), `test/stage3-postfix-runtime-verification` (`b7348d1`,`909bf28`), `fix/stage3-incoming-playback-correctness` (`54724c0`,`5369f03`), `feat/stage3-m1-playback-ack-2026-12-09` (`44b472e`,`715c92c`), `fix/stage3-m1-streaming-readiness-2026-12-10` (`b29b3f4` и др.) | Реальные WASAPI-устройства и unit-тесты (1135 → 1186 OK на M1.1) | Scheduler/buffer/единый owner не закрыты; Stage 3 = `IN PROGRESS` |
| **Stage 3.1** | Человеческий quality gate и физический T7 | Реальный T7 на Station Max: prefix 1448,6/1397,9/1479,2 мс; blind-прослушивание: Prefix 2 / Baseline 0 / ничьи 10, p=0,5, 1/120 шкал → **INCONCLUSIVE** | ветка `research/stage3-1-zonos-human-t7-validation-2026-12-10`; `STAGE3_1_T7_MEASUREMENT_REPORT.md`, `STAGE3_1_FINAL_REPORT.md` | T7 MEASURED на одном маршруте; human gate INCONCLUSIVE | Нет T7 на наушниках; прослушивание неполное |
| **Stage 4** | Реальная интеграция Zonos runtime и бенчмарки по контрактам Wave 2 | Реальный `TTSBackend` над ZONOS3-Mini: prefix TTFA 285 мс против 2448 baseline (540 warm-прогонов, 0 ошибок); conditioning; GPU release; T6 255,6 мс; soak PASS; T7 UNVERIFIED; ASR/MT ошибочно `BLOCKED` («0-byte») | ветка `integration/stage4-runtime-validation-2026-12-10` от `bf4ac2f`; коммит `01a6a3f`; пакет `experiments/stage4_runtime_validation/` | Реальные веса Zonos, реальное устройство | E2E, T7, human gate; ложный вывод про ASR/MT исправлен в Stage 5 |
| **Stage 5** | Полный конвейер и физическая аудио-валидация | ASR/MT восстановлены и измерены (WER 0, P50 361 мс); VAD endpoint 670 мс; pre-roll 250 мс убирает underrun; память измерена; R-03 два thread-leak исправлены, остаточный crash BLOCKED; T7 UNVERIFIED → **READY WITH CONDITIONS** | ветка `integration/stage5-full-pipeline-validation-2026-12-11` от `01a6a3f`; коммит `58b8193`; пакет `experiments/stage5_full_pipeline_validation/` | Реальные ASR/MT/TTS/устройства на RTX 5080 | Физический T7, R-03, NA-01…NA-04, latency-цели, Stage 6 |

Ночная смена 2026-12-11 (шесть отчётов на `B:\Auraloom-Stage5-NightShift-2026-12-11\`)
провела read-only аудит архитектуры, ASR/MT, физического аудио, R-03,
задержек и подготовила протокол Stage 6. Это исследование, а не изменение
продукта; его выводы сведены в этой документации и в [GPT_HANDOFF.md](GPT_HANDOFF.md).

---

## Индекс документов

| Документ | О чём |
|---|---|
| [GPT_HANDOFF.md](GPT_HANDOFF.md) | **передача контекста GPT без прошлых чатов**: что реализовано, что прототип, что проверено, что нет, следующий шаг |
| [ROADMAP.md](ROADMAP.md) | продуктовые этапы 0–7 (единственный стратегический план) |
| [PROJECT_STATUS.md](PROJECT_STATUS.md) | краткий статус проекта |
| [ARCHITECTURE.md](ARCHITECTURE.md) | архитектура и статусная матрица |
| [TEST_RESULTS.md](TEST_RESULTS.md) | реестр значимых тестов и бенчмарков |
| [DECISIONS.md](DECISIONS.md) | журнал решений D-01…D-38 |
| [CHANGELOG.md](CHANGELOG.md) | хронология изменений |
| [CONTRIBUTING_AI.md](CONTRIBUTING_AI.md) | правила для AI-агентов |
| [REPORTS/](REPORTS/) | отчёты Stage 1–3.1 и Wave 1/2 |
| [LEGAL/README.md](LEGAL/README.md) | лицензионное досье |
| [REPOSITORY_TREE.md](REPOSITORY_TREE.md) | дерево репозитория |
| [AGENTS.md (корень)](../../AGENTS.md) | обязательные правила репозитория |

Внешние материалы (не в git): `B:\Auraloom-Stage5-NightShift-2026-12-11\`
(ночные отчёты), `B:\Auraloom-Stage5-Runtime-2026-12-11\` (сырые артефакты
Stage 5), `B:\Auraloom-Stage4-Runtime-2026-12-10\`,
`B:\Auraloom-TTS-Research-2026-12-08\`.

## Правила документации

- Код и тесты важнее документа: непроверенное помечается `UNVERIFIED`.
- Один стратегический план: ROADMAP.md; другие документы ссылаются на него.
- `PASS` только с логом/тестом/воспроизводимым прогоном.
- Реестр результатов один: TEST_RESULTS.md с меткой уверенности.
- История не удаляется: старые документы помечаются историческими.
- Противоречия фиксируются явно, а не замалчиваются.
- `B:` — предварительное знание; канонично то, что в репозитории.
