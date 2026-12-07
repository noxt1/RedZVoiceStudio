# Component Lifecycle — финальная runtime- и Setup-проверка (2026-12-07)

Статусы: PASS / FAIL / BLOCKED / UNVERIFIED. Зрелость: IMPLEMENTED · UNIT_TESTED ·
INTEGRATION_TESTED · RUNTIME_VERIFIED · GUI_VERIFIED · PACKAGE_VERIFIED.

## 1. Git

- Ветка `fix/audit-remediation-2026-12-07`; начальный HEAD этапа `e26a168`;
  конечный `64ba73f` (после сборки) / регрессия на `8c72368` + `64ba73f`.
- `main` = `9fc19e4` не изменён; push/merge не выполнялись.
- Коммиты этапа: `4fa5c1c` (kill-тест), `361f71c` (real-engine harness),
  `c326194` (N→N+4 harness), `05e7faa` (ALREADY_APPLIED), `8c72368`
  (честный REFUSED), `64ba73f` (build dir вне репозитория).

## 2. Настоящий RuntimeUpdater на существующем Engine Runtime

- Источник (read-only): `02-АРХИВ\Auraloom-previous\engine` (junction из
  `03-ТЕСТОВЫЙ-EXE\Auraloom\engine`): 55 558 файлов, 5 815 351 057 B,
  CPython 3.12.9, torch 2.11.0+cu128.
- Manifest поставляемого набора: 21 696 файлов, 5 196 259 789 B (digest `288a69be…`).
- Обновление: PASS (COMMITTED, старое дерево жило до COMMIT, staging очищен,
  health `import torch` exit 0, post-verify 0 missing/changed/extra).
- Отказ health → rollback: PASS, восстановлено 21 697 файлов, 0/0/0, сломанный
  файл вернул исходный SHA.
- Окно crash до COMMIT: PASS, recovery новым процессом восстановил previous,
  повторный recover — 0 действий (идемпотентно).
- IPC ping/pong: PASS (вне транзакции).
- Исходный движок не изменён: 60/60 выборочных SHA, digest, user-data snapshot.
- Пик на B:: 29,17 ГБ; минимум свободного 134,00 ГБ.

## 3. Последовательные N → N+4

PASS: чистая установка, Application, MT, Engine Runtime (реальный RuntimeUpdater),
групповое зависимое обновление, несовместимый api_contract (отказ до активации),
повреждённый файл (SHA-отказ + rollback), health failure (rollback), integration
failure (rollback), обновление после rollback, повреждённый journal.
FAIL и исправлено: повторное применение создавало вторую транзакцию (`05e7faa` —
теперь ALREADY_APPLIED); отказ до активации оставлял FAILED с ложным rollback
(`8c72368` — теперь REFUSED без изменения состояния).
Настройки/профиль и HF-sentinel сохранены во всех сценариях. Пик на B:: 8,96 ГБ.

## 4. Kill-тест (реальное завершение процесса)

PASS, 12 тестов, коммит `4fa5c1c`: процесс завершался извне в 11+ точках (STAGE,
VERIFY, PREPARE, ACTIVATE, после переключений app/engine, HEALTH, до COMMIT,
после COMMIT до очистки, ROLLBACK, RECOVERY). Recovery выполнялся новыми
процессами, проверены journal, активные каталоги, SHA всех файлов, отсутствие
частичной активации, идемпотентность и возможность нового обновления.
Остаточные дефекты: осиротевшее staged-дерево при kill между переименованиями в
rollback; устаревший реестр после аварии на переключении Application.

## 5. Единый механизм обновления

ЧАСТИЧНО. Установщик делегирует обновление в orchestrator, старая backup/restore
логика удалена; активация файлов по-прежнему выполняется установщиком как
актуатором. Скрытый альтернативный маршрут не подтверждён, но и не доказан
полностью.

## 6. GUI

- Unit-логика адаптера: PASS (`tests/test_installer_lifecycle.py`).
- Ручной прогон GUI: UNVERIFIED. Offscreen-запуск Setup выполнен при smoke-тесте.
- Известный инцидент smoke: Uninstall.exe удалил ярлык владельца в меню «Пуск»;
  ярлык восстановлен исполнителем.

## 7. Комплект

- ZIP64: `B:\Auraloom-BuildWork\build\Auraloom-Test-2026.12.10-rc5.13-8c72368.zip`
- Версия `2026.12.10-rc5.13`, build id `2026.12.10-rc5.13+88626958`.
- Размер 5 603 891 400 B (5,22 ГиБ); ZIP SHA-256
  `87ee26e312481f666e2a4dc0fa684250c5044c14e7b4f9d9f732be54ca44fe8d`.
- Setup.exe SHA `ad806068…b8419a`; app.zip `bab07695…b9f72`;
  engine.zip `9a3a0433…18ace`.
- Проверка: 16/16 PASS (SHA256SUMS, manifest, оба архива, testzip, версия,
  PE32+ x64 GUI, 9/9 lifecycle-модулей и 23/23 tools в фактическом app.zip,
  отсутствие HF cache/snapshots; 7 файлов с «весовыми» расширениями —
  необходимые runtime-данные, не модели).
- Гейты: `ci_release_gate` 4/4 PASS; `check_distribution` 8/8 PASS.
- Изолированный smoke: 20/20 PASS (установка, импорт torch, selftest, обновление
  через lifecycle с journal, удаление сохранило workspace). Обновление было
  в пределах одного комплекта, не кросс-версионное.

## 8. Диски и репозиторий

- C: 80,2 ГБ на старте этапа → 74,8 ГБ после (ниже порога 95,4 ГБ; снижение
  ~5,4 ГБ при сборке, заявленной на B:, требует отдельного выяснения).
- B: 152,75 ГБ на старте → 127,3 ГБ после (пик 29,17 ГБ в реальном тесте).
- Крупные артефакты в Git не добавлялись; итоговый размер репозитория не измерялся.

## 9. Остаточные ограничения

- Ручной GUI-прогон (отмена, ошибки, rollback, recovery) не выполнен.
- Кросс-версионное обновление через комплект не проверено.
- Inference ASR/MT/TTS E2E — UNVERIFIED (веса не загружались).
- Осиротевшее staged-дерево и устаревший реестр после аварии (см. §4).
- C: ниже политики хранения свободного места; причина снижения не установлена.
- Документация Component Lifecycle в README/ROADMAP ещё не синхронизирована.
