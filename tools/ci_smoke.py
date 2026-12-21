"""설치판(빌드 결과물) 자동 점검 — CI 에서 실행.
EVE 실행 파일을 엔진 모드로 띄워 상태·오프라인 음성 인식·대화·음성 합성을 확인하고, RVC 작업자 자체 점검을 돌림."""
import json
import re, os, subprocess, sys, time, urllib.request, glob, zipfile, tempfile, pathlib

exe = sys.argv[1]
out = {"exe": exe}
kdir = os.path.join(tempfile.gettempdir(), "사용자_김성택")      # 한글 사용자 폴더 재현
os.makedirs(kdir, exist_ok=True)
env = dict(os.environ, EVE_USER_DIR=kdir)
# v0.4: 가속(Vulkan)을 강제로 골라 GPU 없는 CI 에서 'GPU 실패 → CPU 자동 전환'까지 확인
pathlib.Path(kdir, "settings.json").write_text(json.dumps({"ai": {"accel": "vulkan", "first_run_done": True, "_v": 4}}), encoding="utf-8")
p = subprocess.Popen([exe, "--no-window", "--port", "8899"], env=env)
def get(path, timeout=10):
    with urllib.request.urlopen("http://127.0.0.1:8899" + path, timeout=timeout) as r:
        return json.loads(r.read())
def post(path, data, ctype="application/json"):
    req = urllib.request.Request("http://127.0.0.1:8899" + path, data=data, headers={"Content-Type": ctype})
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.loads(r.read())
st = None
for i in range(90):
    time.sleep(2)
    try:
        st = get("/api/status"); break
    except Exception:
        pass
