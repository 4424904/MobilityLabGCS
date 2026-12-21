"""v0.18 내 PC 에서 확인하는 음성·GPU 진단 — 개발 환경(GPU·마이크·스피커 없음)에서 검증하지 못한 항목을 사용자가 직접 확인.

설정 > 음성 > '내 PC 진단' 또는 `EVE.exe --diagnose` (Ubuntu: ./eve --diagnose).
각 항목은 ok(정상) / warn(동작하지만 권장과 다름) / fail(안 됨) / skip(장치·권한이 없어 못 봄) 으로 남기고,
결과는 사용자 폴더 diagnostics/ 아래에 Markdown·JSON 으로 저장됨(외부로 보내지 않음).

확인하는 것
1. GPU·VRAM: GPU 이름, VRAM 전체/남은 양, 8GB 권장 설정과 지금 설정 비교
2. AI 엔진: 상태·모델·GPU 사용 여부, 짧은 질문 하나의 첫 글자 시간(엔진이 켜져 있을 때만)
3. Winter 음성: 설정된 모델 파일·해시·index 짝, 실제 변환 성공 여부, 장치(GPU/CPU), 변환 속도(RTF)
4. 말하기 파이프라인: 세 문장 답을 실제 경로(문장 나누기 → TTS → 음색 변환)로 만들어 첫 소리 시간·문장 사이 멈춤 계산(소리는 내지 않음)
5. 마이크: 장치, 2초 동안 주변 소음 크기(조용히 있어 달라고 안내), 음성 구간 검출(VAD) 사용 가능 여부
6. 스피커·반향(선택, 소리가 남): 짧은 안내음을 내고 마이크로 되돌아오는 크기·지연을 재서 '이브 목소리를 사용자 말로 다시 듣는 위험'을 판단
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import platform
import time
from pathlib import Path

import numpy as np

SAMPLE = ["좋아요, 지금 1번 기체 배터리는 82퍼센트예요.", "바람이 조금 세지고 있어서, 복귀 여유를 넉넉히 두는 게 좋겠어요.",
          "필요하면 제가 계속 지켜볼게요."]


def _item(name: str, status: str, detail: str, **data) -> dict:
    return {"name": name, "status": status, "detail": detail, **data}


def _sha(p: Path) -> str:
    try:
        h = hashlib.sha256()
        with open(p, "rb") as f:
            for b in iter(lambda: f.read(1 << 20), b""):
                h.update(b)
        return h.hexdigest()[:12]
    except OSError:
        return ""


async def _gpu(app) -> dict:
    from ..ai import hardware
    from ..ai.gpu_profile import recommend
    try:
        gpus = await asyncio.to_thread(hardware.nvidia)
    except Exception:  # noqa: BLE001
        gpus = []
    voice = app.settings.get("voice") or {}
    if not gpus:
        return _item("GPU·VRAM", "skip", "NVIDIA GPU 를 찾지 못했어요(nvidia-smi 없음). AMD·Intel GPU 나 CPU 실행이면 정상일 수 있어요.")
    g = gpus[0]
    rec = recommend({"nvidia": gpus, "vram_gb": g["vram_total_gb"]}, voice)
    st = "ok" if g["vram_free_gb"] >= 1.0 else "warn"
    det = f"{g['name']} · VRAM {g['vram_total_gb']}GB 중 {g['vram_free_gb']}GB 남음 · 드라이버 {g['driver']}"
    if st == "warn":
        det += " — 남은 VRAM 이 1GB 미만이라 음색 변환이 CPU 로 옮겨질 수 있어요."
    return _item("GPU·VRAM", st, det, gpu=g, recommend=rec)


async def _engine(app) -> dict:
    e = app.engine.status()
    if e["state"] != "ready":
        return _item("AI 엔진", "warn" if e["state"] in ("starting", "loading") else "skip",
                     f"내장 AI 상태: {e['state']} ({e.get('detail') or ''}) — 켜진 뒤에 다시 진단하면 첫 글자 시간을 잴 수 있어요.", engine=e)
    first = None
    try:
        routes = app.ai.routes("안녕", "chat")
        prov = routes[0].provider if routes else None
        if prov is not None:
            t0 = time.time()
            async for _piece in prov.stream("한 문장으로만 답하라.", [{"role": "user", "content": "안녕"}]):
                first = (time.time() - t0) * 1000
                break
    except Exception as ex:  # noqa: BLE001
        return _item("AI 엔진", "fail", f"짧은 질문에 답하지 못했어요: {str(ex)[:120]}", engine=e)
    u = e.get("usage") or {}
    det = f"{e.get('model_name')} · 첫 글자 {first:.0f}ms" if first else f"{e.get('model_name')} · 첫 글자를 재지 못함"
    if u:
        det += f" · GPU 층 {u.get('gpu_layers', '?')}"
    st = "ok" if first and first < 4000 else "warn"
    return _item("AI 엔진", st, det + (" — 4초가 넘으면 GPU 를 안 쓰고 있을 가능성이 있어요(설정 > AI > 가속)." if st == "warn" else ""),
                 first_token_ms=round(first) if first else None, engine=e)


async def _winter(app) -> dict:
    v = app.voice
    rv = v.rvc
    voice = app.settings.get("voice") or {}
    if not voice.get("rvc_enabled"):
        return _item("Winter 음성", "skip", "음색 변환(Winter)이 꺼져 있어요(설정 > 음성).")
    st = rv.status()
    if not rv.ready:
        return _item("Winter 음성", "fail", f"음색 변환 준비 안 됨: {st.get('detail')}", rvc=st)
    model = rv.model
    idx = rv.index
    det = f"모델 {model.name if model else '?'}"
    sha = _sha(model) if model else ""
    if sha:
        det += f" (sha256 {sha})"
    det += f" · index {idx.name if idx else '없음'} · 장치 {st.get('device', '?')}"
    try:
        base = await v._base(SAMPLE[0], 0, 10)
        note = ""
        if not base:
            # 기본 음성(TTS)이 없어도 음색 변환 자체는 확인 — 내장 시험 음성(한국어 녹음)으로
            import soundfile as sf
            a, sr = sf.read(str(Path(__file__).parent / "assets" / "verify_ko.wav"), dtype="float32")
            a = a if a.ndim == 1 else a.mean(axis=1)
            note = " · 기본 음성(TTS)을 만들 수 없어 내장 시험 음성으로 변환만 확인" + (f"({v.last_error[:60]})" if v.last_error else "")
        else:
            a, sr, eng = base
        t0 = time.time()
        ca, csr = await asyncio.to_thread(rv.convert, a, sr, 90, 1)
        ms = (time.time() - t0) * 1000
        secs = len(ca) / csr
        rtf = ms / 1000 / max(secs, 0.1)
        level = float(np.sqrt(np.mean(np.asarray(ca, dtype=np.float32) ** 2)))
    except Exception as ex:  # noqa: BLE001
        return _item("Winter 음성", "fail", det + f" · 변환 실패: {str(ex)[:120]}", rvc=st)
    ok = rtf < 0.6 and level > 1e-3 and not note
    det += f" · 변환 {ms:.0f}ms / 음성 {secs:.1f}초 (RTF {rtf:.2f})" + note
    if level <= 1e-3:
        det += " — 변환 결과가 거의 무음이에요."
    elif rtf >= 0.6:
        det += " — 변환이 느려 문장 사이에 멈춤이 생길 수 있어요. GPU 처리(DirectML)를 쓰는지 확인하세요."
    return _item("Winter 음성", "ok" if ok else "warn", det, rtf=round(rtf, 2), rvc_ms=round(ms), model_sha=sha, device=st.get("device"))


async def _pipeline(app) -> dict:
    """실제 말하기 경로로 세 문장을 만들되 재생은 하지 않음 — 첫 소리 시간·문장 사이 예상 멈춤"""
    from .pronounce import first_chunks, speech_chunks
    v = app.voice
    t0 = time.time()
    chunks = []
    for i, s in enumerate(SAMPLE):
        chunks += first_chunks(s) if i == 0 else speech_chunks(s)
    futs = [asyncio.ensure_future(v.synth_sentence(c, urgent=False, level="info", prio=2, rate=0, order=time.time())) for c in chunks]
    play_end, first, stalls, voices = 0.0, None, [], set()
    for f in futs:
        try:
            r = await f
        except Exception as ex:  # noqa: BLE001
            return _item("말하기 파이프라인", "fail", f"음성 만들기 실패: {str(ex)[:120]}")
        if r.get("pcm") is None:
            return _item("말하기 파이프라인", "fail", f"음성 만들기 실패: {r.get('error') or r.get('why')}")
        now = time.time()
        voices.add(r.get("voice"))
        if first is None:
            first = (now - t0) * 1000
            play_end = now
        else:
            stalls.append(max(0.0, now - play_end) * 1000)
        play_end = max(now, play_end) + len(r["pcm"]) / r["sr"]
    mx = max(stalls) if stalls else 0.0
    st = "ok" if first < 1500 and mx < 300 else "warn"
    det = f"첫 소리 {first:.0f}ms · 문장 사이 멈춤 최대 {mx:.0f}ms (조각 {len(chunks)}개, 목소리 {', '.join(sorted(x for x in voices if x))})"
    if "winter" not in voices and (app.settings.get("voice") or {}).get("rvc_enabled"):
        st = "fail"
        det += " — Winter 가 켜져 있는데 Winter 목소리로 만들어지지 않았어요."
    elif st == "warn":
        det += " — 1.5초 넘는 첫 소리나 0.3초 넘는 멈춤은 체감될 수 있어요."
    return _item("말하기 파이프라인", st, det, first_audio_ms=round(first), max_stall_ms=round(mx), voices=sorted(x for x in voices if x))


async def _mic(app) -> dict:
    from ..audio import io as aio
    if aio.sd is None:
        return _item("마이크", "skip", "오디오 장치 모듈을 쓸 수 없어요(PortAudio).")
    devs = aio.list_devices()
    if not devs.get("inputs"):
        return _item("마이크", "skip", "입력 장치가 없어요.")
    sr = 16000
    try:
        rec = await asyncio.to_thread(lambda: aio.sd.rec(int(sr * 2.0), samplerate=sr, channels=1, dtype="float32",
                                                         device=aio._dev(app.settings.get("mic", "input_device"))))
        await asyncio.to_thread(aio.sd.wait)
    except Exception as ex:  # noqa: BLE001
        return _item("마이크", "fail", f"녹음 실패: {str(ex)[:120]}")
    x = rec[:, 0]
    rms = float(np.sqrt(np.mean(x ** 2)))
    db = 20 * np.log10(max(rms, 1e-6))
    try:
        import webrtcvad  # noqa: F401
        vad = True
    except Exception:  # noqa: BLE001
        vad = False
    st = "ok" if db < -45 else "warn"
    det = f"입력 {len(devs['inputs'])}개 · 주변 소음 {db:.0f}dBFS · 음성 구간 검출 {'있음' if vad else '없음(소리 크기로만 판단)'}"
    if st == "warn":
        det += " — 주변 소음이 커서 자동 마이크가 잘못 켜질 수 있어요. 감도를 낮추거나 헤드셋을 권해요."
    return _item("마이크", st, det, noise_dbfs=round(db, 1), vad=vad)


async def _echo(app) -> dict:
    """스피커로 짧은 소리를 내고 마이크로 되돌아오는 크기·지연 측정(소리가 남 — 사용자가 고른 때만)"""
    from ..audio import io as aio
    from ..audio.dsp import gcc_phat_delay
    if aio.sd is None or not app.out.available:
        return _item("스피커·반향", "skip", "출력 장치가 없거나 오디오 모듈을 쓸 수 없어요.")
    sr = 16000
    t = np.arange(int(sr * 0.8)) / sr
    chirp = (0.25 * np.sin(2 * np.pi * (300 + 1500 * t) * t)).astype(np.float32)
    sig = np.concatenate([np.zeros(int(sr * 0.2), np.float32), chirp, np.zeros(int(sr * 0.6), np.float32)])
    try:
        rec = await asyncio.to_thread(lambda: aio.sd.playrec(sig, samplerate=sr, channels=1, dtype="float32"))
        await asyncio.to_thread(aio.sd.wait)
    except Exception as ex:  # noqa: BLE001
        return _item("스피커·반향", "fail", f"재생·녹음 실패: {str(ex)[:120]}")
    m = rec[:, 0]
    d, conf = gcc_phat_delay(sig, m, int(sr * 0.5))
    ref_rms = float(np.sqrt(np.mean(chirp ** 2)))
    back = m[int(sr * 0.2) + d: int(sr * 0.2) + d + len(chirp)]
    back_rms = float(np.sqrt(np.mean(back ** 2))) if len(back) else 0.0
    couple_db = 20 * np.log10(max(back_rms, 1e-6) / ref_rms)
    st = "ok" if couple_db < -25 else "warn"
    det = f"되돌아온 소리 {couple_db:.0f}dB · 지연 {d / sr * 1000:.0f}ms (신뢰도 {conf:.2f})"
    det += (" — 낮아서 자기 목소리 재인식 위험이 작아요." if st == "ok" else
            " — 스피커 소리가 마이크로 크게 들어가요. 이브가 자기 말을 다시 들을 수 있어 반향 제거·글자 비교로 거르지만, 헤드셋이나 스피커 음량을 낮추길 권해요.")
    return _item("스피커·반향", st, det, coupling_db=round(couple_db, 1), delay_ms=round(d / sr * 1000))


async def run(app, play_sound: bool = False, mic: bool = True) -> dict:
    t0 = time.time()
    items = []
    for fn in (_gpu, _engine, _winter, _pipeline):
        try:
            items.append(await fn(app))
        except Exception as ex:  # noqa: BLE001
            items.append(_item(fn.__name__.strip("_"), "fail", f"진단 중 오류: {str(ex)[:150]}"))
    if mic:
        try:
            items.append(await _mic(app))
        except Exception as ex:  # noqa: BLE001
            items.append(_item("마이크", "fail", f"진단 중 오류: {str(ex)[:150]}"))
    if play_sound:
        try:
            items.append(await _echo(app))
        except Exception as ex:  # noqa: BLE001
            items.append(_item("스피커·반향", "fail", f"진단 중 오류: {str(ex)[:150]}"))
    else:
        items.append(_item("스피커·반향", "skip", "소리를 내는 시험은 '소리 내서 반향 확인'을 고르면 해요."))
    live = {}
    try:
        live = {"timings": getattr(app.voice, "timings", {}), "barge": dict(getattr(app.mic, "stats", {})),
                "self_echo_dropped": getattr(app, "echo_dropped", 0), "aec": app.mic.dsp_status()}
    except Exception:  # noqa: BLE001
        pass
    rep = {"version": _version(), "time": time.strftime("%Y-%m-%d %H:%M"), "os": f"{platform.system()} {platform.release()}",
           "secs": round(time.time() - t0, 1), "items": items, "live": live}
    rep["markdown"] = to_markdown(rep)
    try:
        from ..paths import user_dir
        d = Path(user_dir()) / "diagnostics"
        d.mkdir(parents=True, exist_ok=True)
        stem = "voice_" + time.strftime("%Y%m%d_%H%M%S")
        (d / f"{stem}.md").write_text(rep["markdown"], encoding="utf-8")
        (d / f"{stem}.json").write_text(json.dumps({k: v for k, v in rep.items() if k != "markdown"}, ensure_ascii=False, indent=1, default=str),
                                        encoding="utf-8")
        rep["saved"] = str(d / f"{stem}.md")
    except Exception:  # noqa: BLE001
        pass
    return rep


def _version() -> str:
    try:
        from .. import __version__
        return __version__
    except Exception:  # noqa: BLE001
        return "?"


def to_markdown(rep: dict) -> str:
    mark = {"ok": "정상", "warn": "주의", "fail": "안 됨", "skip": "확인 못 함"}
    lines = [f"# EVE {rep['version']} 내 PC 진단 ({rep['time']}, {rep['os']})", "",
             "| 항목 | 결과 | 내용 |", "|---|---|---|"]
    for it in rep["items"]:
        lines.append(f"| {it['name']} | {mark.get(it['status'], it['status'])} | {it['detail'].replace('|', '/')} |")
    lv = rep.get("live") or {}
    tm = lv.get("timings") or {}
    if tm:
        lines += ["", "## 이번 실행 동안 실제 대화에서 잰 값",
                  f"- 질문 → 첫 소리 평균 {tm.get('avg_question_to_audio_ms', '-')}ms, 첫 소리 준비 평균 {tm.get('avg_first_audio_ms', '-')}ms",
                  f"- 문장 사이 멈춤 평균 {tm.get('avg_stall_ms', '-')}ms, 최대(최근) {tm.get('last_max_stall_ms', '-')}ms",
                  f"- 음색 변환 평균 {tm.get('avg_rvc_ms', '-')}ms, TTS 평균 {tm.get('avg_tts_ms', '-')}ms"]
    b = lv.get("barge") or {}
    if b:
        lines.append(f"- 끼어들기 {b.get('barge', 0)}회, 이브 소리로 보고 거른 끼어들기 {b.get('barge_gated', 0)}프레임, "
                     f"자기 목소리로 보고 버린 인식 {lv.get('self_echo_dropped', 0)}회, 마이크 다시 연결 {b.get('reopen', 0)}회")
    lines += ["", "이 보고서는 이 PC 에만 저장돼요. 개발 환경에서 확인하지 못한 GPU·마이크·스피커 항목을 확인하는 데 써 주세요."]
    return "\n".join(lines)
