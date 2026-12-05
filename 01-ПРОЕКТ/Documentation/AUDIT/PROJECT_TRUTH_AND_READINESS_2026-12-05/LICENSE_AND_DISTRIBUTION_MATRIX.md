# LICENSE AND DISTRIBUTION MATRIX — Auraloom (Sprint 21)

Дата: 2026-12-05. База: ветка `sprint-20.2-final-documentation-alignment-2026-12-05`, commit `fde0f208706fbd72d28fac462088f000de700f07`.

Правило: статус кода, весов и данных разделены. Лицензия исходного кода не является автоматическим подтверждением лицензии весов/данных. Отсутствие компонента в коммерческом архиве не доказывает отсутствие лицензионной проблемы во всём репозитории.

Легенда статуса: APPROVED / CONDITIONAL / UNVERIFIED / BLOCKED / NOT_APPLICABLE.

## 1. TTS-движки

| Компонент | Код | Веса | Данные | Payload (коммерч.) | Лицензия кода | Лицензия весов | Право коммерч. использования | Право модификации | Право распространения | Attribution/Notices | Remote code | Что попадает в продукт | Доказательства | Статус | Что нужно для закрытия |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| ZONOS3-Mini (zonos3-mini) | Apache-2.0 (MIT рантайм) | Apache-2.0 | n/a | входит (дефолт) | Apache-2.0 / MIT | Apache-2.0 | да (условно) | да | да | требуется | review_remote_code не оформлен | веса + рантайм | Sprint 17 (VERIFIED_WITH_OBLIGATIONS) | CONDITIONAL | оформить pin_revision, attribution, review_remote_code как structured evidence или заменить |
| ZONOS3-Mini-HF (zonos3-mini-hf) | MIT | Apache-2.0 | n/a | входит | MIT | Apache-2.0 | да (условно) | да | да | требуется | не оформлен | веса HF | Sprint 17 | CONDITIONAL | то же |
| Qwen3-TTS 0.6B | Apache-2.0 | Apache-2.0 | n/a | входит (выбор) | Apache-2.0 | Apache-2.0 | да | да | да | требуется (Alibaba Cloud) | нет | веса + токенизатор | Sprint 19 (APPROVED) | APPROVED (без structured evidence) | оформить conditions как dict/evidence |
| Qwen3-TTS 1.7B | Apache-2.0 | Apache-2.0 | n/a | входит (выбор) | Apache-2.0 | Apache-2.0 | да | да | да | требуется | нет | веса | Sprint 19 | APPROVED (без structured evidence) | то же |
| Qwen3 tokenizer | Apache-2.0 | Apache-2.0 | n/a | входит | Apache-2.0 | Apache-2.0 | да | да | да | требуется | нет | токенизатор | Sprint 19 | APPROVED (без structured evidence) | то же |
| MOSS-TTS-Realtime | Apache-2.0 | Apache-2.0 | n/a | входит (экспериментальный) | Apache-2.0 | Apache-2.0 | да (условно) | да | да | требуется | remote code + runtime package не оформлены | веса ~11 ГБ VRAM | Sprint 17 (VERIFIED/CONDITIONAL) | CONDITIONAL | оформить remote_code, runtime_package, pin_revision |
| MOSS audio tokenizer | Apache-2.0 | Apache-2.0 | n/a | входит | Apache-2.0 | Apache-2.0 | да (условно) | да | да | требуется | отсутствует (Sprint 17) | токенизатор | Sprint 17 (VERIFIED) / профиль CONDITIONAL | CONDITIONAL (расхождение) | согласовать статус профиля с аудитом; оформить evidence |
| XTTS-v2 (xtts, coqui-tts) | CPML | CPML | n/a | НЕ входит (исключён) | CPML | CPML | нет (некоммерческая) | ограничено | нет | n/a | n/a | только инструментальный модуль `tools/xtts_clone.py` | LEGAL/MODEL_LICENSES.md (CPML) | BLOCKED | письменное разрешение Coqui или удаление/замена движка |

## 2. ASR / MT / VAD

