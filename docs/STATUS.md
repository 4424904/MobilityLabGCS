# EVE 검증 현황

v0.16.0 검증 내용은 [VERIFICATION_v0.16.md](VERIFICATION_v0.16.md), 비교는 [PERFORMANCE_v0.15_vs_v0.16.md](PERFORMANCE_v0.15_vs_v0.16.md), 대화 원문은 [DIALOG_LOG_v0.16.txt](DIALOG_LOG_v0.16.txt).
v0.15.0 검증 내용은 [VERIFICATION_v0.15.md](VERIFICATION_v0.15.md), 성능 비교는 [PERFORMANCE_v0.14_vs_v0.15.md](PERFORMANCE_v0.14_vs_v0.15.md), 실제 대화 원문은 [DIALOG_LOG_v0.15.txt](DIALOG_LOG_v0.15.txt).
v0.14.0 검증 내용은 [VERIFICATION_v0.14.md](VERIFICATION_v0.14.md), 실제 대화 원문은 [DIALOG_LOG_v0.14.txt](DIALOG_LOG_v0.14.txt).
v0.13.0 검증 내용은 [VERIFICATION_v0.13.md](VERIFICATION_v0.13.md), 실제 대화 원문은 [DIALOG_LOG_v0.13.txt](DIALOG_LOG_v0.13.txt).
v0.12.0 검증 내용·응답 속도 측정은 [VERIFICATION_v0.12.md](VERIFICATION_v0.12.md), 실제 대화 원문은 [DIALOG_LOG_v0.12.txt](DIALOG_LOG_v0.12.txt).
v0.11.0 검증 내용은 [VERIFICATION_v0.11.md](VERIFICATION_v0.11.md), 모델 비교 시험은 [MODEL_EVALUATION_v0.11.md](MODEL_EVALUATION_v0.11.md).
v0.10.0 검증 내용은 [VERIFICATION_v0.10.md](VERIFICATION_v0.10.md), 모델 한계·권장 구성은 [MODEL_LIMITS.md](MODEL_LIMITS.md), 실제 대화 기록은 [DIALOG_LOG_v0.10.txt](DIALOG_LOG_v0.10.txt).
v0.9.0 검증 내용은 [VERIFICATION_v0.9.md](VERIFICATION_v0.9.md), v0.8.0 은 [VERIFICATION_v0.8.md](VERIFICATION_v0.8.md) 를 보세요.

## v0.4.0 (2026-12-16)

v0.4 내장 AI·외부 AI 연결·음성 처리 검증 내용은 [AI_ENGINE.md](AI_ENGINE.md) 의 '구현 / 검증 / 미구현'을 보세요.

## v0.3 이전 검증 내용

## v0.3 검증함 (개발 환경, 자동 시험 39개 + 실행 확인)
| 항목 | 결과 |
|---|---|
| 기억: 이름·호칭·선호·사실 저장, 재조회, 음성 승인으로 삭제, 리마인더 등록 | 통과 |
| 기억 검색: 관련 기억만 상위로 ("시험장 언제 예약" → 예약 기억) | 통과 |
| 성격: 같은 인사도 6번 중 2가지 이상 다른 표현 | 통과 |
| 판단: 배터리 위험 시 "권하지 않습니다", 정상 시 "괜찮아 보여요" | 통과 |
| 상황 분석: 배터리 소모율·20% 도달 예측 계산 | 통과 |
| 제어 요청 거절 + 권한 기록(차단), 잠긴 권한 변경 불가 | 통과 |
| AI 경로: 가짜 OpenAI 호환 서버로 — 관련 기억·정체성이 프롬프트에 들어가고 [[기억]]·[[알림]] 처리 | 통과 |
| 실행 중 엔진에서 대화 흐름(인사·기억·판단·비교·시스템·알림·거절), 능동 배터리 예측 발화, 화면 | 확인 |

## v0.3 검증하지 못함
- **실제 AI 엔진(Ollama·OpenAI·Claude)과의 대화 품질** — 이 환경에서 연결 불가. 가짜 서버로 흐름만 확인
- Windows 자격 증명 관리자에 API 키 저장 (Windows 빌드에서 동작 확인 필요)
- 실제 마이크에서 말 끝 판단·맞장구 체감, 실제 스피커 음질
- 장시간·여러 날 사용 시 기억 정리 품질


