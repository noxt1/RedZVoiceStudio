# STAGE_3_M1_PLAYBACK_ACK_RUNTIME_VERIFICATION

Stage 3, M1: заморозка ACK-контракта, аддитивная доставка ACK по существующему
IPC, детерминированная проверка рисков R-04 (порядок замков монитора) и R-05
(публикация fallback playback), замер блокировки IPC-цикла синтезом.

| Поле | Значение |
|---|---|
| Документ | `REPORTS/STAGE_3_M1_PLAYBACK_ACK_RUNTIME_VERIFICATION.md` |
| Версия | 1.0 |
| Дата | 2026-12-09 |
| Репозиторий | `C:\Users\cyril\Downloads\123\redz_mx_soundboard` |
| База | локальный коммит `b22a67b` (Stage 3 Architecture Review), потомок `5369f033c7e51c18f7f2c4ec3ee334b115058023` |
| Рабочая ветка | `feat/stage3-m1-playback-ack-2026-12-09` от `b22a67b` |
| `main` | `9fc19e4` — не тронут; push/merge не выполнялись |
| Этап ROADMAP | Stage 3, фаза M1 (контракты и ACK); Stage 3 остаётся `IN PROGRESS` |
| Границы M1 | нет scheduler, adaptive buffer, единого playback owner, переписывания MicBridge/LiveEngine, изменений TTS/ASR/MT, маршрутов, частот, очередей и IPC-транспорта |

Статусы: **PASS / FAIL / PARTIAL / UNVERIFIED / NOT APPLICABLE**. Mock-тест не
поднимает runtime-утверждение до PASS. Метки доказательств: `MEASURED`,
`DERIVED`, `ESTIMATED`, `UNVERIFIED`.

---

## 1. Base

| Проверка | Команда | Результат |
|---|---|---|
| `b22a67b` существует | `git rev-parse --verify b22a67b^{commit}` | `b22a67b7122b53fb3aefa48a5ee6f2a3eb96de19` |
| Потомок `5369f03` | `git merge-base --is-ancestor 5369f033c7e51c18f7f2c4ec3ee334b115058023 b22a67b` | exit 0 (является) |
| Ревью содержит решения D-22…D-25 | `git show b22a67b:01-ПРОЕКТ/Documentation/DECISIONS.md` | D-22, D-23, D-24, D-25 присутствуют |
| Файл ревью на базе | `git ls-tree -r b22a67b` | `Documentation/REPORTS/STAGE_3_ARCHITECTURE_INTEGRATION_REVIEW.md` |
| `main` | `git rev-parse main` | `9fc19e499c0b03758f12fd04cb092099884f1f98`, не изменялся |
| Рабочее дерево | `git status --short` | чисто, кроме untracked-документов пользователя в `Documentation/AUDIT/` (не тронуты) |

Предварительный baseline на `b22a67b` до любых изменений:

| Команда | Результат |
|---|---|
| `python -m compileall -q app tools tests` | exit 0 |
| `python -m unittest discover -s tests -q` | **Ran 1078 tests — OK (skipped=1)**, 65,862 с |

Baseline сходится с указанным в задании (1078 OK, 1 skip от шага 5).
`Documentation/README.md` от 2026-12-08 устарел по runtime-числам (в нём 933
теста): истина — код и документы базы `b22a67b`, где 1078.

---

## 2. Frozen ACK contract

Контракт заморожен **до** изменения production-кода и зафиксирован в
`DECISIONS.md` (D-26, D-27). Нормативные правила:

1. Принимаются ровно три события: `registered`, `buffered`, `consumed`.
2. `registered` — запрос известен sink'у, PCM ещё не в аудио-буфере.
3. `buffered` — PCM принят sink'ом и учтён в его буфере, но не сыгран.
4. `consumed` — device callback реально забрал кадры. **Только `consumed`
   может увеличивать `played_ms`.**
