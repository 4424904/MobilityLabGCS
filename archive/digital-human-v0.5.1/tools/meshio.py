"""간단한 정적 메시 glb 쓰기 (여러 메시, 정점 속성 자유)"""
import json, struct, numpy as np
def normals(V, T):
    n = np.zeros_like(V); fn = np.cross(V[T[:, 1]] - V[T[:, 0]], V[T[:, 2]] - V[T[:, 0]])
    for k in range(3): np.add.at(n, T[:, k], fn)
    return (n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)).astype(np.float32)
def write_glb(out, meshes, copyright="MOBILITY LAB EVE"):
    """meshes: [{name, attrs:{POSITION:arr, NORMAL:..., TEXCOORD_0:..., TANGENT:..., _X:...}, indices:arr, extras:{}}]"""
    bufs, views, accs = [], [], []; off = [0]
    def acc(arr, target):
        arr = np.ascontiguousarray(arr); b = arr.tobytes(); pad = (-len(b)) % 4
        bufs.append(b + b"\0" * pad); views.append({"buffer": 0, "byteOffset": off[0], "byteLength": len(b), "target": target}); off[0] += len(b) + pad
        comp = 5125 if arr.dtype == np.uint32 else 5126
        typ = {1: "SCALAR", 2: "VEC2", 3: "VEC3", 4: "VEC4"}[1 if arr.ndim == 1 else arr.shape[1]]
        a = {"bufferView": len(views) - 1, "componentType": comp, "count": len(arr), "type": typ}
        if target == 34962 and typ == "VEC3": a["min"] = arr.min(0).tolist(); a["max"] = arr.max(0).tolist()
        accs.append(a); return len(accs) - 1
    gm, nodes = [], []
    for m in meshes:
        at = {k: acc(np.asarray(v, np.float32), 34962) for k, v in m["attrs"].items()}
        ix = acc(np.asarray(m["indices"], np.uint32).reshape(-1), 34963)
        gm.append({"name": m["name"], "primitives": [{"attributes": at, "indices": ix, "mode": 4}], "extras": m.get("extras", {})})
        nodes.append({"mesh": len(gm) - 1, "name": m["name"]})
    g = {"asset": {"version": "2.0", "generator": "MOBILITY LAB EVE", "copyright": copyright}, "scene": 0,
         "scenes": [{"nodes": list(range(len(nodes)))}], "nodes": nodes, "meshes": gm,
         "buffers": [{"byteLength": off[0]}], "bufferViews": views, "accessors": accs}
    js = json.dumps(g, separators=(",", ":")).encode(); js += b" " * ((-len(js)) % 4); b = b"".join(bufs)
    with open(out, "wb") as f:
        f.write(struct.pack("<III", 0x46546C67, 2, 28 + len(js) + len(b))); f.write(struct.pack("<II", len(js), 0x4E4F534A)); f.write(js)
        f.write(struct.pack("<II", len(b), 0x004E4942)); f.write(b)
