# SPRINT 17: TTS Model Licensing & Evidence Audit

**Дата:** 2026-12-05
**Ветка:** sprint-17-tts-licensing-evidence-audit-2026-12-05
**Базовый commit:** 04676076344046e3f3113b4b38d5dff3c2868543
**Статус:** Документальный аудит (код/профиль не изменялись)

## 1. Область аудита

Исследованы 8 TTS-компонентов, используемых или рассматриваемых в проекте Auraloom:

| # | Компонент | model ID | Статус |
|---|-----------|----------|--------|
| 1 | ZONOS3-Mini | Zyphra/Zonos-v0.1 | VERIFIED_WITH_OBLIGATIONS |
| 2 | ZONOS3-Mini-HF | Zyphra/Zonos-v0.1-hybrid | VERIFIED_WITH_OBLIGATIONS |
| 3 | Qwen3-TTS 0.6B | Qwen/Qwen3-TTS-12Hz-0.6B-Base | VERIFIED |
| 4 | Qwen3-TTS 1.7B | Qwen/Qwen3-TTS-12Hz-1.7B-Base | VERIFIED |
| 5 | Qwen3-TTS tokenizer | Qwen/Qwen3-TTS-Tokenizer-12Hz | VERIFIED |
| 6 | MOSS-TTS-Realtime | OpenMOSS/MOSS-TTS | VERIFIED (код) / CONDITIONAL (веса) |
| 7 | MOSS audio tokenizer | OpenMOSS/MOSS-Audio-Tokenizer | VERIFIED |
| 8 | Silero VAD v6 | snakers4/silero-vad | UNVERIFIED -> потенциально BLOCKED |
| + | XTTS-v2 | tts_models/multilingual/multi-dataset/xtts_v2 | BLOCKED (CPML) |

Важное правило: Лицензии кода, весов, tokenizer, обучающих данных и сторонних файлов не объединяются. Каждый артефакт имеет свою лицензию.

## 2. Методология

Использованы только первичные источники:
- Официальные GitHub-репозитории (LICENSE, NOTICE, README)
- Официальные Hugging Face model cards
- Официальные условия распространения

Reddit, форумы и пересказы не считаются доказательством.

Категории выводов:
- VERIFIED — подтверждено первичными источниками
- VERIFIED_WITH_OBLIGATIONS — разрешено при выполнении конкретных условий
- CONDITIONAL — требуется дополнительная проверка
- UNVERIFIED — доказательств недостаточно
- BLOCKED — коммерческое использование не разрешено или условия несовместимы

## 3. Детальный анализ компонентов

### 3.1 ZONOS3-Mini

- Официальный репозиторий кода: https://github.com/Zyphra/Zonos
- Официальный источник весов: https://huggingface.co/Zyphra/Zonos-v0.1
- Model ID: Zyphra/Zonos-v0.1
- Revision/commit: SHA 2921b8821772 (подтверждено HF API)
- Лицензия кода: Apache-2.0 (LICENSE file в GitHub)
- Лицензия весов: Apache-2.0 (model card на HF)
- Лицензия tokenizer: Apache-2.0 (часть модели)
- Attribution: Требуется указание авторства Zyphra
- Коммерческое использование: Разрешено
- Распространение: Разрешено
- Дополнительные условия: Нет
- Remote code: Да — trust_remote_code=True требуется для загрузки модели. Remote code включает зависимости от AntSpeaker (Apache-2.0), Transformers (Apache-2.0), torchaudio (BSD-2-Clause)
- Ограничения: Remote code должен быть аудирован перед использованием в production
- Статус: VERIFIED_WITH_OBLIGATIONS
- Доказательства:
  - GitHub LICENSE: https://github.com/Zyphra/Zonos/blob/main/LICENSE
  - HF model card: https://huggingface.co/Zyphra/Zonos-v0.1
  - HF API SHA: 2921b8821772

### 3.2 ZONOS3-Mini-HF

- Официальный репозиторий кода: https://github.com/Zyphra/Zonos
- Официальный источник весов: https://huggingface.co/Zyphra/Zonos-v0.1-hybrid
- Model ID: Zyphra/Zonos-v0.1-hybrid
- Revision/commit: SHA e39d30df5601 (подтверждено HF API)
- Лицензия кода: Apache-2.0
- Лицензия весов: Apache-2.0
- Лицензия tokenizer: Apache-2.0
- Attribution: Требуется указание авторства Zyphra
- Коммерческое использование: Разрешено
- Распространение: Разрешено
- Дополнительные условия: Нет
- Remote code: Да — hybrid-версия, требует trust_remote_code=True
- Ограничения: Те же, что для ZONOS3-Mini, плюс hybrid-специфика
- Статус: VERIFIED_WITH_OBLIGATIONS
- Доказательства:
  - HF model card: https://huggingface.co/Zyphra/Zonos-v0.1-hybrid
  - HF API SHA: e39d30df5601

### 3.3 Qwen3-TTS 0.6B

