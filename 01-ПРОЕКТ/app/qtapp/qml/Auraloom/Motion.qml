pragma Singleton

import QtQuick

/// Единая система движения Auraloom.
///
/// Значения приходят из AppState (main.qml вызывает apply() при старте и на
/// каждое изменение настроек). Компоненты спрашивают dur()/ambient() вместо
/// жёстких длительностей, поэтому переключатель «Анимации» и режимы
/// Full / Balanced / Reduced действуют на весь интерфейс сразу.
QtObject {
    id: motion

    property bool enabled: true
    property string mode: "full"     // full | balanced | reduced
    property int speed: 100          // 50..200, 100 = штатно
    property bool backgroundOn: true
    property bool glowOn: true
    property bool chartsOn: true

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
}
