<div align="center">

<img src="docs/design/assets/banner.png" alt="Lumen — blackout survivability planner and V2G island orchestrator" width="100%">

<br>

[![Python 3.12](https://img.shields.io/badge/Python-3.12-3987e5?style=for-the-badge&logo=python&logoColor=white)](sim/)
[![FastAPI](https://img.shields.io/badge/FastAPI-REST_%2B_WebSocket-199e70?style=for-the-badge&logo=fastapi&logoColor=white)](docs/API.md)
[![MILP](https://img.shields.io/badge/MILP-PuLP_%2B_HiGHS-9085e9?style=for-the-badge)](docs/MODEL.md)
[![pandapower](https://img.shields.io/badge/Power_flow-pandapower-c98500?style=for-the-badge)](sim/lumen_sim/powerflow/)
[![Next.js 16](https://img.shields.io/badge/Next.js-16-0f1216?style=for-the-badge&logo=nextdotjs&logoColor=white)](web/)
[![MapLibre](https://img.shields.io/badge/Map-MapLibre_%2B_deck.gl-2492b5?style=for-the-badge)](docs/design/README.md)

[![Tests](https://img.shields.io/badge/tests-1306_%2B_321_passing-2fa84f?style=flat-square)](sim/tests/)
[![Ruff](https://img.shields.io/badge/ruff-clean-2fa84f?style=flat-square)](sim/)
[![Status](https://img.shields.io/badge/status-S9_frozen_for_the_hack-2fa84f?style=flat-square)](docs/PROGRESS.md)
[![Hackathon](https://img.shields.io/badge/City_Resilience_Hack-24–25_Sep_2026_·_Tallinn-d55181?style=flat-square)](https://www.tehnopol.ee)
[![License](https://img.shields.io/badge/license-Apache--2.0-7c8797?style=flat-square)](LICENSE)

<br>

<a href="docs/design/Lumen-design-boards.pdf"><img src="https://img.shields.io/badge/📄_Design_boards_(PDF)-0f6e8c?style=for-the-badge" alt="Design boards"></a>&nbsp;
<a href="docs/PLAN.md"><img src="https://img.shields.io/badge/🗺_Plan-273040?style=for-the-badge" alt="Plan"></a>&nbsp;
<a href="docs/MODEL.md"><img src="https://img.shields.io/badge/∑_MILP_model-273040?style=for-the-badge" alt="MILP model"></a>&nbsp;
<a href="docs/API.md"><img src="https://img.shields.io/badge/⚡_API_reference-273040?style=for-the-badge" alt="API"></a>&nbsp;
<a href="docs/PROGRESS.md"><img src="https://img.shields.io/badge/📈_Progress_log-273040?style=for-the-badge" alt="Progress"></a>

<br><br>

**Lumen tells a city, hours before and during a blackout, which critical services will survive for how long,**
**and turns parked EVs, batteries, PV and gensets into prioritised energy islands to extend that horizon,**
**while telling every resident and EV owner what to do.**

</div>

---

## The problem in one picture

<div align="center">
<img src="docs/design/assets/console-emergency-1x.png" alt="Lumen operator console during the −24 °C cold-snap scenario, tick 32" width="100%">
<sub><b>Operator console · Tallinn twin · cold snap −24 °C · 08:00, Emergency since 05:48.</b> Seven energy islands keep hospitals,
water works, telecom, shelters and civil-protection nodes alive on 41 gensets and 1,102 discharging EVs while the rest of the city rotates in 2-hour groups.</sub>
</div>

<br>

When the grid goes down, city crisis centres today cannot see **which** critical services will survive, **for how long**,
or that thousands of parked electric vehicles are a mobile battery they could use. Valencia 2025 ran hospitals on
diesel for a day. Lviv rotates six outage groups by hand. Tallinn's rotation plan cuts power lines by consumption
volume, not by what is behind them.

Lumen is the layer in between: a **digital twin of the city's resilience cells**, a **precursor engine** that escalates
before the lights go out, a **tiered dispatch optimiser** that builds islands from every distributed resource, and a
**resident app** that closes the loop with the people who own those resources.

## What it does

<table>
<tr>
<td width="33%" valign="top">

### 🛰 Prevent
Precursor watchlist fused from Elering (frequency, reserve margin, import capacity), Open-Meteo (cold, storm, low
wind and solar), cyber indicators, fuel stocks and asset age. State machine **Normal → Watch → Warning → Readiness →
Emergency → Restoration**, every transition logged with its triggering signal. Readiness actions: pre-charge the
fleet to 90 %, confirm genset fuel, pre-assign shelters, shave the deficit so rotation is never triggered.

</td>
<td width="33%" valign="top">

### 🔋 Withstand
Rolling-horizon **MILP** (15-min ticks, 72 h) dispatches EV clusters, batteries, PV and gensets into feeder-reachable
**energy islands** with near-lexicographic tier priorities: T0-D civil protection and T0 hospitals never shed, T1
shelters last, T3 residential rotates fairly, T4 first. Owner reserve SoC is a hard constraint. pandapower validates
every dispatch for voltage and thermal limits. SCADA lost? A degraded-mode controller takes over.

</td>
<td width="33%" valign="top">

### 📱 Recover and inform
Resident PWA: everyday energy companion (price, usage, CO₂, projected bill) that switches to **crisis mode**
automatically: my rotation group, my EV's contribution and earnings, nearest powered hub, two-way "I'm okay / I need
help / volunteer my EV". Restoration sequencing and staggered recharge avoid the rebound peak. Multilingual alerts
(ET · RU · UK · ES · EN) drafted by the governed **Lumen Agent**.

</td>
</tr>
</table>

## Headline result (cold snap −25 °C, 72 h, Tallinn twin)

**≈ 1,600 MWh more essential load kept alive than current practice**, from the cached replay
(`GET /replays/tallinn_coldsnap`, regenerate with `sim/scripts/generate_replays.py`).

| Tier | Current practice (line rotation, gensets where they exist) | **Lumen** |
|---|---|---|
| T0 hospitals, water works, telecom core | first material shortfall after 6 h | **72 h, full horizon** |
| T0-D civil protection, rescue, airport, named ports | 6 h | **34 h** |
| T1 warm shelters, pharmacies, fuel | 6 h | 6 h, with hundreds of thousands of people-hours in powered shelters |
| T3 residential | dark | rotating groups, published per street |

Survival = hours until the first shortfall above 1 % of a tier's demand; it is a step metric, so the MWh figure is the
one to quote. Lumen burns more diesel than current practice here because it keeps far more load alive; the replay
reports CO₂ per MWh served and every valuation assumption alongside the numbers. Where Lumen adds nothing, the replay
says so: with SCADA lost both arms run the same manual procedure. For the Estlink import-cap case, grid-connected DER
(opt-in `grid_connected_der`, S9) lets gensets and packs serve their own cell before the cap sheds load: about
628 MWh less essential load lost over 48 h, with the diesel cost and CO₂ reported next to it.

## The two sides of Lumen

<table>
<tr>
<td width="62%" valign="top">
<img src="docs/design/assets/map-expanded-1x.png" alt="Expanded map with a feeder selected and its inspector drawer" width="100%">
<sub><b>Everything on the map is inspectable.</b> Click a cell, site, feeder, island or depot: one drawer with Overview · Telemetry (kV, A, Hz) · Power flow · Actions · Log. Breaker operations are operator-only with a second confirmation.</sub>
</td>
<td width="38%" valign="top">
<div align="center">
<img src="docs/design/assets/citizen-crisis-1x.png" alt="Resident app in crisis mode" width="46%">&nbsp;
<img src="docs/design/assets/citizen-everyday-1x.png" alt="Resident app on a normal day" width="46%">
<sub><b>Resident app</b> · crisis mode (left) switches on automatically at Warning; everyday mode (right) is the reason people install it before the crisis.</sub>
</div>
</td>
</tr>
</table>

<details>
<summary><b>More boards</b> · normal-day console, fleet depot, vehicle inspector, persona chooser</summary>
<br>
<img src="docs/design/assets/console-normal-1x.png" alt="Normal-day console with precursor watchlist" width="100%">
<sub>Normal day: grid-connected, live Elering and Open-Meteo values, 13-signal precursor watchlist, 72 h outlook, today's peak shaving, readiness checklist (the water-works backup-power finding), agent audit log.</sub>
<br><br>
<img src="docs/design/assets/depot-vehicle-1x.png" alt="Fleet depot with a vehicle inspector" width="100%">
<sub>Fleet manager's depot view: 96 buses with SoC, departure protection and commitment; vehicle inspector with bay/charger yard plan and the single-line path vehicle › charger › transformer › feeder › island.</sub>
<br><br>
<div align="center"><img src="docs/design/assets/persona-chooser-1x.png" alt="Persona chooser" width="30%"></div>
<sub>The QR at the venue opens a persona chooser: EV owner, prosumer, resident on the vulnerable list, fleet manager. No login, synthetic profiles, real prices and weather.</sub>
</details>

## Architecture

```mermaid
flowchart LR
  subgraph data["Data · sim/data"]
    OSM[OSM Overpass<br/>119 cells · 959 sites · feeder graph]
    EL[Elering live<br/>frequency · balance · NPS price]
    OM[Open-Meteo 12×12 grid<br/>72 h hourly]
  end
  subgraph sim["Python · lumen_sim"]
    SC[Scenario engine<br/>8 presets · historical replays]
    RK[Risk engine<br/>signals · state machine · readiness]
    OPT[MILP dispatch<br/>PuLP + HiGHS · <2 s / 72 h]
    PF[pandapower<br/>MV/LV feeders per district]
    KPI[KPIs<br/>survival · unserved · € · CO₂]
    API[FastAPI<br/>REST + WebSocket tick stream]
  end
  subgraph web["Next.js 16 · web/"]
    OPS[Operator console<br/>MapLibre + deck.gl · ECharts]
    PWA[Resident PWA<br/>offline-first · QR persona chooser]
    AG[Lumen Agent<br/>L1 recommend · L2 playbooks · never L3]
  end
  OSM & EL & OM --> SC --> RK --> OPT --> PF --> KPI --> API
  API <--> OPS
  API <--> PWA
  API <--> AG
  AG -.proposal cards.-> OPS
```

Repository layout:

```
lumen/
├── sim/lumen_sim/        domain · data · scenarios · engine · risk · optim · powerflow · kpi · api
├── sim/tests/            442 pytest cases (toy MILP optima, engine invariants, API lifecycle, power flow)
├── sim/data/tallinn/     committed twin snapshot (GeoJSON cells, districts, sites, feeder edges)
├── web/                  Next.js 16 + React 19 + Tailwind 4 operator console (resident PWA in S7)
├── docs/                 PLAN · MODEL (MILP) · ENGINE · DATA · API · HPC · PROGRESS
└── docs/design/          approved boards, print pack, design spec, generators
```

## Quick start

> Just want to run the demo, no repo / conda / Node? See [docs/TEAM_HANDOVER.md](docs/TEAM_HANDOVER.md) — one `docker compose up`, no setup.

```bash
# 1. Python side (conda env "lumen", Python 3.12)
conda create -n lumen python=3.12 && conda activate lumen
pip install -e sim   # pyproject.toml lists the dependencies

# 2. Run the tests and the API
cd sim && python -m pytest -q && cd ..
make api                       # http://localhost:8000/docs  (OpenAPI)

# 3. Simulate the cold snap under Lumen vs current practice
curl -s -X POST localhost:8000/runs -H 'content-type: application/json' \
  -d '{"scenario_id":"tallinn_coldsnap","controller_name":"lumen_milp"}'
curl -s -X POST localhost:8000/compare -H 'content-type: application/json' \
  -d '{"scenario_id":"tallinn_coldsnap"}'      # all four controllers, KPIs per controller

# 4. Web (once S5 lands)
cd web && npm install && npm run dev            # http://localhost:3000/console
```

Everything runs offline from the committed snapshots; `?live=true` on the weather and grid endpoints refetches.

<details>
<summary><b>Scenarios</b> · what the twin can replay</summary>
<br>

| Preset | Hazard modelled | Anchor |
|---|---|---|
| `tallinn_coldsnap` | −25 °C, heating ×1.8, EV capacity −30 %, PV ≈ 0, 72 h | Tallinn winter, Texas Uri 2021 |
| `valencia_blackout` | total system blackout, uncertain restoration | Iberian blackout, 28 Apr 2025 |
| `lviv_strike` | substation strike, 6 × 2 h rotating groups, diesel hubs | Lviv 2022–25 |
| `cyber_scada` | telemetry stale, breakers uncontrollable, manual mode | Ukraine 2015 / Industroyer 2016 |
| `estlink_import_cap` | import capacity 1,016 → 358 MW | Estlink 2, 25 Dec 2024 |
| `storm_multiday` | staged restoration, limited crews, telecom loss | Estonia Oct 2006 / Oct 2023 |
| `aging_cable` | one district loses supply, reserve rerouting | Tallinn 1966 HV cable |
| `chp_loss` | district heating lost in winter, shelter load spike | Tallinn CHP |

Each preset runs under four controllers: `tallinn_line_rotation`, `valencia_gensets_only`, `lviv_groups_diesel` and
`lumen_milp`. The delta between "as happened" and "with Lumen" is the replay view.
</details>

<details>
<summary><b>Lumen Agent</b> · governed copilot, never the controller</summary>
<br>

Designed to the EU AI Act Annex III(2) obligations for AI in electricity supply management: human oversight,
constraints the agent cannot override, interruptibility, full logging. Autonomy levels **L0 observe · L1 recommend
(default) · L2 act within pre-approved playbooks with a veto window · L3 never** (breakers, T0/T0-D changes). The hard
constraints live in the MILP and the rule engine; the agent only sees safe tools (`get_state`, `propose_dispatch`,
`draft_alert`, `explain_decision`, …). Every proposal, approval and rejection is written to the audit log.
</details>

<details>
<summary><b>Design system</b> · tokens, logo, interaction model</summary>
<br>

IBM Plex Sans + Mono. Dark ops-room console, warm light resident app. Tier colours validated for colour-blind readers
(T0-D `#d55181` · T0 `#3987e5` · T1 `#d95926` · T2 `#199e70` · T3 `#9085e9` · T4 `#c98500`); status colours reserved
and always paired with an icon and a label. The **Cell** mark: a resilience hexagon whose core takes the city-state
colour. Full spec in [`docs/design/README.md`](docs/design/README.md); printable boards in
[`docs/design/Lumen-design-boards.pdf`](docs/design/Lumen-design-boards.pdf).
</details>

<details>
<summary><b>Machine learning</b> · forecasters and the cyber anomaly detector, trained on the TalTech HPC</summary>
<br>

| Model | Data | Honest headline |
|---|---|---|
| Demand (LightGBM p10/p50/p90) | 3 y Elering hourly + Open-Meteo archive | 72 h MAPE 15.1 % (1-step 9.8 % vs seasonal-naive 14.1 %) |
| PV yield (LightGBM) | clear-sky × cloud proxy, no metered PV | R² 0.999 on the proxy |
| EV plug-in availability (LightGBM) | simulator fleet logs | MAE 0.02, synthetic-to-synthetic |
| Cyber anomaly (IsolationForest) | simulator telemetry with injected attacks | 30/30 attack runs caught, ≈ 25 min detection latency |

Artifacts are sha256-pinned in `sim/models/manifest.json` and everything runs identically without them. The MILP
forecast hook is opt-in (`LUMEN_ML_FORECAST=1`). Full method, limitations and figure captions in
[`docs/ML.md`](docs/ML.md); regenerate the figures with `sim/scripts/ml_make_figures.py`.
</details>

## Roadmap to the hack

| Session | Deliverable | State |
|---|---|---|
| S1–S2 | Twin, data pipeline, load/DER synthesis, scenario engine, current-practice baselines | ✅ |
| S3 | MILP dispatch core, EV cluster aggregation, `docs/MODEL.md` | ✅ |
| S4 | Risk engine, KPIs, case library, pandapower validation, FastAPI + WebSocket | ✅ |
| S5 | Design canvas → approved boards → web scaffold, tokens, console shell | ✅ |
| S6 | Console depth (dispatch, alerts, weather raster, degraded mode) + Lumen Agent | ✅ |
| S7 | Resident PWA, personas, two-way actions, depot view, ML forecasters + anomaly detector | ✅ |
| S8 | Replays vs current practice, Helsinki + Valencia city packs, bring-your-data import, plant port for real SCADA / chargers, city-appropriate scenarios | ✅ |
| S9 | Integration, deterministic e2e, `make demo` / `make smoke`, Docker images + team handover, grid-connected DER for the import-cap case | ✅ |
| S9b | Public demo deploy (Vercel + tunnel) + QR | ⬜ optional, needs the API host |
| S10–S12 | Baseline slide (21 Sep), 7-min pitch, rehearsal, freeze | ⬜ |

## Hackathon

Built for the **City Resilience Hack 2026**, Energy Discovery Centre, Tallinn, 24–25 September. Tracks: *Resilient critical
systems & operational response* (Tallinn, Valencia, Lviv), *Smart & connected digital platforms*, *Crisis readiness &
communication*.

<div align="center">
<sub>Private repository · code and documents under NDA with the hackathon organisers · Apache-2.0 licensed · © 2026 Lumen</sub>
</div>
