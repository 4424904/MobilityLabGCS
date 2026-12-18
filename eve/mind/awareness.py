"""상황 인식 — 시간·시스템·GCS/기체 상태를 종합하고, 지난 대화 이후 무엇이 바뀌었는지 알아냅니다.

- 모든 값에 출처 표시: [실측] 실제 기체 데이터 / [가상] 시험 시뮬레이터 / [추정] 계산으로 얻은 값(풍속 등)
  / [예측] 추세로 내다본 값(배터리 20% 도달 시각 등)
- 변화 감지: 직전 사용자 발화 시점의 상태와 지금을 비교 (경고 발생·해제, 비행 단계, 배터리·통신·위성 변화, 기체 연결·끊김)
- 개입 판단: 사용자가 말하는 중·이브가 말하는 중·방금 대화한 직후·이륙/착륙 같은 중요한 순간에는 안전 경고 외에는 먼저 말하지 않음
"""
from __future__ import annotations

import datetime as dt
import time

WEEK = "월화수목금토일"


def part_of_day(h: int) -> str:
    return ("새벽" if h < 6 else "아침" if h < 10 else "오전" if h < 12 else "점심 무렵" if h < 14 else
            "오후" if h < 18 else "저녁" if h < 21 else "밤")


class Awareness:
    def __init__(self):
        self.prev: dict | None = None        # 직전 사용자 발화 때의 상태
        self.session_t0 = time.time()
        self.turns = 0

    # ---------- 상태 요약 ----------
    @staticmethod
    def _vstate(snap: dict, alerts: list, an: dict) -> dict:
        vs = {}
        for v in snap.get("vehicles", []):
            a = an.get("vehicles", {}).get(v["vid"], {})
            vs[v["vid"]] = {"name": v.get("name"), "phase": a.get("phase"), "bat": v.get("battery_pct"),
                            "link": v.get("link_pct"), "sats": v.get("satellites"), "stale": bool(v.get("stale")),
                            "mode": v.get("mode")}
        return {"t": time.time(), "origin": snap.get("origin"), "v": vs,
                "alerts": {getattr(a, "key", a.text): (a.level, a.text) for a in alerts}}

    def changes(self, cur: dict, prev: dict | None) -> list[str]:
        if not prev:
            return []
        out = []
        for k, (lv, txt) in cur["alerts"].items():
            if k not in prev["alerts"]:
                out.append(f"새 {'경고' if lv == 'warning' else '주의'}: {txt}")
        for k, (lv, txt) in prev["alerts"].items():
            if k not in cur["alerts"]:
                out.append(f"해제됨: {txt}")
        for vid, v in cur["v"].items():
            p = prev["v"].get(vid)
            if not p:
                out.append(f"{v['name']} 새로 연결")
                continue
            if v["stale"] and not p["stale"]:
                out.append(f"{v['name']} 수신 끊김")
            if p["phase"] and v["phase"] and p["phase"] != v["phase"]:
                out.append(f"{v['name']} {p['phase']}→{v['phase']}")
            if v["bat"] is not None and p["bat"] is not None and p["bat"] - v["bat"] >= 3:
                out.append(f"{v['name']} 배터리 {p['bat']:.0f}→{v['bat']:.0f}%")
            if v["link"] is not None and p["link"] is not None and abs(v["link"] - p["link"]) >= 15:
                out.append(f"{v['name']} 통신 {p['link']:.0f}→{v['link']:.0f}%")
            if v["sats"] is not None and p["sats"] is not None and abs(v["sats"] - p["sats"]) >= 3:
                out.append(f"{v['name']} 위성 {p['sats']}→{v['sats']}개")
        for vid, p in prev["v"].items():
            if vid not in cur["v"]:
                out.append(f"{p['name']} 연결 사라짐")
        if prev.get("origin") != cur.get("origin"):
            out.append(f"데이터 출처 {prev.get('origin')}→{cur.get('origin')}")
        return out

    def turn(self, snap: dict, alerts: list, an: dict) -> list[str]:
        """사용자 발화마다 호출: 지난 발화 이후 변화 목록을 돌려주고 기준점을 갱신"""
        cur = self._vstate(snap, alerts, an)
        ch = self.changes(cur, self.prev)
        gap = cur["t"] - self.prev["t"] if self.prev else 0
        self.prev = cur
        self.turns += 1
        return ch if gap >= 20 or any(c.startswith(("새 경고", "새 주의", "해제됨")) for c in ch) else []

    # ---------- AI 에 넘기는 상황 문맥 ----------
    def context_lines(self, eve, snap: dict, alerts: list, an: dict, changes: list[str], system: bool = False,
                      data: bool = True) -> str:
        """짧게 (토큰 수 = 첫 응답 시간): 시각·데이터 출처·변화. 시스템 정보는 물었을 때만"""
        now = dt.datetime.now()
        lines = [f"[지금] {now:%m/%d}({WEEK[now.weekday()]}) {now:%H:%M} {part_of_day(now.hour)}, 실행 {(time.time() - self.session_t0) / 60:.0f}분째"]
        if system:
            try:
                e = eve.engine_names()
                lines.append(f"[이브 시스템] 대화 엔진 {e.get('llm')}, 음성 {e.get('tts') or '-'}, 마이크 {eve.settings.get('mic', 'mode')}")
            except Exception:  # noqa: BLE001
                pass
        src = snap.get("origin")
        if not data:
            src = None          # v0.14 일상·장난에는 데이터 출처 안내를 넣지 않음 (작은 모델이 '가상 데이터'를 끼워 넣는 문제·토큰 절약)
        if src is None:
            pass
        elif src == "SIM":
            lines.append("[데이터] 가상(시험 시뮬레이터) — 답할 때 '가상 데이터'라고 밝힐 것. 풍속은 추정, 도달 시각은 예상치")
        elif snap.get("vehicles") and data:
            lines.append("[데이터] 실측. 풍속은 추정, 도달 시각은 예상치라고 밝힐 것")
        if changes:
            lines.append("[지난 대화 이후 변화] " + "; ".join(changes[:5]) + " — 관련 있으면 먼저 짧게 언급")
        return "\n".join(lines)

    # ---------- 개입 판단 ----------
    @staticmethod
    def busy(eve, alerts: list, an: dict) -> tuple[bool, str]:
        """지금 이브가 먼저 말을 걸어도 되는지. (바쁨?, 이유)"""
        now = time.time()
        try:
            if eve.mic and (getattr(eve.mic, "in_speech", False) or getattr(eve.mic, "manual_active", False)):
                return True, "사용자가 말하는 중"
            if eve.out.playing or eve.out.q:
                return True, "이브가 말하는 중"
        except Exception:  # noqa: BLE001
            pass
        if now - getattr(eve.brain, "last_user_t", 0) < 25:
            return True, "방금 대화함"
        if eve.state in ("analyzing", "speaking", "listening"):
            return True, f"상태 {eve.state}"
        for a in an.get("vehicles", {}).values():
            if a.get("phase") in ("이륙", "하강·착륙"):
                return True, "이륙·착륙 중"
        return False, ""
