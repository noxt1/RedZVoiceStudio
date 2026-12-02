"""Какие Qt-модули Auraloom кладёт в поставку и почему.

Проблема: PySide6 6.12 — это метапакет, в котором лежат ВСЕ модули Qt. Хук
PyInstaller собирает их целиком, и в ONEDIR-бандл уехали 118 DLL на 395 МБ,
включая модули, которые приложение не импортирует ни прямо, ни через QML.

Часть этих модулей The Qt Company выпускает только под GPLv3 (не LGPLv3):

    Qt Charts, Qt Data Visualization, Qt Graphs, Qt Virtual Keyboard,
    Qt Quick 3D (и Quick 3D Physics), Qt Quick Timeline

Qt прямо пишет: «some parts of Qt are only provided under GPL for open
source users, not under LGPL. Using these GPL licensed framework libraries
requires your application or device to be licensed under GPL, as well.»
<https://www.qt.io/licensing/open-source-lgpl-obligations>

Значит, наличие Qt6Charts.dll и соседей в закрытом продукте — это не
«лишний вес», а требование выпустить Auraloom под GPLv3. Поэтому бандл
фильтруется: GPLv3-модули не попадают в поставку вообще, а неиспользуемые
LGPL-модули (WebEngine с Chromium, Multimedia, 3D, Positioning, Sensors,
Sql, Pdf, TextToSpeech, RemoteObjects, Scxml, StateMachine, Test) убираются
за ненадобностью — каждый из них тянет собственные сторонние уведомления.

Что остаётся (используется приложением):
    Qt Core, Gui, Widgets (диалоги/превью), Network, Qml (+ QmlModels,
    QmlMeta, QmlWorkerScript, QmlLocalStorage), Quick, Quick Controls 2
    (+ Templates2 и стили), Quick Layouts, Quick Dialogs 2, Quick Effects,
    Quick Shapes, Quick Particles, Quick VectorImage, Svg, Concurrent,
    OpenGL, ShaderTools (рантайм-библиотека), Test — только в тестах,
    поэтому тоже вырезается.

Файл используется двумя spec-файлами (app/auraloom.spec и
app/auraloom_qa.spec) на этапе сборки, в само приложение не импортируется.
"""

from __future__ import annotations

# GPLv3-only: распространять в закрытом продукте нельзя ни при каких условиях
# (кроме покупки коммерческой лицензии Qt).
GPL_ONLY = (
    "qt6charts",
    "qt6datavisualization",
    "qt6graphs",
    "qt6virtualkeyboard",
    "qt6quick3d",
    "qt6quicktimeline",
    "qtcharts",
    "qtdatavisualization",
    "qtgraphs",
    "qtvirtualkeyboard",
    "qtquick3d",
)

# LGPLv3, но Auraloom их не использует: интерфейс на Qt Quick + свой аудиотракт
# на WASAPI/sounddevice, PDF и браузера в продукте нет.
UNUSED = (
    "qt63d",
    "qt3dcore",
    "qt3drender",
    "qt3dinput",
    "qt3dlogic",
    "qt3danimation",
    "qt3dextras",
    "qt6multimedia",
    "qtmultimedia",
    "qt6spatialaudio",
    "qtspatialaudio",
    "qt6texttospeech",
    "qttexttospeech",
    "qt6location",
    "qtlocation",
    "qt6positioning",
    "qtpositioning",
    "qt6sensors",
    "qtsensors",
    "qt6remoteobjects",
    "qtremoteobjects",
    "qt6scxml",
    "qtscxml",
    "qt6statemachine",
    "qtstatemachine",
    "qt6sql",
    "qtsql",
    "qt6pdf",
    "qtpdf",
    "qt6webengine",
    "qtwebengine",
    "qt6webview",
    "qtwebview",
    "qt6webchannel",
    "qtwebchannel",
    "qt6test",
    "qttest",
    "qt6quicktest",
    "qtquicktest",
    "qt6labsstylekit",
)

DROP_PREFIXES = GPL_ONLY + UNUSED

# Подстроки в пути, которые вырезаются всегда: плагин виртуальной клавиатуры
# (GPLv3) и отладочные qmltooling-плагины (в поставке не нужны).
DROP_PATH_PARTS = ("virtualkeyboard", "qmltooling")


def is_dropped(path: str) -> bool:
    """Нужно ли выбросить файл бандла с таким путём назначения."""
    low = path.replace("\\", "/").lower()
    if any(part in low for part in DROP_PATH_PARTS):
        return True
    name = low.rsplit("/", 1)[-1]
    return name.startswith(DROP_PREFIXES)


def filter_toc(toc):
    """Отфильтровать TOC PyInstaller. Возвращает (toc, убранные имена)."""
    kept, dropped = [], []
    for entry in toc:
        name = entry[0] if isinstance(entry, (tuple, list)) else entry
        if is_dropped(str(name)):
            dropped.append(str(name))
        else:
            kept.append(entry)
    return kept, dropped


def filter_binaries(binaries, datas):
    """Применить фильтр к a.binaries и a.datas (spec-файлы)."""
    binaries, dropped_bin = filter_toc(binaries)
    datas, dropped_data = filter_toc(datas)
    dropped = dropped_bin + dropped_data
    modules = sorted({name.replace("\\", "/").rsplit("/", 1)[-1]
                      for name in dropped})
    return binaries, datas, modules
