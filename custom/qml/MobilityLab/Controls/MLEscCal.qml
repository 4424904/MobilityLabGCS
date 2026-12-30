import QtQuick

import QGroundControl
import QGroundControl.Controls
import QGroundControl.AutoPilotPlugins.PX4

// v1.3.46 PX4 power page, top: ESC calibration in four steps, with the warning first and each step spoken.
// The same PowerComponentController QGC's dialog uses does the work (calibrateEsc, then the flight controller's
// messages: connect battery → battery connected → done / failed). Every line is said only when that message came.
Rectangle {
    id: root
    readonly property real u: MLTheme.u
    implicitHeight: col.implicitHeight + 24 * u
    radius: 12 * u
    color: MLTheme.panel
    border.color: MLTheme.line

    PowerComponentController { id: ctl }
    readonly property var veh: QGroundControl.multiVehicleManager.activeVehicle
    readonly property bool canStart: !!veh && !veh.armed && (phase === "" || phase === "done" || phase === "fail")
    property string phase: ""        // "", start, connect, wait, done, fail
    property string detail: ""
    property bool armedPress: false
    function say(id, lvl) { if (typeof mlVoice !== "undefined") mlVoice.guide([id], lvl === undefined ? 1 : lvl) }

    Connections {
        target: ctl
        function onConnectBattery() { root.phase = "connect"; root.detail = ""; root.say("esc_connect") }
        function onBatteryConnected() { root.phase = "wait"; root.say("esc_wait") }
        function onCalibrationSuccess() { root.phase = "done"; root.say("esc_done") }
        function onCalibrationFailed(errorMessage) { root.phase = "fail"; root.detail = errorMessage; root.say("esc_fail", 2) }
        function onDisconnectBattery() { root.phase = "fail"; root.detail = qsTr("배터리가 연결된 채로 시작했습니다. 배터리를 빼고 다시 시작하세요."); root.say("esc_unplug", 2) }
        function onOldFirmware() { root.phase = "fail"; root.detail = qsTr("이 기체 펌웨어에서는 ESC 보정을 할 수 없습니다. 펌웨어를 업데이트하세요.") }
        function onNewerFirmware() { root.phase = "fail"; root.detail = qsTr("이 기체 펌웨어는 이 GCS보다 새것이라 ESC 보정을 할 수 없습니다.") }
    }
    Timer { id: pressReset; interval: 4000; onTriggered: root.armedPress = false }
    // no answer from the vehicle after the start (old firmware, link to a simulator, …): say so instead of waiting forever
    Timer {
        id: noAnswer
        interval: 20000
        running: root.phase === "start"
        onTriggered: { root.phase = "fail"; root.detail = qsTr("기체가 20초 동안 응답하지 않았습니다. USB 연결과 펌웨어를 확인하세요.") }
    }

    readonly property int cur: phase === "start" ? 2 : phase === "connect" ? 2 : phase === "wait" ? 3 : phase === "done" ? 4 : (phase === "" ? 0 : -1)
    readonly property var steps: [
        qsTr("프로펠러를 모두 떼고 배터리를 뺍니다. 기체는 USB로만 연결합니다"),
        qsTr("[ESC 보정 시작] → \"배터리를 연결하세요\"가 나오면 배터리를 연결합니다"),
        qsTr("신호음이 끝날 때까지 기다립니다 (기체에 손대지 않기)"),
        qsTr("\"ESC 보정 완료\"가 나오면 배터리를 뺍니다")
    ]

    Column {
        id: col
        anchors { left: parent.left; right: parent.right; top: parent.top; margins: 14 * root.u }
        spacing: 8 * root.u
        Row {
            width: parent.width
            spacing: 10 * root.u
            Text { anchors.verticalCenter: parent.verticalCenter; text: qsTr("ESC 보정"); color: MLTheme.bright; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsBody * 1.1; font.weight: Font.Bold }
            Text { anchors.verticalCenter: parent.verticalCenter; text: qsTr("PWM ESC를 처음 달았거나 모터 반응이 서로 다를 때 한 번 합니다. DShot ESC는 필요 없습니다."); color: MLTheme.dim; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsLabel }
        }
        Rectangle {
            width: parent.width; height: wt.implicitHeight + 14 * root.u; radius: 8 * root.u
            color: MLTheme.cautionFill; border.color: MLTheme.alpha(MLTheme.caution, 0.6)
            Text {
                id: wt
                anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter; margins: 10 * root.u }
                wrapMode: Text.WordWrap; textFormat: Text.StyledText
                text: qsTr("⚠ 모터가 최대 세기로 돌 수 있습니다. <b>프로펠러를 모두 떼고</b>, 배터리는 안내가 나올 때만 연결하세요.")
                color: MLTheme.caution; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsSmall
            }
        }
        Row {
            width: parent.width
            spacing: 14 * root.u
            Column {
                width: parent.width - btnCol.width - parent.spacing
                spacing: 2 * root.u
                Repeater {
                    model: root.steps
                    Row {
                        spacing: 8 * root.u
                        readonly property bool done: root.cur > index + 1 || root.phase === "done"
                        readonly property bool now: root.cur === index + 1 && root.phase !== "done"
                        Rectangle {
                            width: 22 * root.u; height: width; radius: width / 2
                            color: parent.done ? MLTheme.alpha(MLTheme.ok, 0.25) : parent.now ? MLTheme.accent : MLTheme.panelRaised
                            border.color: parent.done ? MLTheme.ok : parent.now ? MLTheme.accent : MLTheme.line
                            Text { anchors.centerIn: parent; text: parent.parent.done ? "✓" : index + 1; color: parent.parent.done ? MLTheme.ok : parent.parent.now ? MLTheme.onAccent : MLTheme.dim; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsLabel; font.weight: Font.Bold }
                        }
                        Text { anchors.verticalCenter: parent.verticalCenter; text: modelData; color: parent.now ? MLTheme.bright : parent.done ? MLTheme.dim : MLTheme.text; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsSmall; font.weight: parent.now ? Font.Bold : Font.Normal }
                    }
                }
                Text {
                    visible: root.phase === "fail" || root.phase === "done"
                    width: parent.width; wrapMode: Text.WordWrap; topPadding: 4 * root.u
                    text: root.phase === "done" ? qsTr("ESC 보정 완료. 배터리를 빼도 됩니다.") : qsTr("ESC 보정 실패: %1").arg(root.detail)
                    color: root.phase === "done" ? MLTheme.ok : MLTheme.warning; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsSmall; font.weight: Font.Bold
                }
            }
            Column {
                id: btnCol
                width: 220 * root.u
                spacing: 6 * root.u
                Rectangle {
                    width: parent.width; height: 42 * root.u; radius: 8 * root.u
                    opacity: root.canStart ? 1 : 0.5
                    color: !root.canStart ? MLTheme.panelRaised : root.armedPress ? MLTheme.caution : MLTheme.alpha(MLTheme.caution, 0.18)
                    border.color: MLTheme.caution
                    Text {
                        anchors.centerIn: parent
                        text: !root.veh ? qsTr("기체가 연결되지 않았습니다") : root.veh.armed ? qsTr("시동 중에는 할 수 없습니다")
                            : (root.phase === "connect" || root.phase === "wait" || root.phase === "start") ? qsTr("보정 중…")
                            : root.armedPress ? qsTr("한 번 더 누르면 시작") : qsTr("ESC 보정 시작")
                        color: root.armedPress ? "#1a1000" : MLTheme.caution
                        font.family: MLTheme.sans; font.pixelSize: MLTheme.fsBody; font.weight: Font.Bold
                    }
                    MouseArea {
                        anchors.fill: parent
                        enabled: root.canStart
                        cursorShape: Qt.PointingHandCursor
                        onClicked: {
                            if (!root.armedPress) { root.armedPress = true; pressReset.restart(); return }
                            root.armedPress = false
                            root.phase = "start"; root.detail = ""
                            root.say("esc_start")
                            console.log("MLESC start")
                            ctl.calibrateEsc()
                        }
                    }
                }
                Text { width: parent.width; wrapMode: Text.WordWrap; text: qsTr("두 번 눌러 시작합니다."); color: MLTheme.faint; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsLabel }
            }
        }
    }
}
