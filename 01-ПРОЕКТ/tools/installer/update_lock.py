"""Межпроцессная блокировка установщика и обновления.

Один файл-лок на пользователя: Setup, тихий режим и обновление компонентов
не должны менять одну установку одновременно. Лок лежит вне заменяемого
дерева (``%LOCALAPPDATA%\\Auraloom\\update.lock``) и содержит PID, время
создания и случайный токен.

Захват атомарный: ``os.open(..., O_CREAT | O_EXCL)``. Если файл уже есть,
проверяется живость записавшего процесса. Мёртвый PID (или повреждённый и
старый файл) считается устаревшим локом и удаляется. Живой PID не трогается:
долгое обновление не должно быть «отобрано» по возрасту.

Остаётся узкое окно между проверкой устаревания и удалением файла. Оно
закрыто повторным сравнением содержимого непосредственно перед удалением, но
полностью атомарным сравнение с удалением на Windows не сделать. Для
установщика этого достаточно: худший исход — повторная попытка захвата.
"""

from __future__ import annotations

import json
import os
import socket
import sys
import time
import uuid

DEFAULT_STALE_AFTER = 24 * 60 * 60
_POLL_INTERVAL = 0.1


class LockBusy(RuntimeError):
    """Лок уже удерживается другим живым процессом."""


def default_lock_path() -> str:
    base = (os.environ.get("LOCALAPPDATA")
            or os.path.expanduser("~"))
    return os.path.join(base, "Auraloom", "update.lock")


def _pid_alive(pid: int) -> bool:
    """Жив ли процесс ``pid`` (без правки чужого процесса)."""
    if not isinstance(pid, int) or pid <= 0:
        return False
    if pid == os.getpid():
        return True
    if os.name == "nt":
        import ctypes

        kernel32 = ctypes.windll.kernel32
        # SYNCHRONIZE достаточно, чтобы дождаться завершения, и не даёт
        # прав на изменение процесса.
        handle = kernel32.OpenProcess(0x00100000, False, pid)
        if not handle:
            # 5 = ACCESS_DENIED: процесс есть, но открыть его нельзя.
            return kernel32.GetLastError() == 5
        try:
            # WAIT_TIMEOUT (258) = процесс ещё работает.
            return kernel32.WaitForSingleObject(handle, 0) == 258
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


class UpdateLock:
    """Межпроцессный лок установщика с восстановлением после падения.

    Использование::

        with UpdateLock():
            ...установка/обновление/удаление...

    ``pid_alive`` можно подменить в тестах; по умолчанию проверяется
    реальный процесс.
    """

    def __init__(self, path: str | None = None, *,
                 pid_alive=None, stale_after: int | None = DEFAULT_STALE_AFTER,
                 timeout: float = 0.0) -> None:
        self.path = os.path.abspath(path or default_lock_path())
        self.stale_after = stale_after
        self.timeout = timeout
        self._pid_alive = pid_alive or _pid_alive
        self._token = ""
        self._held = False

    # ------------------------------------------------------------- acquire
    def acquire(self, timeout: float | None = None) -> "UpdateLock":
        if self._held:
            return self
        wait = self.timeout if timeout is None else timeout
        deadline = time.monotonic() + max(0.0, float(wait))
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        while True:
            try:
                fd = os.open(self.path,
                             os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            except FileExistsError:
                if self._recover_stale():
                    continue
                if time.monotonic() >= deadline:
                    raise LockBusy(
                        "Установщик Auraloom уже запущен (обновление "
                        f"выполняется другим процессом): {self.path}")
                time.sleep(_POLL_INTERVAL)
                continue
            token = uuid.uuid4().hex
            payload = {
                "pid": os.getpid(),
                "token": token,
                "created": time.time(),
                "host": socket.gethostname(),
                "command": " ".join(sys.argv[:3]),
            }
            try:
                os.write(fd, json.dumps(payload, ensure_ascii=False)
                         .encode("utf-8"))
            finally:
                os.close(fd)
            self._token = token
            self._held = True
            return self

    # --------------------------------------------------------------- stale
    def _read(self) -> tuple[bytes, dict]:
        with open(self.path, "rb") as fh:
            raw = fh.read()
        try:
            data = json.loads(raw.decode("utf-8")) if raw else {}
        except (ValueError, UnicodeDecodeError):
            data = {}
        return raw, data if isinstance(data, dict) else {}

    def _is_stale(self, data: dict) -> bool:
        pid = data.get("pid")
        if isinstance(pid, int) and pid > 0:
            return not self._pid_alive(pid)
        # Повреждённый/пустой файл: удаляем только по возрасту, чтобы не
        # сломать чужой захват в момент записи.
        if not self.stale_after:
            return False
        try:
            mtime = os.path.getmtime(self.path)
        except OSError:
            return False
        return time.time() - mtime > self.stale_after

    def _recover_stale(self) -> bool:
        try:
            raw, data = self._read()
        except OSError:
            return False
        if not self._is_stale(data):
            return False
        # Повторная сверка: не удалить лок, который уже пересоздан.
        try:
            current, _ = self._read()
        except OSError:
            return True
        if current != raw:
            return False
        try:
            os.remove(self.path)
        except OSError:
            return False
        return True

    # -------------------------------------------------------------- release
    def release(self) -> None:
        if not self._held:
            return
        self._held = False
        try:
            _raw, data = self._read()
        except OSError:
            return
        if data.get("token") != self._token:
            # Лок уже пересоздан другим процессом: не удаляем чужой.
            return
        try:
            os.remove(self.path)
        except OSError:
            pass

    @property
    def held(self) -> bool:
        return self._held

    def __enter__(self) -> "UpdateLock":
        return self.acquire()

    def __exit__(self, exc_type, exc, tb) -> None:
        self.release()
