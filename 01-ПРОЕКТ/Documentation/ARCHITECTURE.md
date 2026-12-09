# ARCHITECTURE — Auraloom

Только подтверждённое кодом и запуском. Базовая схема проверена 2026-11-16;
TTS-слой (пять движков вместо одного) сверен с кодом 2026-12-02.
Статусная матрица реализации добавлена 2026-12-08 по аудиту C
(`B:\Auraloom-Project-Audit-2026-12-08\C_ARCHITECTURE_AND_STRATEGY.md`).

## 0. Статус реализации (2026-12-08)

Термины: **IMPLEMENTED** — в коде, используется боевыми путями/тестами;
**PARTIAL** — примитив есть, контракт или покрытие неполные; **PLANNED** —
спроектировано/решено, кода нет; **RESEARCH ONLY** — измерено/разобрано вне
продукта; **NOT STARTED**.

| Элемент | Статус | Доказательство |
|---|---|---|
| Два процесса GUI/engine, JSON-lines IPC v3 | `IMPLEMENTED` | §1, §3; `app/live_client.py:35` |
| ASR faster-whisper: исходящая речь + partial входящей | `IMPLEMENTED` | `tools/live_translate.py` |
| MT opus-mt: цепочки, кэш, глоссарий | `IMPLEMENTED` | §3, §3.1 |
| Пять TTS-бэкендов за контрактом `TtsBackend` | `IMPLEMENTED` | §3.3; четыре id по умолчанию, `xtts` — за policy-гейтом |
| Один TTS в памяти + `_TtsGate` | `IMPLEMENTED` | §3.3 |
| Reference-клонирование и профили голоса | `IMPLEMENTED` (качество `PARTIAL`) | §3.3; `studio_core.py` |
| Аудиомост, CABLE/наушники, loopback | `IMPLEMENTED` | §6 |
| Диагностика: `op_id`, `diag`, очищенный ZIP | `IMPLEMENTED` | §3.4 |
| Истинный потоковый TTS в движке по умолчанию | `PARTIAL` | Zonos HF-порт синтезирует клаузу целиком и режет на 0,5 с |
| Единый streaming-владелец (scheduler, cancel, ack, buffer) | `PLANNED` | только дизайн `auraloom_stream` в B: research |
| Учёт underrun и playback pre-roll | `PARTIAL` — underrun-счётчики и played offsets сделаны (Stage 3, шаг 1); adaptive pre-roll `PLANNED` | §6.1; `app/playback_metrics.py` |
| Кэш voice conditioning | `PLANNED` | `AURALOOM_STREAMING_ENGINE_ARCHITECTURE.md` |
| Prefix-декодер Zonos в Auraloom | `PLANNED` | upstream стримит (219–587 мс warm), HF-порт — нет |
| Интеграция CosyVoice 3 | `RESEARCH ONLY` | нет кода в продукте |
| Обучение/fine-tuning, датасет, собственные веса | `NOT STARTED` | нет пайплайна и данных |

Что это значит: двухпроцессная архитектура, адаптеры движков и продуктовая
интеграция реальны, но собственного потокового движка и собственных весов
голоса пока нет. Дизайн `auraloom_stream` и порядок работ — ROADMAP этапы 1–4;
детали исследования — `Documentation/RESEARCH_INDEX.md`.

## 1. Общая схема

```
┌──────────────────────────── GUI (Python 3.14) ────────────────────────────┐
│  PySide6 6.12 + QML/Qt Quick                                              │
│  app/qtapp/qml/main.qml ─ Loader ─ pages/{Home,Voices,Settings,History,   │
│                                              Phrases}.qml                │
│  дизайн-система: Auraloom/{Theme, Card, Glow, AppButton, AppCombo,         │
│                  AppSwitch, AppField, AppSlider, Icon, StatusPill}        │
│                                                                           │
│  контекст QML: appState, liveEngine, voiceController, promptModel,        │
│                takeModel, sampleModel, historyModel                       │
└───────────────┬───────────────────────────────┬───────────────────────────┘
                │ вызовы слотов/свойств          │ сигналы (notify)
                ▼                                ▼
     AppState (app_state.py)            LiveEngine (live_engine.py)
     настройки, устройства, фразы,      PTT, непрерывный режим, уровень,
     VRAM, хоткеи, мост, профили        очередь фраз, состояние движка
                │                                │
                │                    LiveTranslator (live_client.py)
                │                                │ JSON-lines: stdin/stdout
                ▼                                ▼
     app/*.py: studio_paths, studio_core,     engine/python.exe
     mic_bridge, cable, hotkeys, translate,   tools/live_translate.py
     wasapi_loopback, incoming_tts            faster-whisper + opus-mt
                                              + tts_backends (ZONOS3 /
                                                Qwen3 / MOSS / XTTS)
```

