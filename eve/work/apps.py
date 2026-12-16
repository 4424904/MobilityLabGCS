"""프로그램 실행 — 정해진 목록만 (기본 목록 + 설정 > 업무에서 사용자가 등록한 프로그램).

- 실행은 셸을 거치지 않고(shell=False) 실행 파일 경로로만. 명령 문자열·인자 조합을 대화로 받지 않음
- 관리자 권한(runas·sudo)으로 실행하지 않음
- 파일 열기는 허용된 업무 폴더 안의 파일만 기본 프로그램으로 열기
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import webbrowser

WIN = sys.platform.startswith("win")
# 이름(말하는 방식) → 후보 실행 파일. Windows 는 App Paths(ShellExecute)로도 찾음
BUILTIN = {
    "메모장": (["notepad.exe"], ["gnome-text-editor", "gedit", "mousepad", "kate", "xed"]),
    "계산기": (["calc.exe"], ["gnome-calculator", "kcalc", "galculator"]),
    "파일 탐색기": (["explorer.exe"], ["nautilus", "nemo", "thunar", "dolphin", "pcmanfm"]),
    "엑셀": (["excel.exe"], ["libreoffice --calc"]),
    "워드": (["winword.exe"], ["libreoffice --writer"]),
    "파워포인트": (["powerpnt.exe"], ["libreoffice --impress"]),
    "한글": (["hwp.exe"], []),
    "크롬": (["chrome.exe"], ["google-chrome", "chromium", "chromium-browser"]),
    "엣지": (["msedge.exe"], ["microsoft-edge"]),
    "QGroundControl": (["QGroundControl.exe"], ["QGroundControl.AppImage", "qgroundcontrol"]),
    "Mission Planner": (["MissionPlanner.exe"], []),
    "VS Code": (["code.exe", "Code.exe"], ["code"]),
}
ALIASES = {"노트패드": "메모장", "notepad": "메모장", "계산": "계산기", "탐색기": "파일 탐색기", "파일관리자": "파일 탐색기",
           "파일 관리자": "파일 탐색기", "excel": "엑셀", "word": "워드", "ppt": "파워포인트", "피피티": "파워포인트",
           "한컴": "한글", "한글 프로그램": "한글", "chrome": "크롬", "브라우저": "크롬", "edge": "엣지", "qgc": "QGroundControl",
           "큐지씨": "QGroundControl", "미션플래너": "Mission Planner", "vscode": "VS Code", "비주얼 스튜디오 코드": "VS Code"}
BLOCKED = ("cmd", "powershell", "pwsh", "bash", "sh", "terminal", "regedit", "터미널", "명령 프롬프트", "레지스트리")


class Apps:
    def __init__(self, settings):
        self.settings = settings
        self._cache: tuple[float, dict] = (0.0, {})

    def registry(self) -> dict[str, dict]:
        import time
        t, base = self._cache
        if time.time() - t > 300 or not base:        # 설치 프로그램 찾기는 5분마다만 (Program Files 탐색 비용)
            base = {}
            for name, (w, l) in BUILTIN.items():
                exe = self._find(w if WIN else l)
                base[name] = {"name": name, "path": exe, "builtin": True, "available": bool(exe)}
            self._cache = (time.time(), base)
        out = dict(base)
        for a in (self.settings.get("work") or {}).get("apps", []):
            if a.get("name") and a.get("path"):
                out[a["name"]] = {"name": a["name"], "path": a["path"], "builtin": False, "available": os.path.exists(a["path"])}
        return out

    @staticmethod
    def _find(cands: list[str]) -> str | None:
        for c in cands:
            first = c.split()[0]
            p = shutil.which(first)
            if p:
                return p + c[len(first):]
            if WIN:
                for base in (os.environ.get("ProgramFiles", ""), os.environ.get("ProgramFiles(x86)", ""),
                             os.environ.get("LOCALAPPDATA", "") + r"\Programs"):
                    for root, _dirs, files in _shallow(base, first):
                        return os.path.join(root, first)
                if first.lower() in ("excel.exe", "winword.exe", "powerpnt.exe", "chrome.exe", "msedge.exe", "hwp.exe"):
                    return "shell:" + first           # App Paths 등록 프로그램 → ShellExecute 로 실행
        return None

    def match(self, text: str) -> str | None:
        low = text.lower()
        if any(b in low for b in BLOCKED):
            return None
        reg = self.registry()
        names = sorted(list(reg) + list(ALIASES), key=len, reverse=True)
        for n in names:
            if n.lower() in low:
                return ALIASES.get(n, n)
        return None

    def launch(self, name: str) -> str:
        reg = self.registry()
        a = reg.get(name)
        if not a:
            raise ValueError(f"'{name}'은(는) 실행 목록에 없어요. 설정 > 업무에서 프로그램을 등록할 수 있어요.")
        if not a["path"]:
            raise FileNotFoundError(f"이 PC에서 {name}을(를) 찾지 못했어요.")
        path = a["path"]
        if WIN and path.startswith("shell:"):
            os.startfile(path[6:])  # type: ignore[attr-defined]  # noqa: S606 — App Paths 이름만, 인자 없음
        else:
            argv = path.split(" --", 1)
            cmd = [argv[0]] + (["--" + argv[1]] if len(argv) > 1 else [])
            subprocess.Popen(cmd, shell=False, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             start_new_session=not WIN, creationflags=getattr(subprocess, "DETACHED_PROCESS", 0) if WIN else 0)
        return f"{name}을(를) 열었어요."

    @staticmethod
    def open_path(path: str) -> str:
        """이미 허용 폴더 검사를 통과한 파일·폴더를 기본 프로그램으로 열기"""
        if WIN:
            os.startfile(path)  # type: ignore[attr-defined]  # noqa: S606
        elif shutil.which("xdg-open"):
            subprocess.Popen(["xdg-open", path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        else:
            raise FileNotFoundError("파일을 열 프로그램(xdg-open)을 찾지 못했어요")
        return f"{os.path.basename(path)}을(를) 열었어요."

    @staticmethod
    def open_url(url: str) -> str:
        if not url.startswith(("http://", "https://")):
            raise ValueError("http 또는 https 주소만 열 수 있어요")
        webbrowser.open(url)
        return "브라우저로 열었어요."


def _shallow(base: str, exe: str):
    """Program Files 아래 2단계까지만 찾기 (느려지지 않게)"""
    if not base or not os.path.isdir(base):
        return
    try:
        for d1 in os.scandir(base):
            if not d1.is_dir():
                continue
            if os.path.exists(os.path.join(d1.path, exe)):
                yield d1.path, None, None
            try:
                for d2 in os.scandir(d1.path):
                    if d2.is_dir() and os.path.exists(os.path.join(d2.path, exe)):
                        yield d2.path, None, None
            except OSError:
                continue
    except OSError:
        return
