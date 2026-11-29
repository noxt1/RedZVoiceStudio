# Tasks 002 — целостность исходящего перевода

`[x]` — выполнено и проверено. Каждый пункт с указанием доказательства.

## Нарезка

- [x] T001 Убрать склейку хвоста `_SPLIT_MAX_PARTS`; число предложений не
      ограничено. Доказательство: `test_counts_have_no_ceiling`
      (1, 3, 6, 7, 8, 10, 11, 20), `test_eleven_sentences_are_not_glued`.
- [x] T002 Латинские сокращения и инициалы не режут предложение.
      Доказательство: `test_latin_abbreviations`, `test_initials`,
      `test_city_abbreviation_and_decimal`.
- [x] T003 Парные кавычки удерживают предложение внутри.
      Доказательство: `test_nested_quotes`, `test_question_exclamation_pair`.
- [x] T004 Длинный текст без пунктуации — один сегмент.
      Доказательство: `test_long_text_without_punctuation`.

## Батчи и цепочка

- [x] T005 `MAX_BATCH_SIZE = 6` ограничивает вызов модели, не реплику.
      Доказательство: `test_eleven_sentences_are_batched_six_plus_five`
      (журнал вызовов `[6, 5]`), `test_twenty_sentences_use_four_batches`.
- [x] T006 Проверка `len(batch_decode) == len(input)` с явной ошибкой.
      Доказательство: `test_short_decode_is_explicit_not_silent_zip`,
      `test_single_string_error_is_loud`.
- [x] T007 Сбой батча не сдвигает соседние результаты.
      Доказательство: `test_batch_failure_does_not_shift_neighbours`.
- [x] T008 Двухступенчатая цепочка сохраняет порядок.
      Доказательство: `test_two_step_chain_preserves_order`.
- [x] T009 Совместимость одиночной строки (обратный перевод).
      Доказательство: `test_single_string_call_stays_string`,
      `tests/test_mt_quality.py`, `tools/check_reverse_quality.py` без правок.

## partial и кэш

- [x] T010 `partial` с `translated/total/failed_indices/reason`.
      Доказательство: `test_empty_segment_reports_index`,
      `test_missing_tail_reported`, `test_error_clears_stale_flag_and_marks_failure`.
- [x] T011 Пометка сбрасывается на пустом входе, ошибке и новой реплике.
      Доказательство: `test_empty_input_clears_stale_flag`,
      `test_full_cache_hit_clears_previous_partial`.
- [x] T012 Единая LRU-запись `(text, meta)`; частичное кэшируется как частичное.
      Доказательство: `test_partial_is_not_cached_as_full`,
      `test_eviction_keeps_text_and_flag_together`,
      `test_language_is_part_of_key`.
- [x] T013 Намеренные повторы не удаляются.
      Доказательство: `test_intentional_repeats_are_kept`,
      `test_repeated_source_sentences_both_translated`.

## Глоссарий

- [x] T014 Защита до нарезки, восстановление после склейки, несколько
      терминов в разных сегментах, метки не протекают.
      Доказательство: `GlossaryIntegrationTest` (2 теста на реальном
      `glossary.Glossary`).

## UI

- [x] T015 Проброс `translated`/`total` в событие `text`, клиент, Qt-мост и
      строку «переведено N из M». Проверено offscreen-загрузкой QML
      (`test_launch.py`); глазами не смотрелось.

## Фикстуры и замеры

- [x] T016 Пересчитать `expected_sentences`: фактическая сумма — 28, а не 29
      и не 30. Доказательство: `FixtureTest` сверяет каждую запись с
      `split_sentences` и итог 28.
- [x] T017 10 измерений MT на прогретой модели с очищенным кэшем:
      RU→ES медиана 87,4 мс / p95 89,1; RU→EN 94,4 / 97,4; 11 предложений
      348,8 / 353,6. Бюджет 238 мс соблюдён для обычной реплики.
- [x] T018 Базовый WAV в окружении движка: ASR 661 мс, MT 125 мс, 3/3,
      `partial=False`.
- [x] T019 Model-backed набор на реальных opus-mt: 10/10 записей ≥ 90 %,
      тест перестал пропускаться (исправлена загрузка без meta-тензоров).
