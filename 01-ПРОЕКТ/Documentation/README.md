# Auraloom — документация

Единая точка входа в документацию проекта. Актуальное состояние на
**2026-12-05** сводят (Sprint 19/20/20.1/20.2/21, Production Profile & Bundle
Findings): **`AI_HANDOFF.md`** (состояние и архитектура),
**`ROADMAP.md`** (единственный актуальный план работ),
**`AUDIT/ENGINEERING_READINESS_2026-12/SPRINT_20_FINDINGS_MATRIX.md`**
(матрица 18 findings с классификацией по ответственным),
**`AUDIT/ENGINEERING_READINESS_2026-12/SPRINT_20_1_REPORT.md`** (Sprint 20.1),
**`AUDIT/ENGINEERING_READINESS_2026-12/SPRINT_20_2_REPORT.md`** (Sprint 20.2),
**`AUDIT/ENGINEERING_READINESS_2026-12/NEXT_SPRINT_PLAN.md`** (план работ),
и доказательные пакеты
**`AUDIT/PROJECT_TRUTH_AND_READINESS_2026-12-05/`** (Sprint 21) и
**`AUDIT/COMMERCIAL_BLOCKERS_RESOLUTION_2026-12-05/`** (Sprint 22:
BLOCKERS_STATUS, LICENSE_EVIDENCE_RESULTS, OWNER_DECISIONS,
PRODUCT_COMMERCIAL_SCOPE, E2E_READINESS_MATRIX, EXECUTION_ROADMAP,
SPRINT_22_REPORT) и
**`AUDIT/FREEBUFF_MEMORY_OBSIDIAN_2026-12-05/`** (диагностика Freebuff Memory + Obsidian).
Исторические документы (Sprint 14/15, 02.12) сохранены в `AUDIT/` и
`ARCHIVE/` как исторические источники, не как текущее состояние.

Документы для внешних тестировщиков — каталог **[TESTING/](TESTING/)**:
чек-лист, quick start и форма отчёта об ошибке. Они не требуют знания
внутренностей проекта.

Правила работы агентов и людей — в корневом [AGENTS.md](../../AGENTS.md).
Лицензии и готовность к коммерческому выпуску — каталог
[LEGAL/](LEGAL/README.md). Каноничный чеклист ручной проверки —
`MANUAL_TEST.md`; он частично устарел (хоткей, стартовые настройки, срок
хранения истории — 3 дня), сверяйся с ROADMAP и `MANUAL_RESULTS.md`.
Документы, которые больше не описывают текущее состояние, перенесены в
`ARCHIVE/` (см. `ARCHIVE/README.md`).

## Назначение проекта

Auraloom — локальное приложение для RP-сервера RedZ (RedM/FiveM):

1. **Звуковая панель** — 31 реплика с мексиканским акцентом, озвученные голосом
   пользователя, доставка в игру (ресурс сервера / виртуальный кабель / плеер).
2. **Живой перевод** — «говоришь по-русски → собеседник слышит твой голос на
   испанском»: Whisper (ASR) → opus-mt (перевод) → TTS-движок (синтез твоим
   голосом). TTS по умолчанию — **ZONOS3-Mini** (Apache-2.0); выбор движка и
   порядок — в разделе «TTS: что чем является» ниже.
3. **Voice Studio** — запись образца голоса, клонирование, профили, проверки
   качества, озвучка текстов.

Всё работает локально, без облака и без интернета (после установки моделей).

## Кратко об архитектуре

```
PySide6 + QML (GUI, app/qtapp)  ──►  app/*.py (ядро, аудио, хоткеи, пути)
        │                                     │
        │ JSON-lines через stdin/stdout        │ subprocess
        ▼                                     ▼
  LiveEngine (Qt-объект)  ──────────►  engine/python.exe tools/live_translate.py
                                        faster-whisper + opus-mt + tts_backends
```

`tools/tts_backends.py` — единый слой синтеза: ZONOS3-Mini (дефолт),
Qwen3-TTS 0.6B/1.7B, MOSS-TTS-Realtime (экспериментально). XTTS-v2 удалён
из коммерческого продукта (CPML, некоммерческая лицензия).

