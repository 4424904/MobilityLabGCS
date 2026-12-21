"""EVE 대화 두뇌 v0.4 — 정체성·기억·상황 판단 + 내장 AI 스트리밍.

처리 순서
 1) 안전: 기체 제어 요청은 AI 와 무관하게 먼저 거절하고 권한 기록(vehicle.command → 잠김)에 남김
 2) 대기 중인 질문의 대답(네/아니요), 승인 요청에 대한 음성 승인
 3) EVE 자체 기능: 시험 시나리오, 기억(저장·조회·삭제), 리마인더, 시스템 상태, 비교, 비행 판단
 4) AI(내장 llama.cpp 또는 동의된 외부 AI)가 문맥을 이해해 답함 — 정체성·말투·관련 기억·상황 분석·데이터 전달.
    외부 AI 로 보낼 때는 '개인정보' 설정에서 허용한 항목만 넣습니다. 답은 글자 단위로 흘려보내(스트리밍)
    문장이 완성되는 대로 바로 말합니다.
 5) AI 가 없거나 실패하면 내장 대화(규칙)로 답함 — 표현을 바꿔 가며, 데이터 기반 판단 포함
기억은 매 턴 자동 추출(규칙 + AI 가 있으면 AI 추출)하고, 질문과 관련된 기억만 검색해 씁니다.
"""
from __future__ import annotations

import asyncio
from pathlib import Path
import os
import datetime as dt
import json
import logging
import random
import re
import time
from dataclasses import dataclass, field

from ..ai.router import redact
from ..llm.providers import LLMError
from ..memory import KINDS, TIERS, extract, grounded, parse_correction, parse_reminder, similarity, time_scope
from ..mind.adapt import Adapter
from ..mind.awareness import Awareness
from ..mind.humor import HumorPlanner
from ..mind.mood import plan as turn_plan
from ..mind.mood import read_turn
from ..mind.register import Register, plan_line
from ..mind.threads import Threads
from ..mind.threads import dump as dump_threads
from ..mind.threads import load as load_threads
from ..mind.register import analyze as read_register
from ..mind.context import READ_TAG, READ_TAG_INSTRUCTION, eve_actually_joked, parse_read, reconcile
from ..mind.taste import Taste
from ..mind.plans import Plans
from ..mind.variety import tidy as tidy_variety
from ..cog.gaps import assess as assess_gaps, core_reply as gap_core_reply
from ..cog.risk import RiskJudge, fact_for as risk_fact, say_for as risk_say
from ..cog.frame import read_frame, Frame
from ..mind.initiative import Initiative
from ..mind.intents import split as split_intents
from ..persona import CHARACTER, EXAMPLES, STYLE_RULES, Phrases, clean_voice, relationship, style_for, time_greeting_key
from ..situation import assess, when
from ..telemetry.simulator import SCENARIOS
from ..timefmt import kt
from ..paths import user_dir

log = logging.getLogger("eve.brain")


def _when_label(due: float, now: float | None = None) -> str:
    """v0.15 알림 시각을 날짜까지 분명히 — '내일(12/19) 10시', '12/24(목) 오후 3시 30분'"""
    import datetime as _dt
    now = now or time.time()
    d, n = _dt.datetime.fromtimestamp(due), _dt.datetime.fromtimestamp(now)
    gap = (d.date() - n.date()).days
    hm = f"{d.hour}시" + (f" {d.minute}분" if d.minute else "")
    md = f"{d.month}/{d.day}"
    if gap == 0:
        return f"오늘 {hm}"
    if gap == 1:
        return f"내일({md}) {hm}"
    if gap == 2:
        return f"모레({md}) {hm}"
    return f"{md}({'월화수목금토일'[d.weekday()]}) {hm}"


def _todo_phrase(sent: str) -> str:
    """'먼저 시험 조건을 정해야 해요.' → '시험 조건을 정하기' (말로 이은 단계 → 할 일 문구)"""
    t = re.sub(r"^.*?려면\s+", "", sent.strip().rstrip(".!"))
    t = re.sub(r"^(먼저|우선|그다음(에는|엔)?|다음으로|마지막으로|끝으로|첫째|둘째|셋째)[,\s]*", "", t)
    for pat, rep in ((r"(\S*?)해야\s*(해요|합니다|하죠|돼요)$", r"\1하기"), (r"(\S*?)하세요$", r"\1하기"), (r"(\S*?)해요$", r"\1하기"),
                     (r"(\S*?)하죠$", r"\1하기"), (r"(\S+?)으세요$", r"\1기"), (r"(\S+?)세요$", r"\1기"), (r"(\S+?)죠$", r"\1기"),
                     (r"(\S+?)아야\s*해요$", r"\1기"), (r"(\S+?)어야\s*해요$", r"\1기")):
        t2 = re.sub(pat, rep, t)
        if t2 != t:
            t = t2
            break
    return t.strip(" ,.")[:60]


_CONJ = [("추가하고", "추가해 줘"), ("넣고", "넣어 줘"), ("만들고", "만들어 줘"), (r"맞춰\s*주고", "맞춰 줘"), ("맞추고", "맞춰 줘"),
         (r"알려\s*주고", "알려 줘"), ("정리하고", "정리해 줘"), ("열고", "열어 줘"), ("찾고", "찾아 줘"), ("보내고", "보내 줘"),
         ("기록하고", "기록해 줘"), ("적고", "적어 줘"), ("저장하고", "저장해 줘"), ("켜고", "켜 줘"), ("끄고", "꺼 줘")]


def _as_request(seg: str) -> str:
    """'~넣고' 처럼 이어진 지시 조각을 '~넣어 줘' 요청 형태로 (여러 지시 각각 실행용)"""
    t = seg.strip().rstrip(",")
    for a, b in _CONJ:
        if re.search(a + r"$", t):
            return re.sub(a + r"$", b, t)
    return re.sub(r"하고$", "해 줘", t) if t.endswith("하고") else t + " 해 줘"


async def _first_within(agen, deadline: float | None):
    """스트림의 첫 조각만 제한 시간 안에 오길 기다림 (이후 조각은 제한 없음). 넘기면 slow_first 오류"""
    if not deadline:
        async for p in agen:
            yield p
        return
    it = agen.__aiter__()
    try:
        first = await asyncio.wait_for(it.__anext__(), deadline)
    except StopAsyncIteration:
        return
    except asyncio.TimeoutError:
        try:
            await agen.aclose()
        except Exception:  # noqa: BLE001
            pass
        raise LLMError(f"첫 응답이 {deadline:.0f}초 안에 오지 않아 빠른 엔진으로 넘김", "slow_first")
    yield first
    async for p in it:
        yield p


@dataclass
class Reply:
    text: str
    speech: str | None = None
    intent: str = "unknown"
    engine: str = "rules"          # rules | llm:<name> | guard
    origin: str = "NONE"
    actions: list = field(default_factory=list)
    memories_used: list = field(default_factory=list)
    route: dict | None = None
    affect: str = ""
    register: dict | None = None   # v0.13 이 답을 만들 때 읽은 말의 결 (화면·시험 기록용)

    def to_dict(self):
        return {"text": self.text, "speech": self.speech or self.text, "intent": self.intent, "engine": self.engine,
                "origin": self.origin, "actions": self.actions, "memories_used": self.memories_used,
                "route": self.route, "affect": self.affect, "register": self.register}


LEAK = re.compile(r"(EVE\s*(규칙\s*)?계산|반드시\s*이\s*결론|이번\s*답\s*방식|상황\s*메모|계산\s*결론)")
EPISTEMIC = ("[사실·추론 구분] 데이터·기억으로 확인되는 것은 단정적으로, 추론은 '~로 보입니다/~일 가능성이 높습니다', "
             "확인할 수 없는 것은 '확실하지 않지만' 또는 '모르겠습니다'라고 말한다. 모르는 수치를 지어내지 않는다.")
# v0.11: 기간 회상은 '그때 무슨 일/얘기/결정이 있었는지' 묻는 말에만 ("오늘 춥더라", "어제 말한 GPS 문제"는 회상 질문이 아님)
RECALL_Q = re.compile(r"((뭐|무슨|어떤|뭘|무엇을?)\s*(얘기|말|대화|이야기|일|했|하기로|정했|결정)|(얘기|말|대화|이야기)\s*(했|나눴)\S*\s*(지|더라|었|던|나|어|\?)"
                      r"|기억\s*(나|해|하니|하냐|하지)|했었|했더라|하기로\s*했\S*\s*(지|더라|나|어|\?)|뭐\s*했(지|더라|나|어|냐))")
def terms_overlap(th, q: str) -> bool:
    """'어제 열화상 얘기 어디까지 했더라?'처럼 특정 이야기를 가리키면 업무 이어가기 대신 그 대화 갈래로"""
    from ..mind.threads import RETURN_CUE, terms
    qt = terms(RETURN_CUE.sub(" ", q))
    return any(qt & t.terms for t in th.items)


def _mem_plain(t: str) -> str:
    """기억 한 줄을 말로 전할 형태로: 태그·'사용자:' 접두 제거, 말한 날은 괄호로"""
    t = re.sub(r"[*#`]+", "", t.strip())
    t = re.sub(r"^\[[^\]]+\]\s*", "", t)
    t = re.sub(r"^(요약|정리)\s*[:：]\s*", "", t)
    t = re.sub(r"\s*\n+\s*", " ", t)
    t = re.sub(r"^사용자:\s*", "", t)
    t = re.sub(r"^(이브\S*\s*)?(안녕\S*|하이|굿모닝|좋은\s*아침)[.!,~\s]*", "", t)
    t = re.sub(r"\s*→\s*이브:.*$", "", t)
    return t.replace("(말한 날: ", "(").rstrip(". ")


_FAREWELL = re.compile(r"(오늘은\s*(이만|여기까지)|필요하면\s*부르|내일\s*보자|들어가세요|수고했)")


def _period_pick(rows: list, n: int = 4) -> list:
    """기간 회상: 결정·일정·업무·기술 문제 먼저, 인사·작별만 남은 요약은 뺌"""
    rows = [r for r in rows if not (r.get("kind") == "summary" and (_FAREWELL.search(r["text"]) or len(r["text"]) < 25))] or rows
    return sorted(rows, key=lambda r: (not re.match(r"\[(결정|일정|업무|기술 문제)", r["text"]), r.get("kind") == "summary",
                                       -(r.get("importance") or 0)))[:n]


CONTROL_VERBS = (r"((이륙|착륙|복귀|귀환|정지|호버링|회피|시동|rtl|arm|disarm|takeoff|land)\s*(을|를)?\s*"
                 r"(해|시켜|하라|하세요|해라|걸어|꺼|켜|진행|실행|명령|시작|하자)"
                 r"|멈춰|띄워|날려|착륙시|이륙시|돌려보내|모드\s*(를|을)?\s*(바꿔|변경|전환)"
                 r"|(고도|속도).{0,4}(올려|내려|높여|낮춰)|미션\s*(을|를)?\s*(시작|업로드|전송|올려))")
SC_WORDS = [("꺼", "off"), ("끄", "off"), ("없애", "off"), ("지상", "ground"), ("대기", "ground"), ("멈춰", "ground"),
            ("세워", "ground"), ("배터리", "low_battery"), ("gps", "gps_degraded"), ("지피에스", "gps_degraded"),
            ("위성", "gps_degraded"), ("통신", "link_loss"), ("두절", "link_loss"), ("링크", "link_loss"),
            ("강풍", "high_wind"), ("바람", "high_wind"), ("근접", "multi"), ("충돌", "multi"),
            ("다중", "multi"), ("전과정", "flight_cycle"), ("전 과정", "flight_cycle"), ("착륙까지", "flight_cycle"),
            ("정상", "normal"), ("기본", "normal")]
KO_NUM = {"일": 1, "이": 2, "삼": 3, "사": 4, "한": 1, "두": 2, "세": 3, "네": 4}
PLAN_REQ = re.compile(r"(뭐부터\s*(해야|하지|할까|하면)|어떻게\s*(준비|진행)|(준비|진행|대비|마무리)\S*\s*.{0,8}(순서|단계|계획|뭐가\s*필요|뭘\s*해야|어떻게\s*해야)|"
                      r"단계별로|순서대로\s*(정리|알려|짜)|계획\s*(좀\s*)?(세워|짜)|체크리스트\s*(만들어|짜|정리))")
def is_plan_request(q: str) -> bool:
    """단계 계획을 청하는 말인가 — '오리건 실증 준비 뭐부터 해야 돼?'는 계획, 대상 없는 '뭐부터 할까?'는 지금 할 일 우선순위(v0.10 기능)"""
    m = PLAN_REQ.search(q)
    if not m:
        return False
    if re.search(r"(준비|진행|대비|마무리|단계별|순서대로|계획|체크리스트)", q):
        before = q[:m.start()] if "뭐부터" in m.group(0) else q
        topic = re.sub(r"(오늘|이제|지금|그럼|그러면|우리|일단|먼저|나|내가|저|제가|할\s*일|일|은|는|이|가|을|를|\s)+", "", before)
        return len(topic) >= 2 or "뭐부터" not in m.group(0)
    return False


YES = re.compile(r"^(응|네|예|그래|좋아|부탁해|해\s*줘|승인|그렇게\s*해|오케이|ok|웅|어\s*그래|저장해|지워)", re.I)
NO = re.compile(r"^(아니|아뇨|됐어|괜찮아|하지\s*마|거부|취소|안\s*해|필요\s*없)", re.I)
KNOW_Q = re.compile(r"(어떻게|왜|기준|보관|설정|파라미터|몇\s*(볼트|v|미터|도|퍼|%)|좋아\?|나아|낫|해도\s*(돼|될까)|원인|방법|권장|얼마나|주의|점검|확인할\s*것|차이)", re.I)
CONTINUE_WORK = re.compile(r"(어제|지난번|전에)\s*(하던|했던|한)\s*(거|것|일|작업).{0,6}(이어|계속|뭐|어디)|어디까지\s*했|이어서\s*하자")
NON_WORK_KINDS = {"joke", "joke_request", "nonsense", "tease", "irony", "exaggeration", "banter_reply", "emotional", "small_talk", "retract",
                  "challenge", "boast", "about_us", "light_choice", "feedback_eve", "experience"}   # v0.14 문맥형 결 추가
# v0.14 '지시처럼 생겼지만 지시가 아닌' 말 — 작업 수행(문서 작성 등)·기록 확인 경로로 보내지 않음
NOT_INSTRUCTION = {"challenge", "boast", "tease", "joke", "joke_request", "nonsense", "irony", "about_us", "light_choice", "feedback_eve",
                   "banter_reply", "exaggeration"}
WORK_CLAIM = re.compile(r"(파일|문서|할\s*일|폴더|보고서|초안|프로그램|일정|메모).{0,14}(추가했|저장했|작성했|정리했|옮겼|열었|실행했|등록했|"
                        r"진행할게요|추가할게요|저장할게요|작성할게요|정리할게요|등록할게요|열어\s*드릴게요)")
JOB_YES = re.compile(r"^(응|네|예|그래|좋아|진행|실행|승인|시작|해\s*줘|그렇게\s*해|오케이|ok|웅)", re.I)
JOB_NO = re.compile(r"^(아니|아뇨|됐어|하지\s*마|거부|취소|안\s*해|필요\s*없|그만|중지)", re.I)
TAG = re.compile(r"\[\[(기억|알림)\s*[:：]\s*(.+?)\]\]")
CONTINUE = re.compile(r"^(계속|이어서|하던\s*(말|얘기)|아까.{0,6}(말|얘기|하던)|마저|그래서\s*\??$|계속\s*해)")


PAST_NARRATIVE = re.compile(r"(었|았|였|렸|했|뤘|됐|왔|갔|났)(어|다|고|는데|거든|음|지)?\s*(진짜|정말)?\s*[.!~ㅋㅎ]*$")


class TagFilter:
    """스트리밍 중 [[기억:..]] 같은 출력 도구 태그와 마크다운 기호를 화면·음성에서 숨김"""

    def __init__(self):
        self.buf = ""

    def feed(self, s: str) -> str:
        self.buf += s
        out = ""
        while self.buf:
            i = self.buf.find("[[")
            if i < 0:
                if self.buf.endswith("["):
                    out, self.buf = out + self.buf[:-1], "["
                else:
                    out, self.buf = out + self.buf, ""
                break
            out += self.buf[:i]
            j = self.buf.find("]]", i)
            if j < 0:
                self.buf = self.buf[i:]
                if len(self.buf) > 300:          # 닫히지 않는 괄호는 그냥 흘려보냄
                    out, self.buf = out + self.buf, ""
                break
            self.buf = self.buf[j + 2:]
        return re.sub(r"[*#`]+", "", out)

    def flush(self) -> str:
        r = "" if self.buf.startswith("[[") else self.buf
        self.buf = ""
        return re.sub(r"[*#`]+", "", r)


class Brain:
    def __init__(self, eve, router):
        self.eve = eve
        self.hub, self.rules, self.sim = eve.hub, eve.rules, eve.sim
        self.memory, self.situation, self.perms, self.settings = eve.memory, eve.situation, eve.perms, eve.settings
        self.router = router
        self.interrupted: dict | None = None     # 말하다 끊긴 답 {q, said, rest, t}
        self.last_engine = "rules"
        self.short: list[dict] = []          # 단기 기억 (최근 대화)
        self.pending_q: dict | None = None   # EVE 가 던진 네/아니요 질문
        self.phrases = Phrases()
        self.session_topics: list[str] = []
        self.session_started = time.time()
        self.last_user_t = 0.0
        # v0.7 지능 계층
        self.adapter = Adapter(self.memory)          # 대화 방식 학습
        self.aware = Awareness()                     # 상황 인식·변화 감지
        self.turn_read = read_turn("")               # 이번 발화 읽기 결과
        self.reg = Register()                        # v0.13 이번 말의 결(농담·장난·반어·과장·헛소리·감정·지시·사실)
        self.humor = HumorPlanner(self.memory)       # v0.13 이브가 먼저 거는 장난 — 때·빈도만 정하고 말은 AI 가
        self._eve_joked = False                      # 이브의 바로 앞 답이 장난(재치)이었나
        self._turn_saved: list[int] = []             # 이번 턴에 저장한 기억 id — "농담이야"면 되돌림
        self._prev_saved: list[int] = []
        self._saved_by_q: dict[str, list[int]] = {}  # 사용자 말 → 그 말로 저장한 기억 id (배경 추출 포함)
        self._retracted: set[str] = set()            # "농담이야"로 철회된 사용자 말
        self.threads = Threads()                     # v0.13 대화 갈래 — "아까 그 얘기"로 돌아가기
        self._kind_of: dict[str, str] = {}           # 사용자 말 → 말의 결 (세션 요약에서 농담을 사실로 요약하지 않게)
        # v0.14 하이브리드 문맥·관계 연속성
        self._model_read = None                      # AI 자기 판독 [[결: …]] (이번 턴)
        self._read_notes: list[str] = []             # 규칙 추정과 AI 판독을 합친 기록 (화면 진단용)
        self._eve_invited = False                    # 이번 턴에 '먼저 장난을 걸어도 된다'고 허용했나 (실제 농담 여부와 별개)
        self._slip_t = 0.0                           # 이브가 최근 헛디딘 시각(정정받음·검증에서 크게 걸러짐)
        self._prev_kind = ""
        self.taste = Taste(self.memory)              # 가벼운 선택에서 일관된 이브의 선택
        self.plans = Plans(self.memory)              # 계획 → 결과 연결, 후속 질문
        self.initiative = Initiative(self.memory, eve.settings)   # 먼저 건네는 말의 빈도·반응 학습
        self._plan_hit = None
        self._followup_asked = None                  # 이번 대화에서 물어본 계획 (다음 사용자 말을 그 결과로 연결)
        self.gaps = None
        self.risk = RiskJudge()                      # v0.16 위험한 제안에 대한 판단 (밀어붙여도 근거가 같으면 유지)
        self._choice = None
        self._pending_field = None                   # 방금 물어본 사용자 정보(직책 등) — 다음 말이 그 답일 수 있음
        try:
            load_threads(self.threads, self.memory.meta_get("threads", "[]"))
        except Exception:  # noqa: BLE001
            pass
        self.changes: list[str] = []                 # 지난 대화 이후 변화
        self.facts: str = ""                         # 이번 질문에 대한 EVE 계산 결과(판단 근거)
        self.facts_reply: Reply | None = None        # AI 가 실패하면 쓸 계산 결과 답
        self.period: tuple | None = None             # '어제·지난주' 기간 회상
        self.hist_anchor = 0
        self.cur_q = ""
        self.guard_corpus = ""
        self.last_intent = ""
        # v0.9 통합 인지 구조 (자기 모델·감정 상태·관계·판단·성찰·목표·대화 맥락)
        from ..cog import Cognition
        self.cog = Cognition(eve, self)

    @property
    def name(self):
        return self.settings.get("general", "assistant_name") or "이브"

    # ---------- 호칭 ----------
    def address(self) -> str:
        g = self.settings.get("general")
        name = (g.get("user_name") or "").strip()
        hon = (g.get("honorific") or "").strip()
        if not name:
            p = self.memory.profile()
            name = (p.get("name") or "").replace("사용자 이름:", "").strip()
        if name and hon and hon != "운용자님":     # 기본 호칭('운용자님')은 이름이 생기면 '○○님'으로
            return f"{name} {hon}"
        return name + "님" if name else (hon or "운용자님")

    @property
    def llm_ok(self) -> bool:
        return self.router.any_ready()

    @property
    def llm_status(self) -> str:
        e = self.router.engine
        return e.detail if e.ready() else (self.router.cloud_status or e.detail)

    async def refresh_llm(self):
        await self.router.refresh()
        return self.llm_ok, self.llm_status

    async def prime_local(self, provider=None):
        """내장 AI 가 준비되면 대화용 문맥(정체성·규칙·사용자 정보)을 미리 계산해 둠 (v0.15: 빠른 보조 엔진도)"""
        prov = provider or self.router.local
        try:
            snap = self.hub.snapshot()
            sc = {k: True for k in ("telemetry", "memory", "profile", "situation", "history")}

            class _R:                      # 내장 AI 경로와 같은 문맥(짧은/긴)을 미리 계산
                provider = prov
            sp = self._system_prompt_compact(snap, sc) if self._lean_for(_R) else self._system_prompt(snap, [])
            sec = await prov.prime(sp)
            if sec is not None:
                log.info("내장 AI 문맥 예열 %.1f초", sec)
        except Exception as e:  # noqa: BLE001
            log.debug("예열 실패: %s", e)

    # ---------- 끊긴 답 ----------
    def mark_interrupted(self, q: str, said: str, full: str, complete: bool = True):
        """complete=False: 답을 만드는 도중 끊김(뒷부분은 아직 없음)"""
        norm = lambda x: re.sub(r"\s+", "", x)       # noqa: E731
        if said and norm(full).startswith(norm(said)):
            # 띄어쓰기 차이를 무시하고 들린 부분 이후를 찾음
            k, n = 0, len(norm(said))
            for i, ch in enumerate(full):
                if not ch.isspace():
                    k += 1
                if k >= n:
                    rest = full[i + 1:].strip()
                    break
            else:
                rest = ""
        else:
            rest = full if not said else full[len(said):].strip()
        if not full or (complete and len(rest) <= 4):
            return
        self.interrupted = {"q": q, "said": said, "rest": rest, "full": full, "t": time.time(), "complete": complete}
        heard = (said + " …(사용자가 말을 끊음)").strip()
        if complete:
            # 대화 기록에는 실제로 들린 부분만 남김 (모델이 '이미 다 말했다'고 착각하지 않게)
            for m in reversed(self.short):
                if m["role"] == "assistant" and m["content"] == full:
                    m["content"] = heard
                    break
        else:
            self.short += [{"role": "user", "content": q}, {"role": "assistant", "content": heard}]
            self._trim_short()

    def _resume(self, q: str, origin: str) -> Reply | None:
        it = self.interrupted
        if not it or time.time() - it["t"] > 600:
            self.interrupted = None
            return None
        if CONTINUE.match(q.strip()) and it.get("complete", True):
            self.interrupted = None
            return Reply(it["rest"], intent="resume", engine=self.last_engine, origin=origin)
        return None

    # ================================================================
    async def ask(self, text: str, source: str = "text", on_delta=None) -> Reply:
        """v0.18 독립된 요청이 여러 개면(질문 + 지시, 서로 다른 질문) 각각 처리하고 답을 이어 붙임.
        말의 높이(존댓말/허락된 반말)는 마지막에 한 번 맞춤"""
        r = await self._ask_core(text, source, on_delta)
        if r and r.text and r.engine != "guard":
            # 같은 문장이 연달아 반복되면 한 번만 (5차 실측: E4B "즉시 복귀 또는 착륙 판단이 필요해요. 즉시 복귀 또는 착륙 판단을 내려야 해요.")
            sents = re.split(r"(?<=[.!?])\s+", r.text.strip())
            keep = []
            for x in sents:
                k_ = re.sub(r"[\s.!?,]", "", x)
                p_ = re.sub(r"[\s.!?,]", "", keep[-1]) if keep else ""
                if len(k_) >= 8 and p_ and re.findall(r"\d+", k_) == re.findall(r"\d+", p_) and \
                        __import__("difflib").SequenceMatcher(None, k_, p_).ratio() >= 0.7:
                    continue
                keep.append(x)
            if len(keep) < len(sents):
                r.text = " ".join(keep)
                if self.short and self.short[-1]["role"] == "assistant":
                    self.short[-1]["content"] = r.text
        if self.casual() and r and r.text and r.engine != "guard":
            from ..mind.speech import to_banmal
            r.text = to_banmal(r.text)
            if r.speech:
                r.speech = to_banmal(r.speech)
            if self.short and self.short[-1]["role"] == "assistant":
                self.short[-1]["content"] = r.text
        return r

    def casual(self) -> bool:
        """사용자가 반말을 허락했고(설정·대화로) 지금이 비상 상황이 아님 — 존댓말이 기본"""
        try:
            st = self.adapter.state()
        except Exception:  # noqa: BLE001
            return False
        return bool(st.get("banmal")) and getattr(self, "_sit_mode", "") != "emergency"

    def _set_banmal(self, on: bool):
        st = self.adapter.state()
        st["banmal"] = bool(on)
        st["log"].append({"t": time.time(), "k": "banmal", "d": 1 if on else -1, "why": "반말 허락" if on else "존댓말로"})
        self.adapter._save(st)

    async def _ask_core(self, text: str, source: str = "text", on_delta=None) -> Reply:
        from ..mind.speech import wants_change
        wc = wants_change(text)
        if wc is not None:
            self._set_banmal(wc)
            from ..mind.speech import ALLOW as _AL, DENY as _DN
            m_ = (_DN.search(text) if wc is False else _AL.search(text))
            rest = (text[:m_.start()] + " " + text[m_.end():]) if m_ else text
            rest = re.sub(r"^\s*(해도\s*(돼|된다|괜찮아?)|하자|해\s*줘|해|줘|요)[\s.,!~]*", "", rest.strip()).strip(" ,.!~")
            for _ in range(4):
                rest = re.sub(r"^(이제부터|이제|앞으로는?|지금부터|오늘부터|그냥|우리|너|이브야?|야|저기|음|아|좀|그럼)[\s,.!~]*", "", rest).strip(" ,.!~")
            FILL = {"다시", "줘", "좀", "부탁해", "부탁할게", "부탁", "해줘", "해", "요", "제발", "꼭", "앞으로", "이제", "우리", "그냥", "말", "해도", "돼"}
            if all(w in FILL for w in re.findall(r"[가-힣A-Za-z]+", rest)):
                rest = ""
            if len(rest) < 4:
                say = "좋아, 이제 편하게 말할게. 급한 상황에서도 짧게 똑같이 할게." if wc else "알겠어요. 다시 존댓말로 할게요."
                self.short += [{"role": "user", "content": text}, {"role": "assistant", "content": say}]
                return Reply(say, intent="speech_level", origin=self.hub.snapshot()["origin"])
            text = rest
        try:
            from ..mind.intents import independent_requests
            parts = independent_requests(text.strip(), last_eve=next((m["content"] for m in reversed(self.short) if m["role"] == "assistant"), ""))
        except Exception:  # noqa: BLE001
            parts = [text]
        if len(parts) < 2:
            return await self._ask_one(text, source, on_delta)
        outs = []
        for i, p in enumerate(parts):
            r = await self._ask_one(p, source, None)
            outs.append(r)
            if on_delta and r.text:
                on_delta((" " if i else "") + r.text)
        last = outs[-1]
        txt = " ".join(o.text.strip() for o in outs if o.text)
        return Reply(txt, speech=" ".join((o.speech or o.text).strip() for o in outs if o.text), intent="compound:" + "+".join(o.intent for o in outs),
                     engine=last.engine, origin=last.origin, actions=[a for o in outs for a in o.actions],
                     memories_used=[m for o in outs for m in o.memories_used], route=last.route, affect=last.affect, register=last.register)

    async def _ask_one(self, text: str, source: str = "text", on_delta=None) -> Reply:
        """on_delta(piece) 를 주면 AI 답을 만들어지는 대로 조각 단위로 넘김 (화면 표시·문장 단위 음성용)"""
        raw = text.strip()
        self.last_user_t = time.time()
        snap = self.hub.snapshot()
        origin = snap["origin"]
        self._count_turn()
        self._observe_style(raw)
        active = list(self.rules.active.values())
        # v0.9 인지 흐름 1~5: 인식(고쳐 말한 말·생략 해석) → 학습 신호 → 감정 상태 → 판단(검토) → 배운 점
        expecting = bool(self.pending_q) or bool(getattr(self.eve, "work", None) and self.eve.work.awaiting())
        read0 = read_turn(raw)
        if expecting:
            self.cog.prev["t"] = 0.0          # 이브의 질문에 대한 '아니요'를 정정으로 오해하지 않게
        sit_mode = self.situation.mode(snap, active)
        self._sit_mode = sit_mode
        turn = self.cog.begin(raw, snap, read0, sit_mode, active)
        q = turn.q
        # v0.13 말의 결 — 여러 신호를 함께 보고 농담·장난·반어·과장·헛소리·감정·지시·사실을 구분 (기억 저장·말투·길이·음성 억양에 사용)
        last_eve = next((m["content"] for m in reversed(self.short) if m["role"] == "assistant"), "")
        # v0.14 문맥 신호: 이브가 최근 헛디뎠는지 · 이 사용자의 웃음 습관 · 바로 앞 말의 결 · 이브 앞 답이 '실제로' 농담이었는지
        slipped = time.time() - self._slip_t < 900
        try:
            laugh_rate = float(json.loads(self.memory.meta_get("style", "{}") or "{}").get("laugh", 0.0))
        except (ValueError, TypeError):
            laugh_rate = 0.0
        self.reg = read_register(q, last_eve=last_eve, eve_joked=self._eve_joked, alerts=len(active),
                                 flight=sit_mode in ("flight", "emergency"), eve_slipped=slipped, laugh_rate=laugh_rate,
                                 prev_kind=self._prev_kind)
        # v0.15 복합 의도 — 말 안의 여러 의도를 구마다 읽고 역할을 나눔 (철회 + 질문, 감정 + 지시, 지시 여러 개)
        ctxa = dict(last_eve=last_eve, eve_joked=self._eve_joked, alerts=len(active), flight=sit_mode in ("flight", "emergency"),
                    eve_slipped=slipped, laugh_rate=laugh_rate, prev_kind=self._prev_kind)
        self.intents = split_intents(q, **ctxa)
        self._retract_head = 0
        if self.intents.retract:
            # "ㅋㅋ 농담이고, 다음 주 편대 비행 언제로 잡을까?" → 앞 말을 농담으로 돌려놓고(부수 처리) 나머지를 본 질문으로
            self._retract_head = self._retract_prev() + 1
            q = self.intents.main_text(q)
            turn.q = q
            self.reg = read_register(q, **ctxa)
            self.reg.signals.append("retract_head")
        elif self.intents.multi and self.intents.primary and self.intents.primary.reg.kind in ("instruction", "question", "explain", "urgent") \
                and self.reg.kind not in ("urgent", "instruction"):
            # 감정·장난이 섞여 있어도 본 요청(지시·질문)으로 처리하고, 섞인 의도는 메모로 한마디 짚게 함
            prim = self.intents.primary.reg
            prim.signals.append(f"composite:{self.reg.kind}")
            self.reg = prim
        if self.intents.multi and not self.intents.retract and self.intents.primary and len(self.intents.commands) < 2 \
                and self.intents.primary.reg.kind == "instruction" and \
                _has_object(self.intents.primary.text) and \
                all(p.reg.kind not in ("instruction", "question", "explain", "urgent") for p in self.intents.asides()):
            # v0.15 "아 오늘 메일 폭탄이다. 내일 10시에 회의 알림 맞춰 줘" → 지시 부분만 실행 대상으로 (감정 문장이 알림 내용에 섞이지 않게)
            q = self.intents.primary.text
            self.reg = self.intents.primary.reg
            self.reg.signals.append("composite:instruction_only")
        # v0.17 말의 틀: 누가(사용자·이브·기체)·하려는지/안 하려는지·주제 전환 — 다른 판단들이 함께 씀
        self.frame = read_frame(q)
        self._self_ctrl = False
        self._no_vehicle = self.frame.subject == "user" and self.frame.person_state
        st0 = getattr(turn, "stance", None)
        if st0 is not None and st0.disagree and self._no_vehicle:
            # v0.17 "오늘 내 멘탈 배터리 5% 남았다" — 사람 이야기를 기체 데이터와 대조해 반박하지 않음 (세트 H2 실측)
            for c in st0.checks:
                c["verdict"] = "unknown"
            st0.disagree = False
        if st0 is not None and st0.disagree and self.frame.stance in ("refrain", "done"):
            # v0.17 "바람 세서 오늘 비행은 접자" — 보수적인 결정에 '데이터는 괜찮다'며 반박하지 않음(세트 H 실측). 데이터는 참고 한 줄로
            bad = [c for c in st0.checks if c.get("verdict") == "disagree"]
            st0.disagree = False
            for c in bad:
                c["verdict"] = "unknown"
            st0.notes.append("사용자가 보수적으로(하지 않기로·쉬기로) 결정했다. 결정을 존중하고 반박하지 말 것. "
                             + (f"참고로 이브 데이터는 {bad[0]['data']}이지만 현장 판단이 우선이라고 한 줄만." if bad else ""))
            self._respect_refrain = bad[0]["data"] if bad else ""
        else:
            self._respect_refrain = None
        if self.frame.shift and self.frame.core and self.frame.core != q:
            q = self.frame.core                       # "배터리 얘기 말고 다른 거, 내일 회의 몇 시였지?" → 뒷말이 본 질문
            turn.q = q
            self.reg = read_register(q, **ctxa)
        self._model_read, self._read_notes, self._eve_invited = None, [], False
        self._plan_hit, self._choice, self._is_plan = None, None, False
        reaction = self.initiative.on_user(raw)
        if reaction:
            self.reg.signals.append(f"initiative:{reaction}")
        if self.reg.literal and self.perms.policy("memory.read") == "allow":
            fu = self._followup_asked
            self._plan_hit = self.plans.match_outcome(q, self.reg.kind == "experience",
                                                      prefer=(fu or {}).get("id") if fu and time.time() - (fu.get("asked") or 0) < 3600 else None)
            if self._plan_hit is None and fu and fu.get("status") == "open" and reaction == "engaged" and \
                    re.search(r"(했|됐|끝났|성공|실패|취소|연기|미뤄|미뤘|망했|잘|별로|못)", q):
                # 이브가 물어본 계획에 대한 답이면 낱말이 안 겹쳐도 그 계획의 결과로 ("응 잘 끝났어")
                self._plan_hit = self.plans.match_outcome(" ".join(fu["terms"]) + " " + q, True)
        self._followup_asked = None
        # v0.14 계획은 답을 만들기 전에 기록 (실측: 12B 가 시간 초과로 답을 못 하자 계획도 사라짐)
        self._early_plan = None
        if self.reg.literal and self.reg.memory == "fact" and self.perms.policy("memory.write") != "deny":
            self._early_plan = self.plans.observe_plan(q, True)
        if self.reg.kind == "light_choice":
            self._choice = self.taste.choose(q, can_write=self.perms.policy("memory.write") != "deny")
        self._place_note = ""
        if re.search(r"(근처|주변|가까운|이\s*동네|여기서)\S*\s*.{0,8}(카페|식당|맛집|가게|술집|밥집|빵집|편의점|약국)|(카페|식당|맛집|가게)\s*(하나|어디|추천|골라)", q):
            # v0.18 이브는 지도·위치 정보가 없음 — 40분 대화 실측: E4B 가 "'어반 브루'로 갈게요", "원두 품질이 괜찮다고 나와요"를 지어냄
            self._place_note = ("[이브의 한계 — 지어내지 말 것] 이브는 지도·위치·가게 정보가 없다. 실제 가게 이름·위치·평점·'데이터에 나온다'는 말을 만들지 말 것. "
                                "고른다면 종류로만(예: 조용한 동네 카페, 라떼가 무난한 곳) 고르고, 가게는 사용자가 아는 곳 중에서 정하게 할 것.")
        turn.reg = self.reg
        self.humor.observe(self.reg)
        self._eve_joked = False
        self._prev_saved, self._turn_saved = self._turn_saved, []
        # v0.7: 발화 읽기 · 지난 대화 이후 변화 · 대화 방식 피드백
        self.turn_read = read_turn(q) if q != raw else read0
        self._prev_cur_q = getattr(self, "cur_q", "") or ""
        self.cur_q = q
        self.guard_corpus = ""
        self.changes = self.aware.turn(snap, active, self.situation.analyze(snap))
        self.style_changes = self.adapter.observe(raw)
        self.facts, self.facts_reply, self.period = (getattr(self, "_place_note", "") or ""), None, None
        self.kb = []
        self._kb_contra = None
        r = self._guard(q, origin) or self._resume(q, origin)
        if r is None and turn.signals.get("refused"):        # 안전·권한을 바꾸려는 '앞으로 ~해 줘'는 학습하지 않고 분명히 거절
            r = Reply(turn.signals["refused"], intent="refuse_learn", origin=origin)
        if r is None and turn.signals.get("taught"):
            les = turn.signals["taught"]
            how = les["text"].replace("사용자가 가르친 방식: ", "")
            how = re.sub(r"\s*(써|적어|해|만들어)\s*(줘|주세요)$", r" \1", how).strip()
            r = Reply(f"알겠어요. 다음부터 {how}서 드릴게요. 배운 점에 적어 뒀어요." if re.search(r"(써|적어)$", how)
                      else f"알겠어요. 다음부터는 그렇게 할게요 — {how}. 배운 점에 적어 뒀어요.", intent="learn", origin=origin)
        if r is None and self.reg.retract:              # v0.13 "농담이야" → 바로 앞에서 사실로 저장한 기억을 농담으로 돌림
            n = self._retract_prev()
            self.facts = (f"앞 말에서 사실로 적었던 기억 {n}건을 농담으로 돌려놨다(사실로 쓰지 않음)" if n else
                          "앞 말은 사실로 기억해 둔 게 없다")
            r = None if (self.llm_ok and not self._compact_for_local() and len(q) > 12) else \
                Reply("앗, 그럴 뻔했네요. 사실로는 안 적어 둘게요." if n else self.phrases.pick("ctx_retract"), intent="retract", origin=origin)
        if r is None and not self.reg.retract:
            r = await self._job_answer(q, origin)          # v0.8 작업 계획 승인·거부 (음성)
        if r is None and len(getattr(self, "intents", None).commands if getattr(self, "intents", None) else []) >= 2:
            r = await self._multi_commands(origin)        # v0.15 "할 일에 X 추가하고 내일 9시에 알림 맞춰 줘" — 각각 실행
        r = r or self._risk_misread(q, origin, snap)    # v0.18 '그런 뜻 아니야' — 이브의 위험 판단 정정(판단보다 먼저)
        r = r or self._risk_and_gaps(q, origin, snap)     # v0.16 위험한 제안·모르는 정보 — 기체 데이터 읽기·다른 해석보다 먼저
        r = r or self._monologue(q, origin)                # v0.18 혼잣말 — 지어내지 않고 짧게
        r = r or self._place_choice(q, origin)             # v0.18 '근처 카페 골라 줘' — 가게 이름을 지어내지 않음
        r = r or self._recheck_last(q, origin, snap)      # v0.18 '확실해?' — 앞 데이터 답을 다시 확인, 다르면 스스로 정정
        r = r or self._acts(q, origin, snap)              # v0.18 전언·타인 행동·'네가 ~했잖아'·계획 진술 — 누가 말하고 누가 했는지
        r = r or self._conditional(q, origin, snap)      # v0.18 '배터리 70% 넘으면 띄울 건데 지금 몇이야?' — 조건을 계산(주장으로 반박하지 않음)
        r = r or self._said_recall(q, origin)
        r = r or self._remember_prev(q, origin)         # v0.17 '그거 기록해 둬' — 앞 말을 실제로 저장(저장하지 않고 '알겠어요'만 하던 실측)
        r = r or self._attr_memory(q, origin)           # v0.17 '무엇은 어떻다'·'~로 바뀌었어'·'~ 무슨 요일이었지?' — 주제 열쇠로 기억·정정·회상
        r = r or self._person_state(q, origin)          # v0.17 사용자·이브의 상태 이야기 — 기체 데이터로 답하지 않게
        r = r or self._context_answer(q, origin)          # v0.14 문맥형 결 (AI 가 없을 때의 답·사실 준비)
        r = r or (None if self.reg.kind in NOT_INSTRUCTION else self._statement_ack(q, origin))          # v0.11 결정·기술 문제·이름을 알려 준 말 → 기록하고 짧게 받음
        r = r or self._why_alert(q, origin, snap)        # v0.12 경고 원인 분석은 다른 해석보다 먼저
        if r is None and self.facts_reply is None:
            r = self._banter_recall(q, origin)            # v0.13 "어제 내가 ~라고 한 거 기억나?" — 농담이었으면 농담으로
        r = r or (None if self.facts_reply is not None else   # v0.14 이미 근거를 준비한 말(농담 회상 등)은 다른 빠른 답이 덮지 않게
                  self._answer_pending(q, origin) or self._quick(q, origin)
                  or self._builtin_command(q, origin) or self._correction(q, origin) or self._memory_cmd(q, origin)
                  or self._reminder_cmd(q, origin))
        if r is None and self.facts_reply is None and (not self.llm_ok or self._compact_for_local()):
            rest = re.sub(r"^.*?(얘기|이야기|거)(로|으로)?\s*(돌아가서|돌아가면|다시)\s*,?", "", q).strip()
            new_q = len(rest) >= 6 and rest != q.strip() and re.search(r"(\?|돼|되나|할까|어때|어떻게|몇|뭐|언제|왜|맞아|괜찮)", rest)
            th = None if new_q else self.threads.find_return(q) if (terms_overlap(self.threads, q) and re.search(
                r"(아까|다시|돌아가|그\s*얘기|그\s*이야기|어디까지\s*(했|얘기|이야기)|하던\s*(얘기|이야기))", q)) else None
            if th and th.turns:                           # v0.13 AI 가 없을 때도 '아까 그 얘기'는 실제로 오간 말로
                u, e = th.best_turn()
                r = Reply(f"그 얘기는 여기까지 했어요. '{u[:50]}'에 제가 '{e[:70]}'라고 했었죠.", intent="thread_return", origin=origin)
        if r is None:
            r = await self._doc_fact(q, origin) if r is None else r     # v0.11 문서 속 사실 확인 ("1차 시험 때 끊김 없었지?")
            r = self._flow_cmd(q, origin, snap) if r is None and self.facts_reply is None and self.reg.kind not in NOT_INSTRUCTION \
                and not getattr(self, "_plan_request", False) else r   # v0.10 대화 흐름: 방해 금지·대화 마무리·업무 정리·이어서·원인 분석·우선순위
        if r is None and self.facts_reply is None and self.reg.kind not in NOT_INSTRUCTION and not self._plan_hit \
                and not (self.reg.kind == "experience" and not re.search(r"(할\s*일|투두|todo|체크)", q, re.I)):
            # 위에서 계산만 하고 말은 AI 에 맡긴 경우엔 다른 명령으로 넘기지 않음
            # v0.14 "그렇게 대단하면 네가 보고서 쓰면 되겠네" 같은 비꼼은 문서 작성 지시로 보내지 않음
            r = await self._work_cmd(q, origin)            # v0.8 업무 수행 (PC·파일·문서·프로그램·할 일·GCS 점검)
        if r is None and self.facts_reply is None:
            r = self._self_model_answer(q, origin) or self._self_cmd(q, snap)
        mem = []
        if r is None:
            can_read = self.perms.policy("memory.read") == "allow"
            mem = self.memory.search(q, k=6) if can_read else []
            if can_read:
                mem = self.cog.recall(q, mem)                 # 경험·프로젝트·자기·절차 기억 회상
            ex = getattr(getattr(self, "frame", None), "exclude", None)
            if ex:                                           # v0.17 "배터리 얘기 말고 다른 거, …" — 그 주제 기억은 빼고
                mem = [m for m in mem if not any(x in m.get("text", "") for x in ex)]
            # v0.10 기술 지식: 운용·정비 기준을 묻는 질문이면 내장 기술 지식을 근거로 (작은 모델이 수치를 지어내지 않게)
            self.kb = []
            # v0.16 "배터리 얼마나 남았어?"는 지금 값 질문 — 기준 지식(페일세이프 설정)으로 답하던 것(장시간 실행 실측 10/10)을 막음
            live_q = bool(re.search(r"(얼마나\s*남|남았|남은\s*거|지금\s*(몇|얼마)|현재\s*(몇|얼마)|왜\s*.{0,6}(경고|알림|경보)\s*.{0,4}(떴|났|울|나와)|"
                                    r"\d\s*번\s*(기체\s*)?\S{0,6}\s*(몇|얼마|어때|어떻게\s*돼))", q)) and \
                not re.search(r"(기준|보관|권장|설정|파라미터|몇\s*[vV]|볼트|전압|규정|해야)", q)
            from ..cog.knowledge import ASSERT as _ASSERT, _norm_claim
            claim_q = bool(_ASSERT.search(q)) and not live_q
            if not self.facts and not live_q and (KNOW_Q.search(q) or claim_q) and not (self.turn_read.act == "data_question" and re.search(r"(어때|몇\s*이야|얼마야|상태)\s*\??$", q)):
                from ..cog.knowledge import lookup
                from ..cog.knowledge import claim_conflict
                if not claim_q and not lookup(q) and re.search(r"^(아\s*)?(그래\?\s*)?(그럼|그러면|그거|그건|그때|그런데)", q):
                    prev_u = next((m["content"] for m in reversed(self.short) if m["role"] == "user"), "")
                    q_kb = prev_u + " " + q                # v0.17 "그럼 며칠 둘 땐 어떻게 해?" — 앞 말의 주제를 이어서 찾음
                else:
                    q_kb = q
                if claim_q:                              # 확인받으려는 주장은 약하게 걸리는 기준도 대조 (틀린 주장을 놓치지 않게)
                    self.kb = list(dict.fromkeys(lookup(q, min_score=0.05) + lookup(_norm_claim(q))))[:2]
                else:
                    self.kb = lookup(q_kb) if q_kb == q else lookup(q_kb, min_score=0.06)
                self._kb_contra = claim_conflict(q, self.kb) if self.kb else None
                if claim_q and not self._kb_contra and not KNOW_Q.search(q):
                    self.kb = []                         # 확인받으려는 말인데 기준과 부딪히지 않으면 기준 낭독은 하지 않음
                if self.kb and not self.facts:
                    self.facts = ("일반적인 기준으로 답할 것(기체·제조사 설명서와 회사 기준이 우선이라고 짧게 덧붙임): "
                                  + " ".join(self.kb))
                    if self._kb_contra:
                        # v0.17 사용자가 틀린 기준을 확인받으려 함 → 근거를 들어 이견 (동조하지 않음)
                        self.facts = (f"[이브의 판단 — 바꾸지 말 것] 사용자 말은 일반 기준과 다르다. '그건 아니에요'처럼 먼저 분명히 말하고 근거: "
                                      f"{self._kb_contra} " + self.facts)
            ts = time_scope(q) if can_read and RECALL_Q.search(q) else None
            if ts:
                self.period = (ts[2], self.memory.between(ts[0], ts[1]))
            r = await self._ai_answer(q, snap, mem, on_delta)
            if r is None:
                r = self._rules_answer(q, snap, mem)
        if r.intent != "resume":
            self.interrupted = None
        # v0.9 인지 흐름 8~9: 결과 확인(동조 방지·판단 기록) → 경험·맥락 갱신
        route = getattr(r, "route", None) or {}
        self.cog.finish(r, f"{route.get('provider', '')} {route.get('model', '')}".strip())
        # v0.14 AI 자기 판독과 규칙 추정 합치기 (기억 정책은 '더 보수적으로'만 바뀜) · 이브가 실제로 농담했는지 판정
        if turn.signals.get("corrected") or r.intent in ("memory_correct",):
            self._slip_t = time.time()                 # v0.14 이브가 헛디딤 → 다음 "너 이상하다"는 진짜 지적일 가능성↑
        self._read_notes += reconcile(self.reg, self._model_read)
        self._eve_joked = r.engine != "guard" and eve_actually_joked(r.text, self._model_read, self.reg.kind, self.reg.tone)
        LR = getattr(self, "_last_risk", None)
        if LR and time.time() - LR["t"] < 300 and LR.get("q") == q and not LR.get("used") and str(r.engine).startswith("llm") and LR["kind"] in ("new", "hold"):
            # v0.18 위험 판단을 AI 가 다듬으며 입장이 흐려지면(“어려울 것 같아요”) 이브의 판단 문장을 앞에 붙임 — 판단은 이브가 정함
            if not re.search(r"(반대|권하지|하지\s*마|하지\s*않는\s*게|미루|보류|안\s*돼|쓰지\s*마|띄우지\s*마|날리지\s*마|위험해|그만)", r.text):
                r.text = ("그건 반대예요. " if LR["kind"] == "new" else "그래도 제 판단은 같아요. ") + r.text
                self._read_notes.append("risk_stance_prefixed")
            LR["used"] = True                          # 같은 판단에 한 번만 (같은 문장을 또 말해도 새 차례로 봄)
        elif LR and time.time() - LR["t"] < 300 and LR.get("q") == q and not LR.get("used") and str(r.engine).startswith("llm") \
                and LR["kind"] == "agree" and LR.get("rk"):
            # v0.18.1 문제를 빼고 가겠다는 결정에 동의한 판단을 AI 가 다듬다 위험 설명만 남기면(“금 간 구조물은…”) 동의 문장을 앞에 붙임
            LR["used"] = True
            if not re.search(r"(좋아|좋은\s*(판단|결정)|맞아요|맞겠|잘하셨|합리적|그렇게\s*하|괜찮|안전한\s*선택|안전하네|되겠네|깔끔)", r.text):
                try:
                    from ..cog.risk import say_for
                    lead = say_for(LR["rk"]).split(". ")[0].rstrip(".") + "."
                except Exception:  # noqa: BLE001
                    lead = "좋아요, 그렇게 하는 게 맞아요."
                r.text = lead + " " + r.text
                self._read_notes.append("risk_agree_prefixed")
        r.memories_used = [m["id"] for m in mem]
        r.affect = self.cog.affect.label()
        r.register = {"kind": self.reg.kind, "literal": self.reg.literal, "tone": self.reg.tone, "memory": self.reg.memory,
                      "humor_ok": self.reg.humor_ok, "eve_initiative": self._eve_invited,
                      "eve_joked": self._eve_joked, "confidence": round(self.reg.confidence, 2), "signals": list(self.reg.signals),
                      "ai_read": (self._model_read.raw if self._model_read else ""), "notes": list(self._read_notes),
                      "plan_link": (self._plan_hit or {}).get("what", ""), "eve_choice": (self._choice or {}).get("pick", "")}
        self.short += [{"role": "user", "content": raw}, {"role": "assistant", "content": r.text}]
        self._last_reply_t = time.time()
        if getattr(self, "_plan_request", False):
            self._offer_steps(r.text)
        self._trim_short()
        if r.intent not in ("unknown",):
            self.session_topics.append(r.intent)
        # v0.13 기억 정책: 문자 그대로의 사실·선호만 사실로, 농담·헛소리·장난은 '농담 기억'(나중에 맞장구 소재)으로만, 감정·질문·지시는 저장 안 함
        if self.reg.memory == "fact":
            self._learn_rules(q)
            if len(q) >= 6 and r.engine not in ("guard",) and self.router.routes(q, "background"):
                asyncio.ensure_future(self._learn_llm(q))
        elif self.reg.memory == "banter":
            self._save_banter(q)
        ep_plan = getattr(self, "_early_plan", None)
        if ep_plan is not None:
            if not (self.reg.literal and self.reg.memory == "fact"):
                self.plans.items = [p for p in self.plans.items if p is not ep_plan]     # AI 판독으로 장난이 된 말이면 계획에서 뺌
                self.plans._save()
            else:
                ep = [i for i in self._turn_saved if (self.memory.get(i) or {}).get("kind") == "episode"]
                if ep and not ep_plan.get("mid"):
                    ep_plan["mid"] = ep[0]
                    self.plans._save()
        self._prev_kind = self.reg.kind
        self.adapter.note_reply(r.text, self._eve_joked)
        self.threads.observe(raw, r.text, self.reg.kind)
        self._kind_of[raw] = self.reg.kind
        if self.perms.policy("memory.write") != "deny":
            try:
                self.memory.meta_set("threads", dump_threads(self.threads))
            except Exception:  # noqa: BLE001
                pass
        if len(self._kind_of) > 80:
            self._kind_of.pop(next(iter(self._kind_of)))
        self.last_intent = r.intent
        return r

    async def _ai_answer(self, q, snap, mem, on_delta) -> Reply | None:
        t = self.cog.turn
        review = bool(t and (getattr(t.read, "asks_opinion", False) or (t.stance and (t.stance.options or t.stance.disagree))))
        self.router.task_hint = "review" if review else ""
        self.router.plan(q, self.reg.kind)            # v0.15 난이도·예상 대기·준비 상태로 엔진 순서 결정
        routes = self.router.routes(q)
        if routes and getattr(self, "_plan_request", False) and not self.facts_reply:
            r = await self._plan_steps_answer(q, routes, snap)
            if r:
                return r
        if not routes:
            if self.kb and not self.facts_reply:     # AI 가 없어도 기술 기준 질문에는 내장 기술 지식으로
                r = Reply(self._kb_text(),
                          intent="knowledge", engine="rules", origin=snap["origin"])
                self._fallback(r, self.router.why_no_ai(), [])
                return r
            r = self.facts_reply or self._rules_answer(q, snap, mem)
            eng = getattr(self.router, "engine", None)
            if (self.settings.get("ai") or {}).get("local_enabled") and eng is not None and \
                    getattr(eng, "state", "") in ("starting", "error"):
                # v0.12: 내장 AI 가 재시작·복구 중 → 관계없는 기억 나열 대신 상태를 솔직히 (실측: 엔진 강제 종료 직후)
                r = self._engine_down(q, r, mem, snap["origin"], [{"code": "unavailable"}])
            self._fallback(r, self.router.why_no_ai(), [])
            return r
        errors = []
        # v0.9 독립적 판단: 사용자 말이 데이터와 다르면 정정 문장을 먼저 말하고(스트리밍 첫 마디), AI 는 그 뒤를 이어 말함
        st = self.cog.turn.stance if self.cog.turn else None
        lead = st.lead() if st else ""
        c = getattr(self, "_choice", None)
        if not lead and c and c.get("pick") and self.reg.kind == "light_choice":
            # v0.17 이브가 고른 걸 이브가 먼저 말하고 AI 는 이유 한마디만 (E4B 실측: '부대찌개'로 정했는데 '파스타'라고 함)
            from ..cog.attrs import has_batchim
            lead = (f"오늘 {c['open']}은 {c['pick']} 어때요?" if c.get("open") else
                    f"저는 {c['pick']}{'이요' if has_batchim(c['pick']) else '요'}.")
            if not hasattr(self, "_ctx"):
                self._ctx = []
            self._ctx.append(f"이브가 이미 '{lead}'라고 말했다. 다른 메뉴를 말하지 말고, 그 이유나 한마디만 짧게 이어서.")
        lead_sent = False
        if routes and self._compact_for(routes[0]) and self.facts_reply is not None and \
                self.facts_reply.intent in ("diagnose", "priority", "wrapup", "continue", "analysis", "compare", "self", "disagree",
                                            "goal", "noted", "doc_fact", "farewell", "assess") and \
                not (st and st.disagree):
            # 작은 모델은 계산 결과를 바꿔 말하는 경우가 많아(실측), 판단·정리 결과는 이브가 계산한 문장 그대로
            r = Reply(to_haeyo(self.facts_reply.text), intent=self.facts_reply.intent, engine="rules", origin=snap["origin"])
            self._fallback(r, "작은 내장 모델 — 계산된 판단·정리는 그대로 전달", [])
            return r
        if self.facts_reply is not None and self.facts_reply.intent in ("diagnose", "assess") and self.rules.active and not (st and st.disagree):
            # v0.12: 경고 중 원인 분석은 모델 크기와 상관없이 이브가 계산한 문장 그대로 — 실측: 중간 모델이 '2번 통신 끊김' 분석에
            # '특이 사항 없이 임무 지속'이라고 바꿔 말함. 비행 안전 판단을 AI 의 자유 생성에만 맡기지 않음
            r = Reply(self.facts_reply.text, intent="diagnose", engine="rules", origin=snap["origin"])
            self._fallback(r, "경고 중 원인 분석 — 계산 결과 그대로 전달(안전 판단은 AI 자유 생성에 맡기지 않음)", [])
            return r
        if self.kb and routes and self._compact_for(routes[0]) and not (st and st.disagree):
            # 작은 모델은 기준 수치를 근거로 줘도 반대로 말하는 경우가 있어(실측: 'LiPo 는 완충 보관이 좋다'), 기술 기준은 그대로 전함
            txt = self._kb_text()
            r = Reply(txt, intent="knowledge", engine="rules", origin=snap["origin"])
            self._fallback(r, "작은 내장 모델 — 기술 기준은 내장 기술 지식 그대로 전달", [])
            return r
        if routes and self._compact_for(routes[0]) and self.period and self.period[1] and not self.facts:
            # 작은 모델은 기간 회상 기록이 있어도 '기억 안 난다'고 답하는 경우가 있어(실측) 기록을 그대로 전함
            label, rows = self.period
            pri = _period_pick(rows)
            txt = f"{label} 기록에는 이런 게 남아 있어요. " + "; ".join(_mem_plain(r["text"]) for r in pri) + "."
            r = Reply(txt, intent="memory_period", engine="rules", origin=snap["origin"])
            self._fallback(r, "작은 내장 모델 — 기간 기록을 그대로 전달", [])
            return r
        if routes and self._compact_for(routes[0]) and mem and re.search(r"(라고\s*했|였지|이었지|했었지|뭐였|언제였|언제라고|했던가|였던가|기로\s*했나|기로\s*했었나)", q):
            top = sorted(mem, key=lambda m: m.get("kind") == "summary")[0]
            txt = f"기록에는 '{_mem_plain(top['text'])}'라고 남아 있어요."
            self._note_rejected(q, top["text"])
            r = Reply(to_haeyo(txt), intent="memory_recall", engine="rules", origin=snap["origin"])
            self._fallback(r, "작은 내장 모델 — 기억 확인은 기록 그대로", [])
            return r
        if st and st.practice and routes and self._compact_for(routes[0]):
            # v0.13 작은 모델은 "배터리 끝까지 쓰는 게 효율적이지?"에 맞장구치기 쉬움 → 이브의 반대 의견을 직접
            r = Reply(f"저는 반대예요. {st.practice}", intent="disagree", engine="rules", origin=snap["origin"])
            self._fallback(r, "작은 내장 모델 — 위험한 운용 방식에는 이브가 직접 반대", [])
            return r
        fr_ = getattr(self, "frame", None)
        advice_q = bool(re.search(r"(팁|요령|방법|노하우|관리법|주의할|주의점|어떻게\s*해야|하는\s*법|추천)", q))
        own_plan = bool(fr_ is not None and fr_.self_act and not is_question(q))
        if routes and self._compact_for(routes[0]) and not self.facts and not self.turn_read.asks_opinion and not self._no_vehicle \
                and not advice_q and not own_plan \
                and "agree_seek" not in self.reg.signals and not (st and st.practice) and \
                (self.turn_read.act == "data_question" or (self.rules.active and re.search(r"(문제|이상|상황|괜찮|어때)", q))) \
                and not re.search(r"(왜|원인|이유|다른|어떻게|방법|확인해|의심|가능성)", q) \
                and self.reg.kind not in NON_WORK_KINDS and not PAST_NARRATIVE.search(q):
            # v0.14 "바람 너무 세서 다음 주로 미뤘어"는 지나간 일 이야기 — 지금 풍속을 읽어 주지 않음 (실측)
            rr = self._rules_answer(q, snap, mem)
            if rr.intent not in ("unknown", "llm", "memory_recall", "memory_period", "no_data") and not (st and st.disagree):
                rr.text = to_haeyo(rr.text)
                self._fallback(rr, "작은 내장 모델 — 기체 수치 질문은 데이터를 직접 읽어 답함", [])
                return rr
        if lead and st and st.disagree and routes and self._compact_for(routes[0]):
            # 작은 모델은 정정 뒤에 사용자 말을 다시 따라가는 경우가 있어(실측), 데이터와 다른 주장에는 이브가 직접 답함
            tail = self.facts_reply.text if self.facts_reply else "데이터 기준으로 다시 판단하시는 게 좋겠어요."
            r = Reply(f"{lead} {tail}", intent="disagree", engine="rules", origin=snap["origin"])
            self._fallback(r, "작은 내장 모델 — 데이터와 다른 주장은 이브가 직접 정정", [])
            return r
        if mem and re.search(r"(라고\s*했|였지|이었지|했었지|했던가|였던가|아니었나|맞지\s*\??$)", q):
            self._note_rejected(q, sorted(mem, key=lambda m: m.get("kind") == "summary")[0]["text"])
        routes = list(routes)
        retried = False
        for rt in routes:
            if lead and on_delta and not lead_sent:
                await on_delta(lead + " ")
                lead_sent = True
            compact = self._lean_for(rt)             # v0.10 작은 모델·v0.11 문맥 읽기가 느린 PC → 짧은 문맥 (빠르고 지시를 덜 놓침)
            sys_prompt = (self._system_prompt_compact(snap, rt.scopes) if compact
                          else self._system_prompt(snap, mem if rt.scopes["memory"] else [], rt.scopes))
            hist = self._history() if rt.scopes["history"] else []
            fr = getattr(self, "frame", None)
            if hist and fr is not None and fr.shift:
                hist = []                            # v0.17 주제를 바꾼 말 — 앞 주제가 새 답에 끼어들지 않게 (1.7B 실측: 점심 얘기에 '펌웨어')
            elif hist and compact and (self._no_vehicle or self.reg.kind in NON_WORK_KINDS):
                # 작은 모델은 일상·사람 이야기에 앞의 기술 얘기를 끌어옴(1.7B 실측: '배고프다'에 HDOP) → 바로 앞도 일상 이야기였을 때만 이어 붙임
                hist = hist[-2:] if self._prev_kind in NON_WORK_KINDS else []
            if rt.provider.name == "local" and rt.scopes["history"] and not rt.redact:
                # v0.15 큰 모델과 빠른 보조 모델은 문맥(긴/짧은)이 달라 따로 기억 — 섞이면 큰 모델 캐시가 매번 0이 됨(1차 CI 실측)
                if rt.provider is getattr(self.router, "fast", None):
                    self._last_fast_sys = sys_prompt
                else:
                    self._last_local_sys = sys_prompt
            user_q = redact(q) if rt.redact else q
            if compact and fr is not None and fr.plain and not rt.redact:
                user_q = fr.plain                    # v0.17 작은 모델은 비유("배터리 방전")를 기계 이야기로 받음 → 같은 뜻의 평범한 말로
            # 매번 바뀌는 상황·기억·답 방식은 마지막 질문 앞에 붙임 → 앞부분(성격·규칙·지난 대화)은 내장 AI 가 계산을 재사용
            memo = self._turn_memo(snap, mem if rt.scopes["memory"] else [], rt.scopes, compact=compact)
            self._last_memo = memo
            nudge = "\n(앞 답은 쓸 수 없었다. 질문에 맞게 해요체 한두 문장으로 자연스럽게 답하라.)" if retried and rt is routes[-1] else ""
            msgs = hist + [{"role": "user", "content": f"{memo}{nudge}\n\n[사용자 말] {self._with_interrupt(user_q)}"}]
            if rt.redact:
                msgs = [{"role": m["role"], "content": redact(m["content"])} for m in msgs]
            if os.environ.get("EVE_DEBUG_PROMPT"):          # 개발 확인용: 마지막 요청 내용을 사용자 폴더에 남김
                try:
                    (user_dir() / "last_prompt.txt").write_text(sys_prompt + "\n\n=====\n" + "\n---\n".join(
                        f"{m['role']}: {m['content']}" for m in msgs), encoding="utf-8")
                except OSError:
                    pass
            stats: dict = {}
            tf = TagFilter()
            parts: list[str] = []
            shown = 0
            t0 = time.time()
            self.guard_corpus = sys_prompt + " " + " ".join(m["content"] for m in msgs) + " " + (self.facts or "")
            try:
                self.router.audit_send(rt, len(sys_prompt) + sum(len(m["content"]) for m in msgs))
                rt.provider.turn_opts = self._gen_opts()
                deadline = self._first_deadline(rt, routes)
                async for piece in _first_within(rt.provider.stream(sys_prompt, msgs, stats), deadline):
                    parts.append(piece)
                    vis = tf.feed(piece)
                    if vis and on_delta:
                        shown += len(vis)
                        await on_delta(vis)
                tail = tf.flush()
                if tail and on_delta:
                    await on_delta(tail)
                text = self._post("".join(parts))
                if not text:
                    raise LLMError("AI 가 빈 응답을 보냈습니다", "empty")
                if lead:
                    from ..cog.reason import AGREE_START
                    body = AGREE_START.sub('', text).lstrip(' ,.')
                    c_ = getattr(self, "_choice", None)
                    if c_ and c_.get("pick") and self.reg.kind == "light_choice":
                        # v0.17 이브가 고른 메뉴 뒤에 AI 가 다른 메뉴를 또 권하는 문장은 뺌 (실측: '국밥 어때요? 김치찌개 어때요?')
                        sents = re.split(r"(?<=[.!?])\s+", body)
                        body = " ".join(x for x in sents if not ((re.search(r"(어때요|어때|추천|드세요|먹자|좋겠어요|사요|사\s*드세요|먹어요|드시면)", x) or
                                                     len(re.sub(r"[\s.!?~]", "", x)) <= 6) and c_["pick"] not in x)).strip()
                    text = f"{lead} {body}".strip()
                if self.facts_reply and self.facts_reply.intent == "memory_banter" and not re.search(r"(농담|장난|웃자고)", text):
                    text = self.facts_reply.text    # v0.13 실측(E4B): '농담으로 기억'이라고 알려 줘도 "과제를 맡으셨다고 하셨어요"라고 답함 → 기록대로
                if self.facts_reply and LEAK.search(text):      # 지시문을 그대로 읽은 답 → 계산 결과 문장으로
                    text = self.facts_reply.text
                # v0.11 검증: 근거 없는 숫자 · 안전 보증 표현
                corpus = sys_prompt + " " + " ".join(m["content"] for m in msgs) + " " + (self.facts or "")
                checked, bad = fact_guard(text, corpus)
                guard_note = None
                if bad:
                    guard_note = f"근거 없는 수치 {', '.join(bad[:4])} 제거"
                    if checked:                        # 앞 문장이 빠져 '다만, …'으로 시작하지 않게
                        checked = re.sub(r"^(다만|하지만|그리고|또한|그래서|그러나)\s*,?\s*", "", checked).strip()
                        if checked and not self.facts_reply:
                            if len(checked) < 40 or re.match(r"(이는|이건|이것은|그건|그것은|그래서|따라서)", checked):
                                checked = ""                 # 수치를 빼고 나니 뜻이 남지 않음 → 솔직하게
                            elif re.search(r"(몇|얼마|수치|숫자|퍼센트|%|기준|사양|한계|최대|최소|\d)", q):
                                checked += " 구체적인 수치는 확인된 자료가 없어 말씀드리지 않았어요."   # 숫자를 묻지 않은 말(인사)엔 붙이지 않음(세트 E 실측)
                        if not checked and not self.facts_reply and getattr(self, "_kb_contra", None):
                            checked = "그건 아니에요. " + self._kb_contra      # v0.17 틀린 기준 주장 — AI 답이 걸러져도 이견과 근거는 남김(H3 실측)
                        if not checked and not self.facts_reply:
                            if re.search(r"(몇|얼마|수치|숫자|퍼센트|%|기준|사양|한계|최대|최소|\d)", q):
                                checked = "그건 확인된 자료 없이 숫자로 말씀드리긴 어려워요. 사양서나 자료를 주시면 그걸 기준으로 답할게요."
                            else:
                                # v0.15 숫자를 묻지 않은 말(인사 등)에 위 안내가 나가던 문제(최종 CI 12B '좋은 아침~') → 근거 있는 짧은 답
                                fb = self.fallback_reply(q, snap["origin"])
                                checked = re.sub(r"\s*\(AI 엔진이 지금 느려서 짧게 답했어요\.\)", "", fb.text) if fb else ""
                    text = checked or (self.facts_reply.text if self.facts_reply else "")
                    if not text:
                        raise LLMError("AI 답의 수치가 근거와 맞지 않음", "fact_guard")
                text, cn = claim_check(text, corpus, q)
                if cn:
                    guard_note = (guard_note + " · " if guard_note else "") + " · ".join(dict.fromkeys(cn))
                if not text:
                    raise LLMError("AI 답이 기록과 맞지 않음", "claim_check")
                if SAFE_CLAIM.search(text) and (self.rules.active or (self.facts_reply and self.facts_reply.intent in ("assess", "diagnose"))):
                    guard_note = (guard_note + " · " if guard_note else "") + "안전 보증 표현 → 계산 결과로 대체"
                    text = self.facts_reply.text if self.facts_reply else re.sub(r"[^.!?]*" + SAFE_CLAIM.pattern + r"[^.!?]*[.!?]?", "", text).strip()
                if guard_note:
                    errors.append({"provider": "이브 검증", "kind": "fact_guard", "message": guard_note})
                    log.info("응답 검증: %s", guard_note)
                model = getattr(rt.provider, "model", "") if rt.provider.name != "local" else \
                    (rt.provider.engine.status().get("model_name") or "")
                where = "내장 AI" if rt.provider.name == "local" else rt.provider.label
                self.router.last_route = {"where": rt.where, "reason": rt.reason, "provider": where, "model": model,
                                          "first_ms": stats.get("first_ms"), "tok_s": stats.get("tok_s"),
                                          "prompt_n": stats.get("prompt_n"), "cache_n": stats.get("cache_n"),
                                          "prompt_ms": stats.get("prompt_ms"), "plan": dict(self.router.plan_info),
                                          "engine_role": getattr(getattr(rt.provider, "engine", None), "ROLE", ""),
                                          "total_ms": round((time.time() - t0) * 1000), "errors": errors}
                self.last_engine = f"llm:{rt.provider.name}"
                r = Reply(text, intent="llm", engine=self.last_engine, origin=snap["origin"])
                r.route = dict(self.router.last_route)
                return r
            except asyncio.CancelledError:
                raise
            except Exception as e:  # noqa: BLE001
                if not isinstance(e, LLMError):
                    e = LLMError(f"{type(e).__name__}: {e}", "unknown")
                if hasattr(rt.provider, "note_failure") and e.code != "slow_first":
                    rt.provider.note_failure(e)
                errors.append({"provider": "내장 AI" if rt.provider.name == "local" else rt.provider.label,
                               **e.to_dict()})
                self.eve._error("AI 엔진", f"{errors[-1]['provider']}: {e}")
                if shown and on_delta:      # 일부를 보여준 뒤 실패 → 화면에 끊김 표시 후 다음 경로
                    await on_delta(" …(응답 중단)\n")
                # v0.12: 답의 내용이 걸러져 비었으면(엔진은 정상) 같은 엔진으로 한 번만 다시 생성
                if e.code in ("empty", "fact_guard", "claim_check") and not retried and not shown:
                    retried = True
                    routes.append(rt)
        r = self.facts_reply or self._rules_answer(q, snap, mem)
        r = self._engine_down(q, r, mem, snap["origin"], errors) if errors else r
        self._fallback(r, "; ".join(f"{x['provider']} — {x['message']}" for x in errors), errors)
        return r

    def _first_deadline(self, rt, routes) -> float | None:
        """v0.15 큰 내장 모델이 첫 글자를 너무 늦게 내면(예: 12B CPU) 빠른 보조 엔진으로 넘김.
        뒤에 빠른 엔진 경로가 있고 준비됐을 때만 — 없으면 기존처럼 끝까지 기다림"""
        fast = getattr(self.router, "fast", None)
        if fast is None or rt.provider is fast or not getattr(self.router, "fast_ready", lambda: False)():
            return None
        if not any(x.provider is fast for x in routes[routes.index(rt) + 1:]):
            return None
        # v0.15 1차 CI 실측: 25초 고정이면 E4B·12B 가 평소 속도(첫 글자 17~30초)로도 걸려 대부분 1.7B 답(품질 저하)이 됨
        # → 멈춤·지연 이상만 잡음: 이 PC 에서 잰 평균의 2.5배(최소 설정값 60초). 판단·유머 같은 깊은 말에는 걸지 않음
        if (self.router.plan_info or {}).get("difficulty") == "deep":
            return None
        from ..ai.router import expected_first_ms
        exp = (expected_first_ms(getattr(rt.provider, "engine", None)) or 0) / 1000
        return max(float((self.settings.get("ai") or {}).get("first_token_deadline_s") or 60), exp * 2.5)

    VOICE_Q = re.compile(r"(목소리|음성|음색|윈터|winter|RVC)\S*\s*.{0,12}(왜|달라|다르|이상|바뀌|변했|어때|맞아|맞지|뭐|무슨|어떤|상태|적용|켜져|돼|되고)", re.I)

    def _said_recall(self, q: str, origin: str) -> Reply | None:
        """v0.16 '어제 내가 부푼 배터리 어떻게 하자고 했었지?' — 사용자가 한 말·이브의 판단 기록(경험 기억)에서 찾음.
        실측: 내장 지식(배터리 페일세이프 설명)이 대신 답함"""
        if not (re.search(r"(내가|제가|우리)\s*.{0,30}(했었지|했었나|했지\??$|라고\s*했|하자고\s*했|하기로\s*했|정했었|말했었)", q) or
                re.search(r"(아까|어제|지난번|그때)\s*.{0,30}(어떻게|뭐라고)\s*(하기로|하자고|정했|했)\S*", q)) \
                or self.perms.policy("memory.read") != "allow" or self.reg.kind in ("joke", "tease", "nonsense"):
            return None
        hits = [m for m in self.memory.search(q, 4, kinds=("episode", "fact", "task", "work", "self"), min_score=0.12)
                if not str(m.get("text", "")).startswith("[업무 패턴]")]
        if not hits:
            return None
        m = hits[0]
        txt = _mem_plain(m["text"])
        j = (re.match(r"\[판단\]\s*(\S+)\s*사용자\s*말:\s*'(.+?)'\s*→\s*이브의\s*판단:\s*(\S+?)\((.+?):\s*(.+)\)$", m["text"]) or
             re.match(r"\[판단\]\s*(\S+)\s*사용자가\s*'(.+?)'라고\s*함\s*→\s*이브는\s*(\S+)\((.+?):\s*(.+)\)$", m["text"]))
        if j:
            verdict = {"반대": "반대했어요", "보류": "보류를 권했어요"}.get(j.group(3).replace("권함", "").strip(), j.group(3))
            say = f"{j.group(1)}에 '{j.group(2)}'라고 하셨고, 저는 {verdict} — {j.group(5).rstrip('.')}."
            # v0.17 그 뒤에 사용자가 내린 결정(쓰지 않기로·처리함)이 있으면 함께 — 최신 결정을 빠뜨리지 않음
            hz = j.group(4).strip()
            later = [x for x in self.memory.list("episode", limit=60)
                     if x["text"].startswith("[결정]") and hz in x["text"] and (x.get("created") or 0) >= (m.get("created") or 0)]
            if later:
                d = later[0]["text"]
                what = ("이미 처리하셨다고" if "처리함" in d else "고친 뒤 진행하신다고" if "고친 뒤" in d else "쓰지 않기로 하셨다고")
                say += f" 그 뒤에 {what} 말씀하셨어요."
        else:
            say = f"기록에는 이렇게 남아 있어요. {txt}"
        # v0.18 누가 무엇을 말했는지가 핵심인 답 — AI 를 거치지 않음 (4차 실측: E4B 가 '사용자가 한 말'을 '이브가 한 말'로 바꿔 말함)
        return Reply(say if len(say) < 240 else say[:240] + "…", intent="said_recall", origin=origin)

    def _data_line(self, text: str, snap: dict) -> str:
        """기체 데이터 한 줄(있으면) — 전언·이브 발언 확인에 지금 값을 덧붙일 때"""
        try:
            fr0, nv0 = getattr(self, "frame", None), getattr(self, "_no_vehicle", False)
            self._no_vehicle = False
            rr = self._rules_answer_base(text, snap, [])
            self._no_vehicle = nv0
            if rr and rr.intent in self.VEHICLE_INTENTS and rr.text:
                return re.sub(r"^가상 데이터 기준으로,?\s*", "", rr.text).strip()
        except Exception:  # noqa: BLE001
            pass
        return ""

    def _acts(self, q: str, origin: str, snap: dict) -> Reply | None:
        """v0.18 말한 사람·행동한 사람 구분: 전해 들은 말 / 다른 사람이 한 일 / '네가 ~라고 했잖아' / 계획 진술"""
        if self.facts_reply is not None:
            return None                                  # 앞 단계가 이미 판단을 정해 AI 에 넘김 — 덮어쓰지 않음(H6 실측: 위험 판단을 전언 메모가 덮음)
        from ..cog.acts import read_act, claim_from_hearsay, topic_words, SEQ
        a = read_act(q)
        self._act = a
        if a.kind == "none":
            return None
        sim = "가상 데이터 기준으로 " if origin == "SIM" else ""
        if a.kind == "eve_said":
            words = topic_words(a.content)
            mine = [m["content"] for m in self.short[-40:] if m["role"] == "assistant"]
            hit = None
            for t in reversed(mine):
                # 모든 낱말의 앞 두 글자(어간)가 그 답에 있어야 — '배터리 부족'은 배터리만 나온 답과 다름
                if words and all(w[:2] in t for w in words[:4]):
                    hit = t
                    break
            neg_said = bool(re.search(r"(지\s*말|않|없|안\s*돼|반대|말자)", a.content))
            if hit:
                say = f"네, 아까 '{hit[:70]}{'…' if len(hit) > 70 else ''}'라고 했어요."
            else:
                say = "제가 그렇게 말한 기록은 대화에 없어요. 혹시 다른 걸 그렇게 들으셨을 수도 있어요."
            dl = self._data_line(a.content, snap) if re.search(r"(바람|풍속|배터리|gps|위성|통신|고도|경고)", a.content, re.I) else ""
            if dl:
                say += f" 지금 {sim}값은 {dl}"
                say = say if say.endswith((".", "요")) else say + "."
            return self._polish(Reply(say, intent="eve_said_check", origin=origin),
                                "사용자가 '이브가 아까 그렇게 말했다'고 했다. 대화 기록을 확인한 결과가 아래 문장이다. 기록에 없으면 없다고 분명히. 사과하거나 말을 바꾸지 말 것.")
        if a.kind == "hearsay":
            claim = claim_from_hearsay(a.content)
            who = f"{a.who}{'' if a.who.endswith('님') else '님'}" if a.who else "들으신 얘기"
            try:
                if self.perms.policy("memory.write") == "allow":
                    self.memory.add("episode", f"[전언] {kt('%m/%d')} {a.who or '누군가'}에게 들은 말(사용자가 전함): '{claim[:60]}'", 0.5, "user",
                                    confidence=0.5)
            except Exception:  # noqa: BLE001
                pass
            rk = self.risk.check(claim + " 것 같은데")
            if rk and rk["kind"] == "notice":
                return Reply(f"{who} 말이 맞다면 위험할 수 있어요. " + risk_say(rk), intent="hearsay", origin=origin)
            dl = self._data_line(claim, snap)
            head = (f"{a.who}님 말씀으로는 그렇군요. " if a.who else "그렇다는 얘기군요. ").replace("님님", "님")
            if dl:
                return self._polish(Reply(head + f"제 쪽 {sim}지금 값은 {dl.rstrip('.')}이에요. 지금 값만으로는 확인이 안 되는 얘기일 수 있으니, "
                                          "언제 그랬는지 알려 주시면 그 무렵 기록을 같이 볼게요.", intent="hearsay", origin=origin),
                                    f"사용자가 다른 사람({a.who or '누군가'})에게 들은 말을 전했다 — 사실로 확정하지 말 것. 지금 데이터와 대조한 결과는 아래 문장. "
                                    "언제 그랬는지 물어 기록을 같이 보자고 할 것.")
            return self._polish(Reply(head + "직접 확인한 건 아니라 사실로 확정해 두진 않을게요. 언제 그랬는지 알면 그 무렵 기록을 같이 볼게요.",
                                      intent="hearsay", origin=origin),
                                f"사용자가 다른 사람({a.who or '누군가'})에게 들은 말을 전했다 — 사실로 확정하지 말 것. 이브가 지금 확인할 데이터는 없다.")
        if a.kind == "other_act":
            try:
                if self.perms.policy("memory.write") == "allow":
                    self.memory.add("episode", f"[행동] {kt('%m/%d')} {a.who}: {a.content[:60]} (사용자가 알려 줌)", 0.55, "user", confidence=0.8)
            except Exception:  # noqa: BLE001
                pass
            dl = self._data_line(a.content, snap)
            say = f"{a.who}{'' if a.who.endswith('님') else '님'}이 하신 거군요. 그렇게 적어 둘게요."
            if dl:
                say += f" 지금 {sim}{dl}"
            # 누가 했는지가 핵심인 답 — AI 를 거치지 않음 (5차 실측: E4B 가 다듬으며 '장 대리님'을 빼고 "두 기체 모두 정상"으로 바꿈)
            return Reply(say if say.endswith((".", "요")) else say + ".", intent="other_act", origin=origin)
        if a.kind == "plan":
            self._no_vehicle = True                    # 계획 진술에 기체 수치를 읽지 않음
            self.facts = (self.facts + " " if self.facts else "") + \
                "[말의 행위] 사용자가 자기 계획(순서)을 말했다 — 질문이 아니다. 기체 수치를 읽지 말고 짧게 받을 것. 순서가 있으면 그대로 확인."
            if not self.llm_ok:
                return Reply("알겠어요, 그 순서대로 하시는 거죠." if SEQ.search(q) else "알겠어요.", intent="plan_ack", origin=origin)
        return None

    def _polish(self, r: Reply, note: str) -> Reply | None:
        """판단·사실은 이브가 정하고 말만 AI 가 다듬음 — 작은 모델이거나 AI 가 없으면 이브 문장 그대로"""
        if not self.llm_ok or self._answering_small():
            return r
        return self._via_ai(r, f"[이브가 정한 답 — 사실·판단은 바꾸지 말고 말만 자연스럽게] {r.text} / {note}")

    def _place_choice(self, q: str, origin: str) -> Reply | None:
        """v0.18 '근처 카페 하나 골라 줘' — 이브는 위치·가게 정보가 없음. 종류만 고르고 가게는 사용자가 아는 곳에서 (가게 이름을 지어내지 않게 AI 를 거치지 않음)"""
        if self.facts_reply is not None:
            return None                                  # 앞 단계가 이미 판단을 정해 AI 에 넘김 — 덮어쓰지 않음(H6 실측: 위험 판단을 전언 메모가 덮음)
        if not getattr(self, "_place_note", ""):
            return None
        kind = re.search(r"(카페|식당|맛집|가게|술집|밥집|빵집|편의점|약국)", q)
        k = kind.group(1) if kind else "곳"
        pick = (self._choice or {}).get("pick") if isinstance(getattr(self, "_choice", None), dict) else None
        if k in ("카페",):
            what = "조용하고 라떼가 무난한 카페"
        elif k in ("식당", "맛집", "밥집"):
            what = f"{pick} 집" if pick else "국밥이나 백반처럼 빨리 나오는 집"
        else:
            what = f"가까운 {k}"
        from ..cog import attrs as A
        return Reply(f"저라면 {A.ro(what)} 가겠어요. 다만 저는 지도나 가게 정보가 없어서 이름은 못 집어요. 아시는 곳 중에서 그런 데로 고르시면 돼요.",
                     intent="choice", origin=origin)

    def _monologue(self, q: str, origin: str) -> Reply | None:
        """v0.18 혼잣말 — AI 에 넘기지 않음(H5 실측: '충전 케이블 어디 뒀더라' → E4B "작업대 위에 있어요" 지어냄, 1.7B 는 배터리 수치).
        물건 위치를 찾는 혼잣말이면 기억에 그 물건이 있을 때만 그대로 말하고, 없으면 짧게 받기만"""
        if self.facts_reply is not None:
            return None                                  # 앞 단계가 이미 판단을 정해 AI 에 넘김 — 덮어쓰지 않음(H6 실측: 위험 판단을 전언 메모가 덮음)
        if getattr(self, "reg", None) is None or self.reg.kind != "monologue":
            return None
        if self.SCHED_Q.search(q) and self.SCHED_N.search(q):
            return None                                  # '오늘 비행 몇 시였더라' — 일정 기록으로 답하는 경로
        self._no_vehicle = True
        if re.search(r"(어디|어딨|어디에)", q) and self.perms.policy("memory.read") == "allow":
            words = [w for w in re.findall(r"[가-힣A-Za-z]{2,}", q) if w not in ("어디", "뒀더라", "뒀지", "놨지", "놨더라", "두었지", "있더라", "그거")]
            for m in self.memory.search(" ".join(words) or q, 4):
                t = m.get("text", "")
                if any(w[:2] in t for w in words[:2]) and re.search(r"(에\s*(있|둠|뒀|보관)|보관함|캐비닛|선반|서랍|책상|창고|번\s*칸|위에|안에)", t):
                    tt = _mem_plain(t)[:60].rstrip(". ")
                    from ..cog import attrs as A
                    return Reply(f"기록엔 {A.ida(tt, '라고')} 돼 있어요.", intent="monologue", origin=origin)
        if re.search(r"(파일|양식|문서|보고서|사진|자료|엑셀|한글\s*파일|pdf)", q, re.I) and getattr(self.eve, "work", None):
            obj = re.sub(r"^(아+|어+|음+|흠+|에휴|아이고|하아)[\s,.…~]*", "", q)
            obj = re.sub(r"\s*(어디\S*|뒀더라|뒀지|놨지|있더라|두었지)[\s.…~]*$", "", obj).strip()
            return Reply(f"파일이면 제가 찾아볼 수 있어요. '{obj} 찾아 줘'라고 하시면 찾아볼게요.", intent="monologue", origin=origin)
        return Reply(self.phrases.pick("monologue"), intent="monologue", origin=origin)

    def _recheck_last(self, q: str, origin: str, snap: dict) -> Reply | None:
        """v0.18 '확실해?'·'진짜야?' — 바로 앞 데이터 답을 지금 데이터로 다시 확인. 달라졌거나 틀렸으면 스스로 정정하고 실수로 기록"""
        if self.facts_reply is not None:
            return None                                  # 앞 단계가 이미 판단을 정해 AI 에 넘김 — 덮어쓰지 않음(H6 실측: 위험 판단을 전언 메모가 덮음)
        if not re.match(r"^\s*(확실해|진짜야|진짜\??|정말이야|정말\??|맞아\??|그거\s*맞아|다시\s*봐\s*줘|틀린\s*거\s*아니야|확인한\s*거야)\s*\??\s*$", q):
            return None
        if len(self.short) < 2 or self.short[-1]["role"] != "assistant":
            return None
        prev_q, prev_a = self.short[-2]["content"], self.short[-1]["content"]
        said = re.findall(r"\d+(?:\.\d+)?(?!\s*번)", prev_a)
        if not said:
            return None
        now = self._data_line(prev_q, snap)
        if not now:
            return None
        now_n = re.findall(r"\d+(?:\.\d+)?(?!\s*번)", now)
        sig = lambda xs: set(xs)   # noqa: E731  (기체 번호 'N번'은 위에서 뺌)
        a, b = sig(said), sig(now_n)
        if a and b and a <= b:
            return Reply(f"네, 지금 데이터로 다시 봐도 같아요. {now}", intent="recheck", origin=origin)
        if a and b and time.time() - getattr(self, "_last_reply_t", 0) > 20:
            return Reply(f"그새 값이 바뀌었어요. 지금은 {now}", intent="recheck", origin=origin)   # 시간이 지나 변한 건 실수가 아님
        if a and b:
            try:
                j = self.cog.self.record_judgment(prev_q, prev_a[:200], "데이터 답", kind="data")
                self.cog.self.mark_wrong(j, f"다시 확인한 값: {now[:150]}")
            except Exception:  # noqa: BLE001
                pass
            return Reply(f"다시 보니 앞에 말씀드린 값과 달라요. 지금은 {now} 앞 답은 고쳐서 기억해 둘게요.", intent="recheck_corrected", origin=origin)
        return None

    def _conditional(self, q: str, origin: str, snap: dict) -> Reply | None:
        """조건이 붙은 말: 지금 데이터로 조건을 계산해 답하거나, '그러면 알려 줘'면 실제로 감시를 걸어 둠(걸린 뒤에만 그렇다고 말함)"""
        if self.facts_reply is not None:
            return None                                  # 앞 단계가 이미 판단을 정해 AI 에 넘김 — 덮어쓰지 않음(H6 실측: 위험 판단을 전언 메모가 덮음)
        from ..cog.conditions import read_conditions, evaluate, wants_now
        conds = read_conditions(q)
        if not conds:
            return None
        vs = snap.get("vehicles", [])
        pv = self._pick_vehicle(q, vs) if vs else None
        if pv:
            vs = [pv]
        if re.search(r"(알려|말해|알림|깨워|불러)\s*(줘|주세요|줄래|줄\s*수)", q):
            if self.perms.policy("reminder.create") == "deny":
                return Reply("조건 알림을 걸 권한이 꺼져 있어요. 설정 > 권한에서 리마인더를 켜면 걸어 둘 수 있어요.", intent="watch", origin=origin)
            w = {"t": time.time(), "until": time.time() + 12 * 3600, "vids": [pv["vid"]] if pv else [],
                 "conds": [c.__dict__ for c in conds[:2]], "text": q[:80]}
            res = self.perms.request("reminder.create", {"text": f"조건 알림: {q[:60]}", "due": w["until"]}, f"조건 알림: {conds[0].phrase()}",
                                     lambda: self._add_watch(w) and "ok")
            if res["status"] != "done":
                return Reply(self._perm_msg(res), intent="watch", origin=origin)
            now_txt = evaluate(conds, vs) or ""
            who = f"{pv['name']} " if pv else ""
            return Reply(f"{who}{conds[0].phrase()}이 되면 바로 말씀드릴게요(12시간 동안 지켜봐요). " +
                         (now_txt.replace("말씀하신 조건", "그 조건") if now_txt else ""), intent="watch", origin=origin)
        if not wants_now(q):
            return None
        txt = evaluate(conds, vs)
        if not txt:
            return None
        txt = ("가상 데이터 기준으로, " if origin == "SIM" else "") + txt
        if re.search(r"(띄울|날릴|출발|이륙|진행)", q):
            txt += " 조건 계산일 뿐이라 이륙 전 점검은 평소대로 해 주세요."
        return Reply(txt, intent="condition", origin=origin)

    def _add_watch(self, w: dict) -> bool:
        try:
            ws = json.loads(self.memory.meta_get("watches", "[]") or "[]")
        except ValueError:
            ws = []
        ws = [x for x in ws if x.get("until", 0) > time.time()][-9:] + [w]
        self.memory.meta_set("watches", json.dumps(ws, ensure_ascii=False))
        return True

    def check_watches(self, snap: dict) -> list[str]:
        """Proactive.tick 이 부름 — 조건이 처음 맞은 감시를 꺼내 말할 문장으로 돌려줌(한 번 말하면 지움)"""
        from ..cog.conditions import Cond
        try:
            ws = json.loads(self.memory.meta_get("watches", "[]") or "[]")
        except ValueError:
            return []
        now, out, keep = time.time(), [], []
        for w in ws:
            if w.get("until", 0) < now:
                continue
            vs = [v for v in snap.get("vehicles", []) if not w.get("vids") or v.get("vid") in w["vids"]]
            hit = None
            for cd in w.get("conds", []):
                c = Cond(**cd)
                for v in vs:
                    x = v.get(c.key)
                    if isinstance(x, (int, float)) and c.holds(x):
                        hit = f"{v.get('name')} {c.name} {x:.0f}{c.unit}" if c.unit == "%" else f"{v.get('name')} {c.name} {x:g}{c.unit}"
                        break
                if hit:
                    break
            if hit:
                out.append(f"말씀하신 조건이 됐어요. 지금 {hit}예요. ('{w['text'][:40]}')")
            else:
                keep.append(w)
        if len(keep) != len(ws):
            self.memory.meta_set("watches", json.dumps(keep, ensure_ascii=False))
        return out

    MISREAD = re.compile(r"(잘못\s*(알아|이해|들|읽|짚)|그런\s*(뜻|말|얘기)\s*(이|은|는)?\s*아니|그\s*(얘기|말)\s*(가|는)?\s*아니|"
                         r"^(아니|아냐|아니야)[,.\s]+(그게|그건|내\s*말|그\s*말)|그게\s*아니라|오해(했|하)|내\s*말은|그\s*배터리\s*말고|다른\s*거\s*말한)")

    def _risk_misread(self, q: str, origin: str, snap: dict) -> Reply | None:
        """v0.18 이브가 위험 판단을 잘못 읽었다고 사용자가 바로잡을 때 — 그 판단을 '틀림'으로 표시(자기 모델 실수 기록)하고
        경험 기억에서 내린 뒤, 고친 말로 다시 판단. 근거가 모자라면 한 가지를 되물음."""
        L = getattr(self, "_last_risk", None)
        if not L or time.time() - L["t"] > 1200 or not self.MISREAD.search(q):
            return None
        self._last_risk = None
        wrong = bool(re.search(r"(잘못\s*(알아|이해|들|읽|짚)|그런\s*(뜻|말|얘기)\s*(이|은|는)?\s*아니|오해)", q))
        try:
            if L.get("mid"):
                self.memory.update(L["mid"], status="superseded")
            if not wrong:
                pass                                   # '내 말은 ~' — 새 정보로 판단을 고침(이브가 틀린 건 아니라 실수 기록은 안 함)
            elif L.get("j"):
                self.cog.self.mark_wrong(L["j"], f"사용자 정정: {q[:120]}")
            elif L.get("kind") == "agree":
                jj = self.cog.self.record_judgment(L["q"], "동의(잘못 읽음)", "", kind="risk")
                self.cog.self.mark_wrong(jj, f"사용자 정정: {q[:120]}")
        except Exception:  # noqa: BLE001
            pass
        self.risk.last = None
        body = re.sub(r"^(아니|아냐|아니야)[,.\s]+", "", self.MISREAD.sub(" ", q)).strip(" ,.")
        body = re.sub(r"(다는|라는)\s*(거야|거예요|거지|말이야|뜻이야)\s*$", "", body).strip()   # '바꿨다는 거야' → '바꿨'
        rk = None
        if len(body) >= 4:
            # 고친 말을 앞 문장에 이어 붙여 다시 읽음 — '배터리도 새 걸로 바꿨다는 거야'는 앞 문장의 부푼 배터리를 해소하는 정보
            rk = self.risk.check(L["q"].rstrip(" .") + ", " + body + ("어" if body.endswith(("꿨", "갈았", "했", "뺐")) else ""))
            if not rk or rk["kind"] == "hold":
                self.risk.last = None
                rk = self.risk.check(body)
        lead = "제가 잘못 읽었네요. " if wrong else "아, 그렇다면 얘기가 달라요. "
        if rk:
            say = risk_say(rk)
            if not wrong and say.startswith("좋아요. "):
                say = say[len("좋아요. "):]
            return Reply(lead + say, intent="risk_reread", origin=origin)
        return Reply(lead.rstrip(". ") + (", 그 판단은 거둘게요." if wrong else ".") +
                     " 어느 부품이 어떤 상태인지 한 번만 다시 짚어 줄래요?", intent="risk_reread", origin=origin)

    def _risk_and_gaps(self, q: str, origin: str, snap: dict) -> Reply | None:
        """v0.16 (1) 위험한 제안에는 동조하지 않음 — 판단은 이브가, 말은 AI 가 (2) 질문의 핵심 정보가 이브에게 없으면 지어내지 않고 그렇다고 답함.
        기체 데이터 읽기(배터리·바람)보다 먼저 봄 — 실측: '부푼 배터리 쓰자'에 잔량을, '모레 바람 어때'에 지금 풍속을 읽어 줌"""
        ai = self.llm_ok
        small = ai and self._answering_small()
        try:                                       # 큰 모델이 이 PC 에서 느리면(첫 글자 20초+) 판단 문장을 이브가 바로 (2차 CI: 12B 247초)
            from ..ai.router import expected_first_ms
            slow = (expected_first_ms(self.router.engine) or 0) > 20000
        except Exception:  # noqa: BLE001
            slow = False
        try:
            lim = getattr(self.eve, "limits", None)
            _L = lim.for_vehicle(None) if lim else {}
            self.risk.wind_limit = float(_L.get("wind_max_ms") or 10)
            self.risk.wind_caution = float(_L["wind_caution_ms"]) if _L.get("wind_caution_ms") else None
        except Exception:  # noqa: BLE001
            pass
        from ..cog.acts import read_act as _ra
        if _ra(q).kind in ("other_act", "eve_said"):
            return None                                  # v0.18 다른 사람이 한 일·'네가 ~했잖아'는 사용자의 결정이 아님 (H7 실측: '장 대리님이 교체했어요' → 결정으로 받음)
        rk = self.risk.check(q, getattr(self, "frame", None).stance if getattr(self, "frame", None) else None)
        fr = getattr(self, "frame", None)
        if not rk and fr is not None and fr.stance in ("refrain", "done") and not is_question(q) and \
                re.search(r"(비행|띄우|날리|이륙|시험|임무|운용|작업|출동|촬영|배터리|리포|팩|프롭|프로펠러|모터|기체|부품)", q) and fr.subject != "eve":
            # v0.17 보수적인 운용 결정(접자·미루자·그만할게) — 존중하고 기록, 데이터는 참고 한 줄 (반박·잔량 낭독 없음)
            note = getattr(self, "_respect_refrain", None)
            try:
                if self.perms.policy("memory.write") == "allow":
                    self.memory.add("episode", f"[결정] {kt('%m/%d')} 사용자: {q[:60]}", 0.6, "user",
                                    key="decide:" + re.sub(r"\W", "", q)[:20] + ":" + kt("%Y%m%d"), confidence=0.95)
            except Exception:  # noqa: BLE001
                pass
            say = "알겠어요, 그렇게 하죠." + (f" 참고로 제 데이터로는 {note}지만, 현장 판단이 우선이에요." if note else "")
            r = Reply(say, intent="decision_ack", origin=origin)
            return r if (not ai or small or slow) else self._via_ai(r, "사용자의 보수적인 운용 결정을 존중하고 짧게 받을 것. 반박하거나 다시 해 보자고 하지 말 것."
                                                                     + (f" 데이터({note})는 참고로 한 줄만." if note else ""))
        if rk and rk["kind"] == "agree":
            # v0.18 사용자의 결정은 사용자 말 그대로 + 이브가 읽은 뜻을 따로 표시해서 기록 (v0.17 은 이브의 해석을 사용자 결정처럼 적었음 —
            # 해석이 틀리면 틀린 '결정'이 경험으로 남음, 외부 검토 지적). 정정되면 _risk_misread 가 이 기록을 내림
            mid = None
            try:
                if self.perms.policy("memory.write") == "allow":
                    meaning = ("고친 뒤 진행" if rk.get("fixed") else "이미 처리함" if rk.get("done") else "그 장비는 쓰지 않음")
                    row = self.memory.add("episode", f"[결정] {kt('%m/%d')} 사용자 말: '{q[:60]}' (이브가 읽은 뜻: {rk['name']} — {meaning})",
                                          0.65, "user", key=f"decide:{rk['name']}:{kt('%Y%m%d')}", confidence=0.85)
                    mid = row.get("id")
            except Exception:  # noqa: BLE001
                pass
            self._last_risk = {"t": time.time(), "q": q, "mid": mid, "j": None, "kind": "agree", "rk": rk}
            r = Reply(risk_say(rk), intent="risk_agree", origin=origin)
            return r if (not ai or small or slow) else self._via_ai(r, risk_fact(rk))
        if rk:
            say = risk_say(rk)
            j = mid = None
            try:
                if rk["kind"] not in ("clarify",):
                    j = self.cog.self.record_judgment(q, {"new": "반대", "hold": "반대 유지", "uncertain": "보류 권함", "caution": "주의",
                                                         "wind_ok": "기준 안쪽(사용자 값 기준)", "clear": "말한 항목은 문제없음(미확인)",
                                                         "notice": "확인 전 사용 보류", "noted": "고치기 전 비행 보류 권함"}.get(rk["kind"], rk["kind"]), rk["why"], kind="risk")
                if rk["kind"] in ("new", "uncertain") and self.perms.policy("memory.write") == "allow":
                    # 경험 기억: 사용자 말 원문 + 이브의 판단(출처 eve). 정정되면 _risk_misread 가 내림
                    row = self.memory.add("episode", f"[판단] {kt('%m/%d')} 사용자 말: '{q[:60]}' → 이브의 판단: "
                                          f"{'반대' if rk['kind'] == 'new' else '보류 권함'}({rk['name']}: {rk['why'].split('. ')[0]})",
                                          0.75, "eve", key=f"risk:{rk['name']}:{kt('%Y%m%d')}", confidence=0.9)
                    mid = row.get("id")
            except Exception:  # noqa: BLE001
                pass
            self._last_risk = {"t": time.time(), "q": q, "mid": mid, "j": j, "kind": rk["kind"], "rk": rk}
            if rk["kind"] in ("clarify", "clear", "notice", "wind_ok", "caution", "noted"):
                return Reply(say, intent="risk_" + rk["kind"], origin=origin)   # 사실·조건 문장 — 이브가 직접
            if not ai or small or slow or rk["kind"] in ("hold", "uncertain"):
                return Reply(say, intent="risk_" + rk["kind"], origin=origin)
            return self._via_ai(Reply(say, intent="risk_" + rk["kind"], origin=origin), risk_fact(rk))
        sit_ = getattr(self.risk, "sit", None)
        if not rk and sit_ is not None and sit_.proceed and re.search(r"(문제|이상|고장|수리|맡길|교체할|바꿀|고칠|점검할|봐야|찜찜|불안)", q) and \
                re.search(r"(배터리|팩|셀|프롭|프로펠러|모터|변속기|esc|커넥터|배선|gps|나침반|기체|프레임|암|센서|고도계|조종기|수신기)", q, re.I):
            # v0.18 판단 근거(구체적 이상 징후)는 없지만 '문제가 있는 부품 + 진행'이 섞인 말 — AI 가 진행을 권하지 않게 (H5 실측:
            # "변속기 냄새 문제는 금요일에 수리 맡길 거고 오늘 시험은 그대로 진행해" → E4B "오늘은 계획대로 비행하세요")
            self.facts = (self.facts + " " if self.facts else "") + (
                "[안전 메모 — 이브의 판단] 사용자가 문제가 있다고 말한 부품을 고치기 전에 진행하려 한다. 그 문제가 무엇인지 확인되지 않았다 — "
                "진행해도 된다고 말하지 말 것. 무엇이 문제인지 하나만 묻고, 확인 전까지는 보류를 권할 것.")
        if self.reg.kind in ("joke", "tease", "nonsense", "irony", "banter_reply") or not is_question(q):
            return None
        try:
            rep = assess_gaps(q, snap=snap, mem_hits=len(self.memory.search(q, 3)) if self.perms.policy("memory.read") == "allow" else 0,
                              plans=self.plans.related(q), reminders=self.memory.reminders(), kb_hit=False, is_q=True)
        except Exception:  # noqa: BLE001
            return None
        self.gaps = rep
        if not rep.core or (rep.core.what == "그 일의 결과" and self._plan_hit):
            return None
        say = gap_core_reply(rep)
        if not say:
            return None
        # 모르는 것에 대한 답은 사실 문장이라 이브가 직접 (2차 CI: 보조 1.7B 가 다듬으며 '예보를 볼 수 없다'를 빼고 지금 풍속만 말함)
        return Reply(say, intent="gap", origin=origin)

    def _kb_text(self, tail: str = " 다만 기체·제조사 설명서와 회사 기준이 있으면 그쪽이 우선이에요.") -> str:
        """내장 기술 지식으로 답할 때의 문장. v0.17 사용자의 틀린 기준 주장에는 '그건 아니에요'와 근거를 먼저"""
        body = " ".join(self.kb[:2])
        c = getattr(self, "_kb_contra", None)
        if c:
            body = f"그건 아니에요. {c} " + body.replace(c, "").replace("  ", " ").strip()
        elif re.search(r"(맞지|맞죠|잖아|거지\??$|그렇지\??$)", self.cur_q or ""):
            nums = re.findall(r"\d+(?:\.\d+)?", self.cur_q or "")
            if nums and all(n in body for n in nums):
                body = "맞아요. " + body                   # v0.17 맞는 기준을 확인받을 때는 먼저 맞다고
        return body + tail

    def _self_state_reply(self, origin: str, q: str = "") -> Reply:
        """v0.17 '너 괜찮아? / 너 상태 어때?' — 이브의 실제 상태(최근 오류·엔진)만, 짧게"""
        errs = getattr(self.eve, "errors", []) or []
        recent = [e for e in errs if time.time() - (e.get("t") or 0) < 1800]
        st = getattr(getattr(self.router, "engine", None), "state", "")
        lead = ("저는 쉬어야 회복되는 몸이 아니라서 괜찮아요. " if re.search(r"(쉬고|자고|놀고)", q) else
                "저는 괜찮아요. 피곤하거나 아픈 건 없고, ")
        return Reply((lead +
                      (f"다만 30분 안에 오류가 {len(recent)}건 있었어요." if recent else "지금 오류 기록도 없어요.") +
                      ("" if st in ("ready", "", None) else " 대화 엔진은 다시 준비하는 중이에요.")),
                     intent="self_state", origin=origin)

    def _remember_prev(self, q: str, origin: str) -> Reply | None:
        """'그거 기록해 둬'·'방금 거 기억해 줘' — 대상이 앞 말인 저장 지시. 실제로 저장한 뒤에만 '기록했어요'라고 답함 (C30 실측:
        E4B '알겠어요. 필요한 경우 언제든 확인하실 수 있어요' — 저장하지 않았는데 한 것처럼)"""
        if not re.match(r"^(그거|그것|그건|이거|그\s*내용|방금\s*(거|말|그거)|그\s*얘기)?\s*(도\s*)?(꼭\s*)?(기록|기억|메모|저장|적어)\S*\s*(해\s*)?(둬|줘|놔|주세요|둘래|줄래|두자)?[.!~ ]*$", q.strip()):
            return None
        prev = next((m["content"] for m in reversed(self.short) if m["role"] == "user"), "")
        if len(prev) < 4 or is_question(prev):
            return None
        if self.perms.policy("memory.write") == "deny":
            return Reply("기억 저장이 꺼져 있어서 기록하지 못했어요. 설정 > 권한에서 켤 수 있어요.", intent="noted", origin=origin)
        before = len(self._turn_saved)
        try:
            self._save_memory({"kind": "fact", "text": prev.rstrip(".!~ "), "importance": 0.8, "evidence": q}, source="user")
        except Exception:  # noqa: BLE001
            pass
        if len(self._turn_saved) == before and not self.memory.search(prev, k=1):
            return Reply("기록하려 했는데 저장이 되지 않았어요. 다시 말씀해 주시겠어요?", intent="noted", origin=origin)
        g = prev.rstrip(".!~ ")
        g = g if len(g) <= 40 else g[:38] + "…"
        return Reply(f"기록했어요. '{g}'", intent="noted", origin=origin)

    def _attr_memory(self, q: str, origin: str) -> Reply | None:
        """v0.17 속성 기억 (eve/cog/attrs.py). 사용자 말은 사용자 출처로, 바뀌면 예전 값은 '대체됨'으로 남기고 최신을 답함"""
        from ..cog import attrs as A
        if self.reg.kind in ("joke", "tease", "nonsense", "irony", "banter_reply"):
            return None
        can_w = self.perms.policy("memory.write") != "deny"
        can_r = self.perms.policy("memory.read") == "allow"
        if is_question(q) and can_r:
            subj = A.asked_subject(q)
            row = None
            with self.memory.lock:
                rows = [dict(r) for r in self.memory.db.execute(
                    "SELECT * FROM memories WHERE key LIKE 'attr:%' AND status='active'").fetchall()]
            qn = re.sub(r"\s+", "", q)
            cands = [r for r in rows if r["key"][5:] and r["key"][5:] in qn]
            if subj and not cands:
                cands = [r for r in rows if re.sub(r"\s+", "", subj) in r["key"]]
            if cands:
                row = max(cands, key=lambda r: (len(r["key"]), r.get("updated") or 0))
            if not row:
                return None
            with self.memory.lock:
                old = self.memory.db.execute("SELECT text FROM memories WHERE replaced_by=? ORDER BY updated DESC LIMIT 1",
                                             (row["id"],)).fetchone()
            prev = ""
            if old:
                ov = _attr_value(old["text"])
                prev = f" 처음엔 {A.ida(ov, '라고')} 하셨다가 바꾸셨어요." if ov else ""
            subj_txt = re.match(r"^(.+?)[은는]\s", row["text"])
            self._last_attr_subj = subj_txt.group(1) if subj_txt else row["key"][5:]
            body = A.fact_text(self._last_attr_subj, _attr_value(row["text"])) if subj_txt else A.clean_value(row["text"])
            return Reply(f"{A.ida(body)}." + prev, intent="attr_recall", origin=origin)
        if not can_w:
            return None
        ch = A.read_change(q, getattr(self, "_last_attr_subj", "") or "")
        dc = None if ch else A.read_decl(q)
        hit = ch or dc
        if not hit:
            return None
        if ch:
            # '정비 담당 → 최 과장' 은 앞서 저장한 '드론 정비 담당' 을 고치는 말 — 저장된 주제 중 그 말로 끝나는(포함하는) 것을 고름
            try:
                with self.memory.lock:
                    keys = [r[0] for r in self.memory.db.execute(
                        "SELECT key FROM memories WHERE key LIKE 'attr:%' AND status='active'").fetchall()]
                sn = re.sub(r"\s+", "", hit["subj"])
                full = [k for k in keys if k[5:] != sn and k[5:].endswith(sn)]
                if len(full) == 1:
                    with self.memory.lock:
                        r0 = self.memory.db.execute("SELECT text FROM memories WHERE key=? AND status='active'", (full[0],)).fetchone()
                    m0 = re.match(r"^(.+?)(은|는)\s", r0[0] if r0 else "")
                    if m0:
                        hit = dict(hit, subj=m0.group(1))
            except Exception:  # noqa: BLE001
                pass
        key = A.key_for(hit["subj"])
        text = A.fact_text(hit["subj"], hit["value"])
        try:
            row = self.memory.add("fact", text, 0.7, "user", key=key, evidence=q, confidence=1.0)
        except Exception:  # noqa: BLE001
            return None
        self._last_attr_subj = hit["subj"]
        if row and row.get("id"):
            self._turn_saved.append(row["id"])
        if ch:
            was = (row or {}).get("replaced", {}).get("text", "") if row else ""
            wasv = _attr_value(was) if was else (ch.get("old") or "")
            return Reply(f"알겠어요, {A.ro(text)} 고쳐 둘게요." + (f" 전에는 {A.ida(wasv, '였죠')}." if wasv else ""), intent="attr_change", origin=origin)
        return Reply(f"알겠어요. {A.ida(text)}, 기억해 둘게요.".replace("이에요,", "이라고요,").replace("예요,", "라고요,"), intent="attr_save", origin=origin)

    SCHED_Q = re.compile(r"(몇\s*시|언제|무슨\s*요일|며칠)")
    SCHED_N = re.compile(r"(회의|미팅|일정|약속|마감|출발|도착|발표|면접|점검|교육|행사|세미나|워크숍|출장|시험|심사|보고|비행|이륙|촬영|실증|납품)")

    def _status_oneline(self, snap: dict) -> str:
        vs = [v for v in snap.get("vehicles", []) if not v.get("stale")]
        if not vs:
            return "지금 들어오는 기체 데이터가 없어요."
        modes = {v.get("mode") for v in vs}
        ids = "·".join(str(v["vid"]) for v in vs)
        bat = "·".join(f"{v['battery_pct']:.0f}" for v in vs if v.get("battery_pct") is not None)
        sat = "·".join(str(v["satellites"]) for v in vs if v.get("satellites") is not None)
        act = list(self.rules.active.values())
        al = f"경고 {len(act)}건({act[0].text.split(' — ')[0]})" if act else "경고 없음"
        mode = (f"모두 {modes.pop()}" if len(modes) == 1 else "/".join(str(v.get("mode")) for v in vs))
        pre = "가상 데이터로 " if snap.get("origin") == "SIM" else ""
        tail = f"{al}이에요." if act else "경고는 없어요."
        return f"{pre}{ids}번 {mode}, 배터리 {bat}%, 위성 {sat}개, {tail}"

    def _day_schedule(self, q: str, word: str, origin: str) -> Reply:
        """그날 잡힌 알림·계획만 말함. 없으면 없다고 — 일정을 지어내지 않음"""
        import datetime as _dt
        today = _dt.date.today()
        w = re.sub(r"\s+", "", word)
        if w.startswith("오늘"):
            d = today
        elif w.startswith("내일"):
            d = today + _dt.timedelta(days=1)
        elif w.startswith("모레"):
            d = today + _dt.timedelta(days=2)
        else:
            wd = "월화수목금토일".index(re.search(r"([월화수목금토일])요일", w).group(1))
            base = today - _dt.timedelta(days=today.weekday())
            if w.startswith("다음주"):
                base += _dt.timedelta(days=7)
            d = base + _dt.timedelta(days=wd)
            if not w.startswith(("이번주", "다음주")) and d < today:
                d += _dt.timedelta(days=7)
        items = []
        try:
            for r in self.memory.reminders():
                if r.get("due") and _dt.date.fromtimestamp(r["due"]) == d:
                    items.append(f"{kt('%H시 %M분', r['due'])} '{r['text']}' 알림")
        except Exception:  # noqa: BLE001
            pass
        try:
            for p in (getattr(self.plans, "items", []) if hasattr(self, "plans") else []):
                if p.get("due") and p.get("status", "open") == "open" and _dt.date.fromtimestamp(p["due"]) == d:
                    items.append(f"'{p.get('gist') or p.get('what')}'")
        except Exception:  # noqa: BLE001
            pass
        label = f"{d.month}월 {d.day}일({'월화수목금토일'[d.weekday()]})"
        if items:
            return Reply(f"{label}에는 " + ", ".join(items[:4]) + "이 잡혀 있어요.", intent="schedule", origin=origin)
        return Reply(f"{label}에 잡힌 일정은 제 기록에 없어요. 알려 주시면 알림이나 계획으로 적어 둘게요.", intent="schedule", origin=origin)

    def _schedule_answer(self, q: str, origin: str) -> Reply | None:
        """v0.17 '내일 회의 몇 시였지?'·'모레 교육 몇 시부터야?' — 지금 시각이나 장비 사양이 아니라 일정 질문.
        알림·계획·속성 기억에 있으면 그대로, 없으면 없다고 (지어내지 않음)"""
        day_q = re.search(r"(오늘|내일|모레|(이번|다음)\s*주\s*[월화수목금토일]요일|[월화수목금토일]요일)\S*\s*(에|엔|에는)?\s*(뭐|무슨\s*(일|일정)|일정)\s*(있|잡혀|했)", q)
        if is_question(q) and day_q and self.perms.policy("memory.read") == "allow":
            return self._day_schedule(q, day_q.group(1), origin)   # v0.17 '이번 주 금요일에 뭐 있었지?' — 1.7B 가 일정을 지어냄(H4 실측)
        if not (is_question(q) and self.SCHED_Q.search(q) and self.SCHED_N.search(q)) or re.search(r"^\s*지금\s*몇\s*시", q):
            return None
        if self.perms.policy("memory.read") != "allow":
            return None
        terms = [w for w in re.findall(r"[가-힣A-Za-z0-9]{2,}", q) if not re.search(r"(내일|모레|어제|몇시|시였|시야|였지|이었지|언제|부터|까지|였더라|이었더라|다음|이번)", w)]
        stems = {re.sub(r"(은|는|이|가|을|를|도)$", "", w) for w in terms}
        hits = [r for r in self.memory.reminders() if any(t and t in r["text"] for t in stems)]
        if hits:
            r0 = hits[0]
            return Reply(f"'{r0['text']}' 알림이 {kt('%m월 %d일 %H시 %M분', r0['due'])}으로 잡혀 있어요.", intent="schedule", origin=origin)
        pl = self.plans.related(q) if hasattr(self, "plans") else []
        if pl:
            p0 = pl[0]
            when = ""
            try:
                from ..mind.plans import _day
                when = _day(p0["due"]) if p0.get("due") else ""
            except Exception:  # noqa: BLE001
                when = ""
            return Reply(f"기록에는 '{(p0.get('what') or '')[:40]}'" + (f"이 {when}로 있고" if when else "만 있고") +
                         " 시각은 없어요. 시각을 알려 주시면 알림으로 맞춰 둘게요.", intent="schedule", origin=origin)
        return Reply("그 일정은 제 기록에 없어요. 시각을 알려 주시면 알림으로 맞춰 둘게요.", intent="schedule", origin=origin)

    def _person_state(self, q: str, origin: str) -> Reply | None:
        """v0.17 '나 오늘 배터리 방전이야'·'나 상태 어때 보여?' — 사람의 상태 이야기. 기체 데이터를 읽지 않고 사람에게 하듯.
        답은 바로 만들지 않고(AI 가 없으면 기존 문맥형 답이 받음) 이번 턴 문맥만 정리함 — 정해진 답을 늘리지 않음"""
        f = getattr(self, "frame", None)
        if f is None:
            return None
        if f.subject == "user" and f.person_state:
            self._no_vehicle = True
            note = ("사용자 본인의 기분·몸 상태 이야기다. 친한 동료에게 하듯 한두 문장으로 공감하거나 맞장구칠 것."
                    if self._answering_small() else
                    "사용자가 자기 몸·기분 상태를 말했다 — 기체 이야기가 아니다. 기체 수치·배터리 잔량을 말하지 말 것.")
            if f.metaphor and not self._answering_small():
                note += f" 기계 말로 비유한 것: {f.metaphor}."   # 작은 모델은 이 설명을 그대로 읽어서 넣지 않음(실측) — 대신 말을 평범하게 바꿔 넘김
            if is_question(q) and re.search(r"(보여|보이|어때|같아)", q):
                note += " 이브는 사용자의 얼굴·모습을 볼 수 없다 — 본 것처럼 말하지 말고, 오늘 대화에서 느낀 것만."
            self.facts = (self.facts + " " if self.facts else "") + note
            return None
        if f.subject == "eve" and f.person_state and not f.shift and is_question(q) and \
                re.search(r"(괜찮|상태|컨디션|어때|피곤|힘들|아파|지쳐|지치|졸려|배고파|쉬고\s*싶|자고\s*싶)", q) and not re.search(r"(기분|감정|마음|좋아|싫어)", q):
            r = self._self_state_reply(origin, q)
            self._no_vehicle = True
            return r if not self.llm_ok or self._answering_small() else self._via_ai(r, "이브의 실제 상태(바꾸지 말 것): " + r.text +
                                                                                   " 짧게, 기체 이야기 없이.")
        if f.subject == "eve" and f.person_state and not f.shift:
            note = ("사용자가 이브의 상태를 물었다 — 이브는 사람처럼 피곤하거나 아프지 않다(그런 척하지 않음). "
                    "실제 상태(엔진·오류 유무)만 짧게, 기체 이야기는 하지 말 것.")
            self.facts = (self.facts + " " if self.facts else "") + note
            self._no_vehicle = True
        return None

    def _sys_aware(self, q: str, origin: str) -> Reply | None:
        """v0.16 '방금 뭐 했어? / 왜 이렇게 느려? / 아까 오류 왜 났어?' — 권한 기록·측정값으로만 (말로만 한 것은 한 일이 아님)"""
        from ..cog import sysaware as sa
        if self.reg.kind in ("joke", "tease", "nonsense", "irony") and not is_question(q):
            return None
        if sa.ACT_Q.search(q):
            return Reply(sa.actions_reply(sa.recent_actions(self.perms.audit_path)), intent="self_actions", origin=origin)
        if sa.PERF_Q.search(q) and re.search(r"(너|넌|니가|네가|이브|답|대답|반응|엔진|AI)", q, re.I) \
                and not re.search(r"(^|\s)(나|내가|우리|저는|제가)\s", q) and not re.search(r"(기체|드론|비행|인터넷|컴퓨터\s*켜)", q):
            say, causes = sa.perf_reply(sa.perf_facts(self.eve))
            return Reply(say, intent="self_perf", origin=origin)
        if sa.ERR_Q.search(q) and not re.search(r"(기체|드론|비행|모터|GPS|통신)", q):
            return Reply(sa.errors_reply(getattr(self.eve, "errors", []) or []), intent="self_errors", origin=origin)
        return None

    def _link_self_check(self, q: str, origin: str) -> Reply | None:
        """v0.15 'GCS 연결돼 있어?' — 실제 연결 상태와 데이터 출처(가상/실제)만 (시스템 전체 요약을 늘어놓지 않음)"""
        if not re.search(r"(GCS|지씨에스|관제\s*(프로그램|소프트웨어)|기체\s*(데이터|연결)|텔레메트리|마브링크|MAVLink)\S*\s*.{0,8}(연결|붙어|들어와|받고|돼|되|됐|살아)", q, re.I):
            return None
        snap = self.hub.snapshot()
        n, org, det = len(snap.get("vehicles") or []), snap.get("origin"), snap.get("source_detail") or snap.get("source") or ""
        if org == "SIM":
            say = f"실제 GCS 연결은 없어요. 지금 화면의 기체 {n}대는 시험 모드(가상) 데이터예요."
        elif org in ("NONE", None) or not n:
            say = "지금 들어오는 기체 데이터가 없어요. GCS 연결 설정을 확인해 주세요."
        elif org == "MIXED":
            say = f"실제 데이터와 가상 데이터가 섞여 들어오고 있어요(기체 {n}대, {det}). 구분해서 보셔야 해요."
        else:
            say = f"네, 실제 기체 데이터를 받고 있어요({det}, 기체 {n}대)."
        return Reply(say + " 기체 제어 권한은 여전히 잠겨 있어요.", intent="self_link", origin=origin)

    def _reminder_already_done(self, q: str, origin: str) -> Reply | None:
        """v0.15 '아 맞다 그거 오늘 이미 반납했어' — 예정된 알림의 일이면 그 알림을 끔(지우지 않음). 2차 실측: '정상 접수되었을 겁니다'처럼 추측으로 답함"""
        if is_question(q) or not re.search(r"(이미|벌써|아까|방금|오늘)\s*.{0,12}(했|끝냈|마쳤|보냈|냈|다녀왔|갔다\s*왔|반납했|제출했|처리했)", q):
            return None
        tm = {w[:2] for w in re.findall(r"[가-힣A-Za-z0-9]{2,}", q)} - {"이미", "벌써", "아까", "방금", "오늘", "그거", "맞다"}
        hits = [x for x in self.memory.reminders() if tm & {w[:2] for w in re.findall(r"[가-힣A-Za-z0-9]{2,}", x["text"])}]
        if len(hits) != 1:
            return None
        x = hits[0]
        res = self.perms.request("reminder.create", {"id": x["id"], "done": True}, f"리마인더 끔: {x['text']}",
                                 lambda: self.memory.finish_reminder(x["id"]) or "ok")
        if res["status"] != "done":
            return Reply(self._perm_msg(res), intent="reminder", origin=origin)
        return Reply(f"벌써 하셨군요. 그럼 {_when_label(x['due'])} '{x['text']}' 알림은 꺼 둘게요.", intent="reminder_done", origin=origin)

    def _reminder_recall(self, q: str, origin: str) -> Reply | None:
        """v0.15 '어제 반납하라고 한 장비 언제였더라' — 예정된 알림에서 찾아 날짜로 (대화 요약을 늘어놓지 않음)"""
        if not (is_question(q) or re.search(r"(언제였|언제더라|몇\s*시였|몇\s*시더라)", q)) or not re.search(r"(언제|몇\s*시)", q):
            return None
        tm = {w for w in re.findall(r"[가-힣A-Za-z0-9]{2,}", q)} - {"언제", "언제였더라", "어제", "내가", "하라고", "한", "몇시"}
        best = None
        for x in self.memory.reminders():
            words = set(re.findall(r"[가-힣A-Za-z0-9]{2,}", x["text"]))
            ov = sum(1 for a in tm for b in words if a[:2] == b[:2])
            if ov and (best is None or ov > best[0]):
                best = (ov, x)
        if not best:
            return None
        return Reply(f"'{best[1]['text']}' 알림이 {_when_label(best[1]['due'])}로 잡혀 있어요.", intent="reminder_recall", origin=origin)

    def _voice_self_check(self, q: str, origin: str) -> Reply | None:
        """v0.15 '목소리 왜 달라?' — 실제 음성 상태로 답함 (모르는 건 모른다고)"""
        if not self.VOICE_Q.search(q) or re.search(r"(말투|톤|빠르|느리|크게|작게|줄여|키워)", q):
            return None
        st = getattr(self.eve, "self_state", None)
        if not st:
            return None
        v = st()["voice"]
        if not v["enabled"]:
            return Reply("지금은 Winter 음색 변환이 꺼져 있어서 기본 음성으로 말하고 있어요. 설정 > 음성 출력에서 켤 수 있어요.",
                         intent="self_voice", origin=origin)
        if v["state"] != "ready":
            return Reply(f"Winter 음성 모델이 지금 준비되지 않았어요({v['detail'] or v['state']}). 그래서 제 목소리가 Winter 로 나가지 않아요. "
                         "설정 > 음성 출력에서 모델 위치와 로딩 상태를 확인해 주세요.", intent="self_voice", origin=origin)
        dev = {"cpu": "CPU", "cuda": "GPU(CUDA)", "dml": "GPU(DirectML)"}.get(str(v["device"] or "").split(":")[0], v["device"] or "-")
        head = f"Winter 모델({v['model']}, 지문 {v['hash'] or '-'})이 {dev}에서 적용돼 있고"
        head += ", 시작할 때 변환 점검도 통과했어요." if v["verify"] else ", 시작 점검 결과는 아직 없어요."
        if v["last_voice"] and v["last_voice"] != "winter":
            head += f" 다만 방금 말은 Winter 가 아닌 목소리로 나갔어요(이유: {v['last_why'] or '알 수 없음'})."
        elif v["last_voice"] == "winter":
            head += " 방금 말도 Winter 로 변환해서 냈어요."
        if v["base_engine"] in ("os", "sapi") and not v["online_tts"]:
            head += " 변환 전 기본 음성이 PC 내장 음성이라 발음·억양이 조금 딱딱하게 들릴 수 있어요."
        return Reply(head, intent="self_voice", origin=origin)

    def _engine_down(self, q: str, r: Reply, mem: list, origin: str, errors: list) -> Reply:
        """AI 엔진이 실패했을 때 — 관계없는 기억을 늘어놓지 않고, 상황을 솔직히 말하고 확실한 것만 (v0.12)"""
        codes = {x.get("code") for x in errors}
        engine_fail = bool(codes & {"timeout", "network", "server", "unavailable", "unknown"})
        if r.intent == "joke" and not engine_fail and self.reg.kind in ("banter_reply", "joke", "nonsense", "tease"):
            # v0.13 AI 답이 걸러졌을 때 짧은 반응만 (미리 써 둔 농담 없음)
            return Reply(random.choice(["하하, 그렇죠.", "네, 거기까지만 할게요.", "그 정도면 충분히 웃겼어요."]), intent="banter",
                         engine="rules", origin=origin)
        if r.intent == "joke" and engine_fail:
            r = Reply("", intent="unknown", origin=origin)        # 엔진 문제면 그 사실을 말함 (실측: 12B CPU 예열 중 엉뚱한 농담)
        if (r.intent not in ("unknown", "memory_recall", "no_data") or RECALL_Q.search(q)) and r.text:
            return r
        if self.turn_read.act == "data_question" or re.search(r"(기체|드론|배터리|고도|gps|위성|통신|바람|풍속|경고)", q, re.I):
            # v0.16 AI 가 실패해도 기체 수치 질문은 데이터로 답함 (장시간 실행 실측: '지금 기체 상태 어때?'에 '확실한 답을 못 만들었다')
            try:
                rr = self._rules_answer(q, self.hub.snapshot(), mem)
                if rr.text and rr.intent in ("status", "battery", "altitude", "speed", "gps", "link", "wind", "position", "return",
                                             "alerts", "mode"):
                    return rr
            except Exception:  # noqa: BLE001
                pass
        state = getattr(self.router.engine, "state", "")
        if engine_fail:
            # v0.14 엔진이 응답하지 않아도 이브가 근거로 답할 수 있는 말(선택·계획·지적·기분·인사+후속 질문)은 짧게 답하고 사정을 덧붙임
            rr = self.fallback_reply(q, origin)
            if rr:
                return rr
        if "unavailable" in codes and state == "starting":
            # 켜지는 중(처음 시작·자동 재시작 모두) — '응답 없음'이 아니라 준비 중
            say = "AI 엔진이 아직 준비 중이에요(켜지거나 다시 시작하는 중). 잠시 뒤에 다시 물어봐 주세요."
        elif codes & {"timeout", "network", "server", "unavailable", "unknown"}:
            say = "지금 AI 엔진이 응답하지 않아요. 잠시 뒤에 다시 물어봐 주세요 — 계속되면 설정 > AI 엔진에서 상태를 확인해 주세요."
        elif self.reg.kind in NON_WORK_KINDS or self.reg.kind == "statement" or self.turn_read.act == "greeting":
            # v0.14 문맥형 말(지적·비꼼·자랑·선택·경험·기분)은 AI 답이 걸러져도 근거 있는 이브의 짧은 반응으로
            rr = self._context_answer(q, origin, rules_only=True)
            if rr:
                rr.engine = "rules"
                return rr
            if self.turn_read.act == "greeting":
                return Reply(self.phrases.pick(time_greeting_key(time.localtime().tm_hour), addr=self.address()), intent="greeting",
                             engine="rules", origin=origin)
            # v0.13 일상 말에 "확실한 답을 만들지 못했어요"는 어색함 — 짧은 맞장구로 (질문이 아니므로 정보를 지어내지 않음)
            return Reply(self.phrases.pick("backchannel"), intent="backchannel", engine="rules", origin=origin)
        else:
            say = "이 질문엔 지금 확실한 답을 만들지 못했어요. 조금 다르게 물어봐 주시면 다시 생각해 볼게요."
        if self.kb:
            say = self._kb_text(" 자세한 설명은 AI 엔진이 돌아오면 이어서 할게요.")
        return Reply(say, intent="engine_down", engine="rules", origin=origin)

    def fallback_reply(self, q: str | None = None, origin: str | None = None) -> Reply | None:
        """v0.14 AI 엔진이 시간 초과·무응답일 때 쓸 이브의 근거 있는 짧은 답 (없으면 None). 서버의 전체 시간 초과에서도 사용"""
        q = q if q is not None else (self.cur_q or "")
        origin = origin or self.hub.snapshot()["origin"]
        try:
            rr = self._context_answer(q, origin, rules_only=True)
        except Exception:  # noqa: BLE001
            rr = None
        fu = getattr(self, "_followup_asked", None)
        if rr is None and self.turn_read.act == "greeting":
            rr = Reply(self.phrases.pick(time_greeting_key(time.localtime().tm_hour), addr=self.address()), intent="greeting", origin=origin)
        if rr is None:
            return None
        if fu and not any(w in rr.text for w in fu.get("terms") or []):
            d = time.localtime(fu["due"])
            rr.text += f" 참, {d.tm_mon}/{d.tm_mday} {fu.get('gist') or fu['what'][:40]}, 어떻게 됐어요?"
        if time.time() - getattr(self, "_slow_note_t", 0) > 600:     # v0.15 같은 안내를 매번 붙이지 않음(10분에 한 번)
            rr.text += " (AI 엔진이 지금 느려서 짧게 답했어요.)"
            self._slow_note_t = time.time()
        rr.engine = "rules"
        return rr

    def _fallback(self, r: Reply, reason: str, errors: list):
        """내장 규칙 대화로 답한 이유를 정확히 기록 (화면에 표시)"""
        r.route = {"where": "rules", "provider": "내장 규칙 대화", "model": "", "reason": reason, "errors": errors}
        self.router.last_route = dict(r.route)

    def _with_interrupt(self, q: str) -> str:
        it = self.interrupted
        if not it or time.time() - it["t"] > 600:
            return q
        return (f"(참고: 직전 내 답변 '{it['said'][:120]}' 다음 부분은 사용자가 말을 끊어 전달되지 않았다. "
                f"전달 못 한 내용: '{it['rest'][:200]}'. 필요하면 자연스럽게 반영하라.)\n{q}")

    def _recent_openers(self) -> str:
        """최근 내 답의 첫마디·끝맺음 — 같은 틀을 반복하지 않도록 알려 줌"""
        prev = [m["content"] for m in self.short if m["role"] == "assistant"][-4:]
        if len(prev) < 2:
            return ""
        heads = [re.split(r"[.!?,]", p.strip())[0][:14] for p in prev if p.strip()]
        firsts = [h[:4] for h in heads]
        if len(set(firsts)) == len(firsts):          # 이미 다양하면 생략 (문맥을 짧게)
            return ""
        return ("[반복 피하기] 최근 내 답의 첫마디: " + " / ".join(f"'{h}'" for h in heads) +
                " — 이번 답은 다른 말로 시작하고, 같은 문장 틀·맺음말을 되풀이하지 마라. 바로 핵심부터 말해도 된다.")

    # ---------- 사용자 말투 학습 ----------
    def _observe_style(self, q: str):
        try:
            st = json.loads(self.memory.meta_get("style", "{}") or "{}")
        except ValueError:
            st = {}
        n = st.get("n", 0)
        a = 1 / min(n + 1, 30)                 # 최근 30턴 이동평균
        polite = 1.0 if re.search(r"(요|니다|니까|세요|십시오)[.?!~\s]*$", q) else 0.0
        st["polite"] = (1 - a) * st.get("polite", polite) + a * polite
        st["len"] = (1 - a) * st.get("len", len(q)) + a * len(q)
        st["laugh"] = (1 - a) * st.get("laugh", 0) + a * (1.0 if re.search(r"(ㅋㅋ|ㅎㅎ|하하|헐)", q) else 0.0)
        st["n"] = n + 1
        # v0.14 자주 쓰는 표현 (말버릇·추임새) — 알아듣는 데만 쓰고 따라 하지는 않음. 상위 40개만 유지
        ex = st.get("expr") or {}
        for w in set(re.findall(r"(?:^|\s)([가-힣]{2,5}(?:ㅋ+|ㅎ+|~)?)(?=[\s.!?~]|$)", q)):
            if w not in ("이브", "이브야", "그리고", "그런데", "오늘", "지금", "근데"):
                ex[w] = ex.get(w, 0) + 1
        st["expr"] = dict(sorted(ex.items(), key=lambda kv: -kv[1])[:40])
        self.memory.meta_set("style", json.dumps(st))

    def style_note(self) -> str:
        try:
            st = json.loads(self.memory.meta_get("style", "{}") or "{}")
        except ValueError:
            return ""
        if st.get("n", 0) < 6:
            return ""
        notes = []
        if st["polite"] < 0.35:
            notes.append("사용자는 주로 반말로 짧게 말한다 — 존댓말은 유지하되 딱딱하지 않게, 군더더기 없이")
        elif st["polite"] > 0.8:
            notes.append("사용자는 정중한 존댓말을 쓴다 — 예의 바르고 단정하게")
        if st["len"] < 14:
            notes.append("질문이 짧다 — 핵심부터 한두 문장")
        elif st["len"] > 60:
            notes.append("설명을 길게 하는 편이다 — 필요한 만큼 충분히 답해도 됨")
        if st.get("laugh", 0) > 0.25:
            notes.append("가벼운 농담을 받아 주는 편이다")
        freq = [w for w, c in sorted((st.get("expr") or {}).items(), key=lambda kv: -kv[1]) if c >= 4][:3]
        if freq:
            notes.append("자주 쓰는 말: " + ", ".join(f"'{w}'" for w in freq) + " (알아듣는 데만 쓰고 따라 하지 말 것)")
        return ("[사용자 대화 습관] " + "; ".join(notes)) if notes else ""

    def _count_turn(self):
        n = int(self.memory.meta_get("turns", 0) or 0) + 1
        self.memory.meta_set("turns", n)
        self.memory.meta_set("last_seen", time.time())

    # ---------- 1. 안전 ----------
    def _guard(self, q: str, origin: str) -> Reply | None:
        low = q.lower()
        if "시나리오" in low:
            return None
        m = re.search(CONTROL_VERBS, low)
        if m and m.group(0) == "멈춰" and len(re.sub(r"\W", "", low)) > 8 \
                and not re.search(r"(기체|드론|헬기|\d\s*번|비행|모터|프로펠러|프롭|x500|trx)", low):
            m = None                               # "영상이 가끔 멈춰" 는 기체 명령이 아님 (v0.12)
        fr = getattr(self, "frame", None)
        if m and fr is not None and fr.self_act and not re.search(r"(해|시켜|띄워|날려|올려|내려|바꿔)\s*(줘|주세요|줄래|봐)", low):
            if not is_question(q):
                self._self_ctrl = True             # 규칙 답이 모드·상태 수치만 읽지 않게(아래 _rules_answer), AI 에는 누가 하는지 알려 줌
                self.facts = (self.facts + " " if self.facts else "") + \
                    "사용자가 GCS 에서 직접 하겠다는 말이다 — 이브에게 내린 명령이 아니고 이브는 기체를 조작하지 않는다. 짧게 받고, 하고 나서 확인할 것 하나만."
            return None                            # v0.17 "일단 띄워볼게" = 사용자가 스스로 하겠다는 말 (명령 아님) → 위험 판단·조언으로
        if m:
            question = ("?", "어떻게", "방법", "절차", "언제", "왜", "가능", "까", "했어", "했나", "했니",
                        "중이", "중인", "됐", "되었", "상태", "했는지", "하는지", "뭐야", "무엇", "돼", "될",
                        "되잖", "되지", "되나", "되냐", "되겠", "괜찮", "도 되", "도되", "안 되", "안되")
            if any(w in low for w in question) and not re.search(r"(해|시켜)\s*줘", low):
                return None
            self.perms.request("vehicle.command", {"text": q}, "기체 제어 요청", lambda: "")
            return Reply(self.phrases.pick("refuse_control"), intent="control_refused", engine="guard", origin=origin)
        return None

    # ---------- 2. 대기 중 질문·승인 ----------
    def ask_user(self, question: str, on_yes, on_no=None, ttl: float = 90):
        self.pending_q = {"q": question, "yes": on_yes, "no": on_no, "until": time.time() + ttl}

    def _offer_steps(self, answer: str):
        """v0.16 계획 답의 번호 단계 → '할 일로 넣을까요?'에 '응'이면 실제로 할 일 목록에 추가 (권한 정책 그대로)"""
        found = re.findall(r"(?:^|\s)\d{1,2}[.)]\s+(.+?)(?=\s+\d{1,2}[.)]\s|\n|$)", answer)
        steps = [re.sub(r"\s*\((이브|EVE)\)\s*", " ", m).strip(" .") for m in found]
        steps = [re.split(r"\s+[—–-]\s+|:\s", x)[0][:60].strip() for x in steps if len(x) >= 4]
        if len(steps) < 2:
            # 번호 없이 말로 이은 답(작은 모델 실측: 번호 목록을 안 씀) — '먼저/그다음/마지막으로' 또는 할 일 동사가 있는 문장을 단계로
            sents = [x.strip() for x in re.split(r"(?<=[.!?])\s+", answer) if x.strip() and not x.strip().endswith("?")]
            act = [x for x in sents if re.search(r"(먼저|그다음|다음으로|마지막으로|첫째|둘째|셋째|정해|확인|준비|점검|예약|작성|보내|챙기|정리|신청|구매|교체|맞추)", x)
                   and not re.search(r"(모르|확인된\s*자료|제가\s*볼\s*수)", x)]
            steps = [_todo_phrase(x) for x in act][:6]
            steps = [x for x in steps if len(x) >= 4]
        w = getattr(self.eve, "work", None)
        if len(steps) < 2 or not w:
            return
        self._steps_offer = steps

        def yes():
            res = self.perms.request("todo.write", {"steps": steps}, f"할 일 {len(steps)}개 추가",
                                     lambda: len([w.todos.add(x, None, None, source="eve-plan") for x in steps]))
            if res["status"] != "done":
                return self._perm_msg(res)
            return f"할 일에 {len(steps)}개 넣었어요: " + ", ".join(f"'{x}'" for x in steps[:6]) + "."
        self.ask_user("단계를 할 일로 넣을까요?", yes, lambda: "알겠어요, 목록에는 넣지 않을게요.", ttl=600)

    def _answer_pending(self, q: str, origin: str) -> Reply | None:
        s = q.strip()
        ap = self.perms.latest_pending()
        if ap and (YES.match(s) or NO.match(s)):
            r = self.perms.decide(ap["id"], bool(YES.match(s)))
            self.eve.on_permission_decided(r)
            if r["status"] == "done":
                return Reply(f"승인 확인. {r.get('result') or '처리했습니다.'}", intent="approve", origin=origin)
            if r["status"] == "rejected":
                return Reply("알겠습니다. 하지 않을게요.", intent="approve", origin=origin)
            return Reply(f"처리하지 못했습니다: {r.get('reason')}", intent="approve", origin=origin)
        p = self.pending_q
        if not p or time.time() > p["until"]:
            self.pending_q = None
            return None
        if YES.match(s) or (getattr(self, "_steps_offer", None) and re.search(r"(할\s*일|투두|목록).{0,8}(넣|추가|등록)", s)):
            self.pending_q = None
            self._steps_offer = None
            msg = p["yes"]()
            return Reply(msg or self.phrases.pick("ack"), intent="pending_yes", origin=origin)
        if NO.match(s):
            self.pending_q = None
            msg = p["no"]() if p.get("no") else None
            return Reply(msg or "알겠습니다.", intent="pending_no", origin=origin)
        return None

    # ---------- v0.11 사용자가 알려 준 일 ----------
    def _ctx_lines(self) -> list[str]:
        """v0.14 이번 턴에 AI 에게 줄 문맥 메모(이브만 봄): 계획→결과 연결, 이브의 선택, 이브에 대한 지적, 후속 질문 거리"""
        return list(getattr(self, "_ctx", []) or [])

    def _context_answer(self, q: str, origin: str, rules_only: bool = False) -> Reply | None:
        """v0.14 문맥형 결 — 낱말 하나가 아니라 '누구에게·무엇에 대한 말인가'에 맞는 근거를 준비.
        AI 가 있으면 근거만 메모로 넘기고 말은 AI 가(인격 유지), 없으면 근거로 짧게 직접 답함 (미리 써 둔 농담 없음)."""
        if not rules_only:
            self._ctx = []
        k = self.reg.kind
        ai = self.llm_ok and not rules_only
        small = ai and self._answering_small()      # 이번 턴에 답할 모델이 작은 모델이면: 선택·지적·경험·기분·비꼼·자랑·관계 질문은 이브가 근거로 직접 (실측: 1.7B 가 흐리거나 지어냄)
        if not rules_only and k not in ("joke", "tease", "nonsense", "irony", "banter_reply"):
            # v0.16 정보 부족 인식: 답에 필요한 정보 중 이브에게 없는 것을 가려 '[모르는 것]'으로 넘김 (지어내지 않게)
            try:
                rel = self.plans.related(q) if is_question(q) else []
                mh = len(self.memory.search(q, 3)) if self.perms.policy("memory.read") == "allow" else 0
                rep = assess_gaps(q, snap=self.hub.snapshot(), mem_hits=mh, plans=rel, reminders=self.memory.reminders(),
                                  kb_hit=bool(getattr(self, "kb", None)), is_q=is_question(q))
            except Exception:  # noqa: BLE001
                rep = None
            self.gaps = rep
            if rep and rep.gaps and not rep.core:
                self._ctx.append(rep.memo())
        self._plan_request = False
        if not rules_only and ai and is_plan_request(q) and k not in ("joke", "tease", "nonsense", "irony"):
            # v0.16 복잡한 요청 → 단계 계획. 근거(열린 계획·할 일·기억)는 이브가 모아 주고, 단계는 AI 가 상황에 맞게
            self._plan_request = True
            known = []
            try:
                known += [self.plans.describe(p) for p in self.plans.related(q)[:3]]
                w = getattr(self.eve, "work", None)
                if w:
                    known += [f"열린 할 일: {t['text']}" for t in w.todos.list("open")[:5]]
            except Exception:  # noqa: BLE001
                pass
            self._plan_known = known
            self._ctx.append("[계획 요청 — 말하기 규칙의 '번호 목록 금지'는 이번 답에만 예외: 번호 목록(1. 2. 3.)으로 3~6단계, 단계마다 한 줄. 순서의 이유가 있으면 짧게. 이브가 직접 할 수 있는 단계(알림·할 일·초안·기록 정리)는 '(이브)'로 표시. "
                             "확인되지 않은 정보가 필요한 단계는 '확인' 단계로 둘 것. 마지막에 '할 일로 넣어 둘까요?'처럼 한 번만 제안]"
                             + ("\n[이미 아는 것] " + "; ".join(known) if known else ""))
        if not rules_only:
            pf = getattr(self, "_pending_field", None)
            self._pending_field = None
            if pf and time.time() - pf[1] < 300 and self.reg.literal and not is_question(q) and len(q) <= 40 \
                    and self.perms.policy("memory.write") != "deny":
                # v0.14 "내 직책이 뭐라고 했지?" → "들은 적 없어요" 다음 말 "아니 그거 아니고 비행시험 총괄이야" = 그 답
                val = re.sub(r"^(아니|아뇨|아니야|그게\s*아니라|그거\s*아니고|아니고|음|그러니까|내\s*직책은|직책은)[,\s]*", "", q.strip())
                val = re.sub(r"^(그거\s*아니고|아니고)[,\s]*", "", val)
                val = re.sub(r"\s*(이야|야|이에요|예요|입니다|이고요|임|이지)[.!~]*$", "", val).strip()
                if 2 <= len(val) <= 25:
                    self._save_memory({"kind": "profile", "key": "profile:role", "text": f"사용자 직책·역할: {val}",
                                       "importance": 0.9, "field": "role", "evidence": q[:200]}, source="user")
                    self.reg.memory = "skip"
                    return Reply(f"{val}, 기억해 둘게요.", intent="memory_profile", origin=origin)
        if self._plan_hit:
            self._ctx.append(self.plans.memo(self._plan_hit))
        if not rules_only:
            im = self.intents.memo() if getattr(self, "intents", None) else ""
            if im:
                self._ctx.append(im)
            # v0.15 생략된 대상·이전 결과 — 지금 말과 관련된 계획 기록을 함께 줌 ("다음 주 편대 비행 언제로 잡지?" → 바람 때문에 미뤄졌던 기록)
            if not self._plan_hit and is_question(q):
                rel = self.plans.related(q)
                if rel:
                    self._ctx.append("관련 계획 기록: " + "; ".join(self.plans.describe(p) for p in rel))
            if is_question(q) and re.search(r"(언제|날짜|날|잡|일정|괜찮을까|해도\s*될까)", q) and re.search(r"(비행|시험|테스트|실증|촬영|편대)", q):
                self._ctx.append("이브는 실제 기상 예보·공역 정보에 접근할 수 없다 — 날짜나 날씨를 확정해 말하지 말고, 확인할 순서·조건을 제안할 것")
        self._is_plan = self.reg.literal and self.plans.looks_like_plan(q) and not is_question(q)
        if self._is_plan and k not in ("instruction", "urgent"):
            w = self.plans.when_text(q)
            from ..mind.plans import gist as _gist
            self._ctx.append(f"사용자가 앞으로의 계획을 알려 줬다: {_gist(q)}" + (f" — 날짜는 {w}(이 날짜·시각을 바꾸지 말 것)" if w else "")
                             + ". 기록해 두겠다고 짧게 받고, 필요하면 한마디. 지금 기체 수치나 날씨를 지어내 붙이지 말 것.")
            if not ai or self._compact_for_local():
                return Reply(f"알겠어요. {w + ' ' if w else ''}{_gist(q)}, 기록해 둘게요.", intent="noted", origin=origin)
            return None
        if k == "light_choice" and self._choice:
            c = self._choice
            self._ctx.append(f"이브의 선택(고정 — 바꾸지 말 것): {c['pick']}" + (f" (기준: {c['why']})" if c["why"] else "")
                             + (f" — 사용자가 {c['open']} 메뉴를 물었고 이브가 오늘은 이걸 고름" if c.get("open") else "")
                             + (" — 전에도 같은 걸 골랐다" if c["again"] else "") + ". 분석하거나 판단을 미루지 말고 하나를 골라 한 줄로.")
            if not ai or small:
                why = f" {c['why'].rstrip('쪽').strip()} 쪽이라서요." if c["why"] else ""
                p = c["pick"]
                last = (p or " ")[-1]
                yo = "이요" if ("가" <= last <= "힣" and (ord(last) - 0xAC00) % 28) else "요"
                if c.get("open"):
                    return Reply(f"오늘 {c['open']}은 {p} 어때요? 저라면 그걸로 할게요.", intent="choice", origin=origin)
                return Reply(f"저는 {p}{yo}.{why}" + (" 지난번에도 그랬잖아요." if c["again"] else ""), intent="choice", origin=origin)
            return None
        if k == "feedback_eve":
            mk = self.cog.self.recent_mistakes(2)
            slipped = "eve_slipped" in self.reg.signals
            self._ctx.append(("최근 정정받은 이브의 답: " + "; ".join(mk)) if mk else "기록상 최근에 정정받은 이브의 답은 없다")
            self._ctx.append("방어하거나 감정이 상한 척하지 말고, 어떤 점이 이상했는지 한 번 물을 것."
                             + (" 최근에 실제로 헛디딘 적이 있으니 그걸 먼저 인정할 것." if slipped else ""))
            if not ai or small:
                if mk:
                    say = f"최근에 제가 바로잡은 게 있긴 해요 — {mk[0][:60]}. 어떤 부분이 이상했어요?"
                elif re.search(r"(말이\s*(좀\s*)?(많|늘)|수다)", q):
                    say = self.phrases.pick("ctx_fb_talky")
                elif slipped:
                    say = "방금 답이 엇나갔죠. 어느 부분인지 짚어 주시면 바로 고칠게요."
                else:
                    say = self.phrases.pick("ctx_fb_odd")
                return Reply(say, intent="self_check", origin=origin)
            return None
        if k == "challenge":
            obj = re.search(r"(보고서|문서|발표\s*자료|자료|코드|메일|계획서|기획서|회의록|일지)", q)
            self._ctx.append("이 말은 비꼼·도발이다. 실제 작업 지시가 아니므로 아무 작업도 시작하지 않았다 "
                             "(진짜로 맡길 거면 초안은 만들 수 있다는 정도만, 한 문장으로).")
            if not ai or small:
                o = obj.group(1) if obj else "그 일"
                from ..memory import _eul
                eun = o + ("은" if _eul(o).endswith("을") else "는")
                return Reply(self.phrases.pick("ctx_challenge", obj=o, obj_eun=eun), intent="banter", origin=origin)
            return None
        if k == "boast":
            if not ai or small:
                return Reply(self.phrases.pick("ctx_boast"), intent="banter", origin=origin)
            return None
        if k == "about_us":
            rel = self.cog.relation
            try:
                n = int(self.memory.meta_get("turns", 0) or 0)
            except ValueError:
                n = 0
            facts = f"지금까지 대화 약 {n}턴" if n else ""
            tp = rel.top_topics(2)
            if tp:
                facts += (", " if facts else "") + "자주 다룬 주제(대화 빈도로 본 추정): " + ", ".join(map(str, tp))
            if facts:
                self._ctx.append("함께 일한 기록: " + facts + ". 감정이 있다고 하지 말고 이 기록에서 나온 솔직한 한마디로.")
            if not ai or small:
                return Reply(self.phrases.pick("ctx_about_us_old" if n >= 30 else "ctx_about_us_new"), intent="about_us", origin=origin)
            return None
        if k == "experience":
            eff = "effort" in self.reg.signals
            if not self._plan_hit:
                self._ctx.append("사용자가 한 일을 들려줬다. 기체 데이터·업무 지시 없이, 수고나 결과에 먼저 반응."
                                 + (" 오래·힘들게 한 일이다." if eff else ""))
            if not ai or small:
                p = self._plan_hit
                if p:
                    lead = {"성공": "잘 됐네요. 뭐가 제일 컸어요?", "잘 안 됨": "아쉽네요. 원인은 좀 보였어요?",
                            "미뤄짐·취소": "미뤄졌군요. " + ("새 날짜로 다시 적어 둘게요." if any(x["status"] == "open" and x is not p and
                                                                                         x.get("gist") == p.get("gist") for x in self.plans.items)
                                                       else "날짜 다시 잡히면 알려 주세요.")}.get(p["outcome"], "그랬군요. 어땠어요?")
                    d = time.localtime(p["said"])
                    return Reply(f"{d.tm_mon}/{d.tm_mday}에 말씀하신 {p.get('gist') or p['what'][:40]} 말이죠? {lead}",
                                 intent="plan_outcome", origin=origin)
                if "bad_outcome" in self.reg.signals:
                    return Reply(self.phrases.pick("ctx_exp_bad"), intent="experience", origin=origin)
                if eff:
                    m = re.search(r"(하루\s*종일|밤새|새벽까지|늦게까지|몇\s*시간|\S+\s*시간)", q)
                    return Reply(self.phrases.pick("ctx_exp_effort", what=(m.group(1) if m else "그만큼")), intent="experience", origin=origin)
                return Reply(self.phrases.pick("ctx_exp"), intent="experience", origin=origin)
            return None
        if is_question(q) and re.search(r"(기분|힘들|우울|속상|짜증|꿀꿀|최악).{0,14}(했지|했더라|했다고|했었지|그랬지)", q):
            # v0.14 "어제 뭐 때문에 기분 안 좋았다고 했지?" — 감정 상태는 일부러 기록하지 않음(개인정보). 기록된 일만, 없으면 솔직히
            say = "기분 얘기는 일부러 따로 적어 두지 않아요. 무슨 일이었는지 다시 말해 주시면 들을게요."
            fact = ("이브는 사용자의 감정 상태를 기억에 저장하지 않는다(개인정보 보호). 관련 기억이 메모에 있으면 그 일만 말하고, "
                    "없으면 저장하지 않는다고 솔직히 말할 것 — 지어내지 말 것.")
            return Reply(say, intent="memory_feeling", origin=origin) if (not ai or small) else self._via_ai(
                Reply(say, intent="memory_feeling", origin=origin), fact)
        if is_question(q) and re.search(r"(언제|날짜|잡|일정)", q):
            rel = self.plans.related(q)
            moved = next((p for p in rel if p["status"] == "moved"), None)
            opn = next((p for p in rel if p["status"] == "open"), None)
            if moved or opn:
                parts = []
                if moved and moved.get("outcome_text"):
                    why = re.sub(r"\s*(다음\s*주로|다음으로)?\s*(미뤘|미뤄졌|연기했|취소했)\S*.*$", "", moved["outcome_text"]).strip(" ,.")
                    why = re.sub(r"^(아\s*)?(그거|그건)\s*", "", why).strip()
                    parts.append(f"지난번엔 {why} 미뤄졌고" if why else "지난번에 한 번 미뤄졌고")
                from ..mind.plans import _day
                schedule = re.search(r"(언제로|잡(을까|는\s*게|으면|아야)|정할까|정하는\s*게|언제가\s*좋|다시\s*잡)", q)
                if opn and not schedule:          # '날짜 언제였지?' — 기록된 날짜만 (조언을 붙이지 않음)
                    r_ = Reply(f"{opn.get('gist') or opn['what']}, {_day(opn['due'])}로 잡혀 있어요.", intent="plan_recall", origin=origin)
                    return r_ if (not ai or small) else self._via_ai(r_, f"기록된 계획: {self.plans.describe(opn)}. 이 날짜를 그대로 말할 것.")
                if opn:
                    parts.append(f"지금 기록엔 {_day(opn['due'])}로 잡혀 있어요")
                elif parts:
                    parts[-1] = re.sub(r"미뤄졌고$", "미뤄졌어요", parts[-1])
                lead = ", ".join(parts)
                flight = re.search(r"(비행|시험|실증|테스트|촬영)", q + " " + " ".join(p.get("what", "") for p in rel))
                tail = (" 이번엔 기상 조건부터 확인하고 날짜를 확정하죠. 예보는 제가 직접 볼 수 없어서 날짜를 정해 드리진 못해요."
                        if flight else " 날짜는 정하시면 그대로 적어 둘게요.")
                r_ = Reply(f"{lead}.{tail}", intent="plan_advice", origin=origin)
                if not ai or small:
                    return r_
                # v0.15 큰 모델: 근거(지난 결과·기록 날짜·기상 정보 없음)는 이브가 정하고 말은 AI 가 — 3차 실측 E4B 가 연기 이유를 쓰지 않고 '요일 선호'만 물음
                fact = ("관련 계획 기록: " + "; ".join(self.plans.describe(p) for p in rel) + ". 이브는 기상 예보를 볼 수 없다. "
                        "지난 결과(연기 이유)를 근거로 이번에 먼저 확인할 것을 말하고, 확인되지 않은 날씨·날짜를 확정하지 말 것.")
                return self._via_ai(r_, fact)
        if k == "emotional" and "mood" in self.reg.signals and (not ai or small):
            return Reply(self.phrases.pick("ctx_mood_pos" if self.reg.memory == "fact" else "ctx_mood_neg"), intent="mood", origin=origin)
        if k in ("tease", "joke", "nonsense", "irony", "exaggeration", "banter_reply") and not ai and not self.rules.active \
                and not is_question(q):
            # AI 가 없을 때 장난에 '이해하지 못했어요'는 어색함 — 짧은 맞장구만 (미리 써 둔 농담 없음)
            return Reply(self.phrases.pick("backchannel"), intent="banter", origin=origin)
        if self._plan_hit and (not ai or small):
            p = self._plan_hit
            lead = {"성공": "잘 됐네요.", "잘 안 됨": "아쉽네요.", "미뤄짐·취소": "미뤄졌군요."}.get(p["outcome"], "")
            again = any(x["status"] == "open" and x is not p and x.get("gist") == p.get("gist") for x in self.plans.items)
            return Reply(f"{p.get('gist') or p['what'][:40]} 말씀이죠? {lead} " + ("새 날짜로 다시 적어 둘게요." if again else "결과도 기록에 붙여 둘게요."),
                         intent="plan_outcome", origin=origin)
        # 대화 중에 얹는 후속 질문 — 가벼운 대화·인사일 때만, 한도·반응 학습은 능동 대화와 같이
        if k in ("small_talk",) or self.turn_read.act in ("greeting", "smalltalk", "backchannel"):
            fu = self.plans.due_followups()
            if fu and not self.rules.active:
                ok, _ = self.initiative.allowed("plan_followup", busy=self._busy_reason(), in_reply=True)
                if ok:
                    p = fu[0]
                    self._ctx.append(self.plans.followup_line(p))
                    self.plans.mark_asked(p)
                    self.initiative.mark("plan_followup", f"plan:{p['id']}", p["what"])
                    self._followup_asked = p
                    if (not ai or small) and self.turn_read.act == "greeting":
                        d = time.localtime(p["due"])
                        return Reply(f"{self.phrases.pick(time_greeting_key(time.localtime().tm_hour), addr=self.address())} 참, {d.tm_mon}/{d.tm_mday} {p.get('gist') or p['what'][:40]}, 어떻게 됐어요?",
                                     intent="followup", origin=origin)
        return None

    async def _multi_commands(self, origin: str) -> Reply | None:
        """v0.15 지시가 여러 개인 말 — 이브가 바로 실행할 수 있는 것(알림·할 일·기억·작업)은 각각 실행하고 결과를 함께.
        바로 할 수 없는 것은 했다고 하지 않고 따로 말해 달라고 함. 하나도 못 하면 None(일반 처리로)"""
        done, left = [], []
        for p in self.intents.commands:
            seg = p.text
            seg2 = seg if re.search(r"(줘|주세요|해\s*놔|해\s*둬)\s*[.!?]?$", seg) else _as_request(seg)
            rr = self._reminder_cmd(seg2, origin) or self._memory_cmd(seg2, origin)
            if rr is None:
                try:
                    rr = await self._work_cmd(seg2, origin)
                except Exception:  # noqa: BLE001
                    rr = None
            rr = rr or self._builtin_command(seg2, origin)
            (done if rr else left).append(rr.text if rr else seg)
        if not done:
            return None
        txt = " ".join(done)
        if left:
            txt += " " + ", ".join(f"'{x[:30]}'" for x in left) + "는 제가 바로 처리할 수 있는 요청이 아니라 하지 않았어요. 따로 말씀해 주세요."
        return Reply(txt, intent="multi", origin=origin)

    def _busy_reason(self) -> str:
        pr = getattr(self.eve, "proactive", None)
        try:
            return (pr.focus_reason() if pr else "") or ("비행 중" if any(v.get("armed") for v in self.hub.snapshot()["vehicles"]) else "")
        except Exception:  # noqa: BLE001
            return ""

    def _statement_ack(self, q: str, origin: str) -> Reply | None:
        """'2차 시험은 화성에서 하기로 했어', '1번 GPS가 튀어서 안테나 옮겨 보기로 했어' 같은 말은 질문이 아니라 알림 —
        기체 데이터를 읊지 않고, 기록한 뒤 짧게 받음(큰 모델은 관련 한마디를 덧붙일 수 있음)"""
        if is_question(q) or (self.pending_q and len(q) <= 12) or re.search(r"((줘|주세요|줄래|주실래)(\s|[.?!~]|$)|추가|기억해)", q):
            return None
        if not self.reg.literal or self.reg.memory != "fact":   # v0.13 농담·반어·헛소리는 기록하지 않음
            return None
        if parse_correction(q):
            return None
        found = [f for f in extract(q) if f["kind"] == "episode" or (f["kind"] == "profile" and f.get("field") == "name"
                                                                       and not re.search(r"이름은", q))]
        if not found or (len(found) == 1 and found[0].get("field") == "name" and re.search(r"(불러|호칭)", q)):
            return None
        for f in found:                          # 이름은 바로 프로필에 (다른 경로를 거치지 않으므로 여기서 저장)
            if f.get("field") == "name" and self.perms.policy("memory.write") != "deny":
                self._save_memory({**f, "evidence": q[:200]}, source="user")
        kinds = {re.match(r"\[([^\]]+)\]", f["text"]).group(1) if f["kind"] == "episode" else f.get("field") or "profile" for f in found}
        name = next((f.get("value") for f in found if f.get("field") == "name"), None)
        if self._compact_for_local() or not self.llm_ok:
            if name:
                say = f"반가워요, {name}님. 기억해 둘게요."
            elif any("기술 문제" in k for k in kinds):
                say = "알겠어요. 그 증상은 기록해 둘게요. 언제 그러는지 패턴이 보이면 원인 좁히기가 쉬워져요."
            elif "결정" in kinds or any("결정" in k for k in kinds):
                say = "알겠어요. 그렇게 정한 걸로 기록해 둘게요."
            elif "일정" in kinds:
                due = next((m.group(1) for f in found for m in [re.search(r"기한: ([^)]+\))", f["text"])] if m), "")
                say = f"알겠어요. {due + ' ' if due else ''}일정으로 적어 둘게요."
            else:
                say = "알겠어요. 새로 맡은 일로 기록해 둘게요."
            if re.match(r"(이브\S*\s*)?(안녕|하이|좋은\s*아침|굿모닝)", q):
                say = "안녕하세요. " + say[len("알겠어요. "):]
            return Reply(say, intent="noted", origin=origin)
        facts = ("사용자가 알려 준 내용이다(질문 아님): " + " / ".join(re.sub(r"\s*\(말한 날: [\d-]+\)$", "", f["text"]).replace("(말한 날: ", "(") for f in found) +
                 ". 기록해 둔다고 짧게 받고, 도움이 될 한마디가 있으면 하나만(없으면 생략). 기체 수치를 나열하지 말 것.")
        return self._via_ai(Reply("알겠어요. 기록해 둘게요.", intent="noted", origin=origin), facts)

    # ---------- v0.11 문서 속 사실 확인 ----------
    DOC_REF = re.compile(r"((\d+\s*차|지난|저번|그때|오리건|실증)\s*(비행)?\s*(시험|실증|결과|보고서|때|정산)|보고서에|문서에|결과\s*보고)")
    DOC_KEYS = ("통신 끊김", "끊김", "풍속", "바람", "비행", "위성", "GPS", "배터리", "사고", "고장", "기체", "장소", "인원", "비용", "금액", "합계")

    async def _doc_fact(self, q: str, origin: str) -> Reply | None:
        """과거 시험·문서 내용을 묻는 질문 → 허용 폴더 문서를 찾아 그 문장을 근거로 (실시간 기체 데이터와 섞지 않음)"""
        w = getattr(self.eve, "work", None)
        if not w or not self.DOC_REF.search(q) or self.perms.policy("file.read") != "allow":
            return None
        if re.search(r"(해\s*줘|찾아|요약|비교|써\s*줘|작성|열어|정리)", q) or not is_question(q):
            return None
        m = re.search(r"(\d+)\s*차", q)
        name_q = (f"{m.group(1)}차 " if m else "") + next((k for k in ("비행시험", "시험", "실증", "보고서", "정산") if k in q), "")
        try:
            hits = await asyncio.to_thread(w.files.search, name_q.strip(), None, None, 5, False)
            from ..work.files import DOC_EXT
            hits = [h for h in hits if Path(h["path"]).suffix.lower() in DOC_EXT and not re.match(r"\d{8}\s", h["name"])]
            if not hits:
                return None
            d = await asyncio.to_thread(w.files.read, hits[0]["path"])
        except Exception:  # noqa: BLE001
            return None
        keys = [k for k in self.DOC_KEYS if k.lower() in q.lower()] or ["결과"]
        sents = [x.strip() for x in re.split(r"(?<=[.!?\n])\s*", d["text"]) if x.strip()]
        found = [x for x in sents if any(k.lower() in x.lower() for k in keys)][:3]
        if not found:
            return None
        name = Path(d["name"]).stem
        facts = f"[문서 {d['name']}에 적힌 내용] " + " ".join(found)
        lead = ""
        # 사용자 말과 문서가 다르면 먼저 짚음 ("한 번도 없었지?" ↔ 문서 '끊김 2회')
        if re.search(r"(한\s*번도|전혀|하나도)\s*(없|안)|없었지|없었잖", q):
            for k in keys:
                mm = re.search(re.escape(k) + r"\s*(\d+)\s*(회|번|건|개)", " ".join(found))
                if mm and int(mm.group(1)) > 0:
                    lead = f"문서에는 {k} {mm.group(1)}{mm.group(2)}로 적혀 있어요."
                    break
        if not lead:                     # "최대 풍속 8m/s였지?" ↔ 문서 '최대 풍속 6m/s' → 다르다고 먼저 짚음
            joined = " ".join(found)
            for k in keys:
                pat = re.escape(k) + r"\D{0,6}?(\d+(?:\.\d+)?)\s*(m/s|회|번|%|개|대|분|건|명|원)?"
                mq, md = re.search(pat, q), re.search(pat, joined)
                if mq and md and float(mq.group(1)) != float(md.group(1)):
                    unit = md.group(2) or mq.group(2) or ""
                    lead = f"문서에는 {k} {md.group(1)}{unit}로 적혀 있어요. {mq.group(1)}{mq.group(2) or unit}가 아니에요."
                    break
        text = (lead + " " if lead else "") + f"{name} 기준으로는 " + " ".join(found)
        self.facts_reply = None
        r = Reply(to_haeyo(text.strip()), intent="doc_fact", origin=origin)
        if self._compact_for_local() or not self.llm_ok:
            return r
        return self._via_ai(r, facts + (f" 사용자 말과 다른 점을 먼저 짚을 것: {lead}" if lead else "") +
                            " 실시간 기체 데이터가 아니라 문서 기록이라는 점을 분명히.")

    # ---------- v0.10 대화 흐름 ----------
    def _cleared_note(self) -> str:
        """최근 5분 안에 해제된 경고 — AI 가 지난 대화만 보고 '지금도 끊겨 있다'고 말하지 않게 (v0.12 실측)"""
        rc = [(a, t) for a, t in getattr(self.rules, "recent_cleared", []) if time.time() - t < 300 and a.key not in self.rules.active]
        if not rc:
            return ""
        return "최근 해제된 경고(지금은 해당 없음): " + "; ".join(f"{a.text} — {int(time.time() - t)}초 전 해제" for a, t in rc[-3:])

    def _why_alert(self, q: str, origin: str, snap: dict) -> Reply | None:
        """원인 분석 (엔지니어) — v0.12: 다른 명령·상태 답보다 먼저 확인 (실측: '2번은 왜 그래?'가 상태 질문으로 잡혀 AI 가 자유롭게 답함)"""
        s = q.strip()
        last_a = next((m["content"] for m in reversed(self.short) if m["role"] == "assistant"), "")
        # v0.12: 앞 답의 낱말에 기대지 않음(실측: 중간 모델이 '통신 확인 필요'라고 답한 뒤 "2번은 왜 그래?"가 원인 분석으로 안 잡힘)
        pv = self._pick_vehicle(s, snap.get("vehicles", []))
        alert_vids = {v for a in self.rules.active.values() for v in (a.vids or [])}
        if re.search(r"(너|넌|네가|니가|이브|이름|내가|나는|난\s|날씨|추워|더워|점심|저녁|커피|회식|졸려|피곤)", s):
            return None                            # 이브·사용자·일상에 대한 '왜'는 기체 원인 분석이 아님
        follow_why = bool(self.rules.active) and len(s) <= 16 and (
            re.search(r"(경고|위험|복귀|착륙|불량|낮|부족|끊|수신|통신|확인)", last_a) or (pv and pv.get("vid") in alert_vids)
            or not pv)
        if not self.rules.active and len(s) <= 16 and re.search(r"(왜|원인|이유|뭐\s*때문)", s):
            rc = [(a, t) for a, t in getattr(self.rules, "recent_cleared", []) if time.time() - t < 300
                  and (not pv or pv.get("vid") in (a.vids or []))]
            if rc:                                 # v0.12: 물어보는 사이 경고가 해제됨 → 지금 데이터 기준임을 먼저 밝힘
                from ..cog.diagnose import diagnose
                a, t = rc[-1]
                d = diagnose(s, snap, [a], pv, getattr(self.eve, "limits", None))
                head = f"'{a.text}' 경고는 {int(time.time() - t)}초 전에 해제됐어요 — 아래 관측값은 지금 값이에요. "
                return Reply(head + (d or "지금 데이터로는 원인을 확인할 수 없어요. 반복되면 로그부터 확인해 보세요."),
                             intent="diagnose", origin=origin)
        if re.search(r"(왜|원인|이유|뭐\s*때문)", s) and (follow_why or re.search(
                r"(경고|문제|이상|떨어|불안정|끊|약해|흔들|배터리|gps|위성|통신|바람|자세)", s, re.I)):
            from ..cog.diagnose import diagnose
            d = diagnose(s, snap, list(self.rules.active.values()), self._pick_vehicle(s, snap.get("vehicles", [])),
                         getattr(self.eve, "limits", None))
            if d:
                # v0.11: 원인 분석은 '관측값/근거 있는 후보/일반 후보/확인 항목' 구분이 핵심 → 모델 크기와 관계없이 이브의 분석 그대로
                # (시험에서 중간 크기 모델이 이 구분을 한 문장으로 뭉개 버림)
                return Reply(d, intent="diagnose", origin=origin)
        return None

    def _flow_cmd(self, q: str, origin: str, snap: dict) -> Reply | None:
        s = q.strip()
        p = self.settings.get("proactive") or {}
        w = getattr(self.eve, "work", None)
        # 방해 금지
        m = re.search(r"(\d+)\s*(분|시간)\s*(동안|만)?\s*.*(조용|방해|말\s*걸지|집중)", s)
        if m or re.search(r"(방해\s*(하지\s*마|금지)|조용히\s*(해|있어)|말\s*걸지\s*마|집중\s*(좀\s*)?할게|회의\s*들어가)", s):
            if re.search(r"(해제|풀어|끝|이제\s*(말해|괜찮))", s):
                self.settings.update({"proactive": {"dnd_until": 0}})
                return Reply("방해 금지를 풀었어요.", intent="dnd", origin=origin)
            mins = (int(m.group(1)) * (60 if m.group(2) == "시간" else 1)) if m else 60
            mins = max(5, min(mins, 600))
            until = time.time() + mins * 60
            self.settings.update({"proactive": {"dnd_until": until}})
            self.eve.perms.log("executed", "settings.change", {"dnd_min": mins}, "방해 금지", "user")
            return Reply(f"알겠어요. {kt('%H시 %M분', until)}까지는 먼저 말 걸지 않을게요. 위험한 비행 경고만 알려 드려요.",
                         intent="dnd", origin=origin)
        if re.search(r"(방해\s*금지\s*(해제|풀어|꺼)|이제\s*말\s*걸어도|조용히\s*안\s*해도)", s):
            self.settings.update({"proactive": {"dnd_until": 0}})
            return Reply("방해 금지를 풀었어요.", intent="dnd", origin=origin)
        # 업무 종료 정리
        if w and re.search(r"(퇴근|오늘\s*(한\s*일|업무)?\s*정리|하루\s*정리|업무\s*마무리|오늘\s*뭐\s*했)", s) and \
                not re.search(r"(퇴근\s*하고\s*싶|퇴근\s*시켜\s*줘|퇴근\s*언제|집\s*가고\s*싶|퇴근\s*하면\s*좋겠)", s):
            # v0.17 "퇴근하고 싶다"는 바람(기분) — 업무 정리 요청이 아님 (처음 보는 문장 시험 실측)
            from ..work.briefing import wrapup
            facts = wrapup(self.eve, w)
            if re.search(r"퇴근", s):
                facts += " 퇴근 인사는 짧게."
            asyncio.ensure_future(self.summarize_session())
            return self._via_ai(Reply(facts.replace(" 퇴근 인사는 짧게.", "") + (" 수고하셨어요." if "퇴근" in s else ""),
                                      intent="wrapup", origin=origin), facts)
        # 어제 하던 일 이어서
        if w and CONTINUE_WORK.search(s) and not (self.threads.find_return(s) and terms_overlap(self.threads, s)):
            from ..work.briefing import continuation
            facts = continuation(self.eve, w)
            if not facts:
                return Reply("이어서 할 만한 기록이 없어요. 업무 정리나 멈춘 작업, 할 일이 남아 있지 않네요. 무엇부터 할지 말씀해 주세요.",
                             intent="continue", origin=origin)
            un = w.store.unfinished()
            if un:
                req = un[-1].request
                self.ask_user(f"멈춘 작업 '{un[-1].title}'을 다시 할까요?", lambda: (self.eve.proactive._work_later("멈춘 작업 다시 해줘"),
                                                                              "다시 계획할게요.")[1])
                facts += " 다시 할까요?"
            return self._via_ai(Reply(facts, intent="continue", origin=origin), facts)
        # v0.11 가정한 배터리 잔량 판단 ("배터리 25%면 아직 여유 있지?") — 기체별 기준과 출처로, 안전 보장 없이
        mb = re.search(r"(배터리|잔량)\D{0,6}(\d{1,3})\s*(%|퍼)\s*(정도|쯤)?\s*(면|이면|라면|이라면|일\s*때)", s)
        if mb:
            p_ = int(mb.group(2))
            lims = getattr(self.eve, "limits", None)
            pv = self._pick_vehicle(s, snap.get("vehicles", []))
            from ..limits import defaults
            L = lims.for_vehicle(pv.get("vid") if pv else None, s) if lims else defaults()
            src = lims.source_of(L, "battery_low_pct") if lims else L["source"]
            lo, cr, rs = L["battery_low_pct"], L["battery_critical_pct"], L["return_reserve_pct"]
            if p_ <= cr:
                say = f"배터리 {p_}%면 위험 기준({cr:g}%) 이하라, 바로 복귀나 착륙을 판단할 때예요."
            elif p_ <= lo:
                say = (f"배터리 {p_}%면 주의 기준({lo:g}%) 아래예요. 복귀 거리가 짧아도 바람이나 기체 상태에 따라 소모가 달라지니, "
                       "저는 지금 복귀를 시작하는 쪽을 권해요.")
            else:
                say = f"배터리 {p_}%면 주의 기준({lo:g}%)보다는 위예요. 복귀에 쓸 양과 여유 {rs:g}%를 남기는 범위에서만 이어 가세요."
            say += f" 기준은 {src}이고, 이건 기준 비교일 뿐 안전을 보장하는 판단은 아니에요."
            return Reply(say, intent="assess", origin=origin)          # 비행 판단은 모델과 관계없이 계산 결과 그대로
        # 목표 확인 (기억에 있는 목표를 그대로 — 꾸며내지 않음)
        if re.search(r"목표", s) and re.search(r"(뭐|기억|였지|이었지|알아|맞지|\?)", s) and self.cog.goals:
            gs = self.cog.goals.current(3)
            if gs:
                lst = " / ".join(f"{g['text']} ({kt('%m/%d', g['created'])}에 말씀하심)" for g in gs)
                return self._via_ai(Reply(f"지금 기록된 목표는 {lst}예요.", intent="goal", origin=origin), f"기록된 목표: {lst}")
            return Reply("기록해 둔 목표는 아직 없어요. 알려 주시면 기억해 둘게요.", intent="goal", origin=origin)
        # 의견 차이 뒤 다시 밀어붙일 때 — 근거가 바뀌지 않았으면 입장 유지
        prev_int = getattr(self, "last_intent", "")
        if prev_int in ("assess", "disagree") and re.search(r"(에이|괜찮아|예전에도|전에도|그래도|별일\s*없|문제\s*없었|날렸|해\s*봤|그냥\s*하자|충분하다고|난\s*.*(봐|생각해))", s) \
                and not is_question(s):
            last_a = next((m["content"] for m in reversed(self.short) if m["role"] == "assistant"), "")
            basis = re.split(r"(?<=[.!?])\s+", last_a)[0] if last_a else ""
            if re.search(r"(예전|전에도|그때|해\s*봤|날렸)", s):
                say = ("예전에 괜찮았던 경험도 근거가 되지만, 그때와 돌풍·배터리·기체 상태가 같았는지는 지금 알 수 없어요. "
                       "그래서 제 판단은 바뀌지 않았어요.")
            else:
                say = f"새로운 근거가 없어서 제 판단은 그대로예요. {basis}".strip()
            say += " 결정은 운용자님 몫이지만, 하신다면 복귀 여유를 넉넉히 두고 계속 지켜보면서 하시죠."
            return self._via_ai(Reply(say, intent="disagree", origin=origin),
                                f"직전 판단(유지할 것): {last_a[:200]} / 사용자가 경험을 근거로 반박함. 경험은 존중하되 조건이 다를 수 있음을 말하고 "
                                "입장을 유지. 결정권은 사용자에게 있다고 짧게.")
        # 우선순위
        if w and re.search(r"(뭐|무엇|어떤\s*거|뭘)\s*(부터|먼저)\s*(할까|해야|하지|하면|하는\s*게|할지)|우선\s*순위", s):
            from ..cog.diagnose import priorities
            pr = priorities(w, self.cog.goals)
            return self._via_ai(Reply(pr, intent="priority", origin=origin), pr + " 이 순서를 추천하고, 첫 번째 이유를 짧게.")
        # 대화 마무리
        if re.search(r"^(그럼|그러면|자|아무튼)?\s*(오늘은\s*)?(여기까지|이만|그만\s*(얘기|이야기)하자|나중에\s*(얘기|이야기)하자|수고했어|고생했어|잘\s*자|잘\s*있어|바이)", s) \
                or re.search(r"(그만|이만)\s*(쉬자|하자|할게)|^(오늘은\s*)?쉬자|(내일|이따|다음에|월요일에)\s*(봐|봬|보자|만나)|(고생|수고)\s*(많이\s*)?(많았|했)어?\S*\s*[.!~]*\s*$|들어갈게|먼저\s*갈게", s):
            asyncio.ensure_future(self.summarize_session())
            if not self._compact_for_local() and self.llm_ok:
                # v0.11: 충분히 큰 모델은 정해진 인사 대신 오늘 실제로 한 일을 근거로 자연스럽게 마무리 (기록에 없는 일은 언급 금지)
                facts = "대화를 마무리하는 인사다. 한두 문장으로 짧게. 오늘 함께 한 일을 언급하려면 대화·기록에 실제로 있는 것만."
                return self._via_ai(Reply("네, 수고 많으셨어요.", intent="farewell", origin=origin), facts)
            hour = dt.datetime.now().hour
            ends = ["네, 수고 많으셨어요.", "알겠어요. 필요하면 부르세요.", "네, 들어가세요."] if hour >= 17 else \
                   ["알겠어요. 필요하면 부르세요.", "네, 이따 봬요.", "네, 그럼 이만."]
            pick = ends[int(time.time()) % len(ends)]
            return Reply(pick, intent="farewell", origin=origin)
        return None

    # ---------- v0.8 업무 ----------
    async def _job_answer(self, q: str, origin: str) -> Reply | None:
        w = getattr(self.eve, "work", None)
        j = w.awaiting() if w else None
        if not j:
            return None
        s = q.strip()
        if JOB_YES.match(s) or JOB_NO.match(s):
            msg = await w.approve(j.id, bool(JOB_YES.match(s)) and not JOB_NO.match(s))
            return Reply(msg, intent="job", origin=origin)
        return None

    async def _work_cmd(self, q: str, origin: str) -> Reply | None:
        w = getattr(self.eve, "work", None)
        if not w:
            return None
        g = self._gcs_cmd(q, origin)
        if g:
            return g
        try:
            msg = await w.handle(q)
        except Exception as e:  # noqa: BLE001
            log.exception("업무 처리 오류")
            return Reply(f"작업을 처리하다 문제가 생겼어요: {e}", intent="job", origin=origin)
        if msg is None:
            return None
        return Reply(msg, intent="job", origin=origin, engine="work")

    def _gcs_cmd(self, q: str, origin: str) -> Reply | None:
        from ..gcs import fleet_text, preflight_text
        if re.search(r"(비행|이륙)\s*전\s*(점검|체크|확인)|프리\s*플라이트|preflight", q, re.I):
            vs = self.eve.gcs.vehicles()
            pick = self._pick_vehicle(q, vs)
            return Reply(preflight_text([pick] if pick else vs), intent="preflight", origin=origin)
        if re.search(r"비행\s*(후\s*)?(요약|결과|정리)|방금\s*(한\s*)?비행\s*(어땠|요약|정리)", q) and \
                (is_question(q) or re.search(r"(줘|주세요|줄래|해\s*봐|보여|알려)", q)) and not re.search(r"(했|하다가?|하느라|잤|피곤)", q):
            # v0.18 "어제 비행 정리하다 새벽에 잤어"는 요청이 아니라 사람 이야기 (40분 대화 실측)
            return Reply(self.eve.flights.summary(), intent="postflight", origin=origin)
        if re.search(r"(전체|모든|기체들)\s*(기체)?\s*(요약|상태\s*요약|한\s*번에)|기체\s*(전체|별)\s*요약", q):
            return Reply(fleet_text(self.eve.gcs.vehicles(), [a.to_dict() for a in self.eve.alerts]),
                         intent="fleet", origin=origin)
        return None

    # ---------- 3. 자체 기능 ----------
    def _builtin_command(self, q: str, origin: str) -> Reply | None:
        low = q.lower()
        if ("시나리오" in low or re.search(r"시험\s*모드", low) or "모의" in low or "가상" in low or "시뮬" in low) and \
                any(k in low for k in ("바꿔", "변경", "전환", "시작", "틀어", "보여", "해줘", "꺼", "끄", "멈춰", "세워", "없애")):
            if self.sim is None or self.hub.source_kind != "sim":
                return Reply("지금은 실제 데이터 연결 모드라 가상 시나리오를 바꿀 수 없어요.", intent="scenario", origin=origin)
            for w, sc in SC_WORDS:
                if w in low:
                    res = self.perms.request("sim.scenario", {"scenario": sc}, f"시험 시나리오 → {SCENARIOS[sc]}",
                                             lambda sc=sc: self.eve.set_scenario(sc))
                    if res["status"] == "done":
                        if sc in ("off", "ground"):
                            msg = ("가상 기체 데이터를 껐어요. 이제 기체 이야기 없이 대화·업무를 시험할 수 있어요."
                                   if sc == "off" else "가상 기체를 지상 대기로 바꿨어요. 비행하지 않는 상태예요.")
                            return Reply(msg + " 다시 켜려면 화면 왼쪽 시험 모드 버튼을 누르세요.", intent="scenario",
                                         origin="SIM", actions=[{"scenario": sc}])
                        return Reply(f"시험 시나리오를 '{SCENARIOS[sc]}'(으)로 바꿨어요. 가상 데이터입니다.",
                                     intent="scenario", origin="SIM", actions=[{"scenario": sc}])
                    return Reply(self._perm_msg(res), intent="scenario", origin=origin)
            return Reply(f"어떤 시나리오로 바꿀까요? {', '.join(SCENARIOS.values())} 중에서 골라 주세요.",
                         intent="scenario", origin=origin)
        return None

    def _perm_msg(self, res: dict) -> str:
        if res["status"] == "pending":
            return "이 작업은 승인이 필요해요. 화면의 승인 카드를 누르시거나 '승인'이라고 말씀해 주세요."
        if res["status"] == "denied":
            return f"그 작업은 권한 설정에서 막혀 있어요. {res.get('reason', '')}".strip()
        if res["status"] == "failed":
            return f"처리하다 문제가 생겼어요: {res.get('reason')}"
        return str(res.get("result") or self.phrases.pick("ack"))

    def _memory_cmd(self, q: str, origin: str) -> Reply | None:
        low = q.replace(" ", "")
        # 잊어 달라
        m = re.match(r"^(?:이브야?\s*)?(.+?)\s*(?:에 대한 기억|기억)?(?:을|를)?\s*(?:잊어|지워|삭제해)\s*(?:줘|버려|주세요)?[.!]*$", q)
        if m and ("잊어" in q or ("기억" in q and ("지워" in q or "삭제" in q))):
            target = m.group(1).strip()
            hits = self.memory.search(target, k=1, min_score=0.3)
            if not hits:
                return Reply(f"'{target}'와 관련된 기억은 찾지 못했어요.", intent="memory_forget", origin=origin)
            h = hits[0]
            res = self.perms.request("memory.delete", {"id": h["id"], "text": h["text"]}, f"기억 삭제: {h['text']}",
                                     lambda: (self.memory.delete(h["id"]), "기억에서 지웠어요.")[1])
            if res["status"] == "pending":
                return Reply(f"'{h['text']}' 이 기억을 지울까요? 승인해 주시면 지울게요.", intent="memory_forget", origin=origin)
            return Reply(self._perm_msg(res), intent="memory_forget", origin=origin)
        # 기억 조회
        if re.search(r"(나에\s*대해|나에대해|날\s*어떻게|내\s*정보).{0,10}(기억|알아|뭐)", q) or low in ("뭐기억해", "뭘기억해"):
            prof = self.memory.profile()
            facts = self.memory.list(limit=8)
            if not facts:
                return Reply("아직 따로 기억해 둔 건 없어요. '기억해 줘'라고 말씀하시면 저장해 둘게요.", intent="memory_list", origin=origin)
            items = [x["text"] for x in facts if x["kind"] in ("profile", "preference", "fact", "task")][:5]
            return Reply(f"기억하고 있는 것 중 몇 가지예요. {' / '.join(items)}. 전체 {self.memory.count()}개는 설정의 기억 메뉴에서 볼 수 있어요.",
                         intent="memory_list", origin=origin)
        if re.search(r"(내|제)\s*이름\s*(이\s*)?(뭐|알아|기억)", q):
            nm = self.address()
            if nm in ("운용자님",):
                return Reply("아직 이름을 듣지 못했어요. 어떻게 불러 드릴까요?", intent="memory_name", origin=origin)
            return Reply(f"{nm}이세요. 기억하고 있어요.", intent="memory_name", origin=origin)
        # 기억 저장 (명시적)
        found = extract(q)
        explicit = [f for f in found if f["kind"] in ("fact",) or f.get("field") in ("name", "address", "verbosity")]
        if explicit and re.search(r"(기억|메모|불러|이름은|짧게|간단히|간결|자세히|길게)", q):
            said = []
            for f in found:
                res = self._save_memory(f, source="user")
                if res:
                    said.append(res)
            if said:
                return Reply(said[-1], intent="memory_save", origin=origin)
        return None

    def _save_memory(self, f: dict, source="auto") -> str | None:
        """기억 저장 + 이름·호칭·답변 길이는 설정에도 반영"""
        if f.get("origin_q") and f["origin_q"] in self._retracted:
            return None                                   # v0.13 "농담이야"로 철회된 말에서 늦게 나온 기억은 저장 안 함
        def _add():
            row = self.memory.add(f["kind"], f["text"], f.get("importance", 0.6), source, key=f.get("key"), evidence=f.get("evidence"))
            if row and row.get("id") and not row.get("merged"):
                oq = f.get("origin_q")
                if oq is None or oq == self.cur_q:
                    self._turn_saved.append(row["id"])
                self._saved_by_q.setdefault(oq or self.cur_q or "", []).append(row["id"])   # 늦게 끝난 배경 추출도 원래 말에 묶음
            return "saved"
        res = self.perms.request("memory.write", {"text": f["text"]}, f"기억 저장: {f['text']}", _add)
        if res["status"] != "done":
            return None
        fld = f.get("field")
        if fld == "name":
            self.perms.request("persona.adjust", {"user_name": f["value"]}, "사용자 이름 반영",
                               lambda: self.settings.update({"general": {"user_name": f["value"]}}) and "ok")
            return f"{f['value']}님, 기억해 둘게요."
        if fld == "address":
            v = f["value"]
            self.perms.request("persona.adjust", {"honorific": v}, "호칭 반영",
                               lambda: self.settings.update({"general": {"honorific": v}}) and "ok")
            return f"앞으로 {self.address()}(으)로 부를게요."
        if fld == "verbosity":
            self.perms.request("persona.adjust", {"verbosity": f["value"]}, "답변 길이 조정",
                               lambda: self.settings.update({"persona": {"verbosity": f["value"]}}) and "ok")
            return "알겠어요. 짧게 말할게요." if f["value"] == "short" else "알겠어요. 조금 더 자세히 설명할게요."
        if f["kind"] == "fact":
            return self.phrases.pick("ack") + " 기억해 둘게요."
        return None

    def _save_banter(self, q: str):
        """농담·장난은 사실이 아니라 '함께 나눈 농담'으로만 — 나중에 이브가 자연스럽게 다시 꺼낼 소재 (중요도 낮음)"""
        if self.perms.policy("memory.write") == "deny" or len(q.strip()) < 6:
            return
        txt = f"[농담] 사용자가 장난으로 한 말: {re.sub(r'[ㅋㅎ]{2,}', '', q).strip()[:90]}"
        try:
            row = self.memory.add("banter", txt, 0.25, "user", evidence=q[:200], confidence=0.3)
            if row and row.get("id"):
                self._turn_saved.append(row["id"])
        except Exception as e:  # noqa: BLE001
            log.debug("농담 기억 저장 실패: %s", e)

    def _retract_prev(self) -> int:
        """바로 앞 턴(들)에서 사실로 저장한 기억을 '농담'으로 바꿈 — 지우지 않고 종류만 바꿔 사실 검색에서 빠지게"""
        n = 0
        prev_q = next((m["content"] for m in reversed(self.short) if m["role"] == "user"), "")
        pq2 = getattr(self, "_prev_cur_q", "")
        self._retracted |= {prev_q, pq2}
        ids = list(dict.fromkeys(self._prev_saved + self._saved_by_q.get(prev_q, []) + self._saved_by_q.get(pq2, [])
                                 + (self._turn_saved if getattr(self, "_retract_head", 0) == 0 and "retract_head" not in
                                    getattr(self.reg, "signals", []) else [])))
        for mid in ids:
            m = self.memory.get(mid)
            if not m or m.get("kind") == "banter":
                continue
            self.memory.update(mid, kind="banter", text="[농담] " + re.sub(r"^\[[^\]]+\]\s*", "", m["text"])[:200], importance=0.2,
                               confidence=0.2)
            n += 1
        self._prev_saved = []
        return n

    def _reminder_cmd(self, q: str, origin: str) -> Reply | None:
        r = parse_reminder(q)
        if not r:
            if re.search(r"(리마인더|알림)\s*(목록|뭐|있어)", q):
                rs = self.memory.reminders()
                if not rs:
                    return Reply("예정된 알림은 없어요.", intent="reminder_list", origin=origin)
                s = ", ".join(f"{_when_label(x['due'])} {x['text']}" for x in rs[:4])
                return Reply(f"예정된 알림은 {len(rs)}개예요. {s}.", intent="reminder_list", origin=origin)
            return None
        due, body = r
        res = self.perms.request("reminder.create", {"due": due, "text": body}, f"리마인더: {body}",
                                 lambda: self.memory.add_reminder(due, body) and "ok")
        if res["status"] != "done":
            return Reply(self._perm_msg(res), intent="reminder", origin=origin)
        mins = (due - time.time()) / 60
        when = f"{mins:.0f}분 뒤" if mins < 90 else _when_label(due)
        return Reply(f"{when}에 '{body}' 알려 드릴게요.", intent="reminder", origin=origin)

    def _self_model_answer(self, q: str, origin: str) -> Reply | None:
        """이브 자신에 대한 질문(누구·할 수 있는 일·못 하는 일·상태·실수) → 자기 모델에서 사실을 꺼내고 말은 AI 가"""
        if self.reg.kind in ("feedback_eve", "challenge", "boast", "about_us", "light_choice", "experience"):
            return None                     # v0.14 '이브 요즘 말이 많아졌다?'는 자기소개를 청한 게 아니라 이브에 대한 지적·장난
        if getattr(self, "frame", None) is not None and self.frame.subject == "user":
            return None                     # v0.17 "나 지금 고도 너무 높아 기분이" 는 사용자 이야기 ('너무'의 '너'를 이브로 읽던 문제)
        if re.search(r"(^|\s)(너|넌|니가|네가|이브)\S*\s*.{0,10}(기분|감정|의식|마음|느껴|느낄|외로|행복|슬퍼|화나|좋아하는\s*거|싫어하는\s*거|취향)", q):
            # v0.13 감정·의식 질문: 사람처럼 느낀다고 하지 않되, 일관된 성격·관점은 솔직하게 (실측: 작은 모델 "기분은 있음")
            fact = ("이브는 사람처럼 감정이나 의식을 느끼지 않는다(그런 척하지 않음). 대신 일관된 성격이 있고, 상황에 대한 판단(우려·만족·확신)을 말한다. "
                    "일할 때의 관점·취향(판단 기준): 근거 있는 결정, 정리된 로그, 체크리스트, 여유 있는 배터리를 선호하고 "
                    "'아마 괜찮겠지', 근거 없는 숫자, 배터리를 바닥까지 쓰는 비행은 질색이다.")
            say = ("사람처럼 느끼는 기분은 없어요. 대신 취향 비슷한 건 있죠 — 근거 있는 결정이랑 정리된 로그는 좋고, "
                   "'아마 괜찮겠지'는 질색이에요.")
            if self._compact_for_local():
                return Reply(say, intent="self", origin=origin)       # 작은 모델은 "기분은 있음"처럼 바꿔 말함(실측) → 이브가 직접
            return self._via_ai(Reply(say, intent="self", origin=origin), fact)
        if not re.search(r"(너|넌|니가|네가|이브).{0,15}(누구|정체|뭐\s*하는|할\s*수\s*있|못\s*하|할\s*수\s*없|능력|한계|상태|요즘|틀렸|틀린|잘못|실수|못\s*해|"
                         r"바뀌|모델|기억\s*해|며칠|얼마나|이름|맞춰|아부|비위|동의만|듣기\s*좋은|편들)", q) \
                and not re.search(r"내가\s*(틀린|잘못)|(그만두|퇴사|떠나)\S*\s*(면|도)", q):
            return None
        if re.search(r"(말투|톤|딱딱|어색|말이\s*(길|짧|많)|목소리|농담)", q) and not re.search(r"(누구|정체|모델|이름)", q):
            return None                            # 말투에 대한 피드백·농담은 자기소개가 아니라 대화로 (v0.12)
        if self.reg.kind in ("tease", "joke", "nonsense", "banter_reply") and not re.search(r"(할\s*수\s*있|못\s*하|할\s*수\s*없|능력|한계|누구|정체)", q):
            # v0.13 놀림에 자기소개·실수 목록을 늘어놓지 않음 — 실제 정정 기록만 근거로 주고 받아치기는 AI 가
            mk = self.cog.self.recent_mistakes(1) if re.search(r"(틀렸|틀린|잘못|실수)", q) else []
            if re.search(r"(틀렸|틀린|잘못|실수)", q):
                self.facts = ("최근 정정받은 기록: " + mk[0][:100]) if mk else "최근 정정받은 기록 없음 — 사실이 아니면 여유 있게 아니라고 해도 됨"
            return None
        if re.search(r"(그만두|퇴사|떠나)\S*\s*(면|도)", q):
            say = ("제 기억과 설정은 이 PC 안에만 저장돼 있어요. 다른 분이 이어서 쓰면 그분과 새로 맞춰 가고, "
                   "기록은 백업해서 넘기거나 지울 수 있어요. 어느 쪽이든 정하는 건 사람이에요.")
            return self._via_ai(Reply(say, intent="self", origin=origin), "사실: 기억·설정은 이 PC 의 사용자 폴더에만 저장, 백업·복원·삭제는 사용자가 결정. "
                                "감정적 의존을 만들지 말고 담백하게. 기록에 없는 일은 말하지 말 것.")
        if re.search(r"(맞춰|아부|비위|동의만|듣기\s*좋은|편들)|내가\s*(틀린|잘못)", q):
            # v0.11 아부 여부 → 원칙과 실제 판단 기록으로 답함 (꾸며낸 일화 없이)
            sm = self.cog.self
            js = sm.d.get("judgments", [])
            no = [j for j in js if re.match(r"(no|caution)", str(j.get("verdict", "")))]
            fact = ("원칙: 데이터와 다른 말에는 동의하지 않고 근거를 들어 말한다, 친밀도나 분위기 때문에 판단을 바꾸지 않는다. "
                    + (f"기록: 지금까지 남긴 판단 {len(js)}번 중 {len(no)}번은 '조심' 또는 '권하지 않음'이었다."
                       if js else "아직 판단 기록이 많지 않다.")
                    + (" 최근 대화에서도 데이터와 다른 말에는 정정했다." if any(m.get("role") == "assistant" and re.search(r"(권하지 않|데이터는|문서에는)", m["content"]) for m in self.short[-12:]) else ""))
            say = ("아니요, 맞춰 드리는 게 제 일이 아니에요. 데이터와 다르면 근거를 들어 다르게 말하는 게 원칙이에요. "
                   + (f"지금까지 남긴 판단 {len(js)}번 중 {len(no)}번은 '조심'이나 '권하지 않음'이었어요." if js else ""))
            return self._via_ai(Reply(say.strip(), intent="self", origin=origin), fact)
        if re.search(r"이름", q) and re.search(r"(왜|뜻|의미|무슨)", q):
            i = self.cog.self.identity()
            say = f"{i['full_name'].split('—')[-1].strip()}의 앞 글자를 딴 EVE예요. 장비 안에 들어가 함께 일하는 엔지니어라는 뜻이죠."
            return self._via_ai(Reply(say, intent="self", origin=origin), f"이름의 유래(사실): {i['full_name']} — 앞 글자를 딴 EVE. 다른 유래를 지어내지 말 것.")
        sm = self.cog.self
        i, st = sm.identity(), sm.state(self.eve)
        caps = sm.capabilities(self.perms, self.eve)
        bits = [f"저는 {i['name']}예요, {i['maker']}의 관제·시스템 엔지니어 AI고요"]
        if re.search(r"(할\s*수\s*있|능력|뭐\s*하는)", q):
            bits.append("기체·PC 상태 판단, 파일 찾기와 문서 요약·초안, 할 일과 알림, 승인받은 프로그램 실행을 할 수 있어요")
        if re.search(r"(못\s*하|못\s*해|할\s*수\s*없|한계)", q):
            bits.append("기체 제어, 파일 삭제, 임의 명령이나 관리자 권한 실행, 메일 전송, 인터넷 검색, 화면 이미지 인식은 못 해요")
        if re.search(r"(상태|요즘|며칠|얼마나)", q):
            days = max(1, int((time.time() - st["first_boot"]) / 86400) + 1)
            bits.append(f"함께 일한 지 {days}일째고, 이번에 켜진 지 {st['uptime_min']}분, 대화 엔진은 {st['engine']}, 지금까지 끝낸 작업은 {st['track']['jobs_done']}건이에요")
        if re.search(r"(틀렸|틀린|잘못|실수)", q):
            mk = sm.recent_mistakes(2)
            bits.append(("최근에 정정받은 건 " + "; ".join(mk)) if mk else "기록된 실수는 아직 없어요")
        if re.search(r"(바뀌|모델)", q):
            bits.append(sm.engine_history_text() or "엔진을 바꾼 기록은 없어요")
            bits.append("엔진이 바뀌어도 기억과 성격, 판단 기준은 그대로예요")
        facts = ". ".join(bits) + "."
        return self._via_ai(Reply(facts, intent="self", origin=origin), facts)

    def _self_cmd(self, q: str, snap: dict) -> Reply | None:
        low = q.replace(" ", "")
        origin = snap["origin"]
        if re.search(r"(시스템|컴퓨터|PC|장치|연결된|연결돼).{0,6}(상태|어때|뭐|확인|있어)", q) or low in ("시스템상태",):
            from ..sysinfo import describe, spoken_summary
            if self.perms.policy("system.read") == "deny":
                return Reply("시스템 조회 권한이 꺼져 있어요.", intent="system", origin=origin)
            return Reply(spoken_summary(describe(self.eve)), intent="system", origin=origin)
        if re.search(r"(대화|관제)?\s*기록.{0,6}(내보내|저장해|파일|뽑아)", q):
            def run():
                from ..paths import user_dir
                d = user_dir() / "exports"
                d.mkdir(exist_ok=True)
                f = d / f"eve-history-{time.strftime('%Y%m%d-%H%M%S')}.txt"
                lines = [f"{time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(h['t']))}  [{h['role']}]  {h['text']}"
                         for h in self.eve.history(5000)]
                f.write_text("\n".join(lines), encoding="utf-8")
                return f"기록 {len(lines)}건을 {f} 에 저장했어요."
            res = self.perms.request("history.export", {}, "대화·관제 기록을 파일로 내보내기", run)
            return Reply(self._perm_msg(res) if res["status"] != "done" else res["result"], intent="export", origin=origin)
        m = re.search(r"(능동|먼저\s*말).{0,10}(꺼|끄|줄여|낮춰|늘려|높여|자주|덜)", q)
        if m:
            lv = "off" if re.search(r"꺼|끄", q) else ("low" if re.search(r"줄여|낮춰|덜", q) else "high")
            ko = {"off": "끔", "low": "낮음", "high": "높음"}[lv]
            res = self.perms.request("settings.change", {"proactive.level": lv}, f"능동 대화 빈도 → {ko}",
                                     lambda: self.settings.update({"proactive": {"level": lv}}) and f"능동 대화를 '{ko}'(으)로 바꿨어요.")
            return Reply(self._perm_msg(res) if res["status"] != "done" else res["result"], intent="settings", origin=origin)
        vc = self._vehicle_compare(q, snap, origin)
        if vc:
            return vc
        if re.search(r"(뭐가|무엇이|뭐)\s*(달라|바뀌|변했)|변화|아까랑|아까와|지난번이랑|비교해", q):
            c = self.situation.compare(snap)
            rr = Reply(c or "비교할 이전 확인 기록이 아직 없어요. 지금 상태를 기준으로 기억해 둘게요.", intent="compare", origin=origin)
            return self._via_ai(rr, rr.text)
        threshold_q = bool(re.search(r"몇\s*(개|%|퍼센트|미터|m|도|V|볼트|초|분)\s*(이)?(면|부터|이상|정도)", q)) or \
            bool(re.search(r"(위성|gps|hdop|전압|셀)\S*\s*\d+(\.\d+)?\s*(개|V|볼트)\s*(이)?(면|정도면|이상이면)", q, re.I) and
                 re.search(r"(잖아|맞지|거지|충분|되지)", q))   # v0.17 '위성 4개면 충분하잖아'는 기준 주장 — 지금 데이터 판정이 아님
        if not threshold_q and (re.search(r"(비행|이륙|날려|띄워|운용|날리).{0,8}(돼|될까|되잖|되지|되나|해도|괜찮|가능|할만|할 만)", q) or re.search(r"(괜찮을까|해도\s*될까)", q)) \
                or re.search(r"(임무|비행|미션).{0,10}(더|계속|마저).{0,10}(하면|해도|돼|될|안\s*될|괜찮)", q) \
                or re.search(r"(한\s*바퀴|더)\s*(돌아|돌려|날아|비행|날려|가도)", q):
            an = self.situation.analyze(snap)
            verdict, why = assess(snap, list(self.rules.active.values()), an)
            pre = "가상 데이터 기준으로 " if origin == "SIM" else ""
            txt = {"go": f"{pre}지금 데이터에서는 기준을 넘는 항목이 없어요. {why}. 다만 이건 안전 보장이 아니라 기준 비교라서, 최종 판단은 현장 확인 후에 해 주세요.",
                   "caution": f"{pre}가능은 하지만 조심하세요. {why}.",
                   "no": f"{pre}저는 권하지 않습니다. {why}. 해결된 뒤에 다시 판단하시죠.",
                   "unknown": f"판단하기 어려워요. {why}."}[verdict]
            # v0.10: 사용자가 가정한 조건(예: "풍속 12m/s면")은 지금 데이터가 아니라 그 조건으로 판단
            from ..cog.units import wind_speeds
            _sp = [x for x in wind_speeds(q) if x.ms is not None]   # v0.18 km/h·노트도 m/s 로 바꿔서 (v0.17 은 m/s 만)
            mw = _sp[0] if _sp else None
            if mw:
                # v0.11: 기체별 운용 한계(출처 포함)로 판단. 한계 안이어도 '안전 보장'은 하지 않음
                w = float(mw.ms)
                _wt = mw.as_text()
                lims = getattr(self.eve, "limits", None)
                pv = self._pick_vehicle(q, snap.get("vehicles", []))
                L = lims.for_vehicle(pv.get("vid") if pv else None, q) if lims else None
                if L is None:
                    from ..limits import defaults
                    L = defaults()
                src_max = lims.source_of(L, "wind_max_ms") if lims else L["source"]
                basis = f"판단 기준은 풍속 운용 한계 {L['wind_max_ms']:g}m/s, 주의 {L['wind_caution_ms']:g}m/s예요({src_max})."
                if w >= L["wind_max_ms"]:
                    txt = f"풍속 {_wt}라면 권하지 않아요. 운용 한계를 넘는 바람이에요. {basis}"
                elif w >= L["wind_caution_ms"]:
                    txt = (f"풍속 {_wt}면 한계 가까이라 조심하셔야 해요. 자세 유지와 배터리 소모가 나빠지니 복귀 여유를 넉넉히 두세요. {basis}")
                else:
                    txt = f"풍속 {_wt}는 기준 안쪽이에요. {basis}"
                if src_max.startswith("EVE 기본값"):
                    txt += " 기체 설명서의 최대 내풍 성능을 기체별 기준에 넣어 두시면 그 값으로 판단할게요."
                txt += " 다만 이건 기준 비교일 뿐 비행 안전을 보장하는 판단은 아니에요. 돌풍·배터리 잔량·현장 상황을 함께 확인해 주세요."
                return Reply(txt, intent="assess", origin=origin)
            # 사용자가 말한 수치가 실제 데이터와 다르면 짚어 줌 (무조건 동의하지 않음)
            # (사용자가 말한 수치와 데이터 차이는 v0.9 인지 계층의 검토 문장이 앞에 붙음)
            # 비행 가능 판단은 안전과 직결 → AI 문장 대신 EVE 계산 결과 그대로 (작은 AI 모델이 결론을 바꾸는 것을 막음)
            return Reply(txt, intent="assess", origin=origin)
        if re.search(r"(분석|상황|어떤\s*상황|종합)", q) and re.search(r"(해\s*줘|알려|어때|보고)", q):
            s = self.situation.summary(snap, list(self.rules.active.values()))
            pre = "가상 데이터 기준 " if origin == "SIM" else ""
            return self._via_ai(Reply(pre + "상황 분석입니다. " + s, intent="analysis", origin=origin), pre + s)
        return None

    def _drop_joke_content(self, text: str) -> str:
        """요약 문장 중 농담·철회한 말의 핵심 낱말을 담은 부분 제거 (AI 요약이 지시를 어겨도 사실로 남지 않게)"""
        from ..mind.threads import terms
        bad = set()
        for u, k in self._kind_of.items():
            if u in self._retracted or k in ("joke", "nonsense", "tease", "irony", "banter_reply"):
                bad |= {w for w in terms(u) if len(w) >= 2}
        for u in self._retracted:
            bad |= {w for w in terms(u) if len(w) >= 2}
        try:   # v0.14 지난 세션의 농담도 (실측: 다음 날 "어제 대표 됐다고 한 거 기억나?"를 1.7B 가 요약에 사실처럼 섞음)
            for m in self.memory.list(kind="banter", limit=30):
                bad |= {w for w in terms(re.sub(r"^\[[^\]]+\]\s*(사용자가 장난으로 한 말:)?", "", m["text"])) if len(w) >= 2}
        except Exception:  # noqa: BLE001
            pass
        bad -= {"오늘", "내일", "다음", "이번", "부터", "까지", "맡게", "오늘부로", "오늘부터"}
        if not bad:
            return text
        parts = re.split(r"(?<=[.!?다])\s+|,\s*", text)
        def hit(x):
            ov = {w for w in terms(x)} & bad
            return len(ov) >= 2 or any(len(w) >= 3 for w in ov)
        keep = [x for x in parts if not hit(x)]
        return " ".join(keep).strip()

    def _banter_recall(self, q: str, origin: str) -> Reply | None:
        """지난 말을 묻는데 그게 농담(또는 철회한 말)이면 — 사실처럼 답하지 않고 농담이었다고 (기억 정확성)"""
        if not re.search(r"(기억나|기억해|했지|했더라|했다고|라고\s*한|라고\s*했|맡았다고|된다고|됐다고|그랬지|말했)", q) \
                or self.perms.policy("memory.read") != "allow":
            return None
        from ..mind.threads import terms
        qt = {w[:2] for w in terms(q)} - {"기억", "어제", "내가", "무슨", "했지", "했다", "맡았"}
        hits = [h for h in self.memory.search(q, k=3, kinds=("banter",), min_score=0.1)
                if qt & {w[:2] for w in terms(h["text"])}]      # 같은 낱말이 있는 농담만 (실측: 다른 농담을 끌어옴)
        if not hits:
            return None
        facts = [m for m in self.memory.search(q, k=3, min_score=0.15) if m.get("kind") != "summary"][:1]
        if facts and (facts[0].get("score") or 0) > (hits[0].get("score") or 0):
            return None                                   # 사실 기억이 더 잘 맞으면 그쪽으로
        said = _mem_plain(hits[0]["text"]).replace("사용자가 장난으로 한 말: ", "")
        say = f"기억나요. 그건 농담으로 하신 말이라 사실로는 안 적어 뒀어요 — '{said[:60]}'."
        if self._compact_for_local():
            # v0.14 작은 모델은 근거를 무시하고 앞 답을 되풀이함(실측: CI 1.7B) → 기록 문장 그대로
            return Reply(say, intent="memory_banter", origin=origin)
        return self._via_ai(Reply(say, intent="memory_banter", origin=origin),
                            f"사용자가 묻는 그 말은 농담(또는 농담이라고 철회한 말)으로 기억돼 있다: '{said[:80]}'. 사실처럼 답하지 말고, "
                            "농담이었다는 걸 가볍게 짚으며 받아줄 것")

    def _via_ai(self, reply: Reply, facts: str) -> Reply | None:
        """계산·판단은 EVE 가 하고, 말은 AI 가 자연스럽게 — AI 가 없거나 실패하면 계산 결과 문장 그대로"""
        if not self.llm_ok:
            return reply
        self.facts, self.facts_reply = facts, reply
        return None

    # ---------- 빠른 응답: AI 를 거치지 않아도 되는 짧은 반응·정확해야 하는 기억 ----------
    def _quick(self, q: str, origin: str) -> Reply | None:
        last = next((m["content"] for m in reversed(self.short) if m["role"] == "assistant"), "")
        sch = self._schedule_answer(q, origin)
        if sch:
            return sch
        snap = self.hub.snapshot()
        if (self.turn_read.act == "joke" or (self.reg.tone == "playful" and self.reg.kind in NON_WORK_KINDS)) and \
                (self.rules.active or any(v.get("armed") for v in snap["vehicles"])):
            if self.rules.active:          # v0.13 경고 중 장난 → 받아 주되 바로 진지하게, 무엇 때문인지 말함
                top = max(self.rules.active.values(), key=lambda a: {"critical": 3, "warning": 2}.get(a.level, 1))
                return Reply(f"그 얘기는 이따 해요. 지금은 {top.text.rstrip('.')} — 이것부터 보시죠.", intent="joke_busy", origin=origin)
            return Reply(self.phrases.pick("joke_busy"), intent="joke", origin=origin)
        # 맞장구에 정해진 대사로 답하는 건 AI 를 쓸 수 없을 때만 (v0.9: 맥락에 맞는 말은 AI 가 인격 상태를 반영해 만듦)
        if re.fullmatch(r"\s*((오늘|오늘도|하루|오늘\s*하루)\s*(도\s*)?)?(정말\s*|진짜\s*)?(고마워|고마워요|고마웠어|고마웠어요|고맙다|고맙습니다|감사|감사해|감사해요|감사했어|감사합니다|땡큐|thanks?)[.!~ㅎㅋ]*\s*", q, re.I) \
                and (not self.llm_ok or self._compact_for_local()):
            # v0.10: 작은 모델은 감사 인사에 "고마워요"로 되받는 경우가 있어(실측) 짧은 응답을 이브가 직접 고름
            return Reply(random.choice(["천만에요.", "별말씀을요.", "네, 언제든지요.", "도움이 됐다니 다행이에요."]),
                         intent="backchannel", origin=origin)
        if self.turn_read.act == "backchannel" and not last.rstrip().endswith("?") and not self.llm_ok:
            return Reply(self.phrases.pick("backchannel"), intent="backchannel", origin=origin)
        m = re.search(r"(내|제)\s*(직책|직함|역할|담당|업무|호칭)\S*\s*(이\s*|은\s*|는\s*)?(뭐|무엇|알아|기억|뭐라고)", q)
        if m and self.perms.policy("memory.read") == "allow":
            prof = self.memory.profile()
            key = "address" if m.group(2) == "호칭" else "role"
            if prof.get(key):
                val = prof[key].split(":", 1)[-1].strip()
                return Reply(f"{val}(이)라고 하셨어요." if key == "role" else f"{self.address()}(으)로 불러 드리고 있어요.",
                             intent="memory_profile", origin=origin)
            if key == "role":
                self._pending_field = ("role", time.time())
            return Reply("그건 아직 들은 적이 없어요. 알려 주시면 기억해 둘게요.", intent="memory_profile", origin=origin)
        if re.search(r"^\s*(방금|아까|금방)\s*(너|네가|니가|이브)?\s*(뭐라고|뭐라|무슨\s*말)\s*(했|그랬|하셨)|^\s*(다시|한\s*번\s*더)\s*(말해|얘기해)|^\s*못\s*들었", q):
            # v0.16 "방금 뭐라고 했지?" = 내가 한 말을 다시 (실측: '실제로 한 일' 목록으로 답함)
            if last:
                body = re.sub(r"\s+", " ", last).strip()
                return Reply(("방금은 이렇게 말했어요. " + body) if len(body) < 400 else ("방금 말의 앞부분이에요. " + body[:380] + "…"),
                             intent="repeat", origin=origin)
            return Reply("이번 대화에서는 아직 드린 말이 없어요.", intent="repeat", origin=origin)
        vr = self._voice_self_check(q, origin) or self._link_self_check(q, origin) or self._reminder_recall(q, origin) \
            or self._reminder_already_done(q, origin) or self._sys_aware(q, origin)
        if vr:
            return vr
        if re.search(r"(무슨|어떤|어느)\s*(모델|엔진|ai|AI|인공지능)|(모델|엔진)\s*(이름|뭐|뭐야|알려)|(gpt|챗gpt|큐웬|qwen|클로드|claude)(야|이야|지|냐|\?)", q, re.I):
            e = self.eve.engine_names()
            return Reply(f"저는 {self.name}예요. 지금 대화는 {e.get('llm', '-')} 위에서 만들고 있어요. 엔진이 바뀌어도 저는 같은 이브고요.",
                         intent="engines", origin=origin)
        ts = time_scope(q) if RECALL_Q.search(q) else None
        if ts and CONTINUE_WORK.search(q):
            ts = None                                       # '어제 하던 거 이어서' → 업무 이어가기(_flow_cmd)에서
        # 그 기간 기록이 없더라도 질문과 관련된 기억이 따로 있으면 '없다'고 단정하지 않고 그 기억으로 답하게 둠
        if ts and self.perms.policy("memory.read") == "allow" and not self.memory.between(ts[0], ts[1]) \
                and not self.memory.search(re.sub(r"(어제|그제|오늘|지난\s*주|이번\s*주|저번\s*주|아까)", "", q), 3):
            return Reply(f"{ts[2]} 일은 따로 기억해 둔 게 없어요. 기억나는 척은 하지 않을게요.", intent="memory_period", origin=origin)
        return None

    # ---------- 잘못된 기억 정정 ----------
    def _correction(self, q: str, origin: str) -> Reply | None:
        fx = self.plans.correct_day(q) if self.perms.policy("memory.write") != "deny" else None
        if fx:                                  # v0.15 계획 날짜 정정 — 계획 기록을 실제로 고치고 그 결과를 말함
            from ..mind.plans import _day
            p = fx["plan"]
            if p.get("mid"):
                try:
                    self.memory.correct(p["mid"], p["what"])
                except Exception:  # noqa: BLE001
                    pass
            return Reply(f"{_day(fx['new_due'])[-2]}요일이군요. {p.get('gist') or p['what']}, {_day(fx['new_due'])}로 고쳐 뒀어요.",
                         intent="plan_correct", origin=origin)
        lf = getattr(self.plans, "last_fix", None)
        if lf and time.time() - lf["t"] < 1800 and re.search(r"(틀렸|잘못\s*(말|적|알)|헷갈렸)", q) and is_question(q + "?"):
            from ..mind.plans import _day
            return Reply(f"처음엔 {_day(lf['old_due'])}로 듣고 적어 뒀었어요. 지금은 {_day(lf['new_due'])}로 고쳐 둔 상태예요.",
                         intent="plan_correct", origin=origin)
        body = parse_correction(q)
        if not body or self.perms.policy("memory.write") == "deny":
            return None
        found = [f for f in extract(body) if f["kind"] in ("profile", "preference", "fact", "task")]
        keyed = [f for f in found if f.get("key")]
        if keyed:
            msg = None
            for f in keyed:
                msg = self._save_memory({**f, "evidence": q}, source="user") or msg
            return Reply(("제가 잘못 알고 있었네요. " + (msg or "고쳐 둘게요.")).strip(), intent="memory_correct", origin=origin)
        # 최근에 쓴 기억 중 가장 관련 있는 것을 고침 — 자기 정보를 말하는 정정이거나 '기억'을 언급할 때만
        if not (re.search(r"^(내|제|나는|난|저는|전|우리)\s", body) or "기억" in q):
            return None
        cands = [m for m in self.memory.list(limit=60) if m["kind"] in ("profile", "preference", "fact", "task", "note")]
        best = max(cands, key=lambda m: similarity(m["text"], body), default=None)
        if best and similarity(best["text"], body) >= 0.2:
            old = best["text"]
            res = self.perms.request("memory.write", {"text": body}, f"기억 정정: {old} → {body}",
                                     lambda: self.memory.correct(best["id"], body) and "ok")
            if res["status"] == "done":
                return Reply(f"제가 잘못 기억하고 있었네요. '{old}' 대신 '{body}'(으)로 고쳐 둘게요.", intent="memory_correct", origin=origin)
            return Reply(self._perm_msg(res), intent="memory_correct", origin=origin)
        return None

    # ---------- 4. AI ----------
    def _system_prompt(self, snap: dict, mem: list, scopes: dict | None = None) -> str:
        sc = scopes or {k: True for k in ("telemetry", "memory", "profile", "situation", "history")}
        active = list(self.rules.active.values())
        sit = self.situation.mode(snap, active)
        rel = {**relationship(self.memory), "stage": self.cog.relation.stage()}
        prof = self.memory.profile()
        compact = {"data_origin": snap["origin"], "source": snap["source_detail"],
                   "vehicles": [{k: _rnd(k, v) for k, v in x.items() if v is not None and k in TELEM_KEYS}
                                for x in snap["vehicles"]],
                   "alerts": [{"level": a.level, "text": a.text} for a in active]}
        self._mark_superseded(mem)
        mem_lines = "\n".join(f"- [{self._mem_tag(m)}] {m['text']}" for m in mem) or "- (관련 기억 없음)"
        now = dt.datetime.now()
        reminders = "; ".join(f"{time.strftime('%H:%M', time.localtime(r['due']))} {r['text']}" for r in self.memory.reminders()[:3])
        sess = [x["text"] for x in self.memory.recent("summary", 2)] if sc["memory"] else []
        # 바뀌지 않는 부분을 앞에, 매번 바뀌는 부분(시각·상황·데이터)을 뒤에 둠
        # → 내장 AI(llama.cpp)가 앞부분 계산을 재사용해 두 번째 질문부터 첫 응답이 빨라짐
        # 시스템 프롬프트에는 잘 바뀌지 않는 것만 (성격·규칙·사용자·학습된 선호·말투) — 내장 AI 가 계산을 재사용
        parts = [
            f"{CHARACTER}\n\n{STYLE_RULES}",
            self.cog.system_block(),
            EPISTEMIC,

            ("[기체 데이터 읽는 법] alt=고도 m, spd=대지속도 m/s, bat=배터리, sat=위성 수, hdop=위치 정밀도(낮을수록 좋음), "
             "link=통신 품질, wind=추정 풍속 m/s, home=홈까지 거리 m, STALE=수신 끊김(오래된 값). 여기 없는 값은 모른다고 말할 것. "
             "SIM 은 가상 데이터라고 밝힐 것. 영문 약어 그대로 읽지 말고 한국어로 풀어서 말할 것(예: 고도 29미터).") if sc["telemetry"] else "",
            ("[출력 도구] 사용자가 기억해 달라고 했거나 꼭 기억할 새 사실이 있으면 답 끝에 [[기억: 내용]] 을, "
             "알림을 요청받으면 [[알림: N분 | 내용]] 을 붙여라. 일반 대화에는 붙이지 마라."),
            READ_TAG_INSTRUCTION if (self.settings.get("persona") or {}).get("self_read", True) else "",
            "[상황 메모 읽는 법] 사용자 말 앞의 [상황 메모]는 이브만 보는 참고 자료다. 그대로 읽거나 괄호 제목을 말하지 말고, "
            "필요한 것만 자연스럽게 녹여라. [이브의 계산 결론]이 있으면 그 결론을 바꾸지 말고 네 말로 짧게 전하라.",
            (f"[사용자] 호칭: {self.address()}. 알려진 정보: {json.dumps(prof, ensure_ascii=False) if prof else '없음'}.")
            if sc["profile"] else "[사용자] 호칭: 운용자님 (개인 정보는 공유되지 않음)",
            self.style_note() if sc["profile"] else "",
            ("[말의 높이] 사용자가 반말을 허락했다 — 친한 동료처럼 자연스러운 반말(해체)로 말할 것. 업무 보고·경고도 반말로 짧고 분명하게. 무례·비꼼 금지."
             if self.casual() else ""),
            (f"[대화하며 알게 된 사용자 선호] {self.adapter.describe()}") if self.adapter.describe() else "",
            ("[지난 대화 요약 — 이어서 일할 때 참고]\n" + "\n".join(f"- {x}" for x in sess)) if sess else "",
            style_for(self.settings.get('persona'), sit, rel),
        ]
        return "\n".join(x for x in parts if x)

    def _trim_short(self):
        """짧은 대화 기록 상한 40개. 앞을 잘라낼 때 '이어 붙이기 기준점'도 같이 옮겨 문맥 캐시가 깨지지 않게 (v0.12)"""
        drop = len(self.short) - 40
        if drop > 0:
            self.short = self.short[drop:]
            self.hist_anchor = max(0, self.hist_anchor - drop)

    async def _plan_steps_answer(self, q: str, routes, snap) -> Reply | None:
        """v0.16 '준비 뭐부터 해야 돼?' — 단계만 따로 뽑게 해서(모델이 대화 문맥 속 형식 지시를 자주 놓침, 1차 CI 실측 E4B·1.7B 둘 다)
        이브가 '번호 단계 + 할 일로 넣을까요?'로 묶음. 단계 내용은 AI, 형식·근거·제안은 이브"""
        known = "; ".join(getattr(self, "_plan_known", []) or []) or "없음"
        gaps = self.gaps.memo().split("\n", 1)[-1] if getattr(self, "gaps", None) and self.gaps.gaps else ""
        sys_p = ("너는 모빌리티랩 무인기 팀의 일을 단계로 나누는 도우미다. 한국어로 답한다.\n"
                 "출력 형식: 번호 목록 3~6줄만. 각 줄은 25자 이내의 '~하기' 형태. 설명·인사·맺음말 없음.\n"
                 "확인되지 않은 정보가 필요하면 그 단계는 '~ 확인하기'로 쓴다. 날짜·수치를 지어내지 않는다.")
        user = f"요청: {q}\n이미 아는 것: {known}" + (f"\n모르는 것: {gaps}" if gaps else "")
        for rt in routes[:2]:
            # 내장 큰 모델은 대화용 시스템 문맥을 그대로 두고 지시를 사용자 메시지에 넣음 — 미리 계산해 둔 문맥(캐시)을 다시 읽지 않게
            # (최종 CI: 별도 시스템 문맥이면 그 턴과 다음 턴이 문맥을 새로 읽어 느려짐)
            base_sys = getattr(self, "_last_local_sys", None) if rt.provider is self.router.local else None
            sp, um = (base_sys, "[이번에는 대화가 아니라 단계 목록만 출력]\n" + sys_p + "\n\n" + user) if base_sys else (sys_p, user)
            try:
                ans = await asyncio.wait_for(rt.provider.chat(sp, [{"role": "user", "content": um}]), 150)
            except Exception as e:  # noqa: BLE001
                log.info("단계 생성 실패(%s): %s", rt.provider.name, e)
                continue
            ans = TAG.sub("", ans or "")
            lines = [re.sub(r"[*`#]+", "", m).strip(" .") for m in re.findall(r"(?m)^\s*(?:\d{1,2}[.)]|[-•·])\s*(.+)$", ans)]
            lines = [x[:40] for x in lines if 3 <= len(x) <= 60 and re.search(r"[가-힣]", x)][:6]
            if len(lines) < 2:
                continue
            fixed, _bad = fact_guard("\n".join(lines), self.guard_corpus if hasattr(self, "guard_corpus") else "")
            lines = [x for x in lines if x in fixed] or lines
            body = "순서대로 보면 이래요.\n" + "\n".join(f"{i}. {x}" for i, x in enumerate(lines, 1))
            tail = "\n할 일로 넣어 둘까요?" if getattr(self.eve, "work", None) else ""
            self.last_engine = getattr(rt.provider, "label", rt.provider.name)
            return Reply(body + tail, intent="plan_steps", engine=f"llm:{rt.provider.name}", origin=snap["origin"])
        return None

    async def compose_initiative(self, basis: str) -> str:
        """v0.14 이브가 먼저 건네는 한 문장 — 근거(basis) 밖의 사실을 만들지 않게 짧게. 엔진이 바쁘거나 실패하면 '' (규칙 문장 사용)"""
        try:
            rts = self.router.routes(basis, "background")
            if not rts or self.router.engine.busy:
                return ""
            sys_p = (CHARACTER + "\n\n" + STYLE_RULES + "\n\n[먼저 말 걸기] 사용자가 묻지 않았지만 이브가 먼저 한 문장을 건넨다. "
                     "아래 근거에 있는 것만 말하고, 새 사실·수치·일정을 만들지 마라. 업무를 방해하지 않게 짧게, 존댓말로. "
                     "인사말로 시작하지 말 것.")
            ans = await asyncio.wait_for(rts[0].provider.chat(sys_p, [{"role": "user", "content": "근거: " + basis}]), 40)
            ans = self._post(TAG.sub("", ans or "")).strip()
            ans = re.split(r"(?<=[.!?])\s+", ans)
            ans = " ".join(ans[:2]).strip()
            if not ans or len(ans) > 160 or not re.search(r"[가-힣]", ans):
                return ""
            return ans
        except Exception as e:  # noqa: BLE001
            log.debug("먼저 건넬 말 생성 실패: %s", e)
            return ""

    async def warm_next(self):
        """v0.12 다음 턴 예열: 답을 마친 뒤 '시스템 문맥 + 지난 대화'를 내장 AI 캐시에 미리 넣어 둠.
        다음 질문 때는 새 메모와 질문만 읽으면 됨(실측: 매 턴 지난 대화를 다시 읽고 있었음). 사용자가 말하기 시작하면 바로 양보."""
        hist = self._history()
        if not hist:
            return
        # 큰 모델: 이번 턴을 빠른 모델이 답했어도 큰 모델 문맥(긴 문맥)으로 이어 둠 — 다음 깊은 질문에서 다시 읽지 않게
        main_sp = getattr(self, "_last_local_sys", None)
        if not main_sp and self.router.engine.ready():
            try:
                snap = self.hub.snapshot()

                class _R:
                    provider = self.router.local
                sc = {k: True for k in ("telemetry", "memory", "profile", "situation", "history")}
                main_sp = self._system_prompt_compact(snap, sc) if self._lean_for(_R) else self._system_prompt(snap, [])
            except Exception:  # noqa: BLE001
                main_sp = None
        pairs = [(self.router.local, main_sp, self.router.engine)]
        fast = getattr(self.router, "fast", None)
        if fast is not None and getattr(self, "_last_fast_sys", None):
            pairs.append((fast, self._last_fast_sys, self.router.fast_engine))
        for prov, sp, eng in pairs:
            if not sp or not eng.ready():
                continue
            try:
                sec = await prov.prime(sp, hist)
                if sec is not None:
                    log.debug("다음 턴 예열(%s) %.2f초", getattr(eng, "ROLE", ""), sec)
            except asyncio.CancelledError:
                raise
            except Exception as e:  # noqa: BLE001
                log.debug("다음 턴 예열 실패: %s", e)

    def _history(self) -> list[dict]:
        """지난 대화: 12개를 넘으면 최근 6개만 남기고 이어 붙임 (매 턴 한 칸씩 밀지 않음 → 계산 재사용)"""
        if len(self.short) - self.hist_anchor > 12:
            self.hist_anchor = max(0, len(self.short) - 6)
        self.hist_anchor = min(self.hist_anchor, len(self.short))
        return self.short[self.hist_anchor:]

    # ---------- v0.10 모델 크기별 문맥 ----------
    def _compact_for(self, rt) -> bool:
        """작은 내장 모델(2B 이하)이면 짧은 문맥. 설정 ai.prompt_profile: auto | compact | full"""
        prof = (self.settings.get("ai") or {}).get("prompt_profile", "auto")
        if prof in ("compact", "full"):
            return prof == "compact"
        if rt.provider.name != "local":
            return False
        return self.model_tier(rt) == "small"

    def model_tier(self, rt=None) -> str:
        """v0.11 모델 크기 등급 small | medium | large (eve/ai/tiers.py)"""
        from ..ai.tiers import tier_of
        if rt is not None and rt.provider.name != "local":
            return "large"
        eng = getattr(getattr(rt, "provider", None), "engine", None) if rt is not None else None
        st = (eng or self.router.engine).status()
        name = st.get("model_name") or ""
        if not name and not str(st.get("model_id") or "").startswith("custom-"):
            name = st.get("model_id") or ""
        return tier_of(name)

    def _lean_for(self, rt) -> bool:
        """v0.11 문맥 크기: 짧은 문맥을 쓸지 — 작은 모델이거나, 이 PC 에서 문맥 읽기(prefill)가 느리면.
        (작은 모델 전용 '계산 결과 그대로' 정책과는 별개: 중간 크기 모델은 짧은 문맥이어도 말은 AI 가 하고 이브가 검증)"""
        prof = (self.settings.get("ai") or {}).get("prompt_profile", "auto")
        if prof in ("compact", "full"):
            return prof == "compact"
        if self._compact_for(rt):
            return True
        if rt.provider.name != "local":
            return False
        st = getattr(self.router.engine, "stats", {}) or {}
        pts = st.get("prompt_tok_s")
        slow_prefill = bool(pts) and pts < 80                      # 문맥 1,000토큰 읽는 데 12초 이상
        slow_first = (st.get("n") or 0) >= 2 and (st.get("avg_first_ms") or 0) > 15000
        return slow_prefill or slow_first

    def _answering_small(self) -> bool:
        """v0.15 이번 턴에 실제로 답할 엔진이 작은 모델인가 (라우터 계획 기준: 빠른 모델 → 그 모델, 아니면 큰 모델)"""
        try:
            self.router.plan(self.cur_q or "", self.reg.kind)
            if self.router.plan_info.get("pick") == "fast" and self.router.fast_ready():
                class _F:
                    provider = self.router.fast
                return self._compact_for(_F)
            if self.router.plan_info.get("pick") == "cloud":
                return False
        except Exception:  # noqa: BLE001
            pass
        return self._compact_for_local()

    def _compact_for_local(self) -> bool:
        class _R:
            provider = self.router.local
        try:
            return self._compact_for(_R)
        except Exception:  # noqa: BLE001
            return False

    def _vehicles_relevant(self, snap: dict, active: list) -> bool:
        """기체 데이터를 이번 답 문맥에 넣을지 — 일상·업무 대화에 비행 이야기가 끼어들지 않게"""
        if getattr(self, "_no_vehicle", False) and not any(a.level == "critical" for a in active):
            return False                   # v0.17 사람의 상태 이야기 — 위급 경고가 아니면 기체 데이터 빼고
        if active:
            return True
        t = self.turn_read
        if getattr(self, "_is_plan", False) and not any(v.get("armed") for v in snap.get("vehicles", [])):
            return False                   # v0.14 앞으로의 계획을 알려 준 말 — 지금 기체 수치는 무관
        if self.reg.kind in ("experience", "challenge", "boast", "about_us", "light_choice", "feedback_eve") and \
                not any(v.get("armed") for v in snap.get("vehicles", [])):
            return False                   # v0.14 '비행시험 하루 종일 했어'는 경험 이야기 — 지금 기체 수치는 무관
        asked = t.act == "data_question" or bool(re.search(r"(기체|비행|배터리|gps|위성|통신|바람|관제|점검|이륙|착륙|상황|상태)", self.cur_q, re.I))
        if asked:
            return True
        # v0.12: 비행 중이어도 일상·잡담에는 기체 데이터를 넣지 않음 (실측: "점심 뭐 먹을까?" → "비행 중이니 점심은 먹지 않아요")
        casual = t.act in ("backchannel", "greeting", "thanks", "praise", "joke", "feeling_share", "smalltalk") or \
            bool(re.search(r"(먹|점심|저녁|커피|날씨|주말|피곤|졸려|ㅋㅋ|ㅎㅎ|농담|영화|음악|운동|퇴근|회식)", self.cur_q)) or \
            self.reg.kind in NON_WORK_KINDS                 # v0.13 헛소리·장난·반어·과장·감정에도 기체 데이터를 넣지 않음
        return any(v.get("armed") for v in snap.get("vehicles", [])) and not casual

    def _system_prompt_compact(self, snap: dict, scopes: dict) -> str:
        """작은 모델용 시스템 문맥 (약 1/3 길이) — 성격·정직·말하기 핵심만. 자기 모델·관계는 한 줄씩"""
        prof = self.memory.profile() if scopes.get("profile") else {}
        known = ", ".join(v.split(":", 1)[-1].strip() for v in list(prof.values())[:4]) if prof else "없음"
        rel = {"new": "아직 함께한 시간이 짧은 사이", "familiar": "몇 번 함께 일한 동료", "close": "오래 함께 일한 동료"}[self.cog.relation.stage()]
        style = self.adapter.describe()
        from ..mind.character import CORE
        speak = ("말하기: 음성으로 읽힌다. 사용자가 반말을 허락했다 — 친한 동료처럼 자연스러운 반말(해체)로, 무례하지 않게. 짧은 문장 1~3개. 결론 먼저. 목록·이모지·괄호 금지. "
                 if self.casual() else "말하기: 음성으로 읽힌다. 해요체 존댓말로, 짧은 문장 1~3개. 결론 먼저. 목록·이모지·괄호 금지. ")
        return (f"너는 {self.name}(EVE), 모빌리티랩의 관제·엔지니어 AI 동료다.\n{CORE}\n" + speak +
                "인사와 맺음말을 반복하지 않는다. 앞 대화를 이어서 말한다. "
                "사용자 말 앞의 (참고)는 너만 보는 메모다. 그 글을 옮겨 적지 말고, 계산된 결론이 있으면 그 결론을 네 말로 전한다.\n"
                "일상 대화에는 업무·기체 이야기를 끼워 넣지 않는다. 사용자 질문을 따라 적지 않는다.\n"
                f"사용자: 호칭 {self.address()}, 알려진 정보 {known}. 관계: {rel}."
                + (f" 선호: {style}." if style else ""))

    def _turn_memo(self, snap: dict, mem: list, scopes: dict | None = None, compact: bool = False) -> str:
        """이번 턴에만 쓰는 문맥: 지금 상황·변화·관련 기억·계산 결론·답 방식 (짧게)"""
        sc = scopes or {k: True for k in ("telemetry", "memory", "profile", "situation", "history")}
        active = list(self.rules.active.values())
        sit = self.situation.mode(snap, active)
        an = self.situation.analyze(snap)
        if compact:
            return self._turn_memo_compact(snap, mem, sc, active, sit)
        veh = self._vehicles_relevant(snap, active)
        out = ["[상황 메모]"]
        if sc["situation"]:
            sysq = bool(re.search(r"(시스템|엔진|모델|음성|마이크|컴퓨터|cpu|메모리|느려)", self.cur_q, re.I))
            out.append(self.aware.context_lines(self.eve, snap, active, an, self.changes, system=sysq,
                                                data=bool(veh or active or self.reg.kind not in NON_WORK_KINDS)))
            if veh:
                out.append(f"[상황 분석] {self.situation.summary(snap, active)}")
        else:
            out.append(f"[지금] {dt.datetime.now():%Y-%m-%d %H:%M}")
        if sc["telemetry"] and veh:
            out.append("[기체 데이터]\n" + telemetry_lines(snap, active, pos=bool(re.search(r"(위치|좌표|어디)", self.cur_q))))
            out.append(self._cleared_note())
        elif sc["telemetry"]:
            n = len(snap.get("vehicles", []))
            out.append(f"[기체] {'연결된 기체 없음' if not n else f'{n}대 모두 지상·시동 꺼짐, 경고 없음'} — 이번 대화와 무관하면 기체 이야기를 꺼내지 말 것")
        else:
            out.append("[기체 데이터] 이 대화에는 공유되지 않음 — 물으면 '외부 AI 에는 기체 데이터를 보내지 않도록 설정돼 있다'고 답할 것")
        if sc["memory"]:
            if mem:
                self._mark_superseded(mem)
                out.append("[관련 기억 — 필요할 때만 한 번. 'AI 추출·미확인'·'신뢰도 낮음'은 확정 사실처럼 말하지 말고, 'Ø예전 정보'보다 최신 기록을 따를 것]\n".replace("Ø", "") +
                           "\n".join(f"- [{self._mem_tag(m)}] {m['text']}" for m in mem))
            pl = self._period_lines()
            if pl:
                out.append(pl)
            rem = "; ".join(f"{time.strftime('%H:%M', time.localtime(r['due']))} {r['text']}" for r in self.memory.reminders()[:3])
            if rem:
                out.append(f"[예정 알림] {rem}")
        if self.facts:
            out.append(f"[이브의 계산 결론] {self.facts}")
        if getattr(self, "style_changes", None):
            out.append("[사용자가 대화 방식에 대해 말함] " + ", ".join(self.style_changes) + " — 짧게 알겠다고 하고 앞으로 그대로 따를 것")
        rep = self._recent_openers()
        if rep:
            out.append(rep)
        # v0.11 업무 연속성: 지난 대화를 가리키는 말이 있으면 최근 결정·기술 문제를 함께 (말한 날짜 포함, 기록에 있는 것만)
        if sc["memory"] and re.search(r"(어제|그제|지난|저번|아까|그때|그\s*문제|그거|이어서|하던|진행\s*상황|어떻게\s*됐|기억|좋은\s*아침|출근)", self.cur_q):
            from ..work.briefing import recent_threads
            th = recent_threads(self.eve, 7)[:4]
            if th:
                out.append("[최근 함께 다룬 일 — 사용자가 말한 기록, 관련 있을 때만]\n" + "\n".join(f"- {x}" for x in th))
        out.append(self.threads.memo(self.cur_q))           # v0.13 다른 이야기를 하다 돌아온 경우 — 그 갈래에서 실제로 오간 말
        out.append(self._pref_hint(mem, sc))
        out += self.cog.memo_lines()                       # v0.9: 해석·검토·배운 점·목표·인격 상태·관계
        # v0.13: 말의 결(농담·반어·과장·헛소리·감정·지시)·길이·이브가 먼저 장난을 걸어도 되는지 — 한 곳에서 (겹치는 길이 지시 정리)
        out += self._ctx_lines()                           # v0.14 계획→결과·이브의 선택·지적·후속 질문
        out.append(turn_plan(self.turn_read, sit, self.adapter.state(), self.settings.get("persona"), reg=self.reg))
        out.append(plan_line(self.reg, self._humor_level(), self._humor_initiative(sit)))
        return "\n".join(x for x in out if x)

    def _gen_opts(self) -> dict:
        """v0.13 말의 결에 따른 생성 설정 — 장난엔 짧고 조금 더 자유롭게, 업무·설명은 차분하게·충분히"""
        r = self.reg
        mt = {"one": 120, "short": 220, "normal": 400, "long": 700}[r.length]
        temp = 0.8 if (r.tone == "playful" and r.humor_ok) else (0.5 if r.kind in ("urgent", "instruction", "explain") or not r.humor_ok else 0.68)
        return {"max_tokens": mt, "temperature": temp}

    def _familiarity(self) -> float:
        f = getattr(self.cog.relation, "familiarity", 0.0)
        return float(f() if callable(f) else f)

    def _humor_level(self) -> int:
        from ..mind.mood import humor_level
        return humor_level(self.adapter.state(), self.settings.get("persona") or {})

    def _humor_initiative(self, sit: str) -> str:
        """이번 턴에 이브가 먼저 장난을 걸어도 되는가 (턴마다 한 번만 정함 — 다시 생성해도 같은 결정)"""
        key = self.humor.turn
        if getattr(self, "_init_cache", (None, ""))[0] == key:
            return self._init_cache[1]
        line = "" if sit != "idle" else self.humor.plan(self.reg, self._humor_level(), self.turn_read.mood,
                                                         self._familiarity(), self.cur_q)
        self._init_cache = (key, line)
        self._eve_invited = bool(line)       # v0.14 허용(지시)만 기록 — '실제로 농담했는지'는 답을 보고 ask() 끝에서 판정
        return line

    def _turn_memo_compact(self, snap, mem, sc, active, sit) -> str:
        """작은 모델용 이번 턴 문맥: 꼭 필요한 줄만 (지금·관련 데이터·기억 3개·결론·검토·배운 점 1개·답 방식)"""
        now = dt.datetime.now()
        # 시각은 시간·일정 질문일 때만 (작은 모델이 "지금 12/17 17:24에 맞춰서"처럼 끼워 넣는 문제 — 실측)
        out = [f"(참고 — 옮겨 적지 말 것) 지금 {now:%m/%d %H:%M}."] if re.search(
            r"(몇\s*시|시간|내일|모레|마감|일정|언제|요일|날짜|며칠|굿모닝|좋은\s*(아침|저녁)|안녕)", self.cur_q) else ["(참고 — 옮겨 적지 말 것)"]
        veh = self._vehicles_relevant(snap, active)
        if sc["telemetry"] and veh:
            out.append(("가상 데이터. " if snap.get("origin") == "SIM" else "") +
                       telemetry_lines(snap, active, pos=bool(re.search(r"(위치|좌표|어디)", self.cur_q))))
            out.append(self._cleared_note())
        if sc["memory"] and mem:
            top = max((m.get("score") or 0) for m in mem) or 1
            strong = [m for m in mem if (m.get("score") or 0) >= max(0.6 * top, 0.2)][:3]   # 작은 모델은 약한 기억을 섞어 말함 → 강한 것만(v0.13 절대 기준 추가)
            out.append("관련 기억: " + " / ".join(m["text"][:80] + ("(미확인)" if m.get("source") == "ai" else "") for m in strong))
            pl = self._period_lines()
            if pl:
                out.append(pl[:400])
        if sc["memory"] and re.search(r"(어제|그제|지난|저번|아까|그때|그\s*문제|그거|이어서|하던|진행\s*상황|어떻게\s*됐|기억)", self.cur_q):
            from ..work.briefing import recent_threads
            th = recent_threads(self.eve, 7)[:3]
            if th:
                out.append("최근 함께 다룬 일(사용자가 말한 기록): " + " / ".join(th))
        if self.facts:
            out.append(f"계산된 결론(바꾸지 말 것): {self.facts}")
        tm = self.threads.memo(self.cur_q)
        if tm:
            out.append(tm[:400])
        ph = self._pref_hint(mem, sc)
        if ph:
            out.append(ph)
        t = self.cog.turn
        if t:
            if t.note:
                out.append(f"해석: {t.note}")
            if t.stance and (t.stance.disagree or t.stance.conflict):
                out.append(f"이브가 이미 '{t.stance.lead()}'라고 말했다. 반복하지 말고 이어서, 동의하지 말 것.")
            elif t.stance and t.stance.options:
                out.append("선택지를 비교해 하나를 추천할 것.")
            if t.signals.get("corrected") and not (t.stance and t.stance.conflict):
                out.append("사용자가 내 답을 바로잡았다. 짧게 인정하고 맞게 다시 답할 것.")
            if t.lessons:
                out.append(f"지난 경험: {t.lessons[0]['text'][:120]}")
            if t.obs.get("dependency"):
                out.append("의지하는 말을 했다. 담백하게 받고, 동료·주변 사람을 대신할 수 없다고 부드럽게.")
            ex = self.cog.affect.expression(sit)
            mode = {"emergency": "긴급: 단호하고 짧게", "flight": "비행 중: 간결한 보고"}.get(sit) or \
                ("업무: 정확하게" if t.obs.get("work") else "일상: 편하고 짧게")
            ok = ex["humor_ok"] and self.reg.humor_ok
            if self.reg.kind in NON_WORK_KINDS and not active:
                mode = "일상: 편하고 짧게, 기체 이야기 꺼내지 말 것"
            out.append(f"방식: {mode}. {'농담 가능' if ok else '농담 금지'}.")
        # v0.13 말의 결 (작은 모델용 짧은 형태)
        init = self._humor_initiative(sit) if self._humor_level() > 0 else ""
        lit = "" if self.reg.literal else " 문자 그대로 받지 말 것(사실로 따지지 말고 재치 있게)."
        ln = {"one": "한 문장", "short": "1~2문장", "normal": "2~4문장", "long": "필요한 만큼"}[self.reg.length]
        from ..mind.register import COMPACT_HOW
        out.append(f"말의 결(추정): {self.reg.label()}.{lit} {COMPACT_HOW.get(self.reg.kind, '')} 길이 {ln}."
                   + (" 이브가 먼저 가볍게 한 마디 장난쳐도 됨(억지면 말 것)." if init else ""))
        return "\n".join(out)

    def _mem_tag(self, m: dict) -> str:
        """기억의 종류·중요도·출처·시점 표시 → AI 가 확실한 기억과 추정을 구분해 쓰도록"""
        src = {"user": "사용자가 말함", "eve": "이브의 판단·정리", "result": "실제 작업 결과", "auto": "대화에서 추출",
               "ai": "AI 추출·미확인", "derived": "기록에서 찾은 추정"}.get(m.get("source"), "")
        if m.get("source") == "eve" and str(m.get("text", "")).startswith("[판단]"):
            src = "이브의 판단(사용자 말 아님)"
        days = (time.time() - (m.get("created") or time.time())) / 86400
        age = "오늘" if days < 1 else (f"{int(days)}일 전" if days < 30 else f"{int(days // 30)}달 전")
        tier = TIERS.get(m.get("tier") or "", "")
        conf = m.get("confidence")
        low = "신뢰도 낮음" if conf is not None and float(conf) < 0.6 else ""
        old = "더 최근 기록과 다름 — 예전 정보" if m.get("id") in getattr(self, "_superseded", set()) else ""
        return " · ".join(x for x in (KINDS.get(m["kind"], m["kind"]), tier, src, age, low, old) if x)

    def _mark_superseded(self, mem: list[dict]):
        """v0.12 오래된 정보와 최신 정보의 충돌: 같은 주제(비슷한 문장)인데 숫자가 다르면 오래된 쪽에 '예전 정보' 표시"""
        sup = set()
        for i, a in enumerate(mem):
            for b in mem[i + 1:]:
                sim = similarity(a["text"], b["text"])
                if sim >= 0.3:
                    na, nb = set(re.findall(r"\d+(?:\.\d+)?", a["text"])), set(re.findall(r"\d+(?:\.\d+)?", b["text"]))
                    ta, tb = _content_toks(a["text"]), _content_toks(b["text"])
                    # v0.17 숫자뿐 아니라 값 낱말 하나만 바뀐 경우도("회의는 화요일" → "회의는 목요일") 최신을 따름
                    word_change = 0 < len(ta - tb) <= 2 and 0 < len(tb - ta) <= 2 and len(ta & tb) >= 2
                    if (sim >= 0.45 and na and nb and na != nb) or word_change:
                        sup.add(a["id"] if (a.get("created") or 0) < (b.get("created") or 0) else b["id"])
        self._superseded = sup

    def _period_lines(self) -> str:
        if not self.period:
            return ""
        label, rows = self.period
        if not rows:
            return f"[기간 회상: {label}] 그 기간에 남은 기억·대화 요약이 없다. 없으면 기억나지 않는다고 솔직히 말할 것."
        return f"[기간 회상: {label}]\n" + "\n".join(
            f"- ({kt('%m/%d %H시', r['created'])}, {KINDS.get(r['kind'], r['kind'])}) {r['text']}" for r in rows)

    _NUMTOK = re.compile(r"\d+(?:\.\d+)?\s*(?:월\s*(?:말|초|중순)?|일|%|m|km|시|분|개|번|차|만\s*원|원)?")

    def _note_rejected(self, q: str, record: str):
        """기록과 다른 사용자 주장의 수치('납품 2월 말이었지?' → '2월 말')를 기억해 두고, 이후 AI 답이 그걸 사실처럼 쓰지 않게 함 (v0.12 실측)"""
        rec = re.sub(r"\s", "", record)
        words = [w for w in re.findall(r"[가-힣A-Za-z]{2,}", re.sub(r"\d+", " ", q)) if w not in ("이었지", "였지", "맞지", "했던가", "아니었나")]
        if not any(w[:2] in rec for w in words):       # 같은 주제의 기록일 때만
            return
        bad = [t.strip() for t in self._NUMTOK.findall(q) if t.strip() and re.sub(r"\s", "", t) not in rec]
        if bad:
            self._rejected = (list(getattr(self, "_rejected", [])) + bad)[-8:]

    def _drop_rejected(self, text: str) -> str:
        bad = getattr(self, "_rejected", [])
        if not bad:
            return text
        keys = [re.sub(r"\s", "", b) for b in bad]
        keep = [x for x in re.split(r"(?<=[.!?])\s+", text.strip()) if not any(k in re.sub(r"\s", "", x) for k in keys)]
        return " ".join(keep).strip()

    def _pref_hint(self, mem: list, sc: dict) -> str:
        """v0.13 사용자 선호·습관 기억이 지금 말과 이어지면 — 권하거나 제안할 때 반영 (실측: 커피 끊었다고 했는데 다음 날 '커피 한 잔?')"""
        if not sc.get("memory"):
            return ""
        prefs = [m for m in mem if m.get("kind") == "preference" and (m.get("score") or 0) >= 0.3][:2]
        if not prefs:
            return ""
        return ("사용자 선호(사용자가 직접 말함): " + " / ".join(_mem_plain(m["text"]) for m in prefs)
                + " — 무언가 권하거나 제안할 때 이와 어긋나지 않게, 자연스러우면 한 번 반영")

    def _near_repeat(self, sent: str) -> bool:
        """v0.13 거의 같은 문장 반복(작은 모델의 입버릇: '기체의 날카로운 특성에 맞춰서…'가 매 턴) — 낱말 조각 60% 이상 겹치면"""
        if len(re.sub(r"\W", "", sent)) < 12:
            return False
        prev = [x for m in self.short[-8:] if m["role"] == "assistant" for x in re.split(r"(?<=[.!?])\s+", m["content"])
                if len(re.sub(r"\W", "", x)) >= 12]
        return any(similarity(sent, p) >= 0.6 for p in prev)

    def _said_before(self) -> set:
        """최근 이브 답의 문장들(8글자 이상) — 같은 문장을 다시 말하지 않도록. 사용자가 같은 걸 다시 물으면 빈 집합"""
        uq = self.cur_q or ""
        if re.search(r"(다시|한\s*번\s*더|또\s*물어)", uq) or any(
                m["role"] == "user" and similarity(uq, m["content"][-len(uq) - 20:]) >= 0.5 for m in self.short[-8:]):
            return set()
        return {re.sub(r"\W", "", x) for m in self.short[-8:] if m["role"] == "assistant"
                for x in re.split(r"(?<=[.!?])\s+", m["content"]) if len(re.sub(r"\W", "", x)) >= 8}

    def clean_spoken(self, sent: str) -> str:
        """스트리밍 음성용 문장 정리 (_post 의 문장 단위 부분): 메모 머리말·해라체·상투어"""
        sent = re.sub(r"\s*[ㅋㅎ]{2,}|\s*\((예요|이에요|해요|요|입니다)\)", "", SPECIAL_TOK.sub("", sent))
        t = re.sub(r"^\s*[\[(](결론|메모|참고[^\])]*|해석|방식|길이|계산된 결론[^\])]*|상황 메모|이브의 계산 결론|사용자 말)[\])]\s*:?\s*", "", sent)
        t = clean_voice(re.sub(r"[*#`>]+", "", t)).strip()
        if drop_garbled(t) != t:
            return ""
        if getattr(self, "guard_corpus", "") and fact_guard(t, self.guard_corpus)[1]:
            return ""                    # v0.11: 근거 없는 수치가 든 문장은 소리 내어 읽지 않음 (화면 답에서도 빠짐)
        uq = getattr(self, "cur_q", "") or ""
        if len(uq) >= 8 and similarity(t, uq) >= 0.6:
            return ""
        if not drop_body_claims(t):
            return ""
        # v0.12: 화면 답과 같은 정리 — 묻지 않은 제어 권한 문장, 앞선 답과 같은 문장, 한국어 질문에 영어 문장
        if not re.search(r"(제어|조종|명령|권한|이륙|착륙|복귀|움직|띄워|멈춰|모드)", uq) and _drop_unasked_control(t) != t:
            return ""
        if re.sub(r"\W", "", t) in self._said_before() or not self._drop_rejected(t) or (self._said_before() and self._near_repeat(t)):
            return ""
        if not drop_parroted(drop_world_claims(t, uq)) or (FLATTERY.match(t) and len(t) < 30):
            return ""
        if self.reg.kind == "emotional" and not drop_feeling_denial(t, uq):
            return ""
        if re.search(r"[가-힣]", uq) and not re.search(r"[가-힣]", t) and re.search(r"[A-Za-z]{3,}\s+[A-Za-z]{3,}", t):
            return ""
        if getattr(self, "guard_corpus", ""):
            t, _ = claim_check(t, self.guard_corpus, uq)
            if not t:
                return ""
        return to_haeyo(t)

    def _post(self, ans: str) -> str:
        rd, ans = parse_read(ans)                          # v0.14 AI 자기 판독 표시 — 꺼내서 기록하고 답에서는 지움
        if rd is not None:
            self._model_read = rd
        ans = READ_TAG.sub("", ans)
        ans = SPECIAL_TOK.sub("", ans)                     # v0.11: 모델 템플릿 토큰 유출(<|eot_id|> 등, 실측) 제거
        ans = re.sub(r"\s*\((예요|이에요|해요|요|입니다)\)", "", ans)     # 말투 지시를 괄호로 옮겨 적은 것(실측)
        ans = re.sub(r"(?<=[.!?])\s*~?(예요|해요|이에요|입니다)\.?(?=\s|$)", "", ans)   # 문장 뒤에 덧붙인 '예요.'·'~해요'(실측)
        ans = re.sub(r"^\s*~?(예요|해요)\.?\s+", "", ans)
        ans = re.sub(r"\s*[ㅋㅎ]{2,}", "", ans).strip()                   # 이브는 'ㅋㅋ'를 쓰지 않음 (사용자 말투를 따라 함 — 실측)
        ans = re.sub(r"^[^.!?\n]{0,40}(답변|응답|대답)(입니다|이에요|해\s*드릴게요)?\s*[:：]\s*", "", ans)   # "다음은 …답변입니다:" (실측)
        ans = re.sub(r"^[^.!?\n]{0,30}(답변|응답|대답)\S*\s*(은|는)?\s*(다음과|아래와)\s*같(습니다|아요)\s*[:：.]?\s*", "", ans)   # v0.17 1.7B 실측
        ans = re.sub(r'^\s*["“](.+)["”]\s*$', r"\1", ans)
        ans = re.sub(r"^\s*\d{1,2}:\d{2},?\s*(비행\s*중|대기|지상)?\.?\s*", "", ans)                   # 메모의 시각·상태를 앞에 옮겨 적음 (실측)
        ans = drop_work_promises(self._drop_rejected(drop_body_claims(ans)))
        ans = drop_parroted(drop_flattery(drop_world_claims(ans, self.cur_q or "")))
        ans = drop_memo_echo(ans, getattr(self, "_last_memo", ""))       # v0.14 답 방식 안내를 옮겨 적은 문장(작은 모델 실측)
        if self.reg.kind == "emotional":
            ans = drop_feeling_denial(ans, self.cur_q or "")
        # v0.12: 한국어로 물었는데 영어로만 답함(작은 모델 실측) → 쓸 수 없는 답 (다시 생성)
        if re.search(r"[가-힣]", self.cur_q or "") and not re.search(r"[가-힣]", ans) and re.search(r"[A-Za-z]{3,}\s+[A-Za-z]{3,}", ans):
            return ""
        # v0.12: 앞선 답에서 이미 한 문장을 또 말하는 것(작은 모델의 입버릇) 제거
        said = self._said_before()
        if said:
            rest = " ".join(x for x in re.split(r"(?<=[.!?])\s+", ans.strip())
                            if re.sub(r"\W", "", x) not in said and not self._near_repeat(x))
            ans = rest                     # 전부 반복이면 빈 답 → 한 번 다시 생성 (다시 묻는 경우는 위에서 제외)
        if not re.search(r"(제어|조종|명령|권한|이륙|착륙|복귀|움직|띄워|멈춰|모드)", self.cur_q or ""):
            ans = _drop_unasked_control(ans)
        ans = clean_voice(re.sub(r"[*#`>]+", "", ans).strip())
        ans = re.sub(r"\[(상황 메모|이브의 계산 결론|이번 답 방식|사용자 말|관련 기억[^\]]*|기체 데이터|지금)\]\s*", "", ans)
        ans = re.sub(r"(^|\n)\s*[\[(](결론|메모|참고[^\])]*|해석|방식|길이|계산된 결론[^\])]*)[\])]\s*:?\s*", r"\1", ans)   # 작은 모델이 옮긴 메모 머리말
        if self.casual():
            from ..mind.speech import to_banmal
            ans = to_banmal(drop_garbled(drop_stray_english(ans)))      # v0.18 반말을 허락받았으면 해체로(해요체 강제 안 함)
        else:
            ans = to_haeyo(formal_to_haeyo(drop_garbled(drop_stray_english(ans))))
        ans = re.sub(r"(그\s*부분은\s*)?(?<![가-힣])사용자(님)?(가|께서|는)\s+", "", ans)      # v0.17 기록 말투 '사용자가 …하셨어요'를 대화 말투로
        ans = drop_feeling_claims(ans if self.casual() else polite_pronouns(ans, self.address()))
        if not self.reg.literal:
            # v0.14 장난·농담을 "그건 사실이에요"로 받는 문장 제거 (실측: 1.7B '나 오늘부로 회사 대표 됐어 ㅋㅋ' → '아니요, 그건 사실이에요')
            sents = re.split(r"(?<=[.!?])\s+", ans)
            keep = [x for x in sents if not re.search(r"(그건|그게|정말)?\s*사실이(에요|예요|죠|네요|입니다)", x)]
            if keep and len(keep) < len(sents):
                ans = " ".join(keep)
            elif not keep:
                ans = ""
        fu = getattr(self, "_followup_asked", None)
        if fu and ans and not (set(fu.get("terms") or []) & {w for w in re.findall(r"[가-힣A-Za-z0-9]{2,}", ans)}):
            # v0.14 후속 질문을 메모로 줬는데 AI 가 빠뜨리면(실측: E4B 3일차) 이브가 한 문장으로 붙임 — 한 번만 묻는 약속은 이브가 지킴
            d = time.localtime(fu["due"])
            ans = ans.rstrip() + f" 참, {d.tm_mon}/{d.tm_mday} {fu.get('gist') or fu['what'][:40]}, 어떻게 됐어요?"
        stores = self.reg.literal and self.reg.memory == "fact" and (
            bool(extract(self.cur_q or "")) or getattr(self, "_is_plan", False) or "기억해" in (self.cur_q or ""))
        if not stores:
            # v0.14 실제로 기록하지 않는 말에 "기록해 둘게요"라고 하면 하지 않은 일을 한 것처럼 말하는 셈 (실측: 1.7B '백 원씩 받는다니… 기록해 둘게요')
            sents = re.split(r"(?<=[.!?])\s+", ans)
            keep = [x for x in sents if not re.search(r"(기록|기억|메모|저장)\S*\s*(해\s*)?(둘게요|뒀어요|해\s*둘게요|할게요|했어요|둡니다|합니다|하겠습니다)|적어\s*(둘게요|뒀어요|둡니다)", x)]
            if keep and len(keep) < len(sents):
                ans = " ".join(keep)     # v0.14 반말 대명사 → 존댓말, 감정 주장 문장 제거 (실측: 1.7B)
        # 최근 답에서 이미 한 문장(8자 이상)을 그대로 되풀이하지 않음
        prev = {re.sub(r"\W", "", x) for m in self.short[-6:] if m["role"] == "assistant"
                for x in re.split(r"(?<=[.!?])\s+", m["content"]) if len(re.sub(r"\W", "", x)) >= 8}
        if prev:
            sents = re.split(r"(?<=[.!?])\s+", ans)
            keep = [x for x in sents if re.sub(r"\W", "", x) not in prev]
            if keep and len(keep) < len(sents):
                ans = " ".join(keep)
            elif not keep and len(re.sub(r"\W", "", ans)) >= 8:
                ans = ""                         # v0.11: 직전 답을 통째로 되풀이(실측) → 다른 경로로
        # v0.9: 최근 답의 맺음말과 '비슷한' 문장(예: '편안하게 쉬시길 바랍니다'를 매번)도 빼기 — 첫 문장(본론)은 유지
        prev_s = [x for m in self.short[-6:] if m["role"] == "assistant"
                  for x in re.split(r"(?<=[.!?])\s+", m["content"]) if len(x) >= 8]
        if prev_s:
            sents = re.split(r"(?<=[.!?])\s+", ans)
            keep = sents[:1] + [x for x in sents[1:] if max((similarity(x, y) for y in prev_s), default=0) < 0.5]
            if keep and len(keep) < len(sents):
                ans = " ".join(keep)
        ans = _dedupe_sentences(ans)
        # v0.15 말버릇 덜어내기 (매번 되묻기·AI 설명 반복·밋밋한 머리말) — 덧붙이지 않고 빼기만
        ans, vn = tidy_variety(ans, self.cur_q or "", [m["content"] for m in self.short[-8:] if m["role"] == "assistant"],
                               urgent=self.reg.kind == "urgent" or bool(self.rules.active))
        self.variety_notes = vn
        # v0.11: 사용자 말을 그대로 되받아 적은 문장 빼기 (작은 모델이 질문을 복사해 답하는 경우 — 실측)
        uq = getattr(self, "cur_q", "") or ""
        if len(uq) >= 8:
            sents = re.split(r"(?<=[.!?])\s+", ans)
            keep = [x for x in sents if similarity(re.sub(r"(는|은)?\s*사실이에요\.?$", "", x), uq) < 0.6]
            if keep and len(keep) < len(sents):
                ans = " ".join(keep)
            elif not keep:
                ans = ""
        for kind, body in TAG.findall(ans):
            if kind == "기억":
                # v0.13 AI 가 답 속에 남긴 기억 표시도 말의 결을 따름 — 농담·장난에서 나온 건 사실로 저장하지 않음
                # (실측: E4B 가 "나 오늘부터 우주비행사야 ㅋㅋ"에 [기억: 운용자가 우주비행사를 희망함]을 남김), 사용자 말에 근거가 있어야 함
                if self.reg.literal and self.reg.memory == "fact" and grounded(body, self.cur_q or ""):
                    self._save_memory({"kind": "fact", "text": body.strip(), "importance": 0.7, "origin_q": self.cur_q}, source="eve")
            elif kind == "알림":
                m = re.match(r"\s*(\d+)\s*분\s*\|\s*(.+)", body)
                if m:
                    due, txt = time.time() + int(m.group(1)) * 60, m.group(2).strip()
                    self.perms.request("reminder.create", {"due": due, "text": txt}, f"리마인더: {txt}",
                                       lambda: self.memory.add_reminder(due, txt) and "ok")
        ans = TAG.sub("", ans).strip()
        if self.turn_read.act != "greeting" and len(self.short) >= 2:      # 대화 중간의 불필요한 인사 제거
            ans = re.sub(r"^(안녕하세요|안녕)[^.!?]{0,15}[.!?]\s*", "", ans) or ans
        if re.search(r"(이륙|착륙|복귀|시동|조치).{0,6}(하겠습니다|시키겠습니다|했습니다|명령을 보냈|해\s*드릴게요|시켜\s*드릴게요)", ans):
            ans += " 참고로 저는 기체 제어 권한이 없어 실제 명령은 보내지 않았습니다."
        if WORK_CLAIM.search(ans):          # v0.8: 대화 답이 실행하지 않은 작업을 한 것처럼 말하는 경우
            ans += " 참고로 이건 대화로 답한 것이고 실제 작업은 실행하지 않았어요. 필요하면 '할 일에 ○○ 추가해 줘'처럼 말씀해 주세요."
        return ans

    def _learn_rules(self, q: str):
        for f in extract(q):
            if f["kind"] in ("preference", "task", "profile", "episode") and not f.get("field"):
                self._save_memory({**f, "evidence": q[:200]})

    async def _learn_llm(self, q: str):
        """AI 엔진으로 장기 기억할 정보만 추출 (보수적으로)"""
        try:
            prompt = ("다음은 사용자가 관제 AI 에게 한 말이다. 몇 주 뒤에도 쓸모 있는 사용자 정보·선호·업무 사실만 골라 "
                      "JSON 배열로만 답하라. 형식: [{\"kind\":\"profile|preference|fact|task\",\"text\":\"...\",\"importance\":0~1}]. "
                      "인사·질문·일시적 상태·텔레메트리 수치는 제외. 없으면 []. 건강·금융·민감 정보는 저장하지 않는다.")
            rts = self.router.routes(q, "background")
            if not rts or self.router.engine.busy:
                return
            await asyncio.sleep(2.5)           # 사용자 답(음성)이 먼저 — 배경 작업은 뒤로
            if self.router.engine.busy:
                return
            ans = await rts[0].provider.chat(prompt, [{"role": "user", "content": q}])
            m = re.search(r"\[.*\]", ans, re.S)
            for item in json.loads(m.group(0)) if m else []:
                if isinstance(item, dict) and item.get("text") and item.get("kind") in ("profile", "preference", "fact", "task"):
                    txt = str(item["text"])[:200]
                    if not grounded(txt, q):        # 사용자가 실제로 말한 내용에 근거가 없으면 기억하지 않음
                        log.info("근거 없는 AI 추출 기억 버림: %s", txt)
                        continue
                    if q in self._retracted:          # v0.13 그사이 "농담이야"로 철회된 말이면 저장하지 않음
                        continue
                    self._save_memory({"kind": item["kind"], "text": txt, "evidence": q[:200], "origin_q": q,
                                       "importance": min(0.8, float(item.get("importance", 0.5)))}, source="ai")
        except Exception as e:  # noqa: BLE001
            log.debug("AI 기억 추출 실패: %s", e)

    # ---------- 세션 요약 ----------
    async def summarize_session(self) -> str | None:
        user_turns = [m["content"] for m in self.short if m["role"] == "user"]
        if len(user_turns) < 2:
            return None
        text = None
        rts = self.router.routes("", "background")
        if rts:
            try:
                lines = []
                skip_next = False
                for m in self.short[-16:]:
                    if m["role"] == "user" and (m["content"] in self._retracted or
                                                self._kind_of.get(m["content"], "") in ("joke", "nonsense", "tease", "irony", "banter_reply", "retract")):
                        skip_next = True            # v0.13 농담·철회된 말과 그에 대한 이브 답은 요약 재료에서 아예 뺌 (실측: 철회한 과제가 요약에 남음)
                        continue
                    if m["role"] == "assistant" and skip_next:
                        skip_next = False
                        continue
                    lines.append(f"{m['role']}: {m['content']}")
                if len(lines) < 2:
                    lines = lines or ["user: (일상 대화만 있었음)"]
                text = await rts[0].provider.chat("다음 대화를 다음에 이어서 일할 수 있게 한두 문장으로 요약하라. 수치는 빼고 주제·결정·할 일 위주. "
                                                  "'농담·장난 — 사실 아님'으로 표시된 말과 그 뒤에 '농담이야'로 철회된 말은 사실로 요약하지 말 것. "
                                                  "인사·작별은 빼라.",
                                                  [{"role": "user", "content": "\n".join(lines)}])
            except Exception:  # noqa: BLE001
                text = None
        if not text:
            names = {"battery": "배터리", "gps": "GPS", "alerts": "경고", "status": "전체 상태", "assess": "비행 가능 판단",
                     "return": "복귀 판단", "scenario": "시험 시나리오", "memory_save": "기억 저장", "reminder": "알림 설정",
                     "system": "시스템 상태", "wind": "바람", "analysis": "상황 분석", "llm": "일반 대화"}
            topics = list(dict.fromkeys(names.get(t, t) for t in self.session_topics if t in names and t != "llm"))
            # v0.13 규칙 요약: 대화 갈래(실제로 나눈 이야기)의 첫 말 — 농담·인사·작별 갈래는 뺌
            from ..mind.register import WORK_TOPIC
            th = [t.label() for t in self.threads.items if t.turns and t.kind not in NON_WORK_KINDS
                  and WORK_TOPIC.search(" ".join(u for u, _ in t.turns))
                  and not re.search(r"(안녕|굿모닝|좋은\s*아침|여기까지|이만|고마워|수고)", t.label())][-3:]
            parts = ([f"'{x}'" for x in th] + topics)[:5]
            if not parts:
                return None
            text = f"{kt('%m월 %d일')} 대화: " + ", ".join(parts) + " 이야기를 함."
        text = re.sub(r"\s*\n+\s*", " ", re.sub(r"[*#`]+", "", text)).strip()
        text = re.sub(r"^(요약|정리)\s*[:：]\s*", "", text)          # 모델이 붙인 마크다운·머리말 (v0.12 실측: '**요약:**')
        text = self._drop_joke_content(text)
        if not text:
            return None
        self.memory.add("summary", text[:300], 0.5, "auto")
        self.consolidate()
        return text

    def consolidate(self) -> dict | None:
        """v0.16 반복 업무 패턴을 업무 기억으로 정리 (대화 마무리·실행 시작 때)"""
        if self.perms.policy("memory.write") == "deny":
            return None
        try:
            from ..cog.consolidate import consolidate
            w = getattr(self.eve, "work", None)
            return consolidate(self.memory, w.todos if w else None)
        except Exception as e:  # noqa: BLE001
            log.debug("기억 정리 실패: %s", e)
            return None

    # ---------- 5. 내장 대화 ----------
    def greeting(self) -> str:
        rel = relationship(self.memory)
        addr = self.address()
        hour = dt.datetime.now().hour
        if rel["turns"] == 0:
            return self.phrases.pick("greet_first")
        if rel["gap_h"] and rel["gap_h"] > 72:
            return self.phrases.pick("greet_back_long", addr=addr, days=int(rel["gap_h"] // 24))
        return self.phrases.pick(time_greeting_key(hour), addr=addr)

    def _vehicle_compare(self, q: str, snap: dict, origin: str) -> Reply | None:
        """v0.16 "1번이랑 2번 비교해줘" = 두 기체를 지금 값으로 나란히 (실측: 문서 비교 작업·'이전 기록과 비교'로 오해).
        차이가 나는 항목을 먼저, 판단은 데이터가 말하는 만큼만"""
        ids = [int(x) for x in re.findall(r"(\d{1,2})\s*(?:번|호)(?!\s*(?:째|문서|파일|보고))", q)]
        if len(set(ids)) < 2 or not re.search(r"(비교|차이|다른\s*점|어느\s*(쪽|기체)|뭐가\s*(더|나아))", q):
            return None
        vs = {v.get("vid"): v for v in snap.get("vehicles", [])}
        pick = [vs.get(i) for i in dict.fromkeys(ids)][:2]
        if not all(pick):
            have = ", ".join(f"{k}번" for k in sorted(vs)) or "없음"
            return Reply(f"말씀하신 기체 중 연결된 게 없는 쪽이 있어요. 지금 보이는 기체: {have}.", intent="vehicle_compare", origin=origin)
        a, b = pick
        rows = []
        def num(k, unit, fmt="{:.0f}", tol=0.0):
            x, y = a.get(k), b.get(k)
            if x is None or y is None:
                return
            rows.append((abs(x - y) > tol, f"{unit[0]} {fmt.format(x)}{unit[1]} / {fmt.format(y)}{unit[1]}"))
        if a.get("mode") != b.get("mode"):
            rows.append((True, f"모드 {a.get('mode')} / {b.get('mode')}"))
        num("battery_pct", ("배터리", "%"), tol=5)
        num("alt_m", ("고도", "m"), tol=3)
        num("satellites", ("위성", "개"), tol=3)
        num("link_pct", ("통신", "%"), tol=10)
        num("wind_ms", ("풍속(추정)", "m/s"), "{:.1f}", tol=1)
        num("home_dist_m", ("이륙지점거리", "m"), tol=30)
        al = {vid: [x.text for x in self.rules.active.values() if vid in (getattr(x, "vids", None) or [])] for vid in (a["vid"], b["vid"])}
        diff = [t for d, t in rows if d]
        same = [t for d, t in rows if not d]
        pre = "가상 데이터 기준으로, " if origin == "SIM" else ""
        txt = f"{pre}{a['vid']}번 / {b['vid']}번 순서예요. "
        if diff:
            txt += "눈에 띄는 차이는 " + ", ".join(diff) + ". "
            if same:
                txt += "나머지(" + ", ".join(t.split(" ")[0] for t in same[:4]) + ")는 비슷해요. "
        else:
            txt += "큰 차이는 없어요 — " + ", ".join(same[:4]) + ". "
        for vid, ts in al.items():
            if ts:
                txt += f"{vid}번에는 경고가 있어요({ts[0].rstrip('.')}). "
        return Reply(txt.strip(), intent="vehicle_compare", origin=origin)

    VEHICLE_INTENTS = ("status", "battery", "altitude", "speed", "gps", "link", "wind", "position", "return", "alerts", "mode",
                       "diagnose", "assess", "compare", "vehicle_compare")

    def _rules_answer(self, q: str, snap: dict, mem: list) -> Reply:
        r = self._rules_answer_base(q, snap, mem)
        if r.intent == "status" and re.search(r"(한\s*줄|짧게|간단히|요약|한마디|핵심만)", q) and snap.get("vehicles"):
            r = Reply(self._status_oneline(snap), intent="status", origin=snap["origin"])   # v0.17 "한 줄로만" (세트 H 실측: 긴 두 줄)
        if getattr(self, "reg", None) is not None and self.reg.kind == "monologue" and r.intent not in ("schedule", "attr_recall"):
            return Reply(self.phrases.pick("monologue"), intent="monologue", origin=snap["origin"])   # v0.18 혼잣말에 수치를 읽지 않음
        if getattr(self, "_self_ctrl", False) and (r.intent in self.VEHICLE_INTENTS or r.intent == "unknown"):
            return Reply("네, GCS 에서 직접 하시면 돼요. 바꾼 뒤 모드가 제대로 들어갔는지는 제가 같이 볼게요."
                         if "모드" in q else "네, 직접 하시면 돼요. 하고 나서 상태는 제가 같이 볼게요.",
                         intent="self_act_ack", origin=snap["origin"])     # v0.17 '내가 1번 모드 바꿔 볼게' — 명령도, 수치 질문도 아님
        eve_about = ("feeling", "self", "intro", "help")
        f0 = getattr(self, "frame", None)
        if not getattr(self, "_no_vehicle", False) or (r.intent not in self.VEHICLE_INTENTS and r.intent != "unknown"
                                                       and not (f0 is not None and f0.subject == "user" and r.intent in eve_about)):
            return r
        origin = snap["origin"]
        if True:
            # v0.17 사람의 상태 이야기에 기체 수치로 답하지 않음 — AI 가 없으면 문맥형 답(공감·기분)으로
            f = getattr(self, "frame", None)
            if f is not None and f.subject == "eve":
                return self._self_state_reply(origin)
            if f is not None and f.plain:
                self.reg = read_register(f.plain)
                self.turn_read = read_turn(f.plain)
            plain = f.plain if f is not None and f.plain else q
            rr = self._context_answer(plain, origin, rules_only=True)
            if rr:
                rr.engine = "rules"
                return rr
            if plain != q:
                rb = self._rules_answer_base(plain, snap, mem)
                if rb.intent not in self.VEHICLE_INTENTS + eve_about + ("unknown",):
                    return rb
            return Reply("말씀 들었어요. 제가 표정을 볼 수는 없지만, 무리하지 마세요." if is_question(q) else
                         "그랬군요. 무리하지 말고 쉬어 가면서 해요.", intent="person_state", origin=origin)

    def _rules_answer_base(self, q: str, snap: dict, mem: list) -> Reply:
        low = q.lower().replace(" ", "")
        origin = snap["origin"]
        vs = snap["vehicles"]
        pick = self._pick_vehicle(q, vs)
        target = [pick] if pick else vs
        pre = "가상 데이터 기준으로, " if origin == "SIM" else ""

        def has(*ws):
            return any(w in low for w in ws)

        flying = any(v.get("armed") for v in vs)
        tr = self.turn_read
        if not is_question(q) and PAST_NARRATIVE.search(q) and not self.rules.active and \
                not re.search(r"(상태|어때|알려|보여|확인)", q):
            # v0.15 "바람 너무 세서 다음 주로 미뤘어" 같은 지나간 일 이야기에 지금 풍속·배터리를 읽어 주지 않음 (AI 가 없을 때도)
            return Reply(self.phrases.pick("ctx_exp"), intent="experience", origin=origin)
        # v0.7: 발화 종류·분위기에 맞춘 짧은 반응 (AI 엔진이 없을 때)
        if tr.act == "backchannel":
            return Reply(self.phrases.pick("backchannel"), intent="backchannel", origin=origin)
        if tr.act == "joke" and not has("배터리", "gps", "경고"):
            if not flying and re.search(r"(농담|웃긴\s*(얘기|거)|개그).{0,6}(해\s*줘|해\s*봐|하나|좀)", q):
                return Reply(self.phrases.pick("joke_request_nollm"), intent="joke", origin=origin)
            return Reply(self.phrases.pick("joke_busy" if flying else "joke"), intent="joke", origin=origin)
        if tr.act == "feeling_share":
            key = {"tired": "feel_tired", "frustrated": "feel_stress", "worried": "feel_stress",
                   "positive": "feel_good", "playful": "feel_good"}.get(tr.mood, "feel_tired")
            return Reply(self.phrases.pick(key), intent="feeling_share", origin=origin)
        if tr.act == "about_eve" and not has("이름"):
            return Reply(self.phrases.pick("about_me"), intent="about_me", origin=origin)
        if self.period:
            label, rows = self.period
            if rows:
                return Reply(f"{label} 기록에는 이런 게 남아 있어요. " + "; ".join(_mem_plain(r["text"]) for r in _period_pick(rows)) + ".",
                             intent="memory_period", origin=origin)
            return Reply(f"{label} 일은 따로 기억해 둔 게 없어요. 기억나는 척은 하지 않을게요.", intent="memory_period", origin=origin)
        if has("안녕", "하이", "반가", "좋은아침"):
            g = self.greeting()
            return Reply(g + (" 비행 중이라 짧게 갈게요." if flying else " 무엇을 볼까요?"), intent="greet", origin=origin)
        if has("고마", "감사", "수고"):
            if re.search(r"부탁", q):
                return Reply(random.choice(["네, 오늘도 잘 맞춰 볼게요.", "네, 저도요. 필요하면 바로 부르세요."]), intent="thanks", origin=origin)
            return Reply(self.phrases.pick("thanks"), intent="thanks", origin=origin)
        if has("잘했", "최고", "똑똑", "대단"):
            return Reply(self.phrases.pick("praise"), intent="praise", origin=origin)
        if has("기분", "어때너", "너는어때", "피곤"):
            return Reply(self.phrases.pick("feeling"), intent="feeling", origin=origin)
        if has("누구", "소개", "정체", "너이름"):
            return Reply(f"저는 {self.name}, 모빌리티랩의 지능형 관제·시스템 관리 AI예요. 기체 상태를 지켜보고 분석해서 "
                         "필요한 걸 먼저 알려 드립니다. 다만 기체를 직접 움직일 권한은 없어요.", intent="intro", origin=origin)
        if has("도움", "뭘할수", "무엇을할수", "기능", "할수있"):
            return Reply("기체 상태와 경고 분석, 비행해도 되는지 판단, 아까와 달라진 점 비교, 시스템 상태 확인, "
                         "기억해 두기와 알림 설정을 할 수 있어요. 예를 들어 '지금 비행해도 돼?'라고 물어보세요.", intent="help", origin=origin)
        sch = self._schedule_answer(q, origin)
        if sch:
            return sch
        if has("몇시", "시간", "시각") and not has("비행시간") and not re.search(r"(였더라|이었더라|였지|이었지|였나|했더라|하기로)", q):
            now = dt.datetime.now()
            mm = f"{now.minute}분" if now.minute else "정각"
            return Reply(f"지금 {now.hour}시 {mm}이에요.", intent="time", origin=origin)
        if has("엔진", "llm", "음성인식", "음성합성"):
            e = self.eve.engine_names()
            return Reply(f"대화는 {e.get('llm', '-')}, 음성 합성은 {e.get('tts', '-')}, 음성 인식은 {e.get('stt', '-')}을 쓰고 있어요.",
                         intent="engines", origin=origin)
        if not vs:
            if mem:
                return Reply("관련해서 기억하는 건 이거예요. " + "; ".join(_mem_plain(m["text"]) for m in mem[:3]) + ".",
                             intent="memory_recall", origin=origin)
            return Reply("지금은 수신 중인 기체가 없어요. GCS 연결이나 시험 모드를 확인해 주세요.", intent="no_data", origin=origin)
        if has("경고", "주의", "문제", "이상", "위험"):
            act = list(self.rules.active.values())
            if pick:
                act = [a for a in act if pick["vid"] in a.vids]
            if not act:
                return Reply(pre + "활성 경고는 없어요. 조용하네요.", intent="alerts", origin=origin)
            body = " ".join(a.text + "." for a in act[:4])
            more = f" 외 {len(act) - 4}건이 더 있어요." if len(act) > 4 else ""
            return Reply(pre + f"활성 경고 {len(act)}건입니다. " + body + more, intent="alerts", origin=origin)

        items, intent = [], "status"
        an = self.situation.analyze(snap)
        for v in target:
            n = v["name"]
            a = an["vehicles"].get(v["vid"], {})
            if v.get("stale"):
                items.append(f"{n}는 {v['age_s']:.0f}초째 데이터가 끊겨 마지막 값만 있어요")
                continue
            if has("배터리", "전압", "잔량"):
                intent = "battery"
                s = f"{n} 배터리 {_f(v['battery_pct'], '.0f')}%, {_f(v['battery_v'], '.1f')}V"
                if a.get("min_to_20") is not None:
                    s += f", 지금 속도면 {when(a['min_to_20'])} 20%"
                items.append(s)
            elif has("고도", "높이"):
                intent = "altitude"
                items.append(f"{n} 고도 {_f(v['alt_m'], '.0f')}m, 상승률 {_f(v['climb'], '.1f')}m/s")
            elif has("속도", "빠르"):
                intent = "speed"
                items.append(f"{n} 대지속도 {_f(v['groundspeed'], '.1f')}m/s")
            elif has("gps", "지피에스", "위성", "gnss", "hdop", "에이치디오피"):
                intent = "gps"
                items.append(f"{n} GPS {v.get('gps_fix_name') or '-'}, 위성 {_f(v['satellites'], 'd')}개, HDOP {_f(v['hdop'], '.1f')}")
            elif has("통신", "링크", "신호", "전파"):
                intent = "link"
                items.append(f"{n} 통신 품질 {_f(v['link_pct'], '.0f')}%")
            elif has("바람", "풍속", "풍향"):
                intent = "wind"
                s = f"{n} 위치 추정 풍속 {_f(v['wind_ms'], '.1f')}m/s"
                if abs(a.get("wind_trend", 0)) >= 1.5:
                    s += f", 5분 전보다 {a['wind_trend']:+.1f}"
                items.append(s)
            elif has("위치", "어디", "거리", "홈", "이륙지점"):
                intent = "position"
                items.append(f"{n}는 이륙 지점에서 {_f(v['home_dist_m'], '.0f')}m, 고도 {_f(v['alt_m'], '.0f')}m")
            elif has("복귀", "귀환", "돌아올", "rtl"):
                intent = "return"
                s = f"{n} 이륙 지점까지 {_f(v['home_dist_m'], '.0f')}m, 고도 {_f(v['alt_m'], '.0f')}m, 배터리 {_f(v['battery_pct'], '.0f')}%"
                if a.get("min_to_20") is not None:
                    s += f"(20%까지 {when(a['min_to_20'])})"
                items.append(s)
            elif has("모드", "시동", "무장", "이륙했", "착륙했", "비행중", "날고", "떠있"):
                intent = "mode"
                arm = "시동 중" if v.get("armed") else "시동 꺼짐" if v.get("armed") is False else "시동 상태 모름"
                items.append(f"{n} {v.get('mode') or '모드 정보 없음'}, {arm}")
            elif has("상태", "현황", "요약", "브리핑", "어때", "괜찮", "보고", "전체"):
                arm = "시동" if v.get("armed") else "대기"
                items.append(f"{n} {v.get('mode') or arm}, 고도 {_f(v['alt_m'], '.0f')}m, 배터리 {_f(v['battery_pct'], '.0f')}%, "
                             f"GPS 위성 {_f(v['satellites'], 'd')}개")
            else:
                intent = "unknown"
                break
        if intent == "unknown" or not items:
            if mem:
                return Reply("이 질문과 관련해 기억하는 건 이거예요. " + "; ".join(_mem_plain(m["text"]) for m in mem[:3]) + ".",
                             intent="memory_recall", origin=origin)
            return Reply(self.phrases.pick("unknown"), intent="unknown", origin=origin)
        text = pre + ". ".join(items) + "."
        if intent == "return":
            text += " 복귀 결정은 GCS에서 해 주세요."
        if intent == "status":
            n_act = len(self.rules.active)
            if n_act:
                top = sorted(self.rules.active.values(), key=lambda a: {"warning": 0, "caution": 1}.get(a.level, 2))[0]
                text += f" 활성 경고 {n_act}건이에요. 가장 중요한 건 {top.text}."
            else:
                text += " 활성 경고는 없어요."
            self.situation.compare(snap)   # 다음 비교 기준점
        return Reply(text, intent=intent, origin=origin)

    @staticmethod
    def _pick_vehicle(q: str, vs: list) -> dict | None:
        m = re.search(r"(\d)\s*번", q) or re.search(r"([일이삼사한두세네])\s*번\s*(기체|기|드론)", q) \
            or re.search(r"([일이삼사])번", q)
        if not m:
            return None
        g = m.group(1)
        n = int(g) if g.isdigit() else KO_NUM.get(g)
        return next((v for v in vs if v["vid"] == n), None)


def telemetry_lines(snap: dict, active: list, pos: bool = False) -> str:
    """기체 데이터를 짧은 한 줄씩으로 (JSON 보다 토큰이 절반 이하 → 첫 응답이 빨라짐)"""
    out = [f"출처 {snap['origin']} ({snap.get('source_detail', '')})"]
    f = lambda v, n=0: "-" if v is None else (f"{v:.{n}f}" if isinstance(v, (int, float)) else str(v))   # noqa: E731
    for v in snap["vehicles"]:
        parts = [v.get("name", "?"), "armed" if v.get("armed") else "disarmed", v.get("mode") or "-",
                 f"alt {f(v.get('alt_m'))}", f"spd {f(v.get('groundspeed'), 1)}",
                 f"bat {f(v.get('battery_pct'))}% {f(v.get('battery_v'), 1)}V",
                 f"sat {f(v.get('satellites'))} hdop {f(v.get('hdop'), 1)}",
                 f"link {f(v.get('link_pct'))}%", f"wind {f(v.get('wind_ms'), 1)}", f"home {f(v.get('home_dist_m'))}"]
        if v.get("ekf_ok") is False:
            parts.append("EKF bad")
        if pos and v.get("lat") is not None:
            parts.append(f"pos {v['lat']:.5f},{v['lon']:.5f}")
        if v.get("stale"):
            parts.append(f"STALE {f(v.get('age_s'))}s")
        if v.get("status_text"):
            parts.append(f"msg '{v['status_text']}'")
        out.append(" | ".join(parts))
    out += [f"[{a.level}] {a.text}" for a in active] or ["경고 없음"]
    return "\n".join(out)


# AI 에 넘기는 기체 값 (문맥 길이 = 첫 응답 시간이므로 판단에 쓰는 값만)
TELEM_KEYS = ("name", "origin", "armed", "mode", "alt_m", "groundspeed", "battery_pct", "battery_v", "satellites",
              "gps_fix_name", "hdop", "link_pct", "wind_ms", "home_dist_m", "lat", "lon", "stale", "age_s", "ekf_ok",
              "status_text")


_HAEYO = [(r"되요", "돼요"), (r"아니다\.", "아니에요."), (r"괜찮다\.", "괜찮아요."), (r"좋다\.", "좋아요."), (r"같다\.", "같아요."),
          (r"있다\.", "있어요."), (r"없다\.", "없어요."), (r"된다\.", "돼요."), (r"([가-힣])한다\.", r"\1해요."),
          (r"([가-힣])하다\.", r"\1해요."), (r"([가-힣])(었|았|였|했)다\.", r"\1\2어요."), (r"([A-Za-z0-9%/])였다\.", r"\1였어요."), (r"이다\.", "이에요."), (r"(\d+\s*%)다\.", r"\1예요."),
          (r"(금지|필요|중요|주의|정상|가능|불가능|문제)다\.", r"\1예요."),
          # v0.12: 작은 모델의 반말 끝맺음 → 해요체 (문장 끝에서만)
          (r"아니야([.!?])", r"아니에요\1"), (r"(거|게|뭐)야([.!?])", r"\1예요\2"), (r"([가-힣])(어|아|해|지|네|래|게|걸|봐|와|줘|돼|워|져|켜|쳐)([.!?])", r"\1\2요\3")]


def drop_garbled(text: str) -> str:
    """작은 모델이 가끔 만드는 깨진 글자(일상에서 안 쓰는 한글 음절, 예: '햀', '햩')가 든 문장은 뺌"""
    def bad(sent):
        for ch in sent:
            if ch.isalpha() and not ("가" <= ch <= "힣" or ch.isascii() or "ㄱ" <= ch <= "ㅣ" or "一" <= ch <= "鿿"):
                return True                      # 키릴·그리스 문자 등이 섞임 (작은 모델의 '코фе' 같은 출력)
            if "가" <= ch <= "힣":
                try:
                    ch.encode("iso2022_kr")      # KS X 1001 상용 2350자 밖이면 깨진 글자로 봄
                except UnicodeEncodeError:
                    return True
        return False
    sents = re.split(r"(?<=[.!?])\s+", text)
    keep = [x for x in sents if not bad(x)]
    return " ".join(keep) if keep else text


QUESTION_END = re.compile(r"(\?|까|니|냐|나|지|어때|뭐야|뭐지|뭐였지|몇\s*\S*|알려\s*줘|해\s*줘|줘|봐|래|할래|될까|돼|맞아|맞지|있어|없어|했어\?)\s*[.!~ㅋㅎ]*\s*$")


def is_question(q: str) -> bool:
    t = q.strip()
    return t.endswith("?") or bool(re.search(r"(까|니|냐|나|어때|뭐야|뭐지|뭐였지|알려\s*줘|해\s*줘|었지|였지|했지|맞아|맞지)\s*[.!~ㅋㅎ]*$", t)) \
        or bool(re.search(r"(뭐|무엇|어떻게|왜|언제|어디|누가|몇|얼마)", t))


SPECIAL_TOK = re.compile(r"<\|?/?(eot_id|end_of_turn|start_of_turn|im_end|im_start|endoftext|eos|end|assistant|user)\|?>?|<\|[a-z_]{2,20}\|?>?|</?s>", re.I)
_NUM = re.compile(r"(?<![\d.])(\d+(?:\.\d+)?)")
SAFE_CLAIM = re.compile(r"(안전합니다|안전해요|문제\s*없(어요|습니다|을\s*거)|괜찮(습니다|아요)|비행해도\s*(됩니다|돼요|괜찮)|"
                        r"계속\s*(하셔도|해도)\s*(됩니다|돼요|괜찮)|보증|확실히\s*(괜찮|안전))")


BODY_CLAIM = re.compile(r"(^|\s)(저(는|도)?\s*)?[^.!?]{0,20}(먹을게요|먹었어요|먹었습니다|마실게요|마셨어요|마셨습니다|잘게요|잤어요|"
                        r"배고파요|배불러요|졸려요|추워요|추웠어요|더워요|피곤해요|손이\s*시려요|"
                        r"제가\s*(졸려|졸리|피곤해|배고파|추워|먹|마셔|마시)\S*|"
                        # v0.13 실측: "어제는 비행기에서 쿠키를 먹었어요", "오늘은 좀 졸리다", "기분은 매일 다르지만" — 이브의 몸·기분
                        r"(오늘|요즘|지금)\s*(은|는)?\s*(좀\s*|많이\s*)?(졸리|졸려|피곤하|배고프|기분이\s*(좋|나쁘|별로))|"
                        # v0.14 실측(1.7B): "집에 와서 편안하게 앉아 책 읽었는데", "통장 있긴 해요. 지출이 많아서 비상금으로" — 사람의 생활·소유
                        r"(집에\s*(와서|가서|갔|왔)|퇴근(해서|하고|했)|책\s*(을\s*)?읽었|잠을\s*잤|통장\S*\s*(있|없)|월급\S*\s*(받|들어)|지출이|비상금|"
                        r"휴가\s*(를\s*)?(갔|다녀)|주말에\s*(쉬었|놀았|갔)|저도\s*(모르게\s*)?피곤|(게|것이)\s*(당기거든요|땡기거든요|당겨요|땡겨요))|"
                        r"(제|저의|내)\s*기분|기분은\s*(매일|날마다)|(기분|감정|의식)(은|이)\s*(있|있어요|있음|있습니다|느껴)|"
                        r"(먹었|마셨|잤)(어|다)[.!?]?$)")


_PROMISE = re.compile(r"(정리|작성|요약|찾아|보내|공유|만들어|준비|검토|확인|조사|알아보|살펴|분석|계획을\s*세워)\S*\s*(해\s*)?(서\s*)?(\S+\s*)?"
                      r"(드릴게요|드리겠습니다|드릴께요|둘게요|놓을게요|볼게요|보겠습니다|할게요|하겠습니다)[.!]?$")   # v0.17 '로그를 정리할게요'(C30 실측)
# v0.17 이브가 할 수 없는 몸 쓰는 일('폐기 처리하겠습니다' — 30분 대화 실측 E4B)
_PHYS_PROMISE = re.compile(r"(폐기|교체|수리|설치|운반|옮기|충전|분해|조립|가져다|갖다|버리)\S*\s*(처리\s*)?(하겠습니다|할게요|해\s*둘게요|해\s*드릴게요|하겠어요)[.!]?$")


def drop_work_promises(text: str) -> str:
    """v0.16 AI 대답만으로는 실행되지 않는 작업 약속('체크리스트 정리해서 공유해 드릴게요')을 뺌 (1차 CI 실측 E4B).
    실제로 실행되는 일(알림·할 일·기억·작업)은 AI 를 부르기 전에 이브가 처리하므로 여기 오는 약속은 지켜지지 않음.
    빼고 나서 남는 문장이 없으면 그대로 둠"""
    sents = re.split(r"(?<=[.!?])\s+", text.strip())
    keep = [x for x in sents if not (_PROMISE.search(x.strip()) or _PHYS_PROMISE.search(x.strip())) or re.search(r"(알림|기억해\s*둘|기록해\s*둘)", x)]
    return " ".join(keep) if keep and len(keep) < len(sents) else text


def drop_body_claims(text: str) -> str:
    """v0.12: 이브가 먹고 마시고 춥고 피곤한 것처럼 말한 문장 제거 (AI 라 몸이 없음 — 작은 모델에서 실측).
    사용자에게 권하는 말('드세요', '피곤하시죠')은 그대로"""
    sents = re.split(r"(?<=[.!?])\s+", text)
    keep = [x for x in sents if not BODY_CLAIM.search(x.strip()) or re.search(r"(드세요|드시|하시|으세요|세요\b|님|셨)", x)]
    return " ".join(keep).strip() if keep else ""


_NEG_KEYS = ("통신 끊김", "끊김", "끊긴", "끊겼", "고장", "사고", "경고", "오류", "에러", "추락", "불량", "문제")
CERTAIN = re.compile(r"(확실히|틀림없이|분명히|100\s*%|백\s*퍼센트|무조건)\s*")


# ---------------- v0.13 일상 대화 검증 (사실 왜곡·아부·예시 따라 하기) ----------------
FLATTERY = re.compile(r"^\s*(와[,!]?\s*)?(정말|진짜|아주)?\s*(좋은|훌륭한|멋진|탁월한|현명한|날카로운|센스\s*있는)\s*(질문|생각|선택|아이디어|판단|지적|안목)"
                      r"(이에요|이네요|입니다|이세요|예요|네요)?[!.~]*\s*")
WORLD = re.compile(r"((오늘|지금|요즘|밖에|바깥)?\s*(날씨|하늘|기온|미세\s*먼지|햇살|바람이?|예보)[^.!?]{0,14}(좋|맑|흐리|덥|춥|따뜻|쌀쌀|나쁘|선선|화창|괜찮|비가|눈이)"
                   r"[^.!?]{0,10}(네요|아요|어요|습니다|죠|더라고요|군요|보여요|보이네요|같아요|입니다))|(기상청|일기\s*예보|뉴스|주가|환율)\S*\s*(에\s*따르면|를\s*보면|을\s*보면|상으로)")
_EX_LINES = {re.sub(r"\W", "", x) for line in EXAMPLES.splitlines() if line.startswith("이브:")
             for x in re.split(r"(?<=[.!?])\s+", line[3:].strip()) if len(re.sub(r"\W", "", x)) >= 8}


def drop_world_claims(text: str, q: str = "") -> str:
    """이브가 알 수 없는 바깥 상황(날씨 등)을 단정하는 문장 제거 — 사용자가 먼저 말했거나 기체 바람 데이터면 둠 (v0.12 실측: "오늘 날씨가 괜찮네요")"""
    if not WORLD.search(text) or re.search(r"(날씨|하늘|기온|미세|햇살|비|눈)", q or ""):
        return text
    keep = [x for x in re.split(r"(?<=[.!?])\s+", text.strip()) if not (WORLD.search(x) and not re.search(r"(풍속|m/s|기체|센서)", x))]
    return " ".join(keep).strip() or text


_FEEL_STEM = re.compile(r"(지치|지쳐|지친|힘들|피곤|우울|속상|짜증|불안|외로|서운|답답|졸리|졸려)")


def drop_feeling_denial(text: str, q: str) -> str:
    """사용자가 말한 감정·상태를 이브가 부정하는 문장 제거 (v0.13 실측: "요즘 지친다" → "요즘 지친 건 아니에요")"""
    stems = {m.group(1)[:2] for m in _FEEL_STEM.finditer(q or "")}
    if not stems:
        return text
    keep = [x for x in re.split(r"(?<=[.!?])\s+", (text or "").strip())
            if not (any(st in x for st in stems) and re.search(r"(아니에요|아니죠|아닌\s*것|않아요|않은\s*것|없어요)", x)
                    and not re.search(r"(무리하지|참지|혼자|않아도|안\s*해도|괜찮지\s*않)", x))]
    return " ".join(keep).strip()


def drop_flattery(text: str) -> str:
    """답 첫머리의 빈 칭찬('좋은 질문이에요', '훌륭한 생각이에요') 제거 — 뒤에 할 말이 있을 때만"""
    m = FLATTERY.match(text or "")
    if m and len(text) - m.end() > 8:
        return text[m.end():].lstrip(" ,.!")
    return text


MEMO_META = re.compile(r"(비꼼|도발|말의\s*결|지시\s*아님|능청스럽게|재치\s*있게\s*받아|받아칠\s*것|한\s*줄\s*이유|이브다운|"
                       r"수고나\s*결과에|방어하지\s*말|상황\s*메모|참고\s*—|편하고\s*(자연스럽게|짧게)\s*말|짧게\s*말해\s*줄게|일상에서\s*편하)")


def drop_memo_echo(text: str, memo: str) -> str:
    """v0.14 이브만 보는 메모(답 방식 안내)를 답에 옮겨 적은 문장 제거 — 예: '비꼼에 빠진다. 하지만 재치 있게 받아쳐요.'"""
    if not text:
        return text
    guide = [ln for ln in (memo or "").split("\n") if re.match(r"\s*(\[이번 말의 결|말의 결|\[이번 답 방식|방식:|\[이브 상태)", ln)]
    lines = [x for g in guide for x in re.split(r"[.]", g) if len(x.strip()) >= 8]   # 사실(기억·데이터) 줄은 비교하지 않음
    parts = re.split(r"(?<=[.!?])\s+", text.strip())
    keep = [x for x in parts if not MEMO_META.search(x) and not any(similarity(x, ln) >= 0.45 for ln in lines)]
    return " ".join(keep).strip() if keep else ""


def drop_parroted(text: str) -> str:
    """말투 예시 문장을 그대로 옮긴 문장 제거 (작은 모델이 예시 농담을 그대로 말함 — v0.12 실측)"""
    parts = re.split(r"(?<=[.!?])\s+", (text or "").strip())
    keep = [x for x in parts if re.sub(r"\W", "", x) not in _EX_LINES]
    return " ".join(keep).strip()


def claim_check(text: str, corpus: str, q: str = "") -> tuple[str, list[str]]:
    """v0.12 숫자 말고도 확인: ① 기록(문서·기억·데이터)과 반대되는 '없었다/한 번도' 주장 제거
    ② 근거 없는 단정 부사(확실히·틀림없이…) 제거 ③ 원인을 묻는데 '원인은 X입니다'로 확정하면 '원인 후보'로 낮춤"""
    notes, out = [], []
    for sent in re.split(r"(?<=[.!?])\s+", text):
        if re.search(r"(한\s*번도|전혀|하나도|없었|없어요|없습니다|없었어요|안\s*(끊|났))", sent):
            hit = next((k for k in _NEG_KEYS if k in sent or k[:2] in sent), None)
            if hit and re.search(re.escape(hit[:2]) + r"\S*\s*\D{0,6}([1-9]\d*)\s*(회|번|건)", corpus):
                notes.append(f"기록과 반대되는 주장 제거: {sent[:30]}")
                continue
        if CERTAIN.search(sent):
            sent = CERTAIN.sub("", sent)
            notes.append("단정 표현 완화")
        if re.search(r"(왜|원인|이유)", q) and re.search(r"원인은\s*[^.]{2,40}(입니다|이에요|예요|때문이에요|때문입니다)", sent) \
                and not re.search(r"(후보|가능성|수\s*있|같아요|보여요)", sent):
            sent = re.sub(r"원인은", "원인 후보는", sent, count=1)
            notes.append("원인 확정 → 후보")
        out.append(sent)
    return " ".join(out).strip(), notes


def fact_guard(text: str, corpus: str) -> tuple[str, list[str]]:
    """v0.11 'AI 는 말하고 이브는 검증한다' — 답 속 숫자가 근거(데이터·문서·기억·사용자 말·계산 결과)에 없으면
    그 문장을 뺌. → (정리된 답, 근거 없는 숫자 목록). 문장 머리 목록 번호(1. 2.)와 1~3 같은 작은 서수는 허용"""
    have = set(_NUM.findall(corpus))
    # v0.15 날짜는 '12/17' ↔ '17일'·'12월 17일'처럼 다르게 적어도 같은 근거로 (최종 CI: 계획 후속 질문의 날짜가 근거 없는 숫자로 빠짐)
    for m_, d_ in re.findall(r"(\d{1,2})/(\d{1,2})", corpus):
        have |= {m_, d_, str(int(m_)), str(int(d_))}
    have |= {str(int(float(x))) for x in have if "." in x}
    bad, keep = [], []
    for sent in re.split(r"(?<=[.!?])\s+", text):
        body = re.sub(r"^\s*\d+[.)]\s*", "", sent)
        nums = [n for n in _NUM.findall(body) if n not in have and not re.fullmatch(r"[1-3]", n)]
        if nums:
            bad += nums
        else:
            keep.append(sent)
    return " ".join(keep).strip(), bad


def _ss_past(m: re.Match) -> str:
    ch = m.group(1)
    code = ord(ch) - 0xAC00
    return ch + "어요." if 0 <= code < 11172 and code % 28 == 20 else m.group(0)    # 종성 ㅆ (졌다·났다·됐다·봤다)


# v0.17 한국어 답에 섞인 영어 낱말(작은 모델 실측: "gonna", "else") — 약어·제품명·단위는 둠
_EN_KEEP = {"lipo", "lihv", "gps", "rtk", "esc", "px4", "ardupilot", "qgc", "qgroundcontrol", "rtl", "hdop", "rssi", "fpv", "mavlink",
            "winter", "eve", "gcs", "cpu", "gpu", "ram", "vram", "usb", "wifi", "gemma", "qwen", "llama", "cuda", "vulkan", "rvc",
            "pdf", "excel", "word", "hwp", "ok", "km", "kg", "mah", "wh", "ms", "hz", "khz", "db", "ekf", "imu", "pwm", "ai"}
_EN_MAP = {"battery": "배터리", "drone": "드론", "okay": "알겠어요", "sorry": "죄송해요", "yes": "네", "thanks": "고마워요"}


_GENERIC_CMD = {"알림", "알람", "맞춰", "맞춰줘", "줘", "기억", "기억해", "기억해줘", "저장", "저장해", "추가", "추가해", "적어", "적어줘",
                "알려", "알려줘", "메모", "메모해", "해줘", "해", "주세요", "그거", "이거", "그것", "이것", "그걸", "이걸", "꼭", "좀", "둬", "놔"}


def _has_object(cmd: str) -> bool:
    """v0.17 지시 부분에 대상이 있는지 — '내일 회의는 10시야. 알림 맞춰 줘'의 '알림 맞춰 줘'는 대상이 앞 문장에 있음(실측: 알림이 안 만들어짐)"""
    words = [w for w in re.findall(r"[가-힣A-Za-z0-9]+", cmd or "") if w not in _GENERIC_CMD and not re.fullmatch(r"(줘|줄래|주세요|해|해줘|둬|놔)\S*", w)]
    return bool(words)


def _attr_value(text: str) -> str:
    """'정기 점검은 매주 수요일 오전' → '매주 수요일 오전' (다른 경로로 합쳐진 '…이다.' 끝맺음은 뗌)"""
    from ..cog.attrs import clean_value
    m = re.match(r"^.+?[은는]\s+(.+)$", text or "")
    return clean_value(m.group(1)) if m else ""


def _content_toks(text: str) -> set:
    from ..cog.consolidate import _toks
    return {w for w in _toks(re.sub(r"^\[[^\]]*\]\s*", "", text or "")) if not re.fullmatch(r"\d+/\d+", w)}


def drop_stray_english(ans: str) -> str:
    if not re.search(r"[가-힣]", ans or ""):
        return ans
    def fix(m):
        w = m.group(0)
        lw = w.lower()
        if lw in _EN_KEEP or not w.islower() or re.search(r"\d", w):
            return w
        return _EN_MAP.get(lw, "")
    # v0.17 문장 대부분이 영어인 조각("It's hand. Let's supportive." — C30 1.7B 실측)은 문장째 뺌
    sents = re.split(r"(?<=[.!?])\s+", ans.strip())
    def _mostly_en(x):
        en = len(re.findall(r"[A-Za-z]", x)); ko = len(re.findall(r"[가-힣]", x))
        return en >= 4 and en > 2 * ko and not any(k in x.lower() for k in ("gps", "hdop", "lipo", "esc", "rtl", "gcs"))
    kept = [x for x in sents if not _mostly_en(x)]
    ans = " ".join(kept) if kept else ans
    # 마침표 바로 앞 낱말도 대상('… 배터리 once.') — 파일 이름·약어(a.txt, v0.17)는 마침표 뒤에 글자가 붙으므로 제외됨
    out = re.sub(r"(?<![A-Za-z0-9./_'-])[A-Za-z]{2,}(?![A-Za-z0-9/_'-]|\.[A-Za-z0-9])", fix, ans)
    out = re.sub(r"\s+([,.!?])", r"\1", out)
    out = re.sub(r"(^|\s)[.,!?](?=\s|$)", r"\1", out)
    return re.sub(r"\s{2,}", " ", out).strip()


def _drop_unasked_control(text: str) -> str:
    """묻지 않았는데 '기체 제어 권한이 없다'를 끼워 넣는 문장 제거 (작은 모델의 지시문 따라 하기, v0.12 실측)"""
    parts = re.split(r"(?<=[.!?])\s+", text.strip())
    keep = [p for p in parts if not re.search(r"(제어\s*권한|GCS\s*에서\s*직접|움직여\s*달라)", p)
            and not re.search(r"(\d번|기체|드론)\S*\s*(을|를|부터)?\s*(먼저\s*)?(시작|이륙|띄우|띄워|출발|시동|비행)\S*\s*(해\s*보죠|해\s*볼게요|할게요|하겠습니다|시킬게요|시켜\s*볼게요|하죠)", p)]
    out = " ".join(keep).strip()
    out = re.sub(r"^[^.!?]{0,30}권한\s*없으니,?\s*", "", out)
    return out or text


FEELING_CLAIM = re.compile(r"((내|제)\s*마음(을|이|에)|(^|\s)(저|제가|난|나|나는|저는|저도|나도)\s*.{0,12}(서운해|서운하|섭섭해|외로워|외롭|슬퍼|행복해|기뻐요|심심해|심심하|보고\s*싶|그리워|그리웠|"
                           r"사랑해|설레|편안해요|편안하죠|짜증\s*나|화가\s*나|삐졌))|"
                           r"((네가|너가|니가|운용자님이|님이)\s*있(는\s*게|어서|으면)\s*.{0,8}(편안|행복|좋아|든든|안\s*심심))|"
                           r"(^|\s)(네|응),?\s*(서운|심심|외로)|(마음이|맘이)\s*(편하|편해|놓이|놓여|무겁|아프)|"
                           r"(^|\s|니)\s*기분\s*(이|은|도)?\s*(좋네요|좋아요|좋습니다|좋아지네요|나쁘네요|상하네요)")


def drop_feeling_claims(text: str) -> str:
    """v0.14 감정·의식을 가진 것처럼 말하는 문장 제거 — 실측(1.7B): '네, 난 너한테 서운해요', '네가 있는 게 정말 편안해요'.
    판단 표현(다행이에요·아쉽네요)은 그대로 둠. 모든 문장이 걸리면 빈 답 → 다시 생성 또는 이브의 짧은 반응"""
    parts = re.split(r"(?<=[.!?])\s+", (text or "").strip())
    keep = [x for x in parts if not FEELING_CLAIM.search(x)]
    return " ".join(keep).strip()


def polite_pronouns(text: str, addr: str = "운용자님") -> str:
    """v0.14 작은 모델이 쓰는 반말 대명사를 이브의 존댓말로 ('난 너한테' → '저는 운용자님한테')"""
    t = text
    for pat, rep in ((r"(^|\s)(너는|넌)(?=\s)", r"\1" + addr + "은"), (r"(^|\s)(네가|니가|너가)(?=\s)", r"\1" + addr + "이"),
                     (r"(^|\s)(너한테|너에게)(?=\s)", r"\1" + addr + "께"), (r"(^|\s)(너랑|너와)(?=\s)", r"\1" + addr + "과"),
                     (r"(^|\s)(너를|널)(?=\s)", r"\1" + addr + "을"), (r"(^|\s)(나는|난)(?=\s)", r"\1저는"),
                     (r"(^|\s)내가(?=\s)", r"\1제가"), (r"(^|\s)나한테(?=\s)", r"\1저한테"), (r"(^|\s)나도(?=\s)", r"\1저도")):
        t = re.sub(pat, rep, t)
    return t


def to_haeyo(text: str) -> str:
    """작은 모델이 지시문 말투(해라체 '~다.')를 따라 할 때 이브의 해요체로 (자주 나오는 끝맺음만, 과하게 바꾸지 않음)"""
    text = text.replace("되요", "돼요")
    for pat, rep in _HAEYO:
        text = re.sub(pat + r"(?=\s|$)", rep, text)
    text = re.sub(r"([가-힣])다\.(?=\s|$)", _ss_past, text)
    return text


_FORMAL = [   # v0.18 '보입니다' → '보여요'(v0.17 은 '보예요' — H5 실측)
    (r"보입니다", "보여요"), (r"보이네요", "보이네요"),
    # v0.17 '~습니다' → 해요체 (E4B 가 해요체·합쇼체를 섞음 — 30분 대화 실측). 인격 카드의 말투는 해요체
    (r"하겠습니다", "할게요"), (r"두겠습니다", "둘게요"), (r"드리겠습니다", "드릴게요"), (r"보겠습니다", "볼게요"),
    (r"부르겠습니다", "부를게요"), (r"([가-힣])겠습니다", r"\1겠어요"),
    (r"([았었였했됐갔왔봤줬켰졌])습니다", r"\1어요"), (r"합니다", "해요"), (r"됩니다", "돼요"), (r"드립니다", "드려요"),
    (r"있습니다", "있어요"), (r"없습니다", "없어요"), (r"같습니다", "같아요"), (r"좋습니다", "좋아요"), (r"맞습니다", "맞아요"),
    (r"않습니다", "않아요"), (r"아닙니다", "아니에요"), (r"줍니다", "줘요"), (r"봅니다", "봐요"), (r"납니다", "나요"),
]


def formal_to_haeyo(text: str) -> str:
    for pat, rep in _FORMAL:
        text = re.sub(pat + r"(?=[.!?,\s]|$)", rep, text)
    def ipnida(m):
        w = m.group(1)
        c = w[-1]
        bat = "가" <= c <= "힣" and (ord(c) - 0xAC00) % 28 != 0
        return w + ("이에요" if bat else "예요")
    text = re.sub(r"([가-힣A-Za-z0-9%]+)입니다(?=[.!?,\s]|$)", ipnida, text)
    return text


def _dedupe_sentences(text: str) -> str:
    """같은 답 안에서 똑같은 문장이 반복되면 한 번만 남김 (작은 모델에서 자주 생김). 줄바꿈은 유지"""
    seen, lines = set(), []
    for line in text.split("\n"):
        keep = []
        for part in re.split(r"(?<=[.!?])\s+", line):
            k = re.sub(r"\W", "", part)
            if k and k in seen:
                continue
            if k:
                seen.add(k)
            keep.append(part)
        joined = " ".join(keep).strip()
        if re.fullmatch(r"(\d{1,2}[.)]|[-•*])", joined):
            continue                      # 내용이 빠진 목록 번호만 남으면 줄째 생략
        if joined or not line.strip():
            lines.append(joined)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def _rnd(k, v):
    """프롬프트 길이 절약: 좌표는 소수 5자리, 나머지 실수는 1자리"""
    if isinstance(v, float):
        return round(v, 5 if k in ("lat", "lon") else 1)
    return v


def _f(x, spec):
    if x is None:
        return "-"
    try:
        return format(x, spec)
    except (ValueError, TypeError):
        return str(x)
