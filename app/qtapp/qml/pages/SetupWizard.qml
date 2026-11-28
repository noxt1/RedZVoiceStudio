import QtQuick
import Auraloom 1.0

/// Мастер первого запуска.
///
/// Пять шагов: микрофон → кабель/наушники → GPU/VRAM → выбор и скачивание
/// Apache-модели → проверка READY. Показывается один раз: факт прохождения
/// хранится в ui_settings.json (`setup_done`) через appState.finishSetup().
///
/// Мастер не записывает голос: озвучка (TTS) включается позже, на вкладке
/// «Голос», когда появится reference.wav. До этого движок работает без TTS
/// (распознавание + перевод), и здесь это честно показано.
Item {
    id: wizard

    property int step: 0
    property string ttsChoice: "zonos3-mini"
    property bool downloadStarted: false
    // Загрузка идёт по данным движка, а не по факту нажатия кнопки: иначе
    // после ошибки «Повторить» остаётся недоступной.
    readonly property bool downloading: liveEngine.downloadBusy
    property bool downloadRunSeen: false
    // Пользователь сам выбрал модель — автоподбор по VRAM больше не вмешивается.
    property bool ttsTouched: false

    Connections {
        target: liveEngine
        function onDownloadsChanged() {
            if (liveEngine.downloadBusy) {
                wizard.downloadRunSeen = true
            } else if (wizard.downloadRunSeen) {
                // Загрузка закончилась сама: успех, ошибка или отмена.
                // Без этого downloadStarted оставался true навсегда.
                wizard.downloadRunSeen = false
                wizard.downloadStarted = false
            }
        }
    }

    // Шаг 1 — живой уровнемер. Опрос идёт в фоне (поток в app_state), UI не
    // морозится; на других шагах микрофон не занимаем.
    onStepChanged: {
        if (step === 0)
            appState.startMicMeter()
        else
            appState.stopMicMeter()
        if (step === 3 && !ttsTouched)
            ttsChoice = appState.suggestTts()
    }
    Component.onCompleted: if (step === 0) appState.startMicMeter()
    Component.onDestruction: appState.stopMicMeter()

    readonly property int stepCount: 5
    readonly property var stepTitles: [
        "Микрофон",
        "Кабель и наушники",
        "Видеокарта",
        "Модель и загрузка",
        "Проверка готовности"
    ]
    readonly property var stepHints: [
        "Выберите микрофон, в который говорите. Уровень сигнала виден на вкладке «Голос».",
        "Перевод уходит в виртуальный кабель (его слышит игра), а входящий перевод — в наушники.",
        "Модели занимают видеопамять. Проверьте, что она есть в достатке.",
        "Выберите движок озвучки с лицензией Apache-2.0 и скачайте модели для выбранного языка.",
        "Запустите движок и дождитесь состояния READY."
    ]

    signal finished()

    function deviceIndex(list, id) {
        for (var i = 0; i < list.length; i++) if (list[i].id === id) return i
        return -1
    }
    function deviceName(list, id) {
        var i = deviceIndex(list, id)
        return i >= 0 ? list[i].name : "не выбран"
    }
    function packFor(code) {
        var ps = liveEngine.packs
        for (var i = 0; i < ps.length; i++) if (ps[i].code === code) return ps[i]
        return null
    }
    function catalogItem(id) {
        var cs = liveEngine.catalog
        for (var i = 0; i < cs.length; i++) if (cs[i].id === id) return cs[i]
        return null
    }
    readonly property var activePack: packFor(appState.targetLang)
    readonly property bool modelsReady: {
        var pack = activePack
        var item = catalogItem(ttsChoice)
        return !!pack && pack.status === "READY" && (!item || item.installed)
    }
    readonly property var monitorModel: [{ "id": -1, "name": "Авто (системные)" }]
                                       .concat(appState.outputDevices)
    readonly property bool engineReady: liveEngine.state === "READY"
    readonly property bool enginePresent: appState.engineInstalled() === "да"

    // ---------------------------------------------------------------
    // Фон и карточка
    // ---------------------------------------------------------------
    Rectangle {
        anchors.fill: parent
        color: Theme.bg
    }

    // Перехватываем клики: под мастером интерфейс не должен реагировать.
    MouseArea {
        anchors.fill: parent
        onClicked: {}
    }

    Rectangle {
        width: 620
        height: 620
        radius: width / 2
        x: parent.width - 380
        y: -260
        color: Theme.accent
        opacity: 0.14
    }

    Rectangle {
        id: card
        width: Math.min(820, parent.width - 80)
        height: Math.min(660, parent.height - 48)
        anchors.centerIn: parent
        radius: 22
        color: Theme.surface1
        border.width: 1
        border.color: Theme.borderStrong

        Column {
            anchors.fill: parent
            anchors.margins: 28
            spacing: 16

            // ---------- шапка ----------
            Row {
                width: parent.width
                spacing: 14

                LogoMark {
                    size: 44
                    anchors.verticalCenter: parent.verticalCenter
                }

                Column {
                    anchors.verticalCenter: parent.verticalCenter
                    // Ширина ограничена, иначе длинный подзаголовок выталкивает
                    // «Пропустить» за пределы карточки.
                    width: parent.width - 44 - 14 - 140
                    spacing: 2

                    Text {
                        text: "Первый запуск"
                        color: Theme.textPrimary
                        font.family: Theme.fontFamilyBrand
                        font.pixelSize: 24
                        font.weight: Theme.weightSemiBold
                    }
                    Text {
                        width: parent.width
                        text: "Настроим звук, видеокарту и модели — это займёт пару минут"
                        color: Theme.textMuted
                        font.family: Theme.fontFamilyText
                        font.pixelSize: 12
                        elide: Text.ElideRight
                    }
                }

                Item { width: 1; height: 1 }

                AppButton {
                    anchors.verticalCenter: parent.verticalCenter
                    text: "Пропустить"
                    flat: true
                    controlHeight: 34
                    glow: false
                    onClicked: {
                        appState.finishSetup()
                        wizard.finished()
                    }
                }
            }

            // ---------- прогресс ----------
            Row {
                width: parent.width
                spacing: 6

                Repeater {
                    model: wizard.stepCount

                    delegate: Rectangle {
                        width: (parent.width - 6 * (wizard.stepCount - 1))
                               / wizard.stepCount
                        height: 4
                        radius: 2
                        color: index <= wizard.step ? Theme.accent : Theme.surface2
                    }
                }
            }

            Text {
                text: (wizard.step + 1) + " / " + wizard.stepCount + " · "
                      + wizard.stepTitles[wizard.step]
                color: Theme.accentCyan
                font.family: Theme.fontFamilyMono
                font.pixelSize: 12
                font.letterSpacing: 0.5
            }

            Text {
                width: parent.width
                text: wizard.stepHints[wizard.step]
                color: Theme.textSecondary
                wrapMode: Text.WordWrap
                font.family: Theme.fontFamilyText
                font.pixelSize: 13
            }

            // ---------- содержимое шага ----------
            Item {
                width: parent.width
                height: card.height - 250

                // 1. Микрофон
                Column {
                    anchors.fill: parent
                    spacing: 12
                    visible: wizard.step === 0

                    AppCombo {
                        width: Math.min(460, parent.width)
                        label: "Микрофон"
                        model: appState.inputDevices
                        currentIndex: appState.inDevice
                        currentText: wizard.deviceName(appState.inputDevices,
                                                       appState.inDevice)
                        onActivated: (i) => appState.setInDevice(i)
                    }

                    Text {
                        width: parent.width
                        text: appState.inputDevices.length > 0
                              ? "Найдено устройств ввода: " + appState.inputDevices.length
                              : "Устройства ввода не найдены — подключите микрофон и нажмите «Обновить» в настройках"
                        color: appState.inputDevices.length > 0
                               ? Theme.textMuted : Theme.warning
                        font.family: Theme.fontFamilyText
                        font.pixelSize: 12
                        wrapMode: Text.WordWrap
                    }

                    // Живой уровень: видно, доходит ли звук, не уходя в другое окно.
                    Item {
                        width: Math.min(460, parent.width)
                        height: 44

                        Rectangle {
                            id: micTrack
                            anchors.left: parent.left
                            anchors.right: parent.right
                            anchors.top: parent.top
                            height: 10
                            radius: 5
                            color: Theme.surface2

                            Rectangle {
                                width: parent.width * Math.min(1, appState.micLevel)
                                height: parent.height
                                radius: 5
                                color: appState.micLevel > 0.12 ? Theme.success
                                       : (appState.micLevel > 0.03 ? Theme.warning
                                                                  : Theme.border)
                                Behavior on width { NumberAnimation { duration: 90 } }
                            }
                        }

                        Text {
                            anchors.left: parent.left
                            anchors.top: micTrack.bottom
                            anchors.topMargin: 6
                            text: appState.micLevel > 0.12
                                  ? "Сигнал есть — говорите обычным голосом"
                                  : (appState.micLevel > 0.03
                                     ? "Слабый сигнал: проверьте громкость микрофона"
                                     : "Тишина: микрофон выключен, занят другим приложением или выбран не тот")
                            color: appState.micLevel > 0.12 ? Theme.success
                                   : (appState.micLevel > 0.03 ? Theme.warning
                                                              : Theme.textMuted)
                            font.family: Theme.fontFamilyText
                            font.pixelSize: 11
                            wrapMode: Text.WordWrap
                            width: parent.width
                        }
                    }
                }

                // 2. Кабель и наушники
                Column {
                    anchors.fill: parent
                    spacing: 14
                    visible: wizard.step === 1

                    AppCombo {
                        width: Math.min(460, parent.width)
                        label: "Куда выводить перевод (виртуальный кабель)"
                        model: appState.outputDevices
                        currentIndex: appState.outDevice
                        currentText: wizard.deviceName(appState.outputDevices,
                                                       appState.outDevice)
                        onActivated: (i) => appState.setOutDevice(i)
                    }

                    AppCombo {
                        width: Math.min(460, parent.width)
                        label: "Наушники (входящий перевод)"
                        model: wizard.monitorModel
                        currentIndex: wizard.deviceIndex(wizard.monitorModel,
                                                         appState.monitorDevice)
                        currentText: wizard.deviceName(wizard.monitorModel,
                                                       appState.monitorDevice)
                        onActivated: (i) => appState.setMonitorDevice(
                            wizard.monitorModel[i].id)
                    }

                    Text {
                        width: parent.width
                        text: "VB-Cable: " + appState.cableStatus()
                        color: appState.cableStatus() === "установлен"
                               ? Theme.success : Theme.warning
                        font.family: Theme.fontFamilyText
                        font.pixelSize: 13
                    }

                    // Проверка на слух: статус устройства не доказывает, что звук
                    // доходит до игры/наушников.
                    Row {
                        spacing: 10

                        AppButton {
                            text: "Сигнал в кабель"
                            controlHeight: 34
                            flat: true
                            onClicked: appState.testTone(appState.outDevice)
                        }
                        AppButton {
                            text: "Сигнал в наушники"
                            controlHeight: 34
                            flat: true
                            onClicked: appState.testTone(appState.monitorDevice)
                        }
                    }

                    Text {
                        width: parent.width
                        text: "Нажмите кнопку: должен прозвучать короткий гудок. "
                              + "В игре этот выход должен быть выбран как голосовой чат. "
                              + "Если гудка нет — проверьте устройство выше и «Перечитать устройства» в настройках."
                        color: Theme.textMuted
                        font.family: Theme.fontFamilyText
                        font.pixelSize: 11
                        wrapMode: Text.WordWrap
                    }
                }

                // 3. GPU / VRAM
                Column {
                    anchors.fill: parent
                    spacing: 12
                    visible: wizard.step === 2

                    Text {
                        text: appState.gpuName !== "" ? appState.gpuName
                                                      : "Видеокарта не определена"
                        color: Theme.textPrimary
                        font.family: Theme.fontFamilyText
                        font.pixelSize: 18
                        font.weight: Theme.weightSemiBold
                    }

                    Text {
                        text: appState.vramTotal > 0
                              ? "Видеопамять: занято " + Math.round(appState.vramUsed)
                                + " МБ из " + appState.vramTotal + " МБ · свободно "
                                + Math.max(0, appState.vramTotal - appState.vramUsed) + " МБ"
                              : "Данных о видеопамяти нет (nvidia-smi недоступен)"
                        color: Theme.textSecondary
                        font.family: Theme.fontFamilyText
                        font.pixelSize: 13
                        wrapMode: Text.WordWrap
                    }

                    Text {
                        width: parent.width
                        text: appState.vramTotal > 0 && appState.vramTotal < 6144
                              ? "Меньше 6 ГБ VRAM: ZONOS3-Mini может не поместиться вместе с игрой. "
                                + "Можно выбрать Qwen3-TTS 0.6B — он легче."
                              : "Для ZONOS3-Mini нужно примерно 2,5–3 ГБ VRAM; при нехватке "
                                + "выберите модель полегче на следующем шаге."
                        color: appState.vramTotal > 0 && appState.vramTotal < 6144
                               ? Theme.warning : Theme.textMuted
                        font.family: Theme.fontFamilyText
                        font.pixelSize: 12
                        wrapMode: Text.WordWrap
                    }

                    Text {
                        width: parent.width
                        text: appState.freeDiskGb() >= 0
                              ? "Свободно на диске: " + appState.freeDiskGb() + " ГБ "
                                + (appState.freeDiskGb() < 15
                                   ? "— для моделей и движка нужно минимум ~15 ГБ"
                                   : "— хватает для моделей (нужно ~6 ГБ)")
                              : "Не удалось узнать свободное место на диске"
                        color: (appState.freeDiskGb() >= 0 && appState.freeDiskGb() < 15)
                               ? Theme.warning : Theme.textMuted
                        font.family: Theme.fontFamilyText
                        font.pixelSize: 12
                        wrapMode: Text.WordWrap
                    }
                }

                // 4. Выбор и загрузка Apache-модели
                Column {
                    anchors.fill: parent
                    spacing: 10
                    visible: wizard.step === 3

                    Repeater {
                        model: appState.ttsEngineItems.filter(
                                   function (item) { return item.value !== "xtts" })

                        delegate: Rectangle {
                            width: Math.min(560, parent.width)
                            height: 44
                            radius: 10
                            color: wizard.ttsChoice === modelData.value
                                   ? Theme.surface3 : Theme.surface0
                            border.width: 1
                            border.color: wizard.ttsChoice === modelData.value
                                          ? Theme.accent : Theme.border

                            Text {
                                anchors.left: parent.left
                                anchors.leftMargin: 14
                                anchors.verticalCenter: parent.verticalCenter
                                text: modelData.label
                                color: Theme.textPrimary
                                font.family: Theme.fontFamilyText
                                font.pixelSize: 13
                            }

                            MouseArea {
                                anchors.fill: parent
                                cursorShape: Qt.PointingHandCursor
                                onClicked: {
                                    wizard.ttsTouched = true
                                    if (wizard.ttsChoice !== modelData.value) {
                                        wizard.ttsChoice = modelData.value
                                        // Выбор изменился — разрешаем скачать
                                        // именно его, даже если прошлая
                                        // загрузка уже запускалась.
                                        wizard.downloadStarted = false
                                    }
                                }
                            }
                        }
                    }

                    Row {
                        spacing: 12

                        AppButton {
                            text: wizard.modelsReady ? "Модели готовы"
                                  : (wizard.downloading ? "Скачивание идёт…"
                                     : (liveEngine.downloadError !== ""
                                        ? "Повторить" : "Скачать модели"))
                            controlHeight: 38
                            enabled: wizard.enginePresent && !wizard.modelsReady
                                     && !wizard.downloading
                            onClicked: {
                                wizard.downloadStarted = true
                                liveEngine.setupDownload(wizard.ttsChoice,
                                                         appState.targetLang)
                            }
                        }

                        AppButton {
                            text: "Отменить"
                            controlHeight: 38
                            flat: true
                            visible: (wizard.downloading || wizard.downloadStarted)
                                     && !wizard.modelsReady
                            onClicked: {
                                liveEngine.cancelSetupDownload(wizard.ttsChoice,
                                                               appState.targetLang)
                                wizard.downloadStarted = false
                            }
                        }

                        Text {
                            anchors.verticalCenter: parent.verticalCenter
                            text: !wizard.enginePresent
                                  ? "движок не установлен — см. шаг 5"
                                  : (wizard.activePack
                                     ? "пакет " + wizard.activePack.code + ": "
                                       + wizard.activePack.status
                                       + (wizard.activePack.missing
                                          && wizard.activePack.missing.length > 0
                                          ? " · моделей не хватает: "
                                            + wizard.activePack.missing.length
                                          : "")
                                     : "ожидаю данные о пакете…")
                            color: wizard.modelsReady ? Theme.success : Theme.textMuted
                            font.family: Theme.fontFamilyText
                            font.pixelSize: 12
                        }
                    }

                    // Прогресс и отмена: одна и та же кнопка становится
                    // «Повторить», если загрузка упала или была отменена.
                    Rectangle {
                        visible: wizard.downloading && !wizard.modelsReady
                        width: Math.min(560, parent.width)
                        height: 8
                        radius: 4
                        color: Theme.surface2

                        Rectangle {
                            width: parent.width * Math.min(1, liveEngine.downloadPercent / 100)
                            height: parent.height
                            radius: 4
                            color: Theme.accent
                            Behavior on width { NumberAnimation { duration: 160 } }
                        }
                    }

                    Text {
                        width: parent.width
                        visible: wizard.downloading && !wizard.modelsReady
                        text: liveEngine.downloadText !== ""
                              ? liveEngine.downloadText : "готовлю загрузку…"
                        color: Theme.textSecondary
                        font.family: Theme.fontFamilyMono
                        font.pixelSize: 11
                        wrapMode: Text.WordWrap
                    }

                    Text {
                        width: parent.width
                        visible: liveEngine.downloadError !== ""
                        text: liveEngine.downloadError
                        color: Theme.danger
                        font.family: Theme.fontFamilyText
                        font.pixelSize: 11
                        wrapMode: Text.WordWrap
                    }

                    Text {
                        width: parent.width
                        text: "Лицензия: Apache-2.0. XTTS-v2 в мастере не предлагается — "
                              + "он требует отдельного принятия CPML на странице «Модели»."
                        color: Theme.textMuted
                        font.family: Theme.fontFamilyText
                        font.pixelSize: 11
                        wrapMode: Text.WordWrap
                    }
                }

                // 5. READY
                Column {
                    anchors.fill: parent
                    spacing: 12
                    visible: wizard.step === 4

                    Text {
                        text: wizard.engineReady ? "Движок готов (READY)"
                              : (liveEngine.state === "ERROR" ? "Ошибка запуска"
                                 : "Движок не запущен")
                        color: wizard.engineReady ? Theme.success
                             : (liveEngine.state === "ERROR" ? Theme.danger
                                                             : Theme.textSecondary)
                        font.family: Theme.fontFamilyText
                        font.pixelSize: 20
                        font.weight: Theme.weightSemiBold
                    }

                    Text {
                        width: parent.width
                        text: "Распознавание: " + (liveEngine.asrModel || "—")
                        color: Theme.textSecondary
                        font.family: Theme.fontFamilyText
                        font.pixelSize: 12
                        wrapMode: Text.WordWrap
                    }

                    Text {
                        width: parent.width
                        text: "Озвучка: " + liveEngine.ttsStatusText
                        color: liveEngine.ttsState === "READY" ? Theme.success
                                                                 : Theme.warning
                        font.family: Theme.fontFamilyText
                        font.pixelSize: 12
                        wrapMode: Text.WordWrap
                    }

                    Text {
                        width: parent.width
                        visible: wizard.engineReady && liveEngine.ttsState !== "READY"
                        text: "Озвучка включится после записи голоса: вкладка «Голос» → "
                              + "записать дубли → «Собрать из всех». Распознавание и "
                              + "перевод уже работают."
                        color: Theme.textMuted
                        font.family: Theme.fontFamilyText
                        font.pixelSize: 11
                        wrapMode: Text.WordWrap
                    }

                    Text {
                        width: parent.width
                        visible: !wizard.enginePresent
                        text: "Движок не установлен — без него нет ни распознавания, ни перевода. "
                              + "В Steam-сборке он должен лежать в папке engine рядом с Auraloom.exe; "
                              + "при запуске из исходников — tools\\setup_env.ps1. "
                              + "Настройки и мастер можно пройти и без него."
                        color: Theme.danger
                        font.family: Theme.fontFamilyText
                        font.pixelSize: 12
                        wrapMode: Text.WordWrap
                    }

                    Text {
                        width: parent.width
                        visible: liveEngine.error !== ""
                        text: liveEngine.error
                        color: Theme.danger
                        font.family: Theme.fontFamilyText
                        font.pixelSize: 12
                        wrapMode: Text.WordWrap
                    }

                    AppButton {
                        text: wizard.engineReady ? "Проверить ещё раз" : "Запустить движок"
                        controlHeight: 40
                        enabled: wizard.enginePresent
                        onClicked: {
                            if (liveEngine.state === "STOPPED")
                                liveEngine.start()
                            else
                                liveEngine.loadModels()
                        }
                    }
                }
            }

            // ---------- навигация ----------
            Item {
                width: parent.width
                height: 44

                AppButton {
                    anchors.left: parent.left
                    anchors.verticalCenter: parent.verticalCenter
                    text: "Назад"
                    flat: true
                    controlHeight: 40
                    glow: false
                    visible: wizard.step > 0
                    onClicked: wizard.step--
                }

                AppButton {
                    anchors.right: parent.right
                    anchors.verticalCenter: parent.verticalCenter
                    text: wizard.step === wizard.stepCount - 1 ? "Готово" : "Далее"
                    controlHeight: 40
                    enabled: wizard.step < wizard.stepCount - 1
                             ? (wizard.step !== 3 || wizard.downloadStarted
                                || wizard.modelsReady)
                             : wizard.engineReady
                    onClicked: {
                        if (wizard.step < wizard.stepCount - 1) {
                            wizard.step++
                        } else {
                            appState.finishSetup()
                            wizard.finished()
                        }
                    }
                }
            }
        }
    }
}
