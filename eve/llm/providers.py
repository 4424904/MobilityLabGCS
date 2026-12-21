"""LLM 공급자 모듈 (교체 가능).

공통 인터페이스: `await provider.chat(system, messages) -> str`
            스트리밍: `async for piece in provider.stream(system, messages, stats)`
  - LocalProvider     : EVE 내장 AI 엔진 (llama.cpp, v0.4) — 기본값, 완전 오프라인
  - NoneProvider      : LLM 미사용 (내장 규칙 기반 대화만)
  - OllamaProvider    : 로컬 LLM (오프라인 가능)
  - OpenAICompatible  : OpenAI 및 호환 서버 (vLLM, llama.cpp server, LM Studio 등)
  - AnthropicProvider : Anthropic Claude API
새 공급자는 LLMProvider 를 상속하고 PROVIDERS 에 등록하면 됩니다.
"""
from __future__ import annotations
import asyncio
import logging

import json
import os
import re
import time

import httpx

THINK = re.compile(r"<think>.*?</think>", re.S)


log = logging.getLogger("eve.llm")

class LLMError(RuntimeError):
    """code: auth | permission | billing | model | rate_limit | overloaded | timeout | network | bad_request |
             server | empty | not_ready | unknown"""

    def __init__(self, msg: str, code: str = "unknown", hint: str = "", status: int | None = None):
        from ..keystore import redact_secrets
        super().__init__(redact_secrets(msg))
        self.code, self.hint, self.status = code, redact_secrets(hint), status

    def to_dict(self):
        return {"code": self.code, "message": str(self), "hint": self.hint, "status": self.status}


REASON = {"auth": "인증 실패", "permission": "권한 없음", "billing": "결제·크레딧 문제", "model": "모델 오류",
          "rate_limit": "요청 한도 초과", "overloaded": "서버 과부하", "timeout": "응답 시간 초과",
          "network": "네트워크 연결 실패", "bad_request": "요청 형식 오류", "server": "서버 오류", "empty": "빈 응답",
          "not_ready": "준비 안 됨", "unknown": "알 수 없는 오류"}


def classify(vendor: str, status: int | None, body: str = "", exc: Exception | None = None) -> LLMError:
    """HTTP 상태·응답 본문·예외 → 원인별 오류 (사람이 읽을 수 있는 한국어 + 조치 방법)"""
    b = (body or "").lower()
    v = "Claude API" if vendor == "anthropic" else "OpenAI API" if vendor == "openai" else vendor
    if exc is not None:
        if isinstance(exc, httpx.TimeoutException):
            kind = "연결" if isinstance(exc, httpx.ConnectTimeout) else "응답"
            return LLMError(f"{v} {kind} 시간 초과", "timeout",
                            "설정 > AI 엔진에서 응답 제한 시간을 늘리거나, 더 빠른 모델을 선택하세요.")
        if isinstance(exc, (httpx.ConnectError, httpx.ProxyError, httpx.NetworkError)):
            return LLMError(f"{v} 서버에 연결할 수 없음 ({type(exc).__name__})", "network",
                            "인터넷·회사 방화벽·프록시 설정을 확인하세요.")
        return LLMError(f"{v} 요청 실패 ({type(exc).__name__}: {exc})", "unknown")
    msg = ""
    try:
        j = json.loads(body)
        e = j.get("error") if isinstance(j, dict) else None
        msg = (e.get("message") if isinstance(e, dict) else str(e or "")) or ""
    except ValueError:
        msg = body[:200]
    detail = f" — {msg[:180]}" if msg else ""
    if status == 401 or "invalid x-api-key" in b or "invalid_api_key" in b or "authentication_error" in b:
        return LLMError(f"{v} 인증 실패: API 키가 올바르지 않거나 폐기됨{detail}", "auth",
                        "키를 다시 발급·저장하세요. 환경변수에 오래된 키가 있으면 그것이 먼저 쓰입니다.", status)
    if ("insufficient_quota" in b or "credit balance" in b or "billing" in b or status == 402
            or "exceeded your current quota" in b):
        return LLMError(f"{v} 결제·크레딧 문제: 잔액 부족 또는 결제 수단 미등록{detail}", "billing",
                        "API 콘솔에서 결제 수단·크레딧 잔액을 확인하세요 (구독 요금제와 API 결제는 별개입니다).", status)
    if status == 403 or "permission_error" in b:
        return LLMError(f"{v} 권한 없음: 이 키로 해당 모델·기능을 쓸 수 없음{detail}", "permission",
                        "키의 조직·프로젝트 권한 또는 모델 접근 권한을 확인하세요.", status)
    if status == 404 or "model_not_found" in b or "not_found_error" in b or ("model" in b and "does not exist" in b):
        return LLMError(f"{v} 모델 오류: 지정한 모델을 찾을 수 없음{detail}", "model",
                        "설정 > AI 엔진에서 '모델 목록 불러오기'로 사용 가능한 모델을 다시 고르세요.", status)
    if status == 429:
        return LLMError(f"{v} 요청 한도 초과 (잠시 후 다시 시도){detail}", "rate_limit",
                        "분당 요청·토큰 한도를 확인하거나 잠시 뒤 다시 시도하세요.", status)
    if status in (529, 503) or "overloaded" in b:
        return LLMError(f"{v} 서버 과부하{detail}", "overloaded", "잠시 뒤 다시 시도하세요.", status)
    if status == 400:
        code = "model" if "model" in b and ("invalid" in b or "unsupported" in b) else "bad_request"
        return LLMError(f"{v} 요청 오류{detail}", code,
                        "모델이 이 요청 형식을 지원하지 않을 수 있습니다. 다른 모델을 골라 보세요.", status)
    if status and status >= 500:
        return LLMError(f"{v} 서버 오류 (HTTP {status}){detail}", "server", "잠시 뒤 다시 시도하세요.", status)
    return LLMError(f"{v} 오류 (HTTP {status}){detail}", "unknown", "", status)


