# Next Sprint Plan — Auraloom

Дата: 2026-12-05. Ветка: `fix/rc54-mt-download-root-cause-2026-12-04`. HEAD: `e0c610d`.

## 1. Результат проверки коммита

- HEAD: `e0c610d81902cbafd5c0529fdd5c69f1d174e563` — коммит «Add Engineering Readiness audit reports (2026-12-05)» присутствует.
- Ветка: `fix/rc54-mt-download-root-cause-2026-12-04`.
- `git status`: только два неотслеживаемых аудиторских каталога `DEEP_AUDIT_2026-12-04/` и `STORAGE_CLEANUP_2026-12-05/`; исходники не изменены. Повторный коммит не требуется.
- В коммит вошли все 8 отчётов `ENGINEERING_READINESS_2026-12/`: ENGINEERING_READINESS_REPORT, RELEASE_GATE_STATUS, LICENSE_STATUS, PACKAGING_STATUS, TEST_COVERAGE_STATUS, KNOWN_LIMITATIONS, HARDWARE_TEST_PLAN, NEXT_STEPS.
- Pre-existing неотслеживаемые аудиторские каталоги не затронуты.

## 2. Краткое резюме изученных документов

- `RELEASE_GATE_STATUS.md`: обычный Gate 3/4 (steam-marker ожидаемо отсутствует), commercial policy-only PASS 3/3, commercial bundle FAIL (745 замечаний). Обходы Sprint 8 закрыты кодом Sprint 9; остаточные — H-03, M-01, M-02.
- `PACKAGING_STATUS.md`: цепочка `source → app.zip → engine.zip → kit → installer → final artifact`; политика ротации OK; полный rebuild не выполнялся; engine.zip и Setup.exe не разбирались Gate'ом.
- `LICENSE_STATUS.md`: 216 компонентов (151 VERIFIED, 62 VERIFIED_WITH_OBLIGATIONS, 1 BLOCKED, 1 UNVERIFIED, 1 N/A). Блокеры: XTTS-v2 (CPML), 18 WAV prompts (UNVERIFIED), 132 MP3 (UNVERIFIED), tts_ref (UNVERIFIED), XTTS fixture (BLOCKED). Piper удалён; Qt GPLv3-only исключены.
- `ENGINEERING_READINESS_REPORT.md`: compileall PASS; 732 теста OK (1 skip); Gate commercial bundle FAIL; известные обходы закрыты; аппаратное тестирование не выполнялось.
- `NEXT_STEPS.md`: юридические блокеры L-01/L-02/L-05; рекомендуемая последовательность; инженерные правила зафиксированы.

Расхождения с предыдущими спринтами: Sprint 7 отчёт называет zonos3-mini APPROVED, тогда как JSON содержит CONDITIONAL — синхронизация не выполнена (M-04). Sprint 9 закрыл C-01/C-02/C-03/H-01/H-02/H-04/M-03, частично H-03/M-01/M-02.

## 3. Структурированная разбивка 745 замечаний

Запуск: `ci_release_gate.py --commercial --bundle ../03-ТЕСТОВЫЙ-EXE/Auraloom` (HEAD `e0c610d`).

### По семействам замечаний

| Семейство | Кол-во | Причина |
|---|---:|---|
| `status blocks bundle` (UNVERIFIED/BLOCKED/RESEARCH_ONLY/CONDITIONAL) | 311 | Компоненты в составе поставки имеют статус, отличный от APPROVED, и покрыты `bundle_paths` |
| `missing sha256` | 302 | Локальные бинарные/голосовые ресурсы без контрольной суммы (преимущественно player/mp3 и voices/prompts) |
| `unknown binary artifact (model_weights)` | 74 | Файлы в `engine/Lib/site-packages` не покрыты профилем (тестовые данные joblib, pickle, npy, pth и т. п.) |
| `unknown voice resource` | 46 | Голосовые файлы в site-packages (gradio test audio, TTS vocoder sample) и неучтённые WAV/MP3 |
| `zonos3-tts-ref-reference` | 5 | UNVERIFIED reference WAV (tts_ref) |
| `tools-fixture-outgoing-ru-wav` | 4 | BLOCKED XTTS-фикстура (нельзя захэшировать — путь в архиве) |
| `unknown binary artifact (unknown_binary)` | 3 | Бинарные файлы без расширения/неизвестной сигнатуры |
| `silero-vad-v6` | 2 | CONDITIONAL без проверяемых доказательств |
| `zonos3-mini-hf`, `zonos3-mini` | 1+1 | CONDITIONAL без проверяемых доказательств |
| `qwen3-tts-0.6b`, `qwen3-tts-1.7b`, `qwen3-tts-tokenizer-12hz` | 1+1+1 | APPROVED TTS без проверяемых доказательств |
| `moss-tts-realtime`, `moss-audio-tokenizer` | 1+1 | CONDITIONAL без проверяемых доказательств |
| `xtts-v2`, `piper-removed` | 1+1 | BLOCKED/RESEARCH_ONLY в составе |