5. `buffered_ms` никогда не считается сыгранным; `push`/`accepted`/`buffered`
   не являются подтверждением воспроизведения.
6. `consumed` несёт накопленное число кадров в пределах эпохи, поэтому диапазон
   кадров однозначен: `(предыдущее значение той же эпохи, frames]`.
7. Дубликаты не учитываются дважды; событие старой эпохи не меняет состояние
   новой; разные sink'и не смешиваются; порядок событий одного запроса
   однозначен по `seq`; `seq` не переиспользуется в своей области.
8. Уже сыгранные кадры остаются `consumed` после отмены; `dropped`/`discarded`
   никогда не становятся `consumed`; поздний ACK не открывает терминальное
   состояние заново.
9. Потеря ACK не означает потерю аудио: внутренний ledger остаётся
   авторитетным источником.

**Изменение решения относительно эскиза ревью (§10.1).** Ревью предлагало
строку ack с полями `request_id, sink, epoch, played_ms, buffered_ms,
sample_rate, ts`. M1 фиксирует другой набор: `request_id, epoch, sink_id, seq,
kind, frames, sample_rate, timestamp`. Причина: без `kind` три события
неразличимы, без `seq` невозможны идемпотентность и порядок, а `played_ms` в
ACK дублировал бы владельца (`SinkLedger`) и провоцировал пересчёт в
потребителе. `sink` переименован в `sink_id`, `ts` — в `timestamp` (монотонный).
Ревью не переписывалось: это явное уточнение контракта, записанное в D-26.

---

## 3. Definitions: request_id, epoch, sink_id, seq

