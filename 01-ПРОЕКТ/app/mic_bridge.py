"""Мост микрофон -> выход с учётом индивидуальных частот устройств.

Раньше мост открывал потоки на фиксированной частоте (48 кГц), но часть
устройств на «чужих» частотах отдаёт тишину. Теперь частота подбирается
по каждому устройству отдельно (app/audiodev.py).
"""

from __future__ import annotations

import threading
import time
from collections import deque

import numpy as np

import playback_metrics

BLOCK = 1024        # размер блока
RATE_CANDIDATES = (48000, 44100, 32000, 16000)

# Явный жизненный цикл MicBridge. Существующей модели (bool running) не
# хватало: при ошибке на любом шаге start() оставались открытые потоки, а
# повторный старт молча перезаписывал ссылки. FAILED всегда означает, что
# откат выполнен, а исходное исключение сохранено в start_error.
STATE_NEW = "NEW"
STATE_STARTING = "STARTING"
STATE_RUNNING = "RUNNING"
STATE_STOPPING = "STOPPING"
STATE_STOPPED = "STOPPED"
STATE_FAILED = "FAILED"

# Предел очереди перевода в СЕКУНДАХ. Движок отдаёт готовый перевод
# пачкой (куски по ~0,5 с), поэтому ограничение «8 чанков» обрезало
# длинные фразы: хвост не доходил до кабеля. Предел должен быть БОЛЬШЕ
# самой длинной фразы движка (MAX_SEG = 10 с), иначе обрезка вернётся;
# 30 с — это MAX_SEG с большим запасом. 30 с моно float32 — ~5,6 МБ.
STREAM_MAX_SEC = 30.0
# Второй предел — число чанков: длительность ограничивает байты, но поток
# микрочанков (по 1 сэмплу) иначе набил бы миллионы элементов. Политика
# переполнения здесь - вытеснение самого старого с ЯВНЫМ учётом в ledger
# (note_drop), а не молчаливая потеря.
STREAM_MAX_ITEMS = 4096

# Порог мягкого лимитера: выше начинается плавное сжатие.
LIMIT_THRESHOLD = 0.90
# Асимптота лимитера. Раньше она была ровно 1.0, и при большом перегрузе
# float32 округлялся к 1.0 → int16 давал 32767, то есть цифровой клип
# (замер: 1584 клипованных отсчёта на outgoing_ru.wav ×4). Потолок ниже
# единицы оставляет запас на округление.
LIMIT_CEILING = 0.98


def _soft_limit(x: np.ndarray, threshold: float = LIMIT_THRESHOLD) -> np.ndarray:
    """Мягкий лимитер: пики сжимаются плавно, без жёсткой обрезки.

    Жёсткий np.clip(x, -1, 1) срезал вершины пиков — на слух это
    «проглоченные» согласные и щелчки. Здесь всё, что ниже порога,
    проходит без изменений, а выбросы выше порога плавно подводятся
    к единице (tanh-подобная кривая).
    """
    a = np.abs(x)
    peak = float(a.max()) if a.size else 0.0
    if peak <= threshold:
        return x
    out = x.copy()
    over = a > threshold
    exc = a[over] - threshold
    headroom = max(LIMIT_CEILING - threshold, 1e-6)
    compressed = threshold + headroom * np.tanh(exc / headroom)
    out[over] = np.sign(x[over]) * compressed
    return out


def pick_sample_rate(mic_device, render_device) -> int:
    """Частота, которую поддерживают оба устройства (иначе речь разъедется)."""
    import sounddevice as sd

    def works(device, rate, kind):
        try:
            if kind == "input":
                with sd.InputStream(samplerate=rate, channels=1, dtype="float32",
                                    device=device, blocksize=1024):
                    pass
            else:
                with sd.OutputStream(samplerate=rate, channels=1, dtype="float32",
                                     device=device, blocksize=1024):
                    pass
            return True
        except Exception:
            return False

    for rate in RATE_CANDIDATES:
        if (mic_device is None or works(mic_device, rate, "input")) and \
           (render_device is None or works(render_device, rate, "output")):
            return rate
    return 48000


