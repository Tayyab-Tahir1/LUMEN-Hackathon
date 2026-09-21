# Lumen — pilot readiness

Tehnopol's key question (info session, 17 Sep): **"Could a participating city realistically test or pilot this
solution after the hackathon?"** This document is the answer, and the yardstick every remaining build session is
measured against. Jury weights: Relevance 25 · Impact 20 · Feasibility 20 · Innovation 15 · Business 10 · Team 10.

## 1. Design rule: a city can start with zero integration
Lumen is staged so that each step delivers value on its own and nothing in an early stage needs a contract with
the DSO, access to SCADA, or a single V2G charger.

| Stage | Weeks | What the city does | Integration needed | What the city gets |
|---|---|---|---|---|
| 0 · Tabletop | 1–2 | Runs blackout exercises on its own digital twin | None. City pack built from OpenStreetMap + public data in under an hour | Survival horizon per critical service, gap list (e.g. water pumps without gensets), after-action report PDF |
| 1 · Own data, read-only | 3–6 | Uploads its critical-site list, genset inventory, charger list, outage groups (CSV) | File upload; optional read-only feeds (TSO dashboard, weather, charge-point operator status) | Twin calibrated to reality; precursor watch with live feeds; readiness checklist; resident app in advisory mode |
| 2 · One hub, one fleet | 7–16 | One resilience hub (school / hospital car park) with 2–4 bidirectional chargers + a municipal fleet depot (buses, vans) | OCPP 2.1 to the chargers (or the operator's API); no grid control | Measured kWh delivered to a critical load in a planned islanding test; owner opt-in, reserve and compensation tested with real users |
| 3 · District | 17+ | DSO joins: rotation groups and feeder states shared | DSO outage / switching feed, read-only first | Tier-aware rotation proposals next to current practice; district-scale V2G |

Lumen never operates breakers. In every stage the operator approves; the agent is capped at autonomy L1/L2 and
L3 actions do not exist in the tool set (EU AI Act Annex III(2) posture: human oversight, logging, interruptibility).

## 2. What makes it easy to implement (and where it is in the repo)
| Need | Lumen answer | Status |
|---|---|---|
| A twin of *our* city | **City pack**: `python sim/scripts/init_city.py <city_id> [--bbox …]` fetches OSM, partitions resilience cells, tiers the critical sites, synthesises loads / fleet, writes `sim/data/<city>/` | Done (S8-pilot): Tallinn, Helsinki, Valencia packs; CLI generalized off Tallinn's original pipeline without editing it |
| Scenarios fit *our* real climate, not Tallinn's | **Scenario applicability**: each preset declares what a city needs (cold-climate design temp, district heating, etc.); `GET /scenarios?city_id=` marks a non-fitting preset `applicable: false` with a reason (e.g. a Tallinn-style cold snap is not offered for Valencia) and gives a city-parameterised title/temperature (Helsinki's own −26 °C design cold, not Tallinn's −25 °C — a regional Finnish building-code figure this round could not pin to one current-edition primary document, see docs/DATA.md's sourcing caveat); `POST /runs` 422s a non-applicable pair unless `force=true` | Done (S8-pilot round 3) -- see §2c |
| Our real site list, gensets, chargers, groups | **Bring-your-data import**: four CSV templates validated and merged over the OSM baseline, with a diff report, **applied on the run path** (`POST /runs {city_id}` uses a city's import by default; `baseline: true` skips it and runs the untouched OSM pack) | Done (S8-pilot fix round 1) |
| Runs on our premises, offline | One `docker compose up` (API + web), no cloud dependency, snapshots bundled; OpenAI key optional (agent falls back to cached / offline mode) | Packaging written (Dockerfiles, compose, pinned requirements, non-root + healthchecks) but **not executed** -- Docker is not installed on this machine; validated instead via manylinux wheel-resolution and a mechanical dependency-closure test (`deploy/README.md`) |
| Talks to real chargers later | OCPP-shaped charger simulator already behind the fleet model; the same interface takes a real CSMS | sim/lumen_sim/engine/charger_fleet.py |
| Evidence for the council | **Exercise report**: one-click after-action PDF per run (timeline, survival per tier, gaps, actions taken, agent audit) | Done (S8-pilot) |
| Privacy | Private EVs only aggregated per cell; resident profile is opt-in, deletable, no tracking; DPIA outline in §5 | S7 done, DPIA outline here |
| Security | Read-only by design in stages 0–1; no control path to the grid; audit log of every proposal and decision | done |
| Languages | Alerts drafted in ET / RU / EN / UK / ES; PWA language field | S6–S7 done |

## 2b. Swapping the simulator for the real system
Controllers only ever see `decide(SimState, ForecastWindow) -> Actions`; they do not know whether the state came
from the simulator or from a control room. S8-live adds the other half: a **plant port** (state in, commands
out), a YAML **point map** from SCADA / CSMS tags to model fields, a **state estimator** that fills gaps from the
twin and flags stale points into degraded mode, and a wall-clock **live runner** that emits the same tick stream
the console already reads. Order of adoption for a city engineer: replay a historical SCADA export (no
connection at all) → **shadow mode** on a live read-only feed → **advisory mode** → DER setpoints for an
allow-listed set of chargers. Switching commands are rejected by construction. Details: docs/LIVE.md.

## 2c. Which scenarios each pilot city gets
Tayyab, 20 Sep: "cold snap is not true for Valencia; the situations should be according to the city." A preset
now declares what it needs (docs/DATA.md "Scenario applicability thresholds") and `GET /scenarios?city_id=`
only marks it usable where that holds; a Helsinki cold snap runs at Helsinki's own −26 °C design cold, not
Tallinn's −25 °C. Replays (`GET /replays`) stay Tallinn-only this round -- this table is for live runs.

| Preset | Tallinn | Helsinki | Valencia |
|---|---|---|---|
| Cold snap | yes (−25 °C) | yes (own design cold, −26 °C) | no -- not a cold-climate design condition |
| Total blackout (Iberian 2025 anchor) | yes | yes | yes, the literal anchor city |
| Substation strikes | yes | yes | yes, labelled a doctrine test (no real strike history) |
| Grid SCADA cyberattack | yes | yes | yes |
| Interconnector import-capacity loss | yes, sourced EstLink 2 instance + generic | yes, generic (Fenno-Skan / EstLink FI side) | yes, generic (INELFE) |
| Multi-day storm | yes | yes | no -- use DANA flood instead |
| Ageing HV cable failure | yes | yes | yes |
| District-heating/CHP loss | yes | yes | no -- no district-heat network |
| **Heatwave** (new) | no -- design_hot_c 28 °C | no -- design_hot_c 30 °C | yes, anchored to the verified AEMET 46.8 °C record, 10 Aug 2023 |
| **DANA flood** (new) | no | no | yes, anchored to the 29 Oct 2024 flash flood |

## 3. Pilot KPIs (measurable, agreed before the pilot starts)
- Survival hours per tier in the agreed scenarios, current practice vs Lumen (twin, stage 0–1).
- Critical sites with no backup identified and closed (count).
- Time from precursor to readiness actions complete (minutes) in an exercise.
- kWh delivered from EVs to a critical load in the islanding test; % of reserve respected (stage 2).
- Residents onboarded, opt-in rate, check-in response time in an exercise.
- Operator trust: share of agent proposals approved without edit; time to decision.

## 4. Cost and business logic
- Stage 0–1 is software only: per-city subscription sized by population band; no hardware.
- Stage 2 hardware is the city's or the charge-point operator's (bidirectional AC 11 kW chargers); Lumen adds
  the orchestration. EV owners: standby fee + crisis tariff + degradation compensation (numbers in docs/PITCH.md).
- Everyday value pays for standby: smart charging and price-following for enrolled EVs and municipal fleets,
  TSO flexibility revenue where a market exists (Elering), avoided diesel and avoided unserved energy in crises.
- Funding fit: CER directive obligations for critical entities, civil-protection preparedness budgets, EU
  resilience / Interreg pilots for the Helsinki–Tallinn–Valencia set.

## 5. Risks a city will ask about
| Risk | Answer |
|---|---|
| "We have few V2G cars" | Stage 0–1 value does not need any; stage 2 starts with municipal buses / vans and hub chargers; the twin shows the curve from 1 % to 20 % participation |
| DSO not on board | Stages 0–2 do not need the DSO; stage 3 starts read-only |
| Personal data | Aggregation per cell, opt-in profiles, delete-my-data, no location tracking; DPIA outline: purpose (crisis preparedness), data (name, address → cell, vehicle, consent), retention (until deletion), processor (city-hosted) |
| AI making grid decisions | It cannot: hard constraints live in the optimiser and rule engine, the agent only proposes, L3 actions are absent |
| Vendor lock-in | Open formats (GeoJSON, CSV, OpenAPI, OCPP); the city keeps its city pack |

## 6. Validation questions for the mentors (Sprint 1, 24 Sep)
Who owns the shedding decision today and on what data? Which sites are on the critical list and who maintains
it? How many municipal EVs / e-buses and which depots? Who operates the public chargers and is OCPP access
possible? Which channel reaches residents in a blackout today? What would a 12-week pilot need to prove for you
to continue?
