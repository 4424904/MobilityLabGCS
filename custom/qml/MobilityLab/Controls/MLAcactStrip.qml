import QtQuick
import QtQuick.Controls

// STANDARD mode: ACACT at a glance, over the top of the map.
//   ● 회피 기동 중 · D2      D1 미션 · FC   D2 ACACT 제어          [상세 ▾]
//   ACACT가 제어 중입니다. 위험하면 HOLD 또는 조종기로 개입하세요 — 운용자 조작이 우선합니다.
// State and colours come from MLAcactStatus (the guard's own published phases); the closest
// separation is the guard's value. "상세" opens the full ACACT panel.
Rectangle {
    id: root
    readonly property real u:       MLTheme.u
    readonly property bool _g:      typeof mlGuard !== "undefined"
    readonly property var  st:      MLAcactStatus.evaluate(_g ? mlGuard : null)
    readonly property color tone:   MLAcactStatus.color(st.key)
    readonly property bool  alarm:  st.level >= 3

    implicitWidth:  Math.max(headProbe.implicitWidth + 16 * u, 420 * u) + 150 * u + (_plotOn ? _plotW : 0)
    implicitHeight: Math.max(col.implicitHeight + 20 * u, _plotOn ? _plotH + 16 * u : 0)
    // v1.3.27 3D separation view (premium look, not 경량): vehicles at their positions and heights over the
    // ACACT site (guard values only), stems to the ground, pair lines coloured by risk level
    // v1.3.39 only on a tall map (a monitor): on a laptop the strip covered a third of the map, right where the
    // vehicles are — the map itself shows them there
    property bool allowPlot: true
    readonly property bool _plotOn: allowPlot && MLTheme.depth && !MLTheme.lite && _g && mlGuard.active && _drones.length > 0
    readonly property real _plotW: 210 * u
    readonly property real _plotH: 124 * u
    // v1.3.3: never taller than the map leaves (FlyView); the guidance line is the first to shorten
    property real maxHeight: 1e6
    height: Math.min(implicitHeight, Math.max(46 * u, maxHeight))
    clip: true
    radius:         MLTheme.panelRadius
    color:          alarm ? MLTheme.warningFill : MLTheme.glassStrong
    border.color:   st.key === "off" ? MLTheme.glassEdge : MLTheme.alpha(tone, 0.8)
    border.width:   alarm ? 2 : 1
    Behavior on color { ColorAnimation { duration: MLTheme.anim } }

    // v1.3.3: on a narrow map the vehicle chips wrap onto further lines instead of running out of the
    // strip; the 상세 button keeps only its icon. The wanted width is measured on a copy of the head
    // line laid out in one row (clipped away), so the strip's width never depends on its own wrapping.
    readonly property bool _narrow: width < 470 * u
    readonly property real _btnW: _narrow ? 56 * u : 150 * u
    component Dot: Item {
        width: 12 * u; height: 26 * u
        Rectangle {
            anchors.centerIn: parent
            width: 12 * u; height: width; radius: width / 2
            color: root.tone
            border.width: MLTheme.depth ? 3 * u : 0
            border.color: MLTheme.alpha(root.tone, 0.18)
            opacity: MLTheme.blinkOpacity(root.alarm, 0.3)
        }
    }
    component Tag: Text {
        height: 26 * u; verticalAlignment: Text.AlignVCenter
        text: "ACACT"
        color: MLTheme.dim
        font.family: MLTheme.mono; font.pixelSize: MLTheme.fsLabel; font.letterSpacing: 1.2 * u
    }
    component StateName: MLText {
        height: 26 * u; verticalAlignment: Text.AlignVCenter
        elide: Text.ElideNone
        text: root.st.name
        color: root.st.key === "off" ? MLTheme.label : (root.alarm ? MLTheme.warning : MLTheme.bright)
        font.pixelSize: MLTheme.fsTitle; font.weight: Font.DemiBold
    }
    // closest separation (guard value) while running
    component Closest: Row {
        visible: root._g && mlGuard.active && mlGuard.closest > 0
        height: 26 * u
        spacing: 4 * u
        MLText { anchors.baseline: dist.baseline; elide: Text.ElideNone; text: qsTr("최근접"); color: MLTheme.dim; font.pixelSize: MLTheme.fsLabel }
        Text {
            id: dist
            anchors.verticalCenter: parent.verticalCenter
            text: root._g && mlGuard.active ? mlGuard.closest.toFixed(1) : "—"
            color: MLTheme.riskColor(root._g ? mlGuard.worstLevel : 0)
            font.family: MLTheme.mono; font.pixelSize: MLTheme.fsValue; font.weight: Font.Medium
        }
        MLText { anchors.baseline: dist.baseline; elide: Text.ElideNone; text: "m"; color: MLTheme.dim; font.pixelSize: MLTheme.fsLabel }
    }
    // per-vehicle control: who has each vehicle right now
    // v1.3.9: one delegate per vehicle index, kept while the vehicle count stays the same — the guard
    // publishes a new list many times a second, and recreating the chips each time left them stacked
    // at the start of the line for a frame (layout check: "ACACT" over "D1 미션" on 4K 125 % / resizing)
    component Chip: Rectangle {
        required property int index
        readonly property var d: root._drones[index] || ({ id: "", phase: "", mode: "" })
        readonly property string who: d.phase === "avoid" ? qsTr("ACACT 제어") : (d.phase === "operator" ? qsTr("운용자") : (d.phase === "lost" ? qsTr("두절") : (d.phase === "return" ? qsTr("복귀") : (d.phase === "mission" ? qsTr("미션") : (d.phase === "ground" ? qsTr("지상") : d.mode)))))
        readonly property color c: d.phase === "avoid" || d.phase === "lost" ? MLTheme.warning : (d.phase === "operator" ? MLTheme.info : (d.phase === "return" ? MLTheme.caution : MLTheme.active))
        width: chipRow.implicitWidth + 16 * u; height: 26 * u; radius: 13 * u
        color: MLTheme.alpha(c, 0.14)
        border.color: MLTheme.alpha(c, 0.7)
        Row {
            id: chipRow
            anchors.centerIn: parent
            spacing: 6 * u
            Rectangle { anchors.verticalCenter: parent.verticalCenter; width: 4 * u; height: 14 * u; radius: 2 * u; color: MLTheme.vehicleColor(Number(String(d.id).replace("D", ""))) }
            Text { anchors.verticalCenter: parent.verticalCenter; text: d.id; color: MLTheme.text; font.family: MLTheme.mono; font.pixelSize: MLTheme.fsSmall; font.weight: Font.DemiBold }
            MLText { anchors.verticalCenter: parent.verticalCenter; elide: Text.ElideNone; text: parent.parent.who; color: parent.parent.c; font.pixelSize: MLTheme.fsSmall }
        }
    }
    readonly property var _drones: _g && mlGuard.active ? mlGuard.drones : []

    // measurement copy: one line, never seen
    Item {
        width: 0; height: 0; clip: true
        Row { id: headProbe; spacing: 12 * u; Dot { } Tag { } StateName { } Closest { } Repeater { model: root._drones.length; Chip { } } }
    }

    Canvas {
        id: plot
        visible: root._plotOn
        x: 6 * u; y: 8 * u
        width: root._plotW; height: root._plotH
        renderStrategy: Canvas.Cooperative
        property var ds: root._drones
        property var ps: root._g && mlGuard.active ? mlGuard.pairs : []
        // v1.3.36: the guard updates 20× a second; the small plot repaints at most 8× (it is a picture of
        // where the vehicles are, the numbers next to it stay live)
        property bool dirty: true
        onDsChanged: dirty = true; onPsChanged: dirty = true; onVisibleChanged: requestPaint()
        Timer { interval: 125; repeat: true; running: plot.visible; onTriggered: if (plot.dirty) { plot.dirty = false; plot.requestPaint() } }
        function pos(d, o) {
            if (d.f !== undefined && d.f !== null) return [Number(d.r) || 0, Number(d.f) || 0, Number(d.alt) || 0]
            if (d.lat === null || d.lat === undefined || !o) return null
            var kx = 111320 * Math.cos(o.lat * Math.PI / 180)
            return [(d.lon - o.lon) * kx, (d.lat - o.lat) * 110540, Number(d.alt) || 0]
        }
        onPaint: {
            var c = getContext("2d"); c.reset()
            if (!visible || ds.length === 0) return
            var u = root.u, W = width, H = height, o = null
            for (var i = 0; i < ds.length; i++) if (ds[i].lat !== null && ds[i].lat !== undefined) { o = ds[i]; break }
            var P = [], cxw = 0, cyw = 0, n = 0, zmax = 5
            for (i = 0; i < ds.length; i++) { var q = pos(ds[i], o); P.push(q); if (q) { cxw += q[0]; cyw += q[1]; zmax = Math.max(zmax, q[2]); n++ } }
            if (!n) return
            cxw /= n; cyw /= n
            var R = 12
            for (i = 0; i < P.length; i++) if (P[i]) R = Math.max(R, Math.hypot(P[i][0] - cxw, P[i][1] - cyw) * 1.25)
            var az = -0.55, ca = Math.cos(az), sa = Math.sin(az), tilt = 0.42
            var k = Math.min(W * 0.42 / R, H * 0.36 / Math.max(zmax, R * 0.5)), gx = W * 0.5, gy = H * 0.72
            function pr(x, y, z) { var X = (x - cxw) * ca - (y - cyw) * sa, Y = (x - cxw) * sa + (y - cyw) * ca; return [gx + X * k, gy - Y * k * tilt - z * k * 0.85] }
            // ground: soft disc + rings every 10 m
            var gg = c.createRadialGradient(gx, gy, 0, gx, gy, R * k)
            gg.addColorStop(0, "rgba(255,255,255,0.07)"); gg.addColorStop(1, "rgba(255,255,255,0)")
            c.save(); c.translate(gx, gy); c.scale(1, tilt); c.beginPath(); c.arc(0, 0, R * k, 0, 2 * Math.PI); c.restore(); c.fillStyle = gg; c.fill()
            c.strokeStyle = "rgba(255,255,255,0.12)"; c.lineWidth = 1
            for (var rr = 10; rr < R; rr += 10) { c.save(); c.translate(gx, gy); c.scale(1, tilt); c.beginPath(); c.arc(0, 0, rr * k, 0, 2 * Math.PI); c.restore(); c.stroke() }
            // pair lines
            for (var j = 0; j < ps.length; j++) {
                var a = -1, b = -1
                for (i = 0; i < ds.length; i++) { if (ds[i].id === ps[j].a) a = i; if (ds[i].id === ps[j].b) b = i }
                if (a < 0 || b < 0 || !P[a] || !P[b]) continue
                var A = pr(P[a][0], P[a][1], P[a][2]), B = pr(P[b][0], P[b][1], P[b][2])
                c.setLineDash([3, 3]); c.beginPath(); c.moveTo(A[0], A[1]); c.lineTo(B[0], B[1])
                c.strokeStyle = ps[j].level >= 2 ? String(MLTheme.warning) : (ps[j].level >= 1 ? String(MLTheme.caution) : "rgba(255,255,255,0.55)"); c.lineWidth = ps[j].level ? 1.8 : 1.2; c.stroke(); c.setLineDash([])
            }
            // vehicles: shadow, stem, body
            for (i = 0; i < ds.length; i++) {
                if (!P[i]) continue
                var col = String(MLTheme.vehicleColor(ds[i].sysid)), G = pr(P[i][0], P[i][1], 0), T = pr(P[i][0], P[i][1], P[i][2])
                c.save(); c.translate(G[0], G[1]); c.scale(1, tilt); c.beginPath(); c.arc(0, 0, 6 * u, 0, 2 * Math.PI); c.restore()
                c.fillStyle = "rgba(0,0,0,0.45)"; c.fill()
                c.beginPath(); c.moveTo(G[0], G[1]); c.lineTo(T[0], T[1]); c.strokeStyle = col; c.globalAlpha = 0.6; c.lineWidth = 1.2; c.stroke(); c.globalAlpha = 1
                if (ds[i].own || ds[i].phase === "avoid") { c.beginPath(); c.arc(T[0], T[1], 13 * u, 0, 2 * Math.PI); c.fillStyle = "rgba(229,72,77,0.16)"; c.fill(); c.strokeStyle = "rgba(229,72,77,0.7)"; c.lineWidth = 1; c.stroke() }
                c.beginPath(); c.arc(T[0], T[1], 5.5 * u, 0, 2 * Math.PI); c.fillStyle = "rgba(0,0,0,0.6)"; c.fill()
                c.beginPath(); c.arc(T[0], T[1], 4.2 * u, 0, 2 * Math.PI); c.fillStyle = col; c.fill(); c.strokeStyle = "#FFFFFF"; c.lineWidth = 1.2; c.stroke()
                c.font = (10 * u) + "px '" + MLTheme.mono + "'"; c.textBaseline = "middle"; c.textAlign = "left"
                var lab = ds[i].id + (P[i][2] !== null ? " · " + Math.round(P[i][2]) + "m" : "")
                c.fillStyle = "rgba(10,12,15,0.7)"; var tw = c.measureText(lab).width; c.fillRect(T[0] + 8 * u, T[1] - 15 * u, tw + 8 * u, 14 * u)
                c.fillStyle = col; c.fillText(lab, T[0] + 12 * u, T[1] - 8 * u)
            }
        }
    }

    Column {
        id: col
        x: (root._plotOn ? root._plotW + 12 * u : 16 * u); y: 10 * u
        width: root.width - x - root._btnW
        spacing: 6 * u
        Flow {
            id: flowRow
            width: col.width
            spacing: 12 * u
            Dot { }
            Tag { }
            StateName { }
            Closest { }
            Repeater { model: root._drones.length; Chip { } }
        }
        MLText {
            width: col.width
            visible: text !== ""
            text: root.st.action
            wrapMode: Text.WordWrap
            maximumLineCount: root.maxHeight < 1e5 ? Math.max(1, Math.floor((root.maxHeight - 20 * u - flowRow.height - 6 * u) / (MLTheme.fsSmall * 1.4))) : 6
            elide: Text.ElideRight
            color: root.alarm ? MLTheme.text : MLTheme.label
            font.pixelSize: MLTheme.fsSmall
        }
    }

    MLIconButton {
        anchors.right: parent.right; anchors.rightMargin: 8 * u
        anchors.top: parent.top; anchors.topMargin: 8 * u
        size: 30 * u
        label: root._narrow ? "" : (MLState.acactDetailOpen ? qsTr("상세 닫기") : qsTr("상세"))
        glyph: "≡"
        checked: MLState.acactDetailOpen
        tip: qsTr("ACACT 상세 — 쌍별 이격·예측, 기체별 개입 사유, 타임라인")
        onClicked: MLState.acactDetailOpen = !MLState.acactDetailOpen
    }
    MLPanelChrome { radius: MLTheme.panelRadius; accent: root.st.key === "off" ? MLTheme.accent : root.tone }
}
