"""ACK-РєРѕРЅС‚СЂР°РєС‚ РІРѕСЃРїСЂРѕРёР·РІРµРґРµРЅРёСЏ (Stage 3, M1).

Единственный источник ``played_ms``/``buffered_ms`` - ``SinkLedger``
(``app/playback_metrics.py``), который наполняется аудио-колбэком устройства.
Этот модуль НЕ считает сэмплы и не решает, что играть: он только превращает
подтверждённые записи ledger в аддитивные ACK-события для движка.

Три события (и только они):

* ``registered`` - запрос известен sink'у, но PCM ещё не в аудио-буфере;
* ``buffered``   - PCM принят sink'ом и учтён в его буфере, но не сыгран;
  ``frames`` - ТЕКУЩИЙ остаток буфера (gauge), а не накопленное;
* ``consumed``   - device callback реально забрал кадры; ``frames`` -
  накопленное число забранных кадров В ПРЕДЕЛАХ эпохи. Диапазон кадров
  однозначен: ``(предыдущее значение той же эпохи, frames]``.

Только ``consumed`` может увеличивать ``played_ms``. Push/accepted/buffered
ACK никогда не означают воспроизведение.

Правила порядка и идемпотентности:
  * ``seq`` - номер ACK, монотонный на (запуск отправителя, sink), никогда
    не переиспользуется; по нему получатель отбрасывает дубликаты и
    опоздавшие события;
  * ``epoch`` - эпоха выходного потока sink: растёт при переоткрытии/смене
    частоты потока. Событие старой эпохи не меняет состояние новой;
  * разные sink'и не смешиваются: у каждого свой трекер и своя нумерация;
  * терминальное состояние записи «запечатывает» эпоху запроса: поздние
    наблюдения не порождают событий, пока ledger не откроет новый
    жизненный цикл того же request_id.

Потеря ACK - это не потеря аудио: ledger остаётся авторитетным, ACK лишь
телеметрия для credit/metrics будущего планировщика.
"""

from __future__ import annotations

import time
from collections import OrderedDict

REGISTERED = "registered"
BUFFERED = "buffered"
CONSUMED = "consumed"
ACK_KINDS = (REGISTERED, BUFFERED, CONSUMED)

# Поля события, не считая транспортного конверта {"cmd": "ack"}.
ACK_FIELDS = ("request_id", "epoch", "sink_id", "seq", "kind", "frames",
              "sample_rate", "timestamp")
# F-1: отдельные метки времени. ``timestamp`` сохранён для старых читателей и
# равен ``ack_emit_ts``; ``event_ts`` - время факта в ledger (другое событие,
# никогда не подменяется временем отправки). ``callback_ts``/``last_take_ts`` -
# первый и последний забор кадров устройством (то, что предложено в M1 §2.3).
ACK_TIMESTAMP_FIELDS = ("event_ts", "ack_emit_ts", "callback_ts",
                        "last_take_ts")
# ``ack_receive_ts`` существует только на приёмнике (движок) и по проводу
# не передаётся: это время получения, а не отправки.

ACTIVE = "active"

# Пределы реестра курсоров (F-2). Согласованы с SinkLedger: там хранится до
# MAX_TERMINAL_RECORDS = 256 терминальных записей на sink, поэтому трекер
# обязан помнить не меньше, иначе вытесненная, но живая в ledger запись
# регистрируется заново бесконечно.
MAX_CURSORS = 256
# Память о завершённых жизненных циклах после вытеснения курсора: не даёт
# повторной регистрации. 4x от лимита ledger - запас на смену жизненных циклов.
MAX_SEEN = 1024


