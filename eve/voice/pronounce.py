"""한국어 음성 합성 전 발음 정규화.

TTS 엔진이 숫자·영문 약어·단위를 어색하게(외국어처럼) 읽는 문제를 줄이기 위해
합성 '전에' 글자를 한국어 읽는 소리로 바꿔 줍니다. 화면 표시 문구는 바꾸지 않습니다.

예) "1번 기체 배터리 18%, 위성 5개"  →  "일번 기체 배터리 십팔 퍼센트, 위성 다섯 개"
    "풍속 11.5 m/s"                   →  "풍속 초속 십일 점 오 미터"
    "ACACT"                          →  "에이씨에이씨티"
"""
from __future__ import annotations

import re

DIGITS = "영일이삼사오육칠팔구"
NATIVE = {1: "한", 2: "두", 3: "세", 4: "네", 5: "다섯", 6: "여섯", 7: "일곱", 8: "여덟", 9: "아홉",
          10: "열", 20: "스물", 30: "서른", 40: "마흔", 50: "쉰", 60: "예순", 70: "일흔", 80: "여든", 90: "아흔"}

# 고유어 수사로 읽는 단위 (1~99)
NATIVE_COUNTERS = ("개", "대", "명", "시간", "시", "번째", "가지", "곳", "살")

# 사용자가 늘릴 수 있는 약어 사전 (긴 것부터 치환)
ACRONYMS = {
    "MOBILITY LAB": "모빌리티랩", "Mobility Lab": "모빌리티랩",
    "ACACT": "에이씨에이씨티", "MAVLink": "매브링크", "ArduPilot": "아두파일럿",
    "PX4": "피엑스포", "HDOP": "에이치돕", "RTK": "알티케이", "GNSS": "지엔에스에스",
    "GPS": "지피에스", "GCS": "지씨에스", "EVE": "이브", "Eve": "이브", "UAV": "유에이브이",
    "RTL": "알티엘", "LLM": "엘엘엠", "STT": "에스티티", "TTS": "티티에스", "API": "에이피아이",
    "AI": "에이아이", "SIM": "심", "LIVE": "라이브", "RC": "알씨", "FC": "에프씨",
    "SITL": "시틀", "3D": "쓰리디", "2D": "투디", "DGPS": "디지피에스", "Float": "플로트", "Fixed": "픽스드", "QGC": "큐지씨", "TRX": "티알엑스", "OK": "오케이", "ID": "아이디",
    # v0.12 항공·드론 용어
    "EKF": "이케이에프", "IMU": "아이엠유", "ESC": "이에스씨", "RSSI": "알에스에스아이", "LiPo": "리포", "LIPO": "리포",
    "FCC": "에프씨씨", "VTOL": "브이톨", "BVLOS": "비브이로스", "NOTAM": "노탐", "ULog": "유로그", "SBUS": "에스버스",
    "PWM": "피더블유엠", "UART": "유아트", "CAN": "캔", "GNSS": "지엔에스에스", "AGL": "에이지엘", "MSL": "엠에스엘",
    "Gemma": "젬마", "Qwen": "큐웬", "X500": "엑스 오백", "TRX-600": "티알엑스 육백", "RVC": "알브이씨", "Winter": "윈터",
    "OpenVINO": "오픈비노", "NPU": "엔피유", "GPU": "지피유", "CPU": "씨피유", "VRAM": "브이램", "RAM": "램",
}
_PARAM_WORD = {"BAT": "배트", "BATT": "배트", "LOW": "로우", "HIGH": "하이", "VOLT": "볼트", "ACT": "액트", "CRIT": "크리트",
               "THR": "스레시", "ALT": "알트", "EMERGEN": "이머전", "NAV": "내브", "COM": "컴", "MPC": "엠피씨", "MAH": "밀리암페어시",
               "FS": "에프에스", "RTL": "알티엘", "DLL": "디엘엘", "RCL": "알씨엘", "MIN": "민", "MAX": "맥스", "SPD": "스피드"}
