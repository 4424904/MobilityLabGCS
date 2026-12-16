"""마이크 신호 처리 (16 kHz, 30 ms 프레임) — 반향 제거·잡음 억제·자동 감도.

EchoCanceller (AEC)
  스피커로 나간 EVE 목소리(참조 신호)가 마이크로 다시 들어오는 성분을 추정해 빼는 적응 필터.
  - 지연 추정: 참조·마이크 신호의 교차상관(GCC-PHAT)으로 스피커→마이크 지연(0~500 ms)을 찾음
  - 분할 블록 주파수 영역 NLMS(PBFDAF): 30 ms × 8 분할 = 240 ms 잔향까지 모델링
  - 잔여 반향 억제: 추정 반향 대비 남은 신호 비율로 주파수별 감쇠
  - 이중 발화 감지: 사용자가 말하는 동안에는 필터 학습을 멈춰 사용자 목소리를 지우지 않음
  - ERLE(반향 감소량, dB)을 계산해 화면에 표시하고, 충분히 수렴했을 때만 '말하는 중에도 듣기'를 허용
NoiseSuppressor: 잡음 스펙트럼을 말이 없는 구간에서 학습해 빼는 위너 필터(겹침 50 %).
agc(): 발화 단위 음량 정규화 (음성 인식 직전).

한계: 소프트웨어 AEC 는 스피커 음량이 크거나 왜곡이 심하면 완전하지 않습니다. 헤드셋이 가장 확실합니다.
"""
from __future__ import annotations

import threading
import time
from collections import deque

import numpy as np

SR = 16000
N = 480                # 30 ms
NFFT = 2 * N


class RefRing:
    """스피커로 나가는 신호를 16 kHz 로 저장 (시간 정렬용). 출력 스레드에서 push, 마이크 스레드에서 read"""

    def __init__(self, seconds: float = 3.0):
        self.buf = np.zeros(int(SR * seconds), dtype=np.float32)
        self.w = 0                     # 총 기록 샘플 수
        self.t_end = 0.0               # 마지막 샘플이 스피커로 나간 시각 (monotonic)
        self.lock = threading.Lock()
        self.active_until = 0.0

    def push(self, x16: np.ndarray, t_out: float | None = None):
        with self.lock:
            n = len(x16)
            L = len(self.buf)
            i = self.w % L
            if i + n <= L:
                self.buf[i:i + n] = x16
            else:
                k = L - i
                self.buf[i:] = x16[:k]
                self.buf[:n - k] = x16[k:]
            self.w += n
            self.t_end = t_out if t_out is not None else time.monotonic()
            if np.abs(x16).max(initial=0) > 1e-4:
                self.active_until = self.t_end + 0.6

    def silence(self, seconds: float):
        """재생이 없을 때 시간축을 맞추기 위해 0 으로 채움"""
        self.push(np.zeros(int(SR * seconds), dtype=np.float32))

    def read(self, t_mic_end: float, n: int, delay_s: float) -> np.ndarray:
        """마이크 프레임 끝 시각 t_mic_end 에 대응하는 참조 n 샘플 (delay_s 만큼 이전 출력)"""
        with self.lock:
            back = int(round((self.t_end - (t_mic_end - delay_s)) * SR))
            end = self.w - back
            L = len(self.buf)
            if end <= 0 or back < 0 or back + n > L:
                return np.zeros(n, dtype=np.float32)
            start = end - n
            idx = np.arange(start, end) % L
            out = self.buf[idx].copy()
            if start < 0:
                out[: -start] = 0
            return out

    def active_at(self, t: float) -> bool:
        """t 시각 기준 최근 0.6 초 안에 EVE 소리가 나갔는지"""
        return t < self.active_until

    @property
    def active(self) -> bool:
        return self.active_at(time.monotonic())


