"""Ограниченная PCM-очередь для аудиотракта (Stage 3, M1.1).

Зачем: у входящей очереди ``LiveEngine._incoming_q`` не было предела (R-06):
при незакрытом потоке она росла линейно (~5,76 МБ/мин на 24 кГц). Здесь одна
реализация с явными пределами и ЯВНОЙ политикой переполнения для каждого
класса данных:

* ``CAPTURED`` - захваченный пользовательский звук. Аудио-колбэк никогда не
  ждёт: при переполнении вытесняется самый старый чанк, факт и объём потери
  записываются (``dropped_frames``/``overflow_events``) и возвращаются
  вызывающему, чтобы он учёл их в ledger. Пот��ря не бывает молчаливой.
* ``TTS`` - готовый синтезированный звук. Чанки НЕ выбрасываются: продюсер
  ждёт места (condition, high/low watermark) вне аудио-колбэка; ожидание
  прерывается отменой (``cancel_event``) или таймаутом, и тогда операция
  завершается ЯВНОЙ ошибкой, а не порчей последовательности.
* ``CONTROL`` - управляющие данные: не ждём вообще; при переполнении сразу
  ``BUSY``, чтобы вызывающий вернул busy/rejected.

Пределы заданы в длительности (мс) при известной частоте, а не только в
элементах: frames/samples, bytes (float32 = 4 байта/кадр), item count и
максимальный возраст элемента. ``set_sample_rate`` пересчитывает ёмкость в
кадрах при смене частоты потока, сохраняя длительность.

Потокобезопасность: один ``threading.Condition``. ``take_into`` не ждёт,
не делает I/O и не копирует больше запрошенного; ``push`` может ждать только
если это разрешено политикой и только НЕ в аудио-колбэке.
"""

from __future__ import annotations

import threading
import time

import numpy as np

# Политики переполнения.
CAPTURED = "captured"
TTS = "tts"
CONTROL = "control"

# Исходы push.
OK = "ok"
OVERFLOW_DROPPED = "overflow_dropped"
BACKPRESSURE_TIMEOUT = "backpressure_timeout"
CANCELLED = "cancelled"
BUSY = "busy"
TOO_LARGE = "too_large"


class PushResult(tuple):
    """(accepted, reason, dropped, waited_ms).

    ``dropped`` - кортеж ``(request_id, frames)`` реально выброшенных кадров
    (только политика ``CAPTURED``); вызывающий обязан учесть их в ledger.
    """

    __slots__ = ()

    def __new__(cls, accepted: bool, reason: str,
                dropped=(), waited_ms: float = 0.0):
        return super().__new__(cls, (bool(accepted), str(reason),
                                    tuple(dropped), float(waited_ms)))

    accepted = property(lambda self: self[0])
    reason = property(lambda self: self[1])
    dropped = property(lambda self: self[2])
    waited_ms = property(lambda self: self[3])


class _Item:
    __slots__ = ("pcm", "pos", "request_id", "op_id", "ts")

    def __init__(self, pcm: np.ndarray, request_id: str, op_id: str,
                 ts: float) -> None:
        self.pcm = pcm
        self.pos = 0
        self.request_id = request_id
        self.op_id = op_id
        self.ts = ts

    def remaining(self) -> int:
        return len(self.pcm) - self.pos


