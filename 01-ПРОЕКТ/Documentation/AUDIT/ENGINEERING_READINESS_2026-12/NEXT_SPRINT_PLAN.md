# Next Sprint Plan — Auraloom (актуальное состояние после Sprint 20.2)

> Этот документ содержит одну актуальную часть (ниже) и одну явно обозначенную
> историческую часть (Sprint 14–20.1). Числа 22/21 findings и классификация
> P0/P1/P2 относятся только к исторической части и не являются актуальным планом.
> Актуальное состояние: 18 Gate findings (`commercial-bundle`), Gate FAIL (3/4).

## 1. Текущее состояние (после Sprint 20.2)

- Ветка: `sprint-20.2-final-documentation-alignment-2026-12-05`.
- Базовый commit Sprint 20.1: `cf9fa4ab636175e6c9d08fade545f02c5d9a5978`.
- Production profile SHA-256: `a009dc03589501a0226b2bd87eec798d5c0735d0bf65cf1710176ab495eafaf1` (не изменялся).
- `commercial_profile.py` SHA-256: `b05110ddd7451b720225f72bb2751f4fabd003ff7a198591bc9c5ef366c12391` (не изменялся).
- Gate (штатный): FAIL (3/4) — `commercial-profile` PASS, `commercial-bundle` FAIL (18 findings).
- Тесты: 733 (1 skip), OK. `git diff --check` PASS. Gate PASS не объявляется.
- Коммерческая сборка не планируется до прохождения штатного Gate.

## 2. Оставшиеся 18 findings (актуальный список)

Полная матрица: `SPRINT_20_FINDINGS_MATRIX.md`. Все 18 — `commercial-bundle`.

