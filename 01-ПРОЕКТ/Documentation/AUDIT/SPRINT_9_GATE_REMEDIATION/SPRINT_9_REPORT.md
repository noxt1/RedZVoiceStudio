# Sprint 9 — исправление Commercial Release Gate

Дата: 2026-12-05. Ветка: `fix/rc54-mt-download-root-cause-2026-12-04`.
Область: только Commercial Gate, его интеграция в сборку/CI, безопасная
инспекция архивов, проверка профиля и компонентов, тесты и этот отчёт.
TTS/ASR/MT, UI, модели, XTTS, WAV, Piper и каталог
`Documentation/AUDIT/DEEP_AUDIT_2026-12-04/` не изменялись.

## 1. Исходное состояние

| Параметр | Значение |
|---|---|
| Ветка | `fix/rc54-mt-download-root-cause-2026-12-04` |
| HEAD до Sprint 9 | `595761e1d9d3f0eebf785cb6a8909e0bc90c235b` (Sprint 8) |
| Sprint 7 | `cecd213` — присутствует |
| Upstream | не настроен (`fatal: no upstream configured`) |
| `git status` до работы | только untracked `01-ПРОЕКТ/Documentation/AUDIT/DEEP_AUDIT_2026-12-04/` |

`Documentation/README.md` в Git HEAD лежит по пути
`01-ПРОЕКТ/Documentation/README.md` (префикс каталога проекта; 238 строк).
Прочитан через `git show "HEAD:./01-ПРОЕКТ/Documentation/README.md"`.
Каталог глубокого аудита не читался на запись и не изменялся.

Проблемы Sprint 8, взятые в работу:

| ID | Суть | Статус в Sprint 9 |
|---|---|---|
| C-01 | Commercial Gate не участвует в реальной сборке | **устранено** |
| C-02 | `check_bundle` не читает `app.zip`/`engine.zip` | **устранено** |
| C-03 | engine и установщик не покрыты гейтом | **устранено** |
| H-01 | производственный профиль подменяется `--profile` | **устранено** |
| H-02 | SHA-256 не обязателен для локальных ресурсов | **устранено** |
| H-03 | ревизии/`weights_id` не сверяются | **устранено частично** (см. §11) |
| H-04 | статус не применяется к не-WAV компонентам | **устранено** |
| M-01 | CONDITIONAL подтверждается самодекларацией | **устранено** |
| M-02 | обнаружение по имени/расширению | **устранено частично** (расширение + сигнатура) |
| M-03 | нет защиты от структур ZIP | **устранено** |
| M-04 | расхождение отчёта Sprint 7 с JSON | не входило в задачу |
| L-01 | дублирующийся импорт `cprof` | **устранено** |

## 2. Что изменено

| Файл | Изменение |
|---|---|
| `tools/archive_inventory.py` | **новый**: безопасная рекурсивная инвентаризация каталогов, ZIP (в т.ч. вложенных), 7-Zip SFX и PyInstaller onefile |
| `tools/commercial_profile.py` | переписана проверка bundle: классификация по расширению и сигнатуре, статусы для всех категорий, обязательный SHA-256, закреплённый профиль, структурированные доказательства CONDITIONAL, запрет плавающих ревизий |
| `tools/ci_release_gate.py` | убран дубль импорта; `--profile` только с `--unsafe-test-profile`; повторяемый `--bundle`; `--installer`; проверки `commercial-installer` |
| `tools/build_installer.py` | `--edition test|commercial`; коммерческий режим вызывает гейт по всему payload до упаковки SFX и по итоговому SFX после; `checksums.json` фиксирует edition |
| `tools/build_kit.py` | `--edition test|commercial`; `--no-docs` больше не обходит гейт; гейт по готовому комплекту до ротации; `manifest.json` фиксирует edition |
| `.github/workflows/development-ci.yml` | добавлен шаг `--commercial --policy-only` |
| `.github/workflows/release-gate.yml` | commercial policy в `policy-gate`; ручной job `commercial-artifacts-gate` по фактическим артефактам |
| `tests/test_commercial_profile.py` | CONDITIONAL больше не подтверждается флагом; добавлен регресс на самодекларацию |
| `tests/test_build_retention.py` | заглушка `build_payload` учитывает параметр `edition` |
| `tests/test_gate_adversarial.py` | **новый**: 42 теста adversarial-сценариев Sprint 8/9 |
| `Documentation/AUDIT/SPRINT_9_GATE_REMEDIATION/SPRINT_9_REPORT.md` | этот отчёт |

