"""오디오 입출력 (EVE 엔진 프로세스 안에서 직접 처리).

- AudioOut  : 스피커 재생. 우선순위 큐 — 긴급 경고는 일반 답변을 끊고 먼저 재생.
- MicListener: 마이크 감지. 저역 차단(바람·진동) → 반향 제거(AEC) → 잡음 억제 → 음성 구간 검출(VAD)
               → 발화 단위로 잘라 넘김 (v0.4: dsp.py).
               기본은 반이중: EVE가 말하는 동안 일반 인식은 멈추고 '끼어들기'만 감지.
               반향 제거가 수렴하면 EVE 목소리를 뺀 신호로 끼어들기를 판단하고, 끼어든 말의 앞부분도 버리지 않음.
               '말하는 중에도 듣기(전이중)'를 켜면 작은 목소리의 끼어들기도 받음 (헤드셋 아니면 실험적).
- 실제 음성 신호 크기(level)를 화면 파형으로 보냅니다.
sounddevice(PortAudio) 가 없거나 장치가 없으면 available=False → 창(웹뷰)에서 재생하는 방식으로 대체.
"""
from __future__ import annotations

import heapq
import itertools
import logging
import threading
import time
from dataclasses import dataclass, field
from typing import Callable

import numpy as np

from .dsp import EchoCanceller, NoiseSuppressor, RefRing, SR as DSP_SR

log = logging.getLogger("eve.audio")

try:
    import sounddevice as sd
except Exception as e:  # noqa: BLE001 - PortAudio 없음 등
    sd = None
    _SD_ERR = str(e)
else:
    _SD_ERR = ""

PRIO = {"alert_warning": 0, "alert": 1, "system": 2, "reply": 3}


def list_devices() -> dict:
    if sd is None:
        return {"ok": False, "error": f"오디오 장치 모듈 사용 불가: {_SD_ERR}", "inputs": [], "outputs": []}
    try:
        devs = sd.query_devices()
        apis = sd.query_hostapis()
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": str(e), "inputs": [], "outputs": []}
    ins, outs = [], []
    for i, d in enumerate(devs):
        api = apis[d["hostapi"]]["name"]
        if sys_skip(api):
            continue
        item = {"id": i, "name": d["name"], "api": api}
        if d["max_input_channels"] > 0:
            ins.append(item)
        if d["max_output_channels"] > 0:
            outs.append(item)
    return {"ok": True, "inputs": ins, "outputs": outs}


def sys_skip(api: str) -> bool:
    # Windows 에서는 같은 장치가 API 별로 여러 번 나오므로 WASAPI/MME 만 보여 줌
    return api in ("Windows WDM-KS",)


def _dev(name_or_id):
    if name_or_id in (None, "", "default"):
        return None
    if isinstance(name_or_id, int):
        return name_or_id
    try:
        for i, d in enumerate(sd.query_devices()):
            if d["name"] == name_or_id:
                return i
    except Exception:  # noqa: BLE001
        pass
    return None


def resample(x: np.ndarray, sr: int, to: int) -> np.ndarray:
    if sr == to or len(x) == 0:
        return x.astype(np.float32)
    n = int(round(len(x) * to / sr))
    return np.interp(np.linspace(0, len(x) - 1, n), np.arange(len(x)), x).astype(np.float32)


@dataclass(order=True)
class _Item:
    prio: int
    seq: int
    pcm: np.ndarray = field(compare=False)
    sr: int = field(compare=False)
    kind: str = field(compare=False)
    meta: dict = field(compare=False, default_factory=dict)


