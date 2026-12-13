"""Render-loop observation and the R3 verdict.

The R3 incident (2026-12-13): the D3D11 vblank thread never signalled, so
``QQuickWindow`` received **zero** ``frameSwapped`` events while the Python
QTimer watchdog kept ticking and the startup veil's QML animation stood still.
The only "frame" ever seen came from ``PrintWindow(PW_RENDERFULLCONTENT)``,
which *forces* a repaint - a screenshot that created the frame it claimed to
observe.

This module separates the evidence channels explicitly:

1. REAL_DESKTOP_CAPTURE - ``BitBlt`` from the screen DC (what the user sees).
2. FORCED_WINDOW_CAPTURE - ``PrintWindow``; may create a frame; diagnostics only.
3. QT_RENDER_TELEMETRY - ``startup.log`` events (``frameSwapped`` counter from
   the app's own watchdog, veil state).  Never injected into the app.
4. EXTERNAL_IMAGE_CHANGE - hashes/diffs of consecutive desktop captures.

The verdict is a pure function of those samples so it can be unit-tested with
synthetic R3-shaped data and with a real offscreen ``QQuickWindow``.
"""

from __future__ import annotations

import os
import re
import sys
import time
from dataclasses import dataclass, field

if __package__ in (None, ""):  # `python tools/testing/render_loop.py`
    sys.path.insert(0, os.path.dirname(os.path.dirname(
        os.path.dirname(os.path.abspath(__file__)))))
    from tools.testing import win32_tools as w32
else:
    from . import win32_tools as w32

# Verdicts
RENDERING = "RENDERING"
R3_SIGNATURE = "R3_SIGNATURE"          # timer ticks, window alive, no frames
STALL_SUSPECTED = "STALL_SUSPECTED"    # animation expected, no visual change
STATIC_IDLE = "STATIC_IDLE"            # no animation expected, nothing moved
PROCESS_EXITED = "PROCESS_EXITED"
WINDOW_MISSING = "WINDOW_MISSING"
INCONCLUSIVE = "INCONCLUSIVE"

_TRACE_RE = re.compile(
    r"^(?P<ts>\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}) "
    r"\+(?P<mono>\d+(?:\.\d+)?)s seq=(?P<seq>\d+) pid=(?P<pid>\d+) "
    r"tid=(?P<tid>\d+) mode=(?P<mode>\S+) (?P<event>[A-Za-z0-9_]+)"
    r"(?: (?P<rest>.*))?$")


@dataclass
class TraceEvent:
    ts: str
    mono: float
    seq: int
    pid: int
    event: str
    rest: str

    def field(self, name: str) -> int | None:
        match = re.search(rf"\b{name}=(\d+)\b", self.rest)
        return int(match.group(1)) if match else None


def parse_trace(text: str, pid: int | None = None) -> list[TraceEvent]:
    events = []
    for line in text.splitlines():
        match = _TRACE_RE.match(line.strip())
        if not match:
            continue
        if pid is not None and int(match.group("pid")) != pid:
            continue
        events.append(TraceEvent(
            ts=match.group("ts"), mono=float(match.group("mono")),
            seq=int(match.group("seq")), pid=int(match.group("pid")),
            event=match.group("event"), rest=match.group("rest") or ""))
    return events


def read_trace(path: str, pid: int | None = None) -> list[TraceEvent]:
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            return parse_trace(fh.read(), pid=pid)
    except OSError:
        return []


def frames_from_events(events: list[TraceEvent]) -> list[tuple[float, int]]:
    """(monotonic seconds, cumulative frame count) from the app's own log."""
    out = []
    for event in events:
        if event.event == "FIRST_FRAME_SWAPPED":
            out.append((event.mono, 1))
        elif event.event == "PYTHON_WATCHDOG_TICK":
            frames = event.field("frames")
            if frames is not None:
                out.append((event.mono, frames))
        elif event.event == "FIRST_MAIN_CONTENT_FRAME":
            frames = event.field("frames")
            if frames is not None:
                out.append((event.mono, frames))
        elif event.event == "FIRST_INTERACTIVE_STATE":
            frames = event.field("frames")
            if frames is not None:
                out.append((event.mono, frames))
    return out


