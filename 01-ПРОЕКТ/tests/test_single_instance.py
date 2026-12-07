"""Одна копия приложения: блокировка файла и повторный захват.

Дефект: прямой запуск `app/qtapp/main.py` (минуя voice_studio.py) не брал
блокировку, и два экземпляра делили workspace. Повторный захват уже
удерживаемой блокировки должен быть безвредным, иначе защищённый EXE-путь
сломался бы на второй попытке.
"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for path in (os.path.join(ROOT, "app"), os.path.join(ROOT, "app", "qtapp")):
    if path not in sys.path:
        sys.path.insert(0, path)


class SingleInstanceCase(unittest.TestCase):
    def setUp(self):
        import studio_paths as sp
        self.sp = sp
        self._tmp = tempfile.TemporaryDirectory()
        self._old_local = os.environ.get("LOCALAPPDATA")
        os.environ["LOCALAPPDATA"] = self._tmp.name
        os.makedirs(sp.local_app_data(), exist_ok=True)
        self._saved = list(sp._LOCK_HANDLE)
        sp._LOCK_HANDLE.clear()

    def tearDown(self):
        # Закрыть удерживаемые в тесте дескрипторы и вернуть исходное.
        for fh in self.sp._LOCK_HANDLE:
            try:
                fh.close()
            except Exception:
                pass
        self.sp._LOCK_HANDLE.clear()
        self.sp._LOCK_HANDLE.extend(self._saved)
        if self._old_local is None:
            os.environ.pop("LOCALAPPDATA", None)
        else:
            os.environ["LOCALAPPDATA"] = self._old_local
        self._tmp.cleanup()

    def test_second_handle_is_refused(self):
        self.assertTrue(self.sp.single_instance_lock())
        self.assertFalse(self.sp.single_instance_lock())

    def test_ensure_is_idempotent(self):
        self.assertTrue(self.sp.ensure_single_instance())
        self.assertTrue(self.sp.ensure_single_instance())


if __name__ == "__main__":
    unittest.main()
