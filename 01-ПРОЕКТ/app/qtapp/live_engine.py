"""Headless-движок живого перевода для Qt-интерфейса.

Что делает: поднимает процесс-движок (`tools/live_translate.py`) через
существующий `live_client.LiveTranslator`, гоняет микрофон через
`mic_bridge.MicBridge` и отправляет PCM на перевод. Ничего не дублирует —
только связывает существующие модули и отдаёт события в Qt.

Tkinter не используется. Вместо `root.after` — Qt-сигналы.

Связь с QML: QML вызывает слоты (`start`, `stop`, `pushToTalk`,
`setContinuous`, `setLang`...), а события приходят сигналами
(`stateChanged`, `textReady`, `levelChanged`, `logLine`).
"""

from __future__ import annotations

import base64
import os
import queue
import threading
import time
import weakref

import numpy as np
from PySide6.QtCore import QObject, Signal, Slot, Property, QTimer

import studio_paths as sp
import studio_core as core
import live_client as lc
import licensing as lic
import audiodev
import diagnostics as app_diag
import playback_metrics
import playback_ack
import audio_queue

SR_REC = 44100
BLOCK_SEC = 0.05
SILENCE_END = 0.6
MIN_SPEECH = 0.35
# Исходящая речь режется на сегменты: по паузе, а если её нет —
# принудительно. Было 25 с, и непрерывный монолог разваливался на
# «пару фраз»: первый перевод начинался только на 25-й секунде, а
# между кусками собеседник слышал тишину (замер: 60 с монолога —
# 3 фразы, первая на 25-й секунде). 10 с даёт первый перевод на
# 10-й секунде и 6 фраз за минуту почти без провалов.
MAX_SEG = 9.0
# Принудительная нарезка по MAX_SEG не должна разрезать слово. В хвосте
# сегмента ищем самое тихое место и режем там, а остаток оставляем в
# буфере следующего сегмента: границы в тишине, речь не теряется.
MAX_SEG_SEARCH = 1.5
MIN_SEG_KEEP = 1.5
# Ограниченная очередь исходящих фраз. Переполнение НЕ выбрасывает
# самую старую фразу (это была прямая потеря части длинной речи):
# соседние сегменты одной реплики склеиваются, пока длина ≤ MAX_MERGE_SEC.
MAX_QUEUE = 8
MAX_MERGE_SEC = 24.0
# Порог обнаружения речи. Раньше здесь стоял абсолютный 0.006 (−44 dBFS)
# плюс требование «громких блоков» относительно него: тихая, но чистая
# речь порог не превышала, и фраза целиком не доходила до Whisper (замер
# в Documentation/INVESTIGATIONS/MICROPHONE_INPUT_QUALITY.md). Теперь
# порог считается от шума комнаты, а абсолютный уровень только страхует
# от нуля.
ABS_SPEECH = 0.0012      # −58 dBFS — ниже этого речь не бывает
DETECT_RATIO = 2.5       # речь = в 2,5 раза громче шума комнаты
NOISE_HISTORY = 600      # 30 с блоков по 50 мс: 10-й процентиль = шум
# Сколько ждать перевод после отпускания PTT, прежде чем вернуть русский.
HOLD_MAX_WAIT = 20.0
# Сколько GUI ждёт хоть одного события от живого движка, прежде чем
# записать подозрение на зависание (модели могут грузиться долго, поэтому
# таймаут не меньше полуминуты).
PING_INTERVAL = 5.0
PING_TIMEOUT = 20.0
OP_STALL_SECONDS = 180.0
LOAD_STALL_SECONDS = 900.0
# Опрос очереди событий движка. В простое хватает 100 мс, но пока идёт
# операция, каждый чанк TTS ждёт таймера: при 100 мс это до 100 мс на
# событие — заметно, когда цель по задержке первого звука < 1 с.
POLL_IDLE_MS = 100
POLL_BUSY_MS = 15
_LOAD_CMDS = ("load", "models_load")
_LONG_CMDS = _LOAD_CMDS + ("translate", "speak", "incoming_speak",
                           "peer", "model_download", "pack_install")

# Сегментация звука собеседника (системный звук через loopback).
# 0.8 с — «речь закончилась», но реплику в движок ещё не отдаём: на
# границе придаточного пауза часто ~0,9 с, и раньше каждое придаточное
# уходило отдельной репликой. Перевод такого огрызка теряет контекст
# («переводит первую, потом вторую, третью часть»). Отдаём после
# PEER_JOIN_END тишины: если человек продолжает мысль — остаётся одна фраза.
#
# Окно — компромисс: оно добавляет столько же задержки каждой фразе, а
# склейка даёт всего +0,012 chrF (замер tools/check_phrase_split.py).
# Замер tools/check_join_window.py (18 своих записей): окно 1,0 с рвёт
# реплику с паузой 0,9 с в 1 случае из 18, окно 1,3 с — ни в одном;
# зато каждая фраза отдаётся на 0,3 с раньше. Настраивается без
# пересборки: AURALOOM_PEER_JOIN_END (0,4–3,0 с).
PEER_JOIN_END = min(3.0, max(0.4, float(os.environ.get(
    "AURALOOM_PEER_JOIN_END", "1.0"))))
PEER_MIN_SPEECH = 0.45
PEER_MAX_SEG = 18.0
# Куски отправки звука собеседника в движок (сек).
# Это только транспорт (одна огромная строка JSON терялась на Windows):
# части склеиваются в движке обратно в одну фразу.
PEER_SEND_CHUNK = 5.0

# Кандидаты частоты для входящего выхода, когда устройство не умеет
# частоту источника (lc.SR_TTS = 24 кГц). Первым пробуется фактическая
# частота уже открытого потока, затем частота устройства по умолчанию из
# sounddevice, затем источник и эти распространённые частоты. Жёстко
# зашитой «всегда 48 кГц» нет: что реально поддерживает устройство,
# решает аудиостек.
INCOMING_RATE_CANDIDATES = (48000, 44100, 32000, 16000)
# Не пытаться открыть входящий выход чаще, чем раз в N секунд после ошибки.
INCOMING_RETRY_SEC = 3.0
# Держать поток открытым столько секунд тишины между чанками, чтобы не
# переоткрывать устройство на каждый чанк.
INCOMING_IDLE_CLOSE_SEC = 2.0
# ACK воспроизведения (Stage 3, M1): период отправки и порция за тик.
# ACK - только телеметрия: при занятом движке события копятся (последнее на
# запрос) и не пишутся в stdin, чтобы не блокировать GUI на полном канале.
ACK_INTERVAL_SEC = 0.2
ACK_BATCH = 4

# Пределы PCM-очередей воспроизведения (Stage 3, M1.1, R-06). Не только
# элементы, а длительность (главный предел), байты (производное: 4 байта на
# float32-кадр) и возраст чанка.
#   * MAX_SEG движка - 9-10 с; входящих фраз в работе максимум 3
#     (incoming jobs) плюс играющая - это ~40 с;
#   * 60 с - 1,5x запас: обычная сессия никогда не достигает предела;
#   * 60 с при 48 кГц = 2 880 000 кадров = 11,52 МБ (24 кГц - 5,76 МБ);
#   * допустимая задержка прослушивания - 60 с; глубже слушатель уже
#     безнадёжно отстал, и честнее явная ошибка, чем безграничная память;
#   * 4096 элементов страхует от потока микрочанков, 120 с возраста -
#     от «зависшего» потребителя: такой чанк уже не нужен.
PLAYBACK_QUEUE_MAX_MS = 60000.0
PLAYBACK_QUEUE_MAX_ITEMS = 4096
PLAYBACK_QUEUE_MAX_AGE_SEC = 120.0
PLAYBACK_QUEUE_HIGH = 0.75
PLAYBACK_QUEUE_LOW = 0.50
# Синтез ждёт места не дольше этого (вне аудио-колбэка): при переполнении
# операция завершается ЯВНОЙ ошибкой, а не молчаливой потерей чанка.
PCM_PUSH_WAIT_SEC = 0.1


