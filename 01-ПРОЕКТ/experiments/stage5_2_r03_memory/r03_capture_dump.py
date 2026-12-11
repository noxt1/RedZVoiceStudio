"""Capture a full-memory minidump when the R-03 native crash occurs.

Runs the same module slice as ``stage5_suite_slice.py`` in-process (no
debugger, so GC timing is unchanged). An unhandled-exception filter signals a
pre-started helper process, which writes a MiniDumpWithFullMemory of this
process via dbghelp while the crashing thread waits. Diagnostic only; never
used by the product.

Usage (product interpreter, from ``01-ПРОЕКТ``)::

    python experiments/stage5_2_r03_memory/r03_capture_dump.py \
        --count 53 --out B:\\Auraloom-Stage5.2-2026-12-11\\dumps\\r03_full.dmp
"""

from __future__ import annotations

import argparse
import ctypes
import os
import struct
import subprocess
import sys
import unittest
from ctypes import wintypes

PROJECT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
ORDER_FILE = os.environ.get(
    "AURALOOM_STAGE5_ORDER",
    r"B:\Auraloom-Stage5-Runtime-2026-12-11\raw\test_module_order.txt")

EXCEPTION_EXECUTE_HANDLER = 1
MINIDUMP_WITH_FULL_MEMORY = 0x00000002
MINIDUMP_WITH_HANDLE_DATA = 0x00000004
MINIDUMP_WITH_THREAD_INFO = 0x00001000
MINIDUMP_WITH_FULL_MEMORY_INFO = 0x00040000
EVENT_MODIFY_STATE = 0x0002
PROCESS_ACCESS = 0x0400 | 0x0010 | 0x0040  # QUERY_INFORMATION | VM_READ | DUP_HANDLE


class _ExceptionPointers(ctypes.Structure):
    _fields_ = [("ExceptionRecord", ctypes.c_void_p),
                ("ContextRecord", ctypes.c_void_p)]


_EXCEPTION_RECORD_SIZE = 152   # sizeof(EXCEPTION_RECORD) on x64
_CONTEXT_SIZE = 0x4D0          # sizeof(CONTEXT) on x64


