"""EVE 엔진 (독립 프로세스) v0.4.

- v0.4: 내장 AI 엔진(llama.cpp)을 EVE 가 직접 실행·종료하고, AI 답을 스트리밍으로 받아 문장 단위로 바로 말합니다.

- 관제 엔진(텔레메트리·규칙·능동 안내)은 0.5초 주기로 독립 실행되며 음성·AI 오류와 분리되어 있습니다.
- 음성 출력·마이크 입력은 엔진이 직접 처리합니다 (창은 표시만 담당).
- 기체로 명령을 보내는 API 는 없습니다. 조회·분석·안내·대화만 제공합니다.
"""
from __future__ import annotations

import asyncio
import io
import json
import logging
import re
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from .. import APP_FULL, APP_NAME, SLOGAN, __version__
from ..audio.io import AudioOut, MicListener, list_devices
from ..config import Config, resource_dir
from ..dialog.brain import Brain, Reply
from ..events import EventMonitor
from ..keystore import backend as key_backend, delete_secret, masked, redact_secrets, set_secret
from ..memory import KINDS, MemoryStore
from ..permissions import PermissionManager
from ..persona import Phrases
from ..proactive import Proactive
from ..situation import SituationTracker
from ..ai import hardware
from ..avatar import AVATAR_API_VERSION, EMOTIONS, STATE_EMOTION, VISEMES, utterance as avatar_utterance
from ..voice.pronounce import EMPHASIS, beat_before_next, first_chunks, pause_after, rate_for_chunk, speech_chunks
from ..ai.catalog import CATALOG
from ..ai.engine import FastEngine, LocalEngine
from ..ai.models import ModelManager
from ..ai.router import AIRouter
from ..audio.dsp import agc
from ..paths import user_dir, voices_dir
from ..rules.engine import RuleEngine, fmt
from ..settings import Settings
from ..telemetry.hub import TelemetryHub
from ..telemetry.model import LIVE
from ..telemetry.simulator import SCENARIOS, SimulatedSource
from ..voice.manager import VoiceManager, split_sentences
from ..work.manager import WorkManager
from ..gcs import FlightRecorder, HubLink, fleet_text, preflight, preflight_text

log = logging.getLogger("eve")

GCS_FIELDS = {"armed", "mode", "lat", "lon", "alt_m", "groundspeed", "climb", "heading", "roll", "pitch",
              "battery_pct", "battery_v", "gps_fix", "satellites", "hdop", "link_pct", "wind_ms", "wind_dir",
              "home_lat", "home_lon", "status_text", "name", "ekf_ok"}
WAKE_RE = re.compile(r"^\s*(이브\s*야|이브야|이브|에브|이부야|이보야|eve)[\s,.!?~]*", re.IGNORECASE)


FIRST_CUT = re.compile(r"(,\s|(?:고|며|서|는데|지만|으면|니까)\s)")
ACK_ONLY = re.compile(r"^(응+|어+|네+|예|그래|그렇구나|그렇군|맞아|오케이|음+|아하|좋아|알았어|그치)[\s.!?~]*$")
STOP_ONLY = re.compile(r"^(그만|잠깐|멈춰|스톱|됐어|조용|쉿|이제\s*됐어)[\s.!?~]*(해)?[\s.!?~]*$")


def _unspoken_tail(streamed: str, full: str) -> str:
    """스트리밍으로 나간 글자 뒤에 덧붙은 부분 (공백 무시 비교). 앞부분이 다르면 빈 문자열"""
    st = re.sub(r"\s+", "", streamed)
    k = 0
    for i, ch in enumerate(full):
        if k >= len(st):
            return full[i:].strip()
        if ch.isspace():
            continue
        if ch != st[k]:
            return ""
        k += 1
    return ""


class SentenceSplitter:
    """스트리밍 글자 → 완성된 문장. 첫 문장은 쉼표에서도 끊어 첫 소리를 빨리 냅니다."""
    END = re.compile(r"(?<!\d)([.!?…。]+|다\.|요\.)(?=\s)|[\n]+")

    def __init__(self):
        self.buf = ""
        self.count = 0

    def feed(self, piece: str) -> list[str]:
        self.buf += piece
        out = []
        while True:
            m = self.END.search(self.buf)
            cut = m.end() if m else -1
            if cut < 0 and self.count == 0 and len(self.buf) > 18:
                # 첫 마디는 쉼표·연결 어미에서 바로 끊어 말하기 시작 (첫 소리까지 시간 단축)
                m2 = None
                for m2 in FIRST_CUT.finditer(self.buf):
                    if m2.end() >= 10:
                        break
                cut = m2.end() if m2 and m2.end() >= 10 else -1
            if cut < 0:
                break
            sent, rest = self.buf[:cut].strip(), self.buf[cut:]
            if len(sent) < 4 and rest.strip():      # 너무 짧으면 다음 문장과 합침
                m2 = self.END.search(rest)
                if not m2:
                    break
                sent, rest = (sent + " " + rest[:m2.end()].strip()).strip(), rest[m2.end():]
            self.buf = rest
            if sent:
                out.append(sent)
                self.count += 1
        return out

    def flush(self) -> list[str]:
        rest, self.buf = self.buf.strip(), ""
        return split_sentences(rest) if rest else []


