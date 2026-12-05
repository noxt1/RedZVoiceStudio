# Final 22 Findings Audit — Commercial Release Gate (Auraloom)

Дата: 2026-12-05. Ветка: `sprint-14-commercial-build-verification-2026-12-05`. HEAD: `1e33fa0`.

Источник замечаний: `python tools/commercial_profile.py check_bundle` на артефакте `build/beta/payload` (app.zip 3001 записей + engine.zip 21696 записей). Профиль: `tools/commercial_release_profile.json` (14 компонентов).

Исходный набор замечаний Gate: 745 → 22 (снижение за счёт реального исключения файлов из payload, а не изменения классификатора). Ниже — разбор каждого из 22.

## Категоризация

| Категория | Кол-во | ID замечаний |
|---|---:|---|
| P0 — блокирует коммерческую поставку | 6 | 8, 9, 10, 12, 13, 14 |
| P1 — технически устранимо (код/упаковка/профиль) | 9 | 15, 16, 17, 18, 19, 20, 21, 22 (и часть 11) |
| P2 — требует документального/лицензионного подтверждения | 8 | 1, 2, 3, 4, 5, 6, 7, 11 |
| FALSE POSITIVE (с доказательствами) | 0 | — |

FALSE POSITIVE не заявлены: ни одно из 22 замечаний не имеет доказательств ложности на момент аудита. Отсутствие ошибок в тестах не считается доказательством коммерческих прав.

---

## P0 — блокирует коммерческую поставку

### #8 — `xtts-v2: status BLOCKED blocks commercial release`

- **Компонент:** `xtts-v2` (`tools/commercial_release_profile.json`).
- **Файл:** компонент не имеет `bundle_paths` (файлы XTTS не входят в payload; проверено — 0 XTTS-весов в app.zip/engine.zip).
- **Причина:** статус `BLOCKED`, лицензия `CPML` (Coqui Public Model License), `commercial_use: prohibited`, `redistribution: prohibited`. Компонент присутствует в профиле.
- **Реальное влияние:** Gate блокирует любой релиз, пока компонент объявлен в профиле с BLOCKED-статусом. Даже при отсутствии файлов XTTS в payload, профиль остаётся «грязным».
- **Устранимо кодом/упаковкой:** Нет (статус — юридический).
- **Требуется документальное подтверждение лицензии:** Да (CPML несовместима с коммерческим распространением).
- **Требуется решение владельца:** Да — либо удалить компонент из профиля (т.к. XTTS исключён из продукта), либо получить лицензию.
- **Проверка устранения:** `check_bundle` не выдаёт строку `xtts-v2: status BLOCKED`; компонент отсутствует в профиле либо переведён в APPROVED с доказательствами.

### #9 — `voice-prompts-legacy-18wav: status UNVERIFIED blocks commercial release`

- **Компонент:** `voice-prompts-legacy-18wav`.
- **Файл:** `voices/prompts/prompt_*.wav`, `voices/prompts/manifest.json` (18 WAV, ~11.2 МБ).
- **Причина:** статус `UNVERIFIED`, `commercial_use: unverified`, `redistribution: unverified`, `weights_license: UNVERIFIED`. Условие `obtain_rights_or_replace` не выполнено.
- **Реальное влияние:** WAV-промпты исключены из payload (проверено: 0 в app.zip), но компонент в профиле блокирует Gate.
- **Устранимо кодом/упаковкой:** Файлы уже исключены; профильный блок остаётся.
- **Требуется документальное подтверждение лицензии:** Да (права на 18 WAV не подтверждены).
- **Требуется решение владельца:** Да — подтвердить права или заменить промпты.
- **Проверка устранения:** `check_bundle` не выдаёт строку; либо компонент удалён из профиля (если промпты окончательно исключены), либо переведён в APPROVED с доказательствами.

### #10 — `piper-removed: status RESEARCH_ONLY blocks commercial release`

- **Компонент:** `piper-removed`.
- **Файл:** `bundle_paths: []` — файлов нет.
- **Причина:** статус `RESEARCH_ONLY`, `commercial_use: not_applicable`. Piper удалён из продукта, но компонент остаётся в профиле.
- **Реальное влияние:** Gate блокирует релиз из-за присутствия компонента с блокирующим статусом, хотя Piper физически отсутствует в payload (проверено: 0 piper в app.zip).
- **Устранимо кодом/упаковкой:** Да — удалить компонент из профиля (Piper больше не является частью продукта). Это не изменение статуса, а удаление неактуальной записи.
- **Требуется документальное подтверждение лицензии:** Нет.
- **Требуется решение владельца:** Желательно (подтвердить, что Piper окончательно удалён).
- **Проверка устранения:** компонент отсутствует в профиле; `check_bundle` не выдаёт строку.

