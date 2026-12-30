#!/usr/bin/env python3
"""Voice-guidance phrase list (Korean) → phrases.json.

Every clip is one WAV in a voice pack:  <id>.wav  (generic)  and  <id>@<n>.wav  (vehicle n = 1..4).
The GCS plays <id>@<n> when the event belongs to vehicle n (system id 1..4) and the pack has it,
otherwise <id>. Texts are short, calm, ATC-style. Only events the GCS actually observes are used.
"""
import json
import sys

VEH = 4   # vehicle-specific variants for system ids 1..4

# The GCS reads custom/res/voice/phrases.json (in the app); regenerate both with:
#   python3 tools/voice/phrases.py custom/res/voice/phrases.json && cp custom/res/voice/phrases.json tools/voice/
# id, generic text, vehicle text with {n} (None = not vehicle-specific), level (0 info .. 4 emergency), group
P = [
    # system / vehicle state — v1.3.1: short ATC-style ("1번 기체, 이륙 시작.")
    ("sys_start",       "관제 시스템을 시작합니다.", None, 0, "general"),
    ("connected",       "연결 완료.", "{n}번 기체, 연결 완료.", 0, "general"),
    ("disconnected",    "연결 해제.", "{n}번 기체, 연결 해제.", 1, "general"),
    ("gps_ok",          "GPS 확보.", "{n}번 기체, GPS 확보.", 0, "general"),
    ("preflight_ok",    "비행 전 점검 완료.", None, 0, "general"),
    ("ready",           "비행 준비 완료.", None, 0, "general"),
    ("armed",           "시동.", "{n}번 기체, 시동.", 1, "general"),
    ("disarmed",        "시동 해제.", "{n}번 기체, 시동 해제.", 0, "general"),
    # flight / mission
    ("takeoff",         "이륙 시작.", "{n}번 기체, 이륙 시작.", 1, "general"),
    ("takeoff_done",    "이륙 완료.", "{n}번 기체, 이륙 완료.", 0, "general"),
    ("wp_reached",      "웨이포인트 도달.", "{n}번 기체, 웨이포인트 도달.", 0, "general"),
    ("mission_done",    "임무 완료.", "{n}번 기체, 임무 완료.", 0, "general"),
    ("landed",          "착륙 완료.", "{n}번 기체, 착륙 완료.", 0, "general"),
    # ACACT
    ("acact_on",        "ACACT 활성화.", None, 0, "acact"),
    ("acact_off",       "ACACT 비활성화.", None, 1, "acact"),
    ("acact_risk",      "충돌 위험 감지.", None, 3, "acact"),
    ("acact_avoid",     "자동 회피 시작.", "{n}번 기체, 자동 회피 시작.", 3, "acact"),
    ("acact_clear",     "안전 거리 확보.", None, 1, "acact"),
    ("acact_resume",    "회피 종료, 임무 복귀.", "{n}번 기체, 회피 종료, 임무 복귀.", 1, "acact"),
    ("operator_ctrl",   "운용자 제어 전환.", "{n}번 기체, 운용자 제어 전환.", 2, "acact"),
    # safety — short and first
    ("batt_low",        "주의. 배터리 부족.", "주의. {n}번 기체, 배터리 부족.", 2, "safety"),
    ("batt_crit",       "위험. 배터리 부족.", "위험. {n}번 기체, 배터리 부족.", 4, "safety"),
    ("link_lost",       "위험. 통신 두절.", "위험. {n}번 기체, 통신 두절.", 4, "safety"),
    ("link_back",       "통신 복구.", "{n}번 기체, 통신 복구.", 1, "safety"),
    # v1.3.11: the FC reports no RC receiver signal (transmitter off, out of range)
    ("rc_lost",         "위험. 조종기 신호 끊김.", "위험. {n}번 기체, 조종기 신호 끊김.", 3, "safety"),
    ("rc_back",         "조종기 신호 복구.", "{n}번 기체, 조종기 신호 복구.", 1, "safety"),
    ("gps_bad",         "위험. GPS 불안정.", "위험. {n}번 기체, GPS 불안정.", 4, "safety"),
    ("preflight_fail",  "주의. 비행 전 점검 미충족.", None, 3, "safety"),
    ("check_vehicle",   "주의. 상태 확인 필요.", "주의. {n}번 기체, 상태 확인.", 3, "safety"),
    # v1.3.16: two flight controllers with the same vehicle ID; the command target moved to another vehicle
    ("dup_id",          "주의. 기체 아이디 중복.", "주의. {n}번 기체, 아이디 중복.", 3, "safety"),
    # v1.3.25: alerts that used to fall back to the system voice
    ("rc_noreport",     "주의. 조종기 상태 보고 없음.", "주의. {n}번 기체, 조종기 상태 보고 없음.", 2, "safety"),
    ("acact_glost",     "경고. ACACT 위치 수신 끊김.", "경고. {n}번 기체, ACACT 위치 수신 끊김.", 3, "safety"),
    ("modem_xtalk",     "주의. 무선모뎀 간섭 의심.", None, 2, "safety"),
    ("opmode_check",    "주의. 기체 종류 확인 필요.", None, 2, "safety"),
    ("alert_generic",   "알림을 확인하세요.", None, 1, "safety"),
    ("target_changed",  "명령 대상이 바뀌었습니다.", "명령 대상, {n}번 기체로 변경.", 3, "safety"),
    # v1.3.16: guided transmitter check (preflight) — the GCS asks, the FC's report confirms
    ("rc_check_off",    "조종기를 끄세요.", "{n}번 기체, 조종기를 끄세요.", 1, "general"),
    ("rc_check_on",     "끊김 확인. 조종기를 켜세요.", "{n}번 기체, 끊김 확인. 조종기를 켜세요.", 1, "general"),
    ("rc_check_ok",     "조종기 점검 완료.", "{n}번 기체, 조종기 점검 완료.", 1, "general"),
    ("rc_check_fail",   "주의. 조종기 끊김 미감지.", "주의. {n}번 기체, 조종기 끊김 미감지.", 2, "safety"),
    # v1.3.17 how a vehicle connected, telemetry dropping again and again, another ground-control program
    ("conn_wifi",       "와이파이로 연결.", "{n}번 기체, 와이파이로 연결.", 0, "general"),
    ("conn_usb",        "USB로 연결.", "{n}번 기체, USB로 연결.", 0, "general"),
    ("conn_radio",      "무선 모뎀으로 연결.", "{n}번 기체, 무선 모뎀으로 연결.", 0, "general"),
    ("conn_net",        "네트워크로 연결.", "{n}번 기체, 네트워크로 연결.", 0, "general"),
    ("conn_unstable",   "주의. 통신 불안정.", "주의. {n}번 기체, 통신 불안정.", 2, "safety"),
    ("other_gcs",       "주의. 다른 관제 프로그램이 실행 중입니다.", None, 2, "general"),
    # v1.3.19 voice assist (status read-out, battery briefing, spacing warning) and example missions
    ("st_head",         "기체 상태.", "{n}번 기체 상태.", 0, "assist"),
    ("uav_n",           "기체.", "{n}번 기체.", 0, "assist"),
    ("w_batt",          "배터리", None, 0, "assist"),
    ("w_pct",           "퍼센트.", None, 0, "assist"),
    ("w_alt",           "고도", None, 0, "assist"),
    ("w_m",             "미터.", None, 0, "assist"),
    ("w_sats",          "위성", None, 0, "assist"),
    ("w_cnt",           "개.", None, 0, "assist"),
    ("w_from_home",     "이륙 지점에서", None, 0, "assist"),
    ("w_dist",          "거리", None, 0, "assist"),
    ("w_nodata",        "데이터 없음.", None, 0, "assist"),
    ("w_ground",        "지상.", None, 0, "assist"),
    ("dir_n",           "북쪽", None, 0, "assist"), ("dir_ne", "북동쪽", None, 0, "assist"),
    ("dir_e",           "동쪽", None, 0, "assist"), ("dir_se", "남동쪽", None, 0, "assist"),
    ("dir_s",           "남쪽", None, 0, "assist"), ("dir_sw", "남서쪽", None, 0, "assist"),
    ("dir_w",           "서쪽", None, 0, "assist"), ("dir_nw", "북서쪽", None, 0, "assist"),
    ("brief_batt",      "배터리 현황.", None, 0, "assist"),
    ("prox_warn",       "주의. 기체 간격 좁음.", None, 3, "safety"),
    ("tpl_ready",       "예시 미션 준비 완료.", None, 0, "plan"),
    ("tpl_fail",        "주의. 예시 미션 전송 실패.", None, 2, "plan"),
    ("form_ready",      "모든 기체 도착. 편대 출발 준비 완료.", None, 1, "plan"),
    ("anomaly",         "위험. 비행 중 이상 감지.", "위험. {n}번 기체, 이상 감지.", 4, "safety"),
    ("operator_needed", "운용자 제어 필요.", None, 4, "safety"),
    ("collision_emerg", "위험. 근접 충돌 위험.", None, 4, "safety"),
    ("gps_degraded",    "주의. GPS 정확도 저하.", "주의. {n}번 기체, GPS 정확도 저하.", 1, "safety"),
    ("acact_off_flying", "주의. 다기체 비행 중 ACACT 꺼짐.", None, 2, "safety"),
    # v1.3.42 sensor calibration — spoken only on the flight controller's own calibration messages
    ("cal_mag_start",   "나침반 보정 시작. 금속에서 떨어진 곳에서 진행하세요.", None, 1, "cal"),
    ("cal_gyro_start",  "자이로 보정 시작. 기체를 움직이지 마세요.", None, 1, "cal"),
    ("cal_acc_start",   "가속도계 보정 시작.", None, 1, "cal"),
    ("cal_level_start", "수평 보정 시작. 기체를 수평으로 두고 움직이지 마세요.", None, 1, "cal"),
    ("cal_air_start",   "대기속도 보정 시작. 센서를 바람에서 가려 주세요.", None, 1, "cal"),
    ("cal_air_blow",    "센서 앞쪽으로 바람을 불어 주세요.", None, 1, "cal"),
    ("cal_side_down",   "기체를 바로 놓으세요.", None, 1, "cal"),
    ("cal_side_up",     "기체를 뒤집어 놓으세요.", None, 1, "cal"),
    ("cal_side_left",   "왼쪽 면이 아래로 가게 세우세요.", None, 1, "cal"),
    ("cal_side_right",  "오른쪽 면이 아래로 가게 세우세요.", None, 1, "cal"),
    ("cal_side_front",  "기수가 아래로 가게 세우세요.", None, 1, "cal"),
    ("cal_side_back",   "꼬리가 아래로 가게 세우세요.", None, 1, "cal"),
    ("cal_hold",        "감지. 그대로 멈추세요.", None, 1, "cal"),
    ("cal_rotate",      "감지. 천천히 한 바퀴 돌려 주세요.", None, 1, "cal"),
    ("cal_side_done",   "이 방향 완료.", None, 1, "cal"),
    ("cal_left_5", "좋습니다. 다섯 방향 남았습니다.", None, 1, "cal"),
    ("cal_left_4", "좋습니다. 네 방향 남았습니다.", None, 1, "cal"),
    ("cal_left_3", "좋습니다. 세 방향 남았습니다.", None, 1, "cal"),
    ("cal_left_2", "좋습니다. 두 방향 남았습니다.", None, 1, "cal"),
    ("cal_left_1", "좋습니다. 한 방향 남았습니다.", None, 1, "cal"),
    ("cal_side_already", "이미 끝난 방향입니다. 다른 방향으로 놓으세요.", None, 1, "cal"),
    ("cal_done_mag",    "나침반 보정 완료. 기체를 재부팅하세요.", None, 1, "cal"),
    ("cal_done_gyro",   "자이로 보정 완료.", None, 1, "cal"),
    ("cal_done_acc",    "가속도계 보정 완료.", None, 1, "cal"),
    ("cal_done_level",  "수평 보정 완료.", None, 1, "cal"),
    ("cal_done_air",    "대기속도 보정 완료.", None, 1, "cal"),
    ("cal_fail",        "주의. 보정 실패. 다시 시도하세요.", None, 2, "cal"),
    ("cal_cancel",      "보정 취소.", None, 1, "cal"),
    # v1.3.44 callouts and step-by-step setup guidance
    ('alt_10', '고도 10미터.', '{n}번 기체, 고도 10미터.', 1, 'flight'),
    ('alt_5', '고도 5미터.', '{n}번 기체, 고도 5미터.', 1, 'flight'),
    ('alt_2', '고도 2미터.', '{n}번 기체, 고도 2미터.', 1, 'flight'),
    ('batt_50', '배터리 50퍼센트.', '{n}번 기체, 배터리 50퍼센트.', 1, 'safety'),
    ('batt_30', '배터리 30퍼센트.', '{n}번 기체, 배터리 30퍼센트.', 1, 'safety'),
    ('w_time_left', '남은 비행 시간 약', None, 0, 'assist'),
    ('w_min', '분 정도입니다.', None, 0, 'assist'),
    ('param_saved', '설정 저장 완료.', '{n}번 기체, 설정 저장 완료.', 1, 'setup'),
    ('param_fail', '주의. 설정 저장 실패.', '주의. {n}번 기체, 설정 저장 실패.', 2, 'setup'),
    # v1.3.46 setup / pre-flight / logs
    ('param_loading', '기체 설정을 받는 중입니다.', '{n}번 기체, 설정을 받는 중입니다.', 1, 'setup'),
    ('param_ready', '설정 받기 완료.', '{n}번 기체, 설정 받기 완료.', 1, 'setup'),
    ('frame_applied', '기체 형식을 적용했습니다. 기체를 재시작합니다.', None, 1, 'setup'),
    ('pf_go', '이륙 가능.', '{n}번 기체, 이륙 가능.', 1, 'plan'),
    ('pf_caution', '확인할 항목이 있습니다.', '{n}번 기체, 확인할 항목이 있습니다.', 1, 'plan'),
    ('pf_nogo', '주의. 비행 불가 항목이 있습니다.', '주의. {n}번 기체, 비행 불가 항목이 있습니다.', 2, 'plan'),
    ('esc_start', 'ESC 보정 시작. 프로펠러를 모두 뗐는지 확인하세요.', None, 1, 'setup'),
    ('esc_connect', '배터리를 연결하세요.', None, 1, 'setup'),
    ('esc_wait', '배터리 연결 확인. 신호음이 끝날 때까지 기다리세요.', None, 1, 'setup'),
    ('esc_done', 'ESC 보정 완료. 배터리를 빼도 됩니다.', None, 1, 'setup'),
    ('esc_unplug', '배터리를 먼저 빼고 다시 시작하세요.', None, 2, 'setup'),
    ('esc_fail', '주의. ESC 보정 실패.', None, 2, 'setup'),
    ('log_done', '기체 로그 받기 완료.', None, 1, 'assist'),
    ('log_fail', '주의. 기체 로그 받기 실패.', None, 2, 'assist'),
    ('orient_saved', '장착 방향 저장. 기체를 재부팅한 뒤 나침반과 가속도계를 다시 보정하세요.', None, 1, 'setup'),
    ('rc_cal_begin_down', '스로틀을 끝까지 내리세요. 모터 전원을 끄고 프로펠러를 떼세요. 준비되면 다음을 누르세요.', None, 1, 'setup'),
    ('rc_cal_begin_center', '스틱을 모두 가운데에 두세요. 모터 전원을 끄세요. 준비되면 다음을 누르세요.', None, 1, 'setup'),
    ('rc_cal_thr_up', '스로틀을 끝까지 올리고 그대로 두세요.', None, 1, 'setup'),
    ('rc_cal_thr_down', '스로틀을 끝까지 내리세요.', None, 1, 'setup'),
    ('rc_cal_yaw_left', '요 스틱을 왼쪽 끝까지 미세요.', None, 1, 'setup'),
    ('rc_cal_yaw_right', '요 스틱을 오른쪽 끝까지 미세요.', None, 1, 'setup'),
    ('rc_cal_roll_left', '롤 스틱을 왼쪽 끝까지 미세요.', None, 1, 'setup'),
    ('rc_cal_roll_right', '롤 스틱을 오른쪽 끝까지 미세요.', None, 1, 'setup'),
    ('rc_cal_pitch_down', '피치 스틱을 아래 끝까지 내리세요.', None, 1, 'setup'),
    ('rc_cal_pitch_up', '피치 스틱을 위 끝까지 올리세요.', None, 1, 'setup'),
    ('rc_cal_pitch_center', '피치 스틱을 가운데로 놓으세요.', None, 1, 'setup'),
    ('rc_cal_switches', '모든 스위치와 다이얼을 끝에서 끝까지 움직인 뒤 다음을 누르세요.', None, 1, 'setup'),
    ('rc_cal_done', '조종기 값 수집 완료. 다음을 눌러 저장하세요.', None, 1, 'setup'),
    ('rc_cal_ok', '좋습니다.', None, 1, 'setup'),
    ('sw_pos_1', '스위치 1단.', None, 1, 'setup'),
    ('sw_pos_2', '스위치 2단.', None, 1, 'setup'),
    ('sw_pos_3', '스위치 3단.', None, 1, 'setup'),
    ('sw_pos_4', '스위치 4단.', None, 1, 'setup'),
    ('sw_pos_5', '스위치 5단.', None, 1, 'setup'),
    ('sw_pos_6', '스위치 6단.', None, 1, 'setup'),
    ('sw_unassigned', '이 칸은 지정된 모드가 없습니다.', None, 1, 'setup'),
    ('sw_other', '다른 모드.', None, 1, 'setup'),
    ('motor_assign_start', '모터 순서 확인. 모터가 하나씩 잠깐 돕니다. 돈 모터를 화면에서 누르세요.', None, 1, 'setup'),
    ('motor_next', '다음 모터입니다.', None, 1, 'setup'),
    ('motor_assign_done', '모터 순서 확인 완료.', None, 1, 'setup'),
    ('motor_assign_cancel', '모터 순서 확인 취소.', None, 1, 'setup'),
    ('motor_test_on', '모터 시험 켜짐. 프로펠러를 뗐는지 확인하세요.', None, 1, 'setup'),
    ('motor_test_off', '모터 시험을 껐습니다.', None, 1, 'setup'),
    ('fw_plug', '기체를 USB로 연결하세요.', None, 1, 'setup'),
    ('fw_found', '보드를 찾았습니다.', None, 1, 'setup'),
    ('fw_replug', '보드가 다시 연결되기를 기다리는 중입니다.', None, 1, 'setup'),
    ('fw_erase', '펌웨어를 지우는 중입니다. 케이블을 빼지 마세요.', None, 1, 'setup'),
    ('fw_half', '절반 올렸습니다.', None, 1, 'setup'),
    ('fw_done', '펌웨어 업데이트 완료. 기체가 다시 시작됩니다.', None, 1, 'setup'),
    ('fw_fail', '주의. 펌웨어 업데이트 실패.', None, 2, 'setup'),
    ('fw_cancel', '펌웨어 업데이트 취소.', None, 1, 'setup'),
    # mission / program
    ("mission_saved",   "미션 저장 완료.", None, 0, "general"),
    ("mission_loaded",  "미션 불러오기 완료.", None, 0, "general"),
    ("mission_restored", "미션 복구 완료.", None, 0, "general"),
    ("upload_ok",       "미션 전송 완료.", "{n}번 기체, 미션 전송 완료.", 0, "general"),
    ("upload_fail",     "미션 전송 실패.", "{n}번 기체, 미션 전송 실패.", 3, "general"),
    ("mission_checked", "미션 검증 완료.", None, 0, "general"),
    ("demo_start",      "데모 비행 시작. 실제 기체가 아닙니다.", None, 0, "general"),
    ("demo_end",        "데모 비행 종료.", None, 0, "general"),
    ("record_saved",    "비행 기록 저장 완료.", None, 0, "general"),
    ("report_created",  "보고서 생성 완료.", None, 0, "general"),
    # prefix spoken before announcements while the built-in demo runs
    ("pre_demo",        "데모.", None, 0, "prefix"),
    ("test",            "음성 안내 시험. 모빌리티랩 관제 시스템.", None, 0, "general"),
]

