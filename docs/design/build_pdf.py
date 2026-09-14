"""Compose docs/design/Lumen-design-boards.pdf (A4 landscape, 6 mm margins) from the exported board PNGs."""
import os, datetime
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
PNG = os.path.join(HERE, "png")
DPI = 200
W, H = round(297 / 25.4 * DPI), round(210 / 25.4 * DPI)      # 2339 x 1654
M = round(6 / 25.4 * DPI)                                     # 6 mm margin
INK, INK2, INK3, LINE = (29, 26, 23), (107, 100, 92), (154, 146, 138), (232, 225, 214)
ACC = (15, 110, 140)
F = lambda s, bold=False: ImageFont.truetype("/System/Library/Fonts/HelveticaNeue.ttc", s, index=1 if bold else 0)
FM = lambda s: ImageFont.truetype("/System/Library/Fonts/Menlo.ttc", s)

def crop(name, w, h):
    im = Image.open(os.path.join(PNG, name)).convert("RGB")
    s = 2 if im.width >= 2 * w else 1
    return im.crop((0, 0, w * s, h * s))

def fit(im, box_w, box_h):
    r = min(box_w / im.width, box_h / im.height)
    return im.resize((round(im.width * r), round(im.height * r)), Image.LANCZOS)

def page():
    return Image.new("RGB", (W, H), (255, 255, 255))

def footer(im, d, n, total):
    d.line([(M, H - M - 28), (W - M, H - M - 28)], fill=LINE, width=2)
    d.text((M, H - M - 22), "Lumen · design boards · draft for partner review · 14 Sep 2026", font=F(20), fill=INK3)
    d.text((W - M, H - M - 22), f"{n} / {total}", font=F(20), fill=INK3, anchor="ra")

def wrap(d, text, font, width):
    words, lines, cur = text.split(), [], ""
    for w_ in words:
        t = (cur + " " + w_).strip()
        if d.textlength(t, font=font) <= width: cur = t
        else: lines.append(cur); cur = w_
    return lines + ([cur] if cur else [])

def caption_lines(d, caption):
    return [ln for para in caption for ln in wrap(d, para, F(22), W - 2 * M)]

def draw_caption(d, lines, y):
    for line in lines:
        d.text((M, y), line, font=F(22), fill=INK2); y += 30

