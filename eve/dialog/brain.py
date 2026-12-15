"""EVE 대화 두뇌.

1) 기체 제어 요청은 LLM과 무관하게 항상 먼저 걸러서 정중히 거절합니다 (제어 권한 없음).
2) 시험 모드 전환 같은 EVE 자체 명령은 내장 처리합니다.
3) LLM 이 설정·연결되어 있으면 텔레메트리 요약을 함께 넘겨 답을 받습니다.
4) LLM 이 없거나 실패하면 내장 규칙 기반 한국어 대화로 답합니다 (오프라인).
"""
from __future__ import annotations

import datetime as dt
import json
import re
from dataclasses import dataclass, field

from ..llm.providers import LLMError, LLMProvider, NoneProvider
from ..telemetry.simulator import SCENARIOS


@dataclass
class Reply:
    text: str
    speech: str | None = None
    intent: str = "unknown"
    engine: str = "rules"          # rules | llm:<name> | guard
    origin: str = "NONE"
    actions: list = field(default_factory=list)   # EVE 내부 동작 (예: 시나리오 변경) — 기체 명령 아님

    def to_dict(self):
        return {"text": self.text, "speech": self.speech or self.text, "intent": self.intent,
                "engine": self.engine, "origin": self.origin, "actions": self.actions}


CONTROL_VERBS = (r"((이륙|착륙|복귀|귀환|정지|호버링|회피|시동|rtl|arm|disarm|takeoff|land)\s*(을|를)?\s*"
                 r"(해|시켜|하라|하세요|해라|걸어|꺼|켜|진행|실행|명령|시작|하자)"
                 r"|멈춰|띄워|날려|착륙시|이륙시|돌려보내|모드\s*(를|을)?\s*(바꿔|변경|전환)"
                 r"|(고도|속도).{0,4}(올려|내려|높여|낮춰)|미션\s*(을|를)?\s*(시작|업로드|전송|올려))")

SC_WORDS = [("배터리", "low_battery"), ("gps", "gps_degraded"), ("지피에스", "gps_degraded"),
            ("위성", "gps_degraded"), ("통신", "link_loss"), ("두절", "link_loss"), ("링크", "link_loss"),
            ("강풍", "high_wind"), ("바람", "high_wind"), ("근접", "multi"), ("충돌", "multi"),
            ("다중", "multi"), ("정상", "normal"), ("기본", "normal")]

KO_NUM = {"일": 1, "이": 2, "삼": 3, "사": 4, "한": 1, "두": 2, "세": 3, "네": 4}


