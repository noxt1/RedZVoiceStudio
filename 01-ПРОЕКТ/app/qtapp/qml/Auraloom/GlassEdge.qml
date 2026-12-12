import QtQuick
import Auraloom 1.0

/// Световая кромка стеклянной поверхности: верхний блик, боковые отблески и
/// нижняя внутренняя тень. Один компонент вместо копии градиента в каждом
/// элементе (Q-15 в QML_QUALITY_REPORT).
///
/// Кладётся поверх заливки и не перехватывает ввод: это только рисование.
Item {
    id: root

    property color edgeColor: Theme.borderGlass
    property real edgeOpacity: Motion.glowOn ? 1.0 : 0.4
    property bool sideReflections: true
    property bool bottomShadow: true
    property real edgeInset: 1

    Rectangle {
        anchors.top: parent.top
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.margins: root.edgeInset
        height: 1
        radius: 1
        gradient: Gradient {
            orientation: Gradient.Horizontal
            GradientStop { position: 0.0; color: "transparent" }
            GradientStop { position: 0.5; color: root.edgeColor }
            GradientStop { position: 1.0; color: "transparent" }
        }
        opacity: root.edgeOpacity
    }

    Rectangle {
        anchors.left: parent.left
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        anchors.margins: root.edgeInset
        width: 1
        radius: 1
        visible: root.sideReflections
        gradient: Gradient {
            GradientStop { position: 0.0; color: Theme.glassReflection }
            GradientStop { position: 0.45; color: "transparent" }
            GradientStop { position: 1.0; color: "#0AFFFFFF" }
        }
        opacity: Motion.glowOn ? 0.8 : 0.3
    }

    Rectangle {
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        anchors.margins: root.edgeInset
        width: 1
        radius: 1
        visible: root.sideReflections
        gradient: Gradient {
            GradientStop { position: 0.0; color: "#08FFFFFF" }
            GradientStop { position: 0.55; color: "transparent" }
            GradientStop { position: 1.0; color: "#06FFFFFF" }
        }
        opacity: Motion.glowOn ? 0.7 : 0.25
    }

    Rectangle {
        anchors.bottom: parent.bottom
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.margins: root.edgeInset
        height: 1
        radius: 1
        visible: root.bottomShadow
        color: "#66000000"
        opacity: 0.6
    }
}
