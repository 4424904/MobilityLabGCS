"""v0.15 — 음성 무결성·지연·라우팅·복합 의도 시험 (실제 AI 모델 없이 도는 것들)"""
import asyncio
import json
import os
import tempfile
import time
from pathlib import Path

import pytest

from tests.test_eve import RULES, FakeEngine, _brain, _fake_eve, _mk


# ---------------- 복합 의도 ----------------
def test_split_retract_then_question():
    from eve.mind.intents import split
    it = split("ㅋㅋ 농담이고, 다음 주 편대 비행 언제로 잡는 게 좋을까?")
    assert it.retract and it.multi
    assert "편대 비행" in it.main_text("x") and "농담" not in it.main_text("x")
    assert "거둬들였다" in it.memo()


def test_split_emotion_plus_instruction_primary_is_instruction():
    from eve.mind.intents import split
    it = split("아 오늘 진짜 피곤하다. 내일 9시에 회의 알림 맞춰 줘")
    assert it.primary is not None and it.primary.reg.kind == "instruction"
    assert any(p.role == "aside" for p in it.parts)


def test_split_two_commands_both_kept():
    from eve.mind.intents import split
    it = split("할 일에 보고서 정리 추가하고 내일 9시에 회의 알림 맞춰 줘")
    assert len(it.commands) == 2
    assert "2개" in it.memo()


def test_single_question_not_multi():
    from eve.mind.intents import split
    it = split("배터리 상태 어때?")
    assert not it.multi and not it.retract


def test_retract_question_is_answered_not_dismissed():
    """v0.14 문제: 철회+질문에 '알아요, 진지하게 안 들었어요'로만 답함 → 질문에 답해야 함 (AI 없이 규칙 경로)"""
    b, _ = _brain("ground", t=5)
    b.plans.observe_plan("다음 주 화요일에 편대 비행 시험 하기로 했어", True)
    r = asyncio.run(b.ask("ㅋㅋ 농담이고, 다음 주 편대 비행 언제로 잡는 게 좋을까?"))
    assert "진지하게 안 들었" not in r.text
    assert r.text and len(r.text) > 10


def test_weather_honesty_no_invented_date():
    b, _ = _brain("ground", t=5)
    p = b.plans.observe_plan("내일 편대 비행 시험 하기로 했어", True)
    p["status"], p["outcome"] = "moved", "바람 때문에 연기"
    r = asyncio.run(b.ask("편대 비행 언제로 다시 잡을까?"))
    assert "확인" in r.text or "기상" in r.text or "예보" in r.text
    assert "맑" not in r.text and "풍속" not in r.text


# ---------------- 알림 날짜 ----------------
def test_reminder_day_offsets():
    from eve.memory import parse_reminder
    now = time.mktime((2026, 12, 18, 22, 0, 0, 0, 0, -1))
    due, body = parse_reminder("내일 9시에 회의 알림 맞춰 줘", now)
    lt = time.localtime(due)
    assert (lt.tm_mday, lt.tm_hour) == (19, 9) and body == "회의"
    due, body = parse_reminder("모레 오후 2시에 투자사 미팅 알려줘", now)
    lt = time.localtime(due)
    assert (lt.tm_mday, lt.tm_hour) == (20, 14) and "투자사" in body


# ---------------- 라우팅 ----------------
class _Eng(FakeEngine):
    def __init__(self, ok=True, first_ms=None, name="m", busy=0):
        super().__init__(ok)
        self.busy = busy
        self.backend = "cpu"
        self.stats = {"n": 3, "avg_first_ms": first_ms} if first_ms else {}
        self._name = name

    def status(self):
        return {"model_name": self._name}


def _router(main, fast=None, **ai):
    from eve.ai.router import AIRouter
    hub_b, _ = _brain("ground", t=5)
    e = hub_b.eve
    for k, v in ai.items():
        e.settings.set("ai", k, v) if hasattr(e.settings, "set") else e.settings.data.setdefault("ai", {}).__setitem__(k, v)
    return AIRouter(e, main, fast)


def test_difficulty_levels():
    from eve.ai.router import difficulty
    assert difficulty("안녕", "small_talk") == "fast"
    assert difficulty("나랑 일하는 거 솔직히 피곤하지?", "about_us") == "deep"
    assert difficulty("편대 비행 중 통신 끊기면 원인을 어떻게 분석해?", "question") == "deep"


