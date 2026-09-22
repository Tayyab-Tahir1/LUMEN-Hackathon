PY := /Volumes/PortableSSD/miniconda3/envs/lumen/bin/python

.PHONY: api demo demo-live stop smoke test replays

api:
	cd sim && $(PY) -m uvicorn lumen_sim.api.app:app --reload --port 8000

demo:
	sim/scripts/demo.sh up

demo-live:
	sim/scripts/demo.sh up-live

stop:
	sim/scripts/demo.sh down

smoke:
	$(PY) sim/scripts/smoke_demo.py

test:
	cd sim && $(PY) -m pytest tests -q
	cd web && npm test

replays:
	cd sim && $(PY) scripts/generate_replays.py $(ARGS)
