#!/usr/bin/env python3
"""Generate assets/og-image.png (1200x630) for RentRiskAtlas with Pillow."""
import os
from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "assets", "og-image.png")
os.makedirs(os.path.dirname(OUT), exist_ok=True)

W, H = 1200, 630
REG = "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"
BOLD = "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"

img = Image.new("RGB", (W, H), "#0a2440")
px = img.load()
# diagonal gradient #0a2440 -> #0d425e -> #0b6a80
c0, c1 = (10, 36, 64), (13, 106, 128)
for y in range(H):
    for x in range(W):
        t = (x / W * 0.65 + y / H * 0.35)
        px[x, y] = tuple(int(c0[i] + (c1[i] - c0[i]) * t) for i in range(3))

d = ImageDraw.Draw(img)
f_title = ImageFont.truetype(BOLD, 92)
f_sub = ImageFont.truetype(BOLD, 40)
f_lead = ImageFont.truetype(REG, 30)
f_chip = ImageFont.truetype(BOLD, 25)
f_small = ImageFont.truetype(REG, 22)

# logo mark (roof + bars) top-left
ox, oy, sz = 72, 64, 92
d.rounded_rectangle([ox, oy, ox + sz, oy + sz], radius=20, fill="#0b3b5c", outline="#2c7fa3", width=2)
d.line([(ox + 16, oy + 46), (ox + 46, oy + 19), (ox + 76, oy + 46)], fill="#ffffff", width=7, joint="curve")
d.rounded_rectangle([ox + 25, oy + 50, ox + 36, oy + 72], radius=2, fill="#7dd3fc")
d.rounded_rectangle([ox + 40, oy + 40, ox + 51, oy + 72], radius=2, fill="#ffffff")
d.rounded_rectangle([ox + 55, oy + 54, ox + 66, oy + 72], radius=2, fill="#fbbf24")

d.text((186, 72), "RentRiskAtlas", font=f_sub, fill="#ffffff")
d.text((186, 120), "US county rent & hazard data", font=f_small, fill="#cfe6f5")

d.text((72, 226), "US County Rent &", font=f_title, fill="#ffffff")
d.text((72, 320), "Natural Hazard Risk", font=f_title, fill="#ffffff")

d.text((72, 440), "HUD Fair Market Rents (FY2027)  +  FEMA National Risk Index (Dec 2025)", font=f_lead, fill="#d7ecf8")

# chips row
chips = ["3,144 counties", "50 states + DC", "18 hazards", "0–4BR rents"]
x = 72
for c in chips:
    tw = d.textlength(c, font=f_chip)
    w = int(tw + 36)
    d.rounded_rectangle([x, 500, x + w, 548], radius=24, fill=(255, 255, 255, 26), outline="#7fd0e6", width=2)
    d.text((x + 18, 508), c, font=f_chip, fill="#eaf6ff")
    x += w + 12

d.text((72, 582), "2chil.github.io/RentRiskAtlas", font=f_small, fill="#b9d8ea")
d.text((W - 72 - d.textlength("Official federal files · no estimates", font=f_small), 582),
       "Official federal files · no estimates", font=f_small, fill="#b9d8ea")

img.save(OUT, "PNG", optimize=True)
print("wrote", OUT, os.path.getsize(OUT), "bytes")
