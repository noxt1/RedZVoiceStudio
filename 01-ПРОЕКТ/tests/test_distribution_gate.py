"""Гейт дистрибутива и согласованность лицензий моделей.

Проверяются две вещи, которые нельзя увидеть в исходниках:

1. Лицензионный гейт собранной папки (`tools/check_distribution.py`)
   действительно ловит нарушения — GPLv3-модули Qt, piper, веса XTTS,
   установщик VB-CABLE, отсутствие `LICENSES/`.
2. Реестр моделей перевода, `tools/mt_licenses.json` и
   `Documentation/LEGAL/LICENSE_MATRIX.json` не расходятся между собой.
   Именно расхождение (одна лицензия на все пары opus-mt) было дефектом
   аудита 2026-12-01, и оно должно ломать тест, а не всплывать на релизе.
"""

import json
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import check_distribution as gate  # noqa: E402
import model_registry  # noqa: E402

LEGAL = os.path.join(ROOT, "Documentation", "LEGAL")
REAL_LICENSES = os.path.join(ROOT, "LICENSES")
REAL_NOTICES = os.path.join(LEGAL, "THIRD_PARTY_NOTICES.md")


def _touch(root, rel, payload=b"x" * 4096):
    path = os.path.join(root, rel.replace("/", os.sep))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(payload)
    return path


class BundleChecksTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dist = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def test_clean_bundle_passes_qt_piper_xtts(self):
        _touch(self.dist, "_internal/PySide6/Qt6Core.dll")
        _touch(self.dist, "_internal/tools/fetch_xtts.py")
        self.assertTrue(gate.check_qt_gpl(self.dist).ok)
        self.assertTrue(gate.check_piper(self.dist).ok)
        self.assertTrue(gate.check_xtts(self.dist).ok)

    def test_qt_gpl_module_reported_with_path(self):
        _touch(self.dist, "_internal/PySide6/Qt6Charts.dll")
        chk = gate.check_qt_gpl(self.dist)
        self.assertFalse(chk.ok)
        self.assertIn("Qt6Charts.dll", chk.detail)
        self.assertEqual(chk.paths, ["_internal/PySide6/Qt6Charts.dll"])

    def test_qt_virtual_keyboard_plugin_reported(self):
        _touch(self.dist, "_internal/PySide6/plugins/platforminputcontexts/"
                            "qtvirtualkeyboardplugin.dll")
        self.assertFalse(gate.check_qt_gpl(self.dist).ok)

    def test_piper_package_reported(self):
        _touch(self.dist, "_internal/piper_tts/__init__.py")
        chk = gate.check_piper(self.dist)
        self.assertFalse(chk.ok)
        self.assertIn("_internal/piper_tts/__init__.py", chk.detail)

    def test_piper_extension_reported_but_voice_json_is_not(self):
        _touch(self.dist, "_internal/_piper.pyd")
        _touch(self.dist, "_internal/voices/piper_voices.json")
        chk = gate.check_piper(self.dist)
        self.assertFalse(chk.ok)
        self.assertEqual(chk.paths, ["_internal/_piper.pyd"])

    def test_xtts_weights_reported_but_tools_are_not(self):
        _touch(self.dist, "_internal/tools/fetch_xtts.py")
        _touch(self.dist, "_internal/models--tts-hub--XTTS-v2/"
                            "snapshots/x/model.pth")
        chk = gate.check_xtts(self.dist)
        self.assertFalse(chk.ok)
        self.assertEqual(len(chk.paths), 1)
        self.assertIn("models--tts-hub--XTTS-v2", chk.paths[0])

    def test_vb_cable_package_without_notices_fails(self):
        """VB-Audio разрешает поставку пакета, но требует атрибуцию."""
        _touch(self.dist, "_internal/installers/VBCABLE_Driver_Pack45.zip")
        chk = gate.check_vb_cable(self.dist)
        self.assertFalse(chk.ok)
        self.assertIn("VBCABLE_Driver_Pack45.zip", chk.detail)

    def test_vb_cable_package_with_notices_passes(self):
        _touch(self.dist, "_internal/installers/VBCABLE_Driver_Pack45.zip")
        os.makedirs(os.path.join(self.dist, "LICENSES"))
        shutil.copy2(REAL_NOTICES,
                     os.path.join(self.dist, "LICENSES",
                                  "THIRD_PARTY_NOTICES.md"))
        chk = gate.check_vb_cable(self.dist)
        self.assertTrue(chk.ok, chk.detail)

    def test_vb_cable_absent_is_fine(self):
        self.assertTrue(gate.check_vb_cable(self.dist).ok)

    def test_notices_missing_fails(self):
        chk = gate.check_notices(self.dist)
        self.assertFalse(chk.ok)
        self.assertIn("LICENSES/", chk.detail)

    def test_notices_found_in_internal_dir(self):
        """PyInstaller 6 кладёт datas в _internal/ — это тоже поставка."""
        for name in ("LGPL-3.0.txt", "GPL-3.0.txt"):
            _touch(self.dist, f"_internal/LICENSES/{name}",
                   open(os.path.join(REAL_LICENSES, name), "rb").read())
        _touch(self.dist, "_internal/LICENSES/THIRD_PARTY_NOTICES.md",
               open(REAL_NOTICES, "rb").read())
        chk = gate.check_notices(self.dist)
        self.assertTrue(chk.ok, chk.detail)
        self.assertIn("_internal/LICENSES", chk.detail)

    def test_notices_shipped_pass(self):
        os.makedirs(os.path.join(self.dist, "LICENSES"))
        shutil.copy2(os.path.join(REAL_LICENSES, "LGPL-3.0.txt"),
                     os.path.join(self.dist, "LICENSES", "LGPL-3.0.txt"))
        shutil.copy2(os.path.join(REAL_LICENSES, "GPL-3.0.txt"),
                     os.path.join(self.dist, "LICENSES", "GPL-3.0.txt"))
        shutil.copy2(REAL_NOTICES,
                     os.path.join(self.dist, "LICENSES",
                                  "THIRD_PARTY_NOTICES.md"))
        chk = gate.check_notices(self.dist)
        self.assertTrue(chk.ok, chk.detail)

    def test_truncated_notice_fails(self):
        os.makedirs(os.path.join(self.dist, "LICENSES"))
        shutil.copy2(os.path.join(REAL_LICENSES, "LGPL-3.0.txt"),
                     os.path.join(self.dist, "LICENSES", "LGPL-3.0.txt"))
        shutil.copy2(os.path.join(REAL_LICENSES, "GPL-3.0.txt"),
                     os.path.join(self.dist, "LICENSES", "GPL-3.0.txt"))
        _touch(self.dist, "LICENSES/THIRD_PARTY_NOTICES.md", b"TODO\n" * 5)
        chk = gate.check_notices(self.dist)
        self.assertFalse(chk.ok)
        self.assertIn("THIRD_PARTY_NOTICES.md", chk.detail)


