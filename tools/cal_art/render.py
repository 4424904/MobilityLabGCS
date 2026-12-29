"""v1.3.43 sensor-calibration art (custom/res/cal, regenerate: python3 tools/cal_art/render.py custom/res/cal).
Calibration orientation illustrations: a quadcopter (X500-like) in 3D, shaded, projected to SVG.
One SVG per orientation (+ a 'rot' variant with a turn arrow for the compass)."""
import math, os, sys

OUT = sys.argv[1] if len(sys.argv) > 1 else "out"
os.makedirs(OUT, exist_ok=True)

def rx(a):  # roll about x
    c, s = math.cos(a), math.sin(a); return lambda p: (p[0], c * p[1] - s * p[2], s * p[1] + c * p[2])
def ry(a):  # pitch about y
    c, s = math.cos(a), math.sin(a); return lambda p: (c * p[0] + s * p[2], p[1], -s * p[0] + c * p[2])
def rz(a):
    c, s = math.cos(a), math.sin(a); return lambda p: (c * p[0] - s * p[1], s * p[0] + c * p[1], p[2])

# ---- geometry in body frame: x forward, y right, z up --------------------------------------------
def box(cx, cy, cz, sx, sy, sz, col, name=""):
    x0, x1, y0, y1, z0, z1 = cx - sx / 2, cx + sx / 2, cy - sy / 2, cy + sy / 2, cz - sz / 2, cz + sz / 2
    v = [(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0), (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)]
    f = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (2, 3, 7, 6), (1, 2, 6, 5), (3, 0, 4, 7)]
    return [([v[i] for i in q], col, 1.0, name) for q in f]

def cyl(cx, cy, z0, z1, r, col, n=14, alpha=1.0, name=""):
    bot = [(cx + r * math.cos(2 * math.pi * i / n), cy + r * math.sin(2 * math.pi * i / n), z0) for i in range(n)]
    top = [(p[0], p[1], z1) for p in bot]
    polys = [(top, col, alpha, name), (bot[::-1], col, alpha, name)]
    for i in range(n):
        j = (i + 1) % n
        polys.append(([bot[i], bot[j], top[j], top[i]], col, alpha, name))
    return polys

def disc(cx, cy, z, r, col, alpha, n=28):
    p = [(cx + r * math.cos(2 * math.pi * i / n), cy + r * math.sin(2 * math.pi * i / n), z) for i in range(n)]
    return [(p, col, alpha, "prop"), (p[::-1], col, alpha, "prop")]

def blade(cx, cy, z, r, ang, col):
    w = 0.035
    a, b = math.cos(ang), math.sin(ang)
    pts = [(-r, -w), (r, -w * 0.6), (r, w * 0.6), (-r, w)]
    p = [(cx + u * a - v * b, cy + u * b + v * a, z) for u, v in pts]
    return [(p, col, 1.0, "blade"), (p[::-1], col, 1.0, "blade")]

def quad():
    BODY, TOP, ARM, MOTOR, PROP, NOSE, GEAR, GPS = "#C9D2DD", "#E8EDF3", "#7F8C9C", "#3A4350", "#62A8F5", "#FF5A4E", "#5B6676", "#AEB8C5"
    P = []
    P += box(0, 0, 0.0, 0.40, 0.26, 0.11, BODY, "body")
    P += box(-0.02, 0, 0.065, 0.30, 0.20, 0.02, TOP, "top")
    P += cyl(-0.06, 0, 0.075, 0.105, 0.045, GPS, n=12, name="gps")
    P += box(0.215, 0, 0.0, 0.05, 0.14, 0.07, NOSE, "nose")                # red front: camera / LED block
    for sx, sy in ((1, 1), (1, -1), (-1, 1), (-1, -1)):
        L = 0.50
        ex, ey = sx * L * 0.7071, sy * L * 0.7071
        # arm: one box along the diagonal
        ang = math.atan2(ey, ex)
        arm = box(L / 2 + 0.04, 0, 0.02, L - 0.02, 0.04, 0.035, ARM, "arm")
        P += [([rz(ang)(q) for q in pts], col, a, nm) for pts, col, a, nm in arm]
        P += cyl(ex, ey, 0.02, 0.085, 0.045, MOTOR, n=12, name="motor")
        P += disc(ex, ey, 0.10, 0.25, PROP, 0.22)
        P += blade(ex, ey, 0.102, 0.23, 0.6 if sx * sy > 0 else -0.6, "#1E2A38")
    # landing gear: two skids
    for sy in (1, -1):
        for sx in (1, -1):
            P += box(sx * 0.11, sy * 0.13, -0.12, 0.03, 0.03, 0.14, GEAR, "gear")
        P += box(0, sy * 0.13, -0.195, 0.42, 0.03, 0.025, GEAR, "gear")

    return P

