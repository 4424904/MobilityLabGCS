import QtQuick
import QtQuick.Controls

import QGroundControl

// v1.3.27 mission plan — the mission as a list (left of the Plan view, simple editor). One row per item of
// QGC's own mission (MissionController.visualItems; there is no second mission model): takeoff, waypoints
// with height and what happens there, return / land. Clicking a row makes it the current item (the map and
// the inspector follow). Adding waypoints stays on the map (right click / 웨이포인트 추가) as before.
Rectangle {
    id: root
    property var planMasterController
    readonly property real u: MLTheme.u
    readonly property var mc: planMasterController ? planMasterController.missionController : null
    readonly property var items: mc ? mc.visualItems : null
    readonly property int curSeq: mc ? mc.currentPlanViewSeqNum : -1
    signal advancedRequested()

    radius: MLTheme.panelRadius
    color: MLTheme.glassStrong
    border.color: MLTheme.glassEdge

    // label, sub line, height text for one visual item
    function describe(it, wpNo) {
        if (!it) return { t: "", s: "", h: "", warn: false }
        var h = it.isSimpleItem && it.specifiesAltitude && it.altitude ? Math.round(it.altitude.rawValue) + "" : "—"
        var warn = !!it.terrainCollision
        if (it.isTakeoffItem) return { t: qsTr("이륙"), s: qsTr("이륙 지점에서 수직 상승"), h: h, warn: warn, g: "↑" }
        if (it.isLandCommand) return { t: qsTr("착륙"), s: qsTr("이 지점에 착륙"), h: "—", warn: false, g: "↓" }
        if (it.isSimpleItem && it.command === 20) return { t: qsTr("복귀"), s: qsTr("이륙 지점으로 돌아가 착륙"), h: "—", warn: false, g: "⌂" }
        if (it.isSimpleItem && it.command === 16) {
            var hold = root.holdOf(it), sp = it.speedSection && it.speedSection.specifyFlightSpeed ? it.speedSection.flightSpeed.rawValue : NaN
            var s = hold > 0 ? qsTr("정지 %1 s").arg(Math.round(hold)) : qsTr("통과")
            if (!isNaN(sp)) s += " · " + Number(sp).toFixed(1) + " m/s"
            if (warn) s = qsTr("지형 충돌 경고") + " · " + s
            return { t: qsTr("경유점 %1").arg(wpNo), s: s, h: h, warn: warn, g: String(wpNo) }
        }
        return { t: it.commandName, s: it.isSimpleItem ? "" : qsTr("고급 편집에서 바꿀 수 있습니다"), h: h, warn: warn, g: "•" }
    }
    function holdOf(it) {
        if (!it || !it.textFieldFacts) return 0
        for (var i = 0; i < it.textFieldFacts.count; i++) {
            var f = it.textFieldFacts.get(i)
            if (f.name === "Hold") return Number(f.rawValue) || 0
        }
        return 0
    }

    Column {
        id: head
        x: 16 * u; y: 14 * u; width: root.width - 32 * u
        spacing: 2 * u
        Item {
            width: parent.width; height: 20 * u
            Text { anchors.verticalCenter: parent.verticalCenter; text: qsTr("미션 항목 · %1").arg(root.items ? Math.max(0, root.items.count - 1) : 0); color: MLTheme.dim; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsLabel; font.letterSpacing: 1 * u }
            Text {
                anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter
                text: qsTr("고급 편집 ›"); color: MLTheme.label; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsLabel
                MouseArea { anchors.fill: parent; anchors.margins: -6 * u; cursorShape: Qt.PointingHandCursor; onClicked: root.advancedRequested() }
            }
        }
    }

    ListView {
        id: list
        anchors.top: head.bottom; anchors.topMargin: 8 * u
        anchors.left: parent.left; anchors.right: parent.right; anchors.bottom: parent.bottom
        anchors.leftMargin: 8 * u; anchors.rightMargin: 8 * u; anchors.bottomMargin: 10 * u
        clip: true
        spacing: 3 * u
        model: root.items
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
        delegate: Item {
            id: row
            required property var object
            required property int index
            readonly property bool skip: index === 0      // mission settings / planned home
            readonly property int wpNo: {
                var n = 0
                for (var i = 1; i <= index && root.items; i++) { var it = root.items.get(i); if (it && it.isSimpleItem && it.command === 16 && !it.isTakeoffItem) n++ }
                return n
            }
            readonly property var d: root.describe(object, wpNo)
            readonly property bool cur: !skip && object && object.sequenceNumber === root.curSeq
            width: list.width
            height: skip ? 0 : 54 * u
            visible: !skip
            Rectangle {
                anchors.fill: parent
                radius: 10 * u
                color: row.cur ? MLTheme.alpha(MLTheme.accent, 0.12) : (rowMouse.containsMouse ? "#0AFFFFFF" : "transparent")
                border.color: row.cur ? MLTheme.alpha(MLTheme.accent, 0.35) : "transparent"
                Behavior on color { enabled: MLTheme.motion; ColorAnimation { duration: 160 } }
            }
            Rectangle {
                id: badge
                x: 10 * u; anchors.verticalCenter: parent.verticalCenter
                width: 28 * u; height: width; radius: width / 2
                color: row.cur ? MLTheme.accent : "#10FFFFFF"
                border.color: row.d.warn ? MLTheme.caution : (row.cur ? "transparent" : "#1AFFFFFF")
                Text { anchors.centerIn: parent; text: row.d.g || ""; color: row.cur ? "#0B0F14" : (row.d.warn ? MLTheme.caution : MLTheme.text); font.family: MLTheme.sans; font.pixelSize: MLTheme.fsSmall; font.weight: Font.DemiBold }
            }
            Column {
                anchors.left: badge.right; anchors.leftMargin: 12 * u; anchors.right: hTxt.left; anchors.rightMargin: 8 * u
                anchors.verticalCenter: parent.verticalCenter
                spacing: 2 * u
                Text { width: parent.width; elide: Text.ElideRight; text: row.d.t; color: MLTheme.bright; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsBody; font.weight: Font.Medium }
                Text { width: parent.width; elide: Text.ElideRight; visible: text !== ""; text: row.d.s; color: row.d.warn ? MLTheme.caution : MLTheme.dim; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsLabel }
            }
            Row {
                id: hTxt
                anchors.right: parent.right; anchors.rightMargin: 12 * u; anchors.verticalCenter: parent.verticalCenter
                spacing: 2 * u
                Text { id: hv; text: row.d.h; color: MLTheme.bright; font.family: MLTheme.depth ? MLTheme.numeric : MLTheme.mono; font.weight: MLTheme.depth ? Font.Light : Font.Normal; font.pixelSize: MLTheme.fsValue }
                Text { anchors.baseline: hv.baseline; visible: row.d.h !== "—"; text: "m"; color: MLTheme.dim; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsLabel }
            }
            MouseArea {
                id: rowMouse
                anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                onClicked: if (root.mc && row.object) root.mc.setCurrentPlanViewSeqNum(row.object.sequenceNumber, true)
            }
        }
    }
    Text {
        visible: !root.items || root.items.count <= 1
        anchors.centerIn: list
        width: list.width - 24 * u
        horizontalAlignment: Text.AlignHCenter; wrapMode: Text.WordWrap
        text: qsTr("아직 경유점이 없습니다.\n지도를 오른쪽 클릭하거나 위의 [웨이포인트 추가]로 경로를 그리세요.")
        color: MLTheme.dim; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsSmall; lineHeight: 1.3
    }
    MLPanelChrome { radius: parent.radius }
}
