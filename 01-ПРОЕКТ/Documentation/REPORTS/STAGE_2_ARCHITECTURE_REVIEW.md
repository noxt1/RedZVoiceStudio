# STAGE_2_ARCHITECTURE_REVIEW

Архитектурное ревью clean-room спеки голосового движка Auraloom
(`REPORTS/AURALOOM_VOICE_ENGINE_TECHNICAL_SPEC.md`, v1.0, SPEC ONLY).

| Поле | Значение |
|---|---|
| Документ | `STAGE_2_ARCHITECTURE_REVIEW.md` |
| Версия | 1.0 — REVIEW |
| Дата | 2026-12-09 |
| Репозиторий | `C:\Users\cyril\Downloads\123\redz_mx_soundboard` |
| Ветка | `research/zonos-prefix-streaming-stage1-2026-12-08` |
| HEAD (проверен `git log -1`) | `30b7111` — «docs(stage2): add clean-room voice engine technical specification» |
| Этап ROADMAP | Stage 2 — `REVIEW`; Stage 1 — `IN PROGRESS` (прототип есть, интеграция не доказана); Stage 3 — design only; Stage 4 — `NOT STARTED` |
| Статус | `REVIEW` — подготовлено для владельца; реализация не начата |
| Границы | Только документация: production-код, аудиотракт, IPC, веса и бенчмарки не менялись |

**Что это за документ.** Ревью спеки Stage 2 как проектного контракта: проверка
полноты, внутренней согласованности, границ модулей, IPC/латентностной модели,
качества, памяти, лицензионных границ. Оно не является юридической
консультацией и не принимает решений за владельца.

**Метод.** Прочитаны: `README.md`, `AGENTS.md`, `AI_HANDOFF.md`,
`CONTRIBUTING_AI.md`, `PROJECT_STATUS.md`, `ROADMAP.md`, `TEST_RESULTS.md`,
`RESEARCH_INDEX.md`, `DECISIONS.md`, `ARCHITECTURE.md`,
`REPORTS/AURALOOM_VOICE_ENGINE_TECHNICAL_SPEC.md`,
`REPORTS/STAGE_1_ZONOS_PREFIX_STREAMING.md`,
`REPORTS/OVERNIGHT_STREAMING_TTS_RESEARCH.md`, а также внешние
`B:\Auraloom-TTS-Research-2026-12-08\AURALOOM_STREAMING_ENGINE_ARCHITECTURE.md`,
`AURALOOM_STREAMING_ENGINE_INTEGRATION_REVIEW.md`,
`XTTS_ARCHITECTURE_AND_REIMPLEMENTATION.md`. Числа не перемерялись; новые тесты
в этом ревью не запускались (документационный юнит). Untracked-файлы
`Documentation/AUDIT/…` не трогались.

---

## (1) Executive Summary

**Вердикт: APPROVE WITH CONDITIONS.**

Спека Stage 2 — добротная карта будущего движка: 28 модулей, 28 принципов,
22 неизвестных, 10 лицензионных границ, честные evidence-метки. Она правильно
разделяет TTFA / First Chunk / T6 / T7, запрещает выдавать вендорский «first
packet» за audible start, фиксирует инвариант «одна TTS-модель в памяти» и
проводит лицензионную границу по слою весов, а не по коду. Как Stage 2
deliverable это **почти готово к принятию владельцем**.

Но это **не контракт на реализацию**: спека не содержит обязательства
«поглотить, а не продублировать» существующие механизмы, не определяет
происхождение `played_ms` в `ack` и не описывает отмену запросов перед сменой
модели. Эти три пункта (P0) должны попасть в спеку или в её утверждённое
дополнение до старта интеграции.

Главные цифры ревью:

- Модули: **28 проверено**, **2 проблемных** (M-09 lifecycle switch, M-10
  transport-семантика), **6 с замечаниями**, 20 без замечаний.
- Принципы: 28 проверено; **5 формулировок** поданы как «универсальные», хотя
  являются XTTS-специфичным выбором (P-01, P-02, P-05, P-07 и связанное
  требование VC-05).
- Неизвестные: 22; **3 P0** (U-02, U-03, U-14), 14 P1, 4 P2, 1 P3.
- Реализация закрывает **U-03, U-04, U-06, U-07**; приёмку
  латентности/качества блокируют **U-02, U-05, U-08, U-14, U-19**;
  коммерческий выпуск — **U-10…U-12, U-22**.
- Латентность: цели **P50 ≤ 500 мс / P90 ≤ 700 мс / ~1 с** остаются целями,
  а не достигнутыми результатами. Локально доказаны TTFA (~300 мс) и T6
  (536–672 мс); audible start не доказан (T7 ~1,56 с в одном прогоне, маршрут
  0,8–1,6 с).
- Тесты: **не запускались** (документационное ревью). Последний полный прогон
  зафиксирован в `TEST_RESULTS.md`: 973 OK, 1 skip на `554832f`.

---

## (2) Overall assessment

### 2.1 Что спека делает хорошо

1. **Evidence-дисциплина.** `MEASURED / DERIVED / ESTIMATED / CLAIMED /
   UNVERIFIED` заданы явно; §0 говорит, что новых замеров нет, и числа
   цитируются с условиями. Это соответствует правилам `README.md`,
   `AGENTS.md` и `CONTRIBUTING_AI.md`.
2. **Разделение метрик.** T0–T9 и правила «T6 никогда не T7», «TTFA не
   playback start» соответствуют Stage 1 §C и Overnight §1. Цели не выданы за
   факты (§5.3 помечает их `ESTIMATED`).
3. **Backend-нейтральность.** Планирование по `capabilities()`, а не по имени
   модели (SR-01), — правильный контракт; он совпадает с дизайном
   `auraloom_stream` и с существующим `TtsBackend`.
4. **Инварианты памяти и жизненного цикла.** Одна TTS-модель (MR-01), GUI не
   импортирует torch (MR-02), `READY` только после реального прогрева
   (SR-14), `MODEL_MISSING` ≠ `ERROR` (SR-15).
5. **Лицензионные границы.** LC-01…LC-10 разделяют MPL-код, CPML-веса,
   дистилляцию, права на голос и сторонние компоненты. Архитектурная
   близость не объявляется юридической чистотой (LC-05), решение оставлено
   владельцу и юристу (LC-08).

### 2.2 Что спека не делает

- Не задаёт **критериев приёмки для model-side модулей** M-20…M-28 (у них
  статус `PLANNED`, но нет ни одного acceptance-теста, в отличие от SR/CR/VC/MR).
- Не фиксирует, **какие существующие механизмы она заменяет** (см. 2.3).
- Не даёт бюджета RAM, только VRAM и буферы.
- Не даёт протокола прослушивания, хотя сама признаёт его главным качественным
  пробелом (U-14).

### 2.3 Три обязательные проверки