| # | Компонент | Статус | Категории A/B/C |
|---:|---|---|---|
| 1 | ZONOS3-Mini-HF | CONDITIONAL | A, C |
| 2 | ZONOS3-Mini | CONDITIONAL | A, C |
| 3 | Qwen3-TTS 0.6B | APPROVED (без evidence) | C |
| 4 | Qwen3-TTS 1.7B | APPROVED (без evidence) | C |
| 5 | Qwen3 tokenizer | APPROVED (без evidence) | C |
| 6 | MOSS-TTS-Realtime | CONDITIONAL | A, C |
| 7 | MOSS audio tokenizer | CONDITIONAL | A, C |
| 8 | 18 WAV prompts | UNVERIFIED | A, B |
| 9 | XTTS fixture (outgoing_ru.wav) | BLOCKED (CPML) | A |
| 10 | 132 MP3 | UNVERIFIED | A, B |
| 11 | Silero VAD v6 веса | UNVERIFIED | B, C (один лицензионный объект с #7 матрицы? см. примечание) |
| 12 | librosa intervals.msgpack | не покрыт | C (A опционально) |
| 13 | qwen_tts mel_filters.npz | не покрыт | C |
| 14 | scipy sobol npz | не покрыт | C |
| 15 | sentencepiece nfkc.bin | не покрыт | C, B |
| 16 | sentencepiece nfkc_cf.bin | не покрыт | C, B |
| 17 | sentencepiece nmt_nfkc.bin | не покрыт | C, B |
| 18 | sentencepiece nmt_nfkc_cf.bin | не покрыт | C, B |

Примечание: Silero VAD представлен двумя Gate ID (#7 и #11 в матрице Sprint 20), но это один лицензионный объект (один SHA-256 файла). Не считать двумя независимыми блокерами.

## 3. Группы ответственных действий (категории A/B/C)

- **A — решение владельца продукта:** XTTS-v2/fixture (заменить или исключить), голосовые ресурсы (WAV/MP3/tts_ref), состав коммерческого продукта, замена Silero VAD при отсутствии лицензии весов.
- **B — подтверждение правообладателя или первичный лицензионный документ:** XTTS/CPML, лицензия ONNX-файла Silero VAD v6, права на голосовые записи, применимость Unicode License v3 к таблицам SentencePiece, Joe & Kuo 3-clause BSD к scipy sobol.
- **C — инженерное исследование и оформление evidence:** upstream/revision/SHA/происхождение для librosa, Qwen, SciPy, SentencePiece; evidence-записи ZONOS3/MOSS/Qwen; MIT-notice + pin revision Silero VAD.

Категории назначаются по необходимым действиям, а не по типу компонента. Один finding может иметь несколько категорий с обоснованием.

## 4. Зависимости и необходимые решения

- XTTS-v2 (#5 в матрице Sprint 20) и fixture (#9): разделять решение о замене движка и необходимость письменного разрешения на коммерческое использование.
- WAV/MP3/tts_ref (#6, #8, #10): отдельно — проверка происхождения и прав, решение о замене/исключении, внешнее разрешение только если действительно необходимо.
- Silero #7/#11: общий путь проверки (код MIT подтверждён; лицензия весов не подтверждена).
- SentencePiece #15–#18: общий вопрос Unicode License не смешивать с доказательством происхождения каждого файла; четыре файла с индивидуальными SHA.
- librosa, Qwen, SciPy: не требовать обращения к правообладателю там, где вопрос решается исследованием upstream, revision, notices и точного происхождения данных.

## 5. Критерии закрытия блокеров

- `check_bundle` не выдаёт строку для компонента.
- Компонент отсутствует в профиле либо переведён в APPROVED с evidence-записями.
- Все условия компонента имеют `verified` evidence.
- Все пути payload покрыты APPROVED-компонентами.
- `commercial-profile` PASS и `commercial-bundle` PASS → Gate 0 замечаний.
- Gate PASS объявляется только при фактическом штатном PASS.

## 6. Что пока запрещено делать

- Коммерческая сборка / Setup.exe до Gate PASS.
- Изменение production profile SHA или Gate правил.
- Изменение лицензионных статусов без новых доказательств.
- Удаление/замена моделей, аудио, fixtures без решения владельца.
- Merge в `main`.
- Объявление Gate PASS без фактического штатного PASS.

---

## Историческая часть (Sprint 14–20.1)

> Ниже сохранены исторические сведения (включая числа 22/21 findings и
> классификацию P0/P1/P2) для аудита. Они не являются актуальным планом.

## Статус после Sprint 16 (2026-12-05)

- **#10 (piper-removed): РЕШЁН** — запись удалена из `commercial_release_profile.json`. Gate: 22 → 21 замечание.
- **#16-#22 (7 unknown binary artifacts): НЕ РЕШЕНЫ** — недостаточно доказательств для добавления в профиль. Исследование проведено; gaps документированы ниже.
- **#11/#15 (Silero VAD): НЕ РЕШЕНЫ** — требуют MIT-notice + pin revision + evidence. Не изменены.
- **#8, #9, #12, #13, #14 (P0 юридические): НЕ РЕШЕНЫ** — требуют решения владельца.
- **#1-#7 (P2 evidence): НЕ РЕШЕНЫ** — требуют заполнения evidence-записей.
- Gate по-прежнему FAIL (21 замечание). Gate PASS не объявляется.


Дата: 2026-12-05. База: Sprint 14, commit `601238bf35a8b8660ae5ba85add70e504c380319`.

Источник замечаний: `FINAL_22_FINDINGS_AUDIT.md` + `SPRINT_14_REPORT.md`. Всего уникальных замечаний: **22**.

## Статус после Sprint 17 (2026-12-05)

- **Лицензионное досье TTS:** Создан `SPRINT_17_TTS_LICENSE_EVIDENCE_AUDIT.md` с полной таблицей 8 компонентов, первичными источниками, SHA, лицензиями кода/весов/артефактов.
- **Qwen3-TTS (0.6B/1.7B/tokenizer):** `VERIFIED` (Apache-2.0 код + веса). Подтверждено HF API.
- **ZONOS3-Mini / ZONOS3-Mini-HF:** `VERIFIED_WITH_OBLIGATIONS` (Apache-2.0 веса + MIT код + third-party: AntSpeaker, Transformers, torchaudio).
- **MOSS-TTS-Realtime:** `VERIFIED` (Apache-2.0 код+веса) / `CONDITIONAL` (remote code + runtime package). **MOSS audio tokenizer:** `VERIFIED` (Apache-2.0 код+веса).
- **XTTS-v2:** `BLOCKED` (CPML, non-commercial). Без изменений.
- **Silero VAD v6:** `UNVERIFIED` — обнаружен конфликт: код MIT (LICENSE file), веса возможно CC BY-NC 4.0 (README badge). Потенциально `BLOCKED`. Профиль не изменялся.
- **7 unknown binary artifacts:** Доказательств недостаточно. Лицензии пакетов известны, но data ≠ code. Не добавлены в профиль.
- **Release Gate:** по-прежнему FAIL (21 замечание). Не изменялся.
- **commercial_release_profile.json:** не изменялся.


## Статус после Sprint 18 (2026-12-05)

- **Сквозная сверка:** Документация, лицензионное досье, профиль и Gate сверены. Обнаружено 7 противоречий.
- **Gate:** 21 замечание (подтверждено фактическим запуском с --unsafe-test-profile).
- **Profile SHA mismatch:** PRODUCTION_PROFILE_SHA256 в commercial_profile.py не совпадает с фактическим SHA профиля (Sprint 16 изменил профиль, но не обновил SHA).
- **Qwen3-TTS:** APPROVED в профиле, но без evidence-записей (conditions как строки, не dict).
- **ZONOS3-Mini/HF:** CONDITIONAL, conditions не верифицированы.
- **MOSS-TTS-Realtime:** CONDITIONAL (remote code, runtime package). Отдельно от MOSS audio tokenizer.
- **MOSS audio tokenizer:** CONDITIONAL в профиле, VERIFIED в аудите Sprint 17. Расхождение.
- **Silero VAD v6:** UNVERIFIED — код MIT, веса возможно CC BY-NC 4.0 (README badge). Конфликт не разрешён.
- **7 unknown binary artifacts:** Не в профиле. Лицензии пакетов ≠ лицензии файлов.
- **XTTS-v2:** BLOCKED (CPML). Без изменений.
- **commercial_release_profile.json:** не изменялся.
- **commercial_profile.py:** не изменялся (SHA mismatch задокументирован).


## Арифметика 22 vs 23 назначений

В сводке Sprint 14 указано: P0 (6) + P1 (9) + P2 (8) = **23 назначения** при 22 уникальных замечаниях.

**Причина расхождения:** замечание **Silero VAD** (ID #11 и #15) учитывается в двух категориях:

- **#11** (`silero-vad-v6: CONDITIONAL without verified evidence`) — категория **P2**: отсутствие evidence (MIT notice + pin revision не верифицированы).
- **#15** (`silero-vad-v6: status CONDITIONAL blocks bundle (engine/.../silero_vad_v6.onnx)`) — категория **P1**: техническая проблема (файл блокируется из-за статуса компонента).

Это одно замечание (#11/#15) с двумя аспектами: юридическим (P2 — evidence) и техническим (P1 — файл не может быть APPROVED, пока компонент CONDITIONAL). Оба аспекта должны быть устранены для закрытия замечания.

Таким образом: 22 уникальных замечания = 6 (P0) + 8 (P2, включая #11) + 9 (P1, включая #15) − 1 (Silero VAD учтён дважды) = 22. Классификация корректна; дублирование Silero VAD объяснено, а не скрыто.

---

## Направление A — Решения владельца проекта

### A-1. XTTS-v2 CPML (#8)

- **ID:** #8
- **Категория:** P0
- **Тип:** юридическая
- **Причина:** XTTS-v2 распространяется под CPML (Coqui Public Model License), несовместимой с коммерческим распространением. `commercial_use: prohibited`, `redistribution: prohibited`.
- **Что сделать:** Владелец принимает решение: (а) получить коммерческую лицензию у Coqui, (б) удалить компонент из профиля (XTTS уже исключён из payload), (в) заменить движок.
- **Доказательства для закрытия:** Лицензионный договор или документальное подтверждение исключения из продукта.
- **Проверка:** `check_bundle` не выдаёт `xtts-v2: status BLOCKED`; компонент отсутствует в профиле либо переведён в APPROVED с доказательствами.
- **Зависимости:** Нет.
- **Решение принимает:** Владелец проекта.
- **Критерий закрытия:** Компонент не блокирует Gate.

### A-2. 18 WAV prompts (#9)

- **ID:** #9
- **Категория:** P0
- **Тип:** юридическая / решение владельца
- **Причина:** Права на 18 WAV-промптов не подтверждены. Статус UNVERIFIED.
- **Что сделать:** Владелец подтверждает права на аудио или принимает решение о замене промптов.
- **Доказательства:** Документ, подтверждающий права на голос/аудио, или решение о замене.
- **Проверка:** `check_bundle` не выдаёт строку; компонент удалён или APPROVED с evidence.
- **Зависимости:** Нет.
- **Решение принимает:** Владелец проекта.
- **Критерий закрытия:** Компонент не блокирует Gate.

### A-3. 132 MP3 (#12)

- **ID:** #12
- **Категория:** P0
- **Тип:** юридическая / решение владельца
- **Причина:** Права на 132 MP3-фразы не подтверждены.
- **Что сделать:** Владелец подтверждает права или принимает решение о замене аудио.
- **Доказательства:** Документ, подтверждающий права, или решение о замене.
- **Проверка:** `check_bundle` не выдаёт строку.
- **Зависимости:** Нет.
- **Решение принимает:** Владелец проекта.
- **Критерий закрытия:** Компонент не блокирует Gate.

### A-4. tts_ref (#14)

- **ID:** #14
- **Категория:** P0
- **Тип:** юридическая / решение владельца
- **Причина:** Права на tts_ref WAV не подтверждены.
- **Что сделать:** Владелец подтверждает права или принимает решение о замене.
- **Доказательства:** Документ, подтверждающий права, или решение о замене.
- **Проверка:** `check_bundle` не выдаёт строку.
- **Зависимости:** Нет.
- **Решение принимает:** Владелец проекта.
- **Критерий закрытия:** Компонент не блокирует Gate.

### A-5. XTTS fixture (#13)

- **ID:** #13
- **Категория:** P0
- **Тип:** юридическая (CPML)
- **Причина:** `tools/fixtures/outgoing_ru.wav` является выходом XTTS-v2 (CPML).
- **Что сделать:** Владелец принимает решение: удалить фикстуру из репозитория или заменить на не-CPML образец.
- **Доказательства:** Решение владельца + подтверждение, что файл удалён/заменён.
- **Проверка:** `check_bundle` не выдаёт строку; файл отсутствует в payload.
- **Зависимости:** A-1 (XTTS-v2).
- **Решение принимает:** Владелец проекта.
- **Критерий закрытия:** Компонент не блокирует Gate.

### A-6. Прочие ресурсы, требующие подтверждения прав

- **ID:** #9, #12, #14 (уже покрыты выше) + любые будущие ресурсы с UNVERIFIED-статусом.
- **Категория:** P0/P2
- **Тип:** юридическая
- **Что сделать:** Владелец проводит аудит всех UNVERIFIED-ресурсов и принимает решение для каждого.
- **Доказательства:** Документальное подтверждение прав для каждого ресурса.
- **Проверка:** Все UNVERIFIED-компоненты в профиле имеют статус APPROVED или удалены.
- **Зависимости:** A-1..A-5.
- **Решение принимает:** Владелец проекта.
- **Критерий закрытия:** Нет UNVERIFIED-компонентов в профиле.

---

## Направление B — Технические задачи

### B-1. Устаревшая запись piper-removed (#10) — **РЕШЕНО в Sprint 16**

- **ID:** #10
- **Категория:** P0 (по статусу) / технически устранимо
- **Тип:** ошибка/устаревшая запись профиля
- **Причина:** Компонент `piper-removed` имеет статус RESEARCH_ONLY и `bundle_paths: []` (Piper удалён из продукта 2026-11-24). Запись осталась в профиле и блокирует Gate.
- **Что сделать:** ✅ Выполнено в Sprint 16 — компонент удалён из `commercial_release_profile.json`. Piper отсутствует в коде, payload и тестах профиля.
- **Доказательства:** Подтверждение, что Piper отсутствует в коде и payload (проверено: 0 piper в app.zip).
- **Проверка:** `check_bundle` не выдаёт `piper-removed: status RESEARCH_ONLY`; компонент отсутствует в профиле.
- **Зависимости:** Нет.
- **Решение принимает:** Freebuff (техническая задача, не требует юридического решения).
- **Критерий закрытия:** Компонент отсутствует в профиле.

### B-2. Profile coverage — 7 unknown binary artifacts (#16-#22) — **НЕ РЕШЕНЫ (Sprint 16)**

- **ID:** #16, #17, #18, #19, #20, #21, #22
- **Категория:** P1
- **Тип:** техническая (непокрытые пути)
- **Причина:** 7 файлов runtime-данных не попадают ни под один `bundle_paths`:
  - `engine/Lib/site-packages/librosa/core/intervals.msgpack`
  - `engine/Lib/site-packages/qwen_tts/core/tokenizer_25hz/vq/assets/mel_filters.npz`
  - `engine/Lib/site-packages/scipy/stats/_sobol_direction_numbers.npz`
  - `engine/Lib/site-packages/sentencepiece/package_data/nfkc.bin`
  - `engine/Lib/site-packages/sentencepiece/package_data/nfkc_cf.bin`
  - `engine/Lib/site-packages/sentencepiece/package_data/nmt_nfkc.bin`
  - `engine/Lib/site-packages/sentencepiece/package_data/nmt_nfkc_cf.bin`
- **Что сделать:** Добавить компонент(ы) в профиль с `bundle_paths` покрывающими эти пути и sha256 каждого файла. Лицензии: librosa (ISC), qwen_tts (Apache-2.0), scipy (BSD-3), sentencepiece (Apache-2.0) — все совместимы.
- **Доказательства:** sha256 каждого файла + лицензионное подтверждение.
- **Проверка:** `check_bundle` не выдаёт `unknown binary artifact` для этих путей.
- **Зависимости:** Нет.
- **Решение принимает:** Freebuff.
- **Критерий закрытия:** Все 7 файлов покрыты APPROVED-компонентами.

#### Результаты исследования Sprint 16 (7 файлов)

| # | Файл | Пакет | Лицензия (METADATA) | SHA-256 | LICENSE-файл в dist-info | Runtime-необходимость | Evidence | Решение |
|---:|---|---|---|---|---|---|---|---|
| 16 | `librosa/core/intervals.msgpack` | librosa 1.0.0 | ISC | `fb2159492485c1786798349ab9655c0665d26d6ce7a98228550adccd59e2a941` | Да (LICENSE.md) | Да (librosa intervals) | Лицензия кода ISC; файл — данные, лицензия не подтверждена отдельно | **НЕ ДОБАВЛЕН** — недостаточно доказательств |
| 17 | `qwen_tts/.../mel_filters.npz` | qwen_tts 0.1.1 | Apache-2.0 | `7450ae70723a5ef9d341e3cee628c7cb0177f36ce42c44b7ed2bf3325f0f6d4c` | Да (LICENSE) | Да (Qwen TTS mel-фильтры) | Лицензия кода Apache-2.0; файл — данные | **НЕ ДОБАВЛЕН** — недостаточно доказательств |
| 18 | `scipy/stats/_sobol_direction_numbers.npz` | scipy 1.18.1 | BSD-3-Clause | `4859931147d42ce465b8605cb277f957d98b839d03194fdf06579357906d193b` | Да (LICENSE.txt) | Да (scipy sobol) | Лицензия кода BSD-3; файл — данные (Sobol direction numbers) | **НЕ ДОБАВЛЕН** — недостаточно доказательств |
| 19 | `sentencepiece/.../nfkc.bin` | sentencepiece 0.2.3 | Apache-2.0 | `7e46d9e08af4b6a37991b04fb8388644c1595a0abcd0f26d6a5d575e2a3663ea` | **Нет** (нет LICENSE в dist-info) | Да (Unicode нормализация) | Лицензия кода Apache-2.0; **нет LICENSE-файла**; файл — данные Unicode | **НЕ ДОБАВЛЕН** — недостаточно доказательств |
| 20 | `sentencepiece/.../nfkc_cf.bin` | sentencepiece 0.2.3 | Apache-2.0 | `d8dfef3d6db0eef0742f8b55a73aee7fce6c1e21d26a09b8d3d4b52c42a791cb` | **Нет** | Да | Аналогично #19 | **НЕ ДОБАВЛЕН** — недостаточно доказательств |
| 21 | `sentencepiece/.../nmt_nfkc.bin` | sentencepiece 0.2.3 | Apache-2.0 | `1e2c7b43d3ee9755ceaa2ac335e253d8703604e0249ee1e81156c92b46423844` | **Нет** | Да | Аналогично #19 | **НЕ ДОБАВЛЕН** — недостаточно доказательств |
| 22 | `sentencepiece/.../nmt_nfkc_cf.bin` | sentencepiece 0.2.3 | Apache-2.0 | `2c03512e62f9ed965ec90d85314211b63b5b8aa0395311ea2147eec9ff738907` | **Нет** | Да | Аналогично #19 | **НЕ ДОБАВЛЕН** — недостаточно доказательств |

**Причина нерешённости:** лицензия исходного кода пакета не доказывает автоматически лицензию весов или сторонних данных. Для каждого файла требуется:
- Подтверждение, что конкретный data-файл распространяется под той же лицензией, что и код пакета.
- Для sentencepiece: отсутствие LICENSE-файла в dist-info делает доказательство ещё слабее (файлы — таблицы Unicode-нормализации, производные от Unicode Character Database).

**Что нужно для закрытия:** документальное подтверждение лицензии для каждого файла (LICENSE-файл, NOTICE, или явное указание в METADATA/README пакета).


### B-3. Silero VAD (#11, #15) — **ОБНОВЛЕНО Sprint 18**
**Предупреждение:** README badge Silero VAD указывает CC BY-NC 4.0 для весов. Код MIT (LICENSE file). Лицензия весов не подтверждена — потенциально BLOCKED. Источник предупреждения: README badge (https://github.com/snakers4/silero-vad#readme). SHA-256 файла зафиксирован: 4cbf549b8326f60f80f2536d9eefeb450a9abe83365a098031c89719f1be17d2. См. `SPRINT_17_TTS_LICENSE_EVIDENCE_AUDIT.md`, раздел 3.8 и `SPRINT_18_PROFILE_EVIDENCE_CONSISTENCY_AUDIT.md`, раздел 4.5.

- **ID:** #11, #15
- **Категория:** P2 (evidence) + P1 (файл)
- **Тип:** отсутствие evidence + техническая
- **Причина:** Компонент `silero-vad-v6` (MIT) имеет 2 условия в статусе `pending`: `add_mit_notice` и `pin_model_revision`. Файл `silero_vad_v6.onnx` (sha256 совпадает) блокируется, т.к. компонент CONDITIONAL.
- **Что сделать:** (1) Добавить MIT-notice в `LICENSES/` (упаковка). (2) Закрепить ревизию модели (документация). (3) Перевести условия в `verified` с evidence-записями.
- **Доказательства:** MIT-notice в LICENSES/ + зафиксированная ревизия модели + evidence-записи.
- **Проверка:** `check_bundle` не выдаёт `silero-vad-v6: CONDITIONAL without verified evidence` и `silero-vad-v6: status CONDITIONAL blocks bundle`.
- **Зависимости:** Нет.
- **Решение принимает:** Freebuff (техническая) + Владелец (подтверждение MIT).
- **Критерий закрытия:** Оба замечания (#11 и #15) сняты.

### B-4. Подтверждение фактического состава коммерческого payload

- **ID:** Все 22 (верификация)
- **Категория:** P1 (верификация)
- **Тип:** техническая
- **Причина:** Необходимо подтвердить, что исключения Sprint 13 применяются ко всем путям, обязательные runtime-файлы не исключены, manifest и checksums соответствуют.
- **Что сделать:** Повторная полная сборка + Gate после устранения B-1..B-3. Проверка SHA-256 артефактов.
- **Доказательства:** Gate PASS (0 замечаний) + совпадение SHA-256.
- **Проверка:** `check_bundle` возвращает 0 ошибок; SHA-256 совпадают с manifest.
- **Зависимости:** B-1, B-2, B-3, A-1..A-6.
- **Решение принимает:** Freebuff.
- **Критерий закрытия:** Gate PASS.

---

## Направление C — Evidence и лицензирование

### C-1. ZONOS3-Mini / ZONOS3-Mini-HF (#1, #2)

- **ID:** #1, #2
- **Категория:** P2
- **Тип:** отсутствие evidence
- **Причина:** Условия `pin_revision`, `review_remote_code`, `attribution` (HF) и `pin_revision`, `attribution` (Mini) не верифицированы (`conditions_verified: False`).
- **Что сделать:** Заполнить evidence-записи: зафиксировать ревизию модели, задокументировать review remote code, подтвердить attribution.
- **Доказательства:** Evidence-записи с `verified_at`, `result: verified`, `component`.
- **Проверка:** `check_bundle` не выдаёт `zonos3-mini: CONDITIONAL without verified evidence`.
- **Зависимости:** Нет.
- **Решение принимает:** Freebuff (техническая) + Владелец (подтверждение лицензии Apache-2.0 весов).
- **Критерий закрытия:** Условия верифицированы.

### C-2. Qwen3-TTS 0.6B / 1.7B / tokenizer (#3, #4, #5)

- **ID:** #3, #4, #5
- **Категория:** P2
- **Тип:** отсутствие evidence
- **Причина:** Статус APPROVED, условие `attribution`, `conditions_verified: True`, но evidence-запись пуста (gate: "condition #1 has no evidence record").
- **Что сделать:** Заполнить evidence-запись для условия `attribution` (Apache-2.0).
- **Доказательства:** Evidence-запись с `verified_at`, `result: verified`.
- **Проверка:** `check_bundle` не выдаёт `qwen3-tts-*: APPROVED engine without verifiable evidence`.
- **Зависимости:** Нет.
- **Решение принимает:** Freebuff.
- **Критерий закрытия:** Evidence заполнена.

### C-3. MOSS-TTS-Realtime / MOSS audio tokenizer (#6, #7)

- **ID:** #6, #7
- **Категория:** P2
- **Тип:** отсутствие evidence
- **Причина:** Условия `pin_revision`, `review_remote_code`, `attribution`, `install_runtime_package` (Realtime) и `pin_revision`, `review_remote_code`, `attribution` (tokenizer) не верифицированы.
- **Что сделать:** Заполнить evidence-записи для всех условий.
- **Доказательства:** Evidence-записи с `verified_at`, `result: verified`.
- **Проверка:** `check_bundle` не выдаёт `moss-tts-realtime: CONDITIONAL without verified evidence`.
- **Зависимости:** Нет.
- **Решение принимает:** Freebuff (техническая) + Владелец (подтверждение лицензии Apache-2.0).
- **Критерий закрытия:** Условия верифицированы.

### C-4. Silero VAD — evidence (#11)

- См. B-3 (направление B). Evidence-часть: заполнить evidence для `add_mit_notice` и `pin_model_revision`.

---

## Таблица всех 22 замечаний

| ID | Категория | Тип | Краткое описание | Доказательства для закрытия | Критерий закрытия |
|---:|---|---|---|---|---|
| 8 | P0 | Юридическая | XTTS-v2 BLOCKED (CPML) | Лицензионный договор или удаление из профиля | Компонент не блокирует Gate |
| 9 | P0 | Юридическая/решение владельца | 18 WAV UNVERIFIED | Подтверждение прав или замена | Компонент не блокирует Gate |
| 10 | P0 | Ошибка профиля | piper-removed RESEARCH_ONLY (неактуально) | ✅ РЕШЕНО Sprint 16: компонент удалён из профиля | Компонент отсутствует в профиле |
| 12 | P0 | Юридическая/решение владельца | 132 MP3 UNVERIFIED | Подтверждение прав или замена | Компонент не блокирует Gate |
| 13 | P0 | Юридическая (CPML) | XTTS fixture BLOCKED | Решение владельца + удаление/замена | Компонент не блокирует Gate |
| 14 | P0 | Юридическая/решение владельца | tts_ref UNVERIFIED | Подтверждение прав или замена | Компонент не блокирует Gate |
| 1 | P2 | Отсутствие evidence | ZONOS3-Mini-HF CONDITIONAL | Evidence: pin_revision, review_remote_code, attribution | Условия верифицированы |
| 2 | P2 | Отсутствие evidence | ZONOS3-Mini CONDITIONAL | Evidence: pin_revision, attribution | Условия верифицированы |
| 3 | P2 | Отсутствие evidence | Qwen3-TTS 0.6B APPROVED без evidence | Evidence: attribution | Evidence заполнена |
| 4 | P2 | Отсутствие evidence | Qwen3-TTS 1.7B APPROVED без evidence | Evidence: attribution | Evidence заполнена |
| 5 | P2 | Отсутствие evidence | Qwen tokenizer APPROVED без evidence | Evidence: attribution | Evidence заполнена |
| 6 | P2 | Отсутствие evidence | MOSS-TTS-Realtime CONDITIONAL | Evidence: pin_revision, review_remote_code, attribution, install_runtime_package | Условия верифицированы |
| 7 | P2 | Отсутствие evidence | MOSS audio tokenizer CONDITIONAL | Evidence: pin_revision, review_remote_code, attribution | Условия верифицированы |
| 11 | P2 | Отсутствие evidence | Silero VAD CONDITIONAL | Evidence: add_mit_notice, pin_model_revision | Условия верифицированы |
| 15 | P1 | Техническая | Silero VAD файл блокируется статусом | MIT-notice в LICENSES/ + pin revision | Файл покрыт APPROVED-компонентом |
| 16 | P1 | Техническая | librosa intervals.msgpack не покрыт | bundle_paths + sha256 + лицензия ISC | Файл покрыт APPROVED-компонентом |
| 17 | P1 | Техническая | qwen_tts mel_filters.npz не покрыт | bundle_paths + sha256 + лицензия Apache-2.0 | Файл покрыт APPROVED-компонентом |
| 18 | P1 | Техническая | scipy sobol npz не покрыт | bundle_paths + sha256 + лицензия BSD-3 | Файл покрыт APPROVED-компонентом |
| 19 | P1 | Техническая | sentencepiece nfkc.bin не покрыт | bundle_paths + sha256 + лицензия Apache-2.0 | Файл покрыт APPROVED-компонентом |
| 20 | P1 | Техническая | sentencepiece nfkc_cf.bin не покрыт | bundle_paths + sha256 + лицензия Apache-2.0 | Файл покрыт APPROVED-компонентом |
| 21 | P1 | Техническая | sentencepiece nmt_nfkc.bin не покрыт | bundle_paths + sha256 + лицензия Apache-2.0 | Файл покрыт APPROVED-компонентом |
| 22 | P1 | Техническая | sentencepiece nmt_nfkc_cf.bin не покрыт | bundle_paths + sha256 + лицензия Apache-2.0 | Файл покрыт APPROVED-компонентом |

---

## Проверка происхождения build/beta/dist/setup.exe и Uninstall.exe

В Sprint 14 коммерческий SFX **не был собран** — Gate заблокировал до упаковки. Файлы `build/beta/dist/setup.exe` (SHA-256: `69d776d0fbc07fd5ea2156796dfcd75f50c94001def43947617523329de076d9`) и `Uninstall.exe` (SHA-256: `ac25837066ed0bc36adba1766f4cc8c6cd024a9b0f7afd7465625194036deba0`) являются артефактами **старой** сборки (до Sprint 14), а не результатом коммерческой сборки.

**Не допускать смешения:** при повторной коммерческой сборке SFX будет собран только после Gate PASS. Старые файлы не должны использоваться как результат Sprint 14.

---

## Проверки документации

- Ссылки между документами проверены: README → SPRINT_14_REPORT, FINAL_22_FINDINGS_AUDIT, NEXT_SPRINT_PLAN.
- README обновлён: дата 2026-12-05, тесты 732 (1 skip), статус Gate FAIL 22, юридические блокеры, незавершённые задачи, непроведённые проверки.
- Все 22 замечания учтены в NEXT_SPRINT_PLAN.md с категорией, типом, причиной, действием, доказательствами, проверкой, зависимостями, ответственным, критерием закрытия.
- Исходный код и Release Gate не изменялись.
- main не изменялась.

---

## Нерешённые вопросы, требующие решения владельца

1. XTTS-v2: получить коммерческую лицензию или удалить из продукта.
2. 18 WAV prompts: подтвердить права или заменить.
3. 132 MP3: подтвердить права или заменить.
4. tts_ref: подтвердить права или заменить.
5. XTTS fixture: удалить или заменить.
6. Подтвердить лицензии Apache-2.0/MIT для ZONOS3-Mini, Qwen3-TTS, MOSS, Silero VAD весов (лицензия кода ≠ лицензия весов).
7. `piper-removed` удалён из профиля в Sprint 16 (#10 решён). Вопрос снят.


## Статус после Sprint 19 (2026-12-05)

- **Production Profile Integrity:** PRODUCTION_PROFILE_SHA256 обновлён на фактический SHA производственного профиля. Причина расхождения: Sprint 16 изменил профиль (удалил `piper-removed`), но не обновил закреплённый SHA. Проверка целостности не ослаблена, fail-closed сохранён.
- **Qwen3-TTS (0.6B/1.7B/tokenizer):** conditions переведены из строк в структурированные evidence-записи; evidence указывает на реальный локальный документ `Documentation/LEGAL/THIRD_PARTY_NOTICES.md` (attribution Apache-2.0, Copyright Alibaba Cloud). `conditions_verified=true`. Статус остаётся APPROVED, но теперь подтверждён проверяемыми доказательствами.
- **MOSS Audio Tokenizer:** остаётся CONDITIONAL. Лицензия Apache-2.0 подтверждена (Sprint 17), но условия (`pin_revision`, `review_remote_code`, `attribution`) не оформлены структурированными evidence-записями. Remote code отсутствует (по аудиту Sprint 17). Статус и условия не повышены до APPROVED.
- **MOSS-TTS-Realtime:** остаётся CONDITIONAL (remote code + runtime package). Отдельно от audio tokenizer.
- **Silero VAD v6:** код MIT (подтверждено), лицензия весов не подтверждена. Заявление `weights_license: MIT` убрано; установлено `weights_license: UNVERIFIED`, `commercial_use: unverified`, `redistribution: unverified`, `status: UNVERIFIED`. Компонент остаётся блокирующим.
- **ZONOS3-Mini/HF:** остаются CONDITIONAL (условия не верифицированы). Без изменений.
- **7 unknown binary artifacts, XTTS-v2, legacy WAV/MP3, tts_ref:** вне scope Sprint 19. Без изменений.
- **Release Gate (штатный):** FAIL (3/4) — `commercial-profile` PASS, `commercial-bundle` FAIL (18 замечаний). SHA-блокер устранён.
- **Release Gate (диагностический):** FAIL (3/4) — 18 замечаний.
- **Тесты:** 70 тестов commercial profile + gate adversarial — PASS. compileall PASS. git diff --check PASS.
- **Gate PASS не объявляется.** Merge в main не выполнялся.

## Статус после Sprint 20 (2026-12-05)

- **Findings `commercial-bundle`:** 18 замечаний полностью классифицированы (`SPRINT_20_FINDINGS_MATRIX.md`). Доказуемых технических дефектов (неправильные пути, неверные SHA, расхождения профиля/payload) не обнаружено. Все 18 — лицензионные/статусные блокеры, требующие решения владельца или правообладателя.
- **7 unknown binary artifacts:** исследованы upstream и происхождение; обновлён `THIRD_PARTY_NOTICES.md` (раздел «Embedded data files») с атрибуциями и оговорками. В профиль не добавлены (нет достаточных доказательств).
- **Release Gate (штатный):** FAIL (3/4) — 18 замечаний. Без изменений.
- **Release Gate (диагностический):** FAIL (3/4) — 18 замечаний.
- **Тесты:** 733 (1 skip), OK. compileall PASS. git diff --check PASS.
- **Gate PASS не объявляется.** Merge в main не выполнялся.
- **Следующие шаги (владелец):** XTTS/CPML, голосовые ресурсы, Silero VAD веса, ZONOS3/MOSS evidence, 7 unknown binary artifacts.

## Статус после Sprint 20.1 (2026-12-05)

- **Матрица findings:** последняя строка #18 восстановлена (полный SHA-256 `2c03512e62f9ed965ec90d85314211b63b5b8aa0395311ea2147eec9ff738907`). Добавлен раздел 1.1 с классификацией по ответственным (A/B/C), раздел 1.2 о повторных срабатываниях (#7/#11 один объект), раздел 1.3 с примечаниями.
- **README:** устранены устаревшие Sprint 14/15 вводные, P0/P1 классификация заменена на структуру: подтверждённые технические факты / подтверждённые лицензионные сведения / неподтверждённые / вопросы владельца / вопросы правообладателя. Исторические отчёты обозначены как исторические.
- **Производственный профиль и Gate:** не изменены. SHA profile до/после: `a009dc03589501a0226b2bd87eec798d5c0735d0bf65cf1710176ab495eafaf1`. Gate FAIL (3/4), 18 замечаний. Код не изменён.
- **Тесты:** не перезапускались (код не изменялся). git diff --check PASS.
- **Gate PASS не объявляется.** Merge в main не выполнялся.
