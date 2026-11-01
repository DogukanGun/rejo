#!/usr/bin/env bash
# Put the Solana & intents feature live: Aurora key into the server's .env.prod (once), deploy the code (runs migration
# 0028), then check the API answers. Afterwards: open https://app.investrejo.com/solana and press "Refresh map".
#   ./deploy/solana-live.sh
set -euo pipefail
cd "$(dirname "$0")/.."
HOST=${HOST:-rejo@20.240.59.123}
ENV=/opt/rejo/deploy/.env.prod
KEY=$(grep '^AURORA_API_KEY=' .env | cut -d= -f2-)
[ -n "$KEY" ] || { echo "AURORA_API_KEY is missing from ./.env"; exit 1; }

echo "1/3 Aurora key -> $ENV"
ssh "$HOST" "grep -q '^AURORA_API_KEY=' $ENV && sed -i 's|^AURORA_API_KEY=.*|AURORA_API_KEY=$KEY|' $ENV || echo 'AURORA_API_KEY=$KEY' >> $ENV"

echo "2/3 deploy"
HOST="$HOST" ./deploy/deploy.sh code

echo "3/3 check"
DC="cd /opt/rejo/deploy && docker compose -f docker-compose.prod.yml --env-file .env.prod"
ssh "$HOST" "$DC exec -T api alembic current"
ssh "$HOST" "$DC exec -T api python -c \"from rejo.config import settings; print('aurora key set:', bool(settings().aurora_api_key))\""
echo "waiting a minute for the worker to fetch logos..."; sleep 60
ssh "$HOST" "$DC exec -T api sh -c 'echo cached logos: \$(ls data/logos/entity 2>/dev/null | wc -l)'"
echo "Done. Open https://app.investrejo.com/solana and press 'Refresh map'."
