"""Operator console boards (1440x900): Main (Emergency, cold snap tick 32), ConsoleNormal (calm day, prevent mode),
MapExpanded (full-screen map with an inspector drawer on a selected feeder)."""
import math
from boards_common import *
from build_realmap import Extent, build_real_map, glyph

W, H = 1440, 900
CSS = f"""
    body {{ margin:0; background:{BG}; color:{INK}; font-family:{SANS}; font-size:12px; -webkit-font-smoothing:antialiased; }}
    a {{ color:#8ad6ea; }} a:hover {{ color:#b9e8f4; }}
    .mono {{ font-family:{MONO}; font-variant-numeric: tabular-nums; }}
    .panel {{ background:{PANEL}; border:1px solid {LINE}; border-radius:4px; }}
    .ph {{ display:flex; align-items:center; justify-content:space-between; height:30px; padding:0 10px; border-bottom:1px solid {LINE}; font-size:11px; font-weight:600; letter-spacing:.04em; text-transform:uppercase; color:{INK2}; }}
    .chip {{ display:inline-flex; align-items:center; gap:6px; height:22px; padding:0 8px; border:1px solid {LINE2}; border-radius:3px; font-size:11px; color:{INK}; background:{PANEL2}; white-space:nowrap; }}
    .kpi {{ display:flex; flex-direction:column; gap:2px; padding:0 14px; border-right:1px solid {LINE}; min-width:0; }}
    .kpi .l {{ font-size:10px; letter-spacing:.06em; text-transform:uppercase; color:{INK3}; white-space:nowrap; }}
    .kpi .v {{ font-family:{MONO}; font-size:16px; font-weight:500; color:{INK}; white-space:nowrap; }}
    .kpi .s {{ font-size:10.5px; color:{INK2}; white-space:nowrap; }}
    .tab {{ height:34px; display:flex; align-items:center; padding:0 12px; font-size:11.5px; color:{INK2}; border-bottom:2px solid transparent; white-space:nowrap; }}
    .tab.on {{ color:{INK}; border-bottom-color:#8ad6ea; }}
    table {{ border-collapse:collapse; width:100%; }}
    th {{ text-align:left; font-size:10px; letter-spacing:.06em; text-transform:uppercase; color:{INK3}; font-weight:500; padding:4px 8px; border-bottom:1px solid {LINE}; white-space:nowrap; }}
    td {{ padding:4px 8px; border-bottom:1px solid {LINE}; font-size:11.5px; color:{INK}; vertical-align:top; }}
    .lt {{ display:inline-block; min-width:30px; text-align:center; padding:1px 5px; border-radius:2px; font-family:{MONO}; font-size:10px; font-weight:500; color:#0f1216; }}
    .legend {{ display:flex; align-items:center; gap:6px; font-size:10.5px; color:{INK2}; }}
    .sw {{ width:10px; height:10px; border-radius:2px; display:inline-block; }}
    .st {{ display:inline-flex; align-items:center; gap:5px; font-size:10.5px; }}
    .st i {{ width:7px; height:7px; border-radius:50%; display:inline-block; }}
    .btn {{ display:inline-flex; align-items:center; justify-content:center; gap:6px; height:28px; padding:0 10px; border-radius:3px; font-size:11.5px; font-weight:600; border:1px solid {LINE2}; color:{INK}; background:{PANEL2}; white-space:nowrap; }}
    .btn.primary {{ background:#8ad6ea; border-color:#8ad6ea; color:#0f1216; }}
    .btn.danger {{ border-color:{CRIT}; color:{CRIT}; background:transparent; }}
"""
def tier_chip(t): return f'<span class="lt" style="background:{TIER[t]}">{t}</span>'
def dot(c): return f'<span style="display:inline-block; width:6px; height:6px; border-radius:50%; background:{c}; margin-right:6px;"></span>'

# ---------- shell ----------
def topbar(mode):
    if mode == "emergency":
        core, state = CRIT, f'<span class="chip" style="border-color:{CRIT}; color:{CRIT}; background:rgba(224,71,74,.10); font-weight:600; letter-spacing:.06em;">{icon("alert",13,CRIT)} EMERGENCY · since 05:48</span>'
        scen = '<span class="chip">Cold snap −24 °C · 72 h {c}</span><span class="chip">Islanding: <b style="font-weight:600;">coordinated</b> {c}</span>'.format(c=icon('chevd',12,INK3))
        clock = '<span class="chip mono">15 Jan <b style="font-weight:600;">08:00</b> · tick 32/288</span>'
        live = f'<span style="padding:0 6px; height:16px; line-height:16px; border-radius:2px; background:{LINE2}; font-size:10px;">SNAPSHOT</span><span style="padding:0 6px; height:16px; line-height:16px; font-size:10px; color:{INK3};">LIVE</span>'
    else:
        core, state = "#8ad6ea", f'<span class="chip" style="border-color:{GOOD}; color:{GOOD}; background:rgba(47,168,79,.10); font-weight:600; letter-spacing:.06em;">{icon("check",13,GOOD)} NORMAL · grid-connected</span>'
        scen = '<span class="chip">Live · Elering + Open-Meteo {c}</span><span class="chip">Mode: <b style="font-weight:600;">prevent</b> {c}</span>'.format(c=icon('chevd',12,INK3))
        clock = '<span class="chip mono">14 Sep <b style="font-weight:600;">10:15</b> · live</span>'
        live = f'<span style="padding:0 6px; height:16px; line-height:16px; font-size:10px; color:{INK3};">SNAPSHOT</span><span style="padding:0 6px; height:16px; line-height:16px; border-radius:2px; background:{LINE2}; font-size:10px;">LIVE</span>'
    return f"""
<header style="display:flex; align-items:center; height:48px; padding:0 14px; gap:14px; border-bottom:1px solid {LINE}; background:{PANEL};">
  <div style="display:flex; align-items:center; gap:8px; padding-right:14px; border-right:1px solid {LINE};">
    {logo(20, INK, core)}<span style="font-weight:600; font-size:14px; letter-spacing:.02em;">Lumen</span><span style="color:{INK3}; font-size:11px;">Operator console</span>
  </div>
  <div style="display:flex; align-items:center; gap:8px;"><span class="chip">{icon('pin',13,INK2)} Tallinn</span>{scen}</div>
  <div style="flex:1;"></div>
  <div style="display:flex; align-items:center; gap:10px;">
    {state}{clock}
    <span class="chip" style="gap:4px; padding:0 4px;">{live}</span>
    <span class="chip">{icon('cpu',13,INK2)} Agent · L1 · <span style="color:{GOOD};">online</span> {icon('pause',12,INK2)}</span>
    <span class="chip">{icon('user',13,INK2)}</span>
  </div>
</header>"""

