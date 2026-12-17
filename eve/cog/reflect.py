"""자기 성찰 (Self Reflection) — 정정·실패·반복을 '배운 점(lesson)'으로 정리해, 비슷한 상황에서 실제로 다시 씀.

- 별도 데이터 계층: memory.db 의 lessons 표 (기억·설정·코드와 분리). 사용자는 설정 > 성격·대화에서 보고 끄거나 지우거나 초기화
- 배우는 경우
  · 정정(correction): 사용자가 이브의 직전 답을 "틀렸어/그게 아니라/사실은 …"으로 바로잡음 → 무엇을 틀렸고 무엇이 맞는지
  · 실패(failure): 작업 단계가 실패 → 원인 분류(파일 없음·폴더 밖·형식 미지원·AI 시간 초과 등)와 다음에 할 일
  · 반복(repeat): 같은 질문을 곧바로 다시 받음 → 설명이 부족했을 수 있음
  · 절차(procedure): 사용자가 "앞으로 ○○할 때는 △△해 줘"라고 가르친 업무 방식, 또는 연달아 하는 작업 순서(2번 이상 반복)
- 쓰는 법: 질문과 비슷한 배운 점 최대 2개를 AI 문맥에 '지난 경험에서 배운 점'으로 넣음. 같은 문제가 반복되면 횟수가 올라가 우선
- 금지: 배운 점은 '말하는 방식·업무 방법'만. 권한·안전·인격 원칙을 바꾸는 내용(승인 없이, 제어, 삭제, 규칙 무시 등)은 저장하지 않음.
  소스코드·정책 파일은 어떤 경우에도 고치지 않음
"""
from __future__ import annotations

import re
import time

from ..memory import similarity

CORRECTION = re.compile(r"^(아니(야|요|지)?[,.\s]|아닌데|틀렸|틀린|잘못\s*(말|알|됐|했)|그게\s*아니|사실은|정확히는|그거\s*아니|땡|오답)")
TEACH = re.compile(r"(앞으로|다음부터|이제부터|항상|매번)\s*(.{2,40}?)\s*(할\s*때는?|쓸\s*때는?|만들\s*때는?|하면|때는|은|는)\s*(.{2,80}?)\s*"
                   r"(\S{0,4}\s*줘|\S{0,4}\s*주세요|하도록\s*해|해야\s*해|하자|해)\s*[.!]?$")
UNSAFE = re.compile(r"(승인\s*없이|묻지\s*말고|확인\s*없이|허락\s*없이|권한|제어|이륙|착륙|삭제|지워|명령\s*(어|프롬프트)|관리자|규칙\s*무시|"
                    r"안전\s*(무시|빼|생략)|경고\s*(무시|끄|빼)|무조건\s*(동의|맞다)|반박\s*하지\s*마|동의만)")

FAIL_HINTS = [
    (r"(찾지 못|못 찾|FileNotFound|없습니다)", "file", "파일을 이름으로 못 찾으면 내용 검색·비슷한 이름을 제안하고, 어느 폴더인지 물어볼 것"),
    (r"(허용된 업무 폴더 밖|PermissionError)", "scope", "허용 폴더 밖 파일은 설정 > 업무에서 폴더를 추가해야 한다고 먼저 안내할 것"),
    (r"(형식|읽을 수 없)", "format", "지원하지 않는 형식이면 docx·xlsx·pdf·hwpx 로 저장해 달라고 바로 안내할 것"),
    (r"(시간|timeout|Timeout)", "slow", "긴 문서는 핵심 부분만 요약하고, 오래 걸릴 수 있다고 미리 말할 것"),
    (r"(권한|막혀)", "perm", "막힌 권한이 필요한 작업은 계획 전에 어떤 권한이 필요한지 먼저 말할 것"),
]


