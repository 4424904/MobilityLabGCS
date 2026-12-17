"""엔지니어 판단 지원 — 원인 후보·점검 순서·위험도, 업무 우선순위.

AI 가 그럴듯한 원인을 지어내지 않도록, 원인 후보와 점검 방법은 이 표(현장 경험 기반 일반 지식)에서만 꺼내고
지금 데이터로 뒷받침되는 후보를 위로 올립니다. 결과는 '이브의 계산 결론'으로 AI 에 전달되어 말만 다듬어집니다.
"""
from __future__ import annotations

import re
import time

# 경고 규칙 → (원인 후보, 점검 방법)
CAUSES = {
    "battery_critical": ([("비행 시간이 계획보다 길어짐", lambda v: True), ("강풍·고하중으로 소모 증가", lambda v: (v.get("wind_ms") or 0) >= 6),
                          ("배터리 노화·셀 불균형", lambda v: True)],
                         "즉시 복귀·착륙 판단, 착륙 후 셀 전압 편차와 충전 사이클 확인"),
    "battery_low": ([("임무 시간 대비 용량 부족", lambda v: True), ("바람에 맞서 비행하며 소모 증가", lambda v: (v.get("wind_ms") or 0) >= 6),
                     ("저온으로 용량 감소", lambda v: False)],
                    "남은 임무 거리와 복귀 거리 비교, 복귀 여유(보통 30%) 확인"),
    "gps_poor": ([("건물·나무 등 하늘 가림", lambda v: True), ("주변 전파 간섭(통신 장비·고압선)", lambda v: True),
                  ("GPS 안테나 위치·케이블 문제", lambda v: False)],
                 "개활지에서 위성 수 회복 여부 확인, 안테나 주변 전자기기 배치 점검"),
    "gps_hdop": ([("위성 배치가 한쪽으로 몰림(일시적)", lambda v: True), ("하늘 가림", lambda v: True)],
                 "몇 분 대기 후 HDOP 재확인, 이륙 전이면 개활지로 이동"),
    "ekf_bad": ([("GPS 품질 저하와 겹침", lambda v: (v.get("satellites") or 99) < 8 or (v.get("hdop") or 0) > 2),
                 ("컴퍼스 간섭·자기장 이상", lambda v: True), ("진동으로 IMU 값 흔들림", lambda v: abs(v.get("roll") or 0) > 15)],
                "위치 유지 모드 전환 검토, 착륙 후 컴퍼스 보정·진동 로그(IMU) 확인"),
    "link_weak": ([("거리가 멀어짐", lambda v: (v.get("home_dist_m") or 0) > 300), ("안테나 방향·가림", lambda v: True),
                   ("주변 전파 간섭", lambda v: True)],
                  "기체를 가까이·높이 이동, 지상 안테나 방향 조정, 링크 손실 시 페일세이프(RTL) 설정 확인"),
    "wind_high": ([("돌풍·기상 변화", lambda v: True), ("고도가 높아 바람이 강함", lambda v: (v.get("alt_m") or 0) > 50)],
                  "고도를 낮추거나 임무 중단 검토, 기상 정보로 돌풍 예보 확인"),
    "attitude_large": ([("강풍 보상", lambda v: (v.get("wind_ms") or 0) >= 8), ("기체 불균형·모터 이상", lambda v: True),
                        ("공격적인 조종 입력", lambda v: True)],
                       "자세가 계속 크면 즉시 착륙 검토, 착륙 후 모터·프로펠러·무게중심 점검"),
    "data_stale": ([("통신 두절", lambda v: True), ("GCS 연결 끊김", lambda v: True), ("기체 전원 이상", lambda v: False)],
                   "GCS 연결 상태부터 확인, 링크가 살아 있으면 텔레메트리 스트림 설정 확인"),
    "home_far": ([("임무 경로가 길게 설정됨", lambda v: True), ("바람에 밀림", lambda v: (v.get("wind_ms") or 0) >= 6)],
                 "복귀에 필요한 배터리 여유 계산, 통신 범위 확인"),
    "separation": ([("두 기체 경로 교차", lambda v: True), ("위치 오차(GPS) 누적", lambda v: (v.get("hdop") or 0) > 1.5)],
                   "한 기체 고도 분리 또는 대기, 임무 경로 간격 재설정"),
    "alt_ceiling": ([("고도 설정 오류", lambda v: True), ("상승 기류", lambda v: True)],
                    "임무 고도와 운용 한계 비교, 지오펜스 설정 확인"),
}
RISK = {"warning": "높음", "caution": "보통", "info": "낮음"}


def diagnose(q: str, snap: dict, active: list, pick=None) -> str | None:
    """'왜 경고야?', '원인이 뭐야?' → 활성 경고별 원인 후보(데이터 근거 있는 것 먼저)·점검 순서·위험도. 경고가 없으면 None"""
    if not active:
        return None
    vs = {v["vid"]: v for v in snap.get("vehicles", [])}
    out = []
    for a in sorted(active, key=lambda x: {"warning": 0, "caution": 1}.get(x.level, 2))[:3]:
        c = CAUSES.get(a.rule_id)
        if not c:
            continue
        v = vs.get((a.vids or [None])[0], {}) if a.vids else (pick or {})
        cands, check = c
        scored = sorted(cands, key=lambda x: not x[1](v))
        names = [f"{n}{'(지금 데이터로 뒷받침됨)' if f(v) and n != scored[-1][0] else ''}" for n, f in scored]
        out.append(f"{a.text} — 위험도는 {RISK.get(a.level, '보통')}이에요. 원인 후보는 {', '.join(names[:3])}이고, 점검은 {check} 순서로 하세요")
    if not out:
        return None
    src = "가상 데이터 기준이에요. " if snap.get("origin") == "SIM" else ""
    return src + ". ".join(out) + ". 원인은 후보일 뿐이라 로그와 현장 확인 전에는 단정할 수 없어요."


def priorities(work, goals) -> str:
    """'뭐부터 할까?' → 마감 지난 일 > 오늘 마감 > 목표와 관련된 일 > 멈춘 작업 > 나머지 (이유와 함께)"""
    if not work:
        return ""
    td = work.todos.today()
    gtxt = " ".join(g["text"] for g in goals.current(3)) if goals else ""
    ranked = []
    for t in td["overdue"]:
        ranked.append((0, t["text"], "마감 지남"))
    for t in td["today"]:
        ranked.append((1, t["text"], f"오늘 {time.strftime('%H:%M', time.localtime(t['due']))} 마감"))
    for t in work.todos.list("open"):
        if t in td["overdue"] or t in td["today"]:
            continue
        rel = any(w in gtxt for w in re.findall(r"[가-힣A-Za-z0-9]{2,}", t["text"]))
        ranked.append((2 if rel else 4, t["text"], "이번 목표와 관련" if rel else ("마감 " + time.strftime('%m/%d', time.localtime(t["due"])) if t["due"] else "마감 없음")))
    for j in work.store.unfinished()[-2:]:
        if not any(t == f"멈춘 작업 '{j.title}'" for _, t, _ in ranked):
            ranked.append((3, f"멈춘 작업 '{j.title}'", "중간에 멈춤"))
    if not ranked:
        return "남은 할 일이나 멈춘 작업이 없어요."
    ranked.sort(key=lambda x: x[0])
    return "이 순서를 권해요. " + ", ".join(f"{i + 1}번 {t}({why})" for i, (_, t, why) in enumerate(ranked[:4])) + \
        (f", 그 밖에 {len(ranked) - 4}개" if len(ranked) > 4 else "") + "."
