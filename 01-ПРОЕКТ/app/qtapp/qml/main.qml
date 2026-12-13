import QtQuick
import QtQuick.Window
import Auraloom 1.0

/// Главное окно Auraloom (Qt Quick) — по референсу:
///   • слева сайдбар: вывеска приложения + навигация + закатное свечение
///   • справа страница (Главная / Голоса / Настройки / История / Живой перевод)
///   • снизу общий футер: состояние приложения, ASR · MT · TTS, версия
Window {
    id: window

    width: 1600
    height: 960
    // окно можно и развернуть, и сузить: раскладка адаптивная
    minimumWidth: 1120
    minimumHeight: 720
    visible: true
    color: Theme.bg
    title: brandName
    // настройка «Режим экрана»
    visibility: appState.fullscreen ? Window.FullScreen : Window.Windowed

    property string section: "home"
    // Ошибка инициализации, которую показал сторожевой таймер (main.py).
    // Пустая строка = всё в порядке; баннер виден при непустом значении.
    property string startupWarning: ""
    // текущая страница в Loader (для проверок/диагностики)
    readonly property var currentPage: pageLoader.item
    // направление перехода по разделам (для слайда влево/вправо)
    property int lastNavIndex: 0
    // предыдущие состояния для коротких звуков интерфейса
    property string prevEngineState: appState.engineState
    property string prevTtsState: liveEngine.ttsState

    readonly property int navIndex: {
        for (var i = 0; i < navItems.length; i++)
            if (navItems[i].key === window.section) return i
        return 0
    }

    readonly property var navItems: [
        { "key": "home",     "icon": "icons/home.svg",      "label": "Главная" },
        { "key": "live",     "icon": "icons/wave.svg",      "label": "Перевод" },
        { "key": "voices",   "icon": "icons/mic.svg",       "label": "Голос" },
        { "key": "models",   "icon": "icons/layers.svg",    "label": "Модели" },
        { "key": "settings", "icon": "icons/settings.svg",  "label": "Настройки" },
        { "key": "history",  "icon": "icons/history.svg",   "label": "История" },
        { "key": "phrases",  "icon": "icons/bolt.svg",      "label": "Фразы" }
    ]

    readonly property string version: "1.0.0"

    Rectangle {
        anchors.fill: parent
        gradient: Theme.gradAppBg
    }

    // ==================================================================
    // Сайдбар
    // ==================================================================
    Rectangle {
        id: sidebar
        // 208 px preferred (диапазон 196…224), доля 0.13 от ширины окна
        width: Math.max(Theme.sidebarWidthMin,
                        Math.min(Theme.sidebarWidthMax, Math.round(window.width * 0.13)))
        anchors.top: parent.top
        anchors.bottom: statusbar.top
        anchors.left: parent.left
        color: Theme.sidebar

        Rectangle {
            width: 1
            anchors.right: parent.right
            anchors.top: parent.top
            anchors.bottom: parent.bottom
            color: Theme.border
        }

        Column {
            anchors.fill: parent

            // ---------- вывеска ----------
            Item {
                width: parent.width
                height: 182

                Column {
                    anchors.centerIn: parent
                    spacing: 4

                    LogoMark {
                        size: 66
                        anchors.horizontalCenter: parent.horizontalCenter
                    }

                    Item { width: 1; height: 4 }

                    Text {
                        text: brandShort
                        anchors.horizontalCenter: parent.horizontalCenter
                        color: Theme.textPrimary
                        font.family: Theme.fontFamilyBrand
                        font.pixelSize: 31
                        font.weight: Theme.weightSemiBold
                        font.letterSpacing: 0.4
                    }
                    Text {
                        text: brandTagline
                        anchors.horizontalCenter: parent.horizontalCenter
                        color: Theme.textMuted
                        font.family: Theme.fontFamilyText
                        font.pixelSize: 11
                        font.letterSpacing: 0.6
                    }
                }
            }

            // ---------- навигация ----------
            Item {
                id: navHost
                x: 12
                width: parent.width - 24
                height: navColumn.height

                readonly property int activeIndex: window.navIndex

                // неоновый указатель активного раздела: плавно переезжает
                Rectangle {
                    id: navIndicator
                    objectName: "navIndicator"
                    width: parent.width
                    height: Theme.navItemHeight
                    radius: Theme.navIndicatorRadius
                    gradient: Theme.gradNavActive
                    y: navHost.activeIndex * (Theme.navItemHeight + Theme.navItemSpacing)
                    opacity: Motion.enabled ? 0.92 : 0.85
                    border.color: Theme.accent
                    border.width: 0
                    Behavior on y {
                        NumberAnimation {
                            duration: Motion.dur(Motion.navIndicator)
                            easing.type: Easing.OutCubic
                        }
                    }
                }

                Column {
                    id: navColumn
                    width: parent.width
                    spacing: Theme.navItemSpacing

                Repeater {
                    id: navRepeater
                    model: window.navItems

                    delegate: Item {
                        id: navItem
                        objectName: "navItem_" + modelData.key
                        width: navColumn.width
                        height: Theme.navItemHeight

                        readonly property bool active: window.section === modelData.key
                        property bool hovered: false

                        // клавиатура: Tab заходит в навигацию, стрелки ходят по пунктам,
                        // Enter/Space открывают раздел
                        activeFocusOnTab: true
                        Keys.onDownPressed: {
                            var next = navRepeater.itemAt(Math.min(index + 1, navRepeater.count - 1))
                            if (next) next.forceActiveFocus()
                        }
                        Keys.onUpPressed: {
                            var prev = navRepeater.itemAt(Math.max(index - 1, 0))
                            if (prev) prev.forceActiveFocus()
                        }
                        Keys.onReturnPressed: window.section = modelData.key
                        Keys.onEnterPressed: window.section = modelData.key
                        Keys.onSpacePressed: window.section = modelData.key

                        Rectangle {
                            anchors.fill: parent
                            radius: Theme.navIndicatorRadius
                            color: (navItem.hovered || navItem.activeFocus)
                                   && !navItem.active ? Theme.surface1 : "transparent"
                            border.color: navItem.activeFocus ? Theme.accent : "transparent"
                            border.width: navItem.activeFocus ? 1 : 0

                            Behavior on color { ColorAnimation { duration: Motion.dur(Motion.hover) } }

                            // Свечение только у активного пункта и только в Full:
                            // MultiEffect на каждый пункт зря грузил GPU.
                            Glow {
                                anchors.fill: parent
                                glowColor: Theme.accent
                                intensity: Theme.glowNavIntensity
                                spread: Theme.glowNavSpread
                                cornerRadius: Theme.navIndicatorRadius
                                visible: navItem.active && Motion.glowOn
                            }
                        }

                        Row {
                            anchors.left: parent.left
                            anchors.leftMargin: Theme.navHPadding
                            anchors.verticalCenter: parent.verticalCenter
                            spacing: Theme.spaceSM

                            Icon {
                                source: modelData.icon
                                color: navItem.active ? Theme.textPrimary : Theme.textSecondary
                                size: Theme.navIconSize
                                Behavior on color { ColorAnimation { duration: Motion.dur(Motion.indicator) } }
                            }
                            Text {
                                text: modelData.label
                                color: navItem.active ? Theme.textPrimary : Theme.textSecondary
                                font.family: Theme.fontFamilyText
                                font.pixelSize: Theme.fontBodyPx
                                font.weight: navItem.active ? Theme.weightSemiBold : Theme.weightMedium
                                font.letterSpacing: Theme.letterSpacingNav
                                anchors.verticalCenter: parent.verticalCenter
                                Behavior on color { ColorAnimation { duration: Motion.dur(Motion.indicator) } }
                            }
                        }

                        MouseArea {
                            anchors.fill: parent
                            hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onEntered: navItem.hovered = true
                            onExited: navItem.hovered = false
                            onClicked: {
                                // Клик по уже открытому разделу детерминирован:
                                // страница не пересоздаётся и не блокируется.
                                if (window.section !== modelData.key)
                                    window.section = modelData.key
                            }
                        }
                    }
                }
                }
            }

            Item { width: 1; height: 14 }

            // ---------- закатное свечение внизу ----------
            Item {
                width: parent.width
                height: Math.max(150, sidebar.height - 182 - 372 - 18)
                clip: true

                Rectangle {
                    anchors.fill: parent
                    gradient: Gradient {
                        GradientStop { position: 0.0; color: "transparent" }
                        GradientStop { position: 0.6; color: Theme.surface0 }
                        GradientStop { position: 1.0; color: Theme.accentDeep }
                    }
                    opacity: 0.55
                }

                Rectangle {
                    width: 180
                    height: 180
                    radius: width / 2
                    color: Theme.accentCyan
                    opacity: 0.10
                    anchors.horizontalCenter: parent.horizontalCenter
                    anchors.bottom: parent.bottom
                    anchors.bottomMargin: -70
                }

                NeonWave {
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.bottom: parent.bottom
                    height: 90
                    opacityBoost: 0.55
                }

                EngineBadge {
                    width: parent.width - 24
                    height: 104
                    anchors.horizontalCenter: parent.horizontalCenter
                    anchors.bottom: parent.bottom
                    anchors.bottomMargin: 12
                }
            }
        }
    }

    // ==================================================================
    // Содержимое
    // ==================================================================
    function enterPage() {
        var idx = window.navIndex
        var direction = idx >= window.lastNavIndex ? 1 : -1
        window.lastNavIndex = idx
        pageLoader.opacity = 0
        pageShift.x = Motion.enabled ? Motion.pageSlideDistance * direction : 0
        pageEnter.restart()
    }

    ParallelAnimation {
        id: pageEnter
        NumberAnimation {
            target: pageLoader
            property: "opacity"
            to: 1
            duration: Motion.reveal(Motion.pageFade)
            easing.type: Easing.OutCubic
        }
        NumberAnimation {
            target: pageShift
            property: "x"
            to: 0
            duration: Motion.reveal(Motion.pageSlide)
            easing.type: Easing.OutCubic
        }
    }
    // фирменное свечение под содержимым страницы
    Item {
        id: contentBackground
        anchors.left: sidebar.right
        anchors.top: parent.top
        anchors.right: parent.right
        anchors.bottom: statusbar.top
        clip: true

        Rectangle {
            anchors.fill: parent
            gradient: Theme.gradAppBg
        }

        Rectangle {
            id: ambientOrb
            width: Theme.ambientOrbSize
            height: Theme.ambientOrbSize
            radius: width / 2
            x: parent.width - 260
            color: Theme.accent
            opacity: Theme.ambientOrbOpacity
            // Медленный дрейф только в Full Motion: в остальных режимах
            // свечение статично и не тратит кадры.
            y: -300
            // Явный start/stop по смене режима: биндинга `running` было мало -
            // после Full -> Balanced -> Full анимация не перезапускалась
            // (проверено сравнением кадров), и фон оставался замершим.
            NumberAnimation {
                id: ambientDrift
                target: ambientOrb
                property: "y"
                loops: Animation.Infinite
                from: -300
                to: -270
                duration: Motion.ambient(Motion.ambientDrift)
                easing.type: Easing.InOutSine
            }
            Connections {
                target: Motion
                function onBackgroundOnChanged() {
                    if (Motion.backgroundOn) ambientDrift.restart()
                    else ambientDrift.stop()
                }
            }
            Component.onCompleted: if (Motion.backgroundOn) ambientDrift.start()
        }

        // O3: мягкий рассеянный свет вместо пучка тонких лучей, который
        // конкурировал со статусом «Готов к работе» на Главной.
        AmbientLight {
            anchors.right: parent.right
            anchors.top: parent.top
            anchors.margins: -40
            width: Math.min(720, parent.width * 0.6)
            height: 300
            intensity: 0.12
            lightColor: Theme.accent
        }

        // Глубина фона: два спокойных цветовых поля. Без них полупрозрачные
        // карточки нечем «просвечивать» и стекло выглядит плоской заливкой.
        AmbientLight {
            anchors.left: parent.left
            anchors.bottom: parent.bottom
            anchors.margins: -80
            width: Math.min(620, parent.width * 0.55)
            height: 420
            intensity: 0.13
            lightColor: Theme.accentPurple
        }
        AmbientLight {
            anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter
            anchors.rightMargin: -60
            width: Math.min(520, parent.width * 0.45)
            height: 380
            intensity: 0.09
            lightColor: Theme.accentCyan
        }
    }

    // Один проход размытия фона: стеклянные поверхности выше читают его
    // сквозь свою полупрозрачность (настоящий frosted-glass backdrop).
    GlassBackdrop {
        anchors.fill: contentBackground
        source: contentBackground
        animated: true
    }

    Loader {
        id: pageLoader
        anchors.left: sidebar.right
        anchors.top: parent.top
        anchors.right: parent.right
        anchors.bottom: statusbar.top
        // поля страницы тоже адаптивные: на большом экране воздуха больше
        anchors.margins: Math.round(Math.min(22, Math.max(12, window.width * 0.012)))
        asynchronous: false

        source: {
            if (window.section === "voices") return "pages/VoicesPage.qml"
            if (window.section === "settings") return "pages/SettingsPage.qml"
            if (window.section === "history") return "pages/HistoryPage.qml"
            if (window.section === "phrases") return "pages/PhrasesPage.qml"
            if (window.section === "live") return "pages/LivePage.qml"
            if (window.section === "models") return "pages/ModelsPage.qml"
            return "pages/HomePage.qml"
        }

        onSourceChanged: window.enterPage()
        Component.onCompleted: window.enterPage()
        onItemChanged: {
            if (typeof startupTrace !== "undefined" && startupTrace)
                startupTrace.event_detail("MAIN_CONTENT_INITIALIZED",
                    "section=" + window.section + " item=" + String(item))
        }

        transform: Translate { id: pageShift; x: 0 }
    }

    // Мастер первого запуска: полностью перекрывает интерфейс, пока не
    // пройден (setup_done в ui_settings.json). Загружается лениво, чтобы
    // не тратить память после настройки.
    Loader {
        anchors.fill: parent
        z: 200
        active: appState.setupNeeded
        source: "pages/SetupWizard.qml"
    }

    // страница просит перейти в другой раздел («Все записи →»)
    Connections {
        target: pageLoader.item
        ignoreUnknownSignals: true
        function onNavigate(key) { window.section = key }
    }

    Connections {
        target: appState
        function onStatusMessage(text, kind) {
            // настройка «Показывать подсказки»: информационные тосты можно выключить
            if (kind === "info" && !appState.hintsOn) return
            toast.show(text, kind)
            if (kind === "err") uiSound.play("error")
            else if (kind === "warn") uiSound.play("warning")
        }
        function onEngineStateChanged() {
            var now = appState.engineState
            if (now === "READY" && window.prevEngineState !== "READY")
                uiSound.play("engineReady")
            else if (now === "ERROR" && window.prevEngineState !== "ERROR")
                uiSound.play("error")
            window.prevEngineState = now
        }
        // Устройства могли подключить/отключить: заново выбираем обычный
        // выход для звуков (никогда не кабель).
        function onDevicesChanged() { uiSound.refreshDevices() }
    }

    Connections {
        target: voiceController
        function onStatusMessage(text, kind) { toast.show(text, kind) }
        function onRecordingChanged(on) {
            uiSound.play(on ? "recordStart" : "recordEnd")
        }
    }

    Connections {
        target: liveEngine
        function onErrorMessage(msg) {
            toast.show(msg, "err")
            uiSound.play("error")
        }
        // Служебные строки движка (torch/warnings с путями) пишутся в лог,
        // а не всплывают поверх интерфейса — раньше они закрывали страницу.
        function onLogLine(line) { console.debug(line) }
        function onTtsStateChanged() {
            var now = liveEngine.ttsState
            if (now === "LOADING" && window.prevTtsState === "READY")
                uiSound.play("engineSwitch")
            else if (now === "READY" && window.prevTtsState === "WARMING")
                uiSound.play("engineReady")
            window.prevTtsState = now
        }
        function onTranslationStarted() { uiSound.play("synthStart") }
        function onTranslationFinished() { uiSound.play("synthEnd") }
        function onModelInstalled(id) { uiSound.play("modelInstalled") }
    }

    // Один короткий звук запуска; при выключенных звуках UiSound молчит сам.
    Timer {
        interval: 400
        running: true
        repeat: false
        onTriggered: uiSound.play("launch")
    }

    // ==================================================================
    // Строка состояния
    // ==================================================================
    StatusBar {
        id: statusbar
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        height: Theme.statusBarHeight
    }

    Toast {
        id: toast
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.bottom: statusbar.top
        anchors.bottomMargin: Theme.spaceLG
    }

    // Стартовая заставка: только показ, без ожидания моделей.
    // AURALOOM_DEBUG_NO_STARTUP_VEIL=1 (диагностика) исключает её.
    StartupVeil {
        id: startupVeil
        objectName: "startupVeil"
        z: 150
        visible: !startupVeilDisabled
        onFinished: visible = false
    }

    Keys.onPressed: (event) => {
        if (!startupVeilDisabled && !startupVeil.done)
            startupVeil.skip()
    }

    // ==================================================================
    // Ошибка старта: видимый текст вместо «пустого» экрана
    // ==================================================================
    Rectangle {
        id: startupWarningBanner
        objectName: "startupWarningBanner"
        z: 300
        visible: window.startupWarning !== ""
        width: Math.min(760, window.width - 320)
        height: Math.max(44, warnLabel.implicitHeight + 20)
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.top: parent.top
        anchors.topMargin: 14
        radius: 10
        color: "#CC2A1216"          // dangerDeep с альфой
        border.width: 1
        border.color: Theme.danger

        Text {
            id: warnLabel
            anchors.fill: parent
            anchors.margins: 10
            text: window.startupWarning
            color: Theme.textPrimary
            font.family: Theme.fontFamilyText
            font.pixelSize: 12
            wrapMode: Text.WordWrap
            verticalAlignment: Text.AlignVCenter
        }

        MouseArea {
            anchors.fill: parent
            cursorShape: Qt.PointingHandCursor
            onClicked: window.startupWarning = ""
        }
    }

    // Единая система движения: единственная реализация вывода флагов —
    // Motion.apply(appState). Список ниже перезапускает её при изменениях.
    readonly property var motionInputs: [
        appState.motionEnabled,
        appState.effectiveMotionMode,
        appState.motionSpeed,
        appState.backgroundEffects
    ]
    onMotionInputsChanged: Motion.apply(appState)
    Component.onCompleted: {
        Motion.apply(appState)
        if (typeof startupTrace !== "undefined" && startupTrace)
            startupTrace.event_detail("MAIN_WINDOW_QML_COMPLETED",
                "section=" + window.section + " window=" + String(window)
                + " visible=" + window.visible + " size=" + window.width + "x" + window.height)
    }
    onStartupWarningChanged: {
        if (typeof startupTrace !== "undefined" && startupTrace)
            startupTrace.event_detail("STARTUP_WARNING_SET", window.startupWarning)
    }
}
