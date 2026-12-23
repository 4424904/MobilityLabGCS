import QtQuick
import QtLocation
import QtPositioning

import QGroundControl

// v1.3.24 command target on the map: with two or more vehicles, a ring in the vehicle's own colour (gently
// pulsing) and a "명령 대상" tag mark the vehicle that the command bar and keyboard commands go to.
Item {
    id: root
    property var map
    property bool _added: false
    function _add() { if (map && !_added) { map.addMapItem(halo); _added = true } }
    onMapChanged: _add()
    Component.onCompleted: _add()

MapQuickItem {
    id: halo
    readonly property real u: MLTheme.u
    readonly property var v: QGroundControl.multiVehicleManager.activeVehicle
    readonly property bool _show: !!v && QGroundControl.multiVehicleManager.vehicles.count > 1 && v.coordinate.isValid
    readonly property color c: v ? MLTheme.vehicleColor(v.id) : "white"
    visible: false      // v1.3.27: the vehicle marker (VehicleMapItem override) shows the command target itself (double ring + ▶)
    coordinate: _show ? v.coordinate : QtPositioning.coordinate()
    anchorPoint.x: ring.width / 2
    anchorPoint.y: ring.height / 2
    z: QGroundControl.zOrderVehicles - 1
    sourceItem: Item {
        width: ring.width; height: ring.height + tag.height + 6 * halo.u
        Rectangle {
            id: ring
            width: 74 * halo.u; height: width; radius: width / 2
            color: MLTheme.alpha(halo.c, 0.12)
            border.color: halo.c; border.width: 3
            SequentialAnimation on scale {
                running: halo.visible && ring.visible; loops: Animation.Infinite
                NumberAnimation { to: 1.12; duration: 800; easing.type: Easing.InOutQuad }
                NumberAnimation { to: 1.0; duration: 800; easing.type: Easing.InOutQuad }
            }
        }
        Rectangle {
            id: tag
            anchors.horizontalCenter: ring.horizontalCenter
            y: ring.height + 6 * halo.u
            width: tagText.implicitWidth + 12 * halo.u; height: 20 * halo.u; radius: 4 * halo.u
            color: halo.c
            MLText { id: tagText; anchors.centerIn: parent; color: "white"; font.pixelSize: MLTheme.fsSmall; font.weight: Font.DemiBold
                     text: halo.v ? qsTr("▶ 명령 대상 %1").arg(MLTheme.uavName(halo.v.id)) : "" }
        }
    }
}
}
