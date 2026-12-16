"""MakeHuman(CC0) 기본 몸 + asian-female-young 타깃 → 상반신"""
import numpy as np
MH = "/home/claude/dh/mh/makehuman/data"
def load_obj():
    V, F, G = [], [], []; g = None; VT = []; FT = []
    for l in open(f"{MH}/3dobjs/base.obj"):
        if l.startswith("v "): V.append([float(x) for x in l.split()[1:4]])
        elif l.startswith("vt "): VT.append([float(x) for x in l.split()[1:3]])
        elif l.startswith("g "): g = l.split()[1]
        elif l.startswith("f "):
            c = [x.split("/") for x in l.split()[1:]]
            F.append([int(x[0]) - 1 for x in c]); FT.append([int(x[1]) - 1 if len(x) > 1 and x[1] else -1 for x in c]); G.append(g)
    return np.array(V), F, G, np.array(VT), FT
def target(V, name, w=1.0):
    V = V.copy()
    for l in open(f"{MH}/targets/{name}.target"):
        if not l.strip() or l.startswith("#"): continue
        p = l.split(); V[int(p[0])] += w * np.array([float(p[1]), float(p[2]), float(p[3])])
    return V
if __name__ == "__main__":
    V, F, G, VT, FT = load_obj()
    print(len(V), len(F), sorted(set(G))[:30])
    V2 = target(V, "macrodetails/asian-female-young")
    body = sorted({i for f, g in zip(F, G) if g.startswith("body") for i in f})
    B = V2[body]; print("body bbox", B.min(0), B.max(0))
