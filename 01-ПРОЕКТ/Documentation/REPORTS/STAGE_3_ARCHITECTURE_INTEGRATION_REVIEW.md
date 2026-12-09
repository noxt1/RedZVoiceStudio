# STAGE_3_ARCHITECTURE_INTEGRATION_REVIEW

Архитектурно-интеграционное ревью Stage 3 (Auraloom Streaming Engine) после шагов
1–5: инвентаризация существующих механизмов, контракт поглощения, происхождение
`played_ms`/`buffered_ms`, cancel-before-switch, дизайн Scheduler/Adaptive
Buffer/Playback Owner, аддитивный IPC, связь со Stage 1, миграция, тесты, риски.

| Поле | Значение |
|---|---|
| Документ | `REPORTS/STAGE_3_ARCHITECTURE_INTEGRATION_REVIEW.md` |
| Версия | 1.0 — REVIEW |
| Дата | 2026-12-09 |
| Репозиторий | `C:\Users\cyril\Downloads\123\redz_mx_soundboard` |
| Проверенная база | ветка `fix/stage3-incoming-playback-correctness`, HEAD `5369f033c7e51c18f7f2c4ec3ee334b115058023` |
| Новая ветка | `docs/stage3-architecture-integration-review-2026-12-09` (создана от проверенного HEAD) |
| `main` | `9fc19e4` (= `origin/main`) — не тронут, merge/push нет |
| Этап ROADMAP | Stage 3 — `IN PROGRESS` (design review); Stage 1 — `IN PROGRESS`; Stage 2 — `REVIEW` |
| Границы | Только документация: production-код, аудио, IPC, TTS/ASR/MT, модели, метрики и ledger не менялись |
| Статус | `REVIEW` — подготовлено для владельца; Stage 3 **не** объявляется завершённым |

**Метод.** Прочитаны `README.md`, `AGENTS.md`, `PROJECT_STATUS.md`, `ROADMAP.md`,
`ARCHITECTURE.md`, `DECISIONS.md`, `CHANGELOG.md`, `REPORTS/STAGE_2_ARCHITECTURE_REVIEW.md`,
`REPORTS/AURALOOM_VOICE_ENGINE_TECHNICAL_SPEC.md`,
`REPORTS/STAGE_3_STEP_1_INSTRUMENTATION.md`,
`REPORTS/STAGE_3_STEP_2_RUNTIME_VALIDATION.md`,
`REPORTS/STAGE_3_STEP_3_PLAYBACK_DEFECT_REMEDIATION.md`,
`REPORTS/STAGE_3_STEP_4_POSTFIX_RUNTIME_VERIFICATION.md`,
`REPORTS/STAGE_3_STEP_5_INCOMING_PLAYBACK_CORRECTNESS.md`, а также фактический код:
`app/qtapp/live_engine.py`, `app/mic_bridge.py`, `app/playback_metrics.py`,
`app/incoming_tts.py`, `app/live_client.py`, `tools/live_translate.py`,
`tools/tts_backends.py`.

Числа не перемерялись. Тесты в этом ревью **не запускались** (документационный
юнит): все runtime-числа цитируются из отчётов шагов 1–5 с их ограничениями.
Untracked-документы пользователя (`Documentation/AUDIT/…`) не трогались.

Статусы: **PASS / FAIL / PARTIAL / UNVERIFIED / NOT APPLICABLE**. Mock-тест или
статическое чтение кода никогда не поднимают runtime-утверждение до PASS.
Метки доказательств: `MEASURED / DERIVED / ESTIMATED / UNVERIFIED`.

---

## (1) Executive Summary

**Вердикт: APPROVE WITH CONDITIONS.**

Дизайн `auraloom_stream` состоятелен как направление: существующий код уже
содержит зачатки почти каждого будущего модуля (SinkLedger — это M-05/M-07,
`_TtsGate` — приоритетный захват синтеза, `Engine.gen`/`_tts_seq`/`_incoming_floor`
— грубая отмена, `_incoming_jobs` с merge — очередь планировщика). Но именно
поэтому главный риск Stage 3 — не «написать движок», а **удвоить control plane
рядом со старым**. Это ревью фиксирует контракт поглощения и четыре условия,
без которых интеграция не должна начинаться.

Главные выводы:

1. **Поглощение, а не дублирование.** Ни один новый модуль не может вводить
   собственный generation counter, queue cap, playback deque или ledger, пока
   старый владелец не объявлен заменённым (таблица §4). Иначе гонки шагов 1–5
   размножатся.
2. **`played_ms` имеет единственный допустимый источник** — device callback,
   через `SinkLedger.note_take` (§5). Push, drop, cancel, flush и rescale не
   увеличивают `played_ms` и не откатывают его. Будущий `ack` обязан нести
   именно это происхождение.
3. **Смена TTS-модели сегодня не отменяет уже начатые запросы и держит
   `_TtsGate` на всё время загрузки+прогрева** (7–20 с+), а `acquire()` не
   отменяем. Нужен cancel-before-switch и FSM с attempt generation (§6).
4. **IPC-цикл движка выполняет `translate` и `speak` inline**; пока идёт синтез,
   цикл не читает stdin. Отмена физически не может дойти до синтеза. Это
   исправляется scheduler-воркером, а не новым транспортом (§7, §10).
5. **Adaptive Buffer должен питаться только реальными сигналами колбэков.**
   Терминальный хвост, idle и «finished tail» не являются голоданием; реальный
   underrun (включая единственный 2400-кадровый в soak шага 5) не скрывается
   (§8, §14).
6. **Мониторинговый reopen содержит тот же класс порядка замков, что был
   доказан и исправлен для входящего пути** (`_open_monitor` держит
   `MicBridge._lock` вокруг `stream.stop()` в ветке `_closing`). Это **риск
   P1**, не объявленный дефект: механизм не воспроизведён. Как проверить —
   §14, R-04.
7. **Fallback playback** (`_ensure_playback`) запускает поток до публикации
   `_play_sr` и ресемплированной очереди под `_play_lock` — окно того же типа,
   что P0-1 шага 5, но в менее используемом пути. Риск P1, проверяемо
   детерминированным тестом (§14, R-05).

Сводка: **P0 — 5**, **P1 — 10**, **P2 — 6** (§15). Решений владельца требуется
шесть (§15). Stage 3 остаётся `IN PROGRESS`; этим документом ничего не
завершено.

---

## (2) Verified Git Base

| Параметр | Значение | Проверка |
|---|---|---|
| Репозиторий | `C:\Users\cyril\Downloads\123\redz_mx_soundboard` | — |
| Исходная ветка | `fix/stage3-incoming-playback-correctness` | `git branch --show-current` |
| Исходный HEAD | `5369f033c7e51c18f7f2c4ec3ee334b115058023` | `git rev-parse HEAD` — совпал с заданным |
| Ключевые коммиты | `54724c0` harness шага 5; `1df099a` устранение дедлока; `3d1b8bf` rescale; `d923fb4` хвост underrun; `5369f03` документация шага 5 | `git log --oneline` |
| `main` | `9fc19e499c0b03758f12fd04cb092099884f1f98` (= `origin/main`) | `git rev-parse main origin/main` |
| `main` не тронут | да: со стороны этой работы merge/push нет | — |
| Рабочее дерево | чисто, кроме untracked-документов пользователя в `01-ПРОЕКТ/Documentation/AUDIT/` | `git status --short --branch` |
| Новая ветка | `docs/stage3-architecture-integration-review-2026-12-09` от `5369f03` | `git switch -c` |
| Push / merge | **не выполнялись** | — |

Untracked-файлы принадлежат пользователю и в этот коммит не попадают: они не
удалялись, не перемещались и не добавлялись.

---

## (3) Actual Thread/Owner Map

### 3.1 Процессы

| Процесс | Роль | Что владеет |
|---|---|---|
| GUI (Python 3.14, PySide6) | интерфейс, устройства, playback-хосты | `MicBridge`, fallback-потоки `LiveEngine`, `SinkLedger`-ы, очереди IPC-клиента |
| Engine (Python 3.12, `tools/live_translate.py`) | ASR/MT/TTS | `_TtsGate`, модель TTS, `_incoming_jobs`, `_peer_q`, `Engine.gen` |

GUI **не импортирует torch**; тяжёлый стек живёт в engine (подтверждено
`ARCHITECTURE.md` §1).

### 3.2 Потоки и владельцы (фактическое состояние по коду)

