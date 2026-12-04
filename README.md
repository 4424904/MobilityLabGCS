# Layout check (v1.3.3)

Each configuration ran the console through 1–4 demo vehicles × STANDARD/ADVANCED × 한국어/English, the mission-start confirm, an ACACT warning and live window resizing, and checked every visible text in the window for overlap, clipping and leaving the window, and the main panels for overlap. Screenshots: `<config>/<state>.jpg`, top bar `<state>_bar.png`.

Support tiers by the window's logical size after scaling: **A** ≥ 1024×576 — nothing may overlap, be cut or leave the window; **B** ≥ 800×450 — the top bar and the bottom command bar must be clean; **C** smaller (e.g. 1280×720 at 200 %, a setting Windows does not offer) — reported only. Clean = no finding at all.

| configuration | states | A clean | B clean | C clean | failing states | QML errors | driver timeouts | bar overflow | result |
|---|---|---|---|---|---|---|---|---|---|
| 1280x720_s100 | 30 | 29/29 | 1/1 | — | 0 | 0 | 0 | 0 | PASS |
| 1280x720_s125 | 30 | 28/28 | 1/1 | 1/1 | 0 | 0 | 0 | 0 | PASS |
| 1280x720_s150 | 30 | — | 21/28 | 0/2 | 0 | 0 | 0 | 0 | PASS |
| 1280x720_s200 | 30 | — | — | 2/30 | 0 | 0 | 0 | 0 | PASS |
| 1280x720_win100 | 30 | — | 28/28 | 1/2 | 0 | 0 | 0 | 0 | PASS |
| 1366x768_s100 | 30 | 29/29 | 1/1 | — | 0 | 0 | 0 | 0 | PASS |
| 1366x768_s125 | 30 | 28/28 | 1/1 | 0/1 | 0 | 0 | 0 | 0 | PASS |
| 1366x768_s150 | 30 | — | 25/28 | 0/2 | 0 | 0 | 0 | 0 | PASS |
| 1366x768_s200 | 30 | — | — | 2/30 | 0 | 0 | 0 | 0 | PASS |
| 1366x768_video125 | 30 | 28/28 | 1/1 | 0/1 | 0 | 0 | 0 | 0 | PASS |
| 1366x768_win100 | 30 | 28/28 | 1/1 | 1/1 | 0 | 0 | 0 | 0 | PASS |
| 1920x1080_font120 | 30 | 29/29 | 1/1 | — | 0 | 0 | 0 | 0 | PASS |
| 1920x1080_s100 | 30 | 30/30 | — | — | 0 | 0 | 0 | 0 | PASS |
| 1920x1080_s125 | 30 | 29/29 | 1/1 | — | 0 | 0 | 0 | 0 | PASS |
| 1920x1080_s150 | 30 | 29/29 | 1/1 | — | 0 | 0 | 0 | 0 | PASS |
| 1920x1080_s200 | 30 | — | 28/28 | 1/2 | 0 | 0 | 0 | 0 | PASS |
| 1920x1080_video125 | 30 | 29/29 | 1/1 | — | 0 | 0 | 0 | 0 | PASS |
| 1920x1080_win100 | 30 | 29/29 | 1/1 | — | 0 | 0 | 0 | 0 | PASS |
| 2560x1440_s100 | 30 | 30/30 | — | — | 0 | 0 | 0 | 0 | PASS |
| 2560x1440_s125 | 30 | 30/30 | — | — | 0 | 0 | 0 | 0 | PASS |
| 2560x1440_s150 | 30 | 30/30 | — | — | 0 | 0 | 0 | 0 | PASS |
| 2560x1440_s200 | 30 | 29/29 | 1/1 | — | 0 | 0 | 0 | 0 | PASS |
| 2560x1440_win100 | 30 | 30/30 | — | — | 0 | 0 | 0 | 0 | PASS |
| 3840x2160_s100 | 30 | 30/30 | — | — | 0 | 0 | 0 | 0 | PASS |
| 3840x2160_s125 | 30 | 30/30 | — | — | 0 | 0 | 0 | 0 | PASS |
| 3840x2160_s150 | 30 | 30/30 | — | — | 0 | 0 | 0 | 0 | PASS |
| 3840x2160_s200 | 30 | 30/30 | — | — | 0 | 0 | 0 | 0 | PASS |
| 3840x2160_win100 | 30 | 30/30 | — | — | 0 | 0 | 0 | 0 | PASS |

**ALL PASS** — 840 states in 28 configurations

## Issues

### 1280x720_s150 · v1_adv_en (853×480, tier B, reported)
- panels: mlmap_profiletoggle [444, 279, 101, 26] × mlmap_vehiclehud [105, 229, 355, 67]

### 1280x720_s150 · v2_adv_en (853×480, tier B, reported)
- panels: mlmap_profiletoggle [444, 279, 101, 26] × mlmap_vehiclehud [105, 229, 355, 67]

### 1280x720_s150 · v3_adv_en (853×480, tier B, reported)
- panels: mlmap_profiletoggle [444, 279, 101, 26] × mlmap_vehiclehud [105, 229, 355, 67]

### 1280x720_s150 · v4_adv_ko_confirm (853×480, tier B, reported)
- overlap: “ALT” (mlmap_vehiclehud [233, 239, 22, 15]) × “장소 · 주소 · 좌표(위도, 경도 / MGRS) 검색” (mlmap_search [132, 225, 207, 18]) area 101
- overlap: “GS” (mlmap_vehiclehud [298, 239, 15, 15]) × “장소 · 주소 · 좌표(위도, 경도 / MGRS) 검색” (mlmap_search [132, 225, 207, 18]) area 67
- panels: mlmap_vehiclehud [119, 229, 325, 67] × mlmap_search [100, 217, 363, 33]

### 1280x720_s150 · v4_adv_en (853×480, tier B, reported)
- panels: mlmap_profiletoggle [444, 279, 101, 26] × mlmap_vehiclehud [105, 229, 355, 67]

