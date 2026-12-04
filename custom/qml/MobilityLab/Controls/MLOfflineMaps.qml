import QtQuick
import QtQuick.Controls
import QtPositioning

import QGroundControl
import QGroundControl.Controls

// v1.3.7 offline maps for the field, opened from the Plan view bar and the flight map tools.
//   [현재 지도 저장]  the visible map area with the map provider / type in use; zoom range picked
//                    automatically (from a little wider than the current zoom up to the most detail
//                    that stays within the tile limit), name from the nearest test-site favourite
//   [오프라인 지도]    saved maps: pick one → that map type is applied and both maps (plan and flight
//                    share QGC's map position) move to it · progress · stop / resume · delete
//                    · export the checked maps to a file · import a file
// Everything goes through QGC's own map engine (QGCMapEngineManager): the same tile cache, the same
// download limits and the same .qgctiledb files as Settings › 지도 › 오프라인 지도, which keeps working.
// The map shows cached tiles by itself when the network is gone — nothing has to be "loaded".
Popup {
    id: root
    property var map                         // the FlightMap shown under the popup
    property string mode: "list"            // save · list
    readonly property real u: MLTheme.u
    readonly property var  mgr: QGroundControl.mapEngineManager
    readonly property var  _fm: QGroundControl.settingsManager.flightMapSettings
    readonly property var  _app: QGroundControl.settingsManager.appSettings
    readonly property var  _off: QGroundControl.settingsManager.offlineMapsSettings
    readonly property string mapName: _fm.mapProvider.rawValue + " " + _fm.mapType.rawValue
    readonly property bool  mapOk: mgr.mapList.indexOf(mapName) >= 0
    // tiles per saved map: QGC's own limit, kept to a size a laptop downloads in a few minutes
    readonly property int   tileLimit: Math.min(_off ? _off.maxTilesForDownload.rawValue : 100000, 30000)
    readonly property int   zoomCap: _off ? Math.min(20, _off.maxZoomLevelDownload.rawValue) : 19

    readonly property int userSetCount: {
        var l = mgr.tileSets, n = 0
        if (!l) return 0
        for (var i = 0; i < l.count; i++) if (!l.get(i).defaultSet) n++
        return n
    }

    property int minZ: 13
    property int maxZ: 18
    property bool tooWide: false
    property var box: null                   // { lon0, lat0, lon1, lat1 }
    property string note: ""

    function openSave() { mode = "save"; _prepareSave(); open() }
    function openList() { mode = "list"; ensureLoaded(); open() }

    function ensureLoaded() {
        if (!MLState.offlineSetsLoaded) { mgr.loadTileSets(); MLState.offlineSetsLoaded = true }
    }

    x: parent ? Math.round((parent.width - width) / 2) : 0
    y: parent ? Math.max(8 * u, Math.round((parent.height - height) / 3)) : 0
    width: Math.min(460 * u, parent ? parent.width - 24 * u : 460 * u)
    height: Math.min(body.implicitHeight + 2 * padding, parent ? parent.height - 16 * u : 800 * u)
    padding: 14 * u
    modal: false
    focus: true
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutsideParent
    background: Rectangle { color: MLTheme.panelSolid; radius: MLTheme.panelRadius; border.color: MLTheme.lineStrong }

    // ---- save: area · zoom · size ------------------------------------------------------------------
    function _viewBox() {
        if (!map || map.width < 2 || map.height < 2) return null
        var c0 = map.toCoordinate(Qt.point(0, 0), false)
        var c1 = map.toCoordinate(Qt.point(map.width - 1, map.height - 1), false)
        if (!c0.isValid || !c1.isValid) return null
        // zoomed far out the corners fall off the world: keep them on it (tile counts stay real)
        function cl(v, a) { return Math.max(-a, Math.min(a, v)) }
        return { lon0: cl(c0.longitude, 179.999), lat0: cl(c0.latitude, 85.05), lon1: cl(c1.longitude, 179.999), lat1: cl(c1.latitude, 85.05) }
    }
    function _count(lo, hi) {
        if (!box || !mapOk) return 0
        mgr.updateForCurrentView(box.lon0, box.lat0, box.lon1, box.lat1, lo, hi, mapName)
        return mgr.tileCount
    }
    function _autoZoom() {
        var base = Math.max(1, Math.min(zoomCap, Math.round(map.zoomLevel)))
        minZ = Math.max(1, base - 3)                    // a little wider than what is on the screen
        tooWide = false
        for (var hi = Math.min(zoomCap, Math.max(base + 4, 18)); hi >= base; hi--) {
            if (_count(minZ, hi) <= tileLimit) { maxZ = hi; return }
        }
        maxZ = base
        tooWide = _count(minZ, maxZ) > tileLimit
    }
    function _nearestFavorite() {
        if (typeof mlMap === "undefined" || !map) return ""
        var best = "", bestD = 3000, c = map.center
        for (var i = 0; i < mlMap.favorites.length; i++) {
            var f = mlMap.favorites[i]
            var d = c.distanceTo(QtPositioning.coordinate(f.lat, f.lon))
            if (d < bestD) { bestD = d; best = f.name }
        }
        return best
    }
    function _uniqueName(base) {
        var n = base, k = 2
        while (mgr.findName(n)) n = base + " (" + (k++) + ")"
        return n
    }
    function _prepareSave() {
        ensureLoaded()
        note = ""
        box = _viewBox()
        if (!box) { note = qsTr("지도가 아직 준비되지 않았습니다"); return }
        _autoZoom()
        var fav = _nearestFavorite()
        nameField.text = _uniqueName(fav !== "" ? fav : qsTr("시험장 %1").arg(Qt.formatDateTime(new Date(), "MMdd-HHmm")))
    }
    function _recount() { if (box) { if (minZ > maxZ) maxZ = minZ; tooWide = _count(minZ, maxZ) > tileLimit } }
    function _startDownload() {
        var name = nameField.text.trim()
        if (name === "") { note = qsTr("이름을 입력하세요"); return }
        if (mgr.findName(name)) { note = qsTr("같은 이름의 저장 지도가 있습니다"); return }
        mgr.fetchElevation = elevBox.on
        if (_count(minZ, maxZ) <= 0) { note = qsTr("받을 타일이 없습니다"); return }
        mgr.startDownload(name, mapName)
        console.log("MLOFFLINE save " + name + " " + mapName + " z" + minZ + "-" + maxZ)
        mode = "list"
        note = qsTr("'%1' 받는 중 — 진행 상황은 아래 목록에서 볼 수 있습니다. 창을 닫아도 계속 받습니다.").arg(name)
    }

    // ---- list: apply ---------------------------------------------------------------------------------
    function providerOf(mapTypeStr) {
        var best = ""
        var list = mgr.mapProviderList
        for (var i = 0; i < list.length; i++)
            if (mapTypeStr.indexOf(list[i] + " ") === 0 && list[i].length > best.length) best = list[i]
        return best
    }
    function applySet(s) {
        var p = providerOf(s.mapTypeStr)
        if (p !== "") {
            _fm.mapProvider.rawValue = p
            _fm.mapType.rawValue = s.mapTypeStr.substring(p.length + 1)
        }
        if (!map) return
        var lat = (s.topleftLat + s.bottomRightLat) / 2, lon = (s.topleftLon + s.bottomRightLon) / 2
        var lonSpan = Math.max(1e-6, Math.abs(s.bottomRightLon - s.topleftLon))
        var latSpan = Math.max(1e-6, Math.abs(s.topleftLat - s.bottomRightLat) / Math.cos(lat * Math.PI / 180))
        var z = Math.min(Math.log(360 * map.width / (256 * lonSpan)), Math.log(360 * map.height / (256 * latSpan))) / Math.LN2
        z = Math.max(s.minZoom, Math.min(s.maxZoom, Math.floor(z * 10) / 10))
        var c = QtPositioning.coordinate(lat, lon)
        if (MLState.mapFollow) MLState.mapFollowPaused = true          // looking at the site, not the vehicle
        QGroundControl.settingsManager.flyViewSettings.keepMapCenteredOnVehicle.rawValue = false
        map.center = c
        map.zoomLevel = z
        QGroundControl.flightMapPosition = c                             // the other view opens here too
        QGroundControl.flightMapZoom = z
        console.log("MLOFFLINE apply " + s.name + " " + s.mapTypeStr)
        note = qsTr("'%1' 적용 — %2").arg(s.name).arg(s.mapTypeStr)
    }

    // ---- import / export ----------------------------------------------------------------------------
    // import action of QGC's map engine: 0 none · 1 importing · 2 exporting · 3 done
    readonly property bool busyIO: mgr.importAction === 1 || mgr.importAction === 2
    readonly property int  checkedCount: mgr.selectedCount
    QGCFileDialog {
        id: fileDialog
        folder: root._app.missionSavePath
        nameFilters: [ qsTr("오프라인 지도 (*.%1)").arg(defaultSuffix) ]
        defaultSuffix: root._app.tilesetFileExtension
        onAcceptedForSave: (file) => { close(); if (root.mgr.exportSets(file)) root.note = qsTr("내보내는 중…") }
        onAcceptedForLoad: (file) => { close(); if (root.mgr.importSets(file)) root.note = qsTr("가져오는 중…") }
    }
    Connections {
        target: root.mgr
        function onImportActionChanged() {
            if (root.mgr.importAction === 3) {
                root.note = qsTr("완료했습니다")
                root.mgr.resetAction()
                root.mgr.loadTileSets()
            }
        }
        function onErrorMessageChanged() { if (root.mgr.errorMessage !== "") root.note = root.mgr.errorMessage }
    }

    contentItem: Flickable {
        clip: true
        contentWidth: width
        contentHeight: body.implicitHeight
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

        Column {
            id: body
            width: parent.width - 6 * root.u
            spacing: 10 * root.u

            // header: two tabs + close
            Item {
                width: parent.width; height: 34 * root.u
                Row {
                    spacing: 6 * root.u
                    anchors.verticalCenter: parent.verticalCenter
                    MLIconButton { size: 32 * root.u; glyph: "⇩"; label: qsTr("현재 지도 저장"); checked: root.mode === "save"; onClicked: { root.mode = "save"; root._prepareSave() } }
                    MLIconButton { size: 32 * root.u; glyph: "☰"; label: qsTr("저장된 지도"); checked: root.mode === "list"; onClicked: { root.mode = "list"; root.ensureLoaded() } }
                }
                MLIconButton { anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter; size: 30 * root.u; glyph: "✕"; onClicked: root.close() }
            }
            Rectangle { width: parent.width; height: 1; color: MLTheme.line }

            // ===== save =====
            Column {
                visible: root.mode === "save"
                width: parent.width
                spacing: 8 * root.u
                MLText {
                    width: parent.width; wrapMode: Text.WordWrap; elide: Text.ElideNone
                    font.pixelSize: MLTheme.fsLabel; color: MLTheme.dim
                    text: qsTr("지금 화면에 보이는 지역을 저장합니다. 지도를 시험장으로 옮기고 확대한 뒤 저장하세요. 인터넷이 없는 곳에서는 저장한 지도가 자동으로 표시됩니다.")
                }
                MLText { text: qsTr("이름"); font.pixelSize: MLTheme.fsLabel; color: MLTheme.dim }
                MLTextField { id: nameField; width: parent.width; selectByMouse: true }
                Row {
                    spacing: 8 * root.u
                    MLText { width: 90 * root.u; text: qsTr("지도"); font.pixelSize: MLTheme.fsLabel; color: MLTheme.dim; anchors.verticalCenter: parent.verticalCenter }
                    MLText { text: root.mapName; font.pixelSize: MLTheme.fsSmall; color: root.mapOk ? MLTheme.text : MLTheme.caution; anchors.verticalCenter: parent.verticalCenter }
                }
                Row {
                    spacing: 8 * root.u
                    MLText { width: 90 * root.u; text: qsTr("확대 단계"); font.pixelSize: MLTheme.fsLabel; color: MLTheme.dim; anchors.verticalCenter: parent.verticalCenter }
                    MLIconButton { size: 26 * root.u; glyph: "−"; enabledState: root.minZ > 1; onClicked: { root.minZ--; root._recount() } }
                    Text { width: 26 * root.u; horizontalAlignment: Text.AlignHCenter; anchors.verticalCenter: parent.verticalCenter; text: root.minZ; color: MLTheme.text; font.family: MLTheme.mono; font.pixelSize: MLTheme.fsSmall }
                    MLIconButton { size: 26 * root.u; glyph: "+"; enabledState: root.minZ < root.maxZ; onClicked: { root.minZ++; root._recount() } }
                    MLText { text: "~"; anchors.verticalCenter: parent.verticalCenter; color: MLTheme.dim }
                    MLIconButton { size: 26 * root.u; glyph: "−"; enabledState: root.maxZ > root.minZ; onClicked: { root.maxZ--; root._recount() } }
                    Text { width: 26 * root.u; horizontalAlignment: Text.AlignHCenter; anchors.verticalCenter: parent.verticalCenter; text: root.maxZ; color: MLTheme.text; font.family: MLTheme.mono; font.pixelSize: MLTheme.fsSmall }
                    MLIconButton { size: 26 * root.u; glyph: "+"; enabledState: root.maxZ < root.zoomCap; onClicked: { root.maxZ++; root._recount() } }
                    MLIconButton { size: 26 * root.u; label: qsTr("자동"); onClicked: { root._autoZoom() } }
                }
                Row {
                    spacing: 8 * root.u
                    MLText { width: 90 * root.u; text: qsTr("예상 크기"); font.pixelSize: MLTheme.fsLabel; color: MLTheme.dim; anchors.verticalCenter: parent.verticalCenter }
                    MLText {
                        anchors.verticalCenter: parent.verticalCenter
                        text: root.box ? qsTr("타일 %1개 · %2").arg(root.mgr.tileCountStr).arg(root.mgr.tileSizeStr) : "—"
                        font.pixelSize: MLTheme.fsSmall; color: root.tooWide ? MLTheme.warning : MLTheme.text
                    }
                }
                MLText {
                    visible: root.tooWide
                    width: parent.width; wrapMode: Text.WordWrap; elide: Text.ElideNone
                    font.pixelSize: MLTheme.fsLabel; color: MLTheme.warning
                    text: qsTr("범위가 너무 넓습니다 (최대 타일 %1개). 지도를 더 확대하거나 최대 확대 단계를 낮추세요.").arg(root.tileLimit)
                }
                MLIconButton {
                    id: elevBox
                    property bool on: true
                    readonly property bool checkedState: on
                    size: 28 * root.u
                    glyph: on ? "✓" : ""
                    checked: on
                    label: qsTr("고도 데이터도 받기 (지형 고도 표시용)")
                    onClicked: on = !on
                }
                Row {
                    spacing: 8 * root.u
                    MLIconButton {
                        size: 34 * root.u; glyph: "⇩"; label: qsTr("이 지역 저장"); tone: MLTheme.active; checked: enabledState
                        enabledState: !!root.box && root.mapOk && !root.tooWide && nameField.text.trim() !== ""
                        onClicked: if (enabledState) root._startDownload()
                    }
                    MLIconButton { size: 34 * root.u; glyph: "↻"; label: qsTr("화면 다시 읽기"); onClicked: root._prepareSave() }
                }
            }

            // ===== list =====
            Column {
                visible: root.mode === "list"
                width: parent.width
                spacing: 6 * root.u
                MLText {
                    visible: root.userSetCount === 0
                    width: parent.width; wrapMode: Text.WordWrap; elide: Text.ElideNone
                    font.pixelSize: MLTheme.fsSmall; color: MLTheme.dim
                    text: qsTr("저장된 지도가 없습니다. 인터넷이 되는 곳에서 시험장을 화면에 띄우고 [현재 지도 저장]을 누르세요.")
                }
                Repeater {
                    id: setsRepeater
                    model: root.mgr.tileSets
                    delegate: Rectangle {
                        id: setRow
                        required property var object
                        readonly property var s: object
                        readonly property real pct: s.totalTileCount > 0 ? Math.min(100, 100 * s.savedTileCount / s.totalTileCount) : 0
                        property bool confirmDel: false
                        visible: !s.defaultSet
                        width: parent ? parent.width : 0
                        height: visible ? rowCol.implicitHeight + 16 * root.u : 0
                        radius: 6 * root.u
                        color: MLTheme.tile
                        border.color: s.mapTypeStr === root.mapName && root.map && MLTheme.covers(s, root.map.center) ? MLTheme.accent : MLTheme.line
                        Timer { id: delTimer; interval: 3000; onTriggered: setRow.confirmDel = false }
                        // export pick (QGC's own selection flag of the tile set)
                        Rectangle {
                            id: pick
                            x: 10 * root.u; y: 10 * root.u
                            width: 18 * root.u; height: width; radius: 4 * root.u
                            color: s.selected ? MLTheme.accent : "transparent"
                            border.color: s.selected ? MLTheme.accent : MLTheme.lineStrong
                            border.width: 1.5
                            Text { anchors.centerIn: parent; visible: s.selected; text: "✓"; color: MLTheme.onAccent; font.pixelSize: 13 * root.u; font.bold: true }
                            MouseArea {
                                id: pickMa
                                anchors.fill: parent; anchors.margins: -6 * root.u
                                hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                onClicked: s.selected = !s.selected
                            }
                            ToolTip.visible: pickMa.containsMouse && MLState.helpTips; ToolTip.text: qsTr("내보낼 지도로 선택")
                        }
                        Column {
                            id: rowCol
                            x: pick.x + pick.width + 10 * root.u; y: 8 * root.u
                            width: parent.width - x - 8 * root.u
                            spacing: 4 * root.u
                            MLText { text: s.name; font.pixelSize: MLTheme.fsSmall; font.weight: Font.DemiBold; width: parent.width }
                            MLText {
                                width: parent.width; font.pixelSize: MLTheme.fsLabel; color: MLTheme.dim
                                text: (root.providerOf(s.mapTypeStr) !== "" ? s.mapTypeStr : qsTr("고도 데이터 (%1)").arg(s.mapTypeStr)) + " · " + qsTr("확대 %1~%2").arg(s.minZoom).arg(s.maxZoom) + " · " + (s.complete ? s.totalTilesSizeStr : s.savedTileSizeStr + " / " + s.totalTilesSizeStr)
                            }
                            Row {
                                spacing: 8 * root.u
                                Rectangle { anchors.verticalCenter: parent.verticalCenter; width: 8 * root.u; height: width; radius: width / 2; color: s.complete ? MLTheme.active : (s.downloading ? MLTheme.accent : MLTheme.caution) }
                                MLText {
                                    anchors.verticalCenter: parent.verticalCenter
                                    font.pixelSize: MLTheme.fsLabel
                                    text: s.complete ? qsTr("받기 완료")
                                        : s.downloading ? qsTr("받는 중 %1%").arg(pct.toFixed(0))
                                        : (s.errorCount > 0 ? qsTr("일부 실패 (%1개) — 다시 받기 가능").arg(s.errorCount) : qsTr("중단됨 %1%").arg(pct.toFixed(0)))
                                    color: s.complete ? MLTheme.active : MLTheme.label
                                }
                            }
                            Rectangle {
                                visible: !s.complete
                                width: parent.width; height: 4 * root.u; radius: 2 * root.u; color: MLTheme.line
                                Rectangle { width: parent.width * pct / 100; height: parent.height; radius: parent.radius; color: MLTheme.accent }
                            }
                            Row {
                                spacing: 6 * root.u
                                MLIconButton { size: 28 * root.u; glyph: "◎"; label: root.providerOf(s.mapTypeStr) !== "" ? qsTr("이 지도로 이동 · 적용") : qsTr("이 위치로 이동"); onClicked: root.applySet(s) }
                                MLIconButton { visible: s.downloading; size: 28 * root.u; label: qsTr("멈춤"); onClicked: s.cancelDownloadTask() }
                                MLIconButton { visible: !s.complete && !s.downloading; size: 28 * root.u; glyph: "↻"; label: qsTr("이어 받기"); onClicked: s.resumeDownloadTask() }
                                MLIconButton {
                                    size: 28 * root.u; glyph: "✕"; tone: MLTheme.warning
                                    label: confirmDel ? qsTr("한 번 더 누르면 삭제") : ""
                                    checked: confirmDel
                                    tip: qsTr("삭제")
                                    enabledState: !s.deleting
                                    onClicked: {
                                        if (!confirmDel) { confirmDel = true; delTimer.restart(); return }
                                        confirmDel = false
                                        root.mgr.deleteTileSet(s)
                                    }
                                }
                            }
                        }
                    }
                }
                Rectangle { width: parent.width; height: 1; color: MLTheme.line }
                Row {
                    spacing: 6 * root.u
                    MLIconButton {
                        size: 30 * root.u; glyph: "↑"; label: qsTr("파일 가져오기"); enabledState: !root.busyIO
                        tip: qsTr("다른 컴퓨터에서 내보낸 오프라인 지도 파일(.%1)을 추가합니다").arg(root._app.tilesetFileExtension)
                        onClicked: if (enabledState) { fileDialog.title = qsTr("오프라인 지도 가져오기"); fileDialog.openForLoad() }
                    }
                    MLIconButton {
                        size: 30 * root.u; glyph: "↓"; label: root.checkedCount > 0 ? qsTr("선택한 %1개 내보내기").arg(root.checkedCount) : qsTr("내보내기 (지도를 체크)")
                        enabledState: !root.busyIO && root.checkedCount > 0
                        onClicked: if (enabledState) { fileDialog.title = qsTr("오프라인 지도 내보내기"); fileDialog.openForSave() }
                    }
                }
                Row {
                    visible: root.busyIO
                    spacing: 8 * root.u
                    MLText { text: root.mgr.importAction === 2 ? qsTr("내보내는 중") : qsTr("가져오는 중"); font.pixelSize: MLTheme.fsLabel; anchors.verticalCenter: parent.verticalCenter }
                    ProgressBar { width: 200 * root.u; from: 0; to: 100; value: root.mgr.actionProgress; anchors.verticalCenter: parent.verticalCenter }
                }
                MLIconButton {
                    size: 28 * root.u; glyph: "⚙"; label: qsTr("상세 설정 (QGC 오프라인 지도)")
                    onClicked: { root.close(); mainWindow.showSettingsTool("Maps") }
                }
            }

            MLText {
                visible: root.note !== ""
                width: parent.width; wrapMode: Text.WordWrap; elide: Text.ElideNone
                font.pixelSize: MLTheme.fsLabel; color: MLTheme.accent
                text: root.note
            }
        }
    }
}
