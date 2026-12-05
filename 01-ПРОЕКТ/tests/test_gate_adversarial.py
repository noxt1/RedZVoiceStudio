"""Adversarial-регрессия Commercial Release Gate (Sprint 9).

Покрывает обходы, найденные в Sprint 8: отсутствие гейта в сборке, подмену
профиля, содержимое архивов, переименованные веса, самодекларацию CONDITIONAL,
отсутствующий SHA-256 и структуру ZIP.

Каждый тест работает в системном temp и не трогает production-профиль,
исходные модели, XTTS, WAV и каталог глубокого аудита.
"""

import hashlib
import os
import sys
import tempfile
import unittest
import zipfile
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import archive_inventory as ai  # noqa: E402
import build_installer  # noqa: E402
import build_kit  # noqa: E402
import ci_release_gate as gate  # noqa: E402
import commercial_profile as cp  # noqa: E402


# ---------------------------------------------------------------------------
# Помощники
# ---------------------------------------------------------------------------
def sha256(data):
    return hashlib.sha256(data).hexdigest()


def make_files(root, files):
    for rel, content in files.items():
        path = os.path.join(root, rel.replace("/", os.sep))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as fh:
            fh.write(content)


def make_zip(path, entries):
    with zipfile.ZipFile(path, "w") as zf:
        for name, data in entries:
            zf.writestr(name, data)


def component(**overrides):
    comp = {
        "id": "comp-1",
        "name": "Component",
        "type": "voice_resource",
        "source_repo": "test/test",
        "revision": None,
        "weights_id": "res",
        "sha256": None,
        "code_license": "MIT",
        "weights_license": "MIT",
        "commercial_use": "allowed",
        "redistribution": "allowed",
        "third_party_executable_code": False,
        "attribution": "none",
        "status": "APPROVED",
        "conditions": [],
        "conditions_verified": False,
        "bundle_paths": [],
        "evidence_url": "test",
        "checked_at": "2026-12-05",
    }
    comp.update(overrides)
    return comp


def profile(components):
    return {"schema_version": 1, "profile": "commercial",
            "components": components}


def evidence(root, name="evidence.md", text="reviewed"):
    path = os.path.join(root, name)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)
    return path


def approved_wav(root, rel="voices/prompts/prompt_01.wav", payload=b"RIFFxxxx"):
    make_files(root, {rel: payload})
    return component(id="wav", bundle_paths=["voices/prompts/prompt_*.wav"],
                     sha256=sha256(payload))


class TempCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = self._tmp.name

    def tearDown(self):
        self._tmp.cleanup()

    def bundle(self, name="bundle"):
        path = os.path.join(self.tmp, name)
        os.makedirs(path, exist_ok=True)
        return path


# ---------------------------------------------------------------------------
# P0: защита производственного профиля (сценарии 3-5, 26)
# ---------------------------------------------------------------------------
class ProfileIntegrityTests(TempCase):
    def test_3_profile_flag_cannot_replace_production(self):
        fake = os.path.join(self.tmp, "fake.json")
        make_files(self.tmp, {"fake.json": b'{"schema_version":1}'})
        code = gate.main(["--commercial", "--bundle", self.bundle(),
                          "--profile", fake])
        self.assertEqual(code, 2)

    def test_3_profile_flag_allowed_only_in_isolated_tests(self):
        with self.assertRaises(PermissionError):
            gate._profile_path("/tmp/evil.json", False)
        self.assertTrue(gate._profile_path("/tmp/evil.json", True))

    def test_4_missing_production_profile_blocks(self):
        ok, errors = cp.verify_production_profile(
            os.path.join(self.tmp, "absent.json"))
        self.assertFalse(ok)
        self.assertFalse(errors == [])

    def test_5_modified_production_profile_blocks(self):
        copy = os.path.join(self.tmp, "profile.json")
        with open(cp.PRODUCTION_PROFILE, "rb") as src, \
                open(copy, "wb") as dst:
            dst.write(src.read())
        with open(copy, "ab") as fh:
            fh.write(b"\n")
        ok, errors = cp.verify_production_profile(copy)
        self.assertFalse(ok)
        self.assertTrue(any("production profile" in e for e in errors),
                        errors)
        # И сам производственный файл не совпадает с изменённой копией.
        self.assertNotEqual(cp.profile_sha256(copy),
                            cp.profile_sha256(cp.PRODUCTION_PROFILE))

    def test_26_test_profile_does_not_pass_commercial_gate(self):
        # Копия production-профиля с APPROVED-заменой статусов не может быть
        # передана гейту: путь запрещён без тестового флага.
        copy = os.path.join(self.tmp, "profile.json")
        with open(cp.PRODUCTION_PROFILE, encoding="utf-8") as fh:
            data = fh.read()
        with open(copy, "w", encoding="utf-8") as fh:
            fh.write(data.replace('"UNVERIFIED"', '"APPROVED"'))
        code = gate.main(["--commercial", "--bundle", self.bundle(),
                          "--profile", copy])
        self.assertEqual(code, 2)
        chk = gate.check_commercial_profile(copy, unsafe_test_profile=False)
        self.assertFalse(chk.ok)

    def test_production_profile_structure_is_valid(self):
        loaded = cp.load_profile(cp.PRODUCTION_PROFILE)
        ok, errors = cp.validate_profile(loaded)
        self.assertTrue(ok, errors)
        ok, errors = cp.verify_production_profile()
        self.assertTrue(ok, errors)

    def test_production_profile_bundle_is_blocked(self):
        # ТЗ: текущий профиль обязан оставаться BLOCKED.
        loaded = cp.load_profile(cp.PRODUCTION_PROFILE)
        ok, errors = cp.check_bundle(loaded, self.bundle())
        self.assertFalse(ok)
        joined = " ".join(errors)
        self.assertIn("xtts-v2", joined)
        self.assertIn("voice-prompts-legacy-18wav", joined)


