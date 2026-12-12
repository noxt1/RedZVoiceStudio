"""Единые правила состава дистрибутива Auraloom (Sprint 11).

Один источник истины для трёх мест, которые раньше включали файлы «как есть»:

* `app/auraloom_qa.spec` — что из `tools/` попадает в PyInstaller `datas`;
* `tools/build_kit.zip_tree` — что попадает в `payload/engine.zip`;
* `tools/build_installer.materialize_engine` — что попадает в SFX.

Правило простое: **включается только то, что перечислено явно; исключается
только то, что доказанно не нужно в рантайме.** Если файл не подпадает ни под
allowlist, ни под правило исключения, он остаётся в дистрибутиве — потерять
рабочий компонент хуже, чем оставить лишний.

Почему такие правила:

* `APP_TOOL_FILES` — статическая замыкающая зависимость runtime-модулей
  `tools/` от `live_translate.py`, `release_policy.py` и `voice_lang.py`
  (см. `Documentation/AUDIT/SPRINT_11_PACKAGING_CLEANUP/SPRINT_11_REPORT.md`).
  Всё остальное в `tools/` — сборка, бенчмарки, проверки и тесты; в приложении
  они не вызываются. `tools/fixtures/` — данные тестов, включая WAV, снятый с
  XTTS (CPML), поэтому он не должен попадать в поставку.
* Каталоги `tests`, `test_data`, `testdata`, `sample_data`, `__pycache__` и
  кэши — тестовые данные сторонних пакетов и мусор сборки. Список измерен в
  Спринте 10: 9 814 файлов / 187 МБ в `engine.zip` были именно такими данными.
* `python/Doc`, `python/include`, `python/libs`, `python/Lib/test` — документация
  и файлы разработки самого Python; интерпретатор их не читает.
* `.h/.hpp/.c/.cpp/.lib/.exp/.a/.pdb/.pyi/.whl/.egg` — файлы компиляции,
  отладочные символы, заголовки C/C++ и стабы типов. В запуске не участвуют.
* `.pyc` исключается только если рядом есть исходник `.py`; «скомпилированный
  без исходника» пакет сохраняется, иначе он перестанет импортироваться.

Чего здесь намеренно **нет**: глобальных правил по именам `doc`, `docs`,
`datasets`, `examples`, `libs`, `include`, `testing`. Такие каталоги встречаются
как настоящие пакеты (`torch/testing`, `datasets`), и исключение по имени
сломало бы импорт. Они перечислены точечными путями в
`ENGINE_SKIP_PREFIXES`.
"""

from __future__ import annotations

import os

# --- app: что из tools/ нужно работающему приложению ----------------------
# Статическое замыкание импортов live_translate.py (запускается отдельным
# процессом из рабочей папки), release_policy.py (импортируется из
# qtapp/licensing.py) и voice_lang.py (studio_core -> tool_path).
# Component Lifecycle (installer/lifecycle_adapter -> component_orchestrator)
# добавляет component_* и update_journal.py; component_runtime.py импортирует
# packaging_rules для набора файлов движка (ENGINE_REQUIRED/iter_engine_files),
# поэтому packaging_rules.py тоже обязан быть в поставке.
APP_TOOL_FILES = (
    "audio_post.py",
    "component_compatibility.py",
    "component_contracts.py",
    "component_health.py",
    "component_manager.py",
    "component_orchestrator.py",
    "component_rollback.py",
    "component_runtime.py",
    "diagnostics_core.py",
    "download_model.py",
    "glossary.py",
    "live_translate.py",
    "model_discovery.py",
    "model_registry.py",
    "packaging_rules.py",
    "prosody.py",
    "release_policy.py",
    # M3-планировщик синтеза: live_translate импортирует его жёстко
    # (NA-01). Без файла движок обязан падать при старте, а не уходить
    # в inline-синтез, который блокирует IPC-план управления (D-31).
    "stream_component_loader.py",
    "streaming_engine_integration.py",
    "streaming_engine_smoke.py",
    "streaming_host.py",
    "synth_scheduler.py",
    "tts_backends.py",
    # освобождение глобальных кэшей TTS-моделей при выгрузке (память)
    "tts_memory.py",
    "update_journal.py",
    "voice_lang.py",
    "voice_post.py",
    "voice_tone.py",
    "western_style.py",
    "xtts_clone.py",
)

# Пакеты tools/, нужные работающему приложению целиком (только .py).
# `zonos_prefix` импортируется `tts_backends` для Prefix Streaming Zonos;
# без него режим prefix молча недоступен в поставке.
APP_TOOL_PACKAGES = ("zonos_prefix",)

