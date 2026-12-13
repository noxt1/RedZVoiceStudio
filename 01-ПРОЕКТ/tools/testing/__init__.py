"""Auraloom Testing System: real-EXE GUI runner, render-loop probe, evidence.

The package is deliberately dependency-light (ctypes + Pillow, both already in
the project) because it must run against a *frozen* Auraloom.exe from a normal
Windows desktop session.  Nothing here imports Qt or the application code.

Modules
-------
win32_tools
    Win32 window/process/desktop primitives, real desktop capture and the
    clearly-labelled forced window capture.
render_loop
    Render-loop telemetry (startup.log) parsing, sampling and the R3 verdict.
gui_runner
    Launches a built Auraloom.exe in an isolated profile, drives the GUI and
    records every action, screenshot and measurement.
evidence
    Collects one diagnostic ZIP: build/EXE identity, process, window, logs,
    Windows errors, resources, engine/model state, scenario history.

Entry points::

    python tools/testing/gui_runner.py --exe <Auraloom.exe> --expected-sha256 <sha>
    python tools/testing/evidence.py --run-dir <run dir> --out <bundle.zip>
"""