# ---------------------------------------------------------------------------
# P1: статусы, ревизии, SHA-256, CONDITIONAL (сценарии 6, 12-17)
# ---------------------------------------------------------------------------
class StatusTests(TempCase):
    def test_6_unverified_wav_in_root_blocks(self):
        root = self.bundle()
        make_files(root, {"voices/prompts/prompt_01.wav": b"RIFF"})
        comp = component(id="legacy", status="UNVERIFIED",
                         commercial_use="unverified",
                         redistribution="unverified",
                         weights_license="UNVERIFIED",
                         bundle_paths=["voices/prompts/prompt_*.wav"])
        ok, errors = cp.check_bundle(profile([comp]), root)
        self.assertFalse(ok)
        self.assertTrue(any("legacy" in e for e in errors), errors)

    def test_13_missing_sha256_blocks(self):
        root = self.bundle()
        comp = approved_wav(root)
        comp["sha256"] = None
        ok, errors = cp.check_bundle(profile([comp]), root)
        self.assertFalse(ok)
        self.assertTrue(any("missing sha256" in e for e in errors), errors)

    def test_12_sha256_mismatch_blocks(self):
        root = self.bundle()
        comp = approved_wav(root)
        comp["sha256"] = "0" * 64
        ok, errors = cp.check_bundle(profile([comp]), root)
        self.assertFalse(ok)
        self.assertTrue(any("sha256 mismatch" in e for e in errors), errors)

    def test_14_floating_revision_rejected(self):
        comp = component(id="eng", type="tts_engine", revision="main")
        ok, errors = cp.validate_profile(profile([comp]))
        self.assertFalse(ok)
        self.assertTrue(any("floating" in e for e in errors), errors)

    def test_14_arbitrary_revision_rejected(self):
        comp = component(id="eng", type="tts_engine", revision="v2-latest")
        ok, errors = cp.validate_profile(profile([comp]))
        self.assertFalse(ok)
        self.assertTrue(any("pinned commit" in e for e in errors), errors)

    def test_15_conditional_without_evidence_blocks(self):
        root = self.bundle()
        comp = approved_wav(root)
        comp.update(id="cond", status="CONDITIONAL",
                    commercial_use="conditional",
                    conditions=["attribution"], conditions_verified=False)
        ok, errors = cp.check_bundle(profile([comp]), root)
        self.assertFalse(ok)

    def test_16_conditional_with_partial_evidence_blocks(self):
        root = self.bundle()
        comp = approved_wav(root)
        doc = evidence(root)
        comp.update(
            id="cond", status="CONDITIONAL", commercial_use="conditional",
            conditions_verified=True,
            conditions=[
                {"id": "attribution", "evidence": doc,
                 "verified_at": "2026-12-05", "result": "pass"},
                {"id": "review_remote_code", "evidence": "",
                 "verified_at": "", "result": "pass"},
            ])
        ok, errors = cp.check_bundle(profile([comp]), root)
        self.assertFalse(ok)
        self.assertTrue(any("evidence" in e.lower() for e in errors), errors)

    def test_16b_conditional_with_missing_evidence_file_blocks(self):
        root = self.bundle()
        comp = approved_wav(root)
        comp.update(
            id="cond", status="CONDITIONAL", commercial_use="conditional",
            conditions_verified=True,
            conditions=[{"id": "attribution",
                         "evidence": os.path.join(root, "absent.md"),
                         "verified_at": "2026-12-05", "result": "pass"}])
        ok, errors = cp.check_bundle(profile([comp]), root)
        self.assertFalse(ok)

    def test_conditional_flag_only_rejected_by_validator(self):
        comp = component(id="cond", status="CONDITIONAL",
                         commercial_use="conditional",
                         conditions=["attribution"],
                         conditions_verified=True)
        ok, errors = cp.validate_profile(profile([comp]))
        self.assertFalse(ok)
        self.assertTrue(any("evidence records" in e for e in errors), errors)


