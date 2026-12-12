"""Реальная телеметрия Windows для страницы диагностики: CPU и RAM.

Без внешних зависимостей (psutil нет): ctypes вызывает GetSystemTimes и
GlobalMemoryStatusEx. Значения только фактические; если Windows их не
отдала, остаётся 0 и UI честно пишет «нет данных». VRAM берётся из
AppState (nvidia-smi), задержки и очередь — из метрик движка.
"""

from __future__ import annotations

import ctypes

from PySide6.QtCore import QObject, Property, QTimer, Signal, Slot


class _FILETIME(ctypes.Structure):
    _fields_ = [("dwLowDateTime", ctypes.c_uint32),
                ("dwHighDateTime", ctypes.c_uint32)]


class _MEMORYSTATUSEX(ctypes.Structure):
    _fields_ = [
        ("dwLength", ctypes.c_ulong),
        ("dwMemoryLoad", ctypes.c_ulong),
        ("ullTotalPhys", ctypes.c_ulonglong),
        ("ullAvailPhys", ctypes.c_ulonglong),
        ("ullTotalPageFile", ctypes.c_ulonglong),
        ("ullAvailPageFile", ctypes.c_ulonglong),
        ("ullTotalVirtual", ctypes.c_ulonglong),
        ("ullAvailVirtual", ctypes.c_ulonglong),
        ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
    ]


def _ft_to_int(ft: _FILETIME) -> int:
    return (int(ft.dwHighDateTime) << 32) | int(ft.dwLowDateTime)


class SystemStats(QObject):
    """CPU/RAM раз в 2 секунды; истории хранит QML (без лишней памяти тут)."""

    sampleChanged = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._cpu = 0.0
        self._ram_used = 0
        self._ram_total = 0
        self._last_idle = 0
        self._last_total = 0
        self._kernel32 = None
        try:
            self._kernel32 = ctypes.windll.kernel32
        except Exception:  # noqa: BLE001 — не Windows
            self._kernel32 = None
        self._timer = QTimer(self)
        self._timer.setInterval(2000)
        self._timer.timeout.connect(self.refresh)
        self._timer.start()
        self.refresh()

    def _cpu_percent(self) -> float:
        if self._kernel32 is None:
            return 0.0
        idle = _FILETIME()
        kernel = _FILETIME()
        user = _FILETIME()
        if not self._kernel32.GetSystemTimes(ctypes.byref(idle),
                                            ctypes.byref(kernel),
                                            ctypes.byref(user)):
            return 0.0
        idle_v = _ft_to_int(idle)
        total_v = _ft_to_int(kernel) + _ft_to_int(user)
        d_idle = idle_v - self._last_idle
        d_total = total_v - self._last_total
        self._last_idle = idle_v
        self._last_total = total_v
        if d_total <= 0:
            return 0.0
        busy = max(0, d_total - d_idle)
        return max(0.0, min(100.0, busy * 100.0 / d_total))

    def _memory(self) -> tuple[int, int]:
        if self._kernel32 is None:
            return 0, 0
        stat = _MEMORYSTATUSEX()
        stat.dwLength = ctypes.sizeof(_MEMORYSTATUSEX)
        if not self._kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):
            return 0, 0
        total_mb = int(stat.ullTotalPhys // (1024 * 1024))
        used_mb = int((stat.ullTotalPhys - stat.ullAvailPhys) // (1024 * 1024))
        return used_mb, total_mb

    @Slot()
    def refresh(self) -> None:
        self._cpu = self._cpu_percent()
        self._ram_used, self._ram_total = self._memory()
        self.sampleChanged.emit()

    @Property(float, notify=sampleChanged)
    def cpuPercent(self) -> float:
        return self._cpu

    @Property(int, notify=sampleChanged)
    def ramUsedMb(self) -> int:
        return self._ram_used

    @Property(int, notify=sampleChanged)
    def ramTotalMb(self) -> int:
        return self._ram_total
