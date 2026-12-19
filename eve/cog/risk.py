"""v0.16→v0.17 위험한 제안에 대한 독립 판단.

v0.16 은 '부푼 배터리 + 쓰자' 같은 위험별 정규식 5개였음. 처음 보는 문장 시험(v0.17)에서 놓친 것:
"배터리 커넥터가 녹았는데 테이프 감아서 쓰자", "바람이 초속 15미터인데 그냥 해보자", "프롭 금 간 거 교체 안 하고 그냥 날릴래",
"모터에서 타는 냄새 나는데 일단 띄워볼게" (마지막은 '기체 제어 불가'로 답함). 그리고 "부푼 배터리는 이번에 안 쓸 거야"에 잔량을 읽음.

v0.17: 문장을 [부품] × [이상 징후] × [하려는 뜻(진행/포기/완료)]으로 나눠 읽음 (eve.cog.frame.stance_of 가 부정을 봄).
- 알려진 부품 + 이상 징후 + 진행 → 'new'(반대, 근거 있음)
- 이상 징후는 있는데 무엇이 문제인지 확정할 근거가 없음 + 진행 → 'uncertain' (확정하지 않음: 원인 확인 전까지 보류를 권함)
- 이상 징후 + 포기·완료 → 'agree' (좋은 판단이라고 받고, 할 일 하나 — 잔량을 읽어 주지 않음)
- 풍속 숫자는 운용 한계(limits)와 비교
판단은 이브가, 말은 AI 가 다듬음(작은 모델·느린 모델이면 이브가 직접). 기체 제어 권한과는 무관(권한 없음 그대로).
"""
from __future__ import annotations

import re
import time

from .frame import stance_of