def clean_messages(messages: list[dict]) -> list[dict]:
    """빈 내용 제거, 같은 역할 연속은 합치고, 첫 메시지는 user 로 (Claude API 형식 요건)"""
    out: list[dict] = []
    for m in messages:
        c = (m.get("content") or "").strip()
        if not c or m.get("role") not in ("user", "assistant"):
            continue
        if out and out[-1]["role"] == m["role"]:
            out[-1] = {"role": m["role"], "content": out[-1]["content"] + "\n" + c}
        else:
            out.append({"role": m["role"], "content": c})
    while out and out[0]["role"] != "user":
        out.pop(0)
    return out


def _is_local(url: str) -> bool:
    return bool(re.match(r"https?://(127\.|localhost|\[::1\])", url or ""))


def _client(url: str, timeout) -> httpx.AsyncClient:
    """같은 PC 주소는 회사 프록시 설정(HTTPS_PROXY 등)을 거치지 않게"""
    return httpx.AsyncClient(timeout=timeout, trust_env=not _is_local(url))


def _timeout(t: float) -> httpx.Timeout:
    return httpx.Timeout(connect=min(10.0, t), read=t, write=15.0, pool=5.0)


class LLMProvider:
    name = "base"
    label = "-"

    def __init__(self, cfg: dict, timeout: float = 20):
        self.cfg = cfg
        self.timeout = timeout

    async def available(self) -> tuple[bool, str]:
        return False, "미구현"

    kind = "local"          # local | cloud — 외부 전송 여부 판단에 사용
    max_tokens = 500
    turn_opts: dict = {}    # v0.13 이번 턴만의 생성 설정 (대화의 결에 따라: 농담은 짧고 조금 더 자유롭게, 업무는 차분하게)

    def _mt(self) -> int:
        return int(self.turn_opts.get("max_tokens", self.max_tokens))

    def _temp(self, base: float) -> float:
        return float(self.turn_opts.get("temperature", base))

    async def chat(self, system: str, messages: list[dict]) -> str:  # pragma: no cover
        raise NotImplementedError

    async def stream(self, system: str, messages: list[dict], stats: dict | None = None):
        """기본 구현: 한 번에 받아 한 조각으로 돌려줌 (스트리밍 미지원 공급자용)"""
        t0 = time.time()
        txt = await self.chat(system, messages)
        if stats is not None:
            stats["first_ms"] = round((time.time() - t0) * 1000)
        yield txt


