# Component Lifecycle ↔ GUI Setup — отчёт об интеграции 2026-12-07

Статусы: PASS / FAIL / BLOCKED / UNVERIFIED.
Отметки зрелости: IMPLEMENTED · UNIT_TESTED · INTEGRATION_TESTED · RUNTIME_VERIFIED · GUI_VERIFIED · PACKAGE_VERIFIED.

## 1. Git

| | |
|---|---|
| Ветка | `fix/audit-remediation-2026-12-07` |
| Начальный HEAD этапа | `b41fa12` |
| Конечный HEAD | `da76a05` |
| `main` | `9fc19e4` — не изменён |
| push / merge | не выполнялись |
| Коммиты этапа | `854132c`, `9aed517`, `b5a3760`, `da76a05` |

## 2. Результаты направлений

| Направление | Коммит | Итог |
|---|---|---|
| C — интеграция в существующий GUI Setup | `854132c` | PASS (UNIT_TESTED, GUI сигналы) |
| A — api_contract | `9aed517` | PASS (UNIT_TESTED) |
| B — Engine Runtime как компонент | `b5a3760` | PASS на fake-деревьях (INTEGRATION_TESTED); реальный движок UNVERIFIED |
| Интеграция A+B+C | `da76a05` | PASS (UNIT_TESTED + INTEGRATION_TESTED на малых деревьях) |

## 3. Изменённые файлы (по отчётам исполнителей)

- Новые: `tools/component_runtime.py`, `tools/installer/lifecycle_adapter.py`,
  `tools/installer/update_lock.py`, `tests/test_component_runtime.py`,
  `tests/test_installer_lifecycle.py`, `tests/test_component_lifecycle_integration.py`.
- Изменены: `component_orchestrator.py`, `component_compatibility.py`,
  `tools/installer/{install.py,pages/progress.py,wizard.py,cli.py,uninstall_main.py}`,
  `tools/packaging_rules.py`, `tools/build_kit.py`.

## 4. Семантика api_contract

- Причина отключения: сравнивались версия интерфейса кандидата и версия зависимости
  (не правило совместимости); поля «что кандидат требует от зависимости» не было.
- Контракт: provided = `metadata.api_contract_version` (semver) или legacy
  `api_contract:int` = MAJOR.0.0 (миграция); required = `metadata.required_api_contracts[dep_id]`,
  обязательно для каждой `required_components`; плюс диапазон версии зависимости.
- Fail-closed: отсутствие поля, неизвестная/невалидная версия, пустой диапазон,
  запись для необязательного компонента → `ok=False`. Валидатор чистый, до активации.

## 5. Единая архитектура обновления

GUI Setup = интерфейс и актуатор файлов; Component Lifecycle = план, manifest, SHA,
совместимость, staging, prepare, activate, health, integration, commit, rollback,
journal, recovery. `LifecycleAdapter.run()` оборачивает `UpdateOrchestrator`,
маппит стадии на `progress(percent:int, stage:str)`, 100% только после COMMITTED,
ошибки → существующий `InstallError`/failed-путь, `CancelToken` (до ACTIVATE —
удалить staging; после — контролируемое восстановление), `UpdateLock` (O_EXCL,
PID/token, stale-PID recovery).

## 6. Устранение дублирования

`_backup`/`_restore` удалены из `install.py`; путь обновления делегирован
orchestrator; `install.py` остаётся актуатором (распаковка, замена каталогов,
ярлыки, install.json). Чистая установка, удаление и обнаружение не менялись.
Остаток: активация выполняется установщиком (platform actuator не реализован).

## 7. Engine Runtime

`component_runtime.py`: manifest по всем поставляемым файлам (путь, размер,
SHA-256, компонент, ревизия, критичность, исключение), `RuntimeUpdater.identify/
verify/apply/recover`, staging на том же томе, активация переименованием каталога,
предыдущий каталог сохраняется до COMMIT, rollback с побайтовой проверкой,
recovery окна «переключено, но не зафиксировано» идемпотентен, пользовательские
данные (модели, HF-кэш, профили, настройки) вне runtime root, junction-побег отклоняется.
Ограничения: реальный 5 ГБ движок не копировался и не обновлялся; IPC ping
передаёт вызывающий; >MAX_PATH, антивирусные блокировки — известные ограничения.

## 8. Тесты

`python -m unittest discover -s tests -q` → **913 tests OK, 1 skip, exit 0**
(`compileall` exit 0, `git diff --check` exit 0). Прирост относительно начала этапа:
+60 тестов (853 → 913).

## 9. Матрица последовательных обновлений N → N+4

FAIL / не выполнялась: нет реального комплекта и реального Engine Runtime в
транзакции; проверены один полный цикл, отказ с rollback и симулированный crash.

## 10. Ограничения

| Критерий | Статус |
|---|---|
| api_contract восстановлен | PASS (UNIT_TESTED) |
| Полный цикл на реальных файлах | PASS на малых деревьях (INTEGRATION_TESTED); реальный движок UNVERIFIED |
| Engine Runtime в транзакции | PASS (адаптер, fake trees); реальный движок UNVERIFIED |
| Rollback реальных файлов | PASS на fake trees |
| Recovery после принудительного kill процесса | FAIL — проверена только симуляция маркера |
| GUI вызывает lifecycle API | PASS (UNIT_TESTED); ручной прогон GUI UNVERIFIED |
| Две системы обновления устранены | ЧАСТИЧНО (backup/restore удалены; активация остаётся у установщика) |
| Lifecycle-модули в упаковке | PASS (тест правил и search-path); фактическая сборка не запускалась |
| Последовательные N→N+4 | FAIL — не выполнялись |
| Штатный Release Gate | UNVERIFIED — не запускался на этом этапе |
| Единый TEST-комплект | BLOCKED — критерии выше не выполнены; ZIP не собирался |
| Модельные веса в поставке | PASS по политике (сборка не создавалась) |
| main не изменён, нет push/merge | PASS |
| Документация обновлена | ЧАСТИЧНО (AI_HANDOFF ранее; ROADMAP и каноничная документация lifecycle не обновлены) |

## 11. Следующие шаги

1. Реальный прогон Engine Runtime через `RuntimeUpdater` на существующем движке
   (без второй копии; на B: при необходимости staging).
2. Реальные последовательные сценарии N → N+4 на изолированной установке.
3. Принудительное kill-тестирование recovery на тестовом процессе.
4. Ручной прогон GUI Setup.
5. Штатный Release Gate и сборка одного ZIP64 на B:.
6. Обновление ROADMAP и каноничной документации Component Lifecycle.