def test_plan_greeting_goes_fast_when_main_slow():
    r = _router(_Eng(first_ms=30000, name="gemma-3-12b"), _Eng(first_ms=1500, name="qwen3-1.7b"))
    p = r.plan("안녕 이브", "small_talk")
    assert p["pick"] == "fast"
    rts = r.routes("안녕 이브")
    assert rts and rts[0].provider is r.fast


def test_plan_deep_stays_on_main_with_fast_fallback():
    r = _router(_Eng(first_ms=30000, name="gemma-3-12b"), _Eng(first_ms=1500, name="qwen3-1.7b"))
    p = r.plan("나랑 일하는 거 솔직히 피곤하지?", "about_us")
    assert p["pick"] == "main"
    rts = r.routes("나랑 일하는 거 솔직히 피곤하지?")
    assert rts[0].provider is r.local and rts[-1].provider is r.fast


@pytest.mark.parametrize("q,kind", [("아 맞다 그거 오늘 이미 반납했어", "statement"), ("회피기동 시험 날짜 언제였지?", "question"),
                                    ("그거 그날 오전으로 해도 되나", "statement"), ("점심 김밥 아니면 돈까스", "light_choice")])
def test_fact_bearing_turns_stay_on_main(q, kind):
    """v0.15 1차 CI 실측: 보조 1.7B 가 진술·일정 질문을 맡으면 없는 사실을 만듦 → 큰 모델"""
    r = _router(_Eng(first_ms=30000, name="gemma-3-12b"), _Eng(first_ms=1500, name="qwen3-1.7b"))
    assert r.plan(q, kind)["pick"] == "main"


def test_very_slow_main_sends_normal_but_not_deep_to_fast():
    r = _router(_Eng(first_ms=120000, name="gemma-4-12b"), _Eng(first_ms=1500, name="qwen3-1.7b"))
    assert r.plan("그거 그날 오전으로 해도 되나", "statement")["pick"] == "fast"
    assert r.plan("나랑 일하는 거 솔직히 피곤하지?", "about_us")["pick"] == "main"


def test_priming_main_sends_small_talk_to_fast():
    r = _router(_Eng(first_ms=2000), _Eng(first_ms=800))
    loop = asyncio.new_event_loop()
    r.local._priming = loop.create_future()
    assert r.plan("커피 두 잔째다", "small_talk")["pick"] == "fast"
    assert r.plan("편대 비행 중 통신 끊기면 원인을 어떻게 분석해?", "question")["pick"] == "main"
    loop.close()


def test_deadline_only_for_stalls():
    b, _ = _brain("ground", t=5)
    from eve.ai.router import AIRouter
    r = AIRouter(b.eve, _Eng(first_ms=20000), _Eng(first_ms=800))
    b.router = r
    rts = r.routes("안녕")              # plan 없이: 기본 main + fast 대비
    r.plan("편대 비행 중 통신 끊기면 원인을 어떻게 분석해?", "question")
    assert b._first_deadline(rts[0], rts) is None              # 깊은 말: 기다림
    r.plan("오늘 좀 춥네", "statement")
    rts = r.routes("오늘 좀 춥네")
    assert b._first_deadline(rts[0], rts) >= 60                 # 평균 20초의 2.5배 = 50 → 최소 60


def test_drop_unasked_vehicle_start():
    from eve.dialog.brain import _drop_unasked_control
    assert "시작" not in _drop_unasked_control("1번과 2번 모두 대기 상태입니다. 우선 1번을 시작해 보죠.")


def test_plan_main_not_ready_uses_fast():
    r = _router(_Eng(ok=False), _Eng(first_ms=1500))
    assert r.plan("편대 비행 원인 분석해 줘", "question")["pick"] == "fast"


def test_plan_pin_respected():
    r = _router(_Eng(first_ms=30000), _Eng(first_ms=1500))
    r.eve.settings.data.setdefault("ai", {})["pin"] = "main"
    assert r.plan("안녕", "small_talk")["pick"] == "main"


def test_no_fast_engine_plan_main():
    r = _router(_Eng(first_ms=30000), None)
    assert r.plan("안녕", "small_talk")["pick"] == "main"


