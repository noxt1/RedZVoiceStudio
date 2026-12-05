# Test Coverage Status — Auraloom

Дата: 2026-12-05.

## Исполнение

- Команда: `python -m unittest discover -s tests -q`
- Результат: **732 теста, OK, 1 skip**, 22.9 с.
- `compileall -q app tools tests`: PASS.

## Инвентаризация (по группам)

- core / pipeline: `test_realtime_pipeline`, `test_streaming`, `test_translation_completeness`, `test_segment_length`, `test_phrase_context`.
- UI / QML: `test_voice_navigation`, `test_peer_incoming_qt`, `test_hotkeys_pref`, `test_duck_states`, `test_mute_and_lang`.
- model tests: `test_model_download`, `test_model_manager`, `test_model_manager_offline`, `test_model_manager_states`, `test_take_list_model`.
- packaging: `test_packaging_rules`, `test_build_kit_reuse`, `test_build_retention`, `test_profile_build`.
- installer: `test_setup_services`.
- Release Gate: `test_release_gate`, `test_gate_adversarial`, `test_commercial_profile`, `test_distribution_gate`.
- privacy: `test_privacy_allowlist`.
- diagnostics: `test_diagnostics`, `test_report`, `test_report_export_subprocess`, `test_protocol_report`.
- IPC: `test_bridge_monitor`, `test_engine_monitor`.
- audio: `test_audio_limiter`, `test_audio_pipeline_rc3`, `test_denoise`, `test_incoming_capture`, `test_incoming_prosody`, `test_mic_level`.
- Windows-specific: `test_spm_unicode_path`, `test_temp_cleanup`.

## Пропуски

- 1 skip (условие запуска: отсутствие опционального компонента/среды; точная причина — в выводе unittest). Не считается провалом.

## Требуют GPU / модели / железо

- `test_mt_quality`, `test_tts_backends`, `test_tts_selection` — требуют установленного движка и моделей; в CI могут быть skip.
- `test_model_download` — требует сеть.
- Аудио-тесты с реальным устройством — не автоматизированы (MANUAL_TEST.md).

## Заглушки

- MT-цепочки в части тестов используют mock-эффекты; реальное поведение проверяется `test_mt_chain_integrity`.
- `test_build_retention` использует заглушку `build_payload` с параметром `edition` (Sprint 9).

## Не проверяют реальное поведение

- Тесты Gate проверяют функции на синтетических профилях, а не фактическую сборочную цепочку (ограничение зафиксировано в Sprint 8).
- UI не проверяется автоматически (offscreen-рендер, не клики).
