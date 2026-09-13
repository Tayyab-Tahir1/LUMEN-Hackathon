PY := /Volumes/PortableSSD/miniconda3/envs/lumen/bin/python

.PHONY: api
api:
	cd sim && $(PY) -m uvicorn lumen_sim.api.app:app --reload --port 8000
