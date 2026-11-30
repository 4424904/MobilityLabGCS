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
    # system / vehicle state
    ("sys_start",       "모빌리티랩 비행 관제 시스템을 시작합니다.", None, 0, "general"),
    ("connected",       "기체가 연결되었습니다.", "{n}번 기체가 연결되었습니다.", 0, "general"),
    ("disconnected",    "기체 연결이 해제되었습니다.", "{n}번 기체 연결이 해제되었습니다.", 1, "general"),
    ("gps_ok",          "GPS 신호가 확보되었습니다.", "{n}번 기체, GPS 신호가 확보되었습니다.", 0, "general"),
    ("preflight_ok",    "비행 전 점검이 완료되었습니다.", None, 0, "general"),
    ("ready",           "비행 준비가 완료되었습니다.", None, 0, "general"),
    ("armed",           "기체가 시동되었습니다.", "{n}번 기체가 시동되었습니다.", 1, "general"),
    ("disarmed",        "기체 시동이 해제되었습니다.", "{n}번 기체, 시동이 해제되었습니다.", 0, "general"),
    # flight / mission
    ("takeoff",         "이륙을 시작합니다.", "{n}번 기체, 이륙을 시작합니다.", 1, "general"),
    ("takeoff_done",    "이륙이 완료되었습니다.", "{n}번 기체, 이륙이 완료되었습니다.", 0, "general"),
    ("mission_start",   "자동 비행 임무를 시작합니다.", "{n}번 기체, 자동 비행 임무를 시작합니다.", 1, "general"),
    ("wp_reached",      "경유점에 도달하였습니다.", "{n}번 기체, 경유점에 도달하였습니다.", 0, "general"),
    ("mission_done",    "비행 임무가 완료되었습니다.", "{n}번 기체, 비행 임무가 완료되었습니다.", 0, "general"),
    ("rtl",             "자동 복귀를 시작합니다.", "{n}번 기체, 자동 복귀를 시작합니다.", 1, "general"),
    ("land",            "착륙을 시작합니다.", "{n}번 기체, 착륙을 시작합니다.", 1, "general"),
    ("landed",          "착륙이 완료되었습니다.", "{n}번 기체, 착륙이 완료되었습니다.", 0, "general"),
    ("mode_manual",     "수동 비행 모드로 전환되었습니다.", "{n}번 기체, 수동 비행 모드로 전환되었습니다.", 1, "general"),
    ("mode_hold",       "위치 유지 모드로 전환되었습니다.", "{n}번 기체, 위치 유지 모드로 전환되었습니다.", 1, "general"),
    # ACACT
    ("acact_on",        "ACACT 시스템이 활성화되었습니다.", None, 0, "acact"),
    ("acact_off",       "ACACT 시스템이 비활성화되었습니다.", None, 1, "acact"),
    ("acact_risk",      "기체 간 충돌 위험이 감지되었습니다.", None, 3, "acact"),
    ("acact_avoid",     "자동 회피기동을 시작합니다.", "{n}번 기체, 자동 회피기동을 시작합니다.", 3, "acact"),
    ("acact_clear",     "안전 이격거리가 확보되었습니다.", None, 1, "acact"),
    ("acact_resume",    "회피기동을 마치고 기존 비행 임무로 복귀합니다.", "{n}번 기체, 회피기동을 마치고 기존 비행 임무로 복귀합니다.", 1, "acact"),
    ("operator_ctrl",   "운용자 제어 모드로 전환되었습니다.", "{n}번 기체, 운용자 제어 모드로 전환되었습니다.", 2, "acact"),
    # safety
    ("batt_low",        "주의. 배터리 잔량이 부족합니다.", "주의. {n}번 기체, 배터리 잔량이 부족합니다.", 2, "safety"),
    ("batt_crit",       "경고. 배터리 잔량이 위험 수준입니다.", "경고. {n}번 기체, 배터리 잔량이 위험 수준입니다.", 4, "safety"),
    ("link_lost",       "경고. 기체와의 통신이 두절되었습니다.", "경고. {n}번 기체와의 통신이 두절되었습니다.", 4, "safety"),
    ("link_back",       "기체와의 통신이 복구되었습니다.", "{n}번 기체와의 통신이 복구되었습니다.", 1, "safety"),
    ("gps_bad",         "경고. GPS 신호가 불안정합니다.", "경고. {n}번 기체, GPS 신호가 불안정합니다.", 4, "safety"),
    ("preflight_fail",  "경고. 비행 전 점검 조건을 충족하지 않습니다.", None, 3, "safety"),
    ("check_vehicle",   "경고. 기체 상태를 확인해 주십시오.", "경고. {n}번 기체 상태를 확인해 주십시오.", 3, "safety"),
    ("anomaly",         "경고. 비행 중 이상 상태가 감지되었습니다.", "경고. {n}번 기체, 비행 중 이상 상태가 감지되었습니다.", 4, "safety"),
    ("operator_needed", "운용자의 제어가 필요합니다.", None, 4, "safety"),
    ("collision_emerg", "경고. 기체 간 거리가 위험 수준입니다.", None, 4, "safety"),
    ("gps_degraded",    "주의. GPS 정확도가 낮습니다.", "주의. {n}번 기체, GPS 정확도가 낮습니다.", 1, "safety"),
    ("acact_off_flying", "주의. 다기체 비행 중 ACACT가 꺼져 있습니다.", None, 2, "safety"),
    # mission / program
    ("mission_saved",   "미션이 저장되었습니다.", None, 0, "general"),
    ("mission_loaded",  "미션을 불러왔습니다.", None, 0, "general"),
    ("upload_ok",       "미션 업로드가 완료되었습니다.", "{n}번 기체, 미션 업로드가 완료되었습니다.", 0, "general"),
    ("upload_fail",     "미션 업로드에 실패하였습니다.", "{n}번 기체, 미션 업로드에 실패하였습니다.", 3, "general"),
    ("mission_checked", "미션 검증이 완료되었습니다.", None, 0, "general"),
    ("demo_start",      "데모 비행을 시작합니다. 실제 기체가 아닙니다.", None, 0, "general"),
    ("demo_end",        "데모 비행이 종료되었습니다.", None, 0, "general"),
    ("record_saved",    "비행 기록이 저장되었습니다.", None, 0, "general"),
    ("report_created",  "시험 결과 보고서가 생성되었습니다.", None, 0, "general"),
    # prefix spoken before announcements while the built-in demo runs
    ("pre_demo",        "데모.", None, 0, "prefix"),
    ("test",            "음성 안내 시험입니다. 모빌리티랩 비행 관제 시스템입니다.", None, 0, "general"),
]


