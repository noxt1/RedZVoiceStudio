"""Provider registry: independent ASR/MT/TTS lifecycles and honest TTS modes."""

from __future__ import annotations

import os
import sys
import unittest

TESTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJECT = os.path.dirname(TESTS)
for _path in (PROJECT,):
    if _path not in sys.path:
        sys.path.insert(0, _path)

from auraloom_stream.providers import (  # noqa: E402
    ProviderCapabilities, ProviderError, ProviderIncompatible, ProviderNotReady,
    ProviderRegistry, ProviderSpec, ProviderStage, ProviderState,
    UnsupportedTtsMode, can_transition,
)


class FakeRuntime:
    def __init__(self, *, warm: bool = True, load_error: str = "") -> None:
        self.warm = warm
        self.load_error = load_error
        self.loaded = False
        self.cancelled: list[str] = []
        self.unloaded = False

    def load(self, device=None):
        if self.load_error:
            raise RuntimeError(self.load_error)
        self.loaded = True

    def warmup(self, lang):
        return self.warm

    def health(self):
        return ("PASS", "fake runtime") if self.loaded else ("FAIL", "not loaded")

    def unload(self):
        self.unloaded = True
        self.loaded = False

    def cancel(self, reason=""):
        self.cancelled.append(reason)


def _spec(pid="asr.whisper", stage=ProviderStage.ASR, **caps):
    return ProviderSpec(provider_id=pid, stage=stage,
                        title=pid,
                        capabilities=ProviderCapabilities(**caps))


def _ready(reg: ProviderRegistry, spec: ProviderSpec, runtime=None,
           *, lang="ru") -> None:
    reg.register(spec, factory=(lambda: runtime) if runtime else None)
    reg.check_compatibility(spec.provider_id, stage=spec.stage)
    reg.load(spec.stage, spec.provider_id)
    assert reg.warmup(spec.stage, spec.provider_id, lang)
    reg.activate(spec.stage, spec.provider_id)


class TransitionTest(unittest.TestCase):
    def test_legal_and_illegal_edges(self):
        self.assertTrue(can_transition(ProviderState.DISCOVERED,
                                       ProviderState.COMPATIBLE))
        self.assertTrue(can_transition(ProviderState.WARMING,
                                       ProviderState.READY))
        self.assertFalse(can_transition(ProviderState.DISCOVERED,
                                        ProviderState.ACTIVE))
        self.assertFalse(can_transition(ProviderState.FAILED,
                                        ProviderState.ACTIVE))
        self.assertFalse(can_transition("nonsense", ProviderState.READY))


