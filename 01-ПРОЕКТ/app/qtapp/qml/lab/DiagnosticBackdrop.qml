import QtQuick
import Auraloom 1.0

/// Диагностический фон для проверки преломления Liquid Glass.
///
/// Рисуется ПОД стеклянными поверхностями и содержит всё, на чём видно
/// оптику: тонкие вертикальные/горизонтальные линии, диагональную сетку,
/// контрастные цветовые полосы, мелкий текст и волну. Статичен, поэтому
/// сравнение «преломление вкл/выкл» честное: единственное различие кадров -
/// работа шейдера стекла, а не движение фона.
Item {
    id: root
    anchors.fill: parent

    // тёмная нейтральная база: тонкие светлые линии читаются на ней
    Rectangle { anchors.fill: parent; color: "#0D1117" }

    // мягкое цветовое поле - материал должен реагировать на фон
    Rectangle {
        x: parent.width * 0.10
        y: parent.height * 0.05
        width: parent.width * 0.42
        height: parent.height * 0.55
        radius: width / 2
        color: "#3A57C7"
        opacity: 0.35
    }
    Rectangle {
        x: parent.width * 0.55
        y: parent.height * 0.40
        width: parent.width * 0.34
        height: parent.height * 0.42
        radius: width / 2
        color: "#B65A9B"
        opacity: 0.30
    }

    // тонкие вертикальные линии
    Repeater {
        model: Math.ceil(root.width / 16)
        delegate: Rectangle {
            x: index * 16
            width: 1
            height: root.height
            color: "#D8E4FF"
            opacity: 0.55
        }
    }

    // тонкие горизонтальные линии
    Repeater {
        model: Math.ceil(root.height / 16)
        delegate: Rectangle {
            y: index * 16
            width: root.width
            height: 1
            color: "#D8E4FF"
            opacity: 0.45
        }
    }

    // диагональная сетка
    Repeater {
        model: Math.ceil((root.width + root.height) / 40)
        delegate: Rectangle {
            x: index * 40 - root.height
            y: -root.height * 0.3
            width: 1
            height: (root.width + root.height) * 1.2
            rotation: 45
            transformOrigin: Item.TopLeft
            color: "#9FC0FF"
            opacity: 0.30
        }
    }

    // контрастные цветовые полосы
    Row {
        x: 300
        y: root.height - 210
        height: 54
        Repeater {
            model: ["#FFFFFF", "#FFF21F", "#20F1FF", "#21E84A",
                    "#FF27D6", "#FF2A2A", "#2A4BFF", "#000000"]
            delegate: Rectangle {
                width: 72
                height: 54
                color: modelData
            }
        }
    }

    // мелкий текст: должен оставаться читаемым под стеклом
    Column {
        x: 310
        y: root.height - 140
        spacing: 3
        Text {
            text: "СМЕЩЕНИЕ КРОМКИ · CENTRE SHARP · EDGE BENDS"
            color: "#EAF1FF"
            font.family: Theme.fontFamilyMono
            font.pixelSize: 10
            font.letterSpacing: 1.2
        }
        Text {
            text: "8 pt  ·  abcdefghijklmnopqrstuvwxyz  ·  0123456789"
            color: "#C8D6F2"
            font.family: Theme.fontFamilyMono
            font.pixelSize: 8
        }
        Text {
            text: "тонкая кириллица: добро пожаловать в студию"
            color: "#C8D6F2"
            font.family: Theme.fontFamilyText
            font.pixelSize: 9
        }
    }

    // волна
    Row {
        x: 300
        y: root.height - 275
        spacing: 3
        Repeater {
            model: 96
            delegate: Rectangle {
                width: 3
                height: 6 + Math.abs(Math.sin(index * 0.42)) * 42
                y: (48 - height) / 2
                radius: 1.5
                color: index % 3 === 0 ? "#FFD9A8" : "#8FE3E5"
                opacity: 0.85
            }
        }
    }

    // Непериодическая мишень под пробником (x 100..260, y 762..842):
    // тёмная подложка гасит глобальную сетку, белый клин даёт измеримые
    // вертикальные границы. Пробник не содержит своего контента.
    Rectangle {
        x: 100
        y: root.height - 138
        width: 160
        height: 80
        color: "#05070C"
    }
    Row {
        x: 104
        y: root.height - 118
        spacing: 3
        Repeater {
            model: [1, 2, 3, 5, 8, 13]
            delegate: Rectangle {
                width: modelData
                height: 46
                color: "#FFFFFF"
            }
        }
    }
}