# ---------------------------------------------------------------------------
# P0: содержимое архивов (сценарии 7-11, 17-21)
# ---------------------------------------------------------------------------
class ArchiveTests(TempCase):
    def _app_zip(self, entries):
        root = self.bundle()
        path = os.path.join(root, "app.zip")
        make_zip(path, entries)
        return root, path

    def test_7_unverified_wav_inside_app_zip_blocks(self):
        root, _ = self._app_zip([
            ("app/voices/prompts/prompt_01.wav", b"RIFF")])
        comp = component(id="legacy", status="UNVERIFIED",
                         commercial_use="unverified",
                         redistribution="unverified",
                         weights_license="UNVERIFIED",
                         bundle_paths=["voices/prompts/prompt_*.wav"])
        ok, errors = cp.check_bundle(profile([comp]), root)
        self.assertFalse(ok)
        self.assertTrue(any("app.zip" in e for e in errors), errors)

    def test_7b_approved_wav_inside_app_zip_passes(self):
        payload = b"RIFFdata"
        root, _ = self._app_zip([
            ("app/voices/prompts/prompt_01.wav", payload)])
        comp = component(id="wav",
                         bundle_paths=["voices/prompts/prompt_*.wav"],
                         sha256=sha256(payload))
        ok, errors = cp.check_bundle(profile([comp]), root)
        self.assertTrue(ok, errors)

    def test_8_xtts_inside_engine_zip_blocks(self):
        root = self.bundle()
        make_zip(os.path.join(root, "engine.zip"),
                 [("engine/models--tts-hub--XTTS-v2/model.pth", b"x" * 64)])
        ok, errors = cp.check_bundle(profile([component()]), root)
        self.assertFalse(ok)
        self.assertTrue(any("XTTS" in e or "BLOCKED" in e for e in errors),
                        errors)

    def test_9_piper_inside_nested_zip_blocks(self):
        inner = os.path.join(self.tmp, "inner.zip")
        make_zip(inner, [("piper/es_MX.onnx", b"x" * 64)])
        with open(inner, "rb") as fh:
            data = fh.read()
        root = self.bundle()
        make_zip(os.path.join(root, "engine.zip"),
                 [("engine/voices.zip", data)])
        ok, errors = cp.check_bundle(profile([component()]), root)
        self.assertFalse(ok)
        self.assertTrue(any("Piper" in e or "RESEARCH_ONLY" in e
                            for e in errors), errors)

    def test_10_unknown_binary_inside_app_zip_blocks(self):
        root, _ = self._app_zip([("app/data/neutral.dat", b"\x00\x01" * 512)])
        ok, errors = cp.check_bundle(profile([component()]), root)
        self.assertFalse(ok)
        self.assertTrue(any("unknown" in e for e in errors), errors)

    def test_11_unknown_binary_inside_engine_zip_blocks(self):
        root = self.bundle()
        make_zip(os.path.join(root, "engine.zip"),
                 [("engine/Lib/site-packages/custom/weights.ckpt2",
                   b"\x00\x01" * 512)])
        ok, errors = cp.check_bundle(profile([component()]), root)
        self.assertFalse(ok)
        self.assertTrue(any("weights.ckpt2" in e for e in errors), errors)

    def test_17_model_renamed_to_dat_blocks(self):
        root = self.bundle()
        make_files(root, {"voices/model.dat": b"\x00\x02" * 1024})
        ok, errors = cp.check_bundle(profile([component()]), root)
        self.assertFalse(ok)
        self.assertTrue(any("model.dat" in e for e in errors), errors)

    def test_18_zip_traversal_blocks(self):
        root, _ = self._app_zip([("../escape.txt", b"x")])
        ok, errors = cp.check_bundle(profile([component()]), root)
        self.assertFalse(ok)
        self.assertTrue(any("../" in e for e in errors), errors)

    def test_19_zip_absolute_path_blocks(self):
        root, _ = self._app_zip([("/abs/evil.txt", b"x")])
        ok, errors = cp.check_bundle(profile([component()]), root)
        self.assertFalse(ok)
        self.assertTrue(any("абсолютный" in e for e in errors), errors)

    def test_20_zip_duplicate_paths_block(self):
        root = self.bundle()
        path = os.path.join(root, "app.zip")
        with zipfile.ZipFile(path, "w") as zf:
            zf.writestr("app/readme.txt", b"one")
            zf.writestr("app/readme.txt", b"two")
        ok, errors = cp.check_bundle(profile([component()]), root)
        self.assertFalse(ok)
        self.assertTrue(any("дублирующийся" in e for e in errors), errors)

    def test_21_corrupted_zip_blocks(self):
        root = self.bundle()
        make_files(root, {"app.zip": b"PK\x03\x04 not a zip"})
        ok, errors = cp.check_bundle(profile([component()]), root)
        self.assertFalse(ok)
        self.assertTrue(any("поврежд" in e for e in errors), errors)

    def test_zip_symlink_and_encrypted_flags_block(self):
        root = self.bundle()
        path = os.path.join(root, "app.zip")
        with zipfile.ZipFile(path, "w") as zf:
            info = zipfile.ZipInfo("app/link")
            info.external_attr = (0o120777 << 16)
            zf.writestr(info, b"target")
        ok, errors = cp.check_bundle(profile([component()]), root)
        self.assertFalse(ok)
        self.assertTrue(any("symlink" in e for e in errors), errors)

    def test_unaccounted_component_in_bundle_not_manifest(self):
        # Компонент есть в bundle и отсутствует в профиле/манифесте.
        root = self.bundle()
        make_files(root, {"engine/tts/extra_model.safetensors": b"\x00" * 64})
        ok, errors = cp.check_bundle(profile([component()]), root)
        self.assertFalse(ok)
        self.assertTrue(any("extra_model" in e for e in errors), errors)

    def test_depth_limit_blocks_deeper_nesting(self):
        inner = os.path.join(self.tmp, "a.zip")
        make_zip(inner, [("deep.bin", b"\x00")])
        mid = os.path.join(self.tmp, "b.zip")
        with open(inner, "rb") as fh:
            make_zip(mid, [("a.zip", fh.read())])
        with open(mid, "rb") as fh:
            data = fh.read()
        root = self.bundle()
        make_zip(os.path.join(root, "engine.zip"), [("engine/b.zip", data)])
        inv = ai.inspect(root, max_depth=1)
        self.assertTrue(any("глубже" in p for p in inv.problems),
                        inv.problems)