class RegistryTest(unittest.TestCase):
    def test_duplicate_registration_is_rejected(self):
        reg = ProviderRegistry()
        reg.register(_spec())
        with self.assertRaises(ProviderError):
            reg.register(_spec())

    def test_compatibility_api_platform_arch_and_resources(self):
        reg = ProviderRegistry()
        reg.register(_spec(api_version="2.0.0"))
        report = reg.check_compatibility("asr.whisper", stage="asr")
        self.assertFalse(report.ok)
        self.assertTrue(any("major" in e for e in report.errors))

        reg2 = ProviderRegistry()
        reg2.register(_spec(platform="linux"))
        report = reg2.check_compatibility("asr.whisper", stage="asr")
        self.assertFalse(report.ok)
        self.assertTrue(any("platform" in e for e in report.errors))

        reg3 = ProviderRegistry()
        reg3.register(_spec(arch="arm64"))
        report = reg3.check_compatibility("asr.whisper", stage="asr")
        self.assertFalse(report.ok)
        self.assertTrue(any("arch" in e for e in report.errors))

        reg4 = ProviderRegistry()
        reg4.register(_spec(min_vram_mb=8192, resource_source="MEASURED"))
        report = reg4.check_compatibility("asr.whisper", stage="asr",
                                          vram_mb=2048)
        self.assertFalse(report.ok)
        self.assertTrue(any("VRAM" in e for e in report.errors))

    def test_lifecycle_ready_requires_real_warmup(self):
        reg = ProviderRegistry()
        runtime = FakeRuntime(warm=False)
        reg.register(_spec(), factory=lambda: runtime)
        reg.check_compatibility("asr.whisper", stage="asr")
        reg.load("asr", "asr.whisper")
        self.assertFalse(reg.warmup("asr", "asr.whisper"))
        record = reg.get("asr", "asr.whisper")
        self.assertEqual(record.state, ProviderState.FAILED)
        with self.assertRaises(ProviderNotReady):
            reg.activate("asr", "asr.whisper")

    def test_activate_requires_ready_and_request_requires_ready(self):
        reg = ProviderRegistry()
        reg.register(_spec())
        reg.check_compatibility("asr.whisper", stage="asr")
        reg.load("asr", "asr.whisper")
        with self.assertRaises(ProviderNotReady):
            reg.activate("asr", "asr.whisper")
        with self.assertRaises(ProviderNotReady):
            with reg.request("asr", "asr.whisper"):
                pass
        self.assertTrue(reg.warmup("asr", "asr.whisper"))
        reg.activate("asr", "asr.whisper")
        with reg.request("asr", "asr.whisper") as record:
            self.assertEqual(record.inflight, 1)
        self.assertEqual(reg.get("asr", "asr.whisper").inflight, 0)

    def test_load_failure_is_recorded_not_raised_as_crash(self):
        reg = ProviderRegistry()
        reg.register(_spec(), factory=lambda: FakeRuntime(load_error="oom"))
        reg.check_compatibility("asr.whisper", stage="asr")
        with self.assertRaises(ProviderError):
            reg.load("asr", "asr.whisper")
        record = reg.get("asr", "asr.whisper")
        self.assertEqual(record.state, ProviderState.FAILED)
        self.assertIn("oom", record.error)
        self.assertEqual(record.failures, 1)

    def test_cancel_and_unload(self):
        reg = ProviderRegistry()
        runtime = FakeRuntime()
        _ready(reg, _spec(), runtime)
        self.assertTrue(reg.cancel("asr", "asr.whisper", "stop"))
        self.assertEqual(runtime.cancelled, ["stop"])
        self.assertTrue(reg.unload("asr", "asr.whisper"))
        self.assertTrue(runtime.unloaded)
        self.assertEqual(reg.active("asr"), "")
        self.assertEqual(reg.get("asr", "asr.whisper").state,
                         ProviderState.UNLOADED)

    def test_stages_are_independent(self):
        reg = ProviderRegistry()
        asr = FakeRuntime()
        tts = FakeRuntime(warm=False)
        _ready(reg, _spec("asr.whisper"), asr)
        reg.register(_spec("tts.zonos", stage=ProviderStage.TTS,
                           tts_modes=("full",), full_generation_only=True),
                     factory=lambda: tts)
        reg.check_compatibility("tts.zonos", stage="tts")
        reg.load("tts", "tts.zonos")
        self.assertFalse(reg.warmup("tts", "tts.zonos"))
        # ASR is untouched by the TTS failure.
        self.assertEqual(reg.active("asr"), "asr.whisper")
        self.assertEqual(reg.get("asr", "asr.whisper").state,
                         ProviderState.ACTIVE)
        self.assertEqual(reg.active("tts"), "")

    def test_tts_modes_are_honest(self):
        reg = ProviderRegistry()
        reg.register(_spec("tts.full", stage=ProviderStage.TTS,
                           tts_modes=("full",), full_generation_only=True,
                           native_streaming=False))
        reg.register(_spec("tts.prefix", stage=ProviderStage.TTS,
                           tts_modes=("full", "prefix"), native_streaming=True))
        self.assertEqual(reg.tts_modes("tts.full"), ("full",))
        self.assertEqual(reg.resolve_tts_mode("tts.full", "full").value, "full")
        with self.assertRaises(UnsupportedTtsMode):
            reg.resolve_tts_mode("tts.full", "prefix")
        self.assertEqual(reg.resolve_tts_mode("tts.prefix", "prefix").value,
                         "prefix")
        self.assertEqual(reg.streaming_kind("tts.full"),
                         "full-generation-only")
        self.assertEqual(reg.streaming_kind("tts.prefix"), "native")
        with self.assertRaises(UnsupportedTtsMode):
            reg.resolve_tts_mode("tts.prefix", "magic")

    def test_select_is_not_active(self):
        reg = ProviderRegistry()
        reg.register(_spec())
        reg.check_compatibility("asr.whisper", stage="asr")
        reg.select("asr", "asr.whisper")
        self.assertEqual(reg.selected("asr"), "asr.whisper")
        self.assertEqual(reg.active("asr"), "")
        with self.assertRaises(ProviderIncompatible):
            reg2 = ProviderRegistry()
            reg2.register(_spec(platform="linux"))
            reg2.check_compatibility("asr.whisper", stage="asr")
            reg2.select("asr", "asr.whisper")

    def test_snapshot_has_no_text_or_paths(self):
        reg = ProviderRegistry()
        _ready(reg, _spec(), FakeRuntime())
        snap = reg.snapshot()
        self.assertEqual(snap["active"]["asr"], "asr.whisper")
        self.assertNotIn("text", str(snap).lower())


if __name__ == "__main__":
    unittest.main()
