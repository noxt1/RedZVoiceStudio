# COMPLIANCE AND RUNTIME RECONCILIATION

- **Дата:** 2026-12-08
- **Ветка:** `fix/compliance-policy-2026-12-08` (создана от `docs/project-audit-2026-12-08`)
- **База:** `2c90e5c519c814797efdd6e564d94f8d4ec035a4` («docs(project): consolidate documentation and evidence registers»)
- **Коммит кода:** `1fed1d82cac1d0d73028ecfb086d3ccbded3f526` («fix(compliance): enforce per-edition TTS policy and pin Zonos revision»)
- **Направления:** 1–3 выполнены; 4–8 — `PENDING` (documentation unit)

---

## A. Git state

| Параметр | Значение |
|---|---|
| Ожидаемая ветка | `docs/project-audit-2026-12-08` |
| Фактическая ветка на старте | `docs/project-audit-2026-12-08` — совпала |
| Ожидаемый HEAD | `2c90e5c` |
| Фактический HEAD на старте | `2c90e5c519c814797efdd6e564d94f8d4ec035a4` — совпал |
| Новая ветка | `fix/compliance-policy-2026-12-08` (от указанного HEAD) |
| `main` | не трогался; push/merge не выполнялись |
| Чужая незавершённая работа | 3 untracked каталога/файла в `Documentation/AUDIT/` оставлены как есть, не коммитились и не удалялись |
| Коммиты | `1fed1d8` (код и тесты), затем этот отчёт |

---

## B. Направления 1–3

### 1. XTTS: безусловный запрет в коммерческой редакции

- **Проблема:** принятие CPML (`cpml_acceptance.json`) включало XTTS-v2 даже в коммерческой/Steam-сборке.
- **Подтверждено:** да. До правки `tools/release_policy.py:126-129` `engine_allowed("xtts")` возвращал только `cpml_accepted(workspace)` без учёта редакции; `DECISIONS.md` D-01 фиксирует статус `NOT ENFORCED`, `README.md` §«Известные расхождения» и `LEGAL/MODEL_LICENSES.md` §XTTS описывают то же.
- **Файлы/строки (после правки):**
  - `tools/release_policy.py:45-48` — единый allowlist по редакциям; в `commercial` XTTS отсутствует.
  - `tools/release_policy.py:87-100` — `current_edition()`: Steam-маркер/`AURALOOM_EDITION=commercial` → `commercial`; иначе `research`.
  - `tools/release_policy.py:186-199` — `engine_allowed()` проверяет редакцию **до** CPML-файла.
  - `tools/release_policy.py:202-218` — `blocked_reason()` объясняет запрет редакции.
  - `tools/tts_backends.py:756` — вторая линия защиты в `XttsBackend.load()`: прямой обход фабрики не включает движок.
  - `tools/ci_release_gate.py:120-211` — гейт проверяет обе редакции: в commercial принятие CPML не открывает XTTS.
- **Причина:** редакция не участвовала в решении; CPML-файл был единственным ключом.
- **Исправление:** редакция стала первичным фильтром. В commercial XTTS запрещён безусловно; в research по-прежнему доступен только после принятия CPML. Research-код XTTS не удалён.
- **Тесты:** `tests/test_engine_edition_policy.py` (запрет в commercial, запрет при наличии CPML, Steam, runtime bypass, работа research); `tests/test_release_gate.py` (гейт XTTS в обеих редакциях).

### 2. MOSS: единый allowlist по редакциям

- **Проблема:** MOSS-TTS-Realtime был доступен как обычный движок, хотя `DECISIONS.md` D-03 исключает его из коммерческой композиции (статус `PARTIAL`).
- **Подтверждено:** да. `DECISIONS.md` D-03; MOSS числился в `APACHE_ENGINES`, в каталоге Model Manager и в UI настроек.
- **Файлы/строки (после правки):**
  - `tools/release_policy.py:39-52` — единственный источник allowlist: `COMMERCIAL_ENGINES` без MOSS, `RESEARCH_ONLY_ENGINES` с MOSS.
  - `tools/tts_backends.py:274-281` — `engine_ids()` фильтрует каталог по редакции.
  - `tools/tts_backends.py:403-417` — `model_installed()` не считает MOSS установленным в commercial.
  - `tools/tts_backends.py:1476` — guard в `MossRealtimeBackend.load()`.
  - `tools/packaging_rules.py:235-237` — commercial app.zip исключает MOSS worker, `moss-py/`, `models/MOSS-TTS/`.
  - `tools/commercial_profile.py:39,345,527` — профиль не принимает MOSS-компоненты, а MOSS-артефакт в бандле блокируется.
  - `tools/ci_release_gate.py:214-263` — новая проверка `engine-editions`.
- **Причина:** решение владельца было записано, но не выведено в код единообразно.
- **Исправление:** один allowlist в `release_policy`; каталог, загрузчик, упаковка, профиль и гейт выводятся из него. В research MOSS остаётся доступен (тестовая конфигурация), в commercial — нет. Решение D-03 не менялось.
- **Тесты:** `tests/test_engine_edition_policy.py` (`MossEditionTests`, `CommercialPackagingTests`, `CommercialProfileTests`); `tests/test_release_gate.py`.

### 3. Zonos: пин ревизии

