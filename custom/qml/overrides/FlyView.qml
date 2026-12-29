// MobilityLab GCS: QGC v5.1.5 FlyView rearranged as a single-screen console.
//
//   ┌ top bar: menu · status · mode · UAV tabs · confirm · indicators · clock ─┐
//   │ 비행 계기 (FMA, PFD,  │ 지도 + QGC 지도 도구 + 목표 조정      │ 추진 · 추세 │
//   │ 핵심 수치, 링크)      │                                       │ 전원 · 경고 │
//   │ MLFlightColumn        ├ 고도 단면 (MLProfile) ────────────────┤ 미션        │
//   ├ 단계 · 명령 · 비상정지 (MLCommandBar) ─────────────────────────────────────┤
//
// The map, QGC's widget layer and the guided value slider live inside the map
// pane. Upstream behaviour (pip video, 3D view, guided actions) is unchanged.
// In full-screen video the console hides and the map pane fills the window.
import QtQuick
import QtQuick.Controls
import QtQuick.Dialogs
import QtQuick.Layouts

import QtLocation
import QtPositioning
import QtQuick.Window
import QtQml.Models

import QGroundControl
import QGroundControl.Controls
import QGroundControl.FlyView
import QGroundControl.FlightMap
import QGroundControl.Toolbar
import QGroundControl.Viewer3D

import MobilityLab.Controls

