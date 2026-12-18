"""v0.15 음성 준비 (GitHub 실행기 전용 — 인터넷 필요).

1) 공식 MeloTTS(한국어)로 시험 문장을 합성 → EVE 가 내장하는 MeloTTS 한국어 추론 코드(eve/voice/tts/melo_kr)와 결과를 비교하는 기준
2) Edge SunHi 로 같은 문장 합성 → Winter 변환 비교용 기본 음성
3) MeloTTS 한국어 가중치·설정과 BERT 토크나이저/가중치를 내려받아 묶음(시험용 산출물, 배포 패키지에는 넣지 않음)
Winter 모델은 여기서 쓰지 않음(공개 저장소의 실행기에 올리지 않음).
"""
import asyncio
import json
import os
import shutil
import sys
from pathlib import Path

OUT = Path(sys.argv[1] if len(sys.argv) > 1 else "voice-prep")
OUT.mkdir(parents=True, exist_ok=True)
SENT = json.loads(Path(__file__).with_name("voice_sentences.json").read_text(encoding="utf-8"))


async def edge():
    import edge_tts
    d = OUT / "sunhi"
    d.mkdir(exist_ok=True)
    for k, s in SENT.items():
        c = edge_tts.Communicate(s, "ko-KR-SunHiNeural")
        await c.save(str(d / f"{k}.mp3"))


def melo():
    import torch
    from melo.api import TTS
    torch.manual_seed(0)
    m = TTS(language="KR", device="cpu")
    spk = m.hps.data.spk2id["KR"]
    d = OUT / "melo_ref"
    d.mkdir(exist_ok=True)
    meta = {}
    for k, s in SENT.items():
        # 기준 비교를 위해 잡음 없이(noise_scale=0, noise_scale_w=0) 결정적으로 합성
        m.tts_to_file(s, spk, str(d / f"{k}_det.wav"), speed=1.0, quiet=True, noise_scale=0.0, noise_scale_w=0.0)
        m.tts_to_file(s, spk, str(d / f"{k}.wav"), speed=1.05, quiet=True)
        from melo.text import cleaned_text_to_sequence  # noqa: F401
        from melo.text.cleaner import clean_text
        norm, phones, tones, word2ph = clean_text(s, "KR")
        meta[k] = {"norm": norm, "phones": phones, "tones": tones, "word2ph": word2ph}
    (d / "frontend.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    print("melo ok")


def dump():
    """작업 기록(log)으로 음성 파일을 내보냄 — 개발 PC 가 산출물 저장소에 접근할 수 없어서. 16 kHz 모노로 줄여 크기 절약"""
    import base64
    import io
    import librosa
    import soundfile as sf
    for f in sorted(list((OUT / "sunhi").glob("*.mp3")) + list((OUT / "melo_ref").glob("*.wav"))):
        if f.name.endswith("_det.wav"):
            continue
        a, sr = librosa.load(str(f), sr=24000, mono=True)
        b = io.BytesIO()
        sf.write(b, a, 24000, format="FLAC")
        print(f"=====AUDIO {f.parent.name}/{f.stem}.flac {base64.b64encode(b.getvalue()).decode()}")


if __name__ == "__main__":
    asyncio.run(edge())
    melo()
    dump()
