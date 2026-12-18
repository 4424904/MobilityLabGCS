"""AI 모드 라우터 — LOCAL / CLOUD / HYBRID / AUTO 와 외부 전송(개인정보) 관리.

원칙
 - 기본값은 LOCAL: 모든 대화·기억·기체 데이터가 이 PC 안에서만 처리됩니다.
 - 외부 AI(Claude·ChatGPT·원격 Ollama)로 보내려면 '외부 전송 동의'가 켜져 있어야 하고,
   보낼 수 있는 범위(대화 내용·기체 데이터·기억·사용자 정보·상황 분석)를 항목별로 고릅니다.
 - 외부로 보낼 때마다 감사 기록(audit.jsonl)에 'cloud.send' 로 공급자·항목·글자 수를 남깁니다.
 - 외부 전송 시 이메일·전화번호·좌표는 기본적으로 가려서 보냅니다.

모드
 LOCAL  : 내장 AI 만 사용 (없으면 내장 규칙 대화)
 CLOUD  : 외부 AI 우선 — 동의가 없거나 실패하면 내장 AI → 규칙 대화
 HYBRID : 짧은 대화·관제 질의는 내장 AI, 긴 분석·작성 요청만 외부 AI (동의 필요)
 AUTO   : 내장 AI 가 준비되면 내장 AI, 준비 안 됐거나 실패하면 (동의 시) 외부 AI
"""
from __future__ import annotations

import re

from ..llm.providers import LLMProvider, LocalProvider, NoneProvider, make_provider

MODES = {"local": "LOCAL — 내장 AI 만", "cloud": "CLOUD — 외부 AI 우선", "hybrid": "HYBRID — 복잡한 요청만 외부",
         "auto": "AUTO — 상황에 따라 자동"}
SCOPES = {"telemetry": "기체·텔레메트리 데이터", "memory": "EVE 의 장기 기억", "profile": "사용자 이름·호칭·프로필",
          "situation": "상황 분석·경고 요약", "history": "최근 대화 맥락(이전 질문·답)",
          "documents": "업무 문서 내용 (요약·초안 작성 시, 매번 승인)"}
COMPLEX = re.compile(r"(분석|요약|정리해|작성|써\s*줘|만들어\s*줘|계획|비교해|설명해\s*줘|자세히|보고서|번역|코드|왜\s|이유|"
                     r"검토|추천|원인|판단해|설계|어느\s*(게|쪽)|뭐가\s*(나아|좋아|낫))")


def task_kind(q: str, hint: str = "") -> str:
    """작업 난이도 분류 (v0.9): quick(짧은 대화) · chat(일반) · review(기술 검토·의견·비교·원인 분석)"""
    if hint in ("review", "quick"):
        return hint
    if len(q) >= 60 or COMPLEX.search(q):
        return "review"
    return "quick" if len(q) <= 10 else "chat"

EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
PHONE = re.compile(r"\b0\d{1,2}[- ]?\d{3,4}[- ]?\d{4}\b")
COORD = re.compile(r"\b\d{2,3}\.\d{4,}\b")


def redact(text: str) -> str:
    text = EMAIL.sub("[이메일]", text)
    text = PHONE.sub("[전화번호]", text)
    return COORD.sub("[좌표]", text)


class Route:
    def __init__(self, provider: LLMProvider, where: str, reason: str, scopes: dict, redact_on: bool):
        self.provider, self.where, self.reason, self.scopes, self.redact = provider, where, reason, scopes, redact_on

    @property
    def external(self) -> bool:
        return self.where == "cloud"


# v0.15 질문 난이도: fast(인사·짧은 확인) · normal(일반 대화·간단한 질문) · deep(기술 판단·분석·유머·긴 기억)
DEEP_KINDS = {"tease", "joke", "nonsense", "irony", "challenge", "boast", "about_us", "feedback_eve", "banter_reply",
              "exaggeration", "experience", "emotional"}
TECH = re.compile(r"(배터리|모터|프로펠러|GPS|RTK|PX4|ArduPilot|ACACT|통신|링크|풍속|기상|고도|임무|경로|센서|열화상|진동|"
                  r"로그|파라미터|튜닝|PID|회피|편대|추력|탑재|중량|안전|위험|점검|정비|원인|분석|설계|계획|일정|보고서)", re.I)


FAST_KINDS = {"small_talk", "greeting", "farewell", "thanks"}


