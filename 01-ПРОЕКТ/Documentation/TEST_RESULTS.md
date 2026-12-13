# TEST_RESULTS — Auraloom

Сводный реестр значимых тестов, замеров и бенчмарков. Не заменяет первичные
отчёты и логи: каждая строка ссылается на источник. Полный 107-строчный реестр
аудита B (2026-12-08) — `B:\Auraloom-Project-Audit-2026-12-08\B_TESTS_AND_RESULTS.md`;
исторические планы и ручные прогоны — `TEST_PLAN.md`, `MANUAL_RESULTS.md`,
`TESTING/`.

- Дата сверки: **2026-12-12**
- Дерево: ветка `integration/ui-final-2026-12-12` (база `41c56e3`); HEAD -
  `git log -1`. Предыдущая сверка - 2026-12-10 на
  `research/stage3-1-human-listening-results-2026-12-10` / `1bd96ed`.
- Все числа сняты на одной машине (RTX 5080 16 ГБ, 16 ядер, GPU делится с
  Wallpaper Engine/игрой) и одном референсном голосе, если не сказано иное.
  Это **не гарантии** и не перцентили полного живого пути.

## 1. Статусы уверенности

| Статус | Значение |
|---|---|
| `MEASURED` | Исполненный прогон или прямо наблюдаемый артефакт (лог, JSON, CSV, SHA, счётчик файлов) |
| `DERIVED` | Вычислено из измеренного или выведено из кода/исходников вместе с замерами |
| `ESTIMATED` | Арифметическая оценка/проекция, напрямую не измеренная |
| `NOT VERIFIED` | Заявлено, но прогона или достаточного доказательства нет |
| `NOT REPRODUCED` | Ранее опубликованное число перепроверено и не воспроизвелось (или изменился ранкинг) |
| `OWNER-OBSERVED` | Наблюдение владельца на реальном использовании, без протокола и независимого повтора. Годится как сигнал, не как перцентиль |

Статическая проверка кода не даёт `MEASURED` для runtime-поведения.

## 2. Автоматические тесты

| ID | Дата | Что | Результат | Источник | Статус |
|---|---|---|---|---|---|
| A10 | 2026-12-08 | Полный набор + compileall, HEAD `8e63854` | **933 теста OK, 1 skip**, 80 с; compileall OK | `AUDIT/DEEP_AUDIT_LATENCY_MT_LICENSES_2026-12-08.md` §0; CHANGELOG | `MEASURED` |
| A10b | 2026-12-08 | То же на `8b393fb` (docs-коммит поверх `8e63854`) | 933 OK, 1 skip, **75,8 с**; QML offscreen exit 0 | `PROJECT_STATUS.md` | `MEASURED` |
| A10c | 2026-12-08 | Полный набор на `1e77697` (docs-коммит поверх `1fed1d8`; код не менялся) | **960 OK, 1 skip**, 58,4 с | Прогон юнита 4–8, `REPORTS/COMPLIANCE_AND_RUNTIME_RECONCILIATION.md` §D8 | `MEASURED` |
| A10d | 2026-12-08 | Полный набор на `554832f` (HEAD legal/packaging-юнита; после UI-policy фикса) | **973 OK, 1 skip**, 59,1 с; `compileall` exit 0 | Прогон этого юнита, `REPORTS/COMMERCIAL_READINESS_UI_CLOSURE.md` | `MEASURED` |
| A10e | 2026-12-09 | **Baseline до Stage 3, шаг 1** на `6cf31a6` | **973 OK, 1 skip**, 66,6 с; `compileall` exit 0 | Прогон этого юнита, `REPORTS/STAGE_3_STEP_1_INSTRUMENTATION.md` §7 | `MEASURED` |
| A10f | 2026-12-09 | **После Stage 3, шаг 1** (инструментация воспроизведения) на `2922efa` | **1006 OK, 1 skip**, 56,7 с; `compileall` exit 0; +33 теста `tests/test_playback_metrics.py` | там же | `MEASURED` |
| A10g | 2026-12-09 | **Stage 3, шаг 2** (runtime-валидация) на `feat/stage3-runtime-validation` от `22983cd` | **1006 OK, 1 skip**; `compileall` exit 0 | `REPORTS/STAGE_3_STEP_2_RUNTIME_VALIDATION.md` §5 | `MEASURED` |
| A10h | 2026-12-09 | **Stage 3, шаг 3** (исправление D-RT-1/2/3) на `fix/stage3-playback-defects` от `f526832`; код `5fb66b4`, `908f5ea`, `9ffdac2` | **1042 OK, 1 skip**; `compileall` exit 0; +36 тестов (`test_incoming_playback_rates`, `test_playback_teardown`, `test_playback_retention`) | `REPORTS/STAGE_3_STEP_3_PLAYBACK_DEFECT_REMEDIATION.md` §6–7 | `MEASURED` |
| A10i | 2026-12-09 | Новые 36 тестов на базе `f526832` (без исправлений) | Ran 36, **FAILED (failures=11, errors=19)** — дефекты воспроизводятся; 6 тестов прошли | там же §6; `B:\Auraloom-Stage3-Step3-2026-12-09\raw\new_tests_on_base.txt` | `MEASURED` |
| A10j | 2026-12-09 | **Stage 3, шаг 4**: полный набор на `test/stage3-postfix-runtime-verification` от `5c11893` (ветка от `fix/stage3-playback-defects`) | **1042 OK, 1 skip**, 72,169 с; `compileall app tools tests` exit 0; новых unit-тестов нет (runtime-harness `tests/runtime/stage3_step4.py`) | `REPORTS/STAGE_3_STEP_4_POSTFIX_RUNTIME_VERIFICATION.md` §13 | `MEASURED` |
| A11 | 2026-12-04 | `tools/run_tests.py` core+ui+models на дереве DEEP_AUDIT | 632 теста, **1 failure** (`test_model_download`), 2 skip | `AUDIT/DEEP_AUDIT_2026-12-04/AUDIT_TESTS.md` | `MEASURED` (другой runner; failure не воспроизводился в discover-прогонах) |
| A12 | 2026-12-10 | Полный набор продукта на `6ed3ec0` (Python 3.14.7, PySide6), 3 прогона подряд | Прогон 2: **1186 OK, 1 skip**, 66,2 с. Прогоны 1 и 3 завершились Windows `0xC0000005` (exit −1073741819) — **pre-existing** интермиттентный краш базы (M1.1 §12.4), не связан с Stage 3 prefix-прототипом (он изолирован в `experiments/`, набор его не импортирует), не исправлялся | `B:\Auraloom-BuildWork\tmp\stage3-zonos-prefix\logs\suite_runs.txt`, `suite_run1..3.log`; `REPORTS/STAGE_3_ZONOS_PREFIX_PROTOTYPE_RESEARCH.md` §13.3 | `MEASURED` (воспроизведён на базе) |
| A13 | 2026-12-10 | Экспериментальные unit-тесты: `tests.test_stage3_prefix` (17, новые) и Stage 1 `tests.test_prefix_streaming` (14), engine Python 3.12.9 | **17 OK** и **14 OK** (включая GPU-проверку) | `REPORTS/STAGE_3_ZONOS_PREFIX_PROTOTYPE_RESEARCH.md` §13 | `MEASURED` |
| A14 | 2026-12-11 | Реальные модели: старый Engine (IPC) против нового Streaming Engine (2 независимые сессии), 8 RU→ES + 8 ES→RU, Zonos + whisper-large-v3-turbo + opus-mt, ветка `test/streaming-engine-real-models-2026-12-11` | **PASS** по сегментам/маршрутизации/буферам: WER-медианы 0,0/0,0 в обе стороны, 8/8 и 8/8 обработано, 0 ошибок, 0 нарушений маршрутизации, 0 underrun, `pushed = played`; латентность TTS первого чанка последовательно 1187 против 1202 мс (out), 1297,5 против 1341,5 мс (in), параллельно 2202,5/1937,5 мс (конкуренция за один TTS); отмена после ASR PASS, посреди клаузы - UNVERIFIED; blind pack 15 пар | `REPORTS/STREAMING_ENGINE_REAL_MODELS_2026-12-11.md`; `B:\Auraloom-Streaming-RealModels-2026-12-11\results\validation.json` | `MEASURED` |
| A15 | 2026-12-11 | Soak нового движка с реальными моделями, 30 мин, 1276 принятых сегментов (558+558 обработано) | VRAM 3244→3248 МБ (плоско), потоки 6→6, учёт 1276 = 1116 + 160, 0 ошибок, буферы сбалансированы; рабочий набор +85 МБ почти линейно - **FAIL по критерию плато** (порог 64 МБ), источник не изолирован | `B:\Auraloom-Streaming-RealModels-2026-12-11\results\soak_real.json` | `MEASURED` |
| A16 | 2026-12-11 | Изоляция дрейфа памяти soak: 12 мин новый движок + 10 мин старый движок (реальный процесс) + 6 мин прототип без моделей; tracemalloc, gc-census, пробы per-request состояния; ветка `fix/streaming-soak-memory-2026-12-11` от `d50b88b` | **Утечки в Streaming Engine нет.** Все ограниченные контейнеры под границами: `_retired` 133 ≤ 512, метрики 263 ≤ 512, отмена ≤ 256, очереди 32; Zonos per-generation объектов 3 (не растут с 347 запросами); tracemalloc - ни одного неограниченного сайта движка. Рабочее множество полностью возвращается: после `SetProcessWorkingSetSize(-1)` 3312,6→5,8 МБ при неизменном private 8886,7 МБ. Пила private +156/−156 МБ повторяется (в старом движке ~95 МБ), наклон окон затухает (+13,1 и +9,2 МБ/5 мин). Старый движок дрейфует так же: private-медианы 9813→9830 МБ, пол 9662→9738. Прототип без моделей (2122 запроса): +5 МБ и плато (0,1–0,16 МБ/мин). VRAM 3250→3252 МБ, потоки 6→6, 0 ошибок. Плато за 30 мин не достигнуто - UNVERIFIED, насыщение оценено ~1 ч | `REPORTS/STREAMING_ENGINE_SOAK_MEMORY_2026-12-11.md`; `B:\Auraloom-Soak-Memory-2026-12-11\soak_*.json` | `MEASURED` |