| Понятие | Поле ACK | Владелец | Область (scope) | Когда меняется | Чем НЕ является |
|---|---|---|---|---|---|
| `request_id` | да | Engine (канонический аллокатор; GUI предлагает `in-N`) | один логический запрос; уникален до терминального состояния, затем может переиспользоваться | создаётся на запрос; `out-<seq>` (`LiveTranslator.seq`), `in-<N>` (`LiveEngine._incoming_seq`) | не sink, не поколение |
| `epoch` | да | `AckTracker` (playback owner sink'а) | **эпоха выходного потока sink**: один счётчик на `sink_id`, общий для всех запросов | при переоткрытии/смене частоты выходного потока (`note_sink_rate`); монотонно, никогда не сбрасывается в пределах запуска GUI | не поколение движка, не поколение запроса, не `seq` |
| `sink_id` | да | playback owner | один логический sink на запуск GUI: `cable_out`, `monitor_out`, `playback_out`, `incoming_out` | не меняется при переоткрытии потока | не физический device index |
| `seq` | да | `AckTracker` | **номер ACK** на (запуск отправителя, `sink_id`) | на каждое созданное событие; монотонно; не сбрасывается ни при reopen, ни при рестарте движка | не номер кадра, не поколение запроса |
| Поколение процесса движка | нет | `LiveTranslator._proc_gen` | один процесс движка | при старте нового процесса | не эпоха ACK |
| Поколение запроса | нет (переносится `registered` + `seq`) | `SinkLedger._Request.reopen` | пара (`request_id`, sink) | когда `request_id` переиспользован после терминального состояния | не `epoch` |

Правило: эти четыре сущности никогда не смешиваются. `epoch` в ACK всегда
означает эпоху sink'а. Переиспользование `request_id` обнаруживается трекером
по смене `created_ts` или переходу terminal→active и передаётся барьером
`registered`; событие старого цикла отбрасывается по `seq`.

---

## 4. Event schema and examples

Транспортный конверт: `{"cmd": "ack"}` (JSON-lines, существующий stdin).
Поля события:

| Поле | Тип | Обязательно | Смысл |
|---|---|---|---|
| `request_id` | str, непустой | да | логический запрос |
| `epoch` | int ≥ 1 | да | эпоха выходного потока sink |
| `sink_id` | str, непустой | да | логический sink |
| `seq` | int ≥ 1 | да | номер ACK, монотонный на (отправитель, sink) |
| `kind` | `registered`/`buffered`/`consumed` | да | тип события |
| `frames` | int ≥ 0 | да | `registered` — 0; `buffered` — текущий остаток (gauge); `consumed` — накопленные кадры в пределах эпохи (> 0) |
| `sample_rate` | int ≥ 0 | да | частота потока sink на момент события |
| `timestamp` | float ≥ 0 | да | монотонное время отправителя (`time.monotonic`) |

Примеры (сокращённые значения):

```json
{"cmd":"ack","request_id":"out-3","epoch":1,"sink_id":"cable_out","seq":41,"kind":"registered","frames":0,"sample_rate":48000,"timestamp":12345.678}
{"cmd":"ack","request_id":"out-3","epoch":1,"sink_id":"cable_out","seq":42,"kind":"buffered","frames":24000,"sample_rate":48000,"timestamp":12345.679}
{"cmd":"ack","request_id":"out-3","epoch":1,"sink_id":"cable_out","seq":43,"kind":"consumed","frames":2048,"sample_rate":48000,"timestamp":12345.721}
```

Валидация формы (`playback_ack.validate_ack`, движок — та же проверка inline)
отклоняет: не-словарь, чужой `cmd`, пустые id, неизвестный `kind`,
отрицательные/не-int счётчики, `epoch`/`seq` < 1, `consumed` с `frames` = 0,
отрицательный `timestamp`. Неизвестные поля игнорируются (аддитивность).

---

## 5. accepted / buffered / consumed semantics

| Событие | Что подтверждает | Что НЕ подтверждает | Источник в ledger |
|---|---|---|---|
| `registered` | запрос известен sink'у (создан, будет учтён) | ничего о PCM и звуке | `_Request` создана (`note_created`/первое наблюдение) |
| `buffered` | PCM принят в буфер sink'а и посчитан; `frames` — текущий остаток | не сыграно; не credit; не played | `buffered_samples` (gauge) |
| `consumed` | device callback скопировал кадры в выход; `frames` кумулятивно в эпохе | не завершение запроса; не конец синтеза | `total_samples_consumed` / `played_ms` из `note_take` |

`buffered` — абсолютный gauge: получатель присваивает значение и **никогда не
вычитает** его повторно. Уменьшение gauge может означать потребление, drop,
discard или restatement после rescale; по одному `buffered` нельзя заключить,
что именно. Достоверны только `consumed` (и сам ledger).

---

## 6. played_ms / buffered_ms semantics

**Владелец один:** `PlaybackMetrics`/`SinkLedger`. ACK-путь только читает
`ack_view`; он не вызывает `note_push`/`note_take` и не меняет ни одного
счётчика.

- `played_ms` = `Σ take × 1000 / rate_at_take`, где take сделан device callback
  и сэмплы скопированы в `outdata`. Единственная точка роста — `note_take`.
- `buffered_ms` = `buffered_samples × 1000 / sample_rate`. Что считается
  buffered: принятые в домене текущей выходной частоты сэмплы минус забранные
  callback'ом, drop и discard.
- Когда `buffered` уменьшается: `note_take` (потребление), `note_drop`
  (переполнение очереди), `cancel`/`fail` (discard остатка), `rescale`
  (пересчёт в домен новой частоты — может и увеличить, и уменьшить).
- `consumed` не пересчитывается никогда: ни cancel, ни drop, ни rescale, ни
  reopen не откатывают подтверждённое.
- Частота — эпоха: каждый take учитывается по частоте на момент take.
  Переоткрытие не пересчитывает историю по последней частоте.
- Дубликат ACK не вычитает buffered повторно: gauge идемпотентен, а дубликаты
  отбрасываются по `seq`.
- Смешанная частота: `played_ms` в ledger точна (сумма отрезков), но её
  **нельзя** вывести из `frames × 1000 / sample_rate` между сменами частоты;
  M1 не передаёт `played_ms`, поэтому потребитель обязан не пересчитывать
  историю. Это ограничение записано и не маскируется.
- Отмена сохраняет уже сыгранное; drop/discard учитываются отдельно и никогда
  не становятся consumed; reopen изолирует старые события эпохой.

---

## 7. IPC delivery mechanism

Использован существующий транспорт JSON-lines stdin/stdout (`PROTOCOL_VERSION`
= 3 не менялся).

```
SinkLedger (callback) → AckTracker (GUI thread) → LiveTranslator.send_ack
        → proc.stdin (existing pipe) → engine main loop _AckInbox.apply
```

- **Направление:** app → engine, команда `ack`.
- **Совместимость:** движок объявляет возможность в `boot` аддитивным полем
  `"ack": 1`. Старый движок поля не присылает → `LiveTranslator.ack_supported`
  = False → GUI не отправляет `ack` (иначе старый движок ответил бы
  `error: неизвестная команда` и GUI ушёл бы в ERROR). Новый движок со старым
  GUI: поле просто игнорируется.
- **Кто и когда пишет:** только GUI-поток, из `_poll` (`_drain_acks`), не чаще
  раза в 200 мс, порцией до 4 событий, и **только когда движок не занят**
  (`_busy`, `_active_cmd`, `_loading` пусты). Пока движок синтезирует, события
  копятся в трекере (по одному последнему значению на курсор) и в stdin не
  пишутся.
- **Почему промежуточный механизм (coalescing + idle gate) нужен:** `_send` —
  блокирующая запись в pipe. При inline-синтезе движок не читает stdin
  (раздел 11), и непрерывные ACK могли бы заполнить канал и заблокировать GUI
  (а вместе с ним отмену и UI). Коалесинг и запрет записи при занятом движке
  гарантируют: GUI не блокируется, задержка/потеря ACK не влияет на звук и
  ledger.
- **Владелец:** `LiveEngine` (GUI). Это не второе playback-управление: очередь
  хранит только телеметрию, никогда PCM и не влияет на маршрутизацию.
- **Граница памяти:** ≤ 8 sink'ов; ≤ 64 курсоров на sink; ≤ 1 отложенного
  события каждого вида на курсор (порядка десятков КБ). При переполнении
  удаляются сначала запечатанные (терминальные), затем самые старые курсоры;
  потери считаются (`dropped`). Внутренний ledger никогда не теряется.
- **Приёмник:** `_AckInbox` в главном цикле движка, O(1), без ответа, без
  `cmd_start`/`cmd_done`; ≤ 256 ключей, вытеснение старейших с `overflow`.
  Ошибка обработки ACK не роняет IPC.
- **Не изменены:** существующие команды/события, второй транспорт, аудиопоток,
  колбэк.

---

## 8. Proof that the callback is not blocked

- Код аудио-колбэков (`_mix_out`, `_mix_mon`, `_play_callback`,
  `_incoming_callback`) не изменён по отношению к ACK: они по-прежнему вызывают
  только `note_take`/`note_callback`. JSON, `json.dumps`, запись в stdin,
  сеть и `AckHub` в колбэке не вызываются (проверяется
  `test_callback_never_touches_ack_transport`).
- ACK читает данные через `SinkLedger.ack_view()` в GUI-потоке: короткий замок
  `SinkLedger._lock` и копия целых счётчиков, без I/O. Это тот же класс
  краткого замка, что уже используется `snapshot()`/`claim_terminal()` в
  `_poll`; новых ожиданий в колбэке не появляется.
- Сериализация ACK в JSON происходит в `LiveTranslator._send` (GUI-поток),
  после чтения ledger и никогда в колбэке.
- Тесты: `tests/test_playback_metrics.py::test_callback_does_no_io_and_is_not_blocked`,
  `tests/test_playback_ack.py::GuiDrain::test_callback_never_touches_ack_transport`,
  `tests/test_playback_ack.py::IpcTransport`.

---

## 9. Monitor lock-order results

**Путь:** `MicBridge._open_monitor` (`app/mic_bridge.py`), ветка `_closing`.

**Граф замков до исправления:**

```
_open_monitor (GUI): держит MicBridge._lock → stream.stop()
PortAudio stop(): ждёт возврата device callback
_mix_mon (callback): ждёт MicBridge._lock
```

Цикл: `_open_monitor` держит `_lock` и ждёт callback; callback ждёт `_lock`.

**Воспроизведение (детерминированное, fake stream):** `stop()` fake-потока
джойнит поток callback'а (как PortAudio), callback вызывает `_mon_callback` →
`_mix_mon` → `with self._lock`. На старом коде `stop_joined == False`, сняты
стеки: callback стоит в `mic_bridge.py:433 _mix_mon → with self._lock`,
GUI-поток — в `mic_bridge.py:329 _open_monitor → stream.stop()`. Это
**доказанный дедлок**, а не предположение (тот же класс, что P0-1 входящего
пути, шаг 5).

**Исправление (минимальное):** в ветке `_closing` решение принимается под
замком, а `stream.stop()`/`close()` выполняются **вне** `MicBridge._lock`;
поток никому не опубликован и закрывается целиком. Нормальный путь не изменён.

**Регрессия:** `tests/test_monitor_lock_order.py`, 5 тестов: доказательство
исходного дедлока, `stop()` во время callback, 10 циклов
open→callback→stop→reopen, исключение при старте нового потока, cancel/shutdown
с балансом ledger. После исправления: 5/5 OK, 0 зависаний. Реальное устройство
не проверялось (см. раздел 14).

**Статус: PASS (unit); runtime на железе UNVERIFIED.**

---

## 10. Fallback playback publication results

**Код до исправления** (`LiveEngine._ensure_playback`): `stream.start()`
выполнялся до публикации `_play_sr` и ресемплированной очереди под
`_play_lock`. Callback сразу после старта забирал сэмплы в домене источника и
учитывал их по старой частоте.

**Воспроизведение:** fake `OutputStream`, вызывающий callback синхронно из
`start()`; push 2400 кадров 24 кГц, поток открывается на 48 кГц. Старый код:
`played_ms = 100 мс` при реальных 50 мс (×2), 3 теста падали. Это
`DERIVED`+`MEASURED` в unit-модели, не догадка.

**Обратная гонка** (нельзя просто перенести событие): если опубликовать
готовность, но оставить уже потреблённые кадры без атрибуции, потерялся бы
учёт. Исправление, как D-20 для входящего пути: поток создаётся; под
`_play_lock` очередь ресемплится, rescale ledger и публикуются `_play_sr`/
`_play_stream`; только затем `start()` вне замка. При ошибке `start()`
ссылка откатывается под замком (если это всё ещё тот поток), поток
закрывается вне замка, `_play_sr` остаётся доменом очереди для следующего
кандидата. Очередь, очищенная во время открытия, закрывает незапущенный поток
без `stop()`.

**Регрессия:** `tests/test_playback_publication.py`, 8 тестов: callback сразу
после старта, основной кандидат, основной отказал → fallback, все частоты
отказали, ошибка `start()`, 5 повторных reopen, stop во время открытия, и
golden-тест «набор и порядок PCM не изменились». После исправления 8/8 OK.
Реальное устройство не проверялось.

**Статус: PASS (unit); runtime на железе UNVERIFIED.**

---

## 11. IPC concurrency results

**Факт:** главный цикл `tools/live_translate.py` обрабатывает `translate`
inline (`engine.process_outgoing(...)`), поэтому во время синтеза stdin не
читается. Это существующий P0 ревью (M3 scheduler), не дефект M1.

**Замер (реальный `main()`, fake Engine, детерминированно):** пока
`process_outgoing` удерживается, в stdin уже лежат `ping id=1`, `ack`,
`ping id=2`, `set_tts`, `unload`. Ни один не обработан: `pong` нет. После
возврата из синтеза: `pong 1` через **0,36 мс**, `pong 2` через **0,57 мс**;
`set_tts` и `unload` обработаны после. Читатель был заблокирован всё время
синтеза (200 мс в тесте; в проде — секунды ASR+MT+TTS).

| Метрика | Значение |
|---|---|
| command-to-processing time (ping) | 0,36 / 0,57 мс после освобождения цикла; всё ожидание = длительность синтеза |
| cancellation ack time | команды `cancel` в протоколе нет; отмена GUI реализуется очисткой/stop, которая тоже ждёт цикла — `UNVERIFIED` на реальном синтезе |
| IPC reader block | подтверждён: `for line in sys.stdin` не выполняет следующую итерацию до конца `process_outgoing` |
| GUI block | ACK-путь не блокирует: `_drain_acks` не пишет в stdin, пока движок занят (тест `test_busy_engine_defers_without_writing`) |

**Решение M1:** не исправлять в M1. Синтез вне IPC-цикла — фаза M3
(scheduler), полная миграция жизненного цикла синтеза запрещена. ACK-доставка
безопасна без этого: она коалесцируется и ждёт. Остаточная работа M2/M3:
очередь команд + worker, cancellable-токен, «отмена доходит до синтеза»,
bound `_lines`.

Тесты: `tests/test_ipc_synthesis_blocking.py` (2).

---

## 12. Test table

| Файл | Тестов | Что проверяет | Результат |
|---|---|---|---|
| `tests/test_playback_ack.py` | 42 | P1 ACK-матрица: события, epoch/sink, монотонность, fault injection, валидация, транспорт, GUI-drain, ack_view | PASS |
| `tests/test_monitor_lock_order.py` | 5 | R-04: доказанный дедлок старого кода, stop во время callback, 10 циклов reopen, ошибка старта, cancel/shutdown | PASS (5/5 после фикса; 1 падал до) |
| `tests/test_playback_publication.py` | 8 | R-05: callback сразу после start, основной/fallback/все отказали, ошибка start, повторный reopen, stop во время открытия, неизменность PCM | PASS (8/8 после фикса; 3 падали до) |
| `tests/test_ipc_synthesis_blocking.py` | 2 | inline-синтез блокирует команды; ack дешёвый и без событий | PASS |
| **Итого новых** | **57** | | |

Полный набор после изменений:

| Команда | Результат |
|---|---|
| `python -m compileall -q app tools tests` | exit 0 |
| `python -m unittest discover -s tests -q` | **Ran 1135 tests — OK (skipped=1)**, 61,073 с |
| `git diff --check` | exit 0 (см. раздел 15) |

1135 = 1078 базы + 57 новых. Ни один тест не удалён и не ослаблен.
Новые наборы прогнаны 5 раз подряд: 57/57 OK каждый раз (без flaky).

---

## 13. Runtime checks and limits

**Что доказано тестами:** ACK-семантика и порядок, отсутствие двойного счёта,
изоляция sink'ов и эпох, ограниченность памяти, неизменность ledger при
отправке/потере ACK; порядок замков монитора и публикация playback в
fake-моделях; блокировка IPC-цикла синтезом.

**Что НЕ доказано (честно):**

- Ни одного runtime-прогона на реальном аудиоустройстве в этом окружении не
  выполнялось: здесь нет движка с моделями, аудиоустройств, VB-CABLE, игры и
  микрофона. Поэтому:
  - слышимое изменение звука исключить нельзя только unit-тестами: golden-тест
    подтверждает, что набор и порядок PCM и маршруты в модели не изменились,
    но не акустику;
  - T6/T7, reopen монитора на железе, 30-мин soak с включёнными ACK и
    loopback-изоляция входящего остаются `UNVERIFIED`.
- Для владельца на машине с железом: `tests/runtime/stage3_step5.py` (T6/T7,
  lockstress), включить ACK, 30-мин soak, проверить
  `unattributed == 0`, `metadata_mismatches == 0`, баланс totals, отсутствие
  входящего перевода в кабеле (loopback) и субъективную идентичность звука.

Ограничения контракта: `buffered_ms` при смешанной частоте приблизительна;
если курсор создан уже после переиспользования `request_id`, первый ACK может
включить кадры предыдущего цикла (телеметрия, не звук); ACK пока не использует
scheduler как credit.

---

## 14. Remaining UNVERIFIED

1. Реальное аудиоустройство: ACK под настоящими WASAPI-колбэками, reopen
   монитора, fallback playback, 30-мин soak.
2. Слышимый старт (T7 ≠ акустика) и отсутствие слышимой разницы до/после.
3. Точная `buffered_ms` при пересечении смены частоты (приближение ledger).
4. Отмена во время реального синтеза: IPC-цикл заблокирован (M3), замер на
   fake Engine.
5. R-06 (нет cap у `_incoming_q`), bound `_lines`, monitor reopen discard,
   adaptive buffer, scheduler, единый playback owner — вне M1.
6. Credit/backpressure по ACK: приёмник M1 только учитывает; scheduler нет.

---

## 15. Actual production diff

`git diff --stat b22a67b..HEAD` (production-код; полный diff — в коммите ветки):

| Файл | Изменение |
|---|---|
| `app/playback_ack.py` | **новый**: `validate_ack`, `_Cursor`, `AckTracker`, `AckHub` — ACK-контракт отправителя (эпоха sink, seq, кумулятивный consumed, gauge buffered, запечатывание терминальных, границы памяти) |
| `app/playback_metrics.py` | аддитивно: `SinkLedger.ack_view()` и `PlaybackMetrics.ack_views()` — только чтение счётчиков под замком; семантика ledger не изменена |
| `app/mic_bridge.py` | `_open_monitor`: `stop()/close()` ветки `_closing` вынесены из-под `MicBridge._lock` (R-04) |
| `app/qtapp/live_engine.py` | ACK-hub и `_drain_acks()` в `_poll`; `ACK_INTERVAL_SEC`/`ACK_BATCH`; `_ensure_playback` публикует очередь/частоту до `start()` и запускает поток вне замка (R-05) |
| `app/live_client.py` | `ack_supported` из `boot.ack`; `send_ack()` через существующий `_send` |
| `tools/live_translate.py` | `_AckInbox` (O(1), 256 ключей), команда `ack` без `cmd_start/cmd_done`, поле `boot.ack` |

Тесты: `tests/test_playback_ack.py`, `tests/test_monitor_lock_order.py`,
`tests/test_playback_publication.py`, `tests/test_ipc_synthesis_blocking.py`.
Документы: этот отчёт, `DECISIONS.md`, `PROJECT_STATUS.md`, `ROADMAP.md`,
`CHANGELOG.md`.

Не изменялись: TTS backend/модель/параметры/частота/маршрутизация, ASR/MT,
очереди и их размеры, аудиоалгоритмы, IPC-транспорт и существующие команды и
события, scheduler, adaptive buffer, playback owner.

---

## 16. Recommendation for Stage 1

ACK-контракт заморожен, аддитивная доставка по существующему IPC проверена
unit-тестами без изменения звука; R-04 и R-05 доказаны и исправлены
минимально. Early partial decode Stage 1 остаётся **off by default** до quality
gate и blind listening (D-25): M1 не даёт оснований его включать. Следующий
шаг Stage 3 — M2 (cancel-before-switch и отменяемый gate); Stage 3 не
объявляется завершённым.

**Итог: PASS WITH CONDITIONS** — unit-уровень подтверждён, hardware runtime
остаётся `UNVERIFIED`.