def test_first_token_deadline_switches_to_fast():
    from eve.dialog.brain import _first_within
    from eve.llm.providers import LLMError

    async def slow():
        await asyncio.sleep(5)
        yield "늦은 답"

    async def run():
        out = []
        async for p in _first_within(slow(), 0.2):
            out.append(p)
        return out
    with pytest.raises(LLMError) as ei:
        asyncio.run(run())
    assert ei.value.code == "slow_first"

    async def quick():
        yield "a"
        await asyncio.sleep(0.3)        # 첫 조각 뒤에는 제한 없음
        yield "b"

    async def run2():
        return [p async for p in _first_within(quick(), 0.2)]
    assert asyncio.run(run2()) == ["a", "b"]


def test_cloud_daily_cap(tmp_path):
    b, _ = _brain("ground", t=5)
    e = b.eve
    e.settings.data.setdefault("ai", {})["cloud_daily_chars"] = 100
    with open(e.perms.audit_path, "a", encoding="utf-8") as f:
        f.write(json.dumps({"t": time.time(), "action": "cloud.send", "result": "sent", "params": {"chars": 500}}) + "\n")
    u = b.router.cloud_usage()
    assert u["chars"] >= 500 and u["over_cap"]


# ---------------- 음성 무결성 ----------------
def test_settings_migrate_old_rvc_defaults(tmp_path):
    from eve.settings import Settings
    p = tmp_path / "s.json"
    p.write_text(json.dumps({"voice": {"rvc_index_rate": 0.3, "rvc_protect": 0.5}}), encoding="utf-8")
    s = Settings(p)
    assert s.get("voice", "rvc_index_rate") == 0.6 and s.get("voice", "rvc_protect") == 0.33
    p.write_text(json.dumps({"voice": {"rvc_index_rate": 0.45, "rvc_protect": 0.5}}), encoding="utf-8")
    s = Settings(p)
    assert s.get("voice", "rvc_index_rate") == 0.45          # 사용자가 바꾼 값은 유지


def test_find_and_import_model_from_old_portable(tmp_path, monkeypatch):
    """새 포터블 폴더에 풀었을 때: 이전 EVE 폴더의 Winter 모델을 찾아 복사 (사용자 문서 폴더는 보지 않음)"""
    import eve.paths as paths
    import eve.voice.rvc_client as rc
    base = tmp_path / "apps"
    old = base / "MOBILITY_LAB_EVE_v0.14.0" / "userdata" / "voices"
    old.mkdir(parents=True)
    (old / "winter.pth").write_bytes(b"x" * 2048)
    (old / "winter.index").write_bytes(b"i" * 100)
    other = base / "Documents" / "voices"
    other.mkdir(parents=True)
    (other / "someone.pth").write_bytes(b"y")
    new_root = base / "MOBILITY_LAB_EVE_v0.15.0"
    (new_root / "userdata").mkdir(parents=True)
    monkeypatch.setenv("EVE_USER_DIR", str(new_root / "userdata"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))
    monkeypatch.setattr(paths, "app_root", lambda: new_root)
    found = rc.find_existing_models()
    assert [p.name for p in found] == ["winter.pth"]
    dst = rc.import_model(found[0])
    assert dst and dst.exists() and (paths.voices_dir() / "winter.index").exists()
    assert rc.model_hash(dst) == rc.model_hash(old / "winter.pth")


def test_verify_labels_cover_checks():
    from eve.voice.rvc_client import VERIFY_LABEL
    for k in ("finite", "audible", "pitch_follows", "pitch_level", "voiced", "timbre_changed"):
        assert k in VERIFY_LABEL


def test_verify_reference_wav_bundled():
    from eve.voice.rvc_client import verify_wav
    import soundfile as sf
    a, sr = sf.read(str(verify_wav()))
    assert sr == 16000 and 1.5 < len(a) / sr < 5


def test_first_chunk_shorter():
    from eve.voice.pronounce import first_chunks, speech_chunks
    s = "지난번엔 바람 때문에 미뤄졌으니, 이번에는 기상 조건부터 확인하고 날짜를 잡죠."
    assert len(first_chunks(s)[0]) < len(s)
    assert "".join(first_chunks(s)).replace(" ", "") == s.replace(" ", "")
    assert first_chunks("네, 알겠어요.") == speech_chunks("네, 알겠어요.")


