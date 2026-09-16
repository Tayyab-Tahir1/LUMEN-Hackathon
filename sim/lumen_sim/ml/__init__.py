"""S7 ML track: LightGBM forecasters (demand/PV/EV availability) and an IsolationForest cyber
anomaly detector, trained on the TalTech HPC (docs/HPC.md, docs/ML.md) and shipped as pickled
artifacts under `sim/models/`. Every function in `forecast` and `anomaly` degrades gracefully to a
documented synthetic fallback when `sim/models/` is empty -- see `loader.py`."""
