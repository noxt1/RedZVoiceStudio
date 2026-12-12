import QtQuick
import Auraloom 1.0

/// Панель уровня 2: заголовок + содержимое, тонкая рамка и блик кромки.
/// Статичная стеклянная поверхность без hover-состояния.
Item {
    id: root

    property string title: ""
    property string subtitle: ""
    property alias contentItem: column.children

    implicitWidth: 300
    implicitHeight: column.implicitHeight + 70

    Rectangle {
        anchors.fill: parent
        radius: Theme.radiusCard
        // Альфа в заливке, а не opacity всего слоя: рамка и содержимое
        // остаются полноцветными, стекло просвечивает фоном.
        gradient: Gradient {
            GradientStop { position: 0.0; color: Theme.glassPanelTop }
            GradientStop { position: 1.0; color: Theme.glassPanelBottom }
        }
        border.color: Theme.border
        border.width: 1

        GlassEdge { anchors.fill: parent }
    }

    Column {
        id: column
        anchors.fill: parent
        anchors.margins: Theme.spaceMD
        spacing: Theme.spaceMD

        // заголовок панели
        Row {
            spacing: Theme.spaceXS
            Text {
                text: root.title
                color: Theme.textPrimary
                font.family: Theme.fontFamilyText
                font.pixelSize: Theme.fontBodyPx
                font.weight: Theme.weightSemiBold
            }
            Text {
                text: root.subtitle
                color: Theme.textMuted
                font.family: Theme.fontFamilyText
                font.pixelSize: Theme.fontTinyPx
                anchors.verticalCenter: parent.verticalCenter
            }
            Item { width: 1; height: 1 }
        }

        Divider {}

        // содержимое
        Item {
            anchors.fill: parent
            width: parent.width
            height: implicitHeight
        }
    }
}
