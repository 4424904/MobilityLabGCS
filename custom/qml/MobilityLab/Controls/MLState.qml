pragma Singleton

import QtQuick
import QtCore

import QGroundControl

// Values the operator has commanded from the console (목표 조정), shown as
// magenta targets on the flight display. Cleared when the selected vehicle changes.
QtObject {
    id: root

    // v1.3.3: map top-right corner shared by the console's position HUD and QGC's camera / video control
    property real mapTopRightReserve: 0     // set by FlyView: bottom of the position HUD (map coordinates)
    property real qgcTopRightHeight:  0     // set by the column override: bottom of QGC's camera control
    property bool qgcVideoPresent:    false // QGC's camera / video control is shown
    property real qgcVideoWidth:      0
    property real targetSpeed:      NaN
    property real targetAlt:        NaN     // relative to home, metres
    property real targetHeading:    NaN
    property bool setpointsOpen:    false
    property bool fleetOpen:        false
    property bool profileOpen:      false
    property bool guardConsoleOpen: false
    property bool analysisOpen:     false
    // second monitor: the ACACT console / analysis in their own windows
    property bool consoleDetached:  false
    property bool analysisDetached: false

    // ---- layout (saved per user, restored at start) ---------------------
    // preset: "single" 단일 기체 · "fleet" 다기체 · "map" 지도 중심 · "custom"
    property bool   leftOpen:       true
    property bool   rightOpen:      true
    property real   leftWidth:      400     // design px (× MLTheme.u)
    property real   rightWidth:     390
    property string leftTab:        "flight"    // flight · fleet
    property string rightTab:       "systems"   // systems · acact
    property bool   dockOpen:       true
    property string layoutPreset:   "single"
    property bool   showPositionHud: true
    property bool   showTrails:     true
    property bool   showVehicleHud: false     // also shown whenever the instrument panel is folded
    property bool   showPredictions: true
    property bool   alertCenterOpen: false
    signal alertCenterRequested()                       // v1.3.32: open the alert list under the bell (from other tabs)
    property bool   preflightOpen:  false
    property bool   demoOpen:       false
    property bool   offlineSetsLoaded: false   // v1.3.7: QGC's saved offline maps read once (MLOfflineMaps / MLMapStatus)
    property bool   demoAutoRequested: false   // start the automatic demonstration (demo panel / tour)
    property bool   alertPanelOpen: false
    property bool   layoutMenuOpen: false
    // side panels in their own windows (second monitor)
    property bool   leftDetached:   false
    property bool   rightDetached:  false
    property bool   acactTimelineOpen: false
    property bool   acact3dOpen:    false
    property bool   acact3dDetached: false
    property bool   bootDone:       false

    // ---- operating mode (v1.1) ----------------------------------------------
    // standard  기본 운용: map first, flight-critical information and readiness only, details on demand
    // advanced  전문 관제: every panel of v1.0 (QGC functions, ACACT console, telemetry, analysis)
    // showcase  기술 시연: full-window presentation of the built-in demo or of a recorded flight
    // Changing the mode only changes what the screen shows. It never touches a vehicle, a link,
    // a mission, the ACACT guard or any safety function (verified in SITL: tools/ci_sitl.sh "modes").
    property string uiMode:         "standard"
    property string _modeBeforeShowcase: "standard"
    property string showcaseSource: ""          // "demo" · "replay" — what the showcase screen presents
    property bool   onboardingDone: false
    property bool   onboardingOpen: false
    property bool   prefsOpen:      false
    property bool   recordsOpen:    false       // v1.2 flight records
    // v1.3.29 navigation: top tabs, 통합 검색 (Ctrl+K) and the integrated settings view
    signal navRequested(string where, string arg)   // where: fly · plan · vehicle · analyze · settings
    property bool   paletteOpen:    false
    property string settingsGroup:  "display"       // display · voice · link · map · logs · advanced
    property string settingsQuery:  ""
    property var    shortcuts:      null            // the fly view's MLShortcuts (settings view: key bindings)
    function openSettings(group) { if (group) settingsGroup = group; navRequested("settings", "") }
    // screen-capture tour only (ML_TOUR): asks a view to show a tab / filter / camera, like a click would
    signal tourSet(string what, string value)
    // v1.3 Plan view editing: Esc goes to the mission editor (ends continuous add) while it is shown
    property bool   planEditing:    false
    signal planEscape()
    property bool   helpTips:       true        // hover help on buttons
    property string shortcutsJson:  ""          // operator's own key bindings (MLShortcuts)
    property bool   acactDetailOpen: false      // STANDARD: the ACACT details opened from the status strip
    property string gfxQuality:     "auto"      // v1.2 performance mode: auto · lite · balanced · high
    property bool   voiceAlerts:    true        // speak 위험 / 긴급 alerts (QGC voice output, its volume / mute)
    property int    voiceMinLevel:  3
    readonly property bool isStandard: uiMode === "standard"
    readonly property bool isAdvanced: uiMode === "advanced"
    readonly property bool isShowcase: uiMode === "showcase"
    signal modeRefused(string mode, string reason)

    // Real (non-demo) vehicles connected: SHOWCASE hides the flight controls, so it is only
    // available when nothing real is connected. Returns "" when allowed.
    function showcaseBlockReason() {
        var vs = QGroundControl.multiVehicleManager.vehicles
        var demo = typeof mlDemo !== "undefined" ? mlDemo : null
        var real = 0
        for (var i = 0; i < vs.count; i++) {
            var v = vs.get(i)
            if (!(demo && demo.active && demo.isDemoSysid(v.id))) real++
        }
        return real > 0 ? qsTr("실기체 %1대가 연결되어 있어 시연 모드로 바꿀 수 없습니다 — 비행 조작 화면을 숨기지 않기 위해서입니다").arg(real) : ""
    }
    function setUiMode(m) {
        if (m !== "standard" && m !== "advanced" && m !== "showcase") return false
        if (m === uiMode) return true
        if (m === "showcase") {
            var why = showcaseBlockReason()
            if (why !== "") { modeRefused(m, why); return false }
            _modeBeforeShowcase = uiMode
        }
        uiMode = m
        return true
    }
    function leaveShowcase() { if (uiMode === "showcase") uiMode = _modeBeforeShowcase === "showcase" ? "standard" : _modeBeforeShowcase }
    property var    alertCenter:    null      // MLAlertCenter (created by the fly view)

    property Settings _layout: Settings {
        category:                   "MLLayout"
        property alias leftOpen:    root.leftOpen
        property alias rightOpen:   root.rightOpen
        property alias leftWidth:   root.leftWidth
        property alias rightWidth:  root.rightWidth
        property alias leftTab:     root.leftTab
        property alias rightTab:    root.rightTab
        property alias dockOpen:    root.dockOpen
        property alias layoutPreset: root.layoutPreset
        property alias showPositionHud: root.showPositionHud
        property alias showTrails:  root.showTrails
        property alias showVehicleHud: root.showVehicleHud
        property alias showPredictions: root.showPredictions
        property alias profileOpen: root.profileOpen
    }
    property Settings _prefs: Settings {
        category:                       "MLPrefs"
        property alias uiMode:          root._savedMode
        property alias onboardingDone:  root.onboardingDone
        property alias helpTips:        root.helpTips
        property alias shortcutsJson:   root.shortcutsJson
        property alias scaleFit137:     root.scaleFit137
        property alias modeBeforeShowcase: root._modeBeforeShowcase
        property alias gfxQuality:      root.gfxQuality
        property alias voiceAlerts:     root.voiceAlerts
        property alias voiceMinLevel:   root.voiceMinLevel
        property alias briefMinutes:    root.briefMinutes
        property alias proxWarn:        root.proxWarn
        property alias proxDist:        root.proxDist
        property alias planAdvanced:    root.planAdvanced
        property alias planTakeoffAlt:  root.planTakeoffAlt
        property alias planReturnMode:  root.planReturnMode
        property alias mapFollow:       root.mapFollow
        property alias flightFocus:     root.flightFocus
        property alias acactPinned:     root.acactPinned
        property alias introOnStart:    root.introOnStart
    }
    // v1.3.26 ACACT situation panel on the map: shown only when the operator takes it out (rail button,
    // Ctrl+Shift+A) — it comes up by itself when ACACT reports a prediction, HOLD, avoidance or link loss
    property bool acactPinned: false
    property bool introOnStart: true      // v1.3.27 start-up intro
    // v1.3.22 비행 집중: while any vehicle is flying, the left panel shows only what flying needs (per vehicle:
    // state, mode, altitude, speed, battery, distance home, mission progress, and only the health items that are
    // NOT normal); pre-flight sections, link diagnosis, map search and the position box step aside for the map.
    // [전체 보기] brings everything back until the vehicles land.
    // v1.3.25 one vehicle disconnected by the operator (GCS ignores it until [다시 연결]; the vehicle is untouched)
    property var ignoredVehicles: []
    function disconnectVehicle(id) {
        var m = QGroundControl.multiVehicleManager
        var v = m.getVehicleById(id)
        if (!v || v.armed || v.flying || typeof m.setVehicleIgnored !== "function") return
        m.setVehicleIgnored(id, true)
        ignoredVehicles = m.ignoredVehicleIds()
        log(qsTr("%1 연결 끊음 (운용자)").arg(MLTheme.uavName(id)), 1, id, "LINK")
        console.log("MLLINK ignore " + id)
    }
    function reconnectVehicle(id) {
        var m = QGroundControl.multiVehicleManager
        if (typeof m.setVehicleIgnored !== "function") return
        m.setVehicleIgnored(id, false)
        ignoredVehicles = m.ignoredVehicleIds()
        log(qsTr("%1 다시 연결 — 기체 신호를 기다립니다").arg(MLTheme.uavName(id)), 1, id, "LINK")
        console.log("MLLINK unignore " + id)
    }
    property bool flightFocus:   true
    property bool focusOverride: false
    property bool anyFlying:     false
    readonly property bool flightFocusActive: flightFocus && !focusOverride && anyFlying && uiMode === "standard"
    onAnyFlyingChanged: if (!anyFlying) focusOverride = false
    property var _flyPoll: Timer {
        interval: 1000; repeat: true; running: true
        onTriggered: {
            var vs = QGroundControl.multiVehicleManager.vehicles, f = false
            for (var i = 0; i < vs.count; i++) { var v = vs.get(i); if (v && v.flying) { f = true; break } }
            root.anyFlying = f
        }
    }
    // v1.3.1 simple mission building (Plan view): QGC's own tool strip and templates only in "고급"
    property bool   planAdvanced:   false
    property real   planTakeoffAlt: 10
    property string planReturnMode: "rtl"      // rtl · land (land at the takeoff point) · none
    // v1.3.2 map follow (MLMapFollow): keep the selected vehicle in view; paused when the operator moves the map
    property bool   mapFollow:       true
    property bool   mapFollowPaused: false
    // a recovered plan file to open in the Plan view (set by the crash notice; the Plan view loads it)
    property string planRestorePath: ""
    // the saved mode: SHOWCASE is never restored at start (it needs the operator to pick a source)
    property string _savedMode: "standard"
    on_SavedModeChanged: if (!_modeRestored) { _modeRestored = true; uiMode = (_savedMode === "advanced") ? "advanced" : "standard" }
    property bool _modeRestored: false
    onUiModeChanged: { _modeRestored = true; if (uiMode !== "showcase") _savedMode = uiMode }

    // ---- ACACT timeline (filled by MLAcactRecorder from the guard's own events and evaluations) ----
    // kind: start · stop · predict · clear · takeover · release · lost · operator · info
    property ListModel acactEvents: ListModel {}
    property var  acactSep: []          // [{ t, d, level }] closest pair distance, 2 Hz
    property int  acactSepRev: 0         // bumps when acactSep grows (arrays are not observable)
    property real acactT0: -1            // guard time at the first sample of this run

    // map requests from panels (handled by the fly view map)
    signal fitAllRequested()
    // v1.3.16 guided transmitter check (MLRcCheck) and the fleet parameter comparison (MLParamCompare)
    signal rcCheckRequested(int vid)
    property int  rcCheckVid: 0          // vehicle whose transmitter check is running (its RC alert is expected, not spoken)
    property var  rcChecks: ({})         // sysid → { ok, offSec, onSec, at (Date ms), reason }
    property bool paramCompareOpen: false
    property bool connInfoOpen: false       // v1.3.17 연결 정보 (MLConnPanel)
    // v1.3.19 예시 미션 (MLMissionTplPanel) and voice assist (MLVoiceAssist)
    property bool missionTplOpen: false
    signal ledgerTestRequested(string stamp)      // test hook (MLTestCmd "ledger")
    signal setupSectionPicked(string sectionId)  // v1.3.42 a setup page changed its own section (side list follows)
    signal calTestRequested(string type)          // v1.3.42 test command: start a sensor calibration
    property var tplPreview: ({})          // v1.3.40 예시 미션 preview drawn on the map (MLTplMapPreview)
    property bool planMoveAll: false
    property bool scaleFit137: false        // v1.3.37 the one-time fit of the UI scale to a small laptop screen was done        // v1.3.37 미션 계획 창 [전체 이동] handle shown
    property int  briefMinutes: 2            // battery briefing while flying: 0 = off, 1 / 2 / 5 min
    property bool proxWarn: true             // spacing warning between flying vehicles (advice only)
    property int  proxDist: 8                // m, horizontal (and closer than 4 m in height)
    signal statusRequested(int vid)          // read one vehicle's state aloud (F5–F8)
    signal briefRequested()                  // battery briefing now (F9)
    signal centerRequested(var coordinate)
    signal measureRequested(string kind)        // "distance" · "area" · ""

    function applyPreset(p) {
        layoutPreset = p
        if (p === "single") { leftOpen = true; rightOpen = true; leftTab = "flight"; rightTab = "systems"; dockOpen = true }
        else if (p === "fleet") { leftOpen = true; rightOpen = true; leftTab = "fleet"; rightTab = "acact"; dockOpen = true }
        else if (p === "map") { leftOpen = false; rightOpen = false; dockOpen = true }
    }
    function markCustom() { if (layoutPreset !== "custom") layoutPreset = "custom" }

    // ACACT Guard ids (D1…D4) of the connected vehicles: MAVLink system id n → Dn
    function guardDrones() {
        var vs = QGroundControl.multiVehicleManager.vehicles
        var ids = []
        for (var i = 0; i < vs.count; i++) {
            var id = vs.get(i).id
            if (id >= 1 && id <= 4) ids.push("D" + id)
        }
        ids.sort()
        return ids.join(",")
    }

    // ---- event log (left column) ----------------------------------------
    // level: 0 info · 1 ok · 2 caution · 3 warning · 4 operator command
    property ListModel events: ListModel {}
    function log(text, level, vehicleId, source) {
        text = String(text).replace(/<[^>]*>/g, "").trim()
        if (text === "") return
        var d = new Date()
        events.insert(0, { t: Qt.formatTime(d, "hh:mm:ss"), text: text, level: level === undefined ? 0 : level,
                           vid: vehicleId === undefined ? 0 : vehicleId, src: source === undefined ? "" : source })
        if (events.count > 400) events.remove(400, events.count - 400)
    }
    function recentlyLogged(text, n) {
        text = String(text).replace(/<[^>]*>/g, "").trim()
        for (var i = 0; i < Math.min(n || 6, events.count); i++) if (events.get(i).text === text) return true
        return false
    }
    function command(text) {
        var v = _vehicle
        log(text, 4, v ? v.id : 0, "GCS")
    }

    readonly property var _vehicle: QGroundControl.multiVehicleManager.activeVehicle
    on_VehicleChanged: { targetSpeed = NaN; targetAlt = NaN; targetHeading = NaN }

    // v1.3.37 floating windows: one at a time. Opening one closes the others (they used to pile up on each other,
    // e.g. the alert list over 비행 전 통합 점검). Switching tab closes them. Docked panels (ACACT console, profile,
    // timeline, 3D) are not touched — in ADVANCED they are laid out side by side on purpose.
    readonly property var _floating: ["alertPanelOpen", "preflightOpen", "fleetOpen", "missionTplOpen", "connInfoOpen", "paramCompareOpen", "demoOpen", "setpointsOpen", "paletteOpen", "layoutMenuOpen", "acactDetailOpen"]
    property bool _closing: false
    function only(name) {
        if (_closing) return
        _closing = true
        for (var i = 0; i < _floating.length; i++) if (_floating[i] !== name && root[_floating[i]]) root[_floating[i]] = false
        _closing = false
    }
    function closeFloating() { only("") }
    onNavRequested: closeFloating()
    onAlertPanelOpenChanged: if (alertPanelOpen) only("alertPanelOpen")
    onPreflightOpenChanged: if (preflightOpen) only("preflightOpen")
    onFleetOpenChanged: if (fleetOpen) only("fleetOpen")
    onMissionTplOpenChanged: if (missionTplOpen) only("missionTplOpen")
    onConnInfoOpenChanged: if (connInfoOpen) only("connInfoOpen")
    onParamCompareOpenChanged: if (paramCompareOpen) only("paramCompareOpen")
    onDemoOpenChanged: if (demoOpen) only("demoOpen")
    onSetpointsOpenChanged: if (setpointsOpen) only("setpointsOpen")
    onPaletteOpenChanged: if (paletteOpen) only("paletteOpen")
    onLayoutMenuOpenChanged: if (layoutMenuOpen) only("layoutMenuOpen")
    onAcactDetailOpenChanged: if (acactDetailOpen) only("acactDetailOpen")
}
