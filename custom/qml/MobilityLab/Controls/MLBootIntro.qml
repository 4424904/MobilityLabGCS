import QtQuick

import QGroundControl

// v1.3.27 start-up intro (about 2.6 s, once per launch): a beam opens, thin rings and a bearing scale draw
// on, the logo lights, the wordmark gathers, the GCS's own start-up items are checked, then the rings open
// out and the console is revealed. Any key or click skips it. 설정 › 시작 화면 turns it off; 성능 모드 경량
// shows only a short logo. The check lines show the GCS software's own state (settings, map, voice pack,
// ACACT module, link listening, records folder) — never any vehicle state.
Item {
    id: root
    anchors.fill: parent
    readonly property real u: MLTheme.u
    readonly property bool lite: MLTheme.lite
    readonly property real dur: lite ? 1.1 : 2.6
    property real t: 0
    property bool running: false
    signal finished()

    visible: running
    focus: running

    function start() {
        running = true
        root.forceActiveFocus()
        anim.restart()
    }
    function skip() { anim.stop(); _end() }
    function _end() { running = false; finished() }

    NumberAnimation on t { id: anim; running: false; from: 0; to: root.dur; duration: root.dur * 1000; onFinished: root._end() }

    Keys.onPressed: (e) => { root.skip(); e.accepted = true }
    MouseArea { anchors.fill: parent; onClicked: root.skip(); hoverEnabled: true }

    function cl(x) { return Math.max(0, Math.min(1, x)) }
    function ph(s, d) { return cl((t - s) / d) }
    function eo(x) { return 1 - Math.pow(1 - x, 3) }
    readonly property real out: lite ? eo(ph(0.75, 0.35)) : eo(ph(1.95, 0.6))

    // ---- veil --------------------------------------------------------------------------------------
    Rectangle {
        anchors.fill: parent
        opacity: 1 - root.out
        gradient: Gradient {
            GradientStop { position: 0.0; color: "#050607" }
            GradientStop { position: 0.45; color: "#0B0D10" }
            GradientStop { position: 1.0; color: "#020203" }
        }
    }

    // ---- rings, scale, sweep, beam (one canvas) --------------------------------------------------
    Canvas {
        id: cv
        anchors.fill: parent
        renderStrategy: Canvas.Cooperative
        opacity: 1 - root.out
        property real tt: root.t
        onTtChanged: requestPaint()
        onPaint: {
            var c = getContext("2d"), t = root.t
            c.reset()
            if (root.lite) return
            var K = Math.min(width, height) / 1080, CX = width / 2, CY = height * 0.39
            var sc = 1 + 0.9 * root.out
            c.save(); c.translate(CX, CY); c.scale(sc * K, sc * K)
            // centre glow
            var g = c.createRadialGradient(0, 0, 0, 0, 0, 260)
            g.addColorStop(0, "rgba(156,203,234," + (0.2 * root.ph(0.15, 0.6)) + ")"); g.addColorStop(1, "rgba(156,203,234,0)")
            c.fillStyle = g; c.fillRect(-260, -260, 520, 520)
            // beam
            var a = root.eo(root.ph(0, 0.45)), af = 1 - root.ph(0.35, 0.5)
            if (af > 0 && a > 0) {
                var bg = c.createLinearGradient(-700 * a, 0, 700 * a, 0)
                bg.addColorStop(0, "rgba(156,203,234,0)"); bg.addColorStop(0.5, "rgba(232,244,255," + af + ")"); bg.addColorStop(1, "rgba(156,203,234,0)")
                c.fillStyle = bg; c.fillRect(-700 * a, -1, 1400 * a, 2)
            }
            // rings drawing on
            var rings = [[118, .55], [150, .18], [206, .3], [288, .12]]
            for (var i = 0; i < rings.length; i++) {
                var p = root.eo(root.ph(0.25 + 0.09 * i, 0.55))
                if (p <= 0) continue
                var st = -Math.PI / 2 + i * 0.4
                c.beginPath(); c.arc(0, 0, rings[i][0], st, st + 2 * Math.PI * p)
                c.strokeStyle = "rgba(220,232,242," + rings[i][1] + ")"; c.lineWidth = 1; c.stroke()
            }
            // tick ring
            var tp = root.eo(root.ph(0.55, 0.6))
            if (tp > 0) {
                c.save(); c.rotate(t * 6 * Math.PI / 180)
                for (var k = 0; k < 180 * tp; k++) {
                    var an = k * 2 * Math.PI / 180, L = k % 15 === 0 ? 12 : (k % 5 === 0 ? 7 : 4)
                    c.beginPath(); c.moveTo(Math.cos(an) * 236, Math.sin(an) * 236); c.lineTo(Math.cos(an) * (236 + L), Math.sin(an) * (236 + L))
                    c.strokeStyle = "rgba(220,232,242," + (k % 15 === 0 ? 0.55 : 0.22) + ")"; c.lineWidth = 1; c.stroke()
                }
                c.restore()
            }
            // rotating arc segments
            var ap = root.eo(root.ph(0.7, 0.5))
            if (ap > 0) {
                c.save(); c.rotate((40 + t * 38) * Math.PI / 180); c.lineCap = "round"
                var segs = [[0, 0.9, .9], [2.1, 2.5, .5], [3.6, 4.9, .75]]
                for (var s = 0; s < 3; s++) { c.beginPath(); c.arc(0, 0, 262, segs[s][0], segs[s][1]); c.strokeStyle = "rgba(156,203,234," + segs[s][2] * ap + ")"; c.lineWidth = 2; c.stroke() }
                c.restore()
                c.save(); c.rotate((-20 - t * 24) * Math.PI / 180)
                c.beginPath(); c.arc(0, 0, 176, 0.3, 1.1); c.strokeStyle = "rgba(237,235,231," + 0.55 * ap + ")"; c.lineWidth = 1.2; c.stroke()
                c.beginPath(); c.arc(0, 0, 176, 3.4, 4.6); c.strokeStyle = "rgba(237,235,231," + 0.35 * ap + ")"; c.stroke()
                c.restore()
            }
            // sweep
            var sp = root.eo(root.ph(0.8, 0.5)) * 0.6
            if (sp > 0) {
                c.save(); c.rotate((-90 + t * 140) * Math.PI / 180)
                c.beginPath(); c.moveTo(0, 0); c.arc(0, 0, 204, -0.5, 0); c.closePath()
                var sg = c.createLinearGradient(0, -100, 204, 0); sg.addColorStop(0, "rgba(156,203,234,0)"); sg.addColorStop(1, "rgba(156,203,234," + 0.22 * sp + ")")
                c.fillStyle = sg; c.fill()
                c.beginPath(); c.moveTo(0, 0); c.lineTo(204, 0); c.strokeStyle = "rgba(207,230,247," + 0.5 * sp + ")"; c.lineWidth = 1; c.stroke()
                c.restore()
            }
            // bearing labels
            var lp = root.ph(1.0, 0.4)
            if (lp > 0) {
                c.fillStyle = "rgba(94,100,109," + lp + ")"; c.font = "10px '" + MLTheme.mono + "'"; c.textAlign = "center"; c.textBaseline = "middle"
                c.fillText("000", 0, -322); c.fillText("090", 322, 0); c.fillText("180", 0, 322); c.fillText("270", -322, 0)
            }
            c.restore()
        }
    }

    // ---- logo + wordmark --------------------------------------------------------------------------
    readonly property real _k: Math.min(width, height) / 1080
    Image {
        id: logo
        source: "/MobilityLab/logo.svg"
        sourceSize.width: 512; sourceSize.height: 512
        width: 224 * root._k; height: width
        x: (root.width - width) / 2; y: root.height * 0.39 - height / 2
        smooth: true; mipmap: true
        opacity: (root.lite ? root.eo(root.ph(0, 0.35)) : root.eo(root.ph(0.6, 0.6))) * (1 - root.out)
        scale: (0.9 + 0.1 * root.eo(root.lite ? root.ph(0, 0.4) : root.ph(0.6, 0.7))) * (1 + 0.5 * root.out)
    }
    Column {
        anchors.horizontalCenter: parent.horizontalCenter
        y: root.height * (root.lite ? 0.6 : 0.765)
        spacing: 14 * root._k
        opacity: (root.lite ? root.ph(0.15, 0.3) : root.eo(root.ph(1.05, 0.5))) * (1 - root.out)
        Text {
            anchors.horizontalCenter: parent.horizontalCenter
            text: "MOBILITY LAB"
            color: "#EDEBE7"
            font.family: MLTheme.sans; font.pixelSize: 26 * root._k; font.weight: Font.Medium
            font.letterSpacing: (root.lite ? 0.5 : (1.1 - 0.6 * root.eo(root.ph(1.05, 0.5)))) * 26 * root._k
        }
        Text {
            anchors.horizontalCenter: parent.horizontalCenter
            text: "GROUND CONTROL STATION · " + (typeof mlVersion !== "undefined" ? mlVersion : "")
            color: "#8D939B"
            opacity: root.lite ? 1 : root.ph(1.3, 0.35)
            font.family: MLTheme.mono; font.pixelSize: 12 * root._k; font.letterSpacing: 4.8 * root._k
        }
    }

    // ---- the GCS's own start-up checks -----------------------------------------------------------
    readonly property var checks: {
        var out = []
        out.push([qsTr("설정 불러옴"), "OK", MLTheme.active])
        var fm = QGroundControl.settingsManager.flightMapSettings
        out.push([qsTr("지도 · %1").arg(fm ? fm.mapProvider.rawValue + " " + fm.mapType.rawValue : "—"), "OK", MLTheme.active])
        if (typeof mlVoice !== "undefined") {
            var pk = mlVoice.pack, nm = ""
            for (var i = 0; i < mlVoice.packs.length; i++) if (mlVoice.packs[i].id === pk) nm = mlVoice.packs[i].name
            out.push([qsTr("음성 안내 · %1").arg(mlVoice.enabled ? (nm !== "" ? nm : qsTr("시스템 음성")) : qsTr("꺼짐")), mlVoice.enabled ? "OK" : "OFF", mlVoice.enabled ? MLTheme.active : MLTheme.dim])
        }
        out.push([qsTr("ACACT 모듈"), typeof mlGuard !== "undefined" ? "READY" : "—", typeof mlGuard !== "undefined" ? MLTheme.accent : MLTheme.dim])
        var ac = typeof mlSystem !== "undefined" ? mlSystem.autoConnectState() : ({})
        var on = !!(ac.udp || ac.pixhawk || ac.sik)
        out.push([qsTr("기체 연결 대기 · %1").arg([ac.udp ? "UDP" : "", ac.pixhawk || ac.sik ? qsTr("시리얼") : ""].filter(function (x) { return x !== "" }).join(" / ") || qsTr("자동 연결 꺼짐")),
                  on ? "LISTENING" : "OFF", on ? MLTheme.caution : MLTheme.dim])
        var rd = typeof mlRecords !== "undefined" ? mlRecords.baseDir : ""
        out.push([qsTr("비행 기록 폴더"), rd !== "" ? "OK" : "—", rd !== "" ? MLTheme.active : MLTheme.dim])
        return out
    }
    Column {
        visible: !root.lite
        x: 120 * root._k; anchors.bottom: parent.bottom; anchors.bottomMargin: 110 * root._k
        width: 540 * root._k
        Repeater {
            model: root.checks
            Item {
                readonly property real st: 0.75 + index * 0.16
                readonly property bool done: root.t > st + 0.12
                width: parent.width; height: 28 * root._k
                opacity: root.ph(st, 0.12) * (1 - root.out)
                Text { id: k1; anchors.verticalCenter: parent.verticalCenter; text: modelData[0]; color: "#8D939B"; font.family: MLTheme.sans; font.pixelSize: 13 * root._k }
                Rectangle { anchors.verticalCenter: parent.verticalCenter; x: k1.width + 10 * root._k; width: parent.width - k1.width - st2.width - 24 * root._k; height: 1; color: "#22262C" }
                Text { id: st2; anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter; text: done ? modelData[1] : "···"; color: done ? modelData[2] : "#5E646D"; font.family: MLTheme.mono; font.pixelSize: 12 * root._k; font.letterSpacing: 1 * root._k }
            }
        }
    }
    Text {
        anchors.right: parent.right; anchors.top: parent.top; anchors.margins: 40 * root._k
        text: qsTr("아무 키나 누르면 건너뜀")
        color: "#5E646D"; font.family: MLTheme.sans; font.pixelSize: 12 * root._k
        opacity: root.ph(0.3, 0.3) * (1 - root.out)
    }
}
