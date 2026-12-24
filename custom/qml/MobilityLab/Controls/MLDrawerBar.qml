import QtQuick
import QtQuick.Controls

import QGroundControl
import QGroundControl.Controls

// v1.3.29 top bar of the tool views (기체 · 기록·분석 · 설정) in place of QGC's drawer title bar:
// the same brand, navigation tabs and search as the fly view, and — so that nothing is missed while
// working here — every connected vehicle (link · battery · armed) and the most serious open alert.
// Clicking a vehicle or the alert goes back to the fly view; nothing here commands a vehicle.
Item {
    id: root
    readonly property real u: MLTheme.u
    readonly property string _src: typeof mainWindow !== "undefined" ? mainWindow.mlToolSource : ""
    readonly property string current: _src.indexOf("AnalyzeView") >= 0 ? "analyze"
                                    : (_src.indexOf("VehicleSetup") >= 0 || _src.indexOf("VehicleConfig") >= 0 ? "vehicle"
                                    : (_src.indexOf("AppSettings") >= 0 ? "settings" : ""))
    readonly property var  _vs: QGroundControl.multiVehicleManager.vehicles
    readonly property var  _ac: MLState.alertCenter
    readonly property var  _top: _ac && _ac.alerts.length ? _ac.alerts[0] : null
    readonly property bool _demo: typeof mlDemo !== "undefined" && mlDemo.active
    readonly property bool _field: typeof mlGuard !== "undefined" && mlGuard.opMode === "field"

    // room left for the tabs once the vehicles, search and clock have theirs (and 200 px for an alert)
    readonly property real _free: width - brandCell.width - vehRow.width - searchCell.width - clockCell.width - 200 * u
    readonly property string _navMode: _free >= nav.widthFor("full") ? "full" : (_free >= nav.widthFor("text") ? "text" : "icon")
    function _fv(f) { if (!f) return NaN; var v = f.rawValue; return (v === undefined || v === null) ? NaN : Number(v) }
    function _fly() { if (typeof mainWindow !== "undefined" && mainWindow.allowViewSwitch()) mainWindow.showFlyView() }

    Rectangle {
        anchors.fill: parent
        gradient: Gradient {
            GradientStop { position: 0.0; color: MLTheme.depth ? MLTheme.barTop : String(MLTheme.panelHeader) }
            GradientStop { position: 1.0; color: MLTheme.depth ? MLTheme.barBottom : String(MLTheme.panelSolid) }
        }
        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: MLTheme.depth ? MLTheme.barEdge : MLTheme.line }
    }

    Row {
        id: leftGroup
        height: parent.height
        // brand + operating mode (DEMO / SIM / FIELD)
        Item {
            id: brandCell
            width: brandRow.implicitWidth + 36 * u; height: parent.height
            Row {
                id: brandRow
                x: 20 * u; anchors.verticalCenter: parent.verticalCenter; spacing: 12 * u
                Image { anchors.verticalCenter: parent.verticalCenter; source: "/MobilityLab/logo.svg"; sourceSize.height: 22 * u; fillMode: Image.PreserveAspectFit }
                MLText { visible: root.width > 1280 * u; anchors.verticalCenter: parent.verticalCenter; text: "MOBILITY LAB"; elide: Text.ElideNone; font.pixelSize: 13 * u; font.weight: Font.DemiBold; font.letterSpacing: 2.3 * u }
                Rectangle {
                    readonly property color tone: root._demo ? MLTheme.demo : (root._field ? MLTheme.warning : MLTheme.accent)
                    visible: typeof mlGuard !== "undefined"
                    anchors.verticalCenter: parent.verticalCenter
                    width: chipT.implicitWidth + 16 * u; height: 20 * u; radius: 3 * u
                    color: Qt.rgba(tone.r, tone.g, tone.b, 0.14); border.color: tone
                    Text { id: chipT; anchors.centerIn: parent; text: root._demo ? "DEMO" : (root._field ? "FIELD" : "SIM"); color: parent.tone; font.family: MLTheme.mono; font.pixelSize: MLTheme.fsLabel; font.weight: Font.DemiBold; font.letterSpacing: 1.2 * u }
                }
            }
            Rectangle { anchors.right: parent.right; width: 1; height: parent.height; color: MLTheme.line }
        }
        Item {
            width: nav.widthFor(nav.mode); height: parent.height
            MLNavTabs { id: nav; anchors.fill: parent; current: root.current; mode: root._navMode }
            Rectangle { anchors.right: parent.right; width: 1; height: parent.height; color: MLTheme.line }
        }
    }

    Row {
        id: rightGroup
        anchors.right: parent.right
        height: parent.height
        layoutDirection: Qt.LeftToRight

        // the most serious open alert (from the alert centre) — click: back to the fly view
        Item {
            id: alertPill
            visible: !!root._top && root._top.level >= 2
            // the wanted width comes from text metrics, not from the row inside (whose text width is limited by
            // this width — measuring the row made the pill collapse to nothing)
            readonly property string msg: root._top ? (root._top.vid > 0 && root._top.title.indexOf(MLTheme.uavName(root._top.vid)) < 0 ? MLTheme.uavName(root._top.vid) + " · " : "") + root._top.title + (root._ac.alerts.length > 1 ? qsTr("  외 %1건").arg(root._ac.alerts.length - 1) : "") : ""
            TextMetrics { id: alertTm; text: alertPill.msg; font.pixelSize: MLTheme.fsSmall; font.weight: Font.Medium; font.family: MLTheme.sans }
            width: visible ? Math.max(0, Math.min(alertTm.advanceWidth + 74 * u, root.width - leftGroup.width - vehRow.width - searchCell.width - clockCell.width)) : 0
            clip: true
            height: parent.height
            readonly property color tone: !root._top ? MLTheme.caution : (root._top.level >= 3 ? MLTheme.warning : MLTheme.caution)
            Rectangle { anchors.fill: parent; anchors.margins: 8 * u; radius: 7 * u; color: MLTheme.alpha(parent.tone, 0.16); border.color: MLTheme.alpha(parent.tone, 0.6) }
            Row {
                id: alertRow
                x: 18 * u; anchors.verticalCenter: parent.verticalCenter; spacing: 8 * u
                MLText { anchors.verticalCenter: parent.verticalCenter; text: root._top ? (root._ac.levelIcons[root._top.level] || "!") : ""; color: parent.parent.tone; font.weight: Font.DemiBold; elide: Text.ElideNone }
                MLText {
                    anchors.verticalCenter: parent.verticalCenter
                    width: Math.max(0, Math.min(implicitWidth, alertRow.parent.width - 70 * u))
                    text: alertPill.msg
                    color: MLTheme.text; font.pixelSize: MLTheme.fsSmall; font.weight: Font.Medium
                }
            }
            MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: { root._fly(); MLState.alertCenterRequested() } }
            ToolTip.visible: alertHover.hovered
            ToolTip.text: qsTr("비행 화면으로 가서 경고 센터 열기")
            HoverHandler { id: alertHover }
        }

        // every connected vehicle: number · link · battery · armed — click: back to the fly view
        Row {
            id: vehRow
            height: parent.height
            Repeater {
                model: root._vs
                Item {
                    required property var object
                    readonly property bool lost: object && object.vehicleLinkManager.communicationLost
                    readonly property var  bat: object && object.batteries.count > 0 ? object.batteries.get(0) : null
                    readonly property real pct: root._fv(bat ? bat.percentRemaining : null)
                    readonly property bool active: object === QGroundControl.multiVehicleManager.activeVehicle
                    width: vCol.implicitWidth + 28 * u; height: parent.height
                    Rectangle { anchors.left: parent.left; width: 1; height: parent.height; color: MLTheme.line }
                    Rectangle { visible: parent.active; anchors.bottom: parent.bottom; width: parent.width; height: 3 * u; color: MLTheme.accent }
                    Column {
                        id: vCol
                        x: 14 * u; anchors.verticalCenter: parent.verticalCenter; spacing: 1 * u
                        Row {
                            spacing: 6 * u
                            Rectangle { anchors.verticalCenter: parent.verticalCenter; width: 8 * u; height: width; radius: width / 2; color: MLTheme.vehicleColor(object ? object.id : 0) }
                            MLText { text: (parent.parent.parent.active ? "▶ " : "") + MLTheme.uavName(object ? object.id : 0); font.pixelSize: MLTheme.fsSmall; font.weight: Font.DemiBold; elide: Text.ElideNone }
                        }
                        MLText {
                            readonly property var it: parent.parent
                            text: it.lost ? qsTr("통신 두절")
                                          : ((object && object.armed ? (object.flying ? qsTr("비행 중") : qsTr("시동")) : qsTr("대기"))
                                             + (isNaN(it.pct) ? "" : "  ·  " + it.pct.toFixed(0) + "%"))
                            color: it.lost ? MLTheme.warning : (!isNaN(it.pct) && it.pct < 15 ? MLTheme.warning : (!isNaN(it.pct) && it.pct < 30 ? MLTheme.caution : MLTheme.dim))
                            font.pixelSize: MLTheme.fsLabel; elide: Text.ElideNone
                        }
                    }
                    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root._fly() }
                }
            }
            Item {
                visible: root._vs.count === 0
                width: noV.implicitWidth + 28 * u; height: parent.height
                Rectangle { anchors.left: parent.left; width: 1; height: parent.height; color: MLTheme.line }
                MLText { id: noV; anchors.centerIn: parent; text: qsTr("연결된 기체 없음"); color: MLTheme.dim; font.pixelSize: MLTheme.fsSmall; elide: Text.ElideNone }
            }
        }
        Item {
            id: searchCell
            readonly property bool cap: typeof mlCapture !== "undefined" && mlCapture !== null
            width: searchRow.implicitWidth + 20 * u; height: parent.height
            Rectangle { anchors.left: parent.left; width: 1; height: parent.height; color: MLTheme.line }
            Row {
                id: searchRow
                anchors.centerIn: parent
                spacing: 4 * u
                // v1.3.34 capture · recording also here (setup · records · settings screens)
                MLIconButton { visible: searchCell.cap; size: 34 * u; glyph: "📷"; tip: qsTr("화면 캡처 (F12)"); onClicked: mlCapture.screenshot(mainWindow) }
                MLIconButton {
                    visible: searchCell.cap
                    size: 34 * u
                    readonly property bool on: searchCell.cap && mlCapture.recording
                    glyph: on ? "■" : "⏺"; label: on ? MLTheme.duration(mlCapture.elapsedSec) : ""
                    tone: MLTheme.warning; checked: on
                    tip: on ? qsTr("녹화 중 — 눌러서 멈추고 저장 (Ctrl+F12)") : qsTr("화면 녹화 시작 (Ctrl+F12)")
                    onClicked: on ? mlCapture.stopRecording() : mlCapture.startRecording(mainWindow)
                }
                MLIconButton { size: 34 * u; glyph: "⌕"; tip: qsTr("통합 검색 (Ctrl+K)"); checked: MLState.paletteOpen; onClicked: MLState.paletteOpen = !MLState.paletteOpen }
            }
        }
        Item {
            id: clockCell
            width: clk.implicitWidth + 36 * u; height: parent.height
            Rectangle { anchors.left: parent.left; width: 1; height: parent.height; color: MLTheme.line }
            Text {
                id: clk
                anchors.centerIn: parent
                font.family: MLTheme.mono; font.pixelSize: 19 * u; font.weight: Font.Medium; color: MLTheme.text
                Timer { interval: 1000; running: true; repeat: true; triggeredOnStart: true; onTriggered: clk.text = Qt.formatTime(new Date(), "HH:mm:ss") }
            }
        }
    }
}
