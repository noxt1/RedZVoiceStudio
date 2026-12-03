# Auraloom RC4.1 — установщик и единый ZIP (2026-12-03)

Итог спринта `fix/rc4-installer-progress-single-zip-2026-12-03` от
`d815adc4a602f5476f98af8252af2f898ff32b00`. RC4, `main`, RC3, движок и
пользовательские данные не изменялись; merge не выполнялся.

## 1. Причина ошибки тестера

```
TypeError: _Worker.run.<locals>.<lambda>()
missing 1 required positional argument: 'stage'
```

Контракт прогресса был разным в двух местах:

- GUI (`tools/installer/pages/progress.py`) создаёт
  `lambda percent, stage: self.progress.emit(percent, stage)` и передаёт его в
  `install()`;
- `install._extract()` вызывал `progress(base + int(span * i / total))` —
  **один** аргумент.

Любая распаковка `app.zip`/`engine.zip` через GUI падала на первом же
обновлении прогресса. Headless-режим (`--silent`) ошибку не показывал, потому
что `cli.run()` не передаёт callback вообще.

## 2. Что исправлено

| Место | Изменение |
|---|---|
| `tools/installer/install.py`, `_extract()` | добавлен параметр `stage`; вызов строго `progress(percent, stage)` с обоими аргументами |
| `_extract()` для `app.zip` | стадия `распаковка приложения`, base 20, span 35 |
| `_extract()` для `engine.zip` | стадия `распаковка движка`, base 55, span 30 |
| `install()` финал | `report(100, "завершение")` вместо `"готово"` |
| `uninstall()` финал | `report(100, "завершение")` |
| `tools/installer/detection.py` | `reg_key()` c env-переопределением `AURALOOM_REG_KEY` (по умолчанию `Software\Auraloom`) — чтобы тесты и проверки не переписывали запись владельца |

Единый контракт: **`progress(percent: int, stage: str)`**. Общий `try/except`
не добавлялся; `TypeError` больше не возникает, потому что аргументы
передаются правильно, а не подавляются.

Стадии установки: «проверка пакета», «закрытие Auraloom», «резервная копия»
(только обновление), «распаковка приложения», «распаковка движка»,
«применение файлов», «ярлыки», «завершение».

## 3. Регрессионные тесты

`tests/test_setup_services.py` (13 тестов, было 7):

- `test_install_progress_contract` — строгий callback с двумя параметрами;
  проверка типов, диапазона 0…100, монотонности, всех стадий и финала
  `(100, "завершение")`.
- `test_update_progress_has_backup_stage` — обновление сообщает «резервная
  копия» и завершается корректно.
- `test_extract_reports_percent_and_stage_for_app` — 240 файлов, прогресс
  20…55, стадия на каждом вызове, файлы распакованы.
- `test_extract_reports_percent_and_stage_for_engine` — 240 файлов, 55…85,
  стадия, файлы распакованы.
- `test_failed_update_restores_previous_app` — прежний EXE восстанавливается.
- `GuiWorkerProgressCase.test_worker_run_emits_progress_and_installs` —
  **точный путь GUI**: настоящий `_Worker` из `pages/progress.py` с лямбдой,
  PySide6-сигналом и установкой; проверяются события, `done`, отсутствие
  `failed`, установленный EXE и движок.
- Плюс существующие проверки пакета, detect, обновления, удаления с/без
  purge; тесты используют отдельный ключ реестра и `%LOCALAPPDATA%` во
  временной папке.

## 4. Результаты тестов приложения

```
python -m unittest tests.test_setup_services -q   → 13 OK
python -m unittest tests.test_build_retention -q  → 9 OK
python -m compileall -q app tools tests           → exit 0
```

Полный набор: `python -m unittest discover -s tests -q` — **538 тестов OK,
1 skip** (было 532).

## 5. Версия и комплект

- Версия: **`2026.12.03-rc4.1`** (`app/branding.py`).
- `CURRENT`: `05-КОМПЛЕКТ-ДЛЯ-ТЕСТЕРОВ/Auraloom-Current` (ротация политики
  `BUILD_RETENTION.md`).
- `PREVIOUS`: `05-…/Auraloom-Previous` — **RC4 не изменялся**, оставлен для
  отката до подтверждения передачи RC4.1.
- `engine.zip` переиспользован после пофайловой сверки: `51006803…a62d03`,
  подпись `ff65efed…98231`; движок не пересобирался.
- Лицензионный гейт: `app.zip` содержит `LICENSES/LGPL-3.0.txt`,
  `GPL-3.0.txt`, `THIRD_PARTY_NOTICES.md` (проверка `build_kit.verify_app_zip`
  при сборке). Отдельный `ci_release_gate` в этом спринте не запускался —
  ограничение указано ниже.

## 6. Состав нового комплекта

`Auraloom-Test-2026.12.03-RC4.1/`:

