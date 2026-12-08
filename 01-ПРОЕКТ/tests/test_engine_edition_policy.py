"""Редакции Auraloom: XTTS и MOSS в commercial против research.

Единый allowlist живёт в tools/release_policy.py. Коммерческая редакция
определяется маркером Steam/`AURALOOM_EDITION=commercial`; по умолчанию
(dev/test) действует research. Принятие CPML не открывает XTTS в commercial,
а MOSS исключён из commercial решением D-03.
"""

from __future__ import annotations

import contextlib
import os
import sys
import tempfile
import unittest
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import build_kit  # noqa: E402
import commercial_profile as cp  # noqa: E402
import model_registry as mreg  # noqa: E402
import packaging_rules as rules  # noqa: E402
import release_policy as policy  # noqa: E402
import tts_backends as tb  # noqa: E402

_EDITION_ENV_KEYS = ("AURALOOM_EDITION", "AURALOOM_RELEASE",
                     "AURALOOM_CHANNEL", "AURALOOM_STEAM")


@contextlib.contextmanager
def edition(name: str):
    """Временно выставить редакцию, не задев остальное окружение."""
    old = {key: os.environ.get(key) for key in _EDITION_ENV_KEYS}
    try:
        for key in _EDITION_ENV_KEYS:
            os.environ.pop(key, None)
        if name == "steam":
            os.environ["AURALOOM_RELEASE"] = "steam"
        elif name:
            os.environ["AURALOOM_EDITION"] = name
        yield
    finally:
        for key, value in old.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


class EditionDetectionTests(unittest.TestCase):
    def test_default_is_research(self):
        with edition(""):
            self.assertEqual(policy.current_edition(), policy.RESEARCH)
            self.assertTrue(policy.is_research_edition())

    def test_commercial_env_and_steam_marker(self):
        with edition("commercial"):
            self.assertTrue(policy.is_commercial_edition())
            self.assertEqual(policy.release_label(), "commercial")
        with edition("steam"):
            self.assertTrue(policy.is_commercial_edition())
            self.assertEqual(policy.release_label(), "steam")

    def test_single_allowlist_source(self):
        self.assertEqual(policy.edition_engines(policy.COMMERCIAL),
                         policy.COMMERCIAL_ENGINES)
        for engine_id in policy.RESEARCH_ONLY_ENGINES:
            self.assertNotIn(engine_id, policy.COMMERCIAL_ENGINES)
            self.assertIn(engine_id, policy.EDITION_ENGINES[policy.RESEARCH])


class XttsEditionTests(unittest.TestCase):
    def test_xtts_forbidden_in_commercial(self):
        with tempfile.TemporaryDirectory() as tmp, edition("commercial"):
            self.assertFalse(policy.engine_allowed("xtts", tmp))
            self.assertEqual(policy.sanitize_engine("xtts", tmp),
                             policy.DEFAULT_ENGINE)

    def test_xtts_still_forbidden_with_cpml_acceptance(self):
        with tempfile.TemporaryDirectory() as tmp, edition("commercial"):
            policy.accept_cpml(tmp, method="test")
            try:
                self.assertTrue(policy.cpml_accepted(tmp))
                self.assertFalse(policy.engine_allowed("xtts", tmp))
                self.assertEqual(policy.sanitize_engine("xtts", tmp),
                                 policy.DEFAULT_ENGINE)
                with self.assertRaises(PermissionError):
                    tb.create("xtts")
                reason = policy.blocked_reason("xtts", tmp)
                self.assertIn("коммерческ", reason.lower())
            finally:
                policy.revoke_cpml(tmp)

    def test_steam_is_commercial(self):
        with tempfile.TemporaryDirectory() as tmp, edition("steam"):
            policy.accept_cpml(tmp, method="test")
            try:
                self.assertFalse(policy.engine_allowed("xtts", tmp))
            finally:
                policy.revoke_cpml(tmp)

    def test_runtime_bypass_blocked(self):
        """Прямое создание backend в обход create() не включает XTTS."""
        with edition("commercial"):
            backend = tb.XttsBackend()
            with self.assertRaises(PermissionError):
                backend.load("missing-reference.wav")

    def test_research_config_still_works(self):
        with tempfile.TemporaryDirectory() as tmp, edition("research"):
            old_ws = os.environ.get("AURALOOM_WORKSPACE")
            os.environ["AURALOOM_WORKSPACE"] = tmp
            policy.accept_cpml(tmp, method="test")
            try:
                self.assertTrue(policy.engine_allowed("xtts", tmp))
                self.assertEqual(policy.sanitize_engine("xtts", tmp), "xtts")
                self.assertEqual(type(tb.create("xtts")).__name__,
                                 "XttsBackend")
            finally:
                policy.revoke_cpml(tmp)
                if old_ws is None:
                    os.environ.pop("AURALOOM_WORKSPACE", None)
                else:
                    os.environ["AURALOOM_WORKSPACE"] = old_ws


