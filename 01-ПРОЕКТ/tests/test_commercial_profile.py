"""Регрессионные тесты машинно-читаемого Commercial Release Profile и Release Gate."""

import hashlib
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import commercial_profile as cp  # noqa: E402
import ci_release_gate as gate  # noqa: E402


def _write_json(path, data):
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)


def _base_component(**overrides):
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
        "checked_at": "2026-12-04",
    }
    comp.update(overrides)
    return comp


def _profile(components):
    return {"schema_version": 1, "profile": "commercial", "components": components}


class TestCommercialProfileValidator(unittest.TestCase):
    def test_1_approved_component_valid(self):
        prof = _profile([_base_component()])
        ok, errs = cp.validate_profile(prof)
        self.assertTrue(ok, errs)

    def test_2_missing_weights_license(self):
        comp = _base_component(weights_license="")
        prof = _profile([comp])
        ok, errs = cp.validate_profile(prof)
        self.assertFalse(ok)
        self.assertTrue(any("weights_license" in e for e in errs))

    def test_11_duplicate_ids(self):
        c1 = _base_component(id="dup")
        c2 = _base_component(id="dup")
        prof = _profile([c1, c2])
        ok, errs = cp.validate_profile(prof)
        self.assertFalse(ok)
        self.assertTrue(any("duplicate" in e for e in errs))

    def test_12_corrupted_profile(self):
        # повреждённый JSON
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "bad.json")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("{ not json")
            with self.assertRaises(Exception):
                cp.load_profile(path)
        # неправильная структура
        ok, errs = cp.validate_profile({"foo": "bar"})
        self.assertFalse(ok)

    def test_revision_required_for_tts_engine(self):
        comp = _base_component(id="eng", type="tts_engine", revision=None,
                               status="APPROVED")
        prof = _profile([comp])
        ok, errs = cp.validate_profile(prof)
        self.assertFalse(ok)
        self.assertTrue(any("revision" in e for e in errs))

    def test_status_consistency_blocked(self):
        comp = _base_component(id="blk", status="BLOCKED",
                               commercial_use="allowed",
                               redistribution="allowed",
                               weights_license="CPML")
        prof = _profile([comp])
        ok, errs = cp.validate_profile(prof)
        self.assertFalse(ok)

    def test_conditional_requires_conditions(self):
        comp = _base_component(id="cond", status="CONDITIONAL",
                               commercial_use="conditional",
                               conditions=None)
        prof = _profile([comp])
        ok, errs = cp.validate_profile(prof)
        self.assertFalse(ok)


