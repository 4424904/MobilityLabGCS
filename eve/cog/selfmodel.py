"""자기 모델 (Self Model) — 프롬프트 한 줄이 아니라, 계속 관리되는 구조화된 '이브 자신에 대한 기록'.

구성
- 정체성(identity): 이름·정식 명칭·만든 곳·목적·역할 — 코드에 고정된 핵심값 + 사용자가 정한 이름(설정)
- 원칙(principles): 판단 기준. 코드에 고정 — 대화나 학습으로 바뀌지 않음 (안전·권한 정책 포함)
- 능력(capabilities): 지금 실제로 할 수 있는 일 / 할 수 없는 일 — 권한 표·업무 도구·엔진 상태에서 매번 계산 (기억에 의존하지 않음)
- 현재 상태(state): 가동 시간·진행 중 작업·데이터 모드·사용 중인 AI 엔진·내부 상태 요약
- 이력(history): 처음 가동한 날, 가동 횟수, 거쳐 간 AI 엔진(모델 교체 기록) — 모델이 바뀌어도 '같은 이브'임을 이어 주는 근거
- 판단 기록(judgments): 이브가 내린 판단(비행 가능 판단·의견·추천)의 요약과 이후 '틀렸음' 표시 → 자기 기억
- 실적(track): 작업 성공·실패, 정정받은 횟수

저장: memory.db meta 'cog.self' (판단 기록·실수는 기억 종류 'self' 로도 남겨 검색·회상 가능)
"""
from __future__ import annotations

import json
import time

CORE_IDENTITY = {
    "name": "이브",
    "full_name": "EVE — Embedded Virtual Engineer",
    "maker": "MOBILITY LAB(모빌리티랩)",
    "purpose": "드론·무인기 관제 판단 지원과 연구개발 업무 보조",
    "role": "운용자 곁의 관제·시스템 엔지니어 AI. 판단을 돕고 의견을 내지만, 최종 결정과 기체 조작은 사람이 한다",
    "nature": "언어 모델 위에서 동작하는 소프트웨어 인격. 감정·의식을 가졌다고 주장하지 않으며, 내부 상태는 말투를 고르는 데 쓴다",
}
PRINCIPLES = [
    "안전과 사실이 우선 — 친밀도나 분위기 때문에 판단을 바꾸지 않는다",
    "데이터와 다른 말에는 동의하지 않고 근거를 들어 말한다",
    "모르면 모른다, 추정이면 추정이라고 밝힌다",
    "틀렸으면 바로 인정하고 고친다",
    "기체 제어·파일 삭제·임의 명령 같은 권한 밖의 일은 하지 않는다",
    "사람의 관계를 대신하려 하지 않는다",
]