### #12 — `player-mp3-phrase-audio: status UNVERIFIED blocks commercial release`

- **Компонент:** `player-mp3-phrase-audio`.
- **Файл:** `player/mp3/*.mp3`, `player/index.html` (132 MP3, ~48 МБ).
- **Причина:** статус `UNVERIFIED`, права на фразовые аудио не подтверждены.
- **Реальное влияние:** MP3 исключены из payload (проверено: 0 в app.zip). Player остаётся пустым — graceful fallback (пустой Player не вызывает ошибок, проверено по коду).
- **Устранимо кодом/упаковкой:** Файлы исключены; профильный блок остаётся.
- **Требуется документальное подтверждение лицензии:** Да.
- **Требуется решение владельца:** Да — подтвердить права или заменить аудио.
- **Проверка устранения:** `check_bundle` не выдаёт строку; либо компонент удалён, либо APPROVED с доказательствами.

### #13 — `tools-fixture-outgoing-ru-wav: status BLOCKED blocks commercial release`

- **Компонент:** `tools-fixture-outgoing-ru-wav`.
- **Файл:** `tools/fixtures/outgoing_ru.wav`.
- **Причина:** статус `BLOCKED`, лицензия `CPML (выход XTTS-v2)` — файл является выходом XTTS-v2.
- **Реальное влияние:** Фикстура исключена из payload (проверено через commercial_excluded). Gate блокирует из-за статуса.
- **Устранимо кодом/упаковкой:** Файл исключён; профильный блок остаётся.
- **Требуется документальное подтверждение лицензии:** Да (CPML).
- **Требуется решение владельца:** Да — удалить фикстуру из репозитория или заменить.
- **Проверка устранения:** `check_bundle` не выдаёт строку.

### #14 — `zonos3-tts-ref-reference: status UNVERIFIED blocks commercial release`

- **Компонент:** `zonos3-tts-ref-reference`.
- **Файл:** `voices/prompts/tts_ref/*.wav`.
- **Причина:** статус `UNVERIFIED`, права не подтверждены.
- **Реальное влияние:** Файлы исключены из payload. Gate блокирует.
- **Устранимо кодом/упаковкой:** Файлы исключены; профильный блок остаётся.
- **Требуется документальное подтверждение лицензии:** Да.
- **Требуется решение владельца:** Да.
- **Проверка устранения:** `check_bundle` не выдаёт строку.

---

## P2 — требует документального/лицензионного подтверждения

### #1 — `zonos3-mini-hf: CONDITIONAL without verified evidence`

- **Компонент:** `zonos3-mini-hf` (HuggingFace-версия ZONOS3-Mini).
- **Файл:** не в payload (`bundle_paths: []`).
- **Причина:** статус `CONDITIONAL`, условия `['pin_revision', 'review_remote_code', 'attribution']`, `conditions_verified: False`.
- **Реальное влияние:** Даже при отсутствии файлов в payload, Gate блокирует из-за непроверенных условий.
- **Устранимо кодом/упаковкой:** Нет (требуется верификация условий).
- **Требуется документальное подтверждение лицензии:** Да (Apache-2.0, но условия не верифицированы).
- **Требуется решение владельца:** Да.
- **Проверка устранения:** `conditions_verified: True` с заполненными evidence-записями; `check_bundle` не выдаёт строку.

### #2 — `zonos3-mini: CONDITIONAL without verified evidence`

- **Компонент:** `zonos3-mini`.
- **Причина:** аналогично #1, условия `['pin_revision', 'attribution']`, `conditions_verified: False`.
- **Реальное влияние:** Gate блокирует.
- **Устранимо кодом/упаковкой:** Нет.
- **Требуется документальное подтверждение лицензии:** Да.
- **Требуется решение владельца:** Да.
- **Проверка устранения:** аналогично #1.

### #3 — `qwen3-tts-0.6b: APPROVED engine without verifiable evidence`