Тяжёлый стек (torch + transformers + coqui-tts) в EXE **не входит**, живёт
отдельно в `%LOCALAPPDATA%\Auraloom\engine`. Подробности —
[ARCHITECTURE.md](ARCHITECTURE.md).

## TTS: что чем является

Документация ниже описывает **пять** TTS-движков, а не один. Разделение по
статусу (сверено с `tools/release_policy.py`, `tools/tts_backends.py` и
`app/qtapp/app_state.py` 2026-12-02):

| Что | Движок | Лицензия | Статус |
|---|---|---|---|
| Рабочая конфигурация и дефолт релиза | ZONOS3-Mini (`zonos3-mini`) | Apache-2.0 (веса), MIT (рантайм) | активен |
| Тестовая сборка RC4 | ZONOS3-Mini + выбор Qwen3-TTS 0.6B/1.7B | Apache-2.0 | активны |
| Коммерческий профиль (`steam_release.flag`) | тот же Apache-дефолт | Apache-2.0 | активен |
| Экспериментальный | MOSS-TTS-Realtime (`moss-tts-realtime`) | Apache-2.0 | доступен, отдельный процесс, ~11 ГБ VRAM |
| Удалён из коммерческого продукта | XTTS-v2 (`xtts`, coqui-tts) | CPML, некоммерческая | не входит в каталог и в поставку (Sprint 25 remediation) |
| Историческое, не действующая функциональность | Piper и голос `es_MX-claude-high` | — | удалено из продукта 2026-11-24; остались только готовые `voices/prompts/*.wav` |

Отсюда два следствия, которые важно не путать:

- **XTTS-v2 не является активным коммерческим движком.** Он не входит в
  поставку, его веса не скачиваются автоматически, а `release_policy.py`
  запрещает выбор, загрузку и синтез без файла `cpml_acceptance.json`.
  Упоминания XTTS в исторических разделах (`CHANGELOG.md`, `ARCHIVE/`,
  записи замеров) описывают прошлую конфигурацию, а не текущую.
- **Piper и его голоса не входят ни в приложение, ни в движок, ни в
  установщик.** `voices/prompts/*.wav` — заранее синтезированные образцы
  произношения, которые проигрываются без Piper; если файла нет, подсказка
  просто не звучит (`app/voice_prompts.py`), а не падает.

## Состояние на 2026-12-05 (Sprint 19/20 — Production Profile & Bundle Findings)

### Подтверждённое состояние

- Актуальные тесты Sprint 19/20: **733 OK, 1 skip** (unittest discover, 2026-12-05). compileall PASS. git diff --check PASS.
- Исторический полный тестовый прогон (Sprint 14/15): 732 OK, 1 skip (2026-12-05) — зафиксирован в `AUDIT/ENGINEERING_READINESS_2026-12/SPRINT_14_REPORT.md`.
- Коммерческая сборка (Sprint 14): `python tools/build_installer.py --edition commercial` выполнена.
  - app.zip: 3001 записей, 290 МБ. Исключённые ресурсы: 0 (player/mp3, prompt_*.wav, tts_ref).
  - engine.zip: 21696 записей, 4.9 ГБ. Тестовые данные: 0 (только 3 легитимных исходника).
  - XTTS: только `app/_internal/tools/xtts_clone.py` (инструментальный модуль, не веса).
  - Piper: 0 файлов.
  - Импорты Engine: torch, torchaudio, transformers, faster_whisper, TTS, librosa, scipy, sentencepiece, qwen_tts — все OK.
- Commercial Release Gate (штатный, без unsafe-флагов): **FAIL (3/4)** — 18 замечаний в `commercial-bundle` (после Sprint 20 без изменений). `commercial-profile` PASS (SHA `a009dc03...`). `apache-default` PASS, `xtts-gate` PASS. Gate PASS не объявляется.
- Диагностический Gate (`--unsafe-test-profile`): FAIL (3/4), 18 замечаний (для сравнения).
- SHA-256 артефактов: см. `AUDIT/ENGINEERING_READINESS_2026-12/SPRINT_14_REPORT.md`.

### Известные ограничения