## 3. Фактическая схема вызова Gate

```
build_installer.py  --edition commercial
  build_bundle()                    PyInstaller ONEDIR + junction engine
  verify_bundle()                   раскладка бандла
  build_installer_core()            setup.exe / Uninstall.exe
  build_payload(...)                payload/app + payload/engine + checksums.json
  release_gate(payload, commercial=True)
      ci_release_gate.py --commercial --bundle <payload>      ◄ обязателен
          commercial-profile      (профиль + SHA-256 файла профиля)
          commercial-bundle       (app + engine + вложенные архивы)
      check_distribution.py --dist <payload>                  ◄ app + engine
  build_sfx(payload)                SFX во временный *.tmp
  verify_sfx(tmp_sfx)               checksums.json внутри SFX
  gate_installer(payload, tmp_sfx)
      ci_release_gate.py --commercial --bundle <payload> --installer <tmp_sfx>
  os.replace(tmp_sfx, SFX_PATH)     ◄ только после полного PASS

build_kit.py  --edition commercial  (или --no-docs)
  build_setup()                     Auraloom-Setup.exe
  build_payload()                   payload/app.zip + payload/engine.zip + manifest
  copy_tester_docs() / write_kit_checksums()
  commercial_gate(out_dir)
      ci_release_gate.py --commercial --bundle <kit>          ◄ обязателен
  build_retention.rotate_kit()      ◄ только после PASS
```

Ошибка гейта = `BuildError`/`SystemExit` = ненулевой код сборки. Ротация
комплекта и замена установщика выполняются последними, поэтому неудачный
гейт не трогает CURRENT/PREVIOUS и целевой `Auraloom-Setup-Beta.exe`.

Research/Test режим (по умолчанию `--edition test`) сохраняет прежнее
поведение: `ci_release_gate.py --bundle <payload/app>` + проверка Steam-маркера
и отсутствия XTTS-весов. Признак сборки пишется в `checksums.json` /
`manifest.json` (`edition: Test|Commercial`), поэтому тестовая сборка не может
выдать себя за коммерческую незаметно.

## 4. Как проверяются app, engine и установщик

Новый модуль `tools/archive_inventory.py` возвращает единый инвентарь:

* каталог обходится `os.walk` (файлы + сигнатуры);
* `.zip` раскрывается рекурсивно (до `MAX_DEPTH = 3`), вложенные ZIP — из
  памяти члена архива, слишком большой вложенный архив = проблема;
* 7-Zip SFX определяется по сигнатуре `7z\xbc\xaf\x27\x1c` в первых 1 МиБ и
  читается `7z l -slt -ba`; содержимое сверяется с payload по путям/размерам;
* PyInstaller onefile читается `PyInstaller.archive.readers.CArchiveReader`
  и трактуется как `_internal/` (runtime), а не как набор компонентов;
* лимиты: 300 000 записей, 64 ГиБ распакованного объёма, 3 уровня вложенности.

Валидация ZIP (fail closed): `../`, абсолютные пути и буква диска, пустые
сегменты, дубликаты путей, шифрованные записи, symlink-записи, битый архив.
Если контейнер не открывается — это ошибка, а не «проверено».

Классификация компонентов (`commercial_profile.classify`): `voice_resource`
(wav/flac/mp3/ogg по расширению или RIFF-сигнатуре), `model_weights`
(`.bin .pt .pth .ckpt .ckpt2 .safetensors .onnx .gguf .h5 .msgpack .pkl .npy
…`, а также сигнатуры GGUF/Safetensors и ZIP-контейнер чекпойнта), `executable`,
`unknown_binary`, `runtime`, `data`. Runtime-зоны (`engine/`, `_internal/`,
`app/_internal/`, site-packages) разрешают обычные `.dll/.pyd/.py/.qm/.mesh`
как зависимости, но модели, веса, голос и переименованные чекпойнты внутри них
всё равно контролируются. Исполняемые файлы самой сборки (`Auraloom.exe`,
`Auraloom-Setup.exe`, `setup.exe`, `Uninstall.exe`) — известный список
продуктов сборки, а не неизвестный компонент.

Каждый контролируемый артефакт обязан: иметь запись в профиле (`bundle_paths`,
с учётом корней `app/`, `_internal/`, `engine/`), быть `APPROVED` (или
`CONDITIONAL` с доказательствами) и совпадать по SHA-256. Отсутствие записи,
статус, неоднозначное покрытие или несовпадение хеша — ошибка.

## 5. Защита производственного профиля

