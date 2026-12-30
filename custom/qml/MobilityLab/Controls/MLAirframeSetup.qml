import QtQuick
import QtQuick.Controls

import QGroundControl
import QGroundControl.Controls

// v1.3.45 PX4 airframe page (기체 › 기체), our own screen in place of QGC's grid of 26 line drawings.
// The same AirframeComponentController does the work: choosing a model sets controller.autostartId and
// [적용 후 재시작] calls controller.changeAutostart() — exactly what QGC's page did, nothing added.
// What changes is how it reads: a picture of each kind of vehicle, Korean names, kinds grouped, the vehicle's
// current frame shown first, and what applying will reset said before the button.
Item {
    id: root
    property var controller
    readonly property real u: MLTheme.u

    // ---- what we know about PX4's airframe groups (by group name) ------------------------------------------
    readonly property var info: ({
        "Quadrotor x":        { ko: qsTr("쿼드콥터 X형"),     cat: "multi",  img: "QuadRotorX",         d: qsTr("프로펠러 4개를 X자로 단 가장 흔한 드론입니다.") },
        "Quadrotor +":        { ko: qsTr("쿼드콥터 +형"),     cat: "multi",  img: "QuadRotorPlus",      d: qsTr("프로펠러 4개를 +자로 단 드론입니다. 앞쪽 팔 하나가 기수 방향입니다.") },
        "Quadrotor H":        { ko: qsTr("쿼드콥터 H형"),     cat: "multi",  img: "QuadRotorH",         d: qsTr("팔이 H자 모양인 프로펠러 4개 드론입니다.") },
        "Hexarotor x":        { ko: qsTr("헥사콥터 X형"),     cat: "multi",  img: "HexaRotorX",         d: qsTr("프로펠러 6개를 단 드론입니다. 무거운 장비를 실을 때 씁니다.") },
        "Hexarotor +":        { ko: qsTr("헥사콥터 +형"),     cat: "multi",  img: "HexaRotorPlus",      d: qsTr("프로펠러 6개 드론으로, 팔 하나가 정면을 향합니다.") },
        "Hexarotor Coaxial":  { ko: qsTr("동축 헥사콥터"),    cat: "multi",  img: "Y6B",                d: qsTr("팔 3개에 프로펠러를 위아래로 2개씩, 모두 6개 단 드론입니다.") },
        "Octorotor x":        { ko: qsTr("옥토콥터 X형"),     cat: "multi",  img: "OctoRotorX",         d: qsTr("프로펠러 8개를 단 대형 드론입니다.") },
        "Octorotor +":        { ko: qsTr("옥토콥터 +형"),     cat: "multi",  img: "OctoRotorPlus",      d: qsTr("프로펠러 8개 드론으로, 팔 하나가 정면을 향합니다.") },
        "Octorotor Coaxial":  { ko: qsTr("동축 옥토콥터"),    cat: "multi",  img: "OctoRotorXCoaxial",  d: qsTr("팔 4개에 프로펠러를 위아래로 2개씩, 모두 8개 단 드론입니다.") },
        "Dodecarotor cox":    { ko: qsTr("동축 12로터"),      cat: "multi",  img: "DodecaRotorXCoaxial", d: qsTr("팔 6개에 프로펠러를 위아래로 2개씩, 모두 12개 단 대형 드론입니다.") },
        "Tricopter Y+":       { ko: qsTr("트라이콥터 Y+형"),  cat: "multi",  img: "YPlus",              d: qsTr("프로펠러 3개를 Y자로 단 드론입니다. 꼬리 모터를 기울여 방향을 바꿉니다.") },
        "Standard Plane":     { ko: qsTr("일반 고정익"),      cat: "plane",  img: "Plane",              d: qsTr("주날개와 꼬리날개가 있는 일반 비행기입니다.") },
        "Flying Wing":        { ko: qsTr("전익기"),           cat: "plane",  img: "FlyingWing",         d: qsTr("꼬리날개 없이 날개 하나로 된 비행기입니다.") },
        "Plane A-Tail":       { ko: qsTr("A형 미익 고정익"),  cat: "plane",  img: "PlaneATail",         d: qsTr("꼬리날개가 뒤집힌 V자(A자) 모양인 비행기입니다.") },
        "Standard VTOL":      { ko: qsTr("쿼드플레인"),       cat: "vtol",   img: "VTOLPlane",          d: qsTr("비행기에 띄우는 프로펠러 4개를 더 단 기체입니다. 드론처럼 뜨고 비행기처럼 납니다.") },
        "VTOL Tailsitter":    { ko: qsTr("테일시터"),         cat: "vtol",   img: "VTOLTailsitter",     d: qsTr("꼬리로 선 채 떠올랐다가 앞으로 눕혀 비행기처럼 나는 기체입니다.") },
        "VTOL Tiltrotor":     { ko: qsTr("틸트로터"),         cat: "vtol",   img: "VTOLTiltRotor",      d: qsTr("프로펠러를 위로 세워 뜨고, 앞으로 눕혀 비행기처럼 나는 기체입니다.") },
        "Helicopter":         { ko: qsTr("헬리콥터"),         cat: "other",  img: "Helicopter",         d: qsTr("메인 로터 하나와 꼬리 로터로 나는 헬리콥터입니다.") },
        "Autogyro":           { ko: qsTr("오토자이로"),       cat: "other",  img: "Autogyro",           d: qsTr("프로펠러로 앞으로 나아가고, 위의 로터는 바람으로 돌며 기체를 띄웁니다.") },
        "Airship":            { ko: qsTr("비행선"),           cat: "other",  img: "Airship",            d: qsTr("가스 주머니의 부력으로 떠 있는 비행선입니다.") },
        "Balloon":            { ko: qsTr("기구"),             cat: "other",  img: "Balloon",            d: qsTr("가스 기구에 매달려 올라가는 기체입니다.") },
        "Free-Flyer":         { ko: qsTr("자유비행체"),       cat: "other",  img: "FreeFlyer",          d: qsTr("여러 방향의 추진기로 떠다니는 시험용 로봇입니다.") },
        "Rover":              { ko: qsTr("지상 로버"),        cat: "ground", img: "Rover",              d: qsTr("바퀴로 움직이는 지상 로봇입니다.") },
        "Underwater Robot":   { ko: qsTr("수중 로봇"),        cat: "ground", img: "UnderwaterRobot",    d: qsTr("물속을 다니는 로봇입니다.") },
        "Vectored 6 DOF UUV": { ko: qsTr("6자유도 수중 로봇"), cat: "ground", img: "Vectored6DofUUV",   d: qsTr("추진기 여러 개로 물속에서 모든 방향으로 움직이는 로봇입니다.") },
        "Simulation":         { ko: qsTr("시뮬레이션"),       cat: "sim",    img: "AirframeSimulation", d: qsTr("실제 기체 없이 시뮬레이터로 시험할 때 씁니다.") }
    })
    readonly property var favs: ["Quadrotor x", "Hexarotor x", "Octorotor x", "Helicopter", "Standard Plane", "Standard VTOL", "Quadrotor +", "Flying Wing"]
    readonly property var cats: [
        { id: "fav",    name: qsTr("자주 쓰는") },
        { id: "all",    name: qsTr("전체") },
        { id: "multi",  name: qsTr("멀티콥터") },
        { id: "plane",  name: qsTr("고정익") },
        { id: "vtol",   name: qsTr("수직이착륙") },
        { id: "other",  name: qsTr("헬기·기타") },
        { id: "ground", name: qsTr("지상·수중") },
        { id: "sim",    name: qsTr("시뮬레이션") }
    ]
    function koOf(n) { return info[n] ? info[n].ko : n }
    function catOf(n) { return info[n] ? info[n].cat : "other" }
    function descOf(n) { return info[n] ? info[n].d : "" }
    function picOf(t) { return (t && info[t.name]) ? "qrc:/MobilityLab/airframe/" + info[t.name].img + ".jpg" : (t ? t.imageResource : "") }
    function picIsOurs(t) { return !!(t && info[t.name]) }

    readonly property var types: controller ? controller.airframeTypes : []
    readonly property string curType: controller ? controller.currentAirframeType : ""
    readonly property string curModel: controller ? controller.currentVehicleName : ""
    readonly property bool armed: !!controller && !!controller.vehicle && controller.vehicle.armed

    function typeByName(n) {
        for (var i = 0; i < types.length; i++) if (types[i].name === n) return types[i]
        return null
    }
    function countIn(c) { var n = 0; for (var i = 0; i < types.length; i++) if (inCat(types[i].name, c)) n++; return n }
    function inCat(n, c) { return c === "all" || (c === "fav" ? favs.indexOf(n) >= 0 : catOf(n) === c) }

    // ---- selection ------------------------------------------------------------------------------------------
    property string cat: "fav"
    property string query: ""
    property string selName: ""
    property int selIdx: -1
    property bool armedPress: false
    readonly property var selType: typeByName(selName)
    readonly property bool isCurrent: selName === curType && selIdx === (controller ? controller.currentVehicleIndex : -1)
    readonly property bool canApply: !!selType && selIdx >= 0 && !isCurrent && !!controller && !!controller.vehicle && !armed

    function matches(t) {
        var q = query.trim().toLowerCase()
        if (q === "") return inCat(t.name, cat)
        if (koOf(t.name).toLowerCase().indexOf(q) >= 0 || t.name.toLowerCase().indexOf(q) >= 0) return true
        for (var i = 0; i < t.airframes.length; i++) if (t.airframes[i].text.toLowerCase().indexOf(q) >= 0) return true
        return false
    }
    readonly property var shown: {
        var out = []
        for (var i = 0; i < types.length; i++) if (matches(types[i])) out.push(types[i])
        if (query.trim() === "" && cat === "fav")   // the order people look for them in
            out.sort(function (a, b) { return favs.indexOf(a.name) - favs.indexOf(b.name) })
        return out
    }
    function pickType(n) {
        if (n === selName) return
        selName = n
        var t = typeByName(n)
        selIdx = (n === curType && controller) ? controller.currentVehicleIndex : (t && t.airframes.length > 0 ? 0 : -1)
        armedPress = false
        setAutostart()
    }
    function pickModel(i) { selIdx = i; armedPress = false; setAutostart() }
    function setAutostart() {
        if (controller && selType && selIdx >= 0 && selIdx < selType.airframes.length)
            controller.autostartId = selType.airframes[selIdx].autostartId
    }
    Component.onCompleted: {
        if (curType !== "") {
            cat = favs.indexOf(curType) >= 0 ? "fav" : catOf(curType)
            selName = curType
            selIdx = controller ? controller.currentVehicleIndex : -1
        } else if (types.length > 0) {
            pickType(shown.length > 0 ? shown[0].name : types[0].name)
        }
    }
    Timer { id: armedReset; interval: 4000; onTriggered: root.armedPress = false }

    // ---- small parts -------------------------------------------------------------------------------------------
    component Chip: Rectangle {
        id: ch
        property string text
        property int count: -1
        property bool on: false
        signal clicked()
        implicitWidth: cr.implicitWidth + 22 * root.u
        implicitHeight: 32 * root.u
        radius: height / 2
        color: on ? MLTheme.accent : cm.containsMouse ? MLTheme.hover : MLTheme.panelRaised
        border.color: on ? MLTheme.accent : MLTheme.line
        Row {
            id: cr
            anchors.centerIn: parent
            spacing: 5 * root.u
            Text { text: ch.text; color: ch.on ? MLTheme.onAccent : MLTheme.text; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsSmall; font.weight: ch.on ? Font.Bold : Font.Normal }
            Text { visible: ch.count >= 0; text: ch.count; color: ch.on ? MLTheme.onAccent : MLTheme.faint; opacity: ch.on ? 0.8 : 1; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsSmall }
        }
        MouseArea { id: cm; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: ch.clicked() }
    }
    // the pictures have a dark backdrop of their own: they sit in a dark well on the light theme too
    readonly property color well: "#19212b"

    // ---- layout ------------------------------------------------------------------------------------------------
    readonly property real sideW: Math.max(270 * u, Math.min(340 * u, width * 0.3))

    Item {
        id: left
        anchors { left: parent.left; top: parent.top; bottom: parent.bottom; right: side.left; rightMargin: 14 * root.u }

        Column {
            id: head
            width: parent.width
            spacing: 4 * root.u
            Text {
                text: qsTr("기체 형식")
                color: MLTheme.bright; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsTitle * 1.15; font.weight: Font.Bold
            }
            Text {
                width: parent.width
                wrapMode: Text.WordWrap
                textFormat: Text.StyledText
                color: MLTheme.label; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsSmall
                text: root.curType !== ""
                      ? qsTr("지금 기체: <b><font color=\"%1\">%2</font></b> · %3").arg(MLTheme.ok).arg(root.koOf(root.curType)).arg(root.curModel)
                      : qsTr("기체 형식이 아직 정해지지 않았습니다. 아래에서 골라 주세요.")
            }
            Text {
                width: parent.width
                wrapMode: Text.WordWrap
                color: MLTheme.dim; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsLabel
                text: qsTr("① 형식 고르기  →  ② 오른쪽에서 세부 모델 고르기  →  ③ 적용 후 재시작")
            }
        }

        Flow {
            id: chips
            anchors { top: head.bottom; topMargin: 10 * root.u }
            width: parent.width
            spacing: 6 * root.u
            Repeater {
                model: root.cats
                Chip {
                    visible: modelData.id === "fav" || modelData.id === "all" || root.countIn(modelData.id) > 0
                    text: modelData.name
                    count: modelData.id === "fav" ? -1 : root.countIn(modelData.id)
                    on: root.query.trim() === "" && root.cat === modelData.id
                    onClicked: { root.query = ""; search.text = ""; root.cat = modelData.id }
                }
            }
            Rectangle {
                width: 170 * root.u; height: 32 * root.u; radius: height / 2
                color: MLTheme.panelRaised; border.color: search.activeFocus ? MLTheme.accent : MLTheme.line
                Text {
                    anchors { left: parent.left; leftMargin: 12 * root.u; verticalCenter: parent.verticalCenter }
                    visible: search.text === ""
                    text: qsTr("⌕ 이름으로 찾기"); color: MLTheme.faint; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsSmall
                }
                TextInput {
                    id: search
                    anchors { fill: parent; leftMargin: 12 * root.u; rightMargin: 12 * root.u }
                    verticalAlignment: TextInput.AlignVCenter
                    clip: true
                    color: MLTheme.text; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsSmall
                    selectByMouse: true
                    onTextChanged: root.query = text
                }
            }
        }

        GridView {
            id: grid
            anchors { top: chips.bottom; topMargin: 12 * root.u; left: parent.left; right: parent.right; bottom: parent.bottom }
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: ScrollBar { }
            readonly property int cols: Math.max(2, Math.floor(width / (200 * root.u)))
            cellWidth: Math.floor(width / cols)
            cellHeight: cellWidth * 0.55 + 58 * root.u
            model: root.shown

            delegate: Item {
                width: grid.cellWidth; height: grid.cellHeight
                readonly property bool sel: modelData.name === root.selName
                readonly property bool cur: modelData.name === root.curType
                Rectangle {
                    anchors { fill: parent; margins: 5 * root.u }
                    radius: 10 * root.u
                    color: MLTheme.panelRaised
                    border.width: sel ? 2 : 1
                    border.color: sel ? MLTheme.accent : cardMouse.containsMouse ? MLTheme.lineStrong : MLTheme.line
                    clip: true
                    Rectangle {
                        id: pic
                        anchors { left: parent.left; right: parent.right; top: parent.top; margins: 1 }
                        height: parent.width * 0.55
                        radius: 9 * root.u
                        color: root.picIsOurs(modelData) ? root.well : MLTheme.tile
                        Image {
                            anchors.fill: parent
                            anchors.margins: root.picIsOurs(modelData) ? 0 : 10 * root.u
                            source: root.picOf(modelData)
                            fillMode: root.picIsOurs(modelData) ? Image.PreserveAspectCrop : Image.PreserveAspectFit
                            smooth: true; mipmap: true; asynchronous: true
                        }
                        Rectangle {
                            visible: cur
                            anchors { left: parent.left; top: parent.top; margins: 7 * root.u }
                            width: curT.implicitWidth + 14 * root.u; height: 22 * root.u; radius: 11 * root.u
                            color: MLTheme.alpha(MLTheme.ok, 0.85)
                            Text { id: curT; anchors.centerIn: parent; text: qsTr("지금 기체"); color: "#06140b"; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsLabel; font.weight: Font.Bold }
                        }
                        Rectangle {
                            visible: sel && !cur
                            anchors { right: parent.right; top: parent.top; margins: 7 * root.u }
                            width: selT.implicitWidth + 14 * root.u; height: 22 * root.u; radius: 11 * root.u
                            color: MLTheme.accent
                            Text { id: selT; anchors.centerIn: parent; text: qsTr("선택"); color: MLTheme.onAccent; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsLabel; font.weight: Font.Bold }
                        }
                    }
                    Column {
                        anchors { left: parent.left; right: parent.right; top: pic.bottom; margins: 9 * root.u; topMargin: 6 * root.u }
                        spacing: 1 * root.u
                        Text {
                            width: parent.width; elide: Text.ElideRight
                            text: root.koOf(modelData.name)
                            color: MLTheme.bright; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsBody; font.weight: Font.Bold
                        }
                        Item {
                            width: parent.width; height: enT.implicitHeight
                            Text { id: enT; width: parent.width - cntT.implicitWidth - 6 * root.u; elide: Text.ElideRight; text: modelData.name; color: MLTheme.dim; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsLabel }
                            Text { id: cntT; anchors.right: parent.right; text: qsTr("모델 %1").arg(modelData.airframes.length); color: MLTheme.faint; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsLabel }
                        }
                    }
                    MouseArea { id: cardMouse; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: root.pickType(modelData.name) }
                }
            }
            Text {
                visible: grid.count === 0
                anchors.centerIn: parent
                text: root.types.length === 0 ? qsTr("기체에서 형식 목록을 받지 못했습니다") : qsTr("찾는 형식이 없습니다")
                color: MLTheme.dim; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsBody
            }
        }
    }

    // ---- the chosen kind: picture, what it is, its models, apply ------------------------------------------------
    Rectangle {
        id: side
        anchors { right: parent.right; top: parent.top; bottom: parent.bottom }
        width: root.sideW
        radius: 12 * root.u
        color: MLTheme.panel
        border.color: MLTheme.line

        Text {
            visible: !root.selType
            anchors.centerIn: parent
            width: parent.width - 40 * root.u
            horizontalAlignment: Text.AlignHCenter; wrapMode: Text.WordWrap
            text: qsTr("왼쪽에서 기체 형식을 고르세요")
            color: MLTheme.dim; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsBody
        }

        Item {
            visible: !!root.selType
            anchors { fill: parent; margins: 14 * root.u }

            Rectangle {
                id: bigPic
                width: parent.width; height: width * 0.55; radius: 8 * root.u
                color: root.picIsOurs(root.selType) ? root.well : MLTheme.tile
                Image {
                    anchors.fill: parent
                    anchors.margins: root.picIsOurs(root.selType) ? 0 : 14 * root.u
                    source: root.picOf(root.selType)
                    fillMode: root.picIsOurs(root.selType) ? Image.PreserveAspectCrop : Image.PreserveAspectFit
                    smooth: true; mipmap: true
                }
            }
            Column {
                id: about
                anchors { top: bigPic.bottom; topMargin: 10 * root.u; left: parent.left; right: parent.right }
                spacing: 3 * root.u
                Text { text: root.selType ? root.koOf(root.selType.name) : ""; color: MLTheme.bright; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsTitle; font.weight: Font.Bold }
                Text { text: root.selType ? root.selType.name : ""; color: MLTheme.dim; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsLabel }
                Text {
                    width: parent.width; wrapMode: Text.WordWrap; topPadding: 4 * root.u
                    visible: text !== ""
                    text: root.selType ? root.descOf(root.selType.name) : ""
                    color: MLTheme.label; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsSmall; lineHeight: 1.15
                }
                Text {
                    topPadding: 8 * root.u
                    text: qsTr("② 세부 모델 (%1)").arg(root.selType ? root.selType.airframes.length : 0)
                    color: MLTheme.dim; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsLabel
                }
            }
            ListView {
                id: models
                anchors { top: about.bottom; topMargin: 6 * root.u; left: parent.left; right: parent.right; bottom: applyBox.top; bottomMargin: 10 * root.u }
                clip: true
                spacing: 4 * root.u
                boundsBehavior: Flickable.StopAtBounds
                ScrollBar.vertical: ScrollBar { }
                model: root.selType ? root.selType.airframes : []
                delegate: Rectangle {
                    readonly property bool on: index === root.selIdx
                    readonly property bool now: root.selName === root.curType && !!root.controller && index === root.controller.currentVehicleIndex
                    width: models.width - 6 * root.u
                    height: Math.max(34 * root.u, mt.implicitHeight + 14 * root.u)
                    radius: 7 * root.u
                    color: on ? MLTheme.alpha(MLTheme.accent, 0.16) : mm.containsMouse ? MLTheme.hover : MLTheme.panelRaised
                    border.color: on ? MLTheme.accent : MLTheme.line
                    Text {
                        id: mt
                        anchors { left: parent.left; leftMargin: 10 * root.u; right: nowT.left; rightMargin: 6 * root.u; verticalCenter: parent.verticalCenter }
                        wrapMode: Text.WordWrap
                        text: modelData.text
                        color: MLTheme.text; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsSmall; font.weight: on ? Font.DemiBold : Font.Normal
                    }
                    Text {
                        id: nowT
                        anchors { right: parent.right; rightMargin: 10 * root.u; verticalCenter: parent.verticalCenter }
                        text: now ? qsTr("지금") : ""
                        color: MLTheme.ok; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsLabel; font.weight: Font.Bold
                    }
                    MouseArea { id: mm; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: root.pickModel(index) }
                }
            }

            Column {
                id: applyBox
                anchors { left: parent.left; right: parent.right; bottom: parent.bottom }
                spacing: 8 * root.u
                Rectangle {
                    width: parent.width
                    height: warnT.implicitHeight + 16 * root.u
                    radius: 8 * root.u
                    color: MLTheme.cautionFill
                    border.color: MLTheme.alpha(MLTheme.caution, 0.6)
                    Text {
                        id: warnT
                        anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter; margins: 10 * root.u }
                        wrapMode: Text.WordWrap
                        text: qsTr("⚠ 적용하면 조종기 보정을 뺀 기체 설정이 모두 기본값으로 바뀌고 기체가 재시작됩니다. 시동이 걸려 있거나 비행 중에는 바꿀 수 없습니다.")
                        color: MLTheme.caution; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsLabel; lineHeight: 1.15
                    }
                }
                Rectangle {
                    width: parent.width; height: 44 * root.u; radius: 8 * root.u
                    opacity: root.canApply ? 1 : 0.5
                    color: !root.canApply ? MLTheme.panelRaised
                         : root.armedPress ? MLTheme.caution
                         : (am.pressed ? Qt.darker(MLTheme.accent, 1.2) : MLTheme.accent)
                    border.color: root.canApply ? "transparent" : MLTheme.line
                    Text {
                        anchors.centerIn: parent
                        text: !root.controller || !root.controller.vehicle ? qsTr("기체가 연결되지 않았습니다")
                            : root.armed ? qsTr("시동 중에는 바꿀 수 없습니다")
                            : root.isCurrent ? qsTr("지금 기체와 같습니다")
                            : root.armedPress ? qsTr("한 번 더 누르면 적용하고 재시작")
                            : qsTr("③ 적용 후 재시작")
                        color: root.canApply ? (root.armedPress ? "#1a1000" : MLTheme.onAccent) : MLTheme.dim
                        font.family: MLTheme.sans; font.pixelSize: MLTheme.fsBody; font.weight: Font.Bold
                    }
                    MouseArea {
                        id: am
                        anchors.fill: parent
                        enabled: root.canApply
                        cursorShape: Qt.PointingHandCursor
                        onClicked: {
                            if (!root.armedPress) { root.armedPress = true; armedReset.restart(); return }
                            root.armedPress = false
                            root.setAutostart()
                            console.log("MLAIRFRAME apply " + root.selName + " / " + root.selType.airframes[root.selIdx].text + " " + root.controller.autostartId)
                            if (typeof mlVoice !== "undefined") mlVoice.guide(["frame_applied"])
                            root.controller.changeAutostart()
                        }
                    }
                }
            }
        }
    }
}
