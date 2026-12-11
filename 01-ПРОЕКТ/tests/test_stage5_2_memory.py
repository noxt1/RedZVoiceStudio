"""Stage 5.2 regression: TTS unload must drop global model caches.

Measured 2026-12-11: after a ZONOS3-Mini load/unload cycle the speaker
encoder stayed alive in ``MECTFbankSpeakerEmbedding._get_resampler`` (a
``functools.cache`` keyed by ``self``), leaking ~43 MB of CUDA tensors per
cycle. ``tts_memory.release_speaker_encoder_caches()`` is called from
``TtsBackend._free()`` on unload.
"""

from __future__ import annotations

import os
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _path in (os.path.join(ROOT, "app"), os.path.join(ROOT, "app", "qtapp"),
              os.path.join(ROOT, "tools")):
    if _path not in sys.path:
        sys.path.insert(0, _path)


class SpeakerEncoderCacheTests(unittest.TestCase):
    def test_release_speaker_encoder_caches_clears_global_cache(self):
        import functools
        import types

        import tts_memory

        class FakeEncoder:
            @functools.cache
            def _get_resampler(self, sample_rate):
                return object()

        encoder = FakeEncoder()
        self.assertIsNotNone(encoder._get_resampler(16000))
        self.assertEqual(FakeEncoder._get_resampler.cache_info().currsize, 1)
        module = types.ModuleType("zonos3.models.mect_speaker")
        module.MECTFbankSpeakerEmbedding = FakeEncoder
        stubs = {
            "zonos3": types.ModuleType("zonos3"),
            "zonos3.models": types.ModuleType("zonos3.models"),
            "zonos3.models.mect_speaker": module,
        }
        with mock.patch.dict(sys.modules, stubs):
            cleared = tts_memory.release_speaker_encoder_caches()
        self.assertIn("mect_speaker.MECTFbankSpeakerEmbedding._get_resampler",
                      cleared)
        self.assertEqual(FakeEncoder._get_resampler.cache_info().currsize, 0)


if __name__ == "__main__":
    unittest.main()