| Компонент | Код | Веса | Данные | Payload | Лицензия кода | Лицензия весов | Коммерч. использование | Модификация | Распространение | Attribution | Remote code | Что попадает | Доказательства | Статус | Закрытие |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| faster-whisper (ASR) | MIT | MIT/Apache (модель) | n/a | входит | MIT | MIT (модель Whisper) | да | да | да | требуется | нет | ASR модель large-v3-turbo int8 | код+модель | APPROVED (подразумевается) | подтвердить модель Whisper лицензию (MIT) |
| opus-mt (Helsinki-NLP) | Apache-2.0 | Apache-2.0 / CC-BY-4.0 | n/a | входит | Apache-2.0 | Apache-2.0 (большинство), CC-BY-4.0 (en-de, ru-en, zh-en) | да | да | да | требуется (Helsinki-NLP) | нет | 49 пар моделей | LEGAL/README.md | APPROVED (с attribution) | убедиться, что CC-BY-4.0 пары включены в notices |
| Silero VAD v6 (silero_vad_v6.onnx) | MIT | UNVERIFIED | n/a | входит | MIT (подтверждён) | UNKNOWN (README badge CC BY-NC 4.0 ≠ доказательство) | неизвестно | неизвестно | неизвестно | неизвестно | нет | ONNX-файл в faster_whisper/assets | Sprint 17/19 | UNVERIFIED | первичный источник лицензии ONNX-файла или замена VAD |

## 3. Вложенные бинарные данные (7 artifacts)

| Компонент | Файл | Пакет | Лицензия кода (METADATA) | Лицензия данных | Payload | Что попадает | Доказательства | Статус | Закрытие |
|---|---|---|---|---|---|---|---|---|---|
| librosa intervals.msgpack | engine/.../librosa/core/intervals.msgpack | librosa 1.0.0 | ISC | UNVERIFIED (data ≠ code) | входит | внутренняя таблица интервалов | Sprint 16 (SHA fb2159...) | UNVERIFIED | первичное подтверждение, что ISC покрывает файл, или оформить компонент с attribution |
| qwen_tts mel_filters.npz | engine/.../qwen_tts/core/tokenizer_25hz/vq/assets/mel_filters.npz | qwen_tts 0.1.1 | Apache-2.0 | UNVERIFIED | входит | mel-фильтры | Sprint 16 (SHA 7450ae...) | UNVERIFIED | подтверждение происхождения (.npz копия Whisper или отдельная генерация) |
| scipy sobol direction numbers | engine/.../scipy/stats/_sobol_direction_numbers.npz | scipy 1.18.1 | BSD-3-Clause | UNVERIFIED | входит | таблица Sobol (Joe & Kuo 2008) | Sprint 16 (SHA 485993...) | UNVERIFIED | сохранение уведомления Joe & Kuo; первичный источник |
| sentencepiece nfkc.bin | engine/.../sentencepiece/package_data/nfkc.bin | sentencepiece 0.2.3 | Apache-2.0 | UNVERIFIED (Unicode License v3?) | входит | Unicode NFKC таблица | Sprint 16 (SHA 7e46d9...) | UNVERIFIED | применимость Unicode License v3 к скомпилированным бинарникам |
| sentencepiece nfkc_cf.bin | engine/.../sentencepiece/package_data/nfkc_cf.bin | sentencepiece 0.2.3 | Apache-2.0 | UNVERIFIED | входит | Unicode NFKC (casefold) | Sprint 16 (SHA d8dfef...) | UNVERIFIED | то же |
| sentencepiece nmt_nfkc.bin | engine/.../sentencepiece/package_data/nmt_nfkc.bin | sentencepiece 0.2.3 | Apache-2.0 | UNVERIFIED | входит | Unicode NFKC (NMT) | Sprint 16 (SHA 1e2c7b...) | UNVERIFIED | то же |
| sentencepiece nmt_nfkc_cf.bin | engine/.../sentencepiece/package_data/nmt_nfkc_cf.bin | sentencepiece 0.2.3 | Apache-2.0 | UNVERIFIED | входит | Unicode NFKC (NMT casefold) | Sprint 16 (SHA 2c0351...) | UNVERIFIED | то же |

