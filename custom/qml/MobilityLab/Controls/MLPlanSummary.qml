import QtQuick

import QGroundControl

// v1.3.27 mission plan — summary under the map (simple editor): distance, time, highest waypoint, number of
// waypoints, and plan checks computed here from QGC's own mission (no estimate is shown that the plan does
// not give: no battery percentage). Checks: highest altitude against the 150 m line, waypoints QGC marks as
// hitting terrain (only known when terrain data was received), unsaved changes.
Rectangle {
    id: root
    property var planMasterController
    readonly property real u: MLTheme.u
    readonly property var mc: planMasterController ? planMasterController.missionController : null
    readonly property var items: mc ? mc.visualItems : null

    radius: MLTheme.panelRadius
    color: MLTheme.glassStrong
    border.color: MLTheme.glassEdge
    // v1.3.45 compact: a small card (laptop layout) instead of a bar across the bottom
    property bool compact: false
    implicitHeight: compact ? 54 * u : 76 * u
    implicitWidth: kvs.x + kvs.width + 24 * u + (compact ? checksCol.implicitWidth + 36 * u : 0)

    property int _rev: 0
    Connections { target: root.mc; function onVisualItemsReset() { root._rev++ } function onMissionTotalDistanceChanged() { root._rev++ } }
    Timer { interval: 1000; repeat: true; running: root.visible; onTriggered: root._rev++ }
    readonly property var stats: {
        _rev
        var mx = NaN, wps = 0, hit = 0
        if (items) for (var i = 1; i < items.count; i++) {
            var it = items.get(i)
            if (!it) continue
            if (it.isSimpleItem && it.specifiesAltitude && it.altitude && !it.isLandCommand) mx = isNaN(mx) ? it.altitude.rawValue : Math.max(mx, it.altitude.rawValue)
            if (it.isSimpleItem && it.command === 16) wps++
            if (it.terrainCollision) hit++
        }
        return { maxAlt: mx, wps: wps, hit: hit }
    }
    function fmtTime(s) {
        if (!(s > 0)) return "—"
        var m = Math.floor(s / 60), r = Math.round(s % 60)
        return m + ":" + (r < 10 ? "0" : "") + r
    }

    component Kv: Column {
        property string k
        property string v
        property string unit
        property real fs: MLTheme.fsBig
        spacing: 2 * u
        Text { text: parent.k; color: MLTheme.dim; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsLabel; font.letterSpacing: 0.5 * u }
        Row {
            spacing: 3 * u
            Text { id: vv; text: parent.parent.v; color: MLTheme.bright; font.family: MLTheme.depth ? MLTheme.numeric : MLTheme.mono; font.weight: MLTheme.depth ? Font.Light : Font.Normal; font.pixelSize: parent.parent.fs }
            Text { anchors.baseline: vv.baseline; text: parent.parent.unit; color: MLTheme.dim; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsLabel }
        }
    }
    component Check: Row {
        property int level: 0       // 0 ok · 1 caution
        property string text
        spacing: 7 * u
        Rectangle { anchors.verticalCenter: parent.verticalCenter; width: 7 * u; height: width; radius: width / 2; color: parent.level ? MLTheme.caution : MLTheme.active }
        Text { text: parent.text; color: parent.level ? MLTheme.caution : MLTheme.label; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsLabel }
    }

    Row {
        id: kvs
        x: 22 * u; anchors.verticalCenter: parent.verticalCenter
        spacing: root.compact ? 18 * u : 26 * u
        Kv { fs: root.compact ? MLTheme.fsValue : MLTheme.fsBig; k: qsTr("거리"); v: root.mc && root.mc.missionTotalDistance > 0 ? (root.mc.missionTotalDistance >= 1000 ? (root.mc.missionTotalDistance / 1000).toFixed(2) : Math.round(root.mc.missionTotalDistance) + "") : "—"; unit: root.mc && root.mc.missionTotalDistance >= 1000 ? "km" : "m" }
        Kv { fs: root.compact ? MLTheme.fsValue : MLTheme.fsBig; k: qsTr("예상 시간"); v: root.fmtTime(root.mc ? root.mc.missionTime : 0); unit: qsTr("분") }
        Kv { fs: root.compact ? MLTheme.fsValue : MLTheme.fsBig; k: qsTr("최고 고도"); v: isNaN(root.stats.maxAlt) ? "—" : Math.round(root.stats.maxAlt) + ""; unit: "m" }
        Kv { fs: root.compact ? MLTheme.fsValue : MLTheme.fsBig; k: qsTr("경유점"); v: root.stats.wps + ""; unit: qsTr("개") }
    }
    Rectangle { id: sep; anchors.left: kvs.right; anchors.leftMargin: 24 * u; anchors.verticalCenter: parent.verticalCenter; width: 1; height: parent.height - 24 * u; color: "#14FFFFFF" }
    Column {
        id: checksCol
        anchors.left: sep.right; anchors.leftMargin: 20 * u; anchors.right: parent.right; anchors.rightMargin: 16 * u
        anchors.verticalCenter: parent.verticalCenter
        spacing: 4 * u
        Check {
            level: !isNaN(root.stats.maxAlt) && root.stats.maxAlt > 150 ? 1 : 0
            text: isNaN(root.stats.maxAlt) ? qsTr("고도: 경유점 없음") : (level ? qsTr("150 m를 넘는 경유점 있음 — 별도 승인 필요") : qsTr("모든 경유점 150 m 이하"))
        }
        Check { visible: root.stats.hit > 0; level: 1; text: qsTr("지형 충돌 경고 %1곳 (지형 데이터 기준)").arg(root.stats.hit) }
        Check { visible: !!root.planMasterController && root.planMasterController.dirtyForUpload; level: 1; text: qsTr("기체로 업로드하지 않은 변경 있음") }
    }
    MLPanelChrome { radius: parent.radius }
}
