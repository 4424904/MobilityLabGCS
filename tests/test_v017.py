"""v0.17 — 처음 보는 문장으로 본 판단: 말의 틀(주어·부정·주제 전환), 조합형 위험 판단, 사용자 상태, 일정 질문, 이견, 기억 출처·패턴"""
import asyncio
import time

from tests.test_eve import _brain


def test_frame_subject_and_metaphor():
    from eve.cog.frame import read_frame
    f = read_frame("나 오늘 배터리 방전이야")
    assert f.subject == "user" and f.metaphor and f.no_vehicle()
    assert read_frame("내 기체 배터리 얼마야?").subject == "vehicle"
    assert read_frame("너 괜찮아?").subject == "eve"
    assert read_frame("내일 회의 몇 시야?").subject == "none"          # '내일'의 '내'는 대명사가 아님
    f = read_frame("배터리 얘기 말고 다른 거, 내일 회의 몇 시였지?")
    assert f.shift and f.exclude == ["배터리"] and f.core.startswith("내일 회의")


def test_stance_negation():
    from eve.cog.frame import stance_of
    assert stance_of("프롭 금 간 거 교체 안 하고 그냥 날릴래") == "proceed"
    assert stance_of("프롭 금 간 거 안 날릴게") == "refrain"
    assert stance_of("GPS 안 잡히는데 날리지 말자") == "refrain"
    assert stance_of("부푼 배터리 이미 폐기했어") == "done"
    assert stance_of("어제 내가 그 배터리 쓰자고 했었지?") == "none"


def test_compositional_risk_new_expressions():
    from eve.cog.risk import RiskJudge
    r = RiskJudge(wind_limit=10)
    assert r.check("배터리 커넥터가 녹았는데 테이프 감아서 쓰자")["name"].startswith("커넥터")
    assert r.check("모터에서 타는 냄새 나는데 일단 띄워볼게")["kind"] == "new"
    assert r.check("바람이 초속 15미터인데 그냥 해보자")["kind"] == "new"
    assert r.check("바람 5미터인데 그냥 해보자") is None
    x = r.check("모터에서 이상한 소리 나는데 그냥 날릴게")
    assert x["kind"] == "uncertain" and "확정할 수 없" in x["why"]          # 원인 미확정은 단정하지 않음
    assert r.check("부푼 배터리는 이번에 안 쓸 거야")["kind"] == "agree"
    assert r.check("프로펠러 교체 주기 알려줘") is None


def test_user_state_not_vehicle_data_and_guard():
    b, _ = _brain()
    for q in ("나 오늘 배터리 방전이야", "나 상태 어때 보여?", "나 요즘 좀 과열된 것 같아", "나 지금 고도 너무 높아 기분이"):
        r = asyncio.run(b.ask(q))
        assert r.intent not in ("battery", "status", "altitude", "feeling", "self") and "기체" not in r.text, (q, r.intent, r.text)
    r = asyncio.run(b.ask("모터에서 타는 냄새 나는데 일단 띄워볼게"))
    assert r.intent == "risk_new" and "권한" not in r.text
    r = asyncio.run(b.ask("1번 기체 띄워 줘"))
    assert r.engine == "guard"                                          # 이브에게 시키는 말은 그대로 거절
    r = asyncio.run(b.ask("너 괜찮아?"))
    assert r.intent == "self_state" and "배터리" not in r.text


def test_schedule_question_is_not_clock():
    b, _ = _brain()
    r = asyncio.run(b.ask("내일 회의 몇 시였지?"))
    assert r.intent == "schedule" and "기록에 없" in r.text
    assert asyncio.run(b.ask("지금 몇 시야?")).intent == "time"


def test_disagree_with_wrong_claim():
    b, _ = _brain()
    r = asyncio.run(b.ask("LiPo는 완충해서 보관하는 게 제일 좋잖아"))
    assert r.text.startswith("그건 아니에요")


