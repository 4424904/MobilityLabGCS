import QtQuick
import QtQuick.Controls

import QGroundControl
import QGroundControl.Controls

// Bottom command bar of the console (full width).
//
//   ━━ ━━ ━━ ━━ ──   │ [일시정지][복귀 RTL][착륙][목표 조정] │ 안내 │      [엔진 비상정지 HOLD 2s]
//   연결 준비 시동 비행 착륙
//   다음 할 일 …
//
// The phase strip shows where the flight is; the buttons change with it
// (ground: 시동/이륙/미션 시작, air: 일시정지 or 미션 재개/복귀/착륙/목표 조정),
// using QGC's own rules for when each is allowed. Every command needs two
// presses (MLCommandButton); takeoff then opens QGC's altitude slider. The
// emergency button needs a 2 s hold: engine kill on aircraft that report an
// engine (EFI), otherwise QGC's motor emergency stop.
Rectangle {
    id: root

    property real leftWidth:    460 * MLTheme.u
    property real rightWidth:   440 * MLTheme.u

    readonly property var  _vehicle:    QGroundControl.multiVehicleManager.activeVehicle
    readonly property var  _guided:     globals.guidedControllerFlyView
    readonly property var  _t:          typeof mlTandem !== "undefined" ? mlTandem : null
    readonly property bool _connected:  !!_vehicle
    readonly property bool _commLost:   _connected && _vehicle.vehicleLinkManager.communicationLost
    readonly property bool _armed:      _connected && _vehicle.armed
    readonly property bool _flying:     _connected && _vehicle.flying
    readonly property bool _hasEngine:  !!_t && _t.seenKeys["eng.rpm"] === true
    readonly property string _mode:     _connected ? String(_vehicle.flightMode) : ""
    readonly property bool _landing:    _flying && /land|착륙|rtl|return|복귀/i.test(_mode)
    readonly property real u:           MLTheme.u

    readonly property int  _mavCmdDoEngineControl:  223     // MAV_CMD_DO_ENGINE_CONTROL
    readonly property int  _autopilotCompId:        1       // MAV_COMP_ID_AUTOPILOT1

    // 0 연결, 1 준비, 2 무장, 3 비행, 4 착륙
    readonly property int _phase: !_connected ? 0 : (!_armed ? 1 : (!_flying ? 2 : (_landing ? 4 : 3)))

    // Send a guided action straight away (the two-press button is the confirmation)
    function execute(action) {
        if (!_guided || !_vehicle) return
        _guided.executeAction(action, null, 0, false)
    }

    function show(flagName) {
        return _connected && !_commLost && !!_guided && !!_guided[flagName]
    }

    function reason(defaultText) {
        if (!_connected) return qsTr("기체가 연결되지 않았습니다")
        if (_commLost)   return qsTr("통신 두절 상태에서는 명령을 보낼 수 없습니다")
        return defaultText
    }

    function nextStep() {
        if (!_connected)    return qsTr("기체 연결을 기다리는 중 · 통신 링크를 확인하세요")
        if (_commLost)      return qsTr("통신 두절 · 기체 Failsafe 동작을 확인하세요")
        if (!_armed)        return show("showArm") ? qsTr("비행 전 점검을 마치면 시동을 거세요")
                                                   : qsTr("시동 불가 · 위쪽 상태 표시줄의 점검 항목을 확인하세요")
        // v1.3.9+: the FC switches the motors off by itself when the vehicle sits armed on the ground
        // (PX4 COM_DISARM_PRFLT, about 10 s; the demo 15 s) — say so, it looked like arming failed
        if (!_flying)       return qsTr("시동 걸림 · 곧 이륙하거나 미션을 시작하세요 — 지상에서 오래 두면 FC가 자동으로 시동을 끕니다(약 10초)")
        if (_landing)       return qsTr("%1 · 착지 후 시동 끄기를 확인하세요").arg(_mode)
        return qsTr("비행 중 · %1").arg(_mode)
    }

    color:          MLTheme.panelSolid
    implicitHeight: 84 * u

    // ---- v1.3.3 layout by width budget -------------------------------------------------------
    // Widths come from the fonts (TextMetrics / the buttons' own fullWidth / compactWidth), never from
    // what is on screen. Given up in this order when the bar is narrow: the "other vehicles" hint, a
    // narrower phase block, compact buttons, the vehicle type / mode in the target box, a narrower
    // emergency-stop block, and finally the phase block. The command target and the emergency stop
    // are always shown in full.
    TextMetrics { id: tmTgtLabel; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsLabel; font.letterSpacing: 0.6 * u; text: qsTr("명령 대상") }
    TextMetrics { id: tmTgtName;  font.family: MLTheme.mono; font.pixelSize: MLTheme.fsTitle; font.weight: Font.DemiBold; text: root._connected ? MLTheme.uavName(root._vehicle.id) : "" }
    TextMetrics { id: tmTgtType;  font.family: MLTheme.sans; font.pixelSize: MLTheme.fsSmall; text: root._connected ? MLTheme.vehicleTypeName(root._vehicle) + " · " + root._mode : "" }
    TextMetrics { id: tmTgtHint;  font.family: MLTheme.sans; font.pixelSize: MLTheme.fsLabel; text: qsTr("다른 기체: 위쪽 탭 · Ctrl+Tab") }
    // the five phase names side by side (English names are longer)
    readonly property var _phases: [ qsTr("연결"), qsTr("준비"), qsTr("시동"), qsTr("비행"), qsTr("착륙") ]
    TextMetrics { id: tmP0; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsLabel; font.weight: Font.DemiBold; font.letterSpacing: 0.7 * u; text: root._phases[0] }
    TextMetrics { id: tmP1; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsLabel; font.weight: Font.DemiBold; font.letterSpacing: 0.7 * u; text: root._phases[1] }
    TextMetrics { id: tmP2; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsLabel; font.weight: Font.DemiBold; font.letterSpacing: 0.7 * u; text: root._phases[2] }
    TextMetrics { id: tmP3; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsLabel; font.weight: Font.DemiBold; font.letterSpacing: 0.7 * u; text: root._phases[3] }
    TextMetrics { id: tmP4; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsLabel; font.weight: Font.DemiBold; font.letterSpacing: 0.7 * u; text: root._phases[4] }
    readonly property real _phaseMin: Math.ceil(40 * u + 16 * u + 5 * (Math.max(tmP0.advanceWidth + root._phases[0].length * 0.7 * u, tmP1.advanceWidth + root._phases[1].length * 0.7 * u, tmP2.advanceWidth + root._phases[2].length * 0.7 * u, tmP3.advanceWidth + root._phases[3].length * 0.7 * u, tmP4.advanceWidth + root._phases[4].length * 0.7 * u) + 4 * u))
    readonly property var _btns: [bArm, bTakeoff, bStart, bContinue, bPause, bRtl, bLand, bSetpoint]
    function _btnsW(compact) {
        var w = 0, n = 0
        for (var i = 0; i < _btns.length; i++) if (_btns[i] && _btns[i].visible) { w += compact ? _btns[i].compactWidth : _btns[i].fullWidth; n++ }
        return w + Math.max(0, n - 1) * 10 * u
    }
    function _tgtW(c) {
        if (!_connected) return 0
        var main = c.tgtType ? Math.max(tmTgtLabel.advanceWidth + qsTr("명령 대상").length * 0.6 * u, tmTgtName.advanceWidth + 8 * u + tmTgtType.advanceWidth) : Math.max(tmTgtLabel.advanceWidth + qsTr("명령 대상").length * 0.6 * u, tmTgtName.advanceWidth)
        return Math.ceil(16 * u + main + (c.tgtHint && QGroundControl.multiVehicleManager.vehicles.count > 1 ? 12 * u + tmTgtHint.advanceWidth : 0) + 16 * u)
    }
    function _need(c) { return (c.phase ? c.phaseW : 0) + 20 * u + _btnsW(c.btnCompact) + 20 * u + _tgtW(c) + 20 * u + c.killW + 4 * u }
    function _solve() {
        var c = { phase: true, phaseW: Math.max(leftWidth, _phaseMin), btnCompact: false, tgtType: true, tgtHint: true, killW: rightWidth, level: 0 }
        var steps = [ { tgtHint: false }, { phaseW: Math.min(leftWidth, Math.max(250 * u, _phaseMin)) }, { btnCompact: true }, { tgtType: false },
                      { killW: Math.min(rightWidth, 230 * u) }, { phase: false } ]
        for (var i = 0; i <= steps.length; i++) {
            if (i > 0) { for (var k in steps[i - 1]) c[k] = steps[i - 1][k]; c.level = i }
            if (_need(c) <= width) return c
        }
        c.overflow = true
        return c
    }
    readonly property var _cfg: _solve()
    on_CfgChanged: if (typeof mlLayoutTest !== "undefined" && mlLayoutTest)
                       console.log("MLLAYOUT cmdbar " + JSON.stringify({ w: Math.round(width), cfg: _cfg }))

    Rectangle { anchors.top: parent.top; width: parent.width; height: 1; color: MLTheme.line }

    // ---- phase strip + next step -------------------------------------------
    Item {
        id:     phaseBlock
        objectName: "mlpanel_cmd_phase"
        visible: root._cfg.phase
        width:  visible ? root._cfg.phaseW : 0
        height: parent.height
        clip:   true
        Rectangle { anchors.right: parent.right; width: 1; height: parent.height; color: MLTheme.line }
        Column {
            anchors.left:           parent.left
            anchors.right:          parent.right
            anchors.margins:        20 * u
            anchors.verticalCenter: parent.verticalCenter
            spacing:                8 * u
            Row {
                width:      parent.width
                spacing:    4 * u
                Repeater {
                    model: root._phases
                    Column {
                        width:      (parent.width - 16 * u) / 5
                        spacing:    6 * u
                        Rectangle {
                            width:  parent.width
                            height: 3 * u
                            color:  index < root._phase ? String(MLTheme.faint) : (index === root._phase ? (root._commLost ? MLTheme.warning : MLTheme.accent) : String(MLTheme.line))
                        }
                        MLText {
                            width:              parent.width
                            text:               modelData
                            color:              index === root._phase ? MLTheme.bright : (index < root._phase ? MLTheme.dim : MLTheme.faint)
                            font.pixelSize:     MLTheme.fsLabel
                            font.letterSpacing: 0.7 * u
                            font.weight:        index === root._phase ? Font.DemiBold : Font.Normal
                        }
                    }
                }
            }
            MLText {
                width:          parent.width
                text:           root.nextStep()
                color:          root._commLost ? MLTheme.warning : String(MLTheme.accent)
                font.pixelSize: MLTheme.fsSmall
            }
        }
    }

    // ---- commands ------------------------------------------------------------
    Row {
        id:                     buttons
        objectName:             "mlpanel_cmd_buttons"
        anchors.left:           phaseBlock.right
        anchors.leftMargin:     20 * u
        anchors.verticalCenter: parent.verticalCenter
        spacing:                10 * u

        // --- on the ground ---
        MLCommandButton {
            id:             bArm
            compact:        root._cfg.btnCompact
            width:          root._cfg.btnCompact ? compactWidth : fullWidth
            visible:        !root._flying
            text:           root._armed ? qsTr("시동 끄기") : qsTr("시동 걸기")
            subText:        root._armed ? "DISARM" : "ARM"
            tone:           root._armed ? "caution" : "normal"
            available:      root.show("showArm") || root.show("showDisarm")
            disabledReason: root.reason(qsTr("시동 조건 미충족 · 상단 상태 표시 확인"))
            onClicked:      root.execute(root._armed ? root._guided.actionDisarm : root._guided.actionArm)
        }
        MLCommandButton {
            id:             bTakeoff
            compact:        root._cfg.btnCompact
            width:          root._cfg.btnCompact ? compactWidth : fullWidth
            visible:        !root._flying
            text:           qsTr("이륙")
            // v1.3.9: the two presses of this button are the confirmation, like 시동·미션 시작 — it no
            // longer opens a second hold-to-confirm bar at the top that had to be found and held. Height
            // is the FC's own takeoff height (PX4 MIS_TAKEOFF_ALT, ArduPilot's minimum); 목표 조정 changes it.
            readonly property real _tkAlt: root._vehicle ? root._vehicle.minimumTakeoffAltitudeMeters() : 0
            subText:        _tkAlt > 0 ? "TAKEOFF · " + _tkAlt.toFixed(1) + " m" : "TAKEOFF"
            tone:           "go"
            available:      root.show("showTakeoff")
            disabledReason: root.reason(qsTr("이륙 조건 미충족"))
            onClicked: {
                if (!root._guided || !root._vehicle) return
                root._guided.executeAction(root._guided.actionTakeoff, null,
                                           QGroundControl.unitsConversion.metersToAppSettingsVerticalDistanceUnits(_tkAlt), false)
            }
        }
        MLCommandButton {
            id:             bStart
            compact:        root._cfg.btnCompact
            width:          root._cfg.btnCompact ? compactWidth : fullWidth
            visible:        !root._flying
            text:           qsTr("미션 시작")
            subText:        "START"
            tone:           "go"
            available:      root.show("showStartMission")
            disabledReason: root.reason(qsTr("업로드된 미션이 없거나 시작 조건 미충족"))
            onClicked:      root.execute(root._guided.actionStartMission)
        }

        // --- in the air ---
        MLCommandButton {
            id:             bContinue
            compact:        root._cfg.btnCompact
            width:          root._cfg.btnCompact ? compactWidth : fullWidth
            visible:        root._flying && root.show("showContinueMission")
            text:           qsTr("미션 재개")
            subText:        "CONTINUE"
            tone:           "go"
            onClicked:      root.execute(root._guided.actionContinueMission)
        }
        MLCommandButton {
            id:             bPause
            compact:        root._cfg.btnCompact
            width:          root._cfg.btnCompact ? compactWidth : fullWidth
            visible:        root._flying && !root.show("showContinueMission")
            text:           qsTr("일시정지")
            subText:        "PAUSE"
            tone:           "caution"
            available:      root.show("showPause")
            disabledReason: root.reason(qsTr("이미 정지 상태이거나 지원하지 않습니다"))
            onClicked:      if (root._vehicle) root._vehicle.pauseVehicle()
        }
        MLCommandButton {
            id:             bRtl
            compact:        root._cfg.btnCompact
            width:          root._cfg.btnCompact ? compactWidth : fullWidth
            visible:        root._flying
            text:           qsTr("복귀")
            subText:        "RTL"
            available:      root.show("showRTL")
            disabledReason: root.reason(qsTr("이미 복귀 중입니다"))
            onClicked:      root.execute(root._guided.actionRTL)
        }
        MLCommandButton {
            id:             bLand
            compact:        root._cfg.btnCompact
            width:          root._cfg.btnCompact ? compactWidth : fullWidth
            visible:        root._flying
            text:           qsTr("착륙")
            subText:        "LAND"
            available:      root.show("showLand")
            disabledReason: root.reason(qsTr("이미 착륙 중입니다"))
            onClicked:      root.execute(root._guided.actionLand)
        }
        MLCommandButton {
            id:             bSetpoint
            compact:        root._cfg.btnCompact
            width:          root._cfg.btnCompact ? compactWidth : fullWidth
            visible:        root._flying
            twoStep:        false
            text:           qsTr("목표 조정")
            subText:        "ALT · SPD · HDG"
            tone:           "active"
            selected:       MLState.setpointsOpen
            available:      root._connected && !root._commLost
            disabledReason: root.reason("")
            onClicked:      MLState.setpointsOpen = !MLState.setpointsOpen
        }
    }

    // command target: which aircraft the buttons act on (v1.1 — no confusion with several vehicles)
    Item {
        id:                     tgtHost
        anchors.left:           buttons.right
        anchors.leftMargin:     20 * u
        anchors.right:          killBlock.left
        anchors.rightMargin:    20 * u
        anchors.top:            parent.top
        anchors.bottom:         parent.bottom
        readonly property int  _n:      QGroundControl.multiVehicleManager.vehicles.count
        readonly property color _vc:    root._connected ? MLTheme.vehicleColor(root._vehicle.id) : MLTheme.faint
        Rectangle {
            id: target
            objectName: "mlpanel_cmd_target"
            visible: root._connected
            anchors.verticalCenter: parent.verticalCenter
            width: Math.min(parent.width, root._tgtW(root._cfg))
            clip: true
            height: 56 * u
            radius: 8 * u
            color: parent._n > 1 ? MLTheme.alpha(parent._vc, 0.12) : "transparent"
            border.color: parent._n > 1 ? MLTheme.alpha(parent._vc, 0.85) : MLTheme.line
            border.width: parent._n > 1 ? 2 : 1
            Rectangle { x: 0; width: 5 * u; height: parent.height; radius: 2 * u; color: tgtHost._vc }
            Row {
                id: tgtRow
                x: 16 * u; anchors.verticalCenter: parent.verticalCenter
                spacing: 12 * u
                Column {
                    anchors.verticalCenter: parent.verticalCenter
                    MLText { text: qsTr("명령 대상"); elide: Text.ElideNone; color: MLTheme.dim; font.pixelSize: MLTheme.fsLabel; font.letterSpacing: 0.6 * u }
                    Row {
                        spacing: 8 * u
                        Text { text: root._connected ? MLTheme.uavName(root._vehicle.id) : ""; color: tgtHost._vc; font.family: MLTheme.mono; font.pixelSize: MLTheme.fsTitle; font.weight: Font.DemiBold }
                        MLText { visible: root._cfg.tgtType; anchors.verticalCenter: parent.verticalCenter; elide: Text.ElideNone; text: root._connected ? MLTheme.vehicleTypeName(root._vehicle) + " · " + root._mode : ""; color: MLTheme.label; font.pixelSize: MLTheme.fsSmall }
                    }
                }
                MLText {
                    anchors.verticalCenter: parent.verticalCenter
                    visible: tgtHost._n > 1 && root._cfg.tgtHint
                    elide: Text.ElideNone
                    text: qsTr("다른 기체: 위쪽 탭 · Ctrl+Tab")
                    color: MLTheme.dim; font.pixelSize: MLTheme.fsLabel
                }
            }
        }
        MLText {
            anchors.left: target.visible ? target.right : parent.left
            anchors.leftMargin: target.visible ? 16 * u : 0
            anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter
            // only where there is room for it (two lines at most)
            visible: width >= 150 * u
            maximumLineCount: 2
            text: qsTr("명령은 두 번 눌러 실행 · 비상정지는 2초 누름")
            wrapMode: Text.WordWrap
            color: MLTheme.faint
            font.pixelSize: MLTheme.fsLabel
            font.letterSpacing: 0.5 * u
        }
    }

    // ---- emergency stop ------------------------------------------------------
    Item {
        id:             killBlock
        objectName:     "mlpanel_cmd_kill"
        anchors.right:  parent.right
        width:          root._cfg.killW
        height:         parent.height
        // v1.3.26 guarded look (premium): a brushed plate with a hazard band around the emergency stop key
        Rectangle {
            visible:        MLTheme.depth && killBtn.available
            anchors.fill:   killBtn
            anchors.margins: -7 * u
            radius:         14 * u
            gradient: Gradient {
                GradientStop { position: 0.0; color: "#6B7078" }
                GradientStop { position: 0.5; color: "#3E4248" }
                GradientStop { position: 1.0; color: "#2A2D32" }
            }
            border.color: "#80000000"
            Rectangle { x: 10 * u; width: parent.width - 20 * u; y: 1; height: 1; color: "#40FFFFFF" }
        }
        Canvas {
            visible:        MLTheme.depth && killBtn.available
            anchors.fill:   killBtn
            anchors.margins: -3.5 * u
            onPaint: {
                var c = getContext("2d"), w = width, h = height, r = 11 * u
                c.reset(); c.save()
                c.beginPath(); c.roundedRect(0, 0, w, h, r, r); c.clip()
                c.fillStyle = "#17130C"; c.fillRect(0, 0, w, h)
                c.fillStyle = "#D2A157"
                var p = 12 * u
                for (var x = -h; x < w + h; x += p) { c.beginPath(); c.moveTo(x, h); c.lineTo(x + h, 0); c.lineTo(x + h + p / 2, 0); c.lineTo(x + p / 2, h); c.closePath(); c.fill() }
                c.restore()
            }
            onWidthChanged: requestPaint(); onHeightChanged: requestPaint(); onVisibleChanged: requestPaint()
        }
        MLHoldButton {
            id:                     killBtn
            anchors.right:          parent.right
            anchors.rightMargin:    20 * u
            anchors.verticalCenter: parent.verticalCenter
            width:                  Math.min(220 * u, parent.width - 40 * u)
            text:           root._hasEngine ? qsTr("엔진 비상정지") : qsTr("비상 정지")
            available:      root._connected && !root._commLost && (root._hasEngine || root._armed)
            disabledReason: root.reason(root._hasEngine ? "" : qsTr("시동이 걸린 상태에서만 사용합니다"))
            tooltipText:    root._hasEngine ? qsTr("엔진을 즉시 정지합니다 (MAV_CMD_DO_ENGINE_CONTROL).")
                                            : qsTr("모터를 즉시 정지합니다. 비행 중이면 추락합니다.")
            onActivated: {
                if (!root._vehicle) return
                MLState.command(root._hasEngine ? qsTr("엔진 비상정지") : qsTr("비상 정지"))
                if (root._hasEngine) {
                    root._vehicle.sendCommand(root._autopilotCompId, root._mavCmdDoEngineControl, true, 0, 0, 0, 0, 0, 0, 0)
                } else {
                    root._vehicle.emergencyStop()
                }
            }
        }
    }

    MLPanelChrome { radius: root.radius }
}
