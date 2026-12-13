"""Win32 primitives for the Auraloom Testing System.

No third-party GUI dependency: ctypes against user32/gdi32/kernel32/psapi/dwmapi.
Pillow is used only to hold and compare images (already a project dependency).

Capture methods are deliberately separate and labelled:

* :func:`capture_desktop` - ``BitBlt`` from the *screen* DC: the pixels the user
  actually sees.  It cannot render anything into the target window.
* :func:`capture_window_forced` - ``PrintWindow`` into a memory DC.  This may
  force a repaint and is therefore **never** proof that the window presents
  frames normally; it is diagnostics only.

Mouse and keyboard input go through the real input queue (``SendInput``).
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import hashlib
import os
import re
import subprocess
import sys
import time
from dataclasses import dataclass, field

from PIL import Image, ImageChops

user32 = ctypes.WinDLL("user32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
psapi = ctypes.WinDLL("psapi", use_last_error=True)
dwmapi = ctypes.WinDLL("dwmapi", use_last_error=True)
ntdll = ctypes.WinDLL("ntdll", use_last_error=True)
version_dll = ctypes.WinDLL("version", use_last_error=True)

try:  # per-monitor DPI aware: coordinates stay physical pixels
    user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
except Exception:  # older Windows
    try:
        ctypes.WinDLL("shcore").SetProcessDpiAwareness(2)
    except Exception:
        pass

HWND = wt.HWND
DWORD = wt.DWORD
RECT = wt.RECT

# ---------------------------------------------------------------- prototypes
user32.EnumWindows.argtypes = [ctypes.c_void_p, wt.LPARAM]
user32.EnumWindows.restype = wt.BOOL
user32.GetWindowTextW.argtypes = [HWND, wt.LPWSTR, ctypes.c_int]
user32.GetWindowTextLengthW.argtypes = [HWND]
user32.IsWindowVisible.argtypes = [HWND]
user32.IsWindow.argtypes = [HWND]
user32.IsIconic.argtypes = [HWND]
user32.GetWindowRect.argtypes = [HWND, ctypes.POINTER(RECT)]
user32.GetClientRect.argtypes = [HWND, ctypes.POINTER(RECT)]
user32.ClientToScreen.argtypes = [HWND, ctypes.POINTER(wt.POINT)]
user32.GetClassNameW.argtypes = [HWND, wt.LPWSTR, ctypes.c_int]
user32.GetWindowThreadProcessId.argtypes = [HWND, ctypes.POINTER(DWORD)]
user32.GetForegroundWindow.restype = HWND
user32.GetWindowDC.argtypes = [HWND]
user32.GetWindowDC.restype = wt.HDC
user32.GetDC.argtypes = [HWND]
user32.GetDC.restype = wt.HDC
user32.ReleaseDC.argtypes = [HWND, wt.HDC]
user32.PrintWindow.argtypes = [HWND, wt.HDC, wt.UINT]
user32.PrintWindow.restype = wt.BOOL
user32.SetForegroundWindow.argtypes = [HWND]
user32.ShowWindow.argtypes = [HWND, ctypes.c_int]
user32.BringWindowToTop.argtypes = [HWND]
user32.PostMessageW.argtypes = [HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
user32.SendMessageTimeoutW.argtypes = [
    HWND, wt.UINT, wt.WPARAM, wt.LPARAM, wt.UINT, wt.UINT,
    ctypes.POINTER(ctypes.c_void_p)]
user32.SendMessageTimeoutW.restype = ctypes.c_void_p
user32.GetWindowLongW.argtypes = [HWND, ctypes.c_int]
user32.GetWindowLongW.restype = ctypes.c_long
user32.IsHungAppWindow.argtypes = [HWND]
user32.GetDpiForWindow.argtypes = [HWND]
user32.GetDpiForWindow.restype = wt.UINT
user32.SetCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]
user32.GetCursorPos.argtypes = [ctypes.POINTER(wt.POINT)]
user32.WindowFromPoint.argtypes = [wt.POINT]
user32.WindowFromPoint.restype = HWND
user32.GetSystemMetrics.argtypes = [ctypes.c_int]
user32.MapWindowPoints.argtypes = [HWND, HWND, ctypes.POINTER(wt.POINT),
                                  wt.UINT]
user32.GetGUIThreadInfo.argtypes = [DWORD, ctypes.c_void_p]
user32.AttachThreadInput.argtypes = [DWORD, DWORD, wt.BOOL]
user32.GetWindowThreadProcessId.restype = DWORD

gdi32.CreateCompatibleDC.argtypes = [wt.HDC]
gdi32.CreateCompatibleDC.restype = wt.HDC
gdi32.CreateCompatibleBitmap.argtypes = [wt.HDC, ctypes.c_int, ctypes.c_int]
gdi32.CreateCompatibleBitmap.restype = wt.HBITMAP
gdi32.SelectObject.argtypes = [wt.HDC, wt.HGDIOBJ]
gdi32.SelectObject.restype = wt.HGDIOBJ
gdi32.BitBlt.argtypes = [wt.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                        ctypes.c_int, wt.HDC, ctypes.c_int, ctypes.c_int, DWORD]
gdi32.BitBlt.restype = wt.BOOL
gdi32.DeleteObject.argtypes = [wt.HGDIOBJ]
gdi32.DeleteDC.argtypes = [wt.HDC]
gdi32.GetDIBits.argtypes = [wt.HDC, wt.HBITMAP, wt.UINT, wt.UINT,
                           ctypes.c_void_p, ctypes.c_void_p, wt.UINT]

kernel32.OpenProcess.argtypes = [DWORD, wt.BOOL, DWORD]
kernel32.OpenProcess.restype = wt.HANDLE
kernel32.CloseHandle.argtypes = [wt.HANDLE]
kernel32.QueryFullProcessImageNameW.argtypes = [
    wt.HANDLE, DWORD, wt.LPWSTR, ctypes.POINTER(DWORD)]
kernel32.GetProcessTimes.argtypes = [
    wt.HANDLE, ctypes.POINTER(wt.FILETIME), ctypes.POINTER(wt.FILETIME),
    ctypes.POINTER(wt.FILETIME), ctypes.POINTER(wt.FILETIME)]
kernel32.GetCurrentProcess.restype = wt.HANDLE
kernel32.GlobalMemoryStatusEx.argtypes = [ctypes.c_void_p]
kernel32.CreateToolhelp32Snapshot.argtypes = [DWORD, DWORD]
kernel32.CreateToolhelp32Snapshot.restype = wt.HANDLE
kernel32.Process32FirstW.argtypes = [wt.HANDLE, ctypes.c_void_p]
kernel32.Process32NextW.argtypes = [wt.HANDLE, ctypes.c_void_p]
kernel32.GetProcessHandleCount.argtypes = [wt.HANDLE,
                                          ctypes.POINTER(DWORD)]
psapi.GetProcessMemoryInfo.argtypes = [wt.HANDLE, ctypes.c_void_p, DWORD]
dwmapi.DwmGetWindowAttribute.argtypes = [HWND, DWORD, ctypes.c_void_p, DWORD]

PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
PROCESS_VM_READ = 0x0010
TH32CS_SNAPPROCESS = 0x00000002
DWMWA_CLOAKED = 14
SRCCOPY = 0x00CC0020
PW_RENDERFULLCONTENT = 0x00000002
SW_RESTORE = 9
WM_CLOSE = 0x0010
WM_NULL = 0x0000
SMTO_ABORTIFHUNG = 0x0002
SM_XVIRTUALSCREEN, SM_YVIRTUALSCREEN = 76, 77
SM_CXVIRTUALSCREEN, SM_CYVIRTUALSCREEN = 78, 79


# ------------------------------------------------------------------- structs
class PROCESS_MEMORY_COUNTERS_EX(ctypes.Structure):
    _fields_ = [("cb", DWORD), ("PageFaultCount", DWORD),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
                ("PrivateUsage", ctypes.c_size_t)]


class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [("dwSize", DWORD), ("cntUsage", DWORD),
                ("th32ProcessID", DWORD),
                ("th32DefaultHeapID", ctypes.c_size_t),
                ("th32ModuleID", DWORD), ("cntThreads", DWORD),
                ("th32ParentProcessID", DWORD), ("pcPriClassBase", ctypes.c_long),
                ("dwFlags", DWORD), ("szExeFile", wt.WCHAR * 260)]


class UNICODE_STRING(ctypes.Structure):
    _fields_ = [("Length", wt.USHORT), ("MaximumLength", wt.USHORT),
                ("Buffer", ctypes.c_void_p)]


class MEMORYSTATUSEX(ctypes.Structure):
    _fields_ = [("dwLength", DWORD), ("dwMemoryLoad", DWORD),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wt.LONG), ("dy", wt.LONG), ("mouseData", DWORD),
                ("dwFlags", DWORD), ("time", DWORD),
                ("dwExtraInfo", ctypes.c_size_t)]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wt.WORD), ("wScan", wt.WORD), ("dwFlags", DWORD),
                ("time", DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [("uMsg", DWORD), ("wParamL", wt.WORD),
                ("wParamH", wt.WORD)]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT)]


class INPUT(ctypes.Structure):
    _anonymous_ = ("u",)
    _fields_ = [("type", DWORD), ("u", _INPUTUNION)]


user32.SendInput.argtypes = [wt.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
user32.SendInput.restype = wt.UINT
INPUT_MOUSE, INPUT_KEYBOARD = 0, 1
KEYEVENTF_KEYUP = 0x0002
MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP = 0x0002, 0x0004
MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP = 0x0008, 0x0010
MOUSEEVENTF_WHEEL = 0x0800


# ------------------------------------------------------------------ windows
@dataclass
class WindowInfo:
    hwnd: int
    pid: int
    title: str
    class_name: str
    rect: tuple[int, int, int, int]
    client_rect: tuple[int, int, int, int]
    client_origin: tuple[int, int]
    visible: bool
    minimized: bool
    cloaked: int
    responding: bool
    hung: bool
    foreground: bool
    dpi: int
    scale: float

    def as_dict(self) -> dict:
        return dict(self.__dict__)


def _window_text(hwnd: int) -> str:
    length = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(length + 2)
    user32.GetWindowTextW(hwnd, buf, length + 2)
    return buf.value


def _class_name(hwnd: int) -> str:
    buf = ctypes.create_unicode_buffer(512)
    user32.GetClassNameW(hwnd, buf, 512)
    return buf.value


def _window_pid(hwnd: int) -> int:
    pid = DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return int(pid.value)


def _rect(hwnd: int) -> tuple[int, int, int, int]:
    r = RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    return r.left, r.top, r.right, r.bottom


def _client_rect(hwnd: int) -> tuple[int, int, int, int]:
    r = RECT()
    user32.GetClientRect(hwnd, ctypes.byref(r))
    return r.left, r.top, r.right, r.bottom


def _client_origin(hwnd: int) -> tuple[int, int]:
    pt = wt.POINT(0, 0)
    user32.ClientToScreen(hwnd, ctypes.byref(pt))
    return pt.x, pt.y


def _cloaked(hwnd: int) -> int:
    value = DWORD(0)
    hr = dwmapi.DwmGetWindowAttribute(HWND(hwnd), DWMWA_CLOAKED,
                                     ctypes.byref(value), ctypes.sizeof(value))
    return int(value.value) if hr == 0 else -1


def _responding(hwnd: int, timeout_ms: int = 500) -> bool:
    result = ctypes.c_void_p(0)
    ok = user32.SendMessageTimeoutW(HWND(hwnd), WM_NULL, 0, 0,
                                    SMTO_ABORTIFHUNG, timeout_ms,
                                    ctypes.byref(result))
    return bool(ok)


def window_info(hwnd: int) -> WindowInfo:
    dpi = int(user32.GetDpiForWindow(HWND(hwnd)) or 96)
    return WindowInfo(
        hwnd=int(hwnd), pid=_window_pid(hwnd), title=_window_text(hwnd),
        class_name=_class_name(hwnd), rect=_rect(hwnd),
        client_rect=_client_rect(hwnd), client_origin=_client_origin(hwnd),
        visible=bool(user32.IsWindowVisible(HWND(hwnd))),
        minimized=bool(user32.IsIconic(HWND(hwnd))),
        cloaked=_cloaked(hwnd), responding=_responding(hwnd),
        hung=bool(user32.IsHungAppWindow(HWND(hwnd))),
        foreground=(user32.GetForegroundWindow() == hwnd), dpi=dpi,
        scale=dpi / 96.0)


def enum_windows() -> list[int]:
    found: list[int] = []
    proc = ctypes.WINFUNCTYPE(wt.BOOL, HWND, wt.LPARAM)

    def _cb(hwnd, _lparam):
        found.append(int(hwnd))
        return True

    user32.EnumWindows(proc(_cb), 0)
    return found


def find_windows(pid: int | None = None, title_contains: str | None = None,
                 visible_only: bool = False) -> list[WindowInfo]:
    out = []
    for hwnd in enum_windows():
        info = window_info(hwnd)
        if pid is not None and info.pid != pid:
            continue
        if title_contains and title_contains.lower() not in info.title.lower():
            continue
        if visible_only and not info.visible:
            continue
        out.append(info)
    return out


def bring_to_front(hwnd: int) -> bool:
    """Restore and foreground the window; returns the resulting state."""
    if user32.IsIconic(HWND(hwnd)):
        user32.ShowWindow(HWND(hwnd), SW_RESTORE)
    current = kernel32.GetCurrentThreadId()
    target = user32.GetWindowThreadProcessId(HWND(hwnd), None)
    fg = user32.GetForegroundWindow()
    fg_thread = user32.GetWindowThreadProcessId(HWND(fg), None) if fg else 0
    attached = []
    for tid in {target, fg_thread}:
        if tid and tid != current and user32.AttachThreadInput(
                DWORD(current), DWORD(tid), True):
            attached.append(tid)
    try:
        user32.BringWindowToTop(HWND(hwnd))
        user32.SetForegroundWindow(HWND(hwnd))
    finally:
        for tid in attached:
            user32.AttachThreadInput(DWORD(current), DWORD(tid), False)
    time.sleep(0.15)
    return user32.GetForegroundWindow() == hwnd


def post_close(hwnd: int) -> None:
    user32.PostMessageW(HWND(hwnd), WM_CLOSE, 0, 0)


# ------------------------------------------------------------------- process
@dataclass
class ProcessInfo:
    pid: int
    ppid: int
    path: str
    name: str
    session_id: int
    threads: int
    handles: int
    created_unix: float
    cpu_user_s: float
    cpu_kernel_s: float
    working_set_mb: float
    private_mb: float
    peak_working_set_mb: float
    cmdline: str
    alive: bool

    def as_dict(self) -> dict:
        return dict(self.__dict__)


def _snapshot_processes() -> dict[int, PROCESSENTRY32W]:
    snap = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    out: dict[int, PROCESSENTRY32W] = {}
    if snap in (None, wt.HANDLE(-1).value, -1):
        return out
    entry = PROCESSENTRY32W()
    entry.dwSize = ctypes.sizeof(PROCESSENTRY32W)
    ok = kernel32.Process32FirstW(snap, ctypes.byref(entry))
    while ok:
        copy = PROCESSENTRY32W()
        ctypes.memmove(ctypes.byref(copy), ctypes.byref(entry),
                       ctypes.sizeof(entry))
        out[int(entry.th32ProcessID)] = copy
        ok = kernel32.Process32NextW(snap, ctypes.byref(entry))
    kernel32.CloseHandle(snap)
    return out


def _filetime_to_unix(ft: wt.FILETIME) -> float:
    value = (ft.dwHighDateTime << 32) | ft.dwLowDateTime
    return value / 1e7 - 11644473600.0


def _filetime_seconds(ft: wt.FILETIME) -> float:
    return ((ft.dwHighDateTime << 32) | ft.dwLowDateTime) / 1e7


def _cmdline(handle) -> str:
    try:
        length = wt.ULONG(0)
        ntdll.NtQueryInformationProcess(handle, 60, None, 0,
                                        ctypes.byref(length))
        if not length.value:
            return ""
        buf = ctypes.create_string_buffer(length.value)
        ntdll.NtQueryInformationProcess(handle, 60, buf, length.value,
                                        ctypes.byref(length))
        us = ctypes.cast(buf, ctypes.POINTER(UNICODE_STRING)).contents
        if not us.Buffer or not us.Length:
            return ""
        return ctypes.wstring_at(us.Buffer, us.Length // 2)
    except Exception:
        return ""


def process_info(pid: int) -> ProcessInfo | None:
    snap = _snapshot_processes()
    entry = snap.get(pid)
    handle = kernel32.OpenProcess(
        PROCESS_QUERY_LIMITED_INFORMATION | PROCESS_VM_READ, False, pid)
    if not handle:
        return None
    try:
        size = DWORD(32768)
        path_buf = ctypes.create_unicode_buffer(size.value)
        kernel32.QueryFullProcessImageNameW(handle, 0, path_buf,
                                            ctypes.byref(size))
        path = path_buf.value
        created, exited, kernel, user = (wt.FILETIME(), wt.FILETIME(),
                                         wt.FILETIME(), wt.FILETIME())
        kernel32.GetProcessTimes(handle, ctypes.byref(created),
                                 ctypes.byref(exited), ctypes.byref(kernel),
                                 ctypes.byref(user))
        counters = PROCESS_MEMORY_COUNTERS_EX()
        counters.cb = ctypes.sizeof(counters)
        psapi.GetProcessMemoryInfo(handle, ctypes.byref(counters),
                                   ctypes.sizeof(counters))
        handles = DWORD(0)
        kernel32.GetProcessHandleCount(handle, ctypes.byref(handles))
        session = DWORD(0)
        kernel32.ProcessIdToSessionId(DWORD(pid), ctypes.byref(session))
        return ProcessInfo(
            pid=pid,
            ppid=int(entry.th32ParentProcessID) if entry else 0,
            path=path, name=os.path.basename(path),
            session_id=int(session.value),
            threads=int(entry.cntThreads) if entry else 0,
            handles=int(handles.value),
            created_unix=_filetime_to_unix(created),
            cpu_user_s=_filetime_seconds(user),
            cpu_kernel_s=_filetime_seconds(kernel),
            working_set_mb=round(counters.WorkingSetSize / 1048576, 1),
            private_mb=round(counters.PrivateUsage / 1048576, 1),
            peak_working_set_mb=round(counters.PeakWorkingSetSize / 1048576, 1),
            cmdline=_cmdline(handle), alive=True)
    finally:
        kernel32.CloseHandle(handle)


def process_table() -> list[dict]:
    """Snapshot of all processes: pid, ppid, name (no command lines)."""
    rows = []
    for pid, entry in _snapshot_processes().items():
        rows.append({"pid": int(pid),
                     "ppid": int(entry.th32ParentProcessID),
                     "name": entry.szExeFile,
                     "threads": int(entry.cntThreads)})
    return sorted(rows, key=lambda r: r["pid"])


def process_tree(pid: int) -> list[dict]:
    table = process_table()
    out, frontier = [], {pid}
    while frontier:
        nxt = set()
        for row in table:
            if row["ppid"] in frontier and row["pid"] not in {r["pid"] for r in out}:
                out.append(row)
                nxt.add(row["pid"])
        frontier = nxt
    return out


def process_alive(pid: int) -> bool:
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return False
    try:
        code = DWORD(0)
        if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
            return False
        return code.value == 259  # STILL_ACTIVE
    finally:
        kernel32.CloseHandle(handle)


kernel32.GetExitCodeProcess.argtypes = [wt.HANDLE, ctypes.POINTER(DWORD)]


def session_info() -> dict:
    pid = os.getpid()
    session = DWORD(0)
    kernel32.ProcessIdToSessionId(DWORD(pid), ctypes.byref(session))
    active = kernel32.WTSGetActiveConsoleSessionId()
    return {"process_session": int(session.value),
            "active_console_session": int(active),
            "interactive_desktop": int(session.value) == int(active)}


kernel32.WTSGetActiveConsoleSessionId.restype = DWORD
kernel32.ProcessIdToSessionId.argtypes = [DWORD, ctypes.POINTER(DWORD)]


def file_sha256(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def file_version(path: str) -> dict:
    """Product/file version from the PE version resource."""
    size = version_dll.GetFileVersionInfoSizeW(path, None)
    if not size:
        return {}
    data = ctypes.create_string_buffer(size)
    if not version_dll.GetFileVersionInfoW(path, 0, size, data):
        return {}
    ptr = ctypes.c_void_p()
    length = wt.UINT()
    if not version_dll.VerQueryValueW(data, "\\", ctypes.byref(ptr),
                                     ctypes.byref(length)):
        return {}
    fixed = ctypes.cast(ptr, ctypes.POINTER(DWORD * 13)).contents
    ms, ls = fixed[2], fixed[3]
    info = {"file_version": f"{ms >> 16}.{ms & 0xFFFF}.{ls >> 16}.{ls & 0xFFFF}"}
    for key, value in (("ProductName", "product_name"),
                       ("FileDescription", "description"),
                       ("CompanyName", "company")):
        sub = f"\\StringFileInfo\\{fixed[0] & 0xFFFF:04x}{fixed[1] & 0xFFFF:04x}\\{key}"
        buf = ctypes.c_wchar_p()
        if version_dll.VerQueryValueW(data, sub, ctypes.byref(ptr),
                                      ctypes.byref(length)) and length.value:
            raw = ctypes.string_at(ptr, length.value * 2)
            text = raw.decode("utf-16-le", "replace").rstrip("\x00")
            info[value] = text
    return info


version_dll.GetFileVersionInfoSizeW.argtypes = [wt.LPCWSTR,
                                                ctypes.POINTER(DWORD)]
version_dll.GetFileVersionInfoSizeW.restype = DWORD
version_dll.GetFileVersionInfoW.argtypes = [wt.LPCWSTR, DWORD, DWORD,
                                            ctypes.c_void_p]
version_dll.VerQueryValueW.argtypes = [ctypes.c_void_p, wt.LPCWSTR,
                                       ctypes.POINTER(ctypes.c_void_p),
                                       ctypes.POINTER(wt.UINT)]


# ------------------------------------------------------------------- capture
def _dib_to_image(mem_dc, bitmap, width: int, height: int) -> Image.Image:
    class BIH(ctypes.Structure):
        _fields_ = [("biSize", ctypes.c_uint32), ("biWidth", ctypes.c_int32),
                    ("biHeight", ctypes.c_int32), ("biPlanes", ctypes.c_uint16),
                    ("biBitCount", ctypes.c_uint16),
                    ("biCompression", ctypes.c_uint32),
                    ("biSizeImage", ctypes.c_uint32),
                    ("biXPelsPerMeter", ctypes.c_int32),
                    ("biYPelsPerMeter", ctypes.c_int32),
                    ("biClrUsed", ctypes.c_uint32),
                    ("biClrImportant", ctypes.c_uint32)]

    class BI(ctypes.Structure):
        _fields_ = [("bmiHeader", BIH), ("bmiColors", ctypes.c_uint32 * 3)]

    info = BI()
    info.bmiHeader.biSize = ctypes.sizeof(BIH)
    info.bmiHeader.biWidth = width
    info.bmiHeader.biHeight = -height
    info.bmiHeader.biPlanes = 1
    info.bmiHeader.biBitCount = 32
    info.bmiHeader.biCompression = 0
    buf = ctypes.create_string_buffer(width * height * 4)
    gdi32.GetDIBits(mem_dc, bitmap, 0, height, buf, ctypes.byref(info), 0)
    return Image.frombuffer("RGBA", (width, height), buf, "raw", "BGRA",
                           0, 1).convert("RGB")


def _capture_bitmap(width: int, height: int, painter) -> Image.Image | None:
    if width <= 0 or height <= 0:
        return None
    screen = user32.GetDC(None)
    if not screen:
        return None
    mem = gdi32.CreateCompatibleDC(screen)
    bmp = gdi32.CreateCompatibleBitmap(screen, width, height)
    old = gdi32.SelectObject(mem, bmp)
    try:
        if not painter(screen, mem):
            return None
        return _dib_to_image(mem, bmp, width, height)
    finally:
        gdi32.SelectObject(mem, old)
        gdi32.DeleteObject(bmp)
        gdi32.DeleteDC(mem)
        user32.ReleaseDC(None, screen)


def capture_desktop(rect: tuple[int, int, int, int]) -> Image.Image | None:
    """REAL_DESKTOP_CAPTURE: BitBlt from the screen DC (what the user sees)."""
    left, top, right, bottom = rect
    width, height = right - left, bottom - top
    screen_w = user32.GetSystemMetrics(SM_CXVIRTUALSCREEN)
    screen_h = user32.GetSystemMetrics(SM_CYVIRTUALSCREEN)
    origin_x = user32.GetSystemMetrics(SM_XVIRTUALSCREEN)
    origin_y = user32.GetSystemMetrics(SM_YVIRTUALSCREEN)
    if left < origin_x or top < origin_y or right > origin_x + screen_w \
            or bottom > origin_y + screen_h:
        # clamp to the virtual desktop; the caller sees a smaller image
        left = max(left, origin_x)
        top = max(top, origin_y)
        right = min(right, origin_x + screen_w)
        bottom = min(bottom, origin_y + screen_h)
        width, height = right - left, bottom - top

    def painter(screen, mem):
        return bool(gdi32.BitBlt(mem, 0, 0, width, height, screen, left, top,
                                 SRCCOPY))

    return _capture_bitmap(width, height, painter)


def capture_window_forced(hwnd: int, full_content: bool = True
                          ) -> Image.Image | None:
    """FORCED_WINDOW_CAPTURE: PrintWindow - may force a repaint. Diagnostics only."""
    left, top, right, bottom = _rect(hwnd)
    width, height = right - left, bottom - top
    flags = PW_RENDERFULLCONTENT if full_content else 0

    def painter(_screen, mem):
        return bool(user32.PrintWindow(HWND(hwnd), mem, flags))

    return _capture_bitmap(width, height, painter)


def image_hash(image: Image.Image | None) -> str:
    if image is None:
        return ""
    return hashlib.sha256(image.tobytes()).hexdigest()[:16]


def image_stats(image: Image.Image | None) -> dict:
    if image is None:
        return {}
    gray = image.convert("L")
    hist = gray.histogram()
    total = sum(hist) or 1
    mean = sum(i * n for i, n in enumerate(hist)) / total
    extrema = image.getextrema()
    return {"size": list(image.size), "mean_luma": round(mean, 2),
            "extrema": [list(e) for e in extrema]}


def image_diff(a: Image.Image | None, b: Image.Image | None) -> dict:
    """Mean absolute difference and share of changed pixels (> 8 levels)."""
    if a is None or b is None:
        return {"mean_abs_diff": None, "changed_ratio": None}
    if a.size != b.size:
        b = b.resize(a.size)
    diff = ImageChops.difference(a.convert("RGB"), b.convert("RGB"))
    hist = diff.convert("L").histogram()
    total = sum(hist) or 1
    mean = sum(i * n for i, n in enumerate(hist)) / total
    changed = sum(n for i, n in enumerate(hist) if i > 8) / total
    return {"mean_abs_diff": round(mean, 4),
            "changed_ratio": round(changed, 5)}


def save_image(image: Image.Image | None, path: str) -> bool:
    if image is None:
        return False
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    image.save(path)
    return True


# --------------------------------------------------------------------- input
def _send_inputs(inputs: list[INPUT]) -> int:
    array = (INPUT * len(inputs))(*inputs)
    return int(user32.SendInput(len(inputs), array, ctypes.sizeof(INPUT)))


def _mouse_input(flags: int, data: int = 0) -> INPUT:
    item = INPUT(type=INPUT_MOUSE)
    item.mi = MOUSEINPUT(0, 0, data, flags, 0, 0)
    return item


def _key_input(vk: int, up: bool = False) -> INPUT:
    item = INPUT(type=INPUT_KEYBOARD)
    item.ki = KEYBDINPUT(vk, 0, KEYEVENTF_KEYUP if up else 0, 0, 0)
    return item


def move_cursor(x: int, y: int) -> bool:
    return bool(user32.SetCursorPos(x, y))


def cursor_pos() -> tuple[int, int]:
    pt = wt.POINT()
    user32.GetCursorPos(ctypes.byref(pt))
    return pt.x, pt.y


def click_at(x: int, y: int, button: str = "left", double: bool = False
             ) -> dict:
    """Real mouse click through SendInput; returns where the cursor landed."""
    move_cursor(x, y)
    time.sleep(0.05)
    pos = cursor_pos()
    down, up = ((MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP) if button == "left"
                else (MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP))
    sequence = [down, up] * (2 if double else 1)
    sent = _send_inputs([_mouse_input(flag) for flag in sequence])
    return {"requested": [x, y], "cursor": list(pos), "button": button,
            "double": double, "inputs_sent": sent}


def hover_at(x: int, y: int) -> dict:
    move_cursor(x, y)
    time.sleep(0.05)
    return {"requested": [x, y], "cursor": list(cursor_pos())}


def key_press(vk: int, modifiers: tuple[int, ...] = ()) -> int:
    """Press a key with modifiers (e.g. VK_TAB, (VK_CONTROL,))."""
    inputs = []
    for mod in modifiers:
        inputs.append(_key_input(mod))
    inputs.append(_key_input(vk))
    inputs.append(_key_input(vk, up=True))
    for mod in reversed(modifiers):
        inputs.append(_key_input(mod, up=True))
    return _send_inputs(inputs)


VK = {"tab": 0x09, "enter": 0x0D, "space": 0x20, "escape": 0x1B,
      "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28,
      "f4": 0x73, "control": 0x11, "shift": 0x10, "alt": 0x12}


# -------------------------------------------------------------------- system
def memory_status() -> dict:
    status = MEMORYSTATUSEX()
    status.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
    kernel32.GlobalMemoryStatusEx(ctypes.byref(status))
    return {"total_mb": round(status.ullTotalPhys / 1048576),
            "available_mb": round(status.ullAvailPhys / 1048576),
            "used_percent": int(status.dwMemoryLoad)}


def os_info() -> dict:
    version = sys.getwindowsversion()
    return {"platform": "Windows",
            "release": f"{version.major}.{version.minor}",
            "build": int(version.build),
            "service_pack": version.service_pack,
            "architecture": os.environ.get("PROCESSOR_ARCHITECTURE", ""),
            "python": sys.version.split()[0],
            "machine": os.environ.get("COMPUTERNAME", "")}


def nvidia_smi() -> dict:
    """GPU/VRAM from nvidia-smi (the reliable source; never loads torch)."""
    import shutil
    exe = shutil.which("nvidia-smi")
    if not exe:
        return {"available": False, "reason": "nvidia-smi not found on PATH"}
    try:
        out = subprocess.run(
            [exe, "--query-gpu=name,driver_version,memory.total,memory.used,"
             "utilization.gpu,temperature.gpu",
             "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=8, encoding="utf-8",
            errors="replace")
    except Exception as exc:  # noqa: BLE001
        return {"available": False, "reason": f"{type(exc).__name__}: {exc}"}
    lines = [line.strip() for line in (out.stdout or "").splitlines() if line.strip()]
    if out.returncode != 0 or not lines:
        return {"available": False,
                "reason": (out.stderr or "nvidia-smi returned no data").strip()[:300]}
    gpus = []
    for line in lines:
        parts = [p.strip() for p in line.split(",")]
        if len(parts) >= 6:
            gpus.append({"name": parts[0], "driver": parts[1],
                         "vram_total_mb": float(parts[2]),
                         "vram_used_mb": float(parts[3]),
                         "gpu_util_percent": float(parts[4]),
                         "temperature_c": float(parts[5])})
    return {"available": True, "gpus": gpus}


def uia_dump(hwnd: int, timeout: float = 20.0) -> dict:
    """Read-only UI Automation tree via the .NET UIAutomationClient (PowerShell).

    Returns ``{"ok": bool, "elements": [...]}``.  Never sends input and never
    modifies the window; UIA is used for element identification only.
    """
    script = (
        "Add-Type -AssemblyName UIAutomationClient;"
        "Add-Type -AssemblyName UIAutomationTypes;"
        f"$h=[IntPtr]{int(hwnd)};"
        "$el=[System.Windows.Automation.AutomationElement]::FromHandle($h);"
        "if ($el -eq $null) { Write-Output '{\"ok\":false}'; exit 1 };"
        "$cond=[System.Windows.Automation.Condition]::TrueCondition;"
        "$kids=$el.FindAll([System.Windows.Automation.TreeScope]::Descendants,$cond);"
        "$rows=@();"
        "foreach ($k in $kids) { $c=$k.Current;"
        " $r=$c.BoundingRectangle;"
        " $rows += [pscustomobject]@{name=$c.Name;"
        " control_type=$c.ControlType.ProgrammaticName;"
        " class=$c.ClassName; automation_id=$c.AutomationId;"
        " enabled=$c.IsEnabled;"
        " rect=@([int]$r.X,[int]$r.Y,[int]$r.Width,[int]$r.Height) } };"
        "ConvertTo-Json -Compress -Depth 4 -InputObject @{ok=$true;elements=$rows}"
    )
    try:
        out = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
            capture_output=True, text=True, timeout=timeout, encoding="utf-8",
            errors="replace")
        import json
        text = (out.stdout or "").strip()
        if not text:
            return {"ok": False, "error": (out.stderr or "no output")[:500]}
        return json.loads(text)
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}


def sanitize_name(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", name)[:80] or "item"
