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
