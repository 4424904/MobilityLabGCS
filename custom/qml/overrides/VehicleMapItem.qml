import QtQuick
import QtLocation
import QtPositioning

import QGroundControl
import QGroundControl.Controls

import MobilityLab.Controls

/// MobilityLab vehicle marker (v1.3.27, design "D"): a top-down silhouette of the vehicle type (multicopter X
/// or helicopter) in the vehicle's colour, inside a thin bearing ring whose gap + small white triangle point
/// to the vehicle's heading. White inner line + dark outer line keep it readable on bright and dark ground.
///   command target   double ring, brighter       alarm (ACACT conflict / avoiding)   red ring
///   link lost        grey hollow silhouette at the last known position, dashed ring (position not asserted)
///   zoomed out       the ring is dropped below ~zoom 15: silhouette + number only
/// Replaces the base program's vehicle icon (same properties: vehicle, map, heading, size).
MapQuickItem {
    id: _root

    property var    vehicle
    property var    map
    property double heading:        vehicle ? vehicle.heading.value : Number.NaN
    property real   size:           ScreenTools.defaultFontPixelHeight * 3

    anchorPoint.x:  body.width / 2
    anchorPoint.y:  body.height / 2
    visible:        coordinate.isValid

    readonly property var   _active:    QGroundControl.multiVehicleManager.activeVehicle
    readonly property bool  _multi:     QGroundControl.multiVehicleManager.vehicles.count > 1
    readonly property bool  _sel:       !!vehicle && vehicle === _active && _multi
    readonly property bool  _lost:      !!vehicle && vehicle.vehicleLinkManager && vehicle.vehicleLinkManager.communicationLost
    readonly property bool  _heli:      { var n = MLTheme.vehicleTypeName(vehicle); return n.indexOf("헬") >= 0 || n.toLowerCase().indexOf("heli") >= 0 }
    readonly property color _col:       vehicle ? MLTheme.vehicleColor(vehicle.id) : "white"
    readonly property bool  _small:     size < ScreenTools.defaultFontPixelHeight * 2 || (map && map.zoomLevel < 15)
    readonly property real  _altRel:    vehicle && vehicle.altitudeRelative && vehicle.altitudeRelative.rawValue !== undefined ? Number(vehicle.altitudeRelative.rawValue) : NaN
    readonly property bool  _guardOn:   typeof mlGuard !== "undefined" && mlGuard.active
    // ACACT: this vehicle avoiding, or in a predicted conflict pair (level ≥ 1) — straight from the guard
    readonly property bool  _alarm: {
        if (!_guardOn || !vehicle) return false
        var ds = mlGuard.drones, ps = mlGuard.pairs, me = null
        for (var i = 0; i < ds.length; i++) if (ds[i].sysid === vehicle.id) { me = ds[i]; break }
        if (!me) return false
        if (me.own) return true
        for (var j = 0; j < ps.length; j++) if (ps[j].level >= 1 && (ps[j].a === me.id || ps[j].b === me.id)) return true
        return false
    }

    sourceItem: Item {
        id:     body
        readonly property real s: Math.max(_root.size, ScreenTools.defaultFontPixelHeight * 1.6) * (_root._small ? 0.75 : 1.0) * 1.7
        width:  s
        height: s

        Canvas {
            id: cv
            anchors.fill: parent
            renderStrategy: Canvas.Cooperative
            // v1.3.36: the icon is painted once (nose up) and turned as a whole — a heading change is a cheap
            // transform instead of a repaint at the telemetry rate (up to 50 per second per vehicle)
            property real hd: isNaN(_root.heading) ? 0 : _root.heading
            rotation: hd
            antialiasing: true
            smooth: true
            property bool sel: _root._sel
            property bool alarm: _root._alarm
            property bool lost: _root._lost
            property bool small: _root._small
            property bool heli: _root._heli
            property color col: _root._col
            onSelChanged: requestPaint(); onAlarmChanged: requestPaint()
            onLostChanged: requestPaint(); onSmallChanged: requestPaint(); onHeliChanged: requestPaint(); onColChanged: requestPaint()
            onWidthChanged: requestPaint()

            function stroke2(c, path, w) {      // dark outer + white inner + colour
                c.lineJoin = "round"; c.lineCap = "round"
                path(); c.strokeStyle = "rgba(0,0,0,0.78)"; c.lineWidth = w + 3.2; c.stroke()
                path(); c.strokeStyle = lost ? "#D0D4DA" : "#FFFFFF"; c.lineWidth = w + 1.4; c.stroke()
                path(); c.strokeStyle = lost ? "rgba(30,32,36,0.9)" : String(col); c.lineWidth = w; c.stroke()
            }
            onPaint: {
                var c = getContext("2d"), W = width, k = W / 92, cx = W / 2, cy = W / 2
                c.reset()
                var R = 31 * k, ringCol = alarm ? "#E5484D" : (lost ? "#9298A1" : String(col))
                // selection / alarm outer rings
                if (!small && (sel || alarm)) {
                    c.beginPath(); c.arc(cx, cy, R + 9 * k, 0, 2 * Math.PI)
                    c.strokeStyle = alarm ? "rgba(229,72,77,0.45)" : String(Qt.rgba(col.r, col.g, col.b, 0.38)); c.lineWidth = 1.2 * k; c.stroke()
                }
                if (alarm) { c.beginPath(); c.arc(cx, cy, R, 0, 2 * Math.PI); c.fillStyle = "rgba(229,72,77,0.13)"; c.fill() }
                c.save(); c.translate(cx, cy)      // heading: the item's rotation (see above)
                if (!small) {
                    // bearing ring with a gap at the nose
                    var gap = 0.36
                    c.beginPath(); c.arc(0, 0, R, -Math.PI / 2 + gap / 2, -Math.PI / 2 + 2 * Math.PI - gap / 2)
                    c.strokeStyle = "rgba(0,0,0,0.6)"; c.lineWidth = (sel || alarm ? 2.4 : 1.6) * k + 3; c.stroke()
                    c.beginPath(); c.arc(0, 0, R, -Math.PI / 2 + gap / 2, -Math.PI / 2 + 2 * Math.PI - gap / 2)
                    if (lost) c.setLineDash([3 * k, 3 * k])
                    c.strokeStyle = ringCol; c.lineWidth = (sel || alarm ? 2.4 : 1.5) * k; c.stroke()
                    c.setLineDash([])
                    // 30° ticks
                    c.strokeStyle = ringCol; c.globalAlpha = 0.7; c.lineWidth = 1 * k
                    for (var i = 1; i < 12; i++) {
                        var a = i * Math.PI / 6, l = (i % 3 === 0) ? 5 * k : 3 * k
                        c.beginPath(); c.moveTo(Math.sin(a) * R, -Math.cos(a) * R); c.lineTo(Math.sin(a) * (R - l), -Math.cos(a) * (R - l)); c.stroke()
                    }
                    c.globalAlpha = 1
                    // heading triangle in the gap
                    c.beginPath(); c.moveTo(0, -R - 9 * k); c.lineTo(6 * k, -R); c.lineTo(-6 * k, -R); c.closePath()
                    c.fillStyle = "#FFFFFF"; c.fill(); c.strokeStyle = "rgba(0,0,0,0.7)"; c.lineWidth = 1; c.stroke()
                }
                // silhouette (nose up), scale 0.72 of the 92-unit design
                c.scale(0.72 * k * (small ? 1.25 : 1), 0.72 * k * (small ? 1.25 : 1))
                if (!heli) {
                    stroke2(c, function () { c.beginPath(); c.moveTo(-15, -15); c.lineTo(15, 15); c.moveTo(15, -15); c.lineTo(-15, 15) }, 3)
                    var m = [[-15, -15], [15, -15], [-15, 15], [15, 15]]
                    for (var j = 0; j < 4; j++) {
                        c.beginPath(); c.arc(m[j][0], m[j][1], 8.6, 0, 2 * Math.PI); c.fillStyle = "rgba(0,0,0,0.55)"; c.fill()
                        c.beginPath(); c.arc(m[j][0], m[j][1], 7.2, 0, 2 * Math.PI)
                        c.fillStyle = lost ? "rgba(30,32,36,0.6)" : String(Qt.rgba(col.r, col.g, col.b, 0.35)); c.fill()
                        c.strokeStyle = lost ? "#D0D4DA" : "#FFFFFF"; c.lineWidth = 1.4; c.stroke()
                    }
                    c.beginPath(); c.roundedRect(-6.5, -8, 13, 16, 4, 4)
                    c.fillStyle = lost ? "rgba(30,32,36,0.9)" : String(col); c.fill(); c.strokeStyle = lost ? "#D0D4DA" : "#FFFFFF"; c.lineWidth = 1.4; c.stroke()
                    c.beginPath(); c.moveTo(0, -14); c.lineTo(4.5, -8); c.lineTo(-4.5, -8); c.closePath(); c.fillStyle = "#FFFFFF"; c.fill()
                } else {
                    c.lineCap = "round"
                    c.beginPath(); c.moveTo(-23, -6); c.lineTo(23, 6); c.moveTo(-6, 23); c.lineTo(6, -23)
                    c.strokeStyle = "rgba(0,0,0,0.75)"; c.lineWidth = 6; c.stroke(); c.strokeStyle = lost ? "#D0D4DA" : "#FFFFFF"; c.lineWidth = 2.6; c.stroke()
                    stroke2(c, function () { c.beginPath(); c.moveTo(0, 2); c.lineTo(0, 28) }, 2.6)
                    stroke2(c, function () { c.beginPath(); c.moveTo(-7, 27); c.lineTo(7, 27) }, 2.2)
                    c.beginPath(); c.moveTo(0, -15); c.bezierCurveTo(8, -15, 9, -4, 8, 4); c.bezierCurveTo(7, 10, 3, 12, 0, 12)
                    c.bezierCurveTo(-3, 12, -7, 10, -8, 4); c.bezierCurveTo(-9, -4, -8, -15, 0, -15); c.closePath()
                    c.strokeStyle = "rgba(0,0,0,0.6)"; c.lineWidth = 3.4; c.stroke()
                    c.fillStyle = lost ? "rgba(30,32,36,0.9)" : String(col); c.fill(); c.strokeStyle = lost ? "#D0D4DA" : "#FFFFFF"; c.lineWidth = 1.4; c.stroke()
                    c.beginPath(); c.moveTo(-4.5, -10); c.bezierCurveTo(-2, -13, 2, -13, 4.5, -10); c.lineTo(3.5, -6); c.lineTo(-3.5, -6); c.closePath()
                    c.fillStyle = "rgba(10,14,20,0.85)"; c.fill()
                    c.beginPath(); c.arc(0, 0, 2.4, 0, 2 * Math.PI); c.fillStyle = "#FFFFFF"; c.fill()
                }
                c.restore()
            }
        }

        // number chip (the ACACT tag carries number + altitude while the guard runs, so only the number here)
        Rectangle {
            visible: !!_root.vehicle && (_root._multi || _root._small)
            x: body.width * 0.78; y: body.height * 0.02
            width: chip.implicitWidth + 12 * MLTheme.u; height: 18 * MLTheme.u; radius: height / 2
            color: "#D80E1013"
            border.color: _root._alarm ? "#E5484D" : (_root._sel ? _root._col : "#24FFFFFF")
            border.width: _root._sel || _root._alarm ? 1.4 : 1
            Text {
                id: chip
                anchors.centerIn: parent
                text: !_root.vehicle ? "" : (_root._lost ? qsTr("%1 · 통신 두절").arg(String(_root.vehicle.id).padStart(2, "0"))
                                                         : ((_root._sel ? "▶ " : "") + String(_root.vehicle.id).padStart(2, "0")
                                                            // v1.3.33: altitude beside the number (the cards no longer repeat it); the ACACT tag carries it while the guard runs
                                                            + (_root._multi && !_root._guardOn && !isNaN(_root._altRel) ? " · " + _root._altRel.toFixed(0) + " m" : "")))
                color: _root._lost ? "#B8BDC4" : "#EDEBE7"
                font.family: MLTheme.sans; font.pixelSize: MLTheme.fsLabel; font.weight: Font.DemiBold
            }
        }
    }
}
