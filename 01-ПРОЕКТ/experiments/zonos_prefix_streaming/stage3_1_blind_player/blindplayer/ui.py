"""PySide6 user interface of the blind listening player (Russian, simple).

Blind rules for the UI: before the explicit reveal it shows only "Вариант A" /
"Вариант B", the pair number, the phrase text and a progress counter. It never
shows WAV names, paths, pack ids, slots X/Y, "Prefix" or "Baseline".
"""

from __future__ import annotations

import os
from dataclasses import dataclass

from PySide6.QtCore import QTimer, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QFont
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QSlider,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from . import UTILITY_NAME, UTILITY_TITLE_RU, UTILITY_VERSION
from .pack import (
    DEFAULT_KEY,
    DEFAULT_MANIFEST,
    DEFAULT_PACK_DIR,
    DEFAULT_RESULTS_DIR,
    Pack,
    PackError,
    load_pack,
)
from .player import AudioController
from .session import (
    BLIND_CSV,
    BLIND_JSON,
    CRITERIA,
    CRITERIA_LABELS_RU,
    DECODED_CSV,
    DECODED_JSON,
    REPORT_MD,
    Session,
    SessionError,
    SessionLockedError,
    start_new_session,
)


@dataclass
class PlayerOptions:
    pack_dir: str = DEFAULT_PACK_DIR
    manifest: str | None = DEFAULT_MANIFEST
    key: str | None = DEFAULT_KEY
    results_dir: str = DEFAULT_RESULTS_DIR
    expected_manifest_sha256: str | None = None
    seed: int | None = None  # tests only


def _title_label(text: str) -> QLabel:
    label = QLabel(text)
    font = QFont()
    font.setPointSize(16)
    font.setBold(True)
    label.setFont(font)
    label.setWordWrap(True)
    return label


def _hint_label(text: str) -> QLabel:
    label = QLabel(text)
    label.setWordWrap(True)
    label.setStyleSheet("color: #666;")
    return label


def _h_separator() -> QFrame:
    line = QFrame()
    line.setFrameShape(QFrame.Shape.HLine)
    line.setFrameShadow(QFrame.Shadow.Sunken)
    return line


class StartPage(QWidget):
    start_requested = Signal()
    continue_requested = Signal()
    choose_folder_requested = Signal()
    open_results_requested = Signal()
    new_session_requested = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._status = _hint_label("")
        self._details = _hint_label("")
        self._start = QPushButton("Начать тестирование")
        self._start.setMinimumHeight(40)
        self._continue = QPushButton("Продолжить тестирование")
        self._continue.setMinimumHeight(40)
        self._choose = QPushButton("Выбрать папку пакета записей…")
        self._open_results = QPushButton("Открыть папку с результатами")
        self._new_session = QPushButton("Начать новое тестирование")
        self._start.clicked.connect(self.start_requested)
        self._continue.clicked.connect(self.continue_requested)
        self._choose.clicked.connect(self.choose_folder_requested)
        self._open_results.clicked.connect(self.open_results_requested)
        self._new_session.clicked.connect(self.new_session_requested)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(12)
        layout.addWidget(_title_label("Слепое прослушивание Auraloom"))
        layout.addWidget(
            _hint_label(
                "Сравнение двух вариантов озвучки. Вы услышите пары записей с "
                "одинаковым текстом. Оценивайте каждый вариант отдельно, затем "
                "выберите общий итог. Названия вариантов скрыты до завершения."
            )
        )
        layout.addWidget(_h_separator())
        layout.addWidget(self._status)
        layout.addWidget(self._details)
        layout.addWidget(self._start)
        layout.addWidget(self._continue)
        layout.addWidget(self._open_results)
        layout.addWidget(self._new_session)
        layout.addWidget(self._choose)
        layout.addStretch(1)
        layout.addWidget(
            _hint_label(
                "Рекомендуется наушники и неизменная громкость между парами. "
                "Каждую запись можно прослушать несколько раз."
            )
        )
        self.set_state("idle")

    def set_state(
        self,
        state: str,
        status: str = "",
        details: str = "",
        progress_text: str = "",
    ) -> None:
        self._status.setText(status)
        self._details.setText(details)
        self._start.setVisible(state == "ready")
        self._continue.setVisible(state == "resume")
        self._open_results.setVisible(state in ("completed", "revealed"))
        self._new_session.setVisible(state in ("completed", "revealed"))
        self._choose.setVisible(state in ("error", "ready", "resume"))
        if state == "error":
            self._status.setStyleSheet("color: #b00020; font-weight: 600;")
        elif state in ("completed", "revealed"):
            self._status.setStyleSheet("color: #1b5e20; font-weight: 600;")
        else:
            self._status.setStyleSheet("color: #1b5e20; font-weight: 600;")
        if progress_text:
            self._details.setText(progress_text)