class AudioOut:
    def __init__(self, settings, on_level: Callable[[float], None], on_event: Callable[[str, dict], None]):
        self.settings = settings
        self.on_level, self.on_event = on_level, on_event
        self.q: list[_Item] = []
        self.cv = threading.Condition()
        self.seq = itertools.count()
        self.current: _Item | None = None
        self._stop_current = threading.Event()
        self.error = ""
        self.last_end = 0.0
        self.ref = RefRing()            # 반향 제거용: 스피커로 나간 신호 (16 kHz)
        self.available = sd is not None and self._has_output()
        if self.available:
            threading.Thread(target=self._run, name="eve-audio-out", daemon=True).start()

    @staticmethod
    def _has_output() -> bool:
        try:
            return any(d["max_output_channels"] > 0 for d in sd.query_devices())
        except Exception:  # noqa: BLE001
            return False

    @property
    def playing(self) -> bool:
        return self.current is not None

    @property
    def playing_kind(self) -> str | None:
        return self.current.kind if self.current else None

    def play(self, pcm: np.ndarray, sr: int, kind: str = "reply", meta: dict | None = None):
        item = _Item(PRIO.get(kind, 3), next(self.seq), pcm.astype(np.float32), sr, kind, meta or {})
        with self.cv:
            # 긴급 경고는 진행 중인 일반 답변을 끊음
            if self.current and item.prio < PRIO["system"] and self.current.prio >= PRIO["system"]:
                self._stop_current.set()
            heapq.heappush(self.q, item)
            self.cv.notify()

    def stop(self, kinds: tuple = ("reply", "system")):
        with self.cv:
            self.q = [i for i in self.q if i.kind not in kinds]
            heapq.heapify(self.q)
            if self.current and self.current.kind in kinds:
                self._stop_current.set()

    # ---- v0.4.1: 출력 장치를 계속 열어 둔 채 이어서 재생 ----
    # 문장마다 장치를 열고 닫으면 장치에 따라 0.05~2초의 들쭉날쭉한 틈·딸깍 소리가 생겨 말투가 끊겨 들림.
    # 한 번 연 출력 흐름에 문장을 이어 붙여 재생하고, 5초 동안 말이 없으면 닫음.
    IDLE_CLOSE_S = 5.0

    def _open_stream(self):
        dev = _dev(self.settings.get("voice", "output_device"))
        try:
            rate = int(sd.query_devices(dev if dev is not None else sd.default.device[1])["default_samplerate"])
        except Exception:  # noqa: BLE001
            rate = 48000
        self._rate, self._dev_key = rate, dev
        self._buf = None
        self._pos = 0
        self._done = threading.Event()
        self._last_lv = 0.0
        st = sd.OutputStream(samplerate=rate, channels=1, dtype="float32", device=dev, blocksize=int(rate * 0.02),
                             callback=self._cb, latency="low")
        st.start()
        try:
            self._lat = float(st.latency)
        except Exception:  # noqa: BLE001
            self._lat = 0.05
        self.stream = st

    def _close_stream(self):
        st, self.stream = getattr(self, "stream", None), None
        if st is not None:
            try:
                st.stop()
                st.close()
            except Exception:  # noqa: BLE001
                pass

    def _cb(self, outdata, frames, t, status):
        buf = self._buf
        if buf is None:
            outdata[:] = 0
            return
        if self._stop_current.is_set():
            outdata[:] = 0
            self._buf = None
            self._done.set()
            return
        chunk = buf[self._pos:self._pos + frames]
        n = len(chunk)
        outdata[:n, 0] = chunk
        if n < frames:
            outdata[n:, 0] = 0
        self._pos += n
        try:   # 반향 제거 참조 신호: 실제로 스피커에서 나올 시각(지금 + 출력 지연)과 함께 저장
            self.ref.push(resample(chunk, self._rate, DSP_SR), time.monotonic() + self._lat)
        except Exception:  # noqa: BLE001
            pass
        now = time.time()
        if now - self._last_lv > 0.03 and n:
            self._last_lv = now
            self.on_level(float(min(1.0, np.sqrt(np.mean(chunk ** 2)) * 4.0)))
        if self._pos >= len(buf):
            self._buf = None
            self._done.set()

    def _run(self):
        self.stream = None
        while True:
            with self.cv:
                if not self.q:
                    self.cv.wait(timeout=self.IDLE_CLOSE_S)
                if not self.q:
                    if self.stream is not None:
                        self._close_stream()
                    continue
                item = heapq.heappop(self.q)
                self.current = item
                self._stop_current.clear()
            interrupted = False
            try:
                dev = _dev(self.settings.get("voice", "output_device"))
                if self.stream is not None and dev != self._dev_key:
                    self._close_stream()            # 출력 장치를 바꿨으면 다시 열기
                if self.stream is None:
                    self._open_stream()
                vol = float(self.settings.get("voice", "volume") or 0.9)
                pcm = np.clip(resample(item.pcm, item.sr, self._rate) * vol, -1, 1).astype(np.float32)
                self._done.clear()
                self._pos = 0
                self.on_event("start", {"kind": item.kind, **item.meta})
                self._buf = pcm
                self._done.wait(timeout=len(pcm) / self._rate + 5)
                interrupted = self._stop_current.is_set()
                if not self._done.is_set():
                    raise TimeoutError("출력 장치 응답 없음")
            except Exception as e:  # noqa: BLE001
                self.error = f"재생 실패: {e}"
                log.warning(self.error)
                self._buf = None
                self._close_stream()
            self.current = None
            self.last_end = time.time()
            self.on_level(0.0)
            self.on_event("end", {"kind": item.kind, "interrupted": interrupted, **item.meta})