- Setup.exe (SFX) не собран — Gate заблокировал до упаковки (корректное поведение).
- Аппаратное тестирование не выполнялось.
- Полноценное E2E-тестирование приложения не выполнялось (только импорты и статические проверки).
- `check_distribution.py`: notices FAIL (pre-existing path issue: LICENSES/ лежит в `app/_internal/LICENSES`).

### Подтверждённые технические факты

- Production profile SHA: `a009dc03589501a0226b2bd87eec798d5c0735d0bf65cf1710176ab495eafaf1` (Sprint 19). `verify_production_profile()` PASS, `validate_profile()` PASS.
- `piper-removed` удалён из профиля в Sprint 16; задача закрыта, не является незавершённой.
- Коммерческая сборка (Sprint 14): app.zip 3001 записей / 290 МБ, engine.zip 21696 записей / 4.9 ГБ. XTTS: только `app/_internal/tools/xtts_clone.py` (инструментальный модуль, не веса). Piper: 0 файлов. Импорты Engine OK.
- Embedded binary artifacts (7 файлов) присутствуют в engine site-packages и включены в `ENGINE_REQUIRED` (intervals.msgpack, mel_filters.npz). Остальные (sobol, nfkc*) также в поставке. Их лицензии пакетов известны (ISC, Apache-2.0, BSD-3, Apache-2.0), но доказательств для каждого файла недостаточно (data ≠ code). Не добавлены в профиль.

### Подтверждённые лицензионные сведения

- Qwen3-TTS (0.6B/1.7B/tokenizer): Apache-2.0, attribution → `Documentation/LEGAL/THIRD_PARTY_NOTICES.md` (Copyright Alibaba Cloud). `conditions_verified=true`, статус APPROVED (Sprint 19).
- XTTS-v2: CPML, удалён из коммерческого продукта — не входит в каталог
  и в поставку; backend-код сохранён для истории.
- XTTS fixture (outgoing_ru.wav): CPML, исключена из commercial payload;
  исходный файл в репозитории — исторический артефакт, не распространяется.
- Silero VAD: код MIT (подтверждено). Веса: UNVERIFIED (README badge CC BY-NC 4.0 не является доказательством для конкретного ONNX-файла). `weights_license: UNVERIFIED`, статус `UNVERIFIED` (Sprint 19).
- ZONOS3-Mini/HF, MOSS-TTS-Realtime, MOSS audio tokenizer: CONDITIONAL (условия не верифицированы). MOSS-TTS-Realtime и MOSS audio tokenizer — отдельные компоненты.

### Неподтверждённые сведения

- Лицензия весов Silero VAD v6 (ONNX) — не установлена.
- Права на 18 WAV prompts, 132 MP3, tts_ref — не подтверждены (исключены из commercial payload, но исходные файлы в репозитории).
- Лицензии вложенных данных 7 binary artifacts — не подтверждены (data ≠ code).
- Условия ZONOS3/MOSS (pin_revision, attribution, review_remote_code, remote code, runtime package) — не оформлены evidence.

### Вопросы, требующие решения владельца продукта

- Исключить или заменить XTTS-v2 и XTTS fixture (CPML).
- Исключить или подтвердить права на 18 WAV prompts, 132 MP3, tts_ref.
- Определить, какие компоненты должны присутствовать в коммерческом продукте.
- Принять решение о замене Silero VAD, если лицензия весов не установлена.

### Вопросы, требующие подтверждения правообладателя

- Письменное разрешение на XTTS-v2 / CPML (или замена).
- Лицензия именно используемого ONNX-файла Silero VAD v6.
- Права на голосовые записи (18 WAV, 132 MP3, tts_ref).
- Применимость Unicode License v3 к скомпилированным таблицам SentencePiece.
- Применимость Joe & Kuo 3-clause BSD (с сохранением уведомления) к scipy sobol таблице.

### Классификация 18 findings Sprint 20