def fleet_strip(mode):
    if mode == "emergency":
        kpis = [("Enrolled EVs", "7,840", "private + fleets"), ("Plugged in", "4,912", "62.7 % of enrolled"),
                ("V2G available", "1,634 · 49.1 MWh", "cold derate −28 % · 1,296 committed"), ("Discharging now", "1,102 · 7.7 MW", "avg 7.0 kW per EV"),
                ("Buses at depot", "96 / 142", "9.6 MWh · 8.1 MW"), ("Gensets", "41 on · 18.2 MW", "fuel median 31 h · min 8 h"),
                ("Grid import · PV", "0 MW · 0 MW", "Estlink 2 trip 05:48 · night"), ("Essential served", "56.0 / 62.5 MW", "89.6 % · T0-D, T0 at 100 %")]
    else:
        kpis = [("Enrolled EVs", "7,840", "+38 this week"), ("Plugged in", "3,210", "smart charging 2,904"),
                ("Flexibility now", "21.4 MW", "V2G-capable · offered to Elering 4 MW"), ("Fleet SoC", "61 % avg", "readiness target 90 % in 3.5 h"),
                ("City import", "312 MW", "Elering live · 10:15"), ("Frequency", "49.98 Hz", "Elering live · nominal"),
                ("Reserve margin", "11.4 %", "watch < 6 % · warning < 4 %"), ("NPS price", "84.2 €/MWh", "peak 17–20 · 142 €/MWh")]
    cells = "".join(f'<div class="kpi"><span class="l">{l}</span><span class="v">{v}</span><span class="s">{s}</span></div>' for l, v, s in kpis)
    return f'<section style="display:flex; align-items:stretch; height:64px; padding:8px 0; border-bottom:1px solid {LINE}; background:{BG};">{cells}</section>'

# ---------- map panel ----------
def layers_box(mode):
    layers = [("Cells", True), ("Sites", True), ("Islands", mode == "emergency"), ("Flows", mode == "emergency"), ("EV availability", mode == "normal"), ("Chargers", False), ("Weather", False), ("Feeders", False)]
    toggles = "".join(f'<label style="display:flex; align-items:center; gap:7px; height:22px; font-size:11px; color:{INK if on else INK2};"><span style="width:12px; height:12px; border-radius:2px; border:1px solid {LINE2}; background:{"#8ad6ea" if on else "transparent"};"></span>{n}</label>' for n, on in layers)
    return f'<div style="position:absolute; left:12px; top:12px; display:flex; flex-direction:column; padding:6px 10px; background:rgba(15,18,22,.88); border:1px solid {LINE}; border-radius:4px;"><span style="font-size:10px; letter-spacing:.06em; text-transform:uppercase; color:{INK3}; margin-bottom:2px;">Layers</span>{toggles}</div>'

def legend_box(mode):
    if mode == "emergency":
        rows = [f'<span class="legend"><span class="sw" style="background:#1d7d6b; opacity:.6; border:1px solid #3fc2a8;"></span>Island · essential served</span>',
                f'<span class="legend"><span class="sw" style="background:#8a8a2a; opacity:.5; border:1px solid #a9a93c;"></span>T3 rotation · group on</span>',
                f'<span class="legend"><span class="sw" style="background:#0d1117; border:1px solid #334155;"></span>Dark · unserved</span>',
                f'<span class="legend"><span style="display:inline-block; width:14px; border-top:1.5px solid #8ad6ea;"></span>Feeder flow (kW) &nbsp;<span class="sw" style="background:transparent; border:1px dashed #3a4657;"></span>District</span>']
    else:
        ramp = "".join(f'<span style="width:12px; height:10px; background:#8ad6ea; opacity:{o};"></span>' for o in (.1, .2, .3, .4, .5))
        rows = [f'<span class="legend"><span style="display:inline-flex;">{ramp}</span>V2G available per cell · 0 → 3.2 MWh</span>',
                f'<span class="legend"><span class="sw" style="background:transparent; border:1px dashed #3a4657;"></span>District &nbsp;·&nbsp; all 119 cells grid-energised</span>']
    g = lambda kind, fill, shape="circle", ink="#ffffff", stroke="#0f1216": f'<svg width="14" height="14" viewBox="0 0 14 14" style="margin-right:3px; vertical-align:-3px;">{glyph(kind, 7, 7, 6, fill, shape=shape, ink=ink, stroke=stroke)}</svg>'
    grid_g = g("grid", "#2a3140", "square", "#7c8797", "#e0474a") if mode == "emergency" else g("grid", "#e6eaf0", "square", "#0f1216")
    rows.append(f'<span class="legend">{g("hospital", TIER["T0"])}Hospital &nbsp;{g("telecom", TIER["T0"])}Telecom &nbsp;{g("wastewater_plant", TIER["T0"])}Water &nbsp;{g("fire_station", TIER["T0-D"])}Fire &nbsp;{g("police", TIER["T0-D"])}Police &nbsp;{g("ambulance_station", TIER["T0-D"])}Ambulance</span>')
    rows.append(f'<span class="legend">{g("airport", TIER["T0-D"], "square")}Airport &nbsp;{g("port", TIER["T0-D"], "square")}Port &nbsp;{g("rail_station", TIER["T1"], "square")}Rail &nbsp;{g("bus", "#4db5d6", "square", "#0f1216")}Bus depot &nbsp;{g("tram_depot", TIER["T4"], "square")}Tram depot &nbsp;<span style="display:inline-block; width:8px; height:8px; border:1.5px solid {TIER["T0-D"]}; transform:rotate(45deg); margin:0 5px 0 2px;"></span>Defence (opaque)</span>')
    rows.append(f'<span class="legend"><span class="sw" style="background:{TIER["T1"]}; border-radius:50%; width:7px; height:7px; margin:0 6px 0 3px;"></span>T1 shelter &nbsp;{grid_g}Grid supply 110 kV{" · de-energised" if mode == "emergency" else ""} &nbsp;<span style="color:{INK3};">pharmacy · fuel · cold chain · industry · chargers at zoom ≥ 13</span></span>')
    return f'<div style="position:absolute; left:12px; bottom:12px; display:flex; flex-direction:column; gap:5px; padding:8px 10px; background:rgba(15,18,22,.88); border:1px solid {LINE}; border-radius:4px;">{"".join(rows)}</div>'

