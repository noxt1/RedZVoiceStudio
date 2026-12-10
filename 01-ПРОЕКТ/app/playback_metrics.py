"""Аддитивная инструментация воспроизведения: played offsets, underrun, таймлайн.

Зачем: Stage 3, шаг 1 (ROADMAP §6) требует наблюдать существующие очереди и
колбэки, не меняя поведения. Здесь нет ни одного решения о том, что играть:
модуль только считает сэмплы и время.

Ключевые правила:
  * played_ms растёт ТОЛЬКО когда устройство реально забрало сэмплы из
    очереди (note_take вызывается из аудио-колбэка рядом с копированием
    данных в outdata). Постановка в очередь (note_push) НЕ увеличивает
    played_ms.
  * Атрибуция идёт по диапазонам сэмплов: каждая запись pending-очереди
    помнит request_id своего чанка. Если в одном колбэке звучат несколько
    запросов, каждый берёт только свои сэмплы; весь колбэк одному запросу
    не приписывается никогда.
  * В колбэке нет файлового ввода-вывода, сети, логирования, base64 и
    копирования PCM. Только целые счётчики, короткие операции над deque и
    короткий замок на sink (никогда не держится вокруг I/O).
  * Тексты, аудио, эмбеддинги и голосовые данные сюда не попадают: только
    request_id, счётчики и метки времени.

Если атрибутировать потреблённые сэмплы не удаётся (метаданные очереди
разошлись с PCM), сэмплы идут в `unattributed_samples`, а не приписываются
наугад.
"""

from __future__ import annotations

import threading
import time
from collections import OrderedDict, deque

# Предел хранения завершённых записей на sink: активные не вытесняются.
MAX_TERMINAL_RECORDS = 256
# Возраст, после которого терминальная запись может быть удалена (0 = без
# ограничения по времени). Политика задаётся здесь, в одном месте.
MAX_TERMINAL_AGE_SEC = 300.0

ACTIVE = "active"
COMPLETED = "completed"
CANCELLED = "cancelled"
FAILED = "failed"


def _ms(samples: float, sample_rate: int) -> float:
    if not sample_rate or sample_rate <= 0:
        return 0.0
    return float(samples) * 1000.0 / float(sample_rate)


