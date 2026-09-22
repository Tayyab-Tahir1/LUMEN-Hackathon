# Stage script — the 3-minute live part of the 7-minute pitch

Run `make demo` (or `make demo-live` for beat 5) before walking on stage; `make smoke` should be
green first. Every URL below is `http://localhost:3000<path>` — pre-configured via query params
(`city`, `scenario`, `controller`, `maxTicks` on `/console`; `preset` on `/replay`), no clicking
through menus needed to reach the starting screen. Numbers are rounded exactly as in
docs/PROGRESS.md's S8 "Headline replay numbers" — never read more precision than that on stage.

## Beat 1 — cold snap on Tallinn (console, live run)

**URL**: `/console?city=tallinn&scenario=tallinn_coldsnap&controller=lumen_milp`

**Expected screen**: the risk badge in the top bar starts Normal/Watch and escalates as the run
plays (~20 ticks in); an agent proposal card appears bottom-right of the map
(`data-testid="proposal-card"`, "Lumen Agent · L1 · tick N"); the right column's Survival panel
shows the runway extending as you approve.

**Say**: "Tallinn, a 72-hour cold snap — watch the risk badge climb, and Lumen's agent proposing
what to do about it before an operator would even notice."

**Do**: let it run ~20-30s, then click **Approve** on the proposal card.

**If it fails**: the card needs the run to reach Warning (~tick 16-20 on `tallinn_coldsnap`); if it
hasn't appeared after 45s, skip approving and move straight to beat 2 — the replay view carries the
same story pre-computed.

## Beat 2 — the replay card (`/replay`, cached, instant)

**URL**: `/replay?preset=tallinn_coldsnap`

**Expected screen**: loads instantly (cached, no solve) — narrative strip, the delta card, and two
side-by-side capacity panels (current practice vs Lumen).

**Say**: "≈ +1,600 MWh of essential load kept alive over that run — survival time for the hospital
feeder goes from 6 hours to 72; with today's dispatch it's 6 to 34."

**If it fails**: `GET /replays/tallinn_coldsnap` 404/500 means the cache is cold — `make replays`
regenerates it (< 1 min for one preset); if there's no time on stage, narrate the numbers from this
doc without the screen.

## Beat 3 — resident phone → console Welfare

**URL** (phone or a second window): `/citizen/start` → pick a persona → **Home** → the crisis
**"I need help"** button (`components/citizen/home/CrisisActions.tsx`).

**Console side**: same `/console` tab from beat 1, **Welfare** bottom tab (present in both normal
and emergency tab sets).

**Say**: "That's not a synthetic KPI — it's a real check-in landing in the operator's Welfare queue,
in the cell the resident is actually in."

**If it fails**: the check-in needs a `cell_id` that exists in the currently-open run's city
(Tallinn, if you're on beat 1's console tab) — if the persona's cell 404s, use the **outage**
button instead of **need_help**, same round trip, any check-in kind proves the point.

## Beat 4 — switch city: Helsinki / Valencia

**URLs**: `/console?city=helsinki&scenario=chp_loss&controller=lumen_milp&maxTicks=24` (Helsinki's
own district-heating/CHP-loss compound — verified live via `GET /scenarios?city_id=helsinki`) and
`/console?city=valencia&scenario=dana_flood&controller=lumen_milp&maxTicks=24` (Valencia's DANA
flash-flood analogue) — swap `city`/`scenario` live via the top bar's **City** and scenario pickers
instead of reloading, to make the "under an hour" claim visible as a live switch, not a page load.

**Correction from the brief's draft pairing**: `heatwave` is **not applicable to Helsinki**
(`GET /scenarios?city_id=helsinki` returns `applicable: false` — Helsinki's 30 °C summer design
temperature doesn't reach the 38 °C severe-heatwave threshold; picking it live would 422 without
`force: true`). `chp_loss` (district-heating/CHP loss, cold-snap compound) is applicable to
Helsinki and a better story there anyway — Finland's district-heating dependence is exactly the
kind of city-specific stress this scenario is about. `heatwave` stays correctly paired with
Valencia (applicable, Mediterranean climate) if you want a second Valencia beat instead.

