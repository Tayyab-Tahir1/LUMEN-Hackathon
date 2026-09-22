#!/usr/bin/env bash
set -euo pipefail
# Lumen -- stop (Mac/Linux). Keeps run history / profiles. Add -v to also wipe them.
cd "$(dirname "${BASH_SOURCE[0]}")"
docker compose down "$@"
echo "Stopped. Run ./start.sh to bring it back up."
