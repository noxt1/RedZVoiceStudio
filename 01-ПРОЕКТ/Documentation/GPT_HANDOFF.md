# GPT_HANDOFF — Auraloom

Документ передачи контекста GPT (или любому новому агенту) **без доступа к
прошлым чатам**. Всё, что здесь утверждается, имеет источник в репозитории,
коммите, тесте, отчёте или артефакте. Непроверенное помечено `UNVERIFIED`.

| Поле | Значение |
|---|---|
| Дата | **2026-12-11** |
| Ветка этого документа | `docs/auraloom-gpt-handoff-2026-12-11` |
| База ветки | `integration/stage5-full-pipeline-validation-2026-12-11` @ **`58b81936b7b923891015b1657578f863d42cb01f`** |
| `main` | **`9fc19e499c0b03758f12fd04cb092099884f1f98`** (2026-11-14) — не изменялся |
| Версия приложения в коде | `2026.12.10-rc5.13` (`01-ПРОЕКТ/app/branding.py`) |
| Точка входа документации | [README.md](README.md) |
| Правила репозитория | [AGENTS.md](../../AGENTS.md), [CONTRIBUTING_AI.md](CONTRIBUTING_AI.md) |

> **Отклонение от ТЗ (зафиксировано сознательно).** ТЗ просило ветку от
> `main`. Проверено: `main` = `9fc19e4` (2026-11-14) и **не содержит**
> `01-ПРОЕКТ/Documentation/` вообще (`git ls-tree -r --name-only main` — 190
> файлов, ни одного в `Documentation/`; нет ни README, ни материалов Stage 1–5).
> Поэтому ветка создана от последнего документированного состояния Stage 5
> (`integration/stage5-full-pipeline-validation-2026-12-11`, HEAD
> `58b81936…`, проверен `git rev-parse HEAD`). `main` не трогался. Если бы
> `main` содержал материал, ТЗ выполнялось бы буквально.

Статусы: `PASS` / `FAIL` / `BLOCKED` / `UNVERIFIED` / `NOT RUN`; для
архитектуры дополнительно `VERIFIED` (факт дерева), `LIKELY` (код прочитан,
не исполнялось), `PLANNED` (только дизайн). `PASS` никогда не выводится из
подмножества и не повышается ретраем.

---

## 1. Что такое проект

Auraloom — локальное Windows-приложение для игрока RP-сервера RedZ
(RedM/FiveM), Discord и игр: живой голосовой перевод с сохранением тембра
говорящего, звуковая панель готовых фраз и Voice Studio для клонирования
голоса (корневой [README.md](../../README.md),
[PRODUCT_SPECIFICATION.md](PRODUCT_SPECIFICATION.md)).

- **Исходящая речь**: микрофон → faster-whisper (ASR) → opus-mt (MT) → TTS →
  в игру/наушники.
- **Входящая речь**: WASAPI loopback собеседника → ASR → MT на русский → TTS в
  наушники, не мешая остальному звуку.
- **Звуковая панель**: 31 готовая фраза голосом пользователя.
- **Voice Studio**: запись reference, профили, дубли, сравнение, озвучка текста.
- **Менеджер моделей и диагностика** (ZIP-отчёт).

Основной тракт считается локально, но продукт **не полностью офлайн**: модели
скачиваются при первом запуске, каталог обновляется с Hugging Face, а
legacy-перевод своей фразы вызывает неофициальный Google-endpoint
(`app/translate.py:42-43`; корневой README строки 7–12).

**Две нумерации Stage.** «Stage 1–5» в [REPORTS/](REPORTS/) и
`experiments/` — интеграционная цепочка стримингового движка. «Stage 0–7» в
[ROADMAP.md](ROADMAP.md) — продуктовые этапы Auraloom. Одинаковые номера
означают разное; нельзя говорить «Stage 4» без уточнения, о какой цепочке речь.

---

## 2. Текущая архитектура

