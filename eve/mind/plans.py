"""v0.14 계획 → 결과 연결 (관계의 연속성).

사람 동료는 "다음 주 화요일에 화성에서 비행시험 해"를 들었으면, 그 다음 주에 "시험 끝났어!"라는 말을 듣고
"화요일 화성 시험이요? 잘 됐네요"라고 잇는다. 날짜가 지났는데 아무 말이 없으면 "그 시험은 어떻게 됐어요?"라고 묻는다.

- 계획: 사용자가 '앞으로 할 일'을 날짜와 함께 말하면(하기로 했어·할 거야·예정·잡혔어 + 내일/다음 주 화요일/12월 22일 …)
  계획으로 기록한다. 날짜는 말한 그날 기준으로 바로 날짜로 바꿔 둔다(다음 주에 들어도 같은 날).
- 결과: 사용자가 한 일을 들려주면(경험 보고 — register 'experience', 또는 성공/끝났/취소/연기) 핵심 낱말이 겹치고
  날짜가 맞는 열린 계획과 이어 붙인다. 이어 붙인 사실은 이브만 보는 메모로 AI 에 전달되고(말은 AI 가),
  기억 목록의 해당 계획에도 "→ 결과(12/23): …"가 붙는다.
- 후속 질문: 날짜가 지났는데 결과를 못 들은 계획은 다음 대화 때 한 번(또는 능동 대화로 한 번) 물어볼 거리로 넘긴다.
  두 번 묻지 않는다. 사용자가 "말하기 싫어/나중에"라고 하면 그 계획은 닫는다.
- 저장: memory.db meta 'plans' (최근 40개, 30일). 기억 목록의 '경험' 항목과 id 로 연결.
농담·장난(register literal=False)에서 나온 '계획'은 기록하지 않는다 ("내일 화성 가서 우주선 탈 거야 ㅋㅋ").
"""
from __future__ import annotations

import json
import re
import time

from .threads import terms

FUTURE = re.compile(r"(하기로|하려고|할\s*거|할\s*예정|예정이|예정이야|가기로|갈\s*거|가려고|잡혔|잡았|있어|있대|있음|있다|"
                    r"할게|해야\s*(해|돼|함)|기로\s*(결정\s*)?했|기로\s*결정|계획이|시작해|들어가)")
WHEN = re.compile(r"(내일|모레|글피|다음\s*주|담주|이번\s*주|다음\s*달|주말|[월화수목금토일]요일|\d{1,2}\s*월\s*\d{1,2}\s*일|\d{1,2}/\d{1,2})")
EVENT = re.compile(r"(시험|비행|발표|회의|미팅|출장|납품|점검|정비|교육|촬영|보고|제출|실증|테스트|인터뷰|면접|마감|심사|평가|계약|행사|전시|방문|"
                   r"여행|휴가|이사|병원|약속|운동|대회|세미나|워크숍|워크샵|오픈|출시|배포|런칭|데모)")
OUTCOME_GOOD = re.compile(r"(성공|통과|잘\s*(됐|끝났|했|마쳤)|무사히|붙었|해\s*냈|해냈|끝냈|마쳤|완료|합격|선정|따냈|이겼)")
OUTCOME_BAD = re.compile(r"(실패|망했|떨어졌|안\s*됐|날렸|추락|박살|탈락|졌어|엉망)")
OUTCOME_MOVED = re.compile(r"(취소|연기|미뤄|밀렸|미뤘|다음으로|다음\s*주로|못\s*갔|못\s*했)")
OUTCOME_ANY = re.compile(r"(했어|했다|했음|끝났|다녀왔|갔다\s*왔|하고\s*왔|마쳤|됐어|됐다)")
NO_TALK = re.compile(r"(말하기\s*싫|묻지\s*마|나중에\s*(얘기|말)|그\s*얘기\s*(그만|하지\s*마))")


