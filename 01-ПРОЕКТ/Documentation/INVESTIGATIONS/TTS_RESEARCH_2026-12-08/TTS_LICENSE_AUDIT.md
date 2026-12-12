# TTS_LICENSE_AUDIT

Лицензионный аудит четырёх кандидатов TTS для Auraloom. Проверялись
**первоисточники**: файлы `LICENSE` в загруженных пакетах и репозиториях,
`METADATA` установленных дистрибутивов, карточки весов Hugging Face, README
апстрима. Не юридическое заключение.

- Дата: **2026-12-08**
- Режим: только чтение; ничего в репозитории Auraloom не менялось.
- Вердикты: **PASS** — подтверждено; **CONDITIONAL** — допустимо при
  выполнении условий; **BLOCKED** — запрет или существенный риск;
  **UNVERIFIED** — доказательств недостаточно.

## 0. Сводка

| Модель | Код | Веса | Компоненты | Итог |
|---|---|---|---|---|
| Qwen3-TTS (0.6B/1.7B, 12Hz) | Apache-2.0 | Apache-2.0 | `qwen-tts` Apache-2.0, mel_filters Apache-2.0 | **PASS** (нужен NOTICE) |
| ZONOS3-Mini (`-hf`) | MIT (Zуфра) | Apache-2.0 | AntSpeaker Apache-2.0, Transformers Apache-2.0, torchaudio BSD-2, zyphra-textnorm MIT/Apache/Unicode-3.0 | **CONDITIONAL** (NOTICE неполон, `trust_remote_code`) |
| CosyVoice 3 (`Fun-CosyVoice3-0.5B-2512`) | Apache-2.0 | Apache-2.0 | Matcha-TTS MIT, BlankEN (Qwen2) Apache-2.0, CAM++ Apache-2.0, HiFT/flow — свои | **CONDITIONAL** (дисклеймер «academic purposes only», не закрыт состав `ttsfrd`) |
| Chatterbox Multilingual V3 | MIT | MIT | PerTh MIT, s3tokenizer Apache-2.0, S3Gen — свой | **CONDITIONAL/UNVERIFIED** (токенизатор унаследован от Llama 3 — цепочка не подтверждена) |

Наиболее простая и безопасная схема — **Qwen3-TTS** (Apache-2.0 на код, веса и
пакет, без remote code, без водяных знаков, без дисклеймеров). Далее
Chatterbox (MIT), но с оговоркой про токенизатор. Zonos — Apache/MIT, но
требует `trust_remote_code` и полного NOTICE. CosyVoice — Apache, но с
дисклеймером и самым тяжёлым компонентным составом.

---

## 1. Qwen3-TTS — PASS

