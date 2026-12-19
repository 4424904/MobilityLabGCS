"""할 일·일정 — memory.db 의 todos 표 (재실행·재부팅 후에도 유지). 프로젝트별로 묶을 수 있음."""
from __future__ import annotations

import datetime as dt
import re
import time

from ..memory import similarity


class Todos:
    def __init__(self, memory):
        self.m = memory
        with memory.lock:
            memory.db.executescript("""
            CREATE TABLE IF NOT EXISTS todos(
              id INTEGER PRIMARY KEY AUTOINCREMENT, text TEXT NOT NULL, due REAL, project TEXT, status TEXT DEFAULT 'open',
              created REAL, done_at REAL, source TEXT DEFAULT 'user', followed REAL);
            """)
            memory.db.commit()

    def add(self, text: str, due: float | None = None, project: str | None = None, source: str = "user") -> dict:
        with self.m.lock:
            cur = self.m.db.execute("INSERT INTO todos(text,due,project,created,source) VALUES(?,?,?,?,?)",
                                    (re.sub(r"^['\"“‘「]+|['\"”’」]+$", "", text.strip()).strip()[:300], due, project, time.time(), source))
            self.m.db.commit()
        return self.get(cur.lastrowid)

    def get(self, tid: int):
        r = self.m.db.execute("SELECT * FROM todos WHERE id=?", (tid,)).fetchone()
        return dict(r) if r else None

    def list(self, status: str | None = "open", project: str | None = None) -> list[dict]:
        q, a = "SELECT * FROM todos", []
        cond = []
        if status == "open":                  # v0.12: '남은 일' = 할 일(open) + 진행 중(doing). 보류(hold)는 따로
            cond.append("status IN ('open','doing')")
        elif status:
            cond.append("status=?"); a.append(status)
        if project:
            cond.append("project=?"); a.append(project)
        if cond:
            q += " WHERE " + " AND ".join(cond)
        q += " ORDER BY (due IS NULL), due, created"
        return [dict(r) for r in self.m.db.execute(q, a).fetchall()]

    def update(self, tid: int, **f) -> dict | None:
        ok = {k: v for k, v in f.items() if k in ("text", "due", "project", "status", "followed")}
        if "status" in ok:
            ok["done_at"] = time.time() if ok["status"] == "done" else None
        if ok:
            with self.m.lock:
                self.m.db.execute(f"UPDATE todos SET {', '.join(k + '=?' for k in ok)} WHERE id=?", (*ok.values(), tid))
                self.m.db.commit()
        return self.get(tid)

    def delete(self, tid: int) -> bool:
        with self.m.lock:
            n = self.m.db.execute("DELETE FROM todos WHERE id=?", (tid,)).rowcount
            self.m.db.commit()
        return n > 0

    def find(self, text: str) -> dict | None:
        best, sc = None, 0.0
        for t in self.list("open") + self.list("hold"):
            s = similarity(t["text"], text)
            if s > sc:
                best, sc = t, s
        return best if sc >= 0.2 else None

    def today(self) -> dict:
        now = time.time()
        end = dt.datetime.now().replace(hour=23, minute=59, second=59).timestamp()
        op = self.list("open")
        return {"overdue": [t for t in op if t["due"] and t["due"] < now],
                "today": [t for t in op if t["due"] and now <= t["due"] <= end],
                "undated": [t for t in op if not t["due"]],
                "done_today": [t for t in self.list("done") if (t["done_at"] or 0) > now - 86400]}


def parse_due(text: str, now: float | None = None) -> float | None:
    """'오늘 3시', '내일', '금요일까지', '12월 20일' → 시각. 날짜만 있으면 그날 18시"""
    now = now or time.time()
    base = dt.datetime.fromtimestamp(now)
    day = None
    if re.search(r"오늘", text):
        day = base
    elif re.search(r"내일", text):
        day = base + dt.timedelta(days=1)
    elif re.search(r"모레", text):
        day = base + dt.timedelta(days=2)
    m = re.search(r"(\d{1,2})\s*월\s*(\d{1,2})\s*일", text)
    if m:
        try:
            day = base.replace(month=int(m.group(1)), day=int(m.group(2)))
            if day < base - dt.timedelta(days=1):
                day = day.replace(year=base.year + 1)
        except ValueError:
            day = None
    wk = re.search(r"(다음\s*주\s*|이번\s*주\s*|담주\s*)?([월화수목금토일])요일", text)
    if wk and day is None:
        target = "월화수목금토일".index(wk.group(2))
        monday = base - dt.timedelta(days=base.weekday())
        if wk.group(1) and re.match(r"(다음|담)", wk.group(1)):
            day = monday + dt.timedelta(days=7 + target)          # v0.11: '다음 주 화요일' = 다음 주(월~일)의 화요일
        elif wk.group(1):
            day = monday + dt.timedelta(days=target)              # '이번 주 금요일'
        else:
            day = base + dt.timedelta(days=(target - base.weekday()) % 7)   # '금요일까지' = 다가오는 금요일(오늘이면 오늘)
    if day is None:
        return None
    hm = re.search(r"(오전|오후)?\s*(\d{1,2})\s*시\s*(?:(\d{1,2})\s*분|반)?", text)
    h, mi = 18, 0
    if hm:
        h = int(hm.group(2)); mi = 30 if "반" in hm.group(0) else int(hm.group(3) or 0)
        if hm.group(1) == "오후" and h < 12:
            h += 12
        elif not hm.group(1) and 1 <= h <= 7:
            h += 12                       # '3시' 는 보통 오후
    return day.replace(hour=h, minute=mi, second=0, microsecond=0).timestamp()


def due_text(due: float | None) -> str:
    if not due:
        return ""
    d = dt.datetime.fromtimestamp(due)
    today = dt.date.today()
    day = "오늘" if d.date() == today else "내일" if d.date() == today + dt.timedelta(days=1) else f"{d.month}월 {d.day}일"
    return f"{day} {d.hour}시" + (f" {d.minute}분" if d.minute else "")
