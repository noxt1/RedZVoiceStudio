# STAGE_3_STEP_1_INSTRUMENTATION

Инструментация воспроизведения Stage 3, шаг 1: played offsets по request_id,
underrun-счётчики, таймлайн запросов и учёт отмены. **Только диагностика.**

| Поле | Значение |
|---|---|
| Документ | `REPORTS/STAGE_3_STEP_1_INSTRUMENTATION.md` |
| Версия | 1.0 |
| Дата | 2026-12-09 |
| Репозиторий | `C:\Users\cyril\Downloads\123\redz_mx_soundboard` |
| Ветка | `feat/stage3-audio-instrumentation` (от `6cf31a6`) |
| База | `research/zonos-prefix-streaming-stage1-2026-12-08`, HEAD `6cf31a6` (проверено `git rev-parse`) |
| Коммит кода и тестов | `2922efa` — «feat(audio): add additive playback instrumentation for stage 3 step 1» |
| Этап ROADMAP | Stage 3, шаг 1 (инструментация существующих очередей и колбэков) |
| Статус | Код и unit-тесты — сделаны; real-device runtime — `UNVERIFIED` |

## 1. Границы

Сделано только аддитивное наблюдение. Не изменялись: Zonos prefix-декодер и
его интеграция, Streaming Scheduler, adaptive buffer, playback owner, IPC
(формат сообщений), cancellation manager, TTS backend, аудиоалгоритмы, размеры
очередей, буферизация, политика задержки, переключение моделей, ASR/MT.
Модели не загружались. Файлы не удалялись и не перемещались.

## 2. Существующая архитектура воспроизведения (по коду)

Есть четыре места, где аудио реально забирается устройством:

| Sink | Код | Очередь | Что играет |
|---|---|---|---|
| `cable_out` | `app/mic_bridge.py`, `_out_callback` → `_mix_out` | `MicBridge._stream_q` (+ `_phrase`) | исходящий перевод в кабель; счётчик `played_frames` уже существовал |
| `monitor_out` | `app/mic_bridge.py`, `_mon_callback` → `_mix_mon` | `MicBridge._mon_q` | наушники: дубль исходящего и входящий перевод |
| `playback_out` | `app/qtapp/live_engine.py`, `_play_callback` | `LiveEngine._play_queue` | fallback-выход, когда моста нет |
| `incoming_out` | `app/qtapp/live_engine.py`, `_incoming_callback` | `LiveEngine._incoming_q` | fallback-выход в наушники |

Синтез идёт в процессе движка (`tools/live_translate.py`): `Engine.speak` /
`speak_incoming` под `_TtsGate` (приоритеты OUT/IN), поколения `Engine.gen` и
`_tts_seq`, входящая очередь `_incoming_jobs` + `_incoming_worker`. Чанки
приходят в GUI событиями `chunk` (с `seq`, `op_id`) и `incoming_chunk` (с
`seq`); конец фразы — `done` / `incoming_done`.

До этой задачи у очередей не было identity: `_stream_q`/`_mon_q`/`_play_queue`/
`_incoming_q` хранили только PCM-массивы, поэтому played offsets по фразам
были невозможны, а underrun нигде не считался.

## 3. Откуда берётся каждая метрика

