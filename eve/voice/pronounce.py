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
}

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


def normalize(text: str) -> str:
    t = text
    for k in sorted(ACRONYMS, key=len, reverse=True):
        t = re.sub(rf"(?<![A-Za-z]){re.escape(k)}(?![A-Za-z])", ACRONYMS[k], t)
    t = t.replace("↔", " 그리고 ").replace("—", ", ").replace("·", ", ")

    # 숫자 + 고유어 단위 (위성 5개 → 다섯 개, 2대 → 두 대)
    def _native(m):
        n, unit = m.group(1), m.group(2)
        if "." in n or "," in n or n.startswith("-") or int(n) >= 100:
            return read_number(n) + " " + unit
        return native(int(n)) + " " + unit
    t = re.sub(rf"(\d+)\s*({'|'.join(NATIVE_COUNTERS)})(?![가-힣])", _native, t)
    # 시각 '14:05' → 십사 시 오 분
    t = re.sub(r"\b(\d{1,2}):(\d{2})\b", lambda m: f"{sino(int(m.group(1)))} 시 {sino(int(m.group(2)))} 분", t)

    # 숫자 + 단위
    for pat, pre, post in UNITS:
        t = re.sub(rf"({_NUM})\s*{re.escape(pat)}(?![A-Za-z/])",
                   lambda m, pre=pre, post=post: f"{pre}{read_number(m.group(1))}{post}", t)
    # 남은 숫자
    t = re.sub(_NUM, lambda m: read_number(m.group(0)), t)
    # 남은 영문 대문자 약어는 알파벳 이름으로 읽기 (예: ABC → 에이비씨)
    t = re.sub(r"\b[A-Z]{2,6}\b", lambda m: "".join(LETTERS.get(c, c) for c in m.group(0)), t)
    return re.sub(r"\s{2,}", " ", t).strip()


LETTERS = dict(zip("ABCDEFGHIJKLMNOPQRSTUVWXYZ",
                   ["에이", "비", "씨", "디", "이", "에프", "지", "에이치", "아이", "제이", "케이", "엘", "엠",
                    "엔", "오", "피", "큐", "알", "에스", "티", "유", "브이", "더블유", "엑스", "와이", "지"]))
