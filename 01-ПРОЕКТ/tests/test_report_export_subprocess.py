"""Экспорт диагностического ZIP из настоящего QGuiApplication.

Регрессия аварии 0xC0000409: `QFileDialog` (Qt Widgets) создаёт QWidget
внутри приложения на `QGuiApplication` и роняет процесс до сборки архива.
Тест изолирован в отдельном процессе: Qt `abort` не должен убивать
основной набор тестов, а `sys.modules` проверяется на отсутствие Qt Widgets.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import textwrap
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

RUNNER = textwrap.dedent(
    r'''
    import json, os, sys, zipfile
    sys.path.insert(0, os.path.join(ROOT, "app"))
    sys.path.insert(0, os.path.join(ROOT, "app", "qtapp"))
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

    from unittest import mock
    from PySide6.QtCore import QEventLoop, QTimer
    from PySide6.QtGui import QGuiApplication

    import app_state
    import diagnostics as app_diag

    result = {"stage": "start"}
    app = QGuiApplication.instance() or QGuiApplication([])
    with mock.patch.object(app_state.sp, "workspace", return_value=WS), \
            mock.patch.object(app_diag, "get", lambda: app_diag.Diagnostics()):
        state = app_state.AppState()
        done = {}
        state.reportDone.connect(
            lambda path, error: done.update(path=path, error=error))
        state.collectReport()
        loop = QEventLoop()
        timer = QTimer()
        timer.setSingleShot(True)
        timer.timeout.connect(loop.quit)
        timer.start(60000)
        poll = QTimer()
        poll.setInterval(50)
        poll.timeout.connect(lambda: loop.quit() if done else None)
        poll.start()
        loop.exec()
        poll.stop()
        timer.stop()
        result.update(
            stage="done",
            path=done.get("path", ""),
            error=done.get("error", ""),
            status=state.reportStatus,
            report_path=state.reportPath,
            widgets_loaded="PySide6.QtWidgets" in sys.modules,
            widgets_imported=any(m == "PySide6.QtWidgets" for m in sys.modules),
        )
        path = done.get("path") or ""
        result["zip"] = bool(path) and zipfile.is_zipfile(path)
        if result["zip"]:
            with zipfile.ZipFile(path) as zf:
                names = zf.namelist()
            result["names"] = names
            result["report_json"] = "report.json" in names
            if "report.json" in names:
                with zipfile.ZipFile(path) as zf:
                    data = json.loads(zf.read("report.json").decode("utf-8"))
                result["has_verdict"] = "verdict" in data
        try:
            state.shutdown()
        except Exception:
            pass
    print("RESULT " + json.dumps(result, ensure_ascii=False))
    '''
)


class ReportExportProcessTests(unittest.TestCase):
    def test_collect_report_in_qguiapplication_subprocess(self):
        with tempfile.TemporaryDirectory() as tmp:
            workspace = os.path.join(tmp, "workspace")
            os.makedirs(workspace)
            script = os.path.join(tmp, "runner.py")
            with open(script, "w", encoding="utf-8") as fh:
                fh.write("ROOT = %r\nWS = %r\n" % (ROOT, workspace))
                fh.write(RUNNER)
            env = dict(os.environ)
            env["QT_QPA_PLATFORM"] = "offscreen"
            env["PYTHONIOENCODING"] = "utf-8"
            proc = subprocess.run(
                [sys.executable, script], capture_output=True, text=True,
                encoding="utf-8", errors="replace", env=env, timeout=180)

            self.assertEqual(
                proc.returncode, 0,
                f"процесс завершился с кодом {proc.returncode}\n"
                f"stdout:\n{proc.stdout}\nstderr:\n{proc.stderr}")

            line = next((ln for ln in proc.stdout.splitlines()
                         if ln.startswith("RESULT ")), "")
            self.assertTrue(line, f"нет результата:\n{proc.stdout}\n{proc.stderr}")
            data = json.loads(line[len("RESULT "):])

            self.assertEqual(data.get("stage"), "done", data)
            self.assertEqual(data.get("error"), "", data)
            self.assertTrue(data.get("zip"), data)
            self.assertTrue(data.get("report_json"), data)
            self.assertTrue(data.get("has_verdict"), data)
            self.assertIn("pipeline-events.jsonl", data.get("names", []))
            self.assertFalse(data.get("widgets_loaded"),
                             "Qt Widgets попали в путь экспорта")
            self.assertTrue(os.path.isdir(os.path.join(workspace, "reports")))
            self.assertTrue(data.get("status", "").startswith("готово"), data)


if __name__ == "__main__":
    unittest.main()
