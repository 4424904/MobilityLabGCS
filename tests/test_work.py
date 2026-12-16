"""EVE v0.8 업무 수행 시험 — 권한·파일 안전장치·계획·작업 실행·백업·GCS 점검. 실행: python -m pytest -q"""
import asyncio
import time
from pathlib import Path

import pytest

from eve.memory import MemoryStore
from eve.permissions import CAP, PermissionManager
from eve.settings import Settings
from eve.telemetry.hub import TelemetryHub
from eve.telemetry.simulator import SimulatedSource


class FakeRouter:
    def routes(self, q, purpose="chat"):
        return []

    def audit_send(self, *a):
        pass


class FakeEve:
    def __init__(self, tmp: Path):
        self.settings = Settings(tmp / "settings.json")
        self.settings.update({"work": {"roots": [str(tmp / "docs")], "output_dir": str(tmp / "docs" / "out")}})
        self.perms = PermissionManager(self.settings, tmp / "audit.jsonl")
        self.memory = MemoryStore(tmp / "memory.db")
        self.ai = FakeRouter()
        self.msgs, self.reports = [], []

    async def broadcast(self, m):
        self.msgs.append(m)

    async def job_report(self, job, text, level="info"):
        self.reports.append((job.status, text))


@pytest.fixture
def env(tmp_path):
    docs = tmp_path / "docs"
    (docs / "sub").mkdir(parents=True)
    import docx
    import openpyxl
    d = docx.Document()
    d.add_paragraph("오리건 실증 결과: 총 14회 비행, 통신 끊김 2회.")
    d.save(docs / "sub" / "오리건_실증_결과보고.docx")
    wb = openpyxl.Workbook()
    wb.active.append(["항목", "금액"])
    wb.active.append(["숙박", 2100000])
    wb.save(docs / "출장비_정산.xlsx")
    for n in ("a.jpg", "b.png", "c.pdf", "d.txt"):
        (docs / n).write_text("x")
    (tmp_path / "secret.txt").write_text("outside")
    from eve.work.manager import WorkManager
    eve = FakeEve(tmp_path)
    w = WorkManager(eve, tmp_path / "work")
    eve.work = w
    return eve, w, tmp_path


def test_permission_actions_and_locks(tmp_path):
    s = Settings(tmp_path / "s.json")
    pm = PermissionManager(s, tmp_path / "a.jsonl")
    acts = {c.action for c in CAP.values()}
    assert acts == {"조회", "실행", "수정", "삭제", "외부 전송"}
    for cid in ("file.delete", "shell.exec", "admin.elevate", "settings.system", "net.send", "vehicle.command",
                "gcs.mission.upload", "gcs.mode.change"):
        assert CAP[cid].locked and pm.policy(cid) == "deny"
        with pytest.raises(PermissionError):
            pm.set_policy(cid, "allow")
    for cid in ("file.organize", "memory.restore", "cloud.documents"):     # 되돌리기 어려운 작업: 항상 묻기
        with pytest.raises(PermissionError):
            pm.set_policy(cid, "allow")
        assert pm.policy(cid) == "ask"
    s.update({"permissions": {"file.organize": "allow"}})                 # 설정 파일을 직접 고쳐도 '묻기'
    assert pm.policy("file.organize") == "ask"


def test_files_guard_search_read(env):
    eve, w, tmp = env
    with pytest.raises(PermissionError):
        w.files.read(tmp / "secret.txt")
    with pytest.raises(PermissionError):
        w.files.read(tmp / "docs" / ".." / "secret.txt")
    hits = w.files.search("오리건 결과보고서")          # '보고서' → 이름의 '결과보고' 와 부분 일치
    assert hits and hits[0]["name"] == "오리건_실증_결과보고.docx"
    d = w.files.read(hits[0]["path"])
    assert "14회" in d["text"] and d["kind"] == "Word 문서"
    x = w.files.read(tmp / "docs" / "출장비_정산.xlsx")
    assert "2100000" in x["text"] and x["sheets"][0]["rows_read"] == 2
    roots = w.files.roots()
    assert len(roots) == 1                               # 저장 폴더가 허용 폴더 안이면 중복 제거