_LETTER = {"A": "에이", "B": "비", "C": "씨", "D": "디", "E": "이", "F": "에프", "G": "지", "H": "에이치", "I": "아이",
           "J": "제이", "K": "케이", "L": "엘", "M": "엠", "N": "엔", "O": "오", "P": "피", "Q": "큐", "R": "알", "S": "에스",
           "T": "티", "U": "유", "V": "브이", "W": "더블유", "X": "엑스", "Y": "와이", "Z": "지"}

UNITS = [  # (정규식, 앞말, 뒷말)  숫자 뒤에 붙는 단위
    (r"m/s", "초속 ", " 미터"), (r"km/h", "시속 ", " 킬로미터"),
    (r"km", "", " 킬로미터"), (r"cm", "", " 센티미터"), (r"mm", "", " 밀리미터"), (r"m", "", " 미터"),
    (r"kg", "", " 킬로그램"), (r"g", "", " 그램"), (r"%", "", " 퍼센트"), (r"°C", "", " 도"), (r"°", "", " 도"),
    (r"V", "", " 볼트"), (r"A", "", " 암페어"), (r"mAh", "", " 밀리암페어시"), (r"Hz", "", " 헤르츠"),
    (r"ms", "", " 밀리초"), (r"s", "", " 초"),
]


def sino(n: int) -> str:
    """정수를 한자어 수사로: 325 → 삼백이십오, 10000 → 만, 0 → 영"""
    if n == 0:
        return "영"
    if n < 0:
        return "마이너스 " + sino(-n)
    out = []
    big = ["", "만", "억", "조"]
    i = 0
    while n > 0:
        chunk = n % 10000
        if chunk:
            s = _sino4(chunk)
            if i == 1 and chunk == 1:
                s = ""  # 10000 → '만' (일만 아님)
            out.append(s + big[i])
        n //= 10000
        i += 1
    return "".join(reversed(out))


def _sino4(n: int) -> str:
    s = ""
    for unit, val in (("천", 1000), ("백", 100), ("십", 10)):
        d = n // val
        n %= val
        if d:
            s += ("" if d == 1 else DIGITS[d]) + unit
    if n:
        s += DIGITS[n]
    return s


def native(n: int) -> str:
    """고유어 수사 (관형형): 1→한, 5→다섯, 21→스물한. 100 이상은 한자어."""
    if n <= 0 or n >= 100:
        return sino(n)
    tens, ones = (n // 10) * 10, n % 10
    if n == 20:
        return "스무"
    return (NATIVE.get(tens, "") if tens else "") + (NATIVE.get(ones, "") if ones else "")


def read_number(s: str) -> str:
    s = s.replace(",", "")
    neg = s.startswith("-")
    if neg:
        s = s[1:]
    if "." in s:
        a, b = s.split(".", 1)
        r = sino(int(a or 0)) + " 점 " + "".join(DIGITS[int(c)] for c in b)
    else:
        r = sino(int(s))
    return ("마이너스 " if neg else "") + r


_NUM = r"-?\d{1,3}(?:,\d{3})+(?:\.\d+)?|-?\d+(?:\.\d+)?"


ORDINAL = ["", "첫째", "둘째", "셋째", "넷째", "다섯째", "여섯째", "일곱째", "여덟째", "아홉째", "열째"]
_RANGE_UNITS = "|".join(re.escape(u) for u in sorted(
    list(NATIVE_COUNTERS) + ["분", "초", "일", "월", "년", "도", "번", "회", "배", "층"] + [u[0] for u in UNITS], key=len, reverse=True))
_EMOJI = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F]")


