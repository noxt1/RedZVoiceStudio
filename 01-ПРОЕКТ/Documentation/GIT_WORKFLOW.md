# GIT WORKFLOW

- **Date:** 2026-12-12 (consolidated repository). Rules in `AGENTS.md` §I are binding.

## 1. Repository shape

| Item | Value |
|---|---|
| Canonical checkout | `C:\Users\cyril\Downloads\123\Auraloom` (only one worktree) |
| Working branch | `integration/ui-final-2026-12-12` |
| Protected baseline | `main` = `origin/main` = `9fc19e4` (2026-11-14) - never merged into, never pushed |
| Remote | `origin` = `github.com/noxt1/RedZVoiceStudio` (not pushed from here) |
| Rollback tag | `prerel-stage6.1-2e292a8` |
| Preservation refs | `refs/preserve/stash-*` (dropped-stash commits, so a `gc` cannot prune them) |
| Worktrees | none besides the canonical checkout (`git worktree list` = 1) |
| Hooks | `core.hooksPath = .githooks` |

## 2. Rules

1. One checkout, one current HEAD. No `git worktree add`, no clone of the same project.
2. `main` is read-only. Never checkout/merge/delete it. Feature merges happen between working
   branches only.
3. No `git push` without an explicit owner request. `--force` is never allowed.
4. No archive of the project (no bundle/ZIP "backup" dir): Git history in the single local repo is
   the only copy (owner policy).
5. Work is committed locally with a meaningful message: `type(scope): what changed`.
6. Before removing a branch: `git branch --no-merged HEAD` must be empty (everything is merged) -
   otherwise merge it or keep it.
7. Never `git gc`/`git prune` while unreachable-but-wanted commits exist; they are pinned under
   `refs/preserve/*` instead.
8. The pre-commit hook (`.githooks/pre-commit` → `check_project_policy.py --staged`) blocks weights,
   secrets, builds, forbidden paths and oversized files. `--no-verify` is not allowed for those.

## 3. Daily flow

```powershell
cd C:\Users\cyril\Downloads\123\Auraloom
git status --short --branch
# ... work ...
python 01-ПРОЕКТ\tools\governance\check_project_policy.py
git add <explicit files>
git commit -m "type(scope): summary"      # hook runs
```

## 4. Consolidation record (2026-12-12)

- 88 local branches were merged into the working branch (Wave 1 A-D, GPT handoff, Liquid Glass
  review, all integration/feature lines) and deleted; `main` kept.
- 13 worktrees were removed with `git worktree remove`; the parent dirs were cleaned.
- Conflicts were resolved in favour of the later Wave 2-aligned version of files already in the
  working branch (`auraloom_stream/core/*`, streaming test fakes) while all report documents from
  the merged branches were kept.
- `git fsck`: no missing/broken objects; 20 dangling blobs/trees (harmless leftovers of amends);
  0 unreachable commits (the 4 dropped-stash commits are pinned).
- Commits on `main`/`origin/main`: unchanged at `9fc19e4`.

## 5. Recovery

- Wrong commit on the working branch: `git reflog` → `git reset --soft <sha>` (never `--hard` on a
  dirty tree).
- Deleted branch: `git reflog --all | Select-String <name>` then `git branch <name> <sha>`.
- Rollback point: see `prerel-stage6.1-2e292a8` (never move or delete the tag).

## 6. Backup policy (owner decision) - what Git does and does not protect

The owner's policy: one instance of the working files + Git history in the single local repository,
no extra backup folders or archives.

- Git commits and the local tag protect against **code mistakes** (a bad change can be reverted).
- They do **NOT** protect against **physical disk loss, ransomware or filesystem corruption**:
  everything - the repository, the model store and the tag - lives on this one machine (C:).
- There is therefore **no independent backup** of the project today. An independent copy would need
  another physical disk or an off-site remote; neither exists by owner policy. This limitation is
  stated honestly, not hidden.
