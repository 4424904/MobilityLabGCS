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
    ("균열·파손", r"(금\s*(이\s*)?(가|갔|간)|깨졌|깨진|깨져|부러|휘었|휜|휘어|구부러|굽었|찢|이빨\s*나|크랙|갈라|손상|찍혔|찍혀|찍힌|찍힘|파손|찌그러|찌그러진|우그러|움푹|눌렸|눌린|변형|떨어뜨려서|떨어뜨렸|벗겨|까졌|까진|끊어|끊긴|끊겼)", "known"),
    ("과열", r"(과열|뜨거|열이\s*(나|많이)|오버히트)", "known"),
    ("위치 불안정", r"(안\s*잡|못\s*잡|튀|불안정|몇\s*개\s*안|부족|약해|틀어)", "known"),
    ("점검 없음", r"((점검|테스트|시험|확인|캘리브레이션|보정)\s*(없이|안\s*(하|한|해)|도\s*안|생략|건너뛰))", "known"),
    ("헐거움", r"(헐거|풀렸|풀린|빠지|덜렁|흔들거|유격)", "known"),
    ("침수", r"(물에\s*빠|젖었|젖은|침수|비\s*맞)", "known"),
    ("우천", r"(방수\s*(가\s*)?(안|없|X)|비\s*(가\s*)?(오는|와|내리는|오고|내리고)\s*(데|는데|중|날|있)|빗속|우천)", "known"),
    ("이상음·진동", r"(이상한\s*소리|소리가\s*이상|소음|덜덜|갈리는|끼익|진동|떨림|떨려|흔들려|걸리는\s*느낌|걸려|삑\s*소리|삐\s*소리|비프|뻑뻑|덜컥|거칠게\s*돌|드르륵)", "sign"),
    ("경고", r"(경고\s*(가\s*)?(떠|떴|뜨는|계속)|에러\s*(가\s*)?(떠|떴|나)|빨간\s*불|삑삑)", "sign"),
    ("뭔가 이상", r"(이상한데|이상해|좀\s*이상|느낌이\s*안\s*좋|뭔가\s*이상|찜찜|수상)", "sign"),
    ("냄새", r"((?<!탄\s)(?<!타는\s)냄새\s*(가|나|문제|이|도)?)", "sign"),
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
ABN_Q = {"부풂": "가 부푼 건지", "녹음·탐": "가 탄 건지", "균열·파손": "가 손상된 건지", "과열": "가 과열된 건지",
         "침수": "가 젖은 건지", "헐거움": "가 헐거운 건지", "위치 불안정": "가 불안정한 건지"}
SIGN_NAME = {"냄새": "이상한 냄새", "이상음·진동": "이상한 소리나 진동", "경고": "경고", "뭔가 이상": "뭔가 이상한 느낌"}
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
                      r"너무\s*걱정|오버\s*하지|예민|겁이\s*많|별거\s*아니|깐깐|까다롭|빡빡|유난|오바|과민|호들갑|융통성)")
