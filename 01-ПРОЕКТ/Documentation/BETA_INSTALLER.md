# Бета-установщик Auraloom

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

Сборка 2026-11-24, ветка `docs/audit-2026-11-16`.

## Артефакт

| | |
|---|---|
| Файл | `04-СБОРКИ-ДЛЯ-ТЕСТЕРОВ/Auraloom-Setup-Beta.exe` |
| Размер | 6 065 953 059 Б (5,65 ГиБ) |
| SHA-256 | `2dcfdf8c2b8bf92478dba499df0848a8deaa0d3a00af023b01fffd9802eae22d` |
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

Собирается из корня `01-ПРОЕКТ`, готовый SFX кладётся в
`04-СБОРКИ-ДЛЯ-ТЕСТЕРОВ/`. Шаги выполняются по порядку: пропущенный шаг 1
увозит тестерам старый exe (так и вышло 28.11).

```bash
# 1. Приложение и движок (ONEDIR)
python -m PyInstaller --clean --noconfirm --distpath ../03-ТЕСТОВЫЙ-EXE app/auraloom_steam.spec
python tools/steam_package.py
python tools/steam_package.py --verify        # torch + CUDA, иначе дальше нельзя

# 2. Ядро установщика и удалёнщик
python -m PyInstaller --onefile --console --name setup \
  --distpath build/beta/dist --workpath build/beta/work \
  beta_installer/setup_beta.py
python -m PyInstaller --onefile --console --name Uninstall \
  --distpath build/beta/dist --workpath build/beta/work \
  beta_installer/uninstall.py

# 3. Payload: app/ — бандл из шага 1, engine/ — из него же
rm -rf build/beta/payload && mkdir -p build/beta/payload
cp -r ../03-ТЕСТОВЫЙ-EXE/Auraloom build/beta/payload/app
mv build/beta/payload/app/engine build/beta/payload/engine
cp build/beta/dist/setup.exe build/beta/dist/Uninstall.exe build/beta/payload/
cp beta_installer/README_BETA.txt build/beta/payload/
# checksums.json: SHA-256 для app/Auraloom.exe, setup.exe, Uninstall.exe
# ВАЖНО: engine/python/Lib/site-packages должен быть пуст —
# пакеты лежат только в engine/Lib/site-packages (PYTHONPATH).

# 4. SFX сразу в папку для тестеров
cd build/beta/payload
"/c/Program Files/7-Zip/7z.exe" a -sfx"C:\Program Files\7-Zip\7z.sfx" \
  -mx0 -mmt4 "../../../04-СБОРКИ-ДЛЯ-ТЕСТЕРОВ/Auraloom-Setup-Beta.exe" .
```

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
