# Lumen — team handover (run the whole demo, no repo, no help from Tayyab)

You need: the `lumen-s9-share` folder (from Tayyab, USB/AirDrop/file transfer, or a GitHub
release zip) and Docker Desktop. Nothing else — no conda, no Node, no git checkout.

## 1. Install Docker Desktop (Windows — most of you)

1. Download: <https://www.docker.com/products/docker-desktop/> → **Docker Desktop for Windows**.
2. Run the installer. When it asks, **leave "Use WSL 2 instead of Hyper-V" checked**. Reboot when
   it asks you to.
3. First launch: accept the terms, skip sign-in (not required). Wait for the whale icon in the
   system tray to stop animating — that means the engine is up.
4. **One setting to change**: Docker Desktop → Settings (gear icon) → **Resources** → set
   **Memory to at least 6 GB** → Apply & Restart.

**If it says "WSL 2 installation is incomplete"**: open PowerShell **as Administrator** and run:

```powershell
wsl --update
```

Then restart Docker Desktop.

**If Docker Desktop won't start / complains about virtualization**: your laptop's BIOS has
virtualization (Intel VT-x / AMD-V) turned off. Reboot into BIOS setup (usually `F2`/`Del` at
boot), enable it, save, reboot into Windows. This is the single most common blocker — if Docker
Desktop refuses to start at all, check this first.

## 2. Get the files, load the images (no internet needed after this)

Copy the whole `lumen-s9-share` folder onto your machine (USB stick, or wherever it was
transferred to), e.g. `C:\Users\<you>\lumen-s9-share`. Open PowerShell **in that folder**
(Shift+Right-click inside the folder → "Open PowerShell window here"), then:

```powershell
docker load -i lumen-s9-amd64.tar
```

(Almost every laptop at the venue is Intel/AMD — use `lumen-s9-amd64.tar`. Apple Silicon Mac:
`lumen-s9-arm64.tar` instead.) This is a one-time step; skip it entirely if you have internet —
`docker compose up` will pull the images from the registry automatically instead.

## 3. Start it

Double-click **`start.bat`** in that same folder. It checks Docker is running, starts both
containers, waits for the API to report healthy, and opens the console in your browser.

The three URLs, once it's up:

| Screen | URL |
|---|---|
| Operator console | <http://localhost:3000/console> |
| Replay / after-action view | <http://localhost:3000/replay> |
| Resident app | <http://localhost:3000/citizen/start> |

To stop: double-click **`stop.bat`**. To fully reset (wipe run history, start clean):
```powershell
docker compose down -v
```

## 4. The stage script, short form

Full version with expected screens and fallbacks: `docs/DEMO_SCRIPT.md` in the repo (also inside
this folder if it was included). Every URL is `http://localhost:3000<path>` — pre-configured via
query params, no clicking through menus.

| Beat | URL | Say |
|---|---|---|
| 1. Cold snap, Tallinn | `/console?city=tallinn&scenario=tallinn_coldsnap&controller=lumen_milp` | Risk badge climbs; Lumen's agent proposes a response before an operator would notice |
| 2. Replay (instant, cached) | `/replay?preset=tallinn_coldsnap` | ≈+1,600 MWh essential load kept alive; hospital feeder survival 6→72 h vs 6→34 h today |
| 3. Resident → console | `/citizen/start` (phone) + `/console` Welfare tab | A real check-in lands in the operator's Welfare queue, in the resident's actual cell |
| 4. Switch city | `/console?city=helsinki&scenario=heatwave&controller=lumen_milp&maxTicks=16` or `...valencia&scenario=dana_flood&maxTicks=24` | Same engine, a different city's own OSM twin — "your city, in under an hour" |
| 5. Live SCADA feed | `/console?run=<session_id>` (id printed by the emulator, see §6) | A separate process feeding telemetry over HTTP; chargers close the loop, batteries/gensets stay advisory-only, Lumen never operates a breaker |

## 5. Enable the live LLM agent (optional)

Everything works without this — the agent falls back to pre-generated cached proposals. If the
folder you were given already contains a `.env` file (hidden: in Explorer turn on "Hidden items",
on a Mac press Cmd+Shift+.), the live agent is already on and there is nothing to do. Otherwise
open (or create) `.env` next to `docker-compose.yml` in this folder, add

```
OPENAI_API_KEY=sk-...
```