def heli():
    P = []
    BODYC, GLASS, NOSEC, BOOM, ROT, SKID = "#D3DAE3", "#3E5873", "#FF5A4E", "#AEB8C5", "#62A8F5", "#5B6676"
    P += box(0.02, 0, 0.0, 0.46, 0.22, 0.20, BODYC, "cabin")
    P += box(0.29, 0, -0.02, 0.10, 0.17, 0.14, GLASS, "glass")             # windscreen
    P += box(0.36, 0, -0.03, 0.06, 0.12, 0.09, NOSEC, "nose")              # red nose
    P += box(-0.48, 0, 0.04, 0.58, 0.06, 0.06, BOOM, "boom")               # tail boom
    P += box(-0.76, 0, 0.12, 0.10, 0.025, 0.20, BOOM, "fin")               # vertical fin
    P += box(-0.70, 0, 0.05, 0.08, 0.22, 0.02, BOOM, "stab")               # horizontal stabiliser
    # tail rotor (vertical disc on the right side of the fin)
    n = 20
    tr = [(-0.78 + 0.11 * math.cos(2 * math.pi * i / n), 0.03, 0.14 + 0.11 * math.sin(2 * math.pi * i / n)) for i in range(n)]
    P += [(tr, ROT, 0.3, "prop"), (tr[::-1], ROT, 0.3, "prop")]
    P += cyl(0.02, 0, 0.10, 0.17, 0.03, "#3A4350", n=10, name="mast")
    P += disc(0.02, 0, 0.175, 0.52, ROT, 0.09, n=36)
    P += blade(0.02, 0, 0.177, 0.50, 0.5, "#2B3A4C")
    P += blade(0.02, 0, 0.177, 0.50, 0.5 + math.pi / 2, "#2B3A4C")
    for sy in (1, -1):
        for sx in (0.14, -0.10):
            P += box(sx, sy * 0.13, -0.14, 0.025, 0.025, 0.10, SKID, "gear")
        P += box(0.02, sy * 0.15, -0.195, 0.52, 0.03, 0.025, SKID, "gear")
    return P

def plane():
    P = []
    FUS, WING, NOSEC, ROT, TAIL = "#D3DAE3", "#B9C3CF", "#FF5A4E", "#62A8F5", "#AEB8C5"
    P += box(0.0, 0, 0.0, 0.80, 0.12, 0.12, FUS, "fus")
    P += box(0.43, 0, 0.0, 0.07, 0.10, 0.10, NOSEC, "nose")
    P += box(0.05, 0, 0.05, 0.20, 1.30, 0.025, WING, "wing")
    P += box(-0.36, 0, 0.03, 0.12, 0.44, 0.02, TAIL, "stab")
    P += box(-0.37, 0, 0.13, 0.12, 0.02, 0.18, TAIL, "fin")
    n = 24
    pr = [(0.48, 0.16 * math.cos(2 * math.pi * i / n), 0.16 * math.sin(2 * math.pi * i / n)) for i in range(n)]
    P += [(pr, ROT, 0.25, "prop"), (pr[::-1], ROT, 0.25, "prop")]
    return P

MODELS = {"quad": quad(), "heli": heli(), "plane": plane()}

# ---- orientation: which body side faces the ground --------------------------------------------------
SIDES = {
    "down": lambda p: p,                    # upright
    "up": rx(math.pi),                      # upside down
    "left": rx(math.pi / 2),                # left side (−y) down: +y goes up
    "right": rx(-math.pi / 2),
    "front": ry(math.pi / 2),               # nose (+x) down
    "back": ry(-math.pi / 2),
}

# ---- camera -----------------------------------------------------------------------------------------
AZ, EL = math.radians(-38), math.radians(24)   # looking from front-right, a little above
LIGHT = (0.35, -0.45, 0.82)
def view(p):
    # world → camera: rotate about z by AZ, then tilt by EL
    x, y, z = rz(-AZ)(p)
    c, s = math.cos(EL), math.sin(EL)
    # camera looks along −x' (towards the object from +x' side); screen u = y, v = z tilted
    depth = x * c + z * s
    v = -x * s + z * c
    return (y, v, depth)

