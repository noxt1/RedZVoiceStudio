#!/usr/bin/env python
"""Stage 3, step 2: runtime validation of playback instrumentation on real WASAPI devices.

Diagnostic harness only. It does NOT change the production audio path: it drives
the existing ``MicBridge`` / ``LiveEngine`` callbacks on real devices and reads
the existing ``playback_metrics`` counters. Raw results go to B: (or --outdir),
never into the repository.

Scenarios (one per invocation)::

  env        environment and device inventory (JSON)
  cadence    WASAPI callback cadence per sink (cable_out, monitor_out,
             playback_out, incoming_out)
  offsets    played samples/offsets with controlled PCM, capture-verified
  underrun   idle / normal / streaming / load / recovery per sink
  t67        T6/T7 via MicBridge -> VB-CABLE -> CABLE Output loopback, >=10 runs
  lifecycle  seq reuse, re-push after cancel, monitor rate/device change, legacy
  reopen     stop/close/reopen, temporary unavailability, error recovery
  overhead   instrumentation cost, collection on vs off (diagnostic control only)
  soak       30-minute synthetic soak with per-minute stats

Timestamps are ``time.monotonic()`` throughout. All thresholds are fixed in
``PROTOCOL`` below and recorded with the results.
"""

from __future__ import annotations

import argparse
import ctypes
import json
import math
import os
import platform
import statistics
import subprocess
import sys
import threading
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "app"))
sys.path.insert(0, str(ROOT / "app" / "qtapp"))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import sounddevice as sd  # noqa: E402

import mic_bridge  # noqa: E402
import playback_metrics as pm  # noqa: E402

DEFAULT_OUTDIR = Path(r"B:\Auraloom-Stage3-Runtime-2026-12-09\raw")

# Thresholds decided BEFORE any run. They are never tuned afterwards.
PROTOCOL = {
    "late_callback_factor": 1.5,     # interval > 1.5 x expected block -> late
    "missed_callback_factor": 2.5,   # interval > 2.5 x expected block -> missed
    "t7_corr_threshold": 0.80,       # normalized cross-correlation for T7
    "t7_fragment_seconds": 0.05,     # "first fragment" correlation window
    "t67_signal": {"chirp_hz": [400.0, 2000.0], "seconds": 0.25,
                   "amplitude": 0.06},
    "soak_minutes": 30,
}

SR_TTS = 24000


# --------------------------------------------------------------------------- #
# generic helpers
# --------------------------------------------------------------------------- #
def now() -> float:
    return time.monotonic()


def iso_now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def pct(values, q):
    if not values:
        return None
    return float(np.percentile(np.asarray(values, dtype=np.float64), q))


def stats(values):
    values = [float(v) for v in values]
    if not values:
        return {"count": 0}
    return {
        "count": len(values),
        "min": round(min(values), 6),
        "max": round(max(values), 6),
        "mean": round(statistics.fmean(values), 6),
        "p50": round(pct(values, 50), 6),
        "p90": round(pct(values, 90), 6),
        "p95": round(pct(values, 95), 6),
        "p99": round(pct(values, 99), 6),
    }


def write_result(outdir: Path, scenario: str, payload: dict) -> Path:
    outdir.mkdir(parents=True, exist_ok=True)
    path = outdir / f"{scenario}.json"
    payload = {"scenario": scenario, "written_at": iso_now(), **payload}
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False),
                    encoding="utf-8")
    return path


def load_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


# --------------------------------------------------------------------------- #
# device discovery
# --------------------------------------------------------------------------- #
def wasapi_index() -> int:
    for i, host in enumerate(sd.query_hostapis()):
        if host["name"] == "Windows WASAPI":
            return i
    raise RuntimeError("Windows WASAPI host API not found")


def find_device(kind: str, needle: str, hostapi: str = "Windows WASAPI"):
    """kind: 'in' or 'out'. Returns device index or None."""
    host_index = wasapi_index() if hostapi == "Windows WASAPI" else None
    for i, dev in enumerate(sd.query_devices()):
        if host_index is not None and dev["hostapi"] != host_index:
            continue
        if needle.lower() not in dev["name"].lower():
            continue
        if kind == "in" and dev["max_input_channels"] > 0:
            return i
        if kind == "out" and dev["max_output_channels"] > 0:
            return i
    return None


def device_info(index):
    if index is None:
        return None
    dev = sd.query_devices(index)
    return {
        "index": index,
        "name": dev["name"],
        "hostapi": sd.query_hostapis(dev["hostapi"])["name"],
        "max_input_channels": dev["max_input_channels"],
        "max_output_channels": dev["max_output_channels"],
        "default_samplerate": dev["default_samplerate"],
        "default_low_input_latency": dev["default_low_input_latency"],
        "default_low_output_latency": dev["default_low_output_latency"],
    }


def route_devices() -> dict:
    return {
        "cable_in_out": find_device("out", "CABLE Input"),
        "cable_out_in": find_device("in", "CABLE Output"),
        "headphones_out": find_device("out", "Razer Nari Ultimate - Game"),
        "mic_in": find_device("in", "fifine Microphone"),
    }


# --------------------------------------------------------------------------- #
# callback tap: wraps production callbacks without touching them
# --------------------------------------------------------------------------- #
class Tap:
    def __init__(self, label, inner, device, samplerate, blocksize):
        self.label = label
        self.inner = inner
        self.device = device
        self.samplerate = samplerate
        self.blocksize = blocksize
        self.stream = None
        self.live_state = None
        self.records = []  # (t0, t1, frames, flags tuple, underruns, idle, insufficient)

    def __call__(self, outdata, frames, time_info, status):
        ledger = getattr(self.inner, "__self__", None)
        led = None
        if ledger is not None:
            led = getattr(ledger, "_tap_ledger", None)
        t0 = now()
        self.inner(outdata, frames, time_info, status)
        t1 = now()
        flags = []
        if status:
            for name in ("input_underflow", "input_overflow",
                         "output_underflow", "output_overflow",
                         "priming_output"):
                try:
                    if getattr(status, name):
                        flags.append(name)
                except Exception:
                    pass
        self.records.append((
            t0, t1, frames, tuple(flags),
            getattr(led, "underruns", None) if led is not None else None,
            getattr(led, "idle_callbacks", None) if led is not None else None,
            getattr(led, "insufficient_callbacks", None) if led is not None else None,
        ))


def _label(callback) -> str:
    owner = getattr(callback, "__self__", None)
    name = getattr(callback, "__name__", repr(callback))
    return f"{type(owner).__name__}.{name}" if owner is not None else name


class TapRegistry:
    def __init__(self):
        self.taps = []

    def wrap(self, callback, device, samplerate, blocksize):
        # attach the ledger so the tap can read counters cheaply (int reads)
        owner = getattr(callback, "__self__", None)
        tap = Tap(_label(callback), callback, device, samplerate, blocksize)
        if owner is not None and hasattr(owner, "metrics"):
            sink = None
            if "out_callback" in tap.label:
                sink = "cable_out"
            elif "mon_callback" in tap.label:
                sink = "monitor_out"
            elif "play_callback" in tap.label:
                sink = "playback_out"
            elif "incoming_callback" in tap.label:
                sink = "incoming_out"
            if sink:
                try:
                    owner._tap_ledger = owner.metrics.ledger(sink)
                except Exception:
                    pass
        self.taps.append(tap)
        return tap


def install_taps(registry: TapRegistry):
    if hasattr(sd, "_stage3_orig_OutputStream"):
        sd._stage3_registry = registry
        return
    sd._stage3_orig_OutputStream = sd.OutputStream
    sd._stage3_orig_InputStream = sd.InputStream
    sd._stage3_registry = registry

    def out_factory(*args, **kwargs):
        tap = None
        cb = kwargs.get("callback")
        if cb is not None and sd._stage3_registry is not None:
            tap = sd._stage3_registry.wrap(cb, kwargs.get("device"),
                                          kwargs.get("samplerate"),
                                          kwargs.get("blocksize"))
            kwargs["callback"] = tap
        stream = sd._stage3_orig_OutputStream(*args, **kwargs)
        if tap is not None:
            tap.stream = stream
        return stream

    def in_factory(*args, **kwargs):
        tap = None
        cb = kwargs.get("callback")
        if cb is not None and sd._stage3_registry is not None:
            tap = sd._stage3_registry.wrap(cb, kwargs.get("device"),
                                          kwargs.get("samplerate"),
                                          kwargs.get("blocksize"))
            kwargs["callback"] = tap
        stream = sd._stage3_orig_InputStream(*args, **kwargs)
        if tap is not None:
            tap.stream = stream
        return stream

    sd.OutputStream = out_factory
    sd.InputStream = in_factory


def uninstall_taps():
    if hasattr(sd, "_stage3_orig_OutputStream"):
        sd.OutputStream = sd._stage3_orig_OutputStream
        sd.InputStream = sd._stage3_orig_InputStream
        del sd._stage3_orig_OutputStream
        del sd._stage3_orig_InputStream
    sd._stage3_registry = None


def summarize_tap(tap: Tap, protocol=PROTOCOL) -> dict:
    recs = tap.records
    if not recs:
        return {"callback": tap.label, "callbacks": 0, "status": "NO CALLBACKS"}
    starts = [r[0] for r in recs]
    intervals = [(b - a) * 1000.0 for a, b in zip(starts, starts[1:])]
    execs = [(r[1] - r[0]) * 1000.0 for r in recs]
    frames = [r[2] for r in recs]
    sr = float(tap.samplerate or sd.query_devices(tap.device or sd.default.device[1])
               ["default_samplerate"])
    frame_mode = Counter(frames).most_common(1)[0][0]
    expected = frame_mode / sr * 1000.0
    jitter = [iv - expected for iv in intervals]
    late = sum(1 for iv in intervals
               if iv > expected * protocol["late_callback_factor"])
    missed = sum(1 for iv in intervals
                 if iv > expected * protocol["missed_callback_factor"])
    flags = Counter(f for r in recs for f in r[3])
    under = [r[4] for r in recs if r[4] is not None]
    idle = [r[5] for r in recs if r[5] is not None]
    insuff = [r[6] for r in recs if r[6] is not None]
    stream = tap.stream
    state = tap.live_state or {}
    try:
        state = {**state,
                 "active_at_stop": bool(stream.active) if stream is not None else None,
                 "latency": getattr(stream, "latency", None)}
    except Exception:
        pass
    return {
        "callback": tap.label,
        "device": device_info(tap.device),
        "sample_rate": sr,
        "blocksize_requested": tap.blocksize,
        "frames": {"min": min(frames), "max": max(frames),
                   "mode": frame_mode, "distinct": sorted(set(frames))[:8]},
        "expected_callback_ms": round(expected, 3),
        "callbacks": len(recs),
        "intervals_ms": stats(intervals),
        "jitter_ms": stats(jitter),
        "exec_ms": stats(execs),
        "max_exec_ms": round(max(execs), 3),
        "late_callbacks": late,
        "missed_callbacks": missed,
        "portaudio_status_flags": dict(flags),
        "underrun_counter_delta": (under[-1] - under[0]) if under else None,
        "idle_counter_delta": (idle[-1] - idle[0]) if idle else None,
        "insufficient_counter_delta": (insuff[-1] - insuff[0]) if insuff else None,
        "device_state": state,
        "status": "MEASURED",
    }


