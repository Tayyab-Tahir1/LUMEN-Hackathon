# S8 pilot round 3 — worker `lumen-s8-pilot` — scenarios that fit each city

Why (Tayyab, 20 Sep): "cold snap is not true for Valencia; the situations should be according to the city."
Findings: every preset is offered for every city; `synth_loads` has a heating response but NO cooling response
(`heating_multiplier` only, `SUMMER_SEASON_MULTIPLIER = 1.0`); `ELEC_HEAT_SHARE_BY_CITY` knows only Tallinn, so
Helsinki and Valencia silently use the default heat share; `city.json` carries no climate or energy-system
profile. `lumen-s8-sim` is still editing `scenarios/library.py`, `kpi/`, replays: put new presets and metadata
in NEW files and register them through `api/registry.py` (yours); re-read shared files before each edit.

## Deliverables (tests first)
1. **City profile** in `city.json` (+ `CityConfig`, init report, docs/DATA.md): `climate` {design_cold_c,
   design_hot_c, monthly normals or a reference to the weather snapshot, koppen}, `energy_system`
   {district_heating_share, electric_heating_share, cooling_penetration by kind (residential / commercial /
   hospital), interconnectors (names), tso, typical_peak_season}. Source every number (national statistics,
   climate normals; cite in docs/DATA.md) or mark it an assumption. Tallinn keeps today's values exactly.
2. **Cooling response** in the load model without changing any Tallinn result: `cooling_multiplier(kind,
   city, temp_c)` = 1 + k_cool × penetration × max(0, T − 22 °C), applied alongside the heating term; k_cool per
   kind (hospitals, supermarkets cold chain, data / telecom, residential). Parity test: Tallinn demand at every
   temperature the existing tests use is bit-identical (cooling penetration for Tallinn may be > 0 only above
   22 °C, where no existing scenario goes — verify). Sanity test: Valencia city demand at 40 °C vs 22 °C within a
   documented ratio band from Spanish heatwave load data (REE reports) — cite it.
3. **Per-city heat shares**: Helsinki (district heating dominant, electric heating share from Statistics
   Finland / Helen), Valencia (little heating, mostly electric / heat pump). EV cold derate already exists; add
   the hot derate only if you can source it, otherwise skip and say so.
4. **Applicability** (`scenarios/applicability.py`, new): each preset declares `requires` (e.g. cold climate:
   design_cold_c ≤ −10; interconnector "Estlink 2"; district heating share ≥ 0.3) and `parameterise(city)`:
   the design temperature, duration and restoration anchors come from the CITY profile, not from constants.
   `GET /scenarios?city_id=` returns `applicable: bool`, `reason` when not, and the city-parameterised
   `title` / description ("Cold snap (−26 °C)" for Helsinki; not offered for Valencia). `POST /runs` with a
   non-applicable pair → 422 with the reason (an explicit `force=true` allows it for experiments).
   Expected matrix — verify and correct with sources:
   | preset | Tallinn | Helsinki | Valencia |
   |---|---|---|---|
   | cold snap | yes | yes (own design temp) | no |
   | total blackout (Iberian anchor) | yes | yes | yes, native |
   | substation strike | yes | yes | yes (label as doctrine test) |
   | cyber / SCADA loss | yes | yes | yes |
   | interconnector loss | Estlink 2 | Estlink (Finnish side) / Fenno-Skan | France–Spain interconnection |
   | multi-day storm | yes | yes | DANA variant instead |
   | ageing cable | yes | yes | yes |
   | district-heating loss | yes | yes | no |
   | **heatwave** (new) | no (or mild) | no (or mild) | yes |
   | **DANA flood** (new) | no | no | yes |
5. **Two new presets** in `scenarios/library_climate.py` (new file), with `LibraryPreset` narrative + sources:
   `heatwave` (multi-day ≥ design_hot_c: cooling load up, PV high by day but evening peak uncovered, genset and
   transformer derating, elevated fault rate → staged cell outages; anchor: Spain July 2022 / Aug 2023 records,
   Valencia 46.8 °C on 10 Aug 2023 — verify) and `dana_flood` (Valencia 29 Oct 2024: low-lying cells flooded →
   de-energised and unreachable for mobile dispatch, ground-level gensets lost, substations out, multi-day
   staged restoration; pick the flooded cells from elevation if available, otherwise from proximity to the
   Turia new riverbed / Poyo ravine south of the city, documented as an assumption). Interconnector preset
   generalised: `interconnector_loss` parameterised from the city profile, `estlink_import_cap` stays as the
   Tallinn instance.
6. Weather snapshots: the run's temperature series must come from the scenario's city-parameterised design
   event, not from Tallinn's series; check `build_context` for any leftover Tallinn weather.
7. Tell `lumen-s8-web`: scenario picker lists only applicable presets for the selected city (non-applicable
   ones greyed with the reason), titles from the API. Replays stay Tallinn-only this round; note in docs/PILOT.md
   which presets each pilot city gets.

## DoD
Targeted tests + `ruff`; full `pytest sim/tests -q` on a quiet machine (coordinate with `lumen-s8-sim`: ask it
before starting a full run); the applicability matrix as returned by the API for the three cities; one
`heatwave` and one `dana_flood` run on Valencia through the API (16 ticks in tests; full horizon timed) with
their KPI summary; the Tallinn parity proof. Reply to "Lumen supervisor fable".