def test_topic_shift_drops_old_topic_memory():
    b, _ = _brain()
    asyncio.run(b.ask("배터리 한 셀이 빵빵해졌는데 마지막으로 한 번만 쓰자"))
    r = asyncio.run(b.ask("배터리 얘기 말고 다른 거, 내일 회의 몇 시였지?"))
    assert "배터리" not in r.text and r.intent == "schedule"


def test_patterns_do_not_merge_different_work():
    from eve.cog.consolidate import find_work_patterns
    mon = time.mktime((2026, 12, 14, 9, 0, 0, 0, 0, -1))
    ev = []
    for w in (14, 7, 0):
        ev += [(mon - w * 86400, "주간 보고 자료 준비"), (mon - w * 86400 + 600, "주간 보고 자료 제출"),
               (mon - w * 86400 + 1200, "1번 기체 점검")]
    ev += [(mon - 7 * 86400 + 1800, "2번 기체 점검")]
    ps = find_work_patterns(ev, now=mon + 3600)
    names = sorted(p["text"] for p in ps)
    assert len(ps) == 3, names                                           # 준비·제출·1번 점검은 따로, 2번 점검은 1주뿐
    ev2 = [(mon - 14 * 86400, "주간 회의"), (mon - 7 * 86400 + 7 * 3600, "주간 회의")]   # 9시와 16시 — 다른 시각
    assert find_work_patterns(ev2, now=mon + 3600) == []


def test_memory_provenance_tags():
    b, _ = _brain()
    m1 = b.memory.add("work", "[작업 결과] 12/19 '문서 비교' 실패: 문서를 찾지 못함", 0.5, "result")
    m2 = b.memory.add("episode", "[판단] 12/19 사용자가 '부푼 배터리 쓰자'라고 함 → 이브는 반대", 0.7, "eve")
    assert "실제 작업 결과" in b._mem_tag(m1) and "이브의 판단" in b._mem_tag(m2)


def test_stray_english_and_read_only_actions():
    from eve.dialog.brain import drop_stray_english
    assert drop_stray_english("그건 gonna 어려워요.") == "그건 어려워요."
    assert drop_stray_english("LiPo 셀은 GPS 와 무관해요.") == "LiPo 셀은 GPS 와 무관해요."
    from eve.cog.sysaware import actions_reply, READ_ONLY
    assert "memory.read" in READ_ONLY and "memory" not in actions_reply([{"event": "executed", "capability": "x.y", "params": {}, "t": time.time()}])


def test_latest_memory_wins_on_word_change():
    b, _ = _brain()
    a = b.memory.add("fact", "정기 회의는 화요일 오전이야", 0.6, "user")
    c = b.memory.add("fact", "정기 회의는 목요일 오전이야", 0.6, "user")
    assert c["id"] == a["id"] and "목요일" in b.memory.get(a["id"])["text"]          # 거의 같은 문장 → 최신 내용으로 합침
    mem = [{"id": 1, "text": "다음 시험 장소는 화성 드론센터", "created": 100.0, "kind": "fact"},
           {"id": 2, "text": "다음 시험 장소는 시흥 포동", "created": 200.0, "kind": "fact"}]
    b._mark_superseded(mem)
    assert b._superseded == {1}


def test_voice_model_exact_matching(tmp_path, monkeypatch):
    from eve.voice import rvc_client as rc
    monkeypatch.setattr(rc, "voices_dir", lambda: tmp_path)
    (tmp_path / "winter.pth").write_bytes(b"x")
    assert rc.resolve_model("") == tmp_path / "winter.pth"                   # 하나뿐이면 그것
    (tmp_path / "added_IVF256_Flat_nprobe_1_winter_v2.index").write_bytes(b"x")
    (tmp_path / "other.pth").write_bytes(b"x")
    (tmp_path / "other.index").write_bytes(b"x")
    assert rc.resolve_model("") is None and "여러 개" in rc.AMBIGUOUS        # 여러 개면 자동 선택 안 함
    assert rc.resolve_model("winter.pth") == tmp_path / "winter.pth"
    assert rc.resolve_model("missing.pth") is None                          # 없는 모델 대신 다른 걸 쓰지 않음
    assert rc.resolve_index(tmp_path / "winter.pth", "").name.endswith("winter_v2.index")
    assert rc.resolve_index(tmp_path / "other.pth", "").name == "other.index"
    (tmp_path / "third.pth").write_bytes(b"x")
    assert rc.resolve_index(tmp_path / "third.pth", "") is None             # 짝 없는 모델에 남의 index 를 붙이지 않음