# flight modes as the flight controller reports them (PX4 and ArduPilot); "mode" group
MODES = [
    ("mode_manual",    "수동", 1), ("mode_stab", "스테빌라이즈", 1), ("mode_acro", "아크로", 1),
    ("mode_althold",   "고도 유지", 1), ("mode_position", "포지션", 1), ("mode_poshold", "포지션 홀드", 1),
    ("mode_loiter",    "로이터", 1), ("mode_hold", "위치 유지", 1), ("mode_mission", "미션", 1),
    ("mode_auto",      "오토", 1), ("mode_return", "자동 복귀", 2), ("mode_smartrtl", "스마트 복귀", 2),
    ("mode_land",      "착륙", 2), ("mode_precland", "정밀 착륙", 2), ("mode_offboard", "오프보드", 1),
    ("mode_guided",    "가이드", 1), ("mode_brake", "브레이크", 1), ("mode_takeoff", "이륙", 1),
    ("mode_follow",    "추종", 1), ("mode_orbit", "선회", 1), ("mode_sport", "스포츠", 1),
    ("mode_drift",     "드리프트", 1), ("mode_autotune", "오토튠", 1),
]
for _id, _name, _lvl in MODES:
    P.append((_id, _name + " 모드.", "{n}번 기체, " + _name + " 모드.", _lvl, "mode"))