def ticks_from_events(events: list[TraceEvent]) -> list[tuple[float, int]]:
    out = []
    for event in events:
        if event.event == "PYTHON_WATCHDOG_TICK":
            tick = event.field("tick")
            if tick is not None:
                out.append((event.mono, tick))
    return out


def veil_events(events: list[TraceEvent]) -> dict:
    """What the veil did, from the log only (done / forced / interactive)."""
    state = {"done": False, "forced": False, "interactive": False,
             "excluded": False, "missing": False}
    for event in events:
        name = event.event.removeprefix("QML_")
        rest = event.rest.lower()
        if name == "STARTUP_VEIL_DONE_CHANGED":
            state["done"] = state["done"] or "done=true" in rest
        elif name in ("STARTUP_VEIL_ALREADY_DONE",
                      "STARTUP_VEIL_FINISH_NOW_DONE",
                      "STARTUP_VEIL_HIDDEN"):
            state["done"] = True
        elif name == "STARTUP_VEIL_FORCE_FINISH_ENTERED":
            state["forced"] = True
        elif name == "FIRST_INTERACTIVE_STATE":
            state["interactive"] = True
        elif name == "STARTUP_VEIL_EXCLUDED_BY_FLAG":
            state["excluded"] = True
        elif name == "STARTUP_VEIL_MISSING":
            state["missing"] = True
        elif name == "PYTHON_WATCHDOG_TICK" and "done=true" in rest:
            # the veil object described in the tick is already done
            state["done"] = True
    return state


@dataclass
class Sample:
    index: int
    t: float
    process_alive: bool
    window_exists: bool
    window_visible: bool
    window_minimized: bool
    window_cloaked: int
    window_foreground: bool
    responding: bool
    frames_total: int | None
    timer_tick: int | None
    log_lines: int
    desktop_hash: str
    desktop_mean_luma: float | None
    forced_hash: str = ""
    forced_mean_luma: float | None = None
    desktop_changed: bool | None = None
    forced_changed: bool | None = None

    def as_dict(self) -> dict:
        return dict(self.__dict__)


@dataclass
class RenderLoopResult:
    verdict: str
    reasons: list[str]
    expect_animation: bool
    samples: list[Sample]
    frames_first: int | None
    frames_last: int | None
    ticks_first: int | None
    ticks_last: int | None
    desktop_distinct: int
    forced_distinct: int
    screen_matches_window: float | None
    methods: dict
    veil: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        return {"verdict": self.verdict, "reasons": self.reasons,
                "expect_animation": self.expect_animation,
                "frames_first": self.frames_first,
                "frames_last": self.frames_last,
                "ticks_first": self.ticks_first,
                "ticks_last": self.ticks_last,
                "desktop_distinct": self.desktop_distinct,
                "forced_distinct": self.forced_distinct,
                "screen_matches_window": self.screen_matches_window,
                "methods": self.methods, "veil": self.veil,
                "samples": [s.as_dict() for s in self.samples]}


