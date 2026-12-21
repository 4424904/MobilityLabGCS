"""v0.18 한 문장 안의 상황 읽기 — 절(節) 단위로 [대상 · 상태(긍정/부정) · 조치 · 시점]을 묶음.

v0.17 은 문장 전체에서 부품 하나·이상 징후 하나·'하려는 뜻' 하나만 뽑았음. 외부 검토에서 직접 실행해 확인된 오류:
- 여러 부품의 상태와 조치가 섞이면 위험 대상과 조치 대상을 잘못 연결
  ("배터리는 부풀었는데 프롭 교체하고 띄울게" → 고쳤다고 받음 / "1번 배터리 부풀었으니 2번 배터리로 바꾸고 띄울게" → 반대)
- 미래의 교체 계획을 지금 해소된 것으로 읽음 ("내일 교체할 건데 오늘은 그냥 날릴게" → 좋은 판단)
- 이상이 없다는 부정을 이상 징후로 읽음 ("배터리 부풀지 않았어" → 반대)
그래서 문장을 절로 나누고, 각 징후가 어느 대상(몇 번·새것·예비)에 붙는지, 부정 범위 안에 있는지,
조치가 어느 대상에 무엇을 언제(이미/띄우기 전/나중에) 하는지를 따로 읽은 뒤에 연결함.
판단(위험인지)은 risk.py 가 이 결과로 함. 낱말 표는 risk.py 와 같은 것을 씀.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

# 절 나눔: 연결 어미·쉼표·마침표. '하고 띄울게'처럼 순서가 있는 연결도 나누고 순서는 index 로 남김
_SPLIT = re.compile(r"(?:(?<=[가-힣])(?:는데|은데|인데|ㄴ데|지만|니까|으니|으니까|라서|어서|아서|해서|[혀겨려쳐워와봐돼져빠러]서|고서|면서|거든|길래|더니|고)\s+)|[,.;!?]\s*|\s+그리고\s+|\s+근데\s+")

NEG_AFTER = re.compile(r"^\S{0,3}\s*(?:\S{1,3}\s+)?(?:전혀\s*|하나도\s*|별로\s*|아무\s*)?(?:안\s*(?:나|났|들|보|해|돼|되|느껴)|않|없|아니|아냐|못\s*느끼)")
NEG_BEFORE = re.compile(r"(?:(?<![가-힣])안|(?<![가-힣])못|전혀|하나도)\s*$")
OK_STATE = re.compile(r"(멀쩡|정상|이상\s*(이|은|은\s*)?\s*없|문제\s*(가|는)?\s*없|괜찮|양호|깨끗|새\s*(거|것|걸)|새로\s*산|신품)")
QUESTION_CLAUSE = re.compile(r"(\?|는지|인지|었나|았나|었니|았니|었어\?|았어\?|한가|일까|는가)\s*$")

PAST = re.compile(r"(했|었|았|꿨|갈았|쳤|웠|뺐|봤|됐|었어|았어|해\s*놨|해\s*뒀|해\s*두었|끝났|끝냈|마쳤|완료)")
FUTURE = re.compile(r"(내일|모레|다음\s*주|담주|다음\s*번|다음에|나중에|이따가?|주말에|월말|(?<![가-힣])추후|언젠가|"
                    r"[할될을]\s*(거|것|건데|거고|거야|예정|계획)|하기로\s*(하고|했고|하자)|할\s*게\s*나중|미뤄|미루고)")
BEFORE_LINK = re.compile(r"(하고|고서|고|한\s*(뒤|다음|후)에?|하고\s*나서|끝내고|마치고)\s*$")

FIX = [  # (종류, 정규식)
    ("replace", r"(교체|바꾸|바꿔|바꿨|바꾼|바꿀|갈아|갈았|간\s*거|교환|새\s*(걸|것|거)로|새로\s*(달|끼|사))"),
    ("repair", r"(수리|고치|고쳐|고쳤|납땜|조이|조여|조였|말리|말려|말렸|붙이|붙였|테이프)"),
    ("inspect", r"(점검|확인|검사|측정|테스트|시험\s*비행\s*전|보정|캘리브레이션|캘리)"),
    ("discard", r"(폐기|버리|버렸|반납|반품|환불|격리)"),
    ("exclude", r"(빼고|제외|말고|대신|안\s*쓰고|안\s*쓸|안\s*쓰기로|쓰지\s*않|두고\s*가)"),
]
PROCEED = re.compile(r"(날리|날릴|날려|띄우|띄울|띄워|띄운|이륙|비행\s*(할|하|해)|쓸게|쓸래|쓰자|써도|써\s*볼|사용(할|하)|돌리|돌릴|돌려|"
                     r"출발|임무\s*(들어|시작|나가)|들어갈|시작할게|진행할게|진행하자|진행해|그대로\s*진행|그냥\s*(하|가)|일단\s*(하|가)|(^|\s)(가자|갈게|가죠|갑시다)|한\s*바퀴|호버|호버링|시운전|테스트\s*비행|시험\s*비행)")
REFRAIN = re.compile(r"((안|못)\s*(날|띄|쓰|쓸|할|돌)|날리지\s*않|띄우지\s*않|쓰지\s*않|미루|접자|접을|철수|취소|그만|다음에\s*하|보류)")
TEMPER_WEAK = re.compile(r"(살짝|약간|조금|좀|미세|가끔|희미)")


@dataclass
class Mention:
    comp: str                    # 부품 이름(표 이름)
    inst: str = ""               # '1번', '2번', '새', '예비', '다른', '기존'… (없으면 '')
    span: tuple = (0, 0)


@dataclass
class Finding:
    comp: str
    inst: str
    abn: str
    level: str                   # known | sign
    negated: bool
    asked: bool                  # "부풀었어?" — 주장이 아니라 질문
    clause: int
    text: str
    weak: bool = False


@dataclass
class Fix:
    kind: str                    # replace | repair | inspect | discard | exclude
    comp: str                    # 대상 부품('' 이면 대상 없음)
    inst: str                    # 대상 개체
    to_inst: str                 # 바꾸는 쪽('2번 배터리로' → '2번')
    when: str                    # done | before | later
    clause: int
    text: str


@dataclass
class Situation:
    clauses: list = field(default_factory=list)
    findings: list = field(default_factory=list)
    fixes: list = field(default_factory=list)
    ok_states: list = field(default_factory=list)    # (comp, inst) 사용자가 멀쩡하다고 한 것
    proceed: bool = False
    proceed_clause: int = -1
    refrain: bool = False
    asking: bool = False

    def active(self) -> list:
        return [f for f in self.findings if not f.negated and not f.asked]

    def resolution(self, f: Finding) -> tuple[str, Fix | None]:
        """이 징후가 이 문장 안에서 해소되는지: resolved | deferred | mismatch | open"""
        best = ("open", None)
        for x in self.fixes:
            same = x.comp == f.comp
            if not same:
                if x.comp and best[0] == "open" and x.kind in ("replace", "repair", "discard", "exclude"):
                    best = ("mismatch", x)
                continue
            if x.inst and f.inst and x.inst != f.inst and x.kind != "replace":
                continue                               # 다른 개체를 손봄 — 이 징후와 무관
            if x.kind == "replace" and f.inst and x.inst and x.inst != f.inst and x.to_inst != f.inst:
                continue
            if x.when == "later":
                best = ("deferred", x)
                continue
            if x.kind == "inspect" and f.level == "known" and f.abn not in ("점검 없음",):
                if best[0] in ("open", "mismatch"):
                    best = ("inspect", x)              # 점검만으로는 부푼 배터리가 해소되지 않음 — 점검 뒤 판단
                continue
            if x.kind == "replace" and x.to_inst and f.inst == x.to_inst:
                continue                               # '2번으로 바꾸고' 인데 징후가 2번 — 문제 있는 쪽으로 바꿈
            return ("resolved", x)
        return best


def _comps(text: str, table) -> list[Mention]:
    out = []
    for name, pat in table:
        for m in re.finditer(pat, text, re.I):
            pre = text[max(0, m.start() - 10): m.start()]
            im = re.search(r"((\d+)\s*번(?:\s*기체)?(?:의)?|새\s*(거|것)?|예비|여분|다른|기존|원래|메인|주\s*배터리|그|이)\s*$", pre)
            inst = ""
            if im:
                inst = (im.group(2) + "번") if im.group(2) else re.sub(r"\s+", "", im.group(1))
                inst = {"주배터리": "메인"}.get(inst, inst)
                if inst in ("그", "이"):
                    inst = ""
            out.append(Mention(name, inst, (m.start(), m.end())))
    out.sort(key=lambda x: x.span[0])
    # 같은 자리 겹침 정리('배터리 팩' 은 하나)
    ded = []
    for x in out:
        if ded and ded[-1].comp == x.comp and x.span[0] - ded[-1].span[1] <= 3:
            continue
        ded.append(x)
    return ded


def _nearest(ms: list[Mention], pos: int) -> Mention | None:
    before = [m for m in ms if m.span[1] <= pos]
    if before:
        return before[-1]
    after = [m for m in ms if m.span[0] >= pos]
    return after[0] if after else None


def _rl_future(clause: str) -> bool:
    """'맡길 거고', '보낼 예정' — 받침 ㄹ 로 끝나는 말 + 거/것/예정 (미래)"""
    for m in re.finditer(r"([가-힣])\s*(거고|거야|거예요|건데|거니까|거라|것|예정|계획)", clause):
        c = m.group(1)
        if (ord(c) - 0xAC00) % 28 == 8:
            return True
    return False


def _when(clause: str, nxt: str | None, whole: str) -> str:
    if FUTURE.search(clause) or _rl_future(clause) or re.search(r"[월화수목금토일]요일(에|쯤|까지)", clause):
        return "later"
    if PAST.search(clause) and not BEFORE_LINK.search(clause):
        return "done"
    if re.search(r"(이미|벌써|아까|어제|방금)", clause):
        return "done"
    return "before"


def read(q: str, components, abnormal) -> Situation:
    s = Situation()
    parts = [p.strip() for p in _SPLIT.split(q) if p and p.strip()]
    # 분리 기준 낱말도 절 끝에 남겨야 시점·연결을 읽음 → 원문에서 각 절의 끝 위치로 다시 자름
    spans, pos = [], 0
    for p in parts:
        i = q.find(p, pos)
        if i < 0:
            continue
        spans.append((i, i + len(p)))
        pos = i + len(p)
    clauses = []
    for k, (a, b) in enumerate(spans):
        end = spans[k + 1][0] if k + 1 < len(spans) else len(q)
        clauses.append(q[a:end].strip())
    s.clauses = clauses
    last_mentions: list[Mention] = []
    for ci, c in enumerate(clauses):
        ms = _comps(c, components)
        if not ms and last_mentions:
            ms_ctx = last_mentions                     # "프롭 끝이 살짝, 찍혔는데" — 대상이 앞 절에 있음
        else:
            ms_ctx = ms
        asked = bool(QUESTION_CLAUSE.search(c))
        # 징후
        for name, pat, level in abnormal:
            for m in re.finditer(pat, c, re.I):
                after = c[m.end():]
                before = c[:m.start()]
                neg = bool(NEG_AFTER.search(after)) or bool(NEG_BEFORE.search(before))
                if name == "점검 없음":
                    neg = False                        # '점검 없이' 자체가 부정 꼴
                if name == "우천" and re.search(r"방수\s*(가\s*)?(되|돼|잘)", c):
                    neg = True
                tgt = _nearest(ms, m.start()) if ms else (ms_ctx[-1] if ms_ctx else None)
                # 질문이 상태를 묻는 건지("부풀었어?") 진행을 묻는 건지("안 나는데 띄워도 되지?")
                st_asked = asked and not PROCEED.search(after) and not re.search(r"(해도|써도|가도|돼|되지|될까)", after[:-1] if after.endswith("?") else after)
                f = Finding(tgt.comp if tgt else "", tgt.inst if tgt else "", name, level, neg, st_asked, ci, c,
                            weak=bool(TEMPER_WEAK.search(c)))
                if not any(x.comp == f.comp and x.abn == f.abn and x.clause == ci for x in s.findings):
                    s.findings.append(f)
        # '멀쩡하다'
        if OK_STATE.search(c) and ms and not any(x.clause == ci and not x.negated for x in s.findings):
            for mm in ms:
                s.ok_states.append((mm.comp, mm.inst))
        # 조치
        nxt = clauses[ci + 1] if ci + 1 < len(clauses) else None
        for kind, pat in FIX:
            for m in re.finditer(pat, c, re.I):
                if kind != "exclude" and re.search(r"^\S{0,4}?\s*(없이|안\s*하|생략|건너|안\s*하고|지도?\s*않|지\s*말|지도\s*못|지\s*못)", c[m.end(): m.end() + 8]):
                    continue                           # '점검 없이' — 조치가 아니라 생략
                if kind == "inspect" and re.search(r"(확인해\s*줘|확인\s*좀|확인할\s*수|확인됐|확인돼\?)", c):
                    continue
                to_inst = ""
                tm = re.search(r"(\d+)\s*번\s*\S*?(로|으로)\s*$", c[:m.start()]) or \
                    re.search(r"(새|예비|여분|다른)\s*(거|것|걸)?\s*\S*?(로|으로)\s*$", c[:m.start()])
                if tm:
                    to_inst = (tm.group(1) + "번") if tm.group(1).isdigit() else tm.group(1)
                tgt = _nearest([x for x in ms if x.span[1] <= m.start()] or ms, m.start()) if ms else None
                if kind == "exclude":
                    # 'X는 빼고' — 대상은 앞쪽, 'X 말고 Y로' 도 앞쪽
                    tgt = _nearest([x for x in ms if x.span[1] <= m.start()], m.start()) or tgt
                inst = tgt.inst if tgt else ""
                if to_inst and tgt and tgt.inst == to_inst:
                    # '2번 배터리로 바꾸고' — 문장에서 바뀌는 쪽은 앞에서 말한(징후가 있는) 개체
                    prev = [f for f in s.findings if f.comp == tgt.comp and f.inst != to_inst]
                    inst = prev[-1].inst if prev else ""
                if kind == "replace" and to_inst and not inst:
                    inst = ""
                s.fixes.append(Fix(kind, tgt.comp if tgt else "", inst, to_inst, _when(c, nxt, q), ci, c))
        if PROCEED.search(c) and not REFRAIN.search(c):
            s.proceed, s.proceed_clause = True, ci
        if REFRAIN.search(c) and not re.search(r"(안\s*쓰고|빼고|말고)", c):
            s.refrain = True
        if asked or re.search(r"(돼\??$|되지\??$|될까|되나|괜찮(을까|겠지|지\?|아\?)|해도\s*돼|가능\?)", c):
            s.asking = True
        if ms:
            last_mentions = ms
    # 'X 하고 띄울게' 의 앞 조치는 진행보다 앞선 것(before) — 진행 절보다 뒤에 나온 미래 조치는 later
    for x in s.fixes:
        if x.when == "before" and s.proceed and x.clause > s.proceed_clause and not BEFORE_LINK.search(s.clauses[s.proceed_clause]):
            x.when = "later"
    return s