Тяжёлый стек в GUI не импортируется: `torch`, `TTS`, `transformers` исключены
из PyInstaller-сборки (см. `app/auraloom.spec`, `excludes`).

## 2. Слои

| Слой | Модули | Ответственность |
|---|---|---|
| UI | `app/qtapp/qml/**` | отрисовка, ввод, навигация, тосты; никакой бизнес-логики |
| Presentation-мост | `app/qtapp/app_state.py`, `live_engine.py`, `voice_controller.py`, `models.py` | свойства/слоты/сигналы для QML, состояния, валидация |
| Ядро | `studio_core.py`, `studio_paths.py`, `prompt_library.py`, `voice_prompts.py` | запись, reference, раскладка файлов, профили, подсказки |
| Аудио | `mic_bridge.py`, `wasapi_loopback.py`, `incoming_tts.py`, `cable.py`, `audiodev.py`, `acoustic.py` | устройства, маршрутизация, захват, установка кабеля |
| Интеграции | `live_client.py`, `translate.py`, `hotkeys.py` | IPC движка, текстовый перевод, глобальные клавиши |
| TTS | `tools/tts_backends.py` | единый контракт движков, reference-адаптер, метрики |
| Legacy UI | `voice_studio.py`, `ui/**` | старый Tk-интерфейс (3 и 6 вкладок), сохранён |

## 3. IPC с движком

`LiveTranslator` запускает `engine_python tools/live_translate.py --reference=<wav>`
и общается строками JSON.

**GUI → движок**

| Команда | Параметры | Назначение |
|---|---|---|
| `load` | — | загрузить ASR + перевод + выбранный TTS (дефолт `zonos3-mini`; XTTS — только при принятой CPML) |
| `lang` | `code` | язык перевода (es/en/ow/it) |
| `peer_lang` | `code` | язык речи собеседника (`auto`/es/en/it/ru) |
| `liveliness` | `level` 0–3 | выразительность синтеза |
| `translate` | `seq`, `sr`, `pcm` (int16) | перевести фрагмент речи |
| `peer` | `sr`, `pcm` | распознать/перевести чужую речь |
| `incoming_speak` | `text`, `lang` | озвучить входящий перевод |
| `speak` | `text` | озвучить текст (звуковая панель) |
| `unload` | — | выгрузить модели (RAM) |
| `quit` | — | завершить процесс |
| `set_tts` | `id` (`zonos3-mini`/`qwen3-tts-0.6b`/`qwen3-tts-1.7b`/`moss-tts-realtime`/`xtts`) | выгрузить текущий TTS и загрузить выбранный |
| `tts_status` | — | текущий движок и состояние |
| `mode` | `code` | Fast/Balanced/Quality/Manual |
| `stats` | — | RAM/VRAM, очереди, счётчики |
| `catalog` | — | каталог моделей и состояние |
| `packs`, `pack_install`, `pack_remove`, `pack_verify` | `code` | языковые пакеты |
| `peer` | `sr`, `pcm`, `partial` | фраза собеседника (partial — только показ) |

**Движок → GUI (`event`)**

`boot`, `ready`, `state` (`{"ready":true}` или `{"error":…}`), `text`,
`peer_text`, `lang`, `peer_lang`, `chunk`, `done`, `incoming_chunk`,
`incoming_done`, `unloaded`, `error`, `mode`, `peer_partial`, `metrics`,
`stats`, `catalog`, `download`, `packs`, `pack`, `tts_state`, `tts_ready`,
`tts_error`. stderr построчно идёт в
`workspace/logs/live_engine_stderr.log` и в `on_event("log", …)`.

**Поколение процесса.** `LiveTranslator` тегирует строки выводом номером
процесса (`_proc_gen`): остаток вывода старого движка после перезапуска
игнорируется и не опрокидывает новый движок в `ERROR`.

## 3.1. Режимы работы