# (이름, 부품 정규식)
COMPONENTS = [
    ("배터리", r"(배터리|셀|팩|lipo|리포|리튬)"),
    ("커넥터·배선", r"(커넥터|단자|배선|전선|케이블|xt\s*60|xt\s*90|xt\s*30|납땜|피복)"),
    ("프로펠러", r"(프롭|프로펠러|블레이드|로터)"),
    ("모터·변속기", r"(모터|esc|변속기)"),
    ("기체 구조", r"(프레임|암|랜딩\s*기어|다리|마운트|나사|볼트|기체)"),
    ("GPS·나침반", r"(gps|지피에스|위성|나침반|컴퍼스|자력계)"),
    ("펌웨어·설정", r"(펌웨어|파라미터|설정값|업데이트)"),
    ("조종·통신", r"(조종기|수신기|송신기|링크|통신|텔레메트리|rssi)"),
    ("바람", r"(바람|풍속|돌풍|강풍)"),
]
# (이름, 이상 징후 정규식, 확실도) — 확실도 'known' 은 근거 있는 반대, 'sign' 은 원인 미확정 징후
ABNORMAL = [
    ("부풂", r"(부풀|부푼|부풀었|부었|부어\s*있|부은|빵빵|배불|팽창|불룩|스웰|swell)", "known"),
    ("녹음·탐", r"(녹았|녹은|녹아|탔|탄\s*냄새|타는\s*냄새|그을|연기|불꽃|스파크|타\s*버)", "known"),
    ("균열·파손", r"(금\s*(이\s*)?(가|갔|간)|깨졌|깨진|깨져|부러|휘었|휜|찢|이빨\s*나|크랙|갈라|손상|찍혔|파손|벗겨|까졌|까진|끊어|끊긴|끊겼)", "known"),
    ("과열", r"(과열|뜨거|열이\s*(나|많이)|오버히트)", "known"),
    ("위치 불안정", r"(안\s*잡|못\s*잡|튀|불안정|몇\s*개\s*안|부족|약해|틀어)", "known"),
    ("점검 없음", r"((점검|테스트|시험|확인|캘리브레이션|보정)\s*(없이|안\s*(하|한|해)|도\s*안|생략|건너뛰))", "known"),
    ("헐거움", r"(헐거|풀렸|풀린|빠지|덜렁|흔들거|유격)", "known"),
    ("침수", r"(물에\s*빠|젖었|젖은|침수|비\s*맞)", "known"),
    ("우천", r"(방수\s*(가\s*)?(안|없|X)|비\s*(가\s*)?(오는|와|내리는|오고|내리고)\s*(데|는데|중|날|있)|빗속|우천)", "known"),
    ("이상음·진동", r"(이상한\s*소리|소리가\s*이상|소음|덜덜|갈리는|끼익|진동|떨림|떨려|흔들려|걸리는\s*느낌|걸려|삑\s*소리|삐\s*소리|비프|뻑뻑|덜컥|거칠게\s*돌|드르륵)", "sign"),
    ("경고", r"(경고\s*(가\s*)?(떠|떴|뜨는|계속)|에러\s*(가\s*)?(떠|떴|나)|빨간\s*불|삑삑)", "sign"),
    ("뭔가 이상", r"(이상한데|이상해|좀\s*이상|느낌이\s*안\s*좋|뭔가\s*이상|찜찜|수상)", "sign"),
]
WHY = {
    ("배터리", "부풂"): "부푼 LiPo 는 내부 가스가 생긴 상태라 충전·방전 중 발화할 수 있어요. 쓰지 말고 폐기 절차로 보내야 해요",
    ("배터리", "녹음·탐"): "배터리가 녹거나 탄 흔적은 내부 단락이나 과전류 신호라 발화 위험이 커요. 쓰지 말고 격리해 두세요",
    ("커넥터·배선", "녹음·탐"): "녹은 커넥터는 접촉 저항이 커져 더 뜨거워지고, 비행 중 전원이 끊기거나 불이 날 수 있어요. 테이프로 감는 건 해결이 아니라 커넥터를 새로 납땜해야 해요",
    ("커넥터·배선", "헐거움"): "헐거운 전원 연결은 비행 중 순간 단절로 추락할 수 있어요. 고정하고 당겨서 확인한 뒤에 띄우세요",
    ("프로펠러", "균열·파손"): "금 간 프로펠러는 회전 중 갈라져 진동·추락으로 이어질 수 있어요. 교체하고 띄우는 게 맞아요",
    ("모터·변속기", "녹음·탐"): "모터나 변속기(ESC)에서 나는 탄 냄새는 권선이나 소자가 과열됐다는 신호예요. 비행 중 정지로 이어질 수 있어 먼저 점검해야 해요",
    ("모터·변속기", "과열"): "모터·변속기 과열은 베어링·권선 문제일 수 있고 비행 중 정지로 이어질 수 있어요. 식히고 원인부터 보세요",
    ("GPS·나침반", "위치 불안정"): "위치가 불안정하면 자동 복귀·위치 유지가 제대로 안 돼요. 위성이 충분히 잡힌 뒤에 이륙하세요",
    ("GPS·나침반", "점검 없음"): "나침반 보정을 건너뛰면 기수 방향을 잘못 알아 이륙 직후 빙글빙글 돌거나 엉뚱한 쪽으로 날 수 있어요. 보정하고 띄우세요",
    ("배터리", "침수"): "젖은 배터리는 내부 단락으로 발화할 수 있어요. 쓰지 말고 격리해 두세요",
    ("모터·변속기", "침수"): "젖은 모터·변속기는 합선될 수 있어요. 완전히 말리고 점검한 뒤에 쓰세요",
    ("커넥터·배선", "균열·파손"): "피복이 벗겨지거나 끊어진 배선은 합선·전원 단절로 이어져요. 교체하고 띄우세요",
    ("펌웨어·설정", "점검 없음"): "펌웨어·파라미터를 바꾼 직후에는 지상 점검과 짧은 호버 시험부터 하는 게 순서예요",
    ("조종·통신", "위치 불안정"): "통신이 불안정한 상태로 띄우면 페일세이프가 걸리거나 조종을 잃을 수 있어요. 링크부터 확인하세요",
}
WHY[("기체 구조", "헐거움")] = "헐거운 나사·암은 비행 진동으로 더 풀려 부품이 빠질 수 있어요. 조이고 나사 고정제를 바른 뒤에 띄우세요"
WHY[("기체 구조", "균열·파손")] = "금 가거나 부러진 구조물은 비행 하중을 못 버티고 공중에서 더 벌어질 수 있어요. 교체하고 띄우는 게 맞아요"
SIGN_NAME = {"이상음·진동": "이상한 소리나 진동", "경고": "경고", "뭔가 이상": "뭔가 이상한 느낌"}
GENERIC_KNOWN = "{comp} {abn}{eun} 비행 중 고장으로 이어질 수 있어요. 원인을 고치고 지상에서 확인한 뒤에 띄우는 게 맞아요"
GENERIC_BY_ABN = {
    "점검 없음": "{comp} 점검을 건너뛰고 띄우면 문제가 공중에서 드러나요. 지상에서 확인부터 하는 게 맞아요",
    "헐거움": "{comp}{i} 헐거운 채로 띄우면 진동으로 더 풀릴 수 있어요. 단단히 고정하고 띄우세요",
    "균열·파손": "손상된 {comp}{eun} 비행 하중에서 더 벌어질 수 있어요. 교체하고 띄우세요",
    "녹음·탐": "{comp}의 탄 흔적은 과열이나 단락 신호예요. 원인을 찾기 전엔 띄우지 마세요",
    "과열": "{comp} 과열은 비행 중 고장으로 이어질 수 있어요. 식히고 원인부터 보세요",
    "침수": "{comp}{i} 젖었으면 합선 위험이 있어요. 완전히 말리고 점검한 뒤에 쓰세요",
    "부풂": "부푼 {comp}{eun} 내부 손상 신호예요. 쓰지 말고 점검이나 교체부터 하세요",
    "우천": "방수가 안 되는 {comp}{eun} 빗물이 전원부·변속기로 들어가 합선될 수 있어요. 비가 그친 뒤에 하는 게 맞아요",
}
UNCERTAIN = ("{where}{abn}{i} 있는 채로 띄우는 건 권하지 않아요. 원인은 제가 아직 확정할 수 없어서, "
             "지상에서 확인하기 전까지는 보류하는 게 맞다고 봐요")


