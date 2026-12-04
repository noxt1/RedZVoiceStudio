# Auraloom RC5.3 — передача сборки (2026-12-04)

Ветка: `fix/rc5-ptt-export-diagnostics-2026-12-04` (от RC5.2 `4443426`).
Версия: **2026.12.04-rc5.3**. `main` не менялся.

## Что проверено

| Проверка | Статус |
|---|---|
| `python -m compileall` | PASS |
| `python -m unittest discover -s tests -q` | PASS — 597 OK, 1 skip |
| `test_launch.py` (offscreen, QML) | PASS — окно создано, QML OK |
| `ci_release_gate.py` на бандле | PASS 4/4 |
| Установка rc5.2 → обновление rc5.3 | PASS (`install`/`update`/`--check`/`--uninstall`, exit 0) |
| Экспорт отчёта в **собранном EXE** (`--selftest-report`) | PASS — ZIP собран, `report_schema_version=2`, вердикт `INDETERMINATE/INSUFFICIENT_DIAGNOSTIC_DATA` |
| Приватность готового ZIP | PASS — только `report.json`, `pipeline-events.jsonl`, `environment.json`, `redaction-summary.json`, `README.txt`, `diagnostics.log`; нет `settings.json`, сырых логов, путей, токенов, фраз |
| Реальный микрофон / VB-CABLE / живой перевод | **UNVERIFIED** — нужен второй ПК |
| Нажатие кнопки «Сформировать отчёт» мышью в EXE | **UNVERIFIED** — проверен тот же путь экспорта через служебный флаг |
| Qwen / внешние провайдеры | **NOT CHECKED** |

## Артефакты

| Файл | SHA-256 |
|---|---|
| `Auraloom-Test-2026.12.04-RC5.3.zip` | `b8a91ea010dc1338ed4a9186d37db4780808e3aa7a772dbe31e0476fc92e4ac0` |
| `Auraloom-Current/Auraloom-Setup.exe` | `dbc13149eb1b9771c03b90e53b57710d54441d5638e04d484adc9a35f8a16f3c` |
| `Auraloom-Current/payload/app.zip` | `9721121993866eafe967c035f9cf5ec036f5c959410bedd66e8c3f4736d4c9e4` |
| `Auraloom-Current/payload/engine.zip` | `510068033716d6201296830f41557c92b80fef94df56f9d4f0297675b0a62d03` |

`engine.zip` не менялся: Python-окружение движка в RC5.3 не правилось,
изменённые `tools/live_translate.py` и `tools/diagnostics_core.py` едут в
`app.zip` и вызываются движком из рабочей папки.

## Слоты

- `05-КОМПЛЕКТ-ДЛЯ-ТЕСТЕРОВ/Auraloom-Current` — rc5.3 (текущая).
- `05-КОМПЛЕКТ-ДЛЯ-ТЕСТЕРОВ/Auraloom-Previous` — rc5.2 (откат),
  восстановлен из официального `Auraloom-Test-2026.12.04-RC5.2.zip` и
  проверен `build_retention.py verify` (8 файлов, 5913 МБ).
- Первый промежуточный билд rc5.3 (до служебного флага) перемещён в
  `02-АРХИВ/Auraloom-rc5.3-build1`, чтобы не потерять; в слоты не входит.

## Изменения RC5.3

1. `operation_error` вместо `error` для ошибки одной фразы; IPC-цикл и
   движок остаются живыми, повторный PTT работает.
2. `op_id` создаётся на нажатии PTT; события открытия входа, первого кадра,
   завершения захвата и причины отказов пишутся в диагностику.
3. Экспорт ZIP — в рабочем потоке, результат через сигнал `reportDone` в
   GUI; ошибки показываются, приложение не закрывается, повтор возможен.
4. ZIP по allow-list; сырые логи и `settings.json` исключены; старый
   `reports.collect()` делегирует безопасному сборщику.
5. Heartbeat 5 с, код завершения процесса, `process_exit`/`engine_hung`,
   `verdict` и `process` в `report.json`.
6. AUDIO_OUTPUT успешен только после старта вывода/роста `played_frames`;
   входящий `op_id` связан с loopback-захватом и асинхронным TTS.
7. Служебный флаг `Auraloom.exe --selftest-report=<путь>` собирает тот же
   ZIP без GUI (для проверки поставки); обычный запуск не меняется.

## Что осталось владельцу

Прогнать сценарий второго ПК из `ЧЕК-ЛИСТ-ТЕСТИРОВАНИЯ.md`: PTT с
микрофоном и VB-CABLE, ошибка одной фразы без STOPPED, экспорт кнопкой,
повторный экспорт, отсутствие закрытия приложения. RC5.3 другим тестерам
не рассылать.
