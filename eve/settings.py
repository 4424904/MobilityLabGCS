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
        "online_tts": False,        # v0.13 외부(인터넷) 음성 합성(Edge) 허용 — 기본 꺼짐: 말할 문장이 마이크로소프트 서버로 전송되기 때문
        "edge_voice": "ko-KR-SunHiNeural",
        "rvc_enabled": True,
        "rvc_model": "",            # user_dir/voices 안의 파일명 또는 절대경로
        "rvc_index": "",
        "rvc_index_rate": 0.6,      # v0.15: GCS Winter 음성팩과 같은 값 (이전 0.3 / 0.5 — 받아쓰기 정확도는 같고 음색이 모델 쪽으로)
        "rvc_protect": 0.33,
        "rvc_rms_mix": 0.25,
        "processing": "auto",       # auto | cpu | gpu  (auto: Windows 전용 GPU 가 있으면 GPU 시도, 느리면 CPU)
        "rvc_pad_s": 0.3,           # 음색 변환 앞뒤 여유 구간(초). 짧을수록 빠름
        "rvc_speed_mode": "auto",   # auto | fast(빠름, 메모리 +1.5GB) | lowmem(메모리 절약) — auto: RAM 15GB 이상이면 fast
        "alert_wait_s": 3.0,        # 경고 음성이 변환을 기다리는 최대 시간 (넘으면 기본 음성 즉시)
        "announce": True,           # 능동 안내
        "backchannel": True,        # 생각이 길어지면 '잠시만요' 같은 짧은 맞장구
        "expressive": True,         # v0.9 인격 상태에 따라 말 속도(±6%)·문장 사이 쉼을 조금 바꿈 (피치는 그대로)
    },
    "persona": {"formality": "balanced",   # casual | balanced | formal
                "humor": 1,                  # 0 없음 | 1 가끔 | 2 자주
                "verbosity": "normal",       # short | normal | detailed
                "candor": True,              # 사용자와 판단이 다르면 의견 제시
                "self_read": True},          # v0.14 중·대형 AI 가 말의 결을 스스로 표시([[결: …]], 화면엔 안 나감)
    "proactive": {"level": "normal",         # off | low | normal | high
                  # v0.8 능동 제안 범위 (각각 켜고 끌 수 있음)
                  "briefing": True,          # 출근(그날 첫 실행) 브리핑
                  "system": True,            # PC 이상(과부하·저장공간·네트워크) 알림
                  "todo": True,              # 할 일 마감·미완료 작업 후속 확인
                  "suggest": True,           # 업무 패턴 기반 제안
                  "respect_focus": True,     # 회의·발표·집중 중에는 말 걸지 않기
                  "briefing_hour": 6,        # 이 시각 이후 그날 첫 실행 때 브리핑
                  "wrapup_hour": 18,         # v0.10 이 시각 이후 '오늘 정리' 제안 (하루 한 번)
                  "dnd_until": 0,            # v0.10 방해 금지 끝나는 시각 (말로 "1시간 동안 조용히")
                  "social": True,            # v0.14 사교 계층: 계획 결과 묻기·문제 재확인·가벼운 한마디 (단계 '보통' 이상)
                  "social_daily": 3},        # v0.14 사교 발화 하루 최대 횟수 (반응이 나쁘면 스스로 더 줄임)
    "limits": {"profiles": {}, "assign": {}},   # v0.11 기체별 운용 한계 (eve/limits.py)
    "sim": {"scenario": "ground"},           # 시험 모드 시작 시나리오 (마지막으로 고른 것이 저장됨). 기본: 지상 대기
    "perf": {"mode": "light"},               # v0.18.1 light(가볍게, 기본) | full(최대)
    "permissions": {},                       # 기능별 정책 (기본값은 permissions.py)
    # v0.8 업무 수행
    "work": {"roots": [],                    # 허용 폴더 (비우면 문서·바탕화면·다운로드)
             "output_dir": "",               # 보고서·메모 저장 폴더 (비우면 문서/EVE 업무자료)
             "apps": [],                     # 사용자가 등록한 실행 프로그램 [{name, path}]
             "projects": [],                 # 프로젝트 이름 목록 (기억·할 일 분류)
             "sysmon": True,                 # PC 상태 측정
             "doc_format": "docx"},          # 초안 저장 형식 docx | md
    # 화면 중앙 표시: v0.6 에너지 코어(기본) · v0.5 3D 홀로그램 아바타 · 기존 원형
    "avatar": {"mode": "core",            # core | avatar | circle
               "quality": "auto",         # auto | high | balanced | low
               "color": "#ff2a3a", "glow": 1.0, "expr": 1.0, "motion": 1.0, "lip": 1.0,
               "size": 1.0, "x": 0.0, "y": 0.0, "latency": 0.06},
    # v0.4 내장 AI 엔진·모드
    "ai": {"mode": "local",              # local | cloud | hybrid | auto
           "local_enabled": True,        # 내장 AI 엔진 사용 (EVE 와 함께 자동 시작·종료)
           "local_model": "",            # 모델 관리에서 고른 모델 id (비우면 설치된 모델 중 첫 번째)
           "accel": "auto",              # auto | cuda | vulkan | cpu
           "gpu_layers": "auto",
           "threads": 0,                 # 0 = 자동 (물리 코어 - 1)
           "ctx": 0,                     # 0 = 모델 권장값
           "timeout_s": 60,
           "first_run_done": False,      # 첫 실행 모델 추천 안내를 봤는지
           "stream_speech": True,        # AI 답을 문장 단위로 바로 말하기
           "pin": "auto",                # v0.15 auto | main | fast | cloud — 엔진 고정
           "fast_model": "",             # v0.15 빠른 보조 모델 id (비우면 사용 안 함)
           "cloud_daily_chars": 0,       # v0.15 외부 AI 하루 전송 한도(글자) 0=없음
           "cloud_price_per_mtok": 0,
           "cloud_fallback": "small",    # v0.18.1 클라우드 두뇌가 끊겼을 때: small(작은 내장 AI·CPU) | none(규칙 답만)
           "fallback_model": "qwen3-1.7b-q4km"},   # v0.15 비용 추정 단가 (100만 토큰당) 0=표시 안 함
    "privacy": {"cloud_consent": False,  # 외부 AI 로 보내는 것에 대한 사용자 동의 (기본: 꺼짐)
                "share": {"telemetry": False, "memory": False, "profile": False, "situation": False,
                          "history": True, "documents": False},   # documents: 문서 내용 (v0.8)
                "redact": True},         # 외부 전송 시 이메일·전화번호·좌표 가림
    "audio": {"aec": True,               # 소프트웨어 반향 제거 (EVE 목소리가 마이크로 다시 들어오는 것)
              "noise_suppress": True,    # 잡음 억제 (스펙트럼 차감)
              "agc": True,               # 자동 입력 감도
              "full_duplex": False},     # 반향 제거로 EVE 가 말하는 중에도 듣기 (헤드셋 아니면 실험적)
    "llm": {"provider": "none", "timeout_s": 45,     # 외부 AI 응답 제한 시간(초) — 연결 10초, 답 대기는 이 값 "ollama_model": "exaone3.5:7.8b", "ollama_url": "http://127.0.0.1:11434",
            "openai_base_url": "https://api.openai.com/v1", "openai_model": "gpt-4o-mini",
            "anthropic_model": "claude-sonnet-5-5"},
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
        self.migrated = self._migrate()

    def _migrate(self) -> str:
        """v0.3 → v0.4: 기존 외부 AI 설정은 유지하되, 외부 전송은 사용자가 다시 동의해야 사용됩니다.
        v0.5 → v0.6: 화면 중앙 표시 기본값을 에너지 코어로 (기존 원형을 고른 사용자는 그대로)"""
        av = self.data.setdefault("avatar", {})
        if av.get("_v") != 6:
            if av.get("mode") in (None, "avatar"):
                av["mode"] = "core"
            av["_v"] = 6
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                self.path.write_text(json.dumps(self.data, ensure_ascii=False, indent=2), encoding="utf-8")
            except OSError:
                pass
        vnote = ""
        vo = self.data.setdefault("voice", {})
        if not vo.get("_v15"):
            # v0.15: 이전 기본값(0.3 / 0.5)을 그대로 쓰던 경우에만 새 기본값으로 (사용자가 바꾼 값은 유지)
            if vo.get("rvc_index_rate") in (0.3, None) and vo.get("rvc_protect") in (0.5, None):
                vo["rvc_index_rate"], vo["rvc_protect"] = 0.6, 0.33
            vo["_v15"] = 1
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                self.path.write_text(json.dumps(self.data, ensure_ascii=False, indent=2), encoding="utf-8")
            except OSError:
                pass
        if not vo.get("_v13"):
            # v0.13: 외부 음성 합성(Edge)은 이제 사용자가 허용해야 씀 — 이전 설정의 첫 엔진이 Edge 였어도 동의 전에는 보내지 않음
            if "edge" in (vo.get("tts_order") or []) and not vo.get("online_tts"):
                vnote = ("v0.13 부터 Edge 신경망 음성(인터넷)은 말할 문장이 마이크로소프트 서버로 전송되므로, 설정 > 음성 출력에서 "
                         "'외부(인터넷) 음성 합성 허용'을 켜야 사용합니다. 그 전에는 PC 안의 음성 엔진과 이미 만들어 둔 음성만 씁니다.")
            vo["_v13"] = 1
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                self.path.write_text(json.dumps(self.data, ensure_ascii=False, indent=2), encoding="utf-8")
            except OSError:
                pass
        ll = self.data.setdefault("llm", {})
        if ll.get("anthropic_model") in ("claude-sonnet-4-5", "claude-sonnet-4-5-20250929"):
            ll["anthropic_model"] = "claude-sonnet-5-5"          # v0.18.1 이전 기본값을 그대로 쓰던 경우만 최신 Sonnet 으로
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                self.path.write_text(json.dumps(self.data, ensure_ascii=False, indent=2), encoding="utf-8")
            except OSError:
                pass
        if self.data.get("ai", {}).get("_v") == 4:
            return vnote
        note = ""
        prov = self.data["llm"].get("provider", "none")
        if prov in ("openai", "anthropic"):
            note = (f"이전 버전에서 쓰던 외부 AI({prov}) 설정은 남아 있습니다. v0.4 부터는 기본이 내장 AI(LOCAL)이며, "
                    "외부 AI 를 쓰려면 설정 > 개인정보에서 외부 전송에 동의하고 모드를 바꿔 주세요.")
        elif prov == "ollama":
            note = "이전 버전의 Ollama 설정은 그대로 유지됩니다 (같은 PC 의 Ollama 는 LOCAL 모드에서도 사용)."
        self.data["ai"]["_v"] = 4
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(self.data, ensure_ascii=False, indent=2), encoding="utf-8")
        except OSError:
            pass
        return " ".join(x for x in (vnote, note) if x)

    def get(self, section, key=None):
        return self.data[section] if key is None else self.data[section].get(key)

    def update(self, patch: dict) -> dict:
        with self.lock:
            for sec, vals in patch.items():
                if sec in self.data and isinstance(vals, dict):
                    for k, v in vals.items():      # 한 단계 아래 딕셔너리(privacy.share 등)는 병합
                        if isinstance(v, dict) and isinstance(self.data[sec].get(k), dict):
                            self.data[sec][k] = {**self.data[sec][k], **v}
                        else:
                            self.data[sec][k] = v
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
