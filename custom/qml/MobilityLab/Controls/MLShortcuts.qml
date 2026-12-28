import QtQuick
import QtQuick.Window
import QtQuick.Controls

import QGroundControl

// Keyboard shortcuts. Defaults below; the operator can rebind any of them in 환경 설정 › 단축키
// (stored in MLState.shortcutsJson). Flight commands (arm, takeoff, HOLD, RTL, land, emergency
// stop) deliberately have NO shortcut: they keep the two-press / hold confirmation of the
// command bar, so a stray key press can never move an aircraft.
Item {
    id: root
    // window: the main window (for F11 full screen)
    property var window: null

    readonly property var actions: [
        { id: "mode.standard",  name: qsTr("STANDARD 모드"),              def: "F1" },
        { id: "mode.advanced",  name: qsTr("ADVANCED 모드"),              def: "F2" },
        { id: "mode.showcase",  name: qsTr("SHOWCASE 모드"),              def: "F3" },
        { id: "view.full",      name: qsTr("전체 화면"),                  def: "F11" },
        { id: "panel.left",     name: qsTr("왼쪽 패널 접기·펴기"),        def: "Ctrl+[" },
        { id: "panel.right",    name: qsTr("오른쪽 패널 접기·펴기"),      def: "Ctrl+]" },
        { id: "map.fit",        name: qsTr("전체 기체 맞춤"),             def: "Ctrl+Shift+F" },
        { id: "map.center",     name: qsTr("명령 대상 기체로 이동"),      def: "Ctrl+Shift+C" },
        { id: "vehicle.next",   name: qsTr("다음 기체 선택 (명령 대상)"), def: "Ctrl+Tab" },
        { id: "open.alerts",    name: qsTr("경고 센터"),                  def: "Ctrl+Shift+A" },
        { id: "open.preflight", name: qsTr("비행 전 통합 점검"),          def: "Ctrl+Shift+P" },
        { id: "open.console",   name: qsTr("ACACT 콘솔"),                 def: "Ctrl+Shift+G" },
        { id: "panel.acact",    name: qsTr("ACACT 상황 패널 보이기·숨기기"), def: "Ctrl+Shift+K" },
        { id: "open.timeline",  name: qsTr("ACACT 타임라인"),             def: "Ctrl+Shift+T" },
        { id: "open.3d",        name: qsTr("3D 상황도"),                  def: "Ctrl+Shift+3" },
        { id: "open.analysis",  name: qsTr("ACACT 분석"),                 def: "Ctrl+Shift+R" },
        { id: "open.records",   name: qsTr("비행 기록"),                  def: "Ctrl+Shift+L" },
        { id: "theme.toggle",   name: qsTr("주간 · 야간 테마"),           def: "Ctrl+Shift+D" },
        { id: "theme.contrast", name: qsTr("고대비 (직사광선)"),          def: "Ctrl+Shift+H" },
        { id: "theme.field",    name: qsTr("현장 모드 (큰 글씨 · 고대비)"), def: "Ctrl+Shift+B" },
        { id: "theme.fx3d",     name: qsTr("3D 효과 켜기·끄기"),          def: "Ctrl+Shift+J" },
        { id: "open.prefs",     name: qsTr("설정"),                       def: "Ctrl+," },
        { id: "open.search",    name: qsTr("통합 검색 (기능 · 설정 찾기)"), def: "Ctrl+K" },
        { id: "open.help",      name: qsTr("시작 안내 · 도움말"),         def: "Shift+F1" },
        { id: "open.missions",  name: qsTr("예시 미션"),                  def: "Ctrl+Shift+M" },
        { id: "voice.status1",  name: qsTr("1번 기체 상태 듣기"),         def: "F5" },
        { id: "voice.status2",  name: qsTr("2번 기체 상태 듣기"),         def: "F6" },
        { id: "voice.status3",  name: qsTr("3번 기체 상태 듣기"),         def: "F7" },
        { id: "voice.status4",  name: qsTr("4번 기체 상태 듣기"),         def: "F8" },
        { id: "voice.brief",    name: qsTr("배터리 현황 듣기"),           def: "F9" },
        { id: "voice.replay",   name: qsTr("마지막 경고 다시 듣기"),      def: "F10" },
        { id: "capture.shot",   name: qsTr("화면 캡처 (그림 저장)"),     def: "F12" },
        { id: "capture.rec",    name: qsTr("화면 녹화 시작 · 멈춤"),      def: "Ctrl+F12" },
        { id: "ui.smaller",     name: qsTr("화면 배율 줄이기"),           def: "Ctrl+-" },
        { id: "ui.larger",      name: qsTr("화면 배율 키우기"),           def: "Ctrl+=" },
        { id: "ui.reset",       name: qsTr("화면 배율 기본값"),           def: "Ctrl+0" },
        { id: "close.overlay",  name: qsTr("열린 창 닫기 · 시연 종료"),   def: "Esc" }
    ]

    function custom() { try { return MLState.shortcutsJson ? JSON.parse(MLState.shortcutsJson) : {} } catch (e) { return {} } }
    function seqFor(id) {
        var c = custom()
        if (c[id] !== undefined) return c[id]
        for (var i = 0; i < actions.length; i++) if (actions[i].id === id) return actions[i].def
        return ""
    }
    function bind(id, seq) { var c = custom(); c[id] = seq; MLState.shortcutsJson = JSON.stringify(c) }
    function resetAll() { MLState.shortcutsJson = "" }
    // the action whose sequence is already seq (for conflict warnings in the editor)
    function owner(seq, except) {
        for (var i = 0; i < actions.length; i++) if (actions[i].id !== except && seqFor(actions[i].id) === seq) return actions[i]
        return null
    }

    // v1.3.37 화면 배율 (Settings › 화면 › UI 배율) by keyboard, like a web browser — a laptop screen at 125–150 %
    // Windows scaling made the windows too large to work with
    readonly property var scaleSteps: [75, 80, 85, 90, 100, 110, 120, 135, 150]
    function stepScale(dir) {
        var f = QGroundControl.settingsManager.appSettings.uiScalePercent
        if (!f) return
        var cur = Number(f.rawValue), next = cur
        if (dir === 0) next = Number(f.defaultValue !== undefined ? f.defaultValue : 100)
        else if (dir < 0) { for (var i = scaleSteps.length - 1; i >= 0; i--) if (scaleSteps[i] < cur) { next = scaleSteps[i]; break } }
        else { for (var j = 0; j < scaleSteps.length; j++) if (scaleSteps[j] > cur) { next = scaleSteps[j]; break } }
        f.rawValue = next
        scaleTip.text = qsTr("화면 배율 %1%  (Ctrl − / Ctrl + / Ctrl 0)").arg(next)
        scaleTip.open(); scaleTipClose.interval = 1600; scaleTipClose.restart()
    }

    // v1.3.37 once: a small laptop screen still at the old default 100 % gets the size picked for it (80–90 %)
    Timer {
        interval: 1500; running: true
        onTriggered: {
            if (MLState.scaleFit137) return
            MLState.scaleFit137 = true
            var f = QGroundControl.settingsManager.appSettings.uiScalePercent
            if (!f) return
            var d = Number(f.defaultValue)
            if (Number(f.rawValue) === 100 && d < 100) {
                f.rawValue = d
                scaleTip.text = qsTr("작은 화면에 맞춰 화면 배율을 %1%로 줄였습니다 — Ctrl + 로 키우거나 설정 › 화면에서 바꿀 수 있습니다").arg(d)
                scaleTip.open(); scaleTipClose.interval = 7000; scaleTipClose.restart()
            }
        }
    }

    function run(id) {
        switch (id) {
        case "ui.smaller":     stepScale(-1); break
        case "ui.larger":      stepScale(1); break
        case "ui.reset":       stepScale(0); break
        case "capture.shot":   if (typeof mlCapture !== "undefined" && window) mlCapture.screenshot(window); break
        case "capture.rec":    if (typeof mlCapture !== "undefined" && window) { if (mlCapture.recording) mlCapture.stopRecording(); else mlCapture.startRecording(window) } break
        case "open.missions":  MLState.missionTplOpen = !MLState.missionTplOpen; break
        case "voice.status1":  MLState.statusRequested(1); break
        case "voice.status2":  MLState.statusRequested(2); break
        case "voice.status3":  MLState.statusRequested(3); break
        case "voice.status4":  MLState.statusRequested(4); break
        case "voice.brief":    MLState.briefRequested(); break
        case "voice.replay":   if (typeof mlVoice !== "undefined") mlVoice.replayLast(); break
        case "mode.standard":  MLState.setUiMode("standard"); break
        case "mode.advanced":  MLState.setUiMode("advanced"); break
        case "mode.showcase":  MLState.setUiMode("showcase"); break
        case "view.full":      if (window) window.visibility = (window.visibility === Window.FullScreen ? Window.Maximized : Window.FullScreen); break
        case "panel.left":     MLState.leftOpen = !MLState.leftOpen; break
        case "panel.right":    MLState.rightOpen = !MLState.rightOpen; break
        case "map.fit":        MLState.fitAllRequested(); break
        case "map.center": {
            var v = QGroundControl.multiVehicleManager.activeVehicle
            if (v) MLState.centerRequested(v.coordinate)
            break
        }
        case "vehicle.next": {
            var vs = QGroundControl.multiVehicleManager.vehicles, a = QGroundControl.multiVehicleManager.activeVehicle
            if (vs.count < 2) break
            var k = 0
            for (var i = 0; i < vs.count; i++) if (vs.get(i) === a) k = i
            QGroundControl.multiVehicleManager.activeVehicle = vs.get((k + 1) % vs.count)
            break
        }
        case "open.alerts":    MLState.alertPanelOpen = !MLState.alertPanelOpen; break
        case "open.preflight": MLState.preflightOpen = !MLState.preflightOpen; break
        case "open.console":   MLState.guardConsoleOpen = !MLState.guardConsoleOpen; break
        case "open.timeline":  MLState.acactTimelineOpen = !MLState.acactTimelineOpen; break
        case "open.3d":        MLState.acact3dOpen = !MLState.acact3dOpen; break
        case "open.analysis":  MLState.analysisOpen = !MLState.analysisOpen; break
        case "open.records":   MLState.recordsOpen = false; MLState.navRequested("analyze", ""); break   // v1.3.31: 기록·분석 tab
        case "theme.toggle":   MLTheme.setDay(!MLTheme.day); break
        case "theme.contrast": MLTheme.setContrast(!MLTheme.contrast); break
        case "theme.field":    MLTheme.setField(!MLTheme.field); break
        case "panel.acact":    MLState.acactPinned = !MLState.acactPinned; break
        case "theme.fx3d":     MLTheme.effects3d = !MLTheme.effects3d; break
        case "open.prefs":     MLState.prefsOpen = false; MLState.openSettings(""); break
        case "open.search":    MLState.paletteOpen = !MLState.paletteOpen; break
        case "open.help":      MLState.onboardingOpen = !MLState.onboardingOpen; break
        case "close.overlay":
            if (MLState.paletteOpen) MLState.paletteOpen = false
            else if (MLState.planEditing && !MLState.prefsOpen) MLState.planEscape()
            else if (MLState.prefsOpen) MLState.prefsOpen = false
            else if (MLState.recordsOpen) MLState.recordsOpen = false
            else if (MLState.onboardingOpen) MLState.onboardingOpen = false
            else if (MLState.preflightOpen) MLState.preflightOpen = false
            else if (MLState.analysisOpen) MLState.analysisOpen = false
            else if (MLState.demoOpen) MLState.demoOpen = false
            else if (MLState.isShowcase) MLState.leaveShowcase()
            break
        }
    }

    Repeater {
        model: root.actions
        Item {
            Shortcut {
                sequence: { MLState.shortcutsJson; return root.seqFor(modelData.id) }
                context: Qt.ApplicationShortcut
                enabled: sequence !== ""
                onActivated: root.run(modelData.id)
            }
        }
    }

    Popup {
        id: scaleTip
        property string text: ""
        parent: root.window && root.window.contentItem ? root.window.contentItem : root
        x: (parent.width - width) / 2; y: parent.height * 0.18
        padding: 12 * MLTheme.u
        closePolicy: Popup.NoAutoClose
        background: Rectangle { color: MLTheme.panelSolid; radius: MLTheme.panelRadius; border.color: MLTheme.lineStrong }
        contentItem: MLText { text: scaleTip.text; font.pixelSize: MLTheme.fsBody; font.weight: Font.DemiBold }
        Timer { id: scaleTipClose; interval: 1600; onTriggered: scaleTip.close() }
    }
}
