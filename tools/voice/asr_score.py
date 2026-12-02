#!/usr/bin/env python3
"""Speech-recognition score per clip: how well faster-whisper understands it (character error
rate against the spoken text, and the recogniser's mean log-probability — clearer, more native
pronunciation scores higher). A proxy only: the ear decides.
   usage: asr_score.py <phrases.json> <wav dir> <out.json> [model]"""
import json, os, sys, re
import numpy as np, soundfile as sf
from faster_whisper import WhisperModel

ph = json.load(open(sys.argv[1], encoding="utf-8"))["phrases"]
d, out = sys.argv[2], sys.argv[3]
m = WhisperModel(sys.argv[4] if len(sys.argv) > 4 else "small", device="cpu", compute_type="int8")
_dig = {"1": "일", "2": "이", "3": "삼", "4": "사"}
_lat = {"GPS": "지피에스", "ACACT": "에이캑트"}
def norm(s):
    for k, v in _lat.items():
        s = s.replace(k, v)
    s = re.sub(r"[1-4]", lambda m: _dig[m.group(0)], s)
    return re.sub(r"[^가-힣a-zA-Z0-9]", "", s)
def cer(a, b):
    a, b = norm(a), norm(b)
    dp = list(range(len(b) + 1))
    for i in range(1, len(a) + 1):
        prev, dp[0] = dp[0], i
        for j in range(1, len(b) + 1):
            cur = dp[j]
            dp[j] = min(dp[j] + 1, dp[j - 1] + 1, prev + (a[i - 1] != b[j - 1]))
            prev = cur
    return dp[len(b)] / max(1, len(a))
rows = []
for p in ph:
    f = os.path.join(d, p["file"])
    if not os.path.exists(f):
        continue
    a, sr = sf.read(f, dtype="float32", always_2d=True)
    a = a.mean(1)
    t16 = np.arange(int(len(a) * 16000 / sr)) * (sr / 16000)
    a16 = np.interp(t16, np.arange(len(a)), a).astype(np.float32)
    segs, _ = m.transcribe(a16, language="ko", beam_size=5, without_timestamps=True)
    segs = list(segs)
    text = " ".join(s.text.strip() for s in segs)
    lp = float(np.mean([s.avg_logprob for s in segs])) if segs else -9
    rows.append({"id": p["id"], "speak": p["speak"], "heard": text, "cer": round(cer(p["speak"], text), 3), "logprob": round(lp, 3), "sec": round(len(a) / sr, 2)})
    print(rows[-1], flush=True)
json.dump({"mean_cer": round(float(np.mean([r["cer"] for r in rows])), 4) if rows else None,
           "mean_logprob": round(float(np.mean([r["logprob"] for r in rows])), 4) if rows else None,
           "mean_sec": round(float(np.mean([r["sec"] for r in rows])), 3) if rows else None, "rows": rows},
          open(out, "w"), ensure_ascii=False, indent=1)
