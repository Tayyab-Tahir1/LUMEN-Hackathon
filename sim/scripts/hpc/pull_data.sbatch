#!/bin/bash
#SBATCH --job-name=lumen-pull-data
#SBATCH --partition=short
#SBATCH --time=00:20:00
#SBATCH --cpus-per-task=1
#SBATCH --mem=2G
#SBATCH --output=%x-%j.out

# S7 fix round 1 item 17: `#SBATCH` directives are parsed literally by sbatch -- `$HOME` in a
# directive does NOT expand (verified: it creates a literal `$HOME` directory). Portable pattern
# instead: no `--chdir` directive (so `%x-%j.out` lands in the submission cwd), submit with
# `mkdir -p ~/Tehnopol/logs && cd ~/Tehnopol/logs && sbatch ~/Tehnopol/jobs/pull_data.sbatch`
# (docs/HPC.md). `$HOME` below is real bash, expanded at run time.
set -euo pipefail
"$HOME/Tehnopol/env/bin/python" "$HOME/Tehnopol/jobs/pull_data.py" "$@"
