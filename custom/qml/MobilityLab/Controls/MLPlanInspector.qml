import QtQuick
import QtQuick.Controls

import QtPositioning
import QGroundControl

// v1.3.27 mission plan — the current item (right of the Plan view, simple editor). Edits QGC's own item
// facts (altitude, the waypoint's flight speed, its hold time), inserts a waypoint before/after it, or
// removes it (two presses). Nothing here sends anything to a vehicle; QGC's Upload (with its checks) does.
// Items that are not plain waypoints/takeoff are shown read-only with a way into the full editor.
Rectangle {
    id: root
    property var planMasterController
    readonly property real u: MLTheme.u
    readonly property var mc: planMasterController ? planMasterController.missionController : null
    readonly property var it: mc ? mc.currentPlanViewItem : null
    readonly property int vi: mc && it ? mc.currentPlanViewVIIndex : -1
    readonly property bool isWp: !!it && it.isSimpleItem && it.command === 16
    readonly property bool editable: !!it && it.isSimpleItem && it.specifiesCoordinate && vi > 0 && (isWp || it.isTakeoffItem)
    signal advancedRequested()

    radius: MLTheme.panelRadius
    color: MLTheme.glassStrong
    border.color: MLTheme.glassEdge

    function holdFact() {
        if (!it || !it.textFieldFacts) return null
        for (var i = 0; i < it.textFieldFacts.count; i++) { var f = it.textFieldFacts.get(i); if (f.name === "Hold") return f }
        return null
    }
    function title() {
        if (!it || vi <= 0) return qsTr("항목을 고르세요")
        if (it.isTakeoffItem) return qsTr("이륙")
        if (it.isLandCommand) return qsTr("착륙")
        if (it.isSimpleItem && it.command === 20) return qsTr("복귀")
        if (isWp) {
            var n = 0
            for (var i = 1; i <= vi; i++) { var x = mc.visualItems.get(i); if (x && x.isSimpleItem && x.command === 16) n++ }
            return qsTr("경유점 %1").arg(n)
        }
        return it.commandName
    }
    function midTo(j) {     // coordinate halfway between the current item and visual item j (or 30 m ahead)
        var a = it.coordinate
        var b = (j > 0 && j < mc.visualItems.count && mc.visualItems.get(j).specifiesCoordinate) ? mc.visualItems.get(j).coordinate : null
        if (b && b.isValid) return QtPositioning.coordinate((a.latitude + b.latitude) / 2, (a.longitude + b.longitude) / 2)
        return a.atDistanceAndAzimuth(30, 0)
    }

    // ---- a labelled value with a slider ---------------------------------------------------------
    component ValueRow: Column {
        id: vr
        property string label
        property string unit
        property real value
        property real from: 0
        property real to: 100
        property real step: 1
        property int decimals: 0
        signal moved(real v)
        width: parent.width
        spacing: 8 * u
        Item {
            width: parent.width; height: big.height
            Text { anchors.bottom: parent.bottom; anchors.bottomMargin: 6 * u; text: vr.label; color: MLTheme.text; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsSmall }
            Row {
                anchors.right: parent.right
                spacing: 3 * u
                Text { id: big; text: Number(vr.value).toFixed(vr.decimals); color: MLTheme.bright; font.family: MLTheme.depth ? MLTheme.numeric : MLTheme.mono; font.weight: MLTheme.depth ? Font.Light : Font.Normal; font.pixelSize: MLTheme.fsBig * 1.1 }
                Text { anchors.baseline: big.baseline; text: vr.unit; color: MLTheme.dim; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsLabel }
            }
        }
        Row {
            width: parent.width
            spacing: 8 * u
            MLCommandButton { twoStep: false; compact: true; width: 34 * u; height: 30 * u; text: "−"; onClicked: vr.moved(Math.max(vr.from, vr.value - vr.step)) }
            Slider {
                id: sl
                width: parent.width - 2 * 34 * u - 16 * u; height: 30 * u
                from: vr.from; to: vr.to; stepSize: vr.step; value: vr.value; live: false
                onMoved: vr.moved(value)
                background: Rectangle {
                    x: sl.leftPadding; y: sl.topPadding + sl.availableHeight / 2 - height / 2
                    width: sl.availableWidth; height: 4 * u; radius: 2 * u; color: "#1AFFFFFF"
                    Rectangle { width: sl.visualPosition * parent.width; height: parent.height; radius: parent.radius; color: MLTheme.accent }
                }
                handle: Rectangle {
                    x: sl.leftPadding + sl.visualPosition * (sl.availableWidth - width); y: sl.topPadding + sl.availableHeight / 2 - height / 2
                    width: 18 * u; height: width; radius: width / 2
                    gradient: Gradient { GradientStop { position: 0; color: "#F2F2F2" } GradientStop { position: 1; color: "#C3C7CD" } }
                    border.color: "#66000000"
                }
            }
            MLCommandButton { twoStep: false; compact: true; width: 34 * u; height: 30 * u; text: "+"; onClicked: vr.moved(Math.min(vr.to, vr.value + vr.step)) }
        }
    }

    Flickable {
        anchors.fill: parent; anchors.margins: 16 * u
        contentHeight: body.height
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        Column {
            id: body
            width: parent.width
            spacing: 18 * u

            Item {
                width: parent.width; height: 24 * u
                Text { anchors.verticalCenter: parent.verticalCenter; text: root.title(); color: MLTheme.bright; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsTitle; font.weight: Font.Medium }
                Text {
                    anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter
                    visible: !!root.it && root.it.specifiesCoordinate && root.vi > 0
                    text: root.it && root.it.coordinate ? root.it.coordinate.latitude.toFixed(5) + ", " + root.it.coordinate.longitude.toFixed(5) : ""
                    color: MLTheme.dim; font.family: MLTheme.mono; font.pixelSize: MLTheme.fsLabel
                }
            }

            ValueRow {
                visible: root.editable && !!root.it.altitude
                label: qsTr("고도 (이륙 지점 기준)")
                unit: "m"; from: 0; to: 150; step: 1
                value: root.it && root.it.altitude ? root.it.altitude.rawValue : 0
                onMoved: (v) => root.it.altitude.rawValue = v
            }
            Text {
                visible: root.editable && !!root.it.altitude && root.it.altitude.rawValue > 150
                width: parent.width; wrapMode: Text.WordWrap
                text: qsTr("150 m를 넘습니다 — 국내에서는 별도 승인이 필요한 고도입니다")
                color: MLTheme.caution; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsLabel
            }

            // waypoint speed (QGC speed section of this item)
            Column {
                visible: root.isWp && !!root.it.speedSection
                width: parent.width; spacing: 8 * u
                Row {
                    spacing: 6 * u
                    Repeater {
                        model: [{ k: false, t: qsTr("미션 기본 속도") }, { k: true, t: qsTr("이 구간 속도 지정") }]
                        MLCommandButton {
                            twoStep: false
                            compact: true; height: 30 * u
                            text: modelData.t
                            selected: root.it && root.it.speedSection ? root.it.speedSection.specifyFlightSpeed === modelData.k : false
                            onClicked: root.it.speedSection.specifyFlightSpeed = modelData.k
                        }
                    }
                }
                ValueRow {
                    visible: root.it && root.it.speedSection ? root.it.speedSection.specifyFlightSpeed : false
                    label: qsTr("속도"); unit: "m/s"; from: 1; to: 15; step: 0.5; decimals: 1
                    value: root.it && root.it.speedSection ? root.it.speedSection.flightSpeed.rawValue : 5
                    onMoved: (v) => root.it.speedSection.flightSpeed.rawValue = v
                }
            }

            // what happens at the waypoint
            Column {
                visible: root.isWp && root.holdFact() !== null
                width: parent.width; spacing: 8 * u
                Text { text: qsTr("도착하면"); color: MLTheme.text; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsSmall }
                Row {
                    spacing: 6 * u
                    Repeater {
                        model: [0, 5, 10, 30]
                        MLCommandButton {
                            twoStep: false
                            compact: true; height: 30 * u
                            readonly property var hf: root.holdFact()
                            text: modelData === 0 ? qsTr("통과") : qsTr("정지 %1 s").arg(modelData)
                            selected: hf ? Math.round(Number(hf.rawValue)) === modelData : false
                            onClicked: if (hf) hf.rawValue = modelData
                        }
                    }
                }
            }

            Row {
                visible: root.editable && root.isWp
                width: parent.width; spacing: 8 * u
                MLCommandButton {
                    twoStep: false
                    compact: true; height: 34 * u; width: (parent.width - 16 * u) / 3
                    text: qsTr("앞에 넣기")
                    onClicked: root.mc.insertSimpleMissionItem(root.midTo(root.vi - 1), root.vi, true)
                }
                MLCommandButton {
                    twoStep: false
                    compact: true; height: 34 * u; width: (parent.width - 16 * u) / 3
                    text: qsTr("뒤에 넣기")
                    onClicked: root.mc.insertSimpleMissionItem(root.midTo(root.vi + 1), root.vi + 1, true)
                }
                MLCommandButton {
                    compact: true; height: 34 * u; width: (parent.width - 16 * u) / 3
                    tone: "danger"
                    text: qsTr("삭제")
                    onClicked: root.mc.removeVisualItem(root.vi)     // two presses (button's own confirm)
                }
            }

            Text {
                visible: !!root.it && root.vi > 0 && !root.editable
                width: parent.width; wrapMode: Text.WordWrap
                text: qsTr("이 항목은 고급 편집에서 바꿀 수 있습니다.")
                color: MLTheme.dim; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsSmall
            }
            Text {
                visible: !root.it || root.vi <= 0
                width: parent.width; wrapMode: Text.WordWrap; lineHeight: 1.3
                text: qsTr("왼쪽 목록이나 지도에서 경유점을 고르면 고도·속도·도착 동작을 여기서 바꿉니다.\n경로는 지도를 오른쪽 클릭해 추가합니다.")
                color: MLTheme.dim; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsSmall
            }
            Text {
                text: qsTr("고급 편집 (모든 명령·파라미터) ›")
                color: MLTheme.label; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsLabel
                MouseArea { anchors.fill: parent; anchors.margins: -6 * u; cursorShape: Qt.PointingHandCursor; onClicked: root.advancedRequested() }
            }
        }
    }
    MLPanelChrome { radius: parent.radius }
}
