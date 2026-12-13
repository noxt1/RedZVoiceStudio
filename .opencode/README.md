# Auraloom OpenCode tooling

Development tooling for AI agents working on Auraloom. Nothing in this
directory is part of the product build - the PyInstaller specs only package
files from `01-ПРОЕКТ/`, and `.opencode/` is never referenced there.

## Layout

```
.opencode/
├─ skills/
│  ├─ qt-*                     official Qt agentic skills (upstream, see below)
│  ├─ auraloom-liquid-glass/   project UI skill + references/
│  └─ auraloom-testing/        Testing System skill (standard, EXE runner, evidence)
├─ plugins/
│  └─ auraloom-ui-guard.ts     path/destructive-operation guard + QML light check
├─ scripts/
│  ├─ cleanup_manifest.py      allowlist-manifest executor for approved cleanup
│  ├─ test_cleanup_manifest.py tests for the executor (temp sandbox only)
│  ├─ ui_quality_gate.py       the UI quality gate
│  └─ test_ui_guard.mjs        harmless-operation tests for the plugin hooks
├─ commands/
│  └─ ui_quality_gate.md       /ui_quality_gate command
├─ logs/                       runtime logs (gitignored)
└─ package.json                "type": "module" for the test runner
```

## Qt agentic skills (vendored)

Source: <https://github.com/TheQtCompanyRnD/agent-skills>
Pinned commit: `6b14b705c2cda548cf7d40d0473320ffea5bb642` (2026-12-01).
Installed: `qt-ui-design`, `qt-qml`, `qt-qml-review`, `qt-qml-profiler`,
`qt-qml-test`, `qt-qml-test-run`, `qt-qml-docs`.
Not installed: the Figma skills (this project has PNG references, no Figma
design system).

Licence: upstream offers `LicenseRef-Qt-Commercial OR BSD-3-Clause`;
Auraloom uses the **BSD-3-Clause** option. `LICENSE.txt` and copyright
headers are kept in each skill directory. Recorded in
`01-ПРОЕКТ/Documentation/LEGAL/THIRD_PARTY_NOTICES.md` under
"Development tooling (not part of the product)".

To update: fetch the new upstream commit, copy the same skill directories,
update the commit hash in this file and in THIRD_PARTY_NOTICES.md, then run the
quality gate.

## UI guard plugin

`plugins/auraloom-ui-guard.ts` is auto-discovered by OpenCode. It is written
against the installed API (`@opencode-ai/plugin` 1.18.31): `tool.execute.before`,
`tool.execute.after` and `permission.ask`. It blocks writes outside the current
worktree (except the system temp dir), protected paths (user data, archives,
test builds, working builds, `.git`, licences, secrets, voice references,
generated legal files) and destructive shell commands. After a QML edit it runs
a light check (qmllint if available, the vendored Qt QML linter, structural
checks).

Hooks are a guard, not a proof of safety. Approved cleanup goes through
`cleanup_manifest.py`:

```bat
python .opencode/scripts/cleanup_manifest.py --manifest cleanup.json
python .opencode/scripts/cleanup_manifest.py --manifest cleanup.json --execute --confirm <token>
```

The manifest lists every file with size and SHA-256, plus `allowed_roots`.
Dry-run is the default; the token is the first 12 hex chars of the manifest
SHA-256. Protected paths and git-tracked files are refused.

Logs: `.opencode/logs/ui-guard.log` (operation, path/kind, result, rule, warning
counts - never contents, commands, secrets or user speech).

Test the hooks on harmless operations:

```bat
node .opencode/scripts/test_ui_guard.mjs
python .opencode/scripts/test_cleanup_manifest.py
```

## UI quality gate

```bat
python .opencode/scripts/ui_quality_gate.py
python .opencode/scripts/ui_quality_gate.py --files 01-ПРОЕКТ\app\qtapp\qml\pages\HomePage.qml
python .opencode/scripts/ui_quality_gate.py --full
```

Runs qmllint, the project QML linter, an offscreen `main.qml` load and
(optionally, `--full`) the offscreen motion render of all seven sections.
SKIP is not PASS.

## Permissions

The global OpenCode config allows skills (`"*": "allow"`) and denies
`composio-*` and `unity-*`. The Qt and Auraloom skills fall under the allow
rule. No global config change was needed for this tooling.
