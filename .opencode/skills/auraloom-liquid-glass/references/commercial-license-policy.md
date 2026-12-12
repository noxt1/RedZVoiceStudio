# Commercial licence policy - Auraloom UI

This is engineering policy, not legal advice. The canonical dossier is
`01-ПРОЕКТ/Documentation/LEGAL/README.md` with `LICENSE_DECISIONS.md`;
`tools/legal_report.py` generates `LICENSE_MATRIX.csv/json` (never edit the
generated files by hand).

## 1. Qt / PySide6

- Qt 6.12 and PySide6 6.12 are used under **LGPLv3**. The product ships
  **ONEDIR** so the Qt DLLs remain separate and replaceable. Never change to
  `--onefile`; never statically link Qt.
- GPLv3-only Qt modules (Qt Charts, Data Visualization, Graphs, Virtual
  Keyboard, Quick 3D, Quick Timeline) are not shipped. The list lives in
  `01-ПРОЕКТ/tools/qt_modules.py`; check it before adding a module.
- The Qt licence texts ship in `01-ПРОЕКТ/LICENSES/`; notices are in
  `Documentation/LEGAL/THIRD_PARTY_NOTICES.md`.
- Qt is a trademark of The Qt Company; do not imply endorsement.

## 2. Development-only Qt agentic skills

`.opencode/skills/qt-*` are the official Qt agentic skills from
`TheQtCompanyRnD/agent-skills`, pinned at the recorded upstream commit. Their
licence is offered as `LicenseRef-Qt-Commercial OR BSD-3-Clause`; Auraloom uses
the **BSD-3-Clause** option. Copyright (c) 2026 The Qt Company Ltd. The
`LICENSE.txt` and copyright headers are kept in every skill directory.

These skills are development tooling:

- They live only in `.opencode/` and are never added to a PyInstaller spec,
  `datas`, bundle or the user ONEDIR package.
- They are listed in `THIRD_PARTY_NOTICES.md` as development-only.
- They do not change the product's licensing, and the product does not depend
  on them at run time.

No commercially restricted component is included.

## 3. Project skill and references

`auraloom-liquid-glass` and these reference documents are internal Auraloom
documentation. The PNG/WebP design references belong to the owner; they are
comparison material and are not shipped or redistributed.

## 4. New assets and dependencies

Before any new font, icon set, image, sound, model or skill enters the product:

1. Identify the exact source, version/commit and licence text.
2. Record it (`LICENSE_MATRIX.csv` via `tools/legal_report.py`; research in
   `Documentation/LEGAL/`).
3. Check commercial usability: no non-commercial, no GPL-incompatible,
   no "free for personal use".
4. Add the attribution to `THIRD_PARTY_NOTICES.md` if it ships.
5. Unknown or unverifiable licence = `UNVERIFIED` = does not enter the build.

Model weights follow the same rule (`tools/check_engine_licenses.py`), including
voice-cloning terms and the XTTS-v2 CPML restriction.

## 5. Fonts and icons

Only fonts available on the target Windows systems or licensed for embedding
may be used. The current UI uses Segoe UI Variable and Cascadia Mono as system
fonts. Bundling a font requires its licence to allow redistribution. Icons must
be original or licensed; record the source.

## 6. User data and privacy

Voice samples, references and profiles are the user's data under
`%LOCALAPPDATA%\Auraloom`: never commit them, never log them, never send them
anywhere. The UI must not display secrets, API keys or raw engine environment
values. AI-generated UI text is not a reason to relax this.

## 7. Release gate

A UI change that adds an asset cannot be declared complete until:

- the licence record exists,
- `python tools/check_engine_licenses.py --engine <engine>` is clean if the
  engine is affected,
- `THIRD_PARTY_NOTICES.md` is updated,
- the ONEDIR package was checked to contain the new file only if it is meant
  to ship.

Dev-only files (`.opencode/**`) must not appear in the package file list.