class _ThinkFilter:
    """<think>…</think> 구간을 스트림에서 제거"""

    def __init__(self):
        self.buf, self.inside = "", False

    def feed(self, s: str) -> str:
        self.buf += s
        out = ""
        while self.buf:
            if self.inside:
                i = self.buf.find("</think>")
                if i < 0:
                    self.buf = self.buf[-8:]
                    return out
                self.buf, self.inside = self.buf[i + 8:], False
            else:
                i = self.buf.find("<think>")
                if i < 0:
                    # 태그 일부가 끝에 걸쳐 있을 수 있으니 '<' 이후는 보류
                    j = self.buf.rfind("<")
                    if j >= 0 and len(self.buf) - j < 8:
                        out, self.buf = out + self.buf[:j], self.buf[j:]
                    else:
                        out, self.buf = out + self.buf, ""
                    return out
                out, self.buf, self.inside = out + self.buf[:i], self.buf[i + 7:], True
        return out

    def flush(self) -> str:
        r = "" if self.inside else self.buf
        self.buf = ""
        return r


async def _sse(vendor: str, c: httpx.AsyncClient, url: str, body: dict, headers: dict):
    async with c.stream("POST", url, json=body, headers=headers) as r:
        if r.status_code >= 400:
            raise classify(vendor, r.status_code, (await r.aread()).decode("utf-8", "replace"))
        async for line in r.aiter_lines():
            if line.startswith("data:"):
                d = line[5:].strip()
                if d == "[DONE]":
                    return
                try:
                    yield json.loads(d)
                except ValueError:
                    continue


async def _openai_stream(vendor, base, body, headers, timeout, stats):
    t0, n, tf = time.time(), 0, _ThinkFilter()
    try:
        async with _client(base, _timeout(timeout)) as c:
            async for d in _sse(vendor, c, base + "/chat/completions", body, headers):
                if d.get("error"):
                    raise classify(vendor, None, json.dumps(d))
                ch = (d.get("choices") or [{}])[0]
                piece = tf.feed((ch.get("delta") or {}).get("content") or "")
                if piece:
                    if n == 0 and stats is not None:
                        stats["first_ms"] = round((time.time() - t0) * 1000)
                    n += 1
                    yield piece
                tm = d.get("timings")
                if tm and stats is not None:
                    stats["tok_s"] = round(tm.get("predicted_per_second") or 0, 1) or None
                    stats["prompt_tok_s"] = round(tm.get("prompt_per_second") or 0, 1) or None
                    if tm.get("prompt_n") is not None:            # v0.12: 새로 읽은 문맥 토큰 / 캐시에서 재사용한 토큰
                        stats["prompt_n"] = tm.get("prompt_n")
                        stats["cache_n"] = tm.get("cache_n")
                        stats["prompt_ms"] = round(tm.get("prompt_ms") or 0)
        rest = tf.flush()
        if rest:
            yield rest
    except LLMError:
        raise
    except Exception as e:  # noqa: BLE001
        raise classify(vendor, None, exc=e) from None


class NoneProvider(LLMProvider):
    name, label = "none", "사용 안 함 (내장 규칙 대화)"

    async def available(self):
        return False, "외부 AI 미설정"


