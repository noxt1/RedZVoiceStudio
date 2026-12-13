"""Auraloom GUI Test Runner - drive the BUILT Auraloom.exe on the real desktop.

It verifies the artifact first (path, SHA-256, version), launches it in an
isolated profile, finds the real Windows window, observes the render loop,
performs real mouse/keyboard actions, takes REAL desktop screenshots (and
separately labelled PrintWindow captures), checks for hangs and writes a full
action history plus machine-readable results.

    python tools/testing/gui_runner.py --exe <Auraloom.exe> \
        --expected-sha256 <SHA256> --out <run dir> --scenario navigation

Statuses are PASS / FAIL / BLOCKED / NOT TESTED.  Launching a process is not
proof of a working GUI and one screenshot is not proof of continuous
rendering: the render-loop verdict and per-page image changes are separate
checks.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
import traceback

if __package__ in (None, ""):  # `python tools/testing/gui_runner.py`
    sys.path.insert(0, os.path.dirname(os.path.dirname(
        os.path.dirname(os.path.abspath(__file__)))))
    from tools.testing import render_loop
    from tools.testing import win32_tools as w32
else:
    from . import render_loop
    from . import win32_tools as w32

PASS, FAIL, BLOCKED, NOT_TESTED = "PASS", "FAIL", "BLOCKED", "NOT TESTED"

NAV_ITEMS = ["home", "live", "voices", "models", "settings", "history",
             "phrases"]
# main.qml layout constants (Theme.qml): logo block 182 px, item 36, spacing 4.
NAV_TOP, NAV_ITEM_H, NAV_ITEM_SPACING = 182, 36, 4


class Check:
    def __init__(self, cid: str, status: str = NOT_TESTED, detail: str = "",
                 evidence: list[str] | None = None) -> None:
        self.id = cid
        self.status = status
        self.detail = detail
        self.evidence = evidence or []

    def as_dict(self) -> dict:
        return {"id": self.id, "status": self.status,
                "detail": self.detail, "evidence": self.evidence}


class GuiRun:
    def __init__(self, exe: str, out_dir: str, scenario: str,
                 expected_sha256: str = "", profile_dir: str = "",
                 engine_link: str = "", model_home: str = "",
                 skip_setup: bool = True, startup_timeout: float = 90.0,
                 keep_running: bool = False, auto_start_engine: bool = False,
                 seed_reference: str = "",
                 engine_timeout: float = 240.0,
                 evidence_out: str = "") -> None:
        self.exe = os.path.abspath(exe)
        self.out_dir = os.path.abspath(out_dir)
        self.shots_dir = os.path.join(self.out_dir, "screenshots")
        self.logs_dir = os.path.join(self.out_dir, "logs")
        self.scenario = scenario
        self.expected_sha256 = (expected_sha256 or "").upper()
        self.profile_dir = os.path.abspath(
            profile_dir or os.path.join(self.out_dir, "profile"))
        self.engine_link = engine_link
        self.model_home = model_home
        self.skip_setup = skip_setup
        self.startup_timeout = startup_timeout
        self.keep_running = keep_running
        self.auto_start_engine = auto_start_engine
        self.seed_reference = seed_reference
        self.engine_timeout = engine_timeout
        self.evidence_out = evidence_out
        self.engine_info: dict = {}
        self.checks: list[Check] = []
        self.actions: list[dict] = []
        self.resources: list[dict] = []
        self.proc = None
        self.proc_info = None
        self.window = None
        self.all_window_pids: set[int] = set()
        self.launch_env: dict = {}
        self.exe_identity: dict = {}
        self.relaunch_pid = None
        self._shot_no = 0
        self._prev_desktop = None
        self._prev_desktop_hash = ""
        self._started = time.time()
        for directory in (self.out_dir, self.shots_dir, self.logs_dir):
            os.makedirs(directory, exist_ok=True)

    # ------------------------------------------------------------ helpers
    def check(self, cid: str, status: str, detail: str = "",
              evidence: list[str] | None = None) -> Check:
        item = Check(cid, status, detail, evidence)
        self.checks.append(item)
        self.action("check", {"id": cid}, {"status": status, "detail": detail})
        return item

    def action(self, name: str, params: dict, result: dict) -> None:
        entry = {"t": round(time.time() - self._started, 3),
                 "wall": time.strftime("%Y-%m-%dT%H:%M:%S"),
                 "action": name, "params": params, "result": result}
        self.actions.append(entry)
        with open(os.path.join(self.out_dir, "actions.jsonl"), "a",
                  encoding="utf-8") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False, default=str) + "\n")

    def resource_sample(self, label: str) -> dict:
        processes = []
        if self.proc:
            launcher = w32.process_info(self.proc.pid)
            if launcher:
                launcher_role = "launcher"
                processes.append({"role": launcher_role,
                                  **launcher.as_dict()})
        if self.window:
            gui_pid = self.window_pid()
            gui = w32.process_info(gui_pid)
            if gui and all(p["pid"] != gui_pid for p in processes):
                processes.append({"role": "gui", **gui.as_dict()})
        gpu = w32.nvidia_smi()
        sample = {"t": round(time.time() - self._started, 3), "label": label,
                  "processes": processes,
                  "system_memory": w32.memory_status(),
                  "gpu": gpu}
        self.resources.append(sample)
        return sample

    def shot(self, label: str, hwnd: int | None = None,
             forced: bool = True) -> dict:
        """Take a REAL desktop capture; optionally a labelled forced one."""
        self._shot_no += 1
        info = w32.window_info(hwnd or self.window)
        desktop = w32.capture_desktop(info.rect)
        name = f"{self._shot_no:03d}_{w32.sanitize_name(label)}"
        desktop_path = os.path.join(self.shots_dir, f"desktop_{name}.png")
        meta = {"label": label, "window": info.as_dict(),
                "method_desktop": "REAL_DESKTOP_CAPTURE: BitBlt from screen DC",
                "desktop_path": desktop_path,
                "desktop_hash": w32.image_hash(desktop),
                "desktop_stats": w32.image_stats(desktop)}
        if self._prev_desktop is not None:
            meta["diff_vs_previous_desktop"] = w32.image_diff(
                self._prev_desktop, desktop)
        w32.save_image(desktop, desktop_path)
        if forced:
            forced_img = w32.capture_window_forced(info.hwnd)
            forced_path = os.path.join(self.shots_dir,
                                       f"printwindow_{name}.png")
            w32.save_image(forced_img, forced_path)
            meta.update({
                "method_forced": "FORCED_WINDOW_CAPTURE: PrintWindow "
                                 "(PW_RENDERFULLCONTENT) - may force a repaint; "
                                 "NOT proof of normal rendering",
                "forced_path": forced_path,
                "forced_hash": w32.image_hash(forced_img),
                "forced_stats": w32.image_stats(forced_img),
                "desktop_vs_forced_diff": w32.image_diff(desktop, forced_img)})
        with open(os.path.join(self.shots_dir, f"{name}.json"), "w",
                  encoding="utf-8") as fh:
            json.dump(meta, fh, ensure_ascii=False, indent=2)
        self._prev_desktop = desktop
        self._prev_desktop_hash = meta["desktop_hash"]
        return meta

    def _client_point(self, qml_x: float, qml_y: float) -> tuple[int, int]:
        info = w32.window_info(self.window)
        ox, oy = info.client_origin
        return (int(round(ox + qml_x * info.scale)),
                int(round(oy + qml_y * info.scale)))

    def _sidebar_width(self) -> int:
        info = w32.window_info(self.window)
        width = info.client_rect[2] - info.client_rect[0]
        return max(196, min(224, round(width * 0.13)))

    def _nav_point(self, index: int) -> tuple[int, int]:
        sidebar = self._sidebar_width()
        y = NAV_TOP + index * (NAV_ITEM_H + NAV_ITEM_SPACING) + NAV_ITEM_H / 2
        return self._client_point(sidebar / 2, y)

    def _recent_qml_errors(self, since_size: int) -> list[str]:
        path = os.path.join(self.profile_dir, "Auraloom", "workspace", "logs",
                            "qt_messages.log")
        try:
            with open(path, encoding="utf-8", errors="replace") as fh:
                fh.seek(since_size)
                tail = fh.read()
        except OSError:
            return []
        return [line for line in tail.splitlines()
                if ("Error" in line or "error" in line
                    or "TypeError" in line)]

    def _qt_log_size(self) -> int:
        path = os.path.join(self.profile_dir, "Auraloom", "workspace", "logs",
                            "qt_messages.log")
        try:
            return os.path.getsize(path)
        except OSError:
            return 0

    # ------------------------------------------------------------- profile
    def prepare_profile(self) -> dict:
        os.makedirs(os.path.join(self.profile_dir, "Auraloom"), exist_ok=True)
        result = {"profile_dir": self.profile_dir, "links": [], "env": {}}
        if self.engine_link:
            link = os.path.join(self.profile_dir, "Auraloom", "engine")
            if not os.path.exists(link):
                os.makedirs(os.path.dirname(link), exist_ok=True)
                code = subprocess.run(
                    ["cmd", "/c", "mklink", "/J", link,
                     os.path.abspath(self.engine_link)],
                    capture_output=True, text=True)
                result["links"].append({"path": link,
                                        "target": os.path.abspath(self.engine_link),
                                        "exit": code.returncode,
                                        "output": (code.stdout or
                                                   code.stderr).strip()})
            else:
                result["links"].append({"path": link, "target": "existing"})
        env = dict(os.environ)
        env["LOCALAPPDATA"] = self.profile_dir
        env.pop("AURALOOM_WORKSPACE", None)
        env["AURALOOM_DEBUG_LOG_STARTUP"] = "1"
        if self.skip_setup:
            env["AURALOOM_SKIP_SETUP"] = "1"
        if self.model_home:
            env["AURALOOM_MODEL_HOME"] = os.path.abspath(self.model_home)
        workspace = os.path.join(self.profile_dir, "Auraloom", "workspace")
        os.makedirs(workspace, exist_ok=True)
        settings_path = os.path.join(workspace, "ui_settings.json")
        if self.auto_start_engine:
            settings = {}
            if os.path.isfile(settings_path):
                try:
                    with open(settings_path, encoding="utf-8") as fh:
                        settings = json.load(fh)
                except (OSError, json.JSONDecodeError):
                    settings = {}
            settings.update({"setup_done": True, "auto_start_engine": True,
                             "auto_start_explicit": True})
            with open(settings_path, "w", encoding="utf-8") as fh:
                json.dump(settings, fh, ensure_ascii=False, indent=2)
            result["seeded_settings"] = {
                "path": settings_path,
                "keys": ["setup_done", "auto_start_engine",
                         "auto_start_explicit"]}
        if self.seed_reference:
            reference = os.path.join(workspace, "reference.wav")
            shutil.copyfile(self.seed_reference, reference)
            result["seeded_reference"] = {
                "source": os.path.abspath(self.seed_reference),
                "dest": reference,
                "size": os.path.getsize(reference)}
        self.launch_env = env
        result["env"] = {
            "LOCALAPPDATA": env["LOCALAPPDATA"],
            "AURALOOM_DEBUG_LOG_STARTUP": "1",
            "AURALOOM_SKIP_SETUP": "1" if self.skip_setup else "",
            "AURALOOM_MODEL_HOME": env.get("AURALOOM_MODEL_HOME", ""),
            "QT_D3D_NO_VBLANK_THREAD": env.get(
                "QT_D3D_NO_VBLANK_THREAD", "<app default>")}
        return result

    # ------------------------------------------------------------- identity
    def verify_identity(self) -> dict:
        identity = {"path": self.exe, "exists": os.path.isfile(self.exe)}
        if identity["exists"]:
            identity.update({
                "size": os.path.getsize(self.exe),
                "mtime": time.strftime(
                    "%Y-%m-%dT%H:%M:%S",
                    time.localtime(os.path.getmtime(self.exe))),
                "sha256": w32.file_sha256(self.exe),
                "version": w32.file_version(self.exe)})
        identity["expected_sha256"] = self.expected_sha256
        identity["sha_match"] = (
            identity.get("sha256", "") == self.expected_sha256
            if self.expected_sha256 else None)
        self.exe_identity = identity
        return identity

    # --------------------------------------------------------------- launch
    def launch(self, label: str = "first") -> dict:
        stdout = open(os.path.join(self.logs_dir, f"exe_{label}_stdout.txt"),
                      "wb")
        stderr = open(os.path.join(self.logs_dir, f"exe_{label}_stderr.txt"),
                      "wb")
        started = time.time()
        self.proc = subprocess.Popen(
            [self.exe], cwd=os.path.dirname(self.exe), env=self.launch_env,
            stdout=stdout, stderr=stderr)
        self._launch_epoch = started
        self.proc_info = w32.process_info(self.proc.pid)
        result = {"launcher_pid": self.proc.pid,
                  "launcher_ppid": os.getpid(),
                  "launcher_info": (self.proc_info.as_dict()
                                    if self.proc_info else None),
                  "started": time.strftime("%Y-%m-%dT%H:%M:%S"),
                  "started_monotonic": started}
        self.action("launch_exe", {"exe": self.exe, "label": label}, result)
        return result

    def wait_window(self, timeout: float) -> dict:
        deadline = time.monotonic() + timeout
        result = {"found": None, "waited_s": 0.0, "candidates": []}
        while time.monotonic() < deadline:
            if self.proc.poll() is not None:
                result["process_exited"] = self.proc.returncode
                break
            tree = {row["pid"] for row in w32.process_tree(self.proc.pid)}
            tree.add(self.proc.pid)
            candidates = []
            for pid in tree:
                for info in w32.find_windows(pid=pid, visible_only=False):
                    if info.title and info.class_name:
                        candidates.append(info)
            # the bootloader may exit and leave an orphan child: accept a
            # window process only if it runs THIS exe and started after us
            for hwnd in w32.enum_windows():
                info = w32.window_info(hwnd)
                if info.pid in tree or not info.title:
                    continue
                proc = w32.process_info(info.pid)
                if (proc and os.path.normcase(os.path.abspath(proc.path))
                        == os.path.normcase(self.exe)
                        and proc.created_unix >= self._launch_epoch - 2):
                    tree.add(info.pid)
                    candidates.append(info)
            self.all_window_pids = tree
            result["candidates"] = [c.as_dict() for c in candidates]
            visible = [c for c in candidates if c.visible and not c.minimized]
            if visible:
                visible.sort(key=lambda c: (c.rect[2] - c.rect[0])
                             * (c.rect[3] - c.rect[1]), reverse=True)
                self.window = visible[0].hwnd
                result["found"] = visible[0].as_dict()
                result["waited_s"] = round(timeout - (deadline - time.monotonic()), 2)
                break
            time.sleep(0.2)
        self.action("wait_window", {"timeout": timeout}, result)
        return result

    def startup_log(self) -> str:
        return os.path.join(self.profile_dir, "Auraloom", "workspace", "logs",
                            "startup.log")

    # ------------------------------------------------------------- scenarios
    def scenario_smoke(self) -> None:
        self.check_window("smoke")
        self.check_renderloop_startup()
        self.check_ui_elements()
        meta = self.shot("smoke_main")
        self.check("smoke.screenshot", PASS if meta else FAIL,
                   f"desktop hash {meta.get('desktop_hash')}",
                   [meta.get("desktop_path", "")])
        self.close_app()

    def scenario_navigation(self) -> None:
        self.check_window("navigation")
        self.check_renderloop_startup()
        self.check_ui_elements()
        self.navigate_pages()
        self.keyboard_probe()
        self.close_app()

    def scenario_full(self) -> None:
        self.check_window("full")
        self.check_renderloop_startup()
        self.check_ui_elements()
        self.navigate_pages()
        self.keyboard_probe()
        if self.auto_start_engine:
            self.check_engine()
        else:
            self.check("engine.started", NOT_TESTED,
                       "auto-start not requested for this run")
        self.shot("full_before_close")
        self.close_app()
        self.relaunch()

    # ------------------------------------------------------------- checks
    def check_window(self, label: str) -> None:
        waited = self.wait_window(self.startup_timeout)
        if not waited.get("found"):
            self.check(f"{label}.window", FAIL,
                       f"no visible window within {self.startup_timeout}s "
                       f"(process_exited={waited.get('process_exited')})")
            return
        found = waited["found"]
        ok = (found["visible"] and not found["minimized"]
              and found["cloaked"] in (0, -1))
        self.check(
            f"{label}.window", PASS if ok else FAIL,
            f"hwnd={found['hwnd']} title={found['title']!r} "
            f"pid={found['pid']} size={found['rect'][2]-found['rect'][0]}x"
            f"{found['rect'][3]-found['rect'][1]} cloaked={found['cloaked']} "
            f"waited={waited['waited_s']}s")
        self.check(f"{label}.title", PASS if "Auraloom" in found["title"]
                   else FAIL, f"title={found['title']!r}")
        self.check(f"{label}.visible_not_cloaked",
                   PASS if found["visible"] and found["cloaked"] == 0 else FAIL,
                   f"visible={found['visible']} cloaked={found['cloaked']}")
        self.check(f"{label}.responding", PASS if found["responding"] else FAIL,
                   f"WM_NULL answered={found['responding']}")
        w32.bring_to_front(self.window)
        time.sleep(0.3)
        self.resource_sample(f"{label}:window-found")

    def check_renderloop_startup(self, label: str = "renderloop") -> None:
        log = self.startup_log()
        result = render_loop.observe_startup(
            self.window, self.window_pid(), log, timeout=15,
            sample_seconds=3.0, interval=0.25)
        probe = result.get("probe")
        verdict = probe.verdict if probe else "NO_PROBE"
        reasons = probe.reasons if probe else []
        self.action("render_loop_startup",
                    {"startup_log": log},
                    {"verdict": verdict, "reasons": reasons,
                     "veil_before": result.get("veil_before"),
                     "veil_after": result.get("veil_after"),
                     "forced_only": result.get("forced_only"),
                     "desktop_distinct": probe.desktop_distinct if probe else 0,
                     "forced_distinct": probe.forced_distinct if probe else 0})
        ok = verdict in (render_loop.RENDERING, render_loop.STATIC_IDLE)
        self.check(f"{label}.startup", PASS if ok else FAIL,
                   f"verdict={verdict}; {', '.join(reasons) or 'ok'}")
        # wait for the veil to finish (or be forced) before interacting
        deadline = time.monotonic() + 20
        veil = result.get("veil_after") or {}
        while time.monotonic() < deadline and not veil.get("done"):
            time.sleep(0.25)
            events = render_loop.read_trace(log, pid=self.window_pid())
            veil = render_loop.veil_events(events)
        if veil.get("done") and not veil.get("forced"):
            self.check(f"{label}.veil_finished_normally", PASS,
                       "veil done without force-finish")
        elif veil.get("forced"):
            self.check(f"{label}.veil_finished_normally", FAIL,
                       "veil was force-finished by the watchdog (animations "
                       "did not advance)")
        elif veil.get("excluded"):
            self.check(f"{label}.veil_finished_normally", NOT_TESTED,
                       "veil excluded by AURALOOM_DEBUG_NO_STARTUP_VEIL")
        else:
            self.check(f"{label}.veil_finished_normally", FAIL,
                       f"veil not done after 20s: {veil}")

    def window_pid(self) -> int:
        return w32.window_info(self.window).pid

    # ------------------------------------------------------- engine / models
    def _engine_log(self) -> str:
        return os.path.join(self.profile_dir, "Auraloom", "workspace", "logs",
                            "live_engine.log")

    def _engine_events(self) -> dict:
        """Parse the GUI<->engine log; keep only technical, non-speech fields."""
        path = self._engine_log()
        counts: dict[str, int] = {}
        safe: dict = {"ready": None, "models": None, "errors": 0,
                      "tts_state": "", "lines": 0}
        try:
            with open(path, encoding="utf-8", errors="replace") as fh:
                for line in fh:
                    safe["lines"] += 1
                    if not line.startswith("[engine>] "):
                        continue
                    try:
                        payload = json.loads(line[len("[engine>] "):])
                    except json.JSONDecodeError:
                        continue
                    event = str(payload.get("event") or "?")
                    counts[event] = counts.get(event, 0) + 1
                    if event == "ready":
                        safe["ready"] = {
                            key: payload.get(key) for key in
                            ("load_ms", "asr_ms", "mt_ms", "tts_ms")
                            if key in payload}
                    elif event == "models":
                        safe["models"] = {
                            "asr": [{"name": m.get("name"),
                                     "active": m.get("active")}
                                    for m in payload.get("asr") or []],
                            "asr_current": payload.get("asr_current"),
                            "mt": [{"pair": m.get("pair"),
                                    "installed": m.get("installed")}
                                   for m in payload.get("mt") or []],
                            "tts": [{"id": m.get("id"),
                                     "installed": m.get("installed"),
                                     "active": m.get("active"),
                                     "license_blocked": m.get("license_blocked")}
                                    for m in payload.get("tts") or []],
                            "tts_current": payload.get("tts_current"),
                            "tts_active": payload.get("tts_active"),
                            "tts_state": payload.get("tts_state")}
                    elif "tts_state" in payload:
                        safe["tts_state"] = str(payload.get("tts_state"))
                    if "error" in event:
                        safe["errors"] += 1
        except OSError:
            pass
        safe["event_counts"] = counts
        return safe

    def check_engine(self) -> None:
        """Is the UI really connected to a running Engine with real models?"""
        deadline = time.monotonic() + self.engine_timeout
        engine_proc = None
        events: dict = {}
        while time.monotonic() < deadline:
            if self.proc is None or self.proc.poll() is not None:
                break
            gui_pid = self.window_pid() if self.window else None
            candidates = []
            for row in w32.process_table():
                info = w32.process_info(row["pid"])
                if info and "live_translate.py" in info.cmdline:
                    if gui_pid is None or row["ppid"] == gui_pid or \
                            row["pid"] in {r["pid"] for r in
                                           w32.process_tree(gui_pid)}:
                        candidates.append(info)
            if candidates:
                engine_proc = candidates[0]
            events = self._engine_events()
            if events.get("ready") is not None:
                break
            time.sleep(0.5)
        events = self._engine_events()
        ready = events.get("ready") is not None
        models = events.get("models") or {}
        self.engine_info = {
            "process": engine_proc.as_dict() if engine_proc else None,
            "ready": events.get("ready"), "models": models,
            "tts_state": events.get("tts_state"),
            "event_counts": events.get("event_counts"),
            "log_lines": events.get("lines"), "error_events": events.get("errors")}
        self.action("engine_check", {"timeout": self.engine_timeout},
                    self.engine_info)
        self.resource_sample("engine")
        self.check("engine.process_started", PASS if engine_proc else FAIL,
                   f"pid={engine_proc.pid} path={engine_proc.path}"
                   if engine_proc else "engine process not found")
        self.check("engine.ready_event", PASS if ready else FAIL,
                   json.dumps(events.get("ready")) if ready
                   else f"no ready event within {self.engine_timeout}s "
                        f"(events={events.get('event_counts')}, "
                        f"errors={events.get('errors')})")
        asr_ok = bool(models.get("asr"))
        mt_installed = [m.get("pair") for m in models.get("mt") or []
                        if m.get("installed")]
        tts_installed = [m.get("id") for m in models.get("tts") or []
                         if m.get("installed")]
        self.check("engine.models_reported", PASS if models else BLOCKED,
                   (f"asr={len(models.get('asr') or [])} "
                    f"mt_installed={mt_installed} "
                    f"tts_installed={tts_installed}") if models else
                   "the GUI did not request a models report; model state is "
                   "covered by tools/testing/engine_probe.py")
        self.check("engine.model_loaded",
                   PASS if models.get("asr_current") or models.get("tts_active")
                   else BLOCKED,
                   f"asr_current={models.get('asr_current')} "
                   f"tts_active={models.get('tts_active')} "
                   f"tts_state={models.get('tts_state')}")
        meta = self.shot("engine_ready")
        self.check("engine.ui_screenshot", PASS if meta else FAIL,
                   meta.get("desktop_path", ""))

    def check_ui_elements(self) -> None:
        info = w32.window_info(self.window)
        self.check("ui.window_size",
                   PASS if (info.client_rect[2] - info.client_rect[0]) >= 1120
                   and (info.client_rect[3] - info.client_rect[1]) >= 720
                   else FAIL,
                   f"client={info.client_rect[2]-info.client_rect[0]}x"
                   f"{info.client_rect[3]-info.client_rect[1]} "
                   f"(minimum 1120x720)")
        uia = w32.uia_dump(self.window)
        elements = uia.get("elements") or []
        self.action("uia_dump", {"hwnd": self.window},
                    {"ok": uia.get("ok"), "count": len(elements),
                     "elements": elements[:80]})
        self.check("ui.accessibility_tree",
                   PASS if uia.get("ok") else BLOCKED,
                   f"UIA descendants={len(elements)}")
        meta = self.shot("main_ui")
        stats = meta.get("desktop_stats") or {}
        non_blank = bool(stats.get("extrema")) and any(
            hi != lo for lo, hi in stats.get("extrema", []))
        self.check("ui.main_ui_painted", PASS if non_blank else FAIL,
                   f"desktop extrema={stats.get('extrema')} "
                   f"mean_luma={stats.get('mean_luma')}")
        # screen must show the same content as the window (not another window)
        diff = meta.get("desktop_vs_forced_diff") or {}
        if diff.get("mean_abs_diff") is not None:
            self.check("ui.screen_matches_window",
                       PASS if diff["mean_abs_diff"] < 25 else FAIL,
                       f"mean abs diff desktop vs PrintWindow = "
                       f"{diff['mean_abs_diff']} (forced capture is "
                       f"diagnostics, not rendering proof)")

    def navigate_pages(self) -> None:
        self.action("nav", {}, {"note": "sidebar clicks"})
        seen = {}
        for index, key in enumerate(NAV_ITEMS):
            x, y = self._nav_point(index)
            before = self._prev_desktop_hash
            qt_size = self._qt_log_size()
            clicked = w32.click_at(x, y)
            t0 = time.monotonic()
            changed = False
            meta = None
            while time.monotonic() - t0 < 3.0:
                time.sleep(0.2)
                meta = self.shot(f"nav_{key}", forced=False)
                if meta["desktop_hash"] != before:
                    changed = True
                    break
            response = round(time.monotonic() - t0, 2)
            errors = self._recent_qml_errors(qt_size)
            seen[key] = meta["desktop_hash"] if meta else ""
            self.action("click_nav", {"index": index, "key": key,
                                      "point": [x, y]},
                        {"click": clicked, "changed": changed,
                         "response_s": response,
                         "qml_errors": errors[:10]})
            self.check(f"nav.{key}.opens",
                       PASS if changed else FAIL,
                       f"clicked at {x},{y}; screen changed={changed} in "
                       f"{response}s")
            self.check(f"nav.{key}.no_qml_error",
                       PASS if not errors else FAIL,
                       "; ".join(errors[:3]))
            self.resource_sample(f"nav:{key}")
        self.check("nav.all_pages_distinct",
                   PASS if len({h for h in seen.values() if h}) >= len(NAV_ITEMS) - 1
                   else FAIL,
                   f"distinct main screens: {len({h for h in seen.values() if h})}"
                   f"/{len(NAV_ITEMS)}")
        # back to home
        x, y = self._nav_point(0)
        w32.click_at(x, y)
        time.sleep(0.6)

    def keyboard_probe(self) -> None:
        """Tab reaches the navigation and the focus ring is painted."""
        qt_size = self._qt_log_size()
        before = self._prev_desktop_hash
        for _ in range(6):
            w32.key_press(w32.VK["tab"])
            time.sleep(0.15)
        time.sleep(0.4)
        meta = self.shot("keyboard_focus", forced=False)
        changed = meta["desktop_hash"] != before
        self.check("gui.keyboard_focus_visible", PASS if changed else FAIL,
                   f"screen changed after Tab presses={changed}")
        errors = self._recent_qml_errors(qt_size)
        self.check("gui.keyboard_no_qml_error", PASS if not errors else FAIL,
                   "; ".join(errors[:3]))
        w32.key_press(w32.VK["escape"])

    # ---------------------------------------------------------------- close
    def close_app(self, label: str = "first", timeout: float = 25.0) -> None:
        if not self.proc:
            return
        pid = self.proc.pid
        if self.window:
            w32.post_close(self.window)
        t0 = time.monotonic()
        code = None
        while time.monotonic() - t0 < timeout:
            code = self.proc.poll()
            if code is not None:
                break
            time.sleep(0.2)
        tree = w32.process_tree(pid)
        leftovers = [row for row in tree if w32.process_alive(row["pid"])]
        result = {"exit_code": code, "waited_s": round(time.monotonic() - t0, 2),
                  "leftovers": leftovers}
        if code is None or leftovers:
            # only processes we launched are terminated, identified by
            # pid + the EXE path recorded at launch
            result["terminated"] = self._terminate_own_tree(pid)
            code = self.proc.poll()
        self.action("close_app", {"label": label}, result)
        self.check(f"close.{label}.exits_cleanly", PASS if code == 0 else FAIL,
                   f"exit_code={code} waited={result['waited_s']}s "
                   f"leftovers={len(leftovers)}")
        self.proc = None
        self.window = None

    def _belongs_to_run(self, info) -> bool:
        """Identity by EXE path or by our profile in the child command line."""
        if not info:
            return False
        if os.path.normcase(os.path.abspath(info.path)) == \
                os.path.normcase(self.exe):
            return True
        profile = os.path.normcase(os.path.abspath(self.profile_dir))
        return bool(profile and profile in os.path.normcase(info.cmdline))

    def _terminate_own_tree(self, pid: int) -> list[int]:
        """Terminate only processes of THIS run (path/cmdline verified)."""
        killed = []
        targets = {row["pid"] for row in w32.process_tree(pid)}
        targets |= set(self.all_window_pids) | {pid}
        for target in sorted(targets):
            info = w32.process_info(target)
            if self._belongs_to_run(info):
                subprocess.run(["taskkill", "/PID", str(target), "/T", "/F"],
                               capture_output=True)
                killed.append(target)
        return killed

    def relaunch(self) -> None:
        if not self.proc:
            self.window = None
            self.launch(label="second")
            self.check_window("relaunch")
            self.check_renderloop_startup(label="relaunch.renderloop")
            self.close_app(label="second")

    # ---------------------------------------------------------------- report
    def results(self) -> dict:
        counts = {}
        for check in self.checks:
            counts[check.status] = counts.get(check.status, 0) + 1
        return {
            "schema": 1,
            "tool": "tools/testing/gui_runner.py",
            "generated": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "scenario": self.scenario,
            "exe_identity": self.exe_identity,
            "profile": {"dir": self.profile_dir,
                        "skip_setup": self.skip_setup,
                        "engine_link": self.engine_link,
                        "model_home": self.model_home},
            "environment": {"os": w32.os_info(),
                            "session": w32.session_info(),
                            "python": sys.version.split()[0]},
            "checks": [c.as_dict() for c in self.checks],
            "counts": counts,
            "resources": self.resources,
            "actions": os.path.join(self.out_dir, "actions.jsonl"),
            "screenshots": self.shots_dir,
            "logs": self.logs_dir,
        }

    def write_results(self) -> str:
        path = os.path.join(self.out_dir, "results.json")
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(self.results(), fh, ensure_ascii=False, indent=2,
                      default=str)
        return path

    def run(self) -> int:
        identity = self.verify_identity()
        if not identity["exists"]:
            self.check("exe.exists", FAIL, f"missing: {self.exe}")
            return self._finish(failed=True)
        self.check("exe.exists", PASS, self.exe)
        if self.expected_sha256:
            if identity["sha_match"]:
                self.check("exe.sha256", PASS, identity["sha256"])
            else:
                self.check("exe.sha256", FAIL,
                           f"expected {self.expected_sha256}, got "
                           f"{identity['sha256']} - NOT the expected artifact")
                return self._finish(failed=True)
        else:
            self.check("exe.sha256", BLOCKED, "no expected SHA-256 supplied")
        self.check("exe.version", PASS if identity.get("version") else BLOCKED,
                   json.dumps(identity.get("version"), ensure_ascii=False))
        session = w32.session_info()
        self.check("env.interactive_desktop",
                   PASS if session["interactive_desktop"] else BLOCKED,
                   json.dumps(session))
        if not session["interactive_desktop"]:
            return self._finish(failed=True)
        profile = self.prepare_profile()
        self.action("prepare_profile", {"profile": self.profile_dir}, profile)
        self.launch("first")
        try:
            if self.scenario == "smoke":
                self.scenario_smoke()
            elif self.scenario == "navigation":
                self.scenario_navigation()
            else:
                self.scenario_full()
        except Exception as exc:  # noqa: BLE001
            self.action("exception", {"type": type(exc).__name__},
                        {"traceback": traceback.format_exc()[-4000:]})
            self.check("runner.exception", FAIL,
                       f"{type(exc).__name__}: {exc}")
            try:
                self.close_app(label="error")
            except Exception:  # noqa: BLE001
                pass
        if self.keep_running and self.proc:
            self.action("keep_running", {}, {"pid": self.proc.pid})
        failed = any(c.status == FAIL for c in self.checks)
        return self._finish(failed=failed)

    def _finish(self, failed: bool) -> int:
        path = self.write_results()
        counts = {}
        for check in self.checks:
            counts[check.status] = counts.get(check.status, 0) + 1
        print(f"[gui_runner] results: {path}")
        print(f"[gui_runner] checks: {counts}")
        if self.evidence_out:
            if __package__ in (None, ""):
                from tools.testing import evidence
            else:
                from . import evidence
            manifest = evidence.collect(
                self.out_dir, self.evidence_out, repo=os.path.dirname(
                    os.path.dirname(os.path.dirname(
                        os.path.abspath(__file__)))))
            print(f"[gui_runner] evidence: {self.evidence_out} "
                  f"({len(manifest['files'])} entries)")
        return 1 if failed else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", required=True)
    parser.add_argument("--expected-sha256", default="")
    parser.add_argument("--out", required=True)
    parser.add_argument("--scenario", default="smoke",
                        choices=("smoke", "navigation", "full"))
    parser.add_argument("--profile-dir", default="")
    parser.add_argument("--engine-link", default="")
    parser.add_argument("--model-home", default="")
    parser.add_argument("--no-skip-setup", action="store_true")
    parser.add_argument("--startup-timeout", type=float, default=90.0)
    parser.add_argument("--keep-running", action="store_true")
    parser.add_argument("--auto-start-engine", action="store_true",
                        help="seed the test profile so the GUI starts the Engine")
    parser.add_argument("--seed-reference", default="",
                        help="test WAV copied to the profile as reference.wav")
    parser.add_argument("--engine-timeout", type=float, default=240.0)
    parser.add_argument("--evidence-out", default="",
                        help="write the diagnostic evidence ZIP here")
    args = parser.parse_args(argv)
    run = GuiRun(
        exe=args.exe, out_dir=args.out, scenario=args.scenario,
        expected_sha256=args.expected_sha256, profile_dir=args.profile_dir,
        engine_link=args.engine_link, model_home=args.model_home,
        skip_setup=not args.no_skip_setup,
        startup_timeout=args.startup_timeout, keep_running=args.keep_running,
        auto_start_engine=args.auto_start_engine,
        seed_reference=args.seed_reference, engine_timeout=args.engine_timeout,
        evidence_out=args.evidence_out)
    return run.run()


if __name__ == "__main__":
    raise SystemExit(main())
