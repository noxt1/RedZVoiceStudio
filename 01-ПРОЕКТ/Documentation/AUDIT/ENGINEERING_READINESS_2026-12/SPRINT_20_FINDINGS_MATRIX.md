# SPRINT 20 — Findings Matrix: Commercial Bundle Findings (Root Cause & Evidence Remediation)

**Дата:** 2026-12-05
**Базовая ветка:** sprint-19-production-profile-evidence-remediation-2026-12-05
**Базовый commit:** e6be436713dbe9d6f39f1d7dd3fff359a5e1d3ef
**Новая ветка:** sprint-20-commercial-bundle-findings-remediation-2026-12-05
**Статус Gate (на момент Sprint 20): FAIL (3/4), 18 замечаний. Gate PASS не объявляется.**

## 0. Baseline (зафиксирован до изменений)

- Ветка: `sprint-19-production-profile-evidence-remediation-2026-12-05`, HEAD `e6be436713dbe9d6f39f1d7dd3fff359a5e1d3ef`.
- Рабочее дерево: чисто, кроме неотслеживаемых `DEEP_AUDIT_2026-12-04/` и `STORAGE_CLEANUP_2026-12-05/` (не трогались).
- `verify_production_profile()`: PASS.
- `validate_profile()`: PASS (0 ошибок).
- Штатный Gate (`--commercial --bundle build/beta/payload`): FAIL (3/4), 18 замечаний, `commercial-bundle`.
- Диагностический Gate (`--unsafe-test-profile`): FAIL (3/4), 18 замечаний.
- Все 18 замечаний относятся к актуальному production profile и актуальному payload `build/beta/payload`; устаревших/дублирующихся нет.
- Тесты: 733 (1 skip), OK. compileall PASS. git diff --check PASS.

## 1. Полная таблица 18 замечаний

