import QtQuick

// v1.3.42 one calibration orientation, drawn as our multicopter (no QGC images): front view for
// upright / upside down / left / right side down, side view with a red nose for nose / tail down.
// state: 0 idle, 1 still to do, 2 being measured now, 3 done (SensorsComponentController.SideCalState)
Rectangle {
    id: root
    property string side: "down"          // down up left right front back
    property int    calState: 0
    property bool   next: false            // the side we suggest doing next
    property bool   rotating: false        // compass: turn the vehicle while this side is measured
    readonly property real u: MLTheme.u
    readonly property bool sideView: side === "front" || side === "back"
    readonly property real rot: ({ down: 0, up: 180, left: -90, right: 90, front: 90, back: -90 })[side]

    function label(s) {
        return ({ down: qsTr("바로 놓기"), up: qsTr("뒤집기"), left: qsTr("왼쪽 면 아래"), right: qsTr("오른쪽 면 아래"),
                  front: qsTr("기수 아래"), back: qsTr("꼬리 아래") })[s] || s
    }
    readonly property color tone: calState === 3 ? MLTheme.ok : calState === 2 ? MLTheme.accent : next ? MLTheme.accent : MLTheme.dim

    radius: 9 * u
    color: calState === 3 ? MLTheme.alpha(MLTheme.ok, 0.10) : calState === 2 ? MLTheme.alpha(MLTheme.accent, 0.14) : MLTheme.tile
    border.width: calState === 2 || next ? 2 * u : 1 * u
    border.color: calState === 3 ? MLTheme.alpha(MLTheme.ok, 0.75) : calState === 2 ? MLTheme.accent
                : next ? MLTheme.alpha(MLTheme.accent, 0.7) : MLTheme.line

    // state mark (top right)
    Text {
        anchors.top: parent.top; anchors.right: parent.right; anchors.margins: 7 * root.u
        text: root.calState === 3 ? qsTr("✓ 완료") : root.calState === 2 ? (root.rotating ? qsTr("돌리는 중") : qsTr("측정 중"))
            : root.next ? qsTr("다음") : ""
        color: root.tone
        font.family: MLTheme.sans; font.pixelSize: MLTheme.fsLabel; font.weight: Font.DemiBold
        opacity: MLTheme.blinkOpacity(root.calState === 2, 0.55)
    }

    Item {
        id: art
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.top: parent.top
        anchors.topMargin: 18 * root.u
        anchors.bottom: lab.top
        anchors.bottomMargin: 4 * root.u
        width: parent.width - 16 * root.u
        readonly property real s: Math.min(width / 120, height / 80)    // drawing units → px

        // ground line
        Rectangle {
            anchors.horizontalCenter: parent.horizontalCenter
            anchors.bottom: parent.bottom
            width: 110 * art.s; height: Math.max(1, 1.5 * root.u)
            color: MLTheme.lineStrong
        }
        // the vehicle, rotated so the named side faces the ground
        Item {
            id: veh
            width: 100 * art.s; height: 40 * art.s
            anchors.horizontalCenter: parent.horizontalCenter
            anchors.bottom: parent.bottom
            anchors.bottomMargin: (root.rot === 0 || root.rot === 180 ? 6 : 32) * art.s
            rotation: root.rot
            readonly property color bodyC: MLTheme.label
            readonly property color armC: MLTheme.dim
            readonly property color propC: root.calState === 3 ? MLTheme.ok : MLTheme.info
            // front view: two arms with a motor and propeller each, body in the middle
            Rectangle { visible: !root.sideView; x: 6 * art.s; y: 22 * art.s; width: 88 * art.s; height: 4 * art.s; radius: 2 * art.s; color: veh.armC }
            Rectangle { visible: !root.sideView; x: 34 * art.s; y: 18 * art.s; width: 32 * art.s; height: 13 * art.s; radius: 3 * art.s; color: veh.bodyC }
            Rectangle { visible: !root.sideView; x: 0; y: 12 * art.s; width: 24 * art.s; height: 4 * art.s; radius: 2 * art.s; color: veh.propC }
            Rectangle { visible: !root.sideView; x: 76 * art.s; y: 12 * art.s; width: 24 * art.s; height: 4 * art.s; radius: 2 * art.s; color: veh.propC }
            Rectangle { visible: !root.sideView; x: 10 * art.s; y: 16 * art.s; width: 4 * art.s; height: 7 * art.s; color: veh.armC }
            Rectangle { visible: !root.sideView; x: 86 * art.s; y: 16 * art.s; width: 4 * art.s; height: 7 * art.s; color: veh.armC }
            // side view: longer body, red nose on the right, two propellers on top
            Rectangle { visible: root.sideView; x: 14 * art.s; y: 18 * art.s; width: 66 * art.s; height: 13 * art.s; radius: 3 * art.s; color: veh.bodyC }
            Rectangle { visible: root.sideView; x: 78 * art.s; y: 19 * art.s; width: 12 * art.s; height: 11 * art.s; radius: 5 * art.s; color: MLTheme.warning }
            Rectangle { visible: root.sideView; x: 10 * art.s; y: 10 * art.s; width: 30 * art.s; height: 4 * art.s; radius: 2 * art.s; color: veh.propC }
            Rectangle { visible: root.sideView; x: 54 * art.s; y: 10 * art.s; width: 30 * art.s; height: 4 * art.s; radius: 2 * art.s; color: veh.propC }
            Rectangle { visible: root.sideView; x: 23 * art.s; y: 13 * art.s; width: 4 * art.s; height: 6 * art.s; color: veh.armC }
            Rectangle { visible: root.sideView; x: 67 * art.s; y: 13 * art.s; width: 4 * art.s; height: 6 * art.s; color: veh.armC }
        }
        // compass: turn it around while this side is measured
        Text {
            visible: root.rotating && root.calState === 2
            anchors.centerIn: veh
            text: "↻"
            color: MLTheme.accent
            font.pixelSize: 34 * art.s
            RotationAnimation on rotation { running: root.rotating && root.calState === 2 && !MLTheme.lite; from: 0; to: 360; duration: 1600; loops: Animation.Infinite }
        }
    }
    Text {
        id: lab
        anchors.bottom: parent.bottom; anchors.bottomMargin: 7 * root.u
        anchors.horizontalCenter: parent.horizontalCenter
        width: parent.width - 8 * root.u
        horizontalAlignment: Text.AlignHCenter
        elide: Text.ElideRight
        text: root.label(root.side) + (root.sideView ? qsTr(" (빨강 = 앞)") : "")
        color: root.calState === 3 ? MLTheme.ok : MLTheme.label
        font.family: MLTheme.sans; font.pixelSize: MLTheme.fsSmall
    }
}