class OllamaProvider(LLMProvider):
    name, label = "ollama", "Ollama (별도 설치)"

    @property
    def url(self):
        return (self.cfg.get("url") or "http://127.0.0.1:11434").rstrip("/")

    @property
    def model(self):
        return self.cfg.get("model") or ""

    @property
    def kind(self):
        """같은 PC 의 Ollama 는 로컬, 다른 주소면 외부 전송으로 취급"""
        return "local" if re.match(r"https?://(127\.|localhost|\[::1\])", self.url) else "cloud"

    async def list_models(self) -> list[dict]:
        try:
            async with _client(self.url, 5) as c:
                r = await c.get(self.url + "/api/tags")
        except Exception as e:  # noqa: BLE001
            raise classify("Ollama", None, exc=e) from None
        if r.status_code >= 400:
            raise classify("Ollama", r.status_code, r.text)
        return [{"id": m.get("name"), "name": m.get("name")} for m in r.json().get("models", [])]

    async def available(self):
        try:
            names = [m["id"] for m in await self.list_models()]
        except LLMError as e:
            return False, str(e)
        if self.model and not any(n == self.model or n.split(":")[0] == self.model for n in names):
            return False, f"Ollama 에 모델 '{self.model}' 없음 — 'ollama pull {self.model}' 필요"
        return True, self.model

    async def test(self) -> dict:
        t0 = time.time()
        try:
            ans = await self.chat("한국어로 한 단어로만 답하라.", [{"role": "user", "content": "준비됐어?"}])
            return {"ok": True, "provider": self.name, "model": self.model, "answer": ans[:60],
                    "ms": round((time.time() - t0) * 1000)}
        except LLMError as e:
            return {"ok": False, "provider": self.name, "model": self.model, **e.to_dict()}

    async def chat(self, system, messages):
        out = []
        async for p in self.stream(system, messages):
            out.append(p)
        return "".join(out).strip()

    async def stream(self, system, messages, stats=None):
        body = {"model": self.model, "stream": True, "think": False,
                "messages": [{"role": "system", "content": system}] + clean_messages(messages),
                "options": {"temperature": 0.6}}
        t0, n, tf = time.time(), 0, _ThinkFilter()
        try:
            async with _client(self.url, _timeout(self.timeout)) as c:
                async with c.stream("POST", self.url + "/api/chat", json=body) as r:
                    if r.status_code >= 400:
                        raise classify("Ollama", r.status_code, (await r.aread()).decode("utf-8", "replace"))
                    async for line in r.aiter_lines():
                        if not line.strip():
                            continue
                        d = json.loads(line)
                        if d.get("error"):
                            raise LLMError(f"Ollama 오류: {d['error']}", "model")
                        piece = tf.feed(d.get("message", {}).get("content", ""))
                        if piece:
                            if n == 0 and stats is not None:
                                stats["first_ms"] = round((time.time() - t0) * 1000)
                            n += 1
                            yield piece
                        if d.get("done"):
                            if stats is not None and d.get("eval_duration"):
                                stats["tok_s"] = round(d.get("eval_count", 0) / (d["eval_duration"] / 1e9), 1)
                            break
            rest = tf.flush()
            if rest:
                yield rest
        except LLMError:
            raise
        except Exception as e:  # noqa: BLE001
            raise classify("Ollama", None, exc=e) from None


class _CloudBase(LLMProvider):
    """외부 API 공통: 실제 서버 확인(모델 목록 조회 — 토큰 비용 없음) 결과로 '연결됨' 판단. 10분 캐시."""
    kind = "cloud"
    vendor = ""
    secret = ""

    def __init__(self, cfg, timeout=45):
        super().__init__(cfg, timeout)
        self._check: tuple | None = None
        self.last_error: dict | None = None

    @property
    def model(self) -> str:
        return (self.cfg.get("model") or "").strip()

    def _key(self) -> str:
        from ..keystore import get_secret
        return get_secret(self.secret)

    def key_source(self) -> str:
        from ..keystore import source
        return source(self.secret)

    def _keyless_ok(self) -> bool:
        return False

    async def available(self):
        if not self._key() and not self._keyless_ok():
            return False, "API 키 없음 — 설정 > AI 엔진에서 키 저장"
        if not self.model:
            return False, "모델이 선택되지 않음 — '모델 목록 불러오기'에서 선택"
        now = time.time()
        if self._check and now - self._check[0] < 600:
            return self._check[1], self._check[2]
        try:
            ids = {m["id"] for m in await self.list_models()}
            if ids and self.model not in ids:
                res = (False, f"모델 '{self.model}' 을(를) 이 키로 쓸 수 없음 — 모델 목록에서 다시 선택")
                self.last_error = {"code": "model", "message": res[1], "hint": "", "status": None}
            else:
                res = (True, f"{self.model} · 서버 인증 확인됨")
                self.last_error = None
        except LLMError as e:
            res = (False, str(e))
            self.last_error = e.to_dict()
        self._check = (now, *res)
        return res

    def invalidate(self):
        self._check = None

    def note_failure(self, e: "LLMError"):
        """대화 중 실패하면 '연결됨' 표시를 바로 거둬들임 (인증·결제·모델 오류)"""
        self.last_error = e.to_dict()
        if e.code in ("auth", "billing", "permission", "model"):
            self._check = (time.time(), False, str(e))

    async def test(self) -> dict:
        """실제 요청·응답으로 연결 시험 — 짧은 질문 하나를 보내 답을 받아 봄 (토큰 극소량)"""
        t0 = time.time()
        out = {"provider": self.name, "model": self.model, "key_source": self.key_source()}
        if not self._key() and not self._keyless_ok():
            return {**out, "ok": False, "code": "auth", "message": "API 키가 저장되어 있지 않습니다.",
                    "hint": "설정 > AI 엔진에서 키를 저장하세요."}
        if not self.model:
            return {**out, "ok": False, "code": "model", "message": "모델이 선택되지 않았습니다.",
                    "hint": "'모델 목록 불러오기'로 모델을 고르세요."}
        try:
            stats: dict = {}
            parts = []
            async for p in self.stream("한국어로 한 단어로만 답하라.", [{"role": "user", "content": "준비됐어?"}], stats):
                parts.append(p)
            ans = "".join(parts).strip()
            if not ans:
                raise LLMError("서버가 빈 응답을 보냈습니다", "empty")
            self._check = (time.time(), True, f"{self.model} · 실제 응답 확인됨")
            self.last_error = None
            return {**out, "ok": True, "answer": ans[:60], "ms": round((time.time() - t0) * 1000),
                    "first_ms": stats.get("first_ms")}
        except LLMError as e:
            self.note_failure(e)
            self._check = (time.time(), False, str(e))
            return {**out, "ok": False, **e.to_dict(), "ms": round((time.time() - t0) * 1000)}

    async def chat(self, system, messages):
        out = []
        async for p in self.stream(system, messages):
            out.append(p)
        return "".join(out).strip()


