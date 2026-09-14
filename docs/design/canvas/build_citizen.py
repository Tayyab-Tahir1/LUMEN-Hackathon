"""Citizen PWA boards (390x844): CitizenEveryday, CitizenCrisis, PersonaChooser; plus QR.dc.html (1280x720)."""
import math
from boards_common import *

W, H = 390, 844
CSS = f"""
    body {{ margin:0; background:{C_BG}; color:{C_INK}; font-family:{SANS}; font-size:14px; -webkit-font-smoothing:antialiased; }}
    a {{ color:{C_ACCENT}; }} a:hover {{ color:#0a5269; }}
    .mono {{ font-family:{MONO}; font-variant-numeric: tabular-nums; }}
    .card {{ background:{C_CARD}; border:1px solid {C_LINE}; border-radius:14px; }}
    .lbl {{ font-size:11px; letter-spacing:.06em; text-transform:uppercase; color:{C_INK3}; font-weight:500; }}
    .h {{ font-size:15px; font-weight:600; }}
    .sub {{ font-size:13px; color:{C_INK2}; }}
    .btn {{ display:flex; align-items:center; justify-content:center; gap:8px; height:48px; border-radius:12px; font-size:15px; font-weight:600; }}
    .btn.primary {{ background:{C_ACCENT}; color:#fff; }}
    .btn.ghost {{ background:transparent; border:1.5px solid {C_LINE}; color:{C_INK}; }}
    .btn.warm {{ background:{C_ACCENT2}; color:#fff; }}
    .pill {{ display:inline-flex; align-items:center; gap:6px; height:26px; padding:0 10px; border-radius:13px; font-size:12px; font-weight:500; }}
    .navbtn {{ display:flex; flex-direction:column; align-items:center; gap:3px; flex:1; font-size:10.5px; color:{C_INK3}; }}
    .navbtn.on {{ color:{C_ACCENT}; }}
"""

def phone(children, bg=C_BG):
    return f'<div style="width:{W}px; height:{H}px; overflow:hidden; display:flex; flex-direction:column; background:{bg}; box-sizing:border-box;">{children}</div>'

def bottom_nav(active="home"):
    items = [("home", "Home", "home"), ("ev", "My EV", "car"), ("outage", "Outages", "bolt"), ("alerts", "Alerts", "bell")]
    return f"""
<nav style="display:flex; align-items:center; height:64px; padding:6px 8px 12px; border-top:1px solid {C_LINE}; background:{C_CARD};">
  {"".join(f'<span class="navbtn{" on" if k == active else ""}">{icon(ic, 22, C_ACCENT if k == active else C_INK3)}{n}</span>' for k, n, ic in items)}
</nav>"""

def ring(reserve, available, extra, extra_col, size=132):
    """Arcs derived from the numbers: reserve (orange) then available-to-city (light blue) make up the SoC;
    `extra` (target charge or energy already delivered) is drawn after the SoC in `extra_col`."""
    r, c = 54, size / 2
    circ = 2 * math.pi * r
    def arc(start, frac, col):
        return (f'<circle cx="{c}" cy="{c}" r="{r}" fill="none" stroke="{col}" stroke-width="12" stroke-dasharray="{circ*frac:.1f} {circ:.1f}" '
                f'transform="rotate({-90 + 360*start:.1f} {c} {c})" stroke-linecap="butt"/>')
    return (f'<svg width="{size}" height="{size}" viewBox="0 0 {size} {size}" aria-label="Battery share">'
            f'<circle cx="{c}" cy="{c}" r="{r}" fill="none" stroke="{C_LINE}" stroke-width="12"/>'
            f'{arc(0, reserve, C_ACCENT2)}{arc(reserve, available, "#7fc4d8")}{arc(reserve + available, extra, extra_col)}'
            f'<text x="{c}" y="{c-4}" text-anchor="middle" font-family="{MONO}" font-size="24" font-weight="500" fill="{C_INK}">64 %</text>'
            f'<text x="{c}" y="{c+14}" text-anchor="middle" font-family="{SANS}" font-size="11" fill="{C_INK2}">SoC now</text></svg>')

def bars(vals, w=334, h=72, col=C_ACCENT, col2="#b9dbe6", peak=None):
    n = len(vals); bw = w / n; vmax = max(vals)
    out = []
    for i, v in enumerate(vals):
        bh = max(2, h * v / vmax)
        c = col if (peak and peak[0] <= i < peak[1]) else col2
        out.append(f'<rect x="{i*bw+1:.1f}" y="{h-bh:.1f}" width="{bw-2:.1f}" height="{bh:.1f}" rx="2" fill="{c}"/>')
    return f'<svg width="{w}" height="{h}" viewBox="0 0 {w} {h}">{"".join(out)}</svg>'

