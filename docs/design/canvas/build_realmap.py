"""Real-geometry Tallinn map: cells, districts, sites and feeder edges from sim/data/tallinn projected (Web Mercator)
onto a stitched basemap. Modes: 'emergency' (islands, flows, rotation) and 'normal' (grid-connected, V2G availability)."""
import json, math, os
from boards_common import *

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "..", "..", "..", "sim", "data", "tallinn")

def _my(lat): return math.log(math.tan(math.pi / 4 + math.radians(lat) / 2))

class Extent:
    def __init__(self, name):
        self.img = name + ".jpg"
        e = json.load(open(os.path.join(HERE, name + "-extent.json")))
        self.lon0, self.lon1, self.lat0, self.lat1, self.w, self.h = e["lon_min"], e["lon_max"], e["lat_min"], e["lat_max"], e["w"], e["h"]
        self.y0, self.y1 = _my(self.lat1), _my(self.lat0)
    def proj(self, lon, lat):
        return ((lon - self.lon0) / (self.lon1 - self.lon0) * self.w, (_my(lat) - self.y0) / (self.y1 - self.y0) * self.h)

def load():
    cells = json.load(open(os.path.join(DATA, "cells.geojson")))["features"]
    districts = json.load(open(os.path.join(DATA, "districts.geojson")))["features"]
    sites = json.load(open(os.path.join(DATA, "sites.geojson")))["features"]
    edges = json.load(open(os.path.join(DATA, "edges.json")))
    return cells, districts, sites, edges

def geom_path(ext, geom):
    rings = geom["coordinates"] if geom["type"] == "Polygon" else [r for poly in geom["coordinates"] for r in poly]
    return "".join("M" + " L".join(f"{x:.1f} {y:.1f}" for x, y in (ext.proj(lon, lat) for lon, lat in r)) + "Z" for r in rings)

def centroid(ext, feat):
    p = feat["properties"]
    if "centroid_lon" in p: return ext.proj(p["centroid_lon"], p["centroid_lat"])
    g = feat["geometry"]; rings = g["coordinates"] if g["type"] == "Polygon" else [r for poly in g["coordinates"] for r in poly]
    pts = [ext.proj(lon, lat) for lon, lat in rings[0]]
    return sum(x for x, _ in pts) / len(pts), sum(y for _, y in pts) / len(pts)

def islands_for(cells, sites, edges):
    nbrs = {}
    for e in edges: nbrs.setdefault(e["a"], set()).add(e["b"])
    def named(name):
        for s in sites:
            if s["properties"]["name"] == name: return s["properties"]["cell_id"], name
    def first(kind, district):
        for s in sites:
            p = s["properties"]
            if p["kind"] == kind and p["cell_id"].startswith(district): return p["cell_id"], p["name"] or kind
    anchors = [named("Põhja-Eesti Regionaalhaigla"), named("Ida-Tallinna Keskhaigla"), named("Lääne-Tallinna Keskhaigla"),
               first("shelter", "lasnamae") or first("telecom", "lasnamae"), first("fire_station", "nomme"), named("Tallinna Kiirabi"), first("pharmacy", "pirita")]
    out = []
    for i, (cid, name) in enumerate([a for a in anchors if a], 1):
        out.append((f"I{i}", cid, name, {cid} | set(sorted(nbrs.get(cid, []))[:3])))
    return out

# --- map marker pictograms (24-grid stroke paths, drawn white/dark on a tier-coloured background) ---------------------
GLYPHS = {
    "hospital": '<path d="M12 6v12M6 12h12"/>',
    "ambulance_station": '<path d="M12 6v12M6 12h12"/>',
    "telecom": '<path d="M12 21v-9"/><path d="M8.5 8.5a5 5 0 0 1 7 0"/><path d="M6 6a8.5 8.5 0 0 1 12 0"/>',
    "wastewater_plant": '<path d="M12 4c-3 4-6 7-6 10a6 6 0 0 0 12 0c0-3-3-6-6-10Z"/>',
    "fire_station": '<path d="M12 4c1 3 4 5 4 9a4 4 0 0 1-8 0c0-2 1-3 1.5-4 .5 1.5 1.5 2 1.5 2C11 8 11 6 12 4Z"/>',
    "police": '<path d="M12 3l7 3v5c0 5-3 8-7 10-4-2-7-5-7-10V6l7-3Z"/>',
    "shelter": '<path d="M4 11l8-7 8 7"/><path d="M6 10v10h12V10"/>',
    "bus": '<rect x="5" y="4" width="14" height="14" rx="2"/><path d="M5 11h14M8 21v-3M16 21v-3M8.5 15h.01M15.5 15h.01"/>',
    "grid": '<path d="M13 3 6 14h5l-1 7 7-11h-5l1-7Z"/>',
}
SHELTER_KINDS = ("school", "sports_hall", "community_centre")
# indicative 110 kV supply points feeding the city (positions approximate, one per supply area)
GRID_POINTS = [("Haabersti", 24.660, 59.426), ("Kesklinn", 24.762, 59.428), ("Nõmme", 24.700, 59.388), ("Lasnamäe", 24.872, 59.440), ("Pirita", 24.836, 59.470)]
DEPOTS = [("Peterburi tee depot", 24.842, 59.433), ("Kadaka depot", 24.661, 59.409)]

