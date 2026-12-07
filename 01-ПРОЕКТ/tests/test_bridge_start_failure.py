"""Отказ выходного потока моста не оставляет открытым микрофон.

Дефект: InputStream открывался до OutputStream и не закрывался, если
второй падал. Микрофон оставался занятым, повторный старт не работал.
"""

from __future__ import annotations

import os
import sys
import types
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "app"))

import mic_bridge  # noqa: E402


class FakeStream:
    def __init__(self) -> None:
        self.started = False
        self.closed = False

    def start(self) -> None:
        self.started = True

    def close(self) -> None:
        self.closed = True


class BridgeStartFailureCase(unittest.TestCase):
    def test_input_stream_closed_when_output_fails(self):
        mic_in = FakeStream()

        def fail_output(**kwargs):
            raise RuntimeError("нет выходного устройства")

        fake_sd = types.SimpleNamespace(
            InputStream=lambda **kw: mic_in,
            OutputStream=fail_output)
        with mock.patch.object(mic_bridge, "pick_sample_rate",
                               return_value=48000), \
             mock.patch.dict(sys.modules, {"sounddevice": fake_sd}):
            bridge = mic_bridge.MicBridge(
                mic_device=None, render_device=None,
                mic_gain=0.0, monitor_device=None, monitor_gain=1.0)
            with self.assertRaises(RuntimeError):
                bridge.start()
        self.assertTrue(mic_in.closed, "входной поток не закрыт")
        self.assertIsNone(bridge._in)

    def test_input_stream_closed_when_start_fails(self):
        mic_in = FakeStream()
        out = FakeStream()

        def fail_start(self):
            raise RuntimeError("устройство занято")

        mic_in.start = types.MethodType(fail_start, mic_in)
        fake_sd = types.SimpleNamespace(
            InputStream=lambda **kw: mic_in,
            OutputStream=lambda **kw: out)
        with mock.patch.object(mic_bridge, "pick_sample_rate",
                               return_value=48000), \
             mock.patch.dict(sys.modules, {"sounddevice": fake_sd}):
            bridge = mic_bridge.MicBridge(
                mic_device=None, render_device=None,
                mic_gain=0.0, monitor_device=None, monitor_gain=1.0)
            with self.assertRaises(RuntimeError):
                bridge.start()
        self.assertTrue(mic_in.closed)
        self.assertTrue(out.closed)


if __name__ == "__main__":
    unittest.main()