시험 환경: (1) 개발 환경 Ubuntu 24.04 컨테이너, 2코어 CPU, GPU·스피커·마이크 없음 (2) GitHub Actions: Windows Server 2022, Ubuntu 22.04 (오디오 장치 없음).
**실제 Windows 11 PC, 실제 스피커·마이크, 실제 기체·GCS 로는 시험하지 못했습니다.**

## 검증함
| 항목 | 방법 | 결과 |
|---|---|---|
| Winter RVC 실제 변환 | EVE 의 RVC 작업자로 SunHi 기본음성 10문장 → Winter 변환 (2가지 설정) | 성공, WAV 첨부 (LOCAL-ONLY) |
| 변환 후 발음 | 오프라인 Whisper 로 다시 받아쓰기, 기본음성과 비교 | 기본음성과 비슷한 수준. "상황을→사망을" 1건 문제 (VOICE.md) |
| RVC 사전 로딩·캐시·경고 경로 | 엔진에서 모델 미리 로딩(약 8~10초), 같은 문장 재요청 시 캐시 0초, 새 경고는 RVC 없이 즉시 | 확인 |
| RVC 작업자 장애 분리 | 통신 깨짐 방지(라이브러리 출력 분리), 시간 초과 시 재시작, 실패 시 기본 음성 대체 | 코드 경로 시험 |
| 오프라인 음성 인식 | Whisper small 내장 모델로 한국어 문장 인식 (예: "일번 기체, 자동 회피 시작") | 확인 (빌드판에서도) |
| 능동 안내 | '비행 전 과정' 가상 시나리오: 연결 → 비행 준비 완료 → 시동 → 모드 변경(이륙·위치 유지·임무·복귀·착륙) → 비행 종료 브리핑 | 확인, 중복 없음 |
| 호출어·문장 분할·설정 저장 | 자동 시험 | 통과 |
| 기존 기능 | v0.1 자동 시험 전체(관제 판단 6종, 제어 요청 거절, MAVLink 수신 전용, GCS 입력, 명령 API 부재) | 통과 (총 33개) |
| Ubuntu 22.04 빌드판 | Actions 에서 빌드 → 실행 → 상태·Edge 음성 합성(13회)·Whisper 인식·대화·제어 거절·RVC 작업자 자체 점검(torch·hubert·rmvpe 로딩) | 통과 |
| Windows 빌드판 | Actions 에서 빌드 → 같은 자동 점검 → 설치 파일·포터블 생성 | 결과는 릴리스의 smoke-windows.json |
| 화면 | 다크·라이트, 설정 화면, 마이크 모드 전환, 상태별 색 | 스크린샷 확인 |

## 검증하지 못함
| 항목 | 이유 / 확인 방법 |
|---|---|
| **스피커로 듣는 실제 음질** | 이 환경엔 스피커가 없음. 시험 WAV 와 설치판에서 직접 들어 보셔야 합니다 |
| **실제 마이크 대화 (AUTO 감지·호출어·끼어들기·소음 필터·자기 목소리 차단)** | 마이크 없음. 코드·자동 시험만. 실제 PC에서 감도 조정이 필요할 수 있음 |
| 엔진 직접 재생·장치 선택 | 오디오 장치가 없어 '창 재생' 대체 경로로만 시험 |
| Windows 11 실제 설치·바탕화면 아이콘·WebView2 창 | Actions 는 Windows Server 로, 창을 띄워 보지는 못함 |
| Windows 오프라인 음성(Heami) + RVC | Actions 러너에 한국어 음성이 없음 |
| GPU 처리 | GPU 없음. CUDA 판 torch 는 포함하지 않음(설치 크기) → 현재 빌드는 **CPU 전용**. GPU 사용은 다음 단계 |
| 실제 기체 / GCS / EKF 메시지 | 가상 데이터와 가짜 MAVLink 로만 확인 |
| 장시간 실행 메모리 | 수십 분 실행만. 장시간(수 시간) 시험 필요 |
| Ubuntu Qt 창 | 빌드에는 포함, 창 표시는 미확인 (실패 시 브라우저 앱 창으로 자동 대체) |

## 구현하지 않음 (다음 단계)
- 대형 LLM 탑재·AI 두뇌 고도화 (구조만 있음: Ollama/OpenAI/Claude 연결은 v0.1 그대로)
- 오프라인 Ubuntu 용 한국어 기본 TTS (Ubuntu 는 인터넷 없으면 캐시된 문장 외에는 창 내장 음성으로 대체)
- 음향 반향 제거(AEC): 현재는 EVE 발화 중 마이크를 막는 반이중 방식
- GCS 통합
