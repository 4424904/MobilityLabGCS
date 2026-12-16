"""EVE 머리카락: 가이드 성장(중력·두피/몸 충돌) → 헤어 카드 메시 + 가닥 텍스처 (모두 절차적 생성)"""
import numpy as np, trimesh, cv2, meshio, json, sys
HC = np.array([0, 4.5, 1.6])
def sstep(a, b, x): t = np.clip((x - a) / (b - a), 0, 1); return t * t * (3 - 2 * t)
def hairline_y(phi):
    a = np.abs(phi)
    return np.interp(a, [0, 0.55, 0.95, 1.25, 1.55, 1.85, 2.2, 2.7, np.pi], [9.6, 9.1, 6.8, 4.2, 5.6, 4.6, 0.5, -3.5, -5.0])
def head_mesh(v):
    import build
    vb, vt, faces = build.base(); tris = []
    for fc in faces:
        idx = [c[0] for c in fc]
        if max(idx) > 11247: continue
        for k in range(1, len(idx) - 1): tris.append((idx[0], idx[k], idx[k + 1]))
    return trimesh.Trimesh(v[:11248], np.array(tris), process=False)
def push_out(P, mesh, off, mask=None):
    off = np.broadcast_to(np.asarray(off, float), (len(P),))
    idx = np.arange(len(P)) if mask is None else np.flatnonzero(mask)
    P = P.copy(); bad_all = np.zeros(len(P), bool)
    if len(idx) == 0: return P, bad_all
    cp, d, tid = trimesh.proximity.closest_point(mesh, P[idx])
    n = mesh.face_normals[tid]; s = np.einsum("ij,ij->i", P[idx] - cp, n)
    bad = (s < off[idx]) & (d < 6.0)
    P[idx[bad]] = cp[bad] + n[bad] * off[idx][bad][:, None]; bad_all[idx[bad]] = True
    return P, bad_all
STYLES = {
 # part: 가르마 x 위치(cm, +는 EVE 왼쪽), length: 길이(cm), front: 앞으로 넘기는 비율, wave: 끝 웨이브, bangs: 앞머리 종류
 "A": dict(part=2.2, length=44, front=0.25, wave=0.0, bangs="none", n=3200, volume=0.5, seed=1),
 "B": dict(part=0.0, length=50, front=0.12, wave=0.0, bangs="none", n=3200, volume=0.3, seed=2),
 "C": dict(part=0.0, length=42, front=0.3, wave=1.0, bangs="seethrough", n=3400, volume=0.7, seed=3),
}
def roots(hm, n, rng):
    F = hm.faces; V = hm.vertices
    c = V[F].mean(1); phi = np.arctan2(c[:, 0], c[:, 2] - HC[2])
    ok = c[:, 1] > hairline_y(phi) + 0.15
    ok &= ~((c[:, 1] < 0.5) & (np.abs(np.arctan2(c[:, 0], c[:, 2] - HC[2])) < 2.3))   # 목 옆 잔털 제외
    ok &= ~((np.abs(c[:, 0]) > 6.8) & (c[:, 1] < 6.2) & (c[:, 1] > -2.5) & (c[:, 2] > -3.5) & (c[:, 2] < 2.5))  # 귀
    fid = np.flatnonzero(ok); area = hm.area_faces[fid]; pick = rng.choice(fid, n, p=area / area.sum())
    r = rng.random((n, 2)); m = r.sum(1) > 1; r[m] = 1 - r[m]
    T = V[F[pick]]; P = T[:, 0] + r[:, :1] * (T[:, 1] - T[:, 0]) + r[:, 1:] * (T[:, 2] - T[:, 0])
    return P, hm.face_normals[pick]
