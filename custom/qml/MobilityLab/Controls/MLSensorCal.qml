import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtCore

import QGroundControl
import QGroundControl.Controls
import QGroundControl.FactControls
import QGroundControl.AutoPilotPlugins.PX4

// v1.3.42 PX4 sensor calibration, our own screen (replaces QGC's SensorsSetup.qml; same controller and
// same commands to the flight controller, nothing added). One thing to do at a time in big text, our own
// drawings of the six orientations, a progress bar, and the result with what to do next.
//
// Voice (topic "센서 보정 안내", MLVoice.guide): spoken ONLY when the flight controller's own calibration
// messages arrive — started, side detected, side done, side already done, airflow asked, done / failed /
// cancelled. Nothing is announced from the GCS's own guess; the next side suggested after "이 방향 완료" is
// the first side the FC still reports as not done (the FC accepts any of them).
Item {
    id: root
    // SetupPage API (kept from SensorsSetup.qml)
    property string sectionIdFilter: ""
    property bool showNextButton: false
    signal nextButtonClicked()
    readonly property real u: MLTheme.u

    // ---- state -------------------------------------------------------------------------------------
    property string sel: "Compass"            // section shown: Compass Gyroscope Accelerometer "Level Horizon" Airspeed Orientations
    property string runType: ""               // mag gyro accel level airspeed (from the FC's "calibration started")
    property bool starting: false             // start pressed, FC has not answered yet
    property bool cancelAsked: false
    property string result: ""                // "", "ok", "fail", "cancel"
    property string resultType: ""
    property bool blowAsked: false
    property var prevStates: ({})
    property var fcLog: []
    property int logRev: 0
    property bool showLog: false
    readonly property bool active: controller.calibrationActive
    // v1.3.43 picture of the vehicle in the orientation tiles: fixed wing by default (nose and tail obvious from any
    // side); the operator can pick helicopter or multicopter, remembered
    Settings { id: calArt; category: "MLCal"; property string art: "" }
    readonly property string artModel: calArt.art !== "" ? calArt.art : "plane"
    readonly property var order: ["down", "up", "left", "right", "front", "back"]

    onSectionIdFilterChanged: {
        if (sectionIdFilter !== "" && !active) { sel = sectionIdFilter; result = "" }
        controller.resetSidesToIdle()
    }
    onSelChanged: {
        if (!active) controller.resetSidesToIdle()
        if (sel !== sectionIdFilter) MLState.setupSectionPicked(sel)
    }

    function typeOfSel(s) {
        return ({ "Compass": "mag", "Gyroscope": "gyro", "Accelerometer": "accel", "Level Horizon": "level", "Airspeed": "airspeed" })[s] || ""
    }
    function nameOf(t) {
        return ({ mag: qsTr("나침반"), gyro: qsTr("자이로"), accel: qsTr("가속도계"), level: qsTr("수평"), airspeed: qsTr("대기속도") })[t] || ""
    }
    function sided(t) { return t === "mag" || t === "accel" }

    // ---- the controller (same one QGC's page used) -----------------------------------------------------
    SensorsComponentController {
        id: controller
        statusLog: logSink
        progressBar: progSink
        orientationCalAreaHelpText: helpSink
        onCalibrationActiveChanged: root._activeChanged()
        onOrientationCalSidesStateChanged: root._sidesChanged()
        onWaitingForCancelChanged: if (controller.waitingForCancel) root.cancelAsked = true
    }
    // what the controller writes into (QGC's page had a text area, a progress bar and a help label)
    Item { id: logSink; visible: false; function append(t: string) { root._fcText(t) } }
    Item { id: progSink; visible: false; property real value: 0 }
    Item { id: helpSink; visible: false; property string text: "" }

    Component.onDestruction: if (typeof globals !== "undefined") globals.navigationBlockedReason = ""

    function sideState(k) {
        switch (k) {
        case "down":  return controller.orientationCalDownSideState
        case "up":    return controller.orientationCalUpsideDownSideState
        case "left":  return controller.orientationCalLeftSideState
        case "right": return controller.orientationCalRightSideState
        case "front": return controller.orientationCalNoseDownSideState
        case "back":  return controller.orientationCalTailDownSideState
        }
        return 0
    }
    function sideVisibleNow(k) {
        switch (k) {
        case "down":  return controller.orientationCalDownSideVisible
        case "up":    return controller.orientationCalUpsideDownSideVisible
        case "left":  return controller.orientationCalLeftSideVisible
        case "right": return controller.orientationCalRightSideVisible
        case "front": return controller.orientationCalNoseDownSideVisible
        case "back":  return controller.orientationCalTailDownSideVisible
        }
        return false
    }
    // sides shown: while running, the ones the FC asked for; before, what the chosen sensor will ask for
    function sidesShown() {
        var on = controller.calibrationActive
        var t = on ? runType : typeOfSel(sel)
        var out = []
        for (var i = 0; i < order.length; i++) {
            var k = order[i]
            if (on ? sideVisibleNow(k) : (t === "accel" || (t === "mag" && magSideWanted(k)) || (t === "gyro" && k === "down"))) out.push(k)
        }
        return out
    }
    function magSideWanted(k) {
        if (!controller.parameterExists(-1, "CAL_MAG_SIDES")) return true
        var b = controller.getParameterFact(-1, "CAL_MAG_SIDES").value
        var bit = ({ back: 0, front: 1, left: 2, right: 3, up: 4, down: 5 })[k]
        return (b & (1 << bit)) !== 0
    }
    function nextSide() {
        var s = sidesShown()
        for (var i = 0; i < s.length; i++) if (sideState(s[i]) === 1) return s[i]
        return ""
    }
    function nowSide() {
        var s = sidesShown()
        for (var i = 0; i < s.length; i++) if (sideState(s[i]) === 2) return s[i]
        return ""
    }
    function doneCount() {
        var s = sidesShown(), n = 0
        for (var i = 0; i < s.length; i++) if (sideState(s[i]) === 3) n++
        return n
    }
    function speak(ids, level) { if (typeof mlVoice !== "undefined") mlVoice.guide(ids, level === undefined ? 1 : level) }

    // ---- FC events → screen and voice ------------------------------------------------------------------
    function _fcText(t) {
        var l = fcLog.slice(-79)
        var shown = t.replace(/^\[[^\]]{1,16}\]\s*/, "")
        l.push({ time: new Date(), orig: t, ko: typeof mlFcMsgs !== "undefined" ? mlFcMsgs.ko(shown) : shown })
        fcLog = l; logRev++
        var m = /calibration started: *\d+ +(\w+)/.exec(t)
        if (m) {
            runType = m[1] === "accel" ? "accel" : m[1] === "mag" ? "mag" : m[1] === "gyro" ? "gyro" : m[1] === "level" ? "level" : m[1] === "airspeed" ? "airspeed" : m[1]
            starting = false; blowAsked = false
        }
        if (controller.calibrationActive && /side already completed/.test(t)) speak(["cal_side_already"])
        if (controller.calibrationActive && runType === "airspeed" && !blowAsked && /(blow|airflow|create air)/i.test(t)) { blowAsked = true; speak(["cal_air_blow"]) }
    }
    // the controller's own value: the "active" binding above may not have caught up yet inside its signal
    property bool wasActive: false
    function _activeChanged() {
        var on = controller.calibrationActive
        if (on === wasActive) return
        wasActive = on
        if (typeof globals !== "undefined") globals.navigationBlockedReason = on ? qsTr("진행 중인 보정을 끝내거나 취소한 뒤 이동하세요") : ""
        if (on) {
            result = ""; cancelAsked = false; starting = false
            var st = {}
            for (var i = 0; i < order.length; i++) st[order[i]] = sideState(order[i])
            prevStates = st
            var ids = ["cal_" + ({ mag: "mag", gyro: "gyro", accel: "acc", level: "level", airspeed: "air" })[runType] + "_start"]
            if (sided(runType) && nextSide() !== "") ids.push("cal_side_" + nextSide())
            if (ids[0] !== "cal_undefined_start") speak(ids)
            console.log("MLCAL start " + runType)
        } else {
            resultType = runType
            result = cancelAsked ? "cancel" : (progSink.value >= 0.999 ? "ok" : "fail")
            console.log("MLCAL end " + runType + " " + result)
            var d = ({ mag: "mag", gyro: "gyro", accel: "acc", level: "level", airspeed: "air" })[runType]
            if (result === "ok" && d) speak(["cal_done_" + d])
            else if (result === "fail") speak(["cal_fail"], 2)
            else if (result === "cancel") speak(["cal_cancel"])
            cancelAsked = false
        }
    }
    function _sidesChanged() {
        if (!controller.calibrationActive) return
        var now = {}, toDone = [], toNow = []
        for (var i = 0; i < order.length; i++) {
            var k = order[i]
            now[k] = sideState(k)
            if (now[k] !== prevStates[k]) {
                if (now[k] === 3) toDone.push(k)
                else if (now[k] === 2) toNow.push(k)
            }
        }
        prevStates = now
        if (toNow.length === 1) {
            speak([controller.magCalInProgress ? "cal_rotate" : "cal_hold"])
            console.log("MLCAL side " + toNow[0] + " detected")
        } else if (toDone.length === 1 && progSink.value < 0.999) {
            var nx = nextSide()
            // v1.3.45 "좋습니다. 다섯 방향 남았습니다." — a pack made before these lines keeps the old "이 방향 완료."
            var left = sidesShown().length - doneCount()
            var ok = (left >= 1 && left <= 5 && typeof mlVoice !== "undefined" && mlVoice.canSay("cal_left_" + left)) ? "cal_left_" + left : "cal_side_done"
            // the last side: "가속도계 보정 완료" follows a moment later, so nothing is said here
            if (nx !== "") speak([ok, "cal_side_" + nx])
            else if (left > 0) speak([ok])
            console.log("MLCAL side " + toDone[0] + " done, next " + nx)
        }
    }
    Timer { id: startWait; interval: 9000; onTriggered: root.starting = false }   // the FC refused or did not answer
    Connections {
        target: MLState
        function onCalTestRequested(type) { root.start(type) }
    }

    function start(type) {
        if (active || !controller.vehicle) return
        result = ""; starting = true; startWait.restart(); runType = type
        sel = ({ mag: "Compass", gyro: "Gyroscope", accel: "Accelerometer", level: "Level Horizon", airspeed: "Airspeed" })[type] || sel
        console.log("MLCAL request " + type)
        if (type === "mag") controller.calibrateCompass()
        else if (type === "gyro") controller.calibrateGyro()
        else if (type === "accel") controller.calibrateAccel()
        else if (type === "level") controller.calibrateLevel()
        else if (type === "airspeed") controller.calibrateAirspeed()
    }

    // ---- what is shown -----------------------------------------------------------------------------------
    function paramVal(n) { return controller.parameterExists(-1, n) ? controller.getParameterFact(-1, n).value : 0 }
    readonly property bool allMagsOff: controller.parameterExists(-1, "SYS_HAS_MAG") && controller.getParameterFact(-1, "SYS_HAS_MAG").value === 0
    readonly property bool airspeedOk: typeof vehicleComponent !== "undefined" && vehicleComponent && vehicleComponent.airspeedCalSupported
    readonly property bool armed: !!controller.vehicle && controller.vehicle.armed
    readonly property var tabs: {
        var t = []
        if (!allMagsOff) t.push({ id: "Compass", name: qsTr("나침반"), param: "CAL_MAG0_ID" })
        t.push({ id: "Gyroscope", name: qsTr("자이로"), param: "CAL_GYRO0_ID" })
        t.push({ id: "Accelerometer", name: qsTr("가속도계"), param: "CAL_ACC0_ID" })
        t.push({ id: "Level Horizon", name: qsTr("수평 맞추기"), param: "" })
        if (airspeedOk) t.push({ id: "Airspeed", name: qsTr("대기속도"), param: "" })
        t.push({ id: "Orientations", name: qsTr("장착 방향"), param: "" })
        return t
    }
    function sectionVisible(sectionId) {
        if (sectionId === "Compass") return !allMagsOff
        if (sectionId === "Airspeed") return airspeedOk
        return true
    }
    // preparation shown before starting
    function prep(t) {
        switch (t) {
        case "mag": return [qsTr("금속·전선·자동차에서 2 m 이상 떨어진 곳에서 하세요"), qsTr("프로펠러는 떼고 하는 것을 권장합니다"),
                            qsTr("방향마다 기체를 들고, 화면의 그 방향 그대로 천천히 한 바퀴 돌립니다")]
        case "gyro": return [qsTr("기체를 평평하고 흔들리지 않는 곳에 두세요"), qsTr("보정이 끝날 때까지 기체를 건드리지 마세요")]
        case "accel": return [qsTr("평평한 곳에서 여섯 방향으로 차례로 놓습니다"), qsTr("방향마다 몇 초씩 움직이지 않고 그대로 둡니다"),
                              qsTr("순서는 상관없습니다 — 남은 방향 아무거나 먼저 해도 됩니다")]
        case "level": return [qsTr("기체를 비행할 때와 같은 수평 자세로 두세요"), qsTr("끝날 때까지 움직이지 마세요")]
        case "airspeed": return [qsTr("센서를 바람에서 가려 주세요"), qsTr("안내가 나오면 센서 앞쪽으로 바람을 불어 주세요(구멍을 막지 마세요)")]
        }
        return []
    }
    function sideSay(k) {
        return ({ down: qsTr("기체를 바로 놓으세요"), up: qsTr("기체를 뒤집어 놓으세요"), left: qsTr("왼쪽 면이 아래로 가게 세우세요"),
                  right: qsTr("오른쪽 면이 아래로 가게 세우세요"), front: qsTr("기수가 아래로 가게 세우세요"), back: qsTr("꼬리가 아래로 가게 세우세요") })[k] || ""
    }
    // the one line in big type
    readonly property var headline: {
        logRev; progSink.value
        var t = typeOfSel(sel)
        if (active) {
            if (sided(runType)) {
                var n = nowSide()
                if (n !== "") return { big: runType === "mag" ? qsTr("그 방향 그대로, 천천히 한 바퀴 돌려 주세요") : qsTr("그대로 멈춰 있으세요"),
                                       sub: qsTr("초록 체크가 될 때까지 계속하세요"), tone: "now" }
                var nx = nextSide()
                if (nx !== "") return { big: sideSay(nx), sub: qsTr("다른 남은 방향부터 해도 됩니다 · 방향이 감지되면 다음 안내가 나옵니다"), tone: "now" }
                return { big: qsTr("보정값 계산 중…"), sub: qsTr("기체를 그대로 두세요"), tone: "now" }
            }
            if (runType === "airspeed") return blowAsked ? { big: qsTr("센서 앞쪽으로 바람을 불어 주세요"), sub: qsTr("구멍을 막거나 센서를 만지지 마세요"), tone: "now" }
                                                         : { big: qsTr("센서를 바람에서 가려 주세요"), sub: qsTr("기체가 바람 없는 상태를 재는 중입니다"), tone: "now" }
            return { big: qsTr("기체를 움직이지 마세요"), sub: qsTr("%1 보정 중 — 끝나면 알려 드립니다").arg(nameOf(runType)), tone: "now" }
        }
        if (starting) return { big: qsTr("기체의 응답을 기다리는 중…"), sub: qsTr("응답이 없으면 연결과 시동 상태를 확인하세요"), tone: "now" }
        if (result !== "" && typeOfSel(sel) === resultType) {
            if (result === "ok") return { big: qsTr("%1 보정 완료").arg(nameOf(resultType)),
                                          sub: resultType === "mag" ? qsTr("비행 전에 기체를 재부팅하세요") : qsTr("기체가 보정 완료를 보고했습니다"), tone: "ok" }
            if (result === "fail") return { big: qsTr("보정 실패"), sub: qsTr("아래 기체 메시지에서 이유를 확인하고 다시 시도하세요"), tone: "bad" }
            return { big: qsTr("보정을 취소했습니다"), sub: qsTr("보정값은 바뀌지 않았습니다"), tone: "idle" }
        }
        if (sel === "Orientations") return { big: qsTr("자동비행장치·나침반 장착 방향"), sub: qsTr("기체 앞쪽을 향해 장착했다면 ROTATION_NONE 입니다"), tone: "idle" }
        if (sel === "Level Horizon" && (paramVal("CAL_ACC0_ID") === 0 || paramVal("CAL_GYRO0_ID") === 0))
            return { big: qsTr("가속도계·자이로 보정을 먼저 하세요"), sub: qsTr("수평 맞추기는 두 보정이 끝난 뒤에 할 수 있습니다"), tone: "idle" }
        return { big: qsTr("%1 보정 준비").arg(nameOf(t)), sub: qsTr("아래 준비를 확인하고 [보정 시작]을 누르세요"), tone: "idle" }
    }
    readonly property bool canStart: !active && !starting && !!controller.vehicle && !armed && sel !== "Orientations"
                                     && !(sel === "Level Horizon" && (paramVal("CAL_ACC0_ID") === 0 || paramVal("CAL_GYRO0_ID") === 0))

    // ---- small parts -------------------------------------------------------------------------------------
    component Btn: Rectangle {
        id: b
        property string text
        property string tone: "normal"      // normal primary caution
        property bool on: true
        signal clicked()
        implicitWidth: bt.implicitWidth + 28 * root.u
        implicitHeight: 36 * root.u
        radius: 7 * root.u
        opacity: on ? 1 : 0.45
        color: tone === "primary" ? (bm.pressed ? Qt.darker(MLTheme.accent, 1.2) : MLTheme.accent)
             : (bm.pressed ? MLTheme.pressed : bm.containsMouse ? MLTheme.hover : MLTheme.panelRaised)
        border.color: tone === "caution" ? MLTheme.caution : tone === "primary" ? MLTheme.accent : MLTheme.line
        Text { id: bt; anchors.centerIn: parent; text: b.text; color: b.tone === "primary" ? MLTheme.onAccent : b.tone === "caution" ? MLTheme.caution : MLTheme.text
               font.family: MLTheme.sans; font.pixelSize: MLTheme.fsBody; font.weight: Font.DemiBold }
        MouseArea { id: bm; anchors.fill: parent; hoverEnabled: true; enabled: b.on; cursorShape: Qt.PointingHandCursor; onClicked: b.clicked() }
    }

    Flickable {
        anchors.fill: parent
        contentHeight: body.implicitHeight + 24 * root.u
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar { }

        Column {
            id: body
            width: parent.width - 8 * root.u
            spacing: 12 * root.u

            // sensors, with whether the FC holds calibration values for them
            Flow {
                width: parent.width
                spacing: 8 * root.u
                Repeater {
                    model: root.tabs
                    Rectangle {
                        readonly property bool cur: root.sel === modelData.id
                        readonly property bool has: modelData.param !== "" && root.paramVal(modelData.param) !== 0
                        width: tr.implicitWidth + 24 * root.u; height: 38 * root.u; radius: 8 * root.u
                        color: cur ? MLTheme.alpha(MLTheme.accent, 0.22) : tm.containsMouse ? MLTheme.hover : MLTheme.panelRaised
                        border.color: cur ? MLTheme.accent : MLTheme.line
                        opacity: root.active && !cur ? 0.5 : 1
                        Row {
                            id: tr; anchors.centerIn: parent; spacing: 8 * root.u
                            Text { anchors.verticalCenter: parent.verticalCenter; text: modelData.name; color: MLTheme.text
                                   font.family: MLTheme.sans; font.pixelSize: MLTheme.fsBody; font.weight: cur ? Font.DemiBold : Font.Normal }
                            MLChip { anchors.verticalCenter: parent.verticalCenter; visible: modelData.param !== ""
                                     text: has ? qsTr("보정값 있음") : qsTr("보정 필요"); tone: has ? MLTheme.ok : MLTheme.caution }
                        }
                        MouseArea { id: tm; anchors.fill: parent; hoverEnabled: true; enabled: !root.active
                                    cursorShape: Qt.PointingHandCursor; onClicked: { root.sel = modelData.id; root.result = "" } }
                    }
                }
            }

            GridLayout {
                width: parent.width
                columns: width > 860 * root.u ? 2 : 1
                columnSpacing: 16 * root.u
                rowSpacing: 12 * root.u

                // left: the three steps
                Column {
                    Layout.preferredWidth: parent.columns === 2 ? 280 * root.u : parent.width
                    Layout.alignment: Qt.AlignTop
                    spacing: 8 * root.u
                    visible: root.sel !== "Orientations"
                    Repeater {
                        model: [
                            { n: 1, title: qsTr("준비"), body: root.prep(root.active ? root.runType : root.typeOfSel(root.sel)).join("\n") },
                            { n: 2, title: root.sided(root.active ? root.runType : root.typeOfSel(root.sel)) ? qsTr("방향별로 놓기") : qsTr("측정"),
                              body: root.sided(root.active ? root.runType : root.typeOfSel(root.sel)) ? qsTr("표시된 방향으로 놓고, 초록 체크가 될 때까지 기다립니다") : qsTr("기체가 스스로 잽니다. 움직이지 마세요") },
                            { n: 3, title: qsTr("완료"), body: root.typeOfSel(root.sel) === "mag" ? qsTr("결과 확인 · 기체 재부팅") : qsTr("결과 확인") }
                        ]
                        Rectangle {
                            readonly property int stage: root.active ? 2 : (root.result === "ok" && root.typeOfSel(root.sel) === root.resultType) ? 4 : 1
                            readonly property bool done: modelData.n < stage
                            readonly property bool cur: modelData.n === stage
                            width: parent.width; height: stc.implicitHeight + 20 * root.u; radius: 8 * root.u
                            color: cur ? MLTheme.alpha(MLTheme.accent, 0.12) : MLTheme.tile
                            border.color: cur ? MLTheme.accent : MLTheme.line
                            Row {
                                anchors.fill: parent; anchors.margins: 10 * root.u; spacing: 10 * root.u
                                Rectangle {
                                    width: 24 * root.u; height: width; radius: width / 2
                                    color: done ? MLTheme.ok : cur ? MLTheme.accent : MLTheme.line
                                    Text { anchors.centerIn: parent; text: done ? "✓" : modelData.n; color: done || cur ? MLTheme.onAccent : MLTheme.dim
                                           font.family: MLTheme.sans; font.pixelSize: MLTheme.fsSmall; font.weight: Font.DemiBold }
                                }
                                Column {
                                    id: stc; width: parent.width - 34 * root.u; spacing: 3 * root.u
                                    Text { text: modelData.title; color: MLTheme.text; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsBody; font.weight: Font.DemiBold }
                                    Text { width: parent.width; text: modelData.body; color: MLTheme.dim; wrapMode: Text.WordWrap
                                           font.family: MLTheme.sans; font.pixelSize: MLTheme.fsSmall; lineHeight: 1.15 }
                                }
                            }
                        }
                    }
                    Text {
                        width: parent.width; wrapMode: Text.WordWrap
                        text: qsTr("음성 안내는 기체가 보낸 보정 신호에 맞춰서만 나옵니다. 설정 › 음성 안내 › '센서 보정 안내'에서 끌 수 있습니다.")
                        color: MLTheme.faint; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsLabel
                    }
                }

                // right: what to do now, the sides, progress, actions
                Column {
                    Layout.fillWidth: true
                    Layout.alignment: Qt.AlignTop
                    spacing: 12 * root.u

                    Rectangle {
                        width: parent.width; height: hc.implicitHeight + 26 * root.u; radius: 10 * root.u
                        readonly property color tc: root.headline.tone === "ok" ? MLTheme.ok : root.headline.tone === "bad" ? MLTheme.warning
                                                  : root.headline.tone === "now" ? MLTheme.accent : MLTheme.line
                        color: MLTheme.alpha(tc, root.headline.tone === "idle" ? 0.0 : 0.12)
                        border.color: tc; border.width: root.headline.tone === "idle" ? 1 * root.u : 2 * root.u
                        Column {
                            id: hc
                            anchors.left: parent.left; anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter
                            anchors.margins: 16 * root.u; spacing: 4 * root.u
                            Text { width: parent.width; wrapMode: Text.WordWrap; text: root.headline.big; color: MLTheme.bright
                                   font.family: MLTheme.sans; font.pixelSize: MLTheme.fsBig; font.weight: Font.Bold }
                            Text { width: parent.width; wrapMode: Text.WordWrap; text: root.headline.sub; color: MLTheme.label
                                   font.family: MLTheme.sans; font.pixelSize: MLTheme.fsSmall }
                            Text {
                                visible: typeof mlDemo !== "undefined" && mlDemo.active && !!controller.vehicle && mlDemo.isDemoSysid(controller.vehicle.id)
                                text: qsTr("데모 기체 — 실제 보정이 아닙니다 (보정 과정을 흉내 냅니다)")
                                color: MLTheme.demo; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsLabel; font.weight: Font.DemiBold
                            }
                        }
                    }

                    // the orientations
                    Grid {
                        id: sideGrid
                        visible: root.sel !== "Orientations" && root.sidesShown().length > 0
                        width: parent.width
                        columns: root.sidesShown().length === 1 ? 1 : 3
                        spacing: 9 * root.u
                        readonly property real cw: (width - (columns - 1) * spacing) / columns
                        Repeater {
                            model: root.sidesShown()
                            MLCalSide {
                                width: sideGrid.columns === 1 ? Math.min(sideGrid.width, 260 * root.u) : sideGrid.cw
                                height: 150 * root.u
                                side: modelData
                                calState: { controller.orientationCalSidesStateChanged; return root.sideState(modelData) }
                                next: root.active && root.sided(root.runType) && root.nowSide() === "" && root.nextSide() === modelData
                                model: root.artModel
                                rotating: (root.active ? root.runType : root.typeOfSel(root.sel)) === "mag"
                            }
                        }
                    }

                    Row {
                        visible: sideGrid.visible
                        spacing: 8 * root.u
                        Text {
                            anchors.verticalCenter: parent.verticalCenter
                            text: qsTr("그림의 빨간 부분이 기체 앞쪽(기수)입니다 · 그림:")
                            color: MLTheme.faint; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsLabel
                        }
                        Repeater {
                            model: [{ k: "plane", t: qsTr("고정익") }, { k: "heli", t: qsTr("헬기") }, { k: "quad", t: qsTr("멀티콥터") }]
                            Rectangle {
                                readonly property bool on: root.artModel === modelData.k
                                width: at.implicitWidth + 16 * root.u; height: 24 * root.u; radius: 12 * root.u
                                color: on ? MLTheme.alpha(MLTheme.accent, 0.22) : "transparent"
                                border.color: on ? MLTheme.accent : MLTheme.line
                                Text { id: at; anchors.centerIn: parent; text: modelData.t; color: on ? MLTheme.text : MLTheme.dim
                                       font.family: MLTheme.sans; font.pixelSize: MLTheme.fsLabel }
                                MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: calArt.art = modelData.k }
                            }
                        }
                    }
                    // progress
                    Column {
                        width: parent.width; spacing: 6 * root.u
                        visible: root.active || (root.result === "ok" && root.typeOfSel(root.sel) === root.resultType)
                        Rectangle {
                            width: parent.width; height: 8 * root.u; radius: 4 * root.u; color: MLTheme.line
                            Rectangle { width: parent.width * Math.max(0, Math.min(1, progSink.value)); height: parent.height; radius: parent.radius
                                        color: root.result === "ok" ? MLTheme.ok : MLTheme.accent
                                        Behavior on width { NumberAnimation { duration: MLTheme.anim } } }
                        }
                        Text {
                            text: (root.sided(root.runType) ? qsTr("%1 / %2 방향 완료 · ").arg(root.doneCount()).arg(root.sidesShown().length) : "")
                                  + qsTr("전체 %1%").arg(Math.round(progSink.value * 100))
                            color: MLTheme.dim; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsSmall
                        }
                    }

                    // mounting orientations (the old "Set Orientations" dialog, as a section)
                    Column {
                        visible: root.sel === "Orientations"
                        width: parent.width; spacing: 10 * root.u
                        readonly property bool fixed: QGroundControl.corePlugin.options.sensorsHaveFixedOrientation
                        Text { visible: parent.fixed; text: qsTr("이 기체는 장착 방향이 고정되어 있어 바꿀 수 없습니다"); color: MLTheme.dim
                               font.family: MLTheme.sans; font.pixelSize: MLTheme.fsSmall }
                        Row {
                            visible: !parent.fixed && controller.parameterExists(-1, "SENS_BOARD_ROT")
                            spacing: 12 * root.u
                            Text { anchors.verticalCenter: parent.verticalCenter; width: 170 * root.u; text: qsTr("자동비행장치 장착 방향")
                                   color: MLTheme.label; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsBody }
                            FactComboBox { sizeToContents: true; fact: controller.parameterExists(-1, "SENS_BOARD_ROT") ? controller.getParameterFact(-1, "SENS_BOARD_ROT") : null }
                        }
                        Repeater {
                            model: parent.fixed ? 0 : 4
                            Row {
                                readonly property string idp: "CAL_MAG" + index + "_ID"
                                readonly property string rotp: "CAL_MAG" + index + "_ROT"
                                // id > 0: compass present; rot < 0: internal compass (follows the autopilot)
                                visible: controller.parameterExists(-1, idp) && controller.parameterExists(-1, rotp)
                                         && controller.getParameterFact(-1, idp).value > 0 && controller.getParameterFact(-1, rotp).value >= 0
                                spacing: 12 * root.u
                                Text { anchors.verticalCenter: parent.verticalCenter; width: 170 * root.u; text: qsTr("외장 나침반 %1 방향").arg(index + 1)
                                       color: MLTheme.label; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsBody }
                                FactComboBox { sizeToContents: true
                                               fact: parent.visible ? controller.getParameterFact(-1, parent.rotp) : null }
                            }
                        }
                        Text { width: parent.width; wrapMode: Text.WordWrap; color: MLTheme.faint; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsLabel
                               text: qsTr("방향을 바꿨다면 기체를 재부팅한 뒤 나침반·가속도계를 다시 보정하세요.") }
                    }

                    // actions
                    Flow {
                        width: parent.width; spacing: 8 * root.u
                        Btn {
                            visible: !root.active && root.sel !== "Orientations"
                            text: root.result !== "" && root.typeOfSel(root.sel) === root.resultType ? qsTr("다시 보정") : qsTr("보정 시작")
                            tone: "primary"; on: root.canStart
                            onClicked: root.start(root.typeOfSel(root.sel))
                        }
                        Btn {
                            visible: root.active
                            text: controller.waitingForCancel ? qsTr("취소 응답 기다리는 중…") : qsTr("취소")
                            on: !controller.waitingForCancel
                            onClicked: controller.cancelCalibration()
                        }
                        Btn {
                            id: rebootBtn
                            property bool armedPress: false
                            visible: !root.active && ((root.result === "ok" && root.resultType === "mag" && root.sel === "Compass") || root.sel === "Orientations")
                            text: armedPress ? qsTr("한 번 더 눌러 재부팅") : qsTr("기체 재부팅")
                            tone: "caution"; on: !!controller.vehicle && !root.armed
                            onClicked: {
                                if (!armedPress) { armedPress = true; rebootArm.restart(); return }
                                armedPress = false
                                console.log("MLCAL reboot")
                                controller.vehicle.rebootVehicle()
                            }
                            Timer { id: rebootArm; interval: 4000; onTriggered: rebootBtn.armedPress = false }
                        }
                        Btn {
                            id: resetBtn
                            property bool armedPress: false
                            visible: !root.active && root.sel === "Orientations"
                            text: armedPress ? qsTr("한 번 더 눌러 모든 설정 초기화") : qsTr("공장 초기화(모든 파라미터)")
                            tone: "caution"; on: !!controller.vehicle && !root.armed
                            onClicked: {
                                if (!armedPress) { armedPress = true; resetArm.restart(); return }
                                armedPress = false
                                controller.resetFactoryParameters()
                            }
                            Timer { id: resetArm; interval: 4000; onTriggered: resetBtn.armedPress = false }
                        }
                        Btn {
                            visible: root.sel !== "Orientations"
                            text: root.showLog ? qsTr("기체 메시지 닫기") : qsTr("기체 메시지 보기") + (root.fcLog.length ? " (" + root.fcLog.length + ")" : "")
                            onClicked: root.showLog = !root.showLog
                        }
                        Btn { visible: root.showNextButton; text: qsTr("다음"); onClicked: root.nextButtonClicked() }
                        Text {
                            visible: root.armed
                            height: 36 * root.u; verticalAlignment: Text.AlignVCenter
                            text: qsTr("시동 중에는 보정할 수 없습니다"); color: MLTheme.caution
                            font.family: MLTheme.sans; font.pixelSize: MLTheme.fsSmall
                        }
                    }

                    // the FC's own messages, in Korean with the original underneath
                    Rectangle {
                        visible: root.showLog || root.result === "fail"
                        width: parent.width; height: Math.min(260 * root.u, lc.implicitHeight + 16 * root.u); radius: 8 * root.u
                        color: MLTheme.tile; border.color: MLTheme.line
                        Flickable {
                            anchors.fill: parent; anchors.margins: 8 * root.u
                            contentHeight: lc.implicitHeight; clip: true; boundsBehavior: Flickable.StopAtBounds
                            ScrollBar.vertical: ScrollBar { }
                            Column {
                                id: lc; width: parent.width; spacing: 4 * root.u
                                Text { visible: root.fcLog.length === 0; text: qsTr("아직 받은 메시지가 없습니다"); color: MLTheme.faint
                                       font.family: MLTheme.sans; font.pixelSize: MLTheme.fsSmall }
                                Repeater {
                                    model: { root.logRev; return root.fcLog.slice().reverse() }
                                    Column {
                                        width: parent.width
                                        Text { width: parent.width; wrapMode: Text.WordWrap; color: MLTheme.text
                                               text: Qt.formatTime(modelData.time, "hh:mm:ss") + "  " + modelData.ko
                                               font.family: MLTheme.sans; font.pixelSize: MLTheme.fsSmall }
                                        Text { visible: modelData.ko !== modelData.orig; width: parent.width; wrapMode: Text.WordWrap; color: MLTheme.faint
                                               text: modelData.orig; font.family: MLTheme.mono; font.pixelSize: MLTheme.fsLabel }
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}
