"""AI 모델 관리 — 내려받기(이어받기·일시정지), 디스크 공간 확인, SHA-256 무결성 검사, 삭제, 업데이트 확인.

모델은 사용자 데이터 폴더/models/llm 에 저장되어 EVE 를 업데이트해도 유지됩니다.
설치 기록(installed.json)에 검증된 SHA-256 을 남기고, 카탈로그 값과 다르면 '업데이트 있음' 으로 표시합니다.
"""
from __future__ import annotations

import hashlib
import json
import logging
import shutil
import threading
import time
import zipfile
from pathlib import Path

from ..paths import user_dir
from . import catalog

log = logging.getLogger("eve.ai.models")
CHUNK = 1 << 20


def llm_dir() -> Path:
    p = user_dir() / "models" / "llm"
    p.mkdir(parents=True, exist_ok=True)
    return p


def runtime_dir() -> Path:
    p = user_dir() / "runtime"
    p.mkdir(parents=True, exist_ok=True)
    return p


def sha256_file(path: Path, progress=None, stop: threading.Event | None = None) -> str:
    h, done, total = hashlib.sha256(), 0, path.stat().st_size
    with open(path, "rb") as f:
        while True:
            if stop is not None and stop.is_set():
                raise InterruptedError
            b = f.read(CHUNK * 4)
            if not b:
                break
            h.update(b)
            done += len(b)
            if progress:
                progress(done, total)
    return h.hexdigest()


class Job:
    def __init__(self, kind: str, target: str, total: int):
        self.kind, self.target, self.total = kind, target, total
        self.done = 0
        self.phase = "대기"          # 대기 | 내려받는 중 | 일시정지 | 검증 중 | 압축 해제 | 완료 | 오류 | 취소
        self.error = ""
        self.speed = 0.0
        self.started = time.time()
        self.pause = threading.Event()
        self.cancel = threading.Event()
        self.thread: threading.Thread | None = None

    def to_dict(self):
        eta = (self.total - self.done) / self.speed if self.speed > 1 and self.total else None
        return {"kind": self.kind, "target": self.target, "phase": self.phase, "done": self.done, "total": self.total,
                "pct": round(100 * self.done / self.total, 1) if self.total else 0, "speed_mb_s": round(self.speed / 2**20, 2),
                "eta_s": round(eta) if eta else None, "error": self.error}


