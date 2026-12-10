# RESEARCH_INDEX — Auraloom

Индекс выполненных исследований: что уже изучено, где лежит и какой вывод.
Нужен, чтобы не повторять работу. Каноническое состояние проекта — только
документы в репозитории; `B:` — предварительное исследовательское знание.

- Дата сверки: **2026-12-10**
- Репозиторий: `C:\Users\cyril\Downloads\123\redz_mx_soundboard`
  (пути ниже — от `01-ПРОЕКТ/`, если не указано иное)
- Исследовательское хранилище: `B:\Auraloom-TTS-Research-2026-12-08\`
- Юридический preflight: `B:\Auraloom-Legal-Preflight-2026-12-07\`
- Аудиты 2026-12-08: `B:\Auraloom-Project-Audit-2026-12-08\`
- Реестр замеров с уверенностью: [TEST_RESULTS.md](TEST_RESULTS.md)

## 1. TTS-исследование `B:\Auraloom-TTS-Research-2026-12-08\`

| Документ | О чём | Вывод одной строкой |
|---|---|---|
| `README.md` | Навигация по хранилищу, окружения, данные | Что осталось непроверенным: прослушивание, Qwen 25 Гц (весов нет), E2E с микрофоном/игрой, soak на RSS |
| `TTS_PREVIOUS_RESEARCH_AUDIT.md` | Что уже было измерено и где | Часть старых чисел недостоверна; перед повтором читать этот аудит |
| `TTS_PREVIOUS_RESEARCH_AUDIT_SUBQ.md` | Независимая проверка отчётов | Найдены дефекты документации: RAM-пики, строки WER, диапазон RTF, «стриминг» в CSV |
| `TTS_BENCHMARK_REPORT.md` | Сравнительный бенчмарк пяти движков | TTFA/полная фраза/RTF/VRAM/RAM и объективное качество в одном протоколе |
| `TTS_COMPARATIVE_BENCHMARK.md` | Сводка по движкам | Zonos — самый быстрый из установленных; Qwen не для live |
| `TTS_BENCHMARK_EXECUTION_LOG.md` | Лог выполнения | Воспроизводимость команд и окружений |
| `TTS_MODEL_COMPARISON.csv` | Машиночитаемая сводка | Таблица для Excel (разделитель `;`) |
| `TTS_END_TO_END_LATENCY.md` | E2E = TTS + ASR/MT/вывод | ASR/MT/вывод 291–777 мс; 500 мс с установленными движками недостижимы |
| `TTS_REAL_PLAYBACK_MEASUREMENTS.md` | Реальный маршрут воспроизведения | CABLE-маршрут 267 мс; playback start напрямую не измерен |
| `TTS_RU_ES_QUALITY_COMPARISON.md` | RU/ES через ASR round-trip | RU приемлемо у Zonos и CosyVoice; ES с русским prompt у CosyVoice плохо |
| `ZONOS_STREAMING_AUDIT.md` | Разбор upstream и HF-порта | Upstream имеет настоящий prefix streaming; установленный HF-порт — нет |
| `ZONOS_UPSTREAM_BENCHMARK_RESULTS.md` | Замер upstream | Warm TTFA 219–587 мс; 30-мин soak P50 322 мс; cold first chunk 19,4 с |
| `COSYVOICE3_STREAMING_AUDIT.md` | Разбор CosyVoice 3 | Истинный инкрементальный вывод (S1), но O(n²) и английский фронтенд |
| `COSYVOICE3_BENCHMARK_RESULTS.md` | Замер CosyVoice 3 | TTFA 2,1–6,0 с; 30-мин P50 4,4 с; cold start 15–20 с |
| `COSYVOICE3_LANGUAGE_SMOKE_TEST.md` | Проверка языков | RU/ES идут через английскую нормализацию; ES с русским голосом — плохо |
| `XTTS_ARCHITECTURE_AND_REIMPLEMENTATION.md` | Архитектура XTTS-v2 | Архитектура воспроизводима; качество требует весов и 27 281,6 ч обучения |
| `XTTS_LICENSE_AND_RIGHTS_AUDIT.md` | Права на XTTS | Код MPL-2.0 можно; веса CPML нельзя; правообладатель UNVERIFIED |
| `REPORTS/AURALOOM_VOICE_ENGINE_TECHNICAL_SPEC.md` | Clean-room спека голосового движка Auraloom (Stage 2) | Спека v1.0 готова: схема, модули, требования, принципы, неизвестные, юридические границы; реализации нет |
| `REPORTS/STAGE_2_ARCHITECTURE_REVIEW.md` | Архитектурное ревью спеки голосового движка (Stage 2) | APPROVE WITH CONDITIONS: 28 модулей (2 PROBLEM), 3 P0, 22 неизвестных; реализации нет |
| `REPORTS/STAGE_3_ZONOS_PREFIX_PROTOTYPE_RESEARCH.md` | Stage 3: изолированный Zonos prefix-прототип — A/B, отмена, качество, soak | TTFA P50 306–316 мс (P90 314–330) против 986–3465 baseline; T6 17–46 мс; T7 `UNVERIFIED`; отмена 8/8; soak 30 мин 0 underrun; вердикт NEEDS WORK |
| `XTTS_HISTORICAL_PERFORMANCE_AUDIT.md` | Исторические замеры | TTFA 186/182/191 мс, RTF 0,42–0,47 (средняя уверенность, сырых данных нет) |
| `XTTS_BENCHMARK_VALIDATION.md` | Перепроверка | Заново не измерить: весов нет, XTTS исключён из `ENGINE_IDS` |
| `XTTS_RIGHTSHOLDER_CONTACT_DRAFT.md` | Черновик письма правообладателю | **Не отправлять**, пока адресат и права не подтверждены |
| `AURALOOM_STREAMING_ENGINE_ARCHITECTURE.md` | Дизайн `auraloom_stream` | DESIGN ONLY: scheduler, cancel, buffer, метрики; кода нет |
| `AURALOOM_STREAMING_ENGINE_INTEGRATION_REVIEW.md` | Ревью текущего кода перед дизайном | P0/P1: отмена не доходит до синтеза, `switch_tts` держит gate, underrun невидим |
| `TTS_ALTERNATIVE_ARCHITECTURE_RESEARCH.md` | Альтернативные архитектуры | Обзор альтернатив; с установленными движками субсекундный полный путь недостижим |
| `TTS_RECOMMENDATION.md` | Рекомендация | Ответы на 8 вопросов; CosyVoice предлагается только как эксперимент с гейтом (first audible ≤ 1,6 с, RU/ES WER ≤ 0,05) |
| `AURALOOM_TTS_TECHNICAL_DECISION.md` | Техническое решение | Zonos — interim base; первый инженерный шаг — порт prefix-декодера |
| `TTS_LICENSE_AUDIT.md` | Лицензии кода/весов/компонентов | Zonos и Qwen Apache/MIT с обязательствами; XTTS CPML; CosyVoice условно |
| `TTS_FINAL_LICENSE_MATRIX.md` | Итоговая матрица | Silero веса `UNVERIFIED`; CosyVoice checkpoint покрытие не доказано |
| `live_translate_pre_xtts_removal.py` | Снимок кода до удаления XTTS | Исторический материал, не поставка и не рабочий код |
| `STORAGE_INVENTORY.md`, `STORAGE_CLEANUP_PLAN.md` | Учёт хранилища | Что занимает место и что можно чистить (вне репозитория) |

Данные: `results/` (JSON/CSV), `audio/` (WAV), `quality_pack/blinded/`
(60 слепых WAV + `key.csv`), `models/`, `env/`, `logs/`, `scripts/`,
`src/CosyVoice/` (`074ca6dc`). Манифест research: SHA-256 в
`Documentation/AUDIT/research_sha256_manifest_2026-12-08.txt.gz`.

## 2. Документы в репозитории

| Путь | О чём | Вывод / оговорка |
|---|---|---|
| `Documentation/TTS_ENGINES.md` | Обзор пяти TTS-id: контракт, reference, лицензии, замеры | **Исторический** (2026-11-24): числа устарели; свежее — в TEST_RESULTS |
| `Documentation/AUDIT/LATENCY_DIAGNOSIS_RC513_2026-12-07.md` | Спринт латентности RC5.13 | Реальные улучшения E2E; **MT-выводы §16.5 опровергнуты 2026-12-08** |
| `Documentation/AUDIT/DEEP_AUDIT_LATENCY_MT_LICENSES_2026-12-08.md` | MT, лицензии MT, Google-endpoint | **Untracked**: парный MT-бенч; CPU fp16 быстрее fp32 в 2×, CUDA не даёт выигрыша |
| `Documentation/AUDIT/COMPONENT_LIFECYCLE_*_2026-12-07.md` | RuntimeUpdater, kill-тесты, Setup | Реальный engine: COMMITTED + rollback; ручной GUI и кросс-версия не проверены |
| `Documentation/AUDIT/RC57_OWNER_MANUAL_TEST_PREPARATION_2026-12-06/` | Подготовка ручного теста RC5.7 | Setup/Uninstall в temp PASS; GUI-мастер и удаление при живом движке не выполнялись |
| `Documentation/LEGAL/README.md` | Лицензионное досье | Сводка по моделям, зависимостям, Qt, VB-CABLE, Steam |
| `Documentation/LEGAL/MODEL_LICENSES.md` | Лицензии моделей и голосов | XTTS CPML; голос `es_MX-claude-high` `UNVERIFIED` |
| `Documentation/LEGAL/LICENSE_DECISIONS.md` | Журнал юридических решений | D-01 (Qt LGPL/ONEDIR), D-08 (голос) и др. |
| `Documentation/LEGAL/THIRD_PARTY_NOTICES.md` | Атрибуции | Это сводка, **не полный notices-файл** (см. LEGAL-аудит) |
| `Documentation/LEGAL/LICENSE_MATRIX.csv` | Матрица лицензий | Генерируется `tools/legal_report.py`; вручную не править |
| `Documentation/INVESTIGATIONS/MICROPHONE_INPUT_QUALITY.md` | Почему тихая речь распознавалась хуже | Историческое расследование; пороги исправлены |
| `Documentation/REPORTS/STAGE3_1_T7_MEASUREMENT_REPORT.md` | Stage 3.1: реальный акустический T7 (Stage 3 prefix) | Prefix T7 P50 1,40–1,48 с против baseline 2,32–4,85; цели 500/700 мс не достигнуты из-за акустического маршрута (~1,0 с), не конвейера; 14/180 неудачных детекций |
| `Documentation/REPORTS/STAGE3_1_FINAL_REPORT.md` | Stage 3.1: сводка A–D | Вердикт NEEDS WORK; человеческое прослушивание на дату отчёта `UNVERIFIED`, позже — `INCONCLUSIVE` (G44) |
| `Documentation/REPORTS/STAGE3_1_HUMAN_LISTENING_PROTOCOL.md` | Слепой A/B протокол владельца | Пак был готов; после сессии 2026-12-10 результат — `INCONCLUSIVE`, не PASS и не FAIL |
| `experiments/zonos_prefix_streaming/stage3_1_human_gate/` | Слепое прослушивание: 12 пар, сессия, ключ, сводка и анализ | Prefix 2 / Baseline 0 / ничьи 10; p=0,5; 1/120 шкал; один слушатель; **INCONCLUSIVE**, преимущество не доказано |
| `experiments/zonos_prefix_streaming/stage3_1_blind_player/` | Автономный Blind Listening Player 1.0.0 (RU UI, seeded session) | Инструмент сессии; сам по себе не является доказательством качества |
| `Documentation/REPORTS/AGENT_PARALLEL_WORK_PLAN.md` | План четырёх параллельных потоков вокруг голосового стека | Подготовлен, **не запущен**: A voice generation, B Streaming Engine, C prefix research, D testing infra; интерфейсы `I-01…I-07` через координатора |
| `Documentation/REPORTS/agent_work_packages/*.md` | Четыре standalone пакета работ | Содержат границы, файлы, тесты и критерии готовности; запуск не выполнялся |
| `Documentation/CHANGELOG.md` | Подтверждённые изменения по датам | Первичный источник чисел и версий |

## 3. Юридический preflight `B:\Auraloom-Legal-Preflight-2026-12-07\`

| Документ | Вывод одной строкой |
|---|---|
| `AURALOOM_LEGAL_AND_DISTRIBUTION_CONSOLIDATED_2026-12-07.md` | Сводное состояние: XTTS/CPML и голосовые материалы — главные блокеры; Commercial payload на диске нет |
| `01_ZONOS_QWEN_AUDIT.md` | Реально используется `ZONOS3-Mini-hf @ e39d30df`, а не запиненный `2921b882`; remote code обязателен |
| `02_THIRD_PARTY_NOTICES_AUDIT.md` | Обязательные тексты notices отсутствуют; гейт проверяет наличие папки, а не обязанность |
| `03_VOICE_ASSETS_REPLACEMENT_AUDIT.md` | Замена: минимум 150 файлов + provenance; старые материалы всё ещё в тестовых комплектах |
| `04_XTTS_MOSS_EXCLUSION_AUDIT.md` | Решения владельца: XTTS и MOSS исключить коммерчески; `coqui-tts` остаётся в engine |

## 4. Аудиты 2026-12-08 `B:\Auraloom-Project-Audit-2026-12-08\`

| Документ | Вывод одной строкой |
|---|---|
| `B_TESTS_AND_RESULTS.md` | 107-строчный реестр замеров: 60 MEASURED, 12 DERIVED, 4 ESTIMATED, 29 NOT VERIFIED, 2 NOT REPRODUCED |
| `C_ARCHITECTURE_AND_STRATEGY.md` | Продукт реален и локален; стриминг частичный; своих весов/обучения нет; кратчайший путь — свой streaming engine + owned frontend на permissive базе |
| `D_LEGAL_RECONCILIATION.md` | XTTS-блокер не закрыт (policy не enforced), notices неполные, голосовые права не подтверждены; 13 противоречий C-01…C-13 |

## 5. Сырые данные и артефакты (вне git)

- `B:\Auraloom-BuildWork\tmp\auraloom-tts-sprint-2026-12-07\` — сырые замеры спринта латентности.
- `B:\Auraloom-BuildWork\tmp\mt-audit-2026-12-08\` — артефакты парного MT-аудита.
- `B:\Auraloom-BuildWork\tmp\stage3-zonos-prefix\` — Stage 3 prefix-прототип: сырые CSV/JSON прогонов, blind-listening пак (WAV + key.csv), логи (человеческое прослушивание `UNVERIFIED`).
- `B:\Auraloom-TTS-Research-2026-12-08\results\` и `audio\` — JSON/CSV и WAV бенчмарков.
- `B:\Auraloom-TTS-Research-2026-12-08\quality_pack\blinded\` — 60 слепых WAV + `key.csv`.
- `B:\Auraloom-BuildWork\build\Auraloom-Test-2026.12.10-rc5.13-8c72368.zip` — проверенный комплект.
- `B:\Auraloom-Delivery\Auraloom-Test-2026.12.10-rc5.13-8c72368.zip` — **поставленный** комплект; на 6 коммитов позади HEAD (нет `03925e4`).
- HF-кэш: `ZONOS3-Mini-hf` (`e39d30df`), faster-whisper large-v3-turbo, `opus-mt-ru-es`.

## 6. Как пользоваться индексом

1. Перед новым исследованием найти тему здесь и прочитать вывод + источник.
2. Не повторять замер без причины: сначала проверить `TEST_RESULTS.md` и
   «Что нужно перемерить» там же.
3. `B:` — не состояние проекта. Если документ на `B:` расходится с кодом или
   репозиторной документацией, верен код; расхождение записать в
   `TEST_RESULTS.md`/`CHANGELOG.md`.
4. Новый значимый результат добавить строкой в `TEST_RESULTS.md`, а новый
   документ исследования — в этот индекс.
5. Не копировать в репозиторий тяжёлые данные и веса; ссылаться на путь.