P.append(("mode_termination", "위험. 비행 종료 모드.", "위험. {n}번 기체, 비행 종료 모드.", 4, "mode"))
P.append(("mode_other", "비행 모드 변경.", "{n}번 기체, 비행 모드 변경.", 1, "mode"))


_D = ["", "일", "이", "삼", "사", "오", "육", "칠", "팔", "구"]


def sino(n):
    if n == 0:
        return "영"
    out = ""
    if n >= 100:
        out += ("" if n // 100 == 1 else _D[n // 100]) + "백"
        n %= 100
    if n >= 10:
        out += ("" if n // 10 == 1 else _D[n // 10]) + "십"
        n %= 10
    return out + _D[n]


for _n in range(0, 101):
    P.append((f"num_{_n}", sino(_n), None, 0, "assist"))
for _h in range(1, 10):
    P.append((f"num_{_h * 100}", sino(_h * 100), None, 0, "assist")) if _h > 1 else None


# how the TTS should read words it would otherwise spell oddly (display text keeps the original)
# vehicle numbers are read as Sino-Korean digits ("1번" → "일번"); a bare "1번" was read as "한번"
# v1.3.1: MeloTTS softens a word-initial ㄱ ("기체" was heard as "비체", "경고" as "병고"); "일번기체" without the
# space is read clearly (speech-recognition check, tools/voice/asr_check.py)
SPEAK = [("10미터", "십 미터"), ("5미터", "오 미터"), ("2미터", "이 미터"), ("50퍼센트", "오십 퍼센트"), ("30퍼센트", "삼십 퍼센트"),
         ("1단", "일 단"), ("2단", "이 단"), ("3단", "삼 단"), ("4단", "사 단"), ("5단", "오 단"), ("6단", "육 단"),
         ("ACACT", "에이캑트"), ("ESC", "이에스씨"), ("GPS", "지피에스"), ("USB", "유에스비"),
         ("1번 기체", "일번기체"), ("2번 기체", "이번기체"), ("3번 기체", "삼번기체"), ("4번 기체", "사번기체"),
         ("1번", "일번"), ("2번", "이번"), ("3번", "삼번"), ("4번", "사번")]


def speak(t):
    for a, b in SPEAK:
        t = t.replace(a, b)
    return t


# English text for the system voice when the UI is in English (packs stay Korean)
EN = {
    "sys_start": "Flight control system started.", "connected": "Vehicle {n} connected.", "disconnected": "Vehicle {n} disconnected.",
    "gps_ok": "Vehicle {n} GPS fix.", "preflight_ok": "Pre-flight check complete.", "ready": "Ready for flight.",
    "armed": "Vehicle {n} armed.", "disarmed": "Vehicle {n} disarmed.", "takeoff": "Vehicle {n} taking off.", "takeoff_done": "Vehicle {n} takeoff complete.",
    "wp_reached": "Vehicle {n} waypoint reached.", "mission_done": "Vehicle {n} mission complete.", "landed": "Vehicle {n} landed.",
    "acact_on": "ACACT active.", "acact_off": "ACACT inactive.", "acact_risk": "Warning. Collision risk.",
    "acact_avoid": "Vehicle {n} avoiding.", "acact_clear": "Separation restored.", "acact_resume": "Vehicle {n} avoidance complete, resuming mission.",
    "operator_ctrl": "Vehicle {n} operator control.", "batt_low": "Caution. Vehicle {n} battery low.", "batt_crit": "Warning. Vehicle {n} battery critical.",
    "link_lost": "Warning. Vehicle {n} link lost.", "link_back": "Vehicle {n} link restored.", "rc_lost": "Warning. Vehicle {n} RC signal lost.", "rc_back": "Vehicle {n} RC signal restored.", "gps_bad": "Warning. Vehicle {n} GPS unstable.",
    "preflight_fail": "Warning. Pre-flight check not passed.", "check_vehicle": "Warning. Check vehicle {n}.", "anomaly": "Warning. Vehicle {n} anomaly.",
    "operator_needed": "Operator control required.", "collision_emerg": "Warning. Vehicles too close.", "gps_degraded": "Caution. Vehicle {n} GPS accuracy low.",
    "acact_off_flying": "Caution. ACACT off in multi-vehicle flight.", "mission_saved": "Mission saved.", "mission_loaded": "Mission loaded.",
    "mission_restored": "Mission restored.",
    "upload_ok": "Vehicle {n} mission sent.", "upload_fail": "Warning. Vehicle {n} mission send failed.", "mission_checked": "Mission check complete.",
    "demo_start": "Demo flight. Not a real vehicle.", "demo_end": "Demo flight ended.", "record_saved": "Flight record saved.",
    "report_created": "Report created.", "pre_demo": "Demo.", "test": "Voice guidance test.",
    "mode_termination": "Warning. Vehicle {n} termination mode.", "mode_other": "Vehicle {n} mode changed.",
    "dup_id": "Caution. Vehicle {n} ID used twice.", "rc_noreport": "Caution. Vehicle {n} reports no RC state.", "acact_glost": "Warning. Vehicle {n} ACACT position lost.", "modem_xtalk": "Caution. Radio modem interference suspected.", "opmode_check": "Caution. Check vehicle type.", "alert_generic": "Please check the alert.", "target_changed": "Command target changed to vehicle {n}.",
    "rc_check_off": "Vehicle {n}, switch the transmitter off.", "rc_check_on": "Vehicle {n}, loss detected. Switch the transmitter on.",
    "rc_check_ok": "Vehicle {n} transmitter check complete.", "rc_check_fail": "Caution. Vehicle {n} RC loss not detected.",
    "conn_wifi": "Vehicle {n} connected over Wi-Fi.", "conn_usb": "Vehicle {n} connected over USB.",
    "conn_radio": "Vehicle {n} connected over the telemetry radio.", "conn_net": "Vehicle {n} connected over the network.",
    "conn_unstable": "Caution. Vehicle {n} link unstable.", "other_gcs": "Caution. Another ground control program is running.",
    "st_head": "Vehicle {n} status.", "uav_n": "Vehicle {n}.", "w_batt": "battery", "w_pct": "percent.", "w_alt": "altitude",
    "w_m": "meters.", "w_sats": "satellites", "w_cnt": ".", "w_from_home": "from the launch point", "w_dist": "distance",
    "w_nodata": "no data.", "w_ground": "on the ground.", "dir_n": "north", "dir_ne": "north-east", "dir_e": "east", "dir_se": "south-east",
    "dir_s": "south", "dir_sw": "south-west", "dir_w": "west", "dir_nw": "north-west", "brief_batt": "Battery report.",
    "alt_10": "Vehicle {n} altitude 10 meters.", "alt_5": "Vehicle {n} altitude 5 meters.", "alt_2": "Vehicle {n} altitude 2 meters.",
    "batt_50": "Vehicle {n} battery 50 percent.", "batt_30": "Vehicle {n} battery 30 percent.", "w_time_left": "about", "w_min": "minutes left.",
    "param_saved": "Vehicle {n} settings saved.", "param_loading": "Vehicle {n}, loading settings.", "param_ready": "Vehicle {n} settings loaded.", "frame_applied": "Airframe applied. Restarting the vehicle.", "pf_go": "Vehicle {n} ready for takeoff.", "pf_caution": "Vehicle {n} has items to check.", "pf_nogo": "Caution. Vehicle {n} has items that block flight.", "esc_start": "ESC calibration started. Make sure all propellers are removed.", "esc_connect": "Connect the battery.", "esc_wait": "Battery connected. Wait until the tones end.", "esc_done": "ESC calibration complete. You can disconnect the battery.", "esc_unplug": "Disconnect the battery first, then start again.", "esc_fail": "Caution. ESC calibration failed.", "log_done": "Vehicle log download complete.", "log_fail": "Caution. Vehicle log download failed.", "param_fail": "Caution. Vehicle {n} settings not saved.",
    "orient_saved": "Orientation saved. Reboot the vehicle, then calibrate the compass and accelerometer again.",
    "rc_cal_begin_down": "Throttle all the way down. Power off the motors and remove the propellers. Press next when ready.",
    "rc_cal_begin_center": "Center all sticks. Power off the motors. Press next when ready.", "rc_cal_thr_up": "Throttle all the way up and hold.",
    "rc_cal_thr_down": "Throttle all the way down.", "rc_cal_yaw_left": "Yaw stick fully left.", "rc_cal_yaw_right": "Yaw stick fully right.",
    "rc_cal_roll_left": "Roll stick fully left.", "rc_cal_roll_right": "Roll stick fully right.", "rc_cal_pitch_down": "Pitch stick fully down.",
    "rc_cal_pitch_up": "Pitch stick fully up.", "rc_cal_pitch_center": "Pitch stick back to center.",
    "rc_cal_switches": "Move every switch and dial end to end, then press next.", "rc_cal_done": "Transmitter values captured. Press next to save.",
    "rc_cal_ok": "Good.", "sw_pos_1": "Switch position 1.", "sw_pos_2": "Switch position 2.", "sw_pos_3": "Switch position 3.", "sw_pos_4": "Switch position 4.",
    "sw_pos_5": "Switch position 5.", "sw_pos_6": "Switch position 6.", "sw_unassigned": "No mode assigned.", "sw_other": "Another mode.",
    "motor_assign_start": "Motor order check. Motors spin one at a time briefly. Click the motor that spun.", "motor_next": "Next motor.",
    "motor_assign_done": "Motor order check complete.", "motor_assign_cancel": "Motor order check cancelled.",
    "motor_test_on": "Motor test on. Make sure the propellers are removed.", "motor_test_off": "Motor test off.",
    "fw_plug": "Connect the vehicle by USB.", "fw_found": "Board found.", "fw_replug": "Waiting for the board to reconnect.",
    "fw_erase": "Erasing firmware. Do not unplug the cable.", "fw_half": "Halfway uploaded.", "fw_done": "Firmware update complete. The vehicle restarts.",
    "fw_fail": "Caution. Firmware update failed.", "fw_cancel": "Firmware update cancelled.",
    "prox_warn": "Caution. Vehicles close together.", "cal_mag_start": "Compass calibration started. Stay away from metal.", "cal_gyro_start": "Gyro calibration started. Keep the vehicle still.",
    "cal_acc_start": "Accelerometer calibration started.", "cal_level_start": "Level calibration started. Keep the vehicle level and still.",
    "cal_air_start": "Airspeed calibration started. Shield the sensor from wind.", "cal_air_blow": "Blow across the front of the sensor.",
    "cal_side_down": "Place the vehicle upright.", "cal_side_up": "Place the vehicle upside down.", "cal_side_left": "Left side down.",
    "cal_side_right": "Right side down.", "cal_side_front": "Nose down.", "cal_side_back": "Tail down.", "cal_hold": "Detected. Hold still.",
    "cal_rotate": "Detected. Rotate slowly one full turn.", "cal_side_done": "This side is done.", "cal_left_5": "Good. Five sides to go.", "cal_left_4": "Good. Four sides to go.", "cal_left_3": "Good. Three sides to go.", "cal_left_2": "Good. Two sides to go.", "cal_left_1": "Good. One side to go.", "cal_side_already": "That side is already done. Use another side.",
    "cal_done_mag": "Compass calibration complete. Reboot the vehicle.", "cal_done_gyro": "Gyro calibration complete.", "cal_done_acc": "Accelerometer calibration complete.",
    "cal_done_level": "Level calibration complete.", "cal_done_air": "Airspeed calibration complete.", "cal_fail": "Caution. Calibration failed. Try again.",
    "cal_cancel": "Calibration cancelled.", "tpl_ready": "Example mission ready.", "tpl_fail": "Caution. Example mission send failed.", "form_ready": "All vehicles in position. Formation ready to go.",
}
_MODE_EN = {"mode_manual": "Manual", "mode_stab": "Stabilize", "mode_acro": "Acro", "mode_althold": "Altitude hold", "mode_position": "Position",
            "mode_poshold": "Position hold", "mode_loiter": "Loiter", "mode_hold": "Hold", "mode_mission": "Mission", "mode_auto": "Auto",
            "mode_return": "Return", "mode_smartrtl": "Smart return", "mode_land": "Land", "mode_precland": "Precision land",
            "mode_offboard": "Offboard", "mode_guided": "Guided", "mode_brake": "Brake", "mode_takeoff": "Takeoff", "mode_follow": "Follow",
            "mode_orbit": "Orbit", "mode_sport": "Sport", "mode_drift": "Drift", "mode_autotune": "Autotune"}
for _k, _v in _MODE_EN.items():
    EN[_k] = "Vehicle {n} " + _v + " mode."


def en(pid, n=None):
    t = EN.get(pid, "")
    if n is None and pid.startswith("mode_"):
        t = t.replace("Warning. Vehicle {n} t", "Warning. T").replace("Vehicle {n} ", "")
        return t[:1].upper() + t[1:]
    if n is None:
        return t.replace(" {n}", "")
    return t.format(n=n)


def build():
    out = []
    for pid, gen, veh, lvl, grp in P:
        out.append({"id": pid, "file": f"{pid}.wav", "text": gen, "speak": speak(gen), "en": en(pid), "level": lvl, "group": grp})
        if veh:
            for n in range(1, VEH + 1):
                t = veh.format(n=n)
                out.append({"id": f"{pid}@{n}", "file": f"{pid}@{n}.wav", "text": t, "speak": speak(t), "en": en(pid, n), "level": lvl, "group": grp})
    return out


if __name__ == "__main__":
    data = build()
    json.dump({"version": 1, "language": "ko-KR", "phrases": data}, open(sys.argv[1] if len(sys.argv) > 1 else "phrases.json", "w"),
              ensure_ascii=False, indent=1)
    print(len(data), "clips")