Не все 18 findings являются исключительно юридическими блокерами: часть допускает инженерное получение доказательств (upstream, revision, SHA, происхождение) — см. `SPRINT_20_FINDINGS_MATRIX.md`, раздел 1.1 (категории A/B/C). Полная матрица: 18 Gate findings, из них:
- Silero VAD #7 и #11 — один объект (один файл), два Gate finding ID (компонентный статус и bundle-покрытие).
- SentencePiece #15–#18 — четыре разных файла с индивидуальными SHA-256.
- ZONOS3/MOSS #1–#4 — четыре отдельных компонента (код/веса/runtime/remote code).

### Проверки, которые ещё не проводились

- Аппаратное тестирование (микрофон, VB-CABLE, игра, PTT).
- E2E-тестирование приложения.
- Коммерческий выпуск заблокирован штатным Gate (FAIL 3/4, 18 findings); характер оставшихся действий различается и указан в матрице (категории A/B/C).

### Подробные отчёты

- `AUDIT/ENGINEERING_READINESS_2026-12/SPRINT_14_REPORT.md` — верификация коммерческой сборки.
- `AUDIT/ENGINEERING_READINESS_2026-12/FINAL_22_FINDINGS_AUDIT.md` — **исторический** аудит 22 замечаний (Sprint 14/15).
- `AUDIT/ENGINEERING_READINESS_2026-12/NEXT_SPRINT_PLAN.md` — план работ (актуальный, Sprint 19/20/20.1).

## Документы

