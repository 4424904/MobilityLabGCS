# MOBILITY LAB EVE v0.1

**Embedded Virtual Engineer — Always Watching. Always Ready.**

MOBILITY LAB GCS에 나중에 통합할 독립형 관제 보조 AI입니다.
v0.1은 GCS와 분리된 독립 프로젝트로, 실제로 실행하고 대화할 수 있는 기본 틀입니다.

> **EVE에는 기체 제어 권한이 없습니다.** 조회·분석·음성 안내·대화만 합니다.
> MAVLink 수신 모듈은 메시지를 받기만 하고, 하트비트를 포함해 아무것도 보내지 않습니다.
> 기체 명령용 API도 없습니다 (자동 시험으로 확인).

## 빠른 시작

| | Windows 11 | Ubuntu 22.04 / 24.04 |
|---|---|---|
| 1. 설치 | `scripts\install_windows.bat` | `./scripts/install_ubuntu.sh` |
| 2. 실행 | `scripts\run_windows.bat` | `./scripts/run_ubuntu.sh` |
| 실행 파일 만들기 | `scripts\build_exe_windows.bat` → `dist\EVE\EVE.exe` | `./scripts/build_linux.sh` → `dist/EVE/EVE` |

실행하면 EVE 창(Edge/Chrome 앱 창)이 열립니다. **[시작]**을 누르면 음성 출력과 마이크가 켜집니다.

- 텍스트: 아래 입력창에 입력 → Enter
- 음성: 마이크 버튼 클릭, 또는 **Space 길게 누르기** (떼면 인식), **Esc** = 말 끊기
- 예) "전체 상태 알려줘", "일번 기체 배터리 어때?", "경고 있어?", "강풍 시나리오로 바꿔줘"

### 실행 옵션
```
python -m eve                         # 기본: 시험 모드(가상 데이터)
python -m eve --scenario low_battery  # 시나리오 지정
python -m eve --source mavlink --mavlink-url udpin:0.0.0.0:14551   # 실제 MAVLink 수신 전용
python -m eve --source gcs            # GCS가 JSON으로 데이터를 넣어 주는 방식
python -m eve --no-window             # 창 없이 엔진만 (GCS 패널 연동용)
```

## 가상 데이터와 실제 데이터 구분
- 화면 오른쪽 위 배지: **노란색 `가상 데이터 · 시험 모드`** / **초록색 `실제 데이터 · LIVE`** / 섞이면 **빨간색 경고**
- 기체 카드·경고마다 `SIM` / `LIVE` 표시
- 가상 데이터로 답할 때는 "가상 데이터 기준으로, …", 가상 경고 음성은 "시험 모드. …"로 시작
- 시험 시나리오 변경은 `sim` 모드에서만 가능 (실제 연결 중에는 거부)

## 오프라인 동작
인터넷 없이도: 내장 규칙 대화, 관제 판단, 가상/MAVLink 텔레메트리, 화면이 모두 동작합니다.
음성은 설치한 엔진에 따라 다릅니다 → [docs/VOICE.md](docs/VOICE.md)

## 문서
- [docs/STATUS.md](docs/STATUS.md) — **검증한 것 / 검증하지 못한 것** (먼저 읽어 주세요)
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — 모듈 구조, 확장 방법
- [docs/GCS_INTEGRATION.md](docs/GCS_INTEGRATION.md) — GCS 연동 인터페이스
- [docs/VOICE.md](docs/VOICE.md) — 음성 엔진, 한국어 발음, RVC 음색 변환
- `config/eve.yaml` — 설정, `config/rules.yaml` — 관제 판단 기준값

## 시험
```
pip install -r requirements-dev.txt
python -m pytest -q
```