def _need_key(p) -> None:
    if not p._key() and not p._keyless_ok():
        raise LLMError(f"{p.label} 키가 저장되어 있지 않습니다", "auth", "설정 > AI 엔진에서 API 키를 저장하세요.")


class OpenAICompatible(_CloudBase):
    name, label, vendor, secret = "openai", "OpenAI API", "openai", "openai"

    @property
    def base(self) -> str:
        return (self.cfg.get("base_url") or "https://api.openai.com/v1").rstrip("/")

    @property
    def official(self) -> bool:
        return "api.openai.com" in self.base

    @property
    def kind(self):
        return "local" if re.match(r"https?://(127\.|localhost|\[::1\])", self.base) else "cloud"

    def _keyless_ok(self):
        return self.kind == "local"

    def _headers(self):
        k = self._key()
        return {"Authorization": f"Bearer {k}"} if k else {}

    async def list_models(self) -> list[dict]:
        _need_key(self)
        try:
            async with _client(self.base, _timeout(min(self.timeout, 20))) as c:
                r = await c.get(self.base + "/models", headers=self._headers())
        except Exception as e:  # noqa: BLE001
            raise classify(self.vendor, None, exc=e) from None
        if r.status_code >= 400:
            raise classify(self.vendor, r.status_code, r.text)
        ids = [m.get("id", "") for m in r.json().get("data", [])]
        if self.official:   # 대화용 모델만 (임베딩·음성·이미지 등 제외)
            ids = [i for i in ids if re.match(r"^(gpt-|o\d|chatgpt-)", i)
                   and not re.search(r"(embed|tts|whisper|audio|realtime|image|transcribe|search|dall|moderation|instruct)", i)]
        return [{"id": i, "name": i} for i in sorted(ids, reverse=True)]

    def _body(self, system, messages, drop=()):
        body = {"model": self.model, "stream": True,
                "messages": [{"role": "system", "content": system}] + clean_messages(messages)}
        if "temperature" not in drop:
            body["temperature"] = self._temp(0.6)
            if self.official:
                body["presence_penalty"] = 0.3          # 같은 표현 반복 줄이기
        # 최신 OpenAI 모델은 max_tokens 대신 max_completion_tokens 를 받음
        body["max_completion_tokens" if self.official else "max_tokens"] = self._mt()
        if self.official and re.match(r"^(o\d|gpt-5)", self.model):
            body.pop("temperature", None)                                 # 추론 모델은 temperature 미지원
            body.pop("presence_penalty", None)
            body["max_completion_tokens"] = max(self.max_tokens, 2000)    # 내부 추론 토큰 포함
        return body

    async def stream(self, system, messages, stats=None):
        drop: set = set()
        for attempt in range(2):
            started = False
            try:
                async for p in _openai_stream(self.vendor, self.base, self._body(system, messages, drop),
                                              self._headers(), self.timeout, stats):
                    started = True
                    yield p
                return
            except LLMError as e:
                # 모델이 temperature 를 지원하지 않는다는 오류면 빼고 한 번 더
                if attempt == 0 and not started and e.status == 400 and "temperature" in str(e):
                    drop.add("temperature")
                    continue
                raise


