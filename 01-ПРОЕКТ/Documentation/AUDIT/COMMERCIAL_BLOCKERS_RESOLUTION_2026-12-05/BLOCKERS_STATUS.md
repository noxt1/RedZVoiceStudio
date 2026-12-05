# BLOCKERS STATUS — Auraloom (Sprint 22)

Дата: 2026-12-05. База: ветка `sprint-22-commercial-blockers-resolution-2026-12-05`, commit `b5fef5daa71588e63629b120e85309a8bbeb1d3e`.

## 0. Результаты проверок карты проекта (Фаза I)

### 0.1. check_distribution.py (B10)

**Факт:** запуск `python tools/check_distribution.py --dist ../03-ТЕСТОВЫЙ-EXE/Auraloom` → **PASS (8/8)**, exit 0.

Проверки:
- qt-gpl-only: PASS
- piper: PASS
- xtts-weights: PASS
- vb-cable-attribution: PASS
- notices: PASS (`LICENSES/` присутствует, `_internal/LICENSES` содержит LGPL-3.0.txt, GPL-3.0.txt, THIRD_PARTY_NOTICES.md)
- models-matrix: PASS (9 моделей, 52 mt_licenses, 52 файлов)
- pinned-downloads: PASS (URL pinned, SHA для 52 файлов)
- checksums: PASS (VB-CABLE 1318877 байт, SHA-1 совпадает, 52 файла)

**Вывод:** предыдущая запись "notices FAIL (pre-existing path issue)" в README/SPRINT 21 **не подтверждается** на текущем HEAD. Скрипт проходит. B10 закрыт как ложный (path issue не воспроизводится; либо исправлен ранее, либо скрипт корректно ищет `_internal/LICENSES`). Требуется обновить README и Sprint 21 документы (исторически), но без изменения кода.

### 0.2. IT→RU противоречие

**Источники:**
- `EVIDENCE_REGISTER.md` (Sprint 21): runtime-тест IT→RU через английский 3/3 фразы — PASS.
- `MASTER_PROJECT_STATE.md` (Sprint 21): "входящий EN/IT→RU: NOT_IMPLEMENTED (нет весов)".

**Расследование по коду** (`tools/live_translate.py`):
- `_translate_peer(text, src, target, pcm, sr)` сначала пробует прямую модель `translate_text_to(src, target)`. Если нет — Whisper `task="translate"` (на английский) + цепочка en→target.
- `_translate_peer_to_ru` вызывает `_translate_peer(..., "ru", ...)`.
- `_peer_loop`: `target = self.incoming_lang or "ru"`; `ru = self._translate_peer(text, lang, target, pcm, sr)`.

**Вывод:** противоречие разрешено на уровне сценариев:

| Сценарий | Реализован? | Что нужно | Доказательство |
|---|---|---|---|
| IT→EN→RU (через английский) | Да | Whisper (task=translate) + opus-mt-en-ru | AI_HANDOFF runtime-логи (3/3 фразы) |
| IT→RU напрямую | Зависит от весов | opus-mt-it-ru (по умолчанию не установлен) | Автоскачивание доступно; без весов — fallback на EN→RU |
| EN→RU входящий | Зависит от весов | opus-mt-en-ru (по умолчанию не установлен) | Fallback: Whisper translate → en→ru |
| Автоопределение языка | Да | faster-whisper detect_language | `_detect_peer_lang`, `_fallback_peer_lang` |
| Входящий перевод системного звука | Да | WASAPI loopback → push_peer_pcm | `push_peer_pcm`, `_peer_loop` |
| Озвучивание перевода | Да | TTS engine (ZONOS/Qwen) | `speak_incoming` |

**Исправление:** MASTER_PROJECT_STATE должен говорить "IT→RU через английский реализован и протестирован; прямой IT→RU и EN→RU зависят от весов opus-mt-it-ru/en-ru (автоскачивание доступно)". Функция НЕ "не реализована" — реализован fallback-путь.

### 0.3. B9 зависимость от Gate

**Проверка:** B9 в ROOT_CAUSE_AND_BLOCKERS заявляет "зависит от разрешения Gate (B1) для коммерческой сборки". Это частично верно, но не полностью.

**Разделение:**
- Тестирование текущей тестовой сборки (RC5.4) — **не зависит** от Gate; можно проводить сейчас.
- Проверка установки и обновления — **не зависит** от Gate.
- Функциональное E2E — **не зависит** от Gate.
- Проверка коммерческого payload — **зависит** от Gate (нужен commercial profile PASS).
- Финальная коммерческая приёмка — **зависит** от Gate.

**Исправление:** B9 разбит на 5 категорий; первые 3 могут выполняться сейчас на тестовой сборке.

### 0.4. D5 и D10 — объединение

D10 полностью дублирует D5 (лицензия кода Auraloom). Объединены в один пункт **D5**. D10 удалён из списка решений. История сохранена: D10 был артефактом дублирования, не отдельным решением. Количество пунктов (10→9) не является мерой количества решений.

### 0.5. D8 и D9 — классификация

- **D8 (Unicode License v3 для SentencePiece):** это не "решение владельца продукта" в чистом виде. Разделено:
  - Инженерное исследование происхождения файла → проведено (см. LICENSE_EVIDENCE_RESULTS.md): .bin файлы — UCD-производные данные, Unicode-3.0 покрывает содержимое; Apache-2.0 покрывает файлы как часть SentencePiece.
  - Проверка upstream-лицензии → Apache-2.0 (репозиторий), Unicode-3.0 (UCD-данные).
  - Юридическая интерпретация → требуется (применимость Unicode-3.0 к скомпилированным таблицам).
  - Решение владельца → нужен ли Unicode NOTICE в поставке (D8 переформулирован).
  - Внешнее разрешение → не требуется (Unicode-3.0 явно разрешает коммерческое использование).