**Код.** `QwenLM/Qwen3-TTS`, файл `LICENSE` — Apache License 2.0,
«Copyright 2026 Alibaba Cloud» (<https://github.com/QwenLM/Qwen3-TTS/blob/main/LICENSE>).
Проверено также локально: пакет `qwen-tts==0.1.1` в движке содержит
`dist-info/licenses/LICENSE` с полным текстом Apache-2.0 и поле
`License: Apache-2.0`.

**Веса.** `Qwen/Qwen3-TTS-12Hz-0.6B-Base`,
`Qwen/Qwen3-TTS-12Hz-1.7B-Base`, `Qwen/Qwen3-TTS-Tokenizer-12Hz` — в карточках
`license: apache-2.0`. Технический отчёт формулирует прямо: «we release both
tokenizers and models under the Apache 2.0 license»
(<https://arxiv.org/abs/2601.15621>).

**Что это разрешает.** Коммерческое использование, модификацию,
распространение весов вместе с установщиком, сублицензирование — при
сохранении уведомления и текста лицензии, а также указании изменённых файлов
(§4 Apache-2.0).

**Условия и пробелы.**

- Нужен NOTICE: текст Apache-2.0 + атрибуция «Copyright 2026 Alibaba Cloud»,
  отдельно для трёх репозиториев весов и для пакета `qwen-tts`.
- В снапшотах весов **нет** файла LICENSE (только `license:` в README) —
  значит текст лицензии обязан приложить распространитель Auraloom.
- `qwen-tts` содержит `mel_filters.npz`; в профиле Auraloom он уже вынесен
  отдельной записью (`qwen-tts-mel-filters`, Apache-2.0) — это корректно,
  потому что данные ≠ код, но происхождение зафиксировано.
- Remote code не используется (в `config.json` нет `auto_map`) — плюс к
  безопасности поставки.
- Обучающие данные не названы и отдельными условиями не обременены.

## 2. ZONOS3-Mini — CONDITIONAL

**Код.** `Zyphra/ZONOS3-Mini` — MIT, «Copyright (c) 2026 Zyphra, Inc.».
**Веса.** `Zyphra/ZONOS3-Mini` и порт `Zyphra/ZONOS3-Mini-hf` — Apache-2.0
(`license: apache-2.0` в карточке).

**Что реально работает у Auraloom.** `Zyphra/ZONOS3-Mini-hf` @
`e39d30df560125d9c434acd5cb0e83e4c2d64e0d`, с `trust_remote_code=True`.
В снапшоте есть `NOTICE` и папка `licenses/`:
`ZONOS3-MIT.txt`, `antspeaker-Apache-2.0.txt`,
`transformers-Apache-2.0.txt`, `torchaudio-BSD-2-Clause.txt`.

**Языковое покрытие (важно для качества, а не лицензии).** Карточка
`ZONOS3-Mini-hf` заявляет **43 языка**, среди них **русский (`ru`) и
испанский (`es`)**. То есть Zonos находится в своём заявленном языковом
диапазоне — в отличие от Zonos-v0.1, у которого было 5 языков без ru.
Отдельно в README сказано, что `language` выбирает **нормализацию**, а не
языковой токен промпта.

**Почему CONDITIONAL.**

1. `trust_remote_code=True` — исполняется сторонний код из HF-репозитория.
   Ревизия закреплена в профиле, но **не проверяется в рантайме**
   (`download_model.py --revision main`, `hf_snapshot()` берёт `refs/main`).
2. NOTICE в продукте неполон: отсутствуют MIT-copyright порта, суб-атрибуции
   AntSpeaker/Transformers/torchaudio и `zyphra-textnorm`
   (`MIT AND Apache-2.0 AND Unicode-3.0`); текста Apache-2.0 нет в
   `LICENSES/`. Это зафиксировано в
   `B:\Auraloom-Legal-Preflight-2026-12-07\01_ZONOS_QWEN_AUDIT.md`.
3. `espeak-ng` (GPL-3.0) в текущей поставке **не тянется** — проверено:
   в движке нет ни `espeakng`, ни `phonemizer`, ни бинарника espeak.
   Опасность появится только при переходе на официальный рантайм с extra
   `phonemize`.

**Распространение весов.** Apache-2.0 разрешает; Auraloom веса не бандлит,
а скачивает — это допустимо и упрощает NOTICE, но не отменяет его.

## 3. CosyVoice 3 (`Fun-CosyVoice3-0.5B-2512`) — CONDITIONAL

**Код.** `FunAudioLLM/CosyVoice` (после переезда организации — `QwenAudio/CosyVoice`),
`LICENSE` — Apache License 2.0 (<https://github.com/FunAudioLLM/CosyVoice/blob/main/LICENSE>).
Проверено локально: `src/CosyVoice/LICENSE` — Apache-2.0.

**Веса.** `FunAudioLLM/Fun-CosyVoice3-0.5B-2512` — `license: apache-2.0`
в карточке (<https://huggingface.co/FunAudioLLM/Fun-CosyVoice3-0.5B-2512>).
Файл `README.md` репозитория содержит раздел **Disclaimer**: «The content
provided above is for academic purposes only and is intended to demonstrate
technical capabilities» (`src/CosyVoice/README.md`, стр. 274–275).

**Состав артефакта (что реально скачивается, 8,4 ГБ):**

| Файл | Что это | Лицензия |
|---|---|---|
| `llm.pt`, `llm.rl.pt` | LLM-часть (Qwen2-энкодер + speech-эмбеддинги) | Apache-2.0 (веса модели) |
| `flow.pt`, `flow.decoder.estimator.fp32.onnx` | flow matching + ONNX-экспорт | Apache-2.0 |
| `hift.pt` | HiFT-GAN вокодер | Apache-2.0 (в составе репозитория) |
| `speech_tokenizer_v3.onnx` | собственный токенизатор | Apache-2.0 |
| `campplus.onnx` | speaker-encoder CAM++ (3D-Speaker) | Apache-2.0 |
| `CosyVoice-BlankEN/` | база Qwen2 (config + `model.safetensors` + токенизатор) | Apache-2.0 (Qwen2) |
| `third_party/Matcha-TTS` | код flow-matching | **MIT** (проверено локально: `LICENSE`, «Copyright (c) 2023 Shivam Mehta») |

**Почему CONDITIONAL, а не PASS.**

1. Дисклеймер «academic purposes only» стоит в README рядом с лицензией.
   Юридически Apache-2.0 первичен и дисклеймер не является лицензионным
   условием (он про примеры и демо-контент), но формулировка двусмысленная —
   её должен оценить юрист перед коммерческой поставкой. Пока это
   **CONDITIONAL, а не PASS**.
2. Не закрыт состав опционального текстового фронтенда: в апстриме это
   `ttsfrd` (собственный ресурс Alibaba с отдельной лицензией) либо
   `WeTextProcessing`. В нашем прогоне фронтенд **не установлен** — модель
   сама пишет `no frontend is avaliable` и работает без нормализации текста.
   Если Auraloom захочет нормализацию, лицензию `ttsfrd` придётся проверять
   отдельно.
3. Код репозитория содержит заимствования (AcademiCodec и др.) — атрибуции
   нужно перенести в NOTICE при поставке.

**Распространение весов.** Apache-2.0 разрешает. Ограничений на
модификацию нет. Требуется NOTICE с текстом Apache-2.0 и атрибуцией
FunAudioLLM/Alibaba, плюс MIT-уведомление Matcha-TTS, если её код
поставляется.

## 4. Chatterbox Multilingual V3 — CONDITIONAL / UNVERIFIED

**Код.** `resemble-ai/chatterbox`, `LICENSE` — MIT, «Copyright (c) 2025
Resemble AI» (<https://github.com/resemble-ai/chatterbox/blob/master/LICENSE>).
Локально подтверждено: `chatterbox_tts-0.1.7.dist-info/licenses/LICENSE` —
MIT, поле `License: MIT License`.

**Веса.** `ResembleAI/chatterbox` — `license: mit` в карточке
(<https://huggingface.co/ResembleAI/chatterbox>). Мультиязычные файлы лежат
в том же репозитории: `t3_mtl23ls_v3.safetensors`, `s3gen_v3.safetensors`,
`mtl_tokenizer.json`, `grapheme_mtl_merged_expanded_v1.json`,
`Cangjie5_TC.json`. Ревизия снапшота: `5bb1f6ee58e50c3b8d408bc82a6d3740c2db6e18`.

**Водяной знак.** `resemble-perth==1.0.1`, MIT, «Copyright (c) 2025 Resemble
AI» (проверено локально). Ограничений на использование не накладывает, но
**каждый** сгенерированный файл содержит невоспринимаемый водяной знак.
Практические следствия: (а) аудио Auraloom будет помечено как синтетическое —
это скорее соответствует требованиям маркировки ИИ-контента; (б) это надо
указать в документации продукта, чтобы не заявлять «чистый» выход.

**Почему CONDITIONAL/UNVERIFIED.**

1. **Цепочка токенизатора.** Карточка в разделе Acknowledgements называет
   **Llama 3**; файлы `mtl_tokenizer.json` и `grapheme_mtl_merged_expanded_v1.json`
   унаследованы от этой линейки. Лицензия Llama 3 Community License содержит
   собственные условия (в т.ч. ограничения для получателей >700 млн MAU и
   требование отображать «Built with Llama» для производных моделей).
   Применима ли она к **токенизатору как данным** — **не установлено**;
   в самом репозитории файла лицензии Llama нет. Статус: **UNVERIFIED,
   требует юридической проверки**, а не «MIT на всё».
2. `s3tokenizer==0.3.0` — **Apache-2.0** (проверено локально в `METADATA`);
   это отдельный компонент, его NOTICE нужен.
3. Апстрим **официально свёрнут**: README заявляет «As of August 2026,
   Chatterbox is retired research and is no longer maintained». Это не
   лицензионная проблема, но риск сопровождения: обновлений и исправлений
   не будет.
4. Обучающие данные не названы («0.5M hours of cleaned data»), отдельных
   условий по ним нет.

**Распространение весов.** MIT разрешает, включая модификацию и
сублицензирование; нужен copyright notice.

---

## 5. Что должно попасть в NOTICE/поставку (по каждой модели)

| Модель | Обязательные тексты/атрибуции |
|---|---|
| Qwen3-TTS | Apache-2.0 (полный текст), «Copyright 2026 Alibaba Cloud», три репозитория весов + `qwen-tts` |
| ZONOS3-Mini | MIT (Zyphra), Apache-2.0 (веса), NOTICE порта: AntSpeaker, Transformers, torchaudio BSD-2, `zyphra-textnorm` (MIT/Apache-2.0/Unicode-3.0) |
| CosyVoice 3 | Apache-2.0 (FunAudioLLM/Alibaba), MIT Matcha-TTS, атрибуция заимствований (AcademiCodec и др.), при использовании `ttsfrd` — его лицензия |
| Chatterbox | MIT (Resemble AI 2025), Apache-2.0 s3tokenizer, MIT PerTh, уведомление о водяном знаке; **плюс** решение юриста по Llama-3-токенизатору |

## 6. Ограничения этого аудита

- Проверялись лицензии кода/весов/пакетов, **не** проводился патентный
  анализ и не оценивалась охрана голоса пользователя как объекта прав.
- Условия обучающих данных у всех четырёх моделей не публикуются; отдельно
  оговорённых ограничений в карточках нет — это «нет данных», а не
  «подтверждено отсутствие».
- Ссылки на Llama 3 в Chatterbox — единственный существенный
  неразрешённый пункт; он помечен `UNVERIFIED`, а не списан как безопасный.
- Ни один статус не является юридическим заключением; PASS/CONDITIONAL
  означают «доказательства найдены/условия известны», а не «юрист одобрил».
