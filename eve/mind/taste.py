"""v0.14 이브의 일관된 취향 — 가벼운 선택에서 '취향 차이죠'로 빠지지 않고 하나를 고르고, 다음에도 같은 걸 고름.

- 고른 결과는 memory.db meta 'eve.choices' 에 남고(재시작·모델 교체 후에도 유지), 기억 목록에는 종류 'self'
  ("이브의 선택")로 보여 사용자가 보고 지울 수 있다. 지우면 다음에 다시 고른다.
- 처음 고를 때는 이브의 기준(persona 의 관점: 여유·정리·근거)에 맞는 단서가 있으면 그쪽, 없으면 선택지 이름으로 정해지는
  고정 규칙(같은 선택지면 언제나 같은 답)으로 고른다. 무작위가 아니므로 어떤 AI 모델을 써도 같은 선택이 유지된다.
- 사람처럼 '맛있다'는 감각을 주장하지 않도록, 이유는 판단 기준으로 말하게 한다 (memo 에 이유 단서를 함께 줌).
"""
from __future__ import annotations

import hashlib
import json
import re
import time

SPLIT = re.compile(r"\s*(?:이랑|랑|하고|vs\.?|VS\.?|아니면|or|,|/)\s*")
TAIL = re.compile(r"\s*(중에?|중\s*에)?\s*(뭐|어느|어디|어떤|뭘)?\s*(것|거|게|가)?\s*(먹|마시|마실|골라|할까|갈까|가|나아|좋|낫).*$")
LEAD = re.compile(r"^((오늘|지금|점심|저녁|아침|야식|간식|이번엔?|이번\s*주말엔?|주말엔?|우리)\s*(은|는|에|엔)?\s*)+")
VERB_PAIR = re.compile(r"^(\S+)\s+(마실까|먹을까|할까|갈까|볼까)\s+(\S+)\s+\2$")

# 이브의 기준과 맞닿는 단서 (판단 기준으로 설명할 수 있는 것)
LEANS = [
    (re.compile(r"(국물|따뜻|뜨거|짬뽕|국밥|라면|찌개|탕)"), "따뜻한 쪽이 오후 집중력에 낫다는 쪽"),
    (re.compile(r"(아메리카노|커피|녹차)"), "단순하고 오래 가는 쪽"),
    (re.compile(r"(정리|계획|미리|체크리스트|일찍)"), "미리 정리해 두는 쪽"),
    (re.compile(r"(산|바다|공원|산책)"), "바람 상태를 직접 볼 수 있는 쪽"),
]


def options(text: str) -> list[str]:
    """'짜장 짬뽕 뭐 먹지?' / '산이랑 바다 중에 어디가 좋아?' → 선택지"""
    t = re.sub(r"[?？!.~ㅋㅎ]+", " ", text).strip()
    vp = VERB_PAIR.match(LEAD.sub("", t))
    if vp:                                  # '커피 마실까 차 마실까'
        return [vp.group(1), vp.group(3)]
    t = re.sub(r"\s*중에?\s*(어디|뭐|어느|어떤)\S*.*$", "", t)
    t = TAIL.sub("", t)
    t = LEAD.sub("", t)
    parts = [p.strip() for p in SPLIT.split(t) if p.strip()]
    if len(parts) < 2:
        ws = t.split()
        # 낱말만 나열한 선택("짜장 짬뽕")만 — 감탄사·동사·때를 나타내는 말이 섞이면 선택지가 아님 ("아 맞다 점심 뭐 먹지")
        if 2 <= len(ws) <= 3 and all(2 <= len(w) <= 6 or w in ("차", "산", "물", "빵", "밥", "술", "떡") for w in ws) and \
                not any(re.search(r"(다|요|지|까|네|아|어|음|점심|저녁|아침|야식|간식|오늘|내일|맞다)$", w) and w not in ("짜장", "피자", "파스타", "라자냐") for w in ws):
            parts = ws
    pm = re.findall(r"(\S+?)파(?:야|냐|예요|에요|임|인지)?(?=\s|$)", t)
    if len(pm) >= 2:                        # '커피파야 차파야' → 커피, 차
        parts = pm
    parts = [re.sub(r"^(이브는|너는|넌|이브)\s*", "", p) for p in parts]
    parts = [re.sub(r"(이|가|을|를|은|는)$", "", p) if len(p) > 2 else p for p in parts]
    parts = [p for p in parts if 1 <= len(p) <= 12]
    # v0.17 '배고프다, 간식 뭐 먹지?' — 쉼표 앞 혼잣말·때 낱말은 선택지가 아님 (H4 실측: "저는 배고프다요")
    parts = [p for p in parts if not re.search(r"(다|네|지|까|어|아|야|죠|요)$", p) or p in ("짜장", "피자", "파스타", "라자냐", "소바", "우동")]
    parts = [p for p in parts if p not in ("간식", "점심", "저녁", "아침", "야식", "오늘", "내일", "메뉴", "뭐", "음료")]
    return parts[:4] if 2 <= len(parts) <= 4 else []


