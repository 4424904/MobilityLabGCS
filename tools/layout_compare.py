#!/usr/bin/env python3
"""Before / after images for the v1.3.3 layout fix.
   layout_compare.py <before dir (layout-before)> <after dir (layout-results)> <out dir>
For every resolution × scale that both runs have: the upper part of the screen (top bar, confirm,
search, ACACT strip) and the bottom command bar, v1.3.2 above v1.3.3, same window, same font."""
import os, sys, glob
from PIL import Image, ImageDraw, ImageFont

bdir, adir, out = sys.argv[1:4]
os.makedirs(out, exist_ok=True)
font = None
for f in glob.glob("/usr/share/fonts/**/*.tt[fc]", recursive=True):
    if "NotoSansCJK" in f or "Nanum" in f or "IBMPlexSansKR" in f:
        font = ImageFont.truetype(f, 26)
        break
font = font or ImageFont.load_default()

PAIRS = [("15_standard_multi_flying", "L_v2_sta_ko", "2대 · STANDARD"),
         ("16_standard_avoidance", "L_v3_sta_ko_confirm", "다기체 · STANDARD · 미션 시작 확인창")]


def band(img):
    w, h = img.size
    top = img.crop((0, 0, w, int(h * 0.42)))
    bottom = img.crop((0, int(h * 0.86), w, h))
    b = Image.new("RGB", (w, top.height + bottom.height + 6), (20, 22, 26))
    b.paste(top, (0, 0)); b.paste(bottom, (0, top.height + 6))
    return b


made = []
for cfg in sorted(os.listdir(bdir)):
    if not os.path.isdir(os.path.join(adir, cfg)):
        continue
    for bshot, ashot, label in PAIRS:
        bp, ap = os.path.join(bdir, cfg, bshot + ".jpg"), os.path.join(adir, cfg, ashot + ".jpg")
        if not (os.path.exists(bp) and os.path.exists(ap)):
            continue
        b, a = band(Image.open(bp).convert("RGB")), band(Image.open(ap).convert("RGB"))
        W = 1600
        b = b.resize((W, int(b.height * W / b.width))); a = a.resize((W, int(a.height * W / a.width)))
        im = Image.new("RGB", (W, b.height + a.height + 3 * 44), (14, 16, 20))
        d = ImageDraw.Draw(im)
        res, sc = cfg.split("_", 1)
        d.text((12, 8), f"{res} · 배율 {sc.replace('s', '').replace('win', '창 ').replace('font', '글꼴 ')}% · {label}", font=font, fill=(255, 255, 255))
        d.text((12, 52), "v1.3.2 (수정 전)", font=font, fill=(230, 140, 120)); im.paste(b, (0, 88))
        y = 88 + b.height
        d.text((12, y + 6), "v1.3.3 (수정 후)", font=font, fill=(120, 220, 160)); im.paste(a, (0, y + 44))
        name = f"v133_{cfg}_{ashot[2:]}.jpg"
        im.save(os.path.join(out, name), quality=84)
        made.append(name)
print("\n".join(made))
