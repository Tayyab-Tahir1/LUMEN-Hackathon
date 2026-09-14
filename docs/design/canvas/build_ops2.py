"""ProposalCard.dc.html (agent proposal, 480x760) and Depot.dc.html (fleet manager, 1440x900)."""
from boards_common import *

CSS = f"""
    body {{ margin:0; background:{BG}; color:{INK}; font-family:{SANS}; font-size:12px; -webkit-font-smoothing:antialiased; }}
    a {{ color:#8ad6ea; }} a:hover {{ color:#b9e8f4; }}
    .mono {{ font-family:{MONO}; font-variant-numeric: tabular-nums; }}
    .panel {{ background:{PANEL}; border:1px solid {LINE}; border-radius:4px; }}
    .ph {{ display:flex; align-items:center; justify-content:space-between; height:30px; padding:0 10px; border-bottom:1px solid {LINE}; font-size:11px; font-weight:600; letter-spacing:.04em; text-transform:uppercase; color:{INK2}; }}
    .chip {{ display:inline-flex; align-items:center; gap:6px; height:22px; padding:0 8px; border:1px solid {LINE2}; border-radius:3px; font-size:11px; color:{INK}; background:{PANEL2}; white-space:nowrap; }}
    .lbl {{ font-size:10px; letter-spacing:.06em; text-transform:uppercase; color:{INK3}; }}
    .btn {{ display:inline-flex; align-items:center; justify-content:center; gap:6px; height:32px; padding:0 12px; white-space:nowrap; border-radius:3px; font-size:12px; font-weight:600; border:1px solid {LINE2}; color:{INK}; background:{PANEL2}; }}
    .btn.primary {{ background:#8ad6ea; border-color:#8ad6ea; color:#0f1216; }}
    .btn.danger {{ border-color:{CRIT}; color:{CRIT}; background:transparent; }}
    table {{ border-collapse:collapse; width:100%; }}
    th {{ text-align:left; font-size:10px; letter-spacing:.06em; text-transform:uppercase; color:{INK3}; font-weight:500; padding:5px 8px; border-bottom:1px solid {LINE}; }}
    td {{ padding:6px 8px; border-bottom:1px solid {LINE}; font-size:11.5px; color:{INK}; vertical-align:middle; }}
    .lt {{ display:inline-block; min-width:30px; text-align:center; padding:1px 5px; border-radius:2px; font-family:{MONO}; font-size:10px; font-weight:500; color:#0f1216; }}
    .bar {{ height:8px; background:{LINE}; border-radius:2px; overflow:hidden; }}
    .bar > span {{ display:block; height:100%; }}
    .st {{ display:inline-flex; align-items:center; gap:5px; }}
    .st i {{ width:7px; height:7px; border-radius:50%; display:inline-block; }}
"""

def tier_chip(t):
    return f'<span class="lt" style="background:{TIER[t]}">{t}</span>'