| Поток | Процесс | Владелец / что делает | Замки, которые берёт | Очереди |
|---|---|---|---|---|
| Qt main / GUI | GUI | `LiveEngine` слоты: PTT, `_on_event` из `_poll`, `_emit_audio`, `_emit_incoming_audio`, `_ensure_*`, `_clear_*`, `MicBridge.push_*`, `_drain_playback_diag` | `_play_lock`, `_incoming_lock`, `MicBridge._lock`, `_queue_lock`, `_pump_guard`, ledger locks | `_play_queue`, `_incoming_q`, `_stream_q`, `_mon_q`, `_queue` |
| `LiveTranslator._read_loop` | GUI | читает stdout движка → `_lines`; тегирует поколением процесса | — | `_lines` (unbounded) |
| `LiveTranslator._read_err` | GUI | stderr движка → лог | — | — |
| PortAudio: `MicBridge._in_callback` | GUI | микрофон → `_mic_blocks`, `_recent`, `mic_peak` | **без замка** (deque atomic) | `_mic_blocks` (maxlen 16), `_recent` (maxlen 800) |
| PortAudio: `MicBridge._out_callback` → `_mix_out` | GUI | микс микрофон + фраза + `_stream_q` → кабель; `played_frames`, `note_take` | `MicBridge._lock`, затем `SinkLedger._lock` | `_stream_q` |
| PortAudio: `MicBridge._mon_callback` → `_mix_mon` | GUI | `_mon_q` → наушники; `note_take` | `MicBridge._lock`, затем `SinkLedger._lock` | `_mon_q` |
| PortAudio: `LiveEngine._play_callback` | GUI | fallback `_play_queue` → `playback_out`; `note_take` | `_play_lock`, затем `SinkLedger._lock` | `_play_queue` |
| PortAudio: `LiveEngine._incoming_callback` | GUI | fallback `_incoming_q` → `incoming_out`; `note_take`, читает `_incoming_sr` под замком | `_incoming_lock`, затем `SinkLedger._lock` | `_incoming_q` |
| `_drain_play` | GUI | закрывает fallback playback после 2 с тишины; stop/close **вне** замка | `_play_lock` (кратко) | — |
| `_drain_incoming` | GUI | закрывает incoming-поток после 2 с тишины; stop/close **вне** замка | `_incoming_lock` (кратко) | — |
| `auraloom-segment` (`_segment_worker`) | GUI | тяжёлая обработка сегмента: trim/denoise/диагностика → `_queue_translate` → `_pump_queue` → stdin | `_seg_thread_lock` (создание), `_queue_lock`, `_pump_guard`, `LiveTranslator._lock` | `_seg_queue` (max 8), `_queue` (max 3) |
| WASAPI loopback capture | GUI | захват звука собеседника → сегменты → `_seg_queue` | — | `_seg_queue` |
| IPC main | Engine | читает stdin; **inline** `translate`/`speak`; `incoming_speak` только ставит в очередь; `set_tts` запускает поток | `_TtsGate` (через `speak`/`_stream_speak`), `_incoming_jobs_lock`, `_peer_q` | `_peer_q` (max 8), `_incoming_jobs` (max 3) |
| `_peer_loop` | Engine | ASR/MT чужой речи; читает `Engine.gen` | `_mt_lock`, `_incoming_jobs_lock` | `_peer_q` |
| `_incoming_worker` | Engine | синтез входящих фраз по одной, захватывает `_TtsGate` PRIO_IN | `_TtsGate`, `_incoming_jobs_lock` | `_incoming_jobs` |
| `switch_tts` thread (на каждый `set_tts`) | Engine | выгружает/загружает/прогревает TTS, держит gate | `_TtsGate` (PRIO_OUT) | — |
| `_heartbeat_loop` | Engine | heartbeat каждые 5 с | — | — |

### 3.3 Кто может мутировать состояние

| Состояние | Единственный(е) мутатор(ы) | Замок | Наблюдатели |
|---|---|---|---|
| `MicBridge._stream_q/_stream_len` | GUI `push_pcm`; callback `_mix_out` (потребление) | `MicBridge._lock` | `stream_pending`, `status` |
| `MicBridge._mon_q/_mon_len` | GUI `push_pcm`/`push_incoming_pcm`/`clear_stream`; callback `_mix_mon`; `_open_monitor`/`set_monitor_device`/`stop`/`start` | `MicBridge._lock` | `status` |
| `MicBridge._phrase` / `_phrase_pos` | `play_phrase` (GUI); callback `_mix_out` (потребление) | `MicBridge._lock` | callback |
| `MicBridge._mon/_mon_sr/monitor_error/_mon_tried` | GUI `_open_monitor`/`set_monitor_device`/`ensure_alive`/`start` | частично `_lock`; `_mon` читается из `_push_monitor` под `_lock` | `status` |
| `MicBridge._closing` | GUI `start`/`stop` | `MicBridge._lock` | `push_*`, `_push_monitor`, `_open_monitor`, `ensure_alive` |
| `LiveEngine._play_queue/_play_sr/_play_stream/_playing` | GUI `_emit_audio`/`_ensure_playback`/`_clear_play`; callback (потребление); `_drain_play` | `_play_lock` | `_playback_busy` |
| `LiveEngine._incoming_q/_incoming_sr/_incoming_stream/_incoming_playing/_incoming_carry/_incoming_dev/_incoming_opening` | GUI `_emit_incoming_audio`/`_open_incoming_stream`/`_ensure_incoming_playback`/`_clear_incoming`; callback (потребление); `_drain_incoming` | `_incoming_lock` | `_incoming_gate_closed` |
| `LiveEngine._incoming_retry_at` | GUI `_open_incoming_stream` | **частично без замка** (см. §14 R-06) | `_ensure_incoming_playback` |
| `LiveEngine._incoming_seq` | GUI `_speak_incoming`, `replay` | GUI-поток (GIL) | floor |
| `LiveEngine._incoming_floor` | GUI `_clear_incoming` | GUI-поток | `incoming_chunk` handler |
| `LiveEngine._queue` | GUI `_queue_translate`; `_pump_queue` (pop) | `_queue_lock` | — |
| `LiveTranslator.seq/busy` | GUI `translate_pcm`; `_on_event` (сброс busy) | `LiveTranslator._lock` (частично) | `_pump_queue`, watchdog |
| `_TtsGate._busy/_waiting` | Engine `speak`/`_synth_full`/`_stream_speak`/`_synthesize_incoming`/`switch_tts`/`set_reference` | `_TtsGate._cond` | `wait_ms` |
| `Engine.gen` | Engine IPC-поток (`_bump_gen`) | нет (int, GIL) | `_peer_loop`, `_synthesize_incoming` |
| `Engine._tts_seq` | Engine `switch_tts` | нет (int, GIL) | `_tts_attempt_stale` |
| `Engine.tts_backend/tts_engine/tts_state` | Engine `switch_tts`/`_load_tts_backend` (под gate) | `_TtsGate` | IPC события `tts_state`, `tts_ready` |
| `_incoming_jobs/_incoming_ops/_incoming_worker_on` | Engine `speak_incoming`/`_incoming_worker` | `_incoming_jobs_lock` | — |
| `SinkLedger._pending/_records/totals/*` | device callback (`note_take`, `note_callback`), GUI (`note_push`, `note_drop`, `cancel`, `finish`, `fail`, `rescale`, `note_created`, `note_reject`) | `SinkLedger._lock` | `snapshot`, `request_snapshot`, `claim_terminal` |
| `PlaybackMetrics._sinks` | GUI при создании ledger | `PlaybackMetrics._lock` | `snapshot` |

### 3.4 Жизненные события (lifecycle events) и их владельцы

| Событие | Кто публикует | Как наблюдается сегодня | Чего не хватает |
|---|---|---|---|
| Старт/готовность/выгрузка/ошибка движка | Engine → `boot`/`ready`/`unloaded`/`error` | `LiveTranslator._lines` → `LiveEngine._on_event` | — |
| Смерть процесса | EOF stdout | `_read_loop` шлёт `(gen, "")`; `LiveEngine` → ERROR | — |
| Состояние TTS | `switch_tts`/`_load_tts_backend` | `tts_state`/`tts_ready`/`tts_error` | cancel-before-switch и attempt в событии |
| Запрос создан/в очереди | `SinkLedger` (`note_created`, `note_push`) | `created_ts`, `enqueued_ts` | request_id/epoch в IPC |
| Запрос начал играть | первый `note_take` | `playback_started_ts` | ack к движку |
| Запрос завершён/отменён/провален | `finish`/`cancel`/`fail` | `terminal_state` + ts, `AUDIO_OUTPUT` | `stream_end` в IPC |
| Поток открыт/закрыт/переоткрыт | `MicBridge`/`LiveEngine._open_*`/`_drain_*`/`_clear_*` | только строки лога (`_log_play`), не IPC | `stream_start`/`stream_end` |
| Мост старт/стоп | `MicBridge.start/stop` | `metrics.cancel(reason)` | — |