- **D9 (Joe & Kuo BSD для scipy sobol):** аналогично. Инженерное исследование проведено: Joe & Kuo 3-clause BSD применима к данным; notice должен сохраняться. D9 переформулирован: "нужно ли добавить Joe & Kuo notice в THIRD_PARTY_NOTICES.md" (инженерная задача, не решение владельца, но владелец подтверждает).

## 1. Статус 18 findings (Sprint 20/21)

| # | Компонент | Файл/объект | Статус до Sprint 22 | Результат Sprint 22 | Статус после |
|---|---|---|---|---|---|
| 1 | ZONOS3-Mini (код) | Zyphra/ZONOS3-Mini | CONDITIONAL | MIT код, Apache-2.0 веса, remote code НЕ нужен, pin revision 2921b88…, espeak-ng GPL-3.0 (opt-in) | CONDITIONAL → evidence собран (см. LICENSE_EVIDENCE_RESULTS) |
| 2 | ZONOS3-Mini (веса) | Zyphra/ZONOS3-Mini | CONDITIONAL | Apache-2.0, коммерческое использование разрешено | CONDITIONAL → evidence собран |
| 3 | MOSS-TTS-Realtime | OpenMOSS/MOSS-TTS | CONDITIONAL | Apache-2.0 код+веса, remote code нужен по умолчанию (избегаемо), pin 7568278… | CONDITIONAL → evidence собран; решение владельца (D6) |
| 4 | MOSS audio tokenizer | OpenMOSS/MOSS-Audio-Tokenizer | CONDITIONAL | Apache-2.0, remote code нужен (ONNX альтернатива без remote code) | CONDITIONAL → evidence собран |
| 5 | XTTS-v2 | Coqui | BLOCKED (CPML) | CPML подтверждён, коммерческое распространение запрещено | BLOCKED (неизменно) — решение владельца (D1) |
| 6 | Голосовые ресурсы (WAV) | 18 WAV | UNVERIFIED | Не исследованы первичные источники (права владельца) | UNVERIFIED — решение владельца (D2) |
| 7 | Silero VAD (веса) | silero_vad_v6.onnx | UNVERIFIED | **MIT** (подтверждено maintainer snakers4, 2026-10-25); badge alt-text CC BY-NC — артефакт | **APPROVED** (MIT) — Gate finding #7/#11 закрыт |
| 8 | Голосовые ресурсы (MP3) | 132 MP3 | UNVERIFIED | Не исследованы | UNVERIFIED — решение владельца (D2) |
| 9 | XTTS fixture | outgoing_ru.wav | BLOCKED (CPML) | CPML-производный, не попадает в поставку | BLOCKED — замена на не-CPML образец (инженерная задача) |
| 10 | tts_ref | tts_ref | UNVERIFIED | Не исследованы | UNVERIFIED — решение владельца (D2) |
| 11 | Silero VAD (Gate ID) | тот же ONNX | UNVERIFIED | Тот же объект, что #7 | APPROVED (MIT) |
| 12 | librosa intervals.msgpack | librosa 1.0.0 | UNVERIFIED | **ISC** (пакетная лицензия, нет отдельной) | **APPROVED** (ISC) — Gate finding #12 закрыт |
| 13 | Qwen mel_filters.npz | qwen-tts 0.1.1 | UNVERIFIED | **Apache-2.0** (пакетная лицензия, нет отдельной; derived from librosa ISC) | **APPROVED** (Apache-2.0) — Gate finding #13 закрыт |
| 14 | scipy sobol .npz | scipy | UNVERIFIED | **Joe & Kuo 3-clause BSD** применима к данным; notice должен сохраняться | UNVERIFIED → evidence собран; инженерная задача (добавить notice) |
| 15 | SentencePiece nfkc.bin | sentencepiece | UNVERIFIED | Apache-2.0 (файл) + Unicode-3.0 (UCD-данные) | CONDITIONAL → evidence собран; notice требуется |
| 16 | SentencePiece nfkc_cf.bin | sentencepiece | UNVERIFIED | То же | CONDITIONAL |
| 17 | SentencePiece nmt_nfkc.bin | sentencepiece | UNVERIFIED | То же | CONDITIONAL |
| 18 | SentencePiece nmt_nfkc_cf.bin | sentencepiece | UNVERIFIED | То же | CONDITIONAL |

**Итог:** из 18 findings:
- Закрыты (APPROVED): #7/#11 (Silero VAD), #12 (librosa), #13 (Qwen mel_filters) — **3 finding ID, 2 объекта**.
- Evidence собран, статус уточнён: #1-#4 (ZONOS3/MOSS), #14 (scipy sobol), #15-#18 (SentencePiece) — **8 finding ID**.
- Остаются BLOCKED/UNVERIFIED: #5 (XTTS CPML), #6/#8/#10 (голосовые ресурсы), #9 (XTTS fixture) — **5 finding ID**.

Gate всё ещё FAIL (commercial-bundle), но количество неопределённых findings уменьшено с 18 до 5 (плюс 8 с уточнённым evidence, требующим оформления или решения владельца). Gate PASS не объявляется.