Ряд числа тестов по релизам (B-аудит, §16): 524 (02.12) → 582 (RC5.2) → 597
(RC5.3) → 616 (RC5.3 hardening) → 629 (RC5.4) → 750 (RC5.7) → 772 (fix plan) →
853 (stabilization) → 913 (GUI integration) → **933** (`8e63854`) → **960**
(`1fed1d8`, policy-юнит: +27 тестов) → **973** (`554832f`, UI-policy: +13).
`AI_HANDOFF.md` (616) и старый README (733, 2026-12-05) — снимки прошлых точек,
не текущее состояние.

**Наследование результатов.** 933 снято на `8e63854` и повторено на `8b393fb`;
960 снято на `1fed1d8` и повторено на `1e77697` (A10c); 973 снято на `554832f`
(A10d). На другие docs-коммиты результаты не переносились прогоном: они
наследуются от указанного code-коммита, и в текстах это должно указываться явно.

## 3. Component Lifecycle / RuntimeUpdater

| ID | Дата | Что | Результат | Источник | Статус |
|---|---|---|---|---|---|
| C6 | 2026-12-07 | `RuntimeUpdater` на **реальном** engine (`64ba73f`): 55 558 файлов, 5,815 ГБ, источник read-only, staging на B: | Обновление `COMMITTED`; health-fail rollback восстановил **21 697 файлов**, 0/0/0; crash-window recovery PASS и идемпотентен; 60/60 SHA источника не изменены; пик B: 29,17 ГБ | `AUDIT/COMPONENT_LIFECYCLE_FINAL_RUNTIME_AND_SETUP_VALIDATION_2026-12-07.md` | `MEASURED` (real runtime) |
| C7 | 2026-12-07 | Последовательное N → N+4 на изолированной установке (`8c72368` + `64ba73f`) | PASS после двух исправлений (`ALREADY_APPLIED`; отказ без ложного rollback); пик B: 8,96 ГБ | там же | `MEASURED` |
| C8 | 2026-12-07 | **Kill-тесты** (`4fa5c1c`): 12 сценариев, внешнее убийство процесса в 11+ точках | PASS: журнал, активные каталоги и SHA проверены; восстановление идемпотентно; новое обновление возможно | там же | `MEASURED` |
| C9 | 2026-12-07 | Комплект ZIP64 5 603 891 400 Б, гейты и изолированный smoke (`64ba73f`) | 16/16 проверок; release gate 4/4; distribution 8/8; smoke 20/20 (install, torch import, selftest, update с журналом, uninstall сохраняет workspace) | там же | `MEASURED` |
| C12 | 2026-12-07 | Наблюдённые дефекты kill-матрицы | Осиротевшее staged-дерево при kill между rollback-переименованиями; устаревший реестр после краха на переключении Application | там же | `MEASURED` (дефекты) |
| C10 | 2026-12-07 | Ручной GUI-прогон: cancel, ошибки, rollback, recovery | Не выполнялся (только offscreen) | там же | `NOT VERIFIED` |
| C11 | 2026-12-07 | Кросс-версионное обновление через комплект | Не проверялось (обновление внутри одного комплекта) | там же | `NOT VERIFIED` |
| C13 | 2026-12-07 | Inference ASR/MT/TTS E2E во время проверки компонентов | Не запускался (веса не загружались) | там же | `NOT VERIFIED` |

## 4. TTS: латентность, стриминг, качество

### 4.1 Zonos

