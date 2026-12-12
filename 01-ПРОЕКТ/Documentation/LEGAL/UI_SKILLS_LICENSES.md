# UI and development skills - licence record

Audit date: **2026-12-12**. Branch: `docs/commercial-compliance-2026-12-12`
(worktree `B:\Auraloom-Wave-UI\compliance`, base `2e292a8`).

This record covers the agent skills used for Auraloom UI work. Skills are
**development tooling**: they run in the developer's AI coding tool, not in the
product. None of them is part of the installed ONEDIR bundle.

Status vocabulary (same as `README.md`): `VERIFIED`,
`VERIFIED_WITH_OBLIGATIONS`, `BLOCKED`, `UNVERIFIED`, `NOT_APPLICABLE`.

## Summary

| Component | Version / commit | Licence | Commercial use | Ships in ONEDIR |
|---|---|---|---|---|
| Qt AI Skills (`TheQtCompanyRnD/agent-skills`) | `6b14b705` (plugin 1.9.0, 2026-12-01) | `LicenseRef-Qt-Commercial OR BSD-3-Clause`; Auraloom uses **BSD-3-Clause** | allowed (BSD option), obligations below | **no** (dev-only) |
| `auraloom-liquid-glass` (project skill) | working-tree snapshot, no commit | own content; project licence **not chosen** (Q-06) | own content; project licence pending | **no** (dev-only) |
| Skill runtime: `@opencode-ai/plugin` and transitive npm packages | `1.18.31`, 32 packages | MIT / ISC / Apache-2.0 / (AFL-2.1 OR BSD-3-Clause) | allowed, dev-only | **no** |
| `SKILL.md` shipped inside `fastapi` / `typer` packages | as installed in the engine | MIT (part of those packages) | allowed | **yes** (inside engine `site-packages`) |

## 1. Qt AI Skills (Qt Agentic Skills)

- **Source:** <https://github.com/TheQtCompanyRnD/agent-skills>
- **Commit:** `6b14b705c2cda548cf7d40d0473320ffea5bb642` (2026-12-01,
  "Bump plugin version to 1.9.0"); plugin version `1.9.0`.
- **Copyright:** (c) 2026, The Qt Company Ltd.
- **Licence:** the repository `LICENSE` reads
  `LicenseRef-Qt-Commercial OR BSD-3-Clause`. Every skill directory also
  carries `LICENSE.txt` with the plain BSD 3-Clause text. Auraloom has **no Qt
  Commercial licence** (Qt is used under LGPLv3, `LICENSE_DECISIONS.md`
  D-01), so the **BSD-3-Clause option** is the applicable one.
- **Commercial compatibility:** `VERIFIED_WITH_OBLIGATIONS` under
  BSD-3-Clause: retain the copyright notice, the conditions and the
  disclaimer when the skill files are redistributed. No copyleft, no
  non-commercial restriction.