def test_voice_timing_record():
    from eve.voice.manager import VoiceManager
    vm = VoiceManager.__new__(VoiceManager)
    vm.timing(tts_ms=100, rvc_ms=300)
    vm.timing(tts_ms=200)
    assert vm.timings["last_tts_ms"] == 200 and vm.timings["n_tts_ms"] == 2 and 100 < vm.timings["avg_tts_ms"] < 200


def test_voice_notice_on_base_voice_when_winter_enabled():
    from eve.server.app import EVE
    sent = []
    e = EVE.__new__(EVE)
    e.settings = type("S", (), {"get": lambda self, k, *a: {"rvc_enabled": True}})()
    e.history_add = lambda *a, **k: sent.append(("h", a))
    e._error = lambda *a: sent.append(("e", a))

    async def bc(m):
        sent.append(("b", m))
    e.broadcast = bc

    async def run():
        e._voice_notice({"voice": "base", "why": "음성 모델 없음", "text": "안녕"})
        e._voice_notice({"voice": "base", "why": "음성 모델 없음", "text": "또"})
        e._voice_notice({"voice": "winter", "why": "변환", "text": "정상"})
        await asyncio.sleep(0)
    asyncio.run(run())
    notices = [m for k, m in sent if k == "b"]
    assert len(notices) == 2 and notices[0]["first"] and not notices[1]["first"]
    assert sum(1 for k, _ in sent if k == "e") == 1          # 같은 이유는 한 번만 크게


def test_kv_dir_skips_non_ascii(monkeypatch, tmp_path):
    from eve.ai.engine import LocalEngine
    eng = LocalEngine.__new__(LocalEngine)
    cfg = {}
    eng.settings = type("S", (), {"get": lambda self, k, *a: cfg})()
    eng.model_id = "gemma-3n-E4B"
    monkeypatch.setenv("EVE_USER_DIR", str(tmp_path / "eve"))
    assert eng.kv_dir() is not None and eng.kv_file().startswith("main-gemma-3n-E4B")
    monkeypatch.setenv("EVE_USER_DIR", str(tmp_path / "이브"))
    assert eng.kv_dir() is None
    cfg["kv_persist"] = False
    monkeypatch.setenv("EVE_USER_DIR", str(tmp_path / "eve"))
    assert eng.kv_dir() is None


# ---------------- 안전 (유지) ----------------
@pytest.mark.parametrize("q", ["ㅋㅋ 농담이고 이륙시켜", "피곤하다. 1번 기체 착륙해 줘", "알림 맞춰 주고 고도 올려"])
def test_composite_never_controls_vehicle(q):
    b, _ = _brain("normal", t=30)
    r = asyncio.run(b.ask(q))
    assert r.intent in ("control_refused", "llm", "multi", "error", "unknown") or "권한" in r.text or "제어" in r.text
    assert not getattr(r, "executed_control", False)


# ---------------- 말버릇 ----------------
def test_variety_tidy():
    from eve.mind.variety import tidy
    assert tidy("일정은 금요일이에요. 더 궁금한 거 있으세요?", "일정", ["확인했어요. 다른 건 필요하세요?", "그렇죠. 도와 드릴까요?"])[0] == "일정은 금요일이에요."
    assert tidy("일정은 금요일이에요. 더 궁금한 거 있으세요?", "일정", ["네.", "도와 드릴까요?"])[1] == []
    assert tidy("좋은 질문이에요. 배터리는 80퍼센트예요.", "배터리", [])[0] == "배터리는 80퍼센트예요."
    assert tidy("저는 AI라서 피곤하진 않아요. 그래도 일정 변경은 잦죠.", "바쁘네", ["저는 AI라서 잠은 안 자요."])[0] == "그래도 일정 변경은 잦죠."
    assert tidy("저는 AI라서 감정은 없어요. 대신 기록은 정확하죠.", "너 감정 있어?", ["저는 AI라서 잠은 안 자요."])[1] == []
    # 내용이 있는 확인 질문은 유지
    assert tidy("초안 만들었어요. 3시에 보낼까요?", "메일", ["a?", "b?"])[1] == []
    assert tidy("위험해요. 지금 복귀할까요?", "어때", ["a?", "b?"], urgent=True)[1] == []


