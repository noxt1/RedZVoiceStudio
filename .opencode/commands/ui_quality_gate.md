---
description: Run the Auraloom UI quality gate (qmllint, project QML linter, offscreen QML load)
---
Run the Auraloom UI quality gate from the repository root and report the result honestly:

`python .opencode/scripts/ui_quality_gate.py $ARGUMENTS`

Rules:

- Add `--full` when the user asks for the complete acceptance render (offscreen render of all seven sections, motion modes and resolutions).
- Add `--files <qml...>` when the change touches specific files; without it every QML file is checked.
- Never claim PASS for a step the script reports as SKIP.
- If the gate fails, fix the cause or report the failure - do not lower the gate, do not add `--allow-lint` silently.
- Summarise: each step's status, the verdict, and what remains UNVERIFIED (e.g. human visual judgement).
