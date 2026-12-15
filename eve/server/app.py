"""EVE 엔진 서버 (독립 프로세스).

- EVE 창(웹 UI)과 WebSocket(/ws)으로 연결됩니다.
- 향후 GCS 패널은 같은 API 로 연결합니다 (docs/GCS_INTEGRATION.md).
- 기체로 명령을 보내는 API 는 없습니다. 조회·분석·안내·대화만 제공합니다.
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from .. import APP_FULL, APP_NAME, SLOGAN, __version__
from ..config import Config, resource_dir
from ..dialog.brain import Brain
from ..llm.providers import make_provider
from ..rules.engine import RuleEngine
from ..telemetry.hub import TelemetryHub
from ..telemetry.model import LIVE
from ..telemetry.simulator import SCENARIOS, SimulatedSource
from ..voice.manager import VoiceManager

log = logging.getLogger("eve")

GCS_FIELDS = {"armed", "mode", "lat", "lon", "alt_m", "groundspeed", "climb", "heading", "roll", "pitch",
              "battery_pct", "battery_v", "gps_fix", "satellites", "hdop", "link_pct", "wind_ms", "wind_dir",
              "home_lat", "home_lon", "status_text", "name"}


class EVE:
    """엔진 전체 상태를 묶는 객체."""

    def __init__(self, cfg: Config):
        self.cfg = cfg
        tcfg = cfg["telemetry"]
        self.hub = TelemetryHub(stale_after_s=float(tcfg.get("stale_after_s", 3.0)))
        self.sim = None
        self.source = None
        kind = tcfg.get("source", "sim")
        if kind == "sim":
            s = tcfg.get("sim", {})
            self.sim = self.source = SimulatedSource(self.hub, s.get("scenario", "normal"), s.get("vehicles", 2),
                                                     tuple(s.get("home", (37.2005, 126.8210))))
        elif kind == "mavlink":
            from ..telemetry.mavlink_source import MavlinkSource
            self.source = MavlinkSource(self.hub, tcfg.get("mavlink", {}).get("url", "udpin:0.0.0.0:14551"))
        else:  # gcs: GCS 가 /api/gcs/telemetry 또는 /ws/gcs 로 넣어 줌
            self.hub.source_kind, self.hub.source_detail = "gcs", "GCS 연동 대기 (데이터 수신 시 LIVE)"
        self.rules = RuleEngine.from_file(cfg.resolve(cfg["rules"]["file"]))
        self.voice = VoiceManager(cfg["voice"])
        self.llm = make_provider(cfg["llm"])
        a = cfg["assistant"]
        self.brain = Brain(self.hub, self.rules, self.llm, sim=self.sim, name=a.get("name", "이브"),
                           engines=self.engine_names)
        self.clients: set[WebSocket] = set()
        self.audio: dict[str, tuple[bytes, str, float]] = {}
        self.state = "idle"
        self.alerts: list = []
        self.last_spoken: dict[str, float] = {}
        self.started = time.time()
        self._tasks: list[asyncio.Task] = []

    def engine_names(self):
        return {"llm": self.llm.label if self.brain.llm_ok else "내장 규칙 대화",
                "tts": self.voice.active_tts(), "stt": self.voice.active_stt()}

    # ---------------- 수명 주기 ----------------
    async def start(self):
        if self.source:
            await self.source.start()
        await self.brain.refresh_llm()
        self._tasks.append(asyncio.create_task(self._loop()))

    async def stop(self):
        for t in self._tasks:
            t.cancel()
        if self.source:
            await self.source.stop()
        self.voice.close()

    async def _loop(self):
        tick = 0
        while True:
            await asyncio.sleep(0.5)
            tick += 1
            snap = self.hub.snapshot()
            active, new, cleared = self.rules.evaluate(snap)
            self.alerts = active
            await self.broadcast({"type": "telemetry", "data": snap})
            if new or cleared or tick % 4 == 0:
                await self.broadcast({"type": "alerts", "data": [a.to_dict() for a in active],
                                      "new": [a.to_dict() for a in new], "cleared": [a.key for a in cleared]})
            if tick % 60 == 0:
                await self.brain.refresh_llm()
                self._gc_audio()
            if self.cfg["assistant"].get("announce_alerts", True):
                for a in sorted(new, key=lambda x: x.level != "warning"):
                    if a.level == "info":
                        continue
                    gap = float(self.cfg["assistant"].get("min_announce_gap_s", 6))
                    if time.time() - self.last_spoken.get(a.key, 0) < gap:
                        continue
                    self.last_spoken[a.key] = time.time()
                    prefix = "시험 모드. " if a.origin == "SIM" else ""
                    await self.say(prefix + a.speech, kind="alert", level=a.level)

    # ---------------- 출력 ----------------
    async def broadcast(self, msg: dict):
        dead = []
        data = json.dumps(msg, ensure_ascii=False, default=str)
        for ws in self.clients:
            try:
                await ws.send_text(data)
            except Exception:  # noqa: BLE001
                dead.append(ws)
        for ws in dead:
            self.clients.discard(ws)

    async def set_state(self, state: str):
        self.state = state
        await self.broadcast({"type": "state", "state": state})

    async def say(self, text: str, kind: str = "reply", level: str = "info", reply: dict | None = None):
        out = await self.voice.synth(text)
        msg = {"type": "say", "kind": kind, "level": level, "text": text, "speech": out["speech"],
               "engine": out["engine"], "rvc": out["rvc"], "reply": reply}
        if out["audio"]:
            aid = uuid.uuid4().hex
            self.audio[aid] = (out["audio"], out["mime"], time.time())
            msg["audio_url"] = f"/api/audio/{aid}"
        await self.broadcast(msg)
        return msg

    def _gc_audio(self):
        now = time.time()
        for k in [k for k, v in self.audio.items() if now - v[2] > 300]:
            self.audio.pop(k, None)

    async def ask(self, text: str, speak: bool = True) -> dict:
        await self.set_state("analyzing")
        reply = await self.brain.ask(text)
        d = reply.to_dict()
        await self.broadcast({"type": "reply", "question": text, "data": d})
        if speak:
            m = await self.say(reply.text, kind="reply", reply=d)
            d["audio_url"], d["tts_engine"], d["speech"] = m.get("audio_url"), m["engine"], m["speech"]
        else:
            await self.set_state("idle")
        return d

    def status(self) -> dict:
        return {
            "app": APP_NAME, "full": APP_FULL, "slogan": SLOGAN, "version": __version__,
            "uptime_s": round(time.time() - self.started),
            "control_authority": False,
            "telemetry": {"source": self.hub.source_kind, "detail": self.hub.source_detail,
                          "origin": self.hub.origin(), "scenario": self.hub.scenario,
                          "scenarios": SCENARIOS if self.sim else {}},
            "llm": {"provider": self.llm.name, "label": self.llm.label, "ok": self.brain.llm_ok,
                    "detail": getattr(self.brain, "llm_status", "")},
            "tts": self.voice.tts_status(), "stt": self.voice.stt_status(),
            "rvc": dict(zip(("ok", "detail"), self.voice.rvc.status())),
            "server_stt": bool(self.voice.server_stt()),
            "state": self.state,
        }


def create_app(cfg: Config) -> FastAPI:
    eve = EVE(cfg)

    @asynccontextmanager
    async def lifespan(app):
        await eve.start()
        yield
        await eve.stop()

    app = FastAPI(title=APP_NAME, version=__version__, lifespan=lifespan)
    app.state.eve = eve
    web = resource_dir() / "web"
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

    @app.post("/api/ask")
    async def ask(req: Request):
        body = await req.json()
        text = (body.get("text") or "").strip()
        if not text:
            raise HTTPException(400, "text 가 비어 있습니다")
        return await eve.ask(text, speak=bool(body.get("speak", True)))

    @app.get("/api/audio/{aid}")
    async def audio(aid: str):
        if aid not in eve.audio:
            raise HTTPException(404)
        data, mime, _ = eve.audio[aid]
        return Response(data, media_type=mime)

    @app.post("/api/stt")
    async def stt(req: Request):
        eng = eve.voice.server_stt()
        if not eng:
            return JSONResponse({"ok": False, "error": "서버 음성 인식 엔진 없음 — 창 음성 인식을 사용하세요"}, 503)
        await eve.set_state("analyzing")
        try:
            text = await eng.transcribe(await req.body())
        except Exception as e:  # noqa: BLE001
            await eve.set_state("idle")
            return JSONResponse({"ok": False, "error": f"음성 인식 실패: {e}"}, 500)
        return {"ok": True, "text": text, "engine": eng.name}

    @app.post("/api/sim/scenario")
    async def scenario(req: Request):
        if not eve.sim:
            raise HTTPException(409, "시험 모드(sim)가 아닙니다")
        sc = (await req.json()).get("scenario")
        if sc not in SCENARIOS:
            raise HTTPException(400, f"시나리오: {list(SCENARIOS)}")
        eve.sim.set_scenario(sc)
        eve.rules.active.clear()
        return {"ok": True, "scenario": sc}

    # ---- GCS 연동 (읽기 전용 데이터 입력) ----
    def _ingest(payload: dict) -> int:
        if eve.hub.source_kind != "gcs":
            raise HTTPException(409, "telemetry.source 가 gcs 일 때만 받습니다")
        n = 0
        for v in payload.get("vehicles", []):
            vid = int(v["vid"])
            eve.hub.update(vid, LIVE, **{k: val for k, val in v.items() if k in GCS_FIELDS})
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

    # ---- EVE 창 ----
    @app.websocket("/ws")
    async def ws_ui(ws: WebSocket):
        await ws.accept()
        eve.clients.add(ws)
        await ws.send_text(json.dumps({"type": "hello", "status": eve.status()}, ensure_ascii=False, default=str))
        try:
            while True:
                msg = json.loads(await ws.receive_text())
                t = msg.get("type")
                if t == "ask":
                    asyncio.create_task(eve.ask(msg.get("text", "")))
                elif t == "state":
                    await eve.set_state(msg.get("state", "idle"))
                elif t == "status":
                    await ws.send_text(json.dumps({"type": "status", "status": eve.status()},
                                                  ensure_ascii=False, default=str))
                elif t == "greet":
                    nm = eve.cfg["assistant"].get("name", "이브")
                    data_note = "현재 시험 모드, 가상 데이터입니다." if eve.hub.source_kind == "sim" else ""
                    await eve.say(f"{nm} 온라인. 관제 보조를 시작합니다. {data_note}".strip(), kind="system")
        except WebSocketDisconnect:
            pass
        finally:
            eve.clients.discard(ws)

    return app
