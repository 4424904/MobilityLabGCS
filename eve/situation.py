"""상황 분석 — 텔레메트리 이력으로 추세·예측·비교를 계산합니다 (AI 없이도 동작, AI 에는 요약으로 전달).

- 배터리 소모율(%/분)과 20% 도달 예상 시간
- 풍속·통신·위성 추세 (1분 평균 vs 5분 전)
- 비행 단계 (지상/이륙/비행/착륙)
- 지난번 확인 시점 대비 변화
- 비행 가능 여부 판단 (권고)
"""
from __future__ import annotations

import time
from collections import deque


class SituationTracker:
    def __init__(self, keep_s: int = 1800):
        self.series: dict[int, deque] = {}
        self.keep_s = keep_s
        self.last_report: dict | None = None

    def record(self, snap: dict, now: float | None = None):
        now = now or time.time()
        for v in snap.get("vehicles", []):
            if v.get("stale"):
                continue
            d = self.series.setdefault(v["vid"], deque())
            d.append((now, v.get("battery_pct"), v.get("alt_m"), v.get("wind_ms"), v.get("link_pct"),
                      v.get("satellites"), bool(v.get("armed")), v.get("climb")))
            while d and now - d[0][0] > self.keep_s:
                d.popleft()

    def reset(self):
        self.series.clear()
        self.last_report = None

    @staticmethod
    def _slope(pts):
        """최소제곱 기울기 (단위/초)"""
        if len(pts) < 5:
            return None
        n = len(pts)
        mx = sum(p[0] for p in pts) / n
        my = sum(p[1] for p in pts) / n
        den = sum((p[0] - mx) ** 2 for p in pts)
        return None if den == 0 else sum((p[0] - mx) * (p[1] - my) for p in pts) / den

    def _window(self, vid, idx, frm, to, now):
        """frm 초 전 ~ to 초 전 구간의 (시각, 값)"""
        d = self.series.get(vid, ())
        return [(row[0], row[idx]) for row in d if now - frm <= row[0] <= now - to and row[idx] is not None]

    def analyze(self, snap: dict, now: float | None = None) -> dict:
        now = now or time.time()
        out = {"vehicles": {}, "flying": 0, "time": now}
        for v in snap.get("vehicles", []):
            vid, a = v["vid"], {}
            bat = self._window(vid, 1, 180, 0, now)
            sl = self._slope(bat)
            if sl is not None and v.get("armed"):
                rate = -sl * 60
                a["drain_pct_min"] = round(rate, 2)
                if rate > 0.05 and v.get("battery_pct") is not None:
                    a["min_to_20"] = round(max(0.0, (v["battery_pct"] - 20) / rate), 1)
            for name, idx in (("wind", 3), ("link", 4), ("sats", 5)):
                cur = [x[1] for x in self._window(vid, idx, 60, 0, now)]
                old = [x[1] for x in self._window(vid, idx, 330, 270, now)]
                if cur and old:
                    a[f"{name}_trend"] = round(sum(cur) / len(cur) - sum(old) / len(old), 1)
            climb = v.get("climb") or 0
            if v.get("stale"):
                a["phase"] = "수신 끊김"
            elif not v.get("armed"):
                a["phase"] = "지상"
            elif (v.get("alt_m") or 0) < 3 and climb > 0.5:
                a["phase"] = "이륙"
            elif climb < -0.8:
                a["phase"] = "하강·착륙"
            else:
                a["phase"] = "비행"
            if v.get("armed"):
                out["flying"] += 1
            out["vehicles"][vid] = a
        return out

    def summary(self, snap: dict, alerts: list, now: float | None = None) -> str:
        """AI·내장 대화용 한국어 상황 요약 (여러 정보를 종합)"""
        an = self.analyze(snap, now)
        if not snap.get("vehicles"):
            return "수신 중인 기체 없음."
        parts = []
        for v in snap["vehicles"]:
            a = an["vehicles"].get(v["vid"], {})
            s = f"{v['name']}: {a.get('phase', '-')}"
            if a.get("drain_pct_min") is not None:
                s += f", 배터리 분당 {a['drain_pct_min']}% 감소"
                if a.get("min_to_20") is not None:
                    s += f"(20%까지 {when(a['min_to_20'])})"
            if abs(a.get("wind_trend", 0)) >= 1.5:
                s += f", 풍속 5분 전보다 {a['wind_trend']:+.1f} m/s"
            if a.get("link_trend", 0) <= -10:
                s += f", 통신 품질 {a['link_trend']:+.0f}%p"
            if a.get("sats_trend", 0) <= -3:
                s += f", 위성 {a['sats_trend']:+.0f}개"
            parts.append(s)
        warn = [a for a in alerts if a.level == "warning"]
        cau = [a for a in alerts if a.level == "caution"]
        risk = "높음" if warn else ("주의" if cau else "낮음")
        return f"위험도 {risk} (경고 {len(warn)}, 주의 {len(cau)}). " + "; ".join(parts) + "."

    def mode(self, snap: dict, alerts: list) -> str:
        if any(a.level == "warning" for a in alerts):
            return "emergency"
        return "flight" if any(v.get("armed") and not v.get("stale") for v in snap.get("vehicles", [])) else "idle"

    def compare(self, snap: dict) -> str | None:
        """지난번 보고 시점과 비교해 달라진 점"""
        cur = {v["vid"]: v for v in snap.get("vehicles", [])}
        prev = self.last_report
        self.last_report = {"t": time.time(), "v": {k: dict(x) for k, x in cur.items()}}
        if not prev:
            return None
        mins = (time.time() - prev["t"]) / 60
        if mins < 0.3:
            return None
        diffs = []
        for vid, v in cur.items():
            p = prev["v"].get(vid)
            if not p:
                diffs.append(f"{v['name']}가 새로 연결됨")
                continue
            for k, label, unit, thr in (("battery_pct", "배터리", "%", 3), ("alt_m", "고도", "m", 5),
                                        ("wind_ms", "풍속", "m/s", 2), ("satellites", "위성", "개", 3)):
                if v.get(k) is not None and p.get(k) is not None and abs(v[k] - p[k]) >= thr:
                    diffs.append(f"{v['name']} {label} {v[k] - p[k]:+.0f}{unit}")
            if p.get("mode") != v.get("mode") and v.get("mode"):
                diffs.append(f"{v['name']} 모드 {p.get('mode')}→{v.get('mode')}")
        if not diffs:
            return f"{mins:.0f}분 전 확인했을 때와 큰 변화는 없습니다."
        return f"{mins:.0f}분 전과 비교하면 " + ", ".join(diffs[:5]) + "."


