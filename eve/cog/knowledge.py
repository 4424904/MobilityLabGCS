"""내장 기술 지식 (v0.10) — 무인기 운용·정비의 일반적인 기준을 짧은 문장으로.

작은 내장 모델은 기술 질문에서 틀린 수치를 지어내기 쉽습니다(예: 'LiPo 는 완충 보관'). 그래서 자주 묻는 운용·정비 지식은
여기 적힌 일반적 기준을 근거로 주고, 모델은 그 근거만으로 말하게 합니다.
- 일반적 기준이며 기체·제조사 설명서와 현장 규정이 우선 — 답에도 그렇게 밝힘
- 법·규정은 바뀔 수 있어 '어디서 확인하는지'만 적음
- 사용자가 알려 준 회사 기준(배운 점·기억)이 있으면 그것이 우선
"""
from __future__ import annotations

import re

from ..memory import grams

KB = [
    ("lipo 보관 배터리 장기 보관 전압 완충 스토리지",
     "LiPo 배터리를 며칠 이상 보관할 때는 셀당 약 3.8V(보관 전압, 대략 40~60%)로 맞춰 두는 것이 일반적이에요. 완충이나 완전 방전 상태로 오래 두면 수명이 줄고 부풀 수 있어요. 충전기의 보관(Storage) 모드를 쓰세요."),
    ("lipo 셀 전압 완충 공칭 최저 방전 배터리 몇 볼트",
     "LiPo 셀 전압 기준: 완충 4.2V(LiHV 는 4.35V), 공칭 3.7V예요. 비행 중 부하 상태에서 셀당 약 3.5V 아래로 내려가면 착륙을 권하고, 3.0V 이하로 과방전되면 셀이 손상될 수 있어요."),
    ("배터리 온도 겨울 저온 추위 예열 과열",
     "저온(대략 10°C 이하)에서는 배터리 용량과 순간 출력이 떨어져 전압이 급락할 수 있어 이륙 전 예열을 권해요. 사용 중 표면이 60°C 가까이 뜨거우면 식힌 뒤 점검하세요."),
    ("배터리 부풀 스웰링 화재 보관 lipo 백",
     "부풀어 오른 LiPo 는 사용하지 않고 폐기 절차를 따르세요. 보관·충전은 불연 용기나 LiPo 안전 가방에서, 사람이 있는 곳에서 하세요."),
    ("복귀 여유 배터리 몇 퍼센트 돌아올 rtl 남기고",
     "복귀는 '복귀·착륙에 필요한 배터리 + 여유분'이 남았을 때 시작하는 것이 기본이에요. 흔히 20~30% 여유를 두며, 거리·바람·기체 특성에 따라 회사 기준을 따르세요."),
    ("hdop 위성 수 gps 정밀도 이륙 전 기준",
     "HDOP 는 낮을수록 위치 정밀도가 좋다(1 이하 우수, 2 이상이면 저하예요). 이륙 전 3D 고정, 위성 10개 이상, HDOP 1.5 이하 정도를 흔히 기준으로 삼되 기체 설정을 확인하세요."),
    ("컴퍼스 나침반 간섭 보정 자기장 철 구조물",
     "컴퍼스는 철 구조물·차량·고압선·전원선 근처에서 간섭을 받아요. 그런 곳에서 이륙하지 않고, 운용 장소가 크게 바뀌거나 경고가 뜨면 보정하세요."),
    ("바람 풍속 몇 미터 운용 한계 돌풍",
     "소형 멀티콥터는 보통 지속 풍속 약 8~10m/s 이상에서 운용이 어려워져요. 정확한 한계는 제조사 사양을 따르고, 상공은 지상보다 바람이 강하며 돌풍을 함께 고려하세요."),
    ("프로펠러 진동 금 깨짐 밸런스 교체",
     "프로펠러에 금·깨짐·변형이 있으면 교체하세요. 프로펠러 불균형과 모터 마운트 풀림은 진동의 흔한 원인이며, 진동은 자세·위치 추정(EKF) 오류로 이어질 수 있어요."),
    ("진동 로그 ulog imu ekf 분석 px4 flight review",
     "PX4 비행 로그(.ulg)는 Flight Review 등으로 열어서 가속도계 진동, 자세 추종, 배터리 전압, EKF 상태를 확인해요. 진동이 크면 프로펠러·모터 마운트·FC 방진부터 점검하세요."),
    ("ekf 오류 원인 위치 추정 이상",
     "EKF(자세·위치 추정) 오류의 흔한 원인은 GPS 품질 저하·글리치, 컴퍼스 간섭, 과도한 진동, 기압계 교란(프로펠러 바람)이에요. 로그에서 어느 센서가 먼저 튀었는지 확인하세요."),
    ("px4 저배터리 파라미터 bat_low_thr com_low_bat_act 페일세이프",
     "PX4 배터리 페일세이프는 BAT_LOW_THR(경고), BAT_CRIT_THR(위험), BAT_EMERGEN_THR(비상) 단계와 COM_LOW_BAT_ACT(복귀·착륙 등 동작)로 설정해요. 값은 기체·배터리에 맞게 정하세요."),
    ("px4 통신 두절 데이터링크 rc 손실 nav_dll_act nav_rcl_act 페일세이프",
     "PX4 에서 데이터링크 손실 동작은 NAV_DLL_ACT, 조종기(RC) 신호 손실 동작은 NAV_RCL_ACT 로 정해요. 시험 전에 두 페일세이프가 의도한 동작(복귀·착륙)인지 확인하세요."),
    ("ardupilot 배터리 페일세이프 batt_low_volt batt_fs_low_act",
     "ArduPilot 배터리 페일세이프는 BATT_LOW_VOLT·BATT_CRT_VOLT(전압 기준)와 BATT_FS_LOW_ACT·BATT_FS_CRT_ACT(동작)로 설정해요."),
    ("rtl 복귀 고도 rtl_return_alt rtl_alt 장애물",
     "자동 복귀 고도는 PX4 RTL_RETURN_ALT, ArduPilot RTL_ALT 로 정하고 주변 장애물·나무보다 충분히 높게 두세요."),
    ("비행 로그 파일 종류 ulg bin tlog",
     "PX4 는 기체에 .ulg 로그를, ArduPilot 은 기체에 .bin(데이터플래시) 로그를 남기고, GCS 는 .tlog(텔레메트리 로그)를 남겨요. 기체 로그가 더 자세해요."),
    ("텔레메트리 통신 끊김 끊기는 끊겨 원인 케이블 커넥터 전원 간섭 주파수 채널 확인 현장 rssi 노이즈",
     "텔레메트리가 가끔 끊길 때 흔한 원인은 안테나·케이블·커넥터 접촉 불량, 모듈 전원 불안정, 같은 대역 장비의 간섭, 거리와 가림이에요. "
     "현장에서는 지상국의 RSSI·노이즈 값을 기록해 두고, 주변 장비를 끄거나 채널을 바꿨을 때 끊김이 달라지는지 비교하면 간섭인지 가늠할 수 있어요."),
    ("통신 링크 품질 안테나 거리 간섭 와이파이",
     "통신 품질은 안테나 방향(편파 정렬)·가림·거리·주변 2.4GHz 혼잡에 영향을 받아요. 지상 안테나를 높이고 방향을 맞추고, 기체 고도를 올리면 나아지는 경우가 많아요."),
    ("비행 승인 공역 드론원스톱 허가 비행금지구역 관제권",
     "국내 비행은 공역(관제권·비행금지·제한구역)과 촬영 허가 필요 여부를 '드론원스톱 민원서비스'에서 확인하고 승인을 받으세요. 규정은 바뀔 수 있으니 매번 최신 기준을 확인하세요."),
    ("야간 비행 가시권 밖 특별비행승인",
     "국내에서 야간 비행이나 육안 가시권 밖 비행은 특별비행승인 대상이에요. 세부 요건은 최신 규정을 확인하세요."),
    ("모터 esc 과열 전류 불균형 점검",
     "특정 모터만 뜨겁거나 출력(PWM)이 계속 높으면 그 모터·ESC·프로펠러·무게중심을 점검하세요. 로그에서 모터 출력이 한계에 붙어 있으면 추력 여유가 부족하다는 뜻이에요."),
]