# --------------------------------------------------------------------------- #
# env
# --------------------------------------------------------------------------- #
def ps_capture(command: str, timeout: int = 20) -> str:
    try:
        out = subprocess.run(
            ["powershell", "-NoProfile", "-Command",
             "[Console]::OutputEncoding=[Text.Encoding]::UTF8; " + command],
            capture_output=True, text=True, timeout=timeout,
            encoding="utf-8", errors="replace")
        return (out.stdout or out.stderr or "").strip()
    except Exception as exc:  # noqa: BLE001
        return f"ERROR: {type(exc).__name__}: {exc}"


def engine_python() -> str | None:
    candidates = [Path(os.environ.get("LOCALAPPDATA", "")) / "Auraloom" / "engine" / "Scripts" / "python.exe",
                  Path(os.environ.get("LOCALAPPDATA", "")) / "Auraloom" / "engine" / "python.exe",
                  ROOT / "dist" / "Auraloom" / "engine" / "python" / "python.exe"]
    for cand in candidates:
        if cand.exists():
            return str(cand)
    return None


def cmd_env(args):
    routes = route_devices()
    hostapis = []
    for i, host in enumerate(sd.query_hostapis()):
        hostapis.append({"index": i, "name": host["name"],
                         "devices": len(host["devices"]),
                         "default_input": host["default_input_device"],
                         "default_output": host["default_output_device"]})
    devices = []
    for i, dev in enumerate(sd.query_devices()):
        devices.append({
            "index": i, "name": dev["name"],
            "hostapi": sd.query_hostapis(dev["hostapi"])["name"],
            "in": dev["max_input_channels"], "out": dev["max_output_channels"],
            "default_sr": dev["default_samplerate"],
        })
    workspace = Path(os.environ.get("LOCALAPPDATA", "")) / "Auraloom" / "workspace"
    settings = load_json(workspace / "ui_settings.json")
    last_mic = load_json(workspace / "last_mic.json")
    eng = engine_python()
    eng_version = None
    if eng:
        try:
            eng_version = subprocess.run(
                [eng, "--version"], capture_output=True, text=True,
                timeout=30).stdout.strip() or None
        except Exception:
            eng_version = "UNREADABLE"
    result = {
        "captured_at": iso_now(),
        "host": {
            "platform": platform.platform(),
            "windows_version": platform.version(),
            "caption": ps_capture("(Get-CimInstance Win32_OperatingSystem).Caption"),
            "machine": platform.machine(),
            "node": platform.node(),
            "processor": ps_capture("(Get-CimInstance Win32_Processor).Name"),
            "cores": ps_capture("(Get-CimInstance Win32_Processor).NumberOfCores"),
            "logical": os.cpu_count(),
            "ram_gb": round(ps_capture("(Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory") and
                            int(ps_capture("(Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory")) / 2**30, 1),
            "cpu_load_pct_now": ps_capture("(Get-CimInstance Win32_Processor).LoadPercentage"),
            "gpu": ps_capture("nvidia-smi --query-gpu=name,memory.total,memory.used,utilization.gpu,temperature.gpu --format=csv,noheader"),
        },
        "python": {
            "version": sys.version,
            "executable": sys.executable,
            "engine_python": eng,
            "engine_python_version": eng_version,
            "numpy": np.__version__,
        },
        "audio_stack": {
            "sounddevice": sd.__version__,
            "portaudio": sd.get_portaudio_version(),
            "wasapi_settings": "sd.WasapiSettings() default = shared mode "
                               "(exclusive not requested; no device settings changed)",
            "hostapis": hostapis,
            "default_devices": list(sd.default.device),
            "devices": devices,
        },
        "routes_configured_by_user": {
            "ui_settings": settings,
            "last_mic": last_mic,
            "note": "read-only; the harness never writes these files",
        },
        "routes_used_by_harness": {k: device_info(v) for k, v in routes.items()},
        "vb_cable": {
            "present": routes["cable_in_out"] is not None and routes["cable_out_in"] is not None,
            "cable_input_out": device_info(routes["cable_in_out"]),
            "cable_output_in": device_info(routes["cable_out_in"]),
        },
        "other_apps_now": ps_capture(
            "Get-Process | Where-Object {$_.MainWindowTitle -ne ''} | "
            "Select-Object ProcessName,MainWindowTitle | ConvertTo-Csv -NoTypeInformation"),
        "temp_env": {"TEMP": os.environ.get("TEMP"), "TMP": os.environ.get("TMP")},
    }
    path = write_result(Path(args.outdir), "env", result)
    print(json.dumps({"written": str(path), "devices": result["routes_used_by_harness"]},
                     indent=2))


# --------------------------------------------------------------------------- #
# cadence
# --------------------------------------------------------------------------- #
def _feeder(stop_event, push, period=0.1, chunk_seconds=0.1, sr=48000, request_id="cad"):
    n = int(sr * chunk_seconds)
    while not stop_event.is_set():
        push(np.full(n, 0.01, dtype=np.float32), request_id)
        stop_event.wait(period)


def _push_incoming_diag(engine, pcm, rid):
    with engine._incoming_lock:
        engine._incoming_q.append(pcm)
        engine.metrics.ledger("incoming_out", 48000).note_push(rid, len(pcm))


def summarize_incoming_diagnostic(engine, device, seconds) -> dict:
    """Cadence of the same callback on a real 48 kHz stream (production path
    opens incoming_out only at 24 kHz, which this device rejects)."""
    rate = 48000
    tap = Tap("incoming_out_diagnostic_48k", engine._incoming_callback,
              device, rate, int(rate * 0.05))
    engine._tap_ledger = engine.metrics.ledger("incoming_out", rate)
    stream = sd.OutputStream(device=device, channels=1, samplerate=rate,
                             dtype="float32", blocksize=int(rate * 0.05),
                             callback=tap)
    tap.stream = stream
    stream.start()
    stop = threading.Event()
    feeder = threading.Thread(
        target=_feeder, daemon=True,
        args=(stop, lambda pcm, rid: _push_incoming_diag(engine, pcm, rid),
              0.1, 0.1, rate, "in-diag-1"))
    feeder.start()
    time.sleep(seconds)
    stop.set()
    feeder.join(timeout=2)
    tap.live_state = {"active_during_run": bool(stream.active)}
    stream.stop()
    stream.close()
    summary = summarize_tap(tap)
    summary["note"] = ("diagnostic alternative only: production "
                       "_ensure_incoming_playback opens at 24 kHz, rejected by "
                       "this device; the same callback ran on a real 48 kHz "
                       "WASAPI stream. played_ms is not comparable here.")
    return summary


def cmd_cadence(args):
    seconds = args.seconds
    routes = route_devices()
    results = {}
    registry = TapRegistry()
    install_taps(registry)
    bridge = None
    engine = None
    stop = threading.Event()
    feeder = None
    try:
        bridge = mic_bridge.MicBridge(routes["mic_in"], routes["cable_in_out"],
                                      monitor_device=routes["headphones_out"])
        bridge.ducked = True
        bridge.start()
        time.sleep(seconds)
        for tap in registry.taps:
            try:
                tap.live_state = {"active_during_run": bool(tap.stream.active)}
            except Exception:
                tap.live_state = {}
        bridge.stop()
        for tap in registry.taps:
            if tap.label.endswith(("_out_callback", "_mon_callback")):
                key = ("cable_out" if tap.label.endswith("_out_callback")
                       else "monitor_out")
                results[key] = summarize_tap(tap)
        registry.taps.clear()

        # LiveEngine fallback sinks: playback_out (cable) and incoming_out (headphones)
        from PySide6.QtCore import QCoreApplication
        QCoreApplication.instance() or QCoreApplication([])
        import live_engine
        engine = live_engine.LiveEngine()
        engine._out_idx = routes["cable_in_out"]
        engine._monitor_idx = routes["headphones_out"]
        engine._emit_audio(np.full(4800, 0.01, dtype=np.float32),
                           request_id="out-cad-1")
        feeder = threading.Thread(
            target=_feeder, daemon=True,
            args=(stop, lambda pcm, rid: engine._emit_audio(pcm, request_id=rid),
                  0.1, 0.1, 48000, "out-cad-1"))
        feeder.start()
        time.sleep(seconds)
        stop.set()
        feeder.join(timeout=2)
        for tap in registry.taps:
            if tap.label.endswith("_play_callback"):
                results["playback_out"] = summarize_tap(tap)
        # stop the fallback playback stream explicitly
        try:
            if engine._play_stream is not None:
                engine._play_stream.stop()
                engine._play_stream.close()
                engine._play_stream = None
        except Exception:
            pass
        registry.taps.clear()

        stop2 = threading.Event()
        engine._emit_incoming_audio(np.full(2400, 0.01, dtype=np.float32),
                                    request_id="in-cad-1")
        feeder2 = threading.Thread(
            target=_feeder, daemon=True,
            args=(stop2, lambda pcm, rid: engine._emit_incoming_audio(pcm, request_id=rid),
                  0.1, 0.1, 24000, "in-cad-1"))
        feeder2.start()
        time.sleep(seconds)
        stop2.set()
        feeder2.join(timeout=2)
        for tap in registry.taps:
            if tap.label.endswith("_incoming_callback"):
                results["incoming_out"] = summarize_tap(tap)
        try:
            if engine._incoming_stream is not None:
                engine._incoming_stream.stop()
                engine._incoming_stream.close()
                engine._incoming_stream = None
        except Exception:
            pass
        registry.taps.clear()
        # Production open path for incoming_out is 24 kHz only. If the device
        # rejects 24 kHz (as the Nari does), measure the same callback on a
        # real 48 kHz stream as a clearly-labelled diagnostic alternative.
        if results.get("incoming_out", {}).get("callbacks", 0) == 0:
            results["incoming_out_diagnostic_48k"] = \
                summarize_incoming_diagnostic(engine, routes["headphones_out"],
                                              seconds)
    finally:
        stop.set()
        try:
            if bridge is not None and bridge.running:
                bridge.stop()
        except Exception:
            pass
        uninstall_taps()

    for sink in ("cable_out", "monitor_out", "playback_out", "incoming_out"):
        if sink not in results:
            results[sink] = {"status": "NOT APPLICABLE",
                             "reason": "sink stream did not open or no callbacks"}
    payload = {"protocol": PROTOCOL, "seconds_per_sink": seconds,
               "sinks": results}
    path = write_result(Path(args.outdir), "cadence", payload)
    print(json.dumps({"written": str(path), "sinks": {
        k: {"callbacks": v.get("callbacks"),
            "expected_ms": v.get("expected_callback_ms"),
            "p50": (v.get("intervals_ms") or {}).get("p50"),
            "p99": (v.get("intervals_ms") or {}).get("p99"),
            "exec_p99": (v.get("exec_ms") or {}).get("p99"),
            "status": v.get("status")} for k, v in results.items()}}, indent=2))


