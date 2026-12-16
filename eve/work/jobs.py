"""작업(Job) — 여러 단계 업무를 계획 → (필요하면) 승인 → 순서대로 실행 → 결과 보고.

- 단계마다 어떤 권한(조회·실행·수정·삭제·외부 전송)을 쓰는지, 예상 결과가 무엇인지 계획에 적음
- '묻기' 권한이 하나라도 있으면 실행 전에 계획 전체를 보여 주고 승인을 받음. '거부' 권한이 있으면 계획을 만들지 않음
- 실행은 백그라운드(별도 스레드)에서 → 대화·음성이 멈추지 않음. 언제든 취소 가능 (진행 중 단계가 끝나면 멈춤)
- 모든 작업·단계·결과는 jobs.jsonl 에 기록, 최근 작업은 jobs.json 에 보관 (재시작 후 미완료 작업 안내)
"""
from __future__ import annotations

import asyncio
import itertools
import json
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path


@dataclass
class Step:
    tool: str
    args: dict
    desc: str               # 사람이 읽는 설명
    cap: str                # 필요한 권한 id
    expect: str = ""        # 예상 결과
    status: str = "wait"    # wait | run | done | fail | skip
    result: str = ""
    action: str = ""        # 조회 | 실행 | 수정 | 삭제 | 외부 전송
    policy: str = ""        # 계획 시점의 권한 정책 (allow | ask)


@dataclass
class Job:
    id: str
    title: str
    request: str
    steps: list[Step]
    status: str = "planned"     # planned | awaiting | running | done | failed | cancelled | rejected | interrupted
    created: float = field(default_factory=time.time)
    started: float = 0.0
    ended: float = 0.0
    result: str = ""
    needs: list[str] = field(default_factory=list)   # 승인이 필요한 권한 이름
    cur: int = -1
    undo: str = ""
    project: str = ""
    cancel_flag: bool = False

    def to_dict(self) -> dict:
        d = asdict(self)
        d.pop("cancel_flag", None)
        d["progress"] = sum(1 for s in self.steps if s.status in ("done", "skip")) / max(1, len(self.steps))
        return d


class JobStore:
    def __init__(self, folder: Path):
        self.folder = Path(folder)
        self.folder.mkdir(parents=True, exist_ok=True)
        self.path = self.folder / "jobs.json"
        self.log_path = self.folder / "jobs.jsonl"
        self.jobs: dict[str, Job] = {}
        n0 = 1
        if self.path.exists():
            try:
                for d in json.loads(self.path.read_text(encoding="utf-8")):
                    st = [Step(**s) for s in d.pop("steps", [])]
                    d.pop("progress", None)
                    j = Job(steps=st, **d)
                    if j.status in ("running", "awaiting", "planned"):
                        j.status = "interrupted"         # EVE 가 꺼지면서 멈춘 작업
                    self.jobs[j.id] = j
                    n0 = max(n0, int(j.id.split("-")[-1]) + 1)
            except (ValueError, TypeError, OSError):
                pass
        self._ids = itertools.count(n0)

    def new_id(self) -> str:
        return f"{time.strftime('%y%m%d')}-{next(self._ids)}"

    def save(self):
        keep = sorted(self.jobs.values(), key=lambda j: j.created)[-80:]
        self.jobs = {j.id: j for j in keep}
        try:
            self.path.write_text(json.dumps([j.to_dict() for j in keep], ensure_ascii=False, indent=1), encoding="utf-8")
        except OSError:
            pass

    def log(self, job: Job, event: str):
        try:
            with open(self.log_path, "a", encoding="utf-8") as f:
                f.write(json.dumps({"t": time.time(), "event": event, "job": job.to_dict()}, ensure_ascii=False) + "\n")
        except OSError:
            pass

    def list(self, limit: int = 50) -> list[dict]:
        return [j.to_dict() for j in sorted(self.jobs.values(), key=lambda j: -j.created)[:limit]]

    def unfinished(self) -> list[Job]:
        return [j for j in self.jobs.values() if j.status in ("interrupted", "failed")
                and time.time() - j.created < 3 * 86400]


