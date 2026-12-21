"""EVE 장기 기억 (로컬 SQLite, 사용자 폴더 memory.db).

v0.7 추가
- 중요도 단계(tier): core(사용자 정체·핵심 선호) / important(업무·결정·약속) / casual(일상 대화)
- 출처와 확신도: user(사용자가 직접 말함, 확신 1.0) · eve(이브가 정리) · auto(대화에서 추출) · ai(AI 추출 — 근거 확인 후 저장)
- 근거(evidence): 사용자가 실제로 한 말의 일부. 사용자의 말에서 근거를 찾을 수 없는 AI 추출 기억은 저장하지 않음
  → 확인되지 않은 정보가 기억처럼 만들어지지 않도록
- 수정 이력: 같은 항목(예: 직책)이 새로 바뀌면 이전 기억은 '대체됨'으로 남기고 대화에는 쓰지 않음
- 기간 회상: '어제', '지난주에' 같은 말로 그 기간의 대화 요약·기억을 찾음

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
         "summary": "대화 요약", "flight": "비행 기록", "note": "메모",
         "doc": "문서 요약", "work": "업무 기록", "banter": "농담(사실 아님)",
         "episode": "경험·결정·일정", "self": "이브 자신(선택·실수)"}

# v0.14 기억 분류 — 사용자가 보는 다섯(+1) 가지. 종류(kind)·출처·확신도에서 정해지고, 화면에서 바꿀 수 있음
CATEGORIES = {"fact": "사실", "guess": "추정", "joke": "농담", "pref": "선호", "exp": "경험", "eve": "이브 자신"}


def category(m: dict) -> str:
    k = m.get("kind")
    if k == "banter":
        return "joke"
    if k == "self":
        return "eve"
    if k == "preference":
        return "pref"
    if k in ("episode", "flight"):
        return "exp"
    conf = m.get("confidence")
    if m.get("source") == "ai" or (conf is not None and conf < 0.7) or "추정" in (m.get("text") or ""):
        return "guess"
    return "fact"


def category_patch(cat: str) -> dict:
    """화면에서 분류를 바꿀 때 기억에 적용할 변경 (사용자가 직접 정한 것이므로 확신도는 사용자 기준)"""
    return {"joke": {"kind": "banter", "confidence": 1.0}, "pref": {"kind": "preference", "confidence": 1.0},
            "exp": {"kind": "episode", "confidence": 1.0}, "fact": {"kind": "fact", "confidence": 1.0},
            "guess": {"confidence": 0.5}, "eve": {"kind": "self"}}.get(cat, {})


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


SOURCE_CONF = {"user": 1.0, "result": 1.0, "eve": 0.85, "auto": 0.75, "ai": 0.6}
TIERS = {"core": "핵심", "important": "중요", "casual": "일상"}
_CORE = re.compile(r"(이름|호칭|직책|직함|역할|담당|소속|회사|부르|생일|싫어|선호|원함|알레르기)")
_IMPORTANT = re.compile(r"(일정|예정|회의|마감|약속|결정|비행|시험|점검|출장|보고|제출|해야|프로젝트|과제|기체|배터리|규칙|기준)")


def classify_tier(kind: str, text: str, importance: float = 0.5) -> str:
    """중요한 정보와 일상 대화를 구분: core / important / casual"""
    if kind == "profile" or (kind == "preference" and _CORE.search(text)):
        return "core"
    if kind in ("task", "flight") or _IMPORTANT.search(text) or importance >= 0.8:
        return "important"
    if kind in ("summary",):
        return "important" if importance >= 0.6 else "casual"
    return "casual" if importance < 0.6 else "important"


def grounded(claim: str, utterance: str, min_overlap: float = 0.5) -> bool:
    """AI 가 뽑은 기억이 사용자의 실제 발화에 근거하는지 — 기억 내용의 핵심 조각 절반 이상이 발화에 있어야 함.
    (‘사용자는 …을 좋아함’ 같은 틀 문구는 제외하고 비교)"""
    body = re.sub(r"(사용자(는|가|의)?|을\(를\)|좋아함|싫어함|선호함?|원함|예정|이다|함)", " ", claim)
    cg, ug = grams(body), grams(utterance)
    if not cg:
        return False
    return len(cg & ug) / len(cg) >= min_overlap


_REL_DAYS = [(r"그저께|그제", 2, 2), (r"어제", 1, 1), (r"오늘|아까", 0, 0), (r"지난\s*주|저번\s*주", 7, 13),
             (r"이번\s*주", 0, 6), (r"며칠\s*전", 2, 6), (r"지난\s*달|저번\s*달", 28, 62)]


def time_scope(text: str, now: float | None = None) -> tuple[float, float, str] | None:
    """'어제 뭐 얘기했지?' → (시작, 끝, '어제')"""
    import datetime as _dt
    now = now or time.time()
    today = _dt.datetime.fromtimestamp(now).replace(hour=0, minute=0, second=0, microsecond=0)
    for pat, a, b in _REL_DAYS:
        m = re.search(pat, text)
        if m:
            t0 = (today - _dt.timedelta(days=b)).timestamp()
            t1 = (today - _dt.timedelta(days=a)).timestamp() + 86400
            return t0, min(t1, now + 1), m.group(0)
    return None


# v0.12 개념 묶음 — 같은 뜻·가까운 말을 함께 찾음 ("링크 품질" 질문에 "통신 끊김" 기억, "기한" 질문에 "까지 넘기기로" 기억).
# 형태소·임베딩 모델 없이 가볍게 쓰는 방식이라 완전한 의미 검색은 아님 (docs/VERIFICATION_v0.12.md)
CONCEPTS = [
    {"배터리", "전지", "잔량", "충전", "리포", "lipo", "셀", "전압", "방전"},
    {"통신", "링크", "텔레메트리", "무선", "신호", "끊김", "끊겨", "끊기", "rssi", "안테나", "케이블"},
    {"gps", "위성", "측위", "hdop", "위치", "튀어", "튀는", "rtk"},
    {"바람", "풍속", "돌풍", "기상", "날씨"},
    {"보고서", "리포트", "결과서", "문서", "보고", "초안"},
    {"마감", "기한", "데드라인", "까지", "넘기", "제출", "일정"},
    {"결선도", "배선", "결선", "와이어링", "fcc", "인터페이스"},
    {"시험", "테스트", "비행시험", "실증", "시험비행"},
    {"출장", "해외", "오리건", "미국"},
    {"정산", "비용", "영수증", "경비", "출장비"},
    {"고장", "이상", "불량", "문제", "오류", "에러"},
    {"점심", "식사", "밥", "메뉴", "저녁"},
    {"회식", "술자리", "모임"},
    {"목표", "계획", "할 일", "우선순위"},
    {"결정", "정했", "하기로", "확정"},
    {"모터", "esc", "프로펠러", "프롭", "진동"},
    {"컴퍼스", "자력계", "나침반", "캘리브레이션", "보정"},
    # v0.13 사람에 대한 선호·관심사도 같은 뜻 묶음으로 (예: '졸리다' → '커피 끊고 차만 마심' 기억)
    {"커피", "카페인", "차만", "녹차", "졸려", "졸리", "잠이", "피곤"},
    {"운동", "헬스", "러닝", "달리기", "등산", "자전거"},
    {"음악", "노래", "플레이리스트", "가수"},
    {"매운", "맵", "짠", "단거", "음식", "메뉴", "먹"},
]


def _eul(w: str) -> str:
    """을/를 — 마지막 글자 받침으로"""
    c = (w or " ")[-1]
    if "가" <= c <= "힣":
        return "을" if (ord(c) - 0xAC00) % 28 else "를"
    return "을(를)"


def expand_terms(text: str) -> set[str]:
    """질문에 든 말과 같은 개념 묶음의 다른 말들 (질문에 이미 있는 말은 제외)"""
    t = (text or "").lower()
    out = set()
    for grp in CONCEPTS:
        if any(w in t for w in grp):
            out |= {w for w in grp if w not in t}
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
        # v0.7 열 추가 (기존 DB 그대로 이어서 사용)
        cols = {r["name"] for r in self.db.execute("PRAGMA table_info(memories)")}
        for c, ddl in (("tier", "TEXT DEFAULT 'important'"), ("confidence", "REAL DEFAULT 0.8"),
                       ("status", "TEXT DEFAULT 'active'"), ("evidence", "TEXT"), ("replaced_by", "INTEGER"),
                       ("project", "TEXT"), ("ref", "TEXT")):           # v0.8 프로젝트·관련 파일
            if c not in cols:
                self.db.execute(f"ALTER TABLE memories ADD COLUMN {c} {ddl}")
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

    def add(self, kind: str, text: str, importance: float = 0.5, source: str = "auto", key: str | None = None,
            evidence: str | None = None, confidence: float | None = None, tier: str | None = None,
            project: str | None = None, ref: str | None = None) -> dict:
        """기억 추가.
        - key 가 같은 기억(예: profile:role)의 내용이 바뀌면: 이전 기억은 '대체됨'으로 남기고 새 기억을 씀 (수정 이력)
        - 내용이 거의 같은 기억은 합침 (중복 관리)"""
        text = re.sub(r"\s+", " ", text).strip()[:500]
        if not text:
            raise ValueError("빈 기억")
        now = time.time()
        conf = confidence if confidence is not None else SOURCE_CONF.get(source, 0.7)
        tier = tier or classify_tier(kind, text, importance)
        ev = (evidence or "")[:300] or None
        with self.lock:
            if key:
                r = self.db.execute("SELECT * FROM memories WHERE key=? AND status='active'", (key,)).fetchone()
                if r:
                    if similarity(r["text"], text) >= 0.75 or r["text"] == text:
                        # 같은 내용을 다시 들은 경우: 더 확실한 출처(사용자 말함)를 낮은 출처로 덮지 않음
                        src = source if conf >= (r["confidence"] if r["confidence"] is not None else 0) else r["source"]
                        self.db.execute("UPDATE memories SET text=?, importance=MAX(importance,?), updated=?, source=?, "
                                        "confidence=MAX(confidence,?) WHERE id=?", (text, importance, now, src, conf, r["id"]))
                        self.db.commit()
                        return {**dict(r), "text": text, "updated": now, "merged": True}
                    cur = self.db.execute(
                        "INSERT INTO memories(kind,text,key,importance,source,created,updated,last_used,tier,confidence,status,evidence,project,ref) "
                        "VALUES(?,?,?,?,?,?,?,?,?,?,'active',?,?,?)", (kind, text, key, importance, source, now, now, None, tier, conf, ev,
                                                                   project, ref))
                    self.db.execute("UPDATE memories SET status='superseded', replaced_by=?, key=NULL, updated=? WHERE id=?",
                                    (cur.lastrowid, now, r["id"]))
                    self.db.commit()
                    out = self._row(self.db.execute("SELECT * FROM memories WHERE id=?", (cur.lastrowid,)).fetchone())
                    return {**out, "replaced": dict(r)}
            for r in self.db.execute("SELECT * FROM memories WHERE kind=? AND status='active'", (kind,)).fetchall():
                if similarity(r["text"], text) >= 0.75:
                    keep = text if len(text) >= len(r["text"]) else r["text"]
                    self.db.execute("UPDATE memories SET text=?, importance=MAX(importance,?), updated=?, "
                                    "confidence=MAX(confidence,?) WHERE id=?", (keep, importance, now, conf, r["id"]))
                    self.db.commit()
                    return {**dict(r), "text": keep, "merged": True}
            cur = self.db.execute(
                "INSERT INTO memories(kind,text,key,importance,source,created,updated,last_used,tier,confidence,status,evidence,project,ref) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,'active',?,?,?)", (kind, text, key, importance, source, now, now, None, tier, conf, ev,
                                                           project, ref))
            self.db.commit()
            return self._row(self.db.execute("SELECT * FROM memories WHERE id=?", (cur.lastrowid,)).fetchone())

    def correct(self, mid: int, new_text: str, source: str = "user") -> dict | None:
        """잘못된 기억 수정: 이전 내용은 '대체됨'으로 남기고 새 내용을 확신도 높게 저장"""
        old = self.get(mid)
        if not old:
            return None
        now = time.time()
        with self.lock:
            cur = self.db.execute(
                "INSERT INTO memories(kind,text,key,importance,source,created,updated,last_used,tier,confidence,status,evidence,pinned) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,'active',?,?)",
                (old["kind"], new_text.strip()[:500], old["key"], max(old["importance"], 0.7), source, now, now, None,
                 old.get("tier") or "important", SOURCE_CONF.get(source, 0.9), "사용자 정정", old["pinned"]))
            self.db.execute("UPDATE memories SET status='superseded', replaced_by=?, key=NULL, pinned=0, updated=? WHERE id=?",
                            (cur.lastrowid, now, mid))
            self.db.commit()
        return self.get(cur.lastrowid)

    def history_of(self, mid: int) -> list[dict]:
        """이 기억이 대체한 이전 내용들 (최근 것부터)"""
        out, cur = [], mid
        for _ in range(10):
            r = self.db.execute("SELECT * FROM memories WHERE replaced_by=?", (cur,)).fetchone()
            if not r:
                break
            out.append(dict(r)); cur = r["id"]
        return out

    def between(self, t0: float, t1: float, kinds: tuple = ("summary", "task", "fact", "flight", "note", "episode", "goal")) -> list[dict]:
        """기간 회상: 그 기간에 만들어진 기억 — v0.11: 사용자가 말한 결정·기술 문제(episode)와 목표를 먼저, 그다음 대화 요약"""
        q = ",".join("?" * len(kinds))
        rows = self.db.execute(f"SELECT * FROM memories WHERE status='active' AND kind IN ({q}) AND created BETWEEN ? AND ? "
                               "ORDER BY (kind='episode' AND text LIKE '[%') DESC, (kind='goal') DESC, (kind='summary') DESC, created DESC LIMIT 8",
                               (*kinds, t0, t1)).fetchall()
        return [dict(r) for r in rows]

    def update(self, mid: int, **f) -> dict | None:
        allowed = {k: v for k, v in f.items() if k in ("text", "importance", "pinned", "kind", "tier", "status", "project", "confidence")}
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

    def list(self, kind: str | None = None, q: str | None = None, limit: int = 300, include_old: bool = False,
             project: str | None = None) -> list[dict]:
        cond = [] if include_old else ["status='active'"]
        args: list = []
        if kind:
            cond.append("kind=?"); args.append(kind)
        if project:
            cond.append("project=?"); args.append(project)
        where = (" WHERE " + " AND ".join(cond)) if cond else ""
        rows = self.db.execute("SELECT * FROM memories" + where + " ORDER BY pinned DESC, updated DESC LIMIT ?",
                               (*args, limit)).fetchall()
        out = [dict(r) for r in rows]
        if q:
            out = [r for r in out if q.lower() in r["text"].lower()]
        return out

    def projects(self) -> list[str]:
        return [r["project"] for r in self.db.execute(
            "SELECT DISTINCT project FROM memories WHERE project IS NOT NULL AND project<>'' AND status='active'")]

    def related(self, ref: str | None = None, text: str | None = None, k: int = 5) -> list[dict]:
        """문서 ↔ 대화 연결: 같은 파일을 가리키는 기억, 또는 내용이 비슷한 업무 기억"""
        out = []
        if ref:
            out = [dict(r) for r in self.db.execute("SELECT * FROM memories WHERE ref=? AND status='active' ORDER BY updated DESC",
                                                    (ref,)).fetchall()]
        if text:
            for m in self.search(text, k, kinds=("doc", "work", "task", "summary", "fact")):
                if m["id"] not in {x["id"] for x in out}:
                    out.append(m)
        return out[:k]

    def consolidate(self, older_days: int = 14) -> int:
        """오래된 대화 요약을 월별 한 줄로 합침 (원본은 '대체됨'으로 남겨 이력 유지)"""
        cut = time.time() - older_days * 86400
        rows = [dict(r) for r in self.db.execute(
            "SELECT * FROM memories WHERE kind='summary' AND status='active' AND pinned=0 AND created<? AND "
            "(evidence IS NULL OR evidence<>'monthly') ORDER BY created", (cut,)).fetchall()]
        groups: dict[str, list] = {}
        for r in rows:
            groups.setdefault(time.strftime("%Y-%m", time.localtime(r["created"])), []).append(r)
        n = 0
        for month, rs in groups.items():
            if len(rs) < 4:
                continue
            seen, bits = set(), []
            for r in rs:
                t = re.sub(r"^\d{2}월 \d{2}일\s*", "", r["text"]).strip()
                k = t[:24]
                if k not in seen:
                    seen.add(k)
                    bits.append(t.rstrip("."))
            text = f"{month} 대화 요약({len(rs)}회): " + "; ".join(bits)[:420]
            now = time.time()
            with self.lock:
                cur = self.db.execute(
                    "INSERT INTO memories(kind,text,importance,source,created,updated,tier,confidence,status,evidence) "
                    "VALUES('summary',?,0.5,'eve',?,?,'important',0.85,'active','monthly')", (text, rs[-1]["created"], now))
                self.db.executemany("UPDATE memories SET status='superseded', replaced_by=?, updated=? WHERE id=?",
                                    [(cur.lastrowid, now, r["id"]) for r in rs])
                self.db.commit()
            n += 1
        return n

    def backup_to(self, dst: Path):
        """실행 중에도 안전하게 DB 복사 (SQLite 백업 API)"""
        with self.lock:
            out = sqlite3.connect(str(dst))
            self.db.backup(out)
            out.close()

    def restore_from(self, src: Path):
        con = sqlite3.connect(str(src))
        try:
            ok = con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='memories'").fetchone()
            if not ok:
                raise ValueError("EVE 기억 백업 파일이 아닙니다")
            with self.lock:
                con.backup(self.db)
        finally:
            con.close()

    def count(self) -> int:
        return self.db.execute("SELECT COUNT(*) c FROM memories WHERE status='active'").fetchone()["c"]

    # ---------- 검색 ----------
    def search(self, query: str, k: int = 6, kinds: tuple | None = None, min_score: float = 0.08) -> list[dict]:
        rows = [dict(r) for r in self.db.execute("SELECT * FROM memories WHERE status='active'").fetchall()]
        if kinds:
            rows = [r for r in rows if r["kind"] in kinds]
        else:                                   # v0.13 농담 기억은 사실 검색에 섞지 않음 (따로 kinds=("banter",)로만)
            rows = [r for r in rows if r["kind"] != "banter"]
        if not rows:
            return []
        qg = grams(query)
        xg = set()
        for w in expand_terms(query):
            xg |= grams(w)
        xg -= qg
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
            rel = (sum(math.log(1 + n / df[x]) for x in hit) +
                   0.6 * sum(math.log(1 + n / df[x]) for x in (xg & g))) / (1 + math.log(1 + len(g)))   # 개념 확장은 가중치 0.6
            # v0.13 같은 뜻 묶음으로만 이어진 기억(예: '졸리다' → '커피 끊고 차만')은 기준을 낮춰 살림 — 직접 겹치는 낱말이 없어 점수가 낮게 나옴
            concept_only = not hit and bool(xg & g)
            if rel < (0.18 if concept_only else 0.35) and not r["pinned"]:
                continue
            age_days = (now - (r["last_used"] or r["updated"] or now)) / 86400
            tierw = {"core": 0.15, "important": 0.05, "casual": -0.05}.get(r.get("tier") or "important", 0)
            score = (rel + 0.25 * r["importance"] + 0.15 * math.exp(-age_days / 14) + (0.2 if r["pinned"] else 0) + tierw) \
                * (0.6 + 0.4 * float(r.get("confidence") if r.get("confidence") is not None else 0.8))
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
        for r in self.db.execute("SELECT key,text FROM memories WHERE key LIKE 'profile:%' AND status='active'").fetchall():
            p[r["key"].split(":", 1)[1]] = r["text"]
        return p

    def recent(self, kind: str, n: int = 3) -> list[dict]:
        return [dict(r) for r in self.db.execute("SELECT * FROM memories WHERE kind=? AND status='active' "
                                                  "ORDER BY created DESC LIMIT ?", (kind, n)).fetchall()]

    # ---------- 정리 ----------
    def cleanup(self, days_unused: int = 60) -> dict:
        """중복 합치기 + 오래·덜 중요·고정 안 된 자동 기억 삭제"""
        removed = merged = 0
        now = time.time()
        with self.lock:
            # 대체된 이전 기억은 최근 5개 이력만 남김
            self.db.execute("DELETE FROM memories WHERE status='superseded' AND id NOT IN "
                            "(SELECT id FROM memories WHERE status='superseded' ORDER BY updated DESC LIMIT 50)")
            rows = [dict(r) for r in self.db.execute("SELECT * FROM memories WHERE status='active' "
                                                     "ORDER BY importance DESC, updated DESC")]
            seen: list[dict] = []
            for r in rows:
                dup = next((s for s in seen if s["kind"] == r["kind"] and similarity(s["text"], r["text"]) >= 0.75), None)
                if dup and not r["pinned"]:
                    self.db.execute("DELETE FROM memories WHERE id=?", (r["id"],))
                    merged += 1
                    continue
                seen.append(r)
                last = r["last_used"] or r["updated"] or now
                old_days = days_unused // 2 if (r.get("tier") == "casual") else days_unused
                if (not r["pinned"] and r["source"] in ("auto", "ai") and r["importance"] < 0.45 and r.get("tier") != "core"
                        and now - last > old_days * 86400):
                    self.db.execute("DELETE FROM memories WHERE id=?", (r["id"],))
                    removed += 1
            # 세션 요약은 최근 30개만
            self.db.execute("DELETE FROM memories WHERE kind='summary' AND pinned=0 AND id NOT IN "
                            "(SELECT id FROM memories WHERE kind='summary' ORDER BY created DESC LIMIT 30)")
            self.db.commit()
        cons = self.consolidate()
        return {"merged": merged, "removed": removed, "consolidated": cons}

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

    def finish_reminder(self, rid: int):
        """v0.15 사용자가 이미 했다고 한 일의 알림 — 지우지 않고 '끝남'으로 (기록은 남김)"""
        with self.lock:
            self.db.execute("UPDATE reminders SET done=1 WHERE id=?", (rid,))
            self.db.commit()

    def delete_reminder(self, rid: int):
        with self.lock:
            self.db.execute("DELETE FROM reminders WHERE id=?", (rid,))
            self.db.commit()


# ---------------- 대화에서 기억할 정보 뽑기 (규칙) ----------------
_END = r"(?:이야|야|입니다|이에요|예요|이고|이며|임|요)?[.!~]*$"


_NOT_NAME = {"학생", "팀장", "혼자", "지금", "바보", "직원", "대표", "사장", "담당", "여기", "거기", "괜찮", "피곤", "오늘", "내일",
             "준비", "출근", "퇴근", "회의", "운전", "점심", "아직", "이제", "그냥", "진짜", "완전", "막내", "신입", "팀원"}


def extract(text: str) -> list[dict]:
    """사용자 발화 → [{kind, text, key?, importance}]  (확실한 표현만; 애매하면 저장하지 않음)"""
    t = text.strip()
    out = []
    m = re.search(r"(?:내|제|나의|저의)\s*이름은\s*([가-힣A-Za-z]{2,12}?)(?:이야|야|입니다|이에요|예요|이고|임|라고)?(?:[\s.,!~]|$)", t)
    if m:
        out.append({"kind": "profile", "key": "profile:name", "text": f"사용자 이름: {m.group(1)}", "importance": 0.95,
                    "value": m.group(1), "field": "name"})
    # v0.11: "나 김성택이야", "저는 김성택입니다" (흔한 보통명사·상태는 제외)
    if not out:
        m = re.search(r"(?:^|[,.!~]\s*|이브\S*\s+)(?:나|저|난|전|나는|저는)\s+([가-힣]{2,4}?)(?:이야|야|입니다|이에요|예요|이고|임)(?:[\s.,!~]|$)", t)
        if m and m.group(1) not in _NOT_NAME and not re.search(r"(했|하|해|된|인)$", m.group(1)):
            out.append({"kind": "profile", "key": "profile:name", "text": f"사용자 이름: {m.group(1)}", "importance": 0.9,
                        "value": m.group(1), "field": "name"})
    m = re.search(r"(?:^|[,.]\s*|이고\s+|고\s+)([가-힣A-Za-z ]{2,15}?)\s*담당(?:이야|이고|입니다|이에요|자야|자예요|하고\s*있어)", t)
    if m and not any(o.get("key") == "profile:role" for o in out):
        out.append({"kind": "profile", "key": "profile:role", "text": f"사용자 직책·역할: {m.group(1).strip()} 담당", "importance": 0.85})
    day = time.strftime("%Y-%m-%d")
    # v0.11 업무 연속성: 결정·기술 문제·계획을 그날 날짜와 함께 경험 기억으로
    asking = bool(re.search(r"(\?|던가|었나|었지|였지|했나|했지|했니|맞아|맞지|아니었|인가|일까|잖아)\s*[.!~]*$", t))
    dec = None if asking else re.search(r"(기로\s*(했|결정했|정했|합의했)|(결정|확정)\s*했|(으로|로)\s*정했)", t)
    iss = re.search(r"(기체|gps|GPS|통신|배터리|모터|컴퍼스|프롭|프로펠러|카메라|GCS|ESC|짐벌|센서|링크|위성|영상|화면|열화상|모듈|송신기|수신기|전원)", t) and \
        re.search(r"(튀|끊기|끊겨|끊김|멈춰|멈춤|멈추|안\s*(돼|되|잡)|고장|불량|이상해|이상이|흔들|떨려|떨림|문제|에러|오류|안\s*켜|안\s*붙)", t)
    if asking:
        iss = None
    # v0.12: 일정(납품·마감 날짜)과 맡은 업무도 업무 맥락으로 기억 (질문은 사실로 저장하지 않음)
    sched = None if asking or dec else re.search(r"(납품|마감|제출|발표|회의|출장|시험|미팅|계약|보고).{0,12}(\d{1,2}\s*월\s*\d{1,2}\s*일|\d{1,2}/\d{1,2}|다음\s*주|이번\s*주|내일|모레|월말|연말)"
                                               r"|(\d{1,2}\s*월\s*\d{1,2}\s*일|\d{1,2}/\d{1,2})\s*(까지|에|부터)", t)
    proj = None if asking or dec else re.search(r"(프로젝트|과제|사업|업무).{0,8}(맡|시작|착수|들어가|담당하게|배정)", t)
    if dec or iss or sched or proj:
        tag = "기술 문제·결정" if dec and iss else ("결정" if dec else "기술 문제" if iss else "일정" if sched else "업무")
        due = ""
        if re.search(r"(까지|마감|기한|에\s*(넘기|제출|보내)|날짜)", t):
            # '다음 주 화요일까지' 같은 상대 날짜는 말한 그날 기준으로 바로 날짜로 바꿔 둠 (다음 날 물어도 같은 날짜)
            try:
                from .work.todo import parse_due
                ts = parse_due(t)
                if ts:
                    lt = time.localtime(ts)
                    due = f", 기한: {lt.tm_mon}/{lt.tm_mday}({'월화수목금토일'[lt.tm_wday]})"
            except Exception:  # noqa: BLE001
                pass
        out.append({"kind": "episode", "text": f"[{tag}] {t.rstrip('.!')} (말한 날: {day}{due})", "importance": 0.8, "source": "user"})
    m = re.search(r"(?:나를|날|저를|절)\s*['\"]?([가-힣A-Za-z ]{1,12}?)['\"]?\s*(?:이)?라고\s*불러", t)
    if m:
        out.append({"kind": "profile", "key": "profile:address", "text": f"호칭: '{m.group(1).strip()}'(으)로 불러 주길 원함",
                    "importance": 0.9, "value": m.group(1).strip(), "field": "address"})
    m = re.search(r"(?:(?:내|제)\s*|(?:^|[.,]\s*|고\s+|요\s+))(?:직책|직함|직급|역할|담당|업무)은\s*(.+?)(?:이고요?|이며|고요?)?" + _END, t)
    if m:
        role = re.split(r"[.!?]\s", m.group(1).strip() + " ")[0].strip()        # v0.17 '총괄이야. 기억해 줘' → '총괄'
        role = re.sub(r"(이야|야|입니다|이에요|예요|이고|임)[.!]?$", "", role).strip()
        out.append({"kind": "profile", "key": "profile:role", "text": f"사용자 직책·역할: {role}",
                    "importance": 0.85})
    m = re.search(r"(?:나는|난|저는|전)\s*(.{1,20}?)\s*(?:을|를)?\s*(좋아해|좋아합니다|선호해|선호합니다|싫어해|싫어합니다|별로야)", t)
    if m:
        verb = "좋아함" if "좋아" in m.group(2) or "선호" in m.group(2) else "싫어함"
        out.append({"kind": "preference", "text": f"사용자는 {m.group(1).strip()}을(를) {verb}", "importance": 0.6})
    # v0.13 생활 습관·선호 바뀜: "커피 끊었어", "이제 차만 마셔", "매운 거 못 먹어", "요즘 러닝 시작했어"
    m = re.search(r"(?:나\s*|저\s*|난\s*|전\s*)?([가-힣A-Za-z]{1,8})\s*(?:을|를)?\s*(끊었|끊기로|끊어|안\s*먹|못\s*먹|안\s*마셔|못\s*마셔|줄이기로|줄였)", t)
    if m and not re.search(r"(전화|연락|통신|링크|신호|영상)", m.group(1)):
        obj = m.group(1)
        if obj in ("거", "것"):
            pw = re.search(r"([가-힣]+)\s*" + obj + r"\s*(?:을|를)?\s*" + re.escape(m.group(2)), t)
            obj = f"{pw.group(1)} {obj}" if pw else obj
        out.append({"kind": "preference", "text": f"사용자는 {obj}{_eul(obj)} {'끊음(안 먹음·안 마심)' if '끊' in m.group(2) or '안' in m.group(2) else '못 먹음' if '못' in m.group(2) else '줄이는 중'}",
                    "importance": 0.6})
    m = re.search(r"(?:이제|요즘)\s*([가-힣A-Za-z]{1,8})\s*만\s*(마셔|먹어|마시|먹)", t)
    if m:
        out.append({"kind": "preference", "text": f"사용자는 요즘 {m.group(1)}만 {'마심' if '마' in m.group(2) else '먹음'}", "importance": 0.6})
    m = re.search(r"(?:요즘|최근|이번\s*달부터)\s*([가-힣A-Za-z]{1,8})\s*(?:을|를)?\s*(시작했|배우기\s*시작|다니기\s*시작)", t)
    if m:
        out.append({"kind": "preference", "text": f"사용자는 요즘 {m.group(1)}{_eul(m.group(1))} 시작함", "importance": 0.5})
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


_CORR = re.compile(r"^(?:아니[야요]?|아뇨|틀렸어|틀렸어요|그게\s*아니라|잘못\s*(?:알고|기억)\S*)[,.!\s]*(.+)$")


def parse_correction(text: str) -> str | None:
    """'아니야, 내 직책은 팀장이야' → '내 직책은 팀장이야' (정정 내용). 정정이 아니면 None"""
    t = text.strip()
    m = _CORR.match(t)
    if m and len(m.group(1)) >= 4:
        return m.group(1).strip()
    m = re.search(r"(?:잘못\s*(?:기억|알고)\s*있|틀리게\s*기억)\S*[,.\s]+(.+)$", t)
    if m and len(m.group(1)) >= 4:
        return m.group(1).strip()
    return None


def parse_reminder(text: str, now: float | None = None) -> tuple[float, str] | None:
    """'10분 뒤에 배터리 확인하라고 알려줘', '3시 30분에 회의 알려줘' → (due, 내용)"""
    now = now or time.time()
    t = text.strip()
    if not re.search(r"(알려\s*줘|알려\s*주세요|알림|알람|깨워|리마인드|말해\s*줘)", t):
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
            dm = re.search(r"(내일|모레|글피)", t)
            off = {"내일": 1, "모레": 2, "글피": 3}[dm.group(1)] if dm else 0      # v0.15 '내일 9시' → 내일 오전 9시
            wk = re.search(r"(다음\s*주\s*|이번\s*주\s*|담주\s*)?([월화수목금토일])요일", t)
            if wk and not dm:
                # v0.17 '금요일 오후 3시에 알림' — 요일을 무시하고 오늘·내일로 잡던 것(최종 점검 실측)
                tgt = "월화수목금토일".index(wk.group(2))
                wd = lt.tm_wday
                if wk.group(1) and re.match(r"(다음|담)", wk.group(1)):
                    off = 7 - wd + tgt
                elif wk.group(1):
                    off = tgt - wd
                else:
                    off = (tgt - wd) % 7
                if off == 0 and time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, h, mi, 0, 0, 0, -1)) < now:
                    off = 7
                if off < 0:
                    return None                      # 이번 주의 이미 지난 요일 — 날짜를 짐작하지 않음
            due = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday + off, h, mi, 0, 0, 0, -1))
            if not off and not (wk and not dm):
                if not m.group(1) and due < now and h < 12:
                    due += 12 * 3600
                if due < now:
                    due += 86400
    if due is None:
        return None
    body = re.sub(r"(\d+\s*(분|시간|초)\s*(뒤|후|있다가)(에)?|(오전|오후)?\s*\d{1,2}\s*시\s*((\d{1,2})\s*분|반)?\s*(에)?)", "", t)
    body = re.sub(r"(내일|모레|글피|((다음|이번|담)\s*주\s*)?[월화수목금토일]요일(에|에는)?)\s*", "", body)
    body = re.sub(r"\s*(알림|알람)\s*(도|을|를|좀|하나)?\s*(좀\s*)?(맞춰|설정해|잡아|걸어|등록해|해)\s*(줘|주세요|줄래|둬|놔)?[.!?]*", " ", body)
    body = re.sub(r"\s*(알려\s*줘|알려\s*주세요|알림|깨워\s*줘?|리마인드\s*해?\s*줘?|말해\s*줘)[.!?]*", " ", body)
    body = re.sub(r"^(이브야?|저기|그리고|그럼|아|참|근데|또)\s+", "", body.strip()).strip(" ,.")
    body = re.sub(r"\s{2,}", " ", body)
    body = re.sub(r"([가-힣])(?:으)?라고$", r"\1기", body).strip()   # '쓰라고' → '쓰기', '확인하라고' → '확인하기'
    body = re.sub(r"(하도록|하게)$", "하기", body)
    # v0.17 '내일 회의는 10시야. 알림 맞춰 줘' → '회의' (시각을 떼고 남은 '는야'·'은 이야' 같은 찌꺼기 정리)
    body = re.sub(r"\s*[.!]\s*$", "", body)
    body = re.sub(r"(은|는|이|가)?\s*(이야|야|예요|이에요|입니다|이다)?\s*[.!]?$", "", body).strip(" ,.")
    body = re.sub(r"(은|는)\s*$", "", body).strip()
    body = re.sub(r"\s+(도|을|를)$", "", body).strip()
    return due, body or "알림"