def gist(text: str) -> str:
    """'다음 주 화요일에 화성에서 2차 비행시험 하기로 했어' → '화성에서 2차 비행시험'"""
    t = re.sub(r"(그리고|근데|아|참)\s+", "", text)
    t = WHEN.sub(" ", t)
    t = re.sub(r"(오전|오후)?\s*\d{1,2}\s*시(\s*\d{1,2}\s*분|\s*반)?", " ", t)
    t = re.sub(r"(^|\s)(오전|오후|아침|저녁|밤|점심|낮)(에|엔)?(?=\s)", " ", t)
    t = re.sub(r"\s+(해|가|봐|만나|하자|할\s*거야)\s*[.!~]*$", "", t.strip())
    t = re.sub(r"\s*(을|를)?\s*(하기로|가기로|하려고|할\s*거|갈\s*거|할\s*예정|예정|잡혔|잡았|있어|있대|있음|있다|할게|해야|기로)[^\s]*.*$", "", t)
    t = re.sub(r"^\s*(에|에는|엔|은|는)\s+", "", re.sub(r"\s+", " ", t)).strip(" .,~")
    t = re.sub(r"^(에|엔|까지|부터)\s*", "", t)
    t = re.sub(r"(\S{2,}?)(은|는)\s", r"\1 ", t, count=1)
    # v0.17 '초안 쓸게' → '초안 쓰기' (앞으로 할 일의 동사를 명사형으로)
    VERB = {"쓸": "쓰기", "할": "하기", "갈": "가기", "볼": "보기", "올": "오기", "만들": "만들기", "보낼": "보내기", "낼": "내기",
            "끝낼": "끝내기", "정리할": "정리하기", "확인할": "확인하기", "준비할": "준비하기", "들를": "들르기"}
    t = re.sub(r"(\S+)(게|래)$", lambda m: VERB.get(m.group(1), m.group(0)), t)
    return t[:40] or text[:40]


def _day(ts: float) -> str:
    lt = time.localtime(ts)
    return f"{lt.tm_mon}/{lt.tm_mday}({'월화수목금토일'[lt.tm_wday]})"


