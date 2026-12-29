// MobilityLab GCS (v1.3.4): Plan view top bar in the MobilityLab style. Same actions as QGC v5.1.5's
// PlanViewToolBar + PlanToolBarIndicators (open, save, upload, download, clear, save as, save as KML),
// with the same unsaved / unsent change checks; adds the page title and a way back to the fly view.
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs

import QGroundControl
import QGroundControl.Controls

import MobilityLab.Controls

Rectangle {
    id: _root
    width: parent.width
    height: ScreenTools.toolbarHeight
    gradient: Gradient {
        GradientStop { position: 0.0; color: MLTheme.depth ? MLTheme.barTop : String(MLTheme.panelHeader) }
        GradientStop { position: 1.0; color: MLTheme.depth ? MLTheme.barBottom : String(MLTheme.panelSolid) }
    }

    property var planMasterController
    property bool showRallyPointsHelp: false
    property var map                                   // v1.3.7: the plan map (offline map chip)

    signal toolbarButtonClicked()
    signal offlineSaveRequested()                      // v1.3.7: PlanView opens its MLOfflineMaps
    signal offlineListRequested()
    signal examplesRequested()                         // v1.3.29 예시 미션 on the bar (PlanView opens its picker)
    property bool examplesAvailable: false

    readonly property real u: MLTheme.u
    property var _missionController: planMasterController.missionController
    property real _controllerProgressPct: _missionController.progressPct
    property bool _controllerOffline: planMasterController.offline
    property bool _saveDirty: planMasterController.dirtyForSave
    property bool _uploadDirty: planMasterController.dirtyForUpload
    property bool _syncInProgress: planMasterController.syncInProgress
    property bool _hasPlanItems: planMasterController.containsItems
    readonly property real _btnH: Math.min(height - 12 * u, 34 * u)

    function _uploadClicked() { planMasterController.upload() }

    function _downloadClicked() {
        if (_saveDirty) {
            QGroundControl.showMessageDialog(_root, qsTr("내려받기"),
                                             qsTr("저장하지 않은 변경이 있습니다. 기체에서 내려받으면 이 변경이 사라집니다. 계속할까요?"),
                                             Dialog.Yes | Dialog.Cancel,
                                             function() { planMasterController.loadFromVehicle() })
        } else {
            planMasterController.loadFromVehicle()
        }
    }

    function _openButtonClicked() {
        let planSafeOnDisk = !_saveDirty && planMasterController.currentPlanFile !== ""
        let unsentChanges = _uploadDirty && !_controllerOffline && !planSafeOnDisk
        if (_saveDirty || unsentChanges) {
            let msg
            if (_saveDirty && unsentChanges) {
                msg = qsTr("저장하지 않았거나 기체에 보내지 않은 변경이 있습니다. 새 계획을 불러오면 이 변경이 사라집니다. 계속할까요?")
            } else if (_saveDirty) {
                msg = qsTr("저장하지 않은 변경이 있습니다. 새 계획을 불러오면 이 변경이 사라집니다. 계속할까요?")
            } else {
                msg = qsTr("기체에 보내지 않은 변경이 있습니다. 새 계획을 불러오면 이 변경이 사라집니다. 계속할까요?")
            }
            QGroundControl.showMessageDialog(_root, qsTr("계획 열기"), msg, Dialog.Yes | Dialog.Cancel,
                                             function() { planMasterController.loadFromSelectedFile() })
        } else {
            planMasterController.loadFromSelectedFile()
        }
    }

    function _saveButtonClicked() {
        if (planMasterController.currentPlanFile === "") {
            planMasterController.saveToSelectedFile()
        } else {
            planMasterController.saveToCurrent()
        }
    }

    function _saveAsKMLClicked() {
        if (_missionController.visualItems.count > 1) {
            planMasterController.saveKmlToSelectedFile()
        }
    }

    function _clearClicked() {
        if (planMasterController.offline) {
            QGroundControl.showMessageDialog(_root, qsTr("지우기"),
                                             qsTr("계획 편집기의 모든 항목을 지울까요?"),
                                             Dialog.Yes | Dialog.Cancel,
                                             function() { planMasterController.removeAll() })
        } else {
            QGroundControl.showMessageDialog(_root, qsTr("지우기"),
                                             qsTr("기체와 계획 편집기에서 계획을 지울까요?"),
                                             Dialog.Yes | Dialog.Cancel,
                                             function() { planMasterController.removeAllFromVehicle() })
        }
    }

    Rectangle { anchors.left: parent.left; anchors.right: parent.right; anchors.bottom: parent.bottom; height: 1; color: MLTheme.line }

    // logo: the MobilityLab main menu (same as the fly view)
    Rectangle {
        id: logoButton
        objectName: "toolbar_qgcLogo"
        anchors.left: parent.left
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        width: logoRow.implicitWidth + 28 * u
        color: logoMa.containsMouse ? MLTheme.hover : "transparent"
        Row {
            id: logoRow
            anchors.centerIn: parent
            spacing: 10 * u
            Image {
                anchors.verticalCenter: parent.verticalCenter
                source: "/MobilityLab/logo.svg"
                height: 18 * u; width: height * 1.4
                sourceSize.height: height * 2
                fillMode: Image.PreserveAspectFit
            }
            MLText {
                visible: _root.width > 1280 * u
                anchors.verticalCenter: parent.verticalCenter
                text: "MOBILITY LAB"; elide: Text.ElideNone
                font.pixelSize: 13 * u; font.weight: Font.DemiBold; font.letterSpacing: 2.3 * u
            }
            // v1.3.39 the DEMO mark here too (every other tab shows it): a plan made now is for simulated vehicles
            Rectangle {
                readonly property bool on: typeof mlDemo !== "undefined" && mlDemo.active
                visible: on
                anchors.verticalCenter: parent.verticalCenter
                width: demoTxt.implicitWidth + 16 * u; height: 20 * u; radius: 3 * u
                color: Qt.rgba(MLTheme.demo.r, MLTheme.demo.g, MLTheme.demo.b, 0.14)
                border.color: MLTheme.demo
                MLText { id: demoTxt; anchors.centerIn: parent; text: "DEMO"; color: MLTheme.demo; font.family: MLTheme.mono; font.pixelSize: MLTheme.fsLabel; font.weight: Font.DemiBold; font.letterSpacing: 1.2 * u }
            }
        }
        MouseArea { id: logoMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: mainWindow.showToolSelectDialog() }
        Rectangle { anchors.right: parent.right; width: 1; height: parent.height; color: MLTheme.line }
    }
    // v1.3.29 navigation tabs (the same in every view)
    Item {
        id: navCell
        anchors.left: logoButton.right
        anchors.top: parent.top; anchors.bottom: parent.bottom
        width: nav.widthFor(nav.mode)
        MLNavTabs { id: nav; anchors.fill: parent; current: "plan"; mode: _root.width > 2300 * u ? "full" : (_root.width > 1350 * u ? "text" : "icon") }
    }
    Rectangle { id: sep; anchors.left: navCell.right; anchors.verticalCenter: parent.verticalCenter; width: 1; height: parent.height * 0.5; color: MLTheme.line }

    Flickable {
        id: toolsFlickable
        anchors.left: sep.right
        anchors.leftMargin: 10 * u
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        anchors.right: statusRow.left
        anchors.rightMargin: 8 * u
        contentWidth: tools.implicitWidth + 20 * u
        flickableDirection: Flickable.HorizontalFlick
        boundsBehavior: Flickable.StopAtBounds
        clip: true

        Row {
            id: tools
            anchors.verticalCenter: parent.verticalCenter
            spacing: 6 * u

            MLIconButton {
                objectName: "planToolbar_openButton"
                size: _root._btnH; label: qsTr("열기")
                enabledState: !_root._syncInProgress
                onClicked: if (enabledState) { _root.toolbarButtonClicked(); _root._openButtonClicked() }
            }
            MLIconButton {
                objectName: "planToolbar_saveButton"
                size: _root._btnH; label: qsTr("저장")
                enabledState: !_root._syncInProgress && _root._hasPlanItems
                checked: _root._saveDirty && enabledState
                tip: _root._saveDirty ? qsTr("저장하지 않은 변경이 있습니다") : ""
                onClicked: if (enabledState) { _root.toolbarButtonClicked(); _root._saveButtonClicked() }
            }
            MLIconButton {
                objectName: "planToolbar_uploadButton"
                visible: !_root._syncInProgress
                size: _root._btnH; label: qsTr("업로드")
                tone: MLTheme.active
                enabledState: !_root._syncInProgress && _root._hasPlanItems && !_root._controllerOffline
                checked: _root._uploadDirty && enabledState
                tip: _root._controllerOffline ? qsTr("연결된 기체가 없습니다") : (_root._uploadDirty ? qsTr("기체에 아직 보내지 않은 변경이 있습니다") : "")
                onClicked: if (enabledState) { _root.toolbarButtonClicked(); _root._uploadClicked() }
            }
            MLIconButton {
                objectName: "planToolbar_downloadButton"
                visible: !_root._syncInProgress
                size: _root._btnH; glyph: "⇩"; label: qsTr("내려받기")
                enabledState: !_root._syncInProgress && !_root._controllerOffline
                onClicked: if (enabledState) { _root.toolbarButtonClicked(); _root._downloadClicked() }
            }
            MLIconButton {
                objectName: "planToolbar_clearButton"
                size: _root._btnH; glyph: "⌫"; label: qsTr("지우기")
                tone: MLTheme.caution
                enabledState: !_root._syncInProgress
                onClicked: if (enabledState) { _root.toolbarButtonClicked(); _root._clearClicked() }
            }
            MLIconButton {
                id: moreButton
                objectName: "planToolbar_hamburgerButton"
                size: _root._btnH; glyph: "⋯"
                tip: qsTr("다른 이름으로 저장 · KML 저장 · 오프라인 지도")
                onClicked: { _root.toolbarButtonClicked(); morePopup.open() }
            }
            Rectangle { visible: _root.examplesAvailable; width: 1; height: _root._btnH * 0.6; anchors.verticalCenter: parent.verticalCenter; color: MLTheme.line }
            MLIconButton {
                objectName: "planToolbar_examplesButton"
                visible: _root.examplesAvailable
                size: _root._btnH; glyph: "★"; label: qsTr("예시 미션")
                tip: qsTr("예시 미션 — 1대 예시를 계획에 넣거나 편대 예시를 엽니다")
                onClicked: { _root.toolbarButtonClicked(); examplesPopup.opened ? examplesPopup.close() : examplesPopup.open() }
                Popup {
                    id: examplesPopup
                    y: parent.height + 6 * u
                    padding: 8 * u
                    background: Rectangle { color: MLTheme.panelSolid; border.color: MLTheme.lineStrong; radius: 10 * u }
                    contentItem: Column {
                        spacing: 4 * u
                        MLIconButton {
                            size: 34 * u; glyph: "+"; label: qsTr("1대 예시 미션을 이 계획에 넣기")
                            onClicked: { examplesPopup.close(); _root.examplesRequested() }
                        }
                        MLIconButton {
                            size: 34 * u; glyph: "›"; label: qsTr("편대 예시 미션 (연결된 기체 · 비행 화면)")
                            onClicked: { examplesPopup.close(); if (mainWindow.allowViewSwitch()) { mainWindow.showFlyView(); MLState.missionTplOpen = true } }
                        }
                    }
                }
            }
            // v1.3.7 offline maps right from the plan bar
            Rectangle { width: 1; height: _root._btnH * 0.6; anchors.verticalCenter: parent.verticalCenter; color: MLTheme.line }
            MLIconButton {
                objectName: "planToolbar_offlineSaveButton"
                size: _root._btnH; glyph: "⇩"; label: qsTr("현재 지도 저장")
                tip: qsTr("지금 보이는 지역을 오프라인 지도로 저장합니다 (지도 종류·확대 단계 자동)")
                onClicked: _root.offlineSaveRequested()
            }
            MLIconButton {
                objectName: "planToolbar_offlineListButton"
                size: _root._btnH; glyph: "☰"; label: qsTr("오프라인 지도")
                tip: qsTr("저장한 지도 목록 — 고르면 그 시험장으로 이동합니다 · 가져오기 · 내보내기")
                onClicked: _root.offlineListRequested()
            }
            MLText {
                visible: _root.showRallyPointsHelp
                anchors.verticalCenter: parent.verticalCenter
                text: qsTr("지도를 클릭해 집결 지점을 추가하세요")
                color: MLTheme.label; font.pixelSize: MLTheme.fsSmall
            }
            MLText {
                visible: _root._syncInProgress
                anchors.verticalCenter: parent.verticalCenter
                text: qsTr("미션 동기화 중") + "  " + Math.round(_root._controllerProgressPct * 100) + "%"
                color: MLTheme.accent; font.pixelSize: MLTheme.fsSmall
            }
        }
    }

    // ---- v1.3.7 at a glance: is the plan saved, is it on the vehicle, which map ---------------------
    Row {
        id: statusRow
        anchors.right: parent.right
        anchors.rightMargin: 10 * u
        anchors.verticalCenter: parent.verticalCenter
        spacing: 6 * u
        // file
        Rectangle {
            visible: _root._hasPlanItems
            height: 26 * u; radius: 13 * u
            width: fileTxt.implicitWidth + 30 * u
            color: MLTheme.tile
            border.color: _root._saveDirty ? MLTheme.caution : MLTheme.line
            Rectangle { x: 10 * u; anchors.verticalCenter: parent.verticalCenter; width: 7 * u; height: width; radius: width / 2; color: _root._saveDirty ? MLTheme.caution : MLTheme.active }
            MLText {
                id: fileTxt
                x: 22 * u; anchors.verticalCenter: parent.verticalCenter
                font.pixelSize: MLTheme.fsLabel
                text: _root._saveDirty ? qsTr("파일 저장 안 됨")
                                       : (planMasterController.currentPlanFile !== "" ? qsTr("저장됨 · %1").arg(planMasterController.currentPlanFileName) : qsTr("파일 저장 안 됨"))
            }
        }
        // vehicle
        Rectangle {
            visible: _root._hasPlanItems || !_root._controllerOffline
            height: 26 * u; radius: 13 * u
            width: vehTxt.implicitWidth + 30 * u
            color: MLTheme.tile
            readonly property color tone: _root._controllerOffline ? MLTheme.faint
                                         : (_root._syncInProgress ? MLTheme.accent : (_root._uploadDirty ? MLTheme.caution : MLTheme.active))
            border.color: _root._uploadDirty && !_root._controllerOffline ? MLTheme.caution : MLTheme.line
            Rectangle { x: 10 * u; anchors.verticalCenter: parent.verticalCenter; width: 7 * u; height: width; radius: width / 2; color: parent.tone }
            MLText {
                id: vehTxt
                x: 22 * u; anchors.verticalCenter: parent.verticalCenter
                font.pixelSize: MLTheme.fsLabel
                text: _root._controllerOffline ? qsTr("기체 없음 · 파일로만 저장")
                    : _root._syncInProgress ? qsTr("기체와 주고받는 중")
                    : _root._uploadDirty ? qsTr("기체에 아직 안 보냄")
                    : (_root._hasPlanItems ? qsTr("기체 미션과 같음") : qsTr("기체 연결됨"))
            }
        }
        MLMapStatus {
            map: _root.map
            compact: _root.width < 2300 * u
            anchors.verticalCenter: parent.verticalCenter
            width: implicitWidth; height: implicitHeight
            visible: !!_root.map && _root.width > 1100 * u
            onClicked: _root.offlineListRequested()
        }
    }

    Popup {
        id: morePopup
        parent: moreButton
        y: moreButton.height + 6 * u
        padding: 8 * u
        background: Rectangle { color: MLTheme.panelSolid; border.color: MLTheme.line; radius: 8 * u }
        contentItem: Column {
            spacing: 4 * u
            MLIconButton {
                objectName: "planToolbar_saveAsButton"
                size: 32 * u; label: qsTr("다른 이름으로 저장...")
                enabledState: !_root._syncInProgress && _root._hasPlanItems
                onClicked: if (enabledState) { morePopup.close(); planMasterController.saveToSelectedFile() }
            }
            MLIconButton {
                size: 32 * u; glyph: "⇩"; label: qsTr("현재 지도 저장 (오프라인)")
                onClicked: { morePopup.close(); _root.offlineSaveRequested() }
            }
            MLIconButton {
                size: 32 * u; glyph: "☰"; label: qsTr("오프라인 지도 목록")
                onClicked: { morePopup.close(); _root.offlineListRequested() }
            }
            MLIconButton {
                size: 32 * u; label: qsTr("KML로 저장")
                enabledState: !_root._syncInProgress && _root._hasPlanItems
                onClicked: if (enabledState) { morePopup.close(); _root._saveAsKMLClicked() }
            }
        }
    }

    // mission transfer progress (thin bar along the bottom)
    Rectangle {
        id: progressBar
        anchors.left: parent.left
        anchors.bottom: parent.bottom
        height: 3 * u
        width: _root._controllerProgressPct * parent.width
        color: MLTheme.active
        visible: false
    }
    Connections {
        target: _root._missionController
        function onProgressPctChanged(progressPct) {
            if (progressPct === 1) {
                if (_root.visible) resetProgressTimer.start()
                else progressBar.visible = false
            } else if (progressPct > 0) {
                progressBar.visible = true
            }
        }
    }
    Timer { id: resetProgressTimer; interval: 3000; onTriggered: progressBar.visible = false }
}