| Проверка | Ответ | Доказательство / замечание |
|---|---|---|
| Спека выдаёт XTTS-специфичные допущения за универсальные свойства любой собственной модели? | **Частично** | P-01 (21,53 Гц), P-02 (latent→vocoder), P-05 (Perceiver-префикс), P-07 (32 латента), VC-05 (усреднение 6-с чанков) — это выбор XTTS, а не свойство «любой модели». Спека маркирует их как «class», но не как «вариант с альтернативами». Zonos работает на ~15 Гц дискретных кодов, Qwen — на 12 Гц. Рекомендация: пометить «XTTS-specific choice; requires ablation» (см. P1-04). |
| M-01…M-28 дублируют ответственности или создают второй control plane? | **Структурно нет, контрактно — не доказано** | В таблице нет двух модулей с одной и той же ответственностью. Но M-03 (кэш) и M-23/M-24 (producers), M-04 (scheduler) и M-08 (cancellation), M-27 (provenance) и `LEGAL/` пересекаются без явной границы владения. Самое опасное: спека не запрещает реализовать M-04…M-10 **рядом** с `_TtsGate`, `Engine.gen`, `_tts_seq`, `_incoming_floor`, `MicBridge`-очередями и `LiveEngine._play_queue`. |
| Новая архитектура поглощает существующие механизмы, а не создаёт параллельные очереди/замки/playback-владельцев? | **Дизайн — да, спека — нет** | `AURALOOM_STREAMING_ENGINE_ARCHITECTURE.md` §15 и `INTEGRATION_REVIEW.md` §5 явно требуют поглощения. В спеке нет ни одного упоминания этих механизмов и нет правила «один владелец». Это P0-01. |

---

## (3) Critical P0 remarks

P0 = должно быть исправлено до принятия спеки как контракта реализации или до
первого интеграционного шага.

### P0-01. Нет «absorption contract»: спека не запрещает второй control plane

- **Проблема.** §3.1 определяет M-01…M-10 как новые модули `auraloom_stream`,
  но нигде не сказано, что они заменяют `_TtsGate`, `Engine.gen`/`_bump_gen`,
  `_tts_seq`, `_incoming_floor`, `_clear_play`, очереди `MicBridge` и
  `LiveEngine._play_queue`, `IncomingTTSProvider`. `INTEGRATION_REVIEW.md` §5
  прямо предупреждает: собственный generation counter, собственные queue caps
  или собственный playback deque рядом со старыми создадут два control plane
  и размножат гонки.
- **Следствие.** Реализатор может добавить `StreamingScheduler` параллельно
  `_TtsGate` и `AudioPlayback` параллельно `MicBridge` — спека это формально
  разрешает.
- **Требуемое исправление.** Добавить раздел «Single control plane / Absorption»
  с таблицей: существующий механизм → новый владелец → когда старый
  удаляется/оборачивается. Правило: на каждом migration phase в продукте
  существует ровно один владелец каждого ресурса (gate, generation, queue,
  playback, conditioning, metrics). Ссылка: `INTEGRATION_REVIEW.md` §5.

### P0-02. `ack(played_ms, buffered_ms)` не имеет определённого происхождения

- **Проблема.** §4.3 и M-10 вводят `ack(played_ms, buffered_ms)`, но не
  определяют, кто и как считает `played_ms`. Единственное корректное
  определение (дизайн §5.4): число сэмплов, **фактически забранных callback'ом
  устройства**, по каждому request через глобальный `sample_offset`. Если
  `played_ms` считать по поставленным в очередь чанкам, аудио будет объявлено
  сыгранным до того, как оно прозвучало, и отмена начнёт резать уже слышимое
  или, наоборот, оставит хвост.
- **Следствие.** Некорректные метрики, некорректная отмена, неверный release
  ducking, невозможная приёмка adaptive buffer.
- **Требуемое исправление.** Явно: `played_ms` = сэмплы, потреблённые
  device callback (монотонно, per request); `buffered_ms` = pushed − played;
  ack отправляет только consumer; producer никогда не увеличивает played при
  push. Инвариантные тесты: `played_ms == frames consumed`, `sum(offsets)`
  сходится с длительностью, отмена не откатывает played. Правило Stage 1:
  queued ≠ played.

### P0-03. Смена модели не отменяет запросы и держит gate на время загрузки

- **Проблема.** §4.4: `READY → select(other) → SWITCHING → UNLOADING →
  UNLOADED` без шага отмены. `INTEGRATION_REVIEW.md` P0: `switch_tts` держит
  замок синтеза 7–20 с на время загрузки, а `_TtsGate.acquire()` не отменяем.
  Дизайн §6.4, наоборот, содержит `cancel_all(MODEL_SWITCHED)` **до**
  `gate.acquire`.
- **Следующее исправление.** §4.4 должно включать: cancel session → дождаться
  границы клаузы (или немедленный токен-стоп) → acquire gate → unload →
  `gc`/`empty_cache` → invalidate conditioning → load/warm → READY. Новые
  запросы не входят в `CONDITIONING`, пока не `READY`; устаревшая загрузка не
  публикует `READY` (attempt generation). `CancelToken` проверяется внутри
  ожидания gate.

---

## (4) P1/P2 remarks

### P1

| ID | Замечание | Доказательство | Действие |
|---|---|---|---|
| P1-01 | T0 определён как «полный текст для TTS получен», поэтому `Playback Start = T7−T0` — это старт только TTS-части, а не E2E продукта. SR-11 требует «E2E отдельно», но E2E в T0–T9 отсутствует. | §5.1; `TEST_RESULTS.md` §6; Overnight §1 | Ввести две шкалы: `TTS Playback Start` (T7−T0) и `E2E Playback Start` (от PTT release / первого кадра микрофона); явно назвать T0. |
| P1-02 | В T0–T9 нет метки «buffer ready» (достигнут start threshold). T5 = push в очередь, T6 = device callback; при pre-roll 150 мс разница T6−T5 включает политику буфера, а не устройство. | §5.3 (T6−T5 = «one block + pre-roll»); Stage 1 §F (старт воспроизведения P50 385 мс) | Добавить T5b (buffer ready) и метрики `Pre-roll Delay = T5b−T5`, `Device Delay = T6−T5b`. |
| P1-03 | SR-05 принимает стыки по SNR/click, хотя VC-09 и Overnight §7.3 прямо говорят, что SNR не является метрикой качества. | SR-05; VC-09; P-26 | Приёмка стыков = SNR + детектор кликов + blind A/B прослушивание; добавить требования по интонации/просодии. |
| P1-04 | XTTS-специфичный выбор подан как универсальный принцип: P-01 (21,53 Гц), P-02 (latent→vocoder без кодека), P-05 (Perceiver-префикс), P-07 (32 латента), VC-05 (усреднение 6-с чанков). | XTTS config/paper; Zonos ~15 Гц; Qwen 12 Гц | Пометить «XTTS-specific choice, alternative exists» и требовать ablation до принятия в собственной модели. |
| P1-05 | Нет бюджета RAM; VRAM-цель ≤ 6 ГБ не согласована с измеренным Zonos ~5,4 ГБ и ASR ~1 ГБ: на conditioning (512 МБ) и активации остаётся почти ничего. | MR-01…MR-11; Stage 1 §A (`gpu_mem_used ~5,4 ГБ`); `AI_HANDOFF.md` G (ASR ~1019 МБ); G5 soak RAM 9228 МБ | Добавить RAM-бюджет процесса движка и VRAM-конверт **по каждому backend'у**, а не один общий; заявить, что 6 ГБ — цель проекта, а не гарантия для Zonos+ASR+игры. |
| P1-06 | M-27 «Provenance registry» дублирует канонические лицензионные записи `LEGAL/` и сгенерированную `LICENSE_MATRIX`, нарушая single-source-of-truth (D-15). | M-27; DECISIONS D-15 | M-27 = машинный индекс, ссылающийся на `LEGAL/` + `LICENSE_MATRIX`; направление истины одно и объявлено явно. |
| P1-07 | Early partial decode не имеет требования-политики: измерено 17–32 дБ на первом чанке, но ни SR, ни VC не говорят «выключено по умолчанию до прослушивания». | P-16; U-08; Stage 1 §E | Добавить SR: early partial decode — off by default; включается только после blind-прослушивания и ASR round-trip. |
| P1-08 | Нет acceptance-теста для длинных фраз и накопления ошибки stateful-декодера: CR-03 проверяет утечку состояния после отмены, но не дрейф на длинной фразе. | CR-03; U-19; Stage 1 §E | Добавить parity-тест stream vs whole decode на длинных фразах (численный допуск + прослушивание). |

