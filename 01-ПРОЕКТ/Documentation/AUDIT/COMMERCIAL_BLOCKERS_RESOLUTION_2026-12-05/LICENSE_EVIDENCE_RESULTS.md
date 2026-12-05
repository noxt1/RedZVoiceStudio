# LICENSE EVIDENCE RESULTS — Auraloom (Sprint 22)

Дата: 2026-12-05. База: ветка `sprint-22-commercial-blockers-resolution-2026-12-05`, commit `b5fef5daa71588e63629b120e85309a8bbeb1d3e`.

Источники: первичные (upstream-репозитории, LICENSE, model cards, maintainer-заявления). Ссылки из Sprint 17/19 использованы как отправные точки, но выводы основаны на повторной проверке.

## 1. Silero VAD (finding #7/#11)

**Объект:** `silero_vad_v6.onnx` (SHA-256 `4cbf549b...` в профиле; upstream v6.2.3 SHA-256 `1a153a22f4509e292a94e67d6f9b85e8deb25b4988682b7e174c65279d8788e3`).

**Первичный источник:**
- Репозиторий: `snakers4/silero-vad` — https://github.com/snakers4/silero-vad
- LICENSE: MIT, "Copyright (c) 2020-present Silero Team" — https://github.com/snakers4/silero-vad/blob/master/LICENSE
- Добавлен 2020-11-23, с тех пор не менялся.

