import json, sys
sys.path.insert(0, "/home/claude/avatar_build")
from build_glb import build
from ict import EXPR
USE = [e for e in EXPR if not e.startswith(("cheekPuff", "jawLeft", "jawRight", "mouthLeft", "mouthRight", "mouthShrug", "mouthRollUpper"))]
c = json.load(open("/home/claude/avatar_build/ids/variants.json"))["D"]
print(len(USE), build(c, USE, sys.argv[1]))
json.dump({"identity": "ids/variants.json:D", "coeffs": c, "targets": USE}, open(sys.argv[1] + ".json", "w"), indent=1)
