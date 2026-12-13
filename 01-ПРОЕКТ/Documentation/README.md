# Auraloom — документация

Единая точка входа в документацию проекта **Auraloom** — локального
Windows-приложения для игрока RP-сервера RedZ (RedM/FiveM): звуковая панель,
живой перевод и Voice Studio.

- Дата сверки: **2026-12-12**
- Ветка документации: **`integration/ui-final-2026-12-12`** (единственная
  рабочая ветка; база сверки `41c56e3`; предыдущая линия
  `integration/stage6-engine-integration-2026-12-12` от `a401459`)
- HEAD: всегда `git log -1` - этот файл не зеркало SHA
- Версия приложения: **`2026.12.10-rc5.13`** (`01-ПРОЕКТ/app/branding.py`)
- Единственный стратегический план — [ROADMAP.md](ROADMAP.md); текущее
  состояние — [PROJECT_STATUS.md](PROJECT_STATUS.md).

## Назначение проекта

Auraloom решает три задачи:

1. **Звуковая панель** — испанские реплики (RedZ), озвученные голосом
   пользователя, с доставкой в голосовой канал игры (серверный ресурс,
   VB-CABLE или локальный плеер).
2. **Живой перевод** — «говоришь по-русски → собеседник слышит твой голос на
   испанском»: faster-whisper (ASR) → opus-mt (MT) → TTS-движок.
3. **Voice Studio** — запись образца голоса, reference, профили, клонирование,
   проверки качества, озвучка текстов.

## Текущий статус (2026-12-12)

| Параметр | Значение |
|---|---|
| Исходная ветка / HEAD | `integration/ui-final-2026-12-12` (база `41c56e3`); HEAD - `git log -1` |
| `main` = `origin/main` | `9fc19e4` (2026-11-14); **не изменялся, merge/push не было** |
| Тесты | **1577 OK, 1 skip** (полный `unittest discover`, 92 с, 2026-12-12); streaming-набор 226 OK; QML offscreen — exit 0 |
| Живой тракт на железе | **не проверен** (микрофон, VB-CABLE, игра, PTT); T7 `UNVERIFIED` |
| Ручной GUI Setup | `UNVERIFIED`; кросс-версионное обновление `UNVERIFIED` |
| Коммерческий выпуск | `BLOCKED`: лицензии, права на голос, XTTS-политика |

## Git и удалённый репозиторий

| Параметр | Значение |
|---|---|
| `origin` | `github.com/noxt1/RedZVoiceStudio` |
| `main` = `origin/main` | `9fc19e4` (2026-11-14) |
| HEAD | ветка `integration/ui-final-2026-12-12`; `main` не тронут, merge в `main` не выполнялся |
| PR #1 | открыт с 2026-11-16, CI падает (по A-аудиту) |
| Теги | нет (проверено) |
| Поставленный комплект | `B:\Auraloom-Delivery\Auraloom-Test-2026.12.10-rc5.13-8c72368.zip` — исторический; Stage 6 тестовый комплект — `B:\Auraloom-Stage6-Work\delivery\Auraloom-Stage6-Streaming-Integration-20261212-110941.zip` |

## Кратко об архитектуре

```
PySide6 6.12 + QML (app/qtapp)  ──►  ядро app/*.py (настройки, аудио, хоткеи, пути)
        │  JSON-lines через stdin/stdout
        ▼
  engine/python.exe tools/live_translate.py
  faster-whisper (ASR) + opus-mt (MT) + один TTS-бэкенд (Zonos/Qwen/MOSS/XTTS)
```

Два процесса: GUI не импортирует `torch`. Тяжёлый стек живёт отдельно в
`%LOCALAPPDATA%\Auraloom\engine`. Подробно и со статусами реализации
(`IMPLEMENTED` / `PARTIAL` / `PLANNED`) — [ARCHITECTURE.md](ARCHITECTURE.md).

## Главные документы