| Режим | ASR | compute | beam | TTS chunk | проверки синтеза |
|---|---|---|---|---|---|
| Fast | самая быстрая установленная | int8_float16 | 1 | 20 | 0 |
| Balanced | самая качественная установленная | int8_float16 | 1 | 30 | 1 |
| Quality | самая качественная | float16 | 3 | 40 | 2 |
| Manual | выбор пользователя | из последнего режима | | | |

Режим никогда не скачивает модели: если вариант один, `mode_info`
показывает `asr_alternatives = 1`. Перевод выбирается языком/направлением,
а не режимом.

## 3.2. Очереди, guards и метрики

- Очередь собеседника ограничена (8): при переполнении сначала вытесняются
  промежуточные срезы, счётчик `dropped` растёт.
- Исходящая очередь ограничена 3 фразами, старая фраза вытесняется.
- `Engine.gen` растёт при смене языка/режима/модели; результат с устаревшим
  поколением отбрасывается (`cancelled`).
- Входящие аудиочанки с чужим `seq` не воспроизводятся (проверка на стороне UI).
- Метрики (`metrics`, `stats`) пишутся в `workspace/logs/diagnostics.log`;
  в интерфейсе — блок «Диагностика» в Настройках.

## 3.3. TTS-слой

Уточнение (2026-12-08): «пять движков» в старых таблицах означает пять id
(`zonos3-mini`, `qwen3-tts-0.6b`, `qwen3-tts-1.7b`, `moss-tts-realtime`,
`xtts`). Фактически `ENGINE_IDS` содержит четыре: `xtts` исключён из
каталога и доступен только через `release_policy.py` после принятия CPML.

```
Engine.speak/_synthesize_incoming
        │  self._tts_stream(text, lang, params)
        ▼
  TtsBackend.stream()  ── Zonos3Backend  (transformers, 44,1 → 24 кГц)
        │              ├─ QwenBackend    (generate_voice_clone, 24 кГц)
        │              ├─ MossBackend    (отдельный процесс воркера)
        │              └─ XttsBackend    (inference_stream, только при CPML)
        ▼
  _emit_chunk / _emit_incoming_chunk → очередь GUI
```

- Ровно один движок в памяти; `switch_tts()` берёт замок синтеза,
  выгружает предыдущий (`unload` → `gc` → `empty_cache`), загружает новый,
  греет его и публикует `tts_ready`.
- В `LOADING`/`WARMING` синтез не отправляется — приходит `tts_error`.
- Reference Qwen: `tts_ref/<engine>_reference.wav` рядом с оригиналом,
  исходный файл не меняется.
- Подробности и замеры — `TTS_ENGINES.md`.

## 3.4. Диагностический поток (RC5.2/RC5.3)

**RC5.3:** `op_id` создаётся в GUI в момент PTT, до открытия InputStream;
этапы захвата (открытие, первый кадр, завершение с sr/кадрами/RMS/peak)
относятся к той же операции. Ошибка одной фразы — `operation_error`:
IPC-цикл и модели остаются живыми, UI не уходит в ERROR/STOPPED.
Движок шлёт heartbeat каждые 5 с; GUI различает завершение процесса
(код выхода), зависание (нет событий дольше 45 с при занятой операции) и
ошибку операции. `AUDIO_OUTPUT` успешен только после старта OutputStream /
роста `played_frames` в мосту. ZIP не содержит сырых логов и настроек:
`diagnostics.log` в архиве — очищенные события. Вердикт и причина — в
`report.json` (`report_schema_version = 2`).

Каждая фраза получает `op_id`; движок шлёт по существующему JSON-lines IPC
события `diag` со стадией и статусом. GUI (`app/diagnostics.py`) кладёт их в
кольцевой буфер последних 5 минут и в `workspace/logs/diagnostics.log`;
тяжёлые сведения об окружении движок отдаёт один раз в событии `boot`.
Кнопка отчёта собирает ZIP (`tools/diagnostics_core.py`): сводка этапов,
события, окружение, очищенные хвосты логов. Контракт IPC расширен только
новым типом события и полем `op_id` в `chunk`; старые клиенты его игнорируют.

## 4. Состояния движка

```
STOPPED ──start──► LOADING ──ready──► READY ──stop──► STOPPING ──► STOPPED
                      │                 │
                      └──── error ──────┴──► ERROR ──start──► LOADING
```

- Источник истины — `LiveEngine._state`; в UI он попадает через
  `AppState.syncEngineState` (связывается в `LiveEngine.attach`).