# ---------------------------------------------------------------------------
# P0: установщик (сценарии 22, 23) + положительная сверка
# ---------------------------------------------------------------------------
class InstallerTests(TempCase):
    def test_22_unsupported_installer_blocks(self):
        payload = self.bundle("payload")
        make_files(payload, {"app/Auraloom.exe": b"MZ"})
        installer = os.path.join(self.tmp, "setup.exe")
        with open(installer, "wb") as fh:
            fh.write(b"MZ" + b"\x00" * 512)
        ok, errors = cp.check_installer(
            profile([component()]), installer, payload)
        self.assertFalse(ok)
        self.assertTrue(any("контейнер" in e for e in errors), errors)

    def test_23_installer_without_7zip_blocks(self):
        payload = self.bundle("payload")
        make_files(payload, {"app/Auraloom.exe": b"MZ"})
        installer = os.path.join(self.tmp, "setup.exe")
        with open(installer, "wb") as fh:
            fh.write(b"MZ" + b"\x00" * 128 + ai.SEVEN_ZIP_SIGNATURE + b"\x00")
        with mock.patch.object(ai, "find_seven_zip", return_value=""):
            ok, errors = cp.check_installer(
                profile([component()]), installer, payload)
        self.assertFalse(ok)
        self.assertTrue(any("7-Zip" in e or "не удалось проверить" in e
                            for e in errors), errors)

    def test_installer_matching_payload_passes(self):
        payload = self.bundle("payload")
        make_files(payload, {"app/Auraloom.exe": b"MZ",
                             "app/readme.txt": b"hello"})
        installer = os.path.join(self.tmp, "setup.zip")
        make_zip(installer, [("app/Auraloom.exe", b"MZ"),
                             ("app/readme.txt", b"hello")])
        ok, errors = cp.check_installer(
            profile([component()]), installer, payload)
        self.assertTrue(ok, errors)

    def test_installer_extra_file_blocks(self):
        payload = self.bundle("payload")
        make_files(payload, {"app/Auraloom.exe": b"MZ"})
        installer = os.path.join(self.tmp, "setup.zip")
        make_zip(installer, [("app/Auraloom.exe", b"MZ"),
                             ("app/voices/prompts/prompt_01.wav", b"RIFF")])
        ok, errors = cp.check_installer(
            profile([component()]), installer, payload)
        self.assertFalse(ok)
        self.assertTrue(any("лишний" in e for e in errors), errors)


