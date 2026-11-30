#!/usr/bin/env python3
"""Speech-recognition check of generated clips (faster-whisper, Korean).
   usage: asr_check.py <phrases.json> <clip dir> <out.tsv> [model dir or name]
   Writes id, intended reading, recognised text, duration — a machine check of pronunciation, not a
   replacement for listening."""
import json
import os
import sys

import soundfile as sf
from faster_whisper import WhisperModel

ph = json.load(open(sys.argv[1], encoding="utf-8"))["phrases"]
d, out = sys.argv[2], sys.argv[3]
model = sys.argv[4] if len(sys.argv) > 4 else "small"
m = WhisperModel(model, device="cpu", compute_type="int8")
rows = ["id\tspeak\tasr\tseconds"]
for p in ph:
    f = os.path.join(d, p["file"])
    if not os.path.exists(f):
        continue
    segs, _ = m.transcribe(f, language="ko", beam_size=5, without_timestamps=True)
    a, sr = sf.read(f)
    rows.append("\t".join([p["id"], p["speak"], " ".join(s.text.strip() for s in segs), "%.2f" % (len(a) / sr)]))
    print(rows[-1], flush=True)
open(out, "w", encoding="utf-8").write("\n".join(rows) + "\n")
