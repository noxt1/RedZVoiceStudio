"""Реальные QML-взаимодействия: O4 (слайдеры) и O5 (навигация/профиль).

События мыши и клавиатуры отправляются в настоящее QQuickWindow через QTest,
а не вызываются обработчики напрямую. Окно offscreen, пользовательские
настройки изолированы во временном каталоге.

Запуск:  python -m unittest tests.test_qml_interactions -v
"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = os.path.join(ROOT, "app")
QTAPP = os.path.join(APP, "qtapp")
QML = os.path.join(QTAPP, "qml")
for _p in (APP, QTAPP, ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_LOGGING_RULES", "*.debug=false")
os.environ.setdefault("AURALOOM_SKIP_SETUP", "1")


def _visual_all(root, predicate):
    """Обход визуального дерева QQuickItem (делегаты Repeater не видны
    через QObject.findChild)."""
    from PySide6.QtQuick import QQuickItem

    out = []
    stack = [root]
    while stack:
        item = stack.pop()
        if isinstance(item, QQuickItem):
            if predicate(item):
                out.append(item)
            stack.extend(item.childItems())
    return out


def _by_name(root, name):
    found = _visual_all(root, lambda it: it.objectName() == name)
    return found[0] if found else None


# Живые QML-объекты до конца процесса: их удаление в этом окружении падает.
_RETAINED_QML: list = []
_SHARED = {"h": None}


def _shared_harness():
    """Одно окно на весь модуль: меньше памяти и никакого teardown-краша."""
    if _SHARED["h"] is None:
        _SHARED["h"] = _Harness()
    return _SHARED["h"]


def tearDownModule():
    harness = _SHARED.get("h")
    if harness is not None:
        harness.close()
        _SHARED["h"] = None


def _require_gui_app() -> object:
    """Гарантировать QGuiApplication для QQuickWindow.

    Если в процессе уже есть QCoreApplication без GUI (его создают
    не-Qt-тесты движка), заменить его нельзя - QML-тест честно пропускается
    вместо нативного падения 0xC0000409.
    """
    from PySide6.QtGui import QGuiApplication
    instance = QGuiApplication.instance()
    if instance is None:
        return QGuiApplication([])
    if isinstance(instance, QGuiApplication):
        return instance
    raise unittest.SkipTest(
        "в процессе есть QCoreApplication без GUI - QML-тест пропущен")


class _Harness:
    """Одно окно main.qml с изолированными настройками."""

    def __init__(self, profiles=(), active=""):
        import app_state as app_state_module
        import branding
        from app_state import AppState
        from live_engine import LiveEngine
        from models import (HistoryModel, PromptModel, SampleModel,
                            TakeModel)
        from PySide6.QtCore import QUrl
        from PySide6.QtQml import QQmlApplicationEngine
        from system_stats import SystemStats
        from ui_sound import UiSound
        from voice_controller import VoiceController

        self.tmp = tempfile.TemporaryDirectory(prefix="auraloom-qml-int-")
        self._old_lad = os.environ.get("LOCALAPPDATA")
        os.environ["LOCALAPPDATA"] = self.tmp.name
        os.environ["AURALOOM_SKIP_SETUP"] = "1"

        workspace = os.path.join(self.tmp.name, "Auraloom", "workspace")
        pdir = os.path.join(workspace, "voice_profiles")
        os.makedirs(pdir, exist_ok=True)
        for name in profiles:
            os.makedirs(os.path.join(pdir, name), exist_ok=True)
        if active:
            with open(os.path.join(workspace, "active_profile.txt"), "w",
                      encoding="utf-8") as fh:
                fh.write(active)

        # Патч только на время теста: иначе он утекает в соседние тесты
        # того же процесса unittest.
        self._saved_apply = app_state_module.AppState._apply_startup_defaults
        app_state_module.AppState._apply_startup_defaults = lambda self: None
        self.state = AppState()
        self.live = LiveEngine()
        self.voices = VoiceController()
        self.live.attach(self.state)
        self.live.recorder = self.state.recorder
        self.state._live_engine = self.live
        self.ui_sound = UiSound(self.state)
        self.stats = SystemStats()
        self.state.setUiSounds(False)

        self.engine = QQmlApplicationEngine()
        ctx = self.engine.rootContext()
        for key, value in {
            "brandName": branding.BRAND_NAME,
            "brandShort": branding.BRAND_SHORT,
            "brandSub": branding.BRAND_SUB,
            "brandTagline": branding.BRAND_TAGLINE,
            "appState": self.state,
            "liveEngine": self.live,
            "voiceController": self.voices,
            "uiSound": self.ui_sound,
            "systemStats": self.stats,
            "promptModel": PromptModel(),
            "takeModel": TakeModel(),
            "sampleModel": SampleModel(),
            "historyModel": HistoryModel(),
        }.items():
            ctx.setContextProperty(key, value)

        self.state.refreshDevices()
        self.state.refreshPhrases()

        self.engine.addImportPath(QML)
        self.engine.load(QUrl.fromLocalFile(os.path.join(QML, "main.qml")))
        from PySide6.QtQuick import QQuickWindow
        self.window = next(o for o in self.engine.rootObjects()
                           if isinstance(o, QQuickWindow))
        self.window.resize(1600, 960)
        self.window.show()
        # раскладка и шрифты должны устояться до отправки событий мыши
        self.wait(200)

        # Стартовая заставка перекрывает клики: пропускаем её.
        from PySide6.QtCore import QMetaObject
        veil = _by_name(self.window.contentItem(), "startupVeil")
        if veil is not None:
            QMetaObject.invokeMethod(veil, "skip")
            self.wait(20)

    def wait(self, ms=30):
        from PySide6.QtTest import QTest
        QTest.qWait(ms)

    def close(self):
        try:
            # QML-окно и движок НЕ удаляем через deleteLater: в этом окружении
            # их удаление даёт 0xC0000005 при выходе процесса (проверено).
            # Держим их живыми до конца процесса, как qml_motion_shots.py;
            # один общий harness ограничивает память одним окном.
            self.window.setVisible(False)
            self.state.shutdown()
            self.live.shutdown()
            self.window.close()
            _RETAINED_QML.append((self.engine, self.window))
            type(self.state)._apply_startup_defaults = self._saved_apply
        finally:
            if self._old_lad is None:
                os.environ.pop("LOCALAPPDATA", None)
            else:
                os.environ["LOCALAPPDATA"] = self._old_lad
            self.tmp.cleanup()

    # ---- геометрия и события -------------------------------------
    def point(self, item, fx=0.5, fy=0.5):
        from PySide6.QtCore import QPointF
        p = item.mapToScene(QPointF(item.width() * fx, item.height() * fy))
        return p.toPoint()

    def click(self, item, fx=0.5, fy=0.5):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        QTest.mouseClick(self.window, Qt.LeftButton, Qt.NoModifier,
                         self.point(item, fx, fy))
        self.wait(20)

    def press(self, item, fx=0.5, fy=0.5):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        p = self.point(item, fx, fy)
        QTest.mousePress(self.window, Qt.LeftButton, Qt.NoModifier, p)
        self.wait(10)

    def drag_to(self, item, fx, fy=0.5):
        from PySide6.QtTest import QTest
        QTest.mouseMove(self.window, self.point(item, fx, fy), 10)
        self.wait(10)

    def release(self, item=None, fx=0.5, fy=0.5):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        p = self.point(item, fx, fy) if item is not None else None
        if p is None:
            QTest.mouseRelease(self.window, Qt.LeftButton)
        else:
            QTest.mouseRelease(self.window, Qt.LeftButton, Qt.NoModifier, p)
        self.wait(20)

    def move(self, item, fx=0.5, fy=0.5):
        from PySide6.QtTest import QTest
        QTest.mouseMove(self.window, self.point(item, fx, fy), 10)
        self.wait(10)

    def sliders(self):
        return _visual_all(
            self.window.contentItem(),
            lambda it: it.metaObject().className().startswith("AppSlider"))

    def page(self):
        return self.window.property("currentPage")

    def section(self):
        return self.window.property("section")

    def go(self, section):
        self.window.setProperty("section", section)
        self.wait(40)


class SliderInteractionCase(unittest.TestCase):
    """O4: значение меняется только после нажатия ЛКМ и пока она удержана."""

    @classmethod
    def setUpClass(cls):
        try:
            from PySide6.QtGui import QGuiApplication  # noqa: F401
        except Exception as exc:  # noqa: BLE001
            raise unittest.SkipTest(f"нет PySide6: {exc}")
        cls.qapp = _require_gui_app()

    def setUp(self):
        self.h = _shared_harness()
        self.h.go("home")
        self.h.wait(80)
        self.state = self.h.state
        self.state.setIncomingVolume(100)
        self.state.setVoiceVolume(100)
        self.h.wait(20)
        sliders = self.h.sliders()
        self.assertTrue(sliders, "на Главной не найден AppSlider")
        # Обход дерева идёт стеком и потому в обратном порядке: выбираем
        # слайдер по подписи, а не по позиции в списке.
        self.slider = next(
            (s for s in sliders
             if "наушник" in (s.property("label") or "").lower()),
            sliders[0])
        self.area = _by_name(self.slider, "sliderMouseArea")
        self.assertIsNotNone(self.area, "у слайдера нет интерактивной области")

    def test_all_sliders_use_the_fixed_component(self):
        expected = {"home": 2, "live": 1, "voices": 2, "settings": 2}
        seen = 0
        for section, count in expected.items():
            self.h.go(section)
            self.h.wait(80)
            sliders = self.h.sliders()
            self.assertEqual(len(sliders), count,
                             f"{section}: слайдеров {len(sliders)}, ждали {count}")
            for slider in sliders:
                self.assertIsNotNone(
                    _by_name(slider, "sliderMouseArea"),
                    f"{section}: слайдер без исправленной области ввода")
            seen += len(sliders)
        self.assertEqual(seen, 7)

    def test_hover_does_not_change_value(self):
        self.state.setIncomingVolume(100)
        self.h.wait(20)
        self.assertEqual(self.slider.property("value"), 100)
        self.h.move(self.area, 0.1)
        self.h.move(self.area, 0.9)
        self.assertEqual(self.slider.property("value"), 100,
                         "наведение мыши изменило значение")
        self.assertEqual(self.state.incomingVolume, 100)

    def test_move_without_press_does_not_change_value(self):
        self.state.setIncomingVolume(60)
        self.h.wait(20)
        self.h.move(self.area, 0.25)
        self.h.move(self.area, 0.75)
        self.assertEqual(self.state.incomingVolume, 60)

    def test_press_drag_release(self):
        self.state.setIncomingVolume(0)
        self.h.wait(20)
        self.h.press(self.area, 0.2)
        after_press = self.state.incomingVolume
        self.assertAlmostEqual(after_press, 30, delta=3,
                               msg="нажатие не выставило значение по позиции")
        self.h.drag_to(self.area, 0.7)
        after_drag = self.state.incomingVolume
        self.assertAlmostEqual(after_drag, 105, delta=3,
                               msg="перетаскивание не продолжило менять значение")
        self.assertGreater(after_drag, after_press)
        self.h.release(self.area, 0.7)
        settled = self.state.incomingVolume
        self.assertAlmostEqual(settled, 105, delta=3,
                               msg="после отпускания значение ушло от позиции")
        self.h.move(self.area, 0.1)
        self.assertEqual(self.state.incomingVolume, settled,
                         "после отпускания значение продолжило меняться")

    def test_drag_outside_stays_held_then_release(self):
        self.state.setIncomingVolume(0)
        self.h.wait(20)
        self.h.press(self.area, 0.5)
        # уводим курсор далеко вправо за пределы слайдера, кнопка зажата
        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest
        far = self.h.point(self.area, 0.5) + QPoint(600, 0)
        QTest.mouseMove(self.h.window, far, 10)
        self.h.wait(20)
        self.assertEqual(self.state.incomingVolume, 150,
                         "при удержании за пределами значение не ограничилось максимумом")
        QTest.mouseRelease(self.h.window, Qt.LeftButton, Qt.NoModifier, far)
        self.h.wait(20)
        self.h.move(self.area, 0.2)
        self.assertEqual(self.state.incomingVolume, 150,
                         "после отпускания вне слайдера значение продолжило меняться")

    def test_repeated_interactions(self):
        self.state.setIncomingVolume(0)
        self.h.wait(20)
        for fraction, expected in ((0.3, 45), (0.6, 90), (0.9, 135)):
            self.h.press(self.area, fraction)
            self.h.release(self.area, fraction)
            self.assertAlmostEqual(self.state.incomingVolume, expected,
                                   delta=3,
                                   msg=f"повторный жест {fraction} не сработал")

    def test_release_commits_settings_once(self):
        # Запись настроек отложена: жест не пишет на диск, а отпускание
        # фиксирует значение одним committed().
        calls = []
        self.slider.committed.connect(lambda: calls.append(1))
        self.h.press(self.area, 0.3)
        self.h.drag_to(self.area, 0.7)
        self.assertEqual(calls, [], "во время жеста коммит не нужен")
        self.h.release(self.area, 0.7)
        self.h.wait(20)
        self.assertEqual(len(calls), 1,
                         "отпускание должно зафиксировать настройку один раз")

    def test_disabled_slider_ignores_input(self):
        self.state.setIncomingVolume(50)
        self.h.wait(20)
        self.slider.setEnabled(False)
        self.h.wait(20)
        self.h.press(self.area, 0.9)
        self.h.drag_to(self.area, 0.9)
        self.h.release(self.area, 0.9)
        self.assertEqual(self.state.incomingVolume, 50,
                         "выключенный слайдер среагировал на ввод")
        self.slider.setEnabled(True)

    def test_keyboard_control(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        self.state.setIncomingVolume(50)
        self.h.wait(20)
        self.slider.forceActiveFocus()
        self.h.wait(20)
        self.assertIs(self.h.window.activeFocusItem(), self.slider,
                      "слайдер не получил фокус")
        QTest.keyClick(self.h.window, Qt.Key_Right)
        self.h.wait(20)
        right = self.state.incomingVolume
        self.assertGreater(right, 50, "стрелка вправо не увеличила значение")
        QTest.keyClick(self.h.window, Qt.Key_Left)
        self.h.wait(20)
        self.assertLess(self.state.incomingVolume, right,
                        "стрелка влево не уменьшила значение")
        QTest.keyClick(self.h.window, Qt.Key_Home)
        self.h.wait(20)
        self.assertEqual(self.state.incomingVolume, 0, "Home не сбросил в минимум")
        QTest.keyClick(self.h.window, Qt.Key_End)
        self.h.wait(20)
        self.assertEqual(self.state.incomingVolume, 150, "End не выставил максимум")


class NavigationInteractionCase(unittest.TestCase):
    """O5: повторные клики по разделам детерминированы."""

    @classmethod
    def setUpClass(cls):
        try:
            from PySide6.QtGui import QGuiApplication  # noqa: F401
        except Exception as exc:  # noqa: BLE001
            raise unittest.SkipTest(f"нет PySide6: {exc}")
        cls.qapp = _require_gui_app()

    def setUp(self):
        self.h = _shared_harness()
        self.h.go("home")
        self.h.wait(80)
        self.root = self.h.window.contentItem()

    def nav(self, key):
        item = _by_name(self.root, "navItem_" + key)
        self.assertIsNotNone(item, f"нет пункта навигации {key}")
        return item

    def test_click_inactive_opens_and_active_click_is_stable(self):
        home = self.nav("home")
        self.h.click(home)
        self.assertEqual(self.h.section(), "home")
        first_page = self.h.page()
        self.assertIsNotNone(first_page)
        # повторный клик по активному разделу: та же страница, без дубля
        self.h.click(home)
        self.assertEqual(self.h.section(), "home")
        self.assertIs(self.h.page(), first_page,
                      "клик по активному разделу пересоздал страницу")
        # неактивный раздел открывается
        self.h.click(self.nav("settings"))
        self.assertEqual(self.h.section(), "settings")
        self.assertIsNotNone(self.h.page())
        self.assertIsNot(self.h.page(), first_page)

    def test_switch_away_and_back(self):
        self.h.click(self.nav("live"))
        self.assertEqual(self.h.section(), "live")
        self.h.click(self.nav("home"))
        self.assertEqual(self.h.section(), "home")
        self.h.click(self.nav("live"))
        self.assertEqual(self.h.section(), "live")
        self.assertIsNotNone(self.h.page())

    def test_rapid_clicks_land_on_last_and_do_not_block(self):
        for _ in range(5):
            self.h.click(self.nav("home"))
            self.h.click(self.nav("settings"))
        self.assertEqual(self.h.section(), "settings")
        self.h.wait(500)  # дать переходам завершиться
        self.assertEqual(self.h.section(), "settings")
        self.assertIsNotNone(self.h.page())
        self.h.click(self.nav("home"))
        self.assertEqual(self.h.section(), "home")


class ComboBindingCase(unittest.TestCase):
    """O5: AppCombo не должен разрывать биндинги потребителя."""

    @classmethod
    def setUpClass(cls):
        try:
            from PySide6.QtGui import QGuiApplication  # noqa: F401
        except Exception as exc:  # noqa: BLE001
            raise unittest.SkipTest(f"нет PySide6: {exc}")
        cls.qapp = _require_gui_app()

    def setUp(self):
        from PySide6.QtCore import QUrl
        from PySide6.QtQml import QQmlApplicationEngine
        from PySide6.QtQuick import QQuickWindow
        self.engine = QQmlApplicationEngine()
        self.engine.addImportPath(QML)
        self.engine.load(QUrl.fromLocalFile(os.path.join(
            ROOT, "tests", "qml", "AppComboProbe.qml")))
        self.window = next((o for o in self.engine.rootObjects()
                            if isinstance(o, QQuickWindow)), None)
        self.assertTrue(self.window, "стенд AppComboProbe не загрузился")
        self.window.show()
        self.wait(40)
        self.combo = _by_name(self.window.contentItem(), "probeCombo")
        self.assertIsNotNone(self.combo)

    def tearDown(self):
        from PySide6.QtTest import QTest
        self.window.setVisible(False)
        self.window.close()
        self.window.deleteLater()
        self.engine.deleteLater()
        QTest.qWait(30)

    def wait(self, ms=30):
        from PySide6.QtTest import QTest
        QTest.qWait(ms)

    def open_and_click_item(self, index):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        centre = self.combo.mapToScene(
            __import__("PySide6.QtCore", fromlist=["QPointF"]).QPointF(
                self.combo.width() / 2, 19)).toPoint()
        QTest.mouseClick(self.window, Qt.LeftButton, Qt.NoModifier, centre)
        self.wait(60)
        lists = _visual_all(
            self.window.contentItem(),
            lambda it: it.metaObject().className().startswith("QQuickListView")
            and it.isVisible() and it.property("count") == 2)
        self.assertTrue(lists, "попап AppCombo не открылся")
        view = lists[-1]
        content = view.property("contentItem")
        self.assertIsNotNone(content, "у ListView нет contentItem")
        delegates = _visual_all(
            content,
            lambda it: it.property("index") is not None
            and int(it.property("index")) == index)
        self.assertTrue(delegates, f"нет делегата {index} в попапе")
        target = delegates[0]
        p = target.mapToScene(
            __import__("PySide6.QtCore", fromlist=["QPointF"]).QPointF(
                target.width() / 2, target.height() / 2)).toPoint()
        QTest.mouseClick(self.window, Qt.LeftButton, Qt.NoModifier, p)
        self.wait(40)

    def test_selection_updates_consumer_and_keeps_binding(self):
        self.assertEqual(self.combo.property("currentIndex"), 0)
        self.open_and_click_item(1)
        self.assertEqual(self.window.property("activations"), 1)
        self.assertEqual(self.window.property("externalIndex"), 1)
        self.assertEqual(self.combo.property("currentIndex"), 1)
        # Внешнее состояние изменилось (как appState после другого экрана):
        # комбобокс обязан последовать за ним. До фикса биндинг был сломан
        # присваиванием внутри обработчика клика.
        self.window.setProperty("externalIndex", 0)
        self.window.setProperty("externalText", "Alpha")
        self.wait(20)
        self.assertEqual(self.combo.property("currentIndex"), 0,
                         "AppCombo потерял биндинг после клика")
        self.assertEqual(self.combo.property("currentText"), "Alpha")

    def test_repeated_selection_of_same_item_is_stable(self):
        self.open_and_click_item(1)
        self.open_and_click_item(1)
        self.assertEqual(self.window.property("activations"), 2)
        self.assertEqual(self.window.property("externalIndex"), 1)
        self.assertEqual(self.combo.property("currentIndex"), 1)
        # после повторов управление по-прежнему внешнее
        self.window.setProperty("externalIndex", 0)
        self.wait(20)
        self.assertEqual(self.combo.property("currentIndex"), 0)


class MotionCompositionCase(unittest.TestCase):
    """O3: один мягкий источник света у статуса, без конкурирующих лучей."""

    @classmethod
    def setUpClass(cls):
        try:
            from PySide6.QtGui import QGuiApplication  # noqa: F401
        except Exception as exc:  # noqa: BLE001
            raise unittest.SkipTest(f"нет PySide6: {exc}")
        cls.qapp = _require_gui_app()

    def setUp(self):
        self.h = _shared_harness()
        self.h.state.setMotionEnabled(True)
        self.h.state.setMotionMode("full")
        self.h.state.syncEngineState("STOPPED")
        self.h.go("home")
        self.h.wait(120)
        self.hero = next(it for it in _visual_all(
            self.h.window.contentItem(),
            lambda x: x.metaObject().className().startswith("HeroBanner")))

    def animations_running(self):
        # QML-анимации ищем по классу: обёртка QAbstractAnimation для них
        # не совпадает по типу в PySide6, но свойства running/state доступны.
        from PySide6.QtCore import QObject
        out = []
        for obj in self.hero.findChildren(QObject):
            cls = obj.metaObject().className()
            if "Animation" not in cls:
                continue
            if obj.property("running"):
                out.append(obj)
        return out

    def status_texts(self):
        return {str(it.property("text")) for it in _visual_all(
            self.hero,
            lambda x: x.metaObject().className().startswith("QQuickText")
            and x.isVisible())
            if it.property("text") is not None}

    def test_no_parallel_rays_in_hero(self):
        waves = _visual_all(
            self.h.window.contentItem(),
            lambda x: x.metaObject().className().startswith("NeonWave"))
        self.assertEqual(len(waves), 1,
                         "лучи остались в контенте: единственная волна должна "
                         "быть в сайдбаре")

    def test_single_soft_light_source(self):
        lights = _visual_all(
            self.hero,
            lambda x: x.metaObject().className().startswith("AmbientLight"))
        self.assertEqual(len(lights), 1, "у статуса должен быть один мягкий свет")

    def test_status_is_honest_for_each_engine_state(self):
        cases = {"READY": "Готов к работе", "LOADING": "Загрузка…",
                 "ERROR": "Ошибка", "STOPPED": "Остановлен"}
        for engine_state, label in cases.items():
            self.h.state.syncEngineState(engine_state)
            self.h.wait(60)
            shown = self.status_texts()
            self.assertIn(label, shown,
                          f"{engine_state}: статус «{label}» не показан ({shown})")
            for other in set(cases.values()) - {label}:
                self.assertNotIn(other, shown,
                                 f"{engine_state}: показан чужой статус «{other}»")

    def test_ambient_runs_only_in_full_motion(self):
        # Фоновые анимации разрешены только в Full (Motion.backgroundOn);
        # Balanced/Reduced/Off действительно их останавливают.
        cases = [("full", True, True), ("balanced", True, False),
                 ("reduced", True, False), ("off", False, False)]
        for mode, enabled, should_run in cases:
            self.h.state.setMotionEnabled(enabled)
            if mode != "off":
                self.h.state.setMotionMode(mode)
            self.h.wait(120)
            running = self.animations_running()
            if should_run:
                self.assertTrue(running,
                                f"{mode}: фоновая анимация не запущена")
            else:
                self.assertFalse(running,
                                 f"{mode}: остались работающие анимации ({len(running)})")
        self.h.state.setMotionEnabled(True)
        self.h.state.setMotionMode("full")


TABS = ["home", "live", "voices", "models", "settings", "history", "phrases"]


def _collect_animations(root, window):
    """Все QML-анимации окна, включая делегаты Repeater и Loader-страницы.

    QObject-иерархия не совпадает с визуальной (Loader parenting), поэтому
    обходим оба дерева. Объекты могут быть удалены между вызовами -
    isValid/guard обязательны, иначе процесс падает.
    """
    from shiboken6 import isValid
    from PySide6.QtCore import QObject

    found = {}

    def absorb(obj):
        try:
            if "Animation" in obj.metaObject().className():
                found[repr(obj)] = obj
        except RuntimeError:
            pass

    items = []
    stack = [root]
    while stack:
        item = stack.pop()
        if not isValid(item):
            continue
        items.append(item)
        try:
            stack.extend(c for c in item.childItems() if isValid(c))
        except RuntimeError:
            pass
    for item in items + [window]:
        if not isValid(item):
            continue
        try:
            children = item.findChildren(QObject)
        except RuntimeError:
            continue
        for child in children:
            if isValid(child):
                absorb(child)
    return list(found.values())


def _animation_prop(animation, name):
    try:
        return animation.property(name)
    except RuntimeError:
        return None


class MotionCoverageCase(unittest.TestCase):
    """Движение за пределами Hero: семь вкладок × Full/Balanced/Reduced/Off.

    Проверяем то, что видно без человека:
      • Off действительно гасит движение везде: ни у одной анимации на
        вкладке нет ненулевой длительности;
      • Balanced/Reduced останавливают фоновые (бесконечные) анимации;
      • Full оставляет фоновую анимацию на каждой вкладке;
      • живой индикатор реагирует на реальное состояние (LOADING), а не
        крутится всегда.
    """

    @classmethod
    def setUpClass(cls):
        try:
            from PySide6.QtGui import QGuiApplication  # noqa: F401
        except Exception as exc:  # noqa: BLE001
            raise unittest.SkipTest(f"нет PySide6: {exc}")
        cls.qapp = _require_gui_app()

    def setUp(self):
        self.h = _shared_harness()
        self.h.state.setMotionEnabled(True)
        self.h.state.setMotionMode("full")
        self.h.state.syncEngineState("STOPPED")

    def tearDown(self):
        self.h.state.setMotionEnabled(True)
        self.h.state.setMotionMode("full")
        self.h.state.syncEngineState("STOPPED")

    def animations(self):
        return _collect_animations(self.h.window.contentItem(), self.h.window)

    def test_off_has_no_motion_on_any_tab(self):
        self.h.state.setMotionEnabled(False)
        for tab in TABS:
            self.h.go(tab)
            self.h.wait(650)
            animations = self.animations()
            self.assertTrue(animations, f"{tab}: анимации не найдены - тест пуст")
            moving = [(a.metaObject().className(),
                       _animation_prop(a, "duration"))
                      for a in animations
                      if (_animation_prop(a, "duration") or 0) > 0]
            self.assertEqual(moving, [],
                             f"{tab}: Off, но длительности не нулевые: "
                             f"{moving[:10]}")

    def test_reduced_modes_stop_background_on_any_tab(self):
        for mode in ("balanced", "reduced"):
            self.h.state.setMotionEnabled(True)
            self.h.state.setMotionMode(mode)
            for tab in TABS:
                self.h.go(tab)
                self.h.wait(650)
                loops = [(a.metaObject().className(), _animation_prop(a, "loops"))
                         for a in self.animations()
                         if _animation_prop(a, "running")
                         and _animation_prop(a, "loops") == -1]
                self.assertEqual(loops, [],
                                 f"{tab}/{mode}: фоновые анимации не остановлены: "
                                 f"{loops}")

    def _looping_running(self):
        return [a for a in self.animations()
                if _animation_prop(a, "running")
                and _animation_prop(a, "loops") == -1]

    def test_full_keeps_background_on_every_tab(self):
        for tab in TABS:
            self.h.go(tab)
            self.h.wait(650)
            # Первый кадр после перехода может попасть в паузу между
            # циклами: ждём до 2 с, пока фоновая анимация реально идёт.
            loops = []
            for _ in range(20):
                loops = self._looping_running()
                if loops:
                    break
                self.h.wait(100)
            self.assertTrue(loops, f"{tab}: Full, но фоновая анимация не идёт")

    def _ambient_region(self):
        image = self.h.window.grabWindow()
        x = max(0, image.width() - 320)
        return image.copy(x, 0, min(300, image.width() - x),
                          min(260, image.height()))

    @staticmethod
    def _region_diff(a, b):
        changed = 0
        for y in range(0, a.height(), 4):
            for x in range(0, a.width(), 4):
                if a.pixel(x, y) != b.pixel(x, y):
                    changed += 1
        return changed

    def test_ambient_really_moves_and_stops(self):
        # Не только «объект анимации running», а реальные пиксели: после
        # Full -> Balanced -> Full фон обязан снова двигаться.
        self.h.go("home")
        self.h.wait(700)
        for mode, enabled, moving in (("full", True, True),
                                      ("balanced", True, False),
                                      ("reduced", True, False),
                                      ("off", False, False)):
            self.h.state.setMotionEnabled(enabled)
            if mode != "off":
                self.h.state.setMotionMode(mode)
            self.h.wait(700)
            first = self._ambient_region()
            self.h.wait(700)
            second = self._ambient_region()
            changed = self._region_diff(first, second)
            if moving:
                self.assertGreater(
                    changed, 0,
                    f"{mode}: фоновая анимация не двигает пиксели")
            else:
                self.assertEqual(
                    changed, 0, f"{mode}: фон продолжает двигаться")
        # возврат в Full после раунда режимов (регрессия restart)
        self.h.state.setMotionEnabled(True)
        self.h.state.setMotionMode("full")
        self.h.wait(700)
        first = self._ambient_region()
        self.h.wait(700)
        second = self._ambient_region()
        self.assertGreater(self._region_diff(first, second), 0,
                           "Full после смены режимов не возобновил движение")

    def test_live_indicator_reacts_to_real_state(self):
        self.h.go("home")
        self.h.wait(500)
        stopped = len([a for a in self.animations()
                       if _animation_prop(a, "running")])
        self.h.state.syncEngineState("LOADING")
        self.h.wait(400)
        loading = len([a for a in self.animations()
                       if _animation_prop(a, "running")])
        self.assertGreater(loading, stopped,
                           "LOADING должен добавлять живую индикацию")
        self.h.state.syncEngineState("STOPPED")
        self.h.wait(400)
        settled = len([a for a in self.animations()
                       if _animation_prop(a, "running")])
        self.assertLessEqual(settled, stopped,
                             "после STOPPED индикатор должен успокоиться")


class ProfileStateCase(unittest.TestCase):
    """O5: повторный выбор того же профиля не перестраивает UI."""

    @classmethod
    def setUpClass(cls):
        try:
            import app_state  # noqa: F401
        except Exception as exc:  # noqa: BLE001
            raise unittest.SkipTest(f"нет PySide6: {exc}")

    def setUp(self):
        import app_state
        self.tmp = tempfile.TemporaryDirectory()
        self._old = os.environ.get("LOCALAPPDATA")
        os.environ["LOCALAPPDATA"] = self.tmp.name
        os.environ["AURALOOM_SKIP_SETUP"] = "1"
        import studio_paths as sp
        for name in ("Alpha", "Beta"):
            os.makedirs(sp.profile_dir(name), exist_ok=True)
        saved = app_state.AppState._apply_startup_defaults
        app_state.AppState._apply_startup_defaults = lambda self: None
        self.addCleanup(setattr, app_state.AppState,
                        "_apply_startup_defaults", saved)
        self.state = app_state.AppState()
        self.addCleanup(self.state.shutdown)

    def tearDown(self):
        if self._old is None:
            os.environ.pop("LOCALAPPDATA", None)
        else:
            os.environ["LOCALAPPDATA"] = self._old
        self.tmp.cleanup()

    def test_same_profile_is_idempotent_different_profile_notifies(self):
        seen = []
        self.state.profilesChanged.connect(lambda: seen.append(1))
        self.state.setProfile("Alpha")
        self.assertEqual(len(seen), 1)
        self.state.setProfile("Alpha")
        self.assertEqual(len(seen), 1,
                         "повторный выбор профиля снова разослал profilesChanged")
        self.state.setProfile("Beta")
        self.assertEqual(len(seen), 2)
        self.assertEqual(self.state.activeProfile, "Beta")


class ModelManagerChecklistCase(unittest.TestCase):
    """O6: каталог, store/revision, состояния, отмена и повтор в UI.

    Ничего не скачивается: каталог и события загрузки инжектируются, а
    отправка команд движку подменена безопасной заглушкой.
    """

    @classmethod
    def setUpClass(cls):
        try:
            from PySide6.QtGui import QGuiApplication  # noqa: F401
        except Exception as exc:  # noqa: BLE001
            raise unittest.SkipTest(f"нет PySide6: {exc}")
        cls.qapp = _require_gui_app()

    def setUp(self):
        self.h = _shared_harness()
        self.live = self.h.live
        self.sent = []
        # Никаких реальных процессов/загрузок из теста.
        self._saved_send = self.live._send_cmd
        self.live._send_cmd = lambda payload: self.sent.append(dict(payload)) or True
        self.addCleanup(self._cleanup_live)
        self.live._downloads = {}
        self.live._catalog = [{
            "id": "check/installed-a", "type": "asr", "name": "Installed A",
            "installed": True, "state": "READY", "size_mb": 100.0,
            "disk_mb": 90.0, "ram_mb": 10.0, "vram_mb": 0.0,
            "license": "test", "direction": "", "languages": ["ru"],
            "store": "C:/models/hub",
            "path": "C:/models/hub/models--check--installed-a/snapshots/abc",
            "revision": "abcdef1234567890",
        }, {
            "id": "check/missing-b", "type": "asr", "name": "Missing B",
            "installed": False, "state": "", "size_mb": 50.0,
            "disk_mb": 0.0, "ram_mb": 5.0, "vram_mb": 0.0,
            "license": "test", "direction": "", "languages": ["ru"],
            "store": "C:/models/hub", "path": "", "revision": "",
        }]
        self.live._downloads["check/missing-b"] = {
            "id": "check/missing-b", "request": "check/missing-b",
            "state": "ERROR", "percent": 0, "mb": 0.0,
            "expected_mb": 50.0, "message": "нет сети (тест)",
        }
        self.live.catalogChanged.emit()
        self.live.downloadsChanged.emit()
        self.h.go("models")
        self.h.wait(120)

    def _cleanup_live(self):
        self.live._send_cmd = self._saved_send
        self.live._catalog = []
        self.live._downloads = {}
        self.live.catalogChanged.emit()
        self.live.downloadsChanged.emit()

    def items(self, predicate):
        return _visual_all(self.h.window.contentItem(), predicate)

    def texts(self):
        return [it.property("text") for it in self.items(
            lambda it: it.metaObject().className().startswith("QQuickText"))
            if it.property("text") is not None]

    def buttons(self):
        return [it for it in self.items(
            lambda it: it.metaObject().className().startswith("AppButton"))
            if it.isVisible()]

    def test_store_path_and_revision_are_shown(self):
        lines = [it for it in self.items(
            lambda it: it.objectName() == "modelStoreLine")
            if it.isVisible()]
        self.assertEqual(len(lines), 1,
                         "строка Model Store должна быть у установленной модели")
        text = lines[0].property("text")
        self.assertIn("C:/models/hub", text)
        self.assertIn("abcdef1234567890", text)

    def test_error_state_and_retry_are_visible(self):
        self.assertTrue(any("нет сети (тест)" in str(t) for t in self.texts()),
                        "ошибка загрузки не показана")
        retry = [b for b in self.buttons() if b.property("text") == "Повторить"]
        self.assertEqual(len(retry), 1, "нет кнопки «Повторить» после ошибки")

    def test_installed_model_offers_no_download(self):
        # Установленную модель повторно не качают: в её карточке нет ни
        # «Скачать», ни «Повторить».
        def texts_of(item):
            return [it.property("text") for it in _visual_all(
                item, lambda x: x.metaObject().className().startswith("QQuickText"))
                if it.property("text") is not None]

        cards = [c for c in self.items(lambda it: it.objectName() == "modelCard")
                 if any("Installed A" in str(t) for t in texts_of(c))]
        self.assertEqual(len(cards), 1)
        buttons = _visual_all(
            cards[0],
            lambda it: it.metaObject().className().startswith("AppButton")
            and it.isVisible())
        self.assertFalse(
            [b.property("text") for b in buttons
             if b.property("text") in ("Скачать", "Скачать снова", "Повторить")],
            "установленной модели предлагают повторную загрузку")

    def test_cancel_and_progress_events(self):
        self.live._downloads["check/missing-b"] = {
            "id": "check/missing-b", "request": "check/missing-b",
            "state": "DOWNLOADING", "percent": 42, "mb": 21.0,
            "expected_mb": 50.0, "message": "",
        }
        self.live.downloadsChanged.emit()
        self.h.wait(80)
        self.assertTrue(any("42%" in str(t) for t in self.texts()),
                        "процент загрузки не отражён в UI")
        cancel = [b for b in self.buttons() if b.property("text") == "Отменить"]
        self.assertEqual(len(cancel), 1, "нет кнопки отмены во время загрузки")
        self.h.click(cancel[0])
        self.assertEqual(self.live._downloads["check/missing-b"]["state"],
                         "CANCELLED")
        self.assertTrue(any(p.get("cmd") == "model_cancel" for p in self.sent),
                        "отмена не отправлена движку")
        # Повтор после отмены: кнопка снова предлагает скачать и стартует.
        again = [b for b in self.buttons()
                 if b.property("text") in ("Скачать", "Скачать снова")]
        self.assertTrue(again, "после отмены нет кнопки повтора")
        self.h.click(again[0])
        self.assertEqual(self.live._downloads["check/missing-b"]["state"],
                         "CONNECTING")
        self.assertTrue(any(p.get("cmd") == "model_download" for p in self.sent))


class ModelStorePathCase(unittest.TestCase):
    """O6: один Model Store и настоящая ревизия установленной модели."""

    @classmethod
    def setUpClass(cls):
        tools = os.path.join(ROOT, "tools")
        if tools not in sys.path:
            sys.path.insert(0, tools)
        try:
            import model_paths as mp
            import model_registry as mreg
        except Exception as exc:  # noqa: BLE001
            raise unittest.SkipTest(f"нет model registry: {exc}")
        cls.mp = mp
        cls.mreg = mreg

    def test_registry_and_resolver_share_one_store(self):
        self.assertEqual(self.mreg.hf_hub_dir(), self.mp.hf_hub_dir(),
                         "реестр моделей и движок смотрят в разные store")
        hub = self.mp.hf_hub_dir()
        self.assertTrue(os.path.isdir(hub), f"store не создан: {hub}")

    def test_installed_model_reports_revision_inside_store(self):
        hub = self.mp.hf_hub_dir()
        if not os.path.isdir(hub):
            self.skipTest("store пуст")
        repos = []
        for entry in sorted(os.listdir(hub)):
            if entry.startswith("models--"):
                repos.append(entry[len("models--"):].replace("--", "/"))
        installed = [r for r in repos if self.mreg.installed(r)]
        if not installed:
            self.skipTest("в store нет установленных моделей")
        repo = installed[0]
        revision = self.mreg.local_revision(repo)
        self.assertTrue(revision, f"{repo}: ревизия не определена")
        snap = self.mreg.snapshot_dir(repo)
        self.assertTrue(snap and os.path.realpath(snap).lower().startswith(
            os.path.realpath(hub).lower()),
            f"{repo}: снапшот вне единого store")



if __name__ == "__main__":
    unittest.main()
