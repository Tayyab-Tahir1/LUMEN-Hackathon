"""Stitch a dark basemap of Tallinn from Esri World Dark Gray Base tiles (© Esri, HERE, Garmin, OpenStreetMap contributors) for the mockup.
Output: tallinn-dark.jpg (< 70 KB) plus map_extent.json with the exact bbox so the SVG overlay projects to the same pixels."""
import io, json, math, urllib.request
from PIL import Image

import sys
W, H = (882, 496) if len(sys.argv) < 3 else (int(sys.argv[1]), int(sys.argv[2]))
OUT = "tallinn-dark" if len(sys.argv) < 4 else sys.argv[3]
Z = 12
LAT_MIN, LAT_MAX = 59.365, 59.505
def merc_y(lat): return math.log(math.tan(math.pi / 4 + math.radians(lat) / 2))
def lat_from_y(y): return math.degrees(2 * math.atan(math.exp(y)) - math.pi / 2)
# fit lon range to the panel aspect around Tallinn's centre
h_m = merc_y(LAT_MAX) - merc_y(LAT_MIN)
w_m = h_m * W / H
lon_c = 24.745
LON_MIN, LON_MAX = lon_c - math.degrees(w_m) / 2, lon_c + math.degrees(w_m) / 2

def tile_xy(lon, lat, z):
    n = 2 ** z
    return (lon + 180) / 360 * n, (1 - merc_y(lat) / math.pi) / 2 * n

x0, y0 = tile_xy(LON_MIN, LAT_MAX, Z)
x1, y1 = tile_xy(LON_MAX, LAT_MIN, Z)
tx0, ty0, tx1, ty1 = int(x0), int(y0), int(x1), int(y1)
sheet = Image.new("RGB", ((tx1 - tx0 + 1) * 256, (ty1 - ty0 + 1) * 256))
for tx in range(tx0, tx1 + 1):
    for ty in range(ty0, ty1 + 1):
        url = f"https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Base/MapServer/tile/{Z}/{ty}/{tx}"
        req = urllib.request.Request(url, headers={"User-Agent": "lumen-design-mockup/0.1 (hackathon prototype)"})
        with urllib.request.urlopen(req, timeout=30) as r:
            sheet.paste(Image.open(io.BytesIO(r.read())).convert("RGB"), ((tx - tx0) * 256, (ty - ty0) * 256))
crop = sheet.crop((round((x0 - tx0) * 256), round((y0 - ty0) * 256), round((x1 - tx0) * 256), round((y1 - ty0) * 256)))
img = crop.resize((W, H), Image.LANCZOS)
for q in (82, 74, 66, 58, 50):
    buf = io.BytesIO(); img.save(buf, "JPEG", quality=q, optimize=True)
    if buf.tell() < 70_000: break
open(OUT + ".jpg", "wb").write(buf.getvalue())
json.dump({"lon_min": LON_MIN, "lon_max": LON_MAX, "lat_min": LAT_MIN, "lat_max": LAT_MAX, "w": W, "h": H}, open(OUT + "-extent.json", "w"), indent=2)
print(f"{OUT}.jpg {buf.tell()//1024} KB at q{q}; lon {LON_MIN:.4f}–{LON_MAX:.4f}; tiles {(tx1-tx0+1)*(ty1-ty0+1)}")
