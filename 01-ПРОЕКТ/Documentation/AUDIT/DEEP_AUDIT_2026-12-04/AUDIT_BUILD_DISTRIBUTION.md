# Auraloom Deep Audit — Build, Installation and Distribution

## Путь сборки

1. Исходники: `01-ПРОЕКТ`.
2. PyInstaller ONEDIR: `app/auraloom_qa.spec` (entry `app/voice_studio.py`).
3. Steam-профиль: `app/auraloom_steam.spec` добавляет `steam_release.flag`.
4. Engine: отдельный Python 3.12 venv, `requirements-engine.txt`, упаковывается в `engine.zip`.
5. Kit: `tools/build_kit.py`, `tools/pack_kit_zip.py`, retention policy.
6. Установщик: `tools/build_installer.py`, Inno Setup spec.

## Проверки

- `python -m compileall app tools`: PASS.
- `check_distribution.py --dist 03-ТЕСТОВЫЙ-EXE/Auraloom`: PASS 8/8.
- `check_engine_licenses.py`: 0 blockers, 7 warnings.
- `ci_release_gate.py --policy-only`: не запускался в этом аудите отдельно, но policy-гейт встроен в CI.

## Сильные стороны

- ONEDIR, Qt DLL отдельными файлами, что соответствует LGPLv3.
- GPLv3-only модули Qt вырезаются `tools/qt_modules.py`.
- `LICENSES/` кладётся в комплект; сборка без него падает.
- Engine и app разделены; веса моделей не входят в дистрибутив.
- Build retention policy и checksums.

## Риски

1. Воспроизводимость: версии зафиксированы в requirements, но SBOM и legal matrix генерируются скриптами; нужно пересобирать после каждого изменения.
2. `piper_tts` удалён из requirements, но документы и старые сборки могут содержать упоминания; текущий engine check чистый.
3. Веса моделей скачиваются из Hugging Face; приложение зависит от сети при первом запуске и от доступности репозиториев.
4. Установщик и обновление не проверялись end-to-end в этом аудите.
5. В коммерческом комплекте остаются 18 спорных WAV.
6. Нет экрана Third-party notices в UI, хотя тексты есть в `LICENSES/`.
7. GitHub не содержит текущей RC5.7, поэтому внешняя воспроизводимость по коду ограничена.

## Рекомендация

Не публиковать коммерческий релиз до закрытия P0-блокеров и проверки RC5.7 на целевом ПК.
