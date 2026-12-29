import QtQuick
import QtQuick.Controls

import QGroundControl

// v1.3.41 flight-mode menu for one vehicle (replaces QGC's flight-mode indicator menu in the top bar).
// The modes are the vehicle's own list (firmware plugin). A mode is changed with two presses — the first marks
// it, the second sends it — so a slip of the mouse does not change how a vehicle flies. Only this vehicle.
Popup {
    id: root
    property var vehicle: null
    property string picked: ""
    readonly property real u: MLTheme.u
    // the modes operators use most come first; the rest under "모든 모드"
    readonly property var _common: {
        var en = ["Mission", "Hold", "Position", "Altitude", "Return", "RTL", "Land", "Takeoff", "Loiter", "Auto", "Guided", "Position Hold", "Altitude Hold"]
        var ctx = ["PX4FirmwarePlugin", "ArduCopterFirmwarePlugin", "APMFirmwarePlugin"]
        var out = en.slice()
        for (var i = 0; i < en.length; i++) for (var j = 0; j < ctx.length; j++) out.push(qsTranslate(ctx[j], en[i]))
        return out
    }
    property bool showAll: false

    function openFor(v, anchorItem) {
        vehicle = v; picked = ""; showAll = false
        if (anchorItem) {
            var p = anchorItem.mapToItem(parent, 0, anchorItem.height + 6 * u)
            x = Math.max(4 * u, Math.min(p.x, parent.width - width - 4 * u)); y = p.y
        }
        open()
    }
    function modes() { return vehicle && vehicle.flightModes ? vehicle.flightModes : [] }
    function commonModes() { var m = modes(); return m.filter(function(n) { return _common.indexOf(n) >= 0 }) }
    function otherModes() { var m = modes(); return m.filter(function(n) { return _common.indexOf(n) < 0 }) }

    width: 260 * u
    padding: 6 * u
    modal: false
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
    onClosed: picked = ""
    background: Rectangle { color: MLTheme.panelSolid; radius: 10 * root.u; border.color: MLTheme.lineStrong }

    component ModeRow: Rectangle {
        id: mr
        property string name
        readonly property bool current: root.vehicle && root.vehicle.flightMode === name
        readonly property bool armedPick: root.picked === name
        width: col.width; height: 34 * root.u; radius: 6 * root.u
        color: armedPick ? MLTheme.alpha(MLTheme.accent, 0.25) : (current ? MLTheme.hover : (mm.containsMouse ? MLTheme.tile : "transparent"))
        border.color: armedPick ? MLTheme.accent : "transparent"
        MLText { x: 12 * root.u; anchors.verticalCenter: parent.verticalCenter; text: (mr.current ? "✓ " : "") + mr.name; font.weight: mr.current ? Font.DemiBold : Font.Normal }
        MLText {
            anchors.right: parent.right; anchors.rightMargin: 10 * root.u; anchors.verticalCenter: parent.verticalCenter
            visible: mr.armedPick || mr.current
            text: mr.current ? qsTr("현재") : qsTr("한 번 더 눌러 변경")
            color: mr.current ? MLTheme.dim : MLTheme.accent; font.pixelSize: MLTheme.fsSmall
        }
        MouseArea {
            id: mm; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
            onClicked: {
                if (!root.vehicle || mr.current) return
                if (root.picked !== mr.name) { root.picked = mr.name; pickReset.restart(); return }
                console.log("MLMODE " + root.vehicle.id + " -> " + mr.name)
                root.vehicle.flightMode = mr.name
                root.close()
            }
        }
    }
    Timer { id: pickReset; interval: 4000; onTriggered: root.picked = "" }

    Column {
        id: col
        width: root.availableWidth
        spacing: 2 * root.u
        Row {
            spacing: 8 * root.u; leftPadding: 6 * root.u; bottomPadding: 4 * root.u
            Rectangle { width: 4 * root.u; height: 18 * root.u; radius: 2 * root.u; color: root.vehicle ? MLTheme.vehicleColor(root.vehicle.id) : "transparent"; anchors.verticalCenter: parent.verticalCenter }
            MLText { text: root.vehicle ? qsTr("%1 비행 모드").arg(MLTheme.uavName(root.vehicle.id)) : ""; font.weight: Font.DemiBold }
        }
        Repeater { model: root.commonModes(); ModeRow { name: modelData } }
        Rectangle {
            visible: root.otherModes().length > 0
            width: col.width; height: 28 * root.u; color: "transparent"
            MLText { x: 12 * root.u; anchors.verticalCenter: parent.verticalCenter; text: (root.showAll ? "▾ " : "▸ ") + qsTr("모든 모드 (%1)").arg(root.otherModes().length); color: MLTheme.dim; font.pixelSize: MLTheme.fsSmall }
            MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.showAll = !root.showAll }
        }
        Repeater { model: root.showAll ? root.otherModes() : []; ModeRow { name: modelData } }
        MLText {
            width: col.width; leftPadding: 8 * root.u; topPadding: 4 * root.u; wrapMode: Text.WordWrap
            text: qsTr("이 기체만 바뀝니다. 고른 뒤 한 번 더 누르면 기체에 보냅니다.")
            color: MLTheme.dim; font.pixelSize: MLTheme.fsLabel
        }
    }
}
