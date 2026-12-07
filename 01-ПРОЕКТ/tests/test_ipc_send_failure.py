"""Неудачная запись в stdin движка не должна оставлять UI в busy.

Дефект: _send() глотал ошибку, translate_pcm() возвращал True, а busy
оставался True до события done, которого при потере строки не будет.
"""

from __future__ import annotations

import os
import sys
import unittest

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for path in (os.path.join(ROOT, "app"), os.path.join(ROOT, "app", "qtapp")):
    if path not in sys.path:
        sys.path.insert(0, path)

import live_client  # noqa: E402


class SendFailureCase(unittest.TestCase):
    def _client(self):
        client = live_client.LiveTranslator(None, "x", "y")
        client.ready = True
        return client

    def test_failed_send_reports_false_and_clears_busy(self):
        client = self._client()
        client._send = lambda msg: False
        ok = client.translate_pcm(np.zeros(1600, dtype=np.float32), 44100)
        self.assertFalse(ok)
        self.assertFalse(client.busy, "busy остался после неудачной отправки")

    def test_successful_send_keeps_busy(self):
        client = self._client()
        sent = []
        client._send = lambda msg: sent.append(msg) or True
        ok = client.translate_pcm(np.zeros(1600, dtype=np.float32), 44100)
        self.assertTrue(ok)
        self.assertTrue(client.busy)
        self.assertEqual(sent[0]["cmd"], "translate")


if __name__ == "__main__":
    unittest.main()
