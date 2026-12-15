"""경로 모음.

- 프로그램 폴더 (app_root): 실행 파일·기본 설정·내장 모델. 업데이트 시 덮어써짐.
- 사용자 폴더 (user_dir): 사용자 설정, 대화 기록, 음성 캐시, 사용자가 추가한 음성 모델, 로그.
  업데이트·재설치해도 유지됩니다.
    Windows : %APPDATA%\\MobilityLab\\EVE
    Ubuntu  : ~/.local/share/mobilitylab-eve
"""
from __future__ import annotations

import os
import sys
from pathlib import Path


def app_root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def user_dir() -> Path:
    env = os.environ.get("EVE_USER_DIR")
    if env:
        p = Path(env)
    elif (app_root() / "portable.flag").exists():      # 포터블판: 실행 폴더 안에 저장
        p = app_root() / "userdata"
    elif sys.platform.startswith("win"):
        p = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming")) / "MobilityLab" / "EVE"
    else:
        p = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "mobilitylab-eve"
    p.mkdir(parents=True, exist_ok=True)
    return p


def models_dir() -> Path:
    """내장 모델 폴더: whisper-small/, rvcbase/(hubert_base/, rmvpe.pt)"""
    env = os.environ.get("EVE_MODELS")
    return Path(env) if env else app_root() / "models"


def voices_dir() -> Path:
    """사용자 RVC 음성 모델 (.pth/.index) — 배포본에 포함하지 않음"""
    p = user_dir() / "voices"
    p.mkdir(parents=True, exist_ok=True)
    return p


def cache_dir() -> Path:
    p = user_dir() / "voice_cache"
    p.mkdir(parents=True, exist_ok=True)
    return p


def log_dir() -> Path:
    p = user_dir() / "logs"
    p.mkdir(parents=True, exist_ok=True)
    return p
