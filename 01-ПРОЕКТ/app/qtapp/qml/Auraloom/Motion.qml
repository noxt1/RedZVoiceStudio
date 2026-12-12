pragma Singleton

import QtQuick

/// Единая система движения Auraloom.
///
/// Значения приходят из AppState (main.qml вызывает apply() при старте и на
/// каждое изменение настроек). Компоненты спрашивают dur()/ambient() вместо
/// жёстких длительностей, поэтому переключатель «Анимации» и режимы
/// Full / Balanced / Reduced действуют на весь интерфейс сразу.
///
/// Тайминги ниже — из UI_REFERENCE_2026-12-12 (hover 100-160, controls
/// 100-180, card states 150-240, panels 200-320, page 200-350, startup ≤450).
QtObject {
    id: motion

    property bool enabled: true
    property string mode: "full"     // full | balanced | reduced
    property int speed: 100          // 50..200, 100 = штатно
    property bool backgroundOn: true
    property bool glowOn: true
    property bool chartsOn: true

    // ------------------------------------------------------------------
    // Базовые длительности (мс)
    // ------------------------------------------------------------------
    readonly property int fast:   110
    readonly property int base:   180
    readonly property int slow:   280
    readonly property int revealDuration: 420

    readonly property int hover:       120   // 100-160
    readonly property int button:      150   // 100-180
    readonly property int indicator:   140   // 100-180
    readonly property int cardState:   190   // 150-240
    readonly property int panel:       260   // 200-320
    readonly property int pageFade:    180   // 200-350 вместе со slide
    readonly property int pageSlide:   280
    readonly property int pageSlideDistance: 16
    readonly property int navIndicator: 180
    readonly property int startup:     450   // не дольше
    readonly property int toastIn:     220
    readonly property int toastOut:    160

    readonly property int ambientDrift:        9000
    readonly property int wave:                1100
    readonly property int pulse:               500
    readonly property int progressIndeterminate: 1100

    // ------------------------------------------------------------------
    // Кривые: decelerate in (enter), accelerate out (exit), move, emphasis
    // ------------------------------------------------------------------
    readonly property int easeStandard: Easing.OutCubic
    readonly property int easeEnter:    Easing.OutCubic
    readonly property int easeExit:     Easing.InCubic
    readonly property int easeMove:     Easing.InOutCubic
    readonly property int easeEmphasis: Easing.OutBack

    /// Прочитать настройки из AppState (или похожего объекта).
    function apply(state) {
        if (!state)
            return
        enabled = !!state.motionEnabled
        mode = String(state.effectiveMotionMode || "full")
        speed = Number(state.motionSpeed || 100)
        backgroundOn = enabled && !!state.backgroundEffects && mode === "full"
        glowOn = enabled && mode !== "reduced"
        chartsOn = enabled
    }

    /// Длительность перехода в мс с учётом режима и скорости.
    function dur(base) {
        if (!enabled)
            return 0
        var factor = mode === "reduced" ? 0.55 : 1.0
        return Math.max(0, Math.round(Number(base || 0) * factor * speed / 100.0))
    }

    /// Длительность фоновой анимации (0, если фон выключен или Reduced).
    function ambient(base) {
        return backgroundOn ? dur(base) : 0
    }

    /// Длительность появления: в выключенном режиме элемент просто есть.
    function reveal(base) {
        return enabled ? Math.max(1, dur(base)) : 0
    }

    /// Можно ли крутить декоративные графики (не мешает реальным данным).
    function sparks() {
        return enabled && chartsOn
    }

    /// Кривая для входа (появление) — decelerate.
    function enterEasing() {
        return easeEnter
    }

    /// Кривая для выхода (исчезновение) — accelerate.
    function exitEasing() {
        return easeExit
    }
}
