# Auraloom RC5.4 — release handoff

Дата: 2026-12-04. Ветка: `fix/rc54-export-mt-live-update-2026-12-04`. Базовый HEAD: `b2c798d2fac6cbe991899b6e7013831e602a3db8`.

## Изменения

- Экспорт диагностики: `collectReport()` больше не использует `QApplication`/`QFileDialog`/QWidget. Отчёт сохраняется в `<workspace>/reports`, статус и путь показываются в GUI, кнопка «Открыть папку» доступна. Ошибки каталога/архива показываются как `export_failed`, приложение не закрывается. Добавлены события `user_action`, `export_ok`, `export_failed`.
- MT: загрузка цепочки проверяет токенизатор и модель до публикации, публикация атомарна под `RLock`, очистка не оставляет устаревшие `self.mt_tok`/`self.mt`, язык фиксируется на всю операцию. Добавлены безопасные диагностические поля `tokenizer_type`, `model_type`, `tokenizer_is_bool`, `model_is_bool`, `chain_reason`, `load_op`, `cache_entry`.
- Версия: `2026.12.04-rc5.4`.

## Проверки

- `python -m compileall -q app tools tests`: PASS.
- `python -m unittest discover -s tests -q`: 629 OK, 1 skip.
- `python app/qtapp/test_launch.py`: PASS, окно QML показано.
- Subprocess-регрессия `tests/test_report_export_subprocess.py`: PASS, процесс с `QGuiApplication` не падает, ZIP и `report.json` создаются, Qt Widgets не используются.
- Реальный MT на `Helsinki-NLP/opus-mt-ru-es`: PASS.
  - `Привет, друг` -> `Hola, amigo.`
  - `Как дела?` -> `¿Cómo estás?`
  - `Сегодня хорошая погода` -> `Hoy es un buen tiempo.`
  - `Мне нужно идти домой` -> `Tengo que irme a casa.`
- `python tools/ci_release_gate.py --policy-only`: PASS 2/2.
- `python tools/ci_release_gate.py --bundle ../03-ТЕСТОВЫЙ-EXE/Auraloom`: PASS 4/4.
- `python tools/check_engine_licenses.py --engine ../02-АРХИВ/Auraloom-previous/engine`: 141 пакет, 0 блокеров, 7 с обязательствами, exit 0.
- `python tools/kit_smoke.py --kit ../05-КОМПЛЕКТ-ДЛЯ-ТЕСТЕРОВ/Auraloom-Current`: PASS, включая обновление RC5.3 -> RC5.4 и сохранение пользовательских данных.

## Сборка

- Политика: BUILD -> STAGING -> VERIFY -> ROTATE выполнена через `tools/build_kit.py`.
- `CURRENT`: rc5.4.
- `PREVIOUS`: rc5.3.
- Передаточный ZIP: `Auraloom-Test-2026.12.04-RC5.4.zip`.

## SHA-256

- `Auraloom-Test-2026.12.04-RC5.4.zip`: `0b626bb625134f74bf294e009f2b7287d56da28a10cdc2fba5b6b17d96d6deed`
- `Auraloom-Setup.exe`: `b510e8ad7ef120f266208e01087e774f435289eceb63afb3b2c1fe6e4e9e8034`
- `payload/app.zip`: `72c46ab247c0db2663a5c03155676f3c9b0253fa1eddbed1cd33264604885adb`
- `payload/engine.zip`: `510068033716d6201296830f41557c92b80fef94df56f9d4f0297675b0a62d03`
- RC5.3 ZIP остался: `b8a91ea010dc1338ed4a9186d37db4780808e3aa7a772dbe31e0476fc92e4ac0`
- RC5.2 ZIP остался: `3ce3513df87e620ba61b30fafe14ba5a404389bfc78d57010909c984eae30f99`

## UNVERIFIED

- Физический аудиотракт на втором ПК не проверялся в этой среде.
- Кнопка экспорта в собранном EXE не была нажата вручную в этой сессии; покрыто subprocess-тестом и `test_launch.py`.
- QML lint отдельной утилитой не найден; QML проверен через `test_launch.py`.