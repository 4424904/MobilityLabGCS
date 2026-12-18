"""대화 갈래(주제) 기억 — v0.13.

사람은 이야기하다 다른 데로 샜다가 "아까 그 얘기로 돌아가서"라고 돌아옵니다. 작업 중에 말을 걸었다가
"아 맞다, 아까 그거"라고 이어 가기도 합니다. 짧은 대화 기록(최근 40개 메시지)은 길어지면 앞부분이 잘리고,
'그 얘기'가 어느 얘기인지 AI 가 매번 추측해야 했습니다.

여기서는 사용자 말의 핵심 낱말로 대화를 갈래로 묶어 두고(최근 12갈래, 갈래마다 마지막 3번의 주고받음),
돌아가자는 말이 나오면 가장 맞는 이전 갈래를 찾아 AI 에게 그 내용(실제로 오간 말)을 알려 줍니다.
이 파일은 세션 동안만 메모리에 둡니다(장기 기억은 기존 기억 계층).
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass, field

RETURN_CUE = re.compile(r"(아까|어제|지난번|저번|어디까지\s*(했|얘기|이야기)|다시\s*(그|돌아)|돌아가(서|자|면)|그\s*얘기|그\s*이야기|하던\s*(얘기|이야기|거)|그건\s*그렇고|아\s*맞다|참\s*그리고|"
                        r"이어서|얘기\s*하다\s*말|하다\s*말았|아까\s*그거|원래\s*하던)")
STOP = {"어제", "지난번", "저번", "어디까지", "했더라", "했지", "그거", "이거", "저거", "아까", "다시", "얘기", "이야기", "그냥", "진짜", "정말", "근데", "그런데", "그리고", "오늘", "지금", "이제", "그럼",
        "우리", "내가", "너는", "이브", "이브야", "하던", "돌아가서", "계속", "아니", "그래", "맞다", "어떻게", "뭐야", "있어", "없어", "했어",
        "해줘", "좋아", "같아", "생각", "어때", "근데요", "그건", "그렇고", "이어서", "하다", "말았던"}


def terms(text: str) -> set[str]:
    words = re.findall(r"[가-힣A-Za-z0-9]{2,}", (text or "").lower())
    out = set()
    for w in words:
        w = re.sub(r"(은|는|이|가|을|를|에|에서|으로|로|랑|이랑|하고|도|만|이야|야|이에요|예요|인데|이지|지)$", "", w)
        if len(w) >= 2 and w not in STOP:
            out.add(w)
    return out


@dataclass
class Thread:
    tid: int
    terms: set = field(default_factory=set)
    turns: list = field(default_factory=list)     # (user, eve)
    first_t: float = field(default_factory=time.time)
    last_t: float = field(default_factory=time.time)
    kind: str = ""

    def best_turn(self) -> tuple:
        """회상에 쓸 주고받음 — 할 일 추가 같은 명령 확인보다 실제 이야기가 오간 턴"""
        talk = [t for t in self.turns if not re.search(r"(추가해|해\s*줘|저장해|켜|꺼)", t[0])]
        return (talk or self.turns)[-1]

    def label(self) -> str:
        first = self.turns[0][0] if self.turns else ""
        return re.sub(r"\s+", " ", first)[:40]


class Threads:
    def __init__(self, keep: int = 12):
        self.keep = keep
        self.items: list[Thread] = []
        self.cur: Thread | None = None
        self._n = 0

    def _new(self, tm: set, kind: str) -> Thread:
        self._n += 1
        th = Thread(self._n, set(tm), kind=kind)
        self.items.append(th)
        self.items = self.items[-self.keep:]
        return th

    def find_return(self, q: str) -> Thread | None:
        """돌아가자는 말이면 돌아갈 갈래 (지금 갈래 말고). 단서가 없으면 None"""
        if not RETURN_CUE.search(q or "") or len(self.items) < 2:
            return None
        allt = set().union(*(t.terms for t in self.items)) if self.items else set()
        qt = terms(RETURN_CUE.sub(" ", q)) & allt          # 예전 갈래에 나온 낱말만 단서로
        cands = [t for t in self.items if t is not self.cur and t.turns]
        if not cands:
            return None
        if qt:
            best = max(cands, key=lambda t: (len(qt & t.terms), t.last_t))
            if qt & best.terms:
                return best
        # 낱말 단서가 없으면("아까 하던 얘기 계속") — 지금 갈래 바로 전의 갈래
        return cands[-1] if not qt else None

    def observe(self, q: str, a: str, kind: str = "") -> None:
        """한 번의 주고받음을 갈래에 붙임 (가벼운 맞장구·짧은 말은 지금 갈래에)"""
        tm = terms(q)
        ret = self.find_return(q)
        if ret is not None:
            self.cur = ret
        elif self.cur is None or (tm and len(q.strip()) > 6 and not (tm & self.cur.terms) and kind not in ("banter_reply", "retract")):
            self.cur = self._new(tm, kind)
        th = self.cur
        if kind == "retract":
            th.kind = "retract"            # 농담이라고 철회한 이야기 갈래 — 요약·회상에서 사실로 쓰지 않음
        th.terms |= tm | set(list(terms(a))[:6])
        th.turns = (th.turns + [(q[:160], a[:200])])[-3:]
        th.last_t = time.time()

    def memo(self, q: str) -> str:
        th = self.find_return(q)
        if th is None:
            return ""
        mins = max(1, int((time.time() - th.last_t) / 60))
        lines = " / ".join(f"사용자 '{u[:70]}' → 이브 '{e[:80]}'" for u, e in th.turns)
        return (f"[돌아온 이야기 — {mins}분 전 '{th.label()}' 이야기로 돌아가려는 것 같다(추정). 실제로 오간 말:] {lines}. "
                "그 이야기를 이어서 말하고, 처음부터 다시 설명하지 말 것.")


def dump(th: "Threads") -> str:
    """재시작 뒤에도 '어제 그 얘기'로 돌아갈 수 있게 저장 (최근 갈래·실제로 오간 말만)"""
    import json
    return json.dumps([{"tid": t.tid, "terms": sorted(t.terms)[:40], "turns": t.turns, "first_t": t.first_t, "last_t": t.last_t,
                        "kind": t.kind} for t in th.items], ensure_ascii=False)


def load(th: "Threads", raw: str, max_age_days: float = 14) -> None:
    import json
    try:
        items = json.loads(raw or "[]")
    except ValueError:
        return
    now = time.time()
    for d in items:
        if now - float(d.get("last_t", 0)) > max_age_days * 86400:
            continue
        t = Thread(int(d["tid"]), set(d.get("terms", [])), [tuple(x) for x in d.get("turns", [])],
                   float(d.get("first_t", now)), float(d.get("last_t", now)), d.get("kind", ""))
        th.items.append(t)
        th._n = max(th._n, t.tid)
    th.items = th.items[-th.keep:]
    th.cur = None                       # 새 세션은 새 갈래에서 시작
