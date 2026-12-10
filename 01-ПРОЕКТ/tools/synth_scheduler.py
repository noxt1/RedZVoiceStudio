"""Планировщик синтеза: IPC-цикл отдельно от тяжёлой работы (Stage 3, M3).

Зачем: главный цикл ``tools/live_translate.py`` обрабатывал ``translate``/
``speak`` inline, поэтому во время многосекундного синтеза не читал stdin:
ping/status/cancel/stop/ACK стояли в трубе до конца синтеза (D-30, отчёт M1
§11). Здесь тяжёлая работа вынесена в ОДИН постоянный рабочий поток (не поток
на запрос), а IPC-цикл остаётся только управлением.

Контракт:
  * Очередь заданий ограничена (``max_queue``); при переполнении -
    явный отказ (busy), а не блокировка IPC и не рост памяти.
  * Доступ к ``Engine`` сериализован ``engine_lock`` (RLock): движок не
    потокобезопасен. Рабочий ждёт замок с проверкой отмены, поэтому
    отменённое задание не держит ресурс.
  * ``cancel`` - потокобезопасный сигнал (``CancelToken``): выставляется из
    IPC-цикла, проверяется между чанками синтеза и при ожидании замка.
    Получатель отвечает на команду сразу, не дожидаясь синтеза.
  * Каждое задание хранит РАЗДЕЛЬНО: приход команды (``arrival_ts``),
    принятие в очередь (``accepted_ts``), начало работы (``started_ts``),
    сигнал отмены (``cancel_signal_ts``) и фактическое завершение
    (``completed_ts``). Они никогда не подменяют друг друга.
  * Смена поколения/старые ACK: отменённое задание не генерирует новых
    чанков (проверка в местах отправки), а новый запрос получает свой
    request_id и registered-барьер, поэтому старые ACK не отображаются на
    новую операцию.
"""

from __future__ import annotations

import threading
import time
from collections import deque


class SynthesisCancelled(Exception):
    """Синтез прерван отменой (не ошибка движка)."""


class CancelToken:
    """Потокобезопасный сигнал отмены с временем и причиной."""

    __slots__ = ("_event", "reason", "cancelled_ts")

    def __init__(self) -> None:
        self._event = threading.Event()
        self.reason = ""
        self.cancelled_ts = 0.0

    def cancel(self, reason: str = "", ts: float | None = None) -> bool:
        first = not self._event.is_set()
        if first:
            self.reason = str(reason or "cancel")
            self.cancelled_ts = float(ts if ts is not None else time.monotonic())
        self._event.set()
        return first

    def is_set(self) -> bool:
        return self._event.is_set()

    def wait(self, timeout: float | None = None) -> bool:
        return self._event.wait(timeout)


class SynthesisJob:
    """Одно задание синтеза и его таймлайн (только числа и короткие id)."""

    __slots__ = ("job_id", "command", "payload", "cmd_id", "token",
                 "arrival_ts", "accepted_ts", "started_ts", "lock_ts",
                 "cancel_signal_ts", "completed_ts", "outcome", "error")

    def __init__(self, job_id: str, command: str, payload: dict,
                 cmd_id, token: CancelToken, arrival_ts: float) -> None:
        self.job_id = job_id
        self.command = str(command)
        self.payload = dict(payload or {})
        self.cmd_id = cmd_id
        self.token = token
        self.arrival_ts = float(arrival_ts)
        self.accepted_ts = 0.0
        self.started_ts = 0.0
        self.lock_ts = 0.0
        self.cancel_signal_ts = 0.0
        self.completed_ts = 0.0
        self.outcome = ""
        self.error = ""

    def timeline(self) -> dict:
        def ms(a, b):
            if not a or not b:
                return None
            return round((b - a) * 1000.0, 3)
        return {
            "job_id": self.job_id, "command": self.command,
            "cmd_id": self.cmd_id, "outcome": self.outcome,
            "arrival_ts": self.arrival_ts,
            "accepted_ts": self.accepted_ts or None,
            "started_ts": self.started_ts or None,
            "lock_ts": self.lock_ts or None,
            "cancel_signal_ts": self.cancel_signal_ts or None,
            "completed_ts": self.completed_ts or None,
            "accepted_ms": ms(self.arrival_ts, self.accepted_ts),
            "queue_ms": ms(self.accepted_ts, self.started_ts),
            "run_ms": ms(self.started_ts, self.completed_ts),
            "cancel_to_complete_ms": ms(self.cancel_signal_ts,
                                        self.completed_ts),
        }


