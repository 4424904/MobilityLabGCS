// MobilityLab GCS: console top bar in place of QGC's fly-view toolbar.
//
//   [MOBILITY LAB SIM][비행 미션 기체 기록·분석 설정][상태][모드] [UAV 01][UAV 02][편대]  ( confirm )  [STANDARD][MODE][LINK][GNSS][BATT][FC][🔔☑…][상세][시계]
//
// Keeps everything QGC needs from its toolbar: the main menu (logo), the main status (arming
// checks, messages), the flight-mode menu, the guided action confirm and its message, the
// indicator icons and the parameter download progress.
//
// v1.3.3 — layout by width budget (was: two fixed-width rows that ran into each other on laptops)
//   Every part's width is measured from its text with the bundled fonts (TextMetrics), never from
//   what is on screen, so the plan cannot feed back on itself. _solve() then takes the fullest
//   arrangement that fits the bar, giving things up in this order:
//     1  brand area no longer stretched to the left panel width     2  UTC clock
//     3  FC cell (→ ⋯ menu)        4  vehicle tabs: name + mode only   5  icons → ⋯ menu (🔔 ☑ stay)
//     6  MODE cell (the flight-mode menu next to the status shows it)   7  mode switch "STD", no date
//     8  "MOBILITY LAB" text       9  vehicle tabs: number + mode
//   and when one row still does not fit, a second row carries MODE · LINK · GNSS · BATT · FC and the
//   clock at full size; the first row then uses the widest vehicle tabs that fit, down to a single
//   "UAV 01 ▾ (4)" selector. Battery, GNSS and link are never hidden; fonts are never shrunk.
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

import QGroundControl
import QGroundControl.Controls
import QGroundControl.FlyView
import QGroundControl.Toolbar

import MobilityLab.Controls

