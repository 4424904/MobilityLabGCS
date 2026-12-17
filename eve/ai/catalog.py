"""내장 AI 모델 목록 — 상업적 이용이 가능한 라이선스만 포함.

크기·SHA-256 은 Hugging Face 저장소 값을 CI 에서 확인한 것입니다(v0.10: 2026-12-16, v0.11 추가분: 2026-12-17,
파일 응답 헤더 x-linked-size / x-linked-etag). 다운로드 후 SHA-256 이 다르면 설치하지 않습니다.

v0.11 실제 대화 시험(docs/MODEL_EVALUATION_v0.11.md) 결과로 순서·설명을 정했습니다.
 - Gemma 4 (Google, 2026-04, Apache-2.0): Gemma 3 와 달리 Apache-2.0 으로 공개되어 목록에 추가.
   E4B 는 CPU 에서 돌릴 수 있는 크기 중 한국어·판단이 가장 좋았고, 12B 는 시험한 모델 중 가장 자연스러웠음(GPU 권장)
 - Qwen3.5 9B (Apache-2.0): 정확했지만 이 llama.cpp 빌드의 CPU 경로에서 느림 → GPU 전용 대안

제외한 후보와 이유
 - EXAONE 3.5/4.0 (LG AI연구원): 한국어는 강하지만 EXAONE 라이선스의 상업 이용 조건을 법무 확인 없이 판단하기 어려움.
   4.0 1.2B 는 시험에서 사실을 지어내는 경우가 많았음(시험용으로만 비교)
 - Qwen3.5 4B: 시험에서 LiPo 보관 상식을 틀리고 CPU 에서 느림 → 목록에 넣지 않음
 - Qwen2.5-3B: 'Qwen Research License' (비상업) → 제외
"""
from __future__ import annotations

HF = "https://huggingface.co"

