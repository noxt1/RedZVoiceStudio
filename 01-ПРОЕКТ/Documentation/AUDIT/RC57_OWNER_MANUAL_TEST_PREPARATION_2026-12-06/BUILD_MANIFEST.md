# Манифест сборки RC5.7 (2026-12-06)

## Исходники

| Параметр | Значение |
|---|---|
| Ветка | `fix/auraloom-model-free-graphical-tester-installer-2026-12-05` |
| Исходный commit | `39a49ca9c9b56b3ca154a564604184cf56976106` |
| Commit подготовки | HEAD этой ветки после коммита с этим отчётом (`git log -1`) |
| Версия | `2026.12.04-rc5.7` (`app/branding.py`) |
| Дата сборки | 2026-12-06, 12:16–12:18 (локальное время) |
| `main` | `9fc19e494c0b03758f12fd04cb092099884f1f98` — не изменялся |

Сборка: `python -m PyInstaller --clean --noconfirm app/auraloom.spec`, затем
`python tools/build_kit.py --bundle dist/Auraloom --reuse-engine
"../05-КОМПЛЕКТ-ДЛЯ-ТЕСТЕРОВ/Auraloom-Current" --ephemeral <temp>`.
Комплект перенесён в `05-КОМПЛЕКТ-ДЛЯ-ТЕСТЕРОВ/Auraloom-Owner-Test/`.

> `Auraloom-Current` и `Auraloom-Previous` **не ротировались**: по условиям
> задания старые комплекты не удаляются. Новый комплект лежит отдельным
> каталогом (не версионным и без даты в имени).

## Артефакты и SHA-256

| Файл | Размер, Б | SHA-256 |
|---|---|---|
| `Auraloom-Setup.exe` | 50 878 036 | `b9049e7886cceb7b337d366dc29917758f9e7ccefe34df8fcef2296479df622c` |
| `Uninstall.exe` | 50 852 643 | `a801c3a2468d38596c87165dc0c065020046c1d1671467d9330c75974f0454fc` |
| `payload/app.zip` | 314 605 581 | `5742bffac945a1e27d9adad5cd58c50fcbd26ef66f7b9069dec7b23332ba9375` |
| `payload/engine.zip` | 5 200 611 909 | `9a3a0433fd4d3b39a25f3d1ab7d2a1fc556c614b5fffcf63c2814ad197218ace` |
| `payload/manifest.json` | 648 | `5af0dceed04e297f91bf6e472058186fb57c77f2aca7691dd177e6085265cad2` |
| `Auraloom.exe` (в app.zip) | 91 028 852 | `67e3e3b58f15382c2ffc4357216e46fb42955cb2ddd532dce10931151aa25119` |

`engine.zip` побайтово совпадает с проверенным архивом
`Auraloom-Current` (тот же SHA-256) и сверен пофайлово (21696 файлов,
CRC32 каждого файла, 4.84 ГиБ распакованных).

Состав: `app.zip` — 3151 файл (~299 МБ), `engine.zip` — 21696 файлов.
Весов моделей в комплекте нет: в `app.zip` 0 файлов
`.safetensors/.bin/.pth/.ckpt/.onnx/.h5`; `xtts` встречается только как
исторический инструментальный модуль `tools/xtts_clone.py` без весов.

## Проверки комплекта

| Проверка | Команда | Результат |
|---|---|---|
| Целостность списка | `sha256sum -c SHA256SUMS.txt` | 9/9 OK |
| Release Gate | `python tools/ci_release_gate.py --bundle dist/Auraloom` | 3/4: `apache-default`, `xtts-gate`, `no-xtts-weights` PASS; `steam-marker` FAIL — маркер коммерческой Steam-сборки в тестовый комплект не кладётся (проверка не ослаблялась) |
| Распространение | `python tools/check_distribution.py --dist dist/Auraloom` | 8/8 PASS (Qt GPLv3-only, piper, XTTS-веса, VB-CABLE, notices, models-matrix, pinned-downloads, checksums) |
| Лицензии движка | `python tools/check_engine_licenses.py --engine dist/Auraloom/engine` | 141 пакет, 0 несовместимых, 7 `UNVERIFIED` (pre-existing), 0 запрещённых |

## Изолированная установка и удаление

Выполнено реальными `Auraloom-Setup.exe` и `Uninstall.exe` в temp, с
подменёнными `LOCALAPPDATA`, `APPDATA` и тестовым ключом реестра; основной
ПК и рабочая установка не затрагивались.

- установка: `rc=0`, `Auraloom.exe` совпал с манифестом, `engine/python`
  есть, `Uninstall.exe` установлен и совпал с файлом комплекта;
- реестр: `InstallDir`, `Version`, `DisplayName`, `DisplayVersion`,
  `Publisher`, `DisplayIcon`, `InstallLocation`, `NoModify`, `NoRepair`,
  `UninstallString`, `QuietUninstallString` (`... --silent`);
- удаление: `rc=0`, `app/` и `engine/` удалены, `Uninstall.exe` и
  `install.json` удалены, ключ реестра удалён, workspace с тестовым файлом
  сохранён, каталог установки пуст.

## Ограничения

- Установка на основной ПК не выполнялась.
- `steam-marker` не PASS в тестовом комплекте — это ожидаемое состояние
  не-Steam сборки, а не регресс.
- Реальные микрофон, VB-CABLE и аудиовыход не проверялись.
