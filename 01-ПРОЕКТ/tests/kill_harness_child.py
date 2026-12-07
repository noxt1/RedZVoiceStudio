"""Child process for ``test_component_lifecycle_kill.py``.

The controller starts this script as a SEPARATE process, waits for a barrier
file written at a real code point of a real transaction, then terminates the
process externally (``Popen.kill`` / ``TerminateProcess``).  This script never
writes transaction state itself: markers, manifests, journal records, renames,
registry entries and backups are produced by the real modules
(``component_runtime``, ``component_orchestrator``, ``lifecycle_adapter``).

Barrier protocol (environment):

* ``AURALOOM_KILL_AT``     - barrier name to stop at (empty = never stop);
* ``AURALOOM_BARRIER_DIR`` - where ``reached-<name>.json`` is written;
* ``AURALOOM_DONE_MARKER`` - written only when the transaction completes.

At a barrier the process writes the marker (flushed and fsynced), then sleeps
forever; the controller kills it.  If the controller ever failed to kill it,
the process would be stopped by the test cleanup, never by faking an exit.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.dirname(HERE)
TOOLS = os.path.join(PROJECT, "tools")
INSTALLER = os.path.join(TOOLS, "installer")
for _path in (TOOLS, INSTALLER):
    if _path not in sys.path:
        sys.path.insert(0, _path)

KILL_AT = os.environ.get("AURALOOM_KILL_AT", "")
BARRIER_DIR = os.environ.get("AURALOOM_BARRIER_DIR", "")
DONE_MARKER = os.environ.get("AURALOOM_DONE_MARKER", "")

#: Critical files of the fake runtime tree used by the controller.
REQUIRED = (
    "python/python.exe",
    "Lib/site-packages/numpy/__init__.py",
)


def barrier(point: str) -> None:
    """Stop at *point* if the controller asked for it; otherwise return."""
    if not KILL_AT or point != KILL_AT:
        return
    os.makedirs(BARRIER_DIR, exist_ok=True)
    path = os.path.join(BARRIER_DIR, "reached-%s.json" % point)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump({"point": point, "pid": os.getpid(), "at": time.time()}, fh)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)  # the controller only ever sees a complete file
    while True:  # the controller terminates the process here
        time.sleep(1.0)


def finish(payload) -> None:
    text = json.dumps(payload, ensure_ascii=False)
    with open(DONE_MARKER, "w", encoding="utf-8") as fh:
        fh.write(text)
    print(text)


class BarrierJournal:
    """Real ``UpdateJournal`` plus a barrier on selected journal events."""

    def __init__(self, path: str, mapping: dict[str, str]) -> None:
        from update_journal import UpdateJournal

        self.inner = UpdateJournal(path)
        self.mapping = dict(mapping)

    def record(self, event, transaction) -> None:
        self.inner.record(event, transaction)
        point = self.mapping.get(str(event))
        if point:
            barrier(point)

    def read(self, limit: int = 100):
        return self.inner.read(limit)


# ---------------------------------------------------------------------------
# Engine Runtime (RuntimeUpdater)
# ---------------------------------------------------------------------------
def _partial_copy() -> None:
    """Replace ``copytree`` with a real partial copy that stops at the barrier.

    Used only for the STAGE kill point: the marker is already durably
    ``STAGING`` and the staged tree on disk is genuinely partial.
    """
    import component_runtime

    def partial_copytree(src, dst, *args, **kwargs):
        os.makedirs(dst, exist_ok=True)
        first = True
        for base, dirs, files in os.walk(src):
            dirs.sort()
            files.sort()
            rel = os.path.relpath(base, src)
            target = dst if rel == "." else os.path.join(dst, rel)
            os.makedirs(target, exist_ok=True)
            for name in files:
                shutil.copy2(os.path.join(base, name),
                             os.path.join(target, name))
                if first:
                    first = False
                    barrier("STAGE")

    component_runtime.shutil.copytree = partial_copytree


def _runtime_updater(args, journal, fault_hook=None, current_manifest=None):
    from component_runtime import RuntimeUpdater

    return RuntimeUpdater(
        args.runtime_root, args.control_root,
        current_manifest=current_manifest,
        user_data_roots=[args.user_data],
        journal=journal, fault_hook=fault_hook,
        rename_retries=5, rename_delay=0.02,
    )


def run_runtime_apply(args) -> None:
    from component_runtime import RuntimeUpdateError, build_manifest

    journal = BarrierJournal(args.journal, {
        "COMMITTED": "AFTER_COMMIT",
        "ROLLING_BACK": "ROLLBACK",
    })
    old_manifest = build_manifest(args.runtime_root,
                                  revision=args.old_revision,
                                  critical_paths=REQUIRED)
    candidate_manifest = build_manifest(args.candidate,
                                        revision=args.new_revision,
                                        critical_paths=REQUIRED)

    def fault(point: str) -> None:
        if point == "after_old_moved":
            barrier("ACTIVATE")
        elif point == "after_activate":
            barrier("ENGINE_SWITCH")
        elif point == "before_commit":
            if KILL_AT == "ROLLBACK":
                raise RuntimeUpdateError("harness: forced failure before commit")
            barrier("BEFORE_COMMIT")

    def compatibility(_ctx):
        barrier("VERIFY")  # verify_manifest + user-data check already passed
        return True

    def prepare(_ctx):
        return True

    def stop_process(_ctx):
        barrier("PREPARE")  # marker PREPARED is durable
        return True

    def health(_ctx):
        barrier("HEALTH")  # activation renames already happened
        return ("PASS", "harness health", {})

    if KILL_AT == "STAGE":
        _partial_copy()
    updater = _runtime_updater(args, journal, fault_hook=fault,
                               current_manifest=old_manifest)
    result = updater.apply(
        args.candidate, candidate_manifest,
        compatibility_hook=compatibility,
        prepare_hook=prepare,
        stop_process_hook=stop_process,
        health_checks=[health],
        stage_action="copy" if KILL_AT == "STAGE" else "auto",
    )
    finish({"ok": result.ok, "status": result.status, "error": result.error,
            "transaction_id": result.transaction_id,
            "rollback_ok": result.rollback_ok,
            "stages": [stage["name"] for stage in result.stages]})


def run_runtime_recover(args) -> None:
    journal = BarrierJournal(args.journal, {"ROLLING_BACK": "RECOVERY"})
    updater = _runtime_updater(args, journal)
    result = updater.recover()
    finish({"checked": result.checked, "actions": result.actions,
            "warnings": result.warnings})


# ---------------------------------------------------------------------------
# Application component (UpdateOrchestrator + LifecycleAdapter)
# ---------------------------------------------------------------------------
def _app_adapter(args):
    from component_manager import ComponentManager
    from component_orchestrator import UpdateOrchestrator
    from lifecycle_adapter import LifecycleAdapter, ProgressReporter

    manager = ComponentManager(args.components_root)
    journal = BarrierJournal(args.journal, {})
    orchestrator = UpdateOrchestrator(manager=manager, journal=journal)
    adapter = LifecycleAdapter(orchestrator=orchestrator, manager=manager,
                               journal=journal,
                               progress=ProgressReporter(), action="update")
    return adapter, manager


def run_app_apply(args) -> None:
    from component_contracts import sha256_file

    adapter, _manager = _app_adapter(args)
    target = os.path.abspath(args.target)
    app_dir = os.path.join(target, "app")
    staged = os.path.abspath(args.staged_app)
    adapter.ensure_base_component(target, "1.0.0")
    exe_sha = sha256_file(os.path.join(staged, "Auraloom.exe"))
    candidate = adapter.candidate_manifest(
        {"version": args.version, "build_id": args.version}, exe_sha)

    def activate(_ctx):
        # Same file switch as the installer actuator: replace app/ wholesale.
        if os.path.isdir(app_dir):
            shutil.rmtree(app_dir)
        if KILL_AT == "APP_SWITCH_GAP":
            barrier("APP_SWITCH_GAP")  # app/ removed, nothing in its place
        os.replace(staged, app_dir)
        if KILL_AT == "APP_SWITCH":
            barrier("APP_SWITCH")  # switch done, registry not updated yet
        return {"artifact_path": app_dir,
                "checksum": sha256_file(os.path.join(app_dir,
                                                     "Auraloom.exe"))}

    def integration(_ctx):
        exe = os.path.join(app_dir, "Auraloom.exe")
        return os.path.isfile(exe) and sha256_file(exe) == exe_sha

    def control(_ctx):
        return os.path.isfile(os.path.join(app_dir, "Auraloom.exe"))

    result = adapter.run(
        candidate_manifest=candidate,
        artifact_source=os.path.join(staged, "Auraloom.exe"),
        activation=activate,
        integration_check=integration,
        control_operation=control,
        context={"target": target},
        result_meta={"version": args.version,
                     "exe": os.path.join(app_dir, "Auraloom.exe"),
                     "action": "update"},
    )
    finish(result)


def run_app_recover(args) -> None:
    adapter, _manager = _app_adapter(args)
    recovered = adapter.recover_interrupted(os.path.abspath(args.target))
    finish({"recovered": recovered})


# ---------------------------------------------------------------------------
def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", required=True,
                        choices=("runtime-apply", "runtime-recover",
                                 "app-apply", "app-recover"))
    parser.add_argument("--journal", required=True)
    parser.add_argument("--runtime-root")
    parser.add_argument("--control-root")
    parser.add_argument("--user-data")
    parser.add_argument("--candidate")
    parser.add_argument("--old-revision", default="1.0.0")
    parser.add_argument("--new-revision", default="2.0.0")
    parser.add_argument("--components-root")
    parser.add_argument("--target")
    parser.add_argument("--staged-app")
    parser.add_argument("--version", default="2.0.0")
    args = parser.parse_args(argv)

    if not DONE_MARKER or not BARRIER_DIR:
        parser.error("AURALOOM_DONE_MARKER and AURALOOM_BARRIER_DIR are required")
    if args.mode.startswith("runtime"):
        for flag in ("runtime_root", "control_root", "user_data"):
            if not getattr(args, flag):
                parser.error("--%s is required for %s"
                             % (flag.replace("_", "-"), args.mode))
    if args.mode == "runtime-apply" and not args.candidate:
        parser.error("--candidate is required for runtime-apply")
    if args.mode.startswith("app"):
        for flag in ("components_root", "target"):
            if not getattr(args, flag):
                parser.error("--%s is required for %s"
                             % (flag.replace("_", "-"), args.mode))
    if args.mode == "app-apply" and not args.staged_app:
        parser.error("--staged-app is required for app-apply")

    {
        "runtime-apply": run_runtime_apply,
        "runtime-recover": run_runtime_recover,
        "app-apply": run_app_apply,
        "app-recover": run_app_recover,
    }[args.mode](args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
