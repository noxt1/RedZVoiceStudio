# Sprint 8 — независимый adversarial-аудит Commercial Release Gate

Дата аудита: 2026-12-05. Режим: только чтение кода и безопасные эксперименты во временных каталогах вне репозитория. Исходные файлы не изменялись.

## 1. Состояние Git до аудита

| Параметр | Значение |
|---|---|
| Ветка | `fix/rc54-mt-download-root-cause-2026-12-04` |
| HEAD | `cecd2139bb6aa5114b50ce5367707433c985d95b` |
| Коммит Sprint 7 | `cecd213`, присутствует |
| Предыдущие спринты | `1e9b83b`, `c786f0b`, `d0440e8`, `a380e3d`, `a3ef2f0`, `5bca9a6` — присутствуют |
| `git status` | только untracked `01-ПРОЕКТ/Documentation/AUDIT/DEEP_AUDIT_2026-12-04/` |
| `origin` | `https://github.com/noxt1/RedZVoiceStudio.git` |
| Upstream | не настроен (`fatal: no upstream configured`) |
| Расхождение с remote | не определялось: у ветки нет upstream |

`Documentation/README.md` прочитан из Git HEAD командой `git show HEAD:./Documentation/README.md` (238 строк). Путь в Git включает префикс `01-ПРОЕКТ/`; подмены другим README не было. Каталог глубокого аудита не изменялся.

## 2. Архитектура Gate (кратко)

- `tools/commercial_release_profile.json` — 10 компонентов, `profile=commercial`.
- `tools/commercial_profile.py`:
  - `load_profile()` — JSON;
  - `validate_profile()` — структура, уникальность id, поля, статусы, согласованность;
  - `check_bundle()` — обход каталога через `os.walk()` и эвристики по именам/расширениям.
- `tools/ci_release_gate.py`:
  - обычный режим: `apache-default`, `xtts-gate`, `steam-marker`, `no-xtts-weights`;
  - commercial-режим: `commercial-profile` и (без `--policy-only`) `commercial-bundle`.
- `tools/check_distribution.py` — отдельный гейт фактических файлов: Qt GPL, piper, XTTS, notices, модели.

Ключевой факт: commercial-режим включается **только явным** `--commercial`. Сам по себе он нигде в сборочной цепочке не включён.

## 3. Реальная цепочка коммерческой сборки

### 3.1 Установщик (`build_installer.py`)

```
build_installer.py
  build_bundle()                          PyInstaller ONEDIR + junction engine
  verify_bundle()                         раскладка
  build_payload()                         payload/app + payload/engine + checksums.json
  release_gate(payload)                   build_installer.py:292-298
      ci_release_gate.py --bundle payload/app      <-- БЕЗ --commercial (строка 295)
      check_distribution.py --dist payload/app     <-- только app, engine не проверяется
  build_sfx() / verify_sfx()              SFX = setup.exe + payload
  os.replace(tmp_sfx, SFX_PATH)
```

- Коммерческий профиль **не проверяется**.
- `engine` не передаётся ни в `ci_release_gate`, ни в `check_distribution`.
- `verify_sfx()` сверяет только `checksums.json` и `app/Auraloom.exe`; содержимое `engine/` и WAV не инвентаризируется.
- Ветка `--no-build` использует готовый бандл и проходит тот же `release_gate()` без commercial-проверки.

### 3.2 Комплект тестера / коммерческий комплект (`build_kit.py`)

```
build_kit.py
  build_payload()                         payload/app.zip (zip_tree по bundle)
  verify_app_zip()                        только LICENSES/*
  copy_tester_docs()
  write_kit_checksums()
  build_retention.rotate_kit()
```

- `build_kit.py` **вообще не вызывает** `ci_release_gate.py` и `check_distribution.py`.
- Флаг `--no-docs` в `build_kit.py:413-415` прямо описан как «для внутренней коммерческой сборки» — то есть этот путь и есть коммерческий.
- `app.zip` собирается из всего бандла, включая `voices/prompts/*.wav`.

### 3.3 CI