| Документ | О чём |
|---|---|
| [AI_HANDOFF.md](AI_HANDOFF.md) | **главный документ передачи**: состояние, архитектура, реализовано/проверено/нет, модели, задержки, аудио-маршруты, готовность к релизу, миграция бренда |
| [PROJECT_STATUS.md](PROJECT_STATUS.md) | **краткий статус**: ветка/HEAD, состояние разработки, бенчмарка и очистки, блокеры, текущий этап ROADMAP и следующая задача |
| [PRODUCT_SPECIFICATION.md](PRODUCT_SPECIFICATION.md) | что за продукт, экраны, сценарии, реализовано/запланировано |
| [ARCHITECTURE.md](ARCHITECTURE.md) | подтверждённая кодом архитектура, IPC, состояния, данные |
| [TTS_ENGINES.md](TTS_ENGINES.md) | все пять TTS-движков (ZONOS3-Mini, Qwen3-TTS, MOSS, XTTS-v2): контракт, лицензии, reference, замеры, ограничения |
| [FEATURE_PARITY.md](FEATURE_PARITY.md) | **обязательный**: Legacy ↔ новый UI, что перенесено, что нет |
| [ROADMAP.md](ROADMAP.md) | **единственный актуальный стратегический план**: этапы 0–7, статусы, зависимости, критерии завершения и следующий шаг (сверен 08.12) |
| [BUILD_RETENTION.md](BUILD_RETENTION.md) | **политика хранения сборок**: CURRENT + PREVIOUS + STAGING, где реализована ротация, команды и тесты |
| [AUDIT/AURALOOM_BUILD_RETENTION_2026-12-03.md](AUDIT/AURALOOM_BUILD_RETENTION_2026-12-03.md) | **финальная очистка 03.12**: что удалено (8,37 ГБ), размеры, junction, тесты ротации |
| [AUDIT/AURALOOM_RC4_1_RELEASE_HANDOFF_2026-12-03.md](AUDIT/AURALOOM_RC4_1_RELEASE_HANDOFF_2026-12-03.md) | **RC4.1**: причина ошибки установщика, исправление, тесты, единый ZIP и его SHA-256 |
| [AUDIT/AURALOOM_CR5_RELEASE_HANDOFF_2026-12-03.md](AUDIT/AURALOOM_CR5_RELEASE_HANDOFF_2026-12-03.md) | **CR5**: разбор лога перевода, восстановление MT, честный READY, обновление и проверки сборки |
| [AUDIT/AURALOOM_WORKSPACE_SIZE_AUDIT_2026-12-03.md](AUDIT/AURALOOM_WORKSPACE_SIZE_AUDIT_2026-12-03.md) | **объём рабочей папки**: физический и «кажущийся» размер, junction, дубликаты, классификация |
| [AUDIT/AURALOOM_REPOSITORY_CLEANUP_REPORT_2026-12-03.md](AUDIT/AURALOOM_REPOSITORY_CLEANUP_REPORT_2026-12-03.md) | **очистка 03.12**: что оставлено, перенесено в архив, удалено и чем проверено |
| [ARCHIVE/AURALOOM_ARCHIVE_INDEX.md](ARCHIVE/AURALOOM_ARCHIVE_INDEX.md) | **облачная страховка** исторических сборок: локальная копия `B:\Auraloom-Archive\2026-12-03` удалена 03.12; это не рабочий архив |
| [AUDIT/AURALOOM_VOICE_PROMPTS_DISTRIBUTION_AUDIT_2026-12-02.md](AUDIT/AURALOOM_VOICE_PROMPTS_DISTRIBUTION_AUDIT_2026-12-02.md) | **распространение 18 WAV**: происхождение, статус `UNVERIFIED`, вхождение в коммерческий комплект |
| [AUDIT/ENGINEERING_READINESS_2026-12/SPRINT_14_REPORT.md](AUDIT/ENGINEERING_READINESS_2026-12/SPRINT_14_REPORT.md) | **Sprint 14**: верификация коммерческой сборки, SHA-256 артефактов, Gate 745→22 |
| [AUDIT/ENGINEERING_READINESS_2026-12/FINAL_22_FINDINGS_AUDIT.md](AUDIT/ENGINEERING_READINESS_2026-12/FINAL_22_FINDINGS_AUDIT.md) | **исторический** аудит 22 замечаний (Sprint 14/15): P0/P1/P2 — историческая классификация |
| [AUDIT/ENGINEERING_READINESS_2026-12/NEXT_SPRINT_PLAN.md](AUDIT/ENGINEERING_READINESS_2026-12/NEXT_SPRINT_PLAN.md) | **план работ после Sprint 20.2**: 18 актуальных Gate findings, категории A/B/C, критерии закрытия |
| [AUDIT/AURALOOM_FULL_AUDIT_HANDOFF_2026-12-01.md](AUDIT/AURALOOM_FULL_AUDIT_HANDOFF_2026-12-01.md) | технический и лицензионный разбор 01.12: доказательства, блокеры, план действий |
| [AUDIT/AURALOOM_FULL_AUDIT_HANDOFF_2026-12-02.md](AUDIT/AURALOOM_FULL_AUDIT_HANDOFF_2026-12-02.md) | итог аудита 02.12: что исправлено, что осталось, проверки и SHA |
| [AUDIT/AURALOOM_TESTING_RELEASE_HANDOFF_2026-12-02.md](AUDIT/AURALOOM_TESTING_RELEASE_HANDOFF_2026-12-02.md) | **сборки и комплект тестера 02.12**: версии, SHA-256, проверки, ограничения |
| [AUDIT/AURALOOM_DOCS_AND_VOICE_LICENSE_AUDIT_2026-12-02.md](AUDIT/AURALOOM_DOCS_AND_VOICE_LICENSE_AUDIT_2026-12-02.md) | **сверка документации с кодом и лицензия голоса**: найденные противоречия, доказательства, статус `UNVERIFIED` |
| [TESTING/AURALOOM_EXTERNAL_TESTING_CHECKLIST.md](TESTING/AURALOOM_EXTERNAL_TESTING_CHECKLIST.md) | **чек-лист внешнего тестирования**: 13 разделов, шаги и ожидаемый результат |
| [TESTING/AURALOOM_TESTER_QUICK_START.md](TESTING/AURALOOM_TESTER_QUICK_START.md) | короткая инструкция тестеру: установка, устройства, первый перевод |
| [TESTING/AURALOOM_TEST_REPORT_TEMPLATE.md](TESTING/AURALOOM_TEST_REPORT_TEMPLATE.md) | форма отчёта об ошибке |
| [LEGAL/README.md](LEGAL/README.md) | **лицензионный досье**: модели, зависимости, Qt, VB-CABLE, Steam, SBOM, журнал решений |
| [REPOSITORY_TREE.md](REPOSITORY_TREE.md) | полное дерево репозитория с назначением каталогов |
| [AUDIT_2026-11-19.md](AUDIT_2026-11-19.md) | сводный аудит дельты: состояние, сверка с GitHub, проверки, ограничения |
| [../AUDIT.md](../AUDIT.md) | первый технический аудит (исторический, оставлен для контекста) |
| [ARCHIVE/README.md](ARCHIVE/README.md) | архив: `HANDOFF_2026-11-18.md`, `AUDIT_LEGACY_2026-11-22.md`, `RC2_BUILD_REPORT.md` |
| [MANUAL_RESULTS.md](MANUAL_RESULTS.md) | фактическое прохождение ручных сценариев по разделам |
| [QA_TEST_BUILD.md](QA_TEST_BUILD.md) | чек-лист тест-сборки для тестировщиков: сбор голоса, reference, клон чужого голоса |
| [TEST_PLAN.md](TEST_PLAN.md) | уровни проверок A–E, команды, фактические результаты |
| [CHANGELOG.md](CHANGELOG.md) | подтверждённые изменения с датами |
| [INVESTIGATIONS/MICROPHONE_INPUT_QUALITY.md](INVESTIGATIONS/MICROPHONE_INPUT_QUALITY.md) | расследование 20.11: почему тихая речь распознавалась хуже громкой, замеры до/после, исправление порогов захвата |
| [../README.md](../README.md) | пользовательская инструкция (установка, игра, движок) |
| [../AUDIT.md](../AUDIT.md) | первый технический аудит (исторический документ) |
| [../TESTING.md](../TESTING.md) | заметки по ручному тестированию |

