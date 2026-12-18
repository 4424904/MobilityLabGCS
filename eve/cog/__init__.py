"""EVE 통합 인지 구조 (Cognitive Architecture, v0.9).

한 번의 대화 턴은 다음 순서로 흐릅니다 (Brain.ask 가 이 순서대로 호출 — 형식적인 모듈이 아니라 실제 실행 경로):

  1. 인식      perceive   말하다 고친 말·짧은 말 해석(context), 말의 종류·분위기(mind.mood), 비행 상황
  2. 의도·학습  signals    정정·가르침·반복 감지(reflect), 목표 인식(goals), 관계 관찰(relation)
  3. 상태 갱신  appraise   감정 상태 평가(affect) — 상황·사용자 반응·이전 경험을 종합, 관성·감쇠 적용
  4. 판단      think      사용자 주장 검토·이전 판단 재검토·더 나은 방법·선택지 비교(reason)
  5. 기억 회상  recall     관련 기억(장기·경험·프로젝트·자기·절차) + 배운 점(lessons)
  6. 응답 계획  memo       자기 상태·인격 상태·검토 결과·배운 점·목표를 짧은 '상황 메모'로 → AI 또는 규칙 대화
  7. 권한·안전  (기존)     guard·권한 관리자·작업 승인 — 인지 계층은 실행 권한을 갖지 않음
  8. 결과 확인  verify     동조 방지(검토와 반대되는 '맞아요' 정정), 판단 기록(self model)
  9. 경험 갱신  update     중요한 순간만 경험 기억으로, 엔진 교체 기록, 대화 맥락 갱신

AI 모델과 인격은 분리되어 있습니다: 정체성·성격·기억·감정·관계·배운 점은 모두 이 계층과 memory.db 에 있고,
AI 모델(내장·외부)은 매 턴 같은 자기 모델과 상황 메모를 받아 '말'만 만듭니다. 모델을 바꿔도 같은 이브입니다.
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass, field

from .affect import Affect
from .context import DialogueState
from .goals import Goals
from .reason import Stance, post_check, think
from .reflect import Reflection
from .relation import Relation
from .selfmodel import SelfModel

DECISION = re.compile(r"(하기로|결정|확정|정했|정하자|그렇게\s*하자|진행하자|채택)")
EVENT = re.compile(r"(다녀왔|끝났|마쳤|합격|통과|발표했|제출했|계약|출장\s*(가|간다|갔)|입사|이사|승진)")


@dataclass
class Turn:
    raw: str
    q: str
    note: str = ""
    situation: str = "idle"
    read: object = None
    stance: Stance | None = None
    signals: dict = field(default_factory=dict)
    obs: dict = field(default_factory=dict)
    lessons: list = field(default_factory=list)
    extra_mem: list = field(default_factory=list)
    goal_saved: str = ""
    t: float = field(default_factory=time.time)


class Cognition:
    def __init__(self, eve, brain):
        self.eve, self.brain = eve, brain
        m = eve.memory
        self.affect = Affect(m)
        self.self = SelfModel(m, eve.settings)
        self.relation = Relation(m, brain.adapter)
        self.reflect = Reflection(m)
        self.goals = Goals(m, self.reflect)
        self.ctx = DialogueState()
        self.turn: Turn | None = None
        self.trace: list[dict] = []
        self._rel_block = ("", 0.0)
        self.prev = {"q": "", "a": "", "t": 0.0}

    # ================= 1~6 =================
    def begin(self, raw: str, snap: dict, read, situation: str, active: list) -> Turn:
        q, note = self.ctx.resolve(raw)
        t = Turn(raw=raw, q=q, note=note, situation=situation, read=read)
        # 2. 학습 신호
        sig = self.reflect.on_user_turn(q, self.prev["q"], self.prev["a"], self.prev["t"], self.prev.get("ai", True))
        t.signals = sig
        t.goal_saved = self.goals.observe(q) or ""
        t.obs = self.relation.observe(q, read)
        # 3. 감정 상태
        self.affect.appraise_turn(read, situation, len(active), sig["corrected"],
                                  getattr(read, "act", "") in ("thanks", "praise"), sig["repeat"])
        if t.obs.get("new_day"):
            self.affect.bump_warmth(0.02)
        # 4. 판단
        pick = self.brain._pick_vehicle(q, snap.get("vehicles", []))
        t.stance = think(q, snap, active, self.eve.memory, self.self, pick, context=f"{self.prev['q']} {self.prev['a']}")
        if sig["corrected"]:
            if t.stance.conflict:
                # 기록과 다른 정정 → 내 실수로 단정하지 않고 확인 대상으로 (배운 점도 '확인 필요'로 남김)
                self.reflect.add("correction", f"'{self.prev['q'][:40]}'에 대한 사용자 정정이 기록과 다름 — 기록: {t.stance.conflict[:60]} / "
                                 f"사용자: {q[:60]}. 확인 전에는 단정하지 말 것", trigger=self.prev["q"], source="eve")
            else:
                j = self.self.last_judgment(600)
                if j and j["status"] == "open" and j["q"] == self.prev["q"][:120]:      # 바로 앞 답에 대한 정정일 때만
                    self.self.mark_wrong(j, q)
        # 5. 배운 점
        t.lessons = self.reflect.relevant(q, 2, min_score=0.3 if self.brain._compact_for_local() else 0.18)
        self.turn = t
        return t

    def recall(self, q: str, base: list) -> list:
        """기억 종류별 회상: 기본 검색 + (업무면) 목표·업무·문서·절차, (이브 자신에 대한 말이면) 자기 기억"""
        mem = self.eve.memory
        have = {m["id"] for m in base}
        extra = []
        read = self.turn.read if self.turn else None
        if self.turn and self.turn.obs.get("work"):
            extra += mem.search(q, k=2, kinds=("goal", "task", "doc", "work", "procedure", "episode"))
        if read is not None and getattr(read, "act", "") == "about_eve" or re.search(r"(너|네가|니가|이브).{0,8}(틀렸|실수|했던|판단|잘못)", q):
            extra += mem.search(q + " 실수 판단", k=2, kinds=("self",)) or mem.recent("self", 2)
        out = list(base)
        for m in extra:
            if m["id"] not in have:
                out.append(m)
                have.add(m["id"])
        return out[:8]

    def system_block(self) -> str:
        """시스템 프롬프트의 바뀌지 않는 부분 — 자기 모델·관계 (30분마다만 새로 계산 → 내장 AI 계산 재사용)"""
        blk, t = self._rel_block
        if not blk or time.time() - t > 1800:
            blk = self.self.prompt_block() + "\n" + self.relation.prompt_block()
            self._rel_block = (blk, time.time())
        return blk

    @staticmethod
    def _casual(q: str, act: str) -> bool:
        """v0.12 일상·잡담인지 — 비행 중이어도 이런 말에는 관제 말투·기체 정보를 끼워 넣지 않음"""
        return act in ("backchannel", "greeting", "thanks", "praise", "joke", "feeling_share", "smalltalk") or \
            bool(re.search(r"(먹|점심|저녁|커피|날씨|주말|피곤|졸려|ㅋㅋ|ㅎㅎ|농담|영화|음악|운동|퇴근|회식)", q or "")) and \
            not re.search(r"(기체|배터리|비행|경고|gps|통신)", q or "", re.I)

    def memo_lines(self) -> list[str]:
        """이번 턴 '상황 메모'에 들어가는 인지 결과 (짧게)"""
        t = self.turn
        if not t:
            return []
        out = []
        if t.note:
            out.append(f"[해석] {t.note}")
        if t.stance:
            s = t.stance.memo()
            if s:
                out.append(s)
        if t.signals.get("corrected") and not (t.stance and t.stance.conflict):
            out.append("[정정받음] 사용자가 내 직전 답을 바로잡았다. 무엇이 틀렸는지 한 문장으로 인정하고, 맞는 내용으로 다시 답하라. 변명·과한 사과 금지")
        if t.signals.get("taught"):
            out.append("[배움] 사용자가 앞으로의 업무 방식을 알려 줬다. 알겠다고 짧게 확인하라")
        if t.signals.get("refused"):
            out.append(f"[거절] {t.signals['refused']} — 이렇게 짧게 말하라")
        if t.lessons:
            out.append("[지난 경험에서 배운 점 — 이번 답에 반영]\n" + "\n".join(f"- {x['text']}" for x in t.lessons))
        if t.goal_saved:
            out.append(f"[목표 기억함] {t.goal_saved} — 기억해 두겠다고 짧게")
        if t.obs.get("work"):
            gl = self.goals.lines(getattr(self.eve, "work", None))
            if gl:
                out.append(gl + " (관련 있을 때만 언급)")
        ex = self.affect.expression(t.situation)
        tone = "; ".join(ex["tone"])
        act = getattr(t.read, "act", "")
        if t.situation == "emergency":
            mode = "긴급 — 냉정하고 단호하게, 위험과 권고만"
        elif t.situation == "flight" and not self._casual(t.q, act):
            mode = "비행 중 관제 — 간결한 보고 말투"
        elif t.stance and (t.stance.options or t.stance.disagree) or getattr(t.read, "asks_opinion", False):
            mode = "기술 검토 — 근거·조건·추천을 분명히, 필요하면 단호하게 반대"
        elif act == "joke":
            mode = "농담 — 재치 있게 받아치되 짧게"
        elif t.obs.get("work"):
            mode = "업무 — 정확하고 효율적으로"
        else:
            mode = "일상 — 편하고 자연스럽게, 짧게"
        if t.situation == "flight" and self._casual(t.q, act):
            mode += " (기체는 비행 중이지만 이 대화와 무관 — 기체 이야기 꺼내지 말 것)"
        rel = self.relation.turn_note(t.obs)
        rel = "; ".join(x for x in rel.split("; ") if not x.startswith(("업무 대화다", "일상 대화다")))
        out.append(f"[이브 상태·대화 모드] {mode}. 상태 {ex['label']}" + (f" — {tone}" if tone else "")
                   + f". {'유머 가능' if ex['humor_ok'] else '유머 금지'}. (상태는 말투에만, 판단·수치에는 반영 금지)"
                   + (f" {rel}." if rel else ""))
        if getattr(t.read, "act", "") == "about_eve":
            st = self.self.state(self.eve)
            mk = self.self.recent_mistakes(2)
            out.append(f"[나의 현재 상태] 가동 {st['uptime_min']}분, 지금 엔진 {st['engine']}, 데이터 {st['data']}"
                       + (f", 진행 중 작업 '{st['job']['title']}'" if st["job"] else "")
                       + (f". 최근 내 실수: {'; '.join(mk)}" if mk else "")
                       + (f". {self.self.engine_history_text()}" if self.self.engine_history_text() else ""))
        return out

    def length_hint(self, q: str) -> str:
        """짧은 답/자세한 답 자동 구분"""
        if re.search(r"(왜|이유|원리|설명|자세히|비교|차이|방법|어떻게\s*하면|분석|검토)", q) and len(q) > 8:
            return "설명이 필요한 질문 — 핵심 먼저, 필요한 만큼(3~5문장)"
        if len(q) <= 8:
            return "짧은 말 — 1문장으로"
        return ""

    # ================= 8~9 =================
    def finish(self, reply, engine_label: str = "") -> None:
        t = self.turn
        if not t:
            return
        if t.stance and reply.engine != "guard":
            reply.text = post_check(reply.text, t.stance)          # 규칙 답(비행 가능 판단 등)에도 사용자 주장 정정을 붙임
        if t.stance and t.stance.conflict:
            # 기록과 다른 정정을 확인 없이 받아들였다고 말하지 않게
            sents = [x for x in re.split(r"(?<=[.!?])\s+", reply.text) if not re.search(r"(정정되|수정했|고쳤|정정했|맞습니다|맞아요)", x)]
            reply.text = " ".join(sents).strip()
            if "확인" not in reply.text:
                reply.text += " 어느 쪽이 맞는지 확인해 주시면 기록을 그에 맞게 고쳐 둘게요."
        for les in t.lessons:
            # 확인되지 않은 정정(기록과 사용자 말이 다름)이 걸린 주제면, 한쪽 값을 단정한 답에 '미확인'을 붙임
            m = re.search(r"기록: .*?에는 (\S+?)(?:으로|로) 되어 있어요.*?사용자: .*?(\d+(?:\.\d+)?\s*\S{0,2}?)(?:였|이었|예|이에|입니|$)", les["text"])
            if les["kind"] == "correction" and "기록과 다름" in les["text"] and m and "확인" not in reply.text:
                a, b = m.group(1), m.group(2).strip()
                if re.sub(r"\D", "", a) in reply.text or re.sub(r"\D", "", b) in reply.text:
                    reply.text += f" 다만 {a}와 {b} 중 어느 쪽이 맞는지는 아직 확인되지 않았어요."
                break
        if t.obs.get("dependency") and not re.search(r"(동료|주변|사람|가족|친구)", reply.text):
            # 정서적 의존을 키우지 않기: 작은 모델이 지침을 놓쳐도 한 문장은 반드시
            reply.text = reply.text.rstrip() + " 다만 저는 곁에 있는 동료분들을 대신할 수는 없어요. 힘든 일은 주변 분들과도 나눠 주세요."
        if reply.intent == "assess":
            v = "go" if ("괜찮아 보여요" in reply.text or "기준을 넘는 항목이 없어요" in reply.text) else "no" if ("권하지 않습니다" in reply.text or "권하지 않아요" in reply.text) else "caution"
            self.self.record_judgment(t.q, f"{v}: {reply.text[:160]}", kind="assess")
        elif getattr(t.read, "asks_opinion", False) and reply.engine.startswith("llm"):
            self.self.record_judgment(t.q, reply.text[:200], kind="opinion")
        elif t.stance and t.stance.disagree:
            self.self.record_judgment(t.q, reply.text[:200], basis="; ".join(c["data"] for c in t.stance.checks), kind="disagree")
        if engine_label and reply.engine.startswith("llm"):
            if self.self.note_engine(engine_label):
                self._rel_block = ("", 0.0)
                self.affect.push("AI 엔진 교체", curiosity=0.45)
        self._episode(t, reply)
        self.ctx.update(t.q, reply.intent)
        self.prev = {"q": t.q, "a": reply.text, "t": time.time(), "ai": reply.engine.startswith("llm")}
        self.trace.append({"t": time.time(), "raw": t.raw, "q": t.q, "note": t.note, "intent": reply.intent, "engine": reply.engine,
                           "affect": self.affect.label(), "stance": [c["verdict"] for c in (t.stance.checks if t.stance else [])],
                           "lessons": [x["id"] for x in t.lessons], "signals": {k: bool(v) for k, v in t.signals.items()}})
        self.trace = self.trace[-30:]

    def _episode(self, t: Turn, reply):
        """중요한 순간만 경험 기억으로 (결정·사건·정정·반대 의견)"""
        why = ""
        asking = bool(re.search(r"(\?|던가|었나|었지|였지|했나|했지|맞아|맞지|인가|일까)\s*[.!~]*$", t.q.strip()))
        reg = getattr(t, "reg", None)
        if reg is not None and not reg.literal:           # v0.13 농담·장난·반어·헛소리는 경험 기억(결정·사건)으로 남기지 않음
            return
        if DECISION.search(t.q) and not asking:
            why = "결정"
        elif EVENT.search(t.q):
            why = "사건"
        elif t.signals.get("corrected"):
            why = "정정 — 기록과 달라 미확인" if t.stance and t.stance.conflict else "정정"
        elif t.stance and t.stance.disagree:
            why = "반대 의견"
        if not why:
            return
        said = re.sub(r"\s+", " ", reply.text)[:110]
        text = f"[{why}] 사용자: {t.q[:90]} → 이브: {said}"
        try:
            row = self.eve.memory.add("episode", text, 0.6 if why in ("결정", "정정") else 0.45, "eve", evidence=t.q[:200])
            if row and row.get("id") and not row.get("merged") and hasattr(self.brain, "_turn_saved"):
                self.brain._turn_saved.append(row["id"])          # v0.13 "농담이야"면 되돌릴 수 있게
        except Exception:  # noqa: BLE001
            pass

    # ================= 작업·경고 이벤트 =================
    def on_job(self, job) -> tuple[str, str] | None:
        if job.status not in ("done", "failed", "cancelled"):
            return None
        self.affect.appraise_job(job.status)
        self.self.note_job(job.status, job.title, job.result)
        self.reflect.on_job(job)
        if job.status in ("done", "failed"):
            try:
                self.eve.memory.add("episode", f"[작업 {'완료' if job.status == 'done' else '실패'}] {job.request[:80]} → {job.result[:100]}",
                                    0.5, "eve", evidence=job.request[:200])
            except Exception:  # noqa: BLE001
                pass
        return self.goals.followup(job)

    def on_alert(self, level: str):
        self.affect.appraise_alert(level)

    def snapshot(self) -> dict:
        return {"affect": self.affect.snapshot(), "self": self.self.describe(self.eve), "relation": self.relation.snapshot(),
                "lessons": self.reflect.summary(), "goals": [g["text"] for g in self.goals.current(5)],
                "trace": self.trace[-10:]}