| Документ | О чём |
|---|---|
| [ROADMAP.md](ROADMAP.md) | **единственный стратегический план**: этапы 0–7, статусы, критерии завершения |
| [PROJECT_STATUS.md](PROJECT_STATUS.md) | краткий статус: ветка/HEAD, тесты, блокеры, следующая задача |
| [PROJECT_STATE.md](PROJECT_STATE.md) | состояние после консолидации 2026-12-12: каталог, ветка, тег, модели, KB, governance |
| [DECISION_LOG.md](DECISION_LOG.md) | журнал решений консолидации AD-01…: ID, статус, обоснование, доказательства |
| [OPEN_ISSUES.md](OPEN_ISSUES.md) | открытые проблемы: UI владельца, аудио-тракт, T7, лицензии, evidence |
| [RELEASE_HISTORY.md](RELEASE_HISTORY.md) | линия версий, логические версии (ветка/тег), поставленные комплекты |
| [GIT_WORKFLOW.md](GIT_WORKFLOW.md) | модель ветки, защита main, тег, hooks, политика бэкапа |
| [MODEL_STORAGE_POLICY.md](MODEL_STORAGE_POLICY.md) | единый store моделей, инвентарь, правила владельца |
| [OPENCODE_WORKFLOW.md](OPENCODE_WORKFLOW.md) | OpenCode 1.18.31: MCP, skills, plugin, policy check |
| [COMMERCIAL_COMPLIANCE.md](COMMERCIAL_COMPLIANCE.md) | коммерческий статус (BLOCKED) и что нужно |
| [CLEANUP_REPORT.md](CLEANUP_REPORT.md) | что удалено/сохранено, место до/после |
| [UI_OWNER_FEEDBACK_2026-12-12.md](UI_OWNER_FEEDBACK_2026-12-12.md) | отзыв владельца: плюсы и открытые проблемы UI |
| [KNOWLEDGE_BASE/AKB - Index.md](KNOWLEDGE_BASE/AKB%20-%20Index.md) | навигационный слой Obsidian (AKB-заметки) |
| [ARCHITECTURE.md](ARCHITECTURE.md) | архитектура: что реализовано, что частично, что запланировано |
| [TEST_RESULTS.md](TEST_RESULTS.md) | **реестр значимых тестов и бенчмарков** с источником и уверенностью |
| [RESEARCH_INDEX.md](RESEARCH_INDEX.md) | индекс TTS-исследований (XTTS, Zonos, CosyVoice, Streaming Engine) с путями |
| [DECISIONS.md](DECISIONS.md) | журнал решений: что, когда, почему, альтернативы, последствия, доказательства |
| [CONTRIBUTING_AI.md](CONTRIBUTING_AI.md) | правила работы для OpenCode/Freebuff/будущих агентов |
| [AI_HANDOFF.md](AI_HANDOFF.md) | передача контекста; **раздел 2026-12-03 и ниже историчны** (rc5.4, 616 тестов) |
| [PRODUCT_SPECIFICATION.md](PRODUCT_SPECIFICATION.md) | что за продукт, экраны, сценарии |
| [FEATURE_PARITY.md](FEATURE_PARITY.md) | Legacy ↔ новый UI: что перенесено, что нет |
| [TTS_ENGINES.md](TTS_ENGINES.md) | **исторический** обзор TTS-движков (2026-11-24); свежие числа — в TEST_RESULTS/RESEARCH_INDEX |
| [TEST_PLAN.md](TEST_PLAN.md), [MANUAL_TEST.md](MANUAL_TEST.md), [MANUAL_RESULTS.md](MANUAL_RESULTS.md) | как и что проверять вручную |
| [TESTING_STANDARD.md](TESTING_STANDARD.md) | **обязательный стандарт проверок**: уровни L0-L5, профили A-E, PASS/FAIL/BLOCKED, запрещённые доказательства, реальный EXE, отчёт |
| [LEGAL/README.md](LEGAL/README.md) | лицензионное досье; решения — `LEGAL/LICENSE_DECISIONS.md` |
| [TESTING/](TESTING/) | материалы для внешних тестировщиков |
| [ARCHIVE/README.md](ARCHIVE/README.md) | архив исторических документов |
| [AGENTS.md (корень репозитория)](../../AGENTS.md) | обязательные правила репозитория |
| [REPOSITORY_TREE.md](REPOSITORY_TREE.md) | дерево репозитория |

