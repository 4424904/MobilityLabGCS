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
    color: MLTheme.panelSolid

    property var planMasterController
    property bool showRallyPointsHelp: false

    signal toolbarButtonClicked()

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
            QGroundControl.showMessageDialog(_root, qsTr("Download"),
                                             qsTr("You have unsaved changes. Downloading from the Vehicle will lose these changes. Are you sure?"),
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
                msg = qsTr("You have unsaved/unsent changes. Loading a new Plan will lose these changes. Are you sure?")
            } else if (_saveDirty) {
                msg = qsTr("You have unsaved changes. Loading a new Plan will lose these changes. Are you sure?")
            } else {
                msg = qsTr("You have unsent changes. Loading a new Plan will lose these changes. Are you sure?")
            }
            QGroundControl.showMessageDialog(_root, qsTr("Open Plan"), msg, Dialog.Yes | Dialog.Cancel,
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
            QGroundControl.showMessageDialog(_root, qsTr("Clear"),
                                             qsTr("Are you sure you want to remove all the items from the plan editor?"),
                                             Dialog.Yes | Dialog.Cancel,
                                             function() { planMasterController.removeAll() })
        } else {
            QGroundControl.showMessageDialog(_root, qsTr("Clear"),
                                             qsTr("Are you sure you want to remove the plan from the vehicle and the plan editor?"),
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
                anchors.verticalCenter: parent.verticalCenter
                text: qsTr("미션 계획"); font.pixelSize: MLTheme.fsTitle; font.weight: Font.DemiBold; color: MLTheme.bright
            }
        }
        MouseArea { id: logoMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: mainWindow.showToolSelectDialog() }
    }
    Rectangle { id: sep; anchors.left: logoButton.right; anchors.verticalCenter: parent.verticalCenter; width: 1; height: parent.height * 0.5; color: MLTheme.line }

    Flickable {
        id: toolsFlickable
        anchors.left: sep.right
        anchors.leftMargin: 10 * u
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        anchors.right: parent.right
        contentWidth: tools.implicitWidth + 20 * u
        flickableDirection: Flickable.HorizontalFlick
        boundsBehavior: Flickable.StopAtBounds
        clip: true

        Row {
            id: tools
            anchors.verticalCenter: parent.verticalCenter
            spacing: 6 * u

            MLIconButton {
                objectName: "planToolbar_flyButton"
                size: _root._btnH; glyph: "‹"; label: qsTr("비행 화면")
                tip: qsTr("비행 관제 화면으로 돌아갑니다")
                onClicked: if (mainWindow.allowViewSwitch()) mainWindow.showFlyView()
            }
            Rectangle { width: 1; height: _root._btnH * 0.6; anchors.verticalCenter: parent.verticalCenter; color: MLTheme.line }
            MLIconButton {
                objectName: "planToolbar_openButton"
                size: _root._btnH; label: qsTr("Open")
                enabledState: !_root._syncInProgress
                onClicked: if (enabledState) { _root.toolbarButtonClicked(); _root._openButtonClicked() }
            }
            MLIconButton {
                objectName: "planToolbar_saveButton"
                size: _root._btnH; label: qsTr("Save")
                enabledState: !_root._syncInProgress && _root._hasPlanItems
                checked: _root._saveDirty && enabledState
                tip: _root._saveDirty ? qsTr("저장하지 않은 변경이 있습니다") : ""
                onClicked: if (enabledState) { _root.toolbarButtonClicked(); _root._saveButtonClicked() }
            }
            MLIconButton {
                objectName: "planToolbar_uploadButton"
                visible: !_root._syncInProgress
                size: _root._btnH; label: qsTr("Upload")
                tone: MLTheme.active
                enabledState: !_root._syncInProgress && _root._hasPlanItems && !_root._controllerOffline
                checked: _root._uploadDirty && enabledState
                tip: _root._controllerOffline ? qsTr("연결된 기체가 없습니다") : (_root._uploadDirty ? qsTr("기체에 아직 보내지 않은 변경이 있습니다") : "")
                onClicked: if (enabledState) { _root.toolbarButtonClicked(); _root._uploadClicked() }
            }
            MLIconButton {
                objectName: "planToolbar_downloadButton"
                visible: !_root._syncInProgress
                size: _root._btnH; glyph: "⇩"; label: qsTr("Download")
                enabledState: !_root._syncInProgress && !_root._controllerOffline
                onClicked: if (enabledState) { _root.toolbarButtonClicked(); _root._downloadClicked() }
            }
            MLIconButton {
                objectName: "planToolbar_clearButton"
                size: _root._btnH; glyph: "⌫"; label: qsTr("Clear")
                tone: MLTheme.caution
                enabledState: !_root._syncInProgress
                onClicked: if (enabledState) { _root.toolbarButtonClicked(); _root._clearClicked() }
            }
            MLIconButton {
                id: moreButton
                objectName: "planToolbar_hamburgerButton"
                size: _root._btnH; glyph: "⋯"
                tip: qsTr("다른 이름으로 저장 · KML 저장")
                onClicked: { _root.toolbarButtonClicked(); morePopup.open() }
            }
            MLText {
                visible: _root.showRallyPointsHelp
                anchors.verticalCenter: parent.verticalCenter
                text: qsTr("Click in map to add rally points")
                color: MLTheme.label; font.pixelSize: MLTheme.fsSmall
            }
            MLText {
                visible: _root._syncInProgress
                anchors.verticalCenter: parent.verticalCenter
                text: qsTr("Syncing Mission") + "  " + Math.round(_root._controllerProgressPct * 100) + "%"
                color: MLTheme.accent; font.pixelSize: MLTheme.fsSmall
            }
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
                size: 32 * u; label: qsTr("Save as...")
                enabledState: !_root._syncInProgress && _root._hasPlanItems
                onClicked: if (enabledState) { morePopup.close(); planMasterController.saveToSelectedFile() }
            }
            MLIconButton {
                size: 32 * u; label: qsTr("Save as KML")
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
