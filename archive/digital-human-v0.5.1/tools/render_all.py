"""A·B·C 시안 전체 빌드 + 렌더: 정면 / 45도 / 미소 / 적색 홀로그램"""
import json, subprocess, sys, cand, skin, hair, body as B
from PIL import Image, ImageDraw, ImageFont
EX = ['mouthSmile_L','mouthSmile_R','cheekSquint_L','cheekSquint_R','eyeSquint_L','eyeSquint_R','eyeBlink_L','eyeBlink_R','jawOpen',
      'mouthUpperUp_L','mouthUpperUp_R','mouthLowerDown_L','mouthLowerDown_R','mouthDimple_L','mouthDimple_R','browDown_L','browDown_R','browInnerUp_L','browInnerUp_R']
OUTFIT = {"A": dict(top=-10.6, mat=dict(kind="outfit", rib=1.0)),
          "B": dict(top=-9.8, mat=dict(kind="outfit", rib=0.0, roughness=0.55, sheen=0.3, clearcoat=0.12, color=[0.006, 0.006, 0.008])),
          "C": dict(top=-11.2, mat=dict(kind="outfit", rib=0.45, roughness=0.9, sheen=0.6))}
IRIS = {"A": [0.11, 0.05, 0.022], "B": [0.08, 0.035, 0.018], "C": [0.13, 0.065, 0.03]}
SMILE = {"A": {"mouthSmile_L": .5, "mouthSmile_R": .5, "cheekSquint_L": .3, "cheekSquint_R": .3, "eyeSquint_L": .2, "eyeSquint_R": .2},
         "B": {"mouthSmile_L": .38, "mouthSmile_R": .42, "cheekSquint_L": .2, "cheekSquint_R": .25, "eyeSquint_L": .15, "eyeSquint_R": .15},
         "C": {"mouthSmile_L": .7, "mouthSmile_R": .7, "cheekSquint_L": .45, "cheekSquint_R": .45, "eyeSquint_L": .3, "eyeSquint_R": .3, "mouthUpperUp_L": .15, "mouthUpperUp_R": .15, "jawOpen": .06}}
def build(n):
    v = cand.shape(n); cand.make(n, f"web/cand_{n}.glb", EX)
    skin.make(n, v, f"web/tex_{n}")
    bm = B.garment(B.body_mesh(), OUTFIT[n]["top"]); B.export(bm, f"web/body_{n}.glb")
    hair.build_hair(n, v, bm, f"web/hair_{n}.glb")
def job(n, prefix="/home/claude/dh/out/final_"):
    st = {"face": f"cand_{n}.glb", "iris": IRIS[n], "tex": {"albedo": f"tex_{n}_albedo.png", "normal": f"tex_{n}_normal.png", "rough": f"tex_{n}_rough.png"},
          "extra": [{"url": f"body_{n}.glb", **OUTFIT[n]["mat"]}, {"url": f"hair_{n}.glb", "kind": "hair"}]}
    F = {"y": 0.0, "h": 0.40}
    shots = [{"pose": {"frame": F}, "out": f"{prefix}{n}_1_front.jpg"},
             {"pose": {"frame": F, "yaw": -40}, "out": f"{prefix}{n}_2_45.jpg"},
             {"pose": {"frame": F, "morph": SMILE[n]}, "out": f"{prefix}{n}_3_smile.jpg"},
             {"pose": {"frame": F, "holo": 1}, "out": f"{prefix}{n}_4_holo.jpg"},
             {"pose": {"frame": F, "holo": 1, "alert": 1, "morph": {"browDown_L": .45, "browDown_R": .45, "eyeSquint_L": .25, "eyeSquint_R": .25}}, "out": f"{prefix}{n}_5_alert.jpg"}]
    return {"setup": st, "wait": 4000, "shots": shots}
if __name__ == "__main__":
    names = sys.argv[1:] or ["A", "B", "C"]
    if "--norender" not in names:
        pass
    for n in [x for x in names if not x.startswith("-")]:
        if "--nobuild" not in names: build(n)
    jobs = [job(n) for n in names if not n.startswith("-")]
    json.dump({"w": 800, "h": 1000, "jobs": jobs}, open("/tmp/jall.json", "w"))
    subprocess.run(["timeout", "900", "python3", "shoot.py", "/tmp/jall.json"])