# ---------------------------------------------------------------------------
# P0/P1: сборочная цепочка (сценарии 1, 2, 25, 27)
# ---------------------------------------------------------------------------
class BuildChainTests(TempCase):
    def test_1_commercial_installer_build_runs_gate_and_stops(self):
        payload = os.path.join(self.tmp, "payload")
        make_files(payload, {"app/voices/prompts/prompt_01.wav": b"RIFF",
                             "app/Auraloom.exe": b"MZ",
                             "setup.exe": b"MZ", "Uninstall.exe": b"MZ"})
        with self.assertRaises(build_installer.BuildError):
            build_installer.release_gate(payload, commercial=True)

    def test_27_gate_error_raises_before_sfx(self):
        payload = os.path.join(self.tmp, "payload")
        make_files(payload, {"app/voices/prompts/prompt_01.wav": b"RIFF"})
        with self.assertRaises(build_installer.BuildError):
            build_installer.release_gate(payload, commercial=True)

    def test_2_no_docs_cannot_skip_commercial_gate(self):
        calls = []
        self._run_kit(["--no-docs"], calls)
        self.assertEqual(len(calls), 1)

    def test_2b_edition_commercial_runs_gate(self):
        calls = []
        self._run_kit(["--edition", "commercial"], calls)
        self.assertEqual(len(calls), 1)

    def test_2c_test_edition_does_not_require_gate(self):
        calls = []
        self._run_kit([], calls)
        self.assertEqual(calls, [])

    def _run_kit(self, extra, calls):
        bundle = os.path.join(self.tmp, "bundle")
        make_files(bundle, {"Auraloom.exe": b"MZ"})
        out = os.path.join(self.tmp, "kit")
        os.makedirs(out, exist_ok=True)

        def fake_payload(bundle_path, out_dir, version, reuse_from="",
                         edition="Test"):
            os.makedirs(os.path.join(out_dir, "payload"), exist_ok=True)
            return {"version": version, "required_space": 0,
                    "edition": edition}

        with mock.patch.object(build_kit, "build_payload", fake_payload), \
                mock.patch.object(build_kit, "build_setup",
                                  lambda d: os.path.join(d, "Setup.exe")), \
                mock.patch.object(build_kit, "copy_tester_docs",
                                  lambda d: None), \
                mock.patch.object(build_kit, "write_kit_checksums",
                                  lambda d, m: ""), \
                mock.patch.object(build_kit, "commercial_gate",
                                  lambda target: calls.append(target)):
            code = build_kit.main(["--bundle", bundle, "--ephemeral", out,
                                   "--skip-setup", *extra])
        self.assertEqual(code, 0)

    def test_25_research_build_still_works(self):
        root = self.bundle()
        make_files(root, {"steam_release.flag": b"steam",
                          "_internal/tools/check_xtts.py": b"# code"})
        checks = gate.run(root, policy_only=False)
        ids = [c.id for c in checks]
        self.assertNotIn("commercial-bundle", ids)
        self.assertTrue(all(c.ok for c in checks), [c.detail for c in checks])

    def test_cli_policy_only_commercial_profile_valid(self):
        code = gate.main(["--commercial", "--policy-only"])
        self.assertEqual(code, 0)