| ID | Дата | Что | Результат | Источник | Статус |
|---|---|---|---|---|---|
| G1 | 2026-12-08 | Upstream prefix streaming (`77a3baf`), plain-PyTorch reference | Warm first chunk **P50 219–587 мс**, P90 227–647 по условиям; RTF P50 0,52–0,77; **80 прогонов, 0 ошибок** | `B:\Auraloom-TTS-Research-2026-12-08\ZONOS_UPSTREAM_BENCHMARK_RESULTS.md` §5 | `MEASURED` |
| G2 | 2026-12-08 | Cold start upstream | First chunk P50 **19 436 мс** (n=3); загрузка LM 1618 мс | там же §6 | `MEASURED` |
| G3 | 2026-12-08 | Размер первого чанка | 1470 сэмплов = **33 мс**; `rows_at_first_audio = 1` во всех прогонах | там же §4 | `MEASURED` |
| G5 | 2026-12-08 | 30-минутная нагрузка upstream | 684 запроса, 0 ошибок, TTFA **P50 322 / P90 538 мс**; RAM 9228 МБ; VRAM 4170 allocated / 4388 reserved | там же §5 | `MEASURED` |
| F1 | 2026-12-08 | **Установленный HF-порт** Zonos (`e39d30df`), 10 с reference | TTFA RU short/medium/long **1219 / 1771 / 1651 мс**; long ES 1489; полная long RU 4641 мс. Порт **не стримит**: клауза генерируется целиком, затем режется на 0,5 с | `TTS_COMPARATIVE_BENCHMARK.md`; `ZONOS_STREAMING_AUDIT.md` (строки 31–35) | `MEASURED` |
| G8 | 2026-12-08 | Маршрут VB-CABLE | **267 мс** медиана (256–278), корреляция ~0,73, погрешность ±40 мс | `TTS_REAL_PLAYBACK_MEASUREMENTS.md` §2 | `MEASURED` |
| G9 | 2026-12-08 | **Playback start** Zonos | Buffer-ready + 267 мс маршрута: P50 short ES 495, short RU 518, long ES 716, long RU 854 мс (P90 505–914) | там же §4 | `ESTIMATED` (явно не измерено) |
| G11 | 2026-12-08 | Прямой playback-start по каждому прогону | Не получен: queue starvation размывает корреляцию | там же §3, §6 | `NOT VERIFIED` |
| G12 | 2026-12-08 | Baseline установленного HF-порта, production `Zonos3Backend.stream`, warm N=20/20/10 RU + 6 ES | TTFA P50/P90: short **1106/1311**, medium **1520/1625**, long **1639/1738** мс; RTF P50 0,50–0,69; cold (3 процесса): load 7405–7816 мс, TTFA 1769–1915 мс | `REPORTS/STAGE_1_ZONOS_PREFIX_STREAMING.md` §B | `MEASURED` |
| G13 | 2026-12-08 | Prefix-декодер upstream (`77a3baf`) на HF-порте, изолированный прототип, 24 прогона (8 фраз × 3) | TTFA P50 **288–330 мс**, first chunk ready **307–405 мс**, SNR против whole decode **40–54 дБ**, 0 подозрительных стыков; строчный цикл совпал с `generate()` по кодам на 4 фразах | `REPORTS/STAGE_1_ZONOS_PREFIX_STREAMING.md` §E | `MEASURED` |
| G14 | 2026-12-08 | Early partial-frame decode (`codebooks=1`, `first_only`), 8 прогонов | TTFA P50 **90–96 мс**, first ready **110–152 мс**, SNR **17–32 дБ** (P50 20,6–27,7) | `REPORTS/STAGE_1_ZONOS_PREFIX_STREAMING.md` §E | `MEASURED` |
| G15 | 2026-12-08 | Стратегии буфера по измеренным таймлайнам (24 прогона) | minimal: старт 318 мс, **24 underrun** (0,84 с); moderate: 499 мс, 0; adaptive: **385 мс, 0** | `REPORTS/STAGE_1_ZONOS_PREFIX_STREAMING.md` §F | `MEASURED` (симуляция часов устройства по реальным таймстампам) |
| G16 | 2026-12-08 | Реальный T6/T7 на VB-CABLE + loopback, `ru_s1` | T6: прототип **536–672 мс**, baseline **1048–1157 мс**; T7: прототип 1558 мс, baseline 2350–2551 мс (маршрут 0,8–1,6 с; один T7 NOT MEASURED) | `REPORTS/STAGE_1_ZONOS_PREFIX_STREAMING.md` §J | `MEASURED` T6; T7 `PARTIAL` (оценка loopback) |
| G17 | 2026-12-09 | T6/T7 через loopback на реальных WASAPI: кабель (10 прогонов) и наушники (10 прогонов) | Кабель: корреляция **1,000000**, T7−T6 P50 **96,2 мс** (83,5–114,0; std 8,5), 0 потерянных сэмплов. Наушники: корреляция 0,94–0,95, T7−T6 P50 **28,1 мс** (18,1–36,2; std 6,8) | `REPORTS/STAGE_3_STEP_2_RUNTIME_VALIDATION.md` §9 | `MEASURED`; слышимый старт `UNVERIFIED` |
| G18 | 2026-12-09 | WASAPI-кадэнс и underrun на реальном устройстве (`feat/stage3-runtime-validation`) | Кадэнс: 1024 кадра, P50 **20,8 мс** при ожидаемых 21,3; 0 missed, 0 status flags. Под нагрузкой CPU 87 % / GPU 98 %: **0 underrun** на cable и monitor; позитивный контроль (пауза 400 мс) — 19–20 underrun подряд | `REPORTS/STAGE_3_STEP_2_RUNTIME_VALIDATION.md` §6, §8 | `MEASURED` |
| G19 | 2026-12-09 | D-RT-1 после исправления: production `incoming_out` на Nari (WASAPI shared) + loopback того же endpoint, 3 chirp-прогона по 0,5 с | Поток открылся на **48000** при источнике 24000 (блок 2400); **3/3 detected**; корреляция целого сигнала **0,949–0,951**, первых 50 мс 0,993–0,995; played_ms 500, **0 underrun**; кадэнс 61 колбэк, 0 missed, 0 status flags | `REPORTS/STAGE_3_STEP_3_PLAYBACK_DEFECT_REMEDIATION.md` §8–9 | `MEASURED`; слышимый старт `UNVERIFIED` |
| G20 | 2026-12-09 | D-RT-2 после исправления: реальный MicBridge (CABLE + Nari), 2 продюсера, CPU-нагрузка, `stop()` при живых продюсерах, 5 циклов | `stop()` 448–565 мс; на обоих sink **unattributed 0**, баланс сходится, pending 0, metadata mismatches 0; переоткрытие после принудительного close: callbacks 4 → 18 | там же §10 | `MEASURED` |
| G21 | 2026-12-09 | D-RT-3 после исправления: 20 000 смешанных запросов + 1 активный, bounded vs unbounded retention | Bounded: **257 записей** (1 active + 256 terminal), ledger heap **0,14 МБ**, removed 19744; unbounded: **20001 запись**, ledger heap **9,657 МБ**, removed 0; harness-снимки отдельно 18,8–21,9 МБ. Агрегаты сохранены: pushed 8,3 млн = consumed 3,9 + dropped 3,0 + discarded 0,4 + buffered 1,0 млн | там же §11 | `MEASURED`; RSS — общепроцессный, не доказательство утечки сам по себе |
| G22 | 2026-12-09 | **Stage 3, шаг 4**: новый 30-мин soak под нагрузкой (CPU 13,5–59,1 %, GPU 36–50 %), смешанные запросы, 68 cancel, 58 overflow | **0 underrun**, 0 missed, 0 status flags; cable/monitor 84573/84594 колбэка; 0 unattributed, 0 metadata mismatches, pending 0; баланс записей и агрегатов сходится; ledger max 80/159 записей на sink, 203 в конце; RSS 54,2 → 106,6 МБ (harness-записи) | `REPORTS/STAGE_3_STEP_4_POSTFIX_RUNTIME_VERIFICATION.md` §5, §12; `B:\Auraloom-Stage3-Step4-2026-12-09\raw\soak4.json` | `MEASURED`; RSS-атрибуция `DERIVED` |
| G23 | 2026-12-09 | Monitor reopen, 10 сценариев (пустая очередь, очередь с PCM, активный колбэк, та же частота, принудительные 44,1 кГц, потеря/возврат устройства, 10 повторов, несколько запросов, pending metadata, частичный discard) | Production-путь: очередь отменяется и очищается **до** смены частоты ledger; старые сэмплы никогда не считаются по новой частоте; 0 unattributed, 0 mismatches. Принудительные 44,1 кГц: 3200 сэмплов 48 кГц учтены как 72,562 мс вместо 66,667 мс (**+8,84 %**) — `PARTIAL` | там же §6; `raw\reopen4.json` | `MEASURED` |
| G24 | 2026-12-09 | Seq reuse, 10 сценариев (completed/cancel/drop/partial discard → тот же id, старый terminal при новом active, снимок в новом цикле, 5 повторов, два sink, после retention prune, pending metadata) | Контракт: `request_snapshot` — копия **текущей** записи; счётчики накопительные между циклами; terminal-поля сбрасываются на push; история перезаписывается; старые dict-снимки не мутируют; prune теряет историю id | там же §7; `raw\seqreuse4.json` | `MEASURED` |
| G25 | 2026-12-09 | T6/T7 на железе, 10 прогонов на sink: cable_out, monitor_out, incoming_out | Cable 10/10, corr 1,000, T7−T6 P50/P90/P95 **108,00/116,27/119,44** мс. Monitor 10/10, corr 0,942–0,952, **24,08/30,91/35,07** мс. Incoming 9/10, corr 0,942–0,952, **55,67/64,11/65,15** мс; прогон 0 NOT MEASURED (D-RT-4) | там же §8; `raw\t67x.json` | `MEASURED`; слышимый старт `UNVERIFIED` |
| G26 | 2026-12-09 | Входящий ресемплинг 24 → 48 кГц: A последовательные неравные чанки, B разные длительности, C несколько запросов, D cancel, E completion, F reopen; по 10 повторов | A–F **PASS**: счётчики равны идеальному непрерывному (Δ 0), граничная корреляция ≥ 0,999999, loopback 0,963–0,996, баланс и played_ms сходятся. **G FAIL**: первый запрос за процесс — pushed 6000, consumed 12000, gap −6000 | там же §10; `raw\incres.json` | `MEASURED` |
| G27 | 2026-12-09 | Load/recovery: normal, CPU, GPU, оба, device stop/reopen, временная потеря endpoint, error recovery, последовательные cancel/drop/complete | **0 underrun** во всех 8; 0 missed; recovery 0,04 с (reopen), 0,042 с (после снятия exclusive lock), 0,02 с (error). Exclusive lock захвачен, `start()` упал `-9996`, после освобождения восстановился. Cancel/drop/complete балансы OK. RSS 46,9 → 53,9 МБ | там же §11; `raw\loadrec.json` | `MEASURED`; GPU-нагрузка — matmul, не игра |
| G28 | 2026-12-09 | Дефект **D-RT-4**: `SinkLedger.rescale()` после открытия входящего потока на другой частоте | `rescale()` обновляет buffered/pending, но не `total_samples_pushed` и не `totals`: первый входящий запрос за процесс ломает `pushed = consumed + buffered + dropped + discarded` (gap −6000; totals 6000 vs 12000) | там же §10; `raw\incres.json` | `MEASURED` (дефект воспроизведён, не исправлен) |
| G29 | 2026-12-09 | **Stage 3, шаг 5**: инверсия порядка замков в `_open_incoming_stream` (P0-1) | Доказана со стеками на старом коде: opener держит `_incoming_lock` и ждёт `stream.stop()`, колбэк ждёт тот же замок; 3 сценария падали с `stop_joined=False`. После исправления: 13 unit-тестов (100/100 повторов для stress-сценариев, 20 для остальных) и **200 циклов на реальном Nari WASAPI** (100 пустых открытий + 100 открытий с очисткой очереди) - 0 таймаутов, 0 зависших потоков | `REPORTS/STAGE_3_STEP_5_INCOMING_PLAYBACK_CORRECTNESS.md` §3; `B:\Auraloom-Stage3-Step5-2026-12-09\logs\locking_old_code.txt`, `raw\lockstress.json` | `MEASURED`; `FIXED` |
| G30 | 2026-12-09 | **D-RT-4 исправлен**: `rescale()` пересчитывает `pushed` записи и `totals["pushed"]` на дельту pending; G на реальном устройстве, 20 независимых свежих engine | **20/20 PASS**: gap 0, totals сбалансированы, 0 unattributed, 0 metadata mismatches, `played_ms` сходится; варианты (частичная очередь, cancel/discard/complete после rescale) 4/4 PASS; фазодинамика PASS; минимальный/пустой чанк PASS; несколько запросов PASS | `...\raw\incres5.json`; отчёт шага 5 §4 | `MEASURED`; `FIXED` |
| G31 | 2026-12-09 | Входящий ресемплинг A-F после исправлений (10 повторов каждый, реальное устройство) | **A-F PASS без регрессии**, G теперь тоже PASS (был FAIL в G26/G28) | `...\raw\incres.json`; отчёт шага 5 §4.4 | `MEASURED` |
| G32 | 2026-12-09 | T6/T7 на железе, 10 прогонов на sink (повтор протокола G25) | cable **10/10 PASS** T7−T6 P50 111,90 мс; monitor **10/10 PASS** 27,77 мс; incoming **10/10 PASS** 52,29 мс, **0 underruns, 0 missing** (было 9/10 и 41 underrun) | `...\raw\t67x_step5.json`; отчёт шага 5 §6.1 | `MEASURED`; слышимый старт `UNVERIFIED` |
| G33 | 2026-12-09 | Классификация underrun (хвост против голодания) | 9 новых тестов: реальный недобор (частичный и пустой при незавершённом запросе), idle, терминальный хвост, новый звук после хвоста, полный блок, несколько запросов в одном колбэке, последний колбэк, starvation frames. Старый контракт шага 1 сохранён | `tests/test_underrun_semantics.py`; отчёт шага 5 §5 | `MEASURED` |
| G34 | 2026-12-09 | **Stage 3, шаг 5**: 30-мин входящий soak на реальном Nari WASAPI под CPU/GPU-нагрузкой (короткие/длинные, последовательные/чередующиеся, cancel, discard, reopen, stop/start, ресемплинг 24→48) | **PASS**, 0 нарушений инвариантов: 1801 с, 476 запросов, 32 132 колбэка (tap 0 late / 0 missed / без flags), 1 реальный underrun (2400 кадров), 413 хвостов, 0 partial, totals 81 525 066 = 72 589 664 consumed + 0 dropped + 8 935 402 discarded + 0 pending, 530 completed / 76 cancelled / 0 failed, записей max 113 (active max 2), pending max 340 656 → 0, 0 unattributed, 0 mismatches, поток 48 кГц в 27/29 минут (отсутствовал только в окнах контролируемого reopen/stop-start, каждый раз восстанавливался), RSS 66,6 → 72,7 МБ без тренда, CPU 42,1-54,8 %, GPU 36-41 % | `REPORTS/STAGE_3_STEP_5_INCOMING_PLAYBACK_CORRECTNESS.md` §7; `...\raw\soak5.json` | `MEASURED` |
| G35 | 2026-12-09 | Полный набор после шага 5 | **1078 OK, 1 skip**, 74,4 с (под нагрузкой soak); `compileall app tools tests` exit 0; +36 тестов к базе 1042 | отчёт шага 5 §8 | `MEASURED` |
| G36 | 2026-12-10 | **Stage 3 prefix prototype**: парный A/B, 30 warm-прогонов на bucket на режим + 5 cold на режим + 5 прогонов под фоновой CPU-нагрузкой на bucket на режим; одинаковая модель/ревизия/reference/текст/seed/параметры | TTFA P50/P90/P95 мс — **prefix**: short **307,19/314,25/314,62**, medium **305,98/314,14/316,38**, long **315,66/330,45/335,05**; baseline: **985,74/1319,42/1365,60**, **1743,60/2368,94/2392,16**, **3464,94/3714,19/3757,13**. First PCM prefix 326–358 мс (baseline = TTFA). T6−T5b prefix 17–46, baseline 17–49 мс; pre-roll prefix 68–79 мс (буферизовано на старте P50 481/586/598 мс). **0 underrun, 0 dropped, 0 ошибок** на 210 прогонах, device измерен во всех. Cold TTFA **318** против **1634** мс (load ~6,1 с у обоих). Фоновая нагрузка: prefix +35–45 мс, baseline +160–430 мс | `REPORTS/STAGE_3_ZONOS_PREFIX_PROTOTYPE_RESEARCH.md` §6–7; `experiments/zonos_prefix_streaming/stage3/results/ab_summary.json` | `MEASURED`; T7 не измерен |
| G37 | 2026-12-10 | **Stage 3 prefix prototype: 8 реальных сценариев отмены Zonos** (до генерации, во время LM, в ожидании prefix, во время декода, во время PCM hand-off, после старта воспроизведения, замена текущей фразы, рестарт после отмены) | **8/8 PASS**: ack 0,001–0,002 мс; ack→compute stop 0,01–0,02 мс на границе и **9,41–24,14 мс** при in-flight декоде/строке (завершается и учитывается); residual PCM 0–143,4 мс отброшен и учтён; decoder collected, VRAM delta 0,0 МБ; playback остановлен; следующий синтез 8/8 (TTFA 23–89 мс) | `...REPORT.md` §8; `stage3/results/cancellation_summary.json` | `MEASURED` |
| G38 | 2026-12-10 | **Stage 3 prefix prototype: качество** — stream против whole decode тех же строк и полного синтеза, 12 фраз RU/ES (short/medium/long, вопросы, эмоции, числа/даты, имена, трудные испанские слова, пунктуация/паузы, disfluent, mixed) | SNR **46,74–53,25 дБ** (P50 ~49,5); **0** подозрительных стыков на 12; duration ratio 1,0 (после offset); trailing silence 0–0,443 с; ASR round-trip WER stream-vs-full **0,0 на 12/12**; stream-vs-source = full-vs-source на 12/12. Слепое прослушивание **UNVERIFIED** (пак 24 WAV + protocol подготовлены) | `...REPORT.md` §9; `stage3/results/quality_pack.csv` | `MEASURED` (объективные); человеческое качество `UNVERIFIED` |
| G39 | 2026-12-10 | **Stage 3 prefix prototype: 30-мин soak** на VB-CABLE (persistent stream), decoder re-init каждый прогон, 116 отмен, 25 инъецированных ошибок декода с recovery, финальный CUDA release | 1806,6 с, **518 прогонов** (135 short / 315 medium / 68 long); **0 underrun, 0 underrun frames, 0 dropped**; 25/25 ошибок восстановлены; discarded on cancel 365 952 сэмпла (~8,3 с); max buffer 6058,6 мс; RAM 2260,6 → 2367,1 МБ (**+106,5**, attribution `UNVERIFIED`, не растёт с длительностью); VRAM allocated drift **0,0 МБ**; CUDA release **2290,3 МБ** (2299,4 → 9,1). Отдельный 3-мин fault run: slow-sink, 8× device clock, buffer pressure, stalled sink → **явный BufferOverflow** + recovery, 0 underrun | `...REPORT.md` §12; `stage3/results/soak_summary.json`, `soak_fault_nodev_summary.json` | `MEASURED`; RAM-атрибуция `UNVERIFIED`; один soak — не гарантия |
| G40 | 2026-12-10 | **Stage 3 prefix prototype: акустический T7** — chirp 0,5 с 300→2500 Гц на физический выход (Razer Nari) и захват fifine-микрофоном; порог нормированной корреляции 0,8; цифровой loopback не принимается | Сигнал не зарегистрирован (микрофонный захват не стартовал/не поймал); **T7 = UNVERIFIED**, из T6 не оценивается | `...REPORT.md` §7, §14; `stage3/results/acoustic_check.json` | `UNVERIFIED` |
| G41 | 2026-12-10 | **Stage 3.1: слепой пак прослушивания** — 12 пар из существующего Stage 3 quality pack, WAV скопированы байт-в-байт (без нормализации/EQ), нейтральные id, перемешанные порядок пар и X/Y, ключ вне пака | Пак 24 WAV + `pairs.csv` на `B:\Auraloom-BuildWork\tmp\stage3-1-t7\listening_pack\`, ключ отдельно; форма результатов пустая. Человеческое качество **UNVERIFIED** до прослушивания владельцем | `REPORTS/STAGE3_1_HUMAN_LISTENING_PROTOCOL.md`; `..._RESULTS.md`; `listening_pack_sha256.txt` | `UNVERIFIED` (пак готов) |
| G42 | 2026-12-10 | **Stage 3.1: валидация акустического маршрута** — Station Max (единственный слышимый выход; Nari не слышен ни одному микрофону) → fifine; chirp на 4 уровнях, контроль известной задержки 250 мс, null на тишине, привязка часов захвата к `perf_counter` | Chirp **0,947–0,969** на уровнях 0,05–0,40; известные 250 мс измерены как **246,4 мс**; null на тишине 0,62–0,71 (порог 0,80); остатки фита часов p95 **1,0–1,8 мс**; входная латентность 22 мс не вычитается | `B:\...\stage3-1-t7\route_validation_final.json`, `null_test.json`; `REPORTS/STAGE3_1_T7_MEASUREMENT_REPORT.md` §3 | `MEASURED` |
| G43 | 2026-12-10 | **Stage 3.1: реальный T7** — парный прогон 30 short/30 medium/30 long на режим + 5 cold на режим, детекция огибающей корреляцией по захвату микрофона на одном времени, неудачные детекции остаются неудачными (T6 не подставляется) | **T7 P50 prefix 1448,6 / 1397,9 / 1479,2 мс** (P90 1605–1773), baseline **2321,1 / 3032,7 / 4848,6 мс**; cold prefix 1533,8 против 2877,5. Детекция 166/180 warm (prefix 84/90, baseline 82/90), cold 10/10; 0 ошибок; underrun 92/90 warm (после детекции, путь отмены), dropped 0. Цели 500/700/1000 мс **не достигнуты**: вклад конвейера ~0,42 с, акустический маршрут ~1,0 с (беспроводной динамик + ведущая тишина модели) | `B:\...\stage3-1-t7\t7_raw.csv`, `t7_aggregate.json`; `REPORTS/STAGE3_1_T7_MEASUREMENT_REPORT.md` §6–8 | `MEASURED`; T7 владельца (Nari) `UNVERIFIED` |
| G44 | 2026-12-10 | **Stage 3.1: Human Listening Gate** — слепой A/B владельца, Blind Listening Player 1.0.0, сессия `BL-20261210-CE4847`, пак `stage3-1-t7-297690d7772c`, 12 пар (7 RU / 5 ES) | **12/12** пар завершены и решены; **Prefix 2, Baseline 0, ничьи 10**, оба неприемлемы 0; знаковый тест по 2 решённым парам: **двусторонний p = 0,5** (односторонний 0,25), не значим; заполнено **1/120** шкал; **один слушатель**; условия прослушивания **не записаны** (только громкость плеера 80); целостность сессии PASS. **Гейт `INCONCLUSIVE`**, `production_integration_supported = false`. Доказанного преимущества Prefix нет; это **не доказанный проигрыш** | `experiments/zonos_prefix_streaming/stage3_1_human_gate/HUMAN_LISTENING_REPORT.md`, `human_gate_summary.json`, `ANALYSIS_NOTES.md` | `INCONCLUSIVE` (субъективная оценка, n=2 решённые пары); данные сессии `MEASURED` и целостны |

Важно: «33 мс» (G3) — размер первого аудиочанка, **не TTFA**. Warm TTFA —
219–587 мс (G1). Три контекста Zonos несравнимы: установленный порт под игрой
(2,3–5,4 с), установленный порт только с Wallpaper Engine (1,2–1,8 с),
upstream prefix streaming (0,22–0,59 с) — разные реализации, длина reference
(30 с против 10 с) и загрузка GPU.

Stage 3.1: G41 (пак готов, `UNVERIFIED`) дополнен G44 (сессия проведена, гейт
`INCONCLUSIVE`); строка G41 не переписана. G44 — субъективная оценка одного
слушателя, а не измерение качества; технические G36–G43 от неё не зависят.

### 4.2 CosyVoice 3

| ID | Дата | Что | Результат | Источник | Статус |
|---|---|---|---|---|---|
| H1 | 2026-12-08 | Заявленные «150 мс» против установленного пути (`074ca6dc` / checkpoint `29e01c4`) | Измеренный first chunk **2,1–6,0 с** (short 2,1–3,4; long 3,9–6,0) → заявка вендора **не воспроизведена** | `COSYVOICE3_BENCHMARK_RESULTS.md`; `COSYVOICE3_STREAMING_AUDIT.md` §3 | `NOT REPRODUCED` |
| H2 | 2026-12-08 | Аудит потокового пути по исходникам | Истинный инкрементальный вывод есть, но **O(n²)**: каждый чанк заново гоняет flow (10 шагов Euler) по всему префиксу токенов и vocoder по всей истории mel | `COSYVOICE3_STREAMING_AUDIT.md` §1, 2.8 | `DERIVED` (source) |
| H4 | 2026-12-08 | ES-текст с **русским** prompt, ASR round-trip, 30 фраз | **CER median 0,873, WER median 1,000, 9/10 не распознаны как испанский** | `TTS_RU_ES_QUALITY_COMPARISON.md` §1 | `MEASURED` |
| H5 | 2026-12-08 | RU-фразы | CER median 0,000 (mean 0,066), WER median 0,000 | там же | `MEASURED` |
| H6 | 2026-12-08 | ES с испанским prompt | Не запускался | там же §4; `COSYVOICE3_LANGUAGE_SMOKE_TEST.md` §6 | `NOT VERIFIED` |
| H8 | 2026-12-08 | Cold start, 3 процесса | First chunk 15 180–19 956 мс; загрузка 7323–56 852 мс | `COSYVOICE3_BENCHMARK_RESULTS.md` §2 | `MEASURED` |
| H9 | 2026-12-08 | 30-минутная нагрузка | 342 запроса, 0 ошибок, TTFA **P50 4401 / P90 6012 мс** | там же §5 | `MEASURED` |

### 4.3 XTTS-v2 (историческое, не в поставке)

| ID | Дата | Что | Результат | Источник | Статус |
|---|---|---|---|---|---|
| I1 | 2026-11-24 | Прямой backend, ES 8/26/67 слов, warm, 3 повтора | TTFA **186 / 182 / 191 мс**; IPC 153 мс; RTF 0,42–0,47; VRAM 2246 reserved / 1832 allocated | `XTTS_HISTORICAL_PERFORMANCE_AUDIT.md` §4.1; `XTTS_BENCHMARK_VALIDATION.md` | `MEASURED` (документировано; сырые JSON/логи утрачены → средняя уверенность) |
| I2 | 2026-11-11 | Живая сессия, другие определения | Первый звук 340–420 мс; PTT E2E 349–425 мс; с ASR 520–800 мс | там же §4.1 | `NOT VERIFIED` (определения расходятся, сырых данных нет) |
| I6 | 2026-11-17 | 6-минутный soak, 70 сцен, 3 переключения | 0 ошибок, очередь 0, RSS 5,1–5,4 ГБ; 12/12 синтезов OK | там же §4.4 | `MEASURED` (документировано) |
| I5 | 2026-12-08 | Любое переизмерение XTTS | Невозможно без скачивания: весов нет, `ENGINE_IDS` исключает `xtts` | `XTTS_BENCHMARK_VALIDATION.md` §4 | `NOT VERIFIED` |

Три «первых звука» XTTS (340–420 / 186–191 / 153 мс) — разные определения
(живой путь, прямой backend, IPC-клиент), а не одно противоречивое число.

### 4.4 Qwen3-TTS, MOSS, Chatterbox (для контекста)

| ID | Дата | Что | Результат | Источник | Статус |
|---|---|---|---|---|---|
| E13 | 2026-12-07 | Qwen 0.6B, 30 с reference, без стриминга, под игрой | 25 680 / 30 568 мс (медиана 28 124) на 4,1–5,0 с аудио; загрузка 17,9 с; VRAM 2114 МБ | `AUDIT/LATENCY_DIAGNOSIS_RC513_2026-12-07.md` §16.2 | `MEASURED` |
| E14 | 2026-12-08 | Qwen 0.6B, 10 с reference, короткие RU-фразы | 4,85–5,17 с (RTF ~2,6) | `TTS_BENCHMARK_REPORT.md`; `TTS_PREVIOUS_RESEARCH_AUDIT.md` 3.3 | `MEASURED` |
| E15 | 2026-12-08 | Причина разницы 25,7 → 4,85 с | Конкуренция за GPU не доказана; длина reference и текст тоже разные | `TTS_PREVIOUS_RESEARCH_AUDIT_SUBQ.md` 6.2 C3 | `DERIVED` |
| E10 | 2026-12-07 | MOSS staged (encode/LM/decode) | Warm first frame 3395/3313 мс; 331–430 мс на 80 мс кадра; RTF 4,1–5,4; codec 6901 МБ VRAM | `LATENCY_DIAGNOSIS_RC513` §16.1 | `MEASURED` |
| E11 | 2026-12-07 | MOSS полный стек | `BLOCKED`: OOM (лог 26.11), access violation 0xC0000005 (07.12) | там же | `NOT VERIFIED` (blocked) |
| F5 | 2026-12-08 | Chatterbox Multilingual V3 | TTFA 2950 / 3531 / 7058 мс; long ES 8415 | `TTS_COMPARATIVE_BENCHMARK.md` | `MEASURED` |
| F7 | 2026-12-08 | VRAM reserved peaks: Zonos / Qwen 0.6 / Qwen 1.7 / CosyVoice / Chatterbox | 3064 / 2650 / 4426 / 4066 / 4194 МБ | там же | `MEASURED` (torch, in-process) |
| F8 | 2026-12-08 | RAM peaks тех же движков | `ram_peak_mb = 0` в прогоне; probe-JSON противоречат логам; подтверждён только Zonos | там же | `NOT VERIFIED` |
| F10 | 2026-12-08 | MOS / человеческое прослушивание | Не проводилось ни для одного движка | все отчёты research | `NOT VERIFIED` |

## 5. MT (перевод)

| ID | Дата | Что | Результат | Источник | Статус |
|---|---|---|---|---|---|
| D1 | 2026-12-07 | **Коммитнутый** RC513-замер: CPU fp16 / fp32 / CUDA | **908 / 301 / 210 мс** → вывод «fp32/CUDA быстрее» | `AUDIT/LATENCY_DIAGNOSIS_RC513_2026-12-07.md` §16.5 | `NOT REPRODUCED` |
| D2 | 2026-12-08 | Парный замер: одни веса, медиана 7 прогонов, 3 текста, greedy, max_new_tokens 96 | CPU fp16 **62–64 / 117–120 / 280–282 мс**; CPU fp32 130–133 / 237 / 555–562; CUDA fp16 67 / 116 / 276 | `AUDIT/DEEP_AUDIT_LATENCY_MT_LICENSES_2026-12-08.md` §2 | `MEASURED` |
| D3 | 2026-12-08 | Доля MT в пайплайне | MT 114–190 мс из ~3,2–3,5 с = **3–6 %** | там же §1, §7 | `DERIVED` |
| D4 | 2026-12-08 | Решение по устройству MT | Оставить **CPU fp16**; не переводить на fp32/CUDA ради скорости | там же §9 | `DERIVED` |
| D5 | 2026-12-08 | Проекция выигрыша от tiny MT | ~50–80 мс (1–2 % E2E) | там же §6.1 | `ESTIMATED` |
| D6 | 2026-12-08 | chrF кандидатов (tiny/M2M100/MADLAD/Hy-MT2) | Не запускался | там же §8 | `NOT VERIFIED` |

**Противоречие:** RC513-числа — коммитнутый документ; парный аудит
2026-12-08 — **untracked** файл в рабочем дереве. Оба «истинны» только для
своих незаписанных условий; для решений действует D2. Не использовать
908/301/210 мс для смены дефолта MT.

## 6. Полный путь и задержка (RC5.13, 2026-12-07)

Метрики не взаимозаменяемы и не складываются в один перцентиль:

| Метрика | Определение | Что есть сейчас | Статус |
|---|---|---|---|
| capture / сегментация | PTT release → готовый PCM-сегмент | обработка сегмента 6–43 мс (D-аудит §7, доля ~1 %); отдельного замера захвата нет | `DERIVED` |
| ASR | сегмент → текст | E5 153–184 мс (микробенч); E19 868 мс (живой лог); D-аудит 153–478 мс | `MEASURED` (разные условия) |
| MT | текст → перевод | D2 62–282 мс; D3 114–190 мс в пайплайне; D1 опровергнут | `MEASURED` |
| TTFA | запрос синтеза → первый аудиосэмпл | G1 219–587 мс (upstream); F1 1219–1771 мс (HF-порт); E1 2963–4855 мс (под игрой) | `MEASURED` (несравнимые реализации) |
| first chunk | размер первого отданного чанка | G3 1470 сэмплов = 33 мс | `MEASURED` |
| playback start | первый сэмпл в устройстве | G8 267 мс (маршрут CABLE); G9 оценка; G11 прямого замера нет; G16 T6 измерен (прототип 536–672 мс против baseline 1048–1157 мс), T7 частично — маршрут тестового потока 0,8–1,6 с | `ESTIMATED` / `NOT VERIFIED` (T7 `PARTIAL`) |
| E2E | PTT release → слышимый звук | E2 3160–5071 мс (записанный сэмпл, без живого микрофона); E20 5–10 с (владелец); G1 0,54–1,36 с (upstream harness, другой путь) | `MEASURED` / `OWNER-OBSERVED`, единого протокола нет |
| full playback | до последнего сэмпла | не измерялось | `NOT VERIFIED` |

| ID | Что | Результат | Источник | Статус |
|---|---|---|---|---|
| E1 | TTS first chunk, парный AB, poll 100/10 мс | 4855 → 3371 мс (−30,6 %); 4546 → 2963 мс (−34,8 %) | `LATENCY_DIAGNOSIS_RC513` §1, §8 | `MEASURED` |
| E2 | PTT release → первый слышимый сэмпл (MicBridge → CABLE Input, loopback, реальные веса) | 5071 → 3548 мс (−30,0 %, poll 100); 4763 → 3160 мс (−33,7 %, poll 10) | там же | `MEASURED` (без живого микрофона; записанный сэмпл через реальный код сегментации) |
| E3 | Три клаузы в одном процессе | 6641/5711/3898 → 4436/3809/2744 мс (−33,2 / −33,3 / −29,6 %) | там же §8 | `MEASURED` |
| E4 | MoE-слой на реальных весах | 1,83 → 0,56 мс; `max_abs_diff = 0` (побитово) | там же §7.1 | `MEASURED` |
| E5 | ASR-микробенч, 3,7 с речи, с/без timestamps | 184 → 153 мс, текст идентичен | там же §7.3 | `MEASURED` |
| E7 | 10 фраз подряд в одном процессе | VRAM 3246 → 3246 МБ; RSS 2909 → 2974 МБ (+64,6 МБ, ~6,5 МБ/фраза); first chunk min 3541 / med 3882 / max 4209 мс | там же §11 | `MEASURED` |
| E8 | Утечка по E7 | Не доказана; нужен 30–60-минутный soak | там же §11, §13 | `NOT VERIFIED` |
| E9 | Достижимость 500 мс с Zonos | Недостижима: нижняя граница TTS ~1–3 с | там же §12 | `DERIVED` |
| E19 | Живой лог, одна фраза | ASR 868 + MT 154 + TTS 21 182–22 571 мс | там же §5 | `MEASURED` (единичное наблюдение) |
| E20 | RC5.13, 2026-12-07 | Практический тест владельца: одна фраза в живом тракте | **5–10 с на фразу**; текст корректный; узкое место — генерация голоса (TTS) | Практический тест владельца; контекст зафиксирован в `AUDIT/LATENCY_DIAGNOSIS_RC513_2026-12-07.md` §1, §5 | `OWNER-OBSERVED` / независимо не воспроизводилось |

**Цели продукта, а не достигнутые результаты:** желаемая P50 ≤ 500 мс,
приемлемая ≤ 1 с (ROADMAP Stage 5). Это **targets**, не измеренные P50/P90:
E20 не даёт перцентилей, а E9 показывает, что 500 мс с текущим Zonos недостижимы.

## 7. Установка, комплект, гейты

| ID | Дата | Что | Результат | Источник | Статус |
|---|---|---|---|---|---|
| B8 | 2026-12-06 | Реальные Setup.exe и Uninstall.exe в temp (подменённые `LOCALAPPDATA`/`APPDATA`, тестовый ключ реестра, `--no-shortcuts`) | `INSTALL_RC 0`; SHA exe совпадает с manifest; записи реестра есть; `UNINSTALL_RC 0`; app/engine/uninstaller удалены, workspace сохранён | `AUDIT/RC57_OWNER_MANUAL_TEST_PREPARATION_2026-12-06/TEST_RESULTS.md` | `MEASURED` |
| B11 | 2026-12-06 | Гейты на тестовом комплекте | `ci_release_gate` 3/4 (steam-marker FAIL — ожидаемо для test kit); `check_distribution` 8/8; engine licences: 141 пакет, 0 несовместимых, 7 `UNVERIFIED` | там же | `MEASURED` |
| B12 | 2026-12-08 | Изолированная коммерческая упаковка **вымышленных** файлов (temp `B:`, реальный `build_kit.build_payload` + `packaging_rules`; без реальных голосовых данных) | Commercial app.zip **14 файлов** против **40** в test; **26 исключены** (18 WAV, `tts_ref`, 2 MP3, XTTS-fixture, `xtts_clone.py`, MOSS worker/`moss-py`/`models/MOSS-TTS`); `materialize_app(commercial=True)` — те же 26; в commercial app.zip нет маркеров `prompt_`, `tts_ref`, `mp3/`, `xtts`, `moss`, `fixtures/`; commercial allowlist движков: Zonos/Qwen, XTTS/MOSS запрещены. Engine-путь `commercial_excluded` не применяет — при наличии XTTS/MOSS в движке они попадут в engine.zip (в реальном движке их нет: 21 696 файлов, только XTTS-код coqui MPL) | `REPORTS/COMMERCIAL_READINESS_UI_CLOSURE.md`; evidence `B:\Auraloom-PayloadCheck-2026-12-08\result.json` | `MEASURED` (изолированно, вымышленные файлы) |
| B13 | 2026-12-08 | Commercial Gate на текущем test-ONEDIR (+ профиль 13 компонентов) | Профиль и policy: **PASS**; bundle: **FAIL** (`4/5`, **418 findings** — 348 unknown voice resources, 70 binary artifacts). Ожидаемо: тестовый ONEDIR не является коммерческим payload | `REPORTS/COMMERCIAL_READINESS_UI_CLOSURE.md` | `MEASURED` (FAIL ожидаем) |
| B2 | 2026-12-04 | `Auraloom.exe --selftest-report` | ZIP собран, `report_schema_version 2`, verdict `INDETERMINATE/INSUFFICIENT_DIAGNOSTIC_DATA` | `AURALOOM_RC5_3_RELEASE_HANDOFF_2026-12-04.md` | `MEASURED` (служебный путь, не клик мышью) |
| B5 | 2026-12-04..06 | Реальный PTT с микрофоном и клик в EXE | Не выполнялся | RC5.3/RC5.4 handoff | `NOT VERIFIED` |
| B9 | 2026-12-06 | Удаление при запущенном движке | Не выполнялся | `RC57 UNINSTALLER_AUDIT.md` | `NOT VERIFIED` |
| B10 | 2026-12-06 | Ручной проход GUI-мастера Setup | Не выполнялся | `RC57 INSTALLER_AUDIT.md` | `NOT VERIFIED` |

## 8. Где числа противоречат друг другу

1. **MT:** 908/301/210 мс (RC513, коммит) против 62–282 мс fp16 (2026-12-08,
   untracked). Для решений верен второй; первый не удалять, но пометить
   опровергнутым.
2. **Zonos:** три несравнимых контекста (см. §4.1).
3. **Qwen 0.6B:** 25,7–30,6 с (07.12, игра) против 4,85–5,17 с (08.12, 10 с
   reference) против RTF ~2,2 (24.11). Причина разницы не доказана.
4. **XTTS:** три определения «первого звука» (см. §4.3).
5. **RAM машины:** 31 ГБ (RC513, AI_HANDOFF, бенч 24.11) против 32 ГБ
   (research 2026-12-08) — не разрешено.
6. **Документы:** AI_HANDOFF (rc5.4/616) и старый README (733) против кода
   (rc5.13/933); Zonos licence/revision/remote-code; Silero MIT против
   `UNVERIFIED`; XTTS-политика не согласована с `release_policy.py`; «всё
   локально» против `app/translate.py:42-43`.
7. **CosyVoice VRAM:** 4066 МБ reserved peak (B, F7) против 3978 reserved /
   3524 allocated (C §1.6) — разные точки замера или ошибка; нужна перепроверка.

После сверки 2026-12-08 (`REPORTS/COMPLIANCE_AND_RUNTIME_RECONCILIATION.md`):
Silero VAD сведён к статусу MIT/APPROVED с остаточным оформлением (DECISIONS
D-11); XTTS-политика исполнена как безусловный запрет в commercial (D-12, код
`1fed1d8`); утверждение «всё локально» опровергнуто и исправлено в README (D-13).
MT-противоречие D1/D2, несравнимые контексты Zonos и RAM-расхождение остаются
открытыми.

## 9. Что нужно перемерить

1. Playback start на реальных устройствах с WASAPI-таймстампами (Zonos и CosyVoice).
2. RAM peaks фиксированным in-process probe (или убрать колонку).
3. Лог состояния GPU (`nvidia-smi`) и чередующиеся прогоны моделей перед любым межмодельным сравнением.
4. Полный путь PTT → слышимый звук с живым микрофоном, игрой и прослушиванием; 30–60-минутный soak.
5. MT-устройство по одному протоколу (закрыть D1 против D2).
6. CosyVoice ES с испанским prompt; затем прослушивание всех движков.
7. XTTS — только если появятся легально доступные веса.
8. Порт prefix-декодера на установленный HF-порт (его нет; цель < 1 с TTFA — проекция).
9. Кросс-версионное обновление через комплект и ручные GUI-пути Setup.
10. Два остаточных дефекта Component Lifecycle (staged tree, registry).

## 10. Ограничения

Полный список ограничений и исходных данных — B-аудит §2, §17 и research
README. Коротко: числа сняты на одной машине и одном голосе, без человеческого
прослушивания; GPU делится с другими процессами; RAM/VRAM частично `UNVERIFIED`;
CosyVoice/Chatterbox стоят вне продукта. Ни один результат здесь не является
обещанием качества или задержки на другом железе.

## 11. Минимальная запись бенчмарка (`I-04`)

Любой новый замер (TTFA, T6, T7, soak, A/B) несёт эти поля; план и правила —
`REPORTS/AGENT_PARALLEL_WORK_PLAN.md` §9, реализация схемы — пакет D.

| Поле | Правило |
|---|---|
| commit SHA | точный коммит кода |
| model / revision | id и закреплённая ревизия; `none` для синтетики |
| generation params | seed, temperature, max tokens, codebooks, chunk policy |
| hardware | GPU, CPU, RAM, аудиоустройства, драйвер; пометка о совместном GPU |
| warm / cold | с состоянием кэша |
| run count | N и способ агрегации |
| P50 / P90 / P95 | по каждой метрике и bucket; bucket не смешиваются |
| TTFA | только T3−T2 |
| time to first audible sound | только T7; `NOT MEASURED`, если детекции нет |
| cadence | интервалы колбэков/чанков |
| underrun / dropped | счётчики и кадры |
| total duration | мс |
| RAM / VRAM | МБ; процесс и устройство помечены |

Правила: **TTFA никогда не выдаётся за end-to-end latency**; T6 никогда не
T7; отсутствующее поле пишется `NOT MEASURED`, а не оценивается из другого.

## 12. UI remediation 2026-12-12 (O1-O6)

Ветка `integration/ui-final-2026-12-12`, база `41c56e3`. Все прогоны - на этой машине,
offscreen для QML; реальное аудио и железо не участвовали.

| ID | Что | Результат | Источник | Статус |
|---|---|---|---|---|
| U1 | QML interaction suite (`tests/test_qml_interactions.py`) | **24 OK**, 13,1 с: O4 (hover/move без нажатия, press/drag/release, drag за пределами, disabled, клавиатура, повторы), O5 (активный раздел, быстрые переключения, binding комбобокса, идемпотентный профиль), O3, O6 | прогон `python -m unittest tests.test_qml_interactions -v` | `MEASURED` |
| U2 | Offscreen render matrix (`tests/qml_liquid_glass_shots.py --out <temp>`) | **126/126 кадров PASS** - 3 размера (1366x768, 1600x900, 1920x1080) × Full/Reduced/Off × 7 вкладок при 100 %; 21 кадр на каждом из 125/150/200 %; проверка «кадр не пустой и не однотонный» | прогон 2026-12-12, temp-каталог (tracked-скриншоты не изменялись) | `MEASURED` |
| U3 | `qmllint` по всему QML-дереву | **0 errors**, 815 warnings (без новой категории) | прогон 2026-12-12 | `MEASURED` |
| U4 | `compileall app tests` | PASS (exit 0) | прогон 2026-12-12 | `MEASURED` |
| U5 | Полный `unittest discover` в dev-интерпретаторе с PySide6 | **1620 тестов, OK, 6 skip**, 90,657 с | прогон 2026-12-12, лог в temp | `MEASURED` |
| U6 | Полный `unittest discover` в engine venv без PySide6 | 1532 теста, 138 skip, 13 failures + 82 errors - ограничение среды (см. `PROJECT_STATE.md`) | 2026-12-12 | `MEASURED` (ограничение) |
| U7 | Стоимость кадра при живом backdrop (`grabWindow`, 1600x960, offscreen) | медиана **2,46 мс** со стеклянным фоном против **0,71 мс** без него (+1,75 мс/кадр) | прогон 2026-12-12 | `MEASURED` |
| U8 | 350 быстрых переключений разделов | 9,84 с всего, **28,1 мс** на переключение; RSS 139 МБ → пик 1002 МБ в очереди удалений → 577 МБ через 2 с → **249 МБ** после установления (кэш скомпилированных страниц); число QQuickItem не растёт линейно | прогон 2026-12-12 | `MEASURED` (пик - отложенные удаления, не утечка: память возвращается) |
| U9 | Контраст текста на стекле (расчёт из токенов) | `textPrimary` 14,5-15,8:1; `textSecondary` 7,6-8,8; `textMuted` 3,9-4,6 (только второстепенная мета-информация); `accentBright` 5,4-6,3; `accentCyan` 9,9-11,4; кнопка primary 5,31 | `Theme.qml`, `ui_design_tokens.json` | `DERIVED` |

Ограничения: визуальная приёмка владельца не заменяется этими числами (O1-O3); независимый
ревью O9 не выполнен; реальный аудио-тракт O7 и T7 O8 не проверялись.

## 13. UI acceptance preparation 2026-12-12

После независимого ревью `f8a64e0`. Все прогоны на этой машине; QML - offscreen; реальное
аудио/железо не участвовали; пользовательский workspace изолирован во временном каталоге.

| ID | Что | Результат | Источник | Статус |
|---|---|---|---|---|
| U10 | QML interaction suite (`tests/test_qml_interactions.py`) | **30 OK**, 38,6 с (24 прежних + MotionCoverageCase 5 + release-commit 1) | `python -m unittest tests.test_qml_interactions -q` | `MEASURED` |
| U11 | Запись настроек слайдера, A/B (`tests/test_ui_settings_persistence.py`) | старый путь: **151 запись** за жест 0→150; новый: **0 во время жеста + 1 на отпускании**; значение переживает перезапуск; повтор того же значения не пишет | прогон 2026-12-12 | `MEASURED` |
| U12 | Контраст текста (`tests/ui_contrast_audit.py`, 37 пар) | **PASS**: `textMuted` min **5.05** (control) / 5.10 (input) / 5.29 (page glow) - было 4.29/4.32/4.50; `textFaint` min **4.54** - было 1.86-2.72; `textPrimary` 14.86-17.26; `textSecondary` 8.33-9.68 | `Theme.qml` | `DERIVED` |
| U13 | Offscreen render matrix 1366x768 + 1920x1080 × 100/125/150/200 % × Full/Reduced/Off × 7 вкладок | **168/168 кадров PASS** (`--all-scales --all-modes --sizes ...`) | temp-каталог, 2026-12-12 | `MEASURED` |
| U14 | Полный `unittest discover` в dev-интерпретаторе | **1623 теста, OK, 7 skip**, 88,7 с (QML-классы в общем процессе пропускаются - см. U1) | 2026-12-12 | `MEASURED` |
| U15 | `qmllint` по всему QML-дереву | 54 файла, **0 errors**, **819 warnings** (unqualified, block-scope-var-declaration, id-shadows-member - все прежние категории) | 2026-12-12 | `MEASURED` |
| U16 | `compileall app tools tests` | PASS (exit 0) | 2026-12-12 | `MEASURED` |
| U17 | Реальный запуск `app/qtapp/main.py` из dev-окружения (без сборки), изолированный workspace, offscreen | процесс жив 8 с (event loop), лог пуст, QML-ошибок нет; остановлен по таймауту | 2026-12-12 | `MEASURED` (запуск; поведение - в U10) |
| U18 | Запись движения: серия кадров вместо видео (`tests/qml_motion_frames.py`) | 3 сценария × (раскадровка PNG + GIF): переход раздела, перетаскивание слайдера, смена режимов | `Documentation/UI_REFERENCE_2026-12-12/shots/acceptance-2026-12-12/recording/` | `MEASURED` (серия кадров; видео не записывалось) |
| U19 | Before/after кадры всех 7 вкладок 1600x900 Full | before из `shots/liquid-glass/scale-100`, after - новый прогон; попарные `compare_<tab>.png` | `Documentation/UI_REFERENCE_2026-12-12/shots/acceptance-2026-12-12/` | `MEASURED` (offscreen) |

## 14. Testing System 2026-12-13 (real EXE, R4 control)

Все прогоны на этой машине, Windows 11 26300, интерактивная сессия 1,
RTX 5080. Профиль D (Frozen EXE), изолированный профиль `LOCALAPPDATA`
с junction на установленный Engine и общий model store. Полный отчёт:
`REPORTS/TESTING_SYSTEM_2026-12-13.md`.

| ID | Что | Результат | Источник | Статус |
|---|---|---|---|---|
| T1 | R4 EXE identity | путь и **SHA-256 `CB0243EE...3631849` совпали** с ожидаемым; 89 011 129 Б; version resource отсутствует | `gui_runner.py`, `results.json` | `MEASURED` |
| T2 | R4 Frozen EXE профиль (GUI) | **41 PASS / 3 BLOCKED / 0 FAIL**: окно `Auraloom` 1616x999 HWND 20057288 (cloaked 0), render loop `RENDERING` (frameSwapped +541) на двух запусках, veil завершён без force-finish, 7/7 страниц различны, Tab-фокус видим, 0 QML-ошибок, выход 0 за 1,4 с | `B:\Auraloom-Testing-2026-12-13\r4-full-2` | `MEASURED` |
| T3 | R4 Engine integration | Engine поднят из GUI, READY: `load_ms=11185`, `asr_ms=4132`; GUI-процесс 222,8 МБ WS / 757,5 МБ private / 63 потока | тот же `results.json` | `MEASURED` |
| T4 | Model runtime на тестовых данных (ASR→MT→TTS) | **PASS**: ASR `faster-whisper-large-v3-turbo` активен, TTS `zonos3-mini` READY, MT `ru->es` установлен; 1 text event, **7 TTS-чанков (177 496 Б)**, done ~3 с, 0 error events | `engine_results.json` (`tools/testing/engine_probe.py`) | `MEASURED` |
| T5 | Текущая тест-сборка (`BFE721DC...`) | **41 PASS / 3 BLOCKED / 0 FAIL**, тот же профиль; render loop `RENDERING` на двух запусках; Engine READY (`load_ms=11221`) | `B:\Auraloom-Testing-2026-12-13\newbuild-full-2` | `MEASURED` |
| T6 | R3-регрессия | реальный захваченный R3-лог классифицируется как `R3_SIGNATURE`; реальный QQuickView-loop даёт кадры; наблюдение не создаёт кадров; `grabWindow` даёт изображение **без** presented frame | `tests/test_render_loop_regression.py` | `MEASURED` |
| T7 | Полный набор после изменений | **1645 тестов, OK, 8 skip**, 84,7 с | dev-интерпретатор с PySide6 | `MEASURED` |

Ограничения: визуальная приёмка владельца не заменяется; `version resource`
и models-отчёт внутри GUI-лога - `BLOCKED`; Installer-профиль не применялся
(нет изменений установщика).
| U20 | Регрессия перезапуска фонового дрейфа после Full→Balanced→Full | до фикса: разница кадров **0** (фон замер); после: **97** (как на старте) | `main.qml` (explicit restart), сравнение пикселей | `MEASURED` |

Ограничения: «нравится/не нравится» и читаемость на реальном экране проверяет владелец; motion
*feel* и раскладка при 200 % остаются человеческими; реальные микрофон/кабель/игра не участвовали.

### 13.1 Финальные числа прогона

Финальный полный прогон (после всех правок): `WORK_LOG.md` WL-2026-12-12-03 и коммит этой
подготовки; QML suite - 30 OK, full discover - 1623 OK/7 skip, матрица - 168/168.


## 14. Liquid Glass Lab prototype (2026-12-13)

Прогон: python tests/qml_glass_lab_shots.py --all-scales (реальное окно,
PySide6 6.12.0 / Qt 6.12.0, RHI D3D11, QSG_RENDER_LOOP=basic).
Кадры и evidence: UI_REFERENCE_2026-12-12/shots/liquid-glass-lab/.

| Метрика | 100 % | 200 % | Статус |
|---|---|---|---|
| Движущийся контент под неподвижным стеклом: mean abs diff внутри / снаружи (пробник 148x68) | 4.20 / 0.0 | 3.88 / 0.0 | MEASURED |
| Детализация в стекле против резкого текста рядом (соседняя разница) | 1.96 против 35.84 | 1.05 против 2.17 | MEASURED |
| Контроль blurScale 0 → 1, та же замороженная сцена | 2.90 → 1.96 | 2.26 → 1.05 | MEASURED |
| Блик: средняя яркость верхней кромки / нижней | 128.3 / 125.2 | 128.1 / 107.4 | MEASURED |
| Стоимость кадра: Full live / frozen / Reduced / Off, мс | 2.2 / 2.2 / 2.0 / 2.2 (max 3.9) | 4.3 / 4.5 / 4.5 / 4.8 (max 5.8) | MEASURED |
| 15 снимков состояний (hover, press, focus, section switch, popover, scene change, modes, resize) + 2 кадра A/B | PASS | PASS | MEASURED |

Ограничения прогона: 200 % - окно ограничено экраном 2560x1440 (кадр
2564x1440); в неинтерактивной сессии live-обновление ShaderEffectSource
останавливается после изменения структуры сцены (переармирование - сменой
режима движения); визуальная приёмка владельца не выполнялась.

## 15. Liquid Glass optical refinement (2026-12-13)

Прогон: `tests/qml_glass_optics_shots.py`, `tests/qml_glass_lab_shots.py
--all-scales`, `tests/qml_glass_perf.py --all-scales` (реальное окно, D3D11,
QSG_RENDER_LOOP=basic). Отчёт: `REPORTS/LIQUID_GLASS_OPTICS_2026-12-13.md`.

| ID | Проверка | Результат | Статус |
|---|---|---|---|
| LG-O1 | Преломление вкл/выкл, центр (nav) | mean abs diff **0.0**, detail 29.74 -> 29.74 | MEASURED |
| LG-O2 | Преломление вкл/выкл, кромка (18 px) | mean abs diff **2.363** | MEASURED |
| LG-O3 | Преломление вкл/выкл, снаружи стекла (2 зоны) | **0.0 / 0.0** | MEASURED |
| LG-O4 | Точный сдвиг кромки в px | не измерен: frozen capture не переармируется в сессии | NOT VERIFIED |
| LG-O5 | Пресеты Clear/Regular/Frosted, detail на пробнике | **29.92 / 26.23 / 21.16**; luma 54.5/54.3/54.1; channel std 44.2/41.0/36.9 | MEASURED |
| LG-O6 | Режимы Full/Balanced/Reduced: tint и frost на nav | **0.10 / 0.14 одинаковы во всех трёх**; quality 1.0/0.7/0.35; refraction 1.0/1.0/0.25 | MEASURED |
| LG-O7 | Off | `shaderActive=false`, fallback-кадр; backdrop mode off | MEASURED |
| LG-O8 | До/после, регионы 100 % | nav detail 7.51 -> **11.71**, topbar 13.40 -> **19.79**, popover 6.73 -> **10.50**, probe 2.96 -> **10.03**; main card 8.57 -> 8.56, right cards 8.97 -> 8.97 | MEASURED |
| LG-O9 | Читаемость: сцена без стекла против стекла (пробник) | scene 22.74, glass 26.23, retention 1.15 | MEASURED |
| LG-O10 | Производительность p50/p95, 100 %: none/one/all x Full/Balanced | Full 1.90/1.93/1.93 (p95 3.64/3.53/3.12); Balanced 1.97/2.70/2.73 (p95 3.41/3.40/3.52) мс | MEASURED |
| LG-O11 | Производительность p50/p95, 200 % | Full 5.96/6.06/5.97 (p95 6.76/6.45/6.88); Balanced 6.15/6.10/5.91 (p95 7.32/7.86/6.55) мс | MEASURED |
| LG-O12 | Baseline для сравнения | сегодня 2.5 мс (100 %) / 4.6 мс (200 %); история 2.5 / 6.5; после 2.1 / 4.5 | MEASURED (различия в пределах шума метода) |
| LG-O13 | Текстуры и GPU-память | sharp 1600x900 (100 %) / 1282x720 (200 %), frost 800x450 / 641x360, popover 442x570 + 221x285; 4 persistent target; ~8.1 / 5.6 MiB persistent, ESTIMATED | MEASURED / ESTIMATED |
| LG-O14 | Полный `unittest discover` | **1623 OK, 7 skip**, 79 с | MEASURED |
| LG-O15 | `compileall app tools tests` | exit 0 | MEASURED |
| LG-O16 | qmllint четырёх изменённых QML | 0 errors, только прежние unqualified-warnings | MEASURED |

Ограничения: числа кадра - синхронные замеры `grabWindow`, а не GPU-профиль
под vsync; единичные различия между сценариями не считаются отсутствием
регрессии; 200 % окно ограничено экраном; приёмка владельца не выполнялась.