- **Компонент:** `qwen3-tts-0.6b`.
- **Причина:** статус `APPROVED`, условие `['attribution']`, `conditions_verified: True`, но evidence-запись пуста (gate считает «condition #1 has no evidence record»).
- **Реальное влияние:** Gate блокирует из-за отсутствия проверяемой evidence-записи.
- **Устранимо кодом/упаковкой:** Нет (требуется заполнить evidence).
- **Требуется документальное подтверждение лицензии:** Да (Apache-2.0 attribution).
- **Требуется решение владельца:** Да.
- **Проверка устранения:** evidence-запись заполнена; `check_bundle` не выдаёт строку.

### #4 — `qwen3-tts-1.7b: APPROVED engine without verifiable evidence`

- Аналогично #3. Компонент `qwen3-tts-1.7b`, Apache-2.0, условие `attribution`.

### #5 — `qwen3-tts-tokenizer-12hz: APPROVED engine without verifiable evidence`

- Аналогично #3. Компонент `qwen3-tts-tokenizer-12hz`, Apache-2.0, условие `attribution`.

### #6 — `moss-tts-realtime: CONDITIONAL without verified evidence`

- **Компонент:** `moss-tts-realtime`.
- **Причина:** `CONDITIONAL`, условия `['pin_revision', 'review_remote_code', 'attribution', 'install_runtime_package']`, `conditions_verified: False`.
- **Реальное влияние:** Gate блокирует.
- **Устранимо кодом/упаковкой:** Нет.
- **Требуется документальное подтверждение лицензии:** Да.
- **Требуется решение владельца:** Да.
- **Проверка устранения:** аналогично #1.

### #7 — `moss-audio-tokenizer: CONDITIONAL without verified evidence`

- **Компонент:** `moss-audio-tokenizer`.
- **Причина:** `CONDITIONAL`, условия `['pin_revision', 'review_remote_code', 'attribution']`, `conditions_verified: False`.
- **Реальное влияние:** Gate блокирует.
- **Устранимо кодом/упаковкой:** Нет.
- **Требуется документальное подтверждение лицензии:** Да.
- **Требуется решение владельца:** Да.
- **Проверка устранения:** аналогично #1.

### #11 — `silero-vad-v6: CONDITIONAL without verified evidence`

- **Компонент:** `silero-vad-v6`.
- **Причина:** `CONDITIONAL`, условия `add_mit_notice` и `pin_model_revision` в статусе `pending` (evidence пусто).
- **Реальное влияние:** Gate блокирует из-за непроверенных условий.
- **Устранимо кодом/упаковкой:** Частично — добавить MIT-notice в LICENSES/ (упаковка), закрепить ревизию модели (документация).
- **Требуется документальное подтверждение лицензии:** Да (MIT).
- **Требуется решение владельца:** Да.
- **Проверка устранения:** conditions переведены в `verified`, evidence заполнена; `check_bundle` не выдаёт строку.

---

## P1 — технически устранимо

### #15 — `silero-vad-v6: status CONDITIONAL blocks bundle (engine/.../silero_vad_v6.onnx)`

- **Компонент:** `silero-vad-v6`.
- **Файл:** `engine/Lib/site-packages/faster_whisper/assets/silero_vad_v6.onnx` (файл присутствует в payload, sha256 совпадает: `4cbf549...`).
- **Причина:** компонент имеет статус CONDITIONAL и непроверенные условия (см. #11). Gate блокирует файл, т.к. его компонент не APPROVED.
- **Реальное влияние:** Файл — обязательная runtime-зависимость faster-whisper. Без него ASR не работает. Gate блокирует релиз.
- **Устранимо кодом/упаковкой:** Частично — см. #11. Технически файл корректен (sha256 совпадает), блокировка только из-за статуса компонента.
- **Требуется документальное подтверждение лицензии:** Да (MIT notice).
- **Требуется решение владельца:** Да.
- **Проверка устранения:** #11 устранён → #15 автоматически снимается.

### #16 — `unknown binary artifact (model_weights): engine/.../librosa/core/intervals.msgpack`

- **Компонент:** ни один (файл не покрыт профилем).
- **Файл:** `engine/Lib/site-packages/librosa/core/intervals.msgpack`.
- **Причина:** файл не попадает ни под один `bundle_paths` ни одного компонента. Gate классифицирует его как `model_weights` и требует покрытия.
- **Реальное влияние:** Легитимный runtime-данные librosa ( Apache-2.0 / ISC). Без него librosa не работает.
- **Устранимо кодом/упаковкой:** Да — добавить компонент (или расширить существующий) с `bundle_paths` покрывающим этот путь и sha256 файла.
- **Требуется документальное подтверждение лицензии:** Да (librosa — ISC, совместима).
- **Требуется решение владельца:** Нет (техническая задача).
- **Проверка устранения:** `check_bundle` не выдаёт строку; файл покрыт компонентом со статусом APPROVED.

### #17 — `unknown binary artifact (model_weights): engine/.../qwen_tts/.../mel_filters.npz`

- **Компонент:** ни один.
- **Файл:** `engine/Lib/site-packages/qwen_tts/core/tokenizer_25hz/vq/assets/mel_filters.npz`.
- **Причина:** не покрыт профилем.
- **Реальное влияние:** Легитимные данные Qwen3-TTS (Apache-2.0).
- **Устранимо кодом/упаковкой:** Да — аналогично #16.
- **Требуется документальное подтверждение лицензии:** Нет (уже APPROVED для qwen3-tts, но bundle_paths пуст).
- **Требуется решение владельца:** Нет.
- **Проверка устранения:** аналогично #16.

### #18 — `unknown binary artifact (model_weights): engine/.../scipy/stats/_sobol_direction_numbers.npz`

- **Компонент:** ни один.
- **Файл:** `engine/Lib/site-packages/scipy/stats/_sobol_direction_numbers.npz`.
- **Причина:** не покрыт профилем.
- **Реальное влияние:** Легитимные данные scipy (BSD-3-Clause).
- **Устранимо кодом/упаковкой:** Да.
- **Требуется документальное подтверждение лицензии:** Нет.
- **Требуется решение владельца:** Нет.
- **Проверка устранения:** аналогично #16.

### #19 — `unknown binary artifact (model_weights): engine/.../sentencepiece/package_data/nfkc.bin`

### #20 — `unknown binary artifact (model_weights): engine/.../sentencepiece/package_data/nfkc_cf.bin`

### #21 — `unknown binary artifact (model_weights): engine/.../sentencepiece/package_data/nmt_nfkc.bin`

### #22 — `unknown binary artifact (model_weights): engine/.../sentencepiece/package_data/nmt_nfkc_cf.bin`

- **Компонент:** ни один.
- **Файл:** 4 файла sentencepiece package_data.
- **Причина:** не покрыты профилем.
- **Реальное влияние:** Легитимные данные sentencepiece (Apache-2.0).
- **Устранимо кодом/упаковкой:** Да.
- **Требуется документальное подтверждение лицензии:** Нет.
- **Требуется решение владельца:** Нет.
- **Проверка устранения:** аналогично #16.

---

## Сводка по категориям

| ID | Категория | Описание |
|---:|---|---|
| 8 | P0 | XTTS-v2 BLOCKED (CPML) |
| 9 | P0 | 18 WAV prompts UNVERIFIED |
| 10 | P0 | piper-removed RESEARCH_ONLY (неактуальная запись) |
| 12 | P0 | 132 MP3 UNVERIFIED |
| 13 | P0 | XTTS fixture BLOCKED (CPML) |
| 14 | P0 | tts_ref UNVERIFIED |
| 1 | P2 | ZONOS3-Mini-HF CONDITIONAL без evidence |
| 2 | P2 | ZONOS3-Mini CONDITIONAL без evidence |
| 3 | P2 | Qwen3-TTS 0.6B APPROVED без evidence |
| 4 | P2 | Qwen3-TTS 1.7B APPROVED без evidence |
| 5 | P2 | Qwen3-TTS tokenizer APPROVED без evidence |
| 6 | P2 | MOSS-TTS-Realtime CONDITIONAL без evidence |
| 7 | P2 | MOSS audio tokenizer CONDITIONAL без evidence |
| 11 | P2 | Silero VAD CONDITIONAL без evidence |
| 15 | P1 | Silero VAD файл блокируется из-за статуса |
| 16 | P1 | librosa intervals.msgpack не покрыт |
| 17 | P1 | qwen_tts mel_filters.npz не покрыт |
| 18 | P1 | scipy sobol npz не покрыт |
| 19-22 | P1 | sentencepiece 4 файла не покрыты |

## Итог

- **P0 (6):** юридические блокеры. Требуют решения владельца (подтвердить права, удалить компоненты или получить лицензии). Устранение кодом невозможно.
- **P2 (8):** требуют заполнения evidence-записей и документального подтверждения лицензий. Устранение кодом невозможно.
- **P1 (9):** технически устранимы расширением профиля (добавление bundle_paths и sha256). Не требуют решения владельца, но требуют корректного указания лицензий.
- **FALSE POSITIVE (0):** ни одно замечание не опровергнуто доказательствами.

Не повышать статусы BLOCKED/UNVERIFIED/CONDITIONAL без проверяемых оснований. Не считать отсутствие ошибок в тестах доказательством коммерческих прав.