- **Additional terms:** using the skills or their MCP tools is subject to the
  Qt AI Services Terms & Conditions
  (<https://www.qt.io/terms-conditions/ai-services-2025-06>), which the
  developer using them accepts. This is a developer-side obligation; it does
  not change the licence of Auraloom or of the distributed build.
- **Transitive dependencies:** none bundled. The skill scripts require
  Python 3.7+ and the standard library only. Optional external tools are
  provided by the developer's Qt/CMake installation and are not
  redistributed: `qmllint`, `qmlprofiler`, `qmltestrunner`,
  `clang-tidy`/`clazy-standalone`, CMake and a C++ toolchain. The upstream
  MCP servers (`qml-live-preview-mcp`, `qt-documentation-mcp`) were not
  copied into the project.
- **Modification / distribution constraints:** keep `LICENSE.txt` and the
  copyright notice in each skill directory; do not add these files to a
  PyInstaller spec, `datas`, the bundle or the user ONEDIR package.

### What is actually present

The tooling stream copied **7 of the 14 upstream skills** into
`B:\Auraloom-Wave-UI\tooling\.opencode\skills\`. Each `SKILL.md` is
byte-identical to the upstream commit (SHA-256 compared 2026-12-12):

| Skill | SHA-256 of `SKILL.md` |
|---|---|
| `qt-qml` | `f2d7c2ee24fcb7a71fce354cb83ceb0866ff6873e6b76ac0f96d8b4657f4ba45` |
| `qt-qml-docs` | `4e35c3869104939de0beb071fb27c54ec86d9a455e38854fa95e030e072d168f` |
| `qt-qml-profiler` | `76526f8a0718f71588b4c1f3ca49e98c149f8865989381c89b3e03bd18e2de6e` |
| `qt-qml-review` | `e4df8b35717ff8d8e5e606a2e1284c1c5a41831f8b2286253946b2b691be2d9d` |
| `qt-qml-test` | `56413d6d92d3b6c04641fff489355b227ee5fc861c81405b7fe355ab2e744018` |
| `qt-qml-test-run` | `cf035a80ff328dde91c70c1ef82a2de275d1ec302b67b60c93c2264396b6d48e` |
| `qt-ui-design` | `50fae8d9b6ec5f44d7ab7c3e3f7b5474bae0a68c0e4c89918569c9659e2db02e` |

All seven `LICENSE.txt` files are identical (SHA-256 prefix `F1B7E919CE6F...`).
The not-copied skills are `qt-canvas2d`, `qt-cmake-project`, `qt-cpp-docs`,
`qt-cpp-review`, `qt-figma-component-generation`, `qt-figma-token-extraction`
and `qt-widgets-to-quick`.

**Dev-only evidence (2026-12-12):** `app/auraloom_qa.spec` includes the QML
tree, `tools`, `LICENSES` and `installers` as `datas`, and never `.opencode`.
A recursive search of the current ONEDIR
(`B:\Auraloom-Stage6.1-UI-Motion-Final-ONEDIR-2026-12-12\package\Auraloom`)
found no `.opencode` directory and no Qt skill files.

## 2. `auraloom-liquid-glass` (project skill)

- **Source:** local, Auraloom project content. Snapshot audited in the tooling
  worktree: `B:\Auraloom-Wave-UI\tooling\.opencode\skills\auraloom-liquid-glass\`
  (`SKILL.md` 10 942 bytes plus `references/`: commercial-license-policy,
  design-principles, motion-specification, performance-budget,
  screen-layouts). It is untracked working-tree content at audit time, so the
  snapshot can change; no commit pins it yet.
- **Licence:** own content. The Auraloom code licence is **not chosen**
  (`UNVERIFIED`, `LICENSE_DECISIONS.md` Q-06), so the skill cannot be called
  commercially licensed on its own. It contains no third-party licence text or
  copied code (reviewed 2026-12-12): it references the Qt skills by name and
  links to the project's own policy documents.
- **Commercial compatibility:** no third-party restriction found. Its
  distribution follows the owner's decision for Auraloom's own code.
- **Transitive dependencies:** none. It is Markdown documentation for an agent;
  it does not bundle scripts, fonts, images or sound.
- **Modification / distribution constraints:** internal documentation; do not
  ship it in the ONEDIR (`.opencode/**` is dev-only). If it is ever published
  outside the repository, the owner's licence for Auraloom content applies.
- **Note:** the skill describes the UI fonts as Segoe UI Variable and Cascadia
  Mono *as system fonts*. No font file is bundled; if either font is ever
  embedded, its own licence (Cascadia is SIL OFL-1.1) must be recorded first -
  see `UI_ASSETS_LICENSES.md`.

## 3. Skill runtime and tooling dependencies

`B:\Auraloom-Wave-UI\tooling\.opencode\package.json` pins
`@opencode-ai/plugin 1.18.31`. The lockfile resolves **32 npm packages**:
24 MIT, 4 ISC, 3 Apache-2.0 and 1 `(AFL-2.1 OR BSD-3-Clause)` (`json-schema`
0.4.0, where the BSD-3-Clause option is usable). All are permissive and
dev-only; `node_modules`, `package.json` and `package-lock.json` are ignored by
`.opencode/.gitignore` and are not shipped. Obligation on redistribution of
`.opencode`: retain the npm packages' notices.

Separately, the engine `site-packages` contains `SKILL.md` files shipped by
the `fastapi` and `typer` packages themselves. They are not Auraloom skills and
carry no separate licence: they are part of those MIT-licensed packages and
are covered by their notices. They physically ship inside the engine; that is
disclosed here so they are not mistaken for an unlicensed addition.

## 4. Policy for adding skills

1. Record source URL, commit, licence file, SPDX identifier, commercial
   status, transitive dependencies and notices **before** the skill is used in
   the project.
2. Add it to `LICENSE_MATRIX.csv`/`SBOM.spdx.json` by extending
   `tools/legal_report.py` (`UI_COMPONENTS`) and regenerating - never by
   editing the generated CSV/JSON by hand.
3. Dev-only skills stay under `.opencode/`, are never added to a PyInstaller
   spec or `datas`, and are checked against the ONEDIR before release.
4. A skill without a licence file is `UNVERIFIED` and must not be used.
5. No GPL/AGPL skill may enter a distributed build; a Qt
   Commercial-only skill needs an owner decision and a purchased licence.