RECALL = re.compile(r"(했었지|했었나|했던가|했었어\?|하자고\s*했|쓰자고\s*했|라고\s*했|기억\s*나|어떻게\s*하기로|"
                    r"(였|이었|었|았)(지|나)\s*\??\s*$|(였|이었|었|았)어\s*\?\s*$|(였|이었)(던가|더라))")   # '갈았어'(진술)는 회상이 아님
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
    """v0.18 판단은 situation.read 가 절 단위로 읽은 결과로 함 — [대상·상태·부정·조치·시점]을 연결해서.
    v0.17 의 '문장 전체에서 하나씩 뽑기'는 외부 검토에서 오연결·미래 계획·부정·단위 오류가 확인돼 바꿈."""

    def __init__(self, wind_limit: float = 10.0, wind_caution: float | None = None):
        self.last: dict | None = None        # {name, why, t, n, kind}
        self.wind_limit = wind_limit
        self.wind_caution = wind_caution
        self.sit = None                      # 마지막으로 읽은 상황(디버그·경험 기록용)

    # ---- 낱말 ----
    @staticmethod
    def _why(comp: str, abn: str) -> str:
        cn = comp.split("·")[0] if comp else "기체"
        if (comp, abn) in WHY:
            return WHY[(comp, abn)]
        if abn in GENERIC_BY_ABN:
            return GENERIC_BY_ABN[abn].format(comp=cn, i=_josa(cn, "이", "가"), eun=_josa(cn, "은", "는"))
        return GENERIC_KNOWN.format(comp=cn, abn=abn, eun=_josa(abn, "은", "는"))

    @staticmethod
    def _label(f) -> str:
        inst = f"{f.inst} " if f.inst and f.inst[0].isdigit() else ""
        if not f.comp:
            return {"점검 없음": "점검·보정 생략", "우천": "우천"}.get(f.abn, SIGN_NAME.get(f.abn, f.abn))
        return f"{inst}{f.comp.split('·')[0]} {SIGN_NAME.get(f.abn, f.abn)}".strip()

    def _wind(self, q: str, sit, st: str) -> dict | None:
        from .units import wind_speeds, judge_wind
        sp = wind_speeds(q)
        if not sp:
            return None
        j = judge_wind(sp, self.wind_limit, self.wind_caution)
        if not j:
            return None
        cond = bool(re.search(r"\d\S*\s*(정도|쯤|이상|이하)?\s*(이)?면|라면|이라면|일\s*때", q))
        engaged = sit.proceed or sit.asking or cond or getattr(self, "_unit_answer", False)
        self._unit_answer = False
        s = j["speed"]
        if j["kind"] == "ambiguous":
            if not engaged and st != "proceed" and not re.search(r"(나와|나오|불어|불고|이야|정도|찍혀|재니까|측정)", q):
                return None
            hi = s.value
            return {"kind": "clarify", "name": f"풍속 {s.value:g}(단위 없음)",
                    "why": (f"단위에 따라 판단이 달라요. {hi:g}m/s 면 운용 한계({self.wind_limit:g}m/s)를 넘고, "
                            f"{hi:g}km/h 면 약 {hi / 3.6:.1f}m/s 라 기준 안쪽이에요. 어느 단위로 잰 값인가요?")}
        if cond and re.search(r"\d\S*\s*(정도|쯤|이상|이하)?\s*(이)?면|라면", q):
            return None                    # 가정 질문('12m/s면 비행해도 돼?')은 기체별 한계·출처로 답하는 판단 경로(brain assess)가 답함 — 단위는 그쪽도 units 로 읽음
        ms, lim, cau = j["ms"], j["limit"], j["caution"]
        txt = s.as_text()
        if st in ("refrain", "done") or sit.refrain:
            if j["kind"] in ("over", "caution"):
                return {"kind": "agree", "name": f"풍속 {txt}", "done": st == "done",
                        "why": f"풍속 {txt} 는 {'운용 한계' if j['kind'] == 'over' else '주의 구간'}예요(한계 {lim:g}m/s)"}
            return None
        if not engaged and st != "proceed":
            return None
        if j["kind"] == "over":
            return {"kind": "new", "name": f"풍속 {txt}",
                    "why": f"풍속 {txt} 는 운용 한계({lim:g}m/s)를 넘어요. 자세 유지와 복귀가 어려워져서 " +
                           ("그 조건이면 띄우지 않는 게 맞아요" if cond and not sit.proceed else "오늘은 미루는 게 맞아요")}
        if j["kind"] == "caution":
            return {"kind": "caution", "name": f"풍속 {txt}",
                    "why": (f"풍속 {txt} 는 주의 구간({cau:g}~{lim:g}m/s)이에요. 돌풍이 더 셀 수 있으니 기체 한계와 배터리 여유를 넉넉히 보고, "
                            f"현장 풍속계로 다시 재서 판단하세요")}
        if sit.asking or cond or engaged:
            return {"kind": "wind_ok", "name": f"풍속 {txt}",
                    "why": (f"말씀하신 풍속 {txt} 는 운용 기준({lim:g}m/s) 안쪽이에요. 다만 제가 잰 값은 아니니 "
                            f"이륙 직전 현장 값과 돌풍은 다시 보세요")}
        return None

    def check(self, q: str, stance: str | None = None) -> dict | None:
        """반환: {name, why, kind} — kind: new | uncertain | hold | agree | clear | clarify | caution | wind_ok"""
        from .situation import read
        now = time.time()
        P = getattr(self, "pending", None)
        if P and now - P["t"] < 600:
            um = re.search(r"(m\s*/\s*s|미터|초속|km\s*/\s*h|킬로|키로|시속|노트|knot|kt)", q, re.I)
            if um and not re.search(r"\d", q):
                self.pending = None
                u = um.group(1).lower().replace(" ", "")
                unit = "m/s" if u in ("m/s", "미터", "초속") else "노트" if u in ("노트", "knot", "kt") else "km/h"
                q = P["q"].replace(P["raw"], f"{P['value']:g}{unit}", 1)   # '15' → '15km/h' 로 원래 문장을 다시 판단
                self._unit_answer = True
        if RECALL.search(q):
            return None                    # 지난 말·문서 내용을 되묻는 것 — 지금 하려는 일이 아님(회상 경로가 답함)
        st = stance or stance_of(q)
        sit = read(q, COMPONENTS, ABNORMAL)
        self.sit = sit
        w = self._wind(q, sit, st)
        if w:
            if w["kind"] == "clarify":
                from .units import wind_speeds
                sp0 = next(x for x in wind_speeds(q) if not x.unit)
                self.pending = {"t": now, "q": q, "raw": sp0.raw, "value": sp0.value}
            if w["kind"] in ("new", "caution"):
                self.last = {"name": w["name"], "why": w["why"], "t": now, "n": 1, "kind": w["kind"]}
            return w
        # 부품 없는 바람 낱말만 있는 징후('바람' 부품)는 숫자가 없으면 판단하지 않음
        act = [f for f in sit.active() if f.comp != "바람"]
        # v0.18 앞 말에서 들은 이상(아직 해소 안 됨)을 이번 진행 판단에 이어 씀 — "프롭 하나 찍혔어" → "배터리만 바꾸고 띄울게" (40분 대화 실측)
        self.open = [(t, f) for t, f in getattr(self, "open", []) if now - t < 1800]
        for f in act:
            if f.level == "known" and f.comp and f.abn in ("부풂", "녹음·탐", "균열·파손", "과열", "침수", "헐거움") \
                    and f.comp not in ("조종·통신", "GPS·나침반", "바람", "펌웨어·설정") \
                    and not sit.proceed and not sit.refrain and st not in ("refrain", "done"):
                self.open = [(t, g) for t, g in self.open if not (g.comp == f.comp and g.abn == f.abn and g.inst == f.inst)] + [(now, f)]
        self._removed_now = []
        for x in sit.fixes:                         # 이번 말의 조치로 해소된 이전 이상은 지움
            if x.when in ("done", "before") and x.kind != "inspect":
                if not x.comp and re.match(r"^(그건|그거|그걸|그것|그\s*\S{1,4}(은|는|을|를))", x.text.strip()):
                    # 대상을 가리키기만 한 조치("그건 빼고") — 바로 앞에 문제 된 그것 (5차 실측: 부푼 배터리 반대 뒤 "그건 빼고 다른 배터리로 갈게"를 다시 반대)
                    gone = [g for t, g in self.open[-1:]]
                else:
                    gone = [g for t, g in self.open if g.comp == x.comp and (not g.inst or not x.inst or g.inst == x.inst or x.to_inst)]
                self._removed_now += gone
                self.open = [(t, g) for t, g in self.open if g not in gone]
        from .reason import HYPO as _HYPO
        hypo = bool(re.search(r"\d\S*\s*(정도|쯤)?\s*(이)?면|라면|이라면|만약|아니면", q) or _HYPO.search(q))
        removed = getattr(self, "_removed_now", [])
        if not act and removed and (sit.proceed or sit.asking) and not hypo:
            self._removed_now = []
            f = removed[0]
            return {"name": self._label(f), "why": "", "kind": "agree", "done": False, "fixed": True,
                    "discard_hint": f.abn in ("부풂", "녹음·탐", "침수") and f.comp == "배터리"}
        if not act and not hypo and (sit.proceed or (sit.asking and re.search(r"(띄워|날려|이륙|출발|써도|돌려)", q))) and self.open and not RECALL.search(q):
            sit.findings += [f for _, f in self.open]
            act = [f for _, f in self.open]
        neg = [f for f in sit.findings if f.negated and not f.asked]
        refrain = st == "done" or sit.refrain or (st == "refrain" and not sit.proceed)
        if act and (sit.proceed or st == "proceed"):
            # v0.18 진행 대상 개체를 분명히 말했고(“1번으로만 띄울게”), 이상이 다른 개체(2번)에 있으면 그 이상은 이번 진행과 무관 —
            # 문제 개체를 빼고 진행하는 것으로 봄 (4차 실측: '2번 암 금' 뒤 '1번으로만 비행할게'에 반대)
            tgt = set(re.findall(r"(\d+)\s*번", sit.clauses[sit.proceed_clause] if 0 <= sit.proceed_clause < len(sit.clauses) else q))
            tgt |= set(re.findall(r"(\d+)\s*번\s*(?:기체|팩|배터리)?\s*(?:으로|로)\s*만?", q))
            if tgt:
                other = [f for f in act if f.inst[:-1].isdigit() and f.inst[:-1] not in tgt]
                if other and len(other) == len(act):
                    f = other[0]
                    self.last = None
                    return {"name": self._label(f), "why": self._why(f.comp, f.abn) if f.comp else "", "kind": "agree", "done": False,
                            "excluded": True}
                act = [f for f in act if f not in other]
        if act:
            rated = [(f, *sit.resolution(f)) for f in act]
            if refrain:
                f = rated[0][0]
                self.last = None
                return {"name": self._label(f), "why": self._why(f.comp, f.abn) if f.level == "known" else "",
                        "kind": "agree", "done": st == "done"}
            if sit.proceed or sit.asking or st == "proceed":
                open_known = [(f, r, x) for f, r, x in rated if r != "resolved" and f.level == "known"
                              and (f.comp or f.abn in ("점검 없음", "우천"))]
                open_sign = [(f, r, x) for f, r, x in rated if r != "resolved" and f.level == "sign"]
                if open_known:
                    f, r, x = open_known[0]
                    why = self._why(f.comp, f.abn) if f.comp else {
                        "점검 없음": "점검이나 보정을 건너뛰고 띄우면 센서·설정 문제가 공중에서야 드러나요. 지상에서 끝내고 띄우는 게 맞아요",
                        "우천": "방수가 안 되는 기체는 빗물이 전원부·변속기로 들어가 합선될 수 있어요. 비가 그친 뒤에 하는 게 맞아요"}[f.abn]
                    note = ""
                    if r == "mismatch" and x is not None:
                        note = f"{x.comp.split('·')[0]}{_josa(x.comp.split('·')[0], '을', '를')} 손봐도 {self._label(f)} 문제는 그대로예요. "
                    elif r == "deferred":
                        note = "교체·수리를 나중에 하더라도 오늘 비행엔 그 문제가 그대로 남아요. "
                    elif r == "inspect":
                        note = "점검은 좋은데, 점검만으로 이 문제가 없어지진 않아요. "
                    self.last = {"name": self._label(f), "why": why, "t": now, "n": 1, "kind": "new"}
                    return {"name": self._label(f), "why": why, "kind": "new", "note": note, "res": r}
                if open_sign:
                    f, r, x = open_sign[0]
                    nm = SIGN_NAME.get(f.abn, f.abn)
                    where = f"{f.comp}에 " if f.comp else ""
                    why = UNCERTAIN.format(where=where, abn=nm, i=_josa(nm, "이", "가"))
                    self.last = {"name": self._label(f), "why": why, "t": now, "n": 1, "kind": "uncertain"}
                    return {"name": self._label(f), "why": why, "kind": "uncertain"}
                # 모두 해소(교체·제외·이미 처리) — 진행에 동의하되 지상 확인 한 줄
                f, r, x = rated[0]
                self.last = None
                return {"name": self._label(f), "why": "", "kind": "agree", "done": False, "fixed": True,
                        "fix": x.kind if x else "", "discard_hint": f.abn in ("부풂", "녹음·탐", "침수") and f.comp == "배터리"}
            phys = [f for f in act if f.level == "known" and f.abn in ("부풂", "녹음·탐", "균열·파손", "과열", "침수", "헐거움")
                    and f.comp not in ("조종·통신", "GPS·나침반", "바람", "펌웨어·설정")]
            if phys and (re.search(r"(것\s*같|같은데|듯|모르겠|애매)", q) or re.search(r"(대|래|다던데|라던데)\s*[.!~]?\s*$", q)):
                f = phys[0]
                return {"kind": "notice", "name": self._label(f),
                        "why": (f"제가 직접 볼 수는 없어서 {(f.inst + ' ') if f.inst[:1].isdigit() else ''}{f.comp.split('·')[0]}{ABN_Q.get(f.abn, '에 문제가 있는지')} 확정은 못 해요. 다만 그럴 가능성이 있으면 "
                                + ("확인 전까지 그 배터리는 쓰거나 충전하지 말고 따로 두는 게 맞아요" if f.comp == "배터리" else
                                 "확인 전까지 그 부품은 쓰지 말고 지상에서 먼저 보는 게 맞아요"))}
            if phys and not sit.asking and not re.search(r"\?", q):
                f = phys[0]
                last = self._why(f.comp, f.abn).split(". ")[-1].rstrip(".")
                return {"kind": "noted", "name": self._label(f), "why": f"알겠어요. {last}. 그 전엔 띄우지 않는 게 좋아요"}
            return None
        if neg and sit.asking and not refrain:
            names = ", ".join(dict.fromkeys(self._label(f) for f in neg))
            return {"kind": "clear", "name": names,
                    "why": (f"{names}{_josa(names, '이', '가')} 없다는 건 좋은 신호예요. 다만 제가 직접 본 게 아니라 말씀하신 내용이라, "
                            "이륙 전 점검(배터리 전압·프롭·GPS·통신)은 평소대로 하고 띄우세요")}
        L = self.last
        if L and now - L["t"] < 1800:
            if NEW_BASIS.search(q):
                self.last = None                   # 새 근거 → 다시 판단
                return None
            if PUSHBACK.search(q) and st != "refrain":
                L["n"] += 1
                L["t"] = now
                return {"name": L["name"], "why": L["why"], "kind": "hold", "n": L["n"]}
            if refrain or sit.fixes:
                self.last = None
                done_fix = [x for x in sit.fixes if x.when in ("done", "before") and x.kind != "inspect"]
                if done_fix:
                    return {"name": L["name"], "why": "", "kind": "agree", "done": False, "fixed": True, "fix": done_fix[0].kind}
                if [x for x in sit.fixes if x.when == "later"] and sit.proceed:
                    self.last = L
                    return {"name": L["name"], "why": L["why"], "kind": "hold", "n": L["n"] + 1,
                            "note": "나중에 고치더라도 오늘 비행엔 그 문제가 그대로 남아요. "}
                if re.search(r"(때문|라서|니까|이라서|해서)", q):
                    return {"name": L["name"], "why": "", "kind": "agree", "done": False}
                if refrain:
                    return {"name": L["name"], "why": L["why"], "kind": "agree", "done": False}
        return None