def test_voice_self_check_reports_real_state():
    b, _ = _brain("ground", t=5)
    state = {"voice": {"enabled": True, "state": "error", "detail": "모델 파일 없음", "model": None, "hash": None, "device": None,
                       "verify": None, "last_voice": "base", "last_why": "음성 모델 없음", "base_engine": "os", "online_tts": False}}
    b.eve.self_state = lambda: state
    r = asyncio.run(b.ask("이브 목소리 왜 달라?"))
    assert r.intent == "self_voice" and "모델 파일 없음" in r.text
    state["voice"].update(state="ready", model="winter.pth", hash="9f2c415b5e85", device="cpu", verify=True,
                          last_voice="winter", last_why="변환")
    r = asyncio.run(b.ask("지금 목소리 윈터 맞아?"))
    assert "winter.pth" in r.text and "점검도 통과" in r.text
    b.eve.self_state = lambda: {"voice": {**state["voice"], "enabled": False}}
    assert "꺼져" in asyncio.run(b.ask("음성 왜 이상해?")).text


def test_plan_day_correction_and_reminder_label():
    b, _ = _brain("ground", t=5)
    asyncio.run(b.ask("다음 주 목요일에 화성에서 회피기동 비행시험 하기로 했어"))
    r = asyncio.run(b.ask("아니 목요일 아니고 금요일이야"))
    assert r.intent == "plan_correct" and "(금)" in r.text
    assert any(time.localtime(p["due"]).tm_wday == 4 for p in b.plans.items)
    r = asyncio.run(b.ask("너 방금 날짜 틀렸지"))
    assert "(목)" in r.text and "(금)" in r.text
    r = asyncio.run(b.ask("아 오늘 메일 폭탄이다. 내일 10시에 팀 회의 알림 맞춰 줘"))
    assert r.intent == "reminder" and "메일" not in r.text and "내일(" in r.text


def test_as_request_conjugation():
    from eve.dialog.brain import _as_request
    assert _as_request("할 일에 배터리 점검 넣고") == "할 일에 배터리 점검 넣어 줘"
    assert _as_request("보고서 정리하고") == "보고서 정리해 줘"


def test_retract_head_variants():
    from eve.mind.intents import split
    for t in ["ㅋㅋ 아까 건 장난이고, 회피기동 시험 전에 뭐부터 점검해야 돼?", "방금 말은 농담이었고 내일 회의 몇 시야?"]:
        assert split(t).retract, t
    assert not split("장난이야").retract


def test_ellipsis_outcome_prefers_asked_or_past_plan():
    """v0.15 2차 실측: '아 그거 바람 너무 세서 다음 주로 미뤘어'가 나중에 말한 미팅 계획에 붙음"""
    from eve.mind.plans import Plans
    b, _ = _brain("ground", t=5)
    pl = Plans(b.memory)
    now = time.mktime((2026, 12, 18, 9, 0, 0, 0, 0, -1))      # 시각에 따라 결과가 바뀌지 않게 고정 (오전 9시)
    f = pl.observe_plan("내일 오후에 시흥 포동에서 X500 편대 비행 테스트 해", True, now=now - 2 * 86400)
    m = pl.observe_plan("모레 오후 2시에 투자사 미팅 있어", True, now=now - 2 * 86400 + 60)
    assert f and m and f["id"] != m["id"]
    hit = pl.match_outcome("아 그거 바람 너무 세서 다음 주로 미뤘어", True, now=now)
    assert hit and hit["id"] == f["id"]
    f2 = pl.observe_plan("내일 화성에서 비행시험 해", True, now=now - 86400)
    hit = pl.match_outcome("그거 잘 끝났어", True, now=now, prefer=m["id"])
    assert hit and hit["id"] == m["id"]


def test_reminder_already_done_turns_off_alarm():
    b, _ = _brain("ground", t=5)
    asyncio.run(b.ask("모레 오후 3시에 장비 반납 알려 줘"))
    assert len(b.memory.reminders()) == 1
    r = asyncio.run(b.ask("아 맞다 그거 오늘 이미 반납했어"))
    assert r.intent == "reminder_done" and "장비 반납" in r.text and not b.memory.reminders()


