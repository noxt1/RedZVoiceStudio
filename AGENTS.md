# Auraloom Engineering Constitution / Конституция разработки Auraloom

> Canonical working directory: `C:\Users\cyril\Downloads\123\Auraloom`.
> This file is read by humans and AI agents before any change. Where it disagrees
> with older documents, code and tests win and the disagreement is recorded in
> `01-ПРОЕКТ/Documentation/CHANGELOG.md`.
> Enforcement: `.opencode/plugins/auraloom-governance.ts` (runtime guard),
> `tools/governance/check_project_policy.py` (state check) and
> `.githooks/pre-commit` (Git gate). A rule that is only written down is not enforced.

---

## I. Immutable rules / Неизменяемые правила

**(EN)** These are structural rules. They change only by an explicit owner decision
recorded in the Decision Log - never as a side effect of a task.

1. **One working directory.** The project lives in the single canonical directory
   above. No second full copy, dated folder, "final" folder or archive of the
   project is created. Existing full copies are migration sources only and are
   removed after their content is verified in Git or in the canonical tree.
2. **Two logical versions, one physical checkout.** The working version is the
   branch HEAD; the rollback point is a **Git tag** (`prerel-*`), never a second
   folder, ONEDIR or EXE. Rollback = checkout the commit + compatible runtime config.
3. **One physical copy of each model.** Pretrained weights live only in the
   centralized store (`AURALOOM_MODEL_HOME`, default `.local\models`). Never in
   Git, Obsidian, worktrees, `dist/`, ONEDIR, installers or temp. Duplicates and
   obsolete weights may be deleted after verifying they are reproducible from
   upstream. User voice profiles, reference audio and settings are user data,
   preserved separately. See `Documentation/MODEL_STORAGE_POLICY.md`.
4. **No unrequested builds.** No ONEDIR, EXE, Setup/Installer, SFX, ZIP64 or
   preview copies are produced unless the owner explicitly asks for that build.
   Existing builds are kept only for rollback/evidence or deduplicated.
5. **No new worktrees or clones by default.** `git worktree add` and cloning the
   same project are forbidden without an explicit owner request recorded in the
   Decision Log.
6. **`main` and `origin/main` are untouchable.** Never merge into `main`, never
   rewrite it, never push it. No `git push` of any branch without an explicit
   owner request. Local merges between feature/integration branches are allowed.
7. **Weights are not source.** No model weight, HF cache, build output, installer,
   user audio or secret is committed to Git or written into the knowledge base.
8. **Cleanup is a procedure, not a command.** Mass deletion only through a written
   manifest with per-row preconditions, after verifying that the single copy of
   the data is preserved elsewhere. Never delete the only copy of user data,
   voice profiles, confirmed research or un-migrated unique material.
9. **User data is never deleted by a cleanup.** `%LOCALAPPDATA%\Auraloom`
   (workspace, profiles, samples, settings) is preserved and migrated, not wiped.
10. **No assumptions presented as facts.** Unverified claims are labelled
    `UNVERIFIED` with what exactly was not checked and why.

**(RU)** Кратко: один рабочий каталог; две логические версии - через Git-тег, а не
вторую папку; одна физическая копия каждой модели в центральном store; никаких
сборок без запроса; никаких новых worktree/клонов по умолчанию; `main` и
`origin/main` не трогать; без `push`; веса, сборки, пользовательские данные и
секреты - не в Git и не в Obsidian; удаление - только по проверенному манифесту;
пользовательские данные не удаляются; непроверенное помечается `UNVERIFIED`.

---

## II. Workflow: START → WORK → CLOSE

### START (before touching anything)

1. Read this `AGENTS.md`.
2. Read `01-ПРОЕКТ/Documentation/README.md` (entry point and index).
3. Read `01-ПРОЕКТ/Documentation/PROJECT_STATE.md` (where the project is now).
4. Read the relevant section of `ROADMAP.md`.
5. Read `OPEN_ISSUES.md`.
6. Read `DECISION_LOG.md` (accepted/rejected decisions that constrain the task).
7. Read related research (`RESEARCH_INDEX.md` → note).
8. Check Git state: `git status --short --branch`, `git log --oneline -5`,
   `git worktree list` (must be the single canonical worktree).
9. Check the Obsidian/OpenCode connection: the KB is
   `01-ПРОЕКТ/Documentation` (same files for Obsidian, OpenCode and Git; MCP
   `auraloom-docs` scoped to it).
10. Check existing models: `python tools/model_store.py report`; never download a
    model that already exists in the store.

### WORK

- One finished change at a time: no refactoring + moves + functional edits in one commit.
- Verify claims against code, a run or a log - not against old documents.
- Keep the model store, user data and `main` untouched.
- Run the relevant checks before claiming success (tests, `compileall`, policy
  check, manual run for UI/audio).
- Record new facts in the canonical documents (CHANGELOG, AI_HANDOFF/PROJECT_STATE,
  DECISION_LOG, ROADMAP, OPEN_ISSUES, LEGAL) - one fact in one place.

### CLOSE (before reporting done)

1. `python tools/governance/check_project_policy.py` - must pass (or the exact
   blocker is reported).
2. `git status` - only intended changes; commit them locally with a meaningful message.
3. `git fsck --no-dangling` on request; never `git gc`/`prune` while preservation
   refs are needed.
4. Report: what changed, which checks ran with which result, which limits remain,
   commit SHA. Never claim a test that was not run.

---

## III. Repository rules / Правила репозитория

Документ для людей и AI-агентов. Читается до любых изменений; при расхождении
с другими документами приоритет у кода и тестов, а расхождение фиксируется в
`01-ПРОЕКТ/Documentation/CHANGELOG.md`.

### 1. Что читать перед задачей