def proposal_card():
    W, H = 480, 880
    changes = [
        ("Bus depot Peterburi tee", "8.1 MW", "hold → discharge 6.2 MW", "I4 shelter · +1.3 MW margin"),
        ("Private V2G, Lasnamäe S", "cells 61–68", "reserve 30 % → 25 %", "+412 EVs · +1.9 MWh"),
        ("T3 rotation, group 4", "2 h block", "advance by 30 min", "avoids 05:00 heating trough"),
        ("Genset, Mustamäe water works", "0.9 MW", "no change", "fuel 8 h · refuel task open"),
    ]
    rows = "".join(
        f'<tr><td style="font-weight:500;">{a}<div style="font-size:10.5px; color:{INK3};">{b}</div></td><td class="mono" style="color:{INK2};">{c}</td><td style="color:{INK2};">{d}</td></tr>'
        for a, b, c, d in changes
    )
    body = f"""
<div style="width:{W}px; height:{H}px; box-sizing:border-box; padding:16px; background:{BG};">
<article class="panel" style="display:flex; flex-direction:column; box-sizing:border-box; border-color:{LINE2}; box-shadow:0 12px 40px rgba(0,0,0,.45);">
  <div style="display:flex; align-items:center; gap:10px; padding:12px 14px; border-bottom:1px solid {LINE};">
    {icon('cpu',18,'#8ad6ea')}
    <div style="display:flex; flex-direction:column; gap:1px;">
      <span style="font-weight:600; font-size:13px;">Proposal #23 · dispatch revision</span>
      <span class="mono" style="font-size:10.5px; color:{INK3};">Lumen Agent · L1 recommend · 08:02:14 · tick 32 · model terra-class</span>
    </div>
    <div style="flex:1;"></div>
    <span class="chip" style="border-color:{WARN}; color:{WARN}; background:rgba(250,178,25,.10);">awaiting approval</span>
  </div>

  <div style="padding:12px 14px; display:flex; flex-direction:column; gap:10px;">
    <div class="lbl">Why now</div>
    <p style="margin:0; font-size:12.5px; line-height:1.5; color:{INK};">Island I4 (Lasnamäe shelter, 8 cells, 3,140 people sheltered) drops below essential demand at <b class="mono" style="font-weight:500;">10:30</b>. The TLT depot at Peterburi tee (Lasnamäe) holds 96 buses at 71 % SoC that are not scheduled before 14:00. Discharging 6.2 MW from the depot and lowering the private reserve floor in cells 61–68 keeps T1 served through the 14:00 restoration estimate.</p>

    <div style="display:grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap:8px;">
      <div class="panel" style="padding:8px 10px; background:{PANEL2};"><div class="lbl">T1 survival · I4</div><div class="mono" style="font-size:16px; font-weight:500;">2.5 → <span style="color:{GOOD};">6.0 h</span></div></div>
      <div class="panel" style="padding:8px 10px; background:{PANEL2};"><div class="lbl">Unserved essential</div><div class="mono" style="font-size:16px; font-weight:500;">−4.1 MWh</div></div>
      <div class="panel" style="padding:8px 10px; background:{PANEL2};"><div class="lbl">EV owner cost</div><div class="mono" style="font-size:16px; font-weight:500;">+€1,240</div></div>
    </div>

    <div class="lbl">Changes vs current plan</div>
    <table><thead><tr><th>Asset</th><th>Setpoint</th><th>Effect</th></tr></thead><tbody>{rows}</tbody></table>

    <div class="lbl">Evidence</div>
    <div style="display:flex; flex-direction:column; gap:4px; font-size:11.5px; color:{INK2};">
      <span>· MILP re-solve on horizon 08:00 → +24 h · objective +2,180 · 0.43 s · feasible</span>
      <span>· Depot telemetry 08:01 · 96 buses plugged · 71 % SoC · departures none before 14:00</span>
      <span>· Power-flow check: feeder LAS-7 loading 82 % · I 200 A · U min 19.2 kV (−4 %) · no violation</span>
      <span>· Constraints untouched: T0-D, T0 setpoints · breakers · reserve floor ≥ 20 %</span>
    </div>

    <div style="display:flex; align-items:center; gap:8px; padding:8px 10px; border:1px solid {LINE}; border-radius:3px; background:{PANEL2}; font-size:11px; color:{INK2};">
      {icon('shield',14,INK2)} <span>Autonomy L1: nothing is applied until you approve. Approval, edits and rejections are written to the audit log with this rationale.</span>
    </div>
  </div>

  <div style="display:flex; align-items:center; gap:8px; padding:12px 14px; border-top:1px solid {LINE};">
    <span class="btn primary">{icon('check',14,'#0f1216')} Approve and apply</span>
    <span class="btn">Edit setpoints</span>
    <span class="btn danger">Reject</span>
    <div style="flex:1;"></div>
    <span class="mono" style="font-size:10.5px; color:{INK3};">audit #A-0231</span>
  </div>
</article>
</div>
"""
    write("ProposalCard.dc.html", head(CSS) + body + TAIL)


