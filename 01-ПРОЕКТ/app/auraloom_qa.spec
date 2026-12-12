# -*- mode: python ; coding: utf-8 -*-
# Сборка Auraloom Voice Studio для Manual QA в ONEDIR режиме.
#
#   pyinstaller --clean --noconfirm app/auraloom_qa.spec
#
# Выход: release/ManualQA/Auraloom/Auraloom.exe (ONEDIR)
#        release/ManualQA/Auraloom/_internal/ (все зависимости)
#
# COLLECT кладёт результат в qa_dist (см. ниже), distpath не нужен.
#   pyinstaller --clean --noconfirm app/auraloom_qa.spec
#
# Тяжёлый движок (torch + coqui-tts + faster-whisper + transformers)
# в бандл НЕ входит — он живёт рядом в %LOCALAPPDATA%\Auraloom\engine
# и ставится отдельно (tools/setup_env.ps1).

import os
import sys

from PyInstaller.utils.hooks import collect_data_files

# SPECPATH = папка spec-файла (app/). Корень проекта — уровнем выше.
ROOT = os.path.abspath(os.path.dirname(SPECPATH))
if not os.path.exists(os.path.join(ROOT, "lines.json")):
    ROOT = os.path.abspath(os.getcwd())
print(">>> ROOT =", ROOT)

# Steam-профиль: маркер попадает в бандл, приложение видит его в runtime.
STEAM_RELEASE = os.environ.get("AURALOOM_RELEASE", "").strip().lower() == "steam"
print(">>> RELEASE =", "steam" if STEAM_RELEASE else "standard")

# Выходная папка для релиза Manual QA
qa_dist = os.path.normpath(os.path.join(
    ROOT, "..", "04-СБОРКИ-ДЛЯ-ТЕСТЕРОВ", "ManualQA"))
print(">>> QA DIST =", qa_dist)

# Правила состава — один источник истины (tools/packaging_rules.py).
sys.path.insert(0, os.path.join(ROOT, "tools"))
from packaging_rules import app_tool_missing, app_tool_files  # noqa: E402
import packaging_rules  # noqa: E402

datas = []
for src, dest in (
    (os.path.join(ROOT, "lines.json"), "."),
    (os.path.join(ROOT, "player"), "player"),
    (os.path.join(ROOT, "voices"), "voices"),
    # Qt/QML-интерфейс: qml/main.qml, qml/Auraloom (компоненты + иконки), qml/pages
    (os.path.join(ROOT, "app", "qtapp", "qml"), "qtapp/qml"),
    (os.path.join(ROOT, "app", "studio.ico"), "."),
    # VBCable installers НЕ входят в поставку по лицензии.
    # Пользователь устанавливает виртуальный кабель отдельно по мануалу
    # при необходимости (запасной вариант для захвата аудио).
    # (os.path.join(ROOT, "installers"), "installers"),
    (os.path.join(ROOT, "fxmanifest.lua"), "."),
    (os.path.join(ROOT, "client.lua"), "."),
    (os.path.join(ROOT, "keybinds.lua"), "."),
    (os.path.join(ROOT, "server.lua"), "."),
    (os.path.join(ROOT, "config.lua"), "."),
    (os.path.join(ROOT, "html"), "html"),
):
    if os.path.exists(src):
        if os.path.isdir(src):
            files = []
            for dirpath, dirnames, filenames in os.walk(src):
                # archive — dev-скрипты, в поставку и Steam-сборку не входят
                dirnames[:] = [d for d in dirnames
                               if d not in ("__pycache__", "archive")]
                for fn in filenames:
                    full = os.path.join(dirpath, fn)
                    rel = os.path.relpath(full, src)
                    # Коммерческая поставка: исключаем UNVERIFIED/BLOCKED
                    # голосовые ресурсы (packaging_rules.commercial_excluded).
                    if os.environ.get("AURALOOM_EDITION", "").lower() == "commercial":
                        rel_full = os.path.join(dest, rel).replace(os.sep, "/")
                        if packaging_rules.commercial_excluded(rel_full):
                            continue
                    sub = os.path.dirname(rel)
                    dest_dir = os.path.join(dest, sub) if sub else dest
                    files.append((full, dest_dir))
            datas += files
        else:
            datas.append((src, dest))
        print(">>> data:", src, "->", dest)
    else:
        print(">>> MISSING:", src)

