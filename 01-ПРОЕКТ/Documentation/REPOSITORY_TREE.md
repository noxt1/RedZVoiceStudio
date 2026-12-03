# Полное дерево репозитория

Сгенерировано `tools/repo_tree.py` по `git ls-files` (ветка `fix/cr5-translation-tts-state-2026-12-03`, файлов: 554).
Не отслеживаемые Git артефакты (сборки, движок, комплекты, модели) в
дерево не входят — их состав описан отдельной таблицей.

## Назначение каталогов

| Каталог | Назначение |
|---|---|
| `/` | корень репозитория: README, AGENTS.md, .gitignore, CI-воркфлоу |
| `.specify` | рабочая среда спецификаций: шаблоны, скрипты, конституция |
| `01-ПРОЕКТ` | рабочий проект: код, тесты, документация, ресурсы |
| `01-ПРОЕКТ/Documentation` | документация: индекс, состояние, архитектура, планы, лицензии |
| `01-ПРОЕКТ/app` | исходники приложения (Qt/QML UI, аудио, пути, хоткеи, сборка) |
| `01-ПРОЕКТ/beta_installer` | установщик для бета-тестеров (прежняя схема поставки) |
| `01-ПРОЕКТ/html` | страница UI ресурса RedM |
| `01-ПРОЕКТ/player` | веб-плеер ресурса RedM |
| `01-ПРОЕКТ/tests` | unittest-набор (503 теста) |
| `01-ПРОЕКТ/tools` | движок перевода, CLI, сборка, упаковка, проверки |
| `01-ПРОЕКТ/voices` | голосовые подсказки и уведомления о сторонних компонентах |
| `01-ПРОЕКТ/Documentation/ARCHIVE` | архив документов, заменённых актуальными (остаётся в Git) |
| `01-ПРОЕКТ/Documentation/AUDIT` | аудит 01.12.2026: технический и лицензионный разбор |
| `01-ПРОЕКТ/Documentation/INVESTIGATIONS` | расследования по аудио и задержкам с замерами |
| `01-ПРОЕКТ/Documentation/LEGAL` | лицензионное досье: модели, зависимости, Qt, VB-CABLE, SBOM |
| `01-ПРОЕКТ/app/qtapp` | Qt-интерфейс: контроллеры, модели QML, мост к движку |
| `01-ПРОЕКТ/app/ui` | Legacy Tk-интерфейс (--ui-old, не развивается) |
| `01-ПРОЕКТ/tools/archive` | одноразовые скрипты прошлых расследований (в бандл не входят) |
| `01-ПРОЕКТ/tools/fixtures` | тестовые данные (примеры фраз, эталонный wav) |
| `01-ПРОЕКТ/tools/installer` | GUI-установщик (Setup.exe) и его страницы |
| `01-ПРОЕКТ/voices/prompts` | готовые wav-подсказки интонации + манифест |
| `01-ПРОЕКТ/app/qtapp/qml` | QML-корень: main.qml, компоненты, страницы |
| `01-ПРОЕКТ/tools/installer/pages` | страницы мастера установки |
| `01-ПРОЕКТ/app/qtapp/qml/Auraloom` | дизайн-система: переиспользуемые QML-компоненты |
| `01-ПРОЕКТ/app/qtapp/qml/icons` | SVG-иконки интерфейса |
| `01-ПРОЕКТ/app/qtapp/qml/pages` | экраны: Главная, Голос, Модели, История, Настройки, Мастер |

## Артефакты вне Git