def hover_card(mode):
    if mode == "emergency":
        title, chip = "kesklinna-c11 · Kesklinn", f'<span class="chip" style="height:18px; font-size:10px; color:#3fc2a8; border-color:#1d7d6b;">island I2</span>'
        rows = [("Population", "3,812"), ("Essential / total demand", "1,240 / 3,080 kW"), ("Served", "T0-D · T0 · T1 · T2"), ("EVs plugged / V2G / discharging", "212 / 96 / 41"), ("EV energy available", "2.9 MWh"), ("Grid-forming", "ITK genset 1.8 MW"), ("Feeder headroom", "1.1 / 4.0 MW")]
    else:
        title, chip = "kesklinna-c11 · Kesklinn", f'<span class="chip" style="height:18px; font-size:10px; color:{GOOD}; border-color:{GOOD};">grid</span>'
        rows = [("Population", "3,812"), ("Demand now", "2,140 kW"), ("EVs enrolled / plugged / V2G", "412 / 260 / 88"), ("V2G available", "2.9 MWh · 0.6 MW"), ("Sites", "14 · T0 2 · T0-D 3 · T1 4"), ("Gensets on site", "2 · fuel 26 h / 31 h"), ("Feeder headroom", "2.9 / 4.0 MW")]
    tr = "".join(f'<tr><td style="padding:2px 0; border:0; color:{INK2};">{k}</td><td class="mono" style="padding:2px 0; border:0; text-align:right; white-space:nowrap;">{v}</td></tr>' for k, v in rows)
    return f'<div style="position:absolute; right:12px; bottom:26px; width:250px; padding:8px 10px; background:rgba(21,26,33,.96); border:1px solid {LINE2}; border-radius:4px; box-shadow:0 8px 24px rgba(0,0,0,.5);"><div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:4px;"><span class="mono" style="font-weight:500;">{title}</span>{chip}</div><table style="font-size:11px;">{tr}</table><div style="margin-top:6px; font-size:10px; color:{INK3};">click for details · double-click to zoom</div></div>'

def map_panel(w, h, mode):
    ext = Extent("tallinn-dark")
    sub = "7 islands · T3 rotation 6 groups × 2 h" if mode == "emergency" else "all cells energised · 21.4 MW V2G flexibility"
    return f"""
<section class="panel" style="position:relative; width:{w}px; height:{h}px; overflow:hidden; display:flex; flex-direction:column;">
  <div class="ph"><span>Resilience cells · 119 cells · 8 districts · pop 449,997</span>
    <span style="display:flex; gap:8px; align-items:center; text-transform:none; letter-spacing:0; font-weight:400;">
      <span class="chip" style="height:20px;">{icon('search',12,INK2)} find cell / site / feeder</span>
      <span class="chip" style="height:20px;">{sub}</span>
      <span class="chip" style="height:20px; padding:0 6px;" title="Expand map">{icon('expand',13,INK)}</span>
    </span></div>
  <div style="position:relative; flex:1;">{build_real_map(ext, mode)}{layers_box(mode)}{legend_box(mode)}{hover_card(mode)}</div>
</section>"""

# ---------- right column: emergency ----------
def survival_panel(w):
    rows = [("T0-D", 72, 6.0), ("T0", 72, 6.0), ("T1", 6.0, 0.0), ("T2", 4.0, 2.0), ("T3", None, None), ("T4", 0, 0)]
    bw = w - 24 - 46 - 100 - 20
    def bar(val, color, outline=False):
        if val is None: return f'<div style="height:8px; width:{bw}px; background:repeating-linear-gradient(90deg,{TIER["T3"]} 0 {bw/6-2}px, transparent {bw/6-2}px {bw/6}px); opacity:.85; border-radius:2px;"></div>'
        px = max(2, round(bw * val / 72))
        return (f'<div style="height:4px; width:{px}px; border:1px solid {INK3}; border-radius:2px; box-sizing:border-box;"></div>' if outline
                else f'<div style="height:8px; width:{px}px; background:{color}; border-radius:2px;"></div>')
    lines = ""
    for t, lum, base in rows:
        val = "6 grp × 2 h" if t == "T3" else f'<b style="font-weight:600; color:{INK};">{lum:g} h</b> <span style="color:{INK3};">vs {base:g} h</span>'
        lines += f'<div style="display:flex; align-items:center; gap:10px; height:20px;"><div style="width:46px;">{tier_chip(t)}</div><div style="display:flex; flex-direction:column; gap:2px; width:{bw}px;">{bar(lum, TIER[t])}{bar(base, INK3, True) if t != "T3" else ""}</div><div class="mono" style="width:100px; text-align:right; font-size:11px; color:{INK2}; white-space:nowrap;">{val}</div></div>'
    ticks = "".join(f"<span>{h}</span>" for h in (0, 12, 24, 36, 48, 60, 72))
    return f"""
<section class="panel" style="width:{w}px; height:176px; box-sizing:border-box; display:flex; flex-direction:column;">
  <div class="ph"><span>Survival runway · strict</span><span style="display:flex; gap:10px; text-transform:none; letter-spacing:0; font-weight:400;"><span class="legend"><span class="sw" style="background:{INK2};"></span>Lumen</span><span class="legend"><span class="sw" style="border:1px solid {INK3}; background:transparent;"></span>Site-local baseline</span></span></div>
  <div style="padding:6px 12px 4px;">{lines}<div class="mono" style="display:flex; justify-content:space-between; width:{bw}px; margin-left:56px; font-size:9.5px; color:{INK3}; padding-top:2px; border-top:1px solid {LINE};">{ticks}</div></div>
</section>"""