# ---------------------------------------------------------------------------
# Sprint 10: классификация архивов и связь профиля с инвентарём
# ---------------------------------------------------------------------------
class InventorySprint10Tests(TempCase):
    class _Entry:
        """Минимальная запись для classify(): путь и первые байты."""

        def __init__(self, path, head=b"PK\x03\x04"):
            self.path = path
            self.container = ""
            self.size = len(head)
            self._head = head

        def head(self):
            return self._head

    def _component(self, cid):
        loaded = cp.load_profile(cp.PRODUCTION_PROFILE)
        return {c["id"]: c for c in loaded["components"]}[cid]

    def test_wheel_and_egg_are_not_model_weights(self):
        # .whl/.egg/.tar.gz — архивы дистрибутивов, а не веса (Sprint 9 их
        # ошибочно относил к model_weights из-за ZIP-сигнатуры).
        for name in ("pip-25.0-py3-none-any.whl",
                     "python_dotenv-1.0.1-py3-none-any.egg",
                     "archive.tar.gz"):
            entry = self._Entry("engine/Lib/test/" + name)
            self.assertNotIn(cp.classify(entry), cp.CONTROLLED_CATEGORIES,
                             name)

    def test_zip_payload_with_dat_extension_is_still_weights(self):
        # Переименование чекпойнта в .dat не должно обходить проверку.
        self.assertEqual(
            cp.classify(self._Entry("app/_internal/xtts/model.dat")),
            "model_weights")

    def test_profile_links_silero_with_hash_and_unverified_status(self):
        comp = self._component("silero-vad-v6")
        self.assertEqual(comp["status"], "UNVERIFIED")
        self.assertEqual(len(comp["sha256"]), 64)
        self.assertFalse(comp["conditions_verified"])
        self.assertNotEqual(comp["weights_license"], "MIT")
        self.assertEqual(comp["weights_license"], "UNVERIFIED")
        self.assertEqual(comp["code_license"], "MIT")

    def test_silero_paths_resolve_to_single_component(self):
        comp = self._component("silero-vad-v6")
        for raw in (
                "engine/Lib/site-packages/faster_whisper/assets/"
                "silero_vad_v6.onnx",
                "app/engine/Lib/site-packages/faster_whisper/assets/"
                "silero_vad_v6.onnx"):
            ids = [c["id"] for c in cp._covering([comp], self._Entry(raw))]
            self.assertEqual(ids, ["silero-vad-v6"], raw)

    def test_xtts_fixture_blocks_bundle(self):
        root = self.bundle()
        make_files(root, {"tools/fixtures/outgoing_ru.wav": b"RIFF....WAVE"})
        ok, errors = cp.check_bundle(cp.load_profile(cp.PRODUCTION_PROFILE),
                                     root)
        self.assertFalse(ok)
        self.assertTrue(
            any("tools-fixture-outgoing-ru-wav" in e and "BLOCKED" in e
                for e in errors), errors)

    def test_identical_bytes_at_two_paths_are_checked_separately(self):
        root = self.bundle()
        data = b"ID3\x03\x00\x00\x00\x00\x00\x00"
        make_files(root, {"player/mp3/mx_01.mp3": data,
                          "player/mp3/mx_01_en.mp3": data})
        ok, errors = cp.check_bundle(cp.load_profile(cp.PRODUCTION_PROFILE),
                                     root)
        self.assertFalse(ok)
        for name in ("mx_01.mp3", "mx_01_en.mp3"):
            self.assertTrue(any(name in e for e in errors), (name, errors))

    def test_manifest_cannot_approve_component(self):
        root = self.bundle()
        make_files(root, {
            "tools/fixtures/outgoing_ru.wav": b"RIFF....WAVE",
            "payload/manifest.json": b'{"approved": true}',
            "manifest.json": b'{"commercial": true}',
        })
        ok, errors = cp.check_bundle(cp.load_profile(cp.PRODUCTION_PROFILE),
                                     root)
        self.assertFalse(ok)


if __name__ == "__main__":
    unittest.main()
