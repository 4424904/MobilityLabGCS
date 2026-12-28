import QtQuick

import QGroundControl

// v1.3.16 조종기 점검 (guided transmitter check) — before flight, per vehicle:
//   1. the FC must report the RC receiver as present                     (precondition)
//   2. "○번 기체, 조종기를 끄세요"  → wait until the FC reports the RC lost   (≤ 30 s)
//   3. "끊김 확인. 조종기를 켜세요" → wait until the FC reports it back       (≤ 30 s)
//   4. "조종기 점검 완료" — result kept in MLState.rcChecks (shown in the link panel, written to the
//      flight-log ledger note) and in the event log.
// The FC's own report decides each step (SYS_STATUS RC receiver bit, PX4 and ArduPilot encodings), so a
// receiver that keeps sending its last values after the transmitter is switched off (failsafe "hold") FAILS
// step 2 — exactly what this check is for. Nothing is sent to the vehicle. Disarmed vehicles only.
Item {
    id: root
    anchors.fill: parent
    z: 8500
    readonly property real u: MLTheme.u
    property int vid: 0
    property string step: ""            // "" · "need_on" · "off" · "on" · "done" · "fail"
    property string msg: ""
    property real t0: 0
    property real tOff: 0
    property real tOn: 0
    property real stepStart: 0
    property bool _toldNoReport: false
    readonly property var veh: vid > 0 ? QGroundControl.multiVehicleManager.getVehicleById(vid) : null
    visible: step !== ""

    function rcState(v) {      // "ok" · "lost" · "unknown"
        if (!v || v.vehicleLinkManager.communicationLost) return "unknown"
        var bit = 65536, pres = (v.sensorsPresentBits & bit) !== 0, bad = (v.sensorsUnhealthyBits & bit) !== 0
        if (bad || !pres) return "lost"
        return "ok"
    }
    function say(id) { if (MLState.voiceAlerts && typeof mlVoice !== "undefined") mlVoice.event(id, vid) }
    function start(id) {
        var v = QGroundControl.multiVehicleManager.getVehicleById(id)
        if (!v) { vid = id; finish(false, qsTr("기체를 찾을 수 없습니다")); return }
        vid = id
        _toldNoReport = false
        t0 = Date.now(); stepStart = t0
        MLState.rcCheckVid = id
        if (v.armed) { finish(false, qsTr("시동이 걸린 기체는 점검하지 않습니다")); return }
        if (rcState(v) !== "ok") {
            step = "need_on"
            msg = qsTr("먼저 %1의 조종기를 켜세요. FC가 조종기를 인식하면 다음 단계로 넘어갑니다.").arg(MLTheme.uavName(id))
            return
        }
        goOff()
    }
    function goOff() {
        step = "off"; stepStart = Date.now()
        msg = qsTr("%1의 조종기 전원을 끄세요. (30초 안에)").arg(MLTheme.uavName(vid))
        say("rc_check_off")
        console.log("MLRCCHECK " + vid + " off-request")
    }
    function finish(ok, reason) {
        var r = Object.assign({}, MLState.rcChecks)
        r[vid] = { ok: ok, offSec: tOff, onSec: tOn, at: Date.now(), reason: reason || "" }
        MLState.rcChecks = r
        step = ok ? "done" : "fail"
        msg = ok ? qsTr("%1 조종기 점검 완료 — 끊김 감지 %2초 · 복구 감지 %3초").arg(MLTheme.uavName(vid)).arg(tOff.toFixed(1)).arg(tOn.toFixed(1))
                 : qsTr("%1 조종기 점검 실패 — %2").arg(MLTheme.uavName(vid)).arg(reason)
        say(ok ? "rc_check_ok" : "rc_check_fail")
        MLState.log(msg, ok ? 1 : 3, vid, "RC")
        console.log("MLRCCHECK " + vid + (ok ? " pass" : " fail") + " off=" + tOff.toFixed(1) + " on=" + tOn.toFixed(1) + (reason ? " reason=" + reason : ""))
        MLState.rcCheckVid = 0
    }
    function cancel() {
        if (step === "off" || step === "on" || step === "need_on") console.log("MLRCCHECK " + vid + " cancelled")
        MLState.rcCheckVid = 0
        step = ""
    }

    Connections {
        target: MLState
        // v1.3.24: a new request always answers — one still waiting is cancelled and the new vehicle starts
        function onRcCheckRequested(id) {
            if (root.step === "need_on" || root.step === "off" || root.step === "on") root.cancel()
            root.start(id)
        }
    }
    Timer {
        interval: 200; repeat: true; running: root.step === "need_on" || root.step === "off" || root.step === "on"
        onTriggered: {
            var v = root.veh
            if (!v) { root.finish(false, qsTr("기체 연결이 끊어졌습니다")); return }
            if (v.armed) { root.finish(false, qsTr("점검 중 시동이 걸렸습니다")); return }
            var st = root.rcState(v), el = (Date.now() - root.stepStart) / 1000
            if (v.vehicleLinkManager.communicationLost) { root.finish(false, qsTr("GCS 텔레메트리가 끊겨 판단할 수 없습니다")); return }
            if (root.step === "need_on") {
                if (st === "ok") root.goOff()
                else if (el > 8 && !root._toldNoReport && (v.sensorsUnhealthyBits & 65536) === 0) {
                    // v1.3.24: the FC has not said a word about a transmitter — say why nothing happens
                    root._toldNoReport = true
                    root.msg = qsTr("%1의 FC가 조종기 수신 상태를 보고하지 않습니다. 조종기를 켰는데도 이 문구가 남아 있으면, 이 기체는 조종기가 끊겨도 FC와 GCS가 알 수 없습니다 — 수신기 연결, 조종기 캘리브레이션, PX4 COM_RC_IN_MODE / ArduPilot RC_PROTOCOLS·FS_THR_ENABLE 설정을 확인하세요.").arg(MLTheme.uavName(root.vid))
                }
                else if (el > 60) root.finish(false, qsTr("조종기가 켜진 것이 확인되지 않습니다"))
            } else if (root.step === "off") {
                if (st === "lost") {
                    root.tOff = el; root.step = "on"; root.stepStart = Date.now()
                    root.msg = qsTr("끊김을 확인했습니다 (%1초). 이제 조종기를 다시 켜세요.").arg(el.toFixed(1))
                    root.say("rc_check_on")
                    console.log("MLRCCHECK " + root.vid + " lost-detected " + el.toFixed(1))
                } else if (el > 30) {
                    root.finish(false, qsTr("조종기를 껐는데도 FC가 끊김을 보고하지 않습니다 — 수신기 failsafe가 '값 유지(hold)'인지 확인하세요 (이 상태로는 비행 중 조종기가 끊겨도 FC·GCS가 모릅니다)"))
                }
            } else if (root.step === "on") {
                if (st === "ok") { root.tOn = el; root.finish(true, "") }
                else if (el > 30) root.finish(false, qsTr("조종기를 켰는데 FC가 조종기를 다시 인식하지 않습니다 — 바인딩·수신기 확인"))
            }
        }
    }

    // status card (top centre, below the top bar): not modal — the operator handles the transmitter
    Rectangle {
        anchors.horizontalCenter: parent.horizontalCenter
        y: 70 * root.u
        width: Math.min(parent.width - 40 * root.u, 560 * root.u)
        height: col.implicitHeight + 24 * root.u
        radius: MLTheme.panelRadius
        color: MLTheme.glassStrong
        border.color: root.step === "fail" ? MLTheme.warning : root.step === "done" ? MLTheme.ok : MLTheme.accent
        border.width: 2
        MouseArea { anchors.fill: parent; onWheel: (wheel) => wheel.accepted = true }     // v1.3.38 the mouse wheel stays here (it moved the map behind)
        Column {
            id: col
            x: 14 * root.u; y: 12 * root.u; width: parent.width - 28 * root.u
            spacing: 8 * root.u
            Row {
                spacing: 8 * root.u
                MLText { text: qsTr("조종기 점검 · %1").arg(MLTheme.uavName(root.vid)); font.pixelSize: MLTheme.fsBody; font.weight: Font.DemiBold }
                MLChip {
                    anchors.verticalCenter: parent.verticalCenter
                    text: root.step === "need_on" ? qsTr("0/2 조종기 켜기") : root.step === "off" ? qsTr("1/2 끄기") : root.step === "on" ? qsTr("2/2 켜기")
                          : root.step === "done" ? qsTr("통과") : qsTr("실패")
                    tone: root.step === "fail" ? MLTheme.warning : root.step === "done" ? MLTheme.ok : MLTheme.accent
                }
            }
            MLText { width: parent.width; wrapMode: Text.WordWrap; elide: Text.ElideNone; text: root.msg; font.pixelSize: MLTheme.fsSmall; color: MLTheme.text }
            MLText {
                visible: root.step === "off" || root.step === "on" || root.step === "need_on"
                width: parent.width; wrapMode: Text.WordWrap; elide: Text.ElideNone; font.pixelSize: MLTheme.fsLabel; color: MLTheme.dim
                text: qsTr("FC 보고: %1 · 이 점검 동안 이 기체의 조종기 경고 음성은 나오지 않습니다 (화면 경고는 표시)")
                      .arg(root.rcState(root.veh) === "ok" ? qsTr("조종기 수신 중") : root.rcState(root.veh) === "lost" ? qsTr("조종기 신호 없음") : qsTr("알 수 없음"))
            }
            Row {
                spacing: 8 * root.u
                MLIconButton { size: 28 * root.u; label: root.step === "done" || root.step === "fail" ? qsTr("닫기") : qsTr("점검 취소"); onClicked: root.cancel() }
                MLIconButton { visible: root.step === "fail"; size: 28 * root.u; label: qsTr("다시 점검"); onClicked: root.start(root.vid) }
            }
        }
    }
}
