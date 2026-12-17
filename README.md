# MOBILITY LAB EVE v0.3

**Embedded Virtual Engineer — Always Watching. Always Ready.**

MOBILITY LAB GCS에 나중에 통합할 독립형 관제 보조 AI입니다. 이번 버전은 GCS와 분리된 독립 프로그램입니다.

> **EVE에는 기체 제어 권한이 없습니다.** 조회·분석·음성 안내·대화만 합니다.
> MAVLink 는 받기만 하고 아무것도 보내지 않으며, 기체 명령용 API도 없습니다 (자동 시험으로 확인).

## 설치·실행

| | Windows 11 | Ubuntu 22.04 / 24.04 |
|---|---|---|
| 설치판 | `MOBILITY-LAB-EVE-v0.2.0-Setup.exe` 실행 → 바탕화면·시작 메뉴 아이콘 생성 | `tar xzf …ubuntu22.04-x86_64.tar.gz` → 폴더 안 `./install.sh` → 메뉴·바탕화면 아이콘 |
| 포터블 | `…-Portable.zip` 압축 풀고 `EVE.exe` (설정·기록은 폴더 안 `userdata`) | 압축 푼 폴더에서 `./EVE` |
| 실행 | **EVE 아이콘 하나** — 엔진·음성·창이 함께 뜨고, 창을 닫으면 모두 종료 | 같음 |

Python 설치, BAT 실행, 명령창이 필요 없습니다. (개발자용 소스 실행은 `scripts/dev/`)

### 처음 한 번: 음성 모델 추가 (Winter 등)
음성 모델(.pth/.index)은 **배포본에 넣지 않습니다** (공개 저장소에서 빌드되므로 LOCAL-ONLY 유지).
EVE 실행 → ⚙ 설정 → **음성** → *모델 추가* 에서 `winter.pth` 와 `winter.index` 를 함께 고르면 끝입니다.
사용자 폴더(`%APPDATA%\MobilityLab\EVE\voices`)에 복사되고, 이후에는 실행할 때마다 자동으로 미리 불러옵니다.

## 화면
- 위쪽 **AUTO / MANUAL / OFF**: 마이크 모드
  - AUTO: 마이크가 항상 켜져 말을 감지 → 자동 답변 → 다시 듣기. 기본은 **"이브야"** 로 불러야 응답, 부른 뒤 20초는 호출어 없이 대화
  - MANUAL: 마이크 버튼(또는 Space)을 **누르고 있는 동안** 듣기
  - OFF: 마이크 완전 정지 (텍스트 대화·경고 음성은 유지)
- 가운데 코어: 대기(파랑)·듣기(초록)·분석(보라)·응답(파랑)·경고(빨강). 파형은 **실제 음성 크기**로 움직임
- 오른쪽: 관제 판단(경고), 시스템 상태(음성 엔진·음색 변환·인식·대화·출력·데이터)
- Esc: 답변 멈추기 · ⚙: 설정 (일반·음성·마이크·AI 엔진·모델 관리·개인정보·시스템) · 🌙: 다크/라이트

## 가상 데이터와 실제 데이터
화면 배지(노랑 SIM / 초록 LIVE), 기체 카드·경고마다 SIM/LIVE 표시, 가상 데이터 답변은 "가상 데이터 기준으로", 가상 경고 음성은 "시험 모드."로 시작.

## v0.3 — 지능·성격·기억
이브가 이름·호칭·선호·업무를 기억하고(로컬), 상황을 분석해 판단하며(필요하면 반대 의견), 묻지 않아도 필요한 말을 먼저 합니다.
조회·관리·제어 권한을 나누고 제어는 잠가 두었습니다. 자세한 범위와 써 볼 말은 [docs/INTELLIGENCE.md](docs/INTELLIGENCE.md).
v0.4 부터 AI 엔진(llama.cpp)이 EVE 안에 들어 있습니다. 첫 실행 때 PC 사양에 맞는 AI 모델을 추천받아 앱 안에서 내려받으면(1~5GB) 인터넷 없이 자유 대화가 됩니다. 외부 AI(Claude·OpenAI)는 설정 > 개인정보에서 외부 전송에 동의해야 쓰입니다. 자세한 내용·권장 사양: docs/AI_ENGINE.md

## v0.11 — 지능·자연스러움·신뢰
10개 로컬 모델을 같은 대화 시나리오로 실제 시험해 표준 추천을 **Gemma 4 E4B**(GPU 가 있으면 **Gemma 4 12B**)로 바꿨습니다.
AI 가 말하고 이브가 검증합니다 — 근거 없는 수치·안전 보증 표현은 걸러지고, 비행 판단·원인 분석은 이브의 계산 그대로입니다.
결정·기술 문제를 말해 두면 날짜·기한과 함께 기억해 다음 날 이어 가고, 기체별 운용 기준(설정 > 기체별 기준)을 출처와 함께 씁니다.
모델 비교는 [docs/MODEL_EVALUATION_v0.11.md](docs/MODEL_EVALUATION_v0.11.md), 검증·미검증 구분은 [docs/VERIFICATION_v0.11.md](docs/VERIFICATION_v0.11.md).

## v0.10 — 대화 완성도·실사용 업무
작은 내장 모델에서도 빠르고 정확하게: 판단·수치·안전 결론은 이브가 계산한 그대로 말하고, AI 는 말하기를 맡습니다.
말로 쓰는 기능: "1시간 동안 조용히 해줘"(방해 금지), "오늘 업무 정리해줘", "어제 하던 거 이어서 하자", "왜 경고 뜬 거야?",
"뭐부터 할까?", "1차 결과랑 2차 결과 비교해줘". 검증·미검증 구분은 [docs/VERIFICATION_v0.10.md](docs/VERIFICATION_v0.10.md),
모델 한계와 권장 PC 구성은 [docs/MODEL_LIMITS.md](docs/MODEL_LIMITS.md).

## v0.9 — 인격·지능 고도화
자기 모델·인격 상태·관계·독립적 판단·경험 기억·자기 성찰·목표를 하나의 인지 흐름으로 연결했습니다. 데이터와 다른 말에는 동의하지 않고, 정정받으면 배우고, AI 엔진이 바뀌어도 같은 이브로 남습니다. 구조와 사용법: [docs/COGNITION.md](docs/COGNITION.md)

## v0.8 — 능동형 업무 수행
PC 상태 인식, 허용 폴더 안의 파일 찾기·문서 요약·초안 저장·폴더 정리(이동만·되돌리기), 등록 프로그램 실행, 할 일·출근 브리핑, 여러 단계 작업을 계획 → 승인 → 실행합니다. 파일 삭제·임의 명령·관리자 권한·기체 제어는 잠겨 있습니다. 사용법: [docs/WORK.md](docs/WORK.md), 권한·보안: [docs/SECURITY.md](docs/SECURITY.md)

## 문서
- [docs/STATUS.md](docs/STATUS.md) — **검증한 것 / 검증하지 못한 것** (먼저 읽어 주세요)
- [docs/VOICE.md](docs/VOICE.md) — 음성 구조, Winter RVC, 발음, 지연
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) · [docs/GCS_INTEGRATION.md](docs/GCS_INTEGRATION.md)
- `config/rules.yaml` — 관제 판단 기준값 (시험용 초기값, 기체별 조정 필요)
