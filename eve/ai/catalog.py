"""내장 AI 모델 목록 — 상업적 이용이 가능한 라이선스만 포함.

크기·SHA-256 은 2026-12-16 Hugging Face 저장소 값을 CI 에서 확인한 것입니다
(파일 응답 헤더 x-linked-size / x-linked-etag). 다운로드 후 SHA-256 이 다르면 설치하지 않습니다.

제외한 후보와 이유
 - EXAONE 3.5 (LG AI연구원): 한국어는 우수하지만 라이선스가 비상업(연구용) 조건 → 회사 업무용 제외
 - Gemma 3 (Google): 상업 이용은 가능하나 별도 이용 약관·금지 용도 정책이 붙어 있어
   방산·드론 회사의 사용 범위를 법무 확인 없이 판단하기 어려움 → 기본 목록에서 제외
 - Qwen2.5-3B: 'Qwen Research License' (비상업) → 제외
"""
from __future__ import annotations

HF = "https://huggingface.co"

CATALOG: list[dict] = [
    {
        "id": "qwen3-1.7b-q4km", "name": "Qwen3 1.7B (경량)", "tier": "light", "params": "1.7B", "quant": "Q4_K_M",
        "file": "Qwen3-1.7B-Q4_K_M.gguf",
        "url": f"{HF}/unsloth/Qwen3-1.7B-GGUF/resolve/main/Qwen3-1.7B-Q4_K_M.gguf",
        "size": 1107409472, "sha256": "b139949c5bd74937ad8ed8c8cf3d9ffb1e99c866c823204dc42c0d91fa181897",
        "license": "Apache-2.0", "license_url": f"{HF}/Qwen/Qwen3-1.7B/blob/main/LICENSE", "commercial": True,
        "vendor": "Alibaba Qwen (GGUF 변환: Unsloth)", "korean": "보통", "ctx": 4096, "think": True,
        "note": "RAM 8GB PC 에서도 동작. 짧은 대화·안내용. 복잡한 추론은 약함.",
    },
    {
        "id": "qwen3-4b-2507-q4km", "name": "Qwen3 4B Instruct 2507 (표준·추천)", "tier": "standard", "params": "4B",
        "quant": "Q4_K_M", "file": "Qwen3-4B-Instruct-2507-Q4_K_M.gguf",
        "url": f"{HF}/unsloth/Qwen3-4B-Instruct-2507-GGUF/resolve/main/Qwen3-4B-Instruct-2507-Q4_K_M.gguf",
        "size": 2497281120, "sha256": "3605803b982cb64aead44f6c1b2ae36e3acdb41d8e46c8a94c6533bc4c67e597",
        "license": "Apache-2.0", "license_url": f"{HF}/Qwen/Qwen3-4B-Instruct-2507/blob/main/LICENSE", "commercial": True,
        "vendor": "Alibaba Qwen (GGUF 변환: Unsloth)", "korean": "좋음", "ctx": 6144, "think": False,
        "note": "속도와 품질의 균형. RAM 16GB 이상 권장. 생각 과정 없이 바로 답하는 모델이라 음성 대화에 적합.",
    },
    {
        "id": "kanana-1.5-8b-q4km", "name": "Kanana 1.5 8B Instruct (한국어 특화·고성능)", "tier": "high",
        "params": "8B", "quant": "Q4_K_M", "file": "kanana-1.5-8b-instruct-2505.Q4_K_M.gguf",
        "url": f"{HF}/mradermacher/kanana-1.5-8b-instruct-2505-GGUF/resolve/main/kanana-1.5-8b-instruct-2505.Q4_K_M.gguf",
        "size": 4920766016, "sha256": "81c75556562d83bae5ed417eb7a345c2c78c3fc8dce10d9880e8abbeb55edb35",
        "license": "Apache-2.0", "license_url": f"{HF}/kakaocorp/kanana-1.5-8b-instruct-2505", "commercial": True,
        "vendor": "Kakao (GGUF 변환: mradermacher)", "korean": "매우 좋음", "ctx": 6144, "think": False,
        "note": "한국어 표현이 가장 자연스러움. RAM 24GB 이상 또는 VRAM 8GB 이상 GPU 권장.",
    },
    {
        "id": "qwen3-8b-q4km", "name": "Qwen3 8B (고성능)", "tier": "high", "params": "8B", "quant": "Q4_K_M",
        "file": "Qwen3-8B-Q4_K_M.gguf",
        "url": f"{HF}/Qwen/Qwen3-8B-GGUF/resolve/main/Qwen3-8B-Q4_K_M.gguf",
        "size": 5027783488, "sha256": "d98cdcbd03e17ce47681435b5150e34c1417f50b5c0019dd560e4882c5745785",
        "license": "Apache-2.0", "license_url": f"{HF}/Qwen/Qwen3-8B/blob/main/LICENSE", "commercial": True,
        "vendor": "Alibaba Qwen (공식 GGUF)", "korean": "좋음", "ctx": 6144, "think": True,
        "note": "분석·요약 품질이 가장 좋음. RAM 24GB 이상 또는 VRAM 8GB 이상 GPU 권장.",
    },
]

for _m in CATALOG:
    _m["size_gb"] = round(_m["size"] / 2**30, 2)


def get(mid: str) -> dict | None:
    return next((m for m in CATALOG if m["id"] == mid), None)


# llama.cpp 실행 파일 (MIT). CPU·Vulkan 은 설치 파일에 포함, CUDA 가속 팩은 필요할 때 앱에서 내려받음
LLAMA_BUILD = "b13350"
_GH = f"https://github.com/ggml-org/llama.cpp/releases/download/{LLAMA_BUILD}"
RUNTIME_PACKS = {
    "cuda": {
        "name": "NVIDIA CUDA 가속 팩 (Windows)", "os": "win",
        "parts": [
            {"url": f"{_GH}/llama-{LLAMA_BUILD}-bin-win-cuda-12.4-x64.zip", "size": 388072727},
            {"url": f"{_GH}/cudart-llama-bin-win-cuda-12.4-x64.zip", "size": 391443627},
        ],
        "license": "MIT (llama.cpp) + NVIDIA CUDA 런타임 재배포 조건",
        "note": "NVIDIA 그래픽카드에서 가장 빠름. 드라이버 551 이상 필요. 내려받기 약 0.78GB.",
    },
}
