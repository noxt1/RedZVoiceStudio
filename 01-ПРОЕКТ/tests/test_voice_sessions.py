"""Записи голоса: сессии по датам, метаданные и совместимость со старыми.

Дефект RC1: все дубли писались в фиксированные `take_01…take_18.wav`,
поэтому повторная запись затирала предыдущую, а в списке не было видно,
что записано сегодня, а что раньше.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = os.path.join(ROOT, "app")
QTAPP = os.path.join(APP, "qtapp")
TOOLS = os.path.join(ROOT, "tools")
for path in (APP, QTAPP, TOOLS):
    if path not in sys.path:
        sys.path.insert(0, path)

import voice_takes as vtakes  # noqa: E402


class StorageCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.samples = os.path.join(self._tmp.name, "voice_samples")
        os.makedirs(self.samples, exist_ok=True)

    def tearDown(self):
        self._tmp.cleanup()

    def touch(self, path: str) -> None:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as fh:
            fh.write(b"RIFF")

    def test_two_takes_of_one_prompt_are_two_files(self):
        now = datetime(2026, 11, 30, 20, 15, 10)
        first = vtakes.new_take_path(self.samples, 0, now)
        self.touch(first)
        second = vtakes.new_take_path(self.samples, 0, now)
        self.touch(second)
        self.assertNotEqual(first, second)
        self.assertTrue(first.endswith("prompt_01_take_01.wav"))
        self.assertTrue(second.endswith("prompt_01_take_02.wav"))
        self.assertTrue(os.path.exists(first))
        self.assertTrue(os.path.exists(second))

    def test_same_name_cannot_be_reused(self):
        now = datetime(2026, 11, 30, 20, 15, 10)
        path = vtakes.new_take_path(self.samples, 4, now)
        self.touch(path)
        again = vtakes.new_take_path(self.samples, 4, now)
        self.assertNotEqual(os.path.basename(path), os.path.basename(again))

    def test_manifest_keeps_date_time_prompt_and_text(self):
        now = datetime(2026, 11, 30, 20, 15, 10)
        path = vtakes.new_take_path(self.samples, 2, now)
        self.touch(path)
        vtakes.append_manifest(path, 2, "Buenos días, amigo", 3.25, now)
        manifest = os.path.join(os.path.dirname(path), "manifest.json")
        with open(manifest, encoding="utf-8") as fh:
            data = json.load(fh)
        entry = data["takes"][0]
        self.assertEqual(entry["prompt_index"], 2)
        self.assertEqual(entry["prompt_text"], "Buenos días, amigo")
        self.assertEqual(entry["duration"], 3.25)
        self.assertTrue(entry["recorded_at"].startswith("2026-11-30T20:15"))
        self.assertEqual(data["date"], "2026-11-30")

    def test_old_flat_wavs_are_discovered(self):
        self.touch(os.path.join(self.samples, "take_05.wav"))
        self.touch(os.path.join(self.samples, "p03_take_02.wav"))
        rows = {r["name"]: r for r in vtakes.discover(self.samples)}
        self.assertEqual(rows["take_05.wav"]["index"], 4)
        self.assertEqual(rows["p03_take_02.wav"]["index"], 2)
        self.assertEqual(rows["p03_take_02.wav"]["take"], 2)
        self.assertFalse(rows["take_05.wav"]["has_metadata"])

    def test_takes_from_different_dates_are_grouped(self):
        for day in ("2026-11-29", "2026-11-30"):
            folder = os.path.join(self.samples, day, "session-10-00-00")
            self.touch(os.path.join(folder, "prompt_01_take_01.wav"))
            vtakes.append_manifest(
                os.path.join(folder, "prompt_01_take_01.wav"), 0, "hola", 1.0,
                datetime.strptime(day + " 10:00:00", "%Y-%m-%d %H:%M:%S"))
        rows = vtakes.discover(self.samples)
        self.assertEqual({r["date"] for r in rows},
                         {"2026-11-29", "2026-11-30"})
        self.assertEqual(rows[0]["date"], "2026-11-30")

    def test_delete_removes_one_entry_not_the_session(self):
        now = datetime(2026, 11, 30, 20, 15, 10)
        first = vtakes.new_take_path(self.samples, 0, now)
        self.touch(first)
        vtakes.append_manifest(first, 0, "uno", 1.0, now)
        second = vtakes.new_take_path(self.samples, 0, now)
        self.touch(second)
        vtakes.append_manifest(second, 0, "uno", 1.2, now)
        vtakes.remove_manifest_entry(first)
        os.remove(first)
        manifest = os.path.join(os.path.dirname(first), "manifest.json")
        with open(manifest, encoding="utf-8") as fh:
            data = json.load(fh)
        self.assertEqual([t["file"] for t in data["takes"]],
                         [os.path.basename(second)])
        self.assertTrue(os.path.exists(os.path.dirname(second)))


class ControllerStorageCase(unittest.TestCase):
    """Контроллер: список по датам, выбор из сессий, копирование в профиль."""

    def setUp(self):
        try:
            import voice_controller
        except Exception as exc:  # noqa: BLE001
            self.skipTest(f"нет PySide6: {exc}")
        self._tmp = tempfile.TemporaryDirectory()
        self._old = os.environ.get("LOCALAPPDATA")
        os.environ["LOCALAPPDATA"] = self._tmp.name
        self.controller = voice_controller.VoiceController()
        import studio_paths as sp
        self.sp = sp
        self.samples = sp.output_paths()["samples"]
        os.makedirs(self.samples, exist_ok=True)

    def tearDown(self):
        if self._old is None:
            os.environ.pop("LOCALAPPDATA", None)
        else:
            os.environ["LOCALAPPDATA"] = self._old
        self._tmp.cleanup()

    def touch(self, path: str) -> None:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as fh:
            fh.write(b"RIFF")

    def test_rows_show_date_headers_and_take_numbers(self):
        for day in ("2026-11-29", "2026-11-30"):
            folder = os.path.join(self.samples, day, "session-09-00-00")
            path = os.path.join(folder, "prompt_01_take_01.wav")
            self.touch(path)
            vtakes.append_manifest(
                path, 0, "hola", 1.0,
                datetime.strptime(day + " 09:00:00", "%Y-%m-%d %H:%M:%S"))
        # Список кэшируется: перечитываем файлы явным обновлением, а не
        # при каждом обращении (это и убирает подвисания при выборе).
        self.controller.refreshTakes()
        rows = self.controller._sample_rows()
        self.assertEqual(len(rows), 2)
        headers = [r for r in rows if r["showDateHeader"]]
        self.assertEqual(len(headers), 2)
        self.assertEqual(rows[0]["date"], "2026-11-30")
        self.assertEqual(rows[0]["session_label"], "09-00-00")

    def test_selection_from_two_sessions_builds_one_reference(self):
        paths = []
        for day in ("2026-11-29", "2026-11-30"):
            path = os.path.join(self.samples, day, "session-09-00-00",
                                "prompt_01_take_01.wav")
            self.touch(path)
            paths.append(path)
        for path in paths:
            self.controller.toggleSample(path)
        self.assertEqual(self.controller.selectedCount, 2)
        used: list[list[str]] = []
        import studio_core as core
        original = core.build_reference
        core.build_reference = (
            lambda samples, out, max_seconds=45.0: used.append(list(samples))
            or {"ok": True, "count": len(samples)})
        try:
            built = self.controller._build_reference_job
            import threading
            thread = threading.Thread(target=built, args=(paths,))
            thread.start()
            thread.join(timeout=20)
        finally:
            core.build_reference = original
        self.assertTrue(used)
        self.assertEqual(sorted(used[-1]), sorted(paths))

    def test_copying_takes_to_profile_has_no_name_conflicts(self):
        a = os.path.join(self.samples, "2026-11-29", "session-09-00-00",
                         "prompt_01_take_01.wav")
        b = os.path.join(self.samples, "2026-11-30", "session-09-00-00",
                         "prompt_01_take_01.wav")
        self.touch(a)
        self.touch(b)
        dest = os.path.join(self._tmp.name, "profile", "takes")
        original = self.sp.profile_dir
        self.sp.profile_dir = lambda name: os.path.join(self._tmp.name,
                                                       "profile")
        try:
            self.controller._copy_takes("p", [a, b])
        finally:
            self.sp.profile_dir = original
        copied = sorted(os.listdir(dest))
        self.assertIn("prompt_01_take_01.wav", copied)
        self.assertEqual(len([n for n in copied if n.endswith(".wav")]), 2)


if __name__ == "__main__":
    unittest.main()