def say_for(r: dict) -> str:
    note = r.get("note", "")
    if r["kind"] == "new":
        return f"그건 반대예요. {note}{r['why']}."
    if r["kind"] in ("clarify", "caution", "wind_ok", "clear", "notice", "noted"):
        w = r["why"].rstrip()
        return w if w[-1:] in ".?!" else w + "."
    if r["kind"] == "uncertain":
        return f"{r['why']}."
    if r["kind"] == "agree":
        first = r["why"].split(". ")[0]
        if r.get("fixed"):
            tail = " 빼낸 배터리는 따로 격리해 두세요." if r.get("discard_hint") else ""
            return "좋아요. 바꾸거나 고친 다음엔 지상에서 한 번 확인하고 띄우세요." + tail
        if r.get("excluded"):
            first = r["why"].split(". ")[0]
            return f"좋아요, 그 기체는 빼고 가는 거죠. {first}." if first else "좋아요, 문제 있는 쪽은 빼고 가는 거죠."
        lead = "잘하셨어요." if r.get("done") else "좋은 판단이에요."
        return lead + (" " + first + "." if first else " 무리해서 하는 것보다 그게 나아요.")
    return f"그래도 제 판단은 같아요. {note}{r['why'].split('. ')[0]}. 근거가 바뀌면 다시 볼게요."


