import QtQuick
import QtQuick.Controls

import QGroundControl
import QGroundControl.Controls

import MobilityLab.Controls

// MobilityLab GCS v1.3.31: 기록·분석 tab — QGC v5.1.5's AnalyzeView in the console's look. Same pages
// and the same page handling (vehicle-only pages, pop-out windows); the flight records page that
// MLPlugin::analyzePages() puts first is shown under 비행 기록, QGC's pages under 정비 도구.
Rectangle {
    id:     _root
    color:  MLTheme.bg
    z:      QGroundControl.zOrderTopMost

    readonly property real  _defaultTextHeight:     ScreenTools.defaultFontPixelHeight
    readonly property real  _defaultTextWidth:      ScreenTools.defaultFontPixelWidth
    readonly property real  _horizontalMargin:      _defaultTextWidth / 2
    readonly property real  _verticalMargin:        _defaultTextHeight / 2

    property var  _activeVehicle: QGroundControl.multiVehicleManager.activeVehicle
    property var  _currentPage:   null
    property var  _currentItem:   null
    // Destroy the in-panel page item while panelContainer is still alive, before the
    // loader clears the source and tears down this component.
    Component.onDestruction: mainWindow.destroyInPanelAnalyzePage()

    function _loadPage(source) {
        // Clear reference before calling mainWindow.createAnalyzePage (which destroys the old item).
        _currentItem = null
        if (source !== "") {
            // mainWindow creates and owns the item (QObject parent = mainWindow) so it
            // survives AnalyzeView being unloaded in the popped-out case.
            // anchors.fill: parent in AnalyzePage.qml automatically fills panelContainer.
            _currentItem = mainWindow.createAnalyzePage(source)
            if (_currentItem) {
                _currentItem.parent = panelContainer
            }
        } else {
            mainWindow.destroyInPanelAnalyzePage()
        }
    }

    function _updatePanelSource() {
        if (_currentPage) {
            if (_currentPage.requiresVehicle && !_activeVehicle) {
                _loadPage("")
            } else {
                _loadPage(_currentPage.url)
            }
        }
    }

    on_ActiveVehicleChanged: {
        if (_currentPage && _currentPage.requiresVehicle) {
            _loadPage("")
            if (_activeVehicle) {
                Qt.callLater(_updatePanelSource)
            }
        }
    }

    // This need to block click event leakage to underlying map.
    DeadMouseArea {
        anchors.fill: parent
    }

    Rectangle {
        x:              12 * MLTheme.u
        y:              12 * MLTheme.u
        width:          buttonScroll.width + 28 * MLTheme.u
        height:         parent.height - 24 * MLTheme.u
        radius:         MLTheme.panelRadius
        color:          MLTheme.panelSolid
        border.color:   MLTheme.line
        MLPanelChrome { radius: parent.radius }
    }
    MLText {
        id:             navTitle
        x:              26 * MLTheme.u
        y:              28 * MLTheme.u
        text:           qsTr("기록·분석")
        font.pixelSize: MLTheme.fsTitle
        font.weight:    Font.DemiBold
        color:          MLTheme.bright
    }

    QGCFlickable {
        id:                 buttonScroll
        width:              Math.max(buttonColumn.width, 240 * MLTheme.u)
        anchors.topMargin:  14 * MLTheme.u
        anchors.top:        navTitle.bottom
        anchors.bottom:     parent.bottom
        anchors.bottomMargin: 24 * MLTheme.u
        anchors.leftMargin: 26 * MLTheme.u
        anchors.left:       parent.left
        contentHeight:      buttonColumn.height
        flickableDirection: Flickable.VerticalFlick
        clip:               true

        Column {
            id:         buttonColumn
            width:      Math.max(_maxButtonWidth, 220 * MLTheme.u)
            spacing:    _defaultTextHeight / 2

            property real _maxButtonWidth: {
                var maxW = 0
                for (var i = 0; i < buttonRepeater.count; i++) {
                    var item = buttonRepeater.itemAt(i)
                    var btn = item && item.children.length > 1 ? item.children[1] : null      // the SubMenuButton under its label
                    if (btn) maxW = Math.max(maxW, btn.implicitWidth)
                }
                return maxW
            }

            Repeater {
                id:     buttonRepeater
                model:  QGroundControl.corePlugin ? QGroundControl.corePlugin.analyzePages : []

                Component.onCompleted: {
                    if (count > 0) {
                        _currentPage = QGroundControl.corePlugin.analyzePages[0]
                        panelContainer.title = _currentPage.title
                        _updatePanelSource()
                    }
                }

                Column {
                  spacing: 4 * MLTheme.u
                  // v1.3.31: section labels — 비행 기록 (MobilityLab) · 정비 도구 (QGC pages)
                  MLText {
                      visible: index === 0 || index === 1
                      topPadding: index === 1 ? 10 * MLTheme.u : 0
                      text: index === 0 ? qsTr("비행 기록 · 보고서") : qsTr("정비 도구")
                      font.pixelSize: MLTheme.fsLabel
                      color: MLTheme.dim
                  }
                  SubMenuButton {
                    objectName:         "analyzeButton_" + modelData.title
                    imageResource:      modelData.icon
                    text:               String(modelData.url).indexOf("MLRecordsPage") >= 0 ? qsTr("비행 기록") : modelData.title
                    width:              buttonColumn.width
                    checked:            _currentPage === modelData

                    onClicked: {
                        if (!mainWindow.allowViewSwitch()) {
                            return
                        }
                        _currentPage        = modelData
                        panelContainer.title = modelData.title
                        _updatePanelSource()
                    }
                  }
                }
            }
        }
    }

    Rectangle {
        id:                     divider
        anchors.topMargin:      _verticalMargin
        anchors.bottomMargin:   _verticalMargin
        anchors.leftMargin:     _horizontalMargin
        anchors.left:           buttonScroll.right
        anchors.top:            parent.top
        anchors.bottom:         parent.bottom
        width:                  1
        color:                  "transparent"
    }

    Item {
        id:                     panelContainer
        anchors.topMargin:      _verticalMargin
        anchors.bottomMargin:   _verticalMargin
        anchors.leftMargin:     22 * MLTheme.u
        anchors.rightMargin:    _horizontalMargin
        anchors.left:           divider.right
        anchors.right:          parent.right
        anchors.top:            parent.top
        anchors.bottom:         parent.bottom

        property string title

        Connections {
            target: _currentItem

            function onPopout() {
                var existingItem = _currentItem
                var pageTitle = panelContainer.title
                var pageSource = _currentPage.url
                var requiresVehicle = _currentPage ? _currentPage.requiresVehicle : false
                // Clear references before handing item to the popup window.
                _currentItem = null
                // Tell mainWindow this item has moved to a popup so it is not destroyed
                // when AnalyzeView is torn down.
                mainWindow.analyzePageMovedToPopup()
                existingItem.visible = false
                // Hand the existing item to the popout window.
                mainWindow.createWindowedAnalyzePage(pageTitle, pageSource, requiresVehicle, existingItem)
                // Create a fresh in-panel instance.
                _loadPage(pageSource)
            }
        }
    }

    QGCLabel {
        anchors.centerIn:   panelContainer
        text:               qsTr("Requires a connected vehicle")
        visible:            _currentPage && _currentPage.requiresVehicle && !_activeVehicle
    }
}
