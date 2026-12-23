import QtQuick

// v1.3.31 기록·분석 tab, first page: the flight records (MLRecordsView) inside the analyze view.
// Same view as the one the fly view opened before (list · summary · replay · charts · events ·
// FC log · 비행로그기록부 · PDF/CSV); here it has no close button — the tabs leave it.
Item {
    id: page
    anchors.fill: parent
    signal popout()                     // AnalyzeView connects to this; the records page is not detached
    MLRecordsView { anchors.fill: parent; embedded: true }
}