def header(title, sub, state_col=GOOD, state="Normal"):
    return f"""
<header style="display:flex; align-items:center; justify-content:space-between; padding:16px 20px 8px;">
  <div style="display:flex; flex-direction:column; gap:2px;"><span style="font-size:20px; font-weight:600;">{title}</span><span class="sub">{sub}</span></div>
  <span class="pill" style="background:{state_col}22; color:{C_INK}; border:1px solid {state_col};"><span style="width:8px; height:8px; border-radius:50%; background:{state_col};"></span>{state}</span>
</header>"""

def everyday():
    usage = [0.4,0.3,0.3,0.3,0.4,0.6,1.1,1.4,0.9,0.7,0.6,0.6,0.7,0.6,0.6,0.8,1.2,1.9,2.3,2.1,1.6,1.1,0.7,0.5]
    body = f"""
{header("Good morning, Mari", "Tallinn · Mustamäe · Tue 14 Sep", GOOD, "City normal")}
<main style="display:flex; flex-direction:column; gap:12px; padding:8px 20px 12px; flex:1; overflow:hidden;">
  <section class="card" style="padding:14px 16px; display:flex; align-items:center; gap:12px; border-color:#f3d9a4; background:#fff8e9;">
    {icon('wind',22,C_ACCENT2)}
    <div style="display:flex; flex-direction:column; gap:2px; flex:1;"><span class="h">Storm warning Thu night</span><span class="sub">Gusts 26 m/s expected. Lumen may ask to pre-charge your EV to 90 % on Thursday.</span></div>
    {icon('chev',18,C_INK3)}
  </section>

  <section class="card" style="padding:14px 16px; display:flex; align-items:center; gap:14px;">
    {ring(0.30, 0.34, 0.16, C_ACCENT)}
    <div style="display:flex; flex-direction:column; gap:8px; flex:1;">
      <div><span class="lbl">Škoda Enyaq · 77 kWh</span><div class="h">Plugged in at home</div></div>
      <div style="display:flex; flex-direction:column; gap:4px; font-size:12.5px;">
        <span style="display:flex; align-items:center; gap:6px;"><span style="width:10px; height:10px; border-radius:3px; background:{C_ACCENT};"></span>Charging to 80 % by 07:00 (+12 kWh)</span>
        <span style="display:flex; align-items:center; gap:6px;"><span style="width:10px; height:10px; border-radius:3px; background:#7fc4d8;"></span>Available to city: 26 kWh</span>
        <span style="display:flex; align-items:center; gap:6px;"><span style="width:10px; height:10px; border-radius:3px; background:{C_ACCENT2};"></span>Your reserve: 30 %</span>
      </div>
    </div>
  </section>

  <section class="card" style="padding:14px 16px; display:flex; justify-content:space-between; align-items:center;">
    <div><span class="lbl">Price now</span><div class="mono" style="font-size:22px; font-weight:500;">8.4 <span style="font-size:12px; color:{C_INK2};">c/kWh</span></div></div>
    <div style="display:flex; gap:10px;">{"".join(f'<div style="display:flex; flex-direction:column; align-items:center; gap:2px;"><span class="mono" style="font-size:13px; color:{c};">{p}</span><span style="font-size:10.5px; color:{C_INK3};">{h}</span></div>' for h, p, c in [("09", "9.1", C_INK), ("10", "11.6", C_ACCENT2), ("11", "12.0", C_ACCENT2), ("12", "7.2", GOOD), ("13", "5.9", GOOD)])}</div>
  </section>

  <section class="card" style="padding:14px 16px;">
    <div style="display:flex; justify-content:space-between; align-items:baseline;"><span class="h">Today</span><span class="sub">14.6 kWh · €1.32</span></div>
    <div style="margin:10px 0 4px;">{bars(usage, peak=(16, 21))}</div>
    <div style="display:flex; justify-content:space-between; font-size:11px; color:{C_INK3};" class="mono"><span>00</span><span>06</span><span>12</span><span>18</span><span>24</span></div>
    <div class="sub" style="margin-top:8px;">Shift 3 kWh from 17–21 to after 22:00 and save about €9 a month.</div>
  </section>

  <div style="display:grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap:12px;">
    <section class="card" style="padding:12px 14px;"><span class="lbl">CO₂ avoided</span><div class="mono" style="font-size:20px; font-weight:500;">38 kg</div><span class="sub">this month · grid 312 g/kWh</span></section>
    <section class="card" style="padding:12px 14px;"><span class="lbl">Projected bill</span><div class="mono" style="font-size:20px; font-weight:500;">€47</div><span class="sub">Sept · −€6 vs Aug</span></section>
  </div>
</main>
{bottom_nav("home")}
"""
    write("CitizenEveryday.dc.html", head(CSS) + phone(body) + TAIL)

