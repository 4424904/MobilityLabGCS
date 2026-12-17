"""엔지니어 판단 지원 — 원인 후보·점검 순서·위험도, 업무 우선순위.

AI 가 그럴듯한 원인을 지어내지 않도록, 원인 후보와 점검 방법은 이 표(현장 경험 기반 일반 지식)에서만 꺼내고
지금 데이터로 뒷받침되는 후보를 위로 올립니다. 결과는 '이브의 계산 결론'으로 AI 에 전달되어 말만 다듬어집니다.
"""
from __future__ import annotations

import re
import time

# v0.11 원인 후보 표 — 후보마다 '근거 함수'와 '필요한 데이터'를 함께 둠.
# 근거 함수는 실제 관측값이 있고 기준을 넘을 때만 근거 문장을 돌려줌(None = 뒷받침 안 됨).
# 필요한 데이터가 지금 텔레메트리에 없으면 그 후보는 '일반적인 후보(데이터로 확인 불가)'로만 표시 — 참으로 처리하지 않음.
def _f(v, k):
    x = v.get(k)
    return None if x is None else x


def _wind(v, L):
    w = _f(v, "wind_ms")
    return f"추정 풍속 {w:.1f}m/s, 주의 기준 {L['wind_caution_ms']:g}m/s 이상" if w is not None and w >= L["wind_caution_ms"] else None


def _gps_weak(v, L):
    sats, hd = _f(v, "satellites"), _f(v, "hdop")
    if sats is not None and sats < L["gps_min_sats"]:
        return f"위성 {sats}개, 기준 {L['gps_min_sats']:g}개 미만"
    if hd is not None and hd > L["hdop_max"]:
        return f"HDOP {hd:.1f}, 기준 {L['hdop_max']:g} 초과"
    return None


def _att(v, L):
    # v0.12: 고정 15° 대신 기체별 자세각 기준(attitude_max_deg)의 절반 이상일 때만 '함께 나타난 신호'로 봄
    r, p = _f(v, "roll"), _f(v, "pitch")
    m = max(abs(r or 0), abs(p or 0)) if (r is not None or p is not None) else None
    th = L.get("attitude_max_deg", 30) * 0.5
    return f"자세각 최대 {m:.0f}°, 자세각 주의 기준의 절반({th:g}°) 이상" if m is not None and m >= th else None


def _far(v, L):
    # v0.12: 고정 300m 대신 기체별 거리 기준(home_max_m)의 60% 이상
    d = _f(v, "home_dist_m")
    th = L.get("home_max_m", 500) * 0.6
    return f"이륙 지점에서 {d:.0f}m, 거리 기준의 60%({th:.0f}m) 이상" if d is not None and d >= th else None


def _alt(v, L):
    # v0.12: 고정 50m 대신 허가 고도(alt_max_m)의 절반 이상 — 높을수록 바람이 강해지는 경향(상관)일 뿐 원인 증거는 아님
    a = _f(v, "alt_m")
    th = L.get("alt_max_m", 120) * 0.5
    return f"고도 {a:.0f}m, 허가 고도의 절반({th:g}m) 이상" if a is not None and a >= th else None


def _link_low(v, L):
    k = _f(v, "link_pct")
    return f"통신 품질 {k:.0f}%, 기준 {L['link_min_pct']:g}% 미만" if k is not None and k < L["link_min_pct"] else None


