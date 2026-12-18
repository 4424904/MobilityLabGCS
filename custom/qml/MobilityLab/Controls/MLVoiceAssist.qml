import QtQuick
import QtPositioning

import QGroundControl

// v1.3.19 음성 안내 고도화 — reads out what the flight controllers report, on demand and at set times.
// Nothing here commands a vehicle.
//  - status (F5–F8, 연결 정보·함대 패널 [상태 듣기]): "2번 기체 상태. 배터리 칠십육 퍼센트. 고도 삼십이 미터.
//    위성 십사 개. 이륙 지점에서 북동쪽 백이십 미터." — only values the FC reported; telemetry lost or no value →
//    "데이터 없음", on the ground → "지상"
//  - battery briefing (F9, and every 1 / 2 / 5 min while a vehicle flies): "배터리 현황. 1번 기체. 칠십육 퍼센트. …"
//  - spacing warning: two flying vehicles closer than MLState.proxDist horizontally and less than 4 m in height →
//    "주의. 기체 간격 좁음. 1번 기체. 2번 기체. 거리 육 미터." (banner too; not while ACACT runs — it warns itself)
// Recorded clips are put together (numbers 0–100 and hundreds); without a pack, or a part the pack lacks, the system
// voice reads the same sentence.
Item {
    id: root
    readonly property bool _v: typeof mlVoice !== "undefined" && mlVoice !== null
    readonly property var vehicles: QGroundControl.multiVehicleManager.vehicles
    property var alertBanner: null

    function numParts(n) {
        n = Math.round(n)
        if (!(n >= 0)) return null
        if (n <= 100) return ["num_" + n]
        if (n < 1000) {
            var h = Math.floor(n / 100) * 100, r = n % 100
            // "이백" as one clip was not clear (speech-recognition check) — "이" + "백"
            var p = h === 100 ? ["num_100"] : (h === 200 ? ["num_2", "num_100"] : ["num_" + h])
            if (r > 0) p.push("num_" + r)
            return p
        }
        return null
    }
    function vehicle(id) { return QGroundControl.multiVehicleManager.getVehicleById(id) }
    function battery(v) {
        if (!v || !v.batteries || v.batteries.count < 1) return NaN
        var f = v.batteries.get(0).percentRemaining
        var x = f ? Number(f.rawValue) : NaN
        return (isNaN(x) || x < 0 || x > 100) ? NaN : x
    }
    function dirKey(az) {
        var k = ["dir_n", "dir_ne", "dir_e", "dir_se", "dir_s", "dir_sw", "dir_w", "dir_nw"]
        return k[Math.round(((az % 360) + 360) % 360 / 45) % 8]
    }
    function dirText(az) {
        var t = [qsTr("북쪽"), qsTr("북동쪽"), qsTr("동쪽"), qsTr("남동쪽"), qsTr("남쪽"), qsTr("남서쪽"), qsTr("서쪽"), qsTr("북서쪽")]
        return t[Math.round(((az % 360) + 360) % 360 / 45) % 8]
    }

    function status(id) {
        if (!_v) return
        var v = vehicle(id)
        if (!v) {
            mlVoice.sayParts("status", [], 1, qsTr("%1번 기체 연결 안 됨.").arg(id), id, true)
            return
        }
        var parts = ["st_head@" + id], text = qsTr("%1번 기체 상태.").arg(id)
        if (v.vehicleLinkManager.communicationLost) {
            parts.push("w_nodata"); text += " " + qsTr("텔레메트리 두절. 데이터 없음.")
            mlVoice.sayParts("status", parts, 1, text, id, true)
            console.log("MLASSIST status " + id + " lost")
            return
        }
        var b = battery(v), np
        if (!isNaN(b) && (np = numParts(b))) { parts = parts.concat(["w_batt"], np, ["w_pct"]); text += " " + qsTr("배터리 %1 퍼센트.").arg(Math.round(b)) }
        else { parts = parts.concat(["w_batt", "w_nodata"]); text += " " + qsTr("배터리 데이터 없음.") }
        if (!v.flying) { parts.push("w_ground"); text += " " + qsTr("지상.") }
        else {
            var alt = Number(v.altitudeRelative.rawValue)
            if (!isNaN(alt) && (np = numParts(Math.max(0, alt)))) { parts = parts.concat(["w_alt"], np, ["w_m"]); text += " " + qsTr("고도 %1 미터.").arg(Math.round(Math.max(0, alt))) }
        }
        var sats = v.gps ? Number(v.gps.count.rawValue) : NaN
        if (!isNaN(sats) && sats >= 0 && (np = numParts(sats))) { parts = parts.concat(["w_sats"], np, ["w_cnt"]); text += " " + qsTr("위성 %1 개.").arg(Math.round(sats)) }
        var home = v.homePosition, here = v.coordinate
        if (v.flying && home && home.isValid && here && here.isValid) {
            var d = home.distanceTo(here)
            if (d >= 3 && (np = numParts(d))) {
                var az = home.azimuthTo(here)
                parts = parts.concat(["w_from_home", dirKey(az)], np, ["w_m"])
                text += " " + qsTr("이륙 지점에서 %1 %2 미터.").arg(dirText(az)).arg(Math.round(d))
            }
        }
        console.log("MLASSIST status " + id + " " + text)
        mlVoice.sayParts("status", parts, 1, text, id, true)
    }

    function brief(force) {
        if (!_v) return
        var parts = ["brief_batt"], text = qsTr("배터리 현황."), n = 0
        var ids = []
        for (var i = 0; i < vehicles.count; i++) ids.push(vehicles.get(i).id)
        ids.sort(function(a, b) { return a - b })
        for (var k = 0; k < ids.length; k++) {
            var v = vehicle(ids[k])
            if (!v) continue
            var b = v.vehicleLinkManager.communicationLost ? NaN : battery(v), np
            parts.push("uav_n@" + ids[k]); text += " " + qsTr("%1번 기체.").arg(ids[k])
            if (!isNaN(b) && (np = numParts(b))) { parts = parts.concat(np, ["w_pct"]); text += " " + qsTr("%1 퍼센트.").arg(Math.round(b)) }
            else { parts.push("w_nodata"); text += " " + qsTr("데이터 없음.") }
            n++
        }
        if (n === 0) return
        console.log("MLASSIST brief " + text)
        mlVoice.sayParts("brief", parts, 1, text, 0, force === true)
    }

    Connections {
        target: MLState
        function onStatusRequested(vid) { root.status(vid) }
        function onBriefRequested() { root.brief(true) }
    }

    // periodic briefing while a vehicle flies
    property real _lastBrief: 0
    Timer {
        interval: 5000; running: root._v && MLState.briefMinutes > 0; repeat: true
        onTriggered: {
            var flying = false
            for (var i = 0; i < root.vehicles.count; i++) if (root.vehicles.get(i).flying) flying = true
            var now = Date.now()
            if (!flying) { root._lastBrief = now; return }
            if (now - root._lastBrief >= MLState.briefMinutes * 60000) { root._lastBrief = now; root.brief(true) }
        }
    }

    // v1.3.21 formation: all vehicles reported at their start point (mission item, position, height) → "모든 기체 도착. 편대 출발 준비
    // 완료." once per gathering; nothing is commanded — the operator still presses [편대 출발]
    property bool _formReady: false
    Timer {
        interval: 1000; repeat: true
        running: root._v && typeof mlMissionTpl !== "undefined" && mlMissionTpl !== null
        onTriggered: {
            var r = !!mlMissionTpl.formationState().ready
            if (r && !root._formReady) mlVoice.event("form_ready", 0)
            root._formReady = r
        }
    }

    // spacing between flying vehicles (advice only)
    property var _lastProx: ({})
    readonly property bool _acact: typeof mlAcact !== "undefined" && mlAcact && mlAcact.running
    Timer {
        interval: 1000; repeat: true
        running: root._v && MLState.proxWarn && root.vehicles.count > 1 && !root._acact
        onTriggered: {
            for (var i = 0; i < root.vehicles.count; i++) {
                var a = root.vehicles.get(i)
                if (!a.flying || a.vehicleLinkManager.communicationLost || !a.coordinate.isValid) continue
                for (var j = i + 1; j < root.vehicles.count; j++) {
                    var b = root.vehicles.get(j)
                    if (!b.flying || b.vehicleLinkManager.communicationLost || !b.coordinate.isValid) continue
                    var h = a.coordinate.distanceTo(QtPositioning.coordinate(b.coordinate.latitude, b.coordinate.longitude, a.coordinate.altitude))
                    var za = Number(a.altitudeAMSL.rawValue), zb = Number(b.altitudeAMSL.rawValue)
                    if (isNaN(za) || isNaN(zb)) { za = Number(a.altitudeRelative.rawValue); zb = Number(b.altitudeRelative.rawValue) }
                    var dz = Math.abs(za - zb)
                    if (h < MLState.proxDist && dz < 4) {
                        var lo = Math.min(a.id, b.id), hi = Math.max(a.id, b.id)
                        var np = root.numParts(h) || ["num_0"]
                        var text = qsTr("주의. 기체 간격 좁음. %1번 기체, %2번 기체, 거리 %3 미터.").arg(lo).arg(hi).arg(Math.round(h))
                        console.log("MLASSIST prox " + lo + " " + hi + " h=" + h.toFixed(1) + " dz=" + dz.toFixed(1))
                        mlVoice.sayParts("prox" + lo + "-" + hi, ["prox_warn", "uav_n@" + lo, "uav_n@" + hi, "w_dist"].concat(np, ["w_m"]), 3, text, 0, false)
                        var key = lo + "-" + hi, now = Date.now()
                        if (root.alertBanner && !(root._lastProx[key] > now - 15000)) { root._lastProx[key] = now; root.alertBanner.push(text) }
                    }
                }
            }
        }
    }
}