class MossEditionTests(unittest.TestCase):
    def test_moss_forbidden_in_commercial(self):
        with tempfile.TemporaryDirectory() as tmp, edition("commercial"):
            self.assertFalse(policy.engine_allowed("moss-tts-realtime", tmp))
            self.assertEqual(
                policy.sanitize_engine("moss-tts-realtime", tmp),
                policy.DEFAULT_ENGINE)
            with self.assertRaises(PermissionError):
                tb.create("moss-tts-realtime")
            self.assertNotIn("moss-tts-realtime", tb.engine_ids())
            self.assertFalse(tb.model_installed("moss-tts-realtime"))

    def test_moss_runtime_bypass_blocked(self):
        with edition("commercial"):
            backend = tb.MossRealtimeBackend()
            with self.assertRaises(PermissionError):
                backend.load("missing-reference.wav")

    def test_moss_allowed_in_research(self):
        with tempfile.TemporaryDirectory() as tmp, edition("research"):
            self.assertTrue(policy.engine_allowed("moss-tts-realtime", tmp))
            self.assertIn("moss-tts-realtime", tb.engine_ids())
            self.assertEqual(type(tb.create("moss-tts-realtime")).__name__,
                             "MossRealtimeBackend")

    def test_model_manager_catalog_follows_edition(self):
        with edition("commercial"):
            ids = {m["id"] for m in mreg._tts_models()}
            self.assertNotIn("moss-tts-realtime", ids)
            self.assertIn("zonos3-mini", ids)
        with edition("research"):
            ids = {m["id"] for m in mreg._tts_models()}
            self.assertIn("moss-tts-realtime", ids)


class CommercialPackagingTests(unittest.TestCase):
    def _zip(self, root, out):
        build_kit.zip_tree(out, root, "app",
                           skip_if=rules.commercial_excluded)
        with zipfile.ZipFile(out) as zf:
            return {name.replace("\\", "/") for name in zf.namelist()}

    def test_xtts_and_moss_files_not_in_commercial_app_zip(self):
        with tempfile.TemporaryDirectory() as tmp:
            tree = {
                "tools/xtts_clone.py": "# xtts\n",
                "tools/moss_tts_worker.py": "# moss\n",
                "tools/live_translate.py": "# runtime\n",
                "tools/fixtures/outgoing_ru.wav": "RIFF",
            }
            for rel, text in tree.items():
                path = os.path.join(tmp, rel.replace("/", os.sep))
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write(text)
            names = self._zip(tmp, os.path.join(tmp, "app.zip"))
            self.assertIn("app/tools/live_translate.py", names)
            self.assertNotIn("app/tools/xtts_clone.py", names)
            self.assertNotIn("app/tools/moss_tts_worker.py", names)
            self.assertNotIn("app/tools/fixtures/outgoing_ru.wav", names)


class CommercialProfileTests(unittest.TestCase):
    def _component(self, **overrides):
        comp = {
            "id": "comp-1", "name": "Component", "type": "voice_resource",
            "source_repo": "test/test", "revision": None, "weights_id": "res",
            "sha256": None, "code_license": "MIT", "weights_license": "MIT",
            "commercial_use": "allowed", "redistribution": "allowed",
            "third_party_executable_code": False, "attribution": "none",
            "status": "APPROVED", "conditions": [],
            "conditions_verified": False, "bundle_paths": [],
            "evidence_url": "test", "checked_at": "2026-12-04",
        }
        comp.update(overrides)
        return comp

    def test_profile_rejects_xtts_and_moss_components(self):
        for engine in ("xtts", "moss-tts-realtime"):
            comp = self._component(id=engine, source_repo=f"org/{engine}")
            ok, errors = cp.validate_profile(
                {"schema_version": 1, "profile": "commercial",
                 "components": [comp]})
            self.assertFalse(ok, engine)
            self.assertTrue(any("excluded engine" in e for e in errors),
                            errors)

    def test_moss_artifact_blocks_bundle(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(
                tmp, "models--OpenMOSS-Team--MOSS-TTS-Realtime",
                "snapshots", "42e27c572225", "model.safetensors")
            os.makedirs(os.path.dirname(path))
            with open(path, "wb") as fh:
                fh.write(b"x" * 1024)
            profile = {"schema_version": 1, "profile": "commercial",
                       "components": [self._component()]}
            ok, errors = cp.check_bundle(profile, tmp)
            self.assertFalse(ok)
            self.assertTrue(any("MOSS" in e for e in errors), errors)

    def test_production_profile_has_no_excluded_engines(self):
        profile = cp.load_profile(cp.PRODUCTION_PROFILE)
        for comp in profile["components"]:
            text = " ".join(str(comp.get(f) or "") for f in
                            cp.EXCLUDED_COMPONENT_FIELDS).lower()
            for hint in cp.EXCLUDED_ENGINE_HINTS:
                self.assertNotIn(hint, text, comp.get("id"))


if __name__ == "__main__":
    unittest.main()
