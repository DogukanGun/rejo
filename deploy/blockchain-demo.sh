#!/usr/bin/env bash
# Everything for the blockchain demo in one go:
#   1. deploy the code (migrations run on start)
#   2. on the server: map, entities, logos, crypto news sources, today's on-chain claims (a few minutes)
#   3. on the server, in the background: the 5 demo theses (~10 minutes; log in /app/data/demo-theses.log)
# Usage: ./deploy/blockchain-demo.sh            (SKIP_DEPLOY=1 to skip step 1)
set -euo pipefail
cd "$(dirname "$0")/.."
HOST=${HOST:-rejo@20.240.59.123}
EMAIL=${EMAIL:-dogukangundogan5@gmail.com}
DC="cd /opt/rejo/deploy && docker compose -f docker-compose.prod.yml --env-file .env.prod"

if [ -z "${SKIP_DEPLOY:-}" ]; then
  echo "1/3 deploy"
  HOST="$HOST" ./deploy/deploy.sh code
  ssh "$HOST" "$DC exec -T api alembic current"
fi

echo "2/3 map, entities, logos, news sources, on-chain claims (a few minutes)"
ssh "$HOST" "$DC exec -T api python -m rejo.chain.demo prepare"

echo "3/3 demo theses, in the background on the server"
ssh "$HOST" "$DC exec -d -T api sh -c 'python -m rejo.chain.demo theses --email $EMAIL > /app/data/demo-theses.log 2>&1'"
echo "Started. Theses appear on https://app.investrejo.com/solana (Theses tab) over ~10 minutes."
echo "Progress: ssh $HOST \"$DC exec -T api cat /app/data/demo-theses.log\""
