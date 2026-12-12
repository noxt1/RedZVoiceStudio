"""Hot-swap transaction: prepare, warm, switch at a boundary, rollback."""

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
    ProviderCapabilities, ProviderRegistry, ProviderSpec, ProviderState,
)
from auraloom_stream.switching import (  # noqa: E402
    EngineSwitcher, ResourceDecision, SwitchState,
)


class FakeRuntime:
    def __init__(self, *, warm: bool = True, load_error: str = "",
                 health=("PASS", "ok")) -> None:
        self.warm = warm
        self.load_error = load_error
        self._health = health
        self.loads = 0
        self.unloads = 0
        self.cancels: list[str] = []

    def load(self, device=None):
        if self.load_error:
            raise RuntimeError(self.load_error)
        self.loads += 1

    def warmup(self, lang):
        return self.warm

    def health(self):
        return self._health

    def unload(self):
        self.unloads += 1

    def cancel(self, reason=""):
        self.cancels.append(reason)


def _spec(pid, vram=4096):
    return ProviderSpec(provider_id=pid, stage="tts",
                        capabilities=ProviderCapabilities(
                            tts_modes=("full", "prefix"), min_vram_mb=vram,
                            resource_source="MEASURED"))


class SwitchTest(unittest.TestCase):
    def setUp(self):
        self.registry = ProviderRegistry()
        self.old_rt = FakeRuntime()
        self.new_rt = FakeRuntime()
        self.registry.register(_spec("tts.old"), factory=lambda: self.old_rt)
        self.registry.register(_spec("tts.new"), factory=lambda: self.new_rt)
        for pid in ("tts.old", "tts.new"):
            self.registry.check_compatibility(pid, stage="tts", vram_mb=16384)
        self.registry.load("tts", "tts.old")
        self.registry.warmup("tts", "tts.old")
        self.registry.activate("tts", "tts.old")
        self.switcher = EngineSwitcher(self.registry)

    def test_switch_when_both_fit_keeps_old_until_switch_then_unloads(self):
        self.switcher.select("tts", "tts.new")
        result = self.switcher.switch("tts", available_vram_mb=16384)
        self.assertTrue(result.ok, result.reason)
        self.assertEqual(result.state, SwitchState.ACTIVE.value)
        self.assertEqual(result.resource, ResourceDecision.BOTH_FIT.value)
        self.assertTrue(result.dual_resident)
        self.assertEqual(self.registry.active("tts"), "tts.new")
        # The old provider existed next to the new one during the switch, and
        # is unloaded once unused (no in-flight work).
        self.assertEqual(self.old_rt.unloads, 1)
        self.assertEqual(self.registry.get("tts", "tts.old").state,
                         ProviderState.UNLOADED)
        self.assertLess(
            next(i for i, s in enumerate(result.stages) if s["name"] == "activate"),
            next(i for i, s in enumerate(result.stages)
                 if s["name"] == "unload_previous" and s["status"] == "PASS"))
        self.assertGreaterEqual(result.load_ms, 0)
        self.assertGreaterEqual(result.warmup_ms, 0)

    def test_switch_unloads_previous_when_vram_is_short(self):
        self.switcher.select("tts", "tts.new")
        result = self.switcher.switch("tts", available_vram_mb=6000)
        self.assertTrue(result.ok, result.reason)
        self.assertEqual(result.resource,
                         ResourceDecision.UNLOAD_REQUIRED.value)
        self.assertTrue(result.previous_unloaded)
        self.assertEqual(self.old_rt.unloads, 1)
        self.assertEqual(self.registry.active("tts"), "tts.new")
        self.assertEqual(self.registry.get("tts", "tts.old").state,
                         ProviderState.UNLOADED)

    def test_insufficient_resources_blocks_without_touching_active(self):
        self.switcher.select("tts", "tts.new")
        result = self.switcher.switch("tts", available_vram_mb=1024)
        self.assertFalse(result.ok)
        self.assertEqual(result.state, SwitchState.BLOCKED.value)
        self.assertEqual(self.registry.active("tts"), "tts.old")
        self.assertEqual(self.old_rt.unloads, 0)

    def test_warmup_failure_restores_previous(self):
        self.new_rt.warm = False
        self.switcher.select("tts", "tts.new")
        result = self.switcher.switch("tts", available_vram_mb=16384)
        self.assertFalse(result.ok)
        self.assertTrue(result.restored_previous, result.to_dict())
        self.assertEqual(self.registry.active("tts"), "tts.old")
        # The user's selection is kept even though the switch failed.
        self.assertEqual(self.switcher.selected("tts"), "tts.new")
        self.assertEqual(self.switcher.state("tts"), SwitchState.FAILED)

    def test_load_failure_after_unload_restores_previous(self):
        self.new_rt.load_error = "CUDA out of memory"
        self.switcher.select("tts", "tts.new")
        result = self.switcher.switch("tts", available_vram_mb=6000)
        self.assertFalse(result.ok)
        self.assertTrue(result.restored_previous, result.to_dict())
        self.assertEqual(self.registry.active("tts"), "tts.old")
        self.assertIn("out of memory", result.reason)

    def test_switch_waits_for_operation_boundary(self):
        calls = {"n": 0}

        def boundary():
            calls["n"] += 1
            return calls["n"] > 2

        self.switcher.select("tts", "tts.new")
        result = self.switcher.switch("tts", available_vram_mb=16384,
                                     boundary=boundary)
        self.assertTrue(result.ok, result.reason)
        self.assertGreater(calls["n"], 2)

    def test_unknown_vram_takes_the_safe_unload_path(self):
        self.switcher.select("tts", "tts.new")
        result = self.switcher.switch("tts", available_vram_mb=None)
        self.assertTrue(result.ok, result.reason)
        self.assertEqual(result.resource, ResourceDecision.UNLOAD_REQUIRED.value)

    def test_incompatible_target_is_blocked(self):
        self.registry.register(ProviderSpec(
            provider_id="tts.bad", stage="tts",
            capabilities=ProviderCapabilities(api_version="2.0.0")))
        self.switcher.select("tts", "tts.bad")
        result = self.switcher.switch("tts", available_vram_mb=16384)
        self.assertFalse(result.ok)
        self.assertEqual(result.state, SwitchState.BLOCKED.value)
        self.assertEqual(self.registry.active("tts"), "tts.old")


if __name__ == "__main__":
    unittest.main()