Item {
    id: _root

    readonly property bool _is3DMode:       QGCViewer3DManager.displayMode === QGCViewer3DManager.View3D
    readonly property bool _keepSceneAlive: QGroundControl.settingsManager.viewer3DSettings.keepSceneAlive.rawValue

    // These should only be used by MainRootWindow
    property var planController:    _planController
    property var guidedController:  _guidedController

    PlanMasterController {
        id:                     _planController
        flyView:                true
        Component.onCompleted:  start()
    }

    property bool   _mainWindowIsMap:       mapControl.pipState.state === mapControl.pipState.fullState
    property bool   _isFullWindowItemDark:  _mainWindowIsMap ? mapControl.isSatelliteMap : true
    property var    _activeVehicle:         QGroundControl.multiVehicleManager.activeVehicle
    property var    _missionController:     _planController.missionController
    property var    _geoFenceController:    _planController.geoFenceController
    property var    _rallyPointController:  _planController.rallyPointController
    property real   _margins:               ScreenTools.defaultFontPixelWidth / 2
    property var    _guidedController:      guidedActionsController
    property var    _guidedValueSlider:     guidedValueSlider
    property var    _widgetLayer:           widgetLayer
    property real   _toolsMargin:           ScreenTools.defaultFontPixelWidth * 0.75
    property rect   _centerViewport:        Qt.rect(0, 0, width, height)
    property real   _rightPanelWidth:       ScreenTools.defaultFontPixelWidth * 30
    property var    _mapControl:            mapControl
    property real   _widgetMargin:          ScreenTools.defaultFontPixelWidth * 0.75

    // ---- Console layout ----------------------------------------------------
    readonly property bool _consoleVisible: !QGroundControl.videoManager.fullScreen
    readonly property real _u:              MLTheme.u
    // side panel widths: saved by the operator (drag the inner edge), limited to the window
    // v1.3.33: in flight focus (STANDARD, 비행 준비 tab) the compact cards need less width — the map gets the rest
    readonly property bool _leftCompact:    MLState.flightFocusActive && _stdLeftTab === "ready"
    readonly property real _leftW:          Math.round(_leftCompact ? Math.max(280 * _u, Math.min(Math.min(MLState.leftWidth, 300) * _u, width * 0.24))
                                                                    : Math.max(300 * _u, Math.min(MLState.leftWidth * _u, width * 0.34)))
    readonly property real _rightW:         Math.round(Math.max(300 * _u, Math.min(MLState.rightWidth * _u, width * 0.34)))
    readonly property real _profileH:       height > 900 * _u ? 176 * _u : 132 * _u
    readonly property real _gap:            Math.round(ScreenTools.defaultFontPixelWidth * 0.6)

    // v1.3.3: on a narrow window only one side panel is shown (the map keeps at least 420 px): the one
    // opened last. The saved choice (MLState.leftOpen / rightOpen) is not changed, so both come back
    // as soon as the window is wide enough; the edge tab brings the hidden one forward.
    readonly property bool _wantL:      _consoleVisible && MLState.leftOpen && !MLState.leftDetached
    readonly property bool _wantR:      _consoleVisible && !MLState.rightDetached && (MLState.isStandard ? MLState.acactDetailOpen : MLState.rightOpen)
    readonly property bool _bothFit:    width >= _leftW + _rightW + 420 * _u + 4 * _m
    property string _narrowSide:        "left"
    on_WantLChanged: if (_wantL) _narrowSide = "left"
    on_WantRChanged: if (_wantR) _narrowSide = "right"
    readonly property bool _showL:      _wantL && (_bothFit || !_wantR || _narrowSide === "left")
    readonly property bool _showR:      _wantR && (_bothFit || !_wantL || _narrowSide === "right")

    property real   _fullItemZorder:    0
    property real   _pipItemZorder:     QGroundControl.zOrderWidgets

    function _calcCenterViewPort() {
        var newToolInset = Qt.rect(0, 0, width, height)
        toolstrip.adjustToolInset(newToolInset)
    }

    function dropMainStatusIndicatorTool() {
        toolbar.dropMainStatusIndicatorTool();
    }

    QGCToolInsets {
        id:                     _toolInsets
        topEdgeLeftInset:       _consoleVisible ? 0 : toolbar.height
        topEdgeCenterInset:     topEdgeLeftInset
        topEdgeRightInset:      topEdgeLeftInset
        leftEdgeBottomInset:    _pipView.leftEdgeBottomInset
        bottomEdgeLeftInset:    _pipView.bottomEdgeLeftInset
    }

    Rectangle {
        anchors.fill:   parent
        z:              -2
        color:          MLTheme.bg
    }

    // ---- floating console panels over a full-window map ---------------------
    readonly property real _m: Math.round(10 * _u)

    // soft shadows under the floating panels
    MLPanelShadow { target: flightColumn }
    MLPanelShadow { target: systemsColumn }
    Item {
        x: dock.x; y: dock.y; width: dock.width; height: dock.height
        visible: dock.visible
        MLPanelShadow { target: fleetLanes }
        MLPanelShadow { target: commandBar }
    }

    Loader {            // v1.3.27 frosted glass behind the left panel (고품질)
        active:         MLTheme.glassBlur && flightColumn.visible
        anchors.fill:   flightColumn
        z:              flightColumn.z - 0.1
        source:         "qrc:/qml/MobilityLab/Controls/MLGlassBehind.qml"
        onLoaded:       { item.source = mapControl; item.radius = MLTheme.panelRadius }
    }
    MLSideDock {
        id:                 flightColumn
        objectName:         "mlpanel_left"
        side:               "left"
        anchors.top:        toolbar.bottom
        anchors.topMargin:  _m
        anchors.bottom:     dock.top
        anchors.bottomMargin: _m
        anchors.left:       parent.left
        anchors.leftMargin: _m
        open:               _showL
        openWidth:          _leftW
        detachable:         MLState.isAdvanced
        onDetachRequested:  MLState.leftDetached = true
        tabs:               MLState.isStandard ? [{ key: "ready", label: qsTr("비행 준비") }, { key: "flight", label: qsTr("비행 계기") }]
                                               : [{ key: "flight", label: qsTr("비행 계기") }, { key: "fleet", label: qsTr("편대 · 기체") }]
        current:            MLState.isStandard ? _stdLeftTab : MLState.leftTab
        onTabSelected:      (k) => { if (MLState.isStandard) _stdLeftTab = k; else { MLState.leftTab = k; MLState.markCustom() } }
        onCloseRequested:   { MLState.leftOpen = false; MLState.markCustom() }
        onWidthDragged:     (px) => { MLState.leftWidth = px / _u; MLState.markCustom() }

        MLFlightColumn {
            property string pageKey: "flight"
            color:          "transparent"
            clip:           true
        }
        MLFleetCards {
            property string pageKey: "fleet"
        }
        MLReadyPanel {
            property string pageKey: "ready"
        }
    }
    property string _stdLeftTab: "ready"

    MLSideDock {
        id:                 systemsColumn
        objectName:         "mlpanel_right"
        side:               "right"
        anchors.top:        toolbar.bottom
        anchors.topMargin:  _m
        anchors.bottom:     dock.top
        anchors.bottomMargin: _m
        anchors.right:      parent.right
        anchors.rightMargin: _m
        open:               _showR
        openWidth:          _rightW
        detachable:         MLState.isAdvanced
        onDetachRequested:  MLState.rightDetached = true
        tabs:               [{ key: "systems", label: qsTr("기체 시스템") }, { key: "acact", label: "ACACT" }]
        current:            MLState.isStandard ? _stdRightTab : MLState.rightTab
        onTabSelected:      (k) => { if (MLState.isStandard) _stdRightTab = k; else { MLState.rightTab = k; MLState.markCustom() } }
        onCloseRequested:   { if (MLState.isStandard) MLState.acactDetailOpen = false; else { MLState.rightOpen = false; MLState.markCustom() } }
        onWidthDragged:     (px) => { MLState.rightWidth = px / _u; MLState.markCustom() }

        MLSystemsColumn {
            property string pageKey: "systems"
            color:          "transparent"
            clip:           true
        }
        MLAcactPanel {
            property string pageKey: "acact"
        }
    }

    property string _stdRightTab: "acact"

    // side panels in their own windows (dual monitor); closing the window docks the panel again
    Loader {
        active: MLState.leftDetached
        sourceComponent: Component {
            Window {
                visible:    true
                width:      460 * _u
                height:     980 * _u
                title:      "MobilityLab GCS — " + qsTr("비행 계기 · 편대")
                color:      MLTheme.bg
                onClosing:  MLState.leftDetached = false
                MLSideDock {
                    anchors.fill:   parent
                    anchors.margins: 6 * _u
                    openWidth:      parent.width - 12 * _u
                    tabs:           [{ key: "flight", label: qsTr("비행 계기") }, { key: "fleet", label: qsTr("편대 · 기체") }]
                    current:        MLState.leftTab
                    onTabSelected:  (k) => MLState.leftTab = k
                    onCloseRequested: MLState.leftDetached = false
                    MLFlightColumn { property string pageKey: "flight"; color: "transparent"; clip: true }
                    MLFleetCards { property string pageKey: "fleet" }
                }
            }
        }
    }
    Loader {
        active: MLState.rightDetached
        sourceComponent: Component {
            Window {
                visible:    true
                width:      460 * _u
                height:     980 * _u
                title:      "MobilityLab GCS — " + qsTr("기체 시스템 · ACACT")
                color:      MLTheme.bg
                onClosing:  MLState.rightDetached = false
                MLSideDock {
                    anchors.fill:   parent
                    anchors.margins: 6 * _u
                    side:           "right"
                    openWidth:      parent.width - 12 * _u
                    tabs:           [{ key: "systems", label: qsTr("기체 시스템") }, { key: "acact", label: "ACACT" }]
                    current:        MLState.rightTab
                    onTabSelected:  (k) => MLState.rightTab = k
                    onCloseRequested: MLState.rightDetached = false
                    MLSystemsColumn { property string pageKey: "systems"; color: "transparent"; clip: true }
                    MLAcactPanel { property string pageKey: "acact" }
                }
            }
        }
    }

    // re-open tabs on the screen edges when a side panel is folded away
    MLEdgeTab {
        anchors.left:           parent.left
        anchors.verticalCenter: flightColumn.verticalCenter
        visible:                _consoleVisible && !_showL && !MLState.leftDetached
        side:                   "left"
        text:                   qsTr("계기 · 편대")
        onClicked:              { if (!MLState.leftOpen) { MLState.leftOpen = true; MLState.markCustom() } _narrowSide = "left" }
    }
    MLEdgeTab {
        anchors.right:          parent.right
        anchors.verticalCenter: systemsColumn.verticalCenter
        visible:                _consoleVisible && MLState.isAdvanced && !_showR && !MLState.rightDetached
        side:                   "right"
        text:                   qsTr("시스템 · ACACT")
        onClicked:              { if (!MLState.rightOpen) { MLState.rightOpen = true; MLState.markCustom() } _narrowSide = "right" }
    }

    // bottom dock: fleet lanes (+ ACACT Guard) and the command bar
    Column {
        id:                 dock
        objectName:         "mlpanel_dock"
        anchors.left:       parent.left
        anchors.right:      parent.right
        anchors.bottom:     parent.bottom
        anchors.margins:    _m
        spacing:            _m
        visible:            _consoleVisible

        MLFleetLanes {
            id:      fleetLanes
            width:   parent.width
            height:  implicitHeight
            visible: MLState.dockOpen && MLState.isAdvanced
            // v1.3.3: never more than what leaves the map and side panels usable; the lanes scroll
            maxHeight: _root.height - toolbar.height - commandBar.height - 4 * _m - 360 * _u
        }
        MLCommandBar {
            id:             commandBar
            width:          parent.width
            height:         implicitHeight
            leftWidth:      _leftW
            rightWidth:     _rightW
            color:          MLTheme.glassStrong
            radius:         MLTheme.panelRadius
            border.color:   MLTheme.glassEdge
            Loader {        // v1.3.27 frosted glass behind the command bar (고품질): a child drawn below the bar
                active:         MLTheme.glassBlur
                anchors.fill:   parent
                z:              -1
                source:         "qrc:/qml/MobilityLab/Controls/MLGlassBehind.qml"
                onLoaded:       { item.source = mapControl; item.radius = MLTheme.panelRadius }
            }
        }
    }

    // Fleet (group) commands, opened from the top bar
    MLFleetPanel {
        id:                 fleetPanel
        anchors.top:        toolbar.bottom
        anchors.left:       flightColumn.right
        anchors.margins:    _gap * 2
        width:              Math.min(520 * _u, mapHolder.width - _gap * 4)
        height:             Math.min(implicitHeight, mapHolder.height - _gap * 4)
        z:                  QGroundControl.zOrderTopMost
        visible:            _consoleVisible && MLState.fleetOpen && QGroundControl.multiVehicleManager.vehicles.count > 1
    }

    // Non-blocking notice when another vehicle connects / disconnects
    MLToast {
        id:                         toast
        objectName:                 "mltoast"
        readonly property bool _overStrip: acactStrip.visible && x < mapHolder.x + acactStrip.x + acactStrip.width
        anchors.top:                mapHolder.top
        anchors.topMargin:          (_overStrip ? acactStrip.y + acactStrip.height : Math.max(mapTools.searchBottom, mapHolder._dropBottom)) + _gap * 2
        anchors.horizontalCenter:   mapHolder.horizontalCenter
        z:                          QGroundControl.zOrderTopMost + 1
    }
    Connections {
        target: QGroundControl.multiVehicleManager
        function onVehicleAdded(vehicle) {
            if (typeof mlTestAcact !== "undefined" && mlTestAcact) console.log("MLVEHICLE added " + vehicle.id)
            // a real aircraft appeared: the presentation screen has no flight controls, so leave it
            if (MLState.isShowcase && !(typeof mlDemo !== "undefined" && mlDemo.active && mlDemo.isDemoSysid(vehicle.id))) {
                MLState.leaveShowcase()
                toast.show(qsTr("실기체 UAV %1 연결 — 시연 화면을 닫고 관제 화면으로 돌아왔습니다").arg(("0" + vehicle.id).slice(-2)), MLTheme.caution)
            }
            if (QGroundControl.multiVehicleManager.vehicles.count > 1) {
                toast.show(qsTr("UAV %1 연결됨 · 위쪽 탭에서 선택하세요").arg(("0" + vehicle.id).slice(-2)), MLTheme.ok)
            }
        }
        function onVehicleRemoved(vehicle) {
            toast.show(qsTr("UAV %1 연결 끊김").arg(("0" + vehicle.id).slice(-2)), MLTheme.caution)
        }
    }

    // operating mode changes: logged, and a refused change is explained
    Connections {
        target: MLState
        function onModeRefused(mode, reason) {
            toast.show(reason, MLTheme.caution)
            if (typeof mlTestAcact !== "undefined" && mlTestAcact) console.log("MLMODE refused " + mode)
        }
        function onUiModeChanged() {
            MLState.log(qsTr("화면 모드 → %1").arg(MLState.uiMode.toUpperCase()), 0, 0, "GCS")
            if (typeof mlTestAcact !== "undefined" && mlTestAcact) console.log("MLMODE " + MLState.uiMode)
        }
    }

    // ML_PERF=1: frame rate, console-ready time and screen-mode switch times into the log (tools/perf_run.py)
    Item {
        id: perfProbe
        visible: false
        property int frames: 0
        property double modeT0: 0
        readonly property bool on: typeof mlPerf !== "undefined" && mlPerf
        // the window this view is in (attached property; works whatever the main window's id is)
        Connections {
            target: perfProbe.on ? perfProbe.Window.window : null
            function onFrameSwapped() {
                perfProbe.frames++
                if (perfProbe.modeT0 > 0) { console.log("MLPERF mode " + MLState.uiMode + " " + (Date.now() - perfProbe.modeT0) + " ms"); perfProbe.modeT0 = 0 }
            }
        }
        Timer {
            interval: 5000; repeat: true; running: perfProbe.on
            onTriggered: { console.log("MLPERF fps " + (perfProbe.frames / 5).toFixed(1)); perfProbe.frames = 0 }
        }
        Timer {
            interval: 10000; repeat: true; running: typeof mlPerfModes !== "undefined" && mlPerfModes
            property int n: 0
            onTriggered: { perfProbe.modeT0 = Date.now(); MLState.setUiMode(n % 2 === 0 ? "advanced" : "standard"); n++ }
        }
        Connections {
            target: MLState
            function onBootDoneChanged() {
                if (MLState.bootDone && typeof mlPerf !== "undefined" && mlPerf) console.log("MLPERF ready")
                // the previous run did not end normally (crash, power loss, killed): say so once
                if (MLState.bootDone && typeof mlSystem !== "undefined" && mlSystem.previousCrash) {
                    toast.show(qsTr("이전 실행이 정상 종료되지 않았습니다 — 비행 기록은 보존됩니다. 환경 설정에서 진단 보고서를 만들 수 있습니다"), MLTheme.caution)
                    MLState.log(qsTr("이전 실행 비정상 종료 감지"), 1, 0, "GCS")
                }
            }
        }
    }

    // keyboard shortcuts (no flight commands — see MLShortcuts)
    MLShortcuts { id: mlShortcuts; window: typeof mainWindow !== "undefined" ? mainWindow : null; Component.onCompleted: MLState.shortcuts = mlShortcuts }
    MLVoiceEvents { }
    // v1.3.1: the previous run did not end normally → record + mission restore (shown once)
    MLCrashNotice { }
    // v1.3.14: after landing — confirm and save the flight to 비행로그기록부 (.xlsx)
    MLLedgerDialog { id: ledgerDlg }
    // v1.3.16: guided transmitter check · fleet safety-parameter comparison
    MLRcCheck { }
    MLParamCompare { }
    MLConnPanel { }
    MLVoiceAssist { alertBanner: alertBanner }
    // v1.3.15: the command target went away (its link closed) — QGC moved the target to another vehicle: say so
    Connections {
        target: typeof mlLinkWatch !== "undefined" ? mlLinkWatch : null
        function onTargetLost(lostId, newId) {
            var t = newId > 0 ? qsTr("명령 대상 %1 연결 해제 — 명령 대상이 %2(으)로 바뀌었습니다. 확인 후 명령하세요").arg(MLTheme.uavName(lostId)).arg(MLTheme.uavName(newId))
                              : qsTr("명령 대상 %1 연결 해제 — 연결된 기체가 없습니다").arg(MLTheme.uavName(lostId))
            alertBanner.push(t)
            if (MLState.voiceAlerts && typeof mlVoice !== "undefined") mlVoice.alert("tgt" + lostId, 3, t, lostId)
        }
    }
    // v1.3.17: a vehicle's telemetry keeps dropping and coming back — say once why "link lost / restored" repeats
    // (the alert itself is a caution; spoken here regardless of the alert voice level, at most every 5 min per vehicle)
    Connections {
        target: typeof mlConnInfo !== "undefined" ? mlConnInfo : null
        function onUnstable(sysid, drops) {
            var t = qsTr("%1 통신 불안정 — 최근 2분 동안 %2번 끊겼다 붙었습니다").arg(MLTheme.uavName(sysid)).arg(drops)
            alertBanner.push(t)
            if (MLState.voiceAlerts && typeof mlVoice !== "undefined") mlVoice.alert("unst" + sysid, 2, qsTr("주의") + ". " + t, sysid)
        }
    }
    Connections {
        target: typeof mlRecords !== "undefined" ? mlRecords : null
        function onFlightEnded(stamp, kind, flights) {
            if (MLState.recordsOpen) return          // 비행 기록 view open: its own [기록부에 추가] is used
            // v1.3.39→40: never over the screen while a vehicle is armed, flying or out of contact (a link loss
            // also ends the record) — a small button waits instead, and the window opens once all is quiet
            if (_ledgerBusy()) { _ledgerPending = stamp; return }
            ledgerDlg.openFor(stamp)
        }
    }
    Connections {
        target: MLState
        function onLedgerTestRequested(stamp) {
            var st = stamp !== "" ? stamp : (typeof mlRecords !== "undefined" ? mlRecords.stamp : "")
            console.log("MLLEDGERTEST " + st + " busy " + _ledgerBusy())
            if (_ledgerBusy()) { _ledgerPending = st; return }
            ledgerDlg.openFor(st)
        }
    }
    property string _ledgerPending: ""
    function _ledgerBusy() {
        var vs = QGroundControl.multiVehicleManager.vehicles
        for (var i = 0; i < vs.count; i++) {
            var v = vs.get(i)
            if (v && (v.armed || v.flying || (v.vehicleLinkManager && v.vehicleLinkManager.communicationLost))) return true
        }
        return false
    }
    Timer {
        interval: 2000; repeat: true
        running: _ledgerPending !== ""
        property int quiet: 0
        onRunningChanged: quiet = 0
        onTriggered: {
            if (_ledgerBusy() || ledgerDlg.visible) { quiet = 0; return }
            if (++quiet < 3) return                  // 6 s with every vehicle down and in contact
            var st = _ledgerPending; _ledgerPending = ""
            if (!MLState.recordsOpen) ledgerDlg.openFor(st)
        }
    }

    // SITL test hook (ML_TEST_UI_MODES=1): switch the screen mode every few seconds during a flight;
    // the flight result must be unaffected (tools/ci_sitl.sh case "modes")
    Timer {
        interval: 4000; repeat: true
        running: typeof mlTestUiModes !== "undefined" && mlTestUiModes
        property int n: 0
        onTriggered: { var seq = ["advanced", "showcase", "standard"]; MLState.setUiMode(seq[n % 3]); n++ }
    }

    // ---- Event log feed: FC messages, mode / arming changes -----------------
    Instantiator {
        model: QGroundControl.multiVehicleManager.vehicles
        delegate: QtObject {
            required property var object
            readonly property var _v: object
            property var _conn: Connections {
                target: _v
                function onTextMessageReceived(sysid, componentid, severity, text, description) {
                    if (severity >= 7) return
                    MLState.log(text, severity <= 3 ? 3 : (severity === 4 ? 2 : 0), sysid, "FC")
                }
                function onFlightModeChanged(mode) { MLState.log(qsTr("비행 모드 → %1").arg(mode), 0, _v.id, "FC") }
                function onArmedChanged(armed) { MLState.log(armed ? qsTr("시동 걸림") : qsTr("시동 꺼짐"), 1, _v.id, "FC") }
            }
            Component.onCompleted: MLState.log(qsTr("UAV %1 연결 · %2").arg(("0" + _v.id).slice(-2)).arg(MLTheme.vehicleTypeName(_v)), 1, _v.id, "GCS")
        }
    }

    // ACACT (built-in guard, MLAcactRuntime) events into the same event log
    Connections {
        target: typeof mlGuard !== "undefined" ? mlGuard : null
        function onGuardEvent(seq, time, who, text) {
            var m = /^D(\d+)$/.exec(who)
            var level = /긴급|두절|끊김|오류|실패|※|emergency|lost|error|fail|danger/i.test(text) ? 3
                      : (/회피|위험|개입|HOLD|우선|avoid|interven|operator/i.test(text) ? 2 : (/완료|시작|복귀|done|start|back to/i.test(text) ? 1 : 0))
            MLState.log("ACACT · " + (m ? "" : who + " · ") + text, level, m ? Number(m[1]) : 0, "ACACT")
            if (typeof mlTestAcact !== "undefined" && mlTestAcact) console.log("MLACACT " + who + " | " + text)
        }
    }

    // screen-capture tour (ML_TOUR=1, tools/ui_tour.sh)
    Loader {
        active: typeof mlTour !== "undefined" && mlTour
        sourceComponent: Component { MLTourDriver { } }
    }
    // v1.3.3 layout test (ML_LAYOUT_TEST=1): window sizes × states, text overlap / clipping probe
    Loader {
        active: typeof mlLayoutTest !== "undefined" && mlLayoutTest
        sourceComponent: Component { MLLayoutDriver { } }
    }

    // field-style CI test (ML_TEST_FIELD=1): plan editing + view switching while SITL vehicles come and go
    Loader {
        active: typeof mlTestField !== "undefined" && mlTestField
        sourceComponent: Component { MLFieldTestDriver { } }
    }
    // v1.3.15 CI multi-vehicle test commands (only with ML_TEST_CMDFILE)
    Loader {
        active:          typeof mlTestCmdFile !== "undefined" && mlTestCmdFile !== ""
        sourceComponent: Component { MLTestCmd { } }
    }

    // SITL tests (ML_TEST_ACACT=1): operator-workflow driver, see MLAcactTestDriver.qml
    Loader {
        active: typeof mlTestAcact !== "undefined" && mlTestAcact
        sourceComponent: Component {
            MLAcactTestDriver {
                testCase: mlTestAcactCase
                planDir:  mlTestPlanDir
                n:        mlTestAcactN
                _openConsole: function() { MLState.guardConsoleOpen = true }
            }
        }
    }

    // map requests from the panels (fleet cards, map tools)
    Connections {
        target: MLState
        function onFitAllRequested() {
            var vs = QGroundControl.multiVehicleManager.vehicles
            var pts = []
            for (var i = 0; i < vs.count; i++) {
                var c = vs.get(i).coordinate
                if (c && c.isValid) pts.push(c)
            }
            if (pts.length === 0) return
            if (pts.length === 1) { mapControl.center = pts[0]; return }
            var n = -90, s = 90, e = -180, w = 180
            for (var k = 0; k < pts.length; k++) {
                n = Math.max(n, pts[k].latitude); s = Math.min(s, pts[k].latitude)
                e = Math.max(e, pts[k].longitude); w = Math.min(w, pts[k].longitude)
            }
            // margin: 25 % of the span, at least ~40 m
            var dLat = Math.max((n - s) * 0.25, 0.0004), dLon = Math.max((e - w) * 0.25, 0.0005)
            mapControl.setVisibleRegion(QtPositioning.rectangle(QtPositioning.coordinate(n + dLat, w - dLon), QtPositioning.coordinate(s - dLat, e + dLon)))
        }
        function onCenterRequested(coordinate) {
            if (coordinate && coordinate.isValid) mapControl.center = coordinate
        }
    }

    readonly property bool _mlCoveredByTool: typeof mainWindow !== "undefined" && mainWindow.mlToolSource !== ""

    Component.onCompleted: {
        mainWindow.criticalVehicleMessageHandler = function(message) { alertBanner.push(message) }
        mainWindow.title = "MOBILITY LAB GCS"      // v1.3.41 the window title (was the program file name)
        // v1.3.29: the tool views (기체 · 기록·분석 · 설정) get the same top bar and tabs as this view
        mainWindow.mlDrawerHeaderHeight = Qt.binding(function() { return 52 * MLTheme.u })
        mainWindow.mlDrawerHeader = drawerBarComponent
        // v1.3.36 screen refresh limit (성능 모드): 경량 12 · 자동 30 (no graphics driver: 12) · 균형 30 · 고품질 no limit
        if (typeof mlFrames !== "undefined" && mlFrames) {
            mlFrames.attach(mainWindow)
            mlFrames.maxFps = Qt.binding(function() {
                var q = MLState.gfxQuality
                if (q === "high") return 0
                if (q === "lite" || q === "low") return 12
                if (q === "balanced") return 30
                return mlFrames.software ? 12 : 30
            })
        }
    }
    Component.onDestruction: { mainWindow.criticalVehicleMessageHandler = null; mainWindow.mlDrawerHeader = null }
    Component { id: drawerBarComponent; MLDrawerBar { } }

    // v1.3.29 통합 검색 (Ctrl+K) and the requests to change screens (설정 from the menu, Ctrl+,)
    MLCommandPalette { shortcuts: mlShortcuts }
    Connections {
        target: MLState
        function onNavRequested(where, arg) {
            if (!mainWindow.allowViewSwitch()) return
            switch (where) {
            case "fly":      mainWindow.showFlyView(); break
            case "plan":     mainWindow.showPlanView(); break
            case "vehicle":  mainWindow.showVehicleConfig(); break
            case "analyze":  mainWindow.showAnalyzeTool(); break
            case "settings": mainWindow.showSettingsTool(arg || ""); break
            }
        }
    }

    // Map (and video) fill the window under the floating panels
    Item {
        id:                 mapLayer
        z:                  -1
        anchors.top:        _consoleVisible ? toolbar.bottom : parent.top
        anchors.bottom:     parent.bottom
        anchors.left:       parent.left
        anchors.right:      parent.right

        FlyViewMap {
            id:                     mapControl
            planMasterController:   _planController
            rightPanelWidth:        ScreenTools.defaultFontPixelHeight * 9
            pipView:                _pipView
            pipMode:                !_mainWindowIsMap
            toolInsets:             _mapInsets
            mapName:                "FlightDisplayView"
            enabled:                !_is3DMode
            // v1.3.32: not drawn while 기체 · 기록·분석 · 설정 cover the whole window (the map keeps its
            // data and items; only the drawing stops, and it comes back as before when the tab returns)
            visible:                !_is3DMode && !_mlCoveredByTool
        }

        FlyViewVideo {
            id:         videoControl
            pipView:    _pipView
        }

        PipView {
            id:                     _pipView
            anchors.left:           parent.left
            anchors.bottom:         parent.bottom
            anchors.leftMargin:     _consoleVisible ? flightColumn.width + _m * 2 : _toolsMargin
            anchors.bottomMargin:   _consoleVisible ? dock.height + _m * 2 : _toolsMargin
            item1IsFullSettingsKey: "MainFlyWindowIsMap"
            item1:                  mapControl
            item2:                  QGroundControl.videoManager.hasVideo ? videoControl : null
            show:                   QGroundControl.videoManager.hasVideo && !QGroundControl.videoManager.fullScreen &&
                                        (videoControl.pipState.state === videoControl.pipState.pipState || mapControl.pipState.state === mapControl.pipState.pipState)
            z:                      QGroundControl.zOrderWidgets

            property real leftEdgeBottomInset: visible ? width + _toolsMargin : 0
            property real bottomEdgeLeftInset: visible ? height + _toolsMargin : 0
        }

        Loader {
            id:           viewer3DLoader
            z:            1
            anchors.fill: parent
            visible:      _is3DMode && !_mlCoveredByTool
        }

        // v1.3.35: the way back from the 3D view in the GCS's own style (QGC's "3D 보기 / Fly" button is gone
        // from the tool strip; the 3D view opens from the map tools)
        Rectangle {
            objectName:     "mlmap_back2d"
            visible:        _is3DMode && _consoleVisible
            z:              QGroundControl.zOrderWidgets + 2
            anchors.horizontalCenter: parent.horizontalCenter
            anchors.top:    parent.top
            anchors.topMargin: 12 * _u
            width:          back2dRow.implicitWidth + 20 * _u
            height:         44 * _u
            radius:         MLTheme.panelRadius
            color:          MLTheme.glassStrong
            border.color:   MLTheme.glassEdge
            Row {
                id: back2dRow
                anchors.centerIn: parent
                spacing: 10 * _u
                MLText { anchors.verticalCenter: parent.verticalCenter; text: qsTr("3D 보기"); font.pixelSize: MLTheme.fsBody; font.weight: Font.DemiBold; color: MLTheme.bright }
                MLCommandButton {
                    anchors.verticalCenter: parent.verticalCenter
                    compact: true; twoStep: false; width: 150 * _u; height: 32 * _u
                    text: qsTr("2D 지도로 돌아가기")
                    onClicked: QGCViewer3DManager.setDisplayMode(QGCViewer3DManager.Map)
                }
            }
            MLPanelChrome { }
        }

        // ACACT Guard overlay (safety rings, pair distances, avoiding drones)
        MLGuardMapLayer {
            map: mapControl
        }
        // v1.3.40 예시 미션 routes while its panel is open
        MLTplMapPreview { map: mapControl }

        // v1.3.24 command target ring on the map (2+ vehicles)
        MLActiveHalo { map: mapControl }

        // soft edge so the floating panels lift off the map
        Rectangle {
            anchors.fill:   parent
            visible:        _consoleVisible
            gradient: Gradient {
                orientation: Gradient.Horizontal
                GradientStop { position: 0.0;  color: String(MLTheme.alpha(MLTheme.bg, 0.6)) }
                GradientStop { position: 0.22; color: String(MLTheme.alpha(MLTheme.bg, 0)) }
                GradientStop { position: 0.78; color: String(MLTheme.alpha(MLTheme.bg, 0)) }
                GradientStop { position: 1.0;  color: String(MLTheme.alpha(MLTheme.bg, 0.6)) }
            }
        }
    }

    // Insets of the map area the operator can actually see (between the panels)
    QGCToolInsets {
        id:                     _mapInsets
        readonly property real _l: _consoleVisible ? mapHolder.x - mapLayer.x : 0
        readonly property real _r: _consoleVisible ? mapLayer.width - (mapHolder.x - mapLayer.x) - mapHolder.width : 0
        readonly property real _t: _consoleVisible ? mapHolder.y - mapLayer.y : 0
        readonly property real _b: _consoleVisible ? mapLayer.height - (mapHolder.y - mapLayer.y) - mapHolder.height : 0
        leftEdgeCenterInset:    _l + customOverlay.totalToolInsets.leftEdgeCenterInset
        leftEdgeTopInset:       _l + customOverlay.totalToolInsets.leftEdgeTopInset
        leftEdgeBottomInset:    _l + customOverlay.totalToolInsets.leftEdgeBottomInset
        rightEdgeCenterInset:   _r + customOverlay.totalToolInsets.rightEdgeCenterInset
        rightEdgeTopInset:      _r + customOverlay.totalToolInsets.rightEdgeTopInset
        rightEdgeBottomInset:   _r + customOverlay.totalToolInsets.rightEdgeBottomInset
        topEdgeCenterInset:     _t + customOverlay.totalToolInsets.topEdgeCenterInset
        topEdgeLeftInset:       _t + customOverlay.totalToolInsets.topEdgeLeftInset
        topEdgeRightInset:      _t + customOverlay.totalToolInsets.topEdgeRightInset
        bottomEdgeCenterInset:  _b + customOverlay.totalToolInsets.bottomEdgeCenterInset
        bottomEdgeLeftInset:    _b + customOverlay.totalToolInsets.bottomEdgeLeftInset
        bottomEdgeRightInset:   _b + customOverlay.totalToolInsets.bottomEdgeRightInset
    }

    // Visible map region: widgets, banners and the 목표 조정 panel live here
    Item {
        id:                 mapHolder
        // v1.3.3: bottom of a confirm dropped from the top bar, in map coordinates (0: none), and
        // whether a span of the map's top edge lies under it
        readonly property real _dropBottom: toolbar.confirmDropped ? toolbar.dropBottom - y : 0
        function _underDrop(x0, x1) {
            return toolbar.confirmDropped && x1 > toolbar.dropLeft - x - 8 * _u && x0 < toolbar.dropRight - x + 8 * _u
        }
        anchors.top:        _consoleVisible ? toolbar.bottom : parent.top
        anchors.topMargin:  _consoleVisible ? _m : 0
        anchors.bottom:     _consoleVisible ? dock.top : parent.bottom
        anchors.bottomMargin: _consoleVisible ? _m : 0
        anchors.left:       _consoleVisible ? flightColumn.right : parent.left
        anchors.leftMargin: _consoleVisible ? _m : 0
        anchors.right:      _consoleVisible ? systemsColumn.left : parent.right
        anchors.rightMargin: _consoleVisible ? _m : 0

        // v1.3.40 예시 미션: a side panel inside the map area (the routes are drawn on the map, MLTplMapPreview)
        MLMissionTplPanel { map: mapControl; z: QGroundControl.zOrderTopMost + 2 }

        // 고도 단면 (mission altitude profile), toggled from the map
        MLProfile {
            id:                 profile
            anchors.left:       parent.left
            anchors.right:      parent.right
            anchors.bottom:     parent.bottom
            height:             _profileH
            visible:            _consoleVisible && MLState.profileOpen
            z:                  QGroundControl.zOrderWidgets + 1
            color:              MLTheme.glass
            radius:             MLTheme.panelRadius
            border.color:       MLTheme.glassEdge
        }
        Rectangle {
            id:                 profileToggle
            objectName:         "mlmap_profiletoggle"
            anchors.right:      parent.right
            anchors.bottom:     profile.visible ? profile.top : parent.bottom
            anchors.bottomMargin: profile.visible ? _m : 0
            z:                  QGroundControl.zOrderWidgets + 1
            visible:            _consoleVisible
            width:              ptText.implicitWidth + 24 * _u
            height:             30 * _u
            radius:             15 * _u
            color:              MLState.profileOpen ? String(MLTheme.glass) : MLTheme.glass
            border.color:       MLState.profileOpen ? MLTheme.accent : MLTheme.glassEdge
            MLText { id: ptText; anchors.centerIn: parent; text: MLState.profileOpen ? qsTr("고도 단면 닫기") : qsTr("고도 단면"); font.pixelSize: MLTheme.fsSmall; color: MLState.profileOpen ? MLTheme.accent : MLTheme.label }
            MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: MLState.profileOpen = !MLState.profileOpen }
        }




        FlyViewWidgetLayer {
            id:                     widgetLayer
            anchors.top:            parent.top
            anchors.bottom:         parent.bottom
            anchors.left:           parent.left
            anchors.right:          guidedValueSlider.visible ? guidedValueSlider.left : parent.right
            anchors.margins:        _widgetMargin
            anchors.topMargin:      (_consoleVisible ? 0 : toolbar.height) + _widgetMargin
            z:                      _fullItemZorder + 2
            parentToolInsets:       _toolInsets
            mapControl:             _mapControl
            viewer3DCameraController: viewer3DLoader.item ? viewer3DLoader.item.cameraController : null
            visible:                !QGroundControl.videoManager.fullScreen
        }

        FlyViewCustomLayer {
            id:                 customOverlay
            anchors.fill:       widgetLayer
            z:                  _fullItemZorder + 2
            parentToolInsets:   widgetLayer.totalToolInsets
            mapControl:         _mapControl
            visible:            !QGroundControl.videoManager.fullScreen
        }

        // Development tool for visualizing the insets for a paticular layer, show if needed
        FlyViewInsetViewer {
            id:                     widgetLayerInsetViewer
            anchors.top:            parent.top
            anchors.bottom:         parent.bottom
            anchors.left:           parent.left
            anchors.right:          guidedValueSlider.visible ? guidedValueSlider.left : parent.right
            z:                      widgetLayer.z + 1
            insetsToView:           widgetLayer.totalToolInsets
            visible:                false
        }

        GuidedActionsController {
            id:                 guidedActionsController
            missionController:  _missionController
            guidedValueSlider:     _guidedValueSlider
        }

        //-- Guided value slider (e.g. altitude)
        GuidedValueSlider {
            id:                 guidedValueSlider
            anchors.right:      parent.right
            anchors.top:        parent.top
            anchors.bottom:     parent.bottom
            anchors.topMargin:  _consoleVisible ? 0 : toolbar.height
            z:                  QGroundControl.zOrderTopMost
            visible:            false
        }

        // 목표 조정 (heading / altitude / speed), opened from the command bar
        MLSetpointPanel {
            id:                 setpointPanel
            anchors.left:       parent.left
            anchors.bottom:     profile.visible ? profile.top : parent.bottom
            anchors.leftMargin: _gap * 2
            anchors.bottomMargin: profile.visible ? _m : _gap * 2
            z:                  QGroundControl.zOrderTopMost
            visible:            MLState.setpointsOpen || (typeof mlTestSetpoints !== "undefined" && mlTestSetpoints)
            onCloseRequested:   MLState.setpointsOpen = false
        }

        // ACACT 가드 콘솔 (start / stop / scenario / commands / terminal)
        MLGuardConsole {
            id:                     flyGuardConsole
            clip:                   true        // v1.3.37 its last lines spilled over the command bar
            anchors.top:            parent.top
            anchors.right:          parent.right
            anchors.bottom:         parent.bottom
            anchors.margins:        _gap * 2
            width:                  Math.min(implicitWidth, parent.width - _gap * 4)
            z:                      QGroundControl.zOrderTopMost
            visible:                _consoleVisible && MLState.guardConsoleOpen && !MLState.consoleDetached
            detachable:             true
            onCloseRequested:       MLState.guardConsoleOpen = false
            onDetachRequested:      MLState.consoleDetached = true
        }
        // the same console in its own window (second monitor)
        Loader {
            active: MLState.guardConsoleOpen && MLState.consoleDetached
            sourceComponent: Component {
                Window {
                    visible:    true
                    width:      640 * _u
                    height:     900 * _u
                    title:      "MobilityLab GCS — ACACT"
                    color:      MLTheme.bg
                    onClosing:  MLState.consoleDetached = false
                    MLGuardConsole {
                        anchors.fill:       parent
                        anchors.margins:    6 * _u
                        detachable:         false
                        attachable:         true
                        onCloseRequested:   { MLState.consoleDetached = false; MLState.guardConsoleOpen = false }
                        onAttachRequested:  MLState.consoleDetached = false
                    }
                }
            }
        }

        // 비행 분석 · 리플레이 (guard logs, PDF report)
        Loader {
            anchors.fill:       parent
            anchors.margins:    _gap * 2
            z:                  QGroundControl.zOrderTopMost + 1
            active:             MLState.analysisOpen && !MLState.analysisDetached && typeof mlAnalysis !== "undefined"
            visible:            active
            sourceComponent: Component {
                MLAnalysisView {
                    detachable:         true
                    onCloseRequested:   MLState.analysisOpen = false
                    onDetachRequested:  MLState.analysisDetached = true
                }
            }
        }
        Loader {
            active: MLState.analysisOpen && MLState.analysisDetached && typeof mlAnalysis !== "undefined"
            sourceComponent: Component {
                Window {
                    visible:    true
                    width:      1500 * _u
                    height:     900 * _u
                    title:      "MobilityLab GCS — " + qsTr("비행 분석")
                    color:      MLTheme.bg
                    onClosing:  { MLState.analysisDetached = false; MLState.analysisOpen = false }
                    MLAnalysisView {
                        anchors.fill:       parent
                        anchors.margins:    6 * _u
                        attachable:         true
                        onCloseRequested:   { MLState.analysisDetached = false; MLState.analysisOpen = false }
                        onAttachRequested:  MLState.analysisDetached = false
                    }
                }
            }
        }

        // Critical vehicle messages (replaces QGC's yellow popup)
        MLAlertBanner {
            id:                         alertBanner
            anchors.top:                parent.top
            // v1.3.15: below a command confirm dropped from the top bar, never under it
            anchors.topMargin:          _gap * 2 + (mapHolder._underDrop(x, x + width) ? Math.max(0, mapHolder._dropBottom) : 0)
            anchors.horizontalCenter:   parent.horizontalCenter
            width:                      Math.min(720 * _u, parent.width - 360 * _u)
            z:                          QGroundControl.zOrderTopMost
        }

        // alert centre model (bell in the top bar) and the integrated pre-flight check
        MLAlertCenter { id: alertModel; Component.onCompleted: MLState.alertCenter = alertModel }
        // v1.3.11: losing the RC transmitter is shown at once over the map and announced, not only as "not ready"
        Connections {
            target: alertModel
            function onRaised(a) {
                if (String(a.key).indexOf("dup") === 0) { alertBanner.push(qsTr("%1 — %2").arg(a.title).arg(a.action)); return }   // v1.3.15
                if (String(a.key).indexOf("rc") !== 0) return
                if (MLState.rcCheckVid > 0 && a.key === "rc" + MLState.rcCheckVid) return   // v1.3.16: the transmitter check switched it off
                alertBanner.push(qsTr("기체 %1: 조종기 신호가 끊겼습니다 — %2").arg(a.vid).arg(a.action))
            }
            function onCleared(key, o) {
                if (String(key).indexOf("rc") !== 0) return
                if (MLState.rcCheckVid > 0 && key === "rc" + MLState.rcCheckVid) return   // v1.3.16: during the transmitter check
                // v1.3.15: cleared because the telemetry dropped (RC state unknown) or the vehicle went away — not a recovery
                var veh = QGroundControl.multiVehicleManager.getVehicleById(o.vid)
                if (!veh || veh.vehicleLinkManager.communicationLost) {
                    MLState.log(qsTr("%1 조종기 상태 알 수 없음 (텔레메트리 두절)").arg(MLTheme.uavName(o.vid)), 2, o.vid, "RC")
                    return
                }
                var t = qsTr("%1 조종기 신호 복구").arg(MLTheme.uavName(o.vid))
                MLState.log(t, 1, o.vid, "RC")
                if (MLState.voiceAlerts && typeof mlVoice !== "undefined") mlVoice.alert("rcok" + o.vid, 2, t, o.vid)
            }
        }
        MLPreflightView {
            // v1.3.37 beside the ACACT console when that is open (it used to cover it)
            anchors.left:       parent.left
            anchors.top:        parent.top
            anchors.bottom:     parent.bottom
            anchors.right:      flyGuardConsole.visible ? flyGuardConsole.left : parent.right
            anchors.margins:    _gap * 2
            z:                  QGroundControl.zOrderTopMost + 2
            visible:            _consoleVisible && MLState.preflightOpen
            onCloseRequested:   MLState.preflightOpen = false
        }

        // ACACT: run recorder (timeline data), event timeline, 3D situation view
        MLAcactRecorder { }
        MLAcactTimeline {
            id:                 acactTimeline
            anchors.left:       parent.left
            anchors.right:      parent.right
            anchors.bottom:     profile.visible ? profile.top : parent.bottom
            anchors.bottomMargin: profile.visible ? _m : 0
            height:             Math.min(300 * _u, parent.height * 0.42)
            z:                  QGroundControl.zOrderWidgets + 3
            visible:            _consoleVisible && MLState.acactTimelineOpen
            onCloseRequested:   MLState.acactTimelineOpen = false
        }
        Loader {
            id:                 acact3dDock
            anchors.left:       parent.left
            anchors.top:        parent.top
            anchors.topMargin:  60 * _u
            anchors.leftMargin: 70 * _u
            width:              Math.min(parent.width * 0.55, 900 * _u)
            height:             Math.min(parent.height - 80 * _u - (acactTimeline.visible ? acactTimeline.height : 0), 640 * _u)
            z:                  QGroundControl.zOrderWidgets + 4
            active:             _consoleVisible && MLState.acact3dOpen && !MLState.acact3dDetached
            sourceComponent: Component {
                MLAcact3D {
                    onCloseRequested:   MLState.acact3dOpen = false
                    onDetachRequested:  MLState.acact3dDetached = true
                }
            }
        }
        Loader {
            active: MLState.acact3dOpen && MLState.acact3dDetached
            sourceComponent: Component {
                Window {
                    visible:    true
                    width:      1100 * _u
                    height:     760 * _u
                    title:      "MobilityLab GCS — " + qsTr("ACACT 3D 상황도")
                    color:      MLTheme.bg
                    onClosing:  { MLState.acact3dDetached = false; MLState.acact3dOpen = false }
                    MLAcact3D {
                        anchors.fill:       parent
                        detachable:         false
                        onCloseRequested:   { MLState.acact3dDetached = false; MLState.acact3dOpen = false }
                    }
                }
            }
        }

        // selected-vehicle HUD over the map (instrument panel folded, or chosen in 화면 구성)
        MLVehicleHud {
            id:                         vehicleHud
            objectName:                 "mlmap_vehiclehud"
            // v1.3.3: clear of the tool strips on both edges and of the 고도 단면 button
            maxWidth:                   parent.width - 2 * Math.max(78 * _u, profileToggle.visible ? profileToggle.width + 2 * _gap + 10 * _u : 0, 66 * _u)
            anchors.horizontalCenter:   parent.horizontalCenter
            anchors.bottom:             acactTimeline.visible ? acactTimeline.top : (profile.visible ? profile.top : parent.bottom)
            anchors.bottomMargin:       _gap * 2
            z:                          QGroundControl.zOrderWidgets + 2
            visible:                    _consoleVisible && !!_activeVehicle && !_is3DMode && (MLState.showVehicleHud || !_showL)
        }

        // built-in demo: banner (always while running) and the control panel
        // v1.3.40 the flight-log check waiting for every vehicle to be down (see _ledgerPending)
        Rectangle {
            id:                         ledgerWait
            visible:                    _ledgerPending !== "" && !ledgerDlg.visible
            z:                          QGroundControl.zOrderTopMost
            anchors.horizontalCenter:   parent.horizontalCenter
            anchors.top:                parent.top
            anchors.topMargin:          _gap * 2
            width:                      lwRow.implicitWidth + 24 * _u
            height:                     32 * _u
            radius:                     height / 2
            color:                      MLTheme.panelSolid
            border.color:               MLTheme.accent
            Row {
                id: lwRow
                anchors.centerIn: parent
                spacing: 8 * _u
                MLText { text: qsTr("비행 기록 확인"); font.weight: Font.DemiBold; color: MLTheme.accent; anchors.verticalCenter: parent.verticalCenter }
                MLText { text: qsTr("모든 기체가 내려오면 열립니다 · 지금 열기"); color: MLTheme.dim; font.pixelSize: MLTheme.fsSmall; anchors.verticalCenter: parent.verticalCenter }
            }
            MouseArea {
                anchors.fill: parent
                cursorShape: Qt.PointingHandCursor
                onClicked: { var st = _ledgerPending; _ledgerPending = ""; ledgerDlg.openFor(st) }
            }
        }
        MLDemoBanner {
            id:                         demoBanner
            objectName:                 "mlmap_demobanner"
            // v1.3.3: above the vehicle HUD when they would meet
            readonly property bool _overHud: vehicleHud.visible && vehicleHud.x < 78 * _u + width && vehicleHud.x + vehicleHud.width > 78 * _u
            // v1.3.39 above the ACACT timeline / altitude profile, and right of the docked 3D view (it covered them)
            anchors.bottom:             acactTimeline.visible ? acactTimeline.top : (profile.visible ? profile.top : (_overHud ? vehicleHud.top : parent.bottom))
            anchors.bottomMargin:       _gap * 2
            anchors.left:               parent.left
            // v1.3.3: clear of QGC's tool strip on the map's left edge (short maps) and of the right tools
            readonly property bool _by3d: acact3dDock.active && acact3dDock.item !== null
            anchors.leftMargin:         _by3d ? acact3dDock.x + acact3dDock.width + _gap * 2 : 78 * _u
            maxWidth:                   parent.width - anchors.leftMargin - Math.max(66 * _u, profileToggle.visible ? profileToggle.width + 2 * _gap + 10 * _u : 0)
            z:                          QGroundControl.zOrderTopMost
        }
        MLDemoPanel {
            anchors.centerIn:   parent
            maxHeight:          parent.height - 2 * _gap
            maxWidth:           parent.width - 2 * _gap
            z:                  QGroundControl.zOrderTopMost + 3
            visible:            _consoleVisible && MLState.demoOpen
            onCloseRequested:   MLState.demoOpen = false
        }

        // STANDARD: ACACT at a glance, below the search bar
        MLAcactStrip {
            id:                         acactStrip
            objectName:                 "mlmap_acactstrip"
            allowPlot:                  parent.height >= 820 * _u
            // top-left of the map, under the search bar (which itself moves under a dropped confirm);
            // v1.3.3: never under the position HUD or the right tool strip
            // beside the HUD when there is room for a usable strip, otherwise under it at full width
            readonly property bool _besideHud: !mapHud.visible || mapHud.x - _gap * 2 - 78 * _u >= 400 * _u
            readonly property real _rightLimit: mapHud.visible && _besideHud && mapHud.y + mapHud.height > y ? mapHud.x - _gap * 2
                                              : parent.width - Math.max(66 * _u, MLState.qgcVideoPresent && MLState.qgcTopRightHeight > y ? MLState.qgcVideoWidth + 3 * _gap : 0)
            anchors.top:                parent.top
            anchors.topMargin:          Math.max(mapTools.searchBottom, mapHolder._dropBottom, mapHud.visible && !_besideHud ? mapHud.y + mapHud.height : 0) + 10 * _u
            anchors.left:               parent.left
            anchors.leftMargin:         78 * _u
            width:                      Math.max(0, Math.min(implicitWidth, _rightLimit - 78 * _u))
            // v1.3.3: stops above the DEMO mark / the bottom of the map on short maps
            maxHeight:                  (demoBanner.visible && demoBanner.x < x + width && demoBanner.x + demoBanner.width > x ? demoBanner.y : parent.height) - y - _gap * 2
            z:                          QGroundControl.zOrderWidgets + 3
            readonly property bool _show: _consoleVisible && MLState.isStandard && (QGroundControl.multiVehicleManager.vehicles.count > 1 || (typeof mlGuard !== "undefined" && mlGuard.active))
                                        && (MLState.acactPinned || st.level >= 2)    // v1.3.26 on demand; alarms bring it up
            // v1.3.27 eased in/out (comes down a little and sharpens); instant when motion is off
            opacity:                    _show ? 1 : 0
            visible:                    opacity > 0.01
            Behavior on opacity { enabled: MLTheme.motion; NumberAnimation { duration: 220; easing.type: Easing.OutCubic } }
            transform: [ Translate { y: (1 - acactStrip.opacity) * -12 * _u }, Scale { origin.x: acactStrip.width / 2; xScale: 0.96 + 0.04 * acactStrip.opacity; yScale: xScale } ]
        }

        // map tools: search, favourites, measurement, provider, fit / centre / follow, server state
        // v1.3.2: checked first-fix centring + follow / pause / off (map view only, never Home or mission)
        MLMapFollow { id: mlMapFollow; map: mapControl }

        MLMapTools {
            id:             mapTools
            anchors.fill:   parent
            z:              QGroundControl.zOrderWidgets + 1
            map:            mapControl
            follow:         mlMapFollow
            visible:        _consoleVisible && !_is3DMode
            rightInset:     guidedValueSlider.visible ? guidedValueSlider.width : 0
            topInset:       mapHolder._dropBottom
            sideReserve:    Math.max(94 * _u, mapHud.visible ? parent.width - mapHud.x + _gap * 2 : 0)
            // QGC's map scale sits next to its tool strip at the top left (up to about 170 px wide)
            scaleRight:     QGroundControl.corePlugin.options.flyView.showMapScale ? 84 * _u + 176 * _u : 0
            rightTopReserve: Math.max(mapHud.visible ? mapHud.y + mapHud.height : 0, MLState.qgcTopRightHeight)
            rightBottomReserve: profileToggle.visible ? parent.height - profileToggle.y : 0
            avoidItem:      acactStrip
        }

        // Position readout
        MLMapHud {
            id:                     mapHud
            objectName:             "mlmap_hud"
            anchors.top:            parent.top
            anchors.right:          guidedValueSlider.visible ? guidedValueSlider.left : parent.right
            anchors.margins:        _gap * 2
            anchors.topMargin:      _gap * 2 + (mapHolder._underDrop(x, x + width) ? mapHolder._dropBottom : 0)
            // QGC's camera / video control (top-right column) starts below this panel
            Binding { target: MLState; property: "mapTopRightReserve"; value: mapHud.visible ? mapHud.y + mapHud.height : 0 }
            z:                      QGroundControl.zOrderWidgets
            // v1.3.3: secondary — gives way on a small map (it is still in the instrument panel)
            // (with QGC's camera / video control also in that corner it needs a taller map)
            visible:                _consoleVisible && !!_activeVehicle && !_is3DMode && MLState.showPositionHud && !MLState.flightFocusActive && parent.width >= 560 * _u
                                    && parent.height >= (MLState.qgcVideoPresent ? 640 * _u : 360 * _u)
        }



        Connections {
            target: QGCViewer3DManager
            function onDisplayModeChanged() {
                if (QGCViewer3DManager.displayMode === QGCViewer3DManager.View3D) {
                    if (!viewer3DLoader.item) {
                        viewer3DLoader.setSource("qrc:/qml/QGroundControl/Viewer3D/Models3D/Viewer3DModel.qml")
                    }
                } else if (!_keepSceneAlive) {
                    viewer3DLoader.source = ""
                }
            }
        }
    }

    // v1.3.27 start-up intro (once per launch; 설정 › 시작 화면; not in automated test runs)
    MLBootIntro {
        id:     bootIntro
        z:      QGroundControl.zOrderTopMost + 200
        Component.onCompleted: if (MLState.introOnStart && !(typeof mlNoOnboarding !== "undefined" && mlNoOnboarding)) start()
        onFinished: MLState.bootDone = true     // replaces the older start screen while it runs
    }

    // first-run guide, preferences: centred over everything, with a scrim
    Rectangle {
        anchors.fill:   parent
        z:              QGroundControl.zOrderTopMost + 50
        visible:        MLState.onboardingOpen || MLState.prefsOpen
        color:          MLTheme.scrim
        MouseArea { anchors.fill: parent; onClicked: { MLState.prefsOpen = false; MLState.onboardingOpen = false } }
        MLOnboarding {
            anchors.centerIn: parent
            visible:          MLState.onboardingOpen
            onCloseRequested: MLState.onboardingOpen = false
            MouseArea { anchors.fill: parent; z: -1 }
        }
        Loader {
            anchors.centerIn: parent
            width:            Math.min(760 * _u, parent.width - 40 * _u)
            height:           Math.min(880 * _u, parent.height - 40 * _u)
            active:           MLState.prefsOpen
            sourceComponent:  Component {
                MLPrefsMenu {
                    shortcuts:        mlShortcuts
                    onCloseRequested: MLState.prefsOpen = false
                    MouseArea { anchors.fill: parent; z: -1 }
                }
            }
        }
    }
    // first start: open the guide once the start screen is gone (STANDARD, nothing connected yet)
    Connections {
        target: MLState
        function onBootDoneChanged() {
            if (MLState.bootDone && !MLState.onboardingDone && MLState.isStandard && !(typeof mlNoOnboarding !== "undefined" && mlNoOnboarding) && QGroundControl.multiVehicleManager.vehicles.count === 0
                    && !(typeof mlTour !== "undefined" && mlTour) && !(typeof mlTestAcact !== "undefined" && mlTestAcact) && !(typeof mlDemoAuto !== "undefined" && mlDemoAuto))
                MLState.onboardingOpen = true
        }
    }

    // v1.2 flight records over the console (below the toolbar so alerts stay visible)
    Loader {
        anchors.fill:   parent
        anchors.topMargin: toolbar.height
        z:              QGroundControl.zOrderTopMost + 30
        active:         MLState.recordsOpen
        sourceComponent: Component { MLRecordsView { onCloseRequested: MLState.recordsOpen = false } }
    }

    // SHOWCASE: the presentation screen over the whole window (the console underneath keeps running)
    Loader {
        anchors.fill:   parent
        z:              QGroundControl.zOrderTopMost + 40
        active:         MLState.isShowcase
        sourceComponent: Component {
            MLShowcaseView {
                onExitRequested:       MLState.leaveShowcase()
                onFullscreenRequested: mlShortcuts.run("view.full")
            }
        }
    }

    FlyViewToolBar {
        id:                 toolbar
        leftWidth:          _leftW + _m
        guidedValueSlider:  _guidedValueSlider
        visible:            !QGroundControl.videoManager.fullScreen
        // v1.3.3: a confirm that does not fit in the bar goes to the top centre of the map (not over
        // the side panels), clear of QGC's tool strip on the map's left edge; the map's top-centre
        // items move below it (mapHolder._dropBottom)
        dropCenterX:        mapHolder.x + mapHolder.width / 2
        dropTop:            mapHolder.y + 10 * _u
        dropMinX:           mapHolder.x + 84 * _u
        dropMaxX:           mapHolder.x + mapHolder.width - 8 * _u
    }

    // MOBILITY LAB start screen (real start-up state), fades out by itself
    Loader {
        anchors.fill:   parent
        z:              QGroundControl.zOrderTopMost + 100
        active:         !MLState.bootDone && !bootIntro.running
        sourceComponent: Component { MLBootScreen { } }
    }
}