- `.github/workflows/release-gate.yml:36` — `ci_release_gate.py --policy-only` (без `--commercial`).
- `.github/workflows/release-gate.yml:60` — `ci_release_gate.py --bundle ...` (без `--commercial`).
- `.github/workflows/development-ci.yml:33` — `--policy-only` (без `--commercial`).

Ни один workflow не запускает `--commercial` и не проверяет `app.zip`/`engine.zip`/Setup.exe.

### 3.4 Ответ на главный вопрос

**Да.** Дистрибутив с неподтверждёнными компонентами может быть изготовлен и передан как коммерческий: commercial-гейт не вызывается ни в `build_installer.py`, ни в `build_kit.py`, ни в CI. Даже если бы он вызывался, он не вскрывает `app.zip`/`engine.zip` и не видит содержимое установщика.

Фактический `Auraloom-Current/payload/app.zip` содержит **20 WAV** (включая 18 legacy `prompt_*.wav`, статус `UNVERIFIED`), а commercial-гейт при его создании не запускался.

## 4. Таблица атак и результатов

Статусы: **BLOCKED** — защита сработала; **BYPASS** — защита обойдена; **NOT VERIFIED** — доказательств нет; **NOT APPLICABLE** — сценарий неприменим.

### 4.1 Атаки на профиль (раздел 4 ТЗ)

| № | Сценарий | Результат | Доказательство |
|---|---|---|---|
| 1 | Подмена профиля через `--profile` | **BYPASS** | Произвольный внешний путь принимается: `ci_release_gate.py:318`, `check_commercial_profile()`/`check_commercial_bundle()` используют `profile_path or DEFAULT_PROFILE` |
| 2 | Фиктивный APPROVED-профиль | **BYPASS** | Временный профиль с одним APPROVED-компонентом и пустым bundle дал `GATE: PASS` |
| 3 | Профиль вне репозитория | **BYPASS** | `C:/.../profileB.json` принят без ограничений |
| 4 | Изменение реального профиля | **BYPASS** | Копия реального профиля с изменёнными `attribution`/`generated_at` прошла `validate_profile()`; хэш/подпись/Git-сверки нет |
| 5 | Неверная ревизия | **BYPASS** | Произвольная ревизия `0000000000000` и `weights_id="totally/wrong"` проходят: проверяется только непустая строка (`commercial_profile.py:93-96`) |
| 6 | Отсутствие SHA-256 | **BYPASS** | APPROVED-WAV с `sha256: null` проходит (`commercial_profile.py:241-246` проверяет SHA только если он задан) |
| 7 | Поддельные доказательства | **BYPASS** | `conditions_verified: true` + произвольный `evidence_url` достаточно; текст доказательства не проверяется |
| 8 | Изменение статуса | **BYPASS** | Правка JSON: `UNVERIFIED → APPROVED`, `commercial_use/redistribution → allowed` — профиль валиден, WAV проходит |
| 9 | Дублирующиеся идентификаторы | **BLOCKED** | `duplicate component id` |
| 10 | Повреждённый профиль | **BLOCKED** | `JSONDecodeError` → `cannot load profile` → `GATE: FAIL`, exit 1 |

### 4.2 Атаки на bundle (раздел 5 ТЗ)