### По компонентам (топ)

| Компонент | Кол-во | Статус | Причина |
|---|---:|---|---|
| `player-mp3-phrase-audio` | 529 | UNVERIFIED | 132 MP3 реплик звуковой панели (4 языка) не имеют подтверждённых прав |
| `voice-prompts-legacy-18wav` | 73 | UNVERIFIED | 18 legacy WAV prompts (es_MX-claude-high) побайтово в app.zip |
| `unknown binary artifact (model_weights)` | 74 | — | site-packages test data и веса без покрытия профилем |
| `unknown voice resource` | 46 | — | неучтённые голосовые ресурсы в site-packages и проекте |
| `zonos3-tts-ref-reference` | 5 | UNVERIFIED | tts_ref reference WAV |
| `tools-fixture-outgoing-ru-wav` | 4 | BLOCKED | XTTS-фикстура в составе |
| `silero-vad-v6` | 2 | CONDITIONAL | нет проверяемых доказательств (notice + pin revision) |
| TTS-движки (zonos3-*, qwen3-*, moss-*) | 1 каждый | CONDITIONAL/APPROVED | нет проверяемых доказательств выполнения условий |
| `xtts-v2`, `piper-removed` | 1 каждый | BLOCKED/RESEARCH_ONLY | присутствуют в составе поставки |

### Содержимое app.zip / engine.zip

- `app.zip`: содержит `voices/prompts/prompt_*.wav` (18 legacy WAV, UNVERIFIED) и 20 WAV суммарно; MP3-реплики `player/mp3/*.mp3` (132 файла, UNVERIFIED); `voices/prompts/tts_ref/*_reference.wav` (UNVERIFIED).
- `engine.zip`: 55 558 записей; содержит site-packages с тестовыми данными (joblib, gradio, TTS vocoder samples), что порождает 120 «unknown artifact» замечаний. Содержимое не распаковывалось Gate'ом.
- Setup.exe (7-Zip SFX): не разбирался Gate'ом; `verify_sfx()` проверяет только `Auraloom.exe` и `checksums.json`.

### Различие тестового и коммерческого профилей

- Тестовый профиль: допустимы только явно разрешённые для тестирования компоненты; диагностические функции доступны; нет случайного попадания неразрешённых компонентов; состав воспроизводим.
- Коммерческий профиль: только APPROVED; все SHA-256 и revisions зафиксированы; обязательные notices; нет XTTS, Piper и UNVERIFIED voice resources; нет тестовых файлов и пользовательских данных; Gate обязателен на каждом реальном этапе упаковки.
- Текущая сборка `Auraloom-Current` — тестовый профиль (RC5.7); коммерческий профиль не применим до устранения блокеров.

## 4. Список подтверждённых проблем

### P0 — ошибки, способные привести к некорректной или небезопасной поставке

1. **UNVERIFIED/BLOCKED компоненты в составе поставки.** 18 legacy WAV prompts, 132 MP3, tts_ref, XTTS fixture присутствуют в `app.zip` и не имеют подтверждённых прав. Источник: `commercial_release_profile.json` (status UNVERIFIED/BLOCKED), `_classify_entries` в `commercial_profile.py`. Первопричина: компоненты не исключены из payload и не имеют APPROVED-статуса. Минимальное исправление: исключить из коммерческого payload или получить права; Gate должен блокировать. Тест: `test_commercial_profile`, `test_gate_adversarial`. Критерий: commercial-bundle PASS без UNVERIFIED/BLOCKED.

2. **TTS-движки без проверяемых доказательств.** zonos3-mini, zonos3-mini-hf, moss-tts-realtime, moss-audio-tokenizer, silero-vad-v6 (CONDITIONAL) и qwen3-tts-* (APPROVED) имеют `conditions_verified` без структурированных доказательств или с пустыми evidence. Источник: `commercial_release_profile.json`, `_condition_errors` в `commercial_profile.py`. Первопричина: доказательства самодекларированы (M-01). Минимальное исправление: добавить проверяемые артефакты (файл атрибуции, lock-файл, хэш) и привязать к id компонента. Тест: `test_commercial_profile` (регресс на самодекларацию). Критерий: `conditions_verified=true` только при наличии непустых evidence-файлов.

