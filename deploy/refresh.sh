#!/usr/bin/env bash
# Build scores for a new Common Crawl release if one is out, then swap it in.
# Safe to run often: exits straight away when data/scores.db is already on the newest release.
#
#   ./deploy/refresh.sh            # normal run (cron)
#   ./deploy/refresh.sh --force    # rebuild even if already up to date
#
# Cron (weekly, Sunday 04:00):
#   0 4 * * 0 /opt/authority-score/deploy/refresh.sh >> /opt/authority-score/refresh.log 2>&1
set -euo pipefail

cd "$(dirname "$0")/.."
PY="${PY:-.venv/bin/python}"

# One run at a time.
if command -v flock >/dev/null 2>&1; then
    exec 9>/tmp/authority-score-refresh.lock
    flock -n 9 || { echo "$(date -Is) refresh already running"; exit 0; }
fi

latest=$("$PY" -c 'from pipeline.download import latest_release; print(latest_release()["id"])')
current=$("$PY" -c '
import sqlite3, pathlib
p = pathlib.Path("data/scores.db")
print(dict(sqlite3.connect(p).execute("SELECT key, value FROM meta")).get("release", "") if p.exists() else "")
')

echo "$(date -Is) newest release: $latest, current: ${current:-none}"
if [ "$latest" = "$current" ] && [ "${1:-}" != "--force" ]; then
    echo "$(date -Is) up to date"
    exit 0
fi

"$PY" -u -m pipeline.download --release "$latest"
"$PY" -u -m pipeline.build_db --release "$latest"   # writes data/scores.db atomically

# Free disk: older releases, and this release's raw files (only needed to rebuild it).
find data -maxdepth 1 -type d -name 'cc-main-*' ! -name "$latest" -exec rm -rf {} +
rm -f "data/$latest"/*.txt.gz "data/$latest"/linking_domains*.npy
rm -rf "data/$latest/duckdb_tmp"

echo "$(date -Is) now serving $latest"
