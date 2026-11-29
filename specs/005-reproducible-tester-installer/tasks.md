# Tasks 005 — установщик

- [x] T001 `tools/build_installer.py`: шаги 1–6 в одной команде, каждый шаг
      под `BuildError` с кодом возврата 1.
      Доказательство: прогон `--install-test` (лог `build/build_installer.log`).
- [x] T002 Preflight: наличие `7z.exe`/`7z.sfx` и ≥25 ГБ свободного места.
- [x] T003 `--check` доказывает устаревание старого артефакта: извлечённый из
      SFX от 24.11 exe имеет SHA `7696c91b…`, текущий бандл — `bb670a40…`.
- [x] T004 Payload без второй копии движка: `app/` — жёсткие ссылки,
      `engine/` — переименование.
- [x] T005 Проверка раскладки: `engine/python/python.exe`,
      `engine/Lib/site-packages/torch`, пустой
      `engine/python/Lib/site-packages`, `steam_package.py --verify`.
- [x] T006 `checksums.json` с `Auraloom.exe` (оба ключа), `setup.exe`,
      `Uninstall.exe`; релизный гейт по payload до упаковки.
- [x] T007 SFX во временный файл + `os.replace` после проверки; в SFX
      извлекается `app/Auraloom.exe` и сверяется SHA с собранным.
- [x] T008 `--install-test`: установка в temp, SHA установленного exe,
      `workspace` сохраняется при удалении.
- [ ] T009 Запуск установщика двойным щелчком на чистой Windows — **BLOCKED**
      (нет VM/второй машины).
- [ ] T010 Портативный Python на чужой машине без CUDA — **UNVERIFIED**:
      `--verify` проверяет импорт torch на этой машине с RTX 5080.
