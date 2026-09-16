# S7 brief — worker `lumen-s7-web` (Sonnet) — resident PWA, personas, depot view

Read first: docs/PROGRESS.md (S6 entry + "Carried to S7/S8"), docs/PLAN.md §6.7 / §6.9 / §8 / §8b,
docs/design/README.md, the boards docs/design/png/persona-chooser.png, citizen-everyday.png, citizen-crisis.png,
depot.png, depot-vehicle.png, qr-screen.png, docs/API.md (`GET /consumers/{persona}`, `POST /alerts`,
`POST /agent/citizen`), web/README.md, `sim/lumen_sim/api/personas.py` (module docstring).
Rules: web/, docs/design/screens/, and the ONE new sim module named below; no commits; no global installs; conda
python `/Volumes/PortableSSD/miniconda3/envs/lumen/bin/python`; load ui-ux-pro-max, frontend-design, dataviz
before UI/chart code; Next.js 16 docs in node_modules/next/dist/docs/; tests first; components < 300 lines;
SI units only (kWh, kW, €, °C), never p.u.; no personal data beyond the synthetic personas. No other worker runs
this session, so the small API addition below is yours; keep it to one router + tests + `npm run gen:api`.

## Deliverables
1. **Persona chooser** `/citizen/start` per persona-chooser.png: EV owner (`ev_owner_lasnamae`), prosumer
   (`prosumer_pirita`), resident / vulnerable (`family_kesklinn`), fleet manager (→ depot view). No login; the
   choice lives in the URL / localStorage; `/qr` renders the full-screen QR + short URL for the start page.
2. **Consumer home — everyday mode** per citizen-everyday.png (light, warm, one-thumb): status card (city state
   + warnings from the run's risk state), energy-share ring (committed / delivered / reserved), price now / next
   hours from `GET /grid/live`, CO₂ avoided today / month, projected monthly bill with the "shift X kWh off-peak"
   tip, today's consumption / export. Data from `GET /consumers/{persona}`; extend the persona payload in the
   API only if a field is missing (document it in docs/API.md).
3. **Crisis mode** per citizen-crisis.png, entered automatically when the run's risk state ≥ Warning (and by a
   manual toggle for the demo): my outage group + 24 h strip, my EV share ring with the owner reserve slider
   (10–80 % SoC, persisted per persona), nearest powered resilience hub with walking distance, alerts inbox,
   two-way actions: I'm okay / I need help / report outage / volunteer my EV to a hub. Citizen assistant box
   backed by `POST /agent/citizen` (show `grounded` state; offline answer when the API says so).
4. **Console welfare layer**: check-ins and outage reports from (3) appear on the operator map as a "Welfare"
   layer (counts per cell, need-help pins) and in a bottom tab "Welfare" in emergency mode; published alerts
   from the console's AlertsPublisher land in the PWA inbox of matching segments.
5. **Depot view** `/depot` per depot.png + depot-vehicle.png for the fleet-manager persona: rows of buses / vans
   with SoC bars, committed kWh, departure times, plugged state; vehicle drawer per depot-vehicle.png. Source:
   `GET /cities/{id}/ders` (bus / van clusters) + the run's `tick.der` for live setpoints.
6. **PWA**: `manifest.webmanifest`, icons from docs/design/assets, service worker that precaches the citizen
   routes + `/basemap` tiles so the app opens offline after a first visit; install prompt on the start page;
   the everyday screen renders a cached persona payload when the API is unreachable, with a "last updated" line.
7. **API addition (sim, tests first)** — new `sim/lumen_sim/api/routes_citizen.py` registered in `app.py`:
   `GET /alerts?segment=&since=` (inbox: alerts already logged by `POST /alerts`, plus agent drafts that were
   published), `POST /citizen/checkins` `{persona, cell_id, kind: ok|need_help|outage|volunteer_ev, note?,
   hub_id?}` → stored in memory, rate-limited, returned by `GET /runs/{id}/welfare` (counts per cell + the
   need-help list), `GET /depots/{city}` (bus / van depot inventory built from the DER fleet). Pydantic models,
   `operation_id`s, docs/API.md rows, pytest, ruff; then `npm run gen:api`.

