"""Stage 5.3: два направления перевода независимы и не смешиваются.

Контракт владельца: исходящая речь (RU владельца) → ES в игровой кабель;
входящая речь собеседника (ES) → RU в наушники владельца. Направление
определяется КАНАЛОМ сообщения, а не последним распознанным языком, и у двух
одновременных потоков нет одной изменяемой «активной стрелки».
"""
from __future__ import annotations

import os
import sys
import threading
import unittest
from unittest import mock

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "tools"),
           os.path.join(ROOT, "app"), os.path.join(ROOT, "app", "qtapp")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import live_engine as le  # noqa: E402
import live_translate as lt  # noqa: E402
from live_engine import LiveEngine  # noqa: E402


class _Batch(dict):
    def to(self, _device):
        return self


class _Tok:
    def __call__(self, texts, return_tensors=None, padding=None):
        return _Batch(texts=list(texts))

    def batch_decode(self, out, skip_special_tokens=True):
        return [f"T<{t}>" for t in out["texts"]]

    def convert_tokens_to_ids(self, _token):
        return None


class _Model:
    device = "cpu"

    def generate(self, texts=None, max_new_tokens=0, num_beams=1, **kw):
        return {"texts": list(texts)}


def _chain():
    return [(_Tok(), _Model())]


def _engine() -> lt.Engine:
    eng = lt.Engine()
    eng.lang = "es"
    eng.incoming_lang = "ru"
    eng.src_lang = "ru"
    chain = _chain()
    eng._mt_for = lambda code: chain
    eng._mt_between = lambda src, dst: chain
    return eng


class DirectionIsolationTests(unittest.TestCase):
    def test_outgoing_does_not_touch_incoming_state(self) -> None:
        eng = _engine()
        out = eng.translate_text("Привет, как дела?")
        self.assertTrue(out.startswith("T<"))
        self.assertEqual(eng.lang, "es")
        self.assertEqual(eng.incoming_lang, "ru")
        self.assertEqual(eng.src_lang, "ru")

    def test_incoming_does_not_touch_outgoing_state(self) -> None:
        eng = _engine()
        inc = eng.translate_text_to("Hola, ¿qué tal?", "es", "ru")
        self.assertTrue(inc.startswith("T<"))
        self.assertEqual(eng.lang, "es")
        self.assertEqual(eng.incoming_lang, "ru")

    def test_concurrent_streams_do_not_cross(self) -> None:
        eng = _engine()
        barrier = threading.Barrier(2)
        results = {"out": [], "in": []}
        errors: list[BaseException] = []

        def outgoing() -> None:
            try:
                barrier.wait(timeout=10)
                for _ in range(40):
                    results["out"].append(eng.translate_text("Русская фраза"))
            except BaseException as exc:  # noqa: BLE001
                errors.append(exc)

        def incoming() -> None:
            try:
                barrier.wait(timeout=10)
                for _ in range(40):
                    results["in"].append(
                        eng.translate_text_to("Frase español", "es", "ru"))
            except BaseException as exc:  # noqa: BLE001
                errors.append(exc)

        threads = [threading.Thread(target=outgoing),
                   threading.Thread(target=incoming)]
        for th in threads:
            th.start()
        for th in threads:
            th.join(timeout=60)
        self.assertEqual(errors, [])
        self.assertEqual(len(results["out"]), 40)
        self.assertEqual(len(results["in"]), 40)
        self.assertEqual(len(set(results["out"])), 1)
        self.assertEqual(len(set(results["in"])), 1)
        self.assertNotEqual(results["out"][0], results["in"][0])
        self.assertEqual(eng.lang, "es")
        self.assertEqual(eng.incoming_lang, "ru")


class _Loopback:
    def __init__(self) -> None:
        self.speaking: list[bool] = []

    def set_speaking(self, flag: bool) -> None:
        self.speaking.append(bool(flag))


class _Bridge:
    running = True
    monitor_device = 1
    metrics = None

    def __init__(self) -> None:
        self.cable: list[np.ndarray] = []
        self.monitor: list[np.ndarray] = []

    def push_pcm(self, pcm, sr, request_id=None):
        self.cable.append(np.asarray(pcm))
        return True

    def push_incoming_pcm(self, pcm, sr, request_id=None):
        self.monitor.append(np.asarray(pcm))
        return True

    def set_gains(self, **kw) -> None:
        pass


class RoutingTests(unittest.TestCase):
    def setUp(self) -> None:
        self.eng = LiveEngine()
        self.addCleanup(self.eng.shutdown)

    def test_outgoing_pcm_goes_to_cable_bus(self) -> None:
        bridge = _Bridge()
        self.eng.bridge = bridge
        self.eng._emit_audio(np.ones(100, dtype=np.float32))
        self.assertEqual(len(bridge.cable), 1)
        self.assertEqual(bridge.monitor, [])

    def test_incoming_pcm_goes_to_monitor_not_cable(self) -> None:
        bridge = _Bridge()
        self.eng.bridge = bridge
        self.eng._incoming_request_id = "in-1"
        self.eng._emit_incoming_audio(np.ones(100, dtype=np.float32))
        self.assertEqual(len(bridge.monitor), 1)
        self.assertEqual(bridge.cable, [])

    def test_incoming_monitor_output_is_tagged_incoming(self) -> None:
        """Диагностика не должна выдавать входящую озвучку за исходящую.

        Владельческий ZIP содержал AUDIO_OUTPUT с dir=outgoing для
        входящих op_id: это не доказывало утечку в кабель, но делало
        разбор маршрута неверным.
        """
        bridge = _Bridge()
        self.eng.bridge = bridge
        calls = []

        class _Diag:
            def record_stage(self, stage, status, **fields):
                calls.append((stage, status, fields))

        with mock.patch.object(le.app_diag, "get", return_value=_Diag()):
            self.eng._incoming_request_id = "in-1"
            self.eng._emit_incoming_audio(np.ones(100, dtype=np.float32))
        self.assertTrue(calls)
        self.assertEqual(calls[-1][0], "AUDIO_OUTPUT")
        self.assertEqual(calls[-1][2].get("dir"), "incoming")
        self.assertEqual(bridge.cable, [])

    def test_incoming_finish_keeps_outgoing_suppression(self) -> None:
        lb = _Loopback()
        self.eng._loopback = lb
        self.eng._cont_on = True          # исходящий захват ещё активен
        self.eng._incoming_active = True
        self.eng._recompute_capture_suppression()
        self.assertTrue(lb.speaking[-1])
        self.eng._incoming_finished()
        # Входящая закончилась, но исходящая идёт: захват всё ещё глушим.
        self.assertTrue(lb.speaking[-1],
                        "входящая сняла защиту, пока исходящая активна")
        self.eng._cont_on = False
        self.eng._recompute_capture_suppression()
        self.assertFalse(lb.speaking[-1])

    def test_outgoing_finish_keeps_incoming_suppression(self) -> None:
        lb = _Loopback()
        self.eng._loopback = lb
        self.eng._incoming_active = True
        self.eng._recompute_capture_suppression()
        self.eng._duck_reasons = lambda: []  # type: ignore[method-assign]
        self.eng._recompute_capture_suppression()
        self.assertTrue(lb.speaking[-1],
                        "исходящая сняла защиту, пока входящая играет")
        self.eng._incoming_active = False
        self.eng._recompute_capture_suppression()
        self.assertFalse(lb.speaking[-1])


if __name__ == "__main__":
    unittest.main()
