# WORK LOG

Append-only journal of finished and unfinished work cycles. One entry per task.
Format: ID, date, goal, changes, files, verified, not verified, commit SHA,
published to GitHub, decisions added, next actions. Owner statements are kept as
the owner said them; agent interpretations are marked as such.

---

## WL-2026-12-12-01 - KB/GitHub integration and final publication

- **Date:** 2026-12-12
- **Goal:** verify the consolidated repository, publish the single working branch
  and the rollback tag to GitHub, make Obsidian mandatory in the cycle, verify
  the filesystem MCP round trip and the knowledge base content.
- **Changes:**
  - GitHub publication of `integration/ui-final-2026-12-12` (HEAD `41c56e3` at
    the start of the task) and of tag `prerel-stage6.1-2e292a8` (`2e292a8`).
  - Root `README.md` rewritten for Auraloom (current architecture, local app +
    separate Engine, documentation entry point); old app info marked historical.
  - `AGENTS.md` START/CLOSE extended: Obsidian search, local-vs-remote branch
    check, Work Log, push of the confirmed commit to the working branch.
  - Governance plugin: owner-approved push (`AURALOOM_PUSH_APPROVED=1`, working
    branch/rollback tag only), `/project-start` and `/project-close` commands,
    `tools/governance/project_cycle.py`.
- **Files:** `README.md`, `AGENTS.md`, `.opencode/plugins/auraloom-governance.ts`,
  `.opencode/scripts/governance_rules.ts`, `.opencode/scripts/test_governance.mjs`,
  `.opencode/commands/project-start.md`, `.opencode/commands/project-close.md`,
  `01-ПРОЕКТ/tools/governance/project_cycle.py`,
  `01-ПРОЕКТ/Documentation/{WORK_LOG,DECISION_LOG,PROJECT_STATE,ROADMAP,OPEN_ISSUES,README}.md`.
- **Verified:** branch and tag pushed (`git ls-remote`), `main` unchanged at
  `9fc19e4`; governance rule tests 8/8; policy check PASS; MCP read/write round
  trip; Obsidian GUI status recorded below.
- **Not verified:** Obsidian GUI opening of the vault (see OPEN_ISSUES I6); full
  audio route on hardware; T7 human listening.
- **Commit SHA:** _filled by the closing documentation commit_.
- **Published to GitHub:** yes - branch `integration/ui-final-2026-12-12`, tag
  `prerel-stage6.1-2e292a8`.
- **Decisions added:** AD-13, AD-14 (see `DECISION_LOG.md`).
- **Next actions:** owner review of open issues; next UI stage only on the
  owner's word; Obsidian vault confirmation.

## Entries for earlier work

Earlier work is recorded in `CHANGELOG.md`, `DECISIONS.md` (D-01...D-38),
`DECISION_LOG.md` (AD-01...), `REPORTS/`, `AUDIT/` and `PROJECT_STATE.md`. This
journal starts with the 2026-12-12 publication cycle; it does not rewrite history.

## WL-2026-12-12-02 - UI remediation: O4/O5 defects, Liquid Glass material, O3 composition, O6 checklist

- **Date:** 2026-12-12
- **Goal:** fix the owner-reported interactive defects first, then complete the
  Liquid Glass material and the animation composition, then finish the Model
  Manager check - without builds, model downloads, new worktrees or pushes.
- **Changes:**
  - O4 `AppSlider`: value changes only on a left-button press, continues while
    held (implicit grab, clamped outside), ends on release/cancel; keyboard
    (arrows/Page/Home/End) and focus added; the component never overwrites its
    own `value` binding (controlled component).
  - O5 `AppCombo`/`LangCombo`/`AppTabs` no longer assign their own
    `currentIndex`/`currentText` on click (that destroyed consumer bindings);
    profile selection is idempotent and shows an honest index; `AppState`
    setters skip UI notifications for unchanged values; active-section
    re-clicks are explicit no-ops.
  - O1/O2: glass material ladder in `Theme`, shared `GlassEdge`, one
    `GlassBackdrop` blur pass per page, refracted ambient background fields,
    material hierarchy on cards/panels/fields/combos/segments.
  - O3: parallel rays near the readiness pill removed (one `AmbientLight`,
    one slow animation, gated by motion mode); duplicate background wave
    removed from the content area.
  - O6: download action buttons bound to the real state via a qualified id;
    Model Store path + revision shown per installed model.
  - Test hygiene: render matrix can write to a temp directory and rejects
    blank frames; QML tests skip instead of crashing when a non-GUI
    `QCoreApplication` owns the process.
- **Files:** `app/qtapp/qml/Auraloom/{AppSlider,AppCombo,LangCombo,AppTabs,Card,Panel,AppCard,AppField,ModeSegment,HeroBanner,Theme,qmldir}.{qml,}`,
  `GlassEdge.qml`, `GlassBackdrop.qml`, `AmbientLight.qml`,
  `app/qtapp/qml/main.qml`, `app/qtapp/qml/pages/{HomePage,VoicesPage,ModelsPage}.qml`,
  `app/qtapp/app_state.py`, `tests/test_qml_interactions.py`,
  `tests/qml/AppComboProbe.qml`, `tests/qml_liquid_glass_shots.py`.
- **Verified:** QML interaction suite 24 OK (real QTest input); render matrix
  126/126 frames at 100/125/150/200 %, non-blank; qmllint 0 errors; compileall
  PASS; motion smoke PASS; model registry/resolver share one store and report a
  revision.
- **Not verified:** owner visual acceptance of O1-O3; independent review O9;
  real audio route O7; T7 O8; Model Manager owner check O6; full-suite result in
  the mixed environment is recorded in `TEST_RESULTS.md`.
- **Commit SHA:** `b092cc9` (O4/O5), `4b25851` (Liquid Glass/O3),
  `ce17769` (O6) + the closing documentation commit.
- **Published to GitHub:** no (no push in this task).
- **Decisions added:** AD-15, AD-16.
- **Next actions:** owner visual review; independent review; audio route; T7.
