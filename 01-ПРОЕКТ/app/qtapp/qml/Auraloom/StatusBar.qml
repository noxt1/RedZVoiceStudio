import QtQuick
import Auraloom 1.0

/// Нижняя строка состояния из референсов:
/// слева версия, по центру «все системы в порядке», справа наушники.
Rectangle {
    id: root

    implicitHeight: Theme.statusBarHeight
    color: Theme.statusBar

    Rectangle {
        height: 1
        anchors.top: parent.top
        anchors.left: parent.left
        anchors.right: parent.right
        color: Theme.border
    }

    Row {
        anchors.left: parent.left
        anchors.leftMargin: Theme.spaceMD
        anchors.verticalCenter: parent.verticalCenter
        spacing: Theme.spaceXS

        LogoMark { size: 20; withTile: false; glow: 0.0 }

        Text {
            anchors.verticalCenter: parent.verticalCenter
            text: brandName + "  v" + window.version
            color: Theme.textMuted
            font.family: Theme.fontFamilyMono
            font.pixelSize: Theme.fontTinyPx
        }
    }

    Row {
        anchors.centerIn: parent
        spacing: Theme.spaceXS

        Rectangle {
            width: 8
            height: 8
            radius: 4
            anchors.verticalCenter: parent.verticalCenter
            color: appState.engineState === "READY" ? Theme.success
                 : (appState.engineState === "LOADING" ? Theme.warning
                    : (appState.engineState === "ERROR" ? Theme.danger : Theme.textMuted))
            Behavior on color { ColorAnimation { duration: Motion.dur(Motion.cardState) } }

            // Пульс только при реальной загрузке движка.
            SequentialAnimation on opacity {
                running: appState.engineState === "LOADING" && Motion.enabled
                loops: Animation.Infinite
                alwaysRunToEnd: true
                NumberAnimation { to: 0.3; duration: Motion.dur(Motion.pulse); easing.type: Easing.InOutSine }
                NumberAnimation { to: 1.0; duration: Motion.dur(Motion.pulse); easing.type: Easing.InOutSine }
            }
        }
        Text {
            anchors.verticalCenter: parent.verticalCenter
            text: appState.engineState === "READY" ? "Все системы в порядке"
                 : (appState.engineState === "LOADING" ? "Загрузка моделей…"
                    : (appState.engineState === "ERROR" ? "Ошибка движка" : "Движок остановлен"))
            color: Theme.textSecondary
            font.family: Theme.fontFamilyText
            font.pixelSize: Theme.fontTinyPx
        }
    }

    Row {
        anchors.right: parent.right
        anchors.rightMargin: Theme.spaceMD
        anchors.verticalCenter: parent.verticalCenter
        spacing: 7

        Icon {
            anchors.verticalCenter: parent.verticalCenter
            source: "icons/volume.svg"
            color: appState.bridgeOn ? Theme.accentCyan : Theme.textMuted
            size: 15
            Behavior on color { ColorAnimation { duration: Motion.dur(Motion.cardState) } }
        }
        Text {
            anchors.verticalCenter: parent.verticalCenter
            text: appState.bridgeOn ? "Мост в кабель: включён" : "Мост в кабель: выключен"
            color: appState.bridgeOn ? Theme.textSecondary : Theme.textMuted
            font.family: Theme.fontFamilyText
            font.pixelSize: Theme.fontTinyPx
        }
    }
}