class MicBridge:
    """Непрерывный мост микрофон -> устройство вывода с подмешиванием фраз."""

    def __init__(self, mic_device: int | None, render_device: int | None,
                 mic_gain: float = 1.0, phrase_gain: float = 1.0,
                 monitor_device: int | None = None,
                 monitor_gain: float = 1.0):
        self.mic_device = mic_device
        self.render_device = render_device
        self.mic_gain = mic_gain
        self.phrase_gain = phrase_gain
        # Устройство, на котором ИГРОК слушает себя. Если оно отличается от
        # render_device, фраза дублируется туда — чтобы игрок её слышал.
        self.monitor_device = monitor_device
        if monitor_device is not None and monitor_device == render_device:
            self.monitor_device = None
        # Громкость перевода в наушниках (что слышит игрок).
        self.monitor_gain = monitor_gain
        # Монитор может открыться не на той же частоте, что кабель:
        # тогда данные для наушников ресемплим заранее (в push_*).
        self._mon_sr = 0
        self.monitor_error = ""
        # Имя устройства монитора для UI (индекс игроку ничего не говорит).
        self.monitor_device_name = ""
        # Сколько чанков не дошло до наушников, пока поток не открылся.
        # Раньше они молча копились в _mon_q и пропадали без следа.
        self.monitor_dropped = 0
        self._mon_retry_at = 0.0
        # Пробовали ли уже открыть поток наушников. До первой попытки
        # чанки копятся (монитор открывается сразу в start()), после
        # неудачи — отбрасываются с учётом, а не молча.
        self._mon_tried = False

        self.sr = pick_sample_rate(mic_device, render_device)
        # Диагностика воспроизведения (Stage 3, шаг 1): только счётчики.
        # Никаких решений о том, что играть, здесь не принимается.
        self.metrics = playback_metrics.PlaybackMetrics()
        self.metrics.ledger("cable_out", self.sr)
        self.metrics.ledger("monitor_out", self.sr)
        self._mic_blocks: deque[np.ndarray] = deque(maxlen=16)
        # последние секунды микрофона: нужно, чтобы по кнопке перевести
        # то, что игрок только что сказал
        self._recent: deque[np.ndarray] = deque(maxlen=800)
        # «заглушка»: русский голос приглушен, в кабель идёт только перевод.
        # Стартовое состояние БЕЗОПАСНОЕ: microphone не идёт ни в один выход,
        # пока не подтверждено, что вывод — реальный виртуальный кабель.
        self.ducked = True
        self._mic_gain_now = 0.0
        # сколько чанков перевода потеряно из-за переполнения очереди
        self.stream_dropped = 0
        self.stream_dropped_samples = 0
        # Сколько сэмплов перевода реально ушло в выходной поток. По этому
        # счётчику видно, что звук начал играть, а не только лёг в очередь.
        self.played_frames = 0
        self._phrase: np.ndarray | None = None
        self._phrase_pos = 0
        # Потоковое аудио (живой перевод): очередь чанков без maxlen —
        # ограничиваем не числом кусков, а длиной в сэмплах.
        self._stream_q: deque[np.ndarray] = deque()
        self._stream_len = 0
        # очередь для наушников (что слышит игрок)
        self._mon_q: deque[np.ndarray] = deque()
        self._mon_len = 0
        self._lock = threading.Lock()
        # Закрытие жизненного цикла: новые push отклоняются, пока stop()
        # не остановит потоки и не разберёт остаток очереди.
        self._closing = False
        self._in = None
        self._out = None
        self._mon = None
        self.running = False
        # Отдельный замок только для переходов состояния: он НИКОГДА не
        # удерживается во время stop()/close() потоков (R-04).
        self._life_lock = threading.RLock()
        self.state = STATE_NEW
        self.start_error = ""
        self.cleanup_errors: list[str] = []
        self.peak_out = 0.0
        self.mic_peak = 0.0
        # Общая громкость того, что уходит В КАБЕЛЬ (и речь, и перевод).
        # master_gain = 1.0 — как есть.
        self.out_gain = 1.0

    # ---------- внутреннее ----------
    def _in_callback(self, indata, frames, time_info, status):  # noqa: ARG001
        mono = indata[:, 0] if indata.ndim > 1 else indata
        block = mono.astype(np.float32).copy()
        self._mic_blocks.append(block)
        self._recent.append(block)
        self.mic_peak = max(self.mic_peak * 0.995, float(np.abs(mono).max()))

    def _out_callback(self, outdata, frames, time_info, status):  # noqa: ARG001
        # Исключение здесь PortAudio считает отказом потока: кабель замолкает
        # до переоткрытия. Поэтому любая ошибка смешивания = тишина, а не краш.
        try:
            self._mix_out(outdata, frames)
        except Exception:
            try:
                outdata.fill(0)
            except Exception:
                pass

    def _mix_out(self, outdata, frames) -> None:
        cable = self.metrics.ledger("cable_out", self.sr)
        with self._lock:
            if self._mic_blocks:
                chunk = self._mic_blocks.popleft()
            else:
                chunk = np.zeros(0, dtype=np.float32)
            if len(chunk) < frames:
                chunk = np.pad(chunk, (0, frames - len(chunk)))
            elif len(chunk) > frames:
                chunk = chunk[:frames]

            phrase_part = np.zeros(frames, dtype=np.float32)
            if self._phrase is not None:
                remaining = len(self._phrase) - self._phrase_pos
                take = min(frames, remaining)
                if take > 0:
                    phrase_part[:take] = self._phrase[self._phrase_pos:self._phrase_pos + take]
                    self._phrase_pos += take
                    if self._phrase_pos >= len(self._phrase):
                        self._phrase = None
                        self._phrase_pos = 0

            # потоковое аудио (живой перевод) — тянем из очереди столько
            # чанков, сколько нужно на целый блок: короткие куски не должны
            # оставлять провалы между собой.
            stream_part = np.zeros(frames, dtype=np.float32)
            pos = 0
            while pos < frames and self._stream_q:
                head = self._stream_q[0]
                take = min(frames - pos, len(head))
                if take <= 0:
                    self._stream_q.popleft()
                    continue
                stream_part[pos:pos + take] = head[:take]
                self.played_frames += take
                # Атрибуция по диапазону: только сэмплы этого чанка.
                try:
                    cable.note_take(take)
                except Exception:
                    pass
                self._stream_len = max(0, self._stream_len - take)
                if take < len(head):
                    self._stream_q[0] = head[take:]
                else:
                    self._stream_q.popleft()
                pos += take
        # Учёт недобора: поведение вывода не меняется (тишина как была).
        try:
            cable.note_callback(frames, pos)
        except Exception:
            pass

        # «заглушка»: пока она включена, русский голос в кабель НЕ идёт —
        # слышен только перевод (переключатель языка)
        # Затухание быстрое (чтобы русский не лез в первые слова перевода),
        # возврат плавный: без него русский «резко обрывался».
        target = 0.0 if self.ducked else self.mic_gain
        if self._mic_gain_now < target:
            self._mic_gain_now = min(target, self._mic_gain_now + 0.08)
        else:
            self._mic_gain_now = max(target, self._mic_gain_now - 0.25)
        mic_gain = self._mic_gain_now
        mix = chunk * mic_gain + (phrase_part + stream_part) * self.phrase_gain
        # Общая громкость кабеля
        mix *= self.out_gain
        # Мягкий лимитер вместо жёсткого np.clip: жёсткий клип срезал пики
        # и звучал как «проглоченные» согласные. Здесь выбросы плавно
        # сжимаются, а обычная громкость не меняется.
        mix = _soft_limit(mix)
        self.peak_out = max(self.peak_out * 0.99, float(np.abs(mix).max()))
        outdata[:] = mix.reshape(-1, 1)

    # ---------- публичное ----------
    def _rollback(self, created: list[tuple[str, object]]) -> None:
        """Остановить и закрыть всё, что успели создать (вне self._lock).

        Ошибки очистки не подменяют исходное исключение: они копятся в
        ``cleanup_errors`` для диагностики.
        """
        # Созданные потоки + всё, что успело попасть в атрибуты (например,
        # монитор, открытый прямо перед исключением): ничего не теряем.
        ordered: list[tuple[str, object]] = []
        seen: set[int] = set()
        for name, stream in reversed(created):
            if stream is not None and id(stream) not in seen:
                seen.add(id(stream))
                ordered.append((name, stream))
        for name, stream in (("mon", self._mon), ("out", self._out),
                             ("in", self._in)):
            if stream is not None and id(stream) not in seen:
                seen.add(id(stream))
                ordered.append((name, stream))
        for name, stream in ordered:
            try:
                stream.stop()
            except Exception as exc:  # noqa: BLE001
                self.cleanup_errors.append(f"{name}.stop: {exc}")
            try:
                stream.close()
            except Exception as exc:  # noqa: BLE001
                self.cleanup_errors.append(f"{name}.close: {exc}")
        with self._lock:
            self._in = None
            self._out = None
            self._mon = None
            self._mon_sr = 0

    def start(self) -> None:
        """Идемпотентный старт с полным откатом при ошибке на любом шаге."""
        import sounddevice as sd
        with self._life_lock:
            if self.state in (STATE_STARTING, STATE_RUNNING):
                return
            if self.state == STATE_STOPPING:
                raise RuntimeError("MicBridge останавливается: старт невозможен")
            self.state = STATE_STARTING
            self.running = False
            self.start_error = ""
            self.cleanup_errors = []
        created: list[tuple[str, object]] = []
        try:
            self._mic_blocks.clear()
            self._phrase = None
            self._phrase_pos = 0
            with self._lock:
                self._closing = False
                self.metrics.cancel("bridge_start")
                self._stream_q.clear()
                self._stream_len = 0
                self._mon_q.clear()
                self._mon_len = 0

            mic_kwargs = ({"device": self.mic_device}
                          if self.mic_device is not None else {})
            out_kwargs = ({"device": self.render_device}
                          if self.render_device is not None else {})
            self._in = sd.InputStream(
                samplerate=self.sr, channels=1, dtype="float32",
                blocksize=BLOCK, callback=self._in_callback, **mic_kwargs)
            created.append(("in", self._in))
            self._out = sd.OutputStream(
                samplerate=self.sr, channels=1, dtype="float32",
                blocksize=BLOCK, callback=self._out_callback, **out_kwargs)
            created.append(("out", self._out))
            self._in.start()   # каждый шаг откатывается при ошибке
            self._out.start()
            # Отдельный выход в наушники: игрок слышит перевод (то, что
            # говорят его персонажу), не мешая кабелю. Монитор открываем с
            # подбором частоты: у наушников она не всегда совпадает.
            self._mon = None
            self._mon_sr = 0
            self.monitor_error = ""
            self._mon_tried = False
            if self.monitor_device is not None:
                self._open_monitor()
                if self._mon is not None:
                    created.append(("mon", self._mon))
        except BaseException as exc:
            # Откат: остановить запущенное, закрыть открытое, снять колбэки,
            # обнулить ссылки. Исходное исключение сохраняется и бросается.
            with self._life_lock:
                self.state = STATE_STOPPING
            self._rollback(created)
            with self._life_lock:
                self.state = STATE_FAILED
                self.start_error = f"{type(exc).__name__}: {exc}"
                self.running = False
            raise
        with self._life_lock:
            self.state = STATE_RUNNING
            self.running = True

    def _open_monitor(self) -> None:
        """Открыть поток в наушники на первой поддерживаемой частоте."""
        import sounddevice as sd
        self._mon = None
        self.monitor_error = ""
        try:
            self.monitor_device_name = str(
                sd.query_devices(self.monitor_device)["name"])
        except Exception:
            self.monitor_device_name = f"устройство {self.monitor_device}"
        rates = []
        if self.sr:
            rates.append(int(self.sr))
        rates.extend(r for r in RATE_CANDIDATES if r not in rates)
        for rate in rates:
            try:
                stream = sd.OutputStream(
                    samplerate=rate, channels=1, dtype="float32",
                    blocksize=BLOCK, callback=self._mon_callback,
                    device=self.monitor_device)
                stream.start()
            except Exception as exc:  # noqa: BLE001
                self.monitor_error = f"{type(exc).__name__}: {exc}"
                continue
            with self._lock:
                if self._closing:
                    closing = True
                else:
                    closing = False
                    # Очередь была набрана для старого/неоткрытого потока:
                    # её остаток больше не сыграет, учитываем как отменённый,
                    # а не теряем молча. Отменяем ДО смены частоты, чтобы
                    # played_ms старых сэмплов считался по их частоте.
                    self.metrics.cancel("monitor_reopen",
                                        sinks=("monitor_out",))
                    self._mon_q.clear()
                    self._mon_len = 0
                    self._mon = stream
                    self._mon_sr = int(rate)
                    self.metrics.ledger("monitor_out", rate)
            if closing:
                # stop() уже начался, пока поток открывался: не оставляем
                # работающий поток после закрытия. Останавливаем ВНЕ замка:
                # PortAudio stop() ждёт колбэк, а колбэк берёт этот же замок
                # (R-04; тот же класс, что P0-1 входящего пути).
                try:
                    stream.stop()
                    stream.close()
                except Exception:
                    pass
                return
            self.monitor_error = ""
            self._mon_tried = True
            return
        # Не смогли — не роняем мост: кабель и микрофон должны работать.
        self._mon = None
        self._mon_sr = 0
        self._mon_tried = True
        if self.monitor_error:
            self.monitor_error = (
                f"наушники не открылись: {self.monitor_error}")

    def set_monitor_device(self, device: int | None) -> None:
        """Сменить устройство наушников на лету (без перезапуска моста)."""
        if device is not None and device == self.render_device:
            device = None
        if device == self.monitor_device:
            return
        self.monitor_device = device
        if not self.running:
            return
        old = self._mon
        self._mon = None
        if old is not None:
            try:
                old.stop()
                old.close()
            except Exception:
                pass
        with self._lock:
            self.metrics.cancel("monitor_device_change",
                                sinks=("monitor_out",))
            self._mon_q.clear()
            self._mon_len = 0
            self._mon_sr = 0
        self.monitor_dropped = 0
        if device is not None:
            self._open_monitor()


    def stop(self) -> None:
        """Идемпотентно остановить мост без потери атрибуции остатка.

        Порядок важен: сначала запрещаем новые push, затем останавливаем
        потоки (PortAudio дожидается активного колбэка), и только потом
        отменяем оставшиеся метаданные. Если отменить до остановки, колбэк
        успевает забрать PCM уже без метаданных — это и давало
        unattributed_samples. stop()/close() вызываются ВНЕ self._lock:
        колбэк берёт тот же замок (R-04), иначе был бы дедлок.
        """
        with self._life_lock:
            if self.state == STATE_STOPPING:
                # Параллельный stop() уже чистит ресурсы.
                return
            self.state = STATE_STOPPING
        with self._lock:
            self._closing = True
        streams = (self._in, self._out, self._mon)
        self._in = self._out = self._mon = None
        for stream in streams:
            if stream is None:
                continue
            try:
                stream.stop()
            except Exception as exc:  # noqa: BLE001
                self.cleanup_errors.append(f"stop: {exc}")
            try:
                stream.close()
            except Exception as exc:  # noqa: BLE001
                self.cleanup_errors.append(f"close: {exc}")
        with self._lock:
            # Колбэки больше не идут: всё, что осталось в очереди,
            # никогда не сыграет. Учитываем как discarded.
            self.metrics.cancel("bridge_stop")
            self._stream_q.clear()
            self._stream_len = 0
            self._mon_q.clear()
            self._mon_len = 0
            self._phrase = None
            self._phrase_pos = 0
        self._mon_sr = 0
        self.running = False
        with self._life_lock:
            self.state = STATE_STOPPED

    def _mon_callback(self, outdata, frames, time_info, status):  # noqa: ARG001
        """Вывод в наушники: перевод с регулируемой громкостью."""
        try:
            self._mix_mon(outdata)
        except Exception:
            try:
                outdata.fill(0)
            except Exception:
                pass

    def _mix_mon(self, outdata) -> None:
        need = outdata.shape[0]
        out = np.zeros(need, dtype=np.float32)
        pos = 0
        monitor = self.metrics.ledger("monitor_out", self._mon_sr or self.sr)
        with self._lock:
            while pos < need and self._mon_q:
                chunk = self._mon_q[0]
                take = min(need - pos, len(chunk))
                if take <= 0:
                    self._mon_q.popleft()
                    continue
                out[pos:pos + take] = chunk[:take] * self.monitor_gain
                try:
                    monitor.note_take(take)
                except Exception:
                    pass
                self._mon_len = max(0, self._mon_len - take)
                if take < len(chunk):
                    self._mon_q[0] = chunk[take:]
                else:
                    self._mon_q.popleft()
                pos += take
        try:
            monitor.note_callback(need, pos)
        except Exception:
            pass
        outdata[:, 0] = _soft_limit(out)

    def play_phrase(self, path: str) -> bool:
        """Подмешать фразу в микшер (её услышат все, кто слышит микрофон)."""
        import soundfile as sf
        try:
            data, sr = sf.read(path, dtype="float32", always_2d=False)
        except Exception:
            return False
        if data.ndim > 1:
            data = data.mean(axis=1)
        if sr != self.sr:
            # scipy нет в EXE (исключён из сборки) -> линейная интерполяция
            n_out = int(round(len(data) * self.sr / sr))
            if n_out > 0 and len(data) > 1:
                x_in = np.arange(len(data), dtype=np.float64)
                x_out = np.linspace(0, len(data) - 1, n_out)
                data = np.interp(x_out, x_in, data).astype(np.float32)
        peak = float(np.abs(data).max()) if len(data) else 0.0
        if peak > 1.0:
            data = data / peak
        with self._lock:
            self._phrase = data.astype(np.float32)
            self._phrase_pos = 0

        if self.monitor_device is not None:
            try:
                import sounddevice as sd
                # громкость в наушниках регулируется ползунком
                sd.play(data * self.monitor_gain, samplerate=self.sr,
                        device=self.monitor_device)
            except Exception:
                pass
        return True

    def set_duck(self, flag: bool) -> None:
        """Заглушить/восстановить русский голос в потоке.

        Нужно для «переключателя языка»: игрок говорит по-русски, жмёт
        кнопку — русский мгновенно пропадает, и в кабель идёт только перевод.
        """
        self.ducked = bool(flag)

    def set_gains(self, monitor_gain: float | None = None,
                  phrase_gain: float | None = None,
                  out_gain: float | None = None) -> None:
        """Настроить громкости.

        monitor_gain — что слышит ИГРОК (перевод в наушниках);
        phrase_gain  — громкость ПЕРЕВОДА относительно своей речи;
        out_gain     — общая громкость В КАБЕЛЬ (и речь, и перевод).
        """
        if monitor_gain is not None:
            self.monitor_gain = float(monitor_gain)
        if phrase_gain is not None:
            self.phrase_gain = float(phrase_gain)
        if out_gain is not None:
            self.out_gain = float(out_gain)

    def recent_audio(self, seconds: float = 5.0) -> np.ndarray:
        """Последние N секунд микрофона (то, что игрок только что сказал)."""
        need = max(1, int(self.sr * seconds / 1024))
        with self._lock:
            blocks = list(self._recent)[-need:]
        if not blocks:
            return np.zeros(0, dtype=np.float32)
        return np.concatenate(blocks)

    def push_pcm(self, pcm: np.ndarray, sr: int,
                 request_id: str = "", op_id: str = "") -> bool:
        """Подмешать потоковое аудио в микшер (живой перевод).

        Так перевод идёт В ТОТ ЖЕ поток, что и твоя речь с микрофона,
        а значит Discord/игра услышат и то, и другое.

        Если включён выход в наушники — дубль туда же: игрок слышит, что
        говорит его персонаж (с регулируемой громкостью).

        request_id — только для диагностики: по нему считается, сколько
        сэмплов ЭТОГО запроса реально забрало устройство. На звук не
        влияет; пустой id учитывается как «unattributed».
        """
        if pcm is None or len(pcm) == 0:
            return False
        data = np.asarray(pcm, dtype=np.float32)
        if data.ndim > 1:
            data = data.mean(axis=1)
        data = self._resample(data, sr, self.sr)
        if data is None:
            return False
        peak = float(np.abs(data).max()) if len(data) else 0.0
        if peak > 1.0:
            data = data / peak
        # В наушники кладём всегда, даже если поток ещё не открылся:
        # иначе первый перевод после старта уходил только в кабель.
        mon = self._resample(data, self.sr, self._mon_sr) \
            if self._mon_sr else data
        cable = self.metrics.ledger("cable_out", self.sr)
        with self._lock:
            if self._closing:
                return False
            # Держим до STREAM_MAX_SEC звука: движок отдаёт фразу пачкой,
            # и раньше хвост длинных фраз просто терялся.
            limit = int(self.sr * STREAM_MAX_SEC)
            while self._stream_q and (self._stream_len + len(data) > limit
                                      or len(self._stream_q)
                                      >= STREAM_MAX_ITEMS):
                lost = self._stream_q.popleft()
                cable.note_drop(len(lost))
                self._stream_len -= len(lost)
                self.stream_dropped += 1
                self.stream_dropped_samples += len(lost)
            self._stream_q.append(data.astype(np.float32))
            self._stream_len += len(data)
            cable.note_push(request_id or "unattributed", len(data),
                            op_id=op_id)
            if mon is not None:
                self._push_monitor(mon, request_id, op_id)
        return True

    def push_incoming_pcm(self, pcm: np.ndarray, sr: int,
                          request_id: str = "") -> bool:
        """Отдать аудио входящего перевода только в наушники (не в кабель).

        Критически важно: этот метод НЕ добавляет аудио в _stream_q (кабель),
        иначе русский TTS попадёт обратно в виртуальный микрофон и может быть
        перехвачен перехvatом речи игроков (аудиопетель).
        """
        if pcm is None or len(pcm) == 0:
            return False
        data = np.asarray(pcm, dtype=np.float32)
        if data.ndim > 1:
            data = data.mean(axis=1)
        data = self._resample(data, sr, self.sr)
        if data is None:
            return False
        peak = float(np.abs(data).max()) if len(data) else 0.0
        if peak > 1.0:
            data = data / peak
        mon = self._resample(data, self.sr, self._mon_sr) \
            if self._mon_sr else data
        with self._lock:
            if self._closing:
                return False
            if mon is not None:
                self._push_monitor(mon, request_id)
        return True

    def _push_monitor(self, mon: np.ndarray,
                      request_id: str = "", op_id: str = "") -> None:
        """Положить пачку в шину наушников (вызывать под self._lock).

        Кладём только если поток наушников реально открыт: иначе очередь
        росла бы до лимита и звук «уходил в никуда», а UI показывал, что
        мониторинг включён.
        """
        if self.monitor_device is None:
            return
        if self._closing:
            return
        if self._mon is None and self._mon_tried:
            self.monitor_dropped += 1
            return
        mon = np.asarray(mon, dtype=np.float32)
        limit = int((self._mon_sr or self.sr) * STREAM_MAX_SEC)
        monitor = self.metrics.ledger("monitor_out", self._mon_sr or self.sr)
        while self._mon_q and (self._mon_len + len(mon) > limit
                               or len(self._mon_q) >= STREAM_MAX_ITEMS):
            lost = self._mon_q.popleft()
            self._mon_len -= len(lost)
            monitor.note_drop(len(lost))
        self._mon_q.append(mon)
        self._mon_len += len(mon)
        monitor.note_push(request_id or "unattributed", len(mon),
                          op_id=op_id)

    @property
    def stream_dropped_sec(self) -> float:
        """Сколько секунд перевода потеряно из-за переполнения очереди."""
        return self.stream_dropped_samples / max(1, self.sr)

    @staticmethod
    def _resample(data: np.ndarray, src: int, dst: int) -> np.ndarray | None:
        """Линейный ресемплинг (scipy в EXE нет)."""
        if data is None or len(data) == 0:
            return None
        if not src or not dst or int(src) == int(dst):
            return np.asarray(data, dtype=np.float32)
        n_out = int(round(len(data) * float(dst) / float(src)))
        if n_out <= 0 or len(data) < 2:
            return None
        x_in = np.arange(len(data), dtype=np.float64)
        x_out = np.linspace(0, len(data) - 1, n_out)
        return np.interp(x_out, x_in, data).astype(np.float32)

    def clear_stream(self) -> None:
        """Убрать весь недозвучавший перевод (кабель и наушники).

        Нужно, когда перевод выключают: иначе уже отправленные чанки
        продолжают играть ПАРАЛЛЕЛЬНО с живым русским голосом.
        """
        with self._lock:
            self.metrics.cancel("clear_stream")
            self._stream_q.clear()
            self._stream_len = 0
            self._mon_q.clear()
            self._mon_len = 0

    def stream_pending(self) -> bool:
        """Есть ли ещё аудио перевода в очереди воспроизведения?

        Нужно, чтобы понять, когда перевод дозвучал и пора вернуть русский
        голос (в мосте, а не в локальном плеере).
        """
        with self._lock:
            return bool(self._stream_q)

    def ensure_alive(self) -> str:
        """Переоткрыть выход, если поток умер (WASAPI/MME иногда отваливается).

        Возвращает текст для лога: пустая строка — всё в порядке.
        """
        if not self.running or self._out is None:
            return ""
        # Наушники могли отвалиться или не открыться при старте — пробуем
        # снова, но не чаще раза в 3 с, чтобы не грузить PortAudio.
        if self.monitor_device is not None and self._mon is None:
            now = time.monotonic()
            if now - self._mon_retry_at >= 3.0:
                self._mon_retry_at = now
                self._open_monitor()
                if self._mon is not None:
                    return (f"наушники открылись: "
                            f"{self.monitor_device_name or self.monitor_device}")
        try:
            if self._out.active:
                return ""
        except Exception:
            pass
        import sounddevice as sd
        try:
            try:
                self._out.stop()
                self._out.close()
            except Exception:
                pass
            kwargs = {"device": self.render_device} if self.render_device is not None else {}
            fresh = sd.OutputStream(samplerate=self.sr, channels=1,
                                    dtype="float32", blocksize=BLOCK,
                                    callback=self._out_callback, **kwargs)
            fresh.start()
        except Exception as exc:  # noqa: BLE001
            return f"выход не переоткрылся: {type(exc).__name__}: {exc}"
        with self._lock:
            closing = self._closing or not self.running
            if not closing:
                self._out = fresh
        if closing:
            # stop() прошёл, пока поток открывался: не оставляем работающий
            # поток после закрытия моста. stop()/close() - ВНЕ замка (R-04):
            # колбэк свежего потока берёт тот же _lock.
            try:
                fresh.stop()
            except Exception:
                pass
            try:
                fresh.close()
            except Exception:
                pass
            return "выход закрыт"
        return "выход переоткрыт после сбоя"

    def metrics_snapshot(self) -> dict:
        """Снимок диагностики воспроизведения (вызывать из GUI-потока)."""
        return self.metrics.snapshot()

    def status(self) -> dict:
        cable = self.metrics.ledger("cable_out")
        monitor = self.metrics.ledger("monitor_out")
        return {"running": self.running, "mic_peak": self.mic_peak,
                "out_peak": self.peak_out, "sr": self.sr,
                "played_frames": int(getattr(self, "played_frames", 0)),
                "playback_underruns": cable.underruns,
                "playback_callbacks": cable.callbacks,
                "playback_starved_frames": cable.starved_frames,
                "monitor_underruns": monitor.underruns,
                "monitor": self.monitor_device,
                "monitor_name": self.monitor_device_name,
                "monitor_sr": self._mon_sr,
                "monitor_ok": self._mon is not None,
                "monitor_dropped": self.monitor_dropped,
                "monitor_error": self.monitor_error}
