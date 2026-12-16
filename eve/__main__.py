"""MOBILITY LAB EVE 실행 진입점.

    python -m eve                       # 기본 설정(config/eve.yaml)으로 실행, EVE 창 열기
    python -m eve --no-window           # 엔진만 실행 (GCS 패널 연동 시)
    python -m eve --source mavlink      # MAVLink 수신 전용 모드
    python -m eve --scenario low_battery
"""
from __future__ import annotations

import argparse
import logging
import os
import shutil
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path

from . import APP_NAME, SLOGAN, __version__
from .config import load_config
from .paths import app_root


def _find_app_browser() -> str | None:
    cands = []
    if sys.platform.startswith("win"):
        for base in (os.environ.get("PROGRAMFILES(X86)", ""), os.environ.get("PROGRAMFILES", ""),
                     os.environ.get("LOCALAPPDATA", "")):
            cands += [Path(base) / "Microsoft/Edge/Application/msedge.exe",
                      Path(base) / "Google/Chrome/Application/chrome.exe"]
        cands = [str(c) for c in cands if c.exists()]
    else:
        cands = [shutil.which(n) for n in ("google-chrome", "chromium", "chromium-browser", "microsoft-edge")]
    return next((c for c in cands if c), None)


def open_window(url: str) -> None:
    """Edge/Chrome '앱 모드'(주소창 없는 창)로 열고, 없으면 기본 브라우저로 엽니다."""
    exe = _find_app_browser()
    if exe:
        prof = app_root() / "data" / "window-profile"
        prof.mkdir(parents=True, exist_ok=True)
        try:
            subprocess.Popen([exe, f"--app={url}", f"--user-data-dir={prof}", "--window-size=1600,940",
                              "--autoplay-policy=no-user-gesture-required", "--no-first-run"],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return
        except OSError:
            pass
    webbrowser.open(url)


def _setup_logging():
    from .paths import log_dir
    handlers = [logging.FileHandler(log_dir() / "eve.log", encoding="utf-8")]

    class _Redact(logging.Filter):
        """로그에 API 키가 남지 않게 (httpx 요청 로그·예외 메시지 포함)"""
        def filter(self, rec):
            try:
                from .keystore import redact_secrets
                msg = rec.getMessage()
                red = redact_secrets(msg)
                if red != msg:
                    rec.msg, rec.args = red, ()
            except Exception:  # noqa: BLE001
                pass
            return True
    if sys.stderr is not None:
        handlers.append(logging.StreamHandler())
    else:  # 창 전용 실행 파일(콘솔 없음): 출력이 사라지지 않게 로그 파일로
        f = open(log_dir() / "console.log", "a", encoding="utf-8", buffering=1)
        sys.stdout = sys.stderr = f
    for h in handlers:
        h.addFilter(_Redact())
    logging.getLogger("httpx").setLevel(logging.WARNING)     # 요청 URL·헤더 로그 줄이기
    logging.basicConfig(level=logging.INFO, handlers=handlers,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if "--rvc-worker" in argv:                     # 설치판: EVE.exe --rvc-worker (음색 변환 작업자)
        from .voice.rvc_worker import main as worker
        return worker()
    ap = argparse.ArgumentParser(prog="eve", description=f"{APP_NAME} v{__version__}")
    ap.add_argument("--config", help="설정 파일 경로 (기본: config/eve.yaml)")
    ap.add_argument("--host")
    ap.add_argument("--port", type=int)
    ap.add_argument("--no-window", action="store_true", help="EVE 창을 열지 않음 (엔진만 실행)")
    ap.add_argument("--source", choices=["sim", "mavlink", "gcs"], help="텔레메트리 소스")
    ap.add_argument("--scenario", help="시험 모드 시나리오")
    ap.add_argument("--mavlink-url", help="예) udpin:0.0.0.0:14551")
    ap.add_argument("--version", action="store_true")
    ap.add_argument("--browser", action="store_true", help="전용 창 대신 Edge/Chrome 앱 창 사용")
    a = ap.parse_args(argv)
    if a.version:
        print(f"{APP_NAME} {__version__}")
        return 0

    _setup_logging()
    cfg = load_config(a.config)
    if a.host:
        cfg["server"]["host"] = a.host
    if a.port:
        cfg["server"]["port"] = a.port
    if a.source:
        cfg["telemetry"]["source"] = a.source
    if a.scenario:
        cfg["telemetry"]["sim"]["scenario"] = a.scenario
    if a.mavlink_url:
        cfg["telemetry"]["mavlink"]["url"] = a.mavlink_url

    host, port = cfg["server"]["host"], int(cfg["server"]["port"])
    url = f"http://{'127.0.0.1' if host in ('0.0.0.0', '') else host}:{port}/"
    logging.getLogger("eve").info("%s v%s — %s | %s | 설정 %s | 기체 제어 권한 없음", APP_NAME, __version__, SLOGAN,
                                  url, cfg.path)
    no_window = a.no_window or not cfg["server"].get("open_window", True)
    if a.browser and not no_window:
        import uvicorn

        from .server.app import create_app
        threading.Thread(target=lambda: (time.sleep(1.5), open_window(url)), daemon=True).start()
        uvicorn.run(create_app(cfg), host=host, port=port, log_level="warning")
        return 0
    from .desktop import run
    return run(cfg, no_window=no_window)


if __name__ == "__main__":
    sys.exit(main())
