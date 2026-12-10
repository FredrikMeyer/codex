#!/usr/bin/env bash
# Capture screenshots of the app in many states (tabs, empty and populated, signed in and out).
# Usage: ./screenshots.sh [--list] [--only NAME...] [--viewport desktop|mobile|both]
#                         [--today YYYY-MM-DD] [--out DIR] [--viewport-only]
# Output goes to backend/test_screenshots/ by default (git-ignored). Run --help for details.

set -euo pipefail

cd "$(dirname "$0")/backend"
exec uv run python -m tools.screenshot_states "$@"