| Путь | Что это |
|---|---|
| `02-АРХИВ/Auraloom-previous/engine/` | действующий движок: 5 815 351 057 Б, 55 558 файлов; цель junction из `03-ТЕСТОВЫЙ-EXE/Auraloom/engine` |
| `03-ТЕСТОВЫЙ-EXE/Auraloom/` | рабочий ONEDIR-бандл RC3 (PREVIOUS) + junction `engine/` |
| `04-СБОРКИ-ДЛЯ-ТЕСТЕРОВ/` | пустой каталог под staging-сборки; готовые версии живут в `05-` |
| `05-КОМПЛЕКТ-ДЛЯ-ТЕСТЕРОВ/Auraloom-Test-2026.12.02/` | комплект RC4, передан тестеру (CURRENT, заморожен до T-01/T-02): `Auraloom-Setup.exe` + `payload/{app.zip,engine.zip,manifest.json}` |
| `05-КОМПЛЕКТ-ДЛЯ-ТЕСТЕРОВ/{Auraloom-Current,Auraloom-Previous,.Auraloom-staging}` | слоты политики хранения (`Documentation/BUILD_RETENTION.md`); появляются после первой ротации |
| `02-АРХИВ/` | каталог исключён из Git: `research/`, `prototypes/`, общий движок |
| `%LOCALAPPDATA%\Auraloom\` | пользовательские данные: `workspace/` (настройки, профили, история, логи), `engine/`, `models/` |

## Дерево

```
  .gitignore
  AGENTS.md
  README.md

.specify/
    .gitignore
    init-options.json
    integration.json

01-ПРОЕКТ/
    AUDIT.md
    README.md
    TESTING.md
    client.lua
    config.lua
    fxmanifest.lua
    glossary.json
    keybinds.lua
    lines.json
    requirements-app.txt
    requirements-engine.txt
    server.lua

.agents/commands/
    speckit.analyze.md
    speckit.checklist.md
    speckit.clarify.md
    speckit.constitution.md
    speckit.converge.md
    speckit.implement.md
    speckit.plan.md
    speckit.specify.md
    speckit.tasks.md

.github/workflows/
    development-ci.yml
    release-gate.yml

.specify/integrations/
    generic.manifest.json
    speckit.manifest.json

.specify/memory/
    .constitution-template.json
    constitution.md

.specify/templates/
    checklist-template.md
    constitution-template.md
    plan-template.md
    spec-template.md
    tasks-template.md

.specify/workflows/
    workflow-registry.json

01-ПРОЕКТ/Documentation/
    AI_HANDOFF.md
    ARCHITECTURE.md
    AUDIT_2026-11-19.md
    BETA_INSTALLER.md
    BUILD_RETENTION.md
    CHANGELOG.md
    FEATURE_PARITY.md
    MANUAL_RESULTS.md
    MANUAL_TEST.md
    PRODUCT_SPECIFICATION.md
    QA_TEST_BUILD.md
    RC3_BUILD_REPORT.md
    README.md
    RELIABILITY_2026-11-29.md
    REPOSITORY_TREE.md
    ROADMAP.md
    TEST_PLAN.md
    TTS_ENGINES.md
    UI_REDESIGN.md

01-ПРОЕКТ/LICENSES/
    GPL-3.0.txt
    LGPL-3.0.txt
    README.md

01-ПРОЕКТ/app/
    acoustic.py
    audiodev.py
    auraloom.spec
    auraloom_legacy.spec
    auraloom_qa.spec
    auraloom_steam.spec
    auraloom_ui_preview_qa.spec
    branding.py
    cable.py
    default_mic.py
    hotkeys.py
    incoming_tts.py
    legacy_entry.py
    live_client.py
    live_tab.py
    logpanel.py
    mic_bridge.py
    preflight.py
    prompt_library.py
    reports.py
    scrollframe.py
    steam_release.flag
    studio.ico
    studio.png
    studio_core.py
    studio_paths.py
    translate.py
    voice_prompts.py
    voice_studio.py
    voice_takes.py
    wasapi_loopback.py

01-ПРОЕКТ/beta_installer/
    BETA_TEST_PLAN_RU.md
    CHANGELOG_BETA_RU.md
    README_BETA.txt
    README_BETA_RU.md
    setup_beta.py
    uninstall.py

01-ПРОЕКТ/html/
    index.html

01-ПРОЕКТ/installers/
    README.md