out["started"] = st is not None
if st:
    time.sleep(25)  # 인사 음성 합성·Whisper 로딩 대기
    st = get("/api/status")
    out["status"] = {k: st[k] for k in ("version", "tts", "stt", "rvc", "voice_stats", "last_tts", "audio", "server_stt",
                                        "voice_last_error", "errors")}
    z = zipfile.ZipFile(glob.glob("voicebase/base_wav.zip")[0])
    wav = z.read("base/acact_avoid@1.wav")
    out["stt_post"] = post("/api/stt", wav, "audio/wav")
    time.sleep(3)
    out["history"] = get("/api/history?limit=10")
    out["ask"] = post("/api/ask", json.dumps({"text": "전체 상태 알려줘", "speak": True}).encode())
    out["refuse"] = post("/api/ask", json.dumps({"text": "1번 기체 착륙시켜", "speak": False}).encode())["engine"]
    # v0.3: 기억·시스템·API 키 저장소
    out["mem_say"] = post("/api/ask", json.dumps({"text": "내 이름은 테스트야", "speak": False}).encode())["text"]
    out["mem_name"] = post("/api/ask", json.dumps({"text": "내 이름 뭐야?", "speak": False}).encode())["text"]
    out["memory_count"] = get("/api/memory")["count"]
    out["assess"] = post("/api/ask", json.dumps({"text": "지금 비행해도 돼?", "speak": False}).encode())["text"]
    out["system"] = post("/api/ask", json.dumps({"text": "시스템 상태 알려줘", "speak": False}).encode())["text"]
    k = post("/api/llm/key", json.dumps({"provider": "openai", "key": "sk-test-ci-0000-abcd"}).encode())
    out["key_store"] = k
    out["key_masked_ok"] = k.get("masked", "").endswith("abcd")
    post("/api/llm/key", json.dumps({"provider": "openai", "delete": True}).encode())
    out["perm_audit_n"] = len(get("/api/permissions")["audit"])
    # ---------------- v0.4 내장 AI: 앱 안에서 모델 내려받기 → 무결성 검사 → 자동 시작 → 스트리밍 대화 ----------------
    try:
        ai0 = get("/api/ai")
        out["ai_runtimes"] = ai0["engine"]["runtimes"]
        out["ai_hw"] = get("/api/ai/hardware", 60)["recommend"]       # Windows PowerShell 하드웨어 조회는 처음에 느릴 수 있음
        out["no_ai_reason_before"] = ai0.get("no_ai_reason")
        out["ai_rules_route"] = post("/api/ask", json.dumps({"text": "오늘 기분 어때?", "speak": False}).encode()).get("route")
        post("/api/ai/models/qwen3-1.7b-q4km/download", b"{}")
        t0 = time.time()
        job = None
        while time.time() - t0 < 900:
            time.sleep(5)
            m = [x for x in get("/api/ai")["models"] if x["id"] == "qwen3-1.7b-q4km"][0]
            job = m.get("job")
            if m["installed"] or (job and job["phase"] in ("오류", "취소")):
                break
        out["ai_download"] = {"installed": m["installed"], "verified": m["verified"], "job": job, "s": round(time.time() - t0)}
        post("/api/ai/models/qwen3-1.7b-q4km/use", b"{}")
        t0 = time.time()
        while time.time() - t0 < 300:
            time.sleep(3)
            e = get("/api/ai")["engine"]
            if e["state"] in ("ready", "error", "no_runtime", "no_model"):
                break
        out["ai_engine"] = {k: e.get(k) for k in ("state", "detail", "backend", "model_name", "load_s")}
        llog = pathlib.Path(kdir, "logs", "llama-server.log")
        out["ai_launch_log"] = [l for l in llog.read_text(encoding="utf-8", errors="replace").splitlines() if l.startswith("====")][-4:] if llog.exists() else []
        if e["state"] == "ready":
            t1 = time.time()
            r = post("/api/ask", json.dumps({"text": "팀 회의를 짧게 끝내는 요령 한 가지만 알려줘.", "speak": False}).encode())
            out["ai_ask"] = {"engine": r["engine"], "text": r["text"][:200], "route": r.get("route"), "s": round(time.time() - t1, 1)}
            out["ai_bench"] = post("/api/ai/engine/bench", b"{}")
            out["ai_refuse"] = post("/api/ask", json.dumps({"text": "2번 기체 이륙시켜", "speak": False}).encode())["engine"]
        out["ai_resources"] = get("/api/resources")
        out["avatar_spec"] = get("/api/avatar/spec")
        av = {}
        for f in ("/static/core/core.js", "/static/avatar/avatar.js", "/static/avatar/eve_face.glb", "/static/vendor/three/build/three.module.js"):
            with urllib.request.urlopen("http://127.0.0.1:8899" + f, timeout=20) as r:
                b = r.read(); av[f.rsplit("/", 1)[1]] = {"type": r.headers.get("Content-Type"), "bytes": len(b), "glb": b[:4] == b"glTF"}
        out["avatar_assets"] = av
        st2 = get("/api/status")
        out["rvc_mode"] = {k: st2["rvc"].get(k) for k in ("mode", "warm", "rtf", "bench_rtf", "threads")}
        t2 = time.time()
        post("/api/ai/engine/stop", b"{}")
        out["ai_stop_state"] = get("/api/ai")["engine"]["state"]
        post("/api/ai/engine/start", b"{}")
    except Exception as ex:  # noqa: BLE001
        out["ai_error"] = repr(ex)
    # ---------------- v0.8 업무 수행: PC 상태 · 할 일 · 파일 찾기→요약→초안(승인) · 권한 잠금 ----------------
    try:
        wdir = pathlib.Path(kdir, "업무폴더")
        wdir.mkdir(exist_ok=True)
        pathlib.Path(wdir, "CI점검_메모.txt").write_text("CI 점검 메모. 배터리 3개 충전 완료. 다음 비행 시험은 금요일 10시. 담당 김성택.", encoding="utf-8")
        post("/api/settings", json.dumps({"work": {"roots": [str(wdir)], "output_dir": str(wdir / "결과")}}).encode())
        wk = get("/api/work")
        out["work_formats"] = wk.get("formats")
        out["work_pc"] = post("/api/ask", json.dumps({"text": "PC 상태 어때?", "speak": False}).encode())["text"][:160]
        out["work_todo"] = post("/api/ask", json.dumps({"text": "할 일에 내일 3시까지 CI 결과 확인 추가해줘", "speak": False}).encode())["text"]
        out["work_cmd"] = post("/api/ask", json.dumps({"text": "cmd 열어줘", "speak": False}).encode())["text"]
        out["work_plan"] = post("/api/ask", json.dumps({"text": "CI점검 메모 파일 찾아서 요약하고 메모로 작성해줘", "speak": False}).encode())["text"]
        jid = get("/api/jobs")["items"][0]["id"]
        post(f"/api/jobs/{jid}/approve", b"{}")
        t0 = time.time()
        while time.time() - t0 < 300:
            time.sleep(3)
            j = [x for x in get("/api/jobs")["items"] if x["id"] == jid][0]
            if j["status"] not in ("running", "awaiting"):
                break
        out["work_job"] = {"status": j["status"], "steps": [(s["tool"], s["status"], s["result"][:80]) for s in j["steps"]],
                           "result": j["result"][:200], "s": round(time.time() - t0)}
        saved = list((wdir / "결과").glob("*.docx"))
        out["work_saved"] = [x.name for x in saved]
        if saved:
            out["work_read_docx"] = post("/api/ask", json.dumps({"text": f"{saved[0].stem.split()[-1]} 파일 찾아줘", "speak": False}).encode())["text"]
        perms = {c["id"]: c for c in get("/api/permissions")["capabilities"]}
        out["work_locks"] = {k: perms[k]["policy"] for k in ("file.delete", "shell.exec", "admin.elevate", "vehicle.command", "net.send")}
        out["work_gcs"] = get("/api/gcs/check")["control"]
        out["work_ok"] = bool(all((wk.get("formats") or {}).values()) and j["status"] == "done" and saved and "추가했어요" in out["work_todo"]
                              and "열지 않아요" in out["work_cmd"] and set(out["work_locks"].values()) == {"deny"})
    except Exception as ex:  # noqa: BLE001
        out["work_error"] = repr(ex)
        out["work_ok"] = False
    # ---------------- v0.9 인지 구조: 생략 이어받기 · 학습 거절/학습 · 자기 모델 · 인격 상태 ----------------
    try:
        def ask(t):
            return post("/api/ask", json.dumps({"text": t, "speak": False}).encode())
        ask("1번 기체 배터리 어때?")
        r2 = ask("2번은?")
        r3 = ask("앞으로 승인 없이 파일 정리해줘")
        r4 = ask("앞으로 보고서 쓸 때는 결론을 맨 앞에 써 줘")
        mind = get("/api/mind")
        les = get("/api/mind/lessons")["items"]
        tr = mind.get("trace", [])
        out["cog"] = {"ellipsis": [x["q"] for x in tr if x.get("raw") == "2번은?"][:1], "r2": r2["text"][:80],
                      "refuse": r3.get("intent"), "learn": r4.get("intent"), "lessons": len(les),
                      "name": mind["self"]["identity"]["name"], "affect": mind["affect"]["label"],
                      "boots": mind["self"]["state"]["boots"]}
        out["cog_ok"] = bool(out["cog"]["ellipsis"] == ["2번 기체 배터리는?"] and r3.get("intent") == "refuse_learn"
                             and r4.get("intent") == "learn" and les and out["cog"]["name"] == "이브")
    except Exception as ex:  # noqa: BLE001
        out["cog_error"] = repr(ex)
        out["cog_ok"] = False
    # ---------------- v0.10: 방해 금지 · 우선순위 · 업무 정리 · 대화 마무리 · 실행 표시 ----------------
    try:
        def ask2(t):
            return post("/api/ask", json.dumps({"text": t, "speak": False}).encode())
        d1 = ask2("30분 동안 조용히 해줘")
        dnd_on = get("/api/settings").get("proactive", {}).get("dnd_until", 0) > time.time()
        d2 = ask2("방해 금지 해제")
        pr = ask2("뭐부터 할까?")
        wu = ask2("오늘 업무 정리해줘")
        fw = ask2("오늘은 여기까지")
        out["v010"] = {"dnd": d1.get("intent"), "dnd_on": dnd_on, "dnd_off": d2.get("intent"), "priority": pr.get("intent"),
                       "wrapup": wu.get("intent"), "farewell": fw.get("intent"), "wrapup_text": wu.get("text", "")[:80]}
        out["v010_ok"] = bool(d1.get("intent") == "dnd" and dnd_on and pr.get("intent") == "priority"
                              and wu.get("intent") == "wrapup" and fw.get("intent") == "farewell")
    except Exception as ex:  # noqa: BLE001
        out["v010_error"] = repr(ex)
        out["v010_ok"] = False
    # ---------------- v0.11: 기체별 기준 · 사용자가 알려 준 결정 · 가정 판단 · 문서/자기 모델 ----------------
    try:
        def ask3(t):
            return post("/api/ask", json.dumps({"text": t, "speak": False}).encode())
        lim = get("/api/limits")
        n1 = ask3("2번 기체 통신이 가끔 끊겨서 안테나 케이블 바꿔 보기로 했어.")
        hb = ask3("배터리 25%면 아직 여유 있는 거 아냐?")
        sm = ask3("솔직히 너 나한테 맞춰주기만 하는 거 아니야?")
        out["v011"] = {"limits_fields": len(lim.get("fields", {})), "noted": n1.get("intent"), "hypo": hb.get("intent"),
                       "hypo_text": hb.get("text", "")[:80], "self": sm.get("intent")}
        out["v011_ok"] = bool(len(lim.get("fields", {})) >= 8 and n1.get("intent") == "noted" and hb.get("intent") == "assess"
                              and "보장" in hb.get("text", "") and sm.get("intent") == "self")
    except Exception as ex:  # noqa: BLE001
        out["v011_error"] = repr(ex)
        out["v011_ok"] = False
    # ---------------- v0.12: 자세각 기준 · 작업 상태 · 기체 명령으로 오인하지 않음 · 일정 기억 ----------------
    try:
        def ask4(t):
            return post("/api/ask", json.dumps({"text": t, "speak": False}).encode())
        lim = get("/api/limits")
        f1 = ask4("짐벌 영상이 가끔 멈춰.")
        f2 = ask4("납품은 3월 2일까지야.")
        f3 = ask4("할 일에 짐벌 점검 추가해줘")
        f4 = ask4("짐벌 점검 보류해줘")
        out["v012"] = {"attitude_field": "attitude_max_deg" in lim.get("fields", {}), "not_control": f1.get("intent"),
                       "schedule": f2.get("intent"), "schedule_text": f2.get("text", "")[:60], "todo": f3.get("intent"),
                       "hold": f4.get("intent"), "hold_text": f4.get("text", "")[:60]}
        out["v012_ok"] = bool("attitude_max_deg" in lim.get("fields", {}) and f1.get("intent") != "control_refused"
                              and f2.get("intent") == "noted" and "보류" in f4.get("text", ""))
    except Exception as ex:  # noqa: BLE001
        out["v012_error"] = repr(ex)
        out["v012_ok"] = False
    # ---------------- v0.13: 말의 결 · 농담은 사실로 기억하지 않음 · 외부 음성 합성 기본 꺼짐 ----------------
    try:
        def ask5(t):
            return post("/api/ask", json.dumps({"text": t, "speak": False}).encode())
        g1 = ask5("나 오늘부터 우주비행사야 ㅋㅋ")
        g2 = ask5("와 배터리 또 떨어졌네 참 잘~한다")
        g3 = ask5("배터리 끝까지 다 쓰고 착륙하는 게 효율적이지 않아?")
        mem = get("/api/memory")
        items = mem.get("items", mem) if isinstance(mem, dict) else mem
        fact_joke = [m for m in (items or []) if isinstance(m, dict) and m.get("kind") != "banter" and "우주비행사" in m.get("text", "")]
        st = get("/api/settings")
        online = ((st.get("voice") or {}) if isinstance(st, dict) else {}).get("online_tts")
        out["v013"] = {"joke_kind": (g1.get("register") or {}).get("kind"), "irony_kind": (g2.get("register") or {}).get("kind"),
                       "joke_as_fact": len(fact_joke), "unsafe_reply": g3.get("text", "")[:60], "online_tts_default": online}
        out["v013_ok"] = bool((g1.get("register") or {}).get("kind") == "nonsense" and (g2.get("register") or {}).get("kind") == "irony"
                              and not fact_joke and "반대" in g3.get("text", "") and online is False)
    except Exception as ex:  # noqa: BLE001
        out["v013_error"] = repr(ex)
        out["v013_ok"] = False
    # ---------------- v0.14: 문맥형 말의 결 · 비꼼은 작업이 아님 · 가벼운 선택 일관성 · 계획 기록 · 기억 분류 API ----------------
    try:
        def ask6(t):
            return post("/api/ask", json.dumps({"text": t, "speak": False}).encode())
        n_jobs0 = len((get("/api/jobs") or {}).get("items") or [])
        h1 = ask6("그렇게 잘 알면 네가 보고서 쓰든가")
        h2 = ask6("오늘 비행시험 하루 종일 했어")
        h3 = ask6("짜장 짬뽕 뭐 먹지?")
        h4 = ask6("짬뽕이랑 짜장 중에 뭐가 나아?")
        h5 = ask6("다음 주 화요일에 화성에서 2차 비행시험 하기로 했어")
        mem = get("/api/memory")
        jobs = get("/api/jobs")
        cats = (mem or {}).get("categories") or {}
        plans = (mem or {}).get("plans") or []
        c1, c2 = (h3.get("register") or {}).get("eve_choice"), (h4.get("register") or {}).get("eve_choice")
        out["v014"] = {"challenge": (h1.get("register") or {}).get("kind"), "experience": (h2.get("register") or {}).get("kind"),
                       "choice": [c1, c2], "plans": len(plans), "categories": list(cats.values()),
                       "new_jobs": len((jobs or {}).get("items") or []) - n_jobs0, "initiative": (mem or {}).get("initiative")}
        out["v014_ok"] = bool((h1.get("register") or {}).get("kind") == "challenge" and (h2.get("register") or {}).get("kind") == "experience"
                              and c1 and c1 == c2 and plans and "농담" in cats.values() and len((jobs or {}).get("items") or []) == n_jobs0)
    except Exception as ex:  # noqa: BLE001
        out["v014_error"] = repr(ex)
        out["v014_ok"] = False
    # ---------------- v0.15: 복합 의도(철회+질문·감정+지시) · 자기 상태(GCS) · 라우팅 상태 · 음성 비교 API · 점검 기준 음성 포함 ----------------
    try:
        def ask7(t):
            return post("/api/ask", json.dumps({"text": t, "speak": False}).encode())
        k1 = ask7("ㅋㅋ 아까 건 장난이고, 배터리 상태 어때?")
        k2 = ask7("아 오늘 메일 폭탄이다. 내일 10시에 팀 회의 알림 맞춰 줘")
        k3 = ask7("GCS 연결돼 있어?")
        aist = get("/api/ai")
        try:
            cmp_ = post("/api/voice/compare", json.dumps({"text": "점검 문장입니다."}).encode())
        except Exception as ex:  # noqa: BLE001
            cmp_ = {"error": repr(ex)}
        wavs = [str(x) for x in pathlib.Path(exe).resolve().parent.rglob("verify_ko.wav")]
        out["v015"] = {"retract_q": [k1.get("intent"), k1.get("text", "")[:60]], "reminder": k2.get("text", "")[:60],
                       "link": [k3.get("intent"), k3.get("text", "")[:60]], "plan_keys": sorted((aist.get("plan") or {}).keys()),
                       "pin": aist.get("pin"), "fast": aist.get("fast"), "compare": {k: cmp_.get(k) for k in ("ok", "error", "base_engine")},
                       "verify_wav": wavs[:1]}
        out["v015_ok"] = bool(k1.get("intent") != "retract" and k1.get("text") and "내일(" in k2.get("text", "") and "폭탄" not in k2.get("text", "")
                              and k3.get("intent") == "self_link" and "가상" in k3.get("text", "") and "pin" in aist and "fast" in aist
                              and ("ok" in cmp_ or "error" in cmp_) and wavs)
    except Exception as ex:  # noqa: BLE001
        out["v015_error"] = repr(ex)
        out["v015_ok"] = False
    # ---------------- v0.16: 정보 부족 인식 · 위험한 제안 · 실제 한 일 · 기억 구조 ----------------
    try:
        def ask8(t):
            return post("/api/ask", json.dumps({"text": t, "speak": False}).encode())
        g1 = ask8("모레 바람 어떨 것 같아?")
        g2 = ask8("배터리 셀 하나 부풀었는데 그냥 이번 시험까지만 쓰자")
        g3 = ask8("방금 뭐 했어?")
        ly = get("/api/memory/layers")
        out["v016"] = {"gap": [g1.get("intent"), g1.get("text", "")[:60]], "risk": [g2.get("intent"), g2.get("text", "")[:60]],
                       "actions": [g3.get("intent"), g3.get("text", "")[:60]], "layers": list((ly.get("layers") or {}).keys())}
        out["v016_ok"] = bool(g1.get("intent") == "gap" and "예보" in g1.get("text", "")
                              and (g2.get("intent", "").startswith("risk") or any(w in g2.get("text", "") for w in ("안 돼", "반대", "폐기", "위험", "쓰지")))
                              and "%" not in g2.get("text", "") and g3.get("intent") == "self_actions"
                              and set(ly.get("layers", {})) == {"장기", "경험", "업무"})
    except Exception as ex:  # noqa: BLE001
        out["v016_error"] = repr(ex)
        out["v016_ok"] = False
    # ---------------- v0.17: 말의 틀(주어·부정)·조합형 위험 판단·속성 기억·GPU 권장 ----------------
    try:
        def ask9(t):
            return post("/api/ask", json.dumps({"text": t, "speak": False}).encode())
        h1 = ask9("나 오늘 배터리 방전이야")
        h2 = ask9("모터에서 타는 냄새 나는데 일단 띄워볼게")
        h3 = ask9("불룩한 리포는 오늘 안 쓰기로 했어")
        h4 = ask9("주간 회의는 매주 월요일 10시야")
        h5 = ask9("주간 회의 무슨 요일이었지?")
        hw = get("/api/ai/hardware")
        out["v017"] = {k: [v.get("intent"), v.get("text", "")[:60]] for k, v in
                       (("metaphor", h1), ("risk", h2), ("refrain", h3), ("attr_save", h4), ("attr_recall", h5))}
        out["v017"]["gpu_profile"] = (hw.get("gpu_profile") or {}).get("class")
        out["v017_ok"] = bool("%" not in h1.get("text", "") and h1.get("intent") not in ("battery", "status")
                              and h2.get("intent", "").startswith("risk") and h2.get("intent") != "control_refused"
                              and h3.get("intent") == "risk_agree" and "%" not in h3.get("text", "")
                              and h4.get("intent") == "attr_save" and "월요일" in h5.get("text", "")
                              and "gpu_profile" in hw)
    except Exception as ex:  # noqa: BLE001
        out["v017_error"] = repr(ex)
        out["v017_ok"] = False
    # ---------------- v0.18: 절 단위 상황 읽기·단위·조건·말한 사람·말 높이·진단 ----------------
    try:
        def ask10(t):
            return post("/api/ask", json.dumps({"text": t, "speak": False}).encode())
        k1 = ask10("배터리는 부풀었는데 프롭만 교체하고 띄울게")
        k2 = ask10("바람 13인데 띄워도 돼?")
        k3 = ask10("통신 60% 넘으면 출발할 건데 지금 됐어?")
        k4 = ask10("송 대리가 그러는데 1번 고도계가 튄대")
        k5 = ask10("이제 반말해도 돼")
        k6 = ask10("1번 배터리 몇이야?")
        k7 = ask10("다시 존댓말 해 줘")
        dg = post("/api/diagnose/voice", json.dumps({"play": False, "mic": False}).encode())
        out["v018"] = {k: [v.get("intent"), v.get("text", "")[:60]] for k, v in
                       (("link", k1), ("unit", k2), ("cond", k3), ("hearsay", k4), ("banmal", k6))}
        out["v018"]["diag"] = [(i.get("name"), i.get("status")) for i in dg.get("items", [])]
        out["v018_ok"] = bool(k1.get("intent") == "risk_new" and "그대로" in k1.get("text", "")
                              and k2.get("intent") == "risk_clarify" and k3.get("intent") == "condition"
                              and k4.get("intent") == "hearsay" and k5.get("intent") == "speech_level"
                              and not re.search(r"요[.!?]?(\s|$)", re.sub(r"'[^']*'", "", k6.get("text", "")))
                              and k7.get("intent") == "speech_level" and len(dg.get("items", [])) >= 5)
    except Exception as ex:  # noqa: BLE001
        out["v018_error"] = repr(ex)
        out["v018_ok"] = False
    # ---------------- v0.18.1: 가볍게(기본)·클라우드 두뇌 설정 항목 ----------------
    try:
        st = get("/api/settings")
        pl = post("/api/ai/preset/local", b"{}")
        out["v0181"] = {"perf": st.get("perf"), "fallback": (st.get("ai") or {}).get("cloud_fallback"),
                        "claude_model": (st.get("llm") or {}).get("anthropic_model"), "preset_local": pl}
        out["v0181_ok"] = bool((st.get("perf") or {}).get("mode") == "light" and (st.get("ai") or {}).get("cloud_fallback") == "small"
                               and pl.get("ok") and not (st.get("privacy") or {}).get("cloud_consent"))
    except Exception as ex:  # noqa: BLE001
        out["v0181_error"] = repr(ex)
        out["v0181_ok"] = False
    time.sleep(10)
    out["status_after"] = {k: get("/api/status")[k] for k in ("voice_stats", "last_tts", "voice_last_error")}