# 후보: (이름, 근거 함수 | None, 필요한 데이터(없으면 확인 불가) )
CAUSES = {
    "battery_critical": ([("강풍·고하중으로 소모 증가", _wind, ["wind_ms"]),
                          ("비행 시간이 계획보다 길어짐", None, ["임무 계획 시간"]),
                          ("배터리 노화·셀 불균형", None, ["셀별 전압", "충전 사이클"])],
                         ["즉시 복귀·착륙 판단", "착륙 후 셀 전압 편차와 충전 사이클 확인"]),
    "battery_low": ([("바람에 맞서 비행하며 소모 증가", _wind, ["wind_ms"]),
                     ("임무 시간 대비 용량 부족", None, ["임무 계획 시간", "배터리 용량"]),
                     ("저온으로 용량 감소", None, ["배터리 온도"])],
                    [f"남은 임무 거리와 복귀 거리 비교", "복귀 여유 배터리 확인"]),
    "gps_poor": ([("건물·나무 등 하늘 가림", None, ["주변 지형·장애물"]),
                  ("주변 전파 간섭(통신 장비·고압선)", None, ["주변 전파 환경"]),
                  ("GPS 안테나 위치·케이블 문제", None, ["안테나 장착 상태"])],
                 ["개활지에서 위성 수 회복 여부 확인", "안테나 주변 전자기기 배치 점검"]),
    "gps_hdop": ([("위성 배치가 한쪽으로 몰림·하늘 가림", None, ["위성 배치(스카이 플롯)", "주변 지형·장애물"]),
                  ("주변 전파 간섭", None, ["주변 전파 환경"])],
                 ["몇 분 대기 후 HDOP 재확인", "이륙 전이면 개활지로 이동"]),
    "ekf_bad": ([("GPS 품질 저하와 겹침", _gps_weak, ["satellites", "hdop"]),
                 ("진동·기동으로 IMU 값 흔들림", _att, ["roll", "pitch"]),
                 ("컴퍼스 간섭·자기장 이상", None, ["자력계 값(EKF 혁신값)"])],
                ["위치 유지 모드 전환 검토", "착륙 후 컴퍼스 보정·진동 로그(IMU) 확인"]),
    "link_weak": ([("거리가 멀어짐", _far, ["home_dist_m"]),
                   ("안테나 방향·가림", None, ["지상 안테나 방향"]),
                   ("주변 전파 간섭", None, ["주변 전파 환경"])],
                  ["기체를 가까이·높이 이동", "지상 안테나 방향 조정", "링크 손실 페일세이프 설정 확인"]),
    "wind_high": ([("고도가 높아 바람이 강함", _alt, ["alt_m"]),
                   ("돌풍·기상 변화", None, ["기상 정보"])],
                  ["고도를 낮추거나 임무 중단 검토", "기상 정보로 돌풍 예보 확인"]),
    "attitude_large": ([("강풍 보상", _wind, ["wind_ms"]),
                        ("기체 불균형·모터 이상", None, ["모터 출력·진동 로그"]),
                        ("공격적인 조종 입력", None, ["조종 입력 로그"])],
                       ["자세가 계속 크면 즉시 착륙 검토", "착륙 후 모터·프로펠러·무게중심 점검"]),
    "data_stale": ([("통신 두절", _link_low, ["link_pct"]),
                    ("GCS 연결 끊김", None, ["GCS 연결 상태"]),
                    ("기체 전원 이상", None, ["기체 전원 상태"])],
                   ["GCS 연결 상태부터 확인", "링크가 살아 있으면 텔레메트리 스트림 설정 확인"]),
    "home_far": ([("바람에 밀림", _wind, ["wind_ms"]),
                  ("임무 경로가 길게 설정됨", None, ["임무 경로"])],
                 ["복귀에 필요한 배터리 여유 계산", "통신 범위 확인"]),
    "separation": ([("위치 오차(GPS) 누적", _gps_weak, ["satellites", "hdop"]),
                    ("두 기체 경로 교차", None, ["임무 경로"])],
                   ["한 기체 고도 분리 또는 대기", "임무 경로 간격 재설정"]),
    "alt_ceiling": ([("고도 설정 오류", None, ["임무 고도 설정"]),
                     ("상승 기류", None, ["기상 정보"])],
                    ["임무 고도와 허가 고도 비교", "지오펜스 설정 확인"]),
}
RISK = {"warning": "높음", "caution": "보통", "info": "낮음"}
OBS = [("battery_pct", "배터리 {:.0f}%"), ("battery_v", "전압 {:.1f}V"), ("wind_ms", "추정 풍속 {:.1f}m/s"),
       ("satellites", "위성 {}개"), ("hdop", "HDOP {:.1f}"), ("link_pct", "통신 품질 {:.0f}%"), ("alt_m", "고도 {:.0f}m"),
       ("home_dist_m", "이륙 지점 거리 {:.0f}m")]
RELEVANT = {"battery_critical": ["battery_pct", "battery_v", "wind_ms", "alt_m", "home_dist_m"],
            "battery_low": ["battery_pct", "battery_v", "wind_ms", "home_dist_m"],
            "gps_poor": ["satellites", "hdop"], "gps_hdop": ["satellites", "hdop"],
            "ekf_bad": ["satellites", "hdop"], "link_weak": ["link_pct", "home_dist_m", "alt_m"],
            "wind_high": ["wind_ms", "alt_m"], "attitude_large": ["wind_ms"], "data_stale": ["link_pct"],
            "home_far": ["home_dist_m", "battery_pct", "wind_ms"], "separation": ["hdop"], "alt_ceiling": ["alt_m"]}


