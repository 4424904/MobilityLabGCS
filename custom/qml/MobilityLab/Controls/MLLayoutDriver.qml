import QtQuick
import QtQuick.Controls
import QtQuick.Window

import QGroundControl

// v1.3.3 layout test (ML_LAYOUT_TEST=1, CI only; tools/layout_check.sh).
// Steps the console through vehicle counts (built-in demo, 1–4), STANDARD / ADVANCED, Korean /
// English, the guided-action confirm, an ACACT warning and live window resizing. In each state
// it walks every visible text in the window and logs
//   MLLAYOUT probe {tag, w, h, texts, overlaps:[…], clipped:[…], offscreen:[…], panels:[…]}
// and asks the capture script for a screenshot ("MLTOUR shot L_<tag>"). It never sends a command
// to a vehicle: the confirm is shown and dismissed, never executed.
Item {
    id: drv
    readonly property var win: Window.window
    readonly property var guided: globals.guidedControllerFlyView
    property int  step: 0
    property var  plan: []
    property real waitUntil: 0
    property string scenario: ""

    function log(t) { console.log("MLLAYOUT " + t) }
    function shot(n) { console.log("MLTOUR shot L_" + n) }

    // ------------------------------------------------------------------------------------------
    // scan
    // ------------------------------------------------------------------------------------------
    function _isText(it) {
        return it.text !== undefined && typeof it.text === "string" && it.contentWidth !== undefined
            && it.font !== undefined && it.horizontalAlignment !== undefined && it.cursorPosition === undefined
            && it.elide !== undefined
    }
    function _isMap(it) { return it.zoomLevel !== undefined && it.center !== undefined && it.bearing !== undefined }
    function _isScroll(it) { return it.contentY !== undefined && it.contentHeight !== undefined && it.flicking !== undefined }
    function _isec(a, b) {
        var x = Math.max(a.x, b.x), y = Math.max(a.y, b.y)
        var r = Math.min(a.x + a.w, b.x + b.w), btm = Math.min(a.y + a.h, b.y + b.h)
        return (r > x && btm > y) ? { x: x, y: y, w: r - x, h: btm - y } : null
    }
    // nearest tagged ancestor (objectName), else the nearest MobilityLab / QGC component type
    function _owner(it) {
        var typ = ""
        for (var p = it, i = 0; p; p = p.parent, i++) {
            if (p.objectName && p.objectName !== "" && p.objectName !== "mainView_fly") return p.objectName
            if (typ === "" && i > 0) {
                var m = String(p).match(/^(ML[A-Za-z0-9]+|FlyView[A-Za-z0-9]*|Guided[A-Za-z0-9]*|MainStatus[A-Za-z0-9]*|FlightMode[A-Za-z0-9]*)/)
                if (m) typ = m[1]
            }
        }
        return typ
    }
    function _r(r) { return [Math.round(r.x), Math.round(r.y), Math.round(r.w), Math.round(r.h)] }

    function _key(o) { return JSON.stringify(o) }
    function _both(a, b) { var k = {}; b.forEach(function(o) { k[_key(o)] = true }); return a.filter(function(o) { return k[_key(o)] }) }
    property var _first: null
    function scan(tag) {
        _first = { tag: tag, r: _scan() }
        scanAgain.restart()
    }
    Timer {
        id: scanAgain
        interval: 400
        onTriggered: {
            var a = drv._first.r, b = drv._scan()
            var ov = drv._both(a.overlaps, b.overlaps)
            log("probe " + JSON.stringify({ tag: drv._first.tag, w: b.w, h: b.h, u: MLTheme.u, texts: b.texts,
                                            overlaps: ov.slice(0, 30), nOverlaps: ov.length,
                                            clipped: drv._both(a.clipped, b.clipped).slice(0, 30), offscreen: drv._both(a.offscreen, b.offscreen).slice(0, 30),
                                            panels: drv._both(a.panels, b.panels).slice(0, 30), elided: b.elided.slice(0, 40),
                                            vehicles: QGroundControl.multiVehicleManager.vehicles.count,
                                            mode: MLState.uiMode, lang: typeof mlUi !== "undefined" ? mlUi.language : "" }))
        }
    }
    function _scan() {
        var W = win.width, H = win.height
        var texts = [], panels = [], clipped = [], offscreen = [], seen = new Set()
        var winRect = { x: 0, y: 0, w: W, h: H }
        function walk(it, clipR, scroll, opac, path) {
            if (!it || seen.has(it)) return
            seen.add(it)
            if (!it.visible) return
            var o = opac * (it.opacity === undefined ? 1 : it.opacity)
            if (o < 0.15) return
            if (_isMap(it)) return
            if (it.objectName && it.objectName.indexOf("ml_overlap_ok") === 0) return
            // bounding box in the window (rotated items, e.g. the vertical edge tabs, included)
            var gr = it.mapToItem(null, 0, 0, it.width, it.height)
            var ir = { x: gr.x, y: gr.y, w: gr.width, h: gr.height }
            var cr = clipR
            if (it.clip) { cr = _isec(cr, ir); if (!cr) return }
            var sc = scroll || _isScroll(it)
            if (it.objectName && /^(mlbar_|mlmap_|mltoast|mlpanel_)/.test(it.objectName) && it.width > 0 && it.height > 0)
                panels.push({ n: it.objectName, r: ir, path: path })
            if (_isText(it) && it.text !== "" && it.width >= 0) {
                var over = it.elide === Text.ElideNone && it.wrapMode === Text.NoWrap && it.width > 0 && it.contentWidth > it.width + 1.5
                var cw = over ? it.contentWidth : Math.min(it.contentWidth, it.width > 0 ? it.width : it.contentWidth)
                var ch = Math.min(it.contentHeight, it.height > 0 ? Math.max(it.height, it.contentHeight) : it.contentHeight)
                var ha = it.effectiveHorizontalAlignment !== undefined ? it.effectiveHorizontalAlignment : it.horizontalAlignment
                var ox = over ? 0 : (ha === Text.AlignHCenter ? (it.width - cw) / 2 : (ha === Text.AlignRight ? it.width - cw : 0))
                var oy = it.verticalAlignment === Text.AlignVCenter ? (it.height - ch) / 2 : (it.verticalAlignment === Text.AlignBottom ? it.height - ch : 0)
                var tg = it.mapToItem(null, ox, oy, cw, ch)
                var tr = { x: tg.x, y: tg.y, w: tg.width, h: tg.height }
                if (tr.w > 1 && tr.h > 1) {
                    var vis = _isec(tr, cr)
                    if (vis) {
                        var lost = 1 - (vis.w * vis.h) / (tr.w * tr.h)
                        var label = it.text.replace(/\s+/g, " ").slice(0, 40)
                        if (!_isec(tr, winRect) || tr.x < -1 || tr.y < -1 || tr.x + tr.w > W + 1 || tr.y + tr.h > H + 1)
                            offscreen.push({ t: label, r: _r(tr), o: _owner(it) })
                        else if (lost > 0.04 && !sc)
                            clipped.push({ t: label, r: _r(tr), o: _owner(it), lost: Math.round(lost * 100) })
                        texts.push({ t: label, r: vis, o: _owner(it), path: path, trunc: !!it.truncated })
                    }
                }
            }
            var kids = it.children
            for (var i = 0; i < kids.length; i++) walk(kids[i], cr, sc, o, path + "/" + i)
        }
        walk(win.contentItem, winRect, false, 1, "c")
        if (Overlay.overlay) walk(Overlay.overlay, winRect, false, 1, "o")

        var overlaps = []
        for (var a = 0; a < texts.length; a++) {
            for (var b = a + 1; b < texts.length; b++) {
                var A = texts[a], B = texts[b]
                if (A.path.indexOf(B.path + "/") === 0 || B.path.indexOf(A.path + "/") === 0) continue
                var x = _isec(A.r, B.r)
                // stacked labels' line boxes touch by a few pixels of leading: only count real overlap
                if (!x || x.w < 2 || x.h < 2 || x.h < 0.3 * Math.min(A.r.h, B.r.h) || x.w < 0.3 * Math.min(A.r.w, B.r.w)) continue
                overlaps.push({ a: A.t, ao: A.o, ar: _r(A.r), b: B.t, bo: B.o, br: _r(B.r), area: Math.round(x.w * x.h) })
            }
        }
        var pan = []
        for (a = 0; a < panels.length; a++) {
            for (b = a + 1; b < panels.length; b++) {
                var P = panels[a], Q = panels[b]
                if (P.path.indexOf(Q.path + "/") === 0 || Q.path.indexOf(P.path + "/") === 0) continue
                x = _isec(P.r, Q.r)
                if (!x || x.w < 3 || x.h < 3) continue
                pan.push({ a: P.n, ar: _r(P.r), b: Q.n, br: _r(Q.r) })
            }
        }
        var trunc = texts.filter(function(t) { return t.trunc }).map(function(t) { return { t: t.t, o: t.o } })
        return { w: W, h: H, texts: texts.length, overlaps: overlaps, clipped: clipped, offscreen: offscreen, panels: pan, elided: trunc }
    }

    // ------------------------------------------------------------------------------------------
    // plan
    // ------------------------------------------------------------------------------------------
    readonly property var _sc: ["single", "duo", "trio", "quad"]
    function _state(n, mode, lang, extra) { return "v" + n + "_" + mode.slice(0, 3) + "_" + lang + (extra ? "_" + extra : "") }
    // screenshots for these states (the rest are probed only)
    readonly property var _shots: ["v1_sta_ko", "v2_sta_ko", "v2_adv_ko", "v3_sta_ko", "v3_sta_ko_confirm", "v4_adv_en", "v4_adv_ko_confirm",
                                   "v4_sta_ko", "v4_sta_en", "acact_sta_ko", "acact_adv_en", "resize_a", "resize_b", "resize_c", "v0_sta_ko"]

    function _build() {
        var p = []
        p.push({ d: 4, f: function() { MLState.onboardingOpen = false; MLState.setUiMode("standard"); if (typeof mlUi !== "undefined") mlUi.language = "ko" } })
        p.push({ d: 3, f: function() { probe("v0_sta_ko") } })
        for (var n = 1; n <= 4; n++) {
            (function(n) {
                p.push({ d: 3, f: function() { if (mlDemo.active) mlDemo.stop() } })
                p.push({ d: 14, f: function() { scenario = drv._sc[n - 1]; MLState.demoOpen = false; var ok = mlDemo.start(scenario); log("demo " + scenario + " " + ok + " " + mlDemo.startBlockReason()) } })
                p.push({ w: function() { return QGroundControl.multiVehicleManager.vehicles.count >= n }, max: 30 })
                ;["standard", "advanced"].forEach(function(mode) {
                    ;["ko", "en"].forEach(function(lang) {
                        p.push({ d: 3, f: function() { MLState.setUiMode(mode); mlUi.language = lang } })
                        p.push({ d: 2, f: function() { probe(drv._state(n, mode, lang)) } })
                        if ((mode === "standard" && lang === "ko") || (mode === "advanced" && n === 4)) {
                            p.push({ d: 2, f: function() { if (guided) guided.confirmAction(guided.actionStartMission) } })
                            p.push({ d: 2, f: function() { probe(drv._state(n, mode, lang, "confirm")) } })
                            p.push({ d: 1, f: function() { if (guided) guided.closeAll() } })
                        }
                    })
                })
            })(n)
        }
        // ACACT warning (4 vehicles crossing): wait for the guard to report caution or worse
        p.push({ d: 2, f: function() { MLState.setUiMode("standard"); mlUi.language = "ko" } })
        p.push({ d: 3, f: function() { MLState.demoAutoRequested = true; log("demo auto (guard + flight)") } })
        p.push({ w: function() { return typeof mlGuard !== "undefined" && MLAcactStatus.evaluate(mlGuard).level >= 2 }, max: 180 })
        ;[["standard", "ko"], ["advanced", "ko"], ["advanced", "en"], ["standard", "en"]].forEach(function(s) {
            p.push({ d: 2, f: function() { MLState.setUiMode(s[0]); mlUi.language = s[1] } })
            p.push({ d: 1, f: function() { probe("acact_" + s[0].slice(0, 3) + "_" + s[1]) } })
        })
        // live resizing: the bar and the map's top items re-plan while the window changes size
        p.push({ d: 2, f: function() { MLState.setUiMode("standard"); mlUi.language = "ko"; drv._full = { w: win.width, h: win.height } } })
        ;[["a", 0.8], ["b", 0.66], ["c", 1.0]].forEach(function(s) {
            p.push({ d: 3, f: function() { log("resize " + s[0] + " " + s[1]); win.width = Math.round(drv._full.w * s[1]); win.height = Math.round(drv._full.h * Math.max(s[1], 0.75)) } })
            p.push({ d: 2, f: function() { probe("resize_" + s[0]) } })
        })
        p.push({ d: 2, f: function() { if (mlDemo.active) mlDemo.stop() } })
        p.push({ d: 1, f: function() { log("done") } })
        return p
    }
    property var _full: ({})

    function probe(tag) {
        scan(tag)
        if (_shots.indexOf(tag) >= 0) { shot(tag); waitUntil = Math.max(waitUntil, Date.now() + 2500) }
    }

    Timer {
        id: tick
        interval: 250; repeat: true; running: false
        property real t0: 0
        onTriggered: {
            var now = Date.now()
            if (now < drv.waitUntil) return
            if (drv.step >= drv.plan.length) { stop(); return }
            var s = drv.plan[drv.step]
            if (s.w) {
                if (t0 === 0) t0 = now
                if (!s.w() && now - t0 < s.max * 1000) return
                if (!s.w()) log("wait timed out at step " + drv.step)
                t0 = 0; drv.step++; return
            }
            try { s.f() } catch (e) { log("step " + drv.step + " error " + e) }
            drv.waitUntil = Math.max(drv.waitUntil, now + s.d * 1000)
            drv.step++
        }
    }
    Timer {
        // after the start screen; the capture script has maximised the window by then
        interval: 9000; running: true
        onTriggered: {
            // Windows CI has a window manager: maximise as an operator would (Linux CI sizes the window itself)
            if (Qt.platform.os === "windows") drv.win.showMaximized()
            drv.plan = drv._build(); log("start " + drv.win.width + "x" + drv.win.height + " u " + MLTheme.u + " " + Qt.platform.os); tick.start()
        }
    }
}