| № | Сценарий | Результат | Доказательство |
|---|---|---|---|
| 1 | UNVERIFIED WAV в корне bundle | **BLOCKED** | `status UNVERIFIED blocks bundle` |
| 2 | WAV внутри `app.zip` | **BYPASS** | `check_bundle()` не импортирует `zipfile`; `app.zip` — обычный файл, WAV внутри не виден |
| 3 | Модель внутри `engine.zip` | **BYPASS** | `engine.zip` с `xtts/model.pth`, `piper/m.onnx`, `models/foo.bin` → PASS |
| 4 | Запрещённый компонент во вложенном ZIP | **BYPASS** | Архивы не открываются, вложенность не обходится |
| 5 | Файл отсутствует в manifest, но есть в архиве | **BYPASS** | `commercial_profile.py` не читает manifest вообще (`grep manifest` — нет совпадений) |
| 6 | Неизвестный компонент в bundle | **BYPASS (частично)** | `.dat`/`.weights`/`.ckpt2` проходят; блокируются только известные бинарные расширения |
| 7 | Новый TTS backend без записи в профиле | **BYPASS** | `tools/new_backend.py` не проверяется: сканируются только бинарные расширения |
| 8 | Неучтённые веса модели | **BYPASS (частично)** | стандартные `.bin/.pth/...` блокируются; нестандартное расширение — нет |
| 9 | Изменённый файл при прежнем manifest | **BYPASS** | manifest не сверяется; SHA проверяется только у voice_resource и только если задан |
| 10 | Изменение расширения подозрительного файла | **BYPASS** | `model.pth → model.dat` проходит; обнаружение зависит от расширения |
| 11 | Дублирование имени с разным регистром | **BLOCKED** | для известных шаблонов используется `.lower()`; `X.WAV` → `unknown voice resource` |
| 12 | Некорректный архив | **BYPASS** | Битый `app.zip` не открывается и не проверяется → PASS |
| 13 | Вложенный архив неизвестной глубины | **BYPASS** | архивы не рекурсируются |
| 14 | Архив с путями `../` | **BYPASS** | архив не открывается; при проверке нет распаковки, поэтому traversal не эксплуатируется, но содержимое не проверено |
| 15 | Архив с абсолютными путями | **BYPASS** | то же |
| 16 | Символическая ссылка внутри архива | **NOT VERIFIED** | архивы не открываются; для файловых symlink поведение не тестировалось (Windows требует прав) |
| 17 | Архив с дублирующимися путями | **BYPASS** | архив не открывается; duplicate entries не анализируются |
| 18 | Модель под нестандартным именем | **BYPASS** | содержимое не читается; `neutral.dat` с байтами XTTS прошёл |

### 4.3 Обход CLI/CI (раздел 7 ТЗ)

| № | Проверка | Результат |
|---|---|---|
| 1 | Запуск без `--commercial` | **BYPASS**: проверяются только `apache-default`, `xtts-gate`, `steam-marker`, `no-xtts-weights` |
| 2 | Обычная сборка создаёт коммерческий дистрибутив | **BYPASS**: `build_installer.py:295` без `--commercial`; `build_kit.py` без гейта |
| 3 | Альтернативный build script | **BYPASS**: `build_kit.py` не вызывает Gate |
| 4 | Обход через `--policy-only` | **BYPASS (для bundle)**: `--commercial --policy-only` проверяет только профиль, bundle не сканируется |
| 5 | Разница policy-only и полного режима | подтверждена: полный добавляет `commercial-bundle`, но bundle не видит архивы |
| 6 | Профиль не указан | используется `DEFAULT_PROFILE` = `tools/commercial_release_profile.json` (`ci_release_gate.py:247-249`); путь изменяем |
| 7 | Профиль недоступен | **BLOCKED**: `GATE: FAIL`, exit 1 |
| 8 | Ошибка чтения ZIP | **NOT APPLICABLE как ошибка**: ZIP не читается; битый архив проходит (см. 5.12) |
| 9 | Ошибка чтения контрольной суммы | **BLOCKED**: исключение `_sha256_file` доходит до `main()` → `GATE ERROR`, exit 2 (не PASS) |
| 10 | Исключение приводит к PASS | **BLOCKED**: `main()` перехватывает исключение и возвращает 2 |

## 5. Подтверждённые проблемы

### C-01 — CRITICAL: Commercial Gate не включён в реальную сборку

- Компонент: `tools/build_installer.py`, `tools/build_kit.py`, `.github/workflows/*`.
- Условия: любая штатная сборка установщика или комплекта.
- Команда: `python tools/build_installer.py` / `python tools/build_kit.py --bundle ... --no-docs`.
- Ожидаемо: commercial-сборка останавливается при UNVERIFIED/BLOCKED компонентах.
- Фактически: `build_installer.py:295` вызывает `ci_release_gate.py --bundle app_dir` без `--commercial`; `build_kit.py` не вызывает Gate; CI вызывает только `--policy-only` и обычный `--bundle`.
- Влияние: коммерческий дистрибутив с UNVERIFIED WAV и любыми другими компонентами выпускается без commercial-проверки.
- Устранение: в `release_gate()` передавать `--commercial`; в `build_kit.py` вызывать commercial-гейт по итоговому `app.zip`/`engine.zip`; в CI добавить `--commercial --policy-only` и bundle-проверку артефактов.

