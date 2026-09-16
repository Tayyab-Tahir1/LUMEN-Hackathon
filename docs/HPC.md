# TalTech HPC — Lumen usage notes (checked 2026-09-08)

Login: `ssh base.hpc.taltech.ee` (user tayyab, key auth, host in ~/.ssh/config). Scheduler: SLURM.
Working folder: `~/Tehnopol/` = /gpfs/mariana/home/tayyab/Tehnopol/{data,jobs,models,logs} (created 2026-09-08).
Home filesystem: /gpfs/mariana (1.5 PB shared, 32 % used).

## Partitions (sinfo)
| Partition | Time limit | Notes |
|---|---|---|
| short (default) | 4 h | mixed: 29 CPU nodes + GPU nodes (A100×8, L40×2, RTX PRO 6000 MIG 1g.24gb×12) |
| common | 8 days | 20 CPU nodes |
| green-ib | 8 days | 15 CPU nodes, InfiniBand |
| long | 22 days | 3 CPU nodes |
| gpu | 5 days | A100×8 nodes, L40×2 node |
| mig-test | 4 h | RTX PRO 6000 MIG slices |

Use `short` for forecaster training (LightGBM, minutes) and anomaly detector; `gpu` (A100 or L40) for the RL
fallback policy. Request GPUs with `--gres=gpu:A100:1` or `--gres=gpu:L40:1`.

## Python on the cluster
- System python3 is 3.6.8 (too old; do not use).
- Conda on the cluster (initialised in ~/.bashrc): spack miniconda3 24.3.0 at `/gpfs/mariana/software/Rocky-spack/spack-master/opt/spack/linux-rocky8-x86_64/gcc-10.3.0/miniconda3-24.3.0-343syjyndqxysasinnzmxflwygeaiodb/bin/conda`. Create `conda create -p ~/Tehnopol/env python=3.12` and
  install job deps there (lightgbm, torch for RL, pandas, pyarrow). Activate in sbatch with `source $(conda info --base)/etc/profile.d/conda.sh && conda activate ~/Tehnopol/env`.
- No scratch dir; use `~/Tehnopol/data`. Accounts: project + user, QoS normal.

## Conventions
- Job scripts live in `~/Tehnopol/jobs/*.sbatch`; logs to `~/Tehnopol/logs/%x-%j.out`.
- Create a per-project env on the cluster (venv or conda module) inside `~/Tehnopol/env`; never rely on system python.
- Data pulled to `~/Tehnopol/data/{elering,open-meteo,sim}`; trained artifacts to `~/Tehnopol/models`, then
  `scp` back into `sim/models/` (ONNX/pickle, < 50 MB each).
- Never put API keys on the cluster. Never train on the laptop.
- **`#SBATCH` directives do not expand shell variables.** `#SBATCH --chdir=$HOME/Tehnopol/logs`
  does not resolve `$HOME` — SLURM takes it literally and creates a job working directory named
  `$HOME` (verified empirically 2026-09-16: a test job created
  `/gpfs/mariana/home/tayyab/$HOME/Tehnopol/logs/`, cleaned up with
  `rm -rf "/gpfs/mariana/home/tayyab/\$HOME"`). `$HOME` and friends only expand inside the bash
  *body* of an `.sbatch` script, after the `#SBATCH` header lines. Don't use `--chdir` with a
  variable; instead `cd` to the target directory yourself before `sbatch`, e.g.
  `mkdir -p ~/Tehnopol/logs && cd ~/Tehnopol/logs && sbatch ~/Tehnopol/jobs/<script>.sbatch`.

## S7 run log (2026-09-16, worker `lumen-s7-ml`)

`~/Tehnopol/env` created: `conda create -p ~/Tehnopol/env python=3.12`, then
`pip install lightgbm scikit-learn pandas pyarrow httpx numpy` (lightgbm 4.7.0, scikit-learn 1.9.1,
pandas 2.3.3 — versions matched exactly against the laptop `lumen` env so pickled models unpickle
cleanly; an earlier version of this doc wrongly said pandas 3.0.3). All jobs ran on `partition=short`
and completed well inside its 4 h limit:

**Initial run:**

| Job ID | Name | Elapsed | State |
|---|---|---|---|
| 966221 | lumen-pull-data | 00:00:11 | COMPLETED |
| 966226 | lumen-train-demand | 00:00:09 | COMPLETED |
| 966227 | lumen-train-pv | 00:00:07 | COMPLETED |
| 966228 | lumen-train-ev-availability | 00:00:06 | COMPLETED |
| 966229 | lumen-train-cyber-iforest | 00:00:08 | COMPLETED |

**Fix-round-1 retrain** (`docs/briefs/S7-ml-fixes.md` items 6/15/18 — corrected `subsample_freq`,
honest docstrings, embedded `versions` dict in each bundle; also where the `--chdir`/`$HOME` bug
above was found and fixed):

| Job ID | Name | Elapsed | State |
|---|---|---|---|
| 966242 | lumen-train-demand | 00:00:07 | COMPLETED |
| 966243 | lumen-train-pv | 00:00:05 | COMPLETED |
| 966244 | lumen-train-ev-availability | 00:00:05 | COMPLETED |
| 966245 | lumen-train-cyber-iforest | 00:00:06 | COMPLETED |

`sacct -j 966221,966226,966227,966228,966229,966242,966243,966244,966245 --format=JobID,JobName,Partition,Elapsed,State -X`
confirmed all nine COMPLETED with exit code 0:0. No GPU partition was needed — LightGBM/IsolationForest
on this data volume (≈26k hourly rows × 2 sources, ≈38k/58k synthetic rows) trains in single-digit
seconds on CPU. Full metrics, data provenance, and honest limitations: `docs/ML.md`.
