#!/usr/bin/env bash
# Nightly database backup: 7 days kept on the VM, plus an off-server copy in Azure Blob storage (cool tier, deleted after
# 90 days by a lifecycle rule). The upload URL in .backup-sas is a container SAS with create/write only: this server can
# add backups but cannot read, list or delete them.
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p /var/backups/rejo
f=/var/backups/rejo/rejo-$(date +%F).sql.gz
docker compose -f docker-compose.prod.yml --env-file .env.prod exec -T db pg_dump -U rejo rejo | gzip > "$f"
find /var/backups/rejo -name 'rejo-*.sql.gz' -mtime +7 -delete
echo "$(date -Is) backup written: $f ($(du -h "$f" | cut -f1))"

if [[ -s .backup-sas ]]; then
  url=$(cat .backup-sas)
  code=$(curl -sS -o /dev/null -w '%{http_code}' -X PUT -T "$f" -H 'x-ms-blob-type: BlockBlob' \
    "${url%%\?*}/$(basename "$f")?${url#*\?}")
  [[ $code == 201 ]] && echo "$(date -Is) offsite copy uploaded" || { echo "$(date -Is) offsite upload FAILED: HTTP $code"; exit 1; }
fi
