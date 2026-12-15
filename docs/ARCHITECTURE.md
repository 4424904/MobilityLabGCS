# EVE v0.1 구조

```
 ┌───────────── EVE 창 (웹 UI: eve/web) ─────────────┐        ┌── 향후: GCS 안의 EVE 패널 ──┐
 │ 코어 애니메이션 · 기체 카드 · 경고 · 대화 · 마이크     │        │ (QML WebEngineView 또는     │
 └──────────────┬───────────────────────────────────┘        │  WebSocket 클라이언트)       │
                │ WebSocket /ws                                 └─────────────┬──────────────┘
 ┌──────────────┴──────────────── EVE 엔진 (독립 프로세스, eve/server/app.py) ──┴──────────────┐
 │  TelemetryHub ◀── 소스: SimulatedSource(SIM) | MavlinkSource(LIVE, 수신 전용) | GCS 입력(LIVE) │
 │      │                                                                                     │
 │      ├─▶ RuleEngine (config/rules.yaml) ──▶ 경고 / 해제 ──▶ 음성 안내                        │
 │      └─▶ Brain: 제어요청 차단 → EVE 내부명령 → LLM(선택) → 내장 규칙 대화(오프라인 대비)          │
 │  VoiceManager: 발음 정규화 → TTS 엔진(우선순위·자동 대체) → RVC 음색 변환(선택, 별도 프로세스)  │
 │                STT 엔진(Whisper 오프라인 | 창 Web Speech)                                   │
 └────────────────────────────────────────────────────────────────────────────────────────────┘
```

## 폴더
| 경로 | 역할 |
|---|---|
| `eve/telemetry/` | 데이터 모델(`origin` = SIM/LIVE), 허브, 가상 소스, MAVLink 수신 전용 소스 |
| `eve/rules/` | 규칙 기반 관제 판단 (YAML 규칙, 깜빡임 방지, 데이터 끊김·기체 간 근접 특수 규칙) |
| `eve/dialog/` | 대화 두뇌 (제어 요청 차단, 한국어 의도 인식, LLM 연결) |
| `eve/llm/` | LLM 공급자: none / ollama / openai 호환 / anthropic |
| `eve/voice/` | 발음 정규화, TTS·STT 엔진, RVC 후처리, 음성 관리자 |
| `eve/server/` | FastAPI 엔진 서버 (REST + WebSocket) |
| `eve/web/` | EVE 창 (HTML/CSS/JS, 외부 라이브러리·CDN 없음) |
| `tools/rvc_worker.py` | RVC 변환 작업자 (rvc-env 에서 실행) |
| `config/` | 설정·규칙 (실행 파일 옆에 두어 수정 가능) |

## 확장 방법
- **새 TTS 엔진**: `eve/voice/tts/engines.py` 에 `TTSEngine` 상속 클래스 → `TTS_ENGINES` 등록 → `voice.tts_order` 에 이름 추가
- **새 STT 엔진**: `eve/voice/stt/engines.py` 동일 방식
- **새 LLM**: `eve/llm/providers.py` 에 `LLMProvider` 상속 → `PROVIDERS` 등록
- **새 데이터 소스**: `start()/stop()` 을 가진 클래스에서 `hub.update(vid, origin, **값)` 호출
- **새 관제 규칙**: `config/rules.yaml` 에 추가 (코드 수정 불필요)
- **새 대화 의도**: `eve/dialog/brain.py` 의 `_rules_answer`

## 안전 설계
1. 기체 명령 송신 코드·API 없음. MAVLink 는 `recv_match` 만 사용.
2. 제어성 요청("착륙시켜", "고도 올려")은 LLM 에 넘기기 전에 `Brain._guard` 가 거절.
3. LLM 답에 "착륙시키겠습니다" 같은 표현이 나오면 "실제 명령은 보내지 않았다"는 문구를 덧붙임.
4. 끊긴(stale) 데이터로는 다른 판단을 하지 않고 '데이터 끊김'만 경고.
5. 규칙 기준값은 시험용 초기값 — 기체·운용 절차에 맞춰 조정 필요.