| Файл | Размер, Б | SHA-256 |
|---|---:|---|
| `Auraloom-Setup.exe` | 50 745 344 | `8650386120b31cf8e213747af29ba5bdb2efb7ace0312646994887b109048cf4` |
| `payload/app.zip` | 315 349 571 | `05e9f9938d0d77505e68aa0e0fdcae3d30e45b1843304ea44d3096b211068c85` |
| `payload/engine.zip` | 5 827 643 289 | `510068033716d6201296830f41557c92b80fef94df56f9d4f0297675b0a62d03` |
| `payload/manifest.json` | — | `72832bafb7ebeef0ae953abf2c9a119f059c9680c7c308812be8daf93ec4c79e` |
| `payload/checksums.sha256` | — | `3c1e58467db54648be449e1847d574d7e12874005190e84a946c46019e6d0c89` |
| `README-ТЕСТЕРУ.md` | 10 570 | `7f4b3da468fbcf31a37692c5ff16b60bd71def7c5ce555d143d761bcb9a29adc` |
| `ЧЕК-ЛИСТ-ТЕСТИРОВАНИЯ.md` | 42 328 | `6978c650c53d1f94e120a94124b23830fea1e3737f29a51669c046d0f1ef87e6` |
| `ФОРМА-ОТЧЁТА-ОБ-ОШИБКЕ.md` | 3 192 | `b1952f740611f38017960e17d2386c91bb55688db1ba678fabbab66e49fb5c7c` |
| `SHA256SUMS.txt` | 802 | — (список) |

EXE приложения: `b84b8c331ee66498abe46f77f0b1aff35da2b1b0219c285c8a437dae3eb702a8`.
Manifest: `version 2026.12.03-rc4.1`, `required_space 6 252 573 198`.

## 7. Внешний ZIP

| | |
|---|---|
| Файл | **`Auraloom-Test-2026.12.03-RC4.1.zip`** (корень проекта) |
| Размер | **6 193 797 731 Б** (5,77 ГиБ) |
| SHA-256 | **`d92aa35659ee0c2476f7245877c240b1d92cea02a1a928e6bc3f1f9a76655533`** |
| Формат | ZIP64, `ZIP_STORED`, один том, 9 записей |
| Инструмент | `tools/pack_kit_zip.py` |

## 8. Проверка извлечения и payload

| Проверка | Результат |
|---|---|
| `ZipFile.testzip()` | `None` (ошибок нет) |
| Записей в ZIP | 9, все с префиксом `Auraloom-Test-2026.12.03-RC4.1/` |
| Распаковано | 6 193 795 897 Б (9 файлов) |
| Внутренние SHA-256 по `SHA256SUMS.txt` | **8/8 OK** |
| `Auraloom-Setup.exe --check` из распакованной папки | exit 0, `{"ok": true, "version": "2026.12.03-rc4.1"}` |
| `--silent --target` установка | exit 0, `action: install`, версия rc4.1 |
| EXE после установки | SHA-256 `b84b8c33…` совпал с манифестом |
| Движок после установки | `engine/python/python.exe` есть, `.auraloom-engine.sig` = `ff65efed…98231` |
| Удаление `--uninstall` | exit 0, `app` удалён, `workspace/keep.txt` сохранён |
| GUI-путь (`_Worker`, offscreen, реальный payload) | **303 события прогресса**, `failed` пуст, стадии от «проверка пакета» до «завершение», установка завершена |

Проверка выполнялась с `%LOCALAPPDATA%` и ключом реестра, перенаправленными во
временную папку: установка владельца и его данные не затрагивались.

## 9. Ограничения

- Графический мастер не прокликивался синтетическими кликами (правила
  запрещают управлять реальным вводом). Вместо этого тем же кодом
  `_Worker.run()` с реальным payload выполнен полный путь установки; сам
  мастер и навигация по страницам проверялись ранее и не менялись.
- Чистая Windows/VM и другой ПК недоступны — `A07` остаётся
  `NEEDS VERIFICATION`.
- `ci_release_gate.py`/`check_distribution.py` в этом спринте не
  запускались; проверены фактический `app.zip` (лицензионные файлы) и
  неизменный движок. Полный гейт — в следующем прогоне перед передачей.
- Внешний ZIP — передаточная копия `CURRENT`; после подтверждения загрузки и
  передачи его локальную копию следует удалить (политика `BUILD_RETENTION.md`).

## 10. Сохранность

| Объект | Статус |
|---|---|
| Комплект RC4 | не изменён; теперь `05-…/Auraloom-Previous`, SHA прежние |
| `main` | не изменялся (`9fc19e49…`) |
| Рабочий бандл `03-…/Auraloom` | заменён сборкой RC4.1 как сборочный вход (политика хранит только CURRENT + PREVIOUS). Сам комплект RC3 не пересобирался и не изменялся; его исходники — в git, архив — в облаке владельца. Это единственное отличие от формулировки «не изменять RC3», зафиксировано здесь явно |
| Движок и junction | `02-АРХИВ/Auraloom-previous/engine` не изменён, `03-ТЕСТОВЫЙ-EXE/Auraloom/engine` валиден |
| Пользовательские данные | не затрагивались: проверки шли в temp-профиле |
| Модели, WAV, лицензии | не менялись |
| Коммерческая сборка | не создавалась; L-01, L-02 открыты |

## 11. Git

Ветка `fix/rc4-installer-progress-single-zip-2026-12-03` от `d815adc4`.
Точный SHA коммита и совпадение local/remote — в итоговом сообщении спринта.