# tools/ — только allowlist runtime-модулей. Раньше каталог копировался
# целиком, и в app.zip попадали бенчмарки, проверочные скрипты и тестовые
# данные, включая WAV, синтезированный XTTS (CPML).
_missing_tools = app_tool_missing(ROOT)
if _missing_tools:
    raise SystemExit("нет runtime-модулей tools/: " + ", ".join(_missing_tools))
_tool_files = app_tool_files(ROOT)
if len(_tool_files) < 1:
    raise SystemExit("tools/: allowlist пуст, сборка без движка бессмысленна")
datas += _tool_files
print(">>> data: tools (allowlist):", len(_tool_files), "файл(ов)")

# Streaming Engine: встроенная копия auraloom_stream как fallback, когда
# активного артефакта engine.streaming нет (stream_component_loader).
# Артефакт Component Lifecycle имеет приоритет и живёт в components/.
_stream_src = os.path.join(ROOT, "auraloom_stream")
_stream_files = 0
if os.path.isdir(_stream_src):
    for dirpath, dirnames, filenames in os.walk(_stream_src):
        dirnames[:] = [d for d in dirnames if d != "__pycache__"]
        for fn in filenames:
            if fn.endswith((".pyc", ".pyo")):
                continue
            full = os.path.join(dirpath, fn)
            rel = os.path.relpath(full, _stream_src)
            # stream_pkg/: отдельный корень импорта, чтобы _internal не
            # попадал в sys.path движка (там лежат pyd приложения для
            # другой версии Python).
            datas.append((full, os.path.join(
                "stream_pkg", "auraloom_stream", os.path.dirname(rel))))
            _stream_files += 1
    print(">>> data: auraloom_stream:", _stream_files, "файл(ов)")
else:
    print(">>> MISSING: auraloom_stream")

# Включаем UI-модули (Liquid Glass)
ui_src = os.path.join(ROOT, "app", "ui")
if os.path.isdir(ui_src):
    for dirpath, dirnames, filenames in os.walk(ui_src):
        dirnames[:] = [d for d in dirnames if d != "__pycache__"]
        for fn in filenames:
            full = os.path.join(dirpath, fn)
            rel = os.path.relpath(full, ROOT)
            dest_dir = os.path.dirname(rel)
            datas.append((full, dest_dir))
    print(">>> data: app/ui -> app/ui")

if STEAM_RELEASE:
    marker = os.path.join(ROOT, "app", "steam_release.flag")
    if os.path.exists(marker):
        datas.append((marker, "."))
        print(">>> data: steam_release.flag -> .")
    else:
        raise SystemExit("Steam-сборка: нет app/steam_release.flag")

# --- VB-CABLE в тестовой поставке (только по явному запросу) -----------
# Тестерам нужен виртуальный кабель, но в коммерческий бандл пакет не кладём:
# приложение скачивает его по закреплённому URL. Для тестовой сборки пакет
# можно положить рядом: AURALOOM_INCLUDE_CABLE=1. Условия VB-Audio разрешают
# поставку «AS IS together with your application» при атрибуции
# (Documentation/LEGAL/AUDIO_DRIVER_LICENSES.md); гейт дистрибутива
# проверяет, что уведомления с vb-cable.com и donationware на месте.
if os.environ.get("AURALOOM_INCLUDE_CABLE", "").strip() == "1":
    _cable_dir = os.path.join(ROOT, "installers")
    _cable_files = sorted(
        os.path.join(_cable_dir, name) for name in os.listdir(_cable_dir)
        if name.lower().endswith((".zip", ".exe", ".msi"))
    ) if os.path.isdir(_cable_dir) else []
    if not _cable_files:
        raise SystemExit("VB-CABLE: AURALOOM_INCLUDE_CABLE=1, но installers/ пуст")
    for _full in _cable_files:
        datas.append((_full, "installers"))
    print(">>> data: VB-CABLE -> installers (", len(_cable_files), "файл(ов))")

# --- Обязательные лицензионные тексты (LGPLv3 для Qt) ------------------
# Qt распространяется под LGPLv3: вместе с программой пользователь должен
# получить текст лицензии и уведомление (qt.io: «providing a copy of the LGPL
# license text to the user»). Каталог LICENSES/ лежит в репозитории,
# уведомления — единственный источник
# Documentation/LEGAL/THIRD_PARTY_NOTICES.md. Их отсутствие — ошибка сборки:
# комплект без LICENSES/ выпускать нельзя (tools/check_distribution.py).
_lic_dir = os.path.join(ROOT, "LICENSES")
_notices = os.path.join(ROOT, "Documentation", "LEGAL",
                        "THIRD_PARTY_NOTICES.md")
