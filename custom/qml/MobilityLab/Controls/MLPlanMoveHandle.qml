import QtQuick
import QtPositioning

import QGroundControl

// v1.3.37 미션 계획 창 [전체 이동]: a handle at the centre of the drawn route; dragging it moves the whole route
// (all waypoints together, heights unchanged). Takeoff, land, return and points at the planned home stay put —
// the vehicle still takes off and lands where it is. Pattern items (survey etc.) are not moved (told in the label).
// Nothing is sent to a vehicle; the plan is marked changed and uploaded as usual.
Item {
    id: root

    property var missionController
    property var map
    property bool active: false

    readonly property real u: MLTheme.u
    readonly property bool have: typeof mlMissionTpl !== "undefined" && mlMissionTpl !== null
    property var info: ({ count: 0, skipped: 0 })
    property var coord: QtPositioning.coordinate()
    property var _last: QtPositioning.coordinate()
    property var _start: QtPositioning.coordinate()
    property real moved: 0
    readonly property bool dragging: ma.pressed

    function refresh() {
        if (!have || !missionController || dragging) return
        info = mlMissionTpl.planMovable(missionController)
        var c = info.count > 0 ? QtPositioning.coordinate(info.lat, info.lon) : QtPositioning.coordinate()
        if (!c.isValid || !coord.isValid || coord.distanceTo(c) > 0.5) moved = 0     // moved by something else (undo, editing)
        coord = c
    }
    onActiveChanged: { moved = 0; refresh() }
    Timer { interval: 400; repeat: true; running: root.active && !root.dragging; onTriggered: root.refresh() }

    readonly property point _p: {
        if (!map || !coord.isValid) return Qt.point(-1000, -1000)
        map.zoomLevel; map.center; map.width; map.height; map.bearing     // re-place when the map moves
        return map.fromCoordinate(coord, false)
    }
    readonly property bool shown: active && info.count > 0 && _p.x > -500

    anchors.fill: parent

    Rectangle {
        id: knob
        visible: root.shown
        width: 46 * root.u; height: width; radius: width / 2
        x: root._p.x - width / 2; y: root._p.y - height / 2
        color: MLTheme.alpha(MLTheme.accent, root.dragging ? 0.95 : 0.8)
        border.color: "white"; border.width: 2 * root.u
        MLText { anchors.centerIn: parent; text: "✥"; color: "white"; font.pixelSize: 24 * root.u; font.weight: Font.Bold }

        MouseArea {
            id: ma
            anchors.fill: parent
            preventStealing: true
            hoverEnabled: true
            cursorShape: pressed ? Qt.ClosedHandCursor : Qt.OpenHandCursor
            function at(mouse) {
                var pt = mapToItem(root.map, mouse.x, mouse.y)
                return root.map.toCoordinate(Qt.point(pt.x, pt.y), false)
            }
            onPressed: (mouse) => { if (typeof mlPlanEdit !== "undefined") { mlPlanEdit.checkpoint(); mlPlanEdit.setHold(true) } root._last = root.coord; root._start = root.coord; root.moved = 0 }
            onPositionChanged: (mouse) => {
                if (!pressed || !root._last.isValid) return
                var c = at(mouse)
                if (!c.isValid) return
                var d = root._last.distanceTo(c)
                if (d < 0.05) return
                mlMissionTpl.planTranslate(root.missionController, d, root._last.azimuthTo(c))
                root._last = c
                root.coord = c
                root.moved = root._start.distanceTo(c)
            }
            onCanceled: if (typeof mlPlanEdit !== "undefined") mlPlanEdit.setHold(false)
            onReleased: { var m = root.moved; root.refresh(); root.moved = m; if (typeof mlPlanEdit !== "undefined") mlPlanEdit.setHold(false) }     // one undo step (Ctrl+Z)
        }
    }

    Rectangle {
        visible: root.shown
        x: knob.x + knob.width / 2 - width / 2; y: knob.y + knob.height + 6 * root.u
        width: lab.implicitWidth + 16 * root.u; height: lab.implicitHeight + 8 * root.u; radius: 6 * root.u
        color: MLTheme.alpha("#000000", 0.7)
        MLText {
            id: lab; anchors.centerIn: parent; color: "white"; font.pixelSize: MLTheme.fsSmall; horizontalAlignment: Text.AlignHCenter
            text: (root.dragging || root.moved > 0 ? qsTr("이동 %1 m").arg(root.moved.toFixed(1)) : qsTr("끌어서 전체 이동"))
                  + qsTr(" · 지점 %1개").arg(root.info.count)
                  + (root.info.skipped > 0 ? "\n" + qsTr("패턴 %1개는 따로 옮기세요").arg(root.info.skipped) : "")
        }
    }
}
