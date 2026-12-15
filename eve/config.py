"""설정 로딩. config/eve.yaml 을 읽고, 없으면 기본값을 씁니다."""
from __future__ import annotations

import copy
import os
import sys
from pathlib import Path
from typing import Any

import yaml


def app_root() -> Path:
    """소스 실행이면 프로젝트 폴더, PyInstaller 실행파일이면 실행파일 옆 폴더."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def resource_dir() -> Path:
    """웹 UI 등 내장 리소스 위치 (PyInstaller 압축 해제 폴더 포함)."""
    base = getattr(sys, "_MEIPASS", None)
    if base:
        return Path(base) / "eve"
    return Path(__file__).resolve().parent


DEFAULTS: dict[str, Any] = {
    "server": {"host": "127.0.0.1", "port": 8765, "open_window": True},
    "telemetry": {
        "source": "sim",
        "stale_after_s": 3.0,
        "sim": {"scenario": "normal", "vehicles": 2, "home": [37.2005, 126.8210]},
        "mavlink": {"url": "udpin:0.0.0.0:14551"},
    },
    "rules": {"file": "rules.yaml"},
    "voice": {
        "tts_order": ["edge", "melo", "os", "browser"],
        "edge_voice": "ko-KR-SunHiNeural",
        "rate": "+8%",
        "rvc": {"enabled": False, "model": "", "index": "", "pitch": 0, "index_rate": 0.6,
                "protect": 0.33, "f0_method": "rmvpe", "device": "cpu"},
        "stt_order": ["whisper", "browser"],
        "whisper_model": "small",
    },
    "llm": {"provider": "none", "timeout_s": 20,
            "ollama": {"url": "http://127.0.0.1:11434", "model": "exaone3.5:7.8b"},
            "openai": {"base_url": "https://api.openai.com/v1", "model": "gpt-4o-mini",
                       "api_key_env": "OPENAI_API_KEY"},
            "anthropic": {"model": "claude-sonnet-4-5", "api_key_env": "ANTHROPIC_API_KEY"}},
    "assistant": {"name": "이브", "announce_alerts": True, "min_announce_gap_s": 6},
}


def _merge(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


class Config(dict):
    path: Path

    def config_dir(self) -> Path:
        return self.path.parent

    def resolve(self, p: str) -> Path:
        q = Path(os.path.expandvars(os.path.expanduser(p)))
        return q if q.is_absolute() else (self.config_dir() / q)


def load_config(path: str | os.PathLike | None = None) -> Config:
    p = Path(path) if path else app_root() / "config" / "eve.yaml"
    data: dict = {}
    if p.exists():
        with open(p, encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
    cfg = Config(_merge(DEFAULTS, data))
    cfg.path = p
    return cfg