- **Проблема:** `hf_snapshot()` брал `refs/main` или самый свежий снапшот, а загрузчик при отсутствии локальной модели передавал repo id в `from_pretrained` (сеть). Профиль пинил `e39d30df…`, но загрузчик это игнорировал.
- **Подтверждено:** да. `AI_HANDOFF.md` (ZONOS3: «грузит без пина ревизии»), `LEGAL/MODEL_LICENSES.md` §Zonos, `commercial_release_profile.json` (`zonos3-mini-hf.revision = e39d30df…`).
- **Файлы/строки (после правки):**
  - `tools/tts_backends.py:186` — `ZONOS3_HF_REVISION = "e39d30df560125d9c434acd5cb0e83e4c2d64e0d"`, сверен с профилем.
  - `tools/tts_backends.py:327-352` — `hf_snapshot(repo, revision)`: с ревизией возвращается только точный снапшот, без `refs/main` и mtime-фолбэка.
  - `tools/tts_backends.py:381-400` — `snapshot_fingerprint()`: SHA-256 critical-файлов + размеры весов.
  - `tools/tts_backends.py:1191-1224` — `_resolve_snapshot()`: проверка ревизии, понятная ошибка, явный research-обход только вне commercial.
  - `tools/tts_backends.py:1226-1248` — `local_files_only=True`: сеть не может подменить ревизию.
  - `tools/tts_backends.py:1342-1352` — ревизия, политика, хеши в `stats()` → `tts_ready` диагностика.
- **Причина:** пин существовал только в документах/профиле, а не в пути загрузки.
- **Исправление:** загрузчик берёт ровно `e39d30df…`; другая ревизия отклоняется с ошибкой, уже скачанные модели не удаляются и работают офлайн; `trust_remote_code` ограничен закреплённым снапшотом, critical-файлы хешируются.
- **Проверка на реальном кэше:** `hf_snapshot` вернул `...\snapshots\e39d30df560125d9c434acd5cb0e83e4c2d64e0d`; 7 critical-файлов захеджированы; веса `model.safetensors` 2 393 730 512 Б, `voices.safetensors` 239 960 Б.
- **Тесты:** `tests/test_zonos_revision_pin.py` (ожидаемая ревизия принята; другая отклонена; `refs/main` не перебивает пин; неполный снапшот отклонён; нет сетевого фолбэка; хеши; диагностика; research-обход только вне commercial; пин профиля == пин загрузчика).

---

## C. Доступность движков в коммерческой редакции

| Движок | Лицензия | commercial | research | Основание |
|---|---|---|---|---|
| `zonos3-mini` | Apache-2.0 (код MIT) | да | да | дефолт; профиль `APPROVED` |
| `qwen3-tts-0.6b` | Apache-2.0 | да | да | профиль `APPROVED` |
| `qwen3-tts-1.7b` | Apache-2.0 | да | да | профиль `APPROVED` |
| `moss-tts-realtime` | Apache-2.0 | **нет** | да | `DECISIONS.md` D-03 |
| `xtts` | CPML 1.0 | **нет (безусловно)** | да, только при принятой CPML | `DECISIONS.md` D-01; CPML |

Источник allowlist: `tools/release_policy.py:45-48`. В commercial принятие CPML не меняет строку XTTS.

---

## F. Нерешённые вопросы / противоречия для владельца

1. **MOSS: лицензия против решения.** `LEGAL/README.md` и `MODEL_LICENSES.md` подтверждают Apache-2.0, но D-03 исключает MOSS из commercial по техническим причинам (экспериментальный, ~11 ГБ VRAM, remote code). Технически запрет теперь enforced; вернуть MOSS можно только новым решением владельца.
2. **UI настроек.** `app/qtapp/app_state.py:762` (MOSS) и `:766-767` (XTTS после CPML) всё ещё показывают пункты в commercial. Выбор блокируется runtime-политикой, но список вне ownership этого юнита — нужен отдельный фикс.
3. **Маркер не-Steam commercial.** Поддержаны `steam_release.flag`, `commercial_release.flag` и `AURALOOM_EDITION=commercial`. Текущие build-скрипты кладут только Steam-маркер; для не-Steam commercial упаковка должна положить `commercial_release.flag` (build_kit/build_installer не входят в ownership). До этого commercial-редакция для не-Steam сборки не объявляется.
4. **`trust_remote_code`.** Необходим для Zonos HF. Пин + хеши critical-файлов + `local_files_only` снижают риск, но не изолируют исполняемый код. Нужен процесс обновления ревизии с ревью remote code.
5. **Zonos upstream `2921b882` в профиле.** Продукт использует HF-сборку `e39d30df`, но компонент upstream остаётся в `commercial_release_profile.json`. Документы не переписывались (documentation unit).
6. **Полное хеширование весов.** На старте веса учитываются размером (2,4 ГБ хешировать каждый раз недопустимо по времени); `file_sha256()` доступен для ручной проверки. Нужна ли автоматическая проверка весов по расписанию — решать владельцу.

---

## G. Статус

| Направление | Статус |
|---|---|
| 1. XTTS: безусловный запрет в commercial | **DONE** (код + тесты) |
| 2. MOSS: единый allowlist по редакциям | **DONE** (код + тесты) |
| 3. Zonos: пин ревизии | **DONE** (код + тесты); remote-code риск задокументирован |
| 4–8 | **PENDING** (documentation unit) |

### Выполненные проверки

```
cd 01-ПРОЕКТ
python -m compileall -q app tools tests                # OK
python -m unittest discover -s tests -q                # 960 tests OK, 1 skip (63,1 с)
python tools/ci_release_gate.py --policy-only          # GATE: PASS (3/3)
python tools/ci_release_gate.py --commercial --policy-only  # GATE: PASS (4/4)
```

Ограничения: production-сборка не выполнялась (запрещена); commercial payload на диске не проверялся (его нет); живой синтез Zonos/MOSS/XTTS не запускался (нужны веса и GPU); проверки Zonos — на реальном HF-кэше, но без загрузки модели в память.