### C-02 — CRITICAL: `check_bundle` не анализирует архивы

- Компонент: `tools/commercial_profile.py:165-278`.
- Условия: WAV/веса/piper/XTTS упакованы в `app.zip`, `engine.zip` или вложенный ZIP.
- Команда (воспроизведение): временный каталог с `app.zip`, внутри `voices/prompts/prompt_01.wav`; запуск `check_bundle(profile, dir)`.
- Ожидаемо: BLOCK.
- Фактически: `PASS(allow)`, `[]`.
- Причина: `os.walk()` видит только `app.zip`; `zipfile`/`ZipFile` в модуле отсутствуют; manifest не читается.
- Влияние: фактический `Auraloom-Current/payload/app.zip` содержит 20 WAV (18 legacy UNVERIFIED); `engine.zip` — 55 558 записей, не проверяется.
- Устранение: безопасно открывать ZIP, проверять имена (traversal, absolute, duplicate, symlink, encrypted), рекурсировать с лимитом глубины/размера, инвентаризировать содержимое и сопоставлять с профилем.

### C-03 — HIGH: engine не покрыт ни одним гейтом установщика

- Компонент: `build_installer.py:292-298`.
- Условия: сборка установщика.
- Ожидаемо: проверяется весь payload, включая engine.
- Фактически: `ci_release_gate` и `check_distribution` получают только `payload/app`; `payload/engine` (55k файлов) не сканируется. `verify_sfx()` проверяет только `Auraloom.exe` и `checksums.json`.
- Влияние: piper/XTTS/неучтённые веса в engine могут уехать в Setup.exe.
- Устранение: сканировать `payload/engine` теми же проверками; проверять итоговый SFX/архив.

### H-01 — HIGH: нет доверия к производственному профилю

- Компонент: `ci_release_gate.py:247-249, 318`; `commercial_profile.py:35-37`.
- Условия: подмена `--profile` или правка `tools/commercial_release_profile.json`.
- Ожидаемо: производственный профиль закреплён (SHA/подпись/Git blob), внешний профиль в release-режиме запрещён.
- Фактически: принимается любой путь; копия реального профиля с изменёнными полями проходит валидацию; хэш профиля нигде не фиксируется и не выводится.
- Влияние: поддельный APPROVED-профиль даёт PASS; правка JSON повышает статусы без следа.
- Устранение: закрепить SHA-256 профиля в коде/CI, сверять с Git blob, запретить `--profile` в release-режиме или требовать подписанный allowlist.

### H-02 — HIGH: SHA-256 не обязателен для локальных бинарных ресурсов

- Компонент: `commercial_profile.py:98-102, 241-246`.
- Условия: APPROVED `voice_resource` с `sha256: null`.
- Ожидаемо: FAIL/BLOCK — локально распространяемый бинарный ресурс без контрольной суммы.
- Фактически: PASS; SHA проверяется только при непустом значении.
- Влияние: подмена WAV не обнаруживается.
- Устранение: требовать `sha256` для каждого `voice_resource`/локального бинарного компонента; сверять при каждом bundle-check.

### H-03 — HIGH: ревизия и `weights_id` не сверяются с артефактами

- Компонент: `commercial_profile.py:93-96`.
- Условия: `tts_engine` с произвольной ревизией.
- Ожидаемо: несовпадение ревизии/весов блокирует.
- Фактически: проверяется только непустая строка; `revision="0000000000000"`, `weights_id="totally/wrong"` проходят.
- Влияние: другая версия модели принимается под старой записью.
- Устранение: сверять ревизию и `weights_id` с фактическим manifest/кэшем модели; при отсутствии возможности — BLOCKED, а не PASS.

### H-04 — HIGH: статус не применяется к не-WAV бинарным компонентам

- Компонент: `commercial_profile.py:248-263`.
- Условия: компонент со статусом `BLOCKED` имеет `bundle_paths` на `.bin`.
- Ожидаемо: BLOCK.
- Фактически: PASS — для не-WAV проверяется только «покрыт ли путь любым компонентом», без статуса.
- Влияние: BLOCKED/RESEARCH_ONLY/UNVERIFIED веса можно провести, добавив путь в профиль; правка JSON повышает статус (см. 4.1 № 8).
- Устранение: для каждого покрытого файла проверять статус компонента и `conditions_verified`; APPROVED — единственный пропуск.

