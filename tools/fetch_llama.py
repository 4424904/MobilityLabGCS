"""빌드용: llama.cpp 공식 실행 파일(MIT)을 내려받아 <dist>/runtime/llama/<cpu|vulkan>/ 에 배치.
사용: python tools/fetch_llama.py dist/EVE"""
import io, os, shutil, sys, tarfile, tempfile, urllib.request, zipfile, pathlib

BUILD = "b13350"
GH = f"https://github.com/ggml-org/llama.cpp/releases/download/{BUILD}"
dest = pathlib.Path(sys.argv[1]) / "runtime" / "llama"
win = sys.platform.startswith("win")
assets = {"cpu": f"llama-{BUILD}-bin-win-cpu-x64.zip", "vulkan": f"llama-{BUILD}-bin-win-vulkan-x64.zip"} if win else \
         {"cpu": f"llama-{BUILD}-bin-ubuntu-x64.tar.gz", "vulkan": f"llama-{BUILD}-bin-ubuntu-vulkan-x64.tar.gz"}
exe = "llama-server.exe" if win else "llama-server"
KEEP_PREFIX = ("llama-server", "libllama", "libggml", "ggml", "llama.", "libmtmd", "mtmd", "LICENSE")
for kind, name in assets.items():
    data = urllib.request.urlopen(f"{GH}/{name}", timeout=300).read()
    tmp = pathlib.Path(tempfile.mkdtemp())
    if name.endswith(".zip"):
        zipfile.ZipFile(io.BytesIO(data)).extractall(tmp)
    else:
        tarfile.open(fileobj=io.BytesIO(data)).extractall(tmp)
    src = next(tmp.rglob(exe)).parent
    out = dest / kind
    out.mkdir(parents=True, exist_ok=True)
    for f in src.iterdir():
        # 서버 실행에 필요한 파일만 (다른 예제 실행 파일은 제외해 용량 절약)
        if f.is_file() and (f.name.startswith(KEEP_PREFIX) or f.suffix in (".dll", ".so") or ".so." in f.name):
            is_prog = f.suffix == ".exe" or (not win and "." not in f.name)
            if is_prog and f.name != exe:        # 다른 예제 실행 파일만 제외 (DLL·so 는 모두 유지)
                continue
            shutil.copy2(f, out / f.name, follow_symlinks=True)
    if not win:
        os.chmod(out / exe, 0o755)
    print(kind, sorted(p.name for p in out.iterdir())[:40], round(sum(p.stat().st_size for p in out.iterdir()) / 2**20, 1), "MB")
(dest / "VERSION.txt").write_text(f"llama.cpp {BUILD} (MIT License) — https://github.com/ggml-org/llama.cpp\n", encoding="utf-8")