Источник: [ARCHITECTURE.md](ARCHITECTURE.md) (карта проверена по коду
2026-11-16/2026-12-02, статусная матрица 2026-12-08).

```
GUI: PySide6 6.12 + QML (app/qtapp)  ── AppState, LiveEngine, VoiceController
        │  JSON-lines через stdin/stdout (IPC v3)
        ▼
engine: python 3.12, tools/live_translate.py (5305 строк)
        faster-whisper (ASR) → opus-mt (MT) → tts_backends (Zonos3/Qwen/MOSS/XTTS)
        + synth_scheduler.py (M3 worker, 319 строк), _TtsGate, engine_lock
```

- **Два процесса.** GUI не импортирует `torch`; тяжёлый стек живёт в
  `%LOCALAPPDATA%\Auraloom\engine` (`ARCHITECTURE.md` §1).
- **IPC** — JSON-lines v3: команды и события перечислены в `ARCHITECTURE.md`
  §3; контракт аддитивный. IPC-цикл движка — план управления: `ping`, `ack`,
  `cancel`, `stop`, `shutdown`, `health`, `status` обрабатываются всегда
  (D-31; `live_translate.py:4986`).
- **Один TTS в памяти** (`_TtsGate`), `set_tts` выгружает/загружает/греет.
- **Воспроизведение** принадлежит GUI: `MicBridge` (исходящий + монитор) и
  `LiveEngine` (`_play_queue`, `_incoming_q`) с `SinkLedger` и ограниченными
  очередями (D-32). `played_ms` растёт только в `note_take` (реально
  скопированные в устройство сэмплы).
- **Модели**: `tools/model_registry.py` выбирает полный snapshot по
  `refs/main`; кэш по умолчанию `C:\Users\<user>\.cache\huggingface\hub`.
- **Ошибки**: `operation_error` отделён от `error`; `ERROR`-состояние
  восстанавливается повторным `start()`; диагностика пишет очищенный ZIP
  (`ARCHITECTURE.md` §3.4, §10).

**Что НЕ является продуктом:** `auraloom_stream/` — контрактный скелет
(не импортируется продакшеном; NA-05). `experiments/` Stage 1–5 и Stage 3.1
blind player — исследовательский код, не импортируется продуктом
(`experiments/stage5_full_pipeline_validation/README.md`).

---

## 3. Уже принятые решения

Полный журнал — [DECISIONS.md](DECISIONS.md). Ключевые для контекста:

| ID | Решение | Почему |
|---|---|---|
| D-25 | Early partial decode (k=1) выключен по умолчанию до quality gate и прослушивания | TTFA 90–96 мс, но SNR первого чанка 17–32 дБ; выигрыш не доказан на слух |
| D-26 | ACK-контракт воспроизведения заморожен: не блокировать, «цена», без epoch/seq в данных | Телеметрия не должна влиять на звук |
| D-31 | M3: синтез в постоянном рабочем потоке, IPC-план управления независим | D-30: inline-синтез блокировал ping/ack/cancel на всё время синтеза |
| D-32 | Очереди PCM ограничены длительностью/элементами/возрастом; политики разные (CAPTURED drop-oldest, TTS backpressure, CONTROL reject) | R-06: очередь росла линейно; молчаливая потеря речи недопустима |
| D-35 | MicBridge: явный жизненный цикл, полный откат при `start()` | Поток мог остаться без отката |
| D-36 | Stage 3.1 human gate: `INCONCLUSIVE` | 2/2 решённых пар, p=0,5, 1/120 шкал, один слушатель — недостаточно для PASS/FAIL |
| D-37 | Параллельные потоки: один worktree = один поток, без shared state | Конфликты агентов |
| D-38 | Wave 2: выравнивание контрактов (единый I-01, Fake по B, кэш, отмена) | Разные ветки описывали контракты по-разному |

Решения уровня процесса, которые действуют и сейчас:

- `main` защищён: вся работа в отдельных ветках, без merge/push без просьбы
  ([AGENTS.md](../../AGENTS.md) §2–§4; `CONTRIBUTING_AI.md` §2).
- T6 никогда не выдаётся за T7 (`STAGE_1…` §C; все Stage 3–5 отчёты).
- Никаких `PASS` по ретраю: падение набора фиксируется честно (R-03 policy,
  `WAVE1_OPEN_RISKS.md`).
- Один стратегический план — ROADMAP.md; другие документы не создают
  конкурирующий roadmap.
- `--onefile` запрещён (LGPLv3 Qt), GPLv3-only модули Qt не включаются.

---

## 4. Решения, которые не стоит пересматривать без новых доказательств

1. **T6 ≠ T7.** T6 — цифровое принятие данных устройством; T7 требует
   независимого физического измерения. Никакая сумма T6-метрик не доказывает
   слышимый старт (Stage 1 §C, Stage 4, Stage 5, NIGHT_PHYSICAL_AUDIO_AUDIT).
2. **ASR/MT-веса на месте.** Вывод Stage 4 «0-byte placeholders» был ложным
   срабатыванием: симлинки отображаются как 0, а `.no_exist`-маркеры были
   посчитаны как отсутствующие веса. Модели загружались 2026-12-11
   (`asr_mt_e2e.json:5-21`; NIGHT_ASR_MT_AUDIT §3). Не возвращаться к выводу
   «нужно перекачать», не проверив размер через `os.stat`/`realpath`.
3. **TTFA разных стадий несравнимы.** Stage 1/3: T3−T2; Stage 4:
  `stream()` entry → чанк у потребителя. «285 мс Stage 4» ≠ «300 мс Stage 1»
   (NIGHT_STREAMING_LATENCY_RESEARCH F1).
4. **Stage 4 `streaming`-режим = baseline по построению** (whole clause +
   0,5 с нарезка), это не доказательство преимущества (F11).
5. **Human gate `INCONCLUSIVE`** — не PASS и не FAIL; нельзя объявлять
   качество лучше или хуже без новых оценок владельца (D-36).
6. **Нельзя заявлять «< 500 мс»** без физического T7; сейчас единственный
   подтверждённый T6-сегмент TTS→устройство ~221–256 мс, а VAD-endpoint один
   уже 670 мс.
7. **Контрактные дефолты `auraloom_stream`** (150 мс pre-roll и т. п.) не
   являются настройками продукта: продакшен не импортирует пакет, pre-roll в
   `_ensure_playback` отсутствует (NA-05).

---

## 5. Что действительно реализовано

`IMPLEMENTED` в `ARCHITECTURE.md` §0 и подтверждено кодом/тестами:

- Два процесса GUI/engine, JSON-lines IPC v3 (`app/live_client.py:35`).
- ASR faster-whisper (исходящая речь + partial входящей), MT opus-mt
  (цепочки, кэш, глоссарий).
- **TTS-id за контрактом `TtsBackend`** (`ENGINE_IDS` = 4, `xtts` за release
  policy), один TTS в памяти + `_TtsGate`.
- Reference-клонирование и профили голоса (`PARTIAL` по качеству).
- Аудиомост, CABLE/наушники, WASAPI loopback, входящий TTS.
- Ограниченные PCM-очереди с ledger (D-32), underrun-метрики, ACK-телеметрия
  (без потребителя решений, NA-08).
- M3-планировщик синтеза **в коде** (`tools/synth_scheduler.py`), но не в
  упаковочном allowlist (NA-01) — то есть в исходном дереве реализован, в
  упакованной сборке может отсутствовать.
- Thread-lifecycle фиксы Stage 5: weakref сегментного воркера, один
  incoming-drain поток, join в `shutdown()` (`58b8193`, `R03_ROOT_CAUSE.md`).
- Установщик/обновление/откат компонентов, диагностический ZIP.

---

## 6. Что только прототип (не продукт)