def norm(a):
    l = math.sqrt(sum(t * t for t in a)) or 1
    return tuple(t / l for t in a)

def shade(col, k):
    r, g, b = int(col[1:3], 16), int(col[3:5], 16), int(col[5:7], 16)
    k = max(0.35, min(1.15, k))
    return "#%02X%02X%02X" % tuple(min(255, int(c * k)) for c in (r, g, b))

def render(model, side, rot=False):
    f = SIDES[side]
    polys = [([f(p) for p in pts], col, a, nm) for pts, col, a, nm in MODELS[model]]
    zmin = min(p[2] for pts, _, _, _ in polys for p in pts)
    polys = [([(p[0], p[1], p[2] - zmin) for p in pts], col, a, nm) for pts, col, a, nm in polys]
    items = []
    for pts, col, a, nm in polys:
        u = [p[i] - pts[0][i] for i in range(3)] if False else None
        e1 = [pts[1][i] - pts[0][i] for i in range(3)]
        e2 = [pts[2][i] - pts[0][i] for i in range(3)]
        n = norm((e1[1] * e2[2] - e1[2] * e2[1], e1[2] * e2[0] - e1[0] * e2[2], e1[0] * e2[1] - e1[1] * e2[0]))
        vp = [view(p) for p in pts]
        # back-face cull for solids (camera looks towards −depth… facing if normal points to the camera)
        cam = view((n[0] + 0, n[1], n[2]))
        cam0 = view((0, 0, 0))
        facing = (cam[2] - cam0[2]) > 0
        if a >= 1.0 and not facing:
            continue
        lam = 0.55 + 0.6 * max(0, sum(n[i] * LIGHT[i] for i in range(3)))
        d = sum(p[2] for p in vp) / len(vp)
        items.append((d, vp, shade(col, lam), a, nm))
    items.sort(key=lambda t: t[0])
    # fit to the view box
    us = [p[0] for it in items for p in it[1]]; vs = [p[1] for it in items for p in it[1]]
    W, H = 260, 165
    gy = H - 22                                        # ground line
    s = min((W - 16) / (max(us) - min(us)), (H - 30) / (max(vs) - min(vs)), 190)
    ox = W / 2 - s * (max(us) + min(us)) / 2
    oy = gy - 6 + s * min(vs)
    def sc(p): return (ox + s * p[0], oy - s * p[1])
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}">']
    # floor: an isometric tile and a soft shadow
    cx = W / 2
    out.append(f'<ellipse cx="{cx:.1f}" cy="{gy - 4:.1f}" rx="{W * 0.36:.1f}" ry="11" fill="#000" opacity="0.28"/>')
    out.append(f'<path d="M{cx - W * 0.46:.1f},{gy - 4:.1f} L{cx:.1f},{gy - 18:.1f} L{cx + W * 0.46:.1f},{gy - 4:.1f} L{cx:.1f},{gy + 10:.1f} Z" fill="none" stroke="#8A97A8" stroke-opacity="0.35" stroke-width="1.2"/>')
    for d, vp, col, a, nm in items:
        pts = " ".join("%.1f,%.1f" % sc(p) for p in vp)
        stroke = ' stroke="#0B1016" stroke-opacity="0.35" stroke-width="0.6" stroke-linejoin="round"' if a >= 1 else ""
        out.append(f'<polygon points="{pts}" fill="{col}" fill-opacity="{a}"{stroke}/>')
    if rot:   # turn arrow around the vertical axis
        rcx, rcy, rr = cx, gy - 52, W * 0.40
        out.append(f'<path d="M{rcx - rr:.1f},{rcy:.1f} A{rr:.1f},{rr * 0.28:.1f} 0 1 0 {rcx + rr * 0.86:.1f},{rcy - rr * 0.14:.1f}" fill="none" stroke="#4FA3FF" stroke-width="3.2" stroke-linecap="round"/>')
        ax, ay = rcx + rr * 0.86, rcy - rr * 0.14
        out.append(f'<polygon points="{ax - 10:.1f},{ay + 4:.1f} {ax + 6:.1f},{ay - 4:.1f} {ax - 2:.1f},{ay + 12:.1f}" fill="#4FA3FF"/>')
    out.append("</svg>")
    name = f"cal_{model}_{side}{'_rot' if rot else ''}.svg"
    open(os.path.join(OUT, name), "w").write("\n".join(out))
    return name

for m in MODELS:
    for sd in SIDES:
        render(m, sd); render(m, sd, True)
print("ok")
