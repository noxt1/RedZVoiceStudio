# RC3 — отчёт о сборке

- Дата: 2026-11-30
- Ветка: `work/auraloom-rc3-owner-feedback-2026-11-30`
- Версия: `2026.11.30-rc3` (прочитана из PYZ собранного EXE)
- Путь: `03-ТЕСТОВЫЙ-EXE-RC3/Auraloom/Auraloom.exe` (отдельная папка, RC1/RC2 не тронуты)
- Размер EXE: **197 576 730 Б**
- SHA-256: `25086d227cf565b04567e533c44773a6afc27c19c9296ee1d855404a62be1d68`
- SFX-установщик **не собирался** (по ТЗ).

## Состав

| Проверка | Результат |
|---|---|
| `tools/steam_package.py` | движок в бандле, 56 031 файл, 5,46 ГБ |
| `--verify` | torch (CUDA) 2.11.0+cu128 — True |
| Release Gate | **PASS 4/4** (apache-default, xtts-gate, steam-marker, no-xtts-weights; проверено 59 466 файлов) |
| XTTS-веса | нет |
| Пользовательские дубли / профили / `ui_settings.json` / `active_profile.txt` / `cpml_acceptance.json` / `*.log` | не найдены |
| Эталонные WAV | 18 + `manifest.json` в `_internal/voices/prompts` |
| Запуск (offscreen, временный `LOCALAPPDATA`) | процессы живы, workspace создан, падений в логе нет |

## Что проверено до сборки

- `python -m compileall app tools tests` — OK
- `python -m unittest discover -s tests -q` — **435 тестов, OK (skip 1)**
- `pyside6-qmllint -I app/qtapp/qml` для `VoicesPage.qml`, `HomePage.qml`,
  `ModelsPage.qml` — без ошибок (только штатные «Unqualified access»)
- `tests/qml_rc3_shots.py` — offscreen QML: тексты подсказок 1→2→3 и 17→18
  читаются из окна и меняются; скриншоты `shots/rc3/*.png`
- `tests/qml_rc3_shots.py` сохраняет также Home и карточку языкового пакета
  на 1366×768 и 1280×840

## Ограничения

- Визуальная проверка — offscreen-рендер (шрифты без кириллицы в этом
  окружении дают квадраты); реальный экран у владельца не смотрели.
- Микрофон, наушники, мониторинг и заглушение на слух — UNVERIFIED.
- Реальная загрузка языкового пакета на 2,3 ГБ не запускалась.
- Шумоподавление в тракт не включено (только отчёт и стенд).

## Поправка после контрольного аудита (2026-11-30)

Бандл выше собран на коммите `a9aa026`. После аудита в ветку добавлены
два небольших исправления и тесты (имя папки профиля; `CANCELLED` вместо
`ERROR` при отмене пакета) — **в этом EXE их нет**. Пересборка ONEDIR в
рамках контрольного прохода не выполнялась, чтобы не тратить время и не
перезаписывать артефакт; перед выдачей тестерам нужен новый прогон
`PyInstaller` + `steam_package.py` и новый SHA.

## Актуальная сборка с HEAD `37ecfc1` (2026-11-30, после аудита)

- Источник: `work/auraloom-rc3-owner-feedback-2026-11-30`,
  HEAD `37ecfc1583be464aaf3d1e23391918e29a8179ee`.
- Версия: `2026.11.30-rc3` (прочитана из PYZ собранного EXE).
- **Актуальный постоянный путь:** `03-ТЕСТОВЫЙ-EXE/Auraloom/Auraloom.exe`.
- **Единственный архив предыдущей:** `02-АРХИВ/Auraloom-previous/`
  (сборка `a9aa026`, EXE SHA-256 `25086d2…be1d68`, 197 576 730 Б).
- Размер EXE: **197 576 982 Б**.
- SHA-256: `235d16fa3ac355ed4bc05991664e14c0ca407cf721bc8724f0e9974312cc89cc`.
- Сборка: `PyInstaller --noconfirm --distpath ../03-ТЕСТОВЫЙ-EXE/.Auraloom-staging app/auraloom_steam.spec`,
  затем проверка и ротация (staging → `Auraloom`, прежняя версия → архив).
- Движок: junction `engine/` → `02-АРХИВ/Auraloom-previous/engine`,
  56 031 файл, 5.46 ГБ, копия 5,46 ГБ не создавалась.
  `--verify`: torch 2.11.0+cu128, CUDA **True**.
  Примечание: `steam_package.py --link` с относительными путями/кириллицей
  падает; junction создан `cmd /c mklink /J` с абсолютными путями.
- Release Gate: **PASS 4/4** (apache-default, xtts-gate, steam-marker,
  no-xtts-weights; 59 466 файлов), XTTS-весов нет, 18 эталонных WAV.
