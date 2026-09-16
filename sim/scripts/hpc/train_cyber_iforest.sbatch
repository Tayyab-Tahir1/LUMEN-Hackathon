#!/bin/bash
#SBATCH --job-name=lumen-train-cyber-iforest
#SBATCH --partition=short
#SBATCH --time=00:30:00
#SBATCH --cpus-per-task=4
#SBATCH --mem=8G
#SBATCH --output=%x-%j.out

# S7 fix round 1 item 17: no $HOME in #SBATCH directives (not expanded -- verified empirically).
# Submit with: mkdir -p ~/Tehnopol/logs && cd ~/Tehnopol/logs && sbatch ~/Tehnopol/jobs/train_cyber_iforest.sbatch
set -euo pipefail
"$HOME/Tehnopol/env/bin/python" "$HOME/Tehnopol/jobs/train_cyber_iforest.py"