### P2

| ID | Замечание | Действие |
|---|---|---|
| P2-01 | M-03 (`VoiceConditioningCache`) и M-23/M-24 (prefix/speaker encoders) пересекаются по владению artifact'ом. | Явно: encoders производят, M-03 только хранит/инвалидирует; artifact immutable. |
| P2-02 | M-02 определяет новый `TTSBackend`-protocol, не сказав, что он заменяет существующий `TtsBackend` (`tools/tts_backends.py`), а не добавляется рядом. | Написать «adapted from existing contract; old class becomes the implementation» (как §15 дизайна). |
| P2-03 | M-07 не требует сохранения существующих полей `phrase_timing` и privacy-правил diagnostics. | Перечислить сохраняемые поля и запрет текста/аудио/embedding'ов в metrics. |
| P2-04 | LC-09 ссылается на «decision D-07», но D-07 существует дважды: `DECISIONS.md` D-07 (prefix streaming) и `LEGAL/LICENSE_DECISIONS.md` D-07 (веса не включаются). | Квалифицировать ссылку: `LEGAL/LICENSE_DECISIONS.md` D-07. |
| P2-05 | U-09 (`mel_stats`) — артефакт XTTS, к собственному движку отношения не имеет. | Закрыть как «out of scope for own engine» или перенести в исторический вопрос. |
| P2-06 | Смешаны контексты частот: прототип 44,1 кГц, production 24 кГц, устройство 48 кГц; «first fragment 66,7 мс» — это 2940 сэмплов при 44,1 кГц. | Каждая метрика несёт `sample_rate`; buffer math — на частоте устройства; один ingress-resampler. |
| P2-07 | T9 в Stage 1 измерен только как симуляция часов устройства; §5.2 не содержит T9 и не помечает это. | Пометить T9 `MEASURED (simulated device clock only)` или не публиковать как измеренный. |
| P2-08 | Критерий Stage 1 «нет регрессии 933 тестов» устарел: текущий полный прогон — 973 OK, 1 skip на `554832f`. | Заменить на «полный набор тестов без регрессии (baseline в TEST_RESULTS)». |
| P2-09 | MR-10 (soak) не цитирует уже существующие длинные прогоны: 30-мин Zonos upstream (G5) и 6-мин XTTS (I6); 60-мин прогонов нет ни одного. | Сослаться и честно указать, что 60-мин soak не выполнялся. |

---

## (5) M-01..M-28 check table

Легенда: **OK** — ответственность единственная и совместима с существующим кодом;
**REMARK** — нужна граница/уточнение до реализации; **PROBLEM** — контракт
сейчас неверен или опасен.

| ID | Модуль | Ответственность | Пересечение / поглощение | Вердикт |
|---|---|---|---|---|
| M-01 | `core.types` | StreamRequest, AudioChunk, SynthParams, enums, sinks | Единственный словарь типов; существующие dict-события IPC должны конвертироваться в него на границе | OK |
| M-02 | `core.backend` | TTSBackend protocol, capabilities, registry | Заменяет существующий `TtsBackend`, не дополняет его; иначе два backend-контракта | REMARK (P2-02) |
| M-03 | `core.conditioning` | VoiceConditioningCache, ConditioningArtifact | Владеет только кэшем; M-23/M-24 производят artifact; eviction освобождает VRAM под gate | REMARK (P2-01) |
| M-04 | `core.scheduler` | Приоритеты, credit window, lookahead, preemption, merge | Один владелец очередей; не владеет cancel-токенами (M-08) и не считает played_ms (M-05) | REMARK (P0-02) |
| M-05 | `core.buffer` | Pre-roll, watermarks, played offsets, underruns | Поглощает `MicBridge._stream_q/_mon_q` и `LiveEngine._play_queue/_incoming_q`; один buffer на sink | OK |
| M-06 | `core.playback` | Один владелец на sink, crossfade, device reopen | Должен заменить оба существующих playback-пути; CABLE-микс и duck остаются в `MicBridge` | REMARK (P0-01) |
| M-07 | `core.metrics` | StreamMetrics: T0–T9, агрегаты | Должен сохранить существующие `phrase_timing`-поля и privacy-правила | REMARK (P2-03) |
| M-08 | `core.cancellation` | CancellationManager, CancelToken, причины, иерархия | Поглощает `Engine.gen`, `_tts_seq`, `_incoming_floor`; токен обязан проверяться в ожидании gate | OK |
| M-09 | `core.lifecycle` | ModelLifecycle: load/warm/switch/unload, attempt generation | Нет шага cancel-before-switch; gate удерживается на загрузке | **PROBLEM (P0-03)** |
| M-10 | `core.transport` | Additive IPC: ack, cancel, flush, stream_start/end/metrics | Семантика ack/played_ms не определена; flush не описан | **PROBLEM (P0-02)** |
| M-11 | `backends.*` | Адаптеры движков (Zonos, Qwen, XTTS research-only, MOSS excluded) | Использует M-02; не содержит модели-специфичной логики вне адаптера | OK |
| M-20 | Text frontend | Нормализация, пунктуация, паузы, clause planner | `_split_tts_chunks` переиспользуется; RU grammar в Zonos отсутствует (Stage 1 §K) — не выдавать за полноценную нормализацию | OK |
| M-21 | Tokenizer | Собственный BPE на собственных текстах; language tag | Никогда не использовать XTTS `vocab.json` (CPML) | OK |
| M-22 | Token LM | Один AR-этап, low-rate audio tokens, KV cache | «21,53 Гц» — выбор, не универсалия; token rate подлежит ablation | OK (P1-04) |
| M-23 | Prefix/conditioning encoder | Reference mel → фиксированный prefix | Producer для M-03 | OK |
| M-24 | Speaker encoder | Reference waveform → timbre embedding | Лицензия и хеш checkpoint'а обязательны (VC-03) | OK |
| M-25 | Streaming vocoder | Stateful neural vocoder, incremental iSTFT, один decode на кадр | Не переозвучивать префикс (антипаттерн O(n²)) | OK |
| M-26 | Chunk assembler | Сборка кадров/кодбуков, boundary policy | Работает только с frame/hop-границами (SR-05) | OK |
| M-27 | Provenance registry | Записи модели/датасета/голоса: лицензия, источник, хеш, согласие | Дублирует канонические `LEGAL/`-записи (D-15) | REMARK (P1-06) |
| M-28 | Training pipeline | Данные, обучение, оценка Stage 4 | `NOT STARTED`; не смешивать с inference-модулями | OK |

**Итог:** 28 проверено; **2 PROBLEM** (M-09, M-10); **6 REMARK**
(M-02, M-03, M-04, M-06, M-07, M-27); 20 OK.

---

## (6) P-01..P-28 evidence table

Легенда: *Pub* — подтверждено публичным источником; *Loc* — подтверждено
локально; *Hyp* — для собственной модели это гипотеза, а не свойство.

