"""Общее состояние Qt-интерфейса.

Класс `AppState` — единственный источник правды для QML. Он НЕ содержит
Tkinter и не создаёт виджетов: только данные и вызовы существующих
модулей (studio_paths, studio_core, mic_bridge, hotkeys, cable).

Живой перевод берётся из `live_engine.py` (headless-обёртка над
LiveTranslator/MicBridge), озвучка и запись — из studio_core.
"""

from __future__ import annotations

import json
import os
import threading
import time

from PySide6.QtCore import QObject, Signal, Property, Slot, QTimer, QUrl
from PySide6.QtGui import QDesktopServices

import branding
import reports  # noqa: F401  (совместимость старых вызовов)
import diagnostics as app_diag
import studio_paths as sp
import studio_core as core
import audiodev
import hotkeys as hk
import cable as cable_mod
import licensing as lic

# Цвета статуса движка
STATE_STOPPED = "STOPPED"
STATE_LOADING = "LOADING"
STATE_READY = "READY"
STATE_ERROR = "ERROR"


def recommend_motion_mode() -> str:
    """Режим анимаций «авто» по возможностям машины: full/balanced/reduced.

    Слабые машины (мало ядер или памяти) получают более короткие и простые
    анимации автоматически, чтобы интерфейс не отнимал кадры у моделей.
    Это эвристика по железу, а не замер FPS: значение честно помечается
    как автоматическое в настройках.
    """
    cores = os.cpu_count() or 4
    ram_gb = 0.0
    try:
        import ctypes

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

        stat = _MEMORYSTATUSEX()
        stat.dwLength = ctypes.sizeof(_MEMORYSTATUSEX)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):
            ram_gb = stat.ullTotalPhys / (1024.0 ** 3)
    except Exception:  # noqa: BLE001 — не Windows/нет ctypes: считаем по ядрам
        ram_gb = 0.0
    if cores <= 4 or (ram_gb and ram_gb < 8.5):
        return "reduced"
    if cores < 8 or (ram_gb and ram_gb < 15.5):
        return "balanced"
    return "full"


