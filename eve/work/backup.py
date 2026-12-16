"""기억 백업·복원 — 기억(memory.db)·할 일·작업 기록·설정을 zip 하나로.

- API 키는 OS 키체인에 있으므로 백업에 들어가지 않음 (설정 파일에도 키는 없음)
- 복원 전에 현재 상태를 자동 백업 → 복원이 잘못되어도 되돌릴 수 있음
- 음성 모델(winter.pth 등)은 백업 대상이 아님 (용량·개인 모델 보호)
"""
from __future__ import annotations

import json
import shutil
import tempfile
import time
import zipfile
from pathlib import Path

FORMAT = "eve-backup-1"


def backup(eve, folder: Path, note: str = "") -> Path:
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    out = folder / f"EVE-backup-{time.strftime('%Y%m%d-%H%M%S')}.zip"
    n = 2
    while out.exists():
        out = folder / f"EVE-backup-{time.strftime('%Y%m%d-%H%M%S')}-{n}.zip"
        n += 1
    with tempfile.TemporaryDirectory() as td:
        db = Path(td) / "memory.db"
        eve.memory.backup_to(db)
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            z.write(db, "memory.db")
            z.writestr("settings.json", json.dumps(eve.settings.data, ensure_ascii=False, indent=1))
            jp = eve.work.store.path
            if jp.exists():
                z.write(jp, "jobs.json")
            from .. import __version__
            z.writestr("manifest.json", json.dumps({"format": FORMAT, "version": __version__, "t": time.time(), "note": note,
                                                    "memories": eve.memory.count(),
                                                    "todos": len(eve.work.todos.list(None))}, ensure_ascii=False))
    return out


def list_backups(folder: Path) -> list[dict]:
    out = []
    for p in sorted(Path(folder).glob("EVE-backup-*.zip"), reverse=True):
        try:
            with zipfile.ZipFile(p) as z:
                m = json.loads(z.read("manifest.json"))
            out.append({"name": p.name, "path": str(p), "size": p.stat().st_size, **m})
        except (OSError, KeyError, ValueError, zipfile.BadZipFile):
            continue
    return out


def restore(eve, path: Path, folder: Path, with_settings: bool = False) -> dict:
    path = Path(path)
    with zipfile.ZipFile(path) as z:
        m = json.loads(z.read("manifest.json"))
        if m.get("format") != FORMAT or "memory.db" not in z.namelist():
            raise ValueError("EVE 백업 파일 형식이 아닙니다")
    safety = backup(eve, folder, "복원 직전 자동 백업")
    with zipfile.ZipFile(path) as z:
        with tempfile.TemporaryDirectory() as td:
            z.extract("memory.db", td)
            eve.memory.restore_from(Path(td) / "memory.db")
            if "jobs.json" in z.namelist():
                z.extract("jobs.json", td)
                shutil.copy(Path(td) / "jobs.json", eve.work.store.path)
            if with_settings and "settings.json" in z.namelist():
                data = json.loads(z.read("settings.json"))
                data.pop("llm_keys", None)
                eve.settings.update(data)
    return {"restored": path.name, "safety_backup": safety.name, "memories": eve.memory.count(), "from_version": m.get("version")}


def prune(folder: Path, keep: int = 20):
    for p in sorted(Path(folder).glob("EVE-backup-*.zip"), reverse=True)[keep:]:
        try:
            p.unlink()
        except OSError:
            pass
