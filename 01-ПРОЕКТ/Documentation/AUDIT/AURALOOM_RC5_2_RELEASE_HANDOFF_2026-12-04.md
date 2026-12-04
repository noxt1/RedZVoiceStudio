# Auraloom RC5.2 — диагностический спринт: отчёт о выпуске

Дата: 2026-12-04. Ветка: `feat/diagnostic-bundle-rc5-2026-12-04`
(от `5dca1bf`, CR5.1). `main` не менялся.

## Что сделано

- Расширена существующая диагностика (`diagnostics.log`, IPC `diag`,
  `app/reports.py` оставлен для совместимости), второй системы логирования нет.
- `tools/diagnostics_core.py` — общий модуль: схема событий, кольцевой буфер
  (5 минут / 4000 событий / 8 МБ, потокобезопасный, счётчик отброшенных),
  очистка путей/секретов/текстов, снимок окружения, сборка ZIP.
- `app/diagnostics.py` — буфер и запись `workspace/logs/diagnostics.log`
  (ротация 5 МБ), псевдонимы аудиоустройств, `build()`.
- `tools/live_translate.py` — `op_id` на фразу, этапы AUDIO_CAPTURE, ASR,
  MT_LOAD, MT_VALIDATION, MT_INFERENCE, TTS_LOAD, TTS_WARMUP,
  TTS_SYNTHESIS, AUDIO_OUTPUT, IPC; `NOT_REACHED` для непройденных этапов;
  снимок цепочки MT при `ChainAlignmentError`/ошибке загрузки; окружение в
  `boot`.
- `app/qtapp/live_engine.py` — приём `diag`, `op_id` в `chunk`, IPC
  SUCCESS/FAILED, AUDIO_OUTPUT по фактической передаче (SKIPPED при `done`
  без чанков).
- `app/qtapp/app_state.py` + `SettingsPage.qml` — кнопка «Сформировать
  диагностический отчёт» с выбором файла и статусом, галочка «Включить
  названия аудиоустройств» (выключена).
- ZIP: `report.json`, `pipeline-events.jsonl`, `environment.json`,
  `diagnostics.log`, `redaction-summary.json`, `README.txt`; при наличии —
  `engine.log`. Аудио и тексты фраз не включаются.

## Проверки

| Проверка | Результат |
|---|---|
| `python -m unittest discover -s tests -q` | **582 OK, 1 skip** (21 новый в `tests/test_diagnostics.py`) |
| `python -m compileall -q app tools tests` | exit 0 |
| `pyside6-qmllint -I app/qtapp/qml .../SettingsPage.qml` | exit 0 (только штатные Unqualified access) |
| `python tools/repo_tree.py --check` | «REPOSITORY_TREE.md актуален» |
| `python tools/ci_release_gate.py` | **GATE: PASS (4/4)** на собранном бандле |
| Накладные расходы | буфер ~3.0 мкс/событие, событие этапа ~0.8 мкс (emit замокан) |

Искусственные отказы (все проходят): ASR, загрузка MT, порча цепочки
(`ChainAlignmentError` со снимком), инференс MT, пустой маршрут, warmup TTS,
синтез TTS, аудиовывод, IPC, полный успех + содержимое ZIP. Отдельно:
приватность (секреты/пути/тексты), псевдонимы устройств, лимиты буфера,
устойчивость к недоступной папке отчёта.

## Сборка

- Версия: `2026.12.04-rc5.2` (`app/branding.py`).
- PyInstaller ONEDIR (`app/auraloom_steam.spec`), EXE 92 719 564 Б.
- Движок переиспользован из проверенного `engine.zip` rc5.1:
  `51006803…a62d03`, подпись `ff65efed…98231`; модель MT и веса не менялись.
- `05-…/Auraloom-Current` = rc5.2, `Auraloom-Previous` = rc5.1.
- Setup: 50 743 404 Б, SHA-256
  `982e2f781f122b6631f5c4328d606c484fd9847a3ac6e5315b758b87568f27a9`.
- `payload/app.zip`: `24bc97794dc270aa22485a730699ba45c6d2d28aae4ce0bec80d66bd2355e904`.
- `payload/engine.zip`: `510068033716d6201296830f41557c92b80fef94df56f9d4f0297675b0a62d03`.
- Комплект: `Auraloom-Test-2026.12.04-RC5.2.zip`, 6 200 737 603 Б, SHA-256
  `3ce3513df87e620ba61b30fafe14ba5a404389bfc78d57010909c984eae30f99`,
  9 файлов внутри одной папки.

### Установка и обновление

- rc5.1 установлен в чистый каталог: `action=update`, ok.
- rc5.2 поверх rc5.1: `action=update`, `version=2026.12.04-rc5.2`, ok.
- `--check`: `ok=true`, version rc5.2.
- В установленном приложении есть `app/_internal/tools/diagnostics_core.py`.
- `--uninstall`: ok, пользовательские данные не удалялись.
- Workspace и настройки переживают установку: пользовательские данные лежат
  в `%LOCALAPPDATA%\Auraloom\workspace`, установщик их не трогает.

## Что не проверено

- Реальный компьютер тестера, Qwen и исходный дефект тестера — **не
  проверялись**; статусы в `ROADMAP.md` не повышались.
- Кнопка отчёта в собранном EXE вручную не нажималась: GUI-проверка
  выполнения сценария остаётся тестеру. Код сборки ZIP и все 10 сценариев
  проверены юнит-тестами на тех же модулях; в поставке присутствуют
  `app/diagnostics.py` (в EXE) и `tools/diagnostics_core.py`.
- Аудиовывод проверен только на уровне событий (мост замокан), реальные
  устройства и VB-CABLE не задействовались.
