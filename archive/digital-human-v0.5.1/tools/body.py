"""상반신 + 의상 (MakeHuman CC0 몸 기반): 팔 내리기, ICT 머리에 맞춰 배치, 의상 메시 생성"""
import numpy as np, mhbody, meshio, trimesh
S = 10.6
def sstep(a, b, x): t = np.clip((x - a) / (b - a), 0, 1); return t * t * (3 - 2 * t)
def rotz(p, c, ang):
    c_, s_ = np.cos(ang), np.sin(ang); d = p - c
    return np.stack([c[0] + c_ * d[:, 0] - s_ * d[:, 1], c[1] + s_ * d[:, 0] + c_ * d[:, 1], p[:, 2]], 1)
def body_mesh(arm_deg=34, shoulder_drop=0.10, narrow=0.95):
    V, F, G, VT, FT = mhbody.load_obj()
    V = mhbody.target(V, "macrodetails/asian-female-young")
    tri = []
    for f, g in zip(F, G):
        if g != "body": continue
        for k in range(1, len(f) - 1): tri.append((f[0], f[k], f[k + 1]))
    T = np.array(tri)
    sh = np.array([1.44, 3.684, 0.198]); el = np.array([2.923, 2.073, 0.238]); ax = (el - sh) / np.linalg.norm(el - sh)
    for sgn in (1, -1):
        c = sh * [sgn, 1, 1]; a = ax * [sgn, 1, 1]
        t = (V - c) @ a
        w = sstep(-0.3, 0.5, t) * (V[:, 0] * sgn > 0.5)
        R = rotz(V, c, -sgn * np.deg2rad(arm_deg))
        V = V + w[:, None] * (R - V)
    P = (V - [0, 4.6, 0.23]) * S + [0, -9.5, -0.06]
    # 여성스러운 어깨: 좁히고 바깥쪽을 살짝 내림
    P[:, 0] *= narrow
    ax_ = np.abs(P[:, 0]); P[:, 1] -= shoulder_drop * np.clip(ax_ - 5, 0, 15) * sstep(-30, -14, P[:, 1])
    m = trimesh.Trimesh(P, T, process=True)
    m = m.slice_plane([0, -64, 0], [0, 1, 0])
    m = m.subdivide_loop(1)
    trimesh.smoothing.filter_taubin(m, lamb=0.5, nu=-0.53, iterations=10)
    return m
def garment(m, top_y, inflate=0.45, collar=1.0, collar_from=-14.5, roll=0.8):
    P = m.vertices.copy(); N = m.vertex_normals.copy()
    neck = sstep(collar_from, collar_from + 3.5, P[:, 1])
    Q = P + N * (inflate + collar * neck)[:, None]
    g = trimesh.Trimesh(Q, m.faces, process=False)
    g = g.slice_plane([0, top_y, 0], [0, -1, 0])
    # 깃 윗단 두께(접힌 단): 경계 고리를 안쪽으로 접기
    V = g.vertices; F = g.faces
    edges = g.edges_sorted; uniq, cnt = np.unique(edges, axis=0, return_counts=True)
    bnd = uniq[cnt == 1]
    top = bnd[(V[bnd][:, :, 1].min(1) > top_y - 0.6)]
    if len(top):
        ids = np.unique(top); c = V[ids][:, [0, 2]].mean(0)
        newi = {i: len(V) + k for k, i in enumerate(ids)}
        add = []
        for i in ids:
            p = V[i].copy(); d = p[[0, 2]] - c; d /= np.linalg.norm(d) + 1e-9
            p[[0, 2]] -= d * roll; p[1] -= 0.5; add.append(p)
        V = np.vstack([V, add]); nf = []
        for a, b in top: nf += [[a, b, newi[b]], [a, newi[b], newi[a]]]
        F = np.vstack([F, nf])
    return trimesh.Trimesh(V, F, process=False)
def export(g, out):
    V = (g.vertices / 100).astype(np.float32); T = g.faces.astype(np.uint32)
    meshio.write_glb(out, [{"name": "outfit", "attrs": {"POSITION": V, "NORMAL": meshio.normals(V, T)}, "indices": T}],
                     "Body base: MakeHuman (CC0 1.0). Outfit geometry: MOBILITY LAB")
if __name__ == "__main__":
    m = body_mesh(); g = garment(m, -8.6); export(g, "web/body_test.glb"); print(g.vertices.shape, g.faces.shape)