class _Request:
    """Одна запись request_id на одном sink. Только числа и короткие id."""

    __slots__ = (
        "request_id", "op_id", "sink", "sample_rate",
        "created_ts", "enqueued_ts", "dequeued_ts", "playback_started_ts",
        "last_consumed_ts", "completed_ts", "cancelled_ts", "failed_ts",
        "cancel_requested_ts", "last_update_ts",
        "terminal_state", "cancel_reason", "finished",
        "pushed", "consumed", "dropped", "discarded", "buffered",
        "played_ms", "chunks_pushed", "unfinished_chunks",
        "underruns", "starved_frames", "tail_callbacks", "tail_frames",
        "rejected_chunks", "reported",
    )

    def __init__(self, request_id: str, sink: str, sample_rate: int,
                 op_id: str, now: float) -> None:
        self.request_id = request_id
        self.op_id = op_id
        self.sink = sink
        self.sample_rate = int(sample_rate or 0)
        self.created_ts = now
        self.enqueued_ts = None
        self.dequeued_ts = None
        self.playback_started_ts = None
        self.last_consumed_ts = None
        self.completed_ts = None
        self.cancelled_ts = None
        self.failed_ts = None
        self.cancel_requested_ts = None
        self.last_update_ts = now
        self.terminal_state = ACTIVE
        self.cancel_reason = ""
        self.finished = False
        self.pushed = 0
        self.consumed = 0
        self.dropped = 0
        self.discarded = 0
        self.buffered = 0
        self.played_ms = 0.0
        self.chunks_pushed = 0
        self.unfinished_chunks = 0
        self.underruns = 0
        self.starved_frames = 0
        self.tail_callbacks = 0
        self.tail_frames = 0
        self.rejected_chunks = 0
        self.reported = False

    def terminal_ts(self):
        return (self.completed_ts or self.cancelled_ts or self.failed_ts)

    def reopen(self, now: float) -> None:
        """Новый жизненный цикл под тем же request_id (seq переиспользован).

        Счётчики сэмплов накопительные и не сбрасываются: баланс
        pushed = consumed + buffered + dropped + discarded остаётся верным.
        Сбрасываются только терминальное состояние и метки времени, иначе
        новая озвучка навсегда оставалась бы «completed» от прошлой.
        """
        self.terminal_state = ACTIVE
        self.finished = False
        self.reported = False
        self.cancel_reason = ""
        self.created_ts = now
        self.enqueued_ts = None
        self.dequeued_ts = None
        self.playback_started_ts = None
        self.last_consumed_ts = None
        self.completed_ts = None
        self.cancelled_ts = None
        self.failed_ts = None
        self.cancel_requested_ts = None
        self.last_update_ts = now

    def as_dict(self, timestamp: float) -> dict:
        terminal = self.terminal_ts()
        return {
            "request_id": self.request_id,
            "op_id": self.op_id,
            "sink": self.sink,
            "sample_rate": self.sample_rate,
            "total_samples_pushed": int(self.pushed),
            "total_samples_consumed": int(self.consumed),
            "total_samples_dropped": int(self.dropped),
            "total_samples_discarded": int(self.discarded),
            "buffered_samples": int(self.buffered),
            "played_ms": round(self.played_ms, 3),
            "buffered_ms": round(_ms(self.buffered, self.sample_rate), 3),
            "last_played_offset": int(self.consumed),
            "timestamp": timestamp,
            "last_update_ts": self.last_update_ts,
            "terminal_state": self.terminal_state,
            "cancel_reason": self.cancel_reason,
            "chunks_pushed": int(self.chunks_pushed),
            "unfinished_chunks": int(self.unfinished_chunks),
            "rejected_chunks": int(self.rejected_chunks),
            "underruns": int(self.underruns),
            "starved_frames": int(self.starved_frames),
            "tail_callbacks": int(self.tail_callbacks),
            "tail_frames": int(self.tail_frames),
            "created_ts": self.created_ts,
            "enqueued_ts": self.enqueued_ts,
            "dequeued_ts": self.dequeued_ts,
            "playback_started_ts": self.playback_started_ts,
            "last_consumed_ts": self.last_consumed_ts,
            "completed_ts": self.completed_ts,
            "cancelled_ts": self.cancelled_ts,
            "failed_ts": self.failed_ts,
            "cancel_requested_ts": self.cancel_requested_ts,
            "queue_wait_ms": _interval_ms(self.enqueued_ts, self.dequeued_ts),
            "playback_duration_ms": _interval_ms(
                self.playback_started_ts, self.last_consumed_ts),
            "request_lifetime_ms": _interval_ms(self.created_ts, terminal),
            "cancellation_latency_ms": _interval_ms(
                self.cancel_requested_ts, self.cancelled_ts),
            "enqueue_to_first_consumed_ms": _interval_ms(
                self.enqueued_ts, self.playback_started_ts),
        }


def _interval_ms(start, end) -> float | None:
    if start is None or end is None:
        return None
    return round(max(0.0, float(end) - float(start)) * 1000.0, 3)