* Путь фиксирован: `tools/commercial_release_profile.json`
  (`commercial_profile.PRODUCTION_PROFILE`).
* В коде закреплён SHA-256:
  `dbceb88dcf79ecd0cb89c8632196751a20a420622169720d73e6ceda33f440fe`.
  Любая правка JSON даёт `production profile changed: <факт> != <пин>` и
  блокирует сборку до осознанного обновления пина.
* `--profile` в коммерческом режиме — ошибка запуска (exit 2), профиль даже
  не читается. Внешний профиль возможен только с `--unsafe-test-profile`,
  который используется исключительно в тестах и отсутствует в сборочных
  вызовах.
* Отсутствие файла профиля = FAIL.

## 6. SHA-256 и ревизии

* Для любого распространяемого компонента (`voice_resource`, `model_weights`,
  `executable`, `unknown_binary`) SHA-256 обязателен: `sha256: null` даёт
  `missing sha256 for shipped artifact`.
* Фактический хеш считается по содержимому (включая член ZIP) и сравнивается
  с профилем; несовпадение → `sha256 mismatch`.
* Для `tts_engine` ревизия обязательна и должна быть закреплённым хешем
  коммита (`[0-9a-f]{7,64}`); `main`, `master`, `latest`, `HEAD`, `dev`,
  `stable` и подобные плавающие ссылки отвергаются, как и `weights_id` со
  значением плавающей ссылки.
* Онлайн-сверка ревизии с Hugging Face не выполняется (см. §11).

## 7. CONDITIONAL и доказательства

Флаг `conditions_verified: true` больше ничего не подтверждает сам по себе.
Для CONDITIONAL требуется:

* `conditions` — список записей вида
  `{"id": "...", "evidence": "<локальный файл>", "verified_at": "YYYY-MM-DD",
  "result": "pass"}`;
* каждая запись проверяется: обязательные поля, формат даты, `result`,
  существование и непустота файла доказательства, отсутствие чужого
  `component`;
* удалённые (`http(s)`) доказательства отвергаются: офлайн их нельзя проверить;
* компонент без записей или с неполным набором → FAIL.

Для `APPROVED` движков в `check_bundle` действует то же требование: APPROVED-движок
без проверяемых записей доказательств блокирует выпуск.

## 8. Статусы

| Статус | Поведение |
|---|---|
| `APPROVED` | допускается, но только с записью в профиле, SHA-256 и (для движков) доказательствами |
| `CONDITIONAL` | допускается только с проверенными доказательствами всех условий |
| `BLOCKED` | всегда блокирует |
| `UNVERIFIED` | всегда блокирует |
| `RESEARCH_ONLY` | всегда блокирует коммерческую сборку |

Фактические статусы не менялись: XTTS — `BLOCKED`, 18 legacy WAV —
`UNVERIFIED`, Piper — `RESEARCH_ONLY`. Профиль не редактировался.

## 9. Adversarial-сценарии

Все сценарии автоматизированы (`tests/test_gate_adversarial.py`,
`tests/test_commercial_profile.py`). `PASS` = защита сработала, `FAIL` =
гейт пропустил запрещённое.