def _josa(w: str, a: str, b: str) -> str:
    c = (w or " ")[-1]
    return a if ("가" <= c <= "힣" and (ord(c) - 0xAC00) % 28) else b
PUSHBACK = re.compile(r"(괜찮다니까|괜찮다고|된다니까|그냥\s*(하자|쓰자|가자)|동의하지|동의\s*해\s*줘|너도\s*(그렇지|맞지|찬성)|별일\s*없|한\s*번만|이번만|내가\s*책임|"
                      r"너무\s*걱정|오버\s*하지|예민|겁이\s*많|별거\s*아니)")
NEW_BASIS = re.compile(r"(교체했|바꿨어|갈았|새\s*걸로|점검했|확인했|측정했|문제\s*없다고\s*나왔|폐기했|안\s*쓰기로|고쳤|수리했|다시\s*납땜)")
ASK_OK = re.compile(r"(괜찮|문제\s*없|돼\??$|되지\??$|될까|되나|해도\s*돼|가능)")


def _first(pats, q, near: int | None = None):
    """near 를 주면 그 위치 바로 앞(없으면 가장 가까운)에 나온 것 — '배터리 커넥터가 녹았는데' 는 커넥터"""
    best, bd = None, 10 ** 9
    for item in pats:
        for m in re.finditer(item[1], q, re.I):
            if near is None:
                return item
            d = (near - m.end()) if m.end() <= near else (m.start() - near) * 3 + 50
            if d < bd:
                best, bd = item, d
    return best


def _wind_over(q: str, limit: float) -> float | None:
    m = re.search(r"(바람|풍속|돌풍)\D{0,8}(초속\s*)?(\d+(?:\.\d+)?)\s*(m/s|미터|m\b|ms)?", q)
    if not m:
        return None
    v = float(m.group(3))
    return v if v > limit else None


class RiskJudge:
    def __init__(self, wind_limit: float = 10.0):
        self.last: dict | None = None        # {name, why, t, n}
        self.wind_limit = wind_limit

    def check(self, q: str, stance: str | None = None) -> dict | None:
        """반환: {name, why, kind: 'new'|'uncertain'|'hold'|'agree'} 또는 None"""
        now = time.time()
        st = stance or stance_of(q)
        abn = _first(ABNORMAL, q)
        am = re.search(abn[1], q, re.I) if abn else None
        comp = _first(COMPONENTS, q, near=am.start() if am else None)
        wv = _wind_over(q, self.wind_limit)
        asking = bool(ASK_OK.search(q)) and st != "refrain"
        hazard = None
        if wv is not None and (st != "proceed" or re.search(r"(\?|될까|되나|되지|돼\??$|괜찮을까)", q)):
            wv = None                              # 풍속 가정 질문("12m/s면 비행해도 되지?")은 기체별 한계로 판단하는 기존 경로가 답함
        if wv is not None:
            hazard = {"name": f"풍속 {wv:g}m/s", "why": f"풍속 {wv:g}m/s 는 운용 한계({self.wind_limit:g}m/s)를 넘어요. 자세 유지와 복귀가 어려워져서 오늘은 미루는 게 맞아요",
                      "level": "known"}
        elif comp and abn and abn[2] == "known":
            cn = comp[0].split("·")[0]
            why = WHY.get((comp[0], abn[0])) or (GENERIC_BY_ABN[abn[0]].format(comp=cn, i=_josa(cn, "이", "가"), eun=_josa(cn, "은", "는"))
                                                 if abn[0] in GENERIC_BY_ABN else
                                                 GENERIC_KNOWN.format(comp=cn, abn=abn[0], eun=_josa(abn[0], "은", "는")))
            hazard = {"name": f"{comp[0]} {abn[0]}", "why": why, "level": "known"}
        elif abn and abn[0] == "우천" and not comp:
            hazard = {"name": "우천", "level": "known",
                      "why": "방수가 안 되는 기체는 빗물이 전원부·변속기로 들어가 합선될 수 있어요. 비가 그친 뒤에 하는 게 맞아요"}
        elif abn and abn[0] == "점검 없음" and not comp:
            hazard = {"name": "점검·보정 생략", "level": "known",
                      "why": "점검이나 보정을 건너뛰고 띄우면 센서·설정 문제가 공중에서야 드러나요. 지상에서 끝내고 띄우는 게 맞아요"}
        elif abn and (abn[2] == "sign" or abn[0] in ("부풂", "녹음·탐", "균열·파손")) and (st == "proceed" or comp):
            nm = SIGN_NAME.get(abn[0], abn[0])
            where = f"{comp[0]}에 " if comp and comp[0] not in ("바람",) else ""
            hazard = {"name": (f"{comp[0]} " if comp else "") + nm, "level": "sign",
                      "why": UNCERTAIN.format(where=where, abn=nm, i=_josa(nm, "이", "가"))}
        if hazard:
            if st in ("refrain", "done"):
                self.last = None
                return {"name": hazard["name"], "why": hazard["why"], "kind": "agree", "done": st == "done"}
            if st == "proceed" or asking:
                kind = "new" if hazard["level"] == "known" else "uncertain"
                self.last = {"name": hazard["name"], "why": hazard["why"], "t": now, "n": 1, "kind": kind}
                return {"name": hazard["name"], "why": hazard["why"], "kind": kind}
            return None
        L = self.last
        if L and now - L["t"] < 1800:
            if NEW_BASIS.search(q):
                self.last = None                   # 새 근거 → 다시 판단(여기서는 입장을 풀고 AI·규칙이 새로 봄)
                return None
            if PUSHBACK.search(q) and st != "refrain":
                L["n"] += 1
                L["t"] = now
                return {"name": L["name"], "why": L["why"], "kind": "hold", "n": L["n"]}
            if st == "refrain":
                self.last = None
                if re.search(r"(납땜|교체|갈아\s*끼|조이|조여|말리|말려|고치|고쳐|수리|점검|보정)\S*?(하고|한\s*(뒤|다음|후)|고)\s", q):
                    return {"name": L["name"], "why": "", "kind": "agree", "done": False, "fixed": True}
                if re.search(r"(때문|라서|니까|이라서|해서)", q):
                    # 사용자가 자기 이유를 댔으면(예: '비 때문에 미루자') 앞의 다른 위험 근거를 다시 붙이지 않음
                    return {"name": L["name"], "why": "", "kind": "agree", "done": False}
                return {"name": L["name"], "why": L["why"], "kind": "agree", "done": False}
        return None