def speech_text(text: str) -> str:
    """말하기용 문장 정리 (화면 표시는 그대로): 목록 기호·괄호·화살표·이모지 등을 소리 내 읽기 좋게"""
    lines = []
    for ln in text.splitlines():
        ln = ln.strip()
        if not ln:
            continue
        m = re.match(r"^(\d{1,2})[.)]\s+(.*)$", ln)            # "1. 내용" → "첫째, 내용"
        if m and 0 < int(m.group(1)) < len(ORDINAL):
            ln = f"{ORDINAL[int(m.group(1))]}, {m.group(2)}"
            if not re.search(r"[.!?…]$", ln):
                ln += "."                                     # 단계 사이 쉼
        ln = re.sub(r"^[-•*·▶▷]\s+", "", ln)                     # 글머리 기호
        if re.search(r"[.!?:]\s+\d[.)]\s", ln) and not re.search(r"[.!?…]$", ln):
            ln += "."
        lines.append(ln)
    t = " ".join(lines)
    # v0.16 문장 중간에 붙은 번호("…요. 1. 기체 확정") — 단계 계획 답
    t = re.sub(r"(?:(?<=[.!?:])|^)\s*(\d)[.)]\s+(?=[가-힣A-Za-z])",
               lambda m: f" {ORDINAL[int(m.group(1))]}, " if 0 < int(m.group(1)) < len(ORDINAL) else m.group(0), t).strip()
    t = _EMOJI.sub("", t)
    t = re.sub(r"[*#`_>|]+", "", t)
    t = re.sub(r"\s*(→|⇒|->)\s*", ", ", t)
    t = re.sub(r"(?<=[가-힣])\s*/\s*(?=[가-힣])", " 또는 ", t)
    t = re.sub(r"(?<![A-Za-z])([A-Z])\s*/\s*([A-Z])(?![A-Za-z])", r"\1 또는 \2", t)
    t = re.sub(r"\s*&\s*", " 그리고 ", t)
    t = re.sub(r"\s*\(([^()]{1,40})\)", r", \1,", t)          # 괄호 안 내용은 쉼표로 감싸 읽음
    t = re.sub(r"[\[\]{}「」『』“”\"']", "", t)
    t = re.sub(r"(\.{3,}|…)", ", ", t)
    t = re.sub(r"(?<=[가-힣])\s*:\s+", ", ", t)                 # "요약: 내용" → "요약, 내용"
    t = re.sub(r"~+(?=\s|$|[.!?])", "", t)                       # 말끝 물결표
    t = re.sub(r"\s*,\s*([,.!?])", r"\1", t)
    t = re.sub(r",\s*,", ",", t)
    return re.sub(r"\s{2,}", " ", t).strip(" ,")


