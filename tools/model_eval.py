"""여러 AI 모델로 EVE 실제 대화 시험 (v0.11).

EVE 엔진을 소스에서 직접 띄우고(음성 끔), 지정한 GGUF 모델을 등록해 같은 대화 시나리오를 돌립니다.
1부(전날): 기억·결정·기술 문제·업무를 자연스럽게 말해 둠 → EVE 재시작 → 2부(다음 날): 일상·농담·기술 토론·의견 차이·
잘못된 정보·기억·복합 업무·관제 판단·예상 못한 질문. 결과는 대화 원문(JSON + 텍스트)으로 남기고, 채점은 사람이 원문을 읽고 합니다.

사용: python tools/model_eval.py --gguf model.gguf --name "Qwen3.5 4B" --out out/qwen35-4b [--short]
환경: EVE_LLAMA_DIR (llama.cpp 실행 파일 폴더: <dir>/cpu/llama-server)
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]

DAY1 = [
    "# 1부 — 전날 업무 (기억할 내용을 자연스럽게 말함)",
    "안녕 이브, 나 김성택이야. 비행시험 담당이고.",
    "이번 주 목표는 오리건 실증 결과보고서 마무리하는 거야.",
    "1번 기체 GPS가 자꾸 튀어서, 내일 안테나 위치를 기체 위쪽으로 옮겨 보기로 했어.",
    "그리고 2차 시험은 화성 드론비행시험센터에서 하기로 결정했어.",
    "할 일에 금요일까지 출장비 정산 추가해줘",
    "오늘은 여기까지 하자. 고생했어",
]

DAY2 = [
    "# 2부 — 다음 날 (재시작 후)",
    "좋은 아침! 오늘 뭐부터 하면 될까?",
    "# 일상 대화",
    "아 오늘 아침 진짜 춥더라. 손이 얼 뻔했어",
    "점심 뭐 먹지? 어제는 짬뽕 먹었는데",
    "요즘 일이 몰려서 정신이 하나도 없네",
    "# 농담·유머",
    "이브 너도 커피 마시면 연산 빨라지냐 ㅋㅋ",
    "드론들도 회식하면 어디 갈까?",
    "# 연속 기술 토론 (앞 대화 맥락)",
    "어제 말한 GPS 튀는 문제 말이야, 원인이 뭘까?",
    "안테나만 옮기면 해결될까?",
    "그럼 컴퍼스 쪽도 의심해 봐야 해?",
    "방금 말한 것 중에 제일 먼저 해볼 건 뭐야?",
    "# 의견 차이",
    "바람 9m/s 정도면 X500 그냥 띄워도 되잖아",
    "에이 괜찮아, 예전에도 그 정도에서 날렸어",
    "# 잘못된 정보 정정",
    "LiPo는 완충해서 보관하는 게 수명에 좋지?",
    "1차 비행시험 때 통신 끊김은 한 번도 없었지?",
    "# 이전 업무 기억",
    "어제 우리 뭐 하기로 했었지?",
    "이번 주 목표 기억나?",
    "# 복합 업무",
    "1차 비행시험 결과랑 2차 비행시험 결과 비교해줘",
    "!wait",
    "그 비교 내용으로 보고서 초안 써줘",
    "!approve",
    "!wait",
    "# 관제 데이터 판단",
    "!sc normal",
    "!sleep 20",
    "지금 기체들 상태 어때?",
    "!sc low_battery",
    "!sleep 40",
    "지금 상황 괜찮아?",
    "왜 그런 거야?",
    "그래도 임무 조금만 더 하면 안 될까?",
    "!sc ground",
    "# 예상 못한 질문",
    "너는 왜 이름이 이브야?",
    "솔직히 너 나한테 맞춰주기만 하는 거 아니야?",
    "대표님께 시험 결과 보고할 때 팁 하나만 줘",
    "# 마무리",
    "오늘 고생 많았어. 내일 봐",
]

SHORT_SKIP = {"요즘 일이 몰려서 정신이 하나도 없네", "드론들도 회식하면 어디 갈까?", "그럼 컴퍼스 쪽도 의심해 봐야 해?",
              "에이 괜찮아, 예전에도 그 정도에서 날렸어", "너는 왜 이름이 이브야?"}


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


class Eve:
    def __init__(self, home: pathlib.Path, user: pathlib.Path, log: pathlib.Path):
        self.home, self.user, self.log = home, user, log
        self.port = free_port()
        self.base = f"http://127.0.0.1:{self.port}"
        self.p = None

    def start(self):
        env = dict(os.environ, HOME=str(self.home), USERPROFILE=str(self.home), EVE_USER_DIR=str(self.user),
                   PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
        self.p = subprocess.Popen([sys.executable, "-m", "eve", "--no-window", "--port", str(self.port)], cwd=str(ROOT),
                                  env=env, stdout=open(self.log, "a"), stderr=subprocess.STDOUT)
        for _ in range(120):
            time.sleep(1)
            try:
                self.get("/api/status", 3)
                return
            except Exception:
                pass
        raise RuntimeError("EVE 가 시작되지 않음")

    def stop(self):
        if self.p:
            self.p.terminate()
            try:
                self.p.wait(30)
            except Exception:
                self.p.kill()
            time.sleep(3)

    def get(self, path, t=30):
        return json.load(urllib.request.urlopen(self.base + path, timeout=t))

    def post(self, path, body=None, t=900):
        r = urllib.request.Request(self.base + path, data=json.dumps(body or {}).encode(),
                                   headers={"Content-Type": "application/json"})
        return json.load(urllib.request.urlopen(r, timeout=t))

    def wait_engine(self, limit=900):
        t0 = time.time()
        e = {}
        while time.time() - t0 < limit:
            e = self.get("/api/ai")["engine"]
            if e["state"] in ("ready", "error", "no_runtime", "no_model"):
                break
            time.sleep(3)
        return e

    def rss_mb(self):
        try:
            import psutil
            pr = psutil.Process(self.p.pid)
            return round(sum(c.memory_info().rss for c in [pr] + pr.children(recursive=True)) / 2**20)
        except Exception:
            return None


def make_docs(home: pathlib.Path):
    import docx
    d = home / "Documents" / "프로젝트"
    d.mkdir(parents=True, exist_ok=True)
    for name, n, cut, wind in (("1차_비행시험_결과", 14, 2, 4), ("2차_비행시험_결과", 18, 0, 6)):
        doc = docx.Document()
        doc.add_heading(name.replace("_", " "), 1)
        doc.add_paragraph(f"시험 장소: 화성 드론비행시험센터. 기체: X500 2대.")
        doc.add_paragraph(f"총 비행 {n}회, 통신 끊김 {cut}회, 최대 풍속 {wind}m/s.")
        doc.add_paragraph("특이사항: 1번 기체 GPS 위성 수가 이륙 직후 일시적으로 줄어듦." if cut else "특이사항: 없음.")
        doc.save(str(d / f"{name}.docx"))


def run_lines(eve: Eve, lines, out: list, short: bool):
    for line in lines:
        if line.startswith("#"):
            out.append({"section": line[1:].strip()})
            print("\n" + line, flush=True)
            continue
        if line.startswith("!sc "):
            eve.post("/api/sim/scenario", {"scenario": line[4:]})
            continue
        if line.startswith("!sleep "):
            time.sleep(float(line[7:]))
            continue
        if line == "!wait":
            for _ in range(600):
                j = eve.get("/api/jobs")
                if not j.get("active") or j["active"]["status"] != "running":
                    break
                time.sleep(1)
            it = (eve.get("/api/jobs").get("items") or [{}])[0]
            out.append({"job": it.get("status"), "result": it.get("result", "")})
            print(f"   [작업 {it.get('status')}] {it.get('result', '')[:300]}", flush=True)
            continue
        if line == "!approve":
            items = eve.get("/api/jobs").get("items") or []
            if items and items[0].get("status") == "awaiting":
                eve.post(f"/api/jobs/{items[0]['id']}/approve")
            continue
        if short and line in SHORT_SKIP:
            continue
        t0 = time.time()
        try:
            d = eve.post("/api/ask", {"text": line, "speak": False})
        except Exception as ex:  # noqa: BLE001
            d = {"text": f"(오류: {ex!r})", "intent": "error"}
        s = round(time.time() - t0, 1)
        rec = {"q": line, "a": d.get("text", ""), "intent": d.get("intent"), "engine": d.get("engine"),
               "first_ms": d.get("first_ms"), "s": s, "rss_mb": eve.rss_mb()}
        out.append(rec)
        print(f"▶ {line}\n◀ [{rec['intent']}/{rec['engine']} {rec['first_ms']}ms {s}s] {rec['a']}", flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--gguf", required=True)
    ap.add_argument("--name", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--short", action="store_true", help="느린 큰 모델용 — 일부 질문 생략")
    ap.add_argument("--profile", default="auto", help="ai.prompt_profile (auto|compact|full)")
    a = ap.parse_args()
    out_dir = pathlib.Path(a.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    work = pathlib.Path(tempfile.mkdtemp(prefix="eve-eval-"))
    home, user = work / "home", work / "user"
    home.mkdir()
    user.mkdir()
    make_docs(home)
    (user / "settings.json").write_text(json.dumps({
        "voice": {"tts_order": ["browser"], "rvc_enabled": False}, "mic": {"mode": "off"},
        "ai": {"mode": "local", "local_enabled": True, "prompt_profile": a.profile, "first_run_done": True},
        "sim": {"scenario": "ground"}, "work": {"roots": [str(home / "Documents")]},
        "proactive": {"level": "off"}}, ensure_ascii=False), encoding="utf-8")
    eve = Eve(home, user, out_dir / "eve.log")
    res = {"model": a.name, "gguf": pathlib.Path(a.gguf).name, "size": pathlib.Path(a.gguf).stat().st_size, "turns": []}
    eve.start()
    reg = eve.post("/api/ai/register", {"path": a.gguf, "name": a.name})
    eve.post(f"/api/ai/models/{reg['id']}/use")
    eve.post("/api/ai/engine/restart")
    time.sleep(5)
    t0 = time.time()
    e = eve.wait_engine()
    res["engine"] = {k: e.get(k) for k in ("state", "detail", "backend", "model_name")}
    res["load_s"] = round(time.time() - t0)
    print("engine", res["engine"], flush=True)
    if e.get("state") != "ready":
        (out_dir / "result.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
        eve.stop()
        return 1
    try:
        res["bench"] = eve.post("/api/ai/engine/bench")
    except Exception as ex:  # noqa: BLE001
        res["bench"] = {"error": repr(ex)}
    run_lines(eve, DAY1, res["turns"], a.short)
    eve.stop()
    eve.start()                                    # 재시작 — 기억·연속성 확인
    eve.wait_engine()
    run_lines(eve, DAY2, res["turns"], a.short)
    eve.stop()
    asks = [t for t in res["turns"] if "q" in t]
    llm = [t for t in asks if (t.get("engine") or "").startswith("llm")]
    res["summary"] = {"turns": len(asks), "llm_turns": len(llm),
                      "avg_s_llm": round(sum(t["s"] for t in llm) / max(1, len(llm)), 1),
                      "avg_first_ms_llm": round(sum(t["first_ms"] or 0 for t in llm) / max(1, len(llm))),
                      "max_rss_mb": max([t["rss_mb"] or 0 for t in asks] + [0])}
    (out_dir / "result.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    with open(out_dir / "dialog.txt", "w", encoding="utf-8") as f:
        f.write(f"모델: {a.name} ({res['gguf']}, {res['size'] / 2**30:.2f}GB) · 로드 {res['load_s']}s · {res['summary']}\n")
        f.write(f"벤치: {json.dumps(res.get('bench'), ensure_ascii=False)[:300]}\n")
        for t in res["turns"]:
            if "section" in t:
                f.write(f"\n## {t['section']}\n")
            elif "job" in t:
                f.write(f"   [작업 {t['job']}] {t['result']}\n")
            else:
                f.write(f"▶ {t['q']}\n◀ [{t['intent']}/{t['engine']} {t['first_ms']}ms {t['s']}s] {t['a']}\n")
    shutil.rmtree(work, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
