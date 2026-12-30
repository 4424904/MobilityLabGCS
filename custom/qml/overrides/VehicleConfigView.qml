import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

import QGroundControl
import QGroundControl.Controls

import MobilityLab.Controls

// MobilityLab GCS v1.3.30: QGC v5.1.5's VehicleConfigView in the console's look. Same component tree,
// search, prerequisite checks, armed rules, parameter / firmware pages and visibility rules; adds the
// list of connected vehicles at the top (choosing one makes it the active vehicle — the same vehicle
// the fly view commands) and groups 파라미터 · 펌웨어 under 전문 설정. The summary page is
// MobilityLab's readiness board (VehicleSummary.qml).
Rectangle {
    id:             vehicleConfigView
    objectName:     "vehicleConfig_root"
    color:          MLTheme.bg
    z:      QGroundControl.zOrderTopMost

    // This need to block click event leakage to underlying map.
    DeadMouseArea {
        anchors.fill: parent
    }

    QGCPalette { id: qgcPal; colorGroupEnabled: true }

    readonly property real      _defaultTextHeight: ScreenTools.defaultFontPixelHeight
    readonly property real      _defaultTextWidth:  ScreenTools.defaultFontPixelWidth
    readonly property real      _horizontalMargin:  _defaultTextWidth / 2
    readonly property real      _verticalMargin:    _defaultTextHeight / 2
    readonly property real      _buttonWidth:       _defaultTextWidth * 18
    readonly property string    _armedVehicleText:  qsTr("This operation cannot be performed while the vehicle is armed.")

    property var    _activeVehicle:                 QGroundControl.multiVehicleManager.activeVehicle
    property bool   _vehicleArmed:                  _activeVehicle ? _activeVehicle.armed : false
    property string _messagePanelText:              qsTr("missing message panel text")
    property bool   _fullParameterVehicleAvailable: _activeVehicle && QGroundControl.multiVehicleManager.parameterReadyVehicleAvailable && !_activeVehicle.parameterManager.missingParameters
    property var    _corePlugin:                    QGroundControl.corePlugin

    // Tree view state
    property int    _selectedComponentIndex: -1     // -1 = summary or special button
    property int    _selectedSectionIndex:   -1
    property string _selectedSpecial:        ""     // "summary", "parameters", "firmware", "opticalflow"
    property bool   _showingPrereqMessage:   false  // Panel area shows prerequisite message instead of selected component
    property var    _expandedComponents:     ({})
    property int    _expandedRevision:       0
    property string _searchQuery:            ""

    function _setExpanded(compIndex, value) {
        _expandedComponents[compIndex] = value
        _expandedRevision++
    }

    function _isExpanded(compIndex) {
        void _expandedRevision
        return !!_expandedComponents[compIndex]
    }

    /// Translated display name for a section ID. JSON-driven components translate via the JSON
    /// filename context; hand-coded components provide sectionDisplayName().
    function _sectionDisplayName(component, sectionId) {
        let context = _translationContext(component)
        if (context) {
            return qsTranslate(context, sectionId)
        }
        if (component && typeof component.sectionDisplayName === "function") {
            return component.sectionDisplayName(sectionId)
        }
        return sectionId
    }

    /// Get the section ID for a sidebar entry.
    function _sectionId(compIndex, sectionIndex) {
        if (sectionIndex < 0 || !_fullParameterVehicleAvailable) return ""
        var components = _activeVehicle.autopilotPlugin.vehicleComponents
        if (compIndex < 0 || compIndex >= components.length) return ""
        var secs = components[compIndex].sectionIds
        if (sectionIndex < secs.length) return secs[sectionIndex]
        return ""
    }

    /// Extract the translation context (JSON filename) from a component.
    function _translationContext(component) {
        if (!component || !component.vehicleConfigJson) return ""
        var path = component.vehicleConfigJson.toString()
        var slash = path.lastIndexOf("/")
        return slash >= 0 ? path.substring(slash + 1) : path
    }

    function _componentMatchesSearch(component) {
        if (_searchQuery.trim() === "") return true
        var query = _searchQuery.toLowerCase().trim()
        if (component.name.toLowerCase().indexOf(query) !== -1) return true
        var context = _translationContext(component)
        var secs = component.sectionIds
        if (secs) {
            for (var i = 0; i < secs.length; i++) {
                if (secs[i].toLowerCase().indexOf(query) !== -1) return true
                let displayName = _sectionDisplayName(component, secs[i])
                if (displayName !== secs[i] && displayName.toLowerCase().indexOf(query) !== -1) {
                    return true
                }
            }
        }
        var keywords = component.sectionKeywords
        if (keywords) {
            for (var key in keywords) {
                var terms = keywords[key]
                for (var j = 0; j < terms.length; j++) {
                    if (terms[j].toLowerCase().indexOf(query) !== -1) return true
                    if (context && qsTranslate(context, terms[j]).toLowerCase().indexOf(query) !== -1) return true
                }
            }
        }
        return false
    }

    function _sectionMatchesSearch(component, sectionId) {
        if (_searchQuery.trim() === "") return true
        var query = _searchQuery.toLowerCase().trim()
        if (sectionId.toLowerCase().indexOf(query) !== -1) return true
        var context = _translationContext(component)
        let displayName = _sectionDisplayName(component, sectionId)
        if (displayName !== sectionId && displayName.toLowerCase().indexOf(query) !== -1) {
            return true
        }
        var keywords = component.sectionKeywords
        if (keywords && keywords[sectionId]) {
            var terms = keywords[sectionId]
            for (var i = 0; i < terms.length; i++) {
                if (terms[i].toLowerCase().indexOf(query) !== -1) return true
                if (context && qsTranslate(context, terms[i]).toLowerCase().indexOf(query) !== -1) return true
            }
        }
        return false
    }

    function _componentVisible(component) {
        if (!component || component.setupSource.toString() === "") {
            return false
        }
        return _searchQuery.trim() === "" || _componentMatchesSearch(component)
    }

    function _anyComponentVisible() {
        if (!_fullParameterVehicleAvailable) {
            return false
        }
        return _activeVehicle.autopilotPlugin.vehicleComponents.some(_componentVisible)
    }

    function showSummaryPanel() {
        if (mainWindow.allowViewSwitch()) {
            _showSummaryPanel()
        }
    }

    function _showSummaryPanel() {
        _selectedSpecial = "summary"
        _selectedComponentIndex = -1
        _selectedSectionIndex = -1
        if (_fullParameterVehicleAvailable) {
            if (_activeVehicle.autopilotPlugin.vehicleComponents.length === 0) {
                panelLoader.setSourceComponent(noComponentsVehicleSummaryComponent)
            } else {
                panelLoader.setSource("qrc:/qml/QGroundControl/VehicleSetup/VehicleSummary.qml")
            }
        } else if (QGroundControl.multiVehicleManager.parameterReadyVehicleAvailable) {
            panelLoader.setSourceComponent(missingParametersVehicleSummaryComponent)
        } else {
            panelLoader.setSourceComponent(disconnectedVehicleAndParamsSummaryComponent)
        }
    }

    function showPanel(specialName, qmlSource) {
        if (mainWindow.allowViewSwitch()) {
            _selectedSpecial = specialName
            _selectedComponentIndex = -1
            _selectedSectionIndex = -1
            panelLoader.setSource(qmlSource)
        }
    }

    function _navigateToComponent(compIndex, sectionIndex) {
        if (!mainWindow.allowViewSwitch()) return
        if (!_fullParameterVehicleAvailable) return

        var components = _activeVehicle.autopilotPlugin.vehicleComponents
        if (compIndex < 0 || compIndex >= components.length) return
        var vehicleComponent = components[compIndex]

        _selectedSpecial = ""

        // If component opts in and root was clicked, auto-select first section
        if (sectionIndex < 0 && vehicleComponent.showFirstSectionOnRootClick && vehicleComponent.sectionIds.length > 0) {
            sectionIndex = 0
        }
        _selectedSectionIndex = sectionIndex

        // MobilityLab v1.3.30: a page that cannot be used while armed (or flying) is not opened at all —
        // some setup pages talk to the FC as soon as they open (e.g. the radio page starts an RC
        // calibration session), which must not reach an armed vehicle.
        if ((_vehicleArmed && !vehicleComponent.allowSetupWhileArmed) || (_activeVehicle.flying && !vehicleComponent.allowSetupWhileFlying)) {
            _selectedComponentIndex = compIndex
            _showingPrereqMessage = true
            _messagePanelText = qsTr("시동이 걸려 있어 '%1' 설정을 열지 않았습니다. 착륙 후 시동을 끄면 열 수 있습니다.").arg(vehicleComponent.name)
            panelLoader.setSourceComponent(messagePanelComponent)
            return
        }

        var autopilotPlugin = _activeVehicle.autopilotPlugin
        var prereq = autopilotPlugin.prerequisiteSetup(vehicleComponent)
        if (prereq !== "") {
            // Selection state still updates so the tree expands and highlights
            // normally; only the panel area shows the prerequisite message
            _selectedComponentIndex = compIndex
            _showingPrereqMessage = true
            _messagePanelText = qsTr("%1 setup must be completed prior to %2 setup.").arg(prereq).arg(vehicleComponent.name)
            panelLoader.setSourceComponent(messagePanelComponent)
            return
        }

        if (_selectedComponentIndex !== compIndex || _showingPrereqMessage) {
            _selectedComponentIndex = compIndex
            _showingPrereqMessage = false
            panelLoader.setSource(vehicleComponent.setupSource, vehicleComponent)
        }

        // Apply section filter
        if (panelLoader.item && typeof panelLoader.item.sectionIdFilter !== "undefined") {
            panelLoader.item.sectionIdFilter = _sectionId(compIndex, sectionIndex)
        }
    }

    function showParametersPanel() {
        showPanel("parameters", "qrc:/qml/QGroundControl/VehicleSetup/SetupParameterEditor.qml")
    }

    function showVehicleComponentPanel(vehicleComponent) {
        if (!mainWindow.allowViewSwitch()) return
        if (!_fullParameterVehicleAvailable) return

        var components = _activeVehicle.autopilotPlugin.vehicleComponents
        for (var i = 0; i < components.length; i++) {
            if (components[i] === vehicleComponent) {
                _navigateToComponent(i, -1)
                return
            }
        }
    }

    Component.onCompleted: _showSummaryPanel()

    on_VehicleArmedChanged: {
        if (_vehicleArmed && _selectedComponentIndex >= 0 && !_showingPrereqMessage && _activeVehicle) {
            var c = _activeVehicle.autopilotPlugin.vehicleComponents[_selectedComponentIndex]
            if (c && !c.allowSetupWhileArmed) _navigateToComponent(_selectedComponentIndex, _selectedSectionIndex)
        }
    }

    // v1.3.42 a page that switches its own sections (sensor calibration tabs): the side list follows
    Connections {
        target: MLState
        function onSetupSectionPicked(sectionId) {
            if (!_activeVehicle || _selectedComponentIndex < 0) return
            var c = _activeVehicle.autopilotPlugin.vehicleComponents[_selectedComponentIndex]
            var i = c ? c.sectionIds.indexOf(sectionId) : -1
            if (i < 0) return
            _selectedSectionIndex = i
            // keep the page's filter equal, so picking another section in the list later still reaches the page
            if (panelLoader.item && typeof panelLoader.item.sectionIdFilter !== "undefined") panelLoader.item.sectionIdFilter = sectionId
        }
    }

    Connections {
        target: QGroundControl.corePlugin
        function onShowAdvancedUIChanged(showAdvancedUI) {
            if (!showAdvancedUI) {
                _showSummaryPanel()
            }
        }
    }

    Connections {
        target: QGroundControl.multiVehicleManager
        function onParameterReadyVehicleAvailableChanged(parametersReady) {
            if (parametersReady || _selectedSpecial === "summary" || _selectedSpecial !== "firmware") {
                _showSummaryPanel()
            }
        }
    }

    Connections {
        target: panelLoader
        function onLoaded() {
            if (panelLoader.item && typeof panelLoader.item.sectionIdFilter !== "undefined") {
                panelLoader.item.sectionIdFilter = _sectionId(_selectedComponentIndex, _selectedSectionIndex)
            }
        }
    }

    Component {
        id: noComponentsVehicleSummaryComponent
        Rectangle {
            color: qgcPal.windowShade
            QGCLabel {
                anchors.margins:        _defaultTextWidth * 2
                anchors.fill:           parent
                verticalAlignment:      Text.AlignVCenter
                horizontalAlignment:    Text.AlignHCenter
                wrapMode:               Text.WordWrap
                font.pointSize:         ScreenTools.mediumFontPointSize
                text:                   qsTr("%1 does not currently support configuration of your vehicle. ").arg(QGroundControl.appName) +
                                        "If your vehicle is already configured you can still Fly."
            }
        }
    }

    Component {
        id: disconnectedVehicleAndParamsSummaryComponent
        Rectangle {
            id: disconnectedRect
            color: qgcPal.windowShade
            Column {
                anchors.centerIn:   parent
                spacing:            ScreenTools.defaultFontPixelHeight
                QGCLabel {
                    anchors.horizontalCenter: parent.horizontalCenter
                    width:              disconnectedRect.width - _defaultTextWidth * 4
                    horizontalAlignment: Text.AlignHCenter
                    wrapMode:           Text.WordWrap
                    font.pointSize:     ScreenTools.largeFontPointSize
                    text:               !_activeVehicle
                                            ? qsTr("Vehicle configuration pages will display after you connect your vehicle and parameters have been downloaded.")
                                            : (_activeVehicle.parameterManager.parameterDownloadSkipped
                                                ? qsTr("Parameter download was skipped because the vehicle is flying. Configuration pages will be available after parameters are downloaded.")
                                                : qsTr("Waiting for vehicle parameters to download…"))
                }
                QGCButton {
                    anchors.horizontalCenter: parent.horizontalCenter
                    text:       qsTr("Download Parameters")
                    visible:    _activeVehicle && _activeVehicle.parameterManager.parameterDownloadSkipped
                    enabled:    _activeVehicle && _activeVehicle.parameterManager.parameterDownloadSkipped && _activeVehicle.parameterManager.loadProgress === 0
                    onClicked:  _activeVehicle.parameterManager.refreshAllParameters()
                }
            }
        }
    }

    Component {
        id: missingParametersVehicleSummaryComponent

        Rectangle {
            color: qgcPal.windowShade

            QGCLabel {
                anchors.margins:        _defaultTextWidth * 2
                anchors.fill:           parent
                verticalAlignment:      Text.AlignVCenter
                horizontalAlignment:    Text.AlignHCenter
                wrapMode:               Text.WordWrap
                font.pointSize:         ScreenTools.mediumFontPointSize
                text:                   qsTr("Vehicle did not return the full parameter list. ") +
                                        qsTr("As a result, the configuration pages are not available.")
            }
        }
    }

    Component {
        id: messagePanelComponent

        Item {
            objectName: "vehicleConfig_messagePanel"

            QGCLabel {
                anchors.margins:        _defaultTextWidth * 2
                anchors.fill:           parent
                verticalAlignment:      Text.AlignVCenter
                horizontalAlignment:    Text.AlignHCenter
                wrapMode:               Text.WordWrap
                font.pointSize:         ScreenTools.mediumFontPointSize
                text:                   _messagePanelText
            }
        }
    }

    Rectangle {
        id:             leftCard
        x:              12 * MLTheme.u
        y:              12 * MLTheme.u
        width:          leftPanel.width + 24 * MLTheme.u
        height:         parent.height - 24 * MLTheme.u
        radius:         MLTheme.panelRadius
        color:          MLTheme.panelSolid
        border.color:   MLTheme.line
        MLPanelChrome { radius: parent.radius }
    }

    ColumnLayout {
        id:                 leftPanel
        width:              Math.max(buttonColumn.implicitWidth + _horizontalMargin, 280 * MLTheme.u)
        anchors.topMargin:  28 * MLTheme.u
        anchors.top:        parent.top
        anchors.bottom:     parent.bottom
        anchors.bottomMargin: 24 * MLTheme.u
        anchors.leftMargin: 24 * MLTheme.u
        anchors.left:       parent.left
        spacing:            _verticalMargin / 2

        MLText { text: qsTr("기체 설정"); font.pixelSize: MLTheme.fsTitle; font.weight: Font.DemiBold; color: MLTheme.bright }
        // connected vehicles: the one chosen here is the active vehicle (also the fly view's command target)
        MLText {
            visible: QGroundControl.multiVehicleManager.vehicles.count > 0
            text: qsTr("연결된 기체"); font.pixelSize: MLTheme.fsLabel; color: MLTheme.dim
            Layout.topMargin: 6 * MLTheme.u
        }
        Repeater {
            model: QGroundControl.multiVehicleManager.vehicles
            Rectangle {
                required property var object
                readonly property bool cur: object === _activeVehicle
                objectName: "vehicleConfig_vehicle_" + (object ? object.id : 0)
                Layout.fillWidth: true
                implicitHeight: 52 * MLTheme.u
                radius: 9 * MLTheme.u
                color: cur ? MLTheme.alpha(MLTheme.accent, 0.12) : (vMa.containsMouse ? MLTheme.hover : "transparent")
                border.color: cur ? MLTheme.alpha(MLTheme.accent, 0.45) : "transparent"
                Rectangle { x: 12 * MLTheme.u; anchors.verticalCenter: parent.verticalCenter; width: 9 * MLTheme.u; height: width; radius: width / 2; color: MLTheme.vehicleColor(object ? object.id : 0) }
                Column {
                    x: 30 * MLTheme.u; anchors.verticalCenter: parent.verticalCenter; width: parent.width - 40 * MLTheme.u
                    MLText { width: parent.width; text: (parent.parent.cur ? "▶ " : "") + MLTheme.uavName(object ? object.id : 0); font.pixelSize: MLTheme.fsBody; font.weight: Font.DemiBold; color: MLTheme.text }
                    MLText {
                        width: parent.width
                        text: !object ? "" : ((object.px4Firmware ? "PX4" : (object.apmFirmware ? "ArduPilot" : "")) + (object.vehicleLinkManager.communicationLost ? "  ·  " + qsTr("통신 두절") : (object.armed ? "  ·  " + qsTr("시동") : "")))
                        font.pixelSize: MLTheme.fsLabel
                        color: object && object.vehicleLinkManager.communicationLost ? MLTheme.warning : MLTheme.dim
                    }
                }
                MouseArea {
                    id: vMa
                    anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onClicked: if (!parent.cur && mainWindow.allowViewSwitch()) QGroundControl.multiVehicleManager.activeVehicle = object
                }
                ToolTip.visible: vMa.containsMouse && !cur
                ToolTip.delay: 400
                ToolTip.text: qsTr("이 기체의 설정을 봅니다 — 비행 화면의 명령 대상도 이 기체로 바뀝니다")
            }
        }
        MLText {
            visible: QGroundControl.multiVehicleManager.vehicles.count === 0
            Layout.fillWidth: true; wrapMode: Text.WordWrap
            text: qsTr("연결된 기체가 없습니다"); font.pixelSize: MLTheme.fsSmall; color: MLTheme.dim
        }
        // vehicles this PC has a profile for (설정 › 연결 › 기체 표시 이름) that are not connected now
        readonly property var _offline: {
            var ids = [], vs = QGroundControl.multiVehicleManager.vehicles, on = ({})
            for (var i = 0; i < vs.count; i++) on[String(vs.get(i).id)] = true
            for (var k in MLProfiles.map) if (!on[k] && MLProfiles.map[k] && MLProfiles.map[k].name) ids.push(Number(k))
            return ids.sort(function(a, b) { return a - b })
        }
        MLText {
            visible: leftPanel._offline.length > 0
            text: qsTr("연결 안 됨"); font.pixelSize: MLTheme.fsLabel; color: MLTheme.dim
            Layout.topMargin: 4 * MLTheme.u
        }
        Repeater {
            model: leftPanel._offline
            Item {
                Layout.fillWidth: true
                implicitHeight: 36 * MLTheme.u
                Rectangle { x: 12 * MLTheme.u; anchors.verticalCenter: parent.verticalCenter; width: 9 * MLTheme.u; height: width; radius: width / 2; color: "transparent"; border.color: MLTheme.faint }
                MLText { x: 30 * MLTheme.u; anchors.verticalCenter: parent.verticalCenter; width: parent.width - 40 * MLTheme.u; text: MLTheme.uavName(modelData) + "  ·  " + qsTr("미연결"); font.pixelSize: MLTheme.fsSmall; color: MLTheme.faint }
            }
        }
        Rectangle { Layout.fillWidth: true; Layout.topMargin: 4 * MLTheme.u; Layout.bottomMargin: 4 * MLTheme.u; implicitHeight: 1; color: MLTheme.line }

        QGCTextField {
            id:                 searchField
            objectName:         "vehicleConfig_searchField"
            Layout.fillWidth:   true
            placeholderText:    qsTr("기체 설정에서 찾기")
            visible:            _fullParameterVehicleAvailable

            onTextChanged: {
                vehicleConfigView._searchQuery = text
            }
        }

        QGCFlickable {
            objectName:         "vehicleConfig_sidebarFlickable"
            Layout.fillWidth:   true
            Layout.fillHeight:  true
            contentHeight:      buttonColumn.height + _verticalMargin
            flickableDirection:  Flickable.VerticalFlick
            clip:               true

            ColumnLayout {
                id:         buttonColumn
                width:      parent.width
                spacing:    0

                // Summary button
                ConfigButton {
                    id:                 summaryButton
                    objectName:         "vehicleConfig_summary"
                    icon.source:        "/qmlimages/VehicleSummaryIcon.png"
                    checked:            vehicleConfigView._selectedSpecial === "summary"
                    text:               qsTr("Summary")
                    Layout.fillWidth:   true
                    visible:            vehicleConfigView._searchQuery.trim() === ""

                    onClicked: showSummaryPanel()
                }

                // When the component group is empty only this divider shows, not the second one
                SidebarDivider {
                    objectName: "vehicleConfig_summaryDivider"
                    visible:    summaryButton.visible &&
                                (vehicleConfigView._anyComponentVisible() || opticalFlowButton.visible ||
                                 parametersButton.visible || firmwareButton.visible)
                }

                // Vehicle component tree
                Repeater {
                    id:     componentRepeater
                    model:  _fullParameterVehicleAvailable ? _activeVehicle.autopilotPlugin.vehicleComponents : 0

                    ColumnLayout {
                        id:             compColumn
                        spacing:        0
                        Layout.fillWidth: true

                        required property int index
                        required property var modelData

                        property var    comp:           modelData
                        property string compName:       comp ? comp.name : ""
                        property var    compSectionIds: comp ? comp.sectionIds : []
                        property bool   isSelected:     vehicleConfigView._selectedComponentIndex === index && vehicleConfigView._selectedSpecial === ""
                        property bool   hasSections:    compSectionIds.length > 1
                        property bool   isSearching:    vehicleConfigView._searchQuery.trim() !== ""
                        property bool   matchesSearch:  comp ? vehicleConfigView._componentMatchesSearch(comp) : false
                        property bool   isExpanded:     hasSections && (isSearching ? matchesSearch : vehicleConfigView._isExpanded(index))

                        visible: vehicleConfigView._componentVisible(comp)

                        ConfigButton {
                            Layout.fillWidth:   true
                            objectName:         "vehicleConfig_comp_" + compColumn.compName.replace(/ /g, "")
                            icon.source:        compColumn.comp ? compColumn.comp.iconResource : ""
                            setupComplete:      compColumn.comp ? compColumn.comp.setupComplete : true
                            text:               compColumn.compName
                            expandable:         compColumn.hasSections
                            expanded:           compColumn.isExpanded
                            checked:            compColumn.isSelected && vehicleConfigView._selectedSectionIndex === -1

                            onClicked: {
                                vehicleConfigView._navigateToComponent(compColumn.index, -1)
                                if (compColumn.hasSections) {
                                    if (compColumn.isSelected && compColumn.isExpanded) {
                                        vehicleConfigView._setExpanded(compColumn.index, false)
                                    } else if (!compColumn.isExpanded) {
                                        vehicleConfigView._setExpanded(compColumn.index, true)
                                    }
                                }
                            }

                            onToggleExpand: {
                                if (!mainWindow.allowViewSwitch()) return
                                var expanding = !compColumn.isExpanded
                                vehicleConfigView._setExpanded(compColumn.index, expanding)
                                if (!expanding && compColumn.isSelected) {
                                    vehicleConfigView._navigateToComponent(compColumn.index, -1)
                                }
                            }
                        }

                        // Section sub-items
                        Repeater {
                            model: compColumn.isExpanded ? compColumn.compSectionIds : []

                            Button {
                                id:             sectionBtn
                                objectName:     "vehicleConfig_section_" + modelData.replace(/ /g, "")
                                Layout.fillWidth: true
                                padding:        ScreenTools.defaultFontPixelWidth * 0.75
                                leftPadding:    ScreenTools.defaultFontPixelWidth * 3
                                hoverEnabled:   !ScreenTools.isMobile

                                property int sectionIndex: index
                                property bool sectionChecked: compColumn.isSelected && vehicleConfigView._selectedSectionIndex === sectionIndex
                                property bool sectionSetupComplete: {
                                    if (!compColumn.comp) {
                                        return true
                                    }
                                    // Referencing comp.setupComplete re-evaluates this binding whenever a
                                    // setup trigger parameter changes, since sectionSetupComplete() is a
                                    // plain function call which QML cannot otherwise track
                                    void compColumn.comp.setupComplete
                                    return typeof compColumn.comp.sectionSetupComplete === "function"
                                               ? compColumn.comp.sectionSetupComplete(modelData)
                                               : true
                                }
                                property bool sectionMatchesSearch: {
                                    if (!compColumn.isSearching) return true
                                    return vehicleConfigView._sectionMatchesSearch(compColumn.comp, modelData)
                                }
                                property bool sectionContentVisible: {
                                    if (!compColumn.isSelected) return true
                                    if (!panelLoader.item) return true
                                    if (typeof panelLoader.item.sectionVisible !== "function") return true
                                    return panelLoader.item.sectionVisible(modelData)
                                }
                                property color textColor: sectionChecked || pressed ? qgcPal.buttonHighlightText : qgcPal.buttonText
                                visible: sectionMatchesSearch && sectionContentVisible

                                background: Rectangle {
                                    color:   qgcPal.buttonHighlight
                                    opacity: sectionBtn.sectionChecked || sectionBtn.pressed ? 1 : sectionBtn.enabled && sectionBtn.hovered ? 0.2 : 0
                                    radius:  ScreenTools.defaultFontPixelWidth / 2
                                }

                                contentItem: RowLayout {
                                    spacing: ScreenTools.defaultFontPixelWidth * 0.5

                                    Rectangle {
                                        width:   ScreenTools.defaultFontPixelWidth
                                        height:  width
                                        radius:  width / 2
                                        color:   sectionBtn.sectionSetupComplete ? qgcPal.colorGreen : qgcPal.colorOrange
                                        visible: !sectionBtn.sectionSetupComplete
                                    }

                                    QGCLabel {
                                        text:  vehicleConfigView._sectionDisplayName(compColumn.comp, modelData)
                                        color: sectionBtn.textColor
                                        font.pointSize: ScreenTools.defaultFontPointSize * 0.9
                                        horizontalAlignment: Text.AlignLeft
                                        Layout.fillWidth: true
                                    }
                                }

                                onClicked: {
                                    vehicleConfigView._navigateToComponent(compColumn.index, sectionIndex)
                                }
                            }
                        }
                    }
                }

                // Optical Flow (special)
                ConfigButton {
                    id:                 opticalFlowButton
                    visible:            _activeVehicle ? _activeVehicle.flowImageIndex > 0 : false
                    text:               qsTr("Optical Flow")
                    Layout.fillWidth:   true
                    checked:            vehicleConfigView._selectedSpecial === "opticalflow"
                    onClicked:          showPanel("opticalflow", "qrc:/qml/QGroundControl/VehicleSetup/OpticalFlowSensor.qml")
                }

                SidebarDivider {
                    objectName: "vehicleConfig_componentsDivider"
                    visible:    (vehicleConfigView._anyComponentVisible() || opticalFlowButton.visible) &&
                                (parametersButton.visible || firmwareButton.visible)
                }

                MLText {
                    visible:            parametersButton.visible || firmwareButton.visible
                    text:               qsTr("전문 설정")
                    font.pixelSize:     MLTheme.fsLabel
                    color:              MLTheme.dim
                    Layout.topMargin:   4 * MLTheme.u
                    Layout.bottomMargin: 2 * MLTheme.u
                }

                ConfigButton {
                    id:                 parametersButton
                    objectName:         "vehicleConfig_parametersButton"
                    visible:            QGroundControl.multiVehicleManager.parameterReadyVehicleAvailable &&
                                        !_activeVehicle.usingHighLatencyLink &&
                                        _corePlugin.showAdvancedUI &&
                                        vehicleConfigView._searchQuery.trim() === ""
                    text:               qsTr("Parameters")
                    Layout.fillWidth:   true
                    icon.source:        "/qmlimages/subMenuButtonImage.png"
                    checked:            vehicleConfigView._selectedSpecial === "parameters"
                    onClicked:          showPanel("parameters", "qrc:/qml/QGroundControl/VehicleSetup/SetupParameterEditor.qml")
                }

                ConfigButton {
                    id:                 firmwareButton
                    objectName:         "vehicleConfig_firmwareButton"
                    icon.source:        "/qmlimages/FirmwareUpgradeIcon.png"
                    visible:            !ScreenTools.isMobile && _corePlugin.options.showFirmwareUpgrade &&
                                        vehicleConfigView._searchQuery.trim() === ""
                    text:               qsTr("Firmware")
                    Layout.fillWidth:   true
                    checked:            vehicleConfigView._selectedSpecial === "firmware"

                    onClicked: showPanel("firmware", "qrc:/qml/QGroundControl/VehicleSetup/FirmwareUpgrade.qml")
                }
            }
        }
    }

    Rectangle {
        id:                     divider
        anchors.topMargin:      _verticalMargin
        anchors.bottomMargin:   _verticalMargin
        anchors.leftMargin:     24 * MLTheme.u
        anchors.left:           leftPanel.right
        anchors.top:            parent.top
        anchors.bottom:         parent.bottom
        width:                  1
        color:                  "transparent"
    }

    // MobilityLab v1.3.46: our own panel above two PX4 pages that QGC builds from JSON —
    // safety: what the vehicle will do, in sentences; power: ESC calibration in steps with voice
    readonly property string _mlPanelUrl: panelLoader.source.toString()
    readonly property bool _mlPx4: !!QGroundControl.multiVehicleManager.activeVehicle && QGroundControl.multiVehicleManager.activeVehicle.px4Firmware
    Loader {
        id:                     mlPageHead
        anchors.left:           divider.right
        anchors.right:          parent.right
        anchors.top:            parent.top
        anchors.leftMargin:     _horizontalMargin
        anchors.rightMargin:    _horizontalMargin
        anchors.topMargin:      active ? _verticalMargin : 0
        active:                 _mlPx4 && (_mlPanelUrl.endsWith("PX4/SafetyComponent.qml") || _mlPanelUrl.endsWith("PX4/PowerComponent.qml"))
        height:                 active && item ? item.implicitHeight : 0
        sourceComponent:        _mlPanelUrl.endsWith("PX4/SafetyComponent.qml") ? mlSafetyHead : mlPowerHead
    }
    Component { id: mlSafetyHead; MLSafetySummary { } }
    Component { id: mlPowerHead; MLEscCal { } }

    Loader {
        id:                     panelLoader
        objectName:             "vehicleConfig_panelLoader"
        anchors.topMargin:      _verticalMargin
        anchors.bottomMargin:   _verticalMargin
        anchors.leftMargin:     _horizontalMargin
        anchors.rightMargin:    _horizontalMargin
        anchors.left:           divider.right
        anchors.right:          parent.right
        anchors.top:            mlPageHead.bottom
        anchors.bottom:         parent.bottom

        function setSource(source, vehicleComponent) {
            panelLoader.source = ""
            panelLoader.vehicleComponent = vehicleComponent
            panelLoader.source = source
        }

        function setSourceComponent(sourceComponent, vehicleComponent) {
            panelLoader.sourceComponent = undefined
            panelLoader.vehicleComponent = vehicleComponent
            panelLoader.sourceComponent = sourceComponent
        }

        property var vehicleComponent
    }
}
