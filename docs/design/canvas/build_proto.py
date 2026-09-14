"""MapPrototype.dc.html - clickable prototype of the expanded map: click a cell, site or feeder flow -> inspector
drawer with that object's data from sim/data/tallinn (population, sites, feeders, island, state)."""
import json, math
from boards_common import *
from build_realmap import Extent, load, geom_path, centroid, islands_for, site_marker, fixed_markers
from build_console import CSS, topbar, layers_box, legend_box, W, H

def build():
    ext = Extent("tallinn-dark-wide")
    cells, districts, sites, edges = load()
    by_id = {c["properties"]["id"]: c for c in cells}
    dname = {d["properties"]["id"]: d["properties"]["name"] for d in districts}
    islands = islands_for(cells, sites, edges)
    island_of = {m: lab for lab, _, _, ms in islands for m in ms}
    anchor_of = {cid: (lab, name) for lab, cid, name, _ in islands}
    # ---- data for the logic class ----
    sites_in = {}
    for s in sites:
        sites_in.setdefault(s["properties"]["cell_id"], []).append(s["properties"])
    cap = {}
    for e in edges: cap.setdefault(e["a"], []).append((e["b"], e["cap_kw"]))
    DC = []
    for c in cells:
        p = c["properties"]; cid = p["id"]
        state = "island" if cid in island_of else ("rotation" if p["group_id"].startswith(("2.", "5.")) else "dark")
        ss = sites_in.get(cid, [])
        tiers = {t: sum(1 for s in ss if s["tier"] == t) for t in ("T0", "T0D", "T1", "T2", "T4")}
        crit = [s["name"] for s in ss if s["tier"] in ("T0", "T0D") and s["name"] and not s.get("opaque")][:3]
        pop = p["population_estimate"]
        DC.append({"id": cid, "stroke": {"island": "#3fc2a8", "rotation": "#a9a93c", "dark": "#334155"}[state], "district": dname.get(p["district_id"], p["district_id"]), "group": p["group_id"], "pop": pop,
                   "state": state, "island": island_of.get(cid, ""), "anchor": anchor_of.get(cid, ["", ""])[1],
                   "ess": round(pop * 0.139), "tot": round(pop * 0.344), "ev": round(pop * 0.0174), "plug": round(pop * 0.0109), "v2g": round(pop * 0.0036),
                   "tiers": tiers, "crit": crit, "edges": [{"to": b, "cap": int(k)} for b, k in cap.get(cid, [])][:4]})
    DS = []; site_marks = []
    for s in sites:
        p = s["properties"]
        if s["geometry"]["type"] != "Point" or p["tier"] not in ("T0", "T0D") or p.get("opaque"): continue
        x, y = ext.proj(*s["geometry"]["coordinates"][:2])
        if not (0 <= x <= ext.w and 0 <= y <= ext.h): continue
        DS.append({"id": p["id"], "name": p["name"] or p["kind"].replace("_", " "), "tier": "T0-D" if p["tier"] == "T0D" else p["tier"], "kind": p["kind"].replace("_", " "), "cell": p["cell_id"],
                   "genset": p.get("backup_genset_kw"), "fuel": p.get("backup_fuel_hours"), "island": island_of.get(p["cell_id"], "")})
        site_marks.append((x, y, p))
    DE = []; flow_marks = []
    for lab, cid, name, members in islands:
        ax, ay = centroid(ext, by_id[cid])
        for m in sorted(members - {cid}):
            bx, by = centroid(ext, by_id[m]); dx, dy = bx - ax, by - ay; L = math.hypot(dx, dy) or 1
            capkw = next((k for b, k in cap.get(cid, []) if b == m), 4000)
            DE.append({"a": cid, "b": m, "cap": int(capkw), "flow": int(min(capkw, 600 + 90 * len(DE))), "island": lab, "anchor": name})
            flow_marks.append((ax + dx / L * 10, ay + dy / L * 10, bx - dx / L * 12, by - dy / L * 12))
    # ---- static SVG with per-element handlers ----
    svg = [f'<defs><marker id="arr" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M0 0 10 5 0 10z" fill="#8ad6ea"/></marker></defs>']
    for d in districts:
        svg.append(f'<path d="{geom_path(ext, d["geometry"])}" fill="none" stroke="#3a4657" stroke-width="1" stroke-dasharray="3 3"/>')
    for i, c in enumerate(DC):
        fill, stroke, op = {"island": ("#1d7d6b", "#3fc2a8", ".38"), "rotation": ("#8a8a2a", "#a9a93c", ".28"), "dark": ("#0d1117", "#334155", ".45")}[c["state"]]
        svg.append(f'<path d="{geom_path(ext, by_id[c["id"]]["geometry"])}" fill="{fill}" fill-opacity="{op}" stroke="{{{{k{i}}}}}" stroke-width="{{{{w{i}}}}}" style="cursor:pointer;" role="button" aria-label="cell {c["id"]}" onClick="{{{{c{i}}}}}"></path>')
    for lab, cid, _, members in islands:
        pts = [centroid(ext, by_id[m]) for m in members]; cx, cy = sum(x for x, _ in pts) / len(pts), sum(y for _, y in pts) / len(pts)
        r = max(math.hypot(x - cx, y - cy) for x, y in pts) + 27
        svg.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r:.1f}" fill="none" stroke="#3fc2a8" stroke-width="1.2" stroke-dasharray="4 3" pointer-events="none"/><text x="{cx + r*0.7:.1f}" y="{cy - r*0.7:.1f}" font-family="{MONO}" font-size="12" fill="#8ad6ea">{lab}</text>')
    for i, (x1, y1, x2, y2) in enumerate(flow_marks):
        svg.append(f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="#8ad6ea" stroke-width="10" stroke-opacity="0.001" style="cursor:pointer;" role="button" aria-label="feeder {DE[i]["a"]} to {DE[i]["b"]}" onClick="{{{{e{i}}}}}"></line>')
        svg.append(f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="#8ad6ea" stroke-width="2" marker-end="url(#arr)" pointer-events="none"/>')
    svg.append(fixed_markers(ext, "emergency", 1.25, labels=True))
    for i, (x, y, p) in enumerate(site_marks):
        svg.append(site_marker(p, x, y, 1.25, extra=f' style="cursor:pointer;" role="button" aria-label="site {DS[i]["name"]}" onClick="{{{{s{i}}}}}"'))
    for d in districts:
        x, y = centroid(ext, d)
        svg.append(f'<text x="{x:.1f}" y="{y:.1f}" text-anchor="middle" font-family="{MONO}" font-size="12" letter-spacing="1.5" fill="#aab4c3" pointer-events="none" style="paint-order:stroke; stroke:#0f1216; stroke-width:3px;">{d["properties"]["name"].upper()}</text>')
    svg.append(f'<text x="{ext.w-6}" y="{ext.h-5}" text-anchor="end" font-family="{SANS}" font-size="8.5" fill="#7c8797">© Esri, HERE, Garmin, OpenStreetMap contributors</text>')
    map_html = (f'<img src="{ext.img}" alt="" style="position:absolute; left:0; top:0; width:{ext.w}px; height:{ext.h}px; display:block;">'
                f'<svg width="{ext.w}" height="{ext.h}" viewBox="0 0 {ext.w} {ext.h}" style="position:absolute; left:0; top:0;">{"".join(svg)}</svg>')
    drawer = f"""
<sc-if value="{{{{hasSel}}}}" hint-placeholder-val="{{{{true}}}}">
<aside style="position:absolute; right:12px; top:12px; width:360px; max-height:828px; display:flex; flex-direction:column; background:rgba(21,26,33,.97); border:1px solid {LINE2}; border-radius:4px; box-shadow:0 12px 40px rgba(0,0,0,.5); overflow:hidden;">
  <div style="padding:10px 12px 8px; border-bottom:1px solid {LINE};">
    <div class="mono" style="font-size:10px; color:{INK3};">{{{{sel.crumb}}}}</div>
    <div style="display:flex; align-items:center; justify-content:space-between; margin-top:2px; gap:8px;"><span style="font-size:14px; font-weight:600;">{{{{sel.title}}}}</span><span style="display:flex; gap:6px;"><span class="chip" style="height:18px; font-size:10px; color:{{{{sel.badgeColor}}}}; border-color:{{{{sel.badgeColor}}}};">{{{{sel.badge}}}}</span><span class="chip" style="height:18px; padding:0 5px; cursor:pointer;" onClick="{{{{close}}}}">{icon('x',12,INK2)}</span></span></div>
  </div>
  <div style="display:flex; border-bottom:1px solid {LINE}; padding:0 4px;"><div class="tab on" style="height:30px; padding:0 10px;">Overview</div><div class="tab" style="height:30px; padding:0 10px;">Telemetry</div><div class="tab" style="height:30px; padding:0 10px;">Power flow</div><div class="tab" style="height:30px; padding:0 10px;">Actions</div><div class="tab" style="height:30px; padding:0 10px;">Log</div></div>
  <div style="padding:8px 12px 12px; display:flex; flex-direction:column; gap:8px;">
    <div style="display:grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap:8px;">
      <sc-for list="{{{{sel.kpis}}}}" as="k" hint-placeholder-count="3"><div class="panel" style="padding:6px 8px; background:{PANEL2};"><div style="font-size:9.5px; letter-spacing:.06em; text-transform:uppercase; color:{INK3};">{{{{k.k}}}}</div><div class="mono" style="font-size:14px; font-weight:500;">{{{{k.v}}}}</div></div></sc-for>
    </div>
    <div><sc-for list="{{{{sel.rows}}}}" as="r" hint-placeholder-count="6"><div style="display:flex; justify-content:space-between; gap:10px; font-size:11.5px; padding:4px 0; border-bottom:1px solid {LINE};"><span style="color:{INK2};">{{{{r.k}}}}</span><span class="mono" style="text-align:right;">{{{{r.v}}}}</span></div></sc-for></div>
    <div style="display:flex; flex-wrap:wrap; gap:6px;"><sc-for list="{{{{sel.actions}}}}" as="a" hint-placeholder-count="2"><span class="btn">{{{{a.label}}}}</span></sc-for></div>
    <div style="font-size:10.5px; color:{INK3};">{{{{sel.note}}}}</div>
  </div>
</aside>
</sc-if>
<div style="display:{{{{hintDisplay}}}}; position:absolute; right:12px; top:12px; padding:10px 12px; background:rgba(21,26,33,.92); border:1px solid {LINE2}; border-radius:4px; font-size:11.5px; color:{INK2}; max-width:300px;">Click a cell, a site marker or a feeder arrow to open its inspector.</div>"""
    data_js = json.dumps({"cells": DC, "sites": DS, "edges": DE}, ensure_ascii=False)
    logic = """
class Component extends DCLogic {
  static DATA = __DATA__;
  state = { sel: null, n: 0 };
  renderVals() {
    const D = Component.DATA; const vals = {};
    const selCells = {};
    D.cells.forEach((c, i) => { vals['c' + i] = () => this.setState({ sel: { t: 'cell', i } }); });
    D.sites.forEach((s, i) => { vals['s' + i] = () => this.setState({ sel: { t: 'site', i } }); });
    D.edges.forEach((e, i) => { vals['e' + i] = () => this.setState({ sel: { t: 'edge', i } }); });
    vals.close = () => this.setState({ sel: null });
    vals.test = () => this.setState({ n: this.state.n + 1 });
    vals.n = String(this.state.n);
    const sel = this.state.sel; vals.hasSel = !!sel; vals.hintDisplay = sel ? 'none' : 'block'; vals.sel = { crumb: '', title: '', badge: '', badgeColor: '#324056', kpis: [], rows: [], actions: [], note: '' };
    const finish = () => { D.cells.forEach((c, i) => { const on = !!selCells[c.id]; vals['k' + i] = on ? '#ffffff' : c.stroke; vals['w' + i] = on ? '2.2' : '0.8'; }); return vals; };
    if (!sel) return finish();
    const fmt = (n) => n.toLocaleString('en-US');
    const byId = {}; D.cells.forEach((c) => { byId[c.id] = c; });
    if (sel.t === 'cell') {
      const c = D.cells[sel.i]; selCells[c.id] = true;
      const stateTxt = { island: 'island ' + c.island + ' · essential served', rotation: 'T3 rotation · group ' + c.group + ' on', dark: 'dark · unserved · group ' + c.group }[c.state];
      const col = { island: '#3fc2a8', rotation: '#c9c95a', dark: '#7c8797' }[c.state];
      vals.sel = { crumb: 'Tallinn › ' + c.district + ' › cell', title: c.id, badge: stateTxt, badgeColor: col,
        kpis: [{ k: 'Population', v: fmt(c.pop) }, { k: 'Essential / total', v: fmt(c.ess) + ' / ' + fmt(c.tot) + ' kW' }, { k: 'EVs enrolled', v: fmt(c.ev) }],
        rows: [{ k: 'Rotation group', v: c.group }, { k: 'Breaker · energised', v: c.state === 'dark' ? 'closed · no' : 'closed · yes' },
               { k: 'EVs plugged / V2G-capable', v: fmt(c.plug) + ' / ' + fmt(c.v2g) }, { k: 'Sites T0 · T0-D · T1 · T2', v: c.tiers.T0 + ' · ' + c.tiers.T0D + ' · ' + c.tiers.T1 + ' · ' + c.tiers.T2 },
               { k: 'Critical sites', v: c.crit.length ? c.crit.join(' · ') : 'none' }, { k: c.anchor ? 'Island anchor' : 'Island', v: c.anchor || (c.island || 'none') }]
               .concat(c.edges.map((e) => ({ k: 'Feeder → ' + e.to, v: fmt(e.cap) + ' kW cap' }))),
        actions: [{ label: 'Restore priority' }, { label: 'Shed cell' }, { label: 'Add to watch' }], note: 'Demand and EV figures are synthesised from population until the API exposes per-cell tick data (S5).' };
    } else if (sel.t === 'site') {
      const s = D.sites[sel.i]; const c = byId[s.cell] || {}; selCells[s.cell] = true;
      vals.sel = { crumb: 'Tallinn › ' + (c.district || '') + ' › ' + s.cell + ' › site', title: s.name, badge: s.tier + ' · ' + s.kind, badgeColor: s.tier === 'T0' ? '#3987e5' : '#d55181',
        kpis: [{ k: 'Tier', v: s.tier }, { k: 'Backup genset', v: s.genset ? fmt(s.genset) + ' kW' : 'none' }, { k: 'Fuel', v: s.fuel ? s.fuel + ' h' : '—' }],
        rows: [{ k: 'Cell', v: s.cell }, { k: 'Cell state', v: c.state || '' }, { k: 'Island', v: s.island || 'none' }, { k: 'Served now', v: c.state === 'dark' ? 'no · unserved' : 'yes' }, { k: 'Telemetry', v: 'OSM registry · no live feed' }],
        actions: [{ label: 'Pin to island' }, { label: 'Request refuel' }, { label: 'Add to watch' }], note: 'Site attributes come from the OSM-derived registry (S1); genset data is the S2 synthesis where present.' };
    } else {
      const e = D.edges[sel.i]; const a = byId[e.a] || {}; selCells[e.a] = true; selCells[e.b] = true;
      vals.sel = { crumb: 'Tallinn › ' + (a.district || '') + ' › feeder', title: 'Feeder ' + e.a + ' → ' + e.b, badge: 'energised · ' + e.island, badgeColor: '#3fc2a8',
        kpis: [{ k: 'Flow now', v: fmt(e.flow) + ' kW' }, { k: 'Loading', v: Math.round(100 * e.flow / e.cap) + ' %' }, { k: 'Capacity', v: fmt(e.cap) + ' kW' }],
        rows: [{ k: 'Source', v: e.anchor }, { k: 'Breaker a side', v: 'closed · remote OK' }, { k: 'Breaker b side', v: 'closed · remote OK' }, { k: 'Telemetry now', v: 'U 19.4 kV · I ' + Math.round(e.kw / 32.9) + ' A · f 50.00 Hz' }, { k: 'Power-flow check', v: 'U 20.0 → 19.4 kV (−3.0 %) · OK' }, { k: 'Downstream population', v: fmt((byId[e.b] || {}).pop || 0) }],
        actions: [{ label: 'Curtail to …' }, { label: 'Add to watch' }, { label: 'Open breaker' }], note: 'Breaker operations are operator-only (agent autonomy L3) and need a second confirmation.' };
    }
    return finish();
  }
}
"""
    body = f"""
<div style="width:{W}px; height:{H}px; overflow:hidden; display:flex; flex-direction:column; background:{BG};">
  {topbar("emergency")}
  <div style="position:relative; flex:1; overflow:hidden;">
    {map_html}
    <div style="position:absolute; left:12px; top:12px;">{layers_box("emergency").replace("position:absolute; left:12px; top:12px;", "position:static;")}</div>
    {legend_box("emergency")}
    {drawer}
  </div>
</div>
</x-dc>
<script data-dc-script data-props='{{"$preview":{{"width":{W},"height":{H}}}}}'>
{logic.replace("__DATA__", data_js)}
</script>
</body>
</html>
"""
    write("MapPrototype.dc.html", head(CSS) + body)

if __name__ == "__main__":
    build()