class ModelManager:
    def __init__(self, on_change=None):
        self.jobs: dict[str, Job] = {}
        self.on_change = on_change or (lambda: None)
        self._lock = threading.Lock()

    # ---------------- 설치 기록 ----------------
    @property
    def _db_path(self) -> Path:
        return llm_dir() / "installed.json"

    def _db(self) -> dict:
        try:
            return json.loads(self._db_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def _save_db(self, d: dict):
        tmp = self._db_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self._db_path)

    def path_of(self, mid: str) -> Path | None:
        rec = self._db().get(mid)
        if not rec:
            return None
        p = Path(rec["path"])
        return p if p.exists() else None

    def installed(self) -> dict:
        d = self._db()
        return {k: v for k, v in d.items() if Path(v["path"]).exists()}

    def listing(self) -> list[dict]:
        inst = self.installed()
        out = []
        for m in catalog.CATALOG:
            rec = inst.get(m["id"])
            job = self.jobs.get(m["id"])
            out.append({**{k: v for k, v in m.items()}, "installed": bool(rec),
                        "verified": bool(rec and rec.get("sha256") == m["sha256"]),
                        "update": bool(rec and rec.get("sha256") and rec["sha256"] != m["sha256"]),
                        "partial": (llm_dir() / (m["file"] + ".part")).exists() and not rec,
                        "job": job.to_dict() if job and job.phase not in ("완료",) else None})
        for k, v in inst.items():         # 사용자가 직접 등록한 GGUF
            if not catalog.get(k):
                out.append({"id": k, "name": v.get("name", k), "tier": "custom", "file": Path(v["path"]).name,
                            "size": v.get("size", 0), "size_gb": round(v.get("size", 0) / 2**30, 2),
                            "license": v.get("license", "사용자 확인 필요"), "commercial": None, "installed": True,
                            "verified": False, "update": False, "custom": True, "note": "직접 등록한 모델",
                            "korean": "-", "params": "-", "quant": "-", "job": None})
        return out

    # ---------------- 디스크 ----------------
    @staticmethod
    def disk_free() -> int:
        return shutil.disk_usage(llm_dir()).free

    # ---------------- 내려받기 ----------------
    def start(self, mid: str) -> dict:
        m = catalog.get(mid)
        if not m:
            return {"ok": False, "error": "알 수 없는 모델"}
        with self._lock:
            j = self.jobs.get(mid)
            if j and j.thread and j.thread.is_alive():
                j.pause.clear()
                return {"ok": True, "resumed": True}
            part = llm_dir() / (m["file"] + ".part")
            have = part.stat().st_size if part.exists() else 0
            need = m["size"] - have + 300 * 2**20
            if self.disk_free() < need:
                return {"ok": False, "error": f"디스크 공간 부족 — 약 {need / 2**30:.1f}GB 필요, "
                                              f"남은 공간 {self.disk_free() / 2**30:.1f}GB"}
            j = Job("model", mid, m["size"])
            j.done = have
            self.jobs[mid] = j
            j.thread = threading.Thread(target=self._run_model, args=(j, m), daemon=True, name=f"dl-{mid}")
            j.thread.start()
        return {"ok": True}

    def pause(self, key: str):
        j = self.jobs.get(key)
        if j:
            j.pause.set()
            j.phase = "일시정지"
            self.on_change()

    def resume(self, key: str):
        j = self.jobs.get(key)
        if j and j.thread and j.thread.is_alive():
            j.pause.clear()
            return {"ok": True}
        return self.start(key) if catalog.get(key) else self.start_pack(key)

    def cancel(self, key: str, discard: bool = True):
        j = self.jobs.get(key)
        if j:
            j.cancel.set()
            j.pause.clear()
        m = catalog.get(key)
        if discard and m:
            if j and j.thread:
                j.thread.join(timeout=5)
            (llm_dir() / (m["file"] + ".part")).unlink(missing_ok=True)
        self.jobs.pop(key, None)
        self.on_change()

    def _download(self, j: Job, url: str, part: Path, expect: int):
        import httpx
        have = part.stat().st_size if part.exists() else 0
        if expect and have > expect:
            part.unlink()
            have = 0
        j.done = have
        if expect and have == expect:
            return
        headers = {"Range": f"bytes={have}-"} if have else {}
        j.phase = "내려받는 중"
        self.on_change()
        last_t, last_n, last_note = time.time(), have, 0.0
        with httpx.Client(follow_redirects=True, timeout=httpx.Timeout(30, read=60)) as c:
            with c.stream("GET", url, headers=headers) as r:
                if r.status_code == 416:      # 이미 끝까지 받음
                    return
                r.raise_for_status()
                mode = "ab" if have and r.status_code == 206 else "wb"
                if mode == "wb":
                    j.done = 0
                with open(part, mode) as f:
                    for b in r.iter_bytes(CHUNK):
                        f.write(b)
                        j.done += len(b)
                        now = time.time()
                        if now - last_t >= 0.5:
                            j.speed = 0.6 * j.speed + 0.4 * (j.done - last_n) / (now - last_t) if j.speed else (j.done - last_n) / (now - last_t)
                            last_t, last_n = now, j.done
                        if now - last_note > 1.0:
                            last_note = now
                            self.on_change()
                        if j.cancel.is_set():
                            raise InterruptedError
                        if j.pause.is_set():
                            j.phase = "일시정지"
                            self.on_change()
                            raise _Paused
        if expect and part.stat().st_size != expect:
            raise IOError(f"크기 불일치 ({part.stat().st_size} / {expect})")

    def _run_model(self, j: Job, m: dict):
        part = llm_dir() / (m["file"] + ".part")
        final = llm_dir() / m["file"]
        try:
            while True:
                try:
                    self._download(j, m["url"], part, m["size"])
                    break
                except _Paused:
                    while j.pause.is_set() and not j.cancel.is_set():
                        time.sleep(0.3)
                    if j.cancel.is_set():
                        raise InterruptedError
                    j.phase = "내려받는 중"
                except (OSError, Exception) as e:  # noqa: BLE001  (네트워크 끊김 → 잠시 후 이어받기 3회)
                    if isinstance(e, InterruptedError):
                        raise
                    j.error = f"{type(e).__name__}: {e}"[:200]
                    j.retries = getattr(j, "retries", 0) + 1
                    if j.retries > 3:
                        raise
                    j.phase = f"연결 재시도 {j.retries}/3"
                    self.on_change()
                    time.sleep(4 * j.retries)
            j.phase, j.error = "검증 중", ""
            self.on_change()
            digest = sha256_file(part, lambda d, t: setattr(j, "done", d), j.cancel)
            if digest != m["sha256"]:
                part.unlink(missing_ok=True)
                raise IOError("무결성 검사 실패 (SHA-256 불일치) — 파일을 지웠습니다. 다시 내려받아 주세요.")
            part.replace(final)
            db = self._db()
            db[m["id"]] = {"path": str(final), "sha256": digest, "size": final.stat().st_size, "name": m["name"],
                           "license": m["license"], "installed_at": time.time(), "verified_at": time.time()}
            self._save_db(db)
            j.phase = "완료"
            j.done = j.total
            log.info("모델 설치 완료: %s", m["id"])
        except InterruptedError:
            j.phase = "취소"
        except Exception as e:  # noqa: BLE001
            j.phase, j.error = "오류", str(e)[:300]
            log.warning("모델 내려받기 실패 %s: %s", m["id"], e)
        finally:
            self.on_change()

    # ---------------- 검사·삭제·등록 ----------------
    def verify(self, mid: str) -> dict:
        db = self._db()
        rec = db.get(mid)
        if not rec or not Path(rec["path"]).exists():
            return {"ok": False, "error": "설치되어 있지 않음"}
        m = catalog.get(mid)
        digest = sha256_file(Path(rec["path"]))
        ok = (digest == m["sha256"]) if m else (digest == rec.get("sha256") if rec.get("sha256") else True)
        rec["verified_at"] = time.time()
        if not m and not rec.get("sha256"):
            rec["sha256"] = digest
        db[mid] = rec
        self._save_db(db)
        return {"ok": ok, "sha256": digest,
                "message": "정상 — 파일이 손상되지 않았습니다." if ok else "손상 또는 다른 파일 — 다시 내려받기를 권장합니다."}

    def delete(self, mid: str) -> dict:
        db = self._db()
        rec = db.pop(mid, None)
        m = catalog.get(mid)
        if rec and (m or str(Path(rec["path"]).parent) == str(llm_dir())):
            Path(rec["path"]).unlink(missing_ok=True)     # 직접 등록한 외부 파일은 지우지 않고 목록에서만 제외
        if m:
            (llm_dir() / (m["file"] + ".part")).unlink(missing_ok=True)
        self._save_db(db)
        self.jobs.pop(mid, None)
        return {"ok": True}

    def register(self, path: str, name: str = "") -> dict:
        p = Path(path.strip().strip('"'))
        if not p.exists() or p.suffix.lower() != ".gguf":
            return {"ok": False, "error": "GGUF 파일 경로를 확인해 주세요."}
        with open(p, "rb") as f:
            if f.read(4) != b"GGUF":
                return {"ok": False, "error": "GGUF 형식이 아닙니다."}
        mid = "custom-" + hashlib.sha1(str(p).encode()).hexdigest()[:8]
        db = self._db()
        db[mid] = {"path": str(p), "sha256": "", "size": p.stat().st_size, "name": name or p.stem,
                   "license": "사용자 확인 필요", "installed_at": time.time()}
        self._save_db(db)
        return {"ok": True, "id": mid}

    # ---------------- 가속 팩 (CUDA) ----------------
    def pack_ready(self, key: str) -> Path | None:
        d = runtime_dir() / key
        exe = next(d.rglob("llama-server*"), None) if d.exists() else None
        return exe if exe and (d / ".ok").exists() else None

    def start_pack(self, key: str) -> dict:
        p = catalog.RUNTIME_PACKS.get(key)
        if not p:
            return {"ok": False, "error": "알 수 없는 가속 팩"}
        total = sum(x["size"] for x in p["parts"])
        if self.disk_free() < total * 2.6:
            return {"ok": False, "error": f"디스크 공간 부족 — 약 {total * 2.6 / 2**30:.1f}GB 필요"}
        j = Job("pack", key, total)
        self.jobs[key] = j
        j.thread = threading.Thread(target=self._run_pack, args=(j, key, p), daemon=True, name=f"dl-{key}")
        j.thread.start()
        return {"ok": True}

    def _run_pack(self, j: Job, key: str, p: dict):
        d = runtime_dir() / key
        try:
            d.mkdir(parents=True, exist_ok=True)
            base = 0
            for part in p["parts"]:
                f = d / (part["url"].rsplit("/", 1)[-1] + ".part")
                sub = Job("pack", key, part["size"])
                sub.pause, sub.cancel = j.pause, j.cancel
                while True:
                    try:
                        self._download(sub, part["url"], f, part["size"])
                        break
                    except _Paused:
                        while j.pause.is_set() and not j.cancel.is_set():
                            time.sleep(0.3)
                        if j.cancel.is_set():
                            raise InterruptedError
                    finally:
                        j.done, j.speed, j.phase = base + sub.done, sub.speed, sub.phase
                base += part["size"]
            j.phase = "압축 해제"
            self.on_change()
            for part in p["parts"]:
                f = d / (part["url"].rsplit("/", 1)[-1] + ".part")
                with zipfile.ZipFile(f) as z:
                    bad = z.testzip()
                    if bad:
                        raise IOError(f"압축 파일 손상: {bad}")
                    for n in z.namelist():
                        if n.startswith("/") or ".." in Path(n).parts:
                            raise IOError("잘못된 압축 경로")
                    z.extractall(d)
                f.unlink()
            # cudart DLL 을 llama-server 폴더로 모음
            exe = next(d.rglob("llama-server*"), None)
            if not exe:
                raise IOError("llama-server 실행 파일이 없습니다")
            for dll in d.rglob("*.dll"):
                if dll.parent != exe.parent and not (exe.parent / dll.name).exists():
                    shutil.copy2(dll, exe.parent / dll.name)
            (d / ".ok").write_text(catalog.LLAMA_BUILD)
            j.phase, j.done = "완료", j.total
        except InterruptedError:
            j.phase = "취소"
        except Exception as e:  # noqa: BLE001
            j.phase, j.error = "오류", str(e)[:300]
        finally:
            self.on_change()

    def delete_pack(self, key: str):
        shutil.rmtree(runtime_dir() / key, ignore_errors=True)
        self.jobs.pop(key, None)
        return {"ok": True}

    def packs(self) -> list[dict]:
        import sys
        out = []
        for k, p in catalog.RUNTIME_PACKS.items():
            j = self.jobs.get(k)
            out.append({"id": k, **{x: p[x] for x in ("name", "license", "note")},
                        "size_gb": round(sum(x["size"] for x in p["parts"]) / 2**30, 2),
                        "supported": sys.platform.startswith("win") if p["os"] == "win" else True,
                        "installed": bool(self.pack_ready(k)), "job": j.to_dict() if j and j.phase != "완료" else None})
        return out


class _Paused(Exception):
    pass
