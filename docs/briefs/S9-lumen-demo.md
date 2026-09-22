# S9 brief — worker `lumen-s9-demo` (Sonnet) — one-command offline demo, smoke test, determinism, stage script

Freeze is 22–23 Sep; the hack is 24–25 Sep. This session makes the demo boring and repeatable. No new features.
Read first: docs/PROGRESS.md (S8 entry + "Carried to S9"), docs/PILOT.md, docs/LIVE.md ("Demo on stage"),
docs/API.md, web/README.md, Makefile (today it has only `api`, with `--reload`).
Rules: no commits; no new deps without asking; conda python via the Makefile's `PY`; tests first where code
changes; another worker (`lumen-s9-prevent`, Opus) edits `sim/lumen_sim/optim/`, `engine/tick_dispatch.py`,
`engine/dispatch.py` and their tests in parallel — stay out of those. SI units. Do not touch `.env`.

## Deliverables
1. **Makefile**: `make demo` (API without `--reload` + built web app, `NEXT_PUBLIC_OFFLINE=1`, snapshots only, no
   network needed, fails fast with a clear message if port 8000 / 3000 is taken, prints the three URLs: console,
   /replay, /citizen/start), `make demo-live` (adds the plant token + the SCADA emulator per docs/LIVE.md),
   `make stop` (kills both, `-9` fallback for the known uvicorn shutdown hang), `make smoke`, `make test`
   (sim + web), `make replays`, `make api` kept. Works from a clean shell with Wi-Fi off.
2. **`make smoke`** (`sim/scripts/smoke_demo.py`, < 3 min): starts nothing itself, expects `make demo` running;
   checks health, the 3 cities, applicable scenarios per city, a 8-tick `lumen_milp` run on each city reaching
   `completed`, all 8 replays served as cache hits in < 300 ms, agent proposals endpoint answers in offline mode
   (no key), citizen profile create → check-in → welfare round trip with the profile token, report PDF bytes,
   `/plant/adapters`, web routes return 200. Prints a PASS / FAIL table and exits non-zero on failure.
3. **Determinism**: replay regens drift 1–3 % in MWh (HiGHS threads / time-limit / gap). Pin solver threads = 1,
   a fixed random seed and a relative gap setting in the ONE place solver options are built (find it; if it lives
   in `optim/`, tell me the exact lines instead of editing — the other worker owns that dir — and I will route
   it), then show two consecutive `generate_replays.py --only aging_cable` runs are identical. Report the solve
   time cost.
4. **Flaky e2e**: `web/e2e/console-s6.spec.ts:13` clicks the blind centre of the map. Make it deterministic:
   expose a test-only hook (`data-testid` overlay or `window.__lumenTest.cellScreenXY(cellId)` behind
   `NEXT_PUBLIC_E2E=1`) and click a known cell; 5 consecutive full-suite passes pasted.
5. **Second-laptop install**: `docs/DEMO_SETUP.md` — exact steps to reproduce the env on another Mac (conda env
   from an exported `environment.yml` you generate with `conda env export --from-history` + the pip list, node
   version, `npm ci`, `make demo`, `make smoke`), plus the Docker path from deploy/README.md marked "untested
   on our machines". Generate `environment.yml` and `requirements-lock.txt`; do not install anything.
6. **Stage script** `docs/DEMO_SCRIPT.md` (the 3-minute live part of the 7-minute pitch, with fallbacks):
   beat 1 cold snap on Tallinn: risk badge escalates, agent proposal card, approve, survival runway;
   beat 2 `/replay` cold snap card ("≈ +1 600 MWh essential load kept alive; T0 6 → 72 h");
   beat 3 resident phone: alert arrives, "I need help" → console Welfare; beat 4 switch city to Helsinki /
   Valencia (heatwave / DANA), "your city in under an hour" + CSV import line; beat 5 `make demo-live`:
   the SCADA emulator feeding the same console, frozen feed → degraded cells, advisory-only commands.
   For each beat: the URL with query params that opens it pre-configured, expected screen, what to say
   (one sentence, numbers rounded as in docs/PROGRESS.md), what to do if it fails. Add URL presets
   (`?demo=coldsnap` etc.) in the web app only if they are trivial query-param wiring.
7. **Performance guardrail**: time-to-first-tick and full-run wall time for the three cities' default scenario
   with `maxTicks` as used in the script; if Helsinki is too slow for beat 4, set the script to a short horizon
   and say so. No partition changes.

## DoD
`make demo` + `make smoke` PASS table pasted (Wi-Fi off), `make test`, 5× Playwright, the determinism proof,
docs listed above. Reply to "Lumen supervisor fable". Stop everything with `make stop` when accepted.
