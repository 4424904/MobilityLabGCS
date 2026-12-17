"""EVE 데스크톱 실행기 — 실행 파일 하나로 엔진 + 전용 창을 함께 띄우고, 창을 닫으면 모두 종료.

- 창: pywebview (Windows: Edge WebView2 / Ubuntu: Qt WebEngine). 웹브라우저가 아닌 독립 프로그램 창.
- pywebview 를 쓸 수 없으면 Edge/Chrome 앱 모드 창으로 대체 (이때는 콘솔에서 Ctrl+C 로 종료).
- 이미 실행 중이면 새 엔진을 띄우지 않고 기존 엔진에 창만 연결.
"""
from __future__ import annotations

import json
import logging
import os
import sys
import threading
import time
import urllib.request
from pathlib import Path

from . import APP_NAME, __version__
from .paths import log_dir

log = logging.getLogger("eve.desktop")


def _running(url: str) -> bool:
    try:
        with urllib.request.urlopen(url + "api/status", timeout=1.5) as r:
            return json.loads(r.read()).get("app") == APP_NAME
    except Exception:  # noqa: BLE001
        return False


def _icon() -> str | None:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    for p in (base / "eve" / "web" / "eve.png", Path(__file__).resolve().parent / "web" / "eve.png"):
        if p.exists():
            return str(p)
    return None


def run(cfg, no_window: bool = False) -> int:
    import uvicorn

    from .server.app import create_app

    host, port = cfg["server"]["host"], int(cfg["server"]["port"])
    url = f"http://{'127.0.0.1' if host in ('0.0.0.0', '') else host}:{port}/"
    if _running(url):
        log.info("이미 실행 중인 EVE 엔진에 연결합니다")
        if not no_window:
            _window(url, None)
        return 0

    server = uvicorn.Server(uvicorn.Config(create_app(cfg), host=host, port=port, log_level="warning",
                                           log_config=None))
    th = threading.Thread(target=server.run, name="eve-engine", daemon=True)
    th.start()
    t0 = time.time()
    while not server.started and th.is_alive() and time.time() - t0 < 60:
        time.sleep(0.1)
    if not server.started:
        log.error("엔진 시작 실패 (포트 %s 사용 중일 수 있음)", port)
        _fatal(f"EVE 엔진을 시작하지 못했습니다.\n포트 {port} 를 다른 프로그램이 쓰고 있는지 확인하세요.\n로그: {log_dir()}")
        return 1
    # v0.11: 엔진이 별도 스레드라 uvicorn 이 종료 신호를 못 받음 → 주 스레드에서 받아 정상 종료 절차(대화 요약·실행 표시 정리)를 거치게 함
    import signal
    stop = threading.Event()

    def _sig(*_):
        stop.set()
    for sg in (getattr(signal, "SIGTERM", None), getattr(signal, "SIGINT", None), getattr(signal, "SIGBREAK", None)):
        if sg is not None:
            try:
                signal.signal(sg, _sig)
            except (ValueError, OSError):
                pass
    if no_window:
        try:
            while th.is_alive() and not stop.is_set():
                time.sleep(0.5)
        except KeyboardInterrupt:
            pass
    else:
        _window(url, server)
    server.should_exit = True
    th.join(timeout=20)                     # 종료 때 대화 요약(최대 10초)을 기다림
    return 0


def _window(url: str, server) -> None:
    if sys.platform.startswith("linux"):
        # Qt 웹 엔진: GPU 가 차단 목록에 있어도 3D 아바타(WebGL)에 GPU 사용
        os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--ignore-gpu-blocklist --enable-gpu-rasterization")
    try:
        import webview
        w = webview.create_window(f"{APP_NAME}  v{__version__}", url, width=1600, height=940, min_size=(1180, 720),
                                  background_color="#04070D", text_select=True)

        def on_closing():
            # 아바타 홀로그램 소멸 연출을 보여 준 뒤 닫음 (최대 1.6초)
            try:
                w.evaluate_js("window.eveShutdown && window.eveShutdown()")
                time.sleep(1.4)
            except Exception:  # noqa: BLE001
                pass
            return True
        try:
            w.events.closing += on_closing
        except Exception:  # noqa: BLE001
            pass
        kw = {"icon": _icon()} if sys.platform.startswith("linux") and _icon() else {}
        webview.start(gui="qt" if sys.platform.startswith("linux") else None, **kw)
        return
    except Exception as e:  # noqa: BLE001
        log.warning("전용 창(pywebview) 사용 불가 → 앱 모드 브라우저 창으로 대체: %s", e)
    from .__main__ import open_window
    open_window(url)
    if server is not None:
        try:
            while not server.should_exit:
                time.sleep(0.5)
        except KeyboardInterrupt:
            pass


def _fatal(msg: str) -> None:
    try:
        if sys.platform.startswith("win"):
            import ctypes
            ctypes.windll.user32.MessageBoxW(0, msg, APP_NAME, 0x10)
            return
    except Exception:  # noqa: BLE001
        pass
    print(msg, file=sys.stderr)