- `WARMING UP` отдельным состоянием **не выделен**: прогрев моделей происходит
  внутри `LOADING` до события `ready` (см. FEATURE_PARITY, п. «прогрев»).
- Ошибки: `LiveEngine._set_state("ERROR", msg)` → тост + текст в карточке.
- Смерть процесса движка: EOF в stdout → ошибка «движок остановился»,
  `proc = None`, состояние `ERROR`; следующий `start()` поднимает процесс заново.
- `stop()` отправляет `unload` и `quit` **до** завершения процесса, затем
  `terminate()` (8 с) / `kill()`.

## 5. Потоки и таймеры

| Место | Поток | Что делает |
|---|---|---|
| `LiveTranslator._read_loop/_read_err` | фоновые потоки | читают stdout/stderr движка в очередь |
| `LiveTranslator.poll()` | GUI-поток по `QTimer` 100 мс | разбирает очередь событий |
| `LiveEngine._poll_timer` | GUI | `translator.poll()` |
| `LiveEngine._level_timer` | GUI | 100 мс, публикует уровень микрофона |
| `LiveEngine._hold_timer` | GUI | 50 мс, ожидание конца воспроизведения для ducking |
| аудиоколбэки (`_cont_callback`, `MicBridge`) | PortAudio | копят/микшируют звук, обновляют уровень |
| `AppState._poll_timer` | GUI | очередь хоткеев (50 мс) |
| `AppState._vram_timer` | GUI | `nvidia-smi` раз в 4 с |

Очередь перевода: `self._queue` + `_queue_lock`, отправка по одной
(`translator.busy`), длинная фраза режется по 10 с (MAX_SEG).

## 6. Аудио

- Частоты: запись/микрофон 48 кГц (`SR_REC`), ASR 16 кГц (`SR_ASR`),
  TTS 24 кГц (`SR_TTS`), мастер 44.1 кГц. Ресемплинг — линейная интерполяция
  numpy (scipy в EXE отсутствует).
- `MicBridge`: вход микрофона + очередь фраз + очередь TTS → одно устройство
  вывода; `mic_gain`, `monitor_gain`, ducking, `play_phrase`, `push_pcm`,
  `push_incoming_pcm`.
- `LoopbackCapture` (WASAPI): захват системного звука для речи собеседников,
  режимы и статусы через enum.
- `IncomingTTSProvider`: входящий перевод озвучивается в наушники, чтобы не
  попасть обратно в микрофон.

### 6.1. Инструментация воспроизведения (Stage 3, шаг 1)

Аддитивно, без изменения поведения. `app/playback_metrics.py` держит
`SinkLedger` на каждый sink: `cable_out` и `monitor_out` (`MicBridge`),
`playback_out` и `incoming_out` (`LiveEngine`). Параллельно PCM-очереди идёт
очередь метаданных `[request_id, remaining_samples]`; в колбэке устройства
каждый `take` атрибутируется своему request_id, поэтому несколько запросов в
одном блоке учитываются раздельно. `played_ms` растёт только в
`note_take` (реально скопированные в `outdata` сэмплы), а `note_push`
(постановка в очередь) его не меняет. Считаются underrun по sink/запросу,
starvation frames, число колбэков и таймлайн (enqueue → dequeue → playback
start → complete/cancel/fail). Сводки уходят в существующую диагностику
(`AUDIO_OUTPUT`) из GUI-потока; в колбэке нет файлового I/O, сети и копий PCM.

Ограничения: это T6 (устройство забрало сэмплы), а не T7 (слышимый старт);
реальная частота колбэков и underrun на железе не измерены (`UNVERIFIED`).
Отчёт: `REPORTS/STAGE_3_STEP_1_INSTRUMENTATION.md`.

### 6.2. Выходная частота входящего fallback и хранение записей (Stage 3, шаг 3)

После runtime-валидации шага 2 исправлены три дефекта
(`REPORTS/STAGE_3_STEP_3_PLAYBACK_DEFECT_REMEDIATION.md`):

