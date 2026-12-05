# Sprint 14 — Isolated Commercial Build Verification (Auraloom)

Дата: 2026-12-05. Ветка: `sprint-14-commercial-build-verification-2026-12-05`. HEAD до коммита: `a0a26be`.

## 1. Исходное состояние Git

- HEAD: `a0a26be94a7a6f4649c202fa0f80c51a1f5708a3` (Sprint 13).
- Ветка создана от HEAD.
- `git status`: только неотслеживаемые `DEEP_AUDIT_2026-12-04/` и `STORAGE_CLEANUP_2026-12-05/`; коммит `a0a26be` присутствует.
- `Auraloom-Current` не перезаписывался. Push/merge не выполнялись.

## 2. Полная коммерческая сборка

Выполнена команда `python tools/build_installer.py --edition commercial`.

Результат: сборка дошла до Commercial Release Gate и **остановилась с FAIL** (как и ожидалось — Gate блокирует выпуск до разрешения юридических блокеров). SFX (Setup.exe) не собран — Gate сработал раньше, что является корректным поведением.

Дополнительно собран комплект через `build_kit.py --edition commercial --skip-setup --ephemeral /tmp/kit_sprint14` для получения app.zip и engine.zip.

### Артефакты

| Артефакт | Размер | SHA-256 |
|---|---:|---|
| `payload/app.zip` | 290 МБ | `d2d1ba80189f8253b677020486ba22b61279a496b81357d48672b9239755d6b7` |
| `payload/engine.zip` | 4.9 ГБ | `9a3a0433fd4d3b39a25f3d1ab7d2a1fc556c614b5fffcf63c2814ad197218ace` |
| `build/beta/payload/app/Auraloom.exe` | 82 МБ | `1ee8fd419316a0a298fb88191a4ffec871f70427e19a2455e78a330c67225c68` |
| `build/beta/dist/setup.exe` | 9.4 МБ | `69d776d0fbc07fd5ea2156796dfcd75f50c94001def43947617523329de076d9` |
| `build/beta/dist/Uninstall.exe` | 9.4 МБ | `ac25837066ed0bc36adba1766f4cc8c6cd024a9b0f7afd7465625194036deba0` |
| staging `Auraloom.exe` | 82 МБ | `1ee8fd419316a0a298fb88191a4ffec871f70427e19a2455e78a330c67225c68` |

Setup.exe (SFX) не произведён — Gate заблокировал сборку до упаковки SFX (корректное поведение).

## 3. Проверка содержимого

### app.zip

- Всего записей: 3001.
- Исключённые ресурсы (player/mp3, prompts/prompt_*, tts_ref): **0**.
- Piper: **0** файлов.
- XTTS: только `app/_internal/tools/xtts_clone.py` (инструментальный модуль, не модель/веса).
- Обязательные runtime-файлы присутствуют (проверено через check_distribution: models-matrix PASS, checksums PASS).

### engine.zip

- Всего записей: 21696.
- Тестовые данные (tests/, test_data, __pycache__, joblib/test, gradio/media_assets, pqmf_output): **0** (только 3 легитимных исходника: joblib/testing.py, bert_test_data.py, generate_test_data.py).
- .pyc без исходника: 0.
- Обязательные runtime-файлы: присутствуют (check_engine_required → пустой список).
- Импорты из распакованного Engine: torch, torchaudio, transformers, faster_whisper, TTS, librosa, scipy, sentencepiece, qwen_tts — **все OK** (с предупреждением flash-attn, не блокирующим).

### 7 непокрытых runtime-артефактов (unknown binary artifact)

Все 7 — легитимные runtime-данные, используемые импортированными пакетами:

- `librosa/core/intervals.msgpack`
- `qwen_tts/core/tokenizer_25hz/vq/assets/mel_filters.npz`
- `scipy/stats/_sobol_direction_numbers.npz`
- `sentencepiece/package_data/nfkc.bin`
- `sentencepiece/package_data/nfkc_cf.bin`
- `sentencepiece/package_data/nmt_nfkc.bin`
- `sentencepiece/package_data/nmt_nfkc_cf.bin`

