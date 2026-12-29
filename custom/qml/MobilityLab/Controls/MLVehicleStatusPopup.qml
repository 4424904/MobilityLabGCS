import QtQuick
import QtQuick.Controls

import QGroundControl

// v1.3.41 one vehicle's readiness and messages, opened from its top-bar tab (replaces QGC's main status
// drawer). What blocks take-off comes first (the vehicle's own arming checks), then sensors, then the
// flight controller's messages in plain Korean with the original underneath. Read only, except
// [연결 끊기] (only when its link is lost) and [메시지 지우기] (this list only).
Popup {
    id: root
    property var vehicle: null
    readonly property real u: MLTheme.u
    readonly property var st: MLReadiness.stateOf(vehicle)
    readonly property bool _lost: !!vehicle && vehicle.vehicleLinkManager && vehicle.vehicleLinkManager.communicationLost
    readonly property var hc: vehicle ? vehicle.healthAndArmingCheckReport : null
    readonly property bool hcOn: !!hc && hc.supported
    property int rev: 0
    property bool allSensors: false
    property bool allMsgs: false

    function openFor(v, anchorItem) {
        vehicle = v; allSensors = false; allMsgs = false
        if (anchorItem) {
            var p = anchorItem.mapToItem(parent, 0, anchorItem.height + 6 * u)
            x = Math.max(4 * u, Math.min(p.x, parent.width - width - 4 * u)); y = p.y
        } else if (parent) { x = (parent.width - width) / 2; y = parent.height + 6 * u }
        open()
        if (typeof mlFcMsgs !== "undefined" && v) mlFcMsgs.markRead(v.id)
    }
    function plain(t) { return String(t || "").replace(/<[^>]*>/g, "").trim() }
    function ko(t) { return typeof mlFcMsgs !== "undefined" ? mlFcMsgs.ko(plain(t)) : plain(t) }
    // sensors QGC reports as not healthy first
    function sensors() {
        var out = []
        if (!vehicle || !vehicle.sysStatusSensorInfo) return out
        var n = vehicle.sysStatusSensorInfo.sensorNames, s = vehicle.sysStatusSensorInfo.sensorStatus
        for (var i = 0; i < n.length; i++) out.push({ name: n[i], status: s[i] })
        return out
    }
    function bad(st) { var t = String(st); return t !== qsTranslate("SysStatusSensorInfo", "Normal") && t !== "Normal" && t !== "보통" && t !== "정상" }

    Connections {
        target: typeof mlFcMsgs !== "undefined" ? mlFcMsgs : null
        function onChanged(sysid) { if (root.vehicle && sysid === root.vehicle.id) { root.rev++; if (root.opened) mlFcMsgs.markRead(sysid) } }
    }

    width: 380 * u
    height: Math.min(implicitHeight, (Overlay.overlay ? Overlay.overlay.height : 900) - y - 20 * u)   // the window, not the bar
    padding: 0
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
    background: Rectangle { color: MLTheme.panelSolid; radius: 10 * root.u; border.color: MLTheme.lineStrong }

    contentItem: Flickable {
        implicitHeight: body.implicitHeight
        contentHeight: body.implicitHeight
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar { }
        Column {
            id: body
            width: root.width
            // header
            Item {
                width: parent.width; height: 48 * root.u
                Row {
                    x: 14 * root.u; anchors.verticalCenter: parent.verticalCenter; spacing: 8 * root.u
                    Rectangle { width: 4 * root.u; height: 22 * root.u; radius: 2 * root.u; color: root.vehicle ? MLTheme.vehicleColor(root.vehicle.id) : "transparent"; anchors.verticalCenter: parent.verticalCenter }
                    Text { text: root.vehicle ? MLTheme.uavName(root.vehicle.id) : ""; color: MLTheme.bright; font.family: MLTheme.mono; font.pixelSize: MLTheme.fsBody; font.weight: Font.DemiBold; anchors.verticalCenter: parent.verticalCenter }
                    MLChip { anchors.verticalCenter: parent.verticalCenter; text: root.st.text; tone: root.st.tone }
                }
                MLText {
                    anchors.right: parent.right; anchors.rightMargin: 14 * root.u; anchors.verticalCenter: parent.verticalCenter
                    text: root.vehicle ? MLTheme.vehicleTypeName(root.vehicle) + (root.vehicle.firmwareMajorVersion >= 0 ? " · " + root.vehicle.firmwareTypeString + " " + root.vehicle.firmwareMajorVersion + "." + root.vehicle.firmwareMinorVersion : "") : ""
                    color: MLTheme.dim; font.pixelSize: MLTheme.fsSmall
                }
                Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: MLTheme.line }
            }
            // link lost
            Column {
                visible: root._lost
                width: parent.width; padding: 14 * root.u; spacing: 6 * root.u
                MLText { width: parent.width - 28 * root.u; wrapMode: Text.WordWrap; text: qsTr("이 기체의 텔레메트리가 끊겼습니다. 지도와 값은 마지막으로 받은 것입니다. 기체는 설정된 페일세이프대로 움직입니다."); color: MLTheme.warning }
                MLCommandButton { compact: true; text: qsTr("연결 끊기"); tone: "caution"; available: true; onClicked: { root.vehicle.closeVehicle(); root.close() } }
            }
            // what blocks take-off (arming checks)
            Column {
                visible: !root._lost && root.hcOn && root.hc.problemsForCurrentMode.count > 0
                width: parent.width; padding: 14 * root.u; spacing: 4 * root.u
                MLText { text: root.st.key === "notready" ? qsTr("이륙을 막고 있는 것") : qsTr("확인할 것"); color: MLTheme.dim; font.pixelSize: MLTheme.fsSmall }
                Repeater {
                    model: root.hcOn ? root.hc.problemsForCurrentMode : null
                    Column {
                        width: root.width - 28 * root.u; spacing: 1 * root.u
                        readonly property color tone: object.severity === "error" ? MLTheme.warning : (object.severity === "warning" ? MLTheme.caution : MLTheme.text)
                        MLText { width: parent.width; wrapMode: Text.WordWrap; text: (object.severity === "error" ? "✗ " : "! ") + root.ko(object.message); color: parent.tone }
                        MLText { visible: root.ko(object.message) !== root.plain(object.message); width: parent.width; wrapMode: Text.WordWrap; text: qsTr("원문: %1").arg(root.plain(object.message)); color: MLTheme.dim; font.pixelSize: MLTheme.fsLabel }
                        MLText { visible: root.plain(object.description) !== ""; width: parent.width; wrapMode: Text.WordWrap; text: root.plain(object.description); color: MLTheme.label; font.pixelSize: MLTheme.fsLabel }
                    }
                }
            }
            Rectangle { visible: !root._lost && root.hcOn && root.hc.problemsForCurrentMode.count > 0; width: parent.width; height: 1; color: MLTheme.line }
            // sensors
            Column {
                visible: !root._lost && root.sensors().length > 0
                width: parent.width; padding: 14 * root.u; spacing: 3 * root.u
                MLText { text: qsTr("센서 · 장치"); color: MLTheme.dim; font.pixelSize: MLTheme.fsSmall }
                Repeater {
                    model: { var s = root.sensors(); var b = s.filter(function(x) { return root.bad(x.status) }), g = s.filter(function(x) { return !root.bad(x.status) })
                             return root.allSensors ? b.concat(g) : b.concat(g.slice(0, Math.max(0, 4 - b.length))) }
                    Row {
                        width: root.width - 28 * root.u
                        readonly property bool b: root.bad(modelData.status)
                        MLText { width: parent.width * 0.62; elide: Text.ElideRight; text: (parent.b ? "✗ " : "✓ ") + modelData.name; color: parent.b ? MLTheme.warning : MLTheme.ok }
                        MLText { width: parent.width * 0.38; horizontalAlignment: Text.AlignRight; text: parent.b ? modelData.status : qsTr("정상"); color: parent.b ? MLTheme.warning : MLTheme.dim; font.pixelSize: MLTheme.fsSmall }
                    }
                }
                MLText {
                    visible: !root.allSensors && root.sensors().length > 4
                    text: qsTr("+ %1개 더 보기").arg(root.sensors().length - Math.max(4, root.sensors().filter(function(x) { return root.bad(x.status) }).length)); color: MLTheme.accent; font.pixelSize: MLTheme.fsSmall
                    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.allSensors = true }
                }
            }
            Rectangle { visible: !root._lost && root.sensors().length > 0; width: parent.width; height: 1; color: MLTheme.line }
            // messages
            Column {
                width: parent.width; padding: 14 * root.u; spacing: 5 * root.u
                readonly property var msgs: { root.rev; return root.vehicle && typeof mlFcMsgs !== "undefined" ? mlFcMsgs.messages(root.vehicle.id, root.allMsgs ? 100 : 6) : [] }
                Row {
                    width: root.width - 28 * root.u
                    MLText { width: parent.width - clr.width; text: qsTr("기체 메시지"); color: MLTheme.dim; font.pixelSize: MLTheme.fsSmall }
                    MLText {
                        id: clr; visible: parent.parent.msgs.length > 0
                        text: qsTr("지우기"); color: MLTheme.accent; font.pixelSize: MLTheme.fsSmall
                        MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: mlFcMsgs.clear(root.vehicle.id) }
                    }
                }
                MLText { visible: parent.msgs.length === 0; text: qsTr("새 메시지 없음"); color: MLTheme.dim; font.pixelSize: MLTheme.fsSmall }
                Repeater {
                    model: parent.msgs
                    Rectangle {
                        width: root.width - 28 * root.u; height: mcol.implicitHeight + 10 * root.u; radius: 5 * root.u
                        color: MLTheme.tile
                        Column {
                            id: mcol; x: 8 * root.u; y: 5 * root.u; width: parent.width - 16 * root.u; spacing: 1 * root.u
                            Row {
                                width: parent.width; spacing: 6 * root.u
                                Text { text: modelData.time; color: MLTheme.dim; font.family: MLTheme.mono; font.pixelSize: MLTheme.fsLabel; anchors.verticalCenter: parent.verticalCenter }
                                MLText {
                                    width: parent.width - 70 * root.u; wrapMode: Text.WordWrap; text: modelData.text
                                    color: modelData.level === "error" ? MLTheme.warning : (modelData.level === "warning" ? MLTheme.caution : MLTheme.text)
                                }
                            }
                            MLText { visible: modelData.translated; width: parent.width; wrapMode: Text.WordWrap; text: qsTr("원문: %1").arg(modelData.orig); color: MLTheme.dim; font.pixelSize: MLTheme.fsLabel }
                        }
                    }
                }
                MLText {
                    visible: !root.allMsgs && parent.msgs.length >= 6
                    text: qsTr("이전 메시지 더 보기"); color: MLTheme.accent; font.pixelSize: MLTheme.fsSmall
                    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.allMsgs = true }
                }
            }
            Rectangle { width: parent.width; height: 1; color: MLTheme.line }
            Row {
                padding: 10 * root.u; spacing: 8 * root.u
                MLIconButton { size: 28 * root.u; label: qsTr("비행 전 통합 점검"); onClicked: { MLState.preflightOpen = true; root.close() } }
                MLIconButton { size: 28 * root.u; label: qsTr("명령 대상으로"); visible: root.vehicle && QGroundControl.multiVehicleManager.activeVehicle !== root.vehicle; onClicked: { QGroundControl.multiVehicleManager.activeVehicle = root.vehicle; root.close() } }
            }
        }
    }
}
