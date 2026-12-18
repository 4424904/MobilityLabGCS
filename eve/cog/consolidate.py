"""v0.16 기억 정리 (Consolidation) — 대화 원문을 쌓는 대신, 반복되는 업무와 경험을 구조로 정리.

기억의 네 층 (memory.db 의 kind 로 구분, 화면 '기억 구조'에서 확인)
- 단기: 이번 실행의 대화(두뇌 short) — 저장하지 않음, 재시작하면 대화 요약(summary)으로만 이어짐
- 장기: 사용자 정보·선호·사실 (profile, preference, fact)
- 경험: 일어난 일·결정·결과, 대화 요약, 이브의 판단·실수 (episode, flight, summary, self)
- 업무: 업무 기록·문서 요약·할 일·계획·반복 패턴 (task, work, doc + 할 일 표·계획 기록)

정리 규칙 (실행 시작·대화 마무리 때)
- 반복 업무: 할 일·알림·계획에서 같은 일이 '같은 요일'에 2주 이상 되풀이되면 '[업무 패턴] 매주 X요일 …'으로 한 줄 (근거 횟수 포함)
  — 사용자가 말한 것이 아니라 이브가 기록에서 찾은 것이므로 확신도 0.7, 출처 'derived'(추정으로 표시)
- 이미 있는 패턴이면 횟수만 갱신, 더 이상 반복되지 않으면(6주) 지움
"""
from __future__ import annotations

import datetime as dt
import re
import time

WEEK = "월화수목금토일"
STOP = {"알림", "할", "일", "하기", "준비", "오늘", "내일", "모레", "확인", "정리", "보내기"}


def _key(text: str) -> str:
    words = [w for w in re.findall(r"[가-힣A-Za-z0-9]{2,}", text) if w not in STOP]
    return " ".join(words[:3])


def layers(memory) -> dict:
    """층별 개수와 최근 항목 (화면·자기 점검용)"""
    groups = {"장기": ("profile", "preference", "fact"), "경험": ("episode", "flight", "summary", "self"),
              "업무": ("task", "work", "doc")}
    out = {}
    for name, kinds in groups.items():
        rows = []
        for k in kinds:
            rows += memory.recent(k, 50)
        rows.sort(key=lambda r: r.get("updated") or r.get("created") or 0, reverse=True)
        out[name] = {"count": len(rows), "recent": [r["text"][:60] for r in rows[:3]]}
    return out


def find_work_patterns(events: list[tuple[float, str]], now: float | None = None, weeks: int = 6) -> list[dict]:
    """events: (시각, 내용). 같은 요일에 서로 다른 2주 이상 나온 같은 일 → 패턴"""
    now = now or time.time()
    by = {}
    for t, text in events:
        if t < now - weeks * 7 * 86400 or t > now + 14 * 86400:
            continue
        k = _key(text)
        if not k:
            continue
        d = dt.datetime.fromtimestamp(t)
        by.setdefault((k, d.weekday()), {"weeks": set(), "text": text, "n": 0, "hours": []})
        g = by[(k, d.weekday())]
        g["weeks"].add(d.isocalendar()[:2])
        g["n"] += 1
        g["hours"].append(d.hour)
    out = []
    for (k, wd), g in by.items():
        if len(g["weeks"]) >= 2:
            hrs = sorted(g["hours"])
            h = hrs[len(hrs) // 2]
            out.append({"key": f"pattern:{k}:{wd}", "weekday": wd, "n": len(g["weeks"]),
                        "text": f"[업무 패턴] 매주 {WEEK[wd]}요일 {h}시 무렵 '{re.sub(r'[.!?]$', '', g['text'])[:40]}' (최근 {len(g['weeks'])}주 반복, 기록에서 찾음)"})
    return out


def collect_events(memory, todos=None) -> list[tuple[float, str]]:
    ev = []
    try:
        with memory.lock:
            ev += [(r[0], r[1]) for r in memory.db.execute("SELECT due, text FROM reminders").fetchall()]
    except Exception:  # noqa: BLE001
        pass
    if todos is not None:
        try:
            for t in todos.list(None):
                ts = t.get("due") or t.get("done_at") or t.get("created")
                if ts:
                    ev.append((ts, t["text"]))
        except Exception:  # noqa: BLE001
            pass
    return ev


def consolidate(memory, todos=None, now: float | None = None) -> dict:
    """반복 업무 패턴을 업무 기억으로 정리. 반환: 추가·갱신·삭제 수"""
    now = now or time.time()
    pats = find_work_patterns(collect_events(memory, todos), now)
    have = {m.get("key"): m for m in memory.recent("work", 200) if str(m.get("key") or "").startswith("pattern:")}
    added = updated = removed = 0
    for p in pats:
        old = have.pop(p["key"], None)
        if old is None:
            memory.add("work", p["text"], 0.6, "derived", key=p["key"], confidence=0.7)
            added += 1
        elif old["text"] != p["text"]:
            memory.update(old["id"], text=p["text"]) if hasattr(memory, "update") else None
            updated += 1
    for k, m in have.items():          # 더 이상 반복되지 않는 패턴
        try:
            memory.delete(m["id"])
            removed += 1
        except Exception:  # noqa: BLE001
            pass
    return {"added": added, "updated": updated, "removed": removed, "patterns": len(pats)}