class SinkLedger:
    """Счётчики одного sink (cable/monitor/playback/incoming).

    Потокобезопасен: короткий замок на запись. Вызывать из аудио-колбэка
    разрешено только note_take/note_callback/note_push/note_drop: они не
    делают ввода-вывода и не копируют аудио.
    """

    def __init__(self, name: str, sample_rate: int = 0,
                 clock=time.monotonic,
                 max_terminal: int = MAX_TERMINAL_RECORDS,
                 max_terminal_age: float = MAX_TERMINAL_AGE_SEC) -> None:
        self.name = name
        self.sample_rate = int(sample_rate or 0)
        self._clock = clock
        self._max_terminal = int(max_terminal)
        self._max_terminal_age = float(max_terminal_age or 0.0)
        self._lock = threading.Lock()
        # Параллельно PCM-очереди: [request_id, remaining_samples] на чанк.
        self._pending: deque[list] = deque()
        self._records: "OrderedDict[str, _Request]" = OrderedDict()
        # Агрегаты за весь жизненный цикл sink: не теряются при удалении
        # старых терминальных записей.
        self.totals = {
            "pushed": 0, "consumed": 0, "dropped": 0, "discarded": 0,
            "completed": 0, "cancelled": 0, "failed": 0,
            "records_created": 0, "records_removed": 0,
        }
        self.callbacks = 0
        self.frames_needed = 0
        self.frames_filled = 0
        self.insufficient_callbacks = 0
        self.idle_callbacks = 0
        self.underruns = 0
        self.starved_frames = 0
        self.partial_underruns = 0
        self.tail_callbacks = 0
        self.tail_frames = 0
        self.current_consecutive_underruns = 0
        self.max_consecutive_underruns = 0
        self.unattributed_samples = 0
        self.metadata_mismatches = 0
        self._last_underrun = False
        # request_id whose finished tail was the last thing taken; the next
        # insufficient callback is that tail, not starvation.
        self._tail_request_id = None

    # ---------- служебное ----------
    def _get_or_create(self, request_id: str, op_id: str = "") -> _Request:
        rec = self._records.get(request_id)
        if rec is None:
            rec = _Request(request_id, self.name, self.sample_rate,
                           op_id, self._clock())
            self._records[request_id] = rec
            self.totals["records_created"] += 1
        elif op_id and not rec.op_id:
            rec.op_id = op_id
        return rec

    def _remove_record(self, request_id: str) -> None:
        self._records.pop(request_id, None)
        self.totals["records_removed"] += 1

    def _prune(self, now: float | None = None) -> None:
        """Удалить только ненужные терминальные записи.

        Активная запись, запись с остатком в очереди или на которую ещё
        ссылаются метаданные pending, не удаляется: иначе колбэк потерял бы
        атрибуцию, а баланс сэмплов развалился.
        """
        now = self._clock() if now is None else now
        pending_ids = {entry[0] for entry in self._pending}
        if self._max_terminal_age > 0:
            for rid, rec in list(self._records.items()):
                if (rec.terminal_state == ACTIVE or rid in pending_ids
                        or rec.buffered > 0):
                    continue
                terminal = rec.terminal_ts()
                if (terminal is not None
                        and now - terminal > self._max_terminal_age):
                    self._remove_record(rid)
        terminal_ids = [
            rid for rid, rec in self._records.items()
            if rec.terminal_state != ACTIVE and rid not in pending_ids
            and rec.buffered <= 0]
        excess = len(terminal_ids) - max(0, self._max_terminal)
        for rid in terminal_ids[:max(0, excess)]:
            self._remove_record(rid)

    def _maybe_complete(self, rec: _Request, now: float) -> None:
        if (rec.finished and rec.buffered <= 0
                and rec.terminal_state == ACTIVE):
            rec.completed_ts = now
            rec.terminal_state = COMPLETED
            rec.last_update_ts = now
            self.totals["completed"] += 1
            self._prune(now)

    def _cancel_record(self, rec: _Request, reason: str, now: float,
                       remaining: int = 0) -> None:
        if rec.terminal_state != ACTIVE:
            return
        if rec.cancel_requested_ts is None:
            rec.cancel_requested_ts = now
        lost = max(0, int(remaining))
        rec.discarded += lost
        rec.buffered = max(0, rec.buffered - lost)
        rec.cancel_reason = reason
        rec.cancelled_ts = now
        rec.terminal_state = CANCELLED
        rec.last_update_ts = now
        self.totals["discarded"] += lost
        self.totals["cancelled"] += 1

    # ---------- запись событий (push/consume) ----------
    def note_created(self, request_id: str, op_id: str = "") -> None:
        """Запрос известен до аудио (например, incoming seq). Не играет."""
        with self._lock:
            self._get_or_create(str(request_id), op_id)

    def note_push(self, request_id: str, samples: int,
                  op_id: str = "") -> None:
        """Чанк принят в очередь sink. played_ms НЕ меняется."""
        samples = int(samples)
        if samples <= 0:
            return
        with self._lock:
            rec = self._get_or_create(str(request_id), op_id)
            now = self._clock()
            if rec.terminal_state != ACTIVE:
                # seq переиспользован: это новый жизненный цикл, а не
                # продолжение уже завершённого. Иначе terminal_state
                # навсегда остался бы от первой отмены/завершения.
                rec.reopen(now)
            if rec.enqueued_ts is None:
                rec.enqueued_ts = now
            rec.pushed += samples
            rec.buffered += samples
            rec.chunks_pushed += 1
            rec.last_update_ts = now
            self.totals["pushed"] += samples
            # New audio means an earlier drained queue was not terminal.
            self._tail_request_id = None
            # Отдельная запись на каждый чанк: так сохраняется счётчик
            # незавершённых чанков при отмене и точная атрибуция диапазонов.
            self._pending.append([rec.request_id, samples])

    def note_take(self, samples: int) -> None:
        """Колбэк устройства забрал samples. Только здесь растёт played_ms."""
        left = int(samples)
        if left <= 0:
            return
        with self._lock:
            now = self._clock()
            while left > 0 and self._pending:
                entry = self._pending[0]
                rid, remaining = entry[0], entry[1]
                use = min(left, remaining)
                rec = self._records.get(rid)
                if rec is None:
                    self.unattributed_samples += use
                else:
                    if rec.dequeued_ts is None:
                        rec.dequeued_ts = now
                    if rec.playback_started_ts is None:
                        rec.playback_started_ts = now
                    rate = self.sample_rate or rec.sample_rate
                    rec.sample_rate = rate
                    rec.consumed += use
                    rec.buffered = max(0, rec.buffered - use)
                    rec.played_ms += _ms(use, rate)
                    rec.last_consumed_ts = now
                    rec.last_update_ts = now
                    self.totals["consumed"] += use
                    self._maybe_complete(rec, now)
                entry[1] -= use
                left -= use
                if entry[1] <= 0:
                    self._pending.popleft()
                    if (not self._pending and rec is not None
                            and rec.finished and rec.buffered <= 0):
                        # Last samples of an already finished request: the
                        # next insufficient callback is its terminal tail.
                        self._tail_request_id = rid
            if left > 0:
                # Метаданные очереди кончились раньше PCM: не приписываем.
                self.unattributed_samples += left

    def note_drop(self, samples: int) -> None:
        """Сэмплы выброшены из очереди (переполнение), не consumed."""
        left = int(samples)
        if left <= 0:
            return
        with self._lock:
            now = self._clock()
            while left > 0 and self._pending:
                entry = self._pending[0]
                rid, remaining = entry[0], entry[1]
                use = min(left, remaining)
                rec = self._records.get(rid)
                if rec is not None:
                    rec.dropped += use
                    rec.buffered = max(0, rec.buffered - use)
                    self.totals["dropped"] += use
                    # Хвост мог быть выброшен уже после конца синтеза:
                    # без этой проверки запись навсегда оставалась active.
                    self._maybe_complete(rec, now)
                else:
                    self.unattributed_samples += use
                entry[1] -= use
                left -= use
                if entry[1] <= 0:
                    self._pending.popleft()

    def note_callback(self, frames_needed: int, frames_filled: int) -> None:
        """Один вызов устройства: сколько просило и сколько реально заполнено."""
        needed = max(0, int(frames_needed))
        filled = max(0, min(int(frames_filled), needed))
        with self._lock:
            self.callbacks += 1
            self.frames_needed += needed
            self.frames_filled += filled
            if filled >= needed:
                self._last_underrun = False
                self.current_consecutive_underruns = 0
                # A full block means any finished tail was played inside it;
                # a later gap is a new situation, not that tail.
                self._tail_request_id = None
                return
            self.insufficient_callbacks += 1
            starved = needed - filled
            if not self._pending and self._tail_request_id is not None:
                # Terminal tail: the finished request was played out in the
                # previous take. Nothing is starving - the device simply asks
                # for frames after the end of the request.
                rid = self._tail_request_id
                self._tail_request_id = None
                self.tail_callbacks += 1
                self.tail_frames += starved
                rec = self._records.get(rid)
                if rec is not None:
                    rec.tail_callbacks += 1
                    rec.tail_frames += starved
                self._last_underrun = False
                self.current_consecutive_underruns = 0
                return
            target = None
            if self._pending:
                target = self._pending[0][0]
            else:
                for rec in reversed(self._records.values()):
                    if rec.terminal_state == ACTIVE:
                        target = rec.request_id
                        break
            if target is None:
                # Тишина без активного запроса — это простой, не underrun.
                self.idle_callbacks += 1
                self._last_underrun = False
                self.current_consecutive_underruns = 0
                return
            self.underruns += 1
            if filled > 0:
                self.partial_underruns += 1
            self.starved_frames += starved
            if self._last_underrun:
                self.current_consecutive_underruns += 1
            else:
                self.current_consecutive_underruns = 1
            self.max_consecutive_underruns = max(
                self.max_consecutive_underruns,
                self.current_consecutive_underruns)
            self._last_underrun = True
            rec = self._records.get(target)
            if rec is not None:
                rec.underruns += 1
                rec.starved_frames += starved

    # ---------- завершение/отмена ----------
    def finish(self, request_id: str) -> None:
        """Движок закончил запрос: завершится, когда доиграет буфер."""
        with self._lock:
            rec = self._records.get(str(request_id))
            if rec is None:
                return
            rec.finished = True
            rec.last_update_ts = self._clock()
            self._maybe_complete(rec, rec.last_update_ts)

    def request_cancel(self, request_id: str) -> None:
        """Отметить МОМЕНТ запроса отмены (до фактического сброса очереди).

        Нужен, чтобы cancellation latency была измеримой, а не нулевой:
        GUI может запросить отмену раньше, чем поток дочистит очередь.
        """
        with self._lock:
            rec = self._records.get(str(request_id))
            if rec is not None and rec.cancel_requested_ts is None:
                rec.cancel_requested_ts = self._clock()

    def cancel(self, reason: str, request_id: str | None = None) -> list:
        """Отменить запрос (или всё) на этом sink. played не откатывается.

        Возвращает краткие записи отменённых, чтобы вызывающий поток (не
        колбэк) мог отправить их в существующую диагностику.
        """
        out = []
        cancelled = []
        with self._lock:
            now = self._clock()
            remaining_by_id: dict[str, int] = {}
            chunks_by_id: dict[str, int] = {}
            kept = deque()
            for entry in self._pending:
                rid, remaining = entry[0], entry[1]
                if request_id is None or rid == request_id:
                    remaining_by_id[rid] = remaining_by_id.get(rid, 0) + remaining
                    chunks_by_id[rid] = chunks_by_id.get(rid, 0) + 1
                else:
                    kept.append(entry)
            self._pending = kept
            if request_id is not None:
                ids = set(remaining_by_id)
                ids.add(str(request_id))
            else:
                ids = set(self._records)
            for rid in ids:
                rec = self._records.get(rid)
                if rec is None and request_id is not None:
                    # Отмена запроса, который ещё не дошёл до этого sink:
                    # учитывается с нулями, а не молча.
                    rec = self._get_or_create(str(request_id))
                if rec is None or rec.terminal_state != ACTIVE:
                    continue
                rec.unfinished_chunks += chunks_by_id.get(rid, 0)
                self._cancel_record(rec, reason, now,
                                    remaining_by_id.get(rid, 0))
                cancelled.append(rec)
            # После обработки всех id: иначе prune мог бы удалить запись,
            # которая ещё ждёт отмены, и её сэмплы выпали бы из баланса.
            self._prune(now)
        for rec in cancelled:
            out.append(rec.as_dict(now))
        return out

    def note_reject(self, request_id: str, reason: str = "") -> None:
        """Чанк отброшен ДО очереди (floor/guard). played не откатывается."""
        with self._lock:
            rec = self._get_or_create(str(request_id))
            rec.rejected_chunks += 1
            rec.last_update_ts = self._clock()

    def fail(self, request_id: str, reason: str) -> dict | None:
        """Запрос завершился ошибкой: остаток не будет играть."""
        with self._lock:
            rec = self._records.get(str(request_id))
            if rec is None:
                return None
            now = self._clock()
            remaining = rec.buffered
            was_active = rec.terminal_state == ACTIVE
            kept = deque(e for e in self._pending if e[0] != rec.request_id)
            self._pending = kept
            rec.discarded += remaining
            rec.buffered = 0
            rec.cancel_reason = reason
            rec.failed_ts = now
            rec.terminal_state = FAILED
            rec.last_update_ts = now
            self.totals["discarded"] += remaining
            if was_active:
                self.totals["failed"] += 1
            self._prune(now)
        return rec.as_dict(now)

    def rescale(self, new_lengths) -> None:
        """After the queue was resampled: new chunk lengths in the same order.

        Attribution is kept by chunk position.  ``pushed`` is restated by the
        same delta as the pending lengths (it is expressed in the sink's
        *current* output-rate domain and may decrease on a downward rescale),
        and the sink aggregates move with it, so
        ``pushed = consumed + buffered + dropped + discarded`` and
        ``totals['pushed'] = totals consumed + dropped + discarded + pending``
        hold before and after every rescale.  ``consumed`` is never restated:
        each take already added ``take / rate_at_take`` to ``played_ms`` and
        resampling preserves duration.  A length list that does not cover all
        pending entries is counted in ``metadata_mismatches``: samples with no
        slot left are discarded explicitly, never dropped silently.
        """
        lengths = [max(0, int(n)) for n in new_lengths]
        with self._lock:
            old = list(self._pending)
            if len(lengths) != len(old):
                self.metadata_mismatches += 1
            per_old: dict[str, int] = {}
            for rid, remaining in old:
                per_old[rid] = per_old.get(rid, 0) + remaining
            per_new: dict[str, int] = {}
            rebuilt = deque()
            for index, length in enumerate(lengths):
                if index < len(old):
                    rid = old[index][0]
                else:
                    rid = ""
                if rid:
                    per_new[rid] = per_new.get(rid, 0) + length
                rebuilt.append([rid, length])
            for rid, old_sum in per_old.items():
                rec = self._records.get(rid)
                if rec is None:
                    continue
                new_sum = per_new.get(rid, 0)
                if new_sum == 0 and old_sum > 0:
                    # The metadata of these samples disappeared: they can no
                    # longer play, so they are discarded, not silently lost.
                    rec.discarded += old_sum
                    rec.buffered = max(0, rec.buffered - old_sum)
                    self.totals["discarded"] += old_sum
                    continue
                delta = new_sum - old_sum
                if delta:
                    rec.pushed += delta
                    rec.buffered = max(0, rec.buffered + delta)
                    self.totals["pushed"] += delta
                if rec.consumed == 0:
                    # Nothing was played at the old rate yet: every sample of
                    # this record is now in the new domain.
                    rec.sample_rate = self.sample_rate
            self._pending = rebuilt

    def set_sample_rate(self, sample_rate: int) -> None:
        sr = int(sample_rate or 0)
        if sr <= 0:
            return
        with self._lock:
            self.sample_rate = sr

    # ---------- снимок ----------
    def snapshot(self, limit: int = 64) -> dict:
        with self._lock:
            now = self._clock()
            self._prune(now)
            records = list(self._records.values())
            items = records[-limit:] if limit else []
            active = sum(1 for rec in records
                         if rec.terminal_state == ACTIVE)
            stats = {
                "sink": self.name,
                "sample_rate": self.sample_rate,
                "callbacks": self.callbacks,
                "frames_needed": self.frames_needed,
                "frames_filled": self.frames_filled,
                "insufficient_callbacks": self.insufficient_callbacks,
                "idle_callbacks": self.idle_callbacks,
                "underruns": self.underruns,
                "starved_frames": self.starved_frames,
                "starved_ms": round(_ms(self.starved_frames,
                                        self.sample_rate), 3),
                "partial_underruns": self.partial_underruns,
                "tail_callbacks": self.tail_callbacks,
                "tail_frames": self.tail_frames,
                "max_consecutive_underruns": self.max_consecutive_underruns,
                "unattributed_samples": self.unattributed_samples,
                "metadata_mismatches": self.metadata_mismatches,
                "pending_samples": sum(e[1] for e in self._pending),
                "pending_chunks": len(self._pending),
                "records_total": len(records),
                "active_records": active,
                "terminal_records": len(records) - active,
                "retention": {"max_terminal": self._max_terminal,
                              "max_terminal_age_sec": self._max_terminal_age},
                "totals": dict(self.totals),
            }
        # as_dict строим ВНЕ замка: колбэк не должен ждать формирования отчёта.
        stats["requests"] = [rec.as_dict(now) for rec in items]
        return stats

    def request_snapshot(self, request_id: str) -> dict | None:
        with self._lock:
            rec = self._records.get(str(request_id))
            now = self._clock()
        if rec is None:
            return None
        return rec.as_dict(now)

    def ack_view(self) -> dict:
        """Минимальный снимок для ACK: только подтверждённые счётчики.

        Не строит диагностический отчёт и не меняет состояние; вызывать из
        GUI-потока. Смысл полей совпадает с ``as_dict``, но без вычисляемых
        интервалов: ACK не должен сериализовать лишнее в горячем пути.
        """
        with self._lock:
            return {
                "sink": self.name,
                "sample_rate": self.sample_rate,
                "requests": [
                    {"request_id": rec.request_id,
                     "created_ts": rec.created_ts,
                     "terminal_state": rec.terminal_state,
                     "sample_rate": rec.sample_rate,
                     "total_samples_consumed": int(rec.consumed),
                     "buffered_samples": int(rec.buffered),
                     # F-1: времена ФАКТОВ (колбэк), отдельно от времени
                     # отправки ACK. Их читает только телеметрия.
                     "playback_started_ts": rec.playback_started_ts,
                     "last_consumed_ts": rec.last_consumed_ts,
                     "last_update_ts": rec.last_update_ts}
                    for rec in self._records.values()],
            }

    def claim_terminal(self) -> list:
        """Забрать завершённые записи, ещё не отданные в диагностику.

        Вызывается из GUI-потока: сам колбэк ничего не логирует.
        """
        claimed = []
        with self._lock:
            now = self._clock()
            self._prune(now)
            for rec in self._records.values():
                if rec.terminal_state != ACTIVE and not rec.reported:
                    rec.reported = True
                    claimed.append(rec)
        return [rec.as_dict(now) for rec in claimed]