def classify(samples: list[Sample], expect_animation: bool) -> tuple[str, list[str]]:
    """Pure verdict from samples.  PrintWindow never decides anything."""
    reasons: list[str] = []
    if not samples:
        return INCONCLUSIVE, ["no samples"]
    last = samples[-1]
    if not last.process_alive:
        return PROCESS_EXITED, ["process no longer alive"]
    if not last.window_exists or not last.window_visible:
        return WINDOW_MISSING, ["no visible window"]
    if last.window_cloaked not in (0, -1):
        return INCONCLUSIVE, [f"window cloaked (DWM_CLOAKED={last.window_cloaked})"]
    if not last.responding:
        reasons.append("window does not answer WM_NULL (hung)")

    frames_values = [s.frames_total for s in samples if s.frames_total is not None]
    ticks_values = [s.timer_tick for s in samples if s.timer_tick is not None]
    frames_delta = ((frames_values[-1] - frames_values[0])
                    if len(frames_values) >= 2 else None)
    ticks_delta = ((ticks_values[-1] - ticks_values[0])
                   if len(ticks_values) >= 2 else None)
    desktop_hashes = [s.desktop_hash for s in samples if s.desktop_hash]
    desktop_distinct = len(set(desktop_hashes))
    forced_hashes = [s.forced_hash for s in samples if s.forced_hash]
    forced_distinct = len(set(forced_hashes))

    if not any(s.window_foreground for s in samples):
        reasons.append("window was not foreground: desktop capture may be "
                       "occluded")

    if frames_delta is not None and frames_delta > 0:
        reasons.append(f"frameSwapped advanced by {frames_delta}")
        return RENDERING, reasons
    if desktop_distinct > 1:
        reasons.append(f"desktop image changed ({desktop_distinct} distinct "
                       f"captures)")
        return RENDERING, reasons

    timer_running = ticks_delta is not None and ticks_delta > 0
    if timer_running and expect_animation:
        reasons.append(f"watchdog timer ticked {ticks_delta} times while "
                       f"frames stayed at {frames_values[-1] if frames_values else 0}")
        reasons.append("desktop image never changed")
        if forced_distinct > 1:
            reasons.append("PrintWindow content changed only when forced - "
                           "not proof of presentation")
        return R3_SIGNATURE, reasons
    if expect_animation:
        reasons.append("animation expected but no frame or image change")
        return STALL_SUSPECTED, reasons
    reasons.append("no animation expected and nothing changed")
    return STATIC_IDLE, reasons


class RenderLoopProbe:
    """Observe one process/window; never asks the window to repaint.

    ``forced_capture_every`` (0 = off) adds labelled PrintWindow diagnostics.
    They are stored separately and never feed :func:`classify`.
    """

    def __init__(self, hwnd: int, pid: int, startup_log: str = "",
                 expect_animation: bool = True, duration: float = 4.0,
                 interval: float = 0.35, forced_capture_every: int = 0,
                 process_check=None, capture_fn=None,
                 forced_capture_fn=None) -> None:
        self.hwnd = hwnd
        self.pid = pid
        self.startup_log = startup_log
        self.expect_animation = expect_animation
        self.duration = duration
        self.interval = interval
        self.forced_capture_every = forced_capture_every
        self._process_check = process_check or w32.process_alive
        # Injection points exist for deterministic tests; production always
        # uses the real screen capture and the labelled PrintWindow capture.
        self._capture = capture_fn or w32.capture_desktop
        self._forced_capture = forced_capture_fn or w32.capture_window_forced
        self.samples: list[Sample] = []

    def _log_state(self) -> tuple[int, int | None, int | None]:
        events = read_trace(self.startup_log, pid=self.pid)
        frames = frames_from_events(events)
        ticks = ticks_from_events(events)
        return (len(events),
                frames[-1][1] if frames else None,
                ticks[-1][1] if ticks else None)

    def sample_once(self, index: int) -> Sample:
        t0 = time.monotonic()
        alive = bool(self._process_check(self.pid))
        exists = bool(w32.user32.IsWindow(w32.HWND(self.hwnd))) if self.hwnd else False
        info = w32.window_info(self.hwnd) if exists else None
        lines, frames, tick = self._log_state()
        desktop = (self._capture(info.rect)
                   if exists and info.visible and not info.minimized else None)
        forced = None
        if (exists and self.forced_capture_every
                and index % self.forced_capture_every == 0):
            forced = self._forced_capture(self.hwnd)
        prev = self.samples[-1] if self.samples else None
        sample = Sample(
            index=index, t=round(t0, 3), process_alive=alive,
            window_exists=exists,
            window_visible=bool(info.visible) if info else False,
            window_minimized=bool(info.minimized) if info else False,
            window_cloaked=info.cloaked if info else -1,
            window_foreground=bool(info.foreground) if info else False,
            responding=bool(info.responding) if info else False,
            frames_total=frames, timer_tick=tick, log_lines=lines,
            desktop_hash=w32.image_hash(desktop),
            desktop_mean_luma=(w32.image_stats(desktop).get("mean_luma")
                               if desktop else None),
            forced_hash=w32.image_hash(forced),
            forced_mean_luma=(w32.image_stats(forced).get("mean_luma")
                              if forced else None))
        if prev is not None:
            sample.desktop_changed = (sample.desktop_hash != prev.desktop_hash
                                      if sample.desktop_hash and prev.desktop_hash
                                      else None)
            sample.forced_changed = (sample.forced_hash != prev.forced_hash
                                     if sample.forced_hash and prev.forced_hash
                                     else None)
        self.samples.append(sample)
        return sample

    def run(self) -> RenderLoopResult:
        deadline = time.monotonic() + self.duration
        index = 0
        while time.monotonic() < deadline:
            self.sample_once(index)
            index += 1
            remaining = deadline - time.monotonic()
            if remaining > 0:
                time.sleep(min(self.interval, remaining))
        return self.result()

    def result(self) -> RenderLoopResult:
        verdict, reasons = classify(self.samples, self.expect_animation)
        frames = [s.frames_total for s in self.samples
                  if s.frames_total is not None]
        ticks = [s.timer_tick for s in self.samples if s.timer_tick is not None]
        desktop = [s.desktop_hash for s in self.samples if s.desktop_hash]
        forced = [s.forced_hash for s in self.samples if s.forced_hash]
        match = None
        if self.samples and self.samples[-1].desktop_hash \
                and self.samples[-1].forced_hash:
            # a rough agreement check: same mean luma within 6 levels
            a = self.samples[-1].desktop_mean_luma
            b = self.samples[-1].forced_mean_luma
            if a is not None and b is not None:
                match = round(abs(a - b), 2)
        events = read_trace(self.startup_log, pid=self.pid) if self.startup_log else []
        return RenderLoopResult(
            verdict=verdict, reasons=reasons,
            expect_animation=self.expect_animation, samples=self.samples,
            frames_first=frames[0] if frames else None,
            frames_last=frames[-1] if frames else None,
            ticks_first=ticks[0] if ticks else None,
            ticks_last=ticks[-1] if ticks else None,
            desktop_distinct=len(set(desktop)),
            forced_distinct=len(set(forced)),
            screen_matches_window=match,
            methods={
                "real_desktop_capture": "BitBlt from screen DC",
                "forced_window_capture": ("PrintWindow (diagnostics only)"
                                          if self.forced_capture_every else
                                          "not used"),
                "qt_render_telemetry": ("startup.log frameSwapped/watchdog"
                                        if self.startup_log else "not available"),
                "external_image_change": "sha256 of consecutive captures"},
            veil=veil_events(events))


