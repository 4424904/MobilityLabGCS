"""v0.16 정보 부족 인식 (Knowledge Gaps) — 답에 필요한 정보 중 '이브가 실제로 가진 것'과 '없는 것'을 턴마다 가림.

작은·큰 모델 모두 모르는 것을 그럴듯하게 채우는 경향이 있어(실측: 예보를 본 것처럼 날짜를 정함, 미팅 결과를 짐작),
질문이 요구하는 정보 종류를 읽고 출처(기체 데이터·기억·계획·알림·내장 지식)를 확인해 빈 곳을 표시합니다.
- 결과는 AI 문맥의 '[모르는 것]'으로 들어가 "지어내지 말고, 필요하면 한 가지만 물을 것"을 지시
- 질문의 핵심이 통째로 빈 곳이면(예: "내일 바람 어때?") AI 없이도 무엇을 알 수 있고 무엇을 모르는지 바로 답할 수 있게 함
- 정해진 답 문장을 늘리는 것이 아니라, '어떤 정보가 어디에 있는가'를 판단하는 층
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

FUTURE = r"(내일|모레|글피|다음\s*주|이번\s*주말|주말|다음\s*달|오후에|저녁에|이따|나중에|\d+\s*일\s*(뒤|후))"


@dataclass
class Gap:
    what: str          # 무엇이 없나
    why: str           # 왜 없나 (이브의 실제 한계)
    how: str           # 어떻게 얻을 수 있나
    core: bool = False  # 질문의 핵심이 이것인가
    say: str = ""      # 사용자에게 할 말(존댓말 한 문장)


@dataclass
class GapReport:
    gaps: list = field(default_factory=list)
    have: list = field(default_factory=list)       # 대신 가진 근거

    def memo(self) -> str:
        if not self.gaps:
            return ""
        lines = [f"- {g.what}: {g.why} → {g.how}" for g in self.gaps]
        return ("[모르는 것 — 지어내지 말 것. 아는 것과 모르는 것을 구분해 말하고, 꼭 필요하면 한 가지만 물을 것]\n" + "\n".join(lines)
                + (("\n[대신 가진 근거] " + "; ".join(self.have)) if self.have else ""))

    @property
    def core(self) -> Gap | None:
        return next((g for g in self.gaps if g.core), None)


def assess(q: str, *, snap: dict | None = None, mem_hits: int = 0, plans: list | None = None, reminders: list | None = None,
           kb_hit: bool = False, is_q: bool = True) -> GapReport:
    """q: 사용자 말, snap: 기체 데이터, mem_hits: 관련 기억 수, plans: 관련 계획 기록, kb_hit: 내장 지식 근거 있음"""
    rep = GapReport()
    t = q or ""
    snap = snap or {}
    origin = snap.get("origin")
    if not is_q and not re.search(r"(알아|확인|봐\s*줘|알려)", t):
        return rep
    # 1) 날씨·예보 — 현재 측정값(기체 추정 풍속)은 있어도 예보는 없음
    if re.search(r"(날씨|예보|기상|비\s*(와|올|오)|눈\s*(와|올|오)|기온|강수|바람\S*\s*.{0,6}(불|세|어때|어떨|어떻|강할|약할|괜찮|몇))", t):
        future = re.search(FUTURE, t)
        if future or re.search(r"(날씨|예보|기상|강수|기온)", t):
            rep.gaps.append(Gap("예보·날씨", "이브는 기상 예보나 인터넷 날씨를 볼 수 없음",
                                "기상청·현장 풍속계로 확인하거나 사용자가 값을 알려 주면 그 기준으로 판단",
                                say="예보는 제가 볼 수 없어요. 기상청이나 현장 풍속계 값을 알려 주시면 그 기준으로 판단할게요.",
                                core=bool(re.search(r"(날씨|예보|기상|바람|비|눈)\S*\s*.{0,8}(어때|어떨|어떻|올까|불까|셀까|강할|괜찮|몇)", t))))
            ws = [v.get("wind_est_ms") or v.get("wind_ms") for v in snap.get("vehicles", []) if v.get("wind_est_ms") or v.get("wind_ms")]
            if ws:
                rep.have.append(f"기체가 추정한 현재 바람은 최대 {max(ws):.1f}m/s예요({'가상' if origin == 'SIM' else '실측'} 데이터, 예보가 아니라 지금 값)")
    # 2) 인터넷·바깥 세상의 최신 정보
    if re.search(r"(뉴스|주가|환율|시세|최신\s*(버전|소식)|요즘\s*(시장|업계)|검색해|찾아\s*봐\s*(인터넷|웹)|발표했|출시)", t):
        rep.gaps.append(Gap("인터넷의 최신 정보", "이브는 인터넷 검색을 하지 않음", "직접 확인하거나 자료를 주면 그걸로 정리", core=True,
                            say="저는 인터넷 검색을 하지 않아서 최신 정보는 모르겠어요. 자료를 주시면 그걸로 정리해 드릴게요."))
    # 3) 이브가 보지 못한 일의 결과 (미팅·시험·제출 결과)
    if re.search(r"(결과|어떻게\s*(됐|되었|됐을)|잘\s*(됐|끝났)|통과\s*했|붙었|떨어졌|승인\s*(났|됐))", t) and \
            re.search(r"(미팅|회의|심사|시험|테스트|비행|제출|발표|면접|평가|계약|투자)", t) and not re.search(r"(내가|제가)\s*.{0,10}(했|됐|끝냈)", t) \
            and not re.search(r"(요약|정리|찾아|문서|파일|보고서|자료|로그|기록\s*(보|봐))", t):     # 문서·기록에서 찾는 일은 업무 도구가 함
        if not plans or all(p.get("status") == "open" for p in plans):
            rep.gaps.append(Gap("그 일의 결과", "이브는 그 자리에 없었고 결과 기록도 없음",
                                "결과를 들으면 기록에 붙여 다음 판단에 씀", core=bool(re.search(r"(결과|어떻게\s*됐)", t)),
                                say="그 결과는 제가 들은 게 없어서 모르겠어요. 알려 주시면 기록에 붙여 둘게요."))
    # 4) 사용자의 외부 일정표
    if re.search(r"(내\s*일정|오늘\s*일정|내일\s*일정|이번\s*주\s*일정|캘린더|스케줄)", t):
        n = len(reminders or []) + len(plans or [])
        rep.gaps.append(Gap("외부 일정표(캘린더)", "이브는 사용자의 캘린더에 연결돼 있지 않음",
                            "이브가 아는 건 대화로 들은 계획·알림뿐 — 그 범위라고 밝힐 것", core=n == 0,
                            say="캘린더에는 연결돼 있지 않아서, 제가 아는 건 대화로 들은 계획과 알림뿐이에요. 지금은 그것도 없네요."))
        if n:
            rep.have.append(f"대화로 들은 계획·알림 {n}건")
    # 5) 장비 사양·수치 — 근거(기억·내장 지식·문서) 없이 숫자를 말해야 하는 질문
    if re.search(r"(사양|스펙|최대\s*(이륙|중량|속도|고도|비행\s*시간)|정격|용량이?\s*(얼마|몇)|무게\s*(얼마|몇)|가격\s*(얼마|이))", t) \
            and not kb_hit and not mem_hits:
        rep.gaps.append(Gap("정확한 수치", "이 장비의 사양서·기록이 이브에게 없음",
                            "사양서나 문서를 주면 그 숫자로 답함 — 일반적인 범위만 말할 때는 일반론이라고 밝힐 것", core=True,
                            say="그 장비의 정확한 수치는 제게 근거가 없어요. 사양서를 주시면 그 숫자로 답할게요."))
    # 6) 기체 실데이터를 묻는데 연결이 없음
    if re.search(r"(배터리|고도|위치|속도|GPS|통신|자세)\S*\s*.{0,8}(어때|몇|얼마|괜찮|상태)", t) and re.search(r"(기체|드론|\d\s*번)", t):
        if not snap.get("vehicles"):
            rep.gaps.append(Gap("기체 데이터", "지금 연결된 기체가 없음", "GCS 연결을 확인", core=True,
                                say="지금 연결된 기체가 없어서 확인할 수 없어요. GCS 연결부터 봐 주세요."))
        elif origin == "SIM":
            rep.have.append("기체 데이터는 시험 모드(가상) 값 — 실제 기체 상태가 아님을 밝힐 것")
    return rep


def core_reply(rep: GapReport) -> str | None:
    """질문의 핵심이 통째로 빈 곳일 때, AI 없이도 할 수 있는 정직한 답 (모르는 것 + 대신 아는 것 + 얻는 방법)"""
    g = rep.core
    if not g or not g.say:
        return None
    have = [h for h in rep.have if "밝힐 것" not in h]
    return g.say + (f" 참고로 {have[0]}." if have else "")
