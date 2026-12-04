# Бета-установщик Auraloom

## 2026-12-01: GUI Setup вместо SFX

Старый `Auraloom-Setup-Beta.exe` был 7-Zip SFX: PE32-заглушка 7z.sfx и
6,56 ГБ данных внутри одного PE. На втором ПК Windows отказалась его
запускать; причина в отчёте не подтверждена, но формат (32-битная
SFX-заглушка + гигантский единый файл) для x64-поставки не годится.

Новый комплект:

```
Auraloom-Setup.exe        PyInstaller onefile, x64 GUI, без консоли
payload/manifest.json     версия, размеры, SHA-256, подпись движка
payload/app.zip           app/ (Auraloom.exe + _internal), ZIP64
payload/engine.zip        engine/ (python + site-packages), ZIP64
payload/checksums.sha256  SHA-256 архивов
README-ТЕСТЕРУ.txt
```

Установщик (`tools/installer/`): `main.py`, `wizard.py`, `theme.py`,
`pages/*`, `detection.py`, `payload.py`, `install.py`, `shortcuts.py`,
`cli.py`. Detection — HKCU\Software\Auraloom + известные пути. Установка
идёт в staging, затем атомарная замена `app/`; движок пропускается, если
его подпись совпадает. Перед обновлением — backup `app/`; при ошибке —
откат. `install.json` хранит версию, SHA EXE, подпись движка и путь данных.

Сборка: `python tools/build_kit.py`; проверка: `python tools/kit_smoke.py`.
Тихий режим: `--silent --target DIR [--update|--uninstall|--purge-data]`.

Релизный комплект всегда собирается в `05-…/.Auraloom-staging`, проверяется
и ротируется в `CURRENT`/`PREVIOUS`; флагов `--staging`/`--out` больше нет.
Локально живут только две версии; правила и команды — `BUILD_RETENTION.md`.

Если движок в бандле не менялся, 5,8 ГБ можно не упаковывать заново:

```bat
python tools\build_kit.py --bundle "..\03-ТЕСТОВЫЙ-EXE\Auraloom" ^
    --reuse-engine "..\05-КОМПЛЕКТ-ДЛЯ-ТЕСТЕРОВ\Auraloom-Current"
```

`--reuse-engine` берёт `payload\engine.zip` предыдущего комплекта только
после проверки: SHA-256 архива совпадает с его `manifest.json`, каждый из
56 031 файла совпадает с движком бандла по пути, размеру и **CRC32**, лишних
или недостающих файлов нет, подпись движка (`python.exe` + `torch/version.py`)
та же. При любом расхождении сборка останавливается, а не подставляет
«похожий» архив. EXE и `app.zip` всегда берутся из переданного `--bundle`,
поэтому в манифест попадает EXE новой сборки.

### Старый SFX (история)

## Steam-бандл: движок лежит рядом с Auraloom.exe

Steam-депот собирается двумя шагами; движок обязателен — без него на чистой
машине приложение открывается, но переводить нечем.

```bat
python -m PyInstaller --clean --noconfirm --distpath ..\03-ТЕСТОВЫЙ-EXE ^
    app\auraloom_steam.spec
python tools\steam_package.py            :: копирует движок в бандл
python tools\steam_package.py --verify   :: проверяет, что движок запускается
```

Что делает `tools/steam_package.py`:

1. берёт движок из `%LOCALAPPDATA%\Auraloom\engine` (или `--engine-src`);
2. если это venv (есть `pyvenv.cfg`), переносит сам интерпретатор в
   `engine\python` и оставляет пакеты в `engine\Lib\site-packages` — venv с
   абсолютным путём к `Python312` на чужой машине не запускается;
3. проверяет `import torch` и печатает версию/CUDA; при ошибке — код 5.

Раскладка бандла после запуска:

```
Auraloom.exe              приложение
_internal/                PyInstaller ONEDIR + tools + steam_release.flag
engine/python/python.exe  портативный Python 3.12.9
engine/Lib/site-packages  torch 2.11.0+cu128, coqui-tts, faster-whisper, …
```

Приложение ищет движок сначала рядом с EXE (`sp.engine_dir()`), потом в
`%LOCALAPPDATA%`; `sp.engine_env()` кладёт `engine\Lib\site-packages` в
`PYTHONPATH`. Веса моделей в бандл не входят: их скачивает мастер первого
запуска (или страница «Модели»).

Проверено на этой машине: бандл 5.46 ГБ (56 031 файл движка), `import torch`
→ `2.11.0+cu128 True`, чистый профиль (`LOCALAPPDATA` во временной папке)
доходит до READY за ~16 с, `ci_release_gate.py` — PASS 4/4.

Сборка 2026-11-30, ветка `work/auraloom-rc3-owner-feedback-2026-11-30`,
коммит `052ffe0`; EXE внутри — `294d6fbfd798b1f58cd930dc995ec9fd36e6dce573e51b1e54eb9080daca249a`.

## Артефакт

| | |
|---|---|
| Файл | `04-СБОРКИ-ДЛЯ-ТЕСТЕРОВ/Auraloom-Setup-Beta.exe` |
| Размер | 6 561 650 592 Б (6,11 ГиБ) |
| SHA-256 | `dc4791ac0b4f458e5aee422a871d0ce61836f799a856cba5ba375fc701639340` |
| Формат | 7-Zip SFX (self-extracting), внутри `setup.exe`, `app/`, `engine/` |

Установщик не требует Python, PyTorch, Coqui TTS или прав администратора.

## Что внутри

