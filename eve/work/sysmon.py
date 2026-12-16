"""PC 상태 인식 — CPU·GPU·RAM·저장공간·네트워크·실행 중인 프로그램, 이상 감지, 자연스러운 설명.

- 5초마다 가볍게 측정 (psutil). GPU 는 NVIDIA(nvidia-smi)가 있을 때만 사용률을 읽음, 그 밖에는 '확인 불가'로 표시
- 이상 감지: CPU 90% 이상 1분 지속, RAM 90% 이상, 저장공간 10% 미만 또는 5GB 미만, 네트워크 끊김, EVE 자신의 메모리 과다
- 현재 활성 창 제목: 사용자가 '화면 정보 읽기' 권한을 허용한 경우에만 (Windows: 시스템 API, Ubuntu: xdotool/xprop 이 있을 때)
- 화면 내용(이미지) 이해: 이번 버전 미지원 — 내장 AI 가 이미지를 볼 수 없음
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import threading
import time
from collections import deque

import psutil

MEETING_APPS = {"zoom.exe": "Zoom", "cpthost.exe": "Zoom 회의", "zoom": "Zoom", "teams.exe": "Teams", "ms-teams.exe": "Teams",
                "webex.exe": "Webex", "ciscocollabhost.exe": "Webex"}
MEETING_TITLES = ("zoom 회의", "zoom meeting", "microsoft teams", "| microsoft teams", "google meet", "meet -", "webex",
                  "회의 중", "프레젠테이션", "slide show", "슬라이드 쇼", "powerpoint 슬라이드 쇼")
NAMES = {"chrome.exe": "크롬", "msedge.exe": "엣지", "firefox.exe": "파이어폭스", "excel.exe": "엑셀", "winword.exe": "워드",
         "powerpnt.exe": "파워포인트", "hwp.exe": "한글", "code.exe": "VS Code", "qgroundcontrol.exe": "QGroundControl",
         "missionplanner.exe": "Mission Planner", "explorer.exe": "파일 탐색기", "notepad.exe": "메모장", "kakaotalk.exe": "카카오톡",
         "slack.exe": "슬랙", "outlook.exe": "아웃룩", "acrobat.exe": "아크로뱃", "acrord32.exe": "PDF 뷰어",
         "chrome": "크롬", "firefox": "파이어폭스", "code": "VS Code", "qgroundcontrol": "QGroundControl", "libreoffice": "리브레오피스",
         "soffice.bin": "리브레오피스", "nautilus": "파일 관리자", "gnome-terminal-server": "터미널", "thunderbird": "썬더버드"}


def _gpu() -> list[dict]:
    exe = shutil.which("nvidia-smi")
    if not exe:
        return []
    try:
        out = subprocess.run([exe, "--query-gpu=name,utilization.gpu,memory.used,memory.total,temperature.gpu",
                              "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=3,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
        g = []
        for line in out.strip().splitlines():
            n, u, mu, mt, t = [x.strip() for x in line.split(",")]
            g.append({"name": n, "util": float(u), "mem_used_gb": round(float(mu) / 1024, 1),
                      "mem_total_gb": round(float(mt) / 1024, 1), "temp": float(t)})
        return g
    except Exception:  # noqa: BLE001
        return []


def _mount_of(path: str) -> str:
    """경로가 들어 있는 디스크(드라이브·마운트 위치)"""
    if sys.platform.startswith("win"):
        return os.path.splitdrive(os.path.abspath(path))[0].upper() + "\\"
    p = os.path.realpath(path)
    while not os.path.ismount(p):
        p = os.path.dirname(p)
    return p


def _disk_label(mount: str) -> str:
    if sys.platform.startswith("win"):
        return f"{mount[0]} 드라이브"
    return "시스템 디스크" if mount == "/" else f"{mount} 디스크"


def active_window() -> dict | None:
    """현재 활성 창 {title, app}. 지원 안 되면 None (권한 확인은 호출하는 쪽에서)"""
    try:
        if sys.platform.startswith("win"):
            import ctypes
            from ctypes import wintypes
            u = ctypes.windll.user32
            h = u.GetForegroundWindow()
            n = u.GetWindowTextLengthW(h)
            buf = ctypes.create_unicode_buffer(n + 1)
            u.GetWindowTextW(h, buf, n + 1)
            pid = wintypes.DWORD()
            u.GetWindowThreadProcessId(h, ctypes.byref(pid))
            app = psutil.Process(pid.value).name() if pid.value else ""
            return {"title": buf.value, "app": NAMES.get(app.lower(), app)}
        if shutil.which("xdotool"):
            wid = subprocess.run(["xdotool", "getactivewindow"], capture_output=True, text=True, timeout=2).stdout.strip()
            title = subprocess.run(["xdotool", "getwindowname", wid], capture_output=True, text=True, timeout=2).stdout.strip()
            pid = subprocess.run(["xdotool", "getwindowpid", wid], capture_output=True, text=True, timeout=2).stdout.strip()
            app = psutil.Process(int(pid)).name() if pid.isdigit() else ""
            return {"title": title, "app": NAMES.get(app.lower(), app)}
    except Exception:  # noqa: BLE001
        return None
    return None


class SystemMonitor:
    def __init__(self, data_dir: str | None = None):
        self.data_dir = data_dir or os.path.expanduser("~")
        self.cur: dict = {}
        self.cpu_hist: deque = deque(maxlen=24)        # 5초 × 24 = 2분
        self.net_prev = None
        self.online = None
        self._online_t = 0.0
        self.lock = threading.Lock()
        self._stop = threading.Event()
        self.thread: threading.Thread | None = None
        psutil.cpu_percent(None)

    def start(self):
        if self.thread:
            return
        self.thread = threading.Thread(target=self._run, name="eve-sysmon", daemon=True)
        self.thread.start()

    def stop(self):
        self._stop.set()

    def _run(self):
        while not self._stop.is_set():
            try:
                self.sample()
            except Exception:  # noqa: BLE001
                pass
            self._stop.wait(5)

    def _check_online(self):
        from ..sysinfo import online
        self.online = online(60)

    def sample(self) -> dict:
        now = time.time()
        cpu = psutil.cpu_percent(None)
        self.cpu_hist.append((now, cpu))
        vm = psutil.virtual_memory()
        disks, seen = [], set()
        sysdrive = os.environ.get("SystemDrive", "C:") + "\\" if sys.platform.startswith("win") else os.path.abspath(os.sep)
        for path in (sysdrive, os.path.abspath(self.data_dir)):      # 시스템 디스크 먼저
            try:
                mount = _mount_of(path)
                if mount in seen:                                     # 같은 디스크면 한 번만
                    continue
                seen.add(mount)
                du = shutil.disk_usage(mount)
                disks.append({"path": mount, "label": _disk_label(mount), "total_gb": round(du.total / 2**30, 1),
                              "free_gb": round(du.free / 2**30, 1), "free_pct": round(du.free / du.total * 100, 1)})
            except OSError:
                pass
        io = psutil.net_io_counters()
        rate = None
        if self.net_prev:
            dt = max(0.5, now - self.net_prev[0])
            rate = {"down_kbps": round((io.bytes_recv - self.net_prev[1]) * 8 / 1000 / dt, 1),
                    "up_kbps": round((io.bytes_sent - self.net_prev[2]) * 8 / 1000 / dt, 1)}
        self.net_prev = (now, io.bytes_recv, io.bytes_sent)
        self._check_online()
        procs = []
        for p in psutil.process_iter(["name", "cpu_percent", "memory_info"]):
            try:
                mi = p.info["memory_info"]
                procs.append({"name": p.info["name"] or "?", "cpu": p.info["cpu_percent"] or 0.0,
                              "mem_mb": round(mi.rss / 2**20) if mi else 0})
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass
        me = psutil.Process(os.getpid())
        with self.lock:
            self.cur = {"t": now, "cpu": cpu, "cpu_count": psutil.cpu_count(), "ram_pct": vm.percent,
                        "ram_used_gb": round((vm.total - vm.available) / 2**30, 1), "ram_total_gb": round(vm.total / 2**30, 1),
                        "disks": disks, "net": rate, "online": self.online, "gpu": _gpu(), "procs": procs,
                        "eve_mem_mb": round(me.memory_info().rss / 2**20)}
        return self.cur

    # ---------- 해석 ----------
    def snapshot(self) -> dict:
        with self.lock:
            return dict(self.cur) if self.cur else self.sample()

    def programs(self, n: int = 12) -> list[dict]:
        """사용자 프로그램 위주 (같은 이름은 합침, 이름 순화)"""
        agg: dict[str, dict] = {}
        for p in self.snapshot().get("procs", []):
            k = p["name"].lower()
            a = agg.setdefault(k, {"name": NAMES.get(k, p["name"]), "cpu": 0.0, "mem_mb": 0, "n": 0, "known": k in NAMES})
            a["cpu"] += p["cpu"]; a["mem_mb"] += p["mem_mb"]; a["n"] += 1
        items = sorted(agg.values(), key=lambda x: (not x["known"], -x["mem_mb"]))
        return items[:n]

    def meeting(self, window: dict | None = None) -> str:
        """회의·발표 중인지 (프로그램/창 제목으로 추정). 해당하면 이유 문자열"""
        if window and window.get("title"):
            t = window["title"].lower()
            for k in MEETING_TITLES:
                if k in t:
                    return f"{window['title'][:30]} 창이 앞에 있음"
        names = {p["name"].lower() for p in self.snapshot().get("procs", [])}
        if "cpthost.exe" in names:
            return "Zoom 회의 진행 중"
        return ""

    def anomalies(self) -> list[dict]:
        s = self.snapshot()
        out = []
        hist = [c for t, c in self.cpu_hist if time.time() - t <= 65]
        if len(hist) >= 10 and min(hist) >= 90:
            top = sorted(s.get("procs", []), key=lambda p: -p["cpu"])[:1]
            out.append({"key": "cpu", "level": "caution", "text": "CPU 사용률이 1분 넘게 90% 이상이에요" +
                        (f". {NAMES.get(top[0]['name'].lower(), top[0]['name'])}이(가) 가장 많이 쓰고 있어요" if top else "")})
        if s.get("ram_pct", 0) >= 90:
            top = sorted(s.get("procs", []), key=lambda p: -p["mem_mb"])[:1]
            out.append({"key": "ram", "level": "caution", "text": f"메모리가 {s['ram_pct']:.0f}% 차 있어요" +
                        (f". {NAMES.get(top[0]['name'].lower(), top[0]['name'])}이(가) {top[0]['mem_mb'] / 1024:.1f}GB를 쓰고 있어요" if top else "")})
        for d in s.get("disks", []):
            if d["free_pct"] < 10 or d["free_gb"] < 5:
                out.append({"key": f"disk:{d['path']}", "level": "caution",
                            "text": f"{d.get('label', d['path'])} 저장공간이 {d['free_gb']:.0f}GB({d['free_pct']:.0f}%)밖에 안 남았어요"})
        if s.get("online") is False:
            out.append({"key": "net", "level": "info", "text": "인터넷 연결이 끊긴 것 같아요. 외부 AI 와 업데이트를 쓸 수 없어요"})
        if s.get("eve_mem_mb", 0) > 6000:
            out.append({"key": "evemem", "level": "info", "text": f"제가 메모리를 {s['eve_mem_mb'] / 1024:.1f}GB 쓰고 있어요"})
        return out

    def describe(self, detail: bool = False) -> str:
        """수치 나열이 아닌 말로"""
        s = self.snapshot()
        cpu, ram = s.get("cpu", 0), s.get("ram_pct", 0)
        load = "여유로워요" if cpu < 35 and ram < 70 else ("조금 바빠요" if cpu < 75 and ram < 85 else "꽤 무거워요")
        parts = [f"PC는 지금 {load}. CPU {cpu:.0f}%, 메모리 {s.get('ram_used_gb')}GB / {s.get('ram_total_gb')}GB 사용 중이에요"]
        if s.get("gpu"):
            g = s["gpu"][0]
            parts.append(f"그래픽 카드 {g['name']}은 {g['util']:.0f}% 쓰고 있고 온도 {g['temp']:.0f}도예요")
        low = [d for d in s.get("disks", []) if d["free_pct"] < 15]
        if low:
            parts.append(", ".join(f"{d.get('label', d['path'])} 여유 공간이 {d['free_gb']:.0f}GB" for d in low) + "로 넉넉하지 않아요")
        elif detail and s.get("disks"):
            d = s["disks"][0]
            parts.append(f"저장공간은 {d.get('label', d['path'])}에 {d['free_gb']:.0f}GB 남아 있어요")
        if s.get("online") is False:
            parts.append("인터넷은 연결이 안 되는 것 같아요")
        elif detail and s.get("net"):
            parts.append(f"네트워크는 내려받기 {s['net']['down_kbps'] / 1000:.1f}Mbps 정도 쓰는 중이에요")
        heavy = [p for p in self.programs(30) if p["known"]][:4]
        if heavy:
            parts.append("열려 있는 주요 프로그램은 " + ", ".join(p["name"] for p in heavy) + "예요")
        an = self.anomalies()
        if an:
            parts.append("눈여겨볼 점은 " + "; ".join(a["text"] for a in an[:2]))
        return ". ".join(parts) + "."