def depot(selected=False, out="Depot.dc.html"):
    W, H = 1440, 900
    buses = [
        ("TLT-1042", "Solaris Urbino 12 E", 71, 310, "Bay 3", "14:10", "committed 180 kWh", "discharging 60 kW", GOOD),
        ("TLT-1043", "Solaris Urbino 12 E", 68, 310, "Bay 3", "14:10", "committed 170 kWh", "discharging 60 kW", GOOD),
        ("TLT-1057", "Solaris Urbino 12 E", 92, 310, "Bay 4", "—", "committed 240 kWh", "discharging 60 kW", GOOD),
        ("TLT-1061", "Solaris Urbino 18 E", 44, 470, "Bay 5", "06:40 (returned)", "reserve hold", "charging 0 kW", INK3),
        ("TLT-1088", "Solaris Urbino 12 E", 23, 310, "Bay 7", "13:30", "excluded · departure", "idle", WARN),
        ("TLT-1090", "Solaris Urbino 12 E", 77, 310, "Bay 8", "—", "committed 200 kWh", "discharging 60 kW", GOOD),
        ("TLT-1104", "Solaris Urbino 12 E", 81, 310, "Bay 9", "—", "committed 210 kWh", "discharging 60 kW", GOOD),
        ("TLT-1111", "Solaris Urbino 18 E", 58, 470, "Bay 11", "15:00", "committed 120 kWh", "discharging 40 kW", GOOD),
        ("TLT-1120", "Solaris Urbino 12 E", 12, 310, "Bay 12", "—", "below floor 20 %", "idle", SERIOUS),
        ("TLT-1133", "Solaris Urbino 12 E", 65, 310, "Bay 14", "—", "committed 160 kWh", "discharging 60 kW", GOOD),
        ("TLT-1140", "Solaris Urbino 12 E", 70, 310, "Bay 15", "—", "committed 170 kWh", "discharging 60 kW", GOOD),
        ("TLT-1152", "Solaris Urbino 12 E", 88, 310, "Bay 16", "—", "committed 230 kWh", "discharging 60 kW", GOOD),
        ("TLT-1160", "Solaris Urbino 12 E", 74, 310, "Bay 17", "—", "committed 190 kWh", "discharging 60 kW", GOOD),
        ("TLT-1163", "Solaris Urbino 12 E", 69, 310, "Bay 18", "—", "committed 170 kWh", "discharging 60 kW", GOOD),
        ("TLT-1171", "Solaris Urbino 18 E", 83, 470, "Bay 19", "—", "committed 300 kWh", "discharging 40 kW", GOOD),
        ("TLT-1175", "Solaris Urbino 12 E", 61, 310, "Bay 20", "16:20", "committed 130 kWh", "discharging 60 kW", GOOD),
        ("TLT-1180", "Solaris Urbino 12 E", 79, 310, "Bay 21", "—", "committed 200 kWh", "discharging 60 kW", GOOD),
        ("TLT-1184", "Solaris Urbino 12 E", 35, 310, "Bay 22", "—", "reserve hold", "idle", INK3),
        ("TLT-1190", "Solaris Urbino 12 E", 86, 310, "Bay 23", "—", "committed 220 kWh", "discharging 60 kW", GOOD),
        ("TLT-1192", "Solaris Urbino 12 E", 72, 310, "Bay 24", "—", "committed 180 kWh", "discharging 60 kW", GOOD),
        ("TLT-1201", "Solaris Urbino 12 E", 66, 310, "Bay 25", "—", "no V2G charger", "charging 0 kW", INK3),
        ("TLT-1203", "Solaris Urbino 12 E", 91, 310, "Bay 26", "—", "committed 240 kWh", "discharging 60 kW", GOOD),
        ("VAN-208", "e-Crafter", 54, 36, "Yard", "09:00", "excluded · departure", "idle", WARN),
        ("VAN-211", "e-Crafter", 90, 36, "Yard", "—", "committed 20 kWh", "discharging 11 kW", GOOD),
    ]
    rows = ""
    for bid, model, soc, kwh, bay, dep, commit, state, col in buses:
        sel = selected and bid == "TLT-1042"
        rows += f"""<tr style="{'background:rgba(138,214,234,.10); box-shadow:inset 3px 0 0 #8ad6ea;' if sel else ''}">
<td class="mono" style="font-weight:500;">{bid}</td><td style="color:{INK2};">{model}</td><td style="color:{INK2};">{bay}</td>
<td style="width:180px;"><div style="display:flex; align-items:center; gap:8px;"><div class="bar" style="flex:1;"><span style="width:{soc}%; background:{'#4db5d6' if soc >= 20 else SERIOUS};"></span></div><span class="mono" style="width:34px; text-align:right;">{soc} %</span></div></td>
<td class="mono" style="text-align:right; color:{INK2};">{round(kwh*soc/100)} / {kwh} kWh</td>
<td class="mono" style="color:{INK2};">{dep}</td><td>{commit}</td>
<td><span style="display:inline-block; width:6px; height:6px; border-radius:50%; background:{col}; margin-right:6px;"></span>{state}</td><td style="width:14px; padding:6px 4px; color:{INK3};">{icon('chev',12,INK3)}</td></tr>"""
    # depot timeline: 24 h gantt of commitment per bay group
    gantt = ""
    L, T, cw, rh = 76, 30, 306, 16
    groups = [("Bays 1–6", [(0, 6, "#2492b5"), (6, 14, "#4db5d6")]), ("Bays 7–12", [(0, 8, "#4db5d6"), (13, 20, "#186f8c")]), ("Bays 13–18", [(0, 14, "#4db5d6")]), ("Vans", [(2, 9, "#4db5d6"), (12, 20, "#2492b5")])]
    for i, (g, segs) in enumerate(groups):
        y = T + i * (rh + 8)
        gantt += f'<text x="{L-8}" y="{y+12}" text-anchor="end" font-family="{SANS}" font-size="11" fill="{INK2}">{g}</text>'
        gantt += f'<rect x="{L}" y="{y}" width="{cw}" height="{rh}" fill="{PANEL2}" stroke="{LINE}"/>'
        for a, b, c in segs:
            gantt += f'<rect x="{L + cw*a/24:.1f}" y="{y+2}" width="{cw*(b-a)/24:.1f}" height="{rh-4}" rx="2" fill="{c}"/>'
    for h in range(0, 25, 4):
        x = L + cw * h / 24
        gantt += f'<line x1="{x:.1f}" x2="{x:.1f}" y1="{T-4}" y2="{T + 4*(rh+8)}" stroke="{LINE}"/><text x="{x:.1f}" y="{T-8}" text-anchor="middle" font-family="{MONO}" font-size="9" fill="{INK3}">{(8+h)%24:02d}:00</text>'
    now = L
    gantt += f'<line x1="{now}" x2="{now}" y1="{T-4}" y2="{T + 4*(rh+8)}" stroke="{INK}" stroke-dasharray="2 2"/>'
    gantt_svg = f'<svg width="396" height="{T + 4*(rh+8) + 6}" viewBox="0 0 396 {T + 4*(rh+8) + 6}" aria-label="Commitment timeline">{gantt}</svg>'

    body = f"""
<div style="position:relative; width:{W}px; height:{H}px; overflow:hidden; display:flex; flex-direction:column; background:{BG};">
<header style="display:flex; align-items:center; height:48px; padding:0 14px; gap:14px; border-bottom:1px solid {LINE}; background:{PANEL};">
  <div style="display:flex; align-items:center; gap:8px; padding-right:14px; border-right:1px solid {LINE};">
    {logo(20, INK, CRIT)}
    <span style="font-weight:600; font-size:14px;">Lumen</span><span style="color:{INK3}; font-size:11px;">Fleet depot</span>
  </div>
  <span class="chip">{icon('bus',13,INK2)} TLT Peterburi tee depot {icon('chevd',12,INK3)}</span>
  <span class="chip">Cold snap −24 °C · 72 h</span>
  <div style="flex:1;"></div>
  <span class="chip" style="border-color:{CRIT}; color:{CRIT}; background:rgba(224,71,74,.10); font-weight:600; letter-spacing:.06em;">{icon('alert',13,CRIT)} EMERGENCY · since 05:48</span>
  <span class="chip mono">15 Jan <b style="font-weight:600;">08:00</b> · tick 32/288</span>
  <span class="chip">{icon('user',13,INK2)} Fleet manager</span>
</header>

<section style="display:flex; height:64px; padding:8px 0; border-bottom:1px solid {LINE};">
  {"".join(f'<div style="display:flex; flex-direction:column; gap:2px; padding:0 16px; border-right:1px solid {LINE};"><span class="lbl">{l}</span><span class="mono" style="font-size:16px; font-weight:500;">{v}</span><span style="font-size:10.5px; color:{INK2};">{s}</span></div>' for l, v, s in [
      ("Vehicles at depot", "96 / 142", "46 in service · 8 returning by 09:00"),
      ("Plugged · bidirectional", "88 / 96", "8 bays without V2G charger"),
      ("Committed to city", "9.6 MWh", "8.1 MW · island I4 shelter"),
      ("Discharging now", "71 vehicles · 4.2 MW", "60 kW per bay · 40 kW on 18 m"),
      ("Reserve floor", "20 % SoC", "service departures always excluded"),
      ("Earnings this event", "€3,840", "crisis tariff 0.40 €/kWh"),
      ("Next departures", "09:00 · 13:30 · 14:10", "VAN-208 · TLT-1088 · TLT-1042/43"),
  ])}
</section>

<div style="display:flex; gap:12px; padding:12px; flex:1; min-height:0;">
  <section class="panel" style="flex:1; display:flex; flex-direction:column; min-height:0; overflow:hidden;">
    <div class="ph"><span>Vehicles · 96 at depot</span><span style="display:flex; gap:8px; text-transform:none; letter-spacing:0; font-weight:400;"><span class="chip" style="height:20px;">{icon('search',12,INK2)} filter</span><span class="chip" style="height:20px;">sort: SoC {icon('chevd',12,INK3)}</span></span></div>
    <div style="overflow:hidden; flex:1;">
    <table><thead><tr><th>Vehicle</th><th>Model</th><th>Bay</th><th>SoC</th><th style="text-align:right;">Energy</th><th>Departure</th><th>Commitment</th><th>State</th><th></th></tr></thead><tbody>{rows}</tbody></table>
    </div>
  </section>
  <div style="display:flex; flex-direction:column; gap:12px; width:420px;">
    <section class="panel" style="display:flex; flex-direction:column;">
      <div class="ph"><span>Commitment timeline · next 24 h</span></div>
      <div style="padding:8px 4px 4px; overflow:hidden;">{gantt_svg}</div>
    </section>
    <section class="panel" style="display:flex; flex-direction:column; flex:1;">
      <div class="ph"><span>Depot policy</span><span class="chip" style="height:20px; text-transform:none; letter-spacing:0; font-weight:400;">edit</span></div>
      <div style="padding:10px 12px; display:flex; flex-direction:column; gap:10px; font-size:12px;">
        <div style="display:flex; justify-content:space-between;"><span>Participation</span><span class="mono" style="color:{INK2};">crisis-only · Readiness and above</span></div>
        <div style="display:flex; justify-content:space-between;"><span>Reserve floor per vehicle</span><span class="mono" style="color:{INK2};">20 % · 62 kWh on 12 m</span></div>
        <div style="display:flex; justify-content:space-between;"><span>Departure protection</span><span class="mono" style="color:{INK2};">90 min before service · ≥ 80 % SoC</span></div>
        <div style="display:flex; justify-content:space-between;"><span>Max site export</span><span class="mono" style="color:{INK2};">8.1 MW · feeder LAS-7 cap</span></div>
        <div style="display:flex; justify-content:space-between;"><span>Recharge after restoration</span><span class="mono" style="color:{INK2};">staggered · 4 groups · 06:00 ready</span></div>
        <div style="height:1px; background:{LINE};"></div>
        <div class="lbl">Open requests from crisis centre</div>
        <div style="display:flex; align-items:center; justify-content:space-between; padding:8px 10px; border:1px solid {LINE2}; border-radius:3px; background:{PANEL2};">
          <span>Raise export to <b class="mono" style="font-weight:500;">6.2 MW</b> for island I4 · proposal #23</span>
          <span style="display:flex; gap:6px;"><span class="btn primary" style="height:26px; padding:0 10px;">Accept</span><span class="btn" style="height:26px; padding:0 10px;">Decline</span></span>
        </div>
      </div>
    </section>
  </div>
</div>
</div>
"""
    if selected:
        body = body.replace('</div>\n</div>\n"""', "") if False else body
        body = body[:body.rstrip().rfind("</div>")] + vehicle_inspector() + "</div>\n"
    write(out, head(CSS) + body + TAIL)


