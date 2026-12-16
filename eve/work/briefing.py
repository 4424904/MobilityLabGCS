"""출근(그날 첫 실행) 브리핑 · 업무 후속 확인 문장 만들기 — 실제 기록(할 일·알림·작업·대화 요약)만 근거로."""
from __future__ import annotations

import datetime as dt
import time

from .todo import due_text


def briefing(eve, work, morning: bool = False) -> str:
    now = dt.datetime.now()
    parts = []
    if morning:
        hi = "좋은 아침이에요" if now.hour < 11 else "안녕하세요"
        name = eve.brain.address() if hasattr(eve.brain, "address") else ""
        parts.append(f"{name + ', ' if name else ''}{hi}. 오늘 {now.month}월 {now.day}일 브리핑이에요")
    td = work.todos.today()
    if td["overdue"]:
        parts.append("마감이 지난 일이 " + ", ".join(f"'{t['text']}'" for t in td["overdue"][:3]) + " 있어요")
    if td["today"]:
        parts.append("오늘 마감은 " + ", ".join(f"{t['text']}({due_text(t['due']).replace('오늘 ', '')})" for t in td["today"][:4]))
    end = now.replace(hour=23, minute=59).timestamp()
    rem = [r for r in eve.memory.reminders() if r["due"] <= end]
    if rem:
        parts.append("알림 예정: " + ", ".join(f"{time.strftime('%H시 %M분', time.localtime(r['due']))} {r['text']}" for r in rem[:3]))
    if td["undated"] and not (td["overdue"] or td["today"]):
        parts.append(f"마감 없는 할 일이 {len(td['undated'])}개 있어요. 먼저 '{td['undated'][0]['text']}'부터 보시면 어떨까요")
    un = work.store.unfinished()
    if un:
        j = sorted(un, key=lambda x: -x.created)[0]
        why = {"interrupted": "EVE 가 꺼지면서 멈춘", "awaiting": "승인을 기다리던", "failed": "도중에 실패한"}[j.status]
        parts.append(f"{why} 작업 '{j.title}'이 있어요. 다시 할지 말씀해 주세요")
    last = eve.memory.recent("summary", 1)
    if last and time.time() - (last[0].get("created") or 0) < 4 * 86400:
        parts.append(f"지난번에는 {last[0]['text'].rstrip('.')}")
    an = work.sys.anomalies()
    if an:
        parts.append("PC 쪽은 " + an[0]["text"])
    src = eve.hub.source_kind
    if src == "sim":
        parts.append("기체 데이터는 지금 시험 모드(가상)예요")
    if len(parts) <= (1 if morning else 0):
        parts.append("오늘은 등록된 할 일이나 일정이 없어요. 할 일이 생기면 말로 알려 주세요")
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