## 4. Аудиоресурсы

| Компонент | Файлы | Payload (коммерч.) | Лицензия | Статус | Закрытие |
|---|---|---|---|---|---|---|
| 18 WAV prompts (voices/prompts/*.wav) | 18 WAV | исключены (packaging_rules) | UNVERIFIED | UNVERIFIED | подтвердить права на голос/аудио или исключить из продукта |
| 132 MP3 (player/mp3/) | 132 MP3 | исключены | UNVERIFIED | UNVERIFIED | подтвердить права или исключить |
| tts_ref (voices/prompts/tts_ref/) | reference WAV | исключены | UNVERIFIED | UNVERIFIED | подтвердить права или исключить |
| XTTS fixture (tools/fixtures/outgoing_ru.wav) | 1 WAV | исключён (tools/fixtures не в поставке) | CPML (BLOCKED) | BLOCKED | удалить из репозитория или заменить на не-CPML образец |

## 5. Инфраструктура и сторонние компоненты

| Компонент | Лицензия | Payload | Статус | Закрытие |
|---|---|---|---|---|---|
| Qt / PySide6 6.12 | LGPLv3 | входит | APPROVED (с условиями) | тексты лицензий, уведомление, доступность исходников Qt; GPLv3-only модули исключены (tools/qt_modules.py); сборка ONEDIR (--onefile запрещён) |
| VB-CABLE | donationware VB-Audio | не входит (устанавливается пользователем/установщиком) | APPROVED (с условиями) | указание www.vb-cable.com |
| piper_tts | GPL-3.0-or-later | удалён (0 файлов в сборке) | RESOLVED (Sprint 16) | — |
| Python (приложение 3.14 / движок 3.12) | PSF License | входит | APPROVED | — |
| CUDA / PyTorch | BSD-style / NVIDIA EULA | входит (движок) | APPROVED (с условиями) | проверить EULA NVIDIA для распространения |
| Код Auraloom | не оформлен | входит | UNVERIFIED (решение владельца) | принять решение о лицензии кода (LEGAL/LICENSE_DECISIONS.md) |

## 6. Инструменты разработки, попадающие в сборку

| Компонент | Файл | Payload | Лицензия | Статус | Закрытие |
|---|---|---|---|---|---|
| xtts_clone.py | app/_internal/tools/xtts_clone.py | входит (инструментальный модуль) | CPML (BLOCKED) | BLOCKED | удалить или заменить, если XTTS исключается |
| voice_everything.py, check_*.py, voice_similarity.py и др. CLI | tools/ | частично входит (workspace/tools) | смешанные | UNVERIFIED | проверить, какие CLI попадают в поставку и их лицензии |

## 7. Сводка по статусам

- APPROVED: Qt/PySide6 (с условиями), VB-CABLE (с условиями), Python, CUDA/PyTorch (с условиями), Qwen3-TTS (без structured evidence), большинство opus-mt, faster-whisper (подразумевается).
- CONDITIONAL: ZONOS3-Mini, ZONOS3-Mini-HF, MOSS-TTS-Realtime, MOSS audio tokenizer.
- UNVERIFIED: Silero VAD веса, 18 WAV, 132 MP3, tts_ref, 7 binary artifacts, код Auraloom.
- BLOCKED: XTTS-v2, XTTS fixture.
- RESOLVED: piper_tts.

## 8. Принципы (запреты Sprint 21)

- Не считать лицензию исходного кода автоматическим подтверждением лицензии весов/данных/бинарных таблиц.
- Не считать наличие LICENSE-файла достаточным подтверждением прав на все вложенные данные.
- Не объявлять компонент APPROVED без доказательств.
- Не удалять проблемные компоненты из профиля только ради уменьшения findings.
- Не ослаблять правила Gate.
- Отсутствие компонента в коммерческом архиве не доказывает отсутствие лицензионной проблемы во всём репозитории/продукте.
- Повторные findings (Silero #7/#11) — один объект; SentencePiece #15-#18 — четыре файла; ZONOS3/MOSS #1-#4 — четыре компонента.