# Запрещённое к поставке содержимое tools/ (данные тестов, включая WAV от XTTS).
APP_TOOL_BLOCKED_PREFIXES = ("fixtures/",)

# --- engine: что доказанно не нужно в рантайме ----------------------------
ENGINE_SKIP_DIR_NAMES = frozenset({
    "__pycache__",
    "tests",
    "test_data",
    "testdata",
    "sample_data",
    ".pytest_cache",
    "__pytest_cache",
    ".mypy_cache",
    ".cache",
    ".git",
    ".github",
    "htmlcov",
})

# Точечные пути: имена каталогов слишком общие, чтобы исключать их глобально.
ENGINE_SKIP_PREFIXES = (
    "python/Lib/test/",
    "python/Doc/",
    "python/include/",
    "python/libs/",
    "Lib/site-packages/joblib/test/",
    "Lib/site-packages/onnxruntime/datasets/",
    "Lib/site-packages/pkg_resources/tests/",
    "Lib/site-packages/gradio/media_assets/",
    "Lib/site-packages/TTS/vocoder/pqmf_output.wav",
)

ENGINE_SKIP_EXTENSIONS = frozenset({
    ".pyc", ".pyo",          # байткод — только без исходника (см. ниже)
    ".h", ".hpp", ".c", ".cpp", ".hxx",   # исходники C/C++
    ".lib", ".exp", ".a",    # библиотеки компоновки
    ".pdb",                  # отладочные символы
    ".whl", ".egg",          # архивы пакетов внутри окружения
})

# `.pyi` НЕ исключаются: librosa через lazy_loader читает `__init__.pyi`
# и падает с «Cannot load imports from non-existent stub». Проверено
# импортом движка после фильтрации (Sprint 11). Пакетная выгода 7 МБ
# не стоит сломанного ASR-стека.

# Файлы, без которых движок заведомо не работает. Проверяются после сборки и
# в тестах: правило, случайно выкинувшее один из них, должно падать, а не
# молча ломать ASR/MT/TTS.
ENGINE_REQUIRED = (
    "python/python.exe",
    "python/python312.dll",
    "python/DLLs/_ssl.pyd",
    "python/Lib/os.py",
    "python/Lib/json/__init__.py",
    "Lib/site-packages/torch/__init__.py",
    "Lib/site-packages/torchaudio/__init__.py",
    "Lib/site-packages/transformers/__init__.py",
    "Lib/site-packages/tokenizers/__init__.py",
    "Lib/site-packages/sentencepiece/__init__.py",
    "Lib/site-packages/onnxruntime/__init__.py",
    "Lib/site-packages/faster_whisper/vad.py",
    "Lib/site-packages/faster_whisper/assets/silero_vad_v6.onnx",
    "Lib/site-packages/TTS/api.py",
    "Lib/site-packages/qwen_tts/core/tokenizer_25hz/vq/assets/mel_filters.npz",
    "Lib/site-packages/librosa/core/intervals.msgpack",
    "Lib/site-packages/librosa/__init__.pyi",
    "Lib/site-packages/matplotlib/mpl-data/fonts/ttf/DejaVuSans.ttf",
    "Lib/site-packages/numpy/__init__.py",
    "Lib/site-packages/scipy/__init__.py",
    "Lib/site-packages/ctranslate2/__init__.py",
    "Lib/site-packages/av/__init__.py",
)


def app_tool_files(root: str) -> list[tuple[str, str]]:
    """Пары `(файл, каталог-назначение)` для PyInstaller datas.

    Только allowlist, без обхода каталога: тестовая фикстура не может попасть
    в поставку, даже если её положат в `tools/` рядом.
    """
    tools_dir = os.path.join(root, "tools")
    files: list[tuple[str, str]] = []
    for name in APP_TOOL_FILES:
        full = os.path.join(tools_dir, name)
        if os.path.isfile(full):
            files.append((full, "tools"))
    for package in APP_TOOL_PACKAGES:
        package_dir = os.path.join(tools_dir, package)
        if not os.path.isdir(package_dir):
            continue
        for base, dirs, names in os.walk(package_dir):
            dirs[:] = sorted(d for d in dirs if d != "__pycache__")
            for name in sorted(names):
                if not name.endswith(".py"):
                    continue
                full = os.path.join(base, name)
                rel = os.path.relpath(base, tools_dir).replace(os.sep, "/")
                files.append((full, os.path.join("tools", rel)))
    return files


