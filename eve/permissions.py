"""기능별 권한 관리 — 조회 권한과 제어 권한 분리, 사용자 승인 기반 실행, 사용 기록.

정책: allow(바로 실행) | ask(사용자 승인 후 실행) | deny(실행 안 함)
- 조회(read): 텔레메트리·시스템 상태·기억 조회
- 관리(manage): 기억 저장/삭제, 리마인더, 대화 설정, 기록 내보내기, 시험 시나리오
- 제어(control): 기체·GCS 명령 — v0.3 에서는 '잠김(deny 고정)'. 인터페이스만 있고 실행 코드는 없습니다.
모든 요청·승인·거부·실행 결과는 사용자 폴더 audit.jsonl 에 기록됩니다.
"""
from __future__ import annotations

import itertools
import json
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Callable


@dataclass
class Capability:
    id: str
    name: str
    category: str      # read | manage | control
    risk: str          # low | medium | high
    default: str       # allow | ask | deny
    locked: bool = False
    note: str = ""


CAPABILITIES = [
    Capability("telemetry.read", "기체 텔레메트리 조회", "read", "low", "allow"),
    Capability("system.read", "시스템·장치 상태 조회", "read", "low", "allow"),
    Capability("memory.read", "기억 조회·대화에 활용", "read", "low", "allow"),
    Capability("memory.write", "새 기억 저장", "manage", "low", "allow"),
    Capability("memory.delete", "기억 삭제", "manage", "medium", "ask"),
    Capability("reminder.create", "리마인더 등록", "manage", "low", "allow"),
    Capability("persona.adjust", "말투·길이 조정 (대화로 요청 시)", "manage", "low", "allow"),
    Capability("settings.change", "프로그램 설정 변경 (대화로 요청 시)", "manage", "medium", "ask"),
    Capability("history.export", "대화·관제 기록 파일로 내보내기", "manage", "medium", "ask"),
    Capability("sim.scenario", "시험 모드 가상 시나리오 변경", "manage", "low", "allow"),
    Capability("cloud.send", "외부 AI 로 대화 보내기 (설정 > 개인정보의 동의·범위 따름)", "manage", "medium", "allow",
               note="동의가 꺼져 있으면 보내지 않음. 보낼 때마다 기록"),
    Capability("gcs.mission.upload", "GCS 미션 업로드", "control", "high", "deny", True, "v0.3 미구현 — GCS 연동 후 검토"),
    Capability("gcs.mode.change", "비행 모드 변경 요청", "control", "high", "deny", True, "v0.3 미구현"),
    Capability("vehicle.command", "기체 제어 명령 (이륙·착륙·복귀 등)", "control", "high", "deny", True,
               "EVE 는 기체 제어 권한이 없습니다 (잠김)"),
]
CAP = {c.id: c for c in CAPABILITIES}


class PermissionManager:
    def __init__(self, settings, audit_path: Path):
        self.settings = settings
        self.audit_path = Path(audit_path)
        self.pending: dict[int, dict] = {}
        self._ids = itertools.count(1)
        self.listeners: list[Callable] = []

    def policy(self, cap_id: str) -> str:
        c = CAP.get(cap_id)
        if c is None:
            return "deny"
        if c.locked:
            return "deny"
        return (self.settings.get("permissions") or {}).get(cap_id, c.default)

    def set_policy(self, cap_id: str, pol: str):
        c = CAP[cap_id]
        if c.locked:
            raise PermissionError(f"{c.name}: 잠긴 권한은 바꿀 수 없습니다")
        if pol not in ("allow", "ask", "deny"):
            raise ValueError(pol)
        perms = dict(self.settings.get("permissions") or {})
        perms[cap_id] = pol
        self.settings.update({"permissions": perms})
        self.log("policy", cap_id, {"policy": pol}, "설정 변경", "user")

    def log(self, event: str, cap_id: str, params: dict, result: str, actor: str = "eve"):
        rec = {"t": time.time(), "event": event, "capability": cap_id, "params": params, "result": result, "actor": actor}
        try:
            with open(self.audit_path, "a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        except OSError:
            pass

    def audit(self, limit: int = 200) -> list[dict]:
        if not self.audit_path.exists():
            return []
        out = []
        for line in self.audit_path.read_text(encoding="utf-8").splitlines()[-limit:]:
            try:
                out.append(json.loads(line))
            except ValueError:
                pass
        return out[::-1]

    def request(self, cap_id: str, params: dict, summary: str, run: Callable[[], str]) -> dict:
        """작업 요청 → {'status': 'done'|'pending'|'denied', 'result'|'id'|'reason'}"""
        pol = self.policy(cap_id)
        c = CAP.get(cap_id)
        if pol == "deny":
            reason = c.note if c and c.note else "권한 정책에서 막혀 있습니다"
            self.log("denied", cap_id, params, reason)
            return {"status": "denied", "reason": reason}
        if pol == "ask":
            pid = next(self._ids)
            self.pending[pid] = {"id": pid, "capability": cap_id, "name": c.name, "params": params, "summary": summary,
                                 "run": run, "t": time.time()}
            self.log("requested", cap_id, params, summary)
            for fn in self.listeners:
                fn("pending", self.pending_list())
            return {"status": "pending", "id": pid}
        return self._exec(cap_id, params, run, "자동 허용")

    def _exec(self, cap_id, params, run, how):
        try:
            res = run()
            self.log("executed", cap_id, params, f"{how}: {res}")
            return {"status": "done", "result": res}
        except Exception as e:  # noqa: BLE001
            self.log("failed", cap_id, params, str(e))
            return {"status": "failed", "reason": str(e)}

    def decide(self, pid: int, approve: bool) -> dict:
        p = self.pending.pop(pid, None)
        if not p:
            return {"status": "missing"}
        for fn in self.listeners:
            fn("pending", self.pending_list())
        if not approve:
            self.log("rejected", p["capability"], p["params"], "사용자 거부", "user")
            return {"status": "rejected", "summary": p["summary"]}
        r = self._exec(p["capability"], p["params"], p["run"], "사용자 승인")
        return {**r, "summary": p["summary"]}

    def latest_pending(self) -> dict | None:
        return self.pending[max(self.pending)] if self.pending else None

    def pending_list(self) -> list[dict]:
        return [{k: v for k, v in p.items() if k != "run"} for p in self.pending.values()]

    def table(self) -> list[dict]:
        return [{**asdict(c), "policy": self.policy(c.id)} for c in CAPABILITIES]