| № | Сценарий | Результат | Где проверено |
|---|---|---|---|
| 1 | Коммерческая сборка автоматически вызывает Gate | **PASS** | `test_1_commercial_installer_build_runs_gate_and_stops` |
| 2 | Пропуск Gate через `--no-docs` | **PASS** (гейт вызывается) | `test_2_no_docs_cannot_skip_commercial_gate` |
| 3 | Подмена профиля через `--profile` | **PASS** (exit 2) | `test_3_profile_flag_cannot_replace_production` |
| 4 | Отсутствующий production profile | **PASS** | `test_4_missing_production_profile_blocks` |
| 5 | Изменённый production profile | **PASS** | `test_5_modified_production_profile_blocks` |
| 6 | UNVERIFIED WAV в корне bundle | **PASS** | `test_6_unverified_wav_in_root_blocks` |
| 7 | UNVERIFIED WAV внутри `app.zip` | **PASS** | `test_7_unverified_wav_inside_app_zip_blocks` |
| 8 | BLOCKED XTTS внутри `engine.zip` | **PASS** | `test_8_xtts_inside_engine_zip_blocks` |
| 9 | Piper внутри вложенного архива | **PASS** | `test_9_piper_inside_nested_zip_blocks` |
| 10 | Неизвестный компонент в `app.zip` | **PASS** | `test_10_unknown_binary_inside_app_zip_blocks` |
| 11 | Неизвестный компонент в `engine.zip` | **PASS** | `test_11_unknown_binary_inside_engine_zip_blocks` |
| 12 | Несовпадающий SHA-256 | **PASS** | `test_12_sha256_mismatch_blocks` |
| 13 | Отсутствующий обязательный SHA-256 | **PASS** | `test_13_missing_sha256_blocks` |
| 14 | Произвольная/плавающая ревизия | **PASS** | `test_14_floating_revision_rejected`, `test_14_arbitrary_revision_rejected` |
| 15 | CONDITIONAL без доказательств | **PASS** | `test_conditional_flag_only_rejected_by_validator`, `test_15_conditional_without_evidence_blocks` |
| 16 | CONDITIONAL с неполными доказательствами | **PASS** | `test_16_conditional_with_partial_evidence_blocks`, `test_16b_...missing_evidence_file_blocks` |
| 17 | Модель/вес, переименованные в `.dat` | **PASS** | `test_17_model_renamed_to_dat_blocks` |
| 18 | ZIP с `../` | **PASS** | `test_18_zip_traversal_blocks` |
| 19 | ZIP с абсолютными путями | **PASS** | `test_19_zip_absolute_path_blocks` |
| 20 | ZIP с дублирующимися путями | **PASS** | `test_20_zip_duplicate_paths_block` |
| 21 | Повреждённый архив | **PASS** | `test_21_corrupted_zip_blocks` |
| 22 | Неподдерживаемый формат установщика | **PASS** | `test_22_unsupported_installer_blocks` |
| 23 | Невозможность проверить содержимое установщика | **PASS** | `test_23_installer_without_7zip_blocks` |
| 24 | Компонент есть в bundle, но не в профиле/manifest | **PASS** | `test_unaccounted_component_in_bundle_not_manifest` |
| 25 | Исследовательская сборка продолжает работать | **PASS** | `test_25_research_build_still_works`, `test_2c_test_edition_does_not_require_gate` |
| 26 | Тестовый профиль не заменяет production | **PASS** | `test_26_test_profile_does_not_pass_commercial_gate` |
| 27 | Ошибка Gate останавливает коммерческую сборку | **PASS** | `test_27_gate_error_raises_before_sfx` |

Дополнительно проверено: symlink-запись в ZIP, лимит глубины вложенности,
лишний файл в установщике, несовпадение установщика с payload, корректный
разрешённый сценарий (APPROVED + SHA-256, в том числе внутри `app.zip` и в
установщике) — `test_7b_approved_wav_inside_app_zip_passes`,
`test_installer_matching_payload_passes`.

## 10. Проверка реального сборочного процесса

Production-профиль (`--commercial --policy-only`): **PASS** (структура,
статусы, ревизии, отпечаток файла) — это не готовность к выпуску.

| Команда | Результат |
|---|---|
| `python tools/ci_release_gate.py --commercial --bundle ../05-КОМПЛЕКТ-ДЛЯ-ТЕСТЕРОВ/Auraloom-Current/payload` | **FAIL**, exit 1, 311 замечаний, ~22 с |
| `python tools/ci_release_gate.py --commercial --bundle ../05-КОМПЛЕКТ-ДЛЯ-ТЕСТЕРОВ/Auraloom-Current/Auraloom-Setup.exe` | **FAIL**, exit 1, 10 замечаний (только профильные; собственное содержимое установщика чисто) |
| `python tools/ci_release_gate.py --policy-only` | PASS (2/2) |
| `python tools/ci_release_gate.py --commercial --policy-only` | PASS (3/3) |

Разбор 311 замечаний по реальному payload:

| Причина | Кол-во | Примеры |
|---|---|---|
| Статусы компонентов профиля | 3 | `xtts-v2: BLOCKED`, `voice-prompts-legacy-18wav: UNVERIFIED`, `piper-removed: RESEARCH_ONLY` |
| Нет проверяемых доказательств | 7 | `qwen3-tts-0.6b/1.7b/tokenizer` (APPROVED без записей), `zonos3-mini(-hf)`, `moss-*` (CONDITIONAL) |
| Legacy WAV внутри `app.zip`, статус UNVERIFIED | 18 | `app.zip!/app/_internal/voices/prompts/prompt_01.wav` … `prompt_18.wav` |
| Нет SHA-256 у этих же WAV | 18 | тот же компонент, `sha256: null` |
| Неизвестные голосовые/аудио ресурсы | 180 | `app.zip!/app/_internal/player/mp3/mx_01.mp3` и другие ассеты плеера |
| Неизвестные бинарные артефакты | 85 | `engine.zip!/engine/Lib/site-packages/faster_whisper/assets/silero_vad_v6.onnx`, тестовые `.pkl` joblib и др. |