## Карта проекта

```
Auraloom/                    # корень проекта
├── app/                     # исходники приложения
│   ├── voice_studio.py      # точка входа: --ui-old (Tk старый), --ui-new, --ui-qt (по умолчанию)
│   ├── qtapp/               # новый интерфейс: PySide6 + QML
│   │   ├── main.py          # сборка QML-движка, контекст, история, автозапуск
│   │   ├── app_state.py     # состояние UI ↔ ядро (устройства, настройки, движок, фразы)
│   │   ├── live_engine.py   # живой перевод: PTT, непрерывный режим, уровень, состояние
│   │   ├── voice_controller.py # запись образца, дубли, сравнение
│   │   ├── models.py        # модели QML: подсказки, дубли, семплы, история
│   │   └── qml/             # main.qml, pages/*.qml, Auraloom/ (дизайн-система), icons/
│   ├── diagnostics.py       # кольцевой буфер событий и единый диагностический ZIP
│   ├── studio_core.py       # Recorder, reference, запуск движка, раскладка файлов
│   ├── studio_paths.py      # workspace, engine, профили, сидинг, single-instance lock
│   ├── live_client.py       # клиент движка (subprocess + JSON-lines IPC)
│   ├── mic_bridge.py        # мост: микрофон + фразы + TTS → одно устройство
│   ├── wasapi_loopback.py   # захват системного звука (собеседники)
│   ├── incoming_tts.py      # озвучка входящего перевода в наушники
│   ├── cable.py             # VB-CABLE: поиск, установка, устройства
│   ├── hotkeys.py           # глобальные хоткеи (RegisterHotKey)
│   ├── translate.py         # текстовый перевод (fallback)
│   ├── ui/                  # Legacy Tk-интерфейс (3 и 6 вкладок)
│   ├── auraloom_qa.spec     # PyInstaller ONEDIR — единственная спецификация сборки
│   ├── auraloom.spec        # выполняет auraloom_qa.spec (совместимость вызова)
│   └── qt_license_policy    # см. tools/qt_modules.py: какие Qt-модули можно
│                            # ставить в бандл (GPLv3-only вырезаются)
├── tools/                   # CLI: движок перевода, озвучка, проверки, сборка
├── tests/                   # unittest (733 теста, 1 пропущен; проверка 2026-12-05 (Sprint 19/20):
│                            # core 341 OK + 1 skip, ui 304 OK, models 0 + 1 skip)
├── voices/ player/ html/ sounds/ out/   # ресурсы озвучки и плеера
├── lines.json               # 33 фразы: es/ru/en/ow/it, категории, клавиши
├── dist/beta/               # превью-сборки; рабочий ONEDIR-бандл — ../03-ТЕСТОВЫЙ-EXE/Auraloom
└── Documentation/           # этот каталог
```