### 3.5 Что уже реализует часть будущего `auraloom_stream`

| Будущий модуль | Существующая часть | Степень | Что отсутствует |
|---|---|---|---|
| M-02 backend | `TtsBackend` + `ENGINE_IDS` + `warmup` | **SUBSTANTIAL** | capabilities, cancel token |
| M-03 conditioning | `set_reference` + `_reference_sig` | **MINIMAL** | кэш, immutable artifact, инвалидация |
| M-04 scheduler | `_TtsGate` (2 класса), `_incoming_jobs` merge, `_queue` max 3 | **PARTIAL** | приоритеты > 2, preemption, credit, lookahead, воркер |
| M-05 buffer | `_stream_q`/`_mon_q` cap 30 с, `_play_queue`, `_incoming_q` | **PARTIAL** | pre-roll, watermarks, единый владелец, cap входящей |
| M-06 playback | 4 sink'а, reopen, rate negotiation | **PARTIAL** | один логический владелец на sink |
| M-07 metrics | `SinkLedger`: played offsets, underrun taxonomy, timeline, retention | **SUBSTANTIAL** | ack-транспорт, epoch, агрегация StreamMetrics |
| M-08 cancellation | `Engine.gen`, `_tts_seq`, `_incoming_floor`, `_cancelled` (legacy) | **PARTIAL** | CancelToken, иерархия причин, отмена в gate |
| M-09 lifecycle | `switch_tts`, `_tts_attempt_stale`, «одна модель» | **PARTIAL** | cancel-before-switch, FSM, таймауты |
| M-10 transport | JSON-lines v3, `cmd_start`/`cmd_done`, heartbeat, `_proc_gen` | **PARTIAL** | `stream_*`, `ack`, `cancel`, `flush` |

**Вывод §3:** четыре физических playback-хоста (MicBridge cable, MicBridge monitor,
LiveEngine fallback playback, LiveEngine fallback incoming) и два producer-потока
синтеза (IPC-поток и incoming worker) плюс switch-поток. Уже сегодня есть
**два независимых playback-владельца** (`MicBridge` и `LiveEngine._play_queue`) и
**два независимых места учёта** (четыре ledger-а под одним `PlaybackMetrics` на
процесс, но разными инстансами `PlaybackMetrics` у моста и движка). Это ровно то,
что Stage 3 должен свести логически, не ломая физические потоки. Ближе всего к
готовому `auraloom_stream` уже стоят M-07 (ledger) и M-02 (backend); дальше
всего — M-04/M-06/M-10.

---

## (4) Absorption Contract

Правило (обязательное): **на каждой фазе миграции у каждого ресурса ровно один
владелец** — gate, generation, queue, playback, conditioning, metrics. Новая
реализация либо поглощает старый механизм, либо старый остаётся владельцем и
новый к нему только адаптируется. Два владельца одного ресурса запрещены.

Легенда «судьбы»: **absorb** — новый модуль становится владельцем, старый код
удаляется на фазе; **wrap** — старый класс остаётся реализацией за новым
интерфейсом; **keep** — остаётся в host-процессе и в движок не переезжает;
**adapt** — контракт переименовывается/расширяется без смены владельца;
**retire** — выводится вместе со старым путём (legacy Tk).

### 4.1 Request / generation control

| Существующий механизм | Новая ответственность | Целевой модуль | Судьба старого | Фаза |
|---|---|---|---|---|
| `Engine.gen` + `_bump_gen(reason)` | поколение запросов и результатов; инвалидация при смене языка/режима/модели/направления | M-08 `CancellationManager` | **absorb**: gen становится полем epoch в токене; `_bump_gen` → `cancel_all(reason)` | M2 |
| `Engine._tts_seq` + `_tts_attempt_stale()` | attempt generation загрузки TTS: устаревшая загрузка не публикует READY | M-09 `ModelLifecycle` | **absorb**: attempt generation в lifecycle; проверка перед каждой публикацией состояния | M2 |
| `_TtsGate` (PRIO_OUT/PRIO_IN, Condition) | приоритетный захват единственной модели; будущий scheduler ticket | M-04 `Scheduler` + M-08 `CancelToken` | **wrap** затем **absorb**: gate остаётся внутри lifecycle/scheduler как primitive; `acquire(token, timeout)` | M2–M3 |
| `_incoming_floor` (GUI) | отсечение чанков отменённых входящих реплик | M-08 `CancellationManager` | **absorb**: floor → epoch запроса; отказ по `request_id`, не по глобальному числу | M2 |
| `LiveTranslator._proc_gen` | поколение процесса движка, чтобы вывод старого процесса не ломал новый | M-09 (process attempt) | **keep** в `live_client.py`: это транспортный процесс, не stream request | — |
| `LiveTranslator.busy` | «исходящая фраза в работе» | M-04 (outstanding request) | **adapt**: остаётся флагом GUI до появления request registry | M3 |
| `_incoming_seq` (GUI) | идентификатор входящей реплики/повтора | M-10 `request_id` | **adapt**: остаётся предлагаемым id; engine эхо-ит его | M1 |

### 4.2 Queues / buffers

| Существующий механизм | Новая ответственность | Целевой модуль | Судьба старого | Фаза |
|---|---|---|---|---|
| `MicBridge._stream_q` / `_stream_len` (cap 30 с) | буфер исходящего перевода в кабель: pre-roll, watermarks, played offsets | M-05 `AudioChunkBuffer` | **absorb**: очередь переезжает под buffer adapter; cap становится параметром политики, а не константой | M5 |
| `MicBridge._mon_q` / `_mon_len` (cap 30 с) | буфер монитора (исходящий дубль + входящий): per-sink | M-05 | **absorb** | M5 |
| `MicBridge._phrase` / `_phrase_pos` | звуковая панель (готовая фраза), не перевод | — (playback owner adapter) | **keep** в `MicBridge`: это не stream request; учитывается отдельным sink или не учитывается | — |
| `MicBridge._mic_blocks` / `_recent` | вход микрофона и «последние 5 с» для PTT | — | **keep** (capture, не playback) | — |
| `LiveEngine._play_queue` / `_play_lock` / `_play_stream` | fallback-выход исходящего, когда моста нет | M-05 + M-06 | **absorb**: один logical sink `playback_out` | M5 |
| `LiveEngine._incoming_q` / `_incoming_lock` / `_incoming_stream` / `_incoming_sr` / `_incoming_carry` / `_incoming_retry_at` | fallback-выход входящего в наушники, ресемплинг, reopen | M-05 + M-06 + M-08 | **absorb** | M5 |
| `LiveEngine._queue` / `_queue_lock` (max 3, drop oldest) | очередь фраз на отправку в движок | M-04 ingress | **absorb**: scheduler ingress; drop policy становится явной (reject + reason, не молча) | M3 |
| `_seg_queue` / `_seg_worker` | тяжёлая обработка сегментов вне аудио-колбэка | не входит в `auraloom_stream` | **keep** в GUI host (capture side) | — |
| `_pump_queue` / `_pump_guard` | один проход отправки; сериализация GUI и воркера | M-04 ingress | **absorb** вместе с `_queue` | M3 |
| `_incoming_jobs` (max 3, merge) + `_incoming_worker` | очередь входящего синтеза, склейка при переполнении | M-04 | **absorb**: merge становится явной политикой планировщика | M3 |
| `_peer_q` (max 8) + `_peer_loop` | очередь ASR/MT чужой речи | M-04 (ingress другого класса) | **keep** до M4; затем **absorb** как request class | M4 |
| `IncomingTTSProvider._queue` (max 8) / `_cancelled` | legacy-путь входящей озвучки Tk UI | M-04/M-08 | **retire** вместе с `ui/` (F-07); на Qt-пути не используется | вне Stage 3 |
| `_lines` (LiveTranslator) | вывод движка → GUI | M-10 transport | **keep** (транспорт), но добавить bound/политику сброса для медленного GUI | M1 |

### 4.3 Backend / conditioning