def grow(st, hm, body, rng, n_seg=48):
    n = st["n"]; P0, N0 = roots(hm, n, rng)
    phi = np.arctan2(P0[:, 0], P0[:, 2] - HC[2])
    front_zone = (P0[:, 1] > 8.6) & (np.abs(phi) < 0.75) & (P0[:, 2] > 4.0)
    L = st["length"] * (0.82 + 0.25 * rng.random(n))
    # 가르마에서 멀어지는 방향 + 정수리에서 멀어지는 방향
    side = np.sign(P0[:, 0] - st["part"] + 1e-3)
    crown = np.array([st["part"] * 0.5, 12.0, -3.2])
    away = P0 - crown; away[:, 1] *= 0.2
    d = 0.9 * np.stack([side, -0.35 * np.ones(n), 0.15 * np.ones(n)], 1) + 0.6 * away / np.linalg.norm(away, axis=1, keepdims=True)
    # 뒤통수는 아래로
    back = sstep(-1.0, -4.5, P0[:, 2]); d = d * (1 - back[:, None]) + back[:, None] * np.array([0, -1, -0.3])
    bangs = np.zeros(n, bool)
    if st["bangs"] != "none":
        bz = front_zone & (np.abs(P0[:, 0] - (st["part"] if st["bangs"] == "curtain_side" else 0)) < (3.6 if st["bangs"] == "seethrough" else 4.5))
        bangs = bz & (rng.random(n) < (0.6 if st["bangs"] == "seethrough" else 0.5))
        if st["bangs"] == "seethrough": L[bangs] = 8.5 + 3.0 * rng.random(bangs.sum())
        else: L[bangs] = 15 + 4 * rng.random(bangs.sum())
        d[bangs] = np.array([0, -0.2, 1.0]) + (0.9 if st["bangs"] == "seethrough" else 0.6) * np.stack([np.sign(P0[bangs, 0] + 1e-3), 0 * side[bangs], 0 * side[bangs]], 1)
    d = d - N0 * (d * N0).sum(1, keepdims=True) * 0.85 + N0 * 0.25
    d /= np.linalg.norm(d, axis=1, keepdims=True)
    to_front = (rng.random(n) < st["front"]) & (np.abs(phi) < 1.9) & ~bangs
    pts = [P0 + N0 * 0.12]; P = pts[0].copy(); seg = L / n_seg
    vol = st["volume"]
    for k in range(1, n_seg + 1):
        t = k / n_seg
        g = np.array([0, -1.0, 0])
        # 아래로 갈수록 앞/뒤로 나눔
        below = sstep(-6, -14, P[:, 1])
        fb = np.where(to_front, 0.55, -0.45)
        steer = np.stack([0.25 * np.sign(P[:, 0]) * below * (~bangs), np.zeros(n), fb * below], 1)
        stiff = np.where(bangs, 0.92, 0.80)
        gw = np.where(bangs, 0.10 + 0.5 * t, 0.24)
        d = d * stiff[:, None] + g * gw[:, None] + steer * 0.18
        if st["bangs"] == "seethrough":
            # 커튼 앞머리: 가운데 가르마에서 눈썹 높이로 내려오며 양옆으로 갈라짐
            cs = bangs[:, None] * np.stack([np.sign(P[:, 0] + 1e-3) * (0.15 + 0.5 * t), np.zeros(n), -0.1 * t * np.ones(n)], 1)
            d = d + cs
        if st["bangs"] == "curtain_side":
            # 옆으로 쓸어 넘기는 앞머리: 아래로 갈수록 얼굴 바깥쪽으로
            cs = bangs[:, None] * np.stack([np.sign(P[:, 0] - st["part"] * 0.3 + 1e-3) * 0.25 * t, np.zeros(n), -0.15 * t * np.ones(n)], 1)
            d = d + cs
        # 얼굴 앞을 가리지 않게: 얼굴 높이에서 귀 앞쪽 머리는 옆·뒤로
        face_lvl = sstep(10.5, 7.5, P[:, 1]) * sstep(-16, -9, P[:, 1]) * (~bangs)
        infront = sstep(-1.0, 3.0, P[:, 2]) * sstep(9.5, 6.5, np.abs(P[:, 0]))
        # 이마 위에서 옆으로 넘어가는 머리는 위로 볼륨을 주며 넘어가게
        fh = sstep(8.5, 11.0, P[:, 1]) * sstep(4.0, 7.0, P[:, 2]) * (~bangs) * sstep(0.2, 0.0, t)
        d = d + fh[:, None] * np.array([0, 0.12, 0.05])
        # 얼굴 윤곽 바깥으로만 (뒤로 넘기지 않음 → 관자놀이·귀를 덮으며 얼굴 옆선을 감쌈)
        hw = np.interp(P[:, 1], [-12, -6, -2, 2, 6, 9, 11], [5.0, 6.2, 7.0, 7.6, 7.8, 7.0, 5.0]) + 0.6
        inside = sstep(0.0, 1.5, hw - np.abs(P[:, 0])) * sstep(1.0, 4.0, P[:, 2]) * (~bangs)
        k_ = inside[:, None]
        P = P + k_ * np.stack([np.sign(P[:, 0] + 1e-3), np.zeros(n), np.zeros(n)], 1) * np.clip(hw - np.abs(P[:, 0]), 0, None)[:, None] * 0.6
        d = d + k_ * np.stack([np.sign(P[:, 0] + 1e-3) * 0.5, np.zeros(n), -0.1 * np.ones(n)], 1)
        d /= np.linalg.norm(d, axis=1, keepdims=True)
        P = P + d * seg[:, None]
        P, hit = push_out(P, hm, 0.25 + vol * 0.9 * (1 - t) * (~bangs) + 0.35 * bangs, P[:, 1] > -11)
        if body is not None and k > 6:
            P, hitb = push_out(P, body, 0.35, P[:, 1] < -6)
        pts.append(P.copy())
    S = np.stack(pts, 1)  # n, K, 3
    for _ in range(4):   # 꺾임 완화
        S[:, 1:-1] = S[:, 1:-1] * 0.5 + (S[:, :-2] + S[:, 2:]) * 0.25
    if st["wave"] > 0:
        K = S.shape[1]; t = np.linspace(0, 1, K)
        amp = st["wave"] * 0.8 * sstep(0.35, 0.8, t)[None, :, None] * (~bangs)[:, None, None]
        ph = rng.random(n)[:, None] * 6.28
        tan = np.gradient(S, axis=1); tan /= np.linalg.norm(tan, axis=2, keepdims=True) + 1e-9
        rad = S - HC; rad[..., 1] = 0; rad /= np.linalg.norm(rad, axis=2, keepdims=True) + 1e-9
        sidev = np.cross(tan, rad)
        wv = np.sin(t[None, :] * L[:, None] / 7.5 * 6.28 + ph)[..., None]
        S = S + sidev * wv * amp + rad * np.abs(wv) * amp * 0.4
    return S, L, bangs