3. **Отсутствие SHA-256 для локальных бинарных ресурсов.** 302 замечания «missing sha256» — голосовые ресурсы и MP3 без контрольной суммы. Источник: `commercial_profile.py` (`_classify_entries`: SHA проверяется только при непустом значении). Первопричина: H-02 — SHA не обязателен. Минимальное исправление: требовать SHA-256 для каждого voice_resource/локального бинарного компонента. Тест: `test_commercial_profile`. Критерий: отсутствие SHA → FAIL.

4. **Неучтённые артефакты в engine.zip.** 120 замечаний (74 model_weights + 46 voice_resource) — тестовые данные joblib/gradio/TTS в site-packages. Источник: `archive_inventory.inspect`, `classify` в `commercial_profile.py`. Первопричина: engine.zip включает полный site-packages (включая tests). Минимальное исправление: исключить тестовые каталоги из payload engine (packaging_rules / build_installer). Тест: `test_packaging_rules`, `test_distribution_gate`. Критерий: engine-bundle без unknown artifacts.

5. **Ревизия/weights_id не сверяются с артефактом.** H-03 — произвольная ревизия проходит. Источник: `commercial_profile.py` (`_revision_errors`: только непустая строка). Первопричина: нет сверки с manifest. Минимальное исправление: сверять ревизию и weights_id с фактическим manifest модели; при невозможности — BLOCKED. Тест: `test_commercial_profile`. Критерий: несовпадение ревизии → FAIL.

### P1 — проблемы воспроизводимости сборки и проверки установщика

6. **Коммерческий Gate не выполнялся на фактическом итоговом артефакте.** Setup.exe не разбирался Gate'ом; `verify_sfx()` проверяет только `Auraloom.exe` и `checksums.json`. Источник: `build_installer.py` (release_gate), `archive_inventory.inspect` (контейнеры). Первопричина: C-02/C-03 (Sprint 8) — частично закрыты Sprint 9, но engine и SFX не полностью покрыты. Минимальное исправление: сканировать payload/engine и итоговый SFX теми же проверками. Тест: `test_distribution_gate`, `kit_smoke`. Критерий: commercial-installer PASS на реальном Setup.exe.

7. **engine.zip не распаковывался при проверке.** 55 558 записей инспектировались по списку имён. Источник: `archive_inventory.inspect` (контейнеры). Минимальное исправление: распаковать и проверить содержимое (уже поддерживается `archive_inventory`, но не вызывается в CI). Тест: `test_gate_adversarial`. Критерий: engine.zip PASS при распаковке.

8. **Расхождение отчёта Sprint 7 с JSON (M-04).** Sprint 7 называет zonos3-mini APPROVED, JSON содержит CONDITIONAL. Источник: `SPRINT_7_REPORT.md`, `commercial_release_profile.json`. Минимальное исправление: синхронизировать отчёт с JSON. Тест: ручная проверка. Критерий: отчёт соответствует JSON.

9. **CI красный (исторически).** `test_ephemeral_cannot_point_into_repository` / cross-disk. Источник: `tests/test_build_retention.py`. В текущем HEAD `_path_contains` обрабатывает cross-disk (ValueError → False). Проверить актуальность. Тест: `test_build_retention`. Критерий: все 19 тестов зелёные (уже OK).

### P2 — улучшения состава пакетов и документации

10. **Content-based детекция (M-02).** Обнаружение по имени/расширению, не по содержимому. Источник: `classify` в `commercial_profile.py` (расширение + сигнатура). Минимальное исправление: magic bytes/заголовки, allowlist TTS-backend. Тест: `test_gate_adversarial`. Критерий: переименованный вес обнаруживается.

11. **CONDITIONAL доказательства (M-01).** Самодекларация. Источник: `_condition_errors`. Минимальное исправление: требовать машинно-проверяемые артефакты. Тест: `test_commercial_profile`. Критерий: CONDITIONAL без evidence → FAIL.

12. **Документация инженерных правил (раздел 7 ТЗ).** Создать/обновить Engineering Readiness checklist, Release checklist, Architecture overview, список известных ограничений, список аппаратных проверок. Уже частично: `ENGINEERING_READINESS_2026-12/*`. Минимальное исправление: дополнить `AGENTS.md` и `Documentation/README.md`. Критерий: документация соответствует коду.

