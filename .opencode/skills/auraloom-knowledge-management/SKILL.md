---
name: auraloom-knowledge-management
description: >-
  Maintain Auraloom's single knowledge base: the repository's own
  Documentation folder is the Obsidian vault, read and written by the same
  physical Markdown files as Git and OpenCode (no second copy). Covers where a
  fact belongs, the AKB navigation layer, the DECISION_LOG format, the
  auraloom-docs filesystem MCP scope, and the rule that weights, audio,
  builds and secrets never enter the KB. Use when writing documentation,
  migrating notes, connecting Obsidian/OpenCode, or deciding which document
  owns a fact.
metadata:
  project: Auraloom
  vault: 01-ПРОЕКТ/Documentation
---

# Auraloom knowledge management

## One physical KB

- The vault **is** `C:\Users\cyril\Downloads\123\Auraloom\01-ПРОЕКТ\Documentation`.
  Obsidian, OpenCode and Git operate on the same files. There is no second
  knowledge copy - do not create one in HermesVault or anywhere else.
- Source authority: code/tests/Git > `Documentation/` > `B:` research stores
  (provisional) > old mirrors.
- Navigation layer: `Documentation/KNOWLEDGE_BASE/AKB - *.md` (Obsidian
  wikilinks). Canonical documents win over the summaries.

## Where a fact belongs (one fact, one place)

| Fact | Owner document |
|---|---|
| What changed, when, commit | `CHANGELOG.md` |
| Current project state | `PROJECT_STATE.md` / `AI_HANDOFF.md` |
| Why a choice was made | `DECISION_LOG.md` (or `DECISIONS.md` for the older technical journal) |
| What is planned | `ROADMAP.md` |
| What is broken / open | `OPEN_ISSUES.md` |
| Architecture | `ARCHITECTURE.md` |
| Model storage | `MODEL_STORAGE_POLICY.md` |
| Licences | `LEGAL/` |
| Research, experiments | `RESEARCH_INDEX.md` → note in `INVESTIGATIONS/` or `REPORTS/` |
| Release history | `RELEASE_HISTORY.md` |
| Git workflow | `GIT_WORKFLOW.md` |
| OpenCode workflow | `OPENCODE_WORKFLOW.md` |
| Commercial compliance | `COMMERCIAL_COMPLIANCE.md` |
| Cleanup record | `CLEANUP_REPORT.md` |

Do not repeat the same status in five files: link instead.

## Decision Log format

`ID | date | decision | status | rationale | evidence | affected components | commit/research | consequences | what could make it revisited`

Statuses: `ACCEPTED`, `REJECTED`, `SUPERSEDED`, `EXPERIMENTAL`, `UNVERIFIED`.
Never rewrite an old entry; add a new one and mark the old `SUPERSEDED`.

## Obsidian + OpenCode

- MCP `auraloom-docs`: `@modelcontextprotocol/server-filesystem@2.4.2`,
  scoped to the Documentation folder, read-write, configured in
  `.opencode/opencode.json` (and `.agents/mcp.json`).
- Verify: `opencode mcp list` shows `auraloom-docs connected`. A path outside
  Documentation must be denied by the server.
- Real test before trusting the setup: read an existing note, create a temp
  note, edit it through MCP, read it back, delete only the temp note, and
  confirm `git status` sees the same physical files. Never leave test notes
  behind.

## Never in the KB

- Model weights, HF caches, builds, installers, EXE/ZIP.
- Voice recordings, user speech, personal data, secrets, API keys, tokens.
- A copy of a document that already exists in the repo.

Keep `B:` audit material as *provisional research*: if it disagrees with the
repo, the repo wins.