def cards(S, L, bangs, rng, width=0.85, variants=4):
    n, K, _ = S.shape
    V, UV, T, AO = [], [], [], []
    tan = np.gradient(S, axis=1); tan /= np.linalg.norm(tan, axis=2, keepdims=True) + 1e-9
    rad = S - HC; rad /= np.linalg.norm(rad, axis=2, keepdims=True) + 1e-9
    side = np.cross(tan, rad); side /= np.linalg.norm(side, axis=2, keepdims=True) + 1e-9
    t = np.linspace(0, 1, K)
    base = 0
    for i in range(n):
        w = width * (0.7 + 0.6 * rng.random()) * (0.4 if bangs[i] else 1.0) * (1 - 0.55 * t ** 1.5)
        # 카드를 반지름 방향으로 살짝 비틀어 입체감
        tw = (rng.random() - 0.5) * 0.6
        sd = side[i] * np.cos(tw) + rad[i] * np.sin(tw)
        a = S[i] - sd * w[:, None] / 2; b = S[i] + sd * w[:, None] / 2
        V.append(np.stack([a, b], 1).reshape(-1, 3))
        col = rng.integers(variants); u0, u1 = col / variants, (col + 1) / variants
        vv = t * 0.98 + 0.01
        UV.append(np.stack([np.stack([np.full(K, u0), vv], 1), np.stack([np.full(K, u1), vv], 1)], 1).reshape(-1, 2))
        AO.append(np.repeat(t, 2))
        q = base + np.arange(K - 1) * 2
        T.append(np.stack([np.stack([q, q + 1, q + 2], 1), np.stack([q + 1, q + 3, q + 2], 1)], 1).reshape(-1, 3))
        base += 2 * K
    return np.concatenate(V), np.concatenate(UV), np.concatenate(T), np.concatenate(AO)
