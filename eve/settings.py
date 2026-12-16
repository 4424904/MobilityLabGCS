"""사용자 설정 (프로그램 안 설정 화면에서 바꾸는 값).

config/eve.yaml 은 '기본값', 이 파일(user_dir/settings.json)은 '사용자가 바꾼 값'입니다.
업데이트로 프로그램 폴더가 바뀌어도 사용자 폴더의 settings.json 은 유지됩니다.
"""
from __future__ import annotations

import copy
import json
import threading
from pathlib import Path

from .paths import user_dir

DEFAULTS = {
    "general": {
        "user_name": "",            # 예) 신승환
        "honorific": "운용자님",      # 예) 프로님, 이사님
        "theme": "dark",            # dark | light | system
        "assistant_name": "이브",
    },
    "mic": {
        "mode": "manual",           # auto | manual | off   (자동 모드는 사용자가 직접 켬)
        "wake_word": True,          # AUTO 에서 '이브야'로 부를 때만 응답
        "wake_words": ["이브야", "이브", "이브 야", "eve"],
        "follow_up_s": 20,          # 호출 후 이 시간 안의 말은 호출어 없이 인식
        "idle_to_standby_s": 60,    # AUTO 에서 이 시간 대화가 없으면 대기
        "sensitivity": 0.6,         # 0(둔감) ~ 1(민감)
        "noise_filter": True,       # 저역(바람·진동) 차단 + 잡음 문턱
        "barge_in": True,           # 일반 답변 중 사용자가 말하면 끊고 듣기
        "input_device": None,       # None = 시스템 기본
        "online_stt": False,        # 외부(인터넷) 음성 인식 사용 — 기본 꺼짐
        "end_silence_s": 0.9,       # 이만큼 조용하면 말이 끝난 것으로 판단 (말이 이어질 기미가 있으면 자동 연장)
    },
    "voice": {
        "output_device": None,
        "volume": 0.9,              # 0~1
        "speed": 1.0,               # 0.7~1.4
        "pitch": 0,                 # 반음 (-6~+6) — RVC 사용 시 RVC 에서 적용
        "tts_order": ["edge", "os", "melo", "browser"],
        "edge_voice": "ko-KR-SunHiNeural",
        "rvc_enabled": True,
        "rvc_model": "",            # user_dir/voices 안의 파일명 또는 절대경로
        "rvc_index": "",
        "rvc_index_rate": 0.3,
        "rvc_protect": 0.5,
        "rvc_rms_mix": 0.25,
        "processing": "auto",       # auto | cpu | gpu
        "alert_wait_s": 3.0,        # 경고 음성이 변환을 기다리는 최대 시간 (넘으면 기본 음성 즉시)
        "announce": True,           # 능동 안내
        "backchannel": True,        # 생각이 길어지면 '잠시만요' 같은 짧은 맞장구
    },
    "persona": {"formality": "balanced",   # casual | balanced | formal
                "humor": 1,                  # 0 없음 | 1 가끔 | 2 자주
                "verbosity": "normal",       # short | normal | detailed
                "candor": True},             # 사용자와 판단이 다르면 의견 제시
    "proactive": {"level": "normal"},        # off | low | normal | high
    "permissions": {},                       # 기능별 정책 (기본값은 permissions.py)
    "llm": {"provider": "none", "ollama_model": "exaone3.5:7.8b", "ollama_url": "http://127.0.0.1:11434",
            "openai_base_url": "https://api.openai.com/v1", "openai_model": "gpt-4o-mini",
            "anthropic_model": "claude-sonnet-4-5"},
}


def _merge(base, over):
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        elif k in out or not isinstance(base, dict) or True:
            out[k] = v
    return out


class Settings:
    def __init__(self, path: Path | None = None):
        self.path = path or user_dir() / "settings.json"
        self.lock = threading.Lock()
        self.data = copy.deepcopy(DEFAULTS)
        self.listeners = []
        if self.path.exists():
            try:
                self.data = _merge(DEFAULTS, json.loads(self.path.read_text(encoding="utf-8")))
            except Exception:  # noqa: BLE001 - 손상된 파일은 백업 후 기본값
                self.path.rename(self.path.with_suffix(".broken.json"))

    def get(self, section, key=None):
        return self.data[section] if key is None else self.data[section].get(key)

    def update(self, patch: dict) -> dict:
        with self.lock:
            for sec, vals in patch.items():
                if sec in self.data and isinstance(vals, dict):
                    self.data[sec].update(vals)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=2), encoding="utf-8")
            tmp.replace(self.path)
        for fn in self.listeners:
            fn(patch)
        return self.data

    def address(self) -> str:
        """호칭: '신승환 프로님' / '운용자님'"""
        g = self.data["general"]
        name, hon = (g.get("user_name") or "").strip(), (g.get("honorific") or "").strip()
        if name and hon and hon != "운용자님":
            return f"{name} {hon}"
        return name + "님" if name else (hon or "운용자님")