def glyph(kind, x, y, s, fill, shape="circle", ink="#ffffff", stroke="#0f1216", extra=""):
    """Marker of half-size s px at (x, y): background shape in `fill`, pictogram in `ink`."""
    k = (2 * s * 0.74) / 24
    if shape == "circle":
        bg = f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{s:.1f}" fill="{fill}" stroke="{stroke}" stroke-width="1.2"{extra}/>'
    else:
        bg = f'<rect x="{x-s:.1f}" y="{y-s:.1f}" width="{2*s:.1f}" height="{2*s:.1f}" rx="2" fill="{fill}" stroke="{stroke}" stroke-width="1.2"{extra}/>'
    return bg + (f'<g transform="translate({x - 12*k:.2f} {y - 12*k:.2f}) scale({k:.3f})" fill="none" stroke="{ink}" stroke-width="2.4" '
                 f'stroke-linecap="round" stroke-linejoin="round" pointer-events="none">{GLYPHS[kind]}</g>')

def site_marker(p, x, y, scale=1.0, extra=""):
    """Marker for one site feature's properties, or "" when the kind is not drawn on the map."""
    kind, tier = p["kind"], p["tier"]
    if tier == "T0":
        return glyph(kind if kind in GLYPHS else "hospital", x, y, 6 * scale, TIER["T0"], extra=extra)
    if tier == "T0D" and not p.get("opaque"):
        return glyph(kind if kind in GLYPHS else "police", x, y, 6 * scale, TIER["T0-D"], extra=extra)
    if tier == "T1" and kind in SHELTER_KINDS:
        if scale >= 1.2:   # stroke-only house so the 128 shelters stay quieter than the T0 / T0-D markers
            return glyph("shelter", x, y, 4.5 * scale, "#0f1216", shape="square", ink=TIER["T1"], stroke="none", extra=extra).replace('fill="#0f1216"', 'fill="#0f1216" fill-opacity=".55"', 1)
        return f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{2.2*scale:.1f}" fill="{TIER["T1"]}" fill-opacity=".8"{extra}/>'
    return ""

def fixed_markers(ext, mode="emergency", scale=1.0, labels=False):
    """Bus depots and the indicative 110 kV grid supply points; grid points are shown de-energised in emergency."""
    out = []
    for name, lon, lat in GRID_POINTS:
        x, y = ext.proj(lon, lat)
        if mode == "emergency":
            out.append(glyph("grid", x, y, 7 * scale, "#2a3140", shape="square", ink="#7c8797", stroke="#e0474a"))
        else:
            out.append(glyph("grid", x, y, 7 * scale, "#e6eaf0", shape="square", ink="#0f1216", stroke="#0f1216"))
        if labels:
            out.append(f'<text x="{x:.1f}" y="{y + 7*scale + 10:.1f}" text-anchor="middle" font-family="{MONO}" font-size="{8.5*scale:.1f}" fill="#9aa6b6">110 kV · {name}</text>')
    for name, lon, lat in DEPOTS:
        x, y = ext.proj(lon, lat)
        out.append(glyph("bus", x, y, 7 * scale, "#4db5d6", shape="square", ink="#0f1216"))
        if labels:
            out.append(f'<text x="{x:.1f}" y="{y + 7*scale + 10:.1f}" text-anchor="middle" font-family="{MONO}" font-size="{8.5*scale:.1f}" fill="#9aa6b6">{name}</text>')
    return "".join(out)