class AnthropicProvider(_CloudBase):
    name, label, vendor, secret = "anthropic", "Claude API", "anthropic", "anthropic"
    URL = "https://api.anthropic.com/v1"

    def _headers(self):
        return {"x-api-key": self._key(), "anthropic-version": "2023-06-01"}

    def _conn(self) -> httpx.AsyncClient:
        """v0.18.1 연결을 다시 씀(keep-alive) — 말할 때마다 TLS 연결을 새로 맺지 않아 첫 글자가 빨라짐"""
        import asyncio as _a
        loop = _a.get_running_loop()
        c = getattr(self, "_client_c", None)
        if c is None or c.is_closed or getattr(self, "_client_loop", None) is not loop:
            c = httpx.AsyncClient(timeout=_timeout(self.timeout), http2=False,
                                  limits=httpx.Limits(max_keepalive_connections=2, keepalive_expiry=120))
            self._client_c, self._client_loop = c, loop
        return c

    async def list_models(self) -> list[dict]:
        _need_key(self)
        out, after = [], None
        try:
            async with httpx.AsyncClient(timeout=_timeout(min(self.timeout, 20))) as c:
                for _ in range(5):
                    params = {"limit": 100, **({"after_id": after} if after else {})}
                    r = await c.get(self.URL + "/models", headers=self._headers(), params=params)
                    if r.status_code >= 400:
                        raise classify(self.vendor, r.status_code, r.text)
                    j = r.json()
                    out += [{"id": m["id"], "name": m.get("display_name") or m["id"]} for m in j.get("data", [])]
                    if not j.get("has_more"):
                        break
                    after = j.get("last_id")
        except LLMError:
            raise
        except Exception as e:  # noqa: BLE001
            raise classify(self.vendor, None, exc=e) from None
        return out

    async def stream(self, system, messages, stats=None):
        try:
            async for p in self._stream_once(system, messages, stats, getattr(self, "_no_temp", False)):
                yield p
        except LLMError as e:
            # 일부 최신 모델은 temperature 를 받지 않음 → 한 번만 빼고 다시 (이후 계속 뺌)
            if not getattr(self, "_no_temp", False) and "temperature" in str(e).lower() and not (stats or {}).get("first_ms"):
                self._no_temp = True
                async for p in self._stream_once(system, messages, stats, True):
                    yield p
            else:
                raise

    async def _stream_once(self, system, messages, stats, no_temp):
        body = {"model": self.model, "max_tokens": self._mt(), "stream": True,
                "system": system, "messages": clean_messages(messages)}
        if not no_temp:
            body["temperature"] = self._temp(0.6)
        t0, n = time.time(), 0
        try:
            c = self._conn()
            if True:
                async for d in _sse(self.vendor, c, self.URL + "/messages", body, self._headers()):
                    if d.get("type") == "content_block_delta":
                        piece = (d.get("delta") or {}).get("text") or ""
                        if piece:
                            if n == 0 and stats is not None:
                                stats["first_ms"] = round((time.time() - t0) * 1000)
                            n += 1
                            yield piece
                    elif d.get("type") == "error":
                        raise classify(self.vendor, None, json.dumps(d))
        except LLMError:
            raise
        except Exception as e:  # noqa: BLE001
            raise classify(self.vendor, None, exc=e) from None