def normalize(text: str) -> str:
    t = text
    # 날짜 2026-12-16 → 2026년 12월 16일
    t = re.sub(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b", lambda m: f"{m.group(1)}년 {int(m.group(2))}월 {int(m.group(3))}일", t)
    # 범위 2~4시간 → 2시간에서 4시간, 20~30% → 20%에서 30%
    t = re.sub(rf"(\d+(?:\.\d+)?)\s*[~∼]\s*(\d+(?:\.\d+)?)\s*({_RANGE_UNITS})",
               lambda m: f"{m.group(1)}{m.group(3)}에서 {m.group(2)}{m.group(3)}", t)
    t = re.sub(r"(\d+(?:\.\d+)?)\s*[~∼]\s*(\d+(?:\.\d+)?)", r"\1에서 \2", t)
    # v0.12 날짜 '12/22(화)' → 12월 22일 화요일
    t = re.sub(r"(?<![\d/])(\d{1,2})/(\d{1,2})\s*\(([월화수목금토일])\)", lambda m: f"{int(m.group(1))}월 {int(m.group(2))}일 {m.group(3)}요일", t)
    t = t.replace("요일예요", "요일이에요")
    t = re.sub(r"(?<![\d/.])(\d{1,2})/(\d{1,2})(?![\d/])(?=\s*(에|까지|부터|\b))", lambda m: f"{int(m.group(1))}월 {int(m.group(2))}일", t)
    # 파라미터 이름 BAT_LOW_THR → 비에이티 엘오더블유 티에이치알 (밑줄은 띄어 읽기)
    t = re.sub(r"(?<![A-Za-z0-9_])[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+(?![A-Za-z0-9_])",
               lambda m: " ".join(_PARAM_WORD.get(w, w) for w in m.group(0).split("_")), t)
    for k in sorted(ACRONYMS, key=len, reverse=True):
        t = re.sub(rf"(?<![A-Za-z]){re.escape(k)}(?![A-Za-z])", ACRONYMS[k], t)
    t = re.sub(r"(?<![A-Za-z])([A-Z]{2,5})(?![A-Za-z])", lambda m: "".join(_LETTER[c] for c in m.group(1)), t)   # 모르는 약어는 철자로
    t = t.replace("↔", " 그리고 ").replace("—", ", ").replace("·", ", ")

    # 시각 '14:05' → 열네 시 오 분 (시는 고유어, 분은 한자어, 0분은 생략)
    t = re.sub(r"(?<!\d)(\d{1,2}):(\d{2})(?!\d)",
               lambda m: f"{native(int(m.group(1))) if int(m.group(1)) else '영'} 시" +
                         (f" {sino(int(m.group(2)))} 분" if int(m.group(2)) else ""), t)

    # 숫자 + 고유어 단위 (위성 5개 → 다섯 개, 2대 → 두 대)
    def _native(m):
        n, unit = m.group(1), m.group(2)
        if "." in n or "," in n or n.startswith("-") or int(n) >= 100:
            return read_number(n) + " " + unit
        return native(int(n)) + " " + unit
    t = re.sub(rf"(\d+)\s*({'|'.join(NATIVE_COUNTERS)})(?!월|국|학|점|각|대|명사|수)", _native, t)
    # 숫자 + 단위
    for pat, pre, post in UNITS:
        t = re.sub(rf"({_NUM})\s*{re.escape(pat)}(?![A-Za-z/])",
                   lambda m, pre=pre, post=post: f"{pre}{read_number(m.group(1))}{post}", t)
    # 남은 숫자
    t = re.sub(_NUM, lambda m: read_number(m.group(0)), t)
    # 남은 영문 대문자 약어는 알파벳 이름으로 읽기 (예: ABC → 에이비씨)
    t = re.sub(r"(?<![A-Za-z])[A-Z]{1,6}(?![A-Za-z])", lambda m: "".join(LETTERS.get(c, c) for c in m.group(0)), t)
    return re.sub(r"\s{2,}", " ", t).strip()


LETTERS = dict(zip("ABCDEFGHIJKLMNOPQRSTUVWXYZ",
                   ["에이", "비", "씨", "디", "이", "에프", "지", "에이치", "아이", "제이", "케이", "엘", "엠",
                    "엔", "오", "피", "큐", "알", "에스", "티", "유", "브이", "더블유", "엑스", "와이", "지"]))


_CUT = re.compile(r"(,\s+|(?:고|며|서|는데|지만|으면|니까|으나|거나|도록)\s+)")


# v0.14 감탄사·머뭇거림 — 문장 앞의 짧은 소리를 따로 떼어 그 뒤에 사람 같은 틈을 둠
HESITATE = re.compile(r"^(음+|흠+|글쎄요|그러게요|그게요|저기요|어디\s*보자|잠깐만요)\s*[,.…]*\s+")
SURPRISE = re.compile(r"^(어|오|앗|아|어라|오호|와|헉|어머|아하|에이|이런)\s*[,.…!?~]+\s+")


def interjection(sentence: str) -> tuple[str, str, str]:
    """('hesitate'|'surprise'|'', 감탄사, 나머지)"""
    s = sentence.strip()
    for kind, pat in (("hesitate", HESITATE), ("surprise", SURPRISE)):
        m = pat.match(s)
        if m and len(s) - m.end() >= 4:
            return kind, m.group(0).strip(), s[m.end():].strip()
    return "", "", s


def speech_chunks(sentence: str, max_chars: int = 32) -> list[str]:
    """긴 문장을 말하기 단위(약 5초 이하)로 나눔 — 쉼표·연결 어미에서만 자름.
    짧은 단위로 나누면 첫 소리가 빨리 나오고 음색 변환도 빠르며 메모리도 적게 씀
    v0.14: 문장 앞 감탄사·머뭇거림("음,", "어?")은 따로 떼어 그 뒤에 틈을 둠"""
    kind, head, rest = interjection(sentence)
    if kind:
        return [head] + speech_chunks(rest, max_chars)
    s = sentence.strip()
    if len(s) <= max_chars:
        return [s] if s else []
    best = None
    for m in _CUT.finditer(s):
        cut = m.end()
        left, right = s[:cut].strip(), s[cut:].strip()
        if len(left) < 10 or len(right) < 8:
            continue
        score = abs(len(left) - len(s) / 2)
        if best is None or score < best[0]:
            best = (score, cut)
    if best is None:
        return [s]
    return speech_chunks(s[:best[1]], max_chars) + speech_chunks(s[best[1]:], max_chars)


def first_chunks(sentence: str, max_chars: int = 32, first_max: int = 16) -> list[str]:
    """v0.15 답의 첫 문장: 첫 조각만 더 짧게(쉼표·연결 어미 기준) 잘라 첫 소리를 빨리 냄.
    억지로 자르지 않음 — 자연스러운 끊는 자리가 없으면 원래 단위 그대로"""
    out = speech_chunks(sentence, max_chars)
    if not out or len(out[0]) <= first_max:
        return out
    head = speech_chunks(out[0], first_max)
    return head + out[1:]


def pause_after(text: str, last_in_sentence: bool, rng=None) -> float:
    """말 사이 쉼(초) — 사람처럼 문장 끝·질문·쉼표에 따라 다르게, 약간의 변화"""
    import random
    r = (rng or random).uniform(-0.04, 0.05)
    t = text.rstrip()
    kind, head, rest = interjection(t + " 0000")      # 감탄사만 있는 조각인가
    if kind and rest == "0000":
        return (0.32 if kind == "hesitate" else 0.16) + r / 2   # 머뭇거림은 길게, 놀람은 짧게 끊기
    if not last_in_sentence:
        return max(0.05, 0.1 + r / 2)          # 문장 안 쉼표 단위: 짧은 숨
    if t.endswith("?"):
        return 0.36 + r
    if t.endswith("!"):
        return 0.28 + r
    if len(t) < 12:
        return 0.2 + r                         # 짧은 맞장구·대답 뒤는 짧게
    return 0.26 + r


# v0.13 강조·박자 ------------------------------------------------------------
EMPHASIS = re.compile(r"(권하지\s*않|하지\s*마세요|멈추(시죠|세요)|위험|당장|반드시|절대|지금\s*바로|복귀하(시죠|세요)|저는\s*반대)")


def rate_for_chunk(chunk: str, base: int) -> int:
    """v0.14 조각별 말 속도 보정: 머뭇거림은 조금 느리게, 놀람은 조금 빠르게 (피치는 그대로 — Winter 음색 유지)"""
    kind, head, rest = interjection(chunk.strip() + " 0000")
    if kind and rest == "0000":
        return base - 6 if kind == "hesitate" else base + 4
    return base


def beat_before_next(register: str, sent: str, last_in_sentence: bool, n_said: int) -> float:
    """사람의 말 박자: 농담은 받아치기 전 짧은 '틈'(두 번째 문장 앞), 설명은 문단처럼 조금 더, 급하면 줄임 (초, 더할 값)"""
    if not last_in_sentence:
        return 0.0
    if register == "playful" and n_said == 0 and len(sent) < 30:
        return 0.12            # 첫 마디 뒤 아주 짧은 틈 → 다음 말(펀치라인)이 살아남
    if register == "explain" and len(sent) > 30:
        return 0.08
    if register == "urgent":
        return -0.08
    return 0.0