- **Входящий fallback-выход** (`LiveEngine._ensure_incoming_playback`) больше
  не открывается жёстко на `SR_TTS` = 24 кГц. Источник PCM остаётся 24 кГц, а
  поток открывается на первой частоте, которую реально принимает аудиостек:
  кандидаты — фактическая частота прошлого открытия, частота устройства по
  умолчанию из `sounddevice`, частота источника и обычные частоты; каждая
  проверяется `check_output_settings` и реальным открытием. Очередь
  ресемплится линейной интерполяцией с переносом дробной фазы между чанками,
  `played_ms` считается по фактической частоте. Если не открылась ни одна
  частота, это видно в логе и диагностике (`incoming_open_failed`), очередь
  сохраняется, повтор — не чаще раза в 3 с. Поток переоткрывается при смене
  endpoint или смерти потока, но не на каждый чанк (2 с тишины до закрытия).
- **Teardown-контракт** `MicBridge.stop()`: запрет новых push → остановка и
  закрытие потоков (PortAudio дожидается активного колбэка) → отмена/разбор
  остатка как `discarded` → очистка очередей. Колбэк больше не может забрать
  PCM после удаления метаданных (`unattributed_samples = 0`).
- **Ограниченное хранение** в `SinkLedger`: терминальные записи хранятся по
  количеству (`MAX_TERMINAL_RECORDS = 256`) и возрасту
  (`MAX_TERMINAL_AGE_SEC = 300`); активные записи и записи, на которые ещё
  ссылаются pending-метаданные, не удаляются. Агрегаты (`totals`) переживают
  сжатие, а хвост, выброшенный из очереди после конца синтеза, корректно
  завершает запись.

### 6.3. Остаточные ограничения после шага 3 (Stage 3, шаг 4)

Post-fix runtime-верификация (`REPORTS/STAGE_3_STEP_4_POSTFIX_RUNTIME_VERIFICATION.md`)
подтвердила исправления на железе и нашла два остатка, **не исправленных**:

- **D-RT-4 (учёт).** Когда входящий поток открывается на частоте, отличной от
  частоты push, `SinkLedger.rescale()` переносит длины pending и `buffered`, но
  не `total_samples_pushed` и не агрегаты `totals`. Первый входящий запрос за
  процесс (push 24 кГц → поток 48 кГц) ломает инвариант
  `pushed = consumed + buffered + dropped + discarded` и баланс totals.
- **Порядок замков (риск).** `_open_incoming_stream` держит `_incoming_lock`,
  пока вызывает `stream.stop()`, а `_incoming_callback` берёт тот же замок;
  PortAudio `stop()` ждёт активный колбэк. Механизм зависания `UNVERIFIED`
  (стек не снят), но путь в коде существует.
- **Контракт снимков при seq reuse.** `request_snapshot(id)` возвращает копию
  текущей записи; счётчики накопительные между жизненными циклами, terminal-поля
  сбрасываются при push, история предыдущего цикла перезаписывается. `snapshot(N)`
  отдаёт последние N записей в порядке создания, поэтому переиспользованный id
  может выпасть из окна. Нужна история — копировать dict до переиспользования.
- Monitor reopen по-прежнему **отбрасывает** очередь, а не ресемплит её; при
  смене частоты без отмены `played_ms` считался бы по новой частоте.

### 6.4. Исправления шага 5 (Stage 3): порядок замков, D-RT-4, хвост underrun

`REPORTS/STAGE_3_STEP_5_INCOMING_PLAYBACK_CORRECTNESS.md`, решения D-19..D-21:

- **Владение входящим потоком** (`_open_incoming_stream`): поток создаётся, но
  запускается только после публикации под `_incoming_lock` ресемплированной
  очереди, фактической частоты и rescale ledger. Если очередь очищена -
  незапущенный поток закрывается; `stop()`/`close()` никогда не вызываются
  под `_incoming_lock`. Колбэк читает частоту и ledger под тем же замком.
  `_clear_incoming` забирает ссылку на поток под замком и останавливает его
  вне замка.
- **`SinkLedger.rescale`** пересчитывает `total_samples_pushed` записи и
  `totals["pushed"]` на ту же дельту, что и pending/buffered; `consumed` не
  пересчитывается, `played_ms` остаётся верной длительностью. Инварианты
  записи и sink'а выполняются до и после rescale, повторный rescale не
  удваивает счётчики.
- **Underrun-семантика**: `underruns`/`starved_frames` - реальные недоборы;
  `idle_callbacks` - простой; `tail_callbacks`/`tail_frames` - хвост уже
  завершённого запроса; `partial_underruns` - недоборы с частичным
  заполнением. Старый контракт «пустая очередь при активном незавершённом
  запросе = underrun» сохранён.

