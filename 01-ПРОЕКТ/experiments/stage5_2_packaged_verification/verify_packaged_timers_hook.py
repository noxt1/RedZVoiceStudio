"""PyInstaller runtime hook: in-process checks inside the packaged Auraloom.

Verification builds only. When ``AURALOOM_VERIFY_TIMERS`` names a JSON file,
this hook runs *inside the frozen ONEDIR process* before the normal entry
script:

  * builds ``AppState`` exactly like ``tests/test_stage5_2_r03_timers.py``
    (workspace redirected to a temp dir), calls ``shutdown()`` and records
    every child QTimer that is still active;
  * records the frozen app's engine path resolution and which runtime
    ``tools/`` modules are present next to the executable.

It then writes the JSON result and exits the process, so the GUI never starts.
Without the environment variable the hook does nothing.
"""

import json
import os
import sys
import tempfile


def _run() -> None:
    path = os.environ.get("AURALOOM_VERIFY_TIMERS", "")
    if not path:
        return
    result = {
        "frozen": bool(getattr(sys, "frozen", False)),
        "executable": sys.executable,
        "meipass": getattr(sys, "_MEIPASS", ""),
    }
    code = 1
    try:
        from PySide6.QtCore import QCoreApplication, QTimer

        QCoreApplication.instance() or QCoreApplication([])
        import app_state

        tmp = tempfile.mkdtemp(prefix="stage5_2_packaged_")
        app_state.sp.workspace = lambda: tmp
        state = app_state.AppState()
        before = [(t.interval(), t.isActive())
                  for t in state.findChildren(QTimer)]
        state.shutdown()
        timers = state.findChildren(QTimer)
        active = [(t.interval(), t.timerId()) for t in timers if t.isActive()]
        result.update({
            "timers": len(timers),
            "active_before": before,
            "active_after_shutdown": active,
            "status": "PASS" if timers and not active else "FAIL",
        })
        state.shutdown()  # must be idempotent
        code = 0 if result["status"] == "PASS" else 1
    except Exception as exc:  # noqa: BLE001
        result.update({"status": "ERROR",
                       "error": f"{type(exc).__name__}: {exc}"})
    try:
        import studio_paths as sp

        tools = os.path.join(sp.resource_dir(), "tools")
        result["paths"] = {
            "engine_dir": sp.engine_dir(),
            "engine_python": sp.engine_python(),
            "resource_dir": sp.resource_dir(),
            "tools_present": {
                name: os.path.isfile(os.path.join(tools, name))
                for name in ("tts_memory.py", "synth_scheduler.py",
                             "tts_backends.py", "live_translate.py")},
        }
    except Exception as exc:  # noqa: BLE001
        result["paths_error"] = f"{type(exc).__name__}: {exc}"
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)
    # Windowed builds have sys.stdout = None: flush must never stop the exit.
    try:
        if sys.stdout is not None:
            sys.stdout.flush()
    except Exception:  # noqa: BLE001
        pass
    os._exit(code)


_run()
