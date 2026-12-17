"""하드웨어 자동 감지 — CPU·RAM·GPU·VRAM 을 보고 AI 모델·실행 방식을 추천합니다."""
from __future__ import annotations

import os
import platform
import re
import shutil
import subprocess
import sys
import time

_cache: dict = {}


def _run(cmd, timeout=8) -> str:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
    except Exception:  # noqa: BLE001
        return ""


def cpu_info() -> dict:
    name = platform.processor() or ""
    avx2 = None
    if sys.platform.startswith("linux"):
        try:
            txt = open("/proc/cpuinfo", encoding="utf-8", errors="ignore").read()
            m = re.search(r"model name\s*:\s*(.+)", txt)
            name = m.group(1).strip() if m else name
            avx2 = " avx2" in txt
        except OSError:
            pass
    elif sys.platform.startswith("win"):
        try:
            import ctypes
            avx2 = bool(ctypes.windll.kernel32.IsProcessorFeaturePresent(40))   # PF_AVX2_INSTRUCTIONS_AVAILABLE
        except Exception:  # noqa: BLE001
            pass
        out = _run(["powershell", "-NoProfile", "-Command", "(Get-CimInstance Win32_Processor).Name"])
        name = out.strip().splitlines()[0] if out.strip() else name
    phys = None
    try:
        import psutil
        phys = psutil.cpu_count(logical=False)
    except Exception:  # noqa: BLE001
        pass
    return {"name": name or "알 수 없음", "logical": os.cpu_count() or 1, "physical": phys or max(1, (os.cpu_count() or 2) // 2),
            "avx2": avx2}


def ram_info() -> dict:
    try:
        import psutil
        vm = psutil.virtual_memory()
        return {"total_gb": round(vm.total / 2**30, 1), "available_gb": round(vm.available / 2**30, 1), "used_pct": vm.percent}
    except Exception:  # noqa: BLE001
        return {"total_gb": None, "available_gb": None, "used_pct": None}


def nvidia() -> list[dict]:
    exe = shutil.which("nvidia-smi")
    if not exe and sys.platform.startswith("win"):
        p = r"C:\Windows\System32\nvidia-smi.exe"
        exe = p if os.path.exists(p) else None
    if not exe:
        return []
    out = _run([exe, "--query-gpu=name,memory.total,memory.free,utilization.gpu,driver_version",
                "--format=csv,noheader,nounits"])
    gpus = []
    for line in out.strip().splitlines():
        p = [x.strip() for x in line.split(",")]
        if len(p) >= 5:
            try:
                gpus.append({"vendor": "NVIDIA", "name": p[0], "vram_total_gb": round(float(p[1]) / 1024, 1),
                             "vram_free_gb": round(float(p[2]) / 1024, 1), "util_pct": float(p[3]), "driver": p[4]})
            except ValueError:
                pass
    return gpus


def other_gpus() -> list[dict]:
    """NVIDIA 외 GPU 이름 (Windows: WMI). VRAM 은 정확하지 않을 수 있어 참고용"""
    if not sys.platform.startswith("win"):
        out = _run(["lspci"])
        return [{"vendor": "기타", "name": l.split(": ", 1)[-1]} for l in out.splitlines()
                if re.search(r"VGA|3D controller", l) and "NVIDIA" not in l]
    out = _run(["powershell", "-NoProfile", "-Command",
                "Get-CimInstance Win32_VideoController | ForEach-Object { $_.Name + '|' + $_.AdapterRAM }"])
    res = []
    for line in out.strip().splitlines():
        if "|" in line and "NVIDIA" not in line:
            n, r = line.split("|", 1)
            try:
                gb = round(int(r) / 2**30, 1) if r.strip() else None
            except ValueError:
                gb = None
            res.append({"vendor": "AMD" if "AMD" in n or "Radeon" in n else "Intel" if "Intel" in n else "기타",
                        "name": n.strip(), "vram_total_gb": gb})
    return res


def detect(force: bool = False) -> dict:
    if _cache and not force and time.time() - _cache.get("t", 0) < 300:
        return _cache["d"]
    d = {"os": f"{platform.system()} {platform.release()}", "cpu": cpu_info(), "ram": ram_info(),
         "nvidia": nvidia(), "gpus": other_gpus()}
    _cache.update(t=time.time(), d=d)
    return d


def recommend(hw: dict, catalog: list[dict]) -> dict:
    """사양 → 추천 모델·실행 방식 (v0.11: 실제 대화 시험 결과 반영 — docs/MODEL_EVALUATION_v0.11.md).

    원칙: 품질은 모델 크기에 비례하지만, CPU 만 있는 PC 에서는 큰 모델의 '첫 마디까지 시간'이 음성 대화에 너무 길어짐.
      - NVIDIA VRAM 16GB↑ → 12B Q8 · 12GB↑ → 12B Q5 · 10GB↑ → 12B Q4 · 8GB↑ → E4B Q5 · 6GB↑ → E4B Q4 (v0.12, GPU 실측 미검증)
      - 다른 GPU(Vulkan) VRAM 6GB↑ → Gemma 4 E4B
      - CPU 만: RAM 16GB↑ 그리고 물리 코어 6개↑ → Gemma 4 E4B, 아니면 Qwen3 1.7B
    모델 + 여유 메모리가 RAM(또는 VRAM) 안에 들어가지 않으면 더 작은 모델로 내려감."""
    by = {m["id"]: m for m in catalog}
    ram = hw["ram"].get("total_gb") or 8
    cores = (hw.get("cpu") or {}).get("physical") or 4
    vram = max([g.get("vram_total_gb") or 0 for g in hw.get("nvidia", [])] + [0])
    other = max([g.get("vram_total_gb") or 0 for g in hw.get("gpus", [])] + [0])
    any_gpu = bool(hw.get("nvidia")) or other >= 3
    budget_ram = ram - 4.5                          # EVE 자체(음성 인식·음색 변환) 약 4.5GB

    def fits_ram(m):
        return m["size_gb"] * 1.25 + 0.6 <= budget_ram

    pick, backend, speed = None, "cpu", ""
    gpu_note = "GPU 가속 사용(GPU 응답 속도는 아직 실측하지 않음)"
    if vram >= 16 and "gemma4-12b-q8" in by:
        pick, backend, speed = by["gemma4-12b-q8"], "cuda", gpu_note
    elif vram >= 12 and "gemma4-12b-q5km" in by:
        pick, backend, speed = by["gemma4-12b-q5km"], "cuda", gpu_note
    elif vram >= 10 and "gemma4-12b-q4km" in by:
        pick, backend, speed = by["gemma4-12b-q4km"], "cuda", gpu_note
    elif vram >= 8 and "gemma4-e4b-q5km" in by:
        pick, backend, speed = by["gemma4-e4b-q5km"], "cuda", gpu_note
    elif vram >= 6 and "gemma4-e4b-q4km" in by:
        pick, backend, speed = by["gemma4-e4b-q4km"], "cuda", "GPU 가속 사용(GPU 응답 속도는 아직 실측하지 않음)"
    elif other >= 6 and "gemma4-e4b-q4km" in by:
        pick, backend, speed = by["gemma4-e4b-q4km"], "vulkan", "Vulkan GPU 가속 사용(실측하지 않음)"
    elif ram >= 16 and cores >= 6 and "gemma4-e4b-q4km" in by and fits_ram(by["gemma4-e4b-q4km"]):
        pick, speed = by["gemma4-e4b-q4km"], "CPU 만으로는 첫 마디까지 수십 초 걸릴 수 있음(짧은 문맥 자동 사용)"
    if pick is None:
        light = by.get("qwen3-1.7b-q4km") or min(catalog, key=lambda x: x["size_gb"])
        pick, speed = light, "빠르지만 대화 품질은 제한적"
        backend = "vulkan" if any_gpu else "cpu"
    if pick["id"] != "qwen3-1.7b-q4km" and backend == "cpu" and not fits_ram(pick):
        pick = by.get("qwen3-1.7b-q4km") or pick
    reason = (f"RAM {ram:.0f}GB, CPU {cores}코어" + (f", NVIDIA VRAM {vram:.0f}GB" if vram else "") +
              (f", 그래픽 메모리 {other:.0f}GB" if other and not vram else "") +
              f" 기준으로 '{pick['name']}' 모델이 가장 알맞습니다 — {speed}.")
    if pick["id"] == "qwen3-1.7b-q4km":
        reason += " 더 자연스러운 대화가 필요하면 RAM 16GB·6코어 이상 PC 나 GPU 에서 Gemma 4 E4B 를 쓰세요."
    if ram < 8:
        reason += " RAM 이 8GB 미만이라 음색 변환과 AI 를 함께 쓰면 느릴 수 있어요."
    alts = [m["id"] for m in catalog if m["id"] != pick["id"]]
    return {"model_id": pick["id"], "backend": backend, "reason": reason, "vram_gb": vram, "ram_gb": ram,
            "cores": cores, "speed": speed, "alternatives": alts}
