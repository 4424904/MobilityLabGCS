"""v0.16 시스템 자기 인식 — "방금 뭐 했어?", "왜 이렇게 느려?", "아까 오류 왜 났어?"에 실제 기록·측정값으로 답함.

- 행동: 권한 기록(audit.jsonl)의 실행·실패·거부·승인 대기만 '한 일'로 셈. 대화로 말만 한 것은 한 일이 아님
- 느림: 마지막 답의 경로(큰/보조 모델·외부 AI·규칙), 첫 글자 시간, 이 PC 평균, CPU·메모리 사용률, 엔진 예열·처리 중 여부,
  음성 변환 시간을 함께 보고 원인 후보를 큰 순서로. 고칠 수 있는 방법은 실제 설정 항목으로
- 오류: 최근 오류(어디서·무엇)와 흔한 원인별 대응
의식·감정이 아니라 시스템 상태에 대한 기능적 자기 인식.
"""
from __future__ import annotations

import json
import re
import time

ACT_Q = re.compile(r"((방금|아까|지금까지|오늘|여태)\s*.{0,8}(뭐|무엇|무슨\s*일)(?!라고|라\b|라\s)\S*\s*(했|처리|한\s*거)|"
                   r"(진짜|정말|제대로|실제로)\s*.{0,12}(했|됐|맞췄|넣었|저장|추가|등록)\S*\s*\??$|"
                   r"(알림|할\s*일|기억|리마인더)\S*\s*.{0,8}(맞춰졌|들어갔|저장됐|추가됐|등록됐)|한\s*일\s*(알려|보여)|"
                  r"(방금|아까|오늘|지금까지)\s*(실제로\s*)?한\s*(일|거|것)\s*(이|은|는)?\s*(뭐|뭔|무엇|알려|있))")
PERF_Q = re.compile(r"((왜|요즘|오늘|지금|너무|많이|자꾸)\s*.{0,10}(느려|느리|느린|늦어|늦게|오래\s*걸|버벅|렉\s*걸|답답))|"
                    r"(답|대답|반응|말)\S*\s*.{0,6}(느려|늦어|오래\s*걸)")
ERR_Q = re.compile(r"(오류|에러|문제|고장)\S*\s*.{0,10}(왜|뭐|났|생겼|떴|원인)|(왜|뭐)\s*.{0,6}(오류|에러)")

CAP_NAME = {"memory.write": "기억 저장", "reminder.create": "알림", "todo.write": "할 일", "file.read": "파일 읽기",
            "file.write": "파일 저장", "draft.write": "초안", "app.launch": "프로그램 실행", "cloud.send": "외부 AI 전송",
            "vehicle.command": "기체 제어 요청", "memory.delete": "기억 삭제", "todo.delete": "할 일 삭제",
            "settings.change": "설정 변경", "history.export": "기록 내보내기", "file.organize": "폴더 정리",
            "cloud.documents": "외부 AI 문서 처리", "reminder.delete": "알림 삭제"}


# v0.17 기억 읽기·시스템 조회는 '한 일'로 세지 않음 (장시간 실행 실측: "실제로 한 일: memory.read, memory.read …")
READ_ONLY = {"memory.read", "system.read", "telemetry.read", "history.read"}


def recent_actions(audit_path, window_s: float = 3 * 3600, now: float | None = None) -> list[dict]:
    now = now or time.time()
    out = []
    try:
        with open(audit_path, encoding="utf-8") as f:
            for line in f:
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                if r.get("t", 0) >= now - window_s and r.get("event") in ("executed", "failed", "denied", "rejected", "requested") \
                        and r.get("capability") not in READ_ONLY:
                    out.append(r)
    except OSError:
        return []
    # 승인 대기 후 실행된 건 실행만 남김
    done = {(r.get("capability"), json.dumps(r.get("params"), sort_keys=True, ensure_ascii=False)) for r in out if r["event"] == "executed"}
    return [r for r in out if not (r["event"] == "requested" and
                                   (r.get("capability"), json.dumps(r.get("params"), sort_keys=True, ensure_ascii=False)) in done)]