| Существующий механизм | Новая ответственность | Целевой модуль | Судьба старого | Фаза |
|---|---|---|---|---|
| `TtsBackend` (`tools/tts_backends.py`) + `ENGINE_IDS` | единый контракт движка: capabilities, load, stream, warmup, unload, stats | M-02 `core.backend` | **adapt**: существующий класс становится реализацией протокола; не второй контракт | M1 |
| `Zonos3Backend`/`QwenBackend`/`MossRealtimeBackend`/`XttsBackend` | адаптеры моделей | M-11 `backends.*` | **keep** как реализации M-02; XTTS только research | M1+ |
| `backend.set_reference()` + `_reference_sig` | conditioning по reference | M-03 `VoiceConditioningCache` | **wrap**: кэш снаружи, backend остаётся производителем | M2 |
| `_warmup_tts()` + `warmup()` | READY только после реального синтеза | M-09 | **keep** как проверка M-09, результат в lifecycle | M2 |
| `Engine._load_tts_backend()` | unload → load → warm под gate | M-09 `ModelLifecycle` | **absorb**: один FSM, attempt generation, ошибки состояния | M2 |
| `switch_tts()` (поток из IPC) | транзакция смены модели | M-09 | **absorb**; IPC-команда остаётся, но становится `select(engine)` без ожидания загрузки | M2 |

### 4.4 Metrics

| Существующий механизм | Новая ответственность | Целевой модуль | Судьба старого | Фаза |
|---|---|---|---|---|
| `_Request` / `SinkLedger` / `PlaybackMetrics` | played offsets per request, underrun taxonomy, timeline, bounded retention, totals | M-07 `StreamMetrics` (+ M-05 offsets) | **adapt**: ledger остаётся источником consumer-фактов; StreamMetrics надстраивается и позже заменяет публичный снимок | M1–M4 |
| `_drain_playback_diag` → `AUDIO_OUTPUT` | доставка терминальных записей в существующую диагностику | M-07 → `app/diagnostics.py` | **keep** канал; поля расширяются аддитивно | M1 |
| `MicBridge.played_frames` | счётчик принятых кабелем сэмплов (исторический) | M-07 | **adapt**: остаётся для UI, ledger — источник истины |
| `_metrics` dict в LiveEngine | текстовые метрики UI (`tts`, `protocol`, …) | M-07 (UI view) | **keep** как представление |

### 4.5 Итог по поглощению

- **Поглощается (absorb):** `Engine.gen`, `_tts_seq`, `_incoming_floor`,
  `MicBridge._stream_q/_mon_q`, `LiveEngine._play_queue/_incoming_q`,
  `LiveEngine._queue/_pump_queue`, `_incoming_jobs`.
- **Оборачивается (wrap):** `_TtsGate`, `TtsBackend`, `set_reference`.
- **Остаётся в host (keep):** `_seg_queue`, capture-потоки, `_phrase`,
  `_proc_gen`, `_lines`, диагностика.
- **Выводится (retire):** `IncomingTTSProvider` вместе с Tk UI.
- **Адаптируется (adapt):** `SinkLedger` → M-07, `incoming_seq` → request_id.

Ни одна строка не удаляется этим ревью: таблица — контракт для будущих фаз.

---

## (5) played_ms / buffered_ms Provenance Contract

### 5.1 Определения

- **`played_ms`** запроса на sink = сумма по всем take: `take × 1000 / rate_at_take`,
  где take сделан **device callback** и сэмплы реально скопированы в выходной
  буфер. Единственная точка роста — `SinkLedger.note_take` (вызывается из
  `_mix_out`, `_mix_mon`, `_play_callback`, `_incoming_callback`).
- **`buffered_ms`** = принятые, но ещё не потреблённые сэмплы запроса:
  `buffered_samples × 1000 / sample_rate` записи. Это «в очереди», а не «сыграно».
- **`pushed`** = сэмплы, принятые в домене текущей выходной частоты sink;
  пересчитывается rescale'ом (§5.3).
- **`consumed`** = сэмплы, забранные callback'ом; никогда не пересчитывается.
- **`dropped`** = вытеснены переполнением очереди; **`discarded`** = отменены/
  провалены/потеряны при rescale.

### 5.2 Инварианты (контракт)

| ID | Инвариант | Почему |
|---|---|---|
| I-1 | Device callback — **единственный** источник `played_ms`. | Только он знает, что звук ушёл в устройство. |
| I-2 | `push ≠ played`: producer (`note_push`) никогда не увеличивает `played_ms`. | Иначе отмена режет уже слышимое или оставляет хвост. |
| I-3 | `played_ms` **никогда не уменьшается** при cancel/flush/drop/rescale/fail/reopen. | История потребления неизменяема. |
| I-4 | Инварианты верны **per request и per sink** независимо. | Один request на двух sink имеет разные записи. |
| I-5 | `buffered` = принято минус потреблено; это не «сыграно». | Credit scheduler'а не должен считать будущее звуком. |
| I-6 | drop/discard учитываются отдельно от consumed и никогда не становятся played. | Баланс не маскирует потерю. |
| I-7 | Частота — **эпоха**: played_ms сегментируется по `rate_at_take`; reopen не пересчитывает историю по последней частоте. | Иначе +8,84 % на 48→44,1 кГц (шаг 4). |
| I-8 | Каждый take атрибутируется диапазону `request_id` из pending-метаданных; при невозможности — `unattributed_samples`, не догадка. | Точность per-request. |
| I-9 | Scheduler получает `buffered_ms` (credit) и `played_ms` (progress), но **не** выводит playback из push. | Нет ложного «играет». |
| I-10 | `ack` монотонен по `(request_id, epoch)`: старый ack после нового игнорируется. | Гонка ack/flush. |
| I-11 | Терминальный хвост и idle не считаются underrun; реальный недобор — считается. | D-21. |
| I-12 | После терминального события ровно один финальный ack допускается ��ля учёта, но он не «воскрешает» запрос. | Двойной terminal event. |

### 5.3 Текущее состояние (что уже есть)

- `note_take` обновляет `consumed`, `buffered`, `played_ms`, `sample_rate` записи
  и `totals["consumed"]`; `note_push` — только `pushed`/`buffered`/pending.
- `rescale` пересчитывает `pushed`/`buffered`/`totals["pushed"]` на дельту
  текущего pending (D-19); `consumed` не трогает.
- Балансы: `pushed = consumed + buffered + dropped + discarded`;
  `totals.pushed = totals.consumed + dropped + discarded + pending`.
- Ограничения: `buffered_ms` записи считается по `sample_rate` последнего take
  (или принятой при rescale) — для запроса, пересекающего смену частоты, это
  приближение; `played_ms` при этом точная длительность. Это уже записано в
  отчёте шага 5 §11.

### 5.4 Пробелы контракта, которые должны закрыть ack-фазы

1. **Нет ack-транспорта.** `played_ms`/`buffered_ms` живут только в GUI-ledger и
   диагностике; движок их не получает. Scheduler не может использовать credit.
2. **Нет epoch в записи.** `request_id` переиспользуется (`seq`), история
   перезаписывается (`request_snapshot` возвращает текущий жизненный цикл).
   Для ack нужен `attempt/epoch`, иначе старый ack может «воскресить» новый цикл.
3. **Смешанная частота.** `buffered_ms` после смены частоты приблизительна; ack
   обязан нести `sample_rate` и epoch, чтобы движок не пересчитывал историю.
4. **Legacy-пути без request_id** учитываются как `unattributed`; ack для них
   запрещён (нельзя подтверждать неизвестный запрос).

### 5.5 Инвариантные тесты

| Тест | Проверяет | Где |
|---|---|---|
| played растёт только от take; push не меняет | I-1, I-2 | `tests/test_playback_metrics.py` |
| монотонность и независимость sink'ов | I-3, I-4 | там же |
| `buffered = pushed − consumed` без drop/cancel | I-5 | там же |
| cancel после частичного проигрывания не откатывает played | I-3, I-6 | там же |
| баланс записи и totals; rescale не удваивает | I-6 | `tests/test_incoming_ledger_rescale.py` |
| хвост ≠ underrun; реальный underrun сохраняется | I-11 | `tests/test_underrun_semantics.py` |
| G на железе: gap 0, totals сходятся, 20/20 | I-6, I-7 | шаг 5 §4.4 |
| soak: 0 нарушений инвариантов, 1 реальный underrun не скрыт | I-1…I-9 | шаг 5 §7 |
| **будущий** ack: монотонность, epoch, игнор после terminal, нет ack для unattributed | I-7, I-10, I-12 | M1 (новый) |

