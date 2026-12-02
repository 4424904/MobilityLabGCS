#!/usr/bin/env python3
"""Base Korean speech with Supertonic (Supertone, open weights under OpenRAIL-M; ONNX, offline after
the first download), one WAV per clip.
   usage: make_base_supertonic.py <phrases.json> <out dir> <model> <voice> [speed] [steps]
   env: IDS=<ids.json> (subset), SEED=<n> (reproducible takes), OUT_SR=<Hz>
   model: supertonic-2 | supertonic-3, voice: F1..F5 / M1..M5"""
import json, os, sys
import numpy as np
import soundfile as sf
from supertonic import TTS

ph = json.load(open(sys.argv[1], encoding="utf-8"))["phrases"]
out, model, voice = sys.argv[2], sys.argv[3], sys.argv[4]
speed = float(sys.argv[5]) if len(sys.argv) > 5 else 1.05
steps = int(sys.argv[6]) if len(sys.argv) > 6 else 16
ids = os.environ.get("IDS")   # optional JSON list of clip ids to make (others skipped)
if ids:
    keep = set(json.load(open(ids)))
    ph = [p for p in ph if p["id"] in keep]
seed = os.environ.get("SEED")  # optional: fixed noise per clip, so a take can be reproduced
os.makedirs(out, exist_ok=True)
tts = TTS(model=model, auto_download=True)
style = tts.get_voice_style(voice_name=voice)
sr = tts.sample_rate if hasattr(tts, "sample_rate") else 44100
for i, p in enumerate(ph):
    if seed is not None:
        np.random.seed(int(seed) * 1000 + i)
    wav, dur = tts.synthesize(p["speak"], voice_style=style, lang="ko", speed=speed, total_steps=steps, silence_duration=0.15)
    wav = np.asarray(wav, dtype=np.float32).reshape(-1)
    osr = int(os.environ.get("OUT_SR", "0")) or sr
    if osr != sr:   # smaller files; the voice conversion reads 16 kHz anyway
        t = np.arange(int(len(wav) * osr / sr)) * (sr / osr)
        wav = np.interp(t, np.arange(len(wav)), wav).astype(np.float32)
    sf.write(os.path.join(out, p["file"]), wav, osr, subtype="PCM_16")
    print(p["id"], round(len(wav) / osr, 2), flush=True)
