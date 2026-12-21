"""업무 관리자 — 말(텍스트)을 업무 계획으로 바꾸고, 권한을 확인하고, 작업을 실행·보고.

흐름: handle(text) → plan(text) → 즉시 답(조회) 또는 Job → (묻기 권한이 있으면) 승인 대기 → JobRunner 실행 → 음성 보고
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from pathlib import Path

from .apps import Apps
from .files import DOC_EXT, TYPE_GROUPS, Files, extractive_summary, output_dir
from .jobs import Job, JobRunner, JobStore, Step
from .sysmon import SystemMonitor, active_window
from .todo import Todos, due_text, parse_due
from ..timefmt import kt

log = logging.getLogger("eve.work")

CANCEL = re.compile(r"^(작업\s*)?(취소|중지|중단|멈춰|그만)(해|해줘|해 줘|하자)?[.!]?$|작업\s*(취소|중지|중단|그만)")
RETRY = re.compile(r"(멈춘|아까|남은|그|이전)?\s*작업\s*(을|를)?\s*(다시|이어서)\s*(해|진행|시작)|^(다시|이어서)\s*(해|진행)\S*$")
DISMISS = re.compile(r"(멈춘|아까|남은|이전)\s*작업\s*(은|는)?\s*(안\s*해도|필요\s*없|됐어|취소|지워)")
STATUS = re.compile(r"(작업|일)\s*(어디까지|진행\s*상황|진행\s*중|얼마나|다\s*됐|끝났)|^\s*(지금\s*)?진행\s*상황\s*(은|좀|어때|알려)?\s*\??$")
SPLIT = re.compile(r"\s*(?:(?<=[가-힣])(?:하고서|하고|한\s*뒤에?)(?=\s)|그리고|그 ?다음(?:에)?|다음에|한\s*(?:다음|뒤|후)에?|하고\s*나서|(?<=[가-힣])고\s+나서|그\s*후에?)\s+")
SYS = re.compile(r"(pc|컴퓨터|피씨|시스템|노트북)\s*(상태|어때|괜찮|느려|무거|점검|확인)|cpu|씨피유|램\b|메모리\s*(사용|얼마|상태|부족)|"
                 r"(저장\s*공간|디스크|용량)\s*(얼마|남|상태|확인|부족)|gpu|그래픽\s*카드|네트워크\s*(상태|어때|연결)|인터넷\s*(돼|연결|상태)|"
                 r"(왜|좀)\s*(이렇게\s*)?(느려|버벅|무거)", re.I)
PROGS = re.compile(r"(실행\s*중인|켜져\s*있는|열려\s*있는|돌아가는)\s*(프로그램|앱)|(뭐|무슨\s*프로그램)\s*(켜져|열려|돌아)")
WINDOW = re.compile(r"(지금|현재)\s*(무슨|어떤)\s*(창|화면|작업)|화면\s*(보고|봐|확인)|내가\s*(지금\s*)?뭐\s*하고")
LAUNCH = re.compile(r"(열어|켜|실행해|띄워|시작해)\s*(줘|주세요|줄래|봐)?")
FIND = re.compile(r"(찾아|검색해|어디\s*(있|있어|있지|뒀))")
SUMM = re.compile(r"(요약|정리해\s*서\s*말|핵심|읽어|분석|무슨\s*내용|내용\s*(알려|정리|뭐))")
ORGAN = re.compile(r"(폴더|바탕\s*화면|다운로드)\S*\s*(을|를)?\s*(좀\s*)?(정리|분류)")
DRAFT = re.compile(r"(보고서|메모|업무\s*일지|일지|회의록|요약본|정리본)\S*\s*(을|를)?\s*(하나|한\s*장|한\s*개|좀|간단히|짧게)?\s*(초안\s*)?(작성|써|만들어)")
TODO_ADD = re.compile(r"(할\s*일|투두|todo|업무\s*목록)\s*(에|으로|로|목록에)\s.*?(추가|넣어|등록|적어)|"
                      r"(할\s*일|투두|todo|업무\s*목록)\s*(에|으로|로|목록에)?\s*(추가|넣어|등록|적어)", re.I)
DOCWORD = re.compile(r"(파일|문서|자료|보고서|계획서|회의록|제안서|견적서|계약서|공문|양식|엑셀|워드|한글|pdf|피디에프|ppt|발표\s*자료|"
                     r"\d+\s*차\s*(비행\s*)?시험\s*결과|시험\s*결과\s*(서|문서)?|결과\s*보고|정산\s*(서|표)?|"
                     r"사진|이미지|로그\s*파일|폴더|\.(docx|xlsx|pdf|hwpx?|pptx|txt|csv|md)\b)", re.I)
TODO_LIST = re.compile(r"(할\s*일|투두|todo)\s*(목록|뭐|있어|알려|보여|남)|(뭐|무엇)\s*(해야|남았)|남은\s*(일|할\s*일)", re.I)
TODO_DONE = re.compile(r"(끝냈|끝났|완료했|다\s*했|마쳤|처리했)\S*|완료\s*(처리|체크)")
# v0.12 업무 상태: 진행 중 / 보류 / 다시 시작
TODO_STATE = re.compile(r"(보류|미뤄|미루자|미룰게|나중에\s*하자|홀드)|(진행\s*중|하고\s*있어|시작했어|착수했)|(다시\s*(시작|진행)|재개)")
BRIEF = re.compile(r"(브리핑|오늘\s*(일정|할\s*일|업무|뭐\s*해)|출근\s*(브리핑|했))")
UNDO = re.compile(r"(정리|이동)\S*\s*(되돌려|취소해|원래대로|복구)")
WORK_VERBS = re.compile(r"(해\s*줘|해\s*주세요|해\s*줄래|부탁|해봐)$")


STOP = {"파일", "문서", "좀", "어디", "있어", "있는지", "있지", "찾아줘", "찾아", "찾아봐", "찾아서", "검색", "검색해줘", "검색해서",
        "줘", "요약", "요약해줘", "요약해", "읽어줘", "읽어", "읽고", "분석", "분석해줘", "분석해서", "내용", "알려줘", "해줘", "해",
        "주세요", "그", "그거", "최근", "관련", "관련된", "뭐", "무슨", "있는", "자료", "같은", "거", "것", "좀더", "한번", "다시", "열어줘",
        "열어", "하고", "다음", "정리해줘", "핵심", "내", "나", "제", "우리"}
PARTICLE = re.compile(r"(에서|으로|에게|이랑|하고|까지|부터|이나|이든|을|를|은|는|이|가|에|로|와|과|도|만|의)$")


def _strip_query(t: str) -> str:
    out = []
    for w in re.split(r"[\s,]+", t):
        w = w.strip(" .?!'\"")
        if not w or w in STOP:
            continue
        b = PARTICLE.sub("", w) if len(w) > 2 else w
        if b in STOP or re.match(r"^(찾|요약|읽|분석|알려|열어|정리)", b):
            continue
        out.append(b)
    return " ".join(out)


EXT_WORDS = {"엑셀": {".xlsx", ".xlsm", ".xls", ".csv"}, "워드": {".docx", ".doc"}, "pdf": {".pdf"}, "피디에프": {".pdf"},
             "한글": {".hwp", ".hwpx"}, "hwp": {".hwp", ".hwpx"}, "ppt": {".pptx", ".ppt"}, "발표": {".pptx", ".ppt"},
             "사진": TYPE_GROUPS["이미지"], "이미지": TYPE_GROUPS["이미지"], "로그": {".ulg", ".tlog", ".bin", ".log"}}



_NUMU = re.compile(r"(?<![\d.])(\d+(?:\.\d+)?)(?!\s*(?:차|번|호기|호|단계|분기))\s*(%|회|대|명|건|개|m/s|km|m|V|분|초|시간|kg|g|원|일)?")
_STOP = {"작성", "초안", "보고서", "메모", "해줘", "써줘", "만들어", "내용", "그", "이", "으로", "로", "좀", "정리", "문서", "결과",
         "비교", "요약", "분석", "업무일지", "회의록", "바탕으로", "기반으로", "토대로"}


def _nums(text: str) -> set[str]:
    return {m.group(1) for m in _NUMU.finditer(text)}


def mark_unsupported(body: str, src: str) -> str:
    """초안 줄 가운데 참고 자료에 없는 숫자가 든 줄에 '(확인 필요)' 표시 — 날짜·목록 번호 제외"""
    d = time.localtime()
    have = _nums(src) | {str(d.tm_year), str(d.tm_mon), f"{d.tm_mon:02d}", str(d.tm_mday), f"{d.tm_mday:02d}"}
    out = []
    for ln in body.splitlines():
        core = re.sub(r"^\s*([-•*]|#+|\d+[.)])\s*", "", ln)
        core = re.sub(r"\d{4}[-./]\d{1,2}[-./]\d{1,2}", "", core)
        bad = [n for n in _nums(core) if n not in have]
        out.append(ln + " (확인 필요: 자료에 없는 수치)" if bad and "확인 필요" not in ln else ln)
    return "\n".join(out)


def review_draft(text: str, src: str, request: str, topic: str) -> dict:
    """v0.11 결과 검토: 파일이 생겼는지만이 아니라 요청·자료와 내용이 맞는지 (규칙으로 확인 가능한 범위)"""
    res = {"unsupported": text.count("확인 필요: 자료에 없는 수치"), "missing_numbers": [], "missing_terms": []}
    if src.strip():
        key = [f"{m.group(1)}{m.group(2)}" for m in _NUMU.finditer(src) if m.group(2)]
        seen = set()
        for k in key:
            if k not in seen and k.replace(" ", "") not in text.replace(" ", ""):
                res["missing_numbers"].append(k)
            seen.add(k)
    words = [w for w in re.findall(r"[가-힣A-Za-z0-9]{2,}", f"{topic} {request}") if w not in _STOP and not re.search(r"(해줘|써줘|해 줘|으로|에서)$", w)]
    words = [re.sub(r"(을|를|이|가|은|는|의|와|과|랑|으로|로)$", "", w) for w in words]
    res["missing_terms"] = sorted({w for w in words if len(w) >= 2 and w not in _STOP and w[:2] not in text})[:4]
    bits = []
    if src.strip():
        bits.append("참고 자료의 주요 수치는 모두 들어갔어요" if not res["missing_numbers"] else
                    "초안에 빠진 참고 자료 수치: " + ", ".join(f"'{x}'" for x in res["missing_numbers"][:3]))
    if res["unsupported"]:
        bits.append(f"자료에 없는 수치가 든 줄 {res['unsupported']}곳은 '(확인 필요)'로 표시해 뒀어요")
    if res["missing_terms"]:
        bits.append(f"요청하신 '{', '.join(res['missing_terms'])}' 내용은 초안에서 찾지 못했어요")
    if not src.strip():
        bits.append("참고 자료 없이 쓴 초안이라 수치·사실은 모두 확인이 필요해요")
    res["say"] = ("내용을 대조해 보니 " + ". ".join(bits) + ".") if bits else ""
    res["ok"] = not (res["unsupported"] or res["missing_numbers"] or res["missing_terms"])
    return res

class WorkManager:
    def __init__(self, eve, data_dir: Path):
        self.eve = eve
        self.dir = Path(data_dir)
        self.sys = SystemMonitor(str(self.dir))
        self.files = Files(eve.settings, self.dir / "undo")
        self.apps = Apps(eve.settings)
        self.todos = Todos(eve.memory)
        self.store = JobStore(self.dir)
        self.runner = JobRunner(self.store, self._tools(), eve.perms, self._notify, self._report)
        self.last_files: list[dict] = []
        self.last_doc: dict | None = None
        self.last_summary = ""
        self.last_pair = None
        self.last_topic = ""                 # v0.11: '그 내용으로 보고서' — 직전 비교·요약 주제
        self.window_cache: tuple[float, dict | None] = (0.0, None)

    # ================= 도구 =================
    def _tools(self):
        return {"sys.status": self.t_sys, "sys.programs": self.t_progs, "screen.window": self.t_window,
                "file.search": self.t_search, "doc.read": self.t_read, "doc.summarize": self.t_summarize,
                "file.open": self.t_open, "app.launch": self.t_launch, "folder.organize": self.t_organize,
                "draft.write": self.t_draft, "todo.add": self.t_todo_add, "todo.list": self.t_todo_list,
                "todo.done": self.t_todo_done, "todo.status": self.t_todo_status, "brief": self.t_brief, "undo": self.t_undo, "doc.compare": self.t_compare}

    def t_sys(self, a, ctx, job=None):
        return self.sys.describe(detail=a.get("detail", False))

    def t_progs(self, a, ctx, job=None):
        ps = [p for p in self.sys.programs(40) if p["known"]][:8]
        if not ps:
            return "눈에 띄는 업무 프로그램은 안 열려 있어요."
        return "지금 열려 있는 건 " + ", ".join(f"{p['name']}" + (f"({p['mem_mb'] / 1024:.1f}GB)" if p["mem_mb"] > 700 else "")
                                           for p in ps) + "예요."

    def window(self, force=False) -> dict | None:
        """활성 창 — 권한이 '허용'일 때만 (능동 기능은 묻지 않고 조용히 건너뜀)"""
        if self.eve.perms.policy("screen.read") != "allow":
            return None
        t, w = self.window_cache
        if force or time.time() - t > 10:
            w = active_window()
            self.window_cache = (time.time(), w)
        return w

    def t_window(self, a, ctx, job=None):
        w = active_window()
        if not w:
            return "이 PC에서는 활성 창 정보를 읽을 수 없어요 (Ubuntu 는 xdotool 이 필요해요)."
        self.window_cache = (time.time(), w)
        return f"지금 앞에 있는 창은 {w['app'] or '프로그램'}의 '{w['title'][:60]}'이에요. 화면 속 내용까지는 아직 볼 수 없어요."

    def t_search(self, a, ctx, job=None):
        folder = self.files.resolve_folder(a["folder"]) if a.get("folder") else None
        if a.get("folder") and not folder:
            raise FileNotFoundError(f"'{a['folder']}' 폴더를 허용된 업무 폴더 안에서 찾지 못했어요")
        exts = set(a["exts"]) if a.get("exts") else None
        hits = self.files.search(a.get("query", ""), exts, folder, limit=a.get("limit", 10), content=a.get("content", False),
                                 cancel=lambda: bool(job and job.cancel_flag))
        if not hits and a.get("query") and not a.get("content"):
            hits = self.files.search(a["query"], exts, folder, limit=10, content=True,
                                     cancel=lambda: bool(job and job.cancel_flag))
        ctx["files"] = self.last_files = hits
        if not hits:
            # v0.10 대안 제시: 단어 하나씩으로 다시 찾아 비슷한 파일을 알려 줌
            alt = []
            for wd in [x for x in (a.get("query") or "").split() if len(x) >= 2][:3]:
                for cut in {wd, wd[:2]}:
                    alt += self.files.search(cut, exts, folder, limit=3, budget_s=2)
            alt = list({h["path"]: h for h in alt}.values())[:3]
            tip = (" 비슷한 이름은 " + ", ".join(h["name"] for h in alt) + "이 있어요.") if alt else \
                  " 다른 이름으로 저장했거나 허용 폴더 밖에 있을 수 있어요(설정 > 업무에서 폴더 추가)."
            raise FileNotFoundError(f"'{a.get('query') or '조건'}'에 맞는 파일을 찾지 못했어요.{tip}")
        names = ", ".join(h["name"] for h in hits[:3])
        when = kt("%m월 %d일", hits[0]["mtime"])
        ctx["final"] = f"{len(hits)}개 찾았어요. 가장 최근 것은 {hits[0]['name']}({when} 수정)이에요." + \
                       (f" 그 밖에 {', '.join(h['name'] for h in hits[1:3])}도 있어요." if len(hits) > 1 else "")
        return f"{len(hits)}개 찾음: {names}"

    def _pick(self, a, ctx) -> str:
        if a.get("path"):
            return a["path"]
        fs = ctx.get("files") or self.last_files
        docs = [f for f in fs if Path(f["path"]).suffix.lower() in DOC_EXT] or fs
        if not docs:
            raise FileNotFoundError("읽을 파일이 정해지지 않았어요. 파일 이름을 말씀해 주세요")
        return docs[0]["path"]

    def t_read(self, a, ctx, job=None):
        d = self.files.read(self._pick(a, ctx))
        ctx["doc"] = self.last_doc = d
        extra = f", {d['pages']}쪽" if d.get("pages") else (f", 시트 {len(d['sheets'])}개" if d.get("sheets") else "")
        if d.get("note"):
            return f"{d['name']} — {d['note']}"
        return f"{d['name']}({d['kind']}{extra}, {len(d['text'])}자) 읽음"

    async def t_summarize(self, a, ctx, job=None):
        d = ctx.get("doc") or self.last_doc
        if not d:
            raise ValueError("요약할 문서가 없어요")
        if not d["text"].strip():
            raise ValueError(d.get("note") or "문서에서 글자를 찾지 못했어요")
        q = a.get("question") or ""
        allow_ext = any(s.cap == "cloud.documents" for s in (job.steps if job else []))
        sys_p = ("역할: 모빌리티랩 업무 보조 AI(이브). 인사·자기소개 없이 바로 답한다. 주어진 문서 발췌만 근거로 한국어로 답한다. 문서에 없는 내용은 만들지 않는다. "
                 "숫자·날짜·이름은 문서 그대로 쓴다. 3~5문장, 말하듯 자연스럽게. 목록 기호·제목·이모지 없이.")
        task = f"질문: {q}\n" if q else "할 일: 이 문서의 핵심을 자연스러운 문장 3~5개로 요약하라. 무엇에 관한 문서인지, 중요한 수치, 결정되거나 해야 할 일 순서로.\n"
        out, where = await self.llm(sys_p, d["text"], task + f"[문서: {d['name']} / {d['kind']}]", allow_ext)
        if out:
            from ..dialog.brain import drop_garbled, to_haeyo
            out = " ".join(re.sub(r"^\s*([-•*]|\d+[.)])\s*", "", ln).strip() for ln in out.splitlines() if ln.strip())
            out = to_haeyo(drop_garbled(out))
            out = re.sub(r"[^.!?]*(저는|나는)[^.!?]{0,20}이브[^.!?]*[.!?]\s*", "", out)
            out = re.sub(r"(목적|주요\s*수치|결정\s*사항|임무|해야\s*할\s*일)\s*:\s*", "", out)
        if not out:
            out = "AI 엔진 없이 문장을 골라 요약했어요. " + extractive_summary(d["text"], 4)
            where = "추출 요약"
        ctx["summary"] = self.last_summary = out
        self.last_topic = Path(d["name"]).stem[:30] + " 요약"
        ctx["final"] = f"{d['name']} 요약이에요. {out}"
        self._link_memory("doc", f"{d['name']} 요약: {out[:220]}", d["path"], job)
        return f"요약 완료 ({where})"

    def t_open(self, a, ctx, job=None):
        p = a.get("path") or self._pick(a, ctx)
        p = str(self.files.guard(p))
        return self.apps.open_path(p)

    def t_launch(self, a, ctx, job=None):
        return self.apps.launch(a["name"])

    def t_organize(self, a, ctx, job=None):
        moves = a["moves"]
        r = self.files.apply_moves(moves, job.id, cancel=lambda: job.cancel_flag)
        job.undo = job.id
        groups: dict[str, int] = {}
        for m in moves[: r["moved"]]:
            groups[m["group"]] = groups.get(m["group"], 0) + 1
        ctx["final"] = (f"{a['folder_name']}의 파일 {r['moved']}개를 " + ", ".join(f"{g} {n}개" for g, n in groups.items()) +
                        "로 나눠 옮겼어요. 지운 파일은 없고, '정리 되돌려줘'라고 하시면 원래대로 돌려놓을게요.")
        return f"{r['moved']}/{r['total']}개 이동"

    async def t_draft(self, a, ctx, job=None):
        kind = a.get("kind", "메모")
        topic = a.get("topic") or kind
        src = ""
        if ctx.get("summary") or (self.last_doc and a.get("use_doc")):
            d = ctx.get("doc") or self.last_doc
            ctx.setdefault("doc", d)
            summ = ctx.get("summary") or (self.last_summary if d is self.last_doc else "")
            ctx.setdefault("summary", summ)
            src = f"[참고 문서: {d['name']}]\n{summ}\n{d['text'][:1500]}"
            if self.last_pair and summ.startswith("[비교:"):
                pa, pb = self.last_pair
                src = f"{summ}\n\n[문서: {pa['name']}]\n{pa['text'][:900]}\n\n[문서: {pb['name']}]\n{pb['text'][:900]}"
        if kind == "업무일지":
            src += "\n" + self._today_work()
        sys_p = ("역할: 모빌리티랩 업무 보조 AI(이브). 인사·자기소개 없이 회사 문서 초안을 한국어로 쓴다. 주어진 자료에 없는 사실·수치는 만들지 말고, "
                 "모르는 부분은 '(확인 필요)'로 남긴다. 형식: 짧은 제목줄 없이 '## 소제목' 2~4개와 '- ' 항목. 이모지 금지.")
        taught = self._taught(f"{kind} {topic} 문서 작성 쓸")
        if taught:
            sys_p += " 사용자가 알려 준 작성 방식(반드시 따를 것): " + " / ".join(taught)
        body, where = await self.llm(sys_p, src or "(참고 자료 없음)",
                                     f"문서 종류: {kind}\n주제: {topic}\n요청: {a.get('request', '')}",
                                     any(s.cap == "cloud.documents" for s in (job.steps if job else [])), limit_local=1400)
        if not body:
            body = self._template(kind, topic, ctx, src)
            where = "기본 양식"
        if src.strip():
            body = mark_unsupported(body, src)        # 자료에 없는 수치 줄에 '(확인 필요)' 표시
        fmt = (self.eve.settings.get("work") or {}).get("doc_format", "docx")
        if topic == kind and ctx.get("doc"):
            topic = Path(ctx["doc"]["name"]).stem[:30]
        p = self.files.save_draft(f"{topic if topic != kind else ''} {kind}".strip(), body, fmt)
        # v0.10 결과 확인: 저장한 파일을 다시 열어 읽히는지 검사 (실제로 확인한 것만 '저장했다'고 말함)
        try:
            chk = self.files.read(p)
            n = len([x for x in chk["text"].splitlines() if x.strip()])
            if n == 0:
                raise ValueError("빈 파일")
        except Exception as e:  # noqa: BLE001
            raise RuntimeError(f"초안 파일은 만들었지만 다시 열어 보니 읽을 수 없어요({e}). 저장 폴더와 디스크 공간을 확인해 주세요") from e
        review = review_draft(chk["text"], src, a.get("request", ""), topic)
        ctx["review"] = review
        ctx["final"] = (f"{kind} 초안을 '{p.name}'로 저장했고, 다시 열어 {n}줄이 들어간 걸 확인했어요. " + review["say"] +
                        " 최종 검토는 꼭 직접 해 주세요.")
        ctx["saved"] = str(p)
        self._link_memory("work", f"{kind} 초안 작성: {p.name} ({topic})", str(p), job)
        return f"{p.name} 저장 ({where})"

    def _taught(self, q: str) -> list[str]:
        """v0.9: 사용자가 가르친 업무 방식(절차 기억) 중 이번 작업과 관련된 것"""
        try:
            ls = self.eve.brain.cog.reflect.relevant(q, 3)
        except Exception:  # noqa: BLE001
            return []
        return [x["text"].replace("사용자가 가르친 방식: ", "") for x in ls if x["kind"] == "procedure"]

    def _template(self, kind, topic, ctx, src):
        if kind == "업무일지":
            return self._today_work()
        lines = [f"## 개요", f"- 주제: {topic}", f"- 작성일: {time.strftime('%Y-%m-%d')}"]
        if ctx.get("summary"):
            lines += ["## 참고 문서 요약", f"- {ctx['summary']}"]
        lines += ["## 주요 내용", "- (작성 필요)", "## 후속 조치", "- (확인 필요)"]
        return "\n".join(lines)

    def _today_work(self) -> str:
        td = self.todos.today()
        jobs = [j for j in self.store.jobs.values() if j.created > time.time() - 86400 and j.status == "done"]
        lines = ["## 오늘 한 일"]
        lines += [f"- {t['text']} (완료)" for t in td["done_today"]] or ["- (기록 없음)"]
        lines += [f"- EVE 작업: {j.title}" for j in jobs[:8]]
        lines += ["## 남은 일"] + ([f"- {t['text']}" + (f" (마감 {due_text(t['due'])})" if t['due'] else "")
                                for t in td["overdue"] + td["today"] + td["undated"][:5]] or ["- (없음)"])
        lines += ["## 특이 사항", "- (확인 필요)"]
        return "\n".join(lines)

    async def t_compare(self, a, ctx, job=None):
        """두 문서 비교 (v0.10): 각각 찾아 읽고 → 숫자·항목 차이(규칙) + 요약 비교(AI, 근거 문서 내용만)"""
        docs = []
        for key in ("a", "b"):
            hits = await asyncio.to_thread(self.files.search, a[key], None, None, 5, False)
            if not hits:
                hits = await asyncio.to_thread(self.files.search, a[key], None, None, 5, True)
            hits = [h for h in hits if Path(h["path"]).suffix.lower() in DOC_EXT and h["path"] not in [d["path"] for d in docs]]
            if not hits:
                raise FileNotFoundError(f"'{a[key]}'에 맞는 문서를 찾지 못했어요")
            # v0.10: 이름이 요청과 가장 가까운 원본을 우선 (이브가 만든 '… 보고서' 초안이 원본을 가리지 않도록)
            want = re.sub(r"\s+", "", a[key])
            hits.sort(key=lambda h: (re.sub(r"[\s_]", "", Path(h["path"]).stem) != re.sub(r"[\s_]", "", want),
                                     bool(re.match(r"\d{8}\s", Path(h["path"]).name)), len(Path(h["path"]).stem)))
            docs.append(await asyncio.to_thread(self.files.read, hits[0]["path"]))
        da, db = docs
        diffs = _number_diffs(da["text"], db["text"])
        q = a.get("focus") or ""
        sys_p = ("두 문서 발췌만 근거로 공통점과 차이점을 한국어 해요체 3~5문장으로 쓴다. 인사·자기소개·'비교해 드리겠습니다' 같은 머리말 없이 바로 내용부터. "
                 "문서에 없는 내용은 만들지 않는다. 숫자는 문서 그대로. 목록·이모지 없이.")
        src = f"[문서 A: {da['name']}]\n{da['text'][:1500]}\n\n[문서 B: {db['name']}]\n{db['text'][:1500]}"
        if diffs:
            src += "\n\n[규칙으로 찾은 숫자 차이]\n" + "\n".join(diffs[:8])
        out, where = await self.llm(sys_p, src, f"할 일: 두 문서를 비교하라. {('관점: ' + q) if q else ''}",
                                    any(s.cap == "cloud.documents" for s in (job.steps if job else [])), limit_local=3200)
        if not out:
            out = ("AI 없이 비교했어요. " + ("숫자가 다른 항목: " + "; ".join(diffs[:5]) if diffs else "숫자로 드러나는 차이는 찾지 못했어요") + ".")
            where = "규칙 비교"
        from ..dialog.brain import drop_garbled, to_haeyo
        out = to_haeyo(drop_garbled(" ".join(x.strip() for x in out.splitlines() if x.strip())))
        out = re.sub(r"[^.!?]*(저는|나는)[^.!?]{0,20}이브[^.!?]*[.!?]\s*", "", out)       # 지시문 '너는 … 이브다'를 따라 한 자기소개 제거(실측)
        out = re.sub(r"[^.!?]*(안녕하세요|이브다?입니다|(비교|정리|설명)해\s*드리겠습니다|(비교|정리)해\s*드릴게요)[^.!?]*[.!?]\s*", "", out)   # 인사·머리말(v0.12 실측)
        out = re.sub(r"[#*]+\s*", "", out)
        out = out.replace("문서 A", da["name"].rsplit(".", 1)[0]).replace("문서 B", db["name"].rsplit(".", 1)[0])
        if diffs and where != "규칙 비교":
            out += " 숫자로 보면 " + ", ".join(diffs[:4]) + "예요."         # 규칙으로 확인한 숫자 차이는 그대로
        out = re.sub(r"(?<![가-힣A-Za-z])B(?=(는|와|의|에서|가|에|보다)\b)", db["name"].rsplit(".", 1)[0], out)
        out = re.sub(r"(?<![가-힣A-Za-z])A(?=(는|와|의|에서|가|에|보다)\b)", da["name"].rsplit(".", 1)[0], out)
        ctx["final"] = f"{da['name']}와 {db['name']} 비교예요. {out}"
        self.last_doc = db
        self.last_summary = f"[비교: {da['name']} ↔ {db['name']}] {out}"
        self.last_topic = f"{da['name'].rsplit('.', 1)[0]}·{db['name'].rsplit('.', 1)[0]} 비교"[:40]
        self.last_pair = (da, db)
        self._link_memory("doc", f"{da['name']} ↔ {db['name']} 비교: {out[:200]}", db["path"], job)
        return f"비교 완료 ({where}, 숫자 차이 {len(diffs)}건)"

    def t_todo_add(self, a, ctx, job=None):
        t = self.todos.add(a["text"], a.get("due"), a.get("project"))
        when = f" 마감은 {due_text(t['due'])}로 잡았어요." if t["due"] else ""
        return f"할 일에 '{t['text']}' 추가했어요.{when}"

    def t_todo_list(self, a, ctx, job=None):
        td = self.todos.today()
        if not self.todos.list("open"):
            return "남은 할 일은 없어요."
        s = []
        if td["overdue"]:
            s.append("마감 지난 것: " + ", ".join(t["text"] for t in td["overdue"][:3]))
        if td["today"]:
            s.append("오늘: " + ", ".join(f"{t['text']}({due_text(t['due'])})" for t in td["today"][:4]))
        rest = [t for t in self.todos.list("open") if t not in td["overdue"] + td["today"]]
        if rest:
            s.append(("그 밖에 " if s else "") + ", ".join(t["text"] + (f"({due_text(t['due'])})" if t["due"] else "") for t in rest[:5]))
        n = len(td["overdue"]) + len(td["today"]) + len(rest)
        doing = [t["text"] for t in self.todos.list("doing")]
        held = self.todos.list("hold")
        tail = (f" 진행 중인 건 {', '.join(doing[:3])}이에요." if doing else "") + (f" 보류해 둔 일이 {len(held)}개 있어요." if held else "")
        return f"할 일이 {n}개 있어요. " + ". ".join(s) + "." + tail

    def t_todo_done(self, a, ctx, job=None):
        t = self.todos.find(a["text"])
        if not t:
            return f"'{a['text']}'에 해당하는 할 일을 못 찾았어요."
        self.todos.update(t["id"], status="done")
        left = len(self.todos.list("open"))
        return f"'{t['text']}' 완료로 표시했어요. 남은 할 일은 {left}개예요."

    def t_todo_status(self, a, ctx, job=None):
        t = self.todos.find(a["text"])
        if not t:
            return f"'{a['text']}'에 해당하는 할 일을 못 찾았어요."
        self.todos.update(t["id"], status=a["status"])
        label = {"hold": "보류로 돌려 뒀어요. 다시 할 때 말씀해 주세요", "doing": "진행 중으로 표시했어요",
                 "open": "다시 할 일로 돌려 뒀어요"}[a["status"]]
        return f"'{t['text']}' {label}."

    def t_brief(self, a, ctx, job=None):
        from .briefing import briefing
        return briefing(self.eve, self, morning=a.get("morning", False))

    def t_undo(self, a, ctx, job=None):
        jid = a.get("job") or next((j.id for j in sorted(self.store.jobs.values(), key=lambda j: -j.created)
                                    if j.undo and (self.dir / "undo" / f"{j.undo}.json").exists()), None)
        if not jid:
            return "되돌릴 정리 작업이 없어요."
        r = self.files.undo(jid)
        return f"파일 {r['restored']}개를 원래 자리로 돌려놨어요."

    # ================= AI 도우미 =================
    async def llm(self, system: str, source: str, task: str, allow_external: bool, limit_local: int = 1800):
        """문서 작업용 AI 호출 → (답, 어디서). 외부 AI 는 계획 단계에서 승인된 경우에만"""
        router = self.eve.ai
        for rt in router.routes(task, "doc"):
            if rt.where == "cloud" and not allow_external:
                continue
            limit = 12000 if rt.where == "cloud" else limit_local
            text = source if len(source) <= limit else _fit(source, limit)
            msg = f"{task}\n\n[자료]\n{text}"
            if rt.redact:
                from ..ai.router import redact
                msg = redact(msg)
            try:
                router.audit_send(rt, len(system) + len(msg))
                ans = await asyncio.wait_for(rt.provider.chat(system, [{"role": "user", "content": msg}]), 180)
                from ..persona import clean_voice
                ans = clean_voice(re.sub(r"<think>.*?</think>", "", ans or "", flags=re.S)).strip()
                if ans:
                    return ans, ("외부 AI" if rt.where == "cloud" else "내장 AI")
            except Exception as e:  # noqa: BLE001
                log.warning("문서 AI 실패: %s", e)
        return None, ""

    def doc_route_external(self) -> bool:
        rts = self.eve.ai.routes("문서 요약 분석", "doc")
        return bool(rts) and rts[0].where == "cloud"

    def _link_memory(self, kind, text, ref, job):
        try:
            self.eve.memory.add(kind, text, 0.55, "eve", ref=ref, project=(job.project if job else "") or None)
        except Exception as e:  # noqa: BLE001
            log.debug("업무 기억 연결 실패: %s", e)

    # ================= 계획 =================
    def plan(self, text: str) -> dict | None:
        """→ {"say": 즉시 답} | {"job": Job} | {"refuse": 이유} | None (업무 요청 아님)"""
        q = text.strip()
        parts = [p for p in SPLIT.split(q) if p.strip()] if SPLIT.search(q) else [q]
        steps: list[Step] = []
        for p in parts:
            s = self._plan_one(p.strip(), steps)
            if s is None:
                if len(parts) > 1 and steps:
                    return {"refuse": f"'{p.strip()[:30]}' 부분은 제가 할 수 있는 작업으로 바꾸지 못했어요. 그 부분만 다시 말씀해 주세요."}
                return None
            if isinstance(s, str):
                return {"say": s}
            steps += s
        if not steps:
            return None
        # 단순 조회 한 단계는 바로 답 (작업 카드 없이)
        if len(steps) == 1 and steps[0].tool in ("sys.status", "sys.programs", "todo.list", "brief", "todo.add",
                                                 "todo.done", "todo.status", "screen.window", "file.open", "app.launch", "undo"):
            return {"direct": steps[0]}
        title = _title(steps)
        job = Job(self.store.new_id(), title, q, steps)
        denied = [s for s in steps if self.eve.perms.policy(s.cap) == "deny"]
        if denied:
            from ..permissions import CAP
            c = CAP.get(denied[0].cap)
            return {"refuse": f"'{denied[0].desc}'에 필요한 권한({c.name if c else denied[0].cap})이 막혀 있어서 계획을 만들지 않았어요."}
        from ..permissions import CAP
        for st in steps:
            st.action = CAP[st.cap].action if st.cap in CAP else ""
            st.policy = self.eve.perms.policy(st.cap)
        job.needs = list(dict.fromkeys(CAP[s.cap].name for s in steps if self.eve.perms.policy(s.cap) == "ask"))
        return {"job": job}

    def _plan_one(self, p: str, prev: list[Step]):
        low = p.lower()
        if UNDO.search(p):
            return [Step("undo", {}, "최근 폴더 정리 되돌리기", "file.organize", "옮긴 파일을 원래 자리로")]
        if BRIEF.search(p) and not TODO_ADD.search(p):
            return [Step("brief", {"morning": bool(re.search(r"(좋은\s*아침|출근|굿모닝)", p))}, "오늘 브리핑", "memory.read",
                         "할 일·일정·미완료 작업 요약")]
        if TODO_LIST.search(p) and not TODO_ADD.search(p):
            return [Step("todo.list", {}, "할 일 목록", "memory.read", "남은 할 일")]
        ms = TODO_STATE.search(p)
        if ms and not re.search(r"(찾아|요약|정리해|비교)", p):
            state = "hold" if ms.group(1) else ("doing" if ms.group(2) else "open")
            body = re.sub(r"\s*(은|는|을|를|도)?\s*(" + TODO_STATE.pattern + r")\S*.*$", "", p).strip()
            body = re.sub(r"^(그|이|저)\s*", "", body).strip()
            if len(body) >= 2 and self.todos.find(body):
                label = {"hold": "보류", "doing": "진행 중", "open": "다시 할 일"}[state]
                return [Step("todo.status", {"text": body, "status": state}, f"할 일 상태: {body} → {label}", "todo.write", "상태 표시")]
        if TODO_DONE.search(p) and not re.search(r"(찾아|요약|정리해)", p):
            body = re.sub(r"(할\s*일|투두|은|는|을|를|다|이제|방금|오늘)?\s*(끝냈|끝났|완료했|다\s*했|마쳤|처리했)\S*.*$", "", p).strip()
            body = re.sub(r"\s*(완료\s*(처리|체크)\S*.*)$", "", body).strip()
            if len(body) >= 2:
                return [Step("todo.done", {"text": body}, f"할 일 완료: {body}", "todo.write", "완료 표시")]
        if TODO_ADD.search(p):
            body = re.sub(r"(할\s*일|투두|todo|업무\s*목록)\s*(목록에|에|으로|로)?", " ", p, flags=re.I)
            body = re.sub(r"\s*(추가|넣어|등록|적어)\S*.*$", "", body)
            body = re.sub(r"\s*(으로|로|을|를)\s*$", "", body.strip())
            due = parse_due(body)
            body = re.sub(r"(오늘|내일|모레|다음\s*주|\d{1,2}\s*월\s*\d{1,2}\s*일|[월화수목금토일]요일|(오전|오후)?\s*\d{1,2}\s*시(\s*\d{1,2}\s*분|\s*반)?)"
                          r"\s*(까지|에)?", " ", body)
            body = re.sub(r"\s+", " ", body).strip(" ,.")
            if len(body) >= 2:
                return [Step("todo.add", {"text": body, "due": due, "project": self._project_of(p)}, f"할 일 추가: {body}",
                             "todo.write", "할 일 목록에 추가")]
            return "무엇을 할 일에 넣을까요?"
        if WINDOW.search(p):
            return [Step("screen.window", {}, "현재 활성 창 확인", "screen.read", "창 제목·프로그램 이름")]
        if PROGS.search(p):
            return [Step("sys.programs", {}, "실행 중인 프로그램 확인", "system.read", "주요 프로그램 목록")]
        if SYS.search(p) and not FIND.search(p):
            return [Step("sys.status", {"detail": bool(re.search(r"자세히|전체|점검", p))}, "PC 상태 확인", "system.read",
                         "CPU·메모리·저장공간·네트워크 상태 설명")]
        if ORGAN.search(p) and not DRAFT.search(p):
            m = re.search(r"([\w가-힣 .\-]+?)\s*폴더", p) or re.search(r"(바탕\s*화면|다운로드|문서)", p)
            name = (m.group(1) if m else "다운로드").strip()
            name = re.sub(r"^(내|우리|그|저)\s*", "", name)
            folder = self.files.resolve_folder(name)
            if not folder:
                return f"'{name}' 폴더를 허용된 업무 폴더 안에서 찾지 못했어요. 설정 > 업무에서 폴더를 추가할 수 있어요."
            by = "date" if re.search(r"날짜|월별|연도", p) else "type"
            moves = self.files.plan_organize(folder, by)
            moves = [m for m in moves if Path(m["src"]).parent != Path(m["dst"]).parent]
            if not moves:
                return f"{folder.name} 폴더에는 정리할 파일이 없어요 (이미 하위 폴더로 나뉘어 있어요)."
            groups: dict[str, int] = {}
            for m in moves:
                groups[m["group"]] = groups.get(m["group"], 0) + 1
            exp = ", ".join(f"{g} {n}개" for g, n in groups.items())
            return [Step("folder.organize", {"moves": moves, "folder": str(folder), "folder_name": folder.name, "by": by},
                         f"{folder.name} 폴더 {'날짜별' if by == 'date' else '종류별'} 정리 (파일 {len(moves)}개 이동)", "file.organize",
                         f"하위 폴더로 이동: {exp}. 삭제·덮어쓰기 없음, 되돌리기 가능")]
        m = re.search(r"(.+?)\s*(이랑|랑|와|과|하고|vs)\s+(.+?)\s*(을|를)?\s*(비교|차이)", p)
        if m and (DOCWORD.search(p) or re.search(r"(비교해|차이\s*(점|가)?\s*(뭐|알려|정리))", p)):
            qa, qb = _strip_query(m.group(1)), _strip_query(m.group(3))
            # v0.12: 두 대상이 문서처럼 보일 때만 문서 비교 ("카본 프롭이랑 플라스틱 프롭 차이"는 지식 질문 — 실측 오분류)
            doclike = lambda x: bool(DOCWORD.search(x) or re.search(r"(\d|결과|보고|로그|데이터|자료|시험|정산|계획|회의|\.\w{2,4}$)", x))  # noqa: E731
            vehicle = lambda x: bool(re.fullmatch(r"\s*\d{1,2}\s*(번|호)(\s*(기체|드론|기))?\s*", x))  # noqa: E731  v0.16 "1번이랑 2번 비교" = 기체 (실측 오분류)
            if qa and qb and doclike(qa) and doclike(qb) and not (vehicle(qa) and vehicle(qb)) \
                    and not re.search(r"(기체|드론|x500|탠덤|헬기)", (qa + qb).lower()):
                ext = self.doc_route_external()
                return [Step("doc.compare", {"a": qa, "b": qb, "focus": ""}, f"'{qa}'와 '{qb}' 문서 비교" + (" (외부 AI 사용)" if ext else ""),
                             "cloud.documents" if ext else "file.read", "두 문서를 찾아 읽고 공통점·차이점·숫자 차이 정리")]
        if DRAFT.search(p):
            kind = next((k for k in ("업무일지", "회의록", "보고서", "메모") if k in p.replace(" ", "")), "메모")
            if "일지" in p and kind == "메모":
                kind = "업무일지"
            topic = re.sub(r"(보고서|메모|업무\s*일지|일지|회의록|요약본|정리본)\S*\s*(을|를)?\s*(하나|한\s*장|한\s*개|좀|간단히|짧게)?\s*(초안\s*)?(작성|써|만들어|저장)\S*.*$", "", p)
            refer = re.search(r"(그|이|방금|아까|위)\s*(\S+\s*)?(내용|결과|거|것)|그걸|이걸|그거|이거|요약한", p)
            topic = re.sub(r"^(그|이|방금|아까|위)\s*(\S+\s*)?(내용|결과|거|것)\S*\s*", " ", topic)
            topic = re.sub(r"(그\s*내용|이걸로|그걸로|이걸|그걸|그거로|그거|요약한\s*걸|으로|로|를|을|좀|오늘)\s*", " ", topic).strip(" ,.") or kind
            if refer and self.last_topic and topic in (kind, ""):
                topic = self.last_topic                     # 직전 비교·요약을 가리키는 말 → 그 주제
            use_doc = bool(prev and any(s.tool in ("doc.summarize", "doc.read") for s in prev)) or bool(refer)
            steps = []
            ext = self.doc_route_external()
            fmt = (self.eve.settings.get("work") or {}).get("doc_format", "docx")
            steps.append(Step("draft.write", {"kind": kind, "topic": topic[:40], "use_doc": use_doc, "request": p},
                              f"{kind} 초안 작성·저장", "cloud.documents" if ext else "file.write",
                              f"{output_dir(self.eve.settings).name} 폴더에 새 .{fmt} 파일 (덮어쓰기 없음)"))
            if ext:
                steps[-1].desc += " (외부 AI 사용)"
            return steps
        if LAUNCH.search(p) and re.search(r"(cmd|powershell|파워\s*셸|명령\s*프롬프트|터미널|terminal|bash|레지스트리|regedit)", low):
            return "명령 프롬프트·터미널·레지스트리 편집기처럼 임의 명령을 실행할 수 있는 도구는 열지 않아요. 안전 원칙이에요."
        app = self.apps.match(p) if LAUNCH.search(p) else None
        if app and not self.apps.registry().get(app, {}).get("available") and not FIND.search(p):
            return f"이 PC에서 {app}을(를) 찾지 못했어요. 설치 위치가 다르면 설정 > 업무에서 실행 파일을 등록해 주세요."
        if app and not FIND.search(p) and not re.search(r"(파일|문서)\s*(을|를)?\s*(열어|켜)", p):
            return [Step("app.launch", {"name": app}, f"{app} 실행", "app.launch", f"{app} 창이 열림")]
        refs_prev = bool(re.search(r"(그|이|방금|찾은)\s*(파일|문서|거|것)|그걸|그거", p)) and bool(self.last_files or prev)
        docish = bool(DOCWORD.search(p)) or refs_prev
        want_sum = bool(SUMM.search(p)) and docish
        want_find = (bool(FIND.search(p)) and docish) or (want_sum and not refs_prev)
        want_open = bool(re.search(r"(파일|문서|그거|그걸)\S*\s*(열어|띄워)", p))
        if want_find or want_sum or want_open:
            steps = []
            uses_prev = refs_prev
            if want_find and not uses_prev:
                exts = set()
                for w, es in EXT_WORDS.items():
                    if w in low:
                        exts |= es
                fm = re.search(r"([\w가-힣]+)\s*폴더(에서|에|안)", p)
                query = _strip_query(re.sub(r"([\w가-힣]+)\s*폴더(에서|에|안)", " ", p))
                for w in EXT_WORDS:
                    query = re.sub(w, " ", query, flags=re.I)
                query = re.sub(r"\s+", " ", query).strip()
                if not query and not exts:
                    return "어떤 파일을 찾을지 이름이나 단어를 알려 주세요."
                steps.append(Step("file.search", {"query": query, "exts": sorted(exts), "folder": fm.group(1) if fm else ""},
                                  f"'{query or '조건'}' 파일 찾기" + (f" ({fm.group(1)} 폴더)" if fm else ""), "file.search",
                                  "허용 폴더에서 이름(없으면 내용)이 맞는 파일 목록"))
            if want_sum:
                if not steps and not uses_prev and not self.last_files:
                    return "어떤 문서를 요약할까요? 파일 이름을 말씀해 주세요."
                question = p if re.search(r"(뭐야|알려|있어|얼마|언제|누구|\?)", p) and not re.search(r"요약", p) else ""
                ext = self.doc_route_external()
                steps.append(Step("doc.read", {}, "문서 읽기", "file.read", "글자 추출 (Word·Excel·PDF·hwpx·텍스트)"))
                steps.append(Step("doc.summarize", {"question": question},
                                  "핵심 요약" + (" (외부 AI 사용)" if ext else ""), "cloud.documents" if ext else "file.read",
                                  "3~5문장 요약" + (" — 문서 내용이 외부 AI 로 전송됨" if ext else " (내장 AI)")))
            if want_open:
                steps.append(Step("file.open", {}, "파일 열기", "file.open", "기본 프로그램으로 열림"))
            return steps
        return None

    def _project_of(self, p: str) -> str | None:
        for name in (self.eve.settings.get("work") or {}).get("projects", []):
            if name and name in p:
                return name
        return None

    # ================= 대화 진입점 =================
    async def handle(self, text: str) -> str | None:
        q = text.strip()
        j = self.runner.active
        if j and j.status in ("running", "awaiting") and CANCEL.search(q):
            self.cancel(j.id)
            return "작업을 취소할게요." if j.status == "running" else "알겠어요, 그 작업은 하지 않을게요."
        if STATUS.search(q) and not DRAFT.search(q):
            return self.status_text()
        un = sorted(self.store.unfinished(), key=lambda x: -x.created)
        if un and DISMISS.search(q):
            for j0 in un:
                j0.status = "dismissed"
            self.store.save()
            return "알겠어요. 남아 있던 작업은 정리해 둘게요."
        if un and RETRY.search(q):
            old = un[0]
            old.status = "retried"
            self.store.save()
            q = old.request
        try:
            r = await asyncio.to_thread(self.plan, q)
        except Exception as e:  # noqa: BLE001
            log.exception("계획 실패")
            return f"작업 계획을 세우다가 문제가 생겼어요: {e}"
        if r is None:
            return None
        if "say" in r:
            return r["say"]
        if "refuse" in r:
            return r["refuse"]
        if "direct" in r:
            return await self.run_direct(r["direct"])
        job: Job = r["job"]
        if self.runner.active and self.runner.active.status == "running":
            return f"지금 '{self.runner.active.title}' 작업을 하고 있어요. 끝나면 이어서 할게요. 급하면 '작업 취소'라고 말씀해 주세요."
        self.store.jobs[job.id] = job
        if job.needs:
            job.status = "awaiting"
            self.runner.active = job
            self.store.log(job, "awaiting")
            self.store.save()
            await self._notify(job.to_dict())
            steps = " → ".join(s.desc for s in job.steps)
            return (f"이렇게 진행할게요: {steps}. {', '.join(job.needs)} 권한이 필요해서 승인을 기다릴게요. "
                    "화면의 '실행'을 누르시거나 '진행해'라고 말씀해 주세요.")
        await self.runner.start(job)
        if len(job.steps) == 1:
            return {"file.search": "찾아볼게요.", "doc.read": "읽어 볼게요."}.get(job.steps[0].tool, f"{job.title} 할게요.")
        return f"{job.title} 순서로 진행할게요."

    async def run_direct(self, st: Step) -> str:
        res = self.eve.perms.request(st.cap, {k: v for k, v in st.args.items()}, st.desc, lambda: "ok")
        if res["status"] == "denied":
            return f"그 작업은 권한 설정에서 막혀 있어요. {res.get('reason', '')}".strip()
        if res["status"] == "pending":
            # 승인 후 실행되도록 perms 의 대기 항목을 실제 실행으로 바꿈
            pid = res["id"]
            fn = self._tools()[st.tool]
            self.eve.perms.pending[pid]["run"] = lambda: fn(st.args, {}, None)
            return f"'{st.desc}'은(는) 승인이 필요해요. 화면의 승인 카드를 누르시거나 '승인'이라고 말씀해 주세요."
        fn = self._tools()[st.tool]
        try:
            r = fn(st.args, {}, None)
            if asyncio.iscoroutine(r):
                r = await r
            return str(r)
        except Exception as e:  # noqa: BLE001
            return f"처리하지 못했어요: {e}"

    def awaiting(self) -> Job | None:
        j = self.runner.active
        return j if j and j.status == "awaiting" else None

    async def approve(self, jid: str, ok: bool) -> str:
        j = self.store.jobs.get(jid)
        if not j or j.status != "awaiting":
            return "승인할 작업이 없어요."
        for s in j.steps:
            self.eve.perms.log("approved" if ok else "rejected", s.cap, {"job": j.id, "step": s.desc}, j.title, "user")
        if not ok:
            j.status, j.ended, j.result = "rejected", time.time(), "사용자가 실행하지 않기로 함"
            self.store.log(j, "rejected")
            self.store.save()
            await self._notify(j.to_dict())
            return "알겠어요, 그 작업은 하지 않을게요."
        await self.runner.start(j)
        return f"{j.title} 시작할게요."

    def cancel(self, jid: str | None = None) -> bool:
        j = self.store.jobs.get(jid) if jid else self.runner.active
        ok = self.runner.cancel(j)
        if ok and j and j.status == "cancelled":
            asyncio.ensure_future(self._notify(j.to_dict()))
        return ok

    def status_text(self) -> str:
        j = self.runner.active
        if not j or j.status not in ("running", "awaiting"):
            un = self.store.unfinished()
            if un:
                return f"지금 진행 중인 작업은 없어요. 다만 '{un[-1].title}' 작업이 끝나지 않은 채 남아 있어요."
            return "지금 진행 중인 작업은 없어요."
        if j.status == "awaiting":
            return f"'{j.title}'은(는) 승인을 기다리고 있어요."
        done = sum(1 for s in j.steps if s.status == "done")
        cur = j.steps[j.cur].desc if 0 <= j.cur < len(j.steps) else ""
        return f"'{j.title}' {len(j.steps)}단계 중 {done}단계 끝났고, 지금은 {cur} 중이에요."

    # ================= 알림 =================
    async def _notify(self, jd: dict):
        await self.eve.broadcast({"type": "job", "data": jd})

    async def _report(self, job: Job, text: str):
        lvl = "info" if job.status in ("done", "cancelled") else "caution"
        # v0.17 실제 작업 결과를 사용자 말·이브 판단과 따로 기억 (출처 'result') — "그 비교 어떻게 됐지?"에 실제 결과로
        try:
            st = {"done": "완료", "failed": "실패", "cancelled": "취소", "interrupted": "중단"}.get(job.status)
            if st and self.eve.perms.policy("memory.write") != "deny":
                from ..timefmt import kt
                body = re.sub(r"\s+", " ", text or "")[:140]
                self.eve.memory.add("work", f"[작업 결과] {kt('%m/%d %H:%M')} '{job.title}' {st}: {body}",
                                    0.5, "result", key=f"job:{job.id}", confidence=1.0)
        except Exception as e:  # noqa: BLE001
            log.debug("작업 결과 기억 실패: %s", e)
        await self.eve.job_report(job, text, lvl)

    def start(self):
        if (self.eve.settings.get("work") or {}).get("sysmon", True):
            self.sys.start()

    def stop(self):
        self.sys.stop()


def _number_diffs(a: str, b: str) -> list[str]:
    """'항목 숫자단위' 짝을 두 문서에서 찾아 같은 항목인데 숫자가 다른 것 (예: '비행 14회' vs '비행 16회')"""
    pat = re.compile(r"([가-힣A-Za-z]{2,10})\s*[:은는이가]?\s*(?:총\s*)?(\d[\d,.]*)\s*(회|%|분|초|kg|m/s|km|m|원|명|대|개|건|시간|일)")

    def grab(t):
        d = {}
        for k, n, u in pat.findall(t):
            d.setdefault((k, u), n)
        return d
    da, db = grab(a), grab(b)
    return [f"{k} {da[(k, u)]}{u} → {db[(k, u)]}{u}" for (k, u) in da if (k, u) in db and da[(k, u)] != db[(k, u)]]


def _fit(text: str, limit: int) -> str:
    """긴 문서는 앞부분 + 핵심 문장으로 줄여 AI 에 전달 (작은 모델의 문맥 한도)"""
    head = text[: limit // 2]
    rest = extractive_summary(text[limit // 2:], 12)
    return (head + "\n…(중략)…\n" + rest)[:limit]


def _title(steps: list[Step]) -> str:
    names = {"doc.compare": "문서 비교", "file.search": "파일 찾기", "doc.read": "문서 읽기", "doc.summarize": "문서 요약", "folder.organize": "폴더 정리",
             "draft.write": "초안 작성", "file.open": "파일 열기", "app.launch": "프로그램 실행", "todo.add": "할 일 추가"}
    seq = list(dict.fromkeys(names.get(s.tool, s.desc) for s in steps if s.tool != "doc.read"))
    return " → ".join(seq[:4]) or steps[0].desc