def difficulty(q: str, reg_kind: str = "", hint: str = "") -> str:
    """v0.15 라우팅용 난이도.
    deep  — 유머·장난·관계·감정(작은 모델은 이 결을 흐리게 받음, v0.14 실측), 기술 판단·분석
    fast  — 인사·가벼운 잡담처럼 사실·판단이 없는 짧은 말 (빠른 보조 모델이 맡아도 품질 차이가 작은 것)
    normal— 나머지(질문·진술·생략된 말). v0.15 1차 CI 실측: 1.7B 보조 모델이 진술·일정 질문을 맡으면
            '이미 반납되었어요'처럼 없는 사실을 만들어, 사실이 걸린 말은 큰 모델로"""
    if hint == "review" or task_kind(q, hint) == "review" or reg_kind in DEEP_KINDS:
        return "deep"
    if TECH.search(q) and len(q) > 14:
        return "deep"
    if len(q) <= 14 and re.match(r"^\s*(굿모닝|굿\s*모닝|좋은\s*(아침|오후|저녁)|안녕|하이|헬로|반가워|출근|이브\s*(나\s*)?(왔|출근))", q):
        return "fast"          # 인사 (말의 결이 '진술'로 읽혀도) — 2차 CI: 12B 재시작 직후 '굿모닝'에 3분 대기
    if reg_kind in FAST_KINDS and len(q) <= 24 and not TECH.search(q):
        return "fast"
    if reg_kind == "question" and len(q) <= 10 and not TECH.search(q) and not re.search(r"(언제|날짜|몇|어디|누구|얼마)", q):
        return "fast"
    return "normal"


def expected_first_ms(engine) -> float | None:
    """이 PC 에서 이 모델의 첫 마디까지 예상 시간(ms) — 실측 평균이 있으면 그것, 없으면 크기·장치로 추정"""
    if engine is None:
        return None
    st = engine.stats or {}
    if (st.get("n") or 0) >= 2 and st.get("avg_first_ms"):
        return float(st["avg_first_ms"])
    from .tiers import params_of
    p = params_of((engine.status().get("model_name") or "")) or 4.0
    cpu = (getattr(engine, "backend", "") or "cpu") == "cpu"
    return (p * 2500 if cpu else p * 300) + 1500


