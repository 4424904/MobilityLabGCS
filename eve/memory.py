"""EVE 장기 기억 (로컬 SQLite, 사용자 폴더 memory.db).

- 단기 기억: 대화 두뇌(Brain)의 최근 대화 몇 턴 (메모리 안, 종료 시 사라짐)
- 장기 기억: 이 파일. 사용자 정보·선호·사실·업무·세션 요약·리마인더
- 매번 전체 대화를 AI 에 넘기지 않고, 질문과 관련된 기억만 검색(한글 2글자 단위 색인 + 중요도 + 최근성)해 넘깁니다.
- 비슷한 기억은 합치고(중복 정리), 오래되고 중요하지 않은 기억은 정리합니다.
- 사용자는 화면에서 기억을 확인·수정·삭제·고정할 수 있습니다.
외부로 전송되지 않습니다 (클라우드 AI 를 쓰도록 설정한 경우, 질문과 관련된 기억 몇 개가 그 AI 에 함께 전달됩니다).
"""
from __future__ import annotations

import math
import re
import sqlite3
import threading
import time
from pathlib import Path

KINDS = {"profile": "사용자 정보", "preference": "선호", "fact": "기억할 사실", "task": "업무·일정",
         "summary": "대화 요약", "flight": "비행 기록", "note": "메모"}


def grams(text: str) -> set[str]:
    """한글은 2글자 조각, 영문·숫자는 단어 단위 (형태소 분석기 없이 가볍게)"""
    t = re.sub(r"[^\w가-힣]+", " ", (text or "").lower())
    out = set()
    for w in t.split():
        if re.search(r"[가-힣]", w):
            if len(w) == 1:
                out.add(w)
            out.update(w[i:i + 2] for i in range(len(w) - 1))
        elif len(w) > 1:
            out.add(w)
    return out


def similarity(a: str, b: str) -> float:
    ga, gb = grams(a), grams(b)
    if not ga or not gb:
        return 0.0
    return len(ga & gb) / len(ga | gb)


