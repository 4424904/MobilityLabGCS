"""목표·능동 지능 (Goal & Proactive Intelligence) — 사용자가 지금 무엇을 하려는지 기억하고, 다음 할 일을 먼저 제안.

- 목표 인식: "이번 주 목표는 …", "… 마무리해야 해", "…까지 끝내야 돼" → 목표 기억(kind 'goal'). 열린 할 일·멈춘 작업·프로젝트와 함께 '지금의 목표'로 관리
- 후속 제안: 작업이 끝나면 다음 단계를 한 번 제안 (예: 파일을 찾았으면 요약, 문서를 요약했으면 초안 작성, 사용자가 늘 이어서 하던 작업)
- 놓친 사항: 승인을 기다리는 작업이 5분 넘게 남아 있으면 한 번 알림, 목표에 마감이 있는데 할 일 목록에 없으면 추가를 제안
- 판단과 실행 분리: 이 모듈은 '제안'만 한다. 실행은 사용자가 '응'이라고 한 뒤 업무 관리자가 같은 권한·승인 절차로 진행
- 반복 방지: 같은 제안은 하루 한 번, 사용자가 거절한 제안은 7일 동안 다시 하지 않음
"""
from __future__ import annotations

import re
import time

GOAL = re.compile(r"(이번\s*주|오늘|이번\s*달|올해|당분간)?\s*(목표는?|목표가)\s*(.{2,60}?)(이야|야|입니다|예요|이에요|다)?\s*[.!]?$|"
                  r"(.{2,50}?)\s*(마무리|끝내|완료|제출)\s*해야\s*(해|돼|함|한다)")
DONE_GOAL = re.compile(r"(목표|그거|그\s*일|그\s*건)\s*(다\s*)?(끝났|완료|마쳤|달성)")

NEXT = {"file.search": ("찾은 파일 요약해 드릴까요?", "그 파일 요약해줘"),
        "doc.summarize": ("이 내용으로 보고서 초안 만들어 둘까요?", "그 내용으로 보고서 작성해줘")}


class Goals:
    def __init__(self, memory, reflection):
        self.m = memory
        self.refl = reflection
        self.declined: dict[str, float] = {}

    def observe(self, q: str) -> str | None:
        """사용자 말에서 목표를 찾아 기억. 반환: 저장한 목표 문장"""
        if DONE_GOAL.search(q):
            g = self.current(1)
            if g:
                self.m.update(g[0]["id"], status="done")
            return None
        m = GOAL.search(q.strip())
        if not m:
            return None
        body = (m.group(3) or m.group(4) or "").strip(" ,.")
        if len(body) < 2 or re.search(r"(뭐|무엇|어떻게|기억|였지|이었지|맞지|알아|\?)", body) or q.strip().endswith("?"):
            return None
        when = (m.group(1) or "").strip()
        verb = m.group(5) or ""
        text = f"{when + ' ' if when else ''}목표: {body}{(' ' + verb) if verb else ''}".strip()
        self.m.add("goal", text, 0.75, "user", evidence=q[:200])
        return text

    def current(self, n: int = 3) -> list[dict]:
        return [g for g in self.m.list("goal") if g.get("status", "active") == "active"][:n]

    def lines(self, work=None) -> str:
        bits = [g["text"] for g in self.current(3)]
        if work:
            un = work.store.unfinished()
            if un:
                bits.append(f"멈춘 작업: {un[-1].title}")
            td = work.todos.today()
            if td["overdue"]:
                bits.append("마감 지난 할 일: " + ", ".join(t["text"] for t in td["overdue"][:2]))
        return ("[지금의 목표·남은 일] " + " / ".join(bits)) if bits else ""

    # ---------- 후속 제안 ----------
    def followup(self, job) -> tuple[str, str] | None:
        """(제안 문장, 승낙 시 실행할 요청)"""
        if job.status != "done" or not job.steps:
            return None
        learned = self.refl.followup_for(job.title) if self.refl else None
        if learned:
            key = f"seq:{job.title}->{learned}"
            if self._ok(key):
                self.decline(key)                       # 하루 한 번만
                return (f"보통 이어서 '{learned}'까지 하셨죠. 필요하면 말씀해 주세요.", None)
        last = job.steps[-1].tool
        if last in NEXT and not any(s.tool == "draft.write" for s in job.steps):
            key = f"next:{last}"
            if self._ok(key):
                self.declined[key] = time.time() - 6 * 86400       # 같은 제안은 하루 뒤에 다시
                return NEXT[last]
        return None

    def _ok(self, key: str) -> bool:
        t = self.declined.get(key, 0)
        return time.time() - t > 7 * 86400

    def decline(self, key: str):
        self.declined[key] = time.time()

    def missed(self, work) -> str | None:
        """놓친 일 한 가지 (없으면 None)"""
        a = work.awaiting() if work else None
        if a and time.time() - a.created > 300:
            return f"'{a.title}' 작업이 승인을 기다리고 있어요. 할지 말지 말씀해 주세요."
        for g in self.current(3):
            if re.search(r"(까지|마감|제출)", g["text"]) and work:
                titles = " ".join(t["text"] for t in work.todos.list("open"))
                core = re.sub(r"(이번\s*주|오늘|목표:|마무리|끝내|완료|제출|까지)", " ", g["text"]).split()
                if core and not any(w in titles for w in core if len(w) >= 2):
                    return f"'{g['text']}'는 할 일 목록에 없네요. 마감 알림을 받으시려면 할 일에 추가해 두세요."
        return None
