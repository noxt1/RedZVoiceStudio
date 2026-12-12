#!/usr/bin/env python3
"""Auraloom UI quality gate - run before committing QML/UI changes.

Steps (nothing is claimed as PASS unless it actually ran):
  1. qmllint (pyside6-qmllint) over the QML files with the project import path.
  2. The vendored Qt QML linter (qt-qml-review references/lint-scripts).
  3. Offscreen QML load of main.qml (app/qtapp/diag_qml.py).
  4. Optional full offscreen render of all sections/modes/resolutions
     (tests/qml_motion_shots.py) with --full.

Usage (from the repository root, or anywhere inside the worktree):
    python .opencode/scripts/ui_quality_gate.py
    python .opencode/scripts/ui_quality_gate.py --files 01-.../pages/HomePage.qml
    python .opencode/scripts/ui_quality_gate.py --full
    python .opencode/scripts/ui_quality_gate.py --json

Exit code 0 only when no step failed. Skipped steps are reported as SKIP and
never as PASS.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

# qmllint diagnostic header: "Warning: <file>:<line>:<col>: <message> [<cat>]"
# (also "Error: ..."). Source excerpts printed under a diagnostic can contain
# the words "Error:"/"Warning:" in the code itself and must not be counted.
_DIAGNOSTIC = re.compile(r"^(Warning|Error): .+?:\d+:\d+: ")

HERE = Path(__file__).resolve().parent
WORKTREE = HERE.parent.parent


def find_project_root() -> Path | None:
    for entry in sorted(WORKTREE.iterdir()):
        if entry.is_dir() and (entry / "app" / "qtapp" / "qml" / "main.qml").exists():
            return entry
    if (WORKTREE / "app" / "qtapp" / "qml" / "main.qml").exists():
        return WORKTREE
    return None


def find_qmllint() -> str | None:
    env = os.environ.get("AURALOOM_QMLLINT")
    if env and Path(env).exists():
        return env
    exe = "pyside6-qmllint.exe" if os.name == "nt" else "pyside6-qmllint"
    found = shutil.which("pyside6-qmllint")
    if found:
        return found
    candidates: list[Path] = []
    appdata = os.environ.get("APPDATA")
    if appdata:
        py_dir = Path(appdata) / "Python"
        if py_dir.is_dir():
            candidates += [d / "Scripts" / exe for d in py_dir.iterdir() if d.is_dir()]
    local = os.environ.get("LOCALAPPDATA")
    if local:
        programs = Path(local) / "Programs" / "Python"
        if programs.is_dir():
            candidates += [d / "Scripts" / exe for d in programs.iterdir() if d.is_dir()]
    for c in candidates:
        if c.exists():
            return str(c)
    return None


def run(cmd: list[str], cwd: Path, timeout: int) -> tuple[int, str]:
    try:
        res = subprocess.run(
            cmd,
            cwd=str(cwd),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
        return res.returncode, (res.stdout or "") + (res.stderr or "")
    except subprocess.TimeoutExpired:
        return 124, f"TIMEOUT after {timeout}s: {' '.join(cmd)}"
    except OSError as exc:
        return 127, f"could not run {cmd[0]}: {exc}"


def clean(line: str) -> str:
    out = []
    i = 0
    while i < len(line):
        if line[i] == "\x1b":
            j = line.find("m", i)
            if j != -1:
                i = j + 1
                continue
        out.append(line[i])
        i += 1
    return "".join(out)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--files", nargs="*", default=None, help="QML files to check (default: every QML file)")
    parser.add_argument("--full", action="store_true", help="also run the offscreen motion render (slow)")
    parser.add_argument("--skip-load", action="store_true", help="skip the offscreen main.qml load")
    parser.add_argument("--allow-lint", action="store_true", help="downgrade linter findings to warnings")
    parser.add_argument("--json", action="store_true", help="machine-readable summary")
    parser.add_argument("--timeout", type=int, default=900, help="seconds for --full (default 900)")
    args = parser.parse_args(argv)

    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

    project = find_project_root()
    if project is None:
        print("FAIL: could not locate 01-*/app/qtapp/qml/main.qml", file=sys.stderr)
        return 1
    qml_root = project / "app" / "qtapp" / "qml"

    if args.files:
        files = []
        for raw in args.files:
            p = Path(raw)
            if not p.is_absolute():
                p = (Path.cwd() / p) if (Path.cwd() / p).exists() else (WORKTREE / p)
            if not p.exists():
                print(f"FAIL: file not found: {raw}", file=sys.stderr)
                return 1
            if p.suffix.lower() != ".qml":
                print(f"FAIL: not a .qml file: {raw}", file=sys.stderr)
                return 1
            files.append(p.resolve())
    else:
        files = sorted(qml_root.rglob("*.qml"))

    results: list[dict] = []

    def record(step: str, status: str, detail: str) -> None:
        results.append({"step": step, "status": status, "detail": detail})
        if not args.json:
            print(f"[{status:4}] {step}: {detail}")

    # ---- 1. qmllint -------------------------------------------------------
    qmllint = find_qmllint()
    if not qmllint:
        record("qmllint", "SKIP", "pyside6-qmllint not found (set AURALOOM_QMLLINT)")
    else:
        errors: list[str] = []
        warnings = 0
        for chunk_start in range(0, len(files), 20):
            chunk = [str(f) for f in files[chunk_start:chunk_start + 20]]
            code, out = run([qmllint, "-I", str(qml_root), *chunk], project, 300)
            for line in out.splitlines():
                line = clean(line).strip()
                match = _DIAGNOSTIC.match(line)
                if match and match.group(1) == "Error":
                    errors.append(line)
                elif match and match.group(1) == "Warning":
                    warnings += 1
            if code != 0 and not errors:
                errors.append(f"qmllint exited {code} for {len(chunk)} file(s)")
        if errors:
            record("qmllint", "FAIL", f"{len(errors)} error(s), {warnings} warning(s); first: {errors[0][:200]}")
        else:
            record("qmllint", "PASS", f"{len(files)} file(s), 0 errors, {warnings} warning(s)")

    # ---- 2. project QML linter -------------------------------------------
    linter = WORKTREE / ".opencode" / "skills" / "qt-qml-review" / "references" / "lint-scripts" / "qt_qml_lint.py"
    if not linter.exists():
        record("qt_qml_lint", "SKIP", f"not found: {linter}")
    else:
        code, out = run([sys.executable, str(linter), *[str(f) for f in files]], project, 300)
        findings = [clean(l).strip() for l in out.splitlines() if l.strip() and ":" in l and not l.startswith("qt_qml_lint")]
        # The linter prints FILE:LINE RULE message; keep only real finding lines.
        findings = [f for f in findings if not f.lower().startswith(("usage", "exit code"))]
        if code == 2:
            record("qt_qml_lint", "FAIL", f"usage error: {out.strip()[:200]}")
        elif findings:
            status = "WARN" if (args.allow_lint or not args.files) else "FAIL"
            record("qt_qml_lint", status, f"{len(findings)} finding(s); first: {findings[0][:200]}")
        else:
            record("qt_qml_lint", "PASS", "0 findings")

    # ---- 3. offscreen QML load -------------------------------------------
    if args.skip_load:
        record("qml-load", "SKIP", "--skip-load")
    else:
        diag = project / "app" / "qtapp" / "diag_qml.py"
        if not diag.exists():
            record("qml-load", "SKIP", f"not found: {diag}")
        else:
            code, out = run([sys.executable, str(diag)], project, 180)
            ok = code == 0 and "QML error" not in out and "ошибок QML" not in out
            record("qml-load", "PASS" if ok else "FAIL", (out.strip().splitlines() or ["?"])[-1][:200])

    # ---- 4. full offscreen render ----------------------------------------
    if args.full:
        shots = project / "tests" / "qml_motion_shots.py"
        if not shots.exists():
            record("qml-motion-render", "SKIP", f"not found: {shots}")
        else:
            code, out = run([sys.executable, str(shots)], project, args.timeout)
            tail = (out.strip().splitlines() or ["?"])[-1][:200]
            record("qml-motion-render", "PASS" if code == 0 else "FAIL", tail)
    else:
        record("qml-motion-render", "SKIP", "use --full")

    failed = [r for r in results if r["status"] == "FAIL"]
    summary = {
        "worktree": str(WORKTREE),
        "project": str(project),
        "files": len(files),
        "results": results,
        "verdict": "FAIL" if failed else "PASS",
    }
    if args.json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    else:
        print()
        print("VERDICT:", summary["verdict"], f"({len(failed)} failed step(s))" if failed else "")
        if any(r["status"] == "SKIP" for r in results):
            print("NOTE: SKIP is not PASS - skipped steps were not verified.")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