Не являются тестовыми данными. Требуют покрытия в профиле (отдельная задача, не выполнена в этом спринте — не ослаблять Gate).

## 4. Release Gate

### До Sprint 13 (исходно): 745 замечаний

### После Sprint 13 + Sprint 14 (на новом артефакте): 22 замечания

Разбивка 22:

| Категория | Кол-во | Причина |
|---|---:|---|
| CONDITIONAL без проверяемых доказательств | 5 | zonos3-mini, zonos3-mini-hf, moss-tts-realtime, moss-audio-tokenizer, silero-vad-v6 (M-01) |
| APPROVED TTS без проверяемых доказательств | 3 | qwen3-tts-0.6b, qwen3-tts-1.7b, qwen3-tts-tokenizer-12hz |
| BLOCKED/UNVERIFIED компоненты в профиле | 7 | xtts-v2, voice-prompts-legacy-18wav, piper-removed, player-mp3-phrase-audio, tools-fixture-outgoing-ru-wav, zonos3-tts-ref-reference, silero-vad-v6 (component-level) |
| Unknown binary artifact (model_weights) | 7 | Легитимные runtime-данные (см. п. 3) |

Снижение 745 → 22 (97%) достигнуто за счёт реального исключения файлов из payload (player/mp3, prompt_*.wav, tts_ref, тестовые данные engine), а не изменения классификатора.

### check_distribution.py

- qt-gpl-only: PASS
- piper: PASS
- xtts-weights: PASS
- vb-cable-attribution: PASS
- models-matrix: PASS
- pinned-downloads: PASS
- checksums: PASS
- notices: FAIL (pre-existing path issue: LICENSES/ лежит в app/_internal/LICENSES, check_distribution ищет на уровне payload)

## 5. Graceful fallback (проверено по коду)

- `prompt_library.prompt_dir()` возвращает None при отсутствии WAV → `manifest()` падает в fallback (список без аудио), `audio_path()` возвращает None → подсказка не звучит, приложение не падает.
- `player/mp3` пуст → player просто пуст, ошибок нет.
- Нет жёстких ссылок на исключённые файлы в app/ (проверено grep).

## 6. Тесты

- `compileall -q app tools tests`: PASS.
- `unittest discover -s tests`: **732 OK, 1 skip**.
- `test_packaging_rules`: 16 OK.
- `test_commercial_profile` + `test_gate_adversarial`: 85 OK.

## 7. Изменения исходников в этом спринте

- `tools/build_installer.py`: `build_payload` теперь вычисляет `commercial` из `edition` и передаёт в `materialize_app`; устанавливает `AURALOOM_EDITION=commercial` при коммерческой сборке.
- `tools/packaging_rules.py`: `commercial_excluded()` нормализует путь `_internal/...`.

Оба изменения — исправление багов, обнаруженных при реальной сборке, не ослабление Gate.

## 8. Что осталось BLOCKED/UNVERIFIED и почему

- XTTS-v2 (BLOCKED, CPML), 18 WAV prompts (UNVERIFIED), 132 MP3 (UNVERIFIED), tts_ref (UNVERIFIED), XTTS fixture (BLOCKED), piper-removed (RESEARCH_ONLY) — юридические блокеры. Файлы исключены из commercial payload, но компоненты остаются в профиле (gate блокирует выпуск до разрешения).
- CONDITIONAL/APPROVED TTS-движки требуют проверяемых доказательств (M-01).
- 7 runtime-данных требуют покрытия в профиле.

Решения требуются от владельца (см. NEXT_SPRINT_PLAN.md, п. 6).

## 9. Что не удалось проверить

- Setup.exe (SFX) не собран — Gate заблокировал до упаковки (корректное поведение).
- Аппаратное тестирование не выполнялось.
- Полноценное E2E-тестирование приложения не выполнялось (только импорты и статические проверки).

## 10. SHA коммита и состояние Git

Коммит будет создан после этого отчёта. Push/merge не выполнялись.