# how the TTS should read words it would otherwise spell oddly (display text keeps the original)
# vehicle numbers are read as Sino-Korean digits ("1번" → "일번"); a bare "1번" was read as "한번"
SPEAK = [("ACACT", "에이캑트"), ("GPS", "지피에스"),
         ("1번", "일번"), ("2번", "이번"), ("3번", "삼번"), ("4번", "사번")]


def speak(t):
    for a, b in SPEAK:
        t = t.replace(a, b)
    return t


# English text for the system voice when the UI is in English (packs stay Korean)
EN = {
    "sys_start": "MobilityLab flight control system started.", "connected": "Vehicle {n} connected.", "disconnected": "Vehicle {n} disconnected.",
    "gps_ok": "Vehicle {n} GPS fix acquired.", "preflight_ok": "Pre-flight check complete.", "ready": "Ready for flight.",
    "armed": "Vehicle {n} armed.", "disarmed": "Vehicle {n} disarmed.", "takeoff": "Vehicle {n} taking off.", "takeoff_done": "Vehicle {n} takeoff complete.",
    "mission_start": "Vehicle {n} starting mission.", "wp_reached": "Vehicle {n} waypoint reached.", "mission_done": "Vehicle {n} mission complete.",
    "rtl": "Vehicle {n} returning to launch.", "land": "Vehicle {n} landing.", "landed": "Vehicle {n} landed.", "mode_manual": "Vehicle {n} manual mode.",
    "mode_hold": "Vehicle {n} holding position.", "acact_on": "ACACT active.", "acact_off": "ACACT inactive.", "acact_risk": "Collision risk detected.",
    "acact_avoid": "Vehicle {n} avoidance manoeuvre.", "acact_clear": "Safe separation restored.", "acact_resume": "Vehicle {n} avoidance complete, resuming mission.",
    "operator_ctrl": "Vehicle {n} under operator control.", "batt_low": "Caution. Vehicle {n} battery low.", "batt_crit": "Warning. Vehicle {n} battery critical.",
    "link_lost": "Warning. Vehicle {n} link lost.", "link_back": "Vehicle {n} link restored.", "gps_bad": "Warning. Vehicle {n} GPS unstable.",
    "preflight_fail": "Warning. Pre-flight check not passed.", "check_vehicle": "Warning. Check vehicle {n}.", "anomaly": "Warning. Vehicle {n} abnormal state in flight.",
    "operator_needed": "Operator control required.", "collision_emerg": "Warning. Vehicles dangerously close.", "gps_degraded": "Caution. Vehicle {n} GPS accuracy low.",
    "acact_off_flying": "Caution. ACACT is off during multi-vehicle flight.", "mission_saved": "Mission saved.", "mission_loaded": "Mission loaded.",
    "upload_ok": "Vehicle {n} mission upload complete.", "upload_fail": "Vehicle {n} mission upload failed.", "mission_checked": "Mission check complete.",
    "demo_start": "Demo flight started. Not a real vehicle.", "demo_end": "Demo flight ended.", "record_saved": "Flight record saved.",
    "report_created": "Test report created.", "pre_demo": "Demo.", "test": "Voice guidance test. MobilityLab flight control system.",
}


def en(pid, n=None):
    t = EN.get(pid, "")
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
