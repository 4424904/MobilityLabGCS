import QtQuick

// v1.3.42 one calibration orientation (no QGC images); v1.3.43 drawn as a 3D quadcopter, red block = front.
// state: 0 idle, 1 still to do, 2 being measured now, 3 done (SensorsComponentController.SideCalState)
Rectangle {
    id: root
    property string side: "down"          // down up left right front back
    property int    calState: 0
    property bool   next: false            // the side we suggest doing next
    property bool   rotating: false        // compass: turn the vehicle while this side is measured
    property string model: "heli"          // v1.3.43 picture: heli plane quad
    readonly property real u: MLTheme.u
    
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

    // v1.3.43 our 3D quadcopter illustration (tools/cal_art/render.py), turn arrow for the compass
    Image {
        id: art
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.top: parent.top
        anchors.topMargin: 14 * root.u
        anchors.bottom: lab.top
        anchors.bottomMargin: 2 * root.u
        width: parent.width - 12 * root.u
        fillMode: Image.PreserveAspectFit
        source: "/MobilityLab/cal/cal_" + root.model + "_" + root.side + (root.rotating ? "_rot" : "") + ".svg"
        sourceSize.width: width * 2
        sourceSize.height: height * 2
        smooth: true
        opacity: root.calState === 3 ? 0.55 : 1
    }
    // done: a large green check over the picture
    Rectangle {
        visible: root.calState === 3
        anchors.centerIn: art
        width: 40 * root.u; height: width; radius: width / 2
        color: MLTheme.ok
        Text { anchors.centerIn: parent; text: "✓"; color: MLTheme.onAccent; font.pixelSize: 24 * root.u; font.weight: Font.Bold }
    }
    Text {
        id: lab
        anchors.bottom: parent.bottom; anchors.bottomMargin: 7 * root.u
        anchors.horizontalCenter: parent.horizontalCenter
        width: parent.width - 8 * root.u
        horizontalAlignment: Text.AlignHCenter
        elide: Text.ElideRight
        text: root.label(root.side)
        color: root.calState === 3 ? MLTheme.ok : MLTheme.label
        font.family: MLTheme.sans; font.pixelSize: MLTheme.fsSmall
    }
}