- **Zonos prefix streaming** в продукте отсутствует: `Prefix-декодер Zonos в
  Auraloom` = `PLANNED` (`ARCHITECTURE.md` §0). Прототипы: Stage 1
  (`experiments/zonos_prefix_streaming/`), Stage 3 (`stage3/`), Stage 4
  (`experiments/stage4_runtime_validation/zonos3_stream_backend.py`), Stage 5
  harnesses.
- **`auraloom_stream`** — контракты и тесты, не боевой движок (`PLANNED`).
- **Adaptive buffer / conditioning cache / единый streaming owner** — `PLANNED`.
- **Pre-roll 250 мс** — измеренный результат Stage 5, но **не** продуктовый
  дефолт (`AUDIO_PREROLL_UNDERRUN.md` §«Status»; S5-C4).
- **Human listening gate** (Stage 3.1 и Stage 6) — пакеты и протоколы есть,
  оценок владельца нет (Stage 3.1: 1/120 шкал, INCONCLUSIVE).
- **Stage 5 validation harnesses** (`experiments/stage5_full_pipeline_validation/`)
  — исследовательский код.
- **ModelIntegrityError**, latency-предложения P1–P5, retention-политика
  backup'ов (NA-12) — предложения, не реализованы.

---

## 7. Что проверено на реальном железе

Машина: Windows, RTX 5080 16 ГБ, реальные WASAPI-устройства (CABLE, fifine,
Razer Nari), Station Max для акустического T7.

- **ASR/MT на реальных весах**: whisper-large-v3-turbo CUDA fp16 +
  opus-mt-ru-es CPU, 11 стимулов ×3, WER/CER 0, ASR+MT P50 360,7 мс
  (`ASR_MT_E2E.md`).
- **TTS Zonos на реальных весах**: 540 warm-прогонов Stage 4, 0 ошибок;
  prefix TTFA 285 мс P50 (`STAGE4_LATENCY_BENCHMARK.md`).
- **T6 на реальном устройстве**: 255,61 мс P50 на CABLE (Stage 4);
  T6−T5b 16,6–25,7 мс P50 (Stage 3.1).
- **VAD-endpoint** на реальном callback продукта: 670 мс P50 (Stage 5).
- **Pre-roll A/B** на CABLE: 250 мс → 0 underrun (Stage 5).
- **Память Zonos**: 5 циклов load/unload, пик ~6,3 ГБ VRAM (Stage 5).
- **Акустический T7**: только Stage 3.1 на маршруте Station Max → fifine
  (prefix 1448,6/1397,9/1479,2 мс P50). Это единственное подтверждённое
  физическое измерение T7 на этой машине.
- **R-03**: воспроизведён краш и две реальные утечки потоков; исправления
  проверены stress-тестом (120 раундов → 0 потоков) и 3 регрессионными тестами.
- **Полный набор**: 1 412 тестов OK (1 skip) — 2 из 5 прогонов; 3 падения
  `0xC0000005`.

Что **не** проверялось на железе: физический T7 на наушниках владельца и на
игровом маршруте, упакованная сборка после Stage 5, реальная смена профиля на
GPU в Stage 5, ручной GUI Setup, кросс-версионное обновление, человеческое
качество.

---

## 8. Что не проверено (`UNVERIFIED`)

- **T7 на наушниках владельца** и на маршруте игра → наушники: наушники
  акустически «немые» для всех микрофонов (R-07).
- **T0→T7 / endpoint→T7**: нет числа; T6 не подставляется.
- **Single-process E2E**: нет интерпретатора с ASR+MT+ZONOS; бюджет 1,2–1,6 с
  — DERIVED сумма стадий (`LATENCY_BUDGET.md`).
- **Цель 500 мс**: не достигнута и не может быть заявлена.
- **Человеческое качество** (Stage 6): не прослушано.
- **Упакованная сборка с M3**: отсутствие `synth_scheduler.py` в артефакте
  выведено из конфигурации, но не из собранного HEAD-артефакта
  (NIGHT_ARCHITECTURE_AUDIT §5).
