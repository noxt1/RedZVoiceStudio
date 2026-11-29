# Tasks 008 — релизная готовность

- [x] T001 Пересобрать SFX с обновлённым `README_BETA.txt`
      (`--no-build --install-test`) — PASS.
- [x] T002 `build_installer.py --check` на финальном SFX — PASS, exe внутри =
      собранный.
- [x] T003 Финальный прогон: 342 теста OK (skip 1), `compileall` exit 0,
      `live_path_check` 5/5, `first_run_smoke` PASS, QML OK,
      `ci_release_gate --bundle` 4/4 (проверено 59 463 файла, весов XTTS нет).
- [x] T004 preflight на финальном окружении — WARN (только «не из бандла»).
- [x] T005 `README_BETA.txt`: preflight вручную + `preflight.json` в отчёте.
- [x] T006 `MANUAL_RESULTS.md`: сводка 29.11, PASS/UNVERIFIED/BLOCKED.
- [x] T007 `RELIABILITY_2026-11-29.md`: таблица восьми этапов, коммиты,
      ограничения.
- [ ] T008 Живой Discord, реальные устройства, чистая Windows — **BLOCKED**.
- [ ] T009 Загрузка моделей на чистом профиле, установка без CUDA —
      **UNVERIFIED**.