class ModelLicenceTests(unittest.TestCase):
    """Реестр == mt_licenses.json == LICENSE_MATRIX.json (реальные данные)."""

    def test_registry_is_consistent(self):
        chk = gate.check_models()
        self.assertTrue(chk.ok, chk.detail)

    def test_registry_covers_every_pair_with_a_licence(self):
        models = gate._load_json(gate.MT_LICENSES)["models"]
        for model in model_registry.mt_models():
            self.assertIn(model["id"], models)
            self.assertNotEqual(model["license"],
                                model_registry.MT_LICENSE_UNKNOWN,
                                model["id"])
            self.assertEqual(gate._norm_license(model["license"]),
                             gate._norm_license(models[model["id"]]["license"]))

    def test_cc_by_models_are_only_the_three_verified(self):
        """Лицензия не наследуется: CC-BY-4.0 только у проверенных карточек."""
        models = gate._load_json(gate.MT_LICENSES)["models"]
        cc_by = sorted(repo for repo, info in models.items()
                       if gate._norm_license(info.get("license"))
                       == "cc-by-4.0")
        self.assertEqual(cc_by, [
            "Helsinki-NLP/opus-mt-en-de",
            "Helsinki-NLP/opus-mt-ru-en",
            "Helsinki-NLP/opus-mt-zh-en",
        ])

    def test_unknown_model_is_not_licensed_by_neighbour(self):
        """Модели вне файла — UNVERIFIED, а не лицензия соседней пары."""
        self.assertEqual(model_registry.mt_license("Helsinki-NLP/opus-mt-xx-yy"),
                         model_registry.MT_LICENSE_UNKNOWN)

    def test_licence_mismatch_is_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            with open(gate.MT_LICENSES, encoding="utf-8") as fh:
                data = json.load(fh)
            repo = model_registry.mt_models()[0]["id"]
            data["models"][repo]["license"] = "gpl-3.0"
            lic = os.path.join(tmp, "mt_licenses.json")
            with open(lic, "w", encoding="utf-8") as fh:
                json.dump(data, fh)
            chk = gate.check_models(licenses_path=lic)
            self.assertFalse(chk.ok)
            self.assertIn(repo, chk.detail)

    def test_matrix_row_missing_is_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            with open(gate.MATRIX_JSON, encoding="utf-8") as fh:
                data = json.load(fh)
            repo = model_registry.mt_models()[0]["id"]
            data["components"] = [c for c in data["components"]
                                  if c.get("component") != repo]
            matrix = os.path.join(tmp, "matrix.json")
            with open(matrix, "w", encoding="utf-8") as fh:
                json.dump(data, fh)
            chk = gate.check_models(matrix_path=matrix)
            self.assertFalse(chk.ok)
            self.assertIn(repo, chk.detail)


class PinTests(unittest.TestCase):
    def test_cable_pins_are_valid(self):
        self.assertTrue(gate.check_pinned_downloads().ok)
        self.assertTrue(gate.check_checksums().ok)

    def test_unpinned_url_is_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            page = os.path.join(tmp, "cable.py")
            with open(page, "w", encoding="utf-8") as fh:
                fh.write('OFFICIAL_URL = "https://example.com/latest.zip"\n'
                         'PINNED_SHA256 = "abc"\nPINNED_SIZE = "1"\n')
            self.assertFalse(gate.check_pinned_downloads(page).ok)
            self.assertFalse(gate.check_checksums(page).ok)


if __name__ == "__main__":
    unittest.main()
