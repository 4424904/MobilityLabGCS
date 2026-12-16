"""기능별 권한 관리 — 조회 권한과 제어 권한 분리, 사용자 승인 기반 실행, 사용 기록.

정책: allow(바로 실행) | ask(사용자 승인 후 실행) | deny(실행 안 함)
v0.8: 권한을 행위 기준 5단계로 나눔 — 조회 · 실행 · 수정 · 삭제 · 외부 전송
- always_ask: 되돌리기 어렵거나 위험한 작업은 '항상 묻기'보다 느슨하게 바꿀 수 없음 (파일 정리·기억 복원·문서 외부 전송 등)
- locked: 관리자 권한 상승, 임의 명령 실행, 파일 삭제, OS 설정 변경, 메일·업로드 등 외부 전송, 기체 제어 → 항상 거부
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
    action: str = ""       # 조회 | 실행 | 수정 | 삭제 | 외부 전송 (v0.8)
    always_ask: bool = False


ACTIONS = ["조회", "실행", "수정", "삭제", "외부 전송"]


CAPABILITIES = [
    # ── 조회
    Capability("telemetry.read", "기체 텔레메트리 조회", "read", "low", "allow", action="조회"),
    Capability("system.read", "PC·장치 상태 조회 (CPU·메모리·저장공간·네트워크·실행 중인 프로그램)", "read", "low", "allow", action="조회"),
    Capability("screen.read", "현재 활성 창 제목 읽기 (업무 맥락 파악)", "read", "medium", "ask", action="조회",
               note="창 제목만 읽습니다. 화면 이미지 내용 인식은 이번 버전에서 지원하지 않음"),
    Capability("memory.read", "기억 조회·대화에 활용", "read", "low", "allow", action="조회"),
    Capability("file.search", "허용 폴더 안에서 파일 찾기", "read", "low", "allow", action="조회"),
    Capability("file.read", "허용 폴더 안의 문서 읽기·요약 (Word·Excel·PDF·hwpx·텍스트)", "read", "low", "allow", action="조회"),
    # ── 실행
    Capability("app.launch", "등록된 프로그램 실행", "manage", "medium", "ask", action="실행",
               note="정해진 목록의 프로그램만. 명령 문자열·관리자 권한 실행 없음"),
    Capability("file.open", "허용 폴더 안의 파일·폴더를 기본 프로그램으로 열기", "manage", "low", "allow", action="실행"),
    Capability("sim.scenario", "시험 모드 가상 시나리오 변경", "manage", "low", "allow", action="실행"),
    Capability("memory.backup", "기억 백업 파일 만들기", "manage", "low", "allow", action="실행"),
    # ── 수정
    Capability("memory.write", "새 기억 저장", "manage", "low", "allow", action="수정"),
    Capability("reminder.create", "리마인더 등록", "manage", "low", "allow", action="수정"),
    Capability("todo.write", "할 일·일정 추가·완료 처리", "manage", "low", "allow", action="수정"),
    Capability("persona.adjust", "말투·길이 조정 (대화로 요청 시)", "manage", "low", "allow", action="수정"),
    Capability("file.write", "보고서·메모·업무일지 초안을 새 파일로 저장 (덮어쓰지 않음)", "manage", "medium", "ask", action="수정"),
    Capability("file.organize", "폴더 정리 (파일을 하위 폴더로 이동, 되돌리기 가능)", "manage", "high", "ask", action="수정",
               always_ask=True, note="여러 파일 위치가 바뀌므로 항상 계획을 보여 주고 승인을 받음"),
    Capability("settings.change", "프로그램 설정 변경 (대화로 요청 시)", "manage", "medium", "ask", action="수정"),
    Capability("history.export", "대화·관제 기록 파일로 내보내기", "manage", "medium", "ask", action="수정"),
    Capability("memory.restore", "기억 백업에서 복원 (현재 기억을 바꿈)", "manage", "high", "ask", action="수정", always_ask=True,
               note="복원 전에 현재 기억을 자동 백업"),
    Capability("settings.system", "운영체제 설정 변경", "control", "high", "deny", True, "EVE 는 OS 설정을 바꾸지 않습니다", action="수정"),
    Capability("admin.elevate", "관리자 권한으로 실행", "control", "high", "deny", True, "관리자 권한 상승은 허용하지 않습니다", action="실행"),
    Capability("shell.exec", "임의의 명령어 실행", "control", "high", "deny", True, "임의 명령 실행은 허용하지 않습니다", action="실행"),
    # ── 삭제
    Capability("memory.delete", "기억 삭제", "manage", "medium", "ask", action="삭제"),
    Capability("todo.delete", "할 일 삭제", "manage", "low", "ask", action="삭제"),
    Capability("file.delete", "파일 삭제", "control", "high", "deny", True, "EVE 는 파일을 삭제하지 않습니다 (정리는 이동만)", action="삭제"),
    # ── 외부 전송
    Capability("cloud.send", "외부 AI 로 대화 보내기 (설정 > 개인정보의 동의·범위 따름)", "manage", "medium", "allow",
               note="동의가 꺼져 있으면 보내지 않음. 보낼 때마다 기록", action="외부 전송"),
    Capability("cloud.documents", "문서 내용을 외부 AI 로 보내 요약·분석", "manage", "high", "ask", action="외부 전송",
               always_ask=True, note="개인정보 설정의 '문서 내용' 공유가 켜져 있어야 하고, 매번 승인 필요"),
    Capability("net.send", "메일·메신저·업로드 등 외부로 보내기", "control", "high", "deny", True, "이번 버전에서 지원하지 않습니다",
               action="외부 전송"),
    # ── 기체 제어 (잠김)
    Capability("gcs.mission.upload", "GCS 미션 업로드", "control", "high", "deny", True, "기체 제어 잠금 — 이번 버전 비활성", action="실행"),
    Capability("gcs.mode.change", "비행 모드 변경 요청", "control", "high", "deny", True, "기체 제어 잠금 — 이번 버전 비활성", action="실행"),
    Capability("vehicle.command", "기체 제어 명령 (이륙·착륙·복귀 등)", "control", "high", "deny", True,
               "EVE 는 기체 제어 권한이 없습니다 (잠김)", action="실행"),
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
        pol = (self.settings.get("permissions") or {}).get(cap_id, c.default)
        if c.always_ask and pol == "allow":
            return "ask"
        return pol

    def set_policy(self, cap_id: str, pol: str):
        c = CAP[cap_id]
        if c.locked:
            raise PermissionError(f"{c.name}: 잠긴 권한은 바꿀 수 없습니다")
        if pol not in ("allow", "ask", "deny"):
            raise ValueError(pol)
        if c.always_ask and pol == "allow":
            raise PermissionError(f"{c.name}: 되돌리기 어려운 작업이라 '바로 실행'으로 바꿀 수 없습니다")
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

    def check(self, cap_id: str) -> str:
        """정책만 확인 (작업 계획 단계에서 사용)"""
        return self.policy(cap_id)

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
