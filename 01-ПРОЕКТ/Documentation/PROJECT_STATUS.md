# PROJECT_STATUS — Auraloom

Краткая сводка текущего состояния. Детали и доказательства — в `ROADMAP.md`,
`AI_HANDOFF.md` и `AUDIT/`.

- Дата сверки: **2026-12-10**
- Ветка шага 5: **`fix/stage3-incoming-playback-correctness`** @ **`5369f03`**
  (шаг 5 завершён, отчёт и код в ветке)
- Ревью Stage 3: **`docs/stage3-architecture-integration-review-2026-12-09`**
  от `5369f03` — только документация, отчёт
  `REPORTS/STAGE_3_ARCHITECTURE_INTEGRATION_REVIEW.md`
- M1 Stage 3: **`feat/stage3-m1-playback-ack-2026-12-09`** от `b22a67b` (локальный
  коммит ревью) — ACK-контракт, аддитивный ACK, R-04/R-05 (см. ниже)
- M1.1 Stage 3: **`fix/stage3-m1-streaming-readiness-2026-12-10`** от `715c92c`
  — R-06, M3, F-2, F-1, MicBridge; отчёт
  `REPORTS/STAGE_3_M1_1_STREAMING_READINESS.md`
- Research Stage 3 prefix: **`research/stage3-zonos-prefix-prototype-2026-12-10`**
  от `6ed3ec0` (M1.1) — изолированный прототип; отчёт
  `REPORTS/STAGE_3_ZONOS_PREFIX_PROTOTYPE_RESEARCH.md`
- `main` (`9fc19e4`) не изменялся; слияния в `main` не было.

## Статус разработки

- Приложение рабочее. Стабилизация и очистка завершены: **Stage 0 `DONE`**.
- 2026-12-10: **Stage 3, изолированный прототип Zonos prefix streaming** (ветка
  `research/stage3-zonos-prefix-prototype-2026-12-10` от `6ed3ec0` = M1.1;
  `main` не тронут, push/merge нет; production-код не менялся). Отчёт
  `REPORTS/STAGE_3_ZONOS_PREFIX_PROTOTYPE_RESEARCH.md` (16 разделов). Новый
  исследовательский контур `experiments/zonos_prefix_streaming/stage3/`:
  T0–T9 + T5b с уникальным `run_id`, отдельный consumer с независимой
  телеметрией, adaptive pre-roll, ограниченный буфер, отмена, A/B-бенчмарк,
  8 сценариев отмены, quality pack, 30-мин soak, акустический T7-зонд.
  A/B (30 прогонов на bucket на режим, одинаковые фразы/seed): TTFA P50/P90
  prefix **307/314, 306/314, 316/330** мс (short/medium/long) против baseline
  **986/1319, 1744/2369, 3465/3714** мс; first PCM 326–358 мс; T6−T5b
  17–46 мс; **0 underrun, 0 dropped, 0 ошибок** на 210 прогонах. Cold:
  TTFA 318 против 1634 мс (загрузка ~6,1 с у обоих). Отмена: **8/8 PASS**
  (ack 0,001–0,002 мс; in-flight остаток 9,4–24,1 мс; residual PCM учтён;
  ресурсы освобождены; следующий синтез работает). Качество: SNR
  46,7–53,3 дБ, 0 подозрительных стыков, ASR round-trip WER 0,0 на 12/12;
  человеческое прослушивание **UNVERIFIED**. T7 (слышимый старт)
  **UNVERIFIED** — акустический маршрут не зарегистрировал сигнал; T6 не
  выдаётся за T7. Soak 30 мин: 1806,6 с, 518 прогонов, 0 underrun, 0 dropped,
  VRAM drift 0,0 МБ, CUDA release 2290,3 МБ, 25/25 инъецированных ошибок
  восстановлены, RAM +106,5 МБ (attribution `UNVERIFIED`); отдельный 3-мин
  fault run дал явный `BufferOverflow` + recovery. Вердикт отчёта:
  **NEEDS WORK** (нужны прослушивание владельца, T7 и интеграционные фазы).
  Полный набор продукта на базе: `0xC0000005` воспроизводится 2/3 прогонов на
  `6ed3ec0` (pre-existing, не связано с прототипом, не исправлялось).
