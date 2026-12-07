# Component Lifecycle Stabilization — отчёт 2026-12-07

Этап: стабилизация ядра, БЕЗ интеграции в GUI Setup и БЕЗ новой сборки.
Все данные — локальные проверки; реальное обновление пользовательской установки не выполнялось.

## A. Исходное состояние

- Ветка `fix/audit-remediation-2026-12-07`; HEAD на старте `fbfcb05`
  (`fbfcb052fa00658c9f32cc4d2ffee735b7646c47`); `main` `9fc19e4` не тронут.
- Расхождение «12 vs 13»: после `a5e532d` было 14 коммитов = 12 фикс-коммитов
  (13 пунктов плана: B1+B2 в одном коммите) + `b9fb429` + `fbfcb05`. Пересечений
  и потерянных изменений нет.
- Диски: C: 82,6 → 80,2 ГБ (ниже порога 95,4 ГБ; тяжёлые операции не выполнялись),
  B: 152,8 ГБ. Временные данные этапа — на B: (`B:\Auraloom-BuildWork\`, ~11 МБ).
- 13 модулей Component Lifecycle (~2044 строки), автотестов до этапа не было.

## B. health:import

- Traceback (до фикса): `ModuleNotFoundError: No module named 'numpy'` →
  `RuntimeError: health check failed: import: ...` → rollback PASS → RESTORED.
- Первопричина: `app/qtapp/app_state.py:447-450` запускал
  `mt_marian_integration.py` интерпретатором движка без `env=sp.engine_env()`
  (numpy/torch лежат в `engine/Lib/site-packages`, путь добавляет только
  `studio_paths.engine_env()`). Другие вызовы (`live_client.py:131`,
  `preflight.py:61`) окружение передают.
- Исправление: `app_state.py` + `env=sp.engine_env()`; регресс-тест
  `tests/test_component_update_env.py` (падает без фикса).
- Коммит `efce0ca`. Повторная проверка: 21 тест OK, compileall OK.
- Уточнение: из 6 диагностических ZIP 2 `failure-*` — ожидаемые контролируемые
  отказы, из 4 `success-*` три падали на импорте, один COMMITTED.

## C. Автоматические тесты

Добавлено 81 тест (64 + 17) в `tests/test_component_contracts.py`,
`test_component_manager.py`, `test_update_journal.py`,
`test_component_rollback.py`, `test_component_compatibility.py`,
`test_component_orchestrator.py`, `test_component_update_env.py`.
Проверяются реальные контракты: SHA-256 всех файлов, повреждённый реестр,
torn tail журнала, восстановление файлов rollback, границы активации и т.д.
Не покрыто: полный интеграционный цикл с реальным движком, GUI, отмена операции.

## D. Транзакционная матрица

Закрыто тестами ядра: повреждённый/неполный manifest, несовместимый компонент,
ошибка SHA, health FAIL, rollback после неудачи, повторный rollback,
незатронутые компоненты, идемпотентное чтение журнала после обрыва записи.
НЕ проверено фактически: принудительное завершение процесса посреди транзакции,
восстановление после перезагрузки до commit, недостаток места, полный
`DISCOVER → … → COMMIT` с реальными фа��лами Engine Runtime.

## E. Engine Runtime

В текущем installer резервирование Engine Runtime НЕ входит в backup/rollback
(`install.py:_backup` копирует `app/` и `install.json`; старый engine удаляется до
`os.replace`). Rollback Component Lifecycle теперь восстанавливает файлы и
проверяет SHA, но полный Engine Runtime в тестовой транзакции не участвовал.
Это остаётся главным техническим пробелом до интеграции.

## F. Подготовка к GUI

Карта: `B:\Auraloom-BuildWork\AURALOOM_GUI_SETUP_INTEGRATION_MAP_2026-12-07.md`.
Точка интеграции: `tools/installer/pages/progress.py::_Worker.run` через новый
адаптер `tools/installer/lifecycle_adapter.py`; `install.py` остаётся актуатором
файлов; сохранить контракт `progress(percent:int, stage:str)`.
Необходимо упаковать lifecycle-модули (`APP_TOOL_FILES`) и добавить
межпроцессную блокировку обновления.

## G. Документация

Обновлён `AI_HANDOFF.md` (лицензионный статус, коммит `fbfcb05`). Этот отчёт —
единственный новый документ этапа. Полная документация Component Lifecycle
(архитектура, manifest, журнал, recovery) пока не создана.

## H. Ресурсы

- C: 82,6 → 80,2 ГБ (снижение вызвано прогонами тестов/сборкой артефактов
  PyInstaller внутри репозитория, не этим этапом; тяжёлые операции не выполнялись).
- B: 152,8 ГБ; использовано этапом ~11 МБ (`Auraloom-BuildWork\health-import`,
  `tmp`, логи).
- Крупных артефактов в Git нет; новые ZIP/сборки не создавались.

## I. Git

Новые коммиты этапа: `efce0ca`, `1670fa8`, `7c6fac2`, `b9d0a72`, `3e2056b`,
`8a2cc49`, `43f4519`, `b6f2a17`, `72a494b`. Текущий HEAD — `72a494b`
(плюс этот документ отдельным коммитом). `main` не изменён, push/merge не выполнялись.

## Статусы

| Критерий | Статус |
|---|---|
| Причина health:import найдена и исправлена | PASS |
| Тесты всех модулей (unit) | PASS (80 тестов ядра) |
| Интеграционный тест полного цикла | FAIL — не сделан |
| Recovery после прерывания процесса | FAIL — не сделан |
| Покрытие Engine Runtime транзакцией | FAIL — не сделано |
| Нет ложного READY/COMMITTED | PASS по тестам ядра |
| Нет регрессий в общем наборе | PASS (853 OK, 1 skip) |
| Подготовка к упаковке lifecycle-модулей | FAIL — не сделано |
| API для будущей интеграции с GUI | PASS (карта интеграции) |
| AI_HANDOFF/ROADMAP обновлены | ЧАСТИЧНО (AI_HANDOFF; ROADMAP — нет) |
| C: не занят временными файлами этапа | PASS (всё на B:) |
| main не изменён, нет push/merge | PASS |
