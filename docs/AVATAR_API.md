# EVE 아바타 연동 규격 v1.0 (EVE v0.4.1~)

EVE 는 아바타를 직접 그리지 않습니다. 실제로 재생되는 음성과 AI 상태를 아래 형식으로 내보내고,
3D 홀로그램 아바타 프로그램(Unity·Unreal·Three.js·WebGL 등)이 받아서 립싱크·표정·빛 효과에 씁니다.

- 연결: `ws://127.0.0.1:<EVE 포트>/ws/avatar` (같은 PC 에서만 접속 가능, 기본 포트 8765)
- 규격 조회: `GET /api/avatar/spec`
- 아바타 쪽에서 EVE 로 보내는 명령은 없습니다(받기 전용). 기체 제어와 무관합니다.
- 아바타가 연결되어 있지 않으면 EVE 는 이 정보를 계산하지 않습니다(성능 영향 없음).

## 메시지 (JSON, 서버 → 아바타)

### hello — 연결 직후 1회
```json
{"type":"hello","version":"1.0","app":"MOBILITY LAB EVE","state":"idle","emotion":"neutral","intensity":0.2,
 "emotions":["neutral","focused","thinking","listening","positive","concern","alert","curious"],
 "visemes":{"A":"아 — 크게 벌림","E":"에 — 옆으로 벌림","I":"이 — 좁게 옆으로","O":"오 — 둥글게","U":"우·으 — 작게 오므림","M":"ㅁ·ㅂ·ㅍ — 입술 닫힘","X":"쉼 — 다문 입"}}
```

### state — EVE 상태가 바뀔 때
```json
{"type":"state","state":"analyzing","emotion":"thinking","intensity":0.6,"t":1797394505.12}
```
| state | 의미 | 기본 표정 |
|---|---|---|
| idle | 대기 | neutral |
| listening | 사용자 말을 듣는 중 | listening |
| analyzing | 생각(답 생성) 중 | thinking |
| speaking | 말하는 중 | 발화별 emotion |
| alert | 경고 상황 | alert |

### utterance — 소리가 실제로 나기 시작할 때 (문장·구절 단위)
```json
{"type":"utterance","id":"a1b2c3","reply_id":"9f8e7d","text":"일번 기체 배터리 이십 퍼센트입니다.","kind":"reply",
 "duration":2.84,"fps":50,"t_start":1797394506.40,
 "envelope":[0.0,0.12,0.55,0.81,...],
 "visemes":[{"t":0.06,"v":"I","w":0.6},{"t":0.18,"v":"A","w":0.8},{"t":0.40,"v":"M","w":1.0},...],
 "emotion":"concern","intensity":0.5}
```
- `t_start`: 재생 시작 시각(Unix 초). 아바타는 `t_start + t` 시점에 해당 입모양을 적용
- `envelope`: 50 fps 음량(0~1). 입 벌림 크기·빛 세기에 바로 사용 (마지막 쉼 구간은 포함하지 않음)
- `visemes`: 한국어 음절의 모음 기준 입모양 6종 + 쉼(X). 실제 소리가 나는 구간에 맞춰 배치
- `kind`: reply(대화) · system(안내) · alert(주의) · alert_warning(경고)
- `emotion`/`intensity`: 내용·경고 수준으로 정한 표정과 강도
- `playback`: "window" 이면 창에서 재생(오디오 장치 없음)되어 시각 오차가 있을 수 있음

### utterance_end — 그 구절의 재생이 끝났을 때
```json
{"type":"utterance_end","id":"a1b2c3","interrupted":false}
```
`interrupted: true` 는 사용자가 끼어들어 멈춘 경우입니다.

### level — 실시간 음량 (약 30 fps)
```json
{"type":"level","in":0.02,"out":0.63,"t":1797394506.55}
```
`out` 은 EVE 목소리, `in` 은 마이크 음량. envelope 와 함께 쓰거나, 간단한 아바타는 이것만으로도 입을 움직일 수 있습니다.

## 아바타 구현 권장
1. `utterance` 를 받으면 envelope 로 입 벌림(jaw open)을, visemes 로 입 모양(blend shape)을 보간해 재생
2. `state`·`emotion` 으로 표정·눈빛·발광 색을 전환 (예: thinking → 빛이 천천히 맥동, alert → 붉은 경고색 강하게)
3. `utterance_end` 의 interrupted 가 true 이면 입을 즉시 닫고 listening 표정으로
4. 연결이 끊기면 1~2초 간격으로 다시 연결

## v1.1 (EVE v0.6.0) 추가: 주파수 대역 `bands`
`utterance` 메시지에 `bands` 가 추가되었습니다. `envelope` 와 같은 50 fps 이며, 프레임마다 8개 값(0~1)입니다.

- 대역 경계(Hz, 로그 간격): 90 · 155 · 268 · 462 · 797 · 1374 · 2370 · 4087 · 7500 (저음 → 고음)
- 실제로 재생되는 Winter 음성(PCM)으로 계산하며, 재생 시작 시각 `t_start` 와 함께 전송됩니다.
- 계산 비용: 8초 음성 기준 약 9 ms, 이벤트 루프 밖(별도 스레드)에서 계산 — 음성 출력 속도에 영향 없음
- 접속한 화면(아바타·에너지 코어)이 없으면 계산하지 않습니다.