def test_organize_moves_only_and_undo(env):
    eve, w, tmp = env
    folder = tmp / "docs"
    before = sorted(p.name for p in folder.iterdir() if p.is_file())
    moves = [m for m in w.files.plan_organize(folder) if Path(m["src"]).parent != Path(m["dst"]).parent]
    assert {m["group"] for m in moves} >= {"이미지", "PDF"}
    (folder / "이미지").mkdir()
    (folder / "이미지" / "a.jpg").write_text("already")  # 같은 이름이 있어도 덮어쓰지 않음
    r = w.files.apply_moves(moves, "job1")
    assert r["moved"] == len(moves)
    assert (folder / "이미지" / "a.jpg").read_text() == "already"
    assert (folder / "이미지" / "a (2).jpg").exists()
    w.files.undo("job1")
    after = sorted(p.name for p in folder.iterdir() if p.is_file())
    assert after == before


def test_save_draft_never_overwrites(env):
    eve, w, tmp = env
    p1 = w.files.save_draft("주간 보고", "## 요약\n- 항목", "docx")
    p2 = w.files.save_draft("주간 보고", "## 요약\n- 항목", "docx")
    assert p1 != p2 and p1.exists() and p2.exists() and "(2)" in p2.name


def test_apps_whitelist(env):
    eve, w, tmp = env
    assert w.apps.match("cmd 열어줘") is None
    assert w.apps.match("파워셸 켜줘") is None
    assert w.apps.match("계산기 켜줘") == "계산기"
    with pytest.raises(ValueError):
        w.apps.launch("rm -rf /")
    plan = w.plan("터미널 열어줘")
    assert "say" in plan and "열지 않아요" in plan["say"]


def test_todo_parse_and_store(env):
    eve, w, tmp = env
    from eve.work.todo import due_text, parse_due
    d = parse_due("내일 3시까지")
    assert d and due_text(d).startswith("내일 15시")
    plan = w.plan("할 일에 내일 3시까지 실증 보고서 제출 추가해줘")
    st = plan["direct"]
    assert st.tool == "todo.add" and st.args["text"] == "실증 보고서 제출" and st.args["due"]
    msg = asyncio.run(w.run_direct(st))
    assert "추가했어요" in msg
    plan2 = w.plan("FCC 결선도 검토 할 일에 넣어줘")
    asyncio.run(w.run_direct(plan2["direct"]))
    assert "2개" in w.t_todo_list({}, {})
    asyncio.run(w.run_direct(w.plan("FCC 결선도 검토 끝냈어")["direct"]))
    assert len(w.todos.list("open")) == 1


def test_planner_multi_step_and_approval(env):
    eve, w, tmp = env
    plan = w.plan("오리건 결과보고 문서 찾아서 요약하고 보고서로 작성해줘")
    job = plan["job"]
    tools = [s.tool for s in job.steps]
    assert tools == ["file.search", "doc.read", "doc.summarize", "draft.write"]
    assert job.needs and any("초안" in n for n in job.needs)        # file.write 는 기본 '묻기'
    assert all(s.action for s in job.steps)
    # 기체 상황 분석·위치 질문은 업무(파일)로 오인하지 않음
    assert w.plan("1번 기체 어디 있어?") is None
    assert w.plan("상황 분석해줘") is None


def test_job_runs_without_ai_and_reports(env):
    eve, w, tmp = env

    async def go():
        r = await w.handle("오리건 결과보고 문서 찾아서 요약해줘")
        assert "진행" in r
        for _ in range(100):
            await asyncio.sleep(0.05)
            if w.runner.active.status not in ("running",):
                break
        return w.runner.active
    j = asyncio.run(go())
    assert j.status == "done", j.result
    assert "14회" in j.result                          # AI 없이도 문장 추출 요약
    assert eve.reports and eve.reports[-1][0] == "done"
    assert any(m["type"] == "job" for m in eve.msgs)
    assert (tmp / "work" / "jobs.jsonl").exists()
    assert eve.memory.list("doc")[0]["ref"].endswith(".docx")   # 문서 ↔ 기억 연결


