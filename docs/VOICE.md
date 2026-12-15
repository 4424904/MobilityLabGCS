# EVE 음성 (한국어)

## 1. 어떻게 소리가 만들어지나
```
답변 문장 ─▶ 발음 정규화 ─▶ 기본 TTS(한국어 발음) ─▶ [선택] RVC 음색 변환 ─▶ 재생
            "배터리 18%"      edge / melo / os / 창 음성      winter.pth 등
            → "배터리 십팔 퍼센트"
```
- **발음 정규화** (`eve/voice/pronounce.py`): 숫자·단위·영문 약어를 한국어 읽는 소리로 바꿉니다.
  "위성 5개 → 위성 다섯 개", "11.5 m/s → 초속 십일 점 오 미터", "ACACT → 에이씨에이씨티", "GPS → 지피에스".
  외국어처럼 들리는 문제의 큰 원인이 엔진이 숫자·영문을 영어식으로 읽는 것이라, 합성 전에 먼저 고칩니다.
  약어는 `ACRONYMS` 사전에 추가하면 됩니다. 화면 글자는 바뀌지 않습니다.
- **기본 TTS가 발음을 정하고, RVC는 음색만 바꿉니다.** 그래서 한국어 원어민 엔진을 기본 TTS로 써야 합니다.

## 2. 음성 합성 엔진 (`voice.tts_order`, 앞에서부터 사용 가능한 것 사용)
| 엔진 | 인터넷 | 한국어 품질 | 비고 |
|---|---|---|---|
| `edge` (ko-KR-SunHiNeural) | 필요 | 매우 자연스러움 | 기본 설치에 포함. 연결 실패 시 60초간 건너뛰고 다음 엔진 사용 |
| `melo` (MeloTTS KR) | 첫 설치 때만 | 자연스러움 | 오프라인. GCS 음성팩 기본 음성과 같은 계열. Ubuntu 권장 |
| `os` (Windows Heami) | 불필요 | 보통 | Windows에 한국어 음성이 설치돼 있을 때만. Ubuntu eSpeak는 발음이 나빠 쓰지 않음 |
| `browser` (창 내장 음성) | 브라우저에 따라 | 보통 | 항상 마지막 대비책. Edge 창에서는 Windows 한국어 음성 사용 |

## 3. 음성 인식 엔진 (`voice.stt_order`)
| 엔진 | 인터넷 | 비고 |
|---|---|---|
| `whisper` (faster-whisper) | 모델 받을 때만 | `scripts/install_offline_voice_*` 로 설치. 관제 용어 힌트 내장 |
| `browser` (Web Speech) | 필요 | Chrome/Edge 창. 설치 불필요 |

## 4. 첨부하신 winter 모델(RVC)로 할 수 있나요?
**됩니다. 단, RVC는 '말하는 엔진'이 아니라 '목소리를 바꾸는 엔진'입니다.**
EVE가 대화로 만드는 문장은 매번 달라서, GCS 음성팩처럼 미리 만들어 둔 WAV로는 안 되고 **매 답변을 실시간으로 변환**해야 합니다.
v0.1에는 이 경로가 들어 있습니다: 기본 TTS(한국어 발음) → `tools/rvc_worker.py` (winter 모델) → 재생.

외국인 같은 발음을 피하는 방법:
1. 기본 TTS를 한국어 원어민 엔진으로: `edge`(SunHi, 온라인) 또는 `melo`(KR, 오프라인). 영어 TTS를 RVC로 바꾸면 발음이 어색해집니다.
2. 발음 정규화(위 1번)가 숫자·약어를 먼저 한국어로 바꿉니다.
3. 변환 설정은 GCS 음성팩에서 쓰던 값과 같게 기본값을 잡았습니다: index 0.6, RMVPE, protect 0.33, pitch 0 (여성→여성).
   발음이 뭉개지면 `index_rate` 를 0.4~0.5로 낮추고 `protect` 를 0.4~0.5로 올려 보세요 (자음 보존↑).

설정 방법:
1. `scripts\install_rvc_windows.bat` (또는 `install_rvc_ubuntu.sh`) — Python 3.10 전용 환경 `rvc-env` 생성 (약 2~3 GB)
2. ffmpeg 설치 (Windows: `winget install Gyan.FFmpeg`)
3. `config/eve.yaml`
   ```yaml
   voice:
     rvc:
       enabled: true
       model: D:/EVE-voice/winter.pth
       index: D:/EVE-voice/winter.index
   ```
4. EVE 재실행 → 창 오른쪽 '엔진 상태 > 음색 변환'이 초록색이면 사용 중

주의
- **모델 파일은 배포본·저장소에 넣지 않습니다** (`.gitignore` 처리). 경로만 지정합니다.
- winter.pth 는 RVC v1 형식으로 보입니다(내부 이름 `yul7_v1_…`). 작업자가 자동 판별하며, 안 되면 `version: v1` 을 지정하세요.
- `.pth` 는 실행 코드를 숨길 수 있는 형식이라, 작업자가 먼저 `weights_only` 안전 검사를 통과한 파일만 씁니다.
- CPU 변환은 문장당 수 초가 걸릴 수 있습니다. 경고 안내가 늦어지면 안 되므로, 실시간성이 중요한 운용에서는 RVC를 끄거나 GPU(`device: cuda:0`)를 쓰세요.
- 실존 인물(가수 등)의 목소리를 학습한 모델이라면, 회사 제품·시연·홍보에 쓰기 전에 본인 사용 동의가 필요합니다 (퍼블리시티권, 부정경쟁방지법).
  권리가 확인된 목소리(동의한 직원·성우 녹음으로 학습)로 바꿔도 설정의 모델 경로만 바꾸면 됩니다.

## 5. 문제 해결
- 소리가 안 남: 창에서 [시작]을 눌렀는지, '엔진 상태 > 음성 합성'이 무엇인지 확인
- edge 가 계속 실패: 사내망에서 `speech.platform.bing.com` 이 막혀 있을 수 있음 → melo/os 사용
- MeloTTS Windows 설치: `mecab`, `unidic` 의존성 때문에 실패가 잦습니다. Ubuntu(또는 WSL)에서 쓰는 것을 권장합니다.
