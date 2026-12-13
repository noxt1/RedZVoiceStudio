import QtQuick
import Auraloom 1.0

/// Стартовый экран: появление логотипа, мягкое свечение и ЖИВЫЕ статусы
/// компонентов (интерфейс, аудио, мост, клавиши, движок, IPC).
///
/// Это только заставка: она ничего не запускает и ничего не ждёт. Модели
/// грузятся своим ходом, статусы обновляются по мере реальной готовности,
/// а заставка гаснет сама через короткую анимацию (или по клику/клавише).
Item {
    id: root

    anchors.fill: parent
    z: 500

    /// Заставка закончилась (главное окно полностью доступно).
    signal finished()

    property bool done: false
    property bool skipping: false
    readonly property bool interactive: !root.done
    /// Принудительное завершение извне (сторожевой таймер Python).
    /// Нужно, потому что заставка завершается только анимациями: если
    /// анимационный драйвер QML не продвигается, она висит навсегда.
    property bool forceFinish: false
    property string failureReason: ""
    onForceFinishChanged: {
        _trace("STARTUP_VEIL_FORCE_FINISH_SIGNAL", "forceFinish=" + root.forceFinish)
        if (root.forceFinish) root.finishNow("forceFinish")
    }
    onDoneChanged: _trace("STARTUP_VEIL_DONE_CHANGED", "done=" + root.done)
    Component.onCompleted: _trace("STARTUP_VEIL_CREATED", _describe())

    // Диагностика в startup.log; молчит в тестовых QML-харнесах без моста.
    function _describe() {
        return String(root) + " objectName=" + root.objectName
               + " visible=" + root.visible + " opacity=" + root.opacity
               + " z=" + root.z + " done=" + root.done
               + " parent=" + String(root.parent)
    }

    function _trace(name, detail) {
        if (typeof startupTrace === "undefined" || !startupTrace) return
        startupTrace.event_detail(name, String(detail || ""))
    }

    // ----- реальные статусы: ничего заранее не считается готовым -----
    readonly property var rows: [
        {
            "label": "Интерфейс",
            "value": "Qt Quick · готов",
            "state": "ready"
        },
        {
            "label": "Аудио",
            "value": appState.inputDevices.length > 0
                     || appState.outputDevices.length > 0
                     ? "устройства найдены" : "нет устройств",
            "state": appState.inputDevices.length > 0
                     || appState.outputDevices.length > 0 ? "ready" : "warn"
        },
        {
            "label": "Мост в кабель",
            "value": appState.bridgeOn ? "включён" : "выключен",
            "state": appState.bridgeOn ? "ready" : "idle"
        },
        {
            "label": "Быстрые клавиши",
            "value": appState.hotkeysOn ? "активны"
                     : (appState.hotkeyStatus === "error" ? "ошибка" : "выключены"),
            "state": appState.hotkeysOn ? "ready"
                     : (appState.hotkeyStatus === "error" ? "error" : "idle")
        },
        {
            "label": "Движок",
            "value": appState.engineState === "READY" ? "готов"
                     : (appState.engineState === "LOADING" ? "загрузка моделей…"
                        : (appState.engineState === "ERROR" ? "ошибка" : "запустится по кнопке")),
            "state": appState.engineState === "READY" ? "ready"
                     : (appState.engineState === "LOADING" ? "loading"
                        : (appState.engineState === "ERROR" ? "error" : "idle"))
        },
        {
            "label": "IPC",
            "value": appState.engineState === "READY" || appState.bridgeOn
                     ? "связь GUI ↔ движок" : "ожидает движок",
            "state": appState.engineState === "READY" || appState.bridgeOn
                     ? "ready" : "idle"
        }
    ]

    function dotColor(state) {
        if (state === "ready") return Theme.success
        if (state === "loading") return Theme.warning
        if (state === "error") return Theme.danger
        if (state === "warn") return Theme.warning
        return Theme.textMuted
    }

    function skip() {
        if (root.done || root.skipping)
            return
        root.skipping = true
        intro.stop()
        outro.restart()
    }

    /// Немедленно закончить заставку без анимаций (аварийный путь).
    function finishNow(reason) {
        if (root.done)
            return
        _trace("STARTUP_VEIL_FINISH_NOW_ENTERED", "reason=" + reason + " " + _describe())
        root.failureReason = String(reason || "")
        intro.stop()
        outro.stop()
        center.opacity = 0
        veil.opacity = 0
        root.done = true
        root.visible = false
        _trace("STARTUP_VEIL_FINISH_NOW_DONE",
               "done=" + root.done + " visible=" + root.visible
               + " veilOpacity=" + veil.opacity
               + " centerOpacity=" + center.opacity
               + " z=" + root.z + " " + _describe())
        root.finished()
    }

    // ----- подложка: тёмное стекло, гаснет последней -----
    Rectangle {
        id: veil
        anchors.fill: parent
        gradient: Theme.gradAppBg
        opacity: 1.0

        // мягкая аура: 0.14–0.35 по гайду
        Rectangle {
            width: 620
            height: 620
            radius: width / 2
            anchors.centerIn: parent
            anchors.verticalCenterOffset: -40
            color: Theme.accent
            opacity: 0.30
            Behavior on opacity { NumberAnimation { duration: Motion.reveal(Motion.base) } }
        }

        // верхняя стеклянная кромка заставки
        Rectangle {
            anchors.top: parent.top
            anchors.left: parent.left
            anchors.right: parent.right
            height: 1
            gradient: Gradient {
                orientation: Gradient.Horizontal
                GradientStop { position: 0.0; color: "transparent" }
                GradientStop { position: 0.5; color: Theme.borderGlass }
                GradientStop { position: 1.0; color: "transparent" }
            }
            opacity: Motion.glowOn ? 1.0 : 0.4
        }
    }

    // ----- центральная композиция -----
    Column {
        id: center
        anchors.centerIn: parent
        spacing: 8

        Item {
            id: logoWrap
            width: 112
            height: 112
            anchors.horizontalCenter: parent.horizontalCenter
            opacity: 0
            scale: 0.86

            Rectangle {
                id: halo
                anchors.centerIn: parent
                width: parent.width * 0.92
                height: width
                radius: width / 2
                color: Theme.accent
                opacity: 0
            }

            LogoMark {
                anchors.centerIn: parent
                size: 88
                glow: 0.8
            }
        }

        Text {
            id: brand
            anchors.horizontalCenter: parent.horizontalCenter
            text: brandShort
            color: Theme.textPrimary
            font.family: Theme.fontFamilyBrand
            font.pixelSize: 36
            font.weight: Theme.weightSemiBold
            font.letterSpacing: 0.6
            opacity: 0
        }

        Text {
            id: tagline
            anchors.horizontalCenter: parent.horizontalCenter
            text: brandTagline
            color: Theme.textMuted
            font.family: Theme.fontFamilyText
            font.pixelSize: 12
            font.letterSpacing: 0.6
            opacity: 0
        }

        Item { width: 1; height: 18 }

        // ----- строки статусов: значение появляется, когда оно реально есть -----
        Column {
            id: rowsColumn
            anchors.horizontalCenter: parent.horizontalCenter
            spacing: 6
            opacity: 0

            Repeater {
                model: root.rows
                delegate: Row {
                    id: statusRow
                    anchors.horizontalCenter: parent.horizontalCenter
                    spacing: 10

                    readonly property string rowState: String(modelData.state || "idle")
                    readonly property bool ready: rowState === "ready"

                    Rectangle {
                        width: 7
                        height: 7
                        radius: 3.5
                        anchors.verticalCenter: parent.verticalCenter
                        color: root.dotColor(statusRow.rowState)

                        SequentialAnimation on opacity {
                            running: statusRow.rowState === "loading" && Motion.enabled
                            loops: Animation.Infinite
                            alwaysRunToEnd: true
                            NumberAnimation { to: 0.25; duration: Motion.dur(Motion.pulse); easing.type: Easing.InOutSine }
                            NumberAnimation { to: 1.0; duration: Motion.dur(Motion.pulse); easing.type: Easing.InOutSine }
                        }
                        Behavior on color {
                            ColorAnimation { duration: Motion.dur(Motion.base) }
                        }
                    }

                    Text {
                        text: modelData.label
                        width: 140
                        color: statusRow.ready ? Theme.textSecondary : Theme.textMuted
                        font.family: Theme.fontFamilyText
                        font.pixelSize: 12
                    }

                    Text {
                        text: modelData.value
                        color: statusRow.rowState === "error" ? Theme.danger
                             : (statusRow.ready ? Theme.textPrimary : Theme.textMuted)
                        font.family: Theme.fontFamilyText
                        font.pixelSize: 12
                        font.weight: statusRow.ready ? Theme.weightMedium : Theme.weightRegular
                        Behavior on color {
                            ColorAnimation { duration: Motion.dur(Motion.base) }
                        }
                    }
                }
            }
        }

        // ----- ошибка движка: видна сразу и полностью -----
        Text {
            id: errorText
            anchors.horizontalCenter: parent.horizontalCenter
            width: Math.min(560, root.width - 80)
            visible: appState.engineState === "ERROR" && appState.engineError !== ""
            text: visible ? appState.engineError : ""
            color: Theme.danger
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.WordWrap
            font.family: Theme.fontFamilyText
            font.pixelSize: 11
            opacity: visible ? 1 : 0
            Behavior on opacity { NumberAnimation { duration: Motion.dur(Motion.base) } }
        }

        Item { width: 1; height: 10 }

        Text {
            id: hint
            anchors.horizontalCenter: parent.horizontalCenter
            text: "нажмите, чтобы продолжить"
            color: Theme.textMuted
            font.family: Theme.fontFamilyText
            font.pixelSize: 10
            opacity: 0
        }
    }

    // ----- анимация появления: короткая и не ждёт ничего, кроме себя -----
    SequentialAnimation {
        id: intro
        running: true

        ParallelAnimation {
            NumberAnimation {
                target: logoWrap
                property: "opacity"
                from: 0; to: 1
                duration: Motion.reveal(Motion.startup)
                easing.type: Easing.OutCubic
            }
            NumberAnimation {
                target: logoWrap
                property: "scale"
                from: 0.86; to: 1.0
                duration: Motion.reveal(Motion.startup)
                easing.type: Easing.OutBack
            }
            NumberAnimation {
                target: halo
                property: "opacity"
                from: 0; to: 0.35
                duration: Motion.reveal(Motion.startup)
                easing.type: Easing.OutCubic
            }
            NumberAnimation {
                target: brand
                property: "opacity"
                from: 0; to: 1
                duration: Motion.reveal(Motion.base)
            }
            NumberAnimation {
                target: tagline
                property: "opacity"
                from: 0; to: 1
                duration: Motion.reveal(Motion.base)
            }
        }

        NumberAnimation {
            target: rowsColumn
            property: "opacity"
            from: 0; to: 1
            duration: Motion.reveal(Motion.base)
            easing.type: Easing.OutCubic
        }
        NumberAnimation {
            target: hint
            property: "opacity"
            from: 0; to: 0.8
            duration: Motion.reveal(Motion.fast)
        }

        // короткая пауза, чтобы прочитать статусы; это НЕ ожидание моделей
        PauseAnimation { duration: Motion.enabled ? Motion.dur(Motion.panel) : 0 }

        ScriptAction { script: outro.restart() }
    }

    SequentialAnimation {
        id: outro

        NumberAnimation {
            target: center
            property: "opacity"
            from: 1; to: 0
            duration: Motion.reveal(Motion.fast)
        }
        NumberAnimation {
            target: veil
            property: "opacity"
            from: 1; to: 0
            duration: Motion.reveal(Motion.base)
            easing.type: Easing.InCubic
        }
        ScriptAction {
            script: {
                root.done = true
                root.finished()
            }
        }
    }

    Behavior on opacity { NumberAnimation { duration: Motion.reveal(Motion.fast) } }

    MouseArea {
        anchors.fill: parent
        enabled: root.interactive
        acceptedButtons: Qt.LeftButton | Qt.RightButton
        // Пропускаем клик дальше: заставка не должна «съедать» нажатие.
        onPressed: (mouse) => {
            root.skip()
            mouse.accepted = false
        }
    }
}
