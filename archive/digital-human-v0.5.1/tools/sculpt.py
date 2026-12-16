"""EVE 얼굴 조형: ICT 정체성 + 대칭 가우시안 조형 핸들 (cm 단위, ICT 좌표: x 좌우, y 위, z 앞)"""
import numpy as np, json, build
LM = json.load(open("/home/claude/ictfk/FaceXModel/vertex_indices.json"))["idx_to_landmark_verts"]
RIGID = {"eye_l": (21451, 23020), "eye_r": (23021, 24590), "teeth": (17039, 21450), "gums": (14062, 17038)}
def field(v, handles, ref):
    """handles: [(center xyz, radius, disp xyz, mirror)] — center/disp 는 cm. ref: 가중치 계산용 기준 정점"""
    d = np.zeros_like(v)
    for h in handles:
        c, r, disp = np.array(h[0], float), float(h[1]), np.array(h[2], float)
        sc = np.array(h[3], float) if len(h) > 3 else np.ones(3)
        for sgn in ((1, -1) if abs(c[0]) > 1e-6 else (1,)):
            cc = c * [sgn, 1, 1]; dd = disp * [sgn, 1, 1]
            w = np.exp(-np.sum(((ref - cc) / (r * sc)) ** 2, 1))
            d += w[:, None] * dd
    return d
def apply(v, handles, eye_scale=1.0):
    ref = v.copy()
    H = [h for h in handles if not isinstance(h[2], str)]
    d = field(v, H, ref)
    # 확대 핸들: (중심, 반경, "scale", 배율) — 화면 평면(x,y)으로만
    for h in handles:
        if isinstance(h[2], str):
            c, r, k = np.array(h[0], float), float(h[1]), float(h[3])
            for sgn in ((1, -1) if abs(c[0]) > 1e-6 else (1,)):
                cc = c * [sgn, 1, 1]; w = np.exp(-np.sum(((ref - cc) / r) ** 2, 1))
                dd = (ref - cc) * (k - 1); dd[:, 2] = 0
                d += w[:, None] * dd
    for nm, (a, b) in RIGID.items():
        d[a:b + 1] = d[a:b + 1].mean(0)
    out = v + d
    if eye_scale != 1.0:
        for a, b in (RIGID["eye_l"], RIGID["eye_r"]):
            q = out[a:b + 1]; c = q.mean(0); out[a:b + 1] = c + (q - c) * eye_scale
    return out
def lm(v): return v[LM]
