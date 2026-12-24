import QtQuick
import QtQuick.Controls

import QGroundControl

// STANDARD mode, left panel "비행 준비": everything a first-time operator needs, in order.
//   1. connection   — what the GCS is listening on, every vehicle it found and its link state
//   2. readiness    — per vehicle GO / 확인 필요 / 비행 불가 with the reasons in plain words
//   3. key numbers  — of the selected (command target) vehicle: altitude, speed, battery, home
//   4. next steps   — pre-flight check, mission planning, practice in the demo
// v1.3.22 비행 집중 (MLState.flightFocusActive): while flying, only the flight-relevant numbers of every
// vehicle and the health items that are not normal; connection help and next steps step aside.
// The readiness values are the integrated pre-flight check (MLReadiness), nothing new is computed.
Item {
    id: root
    readonly property real u:       MLTheme.u
    readonly property var  _vs:     QGroundControl.multiVehicleManager.vehicles
    readonly property var  _active: QGroundControl.multiVehicleManager.activeVehicle
    readonly property bool _g:      typeof mlGuard !== "undefined"
    readonly property bool _demo:   typeof mlDemo !== "undefined" && mlDemo.active
    readonly property bool inFocus: MLState.flightFocusActive
    property int _tick: 0
    Timer { interval: 1000; running: root.visible; repeat: true; onTriggered: root._tick++ }

    function fv(f) { return MLReadiness.fv(f) }
    function sum(v) { _tick; return MLReadiness.summary(v, _g ? mlGuard.preflight : [], _g ? mlGuard.missionCheck : ({}), _g) }

    // v1.3.33 laptop flight screen: the selected vehicle's instrument stays at the bottom of the panel in flight focus
    // the cards come first: when an alarm makes them taller than the room left, the instrument steps aside
    // (it stays on the 비행 계기 tab) rather than pushing a card out of sight
    // instrument height: its own aspect, at most ~36 % of the panel, and only what the cards leave free (≥ 150 px)
    readonly property real _pfdH: Math.min((width - 12 * u) * 400 / 460, height * 0.36, height - col.implicitHeight - 24 * u - 30 * u)
    readonly property bool _pfdOn: inFocus && !!_active && _pfdH >= 150 * u
    Flickable {
        anchors.left:   parent.left
        anchors.right:  parent.right
        anchors.top:    parent.top
        anchors.bottom: root._pfdOn ? pfdBox.top : parent.bottom
        contentHeight:  col.implicitHeight + 24 * u
        clip:           true
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

        Column {
            id:      col
            x:       14 * u
            y:       12 * u
            width:   root.width - 28 * u
            spacing: (root.inFocus ? 8 : 14) * u

            // ---- v1.3.22 flight focus header ---------------------------------------------------
            Item {
                visible: MLState.anyFlying && MLState.flightFocus && MLState.isStandard
                width: parent.width; height: 30 * u
                MLText {
                    anchors.verticalCenter: parent.verticalCenter
                    text: root.inFocus ? qsTr("비행 중 · 필요한 정보만") : qsTr("비행 중 · 전체 보기")
                    font.pixelSize: MLTheme.fsBody; font.weight: Font.DemiBold; color: MLTheme.active
                }
                MLIconButton {
                    anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter
                    size: 28 * u; label: root.inFocus ? qsTr("전체 보기") : qsTr("비행 집중으로")
                    onClicked: MLState.focusOverride = root.inFocus
                }
            }
            // ---- 1. connection ------------------------------------------------------------
            MLSectionTitle { text: qsTr("1  기체 연결"); width: parent.width; visible: !root.inFocus }
            // v1.3.24 연결 관리: the open links and the vehicles on each, [끊기] (two presses, not while a vehicle on
            // that link flies), [+ 연결 추가] (USB / modem ports, also when vehicles are already connected)
            Column {
                id: linkMgr
                readonly property bool _sys: typeof mlSystem !== "undefined" && mlSystem !== null && !!mlSystem.activeLinks
                property var links: []
                property var ac: ({ pixhawk: true, sik: true, udp: true })
                property bool addOpen: false
                property string note: ""
                visible: !root.inFocus && _sys
                width: parent.width
                spacing: 6 * u
                function refresh() { if (_sys) { links = mlSystem.activeLinks(); ac = mlSystem.autoConnectState() } }
                Timer { interval: 2000; repeat: true; triggeredOnStart: true; running: linkMgr.visible; onTriggered: linkMgr.refresh() }
                function typeName(t) { return t === "udp" ? qsTr("UDP · 와이파이") : t === "serial" ? qsTr("USB·모뎀") : t === "tcp" ? "TCP" : qsTr("기타") }
                function flyingOn(ids) {
                    for (var i = 0; i < ids.length; i++) { var v = QGroundControl.multiVehicleManager.getVehicleById(ids[i]); if (v && (v.flying || v.armed)) return true }
                    return false
                }
                Repeater {
                    model: linkMgr.links
                    Rectangle {
                        width: linkMgr.width; height: 40 * u; radius: 6 * u
                        color: MLTheme.tile; border.color: MLTheme.line
                        Column {
                            x: 10 * u; anchors.verticalCenter: parent.verticalCenter
                            width: parent.width - lnkBtn.width - 24 * u
                            MLText { text: linkMgr.typeName(modelData.type) + " · " + modelData.name; font.pixelSize: MLTheme.fsSmall; font.weight: Font.DemiBold; elide: Text.ElideRight; width: parent.width }
                            MLText {
                                font.pixelSize: MLTheme.fsSmall; color: MLTheme.dim; elide: Text.ElideRight; width: parent.width
                                text: modelData.vehicles.length ? modelData.vehicles.map(function(i) { return MLTheme.uavName(i) }).join(", ") : qsTr("기체 신호 없음")
                            }
                        }
                        MLCommandButton {
                            id: lnkBtn
                            anchors.right: parent.right; anchors.rightMargin: 6 * u; anchors.verticalCenter: parent.verticalCenter
                            width: 88 * u; compact: true; tone: "caution"
                            text: qsTr("끊기")
                            available: !linkMgr.flyingOn(modelData.vehicles)
                            disabledReason: qsTr("시동·비행 중인 기체가 있는 연결")
                            onClicked: { linkMgr.note = mlSystem.disconnectLinkNamed(modelData.name); linkMgr.refresh() }
                        }
                    }
                }
                // vehicles disconnected from their card: [다시 연결] each
                Repeater {
                    model: MLState.ignoredVehicles
                    Rectangle {
                        width: linkMgr.width; height: 36 * u; radius: 6 * u
                        color: MLTheme.tile; border.color: MLTheme.line
                        MLText {
                            x: 10 * u; anchors.verticalCenter: parent.verticalCenter
                            text: qsTr("%1 · 연결 끊음").arg(MLTheme.uavName(modelData)); color: MLTheme.dim; font.pixelSize: MLTheme.fsSmall
                        }
                        MLIconButton {
                            anchors.right: parent.right; anchors.rightMargin: 6 * u; anchors.verticalCenter: parent.verticalCenter
                            size: 26 * u; label: qsTr("다시 연결"); tone: MLTheme.accent
                            onClicked: MLState.reconnectVehicle(modelData)
                        }
                    }
                }
                Flow {
                    width: parent.width; spacing: 6 * u
                    MLIconButton { size: 26 * u; label: linkMgr.addOpen ? qsTr("연결 추가 닫기") : qsTr("+ 연결 추가"); checked: linkMgr.addOpen; onClicked: linkMgr.addOpen = !linkMgr.addOpen }
                    MLIconButton {
                        visible: !linkMgr.ac.udp || !linkMgr.ac.pixhawk || !linkMgr.ac.sik
                        size: 26 * u; label: qsTr("자동 연결 다시 켜기"); tone: MLTheme.caution
                        onClicked: { mlSystem.enableAutoConnect(); linkMgr.note = qsTr("자동 연결을 켰습니다 — 와이파이(UDP)·USB·모뎀 기체가 다시 잡힙니다"); linkMgr.refresh() }
                    }
                }
                MLConnectHelper { width: parent.width; visible: linkMgr.addOpen; active: linkMgr.addOpen }
                MLText { visible: linkMgr.note !== ""; width: parent.width; wrapMode: Text.WordWrap; font.pixelSize: MLTheme.fsSmall; color: MLTheme.label; text: linkMgr.note }
            }
            Rectangle {
                visible: root._vs.count === 0 && !root.inFocus
                width: parent.width
                height: emptyCol.implicitHeight + 32 * u
                radius: 10 * u
                color: MLTheme.tile
                border.color: MLTheme.line
                Column {
                    id: emptyCol
                    x: 16 * u; y: 16 * u; width: parent.width - 32 * u
                    spacing: 10 * u
                    Row {
                        spacing: 10 * u
                        MLWaitIndicator { anchors.verticalCenter: parent.verticalCenter }
                        MLText { anchors.verticalCenter: parent.verticalCenter; text: qsTr("기체를 찾는 중"); font.pixelSize: MLTheme.fsTitle; font.weight: Font.DemiBold }
                    }
                    MLText {
                        width: parent.width; wrapMode: Text.WordWrap; color: MLTheme.label; font.pixelSize: MLTheme.fsSmall
                        text: qsTr("UDP 14550(텔레메트리 모뎀·SITL)과 USB·시리얼 포트를 자동으로 살피고 있습니다. 기체 전원을 켜고 모뎀을 연결하면 여기에 나타납니다.")
                    }
                    Row {
                        spacing: 8 * u
                        MLCommandButton { compact: true; twoStep: false; text: qsTr("시작 안내"); onClicked: MLState.onboardingOpen = true }
                        MLCommandButton { compact: true; twoStep: false; text: qsTr("데모로 연습"); tone: "active"; onClicked: MLState.demoOpen = true }
                    }
                    // v1.3.11: what this PC sees on its serial ports and why nothing connects
                    MLConnectHelper { width: parent.width; active: root._vs.count === 0 }
                }
            }

            // ---- 2. readiness per vehicle -----------------------------------------------------
            Repeater {
                model: root._vs
                Rectangle {
                    id: card
                    required property var object
                    readonly property var  v:       object
                    readonly property bool sel:     v === root._active
                    readonly property bool lost:    v.vehicleLinkManager.communicationLost
                    readonly property var  s:       root.sum(v)
                    readonly property color stTone: lost ? MLTheme.warning : (v.flying ? MLTheme.active : v.armed ? MLTheme.caution : (s.level === 2 ? MLTheme.active : (s.level === 1 ? MLTheme.caution : MLTheme.warning)))
                    readonly property string stText: lost ? qsTr("통신 두절") : (v.flying ? qsTr("비행 중") : (v.armed ? qsTr("시동 걸림") : (s.level === 2 ? qsTr("비행 가능") : (s.level === 1 ? qsTr("확인 필요") : qsTr("비행 불가")))))
                    readonly property real pct: v.batteries.count > 0 ? root.fv(v.batteries.get(0).percentRemaining) : NaN
                    // v1.3.33 flight focus: what the card shows while flying
                    readonly property real volt:  v.batteries.count > 0 ? root.fv(v.batteries.get(0).voltage) : NaN
                    readonly property real tRem:  v.batteries.count > 0 ? root.fv(v.batteries.get(0).timeRemaining) : NaN   // only when the FC reports it
                    readonly property real sats:  root.fv(v.gps.count)
                    // in flight the pre-flight battery criterion (80 % for an ACACT test) is not a warning; below 30 % is
                    readonly property var  badItems: s.checks.slice(0, 4).filter(function(c) { return c.s === 0 || (c.s === 1 && !(c.key === "batt" && v.flying)) || (c.key === "rc" && c.s === -1 && !lost) })
                    readonly property bool battBad: badItems.some(function(c) { return c.key === "batt" && c.s === 0 })
                    readonly property bool alarm: root.inFocus && (lost || badItems.some(function(c) { return c.s === 0 }))
                    property real lostAt: 0
                    onLostChanged: lostAt = lost ? Date.now() : 0
                    Component.onCompleted: if (lost) lostAt = Date.now()
                    readonly property int lostSec: { root._tick; return lost && lostAt > 0 ? Math.max(0, Math.round((Date.now() - lostAt) / 1000)) : 0 }
                    width: col.width
                    height: cardCol.implicitHeight + (root.inFocus ? 20 : 24) * u
                    radius: (MLTheme.depth ? 12 : 10) * u
                    Behavior on color { enabled: MLTheme.motion; ColorAnimation { duration: 200; easing.type: Easing.OutCubic } }
                    Behavior on border.color { enabled: MLTheme.motion; ColorAnimation { duration: 200; easing.type: Easing.OutCubic } }
                    // v1.3.24: the command target stands out — tinted in its own colour, thick border, wide stripe,
                    // a "명령 대상" tag; the others are dimmed slightly
                    color: alarm ? Qt.tint(MLTheme.panelRaised, MLTheme.alpha(MLTheme.warning, 0.16)) : (sel ? Qt.tint(MLTheme.panelRaised, MLTheme.alpha(MLTheme.vehicleColor(v.id), 0.14)) : MLTheme.tile)
                    border.color: alarm ? MLTheme.warning : (sel ? MLTheme.vehicleColor(v.id) : MLTheme.line)
                    border.width: alarm ? 2 : (sel ? (MLTheme.depth ? 2 : 3) : 1)
                    opacity: sel || alarm || root._vs.count < 2 ? 1 : 0.82
                    Rectangle { x: 0; y: sel ? 0 : 10 * u; width: (sel ? 8 : 4) * u; height: sel ? parent.height : parent.height - 20 * u; radius: (sel ? 4 : 2) * u; color: MLTheme.vehicleColor(card.v.id) }
                    MouseArea {
                        anchors.fill: parent; cursorShape: Qt.PointingHandCursor
                        onClicked: QGroundControl.multiVehicleManager.activeVehicle = card.v
                        // v1.3.7: double click also brings the map to the vehicle (as in ADVANCED's fleet cards)
                        onDoubleClicked: if (card.v && card.v.coordinate.isValid) { QGroundControl.multiVehicleManager.activeVehicle = card.v; MLState.centerRequested(card.v.coordinate) }
                    }

                    Column {
                        id: cardCol
                        x: 16 * u; y: (root.inFocus ? 10 : 12) * u; width: parent.width - 30 * u
                        spacing: (root.inFocus ? 6 : 8) * u
                        Item {
                            width: parent.width; height: (MLTheme.depth && !root.inFocus ? 38 : 30) * u
                            Row {
                                anchors.verticalCenter: parent.verticalCenter
                                spacing: 8 * u
                                // v1.3.26 premium: rendered model of the vehicle type (replaces the type word)
                                Image {
                                    id: modelPic
                                    anchors.verticalCenter: parent.verticalCenter
                                    visible: MLTheme.depth && source != "" && !root.inFocus
                                    source: MLTheme.depth && !root.inFocus ? MLTheme.vehicleModelImage(card.v) : ""
                                    width: 58 * u; height: 36 * u
                                    fillMode: Image.PreserveAspectFit; smooth: true; mipmap: true
                                    opacity: card.sel ? 1 : 0.75
                                }
                                Text { anchors.verticalCenter: parent.verticalCenter; text: MLTheme.uavName(card.v.id); color: MLTheme.vehicleColor(card.v.id); font.family: MLTheme.mono; font.pixelSize: MLTheme.fsBody; font.weight: Font.DemiBold }
                                MLText { anchors.verticalCenter: parent.verticalCenter; visible: !modelPic.visible && !root.inFocus; text: MLTheme.vehicleTypeName(card.v); color: MLTheme.text; font.pixelSize: MLTheme.fsBody }
                                MLChip { anchors.verticalCenter: parent.verticalCenter; visible: root._demo && mlDemo.isDemoSysid(card.v.id) && !root.inFocus; text: "DEMO"; tone: MLTheme.demo }   // in flight focus the bar and the banner say DEMO
                                Rectangle {
                                    visible: card.sel && root._vs.count > 1
                                    anchors.verticalCenter: parent.verticalCenter
                                    width: selLab.implicitWidth + 14 * u; height: 22 * u; radius: 4 * u
                                    color: MLTheme.vehicleColor(card.v.id)
                                    MLText { id: selLab; anchors.centerIn: parent; text: qsTr("▶ 명령 대상"); color: "white"; font.pixelSize: MLTheme.fsSmall; font.weight: Font.DemiBold }
                                }
                            }
                            // v1.3.33 flight focus: the flight mode in its place (after a link loss: the last mode reported)
                            Row {
                                visible: root.inFocus && card.v.flying && !card.lost || root.inFocus && card.lost
                                anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter
                                spacing: 4 * u
                                MLText { visible: card.lost; anchors.baseline: modeBig.baseline; text: qsTr("마지막"); color: MLTheme.dim; font.pixelSize: MLTheme.fsLabel }
                                MLText { id: modeBig; text: card.v.flightMode; color: card.lost ? MLTheme.dim : MLTheme.bright; font.pixelSize: MLTheme.fsTitle; font.weight: Font.DemiBold }
                            }
                            Rectangle {
                                visible: !(root.inFocus && (card.v.flying || card.lost))
                                anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter
                                width: stLab.implicitWidth + 20 * u; height: 28 * u; radius: 14 * u
                                color: MLTheme.alpha(card.stTone, 0.16); border.color: card.stTone
                                MLText { id: stLab; anchors.centerIn: parent; text: card.stText; color: card.stTone; font.pixelSize: MLTheme.fsSmall; font.weight: Font.DemiBold }
                            }
                        }
                        // compact status line: link · mode · battery · GNSS
                        Row {
                            visible: !root.inFocus
                            spacing: 14 * u
                            Repeater {
                                model: card.s.checks.slice(0, 4)   // telemetry · RC · GNSS · battery
                                Row {
                                    spacing: 5 * u
                                    Rectangle { anchors.verticalCenter: parent.verticalCenter; width: 7 * u; height: width; radius: width / 2; color: modelData.s === 2 ? MLTheme.active : (modelData.s === 0 ? MLTheme.warning : (modelData.s === 1 ? MLTheme.caution : MLTheme.faint)) }
                                    MLText { text: modelData.k; color: MLTheme.dim; font.pixelSize: MLTheme.fsLabel }
                                }
                            }
                            MLText { text: card.v.flightMode; color: MLTheme.label; font.pixelSize: MLTheme.fsLabel }
                        }
                        // v1.3.22 flight focus: mode, then only the health items that are not normal
                        Flow {
                            visible: root.inFocus
                            width: parent.width
                            spacing: 10 * u
                            readonly property var bad: card.badItems
                            MLText {
                                visible: !card.v.flying && !card.lost
                                text: card.v.flightMode; color: MLTheme.text; font.pixelSize: MLTheme.fsBody; font.weight: Font.DemiBold
                            }
                            MLText {
                                visible: parent.bad.length === 0 && !card.lost
                                text: qsTr("✓ 모두 정상"); color: MLTheme.dim; font.pixelSize: MLTheme.fsSmall
                            }
                            // v1.3.33: the small numbers on the same line, quiet grey
                            MLText {
                                visible: !card.lost
                                text: "GNSS " + (isNaN(card.sats) ? "—" : card.sats.toFixed(0)) + "  ·  " + (isNaN(card.volt) ? "—" : card.volt.toFixed(1) + " V")
                                color: MLTheme.faint; font.family: MLTheme.mono; font.pixelSize: MLTheme.fsLabel
                            }
                            Repeater {
                                model: parent.bad
                                Rectangle {
                                    height: 24 * u; width: bl.implicitWidth + 16 * u; radius: 12 * u
                                    readonly property color tone: modelData.s === 0 ? MLTheme.warning : MLTheme.caution
                                    color: MLTheme.alpha(tone, 0.16); border.color: tone
                                    MLText { id: bl; anchors.centerIn: parent; text: (modelData.s === 0 ? "✕ " : modelData.s === -1 ? "? " : "! ") + modelData.k + (modelData.s === -1 ? qsTr(" 상태 모름") : ""); color: parent.tone; font.pixelSize: MLTheme.fsSmall; font.weight: Font.DemiBold }
                                }
                            }
                        }
                        // plain-language reasons (fails first), only for the selected vehicle or a no-go one
                        Column {
                            width: parent.width
                            spacing: 4 * u
                            visible: !root.inFocus && !card.v.armed && (card.sel || card.s.level === 0) && (card.s.reasons.length + card.s.notes.length) > 0
                            Repeater {
                                model: card.s.reasons.concat(card.sel ? card.s.notes : []).slice(0, card.sel ? 5 : 2)
                                Row {
                                    width: parent.width
                                    spacing: 8 * u
                                    readonly property bool fail: index < card.s.reasons.length
                                    Text { text: parent.fail ? "✕" : "!"; color: parent.fail ? MLTheme.warning : MLTheme.caution; font.pixelSize: MLTheme.fsSmall; font.weight: Font.Bold; width: 12 * u }
                                    MLText { width: parent.width - 20 * u; text: modelData; wrapMode: Text.WordWrap; color: parent.fail ? MLTheme.text : MLTheme.label; font.pixelSize: MLTheme.fsSmall }
                                }
                            }
                        }
                        // key numbers of the command target (every vehicle while flying in focus)
                        Row {
                            visible: card.sel || root.inFocus
                            spacing: 18 * u
                            Repeater {
                                // v1.3.33 flight focus: altitude and speed are on the instrument below (and beside each
                                // vehicle on the map); the card keeps what decides "go on or come back"
                                model: root.inFocus ? [
                                    { l: qsTr("배터리"), v: card.pct, d: 0, u: "%" + (card.tRem > 0 ? " · " + MLTheme.duration(card.tRem) : ""), warn: card.battBad },
                                    { l: qsTr("홈 거리"), v: root.fv(card.v.distanceToHome), d: 0, u: "m" }
                                ] : [
                                    { l: qsTr("고도"), v: root.fv(card.v.altitudeRelative), d: 1, u: "m" },
                                    { l: qsTr("속도"), v: root.fv(card.v.groundSpeed), d: 1, u: "m/s" },
                                    { l: qsTr("배터리"), v: card.pct, d: 0, u: "%" },
                                    { l: qsTr("홈 거리"), v: root.fv(card.v.distanceToHome), d: 0, u: "m" }
                                ]
                                Column {
                                    spacing: 0
                                    MLText { text: modelData.l; color: MLTheme.dim; font.pixelSize: MLTheme.fsLabel }
                                    Row {
                                        spacing: 3 * u
                                        MLRollText { id: num; text: MLTheme.formatValue(modelData.v, modelData.d); color: card.lost ? MLTheme.faint : (modelData.warn ? MLTheme.warning : MLTheme.bright);   // v1.3.15: last values while the link is lost; v1.3.27 rolls on change
                                        font.family: MLTheme.depth ? MLTheme.numeric : MLTheme.mono; font.pixelSize: root.inFocus ? MLTheme.fsTitle * 1.15 : MLTheme.fsBig * (MLTheme.depth ? 1.08 : 1); font.weight: MLTheme.depth ? Font.Light : Font.Medium }
                                        MLText { anchors.baseline: num.baseline; text: modelData.u; color: MLTheme.dim; font.pixelSize: MLTheme.fsLabel }
                                    }
                                }
                            }
                        }
                        // v1.3.26 premium: battery as a fine segmented gauge
                        Row {
                            visible: MLTheme.depth && card.sel && !root.inFocus && !isNaN(card.pct)
                            width: parent.width
                            spacing: 10 * u
                            readonly property color c: card.pct <= 20 ? MLTheme.warning : (card.pct <= 35 ? MLTheme.caution : MLTheme.active)
                            Row {
                                id: segs
                                anchors.verticalCenter: parent.verticalCenter
                                spacing: 3 * u
                                readonly property real segW: (parent.width - 52 * u - 9 * spacing) / 10
                                Repeater {
                                    model: 10
                                    Rectangle {
                                        width: segs.segW; height: 5 * u; radius: 1.5 * u
                                        readonly property bool on: card.pct >= (index + 0.5) * 10
                                        color: on ? segs.parent.c : "#14FFFFFF"
                                        Rectangle { visible: parent.on; anchors.left: parent.left; anchors.right: parent.right; anchors.top: parent.top; height: 1; color: "#40FFFFFF" }
                                    }
                                }
                            }
                            Text { anchors.verticalCenter: parent.verticalCenter; width: 42 * u; horizontalAlignment: Text.AlignRight; text: MLTheme.formatValue(card.pct, 0) + "%"; color: MLTheme.text; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsSmall; font.weight: Font.Medium }
                        }
                        // v1.3.33 flight focus: the small numbers (GNSS satellites, battery voltage), quiet grey
                        // v1.3.33 alarm: what it means and what can be done, in plain words (no command from here —
                        // 복귀·착륙 stay on the command bar with their confirmation)
                        Column {
                            visible: card.alarm
                            width: parent.width
                            spacing: 6 * u
                            Rectangle { width: parent.width; height: 1; color: MLTheme.alpha(MLTheme.warning, 0.4) }
                            MLText {
                                visible: card.lost
                                width: parent.width; wrapMode: Text.WordWrap; font.pixelSize: MLTheme.fsSmall; color: MLTheme.text
                                text: qsTr("통신 두절 %1초 — 위 값은 마지막 수신값입니다. 지금 기체 상태는 GCS에서 알 수 없고, FC에 설정된 페일세이프에 따라 동작합니다. 링크가 돌아오면 알려 드립니다.").arg(card.lostSec)
                            }
                            MLText {
                                visible: !card.lost && card.battBad
                                width: parent.width; wrapMode: Text.WordWrap; font.pixelSize: MLTheme.fsSmall; color: MLTheme.text
                                text: card.sel ? qsTr("배터리 경고 기준 아래 — 복귀·착륙은 아래 명령 바에서 (명령 대상이 이 기체)")
                                               : qsTr("배터리 경고 기준 아래 — 복귀·착륙하려면 먼저 이 기체를 명령 대상으로")
                            }
                            MLText {
                                visible: !card.lost && !card.battBad
                                width: parent.width; wrapMode: Text.WordWrap; font.pixelSize: MLTheme.fsSmall; color: MLTheme.text
                                text: qsTr("위 빨간 항목을 확인하세요. 자세한 내용은 경고 센터(🔔)에 있습니다.")
                            }
                            Flow {
                                width: parent.width; spacing: 6 * u
                                MLIconButton {
                                    visible: card.v.coordinate.isValid
                                    size: 28 * u; label: card.lost ? qsTr("마지막 위치로 지도 이동") : qsTr("지도에서 보기")
                                    onClicked: MLState.centerRequested(card.v.coordinate)
                                }
                                MLIconButton {
                                    visible: !card.sel
                                    size: 28 * u; label: qsTr("명령 대상으로"); tone: MLTheme.accent
                                    onClicked: QGroundControl.multiVehicleManager.activeVehicle = card.v
                                }
                            }
                        }
                        // v1.3.25 [연결 끊기] on the card itself: this vehicle only (also on a Wi-Fi modem shared with
                        // others); two presses; not while armed or flying. [다시 연결] in "1 기체 연결" brings it back.
                        Item {
                            visible: !root.inFocus && typeof QGroundControl.multiVehicleManager.setVehicleIgnored === "function"
                            width: parent.width; height: 30 * u
                            MLCommandButton {
                                anchors.right: parent.right
                                width: 120 * u; height: 30 * u; compact: true; tone: "caution"
                                text: qsTr("연결 끊기")
                                available: !card.v.armed && !card.v.flying
                                disabledReason: qsTr("시동·비행 중에는 끊을 수 없음")
                                onClicked: MLState.disconnectVehicle(card.v.id)
                            }
                        }
                    }
                }
            }

            // ---- 3. next steps -------------------------------------------------------------------
            // v1.3.15: which link carries which vehicle · same-ID / radio crosstalk diagnosis · vehicle ID change
            MLLinkDoctor { id: linkDoc; width: parent.width; visible: !root.inFocus && linkDoc._has && linkDoc._vs.count > 0 }

            MLSectionTitle { text: qsTr("2  비행 준비"); width: parent.width; visible: root._vs.count > 0 && !root.inFocus }
            Column {
                visible: root._vs.count > 0 && !root.inFocus
                width: parent.width
                spacing: 8 * u
                Repeater {
                    model: [
                        { t: qsTr("비행 전 통합 점검"), d: qsTr("통신·GNSS·배터리·기체 상태·펌웨어·미션·ACACT"), a: "preflight" },
                        { t: qsTr("미션 계획"), d: qsTr("경로를 만들고 업로드 · 오류는 자동 검사"), a: "plan" },
                        { t: qsTr("ACACT 다기체 운용"), d: qsTr("2기 이상 · 가드 시작과 일괄 시작은 ACACT 콘솔에서"), a: "acact" }
                    ]
                    Rectangle {
                        width: parent.width; height: 56 * u; radius: 8 * u
                        visible: modelData.a !== "acact" || root._vs.count > 1
                        color: stepMa.containsMouse ? MLTheme.hover : MLTheme.tile
                        border.color: MLTheme.line
                        Column {
                            x: 14 * u; anchors.verticalCenter: parent.verticalCenter; width: parent.width - 50 * u
                            MLText { text: modelData.t; font.pixelSize: MLTheme.fsBody; font.weight: Font.DemiBold }
                            MLText { text: modelData.d; color: MLTheme.dim; font.pixelSize: MLTheme.fsLabel; width: parent.width; elide: Text.ElideRight }
                        }
                        Text { anchors.right: parent.right; anchors.rightMargin: 14 * u; anchors.verticalCenter: parent.verticalCenter; text: "›"; color: MLTheme.accent; font.pixelSize: 22 * u }
                        MouseArea {
                            id: stepMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                            onClicked: {
                                if (modelData.a === "preflight") MLState.preflightOpen = true
                                else if (modelData.a === "plan") mainWindow.showPlanView()
                                else MLState.guardConsoleOpen = true
                            }
                        }
                    }
                }
            }
        }
    }

    // v1.3.33: the selected vehicle's flight instrument (the same 3D PFD as the 비행 계기 tab), always in view in flight focus
    Item {
        id: pfdBox
        visible: root._pfdOn
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        height: visible ? pfdTitle.height + 4 * u + root._pfdH + 8 * u : 0
        Rectangle { width: parent.width; height: 1; color: MLTheme.line }
        MLText {
            id: pfdTitle
            x: 14 * u; y: 6 * u
            text: root._active ? qsTr("%1 비행 계기").arg(MLTheme.uavName(root._active.id)) : ""
            color: MLTheme.dim; font.pixelSize: MLTheme.fsLabel
        }
        MLPfd {
            x: 6 * u
            anchors.top: pfdTitle.bottom
            anchors.topMargin: 4 * u
            width: parent.width - 12 * u
            height: root._pfdH
            vehicle: root._active
            targetSpeed: MLState.targetSpeed
            targetAlt: MLState.targetAlt
            targetHeading: MLState.targetHeading
            opacity: root._active && root._active.vehicleLinkManager.communicationLost ? 0.45 : 1
        }
    }
}