01-ПРОЕКТ/player/
    index.html

01-ПРОЕКТ/tests/
    qml_hotkeys_shots.py
    qml_rc3_shots.py
    test_audio_limiter.py
    test_audio_pipeline_rc3.py
    test_bridge_monitor.py
    test_build_kit_reuse.py
    test_build_retention.py
    test_cr5_regressions.py
    test_denoise.py
    test_denoise_bench.py
    test_devices_clean.py
    test_distribution_gate.py
    test_duck_states.py
    test_history_store.py
    test_hotkeys_pref.py
    test_incoming_capture.py
    test_incoming_flag_rc3.py
    test_incoming_prosody.py
    test_lang_chain.py
    test_latency_and_stop.py
    test_live_path.py
    test_mic_level.py
    test_model_download.py
    test_model_manager.py
    test_model_manager_offline.py
    test_model_manager_states.py
    test_mt_cache_glossary.py
    test_mt_quality.py
    test_mute_and_lang.py
    test_pack_progress.py
    test_peer_incoming_qt.py
    test_peer_lang_policy.py
    test_phrase_context.py
    test_preflight.py
    test_profile_build.py
    test_protocol_report.py
    test_realtime_pipeline.py
    test_release_gate.py
    test_report.py
    test_segment_length.py
    test_setup_services.py
    test_streaming.py
    test_take_list_model.py
    test_translation_completeness.py
    test_tts_backends.py
    test_tts_selection.py
    test_voice_navigation.py
    test_voice_recording.py
    test_voice_sessions.py

01-ПРОЕКТ/tools/
    README.md
    ab_reference.py
    audio_post.py
    bench_live.py
    bench_outgoing.py
    bench_swap_latency.py
    build_installer.py
    build_kit.py
    build_retention.py
    calibrate_similarity.py
    check_accuracy_ru.py
    check_bridge.py
    check_cable_installed.py
    check_cable_sources.py
    check_distribution.py
    check_encoding.py
    check_engine_licenses.py
    check_join_window.py
    check_legacy.py
    check_mic_gain.py
    check_new_ui.py
    check_overlay_integration.py
    check_overlay_two.py
    check_parity_offline.py
    check_phrase_split.py
    check_prompt_audio.py
    check_quality.py
    check_resample_quality.py
    check_reverse_quality.py
    check_rules.py
    check_shot.py
    check_sync.py
    check_vault.py
    check_vram.py
    check_xtts.py
    ci_release_gate.py
    click_installer.py
    click_voice_all.py
    clone_matrix_test.py
    compare_expressiveness.py
    denoise_bench.py
    diag_devices.py
    diag_vad_level.py
    download_model.py
    fetch_xtts.py
    find_cable_installer.py
    find_cable_mirrors.py
    find_record_mic.py
    first_run_smoke.py
    fix_structure.py
    gen_icons.py
    glossary.py
    history_shot.py
    kit_smoke.py
    legal_report.py
    length_scales.json
    link_vault_index.py
    live_path_check.py
    live_translate.py
    measure_own_voice.py
    measure_prosody.py
    measure_tts.py
    model_discovery.py
    model_registry.py
    moss_tts_worker.py
    mt_licenses.json
    nav_key_check.py
    overlay_win.py
    pack_kit_zip.py
    pack_zip.py
    pick_phrasing.py
    preflight.py
    probe_capture.py
    probe_devices.py
    probe_hotkey.py
    probe_hotkey2.py
    probe_mic.py
    probe_partial.py
    probe_peek.py
    prosody.py
    qt_modules.py
    quality_sweep.py
    record_reference.py
    release_policy.py
    repo_tree.py
    run_tests.py
    selftest.py
    setup_env.ps1
    shot.py
    shot_pages.py
    shot_qt.py
    shot_scrolled.py
    shot_voices.py
    soak_live.py
    steam_package.py
    switch_tab.py
    sync_assets.py
    sync_player.py
    synthesize.py
    test_acoustic.py
    test_bridge_with_mic.py
    test_c72_features.py
    test_c73_features.py
    test_clone_new_ui.py
    test_cont_flow.py
    test_continuous.py
    test_gui_flow.py
    test_hold_button.py
    test_hotkey_dispatch.py
    test_hotkey_e2e.py
    test_hotkeys.py
    test_interactions.py
    test_langs.py
    test_live_src.py
    test_live_ui.py
    test_mic_bridge.py
    test_peer_capture.py
    test_phrase_flow.py
    test_qml_render.py
    test_stereo_mix.py
    test_studio_logic.py
    test_swap_latency.py
    test_tempo.py
    test_tree_style.py
    tts_backends.py
    view_tab.py
    voice_everything.py
    voice_lang.py
    voice_post.py
    voice_scanner.py
    voice_similarity.py
    voice_tone.py
    western_style.py
    xtts_clone.py

