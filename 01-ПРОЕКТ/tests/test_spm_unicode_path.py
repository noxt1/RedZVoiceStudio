"""Регрессия: SentencePiece не умеет открывать не-ASCII пути."""
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for path in (os.path.join(ROOT, "app"), os.path.join(ROOT, "tools")):
    if path not in sys.path:
        sys.path.insert(0, path)

import model_registry as mreg


class SpmUnicodePathTests(unittest.TestCase):
    def test_spm_loadable_path_returns_ascii_for_cyrillic_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            cyr = os.path.join(tmp, "Кирилл", "cache")
            os.makedirs(cyr, exist_ok=True)
            for name in ("config.json", "tokenizer_config.json", "source.spm"):
                with open(os.path.join(cyr, name), "w", encoding="utf-8") as fh:
                    fh.write("{}")
            loadable = mreg.spm_loadable_path(cyr)
            self.assertTrue(loadable)
            self.assertTrue(mreg.is_ascii_path(loadable))
            self.assertTrue(os.path.isdir(loadable))

    def test_short_path_none_falls_back_to_staging(self):
        with tempfile.TemporaryDirectory() as tmp:
            cyr = os.path.join(tmp, "Кирилл", "cache")
            os.makedirs(cyr, exist_ok=True)
            with open(os.path.join(cyr, "config.json"), "w", encoding="utf-8") as fh:
                fh.write("{}")
            orig = mreg.short_path
            try:
                mreg.short_path = lambda p: None
                loadable = mreg.spm_loadable_path(cyr)
                self.assertTrue(mreg.is_ascii_path(loadable))
            finally:
                mreg.short_path = orig
                if os.path.isdir(loadable) and "spm_cache" in loadable:
                    import shutil
                    shutil.rmtree(os.path.dirname(loadable), ignore_errors=True)


    def test_short_path_non_ascii_is_ignored(self):
        with tempfile.TemporaryDirectory() as tmp:
            cyr = os.path.join(tmp, "Кирилл", "cache")
            os.makedirs(cyr, exist_ok=True)
            for name in ("config.json", "tokenizer_config.json", "source.spm"):
                with open(os.path.join(cyr, name), "w", encoding="utf-8") as fh:
                    fh.write("{}")
            orig = mreg.short_path
            try:
                # Эмуляция системы, где 8.3-имена отключены: функция
                # возвращает исходный не-ASCII путь.
                mreg.short_path = lambda p: p
                loadable = mreg.spm_loadable_path(cyr)
                self.assertTrue(mreg.is_ascii_path(loadable))
                self.assertTrue(os.path.isdir(loadable))
                self.assertNotEqual(loadable, cyr)
            finally:
                mreg.short_path = orig
                if os.path.isdir(loadable) and "spm_cache" in loadable:
                    import shutil
                    shutil.rmtree(os.path.dirname(loadable), ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