Это и есть ожидаемый результат: коммерческий дистрибутив Auraloom
**заблокирован**, в том числе потому, что WAV внутри `app.zip` теперь видит
именно тот компонент профиля, который их описывает (C-02 закрыт), а `engine.zip`
инвентаризируется целиком (C-03 закрыт).

Инспекция реального установщика комплекта: `Auraloom-Setup.exe` читается как
PyInstaller-контейнер (219 записей, 0 проблем, 0,2 с), моделей/голоса внутри нет.

Реальный 7-Zip SFX проверен отдельно (собран во временном каталоге вне
репозитория из двух файлов): содержимое, совпадающее с payload, даёт PASS;
payload с другим составом — FAIL (`в установщике лишний файл`, `в установщике
нет файла`).

## 11. Ограничения

* **Сверка ревизии с Hugging Face офлайн невозможна.** Закрепляется формат
  ревизии (hex-коммит, не `main`) и SHA-256 фактически поставленных файлов;
  для моделей, скачиваемых в рантайме, соответствие `revision` проверяется
  только через структурированные доказательства CONDITIONAL. Произвольный
  40-hex коммит структурную проверку пройдёт — это зафиксировано, а не
  замаскировано.
* **Обнаружение по содержимому ограничено сигнатурами** (RIFF/WAVE, GGUF,
  Safetensors, ZIP-чекпойнт) и расширениями. Вес без сигнатуры и с
  нейтральным расширением внутри runtime-зоны (`engine/Lib/site-packages/...`)
  распознаётся только по расширению/сигнатуре; вне runtime-зоны любой
  бинарный файл без записи в профиле блокируется.
* **Inno Setup не используется.** Установщик проекта — 7-Zip SFX
  (`build_installer.py`) и PyInstaller onefile (`build_kit.py`); оба формата
  читаются. Для неизвестного формата гейт блокирует.
* **Полная пересборка установщика и комплекта не выполнялась** (ТЗ запрещает
  публикацию и пересборку): проверялись фактические артефакты, код цепочки и
  синтетические фикстуры.
* **Одобренный фиктивный профиль** используется только в тестах; production
  профиль и его SHA-256 не менялись.
* Инвентаризация ~59k файлов реального payload занимает ~22 с — приемлемо для
  шага сборки, но заметно на слабых машинах.

## 12. Команды и результаты

```text
python -m compileall app tools tests                                   → exit 0
python -m unittest tests.test_commercial_profile \
                   tests.test_release_gate \
                   tests.test_gate_adversarial                        → 74 tests, OK
python tools/run_tests.py core                                        → 405 tests, OK (skipped=1), exit 0
python tools/run_tests.py ui                                          → 304 tests, OK, exit 0
python tools/run_tests.py models                                      → 0 run, skipped=1 (нет Python движка с torch), exit 0
python -m unittest discover -s tests                                  → 709 tests, OK (skipped=1), exit 0
python tools/ci_release_gate.py --policy-only                         → PASS (2/2), exit 0
python tools/ci_release_gate.py --commercial --policy-only            → PASS (3/3), exit 0
python tools/ci_release_gate.py --commercial \
    --bundle ../05-КОМПЛЕКТ-ДЛЯ-ТЕСТЕРОВ/Auraloom-Current/payload     → FAIL, 311 issues, exit 1
python tools/ci_release_gate.py --commercial \
    --bundle .../Auraloom-Current/Auraloom-Setup.exe                  → FAIL, 10 issues, exit 1
```

SKIP: `models` — нет Python движка с torch и весов; это не успешная
функциональная проверка, а пропуск с причиной.

## 13. Вердикт

**PASS** по задаче Sprint 9: все реальные пути коммерческой сборки обязательно
вызывают Commercial Gate, production-профиль невозможно подменить аргументом,
проверяется фактическое содержимое app, engine и установщика, все обходы Sprint 8
закрыты тестами, неизвестные и неподтверждённые компоненты блокируют сборку,
исследовательская сборка работает.

**Коммерческий выпуск Auraloom остаётся BLOCKED** — это ожидаемый и правильный
результат текущего профиля: XTTS запрещён, 18 legacy WAV не подтверждены,
CONDITIONAL-движки не имеют проверяемых доказательств, аудио и VAD-модель в
дистрибутиве не описаны в профиле. Сборка `--edition commercial` завершится
ошибкой до упаковки.