01-ПРОЕКТ/voices/
    THIRD-PARTY-NOTICES.md

02-АРХИВ/prototypes/
    Auraloom_UI_Prototype.zip
    README.md

02-АРХИВ/research/
    bench_ab_voice.py
    bench_asr_models.py
    bench_chunk.py
    bench_chunk_liveliness.py
    bench_contour.py
    bench_end_to_end.py
    bench_expressive_pick.py
    bench_int8_quality.py
    bench_lighten.py
    bench_liveliness.py
    bench_liveliness2.py
    bench_load.py
    bench_local_translate.py
    bench_optimization.py
    bench_pipeline.py
    bench_punctuation.py
    bench_reference_short.py
    bench_reference_tone.py
    bench_resources.py
    bench_short_phrases.py
    bench_translate.py
    bench_voice_post.py
    bench_vram_parts.py
    bench_xtts_stream.py
    diag_short.py
    diag_silence.py
    test_cable_route.py
    test_lang_switch.py
    test_live_engine.py
    test_live_voice.py
    test_mic.py
    test_silence_guard.py
    test_voice_tone.py
    ОТЧЁТ-ЖИВОЙ-ПЕРЕВОД.md

specs/001-translation-completeness/
    plan.md
    quickstart.md
    research.md
    spec.md
    tasks.md

specs/002-translation-integrity/
    plan.md
    spec.md
    tasks.md

specs/003-voice-sample-recording/
    spec.md
    tasks.md

specs/004-audio-capture-reliability/
    spec.md
    tasks.md

specs/005-reproducible-tester-installer/
    spec.md
    tasks.md

specs/006-clean-profile/
    spec.md
    tasks.md

specs/007-preflight-diagnostics/
    spec.md
    tasks.md

specs/008-release-readiness/
    spec.md
    tasks.md

.specify/scripts/powershell/
    check-prerequisites.ps1
    common.ps1
    create-new-feature.ps1
    markdown_sections.py
    resolve-template.ps1
    setup-plan.ps1
    setup-tasks.ps1

.specify/workflows/speckit/
    workflow.yml

01-ПРОЕКТ/Documentation/ARCHIVE/
    AUDIT_LEGACY_2026-11-22.md
    AURALOOM_ARCHIVE_INDEX.md
    AURALOOM_ARCHIVE_MANIFEST_2026-12-03.csv
    HANDOFF_2026-11-18.md
    RC2_BUILD_REPORT.md
    README.md

01-ПРОЕКТ/Documentation/AUDIT/
    AURALOOM_BUILD_RETENTION_2026-12-03.md
    AURALOOM_CR5_RELEASE_HANDOFF_2026-12-03.md
    AURALOOM_DOCS_AND_VOICE_LICENSE_AUDIT_2026-12-02.md
    AURALOOM_FULL_AUDIT_HANDOFF_2026-12-01.md
    AURALOOM_FULL_AUDIT_HANDOFF_2026-12-02.md
    AURALOOM_RC4_1_RELEASE_HANDOFF_2026-12-03.md
    AURALOOM_REPOSITORY_CLEANUP_REPORT_2026-12-03.md
    AURALOOM_TESTING_RELEASE_HANDOFF_2026-12-02.md
    AURALOOM_VOICE_PROMPTS_DISTRIBUTION_AUDIT_2026-12-02.md
    AURALOOM_WORKSPACE_SIZE_AUDIT_2026-12-03.md

