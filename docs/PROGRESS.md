# Lumen — progress log

Read `docs/PLAN.md` first. Each session appends an entry here: date, session id, what was done, DoD output
summary, open issues, next step. Supervisor sessions own this file; workers report, supervisor writes.

## 2026-09-07 — S0 (planning, supervisor `tehnopol-16`)
- Plan finalised with Tayyab and copied to `docs/PLAN.md`.
- Repo initialised; conda env `lumen` (python 3.12) creation started.
- Next: S1 — domain model + Overpass data pipeline for Tallinn (worker `lumen-sim`).

## 2026-09-08 — S1 (supervisor "Lumen supervisor fable", worker `lumen-sim` on Sonnet/high/auto)
- Built: `sim/` package `lumen_sim` — domain models (Tier T0D/T0–T4 with weights + sheddable, Site, Cell, FeederEdge,
  District with polygon, City, EVCluster/Battery/PV/Genset with ids), OSM tag→tier map, Overpass fetch with mirror
  retry + remark/timeout detection + `--from-cache`, 1.5 km cell partition with hashed 6×2 rotating groups, feeder
  edges (shared boundary > 50 m, cross-district gap bridging), Tallinn snapshot under `sim/data/tallinn/`.
- Verified by supervisor: 85 tests pass, ruff clean; every site inside its cell; graph = mainland + Aegna;
  population total 449,997 (0 clipped); tiers T0 41 (16 hospitals, 24 telecom, water), T0D 36, T1 352, T2 140,
  T4 390 (253 chargers, 137 industrial); 223 out-of-city sites dropped.
- Caught in review before acceptance: fire hydrants/lighting masts classified as critical (462 + 85), site→cell
  index scramble (100 % wrong), corner-only edges (228), disconnected Haabersti, silent Overpass timeouts.
- Open: 47 cells with population 0 (buildings fetched on 60 % bbox) → live re-fetch at S2 start; amenity=shelter
  now fetched but not yet in cache; Lviv/Valencia city configs not yet added (S8).
- Not committed (Tayyab commits on request).
