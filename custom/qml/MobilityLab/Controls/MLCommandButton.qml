import QtQuick
import QtQuick.Controls

import QGroundControl
import QGroundControl.Controls

// Command button. tone: "normal" | "go" | "caution" | "active" (cyan) | "danger"
//
// Safety: with `twoStep` (default) the first press only arms the button — it
// fills with its colour, reads "한 번 더 누르면 실행" and a 3 s bar runs out —
// and the command is sent on the second press. Letting the bar run out
// cancels. (Deliberately not an OS double-click, which can happen by accident
// and gives no moment to read what is about to be sent.)
Rectangle {
    id: root

    property string text
    property string subText
    property string iconSource
    property string tone:           "normal"
    property string disabledReason
    property bool   available:      true
    property bool   twoStep:        true
    property int    confirmMs:      3000
    property bool   compact:        false
    property bool   selected:       false   // toggle buttons (e.g. 목표 조정 open)

    readonly property bool pending: _pending
    signal clicked()

    property bool _pending: false

    readonly property color _toneColor: tone === "go" ? MLTheme.active
                                       : tone === "caution" ? MLTheme.caution
                                       : tone === "active" ? MLTheme.accent
                                       : tone === "danger" ? MLTheme.warning
                                       : MLTheme.text
    readonly property bool _plain: tone === "normal"
    readonly property bool _hover: mouse.containsMouse && available

    function cancel() { _pending = false; countdown.stop() }
    onAvailableChanged: if (!available) cancel()
    onVisibleChanged:   if (!visible) cancel()

    // v1.3.3: both widths from the fonts (TextMetrics), so a bar can plan its layout before choosing
    // the form (MLCommandBar); they include the "press again" line, so an armed button keeps its width
    TextMetrics { id: tmText;    font.family: MLTheme.sans; font.pixelSize: MLTheme.fsValue; font.weight: Font.DemiBold; text: root.text }
    TextMetrics { id: tmTextC;   font.family: MLTheme.sans; font.pixelSize: MLTheme.fsBody;  font.weight: Font.DemiBold; text: root.text }
    TextMetrics { id: tmSub;     font.family: MLTheme.mono; font.pixelSize: MLTheme.fsLabel - 1; text: root.subText }
    TextMetrics { id: tmPending; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsLabel - 1; text: root.twoStep ? qsTr("한 번 더 누르면 실행") : "" }
    readonly property real fullWidth:    Math.ceil(Math.max(132 * MLTheme.u, Math.max(tmText.advanceWidth, tmSub.advanceWidth, tmPending.advanceWidth) + 28 * MLTheme.u))
    readonly property real compactWidth: Math.ceil(Math.max(88 * MLTheme.u, Math.max(tmTextC.advanceWidth, tmPending.advanceWidth) + 20 * MLTheme.u))
    implicitWidth:  Math.max((compact ? 88 : 132) * MLTheme.u, content.implicitWidth + (compact ? 20 : 28) * MLTheme.u)
    implicitHeight: (compact ? 38 : 52) * MLTheme.u

    radius:         MLTheme.depth ? 10 * MLTheme.u : MLTheme.radius
    color: {
        if (!available) return String(MLTheme.tile)
        if (_pending)   return Qt.rgba(_toneColor.r, _toneColor.g, _toneColor.b, 0.22)
        if (selected)   return Qt.rgba(_toneColor.r, _toneColor.g, _toneColor.b, 0.12)
        if (MLTheme.depth) return mouse.pressed ? String(MLTheme.keyPress) : (_hover ? String(MLTheme.keyHover) : String(MLTheme.keyFace))   // satin key
        if (mouse.pressed) return String(MLTheme.pressed)
        if (_hover)     return String(MLTheme.hover)
        return _plain ? String(MLTheme.hover) : Qt.rgba(_toneColor.r, _toneColor.g, _toneColor.b, 0.06)
    }
    border.width:   _pending ? 2 : 1
    border.color:   !available ? MLTheme.line
                  : (_pending ? _toneColor
                  : (MLTheme.depth ? (selected ? Qt.rgba(_toneColor.r, _toneColor.g, _toneColor.b, 0.6) : MLTheme.keyEdge)
                  : (_plain ? MLTheme.lineStrong : Qt.rgba(_toneColor.r, _toneColor.g, _toneColor.b, _hover || selected ? 0.9 : 0.45))))
    opacity:        available ? 1 : 0.45
    clip:           true

    Rectangle {
        visible:            !MLTheme.depth
        anchors.fill:       parent
        anchors.margins:    1
        radius:             root.radius
        gradient: Gradient {
            GradientStop { position: 0.0; color: root._hover && root.available ? "#18FFFFFF" : "#0CFFFFFF" }
            GradientStop { position: 0.55; color: "#00FFFFFF" }
        }
    }
    // v1.3.26 premium: satin-finished key — soft light from above, a hairline top highlight and a darker
    // foot; pressed = the light goes and the label sinks 1 px. Toned keys (go / caution / danger) keep a
    // short indicator line in their colour at the top edge instead of a coloured face.
    Item {
        visible: MLTheme.depth
        anchors.fill: parent
        Rectangle {
            anchors.fill: parent; anchors.margins: 1; radius: root.radius - 1
            gradient: Gradient {
                GradientStop { position: 0.0;  color: mouse.pressed ? "#06FFFFFF" : "#1CFFFFFF" }
                GradientStop { position: 0.5;  color: "#05FFFFFF" }
                GradientStop { position: 1.0;  color: mouse.pressed ? "#10000000" : MLTheme.keyShade }
            }
        }
        Rectangle {
            x: root.radius; width: parent.width - 2 * root.radius; y: 1; height: 1
            gradient: Gradient {
                orientation: Gradient.Horizontal
                GradientStop { position: 0.0; color: "#00FFFFFF" }
                GradientStop { position: 0.5; color: mouse.pressed ? "#10FFFFFF" : "#30FFFFFF" }
                GradientStop { position: 1.0; color: "#00FFFFFF" }
            }
        }
        Rectangle {
            visible: !root._plain && root.available && !root._pending && !root.selected
            anchors.horizontalCenter: parent.horizontalCenter
            anchors.top: parent.top; anchors.topMargin: (root.compact ? 3 : 5) * MLTheme.u
            width: Math.min(24 * MLTheme.u, parent.width * 0.22); height: 2 * MLTheme.u; radius: 1
            color: root._toneColor
        }
    }
    Rectangle {
        visible:            root.selected || root._pending
        anchors.bottom:     parent.bottom
        anchors.horizontalCenter: parent.horizontalCenter
        width:              parent.width * 0.5
        height:             2 * MLTheme.u
        radius:             1
        color:              root._toneColor
        opacity:            root._pending ? 0 : 0.9
    }

    Column {
        id:                 content
        anchors.centerIn:   parent
        anchors.verticalCenterOffset: MLTheme.depth && mouse.pressed ? 1 : 0
        spacing:            1
        MLText {
            anchors.horizontalCenter: parent.horizontalCenter
            text:               root.text
            color:              !root.available ? MLTheme.dim : ((root._plain || (MLTheme.depth && !root.selected && !root._pending && root.tone !== "danger" && root.tone !== "caution")) ? MLTheme.text : root._toneColor)
            font.pixelSize:     root.compact ? MLTheme.fsBody : MLTheme.fsValue
            font.weight:        MLTheme.depth ? Font.Medium : Font.DemiBold
        }
        Text {
            anchors.horizontalCenter: parent.horizontalCenter
            visible:            root._pending || (root.subText !== "" && !root.compact)
            text:               root._pending ? qsTr("한 번 더 누르면 실행") : root.subText
            color:              root._pending ? MLTheme.bright : (MLTheme.depth ? MLTheme.faint : MLTheme.dim)
            font.family:        root._pending ? MLTheme.sans : MLTheme.mono
            font.letterSpacing: MLTheme.depth && !root._pending ? 1.5 * MLTheme.u : 0
            font.pixelSize:     MLTheme.fsLabel - 1
        }
    }

    // countdown while waiting for the second press
    Rectangle {
        id:             countdownBar
        visible:        root._pending
        anchors.left:   parent.left
        anchors.bottom: parent.bottom
        height:         2 * MLTheme.u
        color:          root._toneColor
        width:          0
    }
    NumberAnimation { id: countdownAnim; target: countdownBar; property: "width"; from: root.width; to: 0; duration: root.confirmMs }
    Timer { id: countdown; interval: root.confirmMs; onTriggered: root._pending = false }

    MouseArea {
        id:             mouse
        anchors.fill:   parent
        hoverEnabled:   true
        cursorShape:    root.available ? Qt.PointingHandCursor : Qt.ArrowCursor
        onClicked: {
            if (!root.available) return
            if (!root.twoStep) { root.clicked(); return }
            if (root._pending) { root.cancel(); MLState.command(root.text); root.clicked() }
            else { root._pending = true; countdown.restart(); countdownAnim.restart() }
        }
    }

    ToolTip.visible:    mouse.containsMouse && !root.available && root.disabledReason !== ""
    ToolTip.text:       root.disabledReason
    ToolTip.delay:      400
}