class LocalProvider(LLMProvider):
    """EVE 내장 AI 엔진 (llama.cpp llama-server, 127.0.0.1 전용) — 외부 전송 없음"""
    name, label, kind = "local", "내장 AI (오프라인)", "local"

    def note_failure(self, e: "LLMError"):
        """v0.16 엔진이 '준비됨'인데 연결이 계속 안 되면(프로세스는 살아 있는데 포트가 죽음 등) 다시 켬.
        1차 장시간 시험(E4B 150분)에서 내장 AI 가 연결 오류만 내고 복구되지 않은 일이 있어 추가 — 1분에 3번 연결 실패면 재시작"""
        self.last_error = e.to_dict()
        msg = str(e)
        if e.code in ("network", "connect", "unavailable") or "연결할 수 없음" in msg or "ConnectError" in msg:
            now = time.time()
            self._conn_fail = [t for t in self._conn_fail if now - t < 60] + [now]
            if len(self._conn_fail) >= 3 and getattr(self.engine, "_want", True):
                self._conn_fail = []
                try:
                    if self.engine.recover("연결 실패 반복"):
                        log.warning("내장 AI 연결 실패 반복 → 엔진 다시 시작")
                except Exception as ex:  # noqa: BLE001
                    log.warning("엔진 재시작 실패: %s", ex)

    def __init__(self, engine, timeout: float = 60):
        super().__init__({}, timeout)
        self._conn_fail: list[float] = []
        self.engine = engine
        self._priming = None          # 예열(시스템 문맥 미리 계산) 진행 중이면 그 Future

    async def available(self):
        if self.engine.ready():
            return True, self.engine.detail
        return False, self.engine.detail or "내장 AI 꺼짐"

    def _body(self, system, messages, stream):
        return {"model": "local", "temperature": self._temp(0.65), "top_p": 0.9, "max_tokens": self._mt(), "stream": stream,
                "repeat_penalty": 1.08, "presence_penalty": 0.3,      # 같은 표현 반복 줄이기
                "cache_prompt": True, "chat_template_kwargs": {"enable_thinking": False},
                "messages": [{"role": "system", "content": system}] + messages}

    async def kv_slot(self, action: str) -> dict:
        """v0.15 llama-server 슬롯 문맥 저장·복원 (save | restore). 지원 안 하거나 실패하면 {}"""
        kv = getattr(self.engine, "kv_dir", lambda: None)()
        if not kv:
            return {}
        fn = self.engine.kv_file()
        if action == "restore" and not (kv / fn).exists():
            return {}
        try:
            async with _client(self.engine.url, httpx.Timeout(60.0)) as c:
                r = await c.post(self.engine.url + f"/slots/0?action={action}", json={"filename": fn})
                if r.status_code == 200:
                    return r.json() or {"ok": True}
        except Exception as e:  # noqa: BLE001
            log.debug("문맥 %s 실패: %s", action, e)
        return {}

    async def prime(self, system: str, history: list | None = None) -> float | None:
        """시스템 문맥(+지난 대화)을 미리 계산해 캐시에 넣어 둠 (첫 응답 시간 단축). 걸린 초 반환
        v0.15: 지난 실행에서 저장한 문맥을 먼저 복원(같은 앞부분은 다시 계산하지 않음) → 예열 후 다시 저장"""
        if not self.engine.ready() or self.engine.busy:
            return None
        t_r = time.time()
        proc = getattr(getattr(self.engine, "proc", None), "pid", None)     # 엔진을 다시 켜면 다시 복원
        res = await self.kv_slot("restore") if not history and getattr(self, "_restored", None) != proc else {}
        self._restored = proc
        if res:
            self.kv_info = {"restored_tokens": res.get("n_restored"), "restore_ms": round((time.time() - t_r) * 1000)}
            log.info("저장해 둔 문맥 복원: %s", self.kv_info)
        # 스트리밍 요청으로 보냄 → 취소(연결 끊김)하면 내장 AI 가 계산을 멈추고 바로 다음 질문을 받음
        body = self._body(system, list(history or []) + [{"role": "user", "content": "준비"}], True)
        body["max_tokens"] = 1
        t0 = time.time()
        self._priming = asyncio.get_running_loop().create_future()
        try:
            async with _client(self.engine.url, httpx.Timeout(120.0)) as c:
                async with c.stream("POST", self.engine.url + "/v1/chat/completions", json=body) as r:
                    r.raise_for_status()
                    async for _ in r.aiter_lines():
                        pass
            sec = round(time.time() - t0, 2)
            sv = await self.kv_slot("save") if not history else {}     # 시작 문맥만 저장(매 턴 수백 MB 쓰지 않음)
            if sv:
                self.kv_info = {**(getattr(self, "kv_info", {}) or {}), "saved_tokens": sv.get("n_saved"), "prime_s": sec}
            return sec
        except asyncio.CancelledError:
            log.debug("다음 턴 예열 취소(새 질문)")
            raise
        except Exception:  # noqa: BLE001
            return None
        finally:
            if not self._priming.done():
                self._priming.set_result(True)

    async def chat(self, system, messages):
        out = []
        async for p in self.stream(system, messages):
            out.append(p)
        return "".join(out).strip()

    def effective_timeout(self) -> float:
        """v0.11: 느린 PC 에서는 첫 글자까지 시간이 설정값(기본 60초)을 넘는 일이 잦아(실측), 이 PC 에서 잰 평균에 맞춰 늘림 (최대 240초)"""
        avg = (getattr(self.engine, "stats", {}) or {}).get("avg_first_ms") or 0
        return float(min(240.0, max(self.timeout, avg / 1000 * 2.5 + 20)))

    async def stream(self, system, messages, stats=None):
        if not self.engine.ready():
            raise LLMError("내장 AI 가 준비되지 않았습니다")
        if self._priming is not None and not self._priming.done():
            # 엔진이 막 켜져 문맥을 예열하는 중 → 끝날 때까지 기다린 뒤 시작 (예열 시간을 응답 제한 시간에 넣지 않음, 이후 계산 재사용)
            try:
                await asyncio.wait_for(asyncio.shield(self._priming), 150)
            except asyncio.TimeoutError:
                pass
        self.engine.busy += 1
        t0, st = time.time(), stats if stats is not None else {}
        try:
            async for p in _openai_stream("내장 AI", self.engine.url + "/v1", self._body(system, messages, True), {},
                                          self.effective_timeout(), st):
                yield p
            self._fails = 0
        except LLMError as e:
            # v0.12 복구: 프로세스는 살아 있는데 연속으로 응답이 없거나 연결이 끊기면(멈춤) 엔진을 다시 띄움.
            # 이번 질문은 이브의 대체 답(규칙·다음 경로)으로 넘어가고, 다음 질문부터 새 엔진이 받음
            self._fails = getattr(self, "_fails", 0) + 1
            if self._fails >= 2 and e.code in ("timeout", "network", "server") and \
                    (getattr(self.engine, "cfg", {}) or {}).get("auto_restart", True):
                self._fails = 0
                alive = False
                try:                                    # 느린 것(살아 있음)과 멈춘 것을 구분 — 느린 PC 에서 큰 모델을 재시작하면 더 느려짐(v0.12 실측)
                    async with _client(self.engine.url, httpx.Timeout(5.0)) as c:
                        alive = (await c.get(self.engine.url + "/health")).status_code == 200
                except Exception:  # noqa: BLE001
                    alive = False
                if alive and e.code == "timeout":
                    log.warning("내장 AI 가 느리지만 응답은 살아 있어 재시작하지 않습니다: %s", e)
                else:
                    try:
                        if await asyncio.to_thread(self.engine.recover, f"연속 무응답: {e}"):
                            log.warning("내장 AI 가 연속으로 응답하지 않아 다시 시작합니다: %s", e)
                    except Exception:  # noqa: BLE001
                        pass
            raise
        finally:
            self.engine.busy -= 1
            self.engine.record(st.get("first_ms"), st.get("tok_s"), round((time.time() - t0) * 1000),
                               st.get("prompt_tok_s"))


PROVIDERS = {p.name: p for p in (NoneProvider, OllamaProvider, OpenAICompatible, AnthropicProvider)}


def make_provider(llm_cfg: dict) -> LLMProvider:
    name = llm_cfg.get("provider", "none")
    cls = PROVIDERS.get(name, NoneProvider)
    return cls(llm_cfg.get(name, {}) if name != "none" else {}, timeout=float(llm_cfg.get("timeout_s", 45)))
