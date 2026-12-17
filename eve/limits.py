"""기체별 운용 한계 (v0.11).

판단 기준값(배터리 경고·위험, 풍속, GPS, 통신, 고도 등)을 기체별로 둘 수 있게 합니다.
- 기본값은 'EVE 기본값(시험용 초기값)'이며 특정 기체의 제조사 기준이 아닙니다.
- 사용자가 기체 설명서·회사 기준 값을 넣으면 그 값과 출처(예: '제조사 설명서', '회사 운용 기준')를 판단 문장에 함께 밝힙니다.
- 이브는 제조사 값을 지어내지 않습니다. 모르는 값은 기본값과 '확인 필요'로 남깁니다.

설정 구조 (settings.json → "limits"):
  {"profiles": {"X500 V2": {"wind_max_ms": 10, "battery_critical_pct": 25, "source": "회사 운용 기준"}},
   "assign": {"1": "X500 V2", "2": "X500 V2"}}
"""
from __future__ import annotations

FIELDS = {
    "battery_low_pct": ("배터리 주의", "%", 30),
    "battery_critical_pct": ("배터리 위험", "%", 20),
    "wind_caution_ms": ("풍속 주의", "m/s", 7),
    "wind_max_ms": ("풍속 운용 한계", "m/s", 10),
    "gps_min_sats": ("최소 위성 수", "개", 8),
    "hdop_max": ("HDOP 상한", "", 2.0),
    "link_min_pct": ("통신 품질 하한", "%", 40),
    "alt_max_m": ("허가 고도", "m", 120),
    "home_max_m": ("이륙 지점 거리", "m", 500),
    "return_reserve_pct": ("복귀 여유 배터리", "%", 30),
    "attitude_max_deg": ("자세각 주의", "°", 30),
}
DEFAULT_SOURCE = "EVE 기본값(시험용 초기값)"


def defaults() -> dict:
    d = {k: v[2] for k, v in FIELDS.items()}
    d["source"] = DEFAULT_SOURCE
    d["profile"] = ""
    return d


class Limits:
    def __init__(self, settings):
        self.settings = settings

    def _cfg(self) -> dict:
        try:
            return self.settings.get("limits") or {}
        except Exception:  # noqa: BLE001
            return {}

    def profiles(self) -> dict:
        return dict(self._cfg().get("profiles") or {})

    def for_vehicle(self, vid=None, name: str = "") -> dict:
        """기체 번호(또는 이름에 든 프로필 이름) → 한계값 + 출처. 프로필에 없는 항목은 기본값(출처 따로 표시)"""
        cfg = self._cfg()
        prof_name = (cfg.get("assign") or {}).get(str(vid)) if vid is not None else None
        if not prof_name and name:
            prof_name = next((p for p in self.profiles() if p.lower() in name.lower()), None)
        d = defaults()
        p = (cfg.get("profiles") or {}).get(prof_name or "", {})
        if p:
            d["profile"] = prof_name
            d["source"] = p.get("source") or "사용자 설정"
            d["_from_profile"] = [k for k in FIELDS if p.get(k) is not None]
            for k in FIELDS:
                if p.get(k) is not None:
                    try:
                        d[k] = float(p[k])
                    except (TypeError, ValueError):
                        pass
        else:
            d["_from_profile"] = []
        return d

    def source_of(self, lim: dict, key: str) -> str:
        if key in lim.get("_from_profile", []):
            return f"{lim['profile']} · {lim['source']}"
        return DEFAULT_SOURCE

    def describe(self, lim: dict, key: str) -> str:
        label, unit, _ = FIELDS[key]
        v = lim[key]
        vs = f"{v:g}{unit}"
        return f"{label} {vs}({self.source_of(lim, key)})"
