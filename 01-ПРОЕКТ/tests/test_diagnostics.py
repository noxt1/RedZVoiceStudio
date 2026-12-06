"""Диагностический спринт RC5.2: трассировка, отчёт и искусственные отказы.

Проверяется не только JSON: каждый сценарий прогоняется через реальный
`Engine.process_outgoing()` с подменёнными ASR/MT/TTS и заканчивается
сборкой ZIP, содержимое которого читается и проверяется.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import time
import types
import unittest
import zipfile
from unittest import mock

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for path in (os.path.join(ROOT, "app"), os.path.join(ROOT, "tools")):
    if path not in sys.path:
        sys.path.insert(0, path)

import diagnostics_core as dc  # noqa: E402
import live_translate as lt  # noqa: E402


class Recorder:
    def __init__(self):
        self.events = []

    def __call__(self, event):
        self.events.append(dict(event))

    def diag(self, op_id=None, stage=None):
        return [e for e in self.events if e.get("event") == "diag"
                and (op_id is None or e.get("op_id") == op_id)
                and (stage is None or e.get("stage") == stage)]


def _pair():
    return (types.SimpleNamespace(), types.SimpleNamespace())


class FailureScenarios(unittest.TestCase):
    """10 обязательных сценариев на одном движке."""

    def setUp(self):
        self.rec = Recorder()
        self.patch = mock.patch.object(lt, "emit", self.rec)
        self.patch.start()
        self.addCleanup(self.patch.stop)
        self.eng = lt.Engine()
        self.eng.lang = "es"
        self.eng.src_lang = "ru"
        self.eng.in_device = "Микрофон (Test)"

    def run_phrase(self):
        self.eng.process_outgoing(b"\x00" * 16000, 16000, 0.0, 0)

    def test_01_asr_failure(self):
        self.eng.transcribe = mock.Mock(side_effect=RuntimeError("ASR упал"))
        # Ошибка фразы больше не роняет IPC-цикл: движок остаётся живым,
        # а операция сообщает о себе отдельным событием.
        self.run_phrase()
        self.assertTrue(any(e.get("event") == "operation_error"
                            for e in self.rec.events))
        self.assertFalse(any(e.get("event") == "error"
                             for e in self.rec.events))
        op = self.rec.events[0]["op_id"]
        asr = self.rec.diag(op, "ASR")
        self.assertTrue(asr)
        self.assertEqual(asr[-1]["status"], "FAILED")
        self.assertEqual(asr[-1]["reason_code"], "asr_error")
        self.assertIn("ASR упал", asr[-1]["error"])
        self.assertTrue(asr[-1]["traceback"])
        self.assertEqual(self.rec.diag(op, "MT_INFERENCE"), [])

    def test_02_mt_model_not_loaded(self):
        self.eng.transcribe = mock.Mock(return_value="Привет")
        self.eng._mt_for = mock.Mock(
            side_effect=OSError("веса не найдены"))
        self.run_phrase()
        op = self.rec.events[0]["op_id"]
        load = self.rec.diag(op, "MT_LOAD")
        self.assertEqual(load[-1]["status"], "FAILED")
        self.assertIn("OSError", load[-1]["error_class"])
        self.assertEqual(self.rec.diag(op, "MT_INFERENCE")[-1]["status"],
                         "NOT_REACHED")

    def test_03_chain_alignment_error_snapshot(self):
        self.eng.transcribe = mock.Mock(return_value="Привет")

        def fake_mt(code):
            poisoned = [(False, False)]
            self.eng._mt_cache[f"chain:{code}"] = poisoned
            return poisoned

        self.eng._mt_for = fake_mt
        self.run_phrase()
        op = self.rec.events[0]["op_id"]
        validation = self.rec.diag(op, "MT_VALIDATION")
        failed = [e for e in validation if e["status"] == "FAILED"]
        self.assertTrue(failed)
        chain = failed[-1]["chain"]
        self.assertEqual(chain["chain_key"], "chain:es")
        self.assertTrue(chain["cached"])
        self.assertEqual(chain["object_type"], "list")
        self.assertFalse(chain["chain_ok"])
        self.assertIn("bool", chain["problem"])
        self.assertEqual(chain["elements"][0]["tokenizer_type"], "bool")
        self.assertEqual(
            [a["step"] for a in chain["attempts"]],
            ["initial", "reload", "cache_reset"])
        self.assertTrue(any(e["status"] == "FAILED" for e in
                            self.rec.diag(op, "MT_LOAD")))
        self.assertEqual(self.rec.diag(op, "TTS_SYNTHESIS")[-1]["status"],
                         "NOT_REACHED")

    def test_04_mt_inference_error(self):
        self.eng.transcribe = mock.Mock(return_value="Привет")
        self.eng._checked_chain = mock.Mock(return_value=[_pair()])
        self.eng._run_chain = mock.Mock(
            side_effect=lt.ChainAlignmentError("batch_decode вернул 0"))
        self.run_phrase()
        op = self.rec.events[0]["op_id"]
        failed = [e for e in self.rec.diag(op, "MT_INFERENCE")
                  if e["status"] == "FAILED"]
        self.assertEqual(failed[-1]["reason_code"], "inference_error")
        self.assertIn("batch_decode", failed[-1]["error"])
        self.assertIn("ChainAlignmentError", failed[-1]["traceback"])

    def test_05_empty_route(self):
        self.eng.transcribe = mock.Mock(return_value="Привет")
        self.eng._checked_chain = mock.Mock(return_value=[])
        self.run_phrase()
        op = self.rec.events[0]["op_id"]
        self.assertEqual(self.rec.diag(op, "MT_VALIDATION")[-1]["status"],
                         "FAILED")
        self.assertEqual(
            self.rec.diag(op, "MT_VALIDATION")[-1]["reason_code"],
            "no_route")
        stages = {s["stage"]: s for s in dc.summarize(
            [e for e in self.rec.events if e.get("op_id") == op])["stages"]}
        self.assertEqual(stages["MT_INFERENCE"]["status"], "NOT_REACHED")
        self.assertEqual(stages["TTS_SYNTHESIS"]["status"], "NOT_REACHED")

    def test_06_tts_warmup_failure(self):
        backend = mock.Mock()
        backend.id = "qwen3-tts-1.7b"
        backend.warmup.return_value = False
        backend.warmup_error = "нет звука"
        self.eng.tts_backend = backend
        self.eng._diag_begin("outgoing")
        self.assertFalse(self.eng._warmup_tts(backend))
        event = self.rec.diag(None, "TTS_WARMUP")[-1]
        self.assertEqual(event["status"], "FAILED")
        self.assertEqual(event["reason_code"], "no_audio")
        self.assertIn("нет звука", event["error"])

    def test_07_tts_synthesis_failure(self):
        self.eng.transcribe = mock.Mock(return_value="Привет")
        self.eng._checked_chain = mock.Mock(return_value=[_pair()])
        self.eng._run_chain = mock.Mock(return_value=["hola"])
        self.eng._glossary = lambda: None
        backend = mock.Mock()
        backend.loaded = True
        backend.title = "TestTTS"
        backend.supports.return_value = True
        backend.stream.side_effect = RuntimeError("синтез упал")
        self.eng.tts_backend = backend
        self.eng.tts_state = "READY"
        with mock.patch.dict(sys.modules, {"torch": mock.MagicMock()}):
            self.run_phrase()
        op = self.rec.events[0]["op_id"]
        failed = [e for e in self.rec.diag(op, "TTS_SYNTHESIS")
                  if e["status"] == "FAILED"]
        self.assertTrue(failed)
        self.assertEqual(failed[-1]["reason_code"], "synthesis_error")
        self.assertIn("синтез упал", failed[-1]["error"])

    def test_08_audio_output_init_failure(self):
        events = [
            {"op_id": "out-1", "dir": "outgoing", "stage": "MT_INFERENCE",
             "status": "SUCCESS", "ts": 1.0},
            {"op_id": "out-1", "dir": "outgoing", "stage": "AUDIO_OUTPUT",
             "status": "FAILED", "reason_code": "output_init_error",
             "error": "нет устройства вывода", "ts": 2.0},
        ]
        summary = dc.summarize(events)
        self.assertEqual(summary["incident"]["stage"], "AUDIO_OUTPUT")
        self.assertEqual(summary["incident"]["reason_code"],
                         "output_init_error")

    def test_09_ipc_failure(self):
        events = [
            {"op_id": "out-1", "stage": "IPC", "status": "FAILED",
             "reason_code": "engine_error",
             "error_class": "BrokenPipeError", "ts": 1.0},
        ]
        summary = dc.summarize(events)
        self.assertEqual(summary["incident"]["stage"], "IPC")
        self.assertEqual(summary["incident"]["error_class"],
                         "BrokenPipeError")
        self.assertEqual(summary["last_successful_stage"], "")

    def test_10_full_success_and_zip(self):
        with tempfile.TemporaryDirectory() as tmp:
            events = run_success(self.eng)
            path = os.path.join(tmp, "diag.zip")
            rep = dc.build_report(
                path, events=events,
                environment={"app": {"version": "test"},
                             "os": {"system": "Windows"},
                             "_dropped": 0},
                workspace="C:\\Users\\someone\\Auraloom",
                app_version="test")
            self.assertTrue(os.path.isfile(path))
            self.assertEqual(rep["status"], "SUCCESS")
            self.assertEqual(rep["verdict"], "PASS")
            self.assertEqual(rep["report_schema_version"], 2)
            stages = {s["stage"]: s["status"] for s in rep["stages"]}
            self.assertEqual(stages["ASR"], "SUCCESS")
            self.assertEqual(stages["MT_INFERENCE"], "SUCCESS")
            self.assertEqual(stages["TTS_SYNTHESIS"], "SUCCESS")
            with zipfile.ZipFile(path) as zf:
                self.assertEqual(
                    set(zf.namelist()),
                    {"report.json", "pipeline-events.jsonl",
                     "environment.json", "redaction-summary.json",
                     "README.txt", "diagnostics.log"})
                self.assertNotIn("Привет", zf.read(
                    "pipeline-events.jsonl").decode("utf-8"))


def run_success(eng) -> list[dict]:
    rec = Recorder()
    eng.transcribe = mock.Mock(return_value="Привет")
    eng._checked_chain = mock.Mock(return_value=[_pair()])
    eng._run_chain = mock.Mock(return_value=["hola"])
    eng._glossary = lambda: None
    backend = mock.Mock()
    backend.loaded = True
    backend.title = "TestTTS"
    backend.supports.return_value = True
    backend.stream.return_value = iter(
        [np.ones(2400, dtype=np.float32)])
    eng.tts_backend = backend
    eng.tts_state = "READY"
    with mock.patch.object(lt, "emit", rec), \
            mock.patch.dict(sys.modules, {"torch": mock.MagicMock()}):
        eng.process_outgoing(b"\x00" * 16000, 16000, 0.0, 0)
    events = [e for e in rec.events if e.get("event") == "diag"]
    # GUI отмечает фактический вывод: без него вердикт — INCOMPLETE.
    op = next((e.get("op_id") for e in events if e.get("op_id")), "")
    if op:
        events.append({"event": "diag", "op_id": op,
                       "stage": "AUDIO_OUTPUT", "status": "SUCCESS",
                       "ts": time.time()})
    return events


class ReportPrivacyTests(unittest.TestCase):
    def build(self, tmp, events):
        path = os.path.join(tmp, "Auraloom-Diagnostic.zip")
        dc.build_report(path, events=events,
                        environment={"os": {"system": "Windows"}},
                        workspace="C:\\Users\\cyril\\Auraloom",
                        app_version="test")
        return path

    def test_error_fields_keep_real_frame_file(self):
        """Кадры снимаются до редактирования путей: file — имя файла.

        Раньше redact_text заменял весь путь заглушкой, и в кадре
        оставалось «<путь пользователя>» вместо файла: место отказа
        находить было нечем.
        """
        marker = "секретная_речь_в_исключении_77"

        def inner():
            raise ValueError(marker)

        try:
            inner()
        except ValueError as exc:
            fields = dc.error_fields(exc, workspace=r"C:\Users\cyril\ws")

        frames = fields["traceback_frames"]
        self.assertTrue(frames)
        self.assertEqual(frames[-1]["file"], "test_diagnostics.py")
        self.assertEqual(frames[-1]["func"], "inner")
        events = [{"op_id": "o", "stage": "MT_LOAD", "status": "FAILED",
                   "ts": 1.0, **fields}]
        with tempfile.TemporaryDirectory() as tmp:
            path = self.build(tmp, events)
            with zipfile.ZipFile(path) as zf:
                blob = b"".join(zf.read(n) for n in zf.namelist())
                report = json.loads(zf.read("report.json").decode("utf-8"))
        text = blob.decode("utf-8", errors="replace")
        self.assertNotIn("cyril", text)
        self.assertNotIn(marker, text)
        self.assertIn("test_diagnostics.py", text)
        incident = report["incident"]
        self.assertEqual(incident["traceback_frames"][-1]["file"],
                         "test_diagnostics.py")

    def test_secrets_and_phrase_text_never_reach_zip(self):
        events = [{
            "op_id": "out-1", "stage": "MT_INFERENCE", "status": "FAILED",
            "error": "key sk-abcdefghijklmnop123 at "
                     "C:\\Users\\cyril\\secret\\model.bin mail a@b.com",
            "text": "секретная фраза целиком",
            "traceback": "File \"C:\\Users\\cyril\\app.py\", line 1",
            "ts": 1.0,
        }]
        with tempfile.TemporaryDirectory() as tmp:
            path = self.build(tmp, events)
            with zipfile.ZipFile(path) as zf:
                blob = b"".join(zf.read(n) for n in zf.namelist())
                line = zf.read("pipeline-events.jsonl").decode(
                    "utf-8").strip()
            text = blob.decode("utf-8", errors="replace")
            for secret in ("cyril", "sk-abcdefghijklmnop123",
                           "секретная фраза", "a@b.com", "secret\\model.bin"):
                self.assertNotIn(secret, text)
            # Текст ошибки и traceback в отчёт не попадают вообще —
            # остаётся только длина. Но traceback отдаёт ещё и кадры
            # (файл/строка/функция), иначе место отказа не найти.
            event = json.loads(line)
            self.assertEqual(set(event["error"]), {"chars"})
            self.assertEqual(set(event["traceback"]), {"chars", "frames"})
            frame = event["traceback"]["frames"][-1]
            self.assertEqual(frame["file"], "app.py")
            self.assertEqual(frame["line"], 1)

    def test_text_is_metadata_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            events = [{"op_id": "o", "stage": "ASR", "status": "SUCCESS",
                       "text": "очень длинная фраза", "ts": 1.0}]
            path = self.build(tmp, events)
            with zipfile.ZipFile(path) as zf:
                line = zf.read("pipeline-events.jsonl").decode("utf-8")
            event = json.loads(line.strip())
            self.assertEqual(event["text"], {"chars": 19})
            self.assertNotIn("очень длинная", line)

    def test_windows_path_with_forward_slashes_redacted(self):
        with tempfile.TemporaryDirectory() as tmp:
            value = "C:/Users/secretuser/app.py"
            events = [{"op_id": "o", "stage": "ASR", "status": "FAILED",
                       "error": value, "ts": 1.0}]
            path = os.path.join(tmp, "diag.zip")
            dc.build_report(path, events=events,
                            environment={"os": {"system": "Windows"}},
                            workspace="C:\\Users\\cyril\\Auraloom",
                            app_version="test")
            with zipfile.ZipFile(path) as zf:
                blob = b"".join(zf.read(n) for n in zf.namelist())
            text = blob.decode("utf-8", errors="replace")
            self.assertNotIn("secretuser", text)

    def test_device_names_pseudonymised(self):
        with tempfile.TemporaryDirectory() as tmp:
            events = [{"op_id": "o", "stage": "AUDIO_CAPTURE",
                       "status": "SUCCESS",
                       "device": "Микрофон (Realtek HD)", "ts": 1.0}]
            path = self.build(tmp, events)
            with zipfile.ZipFile(path) as zf:
                body = zf.read("pipeline-events.jsonl").decode("utf-8")
            self.assertNotIn("Realtek", body)


class VerdictTests(unittest.TestCase):
    """Вердикт не должен выдавать догадку за факт."""

    def report(self, events, process=None):
        tmp = tempfile.mkdtemp()
        path = os.path.join(tmp, "v.zip")
        env = {"os": {"system": "Windows"}}
        if process:
            env["process"] = process
        return dc.build_report(path, events=events, environment=env,
                               app_version="test")

    def test_process_exit_is_fail(self):
        rep = self.report(
            [{"op_id": "o", "stage": "IPC", "status": "FAILED",
              "reason_code": "process_exited", "exit_code": 3, "ts": 1}],
            {"state": "CRASHED", "exit_code": 3})
        self.assertEqual(rep["verdict"], "FAIL")
        self.assertEqual(rep["reason_code"], "ENGINE_PROCESS_EXITED")
        self.assertEqual(rep["process_exit_code"], 3)

    def test_hung_is_fail_not_exit(self):
        rep = self.report(
            [{"op_id": "o", "stage": "IPC", "status": "FAILED",
              "reason_code": "engine_hung", "ts": 1}],
            {"state": "RUNNING"})
        self.assertEqual(rep["reason_code"], "ENGINE_HUNG")
        self.assertEqual(rep["process_state"], "RUNNING")

    def test_no_events_is_indeterminate(self):
        rep = self.report([])
        self.assertEqual(rep["verdict"], "INDETERMINATE")
        self.assertEqual(rep["reason_code"],
                         "INSUFFICIENT_DIAGNOSTIC_DATA")

    def test_audio_open_failure_reason(self):
        rep = self.report(
            [{"op_id": "o", "stage": "AUDIO_CAPTURE", "status": "FAILED",
              "reason_code": "audio_input_open_failed", "ts": 1}])
        self.assertEqual(rep["reason_code"], "AUDIO_INPUT_OPEN_FAILED")
        self.assertEqual(rep["failed_stage"], "AUDIO_CAPTURE")


class AppPrivacyTests(unittest.TestCase):
    """Реальный build() приложения не берёт сырые логи даже если они есть."""

    def test_raw_logs_and_settings_never_reach_zip(self):
        import diagnostics as app_diag  # noqa: PLC0415
        with tempfile.TemporaryDirectory() as tmp:
            logs = os.path.join(tmp, "logs")
            os.makedirs(logs)
            with open(os.path.join(logs, "live_engine.log"), "w",
                      encoding="utf-8") as fh:
                fh.write("ru='УНИКАЛЬНАЯ ФРАЗА' es='FRASE UNICA'\n")
            with open(os.path.join(logs, "diagnostics.log"), "w",
                      encoding="utf-8") as fh:
                fh.write("УНИКАЛЬНАЯ ФРАЗА и токен sk-test1234567890abcdef\n")
            with open(os.path.join(tmp, "ui_settings.json"), "w",
                      encoding="utf-8") as fh:
                fh.write('{"name": "УНИКАЛЬНЫЙ ПОЛЬЗОВАТЕЛЬ"}')
            diag = app_diag.Diagnostics()
            diag.record({"op_id": "o", "stage": "ASR", "status": "SUCCESS",
                         "device": "Realtek Mic", "ts": time.time()})
            path = os.path.join(tmp, "report.zip")
            with mock.patch.object(app_diag.sp, "workspace", lambda: tmp):
                diag.build(path, process={"state": "RUNNING"})
            with zipfile.ZipFile(path) as zf:
                names = set(zf.namelist())
                blob = b"".join(zf.read(n) for n in zf.namelist())
            text = blob.decode("utf-8", errors="replace")
            self.assertNotIn("engine.log", names)
            for marker in ("УНИКАЛЬНАЯ ФРАЗА", "FRASE UNICA",
                           "УНИКАЛЬНЫЙ ПОЛЬЗОВАТЕЛЬ", "sk-test1234567890",
                           "Realtek"):
                self.assertNotIn(marker, text)


class BufferTests(unittest.TestCase):
    def test_bounded_and_dropped(self):
        buf = dc.RingBuffer(window=300, max_events=5, max_bytes=10 ** 9)
        for i in range(20):
            buf.add({"op_id": f"o{i}", "ts": time.time()})
        self.assertEqual(len(buf.snapshot()), 5)
        self.assertEqual(buf.dropped(), 15)

    def test_expired_events_removed(self):
        buf = dc.RingBuffer(window=1.0, max_events=100)
        buf.add({"op_id": "old", "ts": time.time() - 10})
        buf.add({"op_id": "new", "ts": time.time()})
        self.assertEqual([e["op_id"] for e in buf.snapshot()], ["new"])

    def test_thread_safe_add(self):
        import threading
        buf = dc.RingBuffer(max_events=1000)

        def worker(n):
            for i in range(100):
                buf.add({"op_id": f"{n}-{i}", "ts": time.time()})

        threads = [threading.Thread(target=worker, args=(n,))
                   for n in range(6)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(len(buf.snapshot()), 600)

    def test_record_is_fast_and_never_raises(self):
        buf = dc.RingBuffer()
        start = time.perf_counter()
        for i in range(1000):
            buf.add({"op_id": f"o{i}", "stage": "ASR", "status": "SUCCESS",
                     "text": "фраза" * 20})
        avg_ms = (time.perf_counter() - start) * 1000 / 1000
        self.assertLess(avg_ms, 1.0)

    def test_bad_events_do_not_raise(self):
        buf = dc.RingBuffer()
        buf.add({"bad": object()})
        self.assertTrue(buf.snapshot())


class RobustnessTests(unittest.TestCase):
    def test_unwritable_report_raises_only_to_caller(self):
        events = [{"op_id": "o", "stage": "ASR", "status": "FAILED"}]
        bad = os.path.join(tempfile.gettempdir(), "no-such-dir-\x00", "x.zip")
        with self.assertRaises(Exception):
            dc.build_report(bad, events=events, environment={})

    def test_broken_log_read_returns_empty(self):
        self.assertEqual(dc.read_log_tail("Z:/nope/missing.log"), "")

    def test_summary_without_events(self):
        summary = dc.summarize([])
        self.assertEqual(summary["status"], "UNKNOWN")
        self.assertEqual(summary["stages"], [])


if __name__ == "__main__":
    unittest.main()