| Поле | Источник |
|---|---|
| `request_id` | `out-<seq>` (seq из `translate` в `LiveTranslator`) или `in-<seq>` (`LiveEngine._incoming_seq`); `unattributed` для старых вызовов без id |
| `op_id` | `chunk.op_id` (исходящий); входящий — пусто |
| `sample_rate` | частота sink на момент потребления (`MicBridge.sr`, `_mon_sr`, `_play_sr`, `SR_TTS`) |
| `total_samples_pushed` | `note_push` рядом с фактическим `append` в очередь (после ресемплинга) |
| `total_samples_consumed` | `note_take` **внутри аудио-колбэка**, ровно на `take` сэмплов, скопированных в `outdata` |
| `last_played_offset` | то же, что `total_samples_consumed` (монотонно) |
| `played_ms` | `Σ take × 1000 / sr` в `note_take` |
| `buffered_ms` | `buffered_samples × 1000 / sr`; `buffered_samples` уменьшается только в `note_take`/drop/cancel |
| `underruns`, `starved_frames` | `note_callback(frames_needed, frames_filled)` |
| `callbacks`, `insufficient_callbacks` | каждый вызов колбэка |
| `idle_callbacks` | недобор без активного запроса (простой, не underrun) |
| `max_consecutive_underruns` | серия недоборов подряд |
| `queue_wait_ms` | `dequeued_ts − enqueued_ts` |
| `playback_duration_ms` | `last_consumed_ts − playback_started_ts` |
| `request_lifetime_ms` | `terminal_ts − created_ts` |
| `cancellation_latency_ms` | `cancelled_ts − cancel_requested_ts` |
| `enqueue_to_first_consumed_ms` | `playback_started_ts − enqueued_ts` |

## 4. Формулы и инварианты

- `played_ms = consumed × 1000 / sr` (при постоянной частоте sink; при смене
  частоты суммируются отрезки по их частоте).
- `buffered_ms = max(0, buffered_samples) × 1000 / sr`.
- Обычный путь без drop/cancel: `buffered_samples = pushed − consumed`.
- Расширенный баланс: `pushed = consumed + buffered + dropped + discarded`.
- `played_ms` не меняется от `note_push`, `note_drop`, `note_reject`,
  `note_created`, `cancel`, `fail`; только от `note_take`.
- `last_played_offset` не убывает.
- Один колбэк, где звучат несколько запросов, атрибутируется по диапазонам:
  каждая запись pending хранит свой `request_id` и остаток; весь колбэк
  одному запросу не приписывается.
- Underrun = `frames_filled < frames_needed` при наличии активного запроса
  (streaming начат и не завершён) или данных в очереди. Тишина без запроса
  считается `idle_callbacks`, а не underrun.

## 5. Изменения кода

| Файл | Изменение |
|---|---|
| `app/playback_metrics.py` | новый модуль: `_Request`, `SinkLedger`, `PlaybackMetrics`; pending-метаданные параллельно PCM-очереди, счётчики, таймлайн, отмена, снимок |
| `app/mic_bridge.py` | `metrics` в MicBridge; `note_take`/`note_callback` в `_mix_out`/`_mix_mon`; `note_push`/`note_drop` в `push_pcm`/`push_incoming_pcm`/`_push_monitor`; отмена в `clear_stream`/`start`/`stop`/`set_monitor_device`; аддитивные поля в `status()`; `metrics_snapshot()` |
| `app/qtapp/live_engine.py` | `metrics` в LiveEngine; атрибуция в `_play_callback`/`_incoming_callback`; push с request_id; отмена в `_clear_play`/`_clear_incoming`; floor-отказ учитывается; таймлайн по `done`/`incoming_done`/`operation_error`; отправка сводок в существующую диагностику (`AUDIO_OUTPUT`) из GUI-потока в `_poll` |
| `tests/test_playback_metrics.py` | 33 unit-теста |

Диагностика: новых файлов логов нет, используется существующий
`app/diagnostics.py` + `tools/diagnostics_core.py`. События содержат только
request_id/op_id, числа, route/dir/status/reason_code. Тексты, PCM, эмбеддинги,
содержимое reference и персональные данные не пишутся.

## 6. Тесты

`tests/test_playback_metrics.py` (33, unittest):

- played offsets: рост только при реальном потреблении; enqueue не
  увеличивает; `buffered = pushed − consumed`; монотонность; несколько
  запросов в одном sink независимо; сумма consumed = сумме фактических take;
  отмена не откатывает played; rescale после ресемплинга.
- underrun: нет при простое; один; подряд; сброс серии; несколько sink
  независимо; счётчики и starvation time; колбэк не делает файлового I/O
  (patch `open`/`socket`); API колбэка принимает только длины, не PCM.