# --------------------------------------------------------------------------
# Startup phase helper: waits for the window and observes the veil.
# --------------------------------------------------------------------------
def observe_startup(hwnd: int, pid: int, startup_log: str,
                    timeout: float = 20.0, sample_seconds: float = 3.0,
                    interval: float = 0.25) -> dict:
    """Wait for the window, then classify the veil phase.

    Returns ``{"window_wait_s": float, "probe": RenderLoopResult|None,
    "veil_done": bool, "forced_only": bool}``.
    """
    started = time.monotonic()
    while time.monotonic() - started < timeout:
        if hwnd and w32.user32.IsWindow(w32.HWND(hwnd)) \
                and w32.window_info(hwnd).visible:
            break
        time.sleep(0.1)
    window_wait = round(time.monotonic() - started, 2)
    events = read_trace(startup_log, pid=pid)
    veil = veil_events(events)
    # During the veil an animation is always expected (the veil animates).
    expect = not veil["done"] and not veil["excluded"] and not veil["missing"]
    probe = None
    if hwnd:
        probe = RenderLoopProbe(hwnd, pid, startup_log=startup_log,
                                expect_animation=expect,
                                duration=sample_seconds, interval=interval,
                                forced_capture_every=4).run()
    events = read_trace(startup_log, pid=pid)
    veil_after = veil_events(events)
    forced_only = bool(
        probe and probe.verdict == R3_SIGNATURE
        and probe.forced_distinct > 1 and probe.desktop_distinct <= 1)
    return {"window_wait_s": window_wait,
            "probe": probe, "veil_before": veil, "veil_after": veil_after,
            "veil_done": veil_after["done"], "forced_only": forced_only}
