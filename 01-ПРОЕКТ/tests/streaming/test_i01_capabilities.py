"""I-01 capability negotiation tests (L1).

Covers old/new backends, unknown fields and versions, safe defaults and the
rule that the scheduler never assumes an undeclared capability. No GPU, no
model, no device.
"""
import os
import sys
import unittest

TESTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJECT = os.path.dirname(TESTS)
for _path in (TESTS, PROJECT):
    if _path not in sys.path:
        sys.path.insert(0, _path)

from auraloom_stream.core.backend import (  # noqa: E402
    CAPABILITY_SCHEMA_VERSION,
    SAFE_CAPABILITY_DEFAULTS,
    TTSBackend,
    BackendCapabilities,
    effective_capabilities,
    has_capability,
    parse_capabilities,
    plan_text,
)
from auraloom_stream.core.errors import CapabilityVersionError  # noqa: E402
from auraloom_stream.core.types import AudioChunk, StreamingMode  # noqa: E402

import numpy as np  # noqa: E402


def _old_caps() -> BackendCapabilities:
    """Exactly the pre-Wave-2 shape: three required fields only."""
    return BackendCapabilities(streaming=StreamingMode.INCREMENTAL,
                               native_sample_rate=24_000,
                               languages=("en", "ru"))


class OldBackendWithoutFields(unittest.TestCase):
    def test_old_shape_still_constructs_and_plans_as_today(self):
        """L1 | I-01: a backend that only knows the old fields keeps working."""
        caps = _old_caps()
        self.assertEqual(caps.schema_version, CAPABILITY_SCHEMA_VERSION)
        self.assertEqual(caps.suspend_resume, "none")
        self.assertFalse(caps.early_partial_decode)
        text = "Uno. Dos, tres."
        self.assertEqual(plan_text(caps, text), (text,))

    def test_absent_capabilities_are_never_assumed(self):
        """L1 | I-01: an undeclared capability reports False, never optimistic."""
        caps = _old_caps()
        for name in SAFE_CAPABILITY_DEFAULTS:
            with self.subTest(name=name):
                self.assertFalse(has_capability(caps, name))
        self.assertFalse(has_capability(caps, "not_a_capability"))

    def test_old_shaped_backend_satisfies_the_protocol(self):
        """L1 | I-01: structural protocol check does not require new methods."""
        class OldBackend:
            backend_id = "old"

            def capabilities(self):
                return _old_caps()

            def prepare_conditioning(self, ref, token=None):
                return None

            def load(self, cond, device="cuda"):
                return None

            def set_conditioning(self, cond):
                return False

            def warmup(self, lang, token=None):
                return True

            def stream(self, text, lang, params, token):
                yield AudioChunk(pcm=np.zeros(4, dtype=np.float32),
                                 sample_rate=24_000)

            def synth(self, text, lang, params, token):
                return np.zeros(4, dtype=np.float32)

            def supports(self, lang):
                return True

            def stats(self):
                return None

            def unload(self):
                return None

        self.assertIsInstance(OldBackend(), TTSBackend)


class NewBackendWithAllFields(unittest.TestCase):
    RECORD = {
        "streaming": StreamingMode.CLAUSE,
        "native_sample_rate": 22_050,
        "languages": ["en", "es"],
        "max_text_chars": 400,
        "chunk_ms_range": (20, 40),
        "hot_voice_swap": True,
        "deterministic": True,
        "thread_safe": False,
        "schema_version": "auraloom.caps/1",
        "cancel_granularity": "frame",
        "finish_flush": True,
        "metrics_marks": ["T2", "T3", "T4"],
        "suspend_resume": "boundary",
        "early_partial_decode": True,
        "latent_handoff": "pcm_only",
        "conditioning_lifecycle": "cached",
        "hold_back_ramp_ms": 25,
        "first_chunk_policy": "after_preroll",
    }

    def test_all_fields_parse_and_are_declared(self):
        """L1 | I-01: every declared capability survives parse and is visible."""
        caps = parse_capabilities(self.RECORD)
        self.assertEqual(caps.streaming, StreamingMode.CLAUSE)
        self.assertEqual(caps.native_sample_rate, 22_050)
        self.assertEqual(caps.languages, ("en", "es"))
        self.assertEqual(caps.suspend_resume, "boundary")
        self.assertTrue(caps.early_partial_decode)
        self.assertEqual(caps.hold_back_ramp_ms, 25)
        for name in ("suspend_resume", "early_partial_decode",
                     "hold_back_ramp_ms", "conditioning_lifecycle",
                     "cancel_granularity", "finish_flush", "metrics_marks",
                     "hot_voice_swap"):
            with self.subTest(name=name):
                self.assertTrue(has_capability(caps, name))
        self.assertTrue(caps.version_supported)

    def test_unknown_field_is_ignored(self):
        """L1 | I-01: a newer backend's unknown field never breaks the old reader."""
        record = dict(self.RECORD, future_capability={"nested": 1},
                      another_new_thing=7)
        caps = parse_capabilities(record)
        self.assertEqual(caps.suspend_resume, "boundary")
        self.assertFalse(hasattr(caps, "future_capability"))


