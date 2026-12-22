import QtQuick
import QtQuick.Controls

import QGroundControl

// 통합 경고 센터: every abnormal condition in one list, ordered by risk, each with its cause and
// what the operator should check. Conditions are evaluated continuously from telemetry, ACACT and
// the map service; an alert leaves the list when its condition clears. Acknowledging only dims it
// (until it gets worse) — it never hides a warning that is still true.
//
// Also used headless by the top bar for the bell count (alerts / unacked / worst).
Item {
    id: root
    readonly property real u: MLTheme.u
    readonly property var  _vs: QGroundControl.multiVehicleManager.vehicles
    readonly property bool _g:  typeof mlGuard !== "undefined"
    property var acked: ({})            // key → level acknowledged
    property int _tick: 0
    // v1.3.15: vehicles whose FC has reported its RC receiver as present (since this GCS saw them)
    property var _rcSeen: ({})
    // v1.3.24: when each vehicle was first seen with FC status, to tell "never reports a transmitter" apart
    property var _firstSeen: ({})
    function _updRcSeen() {
        var c = null, ids = ({})
        for (var i = 0; i < _vs.count; i++) {
            var v = _vs.get(i)
            ids[v.id] = true
            if (root._firstSeen[v.id] === undefined && ((v.sensorsPresentBits || 0) !== 0 || (v.sensorsEnabledBits || 0) !== 0)) {
                var f = Object.assign({}, root._firstSeen); f[v.id] = Date.now(); root._firstSeen = f
            }
            if ((v.sensorsPresentBits & 65536) !== 0 && (v.sensorsUnhealthyBits & 65536) === 0 && !root._rcSeen[v.id]) {
                if (!c) c = Object.assign({}, root._rcSeen)
                c[v.id] = true
            }
        }
        for (var k in root._rcSeen) if (!ids[k]) { if (!c) c = Object.assign({}, root._rcSeen); delete c[k] }
        if (c) root._rcSeen = c
    }
    Timer {
        interval: 1000; running: true; repeat: true
        onTriggered: {
            root._updRcSeen()
            root._tick++
            // forget acknowledgements of conditions that have cleared, so a new occurrence alerts again
            var keep = ({}), changed = false
            for (var i = 0; i < root.alerts.length; i++) if (root.acked[root.alerts[i].key] !== undefined) keep[root.alerts[i].key] = root.acked[root.alerts[i].key]
            for (var k in root.acked) if (keep[k] === undefined) changed = true
            if (changed) root.acked = keep
        }
    }

    function fv(f) { if (!f) return NaN; var v = f.rawValue; return (v === undefined || v === null) ? NaN : Number(v) }
    // level (v1.2): 4 긴급 emergency · 3 위험 warning · 2 주의 caution · 1 정보 advisory
    // 긴급 = act now or lose the aircraft / a collision: link lost in flight, critical battery in
    // flight, no position fix in flight, two vehicles inside the emergency distance
    readonly property var alerts: {
        _tick
        var a = []
        function add(key, level, vid, title, cause, action) { a.push({ key: key, level: level, vid: vid, title: title, cause: cause, action: action }) }
        var flying = 0
        for (var i = 0; i < _vs.count; i++) {
            var v = _vs.get(i), id = v.id, n = MLTheme.uavName(id)
            if (v.flying) flying++
            if (v.vehicleLinkManager.communicationLost)
                add("link" + id, v.flying ? 4 : 3, id, qsTr("%1 GCS 텔레메트리 두절").arg(n), qsTr("GCS가 이 기체의 텔레메트리(무선모뎀·USB·UDP)를 받지 못함 — 조종기(RC) 상태와는 별개입니다. 이 동안 기체 상태 값은 마지막 수신값입니다. FC의 GCS 두절 페일세이프(NAV_DLL_ACT 등)가 동작할 수 있습니다"), qsTr("이 기체의 링크·안테나·모뎀 전원 확인, 기체 육안 확인, 필요 시 조종기로 수동 조종"))
            var bat = v.batteries.count > 0 ? v.batteries.get(0) : null
            var pct = bat ? fv(bat.percentRemaining) : NaN
            if (!isNaN(pct) && pct < 15) add("bat" + id, v.flying ? 4 : 3, id, qsTr("%1 배터리 위험 %2%").arg(n).arg(pct.toFixed(0)), qsTr("잔량 15% 미만"), qsTr("즉시 귀환(RTL) 또는 착륙"))
            else if (!isNaN(pct) && pct < 30 && v.flying) add("bat" + id, 2, id, qsTr("%1 배터리 부족 %2%").arg(n).arg(pct.toFixed(0)), qsTr("잔량 30% 미만"), qsTr("남은 미션 시간 확인, 귀환 준비"))
            var lock = fv(v.gps.lock), hdop = fv(v.gps.hdop)
            if (!isNaN(lock) && lock > 0 && lock < 3) add("gps" + id, v.flying ? 4 : 2, id, qsTr("%1 GNSS 위치 불량").arg(n), qsTr("3D 고정 아님 (fix %1)").arg(lock), qsTr("위치 기반 비행·ACACT 회피 불가 — 수동 조종 대비"))
            else if (!isNaN(hdop) && hdop > 2.5) add("hdop" + id, 1, id, qsTr("%1 GNSS 정확도 저하").arg(n), qsTr("HDOP %1").arg(hdop.toFixed(1)), qsTr("위성 상태 확인, 주변 차폐물 확인"))
            // RC receiver (SYS_STATUS bit 0x10000) — the FC itself reports no signal from the transmitter.
            // v1.3.15: PX4 does not mark a lost RC as "present + unhealthy" (that is ArduPilot). PX4 clears "present"
            // and, where the RC is required (on the ground, manual modes), reports it "enabled + unhealthy"
            // (required but missing); where it is not required it simply disappears. So: unhealthy, or present
            // before and gone now. Not while the telemetry itself is lost (the bits are then stale).
            var rcBit = 65536
            var rcPresent = (v.sensorsPresentBits & rcBit) !== 0, rcBad = (v.sensorsUnhealthyBits & rcBit) !== 0
            var rcLost = !v.vehicleLinkManager.communicationLost && (rcBad || (!rcPresent && root._rcSeen[id] === true))
            // v1.3.24: the FC sends its status but has never reported a transmitter for 15 s — a lost transmitter
            // could not be noticed on this vehicle; say so instead of staying silent
            var since = root._firstSeen[id]
            if (!rcLost && !rcPresent && !rcBad && !v.vehicleLinkManager.communicationLost && root._rcSeen[id] !== true
                    && since !== undefined && Date.now() - since > 15000)
                add("rcnr" + id, 2, id, qsTr("%1 조종기 상태 보고 없음").arg(n), qsTr("FC가 조종기(RC) 수신 상태를 보고하지 않습니다 — 이대로면 조종기가 끊겨도 FC·GCS가 알 수 없습니다"), qsTr("조종기를 켜고 수신기 연결·캘리브레이션 확인, [조종기 점검]으로 끊김 감지 확인"))
            if (rcLost) add("rc" + id, v.flying ? 4 : 3, id, qsTr("%1 조종기(RC) 신호 끊김").arg(n), qsTr("FC가 조종기 수신 없음을 보고함 (GCS 텔레메트리는 정상) — 조종기 전원 꺼짐·거리·바인딩·수신기 문제"), v.flying ? qsTr("FC 페일세이프(RTL/LAND) 동작 확인, 조종기 전원·거리 확인") : qsTr("조종기 전원·바인딩·수신기 확인 — 조종기 없이 이륙하지 않음"))
            // v1.3.15: bit 28 (MAV_SYS_STATUS_PREARM_CHECK) is "not ready to arm", not a sensor fault (PX4 sets it whenever an arming check fails)
            if ((v.sensorsUnhealthyBits & ~rcBit & ~268435456) !== 0) add("sens" + id, v.flying ? 3 : 2, id, qsTr("%1 센서 이상").arg(n), qsTr("FC가 비정상 센서를 보고함"), qsTr("기체 설정 › 센서 확인, 비행 중이면 착륙 고려"))
        }
        if (_g) {
            var ds = mlGuard.drones
            for (var k = 0; k < ds.length; k++) {
                var d = ds[k]
                if (d.phase === "avoid") add("avoid" + d.id, 3, d.sysid, qsTr("%1 ACACT 회피 기동 중").arg(d.id), d.reason || qsTr("충돌 위험"), qsTr("기체 움직임 감시 — 조종기 개입 시 가드가 제어권을 넘김"))
                else if (d.phase === "operator") add("lock" + d.id, 2, d.sysid, qsTr("%1 운용자 제어 중").arg(d.id), qsTr("비행 모드가 바뀌어 ACACT가 이 기체에서 손을 뗌"), qsTr("미션 재개(MISSION) 시 다시 감시"))
                else if (d.phase === "lost" && mlGuard.active) add("glost" + d.id, 3, d.sysid, qsTr("%1 ACACT 텔레메트리 두절").arg(d.id), qsTr("가드가 위치를 받지 못함 — 다른 기체는 이 기체를 예측 위치로 피함"), qsTr("링크 확인 · PX4 Offboard 상실 페일세이프 확인"))
            }
            var ps = mlGuard.pairs
            for (var j = 0; j < ps.length; j++) {
                var p = ps[j]
                if (p.level >= 2) add("pair" + p.a + p.b, 4, 0, qsTr("%1·%2 비상 근접 %3 m").arg(p.a).arg(p.b).arg(p.d.toFixed(1)), qsTr("비상 이격 이내"), qsTr("회피 진행 확인 — 필요 시 전체 HOLD"))
                else if (p.level === 1) add("pair" + p.a + p.b, 2, 0, qsTr("%1·%2 충돌 예측").arg(p.a).arg(p.b), qsTr("%1초 후 최소 %2 m 예측").arg(p.tcpa.toFixed(1)).arg(p.cpa.toFixed(1)), qsTr("ACACT 회피 개입 확인"))
            }
            if (!mlGuard.active && flying >= 2) add("guardoff", 2, 0, qsTr("다기체 비행 중 ACACT 꺼짐"), qsTr("%1기 비행 중, 충돌 회피 감시 없음").arg(flying), qsTr("ACACT 콘솔에서 가드 시작 또는 고도 분리 확인"))
            if (mlGuard.opModeProblem !== "") add("opmode", 2, 0, qsTr("기체 종류 확인 필요"), mlGuard.opModeProblem, qsTr("실기체와 시뮬레이션 기체를 함께 연결하지 마세요 · 종류 확인 전이면 잠시 기다리세요"))
        }
        // v1.3.16: this PC cannot read Korean warnings aloud (recorded voice-pack clips still play)
        if (typeof mlVoice !== "undefined" && mlVoice && mlVoice.enabled && !(typeof mlUi !== "undefined" && mlUi.language === "en")) {
            if (mlVoice.ttsStatus === "noKorean")
                add("ttsko", 1, 0, qsTr("PC에 한국어 음성이 없습니다"),
                    qsTr("음성팩에 녹음이 없는 안내(예: 명령 대상 변경 문장 일부)는 영어 음성으로 읽히거나 들리지 않을 수 있음"),
                    qsTr("Windows 설정 › 시간 및 언어 › 음성 › 음성 추가 › 한국어 설치 후 GCS 재시작 (또는 음성팩 사용)"))
            else if (mlVoice.ttsStatus === "noEngine")
                add("ttsko", 1, 0, qsTr("PC 음성 엔진을 쓸 수 없습니다"),
                    qsTr("음성팩에 녹음이 없는 안내는 소리가 나지 않을 수 있음 — 화면 경고는 그대로 표시됨"),
                    qsTr("Windows: 설정 › 시간 및 언어 › 음성 확인 · Ubuntu: speech-dispatcher 설치 (또는 음성팩 사용)"))
        }
        // v1.3.15: two flight controllers with the same vehicle ID; radio pairs on one NETID (MLLinkWatch)
        if (typeof mlLinkWatch !== "undefined" && mlLinkWatch) {
            var dd = mlLinkWatch.duplicates
            for (var q = 0; q < dd.length; q++)
                add("dup" + dd[q].sysid, 3, dd[q].sysid, qsTr("기체 ID %1 중복 — 서로 다른 기체 2대").arg(dd[q].sysid),
                    qsTr("두 비행제어기가 같은 ID로 들어와 GCS가 한 기체로 합쳐 표시함 — 위치·파라미터가 섞이고 명령이 두 대 모두에 감"),
                    qsTr("한 대만 켜고 기체 ID를 다르게(1, 2…) 바꾼 뒤 재부팅 — 비행 준비 › 연결 링크 › 기체 ID 바꾸기"))
            if (mlLinkWatch.crosstalk !== "")
                add("xtalk", 2, 0, qsTr("무선모뎀 간섭 의심"), qsTr("링크 %1가 같은 기체들을 함께 받음 — 모뎀 두 쌍이 같은 NETID").arg(mlLinkWatch.crosstalk),
                    qsTr("모뎀 쌍마다 NETID를 다르게 설정하거나 모뎀 한 쌍만 사용"))
        }
        // v1.3.17: connection diagnosis (MLConnInfo) — another ground-control program, telemetry dropping again and again
        if (typeof mlConnInfo !== "undefined" && mlConnInfo) {
            var cp = mlConnInfo.problems
            for (var c = 0; c < cp.length; c++) {
                if (cp[c].key === "otherGcs")
                    add("ogcs", cp[c].level, 0, cp[c].title, cp[c].detail, cp[c].fix)
                else if (cp[c].key.indexOf("flap:") === 0) {
                    var fid = Number(cp[c].key.substring(5))
                    add("unst" + fid, 2, fid, qsTr("%1 통신 불안정").arg(MLTheme.uavName(fid)), cp[c].title + " — " + cp[c].detail, cp[c].fix)
                }
            }
        }
        if (typeof mlMap !== "undefined" && mlMap.status === "error") add("map", 1, 0, qsTr("지도 표시 불가"), mlMap.statusText, qsTr("지도 도구 › 지도 공급자에서 대체 지도 선택"))
        a.sort(function(x, y) { return y.level - x.level })
        return a
    }
    readonly property int worst: alerts.length ? alerts[0].level : 0
    readonly property int unacked: {
        var n = 0
        for (var i = 0; i < alerts.length; i++) if (!(acked[alerts[i].key] >= alerts[i].level)) n++
        return n
    }
    // ---- v1.2: raise / clear tracking, history, record, voice --------------------------------------
    property var _open: ({})                         // key → {level, title, vid, raised}
    property ListModel history: ListModel {}         // newest first: key level title vid raised cleared action
    readonly property var levelNames: ["", qsTr("정보"), qsTr("주의"), qsTr("위험"), qsTr("긴급")]
    readonly property var levelIcons: ["", "i", "!", "▲", "⛔"]
    signal raised(var a)                             // v1.3.11: a new alert (or a higher level of one)
    signal cleared(string key, var o)
    property var _spoken: ({})                        // key → ms of the last announcement
    function _now() { return Qt.formatTime(new Date(), "HH:mm:ss") }
    function _rec(level, text, vid) { if (typeof mlRecords !== "undefined") mlRecords.event(level, "ALERT", text, vid) }
    function _say(a) {
        if (!MLState.voiceAlerts || a.level < MLState.voiceMinLevel) return
        var t = Date.now()
        // the same alert at most every 30 s (conditions that flicker around a limit); v1.3.15: RC / link lost are
        // events — a new loss after a recovery is announced again (only a 3 s guard against bit flicker)
        if (MLState.rcCheckVid > 0 && a.key === "rc" + MLState.rcCheckVid) return   // v1.3.16: expected during the transmitter check
        var ev = /^(rc|link)/.test(a.key)
        if (_spoken[a.key] && t - _spoken[a.key] < (ev ? 3000 : 30000)) return
        _spoken[a.key] = t
        // v1.3: through the voice guidance (pack clip or system voice, emergency first); v1.2 path as fallback
        if (typeof mlVoice !== "undefined") mlVoice.alert(a.key, a.level, levelNames[a.level] + ". " + a.title, a.vid)
        else if (typeof mlUi !== "undefined") mlUi.say(levelNames[a.level] + ". " + a.title)
    }
    onAlertsChanged: {
        var seen = ({}), open = Object.assign({}, _open)
        for (var i = 0; i < alerts.length; i++) {
            var a = alerts[i]
            seen[a.key] = true
            var o = open[a.key]
            if (!o || a.level > o.level) {
                open[a.key] = { level: a.level, title: a.title, vid: a.vid, raised: o ? o.raised : _now() }
                history.insert(0, { key: a.key, level: a.level, title: a.title, vid: a.vid, raised: _now(), cleared: "", action: a.action })
                if (history.count > 300) history.remove(300, history.count - 300)
                _rec(a.level, qsTr("발생 · %1 — %2").arg(a.title).arg(a.cause), a.vid)
                _say(a)
                raised(a)
            } else if (a.level < o.level) {
                open[a.key].level = a.level
            }
        }
        for (var k in open) {
            if (seen[k]) continue
            for (var j = 0; j < history.count; j++) if (history.get(j).key === k && history.get(j).cleared === "") { history.setProperty(j, "cleared", _now()); break }
            _rec(0, qsTr("해제 · %1").arg(open[k].title), open[k].vid)
            cleared(k, open[k])
            delete open[k]
        }
        _open = open
    }

    function ack(key, level) { var c = Object.assign({}, acked); c[key] = level; acked = c }
    function ackAll() { var c = ({}); for (var i = 0; i < alerts.length; i++) c[alerts[i].key] = alerts[i].level; acked = c }
}