**Лицензия кода:** MIT.
**Лицензия весов:** MIT (подтверждено maintainer snakers4 в Discussion #817, 2026-10-25: ответ "MIT" на вопрос о лицензии ONNX-файла v6.2.3).
**Коммерческое использование:** разрешено (MIT).
**Распространение:** разрешено с сохранением copyright notice.

**Важное замечание:** README badge alt-text гласит "CC BY-NC 4.0" (артефакт, скопированный из `silero-models`, который CC BY-NC-SA 4.0). PyPI также показывает "CC BY-NC 4.0" в заголовке. Это **не** governing license. Badge image/link указывают на MIT. Maintainer подтвердил MIT.

**Происхождение в Auraloom:** faster-whisper (`faster_whisper/assets/silero_vad_v6.onnx`) — re-export из Silero VAD v6.2 (PR #1390, merged 2025-11-19). Код MIT, веса MIT.

**Решение:** APPROVED (MIT). Gate findings #7 и #11 закрыты. Рекомендуется сохранить ссылку на Discussion #817 в notices (на случай вопросов ревьюера).

**Что не проверено:** нет per-file license header в ONNX; нет model card (только mirrors на HF, не первичные). Юридическая оценка того, распространяется ли MIT "Software" на веса, остаётся judgment call; прямое доказательство — ответ maintainer.

## 2. SentencePiece (findings #15-#18)

**Объекты:** `nfkc.bin`, `nfkc_cf.bin`, `nmt_nfkc.bin`, `nmt_nfkc_cf.bin` (4 файла).

**Первичный источник:**
- Репозиторий: `google/sentencepiece` — https://github.com/google/sentencepiece
- LICENSE: Apache-2.0 (plain, 202 lines, без Unicode NOTICE) — https://github.com/google/sentencepiece/blob/master/LICENSE
- README: "SentencePiece is licensed under the Apache 2.0 License."
- `data/` содержит 4 .bin файла + TSV-источники, без отдельного LICENSE — https://github.com/google/sentencepiece/tree/master/data
- `data/BUILD.bazel`: filegroup без `licenses()` declaration.

**Генерация:** `src/compile_charsmap_main.cc` → `Builder::CompileCharsMap` → `ToNFKC`/`ToNFKD` (ICU `UNORM_NFKC`/`UNORM_NFKD`) + `u_foldCase`. Данные — компактные trie (Darts), содержимое — UCD-производные (NFKC/NFKD + case folding) + собственные правила whitespace для nmt_*.

**Лицензия кода:** Apache-2.0.
**Лицензия файлов (как часть SentencePiece):** Apache-2.0 (upstream не назначает отдельную лицензию).
**Лицензия содержимого (UCD-данные):** Unicode License v3 (SPDX `Unicode-3.0`) — https://www.unicode.org/license.txt, https://spdx.org/licenses/Unicode-3.0.html. Unicode Terms of Use §3.3: все UCD-файлы под Unicode License v3, если не указано иное.

**Коммерческое использование:** разрешено (обе лицензии разрешают коммерческое использование и распространение).

**Obligations:**
- Apache-2.0 §4: сохранить copyright/license/NOTICE, отметить изменения.
- Unicode-3.0: воспроизвести copyright & permission notice (в копиях или в документации).

**Вывод:** Apache-2.0 покрывает файлы как часть SentencePiece; содержимое UCD-производное — Unicode-3.0. Обе лицензии совместимы. Рекомендация: включить в notices (a) текст Apache-2.0 для SentencePiece, (b) Unicode License v3 notice. Это инженерная задача, не требует внешнего разрешения.

**Что не проверено:** head of `data/nfkc.tsv` (rate-limited); нет явного statement maintainer о лицензии .bin. Directory inspection показывает отсутствие LICENSE в `data/`.

## 3. scipy sobol (finding #14)

**Объект:** `_sobol_direction_numbers.npz`.

**Первичный источник:**
- Репозиторий: `scipy/scipy` — https://github.com/scipy/scipy
- `_sobol.pyx` идентифицирует данные как criterion D(6), до dimension 21201, источник UNSW, ссылка на Joe & Kuo 2008 — https://github.com/scipy/scipy/blob/main/scipy/stats/_sobol.pyx
- Оригинальные данные: Joe & Kuo, UNSW — https://web.maths.unsw.edu.au/~fkuo/sobol/index.html
- Лицензия авторов: 3-clause BSD, copyright © 2008 Frances Y. Kuo and Stephen Joe — https://github.com/joe-kuo/sobol_data/blob/master/LICENSE

**Лицензия кода scipy:** BSD-3-Clause.
**Лицензия данных:** Joe & Kuo 3-clause BSD (применима к direction numbers). SciPy `LICENSE.txt` содержит только scipy copyright, **не** содержит Joe & Kuo notice.

**Коммерческое использование:** разрешено.
**Obligations:** Joe & Kuo BSD требует сохранения notice в исходных и бинарных распространениях (в документации или других материалах).

**Вывод:** Joe & Kuo notice **должен** быть добавлен в THIRD_PARTY_NOTICES.md. Это инженерная задача (добавить текст notice). Не требуется внешнее разрешение.

**Что не проверено:** не подтверждено, включён ли полный Joe & Kuo notice в released wheels scipy. Рекомендуется проверить при сборке.

## 4. librosa intervals.msgpack (finding #12)

**Объект:** `librosa/core/intervals.msgpack` (5.1 KB).

**Первичный источник:**
- Репозиторий: `librosa/librosa` — https://github.com/librosa/librosa
- Файл на теге 1.0.0: https://github.com/librosa/librosa/blob/1.0.0/librosa/core/intervals.msgpack
- LICENSE.md (тег 1.0.0): ISC, "Copyright (c) 2013--2026, librosa development team" — https://github.com/librosa/librosa/blob/1.0.0/LICENSE.md
- pyproject.toml: `license = "ISC"`; PyPI 1.0.0: "ISC License (ISCL)".

**Лицензия:** ISC (пакетная, нет отдельной для файла).
**Коммерческое использование:** разрешено (ISC).
**Obligations:** сохранить copyright notice.

**Вывод:** APPROVED (ISC). Gate finding #12 закрыт. Добавить librosa ISC notice в notices.

## 5. Qwen mel_filters.npz (finding #13)

**Объект:** `qwen_tts/core/tokenizer_25hz/vq/assets/mel_filters.npz`.

**Первичный источник:**
- Репозиторий: `QwenLM/Qwen3-TTS` — https://github.com/QwenLM/Qwen3-TTS
- Файл: https://github.com/QwenLM/Qwen3-TTS/tree/main/qwen_tts/core/tokenizer_25hz/vq (assets/)
- LICENSE: Apache-2.0, "Copyright 2026 Alibaba Cloud" — https://github.com/QwenLM/Qwen3-TTS/blob/main/LICENSE
- pyproject.toml: `license = { text = "Apache-2.0" }`; PyPI 0.1.1: "Apache-2.0".
- package-data: `qwen_tts = ["py.typed", "**/*.npz"]` — файл намеренно включён в wheel.

**Генерация:** `whisper_encoder.py` содержит рецепт: `np.savez_compressed("mel_filters.npz", mel_80=librosa.filters.mel(sr=16000, n_fft=400, n_mels=80), mel_128=librosa.filters.mel(...))` — производная числовая таблица из librosa (ISC).

**Лицензия:** Apache-2.0 (пакетная, нет отдельной).
**Коммерческое использование:** разрешено.
**Obligations:** сохранить copyright/license text; отметить изменения.

**Вывод:** APPROVED (Apache-2.0). Gate finding #13 закрыт. Caveat: нет versioned tag для 0.1.1; верификация по main (pyproject version 0.1.1, package-data совпадает). Рекомендуется включить Qwen Apache-2.0 notice.

## 6. ZONOS3-Mini (findings #1-#2)

**Объекты:** код (Zyphra/ZONOS3-Mini) + веса (Zyphra/ZONOS3-Mini).

**Первичный источник:**
- Репозиторий кода: `Zyphra/ZONOS3-Mini` — https://github.com/Zyphra/ZONOS3-Mini
- LICENSE: MIT, "Copyright (c) 2026 Zyphra, Inc." — https://github.com/Zyphra/ZONOS3-Mini/blob/main/LICENSE
- pyproject.toml: `license = {text = "MIT"}` (servers/sgl)
- Веса: https://huggingface.co/Zyphra/ZONOS3-Mini — License: apache-2.0
- Блог: "licensed under Apache 2.0" — https://www.zyphra.com/our-work/zonos3-mini

**Код:** MIT. **Веса:** Apache-2.0.
**Remote code:** НЕ нужен (safetensors/GGUF через официальный runtime). Внимание: `Zyphra/ZONOS3-Mini-hf` (Transformers-порт) содержит remote code — использовать только если принимаем.
**Pin:** веса `2921b8821772b0bd10a04456863d21abf9d2f283`. Код: pin SHA из commits (наблюдаемый tip `b171b19...`, нет tagged release).
**Attribution:** MIT notice + NOTICE file (Mini-SGLang MIT, NeMo-text-processing Apache-2.0, etc.) + third_party/licenses/.
**Коммерческое использование:** разрешено (MIT + Apache-2.0).
**Caveat:** espeak-ng (GPL-3.0) в `pyproject.toml` как opt-in `phonemize` extra. **НЕ включать** в коммерческую сборку.

**Вывод:** evidence собран. Статус CONDITIONAL → может быть APPROVED при оформлении (pin revision, attribution, review_remote_code=false). Требуется решение владельца по составу (D3, D6).

## 7. MOSS-TTS-Realtime (finding #3)

**Объекты:** код (OpenMOSS/MOSS-TTS) + веса (OpenMOSS-Team/MOSS-TTS-Realtime).

**Первичный источник:**
- Репозиторий: `OpenMOSS/MOSS-TTS` — https://github.com/OpenMOSS/MOSS-TTS
- LICENSE: Apache-2.0 — https://github.com/OpenMOSS/MOSS-TTS/blob/main/LICENSE
- Model card: https://github.com/OpenMOSS/MOSS-TTS/blob/main/docs/moss_tts_realtime_model_card.md
- Веса: https://huggingface.co/OpenMOSS-Team/MOSS-TTS-Realtime — License: apache-2.0

**Код:** Apache-2.0. **Веса:** Apache-2.0.
**Remote code:** ДА по умолчанию (`trust_remote_code=True`, тег `custom_code`, commit `7568278` добавил `auto_map` в config.json). Можно избежать, установив пакет из GitHub (`pip install -e .`) и импортируя локально.
**Pin:** веса `75682787d8e2fcc73faca37ba2931453ca9c4022` (Jul 27). Код: pin SHA из commits (не подтверждён clean).
**Attribution:** Apache-2.0 (сохранить copyright/license/NOTICE, отметить изменения). NOTICE file не найден в корне репо. Card просит цитирование (arXiv 2603.18090 / 2602.10934) — просьба, не условие лицензии.
**Коммерческое использование:** разрешено (Apache-2.0, без ограничений).

**Вывод:** evidence собран. Remote code — основной риск. Решение владельца (D6): включать в коммерческую версию или исключить.

## 8. MOSS audio tokenizer (finding #4)

**Объекты:** код (OpenMOSS/MOSS-Audio-Tokenizer) + веса (OpenMOSS-Team/MOSS-Audio-Tokenizer).

**Первичный источник:**
- Репозиторий: `OpenMOSS/MOSS-Audio-Tokenizer` — https://github.com/OpenMOSS/MOSS-Audio-Tokenizer
- README: "MOSS-Audio-Tokenizer is released under the Apache 2.0 license."
- Веса: https://huggingface.co/OpenMOSS-Team/MOSS-Audio-Tokenizer — License: apache-2.0
- Vendored в MOSS-TTS как git submodule (`.gitmodules`).

**Код:** Apache-2.0. **Веса:** Apache-2.0.
**Remote code:** ДА — Hub repo является "lightweight remote-code implementation" (`configuration_/modeling_moss_audio_tokenizer.py`, `trust_remote_code=True`). Альтернативы без remote code: установка из GitHub или ONNX-веса (`MOSS-Audio-Tokenizer-ONNX` + onnxruntime).
**Pin:** веса `3cd226ba2947efa357ef453bcad111b6eafba782` (Jun 5); код `592d42ab750a7eb3142a187b4858db973bf0a4a4`.
**Attribution:** Apache-2.0 (notice retention + state changes). Цитирование: arXiv 2602.10934.
**Коммерческое использование:** разрешено.

**Вывод:** evidence собран. Remote code — риск; ONNX-альтернатива снижает риск.

## 9. XTTS-v2 (finding #5) — BLOCKED

**Первичный источник:** Coqui Public Model License (CPML). `commercial_use: prohibited`, `redistribution: prohibited`.

**Вывод:** BLOCKED подтверждён. Не изменяется. Решение владельца (D1): получить лицензию Coqui, удалить XTTS, или оставить некоммерческим.

## 10. XTTS fixture outgoing_ru.wav (finding #9) — BLOCKED

CPML-производный (выход XTTS-v2). Не попадает в поставку (packaging_rules исключает tools/fixtures). Gate finding #9 остаётся. Инженерная задача: заменить на не-CPML образец (ZONOS/Qwen), обновить тесты. Не удалять автоматически.

## 11. Голосовые ресурсы (findings #6, #8, #10) — UNVERIFIED

18 WAV, 132 MP3, tts_ref. Права не подтверждены. Исключение из commercial payload не означает решение вопроса прав. Требуется решение владельца (D2): подтвердить собственность или исключить/заменить.

## 12. Qwen3-TTS — Apache-2.0

Qwen3-TTS (qwen-tts) распространяется под Apache-2.0. Условия Apache-2.0 для кода, весов и tokenizer (SentencePiece-based) должны быть выполнены. Structured evidence (conditions_verified) должно быть оформлено как dict, а не текстовые строки. Инженерная задача: оформить evidence.

## Итоговая таблица лицензий

| Компонент | Код | Веса/данные | Коммерческое использование | Распространение |
|---|---|---|---|---|
| Silero VAD | MIT | MIT | Разрешено | С сохранением notice |
| SentencePiece | Apache-2.0 | Apache-2.0 (файлы) + Unicode-3.0 (UCD-данные) | Разрешено | С сохранением notices (обе) |
| scipy sobol | BSD-3 (scipy) | Joe & Kuo 3-clause BSD | Разрешено | С сохранением Joe & Kuo notice |
| librosa intervals | ISC | ISC | Разрешено | С сохранением notice |
| Qwen mel_filters | Apache-2.0 | Apache-2.0 (derived from ISC) | Разрешено | С сохранением notice |
| ZONOS3-Mini | MIT | Apache-2.0 | Разрешено | С сохранением notices; espeak-ng GPL-3.0 исключить |
| MOSS-TTS-Realtime | Apache-2.0 | Apache-2.0 | Разрешено | С сохранением notice; remote code риск |
| MOSS audio tokenizer | Apache-2.0 | Apache-2.0 | Разрешено | С сохранением notice; remote code риск (ONNX альтернатива) |
| XTTS-v2 | CPML | CPML | Запрещено | Запрещено |
| Голосовые ресурсы | UNVERIFIED | UNVERIFIED | Неизвестно | Неизвестно |
| Qwen3-TTS | Apache-2.0 | Apache-2.0 | Разрешено | С сохранением notice |

**Не юридическая консультация.** Для финальной оценки рекомендуется юридическая проверка, особенно для Unicode-3.0 и Joe & Kuo BSD.