| # | Finding ID (Gate) | Component | File path | SHA-256 (если применимо) | License status (код) | Weights/data status | Technical cause | Evidence | Missing evidence | Owner | Proposed action | Gate effect |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | commercial-bundle #1 | zonos3-mini-hf | engine (ZONOS3-Mini HF) | n/a | Apache-2.0 (код MIT) | Apache-2.0 (веса) | CONDITIONAL без verified evidence | Sprint 17 audit (revision pinned) | pin_revision, attribution, review_remote_code не оформлены | Freebuff + правообладатель HF | Оформить conditions как structured evidence или заменить компонент | Остаётся блокирующим |
| 2 | commercial-bundle #2 | zonos3-mini | engine (ZONOS3-Mini) | n/a | Apache-2.0 (код MIT) | Apache-2.0 (веса) | CONDITIONAL без verified evidence | Sprint 17 audit | pin_revision, attribution, review_remote_code | Freebuff + правообладатель | То же | Остаётся блокирующим |
| 3 | commercial-bundle #3 | moss-tts-realtime | engine (MOSS-TTS-Realtime) | n/a | Apache-2.0 | Apache-2.0 (веса) | CONDITIONAL без verified evidence | Sprint 17 audit: remote code + runtime package | remote_code, runtime_package, pin_revision | Freebuff + правообладатель | Отдельно от audio tokenizer; оформить или заменить | Остаётся блокирующим |
| 4 | commercial-bundle #4 | moss-audio-tokenizer | engine (MOSS Audio Tokenizer) | n/a | Apache-2.0 | Apache-2.0 (веса) | CONDITIONAL без verified evidence | Sprint 17: revision 3cd226ba2947, remote code отсутствует | pin_revision, review_remote_code, attribution как structured | Freebuff + правообладатель | Не повышать до APPROVED без evidence | Остаётся блокирующим |
| 5 | commercial-bundle #5 | xtts-v2 | engine/TTS/xtts-v2 | n/a | CPML (BLOCKED) | CPML (BLOCKED) | status BLOCKED | Documentation/LEGAL/MODEL_LICENSES.md (CPML) | Письменное разрешение Coqui/правообладателя или замена | Правообладатель CPML | Удалить из всех поставок или получить лицензию | Остаётся блокирующим |
| 6 | commercial-bundle #6 | voice-prompts-legacy-18wav | voices/prompts/*.wav (18) | n/a | UNVERIFIED | UNVERIFIED | status UNVERIFIED | packaging_rules исключает из payload | Подтверждение прав на голос (запись пользователя) | Владелец проекта | Подтвердить права на голос или исключить из продукта | Остаётся блокирующим |
| 7 | commercial-bundle #7 | silero-vad-v6 | engine/Lib/site-packages/faster_whisper/assets/silero_vad_v6.onnx | 4cbf549b8326f60f80f2536d9eefeb450a9abe83365a098031c89719f1be17d2 | MIT (код) | UNVERIFIED (веса) | status UNVERIFIED | README badge CC BY-NC 4.0 ≠ доказательство | Лицензия именно ONNX-файла (первичный источник) | Правообладатель Silero | Установить лицензию весов или заменить VAD | Остаётся блокирующим |
| 8 | commercial-bundle #8 | player-mp3-phrase-audio | player/mp3/ (132 MP3) | n/a | UNVERIFIED | UNVERIFIED | status UNVERIFIED | packaging_rules исключает из payload | Права на 132 аудио-реплики | Владелец проекта | Подтвердить права или исключить | Остаётся блокирующим |
| 9 | commercial-bundle #9 | tools-fixture-outgoing-ru-wav | tools/fixtures/outgoing_ru.wav | n/a | CPML (BLOCKED) | CPML (BLOCKED) | status BLOCKED | packaging_rules: tools/fixtures не в поставке | Удалить из репозитория или заменить (CPML-производный) | Владелец проекта | Удалить/заменить фикстуру | Остаётся блокирующим |
| 10 | commercial-bundle #10 | zonos3-tts-ref-reference | voices/prompts/tts_ref/ | n/a | UNVERIFIED | UNVERIFIED | status UNVERIFIED | packaging_rules исключает из payload | Права на reference WAV | Владелец проекта | Подтвердить права или исключить | Остаётся блокирующим |
| 11 | commercial-bundle #11 | silero-vad-v6 (bundle) | engine/Lib/site-packages/faster_whisper/assets/silero_vad_v6.onnx | 4cbf549b8326f60f80f2536d9eefeb450a9abe83365a098031c89719f1be17d2 | MIT (код) | UNVERIFIED (веса) | bundle file не покрыт APPROVED-компонентом | Тот же, что #7 | То же | Правообладатель Silero | Как #7 | Остаётся блокирующим |
| 12 | commercial-bundle #12 | unknown binary (model_weights) | engine/Lib/site-packages/librosa/core/intervals.msgpack | fb2159492485c1786798349ab9655c0665d26d6ce7a98228550adccd59e2a941 | ISC (пакет) | UNVERIFIED (вложенные данные) | не покрыт профилем | librosa 1.0.0, ISC; файл — внутренняя таблица интервалов (generated) | Первичное подтверждение, что ISC покрывает именно этот файл | Freebuff | Оформить компонент с attribution или оставить блокером | Остаётся блокирующим |
| 13 | commercial-bundle #13 | unknown binary (model_weights) | engine/Lib/site-packages/qwen_tts/core/tokenizer_25hz/vq/assets/mel_filters.npz | 7450ae70723a5ef9d341e3cee628c7cb0177f36ce42c44b7ed2bf3325f0f6d4c | Apache-2.0 (пакет) | UNVERIFIED (вложенные данные) | не покрыт профилем | qwen-tts 0.1.1, Apache-2.0; рецепт совпадает с Whisper (MIT) | Подтверждение происхождения .npz (копия Whisper или отдельная генерация) | Freebuff + Alibaba Cloud | Оформить компонент или оставить блокером | Остаётся блокирующим |
| 14 | commercial-bundle #14 | unknown binary (model_weights) | engine/Lib/site-packages/scipy/stats/_sobol_direction_numbers.npz | 4859931147d42ce465b8605cb277f957d98b839d03194fdf06579357906d193b | BSD-3 (пакет) | UNVERIFIED (вложенные данные) | не покрыт профилем | scipy 1.18.1, BSD-3; таблица Joe & Kuo 2008 (3-clause BSD, notice retention) | Сохранение уведомления Joe & Kuo; первичный источник | Freebuff | Оформить компонент с attribution (Joe & Kuo) или оставить блокером | Остаётся блокирующим |
| 15 | commercial-bundle #15 | unknown binary (model_weights) | engine/Lib/site-packages/sentencepiece/package_data/nfkc.bin | 7e46d9e08af4b6a37991b04fb8388644c1595a0abcd0f26d6a5d575e2a3663ea | Apache-2.0 (пакет) | UNVERIFIED (вложенные данные) | не покрыт профилем | sentencepiece 0.2.3, Apache-2.0; таблицы Unicode NFKC | Применяется ли Unicode License v3 к скомпилированным бинарникам | Freebuff + Unicode Consortium | Оформить компонент или оставить блокером | Остаётся блокирующим |
| 16 | commercial-bundle #16 | unknown binary (model_weights) | engine/Lib/site-packages/sentencepiece/package_data/nfkc_cf.bin | d8dfef3d6db0eef0742f8b55a73aee7fce6c1e21d26a09b8d3d4b52c42a791cb | Apache-2.0 (пакет) | UNVERIFIED (вложенные данные) | не покрыт профилем | то же | то же | Freebuff + Unicode Consortium | то же | Остаётся блокирующим |
| 17 | commercial-bundle #17 | unknown binary (model_weights) | engine/Lib/site-packages/sentencepiece/package_data/nmt_nfkc.bin | 1e2c7b43d3ee9755ceaa2ac335e253d8703604e0249ee1e81156c92b46423844 | Apache-2.0 (пакет) | UNVERIFIED (вложенные данные) | не покрыт профилем | то же | то же | Freebuff + Unicode Consortium | то же | Остаётся блокирующим |
| 18 | commercial-bundle #18 | unknown binary (model_weights) | engine/Lib/site-packages/sentencepiece/package_data/nmt_nfkc_cf.bin | 2c03512e62f9ed965ec90d85314211b63b5b8aa039531
