# Результаты проверок (2026-12-06)

Все команды выполнены в `01-ПРОЕКТ` на ветке
`fix/auraloom-model-free-graphical-tester-installer-2026-12-05`.

## Полный прогон unittest

```
python -m unittest discover -s tests -q
Ran 750 tests in 58.627s
OK (skipped=1)
```

`skip` — существующий пропуск проекта, не связан с этим аудитом.

## Компиляция и diff

```
python -m compileall -q app tools tests   → exit 0
git diff --check                          → exit 0
```

## Целевые прогоны

| Проверка | Команда | Результат |
|---|---|---|
| Установщик, ярлыки, деинсталлятор | `python -m unittest discover -s tests -p "test_installer_shortcuts.py"` | 9 тестов OK |
| Выбор HF-снапшота | `... -p "test_model_snapshot_selection.py"` | 7 тестов OK |
| Сервисы Setup | `... -p "test_setup_services.py"` | 13 тестов OK |
| Диагностика | `... -p "test_diagnostics.py"` | 28 тестов OK |
| Приватность | `... -p "test_privacy_allowlist.py"` | 5 тестов OK |

## Что проверяют новые тесты

- неполный снапшот новее полного не выбирается; `refs/main` на неполный —
  берётся другой полный; только неполный → `None` и объяснение «нет
  config.json»; `.incomplete` не считается весами; ES→RU — свой репозиторий;
- ярлык создаётся, читается обратно и ведёт ровно на установленный EXE;
  Desktop и «Пуск» независимы; старый `Пуск\Auraloom` удаляется;
- `Uninstall.exe` устанавливается, совпадает по SHA-256 и удаляется;
  реестр ссылается на существующий файл; workspace сохраняется; повторное
  удаление не падает; обрыв обновления не затирает целую копию; отдельный
  `uninstall_main` работает без payload;
- кадры traceback сохраняют имя файла и не содержат пути, речи и секретов.

## Изолированная установка и удаление

Реальные `Auraloom-Setup.exe` и `Uninstall.exe`, temp-каталог, подменённые
`LOCALAPPDATA`/`APPDATA`, тестовый ключ реестра, `--no-shortcuts`:

```
INSTALL_RC: 0
exe_sha_matches_manifest: true
engine_python: true
uninstaller_matches_kit: true
registry: UninstallString + QuietUninstallString (... --silent) + Display*
UNINSTALL_RC: 0
app_gone: true, engine_gone: true, uninstaller_gone: true,
install_json_gone: true, workspace_kept: true, target_empty: true
registry_after: removed
```

## Сборка и целостность

| Проверка | Результат |
|---|---|
| `sha256sum -c SHA256SUMS.txt` | 9/9 OK |
| `check_distribution.py --dist dist/Auraloom` | 8/8 PASS |
| `ci_release_gate.py --bundle dist/Auraloom` | 3/4; единственный FAIL — `steam-marker` (тестовый комплект не Steam-сборка), проверка не ослаблялась |
| `check_engine_licenses.py --engine dist/Auraloom/engine` | 141 пакет, 0 несовместимых, 7 `UNVERIFIED` (pre-existing), 0 запрещённых |
| Веса в `app.zip` | 3151 файл, 0 весов `.bin/.safetensors/...`; `xtts` — только `tools/xtts_clone.py` без весов |

SHA-256 артефактов — в `BUILD_MANIFEST.md`.

## Изоляция тестов

Тесты удаления подменяют каталоги ярлыков (`_desktop_dir`/`_start_menu_dir`)
на temp: `shortcuts.remove()` не трогает реальные ярлыки владельца. После
прогона 750 тестов ярлыки установленной копии остались на месте.

## Ограничения

- Автотесты не запускают микрофон, VB-CABLE, наушники и игру.
- GUI-мастер установщика и окно деинсталлятора вручную не проходились.
- Установка на основной ПК не выполнялась.
- Свежий диагностический ZIP из установленной сборки не собирался.
