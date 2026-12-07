"""Интеграция Component Lifecycle в GUI-установщик: адаптер, отмена, лок.

Тесты используют фейковый оркестратор: настоящая транзакция ядра уже покрыта
``test_component_orchestrator.py``. Здесь проверяется граница установщика:
контракт прогресса, путь ошибки GUI, семантика отмены до/после ACTIVATE,
отсутствие ложных 100%, межпроцессный лок и состав упаковки.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import time
import types
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INSTALLER = os.path.join(ROOT, "tools", "installer")
TOOLS = os.path.join(ROOT, "tools")
for path in (INSTALLER, TOOLS):
    if path not in sys.path:
        sys.path.insert(0, path)

import lifecycle_adapter  # noqa: E402
import packaging_rules  # noqa: E402
from component_manager import ComponentManager  # noqa: E402
from update_lock import LockBusy, UpdateLock  # noqa: E402


class _FakeRollback:
    def __init__(self) -> None:
        self.calls = []

    def restore(self, component_id, backup_dir=None):
        self.calls.append((component_id, backup_dir))
        return types.SimpleNamespace(
            metadata={"restore_verification": {"ok": True, "method": "tree"}})


class _FakeOrchestrator:
    """Минимальная модель публичного результата оркестратора."""

    def __init__(self, *, stages=(), ok=True, status="COMMITTED",
                 error="", rollback=None, on_stage=None,
                 transaction_id="tx-test", supports_progress=True):
        self.stages = list(stages)
        self.ok = ok
        self.status = status
        self.error = error
        self.rollback_result = rollback if rollback is not None else {}
        self.on_stage = on_stage
        self.transaction_id = transaction_id
        self.supports_progress = supports_progress
        self.calls = []
        self.emitted = []
        self.rollback = _FakeRollback()
        self.manager = None

    def update_component(self, component_id, candidate_manifest,
                         artifact_source, progress=None,
                         cancel_token=None, activation_actuator=None,
                         **kwargs):
        self.calls.append({
            "component_id": component_id,
            "artifact_source": artifact_source,
            "progress": progress,
            "cancel_token": cancel_token,
            "activation": activation_actuator,
        })
        try:
            for item in self.stages:
                name, status = (item if isinstance(item, tuple)
                                else (item, "PASS"))
                self.emitted.append((name, status))
                if progress is not None:
                    progress(name, status)
                if self.on_stage is not None:
                    self.on_stage(name)
        except lifecycle_adapter.UpdateCancelled as exc:
            return {
                "ok": False,
                "status": "FAILED",
                "error": str(exc),
                "rollback": self.rollback_result or {"ok": True},
                "transaction": {
                    "transaction_id": self.transaction_id,
                    "status": "FAILED",
                    "stages": [{"name": n, "status": s}
                               for n, s in self.emitted],
                },
            }
        if activation_actuator is not None:
            activation_actuator({"component_id": component_id})
        return {
            "ok": self.ok,
            "status": self.status,
            "error": self.error,
            "rollback": self.rollback_result,
            "transaction_id": self.transaction_id,
            "transaction": {
                "transaction_id": self.transaction_id,
                "status": self.status,
                "stages": [{"name": n, "status": s}
                           for n, s in self.emitted],
            },
        }


class _NoProgressOrchestrator(_FakeOrchestrator):
    """Оркестратор без progress/cancel-параметров (текущее ядро).

    ``**kwargs`` в сигнатуре не содержит именованного ``progress``, поэтому
    адаптер не передаёт отмену внутрь и вынужден восстанавливаться после
    факта.
    """

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.before_return = None

    def update_component(self, component_id, candidate_manifest,
                         artifact_source, **kwargs):
        self.calls.append({"component_id": component_id, "kwargs": kwargs})
        if self.before_return is not None:
            self.before_return()
        return {
            "ok": True,
            "status": "COMMITTED",
            "transaction_id": self.transaction_id,
            "rollback": {},
            "transaction": {"transaction_id": self.transaction_id,
                            "status": "COMMITTED", "stages": []},
        }


def _manifest(version="2.0.0"):
    return types.SimpleNamespace(version=version)


class StageMappingTest(unittest.TestCase):
    def test_lifecycle_stages_map_to_installer_percent(self):
        self.assertEqual(lifecycle_adapter.stage_percent("compatibility"), 5)
        self.assertEqual(lifecycle_adapter.stage_percent("integrity"), 58)
        self.assertEqual(lifecycle_adapter.stage_percent("activation"), 85)
        self.assertEqual(lifecycle_adapter.stage_percent("integration"), 90)
        self.assertEqual(
            lifecycle_adapter.stage_percent("control_operation"), 95)
        self.assertEqual(lifecycle_adapter.stage_percent("commit"), 100)
        self.assertEqual(lifecycle_adapter.stage_percent("health:import"), 60)
        self.assertIsNone(lifecycle_adapter.stage_percent("unknown-stage"))

    def test_progress_is_monotonic_and_never_goes_back(self):
        calls = []
        reporter = lifecycle_adapter.ProgressReporter(
            lambda percent, stage: calls.append((percent, stage)))
        reporter.stage("activation")
        reporter.stage("staging")          # назад нельзя
        reporter.stage("commit", final=True)
        reporter.stage("compatibility")    # после 100 нельзя
        self.assertEqual([percent for percent, _ in calls], [85, 100])
        self.assertEqual(calls[-1][1], "завершение")


class AdapterResultTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.manager = ComponentManager(os.path.join(self.tmp.name, "components"))

    def _adapter(self, orchestrator, calls, cancel=None):
        orchestrator.manager = self.manager
        return lifecycle_adapter.LifecycleAdapter(
            orchestrator, manager=self.manager,
            progress=lambda percent, stage: calls.append((percent, stage)),
            cancel=cancel)

    def test_success_returns_finish_page_keys_and_commits_100(self):
        calls = []
        orchestrator = _FakeOrchestrator(
            stages=["compatibility", "integrity", "activation",
                    "integration", ("health:import", "PASS")])
        adapter = self._adapter(orchestrator, calls)
        result = adapter.run(
            candidate_manifest=_manifest(),
            artifact_source=os.path.join(self.tmp.name, "artifact.exe"),
            result_meta={"version": "2.0.0", "exe": "X:/app/Auraloom.exe",
                         "action": "update", "shortcuts": ["a.lnk"]})
        for key in ("version", "exe", "action", "shortcuts"):
            self.assertIn(key, result)
        self.assertEqual(result["version"], "2.0.0")
        self.assertEqual(result["action"], "update")
        self.assertEqual(result["shortcuts"], ["a.lnk"])
        self.assertEqual(result["status"], "COMMITTED")
        self.assertTrue(result["verified"])
        self.assertEqual(result["health"],
                         [{"stage": "health:import", "status": "PASS"}])
        self.assertEqual(calls[-1], (100, "завершение"))

    def test_failure_becomes_install_error(self):
        orchestrator = _FakeOrchestrator(
            stages=["compatibility"], ok=False, status="FAILED",
            error="integrity failed: bad sha")
        adapter = self._adapter(orchestrator, [])
        with self.assertRaises(lifecycle_adapter.InstallError) as ctx:
            adapter.run(candidate_manifest=_manifest(),
                        artifact_source=os.path.join(self.tmp.name, "a.exe"))
        self.assertIn("integrity failed", str(ctx.exception))

    def test_success_without_committed_status_is_rejected(self):
        orchestrator = _FakeOrchestrator(
            stages=["compatibility"], ok=True, status="STARTED")
        adapter = self._adapter(orchestrator, [])
        with self.assertRaises(lifecycle_adapter.InstallError) as ctx:
            adapter.run(candidate_manifest=_manifest(),
                        artifact_source=os.path.join(self.tmp.name, "a.exe"))
        self.assertIn("не зафиксирована", str(ctx.exception))

    def test_no_fake_100_before_commit(self):
        calls = []
        # Оркестратор «дошёл» до commit, но вернул провал: 100% быть не должно.
        orchestrator = _FakeOrchestrator(
            stages=["compatibility", "activation", "integration", "commit"],
            ok=False, status="FAILED", error="control failed")
        adapter = self._adapter(orchestrator, calls)
        with self.assertRaises(lifecycle_adapter.InstallError):
            adapter.run(candidate_manifest=_manifest(),
                        artifact_source=os.path.join(self.tmp.name, "a.exe"))
        self.assertTrue(calls)
        self.assertTrue(all(percent < 100 for percent, _ in calls), calls)
        self.assertNotIn("завершение", [stage for _, stage in calls])


class CancellationTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.manager = ComponentManager(os.path.join(self.tmp.name, "components"))

    def _staged_dir(self, version="2.0.0"):
        path = self.manager.ensure_component_dir(
            lifecycle_adapter.COMPONENT_ID, version)
        with open(os.path.join(path, "Auraloom.exe"), "w",
                  encoding="utf-8") as fh:
            fh.write("staged")
        return path

    def _adapter(self, orchestrator, calls, cancel):
        orchestrator.manager = self.manager
        return lifecycle_adapter.LifecycleAdapter(
            orchestrator, manager=self.manager,
            progress=lambda percent, stage: calls.append((percent, stage)),
            cancel=cancel)

    def test_cancel_before_activate_discards_staging(self):
        staged = self._staged_dir()
        cancel = lifecycle_adapter.CancelToken()
        cancel.request()
        orchestrator = _FakeOrchestrator(stages=["compatibility"])
        adapter = self._adapter(orchestrator, [], cancel)
        with self.assertRaises(lifecycle_adapter.UpdateCancelled) as ctx:
            adapter.run(candidate_manifest=_manifest(),
                        artifact_source=os.path.join(self.tmp.name, "a.exe"))
        self.assertIn("не изменена", str(ctx.exception))
        self.assertFalse(os.path.isdir(staged))

    def test_cancel_after_activate_reports_controlled_recovery(self):
        staged = self._staged_dir()
        cancel = lifecycle_adapter.CancelToken()
        seen = []

        def on_stage(name):
            seen.append(name)
            if name == "activation":
                cancel.request()

        orchestrator = _FakeOrchestrator(
            stages=[("activation", "PASS"), ("integration", "PASS")],
            on_stage=on_stage, rollback={"ok": True})
        adapter = self._adapter(orchestrator, [], cancel)
        with self.assertRaises(lifecycle_adapter.UpdateCancelled) as ctx:
            adapter.run(candidate_manifest=_manifest(),
                        artifact_source=os.path.join(self.tmp.name, "a.exe"))
        self.assertIn("после активации", str(ctx.exception))
        self.assertIn("восстановлена", str(ctx.exception))
        self.assertFalse(os.path.isdir(staged))

    def test_cancel_after_commit_uses_controlled_recovery(self):
        # Оркестратор без поддержки отмены уже зафиксировал транзакцию:
        # отмена приходит во время вызова, поэтому нужен откат после факта.
        cancel = lifecycle_adapter.CancelToken()
        orchestrator = _NoProgressOrchestrator(
            transaction_id="tx-recover")
        orchestrator.before_return = cancel.request
        adapter = self._adapter(orchestrator, [], cancel)
        with self.assertRaises(lifecycle_adapter.UpdateCancelled) as ctx:
            adapter.run(candidate_manifest=_manifest(),
                        artifact_source=os.path.join(self.tmp.name, "a.exe"))
        self.assertIn("после активации", str(ctx.exception))
        self.assertEqual(len(orchestrator.rollback.calls), 1)
        self.assertEqual(orchestrator.rollback.calls[0][0],
                         lifecycle_adapter.COMPONENT_ID)


class UpdateLockTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = os.path.join(self.tmp.name, "update.lock")

    def test_second_instance_is_blocked(self):
        first = UpdateLock(self.path).acquire()
        try:
            second = UpdateLock(self.path)
            with self.assertRaises(LockBusy):
                second.acquire()
        finally:
            first.release()
        second.acquire()
        second.release()

    def test_stale_lock_from_dead_process_is_recovered(self):
        with open(self.path, "w", encoding="utf-8") as fh:
            json.dump({"pid": 999999, "created": time.time() - 3600,
                       "token": "dead"}, fh)
        lock = UpdateLock(self.path, pid_alive=lambda pid: False)
        lock.acquire()
        try:
            with open(self.path, encoding="utf-8") as fh:
                data = json.load(fh)
            self.assertEqual(data["pid"], os.getpid())
            self.assertNotEqual(data["token"], "dead")
        finally:
            lock.release()
        self.assertFalse(os.path.exists(self.path))

    def test_corrupt_old_lock_is_recovered(self):
        with open(self.path, "w", encoding="utf-8") as fh:
            fh.write("not-json")
        old = time.time() - 7200
        os.utime(self.path, (old, old))
        lock = UpdateLock(self.path, stale_after=60)
        lock.acquire()
        lock.release()
        self.assertFalse(os.path.exists(self.path))

    def test_live_process_lock_is_not_stolen(self):
        with open(self.path, "w", encoding="utf-8") as fh:
            json.dump({"pid": 4242, "created": time.time()}, fh)
        lock = UpdateLock(self.path, pid_alive=lambda pid: True)
        with self.assertRaises(LockBusy):
            lock.acquire()
        self.assertTrue(os.path.exists(self.path))


class PackagingLifecycleModulesTest(unittest.TestCase):
    def test_required_lifecycle_modules_are_in_app_tool_files(self):
        self.assertEqual(packaging_rules.app_tool_missing(ROOT), [])
        for name in lifecycle_adapter.REQUIRED_LIFECYCLE_MODULES:
            self.assertIn(name, packaging_rules.APP_TOOL_FILES)
            self.assertTrue(os.path.isfile(os.path.join(TOOLS, name)), name)
        # Engine Runtime обновляется через оркестратор, а его manifest-код
        # требует packaging_rules.
        for name in ("component_runtime.py", "packaging_rules.py"):
            self.assertIn(name, lifecycle_adapter.REQUIRED_LIFECYCLE_MODULES)
            self.assertIn(name, packaging_rules.APP_TOOL_FILES)

    def test_missing_lifecycle_module_is_detected(self):
        # Негативный тест: без файла проверка состава обязана его увидеть.
        fake_root = os.path.join(self.tmp_dir(), "root")
        os.makedirs(os.path.join(fake_root, "tools"))
        with open(os.path.join(fake_root, "tools", "component_contracts.py"),
                  "w", encoding="utf-8") as fh:
            fh.write("# present")
        missing = packaging_rules.app_tool_missing(fake_root)
        self.assertIn("component_manager.py", missing)
        self.assertIn("component_orchestrator.py", missing)
        self.assertIn("component_runtime.py", missing)
        self.assertNotIn("component_contracts.py", missing)

    def test_setup_pyinstaller_searches_tools_and_installer(self):
        import build_kit
        cmd = build_kit.installer_pyinstaller_cmd(
            "Auraloom-Setup", "main.py", "dist", "work")
        paths = [cmd[index + 1] for index, part in enumerate(cmd)
                 if part == "--paths"]
        self.assertIn(os.path.join(ROOT, "tools"), paths)
        self.assertIn(os.path.join(ROOT, "tools", "installer"), paths)
        # Каждый lifecycle-модуль лежит в одном из путей поиска PyInstaller.
        for name in lifecycle_adapter.REQUIRED_LIFECYCLE_MODULES:
            self.assertTrue(
                any(os.path.isfile(os.path.join(path, name))
                    for path in paths), name)

    def test_lifecycle_modules_are_reachable_from_setup_entry(self):
        """Замыкание импортов от main.py реально приводит к каждому модулю."""
        import ast
        search = [os.path.join(ROOT, "tools", "installer"),
                  os.path.join(ROOT, "tools")]

        def imports(path):
            with open(path, encoding="utf-8") as fh:
                tree = ast.parse(fh.read())
            names = set()
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    names.update(alias.name.split(".")[0]
                                 for alias in node.names)
                elif (isinstance(node, ast.ImportFrom) and node.level == 0
                      and node.module):
                    names.add(node.module.split(".")[0])
            return names

        seen, queue = set(), ["main"]
        while queue:
            name = queue.pop()
            if name in seen:
                continue
            seen.add(name)
            for directory in search:
                path = os.path.join(directory, name + ".py")
                if os.path.isfile(path):
                    queue.extend(imports(path) - seen)
                    break
        for module in lifecycle_adapter.REQUIRED_LIFECYCLE_MODULES:
            self.assertIn(module[:-len(".py")], seen, module)

    def tmp_dir(self):
        if not hasattr(self, "_tmp"):
            self._tmp = tempfile.TemporaryDirectory()
            self.addCleanup(self._tmp.cleanup)
        return self._tmp.name


class GuiFailedPathTest(unittest.TestCase):
    """_Worker.run: ошибка установщика приходит в сигнал failed, не в done."""

    def setUp(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self._env = {key: os.environ.get(key) for key in
                     ("LOCALAPPDATA", "APPDATA", "AURALOOM_REG_KEY")}
        os.environ["LOCALAPPDATA"] = os.path.join(self.tmp.name, "local")
        os.environ["APPDATA"] = os.path.join(self.tmp.name, "roaming")
        os.environ["AURALOOM_REG_KEY"] = (
            "Software\\Auraloom-LifecycleTests-" + os.path.basename(self.tmp.name))
        self.addCleanup(self._restore_env)
        from PySide6.QtWidgets import QApplication
        self.app = QApplication.instance() or QApplication([])
        import pages.progress as progress_page
        self.progress_page = progress_page

    def _restore_env(self):
        for key, value in self._env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def _wizard(self):
        options = types.SimpleNamespace(
            cb_desktop=types.SimpleNamespace(isChecked=lambda: False),
            cb_menu=types.SimpleNamespace(isChecked=lambda: False))
        return types.SimpleNamespace(
            action="install", package_dir=self.tmp.name,
            target=os.path.join(self.tmp.name, "Auraloom"), purge_data=False,
            installation=None, pages={"options": options})

    def test_install_error_reaches_failed_signal(self):
        worker = self.progress_page._Worker(self._wizard())
        failed, done = [], []
        worker.failed.connect(failed.append)
        worker.done.connect(done.append)
        with mock.patch.object(
                self.progress_page.install_service, "install",
                side_effect=self.progress_page.install_service.InstallError(
                    "boom")):
            worker.run()
        self.assertEqual(done, [])
        self.assertEqual(len(failed), 1)
        self.assertIn("InstallError: boom", failed[0])

    def test_worker_passes_cancel_token_to_installer(self):
        worker = self.progress_page._Worker(self._wizard())
        captured = {}

        def fake_install(*args, **kwargs):
            captured.update(kwargs)
            return {"action": "install"}

        done = []
        worker.done.connect(done.append)
        with mock.patch.object(self.progress_page.install_service,
                               "install", side_effect=fake_install):
            worker.run()
        self.assertIsInstance(captured.get("cancel_token"),
                              lifecycle_adapter.CancelToken)
        self.assertEqual(done, [{"action": "install"}])


if __name__ == "__main__":
    unittest.main()