_IDX = [(grams(k + " " + t[:40]), k, t) for k, t in KB]


def lookup(q: str, k: int = 2, min_score: float = 0.12) -> list[str]:
    qg = grams(q.lower())
    if not qg:
        return []
    scored = []
    for g, key, text in _IDX:
        inter = len(qg & g)
        if not inter:
            continue
        s = inter / (len(qg) ** 0.5 * len(g) ** 0.5)
        if s >= min_score:
            scored.append((s, text))
    scored.sort(key=lambda x: -x[0])
    ql = q.lower()
    # v0.11: 펌웨어를 짚어 물으면 다른 펌웨어 항목은 빼기 ("ArduPilot 파라미터 뭐였지?"에 PX4 를 섞지 않음)
    if re.search(r"(ardupilot|아두파일럿|아르두)", ql) and not re.search(r"px4", ql):
        scored = [x for x in scored if "ArduPilot" in x[1] or "PX4" not in x[1]]
    elif re.search(r"(px4|피엑스포)", ql) and not re.search(r"(ardupilot|아두파일럿)", ql):
        scored = [x for x in scored if "PX4" in x[1] or "ArduPilot" not in x[1]]
    if scored:
        top = scored[0][0]
        scored = [x for x in scored if x[0] >= 0.6 * top]       # 1등보다 한참 약한 항목은 섞지 않음
    return [t for _, t in scored[:k]]


