pragma Singleton

import QtQuick
import QtCore

import QGroundControl
import QGroundControl.Controls

// MOBILITY LAB design system (v1.1)
//
//  Two themes, chosen in Settings or from the top bar:
//    night  graphite surfaces, for the operations room and dusk/night flying
//    day    light surfaces with near-black text, for sunlight on the flight line
//  The QGC palette (MLPlugin::paletteOverride) follows the same values, so QGC's own
//  pages (plan, setup, settings) switch with the console.
//
//  Colour carries meaning only:
//    brand   (MOBILITY LAB red)  identity: logo, the active page, focus marks — never a status
//    accent  (cyan / blue)       route, selection, things the operator controls
//    target  (magenta)           commanded / target values, as on airliner displays
//    active  (green)             modes that are engaged, normal
//    caution (amber) / warning (red-orange, filled + icon + text)   abnormal only
//  Text contrast is ≥ 7:1 for values and ≥ 4.5:1 for labels in both themes.
QtObject {
    id: t

    // ---- theme ----------------------------------------------------------------
    readonly property var  _indoor: QGroundControl.settingsManager.appSettings.indoorPalette
    // contrast: high-contrast day palette for direct sunlight on the flight line (v1.1) — pure
    // black text, strong rules, opaque panels; always light
    property bool contrast: false
    // v1.3.22 현장 모드: everything 20 % larger (text, buttons, gaps) for reading at arm's length outdoors
    property bool field: false
    property Settings _display: Settings { category: "MLDisplay"; property alias contrast: t.contrast; property alias field: t.field }
    readonly property bool day:     contrast || (_indoor ? !_indoor.rawValue : false)
    function setDay(on) { if (_indoor) _indoor.rawValue = !on; if (!on) contrast = false }
    function setContrast(on) { contrast = on }
    // 현장 모드 turns high contrast on with it and back off with it (only if it was off before)
    property bool _contrastBeforeField: false
    property Settings _fieldPrev: Settings { category: "MLDisplay"; property alias contrastBeforeField: t._contrastBeforeField }
    function setField(on) {
        if (on === field) return
        if (on) { _contrastBeforeField = contrast; setDay(true); contrast = true }
        else if (!_contrastBeforeField) contrast = false
        field = on
    }
    function pick(night, dayValue) { return day ? dayValue : night }
    function hc(normal, high) { return contrast ? high : normal }

    // ---- scale: 1 design px at the default font size ----------------------------
    // ScreenTools follows Settings › 화면 배율 (uiScalePercent) and the OS DPI.
    readonly property real u:               ScreenTools.defaultFontPixelHeight / 16 * (field ? 1.2 : 1)

    // spacing scale (4-pt grid)
    readonly property real s1:  4 * u
    readonly property real s2:  8 * u
    readonly property real s3:  12 * u
    readonly property real s4:  16 * u
    readonly property real s5:  24 * u
    readonly property real s6:  32 * u

    // ---- type -------------------------------------------------------------------
    readonly property string sans:          "IBM Plex Sans KR"
    readonly property string mono:          "IBM Plex Mono"
    // v1.3.27 light figures for large values in the premium look (family name from the loaded font file)
    readonly property string numeric:       typeof mlNumericFamily !== "undefined" ? mlNumericFamily : mono
    readonly property real   fsLabel:       12.5 * u     // captions, units, table heads
    readonly property real   fsSmall:       13.5 * u     // secondary text
    readonly property real   fsBody:        15 * u       // body, buttons
    readonly property real   fsValue:       17 * u       // numeric readouts
    readonly property real   fsTitle:       19 * u       // panel / page titles
    readonly property real   fsBig:         26 * u       // primary readouts
    readonly property real   fsHuge:        36 * u       // HUD primary values

    // ---- motion -----------------------------------------------------------------
    // performance mode "경량" (lite): no transitions at all
    readonly property bool lite:      MLState.gfxQuality === "lite" || MLState.gfxQuality === "low"
    // v1.3.27 motion (short eased transitions) — premium look and not 경량; blurred glass only in 고품질
    readonly property bool motion:    depth && !lite
    // v1.3.32 one shared blink clock (≈2 steps/s) for every blinking lamp, badge and "waiting" mark.
    // Stepped, not animated: a running animation keeps the window redrawing at full frame rate even when
    // the blinking item is hidden; a stepped value redraws only visible items, ~2 times a second.
    property int tick: 0
    readonly property Timer _tickTimer: Timer { interval: 450; repeat: true; running: true; onTriggered: tick = (tick + 1) % 6 }
    function blinkOpacity(on, low) { return on && (tick % 2 === 1) ? (low === undefined ? 0.35 : low) : 1 }
    readonly property bool glassBlur: depth && MLState.gfxQuality === "high"
    readonly property int animFast:   lite ? 0 : 120
    readonly property int anim:       lite ? 0 : 200
    readonly property int animSlow:   lite ? 0 : 320
    readonly property int easing:     Easing.OutCubic

    // ---- surfaces -----------------------------------------------------------------
    readonly property color bg:             hc(pick("#07080A", "#E9ECEF"), "#FFFFFF")
    readonly property color panelSolid:     pick("#121418", "#FFFFFF")
    readonly property color panel:          hc(pick("#F2121418", "#F7FFFFFF"), "#FFFFFF")
    readonly property color panelHeader:    pick("#16191D", "#F3F5F7")
    readonly property color panelRaised:    pick("#1C1F24", "#F0F2F5")
    readonly property color tile:           hc(pick("#16191D", "#F3F5F7"), "#F2F2F2")
    readonly property color hover:          pick("#1F2328", "#E4E8EC")
    readonly property color pressed:        pick("#292D33", "#D6DCE2")
    readonly property color line:           hc(pick("#262A30", "#D3D9DF"), "#6B7680")
    readonly property color hair:           pick("#1B1E22", "#E3E7EB")
    readonly property color lineStrong:     hc(pick("#3C4148", "#AAB4BE"), "#1F262C")
    readonly property color shadow:         pick("#99000000", "#33000000")
    readonly property color scrim:          pick("#B3050709", "#80202830")

    // ---- text ---------------------------------------------------------------------
    readonly property color text:           hc(pick("#ECEBE7", "#14181C"), "#000000")
    readonly property color bright:         pick("#FFFFFF", "#000000")
    readonly property color label:          hc(pick("#C2C8CF", "#3A434C"), "#111417")
    readonly property color dim:            hc(pick("#A3ACB6", "#4F5A65"), "#2A3036")
    readonly property color faint:          hc(pick("#7C8691", "#6F7983"), "#4A535B")   // v1.3.29: brighter (night) / darker (day) for legibility
    readonly property color onAccent:       pick("#04121A", "#FFFFFF")

    // ---- meaning ----------------------------------------------------------------------
    readonly property color accent:         hc(pick("#9CCBEA", "#0067A8"), "#004F82")
    readonly property color accentSoft:     pick("#1F9CCBEA", "#1A0067A8")
    readonly property color target:         pick("#EA72DC", "#A3168F")
    readonly property color active:         hc(pick("#86D9AE", "#0B7A3B"), "#00612C")
    readonly property color ok:             active
    readonly property color caution:        hc(pick("#EDB866", "#9A5B00"), "#7A4600")
    readonly property color cautionFill:    pick("#2E2208", "#FFF1D1")
    readonly property color warning:        hc(pick("#FF5F55", "#C8141C"), "#A80008")
    readonly property color warningFill:    pick("#3A0F0E", "#FFE1DF")
    readonly property color info:           pick("#8FB8FF", "#2D54A8")
    readonly property color demo:           pick("#C7A2FF", "#6A35B8")     // demo-mode marks
    readonly property color brand:          "#D80E18"
    readonly property color brandDeep:      "#9E0A12"
    readonly property real  radius:         6 * u

    // ---- floating panels over the map ----------------------------------------------------
    readonly property color glass:          hc(pick(glassBlur ? "#B015171B" : "#DE15171B", "#F5FFFFFF"), "#FFFFFF")
    readonly property color glassStrong:    hc(pick(glassBlur ? "#BC121418" : "#EB121418", "#FBFFFFFF"), "#FFFFFF")
    readonly property color glassEdge:      hc(pick("#2C3036", "#C9D1D9"), "#1F262C")
    readonly property color glassEdgeHi:    pick("#4A5058", "#9FAAB5")
    readonly property real  panelRadius:    (depth ? 13 : 10) * u
    // v1.3.26 premium 3D look with "3D 효과" on (MLPrefsMenu); off = the flat 2D look
    // v1.3.35: also in the day theme (light satin keys, light bars; instruments keep their dark face as in a
    // real cockpit). Only high contrast (direct sunlight) stays flat.
    property bool effects3d: true
    property Settings _fx: Settings { category: "MLDisplay"; property alias effects3d: t.effects3d }
    readonly property bool  depth:          !contrast && effects3d
    // v1.3.38 the 3D attitude instrument (MLPfd) also in high contrast: its dark face reads well in sunlight too
    readonly property bool  instr3d:        effects3d
    // surfaces of the 3D look, night / day
    readonly property color barTop:         pick("#1D1F23", "#FBFCFD")
    readonly property color barBottom:      pick("#101214", "#E6E9ED")
    readonly property color barEdge:        pick("#000000", "#B9C0C8")
    readonly property color keyFace:        pick("#2B2E34", "#F1F3F5")
    readonly property color keyHover:       pick("#34383F", "#FFFFFF")
    readonly property color keyPress:       pick("#1E2025", "#D9DDE2")
    readonly property color keyEdge:        pick("#1AFFFFFF", "#26000000")
    readonly property color keyShade:       pick("#30000000", "#1A000000")
    readonly property color wellFill:       pick("#33000000", "#12000000")
    readonly property color wellEdge:       pick("#0FFFFFFF", "#1A000000")
    readonly property color tabOnTop:       pick("#4C515A", "#FFFFFF")
    readonly property color tabOnBottom:    pick("#2B2E34", "#E2E6EA")

    // ---- vehicle identity colours (map, cards, event log) — distinct from status colours ----
    readonly property var vehiclePalette: day
        ? ["#0072B2", "#7B3FBF", "#2E7D32", "#C2185B", "#00838F", "#8D6E00"]
        : ["#A9D3F0", "#C9B3F2", "#B9DE6A", "#FF9FBD", "#8FDDD5", "#F2C46D"]
    function vehicleColor(id) {
        var c = MLProfiles.colorFor(id)        // the operator's own colour (vehicle profile)
        if (c !== "") return c
        var i = Math.max(0, Number(id) - 1) % vehiclePalette.length
        return vehiclePalette[i]
    }

    readonly property color zoneNormal:     pick("#1F3B2A", "#CDEBD8")
    readonly property color zoneCaution:    pick("#5A4416", "#FFE2A8")
    readonly property color zoneWarning:    pick("#B23A33", "#F6B3AE")

    // ACACT risk level (AcactCore PairEval.level): 0 normal · 1 conflict predicted (CPA) · 2 emergency
    function riskColor(level) {
        if (level >= 2) return warning
        if (level === 1) return caution
        return active
    }
    function riskName(level) {
        if (level >= 2) return qsTr("비상")
        if (level === 1) return qsTr("충돌 예측")
        return qsTr("정상")
    }

    // TandemTelemetry levels: 0 no data, 1 normal, 2 caution, 3 warning
    function levelColor(level) {
        if (level === 3) return warning
        if (level === 2) return caution
        if (level === 1) return text
        return faint
    }
    function levelAccent(level) {
        if (level === 3) return warning
        if (level === 2) return caution
        if (level === 1) return label
        return faint
    }
    function zoneColor(name) {
        if (name === "warning") return zoneWarning
        if (name === "caution") return zoneCaution
        return zoneNormal
    }
    function alpha(c, a) { return Qt.rgba(c.r, c.g, c.b, a) }

    // v1.3.26 rendered model picture for a vehicle (premium cards); empty = no picture (fixed wing, rover …)
    function vehicleModelImage(vehicle) {
        if (!vehicle) return ""
        var n = vehicleTypeName(vehicle)
        if (n.indexOf(qsTr("헬기")) >= 0 || n.indexOf("탠덤") >= 0 || n.indexOf("Heli") >= 0) return "qrc:/MobilityLab/models/tandem.png"
        if (vehicle.multiRotor) return "qrc:/MobilityLab/models/quad.png"
        return ""
    }
    function vehicleTypeName(vehicle) {
        if (!vehicle) return ""
        var pt = MLProfiles.get(vehicle.id).type
        if (pt && pt !== "auto") return MLProfiles.typeName(pt)
        var tt = String(vehicle.vehicleTypeString).toLowerCase()
        if (tt.indexOf("coaxial") >= 0)      return qsTr("동축 헬기")
        if (tt.indexOf("helicopter") >= 0)   return qsTr("헬기")
        if (vehicle.vtol)                   return qsTr("VTOL")
        if (vehicle.fixedWing)              return qsTr("고정익")
        if (tt.indexOf("hexa") >= 0)         return qsTr("헥사콥터")
        if (tt.indexOf("octo") >= 0)         return qsTr("옥토콥터")
        if (vehicle.multiRotor)             return qsTr("멀티콥터")
        if (vehicle.rover)                  return qsTr("지상 차량")
        if (vehicle.sub)                    return qsTr("수중체")
        return qsTr("기체")
    }

    function formatValue(value, decimals) {
        if (value === undefined || value === null || isNaN(value)) return "—"
        return Number(value).toLocaleString(Qt.locale("en_US"), "f", decimals === undefined ? 0 : decimals)
    }
    function pad2(n) { return ("0" + Math.floor(n)).slice(-2) }
    function duration(seconds) {
        if (isNaN(seconds) || seconds < 0) return "—"
        var h = Math.floor(seconds / 3600), m = Math.floor((seconds % 3600) / 60), s = Math.floor(seconds % 60)
        return (h > 0 ? h + ":" + pad2(m) : m) + ":" + pad2(s)
    }
    // v1.3.7: a saved offline map (QGCCachedTileSet) contains this coordinate
    function covers(s, c) {
        if (!s || !c || !c.isValid) return false
        var la0 = Math.min(s.topleftLat, s.bottomRightLat), la1 = Math.max(s.topleftLat, s.bottomRightLat)
        var lo0 = Math.min(s.topleftLon, s.bottomRightLon), lo1 = Math.max(s.topleftLon, s.bottomRightLon)
        return c.latitude >= la0 && c.latitude <= la1 && c.longitude >= lo0 && c.longitude <= lo1
    }
    function distance(m) {
        if (isNaN(m) || m < 0) return { v: "—", u: "" }
        return m >= 1000 ? { v: (m / 1000).toFixed(2), u: "km" } : { v: m.toFixed(0), u: "m" }
    }
    // "UAV 02" — or "UAV 02 · <profile name>" when the operator named it
    function uavName(id) { var n = MLProfiles.nameFor(id); return "UAV " + ("0" + id).slice(-2) + (n !== "" ? " · " + n : "") }

    // ---- firmware ------------------------------------------------------------
    // Versions the console's commands were verified against in SITL. Older
    // versions usually work but are flagged so the operator checks first.
    readonly property var fwRecommended: ({ px4: [1, 16, 0], apm: [4, 5, 0] })
    function fwInfo(vehicle) {
        var r = { name: "—", version: "", known: false, ok: true, recommend: "", modeUnknown: false }
        if (!vehicle) return r
        var maj = vehicle.firmwareMajorVersion, min = vehicle.firmwareMinorVersion, pat = vehicle.firmwarePatchVersion
        r.name = vehicle.px4Firmware ? "PX4" : (vehicle.apmFirmware ? "ArduPilot" : String(vehicle.firmwareTypeString))
        r.known = maj !== undefined && maj >= 0
        if (r.known) r.version = maj + "." + Math.max(0, min) + "." + Math.max(0, pat)
        var rec = vehicle.px4Firmware ? fwRecommended.px4 : (vehicle.apmFirmware ? fwRecommended.apm : null)
        if (rec) {
            r.recommend = rec[0] + "." + rec[1]
            if (r.known) {
                var cur = [maj, Math.max(0, min), Math.max(0, pat)]
                for (var i = 0; i < 3; i++) { if (cur[i] !== rec[i]) { r.ok = cur[i] > rec[i]; break } }
            }
        }
        r.modeUnknown = (vehicle.px4Firmware || vehicle.apmFirmware) && /custom:|unknown/i.test(String(vehicle.flightMode))
        return r
    }
}