1. `01-ПРОЕКТ/Documentation/README.md` — точка входа и индекс.
2. `01-ПРОЕКТ/Documentation/AI_HANDOFF.md` — где проект сейчас.
3. Документ по своей области: `ARCHITECTURE.md`, `TTS_ENGINES.md`,
   `TEST_PLAN.md`, `QA_TEST_BUILD.md`, `REPOSITORY_TREE.md`.
4. Если задача касается лицензий, моделей, упаковки или Steam —
   `01-ПРОЕКТ/Documentation/LEGAL/README.md` и `LICENSE_DECISIONS.md`.
5. Если задача связана с прошлым расследованием — `AUDIT/` и архив
   `01-ПРОЕКТ/Documentation/ARCHIVE/`.

### 2. Правила

1. **Не считать старую документацию истиной.** Любое утверждение проверяется
   по коду, запуску или логу. Документ без проверки — гипотеза.
2. **Одно законченное изменение за раз.** Не смешивать рефакторинг, перенос
   файлов и функциональные правки в одном коммите.
3. **Не трогать без явного разрешения:**
   - `main` и релизные ветки (merge только по разрешению владельца);
   - `03-ТЕСТОВЫЙ-EXE/`, `04-СБОРКИ-ДЛЯ-ТЕСТЕРОВ/`, `05-КОМПЛЕКТ-ДЛЯ-ТЕСТЕРОВ/`
     — это готовые артефакты, а не рабочая копия. Плановая ротация — только
     через `01-ПРОЕКТ/tools/build_retention.py` по политике
     `Documentation/BUILD_RETENTION.md` (CURRENT + PREVIOUS + STAGING);
     штатная сборка комплекта — только `python tools/build_kit.py --bundle
     <бандл>`: она всегда идёт в `.Auraloom-staging`, проверяется и
     ротируется. `--out`, `--no-rotate` и `--staging` в `build_kit.py`
     удалены намеренно; датированные каталоги версий запрещены. Для
     экспериментов без постоянных артефактов — только `--ephemeral` внутри
     системного temp;
   - пользовательские данные в `%LOCALAPPDATA%\Auraloom`;
   - старые сборки, комплекты и модели — они нужны для отката.
4. **Не удалять файлы без анализа использования.** Сначала поиск ссылок
   (импорт, путь в spec, упоминание в docs), потом перенос в `02-АРХИВ/`,
   и только потом — удаление, если владелец согласен.
5. **Опасные Git-операции запрещены:** `reset --hard`, `clean -fd`,
   `push --force`, принудительное переключение веток с потерей изменений.
6. **Новые зависимости и модели** попадают в продукт только после записи в
   `Documentation/LEGAL/LICENSE_MATRIX.csv` (генерируется
   `tools/legal_report.py`) и проверки `tools/check_engine_licenses.py`.
   Неизвестная лицензия — не «наверное, можно», а `UNVERIFIED`.
7. **Не выдавать предположения за факты.** Если проверка не выполнялась —
   писать `UNVERIFIED` и объяснять, что именно не проверено и почему.
8. **Не заявлять о прогоне тестов, которых не было.** В отчёте — точная
   команда, результат и ограничения (что не проверялось: железо, GUI, сеть).
9. **Обновлять канонические документы** при изменениях: `CHANGELOG.md` для
   фактов, `AI_HANDOFF.md`/`PROJECT_STATE.md` для состояния, `LEGAL/` для
   лицензий, `REPOSITORY_TREE.md` при перемещении файлов.
10. **В конце задачи фиксировать:** что изменено, какие проверки запущены и
    с каким результатом, какие ограничения остались, SHA коммита.

### 3. Проверки перед коммитом

```bat
cd 01-ПРОЕКТ
python -m compileall -q app tools tests
python -m unittest discover -s tests -q
python tools\ci_release_gate.py --bundle ..\03-ТЕСТОВЫЙ-EXE\Auraloom
```

Перед упаковкой комплекта дополнительно:

```bat
python tools\check_engine_licenses.py --engine <движок>
python tools\kit_smoke.py --kit <комплект>
```

`compileall` и линт **не** дают статус `PASS` для runtime-поведения. Для UI и
аудио нужен запуск; для железа — ручной чек-лист (`MANUAL_TEST.md`).

### 4. Границы, которые нельзя переступать

- Не менять архитектуру аудиотракта, алгоритмы ASR/MT/TTS и UI ради
  «уборки» репозитория.
- Не менять `--onefile`: LGPLv3 у Qt требует заменяемых DLL, поэтому сборка
  остаётся ONEDIR.
- Не добавлять в бандл GPLv3-only модули Qt (список —
  `01-ПРОЕКТ/tools/qt_modules.py`).
- Не включать XTTS-v2 в коммерческую конфигурацию без письменного разрешения
  Coqui (CPML).
- Не отправлять письма правообладателям и не принимать юридические
  обязательства от имени владельца.
- Не публиковать, не деплоить и не сливать ветки без явной просьбы.

### 5. Governance-файлы

| Файл | Роль |
|---|---|
| `AGENTS.md` (этот) | Конституция: неизменяемые правила, START/WORK/CLOSE |
| `.opencode/skills/auraloom-project-governance/SKILL.md` | Как применять конституцию |
| `.opencode/skills/auraloom-model-store/SKILL.md` | Модели: один store, без копий |
| `.opencode/skills/auraloom-knowledge-management/SKILL.md` | Единая база знаний |
| `.opencode/skills/auraloom-release-discipline/SKILL.md` | Версии, теги, сборки |
| `.opencode/plugins/auraloom-governance.ts` | Runtime-guard (запрещает нарушения) |
| `tools/governance/check_project_policy.py` | Проверка состояния репозитория |
| `.githooks/pre-commit` | Git-гейт перед коммитом |