def test_job_awaiting_reject_and_cancel(env):
    eve, w, tmp = env

    async def go():
        r = await w.handle("docs 폴더 정리해줘")
        assert "승인" in r
        j = w.awaiting()
        assert j and j.steps[0].tool == "folder.organize"
        msg = await w.approve(j.id, False)
        assert "하지 않을게요" in msg and j.status == "rejected"
        files_now = sorted(p.name for p in (tmp / "docs").iterdir())
        return files_now
    files_now = asyncio.run(go())
    assert "a.jpg" in files_now                        # 거부하면 아무것도 옮기지 않음


def test_backup_restore_roundtrip(env):
    eve, w, tmp = env
    from eve.work.backup import backup, list_backups, restore
    eve.memory.add("fact", "프로젝트 코드명은 TRX-600", 0.7, "user")
    p = backup(eve, tmp / "bk")
    eve.memory.add("fact", "나중에 생긴 기억", 0.7, "user")
    assert eve.memory.count() == 2
    r = restore(eve, p, tmp / "bk")
    assert eve.memory.count() == 1 and r["safety_backup"]
    assert len(list_backups(tmp / "bk")) == 2          # 복원 직전 자동 백업 포함


def test_consolidate_summaries(tmp_path):
    m = MemoryStore(tmp_path / "m.db")
    old = time.time() - 40 * 86400
    topics = ["배터리 교체 주기 논의", "오리건 출장 짐 목록 정리", "GCS 화면 배치 의견", "탠덤 헬기 결선도 검토", "뉴스레터 문구 수정"]
    for i, t in enumerate(topics):
        r = m.add("summary", t, 0.5, "auto")
        m.db.execute("UPDATE memories SET created=? WHERE id=?", (old + i, r["id"]))
    m.db.commit()
    assert m.consolidate() == 1
    act = m.list("summary")
    assert len(act) == 1 and "대화 요약(5회)" in act[0]["text"]
    assert len(m.list("summary", include_old=True)) == 6       # 원본은 이력으로 남음


def test_sysmon_describe_and_anomaly(env):
    eve, w, tmp = env
    s = w.sys.sample()
    assert "cpu" in s and s["ram_total_gb"] > 0
    txt = w.sys.describe(True)
    assert txt.startswith("PC는 지금")
    w.sys.cpu_hist.clear()
    now = time.time()
    for i in range(12):
        w.sys.cpu_hist.append((now - i * 5, 97.0))
    assert any(a["key"] == "cpu" for a in w.sys.anomalies())


def test_gcs_preflight_sim_and_postflight():
    from eve.gcs import FlightRecorder, fleet_text, preflight, preflight_text
    hub = TelemetryHub()
    sim = SimulatedSource(hub, "normal", 2, seed=1)
    sim.step(1.0)
    vs = hub.snapshot()["vehicles"]
    r = preflight(vs[0])
    assert r["sim"] and "가상" in r["note"]
    assert "실제 비행 판단 근거로 쓸 수 없어요" in preflight_text(vs)
    assert "가상 데이터" in fleet_text(vs, [])
    fr = FlightRecorder()
    v = dict(vs[0], armed=True, alt_m=30, battery_pct=90)
    fr.feed([v])
    fr.feed([dict(v, alt_m=55, battery_pct=80)])
    fr.feed([dict(v, armed=False, battery_pct=79)])
    s = fr.summary()
    assert "최고 고도 55m" in s and "가상" in s


def test_router_doc_purpose_local_only_by_default(tmp_path):
    from eve.ai.router import SCOPES
    assert "documents" in SCOPES
    s = Settings(tmp_path / "s.json")
    assert s.get("privacy")["share"]["documents"] is False


def test_work_claim_note():
    from eve.dialog.brain import WORK_CLAIM
    assert WORK_CLAIM.search("할 일 목록에 추가했어요")
    assert WORK_CLAIM.search("보고서 초안을 작성할게요")
    assert not WORK_CLAIM.search("배터리가 30%예요")


def test_no_korean_in_strftime():
    """Windows 의 time.strftime 은 한글 서식에서 오류 → eve.timefmt.kt 사용"""
    import re
    root = Path(__file__).resolve().parent.parent / "eve"
    bad = []
    for p in root.rglob("*.py"):
        for i, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
            if re.search(r"strftime\(\s*['\"][^'\"]*[가-힣]", line):
                bad.append(f"{p.name}:{i}")
    assert not bad, bad
    from eve.timefmt import kt
    assert kt("%m월 %d일", 0).endswith("일")
