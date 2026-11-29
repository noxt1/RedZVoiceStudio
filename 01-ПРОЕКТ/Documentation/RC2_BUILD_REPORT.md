# RC2 — отчёт о сборке (2026.11.30-rc2)

Собрано для ручной проверки владельцем. **SFX-установщик не пересобирался**
и RC2 для тестеров не публиковался.

## Артефакт

| Что | Значение |
|---|---|
| Ветка | `work/auraloom-functional-rc2-2026-11-30` |
| Базовый коммит | `a53d956e227254eba01add5211a1147b9d5c34bd` |
| Версия | `2026.11.30-rc2` (прочитана из PYZ собранного EXE) |
| Бандл | `03-ТЕСТОВЫЙ-EXE/Auraloom/` (ONEDIR) |
| `Auraloom.exe` | 197 545 156 Б |
| SHA-256 EXE | `7efae3db22f7db17521e383b53920830450da1ddb0694869cd94f66091e033b5` |
| Файлов в бандле | 59 465 |
| Движок | `engine/python` (портативный, torch 2.11.0+cu128, CUDA True) |

## Команды сборки

```bash
cd 01-ПРОЕКТ
python -m PyInstaller --noconfirm --distpath ../03-ТЕСТОВЫЙ-EXE app/auraloom_steam.spec
python tools/steam_package.py
python tools/steam_package.py --verify
```

`tools/build_installer.py` не запускался: он собирает SFX, а установщик
в этой задаче пересобирать запрещено.

## Проверки

| Проверка | Результат |
|---|---|
| `python -m compileall -q app tools tests` | OK (exit 0) |
| `python -m unittest discover -s tests` | 399 тестов, OK (skip 1) |
| `pyside6-qmllint -I app/qtapp/qml` (ModelsPage, VoicesPage) | без ошибок; только штатные warning «Unqualified access» |
| `app/qtapp/test_launch.py` (offscreen) | QML OK, окно создано |
| `tools/ci_release_gate.py --bundle ../03-ТЕСТОВЫЙ-EXE/Auraloom` | PASS 4/4 (apache-default, xtts-gate, steam-marker, no-xtts-weights), проверено 59 465 файлов |
| Версия внутри EXE | `2026.11.30-rc2` |
| Эталоны подсказок в бандле | `_internal/voices/prompts/` — manifest.json + 18 WAV |
| Мусор в бандле | нет `*.log`, `reference.wav`, `ui_settings.json`, `.env*`, `*.sqlite`, `take_*.wav`, `cpml_acceptance.json`, `models--*` |
| XTTS-веса | нет |
| Запуск EXE | процесс жив, workspace создан в изолированном `LOCALAPPDATA` |

## Что не проверено

- Визуальный осмотр интерфейса: запуск только offscreen, экран не смотрели —
  **UNVERIFIED**.
- Реальная загрузка ZONOS3-Mini (≈2,3 ГБ) через интерфейс: проверен механизм
  и загрузка 4,5 МБ модели в изолированный кэш, большая модель не качалась.
- Живой микрофон, Discord/RedM/FiveM, прослушивание эталона на слух.
- Установщик (SFX): конфигурация, запуск `setup.exe` двойным щелчком,
  обновление файлов одинакового размера, завершение процессов — отдельный
  этап перед рассылкой.
