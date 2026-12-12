---
name: auraloom-project-governance
description: >-
  Apply the Auraloom Engineering Constitution (AGENTS.md) to any task in the
  project: the immutable rules (one working directory, two logical versions via
  Git tag, one physical model copy, no unrequested builds, no new worktrees),
  the START/WORK/CLOSE workflow and how to record owner decisions. Use at the
  start of every Auraloom task, when a request would violate a rule, or when
  deciding where a fact or change belongs.
metadata:
  project: Auraloom
  source: AGENTS.md
---

# Auraloom project governance

`AGENTS.md` is the constitution; this skill is how to apply it. It does not
repeat the repository rules already in `AGENTS.md` §III.

## Fixed coordinates

- Canonical working directory: `C:\Users\cyril\Downloads\123\Auraloom`.
- One checkout, one branch, one HEAD. `main` / `origin/main` are untouchable.
- Documentation (the Obsidian vault): `01-ПРОЕКТ/Documentation`.
- Model store: `.local\models` (`AURALOOM_MODEL_HOME`).

## START - run the checklist, don't just read it

1. `AGENTS.md`, `Documentation/README.md`, `PROJECT_STATE.md`,
   `ROADMAP.md` (relevant section), `OPEN_ISSUES.md`, `DECISION_LOG.md`,
   `RESEARCH_INDEX.md` → related note.
2. `git status --short --branch`, `git log --oneline -5`,
   `git worktree list` (must show only the canonical worktree).
3. `python tools\model_store.py report` if the task touches models or audio.
4. `opencode mcp list` when the task touches the knowledge base.

## WORK

- One finished change at a time. Keep unrelated refactors, moves and fixes
  out of the same commit.
- Verify against code, tests or a run - never against an old document alone.
- When a request conflicts with an immutable rule, do not silently do it:
  state the rule, ask the owner, and only proceed with an explicit decision
  recorded in `Documentation/DECISION_LOG.md`.
- New fact → one canonical document (CHANGELOG for facts, PROJECT_STATE for
  state, DECISION_LOG for decisions, ROADMAP for plans, OPEN_ISSUES for
  problems, LEGAL for licences).

## Decision record format (DECISION_LOG.md)

`ID | date | decision | status (ACCEPTED/REJECTED/SUPERSEDED/EXPERIMENTAL/UNVERIFIED) | rationale | evidence | affected components | commit/research link | consequences | what could make it revisited`

Old entries are never rewritten; a newer entry marks the old one `SUPERSEDED`.

## CLOSE

1. `python tools\governance\check_project_policy.py`
2. `git status` - only intended changes; commit locally with a meaningful
   message. No push.
3. Report: changed files, checks run and their exact result, remaining limits,
   commit SHA. Never claim a check that was not run.

## Red flags

- "Temporary copy", "dated folder", "final version folder" → forbidden.
- "Just one more worktree" → forbidden without an owner request.
- "Build a quick ONEDIR to test" → forbidden unless explicitly requested.
- "Delete the old cache, it's big" → only after the one-copy rule and the
  cleanup procedure are satisfied.
- "main is behind, let's merge it" → never.