class VersionHandling(unittest.TestCase):
    def test_missing_capability_means_safe_default(self):
        """L1 | I-01: missing optional fields are NONE/OFF, never enabled."""
        caps = BackendCapabilities(streaming=StreamingMode.ONESHOT,
                                   native_sample_rate=16_000,
                                   languages=("en",))
        self.assertEqual(caps.suspend_resume, "none")
        self.assertFalse(caps.early_partial_decode)
        self.assertEqual(caps.latent_handoff, "pcm_only")
        self.assertEqual(caps.conditioning_lifecycle, "per_request")
        self.assertEqual(caps.hold_back_ramp_ms, 0)

    def test_none_and_off_are_the_defaults(self):
        """L1 | I-01: the two policy defaults are explicit and stable."""
        self.assertEqual(SAFE_CAPABILITY_DEFAULTS["suspend_resume"], "none")
        self.assertIs(SAFE_CAPABILITY_DEFAULTS["early_partial_decode"], False)

    def test_invalid_value_degrades_to_safe(self):
        """L1 | I-01: an unknown enum value falls back, it is not trusted."""
        caps = BackendCapabilities(
            streaming=StreamingMode.INCREMENTAL, native_sample_rate=24_000,
            languages=("en",), suspend_resume="teleport",
            latent_handoff="latents", conditioning_lifecycle="forever",
            cancel_granularity="sample", first_chunk_policy="yesterday")
        effective = effective_capabilities(caps)
        self.assertEqual(effective.suspend_resume, "none")
        self.assertEqual(effective.latent_handoff, "pcm_only")
        self.assertEqual(effective.conditioning_lifecycle, "per_request")
        self.assertEqual(effective.cancel_granularity, "chunk")
        self.assertEqual(effective.first_chunk_policy, "immediate")
        self.assertFalse(has_capability(caps, "suspend_resume"))

    def test_negative_numeric_is_rejected_at_construction(self):
        """L1 | I-01: an impossible numeric is a programmer error, not a default."""
        with self.assertRaises(ValueError):
            BackendCapabilities(streaming=StreamingMode.INCREMENTAL,
                                native_sample_rate=24_000, languages=("en",),
                                hold_back_ramp_ms=-1)

    def test_unknown_version_is_a_safe_fallback(self):
        """L1 | I-01: an unsupported major keeps the baseline, drops options."""
        record = {"streaming": "incremental", "native_sample_rate": 24_000,
                  "languages": ["en"], "schema_version": "auraloom.caps/9",
                  "suspend_resume": "mid_clause", "early_partial_decode": True}
        caps = parse_capabilities(record)
        self.assertFalse(caps.version_supported)
        effective = effective_capabilities(caps)
        self.assertEqual(effective.suspend_resume, "none")
        self.assertFalse(effective.early_partial_decode)
        # The baseline is still readable, so the engine can keep working.
        self.assertEqual(effective.streaming, StreamingMode.INCREMENTAL)
        self.assertEqual(effective.native_sample_rate, 24_000)

    def test_version_incompatibility_can_be_strict(self):
        """L1 | I-01: strict mode raises a typed error the lifecycle can log."""
        record = {"streaming": "oneshot", "native_sample_rate": 24_000,
                  "languages": ["en"], "schema_version": "auraloom.caps/9"}
        with self.assertRaises(CapabilityVersionError) as ctx:
            parse_capabilities(record, strict_version=True)
        self.assertEqual(ctx.exception.reason_code, "capability_version")
        self.assertNotIn("reference", str(ctx.exception))

    def test_malformed_record_is_rejected(self):
        """L1 | I-01: a record without the baseline fields is not a capability."""
        with self.assertRaises(ValueError):
            parse_capabilities({"schema_version": "auraloom.caps/1"})
        with self.assertRaises(TypeError):
            parse_capabilities(["not", "a", "dict"])

    def test_scheduler_never_assumes_an_undeclared_capability(self):
        """L1 | I-01: planning reads only the effective, conservative view."""
        caps = BackendCapabilities(streaming=StreamingMode.CLAUSE,
                                   native_sample_rate=24_000,
                                   languages=("en",))
        clauses = plan_text(caps, "One two, three four. Five six seven eight.")
        self.assertGreater(len(clauses), 1)
        self.assertFalse(has_capability(caps, "suspend_resume"))
        self.assertFalse(has_capability(caps, "early_partial_decode"))


if __name__ == "__main__":
    unittest.main()