class JobRunner:
    """도구 실행기. tools: name → (fn(args, ctx, job) -> str | coroutine) """

    def __init__(self, store: JobStore, tools: dict, perms, notify, report):
        self.store = store
        self.tools = tools
        self.perms = perms
        self.notify = notify        # async fn(job_dict)
        self.report = report        # async fn(job, text) — 끝났을 때 음성·화면 보고
        self.active: Job | None = None
        self.task: asyncio.Task | None = None

    async def start(self, job: Job):
        if self.active and self.active.status == "running":
            raise RuntimeError(f"다른 작업('{self.active.title}')이 진행 중이에요. 끝나거나 취소한 뒤 다시 말씀해 주세요.")
        self.active = job
        self.task = asyncio.ensure_future(self._run(job))
        return job

    def cancel(self, job: Job | None = None) -> bool:
        j = job or self.active
        if not j:
            return False
        if j.status in ("awaiting", "planned"):
            j.status = "cancelled"
            j.ended = time.time()
            self.store.log(j, "cancelled")
            self.store.save()
            return True
        if j.status == "running":
            j.cancel_flag = True
            return True
        return False

    async def _run(self, job: Job):
        job.status, job.started = "running", time.time()
        self.store.log(job, "start")
        await self.notify(job.to_dict())
        ctx: dict = {}
        results = []
        try:
            for i, st in enumerate(job.steps):
                if job.cancel_flag:
                    st.status = "skip"
                    continue
                job.cur = i
                pol = self.perms.policy(st.cap)
                if pol == "deny":           # 계획 이후 정책이 바뀐 경우
                    st.status, st.result = "fail", "권한 설정에서 막혀 있어 실행하지 않음"
                    raise RuntimeError(st.result)
                st.status = "run"
                await self.notify(job.to_dict())
                fn = self.tools[st.tool]
                try:
                    if asyncio.iscoroutinefunction(fn):
                        t = asyncio.ensure_future(fn(st.args, ctx, job))
                        while not t.done():           # 오래 걸리는 AI 단계는 취소하면 바로 멈춤
                            if job.cancel_flag:
                                t.cancel()
                                break
                            await asyncio.sleep(0.3)
                        if job.cancel_flag and t.cancelled() or (job.cancel_flag and not t.done()):
                            st.status, st.result = "skip", "취소됨"
                            continue
                        try:
                            r = t.result()
                        except asyncio.CancelledError:
                            st.status, st.result = "skip", "취소됨"
                            continue
                    else:
                        r = await asyncio.to_thread(fn, st.args, ctx, job)     # 파일 작업은 별도 스레드 (대화·음성 안 멈춤)
                    st.status, st.result = "done", str(r or "완료")
                    self.perms.log("executed", st.cap, {"job": job.id, "step": st.desc, **{k: v for k, v in st.args.items()
                                                                                          if k != "moves"}},
                                   st.result[:300], "job")
                    results.append(st.result)
                except Exception as e:  # noqa: BLE001
                    st.status, st.result = "fail", str(e)
                    self.perms.log("failed", st.cap, {"job": job.id, "step": st.desc}, str(e)[:300], "job")
                    raise
                await self.notify(job.to_dict())
            if job.cancel_flag:
                job.status = "cancelled"
                done = sum(1 for s in job.steps if s.status == "done")
                job.result = f"취소했어요. {len(job.steps)}단계 중 {done}단계까지 했어요." + \
                             (" 되돌리려면 '정리 되돌려줘'라고 말씀해 주세요." if job.undo else "")
            else:
                job.status = "done"
                job.result = ctx.get("final") or (results[-1] if results else "완료했어요.")
        except asyncio.CancelledError:
            job.status, job.result = "cancelled", "작업을 멈췄어요."
            raise
        except Exception as e:  # noqa: BLE001
            job.status = "failed"
            job.result = f"'{job.steps[job.cur].desc}' 단계에서 멈췄어요: {e}"
        finally:
            job.ended = time.time()
            job.cur = -1
            self.store.log(job, job.status)
            self.store.save()
            await self.notify(job.to_dict())
            try:
                await self.report(job, job.result)
            except Exception:  # noqa: BLE001
                pass