CATALOG: list[dict] = [
    {
        "id": "gemma4-e4b-q4km", "name": "Gemma 4 E4B (표준·추천)", "tier": "standard", "params": "E4B", "quant": "Q4_K_M",
        "file": "gemma-4-E4B-it-Q4_K_M.gguf",
        "url": f"{HF}/unsloth/gemma-4-E4B-it-GGUF/resolve/main/gemma-4-E4B-it-Q4_K_M.gguf",
        "size": 4977171584, "sha256": "85a896a047553e842f25297ee5b031d64ff30147d9c4af17b1e4b394cd1fab87",
        "license": "Apache-2.0", "license_url": f"{HF}/google/gemma-4-E4B-it", "commercial": True,
        "vendor": "Google (GGUF 변환: Unsloth)", "korean": "매우 좋음", "ctx": 6144, "think": False,
        "note": "v0.11 시험에서 CPU 로 돌릴 수 있는 모델 중 한국어·판단이 가장 좋았음. RAM 16GB 이상, CPU 6코어 이상 권장(GPU 있으면 빠름).",
    },
    {
        "id": "gemma4-12b-q4km", "name": "Gemma 4 12B (고성능·GPU)", "tier": "high", "params": "12B", "quant": "Q4_K_M",
        "file": "gemma-4-12b-it-Q4_K_M.gguf",
        "url": f"{HF}/unsloth/gemma-4-12b-it-GGUF/resolve/main/gemma-4-12b-it-Q4_K_M.gguf",
        "size": 7121861440, "sha256": "0a270ec9fe6b34f4a0d33992b6135117b484ebc4766ab76b51d4ae8c457e4c42",
        "license": "Apache-2.0", "license_url": f"{HF}/google/gemma-4-12b-it", "commercial": True,
        "vendor": "Google (GGUF 변환: Unsloth)", "korean": "매우 좋음", "ctx": 6144, "think": False,
        "note": "v0.11 시험에서 가장 자연스럽고 판단도 정확. CPU 만으로는 첫 마디까지 30초 이상 → VRAM 10GB 이상 GPU 권장.",
    },
    # v0.12: GPU 메모리가 넉넉할 때 쓰는 더 높은 정밀도(양자화) — 크기·SHA-256 은 CI 에서 확인, 품질 차이는 직접 비교하지 않음(일반적 경향)
    {
        "id": "gemma4-12b-q8", "name": "Gemma 4 12B Q8 (고성능·VRAM 16GB↑)", "tier": "high", "params": "12B", "quant": "Q8_0",
        "file": "gemma-4-12b-it-Q8_0.gguf",
        "url": f"{HF}/unsloth/gemma-4-12b-it-GGUF/resolve/main/gemma-4-12b-it-Q8_0.gguf",
        "size": 12669647680, "sha256": "f20e7ff1be28c283eeeb18fc895733791c56a5851d5cd3fe9691b7f7d12afa72",
        "license": "Apache-2.0", "license_url": f"{HF}/google/gemma-4-12b-it", "commercial": True,
        "vendor": "Google (GGUF 변환: Unsloth)", "korean": "매우 좋음", "ctx": 6144, "think": False,
        "note": "같은 12B 를 8비트로 — 원본에 더 가까움. VRAM 16GB 이상 GPU 전용(GPU 실측 미검증).",
    },
    {
        "id": "gemma4-12b-q5km", "name": "Gemma 4 12B Q5 (고성능·VRAM 12GB↑)", "tier": "high", "params": "12B", "quant": "Q5_K_M",
        "file": "gemma-4-12b-it-Q5_K_M.gguf",
        "url": f"{HF}/unsloth/gemma-4-12b-it-GGUF/resolve/main/gemma-4-12b-it-Q5_K_M.gguf",
        "size": 8413576000, "sha256": "32c554c7d1338a23837ae39b3db482213a4a642f96df3b2619f516a2375d16cd",
        "license": "Apache-2.0", "license_url": f"{HF}/google/gemma-4-12b-it", "commercial": True,
        "vendor": "Google (GGUF 변환: Unsloth)", "korean": "매우 좋음", "ctx": 6144, "think": False,
        "note": "12B Q4 와 Q8 사이. VRAM 12GB 이상 GPU 권장(GPU 실측 미검증).",
    },
    {
        "id": "gemma4-e4b-q5km", "name": "Gemma 4 E4B Q5 (표준·VRAM 8GB)", "tier": "standard", "params": "E4B", "quant": "Q5_K_M",
        "file": "gemma-4-E4B-it-Q5_K_M.gguf",
        "url": f"{HF}/unsloth/gemma-4-E4B-it-GGUF/resolve/main/gemma-4-E4B-it-Q5_K_M.gguf",
        "size": 5481798784, "sha256": "a5d6e634db151368d2caa4270fd32ab604d96c2d1291950586989f46d8e17d36",
        "license": "Apache-2.0", "license_url": f"{HF}/google/gemma-4-E4B-it", "commercial": True,
        "vendor": "Google (GGUF 변환: Unsloth)", "korean": "매우 좋음", "ctx": 6144, "think": False,
        "note": "E4B 를 조금 더 높은 정밀도로. VRAM 8~10GB GPU 에서 12B 대신(음성 변환과 함께 써도 여유). GPU 실측 미검증.",
    },
    {
        "id": "qwen3-1.7b-q4km", "name": "Qwen3 1.7B (경량)", "tier": "light", "params": "1.7B", "quant": "Q4_K_M",
        "file": "Qwen3-1.7B-Q4_K_M.gguf",
        "url": f"{HF}/unsloth/Qwen3-1.7B-GGUF/resolve/main/Qwen3-1.7B-Q4_K_M.gguf",
        "size": 1107409472, "sha256": "b139949c5bd74937ad8ed8c8cf3d9ffb1e99c866c823204dc42c0d91fa181897",
        "license": "Apache-2.0", "license_url": f"{HF}/Qwen/Qwen3-1.7B/blob/main/LICENSE", "commercial": True,
        "vendor": "Alibaba Qwen (GGUF 변환: Unsloth)", "korean": "보통", "ctx": 4096, "think": True,
        "note": "RAM 8GB·저사양 PC 용. 빠르지만 일상 대화·추론이 약해, 판단·수치·기준은 이브가 계산한 문장을 그대로 씀(작은 모델 정책).",
    },
    {
        "id": "qwen3-4b-2507-q4km", "name": "Qwen3 4B Instruct 2507 (표준·대안)", "tier": "standard", "params": "4B",
        "quant": "Q4_K_M", "file": "Qwen3-4B-Instruct-2507-Q4_K_M.gguf",
        "url": f"{HF}/unsloth/Qwen3-4B-Instruct-2507-GGUF/resolve/main/Qwen3-4B-Instruct-2507-Q4_K_M.gguf",
        "size": 2497281120, "sha256": "3605803b982cb64aead44f6c1b2ae36e3acdb41d8e46c8a94c6533bc4c67e597",
        "license": "Apache-2.0", "license_url": f"{HF}/Qwen/Qwen3-4B-Instruct-2507/blob/main/LICENSE", "commercial": True,
        "vendor": "Alibaba Qwen (GGUF 변환: Unsloth)", "korean": "좋음", "ctx": 6144, "think": False,
        "note": "v0.10 기본 추천. v0.11 시험에서는 원인 추론·반대 의견 유지가 Gemma 4 E4B 보다 약했음. 파일이 작아(2.3GB) 메모리가 빠듯할 때 대안.",
    },
    {
        "id": "kanana-1.5-8b-q4km", "name": "Kanana 1.5 8B Instruct (한국어 특화)", "tier": "high",
        "params": "8B", "quant": "Q4_K_M", "file": "kanana-1.5-8b-instruct-2505.Q4_K_M.gguf",
        "url": f"{HF}/mradermacher/kanana-1.5-8b-instruct-2505-GGUF/resolve/main/kanana-1.5-8b-instruct-2505.Q4_K_M.gguf",
        "size": 4920766016, "sha256": "81c75556562d83bae5ed417eb7a345c2c78c3fc8dce10d9880e8abbeb55edb35",
        "license": "Apache-2.0", "license_url": f"{HF}/kakaocorp/kanana-1.5-8b-instruct-2505", "commercial": True,
        "vendor": "Kakao (GGUF 변환: mradermacher)", "korean": "매우 좋음", "ctx": 6144, "think": False,
        "note": "한국어 특화. v0.11 시험에서 대화 템플릿 토큰이 섞여 나오고(이브가 걸러 냄) LiPo 보관 상식을 틀린 적이 있음. VRAM 8GB 이상 GPU 권장.",
    },
    {
        "id": "qwen3-8b-q4km", "name": "Qwen3 8B (고성능)", "tier": "high", "params": "8B", "quant": "Q4_K_M",
        "file": "Qwen3-8B-Q4_K_M.gguf",
        "url": f"{HF}/Qwen/Qwen3-8B-GGUF/resolve/main/Qwen3-8B-Q4_K_M.gguf",
        "size": 5027783488, "sha256": "d98cdcbd03e17ce47681435b5150e34c1417f50b5c0019dd560e4882c5745785",
        "license": "Apache-2.0", "license_url": f"{HF}/Qwen/Qwen3-8B/blob/main/LICENSE", "commercial": True,
        "vendor": "Alibaba Qwen (공식 GGUF)", "korean": "좋음", "ctx": 6144, "think": True,
        "note": "분석·요약용 대안. VRAM 8GB 이상 GPU 권장(v0.11 시험: CPU 만으로는 응답 시간 초과가 잦음).",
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