def _series():
    def ev(t): return max(0, 49.1 * math.exp(-t / 26) - 2)
    def bus(t): return max(0, 9.6 * math.exp(-t / 20))
    def taxi(t): return max(0, 6.0 * math.exp(-t / 16))
    def bat(t): return 4.5 if t < 30 else 4.5 * math.exp(-(t - 30) / 6)
    def gen(t): return 18.2 if t < 31 else 8.0 if t < 58 else 0.0
    def pv(t): hr = t % 24; return 1.6 * max(0, math.sin((hr - 9) / 6 * math.pi)) if 9 <= hr <= 15 else 0
    def dem(t): hr = t % 24; return 62.5 + 4 * math.cos((hr - 4) / 24 * 2 * math.pi)
    return [ev, bus, taxi, bat, gen, pv], dem

def capacity_panel(w, h):
    """Top: total available vs essential demand with the shortfall shaded. Bottom: one row per source, own baseline."""
    series, dem = _series()
    hours = list(range(0, 73))
    pw = w - 2
    L, R = 44, 14
    cw = pw - L - R
    top_h = h - 30 - 6 * 16 - 10
    T, ch = 12, top_h - 26
    ymax = 90
    def X(t): return L + cw * t / 72
    def Y(v): return T + ch * (1 - v / ymax)
    total = [sum(f(t) for f in series) for t in hours]
    demand = [dem(t) for t in hours]
    tot_pts = " ".join(f"{X(t):.1f},{Y(total[k]):.1f}" for k, t in enumerate(hours))
    dem_pts = " ".join(f"{X(t):.1f},{Y(demand[k]):.1f}" for k, t in enumerate(hours))
    area = tot_pts + " " + " ".join(f"{X(t):.1f},{Y(0):.1f}" for t in reversed(hours))
    # shortfall polygon(s): where demand > total
    short = ""; seg = []
    for k, t in enumerate(hours):
        if demand[k] > total[k]: seg.append(k)
        if (demand[k] <= total[k] or t == 72) and seg:
            up = " ".join(f"{X(hours[i]):.1f},{Y(demand[i]):.1f}" for i in seg); dn = " ".join(f"{X(hours[i]):.1f},{Y(total[i]):.1f}" for i in reversed(seg))
            short += f'<polygon points="{up} {dn}" fill="{SERIOUS}" fill-opacity=".28"/>'; seg = []
    gap_t = next((t for k, t in enumerate(hours) if demand[k] > total[k]), None)
    grid = "".join(f'<line x1="{L}" x2="{L+cw}" y1="{Y(v):.1f}" y2="{Y(v):.1f}" stroke="{LINE}"/><text x="{L-6}" y="{Y(v)+3:.1f}" text-anchor="end" font-family="{MONO}" font-size="9" fill="{INK3}">{v}</text>' for v in (0, 30, 60, 90))
    xt = "".join(f'<text x="{X(t):.1f}" y="{T+ch+13}" text-anchor="middle" font-family="{MONO}" font-size="9" fill="{INK3}">{t} h</text>' for t in (0, 12, 24, 36, 48, 60, 72))
    now = f'<line x1="{X(8):.1f}" x2="{X(8):.1f}" y1="{T}" y2="{T+ch}" stroke="{INK}" stroke-dasharray="2 2"/><text x="{X(8)+4:.1f}" y="{T+9}" font-family="{MONO}" font-size="9" fill="{INK}">now</text>'
    gap_lbl = f'<text x="{X(gap_t)+4:.1f}" y="{Y(demand[gap_t])-6:.1f}" font-family="{SANS}" font-size="9.5" fill="{SERIOUS}">shortfall from {gap_t} h</text>' if gap_t else ""
    top = (f'<svg width="{pw}" height="{top_h}" viewBox="0 0 {pw} {top_h}" style="display:block;">{grid}<polygon points="{area}" fill="#8ad6ea" fill-opacity=".10"/>{short}'
           f'<polyline points="{tot_pts}" fill="none" stroke="#8ad6ea" stroke-width="2"/><polyline points="{dem_pts}" fill="none" stroke="{INK}" stroke-width="1.6" stroke-dasharray="5 3"/>'
           f'<text x="{X(60):.1f}" y="{Y(demand[60])-5:.1f}" font-family="{SANS}" font-size="9.5" fill="{INK}">essential demand</text><text x="{X(40):.1f}" y="{Y(total[40])+11:.1f}" font-family="{SANS}" font-size="9.5" fill="#8ad6ea">total available</text>'
           f'{gap_lbl}{now}{xt}<text x="{L}" y="{T-3}" font-family="{MONO}" font-size="9" fill="{INK3}">MW</text></svg>')
    # per-source rows with own baseline
    rows = ""
    lab_w, val_w = 92, 128
    sw = pw - lab_w - val_w - 24
    for (name, col), f in zip(SRC, series):
        vals = [f(t) for t in hours]; vmax = max(max(vals), 0.1)
        pts = " ".join(f"{12 + sw * t / 72:.1f},{14 - 12 * v / vmax:.1f}" for t, v in zip(hours, vals))
        nowv = f(8); energy = sum(vals)
        rows += (f'<div style="display:flex; align-items:center; height:16px; padding:0 12px; gap:8px;"><span style="display:flex; align-items:center; gap:6px; width:{lab_w}px; font-size:10.5px; color:{INK2};"><span class="sw" style="background:{col}; width:8px; height:8px; flex:none;"></span><span style="white-space:nowrap;">{name.split(" (")[0].replace(" + vans", "")}</span></span>'
                 f'<svg width="{sw+12}" height="16" viewBox="0 0 {sw+12} 16"><line x1="12" x2="{sw+12}" y1="14.5" y2="14.5" stroke="{LINE}"/><polyline points="{pts}" fill="none" stroke="{col}" stroke-width="1.5"/></svg>'
                 f'<span class="mono" style="width:{val_w}px; display:flex; justify-content:flex-end; gap:8px; font-size:10.5px; color:{INK}; white-space:nowrap;"><span style="width:52px; text-align:right;">{nowv:.1f} MW</span><span style="width:62px; text-align:right; color:{INK3};">{energy/1000:.2f} GWh</span></span></div>')
    return f"""
<section class="panel" style="width:{w}px; height:{h}px; box-sizing:border-box; display:flex; flex-direction:column; overflow:hidden;">
  <div class="ph"><span>Capacity runway · available vs essential</span><span style="text-transform:none; letter-spacing:0; font-weight:400; color:{INK3};">now · 72 h energy per source</span></div>
  {top}
  <div style="display:flex; flex-direction:column; padding:2px 0 4px;">{rows}</div>
</section>"""

