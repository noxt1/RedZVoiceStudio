"""Hardware profiles: sourced values only, honest machine resolution."""

from __future__ import annotations

import os
import sys
import unittest
from unittest import mock

TESTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJECT = os.path.dirname(TESTS)
for _path in (PROJECT,):
    if _path not in sys.path:
        sys.path.insert(0, _path)

from auraloom_stream.profiles import (  # noqa: E402
    DERIVED, ESTIMATED, MEASURED, UNVERIFIED, HardwareProfileCatalog, MachineInfo,
    probe_machine,
)
from auraloom_stream.providers import (  # noqa: E402
    ProviderCapabilities, ProviderRegistry, ProviderSpec,
)


def _machine(vram=None, cuda=False, gpu="", ram=32768):
    return MachineInfo(platform="windows", arch="AMD64", cpu_cores=16,
                       ram_mb=ram, gpu_name=gpu, vram_mb=vram, cuda=cuda,
                       source="test")


class ProbeTest(unittest.TestCase):
    def test_probe_without_torch_is_honest(self):
        machine = probe_machine()
        self.assertTrue(machine.platform)
        self.assertGreater(machine.cpu_cores, 0)
        # VRAM is not measured without torch: None, never a made-up number.
        self.assertIsNone(machine.vram_mb)
        self.assertIn("UNVERIFIED", machine.source)

    def test_probe_with_fake_torch_reads_real_values(self):
        class _Props:
            total_memory = 16 * 1024 ** 3

        class _Cuda:
            @staticmethod
            def is_available():
                return True

            @staticmethod
            def get_device_name(index):
                return "NVIDIA GeForce RTX 5080"

            @staticmethod
            def get_device_properties(index):
                return _Props()

        fake = mock.Mock()
        fake.cuda = _Cuda()
        machine = probe_machine(torch_module=fake)
        self.assertTrue(machine.cuda)
        self.assertEqual(machine.gpu_name, "NVIDIA GeForce RTX 5080")
        self.assertEqual(machine.vram_mb, 16384)


class CatalogTest(unittest.TestCase):
    def setUp(self):
        self.catalog = HardwareProfileCatalog()

    def test_five_profiles(self):
        self.assertEqual(set(self.catalog.ids()),
                         {"auto", "light", "balanced", "quality", "custom"})

    def test_every_requirement_has_a_source(self):
        allowed = {MEASURED, DERIVED, ESTIMATED, UNVERIFIED}
        for pid in self.catalog.ids():
            profile = self.catalog.get(pid)
            for item in profile.requirements:
                self.assertIn(item.source, allowed,
                              f"{pid}/{item.name} has no evidence class")
                if item.source == UNVERIFIED:
                    self.assertTrue(item.note,
                                    f"{pid}/{item.name} must say what is unverified")

    def test_rtx_5080_gets_quality_and_speed(self):
        machine = _machine(vram=16384, cuda=True, gpu="NVIDIA GeForce RTX 5080")
        available = self.catalog.available_on(machine)
        self.assertIn("quality", available)
        self.assertIn("balanced", available)  # prefix = speed mode
        auto = self.catalog.resolve("auto", machine)
        self.assertEqual(auto.profile_id, "balanced")
        self.assertEqual(auto.tts_mode, "prefix")
        quality = self.catalog.get("quality")
        self.assertEqual(quality.tts_mode, "full")

    def test_weaker_machine_gets_light(self):
        weak = _machine(vram=2048, cuda=True, gpu="GTX 1050")
        self.assertEqual(self.catalog.resolve("auto", weak).profile_id,
                         "light")
        cpu_only = _machine(vram=None, cuda=False)
        self.assertEqual(self.catalog.resolve("auto", cpu_only).profile_id,
                         "light")
        self.assertNotIn("quality", self.catalog.available_on(cpu_only))

    def test_unknown_vram_is_not_an_invented_requirement(self):
        unknown = _machine(vram=None, cuda=False)
        profile = self.catalog.resolve("auto", unknown)
        self.assertEqual(profile.profile_id, "light")
        self.assertTrue(any("UNVERIFIED" in note
                            for note in profile.limitations))

    def test_custom_validation_uses_the_registry(self):
        import dataclasses

        registry = ProviderRegistry()
        registry.register(ProviderSpec(
            provider_id="tts.full", stage="tts",
            capabilities=ProviderCapabilities(tts_modes=("full",),
                                              full_generation_only=True)))
        base = self.catalog.get("custom")
        profile = dataclasses.replace(base, tts_provider="tts.full",
                                      tts_mode="prefix")
        ok, errors = self.catalog.validate_custom(profile, registry)
        self.assertFalse(ok)
        self.assertTrue(any("prefix" in e for e in errors))
        profile = dataclasses.replace(base, tts_provider="tts.missing",
                                      tts_mode="full")
        ok, errors = self.catalog.validate_custom(profile, registry)
        self.assertFalse(ok)
        self.assertTrue(any("unknown tts provider" in e for e in errors))


if __name__ == "__main__":
    unittest.main()