| ID | Принцип (кратко) | Техническая валидность | Источник | Pub | Loc | Hyp | Дальнейшая проверка |
|---|---|---|---|---|---|---|---|
| P-01 | Один AR-этап по low-rate токенам (21,53 Гц class) | Валидно как семейство; конкретный rate XTTS-специфичен | XTTS paper/config | Да | Частично (Zonos ~15 Гц, Qwen 12 Гц) | Да (token rate) | Ablation 12,5/15/21,5/25 Гц: качество × RTF |
| P-02 | Hidden latent LM сразу в vocoder, без кодека | Валидно, но это XTTS-инференс-трюк; требует vocoder, обученного на latent LM | XTTS paper | Да | Нет | Да | Ablation discrete vs latent; качество/RTF |
| P-03 | Нерекуррентный HiFi-GAN-class vocoder с per-stage conditioning | Валидно как один из вариантов | Paper; MIT HiFi-GAN | Да | Частично | Да (семейство vocoder) | RTF + blind listening |
| P-04 | Двойное кондиционирование: prefix для LM + timbre для vocoder | Валидно | Paper; локальный код | Да | Нет | Да | Ablation VC-02 |
| P-05 | Фиксированный малый prefix (Perceiver) для независимости prefill от длины reference | Валидно; длина prefix — тюнинг | Paper; MIT Perceiver | Да | Нет | Да | Длина prefix vs speaker similarity |
| P-06 | Считать conditioning один раз на reference и кэшировать | Валидно | XTTS audit §3.2 (1,37 → 0,03 с) | Да | Исторически | Нет | Новый кэш: hit/miss + latency |
| P-07 | Компактный LM, короткий prefix (32 латента class), лимит текста | Числа XTTS-специфичны | Public config | Да | Нет | Да | Бюджет параметров Stage 4 |
| P-08 | KV cache + cached prefix | Валидно и универсально | GPT inference | Да | Да (Zonos cache) | Нет | Профиль prefill |
| P-09 | Token-level streaming переиспользует hidden state сэмплинга | Валидно | Public streaming design | Да | Нет | Да | Проверить отсутствие второго forward |
| P-10 | Chunked vocoding с overlap-crossfade | Валидно, но O(n²) при переозвучивании префикса — антипаттерн | Product config 2048 сэмплов ≈ 85 мс | Да | Да | Да (политика стыков) | Stateful vs overlap: качество/CPU |
| P-11 | Членение текста на клаузы | Валидно | Product | Да | Да | Нет | Длинные фразы, пунктуация |
| P-12 | Sampling, language tag, кросс-языковое клонирование через mel/waveform conditioning | Валидно | Paper + product | Да | Частично | Да (tag vs embedding) | RU↔ES ablation |
| P-13 | Stateful decode, каждый кадр один раз | Валидно | Stage 1 §D, §E | Да | Да | Нет | Повторить на большем N |
| P-14 | Growing chunk schedule (1-2-4-8-15 class) | Валидно | Stage 1 §D.1 | Да | Да | Да (параметры policy) | Подбор ramp под underrun/latency |
| P-15 | LM доминирует в первом чанке, не codec | Валидно локально, зависит от железа | Stage 1 §H.4 | Нет (локальное) | Да | Да (для своей модели) | Профиль на своей архитектуре |
| P-16 | Early partial decode — «регулятор», не бесплатный выигрыш | Валидно | Stage 1 §E (90 vs 300 мс; 17–32 vs 40–54 дБ) | Нет (локальное) | Да | Да (перцептивно) | Blind listening + ASR round-trip |
| P-17 | Adaptive pre-roll лучше минимального и дешевле умеренного | Валидно как симуляция | Stage 1 §F (167 мс / 0 underrun) | Нет (локальное) | Да (симуляция) | Да (на реальном устройстве) | Повторить на CABLE-устройстве |
| P-18 | Разделять TTFA/first chunk/T6/T7/E2E | Валидно | Stage 1 §C, §J; Overnight §1 | Нет (правило проекта) | Да | Нет | Схема-линт метрик |
| P-19 | Parity-проверка перед доверием к streaming-порту | Валидно | Stage 1 §E (4 фразы) | Нет (локальное) | Да | Нет | Расширить N и языки |
| P-20 | Изоляция экспериментов (env flag, без production import) | Валидно | Stage 1 §I тест 13 | Нет (правило проекта) | Да | Нет | Повторять в CI |
| P-21 | Permissive streaming multilingual кандидаты существуют | Валидно по карточкам; локально не проверено | Overnight §5, §12 | Да (карточки) | Нет | Да (RU/ES качество) | Локальный бенчмарк Qwen/MOSS |
| P-22 | Слой весов, а не кода, — коммерческий риск | Это юридический анализ, не техническое свойство | Overnight §9.3; LEGAL dossier | Н/д | Нет | Нет | Решение владельца/юриста, не агента |
| P-23 | Вендорский first packet ≠ playback start | Валидно | Overnight §4, §8; CosyVoice 2,1–6,0 с против 150 мс | Да | Да | Нет | Повторять для каждого вендора |
| P-24 | Нет стандартного RU↔ES speech-translation бенчмарка | Валидно | Overnight §6.3; CoVoST 2 / MuST-C | Да | Нет | Нет | Составная оценка или свой parallel set |
| P-25 | Frozen conditioning для тембра + chunk policy по просодическим границам | Гипотеза | Overnight §7 | Нет | Нет | Да | Blind listening RU/ES |
| P-26 | Streaming-aware prosody — открытая задача | Гипотеза | Overnight §7.2 | Да (литература) | Нет | Да | План blind-тестов, не только SNR |
| P-27 | Speculative decoding ускоряет; acceptance rate надо мерить | Гипотеза | Overnight §3.3 | Да (статьи) | Нет | Да | Замер acceptance rate на 100M-active MoE |
| P-28 | Один реестр метрик с evidence labels; не повышать статус без прогона | Процессное правило | TEST_RESULTS rules | Н/д | Да | Нет | Соблюдать в TEST_RESULTS |

**Итог по принципам:** 28 проверено; из них **5** (P-01, P-02, P-05, P-07 и
связанный VC-05) требуют пометки «XTTS-specific choice», **4** (P-25…P-27 и
P-16) остаются гипотезами до прослушивания/замера, остальные подтверждены
публично или локально.

---

## (7) U-01..U-22 table

Категории (классификация этого ревью): **1** — латентность/производительность;
**2** — качество/восприятие; **3** — память/ресурсы; **4** — инженерия/интеграция;
**5** — право/лицензии; **6** — данные/стратегия. Стоимость: низкая (дни,
существующее железо), средняя (дни–недели прогонов на RTX 5080), высокая
(данные/обучение/внешние решения).

