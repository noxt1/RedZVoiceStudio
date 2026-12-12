"""Короткие звуки интерфейса Auraloom.

Маршрут: только обычный выход для наушников/колонок. VB-CABLE,
Voicemeeter и прочие виртуальные кабели исключаются по имени устройства,
поэтому звук UI не попадает ни в игру, ни в переведённый поток.

QtMultimedia в поставке нет (см. tools/qt_modules.py), поэтому звук идёт
через тот же стек, что и остальное аудио приложения: sounddevice
(PortAudio). Тоны синтезируются в памяти, запись в устройство выполняется
в фоновом потоке — GUI-поток не блокируется.
"""

from __future__ import annotations

import threading

from PySide6.QtCore import QObject, Property, Signal, Slot

# Подстроки имён виртуальных устройств: туда звук интерфейса не идёт никогда.
VIRTUAL_MARKERS = (
    "cable", "vb-audio", "vb audio", "voicemeeter", "virtual",
    "виртуальн", "кабель",
)

# Нота: (частота Гц, начало с, длительность с, амплитуда).
# Короткие мягкие колокольчики: тише и короче, чем речевые сигналы.
SOUND_SPECS: dict[str, list[tuple[float, float, float, float]]] = {
    "launch":        [(196.00, 0.00, 0.50, 0.45), (293.66, 0.06, 0.55, 0.32)],
    "engineReady":   [(523.25, 0.00, 0.35, 0.42), (659.25, 0.08, 0.35, 0.36),
                      (783.99, 0.16, 0.50, 0.30)],
    "recordStart":   [(440.00, 0.00, 0.09, 0.32), (660.00, 0.05, 0.12, 0.28)],
    "recordEnd":     [(660.00, 0.00, 0.09, 0.28), (440.00, 0.05, 0.14, 0.24)],
    "synthStart":    [(392.00, 0.00, 0.12, 0.24), (523.25, 0.06, 0.18, 0.24)],
    "synthEnd":      [(523.25, 0.00, 0.14, 0.28), (659.25, 0.07, 0.20, 0.24)],
    "modelInstalled": [(587.33, 0.00, 0.18, 0.32), (880.00, 0.09, 0.30, 0.28)],
    "engineSwitch":  [(329.63, 0.00, 0.10, 0.24), (493.88, 0.08, 0.16, 0.24)],
    "warning":       [(349.23, 0.00, 0.16, 0.28), (293.66, 0.10, 0.20, 0.24)],
    "error":         [(246.94, 0.00, 0.20, 0.32), (196.00, 0.12, 0.30, 0.28)],
    "tick":          [(880.00, 0.00, 0.05, 0.12)],
}


def is_virtual_device(name: str) -> bool:
    """Виртуальный кабель/микшер? По имени, без обращения к железу."""
    low = " ".join(str(name or "").lower().split())
    return any(marker in low for marker in VIRTUAL_MARKERS)


def pick_output_device(devices, hostapis, default_out=None,
                       blocked=()) -> int | None:
    """Обычный выход для звуков UI (или None, если все устройства виртуальные).

    devices/hostapis — как у sounddevice.query_devices()/query_hostapis().
    Виртуальные кабели и явно заблокированные индексы не выбираются;
    системное устройство по умолчанию в приоритете, если оно подходит.
    WDM-KS пропускается: он эксклюзивный и может быть занят игрой.
    """
    blocked_set = set()
    for item in blocked or ():
        try:
            if int(item) >= 0:
                blocked_set.add(int(item))
        except (TypeError, ValueError):
            continue

    def api_name(dev) -> str:
        try:
            return str(hostapis[int(dev["hostapi"])]["name"]).lower()
        except Exception:  # noqa: BLE001
            return ""

    candidates: list[tuple[int, int]] = []
    default_ok = False
    for idx, dev in enumerate(devices):
        try:
            if int(dev.get("max_output_channels", 0)) <= 0:
                continue
        except (TypeError, ValueError):
            continue
        if idx in blocked_set:
            continue
        if is_virtual_device(str(dev.get("name", ""))):
            continue
        api = api_name(dev)
        if "wdm-ks" in api:
            continue
        score = (0 if "wasapi" in api else
                 1 if "directsound" in api else
                 2 if "mme" in api else 3)
        candidates.append((score, idx))
        if default_out is not None and idx == int(default_out):
            default_ok = True
    if default_ok:
        return int(default_out)
    if not candidates:
        return None
    candidates.sort()
    return candidates[0][1]


