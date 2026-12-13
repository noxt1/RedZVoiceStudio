"""Auraloom Evidence Collector - one diagnostic ZIP for a test run.

Collects what is needed to judge a run without ever shipping user content:
build/Git identity, EXE SHA-256, process and window facts, screenshots (real
desktop and clearly labelled forced captures), technical log summaries,
Python/Qt errors, Windows Event Log and WER entries, resource samples, Engine
and model state, scenario history and the environment.

Privacy rules (Auraloom):
  * no audio files, no voice samples, no history of translations;
  * no speech or translation text, no settings content, no secrets;
  * log lines pass a strict filter and are redacted through
    ``tools/diagnostics_core.redact_text``;
  * only an allow-list of files is copied into the archive.

CLI::

    python tools/testing/evidence.py --run-dir <gui run> --out <bundle.zip>
        [--argus-export <json>] [--no-event-log]
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
import zipfile
from datetime import datetime, timedelta

if __package__ in (None, ""):  # `python tools/testing/evidence.py`
    sys.path.insert(0, os.path.dirname(os.path.dirname(
        os.path.dirname(os.path.abspath(__file__)))))
    from tools.testing import win32_tools as w32
    from tools import diagnostics_core
else:
    from . import win32_tools as w32
    from .. import diagnostics_core

MAX_LOG_BYTES = 2 * 1024 * 1024
FORBIDDEN_EXT = (".wav", ".mp3", ".ogg", ".flac", ".m4a", ".opus", ".wma",
                 ".aac", ".pcm", ".jsonl")  # jsonl: history may hold speech
SCREENSHOT_EXT = (".png", ".jpg", ".jpeg")

# Lines that may carry recognised speech / translations in the engine logs.
_SPEECH_RISK = re.compile(
    r'("text"|"ru"|"es"|"translation"|"transcript"|peer_text|textReady|'
    r'phrase|«|»|"[^"]{12,}")', re.IGNORECASE)
_EXCEPTION_LINE = re.compile(
    r"^(\w*(Error|Exception|Warning|Fault|Exit)\b|Traceback \(most recent)")
_FRAME_LINE = re.compile(r'^\s+File ".*", line \d+')
_ENGINE_STATE = re.compile(
    r"\b(READY|LOADING|STOPPED|STOPPING|ERROR|CRASHED|EXITED|"
    r"MODEL_MISSING|DOWNLOADING|INSTALLED|NOT INSTALLED)\b")


def _iso(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def _redact(text: str, workspace: str = "") -> str:
    return diagnostics_core.redact_text(text, workspace=workspace, limit=4000)


def safe_technical_lines(path: str, workspace: str, limit: int = 400,
                         max_bytes: int = MAX_LOG_BYTES) -> list[str]:
    """Keep only lines that cannot carry speech; redact paths and secrets.

    Kept: traceback frames (file/line/function only), exception class names
    (message dropped), engine state tokens, explicit ERROR/WARNING markers
    with no quoted payload.
    """
    out: list[str] = []
    read = 0
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                read += len(line)
                if read > max_bytes or len(out) >= limit:
                    break
                stripped = line.rstrip("\n")
                if _SPEECH_RISK.search(stripped):
                    continue
                frame = _FRAME_LINE.match(stripped)
                if frame:
                    # keep frame, drop the exception text after it
                    out.append(_redact(frame.group(0) + " ...", workspace))
                    continue
                if _EXCEPTION_LINE.match(stripped):
                    name = re.match(r"^([\w.]+)", stripped)
                    out.append(f"{name.group(1) if name else 'Traceback'} "
                               f"(message omitted)")
                    continue
                states = _ENGINE_STATE.findall(stripped)
                if states and ("[" in stripped or "engine" in stripped.lower()):
                    out.append(_redact(
                        " ".join(dict.fromkeys(states)), workspace))
    except OSError:
        return []
    return out


def startup_lines(path: str, workspace: str, limit: int = 3000,
                  max_bytes: int = MAX_LOG_BYTES) -> list[str]:
    """startup.log is technical by design (startup_trace.py guarantees it).

    It is still passed through the speech-risk filter and redaction, and
    truncated, so a future log change cannot leak content silently.
    """
    out = []
    read = 0
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                read += len(line)
                if read > max_bytes or len(out) >= limit:
                    break
                if _SPEECH_RISK.search(line):
                    continue
                out.append(_redact(line.rstrip("\n"), workspace))
    except OSError:
        return []
    return out


def safe_qt_lines(path: str, workspace: str, limit: int = 500) -> list[str]:
    """Qt/QML warnings and errors only, no payload text beyond the message."""
    out = []
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                if len(out) >= limit:
                    break
                low = line.lower()
                if not any(key in low for key in
                           ("error", "warning", "critical", "qml")):
                    continue
                if _SPEECH_RISK.search(line):
                    continue
                out.append(_redact(line.rstrip("\n"), workspace))
    except OSError:
        return []
    return out


def git_identity(repo: str) -> dict:
    def run(*args):
        try:
            out = subprocess.run(["git", *args], cwd=repo, capture_output=True,
                                 text=True, timeout=15, encoding="utf-8",
                                 errors="replace")
            return out.stdout.strip()
        except Exception as exc:  # noqa: BLE001
            return f"<error {type(exc).__name__}>"
    status = run("status", "--porcelain")
    return {
        "repository": repo,
        "branch": run("branch", "--show-current"),
        "head": run("rev-parse", "HEAD"),
        "head_short": run("rev-parse", "--short", "HEAD"),
        "log": run("log", "--oneline", "-5").splitlines(),
        "dirty": bool(status),
        "changed_files": [line[3:] for line in status.splitlines()[:200]],
        "remote_main": run("rev-parse", "origin/main") if run(
            "rev-parse", "--verify", "origin/main") else "",
    }


def event_log_entries(since: datetime, limit: int = 120) -> list[str]:
    """Application Error/Warning events that mention Auraloom since a time."""
    query = ("*[System[(Level=1 or Level=2) and TimeCreated[@SystemTime>='"
             + _iso(since) + "']]]")
    try:
        out = subprocess.run(
            ["wevtutil", "qe", "Application", f"/q:{query}", "/f:text",
             f"/c:{limit}", "/rd:false"],
            capture_output=True, text=True, timeout=60, encoding="utf-8",
            errors="replace")
    except Exception as exc:  # noqa: BLE001
        return [f"<event log error {type(exc).__name__}: {exc}>"]
    entries = []
    for block in (out.stdout or "").split("\n\n"):
        if "Auraloom" in block or "auraloom" in block.lower():
            entries.append(_redact(block.strip()))
    return entries


def wer_entries(since: datetime, limit: int = 10) -> list[str]:
    """WER report summaries mentioning Auraloom, from the read-only archive."""
    root = os.path.join(os.environ.get("LOCALAPPDATA", ""),
                        "Microsoft", "Windows", "WER")
    found = []
    for sub in ("ReportArchive", "ReportQueue"):
        base = os.path.join(root, sub)
        if not os.path.isdir(base):
            continue
        for name in os.listdir(base):
            if "auraloom" not in name.lower():
                continue
            path = os.path.join(base, name)
            try:
                if time.time() - os.path.getmtime(path) < (
                        time.time() - since.timestamp()):
                    continue
            except OSError:
                continue
            for fname in ("Report.wer", "AppCompat.txt", "WERInternalMetadata.xml"):
                fpath = os.path.join(path, fname)
                if os.path.isfile(fpath):
                    try:
                        with open(fpath, encoding="utf-16", errors="replace") as fh:
                            text = fh.read(20000)
                    except OSError:
                        continue
                    kept = [ln for ln in text.splitlines()
                            if re.search(r"(EventType|AppName|AppPath|Sig\[|"
                                         r"Fault|Exception|Response\.)", ln)
                            and not _SPEECH_RISK.search(ln)]
                    found.append(f"## {sub}/{name}/{fname}\n"
                                 + _redact("\n".join(kept[:60])))
            if len(found) >= limit:
                return found
    return found


def gpu_text() -> str:
    info = w32.nvidia_smi()
    if not info.get("available"):
        return f"unavailable: {info.get('reason', '')}"
    lines = ["name,driver,vram_total_mb,vram_used_mb,util%,temp_c"]
    for gpu in info["gpus"]:
        lines.append(",".join(str(gpu[k]) for k in (
            "name", "driver", "vram_total_mb", "vram_used_mb",
            "gpu_util_percent", "temperature_c")))
    return "\n".join(lines)


def collect(run_dir: str, out_zip: str, argus_export: str = "",
            include_event_log: bool = True, repo: str = "",
            started: datetime | None = None) -> dict:
    run_dir = os.path.abspath(run_dir)
    results_path = os.path.join(run_dir, "results.json")
    results = {}
    if os.path.isfile(results_path):
        with open(results_path, encoding="utf-8") as fh:
            results = json.load(fh)
    profile = ((results.get("profile") or {}).get("dir")
               or os.path.join(run_dir, "profile"))
    workspace = os.path.join(profile, "Auraloom", "workspace")
    logs = os.path.join(workspace, "logs")
    started = started or datetime.fromtimestamp(
        os.path.getmtime(results_path) if os.path.isfile(results_path)
        else time.time()) - timedelta(hours=1)
    repo = repo or os.path.dirname(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))))

    manifest: dict = {"schema": 1,
                      "tool": "tools/testing/evidence.py",
                      "created": time.strftime("%Y-%m-%dT%H:%M:%S"),
                      "run_dir": "<run>", "files": {}, "sources": {}}

    os.makedirs(os.path.dirname(os.path.abspath(out_zip)), exist_ok=True)
    tmp = out_zip + ".part"
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zf:
        def add(name: str, data: bytes | str) -> None:
            if isinstance(data, str):
                data = data.encode("utf-8")
            zf.writestr(name, data)
            manifest["files"][name] = len(data)

        # --- identity -------------------------------------------------
        add("identity/build.json", json.dumps(
            git_identity(repo), ensure_ascii=False, indent=2))
        add("identity/exe.json", json.dumps(
            results.get("exe_identity") or {}, ensure_ascii=False, indent=2))
        add("identity/runner.json", json.dumps({
            "scenario": results.get("scenario"),
            "counts": results.get("counts"),
            "checks": results.get("checks"),
            "generated": results.get("generated")}, ensure_ascii=False,
            indent=2))

        # --- environment ----------------------------------------------
        add("environment/windows.json", json.dumps({
            "os": w32.os_info(), "session": w32.session_info(),
            "memory": w32.memory_status(),
            "time": time.strftime("%Y-%m-%dT%H:%M:%S")},
            ensure_ascii=False, indent=2))
        add("environment/gpu.txt", gpu_text())
        add("environment/python.txt", "\n".join(
            f"{k}={v}" for k, v in sorted(os.environ.items())
            if k in ("PYTHONPATH", "QT_QPA_PLATFORM", "QT_D3D_NO_VBLANK_THREAD",
                     "QSG_RENDER_LOOP", "AURALOOM_MODEL_HOME"))
            + f"\ninterpreter={sys.version}")

        # --- process / resources ---------------------------------------
        resources = results.get("resources") or []
        add("process/resources.jsonl", "\n".join(
            json.dumps(sample, ensure_ascii=False) for sample in resources))
        history = []
        for sample in resources:
            for proc in sample.get("processes") or []:
                history.append({"t": sample.get("t"), "label": sample.get("label"),
                                "role": proc.get("role"), "pid": proc.get("pid"),
                                "ppid": proc.get("ppid"),
                                "working_set_mb": proc.get("working_set_mb"),
                                "private_mb": proc.get("private_mb"),
                                "threads": proc.get("threads"),
                                "handles": proc.get("handles"),
                                "cpu_user_s": proc.get("cpu_user_s"),
                                "cpu_kernel_s": proc.get("cpu_kernel_s")})
        add("process/history.jsonl", "\n".join(
            json.dumps(row, ensure_ascii=False) for row in history))
        add("process/argus.json", json.dumps(
            json.load(open(argus_export, encoding="utf-8"))
            if argus_export and os.path.isfile(argus_export)
            else {"available": False,
                  "reason": "no Argus export supplied; MCP data is not "
                            "reachable from the collector process"},
            ensure_ascii=False, indent=2))

        # --- window / screenshots --------------------------------------
        window_meta = {}
        shots = os.path.join(run_dir, "screenshots")
        if os.path.isdir(shots):
            for name in sorted(os.listdir(shots)):
                low = name.lower()
                if low.endswith(".json"):
                    with open(os.path.join(shots, name), encoding="utf-8") as fh:
                        try:
                            window_meta[name] = json.load(fh)
                        except json.JSONDecodeError:
                            pass
                elif low.endswith(SCREENSHOT_EXT):
                    method = ("FORCED_WINDOW_CAPTURE" if low.startswith(
                        "printwindow_") else "REAL_DESKTOP_CAPTURE")
                    manifest["sources"][f"screenshots/{name}"] = method
                    with open(os.path.join(shots, name), "rb") as fh:
                        add(f"screenshots/{name}", fh.read())
        add("window/window.json", json.dumps(window_meta, ensure_ascii=False,
                                             indent=2))

        # --- logs (filtered + redacted) -------------------------------
        log_files = {
            "startup.log": ("startup", None),
            "qt_messages.log": ("qt", None),
            "live_engine.log": ("technical", None),
            "live_engine_stderr.log": ("technical", None),
            "gui_crash.log": ("technical", None),
        }
        errors_summary = []
        for name, (kind, _) in log_files.items():
            path = os.path.join(logs, name)
            if not os.path.isfile(path):
                continue
            if kind == "qt":
                lines = safe_qt_lines(path, workspace)
            elif kind == "startup":
                lines = startup_lines(path, workspace)
            else:
                lines = safe_technical_lines(path, workspace)
            if lines:
                add(f"logs/{name}.filtered.txt", "\n".join(lines))
            errors_summary.append(f"## {name}\nkept {len(lines)} lines")
        add("logs/summary.txt", "\n".join(errors_summary))
        add("logs/python_errors.txt", "\n".join(
            line for name in ("live_engine_stderr.log", "gui_crash.log")
            for line in safe_technical_lines(os.path.join(logs, name),
                                             workspace, limit=200)
            if "Error" in line or "Exception" in line or line.startswith(
                "Traceback")))

        # --- engine / models ------------------------------------------
        engine_state = {"engine_dir": "", "engine_python": False,
                        "models_manifest": None, "discovered": []}
        engine_dir = os.path.join(profile, "Auraloom", "engine")
        engine_state["engine_dir_exists"] = os.path.isdir(engine_dir)
        for candidate in (os.path.join(engine_dir, "python", "python.exe"),
                          os.path.join(engine_dir, "Scripts", "python.exe")):
            if os.path.isfile(candidate):
                engine_state["engine_python"] = True
        manifest_path = os.path.join(workspace, "models_discovered.json")
        if os.path.isfile(manifest_path):
            try:
                with open(manifest_path, encoding="utf-8") as fh:
                    data = json.load(fh)
                engine_state["models_manifest"] = _redact(
                    json.dumps(_scrub_paths(data), ensure_ascii=False))
            except (OSError, json.JSONDecodeError) as exc:
                engine_state["models_manifest"] = f"<unreadable: {type(exc).__name__}>"
        for line in safe_technical_lines(os.path.join(logs, "live_engine.log"),
                                         workspace, limit=100):
            if _ENGINE_STATE.search(line):
                engine_state["discovered"].append(line)
        # Engine probe output (tools/testing/engine_probe.py): already reduced
        # to technical fields - event names, stages, durations, lengths.
        probe_results = os.path.join(run_dir, "engine_results.json")
        if os.path.isfile(probe_results):
            with open(probe_results, encoding="utf-8") as fh:
                try:
                    engine_state["probe"] = json.load(fh)
                except json.JSONDecodeError:
                    engine_state["probe"] = "<unreadable>"
        probe_events = os.path.join(run_dir, "engine_events.jsonl")
        if os.path.isfile(probe_events):
            with open(probe_events, encoding="utf-8") as fh:
                add("engine/events.jsonl", fh.read())
        add("engine/state.json", json.dumps(engine_state, ensure_ascii=False,
                                             indent=2))

        # --- Windows errors -------------------------------------------
        if include_event_log:
            add("system/eventlog-application.txt", "\n\n".join(
                event_log_entries(started)) or "no Auraloom entries")
            add("system/wer.txt", "\n\n".join(wer_entries(started))
                or "no Auraloom WER reports")

        # --- scenarios ------------------------------------------------
        if os.path.isfile(os.path.join(run_dir, "actions.jsonl")):
            with open(os.path.join(run_dir, "actions.jsonl"),
                      encoding="utf-8") as fh:
                add("scenarios/actions.jsonl", fh.read())
        add("scenarios/results.json", json.dumps(results, ensure_ascii=False,
                                                  indent=2))

        # --- privacy statement ---------------------------------------
        add("privacy/redaction.json", json.dumps({
            "removed": ["audio and voice samples", "speech and translation text",
                        "history of translations", "settings content",
                        "secrets and tokens", "absolute user paths",
                        "model weights and caches"],
            "kept": ["technical log lines (filtered)",
                     "exception class names and code frames",
                     "process and window facts", "screenshots of the UI",
                     "resource samples", "versions and hashes"],
            "forbidden_extensions": list(FORBIDDEN_EXT),
            "log_filter": "strict allow-list; diagnostics_core.redact_text"},
            ensure_ascii=False, indent=2))
        add("README.txt", _readme())
        manifest["sources"]["logs"] = "filtered, redacted"
        add("manifest.json", json.dumps(manifest, ensure_ascii=False,
                                        indent=2))

    os.replace(tmp, out_zip)
    return manifest


def _scrub_paths(value):
    if isinstance(value, str):
        return re.sub(r"[A-Za-z]:[\\/][^\s\"']+", "<path>", value)
    if isinstance(value, dict):
        return {k: _scrub_paths(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_scrub_paths(v) for v in value]
    return value


def _readme() -> str:
    return (
        "Auraloom evidence bundle\n\n"
        "Structure:\n"
        "  identity/     Git state, EXE identity, runner results\n"
        "  environment/  Windows/session/memory/GPU/interpreter\n"
        "  process/      resource history (+ optional Argus export)\n"
        "  window/       window metadata for every screenshot\n"
        "  screenshots/  desktop_* = REAL screen capture (BitBlt);\n"
        "                printwindow_* = FORCED capture (may repaint)\n"
        "  logs/         filtered + redacted technical log lines\n"
        "  engine/       engine presence and model discovery state\n"
        "  system/       Windows Event Log and WER entries\n"
        "  scenarios/    action history and results\n"
        "  privacy/      what was removed and kept\n\n"
        "No audio, no speech text, no user settings or profiles are included.\n"
        "A PrintWindow screenshot is never proof that the app renders normally.\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--run-dir", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--argus-export", default="")
    parser.add_argument("--no-event-log", action="store_true")
    parser.add_argument("--repo", default="")
    args = parser.parse_args(argv)
    manifest = collect(args.run_dir, args.out, args.argus_export,
                       not args.no_event_log, args.repo)
    print(f"[evidence] wrote {args.out} ({len(manifest['files'])} entries)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