class MicListener:
    """마이크 → 발화 구간. 모드: off(장치 닫음) | manual(버튼 누르는 동안) | auto(항상 감지)."""
    SR = 16000
    FRAME = 480  # 30 ms

    def __init__(self, settings, player: AudioOut, on_level, on_speech_start, on_utterance, on_barge_in,
                 on_error):
        self.settings, self.player = settings, player
        self.on_level, self.on_speech_start, self.on_utterance = on_level, on_speech_start, on_utterance
        self.on_barge_in, self.on_error = on_barge_in, on_error
        self.stream = None
        self.manual_active = False
        self.mode = "off"
        self.noise = 0.004
        self.buf: list[np.ndarray] = []
        self.pre: list[np.ndarray] = []
        self.in_speech = False
        self.speech_frames = 0
        self.silence_frames = 0
        self.loud_frames = 0
        self.last_level_t = 0.0
        self.error = ""
        self._zi = None
        self.hold_until = 0.0     # 이 시각까지는 침묵이어도 발화를 끝내지 않음 (말이 이어질 것 같을 때)
        self.aec = EchoCanceller()
        # v0.18 자기 목소리 끼어들기 방지: 반향 제거가 아직 수렴 안 했을 때, 이브 소리(참조)가 마이크로 얼마나 새어 들어오는지(결합비)를
        # 이브가 말하는 동안 계속 배우고, 그보다 확실히 큰 소리만 사람 말로 봄 (스피커 음량·방 울림이 달라도 맞춰짐)
        self.couple = 0.0          # 마이크 rms / 참조 rms 의 느린 평균(낮은 쪽)
        self.couple_n = 0
        self.stats = {"barge": 0, "barge_gated": 0, "reopen": 0, "cb_errors": 0}
        self.last_cb = 0.0
        self.ns = NoiseSuppressor()
        self._speech_prev = False
        self._recent: list[np.ndarray] = []     # EVE 가 말하는 동안의 (반향 제거된) 최근 0.6 초
        self.barging = False                    # 끼어든 뒤 사용자의 말을 계속 받는 중
        self.on_pause = None                    # 말 사이 0.3초 쉼 → 미리 음성 인식 시작 (v0.4.1)
        self.spec_len = None                    # 미리 인식을 시작한 시점의 버퍼 길이 (그 뒤 말이 없으면 결과 재사용)
        self.final_spec = None
        self.in_lat = 0.02
        try:
            import webrtcvad
            self.vad = webrtcvad.Vad(2)
        except Exception:  # noqa: BLE001
            self.vad = None
        try:
            from scipy.signal import butter, lfilter, lfilter_zi
            self._b, self._a = butter(2, 120 / (self.SR / 2), btype="highpass")
            self._lfilter, self._lfilter_zi = lfilter, lfilter_zi
        except Exception:  # noqa: BLE001
            self._b = None

    @property
    def available(self) -> bool:
        return sd is not None

    # ---- 모드 ----
    def set_mode(self, mode: str):
        self.mode = mode
        if mode == "off":
            self._close()
        elif mode == "auto":
            self._open()
        elif mode == "manual" and not self.manual_active:
            self._close()

    def manual_start(self):
        self.manual_active = True
        self._reset()
        self._open()

    def manual_stop(self):
        """버튼을 뗌 → 지금까지 말한 것을 발화로 처리"""
        self.manual_active = False
        audio = np.concatenate(self.pre + self.buf) if (self.buf or self.pre) else None
        self._reset()
        if self.mode != "auto":
            self._close()
        if audio is not None and len(audio) > self.SR * 0.3:
            self.on_utterance(audio)
        return audio is not None

    def _open(self):
        if self.stream or sd is None:
            if sd is None:
                self.error = f"마이크 사용 불가: {_SD_ERR}"
                self.on_error(self.error)
            return
        try:
            self.stream = sd.InputStream(samplerate=self.SR, channels=1, dtype="float32", blocksize=self.FRAME,
                                         device=_dev(self.settings.get("mic", "input_device")), callback=self._cb)
            self.stream.start()
            try:
                self.in_lat = float(self.stream.latency)
            except Exception:  # noqa: BLE001
                pass
            self.error = ""
        except Exception as e:  # noqa: BLE001
            self.stream = None
            self.error = f"마이크 열기 실패: {e}"
            self.on_error(self.error)

    def _close(self):
        if self.stream:
            try:
                self.stream.stop()
                self.stream.close()
            except Exception:  # noqa: BLE001
                pass
        self.stream = None
        self._reset()
        self.on_level(0.0)

    def reopen(self):
        mode = self.mode
        self._close()
        self.set_mode(mode)

    def watchdog(self) -> bool:
        """v0.18 자동 마이크 안정성: 열려 있어야 하는데 콜백이 3초 넘게 멈췄거나(장치 분리·절전 복귀) 열기에 실패했으면 다시 엶.
        app 이 몇 초마다 부름. 다시 열었으면 True"""
        if self.mode != "auto" or sd is None:
            return False
        stale = self.stream is not None and self.last_cb and time.time() - self.last_cb > 3.0
        if self.stream is None or stale:
            self.stats["reopen"] += 1
            self.reopen()
            return True
        return False

    def _reset(self):
        self.barging = False
        self.spec_len = None
        self.buf, self.pre = [], []
        self.in_speech, self.speech_frames, self.silence_frames, self.loud_frames = False, 0, 0, 0

    # ---- 프레임 처리 ----
    def _filter(self, x):
        if not self.settings.get("mic", "noise_filter") or self._b is None:
            return x
        if self._zi is None:
            self._zi = self._lfilter_zi(self._b, self._a) * x[0]
        y, self._zi = self._lfilter(self._b, self._a, x, zi=self._zi)
        return y.astype(np.float32)

    def _is_speech(self, x, rms) -> bool:
        sens = float(self.settings.get("mic", "sensitivity") or 0.6)
        thr = max(0.006, self.noise * (4.5 - 3.0 * sens))   # 민감할수록 문턱 낮음
        loud = rms > thr
        if self.vad is None:
            return loud
        pcm16 = (np.clip(x, -1, 1) * 32767).astype(np.int16).tobytes()
        try:
            return loud and self.vad.is_speech(pcm16, self.SR)
        except Exception:  # noqa: BLE001
            return loud

    def _dsp(self, x: np.ndarray) -> np.ndarray:
        a = self.settings.get("audio") or {}
        if a.get("aec", True) and len(x) == self.FRAME:
            t_end = time.monotonic() - self.in_lat
            if self.player.ref.active_at(t_end):
                try:
                    x = self.aec.process_frame(x, self.player.ref, t_end)
                except Exception as e:  # noqa: BLE001
                    log.debug("AEC 오류: %s", e)
        if a.get("noise_suppress", True) and len(x) == self.FRAME:
            try:
                x = self.ns.process(x, self._speech_prev)
            except Exception:  # noqa: BLE001
                pass
        return x

    def dsp_status(self) -> dict:
        return {"aec_erle_db": round(self.aec.erle_db, 1), "aec_delay_ms": round(self.aec.delay_s * 1000),
                "aec_converged": self.aec.converged, "double_talk": self.aec.double_talk}

    def _cb(self, indata, frames, t, status):
        self.last_cb = time.time()
        x = self._dsp(self._filter(indata[:, 0].copy()))
        rms = float(np.sqrt(np.mean(x ** 2)))
        now = time.time()
        if now - self.last_level_t > 0.03:
            self.last_level_t = now
            self.on_level(min(1.0, rms * 8.0))
        manual = self.manual_active
        a = self.settings.get("audio") or {}
        clean = bool(a.get("aec", True)) and self.aec.converged     # EVE 목소리를 충분히 빼고 있음
        # EVE가 말하는 중: 끼어들기만 감지 (일반 답변). 반향 제거가 수렴했으면 문턱을 낮추고 사용자 말 앞부분 보존
        if (self.player.playing or (now - self.player.last_end < 0.35)) and not self.barging:
            if manual:
                self.buf.append(x)
                return
            self._recent = (self._recent + [x])[-20:]
            duplex = clean and a.get("full_duplex")
            thr = max(0.012, self.noise * 5) if duplex else (max(0.025, self.noise * 7) if clean else max(0.05, self.noise * 12))
            need = 7 if duplex else 10
            user_voice = (not clean) or self.aec.double_talk or duplex
            if not clean:
                # 참조(스피커로 나간 이브 소리) 크기와 비교 — 결합비로 예상되는 새어 든 소리보다 3배 이상 커야 사람 말
                try:
                    ref = self.player.ref.read(time.monotonic() - self.in_lat, len(x), max(0.02, self.aec.delay_s or 0.06))
                    rr = float(np.sqrt(np.mean(ref ** 2)))
                except Exception:  # noqa: BLE001
                    rr = 0.0
                if rr > 1e-3:
                    ratio = rms / rr
                    # 결합비: 내려갈 땐 빨리, 올라갈 땐 아주 천천히(사람 말이 섞여도 결합비가 따라 오르지 않게)
                    if self.couple_n == 0:
                        self.couple = ratio
                    elif ratio < self.couple:
                        self.couple = 0.7 * self.couple + 0.3 * ratio
                    else:
                        self.couple = 0.98 * self.couple + 0.02 * ratio
                    self.couple_n += 1
                    learned = self.couple_n >= 15
                    echo_like = rms < 3.0 * self.couple * rr if learned else not (rms > 0.12 and ratio > 2.0)
                    if echo_like:
                        if rms > thr:
                            self.stats["barge_gated"] += 1
                        user_voice = False
            if (self.mode == "auto" and self.settings.get("mic", "barge_in")
                    and self.player.playing_kind in ("reply", "system")
                    and rms > thr and user_voice and self._is_speech(x, rms)):
                self.loud_frames += 1
                if self.loud_frames >= need:
                    self.loud_frames = 0
                    self.stats["barge"] += 1
                    if clean:      # 반향이 제거된 신호이므로 끼어든 말도 그대로 인식에 사용
                        self.barging = True
                        self.in_speech, self.buf, self.silence_frames = True, self._recent[-12:], 0
                        self._recent = []
                        self.on_speech_start()
                    self.on_barge_in()
            else:
                self.loud_frames = 0
            self._speech_prev = False
            return
        if manual:
            self.buf.append(x)
            if len(self.buf) * self.FRAME > self.SR * 20:
                self.manual_stop()
            return
        if self.mode != "auto":
            return
        speech = self._is_speech(x, rms)
        self._speech_prev = speech
        if not self.in_speech:
            # 잡음 바닥을 천천히 학습
            self.noise = 0.97 * self.noise + 0.03 * min(rms, 0.05) if not speech else self.noise
            self.pre.append(x)
            self.pre = self.pre[-10:]  # 0.3 초 앞부분 보존
            self.speech_frames = self.speech_frames + 1 if speech else 0
            if self.speech_frames >= 4:
                self.in_speech, self.buf, self.silence_frames = True, self.pre[:], 0
                self.pre = []
                self.on_speech_start()
        else:
            self.buf.append(x)
            if speech:
                self.spec_len = None            # 다시 말하기 시작 → 미리 인식한 결과는 못 씀
            self.silence_frames = 0 if speech else self.silence_frames + 1
            if self.silence_frames == 10 and self.on_pause and self.spec_len is None:
                self.spec_len = len(self.buf)
                try:
                    self.on_pause(np.concatenate(self.buf), self.spec_len)
                except Exception:  # noqa: BLE001
                    pass
            too_long = len(self.buf) * self.FRAME > self.SR * 15
            need = int(float(self.settings.get("mic", "end_silence_s") or 0.9) / 0.03)
            if (self.silence_frames >= need and time.time() > self.hold_until) or too_long:   # 말 끝 침묵
                audio = np.concatenate(self.buf)
                self.final_spec = self.spec_len
                self._reset()
                self.barging = False
                if len(audio) > self.SR * 0.45:
                    self.on_utterance(audio)
