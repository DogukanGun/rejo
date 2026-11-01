#!/usr/bin/env bash
# Ship code + static site to the VM and (re)start the stack.
#   ./deploy/deploy.sh code        rsync repo + site/out, build, up
#   ./deploy/deploy.sh data        one-time: copy notes/logos and restore a dump of the local database
set -euo pipefail
cd "$(dirname "$0")/.."
HOST=${HOST:-rejo@$(./deploy/azure.sh ip)}
SSH="ssh -o StrictHostKeyChecking=accept-new $HOST"

case "${1:-}" in
code)
  (cd site && npm run build)
  # --inplace keeps file inodes, so single-file bind mounts (the Caddyfile) see the new content.
  rsync -az --inplace --delete --exclude node_modules --exclude .venv --exclude .next --exclude 'data/' --exclude '.env' --exclude 'deploy/.env.prod' --exclude 'deploy/.backup-sas' \
    --exclude 'site/node_modules' --exclude 'marketing/' --exclude '*.log' --exclude '__pycache__' --exclude '.git' ./ "$HOST:/opt/rejo/"
  $SSH "test -f /opt/rejo/deploy/.env.prod" || { echo "create /opt/rejo/deploy/.env.prod on the server first (see .env.prod.example)"; exit 1; }
  $SSH "cd /opt/rejo/deploy && docker compose -f docker-compose.prod.yml --env-file .env.prod up -d --build && docker image prune -f \
    && docker compose -f docker-compose.prod.yml --env-file .env.prod exec -T caddy caddy reload --config /etc/caddy/Caddyfile"
  ;;
data)
  docker exec rejo-db-1 pg_dump -U rejo -Fc rejo > /tmp/rejo.dump
  tar -czf /tmp/rejo-data.tgz data/notes data/logos
  scp /tmp/rejo.dump /tmp/rejo-data.tgz "$HOST:/tmp/"
  $SSH "cd /opt/rejo/deploy && docker compose -f docker-compose.prod.yml --env-file .env.prod up -d db && sleep 8 && \
    docker compose -f docker-compose.prod.yml exec -T db pg_restore -U rejo -d rejo --clean --if-exists --no-owner < /tmp/rejo.dump || true; \
    docker run --rm -v rejo_rejo_data:/app/data -v /tmp:/tmp alpine sh -c 'cd /app && tar -xzf /tmp/rejo-data.tgz && chown -R 10001 /app/data'"
  rm -f /tmp/rejo.dump /tmp/rejo-data.tgz
  ;;
*)
  echo "usage: $0 code|data"; exit 1;;
esac