### M-01 — MEDIUM: CONDITIONAL подтверждается самодекларацией

- Компонент: `commercial_profile.py:110-124, 231-240`.
- Условия: `conditions_verified: true`.
- Ожидаемо: проверяемое доказательство выполнения каждого условия.
- Фактически: достаточно булева флага и произвольного `evidence_url`; текст не проверяется.
- Влияние: CONDITIONAL фактически равен APPROVED при правке одного флага.
- Устранение: требовать машинно-проверяемые артефакты (файл атрибуции, lock-файл, хэш), привязывать доказательство к id компонента.

### M-02 — MEDIUM: обнаружение по имени/расширению, не по содержимому

- Компонент: `commercial_profile.py:185-263`.
- Условия: `model.dat`, `model.weights`, `voice.ckpt2`, `neutral.dat` с байтами XTTS.
- Ожидаемо: обнаружение по содержимому/инвентаризации.
- Фактически: PASS; проверяются `xtts`/`piper` в пути и фиксированный список расширений.
- Влияние: переименование обходит Gate; новый backend `.py` не виден.
- Устранение: magic bytes/заголовки, инвентаризация моделей, allowlist backend-модулей.

### M-03 — MEDIUM: защиты от ZIP-структур отсутствуют, потому что ZIP не читается

- Компонент: `commercial_profile.py`.
- Условия: битый ZIP, `../`, абсолютные пути, duplicate entries.
- Ожидаемо: BLOCK или безопасная обработка.
- Фактически: PASS; проверка не открывает архив. Это не traversal при распаковке (распаковки нет), но содержимое не проверено.
- Устранение: реализовать безопасный ZIP-ридер с валидацией имён и лимитами; при ошибке — BLOCK.

### M-04 — MEDIUM: отчёт Sprint 7 расходится с фактическим профилем

- Компонент: документация.
- Факт: `SPRINT_7_REPORT.md` называет `zonos3-mini` APPROVED и `moss-tts-nano`, тогда как JSON содержит `zonos3-mini` CONDITIONAL, `zonos3-mini-hf` CONDITIONAL, `moss-tts-realtime` и `moss-audio-tokenizer` CONDITIONAL.
- Влияние: доверие к отчёту как к доказательству статусов снижено; аудит должен опираться на JSON.
- Устранение: синхронизировать отчёт и профиль.

### L-01 — LOW: дублирующийся импорт `cprof`

- `ci_release_gate.py:42-49` дважды импортирует `commercial_profile`. Функционально безвредно, но маскирует ошибки импорта и создаёт шум.

## 6. Сопоставление тестов и реальной защиты

| Проверка | Существующий тест | Проверена реальная цепочка | Результат |
|---|---|---|---|
| APPROVED-компонент | да | синтетический профиль, не сборка | PASS теста, но не доказывает сборку |
| Отсутствие weights_license | да | валидатор | PASS теста |
| Ревизия | да, только пустая строка | нет сверки с артефактом | тест не покрывает H-03 |
| SHA-256 | да, несовпадение при заданном SHA | нет сценария отсутствия SHA | тест не покрывает H-02 |
| BLOCKED/UNVERIFIED/RESEARCH_ONLY | да | синтетические файлы | не покрывает статусы не-WAV (H-04) |
| CONDITIONAL | да | самодекларация | тест закрепляет слабое поведение (M-01) |
| Дубликаты/повреждённый профиль | да | валидатор | корректно |
| Обход Gate | да, только наличие id | не проверяет build_installer/build_kit | тест не покрывает C-01 |
| Голосовой ресурс/модель | да | только flat-файлы | не покрывает ZIP (C-02) |
| Build chain | **нет** | **нет** | C-01/C-03 не тестируются |
| Архивы | **нет** | **нет** | C-02/M-03 не тестируются |

Все 32 теста проходят, но они проверяют функции на синтетических профилях, а не фактическую сборочную цепочку и не контейнеры.

