import QtQuick
import QtLocation
import QtPositioning

import QGroundControl

// v1.3.40 예시 미션: the template's routes drawn on the fly-view map while its panel is open (they were drawn
// in a small picture inside a window that covered the map). Route in the vehicle colour, dashed look by
// a thinner line, launch point square with "UAV nn · alt m". Nothing is sent anywhere; this is a picture.
Item {
    id: root
    property var map
    readonly property var pv: MLState.missionTplOpen ? MLState.tplPreview : ({})
    readonly property bool on: !!pv && !!pv.center && !!pv.vehicles && pv.vehicles.length > 0
    readonly property var c0: on ? QtPositioning.coordinate(pv.center.lat, pv.center.lon) : QtPositioning.coordinate()
    readonly property real u: MLTheme.u

    function at(p) {
        if (!p || !c0.isValid) return QtPositioning.coordinate()
        var d = Math.sqrt(p.x * p.x + p.y * p.y)
        return d < 0.01 ? c0 : c0.atDistanceAndAzimuth(d, Math.atan2(p.x, p.y) * 180 / Math.PI)
    }

    Instantiator {
        model: 4
        delegate: QtObject {
            id: slot
            readonly property int n: index
            readonly property var v: root.on && index < root.pv.vehicles.length ? root.pv.vehicles[index] : null
            readonly property color col: v ? MLTheme.vehicleColor(v.sysid) : "white"
            property var halo: MapPolyline {
                visible: !!slot.v
                line.width: 7; line.color: String(MLTheme.alpha("#000000", 0.45))
                path: { if (!slot.v) return []; var a = []; for (var i = 0; i < slot.v.path.length; i++) a.push(root.at(slot.v.path[i])); return a }
            }
            property var route: MapPolyline {
                visible: !!slot.v
                line.width: 3.5; line.color: String(slot.col)
                path: slot.halo.path
            }
            property var home: MapQuickItem {
                visible: !!slot.v
                coordinate: slot.v ? root.at(slot.v.home) : QtPositioning.coordinate()
                anchorPoint.x: 8 * root.u; anchorPoint.y: 8 * root.u
                sourceItem: Item {
                    width: 16 * root.u; height: 16 * root.u
                    Rectangle { anchors.fill: parent; color: String(slot.col); border.color: "white"; border.width: 2 }
                    Rectangle {
                        // odd slots label to the left: two launch points a few metres apart kept covering each other
                        x: slot.n % 2 === 0 ? -width - 4 * root.u : parent.width + 4 * root.u
                        y: -2 * root.u
                        width: lbl.implicitWidth + 10 * root.u; height: lbl.implicitHeight + 4 * root.u; radius: 3 * root.u
                        color: MLTheme.alpha("#000000", 0.7)
                        MLText {
                            id: lbl; anchors.centerIn: parent; color: "white"; font.pixelSize: MLTheme.fsSmall
                            text: slot.v ? (root.pv.virtual ? qsTr("가상 %1번").arg(slot.v.sysid) : MLTheme.uavName(slot.v.sysid)) + " · " + slot.v.alt + " m" : ""
                        }
                    }
                }
            }
        }
        onObjectAdded: function(index, object) { if (root.map) { root.map.addMapItem(object.halo); root.map.addMapItem(object.route); root.map.addMapItem(object.home) } }
        onObjectRemoved: function(index, object) { if (root.map) { root.map.removeMapItem(object.halo); root.map.removeMapItem(object.route); root.map.removeMapItem(object.home) } }
    }
}