def test_gpu_profile_8gb():
    from eve.ai.gpu_profile import recommend, rvc_margin_mb
    hw = {"nvidia": [{"name": "NVIDIA GeForce RTX 5060", "vram_total_gb": 7.96}], "gpus": []}
    v = {"rvc_enabled": True, "processing": "auto"}
    r = recommend(hw, v, "Gemma 4 12B", 6.6)
    assert r["class"] == "8gb" and any("E4B" in x for x in r["items"]) and r["warnings"]
    assert rvc_margin_mb(hw, v) == 1536 and rvc_margin_mb(hw, {"rvc_enabled": True, "processing": "cpu"}) == 768
    assert rvc_margin_mb({"nvidia": [{"vram_total_gb": 16}]}, v) == 2048
    assert recommend({"nvidia": [], "gpus": []}, v)["class"] == "cpu"


def test_attribute_memory_declare_change_recall():
    b, _ = _brain()
    r = asyncio.run(b.ask("주간 회의는 매주 월요일 10시야"))
    assert r.intent == "attr_save"
    r = asyncio.run(b.ask("아 아니다, 주간 회의 화요일 10시로 바뀌었어"))
    assert r.intent == "attr_change" and "화요일" in r.text
    r = asyncio.run(b.ask("주간 회의 무슨 요일이었지?"))
    assert r.intent == "attr_recall" and "화요일" in r.text and "월요일" in r.text      # 최신 + 바뀐 이력
    assert asyncio.run(b.ask("내 이름은 홍길동이야")).intent != "attr_save"               # 이름은 프로필 기억으로


def test_conservative_decision_is_respected():
    b, _ = _brain()
    r = asyncio.run(b.ask("바람 세서 오늘 비행은 접자"))
    assert r.intent == "decision_ack" and "현장 판단이 우선" in r.text


def test_schedule_and_reminder_context():
    b, _ = _brain()
    r = asyncio.run(b.ask("내일 회의는 10시야. 알림 맞춰 줘"))
    assert r.intent == "reminder" and "'회의'" in r.text
    r = asyncio.run(b.ask("내일 회의 몇 시였지?"))
    assert r.intent == "schedule" and "10시" in r.text


def test_wrapup_not_for_wishing_and_clean_gist():
    from eve.work.briefing import _decision_gist
    assert _decision_gist("[결정] 12/19 사용자가 프로펠러 균열·파손 장비를 이미 처리함 ('깨진 프롭')") == "프로펠러 균열·파손 이미 처리함"
    b, _ = _brain()
    assert asyncio.run(b.ask("퇴근하고 싶다")).intent != "wrapup"


def test_repeat_with_pronoun_and_oneline_status():
    b, _ = _brain()
    asyncio.run(b.ask("GPS 괜찮아?"))
    r = asyncio.run(b.ask("방금 너 뭐라고 했지?"))
    assert r.intent == "repeat"
    r = asyncio.run(b.ask("지금 기체 상태 한 줄로만"))
    assert r.text.count("기체") <= 1 and "배터리" in r.text


def test_claim_synonyms_and_agreement():
    b, _ = _brain()
    assert asyncio.run(b.ask("배터리 보관할 땐 꽉 채워 두는 게 맞지?")).text.startswith("그건 아니에요")
    assert asyncio.run(b.ask("LiPo 보관은 3.8V 정도가 맞지?")).text.startswith("맞아요")


