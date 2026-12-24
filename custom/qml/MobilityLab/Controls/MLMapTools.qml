import QtQuick
import QtQuick.Controls
import QtLocation
import QtPositioning

import QGroundControl
import QGroundControl.Controls
import QGroundControl.Viewer3D

// Map tools of the flight console (fills the visible map area, above the map):
//   top centre   place / coordinate search (decimal, DMS, MGRS, names via OpenStreetMap)
//   right strip  fit all vehicles · centre on selected · follow · test-site favourites ·
//                distance / area measurement · map provider and type · zoom
//   bottom right map server state, with the reason and a one-click alternative when tiles fail
//   v1.3.7       left of the strip: the map in use + offline state (MLMapStatus) → offline maps panel
// Map provider / type are QGC's own settings (Settings › 지도 keeps working the same way).
Item {
    id: root
    property var map                     // FlyViewMap
    property var follow: null            // MLMapFollow (v1.3.2)
    property real rightInset: 0          // keep clear of widgets on the right edge
    property real topInset:   0          // v1.3.3: room taken at the top centre (a dropped confirm)
    property real rightTopReserve: 0     // v1.3.3: bottom of what sits at the top of the right edge (position HUD)
    property real rightBottomReserve: 0  // v1.3.3: height kept free at the bottom of the right edge (고도 단면 button)
    property real sideReserve: 110 * MLTheme.u   // v1.3.3: kept free right of the search (position HUD)
    property real leftReserve: 94 * MLTheme.u    // v1.3.3: kept free left of the search (QGC tool strip)
    property real scaleRight:  0                 // v1.3.3: right end of QGC's map scale (top left); the search goes below it when it would meet it
    property var  avoidItem:   null              // v1.3.7: item on the same map (STANDARD's ACACT strip) the map status chip must stay below
    readonly property real searchBottom: searchBox.visible ? searchBox.y + searchBox.height : topInset

    readonly property real u:       MLTheme.u
    // v1.3.33: STANDARD (and short windows) keep the strip to what flying needs; the rest is in ⋯
    readonly property bool compact: MLState.isStandard || height < 700 * u
    readonly property bool _hasSvc: typeof mlMap !== "undefined"
    readonly property var  _fm:     QGroundControl.settingsManager.flightMapSettings
    readonly property var  _fly:    QGroundControl.settingsManager.flyViewSettings
    readonly property string _type: _fm.mapProvider.rawValue + " " + _fm.mapType.rawValue
    readonly property var  _active: QGroundControl.multiVehicleManager.activeVehicle

    // ---- map server check: at start, on provider/type change, and every 2 min ---------------
    function probe() {
        if (!_hasSvc || !map) return
        var c = map.center
        mlMap.probe(_type, c.isValid ? c.latitude : 37.5, c.isValid ? c.longitude : 127.0, Math.round(map.zoomLevel))
    }
    Timer { id: probeDelay; interval: 1500; onTriggered: root.probe() }
    Timer { interval: 120000; running: true; repeat: true; onTriggered: root.probe() }
    Connections { target: root._fm.mapProvider; function onRawValueChanged() { probeDelay.restart() } }
    Connections { target: root._fm.mapType; function onRawValueChanged() { probeDelay.restart() } }
    Component.onCompleted: probeDelay.start()

    function setMap(provider, type) {
        _fm.mapProvider.rawValue = provider
        _fm.mapType.rawValue = type
    }
    function goTo(lat, lon, zoom) {
        if (!map) return
        _fly.keepMapCenteredOnVehicle.rawValue = false
        if (MLState.mapFollow) MLState.mapFollowPaused = true     // looking elsewhere: follow waits for ◎
        map.center = QtPositioning.coordinate(lat, lon)
        if (zoom !== undefined && zoom > 0) map.zoomLevel = zoom
    }

    // ================= search ==================================================================
    Rectangle {
        id: searchBox
        objectName: "mlmap_search"
        // centred on the map while it fits between the left and right reserves, then shifted right
        x: Math.min(Math.max(root.leftReserve, (parent.width - width) / 2), parent.width - root.sideReserve - width)
        y: root.topInset + (x < root.scaleRight + 8 * u ? 44 * u : 10 * u)
        width: Math.min(460 * u, parent.width - root.leftReserve - root.sideReserve)
        height: 38 * u
        radius: height / 2
        color: MLTheme.glassStrong
        border.color: field.activeFocus ? MLTheme.accent : MLTheme.glassEdge
        visible: width >= 220 * u && !MLState.flightFocusActive    // v1.3.22: search steps aside while flying
        Text { x: 14 * u; anchors.verticalCenter: parent.verticalCenter; text: "⌕"; color: MLTheme.dim; font.pixelSize: 18 * u }
        TextInput {
            id: field
            x: 36 * u; width: parent.width - 80 * u
            anchors.verticalCenter: parent.verticalCenter
            color: MLTheme.text
            font.family: MLTheme.sans
            font.pixelSize: MLTheme.fsSmall
            clip: true
            selectByMouse: true
            onAccepted: if (root._hasSvc) mlMap.search(text, root.map ? root.map.center.latitude : NaN, root.map ? root.map.center.longitude : NaN)
            Keys.onEscapePressed: { text = ""; if (root._hasSvc) mlMap.clearSearch(); focus = false }
            Text {
                visible: !field.text && !field.activeFocus
                anchors.verticalCenter: parent.verticalCenter
                width: parent.width
                elide: Text.ElideRight
                text: qsTr("장소 · 주소 · 좌표(위도, 경도 / MGRS) 검색")
                color: MLTheme.dim
                font: field.font
            }
        }
        MLWaitIndicator { anchors.right: parent.right; anchors.rightMargin: 14 * u; anchors.verticalCenter: parent.verticalCenter; visible: root._hasSvc && mlMap.searching; scale: 0.6 }
        Text {
            anchors.right: parent.right; anchors.rightMargin: 14 * u; anchors.verticalCenter: parent.verticalCenter
            visible: field.text !== "" && !(root._hasSvc && mlMap.searching)
            text: "✕"; color: MLTheme.dim; font.pixelSize: 14 * u
            MouseArea { anchors.fill: parent; anchors.margins: -6 * root.u; onClicked: { field.text = ""; if (root._hasSvc) mlMap.clearSearch() } }
        }
    }
    Rectangle {
        id: results
        anchors.top: searchBox.bottom; anchors.topMargin: 6 * u
        anchors.horizontalCenter: searchBox.horizontalCenter
        width: searchBox.width
        visible: root._hasSvc && (mlMap.results.length > 0 || mlMap.searchError !== "")
        height: resCol.implicitHeight + 12 * u
        radius: 10 * u
        color: MLTheme.panelSolid
        border.color: MLTheme.lineStrong
        z: 10
        Column {
            id: resCol
            x: 6 * u; y: 6 * u; width: parent.width - 12 * u
            MLText { visible: root._hasSvc && mlMap.searchError !== ""; text: root._hasSvc ? mlMap.searchError : ""; color: MLTheme.caution; font.pixelSize: MLTheme.fsSmall; width: parent.width; wrapMode: Text.WordWrap; elide: Text.ElideNone; padding: 8 * root.u }
            Repeater {
                model: root._hasSvc ? mlMap.results : []
                Rectangle {
                    width: resCol.width; height: 48 * root.u; radius: 6 * root.u
                    color: rm.containsMouse ? MLTheme.hover : "transparent"
                    Column {
                        x: 10 * root.u; anchors.verticalCenter: parent.verticalCenter; width: parent.width - 20 * root.u
                        MLText { text: modelData.name; font.pixelSize: MLTheme.fsSmall; font.weight: Font.DemiBold; width: parent.width }
                        MLText { text: modelData.detail; color: MLTheme.dim; font.pixelSize: MLTheme.fsLabel; width: parent.width }
                    }
                    MouseArea {
                        id: rm; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                        onClicked: { root.goTo(modelData.lat, modelData.lon, Math.max(root.map.zoomLevel, 16)); pin.coordinate = QtPositioning.coordinate(modelData.lat, modelData.lon); pin.label = modelData.name; mlMap.clearSearch(); field.focus = false }
                    }
                }
            }
        }
    }
    // search result pin
    property var pin: MapQuickItem {
        property string label
        visible: coordinate.isValid
        anchorPoint.x: pinBody.width / 2
        anchorPoint.y: pinBody.height
        sourceItem: Column {
            id: pinBody
            Rectangle {
                anchors.horizontalCenter: parent.horizontalCenter
                width: pinText.implicitWidth + 14 * root.u; height: 24 * root.u; radius: 4 * root.u
                color: MLTheme.brand
                Text { id: pinText; anchors.centerIn: parent; text: root.pin.label; color: "white"; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsLabel; font.weight: Font.DemiBold }
            }
            Rectangle { anchors.horizontalCenter: parent.horizontalCenter; width: 2 * root.u; height: 14 * root.u; color: MLTheme.brand }
            Rectangle { anchors.horizontalCenter: parent.horizontalCenter; width: 8 * root.u; height: width; radius: width / 2; color: MLTheme.brand }
        }
    }

    // ================= follow state (v1.3.2) =========================================================
    Rectangle {
        id: followChip
        readonly property string st: root.follow ? root.follow.followState : "none"
        visible: st !== "none" && st !== "on"
        anchors.right: strip.left; anchors.rightMargin: 8 * u
        y: mapStatus.visible ? mapStatus.y + mapStatus.height + 6 * u : strip.y      // v1.3.7: below the map status chip
        height: 30 * u; width: fcTxt.implicitWidth + 20 * u; radius: 15 * u
        color: MLTheme.glassStrong
        border.color: st === "nogps" || st === "lost" || st === "stale" ? MLTheme.caution : MLTheme.glassEdgeHi
        MLText {
            id: fcTxt
            anchors.centerIn: parent
            font.pixelSize: MLTheme.fsSmall; font.weight: Font.DemiBold
            color: followChip.border.color === MLTheme.caution ? MLTheme.caution : MLTheme.text
            text: followChip.st === "paused" ? qsTr("추적 일시정지 · ◎ 로 기체에 돌아가기")
                : followChip.st === "off"    ? qsTr("자동 추적 꺼짐")
                : followChip.st === "nogps"  ? qsTr("GPS 미수신 — 지도 자동 이동 안 함")
                : followChip.st === "lost"   ? qsTr("통신 두절 — 마지막 위치")
                : followChip.st === "stale"  ? qsTr("위치 갱신 없음 %1초").arg(root.follow ? Math.round(root.follow.ageS) : 0) : ""
        }
        MouseArea { anchors.fill: parent; enabled: followChip.st === "paused"; cursorShape: Qt.PointingHandCursor; onClicked: root.follow.goToVehicle() }
    }

    // ================= tool strip ==============================================================
    // v1.3.3: centred on the right edge but kept below the position HUD; on short maps it scrolls
    // instead of running under the HUD or off the bottom
    Rectangle {
        id: strip
        objectName: "mlmap_strip"
        readonly property real _top: root.rightTopReserve + 8 * u
        readonly property real _bottom: parent.height - Math.max(10 * u, root.rightBottomReserve + 8 * u)
        anchors.right: parent.right
        anchors.rightMargin: root.rightInset + 10 * u
        width: 46 * u
        // no room at all between the corner items: folded away rather than drawn over them
        visible: _bottom - _top >= 44 * u
        height: Math.min(tools.implicitHeight + 12 * u, Math.max(44 * u, _bottom - _top))
        y: Math.max(_top, Math.min((parent.height - height) / 2, _bottom - height))
        radius: 10 * u
        color: MLTheme.glassStrong
        border.color: MLTheme.glassEdge
        Flickable {
            anchors.fill: parent
            anchors.topMargin: 6 * u
            anchors.bottomMargin: 6 * u
            contentWidth: width
            contentHeight: tools.implicitHeight
            clip: contentHeight > height
            interactive: contentHeight > height
            boundsBehavior: Flickable.StopAtBounds
            ScrollIndicator.vertical: ScrollIndicator { active: true; visible: parent.interactive }
        Column {
            id: tools
            anchors.horizontalCenter: parent.horizontalCenter
            spacing: 2 * u
            MLIconButton { visible: !root.compact; size: 38 * root.u; glyph: "⤢"; tip: qsTr("전체 기체 화면 맞춤"); onClicked: MLState.fitAllRequested() }
            MLIconButton {
                size: 38 * root.u; glyph: "◎"; tip: qsTr("선택 기체로 돌아가기 (추적 다시 시작)"); enabledState: !!root._active
                checked: MLState.mapFollow && MLState.mapFollowPaused
                onClicked: if (root.follow) root.follow.goToVehicle(); else if (root._active) root.goTo(root._active.coordinate.latitude, root._active.coordinate.longitude)
            }
            MLIconButton {
                size: 38 * root.u; glyph: "⌖"
                tip: checked ? qsTr("자동 추적 켬 — 눌러서 끄기") : qsTr("자동 추적 끔 — 눌러서 켜기")
                checked: MLState.mapFollow
                onClicked: { MLState.mapFollow = !MLState.mapFollow; MLState.mapFollowPaused = false; console.log("MLMAP follow " + MLState.mapFollow) }
            }
            Rectangle { visible: !root.compact; width: 30 * root.u; height: 1; color: MLTheme.line; anchors.horizontalCenter: parent.horizontalCenter }
            MLIconButton { visible: !root.compact; id: favBtn; size: 38 * root.u; glyph: "★"; tip: qsTr("비행시험장 즐겨찾기"); checked: favPop.opened; onClicked: favPop.opened ? favPop.close() : favPop.open() }
            MLIconButton { visible: !root.compact; size: 38 * root.u; glyph: "↔"; tip: qsTr("거리 측정"); checked: measure.mode === "distance"; onClicked: measure.toggle("distance") }
            MLIconButton { visible: !root.compact; size: 38 * root.u; glyph: "▱"; tip: qsTr("면적 측정"); checked: measure.mode === "area"; onClicked: measure.toggle("area") }
            Rectangle { visible: !root.compact; width: 30 * root.u; height: 1; color: MLTheme.line; anchors.horizontalCenter: parent.horizontalCenter }
            MLIconButton {
                visible: !root.compact
                size: 38 * root.u; glyph: "◭"; tip: qsTr("3D 지도 (건물·고도)로 전환")
                onClicked: {
                    var v3 = QGroundControl.settingsManager.viewer3DSettings
                    if (v3 && !v3.enabled.rawValue) v3.enabled.rawValue = true
                    QGCViewer3DManager.setDisplayMode(QGCViewer3DManager.View3D)
                }
            }
            // v1.3.26 ACACT panel on demand (status lamp on the button even while the panel is away)
            Item {
                readonly property bool _g: typeof mlGuard !== "undefined"
                readonly property var st: MLAcactStatus.evaluate(_g ? mlGuard : null)
                visible: QGroundControl.multiVehicleManager.vehicles.count > 1 || (_g && mlGuard.active)
                width: acBtn.width; height: acBtn.height
                MLIconButton {
                    id: acBtn
                    objectName: "mlmap_acacttoggle"
                    size: 38 * root.u; glyph: "◈"
                    tip: MLState.acactPinned ? qsTr("ACACT 상황 패널 숨기기 (경보 때는 자동으로 나옵니다)") : qsTr("ACACT 상황 패널 보이기")
                    checked: MLState.acactPinned
                    onClicked: MLState.acactPinned = !MLState.acactPinned
                }
                Rectangle {
                    visible: parent.st.key !== "off"
                    anchors.right: parent.right; anchors.top: parent.top; anchors.margins: 5 * root.u
                    width: 8 * root.u; height: width; radius: width / 2
                    color: MLAcactStatus.color(parent.st.key)
                    border.color: MLTheme.panelSolid; border.width: 1.5 * root.u
                }
            }
            MLIconButton { visible: !root.compact; id: layerBtn; size: 38 * root.u; glyph: "◫"; tip: qsTr("지도 공급자 · 유형"); checked: layerPop.opened; onClicked: layerPop.opened ? layerPop.close() : layerPop.open() }
            // v1.3.33 compact strip: the tools used less in flight are in ⋯ (same actions, same popups)
            MLIconButton {
                id: moreToolsBtn
                objectName: "mlmap_more"
                visible: root.compact
                size: 38 * root.u; glyph: "⋯"; tip: qsTr("지도 도구 더 보기 — 전체 맞춤 · 즐겨찾기 · 측정 · 3D · 지도 종류")
                checked: morePop.opened || favPop.opened || layerPop.opened || measure.mode !== ""
                onClicked: morePop.opened ? morePop.close() : morePop.open()
            }
            Rectangle { width: 30 * root.u; height: 1; color: MLTheme.line; anchors.horizontalCenter: parent.horizontalCenter }
            MLIconButton { size: 38 * root.u; glyph: "+"; tip: qsTr("확대"); onClicked: if (root.map) root.map.zoomLevel = Math.min(root.map.maximumZoomLevel, root.map.zoomLevel + 1) }
            MLIconButton { size: 38 * root.u; glyph: "−"; tip: qsTr("축소"); onClicked: if (root.map) root.map.zoomLevel = Math.max(root.map.minimumZoomLevel, root.map.zoomLevel - 1) }
        }
        }
    }

    // ---- favourites ----------------------------------------------------------------------------
    Popup {
        id: morePop
        x: strip.x - width - 8 * u
        y: Math.max(0, Math.min(strip.y + moreToolsBtn.y, root.height - height - 8 * u))
        padding: 8 * u
        background: Rectangle { color: MLTheme.panelSolid; radius: MLTheme.panelRadius; border.color: MLTheme.lineStrong }
        contentItem: Column {
            spacing: 2 * root.u
            MLIconButton { size: 34 * root.u; width: 220 * root.u; glyph: "⤢"; label: qsTr("전체 기체 화면 맞춤"); onClicked: { morePop.close(); MLState.fitAllRequested() } }
            MLIconButton { size: 34 * root.u; width: 220 * root.u; glyph: "★"; label: qsTr("비행시험장 즐겨찾기"); onClicked: { morePop.close(); favPop.open() } }
            MLIconButton { size: 34 * root.u; width: 220 * root.u; glyph: "↔"; label: qsTr("거리 측정"); checked: measure.mode === "distance"; onClicked: { morePop.close(); measure.toggle("distance") } }
            MLIconButton { size: 34 * root.u; width: 220 * root.u; glyph: "▱"; label: qsTr("면적 측정"); checked: measure.mode === "area"; onClicked: { morePop.close(); measure.toggle("area") } }
            MLIconButton {
                size: 34 * root.u; width: 220 * root.u
                glyph: "◭"; label: qsTr("3D 지도 (건물·고도)")
                onClicked: {
                    morePop.close()
                    var v3 = QGroundControl.settingsManager.viewer3DSettings
                    if (v3 && !v3.enabled.rawValue) v3.enabled.rawValue = true
                    QGCViewer3DManager.setDisplayMode(QGCViewer3DManager.View3D)
                }
            }
            MLIconButton { size: 34 * root.u; width: 220 * root.u; glyph: "◫"; label: qsTr("지도 공급자 · 유형"); onClicked: { morePop.close(); layerPop.open() } }
        }
    }
    Popup {
        id: favPop
        x: strip.x - width - 8 * u
        y: strip.y
        width: 320 * u
        padding: 12 * u
        background: Rectangle { color: MLTheme.panelSolid; radius: MLTheme.panelRadius; border.color: MLTheme.lineStrong }
        contentItem: Column {
            spacing: 6 * root.u
            MLSectionTitle { text: qsTr("비행시험장 즐겨찾기") }
            MLText {
                visible: !root._hasSvc || mlMap.favorites.length === 0
                width: parent.width; wrapMode: Text.WordWrap; elide: Text.ElideNone
                color: MLTheme.dim; font.pixelSize: MLTheme.fsLabel
                text: qsTr("등록된 시험장이 없습니다. 지도를 시험장으로 옮긴 뒤 아래에서 이름을 붙여 등록하세요.")
            }
            Repeater {
                model: root._hasSvc ? mlMap.favorites : []
                Rectangle {
                    width: parent.width; height: 44 * root.u; radius: 6 * root.u
                    color: fm.containsMouse ? MLTheme.hover : MLTheme.tile
                    Column {
                        x: 10 * root.u; anchors.verticalCenter: parent.verticalCenter; width: parent.width - 50 * root.u
                        MLText { text: modelData.name; font.pixelSize: MLTheme.fsSmall; font.weight: Font.DemiBold; width: parent.width }
                        Text { text: Number(modelData.lat).toFixed(5) + ", " + Number(modelData.lon).toFixed(5); color: MLTheme.dim; font.family: MLTheme.mono; font.pixelSize: MLTheme.fsLabel }
                    }
                    MouseArea { id: fm; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: { root.goTo(modelData.lat, modelData.lon, modelData.zoom); favPop.close() } }
                    MLIconButton { anchors.right: parent.right; anchors.rightMargin: 6 * root.u; anchors.verticalCenter: parent.verticalCenter; size: 26 * root.u; glyph: "✕"; tip: qsTr("삭제"); onClicked: mlMap.removeFavorite(index) }
                }
            }
            Rectangle { width: parent.width; height: 1; color: MLTheme.line }
            Row {
                spacing: 6 * root.u
                Rectangle {
                    width: 200 * root.u; height: 32 * root.u; radius: 6 * root.u
                    color: MLTheme.bg; border.color: favName.activeFocus ? MLTheme.accent : MLTheme.line
                    TextInput {
                        id: favName
                        anchors.fill: parent; anchors.leftMargin: 8 * root.u; anchors.rightMargin: 8 * root.u
                        verticalAlignment: TextInput.AlignVCenter
                        color: MLTheme.text; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsSmall; clip: true; selectByMouse: true
                        Text { visible: !favName.text; anchors.verticalCenter: parent.verticalCenter; text: qsTr("시험장 이름"); color: MLTheme.faint; font: favName.font }
                    }
                }
                MLIconButton {
                    label: qsTr("지도 중심 등록"); glyph: "+"; size: 32 * root.u
                    enabledState: root._hasSvc && !!root.map
                    onClicked: { mlMap.addFavorite(favName.text, root.map.center.latitude, root.map.center.longitude, root.map.zoomLevel); favName.text = "" }
                }
            }
        }
    }

    // ---- provider / type -----------------------------------------------------------------------
    Popup {
        id: layerPop
        x: strip.x - width - 8 * u
        y: Math.max(0, strip.y + strip.height - height)
        width: 360 * u
        padding: 12 * u
        background: Rectangle { color: MLTheme.panelSolid; radius: MLTheme.panelRadius; border.color: MLTheme.lineStrong }
        contentItem: Column {
            spacing: 8 * root.u
            MLSectionTitle { text: qsTr("지도 공급자"); detail: root._type }
            Flow {
                width: parent.width; spacing: 6 * root.u
                Repeater {
                    model: QGroundControl.mapEngineManager.mapProviderList
                    Rectangle {
                        readonly property bool on: root._fm.mapProvider.rawValue === modelData
                        width: pt.implicitWidth + 20 * root.u; height: 30 * root.u; radius: 6 * root.u
                        color: on ? MLTheme.accentSoft : (pmm.containsMouse ? MLTheme.hover : MLTheme.tile)
                        border.color: on ? MLTheme.accent : MLTheme.line
                        MLText { id: pt; anchors.centerIn: parent; text: modelData; font.pixelSize: MLTheme.fsSmall; color: parent.on ? MLTheme.accent : MLTheme.text }
                        MouseArea {
                            id: pmm; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                            onClicked: {
                                var types = QGroundControl.mapEngineManager.mapTypeList(modelData)
                                var keep = types.indexOf(root._fm.mapType.rawValue) >= 0 ? root._fm.mapType.rawValue : (types.indexOf("Satellite") >= 0 ? "Satellite" : types[0])
                                root.setMap(modelData, keep)
                            }
                        }
                    }
                }
            }
            MLSectionTitle { text: qsTr("지도 유형") }
            Flow {
                width: parent.width; spacing: 6 * root.u
                Repeater {
                    model: QGroundControl.mapEngineManager.mapTypeList(root._fm.mapProvider.rawValue)
                    Rectangle {
                        readonly property bool on: root._fm.mapType.rawValue === modelData
                        width: tt.implicitWidth + 20 * root.u; height: 30 * root.u; radius: 6 * root.u
                        color: on ? MLTheme.accentSoft : (tmm.containsMouse ? MLTheme.hover : MLTheme.tile)
                        border.color: on ? MLTheme.accent : MLTheme.line
                        MLText { id: tt; anchors.centerIn: parent; text: modelData; font.pixelSize: MLTheme.fsSmall; color: parent.on ? MLTheme.accent : MLTheme.text }
                        MouseArea { id: tmm; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: root.setMap(root._fm.mapProvider.rawValue, modelData) }
                    }
                }
            }
            MLSectionTitle { text: qsTr("지도 서버 상태") }
            Row {
                spacing: 8 * root.u
                Rectangle { anchors.verticalCenter: parent.verticalCenter; width: 9 * root.u; height: width; radius: width / 2; color: !root._hasSvc ? MLTheme.faint : (mlMap.status === "ok" ? MLTheme.active : (mlMap.status === "error" ? MLTheme.warning : MLTheme.caution)) }
                MLText { width: 290 * root.u; wrapMode: Text.WordWrap; elide: Text.ElideNone; text: root._hasSvc ? (mlMap.statusText || qsTr("확인 전")) : "—"; font.pixelSize: MLTheme.fsSmall }
            }
            Row {
                spacing: 6 * root.u
                MLIconButton { label: qsTr("다시 확인"); glyph: "↻"; size: 30 * root.u; onClicked: root.probe() }
            }
            // v1.3.7: offline maps without leaving the flight screen
            MLSectionTitle { text: qsTr("오프라인 지도") }
            Row {
                spacing: 6 * root.u
                MLIconButton { label: qsTr("현재 지도 저장"); glyph: "⇩"; size: 30 * root.u; onClicked: { layerPop.close(); offlinePop.openSave() } }
                MLIconButton { label: qsTr("저장된 지도"); glyph: "☰"; size: 30 * root.u; onClicked: { layerPop.close(); offlinePop.openList() } }
            }
        }
    }

    // ---- v1.3.7 offline maps: panel + the map in use / offline state chip ------------------------
    MLOfflineMaps { id: offlinePop; map: root.map }
    MLMapStatus {
        id: mapStatus
        objectName: "mlmap_status"
        map: root.map
        // top of the right edge, left of the tool strip (the bottom of the map belongs to the vehicle HUD
        // and the DEMO mark — the layout check found it there on 1280×720 / 1366×768)
        compact: root.width < 900 * u
        anchors.right: strip.visible ? strip.left : parent.right
        anchors.rightMargin: strip.visible ? 8 * u : root.rightInset + 10 * u
        readonly property bool _underAvoid: !!root.avoidItem && root.avoidItem.visible && root.avoidItem.width > 0
                                            && x < root.avoidItem.x + root.avoidItem.width + 6 * u
        y: Math.max(strip.visible ? strip.y : root.rightTopReserve + 8 * u, root.searchBottom + 6 * u,
                    _underAvoid ? root.avoidItem.y + root.avoidItem.height + 6 * u : 0)
        // never wider than the map minus the left tool strip; gone while measuring (its panel), on tiny
        // maps, or when there is no room left above the bottom widgets
        visible: measure.mode === "" && implicitWidth < root.width - root.leftReserve - 70 * u
                 && y + height < root.height - Math.max(140 * u, root.rightBottomReserve + 60 * u)
        width: implicitWidth
        height: implicitHeight
        onClicked: {
            if (mapState.err && !mapState.offlineOk && !mapState.expanded && !MLState.anyFlying) { mapState.expanded = true; errFold.restart() }
            else offlinePop.openList()
        }
    }

    // ---- map server state (bottom right; errors stay until fixed) ---------------------------------
    Rectangle {
        id: mapState
        readonly property bool err: root._hasSvc && mlMap.status === "error"
        // v1.3.7: no network, but a saved offline map covers this place — the map still shows
        readonly property bool offlineOk: err && mapStatus.coverName !== "" && mapStatus.coverComplete
        readonly property bool busy: root._hasSvc && mlMap.status === "checking"
        anchors.right: strip.right
        anchors.bottom: parent.bottom
        anchors.bottomMargin: Math.max(10 * u, root.rightBottomReserve + 8 * u)
        width: Math.min(err && !offlineOk ? 520 * u : stText.implicitWidth + 40 * u, root.width - 40 * u)
        height: stCol.implicitHeight + 16 * u
        radius: 8 * u
        // v1.3.22: a missing map is not a flight emergency — amber, not red; the box folds into the map chip
        // (top right, same colour) after 12 s and never opens while a vehicle flies; the chip reopens it
        property bool expanded: true
        Timer { id: errFold; interval: 12000; onTriggered: mapState.expanded = false }
        onErrChanged: { expanded = true; if (err) errFold.restart() }
        visible: ((err && !offlineOk) && expanded && !MLState.anyFlying) || busy || okShow.running || offShow.running
        color: err && !offlineOk ? MLTheme.alpha(MLTheme.caution, 0.14) : MLTheme.glassStrong
        border.color: err || offlineOk ? MLTheme.caution : MLTheme.glassEdge
        Timer { id: offShow; interval: 6000 }
        onOfflineOkChanged: if (offlineOk) offShow.restart()
        Timer { id: okShow; interval: 4000 }
        Connections { target: root._hasSvc ? mlMap : null; function onStatusChanged() { if (mlMap.status === "ok") okShow.restart() } }
        Column {
            id: stCol
            x: 12 * u; y: 8 * u; width: parent.width - 24 * u
            spacing: 6 * u
            Row {
                spacing: 8 * root.u
                Rectangle { anchors.verticalCenter: parent.verticalCenter; width: 8 * root.u; height: width; radius: width / 2; color: mapState.offlineOk || mapState.err || mapState.busy ? MLTheme.caution : MLTheme.active }
                MLText {
                    id: stText
                    text: mapState.offlineOk ? qsTr("인터넷 연결 없음 · 저장 지도 '%1'로 표시 중").arg(mapStatus.coverName)
                                             : (mapState.err ? qsTr("지도 표시 불가 · ") : "") + (root._hasSvc ? mlMap.statusText : "")
                    font.pixelSize: MLTheme.fsSmall; width: Math.min(implicitWidth, stCol.width - 20 * root.u); wrapMode: Text.WordWrap; elide: Text.ElideNone
                    color: mapState.err ? MLTheme.text : MLTheme.label
                }
            }
            Row {
                visible: mapState.err && !mapState.offlineOk
                spacing: 6 * root.u
                MLText { anchors.verticalCenter: parent.verticalCenter; text: qsTr("대체 지도:"); font.pixelSize: MLTheme.fsLabel; color: MLTheme.dim }
                Repeater {
                    model: [ { p: "Esri", t: "World Satellite" }, { p: "Google", t: "Satellite" }, { p: "Bing", t: "Satellite" } ]
                    MLIconButton {
                        visible: root._fm.mapProvider.rawValue !== modelData.p
                        size: 28 * root.u; label: modelData.p + " " + modelData.t
                        onClicked: root.setMap(modelData.p, modelData.t)
                    }
                }
                MLIconButton { size: 28 * root.u; glyph: "☰"; label: qsTr("저장된 지도"); onClicked: offlinePop.openList() }
            }
        }
    }

    // ================= measurement =============================================================
    Item {
        id: measure
        anchors.fill: parent
        property string mode: ""          // distance · area
        property var pts: []
        visible: mode !== ""
        function toggle(m) { mode = (mode === m ? "" : m); pts = []; _sync() }
        function _sync() {
            line.path = mode === "distance" ? pts : []
            poly.path = mode === "area" && pts.length >= 3 ? pts : []
            polyEdge.path = mode === "area" ? pts.concat(pts.length > 2 ? [pts[0]] : []) : []
        }
        readonly property real total: {
            var d = 0
            for (var i = 1; i < pts.length; i++) d += pts[i - 1].distanceTo(pts[i])
            if (mode === "area" && pts.length > 2) d += pts[pts.length - 1].distanceTo(pts[0])
            return d
        }
        // spherical polygon area (m²) on a local equirectangular projection — fine for test-site sizes
        readonly property real area: {
            if (mode !== "area" || pts.length < 3) return 0
            var lat0 = pts[0].latitude * Math.PI / 180, R = 6371008.8, a = 0
            var xy = pts.map(function(p) { return [p.longitude * Math.PI / 180 * R * Math.cos(lat0), p.latitude * Math.PI / 180 * R] })
            for (var i = 0; i < xy.length; i++) { var j = (i + 1) % xy.length; a += xy[i][0] * xy[j][1] - xy[j][0] * xy[i][1] }
            return Math.abs(a) / 2
        }
        // click: add a point · drag: pan the map · wheel: zoom · right click: finish
        MouseArea {
            anchors.fill: parent
            cursorShape: drag ? Qt.ClosedHandCursor : Qt.CrossCursor
            acceptedButtons: Qt.LeftButton | Qt.RightButton
            property bool drag: false
            property real lx
            property real ly
            onPressed: (m) => { drag = false; lx = m.x; ly = m.y }
            onPositionChanged: (m) => {
                if (!pressed) return
                if (!drag && Math.hypot(m.x - lx, m.y - ly) < 6 * root.u) return
                drag = true
                root.map.pan(lx - m.x, ly - m.y)
                lx = m.x; ly = m.y
            }
            onReleased: (m) => {
                if (drag) { drag = false; return }
                if (m.button === Qt.RightButton) { measure.mode = ""; measure.pts = []; measure._sync(); return }
                var p = mapToItem(root.map, m.x, m.y)
                var c = root.map.toCoordinate(Qt.point(p.x, p.y), false)
                if (!c.isValid) return
                var a = measure.pts.slice(); a.push(c); measure.pts = a; measure._sync()
            }
            onWheel: (w) => { root.map.zoomLevel = Math.max(root.map.minimumZoomLevel, Math.min(root.map.maximumZoomLevel, root.map.zoomLevel + w.angleDelta.y / 240)) }
        }
        Rectangle {
            anchors.left: parent.left; anchors.leftMargin: 12 * u
            anchors.bottom: parent.bottom; anchors.bottomMargin: 12 * u
            width: mCol.implicitWidth + 28 * u
            height: mCol.implicitHeight + 20 * u
            radius: 10 * u
            color: MLTheme.glassStrong
            border.color: MLTheme.accent
            Column {
                id: mCol
                x: 14 * u; y: 10 * u
                spacing: 6 * u
                MLText { text: measure.mode === "area" ? qsTr("면적 측정") : qsTr("거리 측정"); font.pixelSize: MLTheme.fsSmall; font.weight: Font.DemiBold; color: MLTheme.accent }
                Text {
                    text: {
                        var d = MLTheme.distance(measure.total)
                        if (measure.mode === "area") {
                            var a = measure.area
                            return (a >= 10000 ? (a / 10000).toFixed(2) + " ha" : a.toFixed(0) + " m²") + "   " + qsTr("둘레") + " " + d.v + " " + d.u
                        }
                        return d.v + " " + d.u
                    }
                    color: MLTheme.bright; font.family: MLTheme.mono; font.pixelSize: MLTheme.fsBig; font.weight: Font.Medium
                }
                MLText { text: measure.pts.length === 0 ? qsTr("지도를 눌러 점을 찍으세요 · 오른쪽 클릭: 끝내기") : qsTr("점 %1개 · 오른쪽 클릭: 끝내기").arg(measure.pts.length); color: MLTheme.dim; font.pixelSize: MLTheme.fsLabel }
                Row {
                    spacing: 6 * root.u
                    MLIconButton { label: qsTr("되돌리기"); glyph: "↶"; size: 28 * root.u; enabledState: measure.pts.length > 0; onClicked: { var a = measure.pts.slice(); a.pop(); measure.pts = a; measure._sync() } }
                    MLIconButton { label: qsTr("지우기"); glyph: "⌫"; size: 28 * root.u; enabledState: measure.pts.length > 0; onClicked: { measure.pts = []; measure._sync() } }
                    MLIconButton { label: qsTr("끝내기"); glyph: "✓"; size: 28 * root.u; onClicked: measure.toggle(measure.mode) }
                }
            }
        }
    }
    property var line: MapPolyline { line.width: 3; line.color: String(MLTheme.accent) }
    property var polyEdge: MapPolyline { line.width: 3; line.color: String(MLTheme.accent) }
    property var poly: MapPolygon { color: String(MLTheme.alpha(MLTheme.accent, 0.18)); border.width: 0 }
    Instantiator {
        model: measure.pts.length
        delegate: MapQuickItem {
            coordinate: measure.pts[index]
            anchorPoint.x: 6 * root.u; anchorPoint.y: 6 * root.u
            sourceItem: Rectangle { width: 12 * root.u; height: width; radius: width / 2; color: MLTheme.panelSolid; border.width: 2; border.color: MLTheme.accent }
        }
        onObjectAdded: (i, o) => { if (root.map) root.map.addMapItem(o) }
        onObjectRemoved: (i, o) => { if (root.map) root.map.removeMapItem(o) }
    }

    onMapChanged: if (map) { map.addMapItem(poly); map.addMapItem(line); map.addMapItem(polyEdge); map.addMapItem(pin) }
}