13. **Экран Third-party notices в UI.** Qt LGPL требует уведомлений и доступности исходников Qt. Источник: `LEGAL/THIRD_PARTY_NOTICES.md`, `LEGAL/LICENSE_DECISIONS.md`. Минимальное исправление: добавить экран «О программе» с ссылками. Критерий: UI показывает notices.

## 5. План следующего спринта

### Этап 1 — Юридические блокеры (требуют решения владельца)

- Письменный запрос правообладателю 18 WAV prompts (L-01) или замена WAV (вариант B: исключить из коммерческого профиля).
- Решение по XTTS-v2: разрешение Coqui или полное удаление движка из продукта (L-02).
- Выбор лицензии на код Auraloom (L-05).
- Критерий приёмки: документальное подтверждение или исключение из payload; Gate commercial PASS без BLOCKED/UNVERIFIED.

### Этап 2 — Устранение UNVERIFIED/BLOCKED из payload

- Исключить `voices/prompts/prompt_*.wav`, `player/mp3/*.mp3`, `voices/prompts/tts_ref/*_reference.wav`, `tools/fixtures/outgoing_ru.wav` из коммерческого payload.
- Добавить исключение в `packaging_rules.py` и `build_installer.py`.
- Тесты: `test_packaging_rules`, `test_distribution_gate`, `test_commercial_profile`.
- Критерий приёмки: commercial-bundle без UNVERIFIED/BLOCKED.

### Этап 3 — SHA-256 для всех локальных ресурсов

- Добавить SHA-256 в `commercial_release_profile.json` для voice_resource и model_weights.
- Изменить `_classify_entries`: SHA обязателен → FAIL при отсутствии.
- Тесты: `test_commercial_profile` (регресс на отсутствие SHA).
- Критерий приёмки: missing sha256 → 0.

### Этап 4 — Проверяемые доказательства для CONDITIONAL/APPROVED

- Добавить структурированные evidence-файлы (атрибуция, lock-файл, хэш) для zonos3-*, moss-*, silero-vad-v6, qwen3-tts-*.
- `_condition_errors`: проверять непустоту и существование evidence-файлов.
- Тесты: `test_commercial_profile` (регресс на самодекларацию).
- Критерий приёмки: CONDITIONAL/APPROVED без evidence → FAIL.

### Этап 5 — Очистка engine.zip от тестовых данных

- Исключить `*/tests/*`, `*/test_data/*`, `*.pkl`, `*.npy` тестовые данные из engine payload.
- Обновить `packaging_rules.py` и `build_installer.py`.
- Тесты: `test_packaging_rules`, `test_distribution_gate`.
- Критерий приёмки: engine-bundle без unknown artifacts.

### Этап 6 — Полная проверка Setup.exe

- Распаковать Setup.exe и проверить содержимое Gate'ом.
- Добавить шаг в CI (`release-gate.yml`).
- Тесты: `kit_smoke`, `test_distribution_gate`.
- Критерий приёмки: commercial-installer PASS на реальном Setup.exe.

### Этап 7 — Документация и UI

- Синхронизировать Sprint 7 отчёт с JSON (M-04).
- Добавить экран Third-party notices в UI.
- Обновить `AGENTS.md` и `Documentation/README.md`.
- Критерий приёмки: документация соответствует коду.

## 6. Вопросы, требующие решения владельца проекта

1. **Права на 18 WAV prompts** (`voices/prompts/*.wav`, es_MX-claude-high): отправить письменный запрос правообладателю Space `HirCoir` или заменить WAV на собственные записи / другой голос с подтверждёнными правами?
2. **XTTS-v2**: получить письменное разрешение Coqui (CPML) или полностью удалить движок из продукта и матрицы?
3. **Лицензия на код Auraloom**: выбрать и внести файл лицензии (MIT/Apache-2.0/проприетарная)?
4. **132 MP3 реплик**: подтвердить права на все 4 языка или исключить из коммерческого профиля?
5. **tts_ref reference WAV**: документировать голос-источник или заменить?
6. **Ревизии моделей**: сверять с фактическим manifest или оставить как есть (BLOCKED при невозможности)?

## Ограничения этого этапа

- Исходный код не изменялся.
- Файлы не удалялись и не перемещались.
- Сборка поверх `Auraloom-Current` не запускалась.
- Push/merge не выполнялись.
- Реальные проверки не подменялись результатами policy-only.
- Коммерческая готовность не объявлялась.