def _kernel32():
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.GetCurrentProcess.restype = wintypes.HANDLE
    k32.GetCurrentProcessId.restype = wintypes.DWORD
    k32.GetCurrentThreadId.restype = wintypes.DWORD
    k32.OpenProcess.restype = wintypes.HANDLE
    k32.CreateEventW.restype = wintypes.HANDLE
    k32.OpenEventW.restype = wintypes.HANDLE
    k32.ReadProcessMemory.argtypes = [
        wintypes.HANDLE, ctypes.c_void_p, ctypes.c_void_p,
        ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
    k32.ReadProcessMemory.restype = wintypes.BOOL
    return k32


def _dbghelp():
    dbg = ctypes.WinDLL("dbghelp", use_last_error=True)
    dbg.MiniDumpWriteDump.argtypes = [
        wintypes.HANDLE, wintypes.DWORD, wintypes.HANDLE, wintypes.DWORD,
        ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
    dbg.MiniDumpWriteDump.restype = wintypes.BOOL
    return dbg


def _open_dump_file(path: str) -> int:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    handle = _kernel32().CreateFileW(
        path, 0x40000000, 0, None, 2, 0x80, None)  # GENERIC_WRITE, CREATE_ALWAYS
    if handle == -1 or handle == 0xFFFFFFFFFFFFFFFF:
        raise OSError(ctypes.get_last_error(), "CreateFileW failed", path)
    return handle


_state: dict = {}


def _install_dump_filter(path: str, crash_event: str, done_event: str) -> None:
    if not _state:
        k32 = _kernel32()
        crash = k32.CreateEventW(None, True, False, crash_event)
        done = k32.CreateEventW(None, True, False, done_event)
        if not crash or not done:
            raise OSError(ctypes.get_last_error(), "CreateEventW failed")

        def _note(msg: str) -> None:
            try:
                fd = os.open(path + ".steps", os.O_APPEND | os.O_CREAT | os.O_WRONLY)
                os.write(fd, (str(msg) + "\n").encode("utf-8", "replace"))
                os.close(fd)
            except Exception:
                pass

        def _filter(info: ctypes.c_void_p) -> int:
            try:
                _note("enter")
                ep = ctypes.cast(info, ctypes.POINTER(_ExceptionPointers)).contents
                exc = ctypes.string_at(ep.ExceptionRecord, _EXCEPTION_RECORD_SIZE)
                ctx = ctypes.string_at(ep.ContextRecord, _CONTEXT_SIZE)
                _note("context copied")
                regs = struct.unpack("<17Q", ctx[0x78:0x78 + 17 * 8])
                reg_names = ("Rax", "Rcx", "Rdx", "Rbx", "Rsp", "Rbp", "Rsi",
                             "Rdi", "R8", "R9", "R10", "R11", "R12", "R13",
                             "R14", "R15", "Rip")
                captured = {}
                process = k32.GetCurrentProcess()
                for name, addr in zip(reg_names, regs):
                    if not addr or addr < 0x10000:
                        continue
                    buf = ctypes.create_string_buffer(0x100)
                    read = ctypes.c_size_t(0)
                    ok = k32.ReadProcessMemory(
                        process, ctypes.c_void_p(addr), buf, 0x100,
                        ctypes.byref(read))
                    if ok:
                        captured[name] = (addr, bytes(buf[:read.value]))
                _note(f"memory captured {sorted(captured)}")
                with open(path + ".exception", "wb") as fh:
                    fh.write(k32.GetCurrentThreadId().to_bytes(4, "little"))
                    fh.write(exc)
                    fh.write(ctx)
                _note("exception written")
                with open(path + ".memory", "wb") as fh:
                    for name, (addr, blob) in captured.items():
                        fh.write(name.encode() + b" " + f"{addr:x}".encode()
                                 + b" " + blob.hex().encode() + b"\n")
                _note("memory written")
                k32.SetEvent(crash)
                _note("crash event set")
                k32.WaitForSingleObject(done, 180000)
                _note("done")
            except Exception as exc:  # pragma: no cover - crash path only
                _note("EXC " + repr(exc))
            return EXCEPTION_EXECUTE_HANDLER

        callback = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p)(_filter)
        k32.SetUnhandledExceptionFilter.argtypes = [ctypes.c_void_p]
        k32.SetUnhandledExceptionFilter.restype = ctypes.c_void_p
        _state.update(k32=k32, callback=callback)

    _state["k32"].SetUnhandledExceptionFilter(
        ctypes.cast(_state["callback"], ctypes.c_void_p))


class _MinidumpExceptionInformation(ctypes.Structure):
    _fields_ = [("ThreadId", wintypes.DWORD),
                ("ExceptionPointers", ctypes.c_void_p),
                ("ClientPointers", wintypes.BOOL)]


def _run_helper(pid: int, path: str, crash_event: str, done_event: str) -> int:
    k32 = _kernel32()
    dbg = _dbghelp()
    crash = k32.OpenEventW(EVENT_MODIFY_STATE, False, crash_event)
    done = k32.OpenEventW(EVENT_MODIFY_STATE, False, done_event)
    if not crash or not done:
        raise OSError(ctypes.get_last_error(), "OpenEventW failed")
    k32.WaitForSingleObject(crash, 600000)
    handle = _open_dump_file(path)
    process = k32.OpenProcess(PROCESS_ACCESS, False, pid)
    ok = 0
    err = 0
    if process:
        exc_buf = ctx_buf = ep = mei = None
        exc_path = path + ".exception"
        exc_param = None
        if os.path.exists(exc_path):
            with open(exc_path, "rb") as fh:
                raw = fh.read()
            tid = int.from_bytes(raw[:4], "little")
            exc_buf = ctypes.create_string_buffer(
                raw[4:4 + _EXCEPTION_RECORD_SIZE], _EXCEPTION_RECORD_SIZE)
            ctx_buf = ctypes.create_string_buffer(
                raw[4 + _EXCEPTION_RECORD_SIZE:], _CONTEXT_SIZE)
            ep = _ExceptionPointers(ctypes.addressof(exc_buf),
                                    ctypes.addressof(ctx_buf))
            mei = _MinidumpExceptionInformation(
                tid, ctypes.addressof(ep), True)
            exc_param = ctypes.byref(mei)
        ok = dbg.MiniDumpWriteDump(
            process, pid, handle,
            MINIDUMP_WITH_FULL_MEMORY | MINIDUMP_WITH_HANDLE_DATA
            | MINIDUMP_WITH_THREAD_INFO | MINIDUMP_WITH_FULL_MEMORY_INFO,
            exc_param, None, None)
        err = ctypes.get_last_error()
    else:
        err = ctypes.get_last_error()
    with open(path + ".helper_result", "w", encoding="utf-8") as fh:
        fh.write(f"ok={ok} err={err} process={bool(process)}\n")
    k32.SetEvent(done)
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--count", type=int, required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    crash_event = f"AuraloomR03Crash_{os.getpid()}"
    done_event = f"AuraloomR03Done_{os.getpid()}"
    _install_dump_filter(args.out, crash_event, done_event)
    helper = subprocess.Popen(
        [sys.executable, os.path.abspath(__file__), "--dump-helper",
         str(os.getpid()), args.out, crash_event, done_event])

    with open(ORDER_FILE, encoding="utf-8") as fh:
        order = [line.strip() for line in fh if line.strip()]
    peer = "test_peer_incoming_qt"
    target = next(i for i, m in enumerate(order) if m == peer)
    selected = order[: min(args.count, target)] + [peer]
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    sys.path.insert(0, os.path.join(PROJECT, "tests"))
    sys.path.insert(0, os.path.join(PROJECT, "app", "qtapp"))
    sys.path.insert(0, os.path.join(PROJECT, "app"))

    from live_engine import LiveEngine

    import gc
    import threading
    from PySide6.QtCore import QObject, QTimer
    gc_log = open(args.out + ".gc", "w", buffering=1, encoding="utf-8")
    main_thread_id = threading.get_ident()
    _gc_snap = {}

    def _qt_extra(obj):
        try:
            if isinstance(obj, QTimer):
                return (f"timerId={obj.timerId()} active={obj.isActive()} "
                        f"interval={obj.interval()} name={obj.objectName()!r}")
            return f"name={obj.objectName()!r}"
        except Exception:
            return "?"

    def _gc_cb(phase, info):
        tid = threading.get_ident()
        if tid == main_thread_id:
            if phase == "stop":
                gc_log.write(f"gc gen={info['generation']} "
                             f"collected={info['collected']} thread=main\n")
            return
        if phase == "start":
            snap = {}
            for obj in gc.get_objects():
                if isinstance(obj, QObject):
                    snap[id(obj)] = (type(obj).__name__, _qt_extra(obj))
            _gc_snap[tid] = snap
        else:
            snap = _gc_snap.pop(tid, {})
            alive = {id(obj) for obj in gc.get_objects()
                     if isinstance(obj, QObject)}
            dead = [v for k, v in snap.items() if k not in alive]
            gc_log.write(
                f"OFFMAIN gc gen={info['generation']} "
                f"collected={info['collected']} thread={tid} "
                f"({threading.current_thread().name}) dead_qt={dead}\n")

    gc.callbacks.append(_gc_cb)

    _orig_on_loopback = LiveEngine._on_loopback_pcm

    def _armed_on_loopback(self, *a, **kw):
        _install_dump_filter(args.out, crash_event, done_event)
        return _orig_on_loopback(self, *a, **kw)

    LiveEngine._on_loopback_pcm = _armed_on_loopback

    try:
        suite = unittest.defaultTestLoader.loadTestsFromNames(selected)
        result = unittest.TextTestRunner(verbosity=1).run(suite)
    finally:
        if helper.poll() is None:
            helper.terminate()
    print(f"SLICE count={args.count} modules={len(selected)} "
          f"tests={result.testsRun} failures={len(result.failures)} "
          f"errors={len(result.errors)}", flush=True)
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--dump-helper":
        raise SystemExit(_run_helper(int(sys.argv[2]), sys.argv[3],
                                    sys.argv[4], sys.argv[5]))
    raise SystemExit(main())