class LiveEngine(QObject):
    """Управление живым переводом без UI-зависимостей."""

    # ---- сигналы в QML ----
    stateChanged = Signal(str)               # STOPPED/LOADING/READY/ERROR
    textReady = Signal(str, str, str)        # ru, es, tone
    peerTextReady = Signal(str, str, str)    # src, ru, es
    levelChanged = Signal(float)             # 0..1 уровень микрофона
    logLine = Signal(str)
    errorMessage = Signal(str)
    busyChanged = Signal(bool)
    translationStarted = Signal()
    translationFinished = Signal()
    capturedAudio = Signal(float)            # длительность захваченного аудио, сек
    captureChanged = Signal(bool)            # захват речи игроков вкл/выкл
    continuousChanged = Signal(bool)         # непрерывный режим вкл/выкл
    incomingChanged = Signal()               # входящая озвучка: вкл/выкл/громкость
    incomingLangChanged = Signal()           # язык входящего перевода
    outgoingChanged = Signal()               # исходящий перевод вкл/выкл
    lastPhraseChanged = Signal()             # последняя реплика (оригинал+перевод)
    incomingActiveChanged = Signal(bool)     # сейчас играет входящий перевод
    peerLangChanged = Signal()
    peerLevelChanged = Signal(float)
    modelsChanged = Signal()                 # установленные модели ASR/TTS/MT
    autoDownloadChanged = Signal()
    packageChanged = Signal()                # статус загрузки языкового пакета
    catalogChanged = Signal()                # каталог моделей
    catalogStatusChanged = Signal()          # текст «обновляю/обновлён»
    packsChanged = Signal()                  # языковые пакеты
    downloadsChanged = Signal()              # прогресс загрузок
    modelInstalled = Signal(str)             # модель установлена (id) — для звука/подтверждения
    modelsLoadedChanged = Signal()           # модели в памяти движка
    ttsChanged = Signal()                    # выбранный TTS-движок
    ttsStateChanged = Signal()               # TTS: STOPPED/LOADING/WARMING/READY/ERROR
    ttsError = Signal(str)                   # ошибка TTS: не ошибка движка
    warning = Signal(str)                    # ошибка команды: движок жив
    hardwareProfileChanged = Signal()        # профили производительности
    peerLangInfoChanged = Signal()           # определённый язык собеседника
    modeChanged = Signal()                   # режим fast/balanced/quality/manual
    peerPartialChanged = Signal()            # промежуточное распознавание
    monitorChanged = Signal()                # состояние монитора в наушники
    metricsChanged = Signal()                # метрики последней реплики

    def __init__(self, parent=None) -> None:
        super().__init__(parent)

        # --- движок (subprocess) ---
        self._translator: lc.LiveTranslator | None = None
        self._state = "STOPPED"
        self._error = ""
        self._ready = False
        self._loading = False
        self._busy = False

        # --- устройства ---
        self._mic_idx: int | None = None
        self._out_idx: int | None = None

        # --- режим PTT («зажать») ---
        self._hold_on = False
        self._hold_wait_play = False
        self._hold_release_at = 0.0

        # --- непрерывный режим ---
        self._cont_on = False
        self._cont_buf: list[np.ndarray] = []
        self._cont_silence = 0.0
        self._cont_has_speech = False
        self._noise = ABS_SPEECH * 0.5
        self._diag = None
        self._rms_history: list[float] = []
        self._smooth: list[float] = []
        self._strong_blocks = 0

        # --- воспроизведение (когда моста нет) ---
        self._play_stream = None
        # Ограниченная очередь (длительность/элементы/возраст), а не список:
        # переполнение TTS-аудио - явная ошибка, не тихая потеря (R-06).
        self._play_queue = audio_queue.BoundedPcmQueue(
            "playback_out", PLAYBACK_QUEUE_MAX_MS, lc.SR_TTS,
            max_items=PLAYBACK_QUEUE_MAX_ITEMS,
            max_age_sec=PLAYBACK_QUEUE_MAX_AGE_SEC,
            high_watermark=PLAYBACK_QUEUE_HIGH,
            low_watermark=PLAYBACK_QUEUE_LOW)
        self._play_lock = threading.Lock()
        self._playing = False
        self._play_overflow = 0
        self._play_stale = 0
        # Диагностика воспроизведения (Stage 3, шаг 1): только счётчики.
        # Единый источник played offsets — аудио-колбэк устройства.
        self.metrics = playback_metrics.PlaybackMetrics()
        self.metrics.ledger("playback_out")
        self.metrics.ledger("incoming_out", lc.SR_TTS)
        # ACK воспроизведения: превращает подтверждённые записи ledger в
        # аддитивные события для движка. Только GUI-поток, никогда колбэк.
        self._ack_hub = playback_ack.AckHub(clock=time.monotonic)
        self._ack_next_at = 0.0
        self._ack_engine_gen = -1
        self._ack_sent = 0
        self._ack_dropped = 0
        # Частота, на которой реально открылся выход. Кабель VB-Audio в
        # WASAPI не умеет 24 кГц — раньше открытие падало молча и перевод
        # после первой фразы просто исчезал.
        self._play_sr = 0
        self._play_note = ""
        self._bridge_note = ""
        self._bridge_check = 0.0
        self._bridge_dropped = 0

        # --- очередь на перевод ---
        self._queue: list[tuple[np.ndarray, int]] = []
        self._queue_lock = threading.Lock()
        # Тяжёлая обработка сегмента (обрезка, шумоподавление, диагностика,
        # base64 и запись в stdin движка) не должна идти в аудио-колбэке
        # PortAudio: там допустимы только копление и VAD. Колбэк кладёт
        # сегмент в очередь, обработчик забирает его в отдельном потоке.
        self._seg_queue: queue.Queue = queue.Queue(maxsize=8)
        self._seg_worker: threading.Thread | None = None
        self._seg_thread_lock = threading.Lock()
        self._seg_dropped = 0
        # Исходящие сегменты, забранные воркером, но ещё не дошедшие до
        # очереди перевода (учитываются в ducking, Stage 5.3).
        self._out_seg_pending = 0
        # Один проход _pump_queue за раз: его вызывают и GUI-поток, и воркер.
        self._pump_guard = threading.Lock()

        # --- вход ---
        self._stream = None
        self._cap_sr = SR_REC
        self._mic_label = ""

        # --- захват звука собеседников ---
        self._loopback = None
        self._capture_on = False
        self._peer_level = 0.0

        # --- сегментация звука собеседника (loopback -> фразы) ---
        self._peer_buf: list[np.ndarray] = []
        self._peer_sr = 48000
        self._peer_silence = 0.0
        self._peer_speech = False
        self._peer_strong = 0
        self._peer_noise = 0.004
        self._peer_rms: list[float] = []
        # Сколько секунд loopback выброшено гейтом, пока играла наша русская
        # озвучка: это прямо измеряет подозреваемую потерю входящих фраз.
        self._peer_gate_dropped_s = 0.0
        self._peer_gate_note_t = 0.0
        # Окно тишины перед отдачей реплики (сек); можно менять на лету.
        self._peer_join_end = PEER_JOIN_END
        # Номер отправляемой реплики: куски разных фраз не склеиваются,
        # даже если последний кусок предыдущей потерялся в дороге.
        self._peer_phrase = 0

        # --- входящий перевод: озвучка на выбранном языке в наушники ---
        self._incoming = None
        self._incoming_on = False
        self._incoming_lang = "ru"
        self._incoming_volume = 1.0
        self._incoming_active = False
        self._incoming_seq = 0
        # Сколько входящих фраз принято движком и ещё не завершено:
        # incoming_done приходит на каждую, а блокировка захвата и
        # watchdog должны сниматься только после последней (NA-02).
        self._incoming_pending = 0
        # R-06: очередь ограничена длительностью/элементами/возрастом.
        # Политика TTS: при переполнении продюсер ждёт (вне аудио-колбэка),
        # а при неудаче операция завершается явной ошибкой.
        self._incoming_q = audio_queue.BoundedPcmQueue(
            "incoming_out", PLAYBACK_QUEUE_MAX_MS, lc.SR_TTS,
            max_items=PLAYBACK_QUEUE_MAX_ITEMS,
            max_age_sec=PLAYBACK_QUEUE_MAX_AGE_SEC,
            high_watermark=PLAYBACK_QUEUE_HIGH,
            low_watermark=PLAYBACK_QUEUE_LOW)
        # Отмена освобождает продюсера, ждущего места в очереди.
        self._incoming_cancel = threading.Event()
        self._incoming_overflow = 0
        self._incoming_stale = 0
        self._incoming_stream = None
        self._incoming_playing = False
        self._incoming_lock = threading.Lock()
        # Drain-поток входящего воспроизведения: weakref + событие остановки,
        # чтобы поток не продлевал жизнь QObject (R-03).
        self._incoming_drain_thread = None
        self._incoming_drain_stop = None
        # Фактическая частота и устройство открытого входящего выхода.
        # Источник PCM всегда lc.SR_TTS; если устройство не умеет 24 кГц,
        # поток открывается на поддерживаемой частоте, а очередь
        # ресемплится туда (с сохранением фазы между чанками).
        self._incoming_sr = 0
        self._incoming_dev = None
        self._incoming_opening = False
        self._incoming_retry_at = 0.0
        self._incoming_note = ""
        self._incoming_check = 0.0
        self._incoming_carry = 0.0
        # Номер, ниже которого чанки входящей озвучки уже не нужны
        # (остановка/выключение). Раньше сравнивалось на равенство с
        # последней репликой, и звук предыдущего куска выбрасывался, как
        # только начиналась следующая: текст в истории есть, озвучки нет.
        self._incoming_floor = 0
        # request_id текущего входящего чанка (для диагностики воспроизведения).
        self._incoming_request_id = ""
        # Последний seq, отброшенный floor-проверкой: диагностика один раз
        # на реплику, а не на каждый её чанк.
        self._last_rejected_incoming = -1
        # Устройство для входящего перевода (наушники). None = системное по
        # умолчанию; в кабель (virtual mic) входящий звук не идёт никогда.
        self._monitor_idx: int | None = None

        # --- установленные модели (приходят из движка командой models) ---
        self._asr_models: list[dict] = []
        self._asr_model = ""
        # Выбранная и реально загруженная ASR - разные факты.
        self._asr_active = ""
        self._tts_models: list[dict] = []
        self._tts_model = ""
        # Выбор пользователя и реально работающий движок — разные вещи.
        # Раньше события движка (catalog/models) перезаписывали _tts_engine,
        # и «Выбрана» откатывалась к старому движку сразу после клика.
        self._tts_engine = lic.DEFAULT_ENGINE
        self._tts_active = ""
        self._tts_state = "STOPPED"
        self._tts_error = ""
        # Режимы генерации, которые backend РЕАЛЬНО реализует (full, prefix).
        # Источник - событие движка; без него честный минимум - full.
        self._tts_mode = "full"
        self._tts_modes: list[str] = ["full"]
        self._mt_info: list[dict] = []
        self._mt_active_lang = ""
        # Профили производительности: каталог приходит из движка
        # (auraloom_stream.profiles), а «активно» - только после применения.
        self._hw_profiles: list[dict] = []
        self._hw_machine: dict = {}
        self._hw_available: list[str] = []
        self._hw_selected = "auto"
        self._hw_active = ""
        self._hw_resolved = ""
        self._hw_steps: list[dict] = []
        self._hw_error = ""
        # Мастер первого запуска: что скачать, когда движок поднимется.
        # Моделей на диске ещё нет, поэтому команду нельзя отправить до boot.
        self._setup_pending: tuple[str, str] | None = None

        # --- индикатор уровня (ставится извне) ---
        self.recorder = None
        # уровень с открытого входа живого режима (0..1)
        self._level = 0.0
        # громкость синтеза в кабель/динамики (1.0 = 100 %)
        self._volume = 1.0
        self._signals_bound = False

        # --- язык перевода ---
        self._lang_code = "es"
        self._peer_lang = "auto"
        self._liveliness = 2
        # язык пользователя (источник исходящего перевода)
        self._src_lang = "ru"
        self._src_langs: list[dict] = []
        # исходящий канал можно выключить независимо от входящего
        self._outgoing_on = True
        # автоскачивание языковых пакетов (по умолчанию ВЫКЛЮЧЕНО)
        self._auto_download = False
        self._package_status = ""
        # Прогресс конкретного языкового пакета: код -> {state, percent, mb,
        # expected_mb, speed, model, message}. Общий packageStatus раньше
        # был единственным местом, где виделась загрузка.
        self._pack_downloads: dict[str, dict] = {}
        # Model Manager / языковые пакеты
        self._catalog: list = []
        self._catalog_status: str = ""
        self._packs: list = []
        self._downloads: dict = {}
        # Запросы, остановленные кнопкой «Пауза»: движок присылает CANCELLED,
        # но карточка должна остаться в «Пауза» с кнопкой «Продолжить».
        self._paused: set = set()
        self._download_error = ""
        # Прогресс всей загрузки (события download_run): без него процент
        # считался только по «живым» моделям и падал в ноль между ними.
        self._dl_total = 0
        self._dl_done = 0
        self._dl_seen: dict = {}
        self._dl_busy = False
        self._models_loaded = False
        self._peer_confirmed = ""
        self._peer_prob = 0.0
        self._peer_reason = ""
        self._mode = "balanced"
        self._mode_info = ""
        self._peer_partial = ""
        # Последние пары «оригинал собеседника -> перевод»: без них в отчёте
        # видно только счётчики, и разобрать «перевёл не туда» невозможно.
        self._recent_pairs: list[tuple[str, str, str]] = []
        self._metrics: dict = {}
        # Диагностика: текущая операция для аудиовывода и защита от
        # повторной записи того же исхода.
        self._diag_audio_op = ""
        self._diag_audio_done = ""
        self._engine_env: dict = {}
        # Операция захвата: создаётся на нажатии PTT, чтобы открытие
        # микрофона и первые кадры попали в тот же op_id, что ASR/MT.
        self._capture_op = ""
        self._cap_frames = 0
        self._cap_rms = 0.0
        self._cap_peak = 0.0
        self._cap_opened = False
        self._cap_rate = 0
        self._cap_first_frame = False
        # Мониторинг процесса и IPC: последнее событие и признак зависания.
        self._last_ipc_ts = 0.0
        self._last_stage = ""
        self._process_exit_reported = ""
        # Один ограниченный автоперезапуск движка после неожиданного выхода:
        # без него GUI навсегда оставался в ERROR с TTS «SELECTED».
        self._recover_attempts = 0
        self._last_engine_error = ""
        # Ping/pong доказывает отзывчивость ИМЕННО основного IPC-цикла.
        self._ping_seq = 0
        self._ping_sent_ts = 0.0
        self._ping_out_since = 0.0
        self._pong_ts = 0.0
        self._active_cmd = ""
        self._cmd_started_ts = 0.0
        self._last_progress_ts = 0.0
        self._loop_hung_reported = False
        self._stall_reported = ""
        self._send_error_seen = ""
        # Какой операции принадлежит стартующее воспроизведение.
        self._playback_op = ""
        # Отложенное подтверждение звука через мост: ждём роста
        # played_frames, а не только приёма в очередь.
        self._bridge_op = ""
        self._bridge_frames0 = 0
        self._dropped = 0
        self._cancelled = 0
        # Последние строки таймингов фраз (для отчёта и диагностики).
        self._timings: list[str] = []
        # накопление для промежуточного распознавания
        self._peer_acc = 0.0
        self._peer_partial_acc = 0.0
        self._peer_partial_t = 0.0
        # последние реплики для показа оригинала и перевода
        self._last_out: tuple[str, str] = ("", "")
        self._last_in: tuple[str, str] = ("", "")
        # перевод неполный (часть предложений не дошла) — для пометки в UI
        self._last_partial = False
        # сколько сегментов доставлено из сколько — «переведено N из M»
        self._last_counts: tuple[int, int] = (0, 0)

        # --- повтор из истории переводов ---
        self._replay_seq = 0

        # --- Qt-таймеры ---
        self._poll_timer = QTimer(self)
        self._poll_timer.setInterval(POLL_IDLE_MS)
        self._poll_timer.timeout.connect(self._poll)

        self._hold_timer = QTimer(self)
        self._hold_timer.setInterval(50)
        self._hold_timer.timeout.connect(self._check_hold)

        self._level_timer = QTimer(self)
        self._level_timer.setInterval(100)
        self._level_timer.timeout.connect(self._emit_level)

        # Русский в кабеле идёт, пока говорит человек, и глохнет ровно
        # на время перевода (и PTT, и непрерывный режим).
        self._duck_timer = QTimer(self)
        self._duck_timer.setInterval(60)
        self._duck_timer.timeout.connect(self._update_duck)
        # R-03: таймер запускается только на время работы движка
        # (start()) и останавливается в stop()/shutdown(). Постоянно
        # активный таймер у брошенного тестом LiveEngine продолжал
        # генерировать QTimerEvent в уже освобождённые QObject.
        # Последнее применённое состояние заглушки: в диагностику пишем
        # только переходы, а не 16 строк в секунду.
        self._duck_state = None
        self._monitor_note = ""

        # Страховка: если движок не пришлёт incoming_done, снимаем блокировку
        # входящего перевода, чтобы захват собеседника не залип.
        self._watchdog = QTimer(self)
        self._watchdog.setSingleShot(True)
        self._watchdog.setInterval(30000)
        self._watchdog.timeout.connect(self._incoming_timeout)

        # ссылка на мост (ставит AppState)
        self.bridge = None
        self._state_obj = None

    # ==================================================================
    # СВОЙСТВА
    # ==================================================================
    @Property(str, notify=stateChanged)
    def state(self) -> str:
        return self._state

    @Property(bool, notify=busyChanged)
    def busy(self) -> bool:
        return self._busy

    @Property(bool, notify=stateChanged)
    def ready(self) -> bool:
        return self._ready

    @Property(str, notify=errorMessage)
    def error(self) -> str:
        return self._error

    @Property(bool, notify=captureChanged)
    def captureOn(self) -> bool:
        return self._capture_on

    @Property(bool, notify=outgoingChanged)
    def outgoingOn(self) -> bool:
        """Включён ли исходящий перевод (речь пользователя -> собеседник)."""
        return self._outgoing_on

    @Property(bool, notify=continuousChanged)
    def continuousOn(self) -> bool:
        """Идёт ли непрерывный захват микрофона (не PTT)."""
        return self._cont_on

    @Property(bool, notify=autoDownloadChanged)
    def autoDownload(self) -> bool:
        """Разрешено ли движку скачивать недостающие пакеты."""
        return self._auto_download

    @Property(str, notify=packageChanged)
    def packageStatus(self) -> str:
        return self._package_status

    # ---------- Model Manager ----------
    @Property("QVariantList", notify=catalogChanged)
    def catalog(self):
        """Каталог моделей: метаданные + состояние установки."""
        return self._catalog

    @Property("QVariantList", notify=packsChanged)
    def packs(self):
        """Языковые пакеты: что установлено, чего не хватает."""
        return self._packs

    @Property("QVariantMap", notify=downloadsChanged)
    def downloads(self):
        """Текущие загрузки: id модели -> {state, percent, label, message}."""
        return self._downloads

    @Property(int, notify=downloadsChanged)
    def downloadPercent(self) -> int:
        """Прогресс всей загрузки, %, без падений между моделями.

        Модели качаются по очереди, поэтому «среднее по активным» падало в
        ноль на каждой новой. Здесь считаются и уже закрытые модели (100%).
        """
        if self._dl_total <= 0:
            return 0
        done = self._dl_done * 100
        part = sum(int(v) for v in self._dl_seen.values())
        return max(0, min(100, int((done + part) / self._dl_total)))

    @Property(bool, notify=downloadsChanged)
    def downloadBusy(self) -> bool:
        """Идёт ли загрузка (включая промежутки между моделями и старт движка)."""
        return self._dl_busy or self._setup_pending is not None

    @Property(str, notify=downloadsChanged)
    def downloadText(self) -> str:
        """Человеческая строка о ходе загрузки для мастера настройки."""
        parts = []
        for item in list(self._downloads.values())[:3]:
            if not isinstance(item, dict):
                continue
            name = item.get("label") or item.get("id") or "модель"
            percent = int(item.get("percent", 0) or 0)
            mb = float(item.get("mb", 0) or 0)
            expected = float(item.get("expected_mb", 0) or 0)
            line = f"{name}: {percent}%"
            if expected:
                line += f" ({mb:.0f} из {expected:.0f} МБ)"
            parts.append(line)
        body = " · ".join(parts)
        if self._dl_total <= 0:
            return body
        head = f"модель {min(self._dl_done + 1, self._dl_total)} из {self._dl_total}"
        return f"{head}: {body}" if body else f"{head}: готово"

    @Property(str, notify=downloadsChanged)
    def downloadError(self) -> str:
        """Последняя ошибка загрузки — мастер показывает её и даёт повторить."""
        return self._download_error

    @Property(bool, notify=modelsLoadedChanged)
    def modelsLoaded(self) -> bool:
        """Загружены ли модели в память движка."""
        return self._models_loaded

    @Property(str, notify=peerLangInfoChanged)
    def peerLangConfirmed(self) -> str:
        """Подтверждённый язык собеседника (режим auto)."""
        return self._peer_confirmed

    @Property(float, notify=peerLangInfoChanged)
    def peerLangProb(self) -> float:
        return float(self._peer_prob)

    @Property(str, notify=peerLangInfoChanged)
    def peerLangReason(self) -> str:
        return self._peer_reason

    @Property(str, notify=modeChanged)
    def mode(self) -> str:
        """Режим работы: fast / balanced / quality / manual."""
        return self._mode

    @Property(str, notify=modeChanged)
    def modeInfo(self) -> str:
        """Фактические параметры режима (что реально применяется)."""
        return self._mode_info

    @Property(str, notify=peerPartialChanged)
    def peerPartial(self) -> str:
        """Промежуточное распознавание (только показ, без перевода)."""
        return self._peer_partial

    def recentPairs(self) -> list[tuple[str, str, str]]:
        """Последние пары (язык, оригинал, перевод) для текста отчёта."""
        return list(self._recent_pairs)

    @Property("QVariantMap", notify=metricsChanged)
    def lastMetrics(self):
        return self._metrics

    @Slot(str)
    def setMode(self, code: str) -> None:
        code = (code or "").strip().lower()
        if code not in ("fast", "balanced", "quality", "manual"):
            return
        self._mode = code
        if self._translator is not None and self._translator.ready:
            try:
                self._translator.set_mode(code)
            except Exception:
                pass
        self.modeChanged.emit()
        self.logLine.emit(f"режим: {code}")

    @Property("QVariantList", notify=catalogChanged)
    def modelStatus(self):
        """Три роли моделей: выбрана / установлена / реально работает.

        Главная карточка раньше показывала фиксированные подписи и один
        общий флаг «готово»: нельзя было отличить выбранную модель от
        загруженной. Здесь данные из каталога, по строке на роль.
        """
        rows = [m for m in self._catalog if isinstance(m, dict)]
        by_id = {m.get("id"): m for m in rows}

        def pick(kind, ident="", direction=""):
            if ident and ident in by_id:
                return by_id[ident]
            for m in rows:
                if m.get("type") != kind:
                    continue
                if direction and m.get("direction") != direction:
                    continue
                if m.get("installed"):
                    return m
            return None

        chosen = (
            ("icons/wave.svg", "Распознавание", pick("asr", self._asr_model)),
            ("icons/translate.svg", "Перевод",
             pick("mt", direction="ru->" + (self._lang_code or "es"))),
            ("icons/volume.svg", "Синтез речи", pick("tts", self._tts_engine)),
        )
        out = []
        for icon, label, row in chosen:
            row = row or {}
            installed = bool(row.get("installed"))
            running = bool(row.get("state") == "READY")
            name = str(row.get("name") or row.get("id") or "не установлена")
            direction = str(row.get("direction") or "")
            if direction:
                name += " (" + direction.replace("->", " → ") + ")"
            out.append({
                "label": label, "value": name, "icon": icon,
                "installed": installed, "running": running,
                "state": ("работает" if running
                          else ("выбрана" if installed else "не установлена")),
            })
        return out

    def _send_cmd(self, payload: dict) -> bool:
        """Отправить команду движку, подняв его при необходимости.

        Каталог, пакеты, загрузка и выбор модели — это состояние диска и
        настроек, а не инференс. Для них достаточно лёгкого процесса без
        `load`: иначе на пустом профиле страница «Модели» была мертва
        (команда требовала живого движка, а движок — установленных весов).
        """
        if self._translator is None or not self._translator.running:
            if not self._start_engine(load=False):
                self.errorMessage.emit(
                    "движок не запустился — проверьте, что установлен "
                    "engine (папка engine рядом с Auraloom)")
                return False
        return bool(self._translator.send(payload))

    @Property(str, notify=catalogStatusChanged)
    def catalogStatus(self) -> str:
        """Что происходит с обновляемым каталогом (последний ответ HF)."""
        return self._catalog_status

    def _set_catalog_status(self, text: str) -> None:
        self._catalog_status = text or ""
        self.catalogStatusChanged.emit()

    @Slot()
    def requestCatalog(self) -> None:
        self._send_cmd({"cmd": "catalog"})

    @Slot()
    def refreshCatalog(self) -> None:
        """Перечитать список моделей с HuggingFace (тяжёлое — в движке)."""
        if self._send_cmd({"cmd": "refresh_catalog"}):
            self._set_catalog_status("обновляю каталог…")

    @Slot()
    def requestPacks(self) -> None:
        self._send_cmd({"cmd": "packs"})

    @Slot(str)
    def downloadModel(self, model_id: str) -> None:
        if not model_id:
            return
        self._download_error = ""
        # «Продолжить» после паузы: HF докачает недокачанное из кэша.
        self._paused.discard(model_id)
        # Карточка реагирует сразу: до первого события движка показываем
        # подключение. Иначе клик по «Скачать» выглядит как «ничего не
        # произошло» — именно так владелец и воспринял RC1.
        self._downloads[model_id] = {
            "id": model_id, "request": model_id, "state": "CONNECTING",
            "percent": 0, "mb": 0.0, "expected_mb": 0.0, "label": "",
            "message": "",
        }
        self.downloadsChanged.emit()
        sent = self._send_cmd({"cmd": "model_download", "id": model_id,
                               "request": model_id})
        if not sent:
            self._downloads.pop(model_id, None)
            self._download_error = ("команда загрузки не отправлена: "
                                    "движок не запущен")
            self.errorMessage.emit(self._download_error)
            self.downloadsChanged.emit()

    @Slot(str)
    def pauseDownload(self, request: str) -> None:
        """Приостановить загрузку модели.

        Движок не умеет «паузу»: передача останавливается (model_cancel), а
        «Продолжить» запускает её снова. HuggingFace хранит .incomplete-файлы
        и докачивает их при следующем запуске (tools/download_model.py), так
        что скачанное не теряется. Состояние честно называется PAUSED.
        """
        if not request:
            return
        self._paused.add(request)
        self._send_cmd({"cmd": "model_cancel", "request": request})
        item = self._downloads.get(request)
        if item and item.get("state") in ("CONNECTING", "DOWNLOADING",
                                          "INSTALLING", "VERIFYING",
                                          "REGISTERING"):
            updated = dict(item)
            updated.update({"state": "PAUSED", "speed_mbps": 0, "eta_sec": 0,
                            "message": "приостановлено; скачанное сохранено"})
            self._downloads[request] = updated
            self.downloadsChanged.emit()

    @Slot(str)
    def cancelDownload(self, request: str) -> None:
        """Отменить загрузку и сразу выйти из состояния «Загрузка».

        Раньше карточка оставалась в CONNECTING/DOWNLOADING до события
        движка; если процесс уже завершился, «Отменить» ничего не делала
        и модель вечно выглядела скачивающейся.
        """
        self._paused.discard(request)
        self._send_cmd({"cmd": "model_cancel", "request": request})
        item = self._downloads.get(request)
        if item and item.get("state") in ("CONNECTING", "DOWNLOADING",
                                          "INSTALLING", "PAUSED"):
            updated = dict(item)
            updated.update({"state": "CANCELLED", "percent": 0,
                            "message": "отменено пользователем"})
            self._downloads[request] = updated
            self.downloadsChanged.emit()

    @Slot(str, str)
    def cancelSetupDownload(self, tts_id: str, lang: str) -> None:
        """Отменить загрузку, начатую мастером (языковой пакет + движок)."""
        self._setup_pending = None
        lang = (lang or "es").strip() or "es"
        self.cancelDownload("pack:" + lang)
        tts_id = (tts_id or lic.DEFAULT_ENGINE).strip()
        if tts_id and tts_id != lic.DEFAULT_ENGINE:
            self.cancelDownload(tts_id)
        self.logLine.emit("мастер: загрузка отменена")

    @Slot(str)
    def removeModel(self, model_id: str) -> None:
        if model_id:
            # После удаления карточка больше не должна показывать прогресс
            # прежней загрузки.
            self._downloads.pop(model_id, None)
            self.downloadsChanged.emit()
            self._send_cmd({"cmd": "model_remove", "id": model_id})

    @Slot(str)
    def verifyModel(self, model_id: str) -> None:
        if model_id:
            self._send_cmd({"cmd": "model_verify", "id": model_id})

    @Slot(str, str)
    def selectModel(self, kind: str, model_id: str) -> None:
        self._send_cmd({"cmd": "model_select", "kind": kind, "id": model_id})

    @Slot()
    def loadModels(self) -> None:
        self._send_cmd({"cmd": "models_load"})

    @Slot(str, str)
    def setupDownload(self, tts_id: str, lang: str) -> None:
        """Скачать всё нужное для первого запуска (мастер настройки).

        Моделей на диске ещё нет, поэтому команда отправляется только после
        boot движка: до этого stdin-канал ещё не готов. Языковой пакет тянет
        ASR и модели перевода, выбранный Apache-движок — отдельно, если это
        не дефолтный ZONOS3.
        """
        tts_id = (tts_id or lic.DEFAULT_ENGINE).strip()
        if not lic.engine_allowed(tts_id):
            tts_id = lic.DEFAULT_ENGINE
        self._setup_pending = (tts_id, (lang or "es").strip() or "es")
        if self._translator is not None and self._translator.ready:
            self._flush_setup_download()
        else:
            self.start()

    def _flush_setup_download(self) -> None:
        """Отправить отложенную загрузку мастера (после boot)."""
        pending, self._setup_pending = self._setup_pending, None
        if not pending or self._translator is None:
            return
        tts_id, lang = pending
        self._download_error = ""
        self.downloadsChanged.emit()
        self._tts_engine = tts_id
        self.ttsChanged.emit()
        self.installPack(lang)
        if tts_id != lic.DEFAULT_ENGINE:
            self.downloadModel(tts_id)
        self.logLine.emit(
            f"мастер: скачиваю модели языка {lang} и озвучку {tts_id}…")

    @Slot()
    def unloadModels(self) -> None:
        self._send_cmd({"cmd": "models_unload"})

    @Slot(str)
    def installPack(self, code: str) -> None:
        if code:
            self._download_error = ""
            # Карточка сразу показывает «подключение»: до первого события
            # движка иначе ничего не менялось.
            self._pack_downloads[code] = {
                "state": "CONNECTING", "percent": 0, "mb": 0,
                "expected_mb": 0, "speed": 0, "model": "",
                "message": "", "at": time.time()}
            self.downloadsChanged.emit()
            self.packsChanged.emit()
            self._send_cmd({"cmd": "pack_install", "code": code,
                            "request": "pack:" + code})

    @Property("QVariantMap", notify=packsChanged)
    def packProgress(self):
        """Состояние загрузки по каждому языковому пакету."""
        return self._pack_downloads

    @Slot(str)
    def cancelPack(self, code: str) -> None:
        """Отменить загрузку пакета (запрос общий с моделями)."""
        if not code:
            return
        self.cancelDownload("pack:" + code)
        self._pack_downloads[code] = {
            "state": "CANCELLED", "percent": 0, "mb": 0,
            "expected_mb": 0, "model": "", "message": "отменено",
            "speed": 0}
        self.packsChanged.emit()

    @Slot(str)
    def removePack(self, code: str) -> None:
        if code:
            self._send_cmd({"cmd": "pack_remove", "code": code})

    @Slot(str)
    def verifyPack(self, code: str) -> None:
        if code:
            self._send_cmd({"cmd": "pack_verify", "code": code})

    @Slot(bool)
    def setAutoDownload(self, on: bool) -> None:
        self._auto_download = bool(on)
        if self._translator is not None and self._translator.ready:
            try:
                self._translator.set_auto_download(self._auto_download)
            except Exception:
                pass
        self.autoDownloadChanged.emit()
        self.logLine.emit("автоскачивание пакетов включено" if on
                          else "автоскачивание пакетов выключено")

    @Property(str, notify=modelsChanged)
    def srcLang(self) -> str:
        return self._src_lang

    @Property("QVariantList", notify=modelsChanged)
    def srcModels(self):
        """Языки пользователя, с которых реально можно переводить."""
        return self._src_langs

    @Property(str, notify=lastPhraseChanged)
    def lastOutOriginal(self) -> str:
        return self._last_out[0]

    @Property(str, notify=lastPhraseChanged)
    def lastOutTranslation(self) -> str:
        return self._last_out[1]

    @Property(bool, notify=lastPhraseChanged)
    def lastOutPartial(self) -> bool:
        """Движок не смог перевести всю реплику (FR-003)."""
        return self._last_partial

    @Property(int, notify=lastPhraseChanged)
    def lastOutTranslated(self) -> int:
        """Сколько сегментов реплики дошло до собеседника."""
        return self._last_counts[0]

    @Property(int, notify=lastPhraseChanged)
    def lastOutTotal(self) -> int:
        """Сколько сегментов было в исходной реплике."""
        return self._last_counts[1]

    @Property(str, notify=lastPhraseChanged)
    def lastInOriginal(self) -> str:
        return self._last_in[0]

    @Property(str, notify=lastPhraseChanged)
    def lastInTranslation(self) -> str:
        return self._last_in[1]

    @Property(bool, notify=incomingChanged)
    def incomingOn(self) -> bool:
        """Включён ли перевод речи собеседника в наушники."""
        return self._incoming_on

    @Property(int, notify=incomingChanged)
    def incomingVolume(self) -> int:
        return int(round(self._incoming_volume * 100.0))

    @Property(str, notify=incomingLangChanged)
    def incomingLang(self) -> str:
        """Язык, на который переводится и озвучивается входящая речь."""
        return self._incoming_lang

    @Property(bool, notify=incomingActiveChanged)
    def incomingActive(self) -> bool:
        """Сейчас синтез/воспроизведение входящего перевода."""
        return self._incoming_active

    @Property(float, notify=peerLevelChanged)
    def peerLevel(self) -> float:
        return float(self._peer_level)

    @Property(str, notify=peerLangChanged)
    def peerLang(self) -> str:
        return self._peer_lang

    @Property("QVariantList", notify=modelsChanged)
    def asrModels(self):
        return self._asr_models

    @Property(str, notify=modelsChanged)
    def asrModel(self) -> str:
        return self._asr_model

    @Property(str, notify=modelsChanged)
    def asrActiveModel(self) -> str:
        """Реально загруженная модель распознавания (не выбор)."""
        return self._asr_active

    @Property("QVariantList", notify=modelsChanged)
    def ttsModels(self):
        return self._tts_models

    @Property(str, notify=modelsChanged)
    def ttsModel(self) -> str:
        return self._tts_model

    @Property("QVariantList", notify=ttsChanged)
    def ttsEngines(self):
        """Три TTS-движка: id, подпись, установлен, активен."""
        return self._tts_models

    @Property(str, notify=ttsChanged)
    def ttsEngine(self) -> str:
        """Выбранный (сохранённый) движок — не то же, что работающий."""
        return self._tts_engine

    @Property(str, notify=ttsChanged)
    def ttsActiveEngine(self) -> str:
        """Движок, который движок-процесс реально держит в памяти."""
        return self._tts_active

    @Property(str, notify=ttsStateChanged)
    def ttsState(self) -> str:
        return self._tts_state

    @Property(str, notify=ttsStateChanged)
    def ttsReadyEngine(self) -> str:
        """Active only when actually READY: never shown before the runtime is."""
        return self._tts_active if self._tts_state == "READY" else ""

    @Property(str, notify=ttsChanged)
    def ttsMode(self) -> str:
        """Активный режим генерации: full или prefix (если реализован)."""
        return self._tts_mode

    @Property("QVariantList", notify=ttsChanged)
    def ttsModes(self):
        """Реализованные режимы; prefix появляется только по факту."""
        return list(self._tts_modes)

    # -- профили производительности ------------------------------------
    @Property("QVariantList", notify=hardwareProfileChanged)
    def hardwareProfileItems(self):
        """Реальный каталог auraloom_stream.profiles (не выдуманный список)."""
        return [{"label": str(p.get("title") or p.get("profile_id")),
                 "value": str(p.get("profile_id"))}
                for p in self._hw_profiles if isinstance(p, dict)]

    @Property(str, notify=hardwareProfileChanged)
    def hardwareProfile(self) -> str:
        """Выбранный профиль ("" - пользователь ещё не выбирал)."""
        return self._hw_selected

    @Property(str, notify=hardwareProfileChanged)
    def hardwareProfileActive(self) -> str:
        """Профиль, который движок реально применил."""
        return self._hw_active

    @Property(str, notify=hardwareProfileChanged)
    def hardwareProfileSummary(self) -> str:
        if self._hw_error:
            return "профили недоступны: " + self._hw_error
        if not self._hw_profiles:
            return "профили: нет данных от движка"
        parts = ["Активно: " + (self._hw_active or "не применён")]
        if self._hw_resolved:
            parts.append("разрешается в: " + self._hw_resolved)
        vram = self._hw_machine.get("vram_mb")
        gpu = str(self._hw_machine.get("gpu_name") or "")
        if vram:
            parts.append(f"{gpu or 'GPU'} {int(vram) // 1024} GB")
        if self._hw_selected and self._hw_selected != self._hw_active:
            parts.append("выбрано: " + self._hw_selected)
        failed = [s for s in self._hw_steps if s.get("status") != "PASS"]
        if failed:
            parts.append("не применено: " + "; ".join(
                f"{s.get('name')}: {s.get('detail')}" for s in failed)[:180])
        return " · ".join(parts)

    @Slot(str)
    def setHardwareProfile(self, profile_id: str) -> None:
        """Применить профиль через движок; «активно» - только по факту."""
        profile_id = (profile_id or "").strip().lower()
        self._hw_selected = profile_id
        self._hw_steps = []
        self.hardwareProfileChanged.emit()
        translator = self._translator
        running = (translator is not None
                   and bool(getattr(translator, "ready", False)))
        if not profile_id:
            return
        if running:
            self._send_cmd({"cmd": "set_profile", "id": profile_id})
            self.logLine.emit("профиль: применяю " + profile_id + "…")
        else:
            self.logLine.emit(
                "профиль: " + profile_id + " применится при запуске движка")

    @Slot(str)
    def setTtsMode(self, mode: str) -> None:
        mode = str(mode or "full").strip().lower()
        if mode not in self._tts_modes:
            self._tts_error = (f"режим {mode} не реализован: доступно "
                               + ", ".join(self._tts_modes))
            self.ttsStateChanged.emit()
            return
        running = (self._translator is not None
                   and bool(getattr(self._translator, "ready", False)))
        self._tts_mode = mode
        self.ttsChanged.emit()
        if not running:
            return
        self._tts_state = "LOADING"
        self.ttsStateChanged.emit()
        # Режим применяется к РАБОТАЮЩЕМУ движку: отправка id выбранного
        # при другом активном запускала бы лишнюю смену провайдера.
        target = self._tts_active or self._tts_engine
        self._send_cmd({"cmd": "set_tts", "id": target, "mode": mode})
        self.logLine.emit(f"TTS режим: {mode}")

    @Property(str, notify=ttsStateChanged)
    def ttsStatusText(self) -> str:
        names = {m.get("id"): m.get("name", "") for m in self._tts_models}
        name = names.get(self._tts_engine) or self._tts_engine
        active_name = names.get(self._tts_active) or self._tts_active
        if self._tts_state == "READY":
            # READY относится к РАБОТАЮЩЕМУ движку, не к выбранному:
            # подпись «выбранный готов» при другом активном была ложью.
            if self._tts_active and self._tts_active != self._tts_engine:
                return active_name + " работает; " + name + " выбрана"
            return (active_name or name) + " готов"
        if self._tts_state == "LOADING":
            return name + ": загрузка…"
        if self._tts_state == "WARMING":
            return name + ": прогрев…"
        if self._tts_state == "MODEL_MISSING":
            return name + ": " + (self._tts_error
                                  or "модель не установлена (озвучка выключена)")
        if self._tts_state == "ERROR":
            tail = ("; работает " + active_name
                    if self._tts_active and self._tts_active != self._tts_engine
                    else "")
            return name + ": " + (self._tts_error or "ошибка") + tail
        if self._tts_active and self._tts_active != self._tts_engine:
            return name + ": выбрана; сейчас работает " + active_name
        if self._tts_state == "SELECTED":
            return name + ": выбрана, загрузится при запуске движка"
        return name + ": не загружен"

    @Slot(str)
    def setTtsEngine(self, engine_id: str) -> None:
        """Переключить TTS в один клик (без страницы «Модели»)."""
        engine_id = (engine_id or "").strip()
        if engine_id not in lic.ALL_ENGINES:
            return
        if not lic.engine_allowed(engine_id):
            self._set_state("ERROR", lic.blocked_reason(engine_id))
            return
        # Уже работает именно он — повторять нечего. Раньше здесь стояла
        # проверка «выбран», и после неудачной смены выбор нельзя было
        # повторить: selected == target блокировал отправку навсегда.
        if engine_id == self._tts_active and self._tts_state == "READY":
            self._tts_engine = engine_id
            return
        if engine_id == self._tts_engine and \
                self._tts_state in ("LOADING", "WARMING"):
            return
        self._tts_engine = engine_id
        self._tts_error = ""
        translator = self._translator
        running = (translator is not None
                   and bool(getattr(translator, "ready", False)))
        # Пока движок не поднят, честное состояние — «выбрана»: нельзя
        # показывать LOADING там, где ничего не загружается.
        self._tts_state = "LOADING" if running else "SELECTED"
        self.ttsChanged.emit()
        self.ttsStateChanged.emit()
        if not running:
            alive = (translator is not None
                     and bool(getattr(translator, "running", False)))
            if translator is not None and not alive \
                    and self._state not in ("LOADING", "STOPPING"):
                # Процесс умер, а выбор остался: поднимаем движок заново,
                # выбор применится по событию ready.
                self.logLine.emit(
                    "TTS: движок не запущен — перезапускаю и загружу "
                    + engine_id)
                self._tts_state = "SELECTED"
                self.ttsStateChanged.emit()
                self._set_state("LOADING")
                self._start_engine(load=True)
            else:
                self.logLine.emit(
                    "TTS: " + engine_id + " будет загружен вместе с движком")
            return
        self._send_cmd({"cmd": "set_tts", "id": engine_id})
        self.logLine.emit("TTS: переключаю на " + engine_id + "…")

    @Property("QVariantList", notify=modelsChanged)
    def mtInfo(self):
        """Направления перевода: что установлено, чего нет."""
        return self._mt_info

    @Slot(result=str)
    def mtSummary(self) -> str:
        """Короткая строка о доступных направлениях для UI."""
        items = [m for m in self._mt_info if m.get("pair")]
        if not items:
            return "нет данных — запусти движок"
        ok = [m["pair"] for m in items if m.get("installed")]
        bad = [m["pair"] for m in items if not m.get("installed")]
        text = "установлено: " + (", ".join(ok) if ok else "нет")
        if bad:
            text += "; нет модели: " + ", ".join(bad)
        return text

    @Property(str, notify=modelsChanged)
    def mtActivePair(self) -> str:
        """Работающее направление перевода (MT), отдельно от выбранного."""
        return ("ru->" + self._mt_active_lang) if self._mt_active_lang else ""

    # ==================================================================
    # ЖИЗНЕННЫЙ ЦИКЛ
    # ==================================================================
    def attach(self, state_obj) -> None:
        """Связать с AppState: пробросить состояние движка и ошибки в UI."""
        self._state_obj = state_obj
        if self._signals_bound:
            return
        self._signals_bound = True
        try:
            self.stateChanged.connect(state_obj.syncEngineState)
            self.errorMessage.connect(state_obj.syncEngineError)
            self.ttsError.connect(state_obj.syncTtsError)
            if hasattr(state_obj, "statusMessage"):
                self.warning.connect(
                    lambda m: state_obj.statusMessage.emit(m, "warn"))
        except Exception:
            pass
        try:
            self.setVolume(int(state_obj.voiceVolume))
            # устройства могли быть выбраны до подключения движка —
            # без этого PTT отвечал «выбери микрофон»
            self._sync_devices_from_state()
            state_obj.devicesChanged.connect(self._sync_devices_from_state)
        except Exception:
            pass
        # настройки, сохранённые в ui_settings.json
        try:
            self._lang_code = getattr(state_obj, "targetLang", self._lang_code)
            self._peer_lang = getattr(state_obj, "peerLang", self._peer_lang)
            self._incoming_lang = str(
                getattr(state_obj, "incomingLang", self._incoming_lang) or "ru")
            self._incoming_volume = max(
                0.0, min(1.5, float(getattr(state_obj, "incomingVolume", 100)) / 100.0))
            # только флаг: захват стартует по явному включению из UI
            self._incoming_on = bool(getattr(state_obj, "incomingOn", False))
            self._asr_model = str(getattr(state_obj, "asrModel", "") or "")
            self._liveliness = int(getattr(state_obj, "liveliness", self._liveliness))
            self._outgoing_on = bool(getattr(state_obj, "outgoingOn", True))
            self._auto_download = bool(getattr(state_obj, "autoDownload", False))
            self._mode = str(getattr(state_obj, "mode", self._mode))
            self._src_lang = str(getattr(state_obj, "srcLang", "ru") or "ru")
            self._tts_engine = lic.sanitize_engine(
                str(getattr(state_obj, "ttsEngine", self._tts_engine)
                    or lic.DEFAULT_ENGINE))
            self._hw_selected = str(
                getattr(state_obj, "hardwareProfile", "") or "")
            # После перезапуска сохранённый выбор ещё не загружен.
            self._tts_active = ""
            if self._tts_state not in ("LOADING", "WARMING"):
                self._tts_state = "SELECTED"
        except Exception:
            pass
        # Подтягиваем reference активного профиля, если он уже выбран.
        try:
            self.setProfile(sp.get_active_profile())
        except Exception:
            pass

    def _sync_devices_from_state(self) -> None:
        """Подтянуть выбранные в UI микрофон/выход в живой движок."""
        st = self._state_obj
        if st is None:
            return
        try:
            self._mic_idx = st.inDevice if st.inDevice >= 0 else None
            self._out_idx = st.outDevice if st.outDevice >= 0 else None
        except Exception:
            pass

    def _set_state(self, state: str, error: str = "") -> None:
        self._state = state
        self._error = error
        self._ready = (state == "READY")
        self._loading = (state == "LOADING")
        if state == "READY":
            self._recover_attempts = 0
        if state in ("LOADING", "READY", "STOPPED"):
            # Новый запуск/остановка: старые метки завершения не актуальны.
            self._process_exit_reported = ""
            self._ping_out_since = 0.0
            self._ping_sent_ts = 0.0
            self._pong_ts = 0.0
            self._active_cmd = ""
            self._cmd_started_ts = 0.0
            self._last_progress_ts = 0.0
            self._loop_hung_reported = False
            self._stall_reported = ""
            self._send_error_seen = ""
        self.stateChanged.emit(state)
        if error:
            self.errorMessage.emit(error)

    def _engine_gone(self, message: str) -> None:
        """Процесс движка пропал: честный TTS-статус и один перезапуск.

        Раньше после выхода процесса TTS оставался в «SELECTED», а общий
        статус — в ERROR навсегда: ни выбора, ни восстановления.
        """
        self._tts_active = ""
        self._tts_state = "STOPPED"
        self._tts_error = message
        self.ttsChanged.emit()
        self.ttsStateChanged.emit()
        self._set_state("ERROR", message)
        self._schedule_recovery()

    def _schedule_recovery(self) -> None:
        if self._recover_attempts >= 1:
            self.logLine.emit(
                "движок не перезапущен автоматически: нажмите «Запустить движок»")
            return
        self._recover_attempts += 1
        self.logLine.emit("движок завершился: перезапускаю и восстанавливаю TTS…")
        QTimer.singleShot(600, self._recover_engine)

    def _recover_engine(self) -> None:
        if self._state != "ERROR" or self._translator is None:
            return
        self._start_engine(load=True)

    def start(self) -> None:
        """Запустить движок и загрузить модели."""
        if self._translator is not None and self._translator.ready:
            self._set_state("READY")
            return
        self._start_engine(load=True)

    def _start_engine(self, load: bool) -> bool:
        """Поднять процесс движка: с моделями (load) или только управление."""
        if self._translator is None:
            script = os.path.join(sp.workspace_tools(), "live_translate.py")
            # Активный профиль: его reference.wav, а не общий workspace.
            ref = sp.active_reference()
            if not os.path.exists(ref):
                fallback = sp.output_paths()["reference"]
                ref = fallback if os.path.exists(fallback) else ""
                if not ref:
                    # Первый запуск: голос ещё не записан. Движок поднимается
                    # без TTS (ASR/MT), иначе нельзя даже скачать модели
                    # через мастер настройки. Озвучка включится после записи.
                    self.logLine.emit(
                        "образец голоса не записан: движок стартует без озвучки")
            self._translator = lc.LiveTranslator(
                sp.engine_python(), script, ref,
                on_event=self._on_event, on_text=self._on_text)
            self.logLine.emit(f"reference: {ref}")
        else:
            # Движок уже создан, но профиль мог смениться, пока он был
            # остановлен: обновляем путь до следующего load.
            try:
                ref = sp.active_reference()
                if os.path.exists(ref):
                    self._translator.reference = ref
            except Exception:
                pass
        if load:
            self._set_state("LOADING")
        elif self._state != "STOPPED":
            self._set_state("STOPPED")
        ok = self._translator.start(load=load)
        if not ok:
            self._set_state("ERROR", self._translator.error or "движок не запустился")
            return False
        self._poll_timer.start()
        self._duck_timer.start()
        self.logLine.emit("движок запускается…" if load
                          else "движок управления моделями запущен")
        return True

    def stop(self) -> None:
        """Остановить перевод и выгрузить модели."""
        if self._state != "STOPPED":
            self._set_state("STOPPING")
        self._stop_input()
        self._cont_on = False
        self._hold_on = False
        self._hold_wait_play = False
        self._hold_timer.stop()
        self._duck(False)
        self._poll_timer.stop()
        self._level_timer.stop()
        # R-03: ни один QTimer движка не переживает остановку.
        self._duck_timer.stop()
        self._watchdog.stop()
        if self._translator is not None:
            # Тестовые/частичные двойники могут не иметь stop(): остановка
            # не должна падать из-за этого (остальное уже остановлено).
            stop = getattr(self._translator, "stop", None)
            if stop is not None:
                stop()
        self._clear_play()
        self._clear_incoming()
        self._peer_buf = []
        self._peer_speech = False
        self._tts_state = "STOPPED"
        self.ttsStateChanged.emit()
        self._set_state("STOPPED")

    def shutdown(self) -> None:
        """Полная остановка при закрытии приложения."""
        self.stop()
        self._stop_capture()
        self._watchdog.stop()
        self._stop_incoming_drain()
        self._stop_segment_worker()
        # R-03: собрать циклы QObject-графа ДЕТЕРМИНИРОВАННО, в безопасной
        # точке. Если отдать это циклическому GC Python, он может
        # уничтожить QObject прямо во время доставки событий Qt, и
        # processEvents() обратится к освобождённому объекту (0xC0000005).
        try:
            from PySide6.QtCore import QCoreApplication, QEvent
            app = QCoreApplication.instance()
            if app is not None:
                app.sendPostedEvents(None, QEvent.DeferredDelete)
        except Exception:
            pass
        import gc
        gc.collect()

    def _stop_incoming_drain(self) -> None:
        """Остановить drain-поток входящего воспроизведения и дождаться его."""
        stop = self._incoming_drain_stop
        if stop is not None:
            stop.set()
        thread = self._incoming_drain_thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=5.0)
        if thread is None or not thread.is_alive():
            self._incoming_drain_thread = None
            self._incoming_drain_stop = None

    def _stop_segment_worker(self) -> None:
        """Детерминированно завершить воркер ``auraloom-segment``.

        Sentinel в очередь + join: фоновый поток не должен переживать
        владеющий им объект. Идемпотентно; воркер не join'ит сам себя.
        """
        worker = self._seg_worker
        if worker is None:
            return
        try:
            self._seg_queue.put_nowait(None)
        except queue.Full:
            try:
                self._seg_queue.put(None, timeout=2.0)
            except queue.Full:
                pass
        if worker is not threading.current_thread():
            worker.join(timeout=5.0)
        if not worker.is_alive():
            self._seg_worker = None

    # ==================================================================
    # ЯЗЫК / ЖИВОСТЬ
    # ==================================================================
    @Slot(str)
    def setLang(self, code: str) -> None:
        self._lang_code = code
        if self._translator is not None and self._translator.ready:
            self._translator.set_lang(code)

    def _sync_voice_reference(self) -> None:
        """Принудительно применить reference активного профиля.

        Нужно после загрузки моделей: движок стартует с путём из argv, а
        профиль могли переключить, пока шла загрузка. Без этого TTS
        оставался с прежним тембром — «клон не применяется».
        """
        tr = self._translator
        if tr is None:
            return
        ref = sp.active_reference()
        if not os.path.exists(ref):
            fallback = sp.output_paths()["reference"]
            if os.path.exists(fallback):
                ref = fallback
        if not os.path.exists(ref):
            return
        tr.reference = ref
        if tr.ready:
            try:
                tr.set_reference(ref)
                name = sp.get_active_profile() or "по умолчанию"
                self.logLine.emit(f"голос активного профиля: {name}")
            except Exception as exc:  # noqa: BLE001
                self.logLine.emit(f"голос не применился: {exc}")

    @Slot(str)
    def setProfile(self, name: str) -> None:
        """Сменить голосовой профиль на лету (без перезагрузки моделей)."""
        name = (name or "").strip()
        ref = sp.profile_reference(name) if name else sp.output_paths()["reference"]
        if not os.path.exists(ref):
            self.logLine.emit(f"у профиля «{name or 'по умолчанию'}» нет reference.wav")
            return
        tr = self._translator
        if tr is None:
            return
        tr.reference = ref
        if tr.ready:
            try:
                tr.set_reference(ref)
                self.logLine.emit(f"голос переключён: {name or 'по умолчанию'}")
            except Exception as exc:
                self.logLine.emit(f"голос не переключился: {exc}")

    @Slot(bool)
    def setOutgoing(self, on: bool) -> None:
        """Включить/выключить исходящий перевод."""
        self._outgoing_on = bool(on)
        if not on:
            if self._hold_on:
                self._stop_hold()
            if self._cont_on:
                self._stop_cont()
        self.outgoingChanged.emit()
        self.logLine.emit("исходящий перевод включён" if on
                          else "исходящий перевод выключен")

    @Slot(str)
    def setSrcLang(self, code: str) -> None:
        """Язык пользователя (с какого языка переводим его речь)."""
        self._src_lang = (code or "ru").strip() or "ru"
        if self._translator is not None and self._translator.ready:
            try:
                self._translator.set_src_lang(self._src_lang)
            except Exception:
                pass
        self.modelsChanged.emit()

    @Slot(str)
    def setIncomingLang(self, code: str) -> None:
        """Сменить язык входящего перевода (MT-цель и язык TTS)."""
        code = (code or "ru").strip().lower() or "ru"
        if code == self._incoming_lang:
            return
        self._incoming_lang = code
        # Старая озвучка на прежнем языке не должна доигрываться.
        self._clear_incoming()
        tr = self._translator
        if tr is not None and getattr(tr, "ready", False):
            try:
                tr.set_incoming_lang(code)
            except Exception:
                pass
        self.incomingLangChanged.emit()
        self.incomingChanged.emit()
        self.logLine.emit(f"язык входящего перевода: {code}")

    @Slot(str)
    def setPeerLang(self, code: str) -> None:
        # generation guard на стороне UI: старый перевод не должен
        # доигрываться после смены языка собеседника
        self._clear_play()
        self._peer_partial = ""
        self.peerPartialChanged.emit()
        self._peer_lang = code
        if self._translator is not None and self._translator.ready:
            self._translator.set_peer_lang(code)
        self.peerLangChanged.emit()

    # ==================================================================
    # ВХОДЯЩИЙ ПЕРЕВОД (речь собеседника -> incoming_lang -> наушники)
    # ==================================================================
    @Slot(bool)
    def setIncomingEnabled(self, on: bool) -> None:
        """Включить/выключить перевод речи собеседника."""
        self._incoming_on = bool(on)
        if on:
            if not self._capture_on:
                self.startCapture()
            self.logLine.emit("перевод речи собеседника включён")
        else:
            self._stop_capture()
            self._clear_incoming()
            self.logLine.emit("перевод речи собеседника выключен")
        self.incomingChanged.emit()

    @Slot(int)
    def setIncomingVolume(self, percent: int) -> None:
        """Громкость входящего перевода (проценты, 0..150)."""
        self._incoming_volume = max(0.0, min(1.5, float(percent) / 100.0))
        # Живой мост держит свою громкость наушников — обновляем сразу,
        # иначе ползунок менял только сохранённое число.
        b = self.bridge
        if b is not None and getattr(b, "running", False):
            try:
                b.set_gains(monitor_gain=self._incoming_volume)
            except Exception:
                pass
        self.incomingChanged.emit()

    @Slot(int)
    def setMonitorDevice(self, idx: int) -> None:
        """Устройство для входящего перевода (наушники). -1 = по умолчанию."""
        self._monitor_idx = idx if idx >= 0 else None

    @Slot()
    def requestModels(self) -> None:
        """Перечитать список установленных моделей из движка."""
        self._send_cmd({"cmd": "models"})

    @Slot(str)
    def setAsrModel(self, name: str) -> None:
        """Переключить модель распознавания (должна быть установлена)."""
        name = (name or "").strip()
        if not name:
            return
        self._asr_model = name
        self.modelsChanged.emit()
        # Выбор работает и до загрузки весов: движок применит его при load.
        if self._send_cmd({"cmd": "set_asr", "name": name}):
            self.logLine.emit(f"распознавание: выбрана {name}")

    @Slot(int)
    def setVolume(self, percent: int) -> None:
        """Громкость синтезированного голоса (проценты, 0..200)."""
        self._volume = max(0.0, min(2.0, float(percent) / 100.0))
        b = self.bridge
        if b is not None and getattr(b, "running", False):
            try:
                b.set_gains(phrase_gain=self._volume)
            except Exception:
                pass

    @Slot(int)
    def setLiveliness(self, level: int) -> None:
        self._liveliness = max(0, min(3, int(level)))
        if self._translator is not None and self._translator.ready:
            self._translator.set_liveliness(self._liveliness)

    # ==================================================================
    # УСТРОЙСТВА
    # ==================================================================
    @Slot(int)
    def setMicDevice(self, idx: int) -> None:
        self._mic_idx = idx if idx >= 0 else None
        try:
            import sounddevice as sd
            self._mic_label = str(sd.query_devices(idx).get("name", ""))
        except Exception:
            self._mic_label = ""

    @Slot(int)
    def setOutDevice(self, idx: int) -> None:
        self._out_idx = idx if idx >= 0 else None

    # ==================================================================
    # PTT: «ЗАЖАТЬ И ГОВОРИТЬ»
    # ==================================================================
    @Slot()
    def pressToTalk(self) -> None:
        self._start_hold()

    @Slot()
    def releaseToTalk(self) -> None:
        self._stop_hold()

    def _start_hold(self) -> None:
        if self._hold_on:
            return
        if not self._outgoing_on:
            self._capture_reject("outgoing_disabled",
                                 "исходящий перевод выключен")
            self.errorMessage.emit("исходящий перевод выключен")
            return
        if self._cont_on:
            self._capture_reject("continuous_on",
                                 "непрерывный режим ещё включён")
            self.logLine.emit("сначала выключи непрерывный режим")
            return
        if self._mic_idx is None:
            self._capture_reject("mic_not_selected", "микрофон не выбран")
            self.errorMessage.emit("выбери микрофон")
            return
        # Микрофон открываем сразу — уровень и запись работают даже пока
        # модели грузятся; перевод пойдёт, как только движок станет готов.
        if not self._ensure_engine():
            self.logLine.emit("движок не готов — идёт только проверка микрофона")
        self._hold_on = True
        self._cont_buf = []
        self._cont_silence = 0.0
        self._cont_has_speech = False
        self._strong_blocks = 0
        self._noise = ABS_SPEECH * 0.5
        self._begin_capture("ptt")
        if not self._open_input(self._cont_callback):
            self._hold_on = False
            self._duck(False)
            return
        self._level_timer.start()
        self._duck(True)
        self.translationStarted.emit()

    def _stop_hold(self) -> None:
        if not self._hold_on:
            return
        self._hold_on = False
        self._level_timer.stop()
        self._close_input()
        self._flush_segment()
        self._hold_wait_play = True
        # Таймер запускается только здесь: он единственный, кто снимет
        # _hold_wait_play и вернёт русский в кабель.
        self._hold_release_at = time.monotonic()
        self._hold_timer.start()
        self._finish_capture("release")

    def _bridge_pending(self) -> bool:
        """Есть ли ещё недозвучавший перевод в мосту."""
        bridge = self.bridge
        if bridge is None or not getattr(bridge, "running", False):
            return False
        try:
            return bool(bridge.stream_pending())
        except Exception:
            return False

    def _check_hold(self) -> None:
        if not self._hold_wait_play:
            self._hold_timer.stop()
            return
        # Перевод может доигрывать в мосту — тогда русский возвращать
        # нельзя, иначе он ляжет поверх перевода. Страховка: если движок
        # не ответил, русский не должен замолкнуть навсегда.
        stuck = time.monotonic() - self._hold_release_at > HOLD_MAX_WAIT
        if stuck or not (self._bridge_pending() or self._playback_busy()
                         or self._busy or self._queue_pending()
                         or int(getattr(self, "_out_seg_pending", 0)) > 0):
            self._hold_wait_play = False
            self._hold_timer.stop()
            # Не глушим безусловно: _update_duck сам учтёт оставшиеся
            # причины (например, непрерывный режим включили сразу после PTT).
            self._update_duck()
            self.translationFinished.emit()
            if stuck:
                self.logLine.emit("перевод не подтвердился — русский возвращён")

    # ==================================================================
    # НЕПРЕРЫВНЫЙ РЕЖИМ
    # ==================================================================
    @Slot()
    def toggleContinuous(self) -> None:
        """Переключить непрерывный режим (глобальный хоткей Ctrl+Alt+L)."""
        self.setContinuous(not self._cont_on)

    @Slot(bool)
    def setContinuous(self, on: bool) -> None:
        if on:
            self._start_cont()
        else:
            self._stop_cont()

    def _start_cont(self) -> None:
        if self._cont_on:
            return
        if not self._outgoing_on:
            self.errorMessage.emit("исходящий перевод выключен")
            return
        if self._mic_idx is None:
            self.errorMessage.emit("выбери микрофон")
            return
        if not self._ensure_engine():
            self.logLine.emit("движок не готов — идёт только проверка микрофона")
        self._cont_on = True
        self._cont_buf = []
        self._cont_silence = 0.0
        self._cont_has_speech = False
        self._noise = ABS_SPEECH * 0.5
        self._begin_capture("continuous")
        self.continuousChanged.emit(True)
        if not self._open_input(self._cont_callback):
            self.continuousChanged.emit(False)
            return
        self._level_timer.start()
        self.logLine.emit("непрерывный режим включён")

    def _stop_cont(self) -> None:
        self._cont_on = False
        self.continuousChanged.emit(False)
        self._close_input()
        self._flush_segment()
        self._finish_capture("continuous_stop")
        self._level_timer.stop()
        # Русский вернёт _update_duck, когда доиграет очередь перевода:
        # включать его сразу поверх последней фразы нельзя.
        self._update_duck()
        self.logLine.emit("непрерывный режим выключен")

    # ==================================================================
    # МИКРОФОН
    # ==================================================================
    def _ensure_engine(self) -> bool:
        if self._translator is not None and self._translator.ready:
            return True
        if self._translator is not None and self._translator.loading:
            return False
        self.start()
        return self._translator is not None and self._translator.ready

    def _capture_rates(self) -> list[int]:
        """Частоты, которые стоит попробовать для выбранного микрофона.

        Windows-драйверы не обязаны поддерживать 44,1 кГц: PortAudio в этом
        случае бросает «Invalid sample rate (-9997)». Раньше это была
        единственная попытка, и PTT оставался сломанным до смены устройства.
        """
        import sounddevice as sd
        native = 0
        try:
            native = int(float(sd.query_devices(self._mic_idx).get(
                "default_samplerate") or 0))
        except Exception:
            native = 0
        best = 0
        try:
            best = int(audiodev.best_rate(self._mic_idx, "input",
                                          fallback=0) or 0)
        except Exception:
            best = 0
        rates: list[int] = []
        for rate in (SR_REC, best, native, 48000, 44100, 32000, 22050, 16000):
            if rate and rate not in rates and 8000 <= rate <= 192000:
                rates.append(int(rate))
        return rates

    # -- диагностика захвата -------------------------------------------
    def _capture_diag(self, status: str, reason: str = "",
                      op_id: str | None = None, **fields) -> None:
        try:
            app_diag.get().record_stage(
                "AUDIO_CAPTURE", status,
                op_id=op_id if op_id is not None else self._capture_op,
                dir="outgoing", reason_code=reason,
                frames=int(self._cap_frames),
                duration_ms=int(self._cap_frames * BLOCK_SEC * 1000),
                sr=int(self._cap_rate or 0),
                rms=round(float(self._cap_rms), 6),
                peak=round(float(self._cap_peak), 6),
                **fields)
        except Exception:
            pass

    def _capture_reject(self, reason: str, message: str) -> None:
        """PTT не начался: причина должна быть в отчёте, а не только в тосте."""
        try:
            op = app_diag.core.new_op_id("outgoing")
            app_diag.get().record_stage(
                "AUDIO_CAPTURE", "FAILED", op_id=op, dir="outgoing",
                reason_code=reason, error=message)
        except Exception:
            pass

    def _begin_capture(self, source: str) -> None:
        """Новая операция на нажатии PTT — до открытия микрофона."""
        self._cap_frames = 0
        self._cap_rms = 0.0
        self._cap_peak = 0.0
        self._cap_opened = False
        self._cap_rate = 0
        self._cap_first_frame = False
        try:
            self._capture_op = app_diag.core.new_op_id("outgoing")
        except Exception:
            self._capture_op = ""
        self._capture_diag("RUNNING", f"{source}_press", gate="open")

    def _finish_capture(self, source: str) -> None:
        """Завершить операцию захвата, если фраза не дошла до ASR."""
        if not self._capture_op:
            return
        if not self._cap_opened:
            self._capture_diag("FAILED", "audio_input_open_failed",
                               source=source)
        elif self._cap_frames <= 0:
            # Поток открыт, но PortAudio не прислал ни одного кадра.
            self._capture_diag("FAILED", "audio_capture_no_data",
                               source=source)
        elif not self._cap_first_frame:
            self._capture_diag("FAILED", "audio_capture_no_data",
                               source=source)
        else:
            # Кадры были, но сегмент отброшен VAD: это не ошибка движка,
            # но операция не дошла до ASR и должна быть видна в отчёте.
            self._capture_diag("SKIPPED", "audio_capture_empty",
                               source=source)
        self._capture_op = ""

    def _open_input(self, callback) -> bool:
        """Открыть InputStream на поддерживаемой частоте.

        Перебирает рабочие частоты устройства и открывает первую, которая
        действительно стартует. При полном провале — понятная ошибка,
        закрытый поток и возможность повторить PTT.
        """
        import sounddevice as sd
        self._close_input()
        errors: list[str] = []
        stream = None
        rate = 0
        for candidate in self._capture_rates():
            try:
                stream = sd.InputStream(
                    device=self._mic_idx, channels=1, samplerate=candidate,
                    dtype="float32",
                    blocksize=max(64, int(candidate * BLOCK_SEC)),
                    callback=callback)
                stream.start()
                rate = candidate
                break
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{candidate}: {exc}")
                try:
                    if stream is not None:
                        stream.close()
                except Exception:
                    pass
                stream = None
        if stream is None or rate == 0:
            self._stream = None
            self._hold_on = False
            self._cont_on = False
            self.continuousChanged.emit(False)
            name = self._mic_name()
            detail = "; ".join(errors[-3:]) or "нет поддерживаемой частоты"
            self.errorMessage.emit(
                f"микрофон «{name}» не открывается: {detail}")
            self.logLine.emit(
                f"PTT: не удалось открыть «{name}» ни на одной частоте")
            self._capture_diag("FAILED", "audio_input_open_failed",
                               mic=str(name), detail=str(detail),
                               error=f"микрофон «{name}» не открывается: "
                                     f"{detail}")
            self._capture_op = ""
            return False
        self._stream = stream
        self._cap_sr = rate
        self._cap_opened = True
        self._cap_rate = rate
        self._capture_diag("RUNNING", "audio_input_open",
                           channels=1)
        if rate != SR_REC:
            self.logLine.emit(
                f"микрофон открыт на {rate} Гц вместо {SR_REC} Гц "
                f"(драйвер не поддерживает {SR_REC})")
        return True

    def _mic_name(self) -> str:
        try:
            return str(getattr(self, "_mic_label", "")
                       or f"устройство {self._mic_idx}")
        except Exception:
            return "микрофон"

    def _close_input(self) -> None:
        try:
            if self._stream is not None:
                self._stream.stop()
                self._stream.close()
        except Exception:
            pass
        self._stream = None
        self._level = 0.0

    def _stop_input(self) -> None:
        self._close_input()

    def _cont_callback(self, indata, frames, time_info, status) -> None:
        """Колбэк микрофона: режем речь на фразы по паузам."""
        if not (self._cont_on or self._hold_on):
            return
        try:
            block = indata[:, 0].copy()
        except Exception:
            return
        rms = float(np.sqrt((block.astype(np.float64) ** 2).mean()))
        self._cap_frames += int(frames)
        self._cap_rms = max(self._cap_rms, rms)
        try:
            self._cap_peak = max(self._cap_peak, float(np.abs(block).max()))
        except Exception:
            pass
        if not self._cap_first_frame:
            self._cap_first_frame = True
            self._capture_diag("RUNNING", "first_audio_frame",
                               channels=1 if block.ndim == 1 else 0)
        # уровень для индикатора: логарифмическая шкала (-55 дБ…0 дБ),
        # чтобы полоска была живой и на тихом микрофоне
        db = 20.0 * float(np.log10(max(rms, 1e-6)))
        lvl = max(0.0, min(1.0, (db + 55.0) / 55.0))
        self._level = max(lvl, self._level * 0.55)
        self._rms_history.append(rms)
        if len(self._rms_history) > NOISE_HISTORY:
            self._rms_history.pop(0)
        # Шум комнаты — 10-й процентиль длинной истории, а не 20-й по 12 с:
        # 20-й процентиль попадал внутрь речи, порог уезжал выше тихой речи
        # и растушёвывал её целиком.
        floor = float(np.percentile(self._rms_history, 10))
        self._noise = max(floor, ABS_SPEECH * 0.5)
        thr = max(floor * DETECT_RATIO, ABS_SPEECH)
        self._smooth.append(rms)
        if len(self._smooth) > 5:
            self._smooth.pop(0)
        smooth = sum(self._smooth) / len(self._smooth)
        # Гистерезис: короткая пауза внутри фразы не рвёт сегмент, тихое
        # окончание не отрезается на первом же блоке ниже порога.
        active = smooth > thr or (self._cont_has_speech
                                 and smooth > thr * 0.45)
        if active:
            self._cont_has_speech = True
            self._cont_silence = 0.0
            if smooth > thr:
                self._strong_blocks += 1
        else:
            self._cont_silence += BLOCK_SEC
        self._cont_buf.append(block)
        if self._cont_silence >= SILENCE_END and self._cont_has_speech:
            self._flush_segment()
            return
        if len(self._cont_buf) * BLOCK_SEC >= MAX_SEG:
            self._flush_segment(forced=True)

    @staticmethod
    def _quiet_split_index(buf: list) -> int:
        """Где разрезать длинный сегмент: самое тихое место в хвосте.

        Возвращает индекс в ``buf`` (режется ПЕРЕД ним). 0 — резать негде,
        весь буфер уходит одним сегментом. Ищем только в последних
        MAX_SEG_SEARCH секундах и не отдаём короче MIN_SEG_KEEP.
        """
        if not buf:
            return 0
        block = len(buf[0]) if hasattr(buf[0], "__len__") else 0
        if block <= 0:
            return 0
        per_block = float(BLOCK_SEC)
        search = max(1, int(MAX_SEG_SEARCH / per_block))
        keep = max(1, int(MIN_SEG_KEEP / per_block))
        lo = max(keep, len(buf) - search)
        hi = len(buf) - 1
        if hi <= lo:
            return 0
        energies = []
        for idx in range(lo, hi + 1):
            block_arr = np.asarray(buf[idx], dtype=np.float64)
            energies.append(float(np.sqrt(np.mean(block_arr ** 2))))
        # Самое тихое место; при равенстве берём более позднее (реже режем речь).
        best = min(range(len(energies)), key=lambda i: (energies[i], -i))
        return lo + best

    def _flush_segment(self, forced: bool = False) -> None:
        """Забрать готовый сегмент из аудио-колбэка и отдать воркеру.

        Здесь только лёгкие операции: снимок состояния, сброс VAD и
        постановка в очередь. Всё тяжёлое (обрезка, денойз, диагностика,
        отправка) выполняет `_process_segment` в отдельном потоке.

        forced=True (достигнут MAX_SEG): режем в самом тихом месте хвоста,
        остаток остаётся в буфере и продолжает копиться. Состояние речи не
        сбрасывается, чтобы следующий сегмент не начинался с середины слова
        и не терял начало.
        """
        buf = self._cont_buf
        tail: list = []
        if forced:
            cut = self._quiet_split_index(buf)
            if cut > 0:
                tail = buf[cut:]
                buf = buf[:cut]
        self._cont_buf = tail
        had_speech = self._cont_has_speech
        strong = self._strong_blocks
        if not forced:
            self._cont_has_speech = False
            self._strong_blocks = 0
            self._cont_silence = 0.0
        if not buf or not had_speech:
            return
        cap_sr = int(getattr(self, "_cap_sr", SR_REC) or SR_REC)
        op_id = self._capture_op
        capture = {"frames": int(self._cap_frames),
                   "rms": round(float(self._cap_rms), 6),
                   "peak": round(float(self._cap_peak), 6)}
        if op_id:
            self._capture_op = ""
            if self._cont_on:
                # Новая операция для следующей фразы. Дешёвая запись
                # диагностики остаётся здесь, чтобы op_id следующего
                # сегмента не зависел от скорости воркера.
                self._begin_capture("continuous")
        if forced:
            # Событие нарезки: где именно резали и сколько осталось.
            self._capture_diag("RUNNING", "max_seg_split",
                               split_blocks=len(buf),
                               carried_blocks=len(tail))
        self._ensure_segment_worker()
        try:
            # Считаем сегмент «в работе» ещё до попадания в очередь перевода:
            # между отпусканием PTT и стартом ASR есть окно, в котором
            # русский микрофон возвращался в кабель.
            self._out_seg_pending = int(
                getattr(self, "_out_seg_pending", 0)) + 1
            self._seg_queue.put_nowait(("mic", list(buf), cap_sr, op_id,
                                        capture, int(strong)))
        except queue.Full:
            self._out_seg_pending = max(0, self._out_seg_pending - 1)
            self._seg_dropped += 1
            self._diag_event(event="segment_queue_overflow", dropped=1,
                             pending=self._seg_dropped)

    def _ensure_segment_worker(self) -> None:
        with self._seg_thread_lock:
            if self._seg_worker is not None and self._seg_worker.is_alive():
                return
            # Воркер держит только weakref на движок: QObject не должен жить
            # дольше владельца из-за фонового потока (R-03).
            self._seg_worker = threading.Thread(
                target=LiveEngine._segment_worker_loop,
                args=(weakref.ref(self), self._seg_queue),
                name="auraloom-segment", daemon=True)
            self._seg_worker.start()

    @staticmethod
    def _segment_worker_loop(ref, seg_queue) -> None:
        while True:
            if ref() is None:
                return
            try:
                item = seg_queue.get(timeout=0.5)
            except queue.Empty:
                continue
            engine = None
            try:
                if item is None:
                    return
                engine = ref()
                if engine is None:
                    continue
                kind = item[0]
                if kind == "mic":
                    try:
                        engine._process_segment(*item[1:])
                    finally:
                        engine._out_seg_pending = max(
                            0, int(getattr(engine, "_out_seg_pending", 0)) - 1)
                elif kind == "peer":
                    engine._process_peer_segment(*item[1:])
                elif kind == "peer_partial":
                    engine._process_peer_partial(*item[1:])
            except Exception:  # noqa: BLE001
                # Воркер не должен умирать: иначе очередь застрянет навсегда.
                pass
            finally:
                engine = None
                seg_queue.task_done()

    def _process_segment(self, buf: list, cap_sr: int, op_id: str,
                         capture: dict, strong: int) -> None:
        """Тяжёлая часть обработки сегмента — вне аудио-колбэка."""
        raw = np.concatenate(buf)
        # 2 блока (100 мс) выше порога — минимум, чтобы считать это речью;
        # раньше требовалось 3 блока выше thr*1.5, и тихая речь отсекалась.
        if strong < 2:
            self._diag_stage(raw, raw, None, dropped=True)
            return
        audio = self._trim_silence(raw)
        dur = len(audio) / cap_sr
        if dur < MIN_SPEECH:
            self._diag_stage(raw, audio, None, dropped=True)
            return
        # Было `seg_rms < floor * 2.2`: абсолютный уровень шума комнаты
        # отбрасывал ТИХУЮ речь ещё до нормализации в движке. Теперь решает
        # структура внутри сегмента — речь это или ровный шум.
        if not self._has_speech_structure(audio):
            self._diag_stage(raw, audio, None, dropped=True)
            return
        # Убираем гул/шипение комнаты до отправки в Whisper: высокочастотный
        # фильтр + мягкий гейт по кадрам. Это не «шумодав» уровня RTX Voice,
        # но заметно снижает ложные фразы на фоновом телевизоре/вентиляторе.
        audio = self._denoise(audio)
        self._diag_stage(raw, audio, None)
        if op_id:
            # Фраза дошла до ASR: фиксируем завершение захвата.
            self._capture_diag("SUCCESS", "audio_capture_ok",
                               op_id=op_id, speech_s=round(float(dur), 3))
        tr = self._translator
        if tr is not None and not getattr(tr, "ready", False):
            # Фраза записана, но движок ещё не готов: не теряем это молча.
            try:
                app_diag.get().record_stage(
                    "ASR", "SKIPPED", op_id=op_id,
                    dir="outgoing", reason_code="engine_not_ready",
                    error="фраза записана, но модели ещё не загружены")
            except Exception:
                pass
            return
        self._queue_translate(audio, cap_sr, op_id=op_id, capture=capture)

    @staticmethod
    def _has_speech_structure(audio: np.ndarray) -> bool:
        """В сегменте речь, а не ровный шум: громкие кадры против тихих.

        Сравнение внутри самого сегмента, без абсолютных порогов: у шума
        распределение узкое (отношение ~1,1), у речи — 3…10×. Поэтому
        тихая речь проходит так же, как громкая.
        """
        if audio.size == 0:
            return False
        win = max(1, int(SR_REC * 0.02))
        n = len(audio) // win
        if n < 4:
            return True
        frames = np.asarray(audio, dtype=np.float64)[:n * win]
        frames = frames.reshape(n, win)
        rms = np.sqrt(np.mean(np.square(frames), axis=1))
        quiet = float(np.percentile(rms, 20))
        loud = float(np.percentile(rms, 90))
        return loud > max(quiet * 2.0, 1e-7)

    def _diag_stage(self, raw: np.ndarray, audio: np.ndarray,
                    sr: int | None = None, dropped: bool = False) -> None:
        """Записать уровни этапов в logs/audio_diag.log (если включено)."""
        try:
            # Пакетный импорт, иначе в собранном EXE модуль не попадал в сборку
            # (`missing module named audio_diag`) и диагностика молчала.
            try:
                from qtapp import audio_diag  # noqa: PLC0415
            except ImportError:
                import audio_diag  # noqa: PLC0415
            if not audio_diag.DiagLog.enabled():
                return
            if self._diag is None:
                self._diag = audio_diag.DiagLog(
                    os.path.join(sp.workspace(), "logs", "audio_diag.log"))
            sr = sr or SR_REC
            self._diag.write("capture", audio_diag.segment_metrics(raw, sr))
            self._diag.write("trim", audio_diag.segment_metrics(
                audio, sr, trimmed_from=len(raw)))
            self._diag.write("denoise" if not dropped else "dropped",
                             audio_diag.segment_metrics(audio, sr))
        except Exception:
            pass

    @staticmethod
    def _denoise(audio: np.ndarray) -> np.ndarray:
        """Высокочастотный фильтр (80 Гц) + мягкий гейт тихих кадров."""
        if audio.size < 256:
            return audio
        x = audio.astype(np.float32, copy=True)
        x -= float(x.mean())
        # lowpass через скользящее среднее, highpass = x - lowpass
        n = max(8, int(SR_REC / 80.0))
        if n < len(x):
            cs = np.cumsum(np.pad(x, (n, 0), mode="edge"), dtype=np.float64)
            low = (cs[n:] - cs[:-n]) / float(n)
            x = (x - low).astype(np.float32)
        # гейт: кадры тише фонового шума приглушаем, а не режем в ноль
        win = max(64, int(SR_REC * 0.01))
        count = len(x) // win
        if count >= 4:
            frames = x[:count * win].reshape(count, win)
            rms = np.sqrt((frames.astype(np.float64) ** 2).mean(axis=1))
            floor = float(np.percentile(rms, 15))
            # Мягкий expander: только реально шумные кадры. Агрессивный гейт
            # 0.15 срезал тихие согласные и голос звучал «рваным».
            # Абсолютный порог 0.002 убран: на тихой речи он оказывался выше
            # её же согласных и подрезал окончания. Порог теперь только
            # относительно шума ЭТОГО сегмента.
            thr = floor * 1.4
            gain = np.where(rms < thr, 0.6, 1.0)
            # сглаживаем переходы, чтобы не было щелчков
            kernel = np.ones(3, dtype=np.float64) / 3.0
            gain = np.convolve(gain, kernel, mode="same")
            # Огибающая на ВСЮ длину сигнала, а не на целое число окон:
            # `np.repeat(gain, win)` давал длину count*win, и после обрезки
            # тишины (длина уже не кратна окну) умножение падало с
            # ValueError — фраза терялась целиком.
            envelope = np.interp(np.arange(len(x), dtype=np.float64) / win,
                                 np.arange(len(gain), dtype=np.float64), gain)
            x = (x * envelope).astype(np.float32)
        peak = float(np.abs(x).max()) if x.size else 0.0
        if peak > 0.98:
            x = x / peak * 0.98
        return x

    @staticmethod
    def _trim_silence(audio: np.ndarray) -> np.ndarray:
        if audio.size == 0:
            return audio
        win = int(SR_REC * 0.02)
        n = len(audio) // win
        if n < 3:
            return audio
        frames = audio[:n * win].reshape(n, win)
        energy = np.sqrt((frames.astype(np.float64) ** 2).mean(axis=1))
        peak = float(energy.max())
        if peak <= 0:
            return audio
        # Порог — от пика И от шума самой записи. Раньше было 6 % пика
        # (−24 дБ): тихое окончание слова на фоне громкой фразы попадало
        # ниже этого и срезалось. 0.0002 (−74 dBFS) — только защита от
        # нуля, чтобы на чис той тишине не тянуть шум.
        noise = float(np.percentile(energy, 10))
        thr = max(peak * 0.03, noise * 1.8, 0.0002)
        loud = np.where(energy > thr)[0]
        if loud.size == 0:
            return audio
        start = max(0, (loud[0] - int(0.25 / 0.02)) * win)
        end = min(len(audio), (loud[-1] + 1 + int(0.25 / 0.02)) * win)
        return audio[start:end]

    # ==================================================================
    # ОТПРАВКА НА ПЕРЕВОД
    # ==================================================================
    def _queue_translate(self, pcm: np.ndarray, sr: int,
                         op_id: str | None = None,
                         capture: dict | None = None) -> None:
        """Поставить фразу в очередь.

        op_id и метрики захвата можно передать явно (так делает воркер
        сегмента). Без них берутся поля экземпляра — старый контракт,
        который патчат тесты и заглушки с сигнатурой (pcm, sr).
        """
        if self._translator is None or not self._translator.ready:
            return
        if op_id is None:
            op_id = str(getattr(self, "_send_op", "") or "")
            capture = dict(getattr(self, "_send_capture", {}) or {})
            self._send_op = ""
            self._send_capture = {}
        with self._queue_lock:
            # Очередь исходящего ограничена, но при перегрузке речь НЕ
            # выбрасывается: соседние сегменты одной реплики склеиваются,
            # пока это укладывается в окно Whisper. Только если склейка
            # невозможна (разные частоты), теряем самый старый сегмент —
            # и это явно фиксируется в диагностике, а не молча.
            if len(self._queue) >= MAX_QUEUE and not self._merge_oldest():
                self._queue.pop(0)
                self._dropped += 1
                self._diag_event(event="outgoing_queue_overflow",
                                 dropped=1, pending=len(self._queue))
            self._queue.append((pcm, sr, str(op_id or ""),
                                dict(capture or {})))
        self._pump_queue()

    def _merge_oldest(self) -> bool:
        """Склеить два самых старых сегмента очереди. Вызывать под замком.

        Склейка сохраняет порядок и не теряет слова: это одна и та же
        исходящая речь, разрезанная MAX_SEG. Ограничение MAX_MERGE_SEC
        держит вход в окне Whisper.
        """
        if len(self._queue) < 2:
            return False
        first = self._queue[0]
        second = self._queue[1]
        if int(first[1]) != int(second[1]):
            return False
        pcm = np.concatenate([np.asarray(first[0]), np.asarray(second[0])])
        if len(pcm) / float(max(1, int(first[1]))) > MAX_MERGE_SEC:
            return False
        cap_a = dict(first[3] or {})
        cap_b = dict(second[3] or {})
        capture = {
            "frames": int(cap_a.get("frames", 0)) + int(cap_b.get("frames", 0)),
            "rms": max(float(cap_a.get("rms", 0.0)),
                       float(cap_b.get("rms", 0.0))),
            "peak": max(float(cap_a.get("peak", 0.0)),
                        float(cap_b.get("peak", 0.0))),
            "merged_segments": int(cap_a.get("merged_segments", 1))
            + int(cap_b.get("merged_segments", 1)),
        }
        self._queue[:2] = [(pcm, first[1], first[2] or second[2], capture)]
        return True

    def _queue_pending(self) -> bool:
        with self._queue_lock:
            return bool(self._queue)

    def _pump_queue(self) -> None:
        # Вызывается из GUI-потока и из воркера сегмента. Один проход за
        # раз: иначе две фразы могли уйти в движок одновременно.
        if not self._pump_guard.acquire(blocking=False):
            return
        try:
            t = self._translator
            if t is None or not t.ready or t.busy:
                return
            with self._queue_lock:
                if not self._queue:
                    return
                pcm, sr, op_id, capture = self._queue.pop(0)
            if t.translate_pcm(pcm, sr, self._noise, op_id=op_id,
                               capture=capture):
                self._set_busy(True)
                self.capturedAudio.emit(len(pcm) / sr)
        finally:
            self._pump_guard.release()

    def _set_busy(self, flag: bool) -> None:
        if self._busy == flag:
            return
        self._busy = flag
        self.busyChanged.emit(flag)

    # ==================================================================
    # ВОСПРОИЗВЕДЕНИЕ
    # ==================================================================
    def _log_play(self, text: str) -> None:
        """Записать в лог профиля, что происходит с выводом звука.

        Без этого поломка вывода выглядела как «перевод пропал»: ошибка
        открытия устройства молча глоталась.
        """
        try:
            tr = self._translator
            if tr is not None:
                tr._diag_log("[play] " + text)
        except Exception:
            pass
        try:
            self.logLine.emit(text)
        except Exception:
            pass

    @staticmethod
    def _resample(data: np.ndarray, src: int, dst: int) -> np.ndarray:
        """Линейный ресемплинг (scipy в EXE нет)."""
        if data is None or len(data) == 0:
            return data
        if not src or not dst or int(src) == int(dst):
            return data
        n_out = int(round(len(data) * float(dst) / float(src)))
        if n_out <= 0:
            return data
        x_in = np.arange(len(data), dtype=np.float64)
        x_out = np.linspace(0, len(data) - 1, n_out)
        return np.interp(x_out, x_in, data).astype(np.float32)

    @staticmethod
    def _resample_continuous(data: np.ndarray, src: int, dst: int,
                             carry: float = 0.0):
        """Ресемплинг с переносом фазы между чанками.

        Возвращает (out, next_carry). Позиция каждого выходного сэмпла в
        входном сигнале: carry + k * src/dst (в сэмплах текущего чанка).
        Без переноса каждый чанк начинался бы заново, и на границе
        появлялся разрыв/дубль. carry < src/dst всегда.
        """
        arr = np.asarray(data, dtype=np.float32)
        if arr.size == 0:
            return arr, float(carry)
        if not src or not dst or int(src) == int(dst):
            return arr, 0.0
        step = float(src) / float(dst)
        carry = float(carry) % step
        n = len(arr)
        if carry > n - 1e-9:
            return np.zeros(0, dtype=np.float32), carry - n
        count = int(np.floor((n - 1e-9 - carry) / step)) + 1
        positions = carry + np.arange(count, dtype=np.float64) * step
        out = np.interp(positions, np.arange(n, dtype=np.float64), arr)
        next_carry = carry + count * step - n
        return out.astype(np.float32), next_carry

    def _diag_audio(self, status: str, reason: str, route: str,
                    op: str = "") -> None:
        op = op or self._diag_audio_op
        if not op:
            return
        try:
            app_diag.get().record_stage(
                "AUDIO_OUTPUT", status, op_id=op, route=route,
                reason_code=reason)
        except Exception:
            pass

    def _diag_audio_ok(self, route: str, op: str = "") -> None:
        """Успех вывода — только когда звук реально пошёл (не при приёме)."""
        op = op or self._diag_audio_op
        if not op or self._diag_audio_done == op:
            return
        self._diag_audio_done = op
        self._diag_audio("SUCCESS", f"{route}_started", route, op)

    # ---------- диагностика воспроизведения (Stage 3, шаг 1) ----------
    @staticmethod
    def _request_seq(request_id: str) -> int:
        try:
            return int(str(request_id).rsplit("-", 1)[-1])
        except Exception:
            return 0

    def _bridge_metrics(self):
        bridge = self.bridge
        if bridge is not None and getattr(bridge, "running", False):
            metrics = getattr(bridge, "metrics", None)
            if isinstance(metrics, playback_metrics.PlaybackMetrics):
                return metrics
        return None

    def _playback_diag_records(self, records, reason: str,
                              status: str = "SUCCESS") -> None:
        """Отправить сводку по запросам в СУЩЕСТВУЮЩУЮ диагностику.

        Вызывается только из GUI-потока (не из аудио-колбэка). В событие
        попадают только числовые метрики и короткий request_id/op_id:
        ни текста фраз, ни аудио, ни путей.
        """
        for rec in records or []:
            try:
                if (rec.get("terminal_state") == "completed"
                        and int(rec.get("total_samples_pushed") or 0) == 0):
                    # Пустая запись второго возможного sink: не шумим.
                    continue
                request_id = str(rec.get("request_id") or "")
                sink = str(rec.get("sink") or "")
                route = {"cable_out": "bridge", "monitor_out": "monitor",
                         "playback_out": "playback",
                         "incoming_out": "monitor"}.get(sink, "bridge")
                direction = ("incoming" if request_id.startswith("in-")
                             else "outgoing")
                seq = self._request_seq(request_id)
                sr = int(rec.get("sample_rate") or 0)
                op_id = str(rec.get("op_id") or "")
                app_diag.get().record_stage(
                    "AUDIO_OUTPUT", status, op_id=op_id, dir=direction,
                    route=route, seq=seq, sr=sr,
                    frames=int(rec.get("total_samples_consumed") or 0),
                    duration_ms=int(rec.get("played_ms") or 0),
                    queue=int(rec.get("buffered_samples") or 0),
                    dropped=int(rec.get("total_samples_discarded") or 0),
                    reason_code=reason)
                starved = int(rec.get("starved_frames") or 0)
                if starved:
                    app_diag.get().record_stage(
                        "AUDIO_OUTPUT", "SUCCESS", op_id=op_id,
                        dir=direction, route=route, seq=seq, sr=sr,
                        frames=starved,
                        duration_ms=int(starved * 1000 / max(1, sr)),
                        reason_code="underrun")
            except Exception:
                pass

    def _note_incoming_created(self, request_id: str, op_id: str = "") -> None:
        """Зафиксировать создание входящего запроса до прихода чанков.

        Нужно для request lifetime и queue wait: «создан» — это отправка на
        синтез, «поставлен в очередь» — приход первого чанка в sink.
        """
        try:
            self.metrics.ledger("incoming_out", lc.SR_TTS).note_created(
                request_id, op_id=op_id)
            bridge_metrics = self._bridge_metrics()
            if bridge_metrics is not None:
                bridge_metrics.ledger("monitor_out").note_created(
                    request_id, op_id=op_id)
        except Exception:
            pass

    def _finish_playback_request(self, request_id: str) -> None:
        """Отметить конец синтеза. Событие уйдёт, когда буфер доиграет."""
        for metrics in (self.metrics, self._bridge_metrics()):
            if metrics is not None:
                metrics.finish(request_id)

    def _fail_playback_request(self, request_id: str,
                               reason: str = "operation_failed") -> None:
        for metrics in (self.metrics, self._bridge_metrics()):
            if metrics is None:
                continue
            metrics.fail(request_id, reason)
        self._drain_playback_diag()

    def _reject_playback_request(self, request_id: str, reason: str) -> None:
        """Чанк отброшен до очереди (floor): это не откат уже played."""
        records = []
        for metrics in (self.metrics, self._bridge_metrics()):
            if metrics is None:
                continue
            metrics.reject(request_id, reason)
            for sink in metrics.snapshot().get("sinks", []):
                for rec in sink.get("requests", []):
                    if (rec.get("request_id") == request_id
                            and rec.get("rejected_chunks")):
                        records.append(rec)
        self._playback_diag_records(records, reason, status="SKIPPED")

    def _drain_playback_diag(self) -> None:
        """Отправить в диагностику записи, завершённые после прошлого опроса.

        Вызывается из GUI-потока (`_poll`): сам аудио-колбэк ничего не
        пишет на диск и не берёт глобальных замков.
        """
        for metrics in (self.metrics, self._bridge_metrics()):
            if metrics is None:
                continue
            for rec in metrics.claim_terminal():
                state = rec.get("terminal_state")
                if state == "completed":
                    reason = "complete"
                else:
                    reason = (rec.get("cancel_reason") or state or "failed")
                self._playback_diag_records([rec], reason)

    def _drain_acks(self) -> None:
        """Отправить подтверждённые ACK воспроизведения движку.

        Вызывается только из GUI-потока (`_poll`), никогда из аудио-колбэка.
        Ledger - единственный источник данных: ACK лишь читает его счётчики.
        Пока движок занят синтезом или командой, в stdin ничего не пишется:
        отложенные события остаются в ограниченной очереди трекера (по
        одному последнему на запрос), поэтому GUI не блокируется на полном
        канале, а потеря/задержка ACK не влияет на звук и ledger.
        """
        t = self._translator
        if t is None or not getattr(t, "ack_supported", False):
            return
        gen = int(getattr(t, "_proc_gen", 0) or 0)
        if gen != self._ack_engine_gen:
            # Новый процесс движка: старые ACK не пересекают границу.
            self._ack_engine_gen = gen
            self._ack_hub.reset_engine()
        now = time.monotonic()
        if now < self._ack_next_at:
            return
        self._ack_next_at = now + ACK_INTERVAL_SEC
        for metrics in (self.metrics, self._bridge_metrics()):
            if metrics is None:
                continue
            for view in metrics.ack_views():
                self._ack_hub.note_snapshot(view.get("sink", ""), view)
        # M3: во время синтеза главный цикл движка свободен (синтез в рабочем
        # потоке), поэтому ACK можно писать - они не должны ждать конца
        # фразы. Откладываем только на время загрузки/команды, которая
        # реально держит главный цикл.
        blocked = self._loading or (
            bool(self._active_cmd)
            and self._active_cmd not in ("translate", "speak",
                                         "incoming_speak"))
        if blocked:
            # Движок занят: не пишем в stdin, события остаются отложенными.
            return
        for event in self._ack_hub.flush(ACK_BATCH):
            if t.send_ack(event):
                self._ack_sent += 1
            else:
                self._ack_dropped += 1
                break

    def _emit_audio(self, pcm: np.ndarray, op_id: str = "",
                    request_id: str = "") -> None:
        if pcm is None or len(pcm) == 0:
            return
        op = op_id or self._diag_audio_op
        request_id = request_id or "unattributed"
        bridge = self.bridge
        if bridge is not None and getattr(bridge, "running", False):
            try:
                # Громкости раздельные: phrase_gain — что уходит в кабель
                # (ползунок «Перевод в кабеле»), monitor_gain — что слышит
                # игрок в наушниках («Перевод в наушниках»). Раньше мост
                # получал уже усиленный PCM и фиксированный monitor_gain,
                # поэтому ползунок наушников ничего не менял.
                bridge.set_gains(phrase_gain=self._volume)
                if isinstance(getattr(bridge, "metrics", None),
                              playback_metrics.PlaybackMetrics):
                    ok = bridge.push_pcm(pcm, lc.SR_TTS,
                                         request_id=request_id, op_id=op)
                else:
                    # Совместимость с тестовыми/старыми заглушками моста.
                    ok = bridge.push_pcm(pcm, lc.SR_TTS)
                if ok:
                    # Приём в очередь моста — ещё не воспроизведение.
                    self._diag_audio("RUNNING", "queued", "bridge", op)
                    self._bridge_op = op
                    try:
                        self._bridge_frames0 = int(
                            bridge.status().get("played_frames") or 0)
                    except Exception:
                        self._bridge_frames0 = 0
                    return
            except Exception as exc:  # noqa: BLE001
                if self._bridge_note != str(exc):
                    self._bridge_note = str(exc)
                    self._log_play(f"мост не принял аудио: {exc}")
                try:
                    app_diag.get().record_stage(
                        "AUDIO_OUTPUT", "FAILED",
                        op_id=self._diag_audio_op,
                        reason_code="bridge_error", error=str(exc))
                except Exception:
                    pass
        if self._volume != 1.0:
            pcm = np.clip(pcm * self._volume, -1.0, 1.0)
        # Обратная связь до замка: ожидание места не блокирует колбэк.
        self._play_queue.wait_for_space(PCM_PUSH_WAIT_SEC)
        with self._play_lock:
            sr = self._play_sr or lc.SR_TTS
            chunk = self._resample(pcm, lc.SR_TTS, sr)
            res = self._play_queue.push(
                chunk, request_id, policy=audio_queue.TTS, wait_sec=0.0)
            ledger = self.metrics.ledger("playback_out", sr)
            if res.accepted:
                self._playback_op = op
                ledger.note_push(request_id, len(chunk), op_id=op)
            else:
                # Явная ошибка вместо тихой потери: запрос завершается,
                # остаток его чанков снимается, следующий начнётся заново.
                self._play_overflow += 1
                self._play_queue.drop_request(request_id)
                ledger.note_created(request_id)
                ledger.fail(request_id, "playback_queue_overflow")
        if not res.accepted:
            self._log_play(
                f"очередь воспроизведения переполнена: {request_id} "
                f"прерван ({res.reason})")
            return
        self._diag_audio("RUNNING", "queued", "playback", op)
        self._ensure_playback()

    # Частоты, которые пробуем открыть на выходе по очереди. 24 кГц нет у
    # WASAPI-кабеля, поэтому перебираем до рабочей.
    PLAYBACK_RATES = (lc.SR_TTS, 48000, 44100, 32000, 16000)

    def _ensure_playback(self) -> None:
        import sounddevice as sd
        with self._play_lock:
            if self._playing or not self._play_queue:
                return
            self._playing = True
            out = self._out_idx
            current = self._play_sr
        rates = ([current] if current else []) + [
            r for r in self.PLAYBACK_RATES if r != current]
        err = None
        stream = None
        rate = 0
        for candidate in rates:
            try:
                stream = sd.OutputStream(
                    device=out, channels=1, samplerate=candidate,
                    dtype="float32", blocksize=int(candidate * 0.05),
                    callback=self._play_callback)
            except Exception as exc:  # noqa: BLE001
                err = exc
                stream = None
                continue
            # Публикация ДО старта (тот же контракт, что D-20 для входящего
            # пути): колбэк может выполниться сразу после start() и обязан
            # видеть очередь уже в домене частоты потока и фактическую
            # частоту. Иначе source-rate сэмплы учитывались бы по чужой
            # частоте (played_ms ×2). start() - вне замка: колбэк берёт
            # тот же _play_lock.
            orphan = False
            with self._play_lock:
                if not self._play_queue:
                    orphan = True
                else:
                    if candidate != self._play_sr:
                        src = self._play_sr or lc.SR_TTS
                        self._play_queue.set_sample_rate(candidate)
                        if src != candidate:
                            lengths = self._play_queue.rescale(
                                lambda ch: self._resample(ch, src, candidate))
                        else:
                            lengths = [item.size for item in self._play_queue]
                        self._play_sr = candidate
                        self.metrics.ledger(
                            "playback_out", candidate).rescale(lengths)
                    self._play_stream = stream
            if orphan:
                # Очередь очищена, пока открывались: поток ещё не запущен и
                # никому не опубликован - закрываем без stop().
                with self._play_lock:
                    if self._play_stream is stream:
                        self._play_stream = None
                    if not self._play_queue:
                        self._playing = False
                try:
                    stream.close()
                except Exception:
                    pass
                return
            try:
                stream.start()
            except Exception as exc:  # noqa: BLE001
                err = exc
                with self._play_lock:
                    if self._play_stream is stream:
                        self._play_stream = None
                try:
                    stream.close()
                except Exception:
                    pass
                stream = None
                # _play_sr остаётся доменом очереди: следующий кандидат
                # ресемплит уже из него, а не из старой частоты.
                continue
            rate = candidate
            break
        if stream is None:
            with self._play_lock:
                self._playing = False
                # не копим минуты тишины в памяти; выброшенное учитываем
                # в ledger, иначе метаданные разойдутся с очередью
                ledger = self.metrics.ledger(
                    "playback_out", self._play_sr or lc.SR_TTS)
                while self._play_queue and \
                        self._play_queue.frames > lc.SR_TTS * 20:
                    lost = self._play_queue.pop(0)
                    ledger.note_drop(len(lost))
            note = f"выход не открылся: {err}"
            if note != self._play_note:
                self._play_note = note
                self._log_play(note)
            return
        note = f"выход {rate} Гц" + ("" if out is None else f", устройство {out}")
        if note != self._play_note:
            self._play_note = note
            self._log_play("воспроизведение — " + note)
        # Поток действительно запущен: только теперь AUDIO_OUTPUT успешен.
        self._diag_audio_ok("playback", self._playback_op)
        self._playback_op = ""
        threading.Thread(target=self._drain_play, daemon=True).start()

    def _play_callback(self, outdata, frames, time_info, status) -> None:
        # Исключение в аудио-колбэке PortAudio трактует как отказ потока:
        # дальше он молчит до переоткрытия. Поэтому глушим всё здесь.
        try:
            need = outdata.shape[0]
            out = np.zeros(need, dtype=np.float32)
            filled = 0
            metrics = getattr(self, "metrics", None)
            ledger = (metrics.ledger("playback_out", self._play_sr)
                      if metrics is not None else None)
            with self._play_lock:
                consumed, stale = self._play_queue.take_into(out)
                filled = sum(taken for _rid, taken in consumed)
                if ledger is not None:
                    for _rid, taken in consumed:
                        try:
                            ledger.note_take(taken)
                        except Exception:
                            pass
                    if stale:
                        try:
                            ledger.note_drop(stale)
                        except Exception:
                            pass
                        self._play_stale += stale
            if ledger is not None:
                try:
                    ledger.note_callback(need, filled)
                except Exception:
                    pass
            outdata[:, 0] = out
        except Exception:
            try:
                outdata.fill(0)
            except Exception:
                pass

    def _drain_play(self) -> None:
        # Пауза перед закрытием: между фразами поток не переоткрываем.
        # Каждое открытие/закрытие — шанс, что устройство (WASAPI-кабель)
        # откажет, и перевод пропадёт.
        idle = 0.0
        while True:
            time.sleep(0.2)
            with self._play_lock:
                if self._play_queue:
                    idle = 0.0
                    continue
                idle += 0.2
                if idle < 2.0:
                    continue
                stream = self._play_stream
                self._play_stream = None
                self._playing = False
            if stream is not None:
                try:
                    stream.stop()
                    stream.close()
                except Exception:
                    pass
            break

    def _playback_busy(self) -> bool:
        with self._play_lock:
            if self._play_queue:
                return True
        return self._playing

    def _clear_play(self) -> None:
        with self._play_lock:
            self._play_queue.clear()
            self.metrics.cancel("clear_play", sinks=("playback_out",))
        try:
            if self._play_stream is not None:
                self._play_stream.stop()
                self._play_stream.close()
        except Exception:
            pass
        self._play_stream = None
        self._playing = False
        self._drain_playback_diag()

    # ==================================================================
    # DUCING (заглушение русского в кабеле)
    # ==================================================================
    def _duck_reasons(self) -> list[str]:
        """Почему русский микрофон сейчас должен быть заглушён.

        Именно этот список — единственный источник правды и для заглушки,
        и для диагностики. Раньше непрерывного режима здесь не было, и
        между фразами проверка возвращала False: собеседник слышал русский
        в паузах посреди непрерывного перевода.
        """
        reasons = []
        if self._cont_on:
            reasons.append("continuous")
        if self._hold_on:
            reasons.append("ptt")
        if self._hold_wait_play:
            reasons.append("ptt_tail")
        if self._busy:
            reasons.append("engine_busy")
        if self._queue_pending():
            # Фразы, ещё не отправленные в движок, тоже «активный перевод»:
            # без этого русский микрофон возвращался в кабель в промежутке
            # между сегментами длинной реплики.
            reasons.append("outgoing_queue")
        if int(getattr(self, "_out_seg_pending", 0)) > 0:
            # Сегмент уже нарезан, но ещё не дошёл до очереди перевода
            # (воркер делает ASR/MT). Это тоже активный перевод.
            reasons.append("segment_worker")
        if self._playback_busy():
            reasons.append("playback")
        if self._bridge_pending():
            reasons.append("bridge_pending")
        return reasons

    def _update_duck(self) -> None:
        """Глушить микрофон в кабеле, пока звучит или готовится перевод."""
        self._maintain_incoming()
        bridge = self.bridge
        # Подавление захвата не зависит от наличия моста: считаем его
        # всегда, иначе завершение одного направления снимало защиту,
        # пока другое ещё звучало.
        try:
            self._recompute_capture_suppression()
        except Exception:
            pass
        if bridge is None or not getattr(bridge, "running", False):
            self._duck_state = None
            return
        # «Фильтр русского»: пока идёт захват (PTT или непрерывный режим),
        # русский в кабель НЕ идёт вообще — ни до первого слова перевода,
        # ни между фразами, ни после отпускания клавиши, пока не доиграл
        # последний чанк.
        reasons = self._duck_reasons()
        need = bool(reasons)
        try:
            bridge.set_duck(need)
        except Exception:
            pass
        if need != self._duck_state:
            self._duck_state = need
            self._diag_event(event="duck", ducked=need, reasons=reasons,
                       hold=self._hold_on, hold_tail=self._hold_wait_play,
                       continuous=self._cont_on, busy=self._busy,
                       bridge_pending=self._bridge_pending(),
                       playback=self._playback_busy())
        self._check_bridge(bridge)

    def _diag_event(self, **fields) -> None:
        """Строка в workspace/logs/diagnostics.log (машинные состояния)."""
        try:
            import json
            logs = os.path.join(sp.workspace(), "logs")
            os.makedirs(logs, exist_ok=True)
            line = {"ts": time.strftime("%Y-%m-%d %H:%M:%S"), **fields}
            with open(os.path.join(logs, "diagnostics.log"), "a",
                      encoding="utf-8") as fh:
                fh.write(json.dumps(line, ensure_ascii=False) + "\n")
        except Exception:
            pass

    def _monitor_text(self, status: dict) -> str:
        """Что показать игроку про мониторинг исходящего перевода."""
        if not status.get("monitor"):
            return "мониторинг в наушники выключен"
        name = status.get("monitor_name") or f"устройство {status['monitor']}"
        if status.get("monitor_ok"):
            return f"наушники: «{name}» · поток открыт"
        err = status.get("monitor_error") or "поток не открылся"
        return f"наушники: «{name}» · ошибка: {err}"

    def _check_bridge(self, bridge) -> None:
        """Раз в секунду: жив ли выход моста и не теряются ли чанки."""
        now = time.monotonic()
        if now - self._bridge_check < 1.0:
            return
        self._bridge_check = now
        try:
            note = self._monitor_text(bridge.status())
            if note != self._monitor_note:
                self._monitor_note = note
                self.monitorChanged.emit()
                self._diag_event(event="monitor", status=note)
        except Exception:
            pass
        try:
            msg = bridge.ensure_alive()
            if msg and msg != self._bridge_note:
                self._bridge_note = msg
                self._log_play("мост: " + msg)
            dropped = int(bridge.stream_dropped)
            if dropped != self._bridge_dropped:
                self._bridge_dropped = dropped
                self._log_play(
                    f"мост: очередь переполнена, потеряно чанков {dropped} "
                    f"(~{bridge.stream_dropped_sec:.1f} с)")
        except Exception:
            pass

    @Property(str, notify=monitorChanged)
    def monitorStatus(self) -> str:
        """Мониторинг исходящего перевода в наушниках: устройство и ошибка."""
        return self._monitor_note

    @Slot(result=str)
    def monitorInfo(self) -> str:
        return self._monitor_note

    def _duck(self, flag: bool) -> None:
        bridge = self.bridge
        if bridge is not None and getattr(bridge, "running", False):
            try:
                bridge.set_duck(flag)
            except Exception:
                pass

    # ==================================================================
    # ЗАХВАТ ЗВУКА СОБЕСЕДНИКОВ
    # ==================================================================
    @Slot(result=bool)
    def startCapture(self) -> bool:
        if self._capture_on:
            return True
        try:
            from wasapi_loopback import (
                LoopbackCapture, CaptureMode, list_output_devices_with_loopback)
        except Exception as exc:
            self.errorMessage.emit(f"захват недоступен: {exc}")
            return False
        if self._loopback is None:
            self._loopback = LoopbackCapture(
                on_pcm=self._on_loopback_pcm,
                on_status=lambda status, msg: self.logLine.emit(f"захват: {msg}"),
                on_level=self._on_capture_level)
            self._configure_capture_device(list_output_devices_with_loopback,
                                           CaptureMode)
        ok = self._loopback.start()
        self._capture_on = bool(ok)
        self.captureChanged.emit(self._capture_on)
        if ok:
            # Захват и входящий перевод — одно и то же действие: если
            # пользователь запустил захват, озвучка входящего должна быть
            # включена, иначе текст появляется, а звука в наушниках нет.
            st = getattr(self, "_state_obj", None)
            if st is not None:
                try:
                    # AppState хранит incoming_on и синхронизирует движок;
                    # setIncoming (не setIncomingEnabled) — его публичный слот.
                    st.setIncoming(True)
                except Exception:
                    self._incoming_on = True
                    try:
                        st._incoming_on = True
                    except Exception:
                        pass
            else:
                self._incoming_on = True
        if not ok:
            self.errorMessage.emit(self._loopback.get_status_message())
        return self._capture_on

    def _configure_capture_device(self, list_outputs, capture_mode) -> None:
        """Выбрать loopback-устройство: звук игры, а не наш же кабель."""
        try:
            outs = list_outputs()
        except Exception:
            outs = []
        pick = None
        for dev in outs:
            name = str(dev.get("name") or "").lower()
            if dev.get("loopback_index") is None:
                continue
            if "cable" in name:
                continue
            pick = dev
            break
        if pick is None:
            for dev in outs:
                if dev.get("loopback_index") is not None:
                    pick = dev
                    break
        if pick is None:
            return
        try:
            self._loopback.set_mode(capture_mode.WASAPI_ENDPOINT)
            self._loopback.set_device(int(pick["index"]),
                                      int(pick.get("sample_rate") or 48000))
            self.logLine.emit(f"захват собеседника: {pick.get('name', '')}")
        except Exception:
            pass

    @Slot()
    def stopCapture(self) -> None:
        self._stop_capture()

    def _stop_capture(self) -> None:
        if self._loopback is not None:
            try:
                self._loopback.stop()
            except Exception:
                pass
        self._capture_on = False
        self._peer_buf = []
        self._peer_speech = False
        self._peer_silence = 0.0
        self._peer_strong = 0
        self._peer_level = 0.0
        self.captureChanged.emit(False)

    def _on_loopback_pcm(self, pcm, sr: int) -> None:
        """Системный звук -> фразы собеседника -> движок.

        Раньше сюда шёл КАЖДЫЙ блок (десятки миллисекунд): распознавать
        такое бессмысленно. Теперь копим звук и отправляем фразу по паузам.
        """
        tr = self._translator
        if tr is None or not tr.ready:
            return
        if self._incoming_gate_closed():
            # Играет наш русский перевод — в ASR его не отдаём (нет петли).
            # Но секунды не теряем молча: считаем, сколько loopback выброшено.
            self._peer_buf = []
            self._note_incoming_gate_drop(pcm, sr)
            return
        try:
            block = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0
        except Exception:
            return
        if block.size == 0:
            return
        sr = int(sr)
        if sr != self._peer_sr and self._peer_buf:
            self._flush_peer_segment()
        self._peer_sr = sr
        block_sec = len(block) / float(sr)
        rms = float(np.sqrt((block.astype(np.float64) ** 2).mean()))
        self._peer_rms.append(rms)
        if len(self._peer_rms) > 400:
            self._peer_rms.pop(0)
        floor = float(np.percentile(self._peer_rms, 20)) if self._peer_rms else 0.0
        self._peer_noise = floor
        thr = max(floor * 2.5, 0.004)
        if rms > thr:
            self._peer_speech = True
            self._peer_silence = 0.0
            if rms > thr * 1.6:
                self._peer_strong += 1
        else:
            self._peer_silence += block_sec
        self._peer_buf.append(block)
        db = 20.0 * float(np.log10(max(rms, 1e-6)))
        lvl = max(0.0, min(1.0, (db + 55.0) / 55.0))
        self._peer_level = max(lvl, self._peer_level * 0.6)
        self._peer_acc += block_sec
        # Промежуточное распознавание раз в ~0.9 с речи: показываем текст,
        # но не переводим и не озвучиваем его.
        import time as _t
        if (self._peer_speech and self._incoming_on
                and self._peer_acc - self._peer_partial_acc >= 0.9
                and _t.time() - self._peer_partial_t >= 0.7):
            self._peer_partial_acc = self._peer_acc
            self._peer_partial_t = _t.time()
            self._send_peer_partial()
        if self._peer_silence >= self._peer_join_end and self._peer_speech:
            self._flush_peer_segment()
        elif len(self._peer_buf) * block_sec >= PEER_MAX_SEG:
            self._flush_peer_segment()

    def _note_incoming_gate_drop(self, pcm, sr: int) -> None:
        """Учесть loopback-секунды, выброшенные гейтом во время озвучки.

        Раз в 5 секунд пишет событие в диагностику: без этого «входящее
        плохо слышно» нельзя было отличить от «мы сами его выбросили,
        пока играл русский перевод».
        """
        try:
            seconds = len(pcm) / 2.0 / max(1, int(sr))
        except Exception:
            return
        self._peer_gate_dropped_s += max(0.0, seconds)
        now = time.monotonic()
        if now - self._peer_gate_note_t < 5.0:
            return
        self._peer_gate_note_t = now
        dropped = self._peer_gate_dropped_s
        self._peer_gate_dropped_s = 0.0
        try:
            app_diag.get().record({
                "event": "incoming_gate_dropped",
                "seconds": round(dropped, 2),
                "window_s": 5,
            })
        except Exception:
            pass

    def set_peer_join_end(self, seconds: float) -> float:
        """Окно ожидания паузы собеседника, сек (0,4–3,0)."""
        try:
            value = float(seconds)
        except (TypeError, ValueError):
            return self._peer_join_end
        self._peer_join_end = min(3.0, max(0.4, value))
        self.logLine.emit(
            f"окно паузы собеседника: {self._peer_join_end:.2f} с")
        return self._peer_join_end

    def _flush_peer_segment(self) -> None:
        """Забрать фразу собеседника из колбэка и отдать воркеру.

        В аудио-колбэке остаются только снимок состояния и сброс VAD:
        обрезка, конвертация и запись в stdin движка идут в отдельном потоке.
        """
        buf = self._peer_buf
        had_speech = self._peer_speech
        strong = self._peer_strong
        sr = self._peer_sr
        self._peer_buf = []
        self._peer_speech = False
        self._peer_strong = 0
        self._peer_silence = 0.0
        self._peer_acc = 0.0
        self._peer_partial_acc = 0.0
        self._peer_partial = ""
        self.peerPartialChanged.emit()
        if not buf or not had_speech or strong < 3:
            return
        self._ensure_segment_worker()
        try:
            self._seg_queue.put_nowait(("peer", list(buf), int(sr),
                                        int(strong)))
        except queue.Full:
            self._seg_dropped += 1

    def _process_peer_segment(self, buf: list, sr: int, strong: int) -> None:
        """Тяжёлая часть обработки фразы собеседника (вне колбэка)."""
        tr = self._translator
        if tr is None or not tr.ready:
            return
        audio = self._trim_silence(np.concatenate(buf))
        dur = len(audio) / float(sr)
        if dur < PEER_MIN_SPEECH:
            return
        seg_rms = float(np.sqrt((audio.astype(np.float64) ** 2).mean()))
        floor = self._peer_noise if self._peer_noise > 0 else 0.001
        if seg_rms < floor * 2.0:
            return
        # Режем на небольшие куски: одна огромная JSON-строка (18 с PCM)
        # терялась при записи в stdin движка на Windows. Куски — это
        # ТОЛЬКО транспорт: флаг last говорит движку склеить их обратно,
        # иначе каждые 5 с переводились как отдельные реплики без контекста.
        step = max(1, int(PEER_SEND_CHUNK * sr))
        min_part = int(0.2 * sr)
        parts: list[np.ndarray] = []
        for i in range(0, len(audio), step):
            part = audio[i:i + step]
            if len(part) < min_part:
                if parts:
                    # короткий хвост приклеиваем к предыдущему куску:
                    # отдельный кусок < 0,2 с движок всё равно отбросил бы
                    parts[-1] = np.concatenate([parts[-1], part])
                continue
            parts.append(part)
        sent = 0
        self._peer_phrase += 1
        for k, part in enumerate(parts):
            pcm = (np.clip(part, -1.0, 1.0) * 32767).astype(np.int16).tobytes()
            if not tr.send_peer_pcm(pcm, sr, last=(k == len(parts) - 1),
                                    phrase=self._peer_phrase):
                break
            sent += 1
        err = getattr(tr, "last_send_error", "")
        if sent:
            self.logLine.emit(
                f"фраза собеседника на разбор ({dur:.1f} с, {sent} част.)")
            if err:
                self.errorMessage.emit(f"движок не принял звук: {err}")
        elif err:
            self.errorMessage.emit(f"движок не принял звук собеседника: {err}")

    def _send_peer_partial(self) -> None:
        """Поставить срез незаконченной реплики в очередь (только показ).

        В колбэке — только снимок буфера: склейка и отправка идут в воркере.
        Промежуточный срез можно потерять, это не реплика, поэтому при
        переполнении очереди он просто пропускается.
        """
        tr = self._translator
        if tr is None or not tr.ready or not self._peer_buf:
            return
        self._ensure_segment_worker()
        try:
            self._seg_queue.put_nowait(("peer_partial", list(self._peer_buf),
                                        int(self._peer_sr)))
        except queue.Full:
            pass

    def _process_peer_partial(self, buf: list, sr: int) -> None:
        tr = self._translator
        if tr is None or not tr.ready:
            return
        try:
            audio = np.concatenate(buf)
        except Exception:
            return
        # не больше 12 секунд: промежуточный срез нужен только для показа
        max_len = int(12.0 * sr)
        if len(audio) > max_len:
            audio = audio[-max_len:]
        pcm = (np.clip(audio, -1.0, 1.0) * 32767).astype(np.int16).tobytes()
        try:
            tr.send_peer_pcm(pcm, sr, partial=True)
        except Exception:
            pass

    def _incoming_enabled(self) -> bool:
        """Включён ли входящий перевод — по настройке, а не по копии флага.

        `live.attach()` копирует флаг один раз, а пользователь может
        выключить входящий позже. Перед каждым звуком сверяемся с AppState:
        расхождение UI и движка не должно давать озвучку при выключенном
        тумблере.
        """
        st = getattr(self, "_state_obj", None)
        if st is not None:
            try:
                self._incoming_on = bool(st.incomingOn)
            except Exception:
                pass
        return bool(self._incoming_on)

    def _incoming_gate_closed(self) -> bool:
        """Идёт воспроизведение нашего перевода — захват молчит."""
        if self._incoming_active or self._incoming_playing:
            return True
        lb = self._loopback
        try:
            return bool(lb is not None and lb.is_speaking())
        except Exception:
            return False

    def _on_capture_level(self, lv: float) -> None:
        self._peer_level = float(lv)
        self.peerLevelChanged.emit(self._peer_level)

    # ==================================================================
    # ВХОДЯЩАЯ ОЗВУЧКА
    # ==================================================================
    def _speak_incoming(self, text: str, op_id: str = "") -> None:
        """Русский текст перевода собеседника -> синтез -> наушники."""
        tr = self._translator
        text = (text or "").strip()
        if not text or tr is None or not tr.ready:
            return
        self._incoming_seq += 1
        seq = self._incoming_seq
        self._set_incoming_active(True)
        self._incoming_pending += 1
        try:
            ok = tr.incoming_speak(text, seq, lang=self._incoming_lang,
                                   op_id=op_id)
        except Exception as exc:
            self._incoming_pending = max(0, self._incoming_pending - 1)
            self.errorMessage.emit(f"входящая озвучка не запустилась: {exc}")
            self._set_incoming_active(False)
            return
        if not ok:
            self._incoming_pending = max(0, self._incoming_pending - 1)
            self._set_incoming_active(False)
            return
        self._note_incoming_created(f"in-{seq}", op_id)
        self._watchdog.start()
        self._recompute_capture_suppression()

    def _set_incoming_active(self, flag: bool) -> None:
        if self._incoming_active == flag:
            return
        self._incoming_active = flag
        self.incomingActiveChanged.emit(flag)

    def _suppress_capture(self, flag: bool) -> None:
        """Защита от аудиопетли: пока играем свой русский, не слушаем игру."""
        lb = self._loopback
        try:
            if lb is not None:
                lb.set_speaking(bool(flag))
        except Exception:
            pass

    def _recompute_capture_suppression(self) -> None:
        """Единый источник правды для подавления захвата.

        Раньше исходящий перевод и входящая озвучка дёргали флаг по
        отдельности, и завершение входящей снимало подавление, пока
        исходящая ещё звучала (или наоборот): в захват попадал свой же
        голос. Теперь флаг = «активно ХОТЬ ОДНО направление».
        """
        need = bool(self._incoming_active) or bool(self._duck_reasons())
        self._suppress_capture(need)

    def _incoming_timeout(self) -> None:
        if self._incoming_active:
            self.logLine.emit("входящая озвучка не подтвердилась — снимаю блокировку")
            self._finish_playback_request(f"in-{self._incoming_seq}")
            self._set_incoming_active(False)
            self._recompute_capture_suppression()

    def _incoming_finished(self) -> None:
        self._watchdog.stop()
        self._set_incoming_active(False)
        # Не глушим захват безусловно: исходящий перевод мог ещё идти.
        self._recompute_capture_suppression()

    def _incoming_done(self, seq: int, cancelled: bool = False,
                       reason: str = "engine_cancelled") -> None:
        """Одна входящая фраза завершена; снимаем блокировку после последней."""
        self._incoming_pending = max(0, self._incoming_pending - 1)
        if cancelled:
            self._reject_playback_request(f"in-{int(seq)}", reason)
        if self._incoming_pending > 0:
            # Следующая фраза ещё в очереди движка: не снимаем захват.
            self._watchdog.start()
            return
        self._incoming_finished()

    def _emit_incoming_audio(self, pcm: np.ndarray,
                             request_id: str = "") -> None:
        """Входящий перевод — ТОЛЬКО в наушники, никогда в кабель."""
        if pcm is None or len(pcm) == 0:
            return
        request_id = (request_id
                      or getattr(self, "_incoming_request_id", "")
                      or "unattributed")
        data = np.asarray(pcm, dtype=np.float32)
        bridge = self.bridge
        # Мост умеет отдельную шину прослушивания: только если она есть.
        if (bridge is not None and getattr(bridge, "running", False)
                and getattr(bridge, "monitor_device", None) is not None):
            try:
                # Громкость наушников применяет мост (monitor_gain);
                # иначе ползунок «Перевод в наушниках» не действовал бы.
                bridge.set_gains(monitor_gain=self._incoming_volume)
                if isinstance(getattr(bridge, "metrics", None),
                              playback_metrics.PlaybackMetrics):
                    ok = bridge.push_incoming_pcm(data, lc.SR_TTS,
                                                  request_id=request_id)
                else:
                    # Совместимость с тестовыми/старыми заглушками моста.
                    ok = bridge.push_incoming_pcm(data, lc.SR_TTS)
                if ok:
                    try:
                        app_diag.get().record_stage(
                            "AUDIO_OUTPUT", "SUCCESS", reason_code="monitor_bridge",
                            dir="incoming",
                            device=getattr(bridge, "monitor_device", None))
                    except Exception:
                        pass
                    return
            except Exception:
                pass
        # Fallback: прямой вывод в наушники (если мост недоступен).
        try:
            app_diag.get().record_stage(
                "AUDIO_OUTPUT", "RUNNING", reason_code="direct_output",
                dir="incoming", device=self._monitor_idx)
        except Exception:
            pass
        if self._incoming_volume != 1.0:
            data = np.clip(data * self._incoming_volume, -1.0, 1.0)
        # Обратная связь вне аудио-колбэка и вне _incoming_lock: ожидание
        # места не должно блокировать колбэк, который забирает из очереди.
        self._incoming_q.wait_for_space(PCM_PUSH_WAIT_SEC,
                                        self._incoming_cancel)
        with self._incoming_lock:
            # Ресемплинг, постановка и учёт - под ОДНИМ замком: иначе
            # _open_incoming_stream сменил бы частоту между ними и чанк попал
            # бы в очередь в старом домене.
            rate = self._incoming_sr or lc.SR_TTS
            if rate != lc.SR_TTS:
                chunk, self._incoming_carry = self._resample_continuous(
                    data, lc.SR_TTS, rate, self._incoming_carry)
            else:
                chunk, self._incoming_carry = data, 0.0
            if len(chunk):
                res = self._incoming_q.push(
                    chunk, request_id, policy=audio_queue.TTS,
                    wait_sec=0.0, cancel_event=self._incoming_cancel)
                ledger = self.metrics.ledger("incoming_out", rate)
                if res.accepted:
                    # Метаданные ledger и PCM кладутся под одним замком:
                    # колбэк не может забрать кадры раньше их учёта.
                    ledger.note_push(request_id, len(chunk))
                else:
                    # Не теряем молча и не искажаем последовательность:
                    # повреждённый сегмент завершается ошибкой, остаток его
                    # чанков отсекается floor-проверкой, следующая фраза
                    # начинается с чистого registered-барьера.
                    self._incoming_overflow += 1
                    self._incoming_q.drop_request(request_id)
                    # even a never-queued request gets an explicit failed
                    # record: the loss is visible in the ledger, not silent.
                    ledger.note_created(request_id)
                    ledger.fail(request_id, "incoming_queue_overflow")
                    self._incoming_note = (
                        "входящая очередь переполнена: сегмент "
                        f"{request_id} прерван ({res.reason})")
                    self._log_play(self._incoming_note)
                    try:
                        seq = int(request_id.rsplit("-", 1)[-1])
                    except Exception:
                        seq = self._incoming_seq
                    self._incoming_floor = max(self._incoming_floor, seq + 1)
        self._ensure_incoming_playback()

    @staticmethod
    def _incoming_rate_candidates(device, preferred: int = 0) -> list[int]:
        """Частоты-кандидаты для входящего выхода: устройство решает.

        Порядок: фактическая частота прошлого открытия, частота устройства
        по умолчанию (из аудиостека), частота источника, затем обычные
        частоты. Список не означает, что 48 кГц «правильные»: каждая
        частота проверяется через sounddevice.
        """
        rates: list[int] = []

        def add(value) -> None:
            try:
                rate = int(round(float(value)))
            except Exception:
                return
            if rate > 0 and rate not in rates:
                rates.append(rate)

        add(preferred)
        add(lc.SR_TTS)
        try:
            import sounddevice as sd
            info = (sd.query_devices(device) if device is not None
                    else sd.query_devices(kind="output"))
            add(info.get("default_samplerate"))
        except Exception:
            pass
        for rate in INCOMING_RATE_CANDIDATES:
            add(rate)
        return rates

    @staticmethod
    def _incoming_rate_supported(sd, device, rate: int) -> bool:
        """Проверка формата до открытия (если стек умеет её выполнить)."""
        check = getattr(sd, "check_output_settings", None)
        if check is None:
            return True
        try:
            check(device=device, channels=1, dtype="float32",
                  samplerate=rate)
            return True
        except Exception:
            return False

    def _open_incoming_stream(self, out) -> None:
        """Открыть входящий выход на первой реально поддерживаемой частоте."""
        import sounddevice as sd
        errors: list[str] = []
        for rate in self._incoming_rate_candidates(out, self._incoming_sr):
            if not self._incoming_rate_supported(sd, out, rate):
                errors.append(f"{rate}: unsupported")
                continue
            stream = None
            try:
                # Поток создаётся, но НЕ запускается: колбэк не должен
                # работать, пока очередь ещё в домене частоты источника.
                stream = sd.OutputStream(
                    device=out, channels=1, samplerate=rate,
                    dtype="float32", blocksize=max(1, int(rate * 0.05)),
                    callback=self._incoming_callback)
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{rate}: {type(exc).__name__}: {exc}")
                continue
            orphan = False
            with self._incoming_lock:
                if not self._incoming_q:
                    # Очередь очищена, пока открывались. Поток ещё никому не
                    # опубликован и не запущен: владеет им только эта ветка.
                    orphan = True
                else:
                    previous = self._incoming_sr
                    source = previous or lc.SR_TTS
                    self._incoming_q.set_sample_rate(rate)
                    if source != rate:
                        carry = self._incoming_carry if previous else 0.0
                        box = [carry]

                        def _map(chunk):
                            new, box[0] = self._resample_continuous(
                                chunk, source, rate, box[0])
                            return new

                        lengths = self._incoming_q.rescale(_map)
                        self._incoming_carry = box[0]
                    else:
                        lengths = [item.size for item in self._incoming_q]
                    self._incoming_stream = stream
                    self._incoming_playing = True
                    self._incoming_dev = out
                    self._incoming_sr = rate
                    self._incoming_retry_at = 0.0
                    self._incoming_note = ""
                    self.metrics.ledger("incoming_out", rate).rescale(lengths)
            if orphan:
                try:
                    stream.close()
                except Exception:
                    pass
                return
            try:
                # Запуск ТОЛЬКО после публикации: первый колбэк уже видит
                # очередь в частоте потока и фактическую частоту.
                stream.start()
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{rate}: start {type(exc).__name__}: {exc}")
                with self._incoming_lock:
                    if self._incoming_stream is stream:
                        self._incoming_stream = None
                        self._incoming_playing = False
                try:
                    stream.close()
                except Exception:
                    pass
                # _incoming_sr остаётся частотой очереди: следующий кандидат
                # ресемплит уже из этого домена, а не из старого.
                continue
            self._log_play(
                f"входящий выход: {rate} Гц"
                + ("" if out is None else f", устройство {out}"))
            self._start_incoming_drain()
            return
        self._incoming_retry_at = time.monotonic() + INCOMING_RETRY_SEC
        note = ("входящий выход не открылся: "
                + ("; ".join(errors) or "нет кандидатов"))
        if note != self._incoming_note:
            self._incoming_note = note
            self._log_play(note)
        try:
            app_diag.get().record_stage(
                "AUDIO_OUTPUT", "FAILED", reason_code="incoming_open_failed",
                device=out, error="; ".join(errors)[:300])
        except Exception:
            pass

    def _ensure_incoming_playback(self) -> None:
        """Открыть/переоткрыть входящий выход; очередь не теряется."""
        stale = None
        with self._incoming_lock:
            if not self._incoming_q or self._incoming_opening:
                return
            stream = self._incoming_stream
            if stream is not None:
                try:
                    active = bool(stream.active)
                except Exception:
                    active = False
                if active and self._incoming_dev == self._monitor_idx:
                    return
                stale = stream
                self._incoming_stream = None
                self._incoming_playing = False
            if self._incoming_playing:
                return
            self._incoming_opening = True
            out = self._monitor_idx
        try:
            if stale is not None:
                try:
                    stale.stop()
                    stale.close()
                except Exception:
                    pass
            if time.monotonic() < self._incoming_retry_at:
                return
            self._open_incoming_stream(out)
        finally:
            with self._incoming_lock:
                self._incoming_opening = False

    def _maintain_incoming(self) -> None:
        """Раз в секунду: восстановить входящий выход, если он умер."""
        now = time.monotonic()
        if now - self._incoming_check < 1.0:
            return
        self._incoming_check = now
        self._ensure_incoming_playback()

    def _incoming_callback(self, outdata, frames, time_info, status) -> None:
        need = outdata.shape[0]
        out = np.zeros(need, dtype=np.float32)
        metrics = getattr(self, "metrics", None)
        filled = 0
        with self._incoming_lock:
            # Частота читается ПОД замком: _open_incoming_stream меняет
            # _incoming_sr и ресемплит очередь под тем же замком. Иначе
            # колбэк мог прочитать старую частоту, дождаться замка и учесть
            # уже новые сэмплы по старой частоте (played_ms ×2).
            rate = getattr(self, "_incoming_sr", 0) or lc.SR_TTS
            ledger = (metrics.ledger("incoming_out", rate)
                      if metrics is not None else None)
            # take_into не ждёт, не делает I/O и копирует только запрошенное.
            consumed, stale = self._incoming_q.take_into(out)
            filled = sum(taken for _rid, taken in consumed)
            if ledger is not None:
                for _rid, taken in consumed:
                    try:
                        ledger.note_take(taken)
                    except Exception:
                        pass
                if stale:
                    # Возрастной выброс - тоже учтённый, не молчаливый.
                    try:
                        ledger.note_drop(stale)
                    except Exception:
                        pass
                    self._incoming_stale += stale
        if ledger is not None:
            try:
                ledger.note_callback(need, filled)
            except Exception:
                pass
        outdata[:, 0] = out

    def _start_incoming_drain(self) -> None:
        """Запустить единственный drain-поток входящего воспроизведения.

        Поток держит weakref на движок и событие остановки: он не продлевает
        жизнь QObject и завершается по shutdown (R-03).
        """
        with self._incoming_lock:
            thread = self._incoming_drain_thread
            if thread is not None and thread.is_alive():
                return
            stop = threading.Event()
            self._incoming_drain_stop = stop
            self._incoming_drain_thread = threading.Thread(
                target=LiveEngine._drain_incoming_loop,
                args=(weakref.ref(self), stop),
                name="auraloom-incoming-drain", daemon=True)
            self._incoming_drain_thread.start()

    @staticmethod
    def _drain_incoming_loop(ref, stop_event) -> None:
        idle = 0.0
        while not stop_event.wait(0.2):
            engine = ref()
            if engine is None:
                return
            stream = None
            try:
                with engine._incoming_lock:
                    if engine._incoming_q:
                        idle = 0.0
                        continue
                    idle += 0.2
                    if idle < INCOMING_IDLE_CLOSE_SEC:
                        continue
                    stream = engine._incoming_stream
                    engine._incoming_stream = None
                    engine._incoming_playing = False
            finally:
                engine = None
            if stream is not None:
                try:
                    stream.stop()
                    stream.close()
                except Exception:
                    pass
            return

    def _clear_incoming(self) -> None:
        # всё, что уже в пути к наушникам от прошлых реплик, — не играем
        self._incoming_floor = self._incoming_seq + 1
        self._incoming_pending = 0
        # Сказать движку то же самое: иначе он продолжит синтез входящих,
        # которые GUI уже никогда не сыграет (NA-03).
        tr = self._translator
        if tr is not None and getattr(tr, "ready", False):
            try:
                tr.cancel_incoming("incoming_clear")
            except Exception:
                pass
        # Отмена освобождает продюсера, ждущего места (backpressure), и
        # запрещает новые ожидания до следующего жизненного цикла.
        self._incoming_cancel.set()
        with self._incoming_lock:
            self._incoming_cancel = threading.Event()
            self._incoming_q.clear()
            self._incoming_carry = 0.0
            self.metrics.cancel("clear_incoming", sinks=("incoming_out",))
            # Ссылка на поток забирается под замком: _open_incoming_stream
            # публикует новый поток там же, поэтому остановить чужой новый
            # поток по устаревшей ссылке невозможно.
            stream = self._incoming_stream
            self._incoming_stream = None
            self._incoming_playing = False
        # stop() вне замка: PortAudio ждёт колбэк, а колбэк берёт замок.
        try:
            if stream is not None:
                stream.stop()
                stream.close()
        except Exception:
            pass
        self._incoming_finished()
        self._drain_playback_diag()

    # ==================================================================
    # ПОВТОР ИЗ ИСТОРИИ ПЕРЕВОДОВ
    # ==================================================================
    @Slot(str)
    def replay(self, text: str) -> None:
        """Ещё раз озвучить текст записи (кнопка ▶ в «Последних переводах»).

        Идёт через ТОТ ЖЕ канал, что и входящий перевод (incoming_speak →
        наушники), поэтому подчиняется тумблеру «Переводить речь
        собеседника». Раньше повтор шёл мимо флага: при выключенном
        входящем ▶ отправлял русский текст в TTS, и в журнале появлялся
        `incoming_speak` при `incoming_on: false`.
        """
        text = (text or "").strip()
        if not text:
            return
        if not self._incoming_enabled():
            self.logLine.emit(
                "повтор из истории отклонён: входящий перевод выключен")
            self.errorMessage.emit(
                "входящий перевод выключен — включи «Переводить речь "
                "собеседника», чтобы слушать повторы")
            return
        tr = self._translator
        if tr is None or not getattr(tr, "ready", False):
            self.errorMessage.emit("движок не запущен — сначала «Запустить модель»")
            return
        # Тот же счётчик, что у входящих реплик: иначе чанки повтора
        # отбрасывались как «устаревшие» (номер меньше текущего).
        self._incoming_seq += 1
        self.logLine.emit(f"повтор из истории: {text[:40]}")
        try:
            ok = tr.incoming_speak(text, self._incoming_seq,
                                   lang=self._incoming_lang)
        except Exception as exc:
            self.errorMessage.emit(f"повтор не удался: {exc}")
            return
        if not ok:
            self.errorMessage.emit("движок занят — повтори чуть позже")
        else:
            self._note_incoming_created(f"in-{self._incoming_seq}")

    # ==================================================================
    # СОБЫТИЯ ОТ ДВИЖКА
    # ==================================================================
    def processSnapshot(self) -> dict:
        """Снимок процесса движка для отчёта (без PID)."""
        t = self._translator
        info = {}
        try:
            info = t.process_info() if t is not None else {}
        except Exception:
            info = {}
        state = "STOPPED" if self._state in ("STOPPED", "STOPPING") else (
            "CRASHED" if info.get("state") == "EXITED"
            and info.get("exit_code") not in (None, 0) else
            ("EXITED" if info.get("state") == "EXITED" else
             ("RUNNING" if info.get("alive") else "UNKNOWN")))
        loop_state = ("BUSY" if (self._active_cmd or self._busy)
                      else ("UNRESPONSIVE" if self._loop_hung_reported
                            else ("IDLE" if info.get("alive")
                                  else "STOPPED")))
        return {"state": state, "exit_code": info.get("exit_code"),
                "last_heartbeat": info.get("last_heartbeat"),
                "last_pong": round(self._pong_ts, 3) if self._pong_ts else None,
                "active_cmd": self._active_cmd,
                "loop_state": loop_state,
                "protocol": info.get("protocol") or self._metrics.get(
                    "protocol"),
                "engine_run_id": str(getattr(t, "engine_run_id", ""))}

    def _on_event(self, kind: str, data) -> None:
        # heartbeat и pong приходят от разных механизмов: pong — от
        # основного цикла, heartbeat — от отдельного потока. Смешивать их
        # нельзя, иначе занятый цикл выглядит здоровым.
        now = time.time()
        try:
            self._last_ipc_ts = now
            if kind not in ("heartbeat", "pong"):
                self._last_progress_ts = now
        except Exception:
            pass
        if kind == "boot":
            proto = data.get("protocol")
            try:
                ok = int(proto) == int(lc.PROTOCOL_VERSION)
            except (TypeError, ValueError):
                ok = False
            self._metrics["protocol"] = proto
            self._metrics["protocol_ok"] = "да" if ok else "НЕТ"
            if ok:
                self._metrics.pop("protocol_desync", None)
                self.logLine.emit(
                    f"движок: протокол {proto} (совпадает с приложением)")
            else:
                self._metrics["protocol_desync"] = (
                    f"движок {proto}, приложение {lc.PROTOCOL_VERSION}")
                self.errorMessage.emit(
                    "движок от другой сборки (протокол "
                    f"{proto}, ожидается {lc.PROTOCOL_VERSION}) — "
                    "остановите и запустите движок заново")
            self.metricsChanged.emit()
            if isinstance(data.get("env"), dict):
                self._engine_env = dict(data["env"])
            diag = app_diag.get()
            diag.engine_env = dict(self._engine_env)
            diag.engine_run_id = str(data.get("run_id") or "")
            diag.record_stage("IPC", "SUCCESS", reason_code="boot",
                              protocol=proto, engine_run_id=
                              diag.engine_run_id)
            if self._setup_pending:
                self._flush_setup_download()
        elif kind == "diag":
            app_diag.get().record(data)
            try:
                self._last_ipc_ts = time.time()
                if data.get("stage"):
                    self._last_stage = str(data.get("stage"))
            except Exception:
                pass
        elif kind == "heartbeat":
            # Только «процесс жив», не «главный цикл отвечает».
            try:
                self._metrics["heartbeat"] = round(
                    time.time() - float(data.get("ts") or time.time()), 1)
            except Exception:
                pass
        elif kind == "pong":
            self._pong_ts = now
            self._ping_out_since = 0.0
            self._loop_hung_reported = False
        elif kind == "cmd_start":
            self._active_cmd = str((data or {}).get("cmd") or "")
            self._cmd_started_ts = now
            self._last_progress_ts = now
            self._stall_reported = ""
        elif kind == "cmd_done":
            self._active_cmd = ""
            self._cmd_started_ts = 0.0
            self._last_progress_ts = now
            self._stall_reported = ""
        elif kind == "operation_error":
            # Одна фраза не удалась, но процесс и модели живы.
            message = str(data.get("message") or "операция не удалась")
            try:
                self._fail_playback_request(f"out-{int(data.get('seq', 0))}")
            except Exception:
                pass
            self._set_busy(False)
            self._pump_queue()
            self.errorMessage.emit(message)
            try:
                app_diag.get().record_stage(
                    "IPC", "FAILED", reason_code="operation_failed",
                    op_id=str(data.get("op_id") or ""),
                    error_class=str(data.get("error_class") or ""),
                    error=message,
                    traceback=str(data.get("traceback") or ""))
            except Exception:
                pass
        elif kind == "process_exit":
            code = data.get("exit_code")
            self._process_exit_reported = str(code)
            self._set_busy(False)
            try:
                app_diag.get().record_stage(
                    "IPC", "FAILED", reason_code="process_exited",
                    exit_code=code)
            except Exception:
                pass
            self._engine_gone(f"движок завершился (код {code})")
            self._last_ipc_ts = time.time()
        elif kind == "peer_skip":
            counts = data.get("counts") or {}
            try:
                summary = ", ".join(f"{k}: {v}" for k, v in counts.items()
                                    if v)
            except Exception:
                summary = ""
            self._metrics["skipped"] = summary or "—"
            label = str(data.get("label") or data.get("reason") or "")
            detail = str(data.get("detail") or "")
            self.logLine.emit("фраза без перевода: " + label
                             + (f" ({detail})" if detail else ""))
            self.metricsChanged.emit()
        elif kind == "phrase_timing":
            fields = ("wait_ms", "asr_ms", "mt_ms", "gate_ms",
                      "first_ms", "tts_ms", "total_ms")
            parts = [f"{key}={data[key]}" for key in fields
                     if data.get(key) is not None]
            line = ("вх " if data.get("dir") == "in" else "исх ") \
                + (" ".join(parts) or "нет данных")
            self._timings.append(line)
            del self._timings[:-10]
            self._metrics["timing"] = line
            self.metricsChanged.emit()
            try:
                import json
                logs = os.path.join(sp.workspace(), "logs")
                os.makedirs(logs, exist_ok=True)
                with open(os.path.join(logs, "diagnostics.log"), "a",
                          encoding="utf-8") as fh:
                    fh.write(json.dumps({"ts": time.strftime(
                        "%Y-%m-%d %H:%M:%S"), "phrase": dict(data)},
                        ensure_ascii=False) + "\n")
            except Exception:
                pass
        elif kind == "chunk":
            try:
                op = str(data.get("op_id") or "")
                if op:
                    self._diag_audio_op = op
                seq = int(data.get("seq", 0))
                pcm = lc.pcm_to_float16(base64.b64decode(data["pcm"]))
                self._emit_audio(pcm, op, request_id=f"out-{seq}")
            except Exception:
                pass
        elif kind == "done":
            if (self._diag_audio_op
                    and self._diag_audio_done != self._diag_audio_op):
                app_diag.get().record_stage(
                    "AUDIO_OUTPUT", "SKIPPED",
                    op_id=self._diag_audio_op,
                    reason_code="no_audio_chunks")
            try:
                request_id = f"out-{int(data.get('seq', 0))}"
            except Exception:
                request_id = "out-0"
            if data.get("failed"):
                self._fail_playback_request(request_id)
            else:
                self._finish_playback_request(request_id)
            self._diag_audio_op = ""
            self._set_busy(False)
            self._pump_queue()
        elif kind == "text":
            pass
        elif kind == "peer_text":
            src_lang = str(data.get("lang", "") or "")
            original = str(data.get("src", "") or "")
            ru = str(data.get("ru", "") or "")
            missing = str(data.get("missing_mt", "") or "")
            # (язык, перевод, оригинал) — история показывает оба текста
            self._peer_partial = ""
            self.peerPartialChanged.emit()
            self.peerTextReady.emit(src_lang, ru, original)
            if original or ru:
                self._last_in = (original, ru)
                self._recent_pairs.append((src_lang, original, ru))
                del self._recent_pairs[:-10]
                self.lastPhraseChanged.emit()
            if missing:
                self.errorMessage.emit(
                    f"нет модели перевода {missing}: фраза распознана, "
                    f"но не переведена")
                return
            if ru and self._incoming_enabled():
                self._speak_incoming(ru, str(data.get("op_id") or ""))
        elif kind == "incoming_chunk":
            # generation guard: старый синтез не должен попасть в новую
            # реплику (например, после смены языка или остановки)
            try:
                seq = int(data.get("seq", self._incoming_seq))
            except Exception:
                seq = self._incoming_seq
            if seq < self._incoming_floor:
                # отброшен только звук, отменённый остановкой/выключением;
                # чанки предыдущей реплики продолжают звучать целиком
                self._cancelled += 1
                if seq != self._last_rejected_incoming:
                    self._last_rejected_incoming = seq
                    self._reject_playback_request(f"in-{seq}",
                                                  "incoming_floor")
                return
            try:
                pcm = lc.pcm_to_float16(base64.b64decode(data["pcm"]))
                # request_id кладём в поле экземпляра: сигнатура
                # _emit_incoming_audio остаётся прежней (её подменяют тесты).
                self._incoming_request_id = f"in-{seq}"
                self._emit_incoming_audio(pcm)
            except Exception:
                pass
        elif kind == "incoming_done":
            try:
                seq = int(data.get("seq", 0))
            except Exception:
                seq = 0
            cancelled = bool(data.get("cancelled"))
            if not cancelled:
                self._finish_playback_request(f"in-{seq}")
            self._incoming_done(seq, cancelled=cancelled)
            self._pump_queue()
        elif kind == "incoming_queued":
            # Движок подтвердил постановку в очередь (NA-02).
            self.logLine.emit(
                f"входящая озвучка #{data.get('seq')} в очереди "
                f"({data.get('queue_depth')})")
        elif kind == "busy":
            # Явный отказ движка: команда не выполнена и подтверждения не
            # будет. Раньше событие молча терялось, а входящая оставалась
            # «активной» до 30-секундного watchdog (NA-02).
            cmd = str(data.get("cmd") or "")
            reason = str(data.get("reason") or "")
            self.logLine.emit(f"движок занят: {cmd or 'команда'} "
                              f"не принята ({reason})")
            if cmd in ("translate", "speak"):
                self._set_busy(False)
            elif cmd == "incoming_speak":
                try:
                    seq = int(data.get("seq", self._incoming_seq))
                except Exception:
                    seq = self._incoming_seq
                self._incoming_done(seq, cancelled=True,
                                    reason="engine_busy")
                self._pump_queue()
        elif kind == "models":
            self._apply_models(data)
            self.logLine.emit(f"модели: распознавание — {self._asr_model}")
        elif kind == "tts_state":
            # Движок сообщает, что у него в памяти, а не что выбрал
            # пользователь: выбор перезаписывать нельзя.
            self._tts_active = str(data.get("engine") or self._tts_active)
            self._tts_state = str(data.get("state") or "STOPPED")
            self._tts_error = str(data.get("error") or "")
            if data.get("mode"):
                self._tts_mode = str(data.get("mode"))
            if isinstance(data.get("modes"), list) and data["modes"]:
                self._tts_modes = [str(m) for m in data["modes"]]
            self.ttsChanged.emit()
            self.ttsStateChanged.emit()
            title = str(data.get("title") or self._tts_engine)
            if self._tts_state == "ERROR":
                # Ошибка ОЗВУЧКИ не означает, что движок остановился:
                # ASR/MT работают. Отдельный сигнал не переводит общий
                # engine state в ERROR (это и было «движок ERROR»).
                self.ttsError.emit(
                    f"TTS {title}: {self._tts_error or 'не загрузился'}")
            elif self._tts_state == "MODEL_MISSING":
                # Не ошибка запуска: движок жив, озвучка ждёт установки.
                self.logLine.emit(
                    f"TTS {title}: модель не установлена — озвучка выключена, "
                    "распознавание и перевод работают")
            else:
                self.logLine.emit(f"TTS {title}: {self._tts_state}")
        elif kind == "tts_ready":
            self._tts_active = str(data.get("engine") or self._tts_active)
            self._tts_state = "READY"
            self._tts_error = ""
            stats = data.get("stats") or {}
            if stats.get("stream_mode"):
                self._tts_mode = str(stats["stream_mode"])
            if isinstance(stats.get("stream_modes"), list) and stats["stream_modes"]:
                self._tts_modes = [str(m) for m in stats["stream_modes"]]
            self.ttsChanged.emit()
            self.ttsStateChanged.emit()
            self._metrics["tts"] = (
                f"{data.get('title') or self._tts_engine}: "
                f"load {data.get('load_ms')} мс, "
                f"warmup {data.get('warmup_ms')} мс, "
                f"VRAM {stats.get('vram_mb')} МБ")
            self.metricsChanged.emit()
            self.logLine.emit(self._metrics["tts"])
        elif kind == "tts_error":
            message = str(data.get("message") or "TTS не готов")
            self._tts_error = message
            # Ошибка загрузки не должна оставлять движок «READY»: иначе
            # выбранная модель выглядит работающей, хотя синтеза нет.
            self._tts_state = "ERROR"
            self.ttsStateChanged.emit()
            self.ttsError.emit(message)
        elif kind == "tts_switch_failed":
            failed = str(data.get("engine") or "")
            restored = str(data.get("restored") or "")
            message = str(data.get("error") or "не удалось переключить TTS")
            self._tts_error = message
            self.ttsError.emit(
                f"TTS {failed}: не удалось загрузить ({message})"
                + (f"; восстановлен {restored}" if restored else ""))
        elif kind == "hardware_profile":
            self._hw_profiles = [p for p in (data.get("profiles") or [])
                                 if isinstance(p, dict)]
            self._hw_machine = dict(data.get("machine") or {})
            self._hw_available = [str(x) for x in
                                  (data.get("available") or [])]
            self._hw_error = str(data.get("error") or "")
            if data.get("selected") is not None:
                self._hw_selected = str(data.get("selected") or "")
            self._hw_active = str(data.get("active") or "")
            resolved = data.get("resolved") or {}
            self._hw_resolved = str(resolved.get("profile_id") or "")
            if "steps" in data:
                self._hw_steps = [s for s in (data.get("steps") or [])
                                  if isinstance(s, dict)]
                if data.get("ok"):
                    self.logLine.emit(
                        "профиль применён: " + (self._hw_active or "?"))
                else:
                    self.logLine.emit(
                        "профиль не применён: " + "; ".join(
                            f"{s.get('name')}={s.get('status')}"
                            for s in self._hw_steps))
            self.hardwareProfileChanged.emit()
        elif kind == "package":
            pair = str(data.get("pair", "") or "")
            state = str(data.get("state", "") or "")
            msg = str(data.get("message", "") or "")
            if state == "downloading":
                self._package_status = f"скачиваю пакет {pair}…"
                self.logLine.emit(self._package_status)
            elif state == "installed":
                self._package_status = f"пакет {pair} установлен"
                self.logLine.emit(self._package_status)
                self.requestModels()
            else:
                self._package_status = f"пакет {pair}: ошибка {msg}".strip()
                self.errorMessage.emit(self._package_status)
            self.packageChanged.emit()
        elif kind == "auto_download":
            self._auto_download = bool(data.get("on"))
            self.autoDownloadChanged.emit()
        elif kind == "catalog":
            self._apply_catalog(data)
        elif kind == "catalog_refreshed":
            if data.get("ok"):
                self._set_catalog_status(
                    "обновлено: " + str(data.get("found", 0)) + " моделей"
                    + " (ASR " + str(data.get("asr", 0))
                    + ", перевод " + str(data.get("mt", 0)) + ")")
            else:
                self._set_catalog_status(
                    "не обновился: " + str(data.get("error") or "нет сети"))
        elif kind == "download":
            self._apply_download(data)
        elif kind == "download_run":
            self._apply_download_run(data)
        elif kind == "verify":
            ok = bool(data.get("ok"))
            name = str(data.get("id", "") or "")
            if ok:
                self.logLine.emit(f"целостность {name}: ok "
                                  f"({data.get('size_mb', 0)} МБ)")
            else:
                self.errorMessage.emit(
                    f"проверка {name}: " + "; ".join(data.get("missing") or []))
        elif kind == "model_removed":
            if data.get("ok") is False:
                message = str(data.get("error") or "модель не удалена")
                self._download_error = message
                self.errorMessage.emit(message)
                self.logLine.emit(message)
            else:
                self.logLine.emit(f"модель удалена: {data.get('id')} "
                                  f"({data.get('size_mb', 0)} МБ)")
            self._downloads.pop(str(data.get("id") or ""), None)
            self.downloadsChanged.emit()
            self.requestCatalog()
            self.requestPacks()
        elif kind == "model_selected":
            self.logLine.emit(f"выбрана модель {data.get('kind')}: "
                              f"{data.get('value')}")
            self.requestModels()
            self.requestCatalog()
        elif kind == "packs":
            self._packs = list(data.get("packs") or [])
            self.packsChanged.emit()
        elif kind == "pack":
            self._apply_pack(data)
        elif kind == "pack_verify":
            code = str(data.get("code", "") or "")
            if data.get("ok"):
                self.logLine.emit(f"пакет {code}: целостность ok")
            else:
                self.errorMessage.emit(
                    f"пакет {code}: проблемы — "
                    + "; ".join(p.get("id", "") for p in
                                 (data.get("problems") or [])))
        elif kind == "peer_lang":
            code = str(data.get("code", "") or "")
            if code and code != "auto":
                self._peer_lang = code
            else:
                self._peer_confirmed = str(
                    data.get("confirmed", self._peer_confirmed) or "")
            self._peer_prob = float(data.get("prob", 0.0) or 0.0)
            self.peerLangChanged.emit()
            self.peerLangInfoChanged.emit()
        elif kind == "peer_lang_detected":
            self._peer_confirmed = str(data.get("confirmed", "") or "")
            self._peer_prob = float(data.get("prob", 0.0) or 0.0)
            self._peer_reason = str(data.get("reason", "") or "")
            self.peerLangInfoChanged.emit()
        elif kind == "unloaded":
            self._models_loaded = False
            self.modelsLoadedChanged.emit()
        elif kind == "mode":
            self._apply_mode(data)
        elif kind == "peer_partial":
            text = str(data.get("text", "") or "").strip()
            self._peer_partial = text
            self.peerPartialChanged.emit()
        elif kind == "metrics":
            self._apply_metrics(data)
        elif kind == "stats":
            # диагностика: RAM/VRAM/очереди — показываем и пишем в лог
            info = {k: data.get(k) for k in
                    ("rss_mb", "vram_mb", "dropped", "cancelled")}
            queues = data.get("queues") or {}
            info["queue"] = queues.get("peer", 0)
            self._metrics = {**self._metrics, **info}
            self.metricsChanged.emit()
            try:
                import json
                logs = os.path.join(sp.workspace(), "logs")
                os.makedirs(logs, exist_ok=True)
                with open(os.path.join(logs, "diagnostics.log"), "a",
                          encoding="utf-8") as fh:
                    fh.write(json.dumps({"ts": time.strftime(
                        "%Y-%m-%d %H:%M:%S"), "stats": info},
                        ensure_ascii=False) + "\n")
            except Exception:
                pass
        elif kind == "src_lang":
            code = str(data.get("code", "") or "")
            if code:
                self._src_lang = code
            self.modelsChanged.emit()
        elif kind == "asr":
            name = str(data.get("name", "") or "")
            if name:
                self._asr_model = name
                self._asr_active = name
            self.modelsChanged.emit()
            self.logLine.emit(f"распознавание: {name or self._asr_model}")
        elif kind == "state":
            if data.get("ready"):
                self._set_state("READY")
                self._push_settings()
                try:
                    self.requestCatalog()
                    self.requestPacks()
                except Exception:
                    pass
                # Выбранный между запусками движок грузим явно (модели
                # сами при старте не загружаются). Это касается и XTTS:
                # он уже прошёл лицензионную проверку в setTtsEngine.
                if self._tts_engine:
                    self.setTtsEngine(self._tts_engine)
                # Профиль: список всегда, применение - только если
                # пользователь его явно сохранил (иначе Auto перетёр бы
                # сохранённый выбор TTS при каждом старте).
                self._send_cmd({"cmd": "profiles"})
                if self._hw_selected and self._hw_selected != self._hw_active:
                    self._send_cmd({"cmd": "set_profile",
                                    "id": self._hw_selected})
                # Профиль мог быть выбран, пока движок грузился: argv
                # процесса уже не поменять, поэтому после ready явно
                # пересобираем эмбеддинг активного профиля.
                self._sync_voice_reference()
            elif data.get("error"):
                self._set_state("ERROR", data["error"])
        elif kind == "models_missing":
            # Инференс не запущен, но процесс жив: Model Manager работает.
            missing = [str(x) for x in (data.get("missing") or [])]
            text = "; ".join(missing) or "не установлены модели"
            self._set_state(
                "ERROR",
                f"не хватает моделей: {text}. Откройте «Модели», скачайте "
                "языковой пакет и нажмите «Загрузить модели»")
            self.logLine.emit("инференс не запущен: " + text)
            self.requestCatalog()
            self.requestPacks()
        elif kind == "lang":
            code = str(data.get("code") or "")
            if code:
                self._mt_active_lang = code
                self.modelsChanged.emit()
        elif kind == "log":
            text = str(data)
            # технические эхо-строки движка не показываем тостами
            if text.startswith("[engine] команда:"):
                return
            self.logLine.emit(text)
        elif kind == "error":
            app_diag.get().record_stage(
                "IPC", "FAILED", reason_code="engine_error",
                error=str(data), traceback=str(data.get("traceback")
                                              if isinstance(data, dict)
                                              else ""))
            message = str(data.get("message") if isinstance(data, dict)
                          else data)
            self._last_engine_error = message
            # Ошибка НЕИЗВЕСТНОЙ КОМАНДЫ (расхождение версий GUI/движка) не
            # значит, что движок остановился: процесс жив и работает.
            # Ошибка загрузки моделей по-прежнему переводит движок в ERROR.
            if isinstance(data, dict) and data.get("scope") == "command":
                self.warning.emit(message)
            else:
                self._set_state("ERROR", message)
            # Панель моделей не должна хранить устаревший «работает».
            try:
                self.requestCatalog()
            except Exception:
                pass

    def _on_text(self, ru: str, es: str, tone: str = "",
                 partial: bool = False, translated: int = 0,
                 total: int = 0) -> None:
        self._last_out = (ru, es)
        self._last_partial = bool(partial)
        self._last_counts = (int(translated), int(total))
        self.lastPhraseChanged.emit()
        self.textReady.emit(ru, es, tone)
        if (ru or "").strip() and not (es or "").strip():
            # Перевод не получился: исходный текст уже на экране, озвучки
            # нет. Не подменяем перевод русским и не молчим об ошибке.
            self.errorMessage.emit(
                "перевод не удался — распознанный текст сохранён, "
                "озвучка не запущена")
        self._set_busy(False)
        self._pump_queue()

    def _push_settings(self) -> None:
        if self._translator is None:
            return
        self._translator.set_lang(self._lang_code)
        self._translator.set_mode(self._mode)
        self._translator.set_auto_download(self._auto_download)
        self._translator.set_src_lang(self._src_lang)
        self._translator.set_peer_lang(self._peer_lang)
        self._translator.set_incoming_lang(self._incoming_lang)
        self._translator.set_liveliness(self._liveliness)
        if self._asr_model:
            self._translator.set_asr_model(self._asr_model)
        # какие модели реально установлены — для экрана настроек
        self._translator.request_models()

    def _apply_catalog(self, data) -> None:
        self._catalog = [m for m in (data.get("models") or [])
                         if isinstance(m, dict)]
        self._models_loaded = bool(data.get("loaded"))
        self.catalogChanged.emit()
        self.modelsLoadedChanged.emit()

    def _apply_download_run(self, data) -> None:
        """Начало/конец загрузки целиком (событие download_run движка)."""
        state = str(data.get("state", "") or "")
        if state == "START":
            self._dl_total = int(data.get("total", 0) or 0)
            self._dl_done = 0
            self._dl_seen = {}
            self._dl_busy = True
        else:
            self._dl_busy = False
            # Загрузка целиком закончилась, а карточка осталась в
            # «подключении»: модель не успела отправить своё событие.
            # Иначе кнопка «Отменить» висела бы вечно.
            for model_id, item in list(self._downloads.items()):
                if item.get("state") == "CONNECTING":
                    self._downloads.pop(model_id, None)
            if state == "CANCELLED":
                for model_id, item in list(self._downloads.items()):
                    if item.get("state") in ("DOWNLOADING", "INSTALLING"):
                        updated = dict(item)
                        updated.update({"state": "CANCELLED", "percent": 0,
                                        "message": "отменено"})
                        self._downloads[model_id] = updated
            if state == "ERROR" and not self._download_error:
                self._download_error = "загрузка не завершилась"
                self.errorMessage.emit(self._download_error)
        self.downloadsChanged.emit()

    def _apply_download(self, data) -> None:
        model_id = str(data.get("id", "") or "")
        request = str(data.get("request", "") or model_id)
        state = str(data.get("state", "") or "")
        entry = {
            "id": model_id, "request": request, "state": state,
            "percent": int(data.get("percent", 0) or 0),
            "mb": float(data.get("mb", 0) or 0),
            "expected_mb": float(data.get("expected_mb", 0) or 0),
            "speed_mbps": float(data.get("speed_mbps", 0) or 0),
            "eta_sec": int(data.get("eta_sec", 0) or 0),
            "label": str(data.get("label", "") or ""),
            "message": str(data.get("message", "") or ""),
        }
        # У TTS id в каталоге — движок ("xtts"), а движок шлёт события
        # по repo ("coqui/XTTS-v2"). Раньше событие создавало вторую,
        # никому не видимую запись: карточка висела в «Подключении».
        keys = {model_id}
        if request and request != model_id and request in self._downloads:
            keys.add(request)
        for key in keys:
            self._downloads[key] = dict(entry, id=key)
        # Учёт прогресса всей загрузки: закрытая модель даёт 100%, текущая —
        # свой процент. Так полоса не откатывается на следующей модели.
        if state == "READY":
            if model_id in self._dl_seen:
                self._dl_seen.pop(model_id, None)
                self._dl_done += 1
        elif state in ("DOWNLOADING", "INSTALLING"):
            self._dl_seen[model_id] = int(data.get("percent", 0) or 0)
        # Пауза: движок отвечает CANCELLED, но карточка остаётся в «Пауза».
        if state == "CANCELLED" and request in self._paused:
            item = self._downloads.get(request) or {}
            updated = dict(item)
            updated.update({"state": "PAUSED", "speed_mbps": 0, "eta_sec": 0,
                            "message": "приостановлено; скачанное сохранено"})
            self._downloads[request] = updated
            self.downloadsChanged.emit()
            return
        self.downloadsChanged.emit()
        if state == "READY":
            self._paused.discard(request)
            self.logLine.emit(f"модель установлена: {model_id}")
            self.modelInstalled.emit(model_id)
            self.requestCatalog()
            self.requestPacks()
            for key in keys:
                self._downloads.pop(key, None)
            self.downloadsChanged.emit()
        elif state == "CANCELLED":
            # Состояние остаётся видимым, чтобы в карточке было «Отменено»
            # и кнопка повторной загрузки, а не пустой прогресс.
            self.logLine.emit(f"загрузка {model_id} отменена")
        elif state == "ERROR":
            self._paused.discard(request)
            self._download_error = (
                f"загрузка {model_id}: "
                f"{entry['message'] or 'неизвестная ошибка'}")
            self.errorMessage.emit(self._download_error)
            # Запись больше не «в процессе», но причина и Retry остаются.
            self.downloadsChanged.emit()

    def _apply_mode(self, data) -> None:
        """Фактические параметры режима от движка."""
        self._mode = str(data.get("mode", self._mode) or self._mode)
        self._mode_info = (
            f"ASR {data.get('asr_model', '')} ({data.get('asr_compute', '')})"
            f", beam {data.get('beam_size', '')}"
            f", TTS chunk {data.get('stream_chunk', '')}"
            f", проверок синтеза {data.get('verify_attempts', '')}"
            f"; вариантов ASR: {data.get('asr_alternatives', 0)}"
            f", TTS: {data.get('tts_alternatives', 0)}")
        self.modeChanged.emit()

    def _apply_metrics(self, data) -> None:
        """Метрики реплики: в UI (последние) и в диагностический лог.

        Сливаем с предыдущими, а не заменяем: протокол, счётчики отказов
        и строку таймингов не должно стирать очередное событие метрик.
        """
        merged = dict(self._metrics)
        merged.update({k: v for k, v in data.items() if k != "event"})
        self._metrics = merged
        try:
            self._dropped = int(data.get("dropped", self._dropped) or 0)
            self._cancelled = int(data.get("cancelled", self._cancelled) or 0)
        except Exception:
            pass
        self.metricsChanged.emit()
        try:
            import json
            logs = os.path.join(sp.workspace(), "logs")
            os.makedirs(logs, exist_ok=True)
            line = {"ts": time.strftime("%Y-%m-%d %H:%M:%S"), **self._metrics}
            with open(os.path.join(logs, "diagnostics.log"), "a",
                      encoding="utf-8") as fh:
                fh.write(json.dumps(line, ensure_ascii=False) + "\n")
        except Exception:
            pass

    def _apply_pack(self, data) -> None:
        """Состояние языкового пакета: в общий статус и в его карточку."""
        code = str(data.get("code", "") or "")
        state = str(data.get("state", "") or "")
        msg = str(data.get("message", "") or "")
        now = time.time()
        if state in ("DOWNLOADING", "INSTALLING"):
            prev = self._pack_downloads.get(code) or {}
            mb = float(data.get("mb") or 0)
            expected = float(data.get("expected_mb") or 0) or float(
                prev.get("expected_mb") or 0)
            speed = float(prev.get("speed") or 0)
            last_mb = float(prev.get("mb") or 0)
            last_at = float(prev.get("at") or 0)
            if last_at and now - last_at > 0.2 and mb >= last_mb:
                inst = (mb - last_mb) / (now - last_at)
                # Сглаживание: иначе цифра скачет на каждом событии.
                speed = inst if speed <= 0 else speed * 0.6 + inst * 0.4
            elif now - last_at > 3.0:
                speed = 0.0
            percent = int(data.get("percent") or 0)
            if expected:
                percent = int(min(99, mb * 100.0 / expected))
            self._pack_downloads[code] = {
                "state": "DOWNLOADING", "percent": percent,
                "mb": mb, "expected_mb": expected, "speed": speed,
                "model": str(data.get("model_name") or data.get("model")
                               or prev.get("model") or ""),
                "at": now, "message": ""}
            self._package_status = (f"пакет {code}: {mb:.0f} / {expected:.0f} МБ"
                                    if expected else f"пакет {code}: загрузка")
        elif state == "READY":
            self._package_status = f"пакет {code} готов"
            self.logLine.emit(self._package_status)
            self._pack_downloads[code] = {
                "state": "READY", "percent": 100,
                "mb": float((self._pack_downloads.get(code) or {}).get(
                    "expected_mb") or 0),
                "expected_mb": float((self._pack_downloads.get(code) or {}).get(
                    "expected_mb") or 0),
                "speed": 0, "model": "", "message": "готов", "at": now}
            self.requestPacks()
            self.requestCatalog()
            self.requestModels()
        elif state == "REMOVED":
            self._package_status = f"пакет {code} удалён"
            self.logLine.emit(self._package_status)
            self._pack_downloads.pop(code, None)
            self.requestPacks()
            self.requestCatalog()
        elif state == "CANCELLED":
            # Отмена — не ошибка: карточка должна предложить «Скачать»/
            # «Повторить», а не красную ошибку.
            self._package_status = f"пакет {code}: загрузка отменена"
            self.logLine.emit(self._package_status)
            self._pack_downloads[code] = {
                "state": "CANCELLED", "percent": 0, "mb": 0,
                "expected_mb": float((self._pack_downloads.get(code) or {}).get(
                    "expected_mb") or 0), "speed": 0, "model": "",
                "message": "отменено", "at": now}
        else:
            self._package_status = f"пакет {code}: ошибка {msg}".strip()
            self._pack_downloads[code] = {
                "state": "ERROR", "percent": 0, "mb": 0,
                "expected_mb": float((self._pack_downloads.get(code) or {}).get(
                    "expected_mb") or 0), "speed": 0, "model": "",
                "message": msg or "ошибка", "at": now}
            self.errorMessage.emit(self._package_status)
        self.packageChanged.emit()
        self.packsChanged.emit()

    def _apply_models(self, data) -> None:
        """Сохранить ответ движка о моделях и обновить UI."""
        self._asr_models = [
            {"name": str(m.get("name", "")),
             "label": str(m.get("name", "")),
             "active": bool(m.get("active"))}
            for m in (data.get("asr") or []) if isinstance(m, dict)]
        # Выбранная модель важнее загруженной: показ «выбрана, но не
        # работает» иначе пропадал после перезапуска движка.
        cur = str(data.get("asr_selected") or data.get("asr_current") or "")
        if cur:
            self._asr_model = cur
        self._asr_active = str(data.get("asr_current") or "")
        self._tts_models = [
            {"id": str(m.get("id") or m.get("name", "")),
             "name": str(m.get("name", "")),
             "label": str(m.get("name", "")),
             "installed": bool(m.get("installed")),
             "active": bool(m.get("active"))}
            for m in (data.get("tts") or []) if isinstance(m, dict)]
        self._tts_model = str(data.get("tts_current") or "")
        # Явные поля: активный (в памяти) и выбранный (цель) раздельно.
        # Старый ключ tts_engine оставлен для совместимости.
        if "tts_active" in data:
            self._tts_active = str(data.get("tts_active") or "")
        else:
            cur_engine = str(data.get("tts_engine") or "")
            if cur_engine:
                self._tts_active = cur_engine
        cur_engine = str(data.get("tts_selected")
                         or data.get("tts_engine") or "")
        if cur_engine and not self._tts_engine:
            self._tts_engine = cur_engine
        cur_state = str(data.get("tts_state") or "")
        if cur_state:
            self._tts_state = cur_state
        self.ttsChanged.emit()
        self.ttsStateChanged.emit()
        self._src_langs = [
            {"code": str(m.get("code", "")),
             "label": str(m.get("name", "") or m.get("code", ""))}
            for m in (data.get("src_languages") or []) if isinstance(m, dict)]
        cur_src = str(data.get("src_current") or "")
        if cur_src:
            self._src_lang = cur_src
        self._mt_info = [
            {"pair": str(m.get("pair", "")),
             "installed": bool(m.get("installed")),
             "models": ", ".join(m.get("models") or [])}
            for m in (data.get("mt") or []) if isinstance(m, dict)]
        self.modelsChanged.emit()

    # ==================================================================
    # СЛУЖЕБНОЕ
    # ==================================================================
    def _emit_level(self) -> None:
        level = float(self._level)
        rec = self.recorder
        if rec is not None:
            try:
                level = max(level, float(getattr(rec, "level", 0.0) or 0.0))
            except Exception:
                pass
        self.levelChanged.emit(level)

    def _poll(self) -> None:
        if self._translator is not None:
            try:
                self._translator.poll()
            except Exception:
                pass
            self._ping_engine()
            self._monitor_engine()
        self._retune_poll()
        self._drain_playback_diag()
        self._drain_acks()

    def _retune_poll(self) -> None:
        """Чаще опрашивать движок, пока идёт операция.

        Чанк TTS, пришедший в очередь, иначе ждёт тика таймера до 100 мс:
        это прямая добавка к задержке первого звука. В простое остаётся
        100 мс, чтобы не будить GUI впустую.
        """
        busy = bool(self._busy or self._active_cmd or self._hold_wait_play)
        want = POLL_BUSY_MS if busy else POLL_IDLE_MS
        if self._poll_timer.interval() != want:
            self._poll_timer.setInterval(want)

    def _ping_engine(self) -> None:
        """Проверить основной IPC-цикл запросом ping (ответ — pong).

        Пока идёт загрузка модели или длинная команда, ping не нужен:
        главный цикл законно занят, а прогресс показывает cmd_start/diag.
        """
        t = self._translator
        if t is None:
            return
        try:
            if not t.ready or self._state in ("STOPPED", "STOPPING", "ERROR"):
                return
            # M3: синтез не блокирует IPC-цикл движка - ping нужен и во время
            # него (именно так проверяется отзывчивость управления).
            busy_loop = self._loading or (
                bool(self._active_cmd)
                and self._active_cmd not in ("translate", "speak",
                                             "incoming_speak"))
            if busy_loop:
                return
            info = t.process_info()
            if not info.get("alive"):
                return
            now = time.time()
            if self._ping_sent_ts and now - self._ping_sent_ts < PING_INTERVAL:
                return
            self._ping_seq += 1
            ok = t.send({"cmd": "ping", "id": f"ping-{self._ping_seq}",
                         "ts": now})
            if ok:
                self._ping_sent_ts = now
                if not self._ping_out_since:
                    self._ping_out_since = now
        except Exception:
            return

    def _monitor_engine(self) -> None:
        """Процесс, heartbeat и подтверждение звука — раз в 100 мс."""
        t = self._translator
        if t is None:
            return
        try:
            info = t.process_info()
        except Exception:
            return
        # Процесс завершился, но событие process_exit не пришло (нет строки
        # EOF или процесс убит извне) — фиксируем сами.
        if (not info.get("alive") and info.get("state") == "EXITED"
                and self._state not in ("STOPPED", "STOPPING", "ERROR")
                and str(info.get("exit_code")) != self._process_exit_reported):
            code = info.get("exit_code")
            self._process_exit_reported = str(code)
            try:
                app_diag.get().record_stage(
                    "IPC", "FAILED", reason_code="process_exited",
                    exit_code=code)
            except Exception:
                pass
            self._engine_gone(f"движок завершился (код {code})")
        # Диагностика зависаний: раздельно «цикл не отвечает», «операция
        # молчит» и «загрузка моделей идёт долго». Процесс не убиваем.
        if info.get("alive") and self._state not in ("STOPPED", "STOPPING",
                                                     "ERROR"):
            now = time.time()
            t_send = str(getattr(t, "last_send_error", "") or "")
            if t_send and t_send != self._send_error_seen:
                self._send_error_seen = t_send
                try:
                    app_diag.get().record_stage(
                        "IPC", "FAILED", reason_code="ipc_write_failed",
                        error_class="EnginePipeError",
                        last_stage=self._last_stage)
                except Exception:
                    pass
                self.logLine.emit("нет записи в движок: проверьте соединение")
            loading = bool(self._loading) or self._active_cmd in _LOAD_CMDS
            idle = (not self._busy and not self._active_cmd and not loading)
            if (idle and self._ping_out_since
                    and now - self._ping_out_since > PING_TIMEOUT
                    and not self._loop_hung_reported):
                self._loop_hung_reported = True
                try:
                    app_diag.get().record_stage(
                        "IPC", "FAILED", reason_code="ipc_loop_hung",
                        last_stage=self._last_stage,
                        silent_ms=int((now - self._ping_out_since) * 1000))
                except Exception:
                    pass
                self.logLine.emit(
                    "главный цикл движка не отвечает на ping дольше "
                    f"{int(PING_TIMEOUT)} с — смотрите диагностику")
            if self._active_cmd and not self._stall_reported:
                age = now - (self._cmd_started_ts or now)
                silence = now - (self._last_progress_ts or now)
                if (self._active_cmd in _LOAD_CMDS
                        and age > LOAD_STALL_SECONDS):
                    self._stall_reported = "model_load_stalled"
                    try:
                        app_diag.get().record_stage(
                            "IPC", "FAILED", reason_code="model_load_stalled",
                            last_stage="MT_LOAD", silent_ms=int(age * 1000))
                    except Exception:
                        pass
                    self.logLine.emit(
                        "загрузка моделей идёт дольше "
                        f"{int(LOAD_STALL_SECONDS / 60)} мин — это не зависание "
                        "IPC, ждём или смотрите лог движка")
                elif (self._active_cmd in _LONG_CMDS
                      and silence > OP_STALL_SECONDS):
                    self._stall_reported = "operation_stalled"
                    try:
                        app_diag.get().record_stage(
                            "IPC", "FAILED", reason_code="operation_stalled",
                            last_stage=self._last_stage,
                            silent_ms=int(silence * 1000))
                    except Exception:
                        pass
                    self.logLine.emit(
                        f"операция «{self._active_cmd}» не сообщает прогресс "
                        f"{int(OP_STALL_SECONDS)} с — этап "
                        f"{self._last_stage or 'неизвестен'}")
        # Звук через мост: успех только после реально проигранных сэмплов.
        if self._bridge_op:
            try:
                bridge = self.bridge
                frames = (int(bridge.status().get("played_frames") or 0)
                          if bridge is not None else 0)
            except Exception:
                frames = 0
            if frames > self._bridge_frames0:
                self._diag_audio_ok("bridge", self._bridge_op)
                self._bridge_op = ""