def synth_sound(kind: str, rate: int = 48000, volume: float = 1.0) -> "object":
    """Синтезировать короткий тон в float32 PCM (моно).

    Огибающая: быстрая атака и экспоненциальный спад — без щелчков.
    Громкость нормируется, поэтому разные сигналы не отличаются в разы.
    """
    import numpy as np

    notes = SOUND_SPECS.get(kind) or SOUND_SPECS["tick"]
    rate = max(8000, int(rate or 48000))
    total = max(start + dur for _f, start, dur, _a in notes) + 0.03
    count = max(1, int(rate * total))
    buf = np.zeros(count, dtype=np.float32)
    for freq, start, dur, amp in notes:
        i0 = int(start * rate)
        i1 = min(count, i0 + int(dur * rate))
        if i1 <= i0:
            continue
        tt = np.arange(i1 - i0, dtype=np.float64) / rate
        env = np.minimum(1.0, tt / 0.008) * np.exp(-tt / max(0.02, dur * 0.55))
        wave = np.sin(2.0 * np.pi * freq * tt) * env * amp
        # мягкая вторая гармоника: «стеклянный» тембр без резкости
        wave += 0.18 * np.sin(4.0 * np.pi * freq * tt) * env * amp
        buf[i0:i1] += wave.astype(np.float32)
    peak = float(np.max(np.abs(buf))) if count else 0.0
    if peak > 0.0001:
        buf *= (0.9 * max(0.0, min(1.0, float(volume))) / peak)
    return buf


class UiSound(QObject):
    """Звуки интерфейса: настройки берутся из AppState, вывод — desktop."""

    deviceChanged = Signal()
    lastPlayedChanged = Signal()

    def __init__(self, state=None, parent=None) -> None:
        super().__init__(parent)
        self._state = state
        self._device: int | None = None
        self._device_name = ""
        self._rate = 48000
        self._last = ""
        self._error = ""
        self._lock = threading.Lock()
        self._active = False
        # Устройства перечисляются лениво: старт окна не должен ждать
        # инициализацию PortAudio. refreshDevices вызовут из main.py после
        # показа окна (или play() при первом звуке).

    # ------------------------------------------------------------------
    # Свойства для QML
    # ------------------------------------------------------------------
    @Property(str, notify=deviceChanged)
    def deviceName(self) -> str:
        """Куда реально пойдут звуки (обычный выход, не кабель)."""
        return self._device_name

    @Property(bool, notify=deviceChanged)
    def available(self) -> bool:
        return self._device is not None

    @Property(str, notify=lastPlayedChanged)
    def lastPlayed(self) -> str:
        return self._last

    @Property(str, notify=deviceChanged)
    def lastError(self) -> str:
        return self._error

    # ------------------------------------------------------------------
    # Устройства
    # ------------------------------------------------------------------
    @Slot()
    def refreshDevices(self) -> None:
        """Перечитать выходные устройства и выбрать обычный выход."""
        self._error = ""
        try:
            import sounddevice as sd
            devices = list(sd.query_devices())
            hostapis = list(sd.query_hostapis())
            try:
                default_out = sd.default.device[1]
            except Exception:  # noqa: BLE001
                default_out = None
            idx = pick_output_device(devices, hostapis, default_out)
            if idx is None:
                self._device = None
                self._device_name = "нет обычного выхода (только виртуальные)"
            else:
                info = devices[idx]
                self._device = int(idx)
                self._device_name = str(info.get("name", "выход"))
                try:
                    self._rate = int(round(float(
                        info.get("default_samplerate") or 48000)))
                except (TypeError, ValueError):
                    self._rate = 48000
                self._rate = max(8000, min(192000, self._rate))
        except Exception as exc:  # noqa: BLE001 — звук не должен ронять UI
            self._device = None
            self._device_name = ""
            self._error = f"{type(exc).__name__}: {exc}"
        self.deviceChanged.emit()

    # ------------------------------------------------------------------
    # Воспроизведение
    # ------------------------------------------------------------------
    @Slot(str)
    def play(self, kind: str) -> None:
        """Проиграть короткий звук; повтор поверх себя не наслаивается."""
        kind = str(kind or "").strip()
        if kind not in SOUND_SPECS:
            return
        volume = 70
        if self._state is not None:
            try:
                if not bool(self._state.uiSoundActive):
                    return
                volume = int(self._state.uiSoundVolume)
            except Exception:  # noqa: BLE001
                volume = 70
        if self._device is None:
            self.refreshDevices()
        if self._device is None:
            return
        with self._lock:
            if self._active:
                return
            self._active = True
        self._last = kind
        self.lastPlayedChanged.emit()
        threading.Thread(
            target=self._worker,
            args=(kind, volume, self._device, self._rate),
            name="ui-sound", daemon=True).start()

    def _worker(self, kind: str, volume: int, device: int, rate: int) -> None:
        try:
            import sounddevice as sd
            pcm = synth_sound(kind, rate, volume / 100.0)
            with sd.OutputStream(samplerate=rate, channels=1,
                                 dtype="float32", device=device) as stream:
                stream.write(pcm)
        except Exception as exc:  # noqa: BLE001
            with self._lock:
                self._error = f"{type(exc).__name__}: {exc}"
        finally:
            with self._lock:
                self._active = False
