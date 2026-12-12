import QtQuick
import Auraloom 1.0

/// Полный техпроцесс установки модели: 10 этапов, каждый — из РЕАЛЬНЫХ
/// событий движка (CONNECTING → DOWNLOADING → INSTALLING → VERIFYING →
/// REGISTERING → READY), плюс этапы загрузки в память (LOADING/WARMING).
///
/// Ничего не выдумывается:
///   • процент/скорость/ETA показываются только если движок их прислал;
///   • «Распаковка» честно помечена как не требуемая (кэш HF хранит файлы
///     распакованными), а не имитируется;
///   • при молчании движка полоса замирает и появляется «нет данных N с»;
///   • ошибка сохраняет последний достигнутый этап и предлагает «Повторить».
Card {
    id: root

    property string title: ""
    property string modelId: ""
    property var entry: null          // liveEngine.downloads[id] / packProgress
    property bool packMode: false
    property string packCode: ""
    property bool inMemory: false     // модель уже загружена в движок
    property string loadState: ""     // LOADING / WARMING / READY (движка)
    property bool recentlyInstalled: false
    property bool showActions: true

    // последний реально достигнутый этап: сохраняется, когда запись
    // приходит с ERROR/CANCELLED и уже не содержит прошлых полей
    property int reached: -1
    property real lastAtMs: 0
    property int staleSec: 0

    readonly property string dlState: entry ? String(entry.state || "") : ""
    readonly property bool active: dlState === "CONNECTING" || dlState === "DOWNLOADING"
                                    || dlState === "INSTALLING" || dlState === "VERIFYING"
                                    || dlState === "REGISTERING"
    readonly property bool failed: dlState === "ERROR"
    readonly property bool paused: dlState === "PAUSED"
    readonly property bool cancelled: dlState === "CANCELLED"
    readonly property bool installed: dlState === "READY" || recentlyInstalled
    readonly property real percent: entry ? Number(entry.percent || 0) : 0
    readonly property real mb: entry ? Number(entry.mb || 0) : 0
    readonly property real expectedMb: entry ? Number(entry.expected_mb || 0) : 0
    readonly property real speed: entry ? Number(entry.speed_mbps || 0) : 0
    readonly property int etaSec: entry ? Math.round(Number(entry.eta_sec || 0)) : 0
    readonly property string message: entry ? String(entry.message || "") : ""
    readonly property bool stalled: dlState === "DOWNLOADING" && staleSec >= 6
    // Высшая достигнутая отметка: reached из событий или этап текущего
    // состояния (на случай пересоздания карточки).
    readonly property int mark: Math.max(reached, stageIndexFor(dlState))

    visible: entry !== null || recentlyInstalled
    implicitHeight: visible ? body.implicitHeight + padding * 2 : 0

    // Реальное состояние техпроцесса отражается на стекле карточки.
    surfaceState: root.failed ? "error"
                  : root.installed ? "success"
                  : root.active ? "loading" : ""

    // ------------------------------------------------------------------
    // Этапы: порядок совпадает с порядком реальных событий движка.
    // ------------------------------------------------------------------
    readonly property var stages: [
        { "key": "prepare",  "label": "Подготовка",
          "note": "место на диске, права, загрузчик" },
        { "key": "connect",  "label": "Подключение к источнику",
          "note": "HuggingFace Hub" },
        { "key": "download", "label": "Скачивание",
          "note": "сеть → кэш HF (частичное докачивается)" },
        { "key": "install",  "label": "Установка",
          "note": "файлы в снапшот модели" },
        { "key": "verify",   "label": "Проверка целостности / SHA-256",
          "note": "HF SHA-256 + обязательные файлы и размер" },
        { "key": "unpack",   "label": "Распаковка",
          "note": "не требуется: кэш HF хранит файлы распакованными",
          "skipped": true },
        { "key": "register", "label": "Проверка совместимости",
          "note": "регистрация в каталоге моделей" },
        { "key": "init",     "label": "Инициализация",
          "note": "загрузка в память движка" },
        { "key": "warm",     "label": "Прогрев",
          "note": "первый проход без задержек" },
        { "key": "ready",    "label": "Готовность",
          "note": "модель доступна для работы" }
    ]

    function stageIndexFor(stateName) {
        if (stateName === "CONNECTING") return 1
        if (stateName === "DOWNLOADING") return 2
        if (stateName === "INSTALLING") return 3
        if (stateName === "VERIFYING") return 4
        if (stateName === "REGISTERING") return 6
        if (stateName === "READY") return 6
        return -1
    }

    onEntryChanged: {
        root.lastAtMs = Date.now()
        root.staleSec = 0
        var idx = root.stageIndexFor(root.dlState)
        if (idx > root.reached)
            root.reached = idx
    }

    Timer {
        interval: 1000
        repeat: true
        running: root.dlState === "DOWNLOADING"
        onTriggered: {
            root.staleSec = root.lastAtMs > 0
                    ? Math.max(0, Math.floor((Date.now() - root.lastAtMs) / 1000))
                    : 0
        }
    }

    /// done | active | error | skipped | pending
    function stageStatus(index) {
        var stage = root.stages[index]
        if (stage.skipped)
            return "skipped"
        // высоководяная отметка: сохраняется между событиями и не откатывается
        var mark = root.mark
        if (root.failed && index === mark)
            return "error"
        if (index < mark)
            return "done"
        if (index === mark)
            return root.installed ? "done" : "active"
        // этапы памяти: только по реальному состоянию движка
        if (stage.key === "init") {
            if (root.inMemory) return "done"
            if (root.loadState === "LOADING") return "active"
        }
        if (stage.key === "warm") {
            if (root.inMemory) return "done"
            if (root.loadState === "WARMING") return "active"
        }
        if (stage.key === "ready" && root.inMemory) return "done"
        return "pending"
    }

    function stageColor(status) {
        if (status === "done") return Theme.success
        if (status === "active") return Theme.accentCyan
        if (status === "error") return Theme.danger
        if (status === "skipped") return Theme.textMuted
        return Theme.surface3
    }

    function dlStateWord() {
        if (root.recentlyInstalled && !root.entry) return "Установлена"
        if (root.dlState === "CONNECTING") return "Подключение"
        if (root.dlState === "DOWNLOADING") return "Скачивание"
        if (root.dlState === "INSTALLING") return "Установка"
        if (root.dlState === "VERIFYING") return "Проверка"
        if (root.dlState === "REGISTERING") return "Регистрация"
        if (root.dlState === "READY") return "Готово"
        if (root.dlState === "PAUSED") return "Пауза"
        if (root.dlState === "CANCELLED") return "Отменено"
        if (root.dlState === "ERROR") return "Ошибка"
        return ""
    }

    function pillState() {
        if (root.failed) return "error"
        if (root.installed) return "ready"
        if (root.paused || root.cancelled) return "warn"
        return "loading"
    }

    function etaText() {
        if (root.etaSec <= 0) return ""
        var m = Math.floor(root.etaSec / 60)
        var s = root.etaSec % 60
        return (m > 0 ? m + " мин " : "") + s + " с"
    }

    function pause() {
        if (root.packMode) return
        liveEngine.pauseDownload(root.entry ? String(root.entry.request || root.modelId)
                                            : root.modelId)
    }

    function resume() {
        if (root.packMode) {
            if (root.packCode) liveEngine.installPack(root.packCode)
        } else {
            liveEngine.downloadModel(root.modelId)
        }
    }

    function cancel() {
        if (root.packMode) {
            if (root.packCode) liveEngine.cancelPack(root.packCode)
        } else {
            liveEngine.cancelDownload(root.entry ? String(root.entry.request || root.modelId)
                                                : root.modelId)
        }
    }

    Column {
        id: body
        width: parent.width
        spacing: 10

        // ----- шапка -----
        Row {
            width: parent.width
            spacing: 8

            Icon {
                source: "icons/arrow-down.svg"
                color: root.failed ? Theme.danger
                     : (root.installed ? Theme.success : Theme.accentCyan)
                size: 16
                anchors.verticalCenter: parent.verticalCenter
            }
            Text {
                text: root.title !== "" ? root.title : "Модель"
                color: Theme.textPrimary
                font.family: Theme.fontFamilyText
                font.pixelSize: Theme.fontBodyPx
                font.weight: Theme.weightSemiBold
                elide: Text.ElideRight
                width: parent.width - 150
                anchors.verticalCenter: parent.verticalCenter
            }
            StatusPill {
                anchors.verticalCenter: parent.verticalCenter
                pillHeight: 22
                text: root.dlStateWord()
                pillState: root.pillState()
            }
        }

        // ----- реальный прогресс -----
        Item {
            width: parent.width
            height: 26
            visible: root.entry !== null && !root.installed

            Rectangle {
                id: track
                width: parent.width
                height: 6
                radius: 3
                color: Theme.surface2
                anchors.verticalCenter: parent.verticalCenter

                // детерминированная часть — только реальный процент
                Rectangle {
                    width: root.expectedMb > 0 && root.dlState === "DOWNLOADING"
                           ? track.width * Math.max(0, Math.min(1, root.percent / 100))
                           : 0
                    height: parent.height
                    radius: 3
                    gradient: Theme.gradAccent
                }

                // неопределённое состояние: бегущий блик (честный «не знаю»)
                Rectangle {
                    id: indeterminate
                    visible: root.expectedMb <= 0 || root.dlState !== "DOWNLOADING"
                    width: Math.min(track.width * 0.28, 160)
                    height: parent.height
                    radius: 3
                    gradient: Theme.gradAccent
                    opacity: 0.7
                    NumberAnimation on x {
                        running: root.active && !root.stalled && Motion.enabled
                        loops: Animation.Infinite
                        from: 0
                        to: Math.max(0, track.width - indeterminate.width)
                        duration: Motion.dur(Motion.progressIndeterminate)
                    }
                }
            }

            Text {
                anchors.top: track.bottom
                anchors.topMargin: 4
                width: parent.width
                elide: Text.ElideRight
                text: {
                    if (root.dlState === "DOWNLOADING") {
                        var line = root.mb.toFixed(1) + " МБ"
                        if (root.expectedMb > 0)
                            line += " из " + root.expectedMb.toFixed(0) + " МБ · "
                                    + Math.round(root.percent) + "%"
                        else
                            line += " · общий размер уточняется"
                        if (root.speed > 0)
                            line += " · " + root.speed.toFixed(1) + " МБ/с"
                        if (root.etaText() !== "")
                            line += " · осталось " + root.etaText()
                        if (root.stalled)
                            line += " · НЕТ ДАННЫХ " + root.staleSec + " с"
                        return line
                    }
                    if (root.failed)
                        return "Ошибка: " + (root.message || "неизвестная причина")
                    if (root.paused)
                        return "Приостановлено: скачанное сохранено, продолжите позже"
                    if (root.cancelled)
                        return "Отменено пользователем"
                    return "Идёт " + root.dlStateWord().toLowerCase() + "…"
                }
                color: root.failed ? Theme.danger
                       : (root.stalled ? Theme.warning : Theme.textMuted)
                font.family: Theme.fontFamilyText
                font.pixelSize: Theme.fontTinyPx
            }
        }

        // ----- этапы -----
        Column {
            width: parent.width
            spacing: 3

            Repeater {
                model: root.stages

                delegate: Row {
                    id: stageRow
                    width: parent.width
                    spacing: 8
                    readonly property string st: root.stageStatus(index)
                    opacity: st === "pending" ? 0.45 : 1.0
                    Behavior on opacity {
                        NumberAnimation { duration: Motion.dur(Motion.base) }
                    }

                    Rectangle {
                        width: 14
                        height: 14
                        radius: 7
                        anchors.verticalCenter: parent.verticalCenter
                        color: stageRow.st === "done" || stageRow.st === "error"
                               ? root.stageColor(stageRow.st)
                               : "transparent"
                        border.width: 1
                        border.color: root.stageColor(stageRow.st)
                        opacity: stageRow.st === "active" ? 0.9 : 1.0

                        Text {
                            anchors.centerIn: parent
                            text: stageRow.st === "done" ? "\u2713"
                                  : (stageRow.st === "error" ? "!"
                                     : (stageRow.st === "skipped" ? "–" : ""))
                            color: stageRow.st === "done" || stageRow.st === "error"
                                   ? Theme.accentInk : root.stageColor(stageRow.st)
                            font.pixelSize: 9
                            font.bold: true
                            visible: stageRow.st === "done" || stageRow.st === "error"
                                     || stageRow.st === "skipped"
                        }

                        Rectangle {
                            width: 5
                            height: 5
                            radius: 2.5
                            anchors.centerIn: parent
                            color: root.stageColor("active")
                            visible: stageRow.st === "active"
                            SequentialAnimation on opacity {
                                running: stageRow.st === "active" && Motion.enabled
                                loops: Animation.Infinite
                                alwaysRunToEnd: true
                                NumberAnimation { to: 0.25; duration: Motion.dur(Motion.pulse); easing.type: Easing.InOutSine }
                                NumberAnimation { to: 1.0; duration: Motion.dur(Motion.pulse); easing.type: Easing.InOutSine }
                            }
                        }
                    }

                    Text {
                        text: modelData.label
                        width: 190
                        color: stageRow.st === "pending" ? Theme.textMuted : Theme.textSecondary
                        font.family: Theme.fontFamilyText
                        font.pixelSize: Theme.fontTinyPx
                        font.weight: stageRow.st === "active" ? Theme.weightMedium
                                                              : Theme.weightRegular
                        anchors.verticalCenter: parent.verticalCenter
                    }

                    Text {
                        text: stageRow.st === "skipped" ? modelData.note
                              : (stageRow.st === "active" ? "идёт…"
                                 : (stageRow.st === "done" ? "готово"
                                    : (stageRow.st === "error" ? "остановка"
                                       : modelData.note)))
                        width: parent.width - 220
                        elide: Text.ElideRight
                        color: stageRow.st === "error" ? Theme.danger
                               : (stageRow.st === "active" ? Theme.accentCyan
                                  : Theme.textMuted)
                        font.family: Theme.fontFamilyText
                        font.pixelSize: Theme.fontTinyPx
                        anchors.verticalCenter: parent.verticalCenter
                    }
                }
            }
        }

        // ----- действия: только реальные операции -----
        Row {
            width: parent.width
            spacing: 8
            visible: root.showActions && (root.entry !== null || root.recentlyInstalled)

            AppButton {
                controlHeight: 28
                width: 110
                fontSize: Theme.fontTinyPx
                flat: true
                text: root.paused ? "Продолжить"
                      : (root.failed || root.cancelled || root.installed ? "Повторить" : "Пауза")
                iconSource: root.paused || root.failed || root.cancelled
                            || root.installed ? "icons/play.svg" : "icons/pause.svg"
                visible: !root.active || !root.packMode
                // «Пауза» есть только у моделей: пакеты движок не приостанавливает
                enabled: root.paused || root.failed || root.cancelled
                         || root.installed || !root.packMode
                onClicked: {
                    if (root.paused || root.failed || root.cancelled || root.installed)
                        root.resume()
                    else
                        root.pause()
                }
            }

            AppButton {
                controlHeight: 28
                width: 96
                fontSize: Theme.fontTinyPx
                flat: true
                text: "Отменить"
                iconSource: "icons/close.svg"
                visible: root.active || root.paused
                onClicked: root.cancel()
            }

            Item { width: 1; height: 1 }

            Text {
                anchors.verticalCenter: parent.verticalCenter
                text: root.packMode ? "языковой пакет" : "модель"
                color: Theme.textMuted
                font.family: Theme.fontFamilyMono
                font.pixelSize: 9
            }
        }
    }
}