def gcc_phat_delay(ref: np.ndarray, mic: np.ndarray, max_delay: int) -> tuple[int, float]:
    """mic 가 ref 보다 몇 샘플 늦는지 (0..max_delay) 와 신뢰도"""
    n = 1
    while n < len(ref) + len(mic):
        n *= 2
    R = np.fft.rfft(ref, n)
    M = np.fft.rfft(mic, n)
    G = M * np.conj(R)
    G /= np.abs(G) + 1e-9
    cc = np.fft.irfft(G, n)
    seg = cc[: max_delay + 1]
    k = int(np.argmax(seg))
    conf = float(seg[k] / (np.std(cc) + 1e-9))
    return k, conf


class EchoCanceller:
    def __init__(self, partitions: int = 8, mu: float = 0.35):
        self.P = partitions
        self.mu = mu
        self.W = np.zeros((self.P, N + 1), dtype=np.complex64)       # 분할 필터 (주파수 영역)
        self.Xh = np.zeros((self.P, N + 1), dtype=np.complex64)      # 참조 스펙트럼 이력
        self.prev_ref = np.zeros(N, dtype=np.float32)
        self.pow = np.full(N + 1, 1e-3, dtype=np.float32)
        self.erle_db = 0.0
        self._e_pow = 1e-6
        self._d_pow = 1e-6
        self.delay_s = 0.12            # 초기 추정 (일반 PC 출력+입력 지연)
        self._hist_ref: deque = deque(maxlen=34)     # 약 1 초
        self._hist_mic: deque = deque(maxlen=34)
        self._frames = 0
        self.double_talk = False
        self.converged = False

    def reset(self):
        self.W[:] = 0
        self.Xh[:] = 0
        self.erle_db = 0.0
        self.converged = False

    def update_delay(self):
        """1 초 이력(지연 0 참조 vs 마이크)으로 스피커→마이크 지연 추정. 필터가 앞뒤 여유를 갖도록 30 ms 일찍 맞춤"""
        if len(self._hist_ref) < 30:
            return
        ref = np.concatenate(self._hist_ref)
        mic = np.concatenate(self._hist_mic)
        if np.std(ref) < 1e-3 or np.std(mic) < 1e-4:
            return
        k, conf = gcc_phat_delay(ref, mic, int(0.5 * SR))
        if conf > 8:
            d = max(0.0, k / SR - 0.03)
            if abs(d - self.delay_s) > 0.008:
                self.delay_s = d
                self.W[:] = 0             # 지연이 바뀌면 필터 다시 학습
                self.converged = False

    def process_frame(self, mic: np.ndarray, ring: "RefRing", t_end: float) -> np.ndarray:
        """링 버퍼에서 참조를 꺼내 정렬·처리 (마이크 콜백에서 호출)"""
        self._hist_ref.append(ring.read(t_end, N, 0.0))
        self._hist_mic.append(mic)
        self._frames += 1
        if self._frames % 33 == 0 and ring.active_at(t_end):
            self.update_delay()
        return self.process(mic, ring.read(t_end, N, self.delay_s))

    def process(self, mic: np.ndarray, ref: np.ndarray) -> np.ndarray:
        """mic, ref: 길이 N(480), ref 는 이미 지연 정렬된 참조. 반향을 뺀 신호 반환"""
        x = np.concatenate([self.prev_ref, ref])
        self.prev_ref = ref
        X = np.fft.rfft(x).astype(np.complex64)
        self.Xh = np.roll(self.Xh, 1, axis=0)
        self.Xh[0] = X
        Y = (self.W * self.Xh).sum(axis=0)
        y = np.fft.irfft(Y)[N:].astype(np.float32)          # 추정 반향
        e = mic - y
        d_p, e_p, y_p = float(np.mean(mic ** 2)), float(np.mean(e ** 2)), float(np.mean(y ** 2))
        ref_on = float(np.mean(ref ** 2)) > 1e-7
        # 이중 발화: 마이크 에너지가 추정 반향보다 훨씬 크고 필터가 어느 정도 수렴했으면 사용자 목소리로 판단
        self.double_talk = bool(self.converged and ref_on and e_p > 4 * max(y_p, 1e-9) and d_p > 2e-5)
        if ref_on and not self.double_talk:
            self.pow = 0.9 * self.pow + 0.1 * (np.abs(self.Xh) ** 2).sum(axis=0).astype(np.float32)
            E = np.fft.rfft(np.concatenate([np.zeros(N, np.float32), e])).astype(np.complex64)
            G = self.mu * E / (self.pow + 1e-6)
            grad = np.conj(self.Xh) * G
            # 경사 제약 (원형 상관 → 선형 상관)
            g = np.fft.irfft(grad, axis=1)
            g[:, N:] = 0
            self.W += np.fft.rfft(g, axis=1).astype(np.complex64)
            self._d_pow = 0.95 * self._d_pow + 0.05 * d_p
            self._e_pow = 0.95 * self._e_pow + 0.05 * e_p
            self.erle_db = float(10 * np.log10(self._d_pow / max(self._e_pow, 1e-12)))
            self.converged = self.erle_db > 6
        # 잔여 반향 억제 (참조가 있을 때만)
        if ref_on and y_p > 1e-9:
            Ef = np.fft.rfft(e * np.hanning(N))
            Yf = np.fft.rfft(y * np.hanning(N))
            ratio = np.abs(Yf) ** 2 / (np.abs(Ef) ** 2 + 1e-9)
            g = np.clip(1 - 1.5 * ratio, 0.15 if not self.double_talk else 0.5, 1.0)
            gain = float(np.sqrt(np.mean(g ** 2)))
            e = e * gain
        return e.astype(np.float32)


