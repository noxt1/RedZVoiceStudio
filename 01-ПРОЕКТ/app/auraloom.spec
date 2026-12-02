# -*- mode: python ; coding: utf-8 -*-
# Сборка Auraloom Voice Studio в один EXE.
#
#   pyinstaller --clean --noconfirm auraloom.spec
#
# В бандл входят: GUI, лёгкие зависимости (numpy/soundfile/sounddevice),
# lines.json, плеер, звуковые подсказки и CLI-инструменты (tools/).
# Тяжёлый движок (torch + coqui-tts) в бандл НЕ входит — он живёт рядом
# в %LOCALAPPDATA%\Auraloom\engine и ставится один раз.

import os

from PyInstaller.utils.hooks import collect_data_files

# SPECPATH = папка spec-файла (app/). Корень проекта — уровнем выше.
# PyInstaller меняет cwd, поэтому полагаемся только на SPECPATH.
ROOT = os.path.abspath(os.path.dirname(SPECPATH))
if not os.path.exists(os.path.join(ROOT, "lines.json")):
    ROOT = os.path.abspath(os.getcwd())
print(">>> ROOT =", ROOT)

datas = []
for src, dest in (
    (os.path.join(ROOT, "lines.json"), "."),
    (os.path.join(ROOT, "player"), "player"),
    (os.path.join(ROOT, "voices"), "voices"),
    (os.path.join(ROOT, "tools"), "tools"),
    # installers/: пакет VB-CABLE от VB-Audio. Условия разрешают поставлять
    # пакет «AS IS together with your application» и встраивать его в
    # установщик (Documentation/LEGAL/AUDIO_DRIVER_LICENSES.md). Обязательства:
    # атрибуция vb-audio.com, donationware, без изменений в пакете. Если
    # каталога нет — приложение качает драйвер само по закреплённому URL с
    # проверкой SHA-256 (app/cable.py).
    (os.path.join(ROOT, "installers"), "installers"),
    # Qt/QML-интерфейс: qml/main.qml, qml/Auraloom (компоненты + иконки), qml/pages
    (os.path.join(ROOT, "app", "qtapp", "qml"), "qtapp/qml"),
    (os.path.join(ROOT, "app", "studio.ico"), "."),
    # файлы ресурса для установки на сервер RedZ/FiveM
    (os.path.join(ROOT, "fxmanifest.lua"), "."),
    (os.path.join(ROOT, "client.lua"), "."),
    (os.path.join(ROOT, "keybinds.lua"), "."),
    (os.path.join(ROOT, "server.lua"), "."),
    (os.path.join(ROOT, "config.lua"), "."),
    (os.path.join(ROOT, "html"), "html"),
):
    if os.path.exists(src):
        if os.path.isdir(src):
            # берём только файлы, без __pycache__
            #
            # ВАЖНО: в PyInstaller `datas` — это пары (файл, ПАПКА_НАЗНАЧЕНИЕ),
            # а НЕ (файл, полный_путь). Если указать "tools/live_translate.py",
            # PyInstaller создаст КАТАЛОГ с таким именем и положит файл внутрь.
            # Поэтому назначение — папка, а полное имя файла задаёт basename.
            files = []
            for dirpath, dirnames, filenames in os.walk(src):
                # archive/ — одноразовые скрипты и закрытые исследования:
                # лежат в репозитории, но в бандл не едут.
                # logs/ — журналы запусков движка (пути машины), им не место
                # в поставке: однажды tools/logs/live_engine.log уже уехал
                # в бандл вместе с путями разработчика.
                dirnames[:] = [d for d in dirnames
                               if d not in ("__pycache__", "archive", "logs")]
                for fn in filenames:
                    if fn.endswith(".log"):
                        continue
                    full = os.path.join(dirpath, fn)
                    rel = os.path.relpath(full, src)
                    sub = os.path.dirname(rel)
                    dest_dir = os.path.join(dest, sub) if sub else dest
                    files.append((full, dest_dir))
            datas += files
        else:
            datas.append((src, dest))
        print(">>> data:", src, "->", dest)
    else:
        print(">>> MISSING:", src)

# --- Обязательные лицензионные тексты (LGPLv3 для Qt) ------------------
# Qt идёт под LGPLv3: текст лицензии и уведомления обязаны ехать с продуктом.
# Список файлов — LICENSES/, источник уведомлений — Documentation/LEGAL/.
# Нет каталога — сборка падает, а не выпускает некомплект.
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
    "hotkeys",
    "translate",
    "live_tab",
    "live_client",
    "logpanel",
    "mic_bridge",
    "scrollframe",
    "cable",
    "incoming_tts",
    "wasapi_loopback",
    "prompt_library",
    "voice_prompts",
    "acoustic",
    "audiodev",
    "default_mic",
    "sounddevice",
    "soundfile",
    "numpy",
    "tkinter",
    "tkinter.ttk",
    "tkinter.simpledialog",
    "tkinter.messagebox",
    "ui.main_window",
    "ui.home",
    "ui.voices",
    "ui.settings",
    "ui.history",
    "ui.splash",
    "ui.audio_play",
    "ui.dark_table",
    "ui.glass_card",
    "ui.theme",
    "ui.navigation",
    "ui.sidebar",
    "ui.status_panel",
    # Qt-интерфейс (PySide6 + QML)
    "qtapp",
    "qtapp.main",
    "qtapp.app_state",
    "qtapp.live_engine",
    "qtapp.audio_diag",
    "qtapp.voice_controller",
    "qtapp.models",
    "PySide6.QtCore",
    "PySide6.QtGui",
    "PySide6.QtQml",
    "PySide6.QtQuick",
    "PySide6.QtSvg",
]

a = Analysis(
    [entry],
    pathex=[os.path.join(ROOT, "app"), SPECPATH],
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
# См. tools/qt_modules.py: GPLv3-only модули Qt (Charts, DataVisualization,
# Graphs, VirtualKeyboard, Quick 3D, Quick Timeline) не должны попадать в
# поставку, а неиспользуемые LGPL-модули только раздувают бандл.
import sys as _sys
_sys.path.insert(0, os.path.join(ROOT, "tools"))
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