# --------------------------------------------------------------------------- #
# offsets
# --------------------------------------------------------------------------- #
class Recorder:
    """Continuous capture of an input device with per-callback timestamps."""

    def __init__(self, device, samplerate, channels=2, blocksize=0):
        self.device = device
        self.samplerate = samplerate
        self.rate = samplerate
        self.channels = channels
        self.blocksize = blocksize
        self.chunks = []
        self.times = []
        self.frames = []
        self.stream = None

    def _callback(self, indata, frames, time_info, status):
        self.times.append(now())
        self.frames.append(frames)
        self.chunks.append(indata[:, 0].copy())

    def start(self):
        self.stream = sd.InputStream(device=self.device,
                                     samplerate=self.samplerate,
                                     channels=self.channels, dtype="float32",
                                     blocksize=self.blocksize,
                                     callback=self._callback)
        self.stream.start()

    def stop(self):
        if self.stream is not None:
            self.stream.stop()
            self.stream.close()
            self.stream = None

    def data(self) -> np.ndarray:
        if not self.chunks:
            return np.zeros(0, dtype=np.float32)
        return np.concatenate(self.chunks)

    def sample_times(self) -> np.ndarray:
        """Monotonic time of every recorded sample (linear inside a block)."""
        out = []
        for t, frames in zip(self.times, self.frames):
            out.extend(t + np.arange(frames) / self.samplerate)
        return np.asarray(out, dtype=np.float64)


def trim_silence(x: np.ndarray, eps: float = 1e-6):
    nz = np.flatnonzero(np.abs(x) > eps)
    if nz.size == 0:
        return x[:0], 0, len(x)
    return x[nz[0]:nz[-1] + 1], int(nz[0]), int(len(x) - 1 - nz[-1])


def pattern(base: float, n: int) -> np.ndarray:
    return (base + np.arange(n, dtype=np.float32) * 1e-6).astype(np.float32)


def wait_until(pred, timeout=5.0, interval=0.002) -> bool:
    end = now() + timeout
    while now() < end:
        if pred():
            return True
        time.sleep(interval)
    return bool(pred())


def rec(ledger, rid):
    return ledger.request_snapshot(rid)


def balance_ok(r: dict) -> bool:
    return (r["total_samples_pushed"] ==
            r["total_samples_consumed"] + r["buffered_samples"] +
            r["total_samples_dropped"] + r["total_samples_discarded"])


def cmd_offsets(args):
    routes = route_devices()
    bridge = mic_bridge.MicBridge(routes["mic_in"], routes["cable_in_out"],
                                  monitor_device=None)
    bridge.ducked = True
    ledger = bridge.metrics.ledger("cable_out")
    recorder = Recorder(routes["cable_out_in"], bridge.sr, channels=2)
    recorder.start()
    registry = TapRegistry()
    install_taps(registry)
    sr = bridge.sr
    scenarios = {}

    def capture(fn, settle=0.35):
        before = len(recorder.chunks)
        fn()
        time.sleep(settle)
        after = len(recorder.chunks)
        chunks = recorder.chunks[before:after]
        return (np.concatenate(chunks) if chunks
                else np.zeros(0, dtype=np.float32))

    def verify(name, captured, expected, tol=1e-4, empty_ok=False):
        cap, lead, _ = trim_silence(captured)
        n = min(len(cap), len(expected))
        corr = None
        max_err = None
        if n:
            a = cap[:n].astype(np.float64)
            b = expected[:n].astype(np.float64)
            if a.std() > 0 and b.std() > 0:
                corr = float(np.corrcoef(a, b)[0, 1])
            max_err = float(np.max(np.abs(a - b)))
        ok = bool(corr is not None and corr > 0.999
                  and max_err is not None and max_err <= tol
                  and abs(len(cap) - len(expected)) <= 1)
        if empty_ok and len(cap) == 0 and len(expected) == 0:
            ok = True
        entry = {
            "captured_samples": int(len(cap)),
            "expected_samples": int(len(expected)),
            "length_delta": int(len(cap) - len(expected)),
            "correlation": corr,
            "max_abs_error": max_err,
            "match": ok,
            "status": "PASS" if ok else "FAIL",
        }
        scenarios[name] = entry
        return cap, expected

    # 0. enqueue does not play: pause the device stream, push, snapshot, resume
    pre = pattern(0.05, 800)
    enqueue_check = {}
    bridge.start()

    def s0():
        bridge._out.stop()
        bridge.push_pcm(pre, sr, request_id="out-0")
        r0 = rec(ledger, "out-0")
        enqueue_check.update({
            "played_ms_after_enqueue": r0["played_ms"],
            "consumed_after_enqueue": r0["total_samples_consumed"],
            "buffered_after_enqueue": r0["buffered_samples"],
            "unchanged_by_enqueue": (r0["played_ms"] == 0.0
                                     and r0["total_samples_consumed"] == 0),
        })
        bridge._out.start()
        wait_until(lambda: (rec(ledger, "out-0") or {}).get("total_samples_consumed") == len(pre))
        ledger.finish("out-0")
        wait_until(lambda: (rec(ledger, "out-0") or {}).get("terminal_state") == "completed")
    cap = capture(s0)
    verify("enqueue_does_not_play", cap, pre)
    scenarios["enqueue_does_not_play"].update(enqueue_check)


    # 1. single push -> first consumption -> completion, balance, monotonic
    pushed = pattern(0.10, int(sr * 0.1))
    consumed_seen = []

    def s1():
        bridge.push_pcm(pushed, sr, request_id="out-1")
        wait_until(lambda: (rec(ledger, "out-1") or {}).get("total_samples_consumed", 0) > 0)
        for _ in range(6):
            r = rec(ledger, "out-1")
            consumed_seen.append(r["total_samples_consumed"])
            time.sleep(0.01)
        wait_until(lambda: (rec(ledger, "out-1") or {}).get("total_samples_consumed") == len(pushed))
        ledger.finish("out-1")
        wait_until(lambda: (rec(ledger, "out-1") or {}).get("terminal_state") == "completed")
    cap = capture(s1)
    r1 = rec(ledger, "out-1")
    verify("single_push_complete", cap, pushed)
    scenarios["single_push_complete"].update({
        "consumed_monotonic": consumed_seen == sorted(consumed_seen),
        "balance_ok": balance_ok(r1),
        "played_ms": r1["played_ms"],
        "played_ms_expected": round(len(pushed) * 1000.0 / sr, 3),
        "terminal_state": r1["terminal_state"],
    })

    # 2. multiple requests inside one callback (order and range attribution)
    reqs = [("out-2", pattern(0.20, 300)), ("out-3", pattern(0.30, 500)),
            ("out-4", pattern(0.40, 400))]

    def s2():
        for rid, pcm in reqs:
            bridge.push_pcm(pcm, sr, request_id=rid)
        wait_until(lambda: all((rec(ledger, rid) or {}).get("total_samples_consumed")
                               == len(pcm) for rid, pcm in reqs))
        for rid, _ in reqs:
            ledger.finish(rid)
        wait_until(lambda: all((rec(ledger, rid) or {}).get("terminal_state")
                               == "completed" for rid, _ in reqs))
    expected2 = np.concatenate([p for _, p in reqs])
    cap = capture(s2)
    verify("multiple_requests_one_callback", cap, expected2)
    started = [(rec(ledger, rid) or {}).get("playback_started_ts") for rid, _ in reqs]
    out_tap = next((t for t in registry.taps
                    if t.label.endswith("_out_callback")), None)

    def callback_index(t):
        if t is None or out_tap is None:
            return None
        for i, rec_tap in enumerate(out_tap.records):
            if rec_tap[0] <= t <= rec_tap[1]:
                return i
        return None

    first_cb = [callback_index(t) for t in started]
    grouped = Counter(i for i in first_cb if i is not None)
    scenarios["multiple_requests_one_callback"].update({
        "same_callback": bool(started[0] is not None and len(set(started)) == 1),
        "first_callback_index_per_request": first_cb,
        "callback_groups": dict(grouped),
        "callback_with_multiple_requests": any(v >= 2 for v in grouped.values()),
        "per_request_consumed": {rid: (rec(ledger, rid) or {}).get("total_samples_consumed")
                                 for rid, _ in reqs},
        "per_request_pushed": {rid: len(p) for rid, p in reqs},
        "cross_attribution_ok": all(
            (rec(ledger, rid) or {}).get("total_samples_consumed") <= len(p)
            for rid, p in reqs),
    })

    # 3. sequential requests
    seq = [("out-5", pattern(0.15, 2000)), ("out-6", pattern(0.25, 1500))]

    def s3():
        for rid, pcm in seq:
            bridge.push_pcm(pcm, sr, request_id=rid)
            wait_until(lambda rid=rid: (rec(ledger, rid) or {}).get("total_samples_consumed", 0) > 0)
        wait_until(lambda: all((rec(ledger, rid) or {}).get("total_samples_consumed")
                               == len(pcm) for rid, pcm in seq))
        for rid, _ in seq:
            ledger.finish(rid)
        wait_until(lambda: all((rec(ledger, rid) or {}).get("terminal_state")
                               == "completed" for rid, _ in seq))
    cap = capture(s3)
    verify("sequential_requests", cap, np.concatenate([p for _, p in seq]))
    scenarios["sequential_requests"]["distinct_start_times"] = (
        (rec(ledger, "out-5") or {}).get("playback_started_ts") !=
        (rec(ledger, "out-6") or {}).get("playback_started_ts"))

    # 4. partial playback then cancel
    long_pcm = pattern(0.35, int(sr * 0.2))

    def s4():
        bridge.push_pcm(long_pcm, sr, request_id="out-7")
        wait_until(lambda: (rec(ledger, "out-7") or {}).get("total_samples_consumed", 0) >= 1024)
        bridge.clear_stream()
        wait_until(lambda: (rec(ledger, "out-7") or {}).get("terminal_state") == "cancelled")
    cap4 = capture(s4)
    r7 = rec(ledger, "out-7")
    played7 = r7["total_samples_consumed"]
    verify("cancel_after_partial", cap4, long_pcm[:played7])
    scenarios["cancel_after_partial"].update({
        "consumed_at_cancel": played7,
        "discarded": r7["total_samples_discarded"],
        "balance_ok": balance_ok(r7),
        "cancel_kept_played": r7["played_ms"] > 0,
        "discarded_not_played": r7["total_samples_discarded"] > 0 and
                                r7["total_samples_consumed"] < len(long_pcm),
        "terminal_state": r7["terminal_state"],
    })

    # 5. cancel before any consumption
    pcm5 = pattern(0.45, 4000)

    def s5():
        bridge.push_pcm(pcm5, sr, request_id="out-8")
        bridge.clear_stream()
    cap5 = capture(s5, settle=0.15)
    r8 = rec(ledger, "out-8")
    verify("cancel_before_partial", cap5, np.zeros(0, dtype=np.float32),
           empty_ok=True)
    scenarios["cancel_before_partial"].update({
        "consumed": r8["total_samples_consumed"],
        "discarded": r8["total_samples_discarded"],
        "played_unchanged": r8["played_ms"] == 0.0,
        "balance_ok": balance_ok(r8),
        "terminal_state": r8["terminal_state"],
    })

    # 6. legacy call without request_id -> unattributed, no random ids
    legacy = pattern(0.55, 1200)
    before_ids = set(ledger.snapshot(limit=1000)["requests"] and
                     [r["request_id"] for r in ledger.snapshot(limit=1000)["requests"]])

    def s6():
        bridge.push_pcm(legacy, sr)
        wait_until(lambda: (rec(ledger, "unattributed") or {}).get("total_samples_consumed",
                                                                    0) >= len(legacy))
        ledger.finish("unattributed")
        wait_until(lambda: (rec(ledger, "unattributed") or {}).get("terminal_state") == "completed")
    cap = capture(s6)
    verify("legacy_unattributed", cap, legacy)
    after = ledger.snapshot(limit=1000)["requests"]
    after_ids = {r["request_id"] for r in after}
    scenarios["legacy_unattributed"].update({
        "new_ids": sorted(after_ids - before_ids),
        "unattributed_present": "unattributed" in after_ids,
        "no_random_ids": all(rid == "unattributed" or rid in before_ids
                             for rid in after_ids - before_ids),
    })

    # 7. full queue consumption after finish
    pcm7 = pattern(0.65, int(sr * 0.05))

    def s7():
        bridge.push_pcm(pcm7, sr, request_id="out-9")
        ledger.finish("out-9")
        wait_until(lambda: (rec(ledger, "out-9") or {}).get("terminal_state") == "completed")
    cap = capture(s7)
    verify("full_queue_consumption", cap, pcm7)
    r9 = rec(ledger, "out-9")
    scenarios["full_queue_consumption"].update({
        "buffered": r9["buffered_samples"],
        "completed": r9["terminal_state"] == "completed",
        "balance_ok": balance_ok(r9),
    })

    # global invariants over every record of this run
    snap = ledger.snapshot(limit=1000)
    records = snap["requests"]
    scenarios["_invariants"] = {
        "records": len(records),
        "balance_all_ok": all(balance_ok(r) for r in records),
        "consumed_monotonic_all": all(
            r["last_played_offset"] == r["total_samples_consumed"] for r in records),
        "unattributed_samples": snap["unattributed_samples"],
        "metadata_mismatches": snap["metadata_mismatches"],
        "pending_samples": snap["pending_samples"],
        "underruns": snap["underruns"],
        "idle_callbacks": snap["idle_callbacks"],
        "callbacks": snap["callbacks"],
        "max_consecutive_underruns": snap["max_consecutive_underruns"],
    }
    bridge.stop()
    recorder.stop()
    uninstall_taps()
    payload = {"protocol": PROTOCOL, "sample_rate": sr,
               "sink": "cable_out", "scenarios": scenarios}
    path = write_result(Path(args.outdir), "offsets", payload)
    print(json.dumps({"written": str(path),
                      "summary": {k: {"status": v.get("status"),
                                      "corr": v.get("correlation"),
                                      "captured": v.get("captured_samples")}
                                  for k, v in scenarios.items() if isinstance(v, dict)}},
                     indent=2))


