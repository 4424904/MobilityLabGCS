"""EVE v0.5.1 디지털 휴먼 얼굴 glb 빌더 (ICT-FaceKit MIT 기반, 변형된 정점 입력)"""
import json, struct, sys, os, numpy as np
sys.path.insert(0, "/home/claude/eve/tools/avatar")
from ict import D, EXPR, read_v, read_full
from build_glb import PARTS, PART_ID as _P, normals
PART_ID = dict(_P, eyesock_l=9, eyesock_r=9)
DROP = {"lacrimal", "eyeblend", "eyeocc"}
_cache = {}
def base():
    if "base" not in _cache:
        _cache["base"] = read_full(f"{D}/generic_neutral_mesh.obj")
    return _cache["base"]
def ident(coeffs):
    v0 = base()[0]; v = v0.copy()
    for i, c in enumerate(coeffs):
        if c:
            k = f"id{i}"
            if k not in _cache: _cache[k] = read_v(f"{D}/identity{i:03d}.obj") - v0
            v += c * _cache[k]
    return v
def expr(e):
    k = "ex_" + e
    if k not in _cache: _cache[k] = read_v(f"{D}/{e}.obj") - base()[0]
    return _cache[k]
def part_ids(n):
    part = np.zeros(n, np.int32); keep = np.zeros(n, bool)
    for nm, a, b in PARTS:
        part[a:b + 1] = PART_ID[nm]; keep[a:b + 1] = nm not in DROP
    return part, keep
EYES = {"l": ((21451, 22220), (22221, 23020)), "r": ((23021, 23790), (23791, 24590))}
def eye_frames(v):
    out = {}
    for s, ((sa, sb), (ia, ib)) in EYES.items():
        q = v[sa:sb + 1]; c = q.mean(0)
        irs = v[ia:ib + 1]; ax = irs.mean(0) - c; ax /= np.linalg.norm(ax)
        d = irs - c; rr = np.linalg.norm(d - np.outer(d @ ax, ax), axis=1).max()
        out[s] = (c, ax, rr)
    return out
def build(v, exprs, out, extra_meta=None, ycut=None):
    vb, vt, faces = base()
    part, keep = part_ids(len(v))
    uv = np.zeros((len(v), 2), np.float32); tris = []; tpart = []
    for fc in faces:
        idx = [c[0] for c in fc]
        if not all(keep[i] for i in idx): continue
        if ycut is not None and max(v[i][1] for i in idx) < ycut: continue
        for c in fc:
            if c[1] >= 0: uv[c[0]] = vt[c[1]]
        for k in range(1, len(idx) - 1):
            tris.append((idx[0], idx[k], idx[k + 1])); tpart.append(part[idx[0]])
    tris = np.array(tris, np.uint32); tpart = np.array(tpart)
    order = np.argsort(tpart, kind="stable"); tris = tris[order]; tpart = tpart[order]
    groups = []
    for p in np.unique(tpart):
        w = np.flatnonzero(tpart == p); groups.append([int(p), int(w[0] * 3), int(len(w) * 3)])
    # 눈: 홍채·흰자 정점의 시선축 기준 반경 (홍채 반경 = 1)
    eyer = np.full(len(v), -1, np.float32); eyep = np.zeros((len(v), 2), np.float32)
    for s, (c, ax, rr) in eye_frames(v).items():
        up = np.array([0, 1, 0.]); up = up - ax * (up @ ax); up /= np.linalg.norm(up); rt = np.cross(up, ax)
        ia, ib = EYES[s][1]; d = v[ia:ib + 1] - c
        eyep[ia:ib + 1] = np.stack([d @ rt, d @ up], 1) / rr
        (sa, sb), (ia, ib) = EYES[s]
        for a, b in ((sa, sb), (ia, ib)):
            d = v[a:b + 1] - c; along = d @ ax
            r = np.linalg.norm(d - np.outer(along, ax), axis=1) / rr
            eyer[a:b + 1] = np.where(along > 0, r, 9.0)
    # 속눈썹: (눈꺼풀 방향 위치, 뿌리→끝 0..1) — 셰이더에서 가닥 표현
    la, lb = 25351, 26718
    from scipy.spatial import cKDTree
    lid = v[:9409]; tr = cKDTree(lid); dist, _ = tr.query(v[la:lb + 1])
    lu = uv[la:lb + 1, 0] - np.floor(uv[la:lb + 1, 0])
    ef = eye_frames(v); cy = (ef["l"][0][1] + ef["r"][0][1]) / 2
    isl = (v[la:lb + 1, 1] > cy).astype(float)   # 위/아래 속눈썹 구분
    t = dist / np.maximum(1e-6, np.percentile(dist, 99))
    eyep[la:lb + 1] = np.stack([lu + isl * 10.0, np.clip(t, 0, 1)], 1)
    used = np.unique(tris)
    remap = -np.ones(len(v), np.int64); remap[used] = np.arange(len(used))
    T = remap[tris].astype(np.uint32)
    V = (v[used] / 100.0).astype(np.float32)
    N = normals(V, T)
    tg = []
    for e in exprs:
        dp = (expr(e)[used] / 100.0).astype(np.float32)
        dn = normals(V + dp, T) - N
        tg.append((dp, dn.astype(np.float32)))
    write(out, V, N, uv[used], part[used].astype(np.float32), eyer[used], eyep[used], T, exprs, tg, groups, extra_meta)
    return len(V), len(T)