## Порядок чтения

1. `Documentation/README.md` (этот файл)
2. [AI_HANDOFF.md](AI_HANDOFF.md) — где проект находится сейчас
3. [PRODUCT_SPECIFICATION.md](PRODUCT_SPECIFICATION.md) — что должно работать
4. [FEATURE_PARITY.md](FEATURE_PARITY.md) — что реально работает
5. [ARCHITECTURE.md](ARCHITECTURE.md) — как устроено
6. [TEST_PLAN.md](TEST_PLAN.md) — как проверять
7. [ROADMAP.md](ROADMAP.md) — что делать дальше

## Приоритет источников информации

1. Фактическое поведение локального кода и работающего приложения.
2. Результаты тестов, логи, воспроизводимые проверки.
3. Git-коммиты и содержимое GitHub.
4. Документация проекта (этот каталог, README).
5. Obsidian (`Documents\Obsidian\HermesVault\...\80-Память\10-Проекты\RedZ-Voice-Studio`)
   — история решений и грабли.

При расхождении выигрывает код + тест. Расхождение фиксируется в
[FEATURE_PARITY.md](FEATURE_PARITY.md) или [CHANGELOG.md](CHANGELOG.md).

Известные расхождения памяти Obsidian с фактом (на 2026-11-16):

| Заметка говорит | Факт |
|---|---|
| «5 вкладок Tk: Фразы / Голос / Микрофон / Проверка / В игру» | используется Qt-интерфейс: Главная / Голос / Настройки / История / Фразы |
| Перевод RU→ES через `translate.googleapis.com` | перевод локальный `Helsinki-NLP/opus-mt-ru-es` (CPU) |
| EXE 141.8 МБ | текущая сборка ≈ 316 МБ (добавлены PySide6 + QML) |
| `mic_bridge` смешивает фразы и речь | так и есть, но из нового UI мост включается тумблером в «Настройках» |

## Обязательный процесс разработки

```
READ DOCS → VERIFY REALITY → ONE CONTROLLED CHANGE → TEST → DOCUMENT → GIT CHECKPOINT
```

1. **READ DOCS** — прочитать этот каталог и нужный раздел README.
2. **VERIFY REALITY** — проверить код и запуск, не верить старой документации.
3. **ONE CONTROLLED CHANGE** — одно законченное изменение за раз.
4. **TEST** — статическая проверка + целевой запуск (см. TEST_PLAN).
5. **DOCUMENT** — обновить FEATURE_PARITY / CHANGELOG.
6. **GIT CHECKPOINT** — отдельный осмысленный коммит.

## Статусы

| Статус | Значение |
|---|---|
| `PASS` | проверено и работает (есть лог/тест/воспроизводимый сценарий) |
| `FAIL` | обнаружена неисправность, воспроизведена |
| `UNVERIFIED` | код есть, но работоспособность не проверена |
| `BLOCKED` | проверка невозможна из-за внешнего ограничения (нет устройства, прав, сети) |
| `IN PROGRESS` | работа выполняется |
| `NOT READY` | критерии завершения не выполнены |

Статическая проверка (импорты, линт, чтение кода) **не** даёт `PASS` для
runtime-функции.

## Правила безопасной работы с Git

- Ветка `main` защищена процессом: изменения идут через отдельные ветки.
- Запрещено: `git reset --hard`, `git clean -fd`, `git push --force`,
  принудительное переключение веток, удаление пользовательских файлов.
- Незакоммиченные изменения пользователя не перезаписываются и не откатываются.
- Документационные коммиты содержат только документы.
- Слияние в `main` — только с явного разрешения пользователя.

## Требования к тестированию

Минимум перед коммитом: `python -m compileall app`, `python -m unittest discover -s tests -q`,
`pyside6-qmllint -I app/qtapp/qml <qml>`. Для UI-изменений — визуальная проверка
и проверка запуска (`app/qtapp/test_launch.py`). Для интеграционных изменений —
проверка цепочки «действие → UI → Engine → ответ → отображение».