def gap_tile(w):
    return f"""
<section class="panel" style="width:{w}px; height:76px; box-sizing:border-box; display:flex; align-items:stretch;">
  <div style="flex:1; padding:6px 12px; border-right:1px solid {LINE};"><div style="font-size:10px; letter-spacing:.06em; text-transform:uppercase; color:{INK3};">Capacity gap · T1 at peak</div><div class="mono" style="font-size:18px; font-weight:500; color:{SERIOUS}; margin-top:2px;">−6,489 kW</div><div style="font-size:10.5px; color:{INK2};">essential 62,485 kW vs DER 55,996 kW</div></div>
  <div style="flex:1.4; padding:6px 12px; display:flex; flex-direction:column; gap:2px; font-size:11px;"><div style="font-size:10px; letter-spacing:.06em; text-transform:uppercase; color:{INK3};">Levers to close</div>
    <div style="display:flex; justify-content:space-between;"><span>Bus depot V2G (142 buses)</span><span class="mono" style="color:{GOOD};">+5,670 kW</span></div>
    <div style="display:flex; justify-content:space-between;"><span>Private V2G 20 → 30 %</span><span class="mono" style="color:{GOOD};">+4,042 kW</span></div>
    <div style="display:flex; justify-content:space-between;"><span>Water-works gensets</span><span class="mono" style="color:{GOOD};">+108 kW</span></div></div>
</section>"""

# ---------- right column: normal ----------
def risk_panel(w):
    sig = [("Reserve margin", "11.4 %", "< 6 %", "2 h", GOOD), ("Frequency", "49.98 Hz", "± 0.2 Hz", "live", GOOD), ("Import capacity", "1,016 MW", "< 600 MW", "live", GOOD),
           ("Forecast min temp", "−3 °C", "< −15 °C", "72 h", GOOD), ("Wind gust (Thu)", "26 m/s", "> 20 m/s", "62 h", WARN), ("Cyber anomaly", "0.12", "> 0.60", "live", GOOD),
           ("Genset fuel · min", "31 h", "< 12 h", "live", GOOD), ("Kp index", "3", "≥ 7", "48 h", GOOD)]
    rows = "".join(f'<tr><td>{dot(c)}{n}</td><td class="mono" style="text-align:right;">{v}</td><td class="mono" style="color:{INK3}; text-align:right;">{th}</td><td class="mono" style="color:{INK2}; text-align:right;">{lead}</td></tr>' for n, v, th, lead, c in sig)
    return f"""
<section class="panel" style="width:{w}px; height:264px; box-sizing:border-box; display:flex; flex-direction:column; overflow:hidden;">
  <div class="ph"><span>Precursor watchlist · 13 signals</span><span style="text-transform:none; letter-spacing:0; font-weight:400;"><span class="st"><i style="background:{GOOD};"></i>12 normal</span> &nbsp;<span class="st"><i style="background:{WARN};"></i>1 watch</span></span></div>
  <table><thead><tr><th>Signal</th><th style="text-align:right;">Value</th><th style="text-align:right;">Threshold</th><th style="text-align:right;">Lead</th></tr></thead><tbody>{rows}</tbody></table>
</section>"""

def forecast_panel(w, h):
    hours = list(range(0, 73))
    def mini(title, unit, f, col, band=None):
        vals = [f(t) for t in hours]; vmin, vmax = min(vals), max(vals); rng = (vmax - vmin) or 1
        mw, mh = (w - 2 - 36) / 2, (h - 30 - 30) / 2 - 6
        pts = " ".join(f"{6 + (mw-12) * t / 72:.1f},{18 + (mh-26) * (1 - (v - vmin) / rng):.1f}" for t, v in zip(hours, vals))
        b = f'<rect x="6" y="{18 + (mh-26) * (1 - (band - vmin) / rng):.1f}" width="{mw-12}" height="{mh-18-(mh-26)*(1-(band-vmin)/rng)+8:.1f}" fill="{WARN}" fill-opacity=".10"/>' if band is not None else ""
        return (f'<div style="display:flex; flex-direction:column;"><span style="display:flex; justify-content:space-between; font-size:10.5px; color:{INK2};"><span>{title}</span><span class="mono" style="color:{INK};">{vals[0]:.0f}{unit} → {vals[-1]:.0f}{unit}</span></span>'
                f'<svg width="{mw:.0f}" height="{mh:.0f}" viewBox="0 0 {mw:.0f} {mh:.0f}">{b}<polyline points="{pts}" fill="none" stroke="{col}" stroke-width="1.6"/></svg></div>')
    charts = [mini("Temperature", " °C", lambda t: 8 - 6 * t / 72 + 3 * math.sin(t / 24 * 2 * math.pi), "#8ad6ea"),
              mini("Wind gust", " m/s", lambda t: 10 + 16 * math.exp(-((t - 62) / 8) ** 2), "#4db5d6", band=20),
              mini("Reserve margin", " %", lambda t: 11 - 4 * math.exp(-((t - 31) / 6) ** 2) - 2 * math.exp(-((t - 55) / 6) ** 2), GOOD, band=6),
              mini("NPS price", " €", lambda t: 84 + 58 * max(0, math.sin((t - 11) / 24 * 2 * math.pi)) ** 3, "#c98500")]
    return f"""
<section class="panel" style="width:{w}px; height:{h}px; box-sizing:border-box; display:flex; flex-direction:column; overflow:hidden;">
  <div class="ph"><span>72 h outlook · Open-Meteo + Elering</span><span style="text-transform:none; letter-spacing:0; font-weight:400; color:{INK3};">shaded = threshold band</span></div>
  <div style="display:grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap:6px 12px; padding:8px 12px;">{"".join(charts)}</div>
</section>"""

