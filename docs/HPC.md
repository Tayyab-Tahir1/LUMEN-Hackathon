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