def app_tool_missing(root: str) -> list[str]:
    """Какие runtime-модули tools/ отсутствуют в исходниках (для сборки)."""
    tools_dir = os.path.join(root, "tools")
    missing = [name for name in APP_TOOL_FILES
               if not os.path.isfile(os.path.join(tools_dir, name))]
    for package in APP_TOOL_PACKAGES:
        if not os.path.isfile(os.path.join(tools_dir, package,
                                          "__init__.py")):
            missing.append(package + "/__init__.py")
    return missing


def engine_skip_reason(rel: str, engine_root: str = "") -> str:
    """Причина исключения файла из engine.zip или пустая строка.

    `rel` — путь относительно корня движка, с прямыми слэшами.
    """
    rel = rel.replace("\\", "/").lstrip("./ ")
    if not rel:
        return ""
    parts = rel.split("/")
    for part in parts[:-1]:
        if part in ENGINE_SKIP_DIR_NAMES:
            return f"dir:{part}"
    # Два раскладки движка: site-packages лежит в `Lib/` (venv) и встречается
    # в `python/Lib/` (portable). Сверяем префиксы в обоих вариантах.
    probe = rel[len("python/"):] if rel.startswith("python/") else rel
    for prefix in ENGINE_SKIP_PREFIXES:
        if rel.startswith(prefix) or probe.startswith(prefix):
            return "path:" + prefix.rstrip("/")
    name = parts[-1]
    ext = os.path.splitext(name)[1].lower()
    if ext in ENGINE_SKIP_EXTENSIONS:
        if ext in (".pyc", ".pyo"):
            # Байткод без исходника оставляем: пакет может поставляться
            # только скомпилированным.
            source = rel[: -len(ext)] + ".py"
            if engine_root and os.path.isfile(
                    os.path.join(engine_root, source.replace("/", os.sep))):
                return "pyc-with-source"
            return ""
        return "ext:" + ext
    return ""


def iter_engine_files(engine_root: str):
    """(абсолютный путь, путь внутри engine) для файлов, идущих в поставку."""
    for base, dirs, names in os.walk(engine_root):
        dirs[:] = sorted(d for d in dirs
                         if d not in ENGINE_SKIP_DIR_NAMES)
        rel_base = os.path.relpath(base, engine_root).replace("\\", "/")
        rel_base = "" if rel_base == "." else rel_base
        for name in sorted(names):
            rel = f"{rel_base}/{name}" if rel_base else name
            if engine_skip_reason(rel, engine_root):
                continue
            yield os.path.join(base, name), rel


def check_engine_required(rels) -> list[str]:
    """Отсутствующие обязательные файлы движка (пустой список — всё на месте)."""
    present = set(rels)
    return [rel for rel in ENGINE_REQUIRED if rel not in present]

# --- коммерческая поставка: голосовые ресурсы без подтверждённых прав ---
# Исключаются из payload только в коммерческом режиме сборки. В dev/test
# остаются доступными (приложение корректно работает без них: prompt_library
# возвращает None, player/mp3 просто пуст).
# Источник статусов: commercial_release_profile.json (UNVERIFIED/BLOCKED).
APP_COMMERCIAL_EXCLUDE_PREFIXES = (
    "voices/prompts/prompt_",      # 18 legacy WAV prompts (UNVERIFIED)
    "voices/prompts/tts_ref/",     # tts_ref reference WAV (UNVERIFIED)
    "player/mp3/",                # 132 MP3 реплик (UNVERIFIED)
    "tools/xtts_clone.py",        # XTTS-v2 удалён из коммерческого продукта
    "tools/moss_tts_worker.py",   # MOSS-TTS-Realtime исключён (D-03)
    "moss-py/",                  # transformers 5 только для MOSS
    "models/MOSS-TTS/",          # рантайм MOSS из GitHub
    "tools/fixtures/",            # тестовые голосовые фикстуры (UNVERIFIED)
)


def commercial_excluded(rel: str) -> bool:
    """Исключается ли файл из коммерческой поставки по правилам лицензий.

    `rel` — путь относительно корня бандла, с прямыми слэшами.
    Путь внутри PyInstaller-бандла (`_internal/...`) нормализуется.
    """
    rel = rel.replace("\\", "/").lstrip("./ ")
    if rel.startswith("_internal/"):
        rel = rel[len("_internal/"):]
    return any(rel.startswith(prefix) for prefix in
               APP_COMMERCIAL_EXCLUDE_PREFIXES)