def crisis():
    strip = ""
    for i in range(24):
        on = (i // 2) % 3 == 0
        col = GOOD if on else C_LINE
        strip += f'<rect x="{i*14.2:.1f}" y="0" width="12.6" height="18" rx="3" fill="{col}"/>'
    body = f"""
{header("Power emergency", "Tallinn · Mustamäe · Wed 15 Jan 08:00", CRIT, "Emergency")}
<main style="display:flex; flex-direction:column; gap:10px; padding:8px 20px 12px; flex:1; overflow:hidden;">
  <section class="card" style="padding:14px 16px; border-color:{CRIT}; background:#fff3f3;">
    <div style="display:flex; align-items:center; gap:10px; margin-bottom:6px;">{icon('alert',20,CRIT)}<span class="h">City-wide outage since 05:48</span></div>
    <p style="margin:0; font-size:13.5px; line-height:1.45; color:{C_INK};">Grid import is lost. Hospitals, water and heating pumps run on the city's energy islands. Your area is on a <b>2-hour rotation</b>. Estimated restoration <b>14:00</b>.</p>
  </section>

  <section class="card" style="padding:14px 16px;">
    <div style="display:flex; justify-content:space-between; align-items:baseline;"><span class="h">Your street · group 4</span><span class="pill" style="background:{GOOD}22; border:1px solid {GOOD};">On until 10:00</span></div>
    <div style="margin:10px 0 4px;"><svg width="340" height="18" viewBox="0 0 340 18">{strip}</svg></div>
    <div style="display:flex; justify-content:space-between; font-size:11px; color:{C_INK3};" class="mono"><span>08:00</span><span>14:00</span><span>20:00</span><span>02:00</span><span>08:00</span></div>
    <div class="sub" style="margin-top:8px;">Next on: 14:00–16:00. Heating pumps in your building stay on the whole time.</div>
  </section>

  <section class="card" style="padding:14px 16px; display:flex; align-items:center; gap:14px;">
    {ring(0.30, 0.34, 0.23, C_ACCENT, 110)}
    <div style="display:flex; flex-direction:column; gap:6px; flex:1;">
      <div><span class="lbl">Your EV is helping</span><div class="h">Discharging 7 kW</div></div>
      <div class="sub">18 kWh delivered. Your car kept the Mustamäe water pumps running for <b style="color:{C_INK};">2.3 h</b>. Reserve untouched.</div>
      <div class="mono" style="font-size:13px; color:{C_ACCENT};">+€7.20 earned</div>
    </div>
  </section>

  <section class="card" style="padding:14px 16px; display:flex; align-items:center; gap:12px;">
    {icon('pin',22,C_ACCENT)}
    <div style="flex:1;"><span class="lbl">Nearest powered hub</span><div class="h">Mustamäe Gymnasium · 650 m</div><span class="sub">Warm room · charging · water · open now</span></div>
    {icon('chev',18,C_INK3)}
  </section>

  <div style="display:grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap:10px;">
    <span class="btn primary">{icon('check',18,'#fff')} I'm okay</span>
    <span class="btn warm">{icon('alert',18,'#fff')} I need help</span>
    <span class="btn ghost">{icon('bolt',18,C_INK)} Report outage</span>
    <span class="btn ghost">{icon('car',18,C_INK)} Volunteer EV</span>
  </div>
</main>
{bottom_nav("home")}
"""
    write("CitizenCrisis.dc.html", head(CSS) + phone(body) + TAIL)

def persona():
    personas = [
        ("car", "EV owner", "Mari, Mustamäe · Škoda Enyaq 77 kWh · V2G at home", "Rotation group 4"),
        ("sun", "Prosumer", "Jaan, Nõmme · 6 kWp PV + 10 kWh battery + Tesla Model 3", "Exports to the grid"),
        ("home", "Resident", "Olena, Lasnamäe · 3-room flat · home oxygen concentrator", "Vulnerable list"),
        ("bus", "Fleet manager", "TLT Peterburi tee depot · 142 e-buses · 24 vans", "Opens the depot view"),
    ]
    cards = "".join(f"""
<a href="#" style="text-decoration:none; color:inherit;" class="card">
  <div style="display:flex; align-items:center; gap:14px; padding:16px;">
    <span style="display:flex; align-items:center; justify-content:center; width:44px; height:44px; border-radius:12px; background:#e6f1f5;">{icon(ic,22,C_ACCENT)}</span>
    <div style="display:flex; flex-direction:column; gap:3px; flex:1;"><span class="h">{n}</span><span class="sub">{d}</span><span style="font-size:11.5px; color:{C_ACCENT};">{t}</span></div>
    {icon('chev',18,C_INK3)}
  </div>
</a>""" for ic, n, d, t in personas)
    body = f"""
<header style="padding:40px 24px 8px; display:flex; flex-direction:column; gap:8px;">
  <div style="display:flex; align-items:center; gap:8px;">
    {logo(26, C_INK, C_ACCENT)}
    <span style="font-size:22px; font-weight:600;">Lumen</span>
  </div>
  <h1 style="margin:6px 0 0; font-size:26px; line-height:1.2; font-weight:600;">Try Lumen as someone in Tallinn</h1>
  <p style="margin:0; font-size:14px; line-height:1.45; color:{C_INK2};">Demo profiles with synthetic data. No account, nothing stored about you. Prices and weather are real.</p>
</header>
<main style="display:flex; flex-direction:column; gap:12px; padding:12px 20px; flex:1;">
  {cards}
  <div style="display:flex; justify-content:space-between; align-items:center; margin-top:6px; padding:0 4px;">
    <span class="sub">Language</span>
    <span style="display:flex; gap:6px;">{"".join(f'<span class="pill" style="border:1px solid {C_LINE}; background:{C_CARD if l != "EN" else C_INK}; color:{C_INK if l != "EN" else "#fff"};">{l}</span>' for l in ["EN", "ET", "RU", "UK", "ES"])}</span>
  </div>
</main>
<footer style="padding:12px 24px 28px; font-size:12px; color:{C_INK3}; text-align:center;">Demo build · synthetic profiles · Tallinn</footer>
"""
    write("PersonaChooser.dc.html", head(CSS) + phone(body) + TAIL)

def qr():
    # deterministic pseudo QR pattern (placeholder: real QR is generated by the /qr route)
    import random
    random.seed(3)
    n, cell = 29, 9
    mods = ""
    for r in range(n):
        for c in range(n):
            finder = (r < 7 and c < 7) or (r < 7 and c >= n - 7) or (r >= n - 7 and c < 7)
            if finder:
                rr = r if r < 7 else r - (n - 7); cc = c if c < 7 else c - (n - 7)
                on = rr in (0, 6) or cc in (0, 6) or (2 <= rr <= 4 and 2 <= cc <= 4)
            else:
                on = random.random() < 0.45
            if on:
                mods += f'<rect x="{c*cell}" y="{r*cell}" width="{cell}" height="{cell}" fill="#1d1a17"/>'
    qsvg = f'<svg width="{n*cell}" height="{n*cell}" viewBox="0 0 {n*cell} {n*cell}" aria-label="QR code placeholder">{mods}</svg>'
    body = f"""
<div style="width:1280px; height:720px; overflow:hidden; display:flex; background:{C_BG}; font-family:{SANS}; color:{C_INK};">
  <div style="flex:1; display:flex; flex-direction:column; justify-content:center; padding:72px 80px; gap:20px;">
    <div style="display:flex; align-items:center; gap:10px;">
      {logo(32, C_INK, C_ACCENT)}
      <span style="font-size:28px; font-weight:600;">Lumen</span>
    </div>
    <h1 style="margin:0; font-size:44px; line-height:1.1; font-weight:600; max-width:520px;">See what your city looks like in a blackout.</h1>
    <p style="margin:0; font-size:19px; line-height:1.45; color:{C_INK2}; max-width:520px;">Scan to open the resident app on your phone. Pick a demo profile, watch the cold-snap scenario, and let your car keep the water pumps on.</p>
    <div style="display:flex; align-items:center; gap:12px; margin-top:8px;">
      <span class="mono" style="font-size:22px; padding:10px 16px; background:{C_CARD}; border:1px solid {C_LINE}; border-radius:10px;">lumen.city/start</span>
      <span style="font-size:14px; color:{C_INK3};">no login · works offline after first open</span>
    </div>
  </div>
  <div style="width:520px; display:flex; align-items:center; justify-content:center; background:{C_CARD}; border-left:1px solid {C_LINE};">
    <div style="padding:28px; background:#fff; border-radius:24px; box-shadow:0 20px 60px rgba(29,26,23,.12);">{qsvg}</div>
  </div>
</div>
"""
    write("QR.dc.html", head(CSS) + body + TAIL)

if __name__ == "__main__":
    everyday(); crisis(); persona(); qr()