01-ПРОЕКТ/Documentation/INVESTIGATIONS/
    MICROPHONE_INPUT_QUALITY.md
    NOISE_SUPPRESSION_RC3.md
    OUTGOING_BASELINE.json
    OUTGOING_BASELINE_2026-11-27.md
    TTS_BENCHMARK_2026-11-24.md

01-ПРОЕКТ/Documentation/LEGAL/
    AUDIO_DRIVER_LICENSES.md
    DISTRIBUTION_COMPLIANCE.md
    LICENSE_DECISIONS.md
    LICENSE_MATRIX.csv
    LICENSE_MATRIX.json
    MODEL_LICENSES.md
    README.md
    SBOM.spdx.json
    SOFTWARE_DEPENDENCIES.md
    THIRD_PARTY_NOTICES.md

01-ПРОЕКТ/Documentation/TESTING/
    AURALOOM_EXTERNAL_TESTING_CHECKLIST.md
    AURALOOM_TESTER_QUICK_START.md
    AURALOOM_TEST_REPORT_TEMPLATE.md

01-ПРОЕКТ/app/qtapp/
    __init__.py
    app_state.py
    audio_diag.py
    diag_qml.py
    licensing.py
    live_engine.py
    main.py
    models.py
    takes_model.py
    test_launch.py
    voice_controller.py

01-ПРОЕКТ/app/ui/
    __init__.py
    audio_play.py
    dark_table.py
    glass_card.py
    history.py
    home.py
    main_window.py
    navigation.py
    proto_main.py
    settings.py
    sidebar.py
    splash.py
    status_panel.py
    theme.py
    voices.py

01-ПРОЕКТ/tools/archive/
    diag_acoustic.py
    diag_acoustic2.py
    diag_analyze_take.py
    diag_best_rate.py
    diag_compare_rates.py
    diag_default_device.py
    diag_exact_rate.py
    diag_hold.py
    diag_hotkey_race.py
    diag_mic_combo.py
    diag_mic_rate.py
    diag_mic_read.py
    diag_overlay.py
    diag_pages.py
    diag_record_fixed.py
    diag_record_once.py
    diag_record_rate.py
    diag_stream_rate.py
    diag_take_content.py
    diagnose_clip_duration.py
    diagnose_clone_identity.py
    diagnose_intelligibility.py
    diagnose_postprocess.py
    diagnose_xtts.py
    megrel_style.py
    patch_bridge_mic.py
    patch_bridge_rate.py
    patch_button_steps.py
    patch_clean_progress.py
    patch_diag_button.py
    patch_expressiveness.py
    patch_expressiveness_ui.py
    patch_guide.py
    patch_job_robust.py
    patch_job_steps.py
    patch_mic_pick.py
    patch_panel_heartbeat.py
    patch_prosody_numpy.py
    patch_rates.py
    patch_remember_mic.py
    patch_stall_report.py
    patch_task_panel.py
    repro_frozen.py
    repro_gui.py
    repro_voice_all.py

01-ПРОЕКТ/tools/fixtures/
    mt_cases.json
    outgoing_ru.wav

01-ПРОЕКТ/tools/installer/
    __init__.py
    cli.py
    detection.py
    install.py
    main.py
    payload.py
    shortcuts.py
    theme.py
    wizard.py

01-ПРОЕКТ/voices/prompts/
    manifest.json

specs/001-translation-completeness/checklists/
    requirements.md

01-ПРОЕКТ/app/qtapp/qml/
    Toast.qml
    main.qml
    shot_main.qml

