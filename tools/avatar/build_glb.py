"""EVE 얼굴 glTF 생성: ICT-FaceKit(MIT) 중립 얼굴 + 정체성(EVE 고유 얼굴형) + 표정 형태(모프 타깃)"""
import json, struct, sys, os, numpy as np
sys.path.insert(0, os.path.dirname(__file__))
from ict import D, EXPR, read_v, read_full

PARTS = [  # (이름, 시작, 끝) 정점 범위 — README 표
    ("face", 0, 9408), ("head", 9409, 11247), ("mouth", 11248, 13293), ("eyesock_l", 13294, 13677),
    ("eyesock_r", 13678, 14061), ("gums", 14062, 17038), ("teeth", 17039, 21450),
    ("sclera_l", 21451, 22220), ("iris_l", 22221, 23020), ("sclera_r", 23021, 23790), ("iris_r", 23791, 24590),
    ("lacrimal", 24591, 24998), ("eyeblend", 24999, 25046), ("eyeocc", 25047, 25350), ("lashes", 25351, 26718)]
PART_ID = {"face": 0, "head": 1, "mouth": 2, "eyesock_l": 2, "eyesock_r": 2, "gums": 3, "teeth": 4, "sclera_l": 5,
           "iris_l": 6, "sclera_r": 5, "iris_r": 6, "lacrimal": 7, "eyeblend": 7, "eyeocc": 7, "lashes": 8}
DROP = {"lacrimal", "eyeblend", "eyeocc"}          # 실사용 셰이더용 보조 메시 — 홀로그램에는 불필요

def build(id_coeffs, exprs, out, cache={}):
    if "base" not in cache:
        v, vt, faces = read_full(f"{D}/generic_neutral_mesh.obj")
        cache.update(base=(v, vt, faces))
    v0, vt, faces = cache["base"]
    v = v0.copy()
    for i, c in enumerate(id_coeffs):
        if c:
            key = f"id{i}"
            if key not in cache:
                cache[key] = read_v(f"{D}/identity{i:03d}.obj") - v0
            v += c * cache[key]
    part = np.zeros(len(v), np.float32)
    keep = np.zeros(len(v), bool)
    for n, a, b in PARTS:
        part[a:b + 1] = PART_ID[n]
        keep[a:b + 1] = n not in DROP
    # 정점마다 UV 하나 (OBJ 는 면마다 vt 가 다를 수 있음 → 첫 번째 것 사용)
    uv = np.zeros((len(v), 2), np.float32)
    tris = []
    for fc in faces:
        idx = [c[0] for c in fc]
        if not all(keep[i] for i in idx):
            continue
        for c in fc:
            if c[1] >= 0:
                uv[c[0]] = vt[c[1]]
        for k in range(1, len(idx) - 1):
            tris.append((idx[0], idx[k], idx[k + 1]))
    tris = np.array(tris, np.uint32)
    # 홍채 정점: 눈 중심에서의 거리 비율 (0=동공 중심, 1=홍채 가장자리) — 셰이더에서 동공·홍채 무늬
    eyer = np.zeros(len(v), np.float32)
    for a, b in ((22221, 23020), (23791, 24590)):
        q = v[a:b + 1]
        ctr = q[np.argmax(q[:, 2])] if False else q.mean(0)
        # 시선 축(가장 앞쪽 방향)에 수직인 평면에서의 거리
        ax = q[np.argmax(q[:, 2])] - ctr
        ax = ax / (np.linalg.norm(ax) + 1e-9)
        d = q - ctr
        r = np.linalg.norm(d - np.outer(d @ ax, ax), axis=1)
        eyer[a:b + 1] = r / r.max()
    used = np.unique(tris)
    remap = -np.ones(len(v), np.int64); remap[used] = np.arange(len(used))
    tris = remap[tris].astype(np.uint32)
    V = v[used] / 100.0          # cm → m
    N = normals(V, tris)
    targets = []
    for e in exprs:
        key = f"ex_{e}"
        if key not in cache:
            cache[key] = read_v(f"{D}/{e}.obj") - v0
        targets.append((cache[key][used] / 100.0).astype(np.float32))
    write_glb(out, V.astype(np.float32), N, uv[used], part[used], tris, exprs, targets, eyer[used])
    return len(used), len(tris)