then `docker compose restart api` (or stop.bat + start.bat). The agent uses `gpt-6-luna` for the
watcher, alerts and citizen assistant and `gpt-6-sol` for dispatch proposals and incident reports,
with a hard spend cap (`LUMEN_AGENT_BUDGET_USD`, default 6 USD across the whole account budget) —
see `.env.example` for the optional overrides.

## 6. Run the SCADA-emulator beat (beat 5)

Needs a token in `.env` first:

```
LUMEN_PLANT_TOKEN=dev-token-anything
```

Then (PowerShell, same folder):

```powershell
docker compose --profile live up emulator
```

It prints a line like `{"session_id": "...", "api": "http://api:8000"}` near the top of its
output, then runs ~25 seconds (24 ticks) and exits on its own — the api/web containers keep
running after it stops. **The console follows that session live**: open

```
http://localhost:3000/console?run=<session_id>
```

(paste the id from the line above) — the top bar shows an **"attached · live session"** chip
instead of the normal city/scenario pickers (which go disabled), and around tick 8 the feed
freezes: a red **"SCADA link lost"** banner appears top-of-page, the map shows a **"MANUAL MODE —
SCADA link lost"** badge, and the Event log tab lists the risk-state transitions
(normal→watch→warning→readiness) as they happen. If you open the URL after the emulator has
already finished, the console still attaches and shows that run's final tick — the degraded state
persists, so the story still reads correctly, just not animating live.

Verified this session: `docs/design/screens/docker-live-degraded.png` is a real capture of this
exact flow (bare-metal `make demo-live`, not the Docker path, but the console behavior is
identical either way — same `?run=` attach mode, same api). Reference it when narrating beat 5.

It runs to completion on its own (~25s) — you'll see cells go amber/degraded in the console around
its tick 8. Nothing to stop afterward (it exits by itself); the api/web containers keep running.

## 7. If X fails

| Problem | Fix |
|---|---|
| "port is already allocated" (8000 or 3000) | Something else is using that port — close it, or edit `docker-compose.yml`'s `ports:` lines (e.g. `"18000:8000"`) and use that port in the URLs instead |
| Image pull fails / no internet | `docker load -i lumen-s9-amd64.tar` (§2), then `start.bat` again |
| API never goes healthy | `docker compose logs api` — read the last ~20 lines; if it's a port conflict see above, otherwise screenshot the log and send it |
| Wi-Fi/venue internet is down | Doesn't matter — everything (city packs, replays, ML models, map tiles, cached agent proposals) is baked into the images. No network calls happen unless you set `OPENAI_API_KEY` |
| Phone can't reach the console | Same Wi-Fi network as the laptop required; browse to `http://<laptop's-LAN-IP>:3000/citizen/start` (find the IP: PowerShell `ipconfig`, look for "IPv4 Address" under your Wi-Fi adapter); Windows will prompt **"Allow Docker Desktop / Windows to communicate on this network"** the first time — click **Allow**, both Private and Public |
| Windows Firewall blocks the browser popup | Click **Allow access** — it's asking about the local containers on your own machine, not internet access |

## 8. Where the after-action PDF is

No button in the console yet — fetch it directly from the API once a run exists:
`http://localhost:8000/runs/<run_id>/report.pdf` (the `run_id` is in the console URL/network tab
after a run starts, or in `docker compose logs api`).

## 9. One-line answers to likely jury questions

| Question | Answer, and where to show it |
|---|---|
| "Does it need V2G / lots of EVs to work?" | No — stages 0–1 need zero EVs; show beat 1/2 |
| "Is the AI making grid decisions?" | No — hard constraints live in the optimiser, the agent only proposes; point at the proposal card in beat 1, note it needs Approve |
| "What about a city with no chargers/DSO access yet?" | Stage 0 tabletop needs zero integration — beat 4, "under an hour" line |
| "Personal data / privacy?" | Aggregated per cell, opt-in profiles, delete-my-data — beat 3 |
| "Vendor lock-in?" | Open formats (GeoJSON, CSV, OpenAPI, OCPP), city keeps its data — mention after beat 4 |
| "Could you actually pilot this somewhere real?" | This handover folder *is* the answer — one command, no integration, running right now |

## Mac notes (Tayyab's own machine)

Same steps, adapted: install Docker Desktop for Mac (Apple silicon build), `docker load -i
lumen-s9-arm64.tar`, run `./start.sh` / `./stop.sh` instead of the `.bat` files (Terminal, same
folder). Everything else — URLs, stage script, troubleshooting — is identical.