class PlaybackMetrics:
    """Набор SinkLedger'ов одного владельца (MicBridge или LiveEngine)."""

    def __init__(self, clock=time.monotonic,
                 max_terminal: int = MAX_TERMINAL_RECORDS,
                 max_terminal_age: float = MAX_TERMINAL_AGE_SEC) -> None:
        self._clock = clock
        self._max_terminal = int(max_terminal)
        self._max_terminal_age = float(max_terminal_age or 0.0)
        self._sinks: dict[str, SinkLedger] = {}
        self._lock = threading.Lock()

    def ledger(self, name: str, sample_rate: int | None = None) -> SinkLedger:
        ledger = self._sinks.get(name)
        if ledger is None:
            with self._lock:
                ledger = self._sinks.get(name)
                if ledger is None:
                    ledger = SinkLedger(
                        name, sample_rate or 0, self._clock,
                        max_terminal=self._max_terminal,
                        max_terminal_age=self._max_terminal_age)
                    self._sinks[name] = ledger
        if sample_rate and ledger.sample_rate != sample_rate:
            ledger.set_sample_rate(sample_rate)
        return ledger

    def cancel(self, reason: str, request_id: str | None = None,
               sinks=None) -> list:
        out = []
        for name in (sinks if sinks is not None else list(self._sinks)):
            ledger = self._sinks.get(name)
            if ledger is not None:
                out.extend(ledger.cancel(reason, request_id))
        return out

    def finish(self, request_id: str, sinks=None) -> None:
        for name in (sinks if sinks is not None else list(self._sinks)):
            ledger = self._sinks.get(name)
            if ledger is not None:
                ledger.finish(request_id)

    def fail(self, request_id: str, reason: str, sinks=None) -> list:
        out = []
        for name in (sinks if sinks is not None else list(self._sinks)):
            ledger = self._sinks.get(name)
            if ledger is not None:
                result = ledger.fail(request_id, reason)
                if result is not None:
                    out.append(result)
        return out

    def reject(self, request_id: str, reason: str, sinks=None) -> None:
        for name in (sinks if sinks is not None else list(self._sinks)):
            ledger = self._sinks.get(name)
            if ledger is not None:
                ledger.note_reject(request_id, reason)

    def snapshot(self, limit: int = 64) -> dict:
        return {"sinks": [ledger.snapshot(limit)
                          for ledger in list(self._sinks.values())]}

    def ack_views(self) -> list[dict]:
        """Дешёвые снимки всех sink'ов для ACK (см. ``SinkLedger.ack_view``)."""
        return [ledger.ack_view() for ledger in list(self._sinks.values())]

    def claim_terminal(self) -> list:
        out = []
        for ledger in list(self._sinks.values()):
            out.extend(ledger.claim_terminal())
        return out
