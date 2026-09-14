"""Logo.dc.html - final Lumen mark (direction B, Cell): construction, lockups, state cores, app icon."""
from boards_common import *

W, H = 1440, 560
CSS = f"""
    body {{ margin:0; background:{BG}; color:{INK}; font-family:{SANS}; -webkit-font-smoothing:antialiased; }}
    a {{ color:#8ad6ea; }} a:hover {{ color:#b9e8f4; }}
    .mono {{ font-family:{MONO}; }}
    .lbl {{ font-size:10.5px; letter-spacing:.08em; text-transform:uppercase; color:{INK3}; font-weight:500; }}
    .cap {{ font-size:12px; line-height:1.5; color:{INK2}; }}
"""

def lockup(size, ink, accent, text):
    return (f'<div style="display:flex; align-items:center; gap:{round(size*0.3)}px;">{logo(size, ink, accent)}'
            f'<span style="font-size:{text}px; font-weight:600; letter-spacing:-.01em; color:{ink}; line-height:1;">Lumen</span></div>')

def construction():
    # 24-unit grid shown at 8 px per unit
    u = 8
    g = "".join(f'<line x1="{i*u}" y1="0" x2="{i*u}" y2="{24*u}" stroke="{LINE}" stroke-width="1"/><line x1="0" y1="{i*u}" x2="{24*u}" y2="{i*u}" stroke="{LINE}" stroke-width="1"/>' for i in range(25))
    return (f'<svg width="{24*u}" height="{24*u}" viewBox="0 0 {24*u} {24*u}">{g}'
            f'<circle cx="{12*u}" cy="{12*u}" r="{9.5*u}" fill="none" stroke="{LINE2}" stroke-dasharray="3 3"/>'
            f'<g transform="scale({u})"><path d="M12 2.5 20.2 7.25v9.5L12 21.5 3.8 16.75v-9.5L12 2.5Z" fill="none" stroke="{INK}" stroke-width="1.8" stroke-linejoin="round"/><circle cx="12" cy="12" r="3.6" fill="#8ad6ea"/></g>'
            f'<text x="{12*u}" y="{23.6*u}" text-anchor="middle" font-family="{MONO}" font-size="10" fill="{INK3}">24 grid · hex r 9.5 · core r 3.6</text></svg>')

def state_row():
    states = [("Normal", "#8ad6ea"), ("Watch", WARN), ("Warning", SERIOUS), ("Emergency", CRIT), ("Restoration", GOOD)]
    return "".join(f'<div style="display:flex; flex-direction:column; align-items:center; gap:8px;">{logo(36, INK, c)}<span class="mono" style="font-size:10.5px; color:{INK2};">{n}</span></div>' for n, c in states)

def app_icon(size, bg, ink, core, radius):
    return f'<span style="display:inline-flex; width:{size}px; height:{size}px; align-items:center; justify-content:center; border-radius:{radius}px; background:{bg};">{logo(round(size*0.62), ink, core)}</span>'

def main():
    body = f"""
<div style="width:{W}px; height:{H}px; box-sizing:border-box; padding:32px 40px; background:{BG}; display:flex; flex-direction:column; gap:22px;">
  <header style="display:flex; align-items:baseline; justify-content:space-between;">
    <div><span class="lbl">Lumen · logo</span><h1 style="margin:4px 0 0; font-size:22px; font-weight:600;">Cell mark · final</h1></div>
    <span class="cap">A resilience cell with its core energised. The core takes the city state colour in product surfaces; the wordmark is IBM Plex Sans 600, tracked −1 %.</span>
  </header>
  <div style="display:grid; grid-template-columns: 232px 1fr 1fr 1fr; gap:32px; align-items:start;">
    <section style="display:flex; flex-direction:column; gap:10px;">
      <span class="lbl">Construction</span>
      {construction()}
    </section>
    <section style="display:flex; flex-direction:column; gap:14px;">
      <span class="lbl">Lockups · console</span>
      <div style="display:flex; flex-direction:column; gap:22px; padding:22px; background:{PANEL}; border:1px solid {LINE}; border-radius:6px;">
        {lockup(56, INK, "#8ad6ea", 40)}
        {lockup(28, INK, "#8ad6ea", 20)}
        {lockup(20, INK, "#8ad6ea", 14)}
        {lockup(16, INK, "#8ad6ea", 12)}
      </div>
      <span class="lbl">Lockups · resident app</span>
      <div style="display:flex; flex-direction:column; gap:22px; padding:22px; background:#faf7f2; border:1px solid {C_LINE}; border-radius:6px;">
        {lockup(40, C_INK, C_ACCENT, 28)}
        {lockup(24, C_INK, C_ACCENT, 17)}
      </div>
    </section>
    <section style="display:flex; flex-direction:column; gap:14px;">
      <span class="lbl">Core carries the city state</span>
      <div style="display:flex; justify-content:space-between; padding:22px 18px; background:{PANEL}; border:1px solid {LINE}; border-radius:6px;">{state_row()}</div>
      <p class="cap" style="margin:0;">Top bar and phone icon recolour the core only; the outline never changes. Outside the product (slides, print, QR card) the core is fixed cyan on dark and teal on light.</p>
      <span class="lbl">Clear space</span>
      <div style="display:flex; align-items:center; gap:18px; padding:18px 22px; background:{PANEL}; border:1px solid {LINE}; border-radius:6px;">
        <span style="display:inline-flex; padding:20px; border:1px dashed {LINE2}; border-radius:4px;">{logo(40, INK, "#8ad6ea")}</span>
        <p class="cap" style="margin:0;">Keep half the mark's width free on every side. Minimum size 16 px on screen, 5 mm in print.</p>
      </div>
    </section>
    <section style="display:flex; flex-direction:column; gap:14px;">
      <span class="lbl">App icon · favicon · QR card</span>
      <div style="display:flex; align-items:flex-end; gap:22px; padding:22px; background:{PANEL}; border:1px solid {LINE}; border-radius:6px;">
        {app_icon(96, "#0f6e8c", "#ffffff", "#ffffff", 22)}
        {app_icon(64, "#0f6e8c", "#ffffff", "#ffffff", 15)}
        {app_icon(32, "#0f6e8c", "#ffffff", "#ffffff", 7)}
        {app_icon(32, "#faf7f2", C_INK, C_ACCENT, 7)}
        {app_icon(32, "#151a21", INK, "#8ad6ea", 7)}
      </div>
      <p class="cap" style="margin:0;">Installable PWA icon: white mark on teal #0f6e8c, maskable safe zone respected. Favicon: mark only, no wordmark. The QR card uses the light lockup.</p>
      <span class="lbl">Don't</span>
      <p class="cap" style="margin:0;">No gradients or glow on the mark · no rotation · no wordmark in Plex Mono · never fill the hexagon · never place the mark on the tier colours.</p>
    </section>
  </div>
</div>
"""
    write("Logo.dc.html", head(CSS) + body + TAIL)

if __name__ == "__main__":
    main()
