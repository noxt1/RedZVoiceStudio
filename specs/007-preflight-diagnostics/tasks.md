# Tasks 007 — preflight

- [x] T001 `app/preflight.py`: проверки bundle/engine, torch, workspace, disk,
      cable, devices, instance. Статусы `PASS/WARN/FAIL/SKIP`.
- [x] T002 `engine_python()` понимает `engine/python` и `engine/Scripts`.
      Доказательство: `test_portable_layout`, `test_venv_layout`,
      `test_missing_engine`.
- [x] T003 `worst()`: FAIL важнее WARN, SKIP не портит итог.
      Доказательство: 3 теста `WorstStatusTest`.
- [x] T004 Запись в workspace: создаётся и удаляется временный файл; при
      отсутствии прав — FAIL. Доказательство: `WorkspaceTest`.
- [x] T005 CLI `tools/preflight.py` с `--json` и `--no-engine`, код возврата 1
      при FAIL; модуль грузится по пути, чтобы не столкнуться с
      `tools/preflight.py` при discovery.
- [x] T006 `app/reports.py` кладёт `preflight.json` (без torch) в zip отчёта.
- [x] T007 Прогон: `--no-engine` → WARN, полный → `2.11.0+cu128 True`,
      `preflight.json` в отчёте; полный набор — 342 теста, OK (skip 1).
- [ ] T008 Проверка на машине без VB-Cable — **UNVERIFIED** (здесь кабель
      установлен, ветка WARN не наблюдалась вживую).