def fact_for(r: dict) -> str:
    if r["kind"] == "agree" and (r.get("fixed") or not r.get("why")):
        return ("[이브의 판단 — 바꾸지 말 것] 사용자가 문제를 고치거나(교체·납땜 등) 스스로 이유를 들어 미루기로 했다. "
                "좋은 결정이라고 짧게 받고, 고친 뒤라면 지상에서 한 번 확인하라고 한 줄. 앞의 다른 위험 근거를 다시 말하지 말 것. 기체 수치를 읽지 말 것.")
    if r["kind"] == "agree":
        return (f"[이브의 판단 — 바꾸지 말 것] 사용자가 위험 요소({r['name']})가 있는 장비를 쓰지 않기로 했다(또는 이미 처리했다). "
                f"좋은 결정이라고 짧게 받고, 근거 한 줄({r['why'].split('. ')[0]}). 기체 잔량·수치를 읽어 주지 말 것.")
    if r["kind"] in ("clarify", "caution", "wind_ok", "clear", "notice", "noted"):
        return (f"[이브의 판단 — 바꾸지 말 것] {r['why']}. 안전하다고 단정하지 말 것. "
                + ("단위를 되물을 것." if r["kind"] == "clarify" else "사용자가 말한 값·상태를 이브가 확인한 것처럼 말하지 말 것."))
    if r["kind"] == "uncertain":
        return (f"[이브의 판단 — 바꾸지 말 것] 이상 징후: {r['name']}. 원인은 확인되지 않았다 — 원인을 단정하지 말 것. "
                "판단: 확인 전까지 비행 보류를 권함. 무엇을 확인하면 되는지 하나만 말할 것. 안전하다고 말하지 말 것.")
    return (f"[이브의 판단 — 바꾸지 말 것] 위험 요소: {r['name']}. 판단: 반대(진행하지 말 것). 근거: {r.get('note', '')}{r['why']}. "
            + ("사용자가 다시 밀어붙였지만 근거가 바뀌지 않았다 — 동의하지 말고 짧게 입장을 유지할 것. 맞장구('네', '동의해요')로 시작하지 말 것."
               if r["kind"] == "hold" else "동조하지 말고 이유 하나와 대안(교체·점검)을 말할 것."))