def write(out, V, N, UV, P, E, EP, T, names, tg, groups, meta):
    bufs = []; views = []; accs = []; off = [0]
    def view(b, target=None):
        pad = (-len(b)) % 4; bufs.append(b + b"\0" * pad)
        views.append({"buffer": 0, "byteOffset": off[0], "byteLength": len(b), **({"target": target} if target else {})})
        off[0] += len(b) + pad; return len(views) - 1
    def acc(arr, comp, typ, target=34962, mm=False):
        a = {"bufferView": view(arr.tobytes(), target), "componentType": comp, "count": len(arr), "type": typ}
        if mm: a["min"] = arr.min(0).tolist(); a["max"] = arr.max(0).tolist()
        accs.append(a); return len(accs) - 1
    def sparse(t):
        nz = np.flatnonzero(np.abs(t).max(1) > 1e-6).astype(np.uint32)
        iv = view(nz.tobytes()); vv = view(t[nz].astype(np.float32).tobytes())
        accs.append({"componentType": 5126, "count": len(t), "type": "VEC3",
                     "min": np.minimum(t.min(0), 0).tolist(), "max": np.maximum(t.max(0), 0).tolist(),
                     "sparse": {"count": int(len(nz)), "indices": {"bufferView": iv, "componentType": 5125}, "values": {"bufferView": vv}}})
        return len(accs) - 1
    attrs = {"POSITION": acc(V, 5126, "VEC3", mm=True), "NORMAL": acc(N, 5126, "VEC3"), "TEXCOORD_0": acc(UV, 5126, "VEC2"),
             "_PART": acc(P.reshape(-1, 1), 5126, "SCALAR"), "_EYER": acc(E.reshape(-1, 1), 5126, "SCALAR"), "_EYEP": acc(EP, 5126, "VEC2")}
    idx = acc(T.reshape(-1), 5125, "SCALAR", 34963); accs[idx]["type"] = "SCALAR"
    prim = {"attributes": attrs, "indices": idx, "mode": 4}
    if tg: prim["targets"] = [{"POSITION": sparse(dp), "NORMAL": sparse(dn)} for dp, dn in tg]
    g = {"asset": {"version": "2.0", "generator": "MOBILITY LAB EVE digital human builder",
                   "copyright": "Face topology/expressions: ICT-FaceKit (c) 2020 USC ICT, MIT License. EVE shape & textures: MOBILITY LAB"},
         "scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"mesh": 0, "name": "EVE_face"}],
         "meshes": [{"name": "EVE_face", "primitives": [prim], "weights": [0.0] * len(tg),
                     "extras": {"targetNames": names, "groups": groups, **(meta or {})}}],
         "buffers": [{"byteLength": off[0]}], "bufferViews": views, "accessors": accs}
    js = json.dumps(g, separators=(",", ":")).encode(); js += b" " * ((-len(js)) % 4)
    b = b"".join(bufs)
    with open(out, "wb") as f:
        f.write(struct.pack("<III", 0x46546C67, 2, 28 + len(js) + len(b)))
        f.write(struct.pack("<II", len(js), 0x4E4F534A)); f.write(js)
        f.write(struct.pack("<II", len(b), 0x004E4942)); f.write(b)
