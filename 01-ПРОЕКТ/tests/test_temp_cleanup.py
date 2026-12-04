"""Очистка временных файлов загрузки после аварийного завершения."""

from __future__ import annotations

import os
import sys
import tempfile
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLS = os.path.join(ROOT, "tools")
if TOOLS not in sys.path:
    sys.path.insert(0, TOOLS)

import live_translate  # noqa: E402


class TempCleanupTests(unittest.TestCase):
    def test_stale_download_temp_files_are_removed(self):
        temp_dir = tempfile.gettempdir()
        stale = os.path.join(temp_dir, "auraloom_dl_test_stale.jsonl")
        fresh = os.path.join(temp_dir, "auraloom_dl_test_fresh.jsonl")
        unrelated = os.path.join(temp_dir, "not_auraloom_dl.txt")
        try:
            for path in (stale, fresh, unrelated):
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write("x")
            old_time = time.time() - 7200
            os.utime(stale, (old_time, old_time))
            os.utime(unrelated, (old_time, old_time))

            removed = live_translate.cleanup_stale_download_temps(max_age_seconds=3600)

            self.assertGreaterEqual(removed, 1)
            self.assertFalse(os.path.exists(stale))
            self.assertTrue(os.path.exists(fresh))
            self.assertTrue(os.path.exists(unrelated))
        finally:
            for path in (stale, fresh, unrelated):
                try:
                    os.remove(path)
                except OSError:
                    pass


if __name__ == "__main__":
    unittest.main()