def atlas(path, W=1024, H=2048, variants=4, seed=5):
    rng = np.random.default_rng(seed)
    img = np.zeros((H, W, 4), np.float32)
    cw = W // variants
    for k in range(variants):
        x0 = k * cw
        for s in range(int(cw * 0.9)):
            x = x0 + 4 + rng.random() * (cw - 8)
            end = H * (0.55 + 0.45 * rng.random() ** 0.5); start = rng.random() * H * 0.03
            ys = np.linspace(start, end, 40)
            xs = x + np.cumsum(rng.normal(0, 0.6, 40)) * 0.6
            xs = np.clip(xs, x0 + 1, x0 + cw - 2)
            br = 0.55 + 0.45 * rng.random(); al = 0.55 + 0.45 * rng.random()
            pts = np.round(np.stack([xs, ys], 1) * 4).astype(np.int32)
            lay = np.zeros((H, W), np.float32)
            cv2.polylines(lay, [pts], False, 1.0, 1 + (rng.random() < 0.3), cv2.LINE_AA, shift=2)
            taper = np.clip((end - np.arange(H)) / (0.12 * H), 0, 1)[:, None]
            lay *= taper * al
            img[..., 3] = np.maximum(img[..., 3], lay)
            img[..., 0] = np.maximum(img[..., 0], lay / max(al, 1e-3) * br)
        # 카드 가장자리 부드럽게
        u = (np.arange(cw) + 0.5) / cw; edge = sstep(0.0, 0.12, u) * sstep(1.0, 0.88, u)
        img[:, x0:x0 + cw, 3] *= edge[None, :]
    rgb = np.clip(img[..., 0:1].repeat(3, 2) * 255, 0, 255)
    a = np.clip(img[..., 3:] * 1.25 * 255, 0, 255)
    out = np.concatenate([rgb, a], 2).astype(np.uint8)
    cv2.imwrite(path, cv2.cvtColor(out, cv2.COLOR_RGBA2BGRA))
def build_hair(name, v, body, out):
    st = STYLES[name]; rng = np.random.default_rng(st["seed"])
    hm = head_mesh(v)
    S, L, bangs = grow(st, hm, body, rng)
    V, UV, T, AO = cards(S, L, bangs, rng)
    rad = V - HC; low = sstep(2, -6, V[:, 1]); rad[:, 1] *= (1 - low); rad /= np.linalg.norm(rad, axis=1, keepdims=True)
    cn = meshio.normals((V / 100).astype(np.float32), T.astype(np.int64))
    cn = cn * np.sign((cn * rad).sum(1, keepdims=True) + 1e-6)
    NN = rad * 0.75 + cn * 0.25; NN = (NN / np.linalg.norm(NN, axis=1, keepdims=True)).astype(np.float32)
    V = (V / 100).astype(np.float32)
    meshio.write_glb(out, [{"name": "hair", "attrs": {"POSITION": V, "NORMAL": NN,
                       "TEXCOORD_0": UV.astype(np.float32), "_AO": AO.astype(np.float32)}, "indices": T}], "Hair: MOBILITY LAB (procedural)")
    return len(V), len(T)
if __name__ == "__main__":
    import cand, body as B, time
    atlas("web/hair_atlas.png")
    for n in sys.argv[1:]:
        t0 = time.time(); v = cand.shape(n)
        bm = B.garment(B.body_mesh(), -8.6)
        print(n, build_hair(n, v, bm, f"web/hair_{n}.glb"), round(time.time() - t0, 1))