def assess(snap: dict, alerts: list, an: dict) -> tuple[str, str]:
    """'비행해도 돼?' → (판단, 이유). 판단: 'go' | 'caution' | 'no'"""
    reasons_no, reasons_c = [], []
    for a in alerts:
        (reasons_no if a.level == "warning" else reasons_c).append(a.text)
    for v in snap.get("vehicles", []):
        n = v["name"]
        if v.get("stale"):
            reasons_no.append(f"{n} 데이터 수신 끊김")
            continue
        if v.get("battery_pct") is not None and v["battery_pct"] < 40 and not v.get("armed"):
            reasons_no.append(f"{n} 배터리 {v['battery_pct']:.0f}%로 이륙에 부족")
        if v.get("gps_fix") is not None and v["gps_fix"] < 3:
            reasons_no.append(f"{n} GPS 3D 고정 안 됨")
        if v.get("ekf_ok") is False:
            reasons_no.append(f"{n} EKF 불량")
        if v.get("wind_ms") is not None and v["wind_ms"] >= 8:
            reasons_c.append(f"{n} 주변 풍속 {v['wind_ms']:.0f} m/s")
        a = an["vehicles"].get(v["vid"], {})
        if a.get("min_to_20") is not None and a["min_to_20"] < 5:
            reasons_no.append(f"{n} 배터리가 {when(a['min_to_20'])} 20%에 도달")
    if not snap.get("vehicles"):
        return "unknown", "수신 중인 기체 데이터가 없어 판단할 수 없습니다"
    if reasons_no:
        return "no", ", ".join(dict.fromkeys(reasons_no))
    if reasons_c:
        return "caution", ", ".join(dict.fromkeys(reasons_c))
    return "go", "배터리·GPS·통신·EKF 모두 기준 안에 있습니다"


def when(minutes: float) -> str:
    return "1분 안에" if minutes < 1 else f"약 {minutes:.0f}분 뒤"