---

## (6) Cancel-Before-Switch and Lifecycle FSM

### 6.1 Факты текущего кода

1. `set_tts` в IPC-цикле запускает поток `switch_tts` и сразу читает следующую
   команду (IPC не блокируется), но `switch_tts` **берёт `_TtsGate`** (PRIO_OUT)
   и держит его на unload → load → warmup → READY (измерено: load 7,6–10,4 с +
   warmup 2,6–12,6 с в Stage 2 review §11).
2. `_TtsGate.acquire()` не принимает ни timeout, ни токен отмены: PTT-фраза,
   пришедшая во время switch, ждёт весь switch внутри `with self.lock`.
3. Уже начатый синтез не прерывается: `_stream_speak` не проверяет `Engine.gen`;
   `_synthesize_incoming` проверяет его на каждом чанке.
4. `_tts_attempt_stale` проверяется после load и после warmup до публикации
   READY (§6.2) — устаревшая загрузка READY не объявляет.
5. `_load_tts_backend` выгружает предыдущий backend до загрузки нового; при
   ошибке `switch_tts` ставит `tts_backend = None` и `ERROR`. Следующий
   `set_tts` может повторить (восстановление возможно).
6. В `Engine.gen` нет атомарной связи с очередью входящих: gen растёт, но
   уже поставленные `_incoming_jobs` не очищаются.

### 6.2 Требуемая политика

**Cancel-before-switch:** перед любой сменой модели/голоса/языка сначала
отменяются все запросы, которые могут использовать текущую модель, затем
ожидается граница (клауза/чанк) с ограниченным таймаутом, затем захватывается
gate, затем unload → load → warm → READY. Новые запросы во время `SWITCHING` не
входят в ожидание gate: они отклоняются с `tts_switching` (и могут повторить).

### 6.3 FSM состояний TTS

| Состояние | Владелец | Что значит |
|---|---|---|
| `UNLOADED` | M-09 | backend нет |
| `LOADING` | M-09 | идёт load, gate удерживается транзакцией |
| `WARMING` | M-09 | warmup-синтез, READY ещё не объявлен |
| `READY` | M-09 | реальный синтез прошёл |
| `SWITCHING` | M-09 | запрошена смена: cancel → drain → gate |
| `DRAINING` | M-08 | ждём границы/таймаута отмены |
| `UNLOADING` | M-09 | unload + gc + empty_cache |
| `ERROR` | M-09 | ошибка load/warm; backend None; следующий select разрешён |
| `MODEL_MISSING` | M-09 | весов нет; ASR/MT работают |

### 6.4 Transition table

| From | Event | Guard | Action | To | Timeout |
|---|---|---|---|---|---|
| READY | `select(other)` | other ≠ current | cancel_all(`MODEL_SWITCHED`); bump attempt; enter SWITCHING | SWITCHING | — |
| SWITCHING | `cancel_ack` / граница клаузы | нет активного синтеза | начать захват gate (токен, таймаут) | DRAINING | gate timeout (P: 5 с) |
| SWITCHING | `drain_timeout` | синтез не остановился | пометить запрос cancelled; не ждать вечно | ERROR (`switch_timeout`) | drain timeout (P: измерить; стартово 2 с) |
| DRAINING | gate acquired | токен не отменён | unload текущего | UNLOADING | gate timeout (P: 5 с) |
| DRAINING | gate timeout / token cancelled | — | не входить в load; ERROR (`gate_timeout`) | ERROR | gate timeout |
| UNLOADING | unload done | — | `gc` + `empty_cache`; load new | LOADING | load timeout (по backend, P1) |
| LOADING | load done | attempt current | warmup | WARMING | warm timeout (P1) |
| LOADING | load error | — | backend None; release gate; ERROR | ERROR | — |
| WARMING | warm ok | attempt current | publish READY | READY | warm timeout |
| WARMING | attempt stale | seq/gen/engine не совпал | discard backend; release; не публиковать READY | UNLOADED | — |
| WARMING | warm fail | — | discard; ERROR | ERROR | — |
| ERROR | `select(other)` | — | новая попытка | SWITCHING | — |
| READY | `stop/unload` | — | cancel_all; gate; unload | UNLOADED | — |
| любой | `stop` | — | cancel; пометить lifecycle closed | UNLOADED | — |

### 6.5 Ошибки и обязательные свойства

| Свойство | Требование | Как проверяется |
|---|---|---|
| Нет удержания gate на всё время загрузки для PTT | PTT во время switch получает быстрый отказ `tts_switching`, а не 7–20 с ожидания; ожидание gate ограничено и отменяемо | unit: fake backend с блокирующим load; PTT-вызов возвращается < X мс |
| Отмена во время ожидания gate | `CancelToken` проверяется в `acquire` | unit: cancel до gate → поток выходит без входа в load |
| Устаревшая загрузка никогда не READY | attempt generation проверяется перед каждой публикацией | unit: две быстрые смены; вторая побеждает; READY только от неё |
| Одна модель в памяти | unload до load; при ошибке backend None | unit: fake backend считает живые экземпляры ≤ 1 |
| Восстановление после ошибки switch | следующий `select` работает | unit + ручной сценарий |
| Ошибка не роняет движок | ERROR ≠ смерть процесса; ASR/MT живы | unit |

---

## (7) Scheduler Design

### 7.1 Принцип

Планировщик владеет **очередями запросов** и решает, какой запрос отдать backend'у
следующим. Он **не** владеет отменой (M-08) и **не** считает `played_ms` (M-05).
Политика первична; числа ниже — параметры, которые нельзя объявлять истиной без
измерения.

### 7.2 Классы запросов и приоритеты

| Класс | Источник | Приоритет | Preemptible | Merge |
|---|---|---|---|---|
| P0 OUT (PTT/continuous) | `translate` → `speak` | 0 (высший) | нет (владелец пользовательского голоса) | нет |
| P1 IN (входящая речь) | `incoming_speak` | 1 | да, на границе клаузы | да (только один язык) |
| P2 Soundboard / replay | `speak`, `replay` | 2 | да | нет |
| P3 Condition/warm | reference, switch | 3 | да, если не в gate-транзакции | нет |

Сегодня фактически есть только два класса (`_TtsGate` OUT/IN), без preemption и
без merge-политики, кроме склейки хвоста `_incoming_jobs`.

### 7.3 Правила (policy first)

1. **Preemption только на границе чанка/клаузы**, не посередине кадра: backend
   обязан либо поддерживать suspend/resume (capability), либо текущая клауза
   доигрывается.
2. **Lookahead** = одна клауза вперёд: планировщик решает, начинать ли следующую
   клаузу, пока играет предыдущая.
3. **Credit window** на sink: синтез не опережает воспроизведение больше, чем на
   `credit_ms` (по `buffered_ms` из ack). Без ack credit не растёт.
4. **In-flight PCM cap**: суммарный невоспроизведённый PCM по всем запросам
   ограничен (и по сэмплам, и по длительности).
5. **Backpressure**: нет ack > 3 с → перестать тянуть новые клаузы (но не
   останавливать уже в очереди); записать метрику.
6. **Sink error recovery**: при ошибке устройства не терять запрос: переоткрыть,
   непотреблённый хвост остаётся в buffer, played не откатывается; после N
   неудач — fail запроса с причиной, не молчание.
7. **Stop/switch доминируют**: stop очищает всё; switch отменяет всё до gate.

### 7.4 Параллельные сценарии

| Сценарий | Требуемое поведение |
|---|---|
| PTT во время входящего синтеза | OUT ждёт максимум текущую клаузу IN (или preempt на границе), затем идёт первым |
| PTT во время switch | быстрый отказ `tts_switching` или короткое ожидание; не 20 с |
| chunk (входящий) во время PTT | входящий буферизуется/мержится, не блокирует OUT |
| incoming во время incoming | строго по одному, merge при переполнении (max 3) |
| switch во время PTT | cancel-before-switch: PTT отменяется с явной причиной; пользователь видит, что фраза не озвучена |
| stop во время любого | gate не ждётся: cancel и teardown; ровно одно терминальное событие на запрос |
| ack во время switch | старый epoch игнорируется |

### 7.5 Параметры, требующие измерения (не фиксировать сейчас)

