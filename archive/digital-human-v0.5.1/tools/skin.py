"""EVE 피부·메이크업 텍스처 생성 (UV 2048) — 알베도(sRGB), 노멀, 거칠기. 전부 절차적 생성 (외부 사진 없음)"""
import numpy as np, subprocess, struct, cv2, json, sys
import build, sculpt
from scipy.ndimage import gaussian_filter
S = 2048
def face_tris():
    v, vt, faces = build.base()
    cu, ci = [], []
    for fc in faces:
        idx = [c[0] for c in fc]
        if max(idx) > 9408 or any(c[1] < 0 for c in fc): continue
        for k in range(1, len(fc) - 1):
            for c in (fc[0], fc[k], fc[k + 1]): cu.append(vt[c[1]]); ci.append(c[0])
    return np.array(cu, np.float32), np.array(ci)
def rasterize(vpos):
    cu, ci = face_tris(); n = len(ci)
    with open("/tmp/rin.bin", "wb") as f:
        f.write(struct.pack("<ii", n, n // 3)); f.write(cu.astype(np.float32).tobytes())
        f.write(vpos[ci].astype(np.float32).tobytes()); f.write(np.arange(n, dtype=np.int32).tobytes())
    subprocess.run(["/home/claude/dh/c/rast", str(S), "/tmp/rin.bin", "/tmp/rout.bin"], check=True)
    a = np.fromfile("/tmp/rout.bin", np.float32).reshape(S, S, 4)
    return a[..., :3], a[..., 3] > 0
# --- 3D 값 노이즈 ---
def _h(ix, iy, iz):
    h = (ix * 73856093) ^ (iy * 19349663) ^ (iz * 83492791)
    h = (h ^ (h >> 13)) * 1274126177
    return ((h ^ (h >> 16)) & 0xFFFF).astype(np.float32) / 65535.0
def vnoise(p, f):
    q = p * f; i = np.floor(q).astype(np.int64); t = q - i; t = t * t * (3 - 2 * t)
    x, y, z = i[..., 0], i[..., 1], i[..., 2]; tx, ty, tz = t[..., 0], t[..., 1], t[..., 2]
    def L(a, b, w): return a + (b - a) * w
    c = [[[_h(x + dx, y + dy, z + dz) for dz in (0, 1)] for dy in (0, 1)] for dx in (0, 1)]
    return L(L(L(c[0][0][0], c[0][0][1], tz), L(c[0][1][0], c[0][1][1], tz), ty),
             L(L(c[1][0][0], c[1][0][1], tz), L(c[1][1][0], c[1][1][1], tz), ty), tx)
def fbm(p, f, o=4):
    s, a, n = 0, 0.5, 0
    for k in range(o): s += a * vnoise(p + k * 17.3, f * 2 ** k); n += a; a *= .5
    return s / n
def sstep(a, b, x): t = np.clip((x - a) / (b - a), 0, 1); return t * t * (3 - 2 * t)
def seg_dist(P, pts):
    """점들(…,2) 에서 폴리라인 pts(n,2) 까지 거리, 그리고 진행 매개변수 0..1"""
    best = np.full(P.shape[:-1], 1e9, np.float32); par = np.zeros(P.shape[:-1], np.float32)
    L = np.r_[0, np.cumsum(np.linalg.norm(np.diff(pts, axis=0), axis=1))]; tot = L[-1]
    for i in range(len(pts) - 1):
        a, b = pts[i], pts[i + 1]; ab = b - a; t = np.clip(((P - a) @ ab) / (ab @ ab), 0, 1)
        d = np.linalg.norm(P - (a + t[..., None] * ab), axis=-1)
        m = d < best; best[m] = d[m]; par[m] = ((L[i] + t * np.linalg.norm(ab)) / tot)[m]
    return best, par
LOOK = {
 # 피부톤·메이크업 (sRGB 0..1)
 "A": dict(skin=(0.93, 0.80, 0.72), lip=(0.74, 0.36, 0.38), lip_a=0.75, lip_grad=0.25, shadow=(0.62, 0.48, 0.42), shadow_a=0.35,
           liner=0.85, wing=0.15, blush=(0.92, 0.58, 0.56), blush_a=0.16, brow=(0.20, 0.15, 0.12), brow_thick=0.62, brow_arch=0.1, gloss=0.35),
 "B": dict(skin=(0.92, 0.79, 0.71), lip=(0.55, 0.12, 0.17), lip_a=0.9, lip_grad=0.0, shadow=(0.42, 0.28, 0.28), shadow_a=0.6,
           liner=1.0, wing=0.7, blush=(0.85, 0.52, 0.50), blush_a=0.12, brow=(0.14, 0.11, 0.10), brow_thick=0.62, brow_arch=0.3, gloss=0.25),
 "C": dict(skin=(0.95, 0.82, 0.74), lip=(0.86, 0.45, 0.43), lip_a=0.7, lip_grad=0.6, shadow=(0.80, 0.56, 0.50), shadow_a=0.3,
           liner=0.6, wing=0.05, blush=(0.98, 0.62, 0.58), blush_a=0.22, brow=(0.24, 0.18, 0.14), brow_thick=0.6, brow_arch=0.05, gloss=0.18),
}
def make(name, vpos, out):
    lk = LOOK[name]; P, M = rasterize(vpos); L3 = vpos[sculpt.LM]
    x, y, z = P[..., 0], P[..., 1], P[..., 2]; XY = P[..., :2]
    front = sstep(4.0, 7.0, z)
    base = np.array(lk["skin"], np.float32)
    col = np.broadcast_to(base, P.shape).copy()
    # 피부 톤 변화: 볼·코·귀 약간 붉게, 턱·목 약간 어둡게, 이마 약간 노랗게
    n1 = fbm(P, 0.6, 3); n2 = fbm(P, 2.2, 3)
    red = 0.5 * np.exp(-(((np.abs(x) - 3.1) / 1.6) ** 2 + ((y - 0.3) / 1.4) ** 2)) + 0.6 * np.exp(-((x / 0.9) ** 2 + ((y - 0.6) / 1.2) ** 2)) * sstep(11, 12.5, z)
    red += 0.35 * sstep(5.5, 7.0, np.abs(x)) * sstep(3, 0, z)  # 귀
    col = col * (1 - 0.07 * red[..., None]) + np.array([0.06, -0.02, -0.02]) * red[..., None]
    col *= (1 - 0.06 * sstep(-6, -12, y))[..., None]
    col += (np.array([0.01, 0.005, -0.02]) * sstep(5, 9, y)[..., None])
    col *= (0.97 + 0.06 * n1 + 0.03 * n2)[..., None]
    # 주근깨 없이 아주 미세한 점 변화
    spk = fbm(P, 22, 2); col *= (0.985 + 0.03 * spk)[..., None]
    rough = 0.64 + 0.06 * (n2 - 0.5)
    tzone = np.exp(-((x / 1.2) ** 2)) * sstep(-1, 1, y) * sstep(10, 8, y) + np.exp(-((x / 2.0) ** 2 + ((y - 7) / 1.8) ** 2))
    rough -= 0.07 * tzone
    def lay(c, a):
        nonlocal col; a = np.clip(a, 0, 1)[..., None]; col = col * (1 - a) + np.array(c, np.float32) * a
    def mul(c, a):
        nonlocal col; a = np.clip(a, 0, 1)[..., None]; col = col * (1 - a + a * np.array(c, np.float32))
    # --- 블러셔 ---
    bl = np.exp(-(((np.abs(x) - 3.4) / 1.5) ** 2 + ((y + 0.2) / 1.1) ** 2)) * front
    mul(lk["blush"], lk["blush_a"] * bl * 1.4)
    # --- 입술 ---
    out_l = L3[48:60, :2]; in_l = L3[60:68, :2]
    lipimg = np.zeros((1800, 1600), np.uint8)
    def to_px(p): return np.round((np.asarray(p)[..., :2] * [100, -100]) + [800, 900]).astype(np.int32)
    cv2.fillPoly(lipimg, [to_px(out_l)], 255, lineType=cv2.LINE_AA)
    lipm = cv2.GaussianBlur(lipimg, (0, 0), 3.0).astype(np.float32) / 255
    def sample(img):
        q = to_px(XY); q[..., 0] = np.clip(q[..., 0], 0, img.shape[1] - 1); q[..., 1] = np.clip(q[..., 1], 0, img.shape[0] - 1)
        return img[q[..., 1], q[..., 0]]
    lipA = sample(lipm) * sstep(8.5, 10.0, z)
    ctr = np.array([0, (L3[62, 1] + L3[66, 1]) / 2])
    rr = np.linalg.norm((XY - ctr) / [2.4, 0.9], axis=-1)
    grad = 1 - lk["lip_grad"] * sstep(0.25, 1.0, rr)
    lipcol = np.array(lk["lip"], np.float32)
    # 입술 자체 색 (화장 전 기본 입술색) + 립 컬러
    lay((0.80, 0.52, 0.50), lipA * 0.8)
    lay(lipcol, lipA * lk["lip_a"] * grad)
    lipline = np.exp(-(((XY[..., 1] - L3[62, 1]) / 0.12) ** 2)) * lipA
    mul((0.75, 0.6, 0.6), lipline * 0.5)
    rough = rough * (1 - lipA) + (0.5 - 0.5 * lk["gloss"]) * lipA + 0.05 * lipA * fbm(P * [6, 1, 1], 8, 2)
    # --- 눈: 아이라인·섀도·애교살 (3D 거리) ---
    for side, idx in (("r", [36, 37, 38, 39, 40, 41]), ("l", [45, 44, 43, 42, 47, 46])):
        up = L3[idx[:4], :2]; lo = L3[[idx[3], idx[4], idx[5], idx[0]], :2]
        sgn = -1 if side == "r" else 1
        outer = up[0]
        dup, tup = seg_dist(XY, up); dlo, tlo = seg_dist(XY, lo)
        cy = up[:, 1].mean()
        above = XY[..., 1] > np.interp(XY[..., 0] * sgn, (up[:, 0] * sgn)[::-1], up[:, 1][::-1]) - 0.02
        eye_front = sstep(6.5, 8.0, z)
        # 섀도: 위 눈꺼풀 그라데이션
        sh = sstep(0.75, 0.05, dup) * above * eye_front
        mul(lk["shadow"], lk["shadow_a"] * sh)
        # 아이라인 (속눈썹 뿌리) + 꼬리
        ln = sstep(0.13, 0.03, dup) * eye_front
        wing_dir = np.array([sgn * 0.9, 0.35]); wing_len = 0.25 + 0.45 * lk["wing"]
        wa = outer + np.array([sgn * 0.02, 0.02]); wb = outer + wing_dir / np.linalg.norm(wing_dir) * wing_len
        dw, tw = seg_dist(XY, np.stack([wa, wb]))
        ln = np.maximum(ln, sstep(0.07 * (1 - tw) + 0.01, 0.0, dw) * eye_front * (lk["wing"] > 0.08))
        lay((0.05, 0.04, 0.04), ln * lk["liner"])
        # 애교살: 아래 눈꺼풀 아래 밝게, 그 아래 살짝 그림자
        ag = np.exp(-((dlo - 0.18) / 0.12) ** 2) * (~above) * eye_front
        lay((1.0, 0.90, 0.85), ag * 0.18)
        mul((0.8, 0.7, 0.68), np.exp(-((dlo - 0.42) / 0.14) ** 2) * (~above) * eye_front * 0.25)
        # 눈 안쪽 붉은 기 (눈물샘 주변)
        inner = up[-1]; di = np.linalg.norm(XY - inner, axis=-1)
        mul((0.85, 0.6, 0.6), sstep(0.35, 0.0, di) * eye_front * 0.5)
    # --- 눈썹: 가닥 그리기 (정면 투영 캔버스, 200px/cm) ---
    bimg = np.zeros((3600, 3200), np.float32)
    def bpx(p): return np.array([p[0] * 200 + 1600, -p[1] * 200 + 1800])
    rng = np.random.default_rng(7 + ord(name))
    for side, idx in (("r", [21, 20, 19, 18, 17]), ("l", [22, 23, 24, 25, 26])):
        pts = L3[idx, :2].copy(); sgn = -1 if side == "r" else 1
        # 한국형 일자 눈썹: 아치 약하게, 아래로 조금 내려 중심선으로
        ys = pts[:, 1]; lin = np.linspace(ys[0] - 0.1, ys[0] + 0.05 + 0.25 * lk["brow_arch"], len(ys))
        pts[:, 1] = lin + (ys - lin) * lk["brow_arch"] * 2.0 - 0.6
        pts[0, 1] -= 0.08
        L = np.r_[0, np.cumsum(np.linalg.norm(np.diff(pts, axis=0), axis=1))]
        for k in range(2600):
            s = rng.random() ** 0.85; ss = s * L[-1]
            c = np.array([np.interp(ss, L, pts[:, 0]), np.interp(ss, L, pts[:, 1])])
            th = lk["brow_thick"] * (1.0 - 0.75 * s ** 1.6) * (0.55 + 0.45 * sstep(0, 0.12, s))
            off = (rng.random() - 0.5) * th
            ang = np.deg2rad(np.interp(s, [0, 0.2, 0.6, 1], [78, 45, 15, -12]) + rng.normal(0, 8))
            d = np.array([sgn * np.cos(ang), np.sin(ang)]); ln_ = 0.18 + 0.22 * rng.random()
            a = c + np.array([0, off]) - d * ln_ * 0.3; b = a + d * ln_
            # 약간 휘게
            m_ = (a + b) / 2 + np.array([0, -0.02 * sgn * 0])
            dens = 0.35 + 0.65 * sstep(0.0, 0.25, s)
            cv2.line(bimg, tuple(np.round(bpx(a) * 4).astype(int)), tuple(np.round(bpx(b) * 4).astype(int)),
                     float(0.55 + 0.45 * rng.random()) * dens, 1, cv2.LINE_AA, shift=2)
    bimg = np.clip(cv2.GaussianBlur(bimg, (0, 0), 0.6), 0, 1)
    soft = cv2.GaussianBlur(bimg, (0, 0), 9) * 1.1
    q = np.round(XY * [200, -200] + [1600, 1800]).astype(int)
    q[..., 0] = np.clip(q[..., 0], 0, 3199); q[..., 1] = np.clip(q[..., 1], 0, 3599)
    bA = bimg[q[..., 1], q[..., 0]] * sstep(6.5, 8.5, z); sA = np.clip(soft[q[..., 1], q[..., 0]], 0, 1) * sstep(6.5, 8.5, z)
    mul(np.array(lk["brow"]) * 2.6, sA * 0.55)
    lay(lk["brow"], np.clip(bA * 1.3, 0, 1))
    rough += 0.15 * np.clip(bA, 0, 1)
    # --- 헤어라인: 두피는 어두운 모발색, 가장자리는 잔머리처럼 부드럽게 ---
    import hair as HR
    phi = np.arctan2(x, z - HR.HC[2]); hy = HR.hairline_y(phi)
    babyn = fbm(P * [1, 1, 1], 9, 2)
    scalp = sstep(0.1, 0.9, y - hy + 0.35 * (babyn - 0.5))
    lay((0.055, 0.045, 0.04), scalp * 0.97)
    rough = rough * (1 - scalp) + 0.75 * scalp
    # --- 높이(모공·잔결) → 노멀맵 ---
    pore = vnoise(P, 26.0); pore2 = vnoise(P + 3.7, 41.0)
    h = -sstep(0.62, 0.9, pore) * (0.6 + 0.6 * sstep(9, 12, z) * np.exp(-(x / 3) ** 2)) - 0.35 * sstep(0.7, 0.95, pore2)
    h += 0.25 * (fbm(P, 6, 2) - 0.5)
    h += 0.5 * bA                         # 눈썹 결
    lipl = np.sin(x * 55 + 3 * fbm(P, 3, 2)) * lipA * 0.35; h += lipl
    h *= M
    h = gaussian_filter(h, 0.6)
    gy, gx = np.gradient(h)
    k = 0.7
    nrm = np.stack([-gx * k, -gy * k, np.ones_like(h)], -1); nrm /= np.linalg.norm(nrm, axis=-1, keepdims=True)
    # 빈 영역 채우기 (밉맵 번짐 방지)
    col = np.where(M[..., None], col, base)
    col8 = np.clip(col * 255, 0, 255).astype(np.uint8)
    cv2.imwrite(out + "_albedo.png", cv2.cvtColor(col8, cv2.COLOR_RGB2BGR))
    n8 = np.clip((nrm * 0.5 + 0.5) * 255, 0, 255).astype(np.uint8)
    cv2.imwrite(out + "_normal.png", cv2.cvtColor(n8, cv2.COLOR_RGB2BGR))
    r8 = np.clip(rough * 255, 0, 255).astype(np.uint8)
    rm = np.stack([np.zeros_like(r8), r8, np.zeros_like(r8)], -1)   # glTF: G=거칠기
    cv2.imwrite(out + "_rough.png", rm)
if __name__ == "__main__":
    import cand, time
    for n in sys.argv[1:]:
        t = time.time(); v = cand.shape(n)
        make(n, v, f"web/tex_{n}"); print(n, round(time.time() - t, 1))