- **Runtime-эффект NA-01…NA-04**: не исполнялся, только чтение кода.
- **Реальный underrun на продуктовом пути**: harness подаёт 44,1 кГц в 48 кГц
  sink без ресемплинга.
- **Долгий memory soak**: +288 МБ VRAM / +574 МБ RSS за 5 циклов — нужен
  больший прогон, чтобы отличить фрагментацию от утечки.
- **Точное число тестов Stage 5**: нестабильный набор из-за R-03.
- **Ручной GUI Setup и кросс-версионное обновление**.
- **Точная лицензия голосовых WAV** `es_MX-claude-high`: `UNVERIFIED`
  (`LEGAL/README.md`).

---

## 9. Критические дефекты, блокирующие следующий этап

| ID | Что | Почему блокирует | Источник |
|---|---|---|---|
| **R-03** | Нативный `0xC0000005` в Qt6Core.dll 6.12 при полном наборе (3/5 прогонов) | Нельзя отличить регресс от краша; нельзя заявить зелёный набор | `R03_ROOT_CAUSE.md`, `NIGHT_R03_ROOT_CAUSE_RESEARCH.md` |
| **NA-01** | `synth_scheduler.py` не попадает в упакованную сборку | M3 фактически отсутствует в продукте; возвращается inline-синтез (D-30) | `NIGHT_ARCHITECTURE_AUDIT` NA-01 |
| **NA-02** | `incoming_speak` → `busy` во время исходящего синтеза; GUI игнорирует | Входящая речь теряется, capture подавлен до 30 с | NA-02 |
| **NA-03** | Stop-отмена входящего TTS мертва (`_incoming_seq` не существует) | Входящие задания продолжают синтез после stop | NA-03 |
| **NA-04** | `_TtsGate.acquire` может не владеть gate, а `_TtsHold` всегда release | Латентная гонка доступа к TTS (проявится после NA-01/NA-03) | NA-04 |
| **T7** | Нет физического T7 | Нельзя измерить слышимую задержку и закрыть Stage 5 | `PHYSICAL_T7_VALIDATION.md` |
| **E2E** | Нет одно-процессного E2E | Нельзя подтвердить бюджет композицией | `LATENCY_BUDGET.md` |

Важно: NA-01 и NA-02 решаются **вместе** (исправление только NA-01 активирует
потерю входящей речи), а NA-03 без NA-04 «взводит» латентную гонку
(NIGHT_ARCHITECTURE_AUDIT §4).

Отдельно (не блокирует Stage 5.1, но блокирует коммерческий выпуск):
лицензии голосовых ресурсов, XTTS CPML, notices, лицензия собственного кода
([LEGAL/README.md](LEGAL/README.md)).

---

## 10. Какая работа следующая

Порядок, рекомендованный Stage 5 (`READINESS_DECISION.md`, `NEXT_STAGE_INSTRUCTION.md`)
и ночным аудитом:

1. R-03: minidump + WinDbg/cdb с Qt 6.12 PDB, ленивые таймеры, test hygiene,
   регрессионные тесты (отдельная ветка).
2. NA-01…NA-04 одним гейтом: allowlist + жёсткий fail импорта; обработка
   `busy` или маршрутизация `incoming_speak`; stop-отмена; `acquire() -> bool`.
3. Проверка реальной упакованной сборки (не исходного дерева).
4. Физический T7 по валидированному протоколу (NPA-1) или явное принятие T6
   как потолка владельцем.
5. Stage 6: человеческое blind-прослушивание по готовому протоколу
   (`STAGE6_HUMAN_LISTENING_PROTOCOL.md`) — только после стабилизации.

---

## Источники для проверки этого документа

