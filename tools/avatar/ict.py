"""ICT-FaceKit (MIT) OBJ 읽기 — numpy 만 사용"""
import numpy as np, json, os
D = "/home/claude/ictfk/FaceXModel"
def read_v(path):
    vs = []
    with open(path) as f:
        for l in f:
            if l.startswith("v "):
                p = l.split(); vs.append((float(p[1]), float(p[2]), float(p[3])))
    return np.array(vs, np.float32)
def read_full(path):
    vs, vts, faces = [], [], []
    with open(path) as f:
        for l in f:
            if l.startswith("v "):
                p = l.split(); vs.append((float(p[1]), float(p[2]), float(p[3])))
            elif l.startswith("vt "):
                p = l.split(); vts.append((float(p[1]), float(p[2])))
            elif l.startswith("f "):
                faces.append([tuple(int(x) - 1 if x else -1 for x in (c.split("/") + [""])[:2]) for c in l.split()[1:]])
    return np.array(vs, np.float32), np.array(vts, np.float32), faces
cfg = json.load(open(f"{D}/vertex_indices.json"))
EXPR = cfg["expressions"]
