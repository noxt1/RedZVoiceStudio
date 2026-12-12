# OPENCODE WORKFLOW

- **Date:** 2026-12-12. Installed OpenCode: **1.18.31** (`opencode --version`), plugin API
  `@opencode-ai/plugin` 1.18.31 (V1 `Hooks` interface - verified against the installed package and
  the existing `auraloom-ui-guard.ts`).

## 1. Configuration

| Scope | File | Content |
|---|---|---|
| Global | `~/.config/opencode/opencode.json` | providers, global MCPs, global plugins |
| Project | `.opencode/opencode.json` | MCP `auraloom-docs` (filesystem, scoped to `Documentation`) |
| Project agents | `.agents/mcp.json` | same filesystem MCP for non-OpenCode agents |

Config is loaded from the project root (`C:\Users\cyril\Downloads\123\Auraloom`). Changes apply on
reload/restart. No secret is stored in these files.

## 2. Filesystem MCP (`auraloom-docs`)

- Command: `npx -y @modelcontextprotocol/server-filesystem@2.4.2 <Documentation>`.
- Real binary: `npx` (node v24.21.0) → cached package
  `%LOCALAPPDATA%\npm-cache\_npx\a3241bba59c344f5\node_modules\@modelcontextprotocol\server-filesystem\dist\index.js`.
- Root: `C:\Users\cyril\Downloads\123\Auraloom\01-ПРОЕКТ\Documentation` (not the whole disk).
- Rights: **read-write** (the old vault config was `--read-only`; writing KB notes needs write).
- Verified: `opencode mcp list` → `auraloom-docs connected`; a real JSON-RPC round trip
  (`list_allowed_directories`, `list_directory`, `read_text_file`, `edit_file`, read-back) worked,
  and `C:\Windows\win.ini` was denied.
- One scope only: do not add more allowed directories to the MCP.

## 3. Skills

Project skills are auto-discovered from `.opencode/skills/<name>/SKILL.md`:

- Qt/design: `qt-qml`, `qt-qml-docs`, `qt-qml-review`, `qt-qml-test`, `qt-qml-test-run`,
  `qt-qml-profiler`, `qt-ui-design`, `auraloom-liquid-glass`.
- Governance: `auraloom-project-governance`, `auraloom-model-store`,
  `auraloom-knowledge-management`, `auraloom-release-discipline`.

Verify with `opencode debug skill` (run from the project root): all four governance skills appear
(2026-12-12: 4 of 4). A skill without a `description` is silently ignored - keep the frontmatter.

## 4. Plugins

- `.opencode/plugins/auraloom-ui-guard.ts` - UI/path/destructive-command guard (existing).
- `.opencode/plugins/auraloom-governance.ts` - project structure guard: blocks clones of this
  project, `git worktree add`, second Auraloom dirs, weight copies, second HF caches, project
  archives, unrequested builds, mass deletes outside the manifest procedure, `git push`, touching
  `main`; restricts writes to the canonical dir + approved external paths (temp, OpenCode config,
  Obsidian config).
- Pure rules in `.opencode/scripts/governance_rules.ts`; unit tests
  `node --test .opencode/scripts/test_governance.mjs` (7/7 on 2026-12-12 - forbidden blocked, normal
  allowed, no false blocks).
- Load evidence: `.opencode/logs/governance.log` line
  `INIT | plugin | auraloom-governance | rule=hooks=tool.execute.before,permission.ask`.
- Logging never contains file contents, secrets or speech - only verdict, tool, target path, rule id.

## 5. Policy check and Git hook

```powershell
cd C:\Users\cyril\Downloads\123\Auraloom
python 01-ПРОЕКТ\tools\governance\check_project_policy.py
python 01-ПРОЕКТ\tools\governance\check_project_policy.py --staged   # pre-commit mode
node --test .opencode\scripts\test_governance.mjs
```

`core.hooksPath = .githooks`; the `pre-commit` hook runs the staged check. Positive test (normal
files) passes, negative test (fake `.safetensors`, `.env`, `Setup.exe` staged) fails with exit 1 -
demonstrated on the real repository on 2026-12-12.

## 6. Knowledge base test (2026-12-12)

OpenCode read an existing note, created a temporary note, the MCP edited it, OpenCode read the MCP
edit back, Git saw the same physical directory, and only the temporary note was deleted. Result:
PASS. Obsidian GUI opening of the vault is UNVERIFIED (needs one owner click).