- Изолированный запуск (offscreen, временный `LOCALAPPDATA`): процесс жив
  через 50 с, workspace создан, `error_*.txt` нет; процессы завершены.
- `tools/live_translate.py`, SHA-256 `9703c140…4d391d9` совпадает у
  источника, `_internal/tools/live_translate.py` и
  `workspace/tools/live_translate.py` изолированного профиля.
- Перед сборкой: `compileall` OK, **441 тест OK (skip 1)**, `qmllint` для
  Home/Voices/Models без ошибок (только штатные «Unqualified access»).
- Ограничения: сборка локальная, не переносимая (junction на архив);
  физические сценарии (микрофон, наушники, загрузка 2,3 ГБ) не проверялись;
  SFX-установщик не собирался. ONEDIR из истории `a9aa026` выше сохранён
  как историческая запись и физически лежит в архиве.

## Быстрые клавиши: сборка `052ffe0` (2026-11-30)

Проверки: `compileall` OK, **449 тестов OK (skip 1)** (8 новых с подменой
`GlobalHotkeys`), `qmllint` SettingsPage без ошибок, offscreen-проба
`tests/qml_hotkeys_shots.py` — три состояния pill и скриншоты
`shots/hotkeys/*.png`.

### Основная тестовая сборка

| | |
|---|---|
| Путь | `03-ТЕСТОВЫЙ-EXE/Auraloom/Auraloom.exe` |
| Исходный commit | `052ffe0` (поверх `a31e052`) |
| Версия | `2026.11.30-rc3` (из PYZ) |
| Размер | **197 579 214 Б** |
| SHA-256 | `294d6fbfd798b1f58cd930dc995ec9fd36e6dce573e51b1e54eb9080daca249a` |
| Движок | junction → `02-АРХИВ/Auraloom-previous/engine`, 56 031 файл, 5.46 ГБ; `--verify`: torch 2.11.0+cu128, CUDA True |
| Release Gate | **PASS 4/4** |
| QML/Python в бандле | `hotkeysStatusPill`/«БЫСТРЫЕ КЛАВИШИ» есть в `_internal/qtapp/qml/pages/SettingsPage.qml`; в PYZ `qtapp.app_state` есть `hotkeys_pref`, `hotkeyStatus`, `_hotkeys_error` |
| `live_translate.py` | `9703c14…4d391d9` — совпадает источник / `_internal/tools` |
| Изолированный запуск | PASS: offscreen + временный `LOCALAPPDATA`, жив через 50 с, workspace создан, crash-файлов нет |
| Предыдущая сборка | `02-АРХИВ/Auraloom-previous/Auraloom.exe` — `235d16fa…cc89cc`; её `engine/` не перемещался |

### Установщик для тестеров

| | |
|---|---|
| Путь | `04-СБОРКИ-ДЛЯ-ТЕСТЕРОВ/Auraloom-Setup-Beta.exe` |
| Размер | **6 561 650 592 Б** |
| SHA-256 | `dc4791ac0b4f458e5aee422a871d0ce61836f799a856cba5ba375fc701639340` |
| EXE внутри | `294d6fbf…a249a` (совпадает с основной сборкой и `checksums.json`) |
| Payload | `payload/app` 3 435 файлов, `payload/engine` 56 031 файл (hardlink на реальные файлы архива, junction в payload не попадает) |
| Gate | PASS 4/4 по `payload/app` (3 435 файлов) |
| Распаковка/установка | PASS: SFX распакован во временную папку, `setup.exe --silent` поставил в temp-target, SHA установленного EXE совпал, `engine/python` на месте |
| Удаление | PASS: `Uninstall.exe` удалил приложение, `workspace/profile.keep` сохранён |
| Свежесть | SFX собран в `*.tmp`, проверен и только потом атомарно заменён; `--check` после ротации: PASS |

Ограничения: сборка локальная и не переносимая (активная сборка ссылается
на движок архива); реальное нажатие хоткея и глобальная регистрация на
живой Windows-сессии не проверялись в этом проходе — только подмена
`GlobalHotkeys`; физический аудиотракт и загрузка пакетов не проверялись.

## 2026-12-01: комплект Setup/Update/Uninstall (коммит `e039470`)

Собрано из HEAD `e039470`; в `app.zip` — новый EXE `65074f4b…ff17`, PYZ
содержит `LiveEngine._capture_rates`, `tools/live_translate.py` — маршрут
`[pipeline]` и пропуск `same_lang`.