# v0.17 사용자가 틀린 기준을 '~잖아·~맞지?'로 확인받으려 할 때 — 내장 지식과 부딪히는지 (처음 보는 문장 시험:
# "LiPo는 완충해서 보관하는 게 제일 좋잖아" 에 기준 문장만 읽어 주고 '아니다'라고 말하지 않음)
ASSERT = re.compile(r"(잖아|잖아요|맞지|맞죠|거지\??$|그렇지\??$|아니야\??$|아냐\??$|지\?$|(쓰|하|되|좋|낫|가)지\s*[.!~]*$|게\s*(제일\s*)?(좋|낫|맞)|해야\s*(돼|하|지)|라며|라던데|라고\s*하던데)")
NEG_CUE = re.compile(r"(줄|짧아|위험|손상|망가|나빠|부풀|않|안\s|금지|피하|피해|하지\s*마|말아야|아니|떨어|열화|발화|불량)")
_STOP = {"보관", "하는", "게", "제일", "좋잖아", "배터리", "그거", "이거", "때는", "할", "때", "것", "거"}


SYN = [(r"(꽉\s*채\S*|가득\s*채\S*|풀\s*충전\S*|풀충\S*|100\s*%\S*|만충\S*|완전\s*충전\S*)", "완충 "),
       (r"(0\s*%\S*|바닥까지|다\s*쓰고|끝까지\s*쓰\S*|완전히\s*방전\S*|방전시켜\S*)", "완전 방전 "),
       (r"(빵빵|불룩|부풀)", "부풀"), (r"(리포)", "LiPo")]


def _norm_claim(q: str) -> str:
    for pat, rep in SYN:
        q = re.sub(pat, rep, q)
    return q


def claim_conflict(q: str, kb: list[str]) -> str | None:
    """사용자가 확인을 구하는 주장(q)의 핵심어가 내장 지식에서 '하면 안 되는 것' 쪽 문장에 나오면 그 문장을 돌려줌. 확실치 않으면 None"""
    if not kb or not ASSERT.search(q):
        return None
    # v0.17 하한 주장: 'LiPo 셀 3.0V까지 써도 괜찮잖아' ↔ 기준 '3.5V 아래로 내려가면 착륙 / 3.0V 이하면 손상' (세트 H3 실측)
    for n, unit in re.findall(r"(\d+(?:\.\d+)?)\s*(V|볼트|%)\s*까지", q):
        u = "V" if unit in ("V", "볼트") else "%"
        for para in kb:
            for sent in re.split(r"(?<=[.!?요])\s+", para):
                for m in re.finditer(r"(\d+(?:\.\d+)?)\s*" + re.escape(u) + r"\s*(아래|이하|미만)", sent):
                    if float(n) <= float(m.group(1)):
                        return sent.strip()
    # v0.17 숫자 주장: '위성 4개면 충분' ↔ 기준 '위성 10개 이상' — 같은 단위의 최소 기준보다 작으면 이견 (세트 H2 실측)
    for n, unit in re.findall(r"(\d+(?:\.\d+)?)\s*(개|%|V|볼트|m/s|미터|초|분)", q):
        for para in kb:
            for sent in re.split(r"(?<=[.!?요])\s+", para):
                for m in re.finditer(r"(\d+(?:\.\d+)?)\s*" + re.escape(unit) + r"\s*(이상|넘게|부터)", sent):
                    if float(n) < float(m.group(1)):
                        return sent.strip()
    q = _norm_claim(q)
    words = [w for w in re.findall(r"[가-힣A-Za-z0-9]{2,}", q) if w not in _STOP]
    stems = {re.sub(r"(해서|하고|하면|으로|에서|에는|해야|이야|이에요|은|는|이|가|을|를|도|만)$", "", w) for w in words}
    stems = {w for w in stems if len(w) >= 2}
    common = {"LiPo", "lipo", "리포", "배터리", "셀", "보관", "수명", "사용", "기체", "비행"}
    specific = {w for w in stems if w not in common}
    for para in kb:
        for sent in re.split(r"(?<=[.!?요])\s+", para):
            hits = [w for w in (specific or stems) if w in sent]   # 흔한 말(LiPo·배터리)만 겹치는 문장은 근거로 쓰지 않음
            if not hits:
                continue
            for h in hits:
                i = sent.find(h)
                if NEG_CUE.search(sent[i:i + 40]):
                    return sent.strip()
    return None