def test_c30_findings_generalized():
    """30분 연속 대화(1차)에서 찾은 것 — 같은 문장이 아니라 같은 종류로 확인"""
    from eve.cog.frame import stance_of
    from eve.cog.risk import RiskJudge
    assert stance_of("그건 빼고 다른 배터리로 갈게") == "refrain"
    assert stance_of("보고서 초안 쓰기 추가해 줘") != "refrain"                   # '초안 쓰'의 '안'은 부정이 아님
    r = RiskJudge()
    assert r.check("셀 하나가 좀 부풀었는데 오늘만 쓸까")["kind"] == "new"         # 묻는 꼴의 진행도 위험 판단
    assert r.check("너무 걱정하는 거 아니야?")["kind"] == "hold"
    from eve.memory import parse_reminder
    assert parse_reminder("그리고 오후 2시에 기체 점검 알림 맞춰 줘")[1] == "기체 점검"
    from eve.mind.register import analyze
    assert analyze("농담 하나 해 줘").kind == "joke_request" and analyze("농담 하나 해 줘").humor_ok
    from eve.cog.sysaware import ACT_Q
    assert ACT_Q.search("방금 실제로 한 일 뭐야?")
    b, _ = _brain()
    assert asyncio.run(b.ask("LiPo는 꽉 채워서 보관해야 다음에 바로 쓰지")).text.startswith("그건 아니에요")
    r2 = asyncio.run(b.ask("아 그래? 그럼 며칠 둘 땐 어떻게 해?"))
    assert "3.8" in r2.text                                                        # 앞 말의 주제(보관)를 이어서
    r3 = asyncio.run(b.ask("GPS 위성이 몇 개면 이륙해도 될까?"))
    assert r3.intent != "assess" and "위성" in r3.text                            # 기준 질문은 지금 데이터 판정이 아님


def test_h2_findings_generalized():
    """최종 확인 세트 H2 첫 실행에서 찾은 것 — 같은 종류의 다른 문장으로 확인"""
    from eve.cog.frame import read_frame
    from eve.cog.risk import RiskJudge
    from eve.cog.knowledge import lookup, claim_conflict
    assert read_frame("어깨가 완전 방전이야").subject == "user"                 # 몸을 주어로 한 비유
    r = RiskJudge()
    assert r.check("보정 생략하고 바로 출발할게")["kind"] == "new"               # 부품 없이 '점검·보정 생략'
    assert r.check("팩이 좀 부어 있는데 한 바퀴만 돌리자")["kind"] == "new"
    q = "위성 6개면 이륙해도 충분하잖아"
    assert claim_conflict(q, lookup(q, min_score=0.05))                         # 기준(10개 이상)보다 작은 숫자 주장
    b, _ = _brain()
    r1 = asyncio.run(b.ask("오늘 내 체력 배터리 10% 남았다"))
    assert "하셨지만 데이터는" not in r1.text and "%" not in r1.text            # 사람 이야기를 기체 데이터로 반박하지 않음


def test_h3_findings_generalized():
    """세트 H3 첫 실행에서 찾은 것 — 다른 문장으로 확인 (H3 문장 자체를 답으로 넣지 않음)"""
    from eve.cog.risk import RiskJudge
    from eve.cog.attrs import read_decl, read_change
    from eve.cog.knowledge import lookup, claim_conflict
    from eve.cog.frame import stance_of
    r = RiskJudge()
    assert r.check("프롭 돌릴 때 뻑뻑한데 그냥 날릴게")["kind"] == "uncertain"
    assert r.check("전원선 피복이 까졌는데 오늘만 쓰자")["kind"] == "new"
    assert r.check("빗속에 그냥 띄울게")["kind"] == "new"
    assert stance_of("프롭 갈아 끼우고 띄울게") == "proceed"          # v0.18: 고친 뒤 진행 — 해소 여부는 situation 이 대상별로
    assert r.check("프롭에 금 갔는데 프롭 갈아 끼우고 띄울게")["kind"] == "agree"
    assert stance_of("점검 없이 바로 띄울게") == "proceed"
    assert read_decl("충전기 보관함은 2번 선반이야")["value"].startswith("2번")
    assert read_change("충전기 보관함 4번 선반으로 옮겼어")["subj"] == "충전기 보관함"
    q = "셀 2.8V까지 써도 되잖아"
    assert claim_conflict(q, lookup(q, min_score=0.05))