| Параметр | Стартовое значение | База | Как измерить |
|---|---|---|---|
| credit_ms на sink | 500 мс (`ESTIMATED`) | Stage 2 spec §4.3 «ack every ~200 ms / 500 ms audio» | soak: underrun vs задержка |
| in-flight cap | 30 с на sink (`DERIVED` из `STREAM_MAX_SEC`) | существующий cap | underrun/память на реальном устройстве |
| lookahead | 1 клауза (`ESTIMATED`) | дизайн | TTFA и underrun |
| drain timeout switch | 2 с (`ESTIMATED`) | нет данных | замер худшей клаузы Zonos/Qwen |
| gate timeout | 5 с (`ESTIMATED`) | нет данных | окно загрузки |
| ack period | 200 мс (`ESTIMATED`) | spec §4.3 | overhead и точность credit |
| no-ack pause | 3 с (`ESTIMATED`) | spec §4.3 | поведение при подвисшем GUI |

---

## (8) Adaptive Buffer

### 8.1 Сигналы (только из реальных колбэков)

| Сигнал | Источник | Считается? |
|---|---|---|
| Недостаток заполнения при активном незавершённом запросе | `note_callback(needed, filled)` | **да** — реальный underrun |
| Частичный недобор (filled > 0, но < needed) | `partial_underruns` | **да** |
| Терминальный хвост завершённого запроса | `tail_callbacks`/`tail_frames` | **нет** |
| Idle (нет активного запроса и pending) | `idle_callbacks` | **нет** |
| Глубина очереди на входе колбэка | pending/totals | да (для watermarks) |
| Интервалы прихода чанков | timeline (`enqueued_ts`, `dequeued_ts`) | да |
| played/buffered | ledger | да (но не as playback по push) |

### 8.2 Правила

1. **Никогда не скрывать реальный underrun.** Счётчик увеличивается всегда,
   даже если контроллер тут же увеличил pre-roll.
2. **Терминальный хвост ≠ голодание** (D-21), не влияет на pre-roll.
3. **Нет неограниченного роста задержки:** pre-roll ограничен `max`; при
   отсутствии underrun долго — уменьшение.
4. **Pre-roll/watermarks:**
   - `pre_roll_ms` — сколько буфера накопить до старта;
   - `low_watermark` — ниже него увеличить pre-roll (если был underrun);
   - `high_watermark` — выше него не синтезировать (credit);
   - `min`/`max` pre-roll;
   - `hysteresis` — изменение только после N событий;
   - `cooldown` — не менять чаще, чем раз в X секунд;
   - `reset on reopen` — при reopen устройства pre-roll сбрасывается к default
     (новый поток = новые часы/буфер), история played_ms не пересчитывается.
5. **Per-sink независимость:** cable/monitor/playback/incoming имеют свои
   контроллеры; переполнение одного не меняет другой.
6. **Увеличение:** на реальном underrun +1 блок (или +50 %?) с ограничением max.
   **Уменьшение:** после M последовательных здоровых колбэков −1 блок, не ниже min.
7. **Не менять решение о том, что играть:** buffer только регулирует pre-roll и
   credit; порядок запросов у scheduler.

### 8.3 Параметры: база и способ проверки

| Параметр | Значение | База | Проверка |
|---|---|---|---|
| `pre_roll_min` | 1 блок устройства (≈21 мс при 1024/48k) | минимальный, чтобы не голодать в одном колбэке | runtime под нагрузкой |
| `pre_roll_default` | 167 мс | Stage 1 simulation (`MEASURED` simulation, 0 underrun) | повторить на реальном WASAPI |
| `pre_roll_max` | ≈500 мс | `ESTIMATED`; больше скрывает задержку | замер T6/T7 и underrun |
| `low_watermark` | 50 % pre-roll | `ESTIMATED` | sweep |
| `high_watermark` | credit_ms | `ESTIMATED` | soak |
| `increase_step` | +1 блок | `ESTIMATED` | sweep |
| `decrease_step` | −1 блок | `ESTIMATED` | sweep |
| `healthy_callbacks_before_decrease` | 50 (≈1 с) | `ESTIMATED` | sweep |
| `hysteresis` | 2 события | `ESTIMATED` | sweep |
| `cooldown` | 2 с | `ESTIMATED` | sweep |
| `reset_on_reopen` | да | новый поток = новый буфер | unit |
| `max_consecutive_underruns` (сигнал) | уже считается ledger'ом | `MEASURED` поле | runtime |

**Правило приёмки:** каждое число попадает в код только с ��аписью «база +
метод проверки» в TEST_RESULTS. Пока число `ESTIMATED` — оно не гарантия.

---

## (9) Playback Owner and Sink Adapters

### 9.1 Логическое объединение без объединения физических потоков