# --------------------------------------------------------------------------- #
# underrun under load
# --------------------------------------------------------------------------- #
def tone(seconds, sr=48000, freq=440.0, amp=0.02):
    t = np.arange(max(1, int(seconds * sr)), dtype=np.float64) / sr
    return (amp * np.sin(2 * np.pi * freq * t)).astype(np.float32)


def cpu_stress(n=12):
    procs = []
    for _ in range(n):
        procs.append(subprocess.Popen(
            [sys.executable, "-c", "while True: pass"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
    return procs


def stop_stress(procs):
    for p in procs:
        try:
            p.kill()
        except Exception:
            pass
    for p in procs:
        try:
            p.wait(timeout=5)
        except Exception:
            pass


def gpu_stress(seconds):
    eng = engine_python()
    if not eng:
        return None
    code = (
        "import torch,time\n"
        "t=time.time()\n"
        "a=torch.randn(4096,4096,device='cuda')\n"
        "b=torch.randn(4096,4096,device='cuda')\n"
        "n=0\n"
        f"while time.time()-t < {float(seconds)}:\n"
        "    a=a@b\n"
        "    n+=1\n"
        "torch.cuda.synchronize()\n"
        "print(n)\n")
    return subprocess.Popen([eng, "-c", code],
                            stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL)


def _series(records, start_underruns):
    """Consecutive underrun callbacks -> list of (length, duration_ms)."""
    series = []
    cur = 0
    prev = start_underruns
    for r in records:
        u = r[4]
        if u is not None and u > prev:
            cur += 1
        elif cur:
            series.append(cur)
            cur = 0
        if u is not None:
            prev = u
    if cur:
        series.append(cur)
    return series


def summarize_window(sessions, marks, scenario, expectation):
    out = {}
    for name, (tap, ledger) in sessions.items():
        mark = marks[name]
        records = tap.records[mark[0]:]
        frames = [r[2] for r in records]
        sr = float(tap.samplerate or ledger.sample_rate or 48000)
        block_ms = (Counter(frames).most_common(1)[0][0] / sr * 1000.0
                    if frames else None)
        series = _series(records, mark[1])
        entry = {
            "callbacks": len(records),
            "underruns": ledger.underruns - mark[1],
            "insufficient_callbacks": ledger.insufficient_callbacks - mark[2],
            "starved_frames": ledger.starved_frames - mark[3],
            "starved_ms": round((ledger.starved_frames - mark[3]) * 1000.0 / sr, 3),
            "idle_callbacks": ledger.idle_callbacks - mark[5],
            "series_count": len(series),
            "series_lengths": series[:40],
            "series_total_callbacks": sum(series),
            "max_series_callbacks": max(series) if series else 0,
            "series_duration_ms": ([round(s * block_ms, 1) for s in series[:40]]
                                   if block_ms else []),
            "expected_block_ms": round(block_ms, 3) if block_ms else None,
        }
        if expectation == "no_underruns":
            entry["status"] = "PASS" if entry["underruns"] == 0 else "FAIL"
            entry["criterion"] = "underruns == 0"
        elif expectation == "idle":
            entry["status"] = ("PASS" if entry["underruns"] == 0
                               and entry["idle_callbacks"] > 0 else "FAIL")
            entry["criterion"] = "underruns == 0 and idle_callbacks > 0"
        else:
            entry["status"] = "MEASURED"
            entry["criterion"] = "recorded (load scenario; no zero target)"
        out[name] = entry
    return out


def _marks(sessions):
    return {name: (len(tap.records), ledger.underruns,
                   ledger.insufficient_callbacks, ledger.starved_frames,
                   ledger.callbacks, ledger.idle_callbacks)
            for name, (tap, ledger) in sessions.items()}


def _feed(stop, push, period, chunk_seconds, sr, rid, jitter=0.0):
    while not stop.is_set():
        seconds = chunk_seconds
        if jitter:
            seconds = max(0.004, chunk_seconds + np.random.uniform(-jitter, jitter))
        push(tone(seconds, sr), rid)
        stop.wait(max(0.0, period + (np.random.uniform(0, 0.02) if jitter else 0.0)))


def _underrun_playback_out(routes, results):
    """Underrun matrix for the LiveEngine fallback sink playback_out.

    Each scenario gets a fresh LiveEngine + stream: the production drain thread
    closes an idle stream after 2 s, which would otherwise detach the timing tap
    between windows.
    """
    from PySide6.QtCore import QCoreApplication
    QCoreApplication.instance() or QCoreApplication([])
    import live_engine

    def new_session():
        engine = live_engine.LiveEngine()
        engine._out_idx = routes["cable_in_out"]
        registry = TapRegistry()
        install_taps(registry)
        engine._emit_audio(tone(0.1, SR_TTS), request_id="p-first")
        time.sleep(0.2)
        candidates = [t for t in registry.taps
                      if t.label.endswith("_play_callback")]
        # _ensure_playback tries 24 kHz first: that stream is created then fails
        # to start, so only the tap of the stream that actually runs has records.
        tap = max(candidates, key=lambda t: len(t.records)) if candidates else None
        if tap is None or engine._play_stream is None:
            uninstall_taps()
            return None, None, None
        led = engine.metrics.ledger("playback_out")
        engine._finish_playback_request("p-first")
        wait_until(lambda: not engine._play_queue, timeout=5.0, interval=0.01)
        return engine, registry, {"playback_out": (tap, led)}

    def close(engine, registry):
        try:
            if engine is not None and engine._play_stream is not None:
                engine._play_stream.stop()
                engine._play_stream.close()
                engine._play_stream = None
        except Exception:
            pass
        uninstall_taps()

    def run(label, seconds, expectation, feed=None, action=None):
        engine, registry, sessions = new_session()
        if sessions is None:
            results[label] = {"playback_out": {
                "status": "NOT APPLICABLE",
                "reason": "playback_out stream did not open"}}
            return
        try:
            marks = _marks(sessions)
            if action is not None:
                action(engine)
            stop = threading.Event()
            threads = []
            if feed is not None:
                for fn in feed:
                    th = threading.Thread(target=fn, args=(stop, engine),
                                          daemon=True)
                    th.start()
                    threads.append(th)
            time.sleep(seconds)
            stop.set()
            for th in threads:
                th.join(timeout=3)
            time.sleep(0.1)
            results[label] = summarize_window(sessions, marks, label, expectation)
        finally:
            close(engine, registry)

    run("p_idle", 3.0, "idle")

    def one(engine):
        engine._emit_audio(tone(0.5, SR_TTS), request_id="p-one")
        engine._finish_playback_request("p-one")
    run("p_normal_one", 0.8, "no_underruns", action=one)

    def feed_uneven(stop, engine):
        while not stop.is_set():
            engine._emit_audio(tone(float(np.random.uniform(0.005, 0.015)), SR_TTS),
                               request_id="p-stream")
            stop.wait(float(np.random.uniform(0.0, 0.02)))
    run("p_streaming_small_uneven", 4.0, "recorded", feed=[feed_uneven])

    def feed_cont(stop, engine):
        while not stop.is_set():
            engine._emit_audio(tone(0.1, SR_TTS), request_id="p-load")
            stop.wait(0.05)

    stress = cpu_stress(12)
    try:
        run("p_load_cpu", 5.0, "recorded", feed=[feed_cont])
        ev = {
            "cpu_load_pct": ps_capture(
                "(Get-CimInstance Win32_Processor).LoadPercentage"),
            "stress_processes": len(stress),
        }
        for entry in results["p_load_cpu"].values():
            entry["load_evidence"] = ev
    finally:
        stop_stress(stress)
    run("p_recovery", 3.0, "no_underruns", feed=[feed_cont])


def cmd_underrun(args):
    routes = route_devices()
    bridge = mic_bridge.MicBridge(routes["mic_in"], routes["cable_in_out"],
                                  monitor_device=routes["headphones_out"])
    bridge.ducked = True
    registry = TapRegistry()
    install_taps(registry)
    bridge.start()
    taps = {t.label: t for t in registry.taps}
    sessions = {
        "cable_out": (taps["MicBridge._out_callback"],
                      bridge.metrics.ledger("cable_out")),
        "monitor_out": (taps["MicBridge._mon_callback"],
                        bridge.metrics.ledger("monitor_out")),
    }
    sr = bridge.sr
    results = {}

    def drain(timeout=20.0):
        wait_until(lambda: (
            bridge.metrics.ledger("cable_out").snapshot()["pending_samples"] == 0
            and bridge.metrics.ledger("monitor_out").snapshot()["pending_samples"] == 0),
            timeout=timeout, interval=0.01)

    def run(label, seconds, expectation, feed=None, action=None):
        marks = _marks(sessions)
        if action is not None:
            action()
        stop = threading.Event()
        threads = []
        if feed is not None:
            for fn in feed:
                th = threading.Thread(target=fn, args=(stop,), daemon=True)
                th.start()
                threads.append(th)
        time.sleep(seconds)
        stop.set()
        for th in threads:
            th.join(timeout=3)
        time.sleep(0.1)
        results[label] = summarize_window(sessions, marks, label, expectation)
        drain()

    run("idle", 3.0, "idle")

    def one():
        bridge.push_pcm(tone(0.5, sr), sr, request_id="u-one")
        bridge.metrics.finish("u-one")
    run("normal_one", 0.8, "no_underruns", action=one)

    def several():
        for i in range(3):
            rid = f"u-sev-{i}"
            bridge.push_pcm(tone(0.2, sr), sr, request_id=rid)
            bridge.metrics.finish(rid)
    run("normal_several", 0.8, "no_underruns", action=several)

    def feed_cont(stop):
        _feed(stop, lambda pcm, rid: bridge.push_pcm(pcm, sr, request_id=rid),
              0.05, 0.1, sr, "u-long")
    run("normal_long", 5.0, "no_underruns", feed=[feed_cont])
    bridge.metrics.finish("u-long")
    time.sleep(0.8)

    def feed_uneven(stop):
        _feed(stop, lambda pcm, rid: bridge.push_pcm(pcm, sr, request_id=rid),
              0.005, 0.01, sr, "u-stream", jitter=0.005)
    run("streaming_small_uneven", 4.0, "recorded", feed=[feed_uneven])
    bridge.metrics.finish("u-stream")
    time.sleep(0.8)

    # stop / resume: queue runs dry in the middle, then resumes (positive control:
    # the starvation must be visible as underruns, otherwise the counter is not proven)
    def feed_stop_resume(stop):
        for _ in range(2):
            bridge.push_pcm(tone(0.05, sr), sr, request_id="u-resume")
            stop.wait(0.05)
        time.sleep(0.4)          # longer than the 0.1 s buffered -> real starvation
        while not stop.is_set():
            bridge.push_pcm(tone(0.1, sr), sr, request_id="u-resume")
            stop.wait(0.05)
    run("streaming_stop_resume", 3.0, "recorded", feed=[feed_stop_resume])
    bridge.metrics.finish("u-resume")
    time.sleep(0.8)

    def load_evidence(extra=None):
        ev = {
            "cpu_load_pct": ps_capture(
                "(Get-CimInstance Win32_Processor).LoadPercentage"),
            "gpu": ps_capture(
                "nvidia-smi --query-gpu=utilization.gpu,memory.used "
                "--format=csv,noheader"),
        }
        if extra:
            ev.update(extra)
        return ev

    # CPU load
    stress = cpu_stress(12)
    try:
        run("load_cpu", 5.0, "recorded", feed=[feed_cont])
        ev = load_evidence({"stress_processes": len(stress)})
        for entry in results["load_cpu"].values():
            entry["load_evidence"] = ev
        bridge.metrics.finish("u-long")
        time.sleep(0.5)
    finally:
        stop_stress(stress)

    # GPU load (diagnostic; the engine Python with torch is used only to create load)
    gpu = gpu_stress(30.0)
    try:
        run("load_gpu", 5.0, "recorded", feed=[feed_cont])
        ev = load_evidence({"gpu_stress_running": bool(gpu is not None and gpu.poll() is None)})
        for entry in results["load_gpu"].values():
            entry["load_evidence"] = ev
        bridge.metrics.finish("u-long")
    finally:
        if gpu is not None:
            try:
                gpu.kill()
                gpu.wait(timeout=5)
            except Exception:
                pass
    time.sleep(0.5)

    # CPU + GPU together, both outputs fed (outgoing to cable+monitor, incoming to monitor)
    stress = cpu_stress(12)
    gpu = gpu_stress(30.0)

    def feed_both(stop):
        def out_push(pcm, rid):
            bridge.push_pcm(pcm, sr, request_id=rid)

        def in_push(pcm, rid):
            bridge.push_incoming_pcm(pcm, sr, request_id=rid)
        t1 = threading.Thread(target=_feed, args=(stop, out_push, 0.05, 0.1, sr, "u-load-out"),
                              daemon=True)
        t2 = threading.Thread(target=_feed, args=(stop, in_push, 0.05, 0.1, sr, "u-load-in"),
                              daemon=True)
        t1.start()
        t2.start()
        t1.join()
        t2.join()
    try:
        run("load_cpu_gpu_both_outputs", 5.0, "recorded", feed=[feed_both])
        ev = load_evidence({"stress_processes": len(stress),
                            "gpu_stress_running": bool(gpu is not None and gpu.poll() is None)})
        for entry in results["load_cpu_gpu_both_outputs"].values():
            entry["load_evidence"] = ev
        bridge.metrics.finish("u-load-out")
        bridge.metrics.finish("u-load-in")
    finally:
        stop_stress(stress)
        if gpu is not None:
            try:
                gpu.kill()
            except Exception:
                pass
    time.sleep(0.5)

    # recovery: after load, continuous feed must not keep underrunning
    def feed_recovery(stop):
        _feed(stop, lambda pcm, rid: bridge.push_pcm(pcm, sr, request_id=rid),
              0.05, 0.1, sr, "u-recovery")
    run("recovery", 3.0, "no_underruns", feed=[feed_recovery])
    bridge.metrics.finish("u-recovery")
    time.sleep(0.5)

    bridge.stop()
    uninstall_taps()
    _underrun_playback_out(routes, results)
    payload = {"protocol": PROTOCOL, "sample_rate": sr, "scenarios": results}
    path = write_result(Path(args.outdir), "underrun", payload)
    print(json.dumps({"written": str(path), "scenarios": {
        k: {s: {"underruns": v[s]["underruns"], "status": v[s]["status"],
                "max_series": v[s]["max_series_callbacks"]}
            for s in v} for k, v in results.items()}}, indent=2))

# --------------------------------------------------------------------------- #
# T6/T7: route latency with loopback correlation
# --------------------------------------------------------------------------- #
def chirp(seconds, sr, f0, f1, amp=0.06):
    n = max(1, int(seconds * sr))
    t = np.arange(n, dtype=np.float64) / sr
    phase = 2 * np.pi * (f0 * t + (f1 - f0) * t * t / (2.0 * seconds))
    x = amp * np.sin(phase)
    fade = max(1, int(0.005 * sr))
    x[:fade] *= np.linspace(0.0, 1.0, fade)
    x[-fade:] *= np.linspace(1.0, 0.0, fade)
    return x.astype(np.float32)


def sliding_normcorr(signal, template):
    """Normalized cross-correlation of ``template`` over ``signal``.

    Returns (r, k) arrays for every valid offset (len(signal)-len(template)+1).
    """
    x = np.asarray(signal, dtype=np.float64)
    s = np.asarray(template, dtype=np.float64)
    n = len(s)
    if len(x) < n or n < 8:
        return np.zeros(0), np.zeros(0)
    s = s - s.mean()
    ss = float((s * s).sum())
    if ss <= 1e-12:
        return np.zeros(0), np.zeros(0)
    csum = np.concatenate([[0.0], np.cumsum(x)])
    csum2 = np.concatenate([[0.0], np.cumsum(x * x)])
    win_sum = csum[n:] - csum[:-n]
    win_sum2 = csum2[n:] - csum2[:-n]
    win_mean = win_sum / n
    win_var = np.maximum(win_sum2 / n - win_mean * win_mean, 0.0)
    size = len(x) + n - 1
    corr = np.fft.irfft(np.fft.rfft(x, size) * np.conj(np.fft.rfft(s, size)),
                       size)[:len(x) - n + 1]
    den = np.sqrt(win_var * n) * math.sqrt(ss)
    r = np.zeros_like(corr)
    ok = den > 1e-12
    r[ok] = corr[ok] / den[ok]
    return r, win_mean


def detect(signal, template, threshold):
    r, _ = sliding_normcorr(signal, template)
    if r.size == 0:
        return {"detected": False, "correlation": None, "offset": None}
    k = int(np.argmax(r))
    peak = float(r[k])
    return {"detected": bool(peak >= threshold), "correlation": round(peak, 6),
            "offset": k}


class PyAudioLoopbackRecorder:
    """WASAPI endpoint loopback capture (pyaudiowpatch) for an output endpoint."""

    def __init__(self, loopback_index, blocksize=256):
        self.loopback_index = loopback_index
        self.blocksize = blocksize
        self.chunks = []
        self.times = []
        self.frames = []
        self.rate = 48000
        self.channels = 2
        self._pa = None
        self._stream = None

    def _callback(self, in_data, frame_count, time_info, status):
        import pyaudiowpatch as pa
        self.times.append(now())
        self.frames.append(frame_count)
        x = np.frombuffer(in_data, dtype=np.float32)
        if self.channels > 1 and x.size >= self.channels:
            x = x[:(x.size // self.channels) * self.channels].reshape(
                -1, self.channels)[:, 0]
        self.chunks.append(x.copy())
        return (None, pa.paContinue)

    def start(self):
        import pyaudiowpatch as pa
        self._pa = pa.PyAudio()
        info = self._pa.get_device_info_by_index(self.loopback_index)
        self.rate = int(info["defaultSampleRate"])
        self.channels = int(info["maxInputChannels"])
        self._stream = self._pa.open(
            format=pa.paFloat32, channels=self.channels, rate=self.rate,
            input=True, input_device_index=self.loopback_index,
            frames_per_buffer=self.blocksize, stream_callback=self._callback)
        self._stream.start_stream()

    def stop(self):
        try:
            if self._stream is not None:
                self._stream.stop_stream()
                self._stream.close()
        finally:
            self._stream = None
            if self._pa is not None:
                self._pa.terminate()
                self._pa = None


def headphone_loopback_index():
    import pyaudiowpatch as pa
    p = pa.PyAudio()
    try:
        for i in range(p.get_device_count()):
            d = p.get_device_info_by_index(i)
            if (d.get("isLoopbackDevice")
                    and "Nari Ultimate - Game" in d.get("name", "")):
                return i
    finally:
        p.terminate()
    return None


def _t67_mode(mode, routes, args):
    sr = 48000
    if mode == "cable":
        bridge = mic_bridge.MicBridge(routes["mic_in"], routes["cable_in_out"],
                                      monitor_device=None)
        ledger = bridge.metrics.ledger("cable_out")
        recorder = Recorder(routes["cable_out_in"], sr, channels=2,
                            blocksize=256)
        push = lambda pcm, rid: bridge.push_pcm(pcm, sr, request_id=rid)
        route = ("MicBridge.push_pcm -> cable_out WASAPI -> VB-CABLE CABLE Input "
                 "-> CABLE Output -> sounddevice InputStream (256-frame blocks)")
    else:
        loop_index = headphone_loopback_index()
        if loop_index is None:
            return {"mode": mode, "status": "NOT MEASURED",
                    "reason": "no WASAPI loopback endpoint for the headphones"}
        bridge = mic_bridge.MicBridge(routes["mic_in"], routes["cable_in_out"],
                                      monitor_device=routes["headphones_out"])
        ledger = bridge.metrics.ledger("monitor_out")
        recorder = PyAudioLoopbackRecorder(loop_index)
        push = lambda pcm, rid: bridge.push_incoming_pcm(pcm, sr, request_id=rid)
        route = ("MicBridge.push_incoming_pcm -> monitor_out WASAPI (headphones) "
                 "-> WASAPI endpoint loopback via pyaudiowpatch")
    bridge.ducked = True
    recorder.start()
    bridge.start()
    sr = recorder.rate
    proto = PROTOCOL["t67_signal"]
    threshold = PROTOCOL["t7_corr_threshold"]
    frag_n = int(PROTOCOL["t7_fragment_seconds"] * sr)
    runs = []
    try:
        for i in range(args.runs):
            source = chirp(proto["seconds"], sr,
                           proto["chirp_hz"][0] + 17 * i,
                           proto["chirp_hz"][1] + 17 * i,
                           proto["amplitude"])
            time.sleep(0.15)
            idx0 = len(recorder.chunks)
            under0 = ledger.underruns
            t0 = now()
            rid = f"{'out' if mode == 'cable' else 'in'}-t67-{i}"
            push(source, rid)
            t5 = now()
            consumed_ok = wait_until(
                lambda: (rec(ledger, rid) or {}).get("total_samples_consumed") == len(source),
                timeout=3.0)
            ledger.finish(rid)
            wait_until(lambda: (rec(ledger, rid) or {}).get("terminal_state")
                       == "completed", timeout=3.0)
            time.sleep(0.25)
            idx1 = len(recorder.chunks)
            chunks = recorder.chunks[idx0:idx1]
            times = recorder.times[idx0:idx1]
            frames = recorder.frames[idx0:idx1]
            data = (np.concatenate(chunks) if chunks
                    else np.zeros(0, dtype=np.float32))
            # end-anchored sample clock: last sample of a block is at callback time
            t_of_sample = []
            for t_cb, fr in zip(times, frames):
                t_of_sample.extend(t_cb - (fr - 1 - np.arange(fr)) / sr)
            t_of_sample = np.asarray(t_of_sample, dtype=np.float64)
            whole = detect(data, source, threshold)
            frag = detect(data, source[:frag_n], threshold)
            rec_run = rec(ledger, rid) or {}
            t6 = rec_run.get("playback_started_ts")
            t7 = (float(t_of_sample[whole["offset"]])
                  if whole["detected"] and whole["offset"] is not None
                  and whole["offset"] < len(t_of_sample) else None)
            runs.append({
                "run": i,
                "request_id": rid,
                "pushed_samples": int(len(source)),
                "consumed_samples": rec_run.get("total_samples_consumed"),
                "consumed_ok": consumed_ok,
                "missing_samples": int(len(source) - (rec_run.get("total_samples_consumed") or 0)),
                "T0": t0, "T5": t5, "T6": t6, "T7": t7,
                "T5-T0_ms": round((t5 - t0) * 1000.0, 3),
                "T6-T5_ms": (round((t6 - t5) * 1000.0, 3) if t6 else None),
                "T7-T6_ms": (round((t7 - t6) * 1000.0, 3) if (t7 and t6) else None),
                "T7-T0_ms": (round((t7 - t0) * 1000.0, 3) if t7 else None),
                "underruns": ledger.underruns - under0,
                "correlation_whole": whole["correlation"],
                "correlation_first_fragment": frag["correlation"],
                "confidence": whole["correlation"],
                "status": "PASS" if whole["detected"] and t7 is not None else "NOT MEASURED",
            })
            print(f"{mode} run {i}: r={whole['correlation']} T7-T6="
                  f"{runs[-1]['T7-T6_ms']} ms", file=sys.stderr)
    finally:
        bridge.stop()
        recorder.stop()

    latencies = [r["T7-T6_ms"] for r in runs if r["T7-T6_ms"] is not None]
    measured = sum(1 for r in runs if r["status"] == "PASS")
    return {
        "mode": mode,
        "protocol": {"corr_threshold": threshold,
                     "fragment_seconds": PROTOCOL["t7_fragment_seconds"],
                     "signal": proto,
                     "definitions": {
                         "T0": "immediately before push (harness run start; no TTS in this loop)",
                         "T5": "push returned (fragment in the sink queue)",
                         "T6": "first device callback that took samples (ledger playback_started_ts)",
                         "T7": "first loopback sample whose whole-signal normalized "
                               "correlation >= threshold; sample clock end-anchored to the "
                               "capture callback timestamp",
                     },
                     "route": route,
                     "audible_start": "UNVERIFIED: T7 is loopback-detected, not heard; no "
                                      "independent acoustic measurement"},
        "runs": runs,
        "aggregate": {
            "runs": len(runs),
            "measured": measured,
            "not_measured": len(runs) - measured,
            "T7-T6_ms": stats(latencies),
            "route_instability_std_ms": (round(statistics.pstdev(latencies), 3)
                                        if len(latencies) > 1 else None),
            "underruns_total": sum(r["underruns"] for r in runs),
            "missing_samples_total": sum(r["missing_samples"] for r in runs),
            "status": ("PASS" if measured == len(runs) else
                       "PARTIAL" if measured else "NOT MEASURED"),
        },
    }


def cmd_t67(args):
    routes = route_devices()
    modes = ["cable", "monitor"] if args.mode == "both" else [args.mode]
    payload = {"sample_rate": 48000, "modes": {}}
    for mode in modes:
        payload["modes"][mode] = _t67_mode(mode, routes, args)
    path = write_result(Path(args.outdir), "t67" if len(modes) > 1 else f"t67_{modes[0]}",
                        payload)
    print(json.dumps({"written": str(path), "aggregate": {
        m: v.get("aggregate") for m, v in payload["modes"].items()}}, indent=2))



# --------------------------------------------------------------------------- #
# lifecycle: seq reuse, re-push after cancel, monitor rate/device change, legacy
# --------------------------------------------------------------------------- #
def cmd_lifecycle(args):
    routes = route_devices()
    monitor_alt = find_device("out", "LG ULTRAGEAR")
    if monitor_alt is None or monitor_alt == routes["headphones_out"]:
        monitor_alt = find_device("out", "Realtek Digital Output")
    bridge = mic_bridge.MicBridge(routes["mic_in"], routes["cable_in_out"],
                                  monitor_device=routes["headphones_out"])
    bridge.ducked = True
    bridge.start()
    sr = bridge.sr
    cable = bridge.metrics.ledger("cable_out")
    monitor = bridge.metrics.ledger("monitor_out")
    results = {}

    def wait_consumed(led, rid, n, timeout=6.0):
        return wait_until(lambda: (rec(led, rid) or {}).get(
            "total_samples_consumed", 0) >= n, timeout=timeout)

    # A. seq reuse: consecutive, after completion
    bridge.push_pcm(pattern(0.10, 2000), sr, request_id="out-reuse-1")
    cable.finish("out-reuse-1")
    wait_until(lambda: (rec(cable, "out-reuse-1") or {}).get("terminal_state") == "completed")
    before = rec(cable, "out-reuse-1")
    bridge.push_pcm(pattern(0.12, 1000), sr, request_id="out-reuse-1")
    wait_consumed(cable, "out-reuse-1", 3000)
    after = rec(cable, "out-reuse-1")
    results["seq_reuse_after_completion"] = {
        "terminal_state_before": before["terminal_state"],
        "terminal_state_after": after["terminal_state"],
        "pushed_before": before["total_samples_pushed"],
        "pushed_after": after["total_samples_pushed"],
        "consumed_before": before["total_samples_consumed"],
        "consumed_after": after["total_samples_consumed"],
        "terminal_state_stale": after["terminal_state"] == before["terminal_state"],
        "balance_ok": balance_ok(after),
        "status": "MEASURED (documented limitation: terminal_state of first lifecycle)",
    }
    cable.finish("out-reuse-1")
    wait_until(lambda: cable.snapshot()["pending_samples"] == 0)

    # B. seq reuse after cancel
    bridge.push_pcm(pattern(0.14, 3000), sr, request_id="out-reuse-2")
    wait_consumed(cable, "out-reuse-2", 512)
    bridge.clear_stream()
    cancelled = rec(cable, "out-reuse-2")
    bridge.push_pcm(pattern(0.16, 1000), sr, request_id="out-reuse-2")
    wait_consumed(cable, "out-reuse-2", cancelled["total_samples_consumed"] + 500)
    after = rec(cable, "out-reuse-2")
    results["seq_reuse_after_cancel"] = {
        "terminal_state": after["terminal_state"],
        "cancel_reason": after["cancel_reason"],
        "discarded_at_cancel": cancelled["total_samples_discarded"],
        "consumed_at_cancel": cancelled["total_samples_consumed"],
        "consumed_after_repush": after["total_samples_consumed"],
        "pushed_after_repush": after["total_samples_pushed"],
        "balance_ok": balance_ok(after),
        "cancel_never_played_discarded": (after["total_samples_consumed"]
                                         < after["total_samples_pushed"]),
        "status": "MEASURED",
    }
    cable.cancel("cleanup", request_id="out-reuse-2")
    wait_until(lambda: cable.snapshot()["pending_samples"] == 0)

    # C. simultaneous opposite directions
    bridge.push_pcm(pattern(0.18, 2000), sr, request_id="out-sim")
    bridge.push_incoming_pcm(pattern(0.20, 1500), sr, request_id="in-sim")
    ok1 = wait_consumed(cable, "out-sim", 2000)
    ok2 = wait_consumed(monitor, "in-sim", 1500)
    cable.finish("out-sim")
    monitor.finish("in-sim")
    results["simultaneous_opposite_directions"] = {
        "cable_has_out": rec(cable, "out-sim") is not None,
        "cable_has_in": rec(cable, "in-sim") is not None,
        "monitor_has_in": rec(monitor, "in-sim") is not None,
        "monitor_has_out": rec(monitor, "out-sim") is not None,
        "out_consumed": (rec(cable, "out-sim") or {}).get("total_samples_consumed"),
        "in_consumed": (rec(monitor, "in-sim") or {}).get("total_samples_consumed"),
        "no_cross_request_attribution": (
            rec(cable, "in-sim") is None and (rec(cable, "out-sim") or {}
                                              ).get("total_samples_consumed") == 2000),
        "status": "PASS" if ok1 and ok2 else "FAIL",
    }

    # D. re-push after cancel: before first push
    cable.cancel("cancel_before_push", request_id="out-repush")
    bridge.push_pcm(pattern(0.22, 1200), sr, request_id="out-repush")
    wait_consumed(cable, "out-repush", 600)
    r = rec(cable, "out-repush")
    results["repush_after_cancel_before_first_push"] = {
        "terminal_state": r["terminal_state"],
        "played_after_push": r["played_ms"],
        "consumed": r["total_samples_consumed"],
        "balance_ok": balance_ok(r),
        "status": "MEASURED",
    }
    cable.cancel("cleanup", request_id="out-repush")
    wait_until(lambda: cable.snapshot()["pending_samples"] == 0)

    # E. late chunk after terminal state
    bridge.push_pcm(pattern(0.24, 1000), sr, request_id="out-late")
    cable.finish("out-late")
    wait_until(lambda: (rec(cable, "out-late") or {}).get("terminal_state") == "completed")
    pre_late = rec(cable, "out-late")
    bridge.push_pcm(pattern(0.26, 500), sr, request_id="out-late")
    wait_consumed(cable, "out-late", 1500)
    post_late = rec(cable, "out-late")
    results["late_chunk_after_terminal"] = {
        "terminal_before": pre_late["terminal_state"],
        "terminal_after": post_late["terminal_state"],
        "pushed_before": pre_late["total_samples_pushed"],
        "pushed_after": post_late["total_samples_pushed"],
        "consumed_after": post_late["total_samples_consumed"],
        "balance_ok": balance_ok(post_late),
        "status": "MEASURED",
    }
    cable.finish("out-late")
    wait_until(lambda: cable.snapshot()["pending_samples"] == 0)

    # F. monitor device change while queued data exists
    bridge.push_incoming_pcm(pattern(0.28, 4000), sr, request_id="in-mdev")
    wait_consumed(monitor, "in-mdev", 512)
    before_sr = bridge._mon_sr
    bridge.push_incoming_pcm(pattern(0.30, 4000), sr, request_id="in-mdev-2")
    old_monitor = monitor
    bridge.set_monitor_device(monitor_alt)
    time.sleep(0.3)
    new_monitor = bridge.metrics.ledger("monitor_out")
    results["monitor_device_change"] = {
        "monitor_device_before": routes["headphones_out"],
        "monitor_device_after": monitor_alt,
        "sample_rate_before": before_sr,
        "sample_rate_after": bridge._mon_sr,
        "monitor_ok_after": bridge._mon is not None,
        "monitor_error": bridge.monitor_error,
        "queue_pending_after": new_monitor.snapshot()["pending_samples"],
        "cancelled_in_mdev": (rec(new_monitor, "in-mdev") or {}).get("terminal_state"),
        "discarded_in_mdev": (rec(new_monitor, "in-mdev") or {}).get("total_samples_discarded"),
        "status": "MEASURED",
    }

    # G. monitor close/reopen
    bridge.set_monitor_device(None)
    closed = bridge._mon is None
    bridge.set_monitor_device(routes["headphones_out"])
    time.sleep(0.3)
    results["monitor_close_reopen"] = {
        "closed": closed,
        "reopened": bridge._mon is not None,
        "sample_rate": bridge._mon_sr,
        "monitor_error": bridge.monitor_error,
        "status": "PASS" if closed and bridge._mon is not None else "FAIL",
    }

    # H. monitor at another real supported rate (MME endpoint, 44.1 kHz) with
    #    queued data: validates per-segment played_ms math on a real stream.
    mme_alt = None
    mme_index = next(i for i, h in enumerate(sd.query_hostapis())
                     if h["name"] == "MME")
    for i, dev in enumerate(sd.query_devices()):
        if (dev["hostapi"] == mme_index
                and dev["max_output_channels"] > 0
                and "Razer Nari Ultimate" in dev["name"]):
            mme_alt = i
            break
    rate_result = {"mme_device": mme_alt}
    if mme_alt is not None:
        try:
            old = bridge._mon
            if old is not None:
                old.stop()
                old.close()
            stream = sd.OutputStream(device=mme_alt, samplerate=44100,
                                     channels=1, dtype="float32",
                                     blocksize=1024, callback=bridge._mon_callback)
            stream.start()
            bridge._mon = stream
            bridge._mon_sr = 44100
            monitor.set_sample_rate(44100)
            rate_result.update({"opened": True, "rate": 44100})
        except Exception as exc:
            rate_result.update({"opened": False,
                                "error": f"{type(exc).__name__}: {exc}"})
    if rate_result.get("opened"):
        bridge.push_incoming_pcm(pattern(0.32, 4410), sr,
                                 request_id="in-rate")
        wait_consumed(monitor, "in-rate", 2205)
        r = rec(monitor, "in-rate")
        rate_result.update({
            "consumed": r["total_samples_consumed"],
            "played_ms": r["played_ms"],
            "played_ms_expected": round(r["total_samples_consumed"] * 1000.0 / 44100, 3),
            "rate_used": r["sample_rate"],
            "matches_actual_rate": abs(r["played_ms"] - r["total_samples_consumed"]
                                       * 1000.0 / 44100) < 0.5,
        })
        rate_result["status"] = ("PASS" if rate_result["matches_actual_rate"]
                                 else "FAIL")
        # restore the WASAPI monitor
        try:
            bridge._mon.stop()
            bridge._mon.close()
        except Exception:
            pass
        bridge._mon = None
        bridge._mon_sr = 0
        bridge.set_monitor_device(None)
        bridge.set_monitor_device(routes["headphones_out"])
        time.sleep(0.3)
    results["monitor_other_rate_segment"] = rate_result

    # I. legacy call without request_id on the monitor bus
    ids_before = {r["request_id"] for r in monitor.snapshot(limit=1000)["requests"]}
    bridge.push_incoming_pcm(pattern(0.34, 800), sr)
    wait_consumed(monitor, "unattributed", 400)
    ids_after = {r["request_id"] for r in monitor.snapshot(limit=1000)["requests"]}
    results["legacy_monitor_unattributed"] = {
        "new_ids": sorted(ids_after - ids_before),
        "unattributed_present": "unattributed" in ids_after,
        "no_random_ids": all(rid == "unattributed" for rid in ids_after - ids_before),
        "status": "PASS" if (ids_after - ids_before) <= {"unattributed"} else "FAIL",
    }

    bridge.stop()
    payload = {"protocol": PROTOCOL, "sample_rate": sr, "scenarios": results}
    path = write_result(Path(args.outdir), "lifecycle", payload)
    print(json.dumps({"written": str(path), "scenarios": {
        k: v.get("status") for k, v in results.items()}}, indent=2))


# --------------------------------------------------------------------------- #
# device reopen / recovery
# --------------------------------------------------------------------------- #
def cmd_reopen(args):
    routes = route_devices()
    cable_idx = routes["cable_in_out"]
    bridge = mic_bridge.MicBridge(routes["mic_in"], cable_idx,
                                  monitor_device=routes["headphones_out"])
    bridge.ducked = True
    cable = bridge.metrics.ledger("cable_out")
    monitor = bridge.metrics.ledger("monitor_out")
    events = []
    results = {}

    def mark(event, **kw):
        events.append({"t": round(now(), 6), "event": event, **kw})

    def wait_consumed(led, rid, n, timeout=6.0):
        return wait_until(lambda: (rec(led, rid) or {}).get(
            "total_samples_consumed", 0) >= n, timeout=timeout)

    bridge.start()
    mark("start", sr=bridge.sr, monitor_sr=bridge._mon_sr)
    bridge.push_pcm(pattern(0.10, 2000), bridge.sr, request_id="out-ro-1")
    wait_consumed(cable, "out-ro-1", 1024)
    before = cable.snapshot(limit=1000)

    # 1. normal stop -> close -> reopen -> continued work
    bridge.stop()
    mark("stop")
    lost = rec(cable, "out-ro-1")
    bridge.start()
    mark("restart", sr=bridge.sr, monitor_sr=bridge._mon_sr)
    bridge.push_pcm(pattern(0.12, 1500), bridge.sr, request_id="out-ro-2")
    ok = wait_consumed(cable, "out-ro-2", 1500)
    results["normal_reopen"] = {
        "lost_request": {
            "terminal_state": lost["terminal_state"],
            "consumed": lost["total_samples_consumed"],
            "discarded": lost["total_samples_discarded"],
            "played_ms": lost["played_ms"],
        },
        "lost_data_stays_lost": (lost["total_samples_consumed"]
                                 + lost["total_samples_discarded"]
                                 == lost["total_samples_pushed"]),
        "continued_work": ok,
        "metrics_before": {"callbacks": before["callbacks"],
                           "underruns": before["underruns"]},
        "metrics_after": {"callbacks": cable.snapshot(limit=1)["callbacks"],
                          "underruns": cable.snapshot(limit=1)["underruns"]},
        "status": "PASS" if ok else "FAIL",
    }

    # 2. temporary unavailability: hold the cable endpoint exclusively
    bridge.stop()
    mark("stop_before_unavailable")
    exclusive = None
    unavailable = False
    try:
        exclusive = sd.OutputStream(
            device=cable_idx, samplerate=48000, channels=1, dtype="float32",
            blocksize=1024, extra_settings=sd.WasapiSettings(exclusive=True))
        exclusive.start()
        unavailable = True
        mark("exclusive_lock_acquired")
    except Exception as exc:  # noqa: BLE001
        mark("exclusive_lock_failed", error=f"{type(exc).__name__}: {exc}")
    t_unavailable = now()
    start_ok, start_err = True, None
    try:
        bridge.start()
    except Exception as exc:  # noqa: BLE001
        start_ok = False
        start_err = f"{type(exc).__name__}: {exc}"
    mark("start_while_unavailable", ok=start_ok, error=start_err)
    time.sleep(0.5)
    if exclusive is not None:
        try:
            exclusive.stop()
            exclusive.close()
        except Exception:
            pass
    t_available = now()
    recovered = False
    recover_err = None
    try:
        if start_ok:
            bridge.stop()
        bridge.start()
        recovered = True
    except Exception as exc:  # noqa: BLE001
        recover_err = f"{type(exc).__name__}: {exc}"
    mark("start_after_release", ok=recovered, error=recover_err)
    ok3 = False
    if recovered:
        bridge.push_pcm(pattern(0.14, 1500), bridge.sr, request_id="out-ro-3")
        ok3 = wait_consumed(cable, "out-ro-3", 1500)
    results["temporary_unavailability"] = {
        "exclusive_lock_possible": unavailable,
        "start_failed_while_unavailable": (not start_ok),
        "start_error": start_err,
        "unavailable_seconds": round(t_available - t_unavailable, 3),
        "recovered": recovered,
        "recover_error": recover_err,
        "continued_work": ok3,
        "queue_leftovers": cable.snapshot(limit=1)["pending_samples"],
        "status": ("PASS" if unavailable and not start_ok and recovered and ok3
                   else "PARTIAL" if recovered else "FAIL"),
    }

    # 3. ensure_alive: reopen a dead output stream
    try:
        bridge._out.stop()
        bridge._out.close()
    except Exception:
        pass
    msg = bridge.ensure_alive()
    mark("ensure_alive_out", message=msg)
    bridge.push_pcm(pattern(0.16, 1500), bridge.sr, request_id="out-ro-4")
    ok4 = wait_consumed(cable, "out-ro-4", 1500)
    results["ensure_alive_output"] = {
        "message": msg, "reopened": bool(msg), "continued_work": ok4,
        "status": "PASS" if ok4 else "FAIL",
    }

    # 4. ensure_alive: reopen a dead monitor stream (retry is throttled to 3 s)
    try:
        bridge._mon.stop()
        bridge._mon.close()
    except Exception:
        pass
    bridge._mon = None
    t0 = now()
    msg2 = ""
    while now() - t0 < 6.0:
        msg2 = bridge.ensure_alive()
        if bridge._mon is not None:
            break
        time.sleep(0.25)
    mark("ensure_alive_monitor", message=msg2)
    bridge.push_incoming_pcm(pattern(0.18, 2000), bridge.sr,
                             request_id="in-ro-5")
    ok5 = wait_consumed(monitor, "in-ro-5", 1024)
    results["ensure_alive_monitor"] = {
        "message": msg2,
        "monitor_reopened": bridge._mon is not None,
        "waited_seconds": round(now() - t0, 3),
        "continued_work": ok5,
        "monitor_error": bridge.monitor_error,
        "status": "PASS" if bridge._mon is not None and ok5 else "FAIL",
    }

    bridge.stop()
    payload = {"protocol": PROTOCOL, "events": events, "scenarios": results}
    path = write_result(Path(args.outdir), "reopen", payload)
    print(json.dumps({"written": str(path), "scenarios": {
        k: v.get("status") for k, v in results.items()}}, indent=2))


# --------------------------------------------------------------------------- #
# instrumentation overhead (diagnostic control: collection off is never a
# production configuration)
# --------------------------------------------------------------------------- #
class NoopLedger:
    def __getattr__(self, name):
        return lambda *a, **k: None


class NoopMetrics:
    def ledger(self, name, sample_rate=None):
        return NoopLedger()

    def __getattr__(self, name):
        return lambda *a, **k: None


def cmd_overhead(args):
    routes = route_devices()
    bridge = mic_bridge.MicBridge(routes["mic_in"], routes["cable_in_out"],
                                  monitor_device=None)
    bridge.ducked = True
    registry = TapRegistry()
    install_taps(registry)
    bridge.start()
    tap = next(t for t in registry.taps if t.label.endswith("_out_callback"))
    stop = threading.Event()
    feeder = threading.Thread(
        target=_feed, daemon=True,
        args=(stop, lambda pcm, rid: bridge.push_pcm(pcm, bridge.sr, request_id=rid),
              0.05, 0.1, bridge.sr, "ov-head"))
    feeder.start()
    real_metrics = bridge.metrics
    rounds = []
    try:
        for i in range(4):
            mode_on = i % 2 == 0
            bridge.metrics = real_metrics if mode_on else NoopMetrics()
            start = len(tap.records)
            time.sleep(4.0)
            window = tap.records[start:]
            execs = [(r[1] - r[0]) * 1000.0 for r in window]
            rounds.append({
                "round": i, "collection": "on" if mode_on else "off",
                "records": len(window),
                "exec_summary": stats(execs),
            })
            print(f"overhead round {i} collection={'on' if mode_on else 'off'} "
                  f"p50={rounds[-1]['exec_summary'].get('p50')} ms", file=sys.stderr)
    finally:
        bridge.metrics = real_metrics
        stop.set()
        feeder.join(timeout=2)
        bridge.stop()
        uninstall_taps()

    on = [r["exec_summary"] for r in rounds if r["collection"] == "on"]
    off = [r["exec_summary"] for r in rounds if r["collection"] == "off"]

    def agg(items, key):
        vals = [it.get(key) for it in items if it.get(key) is not None]
        return round(statistics.fmean(vals), 4) if vals else None

    comparison = {
        "collection_on_exec_ms": {k: agg(on, k) for k in ("p50", "p90", "p95", "p99", "max")},
        "collection_off_exec_ms": {k: agg(off, k) for k in ("p50", "p90", "p95", "p99", "max")},
    }
    comparison["delta_p50_ms"] = (
        round(comparison["collection_on_exec_ms"]["p50"]
              - comparison["collection_off_exec_ms"]["p50"], 4)
        if comparison["collection_on_exec_ms"]["p50"] is not None else None)
    comparison["delta_p99_ms"] = (
        round(comparison["collection_on_exec_ms"]["p99"]
              - comparison["collection_off_exec_ms"]["p99"], 4)
        if comparison["collection_on_exec_ms"]["p99"] is not None else None)
    comparison["note"] = ("collection off is a diagnostic control only; production "
                          "always collects. PortAudio scheduling noise dominates "
                          "sub-0.1 ms differences.")
    payload = {"protocol": PROTOCOL, "rounds": rounds, "comparison": comparison}
    path = write_result(Path(args.outdir), "overhead", payload)
    print(json.dumps({"written": str(path), "comparison": comparison}, indent=2))


# --------------------------------------------------------------------------- #
# 30-minute soak
# --------------------------------------------------------------------------- #
def process_rss_mb() -> float | None:
    try:
        from ctypes import wintypes

        class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD),
                        ("PageFaultCount", wintypes.DWORD),
                        ("PeakWorkingSetSize", ctypes.c_size_t),
                        ("WorkingSetSize", ctypes.c_size_t),
                        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                        ("PagefileUsage", ctypes.c_size_t),
                        ("PeakPagefileUsage", ctypes.c_size_t)]
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        fn = k32.K32GetProcessMemoryInfo
        fn.argtypes = [wintypes.HANDLE,
                       ctypes.POINTER(PROCESS_MEMORY_COUNTERS),
                       wintypes.DWORD]
        fn.restype = wintypes.BOOL
        counters = PROCESS_MEMORY_COUNTERS()
        counters.cb = ctypes.sizeof(PROCESS_MEMORY_COUNTERS)
        if fn(k32.GetCurrentProcess(), ctypes.byref(counters), counters.cb):
            return round(counters.WorkingSetSize / (1024 * 1024), 1)
    except Exception:
        pass
    return None


def _ledger_minute(ledger):
    snap = ledger.snapshot(limit=1)
    return {k: snap[k] for k in ("callbacks", "frames_needed", "frames_filled",
                                "insufficient_callbacks", "idle_callbacks",
                                "underruns", "starved_frames", "starved_ms",
                                "max_consecutive_underruns",
                                "unattributed_samples", "metadata_mismatches",
                                "pending_samples")}


def cmd_soak(args):
    routes = route_devices()
    bridge = mic_bridge.MicBridge(routes["mic_in"], routes["cable_in_out"],
                                  monitor_device=routes["headphones_out"])
    bridge.ducked = True
    registry = TapRegistry()
    install_taps(registry)
    bridge.start()
    taps = {t.label: t for t in registry.taps}
    cable = bridge.metrics.ledger("cable_out")
    monitor = bridge.metrics.ledger("monitor_out")
    sr = bridge.sr
    rng = np.random.default_rng(20261209)
    minutes = []
    start = now()
    end = start + args.minutes * 60.0
    next_minute = start + 60.0
    i = 0
    pushes = Counter()
    try:
        while now() < end:
            if now() >= next_minute:
                minute = {
                    "minute": len(minutes) + 1,
                    "elapsed_s": round(now() - start, 1),
                    "rss_mb": process_rss_mb(),
                    "cable": _ledger_minute(cable),
                    "monitor": _ledger_minute(monitor),
                    "records": len(cable._records) + len(monitor._records),
                    "requests_pushed": dict(pushes),
                    "callback_exec_ms": {
                        label: summarize_tap(tap)["exec_ms"]
                        for label, tap in taps.items()
                        if tap.records and label.endswith(("_out_callback", "_mon_callback"))},
                }
                minutes.append(minute)
                next_minute += 60.0
                print(f"soak minute {minute['minute']}: rss={minute['rss_mb']} MB "
                      f"underruns={cable.underruns + monitor.underruns}",
                      file=sys.stderr)
            direction = "out" if i % 2 == 0 else "in"
            rid = f"{direction}-soak-{i}"
            if rng.random() < 0.25:
                seconds = float(rng.uniform(0.1, 0.4))
            else:
                seconds = float(rng.uniform(2.0, 5.0))
            freq = 220.0 + (i % 20) * 37.0
            pcm = tone(seconds, sr, freq=freq, amp=0.02)
            if direction == "out":
                bridge.push_pcm(pcm, sr, request_id=rid)
            else:
                bridge.push_incoming_pcm(pcm, sr, request_id=rid)
            pushes[direction] += 1
            bridge.metrics.finish(rid)
            pending = max(bridge.metrics.ledger("cable_out").snapshot(limit=1)["pending_samples"],
                          bridge.metrics.ledger("monitor_out").snapshot(limit=1)["pending_samples"])
            if pending > 5 * sr:
                time.sleep(1.0)     # let the backlog drain
            elif rng.random() < 0.2:
                time.sleep(float(rng.uniform(0.5, 2.0)))
            else:
                # ~0.9x real time for BOTH directions combined (monitor gets both)
                time.sleep(max(0.02, seconds * 1.8))
            i += 1
    finally:
        time.sleep(1.0)
        final_cable = _ledger_minute(cable)
        final_monitor = _ledger_minute(monitor)
        bridge.stop()
        uninstall_taps()

    def records_of(ledger):
        return ledger.snapshot(limit=100000)["requests"]

    all_records = records_of(cable) + records_of(monitor)
    invariants = {
        "records": len(all_records),
        "balance_all_ok": all(balance_ok(r) for r in all_records),
        "last_played_offset_equals_consumed": all(
            r["last_played_offset"] == r["total_samples_consumed"] for r in all_records),
        "played_ms_rate_consistent": all(
            abs(r["played_ms"] - (r["total_samples_consumed"] * 1000.0 / r["sample_rate"]))
            < 0.01 for r in all_records if r["sample_rate"]),
        "unattributed_samples": final_cable["unattributed_samples"] + final_monitor["unattributed_samples"],
        "metadata_mismatches": final_cable["metadata_mismatches"] + final_monitor["metadata_mismatches"],
        "unattributed_after_stop_race": (
            cable.unattributed_samples + monitor.unattributed_samples
            - final_cable["unattributed_samples"] - final_monitor["unattributed_samples"]),
        "note_stop_race": ("MicBridge.stop() cancels metadata before stopping the "
                           "stream; an in-flight callback can take samples with no "
                           "pending metadata -> counted as unattributed, played_ms "
                           "not incremented. Teardown edge, not a played-offset error."),
        "incoming_never_on_cable": sum(
            1 for r in records_of(cable) if r["request_id"].startswith("in-")),
        "duplicate_ids_within_cable": len(records_of(cable)) - len(
            {r["request_id"] for r in records_of(cable)}),
        "duplicate_ids_within_monitor": len(records_of(monitor)) - len(
            {r["request_id"] for r in records_of(monitor)}),
    }
    payload = {
        "protocol": PROTOCOL,
        "duration_minutes_requested": args.minutes,
        "duration_seconds_actual": round(now() - start, 1),
        "sample_rate": sr,
        "devices": {"cable": routes["cable_in_out"],
                    "monitor": routes["headphones_out"],
                    "mic": routes["mic_in"]},
        "per_minute": minutes,
        "final": {"cable": final_cable, "monitor": final_monitor,
                  "rss_mb": process_rss_mb()},
        "invariants": invariants,
        "status": ("PASS" if invariants["balance_all_ok"]
                   and invariants["metadata_mismatches"] == 0
                   and invariants["unattributed_samples"] == 0 else "FAIL"),
    }
    path = write_result(Path(args.outdir), "soak", payload)
    print(json.dumps({"written": str(path), "status": payload["status"],
                      "invariants": invariants}, indent=2))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scenario", choices=[
        "env", "cadence", "offsets", "underrun", "t67", "lifecycle", "reopen",
        "overhead", "soak"])
    parser.add_argument("--outdir", default=str(DEFAULT_OUTDIR))
    parser.add_argument("--seconds", type=float, default=8.0)
    parser.add_argument("--runs", type=int, default=10)
    parser.add_argument("--minutes", type=float, default=30.0)
    parser.add_argument("--mode", default="cable", choices=["cable", "monitor", "both"])
    args = parser.parse_args(argv)
    Path(args.outdir).mkdir(parents=True, exist_ok=True)
    commands = {
        "env": cmd_env, "cadence": cmd_cadence, "offsets": cmd_offsets,
        "underrun": cmd_underrun, "t67": cmd_t67, "lifecycle": cmd_lifecycle,
        "reopen": cmd_reopen, "overhead": cmd_overhead, "soak": cmd_soak,
    }
    if args.scenario not in commands:
        raise SystemExit(f"scenario {args.scenario} not implemented yet")
    commands[args.scenario](args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