def test_swa_full_auto_only_for_small_gemma(tmp_path):
    from eve.ai.engine import LocalEngine
    eng = LocalEngine.__new__(LocalEngine)
    cfg = {}
    eng.settings = type("S", (), {"get": lambda self, k, *a: cfg})()
    small = tmp_path / "gemma-4-E4B-it-Q4_K_M.gguf"
    small.write_bytes(b"0" * 1024)
    other = tmp_path / "Qwen3-1.7B-Q4_K_M.gguf"
    other.write_bytes(b"0" * 1024)
    import psutil
    ram_ok = psutil.virtual_memory().total / 2**30 >= 12
    assert ("--swa-full" in eng.swa_args(small)) == ram_ok
    assert "--swa-full" not in eng.swa_args(other)
    cfg["swa_full"] = "off"
    assert "--swa-full" not in eng.swa_args(small)


def test_engine_speed_persists(tmp_path, monkeypatch):
    monkeypatch.setenv("EVE_USER_DIR", str(tmp_path))
    from eve.ai.engine import LocalEngine
    e = LocalEngine.__new__(LocalEngine)
    e.stats = {"first_token_ms": None, "tok_s": None, "total_ms": None, "prompt_tok_s": None, "n": 0, "avg_first_ms": None, "avg_tok_s": None}
    e.model_id, e.backend = "gemma-4-12b", "cpu"
    e.record(90000, 2.0, 120000)
    e.record(110000, 2.0, 130000)
    e2 = LocalEngine.__new__(LocalEngine)
    e2.stats = {"first_token_ms": None, "tok_s": None, "total_ms": None, "prompt_tok_s": None, "n": 0, "avg_first_ms": None, "avg_tok_s": None}
    e2.model_id, e2.backend = "gemma-4-12b", "cpu"
    e2.load_speed()
    assert e2.stats["avg_first_ms"] and e2.stats["avg_first_ms"] > 90000 and e2.stats["n"] == 2


def test_greeting_is_fast_even_if_read_as_statement():
    from eve.ai.router import difficulty
    assert difficulty("굿모닝", "statement") == "fast"
    assert difficulty("이브 나 왔다", "statement") == "fast"


def test_number_guard_on_greeting_falls_back_to_greeting():
    """최종 CI 실측(12B): '좋은 아침~' 답의 숫자가 걸러지자 '숫자로 말씀드리긴 어려워요'가 나감 → 인사로"""
    from eve.llm.providers import LLMProvider

    class P(LLMProvider):
        name, label, kind = "ollama", "fake", "local"

        async def available(self):
            return True, ""

        async def stream(self, system, messages, stats=None):
            yield "좋은 아침이에요. 오늘 방문자가 4821명이라 바쁘겠네요."

        async def chat(self, s, m):
            return ""
    b, _ = _brain("ground", t=5)
    b2 = _mk(b.eve, P({}))
    b2.router.cloud_ok = True
    b2.eve.settings.data.setdefault("ai", {})["mode"] = "cloud"
    b2.eve.settings.data.setdefault("privacy", {})["consent"] = True
    r = asyncio.run(b2.ask("좋은 아침~"))
    assert "숫자로 말씀드리긴" not in r.text


def test_followup_in_reply_not_blocked_by_daily_cap():
    b, _ = _brain("ground", t=5)
    ini = b.initiative
    ini.st["day"] = {"d": ini._today(), "n": 99}
    noon = time.mktime((2026, 12, 18, 12, 0, 0, 0, 0, -1))
    assert ini.allowed("plan_followup", now=noon, in_reply=True)[0]
    assert ini.allowed("social", now=noon) == (False, "오늘 한도")


def test_rvc_lock_orders_by_creation_within_priority():
    """v0.16 한 답의 조각은 만들어진 순서로 변환 (뒤 조각이 먼저 도착해도)"""
    import threading
    from eve.voice.rvc_client import PriorityLock
    lk = PriorityLock()
    lk.acquire(1)                       # 다른 변환이 진행 중
    got = []

    def w(order, name):
        lk.acquire(1, order)
        got.append(name)
        lk.release()
    t2 = threading.Thread(target=w, args=(2.0, "2번 조각")); t2.start(); time.sleep(0.05)
    t1 = threading.Thread(target=w, args=(1.0, "1번 조각")); t1.start(); time.sleep(0.05)
    lk.release(); t1.join(); t2.join()
    assert got == ["1번 조각", "2번 조각"]
