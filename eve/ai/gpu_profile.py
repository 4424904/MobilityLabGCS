"""v0.17 GPU 등급별 권장 설정 — RTX 5060 8GB 처럼 VRAM 8GB 에서 내장 AI 와 Winter 음색 변환(RVC)을 함께 돌릴 때.

VRAM 예산(추정, 실제 GPU 에서 측정하지 못함 — docs/VERIFICATION_v0.17.md '미검증'):
- Gemma 4 E4B Q4_K_M 가중치 약 5GB + 문맥 8K(KV q8_0) 약 0.3~0.6GB + 계산 버퍼 약 0.5GB
- RVC v2 + HuBERT + RMVPE (fp16) 약 1.0~1.4GB
- Windows 화면·브라우저 몫 약 0.4~0.8GB
→ 8GB 에서는 E4B 를 거의 전부 GPU 에 올리고 RVC 몫 1.5GB 를 남기는 게 상한. 12B(6.6GB)는 RVC 와 함께 GPU 에 들어가지 않음.
설정은 자동으로 바꾸지 않고(사용자가 고른 모델 유지) 권장안과 이유만 알려 줌. 엔진은 llama.cpp 의 --fit 으로 남는 VRAM 에 맞춤.
"""
from __future__ import annotations


def vram_gb(hw: dict) -> float:
    return max([g.get("vram_total_gb") or 0 for g in hw.get("nvidia", [])] +
               [g.get("vram_total_gb") or 0 for g in hw.get("gpus", [])] + [0])


def rvc_margin_mb(hw: dict, voice: dict) -> int:
    """내장 AI 가 남겨 둘 VRAM(MB). 음색 변환이 GPU 를 쓸 때만 그 몫을 남김"""
    rvc_gpu = voice.get("rvc_enabled") and (voice.get("processing") or "auto") != "cpu"
    if not rvc_gpu:
        return 768
    v = vram_gb(hw)
    return 1536 if 0 < v <= 8.5 else 2048        # 8GB: 화면 몫을 빼면 2GB 를 남기면 E4B 일부가 CPU 로 밀림


def recommend(hw: dict, voice: dict, model_name: str = "", model_gb: float = 0.0) -> dict:
    v = vram_gb(hw)
    nv = bool(hw.get("nvidia"))
    rvc_on = bool(voice.get("rvc_enabled"))
    out = {"vram_gb": v, "class": "cpu", "items": [], "warnings": []}
    if v <= 0:
        out["items"] = ["GPU 가 보이지 않아 CPU 로 실행해요. 대화 모델은 Gemma 4 E4B(속도·품질 균형) 또는 Qwen3 1.7B(빠름) 권장."]
        return out
    if v < 7:
        out["class"] = "small"
        out["items"] = ["VRAM 이 작아 E4B 일부만 GPU 에 올라가요(자동). 음색 변환은 CPU 를 권장해요(설정 > 음성 > 처리 방식 CPU)."]
    elif v <= 9:
        out["class"] = "8gb"
        out["items"] = [
            "대화 모델: Gemma 4 E4B Q4_K_M — 가중치 약 5GB 라 문맥 8K 와 함께 거의 전부 GPU 에 올라가요.",
            "문맥 캐시는 q8_0(자동) — VRAM 을 아끼고 품질 차이는 작아요.",
            "음색 변환(Winter): Windows 에서는 GPU(DirectML, 자동) — 내장 AI 가 1.5GB 를 남겨 둬요. 그래도 메모리가 모자라면 이브가 음색 변환만 CPU 로 옮겨요(모델은 그대로). Ubuntu 배포판의 음색 변환은 CPU 전용이에요.",
            "보조 빠른 모델은 끄는 걸 권해요 — 같은 GPU 에 두 모델을 올리면 VRAM 이 모자라요.",
        ]
        if model_gb and model_gb > 6.0:
            out["warnings"].append(f"지금 모델({model_name}, {model_gb:.1f}GB)은 음색 변환과 함께 8GB 에 다 들어가지 않아 일부가 CPU 로 돌아 느려져요. E4B 를 권해요.")
    else:
        out["class"] = "large"
        out["items"] = ["VRAM 이 넉넉해요. Gemma 4 12B 도 음색 변환과 함께 GPU 에 올라가요(12GB 이상)."]
    if nv and v > 0:
        out["items"].append("내장 AI 는 Vulkan 실행 파일로 GPU 를 써요(RTX 5060 포함 NVIDIA·AMD). CUDA 실행 파일은 이 배포본에 넣지 않았어요.")
    if not rvc_on:
        out["items"].append("음색 변환이 꺼져 있어 VRAM 은 대화 모델이 모두 써요.")
    return out
