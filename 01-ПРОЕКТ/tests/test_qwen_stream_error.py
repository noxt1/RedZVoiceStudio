"""Ошибка посреди Qwen-стрима не должна выглядеть успешным синтезом.

Дефект: после первого отданного чанка любое исключение глоталось, и
stream() завершался как обычный конец — обрезанная фраза без ошибки.
"""

from __future__ import annotations

import os
import sys
import unittest
from unittest import mock

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
sys.path.insert(0, os.path.join(ROOT, "app"))

import tts_backends  # noqa: E402


class QwenStreamErrorCase(unittest.TestCase):
    def _backend(self, generate):
        b = tts_backends.QwenBackend("qwen3-tts-1.7b")
        b._prompt = object()
        b._supports_stream = None
        b.model = mock.Mock()
        b.model.generate_voice_clone = generate
        b._loaded = True
        return b

    def test_error_after_first_chunk_is_raised(self):
        def gen():
            yield np.zeros(240, dtype=np.float32)
            raise RuntimeError("cuda oom")

        b = self._backend(lambda **kw: gen())
        it = b.stream("hola", "es")
        next(it)  # первый чанк отдан
        with self.assertRaises(RuntimeError):
            next(it)

    def test_typeerror_falls_back_to_full_synthesis(self):
        calls = {"n": 0}

        def generate(**kw):
            calls["n"] += 1
            if calls["n"] == 1:
                raise TypeError("stream unsupported")
            return [np.ones(2400, dtype=np.float32)], 24000

        b = self._backend(generate)
        chunks = list(b.stream("hola", "es"))
        self.assertTrue(chunks, "нет звука после отката")
        self.assertFalse(b._supports_stream)


if __name__ == "__main__":
    unittest.main()
