#!/usr/bin/env bash
# Print useful debugging information about the production host as JSON.
# Usage: ./host-info.sh
# Reports the deployed image (version, git revision, build time) and uptimes.

set -euo pipefail

CONTAINER="asthma-backend"

if [[ ${1:-} == --help || ${1:-} == -h ]]; then
  sed -n '2,4p' "$0"
  exit 0
fi
if [[ $# -gt 0 ]]; then
  echo "Usage: $0" >&2
  exit 1
fi

# Collect raw facts on the host in one connection; shape them into JSON locally,
# because the host is not guaranteed to have jq or python.
ssh droplet "docker inspect $CONTAINER; echo ---; date +%s; cat /proc/uptime" |
  python3 -I -c '
import json
import sys
from datetime import datetime

inspected, _, rest = sys.stdin.read().partition("\n---\n")
now, uptime = rest.split("\n")[:2]
container = json.loads(inspected)[0]
state = container["State"]
labels = container["Config"].get("Labels") or {}
started = datetime.fromisoformat(state["StartedAt"].replace("Z", "+00:00"))

print(json.dumps({
    "host": {"uptime_seconds": int(float(uptime.split()[0]))},
    "container": {
        "name": container["Name"].lstrip("/"),
        "status": state["Status"],
        "health": state.get("Health", {}).get("Status"),
        "started_at": state["StartedAt"],
        "uptime_seconds": int(int(now) - started.timestamp()),
        "restart_count": container["RestartCount"],
    },
    "image": {
        "name": container["Config"]["Image"],
        "id": container["Image"],
        "version": labels.get("org.opencontainers.image.version"),
        "revision": labels.get("org.opencontainers.image.revision"),
        "created": labels.get("org.opencontainers.image.created"),
    },
}, indent=2))
'
