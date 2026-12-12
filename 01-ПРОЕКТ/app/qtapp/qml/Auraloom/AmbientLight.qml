import QtQuick
import QtQuick.Effects
import Auraloom 1.0

/// Мягкий рассеянный свет вместо пучка параллельных лучей.
///
/// Один размытый источник (MultiEffect) на элемент. В Reduced/Off дорогое
/// размытие не рисуется, остаётся спокойное полупрозрачное пятно. Никаких
/// таймеров: движение задаёт только владелец через opacity, если нужно.
Item {
    id: root

    property color lightColor: Theme.accent
    /// 0…1: яркость мягкого света
    property real intensity: 0.22
    property int blurMax: 64

    Rectangle {
        id: src
        anchors.fill: parent
        radius: Math.min(width, height) / 2
        color: root.lightColor
        visible: false
        // Слой нужен только когда размытие реально рисуется.
        layer.enabled: Motion.glowOn
    }

    // Дешёвая замена, когда дорогое размытие выключено режимом движения.
    Rectangle {
        anchors.fill: parent
        radius: Math.min(width, height) / 2
        color: root.lightColor
        opacity: Motion.glowOn ? 0.0 : root.intensity * 0.35
    }

    MultiEffect {
        anchors.fill: src
        source: src
        blurEnabled: true
        blur: 1.0
        blurMax: root.blurMax
        opacity: root.intensity
        visible: Motion.glowOn
    }
}
