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

