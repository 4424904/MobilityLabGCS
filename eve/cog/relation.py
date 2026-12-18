"""관계 모델 (Relationship Engine) — 함께 일한 경험에서 사용자의 업무 방식과 대화 취향을 파악.

- 친밀도(familiarity 0~1): 대화한 날 수·대화 수·긍정 반응으로 천천히 오르고, 오래 안 보면 조금 내려감. 상한 0.85
  → 말투가 '예의 바른 처음' → '익숙한 동료' → '오래 함께 일한 동료' 로 자연스럽게 바뀜 (호칭·존댓말 기준선은 설정을 따름)
- 업무 스타일: 주로 일하는 시간대, 자주 다루는 주제(기체·문서·할 일·시스템 등), 질문 방식(짧게 묻는지)
- 설명 취향: v0.7 Adapter 의 길이·유머·격식 보정 + 기술 설명 깊이(숫자·근거를 먼저 원하는지)
- 업무/일상 구분: 이번 턴이 업무인지 일상인지 판단해 말투 전환
- 의존 방지: '너밖에 없어' 같은 말에는 고마움을 받되 사람과의 관계를 대신하지 않도록 응답 지침을 붙임.
  친밀도가 높아도 애정 표현·독점적 관계 표현은 하지 않음
저장: memory.db meta 'cog.relation'
"""
from __future__ import annotations

import datetime as dt
import json
import re
import time

TOPICS = {"기체": r"(기체|배터리|비행|드론|gps|위성|통신|바람|착륙|이륙|복귀|헬기|trx|x500)",
          "문서": r"(문서|보고서|파일|엑셀|pdf|요약|초안|회의록|자료)",
          "할 일": r"(할\s*일|일정|마감|브리핑|회의|출장)",
          "시스템": r"(pc|컴퓨터|cpu|메모리|프로그램|설치|엔진|모델)",
          "일상": r"(피곤|점심|커피|주말|날씨|기분|졸려|퇴근|밥)"}
DEPEND = re.compile(r"(너\s*밖에\s*없|너만\s*있으면|너랑만|사람보다\s*네가|친구\s*(없|대신)|너\s*없으면\s*안)")
WORKY = re.compile(r"(기체|비행|배터리|보고서|문서|파일|작업|업무|일정|회의|점검|시험|데이터|분석|요약|프로젝트|과제)")