| ID | Неизвестное | Приоритет | Кат. | Блокирует? | Эксперимент для закрытия | Стоимость | Этап ROADMAP |
|---|---|---|---|---|---|---|---|
| U-01 | Достижимо ли XTTS-класс качество клонирования без сопоставимых данных/обучения (гипотеза: нет) | P1 | 6 | Нет для Stage 1–3; да для обещания Stage 4 | Литература + ресурсный расчёт; дешёвого эксперимента нет | Высокая | Stage 4 |
| U-02 | Достижим ли audible start ≤ 500 мс на реальном маршруте | **P0** | 1 | Да для приёмки Stage 5 | T7 loopback на MicBridge-маршруте с WASAPI-таймстампами, N ≥ 20 | Средняя | Stage 5/6 |
| U-03 | Реальный underrun rate сегодня | **P0** | 1 | Да для buffer/scheduler | Инструментировать существующие очереди и callback'и | Низкая | Stage 3, шаг 1 |
| U-04 | Верный ли pre-roll 150 мс на CABLE-устройстве владельца | P1 | 1 | Да для default buffer | Свип pre-roll на реальном устройстве | Низкая–средняя | Stage 3/5 |
| U-05 | Слышны ли crossfade на клаузных стыках | P1 | 2 | Да для seam policy | Blind AB прослушивание стыков | Низкая | Stage 5 |
| U-06 | Переживает ли conditioning artifact reload backend'а | P1 | 4 | Да для cache invalidation | Probe artifact до/после reload по каждому backend | Низкая | Stage 3 |
| U-07 | Можно ли приостановить generator в середине клаузы без потери состояния | P1 | 4 | Да для lookahead/preemption | Suspend/resume probe по каждому backend | Средняя | Stage 3 |
| U-08 | Приемлем ли early partial-frame decode на слух | P1 | 2 | Да для early-decode default | Blind AB первого чанка + ASR round-trip | Низкая–средняя | Stage 5 |
| U-09 | Потребляется ли `mel_stats` в runtime XTTS | P3 | 4 | Нет (к собственному движку не относится) | Чтение исходников; закрыть как историческое | Низкая | Stage 2 (закрыть) |
| U-10 | Покрывает ли CPML `vocab.json`/`config.json` и выходы модели | P2 | 5 | Да только для коммерческого выпуска | Юридическое ревью; решение владельца/юриста | Внешняя | Stage 7 |
| U-11 | Кто правообладатель XTTS | P2 | 5 | Да для любого разрешения | Поиск правопреемника; решение владельца | Внешняя | Stage 7 |
| U-12 | Точные обязательства MPL-2.0 при распространении | P1 | 5 | Да для деталей дистрибуции | Юридическое ревью | Внешняя | Stage 7 |
| U-13 | RU/ES качество Qwen3-TTS и MOSS 1.7B локально | P1 | 2 | Да для выбора движка | Локальный бенчмарк RU/ES (нужны веса — вне этого юнита) | Высокая | Stage 5 |
| U-14 | Человеческое качество любого streamed output | **P0** | 2 | Да для любого quality claim | Blind listening protocol RU/ES | Средняя | Stage 5 |
| U-15 | Ухудшают ли bf16/fp16 качество | P1 | 2 | Да для precision policy | A/B: метрики + прослушивание | Средняя | Stage 5 |
| U-16 | Латентность CPU-only пути | P2 | 1 | Нет для основной машины | CPU benchmark | Средняя | Stage 5 |
| U-17 | Годится ли RU↔ES MT на partial hypotheses | P1 | 1 | Да для streaming-каскада | Замер качества MT на частичных гипотезах | Средняя | Stage 5 |
| U-18 | Дрейф голоса/памяти на длинных сессиях | P1 | 3 | Да для 30/60-мин заявления | 30/60-мин soak с RSS/VRAM drift | Средняя | Stage 5/6 |
| U-19 | Перцептивно ли идентичен stateful vocoder целому декоду | P1 | 2 | Да для quality claim | Blind listening stream vs whole + численный допуск | Низкая–средняя | Stage 5 |
| U-20 | Ресурсная стоимость обучения собственной модели | P1 | 6 | Да для обещания Stage 4 | Ресурсный расчёт (desk work), не обучение | Низкая–средняя | Stage 4 |
| U-21 | Оправдан ли speculative decoding на маленькой MoE | P2 | 1 | Нет (оптимизация) | Замер acceptance rate | Средняя | Stage 5 |
| U-22 | Коммерчески жизнеспособна ли «своя технология» без своих данных | P1 | 6 | Да для стратегии | Технического эксперимента нет: решение владельца + права на данные | Высокая | Stage 7/4 |

**Итог:** 22 неизвестных; **3 P0** (U-02, U-03, U-14), 14 P1, 4 P2, 1 P3.
Реализацию (Stage 1/3) блокируют U-03, U-04, U-06, U-07; приёмку
латентности/качества — U-02, U-05, U-08, U-14, U-19; коммерческий выпуск —
U-10…U-12, U-22.

---

## (8) IPC/data-flow check

### 8.1 Инвентарь сообщений

| Сообщение | Направление | Владелец | Проверка |
|---|---|---|---|
| `stream_start` | engine → app | M-10 | Есть request_id/op_id/seq/backend/sample_rate/cond_hit/cond_ms; достаточно для корреляции с существующим `chunk` |
| `chunk` | engine → app | M-10 | Additive: request_id, op_id, seq, pcm, offset_ms, seam. Старая форма сохраняется |
| `stream_end` | engine → app | M-10 | outcome, first_chunk_ms, synth_ms, audio_ms. Нет явного `cancelled`/`partial_failed` значения — outcome должен быть enum |
| `stream_metrics` | engine → app | M-07/M-10 | Агрегат; privacy: без текста/аудио/embedding'ов |
| `ack` | app → engine | M-10 | `played_ms`, `buffered_ms` — см. P0-02 |
| `cancel` | app → engine | M-10 | request_id + reason; должен доходить до синтеза |
| `flush` | app → engine | M-10 | sink + reason; не описано, что происходит с played offsets, crossfade и метриками — **дополнить** |

Протокол v3 аддитивен: старые клиенты игнорируют неизвестные события/поля;
`PROTOCOL_VERSION` повышается только при удалении поля. Это соответствует
`ARCHITECTURE.md` §3.4 и `INTEGRATION_REVIEW.md` §4.

### 8.2 Проверки

| Проверка | Результат | Комментарий |
|---|---|---|
| Backward compatibility | **PASS (design)** | Аддитивные поля; существующие `chunk`/`done`/`incoming_chunk`/`incoming_done` сохраняются |
| Cancellation | **PARTIAL** | Cooperative token (SR-07) есть; но cancel доходит до синтеза только если `translate`/`speak` вынесены из IPC-цикла (P0-03). Токен в `_TtsGate.acquire()` не предусмотрен |
| Request end / ресурсы | **PARTIAL** | `stream_end` есть; не сказано, кто закрывает generator, освобождает gate и вызывает `gc`/`empty_cache`; `PARTIAL_FAILED` описан в SR-15, но не в transport |
| Per-phrase errors | **PASS (design)** | SR-15: ошибка фразы не убивает движок; `PARTIAL_FAILED` ≠ `FAILED`; `MODEL_MISSING` ≠ `ERROR` |
| Model-switch races | **FAIL (spec)** | Нет cancel-before-switch; gate на загрузке; stale load guard упомянут в §4.4 только состояниями, не правилом |
| No IPC blocking during synthesis | **PASS (design)** | §4.3: IPC-цикл только ставит в очередь; это и есть исправление 3,5–5,0 с блокировки stdin |
| `played_ms`/`buffered_ms` корректность | **FAIL (spec)** | Не определено происхождение; queued ≠ played должен быть явным инвариантом (P0-02) |

### 8.3 Дополнительные гонки, которые спека должна закрыть

1. **Chunk in flight после cancel.** Чанк, отправленный до обработки cancel,
   приходит после. Клиент обязан отбрасывать его по `(request_id, offset)` и
   не считать played. В спеке нет.
2. **Двойной terminal event.** cancel + stream_end (или error + done) могут
   дать два терминальных события; нужно «ровно одно» (есть в дизайне §12, нет
   в спеке).
3. **Flush во время ack.** ack со старым `played_ms` после flush не должен
   «воскрешать» отброшенный хвост; нужна монотонность по request.
4. **Смена модели во время ack.** ack от старого request после unload должен
   игнорироваться по attempt generation, а не падать.

---

## (9) Latency-model check

### 9.1 T0–T9: независимость и владельцы