def vehicle_inspector():
    """Drawer for a selected vehicle: bay & charger plan, network path to the feeder, actions."""
    tabs = "".join(f'<div class="tab{" on" if i == 0 else ""}" style="height:30px; padding:0 10px;">{n}</div>' for i, n in enumerate(["Vehicle", "Bay & charger", "Network", "History"]))
    kv = lambda k, v: f'<div style="display:flex; justify-content:space-between; gap:10px; font-size:11.5px; padding:4px 0; border-bottom:1px solid {LINE};"><span style="color:{INK2};">{k}</span><span class="mono" style="text-align:right;">{v}</span></div>'
    # yard plan: 2 rows x 13 bays, charger state per bay
    states = {1: "#4db5d6", 2: "#4db5d6", 3: "#8ad6ea", 4: "#4db5d6", 5: INK3, 7: WARN, 8: "#4db5d6", 9: "#4db5d6", 11: "#4db5d6", 12: SERIOUS, 14: "#4db5d6", 15: "#4db5d6", 16: "#4db5d6", 17: "#4db5d6", 18: "#4db5d6", 19: "#4db5d6", 20: "#4db5d6", 21: "#4db5d6", 22: INK3, 23: "#4db5d6", 24: "#4db5d6", 25: INK3, 26: "#4db5d6"}
    bays = ""
    for i in range(1, 27):
        r, k = (0, i - 1) if i <= 13 else (1, i - 14)
        x, y = 34 + k * 22, 22 + r * 40
        col = states.get(i); sel = i == 3
        bays += f'<rect x="{x}" y="{y}" width="18" height="30" rx="2" fill="{PANEL2}" stroke="{"#ffffff" if sel else LINE2}" stroke-width="{2 if sel else 1}"/>'
        if col: bays += f'<circle cx="{x+9}" cy="{y+9}" r="3.2" fill="{col}"/>'
        if col in ("#4db5d6", "#8ad6ea"): bays += f'<rect x="{x+4}" y="{y+16}" width="10" height="9" rx="1" fill="#2492b5"/>'
        bays += f'<text x="{x+9}" y="{y+40}" text-anchor="middle" font-family="{MONO}" font-size="7.5" fill="{INK3}">{i}</text>' if r == 1 else f'<text x="{x+9}" y="{y-5}" text-anchor="middle" font-family="{MONO}" font-size="7.5" fill="{INK3}">{i}</text>'
    yard = (f'<svg width="336" height="108" viewBox="0 0 336 108"><rect x="0" y="0" width="336" height="108" rx="3" fill="{PANEL2}" fill-opacity=".5"/>'
            f'<text x="6" y="40" font-family="{MONO}" font-size="8" fill="{INK3}" transform="rotate(-90 6 40)" text-anchor="middle">CG-A</text><text x="6" y="80" font-family="{MONO}" font-size="8" fill="{INK3}" transform="rotate(-90 6 80)" text-anchor="middle">CG-B</text>'
            f'{bays}<rect x="320" y="30" width="12" height="52" rx="2" fill="{LINE2}"/><text x="326" y="58" font-family="{MONO}" font-size="7.5" fill="{INK}" transform="rotate(-90 326 58)" text-anchor="middle">SB-1</text></svg>')
    # single-line network path
    chain = [("TLT-1042", "310 kWh", "#8ad6ea"), ("CH-03", "60 kW DC", "#8ad6ea"), ("CG-A", "0.4 kV 780 kW", "#4db5d6"), ("T1", "1.6 MVA 48 %", "#4db5d6"), ("LAS-7", "20 kV 8.1 MW", "#2492b5"), ("Island I4", "3,140 pop", "#3fc2a8")]
    net = ""
    for i, (n, s, col) in enumerate(chain):
        x = 4 + i * 56
        net += f'<rect x="{x}" y="10" width="52" height="34" rx="3" fill="{PANEL2}" stroke="{col}"/><text x="{x+26}" y="24" text-anchor="middle" font-family="{SANS}" font-size="8" font-weight="600" fill="{INK}">{n}</text><text x="{x+26}" y="36" text-anchor="middle" font-family="{MONO}" font-size="6.5" fill="{INK2}">{s}</text>'
        if i < len(chain) - 1: net += f'<line x1="{x+52}" x2="{x+56}" y1="27" y2="27" stroke="#8ad6ea" stroke-width="1.5"/>'
    net_svg = f'<svg width="340" height="52" viewBox="0 0 340 52">{net}</svg>'
    return f"""
<aside style="position:absolute; right:12px; top:124px; bottom:12px; width:360px; display:flex; flex-direction:column; background:rgba(21,26,33,.97); border:1px solid {LINE2}; border-radius:4px; box-shadow:0 12px 40px rgba(0,0,0,.5); overflow:hidden;">
  <div style="padding:10px 12px 6px; border-bottom:1px solid {LINE};">
    <div class="mono" style="font-size:10px; color:{INK3};">Peterburi tee depot › CG-A › Bay 3</div>
    <div style="display:flex; align-items:center; justify-content:space-between; margin-top:2px;"><span style="font-size:14px; font-weight:600;">TLT-1042 · Solaris Urbino 12 E</span><span style="display:flex; gap:6px;"><span class="chip" style="height:18px; font-size:10px; color:#8ad6ea; border-color:#2492b5;">discharging 60 kW</span><span class="chip" style="height:18px; padding:0 5px;">{icon('x',12,INK2)}</span></span></div>
  </div>
  <div style="display:flex; border-bottom:1px solid {LINE}; padding:0 4px;">{tabs}</div>
  <div style="padding:10px 12px; display:flex; flex-direction:column; gap:10px; overflow:hidden;">
    <div style="display:grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap:6px;">
      {"".join(f'<div class="panel" style="padding:6px 8px; background:{PANEL2};"><div style="font-size:9.5px; letter-spacing:.06em; text-transform:uppercase; color:{INK3};">{k}</div><div class="mono" style="font-size:14px; font-weight:500;">{v}</div></div>' for k, v in [("SoC", "71 %"), ("Power", "−60 kW"), ("Committed", "180 kWh"), ("Departure", "14:10")])}
    </div>
    <div><div style="font-size:9.5px; letter-spacing:.06em; text-transform:uppercase; color:{INK3}; margin-bottom:4px;">Bay & charger plan · 26 bays · SB-1 switchboard</div>{yard}
      <div style="display:flex; gap:10px; margin-top:4px; font-size:10px; color:{INK2};"><span class="st"><i style="background:#8ad6ea;"></i>selected</span><span class="st"><i style="background:#4db5d6;"></i>discharging</span><span class="st"><i style="background:{INK3};"></i>idle / hold</span><span class="st"><i style="background:{WARN};"></i>departure soon</span><span class="st"><i style="background:{SERIOUS};"></i>below floor</span></div></div>
    <div><div style="font-size:9.5px; letter-spacing:.06em; text-transform:uppercase; color:{INK3}; margin-bottom:4px;">Network path · vehicle → feeder → island</div>{net_svg}</div>
    <div>{kv("Charger CH-03", "OCPP 2.1 · ISO 15118-20 · hb 9 s")}{kv("DC link", "−60 kW · 698 V · 86 A")}{kv("Session", "since 05:50 · 18.4 kWh delivered")}{kv("Battery temp", "14 °C · pre-conditioned")}{kv("Floor / departure", "20 % · ≥ 80 % at 14:10 · stop 12:30")}{kv("Feeder LAS-7 loading", "4.2 / 8.1 MW · 52 %")}</div>
    <div style="display:flex; flex-wrap:wrap; gap:6px;"><span class="btn">Exclude from dispatch</span><span class="btn">Set departure</span><span class="btn">Show on city map</span></div>
    <div><div style="font-size:9.5px; letter-spacing:.06em; text-transform:uppercase; color:{INK3}; margin-bottom:4px;">History</div>
      <div style="font-size:11px; color:{INK2}; display:flex; flex-direction:column; gap:3px;"><span><span class="mono" style="color:{INK3};">08:00</span> discharging 60 kW · dispatch #14</span><span><span class="mono" style="color:{INK3};">06:05</span> committed 180 kWh · reserve 20 % kept</span><span><span class="mono" style="color:{INK3};">05:50</span> plugged · bay 3 · CH-03</span><span><span class="mono" style="color:{INK3};">22:40</span> returned from route 23 · 61 % SoC</span></div></div>
  </div>
</aside>"""

if __name__ == "__main__":
    proposal_card()
    depot()
    depot(selected=True, out="DepotVehicle.dc.html")