class MemoryStore:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.lock = threading.Lock()
        self.db = sqlite3.connect(str(self.path), check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS memories(
            id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, text TEXT NOT NULL, key TEXT,
            importance REAL DEFAULT 0.5, pinned INTEGER DEFAULT 0, source TEXT DEFAULT 'auto',
            created REAL, updated REAL, last_used REAL, uses INTEGER DEFAULT 0);
        CREATE INDEX IF NOT EXISTS mem_kind ON memories(kind);
        CREATE TABLE IF NOT EXISTS reminders(
            id INTEGER PRIMARY KEY AUTOINCREMENT, due REAL NOT NULL, text TEXT NOT NULL, created REAL, done INTEGER DEFAULT 0);
        CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT);
        """)
        self.db.commit()

    # ---------- 기본 ----------
    def _row(self, r) -> dict:
        return dict(r) if r else None

    def meta_get(self, k, default=None):
        r = self.db.execute("SELECT v FROM meta WHERE k=?", (k,)).fetchone()
        return r["v"] if r else default

    def meta_set(self, k, v):
        with self.lock:
            self.db.execute("INSERT OR REPLACE INTO meta(k,v) VALUES(?,?)", (k, str(v)))
            self.db.commit()

    def add(self, kind: str, text: str, importance: float = 0.5, source: str = "auto", key: str | None = None) -> dict:
        """기억 추가. key 가 같은 기억(예: profile:name)은 덮어쓰고, 내용이 거의 같은 기억은 합칩니다."""
        text = re.sub(r"\s+", " ", text).strip()[:500]
        if not text:
            raise ValueError("빈 기억")
        now = time.time()
        with self.lock:
            if key:
                r = self.db.execute("SELECT * FROM memories WHERE key=?", (key,)).fetchone()
                if r:
                    self.db.execute("UPDATE memories SET text=?, importance=MAX(importance,?), updated=?, source=? WHERE id=?",
                                    (text, importance, now, source, r["id"]))
                    self.db.commit()
                    return {**dict(r), "text": text, "updated": now, "merged": True}
            for r in self.db.execute("SELECT * FROM memories WHERE kind=?", (kind,)).fetchall():
                if similarity(r["text"], text) >= 0.75:
                    keep = text if len(text) >= len(r["text"]) else r["text"]
                    self.db.execute("UPDATE memories SET text=?, importance=MAX(importance,?), updated=? WHERE id=?",
                                    (keep, importance, now, r["id"]))
                    self.db.commit()
                    return {**dict(r), "text": keep, "merged": True}
            cur = self.db.execute(
                "INSERT INTO memories(kind,text,key,importance,source,created,updated,last_used) VALUES(?,?,?,?,?,?,?,?)",
                (kind, text, key, importance, source, now, now, None))
            self.db.commit()
            return self._row(self.db.execute("SELECT * FROM memories WHERE id=?", (cur.lastrowid,)).fetchone())

    def update(self, mid: int, **f) -> dict | None:
        allowed = {k: v for k, v in f.items() if k in ("text", "importance", "pinned", "kind")}
        if not allowed:
            return self.get(mid)
        allowed["updated"] = time.time()
        with self.lock:
            self.db.execute(f"UPDATE memories SET {', '.join(k + '=?' for k in allowed)} WHERE id=?",
                            (*allowed.values(), mid))
            self.db.commit()
        return self.get(mid)

    def get(self, mid: int):
        return self._row(self.db.execute("SELECT * FROM memories WHERE id=?", (mid,)).fetchone())

    def delete(self, mid: int) -> bool:
        with self.lock:
            n = self.db.execute("DELETE FROM memories WHERE id=?", (mid,)).rowcount
            self.db.commit()
        return n > 0

    def list(self, kind: str | None = None, q: str | None = None, limit: int = 300) -> list[dict]:
        rows = self.db.execute("SELECT * FROM memories" + (" WHERE kind=?" if kind else "") +
                               " ORDER BY pinned DESC, updated DESC LIMIT ?", ((kind, limit) if kind else (limit,))).fetchall()
        out = [dict(r) for r in rows]
        if q:
            out = [r for r in out if q.lower() in r["text"].lower()]
        return out

    def count(self) -> int:
        return self.db.execute("SELECT COUNT(*) c FROM memories").fetchone()["c"]

    # ---------- 검색 ----------
    def search(self, query: str, k: int = 6, kinds: tuple | None = None, min_score: float = 0.08) -> list[dict]:
        rows = [dict(r) for r in self.db.execute("SELECT * FROM memories").fetchall()]
        if kinds:
            rows = [r for r in rows if r["kind"] in kinds]
        if not rows:
            return []
        qg = grams(query)
        df: dict[str, int] = {}
        mg = []
        for r in rows:
            g = grams(r["text"])
            mg.append(g)
            for x in g:
                df[x] = df.get(x, 0) + 1
        n = len(rows)
        now = time.time()
        scored = []
        for r, g in zip(rows, mg):
            hit = qg & g
            rel = sum(math.log(1 + n / df[x]) for x in hit) / (1 + math.log(1 + len(g)))
            if rel < 0.35 and not r["pinned"]:
                continue
            age_days = (now - (r["last_used"] or r["updated"] or now)) / 86400
            score = rel + 0.25 * r["importance"] + 0.15 * math.exp(-age_days / 14) + (0.2 if r["pinned"] else 0)
            if rel > 0 or r["pinned"]:
                scored.append((score, r))
        scored.sort(key=lambda x: -x[0])
        out = [dict(r, score=round(s, 3)) for s, r in scored[:k] if s >= min_score]
        if out:
            with self.lock:
                self.db.executemany("UPDATE memories SET last_used=?, uses=uses+1 WHERE id=?",
                                    [(now, r["id"]) for r in out])
                self.db.commit()
        return out

    def profile(self) -> dict:
        p = {}
        for r in self.db.execute("SELECT key,text FROM memories WHERE key LIKE 'profile:%'").fetchall():
            p[r["key"].split(":", 1)[1]] = r["text"]
        return p

    def recent(self, kind: str, n: int = 3) -> list[dict]:
        return [dict(r) for r in self.db.execute("SELECT * FROM memories WHERE kind=? ORDER BY created DESC LIMIT ?",
                                                  (kind, n)).fetchall()]

    # ---------- 정리 ----------
    def cleanup(self, days_unused: int = 60) -> dict:
        """중복 합치기 + 오래·덜 중요·고정 안 된 자동 기억 삭제"""
        removed = merged = 0
        now = time.time()
        with self.lock:
            rows = [dict(r) for r in self.db.execute("SELECT * FROM memories ORDER BY importance DESC, updated DESC")]
            seen: list[dict] = []
            for r in rows:
                dup = next((s for s in seen if s["kind"] == r["kind"] and similarity(s["text"], r["text"]) >= 0.75), None)
                if dup and not r["pinned"]:
                    self.db.execute("DELETE FROM memories WHERE id=?", (r["id"],))
                    merged += 1
                    continue
                seen.append(r)
                last = r["last_used"] or r["updated"] or now
                if (not r["pinned"] and r["source"] == "auto" and r["importance"] < 0.35
                        and now - last > days_unused * 86400):
                    self.db.execute("DELETE FROM memories WHERE id=?", (r["id"],))
                    removed += 1
            # 세션 요약은 최근 30개만
            self.db.execute("DELETE FROM memories WHERE kind='summary' AND pinned=0 AND id NOT IN "
                            "(SELECT id FROM memories WHERE kind='summary' ORDER BY created DESC LIMIT 30)")
            self.db.commit()
        return {"merged": merged, "removed": removed}

    # ---------- 리마인더 ----------
    def add_reminder(self, due: float, text: str) -> dict:
        with self.lock:
            cur = self.db.execute("INSERT INTO reminders(due,text,created) VALUES(?,?,?)", (due, text, time.time()))
            self.db.commit()
        return {"id": cur.lastrowid, "due": due, "text": text}

    def due_reminders(self, now: float | None = None) -> list[dict]:
        now = now or time.time()
        rows = [dict(r) for r in self.db.execute("SELECT * FROM reminders WHERE done=0 AND due<=?", (now,))]
        if rows:
            with self.lock:
                self.db.executemany("UPDATE reminders SET done=1 WHERE id=?", [(r["id"],) for r in rows])
                self.db.commit()
        return rows

    def reminders(self) -> list[dict]:
        return [dict(r) for r in self.db.execute("SELECT * FROM reminders WHERE done=0 ORDER BY due")]

    def delete_reminder(self, rid: int):
        with self.lock:
            self.db.execute("DELETE FROM reminders WHERE id=?", (rid,))
            self.db.commit()


# ---------------- 대화에서 기억할 정보 뽑기 (규칙) ----------------
_END = r"(?:이야|야|입니다|이에요|예요|이고|이며|임|요)?[.!~]*$"


def extract(text: str) -> list[dict]:
    """사용자 발화 → [{kind, text, key?, importance}]  (확실한 표현만; 애매하면 저장하지 않음)"""
    t = text.strip()
    out = []
    m = re.search(r"(?:내|제|나의|저의)\s*이름은\s*([가-힣A-Za-z]{2,12}?)(?:이야|야|입니다|이에요|예요|이고|임|라고)?(?:[\s.,!~]|$)", t)
    if m:
        out.append({"kind": "profile", "key": "profile:name", "text": f"사용자 이름: {m.group(1)}", "importance": 0.95,
                    "value": m.group(1), "field": "name"})
    m = re.search(r"(?:나를|날|저를|절)\s*['\"]?([가-힣A-Za-z ]{1,12}?)['\"]?\s*(?:이)?라고\s*불러", t)
    if m:
        out.append({"kind": "profile", "key": "profile:address", "text": f"호칭: '{m.group(1).strip()}'(으)로 불러 주길 원함",
                    "importance": 0.9, "value": m.group(1).strip(), "field": "address"})
    m = re.search(r"(?:내|제)\s*(?:직책|직함|직급|역할|담당|업무)은\s*(.+?)" + _END, t)
    if m:
        out.append({"kind": "profile", "key": "profile:role", "text": f"사용자 직책·역할: {m.group(1).strip()}",
                    "importance": 0.85})
    m = re.search(r"(?:나는|난|저는|전)\s*(.{1,20}?)\s*(?:을|를)?\s*(좋아해|좋아합니다|선호해|선호합니다|싫어해|싫어합니다|별로야)", t)
    if m:
        verb = "좋아함" if "좋아" in m.group(2) or "선호" in m.group(2) else "싫어함"
        out.append({"kind": "preference", "text": f"사용자는 {m.group(1).strip()}을(를) {verb}", "importance": 0.6})
    # 답변 길이 '선호'는 앞으로의 습관을 말할 때만 (예: "앞으로 짧게 말해 줘").
    # "점검 절차를 자세히 설명해 줘" 같은 이번 질문의 요청은 선호로 저장하지 않음
    standing = bool(re.search(r"(앞으로|항상|늘|매번|평소에?|이제부터|다음부터|기본으로)", t)) or len(t.strip()) <= 12
    if standing and re.search(r"(짧게|간단히|간결하게)\s*(말해|대답해|답해|해\s*줘)", t):
        out.append({"kind": "preference", "key": "pref:verbosity", "text": "답변은 짧고 간결하게 원함", "importance": 0.8,
                    "field": "verbosity", "value": "short"})
    if standing and re.search(r"(자세히|길게|상세히)\s*(말해|설명해|대답해)", t):
        out.append({"kind": "preference", "key": "pref:verbosity", "text": "답변을 자세히 원함", "importance": 0.7,
                    "field": "verbosity", "value": "detailed"})
    m = re.match(r"^(?:이브야?\s*)?(?:이거\s*)?(?:기억해\s*(?:줘|둬|놔)?|메모해\s*(?:줘|둬)?|잊지\s*마)[:,\s]+(.+)$", t)
    m2 = re.match(r"^(.+?)\s*(?:라고|이라고|다고|는 거)?\s*기억해\s*(?:줘|둬|놔|주세요)?[.!]*$", t)
    if m or m2:
        body = (m or m2).group(1).strip()
        if len(body) >= 3:
            out.append({"kind": "fact", "text": body, "importance": 0.85, "source": "user"})
    m = re.search(r"(오늘|내일|모레|다음\s*주|이번\s*주|\d+월\s*\d+일)\s*(?:에|은|는)?\s*(.{2,40}?)\s*(?:할\s*거야|할\s*예정|예정이야|예정입니다|있어|있습니다|해야\s*해|야\s*해|야\s*돼)", t)
    if m and not out:
        out.append({"kind": "task", "text": f"{t.rstrip('.!')} (말한 날: {time.strftime('%Y-%m-%d')})",
                    "importance": 0.6})
    return out


def parse_reminder(text: str, now: float | None = None) -> tuple[float, str] | None:
    """'10분 뒤에 배터리 확인하라고 알려줘', '3시 30분에 회의 알려줘' → (due, 내용)"""
    now = now or time.time()
    t = text.strip()
    if not re.search(r"(알려\s*줘|알려\s*주세요|알림|깨워|리마인드|말해\s*줘)", t):
        return None
    m = re.search(r"(\d+)\s*(분|시간|초)\s*(?:뒤|후|있다가)(?:에)?", t)
    due = None
    if m:
        n = int(m.group(1))
        due = now + n * {"분": 60, "시간": 3600, "초": 1}[m.group(2)]
    else:
        m = re.search(r"(오전|오후)?\s*(\d{1,2})\s*시\s*(?:(\d{1,2})\s*분|반)?\s*(?:에)?", t)
        if m:
            h = int(m.group(2))
            mi = 30 if "반" in m.group(0) else int(m.group(3) or 0)
            if m.group(1) == "오후" and h < 12:
                h += 12
            lt = time.localtime(now)
            due = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, h, mi, 0, 0, 0, -1))
            if not m.group(1) and due < now and h < 12:
                due += 12 * 3600
            if due < now:
                due += 86400
    if due is None:
        return None
    body = re.sub(r"(\d+\s*(분|시간|초)\s*(뒤|후|있다가)(에)?|(오전|오후)?\s*\d{1,2}\s*시\s*((\d{1,2})\s*분|반)?\s*(에)?)", "", t)
    body = re.sub(r"\s*(알려\s*줘|알려\s*주세요|알림|깨워\s*줘?|리마인드\s*해?\s*줘?|말해\s*줘)[.!?]*", " ", body)
    body = re.sub(r"^(이브야?|저기)\s*", "", body).strip(" ,.")
    body = re.sub(r"([가-힣])(?:으)?라고$", r"\1기", body).strip()   # '쓰라고' → '쓰기', '확인하라고' → '확인하기'
    body = re.sub(r"(하도록|하게)$", "하기", body)
    return due, body or "알림"
