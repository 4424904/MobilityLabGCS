"""데이터 보호·비정상 종료 대응 (v0.10)

- 기억 DB 무결성 검사: 시작할 때 SQLite integrity_check. 손상이면 손상 파일을 따로 보관하고 가장 최근 백업에서 복원
- 실행 표시(running.flag): 시작할 때 만들고 정상 종료 때 지움 → 다음 시작 때 남아 있으면 '지난번에 비정상 종료됨'
- 하루 한 번 자동 백업 (최근 20개 보관) — 기억·할 일·작업 기록·설정 (API 키·음성 모델 제외)
"""
from __future__ import annotations

import json
import logging
import shutil
import sqlite3
import tempfile
import time
import zipfile
from pathlib import Path

log = logging.getLogger("eve.safety")


def check_memory_db(path: Path, backups: Path) -> dict:
    """→ {'ok': bool, 'restored': 백업 이름|None, 'moved': 손상 파일 경로|None}"""
    path = Path(path)
    if not path.exists():
        return {"ok": True, "restored": None, "moved": None}
    con = None
    try:
        con = sqlite3.connect(str(path))
        r = con.execute("PRAGMA quick_check").fetchone()
        con.close()
        con = None
        if r and r[0] == "ok":
            return {"ok": True, "restored": None, "moved": None}
        reason = str(r[0] if r else "알 수 없음")
    except sqlite3.DatabaseError as e:
        reason = str(e)
    finally:
        if con is not None:          # Windows: 열린 연결이 남아 있으면 파일을 옮길 수 없음
            con.close()
    bad = path.with_name(f"memory.corrupt-{time.strftime('%Y%m%d-%H%M%S')}.db")
    shutil.move(str(path), str(bad))
    for ext in ("-wal", "-shm"):
        p = Path(str(path) + ext)
        if p.exists():
            shutil.move(str(p), str(bad) + ext)
    log.error("기억 DB 손상(%s) → %s 로 보관", reason, bad.name)
    for z in sorted(Path(backups).glob("EVE-backup-*.zip"), reverse=True):
        try:
            with zipfile.ZipFile(z) as zf, tempfile.TemporaryDirectory() as td:
                zf.extract("memory.db", td)
                con = sqlite3.connect(str(Path(td) / "memory.db"))
                try:
                    ok = con.execute("PRAGMA quick_check").fetchone()[0] == "ok"
                finally:
                    con.close()
                if ok:
                    shutil.copy(Path(td) / "memory.db", path)
                    return {"ok": False, "restored": z.name, "moved": str(bad), "reason": reason}
        except Exception:  # noqa: BLE001
            continue
    return {"ok": False, "restored": None, "moved": str(bad), "reason": reason}


class RunFlag:
    def __init__(self, folder: Path):
        self.path = Path(folder) / "running.flag"

    def start(self) -> dict | None:
        """이전 실행이 정상 종료되지 않았으면 그 정보"""
        prev = None
        if self.path.exists():
            try:
                prev = json.loads(self.path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                prev = {"t": self.path.stat().st_mtime}
        try:
            self.path.write_text(json.dumps({"t": time.time()}), encoding="utf-8")
        except OSError:
            pass
        return prev

    def beat(self):
        try:
            self.path.write_text(json.dumps({"t": time.time(), "beat": True}), encoding="utf-8")
        except OSError:
            pass

    def clear(self):
        try:
            self.path.unlink()
        except OSError:
            pass


def daily_backup(eve, folder: Path) -> str | None:
    today = time.strftime("%Y-%m-%d")
    if eve.memory.meta_get("auto_backup_day") == today:
        return None
    from .backup import backup, prune
    p = backup(eve, folder, "하루 한 번 자동 백업")
    prune(folder)
    eve.memory.meta_set("auto_backup_day", today)
    return p.name
