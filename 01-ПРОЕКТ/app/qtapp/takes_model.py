"""Модель списка дублей Voice Studio.

Раньше список приходил в QML как `QVariantList`, и каждое нажатие галочки
пересобирало весь список: контроллер заново обходил `voice_samples`,
строил строки, QML пересоздавал делегаты и прыгал в начало. На 20–50
записях это заметно дёргало интерфейс.

Теперь записи обнаружены один раз (при старте, после записи, удаления или
явного обновления), а отметка меняет только роль `selected` у одной
строки (`dataChanged`). Сворачивание даты меняет роль `visible` у строк
этой даты — без пересборки и без потери выбранности.
"""

from __future__ import annotations

from PySide6.QtCore import QAbstractListModel, QModelIndex, Qt, Signal

ROLES = (
    "path", "text", "prompt", "take", "time", "duration", "date",
    "session", "selected", "playing", "ok", "isHeader", "headerTitle",
    "headerCount", "collapsed", "visible",
)

(
    PathRole, TextRole, PromptRole, TakeRole, TimeRole, DurationRole,
    DateRole, SessionRole, SelectedRole, PlayingRole, OkRole, IsHeaderRole,
    HeaderTitleRole, HeaderCountRole, CollapsedRole, VisibleRole,
) = range(Qt.UserRole + 1, Qt.UserRole + 1 + len(ROLES))


def _plural(n: int) -> str:
    if n % 10 == 1 and n % 100 != 11:
        return "дубль"
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return "дубля"
    return "дублей"


class TakesModel(QAbstractListModel):
    """Дубли, сгруппированные по датам, со сворачиванием и выбором."""

    selectedCountChanged = Signal()
    collapsedChanged = Signal(str, bool)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._rows: list[dict] = []
        self._selected: set[str] = set()
        self._collapsed: set[str] = set()
        self._playing = ""

    # ---------- Qt API ----------
    def rowCount(self, parent=QModelIndex()) -> int:  # noqa: N802
        return 0 if parent.isValid() else len(self._rows)

    def roleNames(self) -> dict:  # noqa: N802
        return {Qt.UserRole + 1 + i: name.encode()
                for i, name in enumerate(ROLES)}

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid() or not (0 <= index.row() < len(self._rows)):
            return None
        row = self._rows[index.row()]
        if role == PathRole:
            return row.get("path", "")
        if role == TextRole:
            return row.get("text", "")
        if role == PromptRole:
            return int(row.get("index", -1)) + 1
        if role == TakeRole:
            return int(row.get("take") or 1)
        if role == TimeRole:
            return row.get("time", "")
        if role == DurationRole:
            return float(row.get("duration") or 0.0)
        if role == DateRole:
            return row.get("date", "")
        if role == SessionRole:
            return row.get("session_label", "")
        if role == SelectedRole:
            return row.get("path", "") in self._selected
        if role == PlayingRole:
            return bool(row.get("path")) and row.get("path") == self._playing
        if role == OkRole:
            return bool(row.get("ok"))
        if role == IsHeaderRole:
            return bool(row.get("header"))
        if role == HeaderTitleRole:
            return row.get("header_title", "")
        if role == HeaderCountRole:
            return int(row.get("header_count") or 0)
        if role == CollapsedRole:
            return row.get("date", "") in self._collapsed
        if role == VisibleRole:
            return row.get("date", "") not in self._collapsed
        return None

    # ---------- сборка ----------
    def set_rows(self, rows: list[dict], selected: set[str]) -> None:
        """Полная пересборка — только при реальном изменении списка."""
        self._selected = set(selected)
        grouped: dict[str, list[dict]] = {}
        order: list[str] = []
        for row in rows:
            date = str(row.get("date") or "ранее")
            if date not in grouped:
                grouped[date] = []
                order.append(date)
            grouped[date].append(row)
        out: list[dict] = []
        for date in order:
            items = grouped[date]
            out.append({
                "header": True, "date": date,
                "header_title": date,
                "header_count": len(items),
                "session_label": "",
            })
            out.extend(items)
        self.beginResetModel()
        self._rows = out
        self.endResetModel()
        # выбранность могла измениться снаружи (например, сняли все)
        self.selectedCountChanged.emit()

    def selected_paths(self) -> list[str]:
        return sorted(self._selected)

    @property
    def selected_count(self) -> int:
        return len(self._selected)

    # ---------- точечные изменения ----------
    def _row_of(self, path: str) -> int:
        for i, row in enumerate(self._rows):
            if not row.get("header") and row.get("path") == path:
                return i
        return -1

    def set_selected(self, path: str, on: bool) -> None:
        if not path:
            return
        if on:
            self._selected.add(path)
        else:
            self._selected.discard(path)
        row = self._row_of(path)
        if row >= 0:
            idx = self.index(row, 0)
            self.dataChanged.emit(idx, idx, [SelectedRole])
        self.selectedCountChanged.emit()

    def set_selection(self, paths: set[str]) -> None:
        self._selected = set(paths)
        if self._rows:
            self.dataChanged.emit(self.index(0, 0),
                                  self.index(len(self._rows) - 1, 0),
                                  [SelectedRole])
        self.selectedCountChanged.emit()

    def toggle_date(self, date: str) -> bool:
        """Свернуть/развернуть группу. True — теперь свёрнута."""
        if not date:
            return False
        collapsed = date not in self._collapsed
        if collapsed:
            self._collapsed.add(date)
        else:
            self._collapsed.discard(date)
        first = last = -1
        for i, row in enumerate(self._rows):
            if str(row.get("date") or "") != date:
                continue
            if first < 0:
                first = i
            last = i
        if first >= 0:
            self.dataChanged.emit(self.index(first, 0), self.index(last, 0),
                                  [CollapsedRole, VisibleRole])
        self.collapsedChanged.emit(date, collapsed)
        return collapsed

    def set_playing(self, path: str) -> None:
        if (path or "") == self._playing:
            return
        old, self._playing = self._playing, path or ""
        for row in (old, self._playing):
            if not row:
                continue
            i = self._row_of(row)
            if i >= 0:
                idx = self.index(i, 0)
                self.dataChanged.emit(idx, idx, [PlayingRole])