def prevent_tile(w):
    return f"""
<section class="panel" style="width:{w}px; height:84px; box-sizing:border-box; display:flex; align-items:stretch;">
  <div style="flex:1; padding:8px 12px; border-right:1px solid {LINE};"><div style="font-size:10px; letter-spacing:.06em; text-transform:uppercase; color:{INK3};">Prevent · today</div><div class="mono" style="font-size:18px; font-weight:500; color:{GOOD}; margin-top:2px;">−2.1 MW peak</div><div style="font-size:10.5px; color:{INK2};">EV charging deferred 17–20 · rotation not needed</div></div>
  <div style="flex:1.4; padding:8px 12px; display:flex; flex-direction:column; gap:3px; font-size:11px;"><div style="font-size:10px; letter-spacing:.06em; text-transform:uppercase; color:{INK3};">Scheduled · L2 playbooks</div>
    <div style="display:flex; justify-content:space-between;"><span>Pre-heat 340 buildings</span><span class="mono" style="color:{INK2};">15:00 · approved</span></div>
    <div style="display:flex; justify-content:space-between;"><span>FCR offer 4 MW to Elering</span><span class="mono" style="color:{INK2};">17:00 · veto 10 min</span></div>
    <div style="display:flex; justify-content:space-between;"><span>Storm pre-charge to 90 %</span><span class="mono" style="color:{WARN};">Thu 14:00 · proposed</span></div></div>
</section>"""

# ---------- bottom ----------
def playback(mode):
    if mode == "emergency":
        return f'<span class="chip" style="height:22px;">{icon("play",12,INK2)} play</span><span class="chip" style="height:22px;">×16</span><span class="chip mono" style="height:22px; gap:0; padding:0; width:220px; position:relative; overflow:hidden;"><span style="position:absolute; left:0; top:0; bottom:0; width:11.1%; background:{LINE2};"></span><span style="position:relative; padding:0 8px; font-size:10px; color:{INK2};">tick 32 / 288 · 08:00</span></span>'
    return f'<span class="chip" style="height:22px;">{icon("clock",12,INK2)} last 24 h</span><span class="chip" style="height:22px;">{icon("wave",12,INK2)} Elering feed · 10:15:04</span>'

def bottom(w, h, mode):
    if mode == "emergency":
        tabs = ["Event log", "Islands", "Dispatch", "Power flow", "Feeders · pandapower", "Actions", "Agent audit"]
        left = [("00:00", "Normal → Watch", "Open-Meteo: min −24 °C in 14 h · heating load ×1.8 forecast", "forecast", INK2), ("02:15", "Watch → Warning", "Elering reserve margin 4.1 % < 6 % · NPS 412 €/MWh", "grid", WARN),
                ("03:00", "Warning → Readiness", "Proposal #17 pre-charge fleet to 90 % · L2 · veto 10 min · approved", "readiness", WARN), ("05:48", "Readiness → Emergency", "Import 0 MW · f 49.62 Hz · Estlink 2 trip · 119 cells de-energised", "grid", CRIT),
                ("06:00", "Islands formed", "7 islands · 27 cells · 41 gensets grid-forming · MILP 0.4 s · 56.0 MW served", "dispatch", INK2), ("07:45", "Fuel warning", "Mustamäe water works genset 8 h remaining · refuel task open", "asset", SERIOUS)]
        lrows = "".join(f'<tr><td class="mono" style="color:{INK2}; width:52px;">{t}</td><td style="width:170px;">{dot(c)}{e}</td><td style="color:{INK2};">{d}</td><td class="mono" style="color:{INK3}; width:70px;">{s}</td></tr>' for t, e, d, s, c in left)
        lhead = "<tr><th>Time</th><th>Transition / event</th><th>Evidence</th><th>Source</th></tr>"
        isl = [("I1", "PERH · Mustamäe", 4, "2.4 MW genset", "12.6 / 12.6", "+1.1"), ("I2", "ITK · Kesklinn", 4, "1.8 MW genset", "9.8 / 9.8", "+0.6"), ("I3", "LTK · Põhja-Tallinn", 4, "1.1 MW genset", "5.2 / 5.2", "+0.3"),
               ("I4", "Shelter · Lasnamäe", 4, "Peterburi depot 8.1 MW", "6.1 / 7.4", "−1.3"), ("I5", "Rescue · Nõmme", 4, "battery 1.2 MW", "2.9 / 2.9", "+0.2"), ("I6", "Ambulance · Kristiine", 4, "genset 0.6 MW", "3.3 / 3.3", "+0.1"), ("I7", "Pharmacy · Pirita", 3, "V2G hub 0.7 MW", "1.9 / 2.4", "−0.5")]
        rrows = "".join(f'<tr><td class="mono">{i}</td><td style="white-space:nowrap;">{n}</td><td class="mono" style="text-align:right;">{c}</td><td style="color:{INK2}; white-space:nowrap;">{gf}</td><td class="mono" style="text-align:right; white-space:nowrap;">{s}</td><td class="mono" style="text-align:right; color:{GOOD if m.startswith("+") else SERIOUS};">{m}</td></tr>' for i, n, c, gf, s, m in isl)
        rhead = '<tr><th>Island</th><th>Anchor</th><th style="text-align:right;">Cells</th><th>Grid-forming</th><th style="text-align:right;">Served / essential MW</th><th style="text-align:right;">Margin</th></tr>'
    else:
        tabs = ["Readiness checklist", "Watchlist", "Smart charging", "Elering live", "Weather", "Agent audit"]
        left = [("Genset fuel confirmed", "41 / 41 sites", "Rescue Board", "today 08:00", GOOD), ("Water-works backup power", "0 / 3 sites", "Tallinna Vesi", "finding · open", SERIOUS), ("Shelters pre-assigned", "38 / 38", "Social welfare", "12 Sep", GOOD),
                ("Alert templates ET · RU · UK · EN", "4 / 4 reviewed", "Comms", "10 Sep", GOOD), ("Charger OCPP heartbeat", "1,102 / 1,140", "Elektrilevi", "live", WARN), ("Fleet enrolment", "7,840 (+38)", "Lumen", "live", GOOD)]
        lrows = "".join(f'<tr><td>{dot(c)}{n}</td><td class="mono" style="text-align:right;">{v}</td><td style="color:{INK2};">{o}</td><td class="mono" style="color:{INK3};">{w_}</td></tr>' for n, v, o, w_, c in left)
        lhead = '<tr><th>Item</th><th style="text-align:right;">Status</th><th>Owner</th><th>Checked</th></tr>'
        aud = [("10:02", "watcher", "no state change · 13 signals evaluated · 0.6 s", INK2), ("09:15", "alert draft", "'Storm Thursday' resident warning · L2 · sent after veto window", WARN), ("08:40", "forecast", "Open-Meteo 12×12 grid refreshed · PV yield tomorrow 2.1 MWh", INK2),
               ("07:30", "proposal #21", "defer 2.1 MW EV charging 17–20 · approved by duty officer", GOOD), ("06:00", "report", "daily readiness summary emailed · 3 findings", INK2)]
        rrows = "".join(f'<tr><td class="mono" style="color:{INK2}; width:48px;">{t}</td><td style="white-space:nowrap;">{dot(c)}{k}</td><td style="color:{INK2};">{d}</td></tr>' for t, k, d, c in aud)
        rhead = "<tr><th>Time</th><th>Agent action</th><th>Detail · audit log</th></tr>"
    tabbar = "".join(f'<div class="tab{" on" if i == 0 else ""}">{n}</div>' for i, n in enumerate(tabs))
    return f"""
<section class="panel" style="width:{w}px; height:{h}px; display:flex; flex-direction:column; overflow:hidden;">
  <div style="display:flex; align-items:center; border-bottom:1px solid {LINE}; padding:0 4px;">{tabbar}<div style="flex:1;"></div><div style="display:flex; align-items:center; gap:6px; padding-right:8px;">{playback(mode)}</div></div>
  <div style="display:flex; flex:1; min-height:0;">
    <div style="flex:1.35; overflow:hidden; border-right:1px solid {LINE};"><table><thead>{lhead}</thead><tbody>{lrows}</tbody></table></div>
    <div style="flex:1; overflow:hidden;"><table><thead>{rhead}</thead><tbody>{rrows}</tbody></table></div>
  </div>
</section>"""

