#!/usr/bin/env bash
# Download a consistent snapshot of the production SQLite database.
# Usage: ./fetch-db.sh [destination]

set -euo pipefail
umask 077

if [[ ${1:-} == --help || ${1:-} == -h ]]; then
  sed -n '2,3p' "$0"
  exit 0
fi
if [[ $# -gt 1 ]]; then
  echo "Usage: $0 [destination]" >&2
  exit 1
fi

destination=${1:-"codex-$(date +%Y%m%d-%H%M%S).db"}
tmp=$(mktemp "${destination}.tmp.XXXXXX")
trap 'rm -f "$tmp"' EXIT

# Use SQLite's backup API inside the container so committed WAL data is included.
# mode=ro prevents a missing database from being silently created.
ssh droplet 'docker exec -i asthma-backend python -c '\''
import os
import sqlite3
import sys
import tempfile

source = sqlite3.connect("file:/app/data/codex.db?mode=ro", uri=True)
with tempfile.TemporaryDirectory() as directory:
    path = os.path.join(directory, "snapshot.db")
    with sqlite3.connect(path) as snapshot:
        source.backup(snapshot)
    source.close()
    with open(path, "rb") as snapshot_file:
        while chunk := snapshot_file.read(1024 * 1024):
            sys.stdout.buffer.write(chunk)
'\''' > "$tmp"

# Linking avoids overwriting an existing file, including a concurrently created one.
ln "$tmp" "$destination"
echo "Database snapshot saved to $destination"
