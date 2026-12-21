"""능동 대화 — 묻지 않아도 이브가 먼저 말하는 경우.

빈도 단계 (설정 > 능동 대화)
  off    : 안전 경고만 (규칙 엔진 경고·연결 등 v0.2 안내는 '능동 음성 안내' 설정을 따름)
  low    : + 시작 인사, 리마인더
  normal : + 이전 대화 브리핑, 놓친 경고 재알림, 배터리 예측 경고, 비행 후 기억 제안
  high   : + 비행 중 조용할 때 상황 요약, 상태 변화 알림을 더 자주
같은 내용은 반복하지 않고, 안전 외 능동 발화 사이에는 최소 간격을 둡니다.

v0.7: 개입 판단 — 사용자가 말하는 중·이브가 말하는 중·방금 대화한 직후·이륙/착륙 중에는
안전과 직접 관련된 알림(배터리 예측·놓친 경고)만 하고, 나머지(리마인더·제안·변화 알림·요약)는 미룹니다.
변화 알림: 비행 중 풍속이 5분 사이 2.5 m/s 이상 세지거나 통신 품질이 15%p 이상 떨어지면 먼저 짚어 줍니다.

v0.8: 업무 능동 지원 (설정 > 능동 대화에서 범위별로 켜고 끔)
- 출근 브리핑: 그날 첫 실행(또는 첫 대화) 때 할 일·마감·알림·미완료 작업·지난 대화·PC 이상을 한 번에
- PC 이상: CPU 과부하 지속·메모리 부족·저장공간 부족·네트워크 끊김 (같은 내용은 30분~하루 안에 반복 안 함)
- 할 일: 마감 30분 전 한 번, 지난 마감은 하루 한 번
- 제안: 업무일지를 쓰던 시간대·다운로드 폴더가 많이 쌓였을 때 (각각 하루·일주일에 한 번)
- 회의·발표 중(Zoom·Teams 회의 창, 슬라이드 쇼)이면 안전 경고 외에는 말하지 않음
- 반복 방지 기록은 재시작 후에도 유지 (memory.db meta)

v0.14: 사교 계층 (eve/mind/initiative.py) — 알려 준 계획의 결과 묻기, 하루 지난 기술 문제 재확인, 한가할 때 가벼운 한마디(높음).
사용자가 근처에 있을 때(최근 30분 안에 대화)만, 방금 대화한 직후(3분)·바쁠 때·밤에는 하지 않음. 반응이 나쁘면 스스로 줄임.
말은 AI 가 있으면 이브의 인격으로 한 문장 생성(근거 밖 사실 금지), 없으면 근거를 담은 짧은 문장.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import time
from pathlib import Path

from .mind.awareness import Awareness

LEVELS = {"off": 0, "low": 1, "normal": 2, "high": 3}
MIN_GAP = {1: 120, 2: 45, 3: 20}


class Proactive:
    def __init__(self, eve):
        self.eve = eve
        self.last_said = 0.0
        self.said_keys: dict[str, float] = {}
        self.flight_was = False
        self.greeted = False
        self.busy_reason = ""
        self._work_t = 0.0
        try:
            self.durable: dict[str, float] = json.loads(eve.memory.meta_get("proactive_keys", "{}") or "{}")
        except ValueError:
            self.durable = {}

    @property
    def scope(self) -> dict:
        return self.eve.settings.get("proactive") or {}

    def _once(self, key: str, every_s: float) -> bool:
        """재시작해도 유지되는 반복 방지"""
        now = time.time()
        if now - self.durable.get(key, 0) < every_s:
            return False
        self.durable[key] = now
        self.durable = {k: v for k, v in self.durable.items() if now - v < 8 * 86400}
        try:
            self.eve.memory.meta_set("proactive_keys", json.dumps(self.durable))
        except Exception:  # noqa: BLE001
            pass
        return True

    def dnd(self) -> bool:
        """사용자가 '○분 동안 조용히'라고 한 방해 금지 시간인지"""
        return time.time() < float((self.eve.settings.get("proactive") or {}).get("dnd_until") or 0)

    def focus_reason(self) -> str:
        if self.dnd():
            return "방해 금지 중"
        """회의·발표 중이면 이유 문자열 (설정에서 끌 수 있음)"""
        if not self.scope.get("respect_focus", True):
            return ""
        w = getattr(self.eve, "work", None)
        if not w:
            return ""
        try:
            return w.sys.meeting(w.window())
        except Exception:  # noqa: BLE001
            return ""

    @property
    def level(self) -> int:
        return LEVELS.get((self.eve.settings.get("proactive") or {}).get("level", "normal"), 2)

    def _can(self, key: str, min_level: int, repeat_s: float) -> bool:
        if self.level < min_level:
            return False
        now = time.time()
        if now - self.said_keys.get(key, 0) < repeat_s:
            return False
        if now - self.last_said < MIN_GAP.get(self.level, 45):
            return False
        return True

    def _say(self, key: str, text: str, level: str = "info"):
        if self.dnd() and level != "warning":          # 방해 금지: 안전 경고만
            self.said_keys[key] = time.time()
            return
        self.said_keys[key] = self.last_said = time.time()
        self.eve.proactive_say(text, level)

    # ---------- 시작 인사 ----------
    def startup_text(self) -> str:
        t = self._startup_text()
        notes = []
        dc = getattr(self.eve, "db_check", {}) or {}
        if dc.get("restored") and "복원" not in t:
            notes.append(f"기억 데이터가 손상돼 있어 최근 백업에서 복원했어요.")
        if getattr(self.eve, "prev_crash", None) and "정상적으로 종료" not in t:
            un = getattr(self.eve, "work", None) and self.eve.work.store.unfinished()
            notes.append("지난번엔 정상적으로 종료되지 않았어요." + (" 멈춘 작업이 있어요." if un else ""))
        return (t + " " + " ".join(notes)).strip()

    def _startup_text(self) -> str:
        w = getattr(self.eve, "work", None)
        if w and self.level >= 1:
            from .work.briefing import briefing, morning_due
            if morning_due(self.eve, w):
                self.eve.memory.meta_set("briefing_day", time.strftime("%Y-%m-%d"))
                return briefing(self.eve, w, morning=True)
        b = self.eve.brain
        g = b.greeting()
        parts = [g]
        if self.level >= 2:
            s = self.eve.memory.recent("summary", 1)
            if s and time.time() - s[0]["created"] < 14 * 86400:
                parts.append("지난번엔 " + s[0]["text"].rstrip(".") + ".")
            due = self.eve.memory.reminders()
            if due:
                parts.append(f"예정된 알림이 {len(due)}개 있어요.")
        snap = self.eve.hub.snapshot()
        if self.eve.hub.source_kind == "sim":
            parts.append("지금은 시험 모드, 가상 데이터예요.")
        elif snap["vehicles"]:
            parts.append(f"기체 {len(snap['vehicles'])}대 수신 중입니다.")
        return " ".join(parts)

    # ---------- 주기 점검 (관제 루프에서 1초마다) ----------
    def tick(self, snap: dict, alerts: list, an: dict):
        now = time.time()
        busy, self.busy_reason = Awareness.busy(self.eve, alerts, an)
        if now - self._work_t > 15:              # 업무 쪽 점검은 15초마다 (가볍게)
            self._work_t = now
            try:
                self._work_tick(now, busy, an)
            except Exception as e:  # noqa: BLE001
                import logging
                logging.getLogger("eve.proactive").debug("업무 능동 점검 오류: %s", e)
        # v0.18 조건 알림('1번 배터리 30% 아래로 가면 알려 줘') — 안전과 관련될 수 있어 바빠도 말함(방해 금지 중엔 경고 수준만)
        try:
            for text in self.eve.brain.check_watches(snap):
                self.said_keys["watch"] = self.last_said = now
                self.eve.proactive_say(text, "caution")
        except Exception:  # noqa: BLE001
            pass
        # 리마인더 (low 이상, 시간 되면 — 사용자가 바쁘면 잠시 미룸)
        if self.level >= 1 and not busy:
            for r in self.eve.memory.due_reminders(now):
                self.said_keys["rem"] = self.last_said = now
                self.eve.proactive_say(f"{self.eve.brain.address()}, 말씀하신 알림이에요. {r['text']}.", "info")
        if self.level < 2:
            return
        b = self.eve.brain
        quiet = now - max(b.last_user_t, self.eve.started)
        # 놓친 경고: 경고가 45초 넘게 이어지는데 사용자가 그동안 말이 없었음
        for a in alerts:
            if a.level == "warning" and now - a.since > 45 and b.last_user_t < a.since:
                k = f"missed:{a.key}"
                if self._can(k, 2, 180):
                    self._say(k, f"{a.text}. 이 경고가 {int((now - a.since) // 60) or 1}분째 계속되고 있어요. 확인하셨나요?", "caution")
        # 배터리 예측
        for v in snap.get("vehicles", []):
            a = an["vehicles"].get(v["vid"], {})
            m = a.get("min_to_20")
            if v.get("armed") and m is not None and m < 3 and (v.get("battery_pct") or 100) > 20:
                k = f"pred:{v['vid']}"
                if self._can(k, 2, 600):
                    self._say(k, f"{v['name']} 배터리가 지금 추세면 {'1분 안에' if m < 1 else f'약 {round(m)}분 뒤'} 20%에 닿아요. 복귀 시점을 미리 정해 두시죠.", "caution")
        flying = an.get("flying", 0) > 0
        # 변화 알림 (안전 관련 추세) — 대화 중이면 미룸
        if flying and not busy:
            for v in snap.get("vehicles", []):
                a = an["vehicles"].get(v["vid"], {})
                if a.get("wind_trend", 0) >= 2.5 and self._can(f"wind:{v['vid']}", 2, 600):
                    self._say(f"wind:{v['vid']}", f"{v['name']} 주변 바람이 5분 전보다 {a['wind_trend']:.1f}m/s 세졌어요. "
                                                  "추정값이지만 고도나 복귀 경로를 한 번 보시죠.", "caution")
                elif a.get("link_trend", 0) <= -15 and self._can(f"link:{v['vid']}", 2, 600):
                    self._say(f"link:{v['vid']}", f"{v['name']} 통신 품질이 몇 분 사이 {abs(a['link_trend']):.0f}%p 떨어졌어요. "
                                                  "거리나 안테나 방향을 확인해 보세요.", "caution")
        # 비행 후 기억 제안
        if self.flight_was and not flying and not busy and self._can("postflight", 2, 300):
            self.said_keys["postflight"] = self.last_said = now
            summary = self.eve.flight_summary_text()
            if summary:
                def yes(s=summary):
                    self.eve.memory.add("flight", s, 0.6, "eve")
                    return "비행 기록으로 기억해 뒀어요."
                self.eve.brain.ask_user("오늘 비행 결과를 기억해 둘까요?", yes)
                self.eve.proactive_say("비행이 끝났네요. 이번 비행 결과를 기억해 둘까요?", "info")
        if not (self.flight_was and not flying and busy):     # 비행 직후 바쁘면 제안을 잠시 미룸
            self.flight_was = flying
        # v0.14 사교 계층 (계획 후속·문제 재확인·가벼운 한마디) — 비행·경고·바쁨이 아닐 때만, 10초마다
        if not flying and not alerts and now - getattr(self, "_social_t", 0) > 10:
            self._social_t = now
            try:
                self._social(now, busy)
            except Exception as e:  # noqa: BLE001
                import logging
                logging.getLogger("eve.proactive").debug("사교 능동 점검 오류: %s", e)
        # 조용한 비행 중 상황 요약 (high)
        if self.level >= 3 and flying and quiet > 300 and not alerts and not busy:
            if self._can("quiet", 3, 300):
                self._say("quiet", "조용하니 짧게 보고드릴게요. " + self.eve.situation.summary(snap, alerts))


    # ---------- v0.14 사교 계층 ----------
    def _social(self, now: float, busy):
        b = self.eve.brain
        ini = getattr(b, "initiative", None)
        if ini is None:
            return
        ini.tick(now)
        since = now - (b.last_user_t or 0)
        if not (180 <= since <= 1800) or getattr(self.eve, "state", "") == "speaking" or self.dnd():
            return
        reason = (self.busy_reason or "바쁨") if busy else self.focus_reason()
        cands = []
        for p in b.plans.due_followups(now):
            cands.append(("plan_followup", f"plan:{p['id']}", p))
        for m in ini.open_issues(now):
            if not ini.was_said(f"issue:{m['id']}"):
                cands.append(("issue_recheck", f"issue:{m['id']}", m))
        # v0.16 기록에서 찾은 반복 업무 — 그 요일·시간 전에 한 번, 이미 알림이 있으면 말하지 않음
        try:
            today = time.localtime(now)
            rem = " ".join(r["text"] for r in b.memory.reminders() if time.localtime(r["due"]).tm_yday == today.tm_yday)
            for m in b.memory.recent("work", 50):
                k = str(m.get("key") or "")
                mt = re.match(r"pattern:(.+):(\d)$", k)
                hm = re.search(r"(\d{1,2})시 무렵 '(.+?)'", m["text"])
                if not mt or not hm or int(mt.group(2)) != today.tm_wday:
                    continue
                h, what = int(hm.group(1)), hm.group(2)
                if not (h - 3 <= today.tm_hour < h) or any(w in rem for w in what.split()[:2]):
                    continue
                key = f"pattern:{k}:{time.strftime('%Y%m%d', today)}"
                if not ini.was_said(key):
                    cands.append(("work_pattern", key, {"what": what, "hour": h}))
        except Exception:  # noqa: BLE001
            pass
        if self.level >= 3 and since >= 900:
            th = [t for t in b.threads.items if t.turns and t.kind not in ("joke", "nonsense", "tease", "retract")]
            if th and not ini.was_said(f"topic:{th[-1].tid}:{time.strftime('%Y%m%d')}"):
                cands.append(("topic", f"topic:{th[-1].tid}:{time.strftime('%Y%m%d')}", th[-1]))
        for kind, key, item in cands:
            ok, _why = ini.allowed(kind, now, reason or "")
            if not ok:
                continue
            ini.mark(kind, key, key, now)
            if kind == "plan_followup":
                b.plans.mark_asked(item, now)
                b._followup_asked = item
            self._social_say(kind, item)
            return

    def _social_say(self, kind: str, item):
        import asyncio
        b = self.eve.brain
        if kind == "work_pattern":
            what, h = item["what"], item["hour"]
            text = f"오늘이 {'월화수목금토일'[time.localtime().tm_wday]}요일이라서요. 보통 {h}시 무렵 '{what}' 하셨는데, 알림 맞춰 둘까요?"

            def yes(what=what, h=h):
                t = time.localtime()
                due = time.mktime((t.tm_year, t.tm_mon, t.tm_mday, h, 0, 0, 0, 0, -1))
                res = b.perms.request("reminder.create", {"text": what, "due": due}, f"리마인더: {what}",
                                      lambda: b.memory.add_reminder(due, what) and "ok")
                return f"{h}시에 '{what}' 알려 드릴게요." if res["status"] == "done" else b._perm_msg(res)
            b.ask_user(text, yes, lambda: "알겠어요, 이번엔 넘어갈게요.", ttl=600)
            self._emit_social(text)
            return
        if kind == "plan_followup":
            d = time.localtime(item["due"])
            basis = f"사용자가 전에 '{item['what']}'라고 했고 예정일({d.tm_mon}/{d.tm_mday})이 지났는데 결과를 아직 못 들었다. 어떻게 됐는지 가볍게 묻기."
            plain = f"{d.tm_mon}/{d.tm_mday} {item.get('gist') or item['what'][:40]}, 어떻게 됐어요?"
        elif kind == "issue_recheck":
            txt = re.sub(r"^\[[^\]]+\]\s*", "", item["text"])
            txt = re.sub(r"\s*→ 이브:.*$", "", re.sub(r"^사용자:\s*", "", txt))[:60]
            basis = f"하루 이상 전에 사용자가 말한 기술 문제: '{txt}'. 해결됐는지 한 번 확인하기."
            plain = f"전에 말씀하신 '{txt[:40]}' 건, 해결됐어요?"
        else:
            u, e = item.best_turn()
            basis = f"오늘 앞서 나눈 이야기: 사용자 '{u[:60]}' / 이브 '{e[:60]}'. 한가해 보이니 그 이야기를 이어 가볍게 한마디(업무 지시·새 사실 없이)."
            plain = ""
        if self.eve.settings.get("persona") and getattr(b, "llm_ok", False):
            async def go():
                text = await b.compose_initiative(basis)
                text = text or plain
                if text:
                    self._emit_social(text)
            asyncio.ensure_future(go())
        elif plain:
            self._emit_social(plain)

    def _emit_social(self, text: str):
        b = self.eve.brain
        self.last_said = time.time()
        b.short.append({"role": "assistant", "content": text})      # 사용자의 다음 말이 이 물음에 대한 답으로 이어지게
        self.eve.proactive_say(text, "info")

    # ---------- v0.8 업무 능동 지원 ----------
    def _work_tick(self, now: float, busy: bool, an: dict):
        w = getattr(self.eve, "work", None)
        if not w or self.level < 1 or busy:
            return
        focus = self.focus_reason()
        if focus:
            self.busy_reason = f"회의·발표 중 ({focus})"
            return
        if an.get("flying", 0) > 0:          # 비행 중에는 업무 이야기를 꺼내지 않음
            return
        sc = self.scope
        b = self.eve.brain
        from .work.briefing import briefing, morning_due
        from .work.todo import due_text
        # 출근 브리핑: EVE 를 밤새 켜 둔 경우 — 오늘 첫 대화 직후 (대화가 끝나고 20초 뒤)
        if sc.get("briefing", True) and morning_due(self.eve, w) and b.last_user_t > now - 300 and now - b.last_user_t > 20:
            self.eve.memory.meta_set("briefing_day", time.strftime("%Y-%m-%d"))
            self._say("brief", briefing(self.eve, w, morning=True))
            return
        if now - self.last_said < MIN_GAP.get(self.level, 45):
            return
        # 할 일 마감
        if sc.get("todo", True):
            for t in w.todos.list("open"):
                if not t["due"]:
                    continue
                left = t["due"] - now
                if 0 < left <= 30 * 60 and not t.get("followed"):
                    w.todos.update(t["id"], followed=now)
                    self._say(f"todo:{t['id']}", f"'{t['text']}' 마감이 {max(1, round(left / 60))}분 남았어요.", "info")
                    return
                if left < 0 and self._once(f"overdue:{t['id']}:{time.strftime('%Y%m%d')}", 86400) and self.level >= 2:
                    self._say(f"todo:{t['id']}", f"'{t['text']}'은(는) {due_text(t['due'])} 마감이었는데 아직 남아 있어요. "
                                                 "끝났으면 완료라고 말씀해 주세요.", "info")
                    return
        # PC 이상
        if sc.get("system", True) and self.level >= 1:
            for a in w.sys.anomalies():
                every = 86400 if a["key"].startswith("disk") else 1800
                if self._once(f"sys:{a['key']}", every):
                    self._say(f"sys:{a['key']}", a["text"] + ".", "caution" if a["level"] == "caution" else "info")
                    return
        # 놓친 일 (승인 대기 작업이 오래 남음 · 마감 있는 목표가 할 일 목록에 없음) — 하루 한 번
        if sc.get("todo", True) and now - b.last_user_t > 30:
            miss = b.cog.goals.missed(w)
            if miss and self._once(f"miss:{miss[:40]}:{time.strftime('%Y%m%d')}", 86400):
                self._say("miss", miss, "info")
                return
        # 패턴 기반 제안
        if sc.get("suggest", True) and self.level >= 2 and now - b.last_user_t > 60:
            self._suggest(now, w)

    def _suggest(self, now: float, w):
        hour = dt.datetime.now().hour
        today = time.strftime("%Y-%m-%d")
        # 0) 업무 끝날 무렵(설정 시각 이후) 오늘 정리 제안 — 오늘 대화·작업이 있었고 아직 정리 안 했을 때, 하루 한 번
        end_h = int(self.scope.get("wrapup_hour", 18))
        if hour >= end_h and self.eve.memory.meta_get("wrapup_day") != today and self.eve.brain.last_user_t > now - 3600 \
                and self._once(f"sg:wrapup:{today}", 86400):
            def yes_w():
                from .work.briefing import wrapup
                return wrapup(self.eve, w)
            self.eve.brain.ask_user("오늘 정리할까요?", yes_w)
            self._say("sg:wrapup", "오늘 한 일하고 남은 일, 정리해 드릴까요?")
            return
        # 1) 업무일지를 쓰던 시간대 (지난 기록 2일 이상)
        logs = [j for j in w.store.jobs.values() if j.status == "done" and any(
            s.tool == "draft.write" and s.args.get("kind") == "업무일지" for s in j.steps)]
        days = {time.strftime("%Y-%m-%d", time.localtime(j.created)) for j in logs}
        if len(days - {today}) >= 2 and today not in days:
            hours = sorted(dt.datetime.fromtimestamp(j.created).hour for j in logs)
            if hour == hours[len(hours) // 2] and self._once(f"sg:worklog:{today}", 86400):
                def yes():
                    self._work_later("업무일지 작성해줘")
                    return "업무일지 초안을 만들게요."
                self.eve.brain.ask_user("업무일지 쓸까요?", yes)
                self._say("sg:worklog", "이 시간쯤 업무일지를 쓰셨죠. 오늘 것도 초안 만들어 둘까요?")
                return
        # 2) 다운로드 폴더에 파일이 많이 쌓임 (일주일에 한 번)
        dl = w.files.resolve_folder("다운로드")
        if dl:
            try:
                n = sum(1 for p in Path(dl).iterdir() if p.is_file())
            except OSError:
                n = 0
            if n >= 40 and self._once("sg:downloads", 7 * 86400):
                def yes2():
                    self._work_later("다운로드 폴더 정리해줘")
                    return "정리 계획부터 보여 드릴게요."
                self.eve.brain.ask_user("다운로드 폴더 정리할까요?", yes2)
                self._say("sg:downloads", f"다운로드 폴더에 파일이 {n}개 쌓였어요. 종류별로 정리해 드릴까요? 계획을 먼저 보여 드릴게요.")

    def _work_later(self, text: str):
        import asyncio

        async def go():
            await asyncio.sleep(2.5)            # 방금 한 대답을 먼저 끝까지 말하게
            msg = await self.eve.work.handle(text)
            if msg:
                self.eve.proactive_say(msg)
        asyncio.ensure_future(go())
