# Packaging Status — Auraloom

Дата: 2026-12-05.

## Цепочка

`source → app.zip → engine.zip → kit → installer → final artifact`

## Проверено

- `compileall -q app tools tests`: PASS.
- Политика ротации сборок: `BUILD_RETENTION.md`, `tools/build_retention.py`, `tests/test_build_retention.py` (9 тестов OK). Один CURRENT, один PREVIOUS, временный STAGING.
- `packaging_rules.py` и `test_packaging_rules` присутствуют.
- `build_installer.py` поддерживает `--edition test|commercial`; коммерческий режим вызывает Gate по всему payload и по итоговому SFX.
- `build_kit.py` поддерживает `--edition test|commercial`; `--no-docs` больше не обходит Gate.
- `archive_inventory.py` безопасно читает ZIP (включая вложенные), 7-Zip SFX и PyInstaller onefile.

## Не проверено в этом спринте

- Полный rebuild установщика не выполнялся (запрещено перезаписывать `Auraloom-Current` до успешной временной проверки). Выводы по цепочке сделаны по коду и фактическим артефактам.
- `engine.zip` (55 558 записей) инспектировался по списку имён, без распаковки.
- Setup.exe (7-Zip SFX) не разбирался Gate'ом.

## Ограничения

- `--onefile` не используется (LGPLv3 Qt требует заменяемых DLL) — ONEDIR.
- GPLv3-only модули Qt исключены.
- Коммерческий Gate не выполнялся на фактическом итоговом артефакте (bundle FAIL).
