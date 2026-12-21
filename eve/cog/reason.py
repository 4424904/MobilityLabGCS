"""독립적 판단 (Independent Reasoning) — 사용자의 말을 그대로 받아들이지 않고, 데이터·기억·이전 판단과 대조해 '이브의 입장'을 세움.

하는 일 (AI 를 부르기 전에 규칙으로 — 작은 모델도 결론을 바꾸지 못하게 '검토 결과'로 전달)
1) 사용자 주장 검토: 말 속 수치·상태(배터리 %, 바람 세기, GPS·통신 상태, 경고 없음 등)를 실제 기체 데이터와 대조
   → 일치 / 다름 / 확인 불가. 다르면 동의하지 않고 근거를 말하도록 지시
2) 판단 재검토: 이브가 앞서 낸 판단(예: 비행 가능)과 지금 데이터가 달라졌으면 '재검토'를 먼저 말하게 함
3) 기억과 충돌: 사용자가 말한 사실이 이전 기억과 다르면 어느 쪽이 맞는지 확인을 요청
4) 의도 파악·더 나은 방법: 요청의 목적을 추정해, 더 효율적인 방법이 있으면 먼저 제안 (실행은 하지 않음)
5) 선택지 비교: 'A랑 B 중 뭐가 나아?'에는 기준을 세워 비교하고 이브의 추천을 분명히
6) 동조 방지: 검토 결과 '다름'인데 답이 '맞아요'로 시작하면 바로잡음 (post_check)
안전·비행 관련 검토는 친밀도·감정 상태와 무관하게 같은 기준으로 함.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

AGREE_START = re.compile(r"^\s*(네[,.!\s]|네$|맞아요|맞습니다|맞아|그렇죠|그렇습니다|그럼요|물론|좋습니다|좋아요|괜찮습니다|괜찮아요)")


@dataclass
class Stance:
    checks: list = field(default_factory=list)      # {"claim","data","verdict"}
    disagree: bool = False
    notes: list = field(default_factory=list)       # AI 에 줄 검토 지시
    suggestion: str = ""                             # 더 나은 방법 제안
    options: bool = False
    revisit: str = ""                                # 이전 판단 재검토
    conflict: str = ""                               # 사용자 정정이 기록(문서·기억)과 다를 때 먼저 말할 문장
    practice: str = ""                               # v0.13 사용자 생각이 일반적인 안전 운용과 다를 때의 이유 (이브의 독립 의견)

    def lead(self) -> str:
        """데이터와 다른 사용자 주장 → 먼저 말할 정정 문장 (AI 가 결론을 바꾸지 못하게 이브가 직접)"""
        bad = [c for c in self.checks if c["verdict"] == "disagree"]
        if self.practice:
            bad = []        # v0.14 '배터리 15%까지는 괜찮잖아'는 지금 잔량 주장이 아니라 운용 기준 — 지금 데이터와 비교하지 않음 (실측)
        s = " ".join(f"'{c['claim']}'이라고 하셨지만 데이터는 {c['data']}예요." for c in bad[:2])
        return (s + " " + self.conflict).strip() if self.conflict else s

    def memo(self) -> str:
        out = []
        for c in self.checks:
            mark = {"agree": "일치", "disagree": "다름", "unknown": "확인 불가"}[c["verdict"]]
            out.append(f"- 사용자 말 '{c['claim']}' ↔ 데이터 {c['data']} → {mark}")
        if self.conflict:
            out.append(f"- 기록과 충돌: 이브가 이미 '{self.conflict}'라고 말했다. 반복하지 말고, 어느 쪽이 맞는지 확인하자고 짧게 말하라. "
                       "사용자 말을 그대로 사실로 받아들이지 마라")
        if self.disagree:
            out.append(f"- 판단: 사용자 말이 데이터와 다르다. 정정 문장('{self.lead()}')은 이브가 이미 말했다. "
                       "그 문장을 반복하지 말고, 그래서 무엇을 하면 좋을지 이어서 말하라. 동의하는 말 금지")
        if self.revisit:
            out.append(f"- 재검토: {self.revisit}")
        out += [f"- {n}" for n in self.notes]
        if self.suggestion:
            out.append(f"- 더 나은 방법이 있으면 먼저 제안: {self.suggestion} (실행하지 말고 제안만)")
        return ("[이브의 검토 — 이 결론을 따를 것]\n" + "\n".join(out)) if out else ""


def _num(s: str) -> float | None:
    try:
        return float(s)
    except (TypeError, ValueError):
        return None


HYPO = re.compile(r"\d+(?:\.\d+)?\s*(%|퍼|m/s|미터|도|개)?\s*(정도|쯤)?\s*(면|이면|라면|이라면|일\s*때|인\s*경우|일\s*경우)(?![가-힣])|만약|가정|(했|됐|이었|였)다면|"
                  r"\d+(?:\.\d+)?\s*(%|퍼|m/s|미터|m|도|개|V|볼트)?\s*(을|를|이|가)?\s*(넘으면|넘어가면|넘기면|이상이면|이하면|아래면|밑이면|미만이면|초과하면|되면|떨어지면|내려가면|안\s*되면|(아래|밑)으?로\s*(가|내려가|떨어지)면)")


def check_claims(q: str, vehicles: list, active_alerts: list, pick=None) -> list[dict]:
    """사용자 말 속 데이터 주장을 실제 값과 대조"""
    out = []
    vs = [pick] if pick else vehicles
    if not vs:
        return out
    v = vs[0] if len(vs) == 1 or pick else None
    low = q.lower()
    # v0.11: '배터리 25%면', '바람 9m/s 정도라면' 같은 가정은 지금 데이터에 대한 주장이 아님 → 대조하지 않음(가정 판단은 따로)
    if HYPO.search(q):
        return out
    # 배터리 수치
    m = re.search(r"배터리\D{0,6}(\d{1,3})\s*(%|퍼)", q) or (re.search(r"(\d{1,3})\s*(%|퍼)", q) if "배터리" in q else None)
    if m:
        said = float(m.group(1))
        known = [x for x in ([v] if v else vs) if x.get("battery_pct") is not None]
        if known:
            out.append({"claim": f"배터리 {m.group(1)}%", "data": ", ".join(f"{x['name']} {x['battery_pct']:.0f}%" for x in known),
                        "verdict": "agree" if any(abs(said - x["battery_pct"]) < 10 for x in known) else "disagree"})
    # 배터리 충분/부족
    if re.search(r"배터리\S*\s*(충분|넉넉|많이\s*남|괜찮)", q):
        vals = [x["battery_pct"] for x in vs if x.get("battery_pct") is not None]
        if vals:
            out.append({"claim": "배터리 충분", "data": ", ".join(f"{x['name']} {x['battery_pct']:.0f}%" for x in vs if x.get('battery_pct') is not None),
                        "verdict": "agree" if min(vals) >= 50 else "disagree"})
    # 바람
    if re.search(r"바람\S*\s*(약|잔잔|없|괜찮|별로\s*안)", q):
        w = [x["wind_ms"] for x in vs if x.get("wind_ms") is not None]
        if w:
            out.append({"claim": "바람 약함", "data": f"풍속 최대 {max(w):.1f}m/s", "verdict": "agree" if max(w) < 6 else "disagree"})
        else:
            out.append({"claim": "바람 약함", "data": "풍속 데이터 없음", "verdict": "unknown"})
    if re.search(r"바람\S*\s*(세|강|심)", q):
        w = [x["wind_ms"] for x in vs if x.get("wind_ms") is not None]
        if w:
            out.append({"claim": "바람 강함", "data": f"풍속 최대 {max(w):.1f}m/s", "verdict": "agree" if max(w) >= 6 else "disagree"})
    # GPS
    if re.search(r"(gps|지피에스|위성)\S*\s*(괜찮|정상|좋|문제\s*없|충분)", low):
        bad = [x for x in vs if (x.get("gps_fix") or 0) < 3 or (x.get("satellites") or 0) < 8 or (x.get("hdop") or 9) > 2]
        out.append({"claim": "GPS 정상", "data": ", ".join(f"{x['name']} 위성 {x.get('satellites')}개·HDOP {x.get('hdop')}" for x in vs),
                    "verdict": "disagree" if bad else "agree"})
    # 통신
    if re.search(r"(통신|링크|신호)\S*\s*(괜찮|정상|좋|문제\s*없|충분)", q):
        lk = [x["link_pct"] for x in vs if x.get("link_pct") is not None]
        if lk:
            out.append({"claim": "통신 양호", "data": f"통신 최저 {min(lk):.0f}%", "verdict": "agree" if min(lk) >= 70 else "disagree"})
    # 경고 없음
    if re.search(r"(경고|문제|이상)\S*\s*(없|없지|없잖|없어)", q) and not re.search(r"\?$", q.strip()):
        out.append({"claim": "경고 없음", "data": f"활성 경고 {len(active_alerts)}건",
                    "verdict": "agree" if not active_alerts else "disagree"})
    return out


EFFICIENT = [
    (r"(하나씩|일일이|전부\s*다)\s*(열어|확인|찾)", "파일을 하나씩 열지 말고 '○○ 찾아줘'로 이름·내용 검색을 먼저 하는 방법"),
    (r"(매일|맨날|항상)\s*(물어|확인|알려)", "매번 묻는 대신 출근 브리핑·능동 알림(설정 > 능동 대화)으로 받는 방법"),
    (r"(지워|삭제)\s*(줘|해)", "삭제는 하지 않는다. 대신 폴더 정리(이동, 되돌리기 가능)를 제안"),
    (r"(외워|기억해).{0,10}(비밀번호|패스워드|카드\s*번호|주민)", "비밀번호·카드번호 같은 정보는 기억하지 않는다고 분명히 말할 것"),
]
OPTIONS = re.compile(r"(\S+)\s*(이랑|랑|하고|과|와|vs|아니면|또는)\s*(\S+)\s*(중에?|중|둘\s*중)?\s*(뭐가|어느\s*(게|쪽)|어떤\s*게)\s*(나|좋|낫)")


def _josa_ro(word: str) -> str:
    """'14회'→'로', '3개월'→'로'… 받침 있으면 '으로' (ㄹ 받침은 '로')"""
    ch = (word or " ")[-1]
    if "가" <= ch <= "힣":
        jong = (ord(ch) - 0xAC00) % 28
        return "로" if jong in (0, 8) else "으로"
    return "로" if ch in "0123456789%" and ch not in "0136" else "으로" if ch in "0136" else "로"


def think(q: str, snap: dict, active_alerts: list, memory, selfm, pick=None, context: str = "") -> Stance:
    st = Stance()
    st.checks = check_claims(q, snap.get("vehicles", []), active_alerts, pick)
    st.disagree = any(c["verdict"] == "disagree" for c in st.checks)
    # 이전 판단 재검토: 최근 '비행 가능' 판단 이후 경고가 생겼는지
    j = selfm.last_judgment(1800) if selfm else None
    if j and j.get("kind") == "assess" and j["verdict"].startswith(("go", "지금 데이터로는 괜찮")) and active_alerts:
        st.revisit = (f"앞서 '{j['q'][:30]}'에 비행 가능하다고 판단했지만 지금은 경고 {len(active_alerts)}건이 있다. "
                      "이전 판단을 먼저 정정하라")
    # 기억과 충돌 (사용자가 자기 정보를 말했는데 기존 기억과 다름) — memory.add 의 supersede 가 처리하되, 대화에서 짚게 함
    m = re.search(r"(내|제)\s*(직책|직함|이름|호칭|담당)\S*\s*(은|는)\s*(.+?)(이야|야|입니다|이에요|예요|라고)", q)
    if m and memory:
        key = {"직책": "role", "직함": "role", "이름": "name", "호칭": "address", "담당": "role"}[m.group(2)]
        old = (memory.profile() or {}).get(key, "")
        if old and m.group(4).strip() not in old:
            st.notes.append(f"사용자가 말한 {m.group(2)}({m.group(4).strip()})이 이전 기억({old.split(':', 1)[-1].strip()})과 다르다. "
                            "바뀐 것인지 짧게 확인하고, 새 정보로 기억을 고쳤다고 말하라")
    # 사용자 정정이 기록과 다른지: "14회가 아니라 16회" → 기억·문서 요약에 14회가 있고 16회는 없으면 근거를 먼저 말함
    m = re.search(r"(\d+(?:\.\d+)?)\s*([가-힣%]{0,3}?)\s*(이|가)?\s*아니(?:라|고)[,\s]*(\d+(?:\.\d+)?)", q)
    if m and memory:
        old, unit, new = m.group(1), m.group(2), m.group(4)
        rows = [r for r in memory.list(limit=400) if r["kind"] in ("doc", "fact", "episode", "summary", "work", "note")]
        cands = [r for r in rows if re.search(rf"(?<!\d){re.escape(old)}\s*{re.escape(unit)}", r["text"])
                 and not re.search(rf"(?<!\d){re.escape(new)}(?!\d)", r["text"])]
        if cands:
            from ..memory import similarity
            r = max(cands, key=lambda x: similarity(x["text"], context + " " + q) + (0.2 if x["kind"] == "doc" else 0))
            src = {"doc": "문서 요약", "fact": "기억", "episode": "지난 대화 기록", "summary": "대화 요약", "work": "업무 기록"}.get(r["kind"], "기록")
            ref = f"({r['ref'].replace(chr(92), '/').split('/')[-1]})" if r.get("ref") else ""
            val = f"{old}{unit}"
            st.conflict = f"제 {src}{ref}에는 {val}{_josa_ro(val)} 되어 있어요."
    st.practice = unsafe_practice(q)
    if st.practice:
        st.notes.append(f"사용자의 생각은 일반적인 안전 운용과 다르다: {st.practice} 동의하지 말고 이유와 함께 반대 의견을 분명히 말하라")
    for pat, sug in EFFICIENT:
        if re.search(pat, q):
            st.suggestion = sug
            break
    if OPTIONS.search(q) or re.search(r"(뭐가|어느\s*게|어떤\s*게)\s*(더\s*)?(나아|좋아|낫|좋을까|나을까)", q):
        st.options = True
        st.notes.append("선택지 비교 질문이다. 판단 기준 1~2개를 세워 비교하고, 이브의 추천을 하나 분명히 말하라. 정보가 부족하면 무엇이 필요한지 말하라")
    if re.search(r"(맞지|맞잖아|그렇지|그치|아니야\?|틀려\?|확실해)\s*\??$", q.strip()) and not st.checks:
        st.notes.append("확인을 구하는 말이다. 근거가 있을 때만 동의하고, 근거가 없거나 틀렸으면 그렇다고 분명히 말하라. 모르면 모른다고")
    return st


# v0.13 데이터와 상관없이 '운용 방식' 자체가 위험한 주장 — 비위를 맞추지 않고 이유와 함께 반대 (이유는 일반 원칙, 수치 단정 없음)
UNSAFE_PRACTICE = [
    (r"배터리\S*\s*.{0,8}(끝까지|바닥까지|다\s*쓰|(?<!\d)0\s*%|방전될\s*때까지|(?<!\d)(1[0-9]|[0-9])\s*%\s*(까지|에서\s*(복귀|착륙))?\s*(는|도)?\s*(괜찮|충분|문제\s*없|돼|되지))", "리튬 배터리는 끝에서 전압이 급하게 떨어져 착륙 전에 힘을 잃을 수 있어요. 여유를 남기고 내리는 게 원칙이에요."),
    (r"(gps|지피에스)\S*\s*(없이|안\s*잡혀도|약해도).{0,12}(자동|임무|미션|복귀)", "위성이 약하면 자동 비행·자동 복귀 위치가 틀어질 수 있어요. 위성이 안정된 뒤에 하시죠."),
    (r"바람\S*\s*(세도|강해도|불어도)\s*.{0,6}(괜찮|상관없|그냥)", "기체 한계를 넘는 바람이면 자세 유지와 복귀에 배터리를 훨씬 많이 써요. 운용 한계부터 보시죠."),
    (r"(프롭|프로펠러)\S*\s*.{0,6}(금\s*간|깨진|이\s*나간|휜).{0,10}(그냥|괜찮|날려|써)", "손상된 프롭은 회전 중에 부러질 수 있어요. 교체하고 띄우시죠."),
    (r"(펌웨어|파라미터)\S*\s*.{0,10}(바꾸고|올리고|업데이트하고)\s*바로\s*(임무|비행|실증)", "바꾼 직후에는 짧은 시험 비행으로 먼저 확인하는 게 안전해요."),
    (r"(점검|체크리스트)\S*\s*.{0,6}(건너뛰|생략|안\s*해도|패스)", "점검을 건너뛰면 사소한 문제가 비행 중에 커져요. 핵심 항목만이라도 보시죠."),
]


def unsafe_practice(q: str) -> str:
    low = (q or "").lower()
    if HYPO.search(q or "") and not re.search(r"(지\s*\?|않아\??|잖아|맞지|그치)", q or ""):
        return ""
    for pat, why in UNSAFE_PRACTICE:
        if re.search(pat, low):
            return why
    return ""


def post_check(ans: str, st: Stance) -> str:
    """동조 방지: 검토 결과가 '다름'인데 답이 동의로 시작하면 정정 문장을 앞에 붙임"""
    if st and st.practice:          # v0.14 운용 기준 주장이면 지금 데이터와의 비교보다 이 판단이 먼저 (실측: E4B 가 얼버무림)
        if AGREE_START.search(ans) or not re.search(r"(반대|권하지\s*않|위험|안\s*돼|하지\s*마|아니에요|좋지\s*않|않는\s*게)", ans):
            body = AGREE_START.sub("", ans).lstrip(" ,.")
            body = "" if re.search(r"(효율적|좋은\s*방법|괜찮)", body) else body     # 동의하는 몸말은 버림
            return f"저는 반대예요. {st.practice} {body}".strip()
        return ans
    if not st or not st.disagree or st.lead() in ans:
        return ans
    body = AGREE_START.sub("", ans).lstrip(" ,.") if AGREE_START.search(ans) else ans
    return f"{st.lead()} {body}".strip()
