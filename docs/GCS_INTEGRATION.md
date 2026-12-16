# GCS 연동 인터페이스 (v0.1 초안)

통합 계획: **GCS 안에 EVE 패널**을 두고, **EVE 엔진은 독립 프로세스**로 실행합니다.
GCS 소스는 이번 작업에서 수정하지 않았습니다. 아래는 다음 단계에서 GCS 쪽에 붙일 인터페이스입니다.

> 참고: 이번 요청에 GCS 소스가 첨부되지 않아(받은 파일은 음성 모델 2개뿐), GCS 코드 구조와 대조하지는 못했습니다.
> GCS가 QGC 기반이라는 점에 맞춰 설계했고, 소스를 주시면 실제 연결 지점을 맞춰 보겠습니다.

## 1. 실행
GCS가 시작할 때 엔진을 자식 프로세스로 띄웁니다.
```
EVE.exe --no-window --source gcs --port 8765
```
상태 확인: `GET http://127.0.0.1:8765/api/status` (`control_authority: false` 고정)

## 2. 데이터 넣기 — 두 가지 방법

### A. JSON 푸시 (권장, `--source gcs`)
GCS가 이미 해석한 값을 1~5 Hz 로 보냅니다. 기체 번호 `vid` 는 MAVLink system id 를 그대로 씁니다.

`POST /api/gcs/telemetry` 또는 WebSocket `/ws/gcs` 에 `{"type":"telemetry", ...}`
```json
{"vehicles":[{"vid":1,"name":"1번 기체","armed":true,"mode":"임무",
  "lat":37.2005,"lon":126.821,"alt_m":30.2,"groundspeed":7.1,"climb":0.1,"heading":92,
  "roll":2.1,"pitch":-3.0,"battery_pct":64,"battery_v":23.1,"gps_fix":3,"satellites":18,"hdop":0.7,
  "link_pct":95,"wind_ms":3.2,"wind_dir":270,"home_lat":37.2005,"home_lon":126.821,"status_text":""}]}
```
모든 필드는 선택이며, 모르는 값은 빼면 됩니다. 이 경로로 들어온 데이터는 `LIVE` 로 표시됩니다.

### B. MAVLink 포워딩 (`--source mavlink`)
GCS의 MAVLink 포워딩을 `udp 127.0.0.1:14551` 로 설정. EVE는 수신만 합니다.
(QGC 계열: 설정 → MAVLink → MAVLink 포워딩)

## 3. 패널에서 쓰는 API
| 용도 | 방법 |
|---|---|
| 화면 전체를 패널에 그대로 | QML `WebEngineView { url: "http://127.0.0.1:8765/?nosplash" }` |
| 질문 | `POST /api/ask {"text":"...", "speak":true}` → `{text, speech, intent, engine, origin, audio_url}` |
| 음성 파일 | `GET /api/audio/{id}` (mp3 또는 wav) |
| 음성 인식 | `POST /api/stt` (16 kHz mono wav) → `{text}` |
| 실시간 이벤트 | WebSocket `/ws` : `telemetry`, `alerts`(new/cleared 포함), `say`, `reply`, `state` |
| 현재 경고 | `GET /api/alerts` |

## 4. 지키는 원칙
- EVE → 기체 방향 경로는 만들지 않습니다. 패널에서 EVE 답을 받아 GCS 명령으로 연결하는 기능도 만들지 않는 것을 원칙으로 합니다.
- 엔진은 기본 `127.0.0.1` 에만 열립니다 (외부 PC 접속 불가).

## 5. v0.8 연동 기반 (읽기 전용) — `eve/gcs/`
| 구성 | 내용 |
|---|---|
| `GCSLink` | 앞으로 MOBILITY LAB GCS 와 붙을 인터페이스. `vehicles()`·`flight_logs()`·`link_stats()` 읽기만 정의, 제어 메서드 없음. `capabilities.control = False` |
| `HubLink` | 현재 텔레메트리 허브(가상·MAVLink 수신·JSON 푸시)를 GCSLink 로 감싼 구현 |
| `preflight()` | 비행 전 점검표: 배터리·GPS 고정·위성 수·HDOP·통신 품질·바람·EKF·수신 지연. 항목별 통과/주의/확인 불가, 가상 데이터면 '판단 근거 아님' |
| `FlightRecorder` | 시동~해제 구간을 모아 비행 후 요약 (비행 시간·최고 고도·최대 거리·배터리 사용·통신 최저·비행 중 경고) |
| `fleet_text()` | 다수 기체 한 번에 요약 (실측/가상/혼합 표시) |
| API | `GET /api/gcs/check` → 점검표·다수 기체 요약·비행 후 요약·control: 잠김 |

새 GCS 와 연결할 때는 `GCSLink` 를 구현한 클래스를 만들어 `EVE.gcs` 에 넣으면 됩니다. 안전 판단(비행 가능·복귀)은 계속 규칙 엔진과 검증된 실측값을 우선합니다.