Внешние материалы (не в git):

- `B:\Auraloom-TTS-Research-2026-12-08\` — исследование TTS, бенчмарки, дизайн Streaming Engine.
- `B:\Auraloom-Legal-Preflight-2026-12-07\` — юридический preflight.
- `B:\Auraloom-Project-Audit-2026-12-08\` — аудиты B/C/D от 2026-12-08 (сведены в TEST_RESULTS, RESEARCH_INDEX, DECISIONS); A-аудит Git/документации отражён в таблице выше.

## Порядок онбординга нового AI-агента

1. Прочитать этот файл и [../../AGENTS.md](../../AGENTS.md).
2. Проверить Git: `git status`, `git log -5 --oneline`, `git branch --show-current`.
   Не коммитить чужую незавершённую работу.
3. Открыть [PROJECT_STATUS.md](PROJECT_STATUS.md) и [ROADMAP.md](ROADMAP.md):
   где проект сейчас и какой следующий шаг.
4. Для своей области прочитать [ARCHITECTURE.md](ARCHITECTURE.md),
   [TEST_RESULTS.md](TEST_RESULTS.md) и [RESEARCH_INDEX.md](RESEARCH_INDEX.md) —
   не повторять уже выполненное исследование.
5. Лицензии/модели/упаковка → [LEGAL/README.md](LEGAL/README.md).
6. Прошлые расследования → `AUDIT/` и `ARCHIVE/`.
7. Только после этого менять код: одно законченное изменение за раз.
8. После работы обновить документы и записать проверки (см. CONTRIBUTING_AI).

## Правила документации

- **Код и тесты важнее документа.** Любое утверждение проверяется по коду,
  запуску или логу; непроверенное помечается `UNVERIFIED`/`ESTIMATED`.
- **Один план.** ROADMAP.md — единственный стратегический план; другие
  документы не создают конкурирующий roadmap, а ссылаются на него.
- **Статусы честные:** `PASS` только с логом/тестом/воспроизводимым прогоном;
  статическая проверка не даёт `PASS` для runtime-поведения.
- **Реестр результатов один:** значимые тесты/бенчмарки вносятся в
  TEST_RESULTS.md с источником и уверенностью (`MEASURED` / `DERIVED` /
  `ESTIMATED` / `NOT VERIFIED`).
- **Историю не удалять.** Устаревшие документы остаются, но помечаются как
  исторические; старое число не переписывается без доказательства.
- **Противоречия фиксируются явно** (TEST_RESULTS.md, DECISIONS.md,
  CHANGELOG.md), а не замалчиваются.
- **B: — предварительное знание.** Исследовательское хранилище не является
  состоянием проекта; канонично то, что в репозитории.
- Документационные коммиты содержат только документы; секреты, токены и
  пользовательские данные в документы не попадают.

## Известные расхождения (кратко)

- «Всё локально» в старом README против `app/translate.py:42-43` (неофициальный
  Google-перевод при добавлении своей фразы, вызывается из
  `app/voice_studio.py:633`).
- AI_HANDOFF: rc5.4 / 616 тестов; старый README: 733 теста; код: rc5.13 /
  933 теста.
- XTTS исключён решением владельца, но `release_policy.py` всё ещё разрешает
  его после принятия CPML.
- Zonos: лицензия кода, ревизия и remote code описаны по-разному в LEGAL,
  Sprint 22 и AI_HANDOFF.
- Silero VAD: MIT (решение/preflight) против `UNVERIFIED` в
  `TTS_FINAL_LICENSE_MATRIX`; строки в `LICENSE_MATRIX` нет.
- MT: коммитнутый RC513-вывод (fp32/CUDA быстрее) опровергнут парным замером
  2026-12-08 (CPU fp16 быстрее).
- Playback start: `ESTIMATED` (buffer-ready + 267 мс маршрута), напрямую не
  измерен.

Полные записи с доказательствами — [TEST_RESULTS.md](TEST_RESULTS.md) и
[DECISIONS.md](DECISIONS.md).