- 2026-12-10: **Stage 3, M1.1 - streaming readiness перед Zonos** (ветка
  `fix/stage3-m1-streaming-readiness-2026-12-10` от `715c92c`). **R-06**: входящая
  и fallback-очереди воспроизведения ограничены длительностью (60 с при частоте
  потока), элементами (4096) и возрастом (120 с); TTS-переполнение - явная
  ошибка с failed-записью, а не тихая потеря; аудио-колбэк не ждёт; на железе
  90 с входящего звука дали ровно 60 с в очереди и 300 явных отказов.
  **M3**: синтез вынесен в один постоянный рабочий поток, IPC отвечает во время
  синтеза (240 управляющих запросов за 5 с: ping P95 0,32 мс / P99 0,40 мс,
  cancel-receipt P95 1,58 мс), доступ к Engine сериализован, отмена
  освобождает ожидающих. **F-2**: реестр курсоров ACK согласован с ledger
  (256/1024), повторной регистрации нет. **F-1**: event/emit/receive-метки
  разделены. **MicBridge**: явный жизненный цикл и полный откат неудачного
  `start()`. Полный набор: **1186 OK, 1 skip** (база 1135); `compileall` exit 0.
  Hardware: cold 10/10, warm 100/100 (0 underrun), cycles 40/40, rates PASS,
  stop 4/4; 30-мин soak - в отчёте. Acoustic start остаётся `UNVERIFIED`.
  Отчёт `REPORTS/STAGE_3_M1_1_STREAMING_READINESS.md`; вердикт для Zonos -
  **READY FOR ZONOS PROTOTYPE** (только отдельный изолированный прототип).
- 2026-12-09: **Stage 3, шаг 1 — инструментация воспроизведения** (аддитивно,
  без изменения поведения): `app/playback_metrics.py`, счётчики в `MicBridge`
  и `LiveEngine`, 33 новых теста, отчёт
  `REPORTS/STAGE_3_STEP_1_INSTRUMENTATION.md`. Полный набор:
  **1006 OK, 1 skip**; `compileall` exit 0. Baseline до изменения: 973 OK,
  1 skip на `6cf31a6`. Реальный underrun на устройстве и T7 не измерены.