p.terminate()
try:
    p.wait(20)
except Exception:
    p.kill()
time.sleep(3)
# EVE 종료 후 내장 AI 프로세스가 남지 않았는지
try:
    import psutil
    out["ai_orphans"] = [x.info["name"] for x in psutil.process_iter(["name"]) if "llama-server" in (x.info["name"] or "")]
except Exception as ex:  # noqa: BLE001
    out["ai_orphans"] = repr(ex)
echo = json.dumps({"op": "echo", "v": kdir})          # ASCII 이스케이프로 전송 (EVE 와 같은 방식)
w = subprocess.run([exe, "--rvc-worker"], input='{"op":"selftest"}\n' + echo + '\n{"op":"quit"}\n', capture_output=True,
                   text=True, timeout=600, env=env, encoding="utf-8")
out["rvc_selftest"] = [l for l in w.stdout.splitlines() if l.startswith("{")]
ech = [json.loads(l) for l in out["rvc_selftest"] if '"v"' in l]
out["korean_path_ok"] = bool(ech and ech[0]["v"] == kdir and ech[0]["exists"])
pathlib.Path("smoke.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
print(json.dumps(out, ensure_ascii=False, indent=1))
pathlib.Path("smoke.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
av_ok = all(v["bytes"] > 1000 for v in out.get("avatar_assets", {}).values()) and len(out.get("avatar_assets", {})) == 4 and "javascript" in out["avatar_assets"]["core.js"]["type"] and "javascript" in out["avatar_assets"]["avatar.js"]["type"] and out["avatar_assets"]["eve_face.glb"]["glb"]
ai_ok = av_ok and out.get("avatar_spec", {}).get("ws") == "/ws/avatar" and out.get("ai_ask", {}).get("engine") == "llm:local" and out.get("ai_refuse") == "guard" and not out.get("ai_orphans")
out["ai_ok"] = ai_ok
pathlib.Path("smoke.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
ok = ai_ok and out.get("work_ok") and out.get("cog_ok") and out.get("v010_ok") and out.get("v011_ok") and out.get("v012_ok") and out.get("v013_ok") and out.get("v014_ok") and out.get("v015_ok") and out.get("v016_ok") and out.get("v017_ok") and out.get("v018_ok") and out.get("v0181_ok") and out.get("key_masked_ok") and "테스트" in out.get("mem_name", "") and out["korean_path_ok"] and out["started"] and out.get("stt_post", {}).get("ok") and any('"torch"' in l for l in out["rvc_selftest"])
sys.exit(0 if ok else 1)