| Mark | Определение | Независима? | Владелец | Замечание |
|---|---|---|---|---|
| T0 | Полный текст для TTS получен | Да (якорь) | Engine/App | Это **не** PTT и не ASR/MT — см. P1-01 |
| T1 | Подготовка текста завершена | Да | Frontend | Детерминированно, версия в метрике |
| T2 | Старт генерации (prefill done) | Да | LM | |
| T3 | Первый audio frame/latent | Да | LM | TTFA = T3−T2 |
| T4 | Первый фрагмент декодирован | Да | Vocoder | First Chunk Ready = T4−T2 |
| T5 | Фрагмент положен в playback queue | Да | Scheduler | Queue Delay = T5−T4 — только scheduler |
| T5b | **(отсутствует)** buffer ready / start threshold | — | Buffer | Без неё T6−T5 смешивает pre-roll и устройство (P1-02) |
| T6 | Device callback забрал сэмплы | Да | AudioPlayback | Не audible |
| T7 | Слышимый старт, подтверждённый loopback | Да | Маршрут + loopback | Единственный audible-старт; измерен частично |
| T8 | Генерация завершена | Да | LM | |
| T9 | Воспроизведение завершено | Да | Playback | В Stage 1 — только симуляция часов устройства |

### 9.2 Производные метрики

- `TTFA = T3−T2` — корректно, независимо.
- `First Chunk Ready = T4−T2` — корректно.
- `Queue Delay = T5−T4` — корректно, но не включает pre-roll.
- `T6` — корректно как «device accepted», не audible.
- `T7` — loopback-confirmed; в Stage 1 один прогон, маршрут 0,8–1,6 с.
- `E2E` — **не определён** в T0–T9; `Playback Start = T7−T0` — это TTS-only.
- `T9` — не измерен напрямую; публиковать только с пометкой «simulated device
  clock».

### 9.3 Цели

**P50 ≤ 500 мс, P90 ≤ 700 мс, ~1 с приемлемо** — это цели продукта (ROADMAP
Stage 5), а не достигнутые результаты. Спека правильно помечает дизайн-цели
как `ESTIMATED`, но в тексте есть риск прочтения «T6−T5 ≈ 21 мс + pre-roll» как
уже гарантированного. Доказано локально: TTFA ~300 мс и T6 536–672 мс.
Не доказано: audible start ≤ 500 мс (T7 ~1,56 с в одном прогоне; маршрут
доминирует), E2E ≤ 1 с (ASR/MT 291–777 мс + маршрут).

**Правило, которое нельзя нарушать:** TTFA, T6 и buffer-ready никогда не
репортятся как audible start. Спека его соблюдает в §5.1, но должна явно
назвать T0-якорь, чтобы `Playback Start` не был принят за E2E.

---

## (10) Quality and caching check

### 10.1 Требования и класс доказательства

| Требование | Что проверяет спека | Достаточно? | Нужный класс доказательства |
|---|---|---|---|
| Voice stability across chunks | VC-10: frozen conditioning, drift test | Частично | Speaker similarity (SECS/SIM) **+** blind listening; дрейф на длинной сессии |
| Clicks / seams | SR-05: SNR + click check | **Нет** | Объективный детектор кликов **+** blind A/B; SNR недостаточен |
| Intonation / prosody | P-25, P-26 (принципы) | **Нет** | Blind comparison (ABX/MOS) на RU/ES; SNR не измеряет интонацию |
| Early partial decode impact | P-16, U-08 | **Нет** | Blind A/B первого чанка **+** ASR round-trip |
| Cross-lingual RU↔ES cloning | VC-06: round-trip тесты | Частично | Speaker similarity **+** ASR round-trip **+** human listening носителей |
| Long phrases | SR-06 lookahead | **Нет** | Parity stream vs whole на длинной фразе + ASR round-trip + listening |
| Error accumulation | CR-03 state leak после cancel | **Нет** | Численный drift-тест по длине + parity |
| Cache correctness | CR-01/02/05/08 | Да | Объективные тесты (hit/miss, stale voice, bounded memory) |

### 10.2 Вывод

Кэширование описано лучше качества: CR-01…CR-09 проверяемы и ограничены.
Качество описано принципами, но не протоколом. SNR фигурирует в SR-05 как
приёмка, хотя VC-09 и Overnight §7.3 прямо говорят, что SNR не является
метрикой качества. Нужен отдельный quality protocol: objective metrics
(SNR только как техническая проверка стыка), ASR round-trip, speaker
similarity, human listening и blind comparison. В research-хранилище уже есть
`quality_pack/blinded/` (60 слепых WAV + `key.csv`) — его можно использовать
для blind-теста без скачивания моделей, но это отдельный будущий юнит.

---

## (11) RAM/VRAM

**Цель проекта: ≤ 6 ГБ VRAM для TTS-стека** (MR-03, `ESTIMATED` design budget),
чтобы на 16 ГБ осталось место ASR/MT и игре. Это цель, а не измеренная гарантия.

| Параметр | Значение | Статус | Комментарий |
|---|---|---|---|
| Zonos в Stage 1 | `gpu_mem_used` ~5,4 ГБ | `MEASURED` (с оговоркой: вся занятая GPU-память, не только веса) | Почти весь 6 ГБ бюджет; conditioning 512 МБ + активации не помещаются с ASR |
| Zonos benchmark 24.11 | 3064 МБ reserved peak | `MEASURED` (другой контекст) | Несравнимо со Stage 1: разные reference/режимы |
| XTTS-v2 | 2246 reserved / 1832 allocated / 2022 peak МБ | `MEASURED` (историческое) | Самый скромный |
| Qwen 0.6/1.7 | 2650 / 4426 МБ reserved | `MEASURED` | |
| MOSS | ~11 ГБ | `MEASURED`/excluded | Не помещается |
| ASR (faster-whisper large-v3-turbo) | ~1019 МБ | `MEASURED` | Живёт в том же движке |
| Одна TTS-модель в памяти | MR-01 | Инвариант | Правильно |
| Освобождение GPU | MR-04: unload → `gc` → `empty_cache`; числа до/после | Требование | Порядок и проверка `nvidia-smi` не зафиксированы |
| Conditioning cost | 1,37 с первый расчёт → 0,03 с из кэша (XTTS) | `MEASURED` (историческое) | Для Zonos не измерено |
| Cache limits | 4 entries / 512 МБ; phrase 120 с; buffer 30 с/sink ≈ 5,6 МБ | `ESTIMATED`/design | 512 МБ может превысить остаток 6 ГБ бюджета |
| Cancellation | Токен; освобождение VRAM не описано | `UNVERIFIED` | Нужно: close generator → drop state → `empty_cache` |
| Model switch | load 7,6–10,4 с + warmup 2,6–12,6 с | `MEASURED` (историческое) | Без отмены очередь ждёт; см. P0-03 |
| 30-мин сессия | Zonos upstream soak: TTFA P50 322 / P90 538 мс; RAM 9228 МБ; VRAM 4170 allocated / 4388 reserved | `MEASURED` | Единственный длинный прогон для Zonos |
| 60-мин сессия | нет | `NOT VERIFIED` | MR-10 требует; ни разу не выполнялся |
| RAM-бюджет движка | **не задан** | — | P1-05: без него soak не имеет pass/fail |

**Разделение measured/estimated:** измерены только отдельные backend-пики и
один 30-мин Zonos soak; всё остальное (6 ГБ-конверт, сочетание TTS+ASR+игра,
60-мин дрейф, VRAM при отмене) — оценка или неизвестно.

