# Lumen — Blackout Survivability Planner + V2G Island Orchestrator
## Plan for Tehnopol City Resilience Hack 2026 (24–25 Sept, Tallinn)

Plan authored 2026-09-07 in the supervisor session `tehnopol-16`. Session 1 copies this file into the repo as
`docs/PLAN.md` and creates `docs/PROGRESS.md`; every later session starts by reading both.

---

## 1. Context

Tayyab (TalTech, energy/robotics) is competing with a 3-person team (applied and approved) in the City Resilience
Hack. Idea: blackout survivability for smart cities with EVs used as a mobile distributed battery (V2G) to keep
critical loads alive. The hackathon rewards a pilot-ready prototype, visible progress against a baseline slide,
and a 7-minute pitch. We build the prototype before the event, leave deliberate work for the two days, and arrive
with validation questions for the city mentors.

## 2. Hackathon facts (verified 2026-09-07)

Sources: tehnopol.ee project page; participant guide PDF
(https://www.tehnopol.ee/static/2026/09/city_resilience_hack_2026_participant_guide.pdf); tallinn.ee; partner pages.

| Item | Fact |
|---|---|
| Dates / venue | 24–25 Sept 2026, Energy Discovery Centre, Põhja pst 29, Tallinn. Day 1 09:00–21:00+ (venue open to 03:00). Day 2 09:00–19:00 |
| Info session | 17 Sept (invite by email) |
| **Baseline slide due** | **Mon 21 Sept** to tiiu.treier@tehnopol.ee. One slide: problem + for whom; proposed solution; current maturity; what will be validated/developed during the hack. Judges score progress against it |
| Team | min 3 (we have 3) |
| Pitches | Day 1 09:45: 1 min, 1 slide, no Q&A. Day 2 15:30: final, **max 7 min including Q&A**, up to 17 teams chosen by mentors + city reps |
| Prize | €75,000 across 3–4 winners + piloting in Helsinki and Valencia (+ other cities on good match) + Tehnopol accelerator slot |
| Criteria | Relevance & Challenge Fit; Impact & Value Creation; Feasibility & Implementation Capacity; Innovation & Technological Value; Business & Sustainability Potential; Team & Presentation; plus progress vs baseline and closeness to pilot-ready |
| Expected output | validated problem–solution fit, pilot-ready prototype/MVP, implementation approach, business/sustainability logic, persuasive pitch |
| Comms | Discord; NDA signed by all |
| Day-1 Sprint 1 (10:30–12:30) | explicitly "validate with stakeholders" — city mentors are in the room |

Tracks we hit:
- PRIMARY "Resilient critical systems & operational response" (Tallinn, Valencia, Lviv): "Energy and critical
  infrastructure resilience; integrated monitoring; overcoming emerging threats – drones and hybrid attack risks".
- SECONDARY "Smart & connected digital platforms" (Tallinn, Helsinki, Dnipro, Valencia): "real-time awareness and
  decision-making; city-level risk mapping and proactive planning; integrating fragmented data".
- TERTIARY "Crisis readiness & communication": "trusted, targeted, two-way communication" (consumer PWA + alerts).

## 3. Decisions (locked with Tayyab, 2026-09-07)

| Topic | Decision |
|---|---|
| Name | **Lumen** |
| Demo | Software digital twin only, runs offline on a laptop; "Live" toggle for real feeds |
| Cities | Tallinn primary twin; Valencia preset; **Lviv** preset (mirrors its real 6×2 rotating outage groups) |
| Stack | Python 3.12 sim + MILP (PuLP + HiGHS) + FastAPI; Next.js 16 + React 19 + Tailwind 4; MapLibre + deck.gl; ECharts; consumer side as installable PWA in the same Next.js app |
| Grid realism | Resilience cells + feeder reachability graph (no AC power flow in the optimiser) **plus** pandapower AC power-flow validation on a synthetic feeder per district for voltage/thermal plots |
| Python env | **conda env `lumen`** (python 3.12) — approved. Never touch `starr` or system python |
| LP-EMS paper | Reuse SoC recursion, charge/discharge split, reserve bound; write the resilience MILP fresh; cite the paper as baseline |
| Stage scenarios (fully demonstrable) | Valencia 2025 total-blackout replay; Lviv substation strike + rotating groups; cyber attack with loss of SCADA; Tallinn −25 °C cold snap |
| Extra presets (lighter) | Import-capacity drop (Estlink 2); multi-day storm (Oct 2006 / Oct 2023); ageing-asset failure (1966 Tallinn cable); district-heating/CHP loss in winter |
| Workers | Sonnet `--effort high` for build; Opus for MILP core and code reviews |
| Orchestration | Fable supervisor session + named worker sessions Tayyab opens on request; supervisor messages them (verified: ListAgents/SendMessage see local named sessions) |
| Lumen Agent | Included as governed copilot. Default autonomy L1 recommend + L2 for non-safety playbooks (veto window). MVP capabilities: precursor watcher with rationale; dispatch/shedding proposals + explanations; multilingual alerts + citizen assistant. NL scenario generation = "next" slide |
| Defensive tier | T0-D civil-protection/defence loads (sirens, ESTER radio, 112, resilience centres, shelters, rescue stations, opaque defence sites) |
| HPC track | TalTech HPC (GPU + CPU partitions); working folder `~/Tehnopol` on the cluster; trains forecasters, cyber anomaly detector, RL fallback policy (stretch). Demo never depends on HPC output |
| UI tooling | web worker loads `ui-ux-pro-max`, `frontend-design`, `dataviz`; Antigravity optional for mockups driven by Tayyab |

## 4. Product definition

**One-liner**: Lumen tells a city, hours before and during a blackout, which critical services will survive for how
long, and turns parked EVs, batteries, PV and gensets into prioritised energy islands to extend that horizon —
while telling every resident and EV owner what to do.

**Two sides**
- Authority console (crisis centre / DSO): city map with resilience cells and critical sites; risk radar with
  precursor state; scenario/replay picker; survival horizon per tier; dispatch plan; rotating-shedding schedule;
  what-if sliders (EV participation %, reserve SoC, season, duration); readiness actions; publish targeted alerts;
  degraded (manual) mode when SCADA is lost.
- Consumer PWA (EV owner / resident): opt-in to V2G with reserve-SoC slider; live "my battery share"
  ring (committed / delivered / reserved); credits earned; impact line ("your car kept the water pumps on 2.3 h");
  outage status for my address and group; nearest powered resilience hub; alerts from the operator; offline-first.

**Differentiators for the jury**: (1) V2G as the city's mobile battery with owner-controlled reserve; (2)
precursor engine that anticipates, not just reacts; (3) historical replays with as-happened vs with-Lumen deltas;
(4) Lviv-compatible rotating groups and RMA-style critical list; (5) graceful degradation under cyber attack;
(6) pilot-ready integrations (Elering, Open-Meteo, OCPP-shaped charger API).

## 5. Architecture

```
lumen/                          (git repo at /Volumes/PortableSSD/Projects/Hackathon/Tehnopol/lumen)
├── docs/                       PLAN.md, PROGRESS.md, MODEL.md (MILP), DATA.md, PITCH.md, DEMO_SCRIPT.md, ONSITE.md
├── sim/                        Python package `lumen_sim` (conda env `lumen`)
│   ├── lumen_sim/
│   │   ├── domain/             Zone, Site, Tier, DER (EVCluster, Battery, PV, Genset), Scenario, Precursor
│   │   ├── data/               overpass.py (OSM fetch+cache), synth_loads.py, synth_fleet.py, weather.py (Open-Meteo), elering.py
│   │   ├── scenarios/          taxonomy + presets (tallinn_coldsnap.py, valencia_2025.py, lviv_strike.py, cyber_scada.py, estlink.py, storm.py, aging_cable.py, chp_loss.py)
│   │   ├── engine/             stepper (15-min ticks), hazard effects, restoration curves, rotating scheduler, degraded-mode controller
│   │   ├── optim/              milp.py (PuLP+HiGHS), aggregation.py (EV clusters), lexicographic tiers
│   │   ├── risk/               precursor signals, thresholds, state machine (Normal→Watch→Warning→Readiness→Emergency→Restoration), readiness actions
│   │   ├── powerflow/          pandapower synthetic feeders per district, validation of dispatch (voltage/thermal)
│   │   ├── kpi/                survival hours per tier, unserved kWh, people-hours sheltered, resilience score, € vs diesel baseline, owner earnings
│   │   └── api/                FastAPI: REST + WebSocket tick stream; pydantic schemas shared with web via OpenAPI
│   ├── tests/                  pytest (toy MILP cases with hand-verified optima, engine invariants, API)
│   └── data/                   cached GeoJSON/parquet snapshots (Tallinn, Lviv, Valencia), weather + Elering snapshots
├── web/                        Next.js 16 app (TS strict, Tailwind 4, Zustand, TanStack Query)
│   ├── app/(ops)/              authority console routes
│   ├── app/(citizen)/          consumer PWA routes (manifest, service worker, install prompt)
│   ├── components/             map/, risk/, dispatch/, charts/, weather/, citizen/, ui/
│   ├── lib/                    api client (generated types), colour scales, interpolation (IDW raster), formatters
│   └── e2e/                    Playwright
└── Makefile                    `make demo` = start API + web with snapshots, no network needed
```

Data flow: presets/snapshots → engine tick (15 min) → MILP rolling horizon (24–72 h) → KPIs → API/WebSocket →
console + PWA. Operator actions (shed/restore cell, override dispatch, publish alert, toggle live) → API → engine.

## 6. Domain model

### 6.1 Zones and tiers
Hierarchy: City → District (Tallinn 8 linnaosa; Lviv 6 rayony; Valencia districts) → **Resilience cell**
(feeder-level switchable zone, ~500–3000 inhabitants; Tallinn bbox split into cells by district + grid) → Site.
Cell: breaker state, energised flag, demand per tier per tick, DER inventory, feeder edges (kW cap) to neighbours,
Lviv-style group id (1.1 … 6.2). DER→load requires an energised path (reachability on the feeder graph).

| Tier | Never/last shed | Examples (OSM tags) |
|---|---|---|
| T0 | never | hospital, emergency dispatch/112, water works + pumping, district-heating circulation pumps (winter), telecom core/masts, grid-forming assets |
| T1 | last | warm shelters (schools/sports halls), pharmacies, fuel stations, high-rise elevators, key traffic signals, municipal data centre, critical nursing homes |
| T2 | | cold chain (supermarkets), residential heating essentials, other care homes |
| T3 | rotating | general residential/commercial — rotating groups spread the burden fairly |
| T4 | first | non-crisis EV charging, industry, advertising, decorative lighting |

Matches Estonian Government Office policy ("priority to hospitals and critical nursing homes; rotating outages of a
few hours announced in advance") and Ukrainian practice (RMA-approved critical list exempt from schedules).

### 6.2 Scenario taxonomy (hazard → model effect)
| Scenario | Model effect | Anchor / numbers |
|---|---|---|
| Total system blackout | grid=0 at t0; restoration after uncertain D | Valencia 28 Apr 2025: ~10 h, overvoltage + cascading generator trips; 22 ENTSO-E recommendations |
| Substation strike | listed cells lose grid + some reachability; repair time | Lviv/Dnipro; Ukraine 2015 cyber: 30 substations, 230k people, 1–6 h |
| Cyber attack on DSO SCADA | telemetry stale, remote breakers uncontrollable in affected cells, false readings; optimiser → rule-based priority stack; manual mode | Ukraine 2015 (operators forced to manual), Industroyer 2016 (1/5 of Kyiv, 1 h) |
| Cold snap −25 °C | heating demand ×1.5–2, EV usable capacity −30 %, PV≈0, genset burn up, 72-h+ horizon | Tallinn; Texas Uri 2021 |
| Import-capacity drop | city import cap X MW → planned rotating outages | Estlink 2, 25 Dec 2024: 1016→358 MW, months to repair |
| Multi-day storm | staged restoration curve, crews limited, fuel/telecom fail | Oct 2006: 42k customers, 8 days; Oct 2023: 52k peak |
| Ageing-asset failure | one district loses supply, reserve rerouting | 1966 HV cable failure, >10k households |
| District-heating/CHP loss | heat network down in winter; shelter and heat-pump load spike; compound with cold snap | Tallinn CHP-fed heating |
| Transmission islanding | Baltics islanded, tight frequency; reserve constraints | BRELL desync 8–9 Feb 2025 |
| Heatwave / flood | cooling load up / flooded cells unreachable, gensets lost | Valencia DANA |
| Telecom loss (compound) | PWA offline → SMS/cell-broadcast fallback | all |
Durations: 2 h / 12 h / 72 h / 7 days (Estonian guidance: one week self-sufficiency).

### 6.3 Precursor & risk engine (what leads to a blackout)
Signals (source → threshold → lead time → readiness actions):
- Grid: frequency deviation, system balance, reserve margin (Elering API); import-capacity loss (Estlink/Latvia
  events); generation trips; N-1 lost due to maintenance; neighbouring-country stress.
- Weather: forecast cold snap, storm/ice load, heatwave demand peak, low wind+solar spell (Open-Meteo).
- Security: cyber intrusion indicators (IT anomaly feed, simulated), air-raid/drone alerts (Lviv), physical
  sabotage reports.
- Supply: gas/fuel shortage (CHP heat), diesel stock at gensets, low hydro/import prices spiking.
- Asset: ageing-cable failure probability per district (age-based), open faults.
- Space weather: geomagnetic storm Kp forecast (NOAA, snapshot).
State machine: Normal → Watch → Warning → Readiness → Emergency → Restoration; each transition logged with the
triggering signal. Readiness actions: pre-charge EV fleet to 90 %, confirm genset fuel, pre-assign shelters,
pre-warn vulnerable residents and EV owners, pre-position mobile gensets, pre-compute shedding schedule.

### 6.4 Historical case library
Each event → preset (duration, affected share, restoration curve, downstream failures) → **replay**: as-happened vs
with-Lumen (delta in survival hours is the headline slide). Events: Iberian 2025, Estlink 2 2024, Ukraine 2015/2016
cyber, Ukraine strike campaigns 2022–25, Texas Uri 2021, Baltic desync 2025, Estonia storms 2006/2023, Tallinn
1966-cable failure.

### 6.5 Control models
1. Zone breaker control + rotating-shedding scheduler (Lviv-style groups; fairness; T0–T2 exempt).
2. **DER dispatch MILP** (rolling horizon, Δt=15 min, 24–72 h): EV clusters per cell (SoC, owner reserve,
   charger kW, plug-in availability curve, V2G-capable share), stationary batteries, curtailable PV, gensets (fuel
   budget, min load, on/off binary), tiered served-or-not binaries z_{z,k,t}, inter-cell flows bounded by feeder
   cap × energised, grid-forming requirement per island, c_deg>0 regulariser (stops simultaneous charge/discharge).
   Objective: max Σ w_k z Δt − small shed penalty − fuel − c_deg throughput; tier weights 1000/100/10/1/0.1
   (near-lexicographic). Solve target < 2 s per horizon on laptop. Formulation in `docs/MODEL.md`.
3. Degraded-mode controller: SCADA lost → heuristic priority stack, manual overrides, stale-data banner.
4. Restoration sequencing (black-start order by tier) when grid returns.
5. Alerting model: audience segments (cell, group, tier, EV owners, vulnerable) × channel fallback
   (PWA push → SMS → cell broadcast → radio).
6. pandapower validation: synthetic MV/LV feeder per district; check dispatch for voltage/thermal violations;
   plots in console.
KPIs: survival hours per tier, unserved kWh, people-hours sheltered, resilience score per district, EV-owner
earnings, € vs diesel-only baseline, CO₂ avoided.

### 6.6 EV integration model
- Integration path: EV↔charger ISO 15118-20; charger↔backend **OCPP 2.1** (bidirectional setpoints); aggregator↔DSO/TSO
  OpenADR / Elering flexibility platform. Prototype ships an OCPP-shaped charger simulator (BootNotification,
  StatusNotification, TransactionEvent, SetChargingProfile with negative limits) so real chargers can replace it.
- Per-EV entity: model (kWh, kW ch/dis, V2G flag), owner prefs (reserve SoC, departure time, min SoC at departure,
  participation: home-only / crisis-only / always), live state (SoC, plugged, charger, cell), availability
  forecast (commute pattern), degradation cost. Charger entity: location/cell/site, type (AC 11 kW bidir, DC),
  ownership (private/workplace/public/city hub).
- Aggregator: per-cell clusters (Σ available kWh, kW, reserve distribution) into the MILP; disaggregation of the
  cluster setpoint into per-EV commands by headroom and owner tier.
- Modes: Normal (smart charging: off-peak, price-following, PV self-use) → Readiness (pre-charge to 90 %) →
  Emergency (V2G into island / V2H for own house) → Restoration (staggered recharge to avoid rebound peak).
- Fleet types: private cars; city e-buses and municipal vans; taxi / car-sharing fleets (controllable, large).
- Mobile dispatch: volunteer EVs assigned to resilience hubs (hospital car parks with V2G chargers) by distance
  and SoC, greedy assignment; travel SoC cost deducted.
- Owner economics: enrolment standby fee (€/month), crisis tariff (€/kWh discharged), degradation compensation,
  everyday smart-charging savings.

### 6.7 Consumer app: everyday companion + crisis mode
Everyday: hourly consumption split peak/off-peak vs real NPS prices (Elering), cost, week-on-week; EV sessions,
kWh, cost, smart-charging savings, SoC, next departure; exported kWh (PV + V2G) and earnings; PV production and
forecast (Open-Meteo irradiance) for prosumers, self-consumption %; CO₂ avoided (grid carbon intensity from
Elering production mix); weather + power warnings from the precursor engine; my outage group; readiness checklist.
Crisis mode (auto when city state ≥ Warning): status card (my group schedule, my EV share ring, nearest hub,
alerts), two-way actions: I'm okay / I need help / report outage / volunteer my EV to a hub.
Synthetic household + EV + PV profiles for the demo personas; real prices and weather.

### 6.8 Objective reframed: prevent → withstand → recover
- Prevent: precursor engine + readiness actions + **active prevention levers**: defer/shift EV charging and
  pre-heat/pre-cool buildings when reserve margin tightens (deficit shaving so rotation is never triggered); V2G
  injection during frequency events (FCR-like); pre-position mobile gensets/EVs at defensive nodes.
- Withstand: islands + tiered dispatch (incl. defensive tier) + rotating fairness + degraded mode.
- Recover: restoration sequencing, staggered fleet recharge, after-action report.

### 6.9 Defensive / civil-protection tier (T0-D, alongside T0)
Estonia: EE-ALARM siren points (121, ~65 % population), 310 generator-ready resilience centres, ESTER emergency
radio base stations, 112 dispatch, warning channels (SMS, Eesti app, Ole valmis!, ERR ticker). Ukraine: air-raid
alert system, shelters, Points of Invincibility. Sirens/radio nodes carry hours of battery → EV dispatch to these
nodes is the concrete "EVs support defensive systems" mechanism. Defence-critical sites = opaque markers with
reserved capacity, no details. Police/fire/rescue stations in T0-D.

### 6.10 Lumen Agent (agentic AI) — governed copilot, never the controller
Regulatory frame: EU AI Act Annex III(2) — AI as safety component in electricity supply management is high-risk
(obligations in force since 2 Aug 2026): human oversight, operational constraints the system cannot override,
interruptibility, logging. Lumen is designed to these from day one (pitch point for European cities).
Autonomy levels: L0 observe/explain · L1 recommend (dispatch, shedding — default) · L2 act within pre-approved
playbooks with veto window (pre-charge fleet, send prepared alerts, assign hubs) · L3 never (breakers, T0/T0-D
changes). Hard constraints live in the MILP + rule engine; the agent only sees safe tools. Audit log of every
proposal/approval/rejection; "pause agent" control; proposal cards show rationale + evidence + approve/reject.
Tools: get_state, watch_feeds, raise_state(with rationale), run_scenario, compare_runs, propose_dispatch (calls
MILP), propose_shedding, assign_hubs, draft_alert(segment, language ET/RU/UK/ES/EN), explain_decision,
incident_report, answer_citizen (PWA assistant, grounded only in Lumen state).
Capabilities: 24/7 precursor watcher with written rationale; fusing fragmented feeds into one picture; NL scenario
generation ("Estlink fails during a −20 °C Friday evening") → scenario params; dispatch proposals with plain-language
explanation; multilingual targeted alerts; citizen assistant; incident/after-action reports.
Implementation: **OpenAI** (Tayyab's key) behind a provider adapter (`sim/lumen_sim/agent/llm.py`, one
tool-calling chat interface; Anthropic addable later). Responses API, function calling with strict structured
outputs; we own the loop (not Agents SDK) so every tool call/approval is logged. **Budget: $10 total on the OpenAI account.** Model assignment (verify IDs against the official model list at
build time): development + tests + watcher + alerts + citizen assistant → GPT-5.6 Luna ($0.20/$1.20 per 1M,
≈$0.001 per call); final-demo dispatch proposals + incident report → GPT-5.6 Terra ($2/$12), ≤ ~20 calls; no
Sol/Astra. Guardrails in the adapter: hard spend cap ($6 dev / $2 demo reserve) → falls back to cache; per-call
token + € logging in the audit log; mock provider in pytest (never hits the API); watcher runs on state change
only, not every tick; response cache keyed by scenario-state hash so replays cost nothing. Expected total < $5.
`OPENAI_API_KEY` from env (`.env` git-ignored), never committed, never on the HPC. Stage fallback: cached
transcripts replay when offline; phone hotspot backup.
References: Argonne GridMind (agentic co-pilot), PowerDAG (arXiv 2603.17418), Energies 2026 review of agentic
smart-grid control (doi 10.3390/en19030617).

### 6.11 ML / HPC track (TalTech HPC; SLURM jobs run in background across sessions)
- Forecasters: demand, PV, EV availability (LightGBM/LSTM) on multi-year Elering hourly data + Open-Meteo archive.
- Anomaly detector for the cyber precursor (isolation forest / autoencoder) on simulator telemetry with injected attacks.
- RL fallback dispatch policy trained on the Lumen simulator for degraded mode (stretch; demo must not depend on it).
Artifacts (ONNX/pickle) shipped in `sim/models/`; inference on laptop. HPC: `ssh base.hpc.taltech.ee` (user
tayyab, already in ~/.ssh/config), SLURM, GPU + CPU partitions; working folder `~/Tehnopol` on the cluster
(data/, jobs/, models/); `docs/HPC.md` records partitions, modules, job scripts, and how to pull artifacts back.
Never run training on the laptop; never store secrets on the cluster.

### 6.12 Tooling for UI/UX
Web worker must load `ui-ux-pro-max`, `frontend-design`, `dataviz` before UI/chart code; design direction and tokens
fixed in S5 (`web/styles/tokens.css`). Antigravity (installed) may be used by Tayyab for parallel mockup
iterations; the repo remains the source of truth and every UI change passes the web DoD.
`/design` (design canvas artifact) is used twice: (1) S5 opening — supervisor drafts a canvas of artboards
(console hero layout, agent proposal card, consumer home everyday + crisis, persona chooser, depot view, QR
screen); Tayyab and teammates edit in the browser; approved boards become the web worker's spec and are exported
to `docs/design/*.png`. (2) S10 — baseline slide (due 21 Sep), 7-min deck, printable A5 QR card, exported to PDF.

## 7. Data sources
- OSM Overpass (Tallinn, Lviv, Valencia bboxes): buildings; amenity=hospital/fire_station/police/pharmacy/school/
  fuel/charging_station; man_made=water_works/mast; power=substation; admin boundaries.
- Loads: synthetic per building use (kW/m² × standard daily profile), winter/summer multipliers, heating share.
- EV fleet: synthetic from Estonian registration stats (elektriauto.ee); V2G-capable share 10–20 %; 11 kW
  bidirectional AC; hourly plug-in curves. Elektrilevi's 27.5 MW theoretical V2G figure for the pitch.
- Gensets: hospitals 24–72 h fuel; water works often none (a finding to show).
- Weather: Open-Meteo multi-point (no key), 12×12 grid per city, 72-h hourly: temp, wind, irradiance, precip, snow.
- Grid live: Elering dashboard API (no key): frequency, production, consumption, balance, NPS price.
- Snapshots of every feed bundled in `sim/data/` for offline demo; "Live" toggle refetches.

## 8. UI/UX
Design direction (decided before coding, per web/design-quality rules): authority console = dark ops-room,
Swiss/data-dense grid, semantic colour only (tier, state, risk), tabular numerals, restrained motion that shows
outage propagation; consumer PWA = light, warm, one-thumb, one big status card. Two font families max.
References: Electricity Maps, Elering dashboard, gridstatus.io, PowerOutage.us, Windy (layer toggles), Lviv KomKom
/ Yasno outage apps, Tesla Powerwall app (energy-share ring), Octopus Energy app, Estonian "Ole valmis!" app.

Visualisation catalogue (web worker must load `dataviz` + `frontend-design` skills before chart/UI code):
- Console fleet strip: enrolled / plugged-in / V2G-available / committed / discharging by fleet type, sparklines.
- Capacity runway: stacked area of available kWh by fleet type over 72 h, reserve band, critical-demand line.
- Power-flow Sankey per tick: sources (grid, private EVs, buses, taxi, PV, gensets, batteries) → tiers T0–T4 + shed.
- Map layers: chargers/hubs (size=kW, colour=state), EV availability per cell (hex/choropleth), cell→cell flow
  arrows, depot markers, weather raster, outage state.
- Fleet SoC histogram over time with reserve line; dispatch Gantt per cluster/hub.
- Survival runway bars per tier: with vs without EVs (headline delta).
- State ribbon + event log (precursor state machine); replay compare (two synced panels).
- Depot view (fleet manager): rows of buses/vans with SoC bars, committed kWh, departure times.
- Consumer: energy-share ring, hourly consumption bars peak/off-peak + price line, import/export daily bars +
  earnings, PV production + forecast band, CO₂ avoided counter, impact card, 24-h outage strip for my group,
  weather warning card.
Console hero layout (decided): map fills the left ~60 %; right column = tier survival-runway bars (top) and
fleet capacity-runway area chart (bottom); fleet strip across the top; Sankey, SoC histogram, Gantt, event log in
tabs below. EV privacy: private EVs aggregated per cell with visible counts (enrolled / plugged / available /
discharging, kWh, kW) as cell labels + hover card; individual markers only for city assets (buses, vans) and
hub-plugged volunteers; no personal data on the console.
Consumer home (decided): status card (city state + warnings) → energy-share ring → live price now/next hours →
CO₂ avoided today/month → projected monthly bill (history + current usage × tariff, with "if you shift X kWh
off-peak" tip) → today's consumption/export.
Playback: 72 h scenario plays in ~3 min; pause / speed / scrub; every chart follows the same clock.

### Baselines to challenge ("current practice" controllers, one per city; every replay = current practice vs Lumen)
| City | Current practice (documented) | Weakness Lumen exposes |
|---|---|---|
| Tallinn | Elektrilevi pre-configured rotation: cut by power line ranked by consumption volume, 2 h blocks, up to 200 MW, triggered by Elering deficit signal; hospitals/care homes/respirator homes excluded; hospitals hold gensets (€13.2M, 2023) | no DER/V2G, line-level not tier-level, no citizen loop, water/heat pumps not guaranteed |
| Valencia | gensets + fuel reserves at hospitals (4 facilities still on gensets next day, Apr 2025); post-event advice = more gensets/fuel | diesel-only, no coordination, no prioritisation beyond hospitals |
| Lviv | 6×2 hourly group rotation + Points of Invincibility (tents/schools with diesel gensets, Starlink); insufficient in outlying areas (UN) | hubs starved of fuel/coverage; EVs parked outside unused → "Points of Invincibility 2.0" |
Units auto-scale (kW/kWh per cell, MW/MWh per city).

Weather visualisation (city scale, on the Tallinn map): Open-Meteo grid → IDW/bilinear raster → blue→red
scale from the reference image, auto-fit to the city's range → deck.gl BitmapLayer under the cell layer, vertical
legend, 72-h time scrubber; derived overlays per cell: heating stress, PV yield, EV range factor, wind. Charts
(ECharts): forecast bands, survival horizon per tier, fleet SoC, frequency, feeder voltage profile (pandapower).

## 8b. Public demo deployment + QR install (decided)
- Web (console + PWA) on **Vercel** (free, HTTPS). API (FastAPI + MILP + pandapower) runs on **newpc** in a
  Docker container behind a **Cloudflare Tunnel** (free HTTPS hostname) — Tayyab approved adding this one
  service on newpc; the supervisor still confirms the exact commands with him before touching newpc (S9).
  Laptop `make demo` remains the primary stage path; the public URL is for phones.
- Access: QR opens `/citizen/start` = persona chooser (EV owner, prosumer, resident/vulnerable, fleet manager),
  no login, synthetic profiles; rate-limited, read-mostly, two-way actions write to a demo-scoped store that
  resets nightly.
- QR: `/qr` route renders a full-screen QR + short URL for display on any screen; `docs/qr-card.pdf` printable
  A5 card generated in S10. Same URL on the final slide.
- Secrets: `OPENAI_API_KEY` only in the API container env on newpc and in `.env` locally; Vercel holds only the
  public API base URL.

## 9. Verification & Definition of Done (this project)
Run by the supervisor before any session is called done:
- `sim/`: `/Volumes/PortableSSD/miniconda3/envs/lumen/bin/python -m pytest sim/tests -q` green; `ruff check sim`; MILP toy cases
  match hand-computed optima; solve-time benchmark printed.
- `web/`: `npm run lint`, `npx tsc --noEmit`, `npm test` (vitest), `npm run build`; UI sessions additionally
  `npm run test:e2e` (Playwright against `make demo`).
- Demo check: `make demo` from a clean shell with Wi-Fi off; all four stage scenarios run end-to-end.
- No leftover debug prints, no TODO stubs; `git diff --stat` reviewed; commits only when Tayyab asks.

## 10. Session plan (supervisor sessions; dates are targets)

| # | Date | Goal & deliverables | Worker(s) to open | Done when |
|---|---|---|---|---|
| S1 | 8 Sep | Repo + env + domain model + data pipeline. `git init`; monorepo skeleton; conda env `lumen` (python 3.12; pip: numpy pandas geopandas shapely networkx pulp highspy pandapower fastapi uvicorn pydantic httpx pytest ruff pyarrow); domain dataclasses; Overpass fetch+cache for Tallinn; cell partition; tiered site registry; `docs/PLAN.md`, `docs/PROGRESS.md`, `docs/DATA.md` | `lumen-sim` (sonnet, high, auto) | tests for domain + partition pass; Tallinn GeoJSON snapshot committed |
| S2 | 9 Sep | Load/DER synthesis (households, PV, EV fleets: private, buses/vans, taxi; OCPP-shaped charger simulator), scenario engine (tick stepper, hazard effects, restoration curves), rotating scheduler, degraded-mode controller, **current-practice controllers** (Tallinn line rotation, Valencia gensets-only, Lviv groups + diesel hubs) | `lumen-sim` | engine invariants tested (energy balance, no T0 shed while DER available); baseline runs reproduce documented behaviour |
| S3 | 10 Sep | **MILP dispatch core** + `docs/MODEL.md`; EV cluster aggregation; lexicographic tiers; benchmark | `lumen-opt` (opus, high, auto) | toy optima verified; <2 s per 72-h horizon; Opus review clean |
| S4 | 11 Sep | Precursor/risk engine + state machine + readiness actions; case library; KPIs; pandapower feeders + validation; FastAPI + WebSocket; OpenAPI types | `lumen-sim` | API tests pass; `uvicorn` serves all four stage scenarios |
| S5 | 12 Sep | **Design canvas first** (`/design`: console hero, proposal card, consumer home ×2, persona chooser, depot, QR screen) → Tayyab approves → web scaffold + design tokens + authority console shell: MapLibre+deck.gl map with cells/sites, scenario picker, time control, KPI strip, risk state badge | supervisor (`/design`) then `lumen-web` (sonnet, high, auto) | approved boards in `docs/design/`; build/lint/tsc green; map renders Tallinn twin from API |
| S6 | 13 Sep | Parallel: (web) console depth: dispatch panel, shedding controls, alerts publisher, ECharts panels, weather raster + legend + scrubber, degraded-mode UI, agent proposal cards + audit log + pause control; (sim) **Lumen Agent**: tool loop in FastAPI (OpenAI via provider adapter), precursor watcher, dispatch/shedding proposal + explanation, multilingual alert drafts, citizen assistant endpoint, autonomy levels + veto window, cached-transcript offline fallback | `lumen-web` + `lumen-agent` (sonnet, high, auto) | e2e: cold-snap run → agent raises Warning with rationale → proposal approved → alert drafted in UK/ET; works with network off via cache |
| HPC | from S2, background | `lumen-sim` worker writes SLURM jobs to `~/Tehnopol/jobs` on base.hpc.taltech.ee: (after S2) pull Elering + Open-Meteo archives, train forecasters; (after S4) anomaly detector on simulator telemetry with injected attacks; (after S8, stretch) RL fallback policy. Artifacts pulled into `sim/models/` when ready; charts use forecaster bands if present, synthetic bands otherwise | `lumen-sim` | `docs/HPC.md` complete; at least the forecasters shipped by S9 |
| S7 | 14 Sep | Consumer PWA, crisis side + personas: demo logins (EV owner, prosumer, resident/vulnerable, fleet manager), onboarding/opt-in, reserve slider, energy-share ring, credits, impact, group outage strip, nearest hub, alerts inbox, two-way actions (I'm okay / need help, report outage, volunteer EV) feeding a console welfare/outage layer; depot view; manifest + service worker | `lumen-web` | installable on phone; offline load; alert + check-in round-trip with console |
| S8 | 15 Sep | Parallel: (sim) presets & replays (Valencia, Lviv, Estlink, storm, ageing cable, CHP loss, cyber, cold snap), current-practice vs Lumen deltas, mobile hub assignment, Live toggle (Elering, Open-Meteo) with snapshots; (web) consumer everyday mode: consumption peak/off-peak + price line, import/export + earnings, PV + forecast, CO₂ avoided, projected monthly bill, weather/power warning cards; replay compare view | `lumen-sim` + `lumen-web` in parallel | every preset runs; deltas charted; everyday screens render from synthetic profiles |
| S9 | 16 Sep | Integration, Playwright e2e, performance, `make demo` offline packaging, bug bash, Opus code + security review; **deploy**: Vercel project for web, Docker image for API, Cloudflare Tunnel on newpc (commands confirmed with Tayyab first), `/qr` route + persona chooser live | `lumen-web` (+ opus reviewer subagent) | full DoD green; demo runs with Wi-Fi off; phone installs the PWA from the QR over mobile data |
| — | 17 Sep | Info session (Tayyab) — bring questions from `docs/ONSITE.md` | — | notes added to PROGRESS.md |
| S10 | 18 Sep | Pitch assets: **baseline slide** (due 21st), 7-min deck outline, demo script, business model numbers (standby fee, crisis tariff, CER-directive funding, TSO flexibility), mentor validation questions, on-site build list | supervisor + `lumen-web` for any UI fixes | `docs/PITCH.md`, `docs/DEMO_SCRIPT.md`, `docs/ONSITE.md` complete |
| S11 | 19–20 Sep | Polish + rehearsal: dry-run demo end-to-end, record backup video, fix findings | as needed | rehearsal checklist ticked; backup video saved |
| — | 21 Sep | Send baseline slide | — | emailed |
| S12 | 22–23 Sep | Freeze. Final rehearsal; laptop + second laptop have `make demo`; print ONSITE.md | — | freeze tag |
| Hack | 24–25 Sep | On-site playbook (§12) | supervisor session on Tayyab's laptop | pitched |

## 11. Orchestration protocol (supervisor ↔ named workers)
1. Start of each session: supervisor reads `docs/PLAN.md` + `docs/PROGRESS.md`, states the session goal.
2. Supervisor asks Tayyab to open a worker (exact command given each time), e.g.
   `cd .../lumen && claude -n lumen-sim --model sonnet --effort high --permission-mode auto`
   (Opus worker: `claude -n lumen-opt --model opus --effort high --permission-mode auto`).
3. Supervisor runs ListAgents → SendMessage(to: "lumen-sim") with a brief: goal, files, interfaces, tests to
   write first (TDD), DoD commands, "reply with test output when done".
4. Worker implements and replies. Supervisor dispatches a reviewer subagent (Opus) on the diff, runs the DoD
   commands itself, fixes or sends follow-ups, updates `docs/PROGRESS.md`, and commits only when asked.
5. Two workers in parallel (S8) only on disjoint directories (`sim/` vs `web/`); supervisor integrates.
6. Tayyab never needs to manage workers beyond opening/closing the terminals.
7. **One fresh worker session per plan session** (Tayyab's rule, 2026-09-08): never reuse a worker across sessions.
   Name workers `lumen-s<N>-<role>` (e.g. `lumen-s3-opt`, `lumen-s5-web`). When a session's work is accepted, the
   supervisor STOPS and gives Tayyab the exact `claude -n ...` command for the next worker before dispatching anything.

## 12. On-site playbook (docs/ONSITE.md, written in S10)
- Baseline slide: problem (city crisis centres cannot see which critical services survive a blackout or use
  parked EVs); solution (Lumen); maturity ("working prototype: Tallinn twin, MILP dispatch, 8 presets, console +
  PWA"); to validate/develop on-site (see below).
- On-site build items (pre-scoped, visible progress): (a) mentor-requested preset or city (e.g. Valencia district
  swap or Helsinki), (b) live Elering feed shown to mentors, (c) tariff/ROI calculator refined with city numbers,
  (d) any data the city mentors hand us loaded into the twin.
- Validation questions per city mentor (Tallinn, Valencia, Lviv, Helsinki): who owns shedding decisions today;
  which sites are on the critical list; V2G-capable fleet size; charger ownership; comms channels in use.
- 7-min pitch skeleton: 0:00 problem with Valencia/Lviv/Estlink hook; 1:00 Lumen in one sentence; 1:30 live
  demo (cold snap → risk radar → dispatch → PWA alert; then Valencia replay delta); 4:30 business model + pilot
  path; 5:30 team + ask; 6:00 Q&A.

## 13. Risks & mitigations
- MILP too slow at city scale → cluster EVs per cell, cap horizon at 72 h, warm starts; LP relaxation fallback.
- Venue network → everything runs from snapshots; Live is a toggle.
- Weather raster looks flat at city scale → auto-fit scale + derived overlays; storm/wind scenario shows variation.
- Scope creep → S9 is the freeze for features; S10–S12 only pitch and polish.
- Python 3.9 system interpreter → conda env `lumen` only; never global installs.
- Realism challenged by power engineers → pandapower validation plots; cite ENTSO-E/Elering figures.

## 14. First action after approval (Session 1 opening)
1. Create repo at `/Volumes/PortableSSD/Projects/Hackathon/Tehnopol/lumen`, `git init`, copy this plan to
   `docs/PLAN.md`, create `docs/PROGRESS.md`.
2. Create conda env `lumen` (python 3.12) and install the S1 package list above.
3. Ask Tayyab to open worker `lumen-sim` and dispatch the S1 brief.
