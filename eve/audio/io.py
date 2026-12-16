"""오디오 입출력 (EVE 엔진 프로세스 안에서 직접 처리).

- AudioOut  : 스피커 재생. 우선순위 큐 — 긴급 경고는 일반 답변을 끊고 먼저 재생.
- MicListener: 마이크 감지. 저역 차단(바람·진동) → 음성 구간 검출(VAD) → 발화 단위로 잘라 넘김.
               EVE가 말하는 동안에는 마이크 입력을 막아(반이중) 자기 목소리를 다시 인식하지 않음.
               일반 답변 중 사용자가 크게 말하면(끼어들기) 답변을 멈추고 듣기로 전환.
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

    def _run(self):
        while True:
            with self.cv:
                while not self.q:
                    self.cv.wait()
                item = heapq.heappop(self.q)
                self.current = item
                self._stop_current.clear()
            self.on_event("start", {"kind": item.kind, **item.meta})
            interrupted = False
            try:
                interrupted = self._play_one(item)
            except Exception as e:  # noqa: BLE001
                self.error = f"재생 실패: {e}"
                log.warning(self.error)
            self.current = None
            self.last_end = time.time()
            self.on_level(0.0)
            self.on_event("end", {"kind": item.kind, "interrupted": interrupted, **item.meta})

    def _play_one(self, item: _Item) -> bool:
        vol = float(self.settings.get("voice", "volume") or 0.9)
        dev = _dev(self.settings.get("voice", "output_device"))
        try:
            rate = int(sd.query_devices(dev if dev is not None else sd.default.device[1])["default_samplerate"])
        except Exception:  # noqa: BLE001
            rate = 48000
        pcm = resample(item.pcm, item.sr, rate) * vol
        pcm = np.clip(pcm, -1, 1)
        pos = 0
        block = int(rate * 0.02)
        done = threading.Event()
        last_lv = [0.0]

        def cb(outdata, frames, t, status):
            nonlocal pos
            if self._stop_current.is_set():
                outdata[:] = 0
                raise sd.CallbackStop
            chunk = pcm[pos:pos + frames]
            outdata[:len(chunk), 0] = chunk
            if len(chunk) < frames:
                outdata[len(chunk):, 0] = 0
                pos += len(chunk)
                raise sd.CallbackStop
            pos += frames
            now = time.time()
            if now - last_lv[0] > 0.03:
                last_lv[0] = now
                self.on_level(float(min(1.0, np.sqrt(np.mean(chunk ** 2)) * 4.0)))

        with sd.OutputStream(samplerate=rate, channels=1, dtype="float32", device=dev, blocksize=block,
                             callback=cb, finished_callback=done.set):
            done.wait(timeout=len(pcm) / rate + 5)
        return self._stop_current.is_set()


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

    def _reset(self):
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

    def _cb(self, indata, frames, t, status):
        x = self._filter(indata[:, 0].copy())
        rms = float(np.sqrt(np.mean(x ** 2)))
        now = time.time()
        if now - self.last_level_t > 0.03:
            self.last_level_t = now
            self.on_level(min(1.0, rms * 8.0))
        manual = self.manual_active
        # EVE가 말하는 중: 반이중. 끼어들기만 허용 (일반 답변 + 충분히 큰 소리 0.3초 이상)
        if self.player.playing or (now - self.player.last_end < 0.35):
            if manual:
                self.buf.append(x)
                return
            if (self.mode == "auto" and self.settings.get("mic", "barge_in")
                    and self.player.playing_kind in ("reply", "system")
                    and rms > max(0.05, self.noise * 12) and self._is_speech(x, rms)):
                self.loud_frames += 1
                if self.loud_frames >= 10:
                    self.loud_frames = 0
                    self.on_barge_in()
            else:
                self.loud_frames = 0
            return
        if manual:
            self.buf.append(x)
            if len(self.buf) * self.FRAME > self.SR * 20:
                self.manual_stop()
            return
        if self.mode != "auto":
            return
        speech = self._is_speech(x, rms)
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
            self.silence_frames = 0 if speech else self.silence_frames + 1
            too_long = len(self.buf) * self.FRAME > self.SR * 15
            need = int(float(self.settings.get("mic", "end_silence_s") or 0.9) / 0.03)
            if (self.silence_frames >= need and time.time() > self.hold_until) or too_long:   # 말 끝 침묵
                audio = np.concatenate(self.buf)
                self._reset()
                if len(audio) > self.SR * 0.45:
                    self.on_utterance(audio)