# ---------- boards ----------
def console(mode, out):
    pad, gap, right_w, bottom_h = 12, 12, 520, 224
    map_w = W - 2 * pad - gap - right_w
    mid_h = H - 48 - 64 - 2 * pad - gap - bottom_h
    if mode == "emergency":
        right = survival_panel(right_w) + capacity_panel(right_w, mid_h - 176 - 76 - 2 * gap) + gap_tile(right_w)
    else:
        right = risk_panel(right_w) + forecast_panel(right_w, mid_h - 264 - 84 - 2 * gap) + prevent_tile(right_w)
    body = f"""
<div style="width:{W}px; height:{H}px; overflow:hidden; display:flex; flex-direction:column; background:{BG};">
  {topbar(mode)}{fleet_strip(mode)}
  <div style="display:flex; gap:{gap}px; padding:{pad}px; flex:1; min-height:0;">{map_panel(map_w, mid_h, mode)}<div style="display:flex; flex-direction:column; gap:{gap}px; width:{right_w}px;">{right}</div></div>
  <div style="padding:0 {pad}px {pad}px;">{bottom(W - 2 * pad, bottom_h, mode)}</div>
</div>"""
    write(out, head(CSS) + body + TAIL)

def inspector():
    tabs = "".join(f'<div class="tab{" on" if i == 0 else ""}" style="height:30px; padding:0 10px;">{n}</div>' for i, n in enumerate(["Overview", "Telemetry", "Power flow", "Actions", "Log"]))
    kv = lambda k, v: f'<div style="display:flex; justify-content:space-between; gap:10px; font-size:11.5px; padding:4px 0; border-bottom:1px solid {LINE};"><span style="color:{INK2};">{k}</span><span class="mono" style="text-align:right;">{v}</span></div>'
    hours = list(range(0, 25)); load = [0 if t < 6 else 900 + 240 * math.sin((t - 6) / 4) + 60 * t for t in hours]
    pts = " ".join(f"{6 + 300 * t / 24:.1f},{40 - 34 * v / 4000:.1f}" for t, v in zip(hours, load))
    spark = f'<svg width="312" height="44" viewBox="0 0 312 44"><line x1="6" x2="306" y1="6" y2="6" stroke="{SERIOUS}" stroke-dasharray="3 3"/><text x="306" y="15" text-anchor="end" font-family="{MONO}" font-size="8.5" fill="{SERIOUS}">cap 4,000 kW</text><line x1="6" x2="306" y1="40" y2="40" stroke="{LINE}"/><polyline points="{pts}" fill="none" stroke="#8ad6ea" stroke-width="1.6"/><line x1="{6+300*8/24:.1f}" x2="{6+300*8/24:.1f}" y1="6" y2="40" stroke="{INK}" stroke-dasharray="2 2"/></svg>'
    return f"""
<aside style="position:absolute; right:12px; top:12px; bottom:12px; width:360px; display:flex; flex-direction:column; background:rgba(21,26,33,.97); border:1px solid {LINE2}; border-radius:4px; box-shadow:0 12px 40px rgba(0,0,0,.5); overflow:hidden;">
  <div style="padding:10px 12px 6px; border-bottom:1px solid {LINE};">
    <div class="mono" style="font-size:10px; color:{INK3};">Tallinn › Kesklinn › kesklinna-c11 › feeder</div>
    <div style="display:flex; align-items:center; justify-content:space-between; margin-top:2px;"><span style="font-size:14px; font-weight:600;">Feeder KES-11 → KES-14</span><span style="display:flex; gap:6px;"><span class="chip" style="height:18px; font-size:10px; color:#3fc2a8; border-color:#1d7d6b;">energised · I2</span><span class="chip" style="height:18px; padding:0 5px;">{icon('x',12,INK2)}</span></span></div>
  </div>
  <div style="display:flex; border-bottom:1px solid {LINE}; padding:0 4px;">{tabs}</div>
  <div style="padding:10px 12px; display:flex; flex-direction:column; gap:10px; overflow:hidden;">
    <div style="display:grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap:8px;">
      <div class="panel" style="padding:6px 8px; background:{PANEL2};"><div style="font-size:9.5px; letter-spacing:.06em; text-transform:uppercase; color:{INK3};">Flow now</div><div class="mono" style="font-size:15px; font-weight:500;">1,140 kW</div></div>
      <div class="panel" style="padding:6px 8px; background:{PANEL2};"><div style="font-size:9.5px; letter-spacing:.06em; text-transform:uppercase; color:{INK3};">Loading</div><div class="mono" style="font-size:15px; font-weight:500;">28 %</div></div>
      <div class="panel" style="padding:6px 8px; background:{PANEL2};"><div style="font-size:9.5px; letter-spacing:.06em; text-transform:uppercase; color:{INK3};">Direction</div><div class="mono" style="font-size:15px; font-weight:500;">c11 → c14</div></div>
    </div>
    <div><div style="font-size:9.5px; letter-spacing:.06em; text-transform:uppercase; color:{INK3}; margin-bottom:4px;">Loading · last 24 h</div>{spark}</div>
    <div>
      {kv("Capacity", "4,000 kW · MV 20 kV ring KES-2")}{kv("Breaker c11 side", "closed · remote OK")}{kv("Breaker c14 side", "closed · remote OK")}{kv("Energised path", "ITK genset → c11 → c14 → c18")}
      {kv("Telemetry now", "U 19.4 kV · I 34 A · f 50.00 Hz")}{kv("Power flow", "20.0 → 19.4 kV (−3 %) · 12 kW loss")}{kv("Serving downstream", "T0-D 2 · T0 1 · T1 4 sites · 3,812 pop")}{kv("Data source", "SCADA · fresh 14 s ago")}
    </div>
    <div style="display:flex; flex-wrap:wrap; gap:6px;"><span class="btn">Curtail to …</span><span class="btn">Add to watch</span><span class="btn danger">Open breaker</span></div>
    <div style="display:flex; align-items:flex-start; gap:8px; padding:8px 10px; border:1px solid {LINE}; border-radius:3px; background:{PANEL2}; font-size:10.5px; color:{INK2};">{icon('shield',14,INK2)}<span>Breaker operations are operator-only (autonomy L3 for the agent). Opening asks for a second confirmation and is written to the audit log.</span></div>
    <div><div style="font-size:9.5px; letter-spacing:.06em; text-transform:uppercase; color:{INK3}; margin-bottom:4px;">Recent</div>
      <div style="font-size:11px; color:{INK2}; display:flex; flex-direction:column; gap:3px;"><span><span class="mono" style="color:{INK3};">08:00</span> flow 1,140 kW · dispatch #14</span><span><span class="mono" style="color:{INK3};">06:15</span> flow 900 kW · island I2 extended to c14</span><span><span class="mono" style="color:{INK3};">06:00</span> energised by ITK genset · dispatch #12</span><span><span class="mono" style="color:{INK3};">05:48</span> de-energised · Estlink 2 trip</span></div></div>
  </div>
</aside>"""