def _as_int(value, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def validate_ack(msg) -> tuple[bool, str]:
    """Проверить форму ACK-сообщения. Возвращает ``(ok, reason)``.

    Проверяются только типы и диапазоны: семантика (порядок, эпохи)
    проверяется получателем.
    """
    if not isinstance(msg, dict):
        return False, "not_a_dict"
    if msg.get("cmd") not in (None, "ack"):
        return False, "not_ack"
    request_id = msg.get("request_id")
    if not isinstance(request_id, str) or not request_id:
        return False, "request_id"
    sink_id = msg.get("sink_id")
    if not isinstance(sink_id, str) or not sink_id:
        return False, "sink_id"
    kind = msg.get("kind")
    if kind not in ACK_KINDS:
        return False, "kind"
    for field in ("epoch", "seq", "frames", "sample_rate"):
        value = msg.get(field)
        if not isinstance(value, int) or isinstance(value, bool) or value < 0:
            return False, field
    if _as_int(msg.get("epoch")) < 1 or _as_int(msg.get("seq")) < 1:
        return False, "counter"
    if kind == CONSUMED and _as_int(msg.get("frames")) <= 0:
        return False, "frames"
    ts = msg.get("timestamp")
    if (not isinstance(ts, (int, float)) or isinstance(ts, bool)
            or float(ts) < 0.0):
        return False, "timestamp"
    # F-1: новые метки необязательны (старый отправитель их не шлёт), но
    # если пришли - проверяются как числа.
    for field in ACK_TIMESTAMP_FIELDS:
        value = msg.get(field)
        if value is None:
            continue
        if (not isinstance(value, (int, float)) or isinstance(value, bool)
                or float(value) < 0.0):
            return False, field
    return True, ""


class _Cursor:
    """Состояние ACK по одной паре (sink, request_id)."""

    __slots__ = ("request_id", "epoch", "acked_consumed", "acked_buffered",
                 "pending_registered", "pending_consumed", "pending_buffered",
                 "pending_consumed_ts", "pending_callback_ts",
                 "pending_last_take_ts", "pending_buffered_ts",
                 "baseline", "observed_total", "last_rate", "sealed",
                 "created_ts", "terminal")

    def __init__(self, request_id: str, epoch: int, baseline: int,
                 created_ts: float) -> None:
        self.request_id = request_id
        self.epoch = int(epoch)
        self.acked_consumed = 0
        self.acked_buffered = -1
        self.pending_registered = True
        self.pending_consumed = None
        self.pending_buffered = None
        self.pending_consumed_ts = None
        self.pending_callback_ts = None
        self.pending_last_take_ts = None
        self.pending_buffered_ts = None
        self.baseline = int(baseline)
        self.observed_total = int(baseline)
        self.last_rate = 0
        self.sealed = False
        self.created_ts = float(created_ts)
        self.terminal = False

    def begin(self, epoch: int) -> None:
        """Новая эпоха/жизненный цикл: отсчёт с последнего наблюдённого.

        ``observed_total`` - максимум consumed, который уже был виден в
        прошлой эпохе: всё сверх него относится к новой. Текущий снимок
        может уже содержать новые кадры, поэтому брать его целиком нельзя.
        """
        self.epoch = int(epoch)
        self.baseline = int(self.observed_total)
        self.acked_consumed = 0
        self.acked_buffered = -1
        self.pending_registered = True
        self.pending_consumed = None
        self.pending_buffered = None
        self.pending_consumed_ts = None
        self.pending_callback_ts = None
        self.pending_last_take_ts = None
        self.pending_buffered_ts = None
        self.sealed = False
        self.terminal = False

    def pending(self) -> int:
        return (int(bool(self.pending_registered))
                + int(self.pending_buffered is not None)
                + int(self.pending_consumed is not None))


class AckTracker:
    """Один логический sink: ledger-записи -> упорядоченные ACK-события.

    Потокобезопасность не нужна: и ``observe``, и ``flush`` вызываются из
    GUI-потока (``LiveEngine._poll``), никогда из аудио-колбэка. Память
    ограничена числом курсоров и одним отложенным событием на курсор.
    """

    def __init__(self, sink_id: str, clock=time.monotonic,
                 max_cursors: int = MAX_CURSORS,
                 max_seen: int = MAX_SEEN) -> None:
        self.sink_id = str(sink_id)
        self._clock = clock
        self._max_cursors = max(1, int(max_cursors))
        self._max_seen = max(1, int(max_seen))
        self._rate = 0
        # Эпоха sink'а: общая для всех запросов на этом физическом потоке.
        # Никогда не переиспользуется и не сбрасывается.
        self._epoch = 1
        # Номер ACK: общий на (запуск отправителя, sink), никогда не
        # сбрасывается - ни при reopen, ни при рестарте движка.
        self._seq = 0
        self._cursors: "OrderedDict[str, _Cursor]" = OrderedDict()
        # Память о вытесненных завершённых жизненных циклах:
        # request_id -> (created_ts, observed_total). Не даёт регистрировать
        # заново запись, которая ещё лежит в SinkLedger.
        self._seen: "OrderedDict[str, tuple[float, int]]" = OrderedDict()
        self._rr = 0
        self.dropped = 0
        self.overflow = 0
        self.deferred = 0
        self.re_registered = 0
        self.released = 0
        self.violations = 0

    # ---------- служебное ----------
    @property
    def epoch(self) -> int:
        return self._epoch

    @property
    def seq(self) -> int:
        return self._seq

    def _event(self, cursor: _Cursor, kind: str, frames: int,
               sample_rate: int, event_ts=None, callback_ts=None,
               last_take_ts=None) -> dict:
        emit_ts = float(self._clock())
        self._seq += 1
        event = {
            "cmd": "ack",
            "request_id": cursor.request_id,
            "epoch": int(cursor.epoch),
            "sink_id": self.sink_id,
            "seq": int(self._seq),
            "kind": kind,
            "frames": int(frames),
            "sample_rate": int(sample_rate),
            # Совместимость: старые читатели знают только ``timestamp``.
            # Это ВРЕМЯ ОТПРАВКИ, а не время воспроизведения (F-1).
            "timestamp": round(emit_ts, 6),
            "ack_emit_ts": round(emit_ts, 6),
        }
        # Времена фактов берутся из ledger и никогда не подменяются временем
        # отправки; если факт неизвестен, поле просто отсутствует.
        if event_ts is not None:
            event["event_ts"] = round(float(event_ts), 6)
        if callback_ts is not None:
            event["callback_ts"] = round(float(callback_ts), 6)
        if last_take_ts is not None:
            event["last_take_ts"] = round(float(last_take_ts), 6)
        return event

    def _remember(self, cursor: _Cursor) -> None:
        """Запомнить завершённый цикл перед вытеснением (F-2)."""
        self._seen[cursor.request_id] = (cursor.created_ts,
                                         int(cursor.observed_total))
        self._seen.move_to_end(cursor.request_id)
        while len(self._seen) > self._max_seen:
            self._seen.popitem(last=False)

    def _make_room(self) -> bool:
        """Есть ли место для нового курсора (F-2).

        Правила жизненного цикла:
          * активный курсор НИКОГДА не вытесняется;
          * при пределе вытесняется самый старый завершённый (sealed) и
            запоминается в ``_seen``, чтобы не регистрироваться заново;
          * если все курсоры активны - явный отказ (``overflow``), а не
            бесконечная перерегистрация и не рост памяти.
        """
        if len(self._cursors) < self._max_cursors:
            return True
        for key, cur in list(self._cursors.items()):
            # Вытеснять можно только завершённый И уже отправленный курсор:
            # иначе его pending-события (registered/consumed) потерялись бы.
            if cur.sealed and cur.pending() == 0:
                self._cursors.pop(key)
                self._remember(cur)
                self.released += 1
                return True
        if any(cur.sealed for cur in self._cursors.values()):
            # Завершённые ждут отправки: повторим на следующем опросе.
            self.deferred += 1
            return False
        self.overflow += 1
        return False

    # ---------- вход ----------
    def note_sink_rate(self, sample_rate: int) -> None:
        """Зафиксировать частоту/переоткрытие выходного потока sink'а.

        Смена частоты означает новый поток: эпоха растёт. Курсоры получат
        новую эпоху при следующем наблюдении записи.
        """
        rate = _as_int(sample_rate)
        if rate <= 0:
            return
        if self._rate == 0:
            # Первая известная частота - не переоткрытие.
            self._rate = rate
            return
        if rate == self._rate:
            return
        self._rate = rate
        self._epoch += 1

    def observe(self, record: dict) -> None:
        """Разобрать один снимок записи ledger и отложить события.

        ``record`` - словарь ``_Request.as_dict`` (без PCM и текстов).
        """
        if not isinstance(record, dict):
            return
        request_id = str(record.get("request_id") or "")
        if not request_id:
            return
        record_rate = _as_int(record.get("sample_rate"))
        consumed = max(0, _as_int(record.get("total_samples_consumed")))
        buffered = max(0, _as_int(record.get("buffered_samples")))
        state = str(record.get("terminal_state") or ACTIVE)
        created = float(record.get("created_ts") or 0.0)

        started = record.get("playback_started_ts")
        last_take = record.get("last_consumed_ts")
        updated = record.get("last_update_ts") or created

        cur = self._cursors.get(request_id)
        if cur is None:
            seen = self._seen.get(request_id)
            baseline = 0
            new_lifecycle = False
            if seen is not None:
                seen_created, seen_total = seen
                if created < seen_created:
                    # created_ts ушёл назад (сброс часов/чужой процесс):
                    # старой записи не доверяем, начинаем заново.
                    self._seen.pop(request_id, None)
                elif (created == seen_created and state != ACTIVE
                        and consumed <= seen_total):
                    # Та же терминальная запись, уже отданная и вытесненная:
                    # повторной регистрации НЕТ (иначе - вечный churn F-2).
                    return
                else:
                    # Продолжение или новый жизненный цикл под тем же id:
                    # счётчики ledger накопительные, отсчёт от последнего
                    # наблюдённого; registered-барьер известит получателя.
                    baseline = seen_total
                    new_lifecycle = created > seen_created
                    self._seen.pop(request_id, None)
                    if new_lifecycle:
                        self.re_registered += 1
            if not self._make_room():
                # Реестр полон активными курсорами: явный отказ, запись
                # будет повторена на следующем опросе без роста памяти.
                return
            cur = _Cursor(request_id, self._epoch, baseline, created)
            self._cursors[request_id] = cur
        elif cur.epoch != self._epoch:
            # Sink переоткрылся: старые значения больше не продолжаем.
            cur.begin(self._epoch)
        else:
            # Новый жизненный цикл под тем же request_id: ledger
            # переиспользует seq. Счётчики записи накопительные, поэтому
            # новая эпоха отсчитывается от последнего наблюдённого.
            if (created != cur.created_ts
                    or (cur.terminal and state == ACTIVE)):
                cur.created_ts = created
                cur.begin(self._epoch)
        if cur.sealed:
            return
        if consumed < cur.baseline:
            # ledger не может уменьшать потреблённое; не гадаем.
            self.violations += 1
            cur.baseline = consumed
        cur.observed_total = max(cur.observed_total, consumed)
        if record_rate > 0:
            cur.last_rate = record_rate
        seen = consumed - cur.baseline
        if seen < cur.acked_consumed:
            self.violations += 1
        elif seen > cur.acked_consumed:
            cur.pending_consumed = seen
            # F-1: время ФАКТА (последний забор кадров) отдельно от времени
            # отправки; первый забор - отдельным полем.
            cur.pending_consumed_ts = last_take or updated
            cur.pending_callback_ts = started
            cur.pending_last_take_ts = last_take
        if buffered == cur.acked_buffered:
            cur.pending_buffered = None
        elif buffered > 0 or cur.acked_buffered > 0:
            # Уменьшение до нуля важно (cancel/discard), а «ноль с самого
            # начала» не событие.
            cur.pending_buffered = buffered
            cur.pending_buffered_ts = updated
        else:
            cur.pending_buffered = None
        if state != ACTIVE and buffered <= 0:
            cur.terminal = True
            cur.sealed = True

    # ---------- выход ----------
    def pending(self) -> int:
        """Сколько событий ждёт отправки (для проверки границы памяти)."""
        return sum(cur.pending() for cur in self._cursors.values())

    def flush(self, limit: int = 4) -> list[dict]:
        """Забрать до ``limit`` событий в порядке seq; остаток остаётся.

        Событие одного курсора: registered (если ещё не уходил), затем
        текущий buffered-gauge, затем накопленный consumed. Значения
        кумулятивные/gauge, поэтому повторная отправка не удваивает счёт.
        """
        out: list[dict] = []
        keys = list(self._cursors)
        if not keys:
            return out
        index = self._rr % len(keys)
        scanned = 0
        while len(out) < limit and scanned < len(keys) * 3:
            key = keys[index % len(keys)]
            index += 1
            scanned += 1
            cur = self._cursors.get(key)
            if cur is None:
                continue
            rate = self._rate or cur.last_rate or 0
            if cur.pending_registered:
                out.append(self._event(cur, REGISTERED, 0, rate,
                                       event_ts=cur.created_ts))
                cur.pending_registered = False
                if len(out) >= limit:
                    break
            if cur.pending_buffered is not None:
                out.append(self._event(cur, BUFFERED, cur.pending_buffered,
                                       rate,
                                       event_ts=cur.pending_buffered_ts))
                cur.acked_buffered = cur.pending_buffered
                cur.pending_buffered = None
                cur.pending_buffered_ts = None
                if len(out) >= limit:
                    break
            if cur.pending_consumed is not None:
                out.append(self._event(
                    cur, CONSUMED, cur.pending_consumed, rate,
                    event_ts=cur.pending_consumed_ts,
                    callback_ts=cur.pending_callback_ts,
                    last_take_ts=cur.pending_last_take_ts))
                cur.acked_consumed = cur.pending_consumed
                cur.pending_consumed = None
                cur.pending_consumed_ts = None
                cur.pending_callback_ts = None
                cur.pending_last_take_ts = None
                if len(out) >= limit:
                    break
        self._rr = index
        return out

    def reset_engine(self) -> None:
        """Движок заменён: старые ACK не пересекают границу процесса.

        Нумерация seq и эпоха не сбрасываются (не переиспользуются никогда);
        очищаются только отложенные события и курсоры.
        """
        self._cursors.clear()
        self._seen.clear()
        self._rr = 0


class AckHub:
    """Трекеры всех sink'ов одного GUI-процесса."""

    def __init__(self, clock=time.monotonic, max_sinks: int = 8,
                 max_cursors: int = MAX_CURSORS) -> None:
        self._clock = clock
        self._max_sinks = max(1, int(max_sinks))
        self._max_cursors = max(1, int(max_cursors))
        self._sinks: "OrderedDict[str, AckTracker]" = OrderedDict()
        self.dropped = 0

    def tracker(self, sink_id: str) -> AckTracker:
        sink = str(sink_id)
        tracker = self._sinks.get(sink)
        if tracker is None:
            tracker = AckTracker(sink, self._clock, self._max_cursors)
            self._sinks[sink] = tracker
            while len(self._sinks) > self._max_sinks:
                self._sinks.popitem(last=False)
                self.dropped += 1
        return tracker

    def note_snapshot(self, sink_id: str, snapshot: dict) -> None:
        """Разобрать снимок ``SinkLedger.snapshot`` (вызывать из GUI-потока)."""
        if not isinstance(snapshot, dict):
            return
        tracker = self.tracker(sink_id)
        tracker.note_sink_rate(_as_int(snapshot.get("sample_rate")))
        for record in snapshot.get("requests") or []:
            tracker.observe(record)

    def flush(self, limit: int = 4) -> list[dict]:
        out: list[dict] = []
        for tracker in list(self._sinks.values()):
            if len(out) >= limit:
                break
            out.extend(tracker.flush(limit - len(out)))
        return out

    def pending(self) -> int:
        return sum(t.pending() for t in self._sinks.values())

    def reset_engine(self) -> None:
        for tracker in self._sinks.values():
            tracker.reset_engine()