**Expected screen**: the twin refits to the new city's geometry (406 cells / 1,357 sites Helsinki,
133 cells / 1,004 sites Valencia), scenario picker shows only what's `applicable` for that city.

**Say**: "Same engine, a different city's own OSM twin and its own climate profile — this is what
'your city, in under an hour' actually means. And if a city already tracks its critical sites,
gensets or chargers in a spreadsheet, we ingest that directly" — bring-your-data CSV overlay
(docs/INTEGRATION.md), API/CLI only, no upload button in the console today; mention it, don't try to
click it live.

**If it fails**: both URLs above already cap `maxTicks=24` (see "Performance guardrail" below —
measured fast, no full-horizon stall risk). If a run still hasn't reached `completed` after ~45s,
the twin/scenario swap alone still proves the point — narrate the applicability list and move on.

## Beat 5 — `make demo-live`: the SCADA emulator

**Setup**: `make stop` first (frees 8000/3000), then `make demo-live` — starts the API with a fresh
`LUMEN_PLANT_TOKEN`, the built web app, and `sim/scripts/scada_emulator.py` feeding it (24 ticks,
`--accel 900`, freezing 3 cells' feed from tick 8). `make demo-live` prints the emulator's session
id and a ready-made console URL for it — `http://localhost:3000/console?run=<session_id>` — open
that directly. The console attaches to the session instead of starting its own run (its `?run=`
mode, S9): the city/scenario/controller pickers show the session's real values but are disabled,
and a small **attached · live session** chip appears in the top bar.

**Expected screen**: a live map filling in from an external process (nothing in the emulator is
imported by the API — separate OS process, HTTP only); around tick 8 three cells go amber /
degraded, MANUAL MODE badge on the map; `GET /plant/sessions/<id>/commands` shows every decision
logged `advisory`/`advisory_only`, never `switching`.

**Say**: "That feed is coming from a separate process over plain HTTP — the same seam a real SCADA
gateway would sit behind. EV chargers have a closed-loop path; batteries and gensets are advisory
only, always — Lumen never operates a breaker, in any mode."

**If it fails**: `push failed: 503` in the emulator's log means the API didn't see
`LUMEN_PLANT_TOKEN` at boot — `make demo-live` exports it before starting uvicorn, so this should
only happen if you started `uvicorn`/`make demo` (not `make demo-live`) separately by hand first.
`401` means two different tokens in two shells — use `make demo-live` as the one command, don't mix
manual terminal commands from docs/LIVE.md with it mid-demo.

## Performance guardrail

Measured directly this session (`lumen_milp`, HiGHS pinned to 1 thread / seed 1 per the S9
determinism fix, warm process, capacity-gap and MILP caches hot): `POST /runs` with
`max_ticks=24` (24 ticks / 6 simulated hours — the cap beat 4's two URLs set explicitly; beat 1's
URL sets no cap and runs the full 72 h horizon in the background, but the presenter only watches
the same first ~20-30 s either way, well past this benchmark's 24-tick mark) for each city's beat
scenario, polling `GET /runs/{id}` until `ticks_completed >= 1` (time-to-first-tick) and until
`status == "completed"` (full-run wall time):

| City | Scenario | Time to first tick | Full run (24 ticks / 6 simulated hours) |
|---|---|---|---|
| Tallinn | tallinn_coldsnap (beat 1) | 0.81 s | 12.6 s |
| Helsinki | chp_loss (beat 4) | 1.37 s | 32.9 s |
| Valencia | dana_flood (beat 4) | 0.85 s | 16.7 s |

All three comfortably finish inside the "let it run ~20-30s" window each beat already budgets —
**no beat needs a shorter horizon than `maxTicks=24`**. Helsinki is consistently the slowest of the
three (also true for `make smoke`'s 8-tick per-city checks, and for the full 72 h horizon per
docs/PROGRESS.md's carried-over "Helsinki 72 h = 7.6 min, coarser `grid_size_m`" note) but at
`maxTicks=24` it is not close to a problem for a live demo — 32.9 s is the number to know if asked
"is it really live?", not a risk to plan around. The full unbounded 72 h horizon (used by beat 1's
URL in the background, and by `make replays`) is a separate, much slower thing — don't confuse the
two numbers on stage.
