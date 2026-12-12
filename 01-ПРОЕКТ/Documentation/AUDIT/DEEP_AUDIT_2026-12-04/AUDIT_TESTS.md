# Auraloom Deep Audit — Tests and Quality

## Фактический запуск

- `tools/run_tests.py core`: 336 тестов, 1 failure, 1 skip.
- `tools/run_tests.py ui`: 296 тестов, OK, 0 failures.
- `tools/run_tests.py models`: 0 тестов, 1 skip (модель/окружение).
- Итого core+ui: 632 теста, 1 failure.

## Провал

`tests.test_model_download.DownloadCase.test_installed_model_is_not_downloaded_again`:
- fixture создаёт `snapshots/rev/model.safetensors`;
- `model_registry.installed()` требует `config.json` и весы;
- поэтому `_repo_ready()` возвращает False и emits `CONNECTING`.
- Тест ожидает отсутствие `CONNECTING`.

Это может быть либо устаревший тест, либо изменение критерия установленности. Требуется решение владельца, но в рамках аудита код не менялся.

## Покрытие

Автоматически проверяются:
- протокол и IPC;
- build retention;
- TTS-политики и CPML;
- модельный реестр;
- часть загрузки моделей;
- UI/QML импорты и часть Qt-мостов.

Не покрыты или требуют реального оборудования:
- полный запуск приложения на Windows;
- реальные ASR/MT/TTS с весами;
- исходящий PTT и непрерывный перевод;
- входящий перевод;
- вывод в Virtual Cable;
- локальный мониторинг;
- длительная работа;
- кириллический профиль Windows;
- восстановление после отказа Engine/модели.

## Качество тестов

- Тесты частично проверяют внутреннюю реализацию (состояния, IPC-события).
- Model-backed проверки отделены, но CI не запускает их из-за torch и весов.
- Есть ResourceWarning и неочищенные файлы в тестах.
- Документация утверждает 582 теста, фактический discover даёт больше модулей; цифры нужно синхронизировать.

## Рекомендация

Не считать зелёный unit-набор доказательством качества runtime. Нужен ручной чек-лист на реальном ПК и отдельный model-backed прогон на engine Python.