class NoiseSuppressor:
    """위너 필터 잡음 억제 — 960 창, 480 이동, sqrt-Hann 겹침 합"""

    def __init__(self, strength: float = 1.0):
        self.win = np.sqrt(np.hanning(NFFT + 1)[:NFFT]).astype(np.float32)
        self.prev = np.zeros(N, dtype=np.float32)
        self.tail = np.zeros(N, dtype=np.float32)
        self.noise = None
        self.strength = strength
        self.g_prev = None

    def process(self, x: np.ndarray, speech: bool) -> np.ndarray:
        if len(x) != N:
            return x
        frame = np.concatenate([self.prev, x]) * self.win
        self.prev = x
        S = np.fft.rfft(frame)
        p = np.abs(S) ** 2
        if self.noise is None:
            self.noise = p.copy()
        elif not speech:
            self.noise = 0.92 * self.noise + 0.08 * p
        else:
            self.noise = np.minimum(self.noise * 1.002, np.maximum(self.noise, p))   # 말하는 중엔 천천히만
        snr = np.maximum(p / (self.noise + 1e-10) - 1, 0)
        g = snr / (snr + self.strength)
        g = np.maximum(g, 0.12)
        if self.g_prev is not None:
            g = 0.6 * g + 0.4 * self.g_prev          # 음악 잡음 완화
        self.g_prev = g
        y = np.fft.irfft(S * g, NFFT).astype(np.float32) * self.win
        out = self.tail + y[:N]
        self.tail = y[N:]
        return out


def agc(audio: np.ndarray, target_rms: float = 0.08, max_gain: float = 8.0) -> np.ndarray:
    """발화 단위 자동 음량 (작게 말해도·멀리서 말해도 인식되게). 피크는 0.95 로 제한"""
    if len(audio) == 0:
        return audio
    frames = audio[: len(audio) // N * N].reshape(-1, N) if len(audio) >= N else audio.reshape(1, -1)
    rms = np.sqrt(np.mean(frames ** 2, axis=1))
    loud = rms[rms > max(1e-4, np.percentile(rms, 60) * 0.5)]
    level = float(np.mean(loud)) if len(loud) else float(np.sqrt(np.mean(audio ** 2)))
    g = float(np.clip(target_rms / max(level, 1e-5), 0.5, max_gain))
    peak = float(np.max(np.abs(audio))) * g
    if peak > 0.95:
        g *= 0.95 / peak
    return (audio * g).astype(np.float32)