def _key(opts: list[str]) -> str:
    return "|".join(sorted(o.replace(" ", "") for o in opts))


class Taste:
    def __init__(self, memory):
        self.memory = memory

    def _load(self) -> dict:
        try:
            return json.loads(self.memory.meta_get("eve.choices", "{}") or "{}")
        except ValueError:
            return {}

    # v0.17 보기 없이 "점심 뭐 먹지?" — 작은 모델은 고르지 못하고 답 방식 지시를 옮겨 적음(실측). 이브가 하나를 고름:
    # 같은 날 같은 끼니는 같은 선택(물어볼 때마다 바뀌지 않게), 최근에 사용자가 먹었다고 한 건 피함
    MEALS = {"아침": ["토스트", "김밥", "샌드위치", "누룽지", "요거트에 과일"],
             "점심": ["김치찌개", "국밥", "비빔밥", "칼국수", "제육볶음", "돈가스", "쌀국수", "냉면"],
             "저녁": ["삼겹살", "된장찌개", "초밥", "닭갈비", "짬뽕", "순대국", "파스타", "부대찌개"],
             "간식": ["커피 한 잔", "붕어빵", "과일", "떡볶이", "아이스크림"]}

    def _open_choice(self, text: str) -> dict | None:
        if not re.search(r"(먹|메뉴|식사|배고|간식|야식)", text):
            return None
        hour = time.localtime().tm_hour
        meal = next((m for m in ("아침", "점심", "저녁", "간식") if m in text), None) or \
            ("간식" if "간식" in text or "야식" in text else ("아침" if hour < 10 else "점심" if hour < 15 else "저녁"))
        cands = list(self.MEALS[meal])
        try:
            recent = " ".join(m["text"] for m in self.memory.recent("fact", 20) + self.memory.recent("episode", 20)
                              if time.time() - (m.get("created") or 0) < 2 * 86400)
            cands = [c for c in cands if c not in recent] or cands
        except Exception:  # noqa: BLE001
            pass
        day = time.strftime("%Y%m%d")
        h = int(hashlib.sha1(f"{day}:{meal}".encode()).hexdigest(), 16)
        return {"options": [], "pick": cands[h % len(cands)], "why": "", "again": False, "open": meal}

    def choose(self, text: str, can_write: bool = True) -> dict | None:
        opts = options(text)
        if not opts:
            return self._open_choice(text)
        k = _key(opts)
        store = self._load()
        prev = store.get(k)
        if prev and prev.get("mid") and not self.memory.get(prev["mid"]):
            prev = None                    # 사용자가 기억 목록에서 지웠으면 다시 고름
        if prev:
            return {"options": opts, "pick": prev["pick"], "why": prev.get("why", ""), "again": True}
        pick, why = None, ""
        for pat, reason in LEANS:
            hits = [o for o in opts if pat.search(o)]
            if len(hits) == 1:
                pick, why = hits[0], reason
                break
        if pick is None:
            h = int(hashlib.sha1(k.encode()).hexdigest(), 16)
            pick = sorted(opts)[h % len(opts)]
        rec = {"pick": pick, "why": why, "t": time.time()}
        if can_write:
            try:
                m = self.memory.add("self", f"이브의 선택: {' vs '.join(opts)} → {pick}", importance=0.3, source="eve",
                                    confidence=1.0, tier="casual")
                rec["mid"] = m.get("id")
                store[k] = rec
                if len(store) > 200:
                    store = dict(sorted(store.items(), key=lambda kv: kv[1].get("t", 0))[-200:])
                self.memory.meta_set("eve.choices", json.dumps(store, ensure_ascii=False))
            except Exception:  # noqa: BLE001
                pass
        return {"options": opts, "pick": pick, "why": why, "again": False}