class TestCommercialBundle(unittest.TestCase):
    def _make_bundle(self, files):
        d = tempfile.mkdtemp()
        for rel, content in files.items():
            path = os.path.join(d, rel.replace("/", os.sep))
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "wb") as fh:
                fh.write(content)
        return d

    def test_6_blocked_component_xtts(self):
        d = self._make_bundle({"_internal/xtts/model.pth": b"x" * 1024})
        prof = _profile([_base_component()])
        ok, errs = cp.check_bundle(prof, d)
        self.assertFalse(ok)
        self.assertTrue(any("BLOCKED" in e or "XTTS" in e for e in errs))

    def test_7_unverified_component(self):
        comp = _base_component(id="uv", status="UNVERIFIED",
                               commercial_use="unverified",
                               redistribution="unverified",
                               weights_license="UNVERIFIED")
        prof = _profile([comp])
        # bundle contains a wav matching bundle_paths
        comp["bundle_paths"] = ["voices/prompts/prompt_01.wav"]
        prof = _profile([comp])
        d = self._make_bundle({"voices/prompts/prompt_01.wav": b"RIFF"})
        ok, errs = cp.check_bundle(prof, d)
        self.assertFalse(ok)

    def test_8_research_only_piper(self):
        d = self._make_bundle({"engine/piper/model.onnx": b"x" * 1024})
        prof = _profile([_base_component()])
        ok, errs = cp.check_bundle(prof, d)
        self.assertFalse(ok)
        self.assertTrue(any("Piper" in e or "RESEARCH_ONLY" in e for e in errs))

    def test_5_unknown_component_in_bundle(self):
        d = self._make_bundle({"random/unknown.bin": b"x" * 1024})
        prof = _profile([_base_component()])
        ok, errs = cp.check_bundle(prof, d)
        self.assertFalse(ok)
        self.assertTrue(any("unknown binary" in e for e in errs))

    def test_14_unaccounted_voice_resource(self):
        d = self._make_bundle({"voices/prompts/extra.wav": b"RIFF"})
        prof = _profile([_base_component()])
        ok, errs = cp.check_bundle(prof, d)
        self.assertFalse(ok)
        self.assertTrue(any("unknown voice resource" in e for e in errs))

    def test_15_unaccounted_model(self):
        d = self._make_bundle({"models--foo--bar/snapshots/x/model.bin": b"x"})
        prof = _profile([_base_component()])
        ok, errs = cp.check_bundle(prof, d)
        self.assertFalse(ok)

    def test_4_sha256_mismatch(self):
        comp = _base_component(id="v", bundle_paths=["voices/prompts/ok.wav"],
                               sha256="0" * 64, status="APPROVED")
        prof = _profile([comp])
        d = self._make_bundle({"voices/prompts/ok.wav": b"hello"})
        ok, errs = cp.check_bundle(prof, d)
        self.assertFalse(ok)
        self.assertTrue(any("sha256 mismatch" in e for e in errs))

    def test_3_revision_mismatch_via_validator(self):
        # tts_engine без ревизии блокируется валидатором
        comp = _base_component(id="eng", type="tts_engine", revision="",
                               status="APPROVED", commercial_use="allowed",
                               redistribution="allowed")
        prof = _profile([comp])
        ok, errs = cp.validate_profile(prof)
        self.assertFalse(ok)

    def test_9_conditional_without_verification(self):
        comp = _base_component(id="cond", status="CONDITIONAL",
                               commercial_use="conditional",
                               conditions=["attribution"],
                               conditions_verified=False,
                               bundle_paths=["voices/prompts/cond.wav"])
        prof = _profile([comp])
        d = self._make_bundle({"voices/prompts/cond.wav": b"RIFF"})
        ok, errs = cp.check_bundle(prof, d)
        self.assertFalse(ok)
        self.assertTrue(any("CONDITIONAL" in e for e in errs))

    def test_10_conditional_with_verification(self):
        # Sprint 9: булев флаг больше не заменяет доказательства — нужны
        # записи с путём к проверяемому документу, датой и результатом.
        d = self._make_bundle({"voices/prompts/cond.wav": b"RIFF"})
        evidence = os.path.join(d, "evidence.md")
        with open(evidence, "w", encoding="utf-8") as fh:
            fh.write("attribution reviewed")
        comp = _base_component(
            id="cond", status="CONDITIONAL", commercial_use="conditional",
            conditions=[{"id": "attribution", "evidence": evidence,
                         "verified_at": "2026-12-05", "result": "pass"}],
            conditions_verified=True, sha256=hashlib.sha256(b"RIFF").hexdigest(),
            bundle_paths=["voices/prompts/cond.wav"])
        prof = _profile([comp])
        ok, errs = cp.check_bundle(prof, d)
        self.assertTrue(ok, errs)

    def test_conditional_with_invalid_result_blocks(self):
        d = self._make_bundle({"voices/prompts/cond.wav": b"RIFF"})
        evidence = os.path.join(d, "evidence.md")
        with open(evidence, "w", encoding="utf-8") as fh:
            fh.write("attribution reviewed")
        comp = _base_component(
            id="cond", status="CONDITIONAL", commercial_use="conditional",
            conditions=[{"id": "attribution", "evidence": evidence,
                         "verified_at": "2026-12-05", "result": "fail"}],
            conditions_verified=True, sha256=hashlib.sha256(b"RIFF").hexdigest(),
            bundle_paths=["voices/prompts/cond.wav"])
        prof = _profile([comp])
        ok, errs = cp.check_bundle(prof, d)
        self.assertFalse(ok)
        self.assertTrue(any("result" in e.lower() or "pass" in e.lower()
                        for e in errs), errs)

    def test_16_conditional_with_declared_flag_only_still_blocked(self):
        comp = _base_component(
            id="cond", status="CONDITIONAL", commercial_use="conditional",
            conditions=["attribution"], conditions_verified=True,
            bundle_paths=["voices/prompts/cond.wav"])
        prof = _profile([comp])
        d = self._make_bundle({"voices/prompts/cond.wav": b"RIFF"})
        ok, errs = cp.check_bundle(prof, d)
        self.assertFalse(ok)
        self.assertTrue(any("evidence" in e.lower() for e in errs), errs)

    def test_approved_pass(self):
        content = b"hello"
        sha = hashlib.sha256(content).hexdigest()
        comp = _base_component(id="v", bundle_paths=["voices/prompts/ok.wav"],
                               sha256=sha, status="APPROVED")
        prof = _profile([comp])
        d = self._make_bundle({"voices/prompts/ok.wav": content})
        ok, errs = cp.check_bundle(prof, d)
        self.assertTrue(ok, errs)

    def test_empty_bundle_passes(self):
        d = self._make_bundle({})
        prof = _profile([_base_component()])
        ok, errs = cp.check_bundle(prof, d)
        self.assertTrue(ok, errs)


class TestReleaseGateBypass(unittest.TestCase):
    def test_13_bypass_attempt_policy_only_without_commercial(self):
        # Обычный policy-only запуск не включает commercial checks
        checks = gate.run("", policy_only=True)
        ids = [c.id for c in checks]
        self.assertNotIn("commercial-profile", ids)
        self.assertNotIn("commercial-bundle", ids)
        # commercial flag включает проверку профиля
        checks2 = gate.run("", policy_only=True, commercial=True)
        ids2 = [c.id for c in checks2]
        self.assertIn("commercial-profile", ids2)


if __name__ == "__main__":
    unittest.main()
