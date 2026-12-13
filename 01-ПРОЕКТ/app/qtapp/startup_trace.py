"""Трассировка цепочки старта Auraloom (Qt/QML).

Каждое событие пишется отдельной строкой в ``workspace/logs/startup.log``
сразу (flush + fsync), поэтому лог переживает падение процесса на любом
этапе. Формат строки::

    <wall time> +<monotonic>s seq=<n> pid=<pid> tid=<thread> mode=source|frozen EVENT key=value ...

Здесь только технические данные: никакой пользовательской речи, переводов,
паролей и токенов. Подробность:

* по умолчанию пишутся все события цепочки старта;
* ``AURALOOM_DEBUG_LOG_STARTUP=1`` добавляет тики сторожа каждую секунду;
* ``AURALOOM_STARTUP_LOG=<path>`` перенаправляет файл (диагностика).

Модуль не зависит от PySide6, чтобы его можно было импортировать в самом
начале и в окружении без Qt.
"""

from __future__ import annotations

import os
import sys
import threading
import time

_LOCK = threading.Lock()
_START_MONO = time.monotonic()
_SEQ = 0
_PATH: str | None = None


def _debug_enabled() -> bool:
    return os.environ.get("AURALOOM_DEBUG_LOG_STARTUP", "").strip().lower() in (
        "1", "true", "yes", "on")


def _default_path() -> str:
    override = os.environ.get("AURALOOM_STARTUP_LOG", "").strip()
    if override:
        return os.path.abspath(override)
    try:
        import studio_paths as sp

        base = os.path.join(sp.workspace(), "logs")
    except Exception:
        local = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
        base = os.path.join(local, "Auraloom", "workspace", "logs")
    return os.path.join(base, "startup.log")


def path() -> str:
    global _PATH
    if _PATH is None:
        _PATH = _default_path()
        try:
            os.makedirs(os.path.dirname(_PATH), exist_ok=True)
        except Exception:
            pass
    return _PATH


def _fmt(value: object) -> str:
    if isinstance(value, str):
        return value.replace("\n", "\\n")
    return repr(value)


def trace(event: str, **fields: object) -> None:
    """Записать одно событие старта. Никогда не бросает исключение."""
    global _SEQ
    try:
        with _LOCK:
            _SEQ += 1
            mono = time.monotonic() - _START_MONO
            frozen = bool(getattr(sys, "frozen", False))
            parts = [
                time.strftime("%Y-%m-%d %H:%M:%S"),
                f"+{mono:.3f}s",
                f"seq={_SEQ}",
                f"pid={os.getpid()}",
                f"tid={threading.get_ident()}",
                "mode=" + ("frozen" if frozen else "source"),
                event,
            ]
            for key, value in fields.items():
                parts.append(f"{key}={_fmt(value)}")
            line = " ".join(parts) + "\n"
            target = path()
            with open(target, "a", encoding="utf-8") as fh:
                fh.write(line)
                fh.flush()
                os.fsync(fh.fileno())
    except Exception:
        # Диагностика не имеет права уронить приложение.
        pass


def debug_enabled() -> bool:
    return _debug_enabled()


def describe_qobject(obj: object) -> str:
    """Краткое техническое описание QObject/QQuickItem для лога."""
    if obj is None:
        return "None"
    try:
        meta = obj.metaObject()  # type: ignore[attr-defined]
        cls = meta.className()
    except Exception:
        cls = type(obj).__name__
    bits = [f"ptr=0x{id(obj):x}", f"class={cls}"]
    try:
        import shiboken6

        bits.append(f"cpp=0x{shiboken6.getCppPointer(obj)[0]:x}")
    except Exception:
        pass
    for name in ("objectName", "visible", "opacity", "z", "done",
                 "forceFinish", "width", "height"):
        try:
            value = obj.property(name)  # type: ignore[attr-defined]
        except Exception:
            continue
        if value is None:
            continue
        if name == "objectName" and value == "":
            continue
        bits.append(f"{name}={_fmt(value)}")
    try:
        parent = obj.parent()  # type: ignore[attr-defined]
    except Exception:
        parent = None
    if parent is not None:
        try:
            pcls = parent.metaObject().className()
        except Exception:
            pcls = type(parent).__name__
        bits.append(f"parent=0x{id(parent):x}({pcls})")
    return " ".join(bits)


def describe_window(win: object) -> str:
    if win is None:
        return "None"
    bits = [f"ptr=0x{id(win):x}"]
    for name in ("title", "visible", "visibility", "width", "height",
                 "active", "color", "section", "startupWarning"):
        try:
            value = win.property(name)  # type: ignore[attr-defined]
        except Exception:
            continue
        if value is None:
            continue
        bits.append(f"{name}={_fmt(value)}")
    try:
        bits.append(f"exposed={win.isExposed()}")
    except Exception:
        pass
    return " ".join(bits)


def runtime_info() -> dict[str, object]:
    """Версии/пути окружения для первых строк лога."""
    info: dict[str, object] = {
        "python": sys.version.split()[0],
        "executable": sys.executable,
        "frozen": bool(getattr(sys, "frozen", False)),
        "cwd": os.getcwd(),
        "argv": sys.argv,
    }
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        info["meipass"] = meipass
    try:
        import PySide6
        from PySide6.QtCore import qVersion

        info["pyside6"] = PySide6.__version__
        info["qt"] = qVersion()
    except Exception as exc:  # noqa: BLE001
        info["qt_error"] = repr(exc)
    try:
        from PySide6.QtCore import QCoreApplication

        info["applicationDirPath"] = QCoreApplication.applicationDirPath()
        info["applicationFilePath"] = QCoreApplication.applicationFilePath()
    except Exception:
        pass
    return info


def make_qml_bridge():
    """Создать QObject с QML-слотами event()/describe() или None."""
    try:
        from PySide6.QtCore import QObject, Slot
    except Exception:
        return None

    class _Bridge(QObject):
        @Slot(str)
        def event(self, name: str) -> None:  # noqa: N802 (QML)
            trace("QML_" + str(name))

        @Slot(str, str)
        def event_detail(self, name: str, detail: str) -> None:  # noqa: N802
            trace("QML_" + str(name), detail=detail)

    bridge = _Bridge()
    bridge.setObjectName("startupTraceBridge")
    return bridge