class Brain:
    def __init__(self, hub, rules, llm: LLMProvider | None = None, sim=None, name="이브", engines=None,
                 address=None):
        self.hub, self.rules, self.sim = hub, rules, sim
        self.address = address or (lambda: "운용자님")
        self.llm = llm or NoneProvider({})
        self.llm_ok = False
        self.name = name
        self.engines = engines or (lambda: {})
        self.history: list[dict] = []

    async def refresh_llm(self):
        self.llm_ok, self.llm_status = await self.llm.available()
        return self.llm_ok, self.llm_status

    # ------------------------------------------------------------
    async def ask(self, text: str) -> Reply:
        q = text.strip()
        snap = self.hub.snapshot()
        origin = snap["origin"]
        r = self._guard(q, origin) or self._builtin_command(q, origin)
        if r is None and self.llm_ok:
            try:
                ans = await self.llm.chat(self._system_prompt(snap), self._messages(q))
                ans = self._post_check(ans)
                r = Reply(ans, intent="llm", engine=f"llm:{self.llm.name}", origin=origin)
            except LLMError as e:
                r = self._rules_answer(q, snap)
                r.text += f"\n(외부/로컬 AI 응답 실패로 내장 응답을 사용했습니다: {str(e)[:80]})"
        if r is None:
            r = self._rules_answer(q, snap)
        self.history += [{"role": "user", "content": q}, {"role": "assistant", "content": r.text}]
        self.history = self.history[-12:]
        return r

    # ---- 1. 제어 요청 차단 ----
    def _guard(self, q: str, origin: str) -> Reply | None:
        low = q.lower()
        if "시나리오" in low:
            return None  # 시험 시나리오 명령은 가상 데이터만 바꾸므로 제어 아님
        if re.search(CONTROL_VERBS, low):
            question = ("?", "어떻게", "방법", "절차", "언제", "왜", "가능", "까", "했어", "했나", "했니",
                        "중이", "중인", "됐", "되었", "상태", "했는지", "하는지", "뭐야", "무엇")
            if any(w in low for w in question) and not re.search(r"(해|시켜)\s*줘", low):
                return None  # 상태·절차 질문은 대화로 답함
            t = ("저는 기체를 직접 제어할 권한이 없습니다. 이륙, 착륙, 복귀, 모드 변경 같은 명령은 "
                 "GCS에서 운용자께서 직접 수행해 주세요. 필요한 상태 정보는 제가 바로 확인해 드리겠습니다.")
            return Reply(t, intent="control_refused", engine="guard", origin=origin)
        return None

    # ---- 2. EVE 내부 명령 ----
    def _builtin_command(self, q: str, origin: str) -> Reply | None:
        low = q.lower()
        if ("시나리오" in low or "시험" in low or "모의" in low or "가상" in low) and \
                any(k in low for k in ("바꿔", "변경", "전환", "시작", "틀어", "보여", "해줘")):
            if self.sim is None or self.hub.source_kind != "sim":
                return Reply("지금은 실제 데이터 연결 모드라서 가상 시나리오를 바꿀 수 없습니다. "
                             "시험 모드는 설정에서 telemetry.source 를 sim 으로 실행했을 때만 쓸 수 있습니다.",
                             intent="scenario", origin=origin)
            for w, sc in SC_WORDS:
                if w in low:
                    self.sim.set_scenario(sc)
                    return Reply(f"시험 모드 시나리오를 '{SCENARIOS[sc]}'(으)로 바꿨습니다. 가상 데이터입니다.",
                                 intent="scenario", origin="SIM", actions=[{"scenario": sc}])
            names = ", ".join(SCENARIOS.values())
            return Reply(f"어떤 시나리오로 바꿀까요? 가능한 시나리오: {names}.", intent="scenario", origin=origin)
        return None

    # ---- 3. LLM ----
    def _system_prompt(self, snap: dict) -> str:
        active = [a.to_dict() for a in self.rules.active.values()]
        compact = {"data_origin": snap["origin"], "source": snap["source_detail"],
                   "vehicles": [{k: v for k, v in x.items() if v is not None and k != "extra"} for x in snap["vehicles"]],
                   "alerts": [{"level": a["level_ko"], "text": a["text"]} for a in active],
                   "local_time": dt.datetime.now().strftime("%H:%M")}
        return (
            f"너는 모빌리티랩 전용 항공 관제 보조 AI '{self.name}'(EVE, Embedded Virtual Engineer)이다. "
            f"사용자 호칭은 '{self.address()}'.\n"
            "말투: 차분하고 지적인 여성 관제사. 평상시엔 자연스럽고 친근하게, 비행 중(armed=true 기체 있음)엔 "
            "한두 문장으로 간결하게, 경고가 있으면 경고부터 명확하게.\n"
            "규칙:\n"
            "- 한국어 존댓말로, 음성으로 읽기 좋게 1~3문장으로 짧게 답한다. 마크다운·목록·이모지 금지. 같은 말 반복 금지.\n"
            "- 기체 제어 권한이 없다. 이륙·착륙·복귀·모드 변경 등을 실행하겠다고 말하지 말고, 운용자가 GCS에서 하도록 안내한다.\n"
            "- 아래 텔레메트리에 없는 값은 추측하지 말고 '데이터가 없습니다'라고 말한다.\n"
            "- data_origin 이 SIM 이면 답에 '가상 데이터 기준'임을 밝힌다. NONE 이면 수신 중인 데이터가 없다고 말한다.\n"
            "- stale=true 인 기체 값은 오래된 값이라고 밝힌다.\n"
            "- 안전 관련 판단은 권고로만 말하고, 최종 판단은 운용자에게 있음을 존중한다.\n"
            f"현재 텔레메트리(JSON): {json.dumps(compact, ensure_ascii=False)}"
        )

    def _messages(self, q):
        return self.history[-6:] + [{"role": "user", "content": q}]

    @staticmethod
    def _post_check(ans: str) -> str:
        ans = re.sub(r"[*#`>]+", "", ans).strip()
        if re.search(r"(이륙|착륙|복귀|시동).{0,6}(하겠습니다|시키겠습니다|했습니다|명령을 보냈)", ans):
            ans += " (참고: 이브는 기체 제어 권한이 없어 실제 명령은 보내지 않았습니다.)"
        return ans

    # ---- 4. 내장 규칙 기반 대화 ----
    def _rules_answer(self, q: str, snap: dict) -> Reply:
        low = q.lower().replace(" ", "")
        origin = snap["origin"]
        vs = snap["vehicles"]
        pick = self._pick_vehicle(q, vs)
        target = [pick] if pick else vs
        pre = "가상 데이터 기준으로, " if origin == "SIM" else ""

        def has(*ws):
            return any(w in low for w in ws)

        flying = any(v.get("armed") for v in vs)
        if has("안녕", "하이", "반가"):
            if flying:
                return Reply(f"네, {self.address()}. 비행 중입니다. 필요한 정보를 말씀해 주세요.", intent="greet", origin=origin)
            return Reply(f"안녕하세요, {self.address()}. {self.name}입니다. 무엇을 확인해 드릴까요?",
                         intent="greet", origin=origin)
        if has("고마", "감사", "수고"):
            return Reply("천만에요. 계속 지켜보고 있겠습니다.", intent="thanks", origin=origin)
        if has("누구", "소개", "이름", "정체"):
            return Reply(f"저는 모빌리티랩의 관제 보조 AI, {self.name}입니다. 텔레메트리를 지켜보며 상태를 분석하고 "
                         "음성으로 안내해 드립니다. 기체를 직접 제어하지는 않습니다.", intent="intro", origin=origin)
        if has("도움", "뭘할수", "무엇을할수", "기능", "할수있"):
            return Reply("기체 상태 요약, 배터리, 고도, 속도, GPS, 통신, 바람, 위치, 경고 내용을 물어보실 수 있습니다. "
                         "'일번 기체 배터리 어때?'처럼 기체 번호를 붙여도 됩니다. 시험 모드에서는 "
                         "'배터리 부족 시나리오로 바꿔줘'라고 하시면 가상 상황이 바뀝니다.", intent="help", origin=origin)
        if has("몇시", "시간", "시각") and not has("비행시간"):
            now = dt.datetime.now()
            mm = f"{now.minute}분" if now.minute else "정각"
            return Reply(f"현재 시각은 {now.hour}시 {mm}입니다.", intent="time", origin=origin)
        if has("엔진", "llm", "음성인식", "음성합성", "모델"):
            e = self.engines()
            return Reply(f"대화 엔진은 {e.get('llm', '-')}, 음성 합성은 {e.get('tts', '-')}, "
                         f"음성 인식은 {e.get('stt', '-')}을 사용 중입니다.", intent="engines", origin=origin)

        if not vs:
            return Reply("현재 수신 중인 텔레메트리가 없습니다. GCS 연결 또는 시험 모드를 확인해 주세요.",
                         intent="no_data", origin=origin)

        if has("경고", "주의", "문제", "이상", "위험", "알림"):
            act = list(self.rules.active.values())
            if pick:
                act = [a for a in act if pick["vid"] in a.vids]
            if not act:
                return Reply(pre + "현재 활성 경고는 없습니다.", intent="alerts", origin=origin)
            body = " ".join(a.text + "." for a in act[:4])
            more = f" 외 {len(act) - 4}건이 더 있습니다." if len(act) > 4 else ""
            return Reply(pre + f"활성 경고 {len(act)}건입니다. " + body + more, intent="alerts", origin=origin)

        items = []
        intent = "status"
        for v in target:
            n = v["name"]
            if v.get("stale"):
                items.append(f"{n}는 {v['age_s']:.0f}초째 데이터가 들어오지 않아 마지막 값만 있습니다")
                continue
            if has("배터리", "전압", "잔량"):
                intent = "battery"
                items.append(f"{n} 배터리 {_f(v['battery_pct'], '.0f')}%, {_f(v['battery_v'], '.1f')}V")
            elif has("고도", "높이"):
                intent = "altitude"
                items.append(f"{n} 고도 {_f(v['alt_m'], '.0f')}m, 상승률 {_f(v['climb'], '.1f')}m/s")
            elif has("속도", "빠르"):
                intent = "speed"
                items.append(f"{n} 대지속도 {_f(v['groundspeed'], '.1f')}m/s")
            elif has("gps", "지피에스", "위성", "gnss"):
                intent = "gps"
                items.append(f"{n} GPS {v.get('gps_fix_name') or '-'}, 위성 {_f(v['satellites'], 'd')}개, HDOP {_f(v['hdop'], '.1f')}")
            elif has("통신", "링크", "신호", "전파"):
                intent = "link"
                items.append(f"{n} 통신 품질 {_f(v['link_pct'], '.0f')}%")
            elif has("바람", "풍속", "풍향"):
                intent = "wind"
                items.append(f"{n} 위치 추정 풍속 {_f(v['wind_ms'], '.1f')}m/s")
            elif has("위치", "어디", "거리", "홈", "이륙지점"):
                intent = "position"
                items.append(f"{n}는 이륙 지점에서 {_f(v['home_dist_m'], '.0f')}m, 고도 {_f(v['alt_m'], '.0f')}m")
            elif has("복귀", "귀환", "돌아올", "rtl"):
                intent = "return"
                items.append(f"{n} 이륙 지점까지 {_f(v['home_dist_m'], '.0f')}m, 고도 {_f(v['alt_m'], '.0f')}m, "
                             f"배터리 {_f(v['battery_pct'], '.0f')}%")
            elif has("모드", "시동", "무장", "이륙했", "착륙했", "비행중", "날고", "떠있"):
                intent = "mode"
                arm = "시동 중" if v.get("armed") else "시동 꺼짐" if v.get("armed") is False else "시동 상태 모름"
                items.append(f"{n} {v.get('mode') or '모드 정보 없음'}, {arm}")
            elif has("상태", "현황", "요약", "브리핑", "어때", "괜찮", "보고", "전체"):
                arm = "시동" if v.get("armed") else "대기"
                items.append(f"{n} {v.get('mode') or arm}, 고도 {_f(v['alt_m'], '.0f')}m, "
                             f"배터리 {_f(v['battery_pct'], '.0f')}%, GPS 위성 {_f(v['satellites'], 'd')}개")
            else:
                intent = "unknown"
                break
        if intent == "unknown" or not items:
            return Reply("죄송합니다, 질문을 정확히 이해하지 못했습니다. '전체 상태 알려줘', '배터리 어때?', "
                         "'경고 있어?'처럼 말씀해 주세요.", intent="unknown", origin=origin)
        text = pre + ". ".join(items) + "."
        if intent == "return":
            text += " 복귀 여부는 운용자께서 GCS에서 판단해 주세요."
        if intent == "status":
            n_act = len(self.rules.active)
            text += f" 활성 경고 {n_act}건입니다." if n_act else " 활성 경고는 없습니다."
        return Reply(text, intent=intent, origin=origin)

    @staticmethod
    def _pick_vehicle(q: str, vs: list) -> dict | None:
        m = re.search(r"(\d)\s*번", q) or re.search(r"([일이삼사한두세네])\s*번\s*(기체|기|드론)", q) \
            or re.search(r"([일이삼사])번", q)
        if not m:
            return None
        g = m.group(1)
        n = int(g) if g.isdigit() else KO_NUM.get(g)
        return next((v for v in vs if v["vid"] == n), None)


def _f(x, spec):
    if x is None:
        return "-"
    try:
        return format(x, spec)
    except (ValueError, TypeError):
        return str(x)