class EVE:
    def __init__(self, cfg: Config, settings: Settings | None = None):
        self.cfg = cfg
        self.settings = settings or Settings()
        tcfg = cfg["telemetry"]
        self.hub = TelemetryHub(stale_after_s=float(tcfg.get("stale_after_s", 3.0)))
        self.sim = self.source = None
        kind = tcfg.get("source", "sim")
        if kind == "sim":
            s = tcfg.get("sim", {})
            sc0 = (self.settings.get("sim") or {}).get("scenario") or s.get("scenario", "ground")
            if sc0 not in SCENARIOS:
                sc0 = "ground"
            self.sim = self.source = SimulatedSource(self.hub, sc0, s.get("vehicles", 2),
                                                     tuple(s.get("home", (37.2005, 126.8210))))
        elif kind == "mavlink":
            from ..telemetry.mavlink_source import MavlinkSource
            self.source = MavlinkSource(self.hub, tcfg.get("mavlink", {}).get("url", "udpin:0.0.0.0:14551"))
        else:
            self.hub.source_kind, self.hub.source_detail = "gcs", "GCS 연동 대기 (데이터 수신 시 LIVE)"
        self.rules = RuleEngine.from_file(cfg.resolve(cfg["rules"]["file"]))
        from ..limits import Limits
        self.limits = Limits(self.settings)                     # v0.11 기체별 운용 한계
        self.rules.limits_for = self.limits.for_vehicle
        self.voice = VoiceManager(self.settings)
        # v0.10 데이터 보호: 기억 DB 무결성 검사(손상 시 최근 백업에서 복원) · 비정상 종료 감지
        from ..work.safety import RunFlag, check_memory_db
        self.db_check = check_memory_db(user_dir() / "memory.db", user_dir() / "backups")
        self.runflag = RunFlag(user_dir())
        self.prev_crash = self.runflag.start()
        self.memory = MemoryStore(user_dir() / "memory.db")
        self.situation = SituationTracker()
        self.perms = PermissionManager(self.settings, user_dir() / "audit.jsonl")
        self.perms.listeners.append(lambda ev, data: self._threadsafe(self.broadcast, {"type": "approvals", "data": data}))
        self.models = ModelManager(on_change=lambda: self._threadsafe(self._push_ai))
        self.engine = LocalEngine(self.settings, self.models, on_change=lambda: self._threadsafe(self._push_ai))
        self.fast_engine = FastEngine(self.settings, self.models, on_change=lambda: self._threadsafe(self._push_ai))
        self.ai = AIRouter(self, self.engine, self.fast_engine)
        self.work = WorkManager(self, user_dir() / "work")          # v0.8 업무 수행
        self.gcs = HubLink(self.hub)                                  # v0.8 GCS 연동 기반 (읽기 전용)
        self.flights = FlightRecorder()
        self.brain = Brain(self, self.ai)
        self.proactive = Proactive(self)
        self.events = EventMonitor(self._event_announce)
        self.last_flight_brief = ""
        self.clients: set[WebSocket] = set()
        self.avatar_clients: set[WebSocket] = set()
        self.audio_blobs: dict[str, tuple[bytes, str, float]] = {}
        self.state = "idle"
        self.alerts: list = []
        self.last_spoken: dict[str, float] = {}
        self.started = time.time()
        self.loop: asyncio.AbstractEventLoop | None = None
        self._tasks: list[asyncio.Task] = []
        self._reply_task: asyncio.Task | None = None
        self.follow_until = 0.0
        self.partial_busy = False
        self.partial_len = 0
        self.errors: list[dict] = []
        self.out = AudioOut(self.settings, self._out_level, self._out_event)
        self.mic = MicListener(self.settings, self.out, self._in_level, self._speech_start, self._utterance,
                               self._barge_in, lambda e: self._error("마이크", e))
        self.mic.on_pause = self._pause
        self._lv = {"in": 0.0, "out": 0.0, "t": 0.0}
        self.last_voice: dict = {}
        self._phr = Phrases()
        if getattr(self.settings, "migrated", ""):          # 업그레이드 안내(외부 전송 정책 변경 등)는 대화 기록에 남김
            self.history_add("system", self.settings.migrated)
        self._speech_task: asyncio.Task | None = None
        self._spec = None
        self.stt_reused = 0
        self._cur: dict | None = None          # 지금 말하고 있는 답 {id, q, full, said, done}
        self._ai_push_t = 0.0
        self._res = {"t": 0.0, "gpu": []}

    # ---------------- 공통 ----------------
    def _llm_cfg(self):
        c = json.loads(json.dumps(dict(self.cfg["llm"])))
        s = self.settings.get("llm")
        c["provider"] = s.get("provider", c.get("provider", "none"))
        c["timeout_s"] = float(s.get("timeout_s") or 45)
        c.setdefault("ollama", {}).update({"model": s.get("ollama_model"), "url": s.get("ollama_url")})
        c.setdefault("openai", {}).update({"model": s.get("openai_model"), "base_url": s.get("openai_base_url")})
        c.setdefault("anthropic", {}).update({"model": s.get("anthropic_model")})
        return c

    @property
    def llm(self):
        return self.ai.cloud

    def engine_names(self):
        lr = self.ai.last_route
        llm = ("내장 AI " + (self.engine.status()["model_name"] or "") if self.engine.ready()
               else (self.ai.cloud.label if self.ai.cloud_ok else "내장 규칙 대화"))
        return {"llm": llm, "last_route": lr.get("provider"),
                "tts": self.voice.last_engine, "stt": "Whisper (오프라인)" if self.voice.server_stt() else "-"}

    def self_state(self) -> dict:
        """v0.15 이브의 자기 점검 — 실제 상태 값만 (말로 답할 때·AI 문맥에 그대로 씀). 추측 없음"""
        vc = self.settings.get("voice") or {}
        rv = self.voice.rvc
        lv = getattr(self, "last_voice", None) or {}
        try:
            info = rv.info or {}
        except Exception:  # noqa: BLE001
            info = {}
        fe = getattr(self, "fast_engine", None)
        snap = self.hub.snapshot() if getattr(self, "hub", None) else {}
        return {
            "voice": {"enabled": bool(vc.get("rvc_enabled")), "state": rv.state, "detail": rv.detail,
                      "model": rv.model.name if getattr(rv, "model", None) else None, "hash": info.get("model_hash"),
                      "device": info.get("device"), "verify": (info.get("verify") or {}).get("pass"),
                      "last_voice": lv.get("voice"), "last_why": lv.get("why"), "base_engine": self.voice.last_engine,
                      "online_tts": bool(vc.get("online_tts"))},
            "ai": {"main": (self.engine.status().get("model_name") if self.engine.ready() else None),
                   "main_state": getattr(self.engine, "state", ""),
                   "fast": (fe.status().get("model_name") if fe is not None and fe.ready() else None),
                   "cloud": self.ai.cloud.label if self.ai.cloud_ok else None,
                   "last": (self.ai.last_route or {}).get("provider"), "last_model": (self.ai.last_route or {}).get("model")},
            "data": {"origin": snap.get("origin"), "source": snap.get("source_detail"), "vehicles": len(snap.get("vehicles") or [])},
            "control": "locked",
        }

    def _threadsafe(self, coro_fn, *a):
        if self.loop and not self.loop.is_closed():
            self.loop.call_soon_threadsafe(lambda: asyncio.ensure_future(coro_fn(*a)))

    def _error(self, where: str, msg: str):
        msg = redact_secrets(msg)                # API 키가 화면·로그에 남지 않게
        e = {"where": where, "msg": msg, "t": time.time()}
        self.errors = (self.errors + [e])[-30:]
        log.warning("%s: %s", where, msg)
        self._threadsafe(self.broadcast, {"type": "error", **e})

    def history_add(self, role: str, text: str, **meta):
        rec = {"t": time.time(), "role": role, "text": text, **meta}
        try:
            with open(user_dir() / "history.jsonl", "a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        except OSError:
            pass
        return rec

    def history(self, limit=150):
        p = user_dir() / "history.jsonl"
        if not p.exists():
            return []
        out = []
        for line in p.read_text(encoding="utf-8").splitlines()[-limit:]:
            try:
                out.append(json.loads(line))
            except ValueError:
                pass
        return out

    # ---------------- 수명 주기 ----------------
    async def start(self):
        self.loop = asyncio.get_running_loop()
        if self.source:
            await self.source.start()
        await self.brain.refresh_llm()
        if self.settings.get("ai", "local_enabled"):
            self.engine.start()                                  # 내장 AI 자동 시작 (백그라운드 로딩)
            self._maybe_start_fast()
        self.voice.rvc.start()                                   # RVC 사전 로딩 (백그라운드)
        asyncio.get_running_loop().run_in_executor(None, self.brain.consolidate)   # v0.16 반복 업무 패턴 정리
        self._tasks += [asyncio.create_task(self._control_loop()),
                        asyncio.create_task(self.voice.prewarm_loop()),
                        asyncio.create_task(self._mic_loop()),
                        asyncio.create_task(self._preload_stt())]
        self.mic.set_mode(self.settings.get("mic", "mode"))
        self.work.start()
        self._migrate_v09()
        try:
            from ..work.safety import daily_backup
            daily_backup(self, user_dir() / "backups")
        except Exception as e:  # noqa: BLE001
            log.warning("자동 백업 실패: %s", e)
        try:                                       # 하드웨어 조회(Windows PowerShell 은 처음에 수 초)를 미리 해 둠
            from ..ai import hardware as _hw
            asyncio.get_running_loop().run_in_executor(None, _hw.detect)
        except Exception:  # noqa: BLE001
            pass
        await asyncio.sleep(0)
        self.voice.schedule_prewarm(self.prewarm_phrases())
        self.settings.listeners.append(self._on_settings)

    async def stop(self):
        try:
            await asyncio.wait_for(self.brain.summarize_session(), 10)   # 다음 실행 때 브리핑용 요약
            self.memory.cleanup()
        except Exception:  # noqa: BLE001
            pass
        for t in self._tasks:
            t.cancel()
        self.runflag.clear()                                     # 정상 종료 표시
        self.work.stop()
        self.mic.set_mode("off")
        if self.source:
            await self.source.stop()
        self.voice.close()
        self.engine.stop()                                       # 내장 AI 자동 종료
        self.fast_engine.stop()

    def fast_engine_ok(self) -> tuple[bool, str]:
        """v0.15 보조(빠른) 모델을 함께 띄워도 되는가 — 모델을 골랐고, 메모리에 여유가 있을 때만"""
        a = self.settings.get("ai") or {}
        mid = a.get("fast_model") or ""
        if not (a.get("local_enabled") and mid):
            return False, "보조 모델을 고르지 않음"
        if mid == (a.get("local_model") or ""):
            return False, "큰 모델과 같은 모델"
        p = self.models.path_of(mid)
        if not p:
            return False, "보조 모델이 설치되어 있지 않음"
        if not a.get("fast_force"):
            # 2차 CI 실측(4코어 CPU): E4B 와 1.7B 를 함께 돌리면 CPU 를 나눠 써서 E4B 첫 글자 중앙값 6.7초 → 44.5초.
            # 큰 모델이 CPU 에서 돌고 코어가 8개 미만이면, 큰 모델이 아주 클 때(8B 이상)만 함께 띄움
            try:
                from ..ai.tiers import params_of
                phys = (hardware.detect().get("cpu") or {}).get("physical") or 2
                main_cpu = (getattr(self.engine, "backend", "") or "cpu") == "cpu"
                big = (params_of(self.engine.status().get("model_name") or a.get("local_model") or "") or 0) >= 8
                if main_cpu and phys < 8 and not big:
                    return False, f"CPU 코어 {phys}개 — 큰 모델과 나눠 쓰면 오히려 느려짐(큰 모델이 8B 이상이거나 GPU 일 때 사용)"
            except Exception:  # noqa: BLE001
                pass
        try:
            import psutil
            need = p.stat().st_size / 2**30 + 1.0
            avail = psutil.virtual_memory().available / 2**30
            if avail < need + 2.0:
                return False, f"메모리 부족 (여유 {avail:.1f}GB, 필요 약 {need + 2.0:.1f}GB)"
        except Exception:  # noqa: BLE001
            pass
        return True, ""

    def _maybe_start_fast(self):
        """큰 모델이 다 올라온 뒤에 메모리를 보고 결정 (동시에 올리면 여유 메모리를 잘못 봄)"""
        import threading

        def go():
            t0 = time.time()
            while self.engine.state == "starting" and time.time() - t0 < 300:
                time.sleep(1)
            self._start_fast_now()
        threading.Thread(target=go, daemon=True, name="eve-fast-start").start()

    def _start_fast_now(self):
        ok, why = self.fast_engine_ok()
        self.fast_engine.off_reason = "" if ok else why
        if ok:
            self.fast_engine.start()
        else:
            self.fast_engine.stop(wait=False)
            self.fast_engine.detail = why

    async def _preload_stt(self):
        e = self.voice.server_stt()
        if e:
            try:
                await asyncio.to_thread(e.preload)
            except Exception as ex:  # noqa: BLE001
                self._error("음성 인식", f"Whisper 로딩 실패: {ex}")

    def prewarm_phrases(self) -> list[str]:
        out = []
        for r in self.rules.rules:
            sp = r.get("speech")
            if not sp:
                continue
            for n in range(1, 5):
                nm = f"{n}번 기체"
                if r.get("type") == "separation":
                    for m in range(n + 1, 5):
                        out.append(fmt(sp, {"a": nm, "b": f"{m}번 기체"}))
                elif "{" not in sp.replace("{name}", ""):
                    out.append(fmt(sp, {"name": nm}))
                    out.append("시험 모드. " + fmt(sp, {"name": nm}))
        for n in range(1, 5):
            nm = f"{n}번 기체"
            out += [f"{nm} 연결되었습니다.", f"{nm} 시동.", f"{nm} 비행 준비 완료.",
                    f"{nm} 데이터 수신이 복구되었습니다."]
        nm = self.settings.get("general", "assistant_name")
        out += Phrases.BANK["thinking"] + Phrases.BANK["ack"]
        out += ["네, 말씀하세요.", "알겠습니다.", f"{nm} 온라인. 관제 보조를 시작합니다.", "현재 시험 모드, 가상 데이터입니다.",
                f"{nm}를 종료합니다.", "답변을 멈추고 듣습니다."]
        return out

    async def _control_loop(self):
        """관제 엔진: 음성·AI 와 독립. 여기서 예외가 나도 다음 주기에 계속."""
        tick = 0
        while True:
            await asyncio.sleep(0.5)
            tick += 1
            try:
                snap = self.hub.snapshot()
                active, new, cleared = self.rules.evaluate(snap)
                self.alerts = active
                self.events.process(snap)
                self.situation.record(snap)
                self.flights.feed(snap["vehicles"])
                for a in new:
                    for vid in a.vids or []:
                        self.flights.note_alert(vid, a.text)
                    if a.level in ("warning", "caution"):
                        self.brain.cog.on_alert(a.level)
                if tick % 2 == 0:
                    try:
                        self.proactive.tick(snap, active, self.situation.analyze(snap))
                    except Exception as e:  # noqa: BLE001
                        log.warning("능동 대화 오류: %s", e)
                await self.broadcast({"type": "telemetry", "data": snap})
                if new or cleared or tick % 4 == 0:
                    await self.broadcast({"type": "alerts", "data": [a.to_dict() for a in active],
                                          "new": [a.to_dict() for a in new], "cleared": [a.key for a in cleared]})
                warn = any(a.level == "warning" for a in active)
                if warn and self.state == "idle":
                    await self.set_state("alert")
                elif not warn and self.state == "alert":
                    await self.set_state("idle")
                for a in sorted(new, key=lambda x: x.level != "warning"):
                    self.history_add("alert", a.text, level=a.level, origin=a.origin)
                    if a.level == "info" or not self.settings.get("voice", "announce"):
                        continue
                    if a.level != "warning" and self.proactive.dnd():     # 방해 금지: 주의는 화면만, 위험 경고는 말함
                        continue
                    gap = float(self.cfg["assistant"].get("min_announce_gap_s", 6))
                    if time.time() - self.last_spoken.get(a.key, 0) < gap:
                        continue
                    self.last_spoken[a.key] = time.time()
                    prefix = "시험 모드. " if a.origin == "SIM" else ""
                    asyncio.create_task(self.speak(prefix + a.speech, kind="alert", level=a.level))
                if tick % 120 == 0:
                    await self.brain.refresh_llm()
                    self._gc()
                if tick % 6 == 0:
                    await self.broadcast({"type": "status", "status": self.status()})
                if tick % 4 == 0:
                    await self.broadcast({"type": "resources", "data": await asyncio.to_thread(self.resources)})
                if tick % 2 == 0:
                    await self._auto_standby()
            except Exception as e:  # noqa: BLE001
                log.exception("control loop")
                self._error("관제 엔진", str(e))

    async def _auto_standby(self):
        if self.settings.get("mic", "mode") == "auto" and self.follow_until and time.time() > self.follow_until:
            self.follow_until = 0.0
            await self.broadcast({"type": "mic", "awake": False})

    def proactive_say(self, text: str, level: str = "info"):
        """능동 발화 (인사·브리핑·리마인더·재알림·제안) — 대화 기록에 남기고 같은 목소리로 말함
        v0.14: 같은(거의 같은) 안내를 10분 안에 또 말하지 않음 — 기록·화면에는 남기고 소리만 생략 (경고는 예외)"""
        self.history_add("eve", text, engine="proactive", origin=self.hub.origin(), intent="proactive")
        asyncio.ensure_future(self.broadcast({"type": "reply", "question": None, "data": {
            "text": text, "engine": "proactive", "origin": self.hub.origin(), "intent": "proactive"}}))
        if level != "warning" and self._repeat_announcement(text):
            return
        asyncio.ensure_future(self.speak(text, kind="system", level=level))

    def _repeat_announcement(self, text: str, window: float = 600) -> bool:
        from ..memory import similarity
        now = time.time()
        rec = getattr(self, "_ann", [])
        rec = [(t, x) for t, x in rec if now - t < window]
        dup = any(x == text or similarity(x, text) >= 0.85 for _, x in rec)
        if not dup:
            rec.append((now, text))
        self._ann = rec[-30:]
        return dup

    def set_scenario(self, sc: str) -> str:
        self.sim.set_scenario(sc)
        self.settings.update({"sim": {"scenario": sc}})        # 다음 실행에도 같은 시나리오로
        self.rules.active.clear()
        self.events.reset()
        self.situation.reset()
        return sc

    def flight_summary_text(self) -> str:
        return self.last_flight_brief

    def _migrate_v09(self):
        """v0.8 이하 사용자 데이터 → v0.9: 표만 추가(lessons)하고 기존 기억은 그대로. 첫 실행 때 자동 백업을 먼저 만듦"""
        try:
            ver = int(self.memory.meta_get("schema", 0) or 0)
        except ValueError:
            ver = 0
        if ver >= 9:
            return
        try:
            from ..work.backup import backup
            if self.memory.count() > 0 or ver:
                p = backup(self, user_dir() / "backups", "v0.9 업그레이드 직전 자동 백업")
                log.info("v0.9 업그레이드 전 백업: %s", p.name)
            self.memory.meta_set("schema", 9)
        except Exception as e:  # noqa: BLE001
            log.warning("업그레이드 전 백업 실패 (기억은 그대로 유지): %s", e)

    REPORT_INTENTS = {"status", "battery", "gps", "link", "wind", "altitude", "speed", "position", "return", "mode",
                      "alerts", "assess", "diagnose", "analysis", "priority", "wrapup", "continue", "job", "doc_fact",
                      "knowledge", "fleet", "compare", "disagree"}
    CASUAL_ACTS = {"backchannel", "greeting", "thanks", "praise", "joke", "feeling_share"}

    def speech_register(self, intent: str = "") -> str:
        """v0.11 말하기 방식: casual(일상·농담) | report(업무 보고·관제 판단) | normal. 긴급 경고는 kind='alert' 로 따로"""
        try:
            act = self.brain.turn_read.act if self.brain.turn_read else ""
        except Exception:  # noqa: BLE001
            act = ""
        # v0.13 말의 결 → 말하기 방식 (농담은 가볍고 빠르게, 감정에는 천천히·여유 있게, 급하면 짧은 쉼, 설명은 또박또박)
        reg = getattr(self.brain, "reg", None)
        if reg is not None and intent not in self.REPORT_INTENTS and not self.rules.active:
            if reg.kind == "urgent":
                return "urgent"
            if reg.tone == "playful" and reg.humor_ok:
                return "playful"
            if reg.kind == "emotional" and reg.tone == "warm":
                return "warm"
            if reg.kind == "irony":
                return "dry"
            if reg.kind == "explain":
                return "explain"
        if intent in self.REPORT_INTENTS or act in ("data_question",) or self.rules.active:
            return "report"
        if intent in ("farewell", "backchannel", "feeling_share", "joke") or act in self.CASUAL_ACTS:
            return "casual"
        return "normal"

    def prosody(self, kind: str = "reply", register: str = "normal") -> dict:
        """말 속도(%)·문장 사이 쉼 배율. 인격 상태(±6%) + 말하기 방식(일상은 조금 가볍게, 보고는 또박또박)"""
        try:
            if not self.settings.get("voice", "expressive"):
                return {"rate": 0, "pause": 1.0, "register": register}
            snap = self.hub.snapshot()
            ex = self.brain.cog.affect.expression(self.situation.mode(snap, list(self.rules.active.values())))
            rate, pause = ex["rate"], ex["pause"]
            adj = {"casual": (3, 0.9), "report": (None, 1.12), "playful": (4, 0.85), "warm": (-3, 1.18),
                   "urgent": (2, 0.75), "dry": (-1, 1.1), "explain": (-1, 1.05)}.get(register)
            if adj:
                rate = (min(rate, 0) - 2) if adj[0] is None else rate + adj[0]
                pause = pause * adj[1]
            return {"rate": max(-8, min(8, rate)), "pause": pause, "register": register}
        except Exception:  # noqa: BLE001
            return {"rate": 0, "pause": 1.0, "register": register}

    async def broadcast_mind(self):
        """에너지 코어의 미세한 움직임용 (인격 상태) — 화면에 패널을 추가하지 않음"""
        try:
            snap = self.hub.snapshot()
            ex = self.brain.cog.affect.expression(self.situation.mode(snap, list(self.rules.active.values())))
            await self.broadcast({"type": "mind", "core": ex["core"], "label": ex["label"]})
        except Exception:  # noqa: BLE001
            pass

    async def job_report(self, job, text: str, level: str = "info"):
        """작업 결과 보고 — 화면·대화 기록·음성 (회의·집중 중이면 화면만)"""
        self.history_add("eve", text, engine="job", origin=self.hub.origin(), intent="job", job=job.id)
        await self.broadcast({"type": "reply", "question": None, "data": {
            "text": text, "engine": "job", "origin": self.hub.origin(), "intent": "job", "job": job.id}})
        quiet = self.proactive.focus_reason() if hasattr(self.proactive, "focus_reason") else ""
        # v0.9: 작업 결과 → 감정 상태·자기 실적·배운 점·후속 제안 (제안만 — 실행은 '응' 이후 같은 권한 절차)
        follow = None
        try:
            follow = self.brain.cog.on_job(job)
        except Exception as e:  # noqa: BLE001
            log.debug("인지 갱신 실패: %s", e)
        if follow and not quiet:
            say, action = follow
            if action:
                def yes(a=action):
                    self.proactive._work_later(a)
                    return "그렇게 할게요."
                self.brain.ask_user(say, yes)
            text = f"{text} {say}"
        if not quiet:
            asyncio.ensure_future(self.speak(text, kind="system", level=level))
        asyncio.ensure_future(self.broadcast_mind())
        # v0.12: 작업(문서 요약·비교·초안)이 내장 AI 를 쓰면 대화 문맥 캐시가 밀려남(실측: 다음 질문에 문맥 1,000토큰을 다시 읽음) → 다시 예열
        if (self.settings.get("ai") or {}).get("warm_next", True) and (self.settings.get("ai") or {}).get("mode") != "cloud" and self._cur is None:
            self._cancel_warm()
            self._warm_task = asyncio.ensure_future(self.brain.warm_next())

    def on_permission_decided(self, r: dict):
        asyncio.ensure_future(self.broadcast({"type": "approval_result", "data": {k: v for k, v in r.items() if k != "run"}}))

    def _event_announce(self, text, level, origin, cacheable):
        if "비행 종료" in text:
            self.last_flight_brief = f"{time.strftime('%Y-%m-%d %H:%M')} {text}"
        self.history_add("event", text, level=level, origin=origin)
        asyncio.ensure_future(self.broadcast({"type": "event", "text": text, "level": level, "origin": origin}))
        if self.settings.get("voice", "announce"):
            pre = "시험 모드. " if origin == "SIM" and level != "info" else ""
            asyncio.ensure_future(self.speak(pre + text, kind="alert" if level != "info" else "system",
                                             level=level, droppable=level == "info"))

    def _gc(self):
        now = time.time()
        for k in [k for k, v in self.audio_blobs.items() if now - v[2] > 300]:
            self.audio_blobs.pop(k, None)
        try:
            self.voice.trim_cache()
        except OSError:
            pass

    # ---------------- 출력 ----------------
    async def broadcast(self, msg: dict):
        if not self.clients:
            return
        data = json.dumps(msg, ensure_ascii=False, default=str)
        for ws in list(self.clients):
            try:
                await ws.send_text(data)
            except Exception:  # noqa: BLE001
                self.clients.discard(ws)

    async def set_state(self, state: str):
        if state == self.state:
            return
        self.state = state
        await self.broadcast({"type": "state", "state": state})
        emo, inten = STATE_EMOTION.get(state, ("neutral", 0.3))
        await self.broadcast_avatar({"type": "state", "state": state, "emotion": emo, "intensity": inten,
                                     "t": time.time()})

    async def broadcast_avatar(self, msg: dict):
        """아바타 연결(/ws/avatar)로 보냄 — 연결이 없으면 아무 일도 하지 않음"""
        if not self.avatar_clients:
            return
        data = json.dumps(msg, ensure_ascii=False)
        for ws in list(self.avatar_clients):
            try:
                await ws.send_text(data)
            except Exception:  # noqa: BLE001
                self.avatar_clients.discard(ws)

    def _out_level(self, v):
        self._level("out", v)

    def _in_level(self, v):
        self._level("in", v)

    def _level(self, src, v):
        now = time.time()
        self._lv[src] = v
        if now - self._lv["t"] > 0.033:
            self._lv["t"] = now
            lv = {"type": "level", "in": round(self._lv["in"], 3), "out": round(self._lv["out"], 3)}
            self._threadsafe(self.broadcast, lv)
            if self.avatar_clients:
                self._threadsafe(self.broadcast_avatar, {**lv, "t": now})

    def _out_event(self, ev, meta):
        async def go():
            av = meta.pop("avatar", None)
            if ev == "start":
                self._note_spoken(meta.get("text", ""))
                if self._cur and meta.get("rid") == self._cur["id"]:
                    self._cur["said"].append(meta.get("text", ""))
                await self.set_state("speaking")
                await self.broadcast({"type": "speaking", **meta})
                if av:
                    await self.broadcast_avatar({**av, "t_start": time.time()})
            else:
                await self.broadcast_avatar({"type": "utterance_end", "id": meta.get("uid"),
                                             "interrupted": bool(meta.get("interrupted"))})
            if ev != "start" and not self.out.playing and not self.out.q:
                await self.set_state("alert" if any(a.level == "warning" for a in self.alerts) else "idle")
                await self.broadcast({"type": "speaking_end"})
        self._threadsafe(go)

    def _blob(self, pcm, sr) -> str:
        import soundfile as sf
        buf = io.BytesIO()
        sf.write(buf, pcm, sr, format="WAV", subtype="PCM_16")
        aid = uuid.uuid4().hex
        self.audio_blobs[aid] = (buf.getvalue(), "audio/wav", time.time())
        return f"/api/audio/{aid}"

    async def voice_compare(self, text: str) -> dict:
        """v0.15 같은 문장: 기본 음성(변환 전) / 변환 후 + 걸린 시간·점검 값"""
        from ..voice.pronounce import normalize, speech_text
        speech = normalize(speech_text(text))
        out = {"ok": False, "text": text, "speech": speech}
        t0 = time.time()
        base = await self.voice._base(speech, 0, 10)
        if not base:
            out["error"] = "기본 음성을 만들 수 없습니다 — " + (self.voice.last_error or "사용 가능한 한국어 음성 엔진 없음")
            return out
        a, sr, eng = base
        out.update(base_url=self._blob(a, sr), base_engine=eng, base_ms=int((time.time() - t0) * 1000), base_secs=round(len(a) / sr, 2))
        if not self.voice.rvc.ready:
            out["error"] = f"음색 변환 사용 불가 — {self.voice.rvc.detail}"
            return out
        t1 = time.time()
        try:
            ca, csr = await asyncio.to_thread(self.voice.rvc.convert, a, sr, 90, 1)
        except Exception as e:  # noqa: BLE001
            out["error"] = f"음색 변환 실패: {e}"
            return out
        out.update(ok=True, rvc_url=self._blob(ca, csr), rvc_ms=int((time.time() - t1) * 1000),
                   model=self.voice.rvc.model.name if self.voice.rvc.model else None,
                   model_hash=self.voice.rvc.info.get("model_hash"), device=self.voice.rvc.info.get("device"))
        return out

    def _voice_notice(self, meta: dict):
        """v0.15 Winter 음성이 켜져 있는데 다른 목소리로 말하게 된 경우 — 조용히 넘어가지 않고 화면·기록에 분명히 (같은 이유는 세션당 한 번 크게)"""
        if meta.get("voice") == "winter" or not (self.settings.get("voice") or {}).get("rvc_enabled"):
            return
        why = meta.get("why") or meta.get("voice") or ""
        seen = getattr(self, "_vnotice", set())
        self._vnotice = seen
        msg = {"base": "Winter 음성이 아닌 기본 음성으로 말했습니다", "window": "Winter 음성이 아닌 창 내장 음성으로 말했습니다",
               "beep": "음성 대신 경보음을 냈습니다"}.get(meta.get("voice"), "Winter 음성이 적용되지 않았습니다")
        asyncio.ensure_future(self.broadcast({"type": "voice_notice", "voice": meta.get("voice"), "why": why, "text": meta.get("text"),
                                              "first": why not in seen, "msg": msg}))
        if why not in seen:
            seen.add(why)
            self.history_add("voice", f"[{msg}] 이유: {why}")
            self._error("음성", f"{msg} — {why}")

    async def speak(self, text: str, kind: str = "reply", level: str = "info", droppable: bool = False,
                    rid: str | None = None, register: str | None = None):
        """모든 음성(대화·시작/종료·능동 안내·경고)의 단일 경로.

        문장마다 같은 VoiceManager.synth_sentence 를 거치므로 목소리 규칙이 한곳에서 정해집니다.
        경고(kind='alert')만 '누락 금지' 규칙으로 대체 음성·경보음을 허용합니다."""
        q: asyncio.Queue = asyncio.Queue()
        for x in split_sentences(text):
            q.put_nowait(x)
        q.put_nowait(None)
        await self._speak_queue(q, kind, level, droppable, rid, register)

    async def _speak_queue(self, q: asyncio.Queue, kind: str = "reply", level: str = "info",
                           droppable: bool = False, rid: str | None = None, register: str | None = None):
        """문장 큐 → 음성. 문장이 들어오는 즉시 합성(음색 변환 포함)을 시작하고, 재생은 순서대로.
        AI 가 다음 문장을 만드는 동안 앞 문장이 합성·재생되어 첫 소리까지의 시간이 짧아집니다."""
        urgent = kind == "alert"
        akind = "alert_warning" if urgent and level == "warning" else ("alert" if urgent else kind)
        prio = 0 if urgent else (1 if kind == "reply" else 2)
        t_req = time.time()
        tasks: asyncio.Queue = asyncio.Queue()
        prosody = self.prosody(kind, register or (self.speech_register() if kind == "reply" else "normal"))
        # v0.9 인격 상태 + v0.11 말하기 방식 → 말 속도·문장 사이 쉼 (피치는 바꾸지 않음 — Winter 음색 유지)

        first_done = [False]
        from ..voice.manager import LevelMatcher
        lm = LevelMatcher() if (self.settings.get("voice") or {}).get("level_match", True) and not urgent else None

        async def producer():
            while True:
                sent = await q.get()
                if sent is None:
                    await tasks.put(None)
                    return
                # 긴 문장은 쉼표·연결 어미에서 나눠 짧은 단위로 (첫 소리 빨라지고 음색 변환도 빠름)
                if urgent:
                    chunks = [sent]
                elif not first_done[0]:            # v0.15 답의 첫 문장은 첫 조각을 짧게 → 첫 소리 시간 단축
                    chunks = first_chunks(sent)
                    first_done[0] = True
                else:
                    chunks = speech_chunks(sent)
                for i, ch in enumerate(chunks):
                    r_ = 0 if urgent else prosody["rate"]
                    if not urgent and prosody.get("register") in ("report", "explain") and len(re.findall(r"\d", ch)) >= 2:
                        r_ -= 3                 # 수치가 든 보고 문장은 조금 더 천천히
                    if not urgent and EMPHASIS.search(ch):
                        r_ = min(r_, 0) - 4     # v0.13 강조: 판단·경고 문장은 천천히 또박또박 (피치는 Winter 그대로)
                    if not urgent:
                        r_ = rate_for_chunk(ch, r_)      # v0.14 감탄사·머뭇거림 조각
                    await tasks.put((ch, i == len(chunks) - 1, asyncio.ensure_future(
                        self.voice.synth_sentence(ch, urgent=urgent, level=level, prio=prio, rate=r_, order=time.time()))))

        prod = asyncio.ensure_future(producer())
        pending = []
        n_said = 0
        play_end = [0.0]          # v0.18 지금까지 넘긴 소리가 다 재생되는 예상 시각 — 다음 조각이 그보다 늦게 준비되면 '문장 사이 멈춤'
        stalls = []
        try:
            while True:
                item = await tasks.get()
                if item is None:
                    break
                sent, last, t = item
                pending.append(t)
                try:
                    r = await t
                except Exception as e:  # noqa: BLE001
                    r = {"pcm": None, "voice": None, "error": f"음성 처리 오류: {e}", "speech": sent}
                    if urgent:
                        from ..voice.manager import beep
                        a, sr = beep(level)
                        r.update({"pcm": a, "sr": sr, "voice": "beep", "why": "음성 처리 오류 → 경보음", "error": None})
                meta = {"text": sent, "engine": r.get("engine"), "voice": r.get("voice"), "rvc": r.get("voice") == "winter",
                        "why": r.get("why", ""), "kind": akind, "rid": rid, "uid": uuid.uuid4().hex[:10]}
                self.last_voice = {**meta, "t": time.time(), "error": r.get("error")}
                if not r.get("error") and r.get("pcm") is not None or r.get("voice") == "window":
                    self._voice_notice(meta)
                if droppable and time.time() - t_req > 12:
                    # 오래 밀린 능동 안내(모드 변경 등)는 이미 지난 상황이므로 소리는 생략, 기록에는 남김
                    await self.broadcast({"type": "event", "text": f"(지연되어 음성 생략) {sent}", "level": "info"})
                    continue
                if r.get("error"):
                    self._error("음성", r["error"])
                    await self.broadcast({"type": "voice_error", "text": sent, "error": r["error"], "kind": akind})
                    self.history_add("voice", f"[음성 출력 안 됨] {sent}", error=r["error"])
                    continue
                if r["pcm"] is not None and lm is not None and r.get("voice") in ("winter", "base"):
                    r["pcm"] = lm.apply(r["pcm"], r["sr"])          # v0.17 문장마다 소리 크기 맞춤
                if r["pcm"] is not None:
                    import numpy as np
                    if self.avatar_clients:        # 아바타 립싱크·표정용 (말소리 부분만으로 계산)
                        # 이벤트 루프를 막지 않도록 별도 스레드에서 계산 (8대역 포함 수 ms)
                        meta["avatar"] = await asyncio.to_thread(avatar_utterance, r.get("speech") or sent, r["pcm"], r["sr"],
                                                                 akind, level, meta["uid"], rid)
                    gap = pause_after(sent, last) * (1.0 if urgent else prosody["pause"])   # 문장 끝·질문·쉼표 + 인격 상태
                    if not urgent:
                        gap += beat_before_next(prosody.get("register", ""), sent, last, n_said)
                    if not urgent and n_said == 0 and prosody.get("register") == "warm":
                        r["pcm"] = np.concatenate([np.zeros(int(r["sr"] * 0.22), dtype=np.float32), r["pcm"]])  # 감정에는 한 박자 쉬고
                    n_said += 1
                    r["pcm"] = np.concatenate([r["pcm"], np.zeros(int(r["sr"] * gap), dtype=np.float32)])
                if r["pcm"] is not None and n_said == 1:
                    # v0.15 요청(문장 넣은 시각) → 첫 소리 준비까지. 답 전체 기준은 reply 경로에서 따로 기록
                    self.voice.timing(first_audio_ms=(time.time() - t_req) * 1000)
                    self.last_voice["first_audio_ms"] = int((time.time() - t_req) * 1000)
                    if self._cur and rid == self._cur.get("id") and self._cur.get("t0"):
                        qa = (time.time() - self._cur["t0"]) * 1000          # 질문 → 첫 소리 (사용자가 느끼는 시간)
                        self.voice.timing(question_to_audio_ms=qa)
                        self.last_voice["question_to_audio_ms"] = int(qa)
                if r["pcm"] is not None:
                    now_ = time.time()
                    if n_said > 1 and play_end[0]:
                        st_ = max(0.0, now_ - play_end[0]) * 1000
                        stalls.append(st_)
                        self.voice.timing(stall_ms=st_)
                    play_end[0] = max(now_, play_end[0]) + len(r["pcm"]) / r["sr"]
                    if last and stalls:
                        self.last_voice["max_stall_ms"] = int(max(stalls))
                        self.voice.timing(max_stall_ms=max(stalls))
                if r["pcm"] is not None and self.out.available:
                    self.out.play(r["pcm"], r["sr"], akind, meta)
                elif r["pcm"] is not None:
                    import soundfile as sf
                    buf = io.BytesIO()
                    sf.write(buf, r["pcm"], r["sr"], format="WAV", subtype="PCM_16")
                    aid = uuid.uuid4().hex
                    self.audio_blobs[aid] = (buf.getvalue(), "audio/wav", time.time())
                    if self._cur and rid == self._cur["id"]:
                        self._cur["said"].append(sent)
                    self._note_spoken(sent, secs=len(r["pcm"]) / r["sr"])
                    av = meta.pop("avatar", None)
                    await self.broadcast({"type": "say", "level": level, "audio_url": f"/api/audio/{aid}", **meta})
                    if av:   # 창에서 재생: 재생 시각은 창이 정하므로 대략 지금 기준
                        await self.broadcast_avatar({**av, "t_start": time.time(), "playback": "window"})
                else:
                    meta.pop("avatar", None)
                    await self.broadcast({"type": "say", "level": level, "speech": r.get("speech"), **meta})
        except asyncio.CancelledError:
            prod.cancel()
            for t in pending:
                t.cancel()
            while not tasks.empty():
                it = tasks.get_nowait()
                if it:
                    it[-1].cancel()
            raise

    def stop_speaking(self):
        self._note_interrupt()
        for t in (self._reply_task, self._speech_task):
            if t and not t.done():
                t.cancel()
        self.out.stop(("reply", "system"))
        asyncio.ensure_future(self.broadcast({"type": "stop_audio"}))

    def _note_interrupt(self):
        """말하던 답이 끊기면, 들린 부분과 못 한 부분을 두뇌에 알려 다음 대화에서 이어갈 수 있게 함"""
        c, self._cur = self._cur, None
        if not c:
            return
        said = " ".join(x for x in c["said"] if x).strip()
        full = (c.get("text") or "".join(c["parts"])).strip()
        if full and len(said) < len(full) - 4:
            self.brain.mark_interrupted(c["q"], said, full, complete=c["done"])
            asyncio.ensure_future(self.broadcast({"type": "interrupted", "said": said, "full": full}))

    # ---------------- 대화 ----------------
    def _cancel_warm(self):
        """다음 턴 예열 중이면 바로 양보 — 사용자가 말하기 시작했거나 새 질문이 왔을 때 (v0.12)"""
        t = getattr(self, "_warm_task", None)
        if t and not t.done():
            t.cancel()

    async def ask(self, text: str, speak: bool = True, source: str = "text") -> dict:
        self._cancel_warm()
        self.stop_speaking()
        self.history_add("user", text, source=source)
        await self.broadcast({"type": "user", "text": text, "source": source})
        await self.set_state("analyzing")
        rid = uuid.uuid4().hex[:10]
        cur = {"id": rid, "q": text, "parts": [], "said": [], "done": False, "text": "", "t0": time.time()}
        self._cur = cur
        stream_speech = speak and bool(self.settings.get("ai", "stream_speech"))
        sq: asyncio.Queue | None = None
        splitter = SentenceSplitter()
        spoken_keys: set[str] = set()
        t0 = time.time()
        first = {"t": None}

        async def on_delta(piece: str):
            nonlocal sq
            if first["t"] is None:
                first["t"] = time.time()
                await self.broadcast({"type": "reply_start", "question": text, "rid": rid,
                                      "first_ms": round((first["t"] - t0) * 1000)})
                await self.set_state("speaking" if stream_speech else "analyzing")
            cur["parts"].append(piece)
            await self.broadcast({"type": "reply_delta", "rid": rid, "text": piece})
            if stream_speech:
                for sent in splitter.feed(piece):
                    sent = self.brain.clean_spoken(sent)     # v0.10: 말로 나가기 전에도 메모 머리말·말투·상투어 정리
                    if not sent:
                        continue
                    key = re.sub(r"\W", "", sent)
                    if key in spoken_keys:          # 같은 답 안에서 같은 문장 반복은 말하지 않음
                        continue
                    spoken_keys.add(key)
                    if sq is None:
                        sq = asyncio.Queue()
                        self._speech_task = asyncio.ensure_future(self._speak_queue(sq, "reply", rid=rid))
                    sq.put_nowait(sent)

        task = asyncio.ensure_future(self.brain.ask(text, source, on_delta))
        self._reply_task = task
        if source == "voice" and speak and self.settings.get("voice", "backchannel"):
            # 생각이 길어지면 짧은 맞장구 (이미 같은 목소리로 준비된 문장만 사용 → 지연·음색 변화 없음)
            done, _ = await asyncio.wait({task}, timeout=1.0)
            reg = getattr(self.brain, "reg", None)
            if not done and reg is not None and (reg.tone in ("playful", "urgent") or reg.kind in ("retract", "banter_reply")):
                # v0.13 농담 받아치기·급한 말에 '잠시만요'를 끼우면 타이밍이 깨짐 → 조금 더 기다려 봄
                done, _ = await asyncio.wait({task}, timeout=1.5)
            if not done and first["t"] is None:
                filler = self._phr.pick("thinking")
                if self.voice.has_ready(filler):
                    asyncio.ensure_future(self.speak(filler, kind="system"))
        try:
            limit = max(float(self.settings.get("ai", "timeout_s") or 60), float(self.settings.get("llm", "timeout_s") or 45))
            try:
                limit = max(limit, self.ai.local.effective_timeout())     # v0.11: 느린 PC 의 내장 AI 에 맞춘 대기 시간
            except Exception:  # noqa: BLE001
                pass
            pr = getattr(self.ai.local, "_priming", None)
            extra = 150 if (pr is not None and not pr.done()) else 0      # v0.12: 엔진이 막 켜져 문맥 예열 중이면 그 시간은 따로
            reply = await asyncio.wait_for(asyncio.shield(task), timeout=limit * 2 + 15 + extra)   # 경로 2개 시도 여유
        except asyncio.CancelledError:
            # 끼어들기·새 질문으로 생성이 중단됨
            if sq is not None:
                sq.put_nowait(None)
            task.cancel()
            return {"text": "".join(cur["parts"]), "interrupted": True}
        except Exception as e:  # noqa: BLE001
            task.cancel()
            self._error("대화", str(e))
            reply = Reply("답을 만드는 데 너무 오래 걸려서 멈췄어요. AI 엔진이 바쁜 것 같아요 — 다시 말씀해 주세요."
                          if isinstance(e, asyncio.TimeoutError) else
                          "죄송합니다. 답변을 만드는 중 문제가 생겼습니다. 다시 말씀해 주세요.", intent="error")
            if isinstance(e, asyncio.TimeoutError):
                try:                      # v0.14 근거로 답할 수 있는 말(선택·계획·인사+후속 질문 등)이면 그 짧은 답으로
                    alt = self.brain.fallback_reply()
                    if alt:
                        reply = alt
                except Exception:  # noqa: BLE001
                    pass
        if self._cur is not cur:          # 이미 다른 질문·끼어들기로 대체됨
            return reply.to_dict()
        cur["done"], cur["text"] = True, reply.text
        d = reply.to_dict()
        d["latency_ms"] = round((time.time() - t0) * 1000)
        d["first_ms"] = round((first["t"] - t0) * 1000) if first["t"] else None
        d["rid"] = rid
        self.history_add("eve", reply.text, engine=reply.engine, origin=reply.origin, intent=reply.intent,
                         route=(d.get("route") or {}).get("provider"))
        await self.broadcast({"type": "reply", "question": text, "data": d})
        asyncio.ensure_future(self.broadcast_mind())
        if (self.settings.get("ai") or {}).get("warm_next", True) and (self.settings.get("ai") or {}).get("mode") != "cloud":
            self._warm_task = asyncio.ensure_future(self.brain.warm_next())   # v0.12: 다음 질문을 위해 지난 대화를 미리 계산
        if not speak:
            self._cur = None
            await self.set_state("idle")
        elif sq is not None:
            # 스트리밍으로 이미 말하는 중 → 남은 문장만 마저 넣음
            for sent in splitter.flush():
                sent = self.brain.clean_spoken(sent)
                if sent and re.sub(r"\W", "", sent) not in spoken_keys:
                    sq.put_nowait(sent)
            # 인지 계층이 답 끝에 덧붙인 문장(예: 의존 방지 한 마디)도 말함
            extra = _unspoken_tail(self.brain.clean_spoken("".join(cur["parts"])), reply.text)
            if extra:
                for sent in split_sentences(extra):
                    if re.sub(r"\W", "", sent) not in spoken_keys:
                        sq.put_nowait(sent)
            sq.put_nowait(None)
            self._reply_task = self._speech_task
        else:
            self._reply_task = asyncio.create_task(self.speak(reply.text, kind="reply", rid=rid,
                                                              register=self.speech_register(reply.intent)))
        return d

    # ---------------- 마이크 ----------------
    def _speech_start(self):
        self._threadsafe(self._on_speech_start)

    async def _on_speech_start(self):
        self._cancel_warm()
        self.partial_len = 0
        await self.set_state("listening")
        await self.broadcast({"type": "mic", "speech": True})

    def _barge_in(self):
        self._threadsafe(self._on_barge_in)

    async def _on_barge_in(self):
        self.stop_speaking()      # 들린 부분·못 한 부분은 두뇌에 기록되어 '계속'이라고 하면 이어서 말함
        await self.broadcast({"type": "event", "text": "답변을 멈추고 듣습니다.", "level": "info"})

    def _utterance(self, audio):
        spec, self.mic.final_spec = self.mic.final_spec, None
        self._threadsafe(self._on_utterance, audio, spec)

    def _pause(self, audio, n):
        self._threadsafe(self._on_pause, audio, n)

    async def _on_pause(self, audio, n):
        """사용자가 말을 멈춘 지 0.3초 — 말이 끝났을 가능성이 높으므로 음성 인식을 미리 시작.
        말이 끝난 것으로 확정되면(약 0.9초) 이 결과를 그대로 써서 대기 시간을 줄임"""
        stt = self.voice.server_stt()
        if not stt:
            return
        a = agc(audio) if (self.settings.get("audio") or {}).get("agc", True) else audio
        fut = asyncio.ensure_future(asyncio.to_thread(stt.transcribe_array, a, False))
        self._spec = (n, fut)

        def hold_if_unfinished(f):
            # v0.14 미리 인식한 말이 '…는데', '그리고' 처럼 이어질 끝맺음이면 조금 더 기다림 (말 끝 판단을 내용으로도)
            try:
                txt = (f.result() or "").strip().rstrip(".?! ")
            except Exception:  # noqa: BLE001
                return
            if txt and re.search(r"(그리고|근데|그런데|그래서|그러니까|그러면|음|어|저|그게|만약|혹시|아니면|하고|인데|는데|지만|고|,|…)$", txt) \
                    and self.mic.in_speech:
                self.mic.hold_until = max(self.mic.hold_until, time.time() + 0.9)
        fut.add_done_callback(hold_if_unfinished)

    async def _mic_loop(self):
        """실시간 자막: 말하는 중 1.2초마다 빠른 인식 결과를 보냄"""
        import numpy as np
        wd_t = 0.0
        while True:
            await asyncio.sleep(0.3)
            m, stt = self.mic, self.voice.server_stt()
            if time.time() - wd_t > 3:
                wd_t = time.time()
                try:
                    if m.watchdog():
                        await self.broadcast({"type": "event", "text": "마이크 입력이 멈춰 다시 연결했어요.", "level": "info"})
                except Exception:  # noqa: BLE001
                    pass
            if not (m.in_speech or m.manual_active) or self.partial_busy or not stt or m.spec_len is not None:
                continue
            buf = list(m.buf)
            n = sum(len(x) for x in buf)
            if not buf or n - self.partial_len < m.SR * 1.2:
                continue
            self.partial_len = n
            self.partial_busy = True
            try:
                txt = await asyncio.to_thread(stt.transcribe_array, np.concatenate(buf), True)
                if txt and (m.in_speech or m.manual_active):
                    await self.broadcast({"type": "partial", "text": txt})
                    # 말이 이어질 것 같은 끝맺음(그리고·근데·음… 등)이면 끝내지 말고 더 기다림
                    if re.search(r"(그리고|근데|그런데|그래서|그러니까|그러면|음|어|저|그게|만약|혹시|아니면|하고|인데|는데|고|,|…)$",
                                 txt.strip().rstrip(".?! ")):
                        m.hold_until = time.time() + 1.3
            except Exception:  # noqa: BLE001
                pass
            finally:
                self.partial_busy = False

    def _note_spoken(self, text: str, secs: float = 0.0):
        """v0.18 이브가 소리 낸 문장(최근 20초) — 마이크가 이브 목소리를 다시 받아 적은 것을 걸러 내는 데 씀"""
        if not text:
            return
        sp = getattr(self, "_spoken", [])
        now = time.time()
        sp = [x for x in sp if now - x[0] < 20] + [(now + secs, text)]
        self._spoken = sp[-12:]

    def _is_self_echo(self, text: str, audio_secs: float) -> bool:
        from ..voice.echo import self_echo
        return self_echo(text, getattr(self, "_spoken", []), time.time(), audio_secs)

    async def _on_utterance(self, audio, spec_n=None):
        stt = self.voice.server_stt()
        if not stt:
            await self.broadcast({"type": "partial", "text": "(오프라인 음성 인식 엔진 없음)"})
            await self.set_state("idle")
            return
        await self.set_state("analyzing")
        if (self.settings.get("audio") or {}).get("agc", True):
            audio = agc(audio)                       # 자동 감도: 작게·멀리서 말해도 인식되게
        spec, self._spec = self._spec, None
        try:
            if spec and spec_n is not None and spec[0] == spec_n:
                text = (await spec[1]).strip()       # 말 끝나기 전에 미리 인식해 둔 결과 (같은 음성)
                self.stt_reused += 1
            else:
                if spec:
                    spec[1].cancel()
                text = (await asyncio.to_thread(stt.transcribe_array, audio, False)).strip()
        except Exception as e:  # noqa: BLE001
            self._error("음성 인식", str(e))
            await self.set_state("idle")
            return
        text = re.sub(r"^[\s.,!?]+|\s+$", "", text)
        if text and self._is_self_echo(text, len(audio) / 16000.0):
            # v0.18 이브 자기 목소리를 사용자 말로 받아 적은 것 — 대답하지 않고 기록만(반향 제거가 덜 됐을 때 생김)
            self.echo_dropped = getattr(self, "echo_dropped", 0) + 1
            await self.broadcast({"type": "heard", "text": text, "ignored": True, "why": "self_echo"})
            await self.set_state("idle")
            return
        mic = self.settings.get("mic")
        now = time.time()
        recent_cut = self.brain.interrupted and now - self.brain.interrupted["t"] < 12
        if len(text) < 2 and not (recent_cut and ACK_ONLY.match(text)):
            await self.broadcast({"type": "partial", "text": ""})
            await self.set_state("idle")
            return
        m = WAKE_RE.match(text)
        if mic.get("mode") == "auto" and mic.get("wake_word") and now > self.follow_until and not recent_cut:
            if not m:
                await self.broadcast({"type": "heard", "text": text, "ignored": True})
                await self.set_state("idle")
                return
            text = text[m.end():].strip()
            self.follow_until = now + float(mic.get("follow_up_s", 20))
            await self.broadcast({"type": "mic", "awake": True})
            if len(text) < 2:
                self.history_add("user", "이브야", source="voice")
                await self.broadcast({"type": "heard", "text": "이브야", "ignored": False})
                await self.speak("네, 말씀하세요.", kind="system")
                return
        elif m and len(text[m.end():].strip()) >= 2:
            text = text[m.end():].strip()
        if mic.get("mode") == "auto":
            self.follow_until = now + float(mic.get("follow_up_s", 20))
        await self.broadcast({"type": "heard", "text": text, "ignored": False})
        it = self.brain.interrupted
        if it and time.time() - it["t"] < 12:
            # 말하는 중 "응", "그래" 같은 맞장구로 끊긴 경우 → 끊긴 곳부터 이어서 말함
            if ACK_ONLY.match(text) and it.get("complete", True) and it.get("rest"):
                self.brain.interrupted = None
                self.history_add("user", text, source="voice")
                await self.broadcast({"type": "user", "text": text, "source": "voice"})
                rid = uuid.uuid4().hex[:10]
                self._cur = {"id": rid, "q": it["q"], "parts": [], "said": [], "done": True, "text": it["rest"]}
                self._reply_task = asyncio.create_task(self.speak(it["rest"], kind="reply", rid=rid))
                return
        if STOP_ONLY.match(text):
            # "그만", "잠깐" → 멈추고 조용히 기다림 (새 답을 만들지 않음)
            self.history_add("user", text, source="voice")
            await self.broadcast({"type": "user", "text": text, "source": "voice"})
            await self.broadcast({"type": "event", "text": "멈췄습니다. 말씀하세요.", "level": "info"})
            await self.set_state("idle")
            return
        await self.ask(text, source="voice")

    # ---------------- 설정 ----------------
    def _on_settings(self, patch: dict):
        if "mic" in patch:
            if "mode" in patch["mic"]:
                self.mic.set_mode(patch["mic"]["mode"])
                self.follow_until = 0.0
            if "input_device" in patch["mic"]:
                self.mic.reopen()
        v = patch.get("voice", {})
        if any(k in v for k in ("rvc_enabled", "rvc_model", "rvc_index", "processing")):
            self.voice.rvc.restart()
        if any(k in v for k in ("rvc_enabled", "rvc_model", "rvc_index", "rvc_index_rate", "rvc_protect",
                                "rvc_rms_mix", "pitch", "speed", "edge_voice")):
            self.voice.restart_prewarm(self.prewarm_phrases())     # 모델·음색 바뀌면 경고 음성 다시 생성
        if "llm" in patch or "privacy" in patch:
            self.ai.rebuild()
            self._threadsafe(self.brain.refresh_llm)
        a = patch.get("ai", {})
        if "perf" in patch:
            self._threadsafe(self._push_ai)
        ai_ = self.settings.get("ai") or {}
        cb = (ai_.get("mode") == "cloud", ai_.get("cloud_fallback", "small"), ai_.get("fallback_model"))
        cb_changed = cb != getattr(self, "_cloud_brain", cb) and (cb[0] or getattr(self, "_cloud_brain", cb)[0])
        self._cloud_brain = cb
        if any(k in a for k in ("local_model", "accel", "gpu_layers", "threads", "ctx", "local_enabled")) or cb_changed \
                or ("perf" in patch and (self.engine.backend or "cpu") == "cpu"):
            if ai_.get("mode") == "cloud" and ai_.get("cloud_fallback", "small") == "none":
                self.engine.stop()                                 # v0.18.1 클라우드 두뇌 + 대기 모델 없음 → 내장 AI 끔
            elif self.settings.get("ai", "local_enabled"):
                self.engine.restart()
            else:
                self.engine.stop()
        if any(k in a for k in ("fast_model", "local_enabled")):
            self._maybe_start_fast()
        if "ai" in patch or "privacy" in patch:
            self._threadsafe(self._push_ai)
        if "general" in patch:
            self.voice.schedule_prewarm(self.prewarm_phrases())

    # ---------------- AI 엔진 상태·자원 ----------------
    def ai_status(self) -> dict:
        try:
            from ..ai import catalog as _cat
            inst = [{"id": k, "name": (v or {}).get("name") or (_cat.get(k) or {}).get("name") or k}
                    for k, v in self.models.installed().items()]
        except Exception:  # noqa: BLE001
            inst = []
        return {**self.ai.status(), "engine": self.engine.status(), "installed": inst}

    async def _push_ai(self):
        e = self.engine
        key = (e.state, e.model_id, e.port)
        if e.state == "ready" and key != getattr(self, "_primed", None):
            self._primed = key
            asyncio.ensure_future(self.brain.prime_local())
        fe = getattr(self, "fast_engine", None)
        if fe is not None and fe.state == "ready" and self.ai.fast is not None:
            fkey = (fe.state, fe.model_id, fe.port)
            if fkey != getattr(self, "_primed_fast", None):
                self._primed_fast = fkey
                asyncio.ensure_future(self.brain.prime_local(self.ai.fast))
        now = time.time()
        if now - self._ai_push_t < 0.4:
            return
        self._ai_push_t = now
        await self.broadcast({"type": "ai", "data": self.ai_status(),
                              "models": self.models.listing(), "packs": self.models.packs()})

    def resources(self) -> dict:
        try:
            import psutil
            vm = psutil.virtual_memory()
            cpu = psutil.cpu_percent(interval=None)
            me = psutil.Process()
            eve_rss = me.memory_info().rss + sum(c.memory_info().rss for c in me.children(recursive=True))
        except Exception:  # noqa: BLE001
            vm, cpu, eve_rss = None, None, 0
        if time.time() - self._res["t"] > 5:
            self._res = {"t": time.time(), "gpu": hardware.nvidia()}
        return {"cpu_pct": cpu, "ram_used_gb": round(vm.used / 2**30, 1) if vm else None,
                "ram_total_gb": round(vm.total / 2**30, 1) if vm else None, "ram_pct": vm.percent if vm else None,
                "eve_gb": round(eve_rss / 2**30, 2), "gpu": self._res["gpu"], "ai": self.engine.usage(),
                "ai_stats": self.engine.stats, "dsp": self.mic.dsp_status()}

    def status(self) -> dict:
        vs = self.voice.status()
        return {
            "app": APP_NAME, "full": APP_FULL, "slogan": SLOGAN, "version": __version__,
            "uptime_s": round(time.time() - self.started), "control_authority": False,
            "telemetry": {"source": self.hub.source_kind, "detail": self.hub.source_detail,
                          "origin": self.hub.origin(), "scenario": self.hub.scenario,
                          "scenarios": SCENARIOS if self.sim else {}},
            "llm": {"provider": self.llm.name, "label": self.llm.label, "ok": self.brain.llm_ok,
                    "detail": getattr(self.brain, "llm_status", ""), "key_store": key_backend(),
                    "keys": {"openai": masked("openai"), "anthropic": masked("anthropic")}},
            "ai": self.ai_status(),
            "dsp": self.mic.dsp_status(), "avatar_clients": len(self.avatar_clients), "stt_reused": self.stt_reused,
            "voice_guard": {"barge": dict(getattr(self.mic, "stats", {})), "self_echo_dropped": getattr(self, "echo_dropped", 0)},
            "migration_note": getattr(self.settings, "migrated", ""),
            "mode": self.situation.mode(self.hub.snapshot(), self.alerts),
            "memory_count": self.memory.count(), "approvals": self.perms.pending_list(),
            "proactive": (self.settings.get("proactive") or {}).get("level", "normal"),
            "tts": vs["tts"], "stt": vs["stt"], "rvc": vs["rvc"], "voice_stats": vs["stats"], "voice_timings": vs.get("timings") or {},
            "voice_strict": vs["strict"], "prewarm": vs["prewarm"],
            "voice_last_error": vs["last_error"], "last_tts": vs["last_engine"], "last_voice": self.last_voice,
            "audio": {"output": "system" if self.out.available else "window", "out_error": self.out.error,
                      "mic_available": self.mic.available, "mic_error": self.mic.error,
                      "mic_open": self.mic.stream is not None},
            "server_stt": bool(self.voice.server_stt()),
            "mic_mode": self.settings.get("mic", "mode"), "awake": time.time() < self.follow_until,
            "settings": self.settings.data, "address": self.settings.address(),
            "state": self.state, "errors": self.errors[-5:],
        }


def create_app(cfg: Config, settings: Settings | None = None, greet: bool = True) -> FastAPI:
    eve = EVE(cfg, settings)

    @asynccontextmanager
    async def lifespan(app):
        await eve.start()
        nm = eve.settings.get("general", "assistant_name")
        if greet:
            eve.voice.drop_old_rvc_caches()

            def hello():
                if eve.proactive.level >= 1:
                    eve.proactive_say(eve.proactive.startup_text())
                else:
                    note = " 현재 시험 모드, 가상 데이터입니다." if eve.hub.source_kind == "sim" else ""
                    asyncio.ensure_future(eve.speak(f"{nm} 온라인. 관제 보조를 시작합니다.{note}", kind="system"))
            asyncio.get_running_loop().call_later(1.0, hello)
        yield
        if greet:
            try:
                await asyncio.wait_for(eve.speak(f"{nm}를 종료합니다.", kind="system"), 6)
                t0 = time.time()
                while (eve.out.playing or eve.out.q) and time.time() - t0 < 4:
                    await asyncio.sleep(0.1)
            except Exception:  # noqa: BLE001
                pass
        await eve.stop()

    app = FastAPI(title=APP_NAME, version=__version__, lifespan=lifespan)
    app.state.eve = eve
    web = resource_dir() / "web"
    import mimetypes
    # Windows 레지스트리에 따라 .js 가 text/plain 으로 나가면 모듈(3D 아바타)이 막히므로 고정
    mimetypes.add_type("application/javascript", ".js")
    mimetypes.add_type("model/gltf-binary", ".glb")
    app.mount("/static", StaticFiles(directory=web), name="static")

    @app.get("/")
    async def index():
        return FileResponse(web / "index.html")

    @app.get("/api/status")
    async def status():
        return eve.status()

    @app.get("/api/telemetry")
    async def telemetry():
        return eve.hub.snapshot()

    @app.get("/api/alerts")
    async def alerts():
        return [a.to_dict() for a in eve.alerts]

    @app.get("/api/history")
    async def history(limit: int = 150):
        return eve.history(limit)

    @app.post("/api/ask")
    async def ask(req: Request):
        body = await req.json()
        text = (body.get("text") or "").strip()
        if not text:
            raise HTTPException(400, "text 가 비어 있습니다")
        return await eve.ask(text, speak=bool(body.get("speak", True)))

    @app.post("/api/speech/stop")
    async def speech_stop():
        eve.stop_speaking()
        return {"ok": True}

    @app.post("/api/voice/test")
    async def voice_test(req: Request):
        body = await req.json()
        text = body.get("text") or "안녕하세요. 모빌리티랩 관제 보조 AI, 이브입니다. 1번 기체 배터리 96%, GPS 위성 18개입니다."
        asyncio.create_task(eve.speak(text, kind="system"))
        return {"ok": True}

    @app.post("/api/diagnose/voice")
    async def diagnose_voice(req: Request):
        """v0.18 내 PC 진단 — GPU·VRAM, AI 첫 글자, Winter 변환, 말하기 파이프라인(첫 소리·문장 사이 멈춤), 마이크 소음, (선택) 스피커 반향"""
        try:
            body = await req.json()
        except Exception:  # noqa: BLE001
            body = {}
        from ..voice.diagnose import run as diag
        return await diag(eve, play_sound=bool(body.get("play")), mic=bool(body.get("mic", True)))

    @app.post("/api/voice/compare")
    async def voice_compare(req: Request):
        """v0.15 RVC 적용 전·후 비교 — 같은 문장을 기본 음성과 Winter 변환 음성으로 각각 만들어 돌려줌(창에서 재생)"""
        body = await req.json()
        text = (body.get("text") or "안녕하세요. 모빌리티랩 관제 보조 AI, 이브입니다. 오늘 비행도 안전하게 함께할게요.")[:200]
        r = await eve.voice_compare(text)
        return r

    @app.get("/api/audio/{aid}")
    async def audio(aid: str):
        if aid not in eve.audio_blobs:
            raise HTTPException(404)
        data, mime, _ = eve.audio_blobs[aid]
        return Response(data, media_type=mime)

    @app.get("/api/limits")
    async def limits_get():
        from ..limits import FIELDS, DEFAULT_SOURCE
        vs = eve.hub.snapshot().get("vehicles", [])
        return {"fields": {k: {"label": v[0], "unit": v[1], "default": v[2]} for k, v in FIELDS.items()},
                "default_source": DEFAULT_SOURCE, "profiles": eve.limits.profiles(),
                "assign": (eve.settings.get("limits") or {}).get("assign", {}),
                "vehicles": [{"vid": v["vid"], "name": v.get("name"),
                              "limits": {k: x for k, x in eve.limits.for_vehicle(v["vid"], v.get("name") or "").items() if not k.startswith("_")}}
                             for v in vs]}

    @app.post("/api/limits")
    async def limits_set(req: Request):
        """기체별 운용 한계 저장 — 값은 숫자만, 출처(source)는 사용자가 적은 그대로. 기체 제어와는 무관(판단 기준만)"""
        from ..limits import FIELDS
        b = await req.json()
        profiles = {}
        for name, p in (b.get("profiles") or {}).items():
            name = str(name).strip()[:40]
            if not name:
                continue
            clean = {"source": str(p.get("source") or "사용자 설정")[:60]}
            for k in FIELDS:
                if p.get(k) not in (None, ""):
                    try:
                        clean[k] = float(p[k])
                    except (TypeError, ValueError):
                        raise HTTPException(400, f"{name}: {FIELDS[k][0]} 값은 숫자여야 합니다")
            profiles[name] = clean
        assign = {str(k): str(v) for k, v in (b.get("assign") or {}).items() if v in profiles}
        with eve.settings.lock:
            eve.settings.data["limits"] = {"profiles": {}, "assign": {}}     # 통째로 바꿈 (지운 프로필이 남지 않게)
        eve.settings.update({"limits": {"profiles": profiles, "assign": assign}})
        eve.perms.log("executed", "settings.change", {"limits": list(profiles)}, "기체별 운용 기준 변경", "user")
        return {"ok": True}

    @app.get("/api/settings")
    async def get_settings():
        return eve.settings.data

    @app.post("/api/settings")
    async def set_settings(req: Request):
        eve.settings.update(await req.json())
        await eve.broadcast({"type": "status", "status": eve.status()})
        return eve.settings.data

    @app.get("/api/devices")
    async def devices():
        return list_devices()

    @app.post("/api/mic/manual")
    async def mic_manual(req: Request):
        act = (await req.json()).get("action")
        if eve.settings.get("mic", "mode") == "off":
            raise HTTPException(409, "마이크가 꺼져 있습니다 (OFF)")
        if act == "start":
            eve.stop_speaking()
            eve.mic.manual_start()
            if eve.mic.stream is None:
                eve.mic.manual_active = False
                return JSONResponse({"ok": False, "error": eve.mic.error or "마이크 사용 불가"}, 503)
            await eve.set_state("listening")
        elif not eve.mic.manual_stop():
            await eve.set_state("idle")
        return {"ok": True}

    @app.post("/api/stt")
    async def stt(req: Request):
        """창 녹음(대체 경로) wav → 오프라인 인식 → 대화"""
        if not eve.voice.server_stt():
            return JSONResponse({"ok": False, "error": "오프라인 음성 인식 엔진 없음"}, 503)
        import numpy as np
        import soundfile as sf
        from ..audio.io import resample
        a, sr = sf.read(io.BytesIO(await req.body()), dtype="float32")
        await eve._on_utterance(np.asarray(resample(a, sr, 16000), dtype=np.float32))
        return {"ok": True}

    @app.get("/api/voices")
    async def voices():
        return {"dir": str(voices_dir()), "models": [p.name for p in sorted(voices_dir().glob("*.pth"))],
                "indexes": [p.name for p in sorted(voices_dir().glob("*.index"))], "rvc": eve.voice.rvc.status()}

    @app.post("/api/voices/upload")
    async def voice_upload(req: Request, name: str):
        """음성 모델(.pth/.index)을 사용자 폴더로 복사 — 배포본에는 포함하지 않음"""
        safe = Path(name).name
        if not safe.lower().endswith((".pth", ".index")):
            raise HTTPException(400, ".pth 또는 .index 파일만 가능합니다")
        dst = voices_dir() / safe
        with open(dst, "wb") as f:
            async for chunk in req.stream():
                f.write(chunk)
        key = "rvc_model" if safe.lower().endswith(".pth") else "rvc_index"
        eve.settings.update({"voice": {key: safe, "rvc_enabled": True}})
        return {"ok": True, "saved": str(dst)}

    @app.post("/api/voice/cache/clear")
    async def cache_clear():
        eve.voice.clear_cache()
        eve.voice.restart_prewarm(eve.prewarm_phrases())
        return {"ok": True}

    @app.post("/api/sim/scenario")
    async def scenario(req: Request):
        if not eve.sim:
            raise HTTPException(409, "시험 모드(sim)가 아닙니다")
        sc = (await req.json()).get("scenario")
        if sc not in SCENARIOS:
            raise HTTPException(400, f"시나리오: {list(SCENARIOS)}")
        eve.set_scenario(sc)
        return {"ok": True, "scenario": sc}

    # ---- 기억 관리 ----
    @app.get("/api/memory/layers")
    def memory_layers():
        from ..cog.consolidate import layers
        return {"layers": layers(eve.memory), "short_turns": len(eve.brain.short) // 2}

    @app.get("/api/memory")
    async def memory_list(kind: str | None = None, q: str | None = None, old: int = 0, project: str | None = None,
                          cat: str | None = None):
        from ..memory import CATEGORIES, TIERS, category
        items = eve.memory.list(kind or None, q or None, include_old=bool(old), project=project or None)
        for m in items:
            m["category"] = category(m)             # v0.14 사실·추정·농담·선호·경험·이브 자신
        if cat:
            items = [m for m in items if m["category"] == cat]
        return {"kinds": KINDS, "tiers": TIERS, "categories": CATEGORIES, "items": items,
                "count": eve.memory.count(), "reminders": eve.memory.reminders(),
                "plans": eve.brain.plans.items[-20:], "initiative": eve.brain.initiative.stats()}

    @app.get("/api/memory/{mid}/history")
    async def memory_history(mid: int):
        return {"items": eve.memory.history_of(mid)}

    @app.post("/api/memory")
    async def memory_add(req: Request):
        b = await req.json()
        r = eve.memory.add(b.get("kind", "note"), b.get("text", ""), float(b.get("importance", 0.7)), "user")
        eve.perms.log("executed", "memory.write", {"text": r["text"]}, "사용자가 화면에서 추가", "user")
        return r

    @app.patch("/api/memory/{mid}")
    async def memory_edit(mid: int, req: Request):
        b = await req.json()
        cur = eve.memory.get(mid)
        if cur and "text" in b and b["text"].strip() and b["text"].strip() != cur["text"]:
            r = eve.memory.correct(mid, b["text"])          # 내용 수정은 이력을 남김 (이전 내용은 '대체됨')
            mid = r["id"]
            b = {k: v for k, v in b.items() if k != "text"}
        if b.get("category"):                           # v0.14 분류 바꾸기 (예: 사실로 잘못 저장된 농담 → 농담)
            from ..memory import category_patch
            b = {**{k: v for k, v in b.items() if k != "category"}, **category_patch(b["category"])}
        r = eve.memory.update(mid, **{k: b[k] for k in ("importance", "pinned", "kind", "tier", "confidence") if k in b})
        eve.perms.log("executed", "memory.write", {"id": mid, **b}, "사용자가 화면에서 수정", "user")
        return r or JSONResponse({"error": "없음"}, 404)

    @app.delete("/api/memory/{mid}")
    async def memory_delete(mid: int):
        ok = eve.memory.delete(mid)
        eve.perms.log("executed", "memory.delete", {"id": mid}, "사용자가 화면에서 삭제", "user")
        return {"ok": ok}

    @app.get("/api/persona/learned")
    async def persona_learned():
        st = eve.brain.adapter.state()
        return {"state": {k: round(st[k], 2) for k in ("verbosity", "humor", "formality")},
                "describe": eve.brain.adapter.describe() or "아직 따로 학습된 차이가 없습니다",
                "log": st.get("log", [])[-8:], "style": eve.brain.style_note(),
                "busy": getattr(eve.proactive, "busy_reason", "")}

    @app.post("/api/persona/learned/reset")
    async def persona_learned_reset():
        eve.brain.adapter.reset()
        eve.memory.meta_set("style", "{}")
        return {"ok": True}

    @app.post("/api/memory/cleanup")
    async def memory_cleanup():
        return eve.memory.cleanup()

    @app.delete("/api/reminders/{rid}")
    async def reminder_delete(rid: int):
        eve.memory.delete_reminder(rid)
        return {"ok": True}

    # ---- 권한 ----
    @app.get("/api/permissions")
    async def permissions():
        return {"capabilities": eve.perms.table(), "pending": eve.perms.pending_list(), "audit": eve.perms.audit(150)}

    @app.post("/api/permissions")
    async def permissions_set(req: Request):
        b = await req.json()
        try:
            eve.perms.set_policy(b["capability"], b["policy"])
        except (PermissionError, ValueError, KeyError) as e:
            raise HTTPException(400, str(e))
        return {"ok": True}

    @app.post("/api/approvals/{pid}")
    async def approval(pid: int, req: Request):
        approve = bool((await req.json()).get("approve"))
        r = eve.perms.decide(pid, approve)
        eve.on_permission_decided(r)
        msg = (f"승인 확인. {r.get('result') or ''}".strip() if r["status"] == "done" else
               "알겠습니다. 하지 않을게요." if r["status"] == "rejected" else f"처리하지 못했어요: {r.get('reason', '')}")
        if r["status"] != "missing":
            eve.proactive_say(msg)
        return {k: v for k, v in r.items() if k != "run"}

    # ---- AI 엔진 키·연결 시험 ----
    @app.post("/api/llm/key")
    async def llm_key(req: Request):
        b = await req.json()
        name = b.get("provider")
        if name not in ("openai", "anthropic"):
            raise HTTPException(400, "provider: openai | anthropic")
        if b.get("delete"):
            delete_secret(name)
        else:
            key = (b.get("key") or "").strip()
            if len(key) < 10:
                raise HTTPException(400, "키가 너무 짧습니다")
            set_secret(name, key)
        eve.perms.log("executed", "settings.change", {"api_key": name}, "API 키 " + ("삭제" if b.get("delete") else "저장"), "user")
        eve.ai.rebuild()                 # 새 키로 다시 확인 (캐시 무효)
        await eve.brain.refresh_llm()
        return {"ok": True, "masked": masked(name), "store": key_backend()}

    @app.post("/api/llm/test")
    async def llm_test(req: Request):
        """외부 AI 연결 시험 — 실제 요청을 보내 응답을 받아 봄 (사용자가 버튼을 눌렀을 때만, 짧은 한 문장)"""
        try:
            b = await req.json()
        except Exception:  # noqa: BLE001
            b = {}
        eve.ai.rebuild()
        p = eve.llm
        if p.name == "none":
            return {"ok": False, "code": "not_ready", "message": "외부 AI 공급자가 선택되지 않았습니다."}
        if p.kind == "cloud":
            eve.perms.log("send", "cloud.send", {"provider": p.name, "chars": 20, "purpose": "연결 시험"}, "sent", "user")
        r = await p.test()
        await eve.ai.refresh()
        r["detail"] = r.get("message") or ("연결됨" if r.get("ok") else "")
        await eve._push_ai()
        return r

    @app.get("/api/llm/models")
    async def llm_models(provider: str | None = None):
        """선택한 공급자에서 이 키로 사용 가능한 모델 목록 (실제 서버 조회)"""
        from ..llm.providers import LLMError, make_provider
        cfg = eve._llm_cfg()
        if provider:
            cfg["provider"] = provider
        p = make_provider(cfg)
        if not hasattr(p, "list_models"):
            return {"ok": False, "models": [], "message": "모델 목록을 조회할 수 없는 공급자입니다."}
        try:
            ms = await p.list_models()
            return {"ok": True, "models": ms, "current": getattr(p, "model", "")}
        except LLMError as e:
            return {"ok": False, "models": [], **e.to_dict()}

    # ---------------- v0.4 내장 AI ----------------
    @app.get("/api/ai")
    async def ai_status():
        return {**eve.ai_status(), "models": eve.models.listing(), "packs": eve.models.packs(),
                "disk_free_gb": round(eve.models.disk_free() / 2**30, 1)}

    @app.get("/api/ai/hardware")
    async def ai_hardware(refresh: bool = False):
        hw = await asyncio.to_thread(hardware.detect, refresh)
        from ..ai.gpu_profile import recommend as gpu_recommend
        st = eve.engine.status() or {}
        try:
            mp = eve.models.path_of(eve.engine.model_id) if eve.engine.model_id else None
            mgb = round(mp.stat().st_size / 2**30, 1) if mp else 0.0
        except Exception:  # noqa: BLE001
            mgb = 0.0
        return {"hardware": hw, "recommend": hardware.recommend(hw, CATALOG),
                "gpu_profile": gpu_recommend(hw, eve.settings.get("voice") or {}, st.get("model_name") or "", mgb)}

    @app.post("/api/ai/models/{mid}/{action}")
    async def ai_model(mid: str, action: str):
        mm = eve.models
        if action == "download":
            r = mm.start(mid)
        elif action == "pause":
            mm.pause(mid)
            r = {"ok": True}
        elif action == "resume":
            r = mm.resume(mid)
        elif action == "cancel":
            await asyncio.to_thread(mm.cancel, mid)
            r = {"ok": True}
        elif action == "verify":
            r = await asyncio.to_thread(mm.verify, mid)
        elif action == "delete":
            if eve.engine.model_id == mid:
                await asyncio.to_thread(eve.engine.stop)
            r = await asyncio.to_thread(mm.delete, mid)
            if eve.settings.get("ai", "local_enabled") and mm.installed():
                eve.engine.start()
        elif action == "use":
            if not mm.path_of(mid):
                raise HTTPException(400, "설치되지 않은 모델")
            eve.settings.update({"ai": {"local_model": mid, "local_enabled": True}})
            r = {"ok": True}
        else:
            raise HTTPException(404, "알 수 없는 동작")
        await eve._push_ai()
        return r

    @app.post("/api/ai/preset/{name}")
    async def ai_preset(name: str):
        """v0.18.1 빠른 설정. 외부 전송 동의는 여기서 켜지 않음 — 사용자가 개인정보 탭에서 직접 켜야 함."""
        mm = eve.models
        if name == "cloud_claude":
            fb = eve.settings.get("ai", "fallback_model") or "qwen3-1.7b-q4km"
            eve.settings.update({"ai": {"mode": "cloud", "pin": "auto", "cloud_fallback": "small", "local_enabled": True},
                                 "llm": {"provider": "anthropic"}, "perf": {"mode": "light"}})
            dl = None
            if not mm.path_of(fb):
                try:
                    dl = mm.start(fb)                              # 끊겼을 때 쓸 작은 모델 (약 1.1GB)
                except Exception as ex:  # noqa: BLE001
                    dl = {"ok": False, "error": str(ex)[:120]}
            need = []
            try:
                prov = eve.ai.cloud
                if not prov._key():
                    need.append("key")
            except Exception:  # noqa: BLE001
                need.append("key")
            if not eve.settings.get("privacy", "cloud_consent"):
                need.append("consent")
            if not mm.path_of(fb):
                need.append("fallback_model")
            await eve._push_ai()
            return {"ok": True, "need": need, "download": dl}
        if name == "local":
            eve.settings.update({"ai": {"mode": "local", "local_enabled": True}})
            await eve._push_ai()
            return {"ok": True, "need": []}
        raise HTTPException(404, "알 수 없는 설정")

    @app.post("/api/ai/register")
    async def ai_register(req: Request):
        b = await req.json()
        r = await asyncio.to_thread(eve.models.register, b.get("path", ""), b.get("name", ""))
        await eve._push_ai()
        return r

    @app.post("/api/ai/packs/{key}/{action}")
    async def ai_pack(key: str, action: str):
        mm = eve.models
        if action == "download":
            r = mm.start_pack(key)
        elif action in ("pause", "cancel"):
            (mm.pause if action == "pause" else mm.cancel)(key)
            r = {"ok": True}
        elif action == "resume":
            r = mm.resume(key)
        elif action == "delete":
            r = await asyncio.to_thread(mm.delete_pack, key)
        else:
            raise HTTPException(404, "알 수 없는 동작")
        await eve._push_ai()
        return r

    @app.post("/api/ai/engine/{action}")
    async def ai_engine(action: str):
        if action == "start":
            eve.settings.update({"ai": {"local_enabled": True}})
            eve.engine.start()
        elif action == "stop":
            eve.settings.update({"ai": {"local_enabled": False}})
            await asyncio.to_thread(eve.engine.stop)
        elif action == "restart":
            eve.engine.restart()
        elif action == "bench":
            if not eve.engine.ready():
                return {"ok": False, "detail": eve.engine.detail or "내장 AI 가 준비되지 않았습니다"}
            stats: dict = {}
            t0 = time.time()
            out = []
            async for p in eve.ai.local.stream("한국어로 두 문장만 답하라.", [{"role": "user", "content": "드론 배터리 관리 요령 알려줘."}], stats):
                out.append(p)
            return {"ok": True, "answer": "".join(out)[:200], "first_ms": stats.get("first_ms"),
                    "tok_s": stats.get("tok_s"), "total_ms": round((time.time() - t0) * 1000)}
        else:
            raise HTTPException(404, "알 수 없는 동작")
        await eve._push_ai()
        return {"ok": True, "engine": eve.engine.status()}

    @app.get("/api/avatar/spec")
    async def avatar_spec():
        return {"version": AVATAR_API_VERSION, "ws": "/ws/avatar", "emotions": EMOTIONS, "visemes": VISEMES,
                "fps": 50, "doc": "docs/AVATAR_API.md"}

    @app.websocket("/ws/avatar")
    async def ws_avatar(ws: WebSocket):
        """아바타 프로그램용 실시간 연결 (같은 PC 전용). 받기만 하며 EVE 를 조작하는 명령은 없음"""
        host = ws.client.host if ws.client else ""
        if host not in ("127.0.0.1", "::1", "localhost", "testclient"):
            await ws.close(code=1008)
            return
        await ws.accept()
        eve.avatar_clients.add(ws)
        emo, inten = STATE_EMOTION.get(eve.state, ("neutral", 0.3))
        await ws.send_text(json.dumps({"type": "hello", "version": AVATAR_API_VERSION, "app": APP_NAME,
                                       "state": eve.state, "emotion": emo, "intensity": inten,
                                       "emotions": EMOTIONS, "visemes": VISEMES}, ensure_ascii=False))
        try:
            while True:
                await ws.receive_text()      # 연결 유지용 (보낸 내용은 무시)
        except WebSocketDisconnect:
            pass
        finally:
            eve.avatar_clients.discard(ws)

    @app.get("/api/resources")
    async def resources():
        return await asyncio.to_thread(eve.resources)

    # ---- v0.9 인격·인지 ----
    @app.get("/api/mind")
    async def mind():
        return eve.brain.cog.snapshot()

    @app.get("/api/mind/lessons")
    async def mind_lessons():
        return {"items": eve.brain.cog.reflect.list(), "kinds": {"correction": "정정받은 것", "failure": "작업 실패에서",
                "repeat": "다시 물어본 것", "procedure": "알려 주신 업무 방식", "sequence": "연달아 하는 작업"}}

    @app.patch("/api/mind/lessons/{lid}")
    async def mind_lesson_edit(lid: int, req: Request):
        b = await req.json()
        eve.brain.cog.reflect.set_active(lid, bool(b.get("active", True)))
        return {"ok": True}

    @app.delete("/api/mind/lessons/{lid}")
    async def mind_lesson_del(lid: int):
        eve.brain.cog.reflect.delete(lid)
        return {"ok": True}

    @app.post("/api/mind/reset")
    async def mind_reset(req: Request):
        part = (await req.json()).get("part")
        c = eve.brain.cog
        if part == "lessons":
            c.reflect.reset()
        elif part == "affect":
            c.affect.reset()
        elif part == "relation":
            c.relation.reset()
            eve.brain.adapter.reset()
        else:
            raise HTTPException(400, "lessons | affect | relation")
        eve.perms.log("executed", "settings.change", {"reset": part}, "사용자가 학습 데이터 초기화", "user")
        return {"ok": True}

    # ---- v0.8 업무 ----
    @app.get("/api/pc")
    async def pc(window: int = 0):
        w = eve.work
        snap = await asyncio.to_thread(w.sys.snapshot)
        win = None
        if window and eve.perms.policy("screen.read") == "allow":
            win = await asyncio.to_thread(w.window, True)
        return {"snapshot": {k: v for k, v in snap.items() if k != "procs"}, "describe": w.sys.describe(True),
                "programs": w.sys.programs(15), "anomalies": w.sys.anomalies(), "window": win,
                "screen_policy": eve.perms.policy("screen.read"), "gpu_note": "" if snap.get("gpu") else
                "GPU 사용률은 NVIDIA 그래픽 카드(nvidia-smi)가 있을 때만 측정합니다"}

    @app.get("/api/jobs")
    async def jobs():
        a = eve.work.runner.active
        return {"items": eve.work.store.list(60), "active": a.to_dict() if a and a.status in ("running", "awaiting") else None}

    @app.post("/api/jobs/{jid}/{action}")
    async def job_action(jid: str, action: str):
        w = eve.work
        if action in ("approve", "reject"):
            msg = await w.approve(jid, action == "approve")
            eve.history_add("eve", msg, engine="job", intent="job")
            return {"ok": True, "message": msg}
        if action == "cancel":
            return {"ok": w.cancel(jid)}
        if action == "undo":
            j = w.store.jobs.get(jid)
            if not j or not j.undo:
                raise HTTPException(404, "되돌릴 기록이 없습니다")
            r = await asyncio.to_thread(w.files.undo, j.undo)
            eve.perms.log("executed", "file.organize", {"job": jid, "undo": True}, f"되돌리기 {r}", "user")
            j.undo = ""
            w.store.save()
            return {"ok": True, **r}
        raise HTTPException(400, "지원하지 않는 동작")

    @app.get("/api/todos")
    async def todos(status: str = "open"):
        return {"items": eve.work.todos.list(None if status == "all" else status), "today": eve.work.todos.today()}

    @app.post("/api/todos")
    async def todo_add(req: Request):
        b = await req.json()
        from ..work.todo import parse_due
        due = b.get("due") or parse_due(b.get("text", ""))
        r = eve.work.todos.add(b.get("text", ""), due, b.get("project") or None)
        eve.perms.log("executed", "todo.write", {"text": r["text"]}, "사용자가 화면에서 추가", "user")
        return r

    @app.patch("/api/todos/{tid}")
    async def todo_edit(tid: int, req: Request):
        r = eve.work.todos.update(tid, **(await req.json()))
        eve.perms.log("executed", "todo.write", {"id": tid}, "사용자가 화면에서 수정", "user")
        return r or JSONResponse({"error": "없음"}, 404)

    @app.delete("/api/todos/{tid}")
    async def todo_delete(tid: int):
        ok = eve.work.todos.delete(tid)
        eve.perms.log("executed", "todo.delete", {"id": tid}, "사용자가 화면에서 삭제", "user")
        return {"ok": ok}

    @app.get("/api/work")
    async def work_info():
        w = eve.work
        from ..work.files import output_dir
        fmts = {}
        for name, mod in (("docx", "docx"), ("xlsx", "openpyxl"), ("pdf", "pypdf")):
            try:
                __import__(mod)
                fmts[name] = True
            except Exception:  # noqa: BLE001
                fmts[name] = False
        return {"roots": [str(r) for r in w.files.roots()], "output_dir": str(output_dir(eve.settings)), "formats": fmts,
                "apps": list(w.apps.registry().values()), "projects": (eve.settings.get("work") or {}).get("projects", []),
                "doc_external": w.doc_route_external()}

    @app.get("/api/memory/overview")
    async def memory_overview():
        m = eve.memory
        kinds = {}
        for r in m.db.execute("SELECT kind, COUNT(*) c FROM memories WHERE status='active' GROUP BY kind"):
            kinds[r["kind"]] = r["c"]
        long_term = sum(v for k, v in kinds.items() if k in ("profile", "fact", "summary", "flight", "note"))
        return {"short_term": len(eve.brain.short), "long_term": long_term, "preferences": kinds.get("preference", 0),
                "work": kinds.get("task", 0) + kinds.get("doc", 0) + kinds.get("work", 0),
                "todos_open": len(eve.work.todos.list("open")), "jobs": len(eve.work.store.jobs),
                "projects": sorted(set(m.projects()) | set((eve.settings.get("work") or {}).get("projects", []))),
                "kinds": kinds, "learned_style": eve.brain.adapter.describe()}

    @app.get("/api/memory/backups")
    async def memory_backups():
        from ..work.backup import list_backups
        return {"items": list_backups(user_dir() / "backups"), "folder": str(user_dir() / "backups")}

    @app.post("/api/memory/backup")
    async def memory_backup():
        from ..work.backup import backup, prune
        p = await asyncio.to_thread(backup, eve, user_dir() / "backups", "사용자 백업")
        prune(user_dir() / "backups")
        eve.perms.log("executed", "memory.backup", {"file": p.name}, "사용자가 화면에서 백업", "user")
        return {"ok": True, "name": p.name}

    @app.post("/api/memory/restore")
    async def memory_restore(req: Request):
        b = await req.json()
        from ..work.backup import restore
        if eve.perms.policy("memory.restore") == "deny":
            raise HTTPException(403, "권한 설정에서 기억 복원이 막혀 있습니다")
        folder = user_dir() / "backups"
        p = (folder / Path(b.get("name", "")).name)
        if not p.exists():
            raise HTTPException(404, "백업 파일이 없습니다")
        if not b.get("confirm"):
            raise HTTPException(400, "복원은 확인(confirm)이 필요합니다")
        try:
            r = await asyncio.to_thread(restore, eve, p, folder, bool(b.get("with_settings")))
        except (ValueError, KeyError, OSError) as e:
            eve.perms.log("failed", "memory.restore", {"file": p.name}, str(e), "user")
            raise HTTPException(400, str(e))
        eve.perms.log("executed", "memory.restore", {"file": p.name}, f"사용자 승인 복원: {r}", "user")
        return {"ok": True, **r}

    @app.get("/api/gcs/check")
    async def gcs_check():
        vs = eve.gcs.vehicles()
        return {"preflight": [preflight(v) for v in vs], "preflight_text": preflight_text(vs),
                "fleet": fleet_text(vs, [a.to_dict() for a in eve.alerts]), "postflight": eve.flights.summary(),
                "flights": [{k: (sorted(v) if isinstance(v, set) else v) for k, v in f.items()} for f in eve.flights.done[-10:]],
                "link": eve.gcs.name, "capabilities": eve.gcs.capabilities,
                "control": "잠김 — 이번 버전은 기체 직접 제어 기능을 활성화하지 않습니다"}

    @app.get("/api/system")
    async def system():
        from ..sysinfo import describe
        return describe(eve)

    def _ingest(payload: dict) -> int:
        if eve.hub.source_kind != "gcs":
            raise HTTPException(409, "telemetry.source 가 gcs 일 때만 받습니다")
        n = 0
        for v in payload.get("vehicles", []):
            eve.hub.update(int(v["vid"]), LIVE, **{k: val for k, val in v.items() if k in GCS_FIELDS})
            n += 1
        eve.hub.source_detail = "GCS 연동 · 수신 중"
        return n

    @app.post("/api/gcs/telemetry")
    async def gcs_telemetry(req: Request):
        return {"ok": True, "updated": _ingest(await req.json())}

    @app.websocket("/ws/gcs")
    async def ws_gcs(ws: WebSocket):
        await ws.accept()
        try:
            while True:
                msg = json.loads(await ws.receive_text())
                if msg.get("type") == "telemetry":
                    try:
                        _ingest(msg)
                    except HTTPException as e:
                        await ws.send_text(json.dumps({"ok": False, "error": e.detail}, ensure_ascii=False))
                elif msg.get("type") == "ask":
                    await ws.send_text(json.dumps({"type": "reply", "data": await eve.ask(msg.get("text", ""))},
                                                  ensure_ascii=False))
        except WebSocketDisconnect:
            pass

    @app.websocket("/ws")
    async def ws_ui(ws: WebSocket):
        await ws.accept()
        eve.clients.add(ws)
        await ws.send_text(json.dumps({"type": "hello", "status": eve.status(), "history": eve.history(80)},
                                      ensure_ascii=False, default=str))
        try:
            while True:
                msg = json.loads(await ws.receive_text())
                t = msg.get("type")
                if t == "ask":
                    asyncio.create_task(eve.ask(msg.get("text", "")))
                elif t == "status":
                    await ws.send_text(json.dumps({"type": "status", "status": eve.status()},
                                                  ensure_ascii=False, default=str))
                elif t == "stop":
                    eve.stop_speaking()
                elif t == "window_audio_end":
                    await eve.set_state("idle")
        except WebSocketDisconnect:
            pass
        finally:
            eve.clients.discard(ws)

    return app