class SynthesisScheduler:
    """Один постоянный рабочий поток + ограниченная очередь заданий."""

    def __init__(self, engine, runner, emit, log=lambda _m: None,
                 max_queue: int = 8, engine_lock=None,
                 clock=time.monotonic) -> None:
        self._engine = engine
        self._runner = runner
        self._emit = emit
        self._log = log
        self._clock = clock
        self._max_queue = max(1, int(max_queue))
        self._engine_lock = (engine_lock
                             or getattr(engine, "engine_lock", None)
                             or threading.RLock())
        self._cond = threading.Condition(threading.Lock())
        self._jobs: deque[SynthesisJob] = deque()
        self._running: SynthesisJob | None = None
        self._closed = False
        self._seq = 0
        self._completed: deque[dict] = deque(maxlen=256)
        self.stats = {
            "submitted": 0, "accepted": 0, "rejected_full": 0,
            "rejected_closed": 0, "completed": 0, "errors": 0,
            "cancelled": 0, "cancel_receipts": 0, "cancel_targets": 0,
            "cancelled_before_start": 0,
        }
        self._worker = threading.Thread(
            target=self._loop, name="synthesis-worker", daemon=True)
        self._worker.start()

    # ---------- вход ----------
    def submit(self, command: str, payload: dict, cmd_id=None,
               arrival_ts: float | None = None) -> SynthesisJob | None:
        """Принять задание в очередь. None = отказ (закрыто/переполнено)."""
        now = self._clock()
        with self._cond:
            self.stats["submitted"] += 1
            if self._closed:
                self.stats["rejected_closed"] += 1
                return None
            if len(self._jobs) >= self._max_queue:
                self.stats["rejected_full"] += 1
                return None
            self._seq += 1
            job = SynthesisJob(f"synth-{self._seq}", command, payload, cmd_id,
                               CancelToken(),
                               self._clock() if arrival_ts is None
                               else arrival_ts)
            job.accepted_ts = now
            self._jobs.append(job)
            self.stats["accepted"] += 1
            self._cond.notify_all()
            return job

    # ---------- отмена/остановка ----------
    def _targets_locked(self, job_id, seq, op_id, all_jobs):
        pool = list(self._jobs)
        if self._running is not None:
            pool.append(self._running)
        out = []
        for job in pool:
            if all_jobs:
                match = True
            elif job_id:
                match = job.job_id == job_id
            elif seq is not None:
                try:
                    match = int(job.payload.get("seq", -1)) == int(seq)
                except Exception:
                    match = False
            elif op_id:
                match = str(job.payload.get("op_id") or "") == str(op_id)
            else:
                match = False
            if match:
                out.append(job)
        return out

    def cancel(self, job_id: str | None = None, seq: int | None = None,
               op_id: str | None = None, all_jobs: bool = False,
               reason: str = "cancel") -> list[str]:
        """Выставить сигнал отмены и вернуть id целей СРАЗУ (не ждать)."""
        now = self._clock()
        with self._cond:
            targets = self._targets_locked(job_id, seq, op_id, all_jobs)
            ids = []
            for job in targets:
                if job.token.cancel(reason, now) and not job.cancel_signal_ts:
                    job.cancel_signal_ts = now
                ids.append(job.job_id)
            self.stats["cancel_receipts"] += 1
            self.stats["cancel_targets"] += len(ids)
            self._cond.notify_all()
            return ids

    def stop_all(self, reason: str = "stop") -> list[str]:
        return self.cancel(all_jobs=True, reason=reason)

    def shutdown(self, timeout: float = 3.0) -> None:
        with self._cond:
            self._closed = True
            self._cond.notify_all()
        self.stop_all("shutdown")
        worker = self._worker
        if worker is not None and worker.is_alive():
            worker.join(max(0.0, float(timeout)))

    # ---------- состояние ----------
    def status(self) -> dict:
        with self._cond:
            running = None
            if self._running is not None:
                running = {"job_id": self._running.job_id,
                           "command": self._running.command,
                           "started_ts": self._running.started_ts or None}
            return {
                "worker_alive": bool(self._worker
                                     and self._worker.is_alive()),
                "closed": self._closed,
                "queue_depth": len(self._jobs),
                "max_queue": self._max_queue,
                "running": running,
                "counters": dict(self.stats),
                "recent": list(self._completed)[-5:],
            }

    # ---------- рабочий ----------
    def _loop(self) -> None:
        while True:
            with self._cond:
                while not self._jobs and not self._closed:
                    self._cond.wait(0.2)
                if self._closed and not self._jobs:
                    return
                job = self._jobs.popleft()
                self._running = job
            try:
                self._run(job)
            except Exception as exc:  # noqa: BLE001 - рабочий не должен умереть
                self._log(f"[engine] synthesis worker: "
                          f"{type(exc).__name__}: {exc}")
                self._complete(job, "error", f"{type(exc).__name__}: {exc}")
            finally:
                with self._cond:
                    self._running = None
                    self._cond.notify_all()

    def _run(self, job: SynthesisJob) -> None:
        if job.token.is_set():
            self._complete(job, "cancelled_before_start")
            return
        job.started_ts = self._clock()
        lock = self._engine_lock
        while True:
            if job.token.is_set():
                self._complete(job, "cancelled_waiting_engine")
                return
            if lock.acquire(timeout=0.02):
                break
        job.lock_ts = self._clock()
        outcome = "done"
        error = ""
        token_local = getattr(self._engine, "_cancel_local", None)
        try:
            if job.token.is_set():
                outcome = "cancelled_before_engine"
            else:
                if token_local is not None:
                    token_local.token = job.token
                try:
                    self._runner(job)
                except SynthesisCancelled:
                    outcome = "cancelled"
                except Exception as exc:  # noqa: BLE001
                    outcome = "error"
                    error = f"{type(exc).__name__}: {exc}"
                    self._log(f"[engine] синтез {job.job_id}: {error}")
                finally:
                    if token_local is not None:
                        token_local.token = None
                if job.token.is_set() and outcome == "done":
                    outcome = "cancelled_after_run"
        finally:
            lock.release()
        self._complete(job, outcome, error)

    def _complete(self, job: SynthesisJob, outcome: str,
                  error: str = "") -> None:
        job.completed_ts = self._clock()
        job.outcome = str(outcome)
        job.error = error
        record = job.timeline()
        with self._cond:
            self.stats["completed"] += 1
            if outcome == "error":
                self.stats["errors"] += 1
            if outcome.startswith("cancelled"):
                self.stats["cancelled"] += 1
            self._completed.append(record)
        # cmd_done приходит от РАБОЧЕГО (фактическое завершение), а не от
        # IPC-цикла: GUI получает точку завершения, а не точку чтения.
        try:
            self._emit({
                "event": "cmd_done", "cmd": job.command, "id": job.cmd_id,
                "ts": time.time(),
                "duration_ms": int((job.completed_ts - job.arrival_ts) * 1000),
                "deferred": True, **record,
            })
        except Exception:  # noqa: BLE001
            pass