if not os.path.isdir(_lic_dir) or not os.path.isfile(_notices):
    raise SystemExit("LGPLv3: нет LICENSES/ или THIRD_PARTY_NOTICES.md")
for _fn in sorted(os.listdir(_lic_dir)):
    _full = os.path.join(_lic_dir, _fn)
    if os.path.isfile(_full):
        datas.append((_full, "LICENSES"))
datas.append((_notices, "LICENSES"))
print(">>> data: LICENSES -> LICENSES (LGPLv3/GPLv3 + уведомления)")

entry = os.path.join(ROOT, "app", "voice_studio.py")
if not os.path.exists(entry):
    entry = os.path.join(SPECPATH, "voice_studio.py")
print(">>> entry:", entry)

hiddenimports = [
    "studio_core",
    "studio_paths",
    "release_policy",
    "licensing",
    "hotkeys",
    "translate",
    "live_tab",
    "live_client",
    "logpanel",
    "mic_bridge",
    "scrollframe",
    "cable",
    "incoming_tts",          # P1: IncomingTTSProvider
    "western_style",         # Этап B: Western Style Engine
    "voice_prompts",         # C.7.8: звуковые подсказки для записи голоса
    "prompt_library",        # готовые референсы интонации (voices/prompts)
    "ui.voices",             # новая вкладка «Голоса» (3 под-вкладки)
    "ui.audio_play",         # воспроизведение и сравнение образцов
    "sounddevice",
    "soundfile",
    "numpy",
    "tkinter",
    "tkinter.ttk",
    "pyaudiowpatch",         # Этап A1: WASAPI Endpoint Loopback
    # Qt-интерфейс (PySide6 + QML). Без этого QA-сборка запускает Tk.
    "qtapp",
    "qtapp.main",
    "qtapp.app_state",
    "qtapp.live_engine",
    "qtapp.audio_diag",
    "qtapp.voice_controller",
    "qtapp.models",
    "app_state",
    "live_engine",
    "voice_controller",
    "models",
    "branding",
    "PySide6.QtCore",
    "PySide6.QtGui",
    "PySide6.QtQml",
    "PySide6.QtQuick",
    "PySide6.QtSvg",
]

# Включаем PyAudioWPatch пакет (WASAPI Endpoint Loopback)
try:
    import pyaudiowpatch
    pyaudiowpatch_dir = os.path.dirname(pyaudiowpatch.__file__)
    if pyaudiowpatch_dir and os.path.isdir(pyaudiowpatch_dir):
        # Копируем только __init__.py (__main__.py обрабатывается PyInstaller отдельно)
        init_py = os.path.join(pyaudiowpatch_dir, "__init__.py")
        if os.path.isfile(init_py):
            datas.append((init_py, "pyaudiowpatch"))
            print(">>> data: pyaudiowpatch/__init__.py -> pyaudiowpatch")
except ImportError:
    print(">>> WARNING: pyaudiowpatch not installed, WASAPI Loopback will not work in frozen EXE")

a = Analysis(
    [entry],
    pathex=[os.path.join(ROOT, "app"), os.path.join(ROOT, "app", "qtapp"),
            os.path.join(ROOT, "tools"), SPECPATH],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    excludes=["torch", "torchaudio", "TTS", "coqui_tts", "speechbrain",
              "faster_whisper", "transformers", "onnxruntime", "matplotlib",
              "IPython", "pytest", "scipy", "librosa", "numba", "llvmlite"],
    noarchive=False,
)

# --- Только разрешённые Qt-модули -------------------------------------
# PySide6 ставит все модули Qt, и хук PyInstaller кладёт их целиком: 395 МБ
# и 118 DLL. Среди них GPLv3-only (Charts, DataVisualization, Graphs,
# VirtualKeyboard, Quick 3D, Quick Timeline) — их наличие в закрытом продукте
# означает требование GPLv3 на всё приложение. Политика и обоснование —
# tools/qt_modules.py.
sys.path.insert(0, os.path.join(ROOT, "tools"))
from qt_modules import filter_binaries  # noqa: E402

a.binaries, a.datas, _qt_dropped = filter_binaries(a.binaries, a.datas)
print(">>> Qt filter: убрано файлов", len(_qt_dropped))
for _name in _qt_dropped[:12]:
    print(">>>   -", _name)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="Auraloom",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=os.path.join(ROOT, "app", "studio.ico") if os.path.exists(
        os.path.join(ROOT, "app", "studio.ico")) else None,
)

# Коллекция для ONEDIR: EXE + все файлы в папке Auraloom/_internal/
coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    name="Auraloom",
)
