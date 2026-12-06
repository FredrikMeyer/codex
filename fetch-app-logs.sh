#!/usr/bin/env bash
# Fetch application logs from the production backend container.
# Usage: ./fetch-app-logs.sh [--lines N] [--follow]
#   --lines N   Number of lines to show (default: 100)
#   --follow    Stream logs in real time

set -euo pipefail

CONTAINER="asthma-backend"
LINES=100
FOLLOW=false

while [[ $# -gt 0 ]]; do
  case "$1" in
    --lines)
      if [[ $# -lt 2 || ! "$2" =~ ^[0-9]+$ ]]; then
        echo "--lines requires a non-negative integer" >&2
        exit 1
      fi
      LINES="$2"; shift 2 ;;
    --follow) FOLLOW=true; shift ;;
    --help|-h) sed -n '2,5p' "$0"; exit 0 ;;
    *) echo "Unknown option: $1" >&2; exit 1 ;;
  esac
done

if $FOLLOW; then
  ssh droplet "docker logs --follow --tail $LINES $CONTAINER 2>&1"
else
  ssh droplet "docker logs --tail $LINES $CONTAINER 2>&1"
fi
