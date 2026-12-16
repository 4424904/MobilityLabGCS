"""LLM 공급자 모듈 (교체 가능).

공통 인터페이스: `await provider.chat(system, messages) -> str`
  - NoneProvider      : LLM 미사용 (내장 규칙 기반 대화만)
  - OllamaProvider    : 로컬 LLM (오프라인 가능)
  - OpenAICompatible  : OpenAI 및 호환 서버 (vLLM, llama.cpp server, LM Studio 등)
  - AnthropicProvider : Anthropic Claude API
새 공급자는 LLMProvider 를 상속하고 PROVIDERS 에 등록하면 됩니다.
"""
from __future__ import annotations

import os

import httpx


class LLMError(RuntimeError):
    pass


class LLMProvider:
    name = "base"
    label = "-"

    def __init__(self, cfg: dict, timeout: float = 20):
        self.cfg = cfg
        self.timeout = timeout

    async def available(self) -> tuple[bool, str]:
        return False, "미구현"

    async def chat(self, system: str, messages: list[dict]) -> str:  # pragma: no cover
        raise NotImplementedError


class NoneProvider(LLMProvider):
    name, label = "none", "사용 안 함 (내장 규칙 대화)"

    async def available(self):
        return False, "LLM 미설정 — 내장 규칙 기반 대화 사용"


class OllamaProvider(LLMProvider):
    name, label = "ollama", "Ollama (로컬)"

    @property
    def url(self):
        return self.cfg.get("url", "http://127.0.0.1:11434").rstrip("/")

    async def available(self):
        try:
            async with httpx.AsyncClient(timeout=2) as c:
                r = await c.get(self.url + "/api/tags")
                names = [m.get("name") for m in r.json().get("models", [])]
        except Exception as e:  # noqa: BLE001
            return False, f"Ollama 서버에 연결할 수 없음 ({type(e).__name__})"
        model = self.cfg.get("model")
        if model and not any(n == model or n.split(":")[0] == model for n in names):
            return False, f"모델 '{model}' 없음 — 'ollama pull {model}' 필요"
        return True, f"{model}"

    async def chat(self, system, messages):
        body = {"model": self.cfg.get("model"), "stream": False,
                "messages": [{"role": "system", "content": system}] + messages,
                "options": {"temperature": 0.6}}
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as c:
                r = await c.post(self.url + "/api/chat", json=body)
                r.raise_for_status()
                return r.json()["message"]["content"].strip()
        except Exception as e:  # noqa: BLE001
            raise LLMError(f"Ollama 오류: {e}") from e


class OpenAICompatible(LLMProvider):
    name, label = "openai", "OpenAI 호환 API"

    def _key(self):
        from ..keystore import get_secret
        return os.environ.get(self.cfg.get("api_key_env", "OPENAI_API_KEY"), "") or get_secret("openai")

    async def available(self):
        base = self.cfg.get("base_url", "")
        local = base.startswith("http://127.") or base.startswith("http://localhost")
        if not self._key() and not local:
            return False, "API 키 없음 — 설정 > AI 엔진에서 키 저장"
        return True, f"{self.cfg.get('model')} @ {base}"

    async def chat(self, system, messages):
        base = self.cfg.get("base_url", "https://api.openai.com/v1").rstrip("/")
        headers = {"Authorization": f"Bearer {self._key()}"} if self._key() else {}
        body = {"model": self.cfg.get("model"), "temperature": 0.6, "max_tokens": 500,
                "messages": [{"role": "system", "content": system}] + messages}
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as c:
                r = await c.post(base + "/chat/completions", json=body, headers=headers)
                r.raise_for_status()
                return r.json()["choices"][0]["message"]["content"].strip()
        except Exception as e:  # noqa: BLE001
            raise LLMError(f"API 오류: {e}") from e


class AnthropicProvider(LLMProvider):
    name, label = "anthropic", "Anthropic Claude API"

    def _key(self):
        from ..keystore import get_secret
        return os.environ.get(self.cfg.get("api_key_env", "ANTHROPIC_API_KEY"), "") or get_secret("anthropic")

    async def available(self):
        if not self._key():
            return False, "API 키 없음 — 설정 > AI 엔진에서 키 저장"
        return True, self.cfg.get("model", "")

    async def chat(self, system, messages):
        headers = {"x-api-key": self._key(), "anthropic-version": "2023-06-01"}
        body = {"model": self.cfg.get("model"), "max_tokens": 500, "temperature": 0.6,
                "system": system, "messages": messages}
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as c:
                r = await c.post("https://api.anthropic.com/v1/messages", json=body, headers=headers)
                r.raise_for_status()
                return "".join(b.get("text", "") for b in r.json().get("content", [])).strip()
        except Exception as e:  # noqa: BLE001
            raise LLMError(f"API 오류: {e}") from e


PROVIDERS = {p.name: p for p in (NoneProvider, OllamaProvider, OpenAICompatible, AnthropicProvider)}


def make_provider(llm_cfg: dict) -> LLMProvider:
    name = llm_cfg.get("provider", "none")
    cls = PROVIDERS.get(name, NoneProvider)
    return cls(llm_cfg.get(name, {}) if name != "none" else {}, timeout=llm_cfg.get("timeout_s", 20))
