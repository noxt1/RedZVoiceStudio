# Release Gate Status — Auraloom

Дата: 2026-12-05. Ветка/HEAD: `fix/rc54-mt-download-root-cause-2026-12-04` / `5d05737`.

## Запуски

1. `python tools/ci_release_gate.py --bundle ../03-ТЕСТОВЫЙ-EXE/Auraloom`
   - apache-default: PASS
   - xtts-gate: PASS
   - steam-marker: **FAIL** (маркер не найден — ожидаемо для тестового профиля)
   - no-xtts-weights: PASS
   - Итог: FAIL 3/4.

2. `python tools/ci_release_gate.py --commercial --policy-only`
   - apache-default: PASS
   - xtts-gate: PASS
   - commercial-profile: PASS (14 компонентов, sha256=0ef9b91e2f29)
   - Итог: PASS 3/3.

3. `python tools/ci_release_gate.py --commercial --bundle ../03-ТЕСТОВЫЙ-EXE/Auraloom`
   - commercial-bundle: **FAIL** — 745 замечаний.
   - Итог: FAIL 3/4.

## Причины FAIL commercial-bundle (основные группы)

- CONDITIONAL без проверяемых доказательств: zonos3-mini, zonos3-mini-hf, moss-tts-realtime, moss-audio-tokenizer, silero-vad-v6.
- APPROVED TTS без проверяемых доказательств: qwen3-tts-0.6b/1.7b, qwen3-tts-tokenizer-12hz.
- BLOCKED/UNVERIFIED в составе: voice-prompts-legacy-18wav (UNVERIFIED), player-mp3-phrase-audio (UNVERIFIED), zonos3-tts-ref-reference (UNVERIFIED), tools-fixture-outgoing-ru-wav (BLOCKED XTTS), xtts-v2 (BLOCKED).
- model cache в бандле (`models--...`) — `_name_nets` блокирует.

## Известные обходы (Sprint 8) — статус

Закрыты кодом Sprint 9 и покрыты `tests/test_gate_adversarial.py` (42 теста, OK):
- подмена профиля через `--profile` без `--unsafe-test-profile` → отказ (exit 2);
- фиктивный APPROVED-профиль → FAIL;
- отсутствие SHA-256 → FAIL;
- дубликаты id → FAIL;
- повреждённый профиль → FAIL;
- ZIP-контейнеры читаются (`archive_inventory`);
- статусы применяются к не-WAV компонентам.

Остаточные (не закрыты):
- ревизия/`weights_id` не сверяются с артефактом (H-03) — частично;
- content-based детекция (M-02) — частично (расширение + сигнатура);
- CONDITIONAL доказательства — структурированы, но содержимое не проверяется (M-01).

## Правило

Коммерческий Gate обязателен на фактическом итоговом артефакте. `--policy-only` PASS не означает готовность к выпуску.