def normals(V, T):
    n = np.zeros_like(V)
    fn = np.cross(V[T[:, 1]] - V[T[:, 0]], V[T[:, 2]] - V[T[:, 0]])
    for k in range(3):
        np.add.at(n, T[:, k], fn)
    return (n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-9)).astype(np.float32)

def write_glb(out, V, N, UV, P, T, names, targets, EYER=None):
    bufs, views, accs = [], [], []
    off = 0
    def add(arr, comp, typ, target=None, minmax=False, sparse_ok=False):
        nonlocal off
        b = arr.tobytes(); pad = (-len(b)) % 4
        bufs.append(b + b"\0" * pad)
        views.append({"buffer": 0, "byteOffset": off, "byteLength": len(b), **({"target": target} if target else {})})
        off += len(b) + pad
        a = {"bufferView": len(views) - 1, "componentType": comp, "count": len(arr) if arr.ndim > 1 else arr.size,
             "type": typ}
        if minmax:
            a["min"] = arr.min(0).tolist(); a["max"] = arr.max(0).tolist()
        accs.append(a)
        return len(accs) - 1
    pos = add(V, 5126, "VEC3", 34962, True)
    nor = add(N, 5126, "VEC3", 34962)
    tex = add(UV, 5126, "VEC2", 34962)
    prt = add(P.reshape(-1, 1).astype(np.float32), 5126, "SCALAR", 34962)
    idx = add(T.reshape(-1), 5125, "SCALAR", 34963)
    eyr = add(EYER.reshape(-1, 1).astype(np.float32), 5126, "SCALAR", 34962) if EYER is not None else None
    def add_sparse(t):
        """대부분 0 인 표정 형태는 바뀌는 정점만 저장 (파일 크기 축소)"""
        nonlocal off
        nz = np.flatnonzero(np.abs(t).max(1) > 1e-6).astype(np.uint32)
        vals = t[nz].astype(np.float32)
        def view(b):
            nonlocal off
            pad = (-len(b)) % 4
            bufs.append(b + b"\0" * pad)
            views.append({"buffer": 0, "byteOffset": off, "byteLength": len(b)})
            off += len(b) + pad
            return len(views) - 1
        iv, vv = view(nz.tobytes()), view(vals.tobytes())
        mn = np.minimum(t.min(0), 0).tolist(); mx = np.maximum(t.max(0), 0).tolist()
        accs.append({"componentType": 5126, "count": len(t), "type": "VEC3", "min": mn, "max": mx,
                     "sparse": {"count": int(len(nz)), "indices": {"bufferView": iv, "componentType": 5125},
                                "values": {"bufferView": vv}}})
        return len(accs) - 1
    tg = [{"POSITION": add_sparse(t)} for t in targets]
    prim = {"attributes": {"POSITION": pos, "NORMAL": nor, "TEXCOORD_0": tex, "_PART": prt}, "indices": idx, "mode": 4}
    if eyr is not None:
        prim["attributes"]["_EYER"] = eyr
    if tg:
        prim["targets"] = tg
    gltf = {"asset": {"version": "2.0", "generator": "MOBILITY LAB EVE avatar builder",
                      "copyright": "Face model: ICT-FaceKit (c) 2020 USC Institute for Creative Technologies, MIT License"},
            "scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"mesh": 0, "name": "EVE_face"}],
            "meshes": [{"name": "EVE_face", "primitives": [prim], "weights": [0.0] * len(tg),
                        "extras": {"targetNames": names}}],
            "buffers": [{"byteLength": off}], "bufferViews": views, "accessors": accs}
    js = json.dumps(gltf, separators=(",", ":")).encode(); js += b" " * ((-len(js)) % 4)
    bin_ = b"".join(bufs)
    with open(out, "wb") as f:
        f.write(struct.pack("<III", 0x46546C67, 2, 12 + 8 + len(js) + 8 + len(bin_)))
        f.write(struct.pack("<II", len(js), 0x4E4F534A)); f.write(js)
        f.write(struct.pack("<II", len(bin_), 0x004E4942)); f.write(bin_)

if __name__ == "__main__":
    c = json.loads(sys.argv[1]) if len(sys.argv) > 1 else []
    print(build(c, [], sys.argv[2] if len(sys.argv) > 2 else "neutral.glb"))