- таймлайн: метки и производные интервалы; enqueue ≠ playback start;
  двухфазная отмена даёт `cancellation_latency_ms`.
- отмена: до enqueue; после enqueue; во время проигрывания; после частичного
  проигрывания; несколько незаконченных чанков; отмена одного не трогает
  другой.
- интеграция: `MicBridge._mix_out`/`_mix_mon`, golden-проверка «PCM не
  изменился», `clear_stream` без отката; fallback-колбэки LiveEngine;
  отправка терминальной записи в существующую диагностику без текста/аудио.

## 7. Baseline и после изменения

Окружение: та же машина, Python 3.14.7, `TEMP`/`TMP` на `B:`.

| Когда | Команда | Результат |
|---|---|---|
| Baseline, `6cf31a6` | `python -m compileall -q app tools tests` | exit 0 |
| Baseline, `6cf31a6` | `python -m unittest discover -s tests -q` | **973 OK, 1 skip**, 66,624 с |
| После, `2922efa` | `python -m compileall -q app tools tests` | exit 0 |
| После, `2922efa` | `python -m unittest discover -s tests -q` | **1006 OK, 1 skip**, 56,737 с |

1006 = 973 существующих + 33 новых. Skip тот же (models без torch/весов).
Регрессий нет.

## 8. Доказательство сохранения поведения

- `played_frames` и выходной PCM в `_mix_out` не изменились: golden-тест
  сравнивает `outdata` побитово с поданным чанком.
- Очереди, их порядок, размеры и потребление не менялись: метаданные идут
  рядом и только читают длины; `note_*` ничего не возвращает в аудио.
- В аудио-колбэках инструментация обёрнута в `try/except`: её сбой не может
  заглушить или изменить звук.
- IPC и поток событий не менялись; добавлены только события `AUDIO_OUTPUT`
  в существующую диагностику.
- Полный набор: 973 → 1006 OK, 1 skip, 0 новых падений.
- В колбэке нет файлового I/O/сети/base64/копий PCM (проверено тестом).

## 9. Что остаётся UNVERIFIED

1. **Реальное устройство.** Unit-тесты не доказывают runtime: фактический
   темп WASAPI-колбэков, реальные underrun под нагрузкой игры, соответствие
   played offsets слышимому звуку, дрейф часов устройства, переоткрытие
   устройства и смена частоты монитора — не проверялись на железе.
2. **T7 / audible start.** played_ms — это потребление сэмплов устройством
   (T6), не слышимый старт. Маршрут до уха не измеряется.
3. **Идентичность запроса.** `seq` переиспользуется (`speak` с seq=0,
   повторные команды); один request_id после терминальной отмены может
   получить новые чанки — запись продолжит накапливать счётчики, но
   terminal_state останется от первой отмены.
4. **Legacy-вызовы без request_id** учитываются как `unattributed`, а не
   приписываются фразе; звуковая панель `play_phrase` и микрофонный вход не
   являются request и не учитываются как played offsets перевода.
5. **Монитор.** Если поток наушников открылся позже на другой частоте,
   `played_ms` для уже стоявших в очереди сэмплов считается по новой частоте;
   сэмплы точны, миллисекунды зависят от фактической частоты потребления.
6. **Отправка в диагностику** идёт из GUI-потока (`_poll`); при отсутствии
   опроса (legacy Tk-путь без Qt) записи остаются только в счётчиках MicBridge
   и ротируются после `MAX_TERMINAL_RECORDS`.

## 10. Следующий шаг

Stage 3 шаг 2 (учёт underrun на реальном устройстве) и шаги 3–6 остаются
открытыми; этот шаг не меняет playback owner, не вводит scheduler и не
интегрирует prefix-декодер. Stage 1 остаётся `IN PROGRESS`, Stage 2 —
`REVIEW`, Stage 3 полностью не реализован.