class ListenPage(QWidget):
    all_pairs_done = Signal()

    def __init__(self, pack: Pack, session: Session, audio: AudioController,
                 parent: QWidget | None = None):
        super().__init__(parent)
        self.pack = pack
        self.session = session
        self.audio = audio
        self._pairs_count = len(pack.pairs)
        self._pair_id: str | None = None
        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(400)
        self._save_timer.timeout.connect(self._flush_save)
        self._saved_timer = QTimer(self)
        self._saved_timer.setSingleShot(True)
        self._saved_timer.setInterval(1500)
        self._saved_timer.timeout.connect(lambda: self._saved_label.setText(""))

        self._build()
        self._connect_audio()
        self._volume_from_session()

    # ----------------------------------------------------------------- build
    def _build(self) -> None:
        self._test_title = _title_label("Тест: сравнение двух вариантов озвучки")
        self._phrase = _hint_label("")
        self._pair_label = QLabel(f"Пара 1 из {self._pairs_count}")
        self._pair_label.setStyleSheet("font-weight: 600;")
        self._progress = QProgressBar()
        self._progress.setRange(0, self._pairs_count)
        self._progress.setTextVisible(True)
        self._progress.setFormat("%v из %m пар завершено")
        self._progress.setMinimumWidth(260)
        progress_row = QHBoxLayout()
        progress_row.addWidget(self._pair_label)
        progress_row.addWidget(self._progress, 1)

        self._variant_frames: dict[str, QFrame] = {}
        self._variant_buttons: dict[str, dict[str, QPushButton]] = {}
        variants_row = QHBoxLayout()
        for variant in ("A", "B"):
            frame = QFrame()
            frame.setFrameShape(QFrame.Shape.StyledPanel)
            frame.setObjectName(f"variant{variant}")
            box = QVBoxLayout(frame)
            label = QLabel(f"Вариант {variant}")
            label.setStyleSheet("font-size: 14pt; font-weight: 700;")
            box.addWidget(label)
            buttons = {}
            row = QHBoxLayout()
            for key, text in (("play", "Слушать"), ("pause", "Пауза"), ("replay", "Повторить")):
                button = QPushButton(text)
                button.setMinimumHeight(36)
                row.addWidget(button)
                buttons[key] = button
            box.addLayout(row)
            self._variant_frames[variant] = frame
            self._variant_buttons[variant] = buttons
            variants_row.addWidget(frame)
        self._variant_buttons["A"]["play"].clicked.connect(lambda: self._play("A"))
        self._variant_buttons["B"]["play"].clicked.connect(lambda: self._play("B"))
        for variant in ("A", "B"):
            self._variant_buttons[variant]["pause"].clicked.connect(self.audio.pause)
            self._variant_buttons[variant]["replay"].clicked.connect(self._replay)

        self._now_playing = QLabel("Сейчас ничего не воспроизводится")
        self._now_playing.setStyleSheet("color: #444;")

        self._stop = QPushButton("Стоп")
        self._position = QSlider(Qt.Orientation.Horizontal)
        self._position.setRange(0, 0)
        self._time = QLabel("0:00 / 0:00")
        self._time.setMinimumWidth(90)
        self._volume = QSlider(Qt.Orientation.Horizontal)
        self._volume.setRange(0, 100)
        self._volume.setFixedWidth(140)
        self._volume_value = QLabel("80%")
        self._volume_value.setMinimumWidth(38)
        transport = QHBoxLayout()
        transport.addWidget(self._stop)
        transport.addWidget(self._position, 1)
        transport.addWidget(self._time)
        transport.addSpacing(12)
        transport.addWidget(QLabel("Громкость"))
        transport.addWidget(self._volume)
        transport.addWidget(self._volume_value)
        self._stop.clicked.connect(self.audio.stop)
        self._volume.valueChanged.connect(self._on_volume)
        self._position.sliderMoved.connect(self._on_position_preview)
        self._position.sliderReleased.connect(self._on_seek)

        self._error = QLabel("")
        self._error.setWordWrap(True)
        self._error.setStyleSheet("color: #b00020;")
        self._error.setVisible(False)

        # --- scores -------------------------------------------------------
        self._score_boxes: dict[str, dict[str, QComboBox]] = {"A": {}, "B": {}}
        scores = QGroupBox("Оценки вариантов (необязательно; 1 - плохо, 5 - отлично)")
        grid = QGridLayout(scores)
        grid.addWidget(QLabel("Критерий"), 0, 0)
        grid.addWidget(QLabel("Вариант A"), 0, 1)
        grid.addWidget(QLabel("Вариант B"), 0, 2)
        for row, criterion in enumerate(CRITERIA, 1):
            grid.addWidget(QLabel(CRITERIA_LABELS_RU[criterion]), row, 0)
            for column, variant in ((1, "A"), (2, "B")):
                combo = QComboBox()
                combo.addItem("не оценивать", None)
                for value in range(1, 6):
                    combo.addItem(str(value), value)
                combo.currentIndexChanged.connect(
                    lambda _index, v=variant, c=criterion, box=combo: self._on_score(v, c, box)
                )
                self._score_boxes[variant][criterion] = combo
                grid.addWidget(combo, row, column)
        grid.setColumnStretch(0, 1)

        self._overall = QGroupBox("Общий итог (обязательно, чтобы завершить пару)")
        overall_layout = QVBoxLayout(self._overall)
        self._winner_group = QButtonGroup(self)
        self._winner_buttons: dict[str, QRadioButton] = {}
        for value, text in (
            ("A", "Вариант A лучше"),
            ("B", "Вариант B лучше"),
            ("tie", "Примерно одинаково"),
            ("cannot", "Не могу оценить (записи не сравнимы)"),
            ("both_unacceptable", "Оба варианта неприемлемы"),
        ):
            button = QRadioButton(text)
            self._winner_group.addButton(button)
            self._winner_buttons[value] = button
            overall_layout.addWidget(button)
            button.toggled.connect(
                lambda checked, v=value: self._on_winner(v) if checked else None
            )

        self._validity = QGroupBox("Действительность пары")
        validity_layout = QVBoxLayout(self._validity)
        self._pair_invalid = QCheckBox(
            "Фразы различаются / пара недействительна (сравнивать нельзя)"
        )
        self._pair_invalid.toggled.connect(self._on_pair_invalid)
        validity_layout.addWidget(self._pair_invalid)
        validity_layout.addWidget(
            _hint_label(
                "Отметьте, если в паре разные фразы или записи нельзя сравнивать. "
                "Пара останется в результатах с пометкой «недействительна»."
            )
        )

        self._confidence = QComboBox()
        self._confidence.addItem("не указывать", None)
        self._confidence.addItem("низкая", "low")
        self._confidence.addItem("средняя", "medium")
        self._confidence.addItem("высокая", "high")
        self._confidence.currentIndexChanged.connect(self._on_confidence)
        confidence_row = QHBoxLayout()
        confidence_row.addWidget(QLabel("Уверенность в выборе:"))
        confidence_row.addWidget(self._confidence, 1)

        self._comment = QPlainTextEdit()
        self._comment.setPlaceholderText("Комментарий (необязательно)")
        self._comment.setFixedHeight(70)
        self._comment.textChanged.connect(self._on_comment)

        self._prev = QPushButton("← Предыдущая пара")
        self._next = QPushButton("Следующая пара →")
        self._next.setMinimumHeight(38)
        self._next_hint = QLabel("")
        self._next_hint.setStyleSheet("color: #8a6d00;")
        self._prev.clicked.connect(self._on_prev)
        self._next.clicked.connect(self._on_next)
        nav = QHBoxLayout()
        nav.addWidget(self._prev)
        nav.addWidget(self._next_hint, 1)
        nav.addWidget(self._next)

        self._saved_label = QLabel("")
        self._saved_label.setStyleSheet("color: #1b5e20;")

        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(10)
        layout.addWidget(self._test_title)
        layout.addWidget(self._phrase)
        layout.addLayout(progress_row)
        layout.addLayout(variants_row)
        layout.addWidget(self._now_playing)
        layout.addLayout(transport)
        layout.addWidget(self._error)
        layout.addWidget(scores)
        layout.addWidget(self._overall)
        layout.addWidget(self._validity)
        layout.addLayout(confidence_row)
        layout.addWidget(QLabel("Комментарий:"))
        layout.addWidget(self._comment)
        layout.addWidget(self._saved_label)
        layout.addLayout(nav)
        layout.addStretch(1)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(content)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)

    # --------------------------------------------------------------- pairing
    def load_index(self, index: int) -> None:
        self.audio.clear()
        self.session.set_current_index(index)
        self._refresh()

    def _refresh(self) -> None:
        index = self.session.current_index()
        self._pair_id = self.session.current_pair_id()
        mapping = self.session.pair_entry(self._pair_id)
        pack_pair = self.pack.pair_by_id(int(mapping["pack_pair"]))
        entry = self.session.pair_scores(self._pair_id)

        self._pair_label.setText(f"Пара {index + 1} из {self._pairs_count}")
        self._progress.setValue(self.session.completed_pairs())
        self._phrase.setText(f"Фраза: {pack_pair.text}")
        self._prev.setEnabled(index > 0)
        last = index == self._pairs_count - 1
        if last and self.session.all_pairs_completed():
            self._next.setText("Завершить прослушивание →")
        else:
            self._next.setText("Следующая пара →")

        for variant in ("A", "B"):
            for criterion in CRITERIA:
                combo = self._score_boxes[variant][criterion]
                combo.blockSignals(True)
                value = entry[variant].get(criterion)
                combo.setCurrentIndex(max(0, combo.findData(value)))
                combo.blockSignals(False)

        winner = entry.get("winner")
        # QRadioButton in an exclusive group cannot be unchecked directly.
        self._winner_group.setExclusive(False)
        for value, button in self._winner_buttons.items():
            button.blockSignals(True)
            button.setChecked(value == winner)
            button.blockSignals(False)
        self._winner_group.setExclusive(True)

        self._pair_invalid.blockSignals(True)
        self._pair_invalid.setChecked(not entry.get("pair_valid", True))
        self._pair_invalid.blockSignals(False)

        self._confidence.blockSignals(True)
        self._confidence.setCurrentIndex(max(0, self._confidence.findData(entry.get("confidence"))))
        self._confidence.blockSignals(False)
        self._comment.blockSignals(True)
        self._comment.setPlainText(entry.get("comment") or "")
        self._comment.blockSignals(False)

        self._update_nav()
        self._update_now_playing()
        self._position.setRange(0, 0)
        self._time.setText("0:00 / 0:00")
        self._hide_error()

    def _update_nav(self) -> None:
        entry = self.session.pair_scores(self._pair_id)
        ready = entry.get("winner") is not None
        self._next.setEnabled(ready)
        self._next_hint.setText(
            "" if ready else "Выберите общий итог, чтобы перейти к следующей паре."
        )
        self._progress.setValue(self.session.completed_pairs())

    def _flush_pending(self) -> None:
        if self._save_timer.isActive():
            self._save_now()

    def _on_prev(self) -> None:
        self._flush_pending()
        index = self.session.current_index()
        if index > 0:
            self.load_index(index - 1)

    def _on_next(self) -> None:
        self._flush_pending()
        if self.session.pair_scores(self._pair_id).get("winner") is None:
            return
        index = self.session.current_index()
        if index < self._pairs_count - 1:
            self.load_index(index + 1)
        elif self.session.all_pairs_completed():
            self.audio.clear()
            self.all_pairs_done.emit()
        else:
            # Restored session with a gap: go to the first unfinished pair.
            for candidate in range(self._pairs_count):
                pair_id = self.session.pair_ids_in_order()[candidate]
                if self.session.pair_scores(pair_id).get("winner") is None:
                    self.load_index(candidate)
                    break

    # ---------------------------------------------------------------- scoring
    def _on_score(self, variant: str, criterion: str, combo: QComboBox) -> None:
        self.session.set_score(self._pair_id, variant, criterion, combo.currentData())
        self._save_now()

    def _on_winner(self, value: str) -> None:
        self.session.set_winner(self._pair_id, value)
        self._update_nav()
        self._save_now()

    def _on_confidence(self) -> None:
        self.session.set_confidence(self._pair_id, self._confidence.currentData())
        self._save_now()

    def _on_pair_invalid(self, checked: bool) -> None:
        self.session.set_pair_valid(self._pair_id, not checked, "phrases_differ")
        self._save_now()

    def _on_comment(self) -> None:
        self.session.set_comment(self._pair_id, self._comment.toPlainText())
        self._save_soon()

    def _on_volume(self, value: int) -> None:
        self.audio.set_volume(value)
        self._volume_value.setText(f"{value}%")
        self.session.set_volume(value)
        self._save_soon()

    def _volume_from_session(self) -> None:
        value = self.session.volume()
        self._volume.blockSignals(True)
        self._volume.setValue(value)
        self._volume.blockSignals(False)
        self._volume_value.setText(f"{value}%")
        self.audio.set_volume(value)

    # ----------------------------------------------------------------- saving
    def _save_soon(self) -> None:
        self._save_timer.start()

    def _save_now(self) -> None:
        self._save_timer.stop()
        self._flush_save()

    def _flush_save(self) -> None:
        try:
            self.session.save()
        except SessionError as exc:
            self._show_error(exc.user_message)
            return
        self._saved_label.setText("Сохранено")
        self._saved_timer.start()

    # ---------------------------------------------------------------- playback
    def _connect_audio(self) -> None:
        self.audio.state_changed.connect(lambda _state: self._update_now_playing())
        self.audio.variant_changed.connect(lambda _variant: self._update_now_playing())
        self.audio.position_changed.connect(self._on_audio_position)
        self.audio.error_message.connect(self._show_error)

    def _play(self, variant: str) -> None:
        mapping = self.session.pair_entry(self._pair_id)
        file_id = mapping["file_A"] if variant == "A" else mapping["file_B"]
        self._hide_error()
        self.audio.play_variant(variant, self.pack.file_path(file_id))

    def _replay(self) -> None:
        self._hide_error()
        self.audio.replay()

    def _on_audio_position(self, position: int, duration: int) -> None:
        if not self._position.isSliderDown():
            self._position.blockSignals(True)
            self._position.setRange(0, max(0, duration))
            self._position.setValue(max(0, min(position, duration)))
            self._position.blockSignals(False)
        self._time.setText(f"{_fmt_ms(position)} / {_fmt_ms(duration)}")

    def _on_position_preview(self, value: int) -> None:
        self._time.setText(f"{_fmt_ms(value)} / {_fmt_ms(self._position.maximum())}")

    def _on_seek(self) -> None:
        self.audio.seek(self._position.value())

    def _update_now_playing(self) -> None:
        variant = self.audio.variant
        state = self.audio.state
        if variant is None:
            text = "Сейчас ничего не воспроизводится"
        elif state == "playing":
            text = f"Сейчас играет: Вариант {variant}"
        elif state == "paused":
            text = f"Пауза: Вариант {variant}"
        elif state == "ended":
            text = f"Прослушано до конца: Вариант {variant}"
        elif state == "error":
            text = f"Ошибка воспроизведения: Вариант {variant}"
        else:
            text = f"Загружено: Вариант {variant}"
        self._now_playing.setText(text)
        playing = state in ("playing", "paused")
        for name, buttons in self._variant_buttons.items():
            active = variant == name
            buttons["pause"].setEnabled(active and playing)
            buttons["replay"].setEnabled(active and state not in ("idle", "loading"))
            buttons["play"].setText(
                "Продолжить" if active and state == "paused" else "Слушать"
            )
            frame = self._variant_frames[name]
            frame.setStyleSheet(
                "QFrame#variant%s { border: 2px solid #1b5e20; border-radius: 6px; }"
                % name
                if active
                else ""
            )

    def _show_error(self, message: str) -> None:
        self._error.setText(message)
        self._error.setVisible(True)

    def _hide_error(self) -> None:
        self._error.setVisible(False)