Item {
    required property var guidedValueSlider
    property real leftWidth: 460 * MLTheme.u

    // A confirm that does not fit in the bar is shown at the top centre of the map; FlyView tells
    // where that is and moves the map's top-centre items (search, HUD, ACACT strip) below it.
    property real dropCenterX:  width / 2
    property real dropTop:      height + 8 * u
    property real dropMinX:     0
    property real dropMaxX:     width
    readonly property bool confirmDropped: guidedActionConfirm.visible && !confirmHost._fits
    readonly property real dropBottom: !confirmDropped ? 0
        : Math.max(confirmHost.y + confirmHost.height,
                   guidedActionMessageDisplay.visible && guidedActionMessageDisplay.opacity > 0.05 ? guidedActionMessageDisplay.y + guidedActionMessageDisplay.height : 0)
    readonly property real dropLeft:  confirmDropped ? Math.min(confirmHost.x, guidedActionMessageDisplay.visible ? guidedActionMessageDisplay.x : 1e9) : 0
    readonly property real dropRight: confirmDropped ? Math.max(confirmHost.x + confirmHost.width, guidedActionMessageDisplay.visible ? guidedActionMessageDisplay.x + guidedActionMessageDisplay.width : 0) : 0

    id:     control
    width:  parent.width
    height: _cfg.rows === 2 ? _rowH + _row2H : _rowH

    readonly property real u:               MLTheme.u
    readonly property real _rowH:           52 * u
    readonly property real _row2H:          46 * u
    property var    _activeVehicle:         QGroundControl.multiVehicleManager.activeVehicle
    property var    _vehicles:              QGroundControl.multiVehicleManager.vehicles
    property bool   _communicationLost:     _activeVehicle ? _activeVehicle.vehicleLinkManager.communicationLost : false
    property var    _guidedController:      globals.guidedControllerFlyView
    property real   _margins:               ScreenTools.defaultFontPixelWidth / 2
    // MainStatusIndicator writes its state colour here (ready / not ready / armed / comms lost)
    property color  _mainStatusBGColor:     qgcPal.brandingPurple
    property bool   _indicatorsOpen:        false

    QGCPalette { id: qgcPal }

    // v1.3.41 QGC asks for its status drawer (e.g. after a refused arm): our vehicle status window instead
    MLModeMenu { id: modeMenu }
    MLVehicleStatusPopup { id: vStatusPop }

    function dropMainStatusIndicatorTool() {
        if (_activeVehicle) vStatusPop.openFor(_activeVehicle, null)
    }

    function _fv(fact) { if (!fact) return NaN; var v = fact.rawValue; return (v === undefined || v === null) ? NaN : Number(v) }

    // ======================================================================================
    // layout plan
    // ======================================================================================
    TextMetrics { id: tmBrand;      font.family: MLTheme.sans; font.pixelSize: 13 * u; font.weight: Font.DemiBold; font.letterSpacing: 2.3 * u; text: "MOBILITY LAB" }
    TextMetrics { id: tmChip;       font.family: MLTheme.mono; font.pixelSize: MLTheme.fsLabel; font.weight: Font.DemiBold; font.letterSpacing: 1.2 * u; text: modeText.text }
    TextMetrics { id: tmFleet;      font.family: MLTheme.sans; font.pixelSize: MLTheme.fsSmall; text: qsTr("편대 명령") }
    TextMetrics { id: tmFleetShort; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsSmall; text: qsTr("편대") }
    TextMetrics { id: tmMissions;      font.family: MLTheme.sans; font.pixelSize: MLTheme.fsSmall; text: qsTr("예시 미션") }
    TextMetrics { id: tmMissionsShort; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsSmall; text: qsTr("예시") }
    TextMetrics { id: tmMore;       font.family: MLTheme.sans; font.pixelSize: MLTheme.fsSmall; text: qsTr("상세 ▾") }
    TextMetrics { id: tmTime;       font.family: MLTheme.mono; font.pixelSize: 19 * u; font.weight: Font.Medium; text: "00:00:00" }
    TextMetrics { id: tmDate;       font.family: MLTheme.mono; font.pixelSize: MLTheme.fsLabel; text: "0000-00-00" }
    TextMetrics { id: tmUtc;        font.family: MLTheme.mono; font.pixelSize: MLTheme.fsBody; text: "00:00:00" }

    readonly property int  _nV:         _vehicles ? _vehicles.count : 0
    readonly property bool _fleetCmd:   _nV > 1 && MLState.isAdvanced
    readonly property var  _tabW:       ({ full: 214 * u, mid: 168 * u, small: 118 * u, tiny: 60 * u })   // v1.3.41 mode chip + state line
    readonly property real _selW:       176 * u
    readonly property real _selNarrowW: 116 * u
    readonly property real _safety:     12 * u          // never plan to the last pixel (rounding, font hinting)

    function _brandW(c) {
        var w = 20 * u + logo.implicitWidth + 12 * u + (c.brandText ? tmBrand.advanceWidth + 12 * 2.3 * u + 12 * u : 0) + (modeChip.visible ? tmChip.advanceWidth + modeText.text.length * 1.2 * u + 16 * u : 0) + 16 * u
        return Math.ceil(c.stretch ? Math.max(leftWidth, w) : w)
    }
    // v1.3.29 navigation tabs (비행 · 미션 · 기체 · 기록·분석 · 설정): icon + text → text → icon
    function _navW(c) { return Math.ceil(navTabs.widthFor(c.nav)) }
    function _tabsW(c) { return c.tabs === "selector" ? (_nV > 0 ? (c.selNarrow ? _selNarrowW : _selW) : 0) : _nV * _tabW[c.tabs] }
    function _fleetW(c) { return (!_fleetCmd || c.fleet === "menu" ? 0 : Math.ceil((c.fleet === "short" ? tmFleetShort.advanceWidth : tmFleet.advanceWidth) + 32 * u)) + _missionsW(c) }
    // v1.3.23 [예시 미션]: always on the bar (any vehicle count, STANDARD and ADVANCED); folds into ≡ with the fleet cell
    // v1.3.29: gives way first (the 미션 tab has it too, and ⋯ · Ctrl+Shift+M · 통합 검색)
    function _missionsW(c) { return c.fleet === "menu" || c.missions === false ? 0 : Math.ceil((c.fleet === "short" ? tmMissionsShort.advanceWidth : tmMissions.advanceWidth) + 32 * u) }
    // v1.3.34: + capture and record (always on the bar; while recording the record button carries the time)
    readonly property bool _cap: typeof mlCapture !== "undefined" && mlCapture !== null
    function _iconCount(c) { return (c.collapsed ? 3 : (MLState.isAdvanced ? 7 : 5)) + (_cap ? 2 : 0) }
    function _iconsW(c) { var n = _iconCount(c); return n * 34 * u + (n - 1) * 4 * u + 20 * u + (_cap && mlCapture.recording ? 64 * u : 0) }
    function _detailW(c) { return MLState.isAdvanced && !c.collapsed ? Math.ceil(tmMore.advanceWidth + 28 * u) : 0 }
    function _clockW(c) {
        if (!c.clock) return 0
        return Math.ceil(40 * u + Math.max(tmTime.advanceWidth, c.date ? tmDate.advanceWidth : 0) + (c.utc ? 22 * u + tmUtc.advanceWidth : 0))
    }
    function _cellsW(c) { if (c.cells === false) return 0; return (c.modeCell ? cMode.fitW : 0) + cLink.fitW + cGnss.fitW + cBatt.fitW + (c.fc ? cFc.fitW : 0) }
    function _row1W(c) {
        var w = _brandW(c) + _navW(c) + statusSeg.width + _tabsW(c) + _fleetW(c)
              + (c.ms ? (c.msCompact ? modeSwitch.compactWidth : modeSwitch.fullWidth) + 20 * u : 0) + _iconsW(c) + _detailW(c)
        if (c.rows === 1) w += _cellsW(c) + _clockW(c)
        return w
    }
    function _row2W(c) { return _cellsW(c) + _clockW(c) + 8 * u }

    function _solve() {
        var W = width - _safety
        var c = { rows: 1, stretch: false, brandText: true, utc: MLState.isAdvanced || width > 2000 * u, date: true, clock: true,
                  fc: true, modeCell: true, collapsed: false, ms: true, msCompact: false, tabs: "full", fleet: "full", nav: "full", level: 0 }
        // the tab labels stay as long as possible: vehicle tabs and the mode switch get smaller first
        var steps = [ { utc: false }, { missions: false }, { nav: "text" }, { fc: false }, { tabs: "mid" }, { collapsed: true }, { modeCell: false },
                      { msCompact: true, date: false } ]
        // v1.3.33 laptop: in STANDARD the vehicle cards on the left carry link · GNSS · battery, so those cells give
        // way before the bar would take a second row (the vehicle tabs then show mode · battery)
        if (_cellsDroppable) steps.push({ cells: false })
        steps = steps.concat([ { tabs: "small" }, { nav: "icon" }, { brandText: false } ])
        if (_row1W(c) <= W) return c
        for (var i = 0; i < steps.length; i++) {
            for (var k in steps[i]) c[k] = steps[i][k]
            c.level = i + 1
            if (_row1W(c) <= W) return c
        }
        // two rows: the status cells and the clock move to the second row at full size
        var d = { rows: 2, cells: true, stretch: false, brandText: true, utc: MLState.isAdvanced || width > 2000 * u, date: true, clock: true,
                  fc: true, modeCell: true, collapsed: false, ms: true, msCompact: false, tabs: "full", fleet: "full", nav: "text", level: 20 }
        var r1 = [ {}, { missions: false }, { tabs: "mid" }, { collapsed: true }, { nav: "icon" }, { brandText: false }, { msCompact: true }, { tabs: "small" },
                   { tabs: "tiny" }, { tabs: "selector" }, { fleet: "short" }, { fleet: "menu" }, { selNarrow: true }, { ms: false } ]
        for (i = 0; i < r1.length; i++) {
            for (k in r1[i]) d[k] = r1[i][k]
            d.level = 20 + i
            if (_row1W(d) <= W) break
        }
        var r2 = [ {}, { utc: false }, { date: false }, { fc: false }, { clock: false }, { modeCell: false } ]
        for (i = 0; i < r2.length; i++) {
            for (k in r2[i]) d[k] = r2[i][k]
            if (_row2W(d) <= W) break
        }
        d.overflow = _row1W(d) > W || _row2W(d) > W
        return d
    }
    readonly property bool _cellsDroppable: MLState.isStandard && MLState.leftOpen && _nV > 0
    readonly property var _cfg: _solve()
    on_CfgChanged: if (typeof mlLayoutTest !== "undefined" && mlLayoutTest)
                       console.log("MLLAYOUT bar " + JSON.stringify({ w: Math.round(width), u: u.toFixed(3), cfg: _cfg }))

    // ======================================================================================
    // background
    // ======================================================================================
    Rectangle {
        anchors.fill:   parent
        gradient: Gradient {
            GradientStop { position: 0.0; color: MLTheme.depth ? MLTheme.barTop : String(MLTheme.panelHeader) }
            GradientStop { position: 1.0; color: MLTheme.depth ? MLTheme.barBottom : String(MLTheme.panelSolid) }
        }
        // v1.3.26 premium: brushed top highlight
        Rectangle {
            visible: MLTheme.depth
            anchors.top: parent.top; width: parent.width; height: 1
            gradient: Gradient {
                orientation: Gradient.Horizontal
                GradientStop { position: 0.0; color: "#00FFFFFF" }
                GradientStop { position: 0.3; color: "#1FFFFFFF" }
                GradientStop { position: 0.7; color: "#14FFFFFF" }
                GradientStop { position: 1.0; color: "#00FFFFFF" }
            }
        }
        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: MLTheme.depth ? MLTheme.barEdge : MLTheme.line }
        Rectangle { visible: control._cfg.rows === 2; y: control._rowH; width: parent.width; height: 1; color: MLTheme.line }
        // lit seam under the bar, brightest over the map
        Rectangle {
            anchors.bottom: parent.bottom
            x: parent.width * 0.18; width: parent.width * 0.64; height: 1
            gradient: Gradient {
                orientation: Gradient.Horizontal
                GradientStop { position: 0.0; color: "transparent" }
                GradientStop { position: 0.5; color: String(MLTheme.alpha(MLTheme.accent, MLTheme.depth ? 0.35 : 0.6)) }
                GradientStop { position: 1.0; color: "transparent" }
            }
        }
    }

    // ======================================================================================
    // row 1, left: brand · status · vehicles · fleet
    // ======================================================================================
    Row {
        id:     leftRow
        height: control._rowH

        // ---- brand / main menu -------------------------------------------
        Item {
            objectName: "mlbar_brand"
            width:  control._brandW(control._cfg)
            height: parent.height
            clip:   true
            Rectangle { anchors.right: parent.right; width: 1; height: parent.height; color: MLTheme.line }
            Rectangle { anchors.fill: parent; anchors.rightMargin: 1; color: brandMouse.containsMouse ? String(MLTheme.hover) : "transparent" }
            Row {
                anchors.left:           parent.left
                anchors.leftMargin:     20 * u
                anchors.verticalCenter: parent.verticalCenter
                spacing:                12 * u
                Image {
                    id:                 logo
                    anchors.verticalCenter: parent.verticalCenter
                    source:             "/MobilityLab/logo.svg"
                    sourceSize.height:  22 * u
                    fillMode:           Image.PreserveAspectFit
                }
                MLText {
                    visible:            control._cfg.brandText
                    anchors.verticalCenter: parent.verticalCenter
                    text:               "MOBILITY LAB"
                    elide:              Text.ElideNone
                    font.pixelSize:     13 * u
                    font.weight:        Font.DemiBold
                    font.letterSpacing: 2.3 * u
                }
            }
            // operating mode chip: SIM (cyan) / FIELD (red); amber and blinking when the fleet does not match
            Rectangle {
                id: modeChip
                readonly property bool   _g:       typeof mlGuard !== "undefined"
                readonly property bool   field:    _g && mlGuard.opMode === "field"
                readonly property bool   demo:     typeof mlDemo !== "undefined" && mlDemo.active
                readonly property bool   problem:  _g && mlGuard.opModeProblem !== ""
                readonly property color  tone:     demo ? MLTheme.demo : (problem ? MLTheme.caution : (field ? MLTheme.warning : String(MLTheme.accent)))
                z:      2
                anchors.right:          parent.right
                anchors.rightMargin:    16 * u
                anchors.verticalCenter: parent.verticalCenter
                width:  Math.ceil(tmChip.advanceWidth + modeText.text.length * 1.2 * u) + 16 * u
                height: 20 * u
                radius: 3 * u
                color:  Qt.rgba(tone.r, tone.g, tone.b, 0.14)
                border.color: tone
                visible: _g
                MLText {
                    id: modeText
                    anchors.centerIn: parent
                    text: modeChip.demo ? "DEMO" : (modeChip.field ? "FIELD" : "SIM")
                    elide: Text.ElideNone
                    color: modeChip.tone
                    font.family: MLTheme.mono
                    font.pixelSize: MLTheme.fsLabel
                    font.weight: Font.DemiBold
                    font.letterSpacing: 1.2 * u
                }
                MouseArea {
                    anchors.fill: parent
                    anchors.margins: -4 * u
                    cursorShape: Qt.PointingHandCursor
                    onClicked: MLState.demoOpen = !MLState.demoOpen
                }
                opacity: MLTheme.blinkOpacity(modeChip.problem && !modeChip.demo)
            }
            MouseArea {
                id:             brandMouse
                objectName:     "toolbar_qgcLogo"
                anchors.fill:   parent
                hoverEnabled:   true
                cursorShape:    Qt.PointingHandCursor
                onClicked:      mainWindow.showToolSelectDialog()
            }
        }

        // ---- v1.3.29 navigation tabs ---------------------------------------
        Item {
            objectName: "mlbar_nav"
            width:  control._navW(control._cfg)
            height: parent.height
            Rectangle { anchors.right: parent.right; width: 1; height: parent.height; color: MLTheme.line }
            MLNavTabs { id: navTabs; anchors.fill: parent; current: "fly"; mode: control._cfg.nav }
        }

        // ---- QGC main status + flight mode menu ---------------------------
        Item {
            id:     statusSeg
            objectName: "mlbar_status"
            // v1.3.41 QGC's main status + flight-mode menu are no longer shown: each vehicle tab carries its own
            // state, mode (menu) and messages. Kept (hidden) for QGC code that still reads them.
            visible: false
            width:  0
            height: parent.height
            Rectangle { anchors.right: parent.right; width: 1; height: parent.height; color: MLTheme.line }
            Rectangle { anchors.bottom: parent.bottom; width: parent.width - 1; height: 2 * u; color: control._mainStatusBGColor }
            RowLayout {
                id:                     statusRow
                anchors.left:           parent.left
                anchors.leftMargin:     12 * u
                height:                 parent.height
                spacing:                ScreenTools.defaultFontPixelWidth * 1.5
                MainStatusIndicator {
                    id:                 mainStatusIndicator
                    objectName:         "toolbar_mainStatusIndicator"
                    Layout.fillHeight:  true
                }
                QGCButton {
                    text:       qsTr("연결 끊기")
                    onClicked:  _activeVehicle.closeVehicle()
                    visible:    _activeVehicle && _communicationLost
                }
                FlightModeIndicator {
                    objectName:         "toolbar_flightModeIndicator"
                    Layout.fillHeight:  true
                    visible:            !!_activeVehicle
                }
            }
        }

        // ---- vehicle tabs (full / mid / small / tiny) -------------------------
        Repeater {
            model: control._cfg.tabs === "selector" ? null : control._vehicles

            Item {
                id: tab
                required property var object
                readonly property string variant: control._cfg.tabs
                readonly property bool _active: object === control._activeVehicle
                readonly property bool _lost:   object && object.vehicleLinkManager.communicationLost
                readonly property string _num:  ("0" + (object ? object.id : 0)).slice(-2)
                objectName: "mlbar_tab"
                width:  control._tabW[variant] || 0
                height: leftRow.height
                clip:   true
                Rectangle { anchors.fill: parent; color: tab._active ? String(MLTheme.hover) : (tabMouse.containsMouse ? String(MLTheme.tile) : "transparent") }
                Rectangle { anchors.right: parent.right; width: 1; height: parent.height; color: MLTheme.line }
                // the selected vehicle is the command target: accent underline in every form
                Rectangle { visible: tab._active; anchors.bottom: parent.bottom; width: parent.width; height: 3 * u; color: MLTheme.accent }
                // v1.3.41 vehicle colour stripe (same colour as on the map)
                Rectangle {
                    visible: tab.variant !== "tiny"
                    x: 6 * u; anchors.verticalCenter: parent.verticalCenter
                    width: 3 * u; height: parent.height - 18 * u; radius: 1.5 * u
                    color: tab.object ? MLTheme.vehicleColor(tab.object.id) : "transparent"
                }
                readonly property var _st: MLReadiness.stateOf(object)
                readonly property real _batt: object && object.batteries.count > 0 ? control._fv(object.batteries.get(0).percentRemaining) : NaN
                property int _msgRev: 0
                readonly property int _probs: { _msgRev; return object && typeof mlFcMsgs !== "undefined" ? mlFcMsgs.unreadProblems(object.id) : 0 }
                Connections {
                    target: typeof mlFcMsgs !== "undefined" ? mlFcMsgs : null
                    function onChanged(sysid) { if (tab.object && sysid === tab.object.id) tab._msgRev++ }
                }
                Column {
                    z:                      2       // the mode chip and the state line take their own clicks
                    visible:                tab.variant !== "tiny"
                    anchors.left:           parent.left
                    anchors.leftMargin:     16 * u
                    anchors.right:          parent.right
                    anchors.rightMargin:    8 * u
                    anchors.verticalCenter: parent.verticalCenter
                    spacing:                3 * u
                    // line 1: UAV nn · [mode ▾]
                    Row {
                        width: parent.width
                        spacing: 7 * u
                        Text {
                            id:             tabNum
                            anchors.verticalCenter: parent.verticalCenter
                            text:           "UAV " + tab._num
                            color:          tab._lost ? MLTheme.warning : (tab._active ? MLTheme.bright : MLTheme.label)
                            font.family:    MLTheme.mono
                            font.pixelSize: MLTheme.fsSmall
                            font.weight:    Font.DemiBold
                        }
                        Rectangle {
                            id: modeChip2
                            objectName: "mlbar_mode"
                            visible: !!tab.object && !tab._lost
                            anchors.verticalCenter: parent.verticalCenter
                            width: Math.min(mTxt.implicitWidth + 22 * u, parent.width - tabNum.implicitWidth - 8 * u)
                            height: 20 * u; radius: 10 * u
                            color: modeMa.containsMouse ? MLTheme.tile : "transparent"
                            border.color: MLTheme.alpha(tab._st.key === "flying" ? MLTheme.ok : MLTheme.label, 0.6)
                            MLText {
                                id: mTxt
                                anchors.verticalCenter: parent.verticalCenter; x: 8 * u
                                width: parent.width - 20 * u; elide: Text.ElideRight
                                text: tab.object ? tab.object.flightMode : ""
                                color: tab._st.key === "flying" ? MLTheme.ok : MLTheme.text
                                font.pixelSize: MLTheme.fsLabel
                            }
                            Text { anchors.right: parent.right; anchors.rightMargin: 6 * u; anchors.verticalCenter: parent.verticalCenter; text: "▾"; color: MLTheme.dim; font.pixelSize: 10 * u }
                            MouseArea {
                                id: modeMa; z: 3
                                anchors.fill: parent; anchors.margins: -3 * u
                                hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                onClicked: modeMenu.openFor(tab.object, modeChip2)
                            }
                        }
                    }
                    // line 2: ● state · alt · battery · messages
                    Item {
                        width: parent.width; height: 16 * u
                        Row {
                            id: stRow
                            anchors.verticalCenter: parent.verticalCenter
                            spacing: 6 * u
                            Rectangle { width: 7 * u; height: width; radius: width / 2; color: tab._st.tone; anchors.verticalCenter: parent.verticalCenter }
                            MLText {
                                id: stTxt
                                anchors.verticalCenter: parent.verticalCenter
                                text: tab._st.text; color: tab._st.key === "notready" || tab._st.key === "lost" ? MLTheme.warning : MLTheme.label
                                font.pixelSize: MLTheme.fsLabel
                            }
                            MLText {
                                visible: tab.variant === "full" && tab._st.key !== "lost" && !!tab.object && (tab.object.armed || tab.object.flying)
                                anchors.verticalCenter: parent.verticalCenter
                                text: { var a = tab.object ? control._fv(tab.object.altitudeRelative) : NaN; return isNaN(a) ? "" : a.toFixed(0) + " m" }
                                color: MLTheme.dim; font.pixelSize: MLTheme.fsLabel; font.family: MLTheme.mono
                            }
                            Row {
                                visible: !isNaN(tab._batt) && tab.variant !== "small" && tab._st.key !== "lost"
                                anchors.verticalCenter: parent.verticalCenter
                                spacing: 3 * u
                                Rectangle {
                                    anchors.verticalCenter: parent.verticalCenter
                                    width: 20 * u; height: 8 * u; radius: 2 * u; color: "transparent"; border.color: MLTheme.dim
                                    Rectangle {
                                        x: 1.5 * u; y: 1.5 * u; height: parent.height - 3 * u
                                        width: Math.max(0, (parent.width - 3 * u) * Math.min(100, Math.max(0, tab._batt)) / 100)
                                        radius: 1 * u
                                        color: tab._batt < 25 ? MLTheme.warning : (tab._batt < 40 ? MLTheme.caution : MLTheme.ok)
                                    }
                                }
                                MLText { anchors.verticalCenter: parent.verticalCenter; text: tab._batt.toFixed(0) + "%"; color: MLTheme.dim; font.pixelSize: MLTheme.fsLabel; font.family: MLTheme.mono }
                            }
                        }
                        Rectangle {
                            visible: tab._probs > 0 && tab.variant !== "small"
                            anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter
                            width: pTxt.implicitWidth + 10 * u; height: 15 * u; radius: 7.5 * u
                            color: MLTheme.alpha(MLTheme.warning, 0.18); border.color: MLTheme.alpha(MLTheme.warning, 0.6)
                            Text { id: pTxt; anchors.centerIn: parent; text: tab._probs; color: MLTheme.warning; font.pixelSize: MLTheme.fsLabel; font.family: MLTheme.mono; font.weight: Font.DemiBold }
                        }
                        MouseArea {
                            id: stMa; z: 3
                            objectName: "mlbar_state"
                            anchors.fill: parent
                            hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                            onClicked: vStatusPop.openFor(tab.object, tab)
                        }
                    }
                }
                // tiny: number and a state dot (green ready, cyan armed, red link lost)
                Row {
                    visible:          tab.variant === "tiny"
                    anchors.centerIn: parent
                    spacing:          5 * u
                    Rectangle {
                        anchors.verticalCenter: parent.verticalCenter
                        width: 8 * u; height: width; radius: width / 2
                        color: tab._lost ? MLTheme.warning : (tab.object && tab.object.armed ? MLTheme.accent : MLTheme.active)
                    }
                    Text {
                        text:           tab._num
                        color:          tab._lost ? MLTheme.warning : (tab._active ? MLTheme.accent : MLTheme.label)
                        font.family:    MLTheme.mono
                        font.pixelSize: MLTheme.fsBody
                        font.weight:    tab._active ? Font.DemiBold : Font.Normal
                    }
                }
                MouseArea {
                    id:             tabMouse
                    anchors.fill:   parent
                    hoverEnabled:   true
                    cursorShape:    Qt.PointingHandCursor
                    onClicked:      QGroundControl.multiVehicleManager.activeVehicle = tab.object
                }
                ToolTip.visible: tab.variant !== "full" && tabMouse.containsMouse && !modeMa.containsMouse && !stMa.containsMouse
                ToolTip.delay:   400
                ToolTip.text:    tab.object ? MLTheme.uavName(tab.object.id) + " · " + MLTheme.vehicleTypeName(tab.object) + "\n" + (tab._lost ? qsTr("통신 두절") : tab.object.flightMode + " · " + tab._st.text) + (tab._active ? "\n" + qsTr("선택됨 · 명령 대상") : "\n" + qsTr("누르면 명령 대상")) : ""
            }
        }

        // ---- vehicle selector (narrowest bars): the command target and a list of all vehicles ----
        Item {
            id: selector
            objectName: "mlbar_selector"
            visible: control._cfg.tabs === "selector" && control._nV > 0
            width:  visible ? (control._cfg.selNarrow ? control._selNarrowW : control._selW) : 0
            height: leftRow.height
            readonly property var v: control._activeVehicle
            readonly property bool _lost: v && v.vehicleLinkManager.communicationLost
            Rectangle { anchors.fill: parent; color: vehPop.opened ? String(MLTheme.hover) : (selMouse.containsMouse ? String(MLTheme.tile) : "transparent") }
            Rectangle { anchors.right: parent.right; width: 1; height: parent.height; color: MLTheme.line }
            Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 3 * u; color: MLTheme.accent }
            Column {
                anchors.left: parent.left; anchors.leftMargin: 12 * u
                anchors.right: parent.right; anchors.rightMargin: 8 * u
                anchors.verticalCenter: parent.verticalCenter
                spacing: 2 * u
                Row {
                    spacing: 6 * u
                    Text { text: selector.v ? "UAV " + ("0" + selector.v.id).slice(-2) : "—"; color: selector._lost ? MLTheme.warning : MLTheme.accent; font.family: MLTheme.mono; font.pixelSize: MLTheme.fsSmall; font.weight: Font.DemiBold }
                    Text { text: "▾"; color: MLTheme.dim; font.pixelSize: 12 * u; anchors.verticalCenter: parent.verticalCenter }
                    Rectangle {
                        anchors.verticalCenter: parent.verticalCenter
                        width: nTxt.implicitWidth + 10 * u; height: 16 * u; radius: 8 * u
                        color: MLTheme.tile; border.color: MLTheme.lineStrong
                        Text { id: nTxt; anchors.centerIn: parent; text: qsTr("%1대").arg(control._nV); color: MLTheme.label; font.pixelSize: MLTheme.fsLabel; font.family: MLTheme.sans }
                    }
                }
                Text {
                    visible: !control._cfg.selNarrow
                    width: parent.width
                    elide: Text.ElideRight
                    text: !selector.v ? "" : (selector._lost ? qsTr("통신 두절") : selector.v.flightMode)
                    color: selector._lost ? MLTheme.warning : MLTheme.dim
                    font.family: MLTheme.mono; font.pixelSize: MLTheme.fsLabel
                }
            }
            MouseArea { id: selMouse; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: vehPop.opened ? vehPop.close() : vehPop.open() }
            Popup {
                id: vehPop
                y: parent.height + 6 * u
                width: 300 * u
                padding: 6 * u
                closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
                background: Rectangle { color: MLTheme.panelSolid; radius: 10 * u; border.color: MLTheme.lineStrong }
                Column {
                    width: parent.width
                    spacing: 2 * u
                    Repeater {
                        model: control._vehicles
                        Rectangle {
                            required property var object
                            readonly property bool act: object === control._activeVehicle
                            readonly property bool lost: object && object.vehicleLinkManager.communicationLost
                            width: parent.width; height: 46 * u; radius: 7 * u
                            color: act ? MLTheme.alpha(MLTheme.accent, 0.14) : (vMa.containsMouse ? MLTheme.hover : "transparent")
                            border.color: act ? MLTheme.alpha(MLTheme.accent, 0.7) : "transparent"
                            Column {
                                x: 12 * u; anchors.verticalCenter: parent.verticalCenter; width: parent.width - 24 * u
                                MLText { width: parent.width; text: object ? MLTheme.uavName(object.id) + " · " + MLTheme.vehicleTypeName(object) + (act ? "  ✓ " + qsTr("명령 대상") : "") : ""; color: act ? MLTheme.accent : MLTheme.text; font.pixelSize: MLTheme.fsSmall; font.weight: act ? Font.DemiBold : Font.Normal }
                                MLText {
                                    width: parent.width
                                    text: {
                                        if (!object) return ""
                                        if (lost) return qsTr("통신 두절")
                                        var a = control._fv(object.altitudeRelative)
                                        return object.flightMode + " · " + (isNaN(a) ? "—" : a.toFixed(0) + " m") + (object.armed ? " · " + qsTr("시동") : "")
                                    }
                                    color: lost ? MLTheme.warning : MLTheme.dim; font.pixelSize: MLTheme.fsLabel
                                }
                            }
                            MouseArea { id: vMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: { QGroundControl.multiVehicleManager.activeVehicle = object; vehPop.close() } }
                        }
                    }
                }
            }
        }

        // example missions (v1.3.23: always available, also with one or no vehicle — view only until enough connect)
        Item {
            objectName: "mlbar_missions"
            visible:    control._cfg.fleet !== "menu" && control._cfg.missions !== false
            width:      control._missionsW(control._cfg)
            height:     leftRow.height
            Rectangle { anchors.fill: parent; color: MLState.missionTplOpen ? String(MLTheme.hover) : (missionsMouse.containsMouse ? String(MLTheme.tile) : "transparent") }
            Rectangle { anchors.right: parent.right; width: 1; height: parent.height; color: MLTheme.line }
            MLText { anchors.centerIn: parent; elide: Text.ElideNone; text: control._cfg.fleet === "short" ? qsTr("예시") : qsTr("예시 미션"); color: MLState.missionTplOpen ? MLTheme.accent : MLTheme.label; font.pixelSize: MLTheme.fsSmall }
            MouseArea { id: missionsMouse; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: MLState.missionTplOpen = !MLState.missionTplOpen }
        }
        // fleet commands (2+ vehicles)
        Item {
            objectName: "mlbar_fleet"
            visible:    control._fleetCmd && control._cfg.fleet !== "menu"
            width:      control._fleetW(control._cfg)
            height:     leftRow.height
            Rectangle { anchors.fill: parent; color: MLState.fleetOpen ? String(MLTheme.hover) : (fleetMouse.containsMouse ? String(MLTheme.tile) : "transparent") }
            Rectangle { anchors.right: parent.right; width: 1; height: parent.height; color: MLTheme.line }
            MLText { id: fleetText; anchors.centerIn: parent; elide: Text.ElideNone; text: control._cfg.fleet === "short" ? qsTr("편대") : qsTr("편대 명령"); color: MLState.fleetOpen ? MLTheme.accent : MLTheme.label; font.pixelSize: MLTheme.fsSmall }
            MouseArea { id: fleetMouse; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: MLState.fleetOpen = !MLState.fleetOpen }
        }
    }

    // ======================================================================================
    // guided action confirm (centre of row 1, or dropped to the top centre of the map)
    // ======================================================================================
    Item {
        id:             centerPanel
        anchors.left:   leftRow.right
        anchors.right:  rightRow.left
        height:         control._rowH
    }
    Rectangle {
        id:         confirmHost
        objectName: _shown ? "mlbar_confirm" : ""
        readonly property bool _fits:   centerPanel.width >= guidedActionConfirm.width + 24 * u
        readonly property bool _shown:  guidedActionConfirm.visible
        width:      guidedActionConfirm.width + (_fits ? 0 : 28 * u)
        height:     _fits ? control._rowH : 56 * u
        x:          _fits ? centerPanel.x + (centerPanel.width - width) / 2
                          : Math.max(control.dropMinX, Math.min(control.dropCenterX - width / 2, control.dropMaxX - width))
        y:          _fits ? 0 : control.dropTop
        z:          QGroundControl.zOrderTopMost
        radius:     _fits ? 0 : MLTheme.panelRadius
        color:      _shown && !_fits ? MLTheme.glassStrong : "transparent"
        border.color: _shown && !_fits ? String(MLTheme.alpha(MLTheme.caution, 0.55)) : "transparent"

        GuidedActionConfirm {
            id:                         guidedActionConfirm
            height:                     confirmHost._fits ? control._rowH : 44 * u
            anchors.centerIn:           parent
            guidedController:           control._guidedController
            guidedValueSlider:          control.guidedValueSlider
            messageDisplay:             guidedActionMessageDisplay
        }
    }

    // ======================================================================================
    // status cell: label over value; width from its own text (TextMetrics), so the plan above
    // can use it in either row without looking at the screen
    // ======================================================================================
    component StatusCell: Item {
        property string label
        property string value
        property string sub
        property string reserve             // widest usual value: the cell does not jump as digits change
        property color  valueColor: MLTheme.text
        property color  ledColor:   "transparent"
        readonly property bool _alarm: ledColor === MLTheme.warning || ledColor === MLTheme.caution
        TextMetrics { id: tmL; font.family: MLTheme.mono; font.pixelSize: MLTheme.fsLabel; font.letterSpacing: 0.9 * u; text: label }
        TextMetrics { id: tmV; font.family: MLTheme.mono; font.pixelSize: 17 * u; font.weight: Font.DemiBold; text: value }
        TextMetrics { id: tmR; font.family: MLTheme.mono; font.pixelSize: 17 * u; font.weight: Font.DemiBold; text: reserve }
        TextMetrics { id: tmS; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsLabel; text: sub }
        readonly property real contentW: Math.max(14 * u + tmL.advanceWidth + label.length * 0.9 * u, Math.max(tmV.advanceWidth, tmR.advanceWidth) + (sub !== "" ? 6 * u + tmS.advanceWidth : 0))
        readonly property real fitW: Math.ceil(Math.max(84 * u, contentW + 30 * u))
        objectName: "mlbar_cell"
        width:  fitW
        height: parent ? parent.height : 0
        clip:   true
        Rectangle { anchors.fill: parent; anchors.margins: 3 * u; radius: 6 * u; visible: _alarm; color: MLTheme.alpha(ledColor, 0.16); border.color: MLTheme.alpha(ledColor, 0.55) }
        Rectangle { anchors.right: parent.right; width: 1; height: parent.height; color: MLTheme.line }
        Column {
            x:                      16 * u
            anchors.verticalCenter: parent.verticalCenter
            spacing:                1 * u
            Row {
                spacing: 6 * u
                Rectangle { anchors.verticalCenter: parent.verticalCenter; width: 8 * u; height: 8 * u; radius: width / 2; color: ledColor; visible: ledColor.a > 0 }
                Text { text: label; color: MLTheme.dim; font.family: MLTheme.mono; font.pixelSize: MLTheme.fsLabel; font.letterSpacing: 0.9 * u }
            }
            // the sub text sits on the value line (a third line does not fit the bar height)
            Row {
                spacing: 6 * u
                Text { id: valueText; text: value; color: valueColor; font.family: MLTheme.mono; font.pixelSize: 17 * u; font.weight: Font.DemiBold }
                Text { text: sub; visible: sub !== ""; color: MLTheme.dim; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsLabel; anchors.baseline: valueText.baseline }
            }
        }
    }

    // values shared by both copies of the cells
    readonly property bool _has:   !!control._activeVehicle
    readonly property var  _bat:   _has && control._activeVehicle.batteries.count > 0 ? control._activeVehicle.batteries.get(0) : null
    readonly property real _pct:   _bat ? control._fv(_bat.percentRemaining) : NaN
    readonly property real _volt:  _bat ? control._fv(_bat.voltage) : NaN
    readonly property real _lock:  _has ? control._fv(control._activeVehicle.gps.lock) : NaN
    readonly property real _sats:  _has ? control._fv(control._activeVehicle.gps.count) : NaN
    readonly property real _hdop:  _has ? control._fv(control._activeVehicle.gps.hdop) : NaN
    readonly property real _rssi:  _has ? control._fv(control._activeVehicle.radioStatus.lrssi) : NaN
    readonly property var  _fw:    MLTheme.fwInfo(control._activeVehicle)
    readonly property string _mode: _has ? control._activeVehicle.flightMode : ""
    readonly property bool _ret:   /return|rtl|land|recovery|termination/i.test(_mode)
    readonly property bool _fcWarn: _has && (!_fw.ok || _fw.modeUnknown)
    readonly property string _fcText: !_has ? "—" : _fw.name + (_fw.known ? " " + _fw.version : "")

    component CellsGroup: Row {
        property alias modeCell: cm
        property alias linkCell: cl
        property alias gnssCell: cg
        property alias battCell: cb
        property alias fcCell:   cf
        // v1.3.2: the flight mode of the vehicle these values belong to (selected = command target)
        StatusCell {
            id: cm
            visible:    control._cfg.modeCell
            label:      control._has ? MLTheme.uavName(control._activeVehicle.id) + " · MODE" : "MODE"
            value:      !control._has ? "—" : (control._mode === "" ? "?" : control._mode)
            valueColor: !control._has ? MLTheme.text : (control._ret ? MLTheme.caution : (control._mode === "" || /unknown/i.test(control._mode) ? MLTheme.caution : MLTheme.bright))
            ledColor:   !control._has ? MLTheme.faint : (control._activeVehicle.armed ? (control._ret ? MLTheme.caution : MLTheme.active) : MLTheme.faint)
            sub:        control._has ? (control._activeVehicle.armed ? qsTr("시동") : qsTr("시동 꺼짐")) : ""
        }
        StatusCell {
            id: cl
            label:      "LINK"
            reserve:    "-000 dBm"
            value:      !control._has ? "—" : (control._communicationLost ? qsTr("두절") : (!isNaN(control._rssi) && control._rssi !== 0 ? control._rssi.toFixed(0) + " dBm" : "OK"))
            valueColor: control._communicationLost ? MLTheme.warning : MLTheme.text
            ledColor:   !control._has ? MLTheme.faint : (control._communicationLost ? MLTheme.warning : MLTheme.active)
        }
        StatusCell {
            id: cg
            label:      "GNSS"
            reserve:    "RTK FLT  00"
            value:      isNaN(control._lock) ? "—" : (control._lock >= 6 ? "RTK FIX" : (control._lock === 5 ? "RTK FLT" : (control._lock >= 3 ? "3D" : (control._lock === 2 ? "2D" : "NO FIX")))) + (isNaN(control._sats) ? "" : "  " + control._sats.toFixed(0))
            valueColor: !isNaN(control._lock) && control._lock < 3 ? MLTheme.warning : MLTheme.text
            ledColor:   isNaN(control._lock) ? MLTheme.faint : (control._lock < 3 ? MLTheme.warning : (!isNaN(control._hdop) && control._hdop > 2.5 ? MLTheme.caution : MLTheme.active))
        }
        StatusCell {
            id: cb
            label:      "BATT"
            reserve:    "100%  00.0V"
            value:      isNaN(control._pct) ? "—" : control._pct.toFixed(0) + "%" + (isNaN(control._volt) ? "" : "  " + control._volt.toFixed(1) + "V")
            valueColor: isNaN(control._pct) ? MLTheme.text : (control._pct < 15 ? MLTheme.warning : (control._pct < 30 ? MLTheme.caution : MLTheme.text))
            ledColor:   isNaN(control._pct) ? MLTheme.faint : (control._pct < 15 ? MLTheme.warning : (control._pct < 30 ? MLTheme.caution : MLTheme.active))
        }
        StatusCell {
            id: cf
            visible:    control._cfg.fc
            label:      "FC"
            value:      control._fcText
            valueColor: control._fcWarn ? MLTheme.caution : MLTheme.text
            ledColor:   !control._has ? MLTheme.faint : (control._fcWarn ? MLTheme.caution : MLTheme.active)
        }
    }

    component Clock: Item {
        property bool utc
        property bool date
        width:  clockRow.implicitWidth + 40 * u
        objectName: "mlbar_clock"
        Row {
            id:                     clockRow
            anchors.centerIn:       parent
            spacing:                22 * u
            Column {
                visible: parent.parent.utc
                anchors.verticalCenter: parent.verticalCenter
                MLText { text: "UTC"; elide: Text.ElideNone; color: MLTheme.dim; font.pixelSize: MLTheme.fsLabel; font.letterSpacing: 0.7 * u }
                Text { text: Qt.formatTime(new Date(clockTick.now.getTime() + clockTick.now.getTimezoneOffset() * 60000), "hh:mm:ss"); color: MLTheme.text; font.family: MLTheme.mono; font.pixelSize: MLTheme.fsBody }
            }
            Column {
                anchors.verticalCenter: parent.verticalCenter
                Text { anchors.right: parent.right; text: Qt.formatTime(clockTick.now, "hh:mm:ss"); color: MLTheme.bright; font.family: MLTheme.mono; font.pixelSize: 19 * u; font.weight: Font.Medium }
                Text { visible: parent.parent.parent.date; anchors.right: parent.right; text: Qt.formatDate(clockTick.now, "yyyy-MM-dd"); color: MLTheme.dim; font.family: MLTheme.mono; font.pixelSize: MLTheme.fsLabel }
            }
        }
    }
    QtObject {
        id: clockTick
        property date now: new Date()
    }
    Timer { interval: 1000; running: true; repeat: true; onTriggered: clockTick.now = new Date() }

    // ======================================================================================
    // row 1, right: mode switch · [cells · ] icons · 상세 · [clock]
    // ======================================================================================
    Row {
        id:             rightRow
        anchors.right:  parent.right
        height:         control._rowH

        // operating mode: STANDARD / ADVANCED / SHOWCASE
        Item {
            objectName: "mlbar_modeswitch"
            visible: control._cfg.ms
            width:  modeSwitch.implicitWidth + 20 * u
            height: parent.height
            Rectangle { anchors.right: parent.right; width: 1; height: parent.height; color: MLTheme.line }
            MLModeSwitch { id: modeSwitch; anchors.centerIn: parent; compact: control._cfg.msCompact }
        }

        CellsGroup {
            id: cells1
            visible: control._cfg.rows === 1 && control._cfg.cells !== false
            height: parent.height
        }

        // display: alerts · pre-flight check · [theme · layout · records · help · settings] or ⋯
        Item {
            objectName: "mlbar_icons"
            width:  viewRow.implicitWidth + 20 * u
            height: parent.height
            Rectangle { anchors.right: parent.right; width: 1; height: parent.height; color: MLTheme.line }
            Row {
                id: viewRow
                anchors.centerIn: parent
                spacing: 4 * u
                // v1.3.34 capture (PNG of this window, also on the clipboard) and screen recording (MP4)
                MLIconButton {
                    id:         capBtn
                    objectName: "mlbar_capture"
                    visible:    control._cap
                    size:       34 * u
                    glyph:      "📷"
                    tip:        qsTr("화면 캡처 — 이 창을 그림으로 저장 · 클립보드에도 복사 (F12)")
                    onClicked:  if (!mlCapture.screenshot(mainWindow)) capSaved.show("", false)
                }
                MLIconButton {
                    id:         recBtn
                    objectName: "mlbar_record"
                    visible:    control._cap
                    size:       34 * u
                    readonly property bool on: control._cap && mlCapture.recording
                    glyph:      on ? "■" : "⏺"
                    label:      on ? MLTheme.duration(mlCapture.elapsedSec) : ""
                    tone:       MLTheme.warning
                    checked:    on
                    tip:        on ? qsTr("녹화 중 — 눌러서 멈추고 저장 (Ctrl+F12)") : qsTr("화면 녹화 시작 — 이 창만 MP4로 저장 (Ctrl+F12)")
                    onClicked:  on ? mlCapture.stopRecording() : (mlCapture.startRecording(mainWindow) || capSaved.show("", false))
                    Rectangle {      // recording lamp
                        visible: recBtn.on
                        anchors.right: parent.right; anchors.top: parent.top; anchors.margins: 4 * u
                        width: 8 * u; height: width; radius: width / 2
                        color: MLTheme.warning
                        opacity: MLTheme.blinkOpacity(true, 0.3)
                    }
                }
                // alert centre: bell with the number of unacknowledged alerts, coloured by the worst
                MLIconButton {
                    id:         bell
                    readonly property var c: MLState.alertCenter
                    readonly property int n: c ? c.unacked : 0
                    readonly property int w: c ? c.worst : 0
                    size:       34 * u
                    glyph:      "🔔"
                    tip:        qsTr("통합 경고 센터")
                    checked:    alertPop.opened
                    tone:       w >= 3 ? MLTheme.warning : (w === 2 ? MLTheme.caution : MLTheme.accent)
                    onClicked:  alertPop.opened ? alertPop.close() : alertPop.open()
                    Rectangle {
                        visible:    bell.n > 0
                        anchors.right: parent.right; anchors.top: parent.top
                        anchors.rightMargin: -3 * u; anchors.topMargin: -3 * u
                        width:      Math.max(18 * u, cnt.implicitWidth + 8 * u); height: 18 * u; radius: 9 * u
                        color:      bell.w >= 3 ? MLTheme.warning : (bell.w === 2 ? MLTheme.caution : MLTheme.info)
                        Text { id: cnt; anchors.centerIn: parent; text: bell.n; color: "white"; font.family: MLTheme.mono; font.pixelSize: 11 * u; font.weight: Font.Bold }
                        opacity: MLTheme.blinkOpacity(bell.w >= 3 && bell.n > 0, 0.4)
                    }
                    Connections { target: MLState; function onAlertCenterRequested() { alertOpenLater.restart() } }
                    Timer { id: alertOpenLater; interval: 150; onTriggered: if (!alertPop.opened) alertPop.open() }   // after the view switch
                    MLAlertCenterPanel {
                        id: alertPop; y: parent.height + 10 * u
                        // right-aligned under the bell, kept inside the window (the bell moves with the bar layout)
                        onAboutToShow: x = Math.min(bell.width - width, control.width - 8 * u - bell.mapToItem(control, 0, 0).x - width)
                        onOpened: MLState.alertPanelOpen = true
                        onClosed: MLState.alertPanelOpen = false
                    }
                    Connections { target: MLState; function onAlertPanelOpenChanged() { if (MLState.alertPanelOpen && !alertPop.opened) alertPop.open(); else if (!MLState.alertPanelOpen && alertPop.opened) alertPop.close() } }
                }
                MLIconButton {
                    size:       34 * u
                    glyph:      "☑"
                    tip:        qsTr("비행 전 통합 점검")
                    checked:    MLState.preflightOpen
                    onClicked:  MLState.preflightOpen = !MLState.preflightOpen
                }
                MLIconButton {
                    visible:    MLState.isAdvanced && !control._cfg.collapsed
                    size:       34 * u
                    glyph:      MLTheme.day ? "☀" : "☾"
                    tip:        MLTheme.day ? qsTr("주간 테마 — 눌러서 야간으로") : qsTr("야간 테마 — 눌러서 주간으로")
                    onClicked:  MLTheme.setDay(!MLTheme.day)
                }
                MLIconButton {
                    visible:    MLState.isAdvanced && !control._cfg.collapsed
                    size:       34 * u
                    glyph:      "▦"
                    tip:        qsTr("화면 구성 · 레이아웃")
                    checked:    layoutMenu.opened
                    onClicked:  MLState.layoutMenuOpen = !MLState.layoutMenuOpen
                }
                MLIconButton {
                    visible:    !control._cfg.collapsed
                    size:       34 * u
                    glyph:      "☰"
                    tip:        qsTr("비행 기록 — 기록·분석 탭 (Ctrl+Shift+L)")
                    checked:    MLState.recordsOpen
                    onClicked:  { MLState.recordsOpen = false; MLState.navRequested("analyze", "") }
                }
                MLIconButton {
                    visible:    !control._cfg.collapsed
                    size:       34 * u
                    glyph:      "?"
                    tip:        qsTr("시작 안내 · 도움말 (Shift+F1)")
                    checked:    MLState.onboardingOpen
                    onClicked:  MLState.onboardingOpen = !MLState.onboardingOpen
                }
                MLIconButton {
                    visible:    !control._cfg.collapsed
                    size:       34 * u
                    objectName: "mlbar_search"
                    glyph:      "⌕"
                    tip:        qsTr("통합 검색 — 기능 · 설정 · 기체 설정 찾기 (Ctrl+K)")
                    checked:    MLState.paletteOpen
                    onClicked:  MLState.paletteOpen = !MLState.paletteOpen
                }
                // ⋯ : everything the bar had to give up, plus FC information when its cell is hidden
                MLIconButton {
                    id:         moreBtn
                    objectName: "mlbar_more"
                    visible:    control._cfg.collapsed
                    size:       34 * u
                    glyph:      "⋯"
                    tip:        qsTr("더 보기 — 기록 · 도움말 · 검색 · 설정") + (MLState.isAdvanced ? " · " + qsTr("테마 · 화면 구성 · 상세 표시기") : "")
                    checked:    morePop.opened
                    tone:       !control._cfg.fc && control._fcWarn ? MLTheme.caution : MLTheme.accent
                    onClicked:  morePop.opened ? morePop.close() : morePop.open()
                    Rectangle {
                        visible: !control._cfg.fc && control._fcWarn
                        anchors.right: parent.right; anchors.top: parent.top
                        width: 9 * u; height: width; radius: width / 2; color: MLTheme.caution
                    }
                }
            }
        }

        // QGC's own indicators (RTK, gimbal, remote ID, …) in a drop-down
        Item {
            objectName: "mlbar_detail"
            visible: MLState.isAdvanced && !control._cfg.collapsed
            width:  Math.ceil(tmMore.advanceWidth) + 28 * u
            height: parent.height
            Rectangle { anchors.fill: parent; color: control._indicatorsOpen ? MLTheme.panelRaised : (moreMouse.containsMouse ? String(MLTheme.tile) : "transparent") }
            Rectangle { anchors.right: parent.right; width: 1; height: parent.height; color: MLTheme.line }
            MLText { id: moreText; anchors.centerIn: parent; elide: Text.ElideNone; text: qsTr("상세 ▾"); color: control._indicatorsOpen ? MLTheme.accent : MLTheme.label; font.pixelSize: MLTheme.fsSmall }
            MouseArea { id: moreMouse; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: control._indicatorsOpen = !control._indicatorsOpen }
        }

        Clock {
            visible: control._cfg.rows === 1 && control._cfg.clock
            height:  parent.height
            utc:     control._cfg.utc
            date:    control._cfg.date
        }
    }

    // ======================================================================================
    // row 2 (narrow bars): MODE · LINK · GNSS · BATT · FC ............................ clock
    // ======================================================================================
    Item {
        id:      row2
        visible: control._cfg.rows === 2
        y:       control._rowH
        width:   control.width
        height:  control._row2H
        CellsGroup { id: cells2; height: parent.height }
        Clock {
            anchors.right: parent.right
            visible: control._cfg.clock
            height:  parent.height
            utc:     control._cfg.utc
            date:    control._cfg.date
        }
    }
    // cell widths for the plan (the first copy; both copies measure the same text)
    readonly property var cMode: cells1.modeCell
    readonly property var cLink: cells1.linkCell
    readonly property var cGnss: cells1.gnssCell
    readonly property var cBatt: cells1.battCell
    readonly property var cFc:   cells1.fcCell

    // ======================================================================================
    // ⋯ menu and the menus that used to hang under their buttons
    // ======================================================================================
    component MenuRow: Rectangle {
        property string glyph
        property string text
        property string hint
        property bool   on: false
        signal activated()
        width: parent ? parent.width : 0
        height: 40 * u
        radius: 7 * u
        color: on ? MLTheme.alpha(MLTheme.accent, 0.12) : (mrMa.containsMouse ? MLTheme.hover : "transparent")
        Text { id: mrG; x: 12 * u; width: 22 * u; anchors.verticalCenter: parent.verticalCenter; text: glyph; color: on ? MLTheme.accent : MLTheme.label; font.pixelSize: 16 * u; horizontalAlignment: Text.AlignHCenter }
        MLText { x: 44 * u; width: parent.width - 52 * u - (hintText.visible ? hintText.implicitWidth + 8 * u : 0); anchors.verticalCenter: parent.verticalCenter; text: parent.text; font.pixelSize: MLTheme.fsSmall; color: on ? MLTheme.accent : MLTheme.text }
        MLText { id: hintText; visible: hint !== ""; anchors.right: parent.right; anchors.rightMargin: 12 * u; anchors.verticalCenter: parent.verticalCenter; text: hint; elide: Text.ElideNone; color: MLTheme.faint; font.pixelSize: MLTheme.fsLabel }
        MouseArea { id: mrMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: parent.activated() }
    }
    Popup {
        id: morePop
        // parented to ⋯ so that pressing ⋯ again closes it instead of closing and reopening
        parent: moreBtn
        width: Math.min(320 * u, control.width - 16 * u)
        padding: 6 * u
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutsideParent
        onAboutToShow: {
            var p = moreBtn.mapToItem(control, 0, 0)
            x = control.width - 8 * u - p.x - width
            y = control.height - p.y + 6 * u
        }
        background: Rectangle { color: MLTheme.panelSolid; radius: 10 * u; border.color: MLTheme.lineStrong }
        Column {
            width: parent.width
            spacing: 2 * u
            // FC information whose cell the bar had to give up
            Rectangle {
                visible: !control._cfg.fc
                width: parent.width; height: 44 * u; radius: 7 * u
                color: control._fcWarn ? MLTheme.alpha(MLTheme.caution, 0.14) : MLTheme.tile
                Column {
                    x: 12 * u; anchors.verticalCenter: parent.verticalCenter; width: parent.width - 24 * u
                    Text { text: "FC"; color: MLTheme.dim; font.family: MLTheme.mono; font.pixelSize: MLTheme.fsLabel }
                    MLText { width: parent.width; text: control._fcText; color: control._fcWarn ? MLTheme.caution : MLTheme.text; font.family: MLTheme.mono; font.pixelSize: MLTheme.fsSmall }
                }
            }
            MenuRow { visible: !control._cfg.ms; glyph: "●"; text: "STANDARD · " + qsTr("기본 운용"); hint: "F1"; on: MLState.isStandard; onActivated: { MLState.setUiMode("standard"); morePop.close() } }
            MenuRow { visible: !control._cfg.ms; glyph: "●"; text: "ADVANCED · " + qsTr("전문 관제"); hint: "F2"; on: MLState.isAdvanced; onActivated: { MLState.setUiMode("advanced"); morePop.close() } }
            MenuRow { visible: control._cfg.fleet === "menu" || control._cfg.missions === false; glyph: "◇"; text: qsTr("예시 미션"); on: MLState.missionTplOpen; onActivated: { MLState.missionTplOpen = !MLState.missionTplOpen; morePop.close() } }
            MenuRow { visible: control._fleetCmd && control._cfg.fleet === "menu"; glyph: "⇶"; text: qsTr("편대 명령"); on: MLState.fleetOpen; onActivated: { MLState.fleetOpen = !MLState.fleetOpen; morePop.close() } }
            MenuRow { visible: MLState.isAdvanced; glyph: MLTheme.day ? "☀" : "☾"; text: MLTheme.day ? qsTr("주간 테마 — 눌러서 야간으로") : qsTr("야간 테마 — 눌러서 주간으로"); onActivated: MLTheme.setDay(!MLTheme.day) }
            MenuRow { visible: MLState.isAdvanced; glyph: "▦"; text: qsTr("화면 구성 · 레이아웃"); on: layoutMenu.opened; onActivated: { morePop.close(); MLState.layoutMenuOpen = true } }
            MenuRow { glyph: "☰"; text: qsTr("비행 기록"); hint: "Ctrl+Shift+L"; on: MLState.recordsOpen; onActivated: { morePop.close(); MLState.recordsOpen = false; MLState.navRequested("analyze", "") } }
            MenuRow { glyph: "?"; text: qsTr("시작 안내 · 도움말"); hint: "Shift+F1"; on: MLState.onboardingOpen; onActivated: { MLState.onboardingOpen = !MLState.onboardingOpen; morePop.close() } }
            MenuRow { glyph: "⌕"; text: qsTr("통합 검색"); hint: "Ctrl+K"; on: MLState.paletteOpen; onActivated: { morePop.close(); MLState.paletteOpen = true } }
            MenuRow { glyph: "⚙"; text: qsTr("설정"); hint: "Ctrl+,"; onActivated: { morePop.close(); MLState.openSettings("") } }
            MenuRow { visible: MLState.isAdvanced; glyph: "▾"; text: qsTr("상세 표시기 (RTK · 짐벌 · Remote ID …)"); on: control._indicatorsOpen; onActivated: { control._indicatorsOpen = !control._indicatorsOpen; morePop.close() } }
        }
    }
    MLLayoutMenu {
        id: layoutMenu
        parent: control
        y: control.height + 6 * u
        x: control.width - width - 8 * u
        onOpened: MLState.layoutMenuOpen = true
        onClosed: MLState.layoutMenuOpen = false
    }
    Connections { target: MLState; function onLayoutMenuOpenChanged() { if (MLState.layoutMenuOpen && !layoutMenu.opened) layoutMenu.open(); else if (!MLState.layoutMenuOpen && layoutMenu.opened) layoutMenu.close() } }

    // The guided action message display is outside the confirm control so it is not clipped
    Rectangle {
        id:                         guidedActionMessageDisplay
        y:                          confirmHost._fits ? control._rowH + _margins : confirmHost.y + confirmHost.height + _margins
        x:                          Math.max(control.dropMinX, Math.min(confirmHost.x + (confirmHost.width - width) / 2, (confirmHost._fits ? control.width : control.dropMaxX) - width))
        width:                      messageLabel.contentWidth + (_margins * 2)
        height:                     messageLabel.contentHeight + (_margins * 2)
        color:                      MLTheme.panel
        border.color:               MLTheme.lineStrong
        radius:                     ScreenTools.defaultBorderRadius
        visible:                    guidedActionConfirm.visible
        z:                          QGroundControl.zOrderTopMost

        QGCLabel {
            id:         messageLabel
            x:          _margins
            y:          _margins
            width:      ScreenTools.defaultFontPixelWidth * 30
            wrapMode:   Text.WordWrap
            text:       guidedActionConfirm.message
        }

        PropertyAnimation {
            id:         messageOpacityAnimation
            target:     guidedActionMessageDisplay
            property:   "opacity"
            from:       1
            to:         0
            duration:   500
        }

        Timer {
            id:             messageFadeTimer
            interval:       4000
            onTriggered:    messageOpacityAnimation.start()
        }
    }

    Rectangle {
        id:             indicatorDrop
        visible:        control._indicatorsOpen
        anchors.top:    control.bottom
        anchors.right:  control.right
        anchors.rightMargin: 8 * u
        width:          Math.min(flyViewIndicators.implicitWidth + 16 * u, control.width - 16 * u)
        height:         46 * u
        clip:           true
        color:          MLTheme.panelSolid
        border.color:   MLTheme.lineStrong
        z:              QGroundControl.zOrderTopMost
        FlyViewToolBarIndicators {
            id:             flyViewIndicators
            anchors.left:   parent.left
            anchors.leftMargin: 8 * u
            height:         parent.height
        }
    }

    ParameterDownloadProgress {
        width:  parent.width
        height: control._rowH
    }

    // v1.3.34: where the capture / recording went, for a few seconds (open the file or its folder)
    Connections {
        target: control._cap ? mlCapture : null
        function onSaved(path, video) { console.log("MLCAPTURE saved " + path); capSaved.show(path, video) }
        // v1.3.37: a recording that ends by itself says why (it used to just turn off)
        function onErrorChanged() { if (mlCapture.error !== "" && !mlCapture.recording) capSaved.show("", false) }
    }
    Popup {
        id: capSaved
        property string path: ""
        property bool video: false
        function show(p, v) { path = p; video = v; open(); capClose.restart() }
        parent: capBtn
        x: capBtn.width - width
        y: capBtn.height + 10 * u
        padding: 12 * u
        background: Rectangle { color: MLTheme.panelSolid; radius: MLTheme.panelRadius; border.color: capSaved.path === "" ? MLTheme.warning : MLTheme.lineStrong }
        Timer { id: capClose; interval: 7000; onTriggered: capSaved.close() }
        contentItem: Column {
            spacing: 8 * u
            MLText {
                text: capSaved.path === "" ? qsTr("저장하지 못했습니다") : (capSaved.video ? qsTr("녹화 저장됨") : qsTr("캡처 저장됨 · 클립보드에도 복사"))
                font.pixelSize: MLTheme.fsBody; font.weight: Font.DemiBold
                color: capSaved.path === "" ? MLTheme.warning : MLTheme.text
            }
            MLText {
                width: Math.min(implicitWidth, 420 * u); elide: Text.ElideMiddle
                text: capSaved.path !== "" ? capSaved.path : (control._cap ? mlCapture.error : "")
                font.pixelSize: MLTheme.fsSmall; color: MLTheme.dim
            }
            Row {
                visible: capSaved.path !== ""
                spacing: 6 * u
                MLIconButton { size: 28 * u; label: qsTr("열기"); onClicked: { mlCapture.openFile(capSaved.path); capSaved.close() } }
                MLIconButton { size: 28 * u; label: qsTr("폴더 열기"); onClicked: { mlCapture.openFolder(); capSaved.close() } }
            }
        }
    }
}