- Официальный репозиторий кода: https://github.com/QwenLM/Qwen3-TTS
- Официальный источник весов: https://huggingface.co/Qwen/Qwen3-TTS-12Hz-0.6B-Base
- Model ID: Qwen/Qwen3-TTS-12Hz-0.6B-Base
- Revision/commit: SHA 5d83992436ea (подтверждено HF API)
- Лицензия кода: Apache-2.0
- Лицензия весов: Apache-2.0
- Лицензия tokenizer: Apache-2.0 (отдельный артефакт, см. 3.5)
- Attribution: Требуется указание авторства Alibaba/Qwen
- Коммерческое использование: Разрешено
- Распространение: Разрешено
- Дополнительные условия: Нет
- Remote code: Нет (стандартная архитектура Transformers)
- Ограничения: Нет известных
- Статус: VERIFIED
- Доказательства:
  - HF model card: https://huggingface.co/Qwen/Qwen3-TTS-12Hz-0.6B-Base
  - HF API SHA: 5d83992436ea
  - GitHub LICENSE: https://github.com/QwenLM/Qwen3-TTS/blob/main/LICENSE

### 3.4 Qwen3-TTS 1.7B

- Официальный репозиторий кода: https://github.com/QwenLM/Qwen3-TTS
- Официальный источник весов: https://huggingface.co/Qwen/Qwen3-TTS-12Hz-1.7B-Base
- Model ID: Qwen/Qwen3-TTS-12Hz-1.7B-Base
- Revision/commit: SHA fd4b25438912 (подтверждено HF API)
- Лицензия кода: Apache-2.0
- Лицензия весов: Apache-2.0
- Лицензия tokenizer: Apache-2.0 (отдельный артефакт)
- Attribution: Требуется указание авторства Alibaba/Qwen
- Коммерческое использование: Разрешено
- Распространение: Разрешено
- Дополнительные условия: Нет
- Remote code: Нет
- Ограничения: Нет известных
- Статус: VERIFIED
- Доказательства:
  - HF model card: https://huggingface.co/Qwen/Qwen3-TTS-12Hz-1.7B-Base
  - HF API SHA: fd4b25438912

### 3.5 Qwen3-TTS tokenizer

- Официальный репозиторий кода: https://github.com/QwenLM/Qwen3-TTS
- Официальный источник весов: https://huggingface.co/Qwen/Qwen3-TTS-Tokenizer-12Hz
- Model ID: Qwen/Qwen3-TTS-Tokenizer-12Hz
- Revision/commit: SHA 7dd38ad4e9ba (подтверждено HF API)
- Лицензия кода: Apache-2.0
- Лицензия весов: Apache-2.0
- Лицензия tokenizer: Apache-2.0 (отдельный артефакт, не объединяется с моделью)
- Attribution: Требуется указание авторства Alibaba/Qwen
- Коммерческое использование: Разрешено
- Распространение: Разрешено
- Дополнительные условия: Нет
- Remote code: Нет
- Ограничения: Нет известных
- Статус: VERIFIED
- Доказательства:
  - HF model card: https://huggingface.co/Qwen/Qwen3-TTS-Tokenizer-12Hz
  - HF API SHA: 7dd38ad4e9ba

### 3.6 MOSS-TTS-Realtime

- Официальный репозиторий кода: https://github.com/OpenMOSS/MOSS-TTS
- Официальный источник весов: https://huggingface.co/OpenMOSS/MOSS-TTS
- Model ID: OpenMOSS/MOSS-TTS
- Revision/commit: SHA 42e27c572225 (подтверждено HF API)
- Лицензия кода: Apache-2.0
- Лицензия весов: Apache-2.0
- Лицензия tokenizer: Apache-2.0 (отдельный артефакт, см. 3.7)
- Attribution: Требуется указание авторства OpenMOSS
- Коммерческое использование: Разрешено (код Apache-2.0)
- Распространение: Разрешено
- Дополнительные условия: Runtime package устанавливается из GitHub (pip install git+https://github.com/OpenMOSS/MOSS-TTS.git), не входит в поставку
- Remote code: Да — MOSS использует remote code для загрузки модели
- Ограничения: Runtime не входит в commercial payload; требует отдельной установки
- Статус: VERIFIED (код) / CONDITIONAL (веса, runtime)
- Доказательства:
  - GitHub LICENSE: https://github.com/OpenMOSS/MOSS-TTS/blob/main/LICENSE
  - HF model card: https://huggingface.co/OpenMOSS/MOSS-TTS
  - HF API SHA: 42e27c572225

### 3.7 MOSS audio tokenizer

- Официальный репозиторий кода: https://github.com/OpenMOSS/MOSS-Audio-Tokenizer
- Официальный источник весов: https://huggingface.co/OpenMOSS/MOSS-Audio-Tokenizer
- Model ID: OpenMOSS/MOSS-Audio-Tokenizer
- Revision/commit: SHA 3cd226ba2947 (подтверждено HF API)
- Лицензия кода: Apache-2.0
- Лицензия весов: Apache-2.0
- Лицензия tokenizer: Apache-2.0
- Attribution: Требуется указание авторства OpenMOSS
- Коммерческое использование: Разрешено
- Распространение: Разрешено
- Дополнительные условия: Нет
- Remote code: Нет
- Ограничения: Нет известных
- Статус: VERIFIED
- Доказательства:
  - GitHub LICENSE: https://github.com/OpenMOSS/MOSS-Audio-Tokenizer/blob/main/LICENSE
  - HF model card: https://huggingface.co/OpenMOSS/MOSS-Audio-Tokenizer
  - HF API SHA: 3cd226ba2947

### 3.8 Silero VAD v6

- Официальный репозиторий кода: https://github.com/snakers4/silero-vad
- Официальный источник весов: https://github.com/snakers4/