class Relation:
    def __init__(self, memory, adapter):
        self.memory = memory
        self.adapter = adapter
        self.d = self._load()

    def _load(self) -> dict:
        try:
            d = json.loads(self.memory.meta_get("cog.relation", "{}") or "{}")
        except ValueError:
            d = {}
        d.setdefault("fam", 0.1)
        d.setdefault("days", [])
        d.setdefault("hours", {})
        d.setdefault("topics", {})
        d.setdefault("short_q", 0)
        d.setdefault("long_q", 0)
        d.setdefault("data_first", 0)
        d.setdefault("positive", 0)
        d.setdefault("last", 0.0)
        return d

    def save(self):
        self.d["days"] = self.d["days"][-60:]
        self.memory.meta_set("cog.relation", json.dumps(self.d, ensure_ascii=False))

    def reset(self):
        self.d = {}
        self.d = self._load()
        self.save()

    # ---------- 관찰 ----------
    def observe(self, q: str, read) -> dict:
        now = time.time()
        d = self.d
        today = time.strftime("%Y-%m-%d")
        new_day = today not in d["days"]
        if new_day:
            d["days"].append(today)
        gap_days = (now - d["last"]) / 86400 if d["last"] else 0
        if gap_days > 14:                                   # 오래 안 보면 조금 서먹해짐
            d["fam"] = max(0.1, d["fam"] - min(0.1, gap_days / 300))
        # 친밀도: 새로운 날 +0.02, 대화 한 번 +0.002, 긍정 반응 +0.01 (상한 0.85)
        gain = (0.02 if new_day else 0) + 0.002 + (0.01 if getattr(read, "act", "") in ("thanks", "praise") else 0)
        d["fam"] = min(0.85, d["fam"] + gain * (1 - d["fam"]))
        h = str(dt.datetime.now().hour)
        d["hours"][h] = d["hours"].get(h, 0) + 1
        low = q.lower()
        for name, pat in TOPICS.items():
            if re.search(pat, low):
                d["topics"][name] = d["topics"].get(name, 0) + 1
        if len(q) <= 12:
            d["short_q"] += 1
        elif len(q) >= 40:
            d["long_q"] += 1
        if re.search(r"(수치|숫자|근거|데이터로|정확히|몇\s*(%|퍼센트))", q):
            d["data_first"] += 1
        if getattr(read, "act", "") in ("thanks", "praise"):
            d["positive"] += 1
        d["last"] = now
        self.save()
        return {"new_day": new_day, "gap_days": gap_days, "dependency": bool(DEPEND.search(q)),
                "work": bool(WORKY.search(low)) or getattr(read, "act", "") == "data_question"}

    # ---------- 해석 ----------
    @property
    def familiarity(self) -> float:
        return self.d["fam"]

    def stage(self) -> str:
        f = self.d["fam"]
        return "new" if f < 0.25 else ("familiar" if f < 0.6 else "close")

    def work_hours(self) -> str:
        hs = self.d["hours"]
        if sum(hs.values()) < 20:
            return ""
        top = sorted(hs.items(), key=lambda x: -x[1])[:3]
        return ", ".join(f"{h}시" for h, _ in sorted(top, key=lambda x: int(x[0])))

    def top_topics(self, n=3) -> list[str]:
        return [k for k, _ in sorted(self.d["topics"].items(), key=lambda x: -x[1])[:n] if self.d["topics"].get(k, 0) >= 3]

    def style_traits(self) -> list[str]:
        d = self.d
        out = []
        tot = d["short_q"] + d["long_q"]
        if tot >= 15 and d["short_q"] / max(1, tot) > 0.7:
            out.append("짧게 묻는 편 — 짧은 말의 의도를 앞 대화에서 이어 해석할 것")
        if d["data_first"] >= 3:
            out.append("수치·근거를 먼저 원하는 편")
        a = self.adapter.describe() if self.adapter else ""
        if a:
            out.append(a)
        return out

    def prompt_block(self) -> str:
        """시스템 프롬프트(잘 안 바뀌는 부분)에 들어가는 관계 정보 — 말투 습관은 다른 줄에 있으므로 단계·주제만"""
        st = {"new": "아직 함께한 시간이 짧다 — 예의 바르고 담백하게",
              "familiar": "몇 번 함께 일한 동료 — 자연스럽고 편하게, 불필요한 격식은 줄임",
              "close": "오래 함께 일한 동료 — 앞 대화를 전제로 짧게, 가끔 가벼운 농담도 통함. 선은 지킴"}[self.stage()]
        tt = self.top_topics()
        wh = self.work_hours()
        return (f"[관계] {st}." + (f" 자주 함께 다룬 일(대화 빈도로 본 추정): {', '.join(tt)}." if tt else "")
                + (f" 주로 대화하는 시간: {wh}." if wh else "") + " 친밀해져도 애정·독점적 관계 표현은 하지 않는다.")

    def turn_note(self, obs: dict) -> str:
        notes = []
        if obs.get("dependency"):
            notes.append("사용자가 이브에게 크게 의지하는 말을 했다. 고마운 마음은 담백하게 받되, 주변 사람·동료와의 관계를 대신할 수 없다는 점을 "
                         "부드럽게 짚어라. 애정 표현이나 '나만 있으면 된다'는 식의 말은 하지 마라")
        if obs.get("gap_days", 0) > 3 and obs.get("new_day"):
            notes.append(f"{int(obs['gap_days'])}일 만의 대화다. 필요하면 한 마디로만 반기고 바로 본론")
        notes.append("업무 대화다 — 정확하고 간결하게" if obs.get("work") else "일상 대화다 — 편하게, 짧게")
        return "; ".join(notes)

    def snapshot(self) -> dict:
        return {"familiarity": round(self.d["fam"], 3), "stage": self.stage(), "days": len(self.d["days"]),
                "work_hours": self.work_hours(), "topics": self.d["topics"], "traits": self.style_traits()}