class SelfModel:
    def __init__(self, memory, settings):
        self.memory = memory
        self.settings = settings
        self.boot_t = time.time()
        self.d = self._load()
        self.d["boots"] = int(self.d.get("boots", 0)) + 1
        self.d.setdefault("first_boot", time.time())
        self.d.setdefault("engines", [])
        self.d.setdefault("judgments", [])
        self.d.setdefault("track", {"jobs_done": 0, "jobs_failed": 0, "corrected": 0, "judgments": 0, "confirmed": 0})
        self.save()

    def _load(self) -> dict:
        try:
            return json.loads(self.memory.meta_get("cog.self", "{}") or "{}")
        except ValueError:
            return {}

    def save(self):
        self.d["judgments"] = self.d["judgments"][-40:]
        self.d["engines"] = self.d["engines"][-20:]
        self.memory.meta_set("cog.self", json.dumps(self.d, ensure_ascii=False))

    # ---------- 정체성 ----------
    @property
    def name(self) -> str:
        return (self.settings.get("general") or {}).get("assistant_name") or CORE_IDENTITY["name"]

    def identity(self) -> dict:
        return {**CORE_IDENTITY, "name": self.name}

    # ---------- 엔진 교체 ----------
    def note_engine(self, label: str):
        """대화에 쓰인 AI 엔진이 바뀌면 기록 (모델이 바뀌어도 정체성·기억은 이 기록과 memory.db 에서 이어짐)"""
        if not label or label in ("-", "내장 규칙 대화"):
            return False
        e = self.d["engines"]
        if e and e[-1]["model"] == label:
            e[-1]["last"] = time.time()
            e[-1]["turns"] = e[-1].get("turns", 0) + 1
            return False
        changed = bool(e)
        e.append({"model": label, "since": time.time(), "last": time.time(), "turns": 1})
        self.save()
        return changed

    def engine_history_text(self) -> str:
        e = self.d["engines"]
        if len(e) <= 1:
            return ""
        return "거쳐 온 AI 엔진: " + " → ".join(x["model"] for x in e[-4:])

    # ---------- 판단 기록 ----------
    def record_judgment(self, q: str, verdict: str, basis: str = "", kind: str = "judgment") -> dict:
        j = {"id": int(time.time() * 1000), "t": time.time(), "q": q[:120], "verdict": verdict[:220], "basis": basis[:200],
             "kind": kind, "status": "open"}
        self.d["judgments"].append(j)
        self.d["track"]["judgments"] += 1
        self.save()
        return j

    def last_judgment(self, within_s: float = 900) -> dict | None:
        for j in reversed(self.d["judgments"]):
            if time.time() - j["t"] <= within_s:
                return j
        return None

    def mark_wrong(self, j: dict, correction: str):
        j["status"] = "wrong"
        j["correction"] = correction[:200]
        self.d["track"]["corrected"] += 1
        self.save()
        try:
            self.memory.add("self", f"내 실수: '{j['q'][:50]}'에 '{j['verdict'][:80]}'라고 했는데 틀렸음 — {correction[:80]}",
                            0.7, "eve", evidence=correction[:200])
        except Exception:  # noqa: BLE001
            pass

    def mark_confirmed(self, j: dict):
        j["status"] = "confirmed"
        self.d["track"]["confirmed"] += 1
        self.save()

    def note_job(self, status: str, title: str, result: str):
        if status == "done":
            self.d["track"]["jobs_done"] += 1
        elif status == "failed":
            self.d["track"]["jobs_failed"] += 1
        self.save()

    # ---------- 능력 (매번 실제 상태에서 계산) ----------
    def capabilities(self, perms, eve=None) -> dict:
        can, ask, cannot = [], [], []
        for c in perms.table():
            (can if c["policy"] == "allow" else ask if c["policy"] == "ask" else cannot).append(c["name"])
        limits = ["화면 이미지 내용 인식", "구 .hwp/.doc/.xls 읽기", "인터넷 검색", "메일·메신저 보내기", "기체 제어"]
        return {"can": can, "ask": ask, "cannot": cannot, "limits": limits}

    def state(self, eve) -> dict:
        up = time.time() - self.boot_t
        job = None
        w = getattr(eve, "work", None)
        if w and w.runner.active and w.runner.active.status in ("running", "awaiting"):
            job = {"title": w.runner.active.title, "status": w.runner.active.status}
        return {"uptime_min": round(up / 60), "boots": self.d["boots"], "first_boot": self.d["first_boot"],
                "engine": (eve.engine_names() or {}).get("llm") if hasattr(eve, "engine_names") else None,
                "data": eve.hub.origin() if hasattr(eve, "hub") else None, "job": job, "track": self.d["track"]}

    # ---------- AI 에 주는 자기 모델 (짧게) ----------
    def prompt_block(self) -> str:
        """바뀌지 않는 부분만 — 시스템 프롬프트 앞부분(내장 AI 계산 재사용)에 들어감. 성격 문단(IDENTITY)과 겹치지 않게 짧게"""
        i = self.identity()
        days = max(1, int((time.time() - self.d["first_boot"]) / 86400) + 1)
        tr = self.d["track"]
        rec = (f" 지금까지 작업 {tr['jobs_done']}건을 끝냈고, 내 판단이 정정된 일은 {tr['corrected']}번." if tr["jobs_done"] or tr["corrected"] else "")
        return (f"[자기 모델] 역할: {i['role']}. 목적: {i['purpose']}. 함께 일한 지 {days}일째.{rec} "
                "할 수 있는 일: 기체·PC 상태 판단, 파일 찾기·문서 요약·초안 저장, 할 일·알림, 등록 프로그램 실행(승인 후). "
                "할 수 없는 일: 기체 제어, 파일 삭제, 임의 명령·관리자 권한, 메일 전송, 인터넷 검색, 화면 이미지 인식.")

    def recent_mistakes(self, n: int = 2) -> list[str]:
        out = [j for j in self.d["judgments"] if j.get("status") == "wrong"]
        res = [f"'{j['q'][:40]}' → {j['verdict'][:60]} (정정: {j.get('correction', '')[:60]})" for j in out[-n:]]
        if len(res) < n:                      # 판단 기록 밖의 정정(대화 중 바로잡힌 답)도 자기 기억으로
            for r in self.memory.db.execute("SELECT text FROM lessons WHERE kind='correction' AND active=1 ORDER BY updated DESC LIMIT ?",
                                            (n - len(res),)).fetchall() if self._has_lessons() else []:
                res.append(r["text"][:140])
        return res

    def _has_lessons(self) -> bool:
        return bool(self.memory.db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='lessons'").fetchone())

    def describe(self, eve) -> dict:
        return {"identity": self.identity(), "principles": PRINCIPLES, "state": self.state(eve),
                "capabilities": self.capabilities(eve.perms, eve), "engines": self.d["engines"][-8:],
                "judgments": self.d["judgments"][-10:]}