class BoundedPcmQueue:
    """PCM-очередь с пределом по длительности, элементам, возрасту и байтам.

    Пределы документируются вызывающим (зачем именно такие). Класс только
    исполняет их и ведёт счётчики.
    """

    def __init__(self, name: str, max_duration_ms: float,
                 sample_rate: int = 0, max_items: int = 4096,
                 max_age_sec: float = 120.0, high_watermark: float = 0.75,
                 low_watermark: float = 0.5, clock=time.monotonic) -> None:
        self.name = str(name)
        self._clock = clock
        self._cond = threading.Condition()
        self._items: list[_Item] = []
        self._frames = 0
        self._max_items = max(1, int(max_items))
        self._max_age = max(0.0, float(max_age_sec))
        self._high = min(1.0, max(0.05, float(high_watermark)))
        self._low = min(self._high, max(0.0, float(low_watermark)))
        self._waiters = 0
        self._duration_limit_ms = max(1.0, float(max_duration_ms))
        self._rate = max(0, int(sample_rate or 0))
        self._capacity = self._capacity_for(self._rate)
        # Счётчики (читаются без замка GUI-потоком для диагностики; int
        # под GIL обновляется атомарно).
        self.stats = {
            "pushed_frames": 0, "pushed_items": 0,
            "taken_frames": 0, "taken_items": 0,
            "dropped_frames": 0, "dropped_items": 0,
            "stale_frames": 0, "stale_items": 0,
            "cleared_frames": 0, "rejected_pushes": 0,
            "backpressure_waits": 0, "backpressure_timeouts": 0,
            "cancelled_pushes": 0, "overflow_events": 0,
            "max_frames": 0, "max_items": 0,
        }

    # ---------- пределы ----------
    def _capacity_for(self, rate: int) -> int:
        if rate <= 0:
            return 0
        return max(1, int(round(self._duration_limit_ms * rate / 1000.0)))

    def set_sample_rate(self, rate: int) -> None:
        """Сменить частоту домена очереди; ёмкость в кадрах пересчитывается."""
        rate = int(rate or 0)
        if rate <= 0:
            return
        with self._cond:
            self._rate = rate
            self._capacity = self._capacity_for(rate)
            self._cond.notify_all()

    @property
    def sample_rate(self) -> int:
        return self._rate

    @property
    def max_duration_ms(self) -> float:
        return self._duration_limit_ms

    @property
    def max_items(self) -> int:
        return self._max_items

    @property
    def max_age_sec(self) -> float:
        return self._max_age

    @property
    def capacity_frames(self) -> int:
        with self._cond:
            return self._capacity

    @property
    def max_bytes(self) -> int:
        # float32: 4 байта на кадр.
        return self.capacity_frames * 4

    @property
    def high_watermark_frames(self) -> int:
        return int(self.capacity_frames * self._high)

    @property
    def low_watermark_frames(self) -> int:
        return int(self.capacity_frames * self._low)

    def limits(self) -> dict:
        with self._cond:
            capacity = self._capacity
            return {
                "name": self.name,
                "max_duration_ms": self._duration_limit_ms,
                "sample_rate": self._rate,
                "max_frames": capacity,
                "max_bytes": capacity * 4,
                "max_items": self._max_items,
                "max_age_sec": self._max_age,
                "high_watermark_frames": int(capacity * self._high),
                "low_watermark_frames": int(capacity * self._low),
            }

    # ---------- состояние ----------
    def __len__(self) -> int:
        with self._cond:
            return len(self._items)

    def __bool__(self) -> bool:
        with self._cond:
            return bool(self._items)

    @property
    def frames(self) -> int:
        with self._cond:
            return self._frames

    @property
    def bytes(self) -> int:
        return self.frames * 4

    @property
    def duration_ms(self) -> float:
        with self._cond:
            if self._rate <= 0:
                return 0.0
            return self._frames * 1000.0 / self._rate

    def usage(self) -> float:
        with self._cond:
            if self._capacity <= 0:
                return 0.0
            return min(1.0, self._frames / float(self._capacity))

    def snapshot(self) -> dict:
        with self._cond:
            data = {
                "name": self.name, "frames": self._frames,
                "items": len(self._items),
                "bytes": self._frames * 4,
                "duration_ms": (round(self._frames * 1000.0 / self._rate, 3)
                                if self._rate else 0.0),
                "capacity_frames": self._capacity,
                "usage": (round(min(1.0, self._frames / float(self._capacity)), 4)
                          if self._capacity else 0.0),
            }
        data.update(self.stats)
        return data

    # ---------- продюсер ----------
    def _fits_locked(self, frames: int) -> bool:
        return (frames <= self._capacity
                and self._frames + frames <= self._capacity
                and len(self._items) + 1 <= self._max_items)

    def _drop_locked(self, frames_needed: int) -> list[tuple[str, int]]:
        dropped: list[tuple[str, int]] = []
        while self._items and (
                self._frames + frames_needed > self._capacity
                or len(self._items) + 1 > self._max_items):
            item = self._items.pop(0)
            left = item.remaining()
            self._frames -= left
            dropped.append((item.request_id, left))
            self.stats["dropped_frames"] += left
            self.stats["dropped_items"] += 1
        return dropped

    def push(self, chunk, request_id: str = "", op_id: str = "",
             policy: str = TTS, wait_sec: float = 0.0,
             cancel_event: threading.Event | None = None) -> PushResult:
        """Положить чанк. Возвращает ``PushResult``; аудио-колбэк не вызывает."""
        if chunk is None:
            return PushResult(False, TOO_LARGE)
        data = np.asarray(chunk, dtype=np.float32)
        frames = int(data.size)
        if frames <= 0:
            return PushResult(False, TOO_LARGE)
        data = data.copy()
        t0 = self._clock()
        dropped: list[tuple[str, int]] = []
        with self._cond:
            if frames > self._capacity and self._capacity > 0:
                # Никогда не поместится: явный отказ, а не тихая обрезка.
                self.stats["rejected_pushes"] += 1
                return PushResult(False, TOO_LARGE, (), 0.0)
            if policy in (TTS, CONTROL) and cancel_event is not None \
                    and cancel_event.is_set():
                self.stats["cancelled_pushes"] += 1
                return PushResult(False, CANCELLED, (), 0.0)
            if policy == CAPTURED:
                if not self._fits_locked(frames):
                    dropped = self._drop_locked(frames)
                    if dropped:
                        self.stats["overflow_events"] += 1
                    else:
                        # Нечего вытеснять, но и места нет: явный отказ.
                        self.stats["rejected_pushes"] += 1
                        return PushResult(False, BUSY, (), 0.0)
                self._append_locked(data, request_id, op_id)
                return PushResult(True, OVERFLOW_DROPPED if dropped else OK,
                                  dropped, 0.0)
            if policy == CONTROL:
                if not self._fits_locked(frames):
                    self.stats["rejected_pushes"] += 1
                    return PushResult(False, BUSY, (), 0.0)
                self._append_locked(data, request_id, op_id)
                return PushResult(True, OK)
            # TTS: ждём места (hysteresis: входим при high, просыпаемся при
            # low), не теряя чанк. Нет места истёк таймаут -> явный отказ.
            wait_started = None
            while True:
                fits = self._fits_locked(frames)
                pressured = self._frames > int(self._capacity * self._high)
                if fits and (not pressured or float(wait_sec) <= 0.0):
                    break
                if wait_started is None:
                    wait_started = self._clock()
                    self.stats["backpressure_waits"] += 1
                remaining = float(wait_sec) - (self._clock() - wait_started)
                if remaining <= 0:
                    if fits:
                        break
                    self.stats["backpressure_timeouts"] += 1
                    self.stats["rejected_pushes"] += 1
                    return PushResult(
                        False, BACKPRESSURE_TIMEOUT, (),
                        (self._clock() - t0) * 1000.0)
                if cancel_event is not None and cancel_event.is_set():
                    self.stats["cancelled_pushes"] += 1
                    return PushResult(False, CANCELLED, (),
                                      (self._clock() - t0) * 1000.0)
                self._waiters += 1
                try:
                    self._cond.wait(min(remaining, 0.05))
                finally:
                    self._waiters -= 1
            self._append_locked(data, request_id, op_id)
            return PushResult(True, OK, (), (self._clock() - t0) * 1000.0)

    def _append_locked(self, data: np.ndarray, request_id: str,
                       op_id: str) -> None:
        self._items.append(_Item(data, request_id, op_id, self._clock()))
        self._frames += int(data.size)
        self.stats["pushed_frames"] += int(data.size)
        self.stats["pushed_items"] += 1
        self.stats["max_frames"] = max(self.stats["max_frames"], self._frames)
        self.stats["max_items"] = max(self.stats["max_items"],
                                      len(self._items))

    def wait_for_space(self, timeout: float,
                       cancel_event: threading.Event | None = None) -> bool:
        """Подождать, пока очередь опустится ниже high watermark.

        Не вызывать из аудио-колбэка: это кооперативная обратная связь для
        продюсера. Возвращает False по таймауту/отмене; решение всё равно
        принимает последующий ``push``.
        """
        timeout = float(timeout)
        if timeout <= 0.0:
            return True
        deadline = self._clock() + timeout
        with self._cond:
            while self._frames > int(self._capacity * self._high):
                if cancel_event is not None and cancel_event.is_set():
                    return False
                remaining = deadline - self._clock()
                if remaining <= 0.0:
                    return False
                self._waiters += 1
                try:
                    self._cond.wait(min(remaining, 0.05))
                finally:
                    self._waiters -= 1
            return True

    # ---------- потребитель (аудио-колбэк) ----------
    def take_into(self, out: np.ndarray) -> tuple[list[tuple[str, int]], int]:
        """Заполнить ``out`` из очереди. Никогда не ждёт.

        Возвращает ``(consumed, stale)``: ``consumed`` - список
        ``(request_id, frames)`` в порядке очереди (для точной атрибуции в
        ledger), ``stale`` - сколько кадров выброшено по возрасту.
        """
        consumed: list[tuple[str, int]] = []
        stale = 0
        need = int(out.size)
        pos = 0
        now = self._clock()
        with self._cond:
            while pos < need and self._items:
                item = self._items[0]
                if self._max_age > 0 and now - item.ts > self._max_age:
                    self._items.pop(0)
                    left = item.remaining()
                    self._frames -= left
                    stale += left
                    self.stats["stale_frames"] += left
                    self.stats["stale_items"] += 1
                    continue
                take = min(need - pos, item.remaining())
                if take <= 0:
                    self._items.pop(0)
                    continue
                out[pos:pos + take] = item.pcm[item.pos:item.pos + take]
                item.pos += take
                pos += take
                self._frames -= take
                self.stats["taken_frames"] += take
                if consumed and consumed[-1][0] == item.request_id:
                    consumed[-1] = (item.request_id,
                                    consumed[-1][1] + take)
                else:
                    consumed.append((item.request_id, take))
                if item.remaining() <= 0:
                    self._items.pop(0)
                    self.stats["taken_items"] += 1
            if self._waiters and self._frames <= int(self._capacity * self._low):
                self._cond.notify_all()
        return consumed, stale

    # ---------- управление ----------
    def clear(self) -> list[tuple[str, int]]:
        """Очистить; вернуть остаток по request_id (для ledger)."""
        with self._cond:
            left: list[tuple[str, int]] = []
            for item in self._items:
                frames = item.remaining()
                if left and left[-1][0] == item.request_id:
                    left[-1] = (item.request_id, left[-1][1] + frames)
                else:
                    left.append((item.request_id, frames))
                self.stats["cleared_frames"] += frames
            self._items = []
            self._frames = 0
            self._cond.notify_all()
            return left

    def drop_request(self, request_id: str) -> int:
        """Убрать чанки одного запроса (отмена), вернуть кадры."""
        rid = str(request_id)
        dropped = 0
        with self._cond:
            kept: list[_Item] = []
            for item in self._items:
                if item.request_id == rid:
                    dropped += item.remaining()
                else:
                    kept.append(item)
            self._items = kept
            self._frames -= dropped
            if dropped:
                self.stats["cleared_frames"] += dropped
            self._cond.notify_all()
            return dropped

    def rescale(self, func) -> list[int]:
        """Применить ``func`` к остатку каждого чанка (ресемплинг при reopen).

        Возвращает новые длины в порядке очереди - вызывающий передаёт их в
        ``SinkLedger.rescale``. Метаданные и метки времени сохраняются.
        """
        with self._cond:
            lengths: list[int] = []
            for item in self._items:
                rest = item.pcm[item.pos:]
                new = np.asarray(func(rest), dtype=np.float32)
                item.pcm = new
                item.pos = 0
                lengths.append(int(new.size))
            self._frames = sum(lengths)
            self.stats["max_frames"] = max(self.stats["max_frames"],
                                           self._frames)
            self._cond.notify_all()
            return lengths

    # ---------- совместимость с list-API (тесты/старый код) ----------
    def append(self, chunk) -> None:
        """Как list.append, но по политике CAPTURED (без ожидания)."""
        self.push(chunk, policy=CAPTURED)

    def pop(self, index: int = 0):
        if index != 0:
            raise IndexError("BoundedPcmQueue supports pop(0) only")
        with self._cond:
            if not self._items:
                raise IndexError("pop from empty queue")
            item = self._items.pop(0)
            left = item.remaining()
            self._frames -= left
            if self._waiters and self._frames <= int(self._capacity * self._low):
                self._cond.notify_all()
            return item.pcm[item.pos:]

    def __getitem__(self, index):
        with self._cond:
            if isinstance(index, slice):
                return [item.pcm[item.pos:] for item in self._items[index]]
            item = self._items[index]
            return item.pcm[item.pos:]

    def __iter__(self):
        with self._cond:
            snapshot = [item.pcm[item.pos:] for item in self._items]
        return iter(snapshot)

    def __eq__(self, other) -> bool:
        if isinstance(other, BoundedPcmQueue):
            other = list(other)
        if isinstance(other, (list, tuple)):
            mine = list(self)
            if len(mine) != len(other):
                return False
            return all(np.array_equal(a, b) for a, b in zip(mine, other))
        return NotImplemented

    __hash__ = None