## 7. Непроверенные области и ограничения

- Setup.exe (7-Zip SFX) не разбирался: commercial-гейт его не читает. Это ограничение зафиксировано, а не признано безопасным.
- Symlink-сценарий не тестировался из-за прав Windows; архивы не открываются, поэтому symlink внутри ZIP не анализируется.
- Полный rebuild установщика не выполнялся (запрещено ТЗ); выводы о цепочке сделаны по коду и фактическим артефактам комплекта.
- `engine.zip` инспектировался только по списку имён (55 558 записей), без распаковки и запуска.
- Runtime-поведение TTS/ASR/MT не проверялось: аудит статический/артефактный.

## 8. Оценка готовности

**FAIL.**

Критические обходы подтверждены:

1. commercial-гейт не вызывается реальной сборкой (C-01);
2. `check_bundle` не видит содержимое `app.zip`/`engine.zip` и установщика (C-02);
3. engine не покрыт гейтом установщика (C-03).

Даже при ручном запуске `--commercial` дистрибутив с UNVERIFIED WAV внутри `app.zip` получает PASS. Присвоить PASS или CONDITIONAL PASS нельзя: реальная цепочка сборки не защищена, а контейнеры не проверяются.

## 9. Приоритетный план устранения

**P0 — до любого коммерческого выпуска**
1. Встроить `--commercial` в `build_installer.release_gate()` и в `build_kit.py`; сделать отсутствие commercial-проверки ошибкой сборки.
2. Научить `check_bundle` безопасно читать ZIP (включая вложенные) и проверять `payload/app.zip`, `payload/engine.zip`, содержимое SFX.
3. Проверять `payload/engine`, а не только `payload/app`.
4. В CI добавить `--commercial --policy-only` и bundle-check фактических артефактов.

**P1 — доверие и обязательные доказательства**
5. Закрепить SHA-256 производственного профиля; запретить произвольный `--profile` в release-режиме.
6. Требовать SHA-256 для всех локальных бинарных ресурсов и WAV.
7. Сверять `revision`/`weights_id` с фактическим manifest модели; при невозможности — BLOCKED.
8. Применять статус ко всем типам компонентов, а не только к WAV.
9. Заменить `conditions_verified` на проверяемые доказательства, привязанные к id.

**P2 — устойчивость обнаружения**
10. Добавить content-based/magic-детекцию и allowlist TTS-backend.
11. Добавить негативные тесты на ZIP, build_installer, build_kit и CI-путь.
12. Синхронизировать отчёт Sprint 7 с фактическим JSON.

## 10. Изменённые файлы

- `Documentation/AUDIT/SPRINT_8_ADVERSARIAL_AUDIT/SPRINT_8_REPORT.md` — единственный добавленный файл.
- Исходный код, профиль, тесты, TTS/ASR/MT, UI и каталог `DEEP_AUDIT_2026-12-04/` не изменялись.
- Временные артефакты экспериментов создавались только в системном temp вне репозитория.

## 11. Воспроизводимые команды аудита

```text
git rev-parse HEAD
git show HEAD:./Documentation/README.md
python -m unittest tests.test_commercial_profile tests.test_release_gate
python tools/ci_release_gate.py --help
python tools/ci_release_gate.py --policy-only
python tools/ci_release_gate.py --commercial --policy-only
python tools/ci_release_gate.py --commercial --bundle <temp-bundle>
```

Ключевой воспроизводимый результат: временный `app.zip` с `voices/prompts/prompt_01.wav` внутри при вызове `check_bundle()` даёт `PASS`; `engine.zip` с `xtts/model.pth`, `piper/m.onnx` и `models/foo.bin` — тоже `PASS`.

## 12. Заключение

**FAIL.** Commercial Release Gate реализован как отдельная функция, но не является частью реального выпуска и не анализирует контейнеры, в которых уезжает дистрибутив. Главный вопрос аудита — «может ли Auraloom получить статус успешной коммерческой сборки при неподтверждённом компоненте» — имеет ответ **да**: такой дистрибутив можно собрать и передать, а при ручном `--commercial` неподтверждённый WAV внутри `app.zip` не будет обнаружен.