class Plans:
    def __init__(self, memory):
        self.memory = memory
        try:
            self.items: list[dict] = json.loads(memory.meta_get("plans", "[]") or "[]")
        except ValueError:
            self.items = []

    def _save(self):
        now = time.time()
        self.items = [p for p in self.items if now - p.get("said", now) < 30 * 86400][-40:]
        try:
            self.memory.meta_set("plans", json.dumps(self.items, ensure_ascii=False))
        except Exception:  # noqa: BLE001
            pass

    # ---------- 계획 기록 ----------
    @staticmethod
    def looks_like_plan(text: str) -> bool:
        """날짜가 있는 앞으로의 일인가 ('내일 오후에 편대 비행 테스트 해'처럼 '하기로' 없이 말해도)"""
        if re.search(r"[?？]\s*$|(할까|될까|어때|어떨까|뭐|언제|어디)\s*\??$", text):
            return False
        if not (WHEN.search(text) and EVENT.search(text)):
            return False
        if FUTURE.search(text):
            return True
        future_day = re.search(r"(내일|모레|글피|다음\s*주|담주|다음\s*달|이번\s*주\s*[월화수목금토일]요일)", text)
        past = re.search(r"(했|었|였|됐|끝났|왔)(어|다|음|지|네|는데)?\s*[.!~ㅋㅎ]*$", text)
        return bool(future_day and not past)

    def observe_plan(self, text: str, literal: bool = True, now: float | None = None, mid: int | None = None) -> dict | None:
        if not literal or not self.looks_like_plan(text):
            return None
        now = now or time.time()
        try:
            from ..work.todo import parse_due
            due = parse_due(text, now)
        except Exception:  # noqa: BLE001
            due = None
        if not due:
            if re.search(r"(다음\s*주|담주)", text):
                due = now + 7 * 86400
            elif re.search(r"이번\s*주", text):
                due = now + 3 * 86400
            elif "주말" in text:
                due = now + ((5 - time.localtime(now).tm_wday) % 7 or 7) * 86400
            else:
                return None
        what = re.sub(r"\s+", " ", text).strip().rstrip(".!~")[:90]
        tm = sorted(terms(what))
        for p in self.items:                  # 같은 계획을 다시 말한 경우 갱신
            if p["status"] == "open" and len(set(p["terms"]) & set(tm)) >= max(2, min(len(tm), len(p["terms"])) // 2):
                p.update(what=what, due=due, terms=tm, gist=gist(what))
                self._save()
                return p
        p = {"id": int(now * 1000) % 10**10, "what": what, "gist": gist(what), "due": due, "said": now, "terms": tm, "status": "open",
             "asked": 0, "outcome": "", "mid": mid}
        self.items.append(p)
        self._save()
        return p

    # ---------- 결과 연결 ----------
    def match_outcome(self, text: str, experience: bool, now: float | None = None, prefer: int | None = None) -> dict | None:
        """prefer: 이브가 방금 결과를 물어본 계획의 id — 생략된 말('아 그거 …')은 그 계획으로 먼저"""
        now = now or time.time()
        if NO_TALK.search(text):
            for p in self.items:
                if p["status"] == "open" and p.get("asked"):
                    p["status"] = "closed"
            self._save()
            return None
        good, bad, moved = OUTCOME_GOOD.search(text), OUTCOME_BAD.search(text), OUTCOME_MOVED.search(text)
        if not (experience or good or bad or moved or OUTCOME_ANY.search(text)):
            return None
        if re.search(r"(할\s*거|하기로|예정|할게|하려고)", text) and not (good or bad):
            return None
        tm = terms(text)
        best, score = None, 0.0
        for p in self.items:
            if p["status"] != "open":
                continue
            ov = len(tm & set(p["terms"]))
            if not ov:
                continue
            # 날짜가 맞을수록(예정일 하루 전 ~ 열흘 뒤) 가산 — 같은 낱말이라도 엉뚱한 날의 계획과 잇지 않음
            d = (now - p["due"]) / 86400
            fit = 1.0 if -1.2 <= d <= 10 else 0.3
            s = ov * fit
            if s > score:
                best, score = p, s
        if (not best or score < 1.0) and re.search(r"(^|\s)(그거|그건|그\s*일|그\s*시험|그\s*비행|그\s*미팅|그\s*회의)", text):
            # v0.15 생략·지시어("아 그거 바람 세서 미뤘어") — 날짜가 지났거나 가까운 가장 최근 열린 계획으로
            near = [p for p in self.items if p["status"] == "open" and -2 <= (now - p["due"]) / 86400 <= 10]
            pref = [p for p in near if prefer is not None and p.get("id") == prefer]
            if pref:
                best, score = pref[0], 1.0
            elif near:
                # 예정일이 이미 지난 것(결과가 나왔을 것) 먼저, 그다음 예정일이 가까운 것 — '가장 최근에 말한 것'이 아님(v0.15 2차 실측: 미팅과 혼동)
                best, score = min(near, key=lambda p: (p["due"] > now, abs(now - p["due"]))), 1.0
        if not best or score < 1.0:
            return None
        oc = "성공" if good else ("잘 안 됨" if bad else ("미뤄짐·취소" if moved else "했다고 함"))
        best["status"] = "moved" if moved and not (good or bad) else "done"
        if best["status"] == "moved":
            # 미뤄진 날짜를 말했으면 새 계획으로 다시 연다 ("다음 주로 미뤘어" → 다음 주에 다시 결과를 물을 수 있게)
            nw = re.search(r"(내일|모레|다음\s*주|담주|다음\s*달|[월화수목금토일]요일|\d{1,2}\s*월\s*\d{1,2}\s*일)", text)
            if nw:
                self.observe_plan(f"{nw.group(1)} {best.get('gist') or best['what']} 하기로 했어", True, now=now)
        best["outcome"] = oc
        best["outcome_t"] = now
        best["outcome_text"] = text[:80]
        self._save()
        if best.get("mid"):
            try:
                m = self.memory.get(best["mid"])
                if m and "→ 결과" not in m["text"]:
                    self.memory.update(best["mid"], text=f"{m['text']} → 결과({_day(now)}): {oc}")
            except Exception:  # noqa: BLE001
                pass
        return best

    @staticmethod
    def when_text(text: str, now: float | None = None) -> str:
        """말한 날 기준 날짜(와 시각) — '모레 오후 2시' → '12/20(일) 오후 2시' (AI 가 날짜·시각을 바꿔 말하지 않게)"""
        try:
            from ..work.todo import parse_due
            ts = parse_due(text, now)
        except Exception:  # noqa: BLE001
            ts = None
        if not ts:
            return ""
        lt = time.localtime(ts)
        hm = re.search(r"(오전|오후)?\s*\d{1,2}\s*시(\s*\d{1,2}\s*분|\s*반)?", text)
        clock = ""
        if hm:
            h = lt.tm_hour
            clock = f" {'오전' if h < 12 else '오후'} {h if h <= 12 else h - 12}시" + (f" {lt.tm_min}분" if lt.tm_min else "")
        return _day(ts) + clock

    def memo(self, p: dict) -> str:
        return (f"이 말은 사용자가 {_day(p['said'])}에 말한 계획 '{p['what']}'(예정일 {_day(p['due'])})의 결과로 보인다 "
                f"— 결과: {p['outcome']}. 그 계획을 기억하고 있다는 걸 자연스럽게 한 번 이어서 반응할 것.")

    # ---------- 후속 질문 ----------
    def due_followups(self, now: float | None = None) -> list[dict]:
        now = now or time.time()
        return [p for p in self.items if p["status"] == "open" and not p.get("asked")
                and p["due"] + 2 * 3600 < now < p["due"] + 10 * 86400]

    def mark_asked(self, p: dict, now: float | None = None):
        p["asked"] = now or time.time()
        self._save()

    def followup_line(self, p: dict) -> str:
        return (f"사용자가 {_day(p['said'])}에 '{p['what']}'라고 했는데 예정일({_day(p['due'])})이 지났고 결과는 아직 못 들었다. "
                "대화 흐름이 맞으면 답 끝에 어떻게 됐는지 한 번만 가볍게 물어봐도 된다(업무 중이거나 급하면 묻지 말 것).")

    def related(self, text: str, now: float | None = None) -> list[dict]:
        """v0.15 지금 말과 관련된 계획 기록(열린 것·미뤄진 것·최근 끝난 것) — 생략된 대상('그거 언제 다시 잡지?')과 이전 결과를 잇는 데 씀"""
        now = now or time.time()
        tm = terms(text)
        out = []
        for p in self.items:
            ov = len(tm & set(p["terms"]))
            if ov >= 1 and (p["status"] in ("open", "moved") or now - p.get("outcome_t", now) < 14 * 86400):
                out.append((ov, p))
        return [p for _, p in sorted(out, key=lambda x: -x[0])][:2]

    def describe(self, p: dict) -> str:
        st = {"open": "예정", "moved": "미뤄짐", "done": "끝남", "closed": "닫음"}.get(p["status"], p["status"])
        why = f", 사용자가 말한 결과: '{p['outcome_text'][:50]}'" if p.get("outcome_text") else ""
        return f"'{p.get('gist') or p['what']}'(처음 말한 날 {_day(p['said'])}, 예정 {_day(p['due'])}, 상태: {st}{why})"

    FIX = re.compile(r"(?:^|\s)(?:아니\s*,?\s*)?([월화수목금토일])요일\s*(?:이\s*)?아니(?:고|라)\s*,?\s*([월화수목금토일])요일")

    def correct_day(self, text: str, now: float | None = None) -> dict | None:
        """v0.15 '목요일 아니고 금요일이야' — 가장 최근에 말한 열린 계획의 요일을 바로잡음 (같은 주 안에서 옮김).
        반환 {plan, old_due, new_due} 또는 None. 날짜를 지어내지 않음: 요일이 그 계획의 요일과 맞을 때만"""
        m = self.FIX.search(text)
        if not m:
            return None
        now = now or time.time()
        old_w, new_w = "월화수목금토일".index(m.group(1)), "월화수목금토일".index(m.group(2))
        cands = [p for p in self.items if p["status"] == "open" and time.localtime(p["due"]).tm_wday == old_w
                 and now - p["said"] < 7 * 86400]
        if not cands:
            return None
        p = max(cands, key=lambda x: x["said"])
        old = p["due"]
        p["due"] = old + (new_w - old_w) * 86400
        p["what"] = re.sub(m.group(1) + "요일", m.group(2) + "요일", p["what"])
        self.last_fix = {"id": p["id"], "old_due": old, "new_due": p["due"], "t": now, "gist": p.get("gist") or p["what"]}
        self._save()
        return {"plan": p, "old_due": old, "new_due": p["due"]}

    def open_items(self) -> list[dict]:
        return [p for p in self.items if p["status"] == "open"]
