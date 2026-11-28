# Implementation Plan: Полнота перевода фразы

**Branch**: `001-translation-completeness` | **Date**: 2026-11-28 | **Spec**: `specs/001-translation-completeness/spec.md`

**Input**: Feature specification from `specs/001-translation-completeness/spec.md`

## Summary

Перевод делает один вызов `generate()` на всю реплику: несколько предложений уходят
в модель одной строкой, а seq2seq-модель после первой точки выдаёт EOS и «съедает»
остальное. Наблюдение 28.11: ASR «Как круто! Всё отлично! У меня тут всё хорошо!» →
`¡Estoy bien!`. Лечим нарезкой на предложения и пакетным переводом с последующей
склейкой, плюс инвариант полноты в тестах и честная пометка «перевод частичный»,
если что-то всё же не доехало.

## Technical Context

**Language/Version**: Python 3.12 (движок и приложение), PySide6/QML для UI

**Primary Dependencies**: transformers + Marian/opus-mt семейство, faster-whisper
(ASR), torch 2.11 (CUDA), существующий `tools/glossary.py` для защиты терминов

**Storage**: файлы — `workspace/lines.json`, кэш переводов в памяти, HF-кэш моделей

**Testing**: `unittest` (`python -m unittest discover -s tests`), плюс новый набор
`tests/test_translation_completeness.py` на фикстурах без микрофона

**Target Platform**: Windows 10/11, GPU от 6 ГБ VRAM; движок работает в отдельном
процессе и общается с UI по JSON-строкам (stdin/stdout)

**Project Type**: desktop-app + отдельный процесс-движок

**Performance Goals**: первый звук не более +150 мс к текущим 66 мс на перевод
(SC-003); ASR 964 мс на 3.7 с речи не меняется

**Constraints**: без сети, без микрофона для проверки; лицензии Apache-2.0 по
умолчанию; кэш переводов не должен разрастаться

**Scale/Scope**: реплики 1–10 предложений, 1 игрок, один язык перевода за раз

## Constitution Check

| Принцип | Проверка |
|---|---|
| I. Движок едет с продуктом | Изменение только в `tools/live_translate.py`, новых зависимостей нет |
| II. Честные состояния | Частичный перевод получает явную пометку, а не тихую обрезку (FR-003) |
| III. Проверка фактом | Контрольный набор фикстур + замер до/после, числа в `CHANGELOG` |
| IV. Лицензии Apache-2.0 | Модели не меняются, веса не добавляются |
| V. Звук — контракт | Проверяется, что склейка предложений не дублирует и не режет озвучку |

Нарушений нет, Complexity Tracking не заполняется.

## Project Structure

### Documentation (this feature)

```text
specs/001-translation-completeness/
├── spec.md
├── plan.md            # этот файл
├── research.md        # причина и варианты лечения
├── quickstart.md      # как проверить одной командой
├── checklists/requirements.md
└── tasks.md           # /speckit.tasks
```

### Source Code (repository root)

```text
01-ПРОЕКТ/
├── tools/
│   ├── live_translate.py          # Engine.translate_text, Engine._run_chain
│   ├── glossary.py                # защита терминов (не ломать)
│   └── fixtures/
│       ├── outgoing_ru.wav        # уже есть: 3 предложения, 3.7 с
│       └── mt_cases.json          # НОВЫЙ: текст → ожидаемое число предложений
├── app/qtapp/
│   └── live_engine.py             # показывает пометку «перевод частичный»
└── tests/
    ├── test_mt_quality.py         # существующие проверки MT
    └── test_translation_completeness.py   # НОВЫЙ: инвариант полноты
```

**Structure Decision**: правка сосредоточена в `Engine._run_chain` и
`Engine.translate_text`; UI получает одно новое поле в событии `text`
(`partial`), поэтому QML правится минимально.

## Phase 0 — Research (итог в `research.md`)

- Гипотеза причины: один `generate()` на много предложений → EOS после первого.
- Проверка: прогнать `_run_chain` на трёх предложениях с `max_new_tokens=128`;
  посмотреть, сколько предложений возвращает модель; сравнить с подачей по одному.
- Альтернативы: (а) нарезка по предложениям и батч; (б) `min_new_tokens`/
  `no_repeat_ngram`; (в) перевод всей реплики как есть с большим лимитом токенов.
  Выбор — (а), потому что лимиты токенов уже увеличены и не помогли.

## Phase 1 — Design

- Нарезка: по `[.!?…]` с сохранением разделителя, слияние слишком коротких
  фрагментов (<3 слов), максимум 6 фрагментов на реплику.
- Перевод: один батч (`tok(list_of_sentences, padding=True)`), порядок сохраняется.
- Склейка: те же разделители, что и на входе; термины через `glossary.protect`
  на всю реплику до нарезки.
- Пометка частичности: если после склейки доля предложений < 90% — в событии
  `text` ставится `partial: true`, UI показывает «перевод частичный».
- Замер: `time.perf_counter` вокруг перевода, пишется в лог `[mt] ... ms`,
  отдаётся в событии как `tr_ms` (уже есть).

## Complexity Tracking

Не заполняется — нарушений конституции нет.