---

## (12) Clean-room/licence boundaries LC-01..LC-10

| ID | Ограничение | Вердикт ревью | Комментарий |
|---|---|---|---|
| LC-01 | Код Coqui — MPL-2.0 с обязательствами: файловый copyleft, исходники изменённых файлов, notices; не копировать MPL-код в non-MPL файл | **Согласовано** | Соответствует `LICENSE_DECISIONS.md` и аудиту прав. Отдельный engine-компонент — существующий паттерн продукта |
| LC-02 | CPML-веса никогда коммерчески: `model.pth`, `dvae.pth`, `vocab.json`, `config.json`, `mel_stats.pth`, `speakers_xtts.pth`, fine-tune/derivatives | **Согласовано** | Консервативное чтение покрытия config/vocab отмечено как `UNVERIFIED`, но применяется как запрет — правильно |
| LC-03 | Никакой дистилляции/fine-tuning без письменного разрешения; правообладатель `UNVERIFIED` | **Согласовано** | Совпадает с `AGENTS.md` §4. Агент не связывается с правообладателями |
| LC-04 | Provenance каждого dataset/checkpoint/voice: лицензия, URL, хеш, дата, согласие; неизвестная лицензия = нельзя | **Согласовано** | Распространить явно и на tokenizer corpus (M-21) |
| LC-05 | Clean-room protocol: публичные факты и независимые замеры, без копирования выражения; provenance на компонент; independence evidenced, not asserted | **Согласовано** | **Архитектурная близость ≠ юридическая чистота.** Спека это не заявляет, и ревью это не заявляет: вопрос решает владелец с юристом |
| LC-06 | Права на голосовой reference отдельно от лицензии модели; существующие 18 WAV/132 MP3/`tts_ref`/fixture `UNVERIFIED`/`BLOCKED` | **Согласовано** | Совпадает с `ROADMAP.md` Stage 7 и `DECISIONS.md` D-02 |
| LC-07 | Сторонние компоненты: только permissive (Apache/MIT/BSD) с notices; MPL изолированно; GPL запрещён | **Согласовано** | Qt GPL-only модули и `piper` запрещены |
| LC-08 | Не юридическая консультация; решает владелец и квалифицированный юрист; агент не отправляет письма и не берёт обязательства | **Согласовано** | Это ревью не принимает юридических решений |
| LC-09 | Веса не включаются в поставку; пользователь скачивает с официального HF; «decision D-07» | **С оговоркой** | D-07 неоднозначен: `DECISIONS.md` D-07 — prefix streaming, `LEGAL/LICENSE_DECISIONS.md` D-07 — веса не включаются. Исправить ссылку (P2-04) |
| LC-10 | Никакого использования товарных знаков Coqui/XTTS в брендинге | **Согласовано** | |

**Граница целиком:** LC-01…LC-10 состоятельны как проектные ограничения, но
они не являются юридической чистотой. Спека корректно не объявляет clean-room
доказанным и оставляет решение владельцу. Никаких действий с правообладателями
в этом ревью не выполнялось и не планируется.

---

## Stage 1 Integration readiness plan

**Это план, а не разрешение на реализацию.** Он следует порядку из
`INTEGRATION_REVIEW.md` §6 и `ROADMAP.md` §14. Каждый шаг должен оставлять
продукт рабочим и обратимым.

### Шаг 1. Инструментировать очереди и колбэки

| Поле | Содержание |
|---|---|
| Техническая цель | Наблюдаемость до изменений: `gate_wait_ms`, глубина очередей, интервалы прихода чанков, callback-gap, `request_id` на существующих путях |
| Затронутые компоненты | `tools/live_translate.py` (`_TtsGate`, guards), `app/qtapp/live_engine.py` (`_play_queue`, `_incoming_q`), `app/mic_bridge.py` (callback, `played_frames`), diagnostics |
| Зависимости | Нет |
| Тесты | Юнит-тесты счётчиков; golden-тест одинакового PCM до/после; отсутствие изменения event stream |
| Критерии приёмки | Нулевое изменение звука/control flow; счётчики видны в `diagnostics.log`; распределение gate wait снято на N ≥ 20 фразах |
| Rollback-риски | Нет: только счётчики, удаляются без следа |

### Шаг 2. Учёт underrun

| Поле | Содержание |
|---|---|
| Техническая цель | Считать голодающие кадры/`missing_ms` по каждому sink; отличать stutter от silence |
| Затронутые компоненты | `MicBridge._mix_out`, `LiveEngine._play_callback`, incoming playback, metrics |
| Зависимости | Шаг 1 |
| Тесты | Инъецированное голодание (fake device тянет быстрее); точность счётчика; ограниченное время callback |
| Критерии приёмки | `underrun frames` и `ms` точные; callback не превышает блок; при наличии аудио поведение не меняется |
| Rollback-риски | Нет: счётчики |

### Шаг 3. Per-request played offsets

| Поле | Содержание |
|---|---|
| Техническая цель | Каждый чанк помечен `(request_id, sample_offset)`; `played_ms` — из сэмплов, забранных устройством; drop-учёт |
| Затронутые компоненты | Схема `chunk` (аддитивно), buffer/очереди, metrics, будущий ack-отправитель GUI |
| Зависимости | Шаги 1–2 |
| Тесты | Монотонность offset; отсутствие двойного счёта; учёт drop; cancel не откатывает played |
| Критерии приёмки | `played_ms == frames consumed callback'ом`; `buffered_ms = pushed − played`; никогда не растёт при enqueue |
| Rollback-риски | Новые поля игнорируются старыми клиентами; старый путь не меняется |

### Шаг 4. Scheduler (вынести синтез из IPC-цикла)

| Поле | Содержание |
|---|---|
| Техническая цель | IPC-цикл только ставит в очередь; worker выполняет синтез; cancel/ack читаются во время синтеза; приоритеты P0/P1/P2 по sink |
| Затронутые компоненты | IPC-цикл `live_translate.py`, `Engine.speak/incoming`, `_TtsGate`, новый scheduler-модуль |
| Зависимости | Шаги 1–3; минимальный cancel-seam |
| Тесты | Отзывчивость stdin во время 5-с синтеза; порядок; приоритет; два sink; deadlock/timeout; существующий набор |
| Критерии приёмки | Следующая команда читается < 50 мс при работающем синтезе; нет priority inversion; все существующие тесты зелёные |
| Rollback-риски | Feature flag на inline-путь; старый код сохраняется до приёмки |

### Шаг 5. Adaptive buffer

| Поле | Содержание |
|---|---|
| Техническая цель | Start threshold + low watermark + лимит 30 с; ноль underrun на измеренных приходах |
| Затронутые компоненты | `AudioChunkBuffer` (app host), playback start/stop, duck release |
| Зависимости | Шаги 2–3 |
| Тесты | Replay измеренных таймлайнов Stage 1; minimal/moderate/adaptive; реальное устройство; длинный разрыв; overflow |
| Критерии приёмки | 0 underrun на измеренных трассах; старт в классе adaptive (~167 мс pre-roll); callback не блокируется; счётчики |
| Rollback-риски | Вернуться к фиксированному pre-roll настройкой |

### Шаг 6. Единый playback owner на sink

