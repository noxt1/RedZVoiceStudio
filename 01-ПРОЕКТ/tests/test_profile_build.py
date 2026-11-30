"""Единая операция «собрать профиль»: создание и обновление.

Дефект RC2: `buildReference()` писал reference активного профиля, а поле
нового имени участвовало только в отдельной кнопке `saveProfile()`.
Пользователь вводил имя, жал «Собрать из отмеченных», видел «готово» — и
нового профиля не появлялось. Повторное обновление существующего профиля
тоже не работало: `saveProfile()` отказывался от непустой папки.
"""

from __future__ import annotations

import hashlib
import os
import sys
import tempfile
import time
import unittest

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for path in (os.path.join(ROOT, "app"), os.path.join(ROOT, "app", "qtapp")):
    if path not in sys.path:
        sys.path.insert(0, path)

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def _digest(path: str) -> str:
    h = hashlib.md5()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


class ProfileBuildCase(unittest.TestCase):
    def setUp(self):
        try:
            import voice_controller
            import studio_core as core
            import studio_paths as sp
        except Exception as exc:  # noqa: BLE001
            self.skipTest(f"нет PySide6: {exc}")
        self.core = core
        self.sp = sp
        self._tmp = tempfile.TemporaryDirectory()
        self._old = os.environ.get("LOCALAPPDATA")
        os.environ["LOCALAPPDATA"] = self._tmp.name
        sp.set_active_profile("")
        self.controller = voice_controller.VoiceController()
        self.messages: list[tuple[str, str]] = []
        self.controller.statusMessage.connect(
            lambda text, kind: self.messages.append((text, kind)))
        self.sr = int(core.SR)
        self.samples = sp.output_paths()["samples"]
        os.makedirs(self.samples, exist_ok=True)

    def tearDown(self):
        try:
            self.sp.set_active_profile("")
        except Exception:
            pass
        if self._old is None:
            os.environ.pop("LOCALAPPDATA", None)
        else:
            os.environ["LOCALAPPDATA"] = self._old
        self._tmp.cleanup()

    def make_take(self, name: str, freq: float = 220.0) -> str:
        import soundfile as sf
        path = os.path.join(self.samples, "2026-11-30", "session-10-00-00",
                            name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        t = np.arange(int(self.sr * 2.0)) / self.sr
        audio = (0.25 * np.sin(2 * np.pi * freq * t)).astype(np.float32)
        sf.write(path, audio, self.sr)
        return path

    def wait(self) -> None:
        for _ in range(300):
            if not self.controller._building_ref:
                return
            time.sleep(0.02)
        self.fail("сборка профиля не завершилась")

    def select(self, paths) -> None:
        for path in paths:
            self.controller.toggleSample(path)
        self.assertEqual(self.controller.selectedCount, len(paths))

    # ---------- A: новый профиль ----------
    def test_creates_profile_and_activates_it(self):
        paths = [self.make_take("prompt_01_take_01.wav", 220.0),
                 self.make_take("prompt_02_take_01.wav", 240.0),
                 self.make_take("prompt_03_take_01.wav", 260.0)]
        self.controller.refreshTakes()
        self.select(paths)
        self.assertTrue(self.controller.buildProfile("Тест-1"))
        self.wait()
        ref = self.sp.profile_reference("Тест-1")
        self.assertTrue(os.path.exists(ref), "reference профиля не создан")
        self.assertEqual(self.sp.get_active_profile(), "Тест-1")
        takes = os.listdir(os.path.join(self.sp.profile_dir("Тест-1"), "takes"))
        self.assertEqual(len([t for t in takes if t.endswith(".wav")]), 3)

    def test_name_with_spaces_stores_real_folder_name(self):
        """Имя «1 2 3 4» папкой становится «1_2_3_4» — активным должен
        сохраниться реальный профиль, иначе после перезапуска выбор терялся."""
        path = self.make_take("p1_take_01.wav", 210.0)
        self.controller.refreshTakes()
        self.select([path])
        self.assertTrue(self.controller.buildProfile("1 2 3 4"))
        self.wait()
        active = self.sp.get_active_profile()
        self.assertEqual(active, "1_2_3_4")
        self.assertIn(active, self.sp.list_profiles())
        self.assertTrue(os.path.exists(self.sp.active_reference()))

    # ---------- B: обновление выбранного ----------
    def test_updates_active_profile_in_place(self):
        first = [self.make_take("p1_take_01.wav", 200.0)]
        second = [self.make_take("p2_take_01.wav", 400.0)]
        self.controller.refreshTakes()
        self.select(first)
        self.controller.buildProfile("Кирилл-3")
        self.wait()
        ref = self.sp.profile_reference("Кирилл-3")
        before = _digest(ref)
        self.controller.clearSelection()
        self.select(second)
        self.assertTrue(self.controller.buildProfile(""))
        self.wait()
        self.assertEqual(self.sp.get_active_profile(), "Кирилл-3")
        self.assertNotEqual(_digest(ref), before, "reference не пересобран")

    # ---------- общий reference не трогаем ----------
    def test_named_profile_does_not_touch_common_reference(self):
        common = self.sp.output_paths()["reference"]
        os.makedirs(os.path.dirname(common), exist_ok=True)
        with open(common, "wb") as fh:
            fh.write(b"COMMON")
        path = self.make_take("p1_take_01.wav")
        self.controller.refreshTakes()
        self.select([path])
        self.controller.buildProfile("Имя")
        self.wait()
        with open(common, "rb") as fh:
            self.assertEqual(fh.read(), b"COMMON")

    # ---------- C: ни имени, ни профиля ----------
    def test_no_name_and_no_profile_is_error(self):
        path = self.make_take("p1_take_01.wav")
        self.controller.refreshTakes()
        self.select([path])
        self.assertFalse(self.controller.buildProfile(""))
        self.assertFalse(self.controller._building_ref)
        self.assertTrue(any(kind == "err" for _, kind in self.messages))

    # ---------- D: конфликт имени ----------
    def test_existing_other_profile_is_not_overwritten(self):
        path = self.make_take("p1_take_01.wav")
        other = self.sp.profile_dir("Занятый")
        os.makedirs(other, exist_ok=True)
        with open(os.path.join(other, "reference.wav"), "wb") as fh:
            fh.write(b"OLD")
        self.controller.refreshTakes()
        self.select([path])
        self.assertFalse(self.controller.buildProfile("Занятый"))
        with open(os.path.join(other, "reference.wav"), "rb") as fh:
            self.assertEqual(fh.read(), b"OLD")

    # ---------- ошибка не портит старый reference ----------
    def test_failed_build_keeps_previous_reference(self):
        good = self.make_take("p1_take_01.wav", 300.0)
        self.controller.refreshTakes()
        self.select([good])
        self.controller.buildProfile("Живой")
        self.wait()
        ref = self.sp.profile_reference("Живой")
        before = _digest(ref)
        # тишина не проходит проверку качества -> сборка падает
        import soundfile as sf
        silent = os.path.join(self.samples, "2026-11-30", "session-11-00-00",
                              "p2_take_01.wav")
        os.makedirs(os.path.dirname(silent), exist_ok=True)
        sf.write(silent, np.zeros(int(self.sr * 0.2), dtype=np.float32), self.sr)
        self.controller.refreshTakes()
        self.controller.clearSelection()
        self.select([silent])
        # запуск принят, но сама сборка обязана провалиться
        self.assertTrue(self.controller.buildProfile(""))
        self.wait()
        note = self.controller.referenceNote
        self.assertIn("не собран", note, f"сборка прошла: {note}")
        self.assertEqual(_digest(ref), before, "старый reference испорчен")
        leftovers = [f for f in os.listdir(os.path.dirname(ref))
                     if ".building" in f]
        self.assertEqual(leftovers, [])

    # ---------- ничего не отмечено ----------
    def test_no_selection_does_not_build_from_all(self):
        self.make_take("p1_take_01.wav")
        self.controller.refreshTakes()
        self.controller.clearSelection()
        self.assertFalse(self.controller.buildProfile("Имя"))
        self.assertFalse(os.path.exists(
            self.sp.profile_reference("Имя")))


if __name__ == "__main__":
    unittest.main()