def actions_reply(acts: list[dict]) -> str:
    if not acts:
        return "최근 몇 시간 동안 제가 실제로 실행한 일은 없어요. 대화만 했어요."
    ex = [r for r in acts if r["event"] == "executed"]
    bad = [r for r in acts if r["event"] in ("failed", "denied", "rejected")]
    wait = [r for r in acts if r["event"] == "requested"]

    def one(r):
        name = CAP_NAME.get(r.get("capability"), "기타 작업")
        p = r.get("params") or {}
        if isinstance(p.get("steps"), list):
            what = f" {len(p['steps'])}개 추가({', '.join(str(x)[:14] for x in p['steps'][:3])}{'…' if len(p['steps']) > 3 else ''})"
        elif p.get("text"):
            t = re.sub(r"\s*\((말한 날|AI 추출)[^)]*\)?\s*$", "", str(p["text"]))           # v0.17 기록 꼬리표는 빼고
            t = re.sub(r"^\[[^\]]*\]\s*(\d{1,2}/\d{1,2}\s*)?", "", t)
            what = f" '{t[:24]}{'…' if len(t) > 24 else ''}'"
        else:
            res = re.sub(r"^(바로 실행|승인 후 실행|자동 허용):\s*", "", str(r.get("result") or ""))[:40]
            what = f"({res})" if res and res not in ("None", "ok", "") and not res.isdigit() else ""
        return f"{time.strftime('%H:%M', time.localtime(r['t']))} {name}{what}"
    parts = []
    if ex:
        parts.append("실제로 한 일: " + ", ".join(one(r) for r in ex[-5:]))
    if bad:
        parts.append("못 한 일: " + ", ".join(one(r) + f" — {r['event'] == 'failed' and '실패' or '거부'}" for r in bad[-3:]))
    if wait:
        parts.append("승인 기다리는 일: " + ", ".join(one(r) for r in wait[-3:]))
    return ". ".join(parts) + ". 기록에 없는 건 하지 않은 거예요."


def perf_facts(eve) -> dict:
    f = {}
    try:
        import psutil
        f["cpu"] = psutil.cpu_percent(interval=0.3)
        vm = psutil.virtual_memory()
        f["ram_used"], f["ram_avail_gb"] = vm.percent, round(vm.available / 2**30, 1)
    except Exception:  # noqa: BLE001
        pass
    try:
        router = eve.ai
        lr = router.last_route or {}
        f["route"] = {"provider": lr.get("provider"), "model": lr.get("model"), "role": lr.get("engine_role"),
                      "first_ms": lr.get("first_ms"), "pick": (lr.get("plan") or {}).get("pick"), "why": (lr.get("plan") or {}).get("why")}
        e = eve.engine
        f["engine"] = {"state": e.state, "backend": getattr(e, "backend", ""), "busy": bool(getattr(e, "busy", 0)),
                       "avg_first_ms": (e.stats or {}).get("avg_first_ms"), "model": (e.status() or {}).get("model_name")}
        pr = getattr(router.local, "_priming", None)
        f["engine"]["priming"] = bool(pr is not None and not pr.done())
        fe = getattr(eve, "fast_engine", None)
        if fe is not None:
            f["fast"] = {"state": fe.state, "off": getattr(fe, "off_reason", "")}
    except Exception:  # noqa: BLE001
        pass
    try:
        t = eve.voice.timings if hasattr(eve.voice, "timings") else {}
        f["voice"] = {"rvc_ms": t.get("avg_rvc_ms"), "q2a_ms": t.get("avg_question_to_audio_ms"),
                      "device": (eve.voice.rvc.info or {}).get("device")}
    except Exception:  # noqa: BLE001
        pass
    return f