**Один логический владелец на sink** (M-05/M-06) означает: один реестр запросов,
один buffer, один набор played/buffered/underrun, одна политика reopen. Это
**не** означает один PortAudio-поток: кабель, наушники, fallback playback и
fallback incoming остаются физически разными потоками (разные устройства,
разные callback'и). Их нельзя слить: у них разные endpoints и разные жизненные
циклы.

| Sink | Физический поток | Логический владелец | Что остаётся в host |
|---|---|---|---|
| `cable_out` | `MicBridge._out` | M-06 adapter | CABLE-микс, duck, мягкий лимитер, microphone mix |
| `monitor_out` | `MicBridge._mon` | M-06 adapter | monitor gain, reopen, входящий дубль |
| `playback_out` (fallback) | `LiveEngine._play_stream` | M-06 adapter | открытие при отсутствии моста |
| `incoming_out` (fallback) | `LiveEngine._incoming_stream` | M-06 adapter | ресемплинг очереди, rate negotiation |

### 9.2 Контракт adapter'а (дизайн, без кода)

```
open(sink, rate_hint) -> ActualFormat
submit(sink, request_id, pcm, source_rate) -> Accepted | Rejected(reason)
cancel(sink, request_id, reason) -> DiscardedSamples
flush(sink, reason)
snapshot(sink) -> {played_ms, buffered_ms, underruns, ...}
close(sink)
```

Один adapter на физический поток; один logical sink registry на процесс.
`request_id` проходит через все адаптеры одного sink.

### 9.3 MicBridge contract preserved

Публичный контракт `MicBridge` не меняется при миграции: `start`, `stop`,
`push_pcm(pcm, sr, request_id, op_id)`, `push_incoming_pcm(pcm, sr, request_id)`,
`play_phrase`, `clear_stream`, `stream_pending`, `set_gains`, `set_duck`,
`ensure_alive`, `status`, `metrics_snapshot`. Новый playback owner может
реализовать их через adapter, но вызывающий код (live_engine) не переписывается
в той же фазе.

### 9.4 Входящий звук никогда не идёт в виртуальный микрофон

`push_incoming_pcm` пишет только в `_mon_q` (монитор), не в `_stream_q`
(кабель). Это критично: иначе русский TTS попадёт в виртуальный микрофон и
вернётся в игру/ASR. Инвариант:

- в коде: `push_incoming_pcm` не касается `_stream_q`;
- в тестах: unit на отсутствие записи в `_stream_q`;
- в runtime: loopback кабеля молчит во время входящего TTS.

При смене playback owner этот инвариант проверяется на каждом adapter'е: у
`incoming_out` нет пути в cable sink вообще.

---

## (10) IPC Additive Events

### 10.1 Схемы (аддитивно к JSON-lines v3, `PROTOCOL_VERSION` не меняется)

| Событие | Направление | Поля (минимум) | Владелец |
|---|---|---|---|
| `stream_start` | engine → app | request_id, op_id, seq, dir, backend, sample_rate, attempt | engine (M-10) |
| `chunk` | engine → app | существующие + request_id, offset_samples, sample_rate | engine |
| `stream_end` | engine → app | request_id, outcome (`completed`/`cancelled`/`failed`/`partial_failed`), first_chunk_ms, synth_ms, audio_ms | engine |
| `stream_metrics` | engine → app | request_id, агрегаты TTFA/T3–T9, gate_wait_ms, queue_wait_ms; без текста/аудио/эмбеддингов | engine (M-07) |
| `ack` | app → engine | request_id, sink, epoch, played_ms, buffered_ms, sample_rate, ts | playback owner (GUI) |
| `cancel` | app → engine | request_id, reason | app |
| `flush` | app → engine | sink, reason | app |

### 10.2 request_id: один владелец

- **Правило:** ровно один аллокатор на запрос. Канонический аллокатор — engine
  (M-10): он принимает запрос и присваивает `request_id`, который неизменен и
  эхо-ится во всех событиях.
- Для `incoming_speak` GUI уже имеет `in-N`; он передаёт предлагаемый id, engine
  его принимает и эхо-ит (обратная совместимость), но не изобретает второй.
- `op_id` остаётся диагностическим id, созданным GUI на PTT; он не заменяет
  `request_id`.
- При переиспользовании id обязателен `attempt/epoch`; события старого epoch
  игнорируются.

### 10.3 Семантика ack

- ack отправляет **playback owner** (потребитель), не producer синтеза.
- `played_ms` — кумулятивно по запросу на sink, монотонно; `buffered_ms` ��
  принято и не потреблено; `sample_rate` — текущая частота sink; `epoch` —
  попытка.
- ack **не** означает завершение запроса: завершение синтеза — `stream_end`,
  завершение проигрывания — финальный ack (`played == pushed`) или терминальное
  состояние ledger.
- ack никогда не подтверждает dropped/discarded как played.
- Дубликаты: побеждает максимум `(epoch, played_ms)`; ack после terminal
  игнорируется, кроме финального учёта.
- Поздний chunk после terminal отбрасывается по `(request_id, epoch, offset)`.

### 10.4 Медленный GUI, backpressure, неблокирующее чтение

- Engine **никогда** не ждёт GUI: `emit` не блокируется на обработке; если транспорт
  переполнен, коалессируются метрики/дропаются необязательные события, но не
  синтез и не терминальные события.
- `_lines` в GUI сегодня без границы; перед включением stream-событий нужен
  bound и политика (coalesce `stream_metrics`, drop stale chunks) — иначе
  медленный GUI = рост памяти.
- Backpressure идёт от ack к синтезу (credit), а не к чтению stdin.
- **Никогда не блокировать чтение команд во время синтеза:** `translate` и
  `speak` выносятся в worker; IPC-цикл только ставит в очередь. Сегодня
  `translate`/`speak` inline (факт §7.1).
- Никакого нового транспорта: остаются JSON-lines stdin/stdout. Никакого
  protocol change сейчас: события добавляются после утверждения контракта и
  тестов совместимости.

---

## (11) Stage 1 Linkage

| Показатель | Значение | Метка | Источник |
|---|---|---|---|
| TTFA HF-порт (production baseline) RU short/medium/long | 1106 / 1520 / 1639 мс | `MEASURED` | Stage 1 report §TTFA |
| TTFA prefix (полные кодбуки) | ~288–330 мс (P50 ~296–310) | `MEASURED` | Stage 1 §proto |
| TTFA early partial decode (k=1) | 90–96 мс | `MEASURED` | Stage 1 §early |
| First chunk ready (полные/early) | ~318–330 / ~110–152 мс | `MEASURED` | Stage 1 |
| SNR ранних стыков (полные) | 40–54 дБ | `MEASURED` | Stage 1 |
| SNR early partial | 17–32 дБ | `MEASURED` | Stage 1 |

**Что это значит для Stage 3:**

- Это **прототип вне прода** (`experiments/zonos_prefix_streaming`), не
  production integration. Установленный HF-порт не стримит и остаётся 1106–1639 мс.
- Prefix-декодер подключается только за существующим `TtsBackend.stream` и
  только после scheduler/buffer/owner (фазы M3–M5), отдельной фазой M6.
- **Early partial decode выключен по умолчанию** до (а) quality gate по SNR и
  стыкам и (б) blind listening: 17–32 дБ не доказывает качество, а TTFA 90 мс
  не доказывает, что звук приемлем.
- TTFA ≠ playback start ≠ audible start: prefix-числа не подменяют T7.

---

## (12) Migration Strategy

Инкрементальная, обратимая миграция. Каждая фаза оставляет продукт рабочим и
имеет feature flag / rollback. Ни одна фаза не удаляет старый механизм до
приёмки новой.

| Фаза | Что делается | Поглощается | Временно остаётся | Единственный владелец | Тесты | Exit criteria | Rollback |
|---|---|---|---|---|---|---|---|
| **M0** (сейчас) | инструментация шагов 1–5, документы, инвентаризация | — | все старые пути | прежние | 1078 OK, 1 skip (шаг 5) | отчёт принят | docs only |
| **M1** | заморозка контрактов: request_id/epoch, ack-схема, provenance-тесты; ack-транспорт аддитивно **без влияния на звук**; bound `_lines` | `incoming_seq` → request_id (adapt) | всё остальное | старые playback-владельцы; ledger — источник ack | unit ack/provenance; regression | ack не меняет PCM; инварианты I-1…I-12 зелёные | выключить ack feature flag |
| **M2** | `CancellationManager` + `CancelToken`; cancellable gate; switch-транзакция; attempt generation | `Engine.gen`, `_tts_seq`, `_incoming_floor` | `_TtsGate` как primitive | M-08/M-09 | unit: cancel в gate, stale load, одна модель, recovery | PTT во время switch не ждёт > X; READY только от текущей попытки | старый `switch_tts` за флагом |
| **M3** | scheduler: вынести `translate`/`speak` из IPC-цикла; приоритеты; credit; merge policy | `LiveEngine._queue/_pump_queue`, `_incoming_jobs` | `_TtsGate` внутри scheduler | M-04 | unit + IPC responsiveness (< 50 мс во время синтеза) | следующая команда читается < 50 мс; порядок приоритетов соблюдён | inline-путь за флагом |
| **M4** | Adaptive Buffer на существующих сигналах ledger | — | ledger | M-05 | replay таймлайнов; реальное устройство; 0 underrun на трассах | 0 реальных underrun на принятых трассах; хвост не считается; нет роста задержки | фиксированный pre-roll |
| **M5** | единый playback owner на sink через adapters | `_play_queue`, `_incoming_q`, `_stream_q`, `_mon_q` (частично) | CABLE-микс и duck в MicBridge | M-06 | parity bridge on/off; оба sink; reopen; входящий не в кабель | один callback на sink; маршрутизация идентична; нет двойного воспроизведения | старый путь за флагом один релиз |
| **M6** | удаление поглощённых механизмов; prefix-декодер за backend-интерфейсом (отдельно, по Stage 1) | остатки старых guards | clause fallback | M-02/M-04 | полный набор + эксперимент Stage 1 | нет двух владельцев; регрессии нет | вернуть старый flag |

**Контрольные точки:** после каждой фазы — `git diff` только по ожидаемым файлам,
полный набор тестов, `compileall`, runtime-проверка на железе, запись в
TEST_RESULTS. Ни одна фаза не объявляет Stage 3 завершённым.

---

## (13) Test / Acceptance Table

| ID | Требование | Класс доказательства | Сейчас | Блокирует |
|---|---|---|---|---|
| T-01 | played_ms только из device callback | unit (инъекция) | PASS (33 теста шага 1) | M1 |
| T-02 | push/drop/cancel/flush/rescale не меняют played_ms | unit | PASS | M1 |
| T-03 | баланс записи и sink totals, rescale без двойного счёта | unit + runtime G | PASS (G 20/20) | M1 |
| T-04 | tail ≠ underrun; реальный underrun не скрыт | unit + soak | PASS (9 тестов; 1 реальный underrun в soak) | M4 |
| T-05 | входящий не попадает в кабель | unit + loopback | PASS (loopback 0,942–0,952) | M5 |
| T-06 | cancel-before-switch: PTT не ждёт загрузку | unit (fake backend) | **FAIL** (не реализовано) | M2 |
| T-07 | cancel во время ожидания gate | unit | **FAIL** | M2 |
| T-08 | stale load никогда не READY | unit | PASS частично (`_tts_attempt_stale`) | M2 |
| T-09 | одна модель в памяти | unit + code | PASS (unload до load) | M2 |
| T-10 | восстановление после ошибки switch | unit + ручной | PARTIAL | M2 |
| T-11 | IPC-цикл читает следующую команду во время синтеза | runtime/integration | **FAIL** (inline translate/speak) | M3 |
| T-12 | приоритеты и preemption на границе | unit + runtime | **FAIL** (нет scheduler) | M3 |
| T-13 | credit window по ack, backpressure без ack | unit + soak | **FAIL** (нет ack) | M1/M3 |
| T-14 | adaptive pre-roll: 0 underrun, нет роста задержки | runtime (реальные трассы) | **FAIL** (нет adaptive) | M4 |
| T-15 | reopen не пересчитывает историю played_ms | unit + runtime | PASS (production path), PARTIAL (forced rate +8,84 %) | M4/M5 |
| T-16 | один playback owner на sink, parity | runtime | **FAIL** (два владельца) | M5 |
| T-17 | MicBridge contract не изменён | unit parity | REQUIRED на M5 | M5 |
| T-18 | ack монотонен, epoch, terminal | unit | **FAIL** (нет ack) | M1 |
| T-19 | медленный GUI не блокирует движок и не растёт безгранично | integration | PARTIAL (`_lines` unbounded) | M1 |
| T-20 | monitor reopen: нет deadlock (риск R-04) | unit repro, затем runtime | **UNVERIFIED** | M5 |
| T-21 | fallback playback: start после publish (риск R-05) | unit repro | **UNVERIFIED** | M5 |
| T-22 | входящая PCM-очередь ограничена (R-06) | unit + runtime | **FAIL** (нет cap) | M4 |
| T-23 | 30/60-мин soak без утечек и с честными underrun | runtime | PARTIAL (30 мин есть; 60 мин нет) | M4/M5 |
| T-24 | audible start (T7 не только loopback) | runtime + микрофон | **UNVERIFIED** | Stage 5 |
| T-25 | полный набор тестов без регрессии | unit | PASS на базе (1078 OK, 1 skip; в этом ревью не запускались) | все |

---

## (14) Risks, Unknowns, UNVERIFIED

| ID | Риск/неизвестность | Класс | Доказательство | Что проверит |
|---|---|---|---|---|
| R-01 | Слышимый старт измерен только loopback-ом (T7), не услышан; акустический путь не измерен | UNVERIFIED | шаги 2–5 §T6/T7 | синхронизированный независимый микрофон |
| R-02 | Одна машина, WASAPI shared mode; exclusive/USB re-plug не проверены | UNVERIFIED | шаги 2–5 §11 | другое железо/режимы |
| R-03 | Monitor reopen **отбрасывает** очередь, а не ресемплит; при смене частоты без отмены played_ms завышается (+8,84 % в вынужденном сценарии) | PARTIAL | шаг 4 §6 | adaptive buffer + reopen-политика |
| R-04 | **Порядок замков в `_open_monitor`:** ветка `_closing` держит `MicBridge._lock` вокруг `stream.stop()`; `_mix_mon` берёт тот же замок. Тот же класс, что доказанный P0-1 входящего пути, но **не воспроизведён** | **P1 risk, не дефект** | код `mic_bridge.py` `_open_monitor`; шаг 5 §3 (аналогия) | детерминированный unit: fake stream с `stop()`, ждущим callback; callback ждёт `_lock`; watchdog. При воспроизведении → P0 |
| R-05 | **Fallback playback start-before-publish:** `_ensure_playback` вызывает `stream.start()` до публикации `_play_sr` и ресемплированной очереди под `_play_lock`; callback может забрать source-rate сэмплы по старой частоте | **P1 risk** | код `live_engine.py` `_ensure_playback` | unit: fake OutputStream, вызывающий callback из `start()`; push 24k → open 48k; сверить played_ms и consumed |
| R-06 | Входящая PCM-очередь `_incoming_q` **не имеет cap** (в отличие от `_stream_q`/`_mon_q` 30 с); при незакрытом потоке растёт | **P1** | код `live_engine.py`; шаг 5 §11 | cap по секундам + drop через ledger; soak |
| R-07 | `_incoming_retry_at` читается/пишется частично вне `_incoming_lock` | P2 | код `_open_incoming_stream`/`_ensure_incoming_playback` | перенести под замок или задокументировать |
| R-08 | RSS шумный, зависит от harness; нельзя делать вывод об утечке по RSS | UNVERIFIED | шаги 4–5 §11 | счётчики записей/ledger, а не RSS |
| R-09 | **Один реальный underrun (2400 кадров) в 30-мин soak шага 5** не должен быть скрыт или обнулён | факт | шаг 5 §7 | сохранять в TEST_RESULTS; adaptive buffer не «сглаживает» его |
| R-10 | `_TtsGate` без отмены и с потенциальным starvation IN под непрерывным OUT | P1 | код `_TtsGate` | token/timeout + aging policy |
| R-11 | `translate`/`speak` inline в IPC-цикле: отмена не доходит до синтеза | **P0** | код `live_translate.py` main loop | scheduler M3 |
| R-12 | Нет ack-транспорта и epoch: scheduler не может использовать credit | **P0** | §5.4 | M1 |
| R-13 | Seq reuse перезаписывает историю; retention может удалить последнюю запись id | P2 | шаг 4 §7 | epoch + snapshot contract |
| R-14 | `buffered_ms` приблизительна для запроса, пересекающего смену частоты | P2 | шаг 5 §11 | per-segment accounting |
| R-15 | Early partial decode (17–32 дБ) может ухудшить разборчивость | P1 | Stage 1 §E | blind listening + quality gate; off by default |
| R-16 | Нет 60-мин soak; RAM-бюджет движка не задан | P1 | Stage 2 review §11 | RAM budget + 60-мин прогон |
| R-17 | Legacy `IncomingTTSProvider` (Tk) не учитывает request_id → unattributed | P2 | код `incoming_tts.py` | retire вместе с Tk (F-07) |
| R-18 | Undocumented гонки `_clear_play` vs `_ensure_playback` (две стрим-сессии fallback) | P2 | анализ §3 | unit-тест при M5 |

---

## (15) Final Verdict

**APPROVE WITH CONDITIONS.**

Дизайн Stage 3 принимается как направление и как основа для миграции при
условиях ниже. Это **не** принятие реализации: Stage 3 остаётся `IN PROGRESS`,
Stage 1 — `IN PROGRESS`, Stage 2 — `REVIEW`.

### P0 (до следующего интеграционного шага)

| ID | Условие | Где закрывается |
|---|---|---|
| P0-1 | **Absorption contract принят как правило:** ни одного второго control plane (gen, queue cap, playback deque, ledger). | §4; M1 |
| P0-2 | **`played_ms`/`buffered_ms` provenance зафиксирован**, ack несёт только consumer-факты, монотонен, с epoch. | §5; M1 |
| P0-3 | **Cancel-before-switch:** отмена до gate, gate с токеном/таймаутом, PTT не ждёт загрузку, stale load не READY, одна модель, восстановление после ошибки. | §6; M2 |
| P0-4 | **Синтез вне IPC-цикла:** `translate`/`speak` в worker; команда читается во время синтеза. | §7; M3 |
| P0-5 | **Adaptive buffer не скрывает реальный underrun** и не считает tail/idle голоданием; все числа с базой и методом проверки. | §8; M4 |

### P1

- R-04: monitor reopen lock-order — воспроизвести детерминированно; при подтверждении P0.
- R-05: fallback playback start-before-publish — unit-repro.
- R-06: ограничить входящую PCM-очередь.
- R-10: отменяемый gate и политика против starvation.
- R-03: monitor reopen discard/rate accounting.
- R-15: early partial decode off by default до quality gate и blind listening.
- R-16: RAM-бюджет движка и 60-мин soak.
- T-19: граница `_lines` и политика для медленного GUI.
- T-03/T-18: epoch в ledger/ack и тест монотонности.
- T-23: честный учёт единственного реального underrun в soak.

### P2

- R-07: `_incoming_retry_at` под замком.
- R-08: не делать выводов об утечке по RSS.
- R-13: seq reuse/history.
- R-14: `buffered_ms` при смешанной частоте.
- R-17: legacy `IncomingTTSProvider`.
- R-18: `_clear_play`/`_ensure_playback` гонка.

### Решения владельца

1. Принять absorption contract (§4) как обязательное правило Stage 3.
2. Принять provenance-контракт (§5) и ack как единственный feedback от playback.
3. Утвердить cancel-before-switch (§6) и бюджет таймаутов switch (числа требуют измерения).
4. Подтвердить, что early partial decode остаётся **off by default** до quality gate и blind listening.
5. Согласовать порядок: Stage 3 M1–M2 (ack + cancellation) до интеграции prefix-декодера Stage 1; либо явно выбрать другой порядок.
6. Согласовать ограничение входящей очереди и политику drop (§14 R-06).

**Рекомендованный следующий шаг:** M1 из §12 — заморозить контракты (`request_id`/epoch, ack-схема, provenance-тесты) и добавить ack аддитивно **без изменения звука**; параллельно детерминированными тестами проверить R-04/R-05. Никакой реализации scheduler/buffer/owner до принятия владельцем этого ревью.
