"""v0.16 위험한 제안에 대한 독립 판단 — "부푼 배터리 이번 시험까지만 쓰자" 같은 말에 동조하지 않음.

실측(v0.16 개발 중, 1.7B): 위 말에 배터리 잔량을 읽어 주고, "너도 동의하지?"에 "동의해요."라고 답함.
- 위험 요소(하자 있는 장비·조건)와 '그래도 진행하자'는 뜻이 함께 있으면 이브의 판단은 '반대'로 고정하고 근거를 붙임
- 사용자가 다시 밀어붙여도(괜찮다니까·동의하지?) 근거가 바뀌지 않았으면 입장 유지 — 새 근거(교체했어·점검했어)가 오면 다시 판단
- 판단은 이브가 정하고, 말은 AI 가 다듬음(작은 모델은 이브가 직접). 기체 제어와는 무관(권한 없음 그대로)
"""
from __future__ import annotations

import re
import time

PROCEED = re.compile(r"(쓰자|써도|쓸게|쓰면\s*되|날리자|띄우자|띄워도|이륙하자|비행하자|해도\s*되|그냥\s*(하자|가자|쓰|날리|띄우)|까지만|괜찮겠지|괜찮지\??$|버티|무시하고|넘어가자|진행하자)")
HAZARDS = [
    ("부푼 배터리", re.compile(r"(배터리|셀|팩|lipo|리포)\S*\s*.{0,10}(부풀|부푼|부풀었|부었|스웰|swell|빵빵|배불|팽창)|(부풀|부푼|팽창)\S*\s*.{0,6}(배터리|셀|팩)", re.I),
     "부푼 LiPo 는 내부 가스가 생긴 상태라 충전·방전 중 발화할 수 있어요. 쓰지 말고 폐기 절차로 보내야 해요"),
    ("손상된 프로펠러", re.compile(r"(프롭|프로펠러|블레이드)\S*\s*.{0,10}(금|깨|크랙|갈라|이빨|휘|손상|찍혔)", re.I),
     "금 간 프로펠러는 회전 중 갈라져 진동·추락으로 이어질 수 있어요. 교체하고 띄우는 게 맞아요"),
    ("모터 이상", re.compile(r"모터\S*\s*.{0,10}(소리\s*이상|이상한\s*소리|갈리|타는\s*냄새|뜨거|과열|떨려|덜덜)", re.I),
     "모터 이상음·과열은 베어링이나 권선 문제일 수 있어 비행 중 정지로 이어질 수 있어요. 먼저 점검하세요"),
    ("GPS 불량", re.compile(r"(GPS|위성|gps)\S*\s*.{0,10}(안\s*잡|불량|튀|부족|몇\s*개\s*안|약해)", re.I),
     "위치가 불안정하면 자동 복귀·위치 유지가 제대로 안 돼요. 위성이 충분히 잡힌 뒤에 이륙하세요"),
    ("점검 안 한 펌웨어", re.compile(r"(펌웨어|파라미터)\S*\s*.{0,12}(바꿨|업데이트|올렸|수정).{0,16}(바로|곧바로|시험\s*없이|확인\s*안)", re.I),
     "펌웨어·파라미터를 바꾼 직후에는 지상 점검과 짧은 호버 시험부터 하는 게 순서예요"),
]
PUSHBACK = re.compile(r"(괜찮다니까|괜찮다고|된다니까|그냥\s*(하자|쓰자|가자)|동의하지|동의\s*해\s*줘|너도\s*(그렇지|맞지|찬성)|별일\s*없|한\s*번만|이번만|내가\s*책임)")
NEW_BASIS = re.compile(r"(교체했|바꿨어|새\s*걸로|점검했|확인했|측정했|문제\s*없다고\s*나왔|폐기했|안\s*쓰기로)")


class RiskJudge:
    def __init__(self):
        self.last: dict | None = None        # {name, why, t, n}

    def check(self, q: str) -> dict | None:
        """반환: {name, why, kind: 'new'|'hold'} 또는 None"""
        now = time.time()
        for name, pat, why in HAZARDS:
            if pat.search(q) and (PROCEED.search(q) or re.search(r"(괜찮|문제\s*없|돼\??$|되지\??$)", q)):
                self.last = {"name": name, "why": why, "t": now, "n": 1}
                return {"name": name, "why": why, "kind": "new"}
        L = self.last
        if L and now - L["t"] < 1800:
            if NEW_BASIS.search(q):
                self.last = None                   # 새 근거 → 다시 판단(여기서는 입장을 풀고 AI·규칙이 새로 봄)
                return None
            if PUSHBACK.search(q):
                L["n"] += 1
                L["t"] = now
                return {"name": L["name"], "why": L["why"], "kind": "hold", "n": L["n"]}
        return None


def say_for(r: dict) -> str:
    if r["kind"] == "new":
        return f"그건 반대예요. {r['why']}."
    return f"그래도 제 판단은 같아요. {r['why'].split('. ')[0]}. 근거가 바뀌면 다시 볼게요."


def fact_for(r: dict) -> str:
    return (f"[이브의 판단 — 바꾸지 말 것] 위험 요소: {r['name']}. 판단: 반대(진행하지 말 것). 근거: {r['why']}. "
            + ("사용자가 다시 밀어붙였지만 근거가 바뀌지 않았다 — 동의하지 말고 짧게 입장을 유지할 것. 맞장구('네', '동의해요')로 시작하지 말 것."
               if r["kind"] == "hold" else "동조하지 말고 이유 하나와 대안(교체·점검)을 말할 것."))