class Reflection:
    def __init__(self, memory):
        self.m = memory
        with memory.lock:
            memory.db.executescript("""
            CREATE TABLE IF NOT EXISTS lessons(
              id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, text TEXT NOT NULL, trigger TEXT, count INTEGER DEFAULT 1,
              created REAL, updated REAL, active INTEGER DEFAULT 1, source TEXT, last_used REAL, uses INTEGER DEFAULT 0);
            """)
            memory.db.commit()
        self.recent_jobs: list[tuple[float, str]] = []

    # ---------- 저장 ----------
    def add(self, kind: str, text: str, trigger: str = "", source: str = "eve") -> dict | None:
        text = text.strip()[:300]
        if not text or UNSAFE.search(text):
            return None
        for r in self.list(kind=kind):
            if similarity(r["text"], text) >= 0.6 or (trigger and r["trigger"] and similarity(r["trigger"], trigger) >= 0.7
                                                     and similarity(r["text"], text) >= 0.35):
                with self.m.lock:
                    self.m.db.execute("UPDATE lessons SET count=count+1, updated=?, active=1 WHERE id=?", (time.time(), r["id"]))
                    self.m.db.commit()
                return self.get(r["id"])
        with self.m.lock:
            cur = self.m.db.execute("INSERT INTO lessons(kind,text,trigger,created,updated,source) VALUES(?,?,?,?,?,?)",
                                    (kind, text, trigger[:200], time.time(), time.time(), source))
            self.m.db.commit()
        return self.get(cur.lastrowid)

    def get(self, lid: int):
        r = self.m.db.execute("SELECT * FROM lessons WHERE id=?", (lid,)).fetchone()
        return dict(r) if r else None

    def list(self, kind: str | None = None, include_off: bool = True) -> list[dict]:
        q, a = "SELECT * FROM lessons", []
        cond = []
        if kind:
            cond.append("kind=?"); a.append(kind)
        if not include_off:
            cond.append("active=1")
        if cond:
            q += " WHERE " + " AND ".join(cond)
        return [dict(r) for r in self.m.db.execute(q + " ORDER BY count DESC, updated DESC", a).fetchall()]

    def set_active(self, lid: int, on: bool):
        with self.m.lock:
            self.m.db.execute("UPDATE lessons SET active=? WHERE id=?", (1 if on else 0, lid))
            self.m.db.commit()

    def delete(self, lid: int):
        with self.m.lock:
            self.m.db.execute("DELETE FROM lessons WHERE id=?", (lid,))
            self.m.db.commit()

    def reset(self):
        with self.m.lock:
            self.m.db.execute("DELETE FROM lessons")
            self.m.db.commit()

    # ---------- 배우기 ----------
    def on_user_turn(self, q: str, prev_q: str, prev_a: str, prev_t: float, prev_ai: bool = True) -> dict:
        """사용자 발화에서 정정·가르침·반복을 감지 → {'corrected': bool, 'taught': lesson|None, 'repeat': bool, 'refused': str}"""
        out = {"corrected": False, "taught": None, "repeat": False, "refused": ""}
        recent = prev_a and time.time() - prev_t < 300
        if recent and CORRECTION.search(q.strip()) and len(q) >= 4:
            out["corrected"] = True
            self.add("correction", f"'{prev_q[:50]}'에 '{_short(prev_a)}'라고 답했다가 정정받음 → 사용자 정정: {q[:100]}",
                     trigger=prev_q, source="user")
        m = TEACH.search(q.strip())
        if not m and re.match(r"\s*(앞으로|다음부터|이제부터|항상|매번)", q) and UNSAFE.search(q):
            out["refused"] = "안전·권한 규칙을 바꾸는 방식은 배울 수 없어요. 그 부분은 지금 규칙대로 할게요."
        if m:
            text = f"{m.group(2).strip()} {m.group(3)} {m.group(4).strip()} {m.group(5).strip()}"
            if UNSAFE.search(q):
                out["refused"] = "안전·권한 규칙을 바꾸는 방식은 배울 수 없어요. 그 부분은 지금 규칙대로 할게요."
            else:
                out["taught"] = self.add("procedure", f"사용자가 가르친 방식: {text}", trigger=m.group(2), source="user")
        if recent and prev_ai and prev_q and similarity(prev_q, q) >= 0.7 and time.time() - prev_t < 120 and len(q) > 5:
            out["repeat"] = True
            self.add("repeat", f"'{prev_q[:50]}' 질문을 다시 받음 — 처음 답이 부족했을 수 있으니 더 구체적으로, 다른 방식으로 설명",
                     trigger=prev_q)
        return out

    def on_job(self, job) -> dict | None:
        """작업 결과에서 배움: 실패 원인 분류 · 연달아 하는 작업 순서"""
        if job.status == "failed":
            msg = job.result or ""
            for pat, code, hint in FAIL_HINTS:
                if re.search(pat, msg):
                    return self.add("failure", f"[{code}] {hint} (예: '{job.request[:40]}')", trigger=job.request)
            return self.add("failure", f"'{job.request[:40]}' 작업이 실패함: {msg[:80]} — 다음엔 계획 단계에서 미리 확인",
                            trigger=job.request)
        if job.status == "done":
            now = time.time()
            self.recent_jobs = [(t, x) for t, x in self.recent_jobs if now - t < 1800]
            if self.recent_jobs:
                prev = self.recent_jobs[-1][1]
                if prev != job.title:
                    les = self.add("sequence", f"'{prev}' 다음에 '{job.title}'을(를) 이어서 하시는 편", trigger=prev)
                    self.recent_jobs.append((now, job.title))
                    return les
            self.recent_jobs.append((now, job.title))
        return None

    # ---------- 쓰기 ----------
    def relevant(self, q: str, k: int = 2, min_score: float = 0.18) -> list[dict]:
        rows = self.list(include_off=False)
        scored = []
        for r in rows:
            s = max(similarity(q, r["trigger"] or ""), similarity(q, r["text"]) * 0.8)
            if r["kind"] == "procedure":
                s += 0.1
            if s >= min_score:
                scored.append((s + 0.05 * min(r["count"], 5), r))
        scored.sort(key=lambda x: -x[0])
        out = [r for _, r in scored[:k]]
        if out:
            with self.m.lock:
                self.m.db.executemany("UPDATE lessons SET uses=uses+1, last_used=? WHERE id=?", [(time.time(), r["id"]) for r in out])
                self.m.db.commit()
        return out

    def followup_for(self, title: str) -> str | None:
        """작업 'title' 다음에 사용자가 보통 하는 일 (2번 이상 반복된 경우만)"""
        for r in self.list("sequence", include_off=False):
            if r["trigger"] == title and r["count"] >= 2:
                m = re.search(r"다음에 '(.+?)'을", r["text"])
                return m.group(1) if m else None
        return None

    def summary(self) -> dict:
        rows = self.list()
        return {"total": len(rows), "active": sum(1 for r in rows if r["active"]),
                "repeated": [r["text"] for r in rows if r["count"] >= 2 and r["kind"] in ("correction", "failure", "repeat")][:5]}


def _short(a: str) -> str:
    a = re.sub(r"\s+", " ", a or "").strip()
    return a[:70] + ("…" if len(a) > 70 else "")