def map_expanded(out):
    ext = Extent("tallinn-dark-wide")
    kpis = "".join(f'<span class="chip" style="height:24px;"><span style="color:{INK3};">{k}</span> <b class="mono" style="font-weight:500;">{v}</b></span>' for k, v in [("Essential served", "56.0 / 62.5 MW"), ("Islands", "7 · 27 cells"), ("Discharging", "1,102 EV · 7.7 MW"), ("Gensets", "41 on · fuel min 8 h")])
    body = f"""
<div style="width:{W}px; height:{H}px; overflow:hidden; display:flex; flex-direction:column; background:{BG};">
  {topbar("emergency")}
  <div style="position:relative; flex:1; overflow:hidden;">
    {build_real_map(ext, "emergency", selected_edge=("kesklinna-c11", "kesklinna-c14"), show_hover_site="Ida-Tallinna Keskhaigla", scale=1.25)}
    <div style="position:absolute; left:12px; top:12px; display:flex; gap:8px; align-items:center;">{kpis}</div>
    <div style="position:absolute; left:12px; top:48px;">{layers_box("emergency").replace("left:12px; top:12px;", "position:static;")}</div>
    {legend_box("emergency")}
    <div style="position:absolute; right:384px; top:12px; display:flex; gap:8px;"><span class="chip" style="height:24px;">{icon('search',12,INK2)} find cell / site / feeder</span><span class="chip" style="height:24px; padding:0 7px;" title="Collapse map">{icon('collapse',13,INK)}</span></div>
    {inspector()}
    <div style="position:absolute; right:384px; bottom:12px; display:flex; gap:6px;"><span class="chip" style="height:22px; padding:0 7px;">+</span><span class="chip" style="height:22px; padding:0 7px;">−</span><span class="chip mono" style="height:22px; font-size:10px;">1 km</span></div>
  </div>
</div>"""
    write(out, head(CSS) + body + TAIL)

if __name__ == "__main__":
    console("emergency", "Main.dc.html")
    console("normal", "ConsoleNormal.dc.html")
    map_expanded("MapExpanded.dc.html")