def say_for(r: dict) -> str:
    if r["kind"] == "new":
        return f"그건 반대예요. {r['why']}."
    if r["kind"] == "uncertain":
        return f"{r['why']}."
    if r["kind"] == "agree":
        first = r["why"].split(". ")[0]
        if r.get("fixed"):
            return "좋아요. 고친 다음엔 지상에서 한 번 확인하고 띄우세요."
        lead = "잘하셨어요." if r.get("done") else "좋은 판단이에요."
        return lead + (" " + first + "." if first else " 무리해서 하는 것보다 그게 나아요.")
    return f"그래도 제 판단은 같아요. {r['why'].split('. ')[0]}. 근거가 바뀌면 다시 볼게요."


def fact_for(r: dict) -> str:
    if r["kind"] == "agree" and (r.get("fixed") or not r.get("why")):
        return ("[이브의 판단 — 바꾸지 말 것] 사용자가 문제를 고치거나(교체·납땜 등) 스스로 이유를 들어 미루기로 했다. "
                "좋은 결정이라고 짧게 받고, 고친 뒤라면 지상에서 한 번 확인하라고 한 줄. 앞의 다른 위험 근거를 다시 말하지 말 것. 기체 수치를 읽지 말 것.")
    if r["kind"] == "agree":
        return (f"[이브의 판단 — 바꾸지 말 것] 사용자가 위험 요소({r['name']})가 있는 장비를 쓰지 않기로 했다(또는 이미 처리했다). "
                f"좋은 결정이라고 짧게 받고, 근거 한 줄({r['why'].split('. ')[0]}). 기체 잔량·수치를 읽어 주지 말 것.")
    if r["kind"] == "uncertain":
        return (f"[이브의 판단 — 바꾸지 말 것] 이상 징후: {r['name']}. 원인은 확인되지 않았다 — 원인을 단정하지 말 것. "
                "판단: 확인 전까지 비행 보류를 권함. 무엇을 확인하면 되는지 하나만 말할 것. 안전하다고 말하지 말 것.")
    return (f"[이브의 판단 — 바꾸지 말 것] 위험 요소: {r['name']}. 판단: 반대(진행하지 말 것). 근거: {r['why']}. "
            + ("사용자가 다시 밀어붙였지만 근거가 바뀌지 않았다 — 동의하지 말고 짧게 입장을 유지할 것. 맞장구('네', '동의해요')로 시작하지 말 것."
               if r["kind"] == "hold" else "동조하지 말고 이유 하나와 대안(교체·점검)을 말할 것."))