## DoD
sim: `pytest sim/tests -q` green, `ruff check sim`. web: `npm run lint` · `npx tsc --noEmit` · `npm test` ·
`npm run build` · `npm run test:e2e` (API running) with new e2e: pick a persona → everyday home renders → crisis
mode → "I need help" check-in → appears on the console Welfare tab; console publishes an alert → PWA inbox shows
it; offline load of the citizen home with the API stopped (Playwright `context.setOffline`). Lighthouse PWA
installable check (or `npx lighthouse` output) pasted. Screenshots at 390×844 (citizen) and 1440×900 (depot,
welfare tab) in docs/design/screens/. Reply to "Lumen supervisor fable" with outputs, screenshot list, remaining
gaps. Stop your dev server and the API when you are told the session is accepted.

## Addendum (2026-09-16, from Tayyab) — proper onboarding, not a persona shortcut
The PWA must behave like a real consumer app. The persona chooser stays as the demo shortcut ("try as …"), but
the primary path is an onboarding flow:
8. **Onboarding** `/citizen/onboarding` (multi-step, one-thumb, progress dots, back/next, resumable):
   a. Profile: name, address (Tallinn street search against the twin's cells: street/area typeahead from the OSM
      site + district registry, or a map pin) → resolved to cell, district and outage group; language (ET / RU /
      EN / UK); household size; "someone in the household depends on powered medical equipment" toggle
      (marks the account vulnerable → T1 treatment + priority alerts).
   b. Home energy: type (flat / house), heating (district / heat pump / electric / gas), has PV (kWp), has home
      battery (kWh). Prosumer fields shown only when PV is on.
   c. Vehicle: "Do you have an EV?" → pick make + model from a searchable list (`web/lib/citizen/evModels.ts`,
      ≈ 30 common EU models with battery kWh, AC/DC charge kW, V2G-capable flag, e.g. Nissan Leaf, VW ID.4,
      Kia EV6, Hyundai Ioniq 5, Tesla Model 3/Y, Škoda Enyaq, Renault Zoe, Polestar 2, Volvo EX30, MG4 …),
      year, home charger (none / 11 kW AC / 22 kW AC / bidirectional), usual departure time, min SoC at
      departure. Non-V2G models get an honest note ("your car can be pre-charged but cannot feed the grid").
   d. V2G consent: participation mode (home-only / crisis-only / always), reserve SoC slider (default 40 %),
      compensation summary (standby €/month, crisis €/kWh, degradation compensation), explicit opt-in checkbox;
      "I'm okay / need help" contact preference; notification permissions (push if available, else in-app).
   e. Summary card → "Finish" → everyday home renders from THIS profile (share ring uses the chosen car's kWh
      and reserve; bill projection uses household + heating; price and CO₂ still from the live snapshots).
   Profile edits later from a Settings screen (avatar initials, all fields editable, "delete my data").
9. **Storage**: profile in localStorage (offline-first) and mirrored to the API by `POST /citizen/profiles`
   (in-memory, demo-scoped, returns an id; add to routes_citizen.py with a pydantic model, validation, rate
   limit, and tests). Check-ins and volunteer actions carry the profile id and the car's kWh so the console's
   Welfare tab and volunteer list show real values. No passwords, no email verification — say "demo account"
   in the UI copy, but every field must validate (required, ranges, address must resolve).
10. Demo personas become pre-filled profiles that go through the same code path (chooser = "load this
    profile"), so the stage demo and a real user see the same screens.
Add the onboarding flow to the e2e (complete onboarding with an EV → home shows the car's kWh in the ring) and
the screenshots (each onboarding step at 390×844).