- 2026-12-09: **Stage 3, шаг 2 - runtime-валидация инструментации на реальном
  железе** (ветка `feat/stage3-runtime-validation` от `22983cd`): WASAPI-кадэнс
  четырёх sink'ов, played offsets с захватом через VB-CABLE, underrun под
  нагрузкой (CPU 87 %, GPU 98 %), T6/T7 через loopback, lifecycle, reopen и
  30-минутный soak (**0 underrun** на обоих sink'ах). Отчёт
  `REPORTS/STAGE_3_STEP_2_RUNTIME_VALIDATION.md`.
  Production-поведение не изменено (diff `app/` пуст). Полный набор: 1006 OK,
  1 skip; `compileall` exit 0. T7 измерен loopback-ом: P50 T7-T6 96 мс
  (кабель) / 28 мс (наушники), 10/10 прогонов; слышимый старт остаётся
  `UNVERIFIED`. Дефекты зафиксированы, не исправлены: incoming fallback
  открывается только на 24 кГц (D-RT-1), teardown-гонка при `stop()`
  (D-RT-2) и накопление записей после drop (D-RT-3).
- 2026-12-09: **Stage 3, шаг 3 - исправление дефектов воспроизведения**
  (ветка `fix/stage3-playback-defects` от `f526832`, код `5fb66b4`,
  `908f5ea`, `9ffdac2`): D-RT-1 - входящий выход договаривается о частоте с
  устройством (Nari: 48 кГц вместо жёстких 24 кГц), источник остаётся 24 кГц,
  ресемплинг с переносом фазы, ошибки открытия диагностируются, очередь не
  теряется; D-RT-2 - `stop()` сначала останавливает потоки, потом разбирает
  остаток (unattributed 0, баланс сходится); D-RT-3 - завершение записи при
  drop хвоста и ограниченное хранение терминальных записей (256 / 300 с) с
  сохранением агрегатов. Отчёт
  `REPORTS/STAGE_3_STEP_3_PLAYBACK_DEFECT_REMEDIATION.md`. Полный набор:
  **1042 OK, 1 skip**; `compileall` exit 0. Loopback входящего: 3/3 прогона,
  корреляция 0,949-0,951; реальный stop под нагрузкой: 5 циклов, 0
  unattributed; ledger: 257 записей / 0,14 МБ против 20001 / 9,66 МБ без
  ограничения.
- 2026-12-09: **Stage 3, шаг 5 - корректность входящего воспроизведения и
  устранение дедлока** (ветка `fix/stage3-incoming-playback-correctness` от
  проверенного HEAD шага 4 `909bf28`; код шага 3 `5c11893`, между ними
  production-код не менялся). **P0-1 доказан и исправлен**: инверсия порядка
  замков в `_open_incoming_stream` (держал `_incoming_lock` вокруг
  `stream.stop()`, а колбэк ждёт тот же замок) воспроизведена со стеками;
  теперь поток запускается только после публикации очереди/частоты под
  замком, stop/close - всегда вне замка. 13 unit-тестов (до 100 повторов) +
  200 циклов на реальном Nari WASAPI: 0 таймаутов; 20/20 повторных прогонов.
  **D-RT-4 исправлен**: `rescale()` пересчитывает `pushed` и `totals` в домене
  текущей частоты; G на железе **20/20 PASS**, gap 0, totals сходятся, 0
  unattributed, 0 mismatches; A-F без регрессии. Underrun: терминальный хвост
  отделён от реального недобора. T6/T7: cable/monitor/incoming **10/10**;
  incoming T7−T6 P50 52,29 мс, 0 underrun. 30-мин входящий soak: **PASS** -
  1801 с, 476 запросов, 32 132 колбэка (tap 0 late / 0 missed), 1 реальный
  underrun (2400 кадров), 413 хвостов, 0 partial, totals
  81 525 066 = 72 589 664 consumed + 0 dropped + 8 935 402 discarded +
  0 pending, 530 completed / 76 cancelled / 0 failed, записей max 113
  (active max 2), 0 unattributed, 0 mismatches, RSS 66,6 → 72,7 МБ без роста.
  Полный набор: **1078 OK, 1 skip**, `compileall` exit 0 (+36 тестов:
  13 locking, 14 ledger, 9 underrun; база 1042). Отчёт
  `REPORTS/STAGE_3_STEP_5_INCOMING_PLAYBACK_CORRECTNESS.md`.
- 2026-12-09: **Stage 3, шаг 4 - post-fix runtime-верификация после шага 3**
  (ветка `test/stage3-postfix-runtime-verification` от `5c11893`): новый
  30-минутный soak под нагрузкой (CPU 13,5-59,1 %, GPU 36-50 %) со смешанными
  короткими/длинными запросами, контролируемыми drop/cancel/completion:
  **0 underrun, 0 unattributed, 0 metadata mismatches, pending 0, баланс
  записей и агрегатов сходится, ledger ограничен** (max 80/159 записей на
  sink, 203 в конце). Monitor reopen - 10 сценариев: production-путь
  отбрасывает очередь до смены частоты и никогда не считает старые сэмплы по
  новой; при принудительной смене 48→44,1 кГц played_ms завышается на 8,84 %
  (`PARTIAL`). Seq reuse - 10 сценариев: контракт «одна запись, счётчики
  накопительные, история перезаписывается» задокументирован. T6/T7 на железе:
  cable 10/10 (P50 108,0 мс), monitor 10/10 (P50 24,1 мс), incoming 9/10
  (P50 55,7 мс; прогон 0 - дефект D-RT-4). Входящий ресемплинг A-F PASS
  (счётчики точные, loopback 0,963-0,996), G FAIL: **D-RT-4** - `rescale()`
  не обновляет `total_samples_pushed`/totals у первого входящего запроса за
  процесс (gap −6000). Второй дефект: риск блокировки порядка замков в
  `_open_incoming_stream` (держит `_incoming_lock` вокруг `stream.stop()`;
  механизм `UNVERIFIED`, наблюдались подвисания incres). Load/recovery 8/8,
  восстановление 0,02-0,042 с. Полный набор: **1042 OK, 1 skip**;
  `compileall` exit 0. Production-код не менялся. Отчёт
  `REPORTS/STAGE_3_STEP_4_POSTFIX_RUNTIME_VERIFICATION.md`.
- 2026-12-09: документационный юнит Stage 2 (спека голосового движка) —
  production-код не менялся. Полный набор тестов в этом юните **не
  запускался**; последний полный прогон: **973 теста OK, 1 skip** на `554832f`
  (59,1 с, 2026-12-08), Stage 1 experiment — **14/14**. Новых тестовых
  результатов нет, `TEST_RESULTS.md` не изменялся.
- 2026-12-09: архитектурное ревью спеки Stage 2 —
  `REPORTS/STAGE_2_ARCHITECTURE_REVIEW.md`, вердикт **APPROVE WITH CONDITIONS**
  (3 P0: absorption contract, `played_ms` provenance, cancel-before-switch).
- 2026-12-09: **Stage 3, M1 - ACK-контракт и runtime-проверка гонок**
  (ветка `feat/stage3-m1-playback-ack-2026-12-09` от `b22a67b`). ACK-контракт
  заморожен (D-26): три события `registered`/`buffered`/`consumed`, схема
  `request_id, epoch, sink_id, seq, kind, frames, sample_rate, timestamp`;
  только `consumed` может увеличивать `played_ms`; `epoch` - эпоха sink'а,
  `seq` - номер ACK. ACK доставляются аддитивно по существующему IPC с
  коалесингом и записью только при незанятом движке (D-27); старый движок
  ACK не получает (`boot.ack`). **R-04 доказан и исправлен** (D-28):
  `_open_monitor` держал `MicBridge._lock` вокруг `stream.stop()`, callback
  ждал тот же замок; воспроизведено fake-потоком со стеками, stop/close
  вынесены из замка. **R-05 доказан и исправлен** (D-29): `_ensure_playback`
  стартовал поток до публикации очереди/частоты - callback учитывал
  source-rate сэмплы по чужой частоте (`played_ms` 100 мс вместо 50 мс);
  теперь публикация до `start()`, запуск вне замка. **IPC-блокировка
  подтверждена** (D-30): inline-синтез задерживает ping/ack/команды до своего
  завершения (замерено), исправление - M3. Полный набор: **1135 OK, 1 skip**
  (база 1078); `compileall` exit 0. Реальное аудиоустройство не проверялось -
  `UNVERIFIED`. Отчёт `REPORTS/STAGE_3_M1_PLAYBACK_ACK_RUNTIME_VERIFICATION.md`.
- 2026-12-09: архитектурно-интеграционное ревью Stage 3 (после шагов 1–5) —
  `REPORTS/STAGE_3_ARCHITECTURE_INTEGRATION_REVIEW.md`, вердикт
  **APPROVE WITH CONDITIONS** (5 P0, 10 P1, 6 P2). Зафиксированы карта
  потоков/владельцев, absorption contract, provenance `played_ms`/`buffered_ms`,
  cancel-before-switch FSM, дизайн Scheduler/Adaptive Buffer/Playback Owner,
  аддитивный IPC и миграция M0–M6. Риски без объявления дефектами: порядок
  замков в `MicBridge._open_monitor`, start-before-publish в fallback
  `_ensure_playback`, неограниченная `_incoming_q` — каждый требует repro.
  Тесты не запускались (документация); Stage 3 остаётся `IN PROGRESS`.
- Живой тракт на реальном железе (микрофон, VB-CABLE, игра, PTT) **не проверен**;
  GUI Setup вручную `UNVERIFIED`; кросс-версионное обновление `UNVERIFIED`.
- Последний полностью проверенный коммит: **`9ffdac2`** (unit-тесты;
  реальное аудиоустройство проверялось отдельными runtime-прогонами Stage 3).

## Текущий этап ROADMAP

- Завершён: **Stage 0** (стабилизация/очистка).
- Следующий практический: **Stage 1** — интеграция потокового декодера Zonos
  (прототип подтверждён; в прод не интегрирован).
- Параллельно: Stage 2 (**спека `REVIEW`**: `REPORTS/AURALOOM_VOICE_ENGINE_TECHNICAL_SPEC.md`
  готова 2026-12-09, реализации нет), Stage 3 (шаг 1 — инструментация
  воспроизведения выполнена; шаг 3 — D-RT-1/2/3 исправлены; scheduler/buffer/
  playback owner не начаты),
  Stage 5 (предварительный бенчмарк), Stage 6 (интеграция в приложение),
  Stage 7 (`BLOCKED`).

## Следующая задача

1. Stage 1: интеграционный шаг после подтверждённого прототипа — scheduler +
   adaptive buffer + единый playback owner в `auraloom_stream`; **без
   интеграции в прод до полной регрессии, решения по early-decode и
   прослушивания**.
2. Stage 2: проверка владельцем `REPORTS/AURALOOM_VOICE_ENGINE_TECHNICAL_SPEC.md`
   (ревью готово: `REPORTS/STAGE_2_ARCHITECTURE_REVIEW.md`, APPROVE WITH
   CONDITIONS); после ревью — решение по Stage 4 (ресурсный расчёт).
3. Параллельно: решение владельца по категории D (см. ниже) и прогон ручного
   чек-листа Stage 6 на текущей сборке.

## Бенчмарк (предварительно, 2026-12-08)

- Zonos upstream E2E: **0,54–1,36 с**; CosyVoice 3: **3,7–6,8 с**.
- RU приемлемо у обоих; ES существенно лучше у Zonos.
- Playback start напрямую **не измерен** (оценка buffer-ready + 267 мс маршрута).
- Прослушивания человеком **не было**; ASR/MT **не перемерялись**.
- Установленный HF-порт Zonos: TTFA 1,2–1,8 с (не стримит).
- Числа предварительные, не гарантии: одна машина, GPU делится с Wallpaper
  Engine, один референсный голос. Источник — `B:\Auraloom-TTS-Research-2026-12-08`.

## Очистка хранилища

- Рабочий проект: **21,90 GiB** (в цели 20–25 GiB). Удалено 18 объектов
  категории C — 51,42 GiB.
- Исследовательское хранилище `B:\Auraloom-TTS-Research-2026-12-08` сохранено
  полностью: манифест 289 849 файлов, 0 ошибок чтения.
- **Категория D не удалена** (нужно решение владельца): `%TEMP%\badcache`,
  `%TEMP%\cur`, `%TEMP%\cur2`, `B:\Auraloom-Backup-2026-12-06`,
  `B:\Auraloom-Delivery`.

## Активные блокеры

- **Юридические:** права на 18 WAV prompts, 132 MP3, `tts_ref` и XTTS-fixture
  (`UNVERIFIED`/`BLOCKED`); неполные обязательные notices; лицензия
  собственного кода Auraloom не выбрана; Steam/коммерческое распространение
  не согласовано. Матрица перегенерирована 2026-12-08 (220 строк, Silero и
  голосовые ресурсы включены), MIT-текст Silero добавлен.
- **Технические:** потоковый декодер Zonos в установленном порте отсутствует;
  playback-start не измерен; нет человеческого прослушивания; железо E2E не
  проверено; Commercial payload на диске отсутствует. Изолированная пробная
  коммерческая упаковка вымышленных файлов прошла 2026-12-08 (26 исключено,
  косвенных путей нет), но полный Commercial Gate на текущем test-ONEDIR —
  **FAIL 4/5 (418 findings:** 348 голосовых ресурсов, 70 бинарных артефактов),
  потому что это не коммерческий payload.
- **Решения владельца:** категория D хранилища; XTTS (разрешение или удаление);
  голосовые ресурсы; лицензия кода (Q-06).