01-ПРОЕКТ/tools/installer/pages/
    __init__.py
    base.py
    detect.py
    finish.py
    location.py
    options.py
    progress.py
    welcome.py

01-ПРОЕКТ/app/qtapp/qml/Auraloom/
    AppButton.qml
    AppCard.qml
    AppCombo.qml
    AppField.qml
    AppIconButton.qml
    AppSlider.qml
    AppSwitch.qml
    AppTab.qml
    AppTabs.qml
    Card.qml
    Divider.qml
    EngineBadge.qml
    FlatBorder.qml
    Glow.qml
    HeroBanner.qml
    Icon.qml
    LangCombo.qml
    LevelMeter.qml
    LogoMark.qml
    MicOrb.qml
    ModeSegment.qml
    NeonWave.qml
    PageHeader.qml
    PageTitle.qml
    Panel.qml
    SectionTitle.qml
    SideNav.qml
    SideNavEntry.qml
    StatSpark.qml
    StatusBar.qml
    StatusPill.qml
    StepProgress.qml
    Theme.qml
    WaveBars.qml
    WaveformVisualizer.qml
    qmldir

01-ПРОЕКТ/app/qtapp/qml/icons/
    arrow-down.svg
    arrow-right.svg
    bolt.svg
    check.svg
    chevron-down.svg
    chevron-right.svg
    close.svg
    compare.svg
    copy.svg
    cpu.svg
    folder.svg
    history.svg
    home.svg
    info.svg
    keyboard.svg
    layers.svg
    mic.svg
    pause.svg
    play.svg
    plug.svg
    record.svg
    refresh.svg
    settings.svg
    sparkles.svg
    star.svg
    stop.svg
    translate.svg
    trash.svg
    volume.svg
    warning.svg
    wave.svg

01-ПРОЕКТ/app/qtapp/qml/pages/
    DiscordHelpWindow.qml
    HistoryPage.qml
    HomePage.qml
    LivePage.qml
    ModelsPage.qml
    PhrasesPage.qml
    SettingsPage.qml
    SetupWizard.qml
    VoicesPage.qml
```

## Где что искать

| Задача | Файл |
|---|---|
| Точка входа приложения | `01-ПРОЕКТ/app/voice_studio.py` |
| Qt-интерфейс | `01-ПРОЕКТ/app/qtapp/main.py`, `app/qtapp/qml/main.qml` |
| Логика живого перевода | `01-ПРОЕКТ/app/qtapp/live_engine.py` |
| Движок (ASR → MT → TTS) | `01-ПРОЕКТ/tools/live_translate.py` |
| TTS-движки и их лицензии | `01-ПРОЕКТ/tools/tts_backends.py` |
| Каталог моделей и лицензии MT | `01-ПРОЕКТ/tools/model_registry.py`, `tools/mt_licenses.json` |
| Политика доступа к XTTS (CPML) | `01-ПРОЕКТ/tools/release_policy.py` |
| Сборка ONEDIR и фильтр Qt | `01-ПРОЕКТ/app/auraloom_qa.spec`, `tools/qt_modules.py` |
| Сборка комплекта для тестера | `01-ПРОЕКТ/tools/build_kit.py`, `tools/kit_smoke.py` |
| Политика хранения сборок | `01-ПРОЕКТ/tools/build_retention.py`, `Documentation/BUILD_RETENTION.md` |
| Проверка лицензий движка | `01-ПРОЕКТ/tools/check_engine_licenses.py` |
| Генератор матрицы и SBOM | `01-ПРОЕКТ/tools/legal_report.py` |
| Генератор этого дерева | `01-ПРОЕКТ/tools/repo_tree.py` |
| Версии зависимостей | `01-ПРОЕКТ/requirements-app.txt`, `requirements-engine.txt` |
| Лицензионные документы | `01-ПРОЕКТ/Documentation/LEGAL/` |
| Аудит 01.12.2026 | `01-ПРОЕКТ/Documentation/AUDIT/` |
| Правила для агентов | `AGENTS.md` |