### 1280x720_s150 · v4_adv_en_confirm (853×480, tier B, reported)
- overlap: “ALT” (mlmap_vehiclehud [247, 239, 22, 15]) × “Search place · address · coordinates (la” (mlmap_search [132, 225, 285, 18]) area 101
- overlap: “GS” (mlmap_vehiclehud [313, 239, 15, 15]) × “Search place · address · coordinates (la” (mlmap_search [132, 225, 285, 18]) area 67
- overlap: “BATT” (mlmap_vehiclehud [392, 239, 30, 15]) × “Search place · address · coordinates (la” (mlmap_search [132, 225, 285, 18]) area 111
- panels: mlmap_profiletoggle [444, 279, 101, 26] × mlmap_vehiclehud [105, 229, 355, 67]
- panels: mlmap_vehiclehud [105, 229, 355, 67] × mlmap_search [100, 217, 363, 33]

### 1280x720_s150 · acact_adv_en (853×480, tier B, reported)
- panels: mlmap_profiletoggle [444, 279, 101, 26] × mlmap_vehiclehud [105, 229, 355, 67]

### 1366x768_s150 · v4_adv_ko_confirm (911×512, tier B, reported)
- overlap: “DEMO” (mlmap_demobanner [101, 229, 36, 16]) × “⌕” (mlmap_search [113, 224, 10, 19]) area 137
- overlap: “시뮬레이션 기체 · 실기체 링크 차단됨 · 시험 기록 아님” (mlmap_demobanner [156, 228, 258, 18]) × “장소 · 주소 · 좌표(위도, 경도 / MGRS) 검색” (mlmap_search [132, 225, 207, 18]) area 2801
- panels: mlmap_demobanner [86, 224, 344, 27] × mlmap_search [100, 217, 401, 33]

### 1366x768_s150 · v4_adv_en_confirm (911×512, tier B, reported)
- overlap: “DEMO” (mlmap_demobanner [99, 220, 36, 16]) × “⌕” (mlmap_search [113, 224, 10, 19]) area 113
- overlap: “Simulated vehicles · real links blocked ” (mlmap_demobanner [154, 210, 256, 36]) × “Search place · address · coordinates (la” (mlmap_search [132, 225, 285, 18]) area 4601
- panels: mlmap_demobanner [86, 206, 377, 45] × mlmap_search [100, 217, 401, 33]

### 1366x768_s150 · acact_sta_ko (911×512, tier B, reported)
- clipped 36%: “ACACT가 제어 중입니다. 위험하면 HOLD 또는 조종기로 개입하세요 ” (mlmap_acactstrip [410, 362, 280, 18])

### 1280x720_s150 · resize_a (682×384, tier C, reported)
- clipped 64%: “최근접” (mlmap_acactstrip [363, 222, 29, 17])
- clipped 53%: “15.6” (mlmap_acactstrip [396, 218, 36, 20])
- clipped 64%: “m” (mlmap_acactstrip [436, 222, 10, 17])
- clipped 53%: “D1” (mlmap_acactstrip [471, 220, 14, 16])
- clipped 53%: “미션” (mlmap_acactstrip [491, 219, 21, 18])

### 1280x720_s150 · resize_b (563×360, tier C, reported)
- overlap: “목표 조정” (mlpanel_cmd_buttons [364, 305, 49, 20]) × “비상 정지” (mlpanel_cmd_kill [397, 303, 57, 23]) area 319
- clipped 8%: “정상 감시” (mlmap_acactstrip [363, 144, 65, 26])
- panels: mlpanel_cmd_buttons [27, 298, 400, 33] × mlpanel_cmd_kill [353, 278, 201, 74]
- panels: mlmap_profiletoggle [478, 242, 67, 26] × mlmap_demobanner [349, 178, 158, 81]
- panels: mlmap_demobanner [349, 178, 158, 81] × mlmap_strip [496, 138, 40, 98]

### 1280x720_s200 · v1_sta_ko (640×360, tier C, reported)
- clipped 10%: “명령 대상” (mlpanel_cmd_target [373, 295, 44, 17])
- clipped 35%: “UAV 01” (mlpanel_cmd_target [373, 312, 61, 23])
- panels: mlmap_qgcvideo [587, 101, 29, 36] × mlbar_confirm [355, 104, 263, 49]
- panels: mlmap_strip [573, 138, 40, 98] × mlbar_confirm [355, 104, 263, 49]

### 1280x720_s200 · v1_sta_ko_confirm (640×360, tier C, reported)
- clipped 10%: “명령 대상” (mlpanel_cmd_target [373, 295, 44, 17])
- clipped 35%: “UAV 01” (mlpanel_cmd_target [373, 312, 61, 23])
- panels: mlmap_qgcvideo [587, 101, 29, 36] × mlbar_confirm [355, 104, 263, 49]
- panels: mlmap_strip [573, 138, 40, 98] × mlbar_confirm [355, 104, 263, 49]

### 1280x720_s200 · v1_adv_ko (640×360, tier C, reported)
- overlap: “WP 1/6” (mlpanel_dock [230, 228, 40, 15]) × “GS” (mlpanel_dock [264, 235, 13, 13]) area 48
- overlap: “기능” (ApplicationWindow [43, 137, 18, 11]) × “대기” (mlmap_vehiclehud [48, 143, 20, 17]) area 73
- overlap: “시뮬레이션 기체 · 실기체 링크 차단됨 · 시험 기록 아님” (mlmap_demobanner [154, 40, 98, 54]) × “LINK” (mlbar_cell [171, 48, 30, 15]) area 443
- overlap: “시뮬레이션 기체 · 실기체 링크 차단됨 · 시험 기록 아님” (mlmap_demobanner [154, 40, 98, 54]) × “OK” (mlbar_cell [159, 63, 18, 20]) area 360
- clipped 10%: “명령 대상” (mlpanel_cmd_target [373, 295, 44, 17])
- clipped 35%: “UAV 01” (mlpanel_cmd_target [373, 312, 61, 23])
- panels: mlmap_profiletoggle [292, 159, 67, 26] × mlmap_vehiclehud [26, 109, 325, 67]
- panels: mlmap_qgcvideo [324, 101, 29, 36] × mlmap_vehiclehud [26, 109, 325, 67]
- panels: mlmap_demobanner [86, 36, 187, 63] × mlbar_brand [0, 0, 110, 46]
- panels: mlmap_demobanner [86, 36, 187, 63] × mlbar_status [110, 0, 129, 46]
- panels: mlmap_demobanner [86, 36, 187, 63] × mlbar_tab [239, 0, 116, 46]
- panels: mlmap_demobanner [86, 36, 187, 63] × mlbar_cell [0, 46, 145, 40]
- panels: mlmap_demobanner [86, 36, 187, 63] × mlbar_cell [145, 46, 99, 40]
- panels: mlmap_demobanner [86, 36, 187, 63] × mlbar_cell [244, 46, 126, 40]

### 1280x720_s200 · v1_adv_en (640×360, tier C, reported)
- overlap: “›” (ApplicationWindow [10, 77, 6, 19]) × “대기” (mlbar_cell [14, 63, 28, 20]) area 16
- overlap: “WP 1/6” (mlpanel_dock [230, 228, 40, 15]) × “GS” (mlpanel_dock [264, 235, 13, 13]) area 48
- overlap: “Actions” (ApplicationWindow [36, 137, 31, 11]) × “대기” (mlmap_vehiclehud [33, 143, 20, 17]) area 89
- overlap: “DEMO” (mlmap_demobanner [98, 41, 36, 16]) × “UAV 01 · MODE” (mlbar_cell [26, 48, 96, 15]) area 221
- overlap: “Simulated vehicles · real links blocked ” (mlmap_demobanner [153, 4, 77, 90]) × “Ready” (toolbar_mainStatusIndicator [121, 13, 51, 21]) area 400
- overlap: “Simulated vehicles · real links blocked ” (mlmap_demobanner [153, 4, 77, 90]) × “대기” (toolbar_flightModeIndicator [213, 12, 34, 21]) area 362
- overlap: “Simulated vehicles · real links blocked ” (mlmap_demobanner [153, 4, 77, 90]) × “LINK” (mlbar_cell [171, 48, 30, 15]) area 443
- overlap: “Simulated vehicles · real links blocked ” (mlmap_demobanner [153, 4, 77, 90]) × “OK” (mlbar_cell [159, 63, 18, 20]) area 360
- panels: mlmap_profiletoggle [258, 159, 101, 26] × mlmap_vehiclehud [12, 109, 355, 67]
- panels: mlmap_qgcvideo [324, 101, 29, 36] × mlmap_vehiclehud [12, 109, 355, 67]
- panels: mlmap_demobanner [86, 0, 158, 99] × mlbar_brand [0, 0, 110, 46]
- panels: mlmap_demobanner [86, 0, 158, 99] × mlbar_status [110, 0, 147, 46]
- panels: mlmap_demobanner [86, 0, 158, 99] × mlbar_cell [0, 46, 145, 40]
- panels: mlmap_demobanner [86, 0, 158, 99] × mlbar_cell [145, 46, 99, 40]

### 1280x720_s200 · v2_sta_ko (640×360, tier C, reported)
- clipped 10%: “명령 대상” (mlpanel_cmd_target [373, 295, 44, 17])
- clipped 35%: “UAV 01” (mlpanel_cmd_target [373, 312, 61, 23])
- panels: mlmap_qgcvideo [587, 101, 29, 36] × mlbar_confirm [355, 104, 263, 49]
- panels: mlmap_demobanner [349, 196, 187, 63] × mlmap_acactstrip [349, 161, 215, 40]
- panels: mlmap_strip [573, 138, 40, 98] × mlbar_confirm [355, 104, 263, 49]

### 1280x720_s200 · v2_sta_ko_confirm (640×360, tier C, reported)
- clipped 10%: “명령 대상” (mlpanel_cmd_target [373, 295, 44, 17])
- clipped 35%: “UAV 01” (mlpanel_cmd_target [373, 312, 61, 23])
- panels: mlmap_qgcvideo [587, 101, 29, 36] × mlbar_confirm [355, 104, 263, 49]
- panels: mlmap_demobanner [349, 196, 187, 63] × mlmap_acactstrip [349, 187, 215, 40]
- panels: mlmap_strip [573, 138, 40, 98] × mlbar_confirm [355, 104, 263, 49]

### 1280x720_s200 · v2_sta_en (640×360, tier C, reported)
- clipped 77%: “ACACT stopped” (mlmap_acactstrip [363, 144, 122, 26])

### 1280x720_s200 · v2_adv_ko (640×360, tier C, reported)
- overlap: “WP 1/5” (mlpanel_dock [230, 229, 40, 14]) × “GS” (mlpanel_dock [264, 235, 13, 13]) area 48
- overlap: “기능” (ApplicationWindow [43, 137, 18, 11]) × “대기” (mlmap_vehiclehud [48, 143, 20, 17]) area 73
- overlap: “시뮬레이션 기체 · 실기체 링크 차단됨 · 시험 기록 아님” (mlmap_demobanner [154, 40, 98, 54]) × “LINK” (mlbar_cell [171, 48, 30, 15]) area 443
- overlap: “시뮬레이션 기체 · 실기체 링크 차단됨 · 시험 기록 아님” (mlmap_demobanner [154, 40, 98, 54]) × “OK” (mlbar_cell [159, 63, 18, 20]) area 360
- clipped 10%: “명령 대상” (mlpanel_cmd_target [373, 295, 44, 17])
- clipped 35%: “UAV 01” (mlpanel_cmd_target [373, 312, 61, 23])
- panels: mlmap_profiletoggle [292, 159, 67, 26] × mlmap_vehiclehud [26, 109, 325, 67]
- panels: mlmap_qgcvideo [324, 101, 29, 36] × mlmap_vehiclehud [26, 109, 325, 67]
- panels: mlmap_demobanner [86, 36, 187, 63] × mlbar_brand [0, 0, 110, 46]
- panels: mlmap_demobanner [86, 36, 187, 63] × mlbar_status [110, 0, 129, 46]
- panels: mlmap_demobanner [86, 36, 187, 63] × mlbar_tab [239, 0, 53, 46]
- panels: mlmap_demobanner [86, 36, 187, 63] × mlbar_cell [0, 46, 145, 40]
- panels: mlmap_demobanner [86, 36, 187, 63] × mlbar_cell [145, 46, 99, 40]
- panels: mlmap_demobanner [86, 36, 187, 63] × mlbar_cell [244, 46, 126, 40]

### 1280x720_s200 · v2_adv_en (640×360, tier C, reported)
- overlap: “›” (ApplicationWindow [10, 77, 6, 19]) × “대기” (mlbar_cell [14, 63, 28, 20]) area 16
- overlap: “WP 1/5” (mlpanel_dock [230, 229, 40, 14]) × “GS” (mlpanel_dock [264, 235, 13, 13]) area 48
- overlap: “Actions” (ApplicationWindow [36, 137, 31, 11]) × “대기” (mlmap_vehiclehud [33, 143, 20, 17]) area 89
- overlap: “DEMO” (mlmap_demobanner [98, 41, 36, 16]) × “UAV 01 · MODE” (mlbar_cell [26, 48, 96, 15]) area 221
- overlap: “Simulated vehicles · real links blocked ” (mlmap_demobanner [153, 4, 77, 90]) × “Ready” (toolbar_mainStatusIndicator [121, 13, 51, 21]) area 400
- overlap: “Simulated vehicles · real links blocked ” (mlmap_demobanner [153, 4, 77, 90]) × “대기” (toolbar_flightModeIndicator [213, 12, 34, 21]) area 362
- overlap: “Simulated vehicles · real links blocked ” (mlmap_demobanner [153, 4, 77, 90]) × “LINK” (mlbar_cell [171, 48, 30, 15]) area 443
- overlap: “Simulated vehicles · real links blocked ” (mlmap_demobanner [153, 4, 77, 90]) × “OK” (mlbar_cell [159, 63, 18, 20]) area 360
- panels: mlmap_profiletoggle [258, 159, 101, 26] × mlmap_vehiclehud [12, 109, 355, 67]
- panels: mlmap_qgcvideo [324, 101, 29, 36] × mlmap_vehiclehud [12, 109, 355, 67]
- panels: mlmap_demobanner [86, 0, 158, 99] × mlbar_brand [0, 0, 110, 46]
- panels: mlmap_demobanner [86, 0, 158, 99] × mlbar_status [110, 0, 147, 46]
- panels: mlmap_demobanner [86, 0, 158, 99] × mlbar_cell [0, 46, 145, 40]
- panels: mlmap_demobanner [86, 0, 158, 99] × mlbar_cell [145, 46, 99, 40]

### 1280x720_s200 · v3_sta_ko (640×360, tier C, reported)
- clipped 10%: “명령 대상” (mlpanel_cmd_target [373, 295, 44, 17])
- clipped 35%: “UAV 01” (mlpanel_cmd_target [373, 312, 61, 23])
- panels: mlmap_qgcvideo [587, 101, 29, 36] × mlbar_confirm [355, 104, 263, 49]
- panels: mlmap_demobanner [349, 196, 187, 63] × mlmap_acactstrip [349, 161, 215, 40]
- panels: mlmap_strip [573, 138, 40, 98] × mlbar_confirm [355, 104, 263, 49]

### 1280x720_s200 · v3_sta_ko_confirm (640×360, tier C, reported)
- clipped 10%: “명령 대상” (mlpanel_cmd_target [373, 295, 44, 17])
- clipped 35%: “UAV 01” (mlpanel_cmd_target [373, 312, 61, 23])
- panels: mlmap_qgcvideo [587, 101, 29, 36] × mlbar_confirm [355, 104, 263, 49]
- panels: mlmap_demobanner [349, 196, 187, 63] × mlmap_acactstrip [349, 187, 215, 40]
- panels: mlmap_strip [573, 138, 40, 98] × mlbar_confirm [355, 104, 263, 49]

### 1280x720_s200 · v3_sta_en (640×360, tier C, reported)
- clipped 77%: “ACACT stopped” (mlmap_acactstrip [363, 144, 122, 26])

### 1280x720_s200 · v3_adv_ko (640×360, tier C, reported)
- overlap: “WP 1/5” (mlpanel_dock [230, 229, 40, 14]) × “GS” (mlpanel_dock [264, 235, 13, 13]) area 48
- overlap: “기능” (ApplicationWindow [43, 137, 18, 11]) × “대기” (mlmap_vehiclehud [48, 143, 20, 17]) area 73
- overlap: “시뮬레이션 기체 · 실기체 링크 차단됨 · 시험 기록 아님” (mlmap_demobanner [154, 40, 98, 54]) × “LINK” (mlbar_cell [171, 48, 30, 15]) area 443
- overlap: “시뮬레이션 기체 · 실기체 링크 차단됨 · 시험 기록 아님” (mlmap_demobanner [154, 40, 98, 54]) × “OK” (mlbar_cell [159, 63, 18, 20]) area 360
- clipped 10%: “명령 대상” (mlpanel_cmd_target [373, 295, 44, 17])
- clipped 35%: “UAV 01” (mlpanel_cmd_target [373, 312, 61, 23])
- panels: mlmap_profiletoggle [292, 159, 67, 26] × mlmap_vehiclehud [26, 109, 325, 67]
- panels: mlmap_qgcvideo [324, 101, 29, 36] × mlmap_vehiclehud [26, 109, 325, 67]
- panels: mlmap_demobanner [86, 36, 187, 63] × mlbar_brand [0, 0, 110, 46]
- panels: mlmap_demobanner [86, 36, 187, 63] × mlbar_status [110, 0, 129, 46]
- panels: mlmap_demobanner [86, 36, 187, 63] × mlbar_selector [239, 0, 154, 46]
- panels: mlmap_demobanner [86, 36, 187, 63] × mlbar_cell [0, 46, 145, 40]
- panels: mlmap_demobanner [86, 36, 187, 63] × mlbar_cell [145, 46, 99, 40]
- panels: mlmap_demobanner [86, 36, 187, 63] × mlbar_cell [244, 46, 126, 40]

### 1280x720_s200 · v3_adv_en (640×360, tier C, reported)
- overlap: “›” (ApplicationWindow [10, 77, 6, 19]) × “대기” (mlbar_cell [14, 63, 28, 20]) area 16
- overlap: “WP 1/5” (mlpanel_dock [230, 229, 40, 14]) × “GS” (mlpanel_dock [264, 235, 13, 13]) area 48
- overlap: “Actions” (ApplicationWindow [36, 137, 31, 11]) × “대기” (mlmap_vehiclehud [33, 143, 20, 17]) area 89
- overlap: “DEMO” (mlmap_demobanner [98, 41, 36, 16]) × “UAV 01 · MODE” (mlbar_cell [26, 48, 96, 15]) area 221
- overlap: “Simulated vehicles · real links blocked ” (mlmap_demobanner [153, 4, 77, 90]) × “Ready” (toolbar_mainStatusIndicator [121, 13, 51, 21]) area 400
- overlap: “Simulated vehicles · real links blocked ” (mlmap_demobanner [153, 4, 77, 90]) × “대기” (toolbar_flightModeIndicator [213, 12, 34, 21]) area 362
- overlap: “Simulated vehicles · real links blocked ” (mlmap_demobanner [153, 4, 77, 90]) × “LINK” (mlbar_cell [171, 48, 30, 15]) area 443
- overlap: “Simulated vehicles · real links blocked ” (mlmap_demobanner [153, 4, 77, 90]) × “OK” (mlbar_cell [159, 63, 18, 20]) area 360
- panels: mlmap_profiletoggle [258, 159, 101, 26] × mlmap_vehiclehud [12, 109, 355, 67]
- panels: mlmap_qgcvideo [324, 101, 29, 36] × mlmap_vehiclehud [12, 109, 355, 67]
- panels: mlmap_demobanner [86, 0, 158, 99] × mlbar_brand [0, 0, 110, 46]
- panels: mlmap_demobanner [86, 0, 158, 99] × mlbar_status [110, 0, 147, 46]
- panels: mlmap_demobanner [86, 0, 158, 99] × mlbar_cell [0, 46, 145, 40]
- panels: mlmap_demobanner [86, 0, 158, 99] × mlbar_cell [145, 46, 99, 40]

### 1280x720_s200 · v4_sta_ko (640×360, tier C, reported)
- clipped 10%: “명령 대상” (mlpanel_cmd_target [373, 295, 44, 17])
- clipped 35%: “UAV 01” (mlpanel_cmd_target [373, 312, 61, 23])
- panels: mlmap_qgcvideo [587, 101, 29, 36] × mlbar_confirm [355, 104, 263, 49]
- panels: mlmap_demobanner [349, 196, 187, 63] × mlmap_acactstrip [349, 161, 215, 40]
- panels: mlmap_strip [573, 138, 40, 98] × mlbar_confirm [355, 104, 263, 49]

### 1280x720_s200 · v4_sta_ko_confirm (640×360, tier C, reported)
- clipped 10%: “명령 대상” (mlpanel_cmd_target [373, 295, 44, 17])
- clipped 35%: “UAV 01” (mlpanel_cmd_target [373, 312, 61, 23])
- panels: mlmap_qgcvideo [587, 101, 29, 36] × mlbar_confirm [355, 104, 263, 49]
- panels: mlmap_demobanner [349, 196, 187, 63] × mlmap_acactstrip [349, 187, 215, 40]
- panels: mlmap_strip [573, 138, 40, 98] × mlbar_confirm [355, 104, 263, 49]

### 1280x720_s200 · v4_sta_en (640×360, tier C, reported)
- clipped 77%: “ACACT stopped” (mlmap_acactstrip [363, 144, 122, 26])

### 1280x720_s200 · v4_adv_ko (640×360, tier C, reported)
- overlap: “WP 1/5” (mlpanel_dock [230, 229, 40, 14]) × “GS” (mlpanel_dock [264, 235, 13, 13]) area 48
- overlap: “기능” (ApplicationWindow [43, 137, 18, 11]) × “대기” (mlmap_vehiclehud [48, 143, 20, 17]) area 73
- overlap: “시뮬레이션 기체 · 실기체 링크 차단됨 · 시험 기록 아님” (mlmap_demobanner [154, 40, 98, 54]) × “LINK” (mlbar_cell [171, 48, 30, 15]) area 443
- overlap: “시뮬레이션 기체 · 실기체 링크 차단됨 · 시험 기록 아님” (mlmap_demobanner [154, 40, 98, 54]) × “OK” (mlbar_cell [159, 63, 18, 20]) area 360
- clipped 10%: “명령 대상” (mlpanel_cmd_target [373, 295, 44, 17])
- clipped 35%: “UAV 01” (mlpanel_cmd_target [373, 312, 61, 23])
- panels: mlmap_profiletoggle [292, 159, 67, 26] × mlmap_vehiclehud [26, 109, 325, 67]
- panels: mlmap_qgcvideo [324, 101, 29, 36] × mlmap_vehiclehud [26, 109, 325, 67]
- panels: mlmap_demobanner [86, 36, 187, 63] × mlbar_brand [0, 0, 110, 46]
- panels: mlmap_demobanner [86, 36, 187, 63] × mlbar_status [110, 0, 129, 46]
- panels: mlmap_demobanner [86, 36, 187, 63] × mlbar_selector [239, 0, 154, 46]
- panels: mlmap_demobanner [86, 36, 187, 63] × mlbar_cell [0, 46, 145, 40]
- panels: mlmap_demobanner [86, 36, 187, 63] × mlbar_cell [145, 46, 99, 40]
- panels: mlmap_demobanner [86, 36, 187, 63] × mlbar_cell [244, 46, 126, 40]

### 1280x720_s200 · v4_adv_ko_confirm (640×360, tier C, reported)
- overlap: “WP 1/5” (mlpanel_dock [230, 229, 40, 14]) × “GS” (mlpanel_dock [264, 235, 13, 13]) area 48
- overlap: “기능” (ApplicationWindow [43, 137, 18, 11]) × “대기” (mlmap_vehiclehud [48, 143, 20, 17]) area 73
- overlap: “ALT” (mlmap_vehiclehud [140, 119, 22, 15]) × “확인 필요” (mlbar_confirm [105, 116, 45, 17]) area 137
- overlap: “0.0” (mlmap_vehiclehud [140, 134, 41, 30]) × “길게 눌러 실행” (mlbar_confirm [105, 133, 64, 17]) area 481
- overlap: “0.0” (mlmap_vehiclehud [205, 134, 41, 30]) × “미션 시작” (guidedActionConfirm_button [219, 124, 49, 20]) area 280
- overlap: “시뮬레이션 기체 · 실기체 링크 차단됨 · 시험 기록 아님” (mlmap_demobanner [154, 40, 98, 54]) × “LINK” (mlbar_cell [171, 48, 30, 15]) area 443
- overlap: “시뮬레이션 기체 · 실기체 링크 차단됨 · 시험 기록 아님” (mlmap_demobanner [154, 40, 98, 54]) × “OK” (mlbar_cell [159, 63, 18, 20]) area 360
- clipped 10%: “명령 대상” (mlpanel_cmd_target [373, 295, 44, 17])
- clipped 35%: “UAV 01” (mlpanel_cmd_target [373, 312, 61, 23])
- panels: mlmap_profiletoggle [292, 159, 67, 26] × mlmap_vehiclehud [26, 109, 325, 67]
- panels: mlmap_qgcvideo [324, 101, 29, 36] × mlmap_vehiclehud [26, 109, 325, 67]
- panels: mlmap_qgcvideo [324, 101, 29, 36] × mlbar_confirm [92, 104, 263, 49]
- panels: mlmap_vehiclehud [26, 109, 325, 67] × mlbar_confirm [92, 104, 263, 49]
- panels: mlmap_demobanner [86, 36, 187, 63] × mlbar_brand [0, 0, 110, 46]
- panels: mlmap_demobanner [86, 36, 187, 63] × mlbar_status [110, 0, 129, 46]
- panels: mlmap_demobanner [86, 36, 187, 63] × mlbar_selector [239, 0, 154, 46]
- panels: mlmap_demobanner [86, 36, 187, 63] × mlbar_cell [0, 46, 145, 40]

### 1280x720_s200 · v4_adv_en (640×360, tier C, reported)
- overlap: “›” (ApplicationWindow [10, 77, 6, 19]) × “대기” (mlbar_cell [14, 63, 28, 20]) area 16
- overlap: “WP 1/5” (mlpanel_dock [230, 229, 40, 14]) × “GS” (mlpanel_dock [264, 235, 13, 13]) area 48
- overlap: “Actions” (ApplicationWindow [36, 137, 31, 11]) × “대기” (mlmap_vehiclehud [33, 143, 20, 17]) area 89
- overlap: “DEMO” (mlmap_demobanner [98, 41, 36, 16]) × “UAV 01 · MODE” (mlbar_cell [26, 48, 96, 15]) area 221
- overlap: “Simulated vehicles · real links blocked ” (mlmap_demobanner [153, 4, 77, 90]) × “Ready” (toolbar_mainStatusIndicator [121, 13, 51, 21]) area 400
- overlap: “Simulated vehicles · real links blocked ” (mlmap_demobanner [153, 4, 77, 90]) × “대기” (toolbar_flightModeIndicator [213, 12, 34, 21]) area 362
- overlap: “Simulated vehicles · real links blocked ” (mlmap_demobanner [153, 4, 77, 90]) × “LINK” (mlbar_cell [171, 48, 30, 15]) area 443
- overlap: “Simulated vehicles · real links blocked ” (mlmap_demobanner [153, 4, 77, 90]) × “OK” (mlbar_cell [159, 63, 18, 20]) area 360
- panels: mlmap_profiletoggle [258, 159, 101, 26] × mlmap_vehiclehud [12, 109, 355, 67]
- panels: mlmap_qgcvideo [324, 101, 29, 36] × mlmap_vehiclehud [12, 109, 355, 67]
- panels: mlmap_demobanner [86, 0, 158, 99] × mlbar_brand [0, 0, 110, 46]
- panels: mlmap_demobanner [86, 0, 158, 99] × mlbar_status [110, 0, 147, 46]
- panels: mlmap_demobanner [86, 0, 158, 99] × mlbar_cell [0, 46, 145, 40]
- panels: mlmap_demobanner [86, 0, 158, 99] × mlbar_cell [145, 46, 99, 40]

### 1280x720_s200 · v4_adv_en_confirm (640×360, tier C, reported)
- overlap: “›” (ApplicationWindow [10, 77, 6, 19]) × “대기” (mlbar_cell [14, 63, 28, 20]) area 16
- overlap: “WP 1/5” (mlpanel_dock [230, 229, 40, 14]) × “GS” (mlpanel_dock [264, 235, 13, 13]) area 48
- overlap: “Altitude profile” (mlmap_profiletoggle [269, 163, 80, 18]) × “Takeoff and start the current mission” (ApplicationWindow [129, 161, 203, 14]) area 732
- overlap: “Actions” (ApplicationWindow [36, 137, 31, 11]) × “대기” (mlmap_vehiclehud [33, 143, 20, 17]) area 89
- overlap: “0.0” (mlmap_vehiclehud [154, 134, 41, 30]) × “Hold to execute” (mlbar_confirm [105, 133, 77, 17]) area 465
- overlap: “GS” (mlmap_vehiclehud [220, 119, 15, 15]) × “Start Mission” (guidedActionConfirm_button [219, 124, 79, 20]) area 149
- overlap: “0.0” (mlmap_vehiclehud [220, 134, 41, 30]) × “Start Mission” (guidedActionConfirm_button [219, 124, 79, 20]) area 414
- overlap: “DEMO” (mlmap_demobanner [98, 41, 36, 16]) × “UAV 01 · MODE” (mlbar_cell [26, 48, 96, 15]) area 221
- panels: mlmap_profiletoggle [258, 159, 101, 26] × mlmap_vehiclehud [12, 109, 355, 67]
- panels: mlmap_qgcvideo [324, 101, 29, 36] × mlmap_vehiclehud [12, 109, 355, 67]
- panels: mlmap_qgcvideo [324, 101, 29, 36] × mlbar_confirm [92, 104, 277, 49]
- panels: mlmap_vehiclehud [12, 109, 355, 67] × mlbar_confirm [92, 104, 277, 49]
- panels: mlmap_demobanner [86, 0, 158, 99] × mlbar_brand [0, 0, 110, 46]
- panels: mlmap_demobanner [86, 0, 158, 99] × mlbar_status [110, 0, 147, 46]
- panels: mlmap_demobanner [86, 0, 158, 99] × mlbar_cell [0, 46, 145, 40]
- panels: mlmap_demobanner [86, 0, 158, 99] × mlbar_cell [145, 46, 99, 40]

### 1280x720_s200 · acact_sta_ko (640×360, tier C, reported)
- clipped 10%: “명령 대상” (mlpanel_cmd_target [373, 295, 44, 17])
- clipped 35%: “UAV 01” (mlpanel_cmd_target [373, 312, 61, 23])
- clipped 75%: “D3” (mlmap_acactstrip [379, 182, 14, 16])
- clipped 72%: “지상” (mlmap_acactstrip [399, 181, 21, 18])
- clipped 75%: “D4” (mlmap_acactstrip [453, 182, 14, 16])
- clipped 72%: “미션” (mlmap_acactstrip [473, 181, 21, 18])

### 1280x720_s200 · acact_adv_ko (640×360, tier C, reported)
- overlap: “ACACT” (mlpanel_dock [118, 204, 38, 15]) × “다음 단계” (mlpanel_dock [133, 202, 49, 20]) area 357
- overlap: “최근접 15.9 m” (mlpanel_dock [163, 204, 84, 16]) × “다음 단계” (mlpanel_dock [133, 202, 49, 20]) area 298
- overlap: “최근접 15.9 m” (mlpanel_dock [163, 204, 84, 16]) × “재개” (mlpanel_dock [228, 202, 23, 20]) area 315
- overlap: “WP 1/5” (mlpanel_dock [230, 229, 40, 14]) × “GS” (mlpanel_dock [264, 235, 13, 13]) area 48
- overlap: “기능” (ApplicationWindow [43, 137, 18, 11]) × “대기” (mlmap_vehiclehud [48, 143, 20, 17]) area 73
- overlap: “시뮬레이션 기체 · 실기체 링크 차단됨 · 시험 기록 아님” (mlmap_demobanner [154, 40, 98, 54]) × “LINK” (mlbar_cell [171, 48, 30, 15]) area 443
- overlap: “시뮬레이션 기체 · 실기체 링크 차단됨 · 시험 기록 아님” (mlmap_demobanner [154, 40, 98, 54]) × “OK” (mlbar_cell [159, 63, 18, 20]) area 360
- clipped 10%: “명령 대상” (mlpanel_cmd_target [373, 295, 44, 17])
- clipped 35%: “UAV 01” (mlpanel_cmd_target [373, 312, 61, 23])
- panels: mlmap_profiletoggle [292, 159, 67, 26] × mlmap_vehiclehud [26, 109, 325, 67]
- panels: mlmap_qgcvideo [324, 101, 29, 36] × mlmap_vehiclehud [26, 109, 325, 67]
- panels: mlmap_demobanner [86, 36, 187, 63] × mlbar_brand [0, 0, 110, 46]
- panels: mlmap_demobanner [86, 36, 187, 63] × mlbar_status [110, 0, 129, 46]
- panels: mlmap_demobanner [86, 36, 187, 63] × mlbar_selector [239, 0, 154, 46]
- panels: mlmap_demobanner [86, 36, 187, 63] × mlbar_cell [0, 46, 145, 40]
- panels: mlmap_demobanner [86, 36, 187, 63] × mlbar_cell [145, 46, 99, 40]
- panels: mlmap_demobanner [86, 36, 187, 63] × mlbar_cell [244, 46, 126, 40]

### 1280x720_s200 · acact_adv_en (640×360, tier C, reported)
- overlap: “›” (ApplicationWindow [10, 77, 6, 19]) × “대기” (mlbar_cell [14, 63, 28, 20]) area 16
- overlap: “ACACT” (mlpanel_dock [116, 204, 38, 15]) × “Next step” (mlpanel_dock [101, 202, 58, 20]) area 573
- overlap: “nearest 15.9 m” (mlpanel_dock [162, 204, 101, 16]) × “Resume” (mlpanel_dock [189, 202, 49, 20]) area 778
- overlap: “WP 1/5” (mlpanel_dock [230, 229, 40, 14]) × “GS” (mlpanel_dock [264, 235, 13, 13]) area 48
- overlap: “Actions” (ApplicationWindow [36, 137, 31, 11]) × “대기” (mlmap_vehiclehud [33, 143, 20, 17]) area 89
- overlap: “DEMO” (mlmap_demobanner [98, 41, 36, 16]) × “UAV 01 · MODE” (mlbar_cell [26, 48, 96, 15]) area 221
- overlap: “Simulated vehicles · real links blocked ” (mlmap_demobanner [153, 4, 77, 90]) × “Ready” (toolbar_mainStatusIndicator [121, 13, 51, 21]) area 400
- overlap: “Simulated vehicles · real links blocked ” (mlmap_demobanner [153, 4, 77, 90]) × “대기” (toolbar_flightModeIndicator [213, 12, 34, 21]) area 362
- panels: mlmap_profiletoggle [258, 159, 101, 26] × mlmap_vehiclehud [12, 109, 355, 67]
- panels: mlmap_qgcvideo [324, 101, 29, 36] × mlmap_vehiclehud [12, 109, 355, 67]
- panels: mlmap_demobanner [86, 0, 158, 99] × mlbar_brand [0, 0, 110, 46]
- panels: mlmap_demobanner [86, 0, 158, 99] × mlbar_status [110, 0, 147, 46]
- panels: mlmap_demobanner [86, 0, 158, 99] × mlbar_cell [0, 46, 145, 40]
- panels: mlmap_demobanner [86, 0, 158, 99] × mlbar_cell [145, 46, 99, 40]

### 1280x720_s200 · acact_sta_en (640×360, tier C, reported)
- clipped 77%: “Monitoring · normal” (mlmap_acactstrip [363, 144, 154, 26])

### 1280x720_s200 · resize_a (512×288, tier C, reported)
- overlap: “목표 조정” (mlpanel_cmd_buttons [364, 233, 49, 20]) × “비상 정지” (mlpanel_cmd_kill [346, 231, 57, 23]) area 791
- overlap: “고도 단면” (mlmap_profiletoggle [437, 174, 46, 18]) × “시뮬레이션 기체 · 실기체 링크 차단됨 · 시험 기록 아님” (mlmap_demobanner [416, 110, 78, 72]) area 342
- panels: mlpanel_cmd_buttons [27, 226, 400, 33] × mlpanel_cmd_kill [302, 206, 201, 74]
- panels: mlmap_profiletoggle [427, 170, 67, 26] × mlmap_demobanner [349, 106, 158, 81]
- panels: mlmap_qgcvideo [459, 101, 29, 36] × mlmap_demobanner [349, 106, 158, 81]
- panels: mlmap_demobanner [349, 106, 158, 81] × mlmap_acactstrip [349, 104, 87, 40]

### 1280x720_s200 · resize_b (422×270, tier C, reported)
- overlap: “착륙” (mlpanel_cmd_buttons [280, 215, 23, 20]) × “비상 정지” (mlpanel_cmd_kill [256, 213, 57, 23]) area 464
- overlap: “DEMO” (mlmap_demobanner [361, 120, 36, 16]) × “지도 서버 정상 · 24 ms” (ApplicationWindow [332, 84, 46, 54]) area 258
- off-screen: “시뮬레이션 기체 · 실기체 링크 차단됨 · 시험 기록 아님” (mlmap_demobanner [416, 92, 78, 72])
- panels: mlpanel_cmd_buttons [27, 208, 400, 33] × mlpanel_cmd_kill [212, 188, 201, 74]
- panels: mlmap_profiletoggle [337, 152, 67, 26] × mlmap_demobanner [349, 88, 158, 81]
- panels: mlmap_qgcvideo [369, 101, 29, 36] × mlmap_demobanner [349, 88, 158, 81]
- panels: mlbar_selector [280, 0, 102, 46] × mlbar_icons [308, 0, 114, 46]

### 1280x720_s200 · resize_c (640×360, tier C, reported)
- clipped 75%: “D1” (mlmap_acactstrip [379, 182, 14, 16])
- clipped 72%: “미션” (mlmap_acactstrip [399, 181, 21, 18])
- clipped 75%: “D2” (mlmap_acactstrip [453, 182, 14, 16])
- clipped 72%: “미션” (mlmap_acactstrip [473, 181, 21, 18])

### 1280x720_win100 · resize_b (634×432, tier C, reported)
- overlap: “시뮬레이션 기체 · 실기체 링크 차단됨 · 시험 기록 아님” (mlmap_demobanner [417, 272, 98, 54]) × “지도 서버 정상 · 178 ms” (ApplicationWindow [477, 264, 101, 36]) area 1080
- panels: mlpanel_cmd_buttons [27, 370, 400, 33] × mlpanel_cmd_kill [424, 350, 201, 74]

### 1366x768_s125 · resize_b (721×461, tier C, reported)
- clipped 21%: “명령 대상” (mlpanel_cmd_target [458, 396, 44, 17])
- clipped 43%: “UAV 01” (mlpanel_cmd_target [458, 413, 61, 23])

### 1366x768_s150 · resize_a (729×410, tier C, reported)
- clipped 30%: “UAV 01” (mlpanel_cmd_target [458, 362, 61, 23])
- clipped 98%: “D4” (mlmap_acactstrip [379, 254, 14, 16])
- clipped 93%: “미션” (mlmap_acactstrip [399, 253, 21, 18])

### 1366x768_s150 · resize_b (601×384, tier C, reported)
- clipped 50%: “최근접” (mlmap_acactstrip [363, 183, 29, 17])
- clipped 40%: “18.4” (mlmap_acactstrip [396, 180, 36, 20])
- clipped 50%: “m” (mlmap_acactstrip [436, 183, 10, 17])
- panels: mlpanel_cmd_buttons [27, 322, 400, 33] × mlpanel_cmd_kill [391, 302, 201, 74]

### 1366x768_s200 · v1_sta_ko_confirm (683×384, tier C, reported)
- panels: mlmap_demobanner [349, 238, 230, 45] × mlmap_search [363, 217, 220, 33]

### 1366x768_s200 · v1_sta_en (683×384, tier C, reported)
- clipped 71%: “Command target” (mlpanel_cmd_target [430, 319, 90, 17])
- clipped 58%: “UAV 01” (mlpanel_cmd_target [430, 336, 61, 23])

### 1366x768_s200 · v1_adv_ko (683×384, tier C, reported)
- overlap: “WP 1/6” (mlpanel_dock [230, 252, 40, 15]) × “ALT” (mlpanel_dock [233, 259, 20, 13]) area 153
- overlap: “UAV 01” (mlmap_vehiclehud [74, 147, 47, 17]) × “⌕” (mlmap_search [113, 140, 10, 19]) area 99
- overlap: “ALT” (mlmap_vehiclehud [161, 143, 22, 15]) × “장소 · 주소 · 좌표(위도, 경도 / MGRS) 검색” (mlmap_search [132, 141, 149, 18]) area 336
- overlap: “GS” (mlmap_vehiclehud [226, 143, 15, 15]) × “장소 · 주소 · 좌표(위도, 경도 / MGRS) 검색” (mlmap_search [132, 141, 149, 18]) area 224
- panels: mlmap_profiletoggle [335, 183, 67, 26] × mlmap_vehiclehud [47, 133, 325, 67]
- panels: mlmap_qgcvideo [367, 101, 29, 36] × mlmap_vehiclehud [47, 133, 325, 67]
- panels: mlmap_vehiclehud [47, 133, 325, 67] × mlmap_search [100, 133, 220, 33]
- panels: mlmap_demobanner [86, 78, 230, 45] × mlbar_cell [0, 46, 145, 40]
- panels: mlmap_demobanner [86, 78, 230, 45] × mlbar_cell [145, 46, 99, 40]
- panels: mlmap_demobanner [86, 78, 230, 45] × mlbar_cell [244, 46, 126, 40]

### 1366x768_s200 · v1_adv_en (683×384, tier C, reported)
- overlap: “WP 1/6” (mlpanel_dock [230, 252, 40, 15]) × “ALT” (mlpanel_dock [233, 259, 20, 13]) area 153
- overlap: “ALT” (mlmap_vehiclehud [175, 143, 22, 15]) × “Search place · address · coordinates (la” (mlmap_search [132, 141, 147, 18]) area 336
- overlap: “GS” (mlmap_vehiclehud [241, 143, 15, 15]) × “Search place · address · coordinates (la” (mlmap_search [132, 141, 147, 18]) area 224
- overlap: “Simulated vehicles · real links blocked ” (mlmap_demobanner [153, 64, 108, 54]) × “OK” (mlbar_cell [159, 63, 18, 20]) area 353
- clipped 71%: “Command target” (mlpanel_cmd_target [430, 319, 90, 17])
- clipped 58%: “UAV 01” (mlpanel_cmd_target [430, 336, 61, 23])
- panels: mlmap_profiletoggle [301, 183, 101, 26] × mlmap_vehiclehud [33, 133, 355, 67]
- panels: mlmap_qgcvideo [367, 101, 29, 36] × mlmap_vehiclehud [33, 133, 355, 67]
- panels: mlmap_vehiclehud [33, 133, 355, 67] × mlmap_search [100, 133, 220, 33]
- panels: mlmap_demobanner [86, 60, 196, 63] × mlbar_cell [0, 46, 145, 40]
- panels: mlmap_demobanner [86, 60, 196, 63] × mlbar_cell [145, 46, 99, 40]
- panels: mlmap_demobanner [86, 60, 196, 63] × mlbar_cell [244, 46, 126, 40]

### 1366x768_s200 · v2_sta_ko (683×384, tier C, reported)
- overlap: “DEMO” (mlmap_demobanner [361, 252, 36, 16]) × “ACACT” (mlmap_acactstrip [384, 246, 38, 15]) area 113
- overlap: “시뮬레이션 기체 · 실기체 링크 차단됨 · 시험 기록 아님” (mlmap_demobanner [416, 242, 144, 36]) × “ACACT 정지” (mlmap_acactstrip [433, 240, 88, 26]) area 2141
- overlap: “시뮬레이션 기체 · 실기체 링크 차단됨 · 시험 기록 아님” (mlmap_demobanner [416, 242, 144, 36]) × “ACACT 콘솔에서 가드를 시작할 수 있습니다” (mlmap_acactstrip [363, 270, 178, 4]) area 441
- clipped 81%: “ACACT 콘솔에서 가드를 시작할 수 있습니다” (mlmap_acactstrip [363, 270, 178, 18])
- panels: mlmap_profiletoggle [598, 266, 67, 26] × mlmap_acactstrip [349, 233, 258, 40]
- panels: mlmap_demobanner [349, 238, 230, 45] × mlmap_acactstrip [349, 233, 258, 40]

### 1366x768_s200 · v2_sta_ko_confirm (683×384, tier C, reported)
- overlap: “시뮬레이션 기체 · 실기체 링크 차단됨 · 시험 기록 아님” (mlmap_demobanner [416, 242, 144, 36]) × “ACACT 정지” (mlmap_acactstrip [433, 266, 88, 26]) area 1021
- clipped 81%: “ACACT 콘솔에서 가드를 시작할 수 있습니다” (mlmap_acactstrip [363, 296, 178, 18])
- panels: mlmap_profiletoggle [598, 266, 67, 26] × mlmap_acactstrip [349, 259, 258, 40]
- panels: mlmap_demobanner [349, 238, 230, 45] × mlmap_acactstrip [349, 259, 258, 40]
- panels: mlmap_demobanner [349, 238, 230, 45] × mlmap_search [363, 217, 220, 33]

### 1366x768_s200 · v2_sta_en (683×384, tier C, reported)
- clipped 71%: “Command target” (mlpanel_cmd_target [430, 319, 90, 17])
- clipped 58%: “UAV 01” (mlpanel_cmd_target [430, 336, 61, 23])
- clipped 81%: “Start the guard from the ACACT console” (mlmap_acactstrip [363, 212, 187, 18])

### 1366x768_s200 · v2_adv_ko (683×384, tier C, reported)
- overlap: “WP 1/5” (mlpanel_dock [230, 253, 40, 14]) × “ALT” (mlpanel_dock [233, 259, 20, 13]) area 153
- overlap: “UAV 01” (mlmap_vehiclehud [74, 147, 47, 17]) × “⌕” (mlmap_search [113, 140, 10, 19]) area 99
- overlap: “ALT” (mlmap_vehiclehud [161, 143, 22, 15]) × “장소 · 주소 · 좌표(위도, 경도 / MGRS) 검색” (mlmap_search [132, 141, 149, 18]) area 336
- overlap: “GS” (mlmap_vehiclehud [226, 143, 15, 15]) × “장소 · 주소 · 좌표(위도, 경도 / MGRS) 검색” (mlmap_search [132, 141, 149, 18]) area 224
- panels: mlmap_profiletoggle [335, 183, 67, 26] × mlmap_vehiclehud [47, 133, 325, 67]
- panels: mlmap_qgcvideo [367, 101, 29, 36] × mlmap_vehiclehud [47, 133, 325, 67]
- panels: mlmap_vehiclehud [47, 133, 325, 67] × mlmap_search [100, 133, 220, 33]
- panels: mlmap_demobanner [86, 78, 230, 45] × mlbar_cell [0, 46, 145, 40]
- panels: mlmap_demobanner [86, 78, 230, 45] × mlbar_cell [145, 46, 99, 40]
- panels: mlmap_demobanner [86, 78, 230, 45] × mlbar_cell [244, 46, 126, 40]

### 1366x768_s200 · v2_adv_en (683×384, tier C, reported)
- overlap: “WP 1/5” (mlpanel_dock [230, 253, 40, 14]) × “ALT” (mlpanel_dock [233, 259, 20, 13]) area 153
- overlap: “ALT” (mlmap_vehiclehud [175, 143, 22, 15]) × “Search place · address · coordinates (la” (mlmap_search [132, 141, 147, 18]) area 336
- overlap: “GS” (mlmap_vehiclehud [241, 143, 15, 15]) × “Search place · address · coordinates (la” (mlmap_search [132, 141, 147, 18]) area 224
- overlap: “Simulated vehicles · real links blocked ” (mlmap_demobanner [153, 64, 108, 54]) × “OK” (mlbar_cell [159, 63, 18, 20]) area 353
- clipped 71%: “Command target” (mlpanel_cmd_target [430, 319, 90, 17])
- clipped 58%: “UAV 01” (mlpanel_cmd_target [430, 336, 61, 23])
- panels: mlmap_profiletoggle [301, 183, 101, 26] × mlmap_vehiclehud [33, 133, 355, 67]
- panels: mlmap_qgcvideo [367, 101, 29, 36] × mlmap_vehiclehud [33, 133, 355, 67]
- panels: mlmap_vehiclehud [33, 133, 355, 67] × mlmap_search [100, 133, 220, 33]
- panels: mlmap_demobanner [86, 60, 196, 63] × mlbar_cell [0, 46, 145, 40]
- panels: mlmap_demobanner [86, 60, 196, 63] × mlbar_cell [145, 46, 99, 40]
- panels: mlmap_demobanner [86, 60, 196, 63] × mlbar_cell [244, 46, 126, 40]

### 1366x768_s200 · v3_sta_ko (683×384, tier C, reported)
- overlap: “DEMO” (mlmap_demobanner [361, 252, 36, 16]) × “ACACT” (mlmap_acactstrip [384, 246, 38, 15]) area 113
- overlap: “시뮬레이션 기체 · 실기체 링크 차단됨 · 시험 기록 아님” (mlmap_demobanner [416, 242, 144, 36]) × “ACACT 정지” (mlmap_acactstrip [433, 240, 88, 26]) area 2141
- overlap: “시뮬레이션 기체 · 실기체 링크 차단됨 · 시험 기록 아님” (mlmap_demobanner [416, 242, 144, 36]) × “ACACT 콘솔에서 가드를 시작할 수 있습니다” (mlmap_acactstrip [363, 270, 178, 4]) area 441
- clipped 81%: “ACACT 콘솔에서 가드를 시작할 수 있습니다” (mlmap_acactstrip [363, 270, 178, 18])
- panels: mlmap_profiletoggle [598, 266, 67, 26] × mlmap_acactstrip [349, 233, 258, 40]
- panels: mlmap_demobanner [349, 238, 230, 45] × mlmap_acactstrip [349, 233, 258, 40]

### 1366x768_s200 · v3_sta_ko_confirm (683×384, tier C, reported)
- overlap: “시뮬레이션 기체 · 실기체 링크 차단됨 · 시험 기록 아님” (mlmap_demobanner [416, 242, 144, 36]) × “ACACT 정지” (mlmap_acactstrip [433, 266, 88, 26]) area 1021
- clipped 81%: “ACACT 콘솔에서 가드를 시작할 수 있습니다” (mlmap_acactstrip [363, 296, 178, 18])
- panels: mlmap_profiletoggle [598, 266, 67, 26] × mlmap_acactstrip [349, 259, 258, 40]
- panels: mlmap_demobanner [349, 238, 230, 45] × mlmap_acactstrip [349, 259, 258, 40]
- panels: mlmap_demobanner [349, 238, 230, 45] × mlmap_search [363, 217, 220, 33]

### 1366x768_s200 · v3_sta_en (683×384, tier C, reported)
- clipped 71%: “Command target” (mlpanel_cmd_target [430, 319, 90, 17])
- clipped 58%: “UAV 01” (mlpanel_cmd_target [430, 336, 61, 23])
- clipped 81%: “Start the guard from the ACACT console” (mlmap_acactstrip [363, 212, 187, 18])

### 1366x768_s200 · v3_adv_ko (683×384, tier C, reported)
- overlap: “WP 1/5” (mlpanel_dock [230, 253, 40, 14]) × “ALT” (mlpanel_dock [233, 259, 20, 13]) area 153
- overlap: “UAV 01” (mlmap_vehiclehud [74, 147, 47, 17]) × “⌕” (mlmap_search [113, 140, 10, 19]) area 99
- overlap: “ALT” (mlmap_vehiclehud [161, 143, 22, 15]) × “장소 · 주소 · 좌표(위도, 경도 / MGRS) 검색” (mlmap_search [132, 141, 149, 18]) area 336
- overlap: “GS” (mlmap_vehiclehud [226, 143, 15, 15]) × “장소 · 주소 · 좌표(위도, 경도 / MGRS) 검색” (mlmap_search [132, 141, 149, 18]) area 224
- panels: mlmap_profiletoggle [335, 183, 67, 26] × mlmap_vehiclehud [47, 133, 325, 67]
- panels: mlmap_qgcvideo [367, 101, 29, 36] × mlmap_vehiclehud [47, 133, 325, 67]
- panels: mlmap_vehiclehud [47, 133, 325, 67] × mlmap_search [100, 133, 220, 33]
- panels: mlmap_demobanner [86, 78, 230, 45] × mlbar_cell [0, 46, 145, 40]
- panels: mlmap_demobanner [86, 78, 230, 45] × mlbar_cell [145, 46, 99, 40]
- panels: mlmap_demobanner [86, 78, 230, 45] × mlbar_cell [244, 46, 126, 40]

### 1366x768_s200 · v3_adv_en (683×384, tier C, reported)
- overlap: “WP 1/5” (mlpanel_dock [230, 253, 40, 14]) × “ALT” (mlpanel_dock [233, 259, 20, 13]) area 153
- overlap: “ALT” (mlmap_vehiclehud [175, 143, 22, 15]) × “Search place · address · coordinates (la” (mlmap_search [132, 141, 147, 18]) area 336
- overlap: “GS” (mlmap_vehiclehud [241, 143, 15, 15]) × “Search place · address · coordinates (la” (mlmap_search [132, 141, 147, 18]) area 224
- overlap: “Simulated vehicles · real links blocked ” (mlmap_demobanner [153, 64, 108, 54]) × “OK” (mlbar_cell [159, 63, 18, 20]) area 353
- clipped 71%: “Command target” (mlpanel_cmd_target [430, 319, 90, 17])
- clipped 58%: “UAV 01” (mlpanel_cmd_target [430, 336, 61, 23])
- panels: mlmap_profiletoggle [301, 183, 101, 26] × mlmap_vehiclehud [33, 133, 355, 67]
- panels: mlmap_qgcvideo [367, 101, 29, 36] × mlmap_vehiclehud [33, 133, 355, 67]
- panels: mlmap_vehiclehud [33, 133, 355, 67] × mlmap_search [100, 133, 220, 33]
- panels: mlmap_demobanner [86, 60, 196, 63] × mlbar_cell [0, 46, 145, 40]
- panels: mlmap_demobanner [86, 60, 196, 63] × mlbar_cell [145, 46, 99, 40]
- panels: mlmap_demobanner [86, 60, 196, 63] × mlbar_cell [244, 46, 126, 40]

### 1366x768_s200 · v4_sta_ko (683×384, tier C, reported)
- overlap: “DEMO” (mlmap_demobanner [361, 252, 36, 16]) × “ACACT” (mlmap_acactstrip [384, 246, 38, 15]) area 113
- overlap: “시뮬레이션 기체 · 실기체 링크 차단됨 · 시험 기록 아님” (mlmap_demobanner [416, 242, 144, 36]) × “ACACT 정지” (mlmap_acactstrip [433, 240, 88, 26]) area 2141
- overlap: “시뮬레이션 기체 · 실기체 링크 차단됨 · 시험 기록 아님” (mlmap_demobanner [416, 242, 144, 36]) × “ACACT 콘솔에서 가드를 시작할 수 있습니다” (mlmap_acactstrip [363, 270, 178, 4]) area 441
- clipped 81%: “ACACT 콘솔에서 가드를 시작할 수 있습니다” (mlmap_acactstrip [363, 270, 178, 18])
- panels: mlmap_profiletoggle [598, 266, 67, 26] × mlmap_acactstrip [349, 233, 258, 40]
- panels: mlmap_demobanner [349, 238, 230, 45] × mlmap_acactstrip [349, 233, 258, 40]

### 1366x768_s200 · v4_sta_ko_confirm (683×384, tier C, reported)
- overlap: “시뮬레이션 기체 · 실기체 링크 차단됨 · 시험 기록 아님” (mlmap_demobanner [416, 242, 144, 36]) × “ACACT 정지” (mlmap_acactstrip [433, 266, 88, 26]) area 1021
- clipped 81%: “ACACT 콘솔에서 가드를 시작할 수 있습니다” (mlmap_acactstrip [363, 296, 178, 18])
- panels: mlmap_profiletoggle [598, 266, 67, 26] × mlmap_acactstrip [349, 259, 258, 40]
- panels: mlmap_demobanner [349, 238, 230, 45] × mlmap_acactstrip [349, 259, 258, 40]
- panels: mlmap_demobanner [349, 238, 230, 45] × mlmap_search [363, 217, 220, 33]

### 1366x768_s200 · v4_sta_en (683×384, tier C, reported)
- clipped 71%: “Command target” (mlpanel_cmd_target [430, 319, 90, 17])
- clipped 58%: “UAV 01” (mlpanel_cmd_target [430, 336, 61, 23])
- clipped 81%: “Start the guard from the ACACT console” (mlmap_acactstrip [363, 212, 187, 18])

### 1366x768_s200 · v4_adv_ko (683×384, tier C, reported)
- overlap: “WP 1/5” (mlpanel_dock [230, 253, 40, 14]) × “ALT” (mlpanel_dock [233, 259, 20, 13]) area 153
- overlap: “UAV 01” (mlmap_vehiclehud [74, 147, 47, 17]) × “⌕” (mlmap_search [113, 140, 10, 19]) area 99
- overlap: “ALT” (mlmap_vehiclehud [161, 143, 22, 15]) × “장소 · 주소 · 좌표(위도, 경도 / MGRS) 검색” (mlmap_search [132, 141, 149, 18]) area 336
- overlap: “GS” (mlmap_vehiclehud [226, 143, 15, 15]) × “장소 · 주소 · 좌표(위도, 경도 / MGRS) 검색” (mlmap_search [132, 141, 149, 18]) area 224
- panels: mlmap_profiletoggle [335, 183, 67, 26] × mlmap_vehiclehud [47, 133, 325, 67]
- panels: mlmap_qgcvideo [367, 101, 29, 36] × mlmap_vehiclehud [47, 133, 325, 67]
- panels: mlmap_vehiclehud [47, 133, 325, 67] × mlmap_search [100, 133, 220, 33]
- panels: mlmap_demobanner [86, 78, 230, 45] × mlbar_cell [0, 46, 145, 40]
- panels: mlmap_demobanner [86, 78, 230, 45] × mlbar_cell [145, 46, 99, 40]
- panels: mlmap_demobanner [86, 78, 230, 45] × mlbar_cell [244, 46, 126, 40]

### 1366x768_s200 · v4_adv_ko_confirm (683×384, tier C, reported)
- overlap: “ACACT” (mlpanel_dock [118, 228, 38, 15]) × “⌕” (mlmap_search [113, 224, 10, 19]) area 60
- overlap: “ACACT” (mlpanel_dock [118, 228, 38, 15]) × “장소 · 주소 · 좌표(위도, 경도 / MGRS) 검색” (mlmap_search [132, 225, 149, 18]) area 368
- overlap: “정지 · [ACACT] 에서 시작” (mlpanel_dock [163, 227, 124, 18]) × “장소 · 주소 · 좌표(위도, 경도 / MGRS) 검색” (mlmap_search [132, 225, 149, 18]) area 1875
- overlap: “WP 1/5” (mlpanel_dock [230, 253, 40, 14]) × “ALT” (mlpanel_dock [233, 259, 20, 13]) area 153
- overlap: “ALT” (mlmap_vehiclehud [161, 143, 22, 15]) × “길게 눌러 실행” (mlbar_confirm [105, 133, 64, 17]) area 59
- overlap: “0.0” (mlmap_vehiclehud [161, 158, 41, 30]) × “이륙 후 현재 미션 시작” (ApplicationWindow [165, 161, 116, 14]) area 521
- overlap: “m” (mlmap_vehiclehud [205, 168, 7, 16]) × “이륙 후 현재 미션 시작” (ApplicationWindow [165, 161, 116, 14]) area 47
- overlap: “0.0” (mlmap_vehiclehud [226, 158, 41, 30]) × “이륙 후 현재 미션 시작” (ApplicationWindow [165, 161, 116, 14]) area 579
- panels: mlpanel_dock [9, 218, 665, 157] × mlmap_search [100, 217, 220, 33]
- panels: mlmap_profiletoggle [335, 183, 67, 26] × mlmap_vehiclehud [47, 133, 325, 67]
- panels: mlmap_qgcvideo [367, 101, 29, 36] × mlmap_vehiclehud [47, 133, 325, 67]
- panels: mlmap_vehiclehud [47, 133, 325, 67] × mlbar_confirm [92, 104, 263, 49]
- panels: mlmap_demobanner [86, 78, 230, 45] × mlbar_confirm [92, 104, 263, 49]
- panels: mlmap_demobanner [86, 78, 230, 45] × mlbar_cell [0, 46, 145, 40]
- panels: mlmap_demobanner [86, 78, 230, 45] × mlbar_cell [145, 46, 99, 40]
- panels: mlmap_demobanner [86, 78, 230, 45] × mlbar_cell [244, 46, 126, 40]

### 1366x768_s200 · v4_adv_en (683×384, tier C, reported)
- overlap: “WP 1/5” (mlpanel_dock [230, 253, 40, 14]) × “ALT” (mlpanel_dock [233, 259, 20, 13]) area 153
- overlap: “ALT” (mlmap_vehiclehud [175, 143, 22, 15]) × “Search place · address · coordinates (la” (mlmap_search [132, 141, 147, 18]) area 336
- overlap: “GS” (mlmap_vehiclehud [241, 143, 15, 15]) × “Search place · address · coordinates (la” (mlmap_search [132, 141, 147, 18]) area 224
- overlap: “Simulated vehicles · real links blocked ” (mlmap_demobanner [153, 64, 108, 54]) × “OK” (mlbar_cell [159, 63, 18, 20]) area 353
- clipped 71%: “Command target” (mlpanel_cmd_target [430, 319, 90, 17])
- clipped 58%: “UAV 01” (mlpanel_cmd_target [430, 336, 61, 23])
- panels: mlmap_profiletoggle [301, 183, 101, 26] × mlmap_vehiclehud [33, 133, 355, 67]
- panels: mlmap_qgcvideo [367, 101, 29, 36] × mlmap_vehiclehud [33, 133, 355, 67]
- panels: mlmap_vehiclehud [33, 133, 355, 67] × mlmap_search [100, 133, 220, 33]
- panels: mlmap_demobanner [86, 60, 196, 63] × mlbar_cell [0, 46, 145, 40]
- panels: mlmap_demobanner [86, 60, 196, 63] × mlbar_cell [145, 46, 99, 40]
- panels: mlmap_demobanner [86, 60, 196, 63] × mlbar_cell [244, 46, 126, 40]

### 1366x768_s200 · v4_adv_en_confirm (683×384, tier C, reported)
- overlap: “ACACT” (mlpanel_dock [116, 228, 38, 15]) × “⌕” (mlmap_search [113, 224, 10, 19]) area 86
- overlap: “ACACT” (mlpanel_dock [116, 228, 38, 15]) × “Search place · address · coordinates (la” (mlmap_search [132, 225, 147, 18]) area 342
- overlap: “Stopped · start it from [ACACT]” (mlpanel_dock [162, 227, 165, 18]) × “Search place · address · coordinates (la” (mlmap_search [132, 225, 147, 18]) area 1870
- overlap: “WP 1/5” (mlpanel_dock [230, 253, 40, 14]) × “ALT” (mlpanel_dock [233, 259, 20, 13]) area 153
- overlap: “0.0” (mlmap_vehiclehud [175, 158, 41, 30]) × “Takeoff and start the current mission” (ApplicationWindow [129, 161, 203, 14]) area 579
- overlap: “m” (mlmap_vehiclehud [219, 168, 7, 16]) × “Takeoff and start the current mission” (ApplicationWindow [129, 161, 203, 14]) area 47
- overlap: “0.0” (mlmap_vehiclehud [241, 158, 41, 30]) × “Takeoff and start the current mission” (ApplicationWindow [129, 161, 203, 14]) area 579
- overlap: “m/s” (mlmap_vehiclehud [285, 168, 22, 16]) × “Takeoff and start the current mission” (ApplicationWindow [129, 161, 203, 14]) area 140
- clipped 71%: “Command target” (mlpanel_cmd_target [430, 319, 90, 17])
- clipped 58%: “UAV 01” (mlpanel_cmd_target [430, 336, 61, 23])
- panels: mlpanel_dock [9, 218, 665, 157] × mlmap_search [100, 217, 220, 33]
- panels: mlmap_profiletoggle [301, 183, 101, 26] × mlmap_vehiclehud [33, 133, 355, 67]
- panels: mlmap_qgcvideo [367, 101, 29, 36] × mlmap_vehiclehud [33, 133, 355, 67]
- panels: mlmap_vehiclehud [33, 133, 355, 67] × mlbar_confirm [92, 104, 277, 49]
- panels: mlmap_demobanner [86, 60, 196, 63] × mlbar_confirm [92, 104, 277, 49]
- panels: mlmap_demobanner [86, 60, 196, 63] × mlbar_cell [0, 46, 145, 40]
- panels: mlmap_demobanner [86, 60, 196, 63] × mlbar_cell [145, 46, 99, 40]
- panels: mlmap_demobanner [86, 60, 196, 63] × mlbar_cell [244, 46, 126, 40]

### 1366x768_s200 · acact_sta_ko (683×384, tier C, reported)
- panels: mlmap_profiletoggle [598, 266, 67, 26] × mlmap_acactstrip [349, 259, 258, 40]
- panels: mlmap_demobanner [349, 238, 230, 45] × mlmap_acactstrip [349, 259, 258, 40]
- panels: mlmap_demobanner [349, 238, 230, 45] × mlmap_search [363, 217, 220, 33]

### 1366x768_s200 · acact_adv_ko (683×384, tier C, reported)
- overlap: “회피 중 2기” (mlpanel_dock [254, 227, 56, 18]) × “재개” (mlpanel_dock [271, 226, 23, 20]) area 417
- overlap: “WP 3/5” (mlpanel_dock [230, 253, 40, 14]) × “ALT” (mlpanel_dock [233, 259, 20, 13]) area 153
- panels: mlpanel_dock [9, 218, 665, 157] × mlmap_search [100, 191, 220, 33]
- panels: mlmap_profiletoggle [335, 183, 67, 26] × mlmap_vehiclehud [37, 133, 345, 67]
- panels: mlmap_qgcvideo [367, 101, 29, 36] × mlmap_vehiclehud [37, 133, 345, 67]
- panels: mlmap_vehiclehud [37, 133, 345, 67] × mlmap_search [100, 191, 220, 33]
- panels: mlmap_vehiclehud [37, 133, 345, 67] × mlbar_confirm [92, 104, 263, 49]
- panels: mlmap_demobanner [86, 78, 230, 45] × mlbar_confirm [92, 104, 263, 49]
- panels: mlmap_demobanner [86, 78, 230, 45] × mlbar_cell [0, 46, 145, 40]
- panels: mlmap_demobanner [86, 78, 230, 45] × mlbar_cell [145, 46, 99, 40]

### 1366x768_s200 · acact_adv_en (683×384, tier C, reported)
- overlap: “WP 3/5” (mlpanel_dock [230, 253, 40, 14]) × “ALT” (mlpanel_dock [233, 259, 20, 13]) area 153
- overlap: “UAV 01” (mlmap_vehiclehud [73, 147, 47, 17]) × “⌕” (mlmap_search [113, 140, 10, 19]) area 86
- overlap: “ALT” (mlmap_vehiclehud [162, 143, 22, 15]) × “Search place · address · coordinates (la” (mlmap_search [132, 141, 147, 18]) area 336
- overlap: “GS” (mlmap_vehiclehud [241, 143, 15, 15]) × “Search place · address · coordinates (la” (mlmap_search [132, 141, 147, 18]) area 224
- overlap: “Simulated vehicles · real links blocked ” (mlmap_demobanner [153, 64, 108, 54]) × “OK” (mlbar_cell [159, 63, 18, 20]) area 353
- panels: mlpanel_cmd_buttons [27, 322, 483, 33] × mlpanel_cmd_kill [473, 302, 201, 74]
- panels: mlmap_profiletoggle [301, 183, 101, 26] × mlmap_vehiclehud [46, 133, 327, 67]
- panels: mlmap_qgcvideo [367, 101, 29, 36] × mlmap_vehiclehud [46, 133, 327, 67]
- panels: mlmap_vehiclehud [46, 133, 327, 67] × mlmap_search [100, 133, 220, 33]
- panels: mlmap_demobanner [86, 60, 196, 63] × mlbar_cell [0, 46, 145, 40]
- panels: mlmap_demobanner [86, 60, 196, 63] × mlbar_cell [145, 46, 99, 40]
- panels: mlmap_demobanner [86, 60, 196, 63] × mlbar_cell [244, 46, 126, 40]

### 1366x768_s200 · acact_sta_en (683×384, tier C, reported)
- panels: mlpanel_cmd_buttons [27, 322, 483, 33] × mlpanel_cmd_kill [473, 302, 201, 74]

### 1366x768_s200 · resize_a (546×307, tier C, reported)
- overlap: “목표 조정” (mlpanel_cmd_buttons [364, 252, 49, 20]) × “비상 정지” (mlpanel_cmd_kill [380, 250, 57, 23]) area 659
- overlap: “고도 단면” (mlmap_profiletoggle [471, 193, 46, 18]) × “시뮬레이션 기체 · 실기체 링크 차단됨 · 시험 기록 아님” (mlmap_demobanner [416, 129, 78, 72]) area 164
- panels: mlpanel_cmd_buttons [27, 245, 400, 33] × mlpanel_cmd_kill [336, 225, 201, 74]
- panels: mlmap_profiletoggle [461, 189, 67, 26] × mlmap_demobanner [349, 125, 158, 81]
- panels: mlmap_qgcvideo [493, 101, 29, 36] × mlmap_demobanner [349, 125, 158, 81]
- panels: mlmap_demobanner [349, 125, 158, 81] × mlmap_acactstrip [349, 104, 121, 40]
- panels: mlmap_demobanner [349, 125, 158, 81] × mlmap_strip [479, 138, 40, 45]

### 1366x768_s200 · resize_b (451×288, tier C, reported)
- overlap: “착륙” (mlpanel_cmd_buttons [280, 233, 23, 20]) × “비상 정지” (mlpanel_cmd_kill [285, 231, 57, 23]) area 359
- overlap: “목표 조정” (mlpanel_cmd_buttons [364, 233, 49, 20]) × “HOLD 2s” (mlpanel_cmd_kill [351, 235, 46, 15]) area 502
- off-screen: “시뮬레이션 기체 · 실기체 링크 차단됨 · 시험 기록 아님” (mlmap_demobanner [416, 110, 78, 72])
- panels: mlpanel_cmd_buttons [27, 226, 400, 33] × mlpanel_cmd_kill [241, 206, 201, 74]
- panels: mlmap_profiletoggle [366, 170, 67, 26] × mlmap_demobanner [349, 106, 158, 81]
- panels: mlmap_qgcvideo [398, 101, 29, 36] × mlmap_demobanner [349, 106, 158, 81]
- panels: mlmap_demobanner [349, 106, 158, 81] × mlmap_acactstrip [349, 104, 26, 40]
- panels: mlbar_selector [280, 0, 102, 46] × mlbar_icons [337, 0, 114, 46]

### 1366x768_s200 · resize_c (683×384, tier C, reported)
- clipped 64%: “최근접” (mlmap_acactstrip [363, 222, 29, 17])
- clipped 53%: “17.6” (mlmap_acactstrip [396, 218, 36, 20])
- clipped 64%: “m” (mlmap_acactstrip [436, 222, 10, 17])
- clipped 53%: “D1” (mlmap_acactstrip [471, 220, 14, 16])
- clipped 53%: “미션” (mlmap_acactstrip [491, 219, 21, 18])

### 1366x768_video125 · resize_b (721×461, tier C, reported)
- overlap: “비디오 대기중” (ApplicationWindow [326, 323, 54, 11]) × “DEMO” (mlmap_demobanner [361, 329, 36, 16]) area 107
- clipped 21%: “명령 대상” (mlpanel_cmd_target [458, 396, 44, 17])
- clipped 43%: “UAV 01” (mlpanel_cmd_target [458, 413, 61, 23])

### 1920x1080_s200 · resize_b (634×405, tier C, reported)
- overlap: “시뮬레이션 기체 · 실기체 링크 차단됨 · 시험 기록 아님” (mlmap_demobanner [417, 245, 98, 54]) × “지도 서버 정상 · 21 ms” (ApplicationWindow [484, 237, 94, 36]) area 875
- clipped 7%: “미션” (mlmap_acactstrip [399, 214, 21, 18])
- clipped 7%: “미션” (mlmap_acactstrip [473, 214, 21, 18])
- panels: mlpanel_cmd_buttons [27, 343, 400, 33] × mlpanel_cmd_kill [424, 323, 201, 74]