### 6.5. Остаточные риски порядка замков и публикации (ревью 2026-12-09)

Факты из кода, зафиксированные в
`REPORTS/STAGE_3_ARCHITECTURE_INTEGRATION_REVIEW.md` §14. Это **риски**, а не
доказанные дефекты: ни один не воспроизведён детерминированно.

- **Монитор, reopen.** В `MicBridge._open_monitor` ветка `_closing` держит
  `MicBridge._lock`, пока вызывает `stream.stop()`/`close()` только что
  запущенного потока; `_mix_mon` берёт тот же замок. Это тот же класс порядка
  замков, который был доказан и исправлен для входящего пути (шаг 5), но
  механизм здесь `UNVERIFIED` (стек не снят). Проверка: fake-поток, чей
  `stop()` ждёт callback, а callback ждёт `_lock`, с watchdog; затем
  runtime-стресс на реальном устройстве.
- **Fallback playback, публикация.** `LiveEngine._ensure_playback` вызывает
  `stream.start()` до того, как под `_play_lock` опубликованы `_play_sr` и
  ресемплированная очередь. Callback может успеть забрать сэмплы источника по
  старой частоте. Проверка: fake `OutputStream`, вызывающий callback из
  `start()`, push 24 кГц → открытие 48 кГц, сверка `played_ms`/`consumed`.
- **Входящая очередь.** `LiveEngine._incoming_q` не имеет предела длины
  (в отличие от `_stream_q`/`_mon_q`, ограниченных 30 с). При незакрытом
  потоке она растёт. Кандидат: предел по секундам с учётом drop в ledger.

## 7. Данные и конфигурация

| Что | Где |
|---|---|
| workspace | `%LOCALAPPDATA%\Auraloom\workspace` (сидинг из ресурсов при старте) |
| движок | `%LOCALAPPDATA%\Auraloom\engine` (venv 3.12, ставится `tools/setup_env.ps1`) |
| настройки UI | `workspace/ui_settings.json` |
| свои фразы | `workspace/custom_phrases.json` |
| профили голоса | `workspace/profiles/<name>/` + активный профиль |
| логи | `workspace/logs/` |
| однократный запуск | `app.lock` (`studio_paths.single_instance_lock`) |

## 8. Запуск приложения

1. `app/voice_studio.py` → выбор UI: `--ui-old`, `--ui-new`, иначе Qt (если
   PySide6 импортируется).
2. `qtapp.main`: `QGuiApplication` → `AppState`, `LiveEngine`, `VoiceController`,
   модели → контекст QML → `engine.addImportPath(qml)` → `main.qml`.
3. `state.refreshDevices()`, `state.refreshPhrases()`.
4. Автозапуск движка — только если включена настройка и движок установлен.
5. Модели **никогда** не грузятся без действия пользователя (кроме этой
   настройки, выключенной по умолчанию).

## 9. Сборка

Собирается `app/auraloom_qa.spec` (ONEDIR; `auraloom_steam.spec`
доопределяет его маркером release-профиля). Entry — `app/voice_studio.py`;
данные — `lines.json`, `player/`, `voices/`, `tools/`, Lua-ресурс, `html/`,
`app/qtapp/qml → qtapp/qml`, `studio.ico`; hiddenimports — модули ядра,
`ui.*`, `qtapp.*`, `PySide6.QtCore/QtGui/QtQml/QtQuick/QtSvg`. Итог —
папка `03-ТЕСТОВЫЙ-EXE/Auraloom/` (exe ~197 МБ + `_internal`), движок
кладётся рядом скриптом `tools/steam_package.py`. QML-модули QtQuick
собираются хуком `hook-PySide6.QtQml` (проверено: в запущенном EXE
загружены `Qt6Quick.dll`, `Qt6Qml.dll`, `Qt6QuickEffects.dll`).

## 10. Обработка ошибок и устойчивость

- Ошибки движка → состояние `ERROR` + тост; повторный запуск разрешён.
- Падение процесса движка определяется по EOF и по `proc.poll()` в `start()`,
  поэтому «залипший» процесс не блокирует перезапуск.
- Исключения GUI пишутся в `workspace/logs/gui_crash.log` (перехват в
  `voice_studio.py`); туда же попали Qt-слоты.
- Все слоты `AppState` проверяют `None` для моста/движка.
- Загрузка настроек/фраз обёрнута в `try` — битый JSON не роняет приложение.
