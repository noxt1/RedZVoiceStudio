"""Список дублей: отметка без пересборки, сворачивание по датам.

Дефект RC2: каждое нажатие галочки вызывало `samplesChanged`, QML заново
читал `sampleRows`, контроллер обходил `voice_samples` и строил длительности
(`sf.info`) — интерфейс заметно дёргался, список прыгал в начало.
"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for path in (os.path.join(ROOT, "app"), os.path.join(ROOT, "app", "qtapp")):
    if path not in sys.path:
        sys.path.insert(0, path)

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


class TakeListCase(unittest.TestCase):
    def setUp(self):
        try:
            import voice_controller
            import voice_takes as vtakes
            import studio_paths as sp
            import takes_model as tm
        except Exception as exc:  # noqa: BLE001
            self.skipTest(f"нет PySide6: {exc}")
        self.tm = tm
        self._tmp = tempfile.TemporaryDirectory()
        self._old = os.environ.get("LOCALAPPDATA")
        os.environ["LOCALAPPDATA"] = self._tmp.name
        self.vtakes = vtakes
        self.sp = sp
        self.controller = voice_controller.VoiceController()
        self.samples = sp.output_paths()["samples"]
        os.makedirs(self.samples, exist_ok=True)
        self.paths = []
        for day, prompt in (("2026-11-29", 1), ("2026-11-30", 1),
                            ("2026-11-30", 2)):
            folder = os.path.join(self.samples, day, "session-09-00-00")
            path = os.path.join(folder, f"prompt_{prompt:02d}_take_01.wav")
            os.makedirs(folder, exist_ok=True)
            with open(path, "wb") as fh:
                fh.write(b"RIFF")
            vtakes.append_manifest(
                path, prompt - 1, "hola", 1.0,
                datetime.strptime(day + " 09:00:00", "%Y-%m-%d %H:%M:%S"))
            self.paths.append(path)
        self.controller.refreshTakes()
        self.model = self.controller.takeListModel

    def tearDown(self):
        if self._old is None:
            os.environ.pop("LOCALAPPDATA", None)
        else:
            os.environ["LOCALAPPDATA"] = self._old
        self._tmp.cleanup()

    def _data(self, row: int, role: int):
        return self.model.data(self.model.index(row, 0), role)

    def _row_of(self, path: str) -> int:
        for i in range(self.model.rowCount()):
            if self._data(i, self.tm.PathRole) == path:
                return i
        return -1

    def _rows_for_date(self, date: str) -> list[int]:
        return [i for i in range(self.model.rowCount())
                if self._data(i, self.tm.DateRole) == date]

    def test_rows_are_grouped_by_date_with_headers(self):
        # 2 даты => 2 заголовка + 3 записи
        self.assertEqual(self.model.rowCount(), 5)
        self.assertTrue(self._data(0, self.tm.IsHeaderRole))
        # первая группа — самая свежая дата (30.11): две записи
        self.assertEqual(self._data(0, self.tm.HeaderCountRole), 2)
        headers = [i for i in range(self.model.rowCount())
                   if self._data(i, self.tm.IsHeaderRole)]
        self.assertEqual(len(headers), 2)

    def test_selecting_one_row_emits_single_data_changed(self):
        changed = []
        self.model.dataChanged.connect(
            lambda a, b, roles=None: changed.append((a.row(), b.row())))
        path = self.paths[0]
        self.controller.toggleSample(path)
        self.assertEqual(len(changed), 1)
        self.assertEqual(changed[0][0], changed[0][1])
        self.assertTrue(self._data(self._row_of(path), self.tm.SelectedRole))

    def test_selection_does_not_rescan_filesystem(self):
        calls = {"n": 0}
        original = self.vtakes.discover

        def counting(folder):
            calls["n"] += 1
            return original(folder)

        self.vtakes.discover = counting
        try:
            for path in self.paths:
                self.controller.toggleSample(path)
            self.assertEqual(calls["n"], 0, "файлы пересканированы при выборе")
        finally:
            self.vtakes.discover = original

    def test_selection_keeps_row_order(self):
        self.controller.toggleSample(self.paths[0])
        before = [self._data(i, self.tm.PathRole)
                  for i in range(self.model.rowCount())]
        self.controller.toggleSample(self.paths[1])
        after = [self._data(i, self.tm.PathRole)
                 for i in range(self.model.rowCount())]
        self.assertEqual(before, after)
        self.assertEqual(self.model.rowCount(), 5)

    def test_collapse_hides_only_that_date_and_keeps_selection(self):
        self.controller.selectAllSamples()
        date = "2026-11-30"
        self.controller.toggleDate(date)
        rows = self._rows_for_date(date)
        for i in rows[1:]:
            self.assertFalse(self._data(i, self.tm.VisibleRole),
                             "строка даты должна скрыться")
        other = self._rows_for_date("2026-11-29")[-1]
        self.assertTrue(self._data(other, self.tm.VisibleRole))
        # выбранность сохранилась, счётчик учитывает свёрнутые
        self.assertEqual(self.controller.selectedCount, 3)
        self.controller.toggleDate(date)
        self.assertTrue(self._data(rows[-1], self.tm.VisibleRole))

    def test_delete_refreshes_list(self):
        # удалили единственную запись даты — вместе с её заголовком
        self.controller.deleteSample(self.paths[0])
        self.assertEqual(self.model.rowCount(), 3)

    def test_playing_role_marks_only_that_row(self):
        self.model.set_playing(self.paths[1])
        flags = [self._data(i, self.tm.PlayingRole)
                 for i in range(self.model.rowCount())]
        self.assertEqual(sum(1 for f in flags if f), 1)


if __name__ == "__main__":
    unittest.main()