| Артефакт | Размер | SHA-256 |
|---|---|---|
| `05-КОМПЛЕКТ-ДЛЯ-ТЕСТЕРОВ/Auraloom-RC3/Auraloom-Setup.exe` | 50 745 271 | `633d44d988a3340211e0aa0bc10fe87611fb44e277612b4840ea8442864bb6b5` |
| `payload/app.zip` | 680 012 257 | `e2bb83f3adefed5257b0895912518c1c8e3ff064f9cd11822338f70e6cc14e10` |
| `payload/engine.zip` | 5 874 220 325 | `f56cd9e8ee91f8e81d3fa2415f174c6e4163a8cf527af9fe4a6eef173a671b31` |
| `payload/manifest.json` | 646 | `aa9cec235fb1e0f83401aa4ab02936e13cfa5b3fbafdb1219eb7cabb37a0e6cf` |
| `Auraloom-RC3-Setup.zip` (комплект целиком) | 6 604 982 557 | `7a016e400de25f67b4f886e83f8e0efd699a2774b79056037d3c59c6d8b349d0` |

Setup.exe: PE32+ (x64), Windows GUI subsystem (2) — без консольного окна.
Тесты: 459 OK (skip 1). `tools/kit_smoke.py`: 15/15 PASS — check, clean
install в путь с кириллицей, SHA установленного EXE, движок, update с
сохранением данных, uninstall (данные сохранены), purge по явному флагу,
повреждённый и отсутствующий payload. GUI offscreen загружается, скриншоты
`shots/setup_welcome.png`/`setup_detect.png`; кириллица в offscreen не
рисуется (нет системных шрифтов в плагине) — на живом экране UNVERIFIED.

Ограничения: реальные аудиоустройства и второй Windows-PC недоступны;
sample-rate fallback проверен unit-тестом, не физически; модели и их
скачивание в этом спринте не переделывались.


## Комплект для тестера `d9420ed` (2026-12-01)

Собран из бандла `03-ТЕСТОВЫЙ-EXE/Auraloom-d9420ed` в
`05-КОМПЛЕКТ-ДЛЯ-ТЕСТЕРОВ/Auraloom-RC3-d9420ed`; прежние комплекты
(`Auraloom-RC3`, `Auraloom-RC3-Setup.zip`) не тронуты. (Комплекты и каталог
`Auraloom-d9420ed` удалены 03.12 как устаревшие/дублирующие; RC3 остаётся в
`03-ТЕСТОВЫЙ-EXE/Auraloom`. См. `BUILD_RETENTION.md`.)

| Файл | Размер, Б | SHA-256 |
|---|---|---|
| `Auraloom-RC3-d9420ed-Setup.zip` | 6 605 012 181 | `a731d6fa00337ebb38e00d4b63700fc099846265ee1ea117c2ed5628764e5d53` |
| `Auraloom-Setup.exe` | 50 743 593 | `2ba0c56c5c251c1a8b483a6c6b91970bbb79a84170fa0a6c1fa1f88ae8e3d123` |
| `README-ТЕСТЕРУ.txt` | 10 000 | `f92c88a5ff33e7a6b1574c2baeea8da212900d45ca06460373c35207cf97b227` |
| `payload/app.zip` | 680 036 364 | `20b8b504ce6fbbe774926c1471b549617bb61dab1eac3044af500b4e4ccf97d8` |
| `payload/engine.zip` | 5 874 220 325 | `f56cd9e8ee91f8e81d3fa2415f174c6e4163a8cf527af9fe4a6eef173a671b31` |
| `payload/manifest.json` | 646 | `d530d70faa0d011e9340953a4e4c00e28640ab8762f6aa7276a72b7a06595ec4` |

- EXE `Auraloom.exe` внутри `app.zip`: 197 620 170 Б, SHA-256
  `221c5484da8f77a4d44c7be0ff084ea052b7afbf6be89a72cb2838376f8e727a`
  (совпадает с бандлом `d9420ed`, проверено `kit_smoke` после установки).
- Версия в манифесте: `2026.11.30-rc3`, `required_space` 6,2 ГБ.
- Движок: `--reuse-engine` без повторной упаковки; сверка пофайловая
  (56 031 файл, путь + размер + CRC32), SHA-256 архива и подпись движка
  `ff65efed…` совпали с предыдущим комплектом.
- `kit_smoke`: **PASS 15/15** — `--check`, чистая установка, SHA
  установленного EXE, наличие движка, обновление с сохранением данных,
  удаление с сохранением и с очисткой данных, отказ на повреждённом
  payload и на Setup без payload.
- ZIP: 6 записей, `testzip()` без ошибок.
- Ограничения: GUI-мастер Setup кликами не проверялся (только тихий режим и
  `--check`); чистая установка выполнена во временной папке с изолированным
  `LOCALAPPDATA`, не в Windows Sandbox/VM; bundled-моделей в комплекте нет
  (весов в `app.zip`/`engine.zip` — 0 файлов), поэтому обнаружение моделей
  проверяется вручную по `README-ТЕСТЕРУ.txt`, раздел B.
