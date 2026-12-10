"""Playback controller built on QtMultimedia.

One QMediaPlayer and one QAudioOutput are used for both variants, so variant A
and variant B can never play at the same time and always go through the same
Windows output device. WAV files are played directly - no re-encoding, no
copying, no modification of the originals.

The controller never exposes file names or paths to the UI: it only reports a
variant ("A"/"B"), a state and a position.
"""

from __future__ import annotations

from PySide6.QtCore import QObject, QUrl, Signal
from PySide6.QtMultimedia import QAudioDevice, QAudioOutput, QMediaDevices, QMediaPlayer

STATE_IDLE = "idle"
STATE_LOADING = "loading"
STATE_PLAYING = "playing"
STATE_PAUSED = "paused"
STATE_STOPPED = "stopped"
STATE_ENDED = "ended"
STATE_ERROR = "error"

ERROR_TEXT_RU = (
    "Не удалось воспроизвести аудиофайл. Проверьте, что пакет записей "
    "доступен, и попробуйте снова."
)


class AudioController(QObject):
    state_changed = Signal(str)
    position_changed = Signal(int, int)  # ms, duration ms
    variant_changed = Signal(object)  # "A" | "B" | None
    error_message = Signal(str)

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self._player = QMediaPlayer(self)
        self._output = QAudioOutput(self)
        self._player.setAudioOutput(self._output)
        self._variant: str | None = None
        self._path: str | None = None
        self._state = STATE_IDLE
        self._at_end = False

        self._player.playbackStateChanged.connect(self._on_playback_state)
        self._player.positionChanged.connect(self._on_position)
        self._player.durationChanged.connect(self._on_duration)
        self._player.mediaStatusChanged.connect(self._on_media_status)
        self._player.errorOccurred.connect(self._on_error)

    # ------------------------------------------------------------------ state
    @property
    def variant(self) -> str | None:
        return self._variant

    @property
    def state(self) -> str:
        return self._state

    @property
    def path(self) -> str | None:
        """Absolute WAV path of the loaded variant - for internal use only."""
        return self._path

    def _set_state(self, state: str) -> None:
        if state != self._state:
            self._state = state
            self.state_changed.emit(state)

    def _duration(self) -> int:
        return int(self._player.duration())

    def _position(self) -> int:
        return int(self._player.position())

    # --------------------------------------------------------------- controls
    def play_variant(self, variant: str, path: str) -> None:
        """Play A or B. Any other variant is stopped first (single player)."""
        if variant not in ("A", "B"):
            raise ValueError("variant must be A or B")
        same_source = self._variant == variant and self._path == path
        if same_source and self._state == STATE_PAUSED:
            self._player.play()
            return
        if same_source and self._state == STATE_PLAYING:
            return
        if same_source and self._at_end:
            self._at_end = False
            self._player.setPosition(0)
            self._player.play()
            return
        if not same_source:
            self._player.stop()
            self._variant = variant
            self._path = path
            self._at_end = False
            self.variant_changed.emit(variant)
            self._player.setSource(QUrl.fromLocalFile(path))
        self._player.play()

    def pause(self) -> None:
        if self._player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self._player.pause()

    def resume(self) -> None:
        if self._player.playbackState() == QMediaPlayer.PlaybackState.PausedState:
            self._player.play()

    def stop(self) -> None:
        self._player.stop()
        self._at_end = False
        self._set_state(STATE_STOPPED)
        self.position_changed.emit(0, self._duration())

    def replay(self) -> None:
        if self._path is None:
            self.error_message.emit("Сначала выберите вариант A или B.")
            return
        self._at_end = False
        self._player.setPosition(0)
        self._player.play()

    def seek(self, position_ms: int) -> None:
        if self._path is None:
            return
        duration = self._duration()
        position = max(0, min(int(position_ms), duration if duration > 0 else 0))
        self._player.setPosition(position)

    def set_volume(self, percent: int) -> None:
        self._output.setVolume(max(0, min(int(percent), 100)) / 100.0)

    def volume(self) -> int:
        return int(round(self._output.volume() * 100))

    # ------------------------------------------------------------------ audio
    def output_devices(self) -> list[QAudioDevice]:
        return list(QMediaDevices.audioOutputs())

    def current_device(self) -> QAudioDevice:
        return self._output.device()

    def set_output_device(self, device: QAudioDevice) -> None:
        self._output.setDevice(device)

    def shutdown(self) -> None:
        self._player.stop()
        self._player.setSource(QUrl())

    def clear(self) -> None:
        """Forget the loaded variant (used when the pair changes)."""
        self._player.stop()
        self._player.setSource(QUrl())
        self._variant = None
        self._path = None
        self._at_end = False
        self._set_state(STATE_IDLE)
        self.variant_changed.emit(None)
        self.position_changed.emit(0, 0)

    # ----------------------------------------------------------------- slots
    def _on_playback_state(self, state: QMediaPlayer.PlaybackState) -> None:
        if state == QMediaPlayer.PlaybackState.PlayingState:
            self._set_state(STATE_PLAYING)
        elif state == QMediaPlayer.PlaybackState.PausedState:
            self._set_state(STATE_PAUSED)
        elif state == QMediaPlayer.PlaybackState.StoppedState and not self._at_end:
            if self._state not in (STATE_IDLE, STATE_ERROR):
                self._set_state(STATE_STOPPED)

    def _on_position(self, position: int) -> None:
        self.position_changed.emit(int(position), self._duration())

    def _on_duration(self, duration: int) -> None:
        self.position_changed.emit(self._position(), int(duration))

    def _on_media_status(self, status: QMediaPlayer.MediaStatus) -> None:
        if status == QMediaPlayer.MediaStatus.EndOfMedia:
            self._at_end = True
            self._set_state(STATE_ENDED)
            self.position_changed.emit(self._duration(), self._duration())
        elif status == QMediaPlayer.MediaStatus.LoadingMedia:
            self._set_state(STATE_LOADING)

    def _on_error(self, error: QMediaPlayer.Error, error_string: str) -> None:
        # Never forward the backend string: it can contain the file path.
        self._at_end = False
        self._set_state(STATE_ERROR)
        self.error_message.emit(ERROR_TEXT_RU)