- Git: `git rev-parse HEAD main`, `git log --oneline`, `git ls-tree -r main`.
- Stage 5: `01-ПРОЕКТ/experiments/stage5_full_pipeline_validation/`
  (`README`, `EXECUTIVE_SUMMARY`, `READINESS_DECISION`, `TEST_RESULTS`,
  `R03_ROOT_CAUSE`, `ASR_MT_E2E`, `PHYSICAL_T7_VALIDATION`,
  `VAD_LATENCY_ANALYSIS`, `AUDIO_PREROLL_UNDERRUN`, `LATENCY_BUDGET`,
  `MEMORY_STABILITY`, `results/`).
- Stage 4: `01-ПРОЕКТ/experiments/stage4_runtime_validation/*.md`.
- Stage 1–3.1: `01-ПРОЕКТ/Documentation/REPORTS/STAGE_*.md`.
- Ночная смена: `B:\Auraloom-Stage5-NightShift-2026-12-11\*.md`.
- Архитектура/правила: `01-ПРОЕКТ/Documentation/{README,ARCHITECTURE,PROJECT_STATUS,ROADMAP,DECISIONS,CHANGELOG,TEST_RESULTS}.md`,
  `AGENTS.md`, `CONTRIBUTING_AI.md`.

---

## NEXT RECOMMENDED TASK: Stage 5.1 - Runtime Stabilization & Physical Playback Gate

> Это **рекомендация**, а не выполненная работа. Stage 5.1 в этом задании не
> исполнялась. Ветка/коммиты для неё не создавались.

**Цель**: убрать блокеры runtime-стабильности и получить физический playback
gate, после которого Stage 6 (человеческое прослушивание) имеет смысл.

**Границы (scope)**:

1. **R-03 investigation/fix** — снять minidump на падающем срезе, разобрать с
   Qt PDB, подтвердить/опровергнуть гипотезу use-after-free `QTimerEvent`;
   лениво запускать `_duck_timer`/`_watchdog`; добавить `shutdown()` в tearDown
   тестов; регрессионные тесты из `NIGHT_R03_ROOT_CAUSE_RESEARCH.md` §7.
   Критерий: набор выдерживает N повторных прогонов подряд без
   `0xC0000005`; ни один тест не отключён.
2. **NA-01…NA-04** как один гейт: `synth_scheduler.py` в `APP_TOOL_FILES` +
   жёсткий fail импорта; обработка `busy` в GUI или маршрутизация
   `incoming_speak`; stop-отмена с seq и очисткой `_incoming_jobs`; всегда
   `Cancelled` + `acquire() -> bool` + release только при захвате. Регресс на
   каждый пункт.
3. **Реальная упакованная сборка**: собрать комплект, убедиться, что
   `synth_scheduler.py` есть в артефакте, движок стартует, M3-путь реально
   используется (не только исходное дерево).
4. **Физический T7**: валидированный маршрут (микрофонный positive control,
   null, known-delay, clock fit) на слышимом проводном выходе/муфте; T6 никогда
   не подставляется. Если маршрута нет — владелец явно принимает T6 как
   потолок (R-07), и это фиксируется, а не замалчивается.
5. **Регрессионные тесты**: полный набор (многократно, без retry-to-green),
   целенаправленные модули, stress потоков, начало/остановка движка.
6. **Контроль ресурсов**: 20+ циклов load/unload, per-phase `cudaMemoryInfo`,
   решение по pre-roll 250 мс против задержки, retention backup'ов (NA-12).
7. **Критерии допуска к Stage 6** (admission): R-03 исправлен или официально
   принят владельцем с записанным риском; M3-гейт закрыт; упакованная сборка
   проверена; физический T7 измерен или T6-потолок принят владельцем; бюджет
   задержки пересчитан и согласован; ни один отчёт не выдаёт цель за результат.

**Вне границ**: изменение алгоритмов ASR/MT/TTS, новые фичи UI, Stage 6
прослушивание, push/merge, любые изменения `main`, удаление исторических отчётов.
