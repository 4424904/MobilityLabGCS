"""출근(그날 첫 실행) 브리핑 · 업무 후속 확인 문장 만들기 — 실제 기록(할 일·알림·작업·대화 요약)만 근거로."""
from __future__ import annotations

import re
import datetime as dt
import time

from .todo import due_text
from ..timefmt import kt


def briefing(eve, work, morning: bool = False) -> str:
    now = dt.datetime.now()
    parts = []
    if morning:
        hi = "좋은 아침이에요" if now.hour < 11 else "안녕하세요"
        name = eve.brain.address() if hasattr(eve.brain, "address") else ""
        parts.append(f"{name + ', ' if name else ''}{hi}. 오늘 {now.month}월 {now.day}일 브리핑이에요")
    dc = getattr(eve, "db_check", {}) or {}
    if dc.get("restored"):
        parts.append(f"기억 데이터가 손상돼 있어 최근 백업({dc['restored']})에서 복원했어요. 그 뒤의 기억은 빠졌을 수 있어요")
    elif dc and not dc.get("ok", True):
        parts.append("기억 데이터가 손상돼 새로 시작했어요. 손상된 파일은 따로 보관해 뒀어요")
    if getattr(eve, "prev_crash", None) and morning:
        parts.append("지난번에는 EVE 가 정상적으로 종료되지 않았어요. 멈춘 작업이 있으면 이어서 할 수 있어요")
    td = work.todos.today()
    if td["overdue"]:
        parts.append("마감이 지난 일이 " + ", ".join(f"'{t['text']}'" for t in td["overdue"][:3]) + " 있어요")
    if td["today"]:
        parts.append("오늘 마감은 " + ", ".join(f"{t['text']}({due_text(t['due']).replace('오늘 ', '')})" for t in td["today"][:4]))
    end = now.replace(hour=23, minute=59).timestamp()
    rem = [r for r in eve.memory.reminders() if r["due"] <= end]
    if rem:
        parts.append("알림 예정: " + ", ".join(f"{kt('%H시 %M분', r['due'])} {r['text']}" for r in rem[:3]))
    if td["undated"] and not (td["overdue"] or td["today"]):
        parts.append(f"마감 없는 할 일이 {len(td['undated'])}개 있어요. 먼저 '{td['undated'][0]['text']}'부터 보시면 어떨까요")
    mat = related_material(eve, work, (td["overdue"] + td["today"] + td["undated"])[:1])
    if mat:
        parts.append(mat)
    un = work.store.unfinished()
    if un:
        j = sorted(un, key=lambda x: -x.created)[0]
        why = {"interrupted": "EVE 가 꺼지면서 멈춘", "awaiting": "승인을 기다리던", "failed": "도중에 실패한"}[j.status]
        parts.append(f"{why} 작업 '{j.title}'이 있어요. 다시 할지 말씀해 주세요")
    if not (td["overdue"] or td["today"] or td["undated"] or rem or un):
        # v0.16 할 일이 없을 때 '시험 모드예요'·'지난번에는 …'만 말하던 것(장시간 실행 실측) — 없다는 사실을 먼저
        parts.append("오늘은 등록된 할 일이나 일정이 없어요")
    th = recent_threads(eve, 3)
    if th:
        parts.append("최근에 정하거나 겪은 일은 " + "; ".join(th[:3]) + "예요")
    last = eve.memory.recent("summary", 1)
    if last and time.time() - (last[0].get("created") or 0) < 4 * 86400 and not th:
        parts.append(f"지난번에는 {last[0]['text'].rstrip('.')}")
    an = work.sys.anomalies()
    if an:
        parts.append("PC 쪽은 " + an[0]["text"])
    src = eve.hub.source_kind
    if src == "sim":
        parts.append("기체 데이터는 지금 시험 모드(가상)예요")
    return ". ".join(parts) + "."


def morning_due(eve, work) -> bool:
    """오늘 아직 브리핑을 안 했고, 설정 시각 이후인지"""
    p = eve.settings.get("proactive") or {}
    if not p.get("briefing", True) or p.get("level") == "off":
        return False
    today = time.strftime("%Y-%m-%d")
    if eve.memory.meta_get("briefing_day") == today:
        return False
    return dt.datetime.now().hour >= int(p.get("briefing_hour", 6))


def _decision_gist(t: str) -> str:
    """v0.17 기록 머리말('[결정] 12/19 사용자가 …')을 빼고 사람이 말하듯 — 실측: 머리말이 답에 그대로 나옴"""
    t = re.sub(r"^\[결정\]\s*(\d{1,2}/\d{1,2}\s*)?(사용자(가|:)\s*)?", "", t)
    t = re.sub(r"\s*\('[^']*'\)\s*$", "", t).split(" → ")[0]
    t = re.sub(r"\s*장비를\s*", " ", t).strip()
    return t[:60]


