# PyInstaller 설정 — EVE 실행 파일 (onedir)
# 설정(config)과 RVC 작업자(tools)는 실행 파일 옆에 두어 사용자가 고칠 수 있게 합니다.
a = Analysis(
    ["run_eve.py"],
    pathex=["."],
    datas=[("eve/web", "eve/web")],
    hiddenimports=["uvicorn.logging", "uvicorn.loops.auto", "uvicorn.protocols.http.auto",
                   "uvicorn.protocols.websockets.auto", "uvicorn.lifespan.on", "pymavlink.dialects.v20.ardupilotmega"],
    excludes=["torch", "tkinter", "matplotlib", "pytest", "PIL", "lxml", "cryptography", "numpy", "playwright", "pandas", "scipy"],
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="EVE", console=True, icon=None)
coll = COLLECT(exe, a.binaries, a.datas, name="EVE")