def _fmt_ms(ms: int) -> str:
    seconds = max(0, int(ms)) // 1000
    return f"{seconds // 60}:{seconds % 60:02d}"


class RevealDialog(QDialog):
    """Explicit two-step confirmation before the key is shown."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle("Показать ключ")
        self._checkbox = QCheckBox(
            "Я понимаю, что после показа ключа тестирование перестанет быть слепым."
        )
        buttons = QDialogButtonBox()
        self._show_button = buttons.addButton(
            "Показать ключ", QDialogButtonBox.ButtonRole.AcceptRole
        )
        self._show_button.setEnabled(False)
        buttons.addButton("Отмена", QDialogButtonBox.ButtonRole.RejectRole)
        self._checkbox.toggled.connect(self._show_button.setEnabled)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(
            _hint_label(
                "Ключ сопоставит варианты A/B с исходными системами и "
                "сформирует расшифровку оценок. До подтверждения ключ не "
                "показывается, а decoded_results.csv / decoded_results.json "
                "не создаются."
            )
        )
        layout.addWidget(self._checkbox)
        layout.addWidget(buttons)


class FinishPage(QWidget):
    save_requested = Signal()
    reveal_requested = Signal()
    open_results_requested = Signal()
    new_session_requested = Signal()
    close_requested = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._pairs_count = 0
        self._title = _title_label(
            "Все пары прослушаны. Вы готовы завершить слепое тестирование?"
        )
        self._summary = _hint_label("")
        self._status = QLabel("")
        self._status.setWordWrap(True)
        self._save = QPushButton("Завершить и сохранить слепые результаты")
        self._save.setMinimumHeight(40)
        self._reveal = QPushButton("Завершить и показать ключ")
        self._reveal.setMinimumHeight(40)
        self._open = QPushButton("Открыть папку с результатами")
        self._new = QPushButton("Начать новое тестирование")
        self._close = QPushButton("Закрыть")
        self._table = QPlainTextEdit()
        self._table.setReadOnly(True)
        self._table.setFont(QFont("Consolas", 10))
        self._table.setVisible(False)
        self._save.clicked.connect(self.save_requested)
        self._reveal.clicked.connect(self.reveal_requested)
        self._open.clicked.connect(self.open_results_requested)
        self._new.clicked.connect(self.new_session_requested)
        self._close.clicked.connect(self.close_requested)
        buttons = QHBoxLayout()
        buttons.addWidget(self._save)
        buttons.addWidget(self._reveal)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(12)
        layout.addWidget(self._title)
        layout.addWidget(self._summary)
        layout.addWidget(self._status)
        layout.addLayout(buttons)
        layout.addWidget(self._table, 1)
        bottom = QHBoxLayout()
        bottom.addWidget(self._open)
        bottom.addWidget(self._new)
        bottom.addStretch(1)
        bottom.addWidget(self._close)
        layout.addLayout(bottom)

    def set_pairs_count(self, count: int) -> None:
        self._pairs_count = int(count)
        self._title.setText(
            f"Все {self._pairs_count} пар прослушаны. "
            "Вы готовы завершить слепое тестирование?"
        )

    def set_summary(self, summary: str) -> None:
        self._summary.setText(summary)

    def set_saved(self) -> None:
        self._save.setEnabled(False)
        self._save.setText("Слепые результаты сохранены")
        self._status.setText(
            f"Слепые результаты сохранены в {BLIND_CSV} и {BLIND_JSON}. "
            "Ключ пока не показан."
        )
        self._reveal.setText("Показать ключ и сформировать расшифровку")
        self._reveal.setEnabled(True)

    def set_revealed(self, text: str) -> None:
        self._save.setEnabled(False)
        self._save.setVisible(False)
        self._reveal.setEnabled(False)
        self._reveal.setVisible(False)
        self._title.setText("Слепое тестирование завершено")
        self._status.setText(
            f"Ключ показан. Расшифровка сохранена в {DECODED_CSV} и "
            f"{DECODED_JSON}, отчёт - в {REPORT_MD}."
        )
        self._table.setPlainText(text)
        self._table.setVisible(True)


class MainWindow(QMainWindow):
    def __init__(self, options: PlayerOptions | None = None):
        super().__init__()
        self.options = options or PlayerOptions()
        self.pack: Pack | None = None
        self.session: Session | None = None
        self._recovered = False
        self.audio = AudioController(self)
        self.setWindowTitle(UTILITY_TITLE_RU)
        self.resize(1100, 860)
        self.setMinimumSize(900, 640)

        self.start_page = StartPage()
        self.finish_page = FinishPage()
        self.listen_page: ListenPage | None = None
        self.stack = QStackedWidget()
        self.stack.addWidget(self.start_page)
        self.stack.addWidget(self.finish_page)
        self.setCentralWidget(self.stack)

        self.start_page.start_requested.connect(self.begin_session)
        self.start_page.continue_requested.connect(self.continue_session)
        self.start_page.choose_folder_requested.connect(self.choose_pack_folder)
        self.start_page.open_results_requested.connect(self.open_results_folder)
        self.start_page.new_session_requested.connect(self.start_new_session)
        self.finish_page.save_requested.connect(self.finish_and_save)
        self.finish_page.reveal_requested.connect(self.finish_and_reveal)
        self.finish_page.open_results_requested.connect(self.open_results_folder)
        self.finish_page.new_session_requested.connect(self.start_new_session)
        self.finish_page.close_requested.connect(self.close)

        self._inspect()

    # ------------------------------------------------------------- discovery
    def _inspect(self) -> None:
        """Validate the pack and look for an existing session (read-only)."""
        self.start_page.set_state("idle", "Проверка пакета записей…")
        QApplication.processEvents()
        try:
            self.pack = load_pack(
                self.options.pack_dir,
                self.options.manifest,
                self.options.key,
                self.options.expected_manifest_sha256,
            )
        except PackError as exc:
            self.pack = None
            self.session = None
            self.start_page.set_state(
                "error",
                "Пакет записей не прошёл проверку.",
                exc.user_message + (f"\n{exc.detail}" if exc.detail else ""),
            )
            return
        try:
            self.session = Session.load(self.pack, self.options.results_dir)
        except SessionError as exc:
            self.session = None
            self.start_page.set_state(
                "error",
                "Не удалось восстановить сохранённое тестирование.",
                exc.user_message + (f"\n{exc.detail}" if exc.detail else ""),
            )
            return
        total = len(self.pack.pairs)
        status = (
            f"Пакет проверен: {total} пар, {total * 2} записи. "
            "Манифест и ключ совпадают. Ключ скрыт."
        )
        if self.session is None:
            self.start_page.set_state("ready", status)
            return
        session = self.session
        if session.status == "revealed":
            self.start_page.set_state(
                "revealed",
                "Тестирование завершено, ключ показан.",
                f"Результаты: {DECODED_CSV} / {DECODED_JSON}, отчёт: {REPORT_MD}.",
            )
        elif session.status == "completed" or session.all_pairs_completed():
            self.start_page.set_state(
                "completed",
                f"Все {total} пар прослушаны.",
                "Можно сохранить слепые результаты или показать ключ.",
            )
        else:
            index = session.current_index() + 1
            completed = session.completed_pairs()
            self.start_page.set_state(
                "resume",
                "Найдено незавершённое тестирование.",
                f"Текущая пара: {index} из {total}, завершено пар: "
                f"{completed} из {total}.",
            )

    def choose_pack_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(
            self, "Выберите папку пакета записей", self.options.pack_dir
        )
        if not folder:
            return
        parent = os.path.dirname(os.path.abspath(folder))
        self.options.pack_dir = folder
        self.options.manifest = os.path.join(parent, "listening_pack_sha256.txt")
        self.options.key = os.path.join(parent, "listening_key.csv")
        self.options.results_dir = os.path.join(parent, "listening_results")
        self.options.expected_manifest_sha256 = None
        self._inspect()

    # ---------------------------------------------------------------- session
    def _acquire(self, session: Session) -> bool:
        try:
            session.acquire_lock()
            return True
        except SessionLockedError as exc:
            QMessageBox.warning(self, "Плеер", exc.user_message)
            return False

    def begin_session(self) -> None:
        if self.pack is None:
            return
        try:
            session = Session.create(self.pack, self.options.results_dir, self.options.seed)
        except SessionError as exc:
            QMessageBox.warning(self, "Плеер", exc.user_message)
            return
        if not self._acquire(session):
            return
        self.session = session
        self._enter_listening(0)

    def continue_session(self) -> None:
        if self.pack is None or self.session is None:
            return
        if not self._acquire(self.session):
            return
        if self.session.all_pairs_completed():
            self._enter_finish()
        else:
            self._enter_listening(self.session.current_index())

    def _enter_listening(self, index: int) -> None:
        assert self.pack is not None and self.session is not None
        page = ListenPage(self.pack, self.session, self.audio)
        page.all_pairs_done.connect(self._enter_finish)
        self.listen_page = page
        self.stack.addWidget(page)
        self.stack.setCurrentWidget(page)
        page.load_index(index)

    def _enter_finish(self) -> None:
        if self.session is None:
            return
        self.audio.clear()
        total = len(self.pack.pairs) if self.pack else 0
        completed = self.session.completed_pairs()
        ratings = self.session.provided_ratings()
        self.finish_page.set_pairs_count(total)
        self.finish_page.set_summary(
            f"Общих решений: {completed} из {total}. "
            f"Заполнено оценок: {ratings} из {total * 2 * 5}."
        )
        if self.session.status in ("completed", "revealed"):
            self.finish_page.set_saved()
        if self.session.status == "revealed":
            self.finish_page.set_revealed(self._reveal_text())
        self.stack.setCurrentWidget(self.finish_page)

    # ----------------------------------------------------------------- finish
    def finish_and_save(self) -> None:
        if self.session is None:
            return
        try:
            self.session.finish_and_save()
        except SessionError as exc:
            QMessageBox.warning(self, "Плеер", exc.user_message)
            return
        self.finish_page.set_saved()

    def finish_and_reveal(self) -> None:
        if self.session is None:
            return
        if not self.session.all_pairs_completed():
            total = len(self.pack.pairs) if self.pack else 0
            QMessageBox.warning(
                self,
                "Плеер",
                f"Показ ключа возможен только после завершения всех {total} пар.",
            )
            return
        dialog = RevealDialog(self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        try:
            result = self.session.reveal(confirmed=True)
        except SessionError as exc:
            QMessageBox.warning(self, "Плеер", exc.user_message)
            return
        self.finish_page.set_revealed(self._reveal_text(result.get("decoded")))
        QMessageBox.information(
            self,
            "Готово",
            f"Расшифровка сохранена в {DECODED_CSV} и {DECODED_JSON}, "
            f"отчёт - в {REPORT_MD}.",
        )

    def _reveal_text(self, decoded: list[dict] | None = None) -> str:
        if self.session is None:
            return ""
        if decoded is None:
            from .report import decode_rows

            decoded = decode_rows(self.pack, self.session)
        counts: dict[str, int] = {}
        invalid = 0
        lines = ["Пара | A | B | Ваш итог", "-----|---|----|--------"]
        for row in decoded:
            pref = row["user_preference"] or "-"
            counts[pref] = counts.get(pref, 0) + 1
            if row["pair_valid"] != "true":
                invalid += 1
            lines.append(
                f"{row['pair_number']:>2} | {row['mode_A_label']} | "
                f"{row['mode_B_label']} | {pref}"
            )
        preference_text = ", ".join(
            f"{label} - {count}" for label, count in counts.items()
        )
        lines += [
            "",
            f"Предпочтения: {preference_text}.",
            f"Недействительных пар: {invalid}.",
            "",
            "Помните: это субъективное предпочтение, а не объективная метрика; "
            f"{len(decoded)} пар - предварительная оценка, а не статистическое "
            "доказательство.",
        ]
        return "\n".join(lines)

    # ------------------------------------------------------------ new results
    def start_new_session(self) -> None:
        if self.pack is None:
            return
        answer = QMessageBox.question(
            self,
            "Новое тестирование",
            "Начать новое тестирование? Текущие результаты будут сохранены в "
            "архивной папке и не удалены.",
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        if self.session is not None:
            self.session.release_lock()
        try:
            session = start_new_session(self.pack, self.options.results_dir, self.options.seed)
        except SessionError as exc:
            QMessageBox.warning(self, "Плеер", exc.user_message)
            return
        if not self._acquire(session):
            return
        self.session = session
        self._enter_listening(0)

    def open_results_folder(self) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.abspath(self.options.results_dir)))

    # ------------------------------------------------------------------ close
    def closeEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        self.audio.shutdown()
        if self.session is not None:
            try:
                self.session.save()
            except SessionError:
                pass
            self.session.release_lock()
        event.accept()


def create_application(argv: list[str] | None = None) -> QApplication:
    app = QApplication(argv or [])
    app.setApplicationName(UTILITY_NAME)
    app.setApplicationVersion(UTILITY_VERSION)
    app.setOrganizationName("Auraloom research")
    font = QFont()
    font.setPointSize(10)
    app.setFont(font)
    return app
