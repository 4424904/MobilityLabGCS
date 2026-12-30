import QtQuick
import QtQuick.Controls
import QtQuick.Dialogs

import QGroundControl
import QGroundControl.Controls
import QGroundControl.VehicleSetup

// v1.3.46 transmitter (RC) calibration, our own screen in place of QGC's RemoteControlCalibration layout.
// The same RemoteControlCalibrationController runs the calibration: it still writes each instruction into
// `statusText`, enables `nextButton`/`cancelButton`, and moves on only when the sticks the flight controller reports
// reach the asked position. What changes is what the operator sees: the step in big Korean words (the same words the
// voice says), a transmitter with the stick to move and where, the steps so far, and the incoming channel values.
Item {
    id: root
    required property var controller
    property Component additionalSetupComponent
    property alias statusText: statusText
    property alias cancelButton: cancelButton
    property alias nextButton: nextButton
    readonly property real u: MLTheme.u

    // the controller writes here (QGC text); we show our own words for the same step
    Text { id: statusText; visible: false }
    MLRcCalVoice { id: voice; label: statusText; calibrating: root.controller.calibrating }

    readonly property string step: voice.current
    readonly property var steps: [
        { id: "begin",            t: qsTr("준비: 스틱 가운데 · 스로틀 아래") },
        { id: "rc_cal_thr_up",    t: qsTr("스로틀 끝까지 올리기") },
        { id: "rc_cal_thr_down",  t: qsTr("스로틀 끝까지 내리기") },
        { id: "rc_cal_yaw_left",  t: qsTr("요 스틱 왼쪽 끝") },
        { id: "rc_cal_yaw_right", t: qsTr("요 스틱 오른쪽 끝") },
        { id: "rc_cal_roll_left", t: qsTr("롤 스틱 왼쪽 끝") },
        { id: "rc_cal_roll_right", t: qsTr("롤 스틱 오른쪽 끝") },
        { id: "rc_cal_pitch_down", t: qsTr("피치 스틱 아래 끝") },
        { id: "rc_cal_pitch_up",  t: qsTr("피치 스틱 위 끝") },
        { id: "rc_cal_pitch_center", t: qsTr("피치 스틱 가운데") },
        { id: "rc_cal_switches",  t: qsTr("스위치 · 다이얼 끝까지 움직이기") },
        { id: "rc_cal_done",      t: qsTr("저장") }
    ]
    readonly property int stepIndex: {
        if (!controller.calibrating) return -1
        if (step === "rc_cal_begin_down" || step === "rc_cal_begin_center") return 0
        for (var i = 1; i < steps.length; i++) if (steps[i].id === step) return i
        return 0
    }
    readonly property var sayText: ({
        "rc_cal_begin_down":   qsTr("스로틀을 끝까지 내리세요. 모터 전원을 끄고 프로펠러를 떼세요. 준비되면 [다음]을 누르세요."),
        "rc_cal_begin_center": qsTr("스틱을 모두 가운데에 두세요. 모터 전원을 끄세요. 준비되면 [다음]을 누르세요."),
        "rc_cal_thr_up":       qsTr("스로틀을 끝까지 올리고 그대로 두세요"),
        "rc_cal_thr_down":     qsTr("스로틀을 끝까지 내리세요"),
        "rc_cal_yaw_left":     qsTr("요 스틱을 왼쪽 끝까지 미세요"),
        "rc_cal_yaw_right":    qsTr("요 스틱을 오른쪽 끝까지 미세요"),
        "rc_cal_roll_left":    qsTr("롤 스틱을 왼쪽 끝까지 미세요"),
        "rc_cal_roll_right":   qsTr("롤 스틱을 오른쪽 끝까지 미세요"),
        "rc_cal_pitch_down":   qsTr("피치 스틱을 아래 끝까지 내리세요"),
        "rc_cal_pitch_up":     qsTr("피치 스틱을 위 끝까지 올리세요"),
        "rc_cal_pitch_center": qsTr("피치 스틱을 가운데로 놓으세요"),
        "rc_cal_switches":     qsTr("모든 스위치와 다이얼을 끝에서 끝까지 움직인 뒤 [다음]을 누르세요"),
        "rc_cal_done":         qsTr("값 수집 완료. [다음]을 눌러 저장하세요")
    })
    readonly property string bigText: !controller.calibrating
        ? (controller.channelCount === 0 ? qsTr("조종기를 켜세요") : qsTr("조종기 보정을 시작하려면 [보정 시작]을 누르세요"))
        : (sayText[step] !== undefined ? sayText[step] : statusText.text)
    readonly property string smallText: !controller.calibrating
        ? (controller.channelCount === 0 ? qsTr("조종기 신호가 들어오지 않습니다. 조종기와 수신기 연결을 확인하세요.")
                                         : qsTr("시작하기 전에 조종기의 트림 · 서브트림을 모두 0으로 맞추세요. 지금 채널 %1개가 들어옵니다.").arg(controller.channelCount))
        : (stepIndex >= 1 && stepIndex <= 9 ? qsTr("스틱이 그 자리에 가면 \"좋습니다\"와 함께 다음 단계로 넘어갑니다") : "")

    // stick names by transmitter mode (Mode 2: throttle on the left)
    readonly property var stickNames: [
        [qsTr("왼쪽 스틱 · 피치 / 요"), qsTr("오른쪽 스틱 · 스로틀 / 롤")],
        [qsTr("왼쪽 스틱 · 스로틀 / 요"), qsTr("오른쪽 스틱 · 피치 / 롤")],
        [qsTr("왼쪽 스틱 · 피치 / 롤"), qsTr("오른쪽 스틱 · 스로틀 / 요")],
        [qsTr("왼쪽 스틱 · 스로틀 / 롤"), qsTr("오른쪽 스틱 · 피치 / 요")]
    ]
    readonly property var names: stickNames[Math.max(0, Math.min(3, controller.transmitterMode - 1))]

    // ---- the parts -----------------------------------------------------------------------------------------
    component Btn: Rectangle {
        id: b
        property string text
        property string label: text
        property bool primary: false
        property bool caution: false
        signal clicked()
        implicitWidth: bt.implicitWidth + 30 * root.u
        implicitHeight: 40 * root.u
        radius: 8 * root.u
        opacity: enabled ? 1 : 0.45
        color: primary ? (bm.pressed ? Qt.darker(MLTheme.accent, 1.2) : MLTheme.accent) : (bm.containsMouse ? MLTheme.hover : MLTheme.panelRaised)
        border.color: primary ? "transparent" : (caution ? MLTheme.caution : MLTheme.line)
        Text { id: bt; anchors.centerIn: parent; text: b.label; color: b.primary ? MLTheme.onAccent : (b.caution ? MLTheme.caution : MLTheme.text); font.family: MLTheme.sans; font.pixelSize: MLTheme.fsBody; font.weight: Font.Bold }
        MouseArea { id: bm; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: b.clicked() }
    }

    component Gimbal: Item {
        id: g
        property real tx: 0        // target, -1..1 (from the controller)
        property real ty: 0
        property string name
        readonly property bool active: root.controller.calibrating && (Math.abs(tx) > 0.2 || Math.abs(ty) > 0.2)
        width: 200 * root.u; height: width + 30 * root.u
        Rectangle {
            id: ring
            width: parent.width; height: width; radius: width / 2
            color: MLTheme.tile
            border.width: g.active ? 3 : 1.5
            border.color: g.active ? MLTheme.accent : MLTheme.lineStrong
            Rectangle { anchors.centerIn: parent; width: parent.width * 0.86; height: 1.5; color: MLTheme.line }
            Rectangle { anchors.centerIn: parent; height: parent.height * 0.86; width: 1.5; color: MLTheme.line }
            Canvas {
                id: arrow
                anchors.fill: parent
                visible: g.active
                property real tx: g.tx
                property real ty: g.ty
                onTxChanged: requestPaint()
                onTyChanged: requestPaint()
                onVisibleChanged: requestPaint()
                onPaint: {
                    var c = getContext("2d"); c.reset()
                    var cx = width / 2, cy = height / 2, R = width * 0.36
                    var ex = cx + tx * R, ey = cy - ty * R
                    var dx = ex - cx, dy = ey - cy, L = Math.sqrt(dx * dx + dy * dy)
                    if (L < 4) return
                    var ux = dx / L, uy = dy / L, hl = 16 * root.u
                    c.strokeStyle = MLTheme.accent; c.fillStyle = MLTheme.accent; c.lineWidth = 6 * root.u; c.lineCap = "round"
                    c.beginPath(); c.moveTo(cx + ux * 8, cy + uy * 8); c.lineTo(ex - ux * hl, ey - uy * hl); c.stroke()
                    c.beginPath(); c.moveTo(ex, ey)
                    c.lineTo(ex - ux * hl - uy * hl * 0.6, ey - uy * hl + ux * hl * 0.6)
                    c.lineTo(ex - ux * hl + uy * hl * 0.6, ey - uy * hl - ux * hl * 0.6); c.closePath(); c.fill()
                }
            }
            Rectangle {   // where the stick should go (centre when idle)
                readonly property real reach: parent.width * 0.36
                width: 40 * root.u; height: width; radius: width / 2
                x: parent.width / 2 + g.tx * reach - width / 2
                y: parent.height / 2 - g.ty * reach - height / 2
                color: g.active ? MLTheme.accent : MLTheme.lineStrong
                border.width: 3; border.color: g.active ? Qt.lighter(MLTheme.accent, 1.5) : MLTheme.line
                Behavior on x { NumberAnimation { duration: 180 } }
                Behavior on y { NumberAnimation { duration: 180 } }
            }
        }
        Text {
            anchors { top: ring.bottom; topMargin: 8 * root.u; horizontalCenter: ring.horizontalCenter }
            text: g.name
            color: g.active ? MLTheme.bright : MLTheme.dim; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsSmall; font.weight: g.active ? Font.Bold : Font.Normal
        }
    }

    component ChanBar: Item {
        id: cb
        property string name
        property bool mapped: true
        property int value: 0
        width: parent ? parent.width : 300; height: 22 * root.u
        readonly property real f: Math.max(0, Math.min(1, (value - root.controller.channelValueMin) / Math.max(1, root.controller.channelValueMax - root.controller.channelValueMin)))
        Text { id: cn; width: 70 * root.u; anchors.verticalCenter: parent.verticalCenter; text: cb.name; color: MLTheme.label; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsSmall }
        Rectangle {
            id: track
            anchors { left: cn.right; right: cv.left; rightMargin: 8 * root.u; verticalCenter: parent.verticalCenter }
            height: 10 * root.u; radius: height / 2; color: MLTheme.tile
            Rectangle { visible: cb.mapped; anchors.verticalCenter: parent.verticalCenter; x: Math.min(parent.width / 2, parent.width * cb.f); width: Math.abs(parent.width * cb.f - parent.width / 2); height: parent.height; radius: height / 2; color: MLTheme.accent }
            Rectangle { anchors.centerIn: parent; width: 1.5; height: parent.height + 6 * root.u; color: MLTheme.lineStrong }
        }
        Text {
            id: cv
            anchors { right: parent.right; verticalCenter: parent.verticalCenter }
            width: 54 * root.u; horizontalAlignment: Text.AlignRight
            text: cb.mapped ? cb.value : qsTr("미지정")
            color: cb.mapped ? MLTheme.text : MLTheme.caution; font.family: MLTheme.mono; font.pixelSize: MLTheme.fsSmall
        }
    }

    // ---- layout --------------------------------------------------------------------------------------------
    Flickable {
        anchors.fill: parent
        contentHeight: col.height + 20 * root.u
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar { }

        Column {
            id: col
            width: parent.width
            spacing: 12 * root.u

            // what to do now
            Rectangle {
                width: parent.width
                height: Math.max(nowCol.implicitHeight, btnRow.implicitHeight) + 28 * root.u
                radius: 12 * root.u
                color: root.controller.calibrating ? MLTheme.alpha(MLTheme.accent, 0.12) : MLTheme.panel
                border.color: root.controller.calibrating ? MLTheme.alpha(MLTheme.accent, 0.5) : MLTheme.line
                Column {
                    id: nowCol
                    anchors { left: parent.left; right: btnRow.left; verticalCenter: parent.verticalCenter; leftMargin: 18 * root.u; rightMargin: 14 * root.u }
                    spacing: 4 * root.u
                    Text {
                        text: root.controller.calibrating ? qsTr("조종기 보정 · %1 / %2 단계").arg(root.stepIndex + 1).arg(root.steps.length) : qsTr("조종기 보정")
                        color: MLTheme.dim; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsLabel
                    }
                    Text {
                        width: parent.width; wrapMode: Text.WordWrap
                        text: root.bigText
                        color: MLTheme.bright; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsTitle * 1.2; font.weight: Font.Bold
                    }
                    Text {
                        width: parent.width; wrapMode: Text.WordWrap; visible: text !== ""
                        text: root.smallText
                        color: MLTheme.label; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsSmall
                    }
                }
                Row {
                    id: btnRow
                    anchors { right: parent.right; rightMargin: 16 * root.u; verticalCenter: parent.verticalCenter }
                    spacing: 8 * root.u
                    Btn {
                        visible: root.controller.oneSidedButtonVisible
                        label: qsTr("한쪽만 있는 채널")
                        onClicked: root.controller.oneSidedButtonClicked()
                    }
                    Btn {
                        id: cancelButton
                        caution: true
                        visible: root.controller.calibrating
                        label: qsTr("보정 취소")
                        onClicked: root.controller.cancelButtonClicked()
                    }
                    Btn {
                        id: nextButton
                        primary: true
                        label: root.controller.calibrating ? qsTr("다음") : qsTr("보정 시작")
                        onClicked: {
                            if (!root.controller.calibrating) {
                                if (root.controller.channelCount < root.controller.minChannelCount) {
                                    QGroundControl.showMessageDialog(root, qsTr("조종기 준비 안 됨"),
                                        root.controller.channelCount === 0 ? qsTr("조종기를 켜세요.")
                                                                           : qsTr("비행하려면 채널이 %1개 이상 필요합니다. 지금 %2개가 들어옵니다.").arg(root.controller.minChannelCount).arg(root.controller.channelCount))
                                    return
                                }
                            }
                            root.controller.nextButtonClicked()
                        }
                    }
                }
            }

            Row {
                width: parent.width
                spacing: 12 * root.u
                readonly property real sideW: Math.max(250 * root.u, Math.min(320 * root.u, width * 0.3))

                // transmitter + live values
                Rectangle {
                    width: parent.width - parent.sideW - parent.spacing
                    height: txCol.implicitHeight + 28 * root.u
                    radius: 12 * root.u
                    color: MLTheme.panel; border.color: MLTheme.line
                    Column {
                        id: txCol
                        anchors { left: parent.left; right: parent.right; top: parent.top; margins: 14 * root.u }
                        spacing: 14 * root.u
                        // the transmitter
                        Item {
                            width: parent.width
                            height: Math.min(270 * root.u, width * 0.42)
                            Rectangle {
                                id: body
                                anchors.centerIn: parent
                                width: Math.min(parent.width, parent.height * 2.1); height: parent.height
                                radius: height * 0.32
                                gradient: Gradient { GradientStop { position: 0; color: Qt.lighter(MLTheme.panelRaised, 1.25) } GradientStop { position: 1; color: MLTheme.panelRaised } }
                                border.color: MLTheme.lineStrong
                                Rectangle { width: 8 * root.u; height: 34 * root.u; radius: 4 * root.u; color: MLTheme.lineStrong; anchors { horizontalCenter: parent.horizontalCenter; bottom: parent.top; bottomMargin: -4 * root.u } }
                                Gimbal {
                                    width: body.height * 0.58
                                    anchors { left: parent.left; leftMargin: body.width * 0.1; verticalCenter: parent.verticalCenter; verticalCenterOffset: 6 * root.u }
                                    tx: root.controller.stickDisplayPositions[0]; ty: root.controller.stickDisplayPositions[1]
                                    name: root.names[0]
                                }
                                Gimbal {
                                    visible: !root.controller.singleStickDisplay
                                    width: body.height * 0.58
                                    anchors { right: parent.right; rightMargin: body.width * 0.1; verticalCenter: parent.verticalCenter; verticalCenterOffset: 6 * root.u }
                                    tx: root.controller.stickDisplayPositions[2]; ty: root.controller.stickDisplayPositions[3]
                                    name: root.names[1]
                                }
                            }
                        }
                        Row {
                            width: parent.width
                            spacing: 24 * root.u
                            Column {
                                width: parent.width - modeCol.width - parent.spacing
                                spacing: 6 * root.u
                                Text { text: qsTr("조종기에서 들어오는 값"); color: MLTheme.dim; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsLabel }
                                ChanBar { name: qsTr("스로틀"); mapped: root.controller.throttleChannelMapped; value: root.controller.adjustedThrottleChannelValue }
                                ChanBar { name: qsTr("요"); mapped: root.controller.yawChannelMapped; value: root.controller.adjustedYawChannelValue }
                                ChanBar { name: qsTr("피치"); mapped: root.controller.pitchChannelMapped; value: root.controller.adjustedPitchChannelValue }
                                ChanBar { name: qsTr("롤"); mapped: root.controller.rollChannelMapped; value: root.controller.adjustedRollChannelValue }
                            }
                            Column {
                                id: modeCol
                                width: 230 * root.u
                                spacing: 6 * root.u
                                Text { text: qsTr("조종기 방식"); color: MLTheme.dim; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsLabel }
                                Flow {
                                    width: parent.width; spacing: 6 * root.u
                                    Repeater {
                                        model: [1, 2, 3, 4]
                                        Rectangle {
                                            readonly property bool on: root.controller.transmitterMode === modelData
                                            width: mt.implicitWidth + 18 * root.u; height: 30 * root.u; radius: 15 * root.u
                                            opacity: root.controller.calibrating ? 0.5 : 1
                                            color: on ? MLTheme.accent : MLTheme.panelRaised; border.color: on ? MLTheme.accent : MLTheme.line
                                            Text { id: mt; anchors.centerIn: parent; text: modelData === 2 ? qsTr("모드 2 (왼쪽 스로틀)") : qsTr("모드 %1").arg(modelData); color: parent.on ? MLTheme.onAccent : MLTheme.text; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsSmall; font.weight: parent.on ? Font.Bold : Font.Normal }
                                            MouseArea { anchors.fill: parent; enabled: !root.controller.calibrating; cursorShape: Qt.PointingHandCursor; onClicked: root.controller.transmitterMode = modelData }
                                        }
                                    }
                                }
                                Row {
                                    spacing: 8 * root.u
                                    visible: !root.controller.joystickMode
                                    QGCCheckBox {
                                        checked: root.controller.centeredThrottle
                                        enabled: !root.controller.calibrating
                                        onClicked: root.controller.centeredThrottle = checked
                                    }
                                    Text { anchors.verticalCenter: parent.verticalCenter; text: qsTr("스로틀이 가운데로 돌아오는 조종기"); color: MLTheme.label; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsSmall }
                                }
                                Text { width: parent.width; wrapMode: Text.WordWrap; text: qsTr("그림의 스틱 이름이 실제 조종기와 다르면 방식을 바꾸세요. 보정 중에는 바꿀 수 없습니다."); color: MLTheme.faint; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsLabel }
                            }
                        }
                    }
                }

                // steps
                Rectangle {
                    width: parent.sideW
                    height: stCol.implicitHeight + 28 * root.u
                    radius: 12 * root.u
                    color: MLTheme.panel; border.color: MLTheme.line
                    Column {
                        id: stCol
                        anchors { left: parent.left; right: parent.right; top: parent.top; margins: 14 * root.u }
                        spacing: 3 * root.u
                        Text { text: qsTr("단계"); bottomPadding: 6 * root.u; color: MLTheme.bright; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsBody; font.weight: Font.Bold }
                        Repeater {
                            model: root.steps
                            Rectangle {
                                readonly property bool done: root.stepIndex > index
                                readonly property bool cur: root.stepIndex === index
                                width: stCol.width; height: 30 * root.u; radius: 7 * root.u
                                color: cur ? MLTheme.alpha(MLTheme.accent, 0.16) : "transparent"
                                border.color: cur ? MLTheme.alpha(MLTheme.accent, 0.6) : "transparent"
                                Rectangle {
                                    id: dot
                                    anchors { left: parent.left; leftMargin: 6 * root.u; verticalCenter: parent.verticalCenter }
                                    width: 22 * root.u; height: width; radius: width / 2
                                    color: parent.done ? MLTheme.alpha(MLTheme.ok, 0.25) : (parent.cur ? MLTheme.accent : MLTheme.panelRaised)
                                    border.color: parent.done ? MLTheme.ok : (parent.cur ? MLTheme.accent : MLTheme.line)
                                    Text { anchors.centerIn: parent; text: parent.parent.done ? "✓" : (index + 1); color: parent.parent.done ? MLTheme.ok : (parent.parent.cur ? MLTheme.onAccent : MLTheme.dim); font.family: MLTheme.sans; font.pixelSize: MLTheme.fsLabel; font.weight: Font.Bold }
                                }
                                Text {
                                    anchors { left: dot.right; leftMargin: 10 * root.u; right: parent.right; verticalCenter: parent.verticalCenter }
                                    elide: Text.ElideRight
                                    text: modelData.t
                                    color: parent.done ? MLTheme.dim : (parent.cur ? MLTheme.bright : MLTheme.text)
                                    font.family: MLTheme.sans; font.pixelSize: MLTheme.fsSmall; font.weight: parent.cur ? Font.Bold : Font.Normal
                                }
                            }
                        }
                    }
                }
            }

            // more: aux channel roles, binding, trims (QGC's controls, unchanged), and every channel
            Rectangle {
                width: parent.width
                height: moreHead.height + (more.open ? moreBody.implicitHeight + 16 * root.u : 0) + 16 * root.u
                radius: 12 * root.u
                color: MLTheme.panel; border.color: MLTheme.line
                clip: true
                Item {
                    id: more
                    property bool open: false
                }
                Text {
                    id: moreHead
                    anchors { left: parent.left; top: parent.top; margins: 14 * root.u; topMargin: 10 * root.u }
                    height: 26 * root.u; verticalAlignment: Text.AlignVCenter
                    text: (more.open ? "▾ " : "▸ ") + qsTr("더 보기 — 보조 채널 · 바인드 · 트림 복사 · 모든 채널 값")
                    color: MLTheme.text; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsSmall; font.weight: Font.DemiBold
                    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: more.open = !more.open }
                }
                Row {
                    id: moreBody
                    visible: more.open
                    anchors { left: parent.left; right: parent.right; top: moreHead.bottom; margins: 14 * root.u; topMargin: 8 * root.u }
                    spacing: 20 * root.u
                    Loader {
                        width: (parent.width - parent.spacing) / 2
                        sourceComponent: root.additionalSetupComponent
                    }
                    RemoteControlChannelMonitor {
                        id: channelMonitor
                        width: (parent.width - parent.spacing) / 2
                        twoColumn: false
                        channelCount: root.controller.channelCount
                        channelValueMin: root.controller.channelValueMin
                        channelValueMax: root.controller.channelValueMax
                        Connections {
                            target: root.controller
                            function onRawChannelValueChanged(channel, channelValue) { channelMonitor.rawChannelValueChanged(channel, channelValue) }
                        }
                    }
                }
            }
        }
    }
}
