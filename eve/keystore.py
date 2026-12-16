"""API 키 안전 저장.

1순위: 운영체제 자격 증명 저장소 (Windows 자격 증명 관리자 / Ubuntu 키링) — keyring 라이브러리
2순위(키링을 못 쓰는 Ubuntu 등): 사용자 폴더 secrets.json, 본인만 읽을 수 있게 권한 제한(600)
환경변수(OPENAI_API_KEY, ANTHROPIC_API_KEY)가 있으면 그것을 먼저 씁니다.
키는 화면·로그·설정 파일(settings.json)에 저장하거나 표시하지 않습니다 (끝 4자리만 표시).
"""
from __future__ import annotations

import json
import os
import sys

from .paths import user_dir

SERVICE = "MobilityLab-EVE"


def _file():
    return user_dir() / "secrets.json"


def _keyring():
    try:
        import keyring
        kr = keyring.get_keyring()
        if "fail" in type(kr).__name__.lower() or "null" in type(kr).__name__.lower():
            return None
        return keyring
    except Exception:  # noqa: BLE001
        return None


def backend() -> str:
    kr = _keyring()
    if kr:
        return "Windows 자격 증명 관리자" if sys.platform.startswith("win") else "운영체제 키링"
    return "사용자 폴더 보호 파일 (본인 전용 권한)"


def set_secret(name: str, value: str):
    kr = _keyring()
    if kr:
        try:
            kr.set_password(SERVICE, name, value)
            return
        except Exception:  # noqa: BLE001
            pass
    data = _read_file()
    data[name] = value
    p = _file()
    p.write_text(json.dumps(data), encoding="utf-8")
    try:
        os.chmod(p, 0o600)
    except OSError:
        pass


def get_secret(name: str) -> str:
    env = {"openai": "OPENAI_API_KEY", "anthropic": "ANTHROPIC_API_KEY"}.get(name)
    if env and os.environ.get(env):
        return os.environ[env]
    kr = _keyring()
    if kr:
        try:
            v = kr.get_password(SERVICE, name)
            if v:
                return v
        except Exception:  # noqa: BLE001
            pass
    return _read_file().get(name, "")


def delete_secret(name: str):
    kr = _keyring()
    if kr:
        try:
            kr.delete_password(SERVICE, name)
        except Exception:  # noqa: BLE001
            pass
    data = _read_file()
    if name in data:
        del data[name]
        _file().write_text(json.dumps(data), encoding="utf-8")


def masked(name: str) -> str:
    v = get_secret(name)
    return f"저장됨 ····{v[-4:]}" if v else "없음"


def _read_file() -> dict:
    try:
        return json.loads(_file().read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {}
