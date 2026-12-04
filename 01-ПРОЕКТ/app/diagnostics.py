"""Диагностика приложения: буфер событий и единый ZIP-отчёт.

Движок присылает события `diag` через IPC; здесь они складываются в
кольцевой буфер в памяти (последние 5 минут) и в существующий
`workspace/logs/diagnostics.log`. Файловых операций на аудиотракт нет:
запись идёт из GUI-потока при обработке события.

Модуль намеренно не тянет Qt и torch: отчёт собирается по запросу.
"""

from __future__ import annotations

import json
import os
import sys
import threading
import time

_HERE = os.path.dirname(os.path.abspath(__file__))
if getattr(sys, "frozen", False):
    _BASE = getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
else:
    _BASE = os.path.dirname(_HERE)
_TOOLS = os.path.join(_BASE, "tools")
if _TOOLS not in sys.path:
    sys.path.insert(0, _TOOLS)

import branding                      # noqa: E402
import diagnostics_core as core      # noqa: E402
import studio_paths as sp            # noqa: E402

LOG_MAX_BYTES = 5 * 1024 * 1024


class Diagnostics:
    """Один экземпляр на процесс приложения."""

    def __init__(self) -> None:
        self.run_id = core.run_id()
        self.events = core.RingBuffer()
        self._lock = threading.Lock()
        self._log_writes = 0
        self.engine_env: dict = {}
        self.engine_run_id = ""
        self.last_op = ""
        self._last_context = ""

    # -- приём событий -----------------------------------------------------
    def record(self, event: dict) -> None:
        """Принять событие движка или GUI. Ошибки диагностики не выходят."""
        try:
            item = dict(event or {})
            if item.get("event") == "diag":
                item.pop("event", None)
            item.setdefault("schema", core.SCHEMA_VERSION)
            item.setdefault("run_id", self.run_id)
            item.setdefault("ts", time.time())
            if item.get("op_id"):
                self.last_op = str(item["op_id"])
            self.events.add(item)
            self._append_log(item)
        except Exception:
            return

    def record_stage(self, stage: str, status: str, **fields) -> None:
        op = str(fields.pop("op_id", "") or self.last_op)
        event = {"schema": core.SCHEMA_VERSION, "run_id": self.run_id,
                 "op_id": op, "dir": fields.pop("dir", "outgoing"),
                 "stage": stage, "status": status, "attempt": 1,
                 "ts": time.time()}
        event.update(fields)
        self.record(event)

    def _append_log(self, event: dict) -> None:
        """Существующий формат diagnostics.log: одна JSON-строка."""
        try:
            logs = os.path.join(sp.workspace(), "logs")
            os.makedirs(logs, exist_ok=True)
            path = os.path.join(logs, "diagnostics.log")
            self._log_writes += 1
            if self._log_writes % 200 == 0:
                self._rotate(path)
            safe = core.sanitize_event(event)
            safe["ts"] = time.strftime("%Y-%m-%d %H:%M:%S")
            with open(path, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(safe, ensure_ascii=False) + "\n")
        except Exception:
            return

    @staticmethod
    def _rotate(path: str) -> None:
        try:
            if os.path.getsize(path) <= LOG_MAX_BYTES:
                return
            old = path + ".1"
            if os.path.exists(old):
                try:
                    os.remove(old)
                except OSError:
                    return
            os.replace(path, old)
        except Exception:
            return

    # -- отчёт -------------------------------------------------------------
    def build(self, path: str, *, include_device_names: bool = False,
              config: dict | None = None,
              process: dict | None = None) -> dict:
        """Собрать ZIP. Возвращает report.json (уже без текстов фраз).

        Сырые `diagnostics.log`/`live_engine.log` не читаются: в их старых
        строках могут быть фразы и переводы. В архив идут только события
        из буфера, прошедшие allow-list.
        """
        workspace = sp.workspace()
        env = core.collect_environment(
            app_version=branding.APP_VERSION,
            build_id=_build_id(),
            config=config or {},
            engine_env=self.engine_env)
        env["_dropped"] = self.events.dropped()
        env["process"] = _safe_process(process or {})
        event_list = self.events.snapshot()
        if not include_device_names:
            event_list = [_pseudonymise_devices(e) for e in event_list]
        return core.build_report(
            path,
            events=event_list,
            environment=env,
            include_device_names=include_device_names,
            workspace=workspace,
            app_version=branding.APP_VERSION)

    def summary_text(self) -> str:
        summary = core.summarize(self.events.snapshot())
        if not summary.get("op_id"):
            return "событий пока нет — скажите фразу и повторите"
        incident = summary.get("incident") or {}
        head = (f"последний этап отказа: {incident.get('stage') or '—'}"
                f" · последний успешный: "
                f"{summary.get('last_successful_stage') or '—'}")
        if incident.get("error_class"):
            head += f" · {incident['error_class']}"
        return head


def _build_id() -> str:
    try:
        exe = sys.executable if getattr(sys, "frozen", False) else ""
        if not exe:
            return "sources"
        stat = os.stat(exe)
        return f"{branding.APP_VERSION}+{stat.st_size}"
    except Exception:
        return branding.APP_VERSION


def _safe_process(info: dict) -> dict:
    """Безопасный снимок процесса движка без PID и путей."""
    try:
        return {
            "state": str(info.get("state") or "UNKNOWN"),
            "exit_code": info.get("exit_code"),
            "last_heartbeat": info.get("last_heartbeat"),
            "protocol": info.get("protocol"),
            "engine_run_id": str(info.get("engine_run_id") or ""),
        }
    except Exception:
        return {"state": "UNKNOWN"}


def _pseudonymise_devices(event: dict) -> dict:
    """Имена аудиоустройств — только по явному согласию пользователя."""
    try:
        item = dict(event)
        for key in ("device", "device_name", "input_device", "output_device"):
            if key in item and item[key]:
                item[key] = "аудиоустройство"
        return item
    except Exception:
        return event


_INSTANCE: Diagnostics | None = None
_LOCK = threading.Lock()


def get() -> Diagnostics:
    global _INSTANCE
    with _LOCK:
        if _INSTANCE is None:
            _INSTANCE = Diagnostics()
        return _INSTANCE