def build_real_map(ext, mode="emergency", selected_edge=None, show_hover_site=None, scale=1.0):
    cells, districts, sites, edges = load()
    by_id = {c["properties"]["id"]: c for c in cells}
    w, h = ext.w, ext.h
    out = []
    for d in districts:
        out.append(f'<path d="{geom_path(ext, d["geometry"])}" fill="none" stroke="#3a4657" stroke-width="1" stroke-dasharray="3 3" opacity=".9"/>')
    islands = islands_for(cells, sites, edges) if mode == "emergency" else []
    island_cells = {m for _, _, _, ms in islands for m in ms}
    pop_max = max(c["properties"]["population_estimate"] for c in cells) or 1
    for c in cells:
        p = c["properties"]; cid = p["id"]
        if mode == "normal":
            q = min(1.0, p["population_estimate"] / pop_max * 1.4)     # V2G availability proxy: light -> dark cyan ramp
            fill, stroke, op = "#8ad6ea", "#4db5d6", 0.08 + 0.42 * q
        elif cid in island_cells: fill, stroke, op = "#1d7d6b", "#3fc2a8", .38
        elif p["group_id"].startswith(("2.", "5.")): fill, stroke, op = "#8a8a2a", "#a9a93c", .28
        else: fill, stroke, op = "#0d1117", "#334155", .45
        sel = selected_edge and cid in selected_edge
        out.append(f'<path d="{geom_path(ext, c["geometry"])}" fill="{fill}" fill-opacity="{op:.2f}" stroke="{"#ffffff" if sel else stroke}" stroke-width="{2 if sel else 0.8}" stroke-opacity=".9"/>')
    if mode == "normal":
        # a few live feeder flows from the grid (import) into cells: thin, no arrows
        pass
    for _, cid, _, members in islands:
        ax, ay = centroid(ext, by_id[cid])
        for m in members - {cid}:
            bx, by = centroid(ext, by_id[m])
            dx, dy = bx - ax, by - ay; L = math.hypot(dx, dy) or 1
            sx, sy, ex, ey = ax + dx / L * 8 * scale, ay + dy / L * 8 * scale, bx - dx / L * 10 * scale, by - dy / L * 10 * scale
            sel = selected_edge and {cid, m} == set(selected_edge)
            if sel:
                out.append(f'<line x1="{sx:.1f}" y1="{sy:.1f}" x2="{ex:.1f}" y2="{ey:.1f}" stroke="#ffffff" stroke-width="{7*scale:.1f}" opacity=".18"/>')
            out.append(f'<line x1="{sx:.1f}" y1="{sy:.1f}" x2="{ex:.1f}" y2="{ey:.1f}" stroke="{"#ffffff" if sel else "#8ad6ea"}" stroke-width="{(2.6 if sel else 1.6)*scale:.1f}" marker-end="url(#arr)" opacity=".95"/>')
    for label, cid, _, members in islands:
        pts = [centroid(ext, by_id[m]) for m in members]
        cx, cy = sum(x for x, _ in pts) / len(pts), sum(y for _, y in pts) / len(pts)
        r = max(math.hypot(x - cx, y - cy) for x, y in pts) + 22 * scale
        out.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r:.1f}" fill="none" stroke="#3fc2a8" stroke-width="1.2" stroke-dasharray="4 3" opacity=".9"/>')
        out.append(f'<text x="{cx + r * 0.7:.1f}" y="{cy - r * 0.7:.1f}" font-family="{MONO}" font-size="{10*scale:.0f}" fill="#8ad6ea">{label}</text>')
    seen_defence = set(); hover = ""
    for s in sites:
        p = s["properties"]
        if s["geometry"]["type"] != "Point": continue
        x, y = ext.proj(*s["geometry"]["coordinates"][:2])
        if not (0 <= x <= w and 0 <= y <= h): continue
        if p["tier"] == "T0D" and p.get("opaque"):
            if p["cell_id"] in seen_defence: continue
            seen_defence.add(p["cell_id"])
            out.append(f'<rect x="{x-5:.1f}" y="{y-5:.1f}" width="10" height="10" fill="none" stroke="{TIER["T0-D"]}" stroke-width="1.5" transform="rotate(45 {x:.1f} {y:.1f})"/>')
            continue
        if p["tier"] == "T0" and show_hover_site and p["name"] == show_hover_site: hover = (x, y, p)
        out.append(site_marker(p, x, y, scale))
    out.append(fixed_markers(ext, mode, scale, labels=scale >= 1.2))
    for d in districts:
        x, y = centroid(ext, d)
        out.append(f'<text x="{x:.1f}" y="{y:.1f}" text-anchor="middle" font-family="{MONO}" font-size="{10*scale:.0f}" letter-spacing="1.5" fill="#aab4c3" opacity=".85" style="paint-order:stroke; stroke:#0f1216; stroke-width:3px;">{d["properties"]["name"].upper()}</text>')
    if hover:
        x, y, p = hover
        out.append(f'<g transform="translate({x+12:.1f} {y-34:.1f})"><rect width="238" height="40" rx="3" fill="#151a21" fill-opacity=".96" stroke="#324056"/>'
                   f'<text x="10" y="16" font-family="{SANS}" font-size="11" font-weight="600" fill="{INK}">{p["name"]}</text>'
                   f'<text x="10" y="31" font-family="{MONO}" font-size="10" fill="{INK2}">T0 · hospital · genset 1.8 MW · fuel 26 h · island I2</text></g>')
    # scale bar (1 km at this latitude)
    km_px = 1000 / (40075016.686 * math.cos(math.radians(59.43)) / (2 ** 12 * 256)) * (w / 882) * (882 / ext.w) if False else None
    out.append(f'<text x="{w-6}" y="{h-5}" text-anchor="end" font-family="{SANS}" font-size="8.5" fill="#7c8797">© Esri, HERE, Garmin, OpenStreetMap contributors</text>')
    defs = '<defs><marker id="arr" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M0 0 10 5 0 10z" fill="#8ad6ea"/></marker></defs>'
    return (f'<img src="{ext.img}" alt="" style="position:absolute; left:0; top:0; width:{w}px; height:{h}px; display:block;">'
            f'<svg width="{w}" height="{h}" viewBox="0 0 {w} {h}" style="position:absolute; left:0; top:0;" aria-label="Resilience cells map">{defs}{"".join(out)}</svg>')

if __name__ == "__main__":
    print(len(build_real_map(Extent("tallinn-dark"))) // 1024, "KB")