```
setup.exe                 ядро установщика (PyInstaller, ~9,8 МБ)
Uninstall.exe             удаление (профили сохраняются)
checksums.json            SHA-256 app/Auraloom.exe, setup.exe, Uninstall.exe
README_BETA.txt           инструкция тестировщику
app/Auraloom.exe          приложение (199 371 974 Б)
engine/python/            портативный Python 3.12.9
engine/Lib/site-packages/ torch 2.11.0+cu128, coqui-tts, qwen-tts,
                          transformers, faster-whisper и зависимости
config.txt                конфигурация SFX (RunProgram="setup.exe")
```

Моделей в архиве нет (см. ниже).

## Что делает установщик

1. Проверяет наличие `app/Auraloom.exe` и `engine/python/python.exe`.
2. Сверяет SHA-256 приложения с `checksums.json`; при расхождении
   останавливается с понятной ошибкой.
3. Проверяет свободное место (~7 ГБ).
4. Закрывает запущенный Auraloom.
5. Копирует `app` и `engine` в `%LOCALAPPDATA%\Auraloom`
   (или в `--target`), не трогая `workspace`.
6. Кладёт `Uninstall.exe`, `install.json` (версия, число файлов, SHA).
7. Создаёт ярлыки на рабочем столе и в меню Пуск, плюс «Удалить Auraloom».

Флаги: `--silent`, `--target=ПАПКА`, `--no-shortcut`.

## Обновление и удаление

- Повторная установка заменяет `app` и `engine`; `workspace` (профили,
  настройки, записи, логи) не изменяется.
- `Uninstall.exe` удаляет `app`, `engine`, ярлыки и `install.json`,
  оставляя `workspace`.
- `Uninstall.exe --purge` удаляет и `workspace`.

## Модели и лицензии

Веса не включены:

- TTS по умолчанию — Apache-2.0: ZONOS3-Mini (дефолт релиза), Qwen3-TTS
  0.6B/1.7B, MOSS. Их можно распространять; качаются приложением.
- XTTS-v2 — Coqui Public Model License: распространение весов ограничено,
  движок опционален и заблокирован до отдельного принятия CPML в карточке
  модели. Без принятия XTTS нельзя ни выбрать, ни скачать, ни загрузить.

Приложение показывает карточку модели, лицензию и прогресс. Автоматической
загрузки при старте нет.

Steam-профиль собирается как `app/auraloom_steam.spec`; он кладёт маркер
`steam_release.flag` и использует Apache-дефолт. XTTS-веса в бандл не
входят.

VB-CABLE в установщик не входит: официальный источник
<https://vb-audio.com/Cable/>, установка — действие пользователя.

## Как собрать

Одна команда из корня `01-ПРОЕКТ` (спецификация —
`specs/005-reproducible-tester-installer`):

```bash
python tools/build_installer.py --install-test
```

Скрипт делает всё по порядку и падает на первой ошибке, не портя прежний
артефакт:

1. PyInstaller ONEDIR по `app/auraloom_steam.spec` → `03-ТЕСТОВЫЙ-EXE/Auraloom`.
2. `tools/steam_package.py` + `--verify` (торч/CUDA в портативном Python).
3. `setup.exe` и `Uninstall.exe` (PyInstaller onefile).
4. Payload: `app/` — жёсткими ссылками, `engine/` — переименованием, без
   второй копии 5,5 ГБ.
5. `checksums.json`, релизный гейт по payload (маркер Steam, нет весов XTTS).
6. SFX во временный файл; после проверки — подмена
   `04-СБОРКИ-ДЛЯ-ТЕСТЕРОВ/Auraloom-Setup-Beta.exe`.
7. Свежесть доказывается: `app/Auraloom.exe` извлекается из готового SFX, его
   SHA-256 сравнивается с только что собранным.
8. `--install-test`: распаковка, установка в temp, SHA установленного exe,
   `Uninstall.exe` удаляет программу и сохраняет `workspace`.

Другие режимы:

```bash
python tools/build_installer.py --check        # проверить бандл и SFX без сборки
python tools/build_installer.py --no-build     # payload+SFX из готового бандла
```

`--check` намеренно падает, если SFX собран из другого exe: именно так 28.11
обнаружилось, что тестерам уехала сборка от 24.11.

Проверки, которые скрипт делает сам: нет `7z.exe`/`7z.sfx`, меньше 25 ГБ
свободного места, нет `engine/python/python.exe` или `torch`, непустой
`engine/python/Lib/site-packages` (две копии пакетов), отсутствие обязательных
файлов в архиве.

## Проверено

- SFX собран (6 065 953 059 Б), `7z x` распаковывает `app`, `engine`,
  `setup.exe`, `Uninstall.exe`, `checksums.json`.
- `setup.exe --silent --target=… --no-shortcut`: установлено 39 022 файла,
  `install.json` записан, SHA-256 `Auraloom.exe` совпал.
- Портативный `engine/python/python.exe` с `-s` импортирует `torch`, `TTS`,
  `qwen_tts`, `transformers` без системного Python: `PORTABLE_OK 3.12.9
  2.11.0+cu128 True`.
- `Uninstall.exe --silent`: `app` и `engine` удалены, `workspace/profile.keep`
  сохранён.
- `03-ТЕСТОВЫЙ-EXE/Auraloom/Auraloom.exe` запускается и остаётся живым 15 с (окно создаётся).
- `compileall`, 249 unit-тестов, QML lint, `test_launch.py` — PASS.

## Не проверено

- Запуск установщика двойным щелчком на чистой Windows (нет отдельной
  машины/VM) — BLOCKED.
- Ярлыки и `Uninstall.exe` на живой установке — код есть, на чистой
  системе не прогонялись.
- Реальный микрофон, Voice Studio и полный PTT-конвейер на другом ПК —
  BLOCKED (нужен второй человек/устройство).
