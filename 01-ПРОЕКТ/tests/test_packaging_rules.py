"""Sprint 11: правила состава дистрибутива (app/engine) и их соблюдение.

Тесты работают на синтетических деревьях: реальный движок весит гигабайты,
а правила проверяются по путям и сигнатурам файлов.
"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import build_kit  # noqa: E402
import packaging_rules as rules  # noqa: E402


def make_tree(root: str, files: dict[str, bytes]) -> None:
    for rel, data in files.items():
        path = os.path.join(root, *rel.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as fh:
            fh.write(data)


def engine_like(root: str) -> None:
    """Минимальное дерево, похожее на настоящий engine."""
    files = {rel: b"x" for rel in rules.ENGINE_REQUIRED}
    files.update({
        "python/Lib/site-packages/torch/lib/cudnn.dll": b"dll",
        "python/Lib/site-packages/torch/include/torch/extension.h": b"h",
        "python/Lib/site-packages/torch/__pycache__/a.cpython-312.pyc": b"pyc",
        "python/Lib/site-packages/torch/compiled/module.pyc": b"pyc",
        "python/Lib/site-packages/scipy/io/tests/data/test.wav": b"RIFF",
        "python/Lib/site-packages/joblib/test/data/a.npy": b"npy",
        "python/Lib/site-packages/numpy/typing/_array.pyi": b"pyi",
        "python/Lib/test/audiodata/pluck-pcm8.wav": b"RIFF",
        "python/Doc/html/index.html": b"<html>",
        "python/include/Python.h": b"h",
        "python/libs/python312.lib": b"lib",
        "python/Lib/site-packages/mystery/unknown.dat": b"\x00\x01\x02",
        "Lib/site-packages/faster_whisper/assets/silero_vad_v6.onnx": b"onnx",
        "Lib/site-packages/qwen_tts/core/tokenizer_25hz/vq/assets/mel.npz": b"npz",
        "Lib/site-packages/matplotlib/mpl-data/sample_data/eeg.dat": b"dat",
    })
    make_tree(root, files)


class PackagingRulesTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = self._tmp.name

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def engine(self, name: str = "engine") -> str:
        path = os.path.join(self.tmp, name)
        engine_like(path)
        return path

    # --- app: tools/allowlist --------------------------------------------
    def test_1_xtts_fixture_not_in_app_datas(self):
        tools_dir = os.path.join(self.tmp, "tools")
        make_tree(self.tmp, {"tools/fixtures/outgoing_ru.wav": b"RIFF",
                             "tools/fixtures/mt_cases.json": b"[]",
                             "tools/live_translate.py": b"# code"})
        files = [os.path.relpath(src, tools_dir).replace(os.sep, "/")
                 for src, _dest in rules.app_tool_files(self.tmp)]
        self.assertNotIn("fixtures/outgoing_ru.wav", files)
        self.assertNotIn("fixtures/mt_cases.json", files)
        self.assertIn("live_translate.py", files)

    def test_2_all_test_fixtures_excluded_from_app(self):
        make_tree(self.tmp, {
            "tools/fixtures/outgoing_ru.wav": b"RIFF",
            "tools/fixtures/mt_cases.json": b"[]",
            "tests/test_x.py": b"# test",
        })
        dests = [dest for _src, dest in rules.app_tool_files(self.tmp)]
        self.assertTrue(all(d == "tools" for d in dests))
        # каталог tools/ не копируется целиком: только allowlist
        self.assertEqual(dests, [])

    def test_3_required_runtime_tools_included(self):
        on_disk = [name for name in rules.APP_TOOL_FILES
                   if os.path.isfile(os.path.join(ROOT, "tools", name))]
        missing = rules.app_tool_missing(ROOT)
        self.assertEqual(missing, [])
        self.assertEqual(len(on_disk), len(rules.APP_TOOL_FILES))
        for name in ("live_translate.py", "release_policy.py",
                     "voice_lang.py", "tts_backends.py"):
            self.assertIn(name, rules.APP_TOOL_FILES)

    def test_3b_stage6_runtime_tools_and_zonos_prefix_included(self):
        """Stage 6: движок и Prefix Streaming должны попадать в ONEDIR."""
        for name in ("stream_component_loader.py", "streaming_host.py",
                     "streaming_engine_integration.py",
                     "streaming_engine_smoke.py"):
            self.assertIn(name, rules.APP_TOOL_FILES)
        self.assertIn("zonos_prefix", rules.APP_TOOL_PACKAGES)
        dests = {dest for _src, dest in rules.app_tool_files(ROOT)}
        self.assertIn("tools", dests)
        self.assertIn(os.path.join("tools", "zonos_prefix"), dests)

    def test_spec_uses_allowlist_not_whole_tools_dir(self):
        with open(os.path.join(ROOT, "app", "auraloom_qa.spec"),
                  encoding="utf-8") as fh:
            spec = fh.read()
        self.assertIn("packaging_rules", spec)
        self.assertNotIn('(os.path.join(ROOT, "tools"), "tools")', spec)
        self.assertIn("app_tool_files(ROOT)", spec)
        # встроенный fallback Streaming Engine обязан быть в бандле
        self.assertIn('"auraloom_stream"', spec)

    def test_14_tests_still_use_fixtures_from_sources(self):
        wav = os.path.join(ROOT, "tools", "fixtures", "outgoing_ru.wav")
        cases = os.path.join(ROOT, "tools", "fixtures", "mt_cases.json")
        self.assertTrue(os.path.isfile(wav))
        self.assertTrue(os.path.isfile(cases))

    # --- engine: правила исключения --------------------------------------
    def test_5_pycache_excluded(self):
        engine = self.engine()
        make_tree(engine, {"python/Lib/site-packages/torch/mod.py": b"# src"})
        self.assertTrue(rules.engine_skip_reason(
            "python/Lib/site-packages/torch/__pycache__/a.cpython-312.pyc",
            engine))
        # .pyc рядом с .py — байткод, не нужный в поставке
        self.assertTrue(rules.engine_skip_reason(
            "python/Lib/site-packages/torch/mod.pyc", engine))

    def test_5b_pyc_without_source_kept(self):
        self.assertEqual(rules.engine_skip_reason(
            "python/Lib/site-packages/torch/compiled/module.pyc",
            self.engine()), "")

    def test_6_test_dirs_excluded(self):
        engine = self.engine()
        for rel in ("python/Lib/site-packages/scipy/io/tests/data/test.wav",
                    "Lib/site-packages/joblib/test/data/a.npy",
                    "python/Lib/site-packages/joblib/test/data/a.npy",
                    "python/Lib/test/audiodata/pluck-pcm8.wav",
                    "Lib/site-packages/matplotlib/mpl-data/sample_data/eeg.dat",
                    "python/Doc/html/index.html",
                    "python/include/Python.h",
                    "python/libs/python312.lib",
                    "Lib/site-packages/onnxruntime/datasets/x.onnx"):
            self.assertTrue(rules.engine_skip_reason(rel, engine), rel)

    def test_7_dll_and_runtime_kept(self):
        engine = self.engine()
        kept = {rel for _p, rel in rules.iter_engine_files(engine)}
        self.assertIn("python/Lib/site-packages/torch/lib/cudnn.dll", kept)
        self.assertIn("python/python.exe", kept)
        self.assertEqual(rules.check_engine_required(kept), [])
        self.assertEqual(
            [p for p in kept if p.endswith(".onnx")],
            ["Lib/site-packages/faster_whisper/assets/silero_vad_v6.onnx"])

    def test_8_unknown_binary_not_skipped(self):
        self.assertEqual(rules.engine_skip_reason(
            "python/Lib/site-packages/mystery/unknown.dat",
            self.engine()), "")

    def test_9_zip_composition_matches_rules(self):
        engine = self.engine()
        entries = list(rules.iter_engine_files(engine))
        archive = os.path.join(self.tmp, "engine.zip")
        count, size = build_kit.zip_tree(archive, engine, "engine",
                                         entries=entries)
        self.assertEqual(count, len(entries))
        with zipfile.ZipFile(archive) as zf:
            names = [n[len("engine/"):] for n in zf.namelist()]
        expected = {rel for _p, rel in entries}
        self.assertEqual(set(names), expected)
        self.assertFalse([n for n in names if "/tests/" in n])
        self.assertFalse([n for n in names if "__pycache__" in n])
        self.assertIn("python/python.exe", names)
        self.assertIn("Lib/site-packages/faster_whisper/assets/"
                      "silero_vad_v6.onnx", names)
        # librosa читает .pyi через lazy_loader — стабы обязаны остаться
        self.assertIn("Lib/site-packages/librosa/__init__.pyi", names)

    def test_10_rebuild_is_reproducible(self):
        engine = self.engine()
        names = []
        for index in (1, 2):
            archive = os.path.join(self.tmp, f"e{index}.zip")
            entries = list(rules.iter_engine_files(engine))
            build_kit.zip_tree(archive, engine, "engine", entries=entries)
            with zipfile.ZipFile(archive) as zf:
                names.append([(i.filename, i.file_size, i.CRC)
                              for i in zf.infolist()])
        self.assertEqual(names[0], names[1])

    def test_12_stale_archive_rejected_on_reuse(self):
        """Архив, собранный старыми правилами, не переиспользуется."""
        engine = self.engine()
        archive = os.path.join(self.tmp, "old.zip")
        with zipfile.ZipFile(archive, "w") as zf:
            for rel in ("engine/python/python.exe",
                        "engine/python/Lib/test/audiodata/pluck-pcm8.wav"):
                path = os.path.join(engine, *rel.split("/")[1:])
                if os.path.isfile(path):
                    zf.write(path, rel)
        with self.assertRaises(SystemExit) as ctx:
            build_kit.verify_engine_zip(archive, engine)
        self.assertIn("старым правилам", str(ctx.exception))

    def test_12b_filtered_archive_passes_reuse_check(self):
        engine = self.engine()
        archive = os.path.join(self.tmp, "good.zip")
        entries = list(rules.iter_engine_files(engine))
        build_kit.zip_tree(archive, engine, "engine", entries=entries)
        build_kit.verify_engine_zip(archive, engine)

    def test_materialize_engine_uses_rules(self):
        import build_installer
        engine = self.engine()
        dst = os.path.join(self.tmp, "payload-engine")
        count = build_installer.materialize_engine(engine, dst)
        self.assertEqual(count, len(list(rules.iter_engine_files(engine))))
        self.assertFalse(os.path.exists(os.path.join(
            dst, "python", "Lib", "test")))
        self.assertTrue(os.path.isfile(os.path.join(
            dst, "python", "python.exe")))


class PackagingGateTest(unittest.TestCase):
    """Гейт продолжает блокировать то, что не подтверждено (сценарий 12)."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = self._tmp.name

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_gate_blocks_xtts_fixture_even_outside_tools_dir(self):
        import commercial_profile as cp
        path = os.path.join(self.tmp, "app", "_internal", "tools",
                            "fixtures", "outgoing_ru.wav")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as fh:
            fh.write(b"RIFF....WAVE")
        profile = cp.load_profile(cp.PRODUCTION_PROFILE)
        ok, errors = cp.check_bundle(profile, self.tmp)
        self.assertFalse(ok)
        self.assertTrue(any("unknown voice resource" in e
                            for e in errors), errors)


if __name__ == "__main__":
    unittest.main()