class AIRouter:
    def __init__(self, eve, engine, fast_engine=None):
        self.task_hint = ""          # v0.9: 인지 계층이 정한 이번 턴의 작업 성격 (review | quick | "")
        self.eve = eve
        self.engine = engine
        self.local = LocalProvider(engine, timeout=float((eve.settings.get("ai") or {}).get("timeout_s", 60)))
        self.fast_engine = fast_engine
        self.fast = LocalProvider(fast_engine, timeout=45) if fast_engine is not None else None
        self.plan_info: dict = {}
        self.cloud: LLMProvider = NoneProvider({})
        self.cloud_ok, self.cloud_status = False, ""
        self.last_route = {"where": "-", "reason": "", "provider": "-"}
        self.rebuild()

    # ---------------- 설정 ----------------
    @property
    def ai(self) -> dict:
        return self.eve.settings.get("ai") or {}

    @property
    def privacy(self) -> dict:
        return self.eve.settings.get("privacy") or {}

    @property
    def mode(self) -> str:
        m = self.ai.get("mode", "local")
        return m if m in MODES else "local"

    def rebuild(self):
        """외부(또는 별도 Ollama) 공급자 다시 만들기 — 기존 v0.3 'llm' 설정을 그대로 사용"""
        self.cloud = make_provider(self.eve._llm_cfg())
        self.local.timeout = float(self.ai.get("timeout_s", 60))

    async def refresh(self):
        try:
            self.cloud_ok, self.cloud_status = await self.cloud.available()
        except Exception as e:  # noqa: BLE001
            self.cloud_ok, self.cloud_status = False, str(e)
        return self.cloud_ok, self.cloud_status

    def consent(self) -> bool:
        return bool(self.privacy.get("cloud_consent"))

    def scopes(self, external: bool) -> dict:
        if not external:
            return {k: True for k in SCOPES}
        p = self.privacy.get("share") or {}
        return {k: bool(p.get(k, False)) for k in SCOPES}

    def external_allowed(self) -> tuple[bool, str]:
        if self.cloud.name == "none":
            return False, "외부 AI 가 설정되지 않음"
        if self.cloud.kind == "local":
            return True, ""
        cap = int(self.ai.get("cloud_daily_chars", 0) or 0)
        if cap and self.cloud_usage().get("chars", 0) >= cap:
            return False, f"오늘 외부 전송 한도({cap:,}자)에 도달함"
        if not self.consent():
            return False, "외부 전송 동의가 꺼져 있음"
        if self.eve.perms.policy("cloud.send") == "deny":
            return False, "권한 설정에서 외부 전송이 '거부'로 되어 있음"
        return True, ""

    # ---------------- 경로 결정 ----------------
    def any_ready(self) -> bool:
        return self.engine.ready() or (self.cloud_ok and self.external_allowed()[0])

    def _cloud_route(self, reason: str) -> Route:
        where = "cloud" if self.cloud.kind == "cloud" else "local"
        return Route(self.cloud, where, reason, self.scopes(where == "cloud"),
                     where == "cloud" and self.privacy.get("redact", True))

    def _local_route(self, reason: str) -> Route:
        return Route(self.local, "local", reason, self.scopes(False), False)

    def _fast_route(self, reason: str) -> Route:
        return Route(self.fast, "local", reason, self.scopes(False), False)

    def fast_ready(self) -> bool:
        return self.fast is not None and self.fast_engine.ready()

    def plan(self, q: str, reg_kind: str = "", purpose: str = "chat") -> dict:
        """v0.15 이번 턴에 어느 엔진을 먼저 쓸지 — 난이도 × 예상 대기 시간 × 준비 상태 × 사용자가 고정한 엔진.
        결과는 routes() 가 순서에 반영하고, 화면(AI 상태)과 대화 시험 기록에 그대로 남음."""
        pin = self.ai.get("pin", "auto")
        d = difficulty(q, reg_kind, self.task_hint)
        main_ms = expected_first_ms(self.engine) if self.engine.ready() else None
        fast_ms = expected_first_ms(self.fast_engine) if self.fast_ready() else None
        pr = getattr(self.local, "_priming", None)
        priming = pr is not None and not pr.done()
        main_busy = bool(getattr(self.engine, "busy", 0)) or priming
        pick, why = "main", ""
        if pin in ("main", "fast", "cloud"):
            pick, why = pin, "사용자가 엔진을 고정함"
        elif purpose != "chat":
            pick, why = "main", "배경·문서 작업"
        elif fast_ms is not None and main_ms is None:
            pick, why = "fast", "큰 모델 준비 안 됨"
        elif fast_ms is not None and main_busy and d == "fast":
            pick, why = "fast", "큰 모델이 " + ("문맥을 미리 읽는 중" if priming else "다른 일을 처리 중")
        elif fast_ms is not None and d == "fast" and (main_ms or 0) > 3500:
            pick, why = "fast", f"짧은 말 — 큰 모델 예상 {(main_ms or 0) / 1000:.0f}초, 빠른 모델 {fast_ms / 1000:.0f}초"
        elif fast_ms is not None and d == "normal" and (main_ms or 0) > 45000:
            # 큰 모델이 이 PC 에서 매우 느림(예: 12B CPU 첫 글자 1~2분, 2차 CI 실측) — 판단·유머가 아닌 일반 질문만 빠른 모델로
            pick, why = "fast", f"일반 질문 — 큰 모델 예상 {(main_ms or 0) / 1000:.0f}초로 매우 느림"
        else:
            pick, why = "main", {"deep": "판단·분석·유머·관계 — 성능 우선", "normal": "사실·일정이 걸린 말 — 큰 모델",
                                 "fast": "짧은 말"}[d]
        self.plan_info = {"difficulty": d, "pick": pick, "why": why, "pin": pin,
                          "main_ms": round(main_ms) if main_ms else None, "fast_ms": round(fast_ms) if fast_ms else None}
        return self.plan_info

    def _apply_plan(self, out: list[Route]) -> list[Route]:
        """plan 결과를 경로 순서에 반영: fast 면 빠른 모델을 맨 앞에, 큰 모델은 대비로 뒤에. 실패하면 다음 경로"""
        pick = self.plan_info.get("pick")
        if pick == "fast" and self.fast_ready():
            return [self._fast_route("빠른 모델 · " + self.plan_info.get("why", ""))] + out
        if pick == "cloud":
            cl = [r for r in out if r.where == "cloud"]
            return cl + [r for r in out if r.where != "cloud"]
        if self.fast_ready() and not any(r.provider is self.fast for r in out):
            out = out + [self._fast_route("큰 모델 실패·시간 초과 대비 → 빠른 모델")]
        return out

    def routes(self, q: str, purpose: str = "chat") -> list[Route]:
        """시도할 경로를 순서대로. 빈 목록이면 규칙 대화. (v0.15: chat 은 plan() 결과로 빠른 모델·고정 엔진 반영)"""
        out = self._routes(q, purpose)
        if purpose == "chat":
            out = self._apply_plan(out)
            if not out and self.fast_ready():
                out = [self._fast_route("큰 모델·외부 AI 없음 → 빠른 모델")]
        if purpose == "background" and not out and self.fast_ready():
            out = [self._fast_route("배경 작업 · 빠른 모델")]
        return out

    def _routes(self, q: str, purpose: str = "chat") -> list[Route]:
        local_ok = self.engine.ready()
        ext_ok, why = self.external_allowed()
        ext_ok = ext_ok and self.cloud_ok
        mode = self.mode
        out: list[Route] = []
        if purpose == "doc":                  # v0.8 문서 요약·초안: 외부 AI 는 '문서 내용' 공유가 켜져 있을 때만
            doc_ok = ext_ok and bool((self.privacy.get("share") or {}).get("documents")) and \
                self.eve.perms.policy("cloud.documents") != "deny"
            ext_first = doc_ok and self.cloud.kind == "cloud" and mode in ("cloud", "hybrid")
            if ext_first:
                out.append(self._cloud_route("문서 작업 → 외부 AI (문서 공유 허용)"))
            if local_ok:
                out.append(self._local_route("문서 작업 → 내장 AI"))
            if self.cloud.kind == "local" and self.cloud_ok:
                out.append(self._cloud_route("문서 작업 → 같은 PC Ollama"))
            elif doc_ok and not ext_first and mode != "local":
                out.append(self._cloud_route("내장 AI 실패 → 외부 AI (문서 공유 허용)"))
            return out
        if purpose == "background":           # 기억 추출·요약: 외부로 보내지 않음 (내장·같은 PC Ollama 만)
            if local_ok:
                out.append(self._local_route("배경 작업"))
            elif self.cloud.kind == "local" and self.cloud_ok:
                out.append(self._cloud_route("배경 작업"))
            return out
        if mode == "local":
            if local_ok:
                out.append(self._local_route("LOCAL 모드"))
            if self.cloud.kind == "local" and self.cloud_ok:       # 같은 PC 의 Ollama 는 LOCAL 로 허용
                out.append(self._cloud_route("LOCAL 모드 · 같은 PC Ollama"))
        elif mode == "cloud":
            if ext_ok:
                out.append(self._cloud_route("CLOUD 모드"))
            if local_ok:
                out.append(self._local_route("CLOUD 사용 불가 → 내장 AI" if not ext_ok else "외부 AI 실패 시 대비"))
        elif mode == "hybrid":
            complex_q = task_kind(q, self.task_hint) == "review"
            if complex_q and ext_ok:
                out.append(self._cloud_route("복잡한 요청 → 외부 AI"))
            if local_ok:
                out.append(self._local_route("짧은 대화 → 내장 AI" if not complex_q else "외부 AI 사용 불가 → 내장 AI"))
            if not complex_q and ext_ok:
                out.append(self._cloud_route("내장 AI 실패 → 외부 AI"))
        else:  # auto
            # 하드웨어·모델 크기 고려: 작은 내장 모델(2B 이하)이거나 PC 메모리가 빠듯하면, 기술 검토는 허용된 외부 AI 를 먼저
            small = bool(re.search(r"(0\.[5-9]|1\.[0-9]|2)\s*b", (self.engine.status().get("model_name") or "").lower()))
            if ext_ok and local_ok and task_kind(q, self.task_hint) == "review" and (small or self.low_memory()):
                out.append(self._cloud_route("AUTO · 기술 검토 → 외부 AI (내장 모델이 작거나 메모리 부족)"))
            if local_ok:
                out.append(self._local_route("AUTO · 내장 AI 준비됨"))
            if ext_ok and not any(r.where == "cloud" for r in out):
                out.append(self._cloud_route("AUTO · 내장 AI 준비 안 됨" if not local_ok else "AUTO · 내장 AI 실패 대비"))
        return out

    def low_memory(self) -> bool:
        try:
            import psutil
            return psutil.virtual_memory().available < 1.5 * 2**30
        except Exception:  # noqa: BLE001
            return False

    def why_no_ai(self) -> str:
        """AI 경로가 하나도 없을 때의 정확한 사유"""
        e = self.engine
        why = []
        if self.mode in ("local", "auto", "hybrid", "cloud"):
            if not (self.ai.get("local_enabled", True)):
                why.append("내장 AI 꺼짐")
            elif not e.ready():
                why.append(f"내장 AI 준비 안 됨 ({e.detail or e.state})")
        if self.cloud.name != "none":
            ok, w = self.external_allowed()
            if self.mode == "local" and self.cloud.kind == "cloud":
                why.append(f"{self.cloud.label} 는 LOCAL 모드라 사용 안 함 (모드를 CLOUD/AUTO/HYBRID 로 바꾸면 사용)")
            elif not ok:
                why.append(f"{self.cloud.label} 사용 불가: {w}")
            elif not self.cloud_ok:
                why.append(f"{self.cloud.label} 연결 안 됨: {self.cloud_status}")
        elif not e.ready():
            why.append("외부 AI 도 설정되지 않음")
        return "; ".join(why) or "사용 가능한 AI 없음"

    def audit_send(self, route: Route, chars: int):
        if route.external:
            self.eve.perms.log("send", "cloud.send", {"provider": route.provider.name, "chars": chars,
                                                      "scopes": [k for k, v in route.scopes.items() if v]}, "sent",
                               actor="eve")

    def status(self) -> dict:
        ext_ok, why = self.external_allowed()
        return {"mode": self.mode, "modes": MODES, "scopes": SCOPES, "consent": self.consent(),
                "share": self.scopes(True), "redact": self.privacy.get("redact", True),
                "cloud": {"provider": self.cloud.name, "label": self.cloud.label, "kind": self.cloud.kind,
                          "model": getattr(self.cloud, "model", ""), "ok": self.cloud_ok, "detail": self.cloud_status,
                          "allowed": ext_ok, "why": why, "last_error": getattr(self.cloud, "last_error", None),
                          "key_source": self.cloud.key_source() if hasattr(self.cloud, "key_source") else ""},
                "timeout_s": float((self.eve.settings.get("llm") or {}).get("timeout_s", 45)),
                "no_ai_reason": "" if self.any_ready() else self.why_no_ai(),
                "last_route": self.last_route, "plan": self.plan_info, "pin": self.ai.get("pin", "auto"),
                "fast": ({"model": (self.fast_engine.status().get("model_name") or ""), "state": self.fast_engine.state,
                          "detail": self.fast_engine.detail, "off_reason": getattr(self.fast_engine, "off_reason", ""),
                          "stats": self.fast_engine.stats} if self.fast_engine else None),
                "cloud_usage": self.cloud_usage()}

    # ---------------- v0.15 외부 AI 사용량·비용 ----------------
    def cloud_usage(self) -> dict:
        """오늘 외부로 보낸 글자 수·추정 토큰·추정 비용(사용자가 설정한 단가 기준) — 감사 기록에서 집계"""
        import json
        import time as _t
        lt = _t.localtime()
        start = _t.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, 0, 0, 0, 0, 0, -1))
        day = _t.strftime("%Y-%m-%d")
        chars = n = 0
        try:
            f = self.eve.perms.audit_path
            if f.exists():
                with open(f, encoding="utf-8") as fh:
                    for line in fh.readlines()[-5000:]:
                        if '"cloud.send"' not in line:
                            continue
                        try:
                            o = json.loads(line)
                        except ValueError:
                            continue
                        if (o.get("t") or 0) < start or o.get("result") != "sent":
                            continue
                        chars += int((o.get("params") or {}).get("chars") or 0)
                        n += 1
        except (OSError, AttributeError):
            pass
        tok = round(chars / 2.2)          # 한국어는 대략 2.2자 ≈ 1토큰 (추정)
        price = float(self.ai.get("cloud_price_per_mtok", 0) or 0)
        cap = int(self.ai.get("cloud_daily_chars", 0) or 0)
        return {"day": day, "sends": n, "chars": chars, "tokens_est": tok,
                "cost_est": round(tok / 1e6 * price, 4) if price else None, "daily_cap_chars": cap,
                "over_cap": bool(cap and chars >= cap)}