def perf_reply(f: dict) -> tuple[str, list[str]]:
    """반환: (말, 원인 후보 목록). 측정값이 말해 주는 것만"""
    causes, fixes = [], []
    eng, rt = f.get("engine") or {}, f.get("route") or {}
    if eng.get("state") not in (None, "ready"):
        causes.append(f"내장 AI 엔진이 아직 준비 중이에요(상태: {eng.get('state')})")
    if eng.get("priming"):
        causes.append("내장 AI 가 대화 문맥을 미리 읽는 중이라 첫 답이 늦어질 수 있어요")
    avg = eng.get("avg_first_ms")
    if avg and avg > 15000:
        causes.append(f"지금 모델({eng.get('model') or '-'})은 이 PC 에서 첫 글자까지 평균 {avg / 1000:.0f}초 걸려요"
                      + ("(CPU 로만 계산 중)" if eng.get("backend") in ("cpu", "") else ""))
        fixes.append("설정 > AI 엔진에서 더 작은 모델을 고르거나, GPU 가 있으면 GPU 가속을 켜면 빨라져요")
        if (f.get("fast") or {}).get("off"):
            fixes.append(f"보조 모델은 꺼져 있어요({f['fast']['off']})")
    elif (rt.get("first_ms") or 0) > 15000:
        # 평균은 괜찮아도 방금 답이 느렸으면 그 측정값이 원인 — '느린 원인이 없다'고 하지 않음
        causes.append(f"방금 답은 {rt.get('model') or rt.get('provider') or 'AI'}가 첫 글자까지 {rt['first_ms'] / 1000:.1f}초 걸렸어요"
                      + ("(GPU 없이 CPU 로만 계산)" if eng.get("backend") in ("cpu", "") else ""))
        fixes.append("짧은 질문은 보통 더 빨라요. 계속 느리면 설정 > AI 엔진에서 더 작은 모델이나 GPU 가속을 쓰면 돼요")
    if (f.get("cpu") or 0) >= 85:
        causes.append(f"CPU 사용률이 {f['cpu']:.0f}%로 높아요")
        fixes.append("다른 무거운 프로그램을 닫으면 나아져요")
    if (f.get("ram_used") or 0) >= 90:
        causes.append(f"메모리를 {f['ram_used']:.0f}% 쓰고 있어 디스크 교환이 일어날 수 있어요(남은 {f.get('ram_avail_gb')}GB)")
    v = f.get("voice") or {}
    if v.get("rvc_ms") and v["rvc_ms"] > 2500:
        causes.append(f"Winter 음색 변환이 문장마다 평균 {v['rvc_ms'] / 1000:.1f}초 걸려요({v.get('device') or 'CPU'})")
    if not causes:
        last = (f" 방금 답은 {rt.get('model') or rt.get('provider')}가 첫 글자까지 {rt['first_ms'] / 1000:.1f}초 걸렸어요."
                if rt.get("first_ms") else "")
        return ("지금 측정값으로는 특별히 느린 원인이 보이지 않아요." + last + " 어떤 순간이 느렸는지 말씀해 주시면 그때 기록을 볼게요.", [])
    say = "지금 측정값으로 보이는 원인은 이래요. " + " ".join(c.rstrip(".") + "." for c in causes[:3])
    if fixes:
        say += " " + " ".join(fixes[:2]) + "."
    return say, causes


ERR_HINT = [(r"(음성 모델|\.pth|변환 점검)", "설정 > 음성 출력에서 Winter 모델 위치와 점검 결과를 확인해 주세요"),
            (r"(시간 초과|timeout|응답하지)", "AI 엔진이 느리거나 멈췄던 거예요. 같은 일이 반복되면 더 작은 모델을 쓰는 게 좋아요"),
            (r"(연결|connect|refused|네트워크)", "연결 문제예요. 인터넷이나 GCS 연결 상태를 확인해 주세요"),
            (r"(권한|permission|denied)", "권한 설정 때문에 막힌 거예요. 설정 > 권한에서 확인할 수 있어요"),
            (r"(마이크|오디오|장치)", "소리 장치 문제예요. 설정 > 마이크·소리에서 장치를 다시 골라 주세요")]


def errors_reply(errors: list[dict], now: float | None = None) -> str:
    now = now or time.time()
    recent = [e for e in errors if now - e.get("t", 0) < 6 * 3600]
    if not recent:
        return "최근 기록된 오류는 없어요."
    e = recent[-1]
    hint = next((h for p, h in ERR_HINT if re.search(p, e.get("msg", ""), re.I)), "기록만으로는 원인을 단정하기 어려워요")
    more = f" 그 전에도 {len(recent) - 1}건 더 있었어요." if len(recent) > 1 else ""
    return f"{time.strftime('%H:%M', time.localtime(e['t']))}에 {e.get('where')}에서 난 오류예요: {e.get('msg', '')[:80]}. {hint}.{more}"