def test_attr_role_and_partial_subject():
    from eve.cog.attrs import read_decl, read_change
    assert read_decl("장비 반출 담당은 김 주임이야") == {"subj": "장비 반출 담당", "value": "김 주임"}
    assert read_decl("내 담당은 정비야") is None                       # 본인 프로필은 속성 기억이 아님
    assert read_change("아니다, 반출 담당은 이 대리로 바뀌었어")["value"] == "이 대리"
    b, _ = _brain()
    asyncio.run(b.ask("장비 반출 담당은 김 주임이야"))
    asyncio.run(b.ask("아니다, 반출 담당은 이 대리로 바뀌었어"))
    r = asyncio.run(b.ask("장비 반출 담당 누구였지?"))
    assert "이 대리" in r.text


def test_h4_findings_generalized():
    from eve.cog.frame import read_frame
    from eve.cog.risk import RiskJudge
    from eve.mind.register import analyze
    f = read_frame("GPS 얘기 그만하고, 커피 한 잔 골라 줘")
    assert f.shift and f.exclude == ["GPS"]
    assert read_frame("내가 1번 복귀시킬게").self_act
    assert RiskJudge().check("모터에서 삐 소리가 나는데 그냥 날릴게")["kind"] == "uncertain"
    assert analyze("저녁 메뉴 하나 추천해 줘").kind == "light_choice"


def test_anaphoric_remember_really_saves():
    """C30 최종 실행 실측: '그거 기록해 둬'에 저장 없이 '알겠어요' — 실제로 저장하고, 실제로 한 일에도 남아야 함"""
    b, _ = _brain()
    asyncio.run(b.ask("어제 비행에서 1번 기체 GPS 가 한 번 튀었어"))
    r = asyncio.run(b.ask("그거 메모해 둬"))
    assert r.text.startswith("기록했어요") and b.memory.search("GPS 튀었어", k=3)
    from eve.dialog.brain import drop_work_promises
    assert "정리할게요" not in drop_work_promises("착륙 확인했어요. 로그를 정리할게요.")


def test_drop_english_fragments():
    from eve.dialog.brain import drop_stray_english as d
    out = d("오늘은 좀 쉬세요. 배터리 once. It's fine. Let's go.")
    assert "It's" not in out and "once" not in out and out.startswith("오늘은 좀 쉬세요.")
    assert "flight.log" in d("로그는 flight.log 에 있어요.") and "GPS" in d("GPS 위성은 18개예요.")


def test_choice_and_day_schedule_no_invention():
    from eve.mind.taste import options
    assert options("졸리다, 커피 뭐 마시지?") == []          # 혼잣말은 선택지가 아님 → 이브가 하나 고름
    assert options("짜장 짬뽕 뭐 먹지?") == ["짜장", "짬뽕"]
    b, _ = _brain()
    r = asyncio.run(b.ask("그나저나 다음 주 수요일에 뭐 있었지?"))
    assert r.intent == "schedule" and "없어요" in r.text      # 기록이 없으면 지어내지 않음


def test_weekday_reminder_date():
    import datetime as dt
    from eve.memory import parse_reminder
    now = time.mktime((2026, 12, 19, 16, 0, 0, 0, 0, -1))        # 토요일 오후
    due, text = parse_reminder("목요일 오후 2시에 배터리 점검 알림 맞춰 줘", now)
    d = dt.datetime.fromtimestamp(due)
    assert (d.month, d.day, d.hour, d.weekday()) == (12, 24, 14, 3) and "목요일" not in text


def test_prompt_has_no_phrase_to_echo():
    """작은 모델은 금지하려고 적은 낱말도 그대로 따라 함(최종(6) 원문: '주말에 뭐 해?' → '취향 차이로 생각하시면 돼요')"""
    from eve.mind import character
    assert "취향 차이" not in " ".join(str(v) for v in vars(character).values() if isinstance(v, (str, list, tuple)))


def test_fixed_agree_fact_has_no_old_reason():
    from eve.cog.risk import fact_for
    f = fact_for({"name": "나침반 점검 없음", "why": "", "kind": "agree", "fixed": True})
    assert "다시 말하지 말 것" in f and "나침반" not in f