def wrapup(eve, work) -> str:
    """업무 종료 정리 — 오늘 실제 기록(완료 작업·할 일·결정·멈춘 일)만 근거로. 내일 준비 한 가지"""
    start = dt.datetime.now().replace(hour=0, minute=0, second=0).timestamp()
    jobs = [j for j in work.store.jobs.values() if j.created >= start]
    done = [j for j in jobs if j.status == "done"]
    failed = [j for j in jobs if j.status == "failed"]
    td = work.todos.today()
    done_todos = td["done_today"]
    open_t = work.todos.list("open")
    eps = [m for m in eve.memory.list("episode", limit=60) if (m.get("created") or 0) >= start and m["text"].startswith("[결정")]
    parts = []
    if done or done_todos:
        bits = [j.title for j in done[:3]] + [t["text"] for t in done_todos[:3]]
        parts.append(f"오늘 끝낸 일은 {', '.join(bits)}" + (f" 외 {len(done) + len(done_todos) - len(bits)}건" if len(done) + len(done_todos) > len(bits) else "") + "이에요")
    else:
        parts.append("오늘 EVE 로 끝낸 작업이나 할 일 기록은 없어요")
    if failed:
        parts.append(f"'{failed[-1].title}' 작업은 실패했어요({failed[-1].result[:60]})")
    # v0.18 이브가 오늘 실제로 한 일(권한 기록: 알림·조건 감시·기억 저장 등) — 40분 대화 실측: "오늘 완료된 작업 기록은 없어요"만 말함
    try:
        acts = [x for x in eve.perms.audit(limit=120) if (x.get("t") or 0) >= start and x.get("event") == "executed"]
    except Exception:  # noqa: BLE001
        acts = []
    if acts:
        names = {"reminder.create": "알림", "memory.write": "기억 저장", "todo.write": "할 일"}
        cnt: dict = {}
        for x in acts:
            n = names.get(x.get("capability"), "")
            if n:
                cnt[n] = cnt.get(n, 0) + 1
        if cnt:
            parts.append("제가 실제로 한 건 " + ", ".join(f"{k} {v}건" for k, v in cnt.items()) + "이에요")
    if eps:
        parts.append("오늘 정한 것은 " + "; ".join(_decision_gist(e["text"]) for e in eps[:2]) + "예요")
    if open_t:
        tomorrow = dt.datetime.now() + dt.timedelta(days=1)
        t_end = tomorrow.replace(hour=23, minute=59).timestamp()
        nxt = [t for t in open_t if t["due"] and t["due"] <= t_end]
        first = (nxt or open_t)[0]
        parts.append(f"남은 할 일은 {len(open_t)}개이고, 내일은 '{first['text']}'" + (f"({due_text(first['due'])})" if first["due"] else "") + "부터 보시면 돼요")
    un = work.store.unfinished()
    if un:
        parts.append(f"멈춘 작업 '{un[-1].title}'은 '멈춘 작업 다시 해줘'라고 하시면 이어서 할 수 있어요")
    eve.memory.meta_set("wrapup_day", time.strftime("%Y-%m-%d"))
    eve.memory.meta_set("wrapup_text", "; ".join(parts)[:600])
    return ". ".join(parts) + "."


def continuation(eve, work) -> str:
    """'어제 하던 거 이어서' — 마지막 업무 정리·대화 요약·멈춘 작업·남은 할 일. 기록이 없으면 빈 문자열"""
    parts = []
    wt = eve.memory.meta_get("wrapup_text", "") or ""
    wd = eve.memory.meta_get("wrapup_day", "") or ""
    if wt and wd != time.strftime("%Y-%m-%d"):
        parts.append(f"{wd[5:].replace('-', '/')} 업무 정리 기준으로는 {wt}")
    last = eve.memory.recent("summary", 1)
    if last and not parts:
        parts.append(f"마지막 대화는 {last[0]['text'][:140].rstrip('.')}")
    eps = recent_threads(eve, days=7)
    if eps:
        parts.append("최근에 정하거나 겪은 일은 " + "; ".join(eps[:3]) + "예요")
    un = work.store.unfinished()
    if un:
        parts.append(f"'{un[-1].title}' 작업이 중간에 멈춰 있어요")
    open_t = work.todos.list("open")
    if open_t:
        parts.append("남은 할 일은 " + ", ".join(t["text"] for t in open_t[:3]) + "예요")
    return ". ".join(parts) + "." if parts else ""


def recent_threads(eve, days: int = 7) -> list[str]:
    """v0.11 업무 연속성: 사용자가 말한 결정·기술 문제 (최근 N일, 새것 먼저) → '말한 날 + 내용' 짧은 문장"""
    since = time.time() - days * 86400
    rows = [m for m in eve.memory.list("episode", limit=200)
            if (m.get("created") or 0) >= since and re.match(r"\[(결정|기술 문제|기술 문제·결정)\]", m["text"])]
    rows.sort(key=lambda m: m.get("created") or 0, reverse=True)
    out = []
    for m in rows:
        tag = re.match(r"\[([^\]]+)\]", m["text"]).group(1)
        due = re.search(r"기한: ([^)]+)\)$", m["text"])
        body = re.sub(r"^\[[^\]]+\]\s*|\s*\(말한 날: [^)]*\)$", "", m["text"]) + (f" (기한 {due.group(1)})" if due else "")
        body = re.sub(r"^(그리고|그럼|아|참)\s*,?\s*", "", body)
        out.append(f"({time.strftime('%m/%d', time.localtime(m['created']))} {tag}) {body[:70]}")
    return out



def related_material(eve, work, todos: list) -> str:
    """v0.12 업무 시작 전 자료 제안: 가장 먼저 할 일과 이름이 닿는 문서(허용 폴더 안)를 한두 개 알려 줌. 못 찾으면 말하지 않음"""
    if not todos or not getattr(work, "files", None):
        return ""
    try:
        if eve.perms.policy("file.read") == "deny":
            return ""
        words = [w for w in re.findall(r"[가-힣A-Za-z0-9]{2,}", todos[0]["text"]) if w not in ("검토", "작성", "확인", "정리", "준비")]
        if not words:
            return ""
        hits = work.files.search(max(words, key=len), None, None, 2, False)
        names = [h["name"] for h in hits][:2]
        return f"'{todos[0]['text']}'에 쓸 만한 문서로 {', '.join(names)}이 있어요" if names else ""
    except Exception:  # noqa: BLE001
        return ""