def figure_page(n, total, title, caption, images, layout="single"):
    """images: list of (Image, label); layout single | row (labels under each image)"""
    im = page(); d = ImageDraw.Draw(im)
    d.text((M, M), title, font=F(34, True), fill=INK)
    top = M + 60
    lines = caption_lines(d, caption)
    cap_h = 30 * len(lines)
    label_h = 40 if layout == "row" else 0
    box_h = H - top - M - 40 - cap_h - 24 - label_h
    if layout == "single":
        pic, _ = images[0]
        pic = fit(pic, W - 2 * M, box_h)
        x = (W - pic.width) // 2
        im.paste(pic, (x, top)); y_end = top + pic.height
        d.rectangle([x - 1, top - 1, x + pic.width, top + pic.height], outline=LINE, width=2)
    else:
        gap = 40
        n_ = len(images); cell_w = (W - 2 * M - gap * (n_ - 1)) // n_
        pics = [fit(p, cell_w, box_h) for p, _ in images]
        total_w = sum(p.width for p in pics) + gap * (n_ - 1)
        x = (W - total_w) // 2; y_end = top
        for p, (_, label) in zip(pics, images):
            im.paste(p, (x, top)); d.rectangle([x - 1, top - 1, x + p.width, top + p.height], outline=LINE, width=2)
            d.text((x + p.width // 2, top + p.height + 10), label, font=F(20, True), fill=INK2, anchor="ma")
            x += p.width + gap; y_end = max(y_end, top + p.height + label_h)
    draw_caption(d, lines, y_end + 16)
    footer(im, d, n, total); return im

def bento_page(n, total, title, tall, wide, caption):
    """Tall image at full height on the left, wide image top-right, caption under the wide image."""
    im = page(); d = ImageDraw.Draw(im)
    d.text((M, M), title, font=F(34, True), fill=INK)
    top = M + 60; box_h = H - top - M - 40
    tall_pic, tall_label = tall; wide_pic, wide_label = wide
    tall_pic = fit(tall_pic, W // 2, box_h - 40)
    im.paste(tall_pic, (M, top)); d.rectangle([M - 1, top - 1, M + tall_pic.width, top + tall_pic.height], outline=LINE, width=2)
    d.text((M + tall_pic.width // 2, top + tall_pic.height + 10), tall_label, font=F(20, True), fill=INK2, anchor="ma")
    x2 = M + tall_pic.width + 60; avail = W - M - x2
    wide_pic = fit(wide_pic, avail, box_h // 2)
    im.paste(wide_pic, (x2, top)); d.rectangle([x2 - 1, top - 1, x2 + wide_pic.width, top + wide_pic.height], outline=LINE, width=2)
    d.text((x2 + wide_pic.width // 2, top + wide_pic.height + 10), wide_label, font=F(20, True), fill=INK2, anchor="ma")
    y = top + wide_pic.height + 60
    for para in caption:
        for line in wrap(d, para, F(22), avail): d.text((x2, y), line, font=F(22), fill=INK2); y += 30
        y += 14
    footer(im, d, n, total); return im

def cover(total):
    im = page(); d = ImageDraw.Draw(im)
    # mark
    cx, cy, r = M + 70, M + 70, 56
    hexp = [(cx + r * __import__("math").cos(__import__("math").radians(a)), cy + r * __import__("math").sin(__import__("math").radians(a))) for a in range(-90, 270, 60)]
    d.polygon(hexp, outline=INK, width=8); d.ellipse([cx - 22, cy - 22, cx + 22, cy + 22], fill=ACC)
    d.text((M + 150, M + 30), "Lumen", font=F(72, True), fill=INK)
    d.text((M + 150, M + 112), "Blackout survivability planner and V2G island orchestrator", font=F(30), fill=INK2)
    d.text((M, M + 260), "Design boards · draft for partner review", font=F(44, True), fill=INK)
    d.text((M, M + 320), "City Resilience Hack 2026 · Tallinn · 14 September 2026", font=F(26), fill=INK2)
    y = M + 420
    d.text((M, y), "Contents", font=F(26, True), fill=INK); y += 44
    for i, t in enumerate(CONTENTS, 2):
        d.text((M, y), f"{i:>2}", font=FM(22), fill=INK3); d.text((M + 60, y), t, font=F(24), fill=INK); y += 36
    notes = ["All operator numbers come from the cold-snap simulation at 08:00 on 15 January (Emergency since 05:48), tick 32 of 288.",
             "The map shows the real 119 resilience cells, district boundaries, critical sites and feeder edges of Tallinn.",
             "Fleet, depot and resident figures are placeholders where the API has no field yet. Personas are synthetic; prices and weather are real.",
             "Interactive version (click any cell, site or feeder): claude.ai artifact 'Lumen', board 'Map · clickable prototype'."]
    y = H - M - 60 - 34 * len(notes)
    for t in notes: d.text((M, y), "·  " + t, font=F(22), fill=INK2); y += 34
    footer(im, d, 1, total); return im

def system_page(n, total):
    im = page(); d = ImageDraw.Draw(im)
    d.text((M, M), "Design system", font=F(34, True), fill=INK)
    y = M + 80
    def swatches(title, items, y):
        d.text((M, y), title, font=F(22, True), fill=INK); y += 36; x = M
        for name, hexv in items:
            rgb = tuple(int(hexv[i:i + 2], 16) for i in (1, 3, 5))
            d.rounded_rectangle([x, y, x + 150, y + 90], radius=8, fill=rgb, outline=LINE)
            d.text((x, y + 100), name, font=F(20, True), fill=INK); d.text((x, y + 126), hexv, font=FM(18), fill=INK3); x += 170
        return y + 170
    y = swatches("Tier colours · semantic only, validated for colour-blind readers", [("T0-D defence", "#d55181"), ("T0 never shed", "#3987e5"), ("T1 last", "#d95926"), ("T2", "#199e70"), ("T3 rotating", "#9085e9"), ("T4 first", "#c98500")], y)
    y = swatches("Status · reserved, always with icon + label", [("Good", "#2fa84f"), ("Warning", "#fab219"), ("Serious", "#ec835a"), ("Critical", "#e0474a")], y)
    y = swatches("Surfaces", [("Console bg", "#0f1216"), ("Console panel", "#151a21"), ("Console line", "#273040"), ("Console accent", "#8ad6ea"), ("Resident bg", "#faf7f2"), ("Resident accent", "#0f6e8c"), ("Resident warm", "#c9622a")], y)
    y = swatches("Supply sources · one cyan ramp", [("Private EVs", "#8ad6ea"), ("Buses", "#4db5d6"), ("Taxi", "#2492b5"), ("Batteries", "#186f8c"), ("Gensets", "#124f66"), ("PV", "#e3c766")], y)
    x2 = W // 2 + 60; y2 = M + 80
    d.text((x2, y2), "Typography", font=F(22, True), fill=INK); y2 += 36
    for t in ["IBM Plex Sans 400 / 500 / 600 for UI text", "IBM Plex Mono 400 / 500 for numbers, ids, timestamps (tabular)", "Console body 12 px on a dense Swiss grid; resident app 14–15 px, one thumb"]:
        d.text((x2, y2), "·  " + t, font=F(21), fill=INK2); y2 += 32
    y2 += 20; d.text((x2, y2), "Interaction model", font=F(22, True), fill=INK); y2 += 36
    for t in ["Hover = summary card · click = inspector drawer · double-click = zoom", "One drawer for everything: cell, site, feeder, island, depot, vehicle", "Drawer tabs: Overview · Telemetry · Power flow · Actions · Log", "Breaker operations are operator-only, with a second confirmation", "Lumen Agent: L1 recommend by default, L2 for pre-approved playbooks with a veto window, never L3", "Expand control in the map header opens the full-screen map with floating panels", "Map: MapLibre + deck.gl over a keyless dark basemap, cached for the offline demo"]:
        d.text((x2, y2), "·  " + t, font=F(21), fill=INK2); y2 += 32
    y2 += 20; d.text((x2, y2), "Open questions for the team", font=F(22, True), fill=INK); y2 += 36
    for i, t in enumerate(["Proposal card as side sheet (shown) or modal?", "Resident crisis actions: four buttons, or 'I'm okay' + 'I need help' only?", "Normal-day console: watchlist as the hero, or the 72 h outlook?", "Depot drawer covers the timeline while a vehicle is selected: acceptable?", "Grid supply points: which 110 kV substations should the twin show, and by name?"], 1):
        d.text((x2, y2), f"{i}.  " + t, font=F(21), fill=INK2); y2 += 32
    footer(im, d, n, total); return im

CONTENTS = ["Operator console · Emergency, cold snap, tick 32", "Operator console · normal day, prevent mode", "Map expanded · feeder selected, inspector drawer",
            "Lumen Agent · proposal card and logo", "Fleet depot · TLT Peterburi tee", "Fleet depot · vehicle selected", "Resident app · everyday, crisis, persona chooser", "QR venue screen", "Design system and open questions"]

def main():
    total = len(CONTENTS) + 1
    pages = [cover(total)]
    pages.append(figure_page(2, total, CONTENTS[0], ["Map with islands, feeder flows and site markers; survival runway strict (Lumen vs site-local baseline); capacity runway total vs essential with the shortfall shaded and one row per source;",
        "capacity gap 6,489 kW with the three levers; event log of risk-state transitions and the islands table with playback."], [(crop("console-emergency.png", 1440, 900), "")]))
    pages.append(figure_page(3, total, CONTENTS[1], ["Grid connected, live Elering and Open-Meteo values, V2G availability per cell on the map, 13-signal precursor watchlist, 72 h outlook with threshold bands,",
        "Prevent tile with today's peak shaving and scheduled L2 playbooks, readiness checklist (water-works backup power finding) and the agent audit log."], [(crop("console-normal.png", 1440, 900), "")]))
    pages.append(figure_page(4, total, CONTENTS[2], ["Full-screen map after the expand control. Site pictograms (hospital, telecom, water, fire, police, ambulance, shelters), bus depots and 110 kV supply points (de-energised). Feeder KES-11 to KES-14 selected:",
        "flow, loading, U / I / f telemetry in kV, A and Hz, 24 h loading vs capacity, breakers, energised path, power-flow check, downstream sites, actions and history. Cells, sites, islands and depots open the same drawer. In the interactive canvas every cell, site and feeder is clickable."], [(crop("map-expanded.png", 1440, 900), "")]))
    pages.append(bento_page(5, total, CONTENTS[3], (crop("proposal-card.png", 480, 880), "Proposal card"), (crop("logo.png", 1440, 560), "Logo · Cell mark"),
        ["Proposal card: why-now rationale, three KPI deltas, setpoint changes, evidence (MILP re-solve, depot telemetry, power-flow check in A and kV), the L1 governance note and approve / edit / reject.",
         "Logo: the Cell mark, a resilience hexagon with an energised core. The core takes the city state colour (normal, watch, warning, emergency, restoration); the outline never changes. Shown with construction grid, console and resident lockups, clear space and the PWA icon."]))
    pages.append(figure_page(6, total, CONTENTS[4], ["Vehicle table with SoC bars, departure protection and commitment; 24 h commitment timeline per bay group; depot policy; an open request from the crisis centre. Rows are clickable."], [(crop("depot.png", 1440, 900), "")]))
    pages.append(figure_page(7, total, CONTENTS[5], ["Inspector for TLT-1042: bay and charger yard plan (26 bays with charger states), single-line network path vehicle › charger › charger group › transformer › feeder LAS-7 › island I4,",
        "charger and session telemetry, actions including 'Show on city map', history."], [(crop("depot-vehicle.png", 1440, 900), "")]))
    pages.append(figure_page(8, total, CONTENTS[6], ["Everyday: warning card, battery-share ring (reserve · available to city · charge target), live price, today's usage with a shifting tip, CO2 and projected bill.",
        "Crisis (auto at Warning or above): outage status, my rotation group strip, my EV's contribution and earnings, nearest powered hub, four two-way actions. Persona chooser is the QR landing page."],
        [(crop("citizen-everyday.png", 390, 844), "Everyday"), (crop("citizen-crisis.png", 390, 844), "Crisis mode"), (crop("persona-chooser.png", 390, 844), "Persona chooser")], layout="row"))
    pages.append(figure_page(9, total, CONTENTS[7], ["Shown on any screen at the venue; the QR opens the persona chooser on a phone. No login; the app works offline after the first open. The QR pattern here is a placeholder."], [(crop("qr-screen.png", 1280, 720), "")]))
    pages.append(system_page(10, total))
    out = os.path.join(HERE, "Lumen-design-boards.pdf")
    pages[0].save(out, "PDF", resolution=DPI, save_all=True, append_images=pages[1:], quality=90)
    print("wrote", out, os.path.getsize(out) // 1024, "KB", len(pages), "pages")

if __name__ == "__main__":
    main()
