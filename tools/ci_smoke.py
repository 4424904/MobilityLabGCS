"""설치판(빌드 결과물) 자동 점검 — CI 에서 실행.
EVE 실행 파일을 엔진 모드로 띄워 상태·오프라인 음성 인식·대화·음성 합성을 확인하고, RVC 작업자 자체 점검을 돌림."""
import json, os, subprocess, sys, time, urllib.request, glob, zipfile, tempfile, pathlib

exe = sys.argv[1]
out = {"exe": exe}
kdir = os.path.join(tempfile.gettempdir(), "사용자_김성택")      # 한글 사용자 폴더 재현
os.makedirs(kdir, exist_ok=True)
env = dict(os.environ, EVE_USER_DIR=kdir)
p = subprocess.Popen([exe, "--no-window", "--port", "8899"], env=env)
def get(path):
    with urllib.request.urlopen("http://127.0.0.1:8899" + path, timeout=10) as r:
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
    time.sleep(10)
    out["status_after"] = {k: get("/api/status")[k] for k in ("voice_stats", "last_tts", "voice_last_error")}
p.terminate()
try:
    p.wait(20)
except Exception:
    p.kill()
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
ok = out.get("key_masked_ok") and "테스트" in out.get("mem_name", "") and out["korean_path_ok"] and out["started"] and out.get("stt_post", {}).get("ok") and any('"torch"' in l for l in out["rvc_selftest"])
sys.exit(0 if ok else 1)
