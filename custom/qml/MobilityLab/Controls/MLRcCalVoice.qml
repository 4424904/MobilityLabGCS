import QtQuick

// v1.3.44 transmitter (RC) calibration, spoken step by step (topic "기체 설정 안내").
// QGC's calibration controller writes each step's instruction into its status label and moves on only when the
// stick positions the flight controller reports reach the asked position — so speaking when the label changes
// says what the vehicle is waiting for now, never a guess. "좋습니다." first when a stick step was just done.
Item {
    id: root
    property Item label: null
    property bool calibrating: false
    property string lastId: ""
    // v1.3.46 the step the controller is on now (for the screen)
    readonly property string current: calibrating && label ? idOf(label.text) : ""
    visible: false

    function tr(e) { return qsTranslate("RemoteControlCalibrationController", e) }
    readonly property var table: [
        ["Move the Throttle stick all the way up and hold it there...", "rc_cal_thr_up"],
        ["Move the Throttle stick all the way down and leave it there...", "rc_cal_thr_down"],
        ["Move the Yaw stick all the way to the left and hold it there...", "rc_cal_yaw_left"],
        ["Move the Yaw stick all the way to the right and hold it there...", "rc_cal_yaw_right"],
        ["Move the Roll stick all the way to the left and hold it there...", "rc_cal_roll_left"],
        ["Move the Roll stick all the way to the right and hold it there...", "rc_cal_roll_right"],
        ["Move the Pitch stick all the way down and hold it there...", "rc_cal_pitch_down"],
        ["Move the Pitch stick all the way up and hold it there...", "rc_cal_pitch_up"],
        ["Allow the Pitch stick to move back to center...", "rc_cal_pitch_center"],
        ["Move all the transmitter switches and/or dials back and forth to their extreme positions.", "rc_cal_switches"],
        ["All settings have been captured. Click Next to write the new parameters to your board.", "rc_cal_done"]
    ]
    function idOf(t) {
        t = String(t || "")
        if (t.indexOf(tr("* Lower the Throttle stick all the way down as shown in diagram\n").trim()) === 0
                || t.indexOf("Lower the Throttle") >= 0) return "rc_cal_begin_down"
        if (t.indexOf(tr("* Center all sticks as shown in diagram.\n").trim()) === 0 || t.indexOf("Center all sticks") >= 0) return "rc_cal_begin_center"
        for (var i = 0; i < table.length; i++) {
            if (t === tr(table[i][0]) || t === table[i][0]) return table[i][1]
        }
        return ""
    }
    Connections {
        target: root.label
        function onTextChanged() { Qt.callLater(root._said) }   // after the controller has also set 'calibrating'
    }
    function _said() {
        if (!label || typeof mlVoice === "undefined" || !calibrating) return   // only during a calibration the operator started
        var id = idOf(label.text)
        if (id === "" || id === lastId) return
        var stickDone = lastId !== "" && lastId.indexOf("rc_cal_begin") !== 0 && id !== "rc_cal_begin_down" && id !== "rc_cal_begin_center"
        lastId = id
        console.log("MLRCCAL " + id)
        mlVoice.guide(stickDone ? ["rc_cal_ok", id] : [id])
    }
    onCalibratingChanged: { if (!calibrating) lastId = ""; else Qt.callLater(_said) }
}
