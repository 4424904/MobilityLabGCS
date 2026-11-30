#!/usr/bin/env python3
"""Make a MobilityLab voice pack from a folder of clips named like phrases.json (<id>.wav, <id>@<n>.wav).
   usage: build_pack.py <phrases.json> <clips dir> <out dir> <pack id> <pack name> [note]
   Each clip: mono, leading/trailing silence trimmed (40 ms kept), pauses inside the phrase longer than
   180 ms shortened to 130 ms (v1.3.1), level set to about -18 dBFS RMS with peaks under -1 dBFS, short
   fades, 22.05 kHz 16-bit PCM WAV."""
import json
import os
import sys
import wave

import numpy as np

try:
    import soundfile as sf
except ImportError:
    sf = None

SR = 22050


def read(path):
    if sf:
        a, sr = sf.read(path, dtype="float32", always_2d=True)
        return a.mean(1), sr
    with wave.open(path) as w:
        sr, n, ch = w.getframerate(), w.getnframes(), w.getnchannels()
        a = np.frombuffer(w.readframes(n), dtype=np.int16).astype(np.float32) / 32768
        return a.reshape(-1, ch).mean(1), sr


def resample(a, sr):
    if sr == SR:
        return a
    t = np.arange(int(len(a) * SR / sr)) * (sr / SR)
    return np.interp(t, np.arange(len(a)), a).astype(np.float32)


def shorten_pauses(a, max_s=0.18, keep_s=0.13, thr_db=-42):
    """pauses inside the phrase (comma, between words) longer than max_s → keep_s; pitch and timbre untouched"""
    env = np.convolve(np.abs(a), np.ones(256) / 256, mode="same")
    quiet = env < 10 ** (thr_db / 20)
    out, i, n = [], 0, len(a)
    keep = int(keep_s * SR)
    while i < n:
        if quiet[i]:
            j = i
            while j < n and quiet[j]:
                j += 1
            if j - i > int(max_s * SR) and i > 0 and j < n:
                half = keep // 2
                seg = np.concatenate([a[i:i + half], a[j - (keep - half):j]])
                f = min(64, half)
                seg[half - f:half] *= np.linspace(1, 0, f)
                seg[half:half + f] *= np.linspace(0, 1, f)
                out.append(seg)
            else:
                out.append(a[i:j])
            i = j
        else:
            j = i
            while j < n and not quiet[j]:
                j += 1
            out.append(a[i:j])
            i = j
    return np.concatenate(out) if out else a


def process(a, sr):
    a = resample(a, sr)
    env = np.convolve(np.abs(a), np.ones(256) / 256, mode="same")
    on = np.where(env > 10 ** (-45 / 20))[0]
    if len(on):
        keep = int(0.04 * SR)
        a = a[max(0, on[0] - keep): min(len(a), on[-1] + keep)]
    a = shorten_pauses(a)
    rms = np.sqrt(np.mean(a ** 2)) + 1e-9
    a = a * (10 ** (-18 / 20) / rms)
    peak = np.abs(a).max()
    lim = 10 ** (-1 / 20)
    if peak > lim:
        a = a * (lim / peak)
    f = int(0.015 * SR)
    a[:f] *= np.linspace(0, 1, f)
    a[-f:] *= np.linspace(1, 0, f)
    return a


def write(path, a):
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((np.clip(a, -1, 1) * 32767).astype("<i2").tobytes())


def main():
    phrases, clips, out, pid, name = sys.argv[1:6]
    note = sys.argv[6] if len(sys.argv) > 6 else ""
    ph = json.load(open(phrases, encoding="utf-8"))["phrases"]
    os.makedirs(out, exist_ok=True)
    have = []
    for p in ph:
        src = os.path.join(clips, p["file"])
        if not os.path.exists(src):
            continue
        a, sr = read(src)
        write(os.path.join(out, p["file"]), process(a, sr))
        have.append({k: p[k] for k in ("id", "file", "text", "level", "group")})
    meta = {"format": "mobilitylab-voicepack", "version": 1, "id": pid, "name": name, "language": "ko-KR",
            "note": note, "sampleRate": SR, "phrases": have}
    json.dump(meta, open(os.path.join(out, "voicepack.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(len(have), "clips →", out)


if __name__ == "__main__":
    main()
