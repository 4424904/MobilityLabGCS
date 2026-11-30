#!/usr/bin/env python3
"""Base Korean speech for every phrase with MeloTTS (MIT), one WAV per clip.
   usage: make_base_tts.py <phrases.json> <out dir> [speed]"""
import json
import os
import sys

from melo.api import TTS

ph = json.load(open(sys.argv[1], encoding="utf-8"))["phrases"]
out = sys.argv[2]
speed = float(sys.argv[3]) if len(sys.argv) > 3 else 0.92
os.makedirs(out, exist_ok=True)
tts = TTS(language="KR", device="cpu")
spk = tts.hps.data.spk2id["KR"]
for p in ph:
    path = os.path.join(out, p["file"])
    tts.tts_to_file(p["speak"], spk, path, speed=speed, quiet=True)
    print(p["id"], os.path.getsize(path))