| Поле | Содержание |
|---|---|
| Техническая цель | Ровно один `AudioPlayback` на sink; прямой путь `LiveEngine._play_queue` и TTS-очереди `MicBridge` поглощены; CABLE-микс и duck остаются в `MicBridge` |
| Затронутые компоненты | `mic_bridge.py`, `live_engine.py`, `incoming_tts.py`, playback |
| Зависимости | Шаг 5 |
| Тесты | Parity bridge on/off; оба sink одновременно; device reopen; duck на последнем played сэмпле; отсутствие дубля |
| Критерии приёмки | Один callback на sink; маршрутизация идентична; нет двойного воспроизведения; общие underrun-счётчики |
| Rollback-риски | Старый путь за флагом на один релиз |

### Шаг 7. Prefix decoder за существующим backend-интерфейсом

| Поле | Содержание |
|---|---|
| Техническая цель | Zonos prefix streaming как реализация `TTSBackend` с capability `INCREMENTAL`; эксперимент остаётся изолированным |
| Затронутые компоненты | `tools/tts_backends.py`, `experiments/zonos_prefix_streaming`, backend registry, scheduler capability |
| Зависимости | Шаги 4–6; прототип Stage 1 |
| Тесты | Parity строк с `generate()` на большем N; 14 тестов эксперимента; порядок чанков; cancel; flag-off fallback; отсутствие production import эксперимента |
| Критерии приёмки | Первый чанк до конца клаузы; TTFA измерен; тест 13 (no production impact) PASS; полный набор зелёный |
| Rollback-риски | Флаг off → существующий clause-backend |

### Шаг 8. Сохранить clause fallback

| Поле | Содержание |
|---|---|
| Техническая цель | Non-streaming/unsupported всегда работают через клаузы и честно помечены `CLAUSE` |
| Затронутые компоненты | Scheduler, backend capabilities, text planner |
| Зависимости | Шаг 7 |
| Тесты | Fake CLAUSE/ONESHOT backend; принудительная ошибка prefix; неподдерживаемый язык; пустой текст |
| Критерии приёмки | Поведение идентично текущему; ошибка локализована; движок жив |
| Rollback-риски | Н/д — fallback и есть rollback |

### Шаг 9. Обработка отмен и ошибок

| Поле | Содержание |
|---|---|
| Техническая цель | `CancelToken` проверяется в ожидании gate, на каждом чанке и на границе буфера; ровно одно терминальное событие; `PARTIAL_FAILED`; played-сэмплы сохраняются; fade 25 мс |
| Затронутые компоненты | CancellationManager, gate, generator backend'а, buffer, playback, metrics, GUI |
| Зависимости | Шаги 4–6 |
| Тесты | Отмена queued/synthesizing/playing; supersede; model switch; stop; исключение в середине потока; нет зависшего UI; нет deadlock |
| Критерии приёмки | Ограниченная задержка отмены; played-аудио не регенерируется; одно терминальное событие; причина в метриках; движок жив |
| Rollback-риски | Целочисленные generation остаются внутри токенов |

### Шаг 10. Регрессионные тесты

| Поле | Содержание |
|---|---|
| Техническая цель | Доказать отсутствие регрессии и записать доказательства |
| Затронутые компоненты | `01-ПРОЕКТ/tests`, тесты эксперимента, документация |
| Зависимости | Шаги 1–9 |
| Тесты | `python -m unittest discover -s tests -q`; `compileall`; 14 тестов эксперимента; QML offscreen; ручное прослушивание RU/ES |
| Критерии приёмки | Полный набор (baseline в TEST_RESULTS + новые тесты) зелёный; нет новых skip; прослушивание записано; TEST_RESULTS обновлён реальными замерами |
| Rollback-риски | Отключить feature flag и откатить фазу миграции |

**Готовность Stage 1 Integration:** можно начинать **только шаг 1**
(инструментирование). К production-интеграции путь не готов: полный набор
тестов после Stage 1 не перезапускался, решение по early-decode и
прослушиванию не принято, T7 на реальном маршруте не подтверждён.

---

## Stage 4 preparation

**Расчёт не выполняется.** Ниже — какие параметры известны и каких не хватает,
чтобы позже сделать ресурсный расчёт. Обещаний по обучению XTTS-подобной модели
на RTX 5080 нет.

| Область | Известно | Не хватает |
|---|---|---|
| Объём обучающих данных | XTTS: 27 281,6 ч, 16 языков, ~2,5 млн шагов (published, не локально). Своих данных нет | Целевых часов, источников данных, прав/согласий, доли очистки, train/val split |
| Часы RU/ES | XTTS paper: Russian 147,1 ч, English 14 513,1 ч. Продуктовые языки — RU/ES | Своих RU/ES часов, разнообразия голосов, прав на записи |
| Требования к GPU | Локально RTX 5080 16 ГБ, 16 ядер, ~32 ГБ RAM. XTTS GPT 443M + HiFi-GAN 26M параметров (public) | Бюджета параметров собственной модели, precision, batch size, длины последовательности, optimizer states |
| GPU-hours | Известно только «XTTS ~2,5 млн шагов»; время шага на 5080 не измерено | Замера step time, числа шагов, scaling law |
| Оценка стоимости аренды | Ничего не исследовано | Прайс-листа аренды GPU, длительности, storage/egress |
| Частичное обучение на RTX 5080 16 ГБ | 16 ГБ VRAM; 8B-модель в bf16 не помещается (ESTIMATED) | Помещается ли обучаемый LM+vocoder с checkpointing/offload, throughput, сроки. Варианты: (a) только vocoder; (b) маленький LM; (c) fine-tune permissive-базы (проверить лицензию); (d) аренда GPU |
| RAM/диск | 32 ГБ RAM; research-хранилище 82,1 GiB; проект 21,9 GiB; свободно на C: 109,9 GiB (Stage 0) | Размера датасета, checkpoint'ов, optimizer states, диска на прогон |
| Staged training options | Возможны: vocoder-only, LM-only, full model, continue-training permissive-базы. Решение не принято | Критериев качества для каждого этапа; лицензионной проверки базы; оценки стоимости каждого варианта |

---

## Final recommendation

**APPROVE WITH CONDITIONS.**

Спека принимается как Stage 2 design input при условиях:

1. Исправить **P0-01** (absorption contract / single control plane),
   **P0-02** (`played_ms` provenance), **P0-03** (cancel-before-switch и
   отменяемый gate) или зафиксировать их как утверждённое дополнение к спеке.
2. Владелец принимает спеку (`ROADMAP Stage 2 REVIEW → решение`); до этого
   статус Stage 2 остаётся `REVIEW`.
3. Stage 1 остаётся `IN PROGRESS`: прототип существует, интеграция не доказана.
   Stage 3 остаётся design only. Stage 4 остаётся `NOT STARTED`.
4. Никакой реализации по спеке не начинать до принятия владельцем.

**Следующий шаг по единственному ROADMAP:** Stage 1 integration, шаг 1 —
инструментировать существующие очереди и колбэки (underrun counters,
per-request played offsets) без изменения поведения; параллельно владелец
проверяет спеку. Это не разрешение на интеграцию в прод.

---

### Что обновлено после ревью

- `ROADMAP.md` — Stage 2: ссылка на это ревью и его условия; статус остаётся
  `REVIEW`. Stage 1 не `DONE`, Stage 3 не реализован, Stage 4 `NOT STARTED`.
- `PROJECT_STATUS.md` — ревью подготовлено, тестов нет.
- `RESEARCH_INDEX.md` — строка ревью.
- `CHANGELOG.md` — запись о документационных изменениях.
- `TEST_RESULTS.md` — **не изменялся**: новых тестов/замеров нет.
- `DECISIONS.md` — **не изменялся**: новое решение владельца этим ревью не
  требуется; принятие спеки отслеживается статусом Stage 2 в ROADMAP.