class AppState(QObject):
    """Состояние приложения для QML."""

    # ---- сигналы: данные изменились ----
    engineStateChanged = Signal()             # STOPPED/LOADING/READY/ERROR
    engineErrorChanged = Signal()
    bridgeStateChanged = Signal(bool)         # запущен ли мост
    devicesChanged = Signal()                 # список устройств обновлён
    hotkeysChanged = Signal(bool)             # включены ли хоткеи фраз
    hotkeyComboChanged = Signal()            # изменилась комбинация клавиш
    phraseBankChanged = Signal()              # банк фраз изменён
    recordsChanged = Signal()                 # записи образцов изменены
    statusMessage = Signal(str, str)          # (текст, тип: ok/warn/err/info)
    busyChanged = Signal(bool)
    nameChanged = Signal()
    bankLangChanged = Signal()
    livelinessChanged = Signal()
    userNameChanged = Signal()
    vramChanged = Signal()                    # VRAM/имя GPU обновились
    settingsChanged = Signal()                # пользовательские настройки UI
    profilesChanged = Signal()                # профили голоса / активный профиль
    phrasesChanged = Signal()                 # свои фразы добавлены/удалены
    reportChanged = Signal()                  # отчёт для поддержки собран
    # Результат сборки из рабочего потока: (путь, ошибка). Сигнал, а не
    # прямая запись свойств — QML-свойства обновляются только в GUI-потоке.
    reportDone = Signal(str, str)
    componentStatusChanged = Signal()
    componentLogChanged = Signal()
    componentRunningChanged = Signal()
    componentSummaryChanged = Signal()
    micLevelChanged = Signal()                # уровень микрофона в мастере
    # Оформление движения и звуков интерфейса (см. Motion.qml / ui_sound.py)
    motionSettingsChanged = Signal()
    soundSettingsChanged = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        # Редакция должна доехать до дочернего engine/python.exe: маркер
        # сборки видит только frozen GUI, а движок определяет редакцию сам.
        lic.export_edition_env()
        self._engine_state = STATE_STOPPED
        self._engine_error = ""
        self._bridge_on = False
        self._hotkeys_on = False
        self._hotkeys_error = ""
        self._busy = False
        # отчёт для поддержки: путь к последнему zip и статус
        self._report_path = ""
        self._report_status = ""
        self._report_summary = ""
        self._include_device_names = False
        self.reportDone.connect(self._apply_report_result)

        # --- Component Lifecycle (MT.Marian) ---
        self._component_running = False
        self._component_status = ""
        self._component_log: list[str] = []
        self._component_report_path = ""
        self._component_summary = ""
        try:
            self._refresh_component_summary()
        except Exception:
            self._component_summary = ""

        # --- GPU / VRAM (карточка на главной) ---
        self._vram_used = 0
        self._vram_total = 0
        self._gpu_name = ""

        # --- данные пользователя ---
        self._name = "Cyril"
        self._lang = "ru"            # язык подсказок записи (ru/es)
        self._bank_lang = "es"       # язык банка фраз (es/en/ow/it)
        self._liveliness = 2         # живость интонации 0..3

        # --- устройства ---
        self._in_device: int | None = None
        self._out_device: int | None = None
        self._in_list: list[tuple[int, str]] = []
        self._out_list: list[tuple[int, str]] = []

        # --- уровнемер мастера настройки ---
        # Один InputStream на время шага: поток PortAudio пишет пик, а UI
        # читает его по таймеру. Открывать устройство по кругу из фонового
        # потока нельзя: PortAudio не терпит параллельного Pa_Initialize и
        # вместе с UI замирал (воспроизведено на offscreen-прогоне).
        self._mic_level = 0.0
        self._mic_peak = 0.0
        self._mic_stream = None
        self._mic_timer = QTimer(self)
        self._mic_timer.setInterval(120)
        self._mic_timer.timeout.connect(self._on_mic_tick)

        # --- аудио ---
        self.bridge = None           # MicBridge | None
        self.recorder = core.Recorder()

        # --- фразы / записи ---
        self._phrases: list[dict] = []
        self._records: dict[int, str] = {}

        # --- хоткеи ---
        self.hotkeys = hk.GlobalHotkeys()
        self._hk_queue: list[str] = []
        self._hk_lock = threading.Lock()
        self._ptt_active = False

        # --- таймеры Qt ---
        self._poll_timer = QTimer(self)
        self._poll_timer.setInterval(50)
        self._poll_timer.timeout.connect(self._poll)
        self._poll_timer.start()

        # отпускание push-to-talk: WM_HOTKEY приходит только на нажатии
        self._ptt_timer = QTimer(self)
        self._ptt_timer.setInterval(30)
        self._ptt_timer.timeout.connect(self._poll_ptt_release)
        self._ptt_timer.start()

        self._status_timer = QTimer(self)
        self._status_timer.setInterval(2000)
        self._status_timer.timeout.connect(self._tick_status)

        # VRAM считывается через nvidia-smi (если её нет — карточка пустая)
        self._vram_timer = QTimer(self)
        self._vram_timer.setInterval(4000)
        self._vram_timer.timeout.connect(self._refresh_vram)
        self._vram_timer.start()
        QTimer.singleShot(400, self._refresh_vram)

        # Отложенная запись настроек для слайдеров: fsync на каждый шаг
        # перетаскивания стоит ~1.1 мс и пишет файл 150 раз за жест.
        # Значение фиксируется на отпускании (flushSettings) или после
        # 350 мс покоя; shutdown() сбрасывает недописанное.
        self._pending_save = False
        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(350)
        self._save_timer.timeout.connect(self._flush_pending_save)

        # --- пользовательские настройки (workspace/ui_settings.json) ---
        cfg = self._load_settings()
        # Миграция: раньше всё было выключено по умолчанию, и старый
        # ui_settings.json перекрывал новые значения. Один раз поднимаем
        # «всё готово» для существующих установок.
        fresh = int(cfg.get("defaults_v", 1) or 1) < 2
        self._hints_on = bool(cfg.get("hints", True))
        # Модели НЕ грузим сами при старте: это явное действие пользователя.
        # Старые ui_settings.json содержали auto_start_engine=true, поэтому
        # одного значения мало — нужен ещё флаг «пользователь включал сам».
        self._auto_start = bool(cfg.get("auto_start_engine", False)) and \
            bool(cfg.get("auto_start_explicit", False))
        self._auto_start_explicit = bool(cfg.get("auto_start_explicit", False))
        self._fullscreen = bool(cfg.get("fullscreen", False))
        self._voice_volume = int(cfg.get("voice_volume", 85))
        # входящий перевод (речь собеседника -> RU -> наушники)
        self._incoming_on = bool(cfg.get("incoming_on", False))
        self._incoming_volume = int(cfg.get("incoming_volume", 100))
        # русский микрофон в кабель: по умолчанию ВКЛЮЧЕН — собеседники
        # слышат живую речь; на время перевода мост её заглушает.
        # Переключатель позволяет полностью убрать русский из кабеля.
        self._cable_mic = bool(cfg.get("cable_mic", True))
        # Один раз чиним старую миграцию: раньше дефолт был false,
        # и сохранённый false не давал русскому идти в кабель.
        if int(cfg.get("cable_mic_v", 0) or 0) < 1:
            self._cable_mic = True
        self._cable_mic_migrated = True
        # наушники для входящего/исходящего перевода (-1 = авто)
        self._monitor_device = int(cfg.get("monitor_device", -1) or -1)
        # исходящий канал можно выключить независимо от входящего
        self._outgoing_on = bool(cfg.get("outgoing_on", True))
        # автоскачивание языковых пакетов — по умолчанию ВЫКЛЮЧЕНО
        self._auto_download = bool(cfg.get("auto_download", False))
        # Мастер первого запуска: показывается один раз, факт прохождения
        # живёт в ui_settings.json. AURALOOM_SKIP_SETUP=1 — для автотестов
        # и сценариев, где профиль уже настроен снаружи.
        self._setup_done = bool(cfg.get("setup_done", False))
        self._setup_skip = os.environ.get(
            "AURALOOM_SKIP_SETUP", "").strip().lower() in ("1", "true", "yes")
        # Регрессия после UPDATE: иногда ui_settings.json не читается или
        # отсутствует setup_done, хотя профили/настройки на месте. Если есть
        # признаки завершённой настройки, не показываем мастер повторно.
        if (not self._setup_done and not self._setup_skip):
            try:
                import studio_paths as _sp
                done = False
                apf = _sp.active_profile_file()
                if os.path.isfile(apf):
                    try:
                        if open(apf, encoding="utf-8").read().strip():
                            done = True
                    except Exception:
                        pass
                profs = _sp.profiles_dir()
                if os.path.isdir(profs) and any(
                        os.path.isdir(os.path.join(profs, n))
                        for n in os.listdir(profs)):
                    done = True
                ref = _sp.active_reference()
                if ref and os.path.isfile(ref) and os.path.getsize(ref) > 1000:
                    done = True
                if done:
                    self._setup_done = True
                    self._save_settings()
            except Exception:
                pass
        # глобальная клавиша push-to-talk (меняется в Настройках)
        self._hotkey = str(cfg.get("hotkey", "alt+capslock") or "alt+capslock")
        # при старте всё уже включено: хоткеи, мост к кабелю, движок.
        # Предпочтение пользователя хранится отдельно от фактического
        # состояния: неудачная регистрация не должна превращаться в
        # «пользователь сам выключил» после сохранения настроек.
        if "hotkeys_pref" in cfg:
            self._hotkeys_pref = bool(cfg.get("hotkeys_pref"))
        else:
            # новая установка и старые настройки без явного выбора —
            # включаем автоматически
            self._hotkeys_pref = True
        self._bridge_pref = True if fresh else bool(cfg.get("bridge_on", True))
        # режим работы моделей: fast / balanced / quality / manual
        mode = str(cfg.get("mode", "balanced") or "balanced")
        self._mode = mode if mode in ("fast", "balanced", "quality", "manual") \
            else "balanced"
        # --- оформление движения и звуки интерфейса ---
        # «auto» разрешается по железу один раз на запуск (recommend_motion_mode).
        self._motion_enabled = bool(cfg.get("motion_enabled", True))
        motion_mode = str(cfg.get("motion_mode", "auto") or "auto")
        self._motion_mode = (motion_mode if motion_mode in
                             ("auto", "full", "balanced", "reduced") else "auto")
        try:
            self._motion_speed = max(50, min(200, int(
                cfg.get("motion_speed", 100) or 100)))
        except (TypeError, ValueError):
            self._motion_speed = 100
        self._background_effects = bool(cfg.get("background_effects", True))
        self._ui_sounds = bool(cfg.get("ui_sounds", True))
        try:
            self._ui_sound_volume = max(0, min(100, int(
                cfg.get("ui_sound_volume", 70) or 70)))
        except (TypeError, ValueError):
            self._ui_sound_volume = 70
        self._ui_sounds_muted = bool(cfg.get("ui_sounds_muted", False))
        self._auto_motion_mode = recommend_motion_mode()
        # языки: источник (язык пользователя), вывод (ru -> X) и язык собеседника
        self._src_lang = str(cfg.get("src_lang", "ru"))
        self._target_lang = str(cfg.get("target_lang", "es"))
        self._peer_lang = str(cfg.get("peer_lang", "auto"))
        # Язык, на который переводится речь собеседника (входящий канал).
        self._incoming_lang = str(cfg.get("incoming_lang", "ru") or "ru")
        # выбранная модель распознавания ('' — по умолчанию движка)
        self._asr_model = str(cfg.get("asr_model", "") or "")
        # Профиль производительности: "" - пользователь ещё не выбирал.
        self._hardware_profile = str(cfg.get("hardware_profile", "") or "")
        # TTS-движок сохраняется между запусками; сама модель не
        # загружается при старте — только вместе с кнопкой «Запустить».
        # Apache-2.0 — дефолт релиза. Сохранённый движок, запрещённый
        # редакцией (XTTS/MOSS в commercial) или без принятия CPML,
        # заменяется разрешённым; остальные настройки не трогаются.
        saved_engine = str(cfg.get("tts_engine", "") or "")
        candidate = saved_engine if saved_engine in lic.ALL_ENGINES \
            else lic.DEFAULT_ENGINE
        self._tts_engine = lic.sanitize_engine(candidate)
        self._startup_notice = ""
        self._startup_notice_shown = False
        if saved_engine and saved_engine != self._tts_engine:
            reason = (lic.blocked_reason(saved_engine)
                      if saved_engine in lic.ALL_ENGINES
                      else f"неизвестный движок {saved_engine!r}")
            self._startup_notice = (
                f"Сохранённый TTS-движок «{saved_engine}» недоступен: "
                f"{reason or 'запрещён политикой релиза'} "
                f"Выбран «{self._tts_engine}».")
            # Переписываем только tts_engine и только когда движок запрещён
            # редакцией (XTTS/MOSS в commercial): остальные ключи (включая
            # незнакомые этой версии) остаются в ui_settings.json. В research
            # сохранённый XTTS без CPML не затирается — после принятия
            # лицензии выбор снова станет доступен.
            if saved_engine in lic.ALL_ENGINES \
                    and saved_engine not in lic.edition_engines():
                self._persist_migrated_engine(self._tts_engine)
        self._active_profile = sp.get_active_profile()

        # банк фраз нужен сразу — страницы QML читают его при загрузке
        try:
            self._load_phrases()
        except Exception:
            pass

        # Стартовое состояние «всё готово»: устройства, мост, хоткеи, движок.
        # Отложено, чтобы QML успел подписаться на сигналы.
        QTimer.singleShot(1200, self._apply_startup_defaults)

    # ==================================================================
    # СВОЙСТВА ДЛЯ QML
    # ==================================================================
    @Property(str, notify=engineStateChanged)
    def engineState(self) -> str:
        return self._engine_state

    @Property(str, notify=engineErrorChanged)
    def engineError(self) -> str:
        return self._engine_error

    @Property(bool, notify=bridgeStateChanged)
    def bridgeOn(self) -> bool:
        return self._bridge_on

    @Property(bool, notify=hotkeysChanged)
    def hotkeysOn(self) -> bool:
        return self._hotkeys_on

    @Property(str, notify=hotkeysChanged)
    def hotkeyStatus(self) -> str:
        """on — зарегистрированы, error — регистрация не удалась, off — выкл."""
        if self._hotkeys_on:
            return "on"
        if self._hotkeys_error:
            return "error"
        return "off"

    @Property(str, notify=hotkeyComboChanged)
    def hotkeyCombo(self) -> str:
        """Комбинация для непрерывного режима, как её вводит пользователь."""
        return self._hotkey

    @Slot(result=str)
    def hotkeyPretty(self) -> str:
        return hk.pretty_combo(self._hotkey)

    @Slot(str, result=bool)
    def setHotkey(self, combo: str) -> bool:
        """Заменить горячую клавишу (например, 'alt+capslock' или 'f9')."""
        combo = " ".join((combo or "").strip().lower().split())
        if not combo:
            return False
        key, _mods = hk.parse_combo(combo)
        if not key:
            self.statusMessage.emit(f"не понимаю клавишу: {combo}", "err")
            return False
        was_on = self._hotkeys_on
        if was_on:
            try:
                self.hotkeys.unregister_prefix("live:")
            except Exception:
                pass
            self._hotkeys_on = False
        self._hotkey = combo
        self.hotkeyComboChanged.emit()
        if was_on:
            # перерегистрируем на лету, не меняя выбор пользователя
            return self.toggleHotkeys()
        # выключенные хоткеи смена сочетания не включает самовольно
        self._hotkeys_error = ""
        self.hotkeysChanged.emit(self._hotkeys_on)
        self._save_settings()
        self.statusMessage.emit(
            f"клавиша сохранена: {hk.pretty_combo(combo)}", "ok")
        return True

    @Property(bool, notify=busyChanged)
    def busy(self) -> bool:
        return self._busy

    @Property("QVariantList", notify=devicesChanged)
    def inputDevices(self):
        return [{"id": i, "name": n} for i, n in self._in_list]

    @Property("QVariantList", notify=devicesChanged)
    def outputDevices(self):
        return [{"id": i, "name": n} for i, n in self._out_list]

    @Property(int, notify=devicesChanged)
    def inDevice(self) -> int:
        return self._in_device if self._in_device is not None else -1

    @Property(int, notify=devicesChanged)
    def outDevice(self) -> int:
        return self._out_device if self._out_device is not None else -1

    @Property("QVariantList", notify=phraseBankChanged)
    def phraseBank(self):
        return self._phrases

    @Property("QVariantList", notify=recordsChanged)
    def records(self):
        return [{"index": k, "path": v} for k, v in sorted(self._records.items())]

    @Property(str, notify=userNameChanged)
    def userName(self) -> str:
        return self._name

    @Property(str, notify=bankLangChanged)
    def bankLang(self) -> str:
        return self._bank_lang

    @Property(int, notify=livelinessChanged)
    def liveliness(self) -> int:
        return self._liveliness

    @Property(int, notify=vramChanged)
    def vramUsed(self) -> int:
        """Занятая видеопамять, МБ (0 — данных нет)."""
        return self._vram_used

    @Property(int, notify=vramChanged)
    def vramTotal(self) -> int:
        """Всего видеопамяти, МБ (0 — данных нет)."""
        return self._vram_total

    @Property(str, notify=vramChanged)
    def gpuName(self) -> str:
        """Имя видеокарты (пусто, если nvidia-smi недоступен)."""
        return self._gpu_name

    # ------------------------------------------------------------------
    # Пользовательские настройки
    # ------------------------------------------------------------------
    @Property(bool, notify=settingsChanged)
    def hintsOn(self) -> bool:
        return self._hints_on

    @Property(bool, notify=settingsChanged)
    def autoStartEngine(self) -> bool:
        return self._auto_start

    @Property(bool, notify=settingsChanged)
    def setupNeeded(self) -> bool:
        """Показать мастер первого запуска (один раз на профиль)."""
        return (not self._setup_done) and (not self._setup_skip)

    # ------------------------------------------------------------------
    # Component Lifecycle (MT.Marian) — реальное обновление/rollback
    # ------------------------------------------------------------------
    @Property(bool, notify=componentRunningChanged)
    def componentRunning(self) -> bool:
        return self._component_running

    @Property(str, notify=componentStatusChanged)
    def componentStatus(self) -> str:
        return self._component_status

    @Property("QVariantList", notify=componentLogChanged)
    def componentLog(self):
        return list(self._component_log)

    @Property(str, notify=componentStatusChanged)
    def componentReportPath(self) -> str:
        return self._component_report_path

    @Property(str, notify=componentSummaryChanged)
    def componentSummary(self) -> str:
        """Фактическое состояние engine.streaming из ПОСТОЯННОГО реестра."""
        return self._component_summary

    def _component_root(self) -> str:
        """Канонический корень реестра компонентов (тот же, что у движка).

        Определение берётся из tools/component_contracts.py, а не
        дублируется: GUI и движок обязаны смотреть в один реестр.
        """
        import sys as _sys
        tools_dir = sp.workspace_tools()
        if tools_dir and tools_dir not in _sys.path:
            _sys.path.insert(0, tools_dir)
        from component_contracts import default_component_root
        return default_component_root()

    def _read_component_registry(self) -> dict:
        try:
            path = os.path.join(self._component_root(),
                                "component_registry.json")
            with open(path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            return data if isinstance(data, dict) else {}
        except Exception:  # noqa: BLE001 - нет реестра = ещё не установлен
            return {}

    def _refresh_component_summary(self) -> None:
        data = self._read_component_registry()
        comp = ((data.get("components") or {}).get("engine.streaming") or {})
        if not isinstance(comp, dict) or not comp:
            self._component_summary = (
                "engine.streaming: не установлен в постоянном реестре")
        else:
            stamp = ""
            try:
                value = float(comp.get("last_update") or 0)
                if value:
                    stamp = time.strftime("%Y-%m-%d %H:%M",
                                          time.localtime(value))
            except (TypeError, ValueError):
                stamp = ""
            self._component_summary = (
                f"engine.streaming: версия {comp.get('version') or '?'} · "
                f"состояние {comp.get('state') or '?'}"
                + (f" · предыдущая {comp.get('previous_version')}"
                   if comp.get("previous_version") else "")
                + (f" · обновлён {stamp}" if stamp else ""))
        self.componentSummaryChanged.emit()

    @Slot()
    def refreshComponentRegistry(self) -> None:
        """Перечитать реестр (после update/rollback или из UI)."""
        self._refresh_component_summary()

    @Slot()
    def updateMtMarianComponent(self) -> None:
        """Запустить реальное обновление MT.Marian в фоне."""
        self._start_component_update("mt_marian_integration.py", "MT.Marian")

    @Slot()
    def updateStreamingEngineComponent(self) -> None:
        """Обновить модуль Streaming Engine через тот же Component Lifecycle."""
        self._start_component_update(
            "streaming_engine_integration.py", "Streaming Engine",
            ["--mode", "update"])

    @Slot()
    def rollbackStreamingEngineComponent(self) -> None:
        """Откатить Streaming Engine к предыдущей рабочей версии (реально)."""
        self._start_component_update(
            "streaming_engine_integration.py", "Streaming Engine",
            ["--mode", "rollback"])

    def _start_component_update(self, script_name: str, label: str,
                                arguments: list[str] | None = None) -> None:
        if self._component_running:
            return
        self._component_running = True
        self._component_status = f"Запуск обновления {label}…"
        self._component_log = []
        self._component_report_path = ""
        self.componentRunningChanged.emit()
        self.componentStatusChanged.emit()
        self.componentLogChanged.emit()

        def worker() -> None:
            import json as _json
            import subprocess as _sp
            try:
                python = sp.engine_python()
                script = sp.tool_path(script_name)
                # Постоянный реестр установленного приложения, не %TEMP%:
                # обновление в temp не меняло компонент и было невидимо
                # движку (stream_component_loader читает этот же путь).
                root = self._component_root()
                if not python or not os.path.isfile(script):
                    raise RuntimeError("не найден интерпретатор или скрипт интеграции")
                # Пакеты движка (numpy/torch) лежат в engine/Lib/site-packages
                # и попадают в PYTHONPATH только через engine_env(). Без него
                # health:import компонента падает с «No module named 'numpy'».
                proc = _sp.run(
                    [python, script, "--component-root", root]
                    + list(arguments or []) + ["--json"],
                    capture_output=True, text=True, encoding="utf-8",
                    errors="replace", timeout=900, check=False,
                    env=sp.engine_env())
                # Интегратор печатает один объект с отступами (--json):
                # построчный разбор ловил его последнюю строку как строку.
                raw = proc.stdout or ""
                data = None
                start = raw.find("{")
                if start >= 0:
                    try:
                        data, _end = _json.JSONDecoder().raw_decode(raw[start:])
                    except ValueError:
                        data = None
                if data is None:
                    for line in reversed(raw.splitlines()):
                        line = line.strip()
                        if not line:
                            continue
                        try:
                            data = _json.loads(line)
                            break
                        except _json.JSONDecodeError:
                            continue
                if not isinstance(data, dict):
                    raise RuntimeError(
                        (proc.stderr or raw or "нет JSON-ответа")[:500])
                result = data.get("result", {}) or {}
                ok = bool(result.get("ok"))
                status = str(result.get("status", ""))
                error = str(result.get("error", "") or "")
                rollback = result.get("rollback") or {}
                lines = []
                lines.append(f"компонент: {data.get('component_id')}")
                lines.append(f"режим: {data.get('mode')}")
                lines.append(f"реестр: {root}")
                lines.append(f"было: {data.get('before', {}).get('version')}")
                lines.append(f"candidate: {data.get('candidate_version')}")
                for st in (result.get("transaction", {}) or {}).get("stages", []):
                    detail = str(st.get("detail", ""))[:120]
                    lines.append(f"{st.get('name')}: {st.get('status')} {detail}".strip())
                if error:
                    lines.append(f"ошибка: {error}")
                if rollback:
                    lines.append(f"rollback: {rollback.get('ok')} {rollback.get('detail', '')}")
                post = data.get("post_rollback_checks") or {}
                for key, value in post.items():
                    lines.append(f"после rollback {key}: {value[0] if isinstance(value, list) else value}")
                after = data.get("after") or {}
                lines.append(f"после: {after.get('version')} {after.get('state')}")
                # Успех показывается только если он реально в постоянном
                # реестре: отчёт процесса сам по себе не доказательство.
                registry = self._read_component_registry()
                persisted = ((registry.get("components") or {})
                             .get("engine.streaming") or {})
                candidate = str(data.get("candidate_version") or "")
                persisted_ok = bool(
                    persisted
                    and str(persisted.get("state") or "") in ("ACTIVE", "READY")
                    and (not candidate
                         or str(persisted.get("version")) == candidate))
                if data.get("mode") == "rollback":
                    # При откате версия возвращается к previous: сверяем,
                    # что реестр изменился, а не показываем успех вслепую.
                    persisted_ok = bool(persisted) and str(
                        persisted.get("version")) != candidate
                lines.append(
                    "реестр после: " + (f"{persisted.get('version')} "
                                        f"{persisted.get('state')}"
                                        if persisted else "нет записи"))
                self._component_log = lines
                if ok and persisted_ok:
                    self._component_status = (
                        f"Успешно: {label} обновлён, сохранён и проверен")
                elif ok:
                    self._component_status = (
                        f"Не подтверждено: {label} отчитался об успехе, "
                        "но постоянный реестр не изменился")
                else:
                    self._component_status = (
                        f"Обновление не завершено: {status} {error}".strip())
            except Exception as exc:  # noqa: BLE001
                self._component_log = [f"{type(exc).__name__}: {exc}"]
                self._component_status = f"Ошибка обновления: {type(exc).__name__}: {exc}"
            finally:
                try:
                    self._refresh_component_summary()
                except Exception:
                    pass
                self._component_running = False
                self.componentRunningChanged.emit()
                self.componentStatusChanged.emit()
                self.componentLogChanged.emit()

        threading.Thread(target=worker, daemon=True).start()

    @Slot()
    def finishSetup(self) -> None:
        """Отметить мастер пройденным (кнопка «Готово» или «Пропустить»)."""
        self._setup_done = True
        self._save_settings()
        self.settingsChanged.emit()
        self.statusMessage.emit("первый запуск завершён — можно работать", "ok")

    @Slot()
    def reopenSetup(self) -> None:
        """Открыть мастер настройки повторно (кнопка в «Настройках»).

        Мастер — это не одноразовая формальность: после смены гарнитуры,
        переустановки драйвера или обновления моделей те же проверки нужны
        снова, без ручного редактирования ui_settings.json.
        """
        self._setup_done = False
        self._save_settings()
        self.settingsChanged.emit()
        self.statusMessage.emit("мастер настройки открыт заново", "info")

    # ------------------------------------------------------------------
    # Проверки звука для мастера настройки
    # ------------------------------------------------------------------
    @Property(float, notify=micLevelChanged)
    def micLevel(self) -> float:
        """Пик сигнала с выбранного микрофона, 0..1 (для полоски уровня)."""
        return self._mic_level

    def _meter_allowed(self) -> bool:
        """Можно ли сейчас занимать микрофон уровнемером.

        Движок и мост микрофон→кабель уже держат вход: второй поток им
        мешает, а на эксклюзивном устройстве просто не откроется.
        """
        if os.environ.get("AURALOOM_NO_MIC_METER", "").strip().lower() in (
                "1", "true", "yes"):
            return False
        eng = getattr(self, "_live_engine", None)
        if eng is not None and getattr(eng, "state", "STOPPED") not in (
                "STOPPED", ""):
            return False
        try:
            return not (self.bridge is not None
                        and self.bridge.status().get("running"))
        except Exception:
            return True

    @Slot()
    def startMicMeter(self) -> None:
        """Открыть микрофон для полоски уровня (шаг 1 мастера).

        Открытие — только из главного потока (вызов из QML), дальше пик
        читает аудиоколлбэк, а UI обновляет QTimer: PortAudio не дёргается
        из двух потоков. Если вход занят движком/мостом — не открываем.
        """
        if self._mic_stream is not None or not self._meter_allowed():
            self.micLevelChanged.emit()
            return
        idx = self._in_device
        try:
            import sounddevice as sd
            rate = max(16000, audiodev.best_rate(idx, "input"))
            stream = sd.InputStream(device=idx, channels=1, samplerate=rate,
                                    dtype="float32", callback=self._mic_callback)
            stream.start()
            self._mic_stream = stream
            self._mic_timer.start()
        except Exception as exc:  # noqa: BLE001
            self._mic_stream = None
            self.statusMessage.emit(f"микрофон недоступен: {exc}", "warn")
        self.micLevelChanged.emit()

    def _mic_callback(self, indata, frames, time_info, status) -> None:
        """Аудиоколлбэк: запомнить пик (быстрая атака, медленный спад)."""
        try:
            peak = float(abs(indata).max())
        except Exception:
            return
        self._mic_peak = max(peak, self._mic_peak * 0.7)

    def _on_mic_tick(self) -> None:
        """Обновить полоску уровня (главный поток, по таймеру)."""
        peak = self._mic_peak
        self._mic_peak *= 0.85
        self._mic_level = max(0.0, min(1.0, peak * 4.0))
        self.micLevelChanged.emit()

    @Slot()
    def stopMicMeter(self) -> None:
        """Закрыть микрофон (мастер ушёл с шага 1 или закрылся)."""
        self._mic_timer.stop()
        stream, self._mic_stream = self._mic_stream, None
        if stream is not None:
            try:
                stream.stop()
                stream.close()
            except Exception:
                pass
        self._mic_peak = 0.0
        self._mic_level = 0.0
        self.micLevelChanged.emit()

    @Slot(int)
    def testTone(self, device: int) -> None:
        """Короткий сигнал 440 Гц в выбранное устройство.

        Нужен, чтобы проверить кабель и наушники на слух, а не по названию
        устройства: «VB-CABLE стоит» ещё не значит «звук доходит».
        """
        dev = device if device >= 0 else None
        threading.Thread(target=self._play_tone, args=(dev,),
                         daemon=True).start()

    def _play_tone(self, device) -> None:
        try:
            import numpy as np
            import sounddevice as sd
            rate = 48000
            seconds = 0.6
            t = np.linspace(0.0, seconds, int(rate * seconds), endpoint=False)
            wave = (0.16 * np.sin(2.0 * np.pi * 440.0 * t)).astype("float32")
            fade = max(1, int(rate * 0.02))
            wave[:fade] *= np.linspace(0.0, 1.0, fade)
            wave[-fade:] *= np.linspace(1.0, 0.0, fade)
            sd.play(wave, rate, device=device)
            sd.wait()
            self.statusMessage.emit("тестовый сигнал проигран", "ok")
        except Exception as exc:  # noqa: BLE001
            self.statusMessage.emit(
                f"не удалось проиграть сигнал: {exc}", "err")

    @Property(bool, notify=settingsChanged)
    def fullscreen(self) -> bool:
        return self._fullscreen

    @Property(int, notify=settingsChanged)
    def voiceVolume(self) -> int:
        """Громкость перевода в кабель, проценты (0..150)."""
        return self._voice_volume

    # ------------------------------------------------------------------
    # Движение интерфейса и звуки (сохраняются в ui_settings.json)
    # ------------------------------------------------------------------
    @Property(bool, notify=motionSettingsChanged)
    def motionEnabled(self) -> bool:
        """Анимации интерфейса включены (полная функциональность без них)."""
        return self._motion_enabled

    @Slot(bool)
    def setMotionEnabled(self, on: bool) -> None:
        self._motion_enabled = bool(on)
        self._save_settings()
        self.motionSettingsChanged.emit()

    @Property(str, notify=motionSettingsChanged)
    def motionMode(self) -> str:
        """Выбор пользователя: auto / full / balanced / reduced."""
        return self._motion_mode

    @Slot(str)
    def setMotionMode(self, code: str) -> None:
        code = (code or "").strip().lower()
        if code not in ("auto", "full", "balanced", "reduced"):
            return
        if code == self._motion_mode:
            return
        self._motion_mode = code
        self._save_settings()
        self.motionSettingsChanged.emit()

    @Property(str, notify=motionSettingsChanged)
    def effectiveMotionMode(self) -> str:
        """Фактический режим: «auto» разрешается по железу."""
        if self._motion_mode == "auto":
            return self._auto_motion_mode
        return self._motion_mode

    @Property(int, notify=motionSettingsChanged)
    def motionSpeed(self) -> int:
        """Скорость переходов, проценты (50..200; 100 = штатная)."""
        return self._motion_speed

    @Slot(int)
    def setMotionSpeed(self, value: int) -> None:
        try:
            value = max(50, min(200, int(value)))
        except (TypeError, ValueError):
            return
        if value == self._motion_speed:
            return
        self._motion_speed = value
        self._schedule_settings_save()
        self.motionSettingsChanged.emit()

    @Property(bool, notify=motionSettingsChanged)
    def backgroundEffects(self) -> bool:
        """Фоновая анимация (волны, дрейф свечения) разрешена."""
        return self._background_effects

    @Slot(bool)
    def setBackgroundEffects(self, on: bool) -> None:
        self._background_effects = bool(on)
        self._save_settings()
        self.motionSettingsChanged.emit()

    @Property(bool, notify=soundSettingsChanged)
    def uiSounds(self) -> bool:
        """Звуки интерфейса включены."""
        return self._ui_sounds

    @Slot(bool)
    def setUiSounds(self, on: bool) -> None:
        self._ui_sounds = bool(on)
        self._save_settings()
        self.soundSettingsChanged.emit()

    @Property(int, notify=soundSettingsChanged)
    def uiSoundVolume(self) -> int:
        """Громкость звуков интерфейса, проценты (0..100)."""
        return self._ui_sound_volume

    @Slot(int)
    def setUiSoundVolume(self, value: int) -> None:
        try:
            value = max(0, min(100, int(value)))
        except (TypeError, ValueError):
            return
        if value == self._ui_sound_volume:
            return
        self._ui_sound_volume = value
        self._schedule_settings_save()
        self.soundSettingsChanged.emit()

    @Property(bool, notify=soundSettingsChanged)
    def uiSoundsMuted(self) -> bool:
        """Отдельное «выключить звук» без потери громкости."""
        return self._ui_sounds_muted

    @Slot(bool)
    def setUiSoundsMuted(self, on: bool) -> None:
        self._ui_sounds_muted = bool(on)
        self._save_settings()
        self.soundSettingsChanged.emit()

    @Property(bool, notify=soundSettingsChanged)
    def uiSoundActive(self) -> bool:
        """Итог: звук реально будет слышен."""
        return (self._ui_sounds and not self._ui_sounds_muted
                and self._ui_sound_volume > 0)

    @Property(bool, notify=settingsChanged)
    def cableMicOn(self) -> bool:
        """Приглушить русский в кабеле (False = микрофон проходит)."""
        return self._cable_mic

    @Property(int, notify=settingsChanged)
    def monitorDevice(self) -> int:
        """Устройство наушников для перевода (-1 — выбрать автоматически)."""
        return self._monitor_device

    @Property(str, notify=profilesChanged)
    def activeProfile(self) -> str:
        return self._active_profile

    # ------------------------------------------------------------------
    # Входящий перевод и языки
    # ------------------------------------------------------------------
    @Property(bool, notify=settingsChanged)
    def incomingOn(self) -> bool:
        """Перевод речи собеседника включён."""
        return self._incoming_on

    @Property(int, notify=settingsChanged)
    def incomingVolume(self) -> int:
        """Громкость входящего перевода в наушниках, проценты."""
        return self._incoming_volume

    @Property(bool, notify=settingsChanged)
    def outgoingOn(self) -> bool:
        """Исходящий перевод (речь пользователя) включён."""
        return self._outgoing_on

    @Property(str, notify=settingsChanged)
    def mode(self) -> str:
        """Режим работы моделей (fast/balanced/quality/manual)."""
        return self._mode

    @Slot(str)
    def setMode(self, code: str) -> None:
        code = (code or "").strip().lower()
        if code not in ("fast", "balanced", "quality", "manual"):
            return
        changed = code != self._mode
        self._mode = code
        # Движку режим передаём всегда: он мог перезапуститься и потерять его.
        eng = getattr(self, "_live_engine", None)
        if eng is not None:
            try:
                eng.setMode(code)
            except Exception:
                pass
        # Повторный клик по активному сегменту не перестраивает UI.
        if not changed:
            return
        self._save_settings()
        self.settingsChanged.emit()

    @Property(bool, notify=settingsChanged)
    def autoDownload(self) -> bool:
        """Разрешена ли автоматическая загрузка языковых пакетов."""
        return self._auto_download

    @Slot(bool)
    def setAutoDownload(self, on: bool) -> None:
        self._auto_download = bool(on)
        eng = getattr(self, "_live_engine", None)
        if eng is not None:
            try:
                eng.setAutoDownload(self._auto_download)
            except Exception:
                pass
        self._save_settings()
        self.settingsChanged.emit()

    @Property(str, notify=settingsChanged)
    def srcLang(self) -> str:
        """Язык пользователя (с какого языка переводится его речь)."""
        return self._src_lang

    @Property(str, notify=settingsChanged)
    def targetLang(self) -> str:
        """Язык, на который переводится русская речь."""
        return self._target_lang

    @Property(str, notify=settingsChanged)
    def peerLang(self) -> str:
        """Язык речи собеседника ('auto' — определить самому)."""
        return self._peer_lang

    @Property(str, notify=settingsChanged)
    def incomingLang(self) -> str:
        """Язык, на который переводится входящая речь."""
        return self._incoming_lang

    @Property(str, notify=settingsChanged)
    def asrModel(self) -> str:
        return self._asr_model

    @Property(str, notify=settingsChanged)
    def ttsEngine(self) -> str:
        """Выбранный TTS-движок (сохраняется в ui_settings.json)."""
        return self._tts_engine

    @Property(str, notify=settingsChanged)
    def startupNotice(self) -> str:
        """Почему сохранённый движок заменён при старте (пусто — всё ок)."""
        return self._startup_notice

    @Property(bool, notify=settingsChanged)
    def cpmlAccepted(self) -> bool:
        return lic.cpml_accepted()

    @Property(bool, constant=True)
    def steamRelease(self) -> bool:
        return bool(lic.STEAM_RELEASE)

    @Property(str, constant=True)
    def cpmlLicenseUrl(self) -> str:
        return lic.CPML_URL

    @Property("QVariantList", notify=settingsChanged)
    def ttsEngineItems(self):
        """Движки, доступные в текущей редакции.

        Состав берётся из единого allowlist tools/release_policy.py через
        licensing.edition_engines(); здесь только подписи и порядок показа.
        CPML-движок появляется лишь при действующем принятии CPML.
        """
        labels = {
            "zonos3-mini": "ZONOS3-Mini (Apache-2.0)",
            "qwen3-tts-0.6b": "Qwen3-TTS 0.6B (Apache-2.0)",
            "qwen3-tts-1.7b": "Qwen3-TTS 1.7B (Apache-2.0)",
            "moss-tts-realtime": "MOSS-TTS-Realtime (Apache-2.0)",
            "xtts": "XTTS-v2 (CPML)",
        }
        # Порядок — только удобство показа; членство определяет политика.
        order = {"zonos3-mini": 0, "qwen3-tts-0.6b": 1,
                 "qwen3-tts-1.7b": 2, "moss-tts-realtime": 3, "xtts": 4}
        engines = [eid for eid in lic.edition_engines()
                   if lic.engine_allowed(eid)]
        engines.sort(key=lambda eid: (order.get(eid, 99), eid))
        return [{"label": labels.get(eid, eid), "value": eid}
                for eid in engines]

    @Property("QVariantList", notify=settingsChanged)
    def ttsSetupEngineItems(self):
        """Список для мастера настройки: без движков, требующих отдельного
        принятия лицензии (CPML принимается только на странице «Модели»)."""
        return [item for item in self.ttsEngineItems
                if item["value"] != lic.CPML_ENGINE]

    @Slot()
    def acceptCpml(self) -> None:
        """Явное принятие CPML из карточки XTTS. Никакого автопринятия."""
        try:
            lic.accept_cpml()
        except Exception as exc:  # noqa: BLE001
            self.statusMessage.emit(
                f"не удалось сохранить принятие CPML: {exc}", "err")
            return
        self.settingsChanged.emit()
        self.statusMessage.emit(
            "CPML принята. XTTS-v2 теперь можно скачать и включить.", "ok")

    @Slot()
    def revokeCpml(self) -> None:
        """Отозвать согласие и вернуть Apache-движок."""
        try:
            lic.revoke_cpml()
        except Exception as exc:  # noqa: BLE001
            self.statusMessage.emit(f"не удалось отозвать CPML: {exc}", "err")
            return
        if self._tts_engine == lic.CPML_ENGINE:
            self._tts_engine = lic.DEFAULT_ENGINE
            self._save_settings()
            eng = getattr(self, "_live_engine", None)
            if eng is not None:
                try:
                    eng.setTtsEngine(self._tts_engine)
                except Exception:
                    pass
        self.settingsChanged.emit()
        self.statusMessage.emit(
            "CPML отозвана: XTTS отключён, выбран Apache-движок.", "info")

    @Slot(str)
    def setTtsEngine(self, engine_id: str) -> None:
        """Переключить TTS на экране живого перевода в один клик."""
        if engine_id not in lic.ALL_ENGINES:
            return
        if not lic.engine_allowed(engine_id):
            self.statusMessage.emit(
                lic.blocked_reason(engine_id) or "движок запрещён лицензией",
                "warn")
            return
        if engine_id == self._tts_engine:
            return
        self._tts_engine = engine_id
        self._save_settings()
        self.settingsChanged.emit()
        eng = getattr(self, "_live_engine", None)
        if eng is not None:
            try:
                eng.setTtsEngine(engine_id)
            except Exception:
                pass
        self.statusMessage.emit(
            f"TTS: {engine_id} — загрузка при следующем запуске движка"
            if eng is None or not getattr(eng, "ready", False)
            else f"TTS: переключаю на {engine_id}", "info")

    @Property("QVariantList", constant=True)
    def targetLangItems(self):
        return [
            {"label": "Испанский - es_Latn", "value": "es"},
            {"label": "Английский - en_US", "value": "en"},
            {"label": "Итальянский - it_IT", "value": "it"},
            {"label": "Old West - ow", "value": "ow"},
        ]

    @Property("QVariantList", constant=True)
    def incomingLangItems(self):
        # Отдельный список от targetLangItems: исходящий канал и входящий
        # могут переводить на разные языки.
        return [
            {"label": "Русский (ru)", "value": "ru"},
            {"label": "Немецкий (de)", "value": "de"},
            {"label": "Английский (en)", "value": "en"},
            {"label": "Испанский (es)", "value": "es"},
            {"label": "Французский (fr)", "value": "fr"},
            {"label": "Итальянский (it)", "value": "it"},
            {"label": "Португальский (pt)", "value": "pt"},
        ]

    @Property("QVariantList", constant=True)
    def peerLangItems(self):
        return [
            {"label": "авто (определить самому)", "value": "auto"},
            {"label": "Испанский", "value": "es"},
            {"label": "Английский", "value": "en"},
            {"label": "Итальянский", "value": "it"},
            {"label": "Русский", "value": "ru"},
            {"label": "Украинский", "value": "uk"},
            {"label": "Немецкий", "value": "de"},
            {"label": "Французский", "value": "fr"},
            {"label": "Португальский", "value": "pt"},
            {"label": "Польский", "value": "pl"},
            {"label": "Турецкий", "value": "tr"},
        ]

    # ==================================================================
    # СЛОТЫ (вызываются из QML)
    # ==================================================================
    # ------------------------------------------------------------------
    # Слоты: настройки, профили, фразы
    # ------------------------------------------------------------------
    @Slot(bool)
    def setHints(self, on: bool) -> None:
        self._hints_on = bool(on)
        self._save_settings()
        self.settingsChanged.emit()

    @Slot(bool)
    def setAutoStartEngine(self, on: bool) -> None:
        self._auto_start = bool(on)
        self._auto_start_explicit = True
        self._save_settings()
        self.settingsChanged.emit()

    @Slot(bool)
    def setFullscreen(self, on: bool) -> None:
        self._fullscreen = bool(on)
        self._save_settings()
        self.settingsChanged.emit()

    @Slot(int)
    def setVoiceVolume(self, value: int) -> None:
        new_value = max(0, min(150, int(value)))
        changed = new_value != self._voice_volume
        self._voice_volume = new_value
        # Это громкость ПЕРЕВОДА в кабеле, а не микрофона: mic_gain не трогаем.
        eng = getattr(self, "_live_engine", None)
        if eng is not None:
            try:
                eng.setVolume(self._voice_volume)
            except Exception:
                pass
        if self.bridge is not None:
            try:
                self.bridge.set_gains(
                    phrase_gain=max(0.0, min(2.0, self._voice_volume / 100.0)))
            except Exception:
                pass
        # Повторное нажатие на то же значение не должно перестраивать UI.
        if not changed:
            return
        # Слайдер шлёт значение на каждый шаг перетаскивания: пишем на диск
        # отложенно (отпускание/350 мс покоя), а не fsync на каждое движение.
        self._schedule_settings_save()
        self.settingsChanged.emit()

    @Slot(bool)
    def setCableMic(self, on: bool) -> None:
        """Включить/выключить русский микрофон в кабеле.

        Управляет ТОЛЬКО оригинальной речью: перевод идёт своим маршрутом
        и продолжает работать при выключенном микрофоне. Применяется сразу
        на живом мосту, без его перезапуска.
        """
        self._cable_mic = bool(on)
        render_name = next((n for i, n in self._out_list
                            if i == self._out_device), "")
        # Если вывод — не подтверждённый виртуальный кабель, русский в него
        # не пускаем: иначе он звучал бы в наушники/колонки вместе с
        # переводом (обратная петля).
        allowed = self._cable_mic and (not render_name
                                       or hk.is_virtual_cable(render_name))
        if self.bridge is not None:
            try:
                self.bridge.mic_gain = 1.0 if allowed else 0.0
            except Exception:
                pass
        self._save_settings()
        self.settingsChanged.emit()
        if self._cable_mic and not allowed:
            self.statusMessage.emit(
                "вывод не является виртуальным кабелем — русский микрофон "
                "в него не пущен", "warn")
        else:
            self.statusMessage.emit(
                "русский микрофон в кабеле включён" if self._cable_mic
                else "русский микрофон в кабеле выключен", "info")

    @Slot(int)
    def setMonitorDevice(self, idx: int) -> None:
        """Выбрать наушники для перевода (-1 — авто)."""
        self._monitor_device = int(idx)
        if self.bridge is not None:
            dev = None if self._monitor_device < 0 else self._monitor_device
            try:
                self.bridge.set_monitor_device(dev)
            except Exception as exc:
                self.statusMessage.emit(f"наушники: {exc}", "err")
        eng = getattr(self, "_live_engine", None)
        if eng is not None:
            try:
                eng.setMonitorDevice(self._monitor_device)
            except Exception:
                pass
        self._save_settings()
        self.settingsChanged.emit()

    @Slot(result="QVariantList")
    def profiles(self) -> list:
        try:
            return sp.list_profiles()
        except Exception:
            return []

    # ------------------------------------------------------------------
    # Входящий перевод: настройки сохраняются и сразу идут в движок
    # ------------------------------------------------------------------
    @Slot(bool)
    def setIncoming(self, on: bool) -> None:
        """Включить/выключить входящий перевод.

        Сохранённое значение и состояние движка не должны расходиться:
        если движок не принял переключение, настройка не сохраняется —
        иначе в `ui_settings.json` остаётся `incoming_on: false`, а движок
        продолжает озвучивать входящее (это и давало `incoming_speak` при
        выключенной настройке).
        """
        previous = self._incoming_on
        self._incoming_on = bool(on)
        eng = getattr(self, "_live_engine", None)
        if eng is not None:
            try:
                eng.setIncomingEnabled(self._incoming_on)
            except Exception as exc:
                self._incoming_on = previous
                self.settingsChanged.emit()
                self.statusMessage.emit(
                    f"входящий перевод не переключился: {exc}", "err")
                return
        self._save_settings()
        self.settingsChanged.emit()

    @Slot(int)
    def setIncomingVolume(self, value: int) -> None:
        new_value = max(0, min(150, int(value)))
        changed = new_value != self._incoming_volume
        self._incoming_volume = new_value
        eng = getattr(self, "_live_engine", None)
        if eng is not None:
            try:
                eng.setIncomingVolume(self._incoming_volume)
            except Exception:
                pass
        # Мост держит отдельную громкость для наушников: без этого
        # ползунок менял только сохранённое значение.
        if self.bridge is not None:
            try:
                self.bridge.set_gains(
                    monitor_gain=max(0.0, min(1.5, self._incoming_volume / 100.0)))
            except Exception:
                pass
        if not changed:
            return
        self._schedule_settings_save()
        self.settingsChanged.emit()

    @Slot(bool)
    def setOutgoing(self, on: bool) -> None:
        self._outgoing_on = bool(on)
        eng = getattr(self, "_live_engine", None)
        if eng is not None:
            try:
                eng.setOutgoing(self._outgoing_on)
            except Exception as exc:
                self.statusMessage.emit(f"исходящий перевод: {exc}", "err")
        self._save_settings()
        self.settingsChanged.emit()

    @Slot(str)
    def setSrcLang(self, code: str) -> None:
        self._src_lang = (code or "ru").strip() or "ru"
        eng = getattr(self, "_live_engine", None)
        if eng is not None:
            try:
                eng.setSrcLang(self._src_lang)
            except Exception:
                pass
        self._save_settings()
        self.settingsChanged.emit()

    @Slot(str)
    def setTargetLang(self, code: str) -> None:
        code = (code or "").strip()
        if code not in ("es", "en", "it", "ow"):
            return
        self._target_lang = code
        eng = getattr(self, "_live_engine", None)
        if eng is not None:
            try:
                eng.setLang(code)
            except Exception:
                pass
        self._save_settings()
        self.settingsChanged.emit()

    @Slot(str)
    def setIncomingLang(self, code: str) -> None:
        """Язык входящего перевода: MT-цель и язык TTS в наушниках."""
        allowed = {item["value"] for item in self.incomingLangItems}
        code = (code or "ru").strip().lower()
        if code not in allowed or code == self._incoming_lang:
            return
        self._incoming_lang = code
        eng = getattr(self, "_live_engine", None)
        if eng is not None:
            try:
                eng.setIncomingLang(code)
            except Exception as exc:
                self.statusMessage.emit(f"язык входящего перевода: {exc}", "err")
        self._save_settings()
        self.settingsChanged.emit()

    @Slot(str)
    def setPeerLang(self, code: str) -> None:
        self._peer_lang = (code or "auto").strip() or "auto"
        eng = getattr(self, "_live_engine", None)
        if eng is not None:
            try:
                eng.setPeerLang(self._peer_lang)
            except Exception:
                pass
        self._save_settings()
        self.settingsChanged.emit()

    @Slot(str)
    def setAsrModel(self, name: str) -> None:
        self._asr_model = (name or "").strip()
        eng = getattr(self, "_live_engine", None)
        if eng is not None:
            try:
                eng.setAsrModel(self._asr_model)
            except Exception:
                pass
        self._save_settings()
        self.settingsChanged.emit()

    @Property(str, notify=settingsChanged)
    def hardwareProfile(self) -> str:
        """Сохранённый профиль производительности ("" - не выбран)."""
        return self._hardware_profile

    @Slot(str)
    def setHardwareProfile(self, profile_id: str) -> None:
        """Сохранить и применить профиль; Active покажет только движок."""
        profile_id = (profile_id or "").strip().lower()
        self._hardware_profile = profile_id
        self._save_settings()
        self.settingsChanged.emit()
        eng = getattr(self, "_live_engine", None)
        if eng is not None:
            try:
                eng.setHardwareProfile(profile_id)
            except Exception as exc:
                self.statusMessage.emit(
                    f"профиль не применён: {exc}", "warn")

    @Slot(str)
    def setProfile(self, name: str) -> None:
        name = (name or "").strip()
        if not name:
            return
        changed = name != self._active_profile
        try:
            sp.set_active_profile(name)
        except Exception as exc:
            self.statusMessage.emit(f"профиль не переключился: {exc}", "err")
            return
        self._active_profile = name
        # Повторный выбор того же профиля не должен перестраивать страницы;
        # движку голос всё равно применяем заново (он мог перезапуститься).
        if changed:
            self.profilesChanged.emit()
        # Если движок уже загружен, меняем тембр на лету — без перезапуска
        # и без повторной загрузки моделей.
        eng = getattr(self, "_live_engine", None)
        if eng is not None:
            try:
                eng.setProfile(name)
            except Exception as exc:
                self.statusMessage.emit(f"профиль в движке: {exc}", "warn")
        self.statusMessage.emit(f"профиль голоса: {name}", "ok")

    @Slot(str, str)
    def playPhrase(self, phrase_id: str, lang: str = "") -> None:
        """Проиграть готовый файл фразы (mp3 из workspace)."""
        base = f"mx_{phrase_id}"
        names = []
        if lang and lang != "es":
            names.append(f"{base}_{lang}")
        names.append(base)
        paths = sp.output_paths()
        for folder in (paths["player_mp3"], paths["out_mp3"]):
            for name in names:
                path = os.path.join(folder, name + ".mp3")
                if os.path.exists(path):
                    try:
                        from ui import audio_play
                        audio_play.play_file(path)
                    except Exception as exc:
                        self.statusMessage.emit(f"не проигралось: {exc}", "err")
                    return
        self.statusMessage.emit("нет аудио для этой фразы — озвучь её", "warn")

    @Slot(str, str, result=str)
    def addPhrase(self, es: str, ru: str) -> str:
        es = (es or "").strip()
        if not es:
            self.statusMessage.emit("фраза пустая", "warn")
            return ""
        items = self._custom_phrases()
        used = {int(it["id"]) for it in items if str(it.get("id", "")).isdigit()}
        new_id = 101
        while new_id in used:
            new_id += 1
        items.append({"id": new_id, "es": es, "ru": (ru or "").strip()})
        self._save_custom_phrases(items)
        self._load_phrases()
        self.statusMessage.emit(f"фраза {new_id} добавлена", "ok")
        return str(new_id)

    @Slot(str)
    def deletePhrase(self, phrase_id: str) -> None:
        items = self._custom_phrases()
        keep = [it for it in items if str(it.get("id")) != str(phrase_id)]
        if len(keep) == len(items):
            self.statusMessage.emit("встроенную фразу удалить нельзя", "warn")
            return
        self._save_custom_phrases(keep)
        self._load_phrases()
        self.statusMessage.emit("фраза удалена", "info")

    @Slot(result=str)
    def engineStatusText(self) -> str:
        if self._engine_state == STATE_READY:
            return "готов"
        if self._engine_state == STATE_LOADING:
            return "загрузка…"
        if self._engine_state == STATE_ERROR:
            return self._engine_error or "ошибка"
        return "остановлен"

    # ------------------------------------------------------------------
    # Диагностика и отчёт для поддержки
    # ------------------------------------------------------------------
    @Property(str, notify=reportChanged)
    def reportPath(self) -> str:
        return self._report_path

    @Property(str, notify=reportChanged)
    def reportStatus(self) -> str:
        return self._report_status

    @Property(str, notify=reportChanged)
    def reportSummary(self) -> str:
        return self._report_summary

    @Property(bool, notify=reportChanged)
    def includeDeviceNames(self) -> bool:
        """Галочка «включить названия аудиоустройств» (по умолчанию — нет)."""
        return self._include_device_names

    @Slot(bool)
    def setIncludeDeviceNames(self, on: bool) -> None:
        self._include_device_names = bool(on)
        self.reportChanged.emit()

    @Slot(result=str)
    def diagnostics(self) -> str:
        """Снимок того, что нужно для разбора: устройства, мост, движок."""
        eng = getattr(self, "_live_engine", None)
        in_name = self._device_name(self._in_list, self._in_device)
        out_name = self._device_name(self._out_list, self._out_device)
        lines = [f"Auraloom {branding.APP_VERSION} · режим {self._mode}",
                 f"движок: {self.engineStatusText()}"]
        if eng is not None:
            for label, attr in (("ASR", "asrModel"), ("TTS", "ttsModel")):
                try:
                    value = getattr(eng, attr, "") or ""
                except Exception:
                    value = ""
                if value:
                    lines.append(f"{label}: {value}")
        lines.append(f"микрофон: {in_name or '—'}")
        lines.append(f"выход: {out_name or '—'}")
        lines.append(f"кабель: {self.cableStatus()} · русский микрофон в кабеле: "
                     f"{'да' if self._cable_mic else 'нет'}")
        bridge = self.bridge
        if bridge is not None:
            try:
                st = bridge.status()
                lines.append(
                    f"мост: {'работает' if st.get('running') else 'стоит'} · "
                    f"{st.get('sr')} Гц · наушники "
                    f"{'ок' if st.get('monitor_ok') else 'нет'} "
                    f"({st.get('monitor_sr') or '—'} Гц)")
                lines.append(
                    "потеряно: "
                    f"{getattr(bridge, 'stream_dropped', 0)} кусков "
                    f"({getattr(bridge, 'stream_dropped_sec', 0.0):.1f} с)")
            except Exception as exc:  # noqa: BLE001
                lines.append(f"мост: статус не прочитан ({exc})")
        else:
            lines.append("мост: выключен")
        if eng is not None:
            try:
                metrics = dict(eng.lastMetrics or {})
            except Exception:
                metrics = {}
            if metrics:
                parts = [f"{k}={v}" for k, v in metrics.items()
                         if k in ("asr_ms", "mt_ms", "tts_first_ms",
                                  "total_ms", "queue", "dropped")]
                if parts:
                    lines.append("последняя реплика: " + ", ".join(parts))
            # Пакет подтверждения: версия протокола движка, причины
            # «фраза была — перевода нет» и тайминги последней фразы.
            for key, label in (
                    ("protocol", "протокол движка"),
                    ("protocol_desync", "протокол: РАСХОЖДЕНИЕ"),
                    ("skipped", "фразы без перевода"),
                    ("timing", "тайминги фразы")):
                value = metrics.get(key)
                if value not in (None, ""):
                    lines.append(f"{label}: {value}")
            # Последние пары «что услышал -> что перевёл»: по ним видно,
            # где именно потерялся смысл (распознавание или перевод).
            try:
                pairs = eng.recentPairs()
            except Exception:
                pairs = []
            if pairs:
                lines.append("последние фразы собеседника "
                             "(язык: услышано -> перевод):")
                for code, src, ru in pairs[-8:]:
                    src = " ".join(str(src).split())[:120]
                    ru = " ".join(str(ru).split())[:120]
                    lines.append(f"  [{code or '?'}] {src} -> {ru or '—'}")
        return "\n".join(lines)

    def _diag_config(self) -> dict:
        """Конфигурация для отчёта: выбранное и фактическое — раздельно."""
        eng = getattr(self, "_live_engine", None)
        cfg = {
            "mode": self._mode,
            "engine_state": self.engineStatusText(),
            "ptt_or_continuous": ("continuous" if getattr(
                eng, "continuousOn", False) else "ptt"),
            "outgoing_enabled": bool(getattr(eng, "outgoingOn", True)),
            "incoming_enabled": bool(getattr(eng, "incomingOn", False)),
            "audio_route": ("bridge" if self._bridge_on else "playback"),
            "bridge_running": bool(self._bridge_on),
            "selected_asr": str(getattr(eng, "asrModel", "") or ""),
            "selected_tts": str(getattr(eng, "ttsModel", "") or ""),
            "selected_mt_lang": str(getattr(eng, "lang", "") or ""),
            "mt_loaded": bool(eng is not None and getattr(
                eng, "modelsLoaded", False)),
            "sample_rate_capture": 16000,
            "sample_rate_tts": 24000,
            "include_device_names": self._include_device_names,
        }
        if self._include_device_names:
            cfg["input_device"] = self._device_name(self._in_list,
                                                   self._in_device)
            cfg["output_device"] = self._device_name(self._out_list,
                                                    self._out_device)
        return cfg

    def reports_dir(self) -> str:
        """Штатная папка диагностических отчётов (одна для всех сборок)."""
        return os.path.join(sp.workspace(), "reports")

    @Slot()
    def collectReport(self) -> None:
        """Собрать диагностический ZIP в рабочую папку — без диалогов.

        Интерфейс — это `QGuiApplication` + QML/Qt Quick. `QFileDialog`
        принадлежит Qt Widgets: его вызов создаёт QDialog/QWidget при
        отсутствии полноценного `QApplication`, и Qt падает с qFatal
        (0xC0000409, BEX64, модуль Qt6Core, GUI умирает первым).
        Проверка `QApplication.instance()` от этого не спасает, поэтому
        Qt Widgets в этом пути нет вообще: отчёт всегда сохраняется в
        `<workspace>/reports`, а путь показывается в интерфейсе.
        """
        if self._report_status == "собираю…":
            return
        diag = app_diag.get()
        diag.record_stage("IPC", "RUNNING", reason_code="user_action")
        folder = self.reports_dir()
        path = os.path.join(
            folder,
            "Auraloom-Diagnostic-" + time.strftime("%Y%m%d-%H%M%S") + ".zip")
        try:
            os.makedirs(folder, exist_ok=True)
        except Exception as exc:  # noqa: BLE001
            # Каталог недоступен — это ошибка экспорта, а не повод
            # закрыть приложение.
            self._report_status = (
                "не собрался: нет доступа к папке отчётов: "
                f"{type(exc).__name__}")
            diag.record_stage("IPC", "FAILED", reason_code="export_failed",
                              error=exc)
            self.reportChanged.emit()
            return
        self._start_report(path)

    @Slot(str)
    def collectReportTo(self, path: str) -> None:
        """Собрать отчёт в указанный путь (тесты и бездиалоговый режим)."""
        self._start_report(path)

    def _start_report(self, path: str) -> None:
        if self._report_status == "собираю…":
            return
        self._report_status = "собираю…"
        # Папка уже известна: кнопка «Открыть папку» должна работать и
        # во время сборки, а не только после успеха.
        self._report_path = path
        self._report_summary = app_diag.get().summary_text()
        self.reportChanged.emit()
        config = self._diag_config()
        include = self._include_device_names
        diag = app_diag.get()
        process = self._process_snapshot()

        def worker() -> None:
            try:
                diag.build(path, include_device_names=include,
                           config=config, process=process)
                self.reportDone.emit(path, "")
            except Exception as exc:  # noqa: BLE001
                self.reportDone.emit("", f"{type(exc).__name__}: {exc}")

        threading.Thread(target=worker, daemon=True).start()

    def _process_snapshot(self) -> dict:
        eng = getattr(self, "_live_engine", None)
        try:
            if eng is not None:
                return dict(eng.processSnapshot())
        except Exception:
            pass
        return {"state": "UNKNOWN"}

    @Slot(str, str)
    def _apply_report_result(self, path: str, error: str) -> None:
        """Обновить UI после сборки — всегда в GUI-потоке."""
        try:
            if error:
                self._report_status = f"не собрался: {error}"
                app_diag.get().record_stage(
                    "IPC", "FAILED", reason_code="export_failed",
                    error=error)
            elif path:
                self._report_path = path
                self._report_status = ("готово: " + os.path.basename(path)
                                       + " · " + os.path.dirname(path))
                app_diag.get().record_stage(
                    "IPC", "SUCCESS", reason_code="export_ok",
                    path_len=len(path))
        finally:
            self.reportChanged.emit()

    @Slot()
    def openReportsFolder(self) -> None:
        folder = os.path.dirname(self._report_path) if self._report_path \
            else self.reports_dir()
        try:
            os.makedirs(folder, exist_ok=True)
            QDesktopServices.openUrl(QUrl.fromLocalFile(folder))
        except Exception as exc:  # noqa: BLE001
            self.statusMessage.emit(f"папка не открылась: {exc}", "err")

    @Slot(str)
    def setName(self, name: str) -> None:
        self._name = (name or "").strip() or "Cyril"
        self.userNameChanged.emit()
        self.statusMessage.emit(f"имя: {self._name}", "info")

    @Slot(str)
    def setBankLang(self, code: str) -> None:
        if code in ("es", "en", "ow", "it"):
            self._bank_lang = code
            self.bankLangChanged.emit()
            self.phraseBankChanged.emit()

    @Slot(int)
    def setLiveliness(self, level: int) -> None:
        level = max(0, min(3, int(level)))
        if level == self._liveliness:
            return
        self._liveliness = level
        self.livelinessChanged.emit()

    @Slot(int)
    def setInDevice(self, idx: int) -> None:
        self._in_device = idx if idx >= 0 else None
        core.remember_mic(self._in_device, self._device_name(self._in_list, idx))
        self.devicesChanged.emit()
        # сразу пробросить в движок: иначе PTT спрашивает «выбери микрофон»
        self._push_devices_to_engine()

    @Slot(int)
    def setOutDevice(self, idx: int) -> None:
        self._out_device = idx if idx >= 0 else None
        self.devicesChanged.emit()
        self._push_devices_to_engine()

    def _push_devices_to_engine(self) -> None:
        eng = getattr(self, "_live_engine", None)
        if eng is None:
            return
        try:
            eng.setMicDevice(self._in_device if self._in_device is not None else -1)
            eng.setOutDevice(self._out_device if self._out_device is not None else -1)
        except Exception:
            pass

    @Slot()
    def refreshDevices(self) -> None:
        self._load_devices()

    @Slot()
    def refreshPhrases(self) -> None:
        self._load_phrases()
        self.phraseBankChanged.emit()

    @Slot()
    def refreshEngine(self) -> None:
        """Перечитать состояние движка (кнопка «Обновить»)."""
        if self.engineInstalled() == "да":
            self.statusMessage.emit(
                f"движок установлен · {self.engineStatusText()}", "ok")
        else:
            self.statusMessage.emit(
                "движок не установлен — tools\\setup_env.ps1", "err")
        self.engineStateChanged.emit()

    # ------------------------------------------------------------------
    # Состояние движка (приходит из LiveEngine.stateChanged)
    # ------------------------------------------------------------------
    @Slot(str)
    def syncEngineState(self, state: str) -> None:
        state = (state or "STOPPED").upper()
        changed = state != self._engine_state
        if changed:
            self._engine_state = state
            if state != STATE_ERROR:
                self._engine_error = ""
            self.engineStateChanged.emit()
        if state == STATE_READY:
            self.statusMessage.emit("модели загружены — движок готов", "ok")
        elif state == STATE_LOADING:
            self.statusMessage.emit("загружаю модели…", "info")
        elif state == STATE_STOPPED and changed:
            self.statusMessage.emit("движок остановлен", "info")

    @Slot(str)
    def syncEngineError(self, message: str) -> None:
        self._engine_error = message or ""
        if self._engine_error:
            self._engine_state = STATE_ERROR
            self.engineStateChanged.emit()
        self.engineErrorChanged.emit()

    @Slot(str)
    def syncTtsError(self, message: str) -> None:
        """Ошибка озвучки: показать пользователю, движок не объявлять мёртвым.

        TTS-модель может не загрузиться, пока ASR/MT продолжают работать:
        общий статус движка от этого не становится ERROR.
        """
        self.statusMessage.emit(message or "TTS: ошибка", "warn")

    @Slot()
    def startEngine(self) -> None:
        """Запустить движок — делегируется LiveEngine (см. live_engine.py)."""
        eng = getattr(self, "_live_engine", None)
        if eng is None:
            self.statusMessage.emit("движок не подключён", "err")
            return
        if self.engineInstalled() != "да":
            self.statusMessage.emit(
                "движок не установлен — tools\\setup_env.ps1", "err")
        else:
            self.statusMessage.emit("запускаю движок…", "info")
        eng.start()

    @Slot()
    def stopEngine(self) -> None:
        eng = getattr(self, "_live_engine", None)
        if eng is None:
            self.statusMessage.emit("движок не подключён", "err")
            return
        self.statusMessage.emit("останавливаю движок…", "info")
        eng.stop()

    @Slot()
    def toggleOverlay(self) -> None:
        self.statusMessage.emit("оверлей переключается в настройках", "info")

    @Slot(result=bool)
    def toggleHotkeys(self) -> bool:
        """Включить/выключить глобальный хоткей push-to-talk."""
        if self._hotkeys_on:
            try:
                self.hotkeys.unregister_prefix("live:")
            except Exception:
                pass
            self._hotkeys_on = False
            self._hotkeys_pref = False      # явный выбор пользователя
            self._hotkeys_error = ""
            self._ptt_active = False
            self.hotkeysChanged.emit(False)
            self._save_settings()
            self.statusMessage.emit("горячие клавиши выключены", "info")
            return False

        # пользователь явно включает: даже при ошибке предпочтение True,
        # чтобы следующая попытка была при старте
        self._hotkeys_pref = True
        try:
            self.hotkeys.set_callback(self._enqueue_hotkey)
            self.hotkeys.start()
        except Exception as exc:
            self._hotkeys_on = False
            self._hotkeys_error = str(exc) or "нет доступа к системе"
            self.hotkeysChanged.emit(False)
            self._save_settings()
            self.statusMessage.emit(f"хоткеи недоступны: {exc}", "err")
            return False

        combo = self._hotkey or "alt+capslock"
        ok = self.hotkeys.register(combo, "live:ptt:down")
        self._hotkeys_on = bool(ok)
        self._ptt_active = False
        if ok:
            self._hotkeys_error = ""
        else:
            self._hotkeys_error = "занята другой программой"
        self.hotkeysChanged.emit(self._hotkeys_on)
        self._save_settings()
        if ok:
            self.statusMessage.emit(
                f"{hk.pretty_combo(combo)} — говорить (удерживать)", "ok")
        else:
            self.statusMessage.emit(
                f"{hk.pretty_combo(combo)} занята другой программой", "err")
        return self._hotkeys_on

    def _apply_startup_defaults(self) -> None:
        """Всё готово сразу после старта: кабель, мост, хоткеи, движок."""
        if self._startup_notice and not self._startup_notice_shown:
            # QML подключается к statusMessage после конструктора: сообщение
            # о миграции откладывается до этого момента.
            self._startup_notice_shown = True
            self.statusMessage.emit(self._startup_notice, "warn")
        try:
            if not self._out_list or not self._in_list:
                self.refreshDevices()
        except Exception:
            pass
        try:
            # Кабель должен заработать СРАЗУ при старте. _load_devices()
            # ставит первое попавшееся устройство, поэтому при наличии виртуального
            # кабеля принудительно перемаршрутизируем вывод на него.
            has_cable = any(hk.is_virtual_cable(n) for _, n in self._out_list)
            if self._out_device is None or has_cable:
                self._auto_route()
        except Exception:
            pass
        if self._bridge_pref and not self._bridge_on:
            try:
                self._start_bridge()
            except Exception:
                pass
        if self._hotkeys_pref and not self._hotkeys_on:
            try:
                self.toggleHotkeys()
            except Exception:
                pass
        if self._auto_start and self.engineInstalled() == "да":
            try:
                eng = getattr(self, "_live_engine", None)
                if eng is not None and eng.state in ("STOPPED", "ERROR"):
                    self.startEngine()
            except Exception:
                pass

    @Slot(result=bool)
    def toggleBridge(self) -> bool:
        if self._bridge_on:
            self._stop_bridge()
        else:
            self._start_bridge()
        return self._bridge_on

    @Slot()
    def autoRoute(self) -> None:
        ok, msg = self._auto_route()
        self.statusMessage.emit(msg, "ok" if ok else "err")

    @Slot(result=str)
    def engineInstalled(self) -> str:
        return "да" if sp.engine_python() and os.path.exists(sp.engine_python()) else "нет"

    @Slot(result=int)
    def freeDiskGb(self) -> int:
        """Свободно на диске с workspace, ГБ (-1 — не удалось узнать)."""
        try:
            import shutil
            return int(shutil.disk_usage(sp.workspace()).free // (1024 ** 3))
        except Exception:
            return -1

    @Slot(result=str)
    def suggestTts(self) -> str:
        """Модель по железу: на слабой VRAM сразу предлагаем лёгкую."""
        total = int(self._vram_total or 0)
        if total and total < 6144:
            return "qwen3-tts-0.6b"
        return lic.DEFAULT_ENGINE

    @Slot(result=str)
    def referencePath(self) -> str:
        # Активный профиль — его reference; иначе общий файл.
        return sp.active_reference()

    @Slot(result=str)
    def voiceInfoText(self) -> str:
        """Что реально уйдёт в TTS: профиль, длительность, отпечаток файла.

        Если два профиля собраны из одних и тех же дублей, их reference
        побайтно совпадает — переключение ничего не меняет на слух. Раньше
        это выглядело как «клон не применяется», поэтому показываем
        отпечаток и прямо говорим о совпадении.
        """
        name = self._active_profile or "по умолчанию"
        path = sp.active_reference()
        if not os.path.exists(path):
            return f"{name}: reference.wav не найден"
        try:
            import soundfile as sf
            dur = float(sf.info(path).duration)
        except Exception:
            dur = 0.0
        md5 = ""
        try:
            import hashlib
            h = hashlib.md5()
            with open(path, "rb") as fh:
                for block in iter(lambda: fh.read(1 << 20), b""):
                    h.update(block)
            md5 = h.hexdigest()[:8]
        except Exception:
            md5 = "?"
        text = f"{name} · {dur:.1f} c · {md5}"
        try:
            for other in sp.list_profiles():
                if other == self._active_profile:
                    continue
                other_ref = sp.profile_reference(other)
                if not os.path.exists(other_ref):
                    continue
                oh = hashlib.md5()
                with open(other_ref, "rb") as fh:
                    for block in iter(lambda: fh.read(1 << 20), b""):
                        oh.update(block)
                if oh.hexdigest()[:8] == md5:
                    # Важнее предупреждение, чем отпечаток: он и так одинаков.
                    text = f"{name} · {dur:.1f} c · копия «{other}»"
                    break
        except Exception:
            pass
        return text

    @Slot(result=bool)
    def hasReference(self) -> bool:
        try:
            return os.path.exists(sp.active_reference())
        except Exception:
            return False

    @Slot(result=str)
    def monitorStatusText(self) -> str:
        """Состояние локального мониторинга: устройство/поток/ошибка."""
        bridge = self.bridge
        if bridge is None:
            return "мост выключен"
        try:
            st = bridge.status()
        except Exception:
            return "мост: нет статуса"
        if not st.get("monitor"):
            return "мониторинг выключен (устройство не выбрано)"
        name = st.get("monitor_name") or f"устройство {st['monitor']}"
        if st.get("monitor_ok"):
            return f"наушники: «{name}»"
        return (f"наушники: «{name}» — ошибка: "
                f"{st.get('monitor_error') or 'поток не открылся'}")

    @Slot(result=str)
    def cableStatus(self) -> str:
        if cable_mod.is_installed():
            return "установлен"
        # Драйвер уже стоит на диске, но устройств в системе нет: по
        # инструкции VB-CABLE после установки нужна перезагрузка. Раньше
        # приложение писало «не установлен» и человек ставил драйвер снова.
        if cable_mod.driver_files_present():
            return "нужна перезагрузка"
        return "не установлен"

    @Slot(result=bool)
    def installCable(self) -> bool:
        ok, msg = cable_mod.download()
        self.statusMessage.emit(msg, "ok" if ok else "err")
        return ok

    def _engineBusy(self) -> bool:
        """Занят ли звук: прерывать поток нельзя."""
        try:
            eng = getattr(self, "_live_engine", None)
            if eng is not None and eng.busy:
                return True
        except Exception:
            pass
        try:
            if self.bridge is not None and self.bridge.status().get("running"):
                return True
        except Exception:
            pass
        return False

    @Slot()
    def refreshAudioDevices(self) -> None:
        """Перечитать звуковые устройства без перезапуска приложения.

        PortAudio запоминает список устройств при старте: кабель,
        установленный при работающем приложении, до перезапуска не виден.
        """
        if self._engineBusy():
            self.statusMessage.emit(
                "сначала останови движок и мост — иначе звук оборвётся", "warn")
            return
        try:
            import sounddevice as sd
            sd._terminate()
            sd._initialize()
        except Exception as exc:  # noqa: BLE001
            self.statusMessage.emit(f"устройства не перечитались: {exc}", "err")
            return
        self._load_devices()
        self.statusMessage.emit(
            f"устройства перечитаны · кабель: {self.cableStatus()}", "ok")

    # ==================================================================
    # ВНУТРЕННЕЕ
    # ==================================================================
    @staticmethod
    def _looks_like_mapper(name: str) -> bool:
        n = (name or "").lower()
        return ("переназначен" in n or "sound mapper" in n
                or "основной драйвер" in n or "primary sound" in n)

    @staticmethod
    def _is_virtual_input(name: str) -> bool:
        low = (name or "").lower()
        return ("cable" in low or "output" in low or "выход" in low
                or "стерео микшер" in low or "stereo mix" in low)

    def _pick_input(self, inputs) -> int | None:
        """Выбрать входной устройство: запомненный микрофон, иначе настоящий микрофон.

        «Переназначение звуковых устр.» / Sound Mapper и виртуальные кабели
        дают тишину или чужой звук — для индикатора уровня они не годятся.
        """
        if not inputs:
            return None

        def name_of(idx: int) -> str:
            return self._device_name(inputs, idx)

        mic_idx, _ = core.recalled_mic()
        if mic_idx is not None and any(n == mic_idx for n, _ in inputs):
            name = name_of(mic_idx)
            if not self._looks_like_mapper(name) and not self._is_virtual_input(name):
                return audiodev.safe_input(mic_idx)

        real = [(i, n) for i, n in inputs
                if not self._looks_like_mapper(n) and not self._is_virtual_input(n)]
        for i, n in real:
            low = n.lower()
            if "микро" in low or "micro" in low or "mic" in low:
                return audiodev.safe_input(i)
        if real:
            return audiodev.safe_input(real[0][0])
        return audiodev.safe_input(inputs[0][0])

    def _device_name(self, dev_list, idx):
        for num, name in dev_list:
            if num == idx:
                return name
        return ""

    def _load_devices(self) -> None:
        try:
            inputs, outputs = hk.list_devices()
        except Exception:
            inputs, outputs = [], []
        old_in, old_out = self._in_device, self._out_device
        self._in_list = inputs
        self._out_list = outputs
        # Refresh не должен сбрасывать выбор пользователя: если устройство
        # всё ещё на месте, оставляем его индекс.
        in_ids = {idx for idx, _ in inputs}
        out_ids = {idx for idx, _ in outputs}
        self._in_device = (old_in if old_in in in_ids
                           else self._pick_input(inputs))
        if old_out in out_ids:
            self._out_device = old_out
        elif outputs:
            self._out_device = outputs[0][0]
        else:
            self._out_device = None
        self.devicesChanged.emit()

    def _load_phrases(self) -> None:
        try:
            lines = core.load_lines()
        except Exception:
            lines = []
        phrases = []
        for ln in lines:
            phrases.append({
                "id": str(ln.get("id", "")),
                "text": str(ln.get("es", "")),
                "ru": str(ln.get("ru", "")),
                "en": str(ln.get("en", "")),
                "ow": str(ln.get("ow", "")),
                "it": str(ln.get("it", "")),
                "cat": str(ln.get("cat", "")),
                "custom": False,
            })
        for ln in self._custom_phrases():
            phrases.append({
                "id": str(ln.get("id", "")),
                "text": str(ln.get("es", "")),
                "ru": str(ln.get("ru", "")),
                "en": "",
                "ow": "",
                "it": "",
                "cat": "custom",
                "custom": True,
            })
        self._phrases = phrases
        self.phraseBankChanged.emit()
        self.phrasesChanged.emit()

    # ------------------------------------------------------------------
    # Файлы настроек и своих фраз (рядом с workspace)
    # ------------------------------------------------------------------
    def _settings_file(self) -> str:
        return os.path.join(sp.workspace(), "ui_settings.json")

    def _persist_migrated_engine(self, engine_id: str) -> None:
        """Записать только tts_engine, сохранив остальные ключи файла.

        Полная перезапись через _save_settings() потеряла бы ключи, которых
        эта версия приложения ещё не знает. Здесь меняется одно поле.
        """
        path = self._settings_file()
        try:
            with open(path, encoding="utf-8") as fh:
                data = json.load(fh)
        except Exception:
            return
        if not isinstance(data, dict) or data.get("tts_engine") == engine_id:
            return
        data["tts_engine"] = engine_id
        try:
            self._atomic_write_json(path, data)
        except Exception:
            pass

    @staticmethod
    def _atomic_write_json(path: str, data) -> None:
        """Запись через временный файл + os.replace.

        Обрыв питания или падение посреди json.dump больше не оставит
        пустой/битый файл настроек: старый остаётся целым.
        """
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)

    def _load_settings(self) -> dict:
        try:
            with open(self._settings_file(), encoding="utf-8") as fh:
                data = json.load(fh)
            return data if isinstance(data, dict) else {}
        except Exception:
            # Битый файл не перезаписываем молча: сохраняем рядом, чтобы
            # можно было разобраться, почему настройки «сбросились».
            try:
                path = self._settings_file()
                if os.path.exists(path) and os.path.getsize(path) > 0:
                    os.replace(path, path + ".corrupt")
            except Exception:
                pass
            return {}

    def _schedule_settings_save(self) -> None:
        """Отложенная запись: жест слайдера не должен делать fsync на шаг.

        Окончательное значение фиксируется на отпускании (QML зовёт
        flushSettings), после 350 мс покоя или при shutdown. Любая другая
        настройка, сохраняемая сразу, тоже сбрасывает ожидающее значение,
        потому что пишет полный снимок состояния.
        """
        self._pending_save = True
        self._save_timer.start()

    def _flush_pending_save(self) -> None:
        if not self._pending_save:
            return
        self._pending_save = False
        self._save_timer.stop()
        self._save_settings()

    @Slot()
    def flushSettings(self) -> None:
        """Записать отложенные настройки слайдера немедленно."""
        self._flush_pending_save()

    def _save_settings(self) -> None:
        # Прямая запись уже содержит актуальные значения слайдеров:
        # отложенная копия больше не нужна.
        self._pending_save = False
        if getattr(self, "_save_timer", None) is not None:
            self._save_timer.stop()
        try:
            self._atomic_write_json(self._settings_file(), {
                    "hints": self._hints_on,
                    "auto_start_engine": self._auto_start,
                    "auto_start_explicit": self._auto_start_explicit,
                    "fullscreen": self._fullscreen,
                    "voice_volume": self._voice_volume,
                    "cable_mic": self._cable_mic,
                    "cable_mic_v": 1,
                    "monitor_device": self._monitor_device,
                    "outgoing_on": self._outgoing_on,
                    "auto_download": self._auto_download,
                    "mode": self._mode,
                    "src_lang": self._src_lang,
                    "defaults_v": 2,
                "hotkey": self._hotkey,
                "hotkeys_pref": self._hotkeys_pref,
                "hotkeys_on": self._hotkeys_on,
                "bridge_on": self._bridge_on,
                "incoming_on": self._incoming_on,
                    "incoming_volume": self._incoming_volume,
                    "target_lang": self._target_lang,
                    "peer_lang": self._peer_lang,
                    "incoming_lang": self._incoming_lang,
                    "asr_model": self._asr_model,
                    "tts_engine": self._tts_engine,
                    "hardware_profile": self._hardware_profile,
                    "setup_done": self._setup_done,
                    # оформление движения и звуки интерфейса
                    "motion_enabled": self._motion_enabled,
                    "motion_mode": self._motion_mode,
                    "motion_speed": self._motion_speed,
                    "background_effects": self._background_effects,
                    "ui_sounds": self._ui_sounds,
                    "ui_sound_volume": self._ui_sound_volume,
                    "ui_sounds_muted": self._ui_sounds_muted,
                })
        except Exception:
            pass

    def _custom_file(self) -> str:
        return os.path.join(sp.workspace(), "custom_phrases.json")

    def _custom_phrases(self) -> list:
        try:
            with open(self._custom_file(), encoding="utf-8") as fh:
                data = json.load(fh)
            return data if isinstance(data, list) else []
        except Exception:
            return []

    def _save_custom_phrases(self, items: list) -> None:
        try:
            self._atomic_write_json(self._custom_file(), items)
        except Exception as exc:
            self.statusMessage.emit(f"не сохранилось: {exc}", "err")

    def _pick_monitor_device(self) -> int | None:
        """Наушники для перевода: явный выбор или устройство по умолчанию.

        Кабель в качестве монитора не годится: тогда перевод снова уходит
        в игру, а не в уши. Поэтому проверяем имя и индекс.
        """
        render = self._out_device
        if self._monitor_device >= 0:
            dev = int(self._monitor_device)
            return None if dev == render else dev
        names = {i: n for i, n in self._out_list}
        try:
            import sounddevice as sd
            default_out = int(sd.default.device[1])
        except Exception:
            default_out = None
        if default_out is not None and default_out != render \
                and not hk.is_virtual_cable(names.get(default_out, "")):
            return default_out
        for idx, name in self._out_list:
            if idx != render and not hk.is_virtual_cable(name):
                return idx
        return None

    def _start_bridge(self) -> None:
        import mic_bridge as mb
        render_idx = self._out_device
        mic_idx = self._in_device
        if render_idx is None:
            self.statusMessage.emit("сначала выбери устройство вывода", "err")
            return
        monitor_dev = self._pick_monitor_device()
        render_name = next((n for i, n in self._out_list if i == render_idx), "")
        # Микрофон пускаем в вывод ТОЛЬКО если это подтверждённый виртуальный
        # кабель. Иначе он ушёл бы в наушники/динамики — «слышу себя сразу».
        passthrough = bool(self._cable_mic) and hk.is_virtual_cable(render_name)
        try:
            self.bridge = mb.MicBridge(
                mic_device=mic_idx, render_device=render_idx,
                mic_gain=1.0 if passthrough else 0.0,
                # Звук в кабель — по ползунку «Перевод в кабеле»,
                # в наушники — по «Перевод в наушниках».
                phrase_gain=max(0.0, min(2.0, self._voice_volume / 100.0)),
                monitor_device=monitor_dev,
                monitor_gain=max(0.0, min(1.5, self._incoming_volume / 100.0)))
            self.bridge.start()
            # Стартовое состояние MicBridge — заглушка включена. Снимаем её
            # только для подтверждённого кабеля; _duck_timer дальше будет
            # приглушать микрофон на время перевода.
            if passthrough:
                self.bridge.set_duck(False)
            self._bridge_on = True
            # Важно: движок должен видеть тот же мост, иначе перевод
            # уходит в локальный OutputStream (кабель) и вообще не
            # попадает в наушники, а заглушка микрофона не работает.
            eng = getattr(self, "_live_engine", None)
            if eng is not None:
                try:
                    eng.bridge = self.bridge
                except Exception:
                    pass
            self.bridgeStateChanged.emit(self._bridge_on)
            st = self.bridge.status()
            eng = getattr(self, "_live_engine", None)
            if monitor_dev is None:
                self.statusMessage.emit(
                    "мост запущен, но наушники для мониторинга не выбраны: "
                    "исходящий перевод слышен только в кабеле", "warn")
                if eng is not None:
                    try:
                        eng.logLine.emit(
                            "мониторинг в наушники выключен: нет устройства")
                    except Exception:
                        pass
            elif not st.get("monitor_ok"):
                self.statusMessage.emit(
                    "мост запущен, но наушники не открылись: "
                    + (st.get("monitor_error") or "нет устройства"), "warn")
                if eng is not None:
                    try:
                        eng.logLine.emit(
                            "наушники не открылись: "
                            + (st.get("monitor_error") or "нет устройства"))
                    except Exception:
                        pass
            else:
                self.statusMessage.emit("мост запущен", "ok")
        except Exception as exc:
            self.bridge = None
            self._bridge_on = False
            self.bridgeStateChanged.emit(False)
            self.statusMessage.emit(f"мост не запустился: {exc}", "err")

    def _stop_bridge(self) -> None:
        eng = getattr(self, "_live_engine", None)
        if eng is not None:
            try:
                eng.bridge = None
            except Exception:
                pass
        if self.bridge is not None:
            try:
                self.bridge.stop()
            except Exception:
                pass
        self.bridge = None
        self._bridge_on = False
        self.bridgeStateChanged.emit(False)
        self.statusMessage.emit("мост остановлен", "info")

    def _auto_route(self) -> tuple[bool, str]:
        """Выбрать кабель/устройства автоматически (как Studio._auto_route)."""
        try:
            outs = self._out_list
            ins = self._in_list
        except Exception:
            return False, "нет списка устройств"
        render = None
        for num, name in outs:
            if hk.is_virtual_cable(name):
                render = num
                break
        if render is None and outs:
            render = outs[0][0]
        mic = self._in_device
        if mic is None and ins:
            mic = ins[0][0]
        self._out_device = render
        self._in_device = mic
        self.devicesChanged.emit()
        return True, "маршрут выбран"

    def _poll_ptt_release(self) -> None:
        """Отпускание push-to-talk: WM_HOTKEY о нём не сообщает."""
        if not self._ptt_active:
            return
        if not self._hotkeys_on:
            self._ptt_active = False
            return
        try:
            still = hk.combo_pressed(self._hotkey)
        except Exception:
            still = False
        if not still:
            self._ptt_active = False
            with self._hk_lock:
                self._hk_queue.append("live:ptt:up")

    def _poll(self) -> None:
        """Опрос очереди хоткеев (замена tk mainloop + after)."""
        with self._hk_lock:
            if not self._hk_queue:
                return
            actions = self._hk_queue[:]
            self._hk_queue.clear()
        for action in actions:
            self._do_hotkey(action)

    def _enqueue_hotkey(self, action: str) -> None:
        """Callback из потока-читателя хоткеев: только в очередь."""
        with self._hk_lock:
            self._hk_queue.append(action)

    def _do_hotkey(self, action: str) -> None:
        eng = getattr(self, "_live_engine", None)
        if eng is None:
            self.statusMessage.emit(f"хоткей: {action} (движок не подключён)",
                                    "warn")
            return
        if action == "live:ptt:down":
            if self._ptt_active:
                return
            self._ptt_active = True
            eng.pressToTalk()
            return
        if action == "live:ptt:up":
            # _poll_ptt_release уже сбросил флаг — отпускание всё равно
            # должно дойти до движка.
            self._ptt_active = False
            eng.releaseToTalk()
            return
        self.statusMessage.emit(f"хоткей: {action}", "info")

    def _tick_status(self) -> None:
        """Периодическая проверка состояния (место для расширения)."""
        pass

    def _refresh_vram(self) -> None:
        """Прочитать VRAM/имя GPU через nvidia-smi (тихо, без консоли)."""
        if os.name != "nt":
            return
        try:
            import subprocess
            flags = 0x08000000  # CREATE_NO_WINDOW
            proc = subprocess.run(
                ["nvidia-smi", "--query-gpu=memory.used,memory.total,name",
                 "--format=csv,noheader,nounits"],
                capture_output=True, text=True, timeout=3,
                creationflags=flags)
            first = (proc.stdout or "").strip().splitlines()
            if not first:
                return
            parts = [p.strip() for p in first[0].split(",")]
            used = int(float(parts[0]))
            total = int(float(parts[1]))
            name = parts[2] if len(parts) > 2 else ""
        except Exception:
            return

        if (used, total, name) == (self._vram_used, self._vram_total, self._gpu_name):
            return
        self._vram_used = used
        self._vram_total = total
        self._gpu_name = name
        self.vramChanged.emit()

    # ==================================================================
    # ЖИЗНЕННЫЙ ЦИКЛ
    # ==================================================================
    def shutdown(self) -> None:
        """Аккуратно остановить всё при закрытии окна."""
        # Недописанное значение слайдера не теряется при выходе.
        try:
            self._flush_pending_save()
        except Exception:
            pass
        self._poll_timer.stop()
        self._ptt_timer.stop()
        self._status_timer.stop()
        self._vram_timer.stop()
        self._mic_timer.stop()
        try:
            self.stopMicMeter()
        except Exception:
            pass
        try:
            self.hotkeys.unregister_all()
        except Exception:
            pass
        self._stop_bridge()
        try:
            self.recorder.stop()
        except Exception:
            pass