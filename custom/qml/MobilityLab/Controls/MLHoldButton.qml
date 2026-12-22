import QtQuick
import QtQuick.Controls

import QGroundControl
import QGroundControl.Controls

// Press-and-hold button for irreversible commands (engine kill).
// The fill runs left to right while held; releasing early cancels.
Rectangle {
    id: root

    property string text
    property string subText
    property string iconSource
    property int    holdMs:     2000
    property bool   available:  true
    property string disabledReason
    property string tooltipText

    signal activated()

    property real   _progress:  0
    property bool   _sent:      false

    implicitWidth:  220 * MLTheme.u
    implicitHeight: 52 * MLTheme.u

    radius:         MLTheme.depth ? 9 * MLTheme.u : MLTheme.radius
    // v1.3.26 premium: a glossy deep-red key (clear-coat highlight, darker foot) when usable; it sits in
    // a guarded frame (brushed plate + hazard band) drawn by the command bar
    readonly property bool _lit: MLTheme.depth && available
    color:          _lit ? (holdMouse.pressed ? "#7E1A20" : "#A6262D") : String(MLTheme.warningFill)
    border.width:   1
    border.color:   _lit ? "#5A0E12" : (available ? String(MLTheme.alpha(MLTheme.warning, 0.6)) : MLTheme.line)
    opacity:        available ? 1 : 0.4
    clip:           true

    Rectangle {     // body shading: lighter crown, darker foot
        visible: root._lit
        anchors.fill: parent; anchors.margins: 1; radius: root.radius - 1
        gradient: Gradient {
            GradientStop { position: 0.0;  color: holdMouse.pressed ? "#10FFFFFF" : "#2EFF8A92" }
            GradientStop { position: 0.55; color: "#00000000" }
            GradientStop { position: 1.0;  color: "#4D000000" }
        }
    }
    Rectangle {     // clear-coat reflection across the top
        visible: root._lit && !holdMouse.pressed
        x: 4 * MLTheme.u; y: 2 * MLTheme.u; width: parent.width - 8 * MLTheme.u; height: parent.height * 0.42
        radius: root.radius - 2
        gradient: Gradient {
            GradientStop { position: 0.0; color: "#59FFFFFF" }
            GradientStop { position: 0.35; color: "#1AFFFFFF" }
            GradientStop { position: 1.0; color: "#00FFFFFF" }
        }
    }
    // Hold progress
    Rectangle {
        anchors.left:   parent.left
        anchors.top:    parent.top
        anchors.bottom: parent.bottom
        width:          parent.width * root._progress
        color:          root._lit ? "#4DFFFFFF" : String(MLTheme.alpha(MLTheme.warning, 0.6))
    }

    Row {
        id:                 content
        anchors.centerIn:   parent
        spacing:            10 * MLTheme.u
        MLText {
            anchors.verticalCenter: parent.verticalCenter
            text:           root._sent ? qsTr("명령 전송됨") : (holdMouse.pressed && root.available ? qsTr("계속 누르세요") : root.text)
            color:          root._lit ? "white" : String(MLTheme.warning)
            style:          root._lit ? Text.Raised : Text.Normal
            styleColor:     "#66000000"
            font.pixelSize: MLTheme.fsValue
            font.weight:    Font.DemiBold
        }
        Text {
            anchors.verticalCenter: parent.verticalCenter
            text:           "HOLD " + (root.holdMs / 1000) + "s"
            color:          root._lit ? "#E6FFD9DC" : String(MLTheme.label)
            font.letterSpacing: root._lit ? 1.5 * MLTheme.u : 0
            font.family:    MLTheme.mono
            font.pixelSize: MLTheme.fsLabel
        }
    }

    NumberAnimation {
        id:         holdAnim
        target:     root
        property:   "_progress"
        from:       0
        to:         1
        duration:   root.holdMs
        onFinished: {
            if (root._progress >= 1) {
                root._sent = true
                root.activated()
                sentTimer.restart()
            }
        }
    }

    NumberAnimation {
        id:         releaseAnim
        target:     root
        property:   "_progress"
        to:         0
        duration:   180
    }

    Timer {
        id:         sentTimer
        interval:   2500
        onTriggered: {
            root._sent = false
            releaseAnim.start()
        }
    }

    MouseArea {
        id:             holdMouse
        anchors.fill:   parent
        hoverEnabled:   true
        cursorShape:    root.available ? Qt.PointingHandCursor : Qt.ArrowCursor
        onPressed: {
            if (root.available && !root._sent) {
                releaseAnim.stop()
                holdAnim.start()
            }
        }
        onReleased: {
            if (holdAnim.running) {
                holdAnim.stop()
                releaseAnim.start()
            }
        }
        onCanceled: {
            if (holdAnim.running) {
                holdAnim.stop()
                releaseAnim.start()
            }
        }
    }

    ToolTip.visible:    holdMouse.containsMouse && !holdMouse.pressed && ToolTip.text !== ""
    ToolTip.text:       root.available ? root.tooltipText + " " + qsTr("%1초간 누르면 전송됩니다.").arg(root.holdMs / 1000) : root.disabledReason
    ToolTip.delay:      400
}
