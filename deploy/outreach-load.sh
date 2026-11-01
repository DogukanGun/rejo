#!/usr/bin/env bash
# Load the reach list from marketing/ (on this machine; never deployed) into production:
#   1. the prospect funds' holdings files -> the coverage universe (tags companies "held by" the fund, so drafts and
#      personal-page supply maps can use them; new companies get enriched and researched under the normal budgets)
#   2. the reach list (firms, extra contacts, drafts) -> outreach. Idempotent: firms already contacted are never touched.
# Usage: ./deploy/outreach-load.sh [holdings-file.json ...]   (default: every file in marketing/prospects/holdings)
set -euo pipefail
HOST=${HOST:-rejo@20.240.59.123}
cd "$(dirname "$0")/.."
DC="cd /opt/rejo/deploy && docker compose -f docker-compose.prod.yml --env-file .env.prod exec -T api"
files=("$@")
[ ${#files[@]} -eq 0 ] && files=(marketing/prospects/holdings/*.json)

echo "1/2 holdings -> coverage (${#files[@]} file(s))"
ssh "$HOST" "$DC sh -c 'rm -rf /tmp/holdings && mkdir -p /tmp/holdings'"
for f in "${files[@]}"; do
  ssh "$HOST" "$DC sh -c 'cat > /tmp/holdings/$(basename "$f")'" < "$f"
done
ssh "$HOST" "$DC python -c 'import asyncio; from rejo.universe.holdings import add; print(asyncio.run(add(\"/tmp/holdings\")))'"

echo "2/2 reach list -> outreach"
uv run python -m rejo.outreach bundle | ssh "$HOST" "$DC python -m rejo.outreach import -"