def analyze(a, v: dict, L: dict) -> dict | None:
    """경고 하나 → {관측값, 함께 나타난 신호(상관), 일반 원인 후보, 해당하지 않는 후보, 확인된 원인(없음), 추가 확인 항목}
    v0.12: 한 기체의 값만 씀(다른 기체 값 혼용 없음), 오래된 값은 판단에서 빼고 표시, 가상/실기체 구분 표시"""
    c = CAUSES.get(a.rule_id)
    if not c:
        return None
    cands, checks = c
    age = v.get("age_s")
    stale = bool(v.get("stale")) or (age is not None and age > 10)
    observed = []
    for k, f in OBS:
        if k in RELEVANT.get(a.rule_id, []) and v.get(k) is not None:
            try:
                observed.append(f.format(v[k]))
            except (TypeError, ValueError):
                pass
    supported, general, need = [], [], []
    for name, fn, needs in cands:
        tele = [n for n in needs if n in ("wind_ms", "satellites", "hdop", "roll", "pitch", "alt_m", "home_dist_m", "link_pct")]
        have = [n for n in tele if v.get(n) is not None]
        if stale and have:
            general.append({"cause": name, "why": "데이터가 오래돼 판단에서 뺌"})
            continue
        ev = fn(v, L) if fn and have else None
        if ev:
            supported.append({"cause": name, "evidence": ev})
        elif fn and have:
            general.append({"cause": name, "why": "지금 데이터로는 해당하지 않음"})
        else:
            missing = [n for n in needs if v.get(n) is None]
            general.append({"cause": name, "why": "지금 데이터로는 확인할 수 없음"})
            need += [m for m in missing if not m.isascii()]
    src = "가상 데이터" if v.get("origin") == "SIM" else ("실기체 데이터" if v.get("origin") else "데이터 출처 미상")
    who = v.get("name") or (f"{v['vid']}번 기체" if v.get("vid") is not None else "기체 미지정")
    if stale:
        checks = [f"{who} 데이터가 {age or 0:.0f}초 전 값 — 연결 상태부터 확인"] + checks
    return {"alert": a.text, "level": a.level, "risk": RISK.get(a.level, "보통"), "vehicle": who, "source": src,
            "stale": stale, "age_s": age, "observed": observed, "supported": supported, "general": general,
            "confirmed": None, "checks": checks + [f"{n} 확인" for n in dict.fromkeys(need)]}


def diagnose_struct(snap: dict, active: list, pick=None, limits=None) -> list[dict]:
    vs = {v["vid"]: v for v in snap.get("vehicles", [])}
    out = []
    for a in sorted(active, key=lambda x: {"warning": 0, "caution": 1}.get(x.level, 2))[:3]:
        v = vs.get((a.vids or [None])[0], {}) if a.vids else (pick or {})
        if limits:
            L = limits.for_vehicle(v.get("vid"), v.get("name") or "")
        else:
            from ..limits import defaults
            L = defaults()
        r = analyze(a, v, L)
        if r:
            out.append(r)
    return out


def diagnose(q: str, snap: dict, active: list, pick=None, limits=None) -> str | None:
    """'왜 경고야?' → 경고마다: 관측값 / 함께 나타난 신호(상관 — 원인 증거 아님) / 일반 원인 후보 / 해당하지 않는 후보 /
    확인된 원인(로그·현장 확인 전에는 없음) / 추가 확인. 경고가 없으면 None. 원인을 확정하거나 비행 안전을 보증하지 않음."""
    rs = diagnose_struct(snap, active, pick, limits)
    if not rs:
        return None
    out = []
    for r in rs:
        bits = [f"[{r['source']}·{r['vehicle']}] {r['alert']} — 위험도 {r['risk']}"]
        if r["observed"]:
            bits.append("관측값: " + ", ".join(r["observed"]) + (f" ({r['age_s']:.0f}초 전 값)" if r["stale"] and r["age_s"] else ""))
        if r["supported"]:
            bits.append("함께 나타난 신호(상관일 뿐 원인 증거는 아님): " + "; ".join(f"{x['cause']} — {x['evidence']}" for x in r["supported"]))
        else:
            bits.append("지금 데이터에서 함께 나타난 신호는 없음")
        gen = [x["cause"] for x in r["general"] if x["why"] in ("지금 데이터로는 확인할 수 없음", "데이터가 오래돼 판단에서 뺌")]
        if gen:
            bits.append("데이터로 확인할 수 없는 일반 원인 후보: " + ", ".join(gen))
        no = [x["cause"] for x in r["general"] if x["why"] == "지금 데이터로는 해당하지 않음"]
        if no:
            bits.append("지금 데이터로는 해당하지 않는 후보: " + ", ".join(no))
        bits.append("확인된 원인: 아직 없음(로그·현장 점검으로만 확정)")
        bits.append("추가로 확인할 것: " + ", ".join(r["checks"][:4]))
        out.append(". ".join(bits))
    return " / ".join(out) + ". 이 분석은 원인을 단정하지 않고, 비행 안전을 보증하지도 않아요."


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
